"""Этап 63: команды и оркестрация здоровья вынесены в server_logic/health.py."""
import ast
import hashlib
import os
import subprocess
import sys

ROOT = r"D:\vajno\Godot\DND"
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]

from dnd.server import GameServer  # noqa: E402
from dnd.server_logic.health import HealthMixin  # noqa: E402
from _sources import SRC  # noqa: E402

bad = []
NAMES = ["set_health", "aid", "hp_refusal", "hurt_player",
         "roll_death_saves", "apply_scene_hp"]
TEXT_SHA256 = {
    "set_health": "e71a5263db83e3afcb9f0a10f47c9927c3221cc40218d3d1d87a0746ac431277",
    "aid": "44285d1f68e7c34543c07d06571085056bc6af86af4a13827d51f50a2a39ab37",
    "hp_refusal": "8e91e1a71349b8cbd172f844888d67cf88ae291ced5cc3d4507e586ddaa1820c",
    "hurt_player": "464fdfa43fd93ce426b102d65f566e8febc6055f258ed7d8f203e90014a6483b",
    "roll_death_saves": "9336da18f4df736edc1f3fa5b6008af69e96028f775d13754cc910dc93852da0",
    "apply_scene_hp": "c39f77cf8123278e029c9b417e9e3fc14431e559189393c93e3f5ff458c9e42e",
}


def check(name, condition, extra=""):
    print(("  OK  " if condition else "  FAIL ") + name
          + ("   " + str(extra) if extra else ""))
    if not condition:
        bad.append(name)


path = "dnd/server_logic/health.py"
source = SRC.source(path)
tree = SRC.tree(path)
cls = next(node for node in tree.body if isinstance(node, ast.ClassDef)
           and node.name == "HealthMixin")
methods = [node for node in cls.body
           if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]
check("точный состав mixin", [node.name for node in methods] == NAMES,
      [node.name for node in methods])
check("GameServer наследует HealthMixin", HealthMixin in GameServer.__mro__)
check("методы доступны без обёрток",
      all(getattr(GameServer, name) is getattr(HealthMixin, name) for name in NAMES))
server_defs = {node.name for node in ast.walk(SRC.tree("dnd/server.py"))
               if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
check("в server.py нет повторных методов", not (set(NAMES) & server_defs),
      sorted(set(NAMES) & server_defs))
check("roll_text, hp_line и announce_hp остались в core",
      {"roll_text", "hp_line", "announce_hp"} <= server_defs)

hashes = {node.name: hashlib.sha256(
              ast.get_source_segment(source, node).encode()).hexdigest()
          for node in methods}
check("TEXT дословно совпадает с предыдущим коммитом", hashes == TEXT_SHA256,
      {name: value for name, value in hashes.items() if TEXT_SHA256.get(name) != value})
previous = subprocess.run(["git", "show", "06bfe10:dnd/server.py"], cwd=ROOT,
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
code = ("import server; from server_logic.health import HealthMixin; "
        "print(HealthMixin in server.GameServer.__mro__)")
proc = subprocess.run([sys.executable, "-X", "utf8", "-c", code],
                      cwd=os.path.join(ROOT, "dnd"), capture_output=True, text=True,
                      encoding="utf-8", errors="replace")
check("плоский запуск", proc.returncode == 0 and proc.stdout.strip() == "True",
      proc.stderr[-300:])

print("этап 63: провалено: %d%s" % (len(bad), "" if bad else " — все проверки прошли"))
sys.exit(1 if bad else 0)
