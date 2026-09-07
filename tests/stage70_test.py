"""Этап 70: применение заклинаний вынесено из server.py без смены API."""

import ast
import inspect
import subprocess
import sys
from pathlib import Path

from _sources import SRC

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dnd.server import GameServer
from dnd.server_logic.spells import SpellsMixin


METHODS = ["spell_cell", "cast_spell_cmd", "deal_spell_hit", "deal_area"]


def check(label, condition):
    print(("ok  " if condition else "FAIL") + " " + label)
    return bool(condition)


def class_methods(source, class_name):
    tree = ast.parse(source)
    cls = next(node for node in tree.body
               if isinstance(node, ast.ClassDef) and node.name == class_name)
    return [node for node in cls.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]


def main():
    module_source = SRC.source("dnd/server_logic/spells.py")
    server_source = SRC.source("dnd/server.py")
    methods = class_methods(module_source, "SpellsMixin")
    method_map = {node.name: node for node in methods}

    ok = True
    ok &= check("состав и порядок SpellsMixin точны",
                [node.name for node in methods] == METHODS)
    ok &= check("SpellsMixin входит в MRO GameServer", SpellsMixin in GameServer.__mro__)
    ok &= check("методы наследуются без wrappers",
                all(GameServer.__dict__.get(name) is None and
                    getattr(GameServer, name) is getattr(SpellsMixin, name)
                    for name in METHODS))
    ok &= check("методы удалены из core server.py",
                all(name not in {node.name for node in
                                 class_methods(server_source, "GameServer")}
                    for name in METHODS))
    ok &= check("async/sync сохранены",
                not inspect.iscoroutinefunction(SpellsMixin.spell_cell) and
                all(inspect.iscoroutinefunction(getattr(SpellsMixin, name))
                    for name in METHODS[1:]))
    cast_calls = {node.func.id for node in ast.walk(method_map["cast_spell_cmd"])
                  if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)}
    area_calls = {node.func.id for node in ast.walk(method_map["deal_area"])
                  if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)}
    save_calls = [node for node in ast.walk(method_map["deal_area"])
                  if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and
                  node.func.attr == "save_check"]
    save_keywords = {kw.arg for call in save_calls for kw in call.keywords}
    ok &= check("заклинание проверяет доменный запрет действия",
                "blocks_actions" in cast_calls)
    ok &= check("AoE получает последствия состояния из домена",
                "save_effect" in area_calls)
    ok &= check("спасбросок получает вид, режим и автоматический провал",
                {"kind", "mode", "automatic_failure"} <= save_keywords)

    imports = [node for node in ast.walk(ast.parse(module_source))
               if isinstance(node, (ast.Import, ast.ImportFrom))]
    ok &= check("нет обратного импорта server",
                all("server" not in ([alias.name for alias in node.names]
                                     if isinstance(node, ast.Import) else
                                     [node.module or ""])
                    for node in imports))
    flat = subprocess.run(
        [sys.executable, "-c", "from server_logic.spells import SpellsMixin"],
        cwd=ROOT / "dnd", capture_output=True, text=True)
    ok &= check("flat import выполняется", flat.returncode == 0)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
