"""Этап 51: применение боя к карте — урон, витрина атак и площадь эффектов.

Из dnd/state.py в dnd/battle/combat.py вынесены десять имён: weapon_ammo
(сколько боеприпасов под тип оружия), player_speed (скорость под доспехом,
штраф тяжёлой брони), area_cells и units_in_area (площадь эффекта на карте),
attacks_view (витрина атак для клиента, всегда с кулаком в конце), action_budget
(одно действие + бонусное), константы UNARMED_NAME и UNARMED_DAMAGE_KIND (чем бьёт
пустой рук), LOOT_MAX_FALLEN (потолок записей fallen) и apply_unit_hp
(ЕДИНСТВЕННЫЙ путь урона по врагу на карте: запись fallen — здесь же).

Это ВЕРХНИЙ слой пакета dnd/battle, как motion: знает каталог и снаряжение
(gear, content, text), правила (rules), характеристики героя (vitals) и младшие
модули боя (field, geometry, stats, calcs, motion). Через фасад state бой
продолжает отвечать на те же вопросы, что и раньше.

ГРАНИЦА. Карточная композиция этапом 56 уехала в dnd/character.py; чистка сейва
(clean_battle, normalize) осталась в state.py. apply_map_block
этапом 52 уехал в dnd/battle/scene.py.
Добыча (loot_pool, roll_loot) этапом 53 уехала в dnd/loot.py: она про павшие
тела по сейву, а не про бой с ними.

Дословность тел доказана ВНЕ этого набора: дамп AST и дословный текст 10/10 имён
против снимка дерева ДО переноса и дифференциальный транскрипт — один sha256 на
прошлом дереве и на новом. Здесь проверяются состав, дом, граница слоя, связки
вызовов и поведение через фасад dnd.state.

Ни одного сетевого запроса и ни одного окна Tk.
"""

import ast
import os
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

TMP = tempfile.mkdtemp(prefix="dnd_stage51_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import state as S  # noqa: E402
from dnd.battle import combat  # noqa: E402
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


def real_decls(name):
    """Настоящие объявления имени во всём пакете: def и не-фасадные присваивания."""
    total = 0
    for path, tree in SRC.trees():
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
                total += 1
            elif isinstance(node, ast.Assign) and len(node.targets) == 1 \
                    and isinstance(node.targets[0], ast.Name) \
                    and node.targets[0].id == name:
                value = node.value
                if isinstance(value, ast.Attribute) and value.attr == name:
                    continue
                total += 1
    return total


ROSTER = ["weapon_ammo", "player_speed", "area_cells", "units_in_area",
          "attacks_view", "action_budget",
          "UNARMED_NAME", "UNARMED_DAMAGE_KIND", "LOOT_MAX_FALLEN",
          "apply_unit_hp"]
FUNCS = ["weapon_ammo", "player_speed", "area_cells", "units_in_area",
         "attacks_view", "action_budget", "apply_unit_hp"]
CONSTS = ["UNARMED_NAME", "UNARMED_DAMAGE_KIND", "LOOT_MAX_FALLEN"]

print("\n=== A. состав модуля поимённо и по порядку")
got = top_names("dnd/battle/combat.py")
check("состав combat.py ровно десять имён боя", got == ROSTER, got)
check("фасад state видит те же объекты",
      all(getattr(S, n) is getattr(combat, n) for n in ROSTER))
check("функции определены ровно один раз во всём пакете",
      all(SRC.defs(n) == 1 for n in FUNCS))
check("объявлены дословным телом, без фасадных копий",
      all(real_decls(n) == 1 for n in ROSTER))
check("дом каждого имени — dnd/battle/combat.py",
      all(SRC.module_of(n) == "dnd/battle/combat.py" for n in ROSTER))
importers = [p for p in SRC.files()
             if any(a in imports_of(p) for a in ("combat", ".combat", "battle.combat"))]
check("combat импортируют фасад, верхний слой scene и добыча",
      importers == ["dnd/battle/scene.py", "dnd/loot.py", "dnd/state.py"], importers)

print("\n=== B. слой")
deps = inside_only("dnd/battle/combat.py")
check("зависимости ровно: классы, правила, каталог, снаряжение, текст, карточка и низ пакета",
      deps == {"..classes", "..rules", "..content.items", "..gear", "..text", "..vitals",
                ".field", ".geometry", ".stats", ".calcs", ".motion",
                "classes", "rules", "content.items", "gear", "text", "vitals"},
      sorted(deps))
check("наверх (state, server) и вбок по своим (intent, rounds) — никто",
      not [m for m in deps
           if "state" in m or "server" in m or "intent" in m or "rounds" in m],
      sorted(deps))
check("размер поля по умолчанию приехал из правил, а не скопирован",
      SRC.module_of("BATTLE_FIXED_SIZE") == "dnd/rules.py"
      and real_decls("BATTLE_FIXED_SIZE") == 1)
check("бонус попадания и число кулака приехали от своих домов",
      SRC.module_of("attack_hit_bonus") == "dnd/battle/calcs.py"
      and SRC.module_of("attack_reach") == "dnd/battle/motion.py"
      and SRC.module_of("PLAYER_WEAPON_DAMAGE") == "dnd/battle/stats.py"
      and SRC.module_of("BATTLE_DEFAULT_SPEED") == "dnd/battle/field.py"
      and SRC.module_of("has_line_of_sight") == "dnd/battle/geometry.py")
src = SRC.source("dnd/battle/combat.py")
check("импорт правил и размера — пакетной и плоской ветками с try/except",
      "from .. import rules" in src and "import rules" in src
      and "from ..rules import BATTLE_FIXED_SIZE" in src
      and "from rules import BATTLE_FIXED_SIZE" in src)
check("карточка (характеристики) — пакетной и плоской ветками с try/except",
      "from ..vitals import clean_stats" in src
      and "from vitals import clean_stats" in src)
check("каталог, снаряжение и текст — пакетной и плоской ветками с try/except",
      "from ..content.items import (" in src
      and "AMMO_USES_MAX" in src and "SLOT_ARMOR" in src
      and "SLOT_WEAPON" in src and "HEAVY_ARMOR_SPEED_PENALTY" in src
      and "from ..gear import clean_inventory, worn_info" in src
      and "from gear import clean_inventory, worn_info" in src
      and "from ..text import item_key" in src and "from text import item_key" in src)
check("импорт низа пакета — прямыми соседями без try/except",
      "from .field import BATTLE_DEFAULT_SPEED" in src
      and "from .geometry import has_line_of_sight" in src
      and "from .stats import (" in src
      and "PLAYER_WEAPON_DAMAGE" in src and "unit_nature" in src
      and "from .calcs import attack_hit_bonus" in src
      and "from .motion import attack_reach" in src)

print("\n=== C. связки вызовов")
check("weapon_ammo считает по снаряжению и ключу предмета",
      {"worn_info", "clean_inventory", "item_key"} <= SRC.calls_in("weapon_ammo"),
      sorted(SRC.calls_in("weapon_ammo")))
check("player_speed читает доспех и чистит характеристики",
      {"worn_info", "clean_stats"} <= SRC.calls_in("player_speed"),
      sorted(SRC.calls_in("player_speed")))
check("area_cells проверяет круг через геометрию, юниты в нём — через себя",
      "has_line_of_sight" in SRC.calls_in("area_cells")
      and not {"area_cells", "units_in_area"} & SRC.calls_in("area_cells"),
      sorted(SRC.calls_in("area_cells")))
check("units_in_area не зовёт ничего боевого: только словарь",
      not (SRC.calls_in("units_in_area")
           & {"area_cells", "has_line_of_sight", "worn_info"}),
      sorted(SRC.calls_in("units_in_area")))
check("attacks_view собирает витрину из чисел боя и снаряжения",
      {"worn_info", "unit_damage_formula", "attack_hit_bonus", "attack_reach",
       "weapon_ammo"} <= SRC.calls_in("attacks_view"),
      sorted(SRC.calls_in("attacks_view")))
check("action_budget берёт ритм у профиля класса",
      "class_profile" in SRC.calls_in("action_budget"),
      sorted(SRC.calls_in("action_budget")))
check("apply_unit_hp пишет урон через чистку боевых полей и читает тело юнита",
      {"clean_unit_combat", "unit_loot_source", "unit_nature"} <= SRC.calls_in("apply_unit_hp")
      and not {"loot_pool", "roll_loot"} & SRC.calls_in("apply_unit_hp"),
      sorted(SRC.calls_in("apply_unit_hp")))

print("\n=== D. граница после последующих переносов")
# Применение боя к карте уехало этапом 51; карточка и сейв — на месте. Сторож
# формы каждого переноса переводится на новый дом по уроку MEASUREMENTS 5.1.
for name in ("normalize", "clean_battle"):
    check("«%s» остался в dnd/state.py" % name,
          SRC.module_of(name) == "dnd/state.py", SRC.module_of(name))
for name in ("cast_spell", "sync_derived", "spell_save_dc"):
    check("«%s» живёт в dnd/character.py (перенос этапа 56)" % name,
          SRC.module_of(name) == "dnd/character.py", SRC.module_of(name))
for name in ("apply_items", "spend_item", "use_inventory"):
    check("«%s» живёт в dnd/inventory.py (перенос этапа 55)" % name,
          SRC.module_of(name) == "dnd/inventory.py", SRC.module_of(name))
for name in ("loot_pool", "roll_loot"):
    check("«%s» живёт в dnd/loot.py (перенос этапа 53)" % name,
          SRC.module_of(name) == "dnd/loot.py", SRC.module_of(name))
facade = set()
for node in ast.walk(SRC.tree("dnd/state.py")):
    if isinstance(node, ast.Assign) and len(node.targets) == 1 \
            and isinstance(node.targets[0], ast.Name) \
            and isinstance(node.value, ast.Attribute) \
            and node.value.attr == node.targets[0].id \
            and getattr(node.value.value, "id", "") == "combat":
        facade.add(node.targets[0].id)
check("фасад присваиванием ровно для всех 10 имён", facade == set(ROSTER),
      sorted(set(ROSTER) - facade))
state_defs = {node.name for node in SRC.tree("dnd/state.py").body
              if isinstance(node, ast.FunctionDef)}
check("ни одна функция боя не объявлена заново в state.py",
      not set(FUNCS) & state_defs, sorted(set(FUNCS) & state_defs))


def battle(units=None, **kw):
    b = dict(width=5, height=5, units=units or {}, walls=[], terrain={})
    b.update(kw)
    return b


def hero(**kw):
    h = S.new_player()
    h.update(kw)
    return h


print("\n=== E. поведение через фасад (эталон этапа 9-29 с новым домом)")
check("без оружия боеприпасов нет",
      S.weapon_ammo(hero()) == {"needs": "", "have": 0})
bow = hero(inventory=[{"name": "короткий лук", "equipment": "оружие"}],
           equipped={"оружие": "короткий лук"})
arrows = hero(inventory=[{"name": "короткий лук", "equipment": "оружие"},
                         {"name": "стрелы", "uses": 7}],
              equipped={"оружие": "короткий лук"})
check("лук без стрел говорит, чего не хватает",
      S.weapon_ammo(bow) == {"needs": "стрелы", "have": 0}, S.weapon_ammo(bow))
check("лук со стрелами считает их по ключу предмета",
      S.weapon_ammo(arrows) == {"needs": "стрелы", "have": 7}, S.weapon_ammo(arrows))
check("пустой герой идёт со стандартной скоростью",
      S.player_speed(hero()) == S.BATTLE_DEFAULT_SPEED)
heavy = hero(stats={"СИЛ": 8, "ЛОВ": 10, "ТЕЛ": 10, "ИНТ": 10, "МДР": 10, "ХАР": 10},
             inventory=[{"name": "кольчуга", "equipment": "доспех"}],
             equipped={"доспех": "кольчуга"})
strong = hero(stats={"СИЛ": 15, "ЛОВ": 10, "ТЕЛ": 10, "ИНТ": 10, "МДР": 10, "ХАР": 10},
              inventory=[{"name": "кольчуга", "equipment": "доспех"}],
              equipped={"доспех": "кольчуга"})
# BATTLE_DEFAULT_SPEED = 6, штраф тяжёлой брони = 2, потолок минимальной скорости 1.
check("тяжёлая броня при слабой силе отнимает ячейки",
      S.player_speed(heavy) == S.BATTLE_DEFAULT_SPEED - 2)
check("тяжёлая броня при сильной силе ничего не стоит",
      S.player_speed(strong) == S.BATTLE_DEFAULT_SPEED)
check("витрина пустого героя — всегда кулак, готовый бить",
      S.attacks_view(hero()) == [{
          "name": "кулак", "kind": "кулак", "damage": "1d4",
          "damage_kind": "дробящий", "hit": 0, "reach": 1, "ranged": False,
          "target": "существо", "command": "/punch", "nameless": True,
          "ready": True, "note": "", "grip": "",
          "description": "Пустые руки: всегда при тебе, бьют на одну клетку."}])
view = S.attacks_view(bow)
check("с луком витрина показывает оружие и кулак рядом",
      [v["name"] for v in view] == ["короткий лук", "кулак"] and view[0]["ranged"]
      and not view[0]["ready"], [(v["name"], v["ranged"], v["ready"]) for v in view])
check("не игрок получает пустую витрину, а не исключение",
      S.attacks_view(None) == [] and S.attacks_view("Аня") == [])
check("ритм действий — одно и бонусное, и не у не-игрока",
      S.action_budget(hero()) == {"actions": 1, "bonus": 1}
      and S.action_budget(None) == {"actions": 1, "bonus": 1})


def goblin(**kw):
    g = {"name": "Гоблин", "hp": 7, "max_hp": 7, "ac": 15, "attack_bonus": 4,
         "damage": "1d6+2", "source": "bestiary", "nature": "разумный",
         "ranged": False}
    g.update(kw)
    return g


foe = goblin()
field = battle(units={"Гоблин": foe})
r = S.apply_unit_hp(field, "Гоблин", -3)
check("урон по врагу на карте — единственный путь, с репаратурой",
      r == {"ok": True, "name": "Гоблин", "delta": -3, "was": 7, "hp": 4,
            "max_hp": 7, "dead": False} and field["units"]["Гоблин"]["hp"] == 4)
check("лечение выше потолка срезается, а не переливается",
      S.apply_unit_hp(field, "Гоблин", 500)["hp"] == field["units"]["Гоблин"]["max_hp"])
k = S.apply_unit_hp(field, "Гоблин", -999)
check("смерть на нуле: фигурка снята, fallen записан",
      k["ok"] and k["dead"] and "Гоблин" not in field["units"]
      and field["fallen"] == [{"name": "Гоблин", "source": "bestiary",
                                "max_hp": 7,
                                "ranged": False, "nature": "разумный"}],
      (k, field.get("fallen")))
check("нет юнита — отказ без аварии",
      S.apply_unit_hp(field, "Нет", -1) == {"ok": False, "reason": "no_unit"})
player_unit = hero(is_player=True, hp=10, max_hp=10)
pfield = battle(units={"Герой": player_unit})
check("на карточку игрока боевой урон не ходит",
      S.apply_unit_hp(pfield, "Герой", -1) == {"ok": False, "reason": "is_player"})
bad_hp = goblin(hp=True)
hpfield = battle(units={"Гоблин": bad_hp})
check("сломанное здоровье — отказ (число, а не булево)",
      S.apply_unit_hp(hpfield, "Гоблин", -1) == {"ok": False, "reason": "no_hp"})
arc = battle(units={"Гоблин": goblin(ranged=True)})
K = S.apply_unit_hp(arc, "Гоблин", -99)
check("дальний враг падает с меткой ranged в fallen",
      K["dead"] and arc["fallen"][0]["ranged"] is True, arc.get("fallen"))

cells = S.area_cells(battle(walls=[[2, 1]]), [2, 2], 1)
check("круг радиусом 1 — крест без стены и с центром",
      sorted(cells) == [[1, 2], [2, 2], [2, 3], [3, 2]], sorted(cells))
big = battle(width=30, height=30)
check("круг в глубине большого поля — полный крест из пяти клеток",
      sorted(S.area_cells(big, [3, 3], 1)) == [[2, 3], [3, 2], [3, 3], [3, 4], [4, 3]],
      sorted(S.area_cells(big, [3, 3], 1)))
check("поле по умолчанию тянется из правил, когда нет размера",
      sorted(S.area_cells({}, [0, 0], 0)) == [[0, 0]],
      S.area_cells({}, [0, 0], 0))
room = battle(units={"Воин": {"name": "Воин", "pos": [1, 1], "is_player": True}})
check("юниты в клетках площади называются по карте",
      S.units_in_area(room, [[1, 0], [1, 1], [1, 2]]) == ["Воин"])
check("skip убирает из площади как раз тех, кого сказали",
      S.units_in_area(room, [[1, 0], [1, 1], [1, 2]], skip=("Воин",)) == [])

print(f"\nэтап 51: провалено: {len(bad)}" + ("" if bad else " — все проверки прошли"))
sys.exit(1 if bad else 0)
