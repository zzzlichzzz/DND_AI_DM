"""Этап 42: эффекты (навязанные состояния) вынесены из state.py в dnd/effects.py.

Требование пользователя дословно: «теперь можно продолжать таким же способом переносить и
другие файлы механики в state.py в свои отдельные скрипты и места по папкам… правила те же,
чтобы проверки работали и код не был никак изменён, а так же всё работало так же как и до
рефакторинга».

Перенесено 9 имён — 4 предела и 5 функций — целиком в dnd/effects.py: схема записи
{text, rounds}, чистка навязанного списка с миграцией строки и дедупом, навешивание
с обновлением срока, истечение за раунд, склонение «2 раунда» и строка эффектов для
промпта и карточки.

ЭТАП ПОПАЛ В РУКИ СЛАБОЙ МОДЕЛИ и приехал наполовину: тела были дословны, но две константы
остались объявлены в state.py ОРИГИИНАЛОМ (двойной источник правды, фасада и тождества
нет), уехавшие комментарии-обоснования потеряны, в докстринге была выдуманная граница, а
рядом висел неиспользуемый импорт. Здесь проверяется ИСПРАВЛЕННОЕ состояние: фасад всех
девяти имён, один дом у каждой константы, порядок и комментарии восстановлены по дереву
до переноса (dnd_w41).

ПОЧЕМУ МОДУЛЬ ВЕРХНЕГО УРОВНЯ. Эффекты — не справочник о мире и не место, а состояние
ПЕРСОНАЖА: в dnd/content им не место (каталог отвечает «что это за вещь»), в dnd/world —
тоже. Зависимостей нет ВОВСЕ: ни одного импорта из пакета, только встроенные. Признак
верного места: путь вниз нулевой длины.

ГРАНИЦА. Уехало всё, что отвечает «какой эффект на персонаже и сколько ему осталось».
Позднее cured_conditions/use_inventory уехали в inventory.py, cast_spell — в
character.py, armor_class — в gear.py, bfs_path — в battle/motion.py. В state.py
остался normalize как миграция при сборке сейва. Поле карточки conditions пишут
add_condition и tick_conditions — обе живут здесь, как stock у торговли: справочник
отвечает, состояние меняет. Снятие чужими руками — condition_cmd в сервере.

Дословность тел доказана ВНЕ этого набора тремя способами (дамп AST и дословный текст всех
9 имён против дерева до переноса: 9 из 9; сверка ВСЕГО оставшегося в state.py: 468
объявлений против 468, ровно 20 расхождений тел — 11 журнальных и 9 эффектных, все стали
фасадом; дифференциальный транскрипт на 65 строк с одним sha256 на обоих деревьях). Здесь
проверяется то, чего сверка деревьев проверить не может, — устройство переноса и работа
механики через фасад.

A. СОСТАВ И ФАСАД. Все 9 имён видны в state.py и обязаны быть ТЕМ ЖЕ объектом: копия
   означала бы, что правка потолка доехала до одних механик и не доехала до других.
   Двойник имени в state.py краснеет отдельно — фасад присваиванием тихо перекрыл бы его.

B. СЛОЙ. Зависимостей нет ВООБСЕ — ни одной строки импорта из пакета. Наверх (state,
   server, prompt, parse) не смотрит никто, и ни один модуль ниже на него не смотрит.

C. ЕДИНСТВЕННЫЙ ПУТЬ. Список приводит в порядок один clean_conditions, навешивает один
   add_condition, срок тает в одном tick_conditions — и каждый предел читает ровно то
   правило, которому принадлежит.

D. ГРАНИЦА МЕХАНИКИ. Модуль пишет только в conditions карточки — это его поле, как stock
   у лавки. Ни gold, ни inventory, ни hp, ни mana, ни stats; ни одного вызова кошелька,
   сумки, урона и сборки сейва; ни одного чужого имени в чтении.

E. ДВЕ ВЕТКИ ИМПОРТА. Модулю без импортов плоский запуск даётся даром, но проверяется
   настоящим subprocess: ветку выбирает сам Python, чтением такое не ловится (урок 35).

F. РАБОТА МЕХАНИКИ через фасад: миграция строки и мусорные сроки, дедуп с обновлением,
   потолки записей и срока, таяние и бессрочные, склонение на все остатки, строка для
   промпта, ЖИВОЙ ПУТЬ через сумку (факел навешивает «горящий факел» на 10 раундов) и
   сборка сейва целиком.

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
TMP = tempfile.mkdtemp(prefix="dnd_stage42_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import effects, state as S  # noqa: E402
from _sources import SRC  # noqa: E402

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


def top_names(path):
    """Имена, ОБЪЯВЛЕННЫЕ в модуле на верхнем уровне: функции, классы, присваивания."""
    names = []
    for node in SRC.tree(path).body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.append(node.name)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    names.append(target.id)
    return names


def imports_of(path):
    """Модули, от которых зависит файл. Уровень относительного импорта учитывается:
    у «from .text import» module равен «text», и без level импорт выглядел бы плоским.

    «from . import state» имени модуля в module не держит вовсе — оно лежит в списке
    имён; без разбора этой формы такая зависимость выглядит просто точкой, и проверка
    «наверх не смотрит никто» пропустила бы её молча (урок пробы на отказ этапа 40)."""
    found = set()
    for node in ast.walk(SRC.tree(path)):
        if isinstance(node, ast.ImportFrom):
            prefix = "." * (node.level or 0)
            if node.module:
                found.add(prefix + node.module)
            else:
                found.update(prefix + alias.name for alias in node.names)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                found.add(alias.name)
    return found


def inside_only(path):
    """Зависимости внутри проекта: стандартная библиотека снимается по списку самого
    Python, а не вторым перечнем имён рядом (урок этапа 39)."""
    return {name for name in imports_of(path)
            if name.split(".")[0] not in sys.stdlib_module_names}


def readers_of(name):
    """Функции всего пакета, которые читают это имя ПО ИМЕНИ.

    Нужно отдельно от SRC.callers_of: предел не зовут, его читают. Фасадное присваивание
    чтением не считается: справа от знака стоит effects.Имя, то есть Attribute, а не Name.
    """
    found = set()

    def walk(node, owner):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                walk(child, child.name)
            else:
                if isinstance(child, ast.Name) and child.id == name \
                        and isinstance(child.ctx, ast.Load):
                    found.add(owner)
                walk(child, owner)

    for path in SRC.files():
        walk(SRC.tree(path), f"<модуль {path}>")
    return found


def owner_module(owner):
    """Дом читателя: функция — по реестру, уровень модуля — по самой метке.

    Проба на отказ этапа 41 показала, что читатели бывают и на уровне модуля (сервер
    собирает LIMITS_MESSAGE при импорте) — у таких владельца нет в реестре def-ов,
    и наивная проверка молча подменяла его чужим домом.
    """
    if owner.startswith("<модуль ") and owner.endswith(">"):
        return owner[len("<модуль "):-1]
    return SRC.module_of(owner)


def logic_dump(fn):
    """Дамп тела функции без докстринга: копия обязана совпадать с оригиналом.

    Докстринги у копии и оригинала разные по смыслу (один объясняет копию, другой —
    закон), сверяется исполняемая часть.
    """
    body = list(fn.body)
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) \
            and isinstance(body[0].value.value, str):
        body = body[1:]
    return ast.dump(ast.Module(body=body, type_ignores=[]))


def subscript_keys(path):
    """Ключи, в которые модуль пишет по индексу: запись[ключ] = значение."""
    keys = set()
    for node in ast.walk(SRC.tree(path)):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Subscript) and isinstance(target.slice, ast.Constant):
                    keys.add(target.slice.value)
    return keys


def foreign_names(path):
    """Имена, которые модуль ЧИТАЕТ, но не объявляет сам и не берёт импортом.

    Строгая проверка слоя, сильнее поиска слов по тексту: потянись эффекты хоть за одним
    именем из state.py — за сумкой, за кошельком, за шкалой событий, — оно всплывёт здесь,
    как бы ни было написано. Локальные переменные, аргументы и встроенные снимаются:
    они не зависимость.
    """
    tree = SRC.tree(path)
    declared = set(top_names(path)) | set(dir(builtins))
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            declared |= {(alias.asname or alias.name).split(".")[0] for alias in node.names}
    used = set()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        local = {arg.arg for arg in node.args.args + node.args.kwonlyargs}
        for inner in ast.walk(node):
            if isinstance(inner, ast.Name) and not isinstance(inner.ctx, ast.Load):
                local.add(inner.id)
        for inner in ast.walk(node):
            if isinstance(inner, ast.Name) and isinstance(inner.ctx, ast.Load) \
                    and inner.id not in local:
                used.add(inner.id)
    return used - declared


# Порядок здесь тот же, что в файле, и он не алфавитный намеренно: потолок записей и длина
# текста стоят над чисткой, срок по умолчанию и потолок срока — рядом с чисткой, потому что
# читает их она же. Список сверяется с фактическим составом модуля: расхождение краснеет и
# требует решения, а не подгоняется под факт (правило «считать по факту», MEASUREMENTS 5.2).
MOVED = ["CONDITIONS_LIMIT", "CONDITION_CHARS", "CONDITION_DEFAULT_ROUNDS",
         "CONDITION_ROUNDS_MAX", "clean_conditions", "add_condition", "tick_conditions",
         "rounds_word", "conditions_line"]
MECHANICAL = ["BLINDED", "RESTRAINED", "PARALYZED", "MECHANICAL_CONDITIONS",
              "MOVEMENT_BLOCKED", "condition_kind", "condition_kinds", "has_condition",
              "blocks_movement", "blocks_actions", "blocks_reactions",
              "can_opportunity_attack", "attack_roll_mode", "save_effect"]
PUBLIC = MOVED + MECHANICAL
EXPECTED = MOVED[:4] + MECHANICAL[:5] + ["_CONDITION_ALIASES"] + MECHANICAL[5:] + MOVED[4:]
MOVED_CONSTS = ["CONDITIONS_LIMIT", "CONDITION_CHARS", "CONDITION_DEFAULT_ROUNDS",
                "CONDITION_ROUNDS_MAX"]
MOVED_FUNCS = ["clean_conditions", "add_condition", "tick_conditions", "rounds_word",
               "conditions_line"]
# Осталось в state.py: снятие по приметам предмета (вопрос сумки), сборка сейва и читатели —
# они отвечают на СВОИ вопросы: броня, путь, заклинание, предмет.
# armor_class уехал этапом 46 в dnd/gear.py (сумка и надетое) — сторож формы переведён
# на новый дом по уроку MEASUREMENTS 5.1, а не выключен (прецеденты: add_condition,
# suggest_grid, enemy_units).
# bfs_path уехал этапом 50 в dnd/battle/motion.py (маршрут по карте) — сторож формы
# переведён на новый дом по той же мере 5.1.
STAYED = ["normalize"]
CHARACTER_MOVED = ["cast_spell"]
INVENTORY_MOVED = ["cured_conditions", "use_inventory"]

print("=== A. состав модуля и фасад state.py")
names = top_names("dnd/effects.py")
check("состав effects.py закрыт и включает механические состояния",
      names == EXPECTED, names)
check("пределов 4, функций 5",
      len(MOVED_CONSTS) == 4 and len(MOVED_FUNCS) == 5 and
      sorted(MOVED_CONSTS + MOVED_FUNCS) == sorted(MOVED), len(MOVED))
missing = [name for name in PUBLIC if not hasattr(S, name)]
check("все публичные имена видны через фасад dnd.state", not missing, missing)
other = [name for name in PUBLIC if getattr(S, name, None) is not getattr(effects, name)]
check("и видны ТЕМ ЖЕ объектом, а не копией", not other, other)
# Слабая модель этапа 42 оставила две константы объявленными в state.py ОРИГИНАЛОМ рядом
# с фасадом остальных: двойной источник правды, правка потолка разъехалась бы по домам.
# Проверка ниже ловит ровно это: дом считается по факту, а не по списку.
wrong_home = {name: SRC.module_of(name) for name in MOVED
              if SRC.module_of(name) != "dnd/effects.py"}
check("дом каждого имени — dnd/effects.py, двойников в state.py нет", not wrong_home,
      wrong_home)
twice = {name: SRC.defs(name) for name in MOVED_FUNCS if SRC.defs(name) != 1}
check("каждая функция объявлена во всём пакете ровно один раз", not twice, twice)
consts_defs = {name: SRC.defs(name) for name in MOVED_CONSTS if SRC.defs(name) != 0}
check("пределы объявлены присваиванием, а не def", not consts_defs, consts_defs)
state_declared = set(top_names("dnd/state.py"))
still_defs = [node.name for node in SRC.tree("dnd/state.py").body
              if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
              and node.name in MOVED]
check("state.py перенесённых функций больше не объявляет", not still_defs, still_defs)
facade = {node.targets[0].id for node in SRC.tree("dnd/state.py").body
          if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
          and isinstance(node.value, ast.Attribute) and node.value.attr == node.targets[0].id}
check("все 9 имён стоят в фасаде присваиванием", set(MOVED) <= facade,
      sorted(set(MOVED) - facade))
# Фасад «Имя = effects.Имя» ТИХО перекрыл бы одноимённую функцию state.py (или был бы
# перекрыт ею — по порядку строк), и сервер получил бы не то тело, которое читает человек.
# Считается по факту состава файлов, а не по списку (урок пробы на отказ этапа 40).
collisions = sorted(set(PUBLIC) & (state_declared - set(PUBLIC)))
check("ни одно имя эффектов не двойник имени из state.py", not collisions, collisions)
stayed_home = {name: SRC.module_of(name) for name in STAYED
               if SRC.module_of(name) != "dnd/state.py"}
check("корневая сборка осталась в state.py", not stayed_home, stayed_home)
check("применение заклинания уехало в character.py",
      all(SRC.module_of(name) == "dnd/character.py" for name in CHARACTER_MOVED))
inventory_home = {name: SRC.module_of(name) for name in INVENTORY_MOVED
                  if SRC.module_of(name) != "dnd/inventory.py"}
check("применение предметов уехало в inventory.py", not inventory_home, inventory_home)
importers = sorted(path for path in SRC.files()
                   if any(name in (".effects", "effects") for name in imports_of(path))
                   and path != "dnd/effects.py")
check("эффекты импортируют только их боевые потребители, домены карточки и фасад",
      importers == ["dnd/battle/calcs.py", "dnd/battle/enemy_ai.py", "dnd/battle/motion.py", "dnd/character.py",
                    "dnd/gear.py", "dnd/inventory.py", "dnd/state.py"], importers)
state_readers = {owner for name in MOVED for owner in readers_of(name)
                 if owner_module(owner) == "dnd/state.py"}
check("в state.py старые имена читают только normalize и очистка enemy conditions",
      state_readers == {"clean_battle", "normalize"}, sorted(state_readers))

print("\n=== B. слой: эффекты зависят только от общих правил d20")
deps = inside_only("dnd/effects.py")
check("единственная зависимость — нижний домен общих правил",
      deps == {".rules", "rules"}, sorted(deps))
check("наверх не смотрит никто: ни state, ни сервер, ни prompt, ни parser",
      not (deps & {".state", "state", ".server", "server", ".prompt", "prompt", ".parse",
                   "parse", ".config", "config", ".text", "text", "."}),
      sorted(deps))
check("справочники эффектам не нужны вовсе: ни каталог, ни бестиарий, ни карта, ни деньги",
      not any("content" in name or "world" in name or "money" in name or "trade" in name
              for name in deps), sorted(deps))
below = {path: sorted(inside_only(path)) for path in SRC.files()
         if path not in ("dnd/effects.py", "dnd/state.py")
         and any(name in (".effects", "effects") for name in imports_of(path))
          # Боевые расчёты, character.py, gear.py и inventory.py — слои НАД эффектами;
         # как state.py; «ниже» значит «импортирует, но сам стоит ниже».
          and path not in ("dnd/battle/calcs.py", "dnd/battle/enemy_ai.py", "dnd/battle/motion.py",
                           "dnd/character.py", "dnd/gear.py", "dnd/inventory.py")}
check("ниже effects никто не смотрит; боевые и карточные потребители стоят выше",
      not below, below)
client = SRC.source("ui/client.py") if "ui/client.py" in SRC.files() else \
    open(os.path.join(ROOT, "ui", "client.py"), encoding="utf-8").read()
check("клиент не импортирует dnd вовсе", "import dnd" not in client)
copies = [name for name in MOVED if name in client]
check("клиент держит из эффектов ровно две копии: склонение раунда и строку эффектов",
      copies == ["rounds_word", "conditions_line"], copies)
# Копии легальны: клиенту запрещено импортировать dnd (инвариант 2), поэтому
# rounds_word живёт в клиенте повтором, а conditions_text повторяет conditions_line.
# Но копия обязана быть ДОСЛОВНОЙ — два разных написания одного срока читались бы как
# разные механики; behavior-сверку делает stage9_gui, здесь сверяется само тело.
client_tree = ast.parse(client)
client_rw = next((node for node in client_tree.body
                  if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                  and node.name == "rounds_word"), None)
eff_rw = next((node for node in SRC.tree("dnd/effects.py").body
               if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
               and node.name == "rounds_word"), None)
check("и копия склонения в клиенте дословна телу из dnd/effects.py",
      client_rw is not None and eff_rw is not None
      and logic_dump(client_rw) == logic_dump(eff_rw),
      (client_rw is not None, eff_rw is not None))

print("\n=== C. единственный путь")
check("список приводит в порядок один clean_conditions",
      SRC.callers_of("clean_conditions") == {"add_condition", "armor_class", "bfs_path",
                                             "clean_battle", "condition_kinds",
                                             "conditions_line", "cured_conditions",
                                             "normalize", "tick_conditions"},
      sorted(SRC.callers_of("clean_conditions")))
check("навешивает один add_condition — и раунд, и заклинание, и /cond, и предмет",
      SRC.callers_of("add_condition") == {"apply_conditions", "cast_spell", "condition_cmd",
                                          "use_inventory"},
      sorted(SRC.callers_of("add_condition")))
check("срок тает в одном tick_conditions — раз за раунд",
      SRC.callers_of("tick_conditions") == {"expire_conditions"},
      sorted(SRC.callers_of("tick_conditions")))
check("склонение раунда читают и карточка, и места, и визиты — слово одно на всех",
      SRC.callers_of("rounds_word") == {"_place_line", "_resolve_round", "_visit_words",
                                        "conditions_line", "place_memory_block",
                                        "places_block", "use_item"},
      sorted(SRC.callers_of("rounds_word")))
check("строку эффектов собирает один conditions_line — команда, промпт и лист персонажа",
      SRC.callers_of("conditions_line") == {"condition_cmd", "players_block", "sheet_report"},
      sorted(SRC.callers_of("conditions_line")))
# Предел читает ровно то правило, которому он принадлежит: разъехавшийся второй читатель
# означал бы, что у одного потолка два закона (то же, что проверялось у MONEY_MAX на 39).
# Сервер — не второй закон, а граница доверия: LIMITS_MESSAGE сообщает предел клиенту по
# протоколу (server.py: «condition_chars»/«conditions_max»), apply_conditions и
# condition_cmd подрезают ввод ДО передачи в механику. Все читают через фасад.
server_modules = {"<модуль dnd/server.py>", "<модуль dnd/server_logic/contract.py>"}
own = readers_of("CONDITIONS_LIMIT") - server_modules
check("потолок записей внутри механики читает только чистка, сервер лишь сообщает предел",
      own == {"clean_conditions"}, sorted(own))
own = readers_of("CONDITION_CHARS") - server_modules - {"apply_conditions", "condition_cmd"}
check("длину текста внутри механики читает только чистка, сервер лишь подрезает ввод",
      own == {"clean_conditions"}, sorted(own))
check("срок по умолчанию читают закон, раунд рассказчика и предмет",
      readers_of("CONDITION_DEFAULT_ROUNDS") == {"add_condition", "apply_conditions",
                                                 "use_inventory"},
      sorted(readers_of("CONDITION_DEFAULT_ROUNDS")))
check("потолок срока читают чистка и предмет",
      readers_of("CONDITION_ROUNDS_MAX") == {"clean_conditions", "use_inventory"},
      sorted(readers_of("CONDITION_ROUNDS_MAX")))
check("поле карточки conditions правят пятеро, и добавление срока — один закон",
      SRC.writers_of("conditions") == {"add_condition", "condition_cmd", "cured_conditions",
                                        "normalize", "tick_conditions"},
      sorted(SRC.writers_of("conditions")))

print("\n=== D. граница механики")
keys = subscript_keys("dnd/effects.py")
check("эффекты пишут только в conditions и в срок самой записи",
      keys == {"conditions", "rounds"}, sorted(keys))
# rounds — поле САМОЙ записи эффекта, как knows у журнала: чистка выбирает больший срок
# при дедупе. conditions — поле карточки, как stock у лавки.
card = [key for key in ("gold", "inventory", "equipped", "hp", "mana", "stats", "traders",
                        "battle", "events", "knowledge") if key in keys]
check("ни одного чужого поля карточки и сейва модуль не пишет", not card, card)
forbidden = {"grant_gold", "spend_gold", "apply_items", "apply_hp", "sync_derived",
             "normalize", "clean_events", "trim_events", "save_state", "clean_inventory",
             "use_inventory", "cured_conditions"}
# Вызовы ищутся по ВСЕМУ файлу и вместе с точкой: `state.normalize(...)` — такой же вызов,
# как `normalize(...)`. Обход по списку своих функций слепнет дважды — на точке и на любой
# НОВОЙ функции в модуле; проба на отказ этапа 41 прошла ровно в эту щель.
called = set()
for node in ast.walk(SRC.tree("dnd/effects.py")):
    if isinstance(node, ast.Call):
        if isinstance(node.func, ast.Name):
            called.add(node.func.id)
        elif isinstance(node.func, ast.Attribute):
            called.add(node.func.attr)
check("и не зовёт ни кошелёк, ни сумку, ни урон, ни сборку сейва, ни снятие, ни шкалу событий",
      not (called & forbidden), sorted(called & forbidden))
check("эффекты не тянутся ни за одним именем из state.py и ниоткуда сверху",
      foreign_names("dnd/effects.py") == set(), sorted(foreign_names("dnd/effects.py")))

print("\n=== E. две ветки импорта и реестр")
check("реестр видит новый модуль без правки списков вручную",
      "dnd/effects.py" in SRC.files(), len(SRC.files()))
branches = []
for chunk in SRC.source("dnd/server.py").split("state import")[1:]:
    head = chunk.split(")")[0]
    branches.append({word.strip(" ,()\n\\") for word in head.replace("\n", " ").split(",")
                     if word.strip(" ,()\n\\")})
check("у сервера две ветки импорта state", len(branches) == 2, len(branches))
if len(branches) == 2:
    check("списки имён в ветках совпадают", branches[0] == branches[1],
          sorted(branches[0] ^ branches[1]))
    check("эффектные имена сервер берёт из фасада, а не из dnd.effects напрямую",
          set(MOVED) <= branches[0] and
          "effects" not in inside_only("dnd/server.py"),
          sorted(inside_only("dnd/server.py") & {"effects", ".effects"}))
FLAT = ("import effects;"
        "p = {'name': 'Гром'};"
        "r = effects.add_condition(p, 'Ранен', 2);"
        "e = effects.tick_conditions(p);"
        "print(len(r), e, p['conditions'], effects.CONDITIONS_LIMIT,"
        " effects.CONDITION_ROUNDS_MAX)")
env = dict(os.environ, PYTHONIOENCODING="utf-8")
flat = subprocess.run([sys.executable, "-X", "utf8", "-c", FLAT],
                      cwd=os.path.join(ROOT, "dnd"), capture_output=True, text=True,
                      encoding="utf-8", env=env, timeout=120)
check("плоский запуск effects.py работает и делает то же самое",
      flat.returncode == 0 and flat.stdout.strip() ==
      "1 [] [{'text': 'Ранен', 'rounds': 1}] 4 10",
      (flat.returncode, flat.stdout.strip(), flat.stderr.strip()[-200:]))
for module in ("state", "server"):
    done = subprocess.run([sys.executable, "-X", "utf8", "-c", f"import {module}"],
                          cwd=os.path.join(ROOT, "dnd"), capture_output=True, text=True,
                          encoding="utf-8", env=env, timeout=120)
    check(f"плоский запуск {module}.py по-прежнему поднимается", done.returncode == 0,
          done.stderr.strip()[-200:])

print("\n=== F. работа механики через фасад")
check("пределы на месте: 4 записи, 60 знаков, срок по умолчанию 1, потолок срока 10",
      (S.CONDITIONS_LIMIT, S.CONDITION_CHARS, S.CONDITION_DEFAULT_ROUNDS,
       S.CONDITION_ROUNDS_MAX) == (4, 60, 1, 10),
      (S.CONDITIONS_LIMIT, S.CONDITION_CHARS, S.CONDITION_DEFAULT_ROUNDS,
       S.CONDITION_ROUNDS_MAX))
check("строка мигрирует в один бессрочный эффект",
      S.clean_conditions("  Ранен   (стабилизирован) ") ==
      [{"text": "Ранен (стабилизирован)", "rounds": None}])
check("не список и мусор — пусто",
      S.clean_conditions(None) == [] == S.clean_conditions(7) and
      S.clean_conditions([5, None, {"rounds": 3}, {"text": "  "}]) == [])
check("запись-строка внутри списка тоже мигрирует",
      S.clean_conditions(["Слеп"]) == [{"text": "Слеп", "rounds": None}])
check("мусорный срок становится бессрочным, а не исчезает",
      S.clean_conditions([{"text": "Отравлен", "rounds": 0}]) ==
      S.clean_conditions([{"text": "Отравлен", "rounds": -2}]) ==
      S.clean_conditions([{"text": "Отравлен", "rounds": "три"}]) ==
      S.clean_conditions([{"text": "Отравлен", "rounds": None}]) ==
      [{"text": "Отравлен", "rounds": None}])
check("срок выше потолка режется до 10",
      S.clean_conditions([{"text": "Отравлен", "rounds": 50}]) ==
      [{"text": "Отравлен", "rounds": 10}])
check("текст длиннее 60 знаков обрезается",
      len(S.clean_conditions([{"text": "а" * 100, "rounds": 1}])[0]["text"]) ==
      S.CONDITION_CHARS)
check("повтор того же эффекта не копится, а обновляет срок вверх",
      S.clean_conditions([{"text": "Ранен", "rounds": 1}, {"text": "РАНЕН", "rounds": 3}]) ==
      [{"text": "Ранен", "rounds": 3}])
check("бессрочный повтор не возвращает срок",
      S.clean_conditions([{"text": "Ранен", "rounds": None}, {"text": "ранен", "rounds": 9}]) ==
      [{"text": "Ранен", "rounds": None}])
check("четвёртый и дальше вытесняются",
      len(S.clean_conditions([{"text": f"Эффект {i}", "rounds": i} for i in range(9)])) ==
      S.CONDITIONS_LIMIT)
check("лишние поля отбрасываются",
      S.clean_conditions([{"text": "Ранен", "rounds": 1, "junk": True}]) ==
      [{"text": "Ранен", "rounds": 1}])
player = {"name": "Гром"}
check("add_condition создаёт поле и возвращает список",
      S.add_condition(player, "Ранен", 2) == [{"text": "Ранен", "rounds": 2}] and
      player["conditions"] == [{"text": "Ранен", "rounds": 2}])
check("срок по умолчанию — один раунд",
      S.add_condition({"name": "Мира"}, "Отравлен") ==
      [{"text": "Отравлен", "rounds": S.CONDITION_DEFAULT_ROUNDS}])
check("срок выше потолка режется при навешивании",
      S.add_condition({"name": "Мира"}, "Ошеломлён", 99) ==
      [{"text": "Ошеломлён", "rounds": S.CONDITION_ROUNDS_MAX}])
check("ноль и минус — бессрочно: игрок сам снимет",
      S.add_condition({"name": "Мира"}, "Слеп", 0) ==
      [{"text": "Слеп", "rounds": None}])
check("не-карточка не ломается", S.add_condition(None, "Ранен") == [])
check("повтор при навешивании обновляет срок, а не плодит записи",
      S.add_condition({"name": "Гром", "conditions": [{"text": "Ранен", "rounds": 1}]},
                      "Ранен", 4) == [{"text": "Ранен", "rounds": 4}])
fresh = {"name": "Гром", "conditions": [{"text": "Ранен", "rounds": 1},
                                        {"text": "Слеп", "rounds": None},
                                        {"text": "Отравлен", "rounds": 2}]}
expired = S.tick_conditions(fresh)
check("тик снимает истёкшее и возвращает его слова",
      expired == ["Ранен"] and fresh["conditions"] ==
      [{"text": "Слеп", "rounds": None}, {"text": "Отравлен", "rounds": 1}],
      (expired, fresh["conditions"]))
check("бессрочный эффект тиком не снимается никогда",
      S.tick_conditions({"name": "Гром", "conditions": [{"text": "Слеп", "rounds": None}]}) ==
      [])
check("пустая карточка и не-карточка тихо дают пусто",
      S.tick_conditions({"name": "Гром"}) == [] == S.tick_conditions("мусор"))
check("склонение: 1 раунд, 2 раунда, 5 раундов",
      (S.rounds_word(1), S.rounds_word(2), S.rounds_word(5)) ==
      ("1 раунд", "2 раунда", "5 раундов"))
check("склонение: 11 и 12 раундов — родительный",
      (S.rounds_word(11), S.rounds_word(12)) == ("11 раундов", "12 раундов"))
check("склонение: 21 раунд, 101 раунд — исключение работает на десятках",
      (S.rounds_word(21), S.rounds_word(101)) == ("21 раунд", "101 раунд"))
check("отрицательное число берётся по модулю", S.rounds_word(-3) == "3 раунда")
try:
    S.rounds_word(None)
    check("None в склонении падает громко", False, "не упал")
except TypeError:
    check("None в склонении падает громко", True)
check("строка эффектов пуста без эффектов",
      S.conditions_line({"name": "Гром"}) == "" and S.conditions_line(None) == "")
check("строка печатает срок — модель должна видеть, сколько осталось",
      S.conditions_line({"conditions": [{"text": "Ранен", "rounds": 2}]}) == "Ранен (2 раунда)")
check("бессрочный — без срока, несколько — через запятую",
      S.conditions_line({"conditions": [{"text": "Слеп", "rounds": None},
                                        {"text": "Отравлен", "rounds": 5}]}) ==
      "Слеп, Отравлен (5 раундов)")
# ЖИВОЙ ПУТЬ: предмет с kind=light навешивает состояние через use_inventory, который
# теперь живёт в inventory.py и читает обе константы срока из effects.py.
bag, _ = S.apply_items([], [{"add": True, "item": "факел"}])
torch = {"name": "Гром", "inventory": bag}
used = S.use_inventory(torch, "факел")
check("факел из сумки навешивает «горящий факел» на 10 раундов",
      used.get("condition") == "горящий факел" and used.get("rounds") == 10 and
      torch["conditions"] == [{"text": "горящий факел", "rounds": 10}],
      (used, torch.get("conditions")))
check("и тратится из сумки тем же вызовом",
      used.get("spent") is True and used.get("left") == 0, used)
save = {"round": 3, "story": "Отряд в подвале.", "players": {}, "traders": {},
        "knowledge": [], "events": [],
        "players_saved": {"Гром": dict(S.new_player(), conditions=["Ранен", 5, None,
                                                                    {"text": "Отравлен",
                                                                     "rounds": 99}])}}
save["players"] = save.pop("players_saved")
done = S.normalize(dict(save))
check("normalize мигрирует строку и чистит мусор в условиях карточки",
      done["players"]["Гром"]["conditions"] ==
      [{"text": "Ранен", "rounds": None}, {"text": "Отравлен", "rounds": 10}],
      done["players"]["Гром"]["conditions"])
check("normalize дважды даёт то же самое", S.normalize(dict(done)) == done)

print()
if bad:
    print("ПРОВАЛЕНО:")
    for name in bad:
        print("  -", name)
    sys.exit(1)
print(f"этап 42: все проверки прошли ({TMP})")
