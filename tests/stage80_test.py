# -*- coding: utf-8 -*-
"""Этап 80: противники двигаются детерминированным AI без запроса к модели."""
import asyncio
import ast
import copy
import os
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)

TMP = tempfile.mkdtemp(prefix="dnd_stage80_")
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


def hero(hp=10):
    return dict(S.new_player(), hp=hp, max_hp=10)


def foe(pos, ranged=False, speed=3, conditions=None):
    return {
        "pos": list(pos), "speed": speed, "is_player": False,
        "hp": 10, "max_hp": 10, "ac": 12, "attack_bonus": 3,
        "damage": "1d4", "ranged": ranged,
        "conditions": list(conditions or []),
    }


def arena(enemies, player_pos=(2, 4), walls=()):
    units = {"Аня": {"pos": list(player_pos), "speed": 6, "is_player": True}}
    units.update(enemies)
    return {
        "active": True, "ready": True, "width": 20, "height": 12,
        "walls": [list(cell) for cell in walls], "terrain": {}, "units": units,
    }


print("\n=== A. чистые профили ближнего и дальнего боя")
players = {"Аня": hero()}
melee = arena({"Гоблин": foe((10, 4))})
before = copy.deepcopy(melee)
melee_moves = AI.plan_enemy_moves(melee, players)
check("ближний враг идёт к ближайшему живому герою",
      melee_moves == [{"name": "Гоблин", "pos": [7, 4],
                       "traits": "сближается, зол"}], melee_moves)
check("чистый планировщик не меняет поле", melee == before, melee)

adjacent = arena({"Гоблин": foe((3, 4))})
check("враг в досягаемости остаётся и намеревается атаковать",
      AI.plan_enemy_moves(adjacent, players)
      == [{"name": "Гоблин", "pos": [3, 4], "traits": "атакует, зол"}])

ranged = arena({"Лучник": foe((15, 4), ranged=True)})
check("дальний враг делает минимальный шаг до законного выстрела",
      AI.plan_enemy_moves(ranged, players)
      == [{"name": "Лучник", "pos": [12, 4],
           "traits": "держит дистанцию, осторожен"}])
ranged_ready = arena({"Лучник": foe((10, 4), ranged=True)})
check("дальний враг не двигается без необходимости",
      AI.plan_enemy_moves(ranged_ready, players)[0]["pos"] == [10, 4])

print("\n=== B. поле, состояния и несколько противников")
blocked = arena({
    "Гоблин": foe((8, 4)),
    "Гоблин 2": foe((8, 5)),
}, walls=((6, 4),))
planned = AI.plan_enemy_moves(blocked, players)
destinations = [tuple(move["pos"]) for move in planned]
check("каждый противник получает ровно одно намерение",
      [move["name"] for move in planned] == ["Гоблин", "Гоблин 2"], planned)
check("AI не предлагает стену и не сталкивает противников",
      (6, 4) not in destinations and len(destinations) == len(set(destinations)), planned)
check("каждый предложенный ход проходит существующую геометрию",
      all(S.validate_move(blocked, move["name"], move["pos"])[0]
          for move in planned), planned)

restrained = arena({"Гоблин": foe(
    (8, 4), conditions=[{"text": "опутан", "rounds": 2}])})
check("состояние движения удерживает врага на месте",
      AI.plan_enemy_moves(restrained, players)[0]["pos"] == [8, 4])
check("без живых целей враг ждёт на месте",
      AI.plan_enemy_moves(melee, {"Аня": hero(0)})
      == [{"name": "Гоблин", "pos": [10, 4], "traits": "ждёт, спокоен"}])


async def controller_scenario():
    print("\n=== C. сервер применяет AI тем же боевым путём")
    srv = GameServer("тест")
    srv.state = S.default_state()
    srv.state["players"]["Аня"] = hero()
    srv.state["battle"] = arena({"Гоблин": foe((10, 4))})
    asked = []

    async def forbidden(*args, **kwargs):
        asked.append((args, kwargs))
        raise AssertionError("готовое поле не должно спрашивать LLM-тактика")

    srv.ask_scene = forbidden
    applied = await srv.run_tactician({}, {}, (), {}, 1)
    check("run_tactician не обращается к модели", asked == [], asked)
    check("сервер применил предложение через прежний контроллер",
          applied and srv.state["battle"]["units"]["Гоблин"]["pos"] == [7, 4],
          srv.state["battle"]["units"]["Гоблин"])
    check("намерение сохранено для реакций, атак и рассказчика",
          srv.enemy_intents.get("Гоблин") == (S.INTENT_CLOSE, S.MOOD_ANGRY),
          srv.enemy_intents)
    check("боевой журнал сохранил прежний формат факта движения",
          any("Гоблин: перешёл → [7,4] (сближается, зол)." in line
              for entry in srv.state["battle_log"]
              for line in entry.get("lines", [])), srv.state["battle_log"])


asyncio.run(controller_scenario())

print("\n=== D. архитектурная граница")
source = open(os.path.join(ROOT, "dnd", "battle", "enemy_ai.py"),
              encoding="utf-8").read()
imports = [node for node in ast.walk(ast.parse(source))
           if isinstance(node, (ast.Import, ast.ImportFrom))]
modules = {node.module or "" for node in imports if isinstance(node, ast.ImportFrom)}
imported = {alias.name for node in imports for alias in node.names}
check("AI не импортирует сервер, state, сеть или LLM",
      not ({"server", "state", "google_backend", "prompt"} & imported) and
      all(module.rsplit(".", 1)[-1]
          not in {"server", "state", "google_backend", "prompt"}
          for module in modules), (modules, imported))
check("публичный фасад сохраняет тождество планировщика",
      S.plan_enemy_moves is AI.plan_enemy_moves)

print(f"\nэтап 80: {'все проверки прошли' if not bad else 'провалено: %d' % len(bad)}"
      f" ({TMP})")
if bad:
    raise SystemExit(1)
