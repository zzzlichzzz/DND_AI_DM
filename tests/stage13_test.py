"""Этап 13: уровни сложности и честный отказ на слеш-опечатки.

Оба изменения пришли из живого сейва одиночной партии:

1. «/gevigear» вместо «/givegear» ушёл рассказчику как действие, и он «сломал» зелье,
   которого механически не существовало. Теперь неизвестная слеш-команда — ошибка
   с подсказкой ближайших, а не заявка. (Самой команды /givegear с этапа 22 нет: сумка
   и снаряжение слиты в одно хранилище с одной командой /give. Проверка от этого не
   потеряла смысла — она про поведение на промах, а не про конкретное слово.)
2. Уровни сложности: порог успеха d20 для всех проверок кода. Низкая 7+, средняя 10+
   (как было), высокая 14+. Хранится в состоянии, действует на спасброски и помощь.
"""
import asyncio
import json
import os
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="dnd_stage13_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import prompt as P, rules as R, state as S  # noqa: E402
from dnd.server import GameServer, HELP_TEXT, KNOWN_COMMANDS, UNCONSCIOUS_ALLOWED, nearest_commands  # noqa: E402

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


def player(**fields):
    return dict(S.new_player(), **fields)


class W:
    def __init__(self):
        self.sent = []

    def write(self, data):
        self.sent.append(json.loads(data.decode()))

    async def drain(self):
        pass

    def of(self, kind):
        return [m for m in self.sent if m.get("type") == kind]

    def last_error(self):
        errs = self.of("error")
        return errs[-1]["message"] if errs else ""


print("\n=== A. таблица сложности и её нормализация в сейве")
check("пороги по решению пользователя: 7 / 10 / 14",
      R.DIFFICULTIES == {"низкая": 7, "средняя": 10, "высокая": 14}, R.DIFFICULTIES)
check("дефолт — средняя, то есть прежняя десятка", R.DEFAULT_DIFFICULTY == "средняя")
check("новое состояние уже со сложностью", S.default_state()["difficulty"] == "средняя")
old = {"players": {}}
S.normalize(old)
check("старый сейв получает сложность по умолчанию", old["difficulty"] == "средняя")
garbage = {"players": {}, "difficulty": "кошмарная"}
S.normalize(garbage)
check("мусорное слово откатывает к средней", garbage["difficulty"] == "средняя")
upper = {"players": {}, "difficulty": "ВЫСОКАЯ"}
S.normalize(upper)
check("регистр не важен", upper["difficulty"] == "высокая")

print("\n=== B. порог применяется к спасброскам через сервер")
srv = GameServer("тест")
srv.state = S.default_state()
w = W()
srv.clients[w] = "Аня"
srv.state["players"]["Аня"] = player()

# Один и тот же бросок 8 при трёх сложностях: провал / провал / успех.
for word, expect_fail in (("средняя", True), ("высокая", True), ("низкая", False)):
    srv.state["difficulty"] = word
    srv.state["players"]["Аня"].update(S.new_player())
    S.apply_hp(srv.state["players"]["Аня"], -10)
    original = R.roll_d20
    R.roll_d20 = lambda rng=None, value=8: value
    try:
        saves = srv.roll_death_saves()
    finally:
        R.roll_d20 = original
    failed = any(r["failures"] > 0 for _n, r in saves)
    check(f"бросок 8 при «{word}»: {'провал' if expect_fail else 'успех'}",
          failed == expect_fail, saves)

print("\n=== C. объявления называют реальный порог, а не десятку")
srv.state["difficulty"] = "низкая"
srv.state["players"]["Аня"] = player()
S.apply_hp(srv.state["players"]["Аня"], -10)
original = R.roll_d20
R.roll_d20 = lambda rng=None, value=8: value
try:
    saves = srv.roll_death_saves()
finally:
    R.roll_d20 = original
name, result = saves[0]
line = srv.hp_line(name, result, source="save")
check("в объявлении порог низкой сложности", "против 7" in line, line)

print("\n=== D. /difficulty по проводу")
async def scenario():
    srv = GameServer("тест")
    srv.state = S.default_state()
    anya = W()
    srv.clients[anya] = "Аня"
    srv.state["players"]["Аня"] = player()
    # Борис подключён и жив: его незаявленная заявка держит раунд от автозапуска,
    # поэтому свободный текст Ани остаётся в очереди и проверяется там.
    boris = W()
    srv.clients[boris] = "Борис"
    srv.state["players"]["Борис"] = player()

    await srv.handle(anya, "Аня", {"command": "/difficulty"})
    check("без аргумента показывает текущую",
          "средняя" in anya.of("system")[-1]["message"], anya.of("system")[-1])
    await srv.handle(anya, "Аня", {"command": "/difficulty ВЫСОКАЯ"})
    check("регистр не важен, сложность записана",
          srv.state["difficulty"] == "высокая", srv.state["difficulty"])
    check("и всем объявлен новый порог",
          "проверки d20 проходят с 14+" in anya.of("system")[-1]["message"],
          anya.of("system")[-1])
    await srv.handle(anya, "Аня", {"command": "/difficulty кошмарная"})
    check("чужое слово отказано с перечислением вариантов",
          "низкая (7+)" in anya.of("error")[-1]["message"], anya.of("error")[-1])
    check("и сложность не изменилась", srv.state["difficulty"] == "высокая")
    await srv.handle(anya, "Аня", {"command": "/difficulty высокая"})
    check("повтор той же сложности без шума",
          any("уже высокая" in m.get("message", "") for m in anya.of("system")),
          anya.of("system")[-1])

    print("\n=== E. помощь и разрешение лежащему")
    check("/difficulty в справке", "/difficulty НИЗКАЯ|СРЕДНЯЯ|ВЫСОКАЯ" in HELP_TEXT)
    check("менять сложность можно и без сознания: это про стол, а не про поступок",
          "/difficulty" in UNCONSCIOUS_ALLOWED)

    print("\n=== F. слеш-опечатка: ошибка с подсказкой, а не действие")
    anya.sent.clear()
    # Живой сейв дал именно «/gevigear». Самой команды /givegear больше нет (этап 22 слил
    # снаряжение и сумку в одно хранилище с одной командой /give), но главное свойство
    # осталось прежним: слеш — явное намерение отдать команду, и промах обязан вернуться
    # ошибкой, а не превратиться в художественное действие с чужими последствиями.
    await srv.handle(anya, "Аня", {"command": "/gevigear Аня зелье лечения"})
    check("опечатка распознана как неизвестная команда",
          "Не знаю команду «/gevigear»" in anya.last_error(), anya.last_error())
    check("заявкой она не стала", srv.actions == {}, srv.actions)
    anya.sent.clear()
    await srv.handle(anya, "Аня", {"command": "/giev Аня зелье лечения"})
    check("близкая опечатка получает подсказку", "/give" in anya.last_error(),
          anya.last_error())
    await srv.handle(anya, "Аня", {"command": "/hpX 5"})
    check("совсем незнакомая тоже отклонена", "Не знаю команду" in anya.last_error(),
          anya.last_error())
    # Борис держит раунд от автозапуска, поэтому заявка Ани остаётся в очереди.
    await srv.handle(anya, "Аня", {"command": "стучу в дверь"})
    check("свободный текст по-прежнему становится действием",
          srv.actions.get("Аня") == "стучу в дверь", srv.actions)
    check("а /quit и прочие живы: ветка ошибки их не трогает",
          KNOWN_COMMANDS and all(k.startswith("/") for k in KNOWN_COMMANDS))

    print("\n=== G. подсказчик ближайших команд")
    check("giev -> give", "/give" in nearest_commands("/giev"),
          nearest_commands("/giev"))
    check("латинская опечатка ловится", "/stats" in nearest_commands("/ststs"),
          nearest_commands("/ststs"))
    check("без совпадений — пусто", nearest_commands("/zzzzzzzz") == [],
          nearest_commands("/zzzzzzzz"))

    print("\n=== H. журнал режется по предложениям, а не посередине слова")
    long_text = ("Первое предложение ровно до сотни символов, чтобы проверить границу. "
                 "Второе предложение обрывается где-то дальше лимита и должно исчезнуть "
                 "целиком вместе с хвостом.") * 3
    cut = S._trim_fact(long_text[:S.FACT_CHARS] if False else " ".join([long_text]), S.FACT_CHARS)
    check("обрез по точке", cut.endswith("."), cut[-40:])
    check("поточнее лимита не вышел", len(cut) <= S.FACT_CHARS, len(cut))
    hard = "а" * S.FACT_CHARS + "точки нет вовсе."
    check("без точки в куске — жёсткий срез", S._trim_fact(hard, S.FACT_CHARS).endswith("а"))
    entry = {"text": " ".join([long_text]), "knows": [], "round": 3}
    cleaned = S.clean_knowledge([entry])[0]
    check("clean_knowledge использует мягкий обрез", cleaned["text"].endswith("."),
          cleaned["text"][-40:])


asyncio.run(scenario())

print("\n=== I. окно настроек в клиенте")
os.environ["DND_CLIENT_SETTINGS"] = os.path.join(TMP, "cs13.json")
import tkinter as tk  # noqa: E402

from ui.client import DndClient  # noqa: E402

root = tk.Tk()
root.withdraw()
client = DndClient(root)
sent = []


class Sock:
    def sendall(self, data):
        sent.append(data.decode())


client.sock = Sock()
client.state = {"difficulty": "средняя", "players": {}}
client.open_settings()
win = client.settings_window
check("окно настроек создано", win is not None)
buttons = client.diff_buttons
check("три кнопки сложности", set(buttons) == {"низкая", "средняя", "высокая"},
      sorted(buttons))
check("активная (средняя) подсвечена",
      str(buttons["средняя"].cget("bg")) == "#4d7cfe", buttons["средняя"].cget("bg"))
buttons["высокая"].invoke()
check("клик отправил /difficulty высокая",
      any("/difficulty высокая" in line for line in sent), sent[-2:])
client.state = {"difficulty": "высокая", "players": {}}
client.handle({"type": "state", "state": client.state})
check("после состояния подсветка переехала на высокую",
      str(buttons["высокая"].cget("bg")) == "#4d7cfe"
      and str(buttons["низкая"].cget("bg")) != "#4d7cfe")
client.open_settings()
check("повторный клик не создаёт второе окно", client.settings_window is win)
client.close_settings()
check("закрытие обнуляет ссылку", client.settings_window is None)
client.open_settings()
check("и окно снова открывается", client.settings_window is not None
      and len(client.diff_buttons) == 3)
root.destroy()

print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("этап 13: сложность и честные команды работают")
