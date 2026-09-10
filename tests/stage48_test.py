"""Этап 48: атака и урон — бонус попадания, прибавка урона и сам удар.

Из dnd/state.py в dnd/battle/calcs.py вынесены три имени: attack_hit_bonus (бонус
к броску попадания числом), damage_bonus (прибавка к урону) и resolve_attack
(разыгрывание одного удара: бросок попадания, крит, кубики урона). Это нижний
слой пакета dnd/battle, как stats и intent: знает правила броска (rules),
карточку героя и боевые числа юнита (.stats), но не поле боя (geometry, field),
не намерения (intent) и не состояние (state).

ГРАНИЦА. Дальность и прямая видимость этапом 50 перенесены в motion.py;
attacks_view, weapon_ammo и apply_unit_hp этапом 51 — в combat.py.
Здесь только разложенный результат броска: здоровье применяет тот, кто знает,
кого бьют. Фасад dnd/state.py пере-экспортирует троицу, и сервер, промпт и
витрина продолжают звать её через фасад, как звали.

Дословность тел доказана ВНЕ этого набора (MEASUREMENTS, раздел 5): дамп AST
и дословный текст 3/3 имён против снимка дерева ДО переноса и дифференциальный
транскрипт — один sha256 на прошлом дереве и на новом. Здесь проверяются состав,
дом, граница слоя, связки вызовов и поведение через фасад dnd.state.

Ни одного сетевого запроса и ни одного окна Tk.
"""

import ast
import os
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

TMP = tempfile.mkdtemp(prefix="dnd_stage48_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import state as S  # noqa: E402
from dnd.battle import calcs  # noqa: E402
from _sources import SRC  # noqa: E402

bad = []


def check(name, cond, extra=""):
    mark = "  OK  " if cond else "  FAIL "
    print(mark + name + ("   " + str(extra) if extra else ""))
    if not cond:
        bad.append(name)


def top_names(path):
    tree = SRC.tree(path)
    names = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.append(node.name)
        elif isinstance(node, ast.Assign):
            names.extend(t.id for t in node.targets if isinstance(t, ast.Name))
    return names


def import_modules(path):
    """Только МОДУЛИ импорта (from X import n даёт X, а не n)."""
    out = set()
    for node in ast.walk(SRC.tree(path)):
        if isinstance(node, ast.Import):
            for a in node.names:
                out.add(a.name)
        elif isinstance(node, ast.ImportFrom):
            prefix = "." * node.level
            if node.module:
                out.add(prefix + node.module)
            else:
                for a in node.names:
                    out.add(prefix + a.name)
    return out


def imports_of(path):
    """Модули и отдельные имена импорта; `from . import X` раскрывается в `.X`."""
    out = set()
    for node in ast.walk(SRC.tree(path)):
        if isinstance(node, ast.Import):
            for a in node.names:
                out.add(a.name)
        elif isinstance(node, ast.ImportFrom):
            prefix = "." * node.level
            if node.module:
                out.add(prefix + node.module)
            for a in node.names:
                out.add(prefix + a.name)
    return out


def inside_only(path):
    std = set(sys.stdlib_module_names)
    return {m for m in import_modules(path) if (m.lstrip(".").split(".")[0] or m) not in std}


def real_decls(name):
    """Настоящие объявления имени во всём пакете: def и не-фасадные присваивания."""
    total = 0
    for path, tree in SRC.trees():
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
                total += 1
            elif isinstance(node, ast.Assign) and len(node.targets) == 1 \
                    and isinstance(node.targets[0], ast.Name) \
                    and node.targets[0].id == name:
                value = node.value
                if isinstance(value, ast.Attribute) and value.attr == name:
                    continue
                total += 1
    return total


ROSTER = ["attack_hit_bonus", "damage_bonus", "resolve_attack"]

print("\n=== A. состав модуля поимённо и по порядку")
got = top_names("dnd/battle/calcs.py")
check("состав calcs.py ровно три имени боя", got == ROSTER, got)
check("фасад state видит те же объекты",
      all(getattr(S, n) is getattr(calcs, n) for n in ROSTER))
check("определены ровно один раз во всём пакете",
      all(SRC.defs(n) == 1 for n in ROSTER))
check("объявлены дословным телом, без фасадных копий",
      all(real_decls(n) == 1 for n in ROSTER))
check("дом каждого имени — dnd/battle/calcs.py",
      all(SRC.module_of(n) == "dnd/battle/calcs.py" for n in ROSTER))
importers = [p for p in SRC.files()
             if any(a in imports_of(p) for a in ("calcs", ".calcs", "battle.calcs"))]
# Этап 51: верхний слой боя (combat.py) спрашивает бонус попадания у calcs — свой
# же пакет. Снаружи пакета дверь по-прежнему одна — фасад state.
check("calcs импортирует только state.py (фасад) и верхний слой боя (combat)",
      importers == ["dnd/battle/combat.py", "dnd/state.py"], importers)

print("\n=== B. слой")
deps = inside_only("dnd/battle/calcs.py")
check("зависимости ровно: правила, эффекты, карточка и боевые числа юнита",
      deps == {"..effects", "..rules", "..vitals", ".stats",
               "..class_features", "class_features",
               "effects", "rules", "vitals"},
      sorted(deps))
check("наверх (state, server) и вниз по пакету (поле, геометрия, намерения) — никто",
      not [m for m in deps
           if "state" in m or "server" in m or "field" in m
           or "geometry" in m or "intent" in m or "gear" in m],
      sorted(deps))
check("крит-множитель приехал из правил, а не скопирован",
      SRC.module_of("CRIT_DICE_MULTIPLIER") == "dnd/rules.py"
      and real_decls("CRIT_DICE_MULTIPLIER") == 1)
check("ability_mod приезжает от vitals, weapon_stat — из статистики юнита",
      SRC.module_of("ability_mod") == "dnd/vitals.py"
      and SRC.module_of("weapon_stat") == "dnd/battle/stats.py")
src = SRC.source("dnd/battle/calcs.py")
check("импорт статистики — одним списком голых имён",
      "from .stats import (is_enemy_unit, roll_damage, unit_ac, unit_attack_bonus," in src
      and "unit_damage_formula, weapon_stat, attack_weapon)" in src)
for name in ("attack_weapon", "is_enemy_unit", "roll_damage", "unit_ac", "unit_attack_bonus",
             "unit_damage_formula", "weapon_stat"):
    check(f"«{name}» в статистике юнита живёт (перенос этапа 47)",
          SRC.module_of(name) == "dnd/battle/stats.py", SRC.module_of(name))

print("\n=== C. связки вызовов")
check("attack_hit_bonus берёт число у юнита, падает в rules.modifier",
      {"unit_attack_bonus", "modifier"} <= SRC.calls_in("attack_hit_bonus"),
      sorted(SRC.calls_in("attack_hit_bonus")))
check("damage_bonus связывает врага, характеристику и оружие",
      {"is_enemy_unit", "ability_mod", "weapon_stat"} <= SRC.calls_in("damage_bonus"),
      sorted(SRC.calls_in("damage_bonus")))
check("resolve_attack зовёт всю стат-тройку и сам себе damage_bonus",
      {"unit_ac", "unit_attack_bonus", "unit_damage_formula", "roll_damage",
       "damage_bonus"} <= SRC.calls_in("resolve_attack"),
      sorted(SRC.calls_in("resolve_attack")))
check("resolve_attack не щупает поле и состояние",
      not {"can_attack", "attacks_view", "unit_wound_word"} & SRC.calls_in("resolve_attack"))

print("\n=== D. граница после последующих переносов")
# attacks_view, weapon_ammo, apply_unit_hp и player_speed уехали этапом 51 в
# dnd/battle/combat.py (слой применения боя) — сторож формы переведён на новый дом
# по уроку MEASUREMENTS 5.1.
for name in ("attacks_view", "weapon_ammo",
             "apply_unit_hp", "player_speed"):
    check("«%s» живёт в dnd/battle/combat.py (перенос этапа 51)" % name,
          SRC.module_of(name) == "dnd/battle/combat.py", SRC.module_of(name))
# can_attack, attack_reach и player_ranged уехали этапом 50 в dnd/battle/motion.py
# (слой движения) — сторож формы переведён на новый дом по уроку MEASUREMENTS 5.1.
for name in ("can_attack", "attack_reach", "player_ranged"):
    check("«%s» живёт в dnd/battle/motion.py (перенос этапа 50)" % name,
          SRC.module_of(name) == "dnd/battle/motion.py", SRC.module_of(name))
check("UNARMED_NAME и вид урона остались там же, где витрина атак (combat.py)",
      SRC.module_of("UNARMED_NAME") == "dnd/battle/combat.py"
      and SRC.module_of("UNARMED_DAMAGE_KIND") == "dnd/battle/combat.py",
      (SRC.module_of("UNARMED_NAME"), SRC.module_of("UNARMED_DAMAGE_KIND")))

print("\n=== E. поведение через фасад (эталон этапа 48)")


class FixedRng:
    """Притворяется random.Random с заранее заданной колодой значений."""

    def __init__(self, values):
        self.values = list(values)

    def randint(self, low, high):
        if len(self.values) > 1:
            return self.values.pop(0)
        return self.values[0]


h = S.new_player()
foe = {"hp": 30, "max_hp": 30, "ac": 15, "attack_bonus": 4, "damage": "1d6+2"}
check("бонус попадания пустого героя — ноль (рукой и вдали)",
      S.attack_hit_bonus(h) == 0 and S.attack_hit_bonus(h, ranged=True) == 0
      and S.attack_hit_bonus(h, unarmed=True) == 0,
      (S.attack_hit_bonus(h), S.attack_hit_bonus(h, ranged=True)))
check("у врага бонус попадания — его собственное число",
      S.attack_hit_bonus({"attack_bonus": 4}) == 4,
      S.attack_hit_bonus({"attack_bonus": 4}))
check("прибавка урона героя и врага без карточки — ноль",
      S.damage_bonus(h) == 0 and S.damage_bonus({"attack_bonus": 4}) == 0
      and S.damage_bonus({"attack_bonus": 4, "is_player": True}) == 0,
      (S.damage_bonus(h), S.damage_bonus({"attack_bonus": 4})))
hit = S.resolve_attack(h, foe, rng=FixedRng([15]), roller=lambda n: 3)
check("герой попадает: бросок 15 в КД 15, урон из слабого удара",
      hit["ok"] and hit["attack"]["total"] == 15 and hit["damage"] == 3
      and hit["damage_dice"] == [3] and hit["damage_bonus"] == 0
      and hit["formula"] == "1d4", hit)
miss = S.resolve_attack(h, {"ac": 40}, rng=FixedRng([5]), roller=lambda n: 3)
check("промах даёт нулевой урон и пустые кубики, а не None",
      not miss["ok"] and miss["damage"] == 0 and miss["damage_dice"] == [],
      miss)
crit = S.resolve_attack(h, {"ac": 40}, rng=FixedRng([20]), roller=lambda n: 3)
check("крит удваивает кубики, а модификатор один раз",
      crit["ok"] and crit["attack"]["crit_success"] and crit["damage"] == 6
      and crit["damage_dice"] == [3, 3], crit)
nat1 = S.resolve_attack(h, {"ac": 1}, rng=FixedRng([1]), roller=lambda n: 3)
check("натуральная единица — провал даже против КД 1",
      not nat1["ok"] and nat1["attack"]["crit_fail"] and nat1["damage"] == 0, nat1)
unarmed = S.resolve_attack(h, foe, rng=FixedRng([15]), roller=lambda n: 3, unarmed=True)
check("unarmed идёт сквозь: формула и урон как у кулака",
      unarmed["ok"] and unarmed["formula"] == "1d4" and unarmed["damage"] == 3, unarmed)
back = S.resolve_attack(foe, h, rng=FixedRng([11]), roller=lambda n: 3)
check("враг бьёт героя: КД 10, свой бонус попадания, урон из формулы",
      back["ok"] and back["attack"]["modifier"] == 4 and back["attack"]["total"] == 15
      and back["damage"] == 5 and back["damage_dice"] == [3]
      and back["formula"] == "1d6+2", back)

print(f"\nэтап 48: {'все проверки прошли' if not bad else 'провалено: %d' % len(bad)}"
      f" ({TMP})")
sys.exit(1 if bad else 0)
