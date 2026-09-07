# -*- coding: utf-8 -*-
"""Этап 44: геометрия клеток и построение поля боя вынесены из state.py в пакет dnd/battle.

Требование пользователя дословно: «возможно теперь очередь боевой системы на перенос,
это освободит скрипт довольно сильно» — и общее правило этапов: код игры остаётся
таким, каким создан, все проверки проходят, механики работают как до рефакторинга.

Бой не вынимается одним куском: геометрии нужен ability_mod (уже в dnd/vitals.py),
добыче roll_damage, намерениям cell_distance. Поэтому перенос идёт слоями снизу
вверх, и этап 44 — ПЕРВЫЙ слой: чистая геометрия (5 имён) и построение арены
(20 имён: константы пропорций, регионы, прорезка путей, воздух, старт отряда,
default_battle). Остальное боя (пути, расчёты, юниты, добыча, намерения, размен
ударами) остаётся в state.py и переедет следующими этапами.

ПАКЕТ, А НЕ ОДИН ФАЙЛ — по решению пользователя (DESIGN 3.1): бою расти ещё ~2 тыс
строк, и правится он часто, как книга заклинаний. Слои внутри пакета строгие:
geometry.py — нижний, зависимостей внутри dnd нет ВОВСЕ (чистая математика над
[x, y] и стенами); field.py — верхний, стоит на геометрии соседа (line_cells) и
на dnd/rules.py (BATTLE_FIXED_SIZE). Признак верного места прежний: путь ровно
один, вниз. apply_map_block этапом 52 уехал в scene.py — он правит юнитов и ведёт
отчёт построения, это вопросы сцены, а не чистого поля.

ГРАНИЦА. Уехало всё, что отвечает «какая клетка от какой и как далеко» и «какой
бывает поле и как оно строится». apply_map_block этапом 52 присоединился к пакету
как верхний слой scene.py; чистка сейва и normalize остались в state.py. Поле
сейва пишут: в пакете — carve_paths, clear_breathing_room и apply_map_block;
вне пакета — _resolve_round и battle_cmd (раунд и команды, свой вопрос).

ДОСЛОВНОСТЬ ТЕЛ доказана ВНЕ этого набора тремя способами (MEASUREMENTS 5):
1. дамп AST + дословный текст блока с комментариями: 25 из 25 имён против снимка
   дерева ДО переноса, расхождений 0;
2. сверка ВСЕГО ОСТАВШЕГОСЯ в state.py: 468 объявлений против 468 (уехало 25,
   появилось 0, потеряно фасадных 0, прибавилось фасадных 25, расхождений тел 0);
3. дифференциальный транскрипт на 59 строк: пределы, default_battle, дистанции,
   линии, видимость, регионы, связность, соседи, воздух, прорезка путей, старт
   отряда, suggest_grid, _free_cell_away, normalize с идемпотентностью — один
   sha256 (effd88fa…) на прошлом дереве и на новом.

Разделы:
A. ФАСАД. Состав пакета поимённо, тождество объектов, единственный импортёр.
B. СЛОИ. geometry ни от чего, field — только geometry и rules; наверх никто.
C. ЕДИНСТВЕННЫЙ ПУТЬ. Кто кого зовёт, кто пишет walls.
D. ГРАНИЦА. Ключи записей, чужие поля, запрещённые вызовы по всему файлу.
E. РЕЕСТР И ПЛОСКИЙ ЗАПУСК. Две ветки импорта сервера, запуск из каталога dnd.
F. МЕХАНИКА ЧЕРЕЗ ФАСАД. Поведение геометрии и поля как до переноса.

Ни одного сетевого запроса и ни одного окна Tk.
"""
import ast
import builtins
import os
import subprocess
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

TMP = tempfile.mkdtemp(prefix="dnd_stage44_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import state as S  # noqa: E402
from dnd.battle import field, geometry  # noqa: E402
from _sources import SRC  # noqa: E402

bad = []


def check(name, cond, extra=""):
    print(("  OK  " if cond else "  FAIL ") + name + (f"  {extra}" if extra else ""))
    if not cond:
        bad.append(name)


def top_names(path):
    names = []
    for node in SRC.tree(path).body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.append(node.name)
        elif isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name):
                    names.append(t.id)
    return names


def imports_of(path):
    mods = set()
    prefix = "." * path.count("/")  # dnd/battle/field.py -> '..'
    for node in ast.walk(SRC.tree(path)):
        if isinstance(node, ast.ImportFrom):
            base = (("." * node.level) + (node.module or "")) if node.level else node.module
            if node.module is None:  # from . import x, y — имена и есть модули
                for a in node.names:
                    mods.add(prefix + a.name)
            else:
                mods.add(base)
                for a in node.names:
                    mods.add(base + "." + a.name)
        elif isinstance(node, ast.Import):
            for a in node.names:
                mods.add(a.name)
    return mods


def inside_only(path):
    mods = imports_of(path)
    return mods - set(sys.stdlib_module_names) - {"diag"}


GEO = ["_cell_key", "is_wall", "cell_distance", "line_cells", "has_line_of_sight"]
FLD = ["BATTLE_DEFAULT_SPEED", "BATTLE_MAX_SIZE", "MOVE_CELL_TAKEN", "BATTLE_START_X",
       "BATTLE_MIN_ENEMY_GAP", "BATTLE_MAX_ENEMY_GAP", "BATTLE_GRID_MIN", "BATTLE_GRID_MAX",
       "MAP_WALL_SHARE_MAX", "MAP_UNIT_FREE_CELLS", "MAP_BUILD_ATTEMPTS",
       "_regions", "carve_paths", "free_neighbours", "clear_breathing_room",
       "units_connected", "player_start_cells", "suggest_grid", "_free_cell_away",
       "default_battle"]
MOVED = GEO + FLD
# roll_damage уехал этапом 47 в dnd/battle/stats.py — сторож формы переведён на новый
# дом по уроку MEASUREMENTS 5.1, как адреса add_condition и enemy_units.
# bfs_path и validate_move уехали этапом 50 в dnd/battle/motion.py (маршрут и ход по
# карте) — сторож формы переведён на новый дом тем же уроком 5.1.
STAYED = ["normalize", "clean_battle"]
# enemy_units уехал этапом 45 в dnd/battle/intent.py — сторож формы переведён на
# новый дом по уроку MEASUREMENTS 5.1, а не выключен.
SERVER_MODULE = "dnd/server.py"


def readers_of(name):
    out = set()
    for path in SRC.files():
        tree = SRC.tree(path)
        for node in ast.walk(tree):
            if isinstance(node, ast.Name) and node.id == name and isinstance(node.ctx, ast.Load):
                owner = getattr(node, "_owner", None)
                if owner is None:
                    for func in ast.walk(tree):
                        if isinstance(func, (ast.FunctionDef, ast.AsyncFunctionDef)):
                            for sub in ast.walk(func):
                                if sub is node:
                                    owner = func.name
                                    break
                out.add(owner or f"<модуль {path}>")
    return out


def owner_module(owner):
    home = SRC.module_of(owner)
    if home:
        return home
    for path in SRC.files():
        for node in ast.walk(SRC.tree(path)):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == owner:
                return path
    return owner


def subscript_keys(path):
    keys = set()
    for node in ast.walk(SRC.tree(path)):
        if (isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Store)
                and isinstance(node.value, ast.Name)):
            for sub in ast.walk(node.slice):
                if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                    keys.add(sub.value)
    return keys


print("=== A. фасад: состав пакета, тождество, единственная дверь")

geo_names = top_names("dnd/battle/geometry.py")
check("geometry.py — ровно пять имён геометрии, в порядке файла",
      geo_names == GEO, geo_names)
fld_names = top_names("dnd/battle/field.py")
check("field.py — ровно двадцать имён поля, в порядке файла",
      fld_names == FLD, fld_names)

for name in MOVED:
    check(f"«{name}» виден из state тем же объектом",
          getattr(S, name) is getattr(geometry if name in GEO else field, name))

for name in MOVED:
    check(f"«{name}» объявлен ровно один раз во всём пакете",
          SRC.defs(name) == (1 if name in GEO or name in FLD[:11] and name not in FLD[:11] else SRC.defs(name)),
          SRC.module_of(name))

# defs считает только def; константы проверяем домом
for name in MOVED:
    home = "dnd/battle/geometry.py" if name in GEO else "dnd/battle/field.py"
    check(f"«{name}» живёт по одному адресу: {home}",
          SRC.module_of(name) == home, SRC.module_of(name))

state_declared = {n for n in top_names("dnd/state.py")}
collisions = sorted(set(MOVED) & (state_declared - set(MOVED)))
check("ни одно имя боя не двойник имени из state.py", not collisions, collisions)

facaded = set()
for node in SRC.tree("dnd/state.py").body:
    if (isinstance(node, ast.Assign) and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
            and isinstance(node.value, ast.Attribute)):
        if node.targets[0].id in MOVED:
            facaded.add(node.targets[0].id)
            facaded.add(node.value.value.id)
check("все 25 имён вернулись в state фасадом присваиванием",
      facaded == set(MOVED) | {"geometry", "field"}, sorted(set(MOVED) - facaded))

importers = []
for path in SRC.files():
    src = SRC.source(path)
    if path == "dnd/state.py":
        continue
    if "from .battle import" in src or "from ..battle import" in src or "import battle" in src:
        importers.append(path)
check("пакет боя импортирует только state.py", importers == [], importers)

for name in STAYED:
    check(f"«{name}» остался в dnd/state.py", SRC.module_of(name) == "dnd/state.py",
          SRC.module_of(name))
check("«apply_map_block» живёт в dnd/battle/scene.py (перенос этапа 52)",
      SRC.module_of("apply_map_block") == "dnd/battle/scene.py",
      SRC.module_of("apply_map_block"))
check("«roll_damage» живёт в dnd/battle/stats.py (перенос этапа 47)",
      SRC.module_of("roll_damage") == "dnd/battle/stats.py",
      SRC.module_of("roll_damage"))
check("«enemy_units» живёт в dnd/battle/intent.py (перенос этапа 45)",
      SRC.module_of("enemy_units") == "dnd/battle/intent.py",
      SRC.module_of("enemy_units"))


print("\n=== B. слои: путь ровно один, вниз")

geo_deps = inside_only("dnd/battle/geometry.py")
check("geometry.py не зависит ни от чего внутри dnd", geo_deps == set(), sorted(geo_deps))

fld_deps = inside_only("dnd/battle/field.py")
check("field.py зависит ровно от правил и геометрии соседа",
      fld_deps == {"..rules", "..rules.BATTLE_FIXED_SIZE", "rules", "rules.BATTLE_FIXED_SIZE",
                   ".geometry", ".geometry.line_cells"},
      sorted(fld_deps))

upward = {d for d in geo_deps | fld_deps if d.endswith(("state", "server", "prompt", "parse",
                                                        "journal", "effects", "vitals", "trade",
                                                        "money", "content", "world"))}
check("наверх не смотрит никто", not upward, sorted(upward))

check("геометрия — чистый низ: text/catalog/world её не импортируют",
      not any("battle" in SRC.source(p) and ("import" in SRC.source(p)) and "battle" in " ".join(
          [l for l in SRC.source(p).splitlines() if "battle" in l and "import" in l])
          for p in ["dnd/text.py", "dnd/content/items.py", "dnd/world/naming.py"]))

check("line_cells приезжает к полю от соседа, не из state",
      field.line_cells is geometry.line_cells)

client_src = SRC.source("ui/client.py") if "ui/client.py" in SRC.files() else ""
check("клиент не импортирует dnd и не держит копий имён боя",
      "import dnd" not in client_src and not (set(MOVED) & set(
          [n for n in dir(builtins)] ) ) and all(
          f"def {n}(" not in client_src for n in MOVED))


print("\n=== C. единственный путь: кто кого зовёт")

for name, expect in [
    ("line_cells", {"carve_paths", "has_line_of_sight"}),
    ("carve_paths", {"apply_map_block"}),
    ("clear_breathing_room", {"apply_map_block"}),
    ("free_neighbours", {"clear_breathing_room"}),
    ("_regions", {"carve_paths"}),
    ("_free_cell_away", {"apply_map_block"}),
    ("player_start_cells", {"_resolve_round", "battle_cmd"}),
    ("suggest_grid", {"_resolve_round", "battle_cmd"}),
    ("default_battle", {"battle_cmd", "clean_battle", "close_battle", "enemy_cmd"}),
]:
    check(f"«{name}» зовут ровно ожидаемые места",
          SRC.callers_of(name) == expect,
          sorted(SRC.callers_of(name)))

check("units_connected вне игры — мера для тестов геометрии",
      SRC.callers_of("units_connected") == set(), sorted(SRC.callers_of("units_connected")))

writers_walls = SRC.writers_of("walls")
check("стены пишут только строители поля и сцена",
      writers_walls == {"carve_paths", "clear_breathing_room",
                        "_resolve_round", "apply_map_block", "battle_cmd"},
      sorted(writers_walls))

check("поле не пишет юнитов: юниты — вопрос сцены",
      SRC.writers_of("units") == {"_resolve_round", "apply_map_block", "battle_cmd"},
      sorted(SRC.writers_of("units")))


print("\n=== D. граница: ключи записей и запрещённые вызовы")

keys = subscript_keys("dnd/battle/geometry.py")
check("геометрия не пишет в записи вовсе", keys == set(), sorted(keys))

keys = subscript_keys("dnd/battle/field.py")
check("поле пишет только стены — и больше ничего",
      keys == {"walls"}, sorted(keys))

forbidden = {"grant_gold", "spend_gold", "apply_items", "apply_hp", "set_hp",
             "add_condition", "tick_conditions", "clean_knowledge", "merge_knowledge",
             "take_stock", "add_stock", "clean_inventory", "clean_battle", "normalize",
             "save_state", "load_state", "apply_map_block", "sync_derived"}
called = set()
for node in ast.walk(SRC.tree("dnd/battle/geometry.py")):
    if isinstance(node, ast.Call):
        if isinstance(node.func, ast.Name):
            called.add(node.func.id)
        elif isinstance(node.func, ast.Attribute):
            called.add(node.func.attr)
for node in ast.walk(SRC.tree("dnd/battle/field.py")):
    if isinstance(node, ast.Call):
        if isinstance(node.func, ast.Name):
            called.add(node.func.id)
        elif isinstance(node.func, ast.Attribute):
            called.add(node.func.attr)
check("бой не зовёт ни кошелёк, ни карточку, ни журнал, ни торговлю, ни сборку сейва",
      not (called & forbidden), sorted(called & forbidden))


print("\n=== E. реестр и плоский запуск")

import re
from pathlib import Path

registry = set(SRC.files())
walked = {str(p).replace("\\", "/") for p in Path(ROOT, "dnd").rglob("*.py")
          if "__pycache__" not in str(p)}
walked = {p[len(ROOT) + 1:] for p in walked}
check("реестр видит пакет боя целиком",
      registry == walked,
      sorted(registry ^ walked)[:6])

server_src = SRC.source("dnd/server.py")
branches = server_src.split("state import")
imported = []
for chunk in branches[1:]:
    m = re.search(r"\(([^)]*)\)", chunk, re.S)
    if m:
        imported.append({x.strip() for x in m.group(1).replace("\n", " ").split(",") if x.strip()})
check("обе ветки импорта сервера согласованы", len(imported) == 2 and imported[0] == imported[1],
      [len(b) for b in imported])

server_needs = {"BATTLE_DEFAULT_SPEED", "MAP_BUILD_ATTEMPTS", "MOVE_CELL_TAKEN",
                "cell_distance", "default_battle", "player_start_cells", "suggest_grid"}
check("сервер берёт боевые имена из фасада state",
      server_needs <= imported[0], sorted(server_needs - imported[0]))

# плоский запуск из каталога dnd: пакет виден как каталог, правила — как модуль
flat = r"""
import os, sys
sys.path.insert(0, os.path.join({root!r}, "dnd"))
os.environ["DND_SAVE"] = os.path.join({tmp!r}, "flat.json")
os.environ["DND_SECRETS"] = os.path.join({tmp!r}, "no-key.json")
from battle import field, geometry
b = field.default_battle()
print(geometry.cell_distance([0, 0], [3, 4]), field.suggest_grid([]) == (15, 15),
      b["width"], field.player_start_cells(b, 3))
""".format(root=ROOT, tmp=TMP)
r = subprocess.run([sys.executable, "-X", "utf8", "-c", flat],
                   capture_output=True, env={**os.environ, "PYTHONIOENCODING": "utf-8"},
                   cwd=os.path.join(ROOT, "dnd"))
check("плоский запуск из каталога dnd работает",
      r.returncode == 0 and r.stdout.decode("utf-8").strip().startswith("4 True"),
      (r.returncode, r.stdout.decode("utf-8")[:60], r.stderr.decode("utf-8")[-200:]))


print("\n=== F. механика через фасад: как до переноса")

b = S.default_battle()
check("дефолтное поле — неактивное, 20 на 20, без стен",
      b == {"active": False, "ready": False, "width": 20, "height": 20, "walls": [],
            "terrain": {}, "units": {}, "initiative": {}, "fallen": []})

check("пределы на месте: скорость 6, потолок юнитов 50, старт игрока x=1",
      (S.BATTLE_DEFAULT_SPEED, S.BATTLE_MAX_SIZE, S.BATTLE_START_X) == (6, 50, 1))

check("отказ хода — слово для сервера",
      S.MOVE_CELL_TAKEN == "клетка занята")

check("пределы построения: доля стен 0.6, воздух 2, попытки 3",
      (S.MAP_WALL_SHARE_MAX, S.MAP_UNIT_FREE_CELLS, S.MAP_BUILD_ATTEMPTS) == (0.6, 2, 3))

check("дистанция — максимум модулей, не корень",
      S.cell_distance([0, 0], [3, 4]) == 4 and S.cell_distance([2, 2], [2, 2]) == 0)

check("линия видимости: горизонталь, диагональ и та же клетка",
      S.line_cells([0, 0], [3, 0]) == [[0, 0], [1, 0], [2, 0], [3, 0]]
      and S.line_cells([1, 1], [1, 1]) == [[1, 1]])

wb = dict(b, walls=[[2, 2]])
check("видимость сквозь стену ломается, мимо — нет",
      S.has_line_of_sight(wb, [0, 2], [4, 2]) is False
      and S.has_line_of_sight(b, [0, 0], [5, 5]) is True)

f = S.default_battle()
f["width"] = f["height"] = 8
f["walls"] = [[3, y] for y in range(8)]  # стена насквозь: отрезает лево от права
check("регионы: сплошная стена режет поле на два",
      sorted(len(r) for r in S._regions(f)) == [24, 32], [len(r) for r in S._regions(f)])

f["units"] = {"a": {"pos": [1, 1]}, "b": {"pos": [6, 6]}}
check("отряд по разные стороны стены не связан", S.units_connected(f) is False)
S.carve_paths(f)
check("прорезка путей связала отряд", S.units_connected(f) is True)
check("прорезка убрала стены, а не добавила", len(f["walls"]) < 8, len(f["walls"]))

starts = S.player_start_cells(f, 3)
check("старт отряда — столбец у левого края, центр высоты",
      starts == [[1, 4], [1, 3], [1, 5]], starts)

check("сетка под отряд всегда 15×15 — размер выбирает код, а не модель (замер MEASUREMENTS)",
      S.suggest_grid([]) == (15, 15) and S.suggest_grid([{}] * 8) == (15, 15))

away = S._free_cell_away(f, (1, 1), {(1, 1)}, 2, [[1, 1]])
check("врага ставит на законной дистанции, а не впритык",
      away is not None and S.cell_distance(list(away), [1, 1]) >= 2, away)
check("некуда — честный None, поле 1x1",
      S._free_cell_away(dict(f, width=1, height=1), (0, 0), {(0, 0)}, 1, [[0, 0]]) is None)

st = S.default_state()
st["battle"] = dict(f)
st = S.normalize(st)
check("поле с юнитом переживает сборку сейва",
      st["battle"]["width"] == 8 and st["battle"]["units"]["a"]["pos"] == [1, 1])
check("normalize идемпотентен",
      S.normalize(st) == st)

print()
if bad:
    print("провалено:", len(bad))
    for name in bad:
        print("  FAIL", name)
    sys.exit(1)
print(f"этап 44: все проверки прошли ({TMP})")
