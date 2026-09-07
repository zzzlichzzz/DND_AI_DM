# -*- coding: utf-8 -*-
"""Этап 79: состояния 5e механически действуют на игроков и противников."""
import asyncio
import os
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)

TMP = tempfile.mkdtemp(prefix="dnd_stage79_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import effects as E  # noqa: E402
from dnd import parse as P  # noqa: E402
from dnd import rules as R  # noqa: E402
from dnd import state as S  # noqa: E402
from dnd.server import GameServer  # noqa: E402

bad = []


def check(name, condition, extra=""):
    print(("  OK  " if condition else "  FAIL ") + name
          + (("  " + str(extra)[:220]) if str(extra) else ""))
    if not condition:
        bad.append(name)


class FixedRng:
    def __init__(self, values):
        self.values = list(values)

    def randint(self, low, high):
        return self.values.pop(0) if len(self.values) > 1 else self.values[0]


def entity(*conditions):
    return {"conditions": [{"text": text, "rounds": 2} for text in conditions]}


print("\n=== A. закрытые состояния и безопасное распознавание")
check("русские формы приводятся к трём каноническим состояниям",
      (E.condition_kind("ослеплена"), E.condition_kind("Опутан"),
       E.condition_kind("ПАРАЛИЗОВАНА"))
      == (E.BLINDED, E.RESTRAINED, E.PARALYZED))
check("свободная фраза не включает механику по подстроке",
      E.condition_kind("почти ослеплён вспышкой") is None)
crowded = entity("устал", "мокрый", "запутался", "зол")
E.add_condition(crowded, "парализован", 2)
check("механическое состояние не теряется за четырьмя декоративными",
      E.has_condition(crowded, E.PARALYZED), crowded["conditions"])

print("\n=== B. атаки по правилам 5e")
check("ослеплённый и опутанный атакуют с помехой",
      E.attack_roll_mode(entity("ослеплён"), {}) == R.ROLL_DISADVANTAGE
      and E.attack_roll_mode(entity("опутан"), {}) == R.ROLL_DISADVANTAGE)
check("по ослеплённому, опутанному и парализованному атакуют с преимуществом",
      all(E.attack_roll_mode({}, entity(text)) == R.ROLL_ADVANTAGE
          for text in ("ослеплён", "опутан", "парализован")))
check("преимущество по цели отменяет помеху атакующего",
      E.attack_roll_mode(entity("ослеплён"), entity("опутан")) == R.ROLL_NORMAL)
attacker = {"stats": {"СИЛ": 10}, "conditions": []}
defender = {"hp": 20, "max_hp": 20, "ac": 10, "conditions": [
    {"text": "парализован", "rounds": 2}]}
strike = S.resolve_attack(attacker, defender, rng=FixedRng([8, 12]),
                          roller=lambda _n: 3, distance=1)
check("паралич даёт преимущество и автокрит при попадании с одной клетки",
      strike["ok"] and strike["attack"]["roll"] == 12 and strike["critical"]
      and strike["forced_critical"] and strike["damage_dice"] == [3, 3], strike)
far = S.resolve_attack(attacker, defender, rng=FixedRng([8, 12]),
                       roller=lambda _n: 3, distance=2)
check("дальняя атака по парализованному не получает автокрит",
      far["ok"] and not far["critical"] and far["damage_dice"] == [3], far)

print("\n=== C. движение, действия, реакции и спасброски")
battle = {"width": 8, "height": 8, "walls": [], "terrain": {},
          "units": {"Аня": {"pos": [1, 1], "speed": 6, "is_player": True},
                    "Гоблин": {"pos": [6, 6], "speed": 6, "is_player": False,
                                "hp": 5, "max_hp": 5, "ac": 12,
                                "attack_bonus": 2, "damage": "1d4",
                                "conditions": [{"text": "опутан", "rounds": 2}]}}}
check("опутанный враг не получает доступных клеток",
      S.reachable_cells(battle, "Гоблин") == {})
ok, reason = S.validate_move(battle, "Аня", [2, 1], entity=entity("парализована"))
check("парализованный игрок не может двигаться",
      not ok and reason == E.MOVEMENT_BLOCKED, (ok, reason))
check("паралич запрещает действия и реакции, ослепление только ответную атаку",
      E.blocks_actions(entity("парализован"))
      and E.blocks_reactions(entity("парализован"))
      and not E.can_opportunity_attack(entity("ослеплён"))
      and not E.blocks_actions(entity("ослеплён")))
check("опутывание даёт помеху только спасброску Ловкости",
      E.save_effect(entity("опутан"), R.SAVE_DEX)
      == {"mode": R.ROLL_DISADVANTAGE, "automatic_failure": False})
check("паралич автоматически проваливает спасброски Силы и Ловкости",
      E.save_effect(entity("парализован"), R.SAVE_DEX)["automatic_failure"]
      and E.save_effect(entity("парализован"), R.SAVE_STR)["automatic_failure"])

print("\n=== D. сохранение и серверный вход")
cleaned = S.clean_battle(battle)
check("normalize сохраняет состояния врага, но не дублирует карточку игрока",
      cleaned["units"]["Гоблин"]["conditions"]
      == [{"text": "опутан", "rounds": 2}]
      and "conditions" not in cleaned["units"]["Аня"], cleaned["units"])
parsed = P.parse_scene("### СОСТОЯНИЕ: Гоблин\nослеплён, 2 раунда",
                       ["Аня"], condition_names=["Гоблин"])
check("парсер разрешает врага только как адресата состояния",
      parsed["conditions"] == {"Гоблин": ("ослеплён", 2)}, parsed)
private = P.parse_scene("### ПРЕДМЕТЫ: Гоблин\n+ зелье лечения",
                        ["Аня"], condition_names=["Гоблин"])
check("имя врага не открывает player-only блоки парсера", private["items"] == {}, private)
server = GameServer("тест")
server.state = S.default_state()
server.state["players"]["Аня"] = S.new_player()
server.state["battle"] = cleaned
applied = server.apply_conditions({"Аня": ("парализована", 2),
                                   "Гоблин": ("ослеплён", 2)})
check("сервер одним writer выдаёт состояния игроку и противнику",
      len(applied) == 2
      and E.has_condition(server.state["players"]["Аня"], E.PARALYZED)
      and E.has_condition(server.state["battle"]["units"]["Гоблин"], E.BLINDED),
      applied)
server.expire_conditions()
check("сервер тикает сроки у обеих сторон",
      server.state["players"]["Аня"]["conditions"][0]["rounds"] == 1
      and server.state["battle"]["units"]["Гоблин"]["conditions"][0]["rounds"] == 1)


async def controller_scenario():
    print("\n=== E. реальные серверные контроллеры применяют состояния")
    srv = GameServer("тест")
    srv.state = S.default_state()
    sent = []

    async def capture(_writer, payload):
        sent.append(payload)

    srv.send = capture
    hero = dict(S.new_player(), hp=20, max_hp=20,
                conditions=[{"text": "парализован", "rounds": 2}])
    srv.state["players"]["Аня"] = hero
    foe = dict(S.enemy_stats("Гоблин"), pos=[2, 1], speed=6, is_player=False,
               conditions=[])
    srv.state["battle"] = {
        "active": True, "ready": True, "width": 8, "height": 8,
        "walls": [], "terrain": {}, "fallen": [],
        "units": {"Аня": {"pos": [1, 1], "speed": 6, "is_player": True},
                  "Гоблин": foe},
    }
    before = foe["hp"]
    await srv.attack_cmd(None, "Аня", "Гоблин")
    check("паралич отклоняет команду атаки до траты действия и урона",
          sent and "парализован" in sent[-1].get("message", "")
          and not srv.acted_this_round and foe["hp"] == before,
          (sent, srv.acted_this_round, foe["hp"]))

    hero["conditions"] = []
    foe["conditions"] = [{"text": "парализован", "rounds": 2}]
    before = hero["hp"]
    check("парализованный противник пропускает серверную атаку",
          await srv.enemy_attacks() == [] and hero["hp"] == before, hero["hp"])

    hero["conditions"] = [{"text": "парализован", "rounds": 2}]
    foe["conditions"] = []
    foe["pos"] = [6, 6]
    outcome = await srv.deal_area(
        hero, "Маг", {"spell": "Проверка", "damage": 8,
                      "damage_kind": "огненный", "radius": 1,
                      "friendly_fire": True, "save_stat": "СИЛ"}, [1, 1])
    check("паралич даёт автоматический провал реального спасброска и полный урон",
          outcome == [("Аня", 8, False, False)] and hero["hp"] == before - 8,
          (outcome, hero["hp"]))


asyncio.run(controller_scenario())

print(f"\nэтап 79: {'все проверки прошли' if not bad else 'провалено: %d' % len(bad)}"
      f" ({TMP})")
sys.exit(1 if bad else 0)
