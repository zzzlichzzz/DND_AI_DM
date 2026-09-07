"""Этап 76: дебаг-сценарии вынесены из server.py."""

import ast
import inspect
import subprocess
import sys
from pathlib import Path

from _sources import SRC

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dnd.server import GameServer
from dnd.server_logic.debug import DebugMixin


CONSTANTS = ["DEBUG_SHOP_STOCK", "DEBUG_PURSE", "DEBUG_BAG", "DEBUG_PLACE",
             "DEBUG_TRADER", "DEBUG_SCENARIOS"]
METHODS = ["debug_report", "debug_cmd", "debug_shop"]
ORDER = ["DEBUG_SHOP_STOCK", "DEBUG_PURSE", "DEBUG_BAG", "DEBUG_PLACE",
         "DEBUG_TRADER", "debug_report", "debug_cmd", "debug_shop", "DEBUG_SCENARIOS"]
ASYNC = {"debug_cmd", "debug_shop"}
CORE = {"scene_is_empty", "ask_scene", "resolve_round", "_resolve_round", "fold",
        "maybe_compress"}
PREVIOUS = "80f5d04c1fd00fd58214cee61e2c1195e7624ae2"


def check(label, condition):
    print(("ok  " if condition else "FAIL") + " " + label)
    return bool(condition)


def class_node(source, class_name):
    return next(node for node in ast.parse(source).body
                if isinstance(node, ast.ClassDef) and node.name == class_name)


def definitions(cls):
    result = []
    for node in cls.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            result.append((node.name, node))
        elif isinstance(node, ast.Assign) and len(node.targets) == 1 \
                and isinstance(node.targets[0], ast.Name):
            result.append((node.targets[0].id, node))
    return result


def main():
    module_source = SRC.source("dnd/server_logic/debug.py")
    server_source = SRC.source("dnd/server.py")
    moved = definitions(class_node(module_source, "DebugMixin"))
    moved_map = dict(moved)
    core = definitions(class_node(server_source, "GameServer"))
    core_map = dict(core)

    ok = True
    ok &= check("состав и class-body порядок DebugMixin точны",
                [name for name, _node in moved] == ORDER)
    ok &= check("DebugMixin входит в MRO GameServer", DebugMixin in GameServer.__mro__)
    ok &= check("методы наследуются без wrappers",
                all(GameServer.__dict__.get(name) is None and
                    getattr(GameServer, name) is getattr(DebugMixin, name)
                    for name in METHODS))
    ok &= check("class API констант наследуется без копий",
                all(name not in GameServer.__dict__ and
                    getattr(GameServer, name) is getattr(DebugMixin, name)
                    for name in CONSTANTS))
    ok &= check("debug definitions удалены из core server.py",
                not (set(ORDER) & set(core_map)))
    ok &= check("async/sync сохранены",
                all(inspect.iscoroutinefunction(getattr(DebugMixin, name)) ==
                    (name in ASYNC) for name in METHODS))

    resolved = subprocess.run(
        ["git", "rev-parse", "80f5d04"], cwd=ROOT, text=True, encoding="utf-8",
        capture_output=True, check=True).stdout.strip()
    ok &= check("SHA непосредственного предыдущего коммита точен", resolved == PREVIOUS)
    previous = subprocess.run(
        ["git", "show", PREVIOUS + ":dnd/server.py"], cwd=ROOT,
        text=True, encoding="utf-8", capture_output=True, check=True).stdout
    previous_map = dict(definitions(class_node(previous, "GameServer")))
    ast_mismatch = [name for name in ORDER
                    if ast.dump(moved_map[name], include_attributes=False) !=
                    ast.dump(previous_map[name], include_attributes=False)]
    text_mismatch = [name for name in ORDER
                     if ast.get_source_segment(module_source, moved_map[name]) !=
                     ast.get_source_segment(previous, previous_map[name])]
    ok &= check("AST совпадает с непосредственным предыдущим коммитом: " +
                ", ".join(ast_mismatch), not ast_mismatch)
    ok &= check("TEXT совпадает с непосредственным предыдущим коммитом: " +
                ", ".join(text_mismatch), not text_mismatch)

    ok &= check("DEBUG_SCENARIOS хранит тот же function object DebugMixin.debug_shop",
                DebugMixin.DEBUG_SCENARIOS["shop"][0] is DebugMixin.debug_shop)
    ok &= check("унаследованный class API хранит тот же GameServer.debug_shop",
                GameServer.DEBUG_SCENARIOS["shop"][0] is GameServer.debug_shop)
    ok &= check("model/round/events/compression boundaries остались в core",
                CORE <= set(core_map))
    imports = [node for node in ast.walk(ast.parse(module_source))
               if isinstance(node, (ast.Import, ast.ImportFrom))]
    imported = {alias.name for node in imports for alias in node.names}
    modules = {node.module or "" for node in imports if isinstance(node, ast.ImportFrom)}
    ok &= check("нет обратного импорта server",
                "server" not in imported and
                all(module.rsplit(".", 1)[-1] != "server" for module in modules))
    flat = subprocess.run(
        [sys.executable, "-X", "utf8", "-c",
         "import server; from server_logic.debug import DebugMixin; "
         "print(DebugMixin in server.GameServer.__mro__, "
         "server.GameServer.DEBUG_SCENARIOS['shop'][0] is server.GameServer.debug_shop)"],
        cwd=ROOT / "dnd", capture_output=True, text=True)
    ok &= check("flat import и function identity выполняются",
                flat.returncode == 0 and flat.stdout.strip() == "True True")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
