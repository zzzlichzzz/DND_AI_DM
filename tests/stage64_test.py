"""Этап 64: карточка и характеристики вынесены в server_logic/character.py."""
import ast
import hashlib
import os
import subprocess
import sys

ROOT = r"D:\vajno\Godot\DND"
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]

from dnd.server import GameServer  # noqa: E402
from dnd.server_logic.character import CharacterMixin  # noqa: E402
from _sources import SRC  # noqa: E402

bad = []
NAMES = ["edit_sheet", "sheet_report", "stat_roll", "parse_layout", "stats_refusal",
         "stats_save", "main_stats_cmd", "set_stat_cmd", "set_main_cmd", "grant_xp"]
TEXT_SHA256 = {
    "edit_sheet": "18c696001c3864b03c253d57e542201173b85b3b4c97fa51947a7f2f23a3e433",
    "sheet_report": "74d8aee9f865bfc01c4b31ca068c21f0c18149225131adf97345ced045f76b11",
    "stat_roll": "a85ebd48b86402e0e0756652eaba9ddec4f2f74c053ed89738a7bf9878e03734",
    "parse_layout": "43eddd760b3ef5572d7d115adf6b6b9bdcdc1e4bbdd210799530fea2a25a9e5f",
    "stats_refusal": "c78e38b4d4318a239bc0e5b1f2a5bdc5d544594da35f9d259b87ae25599ff3d6",
    "stats_save": "cba289c3ccbd8821ff047183d2d65a1753960ddb4fe84de68846c1b9b98338c0",
    "main_stats_cmd": "ff26253f2ac1e42c56e675e737511f4e1902e80946c1a94d13bd039f382d4b2e",
    "set_stat_cmd": "988c79f38d48d82bbf36c217e637bd6de9499a1e5a28c2f84a9c247699789305",
    "set_main_cmd": "a6afd086c7c537713d956c89c9751cb1e5d76098e1e2256a5b124bf77ca4aa4e",
    "grant_xp": "8569435d746b0b0e3d0dd0c0fb837038faad6fa3d23f876415711214cde28aeb",
}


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

hashes = {node.name: hashlib.sha256(
              ast.get_source_segment(source, node).encode()).hexdigest()
          for node in methods}
check("TEXT дословно совпадает с предыдущим коммитом", hashes == TEXT_SHA256,
      {name: value for name, value in hashes.items() if TEXT_SHA256.get(name) != value})
previous = subprocess.run(["git", "show", "5ee6fba:dnd/server.py"], cwd=ROOT,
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
code = ("import server; from server_logic.character import CharacterMixin; "
        "print(CharacterMixin in server.GameServer.__mro__)")
proc = subprocess.run([sys.executable, "-X", "utf8", "-c", code],
                      cwd=os.path.join(ROOT, "dnd"), capture_output=True, text=True,
                      encoding="utf-8", errors="replace")
check("плоский запуск", proc.returncode == 0 and proc.stdout.strip() == "True",
      proc.stderr[-300:])

print("этап 64: провалено: %d%s" % (len(bad), "" if bad else " — все проверки прошли"))
sys.exit(1 if bad else 0)
