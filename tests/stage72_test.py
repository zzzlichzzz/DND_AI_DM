"""Этап 72: завершение боя и выдача добычи вынесены из server.py."""

import ast
import inspect
import subprocess
import sys
from pathlib import Path

from _sources import SRC

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dnd.server import GameServer
from dnd.server_logic.battle_completion import BattleCompletionMixin


METHODS = [
    "note_battle_foes", "battle_finished", "close_if_won", "award_loot",
    "close_battle",
]
ASYNC = {"close_if_won", "award_loot"}
CORE = {"ask_scene", "resolve_round", "_resolve_round", "build_battle_field"}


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
    module_source = SRC.source("dnd/server_logic/battle_completion.py")
    server_source = SRC.source("dnd/server.py")
    methods = class_methods(module_source, "BattleCompletionMixin")
    method_map = {node.name: node for node in methods}
    core_methods = {node.name: node for node in class_methods(server_source, "GameServer")}

    ok = True
    ok &= check("состав и порядок BattleCompletionMixin точны",
                [node.name for node in methods] == METHODS)
    ok &= check("BattleCompletionMixin входит в MRO GameServer",
                BattleCompletionMixin in GameServer.__mro__)
    ok &= check("методы наследуются без wrappers",
                all(GameServer.__dict__.get(name) is None and
                    getattr(GameServer, name) is getattr(BattleCompletionMixin, name)
                    for name in METHODS))
    ok &= check("методы удалены из core server.py",
                not (set(METHODS) & set(core_methods)))
    ok &= check("async/sync сохранены",
                all(inspect.iscoroutinefunction(getattr(BattleCompletionMixin, name)) ==
                    (name in ASYNC) for name in METHODS))

    previous = subprocess.run(
        ["git", "show", "ac1c44c:dnd/server.py"], cwd=ROOT,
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

    ok &= check("round/model orchestration осталось в core", CORE <= set(core_methods))
    close_calls = [node.func.attr for node in sorted(
        (node for node in ast.walk(method_map["close_if_won"])
         if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
         and isinstance(node.func.value, ast.Name) and node.func.value.id == "self"
         and node.func.attr in ("award_loot", "close_battle")),
        key=lambda node: (node.lineno, node.col_offset))]
    ok &= check("close_if_won выдаёт добычу до снятия боя",
                close_calls == ["award_loot", "close_battle"])
    award = method_map["award_loot"]
    hand = next((node for node in award.body if isinstance(node, ast.FunctionDef)
                 and node.name == "hand"), None)
    ok &= check("вложенный hand остался внутри award_loot", hand is not None)

    imports = [node for node in ast.walk(ast.parse(module_source))
               if isinstance(node, (ast.Import, ast.ImportFrom))]
    imported = {alias.name for node in imports for alias in node.names}
    modules = {node.module or "" for node in imports if isinstance(node, ast.ImportFrom)}
    ok &= check("нет обратного импорта server",
                "server" not in imported and
                all(module.rsplit(".", 1)[-1] != "server" for module in modules))
    flat = subprocess.run(
        [sys.executable, "-X", "utf8", "-c",
         "import server; from server_logic.battle_completion import BattleCompletionMixin; "
         "print(BattleCompletionMixin in server.GameServer.__mro__)"],
        cwd=ROOT / "dnd", capture_output=True, text=True)
    ok &= check("flat import выполняется",
                flat.returncode == 0 and flat.stdout.strip() == "True")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
