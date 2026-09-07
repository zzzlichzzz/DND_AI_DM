"""Этап 53: послебоевая добыча вынесена из state.py в dnd/loot.py.

Дословно перенесены четыре константы и три функции. state.py остался фасадом,
clean_fallen — частью схемы сейва, а применение находок к сумкам и кошелькам —
за сервером. Дословность функций доказана против снимка до переноса: текст и AST
совпали, SHA-256 AST-транскрипта
f4776ec075c9348714968d4b662419757b605652a1637ea13f489b07e8813e99.
"""

import ast
import os
import subprocess
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
TMP = tempfile.mkdtemp(prefix="dnd_stage53_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import loot, state as S  # noqa: E402
from _sources import SRC  # noqa: E402

bad = []


def check(name, cond, extra=""):
    print(("  OK  " if cond else "  FAIL ") + name + ("   " + str(extra) if extra else ""))
    if not cond:
        bad.append(name)


def top_names(path):
    names = []
    for node in SRC.tree(path).body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.append(node.name)
        elif isinstance(node, ast.Assign):
            names.extend(t.id for t in node.targets if isinstance(t, ast.Name))
    return names


def imports(path):
    out = set()
    for node in ast.walk(SRC.tree(path)):
        if isinstance(node, ast.Import):
            out.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            out.add("." * node.level + (node.module or ""))
    return out


ROSTER = ["LOOT_ITEMS_MAX", "LOOT_COIN", "LOOT_KIT_CHANCE", "LOOT_GOLD_CHANCE",
          "loot_pool", "roll_loot", "split_loot"]
FUNCS = ["loot_pool", "roll_loot", "split_loot"]

print("\n=== A. состав и фасад")
check("loot.py содержит ровно семь имён переноса", top_names("dnd/loot.py") == ROSTER,
      top_names("dnd/loot.py"))
check("фасад state видит те же объекты", all(getattr(S, n) is getattr(loot, n) for n in ROSTER))
check("функции объявлены по одному разу", all(SRC.defs(n) == 1 for n in FUNCS))
check("дом семи имён — dnd/loot.py", all(SRC.module_of(n) == "dnd/loot.py" for n in ROSTER))
state_defs = {n.name for n in SRC.tree("dnd/state.py").body if isinstance(n, ast.FunctionDef)}
check("state не повторяет функции", not set(FUNCS) & state_defs, sorted(set(FUNCS) & state_defs))
facade = {n.targets[0].id for n in SRC.tree("dnd/state.py").body
          if isinstance(n, ast.Assign) and len(n.targets) == 1
          and isinstance(n.targets[0], ast.Name) and isinstance(n.value, ast.Attribute)
          and getattr(n.value.value, "id", "") == "loot" and n.value.attr == n.targets[0].id}
check("фасад присваиванием содержит семь имён и прежний random",
      facade == set(ROSTER) | {"random"}, facade)
check("публичный state.random сохранён", S.random is loot.random)

print("\n=== B. слой и граница")
deps = imports("dnd/loot.py")
check("зависимости ровно на деньги, каталог, бестиарий и два боевых вычислителя",
      deps == {"random", ".money", ".content.items", ".content.bestiary",
               ".battle.combat", ".battle.stats", "money", "content.items",
               "content.bestiary", "battle.combat", "battle.stats"}, sorted(deps))
check("нет зависимости вверх", not [d for d in deps if "state" in d or "server" in d])
check("пул спрашивает бестиарий и тир",
      {"bestiary_entry", "enemy_tier"} <= SRC.calls_in("loot_pool"),
      sorted(SRC.calls_in("loot_pool")))
check("бросок использует пул, каталог, набор, природу, урон и деньги",
      {"loot_pool", "item_info", "creature_kit", "creature_nature", "roll_damage",
       "clean_money"} <= SRC.calls_in("roll_loot"), sorted(SRC.calls_in("roll_loot")))
for name in ("clean_fallen",):
    check("%s остался в state.py" % name, SRC.module_of(name) == "dnd/state.py",
          SRC.module_of(name))
check("apply_items уехал в inventory.py", SRC.module_of("apply_items") == "dnd/inventory.py",
      SRC.module_of("apply_items"))
for name in ("split_gold", "grant_gold"):
    check("%s уехал в wallet.py" % name, SRC.module_of(name) == "dnd/wallet.py",
          SRC.module_of(name))
check("LOOT_MAX_FALLEN остался у писателя fallen",
      SRC.module_of("LOOT_MAX_FALLEN") == "dnd/battle/combat.py")

print("\n=== C. пакетный и плоский запуск")
code = "import loot, state; print(state.roll_loot is loot.roll_loot, state.split_loot(['a','b'], ['X','Y']))"
p = subprocess.run([sys.executable, "-X", "utf8", "-c", code], cwd=os.path.join(ROOT, "dnd"),
                   capture_output=True, text=True, encoding="utf-8", errors="replace")
check("плоская ветка работает и фасад тождествен",
      p.returncode == 0 and p.stdout.strip() == "True {'X': ['a'], 'Y': ['b']}",
      (p.returncode, p.stdout.strip(), p.stderr[-200:]))


class Fixed:
    def __init__(self, value):
        self.value = value

    def randint(self, _a, _b):
        return self.value


print("\n=== D. поведение через фасад")
check("книжный гоблин сильнее названного тира",
      S.loot_pool("Гоблин", "вожак") == S.loot_pool("Гоблин"))
fallen = [{"name": "Гоблин", "source": "bestiary", "ranged": False,
           "nature": S.NATURE_THINKING}]
haul = S.roll_loot(fallen, rng=Fixed(1), roller=lambda n: n)
check("успешный бросок даёт карманы, надетое, монеты и порчу",
      haul["items"] == ["факел", "фляга масла", "короткий меч", "щит", "кожаный доспех"]
      and haul["damaged"] == ["короткий меч", "щит", "кожаный доспех"]
      and haul["gold"] == 40, haul)
check("неуспешный бросок законно пуст", S.roll_loot(fallen, rng=Fixed(100)) ==
      {"items": [], "gold": 0, "damaged": []})
check("зверь не роняет добычу", S.roll_loot([
      {"name": "Волк", "source": "bestiary", "nature": S.NATURE_BEAST}],
      rng=Fixed(1)) == {"items": [], "gold": 0, "damaged": []})
check("потолок предметов держится", len(S.roll_loot(fallen * 20, rng=Fixed(1))["items"])
      == S.LOOT_ITEMS_MAX)
check("деление идёт по кругу",
      S.split_loot(["a", "b", "c"], ["Аня", "Бор"]) ==
      {"Аня": ["a", "c"], "Бор": ["b"]})
check("битые оболочки дают пустой результат",
      S.roll_loot(None, rng=Fixed(1)) == {"items": [], "gold": 0, "damaged": []}
      and S.split_loot(None, None) == {})
saved = loot.random
try:
    loot.random = Fixed(1)
    check("генератор можно подменить в его настоящем модуле",
          S.roll_loot(fallen, roller=lambda n: n)["items"] != [])
finally:
    loot.random = saved

print("\nэтап 53: провалено: %d%s" % (len(bad), "" if bad else " — все проверки прошли"))
sys.exit(1 if bad else 0)
