"""Этап 70: применение заклинаний вынесено из server.py без смены API."""

import ast
import hashlib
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
EXPECTED_SHA = {
    "spell_cell": "9093348fbe9178363808d0209716a751dad60f383413150f46e7d3329525dac8",
    "cast_spell_cmd": "fa8e46d978a6078eb3192edabef6943cba789381a650c4aa83aff9793f9090e0",
    "deal_spell_hit": "11e8d188b2be549043896605c88e9839325c614bca0537805e5b7add0c7a6af9",
    "deal_area": "9b6cdafed5513abe61cb0b497efc4298fe24d0cd983cf4d8d21c99ad4db6ae36",
}


def check(label, condition):
    print(("ok  " if condition else "FAIL") + " " + label)
    return bool(condition)


def class_methods(source, class_name):
    tree = ast.parse(source)
    cls = next(node for node in tree.body
               if isinstance(node, ast.ClassDef) and node.name == class_name)
    return [node for node in cls.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]


def normalized(node):
    return ast.dump(node, include_attributes=False)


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

    actual_sha = {}
    for name, node in method_map.items():
        segment = ast.get_source_segment(module_source, node)
        actual_sha[name] = hashlib.sha256(segment.encode("utf-8")).hexdigest()
    ok &= check("дословные SHA методов сохранены", actual_sha == EXPECTED_SHA)

    previous = subprocess.run(
        ["git", "show", "86f450f:dnd/server.py"], cwd=ROOT,
        text=True, encoding="utf-8", capture_output=True, check=True).stdout
    previous_methods = {node.name: node for node in
                        class_methods(previous, "GameServer")}
    ok &= check("AST совпадает с непосредственным предыдущим коммитом",
                all(normalized(method_map[name]) == normalized(previous_methods[name])
                    for name in METHODS))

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
