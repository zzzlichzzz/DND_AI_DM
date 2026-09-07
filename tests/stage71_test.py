"""Этап 71: тактическое поле и ходы врагов вынесены из server.py."""

import ast
import inspect
import subprocess
import sys
from pathlib import Path

from _sources import SRC

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dnd.server import GameServer
from dnd.server_logic.battlefield import BattlefieldMixin


METHODS = [
    "player_spots", "apply_enemy_moves", "roll_battle_initiative",
    "initiative_phrase", "intent_mark", "battle_model", "log_battle",
    "remember_mechanics", "battle_cmd", "battle_level", "enemy_cmd",
    "enemy_attacks", "log_enemy_moves", "battle_led", "run_tactician",
]
ASYNC = {"battle_cmd", "enemy_cmd", "enemy_attacks", "run_tactician"}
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
    module_source = SRC.source("dnd/server_logic/battlefield.py")
    server_source = SRC.source("dnd/server.py")
    methods = class_methods(module_source, "BattlefieldMixin")
    method_map = {node.name: node for node in methods}
    core_methods = {node.name: node for node in class_methods(server_source, "GameServer")}

    ok = True
    ok &= check("состав и порядок BattlefieldMixin точны",
                [node.name for node in methods] == METHODS)
    ok &= check("BattlefieldMixin входит в MRO GameServer",
                BattlefieldMixin in GameServer.__mro__)
    ok &= check("методы наследуются без wrappers",
                all(GameServer.__dict__.get(name) is None and
                    getattr(GameServer, name) is getattr(BattlefieldMixin, name)
                    for name in METHODS))
    ok &= check("методы удалены из core server.py",
                not (set(METHODS) & set(core_methods)))
    ok &= check("async/sync сохранены",
                all(inspect.iscoroutinefunction(getattr(BattlefieldMixin, name)) ==
                    (name in ASYNC) for name in METHODS))
    ok &= check("initiative_phrase сохранил staticmethod",
                isinstance(BattlefieldMixin.__dict__["initiative_phrase"], staticmethod))
    battle_calls = {node.func.id for node in ast.walk(method_map["battle_cmd"])
                    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)}
    enemy_calls = {node.func.id for node in ast.walk(method_map["enemy_attacks"])
                   if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)}
    move_calls = [node for node in ast.walk(method_map["battle_cmd"])
                  if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and
                  node.func.id == "validate_move"]
    move_keywords = {kw.arg for call in move_calls for kw in call.keywords}
    ok &= check("ход игрока передаёт карточку владельцу движения",
                "validate_move" in battle_calls and "entity" in move_keywords)
    ok &= check("атаки врагов используют запрет действий и единый расчёт",
                {"blocks_actions", "resolve_attack"} <= enemy_calls)

    ok &= check("round/model orchestration осталось в core", CORE <= set(core_methods))
    build_calls = {node.func.id for node in ast.walk(core_methods["build_battle_field"])
                   if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)}
    ok &= check("generate_scene seam остался в core build_battle_field",
                "generate_scene" in build_calls)
    tactic_calls = {node.func.id for node in ast.walk(method_map["run_tactician"])
                    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)}
    tactic_self_calls = {node.func.attr for node in ast.walk(method_map["run_tactician"])
                         if isinstance(node, ast.Call) and
                         isinstance(node.func, ast.Attribute) and
                         isinstance(node.func.value, ast.Name) and
                         node.func.value.id == "self"}
    ok &= check("run_tactician получает ходы от чистого планировщика",
                "plan_enemy_moves" in tactic_calls and
                "ask_scene" not in tactic_self_calls)

    imports = [node for node in ast.walk(ast.parse(module_source))
               if isinstance(node, (ast.Import, ast.ImportFrom))]
    imported = {alias.name for node in imports for alias in node.names}
    modules = {node.module or "" for node in imports if isinstance(node, ast.ImportFrom)}
    ok &= check("нет обратного импорта server",
                "server" not in imported and
                all(module.rsplit(".", 1)[-1] != "server" for module in modules))
    flat = subprocess.run(
        [sys.executable, "-X", "utf8", "-c",
         "import server; from server_logic.battlefield import BattlefieldMixin; "
         "print(BattlefieldMixin in server.GameServer.__mro__)"],
        cwd=ROOT / "dnd", capture_output=True, text=True)
    ok &= check("flat import выполняется",
                flat.returncode == 0 and flat.stdout.strip() == "True")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
