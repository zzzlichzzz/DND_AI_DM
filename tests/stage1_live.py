import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)

TMP = tempfile.mkdtemp(prefix="dnd_stage1_live_")
os.environ["DND_CLIENT_SETTINGS"] = os.path.join(TMP, "client.json")

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def start_server(port, save="save.json"):
    env = dict(os.environ)
    env.update({"DND_PORT": str(port), "DND_SAVE": os.path.join(TMP, save),
                "DND_SECRETS": os.path.join(TMP, "no-key.json"), "PYTHONIOENCODING": "utf-8"})
    proc = subprocess.Popen([sys.executable, "server.py"], cwd=ROOT, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(2.5)
    if proc.poll() is not None:
        print("сервер не поднялся")
        sys.exit(1)
    return proc


def stop(proc):
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()


class Peer:
    """Читает блокирующе в отдельном потоке — как настоящий клиент.

    Смешивать settimeout с буферизованным makefile нельзя: чтение теряет данные.
    """

    def __init__(self, port, name):
        self.inbox = []
        self.closed = False
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=5)
        self.sock.settimeout(None)
        self.file = self.sock.makefile("r", encoding="utf-8")
        threading.Thread(target=self._loop, daemon=True).start()
        self.wait(lambda m: m.get("type") == "hello", 3)
        self.sock.sendall((json.dumps({"name": name}, ensure_ascii=False) + "\n").encode())

    def _loop(self):
        try:
            while True:
                line = self.file.readline()
                if not line:
                    break
                self.inbox.append(json.loads(line))
        except (OSError, ValueError):
            pass
        finally:
            self.closed = True

    def send(self, command):
        self.sock.sendall((json.dumps({"command": command}, ensure_ascii=False) + "\n").encode())

    def wait(self, predicate, timeout=3):
        """Ждёт сообщение, удовлетворяющее условию. Возвращает его или None."""
        end = time.time() + timeout
        while time.time() < end:
            for message in list(self.inbox):
                if predicate(message):
                    return message
            time.sleep(0.05)
        return None

    def state(self, timeout=3):
        seen = len(self.inbox)
        self.send("/players")
        end = time.time() + timeout
        while time.time() < end:
            for message in list(self.inbox)[seen:]:
                if message.get("type") == "state":
                    return message["state"]
            time.sleep(0.05)
        return None

    def settle(self, seconds=1.0):
        time.sleep(seconds)

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


PORT = free_port()
server = start_server(PORT)

print("\n1) обычное подключение")
anya = Peer(PORT, "Аня")
check("сервер поздоровался", anya.wait(lambda m: m.get("type") == "hello", 1) is not None)
first = anya.wait(lambda m: m.get("type") == "state", 3)
check("пришло состояние", first is not None)
check("в карточке есть новые поля",
      {"traits", "skills", "mood"} <= set(first["state"]["players"]["Аня"]),
      first["state"]["players"]["Аня"])

print("\n2) переподключение под тем же ником вытесняет старое соединение")
check("своё собственное подключение Аня видит (так было и до этапа 1)",
      any("Аня подключился" in str(m.get("message", "")) for m in anya.inbox))
seen_before = len(anya.inbox)
twin = Peer(PORT, "Аня")
kicked = anya.wait(lambda m: m.get("type") == "error" and "вытеснено" in m.get("message", ""), 3)
check("старое соединение получило внятное объяснение", kicked is not None, kicked)
end = time.time() + 3
while not anya.closed and time.time() < end:
    time.sleep(0.05)
check("старое соединение закрыто", anya.closed)
old_anya, anya = anya, twin
check("новое соединение принято и получило состояние",
      anya.wait(lambda m: m.get("type") == "state", 3) is not None)
anya.settle(1.0)
check("вытеснение не объявило «Аня отключился»",
      not any("отключил" in str(m.get("message", "")) for m in anya.inbox),
      [m for m in anya.inbox if m.get("type") == "system"])
check("новое соединение работает", anya.state()["players"]["Аня"] is not None)
old_anya.close()

print("\n3) второй игрок с другим ником проходит")
boris = Peer(PORT, "Борис")
boris.wait(lambda m: m.get("type") == "state", 3)
state = anya.state()
check("оба игрока в состоянии", set(state["players"]) == {"Аня", "Борис"}, list(state["players"]))
check("Аня увидела подключение Бориса",
      any("Борис подключился" in str(m.get("message", "")) for m in anya.inbox))

print("\n3b) вытеснение при свидетеле: Борис не должен видеть ложного отключения")
mark = len(boris.inbox)
anya2 = Peer(PORT, "Аня")
check("переподключение принято", anya2.wait(lambda m: m.get("type") == "state", 3) is not None)
time.sleep(1.2)
fresh = [str(m.get("message", "")) for m in boris.inbox[mark:] if m.get("type") == "system"]
check("Борис видит подключение Ани", any("Аня подключился" in m for m in fresh), fresh)
check("Борис НЕ видит отключения Ани", not any("отключил" in m for m in fresh), fresh)
state = boris.state()
check("Аня осталась в списке игроков", "Аня" in state["players"], list(state["players"]))
anya.close()
anya = anya2

print("\n4) команды карточки по-настоящему")
anya.send("/skills взлом, скрытность, убеждение")
anya.send("/desc гном-плут с обожжённой рукой")
anya.send("/traits недоверчивая, жадная")
anya.settle(1.5)
anya.send("/sheet")
sheet = anya.wait(lambda m: m.get("type") == "system" and "Умения:" in m.get("message", ""), 3)
check("/sheet показывает заданное",
      sheet and "взлом" in sheet["message"] and "гном-плут" in sheet["message"], sheet)

state = boris.state()
check("Борис видит карточку Ани", state["players"]["Аня"]["skills"] == "взлом, скрытность, убеждение",
      state["players"]["Аня"])
check("карточка Бориса пуста", state["players"]["Борис"]["skills"] == "")

boris.send("/desc воин с двуручным топором")
boris.settle(1.0)
state = anya.state()
check("Аня видит карточку Бориса",
      state["players"]["Борис"]["description"] == "воин с двуручным топором", state["players"]["Борис"])

print("\n5) карточка выжила перезапуск сервера")
anya.close()
boris.close()
stop(server)
saved = json.load(open(os.path.join(TMP, "save.json"), encoding="utf-8"))
check("сейв содержит умения", saved["players"]["Аня"]["skills"] == "взлом, скрытность, убеждение",
      saved["players"]["Аня"])

server = start_server(PORT)
anya = Peer(PORT, "Аня")
state = anya.wait(lambda m: m.get("type") == "state", 3)["state"]
check("после перезапуска карточка на месте",
      state["players"]["Аня"]["description"] == "гном-плут с обожжённой рукой",
      state["players"]["Аня"])
check("ник освободился после отключения — переподключение прошло", not anya.closed)

print("\n6) раунд в локальном режиме: сцена без обращения к Google")
anya.send("осматриваю замок на двери")
anya.settle(0.7)
anya.send("/go")
rolls = anya.wait(lambda m: m.get("type") == "rolls", 5)
check("броски разосланы", rolls is not None, rolls)
scene = anya.wait(lambda m: m.get("type") == "scene", 8)
check("сцена пришла", scene is not None)
check("локальный режим, генерации не было", scene and "Локальный режим" in scene.get("story", ""),
      scene.get("story") if scene else None)
anya.send("/context")
report = anya.wait(lambda m: m.get("type") == "system" and "Контекст" in m.get("message", ""), 3)
check("/context работает после раунда", report is not None, report)
history = json.load(open(os.path.join(TMP, "save.json"), encoding="utf-8"))["history"]
check("ход записан в историю", len(history) == 1 and history[0]["round"] == 1, history)

anya.close()
stop(server)

print("\n7) GUI: карточки и подсказка")
PORT2 = free_port()
# Отдельный сейв: иначе Аня придёт с уже заданными умениями из секции 4
# и подсказка честно покажет их вместо приглашения задать.
server = start_server(PORT2, save="save_gui.json")
gui = f'''
import os, sys, time
os.environ["DND_CLIENT_SETTINGS"] = r"{os.path.join(TMP, 'client_gui.json')}"
sys.path.insert(0, r"{ROOT}")
import tkinter as tk
from ui import client as C
root = tk.Tk()
app = C.DndClient(root)
def pump(sec):
    end = time.time() + sec
    while time.time() < end:
        root.update(); time.sleep(0.05)
print("HINT_OFFLINE:", app.hint.cget("text") == C.HINT_OFFLINE)
app.port.delete(0, "end"); app.port.insert(0, "{PORT2}")
app.name_entry.delete(0, "end"); app.name_entry.insert(0, "Аня")
app.connect(); pump(3)
print("HINT_NO_SKILLS:", app.hint.cget("text") == C.HINT_NO_SKILLS)
app.action.insert(0, "/skills взлом, скрытность"); app.send_action(); pump(2)
print("HINT_SKILLS:", app.hint.cget("text"))
app.action.insert(0, "/desc гном-плут"); app.send_action(); pump(2)
for card in app.players.winfo_children():
    print("CARD:", [w.cget("text") for w in card.winfo_children()])
root.destroy()
print("EXIT OK")
'''
path = os.path.join(TMP, "gui.py")
open(path, "w", encoding="utf-8").write(gui)
env2 = dict(os.environ)
env2["PYTHONIOENCODING"] = "utf-8"
res = subprocess.run([sys.executable, path], capture_output=True, text=True,
                     encoding="utf-8", errors="replace", env=env2, timeout=60)
print(res.stdout.strip())
if res.stderr.strip():
    print("   stderr:", res.stderr.strip()[:600])
out = res.stdout
check("до подключения — подсказка офлайн", "HINT_OFFLINE: True" in out)
check("после подключения без умений — как их задать", "HINT_NO_SKILLS: True" in out)
check("после /skills подсказка показывает умения",
      "HINT_SKILLS: Твои умения: взлом, скрытность" in out)
check("карточка показывает имя, HP и (ты)", "Аня  (ты)   10 / 10 HP" in out)
check("карточка показывает описание", "гном-плут" in out)
check("карточка показывает умения", "умения: взлом, скрытность" in out)
check("пустые поля в карточку не попали", "состояние:" not in out and "настроение:" not in out)
check("окно закрылось чисто", "EXIT OK" in out and res.returncode == 0, res.returncode)

stop(server)

print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("этап 1 подтверждён живьём")
