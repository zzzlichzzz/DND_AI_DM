"""Этап 50: движение и пути — досягаемость, дальность удара и маршруты.

Из dnd/state.py в dnd/battle/motion.py вынесены двенадцать имён: константа
RANGED_WEAPON_WORDS (слова дальнего оружия в сумке — вторая линия, когда оружие
не надето), player_ranged (бьёт ли игрок издалека: надетое оружие, потом слова),
attack_reach (досягаемость в клетках: ближний бой 1, дальний RANGED_REACH),
can_reach_cell (достаю ли до ЭТОЙ клетки — обобщение can_attack на геометрию,
этап 21), can_attack (тонкая обёртка над can_reach_cell + attack_reach),
reachable_cells (Дейкстра по расширенному состоянию «клетка, чётность диагоналей»
с правилом 1-2-1-2 и удвоенной ценой труднопроходимой местности), validate_move,
move_cost, apply_move, _terrain_set, _occupied_set и bfs_path (BFS-маршрут, где
занятые клетки проходимы транзитом).

Это слой пакета dnd/battle, как stats, calcs, intent и rounds: умеет геометрию
(.geometry), поле (.field) и числа юнитов (.stats), но не состояние (state) и не
сервер. Через фасад state бой продолжает отвечать на те же вопросы, что и раньше.

ГРАНИЦА. Применение урона к юниту, витрина атак, боеприпасы и скорость этапом 51
перенесены в dnd/battle/combat.py. В bfs_path переехал и мёртвый хвост (после return None)
— дословно, та же мёртвая ветка чистки условий, что не исполняется ни здесь, ни там.

Дословность тел доказана ВНЕ этого набора: дамп AST и дословный текст 12/12 имён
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

TMP = tempfile.mkdtemp(prefix="dnd_stage50_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import state as S  # noqa: E402
from dnd.battle import motion  # noqa: E402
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


ROSTER = ["RANGED_WEAPON_WORDS", "player_ranged", "attack_reach", "can_reach_cell",
          "can_attack", "reachable_cells", "validate_move", "move_cost",
          "apply_move", "_terrain_set", "_occupied_set", "bfs_path"]
FUNCS = ROSTER[1:]
CONSTS = [ROSTER[0]]

print("\n=== A. состав модуля поимённо и по порядку")
got = top_names("dnd/battle/motion.py")
check("состав motion.py ровно двенадцать имён движения", got == ROSTER, got)
check("фасад state видит те же объекты",
      all(getattr(S, n) is getattr(motion, n) for n in ROSTER))
check("функции определены ровно один раз во всём пакете",
      all(SRC.defs(n) == 1 for n in FUNCS))
check("объявлены дословным телом, без фасадных копий",
      all(real_decls(n) == 1 for n in ROSTER))
check("дом каждого имени — dnd/battle/motion.py",
      all(SRC.module_of(n) == "dnd/battle/motion.py" for n in ROSTER))
importers = [p for p in SRC.files()
             if any(a in imports_of(p) for a in ("motion", ".motion", "battle.motion"))]
# Этап 51: верхний слой боя (combat.py) спрашивает дальность атаки у motion — свой
# же пакет. Снаружи пакета дверь по-прежнему одна — фасад state.
check("motion импортирует только state.py (фасад) и верхний слой боя (combat)",
      importers == ["dnd/battle/combat.py", "dnd/battle/enemy_ai.py", "dnd/state.py"], importers)

print("\n=== B. слой")
deps = inside_only("dnd/battle/motion.py")
check("зависимости ровно: правила, эффекты, снаряжение, каталог, текст и низ пакета",
      deps == {"..rules", "..effects", "..content.items", "..gear", "..text",
               ".field", ".geometry", ".stats",
               "rules", "effects", "content.items", "gear", "text"}, sorted(deps))
check("наверх (state, server) и вбок по своим (calcs, intent, rounds, vitals) — никто",
      not [m for m in deps
           if "state" in m or "server" in m or "calcs" in m
           or "intent" in m or "rounds" in m or "vitals" in m],
      sorted(deps))
check("библиотека куч переехала: heapq в motion, из state.py убран",
      "import heapq" in SRC.source("dnd/battle/motion.py")
      and "heapq" not in SRC.source("dnd/state.py"))
src = SRC.source("dnd/battle/motion.py")
check("импорт правил — пакетной и плоской ветками с try/except",
      "from .. import rules" in src and "import rules" in src)
check("снаряжение и каталог — пакетной и плоской ветками с try/except",
      "from ..gear import inventory_names, worn_info" in src
      and "from gear import inventory_names, worn_info" in src
      and "from ..content.items import SLOT_WEAPON" in src
      and "from content.items import SLOT_WEAPON" in src
      and "from ..text import _yo" in src and "from text import _yo" in src)
check("импорт низа пакета — прямыми соседями без try/except",
      "from .field import BATTLE_DEFAULT_SPEED, MOVE_CELL_TAKEN" in src
      and "from .geometry import cell_distance, has_line_of_sight, is_wall" in src
      and "from .stats import is_enemy_unit" in src)
check("числа поля и геометрии приехали от своих домов",
      SRC.module_of("BATTLE_DEFAULT_SPEED") == "dnd/battle/field.py"
      and SRC.module_of("MOVE_CELL_TAKEN") == "dnd/battle/field.py"
      and SRC.module_of("cell_distance") == "dnd/battle/geometry.py"
      and SRC.module_of("has_line_of_sight") == "dnd/battle/geometry.py"
      and SRC.module_of("is_wall") == "dnd/battle/geometry.py"
      and SRC.module_of("is_enemy_unit") == "dnd/battle/stats.py")

print("\n=== C. связки вызовов")
check("player_ranged читает снаряжение как единую точку и слой слова",
      {"worn_info", "inventory_names", "_yo"} <= SRC.calls_in("player_ranged"),
      sorted(SRC.calls_in("player_ranged")))
check("attack_reach спрашивает чужое: числа юнита и дальность игрока",
      {"is_enemy_unit", "player_ranged"} <= SRC.calls_in("attack_reach")
      and not {"can_reach_cell", "cell_distance"} & SRC.calls_in("attack_reach"),
      sorted(SRC.calls_in("attack_reach")))
check("can_reach_cell считает геометрию: расстояние и прямую видимость",
      {"cell_distance", "has_line_of_sight"} <= SRC.calls_in("can_reach_cell"),
      sorted(SRC.calls_in("can_reach_cell")))
check("can_attack — только досягаемость, попадание не считает",
      {"can_reach_cell", "attack_reach"} <= SRC.calls_in("can_attack")
      and not {"resolve_attack", "attack_hit_bonus"} & SRC.calls_in("can_attack"),
      sorted(SRC.calls_in("can_attack")))
check("reachable_cells крутит кучу и цены трёх правил",
      {"heappop", "heappush", "_terrain_set", "_occupied_set"}
      <= SRC.calls_in("reachable_cells"),
      sorted(SRC.calls_in("reachable_cells")))
check("validate_move спрашивает стену, занятость и ту же дальность",
      {"is_wall", "reachable_cells"} <= SRC.calls_in("validate_move"),
      sorted(SRC.calls_in("validate_move")))
check("bfs_path обвязывает два множества",
      {"_occupied_set", "_terrain_set"} <= SRC.calls_in("bfs_path"),
      sorted(SRC.calls_in("bfs_path")))
check("мёртвый хвост bfs_path переехал дословно",
      "bonus_shield = any" in SRC.source("dnd/battle/motion.py"))

print("\n=== D. граница после последующего переноса combat")
# weapon_ammo, player_speed, attacks_view и apply_unit_hp уехали этапом 51 в
# dnd/battle/combat.py (слой применения боя) — сторож формы переведён на новый дом
# по уроку MEASUREMENTS 5.1.
for name in ("weapon_ammo", "player_speed", "attacks_view", "apply_unit_hp"):
    check("«%s» живёт в dnd/battle/combat.py (перенос этапа 51)" % name,
          SRC.module_of(name) == "dnd/battle/combat.py", SRC.module_of(name))
check("«sync_derived» живёт в dnd/character.py (перенос этапа 56)",
      SRC.module_of("sync_derived") == "dnd/character.py", SRC.module_of("sync_derived"))
facade = set()
for node in ast.walk(SRC.tree("dnd/state.py")):
    if isinstance(node, ast.Assign) and len(node.targets) == 1 \
            and isinstance(node.targets[0], ast.Name) \
            and isinstance(node.value, ast.Attribute) \
            and node.value.attr == node.targets[0].id \
            and getattr(node.value.value, "id", "") == "motion":
        facade.add(node.targets[0].id)
check("фасад присваиванием ровно для всех 12 имён", facade == set(ROSTER),
      sorted(set(ROSTER) - facade))
state_defs = {node.name for node in SRC.tree("dnd/state.py").body
              if isinstance(node, ast.FunctionDef)}
check("ни одна функция движения не объявлена заново в state.py",
      not set(FUNCS) & state_defs, sorted(set(FUNCS) & state_defs))


def battle(units=None, **kw):
    b = dict(width=5, height=5, units=units or {}, walls=[], terrain={})
    b.update(kw)
    return b


print("\n=== E. поведение через фасад (эталон этапа 50)")
hero = S.new_player()
hero["inventory"] = [{"name": "короткий лук", "equipment": "оружие"}]
hero["equipped"] = {"оружие": "короткий лук"}
melee = S.new_player()
melee["inventory"] = [{"name": "длинный меч", "equipment": "оружие"}]
melee["equipped"] = {"оружие": "длинный меч"}
trophy = S.new_player()
trophy["inventory"] = [{"name": "трофейный лук хоста", "uses": 1}]

check("без оружия дальнего боя нет", not S.player_ranged(S.new_player()))
check("надетый лук бьёт издалека первым делом", S.player_ranged(hero))
check("надетый меч — ближний бой", not S.player_ranged(melee))
check("слова сумки — только где оружия нет надетого", S.player_ranged(trophy))
check("не игрок не спрашивается", not S.player_ranged(None) and not S.player_ranged([]))

gob = S.enemy_stats("гоблин")
check("дальний враг достаёт RANGED_REACH", S.attack_reach(dict(gob, ranged=True)) == 8)
check("ближний враг достаёт мечом", S.attack_reach(gob) == 1)
check("игрок с луком 8, с мечом 1, с пустыми руками 1",
      S.attack_reach(hero) == 8 and S.attack_reach(melee) == 1
      and S.attack_reach(S.new_player()) == 1)

arena = dict(width=6, height=6,
             units={"Игрок": {"pos": [0, 0]}, "Гоблин": {"pos": [1, 0], **gob}},
             walls=[[2, 0], [2, 1]], terrain={})
check("рядом — бьёшь", S.can_reach_cell(arena, [0, 0], [1, 0], 2) == (True, ""))
check("сам себя — нельзя, площади разрешено",
      S.can_reach_cell(arena, [0, 0], [0, 0], 2) == (False, "сам себя")
      and S.can_reach_cell(arena, [0, 0], [0, 0], 2, allow_self=True) == (True, ""))
check("за стеной — «стена»",
      S.can_reach_cell(arena, [0, 0], [3, 0], 6) == (False, "стена"))
check("дальше досягаемости — «далеко»",
      S.can_reach_cell(arena, [0, 0], [3, 0], 2) == (False, "далеко"))
check("позиций нет — «нет позиции»",
      S.can_reach_cell(arena, "х", [1, 1], 2) == (False, "нет позиции"))
check("can_attack ближнего гоблина — да, далёкого — нет",
      S.can_attack(arena, [0, 0], [1, 0], gob) == (True, "")
      and S.can_attack(arena, [0, 0], [3, 0], gob) == (False, "далеко"))

field4 = battle(units={"Воин": {"pos": [0, 0], "speed": 4}})
r4 = S.reachable_cells(field4, "Воин")
check("за четыре шага двадцать клеток, без стартовой",
      len(r4) == 19 and (0, 0) not in r4, len(r4))
check("1-2-1-2: первая диагональ 1, вторая 2, третья 1",
      r4.get((1, 1)) == 1 and r4.get((2, 2)) == 3 and r4.get((3, 3)) == 4,
      r4)
check("цена ортогонали — по клетке",
      r4.get((1, 0)) == 1 and r4.get((4, 0)) == 4, r4.get((4, 0)))
check("в результате нет клеток за краем", 19 == sum(
      1 for c in r4 if 0 <= c[0] < 5 and 0 <= c[1] < 5))
r1 = S.reachable_cells(field4, "Воин", budget=1)
check("остаток движения режет бюджет", len(r1) == 3 and r1.get((1, 1)) == 1
      and (4, 4) not in r1, sorted(r1.items()))
rd = S.reachable_cells(field4, "Воин", dash=True)
check("рысь удваивает бюджет — вся карта 5х5",
      len(rd) == 24 and (4, 4) in rd, len(rd))
ro = S.reachable_cells(battle(
    units={"Воин": {"pos": [0, 0], "speed": 4}, "Враг": {"pos": [1, 0]}}), "Воин")
check("занятая клетка недоступна для вставания, путь через неё идёт",
      (1, 0) not in ro and ro.get((2, 0)) == 2, ro.get((2, 0)))
rw = S.reachable_cells(battle(
    units={"Воин": {"pos": [0, 0], "speed": 4}}, walls=[[1, 0], [1, 1]]), "Воин")
check("стена гасит проход, обход сверху жив",
      (2, 0) not in rw and rw.get((0, 2)) == 2)
rt = S.reachable_cells(battle(
    units={"Воин": {"pos": [0, 0], "speed": 4}}, terrain={"болото": [[2, 0]]}), "Воин")
check("труднопроходимая местность удваивает цену входа",
      rt.get((2, 0)) == 3 and rt.get((3, 0)) == 4, (rt.get((2, 0)), rt.get((3, 0))))

check("ход на месте и в пределах — ok",
      S.validate_move(field4, "Воин", [0, 0]) == (True, "")
      and S.validate_move(field4, "Воин", [2, 0]) == (True, ""))
check("дальше бюджета с числом остатка",
      S.validate_move(field4, "Воин", [4, 4]) == (False, "слишком далеко или путь перекрыт (бюджет 4)"))
check("остаток в шагах называется остатком",
      S.validate_move(field4, "Воин", [4, 4], budget=1)[1] ==
      "слишком далеко или путь перекрыт (осталось шагов: 1)")
check("вне карты, стена и занятая клетка — отдельные причины",
      S.validate_move(field4, "Воин", [9, 9])[1] == "вне карты"
      and S.validate_move(battle(
          units={"Воин": {"pos": [0, 0], "speed": 4}}, walls=[[1, 0]]), "Воин", [1, 0])[1] == "стена"
      and S.validate_move(battle(
          units={"Воин": {"pos": [0, 0], "speed": 4}, "Враг": {"pos": [1, 0]}}),
          "Воин", [1, 0])[1] == S.MOVE_CELL_TAKEN)
check("нет юнита — «юнит не найден»",
      S.validate_move(field4, "Нет", [1, 0]) == (False, "юнит не найден"))
check("цена шага — та же что у подсветки",
      S.move_cost(field4, "Воин", [1, 0]) == 1
      and S.move_cost(field4, "Воин", [0, 0]) == 0
      and S.move_cost(field4, "Воин", [4, 4]) is None
      and S.move_cost(field4, "Воин", "х") is None)
battle2 = battle(units={"Воин": {"pos": [0, 0]}, "Враг": {"pos": [3, 3]}})
S.apply_move(battle2, "Воин", [2, 1])
check("apply_move двигает ровно своего юнита",
      battle2["units"]["Воин"]["pos"] == [2, 1]
      and battle2["units"]["Враг"]["pos"] == [3, 3])
S.apply_move(battle2, "Нет", [0, 0])
check("apply_move не падает на чужое имя",
      battle2["units"]["Воин"]["pos"] == [2, 1])

clear = battle()
check("bfs на чистом поле — прямая",
      S.bfs_path(clear, [0, 0], [0, 3]) == [[0, 0], [0, 1], [0, 2], [0, 3]])
check("bfs на месте — одна клетка", S.bfs_path(clear, [0, 0], [0, 0]) == [[0, 0]])
wall = battle(walls=[[1, 0], [1, 1], [1, 2]])
check("стена обходится с другой стороны",
      S.bfs_path(wall, [0, 0], [4, 0])
      == [[0, 0], [0, 1], [0, 2], [1, 3], [2, 2], [3, 1], [4, 0]])
check("цель в стене недостижима",
      S.bfs_path(battle(walls=[[1, 0]]), [0, 0], [1, 0]) is None)

print(f"\nэтап 50: {'все проверки прошли' if not bad else 'провалено: %d' % len(bad)}"
      f" ({TMP})")
sys.exit(1 if bad else 0)
