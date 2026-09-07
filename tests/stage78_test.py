# -*- coding: utf-8 -*-
"""Этап 78: преимущество и помеха принадлежат общим правилам d20."""
import os
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)

TMP = tempfile.mkdtemp(prefix="dnd_stage78_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import rules as R  # noqa: E402
from dnd import state as S  # noqa: E402

bad = []


def check(name, condition, extra=""):
    print(("  OK  " if condition else "  FAIL ") + name
          + (("  " + str(extra)[:180]) if str(extra) else ""))
    if not condition:
        bad.append(name)


class FixedRng:
    def __init__(self, values):
        self.values = list(values)

    def randint(self, low, high):
        if len(self.values) > 1:
            return self.values.pop(0)
        return self.values[0]


def hero():
    player = S.new_player()
    player["stats"] = {"СИЛ": 16, "ЛОВ": 12, "ТЕЛ": 10,
                       "ИНТ": 10, "МДР": 14, "ХАР": 10}
    player["main_stats"] = ["СИЛ"]
    return player


print("\n=== A. закрытые режимы и выбор d20")
check("три режима имеют стабильные значения",
      (R.ROLL_NORMAL, R.ROLL_ADVANTAGE, R.ROLL_DISADVANTAGE)
      == ("normal", "advantage", "disadvantage"))
normal = R.roll_d20_mode(FixedRng([7, 19]))
check("обычный режим кидает один кубик", normal == {"roll": 7, "rolls": [7]}, normal)
advantage = R.roll_d20_mode(FixedRng([4, 17]), R.ROLL_ADVANTAGE)
check("преимущество выбирает больший из двух",
      advantage == {"roll": 17, "rolls": [4, 17]}, advantage)
disadvantage = R.roll_d20_mode(FixedRng([4, 17]), R.ROLL_DISADVANTAGE)
check("помеха выбирает меньший из двух",
      disadvantage == {"roll": 4, "rolls": [4, 17]}, disadvantage)
cancelled = R.combine_roll_modes(R.ROLL_ADVANTAGE, R.ROLL_DISADVANTAGE)
check("любое число преимуществ и помех взаимно отменяются", cancelled == R.ROLL_NORMAL,
      cancelled)
check("одинаковые источники не складываются в третий кубик",
      R.combine_roll_modes(R.ROLL_ADVANTAGE, R.ROLL_ADVANTAGE) == R.ROLL_ADVANTAGE)
check("неизвестный режим не меняет старый обычный бросок",
      R.roll_d20_mode(FixedRng([9, 20]), "ошибка") == {"roll": 9, "rolls": [9]})

print("\n=== B. общая проверка и действие")
tested = R.check(hero(), R.AID, 15, FixedRng([4, 17]), mode=R.ROLL_ADVANTAGE)
check("check считает итог от выбранного кубика, но показывает оба",
      tested["roll"] == 17 and tested["rolls"] == [4, 17]
      and tested["mode"] == R.ROLL_ADVANTAGE and tested["total"] == 19
      and tested["ok"], tested)
action = R.action_roll(hero(), "вломлюсь в дверь", FixedRng([18, 3]),
                       mode=R.ROLL_DISADVANTAGE)
check("помеха действует на внебоевой action_roll",
      action["roll"] == 3 and action["rolls"] == [18, 3]
      and action["mode"] == R.ROLL_DISADVANTAGE and action["total"] == 8, action)

print("\n=== C. атаки и спасброски")
attack = R.attack_check(hero(), 16, rng=FixedRng([5, 20]),
                        mode=R.ROLL_ADVANTAGE)
check("атака критует по выбранной натуральной 20",
      attack["ok"] and attack["crit_success"] and attack["roll"] == 20
      and attack["rolls"] == [5, 20], attack)
blocked_crit = R.attack_check(hero(), 5, rng=FixedRng([20, 2]),
                              mode=R.ROLL_DISADVANTAGE)
check("невыбранная натуральная 20 не превращает атаку в крит",
      blocked_crit["roll"] == 2 and not blocked_crit["crit_success"]
      and blocked_crit["ok"], blocked_crit)
saved = R.save_check(None, 14, rng=FixedRng([16, 4]), bonus=1,
                     mode=R.ROLL_DISADVANTAGE)
check("готовый бонус врага совместим с помехой спасброска",
      saved["roll"] == 4 and saved["rolls"] == [16, 4]
      and saved["modifier"] == 1 and saved["total"] == 5 and not saved["ok"], saved)

print("\n=== D. весь разбор атаки принимает режим без новой механики")
foe = {"hp": 10, "max_hp": 10, "ac": 15, "attack_bonus": 2, "damage": "1d6"}
strike = S.resolve_attack(hero(), foe, rng=FixedRng([3, 18]), roller=lambda n: 4,
                          mode=R.ROLL_ADVANTAGE)
check("resolve_attack передаёт режим владельцу d20",
      strike["ok"] and strike["attack"]["rolls"] == [3, 18]
      and strike["attack"]["mode"] == R.ROLL_ADVANTAGE, strike)

print(f"\nэтап 78: {'все проверки прошли' if not bad else 'провалено: %d' % len(bad)}"
      f" ({TMP})")
sys.exit(1 if bad else 0)
