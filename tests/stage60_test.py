"""Этап 60: контракт команд и протокола вынесен в server_logic/contract.py."""
import ast
import os
import subprocess
import sys

ROOT = r"D:\vajno\Godot\DND"
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]

from dnd import server as S  # noqa: E402
from dnd.server_logic import contract  # noqa: E402
from _sources import SRC  # noqa: E402

bad = []


def check(name, cond, extra=""):
    print(("  OK  " if cond else "  FAIL ") + name + ("   " + str(extra) if extra else ""))
    if not cond:
        bad.append(name)


NAMES = [
    "HELP_TEXT", "SHEET_COMMANDS", "PROTO_VERSION", "LIMITS_MESSAGE",
    "CONDITION_CLEARED", "BATTLE_THINKING_BUDGET", "PEACE_THINKING_BUDGET",
    "MAP_THINKING_BUDGET", "NARRATOR_THINKING_BUDGET", "EMPTY_LOOT_FACT",
    "CLIENT_FIELDS", "COMMAND_META", "KNOWN_COMMANDS", "UNCONSCIOUS_ALLOWED",
    "_distance", "nearest_commands",
]

print("\n=== A. дом и фасад")
tree = SRC.tree("dnd/server_logic/contract.py")
functions = [node.name for node in tree.body if isinstance(node, ast.FunctionDef)]
assigned = [node.targets[0].id for node in tree.body if isinstance(node, ast.Assign)
            and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)]
check("точный публичный состав", [name for name in assigned + functions if name in NAMES] == NAMES,
      assigned + functions)
check("фасад сохраняет тождество", all(getattr(S, name) is getattr(contract, name)
                                       for name in NAMES))
check("функции объявлены только в contract.py",
      SRC.defs("nearest_commands") == 1
      and all(any(isinstance(node, ast.FunctionDef) and node.name == name for node in tree.body)
              for name in ("_distance", "nearest_commands"))
      and not any(isinstance(node, ast.FunctionDef) and node.name in {"_distance", "nearest_commands"}
                  for node in SRC.tree("dnd/server.py").body))
server_tree = SRC.tree("dnd/server.py")
facade = {(node.targets[0].id, node.value.value.id, node.value.attr)
          for node in server_tree.body if isinstance(node, ast.Assign)
          and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
          and isinstance(node.value, ast.Attribute) and isinstance(node.value.value, ast.Name)}
check("все имена реэкспортированы присваиванием",
      all((name, "contract", name) in facade for name in NAMES))

print("\n=== B. зависимости и поведение")
imports = set()
for node in ast.walk(tree):
    if isinstance(node, ast.ImportFrom):
        imports.add("." * node.level + (node.module or ""))
    elif isinstance(node, ast.Import):
        imports.update(alias.name for alias in node.names)
check("контракт зависит только от правил и схемы состояния",
      imports == {"..", "..state", "rules", "state"}, imports)
check("нет зависимости обратно на сервер",
      not ({"..server", "server", ".server"} & imports))
check("таблицы команд согласованы", tuple(contract.COMMAND_META) == contract.KNOWN_COMMANDS
      and contract.UNCONSCIOUS_ALLOWED == {name for name, allowed in contract.COMMAND_META.items()
                                           if allowed})
check("опечатки распознаются", "/give" in contract.nearest_commands("/giev")
      and "/stats" in contract.nearest_commands("/ststs"))
check("мусор не угадывается", contract.nearest_commands("/zzzzzzzz") == [])
check("протокол и пределы выбора совпадают", contract.PROTO_VERSION == 27
      and contract.LIMITS_MESSAGE["proto"] == 27
      and contract.CLIENT_FIELDS == ("round", "story", "players", "premise",
                                     "scene_type", "battle"))

print("\n=== C. плоский запуск")
code = ("import server; from server_logic import contract; "
        "print(server.nearest_commands is contract.nearest_commands)")
proc = subprocess.run([sys.executable, "-X", "utf8", "-c", code],
                      cwd=os.path.join(ROOT, "dnd"), capture_output=True, text=True,
                      encoding="utf-8", errors="replace")
check("плоский фасад работает", proc.returncode == 0 and proc.stdout.strip() == "True",
      proc.stderr[-300:])

print("этап 60: провалено: %d%s" % (len(bad), "" if bad else " — все проверки прошли"))
sys.exit(1 if bad else 0)
