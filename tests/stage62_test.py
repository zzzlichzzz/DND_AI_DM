"""Этап 62: клиентские проекции вынесены в server_logic/views.py."""
import ast
import os
import subprocess
import sys

ROOT = r"D:\vajno\Godot\DND"
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]

from dnd.server import GameServer  # noqa: E402
from dnd.server_logic.views import ViewsMixin  # noqa: E402
from _sources import SRC  # noqa: E402

bad = []
NAMES = ["map_view", "shop_view", "inventory_view",
         "weapon_damage_text", "armor_ac_text"]


def check(name, cond, extra=""):
    print(("  OK  " if cond else "  FAIL ") + name + ("   " + str(extra) if extra else ""))
    if not cond:
        bad.append(name)


tree = SRC.tree("dnd/server_logic/views.py")
cls = next(node for node in tree.body if isinstance(node, ast.ClassDef))
methods = [node.name for node in cls.body if isinstance(node, ast.FunctionDef)]
check("точный состав mixin", cls.name == "ViewsMixin" and methods == NAMES, methods)
check("GameServer наследует ViewsMixin", ViewsMixin in GameServer.__mro__)
check("методы доступны без обёрток",
      all(getattr(GameServer, name) is getattr(ViewsMixin, name) for name in NAMES))
check("в server.py нет повторных методов",
      all(name not in {node.name for node in ast.walk(SRC.tree("dnd/server.py"))
                       if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
          for name in NAMES))
check("статические помощники сохранены",
      isinstance(ViewsMixin.__dict__["weapon_damage_text"], staticmethod)
      and isinstance(ViewsMixin.__dict__["armor_ac_text"], staticmethod))
imports = {"." * node.level + (node.module or "") for node in ast.walk(tree)
           if isinstance(node, ast.ImportFrom)}
check("закрытые зависимости", imports == {"..", "..state", "state"}, imports)
check("нет импорта server", all(name not in {"server", "..server"} for name in imports))

srv = GameServer("тест")
srv.state = {"places": {}, "place": "", "players": {}}
check("пустая карта", srv.map_view() == {"places": [], "place": ""}, srv.map_view())
check("неизвестная сумка", srv.inventory_view("Нет") == [])
check("непредмет не имеет боевой подписи",
      srv.weapon_damage_text(None) == "" and srv.armor_ac_text(None) == "")

code = ("import server; from server_logic.views import ViewsMixin; "
        "print(ViewsMixin in server.GameServer.__mro__)")
proc = subprocess.run([sys.executable, "-X", "utf8", "-c", code],
                      cwd=os.path.join(ROOT, "dnd"), capture_output=True, text=True,
                      encoding="utf-8", errors="replace")
check("плоский запуск", proc.returncode == 0 and proc.stdout.strip() == "True",
      proc.stderr[-300:])

print("этап 62: провалено: %d%s" % (len(bad), "" if bad else " — все проверки прошли"))
sys.exit(1 if bad else 0)
