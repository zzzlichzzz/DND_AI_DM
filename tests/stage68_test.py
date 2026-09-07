"""Этап 68: действия предметов вынесены в server_logic/item_actions.py."""
import ast
import os
import subprocess
import sys

ROOT = r"D:\vajno\Godot\DND"
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]

from dnd.server import GameServer  # noqa: E402
from dnd.server_logic.item_actions import ItemActionsMixin  # noqa: E402
from _sources import SRC  # noqa: E402

bad = []
NAMES = ["use_item", "match_throw", "throw_item"]


def check(name, condition, extra=""):
    print(("  OK  " if condition else "  FAIL ") + name
          + ("   " + str(extra) if extra else ""))
    if not condition:
        bad.append(name)


path = "dnd/server_logic/item_actions.py"
source = SRC.source(path)
tree = SRC.tree(path)
cls = next(node for node in tree.body if isinstance(node, ast.ClassDef)
           and node.name == "ItemActionsMixin")
methods = [node for node in cls.body
           if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]
method_map = {node.name: node for node in methods}
check("точный состав mixin", [node.name for node in methods] == NAMES,
      [node.name for node in methods])
check("GameServer наследует ItemActionsMixin", ItemActionsMixin in GameServer.__mro__)
check("методы доступны без обёрток",
      all(getattr(GameServer, name) is getattr(ItemActionsMixin, name) for name in NAMES))
check("match_throw остался staticmethod",
      isinstance(ItemActionsMixin.__dict__.get("match_throw"), staticmethod))
server_defs = {node.name for node in ast.walk(SRC.tree("dnd/server.py"))
               if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
check("в server.py нет повторных методов", not (set(NAMES) & server_defs),
      sorted(set(NAMES) & server_defs))
throw_calls = {node.func.id for node in ast.walk(method_map["throw_item"])
               if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)}
check("предметы используют доменные состояния, дистанцию и единый удар",
      {"cell_distance", "resolve_attack"} <= throw_calls,
      throw_calls)
check("use_item проверяет запрет действия до расхода предмета",
      any(isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and
          node.func.id == "blocks_actions" for node in ast.walk(method_map["use_item"])))

imports = {"." * node.level + (node.module or "") for node in ast.walk(tree)
           if isinstance(node, ast.ImportFrom)}
check("нет обратного импорта server", not ({"..server", "server"} & imports), imports)
code = ("import server; from server_logic.item_actions import ItemActionsMixin; "
        "print(ItemActionsMixin in server.GameServer.__mro__)")
proc = subprocess.run([sys.executable, "-X", "utf8", "-c", code],
                      cwd=os.path.join(ROOT, "dnd"), capture_output=True, text=True,
                      encoding="utf-8", errors="replace")
check("плоский запуск", proc.returncode == 0 and proc.stdout.strip() == "True",
      proc.stderr[-300:])

print("этап 68: провалено: %d%s" % (len(bad), "" if bad else " — все проверки прошли"))
sys.exit(1 if bad else 0)
