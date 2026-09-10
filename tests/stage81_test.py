# -*- coding: utf-8 -*-
"""Этап 81: мораль противников и отступление поверх детерминированного AI."""
import asyncio
import copy
import json
import os
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)

TMP = tempfile.mkdtemp(prefix="dnd_stage81_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import state as S  # noqa: E402
from dnd.battle import enemy_ai as AI  # noqa: E402
from dnd.server import GameServer  # noqa: E402

bad = []


def check(name, condition, extra=""):
    print(("  OK  " if condition else "  FAIL ") + name
          + (("  " + str(extra)[:240]) if str(extra) else ""))
    if not condition:
        bad.append(name)


class FixedRng:
    def __init__(self, *rolls):
        self.rolls = list(rolls)
        self.calls = 0

    def randint(self, low, high):
        self.calls += 1
        value = self.rolls.pop(0)
        assert low <= value <= high
        return value


def hero():
    return dict(S.new_player(), hp=20, max_hp=20)


def foe(pos, hp=10, top=10, save=0, source="обычный", morale=None):
    unit = {
        "pos": list(pos), "speed": 3, "is_player": False,
        "hp": hp, "max_hp": top, "ac": 12, "attack_bonus": 3,
        "save": save, "damage": "1d4", "ranged": False,
        "source": source, "conditions": [],
    }
    if morale is not None:
        unit["morale"] = morale
    return unit


def arena(enemies, fallen=()):
    units = {"Аня": {"pos": [4, 4], "speed": 6, "is_player": True}}
    units.update(enemies)
    return {
        "active": True, "ready": True, "width": 15, "height": 15,
        "walls": [], "terrain": {}, "units": units, "fallen": list(fallen),
    }


print("\n=== A. причины и проверка морали")
healthy = arena({"Гоблин": foe((5, 4)), "Орк": foe((6, 4))})
check("здоровый отряд не проверяет мораль", AI.morale_causes(healthy) == ())
half = arena({"Гоблин": foe((5, 4), hp=4), "Орк": foe((6, 4), hp=6)})
check("половина общего запаса HP включает проверку",
      AI.morale_causes(half) == (AI.MORALE_HALF_HP,), AI.morale_causes(half))
leader = arena({"Гоблин": foe((5, 4))}, fallen=[
    {"name": "Главарь", "source": "вожак", "max_hp": 20,
     "ranged": False, "nature": S.NATURE_THINKING},
])
check("потеря вожака является отдельной причиной",
      AI.MORALE_LEADER_FALLEN in AI.morale_causes(leader), AI.morale_causes(leader))

rng = FixedRng(4, 18)
reports = AI.apply_morale_checks(half, rng)
check("провал сохраняет сломленную мораль",
      reports[0]["name"] == "Гоблин" and not reports[0]["ok"]
      and AI.morale_broken(half["units"]["Гоблин"]), reports)
check("успех не заставляет второго врага бежать",
      reports[1]["name"] == "Орк" and reports[1]["ok"]
      and not AI.morale_broken(half["units"]["Орк"]), reports)
before = copy.deepcopy(half)
again = AI.apply_morale_checks(half, rng)
check("одна причина не перебрасывается каждый раунд",
      again == [] and rng.calls == 2 and half == before, (again, rng.calls))

print("\n=== B. бегство использует прежнюю геометрию")
broken = arena({"Гоблин": foe((5, 4), morale={
    "broken": True, "checked": [AI.MORALE_HALF_HP]})})
before = copy.deepcopy(broken)
move = AI.plan_enemy_moves(broken, {"Аня": hero()})[0]
check("сломленный враг использует весь безопасный путь от героя",
      move == {"name": "Гоблин", "pos": [8, 4],
               "traits": "отступает, напуган"}, move)
check("планирование бегства не мутирует поле", broken == before)
blocked = arena({"Гоблин": foe((5, 4), morale={"broken": True, "checked": []})})
blocked["walls"] = [[x, y] for x in range(15) for y in range(15)
                    if [x, y] != [5, 4] and [x, y] != [4, 4]]
standing = AI.plan_enemy_moves(blocked, {"Аня": hero()})[0]
check("зажатый беглец ждёт и не получает ложное намерение атаки",
      standing["pos"] == [5, 4] and standing["traits"] == "ждёт, напуган", standing)

print("\n=== C. сохранение и единый writer смерти")
field = arena({"Вожак": foe((7, 4), hp=25, top=25, source="вожак")})
S.apply_unit_hp(field, "Вожак", -99)
check("павший хранит исходный max_hp для общего порога морали",
      field["fallen"][0].get("max_hp") == 25, field["fallen"])
saved = S.clean_battle({**broken, "fallen": field["fallen"]})
check("сломленная мораль и HP павшего переживают normalize",
      AI.morale_broken(saved["units"]["Гоблин"])
      and saved["fallen"][0].get("max_hp") == 25, saved)
check("старый сейв без морали остаётся законным",
      "morale" not in S.clean_battle(healthy)["units"]["Гоблин"])


class W:
    def __init__(self):
        self.sent = []

    def write(self, data):
        self.sent.append(data)

    async def drain(self):
        pass


async def controller_scenario():
    print("\n=== D. серверный путь, реакции и атаки")
    srv = GameServer("тест")
    srv.state = S.default_state()
    srv.state["players"]["Аня"] = hero()
    srv.state["battle"] = broken
    srv.state["scene_type"] = "бой"
    writer = W()
    srv.clients[writer] = "Аня"
    asked = []

    async def forbidden(*args, **kwargs):
        asked.append((args, kwargs))
        raise AssertionError("мораль не требует LLM")

    srv.ask_scene = forbidden
    await srv.run_tactician({}, {}, (), {}, 1)
    check("сервер применяет бегство без обращения к модели", asked == []
          and srv.state["battle"]["units"]["Гоблин"]["pos"] == [8, 4], asked)
    reactions = await srv.resolve_reactions()
    check("отступление проходит через существующие провоцированные реакции",
          reactions and reactions[0][:2] == ("Аня", "Гоблин"), reactions)
    attacks = await srv.enemy_attacks()
    check("сломленный враг не атакует после отхода", attacks == [], attacks)
    check("намерение и настроение доступны сетевому состоянию",
          srv.enemy_intents["Гоблин"] == (S.INTENT_RETREAT, S.MOOD_AFRAID),
          srv.enemy_intents)


asyncio.run(controller_scenario())


async def tcp_scenario():
    print("\n=== E. настоящий TCP и сохранение")
    srv = GameServer("тест")
    server = await asyncio.start_server(srv.add_client, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    reader, writer = await asyncio.open_connection("127.0.0.1", port)

    async def recv():
        return json.loads((await asyncio.wait_for(reader.readline(), 2)).decode("utf-8"))

    try:
        hello = await recv()
        writer.write((json.dumps({"name": "Аня"}, ensure_ascii=False) + "\n").encode("utf-8"))
        await writer.drain()
        await recv()  # initial state
        await recv()  # connection system message

        srv.state["players"]["Аня"].update(hp=20, max_hp=20)
        srv.state["battle"] = arena({"Гоблин": foe((5, 4), morale={
            "broken": True, "checked": [AI.MORALE_HALF_HP]})})
        srv.state["scene_type"] = "бой"
        asked = []

        async def forbidden(*args, **kwargs):
            asked.append((args, kwargs))
            raise AssertionError("сетевое отступление не требует LLM")

        srv.ask_scene = forbidden
        await srv.run_tactician({}, {}, (), {}, 1)
        await srv.send_state()
        messages = []
        while True:
            try:
                messages.append(await asyncio.wait_for(recv(), 0.2))
            except asyncio.TimeoutError:
                break
        state_message = next((message for message in messages
                              if message.get("type") == "state"), None)
        unit = (((state_message or {}).get("state") or {}).get("battle") or {}) \
            .get("units", {}).get("Гоблин", {})
        check("TCP-клиент получает позицию и сломленную мораль",
              asked == [] and unit.get("pos") == [8, 4]
              and AI.morale_broken(unit), (asked, messages))
        persisted = S.load_state()
        saved_unit = persisted["battle"]["units"]["Гоблин"]
        check("сетевое отступление сохранено на диск",
              saved_unit.get("pos") == [8, 4] and AI.morale_broken(saved_unit),
              saved_unit)
        check("TCP handshake сохранил прежний протокол",
              hello.get("type") == "hello", hello)
    finally:
        writer.close()
        await writer.wait_closed()
        server.close()
        await server.wait_closed()


asyncio.run(tcp_scenario())

print(f"\nэтап 81: {'все проверки прошли' if not bad else 'провалено: %d' % len(bad)}"
      f" ({TMP})")
if bad:
    raise SystemExit(1)
