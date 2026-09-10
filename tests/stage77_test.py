"""Этап 77: финальная граница и фасад сервера закреплены целиком."""

import ast
import importlib
import inspect
import subprocess
import sys
from pathlib import Path

from _sources import SRC

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import dnd.server as server  # noqa: E402
from dnd.server_logic import contract, names  # noqa: E402


CORE_METHODS = {
    "__init__", "send", "broadcast", "system", "state_for", "send_state",
    "send_scene", "close_writer", "add_client", "pending_names", "maybe_resolve",
    "handle", "waiting_line", "_difficulty_dc", "set_thinking", "set_difficulty",
    "set_scene_type", "set_town_size", "allowed", "unconscious_refusal",
    "roll_text", "hp_line", "announce_hp", "scene_is_empty", "ask_scene",
    "resolve_round", "_resolve_round", "build_battle_field", "context_report",
    "events_report", "close_event", "fold", "maybe_compress",
}
CORE_ASYNC = {
    "send", "broadcast", "system", "send_state", "send_scene", "close_writer",
    "add_client", "maybe_resolve", "handle", "set_thinking", "set_difficulty",
    "set_scene_type", "set_town_size", "allowed", "announce_hp", "ask_scene",
    "resolve_round", "_resolve_round", "build_battle_field", "close_event", "fold",
    "maybe_compress",
}
CORE_STATIC = {"close_writer", "unconscious_refusal", "roll_text", "hp_line",
               "scene_is_empty"}

MIXINS = [
    ("debug", "DebugMixin", {"debug_report", "debug_cmd", "debug_shop"},
     {"debug_cmd", "debug_shop"}, set()),
    ("effects", "EffectsMixin", {"apply_conditions", "expire_conditions",
                                  "condition_cmd"}, {"condition_cmd"}, set()),
    ("journal", "JournalMixin", {"add_fact", "knowledge_report", "forget_fact"},
     {"add_fact", "forget_fact"}, set()),
    ("trade", "TradeMixin", {"trader_here", "trade_refusal", "shop_report",
                              "visit_trader", "buy_item", "sell_item", "open_trader",
                              "apply_scene_traders", "trader_cmd", "traders_report"},
     {"visit_trader", "buy_item", "sell_item", "trader_cmd"}, set()),
    ("battle_completion", "BattleCompletionMixin",
     {"note_battle_foes", "battle_finished", "close_if_won", "award_xp",
      "award_loot", "close_battle"}, {"close_if_won", "award_xp", "award_loot"}, set()),
    ("battlefield", "BattlefieldMixin",
     {"player_spots", "apply_enemy_moves", "roll_battle_initiative",
      "initiative_phrase", "intent_mark", "battle_model", "log_battle",
      "remember_mechanics", "battle_cmd", "battle_level", "enemy_cmd",
      "enemy_attacks", "log_enemy_moves", "battle_led", "run_tactician"},
     {"battle_cmd", "enemy_cmd", "enemy_attacks", "run_tactician"},
     {"initiative_phrase"}),
    ("spells", "SpellsMixin", {"spell_cell", "cast_spell_cmd", "deal_spell_hit",
                                "deal_area"},
     {"cast_spell_cmd", "deal_spell_hit", "deal_area"}, set()),
    ("direct_attacks", "DirectAttacksMixin",
     {"wound_mark", "attack_refusal", "attack_cmd", "punch_cmd", "deal_attack"},
     {"attack_cmd", "punch_cmd", "deal_attack"}, set()),
    ("item_actions", "ItemActionsMixin", {"use_item", "match_throw", "throw_item"},
      {"use_item", "throw_item"}, {"match_throw"}),
    ("class_features", "ClassFeaturesMixin", {"feature_cmd", "rest_cmd"},
     {"feature_cmd", "rest_cmd"}, set()),
    ("action_economy", "ActionEconomyMixin",
     {"action_used_count", "action_capacity", "can_spend_action",
      "action_descriptions", "spend_bonus_action", "activate_action_surge",
      "action_refusal", "movement_left", "spend_action", "battle_stand",
      "disengage_cmd", "provoked_attacks", "resolve_reactions"},
     {"disengage_cmd", "resolve_reactions"}, set()),
    ("gear", "GearMixin", {"gear_report", "equip_cmd", "unequip_cmd", "size_cmd"},
     {"equip_cmd", "unequip_cmd", "size_cmd"}, set()),
    ("items", "ItemsMixin", {"give_item", "catalog_line", "item_refusal",
                              "item_line", "announce_items", "drop_item", "pass_item",
                              "inventory_report"},
     {"give_item", "announce_items", "drop_item", "pass_item"},
     {"catalog_line", "item_line"}),
    ("character", "CharacterMixin",
      {"edit_sheet", "sheet_report", "stat_roll", "parse_layout", "stats_refusal",
       "stats_save", "main_stats_cmd", "set_stat_cmd", "set_main_cmd",
       "choose_character", "grant_xp"},
      {"edit_sheet", "stat_roll", "stats_save", "main_stats_cmd", "set_stat_cmd",
       "set_main_cmd", "choose_character", "grant_xp"}, {"parse_layout"}),
    ("health", "HealthMixin", {"set_health", "aid", "hp_refusal", "hurt_player",
                                "roll_death_saves", "apply_scene_hp"},
     {"set_health", "aid", "hurt_player"}, set()),
    ("views", "ViewsMixin", {"map_view", "shop_view", "inventory_view",
                              "weapon_damage_text", "armor_ac_text"},
     set(), {"weapon_damage_text", "armor_ac_text"}),
]

CONTRACT_NAMES = {
    "HELP_TEXT", "SHEET_COMMANDS", "PROTO_VERSION", "LIMITS_MESSAGE",
    "CONDITION_CLEARED", "BATTLE_THINKING_BUDGET", "PEACE_THINKING_BUDGET",
    "MAP_THINKING_BUDGET", "NARRATOR_THINKING_BUDGET", "EMPTY_LOOT_FACT",
    "CLIENT_FIELDS", "COMMAND_META", "KNOWN_COMMANDS", "UNCONSCIOUS_ALLOWED",
    "_distance", "nearest_commands",
}
NAME_FACADE = {"_squash", "enemy_unit_name"}


def check(label, condition):
    print(("ok  " if condition else "FAIL") + " " + label)
    return bool(condition)


def class_node(tree, name):
    return next(node for node in tree.body
                if isinstance(node, ast.ClassDef) and node.name == name)


def methods(node):
    return {item.name: item for item in node.body
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))}


def bare_calls(node):
    return {item.func.id for item in ast.walk(node)
            if isinstance(item, ast.Call) and isinstance(item.func, ast.Name)}


def imports_server(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            if any(alias.name in {"server", "dnd.server"} for alias in node.names):
                return True
        elif isinstance(node, ast.ImportFrom):
            if node.module in {"server", "dnd.server"}:
                return True
            if not node.module and any(alias.name == "server" for alias in node.names):
                return True
    return False


def main():
    server_tree = SRC.tree("dnd/server.py")
    game_node = class_node(server_tree, "GameServer")
    core = methods(game_node)
    ok = True

    ok &= check("точный конечный состав core GameServer", set(core) == CORE_METHODS)
    ok &= check("async/sync core сохранены",
                {name for name, node in core.items()
                 if isinstance(node, ast.AsyncFunctionDef)} == CORE_ASYNC)
    core_static = {item.name for item in game_node.body
                   if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and
                   any(isinstance(dec, ast.Name) and dec.id == "staticmethod"
                       for dec in item.decorator_list)}
    ok &= check("staticmethod core точны", core_static == CORE_STATIC)

    top_defs = {node.name for node in server_tree.body
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
    ok &= check("top-level server содержит только composition root и CLI",
                top_defs == {"GameServer", "run_check", "save_summary", "main"})

    expected_classes = []
    owned = set()
    duplicate = set()
    for module_name, class_name, expected, async_names, static_names in MIXINS:
        module = importlib.import_module(f"dnd.server_logic.{module_name}")
        mixin = getattr(module, class_name)
        expected_classes.append(mixin)
        tree = SRC.tree(f"dnd/server_logic/{module_name}.py")
        direct = methods(class_node(tree, class_name))
        ok &= check(f"точный владелец методов {class_name}", set(direct) == expected)
        ok &= check(f"async/sync {class_name} сохранены",
                    {name for name in expected if inspect.iscoroutinefunction(
                        getattr(mixin, name))} == async_names)
        actual_static = {name for name in expected
                         if isinstance(mixin.__dict__.get(name), staticmethod)}
        ok &= check(f"staticmethod {class_name} точны", actual_static == static_names)
        ok &= check(f"методы {class_name} наследуются без wrappers",
                    all(name not in server.GameServer.__dict__ and
                        getattr(server.GameServer, name) is getattr(mixin, name)
                        for name in expected))
        duplicate |= owned & expected
        owned |= expected

    runtime_mro = list(server.GameServer.__mro__)
    ok &= check("MRO GameServer точен",
                runtime_mro == [server.GameServer] + expected_classes + [object])
    ast_bases = [base.id for base in game_node.bases if isinstance(base, ast.Name)]
    ok &= check("порядок mixin в исходнике совпадает с runtime MRO",
                ast_bases == [cls.__name__ for cls in expected_classes])
    ok &= check("между mixin нет конфликтов имён", not duplicate)
    ok &= check("core не перекрывает методы mixin", not (set(core) & owned))
    ok &= check("всего распределено 101 метод контроллеров", len(owned) == 101)

    from dnd.server_logic.debug import DebugMixin
    from dnd.server_logic.gear import GearMixin
    ok &= check("class API debug и gear наследуется без копий",
                "EQUIP_REFUSALS" not in server.GameServer.__dict__ and
                server.GameServer.EQUIP_REFUSALS is GearMixin.EQUIP_REFUSALS and
                "DEBUG_SCENARIOS" not in server.GameServer.__dict__ and
                server.GameServer.DEBUG_SCENARIOS is DebugMixin.DEBUG_SCENARIOS)
    ok &= check("DEBUG_SCENARIOS хранит унаследованный function object",
                DebugMixin.DEBUG_SCENARIOS["shop"][0] is DebugMixin.debug_shop and
                server.GameServer.DEBUG_SCENARIOS["shop"][0] is
                server.GameServer.debug_shop)

    ok &= check("контрактный фасад сохраняет identity",
                all(getattr(server, name) is getattr(contract, name)
                    for name in CONTRACT_NAMES))
    ok &= check("фасад имён противников сохраняет identity",
                all(getattr(server, name) is getattr(names, name)
                    for name in NAME_FACADE))

    logic_paths = [path for path in SRC.files() if path.startswith("dnd/server_logic/")]
    reverse = [path for path in logic_paths if imports_server(SRC.tree(path))]
    ok &= check("server_logic не импортирует composition root", not reverse)

    ok &= check("ask_scene использует module-global generate_scene seam",
                "generate_scene" in bare_calls(core["ask_scene"]))
    ok &= check("build_battle_field использует module-global generate_scene seam",
                "generate_scene" in bare_calls(core["build_battle_field"]))
    ok &= check("fold использует module-global fold_event seam",
                "fold_event" in bare_calls(core["fold"]))
    logic_calls = {item.func.id for path in logic_paths for item in ast.walk(SRC.tree(path))
                   if isinstance(item, ast.Call) and isinstance(item.func, ast.Name)}
    ok &= check("model seams не утекли в контроллеры",
                not ({"generate_scene", "fold_event"} & logic_calls))

    flat = subprocess.run(
        [sys.executable, "-X", "utf8", "-c",
         "import server; from server_logic.debug import DebugMixin; "
         "print(DebugMixin in server.GameServer.__mro__, "
         "server.nearest_commands is __import__('server_logic.contract', "
         "fromlist=['nearest_commands']).nearest_commands)"],
        cwd=ROOT / "dnd", capture_output=True, text=True)
    ok &= check("плоский совместимый запуск сохраняет MRO и фасад",
                flat.returncode == 0 and flat.stdout.strip() == "True True")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
