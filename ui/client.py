import json
import os
import queue
import socket
import sys
import threading
import tkinter as tk
from tkinter import messagebox, scrolledtext

SETTINGS_FILE = "client.json"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = "8765"
# Столько же, сколько обрезает сервер, иначе клиент и сервер зовут игрока по-разному.
NAME_LIMIT = 32
HINT_OFFLINE = "Подключись, затем опиши персонажа: /desc, /traits, /skills"
PRIVATE_HEADER = "Только для тебя"
# Палитра: основной текст, приглушённый, золотой акцент, светлое золото для личного текста.
INK, DIM, GOLD, PALE_GOLD = "#f4f1ea", "#aeb6c5", "#d5a85b", "#e8d9b5"
HINT_NO_SKILLS = ("Умения не заданы — рассказчик не знает, что ты умеешь.   "
                  "/skills взлом, скрытность, убеждение   •   /desc, /traits, /sheet, /help")
# Порядок и подписи полей карточки в панели игроков. Тот же порядок, что в промпте.
SHEET_ORDER = (("description", ""), ("traits", "характер"), ("skills", "умения"),
               ("inventory", "при себе"), ("conditions", "состояние"), ("mood", "настроение"))


def inventory_line(items):
    """«факел x2, верёвка» — тот же вид, что уходит рассказчику.

    Копия dnd/prompt.py:inventory_line, и это не лень: клиенту запрещено импортировать
    пакет dnd, иначе ключ уедет в клиентский exe (инвариант 2). SHEET_ORDER продублирован
    здесь по той же причине.
    """
    counts = {}
    for text in items if isinstance(items, list) else []:
        if isinstance(text, str) and text.strip():
            counts[text] = counts.get(text, 0) + 1
    return ", ".join(name if number == 1 else f"{name} x{number}"
                     for name, number in counts.items())


# Спасбросков нужно три в каждую сторону, как в 5e. Числа продублированы из dnd/rules.py
# по той же причине, что и inventory_line: клиент не имеет права импортировать dnd.
DEATH_SAVES_NEEDED = 3
DEATH_FAILS_NEEDED = 3


def condition_line(player):
    """Состояние персонажа словами. Копия dnd/state.py:condition_line.

    Считается на клиенте из полей, а не приходит готовой строкой, потому что состояние
    надо показывать в карточке при КАЖДОЙ перерисовке, а не только в момент изменения:
    игрок, подключившийся посреди боя, обязан увидеть, что его товарищ умирает.
    """
    player = player if isinstance(player, dict) else {}
    if player.get("dead"):
        return "мёртв"
    try:
        hp = int(player.get("hp") or 0)
    except (TypeError, ValueError):
        return ""
    if hp > 0:
        return ""
    if player.get("stable"):
        return "стабилизирован, без сознания"
    successes = player.get("death_successes") or 0
    failures = player.get("death_failures") or 0
    return (f"при смерти, успехов {successes} из {DEATH_SAVES_NEEDED}, "
            f"провалов {failures} из {DEATH_FAILS_NEEDED}")


def settings_path():
    """Файл настроек лежит рядом с exe, а не во временной папке распаковки.

    Логика намеренно повторяет dnd/config.py, а не импортируется оттуда: клиент не
    должен знать про пакет dnd, иначе в клиентский exe попадёт код работы с Google
    API вместе с путём к ключу. build.py отдельно исключает модуль dnd из сборки.
    """
    if getattr(sys, "frozen", False):
        base = os.path.dirname(os.path.abspath(sys.executable))
    else:
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.getenv("DND_CLIENT_SETTINGS") or os.path.join(base, SETTINGS_FILE)


def _clean(value, limit):
    if not isinstance(value, (str, int)) or isinstance(value, bool):
        return ""
    return str(value).strip()[:limit]


def load_settings():
    """Запомненные ник, адрес и порт. Битый или недоступный файл — не повод падать."""
    try:
        with open(settings_path(), encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    port = _clean(data.get("port"), 5)
    return {
        "name": _clean(data.get("name"), NAME_LIMIT),
        "host": _clean(data.get("host"), 64) or DEFAULT_HOST,
        "port": port if port.isdigit() else DEFAULT_PORT,
    }


def save_settings(values):
    """Обрыв записи не страшен: следующий запуск не прочитает файл и возьмёт значения по умолчанию."""
    try:
        with open(settings_path(), "w", encoding="utf-8") as handle:
            json.dump(values, handle, ensure_ascii=False, indent=2)
    except OSError:
        pass


class DndClient:
    def __init__(self, root):
        self.root = root
        self.sock = None
        self.reader = None
        self.name = ""
        self.state = {}
        # Что уже продублировано в журнал: сцена и состояние приносят один и тот же
        # личный текст подряд, и без этого каждая запись двоилась бы.
        self.mirrored_private = ""
        self.settings = load_settings()
        self.inbox = queue.Queue()
        self.build()
        self.root.after(50, self.pump)

    def build(self):
        self.root.title("DND AI DM")
        self.root.geometry("1100x700")
        self.root.minsize(800, 520)
        self.root.configure(bg="#171a21")
        top = tk.Frame(self.root, bg="#20252f", padx=14, pady=10)
        top.pack(fill="x")
        tk.Label(top, text="DND AI DM", fg="#f4f1ea", bg="#20252f", font=("Segoe UI", 18, "bold")).pack(side="left")
        for label, attr, value, width in [("Сервер", "host", self.settings["host"], 18),
                                          ("Порт", "port", self.settings["port"], 8),
                                          ("Имя", "name_entry", self.settings["name"], 20)]:
            tk.Label(top, text=label, fg="#aeb6c5", bg="#20252f").pack(side="left", padx=(24, 5))
            entry = tk.Entry(top, width=width, bg="#2d3440", fg="#f4f1ea", insertbackground="white", relief="flat")
            entry.insert(0, value)
            entry.pack(side="left")
            setattr(self, attr, entry)
        self.connect_button = tk.Button(top, text="Подключиться", command=self.connect, bg="#4d7cfe", fg="white", relief="flat", padx=12)
        self.connect_button.pack(side="right")
        body = tk.PanedWindow(self.root, orient="horizontal", bg="#171a21", sashwidth=5)
        body.pack(fill="both", expand=True, padx=12, pady=12)
        left = tk.Frame(body, bg="#171a21")
        right = tk.Frame(body, bg="#20252f", padx=12, pady=12)
        body.add(left, stretch="always", minsize=520)
        body.add(right, minsize=220)
        tk.Label(left, text="Текущая сцена", fg="#aeb6c5", bg="#171a21", anchor="w").pack(fill="x")
        self.story = scrolledtext.ScrolledText(left, height=18, wrap="word", bg="#20252f", fg="#f4f1ea", insertbackground="white", relief="flat", padx=14, pady=14, font=("Segoe UI", 12))
        self.story.pack(fill="both", expand=True, pady=(5, 10))
        self.story.configure(state="disabled")
        # Личный блок отличается цветом и курсивом: иначе игрок не видит границу между
        # тем, что знают все, и тем, что знает только он.
        self.story.tag_configure("private_header", foreground=GOLD, spacing1=12, spacing3=4,
                                 font=("Segoe UI", 10, "bold"))
        self.story.tag_configure("private", foreground=PALE_GOLD, font=("Segoe UI", 12, "italic"))
        tk.Label(left, text="Журнал", fg="#aeb6c5", bg="#171a21", anchor="w").pack(fill="x")
        self.log = scrolledtext.ScrolledText(left, height=7, wrap="word", bg="#11141a", fg="#aeb6c5", relief="flat", state="disabled")
        self.log.pack(fill="x", pady=(5, 10))
        # Прибыль и убыль предметов красим: с этапа 8 сумку меняет рассказчик, и в общем
        # потоке журнала такие строки иначе теряются — а игрок должен заметить, что у него
        # что-то забрали, до того, как оно понадобится.
        self.log.tag_configure("gain", foreground="#7fd6a2")
        self.log.tag_configure("loss", foreground="#d98f6a")
        # Смерть и переход в «при смерти» красим отдельно от обычной убыли: строка
        # «Аня МЁРТВА» не должна выглядеть так же, как потеря факела.
        self.log.tag_configure("mortal", foreground="#e0555f", font=("Segoe UI", 9, "bold"))
        # Варианты от рассказчика: клик подставляет текст в поле, но не отправляет —
        # игрок должен иметь возможность его переписать.
        self.options = tk.Frame(left, bg="#171a21")
        self.options.pack(fill="x")
        # Подсказка живёт прямо над полем ввода: именно здесь игрок решает, что писать.
        self.hint = tk.Label(left, text=HINT_OFFLINE, fg="#d5a85b", bg="#171a21", anchor="w",
                             justify="left", font=("Segoe UI", 9))
        self.hint.pack(fill="x", pady=(0, 5))
        action = tk.Frame(left, bg="#171a21")
        action.pack(fill="x")
        self.action = tk.Entry(action, bg="#2d3440", fg="#f4f1ea", insertbackground="white", relief="flat", font=("Segoe UI", 11))
        self.action.pack(side="left", fill="x", expand=True, ipady=9)
        self.action.bind("<Return>", lambda _: self.send_action())
        tk.Button(action, text="Отправить действие", command=self.send_action, bg="#35a370", fg="white", relief="flat", padx=12).pack(side="left", padx=(8, 0))
        tk.Button(action, text="Завершить раунд", command=lambda: self.send("/go"), bg="#b86b32", fg="white", relief="flat", padx=12).pack(side="left", padx=(8, 0))
        tk.Button(right, text="Бросить d20", command=lambda: self.send("/roll"), bg="#353d4d", fg="white", relief="flat", pady=8).pack(fill="x")
        self.round_label = tk.Label(right, text="Раунд 1", fg="#d5a85b", bg="#20252f", font=("Segoe UI", 15, "bold"), anchor="w")
        self.round_label.pack(fill="x", pady=(18, 0))
        tk.Label(right, text="Игроки", fg="#f4f1ea", bg="#20252f", font=("Segoe UI", 13, "bold"), anchor="w").pack(fill="x", pady=(18, 8))
        self.players = tk.Frame(right, bg="#20252f")
        self.players.pack(fill="both", expand=True)
        tk.Label(right, text="Что ты знаешь", fg="#f4f1ea", bg="#20252f", font=("Segoe UI", 13, "bold"), anchor="w").pack(fill="x", pady=(14, 6))
        self.knowledge = scrolledtext.ScrolledText(right, height=8, wrap="word", bg="#11141a",
                                                  fg=DIM, relief="flat", state="disabled",
                                                  font=("Segoe UI", 9), padx=6, pady=6)
        self.knowledge.pack(fill="x")
        self.knowledge.tag_configure("secret", foreground=GOLD)
        self.knowledge.tag_configure("common", foreground=DIM)
        self.knowledge.tag_configure("nothing", foreground="#6b7280", font=("Segoe UI", 9, "italic"))
        self.status = tk.Label(self.root, text="Не подключено", anchor="w", bg="#11141a", fg="#aeb6c5", padx=12, pady=6)
        self.status.pack(fill="x")
        # Заглушка с самого старта, как и подсказка: пустой ящик без объяснения хуже.
        self.render_knowledge([])

    def connect(self):
        """Только устанавливает TCP. Рукопожатие уходит в поток, чтобы окно не замерзало."""
        host, port = self.host.get().strip(), self.port.get().strip()
        try:
            sock = socket.create_connection((host, int(port)), timeout=8)
        except (OSError, ValueError) as error:
            messagebox.showerror("Ошибка подключения", str(error))
            return
        sock.settimeout(None)
        self.sock = sock
        self.reader = sock.makefile("r", encoding="utf-8")
        self.name = self.name_entry.get().strip()[:NAME_LIMIT] or "Игрок"
        self.connect_button.configure(state="disabled", text="Подключение...")
        self.status.configure(text=f"Подключаюсь к {host}:{port} как {self.name}...")
        threading.Thread(target=self.receive_loop, args=(sock, self.reader), daemon=True).start()

    def remember(self):
        """Пишем настройки только после рукопожатия: значит адрес рабочий, а на нём наш сервер.

        По самому TCP-connect сохранять нельзя — соединение может открыться с чем угодно.
        """
        self.settings = {"name": self.name,
                         "host": self.host.get().strip()[:64] or DEFAULT_HOST,
                         "port": self.port.get().strip()[:5] or DEFAULT_PORT}
        save_settings(self.settings)

    def disconnect(self, reason):
        self.sock = None
        self.reader = None
        self.connect_button.configure(state="normal", text="Подключиться")
        self.status.configure(text=reason)
        self.update_hint()

    def send_json(self, message):
        self.sock.sendall((json.dumps(message, ensure_ascii=False) + "\n").encode())

    def send(self, command):
        if not self.sock:
            self.status.configure(text="Нет подключения к серверу")
            return
        try:
            self.send_json({"command": command})
        except OSError:
            self.disconnect("Соединение потеряно")

    def send_action(self):
        text = self.action.get().strip()
        if text:
            self.send(text)
            self.action.delete(0, "end")

    def receive_loop(self, sock, reader):
        """Живёт в отдельном потоке и только кладёт сообщения в очередь."""
        try:
            greeting = reader.readline()
            if not greeting:
                raise ConnectionError("сервер закрыл соединение")
            self.inbox.put(("__hello__", json.loads(greeting)))
            sock.sendall((json.dumps({"name": self.name}, ensure_ascii=False) + "\n").encode())
            while True:
                line = reader.readline()
                if not line:
                    raise ConnectionError("сервер закрыл соединение")
                self.inbox.put(("message", json.loads(line)))
        except (OSError, ConnectionError, ValueError) as error:
            self.inbox.put(("__lost__", str(error) or type(error).__name__))

    def pump(self):
        """Разбирает очередь в главном потоке Tk."""
        try:
            while True:
                kind, payload = self.inbox.get_nowait()
                if kind == "__hello__":
                    self.connect_button.configure(text="Подключено")
                    self.status.configure(text=f"Подключено к {self.host.get()}:{self.port.get()} как {self.name}")
                    self.remember()
                    self.add_log(str(payload.get("message", "")) if isinstance(payload, dict) else "")
                elif kind == "__lost__":
                    self.disconnect(f"Соединение с сервером потеряно: {payload}")
                else:
                    self.handle(payload)
        except queue.Empty:
            pass
        finally:
            self.root.after(50, self.pump)

    def set_story(self, public, private=""):
        self.story.configure(state="normal")
        self.story.delete("1.0", "end")
        self.story.insert("end", public)
        if private:
            self.story.insert("end", f"\n{PRIVATE_HEADER}\n", "private_header")
            self.story.insert("end", private, "private")
        self.story.configure(state="disabled")
        self.mirror_private(private)

    def mirror_private(self, private):
        """Личный текст дублируется в журнал.

        set_story стирает сцену целиком, поэтому при следующем раунде свой блок иначе
        терялся бы безвозвратно. Журнал append-only и это переживает.
        Сравнение с предыдущим нужно потому, что за сценой сразу приходит состояние
        с тем же текстом — без него каждая запись двоилась бы.
        """
        if private and private != self.mirrored_private:
            self.mirrored_private = private
            self.add_log(f"[{PRIVATE_HEADER}] {private}")

    def render_knowledge(self, knowledge):
        self.knowledge.configure(state="normal")
        self.knowledge.delete("1.0", "end")
        shown = 0
        for entry in knowledge if isinstance(knowledge, list) else []:
            if not isinstance(entry, dict):
                continue
            text = str(entry.get("text") or "").strip()
            if not text:
                continue
            shown += 1
            self.knowledge.insert("end", f"• {text}\n",
                                  "secret" if entry.get("secret") else "common")
        if not shown:
            self.knowledge.insert("end", "пока ничего не закреплено", "nothing")
        self.knowledge.configure(state="disabled")

    def render_players(self, players):
        for widget in self.players.winfo_children():
            widget.destroy()
        for name, player in (players if isinstance(players, dict) else {}).items():
            player = player if isinstance(player, dict) else {}
            card = tk.Frame(self.players, bg="#20252f")
            card.pack(fill="x", pady=(0, 10))
            mine = "  (ты)" if name == self.name else ""
            hp, max_hp = player.get("hp", "?"), player.get("max_hp", "?")
            dying = condition_line(player)
            # Цифры здоровья краснеют вместе с состоянием: «0 / 10 HP» само по себе
            # не говорит, что персонаж ещё жив и его можно спасти.
            tk.Label(card, text=f"{name}{mine}   {hp} / {max_hp} HP", justify="left", anchor="w",
                     fg="#e0555f" if dying else "#f4f1ea", bg="#20252f",
                     font=("Segoe UI", 10, "bold")).pack(fill="x")
            if dying:
                tk.Label(card, text=dying, justify="left", anchor="w", wraplength=200,
                         fg="#e0555f", bg="#20252f", font=("Segoe UI", 8, "bold")).pack(fill="x")
            for field, label in SHEET_ORDER:
                value = (inventory_line(player.get(field)) if field == "inventory"
                         else str(player.get(field) or "").strip())
                if not value:
                    continue
                tk.Label(card, text=f"{label}: {value}" if label else value, justify="left",
                         anchor="w", wraplength=200, fg="#aeb6c5", bg="#20252f",
                         font=("Segoe UI", 8)).pack(fill="x")

    def propose(self, text):
        self.action.delete(0, "end")
        self.action.insert(0, text)
        self.action.focus_set()

    def render_options(self, options):
        for widget in self.options.winfo_children():
            widget.destroy()
        options = [str(text) for text in options if str(text).strip()] if isinstance(options, list) else []
        if not options:
            return
        tk.Label(self.options, text="Можно попробовать:", fg="#aeb6c5", bg="#171a21",
                 anchor="w", font=("Segoe UI", 9)).pack(fill="x", pady=(0, 3))
        row = tk.Frame(self.options, bg="#171a21")
        row.pack(fill="x", pady=(0, 6))
        for text in options:
            tk.Button(row, text=text[:60], command=lambda t=text: self.propose(t),
                      bg="#2d3440", fg="#f4f1ea", relief="flat", padx=8, pady=3,
                      font=("Segoe UI", 9), wraplength=180, justify="left"
                      ).pack(side="left", padx=(0, 6))

    def update_hint(self):
        """Показывает свои умения, а пока их нет — как их задать."""
        if not self.sock:
            self.hint.configure(text=HINT_OFFLINE)
            return
        players = self.state.get("players")
        player = players.get(self.name) if isinstance(players, dict) else None
        skills = str((player or {}).get("skills") or "").strip()
        self.hint.configure(text=f"Твои умения: {skills}" if skills else HINT_NO_SKILLS)

    def handle(self, message):
        if not isinstance(message, dict):
            return
        kind = message.get("type")
        if kind == "state":
            state = message.get("state")
            if not isinstance(state, dict):
                return
            self.state = state
            self.round_label.configure(text=f"Раунд {state.get('round', 1)}")
            self.set_story(str(state.get("story", "")), str(state.get("private") or ""))
            self.render_players(state.get("players"))
            self.render_options(state.get("options"))
            self.render_knowledge(state.get("knowledge"))
            self.update_hint()
        elif kind == "scene":
            self.set_story(str(message.get("story", "")), str(message.get("private") or ""))
            model = message.get("model")
            self.add_log(f"Новая сцена рассказчика ({model})" if model else "Новая сцена рассказчика")
        elif kind == "rolls":
            rolls = message.get("rolls")
            rolls = rolls if isinstance(rolls, dict) else {}
            self.add_log("Броски: " + ", ".join(f"{n}={v}" for n, v in rolls.items()))
        elif kind == "items":
            # Сервер присылает и готовую строку, и структуру (кто, что, прибыль или убыль).
            # Строку показываем, структурой красим: прибыль зелёным, убыль оранжевым.
            # Разбирать фразу обратно на части будущей панели сумок не придётся.
            self.add_log(self.text_of(message), "gain" if message.get("add") else "loss")
        elif kind == "hp":
            # Тот же приём, что и с предметами: строка в журнал, структура для цвета.
            # Смерть и падение при смерти — отдельный тег: это событие другого веса,
            # чем «-2 HP», и терять его в общем потоке журнала нельзя.
            self.add_log(self.text_of(message), self.hp_tag(message))
        elif kind == "error":
            # Префикс только при непустом тексте: иначе в журнале появлялось бы голое
            # «ОШИБКА:» без объяснения, что пугает игрока сильнее, чем молчание.
            self.add_log("ОШИБКА: " + self.text_of(message) if self.text_of(message) else "")
        else:
            self.add_log(self.text_of(message))

    @staticmethod
    def hp_tag(message):
        """Цвет строки о здоровье. Считается по СОСТОЯНИЮ, а не только по знаку дельты.

        Спасброск идёт с нулевой дельтой, и по знаку он был бы неотличим от «ничего
        не произошло», хотя это самое важное сообщение раунда.
        """
        state, was = message.get("state"), message.get("was_state")
        if state in ("dead", "dying") or (state == "stable" and was == "dying"):
            return "mortal"
        try:
            delta = int(message.get("delta") or 0)
        except (TypeError, ValueError):
            delta = 0
        if delta > 0 or state == "alive" and was in ("dying", "stable", "dead"):
            return "gain"
        return "loss" if delta < 0 else None

    @staticmethod
    def text_of(message):
        """Поле message как строка. Явный None даёт пустоту, а не слово «None».

        get("message", "") этого не спасает: подстановка по умолчанию работает только
        когда ключа НЕТ, а сервер вправе прислать его пустым.
        """
        return str(message.get("message") or "")

    def add_log(self, text, tag=None):
        if not text:
            return
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n", tag or ())
        self.log.see("end")
        self.log.configure(state="disabled")


def main():
    root = tk.Tk()
    DndClient(root)
    root.mainloop()
