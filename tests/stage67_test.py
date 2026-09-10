"""Этап 67: экономика действий вынесена в server_logic/action_economy.py."""
import ast
import os
import subprocess
import sys

ROOT = r"D:\vajno\Godot\DND"
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]

from dnd.server import GameServer  # noqa: E402
from dnd.server_logic.action_economy import ActionEconomyMixin  # noqa: E402
from _sources import SRC  # noqa: E402

bad = []
NAMES = ["action_used_count", "action_capacity", "can_spend_action",
         "action_descriptions", "spend_bonus_action", "activate_action_surge",
         "action_refusal", "movement_left", "spend_action", "battle_stand",
         "disengage_cmd", "provoked_attacks", "resolve_reactions"]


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
method_map = {node.name: node for node in methods}
check("точный состав mixin", [node.name for node in methods] == NAMES,
      [node.name for node in methods])
check("GameServer наследует ActionEconomyMixin", ActionEconomyMixin in GameServer.__mro__)
check("методы доступны без обёрток",
      all(getattr(GameServer, name) is getattr(ActionEconomyMixin, name) for name in NAMES))
server_defs = {node.name for node in ast.walk(SRC.tree("dnd/server.py"))
               if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
check("в server.py нет повторных методов", not (set(NAMES) & server_defs),
      sorted(set(NAMES) & server_defs))
called = {node.func.id for name in ("disengage_cmd", "provoked_attacks")
          for node in ast.walk(method_map[name])
          if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)}
check("экономика действий использует доменные запреты состояний",
      {"blocks_actions", "can_opportunity_attack"} <= called, called)
reaction_calls = [node for node in ast.walk(method_map["resolve_reactions"])
                  if isinstance(node, ast.Call) and
                  ((isinstance(node.func, ast.Name) and node.func.id == "resolve_attack") or
                   (isinstance(node.func, ast.Attribute) and node.func.attr == "deal_attack"))]
check("реакции проходят через единый расчёт атаки", bool(reaction_calls))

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
