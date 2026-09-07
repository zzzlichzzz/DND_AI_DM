"""Этап 69: прямые атаки вынесены в server_logic/direct_attacks.py."""
import ast
import hashlib
import os
import subprocess
import sys

ROOT = r"D:\vajno\Godot\DND"
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]

from dnd.server import GameServer  # noqa: E402
from dnd.server_logic.direct_attacks import DirectAttacksMixin  # noqa: E402
from _sources import SRC  # noqa: E402

bad = []
NAMES = ["wound_mark", "attack_refusal", "attack_cmd", "punch_cmd", "deal_attack"]
TEXT_SHA256 = {
    "wound_mark": "6408ed7eedaf5b13761b7ec8f71141a9da98e74ab5d991d4cf92e47d7d359f8b",
    "attack_refusal": "4e5d49b13eeb5502c4eddfdf09acb10de48e5ba920f0428ce09ab31ac5b43955",
    "attack_cmd": "fc2cc01c5cfe4c279f9575bb5b214d20f80b751da201a4e1541870b145ac858a",
    "punch_cmd": "9dd4dfd4a4db5b03f3ba1e6517aa79137afa58b7896aaf4e2c41c1e7ddc3f1dc",
    "deal_attack": "5ef3bd1237957ecda990db3ee5c00179910153ea32de978bef3ab3c13a5ea733",
}


def check(name, condition, extra=""):
    print(("  OK  " if condition else "  FAIL ") + name
          + ("   " + str(extra) if extra else ""))
    if not condition:
        bad.append(name)


path = "dnd/server_logic/direct_attacks.py"
source = SRC.source(path)
tree = SRC.tree(path)
cls = next(node for node in tree.body if isinstance(node, ast.ClassDef)
           and node.name == "DirectAttacksMixin")
methods = [node for node in cls.body
           if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]
check("точный состав mixin", [node.name for node in methods] == NAMES,
      [node.name for node in methods])
check("GameServer наследует DirectAttacksMixin", DirectAttacksMixin in GameServer.__mro__)
check("методы доступны без обёрток",
      all(getattr(GameServer, name) is getattr(DirectAttacksMixin, name) for name in NAMES))
server_defs = {node.name for node in ast.walk(SRC.tree("dnd/server.py"))
               if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
check("в server.py нет повторных методов", not (set(NAMES) & server_defs),
      sorted(set(NAMES) & server_defs))
check("hurt_player не дублирован", SRC.defs("hurt_player") == 1
      and hasattr(GameServer, "hurt_player"))

hashes = {node.name: hashlib.sha256(
              ast.get_source_segment(source, node).encode()).hexdigest()
          for node in methods}
check("TEXT дословно совпадает с предыдущим коммитом", hashes == TEXT_SHA256,
      {name: value for name, value in hashes.items() if TEXT_SHA256.get(name) != value})
previous = subprocess.run(["git", "show", "8b2298e:dnd/server.py"], cwd=ROOT,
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
code = ("import server; from server_logic.direct_attacks import DirectAttacksMixin; "
        "print(DirectAttacksMixin in server.GameServer.__mro__)")
proc = subprocess.run([sys.executable, "-X", "utf8", "-c", code],
                      cwd=os.path.join(ROOT, "dnd"), capture_output=True, text=True,
                      encoding="utf-8", errors="replace")
check("плоский запуск", proc.returncode == 0 and proc.stdout.strip() == "True",
      proc.stderr[-300:])

print("этап 69: провалено: %d%s" % (len(bad), "" if bad else " — все проверки прошли"))
sys.exit(1 if bad else 0)
