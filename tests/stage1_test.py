import asyncio
import json
import os
import socket
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)

TMP = tempfile.mkdtemp(prefix="dnd_stage1_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import prompt as P, state as S  # noqa: E402
from dnd.server import GameServer, SHEET_COMMANDS  # noqa: E402

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


print("\n=== A. state.py: схема и миграция")
p = dict(S.PLAYER_DEFAULTS)
check("новые поля есть", {"traits", "skills", "mood"} <= set(p), sorted(p))
check("все текстовые поля имеют предел",
      set(S.PLAYER_TEXT_LIMITS) == {f for f, v in S.PLAYER_DEFAULTS.items()
                                    if isinstance(v, str)}
      # mana_alias и spell_stat заполняет профиль класса, size (этап 25, шаг 3) —
      # clean_size. Все три хранят ЗАКРЫТОЕ слово, а не текст игрока: длина ограничена
      # самим набором значений, и предел в PLAYER_TEXT_LIMITS был бы мёртвой строкой,
      # обещающей обрезку там, где обрезать нечего.
      - {"mana_alias", "spell_stat", "size", "fighting_style", "arcane_tradition"},
      S.PLAYER_TEXT_LIMITS)

old = {"round": 3, "story": "было", "players": {"Аня": {"description": "плут", "hp": 7, "max_hp": 10,
                                                        "conditions": ""}},
       "history": [{"round": 1, "actions": {}, "rolls": {}, "story": "s"}], "digest": "", "premise": ""}
S.normalize(old)
aня = old["players"]["Аня"]
check("старый сейв дополнен traits/skills/mood",
      aня["traits"] == "" and aня["skills"] == "" and aня["mood"] == "", aня)
check("старые поля не потеряны", aня["description"] == "плут" and aня["hp"] == 7, aня)

long_state = {"players": {"Б": {"description": "д" * 999, "traits": "х" * 999, "skills": "у" * 999,
                                "conditions": "с" * 999, "mood": "н" * 999,
                                # Этап 10: класс — обычное ограниченное текстовое поле,
                                # поэтому длинное значение обязано обрезаться, как остальные.
                                "class_name": "к" * 999,
                                "hp": 5, "max_hp": 10}}}
S.normalize(long_state)
b = long_state["players"]["Б"]
check("длины обрезаны по PLAYER_TEXT_LIMITS",
      all(len(b[f]) == S.PLAYER_TEXT_LIMITS[f] for f in S.PLAYER_TEXT_LIMITS),
      {f: len(b[f]) for f in S.PLAYER_TEXT_LIMITS})

junk = {"players": {"В": {"description": None, "traits": 5, "skills": ["a"], "mood": {},
                          "hp": "нет", "max_hp": 0}}}
S.normalize(junk)
v = junk["players"]["В"]
check("мусорные типы заменены дефолтами",
      v["description"] == "" and v["traits"] == "" and v["skills"] == "" and v["mood"] == "", v)
check("max_hp зажат снизу, hp пересчитан", v["max_hp"] == 1 and 0 <= v["hp"] <= 1, v)

print("\n=== B. prompt.py: блок игроков и ROLE")
check("ROLE велит обращаться по имени", "по имени" in P.ROLE)
check("ROLE упоминает характер и умения", "характер" in P.ROLE and "умения" in P.ROLE)
check("ROLE запрещает решать за игрока", "Не решай за игрока" in P.ROLE)

players = {"Аня": {"description": "гном-плут", "traits": "недоверчивая", "skills": "взлом, скрытность",
                   "conditions": "", "mood": "", "hp": 7, "max_hp": 10},
           "Борис": {"description": "", "traits": "", "skills": "", "conditions": "", "mood": "",
                     "hp": 10, "max_hp": 10}}
block = P.players_block(players)
print("   ---\n   " + block.replace("\n", "\n   ") + "\n   ---")
check("не JSON", "{" not in block and '"' not in block, block)
check("имя и HP на месте", "Аня — 7/10 HP" in block, block)
check("умения подписаны", "умения: взлом, скрытность" in block)
check("пустые поля пропущены", "состояние" not in block and "настроение" not in block)
check("игрок без карточки не ломает блок", "Борис — 10/10 HP" in block, block)

as_json = f"Игроки: {json.dumps(players, ensure_ascii=False)}"
check(f"строки дешевле JSON: {P.estimate_tokens(block)} против {P.estimate_tokens(as_json)} токенов",
      P.estimate_tokens(block) < P.estimate_tokens(as_json))
check("пустой словарь не падает", P.players_block({}) == "Игроки: пока никого")
check("не-словарь не падает", P.players_block(None) == "Игроки: пока никого")
check("мусор внутри не падает", "Аня" in P.players_block({"Аня": players["Аня"], "Х": "строка"}))

built, _ = P.build({"players": players, "story": "сцена", "history": [], "digest": "", "premise": ""},
                   {"Аня": "лезу в окно"}, {"Аня": 14})
check("блок игроков попал в промпт", "умения: взлом, скрытность" in built)
check("бюджет соблюдён", P.estimate_tokens(built) < 16000, P.estimate_tokens(built))

print("\n=== C. server.py: команды карточки")


class FakeWriter:
    def __init__(self):
        self.sent = []

    def write(self, data):
        self.sent.append(json.loads(data.decode()))

    async def drain(self):
        pass

    def last(self):
        return self.sent[-1] if self.sent else None


async def scenario():
    srv = GameServer("тест-модель")
    srv.state = S.default_state()
    w = FakeWriter()
    srv.clients[w] = "Аня"
    srv.state["players"]["Аня"] = dict(S.PLAYER_DEFAULTS)

    await srv.handle(w, "Аня", {"command": "/skills"})
    check("без аргумента показывает 'не задано'", "не задано" in w.last()["message"], w.last())

    await srv.handle(w, "Аня", {"command": "/skills взлом, скрытность, убеждение"})
    check("умения записаны", srv.state["players"]["Аня"]["skills"] == "взлом, скрытность, убеждение",
          srv.state["players"]["Аня"])
    check("сейв на диске обновлён",
          "взлом" in open(os.environ["DND_SAVE"], encoding="utf-8").read())

    await srv.handle(w, "Аня", {"command": "/skills"})
    check("теперь показывает заданное", "взлом" in w.last()["message"], w.last())

    await srv.handle(w, "Аня", {"command": "/desc   гном\t\tплут   с   пробелами  "})
    check("пробелы и табы схлопнуты", srv.state["players"]["Аня"]["description"] == "гном плут с пробелами",
          repr(srv.state["players"]["Аня"]["description"]))

    await srv.handle(w, "Аня", {"command": "/traits " + "х" * 900})
    check("длина обрезана лимитом сервера",
          len(srv.state["players"]["Аня"]["traits"]) == S.PLAYER_TEXT_LIMITS["traits"],
          len(srv.state["players"]["Аня"]["traits"]))

    await srv.handle(w, "Аня", {"command": "/sheet"})
    report = w.last()["message"]
    check("/sheet показывает все три поля",
          all(label in report for _, label in SHEET_COMMANDS.values()), report)

    before = dict(srv.state["players"]["Аня"])
    await srv.handle(w, "Аня", {"command": "/desc"})
    check("показ без аргумента ничего не портит", srv.state["players"]["Аня"] == before)

    w2 = FakeWriter()
    srv.clients[w2] = "Борис"
    await srv.handle(w2, "Борис", {"command": "/desc воин"})
    check("незарегистрированный игрок получает ошибку, а не падение",
          w2.last()["type"] == "error", w2.last())

    # Аня за столом одна (Борис подключён, но карточки у него нет), поэтому её заявка
    # сразу последняя и раунд уходит в генерацию сам — искать её в srv.actions уже поздно.
    # Что она стала ЗАЯВКОЙ, а не командой, видно по отыгранному раунду.
    await srv.handle(w, "Аня", {"command": "не команда, а действие"})
    check("обычный текст по-прежнему становится заявкой",
          srv.state["history"][-1]["actions"].get("Аня") == "не команда, а действие",
          srv.state["history"][-1]["actions"])

    await srv.handle(w, "Аня", {"command": "/descriptions что-то"})
    # Опечатка в слеш-команде больше НЕ становится действием: живой сейв показал, что
    # «/gevigear» уходил рассказчику и тот «сломал» предмет, которого не было. Теперь —
    # ошибка с подсказкой ближайших команд.
    errs = [m for m in w.sent if m.get("type") == "error"]
    check("опечатка в команде возвращает ошибку с подсказкой",
          errs and "Не знаю команду" in errs[-1]["message"]
          and "/desc" in errs[-1]["message"], errs[-1] if errs else "нет ошибок")

    from dnd.server import HELP_TEXT
    check("/help перечисляет новые команды",
          all(k in HELP_TEXT for k in SHEET_COMMANDS) and "/sheet" in HELP_TEXT, HELP_TEXT)

    check("карточка ушла в промпт после команд",
          "умения: взлом" in P.players_block(srv.state["players"]))


asyncio.run(scenario())

print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("этап 1: серверная часть в порядке")
