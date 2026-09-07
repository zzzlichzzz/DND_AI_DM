"""Этап 59: финальная ревизия state.py, документации и фасада."""
import ast
import os
import subprocess
import sys

ROOT = r"D:\vajno\Godot\DND"
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]

from dnd import scene_type, state as S  # noqa: E402
from _sources import SRC  # noqa: E402

bad = []


def check(name, cond, extra=""):
    print(("  OK  " if cond else "  FAIL ") + name + ("   " + str(extra) if extra else ""))
    if not cond:
        bad.append(name)


SCENE_CONSTANTS = ["SCENE_TYPES", "DEFAULT_SCENE_TYPE", "_SCENE_SYNONYMS"]
SCENE_FUNCTIONS = ["_word_distance", "correct_scene_type"]
SCENE_ROSTER = SCENE_CONSTANTS + SCENE_FUNCTIONS
STATE_FUNCTIONS = {
    "_copy_default", "new_player", "default_state", "clean_count", "clean_battle",
    "clean_fallen", "clean_private", "normalize_turn", "_normalize_death", "normalize",
    "load_state", "save_state",
}


print("\n=== A. последний доменный хвост типов сцены")
tree = SRC.tree("dnd/scene_type.py")
assigned = [node.targets[0].id for node in tree.body if isinstance(node, ast.Assign)
            and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)]
functions = [node.name for node in tree.body if isinstance(node, ast.FunctionDef)]
check("точный состав scene_type.py", assigned + functions == SCENE_ROSTER,
      assigned + functions)
check("фасад сохраняет тождество пяти имён",
      all(getattr(S, name) is getattr(scene_type, name) for name in SCENE_ROSTER))
check("функции объявлены только в scene_type.py",
      all(SRC.module_of(name) == "dnd/scene_type.py" for name in SCENE_FUNCTIONS))
imports = set()
for node in ast.walk(tree):
    if isinstance(node, ast.ImportFrom):
        imports.add("." * node.level + (node.module or ""))
    elif isinstance(node, ast.Import):
        imports.update(alias.name for alias in node.names)
check("scene_type зависит только от слоя слова", imports == {".text", "text"}, imports)
check("нет зависимости вверх", not ({".state", "state", ".server", "server"} & imports))


print("\n=== B. конечный state.py")
state_tree = SRC.tree("dnd/state.py")
state_functions = {node.name for node in state_tree.body if isinstance(node, ast.FunctionDef)}
check("в state.py остались только 12 функций схемы, миграций и IO",
      state_functions == STATE_FUNCTIONS, sorted(state_functions))
check("доменная логика типа сцены не дублируется",
      not set(SCENE_FUNCTIONS) & state_functions)
check("default_state совпадает с корневой схемой", S.default_state() == S.REQUIRED)
first, second = S.default_state(), S.default_state()
first["history"].append({"round": 1})
first["battle"]["walls"].append([1, 1])
check("default_state не разделяет изменяемые поля",
      second["history"] == [] and second["battle"]["walls"] == [])
one, two = S.new_player(), S.new_player()
one["inventory"].append({"name": "верёвка"})
one["stats"]["СИЛ"] = 10
check("new_player не разделяет изменяемые поля",
      two["inventory"] == [] and two["stats"] == {})


print("\n=== C. фасад")
facade = []
invalid = []
for node in state_tree.body:
    if not isinstance(node, ast.Assign) or len(node.targets) != 1 \
            or not isinstance(node.targets[0], ast.Name) or not isinstance(node.value, ast.Attribute) \
            or not isinstance(node.value.value, ast.Name):
        continue
    left = node.targets[0].id
    module = node.value.value.id
    right = node.value.attr
    if module in {"words", "money", "catalog", "bestiary", "mana", "book", "reading",
                  "naming", "hexmap", "places", "trade", "effects", "vitals", "geometry",
                  "field", "intent", "stats", "gear", "calcs", "rounds", "motion", "combat",
                  "scene", "loot", "wallet", "inventory", "character", "battle_log", "events",
                  "journal", "scene_type"}:
        facade.append((left, module, right))
        if left != right:
            invalid.append((left, module, right))
check("каждый реэкспорт имеет форму name = module.name", not invalid, invalid)
runtime_bad = []
for left, module, right in facade:
    owner = S.__dict__.get(module)
    if owner is None or getattr(S, left, None) is not getattr(owner, right, object()):
        runtime_bad.append((left, module, right))
check("все фасадные объекты тождественны настоящим домам", not runtime_bad, runtime_bad[:10])
scene_facade = {left for left, module, _right in facade if module == "scene_type"}
check("фасад типа сцены полный", scene_facade == set(SCENE_ROSTER), scene_facade)


print("\n=== D. поведение и плоский запуск")
cases = {"бой": "бой", "битва": "бой", "Купец": "торговля", "трактир": "покой",
         "торго": "торговля", "боь": "бой"}
check("распознавание типа не изменилось",
      all(S.correct_scene_type(raw) == expected for raw, expected in cases.items()))
check("мусор не угадывается", S.correct_scene_type("чушь собачья") is None)
box = {"players": {}, "scene_type": "сражение"}
check("normalize использует новый дом", S.normalize(box)["scene_type"] == "бой")
code = "import scene_type,state; print(state.correct_scene_type is scene_type.correct_scene_type)"
proc = subprocess.run([sys.executable, "-X", "utf8", "-c", code],
                      cwd=os.path.join(ROOT, "dnd"), capture_output=True, text=True,
                      encoding="utf-8", errors="replace")
check("плоский фасад работает", proc.returncode == 0 and proc.stdout.strip() == "True",
      proc.stderr[-200:])

print("этап 59: провалено: %d%s" % (len(bad), "" if bad else " — все проверки прошли"))
sys.exit(1 if bad else 0)
