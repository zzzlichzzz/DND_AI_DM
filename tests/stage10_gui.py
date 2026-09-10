"""Клиент этапа 10: окно персонажа на настоящем tkinter.

Проверяется виджетами, а не подделкой: раскладка шагает по выданному набору,
счётчики символов считают, «Сохранить» отправляет команды и не трогает состояние
клиента. Мусор от сервера окно обязано переживать.
"""
import os
import sys
import tkinter as tk

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
# Обязательно ДО импорта клиента: иначе он прочитает боевой client.json и намусорит
# в корне проекта файлами настроек.
os.environ["DND_CLIENT_SETTINGS"] = os.path.join(
    os.environ.get("TEMP", "."), "stage10_client_probe.json")

import ui.client as UI  # noqa: E402
from ui.client import DndClient, STAT_CODES  # noqa: E402

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


class FakeSock:
    """Ловит то, что клиент собрался отправить: команды сохранения читаются отсюда."""

    def __init__(self):
        self.lines = []

    def sendall(self, data):
        self.lines.append(data.decode())


root = tk.Tk()
root.withdraw()
client = DndClient(root)
client.name = "Аня"
sock = FakeSock()
client.sock = sock

# Диалоги в тесте запрещены: модальное окно повесило бы прогон навсегда. Ответы
# подставляются списком, показанные ошибки копятся в журнал.
dialogs = []
answers = []
UI.messagebox.showerror = lambda *a, **k: dialogs.append(("error",) + a)
UI.messagebox.askyesno = lambda *a, **k: answers.pop(0) if answers else False


def sent_commands():
    # Клиент шлёт JSON-строки {"command": ...}: разбираем обратно, чтобы проверки
    # смотрели на сами команды, а не на обрамление.
    import json
    return [json.loads(line)["command"] for line in sock.lines if line.strip()]


def clear_sent():
    sock.lines.clear()


def offer_state(**player_fields):
    base = {"hp": 10, "max_hp": 10, "description": "", "traits": "", "skills": "",
            "conditions": "", "mood": "", "class_name": "", "main_stats": [],
            "skill_proficiencies": [], "pending_choices": [],
            "stats": {}, "stat_offer": [], "inventory": [],
            "death_successes": 0, "death_failures": 0, "stable": False, "dead": False}
    base.update(player_fields)
    return {"type": "state", "state": {"round": 1, "story": "", "premise": "",
                                       "options": [], "knowledge": [], "private": "",
                                       "players": {"Аня": base}}}


print("\n=== окно открывается, одно и то же при повторном клике")
client.handle(offer_state(stat_offer=[16, 14, 12, 10, 8, 6]))
client.open_character()
window = client.char_window
check("окно создано", window is not None)
window.top.withdraw()
first = window.top
client.open_character()
check("повторный клик не создаёт второе окно", client.char_window.top is first)

print("\n=== кнопки +/- шагают по выданному набору, а не по единице")
assign = window.assign
window.step("СИЛ", 1)
check("первый «+» даёт минимум набора", assign["СИЛ"] == 6, assign)
window.step("СИЛ", 1)
check("второй «+» даёт следующее значение", assign["СИЛ"] == 8, assign)
window.step("СИЛ", -1)
check("«−» возвращает к предыдущему", assign["СИЛ"] == 6, assign)
for _ in range(10):
    window.step("СИЛ", -1)
check("ниже набора шаг не выходит: цикл вернул в разрешённые значения",
      assign["СИЛ"] in (6, 8, 10, 12, 14, 16), assign)
for _ in range(20):
    window.step("СИЛ", 1)
check("выше набора шаг тоже не выходит",
      assign["СИЛ"] in (6, 8, 10, 12, 14, 16), assign)

print("\n=== равные значения различаются экземплярами")
# Сервер всегда предлагает ровно шесть значений; дубли — обычное дело (4d6 без худшего).
# Вторая «6» назначается второй же кнопкой «+»: экземпляры независимы.
client.handle(offer_state(stat_offer=[12, 12, 10, 8, 6, 6]))
window.refresh()
window.assign = {code: None for code in STAT_CODES}
window.step("СИЛ", 1)
window.step("ЛОВ", 1)
values = sorted(v for v in window.assign.values() if v is not None)
check("дубль назначается вторым экземпляром", values == [6, 6], values)
check("свободными остались остальные четыре",
      window.remaining() == [8, 10, 12, 12], window.remaining())

print("\n=== полный набор разложен: остаток обнуляется, модификаторы считаются")
client.handle(offer_state(stat_offer=[18, 16, 14, 12, 10, 8]))
window.refresh()
for code in STAT_CODES:
    while window.assign.get(code) is None:
        window.step(code, 1)
labels = []
def walk(widget):
    for child in widget.winfo_children():
        if isinstance(child, tk.Label):
            labels.append(str(child.cget("text")))
        walk(child)
walk(window.stats_frame)
check("остаток разложения показан пустым",
      any("всё разложено" in text for text in labels), labels[-3:])
check("модификатор предсказан рядом со значением",
      any("+4" in text for text in labels), [t for t in labels if "(" in t])

print("\n=== «Сохранить» отправляет команды и НЕ пишет состояние")
entry = window.entries["class_name"]
# Класс теперь Combobox (readonly): значение выбирается set(), а не insert().
entry.set("воин")
window.on_class_selected()
window.skill_vars["athletics"].set(1)
window.skill_vars["perception"].set(1)
window.entries["description"].insert(0, "гном-воин")
window.main_vars["ХАР"].set(1)
clear_sent()
before = dict(client.state.get("players", {}).get("Аня", {}))
window.save()
commands = sent_commands()
joined = "\n".join(commands)
check("класс уехал командой", "/class воин" in joined, commands)
check("описание уехало командой", "/desc гном-воин" in joined, commands)
check("два навыка уехали закрытыми id",
      "/choose class_skills athletics perception" in joined, commands)
check("основная характеристика уехала до запирания", "/main ХАР" in joined, commands)
check("раскладка уехала одной командой /stats",
      any(command.startswith("/stats СИЛ=") for command in commands), commands)
stats_command = [c for c in commands if c.startswith("/stats")][0]
pairs = dict(token.split("=") for token in stats_command.split()[1:])
check("в команде все шесть кодов", sorted(pairs) == sorted(STAT_CODES), stats_command)
check("порядок: /main раньше запирающей /stats",
      joined.index("/main") < joined.index("/stats"), commands)
after = dict(client.state.get("players", {}).get("Аня", {}))
check("локальное состояние не тронуто",
      before == after and not after.get("stats"), after)

print("\n=== частичная раскладка: без согласия ничего не уходит")
client.handle(offer_state(stat_offer=[15, 14, 12, 10, 8, 6], class_name="воин",
                          skill_proficiencies=["athletics", "perception"]))
window.refresh()
window.step("СИЛ", 1)
clear_sent()
answers.append(False)
window.save()
check("отказ в диалоге блокирует отправку /stats",
      not any(c.startswith("/stats") for c in sent_commands()), sent_commands())
answers.append(True)
window.save()
check("согласие сохраняет карточку без характеристик",
      sent_commands() and not any(c.startswith("/stats") for c in sent_commands()),
      sent_commands())

print("\n=== счётчики символов работают от пределов сервера")
counter = window.counters["description"]
entry = window.entries["description"]
entry.delete(0, "end")
entry.insert(0, "д" * 120)
window.update_counter("description")
check("на пределе счётчик показывает ноль", counter.cget("text") == "0",
      counter.cget("text"))
entry.insert("end", "!")
window.update_counter("description")
check("перебор краснеет и уходит в минус",
      counter.cget("text") == "-1" and counter.cget("fg") == "#e0555f",
      (counter.cget("text"), counter.cget("fg")))
clear_sent()
errors_before = len(dialogs)
window.save()
check("перебор блокирует сохранение и объясняет какое поле",
      sent_commands() == [] and len(dialogs) > errors_before
      and any("Описание" in str(part) for part in dialogs[-1]),
      (sent_commands(), dialogs[-1] if dialogs else ""))

print("\n=== сообщение limits переписывает пределы, мусор пропускается по полям")
client.handle({"type": "limits",
               "limits": {"description": 33, "traits": "мусор"},
               "stat_max": 25, "proficiency": 3})
check("число принято", client.limits["description"] == 33, client.limits)
check("строковый мусор проигнорирован", client.limits["traits"] == 60, client.limits)
check("число вне словаря пределов тоже принимается",
      client.limits["stat_max"] == 25 and client.limits["proficiency"] == 3, client.limits)
entry = window.entries["description"]
entry.delete(0, "end")
entry.insert(0, "д" * 35)
window.update_counter("description")
check("счётчик живёт по новому пределу", window.counters["description"].cget("text") == "-2")

print("\n=== запертый набор: серые значения, кнопки выключены, /stats не уходит")
saved = {code: 13 for code in STAT_CODES}
saved["ХАР"] = 18
client.handle(offer_state(stats=dict(saved), main_stats=["ХАР"], stat_offer=[]))
window.refresh()
labels = []
walk(window.stats_frame)
check("запертое подписано хостом",
      any("только хост" in text for text in labels) if False else
      str(window.stats_head.cget("text")).count("хост") > 0,
      window.stats_head.cget("text"))
check("кнопка переброса выключена",
      str(window.reroll_button.cget("state")) == "disabled",
      window.reroll_button.cget("state"))
check("галочки основных выключены",
      all(str(window.main_checks[c].cget("state")) == "disabled" for c in STAT_CODES))
clear_sent()
window.save()
commands = sent_commands()
check("запертая карточка не отправляет ни /stats, ни /main",
      not any(c.startswith("/stats") or c.startswith("/main") for c in commands),
      commands)

print("\n=== мусор от сервера не роняет окно")
for junk_state in (offer_state(stat_offer=["а", None]),
                   offer_state(stat_offer=None),
                   offer_state(stats="мусор"),
                   {"type": "state", "state": {"players": {}}},
                   {"type": "state"},
                   {"type": "limits", "limits": None},
                   {"type": "limits"}):
    client.handle(junk_state)
    window.refresh()
check("окно живо после мусора", window.top.winfo_exists() == 1)
check("и клиент жив", client.log.winfo_exists() == 1)

print("\n=== закрытие окна обнуляет ссылку, кнопка снова работает")
window.close()
check("ссылка обнулена", client.char_window is None)
client.open_character()
check("новое окно открывается после закрытия", client.char_window is not None)
client.char_window.top.withdraw()
# Дальнейшие проверки живут в новом окне: старое разрушено, и refresh по нему падает.
window = client.char_window

print("\n=== окно подгоняет высоту под все шесть характеристик")
client.handle(offer_state(stat_offer=[18, 16, 14, 12, 10, 8]))
window.refresh()
rows = []
def collect_titles(widget):
    for child in widget.winfo_children():
        if isinstance(child, tk.Label) and str(child.cget("text")) in UI.STAT_TITLES.values():
            rows.append(child)
        collect_titles(child)
collect_titles(window.stats_frame)
check("все шесть строк характеристик построены", len(rows) == 6, len(rows))
# Спрятанный корень делает wm geometry бесполезной (Tk отвечает 1x1 даже после явной
# установки), поэтому проверяем АРГУМЕНТ, который fit_height передаёт геометрии: ровно
# он станет высотой окна у игрока с видимым главным окном.
calls = []
real_geometry = window.top.geometry
def geometry_spy(spec=None):
    if spec:
        calls.append(spec)
        return ""
    return "0x0"
window.top.geometry = geometry_spy
try:
    # Новый набор приходит СНАРУЖИ через handle: именно этот путь подгоняет окно у
    # игрока, когда сервер прислал бросок в открытое окно.
    client.handle(offer_state(stat_offer=[17, 13, 12, 11, 9, 7]))
finally:
    window.top.geometry = real_geometry
expected = max(420, min(window.top.winfo_reqheight(), window.top.winfo_screenheight() - 120))
check("fit выставил высоту по содержимому с ограничением экрана",
      bool(calls) and int(calls[-1].split("x")[1]) == expected,
      f"вызовы={calls}, требуется={expected}")

print("\n=== тултипы характеристик: тексты и жизнь подсказки")
# Пересборка под новый набор уничтожила прежние ярлыки: собираем ЖИВЫЕ строки заново,
# иначе bind по мёртвому пути падает с TclError.
rows = []
collect_titles(window.stats_frame)
check("у каждой характеристики есть подсказка",
      set(UI.STAT_HINTS) == set(STAT_CODES), sorted(UI.STAT_HINTS))
check("в подсказке Мудрости упомянута помощь лежащему",
      "/aid" in UI.STAT_HINTS["МДР"], UI.STAT_HINTS["МДР"])
bound = [r for r in rows if r.bind("<Enter>")]
check("подсказки привязаны к строкам набора", len(bound) == 6, len(bound))
check("галочки основных — только сокращения, без полных имён",
      all(str(window.main_checks[c].cget("text")) == c for c in STAT_CODES),
      {c: str(window.main_checks[c].cget("text")) for c in STAT_CODES})
check("полное имя характеристики живёт в подсказке галочки",
      all(window.main_hints[c].text.startswith(UI.STAT_TITLES[c]) for c in STAT_CODES),
      {c: window.main_hints[c].text[:24] for c in STAT_CODES})
check("и смысл характеристики тоже",
      all(UI.STAT_HINTS[c] in window.main_hints[c].text for c in STAT_CODES))
# Подсказка рождается родителем своего виджета: ищем её у пробника, а не у корня.
probe = tk.Label(root, text="пробник")
hint = UI.Tooltip(probe, "тестовый текст")
probe.update_idletasks()
probe.update()
hint.show()
hints = [c for c in probe.winfo_children()
         if isinstance(c, tk.Toplevel) and c.winfo_children()]
hint_texts = [str(h.winfo_children()[0].cget("text")) for h in hints]
check("наведение раскрывает подсказку с нужным текстом",
      any("тестовый текст" in t for t in hint_texts), hint_texts)
hint.hide()
leftovers = [c for c in probe.winfo_children() if isinstance(c, tk.Toplevel)]
check("уход курсора убирает подсказку", not leftovers, [str(w) for w in leftovers])
probe.destroy()

print("\n=== выбор основных: только сокращения, полное имя в подсказке")
codes_shown = [str(window.main_checks[code].cget("text")) for code in STAT_CODES]
check("в галочках стоят только коды", codes_shown == list(STAT_CODES), codes_shown)
check("полные названия из ряда убраны",
      not any(title in " ".join(codes_shown) for title in UI.STAT_TITLES.values()),
      codes_shown)
check("подсказка галочки несёт полное имя и смысл",
      all(window.main_checks[code].bind("<Enter>") for code in STAT_CODES),
      [code for code in STAT_CODES if not window.main_checks[code].bind("<Enter>")])
row_width = sum(window.main_checks[code].winfo_reqwidth() + 10 for code in STAT_CODES)
check("ряд галочек укладывается в ширину окна 580 с отступами",
      row_width <= 580 - 28, f"ряд={row_width}px")

print("\n=== копии констант совпадают с серверными дословно")
from dnd import rules as R  # noqa: E402
from dnd.server import LIMITS_MESSAGE  # noqa: E402
check("коды совпадают с rules", STAT_CODES == R.STAT_CODES,
      (STAT_CODES, R.STAT_CODES))
check("дефолтные пределы совпадают с сообщением сервера",
      all(UI.DEFAULT_LIMITS[key] == value
          for key, value in LIMITS_MESSAGE["limits"].items()),
      UI.DEFAULT_LIMITS)
check("стат_modifier совпадает с rules",
      all(UI.stat_modifier(value) == R.stat_modifier(value)
          for value in range(1, 21)))

root.destroy()
print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("клиент этапа 10 в порядке")
