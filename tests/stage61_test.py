"""Этап 61: сопоставление имён противников вынесено в server_logic/names.py."""
import ast
import os
import subprocess
import sys

ROOT = r"D:\vajno\Godot\DND"
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]

from dnd import server as S  # noqa: E402
from dnd.server_logic import names  # noqa: E402
from _sources import SRC  # noqa: E402

bad = []


def check(name, cond, extra=""):
    print(("  OK  " if cond else "  FAIL ") + name + ("   " + str(extra) if extra else ""))
    if not cond:
        bad.append(name)


tree = SRC.tree("dnd/server_logic/names.py")
funcs = [node.name for node in tree.body if isinstance(node, ast.FunctionDef)]
check("точный состав", funcs == ["_squash", "enemy_unit_name"], funcs)
check("тождественный фасад", S._squash is names._squash
      and S.enemy_unit_name is names.enemy_unit_name)
check("в server.py нет повторных определений",
      not any(isinstance(node, ast.FunctionDef) and node.name in funcs
              for node in SRC.tree("dnd/server.py").body))
imports = {"." * node.level + (node.module or "") for node in ast.walk(tree)
           if isinstance(node, ast.ImportFrom)}
check("зависимость только от parse", imports == {"..parse", "parse"}, imports)
check("нет обратного импорта server", all(name not in {"server", "..server"} for name in imports))

units = {"Аня": {"is_player": True}, "Гоблин": {}, "Гоблин 2": {}, "Орк": {}}
check("точное имя", names.enemy_unit_name(units, "Орк") == "Орк")
check("пробел перед номером незначим",
      names.enemy_unit_name(units, "Гоблин2") == "Гоблин 2")
check("повтор тёзки получает следующего",
      names.enemy_unit_name(units, "Гоблин", {"Гоблин"}) == "Гоблин 2")
check("игрок не становится противником", names.enemy_unit_name(units, "Аня") is None)

code = ("import server; from server_logic import names; "
        "print(server.enemy_unit_name is names.enemy_unit_name)")
proc = subprocess.run([sys.executable, "-X", "utf8", "-c", code],
                      cwd=os.path.join(ROOT, "dnd"), capture_output=True, text=True,
                      encoding="utf-8", errors="replace")
check("плоский фасад работает", proc.returncode == 0 and proc.stdout.strip() == "True",
      proc.stderr[-300:])

print("этап 61: провалено: %d%s" % (len(bad), "" if bad else " — все проверки прошли"))
sys.exit(1 if bad else 0)
