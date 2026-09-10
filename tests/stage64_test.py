"""Этап 64: карточка и характеристики вынесены в server_logic/character.py."""
import ast
import os
import subprocess
import sys

ROOT = r"D:\vajno\Godot\DND"
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]

from dnd.server import GameServer  # noqa: E402
from dnd.server_logic.character import CharacterMixin  # noqa: E402
from _sources import SRC  # noqa: E402

bad = []
NAMES = ["edit_sheet", "choose_character", "sheet_report", "stat_roll",
         "parse_layout", "stats_refusal", "stats_save", "main_stats_cmd",
         "set_stat_cmd", "set_main_cmd", "grant_xp"]


def check(name, condition, extra=""):
    print(("  OK  " if condition else "  FAIL ") + name
          + ("   " + str(extra) if extra else ""))
    if not condition:
        bad.append(name)


path = "dnd/server_logic/character.py"
source = SRC.source(path)
tree = SRC.tree(path)
cls = next(node for node in tree.body if isinstance(node, ast.ClassDef)
           and node.name == "CharacterMixin")
methods = [node for node in cls.body
           if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]
check("точный состав mixin", [node.name for node in methods] == NAMES,
      [node.name for node in methods])
check("GameServer наследует CharacterMixin", CharacterMixin in GameServer.__mro__)
check("методы доступны без обёрток",
      all(getattr(GameServer, name) is getattr(CharacterMixin, name) for name in NAMES))
check("parse_layout сохранил staticmethod",
      isinstance(CharacterMixin.__dict__["parse_layout"], staticmethod))
server_defs = {node.name for node in ast.walk(SRC.tree("dnd/server.py"))
               if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
check("в server.py нет повторных методов", not (set(NAMES) & server_defs),
      sorted(set(NAMES) & server_defs))

grant_calls = SRC.calls_in("grant_xp")
check("ручная команда использует единый writer опыта",
      "grant_experience" in grant_calls and "save_state" in grant_calls, sorted(grant_calls))
check("выбор персонажа проходит через доменный writer",
      {"apply_choice", "save_state"} <= SRC.calls_in("choose_character"),
      sorted(SRC.calls_in("choose_character")))

imports = {"." * node.level + (node.module or "") for node in ast.walk(tree)
           if isinstance(node, ast.ImportFrom)}
check("нет обратного импорта server", not ({"..server", "server"} & imports), imports)
code = ("import server; from server_logic.character import CharacterMixin; "
        "print(CharacterMixin in server.GameServer.__mro__)")
proc = subprocess.run([sys.executable, "-X", "utf8", "-c", code],
                      cwd=os.path.join(ROOT, "dnd"), capture_output=True, text=True,
                      encoding="utf-8", errors="replace")
check("плоский запуск", proc.returncode == 0 and proc.stdout.strip() == "True",
      proc.stderr[-300:])

print("этап 64: провалено: %d%s" % (len(bad), "" if bad else " — все проверки прошли"))
sys.exit(1 if bad else 0)
