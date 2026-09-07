"""Этап 65: предметы вынесены в server_logic/items.py."""
import ast
import hashlib
import os
import subprocess
import sys

ROOT = r"D:\vajno\Godot\DND"
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]

from dnd.server import GameServer  # noqa: E402
from dnd.server_logic.items import ItemsMixin  # noqa: E402
from _sources import SRC  # noqa: E402

bad = []
NAMES = ["give_item", "catalog_line", "item_refusal", "item_line", "announce_items",
         "drop_item", "pass_item", "inventory_report"]
TEXT_SHA256 = {
    "give_item": "e8dcb3313cdd547435a121a76e3336ec7b40c8f590c1450c9a9b785653e7674d",
    "catalog_line": "330fb8070f77fe095bab532ddf936ac35deb90ea3aa4e14769efdc2a70fdc986",
    "item_refusal": "a6e24da006b0d113a34238ef6f315c71b0b21ec1e4182fb3969be039f36bab1d",
    "item_line": "7c40764a52662baaee5f19786b09b709284f83758fcfa0d529549598e10c9447",
    "announce_items": "889beeee782eba402fb217766c0c0775fe1c96ab7cd5704a052d2f623983f7a9",
    "drop_item": "43fb875635fd256b13633be09afa437b6a0e8c107500b80dd01c18fdbeed7a74",
    "pass_item": "54988a5b1424914285783e8ea591b8708ad8fbb20b6b0f210ed9393cb4e0537a",
    "inventory_report": "3766739a2296dabc342674d4505a95c6b65494f40aa8fe8252c6ccacb4b35824",
}


def check(name, condition, extra=""):
    print(("  OK  " if condition else "  FAIL ") + name
          + ("   " + str(extra) if extra else ""))
    if not condition:
        bad.append(name)


path = "dnd/server_logic/items.py"
source = SRC.source(path)
tree = SRC.tree(path)
cls = next(node for node in tree.body if isinstance(node, ast.ClassDef)
           and node.name == "ItemsMixin")
methods = [node for node in cls.body
           if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]
check("точный состав mixin", [node.name for node in methods] == NAMES,
      [node.name for node in methods])
check("GameServer наследует ItemsMixin", ItemsMixin in GameServer.__mro__)
check("методы доступны без обёрток",
      all(getattr(GameServer, name) is getattr(ItemsMixin, name) for name in NAMES))
check("статические методы сохранены",
      all(isinstance(ItemsMixin.__dict__[name], staticmethod)
          for name in ("catalog_line", "item_line")))
server_defs = {node.name for node in ast.walk(SRC.tree("dnd/server.py"))
               if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
check("в server.py нет повторных методов", not (set(NAMES) & server_defs),
      sorted(set(NAMES) & server_defs))
check("методы этапа 68 вынесены ровно по одному",
      all(SRC.defs(name) == 1 and name in {
          node.name for node in ast.walk(SRC.tree("dnd/server_logic/item_actions.py"))
          if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
          for name in ("use_item", "match_throw", "throw_item")))

hashes = {node.name: hashlib.sha256(
              ast.get_source_segment(source, node).encode()).hexdigest()
          for node in methods}
check("TEXT дословно совпадает с предыдущим коммитом", hashes == TEXT_SHA256,
      {name: value for name, value in hashes.items() if TEXT_SHA256.get(name) != value})
previous = subprocess.run(["git", "show", "5c86aff:dnd/server.py"], cwd=ROOT,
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
code = ("import server; from server_logic.items import ItemsMixin; "
        "print(ItemsMixin in server.GameServer.__mro__)")
proc = subprocess.run([sys.executable, "-X", "utf8", "-c", code],
                      cwd=os.path.join(ROOT, "dnd"), capture_output=True, text=True,
                      encoding="utf-8", errors="replace")
check("плоский запуск", proc.returncode == 0 and proc.stdout.strip() == "True",
      proc.stderr[-300:])

print("этап 65: провалено: %d%s" % (len(bad), "" if bad else " — все проверки прошли"))
sys.exit(1 if bad else 0)
