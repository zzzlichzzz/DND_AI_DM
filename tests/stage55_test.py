"""Этап 55: применение предметов вынесено в dnd/inventory.py."""
import ast, os, subprocess, sys
ROOT = r"D:\vajno\Godot\DND"
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
from dnd import inventory, state as S  # noqa: E402
from _sources import SRC  # noqa: E402

bad = []
def check(name, cond, extra=""):
    print(("  OK  " if cond else "  FAIL ") + name + ("   " + str(extra) if extra else ""))
    if not cond: bad.append(name)

ROSTER = ["ITEM_MISSING", "ITEM_AMBIGUOUS", "ITEM_FULL", "ITEM_TOO_MANY", "ITEM_DUPLICATE",
          "ITEM_NEEDS_TARGET", "ITEM_NEEDS_EQUIP", "ITEM_NOT_USABLE",
          "apply_items", "spend_item", "cured_conditions", "use_inventory"]
FUNCS = ROSTER[-4:]
top = []
for node in SRC.tree("dnd/inventory.py").body:
    if isinstance(node, ast.FunctionDef): top.append(node.name)
    elif isinstance(node, ast.Assign): top += [t.id for t in node.targets if isinstance(t, ast.Name)]
check("точный состав 12 имён", top == ROSTER, top)
check("тождество фасада", all(getattr(S, n) is getattr(inventory, n) for n in ROSTER))
check("функции единственны и живут в inventory.py",
      all(SRC.defs(n) == 1 and SRC.module_of(n) == "dnd/inventory.py" for n in FUNCS))
check("константы живут в inventory.py", all(SRC.module_of(n) == "dnd/inventory.py" for n in ROSTER[:8]))
check("state не повторяет функции", not set(FUNCS) & {n.name for n in SRC.tree("dnd/state.py").body if isinstance(n, ast.FunctionDef)})
check("вызовы use_inventory сохранены", {"cured_conditions", "spend_item", "apply_hp", "roll_damage",
      "add_condition", "match_inventory"} <= SRC.calls_in("use_inventory"), sorted(SRC.calls_in("use_inventory")))
imports = set()
for n in ast.walk(SRC.tree("dnd/inventory.py")):
    if isinstance(n, ast.ImportFrom): imports.add("." * n.level + (n.module or ""))
check("закрытые зависимости вниз", imports == {".content.items", "content.items", ".text", "text",
      ".gear", "gear", ".effects", "effects", ".vitals", "vitals", ".battle.stats", "battle.stats"}, sorted(imports))
check("нет зависимости вверх", not any(x in imports for x in (".state", "state", ".server", "server")))
code = "import inventory,state; print(state.use_inventory is inventory.use_inventory)"
p = subprocess.run([sys.executable, "-c", code], cwd=os.path.join(ROOT, "dnd"), capture_output=True, text=True)
check("плоский фасад работает", p.returncode == 0 and p.stdout.strip() == "True", p.stderr[-200:])

bag, changes = S.apply_items([], [{"add": True, "item": "зелье лечения"}])
check("предмет входит в сумку", changes[0]["ok"] and bag[0]["name"] == "зелье лечения", (bag, changes))
hero = S.new_player(); hero["inventory"] = bag; hero["hp"] = 1; hero["max_hp"] = 10
used = S.use_inventory(hero, "зелье", roller=lambda n: n)
check("зелье лечит и расходуется", used["ok"] and hero["hp"] > 1 and hero["inventory"] == [], (used, hero))
check("битые оболочки безопасны", S.apply_items(None, None) == ([], [])
      and not S.use_inventory(None, "x")["ok"] and not S.spend_item(None, 0)["spent"])

print("этап 55: провалено: %d%s" % (len(bad), "" if bad else " — все проверки прошли"))
sys.exit(1 if bad else 0)
