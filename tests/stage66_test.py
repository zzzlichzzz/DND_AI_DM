"""Этап 66: снаряжение вынесено в server_logic/gear.py."""
import ast
import hashlib
import os
import subprocess
import sys

ROOT = r"D:\vajno\Godot\DND"
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]

from dnd.server import GameServer  # noqa: E402
from dnd.server_logic.gear import GearMixin  # noqa: E402
from _sources import SRC  # noqa: E402

bad = []
NAMES = ["gear_report", "equip_cmd", "unequip_cmd", "size_cmd"]
TEXT_SHA256 = {
    "EQUIP_REFUSALS": "f62c706670449e2dc534bca1de7c85a75244cfa26267e6b3a7d4df5a32840a39",
    "gear_report": "bd1e38fdc12020e2c6d1037763b8f59fbb10df386339df0276fcb528643855be",
    "equip_cmd": "5c5dd8bed4af2288eaaa9a5402783a3bd1b6b181f768cff0f844e6fc3137411d",
    "unequip_cmd": "b63ca5bf1d623850de2daf6bd84afc4711960184ffe37e545e30e5cf3b08f919",
    "size_cmd": "bfdf3340245211dbbcc5cf805cd8989dfa8eb63276fbf5694e0c1d9f25dd20cd",
}


def check(name, condition, extra=""):
    print(("  OK  " if condition else "  FAIL ") + name
          + ("   " + str(extra) if extra else ""))
    if not condition:
        bad.append(name)


path = "dnd/server_logic/gear.py"
source = SRC.source(path)
tree = SRC.tree(path)
cls = next(node for node in tree.body if isinstance(node, ast.ClassDef)
           and node.name == "GearMixin")
methods = [node for node in cls.body
           if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]
constant = next(node for node in cls.body if isinstance(node, ast.Assign)
                and any(isinstance(target, ast.Name) and target.id == "EQUIP_REFUSALS"
                        for target in node.targets))
check("точный состав mixin", [node.name for node in methods] == NAMES,
      [node.name for node in methods])
check("GameServer наследует GearMixin", GearMixin in GameServer.__mro__)
check("методы доступны без обёрток",
      all(getattr(GameServer, name) is getattr(GearMixin, name) for name in NAMES))
check("EQUIP_REFUSALS наследуется", GameServer.EQUIP_REFUSALS is GearMixin.EQUIP_REFUSALS)
server_tree = SRC.tree("dnd/server.py")
server_defs = {node.name for node in ast.walk(server_tree)
               if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
server_attrs = {target.id for node in ast.walk(server_tree) if isinstance(node, ast.Assign)
                for target in node.targets if isinstance(target, ast.Name)}
check("в server.py нет повторных методов", not (set(NAMES) & server_defs),
      sorted(set(NAMES) & server_defs))
check("в server.py нет EQUIP_REFUSALS", "EQUIP_REFUSALS" not in server_attrs)

nodes = {"EQUIP_REFUSALS": constant, **{node.name: node for node in methods}}
hashes = {name: hashlib.sha256(ast.get_source_segment(source, node).encode()).hexdigest()
          for name, node in nodes.items()}
check("TEXT дословно совпадает с предыдущим коммитом", hashes == TEXT_SHA256,
      {name: value for name, value in hashes.items() if TEXT_SHA256.get(name) != value})
previous = subprocess.run(["git", "show", "52c785d:dnd/server.py"], cwd=ROOT,
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
old_tree = ast.parse(previous.stdout)
old_class = next(node for node in old_tree.body
                 if isinstance(node, ast.ClassDef) and node.name == "GameServer")
old_nodes = {}
for node in old_class.body:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in NAMES:
        old_nodes[node.name] = node
    if isinstance(node, ast.Assign) and any(isinstance(target, ast.Name)
            and target.id == "EQUIP_REFUSALS" for target in node.targets):
        old_nodes["EQUIP_REFUSALS"] = node
old = {name: ast.dump(node, include_attributes=False) for name, node in old_nodes.items()}
new = {name: ast.dump(node, include_attributes=False) for name, node in nodes.items()}
check("AST совпадает с предыдущим коммитом", previous.returncode == 0 and new == old)

imports = {"." * node.level + (node.module or "") for node in ast.walk(tree)
           if isinstance(node, ast.ImportFrom)}
check("нет обратного импорта server", not ({"..server", "server"} & imports), imports)
code = ("import server; from server_logic.gear import GearMixin; "
        "print(GearMixin in server.GameServer.__mro__, server.GameServer.EQUIP_REFUSALS is GearMixin.EQUIP_REFUSALS)")
proc = subprocess.run([sys.executable, "-X", "utf8", "-c", code],
                      cwd=os.path.join(ROOT, "dnd"), capture_output=True, text=True,
                      encoding="utf-8", errors="replace")
check("плоский запуск", proc.returncode == 0 and proc.stdout.strip() == "True True",
      proc.stderr[-300:])

print("этап 66: провалено: %d%s" % (len(bad), "" if bad else " — все проверки прошли"))
sys.exit(1 if bad else 0)
