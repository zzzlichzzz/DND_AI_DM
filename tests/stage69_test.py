"""Этап 69: прямые атаки вынесены в server_logic/direct_attacks.py."""
import ast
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
method_map = {node.name: node for node in methods}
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
attack_calls = {node.func.id for node in ast.walk(method_map["attack_cmd"])
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)}
deal_calls = {node.func.id for node in ast.walk(method_map["deal_attack"])
              if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)}
check("команда атаки проверяет доменный запрет действия",
      "blocks_actions" in attack_calls, attack_calls)
check("атака передаёт дистанцию в единый расчёт",
      {"cell_distance", "resolve_attack"} <= deal_calls, deal_calls)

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
