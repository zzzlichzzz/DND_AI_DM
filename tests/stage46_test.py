# -*- coding: utf-8 -*-
"""Этап 46: снаряжение (сумка, надетое, мерка, класс брони) вынесено в dnd/gear.py.

Требование пользователя дословно: «делай коммит и приступай к следующему слою боя»
и ранее: «код должен быть точно таким же как до изменений, проверки все проходиться
и реально работать, а так же нужно будет проверить на живой модели что всё работает».

Перенесено 23 имени тремя сегментами:
  A. сумка и надетое (21): clean_inventory, inventory_names, clean_equipped,
     worn_slots, worn_name, worn_info, worn_items, worn_line, 6 кодов EQUIP_*,
     equip_item, unequip_item, set_size, item_visible, visible_items, visible_line,
     inventory_line;
  B. armor_class — единственное место, где считается КД игрока;
  C. match_inventory — одна точка опознания предмета в сумке для всех команд.

Дом — ВЕРХНИЙ уровень рядом со state.py, как у карточки героя (этап 43): снаряжение
не справочник о мире и не место, а слой над карточкой; вниз смотрит только в каталог
предметов (content/items), слой слова (text), эффекты и карточку — все зависимостью
ниже. Внутрь content его не положить: там нет понятия «сумка игрока».

ГРАНИЦА. «Что лежит в сумке, что надето и каков класс брони» отвечает dnd/gear.py;
поля карточки inventory/equipped пишут живущие здесь же clean_inventory (форму),
equip_item/unequip_item (переодевание) и set_size (мерка). Этапом 55 apply_items,
spend_item и use_inventory перенесены в inventory.py; normalize остаётся сборкой сейва.
Граница та же, что у кошелька этапа 39: справочник отвечает,
состояние карточки меняет свой дом.

Дословность тел доказана ВНЕ этого набора тремя способами (MEASUREMENTS, раздел 5):
дамп AST и дословный текст 23/23 имён против снимка дерева ДО переноса; сверка
всего оставшегося в state.py (объявлений 468 против 468, расхождений тел 0);
дифференциальный транскрипт на 48 строк — ОДИН sha256 на прошлом дереве и на новом.
Здесь проверяется состав, границы и поведение через фасад dnd.state.

Ни одного сетевого запроса и ни одного окна Tk.
"""

import ast
import builtins
import json
import os
import random
import subprocess
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

TMP = tempfile.mkdtemp(prefix="dnd_stage46_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import gear, state as S  # noqa: E402
from _sources import SRC  # noqa: E402

bad = []


def check(name, cond, extra=""):
    mark = "  OK  " if cond else "  FAIL "
    print(mark + name + ("   " + str(extra) if extra else ""))
    if not cond:
        bad.append(name)


def top_names(path):
    tree = SRC.tree(path)
    names = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.append(node.name)
        elif isinstance(node, ast.Assign):
            names.extend(t.id for t in node.targets if isinstance(t, ast.Name))
    return names


def import_modules(path):
    """Только МОДУЛИ импорта (from X import n даёт X, а не n)."""
    out = set()
    for node in ast.walk(SRC.tree(path)):
        if isinstance(node, ast.Import):
            for a in node.names:
                out.add(a.name)
        elif isinstance(node, ast.ImportFrom):
            prefix = "." * node.level
            if node.module:
                out.add(prefix + node.module)
            else:
                for a in node.names:
                    out.add(prefix + a.name)
    return out


def imports_of(path):
    """Модули и отдельные имена импорта; `from . import X` раскрывается в `.X`."""
    out = set()
    for node in ast.walk(SRC.tree(path)):
        if isinstance(node, ast.Import):
            for a in node.names:
                out.add(a.name)
        elif isinstance(node, ast.ImportFrom):
            prefix = "." * node.level
            if node.module:
                out.add(prefix + node.module)
            for a in node.names:
                out.add(prefix + a.name)
    return out


def inside_only(path):
    std = set(sys.stdlib_module_names)
    return {m for m in import_modules(path) if (m.lstrip(".").split(".")[0] or m) not in std}


def readers_of(name):
    """Кто читает имя по ast.Name в Load: {функция} или {<модуль путь>}."""
    out = set()
    for f in SRC.files():
        owner = "<модуль %s>" % f
        for node in ast.walk(SRC.tree(f)):
            if isinstance(node, ast.FunctionDef):
                for sub in ast.walk(node):
                    if isinstance(sub, ast.Name) and sub.id == name and isinstance(sub.ctx, ast.Load):
                        out.add(node.name)
            elif isinstance(node, ast.Name) and node.id == name and isinstance(node.ctx, ast.Load):
                out.add(owner)
    return out


def subscript_keys(path):
    """Ключи записей, в которые модуль пишет по индексу."""
    out = set()
    for node in ast.walk(SRC.tree(path)):
        if isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Store):
            key = node.slice
            if isinstance(key, ast.Constant):
                out.add(key.value)
    return out


BAG_NAMES = ["clean_inventory", "inventory_names", "clean_equipped", "worn_slots",
             "worn_name", "worn_info", "worn_items", "worn_line",
             "EQUIP_MISSING", "EQUIP_NOT_WEARABLE", "EQUIP_ALREADY", "EQUIP_TWO_HANDED",
             "EQUIP_NOT_WORN", "EQUIP_WRONG_SIZE",
             "equip_item", "unequip_item", "set_size", "item_visible", "visible_items",
             "visible_line", "inventory_line"]
ROSTER = BAG_NAMES + ["armor_class", "match_inventory"]
# unit_ac уехал этапом 47 в dnd/battle/stats.py — сторож формы переведён на новый дом
# по уроку MEASUREMENTS 5.1.
# player_ranged уехал этапом 50 в dnd/battle/motion.py (дальность игрока) — сторож
# формы переведён на новый дом тем же уроком 5.1.
# player_speed, weapon_ammo и attacks_view уехали этапом 51 в dnd/battle/combat.py —
# слой применения боя читает снаряжение, как движение. Их сторож — home-check ниже.
STAYED = ["normalize"]
INVENTORY_MOVED = ["apply_items", "spend_item", "use_inventory"]

SERVER_MODULE = "dnd/server.py"

print("=== A. состав модуля и фасад")
names = top_names("dnd/gear.py")
check("в gear.py ровно 23 имени — ни больше, ни меньше", len(names) == 23, len(names))
check("состав поимённо и по порядку файла", names == ROSTER, names)
same = [n for n in ROSTER if getattr(S, n, None) is getattr(gear, n, None)]
check("все 23 имени видны в state тем же объектом", len(same) == 23, sorted(set(ROSTER) - set(same)))
for n in ROSTER:
    home = SRC.module_of(n)
    if home != "dnd/gear.py":
        check("дом %s" % n, False, home)
check("дом всех имён — dnd/gear.py",
      all(SRC.module_of(n) == "dnd/gear.py" for n in ROSTER),
      {n: SRC.module_of(n) for n in ROSTER if SRC.module_of(n) != "dnd/gear.py"})
check("функции объявлены ровно один раз во всём пакете",
      all(SRC.defs(n) == 1 for n in ROSTER if callable(getattr(gear, n))))
# state.py перенесённых функций больше не объявляет (фасад присваиванием — не объявление)
state_real = set(top_names("dnd/state.py")) - set(ROSTER)
collisions = sorted(set(ROSTER) & state_real)
check("ни одно имя снаряжения не двойник имени из state.py", not collisions, collisions)
facade_names = set()
for node in ast.walk(SRC.tree("dnd/state.py")):
    if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) \
            and isinstance(node.value, ast.Attribute) and node.value.attr == node.targets[0].id \
            and getattr(node.value.value, "id", "") == "gear":
        facade_names.add(node.targets[0].id)
check("фасад присваиванием ровно для всех 23 имён", facade_names == set(ROSTER),
      sorted(set(ROSTER) - facade_names))
importers = [f for f in SRC.files() if f != "dnd/gear.py" and
             any(a in imports_of(f) for a in ("gear", ".gear"))
             and f not in ("dnd/state.py", "dnd/inventory.py", "dnd/battle/stats.py",
                            "dnd/battle/motion.py", "dnd/battle/combat.py",
                            "dnd/server_logic/direct_attacks.py")]
# Этап 47: боевые числа юнита (stats.py) читают снаряжение, как и state.py, — тот же
# слой поверх gear. Этап 50: дальность игрока (motion.py) читает снаряжение тоже.
# Этап 51: применение боя (combat.py) читает сумку и надетое тоже.
# Дальше вниз снаряжение не уходит, список закрытый.
check("импортёры gear — только state.py и слои боя чтения чисел", not importers, importers)
stay_home = {n: SRC.module_of(n) for n in STAYED}
check("корневая сборка осталась в state.py",
       all(v == "dnd/state.py" for v in stay_home.values()), stay_home)
check("набор, трата и применение предмета уехали в inventory.py",
      all(SRC.module_of(n) == "dnd/inventory.py" for n in INVENTORY_MOVED),
      {n: SRC.module_of(n) for n in INVENTORY_MOVED})
check("числа юнита читают снаряжение с нового места",
      SRC.module_of("unit_ac") == "dnd/battle/stats.py", SRC.module_of("unit_ac"))

print("=== B. слой: вниз только каталог, слово, эффекты и карточка")
deps = inside_only("dnd/gear.py")
expected = {".class_features", "class_features",
            ".content.items", "content.items", ".text", "text", ".effects", "effects",
            ".vitals", "vitals"}
check("gear.py зависит ровно от пяти нижних слоёв", deps == expected, sorted(deps))
upper = [d for d in deps if any(x in d for x in ("state", "server", "prompt", "parse", "rules"))]
check("наверх (state, сервер, промпт, разбор, правила) не смотрит никто", not upper, upper)
check("каталог не знает про gear", "gear" not in imports_of("dnd/content/items.py"))
client_src = open(os.path.join(ROOT, "ui", "client.py"), encoding="utf-8").read()
check("клиент не импортирует dnd", "import dnd" not in client_src)
copies = [n for n in ROSTER if ("def %s(" % n) in client_src]
check("клиент не содержит копий функций снаряжения", not copies, copies)

print("=== C. единственный путь: кто пишет и кто читает")
writers_inv = SRC.writers_of("inventory")
check("сумку в карточке пишут переодевание, мерка, трата и сборка — а форму приводит один clean_inventory",
      writers_inv == {"equip_item", "normalize", "set_size", "spend_item", "state_for",
                      "unequip_item", "use_inventory"} and
      SRC.callers_of("clean_inventory") == {"apply_items", "equip_cmd", "equip_item",
                                            "inventory_line", "inventory_names", "inventory_report",
                                            "inventory_view", "normalize", "sell_item", "set_size",
                                            "shop_view", "spend_item", "unequip_item", "use_inventory",
                                            "visible_items", "weapon_ammo"},
      sorted(writers_inv))
writers_eq = SRC.writers_of("equipped")
check("надетое пишут только equip_item, unequip_item, set_size и normalize",
      writers_eq == {"equip_item", "normalize", "set_size", "unequip_item"}, sorted(writers_eq))
check("форму записи сумки приводит один clean_inventory; apply_items и normalize его используют",
      {"apply_items", "normalize"} <= SRC.callers_of("clean_inventory"),
      sorted(SRC.callers_of("clean_inventory")))
mm = SRC.callers_of("match_inventory")
check("match_inventory зовут команды и применение — одна точка опознания",
      mm == {"attack_cmd", "equip_item", "pass_item", "sell_item", "use_inventory"},
      sorted(mm))

print("=== D. граница: что пишет модуль и чего не зовёт")
keys = subscript_keys("dnd/gear.py")
check("gear.py пишет только в поля карточки и полей самих записей",
      keys == {"damaged", "equipped", "inventory", "size", "uses"}, sorted(keys))
forbidden = {"grant_gold", "spend_gold", "apply_items", "apply_hp", "set_hp", "add_condition",
             "tick_conditions", "clean_knowledge", "merge_knowledge", "take_stock", "add_stock",
             "normalize", "save_state", "load_state", "sync_derived", "use_inventory", "spend_item"}
called = set()
for node in ast.walk(SRC.tree("dnd/gear.py")):
    if isinstance(node, ast.Call):
        if isinstance(node.func, ast.Name):
            called.add(node.func.id)
        elif isinstance(node.func, ast.Attribute):
            called.add(node.func.attr)
check("gear.py не зовёт ни кошелёк, ни набор, ни трату, ни сборку сейва",
      not (called & forbidden), sorted(called & forbidden))
outside = sorted((readers_of("armor_class") | readers_of("worn_info")) - set(ROSTER) - {"<модуль dnd/gear.py>"})
# Этап 50: дальность игрока (player_ranged) читает worn_info из motion.py — новый
# читатель снаряжения на том же слое боя, список разрешённых пополнен его адресом.
# Этап 51: применение боя (apply_unit_hp, attacks_view, weapon_ammo, player_speed)
# читает снаряжение из combat.py — тот же верхний слой пакета боя.
check("вне gear.py снаряжение читают только state.py, сервер и их функции",
      all(x in ("<модуль dnd/server.py>", "<модуль dnd/state.py>",
                "<модуль dnd/server_logic/gear.py>",
                "<модуль dnd/battle/stats.py>",
                "<модуль dnd/battle/motion.py>",
                "<модуль dnd/battle/combat.py>") or
          x in {"attack_weapon", "attacks_view", "player_ranged", "player_speed",
                "unit_damage_formula", "weapon_ammo", "gear_report", "state_for", "unit_ac"}
          for x in outside), outside)

print("=== E. реестр и плоский запуск")
import pathlib
reg = {str(p.relative_to(ROOT)).replace("\\", "/") for p in pathlib.Path(ROOT, "dnd").rglob("*.py")}
check("реестр _sources видит весь пакет, включая gear.py", set(SRC.files()) == reg,
      sorted(reg ^ set(SRC.files()))[:6])
server_src = open(os.path.join(ROOT, "dnd", "server.py"), encoding="utf-8").read()
parts = server_src.split("state import")
check("у сервера две ветки импорта state", len(parts) >= 3, len(parts))
flat = subprocess.run([sys.executable, "-X", "utf8", "-c",
                       "import gear, state; p = state.new_player(); "
                       "p['inventory'], _ = state.apply_items([], [{'add': True, 'item': 'щит'}]); "
                       "r = state.equip_item(p, 'щит'); print(r['ok'], state.worn_name(p, 'щит'))"],
                      capture_output=True, cwd=os.path.join(ROOT, "dnd"),
                      env=dict(os.environ, PYTHONIOENCODING="utf-8"))
check("плоский запуск из каталога dnd: снаряжение работает", flat.stdout.decode("utf-8", errors="replace").strip() == "True щит",
      (flat.stdout.decode("utf-8", errors="replace").strip(), flat.stderr.decode("utf-8", errors="replace")[-200:]))

print("=== F. механика через фасад dnd.state")


def hero():
    p = S.new_player()
    p["inventory"], _ = S.apply_items([], [
        {"add": True, "item": "длинный меч"}, {"add": True, "item": "кольчужная рубаха"},
        {"add": True, "item": "щит"}, {"add": True, "item": "факел"},
        {"add": True, "item": "двуручный меч"},
    ])
    return p


p = hero()
check("equip длинного меча — слот оружие", S.equip_item(p, "длинный меч")["slot"] == "оружие")
check("equip повторно — отказ equip_already", S.equip_item(p, "длинный меч").get("reason") == S.EQUIP_ALREADY)
check("equip кольчужной рубахи — слот доспех",
      S.equip_item(p, "кольчужная рубаха")["slot"] == "доспех")
check("щит к одноручному — можно", S.equip_item(p, "щит")["ok"] is True)
check("worn_line перечисляет всё надетое",
      S.worn_line(p) == "длинный меч, кольчужная рубаха, щит", S.worn_line(p))
# Полный набор характеристик: ЛОВ 16 (+3) в кольчуге ограничен +2, щит даёт +2.
full_stats = {code: 10 for code in ("СИЛ", "ЛОВ", "ТЕЛ", "ИНТ", "МДР", "ХАР")}
full_stats["ЛОВ"] = 16
ac = S.armor_class(dict(p, stats=full_stats))
check("класс брони: кольчуга (ЛОВ 16 ограничен +2) + щит = 17", ac == 17, ac)
q = hero()
S.equip_item(q, "двуручный меч")
r = S.equip_item(q, "щит")
check("щит к двуручному — отказ equip_two_hands",
      r.get("reason") == S.EQUIP_TWO_HANDED and r.get("blocker") == "двуручный меч", r)
q2 = hero()
S.equip_item(q2, "щит")
S.equip_item(q2, "двуручный меч")
check("двуручный поверх щита снимает щит молча", "щит" not in q2["equipped"], q2["equipped"])
check("unequip щита возвращает предмет в сумку",
      S.unequip_item(p, "щит")["ok"] is True and "щит" not in p["equipped"])
check("unequip не надетого — отказ", S.unequip_item(hero(), "щит").get("reason") == S.EQUIP_NOT_WORN)
check("equip несуществующего — отказ", S.equip_item(hero(), "большой молот").get("reason") == S.EQUIP_MISSING)
check("equip не-снаряжения (зелье в списке нет) — не надевается",
      S.equip_item(hero(), "факел").get("reason") in (S.EQUIP_NOT_WEARABLE, S.EQUIP_MISSING))
check("без доспеха и характеристик — 10", S.armor_class(hero()) == 10, S.armor_class(hero()))
check("match_inventory: точное имя", S.match_inventory(p, "длинный меч") == 0)
check("match_inventory: чужое слово — None", S.match_inventory(p, "длинным мечом") is None)
check("match_inventory: двусмысленное «меч» — None", S.match_inventory(p, "меч") is None)
check("match_inventory: нет такого — None", S.match_inventory(p, "нет такого") is None)
check("inventory_line перечисляет сумку",
      S.inventory_line(p) == "длинный меч, кольчужная рубаха, щит, факел, двуручный меч",
      S.inventory_line(p))
# normalize принимает СОСТОЯНИЕ с "players", а не карточку — проверка сборки сейва.
broken = hero()
S.equip_item(broken, "длинный меч")
S.equip_item(broken, "кольчужная рубаха")
broken["inventory"] = broken["inventory"] + ["мусор", {"name": "щит"}]
broken["equipped"]["шляпа"] = "шляпа"
fixed = S.normalize({"players": {"Гром": dict(broken)}})["players"]["Гром"]
check("normalize чистит мусор сумки (строка становится записью)",
      all(isinstance(x, dict) and x.get("name") for x in fixed["inventory"]), fixed["inventory"])
check("normalize снимает посторонний слот", "шляпа" not in fixed["equipped"], fixed["equipped"])
check("normalize сохраняет надетое по сумке",
      fixed["equipped"].get("оружие") == "длинный меч", fixed["equipped"])
again = S.normalize({"players": {"Гром": json.loads(json.dumps(fixed))}})["players"]["Гром"]
check("normalize идемпотентен", (fixed["inventory"], fixed["equipped"]) ==
      (again["inventory"], again["equipped"]),
      (fixed["inventory"], again["inventory"]))
check("set_size понимает слово («гном» → маленький)",
      S.set_size({}, "гном") == {"ok": True, "size": "маленький", "dropped": []},
      S.set_size({}, "гном"))
check("set_size мусорное слово приводит к среднему",
      S.set_size({}, "вжух")["size"] == "средний", S.set_size({}, "вжух"))
check("видимые предметы — те, что не спрятаны на теле", isinstance(S.visible_items(p), list))

print()
if bad:
    print("провалено проверок: %d" % len(bad))
    for x in bad:
        print("  FAIL", x)
    sys.exit(1)
print("этап 46: все проверки прошли (%s)" % TMP)
