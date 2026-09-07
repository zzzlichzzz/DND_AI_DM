"""Этап 73: торговля вынесена из server.py."""

import ast
import inspect
import subprocess
import sys
from pathlib import Path

from _sources import SRC

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dnd.server import GameServer
from dnd.server_logic.trade import TradeMixin
from dnd.server_logic.views import ViewsMixin


METHODS = [
    "trader_here", "trade_refusal", "shop_report", "visit_trader", "buy_item",
    "sell_item", "open_trader", "apply_scene_traders", "trader_cmd", "traders_report",
]
ASYNC = {"visit_trader", "buy_item", "sell_item", "trader_cmd"}
CORE = {"add_fact", "knowledge_report", "forget_fact", "apply_conditions",
        "expire_conditions", "condition_cmd", "ask_scene", "resolve_round", "fold"}
PREVIOUS = "30bc1a798378b0a69744f9414615fc93967d0dda"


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
    module_source = SRC.source("dnd/server_logic/trade.py")
    server_source = SRC.source("dnd/server.py")
    methods = class_methods(module_source, "TradeMixin")
    method_map = {node.name: node for node in methods}
    core_methods = {node.name: node for node in class_methods(server_source, "GameServer")}

    ok = True
    ok &= check("состав и порядок TradeMixin точны",
                [node.name for node in methods] == METHODS)
    ok &= check("TradeMixin входит в MRO GameServer", TradeMixin in GameServer.__mro__)
    ok &= check("методы наследуются без wrappers",
                all(GameServer.__dict__.get(name) is None and
                    getattr(GameServer, name) is getattr(TradeMixin, name)
                    for name in METHODS))
    ok &= check("методы удалены из core server.py", not (set(METHODS) & set(core_methods)))
    ok &= check("async/sync сохранены",
                all(inspect.iscoroutinefunction(getattr(TradeMixin, name)) ==
                    (name in ASYNC) for name in METHODS))

    resolved = subprocess.run(
        ["git", "rev-parse", "30bc1a7"], cwd=ROOT, text=True, encoding="utf-8",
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

    ok &= check("journal/effects/model/round orchestration осталось в core",
                CORE <= set(core_methods))
    ok &= check("shop_view остаётся в ViewsMixin",
                "shop_view" in ViewsMixin.__dict__ and
                GameServer.shop_view is ViewsMixin.shop_view)
    imports = [node for node in ast.walk(ast.parse(module_source))
               if isinstance(node, (ast.Import, ast.ImportFrom))]
    imported = {alias.name for node in imports for alias in node.names}
    modules = {node.module or "" for node in imports if isinstance(node, ast.ImportFrom)}
    ok &= check("нет обратного импорта server",
                "server" not in imported and
                all(module.rsplit(".", 1)[-1] != "server" for module in modules))
    flat = subprocess.run(
        [sys.executable, "-X", "utf8", "-c",
         "import server; from server_logic.trade import TradeMixin; "
         "print(TradeMixin in server.GameServer.__mro__)"],
        cwd=ROOT / "dnd", capture_output=True, text=True)
    ok &= check("flat import выполняется",
                flat.returncode == 0 and flat.stdout.strip() == "True")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
