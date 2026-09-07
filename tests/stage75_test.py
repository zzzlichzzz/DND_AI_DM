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
    apply_calls = {node.func.id for node in ast.walk(method_map["apply_conditions"])
                   if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)}
    expire_calls = {node.func.id for node in ast.walk(method_map["expire_conditions"])
                    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)}
    ok &= check("контроллер применяет состояние только через доменный writer",
                {"add_condition", "condition_kind"} <= apply_calls)
    ok &= check("контроллер тикает состояния только через доменный writer",
                "tick_conditions" in expire_calls)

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
