"""Этап 38: книга заклинаний и манна вынесены из state.py в пакет dnd/content/spells.

Требование пользователя дословно: «ты берешь строго одну механику и переносишь её сохраняя
логику и работу игры, главная задача чтобы игра не сломалась и механики продолжили
правильно работать как и сейчас, технически это значит что код игры должен оставаться
таким каким он создан». Про этот перенос отдельно: «давай книгу заклинаний, желательно
чтобы у неё был еще пакет в котором будут храниться заклинания, чтобы их удобно было
исправлять и дорабатывать».

Перенесено 21 имя. Пакет, а не один модуль, — по просьбе выше:
* dnd/content/spells/book.py    — FIREBALL_RADIUS, SPELLBOOK (четыре записи и описание полей);
* dnd/content/spells/mana.py    — CASTER_SLOTS, CIRCLE_COST, MAX_LEVEL,
                                  MANA_REGEN_PER_ROUND, mana_max_for_level, clean_mana,
                                  regen_mana;
* dnd/content/spells/reading.py — одиннадцать читателей: match_spell, spell_info,
                                  spell_target, spell_range, spell_radius,
                                  spell_friendly_fire, spell_save_stat,
                                  circle_unlock_level, spell_circle_cost, spellbook_view,
                                  can_cast;
* dnd/rules.py                  — BATTLE_FIXED_SIZE (размер поля боя: клетка нужна и
                                  радиусу заклинания, и построению карты).

Тела не тронуты, и это доказано тремя способами, ни один из которых не заменяет другой:
дамп ast.dump плюс дословный текст каждого из 21 имени против прошлого коммита (21 из 21);
сверка ВСЕГО ОСТАВШЕГОСЯ в state.py (330 объявлений против 309: уехало ровно 21, появилось
0, изменилось 0); дифференциальный транскрипт механики на 748 строк — 69326 байт, один
sha256 на прошлом коммите и на новом дереве.

Этот набор проверяет то, чего сверка деревьев проверить не может — устройство переноса.

A. ФАСАД. state.py остаётся единственной дверью: сервер берёт из него 226 имён, тесты
   ходят через S.*. Перенесённые имена обязаны быть видны в state и обязаны быть ТЕМ ЖЕ
   объектом, иначе правка баланса заклинания доедет до одних механик и не доедет до других.

B. СЛОИ ВНУТРИ ПАКЕТА. mana не знает ни одной записи книги, book стоит на каталоге
   предметов (слова TARGET_*), reading — на обоих плюс правила 5e. Наверх, к состоянию,
   не смотрит никто. Соседи внутри подпакета зовутся строго относительно: плоского
   варианта у подпакета не существует ни при одном запуске (урок этапа 35).

C. КНИГУ ТОЛЬКО ЧИТАЮТ. Ни одна строка пакета не правит SPELLBOOK, CASTER_SLOTS и
   CIRCLE_COST. Пополнять книгу — дело правки файла, а не кода: иначе «удобно исправлять»
   превратилось бы в «кто-то дописал заклинание на ходу и оно исчезло с перезапуском».

D. ГРАНИЦА. cast_spell и sync_derived этапом 56 уехали в dnd/character.py: они правят
   карточку, но не корневой сейв. roll_damage, area_cells и add_condition ранее получили
   свои домены. Отдельно проверяется ловушка: spell_save_dc объявлен ДВАЖДЫ
   (арифметика в rules.py, обёртка про класс в character.py) — так было и до переноса.

E. ДВЕ ВЕТКИ ИМПОРТА. Пакет лежит на два уровня глубже state.py, поэтому нижние слои он
   зовёт через «from ... import rules». Работоспособность плоского запуска проверяется
   настоящим subprocess, а не чтением: ветку выбирает сам Python.

F. РАБОТА МЕХАНИКИ через фасад: пул по уровню, цена круга, отсечение по уровню, наведение,
   отказы без списания манны, витрина, применение с броском урона.

Ни одного сетевого запроса и ни одного окна Tk.
"""
import ast
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
TMP = tempfile.mkdtemp(prefix="dnd_stage38_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import rules as Ru, state as S  # noqa: E402
from dnd.content.spells import book, mana, reading  # noqa: E402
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


MANA_NAMES = ["CASTER_SLOTS", "SLOT_MANA_VALUE", "CIRCLE_COST", "MAX_LEVEL", "MANA_REGEN_PER_ROUND",
              "mana_max_for_level", "clean_mana", "regen_mana"]
BOOK_NAMES = ["FIREBALL_RADIUS", "SPELLBOOK"]
READING_NAMES = ["match_spell", "spell_info", "spell_target", "spell_range", "spell_radius",
                 "spell_friendly_fire", "spell_save_stat", "circle_unlock_level",
                 "spell_circle_cost", "spellbook_view", "can_cast"]
MOVED = {
    "dnd/content/spells/mana.py": (mana, MANA_NAMES),
    "dnd/content/spells/book.py": (book, BOOK_NAMES),
    "dnd/content/spells/reading.py": (reading, READING_NAMES),
}
# Карточная композиция этапом 56 уехала в dnd/character.py. add_condition тут
# нет не случайно: этап 42 увёз его в dnd/effects.py вместе с остальными правилами записи
# эффектов, и проверка ниже подтверждает новый дом, а не молчит о нём. roll_damage
# уехал этапом 47 в dnd/battle/stats.py — сторож формы переведён на новый дом
# по уроку MEASUREMENTS 5.1.
MOVED_TO_CHARACTER = ["cast_spell", "sync_derived"]
# Площадь и действия (area_cells, units_in_area, action_budget) и витрина атак
# (attacks_view) уехали этапом 51 в dnd/battle/combat.py — слой применения боя
# к карте; сторож формы переведён на новый дом по уроку MEASUREMENTS 5.1.
MOVED_TO_COMBAT = ["area_cells", "units_in_area", "action_budget", "attacks_view"]


print("=== A. фасад state.py ведёт к пакету заклинаний")
moved_names = []
for path, (module, expected) in MOVED.items():
    names = top_names(path)
    moved_names += names
    check(f"{path}: состав совпал поимённо", names == expected, names)
    # Тот же объект, а не копия: копия означала бы, что правка записи в книге не доезжает
    # до сервера, который берёт имя из state.
    same = [name for name in names
            if hasattr(S, name) and getattr(S, name) is getattr(module, name)]
    check(f"{path}: все имена видны в state тем же объектом",
          len(same) == len(names), sorted(set(names) - set(same)))
check("перенесено 21 имя в пакет", len(moved_names) == 21, len(moved_names))
# Двадцать первое имя уехало не в пакет, а в правила: размер поля боя — единица измерения
# для клетки, и радиусу заклинания он нужен так же, как построению карты.
check("размер поля боя лежит в правилах и виден через фасад",
      S.BATTLE_FIXED_SIZE is Ru.BATTLE_FIXED_SIZE and Ru.BATTLE_FIXED_SIZE == 15,
      Ru.BATTLE_FIXED_SIZE)
check("правила размер поля объявляют, а состояние — нет",
      SRC.module_of("BATTLE_FIXED_SIZE") == "dnd/rules.py",
      SRC.module_of("BATTLE_FIXED_SIZE"))
# Фасад — присваивание, а не второе объявление: реэкспорт обязан считаться нулём.
for name in ("regen_mana", "spellbook_view", "can_cast", "match_spell", "spell_info"):
    check(f"«{name}» объявлен в пакете ровно один раз", SRC.defs(name) == 1,
          (SRC.defs(name), SRC.module_of(name)))
check("state.py перенесённых функций больше не объявляет",
      not any(node.name in moved_names
              for node in SRC.tree("dnd/state.py").body
              if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))))
twice = sorted(name for name in set(moved_names) if SRC.defs(name) > 1)
check("двойных объявлений среди перенесённых нет", not twice, twice)
for name, home in (("SPELLBOOK", "dnd/content/spells/book.py"),
                   ("CASTER_SLOTS", "dnd/content/spells/mana.py"),
                   ("spellbook_view", "dnd/content/spells/reading.py")):
    check(f"«{name}» живёт в {home}", SRC.module_of(name) == home, SRC.module_of(name))
# Порядок внутри фасада: MAX_LEVEL считается на импорте от CASTER_SLOTS, и normalize
# читает его же. Проверяем, что обе таблицы уехали вместе, иначе одна половина правила
# осталась бы наверху.
check("пул и цена круга уехали одним куском",
      S.MAX_LEVEL == max(mana.CASTER_SLOTS) and S.CIRCLE_COST is mana.CIRCLE_COST,
      (S.MAX_LEVEL, len(mana.CIRCLE_COST)))


print("\n=== B. слои внутри пакета идут строго вниз")


def imports_of(path):
    """Модули, от которых зависит файл. Уровень относительного импорта учитывается:
    у «from ... import rules» module пуст, и без level импорт выглядел бы плоским."""
    found = set()
    for node in ast.walk(SRC.tree(path)):
        if isinstance(node, ast.ImportFrom):
            found.add(("." * (node.level or 0)) + (node.module or ""))
        elif isinstance(node, ast.Import):
            for alias in node.names:
                found.add(alias.name)
    return found


mana_imports = imports_of("dnd/content/spells/mana.py")
check("mana не зависит ни от одного модуля dnd", not mana_imports, sorted(mana_imports))
book_imports = imports_of("dnd/content/spells/book.py")
check("book знает только каталог предметов", book_imports == {"..items"}, sorted(book_imports))
check("book не знает ни чтения, ни манны",
      not any("reading" in name or "mana" in name for name in book_imports),
      sorted(book_imports))
reading_imports = imports_of("dnd/content/spells/reading.py")
check("reading зовёт соседей строго относительно",
      {".book", ".mana", "..items"} <= reading_imports, sorted(reading_imports))
# Плоского варианта у подпакета не существует ни при одном запуске (урок этапа 35:
# «from сосед import ...» внутри пакета даёт ModuleNotFoundError всегда).
check("плоских импортов соседей у пакета нет",
      not ({"book", "mana", "items"} & reading_imports), sorted(reading_imports))
# Через try/except законны ТОЛЬКО нижние слои, у которых своих зависимостей внутри dnd нет.
check("нижние слои взяты обеими ветками",
      {"...rules", "...text", "rules", "text"} <= reading_imports, sorted(reading_imports))
for path in MOVED:
    check(f"{path} не зовёт state обратно",
          not any(name.strip(".") in ("state", "server", "prompt") for name in imports_of(path)),
          sorted(imports_of(path)))
check("правила по-прежнему ни от чего в dnd не зависят",
      not any(name.strip(".").split(".")[0] in ("state", "config", "text", "money", "content",
                                                "world", "dnd")
              for name in imports_of("dnd/rules.py")),
      sorted(imports_of("dnd/rules.py")))
# Инвариант 2: клиент считает доступность заклинания по готовой витрине, а книги не знает.
client_source = SRC.source("ui/client.py")
check("клиент не импортирует dnd", "import dnd" not in client_source
      and "from dnd" not in client_source)
for token in ("SPELLBOOK", "CIRCLE_COST", "CASTER_SLOTS", "circle_unlock_level"):
    check(f"копии «{token}» в клиенте нет", token not in client_source)


print("\n=== C. книгу и таблицы только читают")
writers = []
for module, tree in SRC.trees():
    for node in ast.walk(tree):
        target = None
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
        elif isinstance(node, (ast.AugAssign, ast.AnnAssign)):
            target = node.target
        if isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name) \
                and target.value.id in ("SPELLBOOK", "CASTER_SLOTS", "CIRCLE_COST"):
            writers.append(f"{module}:{node.lineno}")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                and isinstance(node.func.value, ast.Name) \
                and node.func.value.id in ("SPELLBOOK", "CASTER_SLOTS") \
                and node.func.attr in ("update", "pop", "popitem", "setdefault", "clear"):
            writers.append(f"{module}:{node.lineno} {node.func.attr}")
check("книгу и таблицы никто не правит на ходу", writers == [], writers)
probe = ast.parse('def f():\n SPELLBOOK["Свет"] = 1\n SPELLBOOK.update({})\n')
probe_hits = sum(1 for node in ast.walk(probe)
                 if (isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Subscript))
                 or (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                     and node.func.attr == "update"))
check("сторож правки книги умеет ловить (самопроверка)", probe_hits == 2, probe_hits)
# Ответ читателя — копия записи: правка ответа книгу не портит.
answer = S.spell_info("Огненный шар")
answer["damage"] = "1d1"
check("ответ читателя — копия, книга не пострадала",
      book.SPELLBOOK["Огненный шар"]["damage"] == "8d6",
      book.SPELLBOOK["Огненный шар"]["damage"])
# Каждое заклинание книги наводится словом каталога предметов: второго набора слов нет.
targets = {S.spell_target(S.spell_info(name)) for name in book.SPELLBOOK}
check("все цели книги — слова каталога предметов",
      targets <= {S.TARGET_NONE, S.TARGET_SELF, S.TARGET_UNIT, S.TARGET_CELL},
      sorted(targets))


print("\n=== D. граница механики: что осталось в состоянии")
for name in MOVED_TO_CHARACTER:
    check(f"«{name}» живёт в dnd/character.py (перенос этапа 56)",
          SRC.module_of(name) == "dnd/character.py",
          SRC.module_of(name))
for name in MOVED_TO_COMBAT:
    check(f"«{name}» живёт в dnd/battle/combat.py (перенос этапа 51)",
          SRC.module_of(name) == "dnd/battle/combat.py", SRC.module_of(name))
# Этап 47: roll_damage переехал в dnd/battle/stats.py вместе с боевыми числами юнита.
check("roll_damage живёт в dnd/battle/stats.py (перенос этапа 47)",
      SRC.module_of("roll_damage") == "dnd/battle/stats.py", SRC.module_of("roll_damage"))
# Этап 42: add_condition переехал в dnd/effects.py. Сторож, державшийся за старый адрес,
# охранял форму записи, а не правило (урок MEASUREMENTS 5.1): переведён на новый дом.
check("add_condition живёт в dnd/effects.py (перенос этапа 42)",
      SRC.module_of("add_condition") == "dnd/effects.py", SRC.module_of("add_condition"))
# Этап 44: suggest_grid переехал в dnd/battle/field.py — тот же случай, что и add_condition.
check("suggest_grid живёт в dnd/battle/field.py (перенос этапа 44)",
      SRC.module_of("suggest_grid") == "dnd/battle/field.py", SRC.module_of("suggest_grid"))
# cast_spell правит карточку в её композиционном слое.
casting = SRC.calls_in("cast_spell")
check("применение зовёт проверку права, бросок урона и состояние",
      {"can_cast", "roll_damage", "add_condition"} <= casting,
      sorted(casting & {"can_cast", "roll_damage", "add_condition"}))
check("проверка права ничего не бросает и состояний не вешает",
      not ({"roll_damage", "add_condition"} & SRC.calls_in("can_cast")),
      sorted(SRC.calls_in("can_cast")))
# Ловушка, которая была здесь до переноса и осталась: spell_save_dc объявлен ДВАЖДЫ.
check("spell_save_dc так и объявлен дважды: арифметика и обёртка",
      SRC.defs("spell_save_dc") == 2, SRC.defs("spell_save_dc"))
character_own = {node.name for node in SRC.tree("dnd/character.py").body
              if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
rules_own = {node.name for node in SRC.tree("dnd/rules.py").body
             if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
check("одна половина в character, другая в правилах",
      "spell_save_dc" in character_own and "spell_save_dc" in rules_own)
# Сборка карточки живёт наверху: она пишет mana_max, spell_stat и список заклинаний.
check("карточку собирает character, а пул считает пакет",
      "mana_max_for_level" in SRC.calls_in("sync_derived")
      and "clean_mana" in SRC.calls_in("sync_derived"),
      sorted(SRC.calls_in("sync_derived")))


print("\n=== E. реестр и две ветки импорта")
listed = set(SRC.files())
# Обход собран заново другим средством (pathlib), чтобы ошибка реестра не подтверждала
# сама себя.
walked = {str(p.relative_to(ROOT)).replace(os.sep, "/")
          for p in Path(ROOT, "dnd").rglob("*.py") if "__pycache__" not in p.parts}
check("реестр совпадает с обходом каталога", listed == walked, sorted(listed ^ walked))
for path in list(MOVED) + ["dnd/content/spells/__init__.py"]:
    check(f"{path} в области поиска", path in listed)
check("область поиска не пуста", len(listed) >= 22, len(listed))
server_tree = SRC.tree("dnd/server.py")
rel, flat = set(), set()
for node in ast.walk(server_tree):
    if not isinstance(node, ast.ImportFrom) or node.module != "state":
        continue
    (rel if node.level else flat).add(len(node.names))
    for alias in node.names:
        (rel if node.level else flat).add(alias.name)
check("у сервера есть оба блока импорта state", rel and flat, (len(rel), len(flat)))
check("множества имён двух блоков совпадают", rel == flat, sorted(rel ^ flat))
# Прямой запуск из каталога dnd проверяется ЗАПУСКОМ: расхождение веток ловится только
# настоящим импортом, а пакет заклинаний лежит на два уровня глубже, чем dnd/world.
env = dict(os.environ)
env["PYTHONIOENCODING"] = "utf-8"
env["DND_SAVE"] = os.path.join(TMP, "flat.json")
for module in ("state", "server"):
    proc = subprocess.run([sys.executable, "-X", "utf8", "-c", f"import {module}"],
                          cwd=os.path.join(ROOT, "dnd"), env=env,
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=120)
    check(f"плоский запуск {module}.py из каталога dnd работает",
          proc.returncode == 0, (proc.stderr or "").strip()[-300:])


print("\n=== F. механика работает через фасад")
check("пул манны считается по книжной конверсии",
      [S.mana_max_for_level(level) for level in (1, 2, 3, 4, 5)] == [2, 3, 8, 10, 18],
      [S.mana_max_for_level(level) for level in (1, 2, 3, 4, 5)])
check("выше предельного уровня пул не растёт",
      S.mana_max_for_level(99) == S.mana_max_for_level(S.MAX_LEVEL) == 78,
      S.mana_max_for_level(99))
# 78 — это десятый уровень, (4,3,3,3,2) по ценам (1,2,4,8,16). Девятый даёт 62, и именно
# его меряет stage17_test: здесь проверяется, что выше таблицы пул не растёт, а не число.
check("мусор в манне честно становится нулём",
      (S.clean_mana(-5), S.clean_mana(None), S.clean_mana(True), S.clean_mana("3")) == (0, 0, 0, 0))
check("цена круга — степень двойки, нулевой круг бесплатен",
      [S.spell_circle_cost(circle) for circle in (0, 1, 2, 3)] == [0, 2, 2, 4],
      [S.spell_circle_cost(circle) for circle in (0, 1, 2, 3)])
check("круги открываются по уровню, неизвестный круг — недостижим",
      (S.circle_unlock_level(0), S.circle_unlock_level(3), S.circle_unlock_level(9)) == (1, 5, 99),
      (S.circle_unlock_level(0), S.circle_unlock_level(3), S.circle_unlock_level(9)))
mage = dict(S.new_player(), class_name="волшебник", level=1)
mage["stats"] = {code: 12 for code in Ru.STAT_CODES}
S.sync_derived(mage, refill=True)
check("волшебник получил книгу, пул и характеристику заклинаний",
      mage["spells"] == ["Свет", "Мистический снаряд", "Щит"]
      and (mage["mana"], mage["mana_max"]) == (3, 3) and mage["spell_stat"] == "ИНТ",
      (mage["spells"], mage["mana"], mage["mana_max"], mage["spell_stat"]))
info, deny = S.can_cast(mage, "Свет")
check("нулевой круг доступен с первого уровня", info and deny is None, deny)
info, deny = S.can_cast(mage, "Огненный шар")
check("незнакомое заклинание — «ты такого не знаешь», а не «неверная цель»",
      info is None and deny and deny["reason"] == "no_spell", deny)
mage["mana"] = 0
info, deny = S.can_cast(mage, "Мистический снаряд")
check("без манны отказ по манне, а не по кругу",
      deny and deny["reason"] == "no_mana", deny)
check("отказ манну не тронул", mage["mana"] == 0, mage["mana"])
mage["mana"] = 3
picked, rest = S.match_spell(mage, "Мистический снаряд гоблин")
check("название отделяется от цели по книге игрока",
      picked and picked["name"] == "Мистический снаряд" and rest == "гоблин", (picked, rest))
check("чужого заклинания в своей книге не находится",
      S.match_spell(mage, "Огненный шар [7,7]") == (None, ""))
result = S.cast_spell(mage, "Мистический снаряд", 1, lambda sides: sides)
check("применение списало манну ровно по кругу",
      result["ok"] and result["cost"] == 2 and result["mana_left"] == 1 == mage["mana"],
      (result["cost"], result["mana_left"], mage["mana"]))
check("урон бросил код, а не модель",
      (result["damage"], result["damage_formula"], result["damage_kind"])
      == (12, "3d4", "силовой"), (result["damage"], result["damage_dice"]))
check("в результат уехало наведение, чтобы сервер не спрашивал книгу второй раз",
      (result["target"], result["range"], result["radius"], result["friendly_fire"])
      == (S.TARGET_UNIT, Ru.SPELL_REACH, 0, False),
      (result["target"], result["range"], result["radius"]))
mage["mana"] = 2
shield = S.cast_spell(mage, "Щит", 2, lambda sides: sides)
check("щит вешает состояние на один раунд",
      shield.get("shield") and any("щит" in str(item.get("text", "")).lower()
                                   for item in mage["conditions"]),
      mage["conditions"])
spent = mage["mana"]
check("автоматического возврата манны за раунд больше нет",
      S.regen_mana(mage) == 0 and mage["mana"] == spent
      and S.regen_mana(dict(mage, mana=mage["mana_max"])) == 0,
      (spent, mage["mana"]))
mage9 = dict(S.new_player(), class_name="волшебник", level=9)
mage9["stats"] = {code: 12 for code in Ru.STAT_CODES}
S.sync_derived(mage9, refill=True)
mage9["spells"] = list(book.SPELLBOOK)
view = S.spellbook_view(mage9)
check("витрина показывает всю книгу девятому уровню и считает цены",
      [(row["name"], row["circle"], row["cost"]) for row in view]
      == [("Свет", 0, 0), ("Маскировка", 1, 2),
          ("Мистический снаряд", 1, 2), ("Обнаружение магии", 1, 2),
          ("Опознание", 1, 2), ("Понимание языков", 1, 2),
          ("Щит", 1, 2), ("Огненный шар", 3, 4)],
      [(row["name"], row["cost"]) for row in view])
fireball = next(row for row in view if row["name"] == "Огненный шар")
check("площадь шара книжная и режется размером поля",
      fireball["radius"] == S.FIREBALL_RADIUS == 4 <= S.BATTLE_FIXED_SIZE
      and fireball["friendly_fire"] is True, fireball)
low = S.spellbook_view(dict(mage, spells=list(book.SPELLBOOK)))
check("первому уровню третий круг не показывается",
      [row["name"] for row in low]
      == ["Свет", "Маскировка", "Мистический снаряд", "Обнаружение магии",
          "Опознание", "Понимание языков", "Щит"],
      [row["name"] for row in low])
check("спасбросок шара берётся из записи, у снаряда его нет",
      (S.spell_save_stat(S.spell_info("Огненный шар")),
       S.spell_save_stat(S.spell_info("Мистический снаряд"))) == ("ЛОВ", ""))

print()
if bad:
    print(f"ЭТАП 38: ПРОВАЛОВ {len(bad)}")
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print(f"этап 38: все проверки прошли ({TMP})")
