"""Этап 67: экономика действий вынесена в server_logic/action_economy.py."""
import ast
import hashlib
import os
import subprocess
import sys

ROOT = r"D:\vajno\Godot\DND"
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]

from dnd.server import GameServer  # noqa: E402
from dnd.server_logic.action_economy import ActionEconomyMixin  # noqa: E402
from _sources import SRC  # noqa: E402

bad = []
NAMES = ["action_refusal", "movement_left", "spend_action", "battle_stand",
         "disengage_cmd", "provoked_attacks", "resolve_reactions"]
TEXT_SHA256 = {
    "action_refusal": "00cf73794a65a84000ba6d561fb90f7a446233cda7a90bac3a630e06a1165195",
    "movement_left": "dceaeafe775f1e974be4af0e994f4594492abc9a18a7e1f43d4e945c31b7c9a5",
    "spend_action": "857bf9700f5e89b8ef7db8d9c9d5859bcfa112c4c85f3cb9a32679be8ee0c2ee",
    "battle_stand": "fad5ca04943704f6a49b1fe249f3faa4ec8b021bec5d4b1c053a8cf6c9e33e83",
    "disengage_cmd": "14453ea8a809747c7aef9fd331fbfa642a9394aea7719a18875cfa3559bd72b1",
    "provoked_attacks": "169245bab1ac745c483796442be46501f4bdc4c23af0cb61cf2bf6736c126676",
    "resolve_reactions": "9b2b915036271b7620f446ae7e0218157a49a404bb5a42d5f7189ca5d03302dc",
}


def check(name, condition, extra=""):
    print(("  OK  " if condition else "  FAIL ") + name
          + ("   " + str(extra) if extra else ""))
    if not condition:
        bad.append(name)


path = "dnd/server_logic/action_economy.py"
source = SRC.source(path)
tree = SRC.tree(path)
cls = next(node for node in tree.body if isinstance(node, ast.ClassDef)
           and node.name == "ActionEconomyMixin")
methods = [node for node in cls.body
           if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]
check("точный состав mixin", [node.name for node in methods] == NAMES,
      [node.name for node in methods])
check("GameServer наследует ActionEconomyMixin", ActionEconomyMixin in GameServer.__mro__)
check("методы доступны без обёрток",
      all(getattr(GameServer, name) is getattr(ActionEconomyMixin, name) for name in NAMES))
server_defs = {node.name for node in ast.walk(SRC.tree("dnd/server.py"))
               if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
check("в server.py нет повторных методов", not (set(NAMES) & server_defs),
      sorted(set(NAMES) & server_defs))

hashes = {node.name: hashlib.sha256(
              ast.get_source_segment(source, node).encode()).hexdigest()
          for node in methods}
check("TEXT дословно совпадает с предыдущим коммитом", hashes == TEXT_SHA256,
      {name: value for name, value in hashes.items() if TEXT_SHA256.get(name) != value})
previous = subprocess.run(["git", "show", "1b9e3fd:dnd/server.py"], cwd=ROOT,
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
old_tree = ast.parse(previous.stdout)
old_class = next(node for node in old_tree.body
                 if isinstance(node, ast.ClassDef) and node.name == "GameServer")
old = {node.name: ast.dump(node, include_attributes=False) for node in old_class.body
       if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in NAMES}
new = {node.name: ast.dump(node, include_attributes=False) for node in methods}
check("AST совпадает с предыдущим коммитом", previous.returncode == 0 and new == old)

imports = {"." * node.level + (node.module or "") for node in ast.walk(tree)
           if isinstance(node, ast.ImportFrom)}
check("нет обратного импорта server", not ({"..server", "server"} & imports), imports)
code = ("import server; from server_logic.action_economy import ActionEconomyMixin; "
        "print(ActionEconomyMixin in server.GameServer.__mro__)")
proc = subprocess.run([sys.executable, "-X", "utf8", "-c", code],
                      cwd=os.path.join(ROOT, "dnd"), capture_output=True, text=True,
                      encoding="utf-8", errors="replace")
check("плоский запуск", proc.returncode == 0 and proc.stdout.strip() == "True",
      proc.stderr[-300:])

print("этап 67: провалено: %d%s" % (len(bad), "" if bad else " — все проверки прошли"))
sys.exit(1 if bad else 0)
