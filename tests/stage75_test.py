"""Этап 75: серверные эффекты вынесены из server.py."""

import ast
import inspect
import subprocess
import sys
from pathlib import Path

from _sources import SRC

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dnd.server import GameServer
from dnd.server_logic.effects import EffectsMixin


METHODS = ["apply_conditions", "expire_conditions", "condition_cmd"]
ASYNC = {"condition_cmd"}
CORE = {"context_report", "events_report", "close_event", "fold", "maybe_compress",
        "ask_scene", "resolve_round", "_resolve_round"}
PREVIOUS = "ee3654d37fe5e8e5d87a9e4725483d79fecfa100"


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
    module_source = SRC.source("dnd/server_logic/effects.py")
    server_source = SRC.source("dnd/server.py")
    methods = class_methods(module_source, "EffectsMixin")
    method_map = {node.name: node for node in methods}
    core_methods = {node.name: node for node in class_methods(server_source, "GameServer")}

    ok = True
    ok &= check("состав и порядок EffectsMixin точны",
                [node.name for node in methods] == METHODS)
    ok &= check("EffectsMixin входит в MRO GameServer", EffectsMixin in GameServer.__mro__)
    ok &= check("методы наследуются без wrappers",
                all(GameServer.__dict__.get(name) is None and
                    getattr(GameServer, name) is getattr(EffectsMixin, name)
                    for name in METHODS))
    ok &= check("методы удалены из core server.py", not (set(METHODS) & set(core_methods)))
    ok &= check("async/sync сохранены",
                all(inspect.iscoroutinefunction(getattr(EffectsMixin, name)) ==
                    (name in ASYNC) for name in METHODS))

    resolved = subprocess.run(
        ["git", "rev-parse", "ee3654d"], cwd=ROOT, text=True, encoding="utf-8",
        capture_output=True, check=True).stdout.strip()
    ok &= check("SHA непосредственного предыдущего коммита точен", resolved == PREVIOUS)
    previous = subprocess.run(
        ["git", "show", PREVIOUS + ":dnd/server.py"], cwd=ROOT,
        text=True, encoding="utf-8", capture_output=True, check=True).stdout
    previous_map = {node.name: node for node in class_methods(previous, "GameServer")}
    ast_mismatch = [name for name in METHODS
                    if ast.dump(method_map[name], include_attributes=False) !=
                    ast.dump(previous_map[name], include_attributes=False)]
    text_mismatch = [name for name in METHODS
                     if ast.get_source_segment(module_source, method_map[name]) !=
                     ast.get_source_segment(previous, previous_map[name])]
    ok &= check("AST совпадает с непосредственным предыдущим коммитом: " +
                ", ".join(ast_mismatch), not ast_mismatch)
    ok &= check("TEXT совпадает с непосредственным предыдущим коммитом: " +
                ", ".join(text_mismatch), not text_mismatch)

    ok &= check("model/round/events/compression boundaries остались в core",
                CORE <= set(core_methods))
    imports = [node for node in ast.walk(ast.parse(module_source))
               if isinstance(node, (ast.Import, ast.ImportFrom))]
    imported = {alias.name for node in imports for alias in node.names}
    modules = {node.module or "" for node in imports if isinstance(node, ast.ImportFrom)}
    ok &= check("нет обратного импорта server",
                "server" not in imported and
                all(module.rsplit(".", 1)[-1] != "server" for module in modules))
    flat = subprocess.run(
        [sys.executable, "-X", "utf8", "-c",
         "import server; from server_logic.effects import EffectsMixin; "
         "print(EffectsMixin in server.GameServer.__mro__)"],
        cwd=ROOT / "dnd", capture_output=True, text=True)
    ok &= check("flat import выполняется",
                flat.returncode == 0 and flat.stdout.strip() == "True")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
