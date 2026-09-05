"""Этап 36: каталог предметов вынесен из state.py в dnd/content/items.py.

Требование пользователя дословно: «твоя задача сделать код более чистым и вынести
механики в отдельные файлы и группировать всю игру по папкам… ты берешь строго одну
механику и переносишь её сохраняя логику и работу игры, главная задача чтобы игра не
сломалась и механики продолжили правильно работать как и сейчас, технически это значит
что код игры должен оставаться таким каким он создан».

Перенесена ОДНА механика — каталог предметов: 41 константа, ITEM_CATALOG на 94 записи,
STARTER_ITEMS и 12 читателей уехали в dnd/content/items.py. Вместе с ними опустились
два имени, без которых каталог замкнуть было нельзя: match_item и _match_word легли в
dnd/text.py (это работа со словом, а не с сумкой), а номиналы монет — в dnd/money.py,
потому что цены каталога считаются от них («50 * GOLD»). Всего 62 имени.

Тела не тронуты. Сверка шла ДВУМЯ независимыми способами: ast.dump плюс дословный текст
каждого из 62 имён против прошлого коммита (62 из 62, отличается только путь файла) и
дифференциальный транскрипт на 740 строк — 94 записи каталога, все читатели по всем
ключам, матрица мерки 6×94, слоты, добыча, лавка, миграция сейва — прогнанный на
worktree прошлого коммита и на новом дереве: один sha256, 263963 байта.

Этот набор проверяет то, чего сверка деревьев проверить не может, — устройство переноса.

A. ФАСАД. state.py остался единственной дверью: сервер берёт из него 226 имён двумя
   блоками, prompt зовёт state_module.*, двадцать наборов ходят через S.*. Перенесённые
   имена обязаны быть видны в state и обязаны быть ТЕМ ЖЕ объектом. Для каталога это
   строже, чем для карты: ITEM_CATALOG — общая таблица, и копия означала бы, что правка
   баланса доезжает до одних механик и не доезжает до других.

B. СЛОИ. Зависимости строго вниз: text и money -> content/items -> state. Каталог не
   знает ни про партию, ни про сервер; state зовёт его сверху. Обратный вызов был бы не
   «некрасиво», а неработающий импорт: цикл на уровне модулей.

C. КАТАЛОГ ТОЛЬКО ЧИТАЮТ. Запись в ITEM_CATALOG сделала бы баланс игры зависящим от
   порядка команд в партии, и найти такую правку по поведению почти невозможно — она
   всплывёт через сессию. Проверяется по дереву всего пакета.

D. СТОРОЖА ПОСЛЕ ПЕРЕНОСА. Четыре структурные проверки читали кортеж имён файлов
   («state.py», «server.py», …) и после переезда каталога не покраснели бы, а ОСЛЕПЛИ:
   size_fits, worn_info(SLOT_WEAPON), запись в equipped и литерал dex_max уехали бы из
   области поиска, а «правило» осталось бы проверенным в двух файлах из семнадцати.
   Здесь проверяется, что они смотрят в реестр, и что сам реестр видит новые модули.

E. ДВЕ ВЕТКИ ИМПОРТА. Каждый модуль dnd умеет запускаться и как часть пакета, и прямо из
   каталога dnd. Внутри подпакета плоской ветки не существует вовсе (from content import
   не работает никогда), поэтому у items.py try/except стоит ТОЛЬКО на нижних слоях.
   Проверяется настоящим subprocess: чтением такое не ловится.

F. РАБОТА МЕХАНИКИ. Дымовая проверка через фасад: вещь опознаётся по падежу, надевается,
   даёт КД и урон, тратит заряд, продаётся вчетверо дешевле. Подробные проверки каталога
   остались в stage22, stage24, stage25, stage25b, stage25c и stage30 — они и есть ответ
   на «игра не сломалась», а здесь только то, что фасад ведёт к живому коду.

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
TMP = tempfile.mkdtemp(prefix="dnd_stage36_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import money, state as S, text as words  # noqa: E402
from dnd.content import items as catalog  # noqa: E402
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


MOVED = {
    "dnd/content/items.py": catalog,
    "dnd/money.py": money,
}
# Список переносимых имён из плана этапа: он же был списком для дампа AST. Здесь он
# нужен, чтобы проверить фасад ПОИМЁННО, а не «сколько-нибудь имён видно».
CATALOG_NAMES = """
INVENTORY_LIMIT ITEM_CHARS ITEM_DESC_CHARS VISIBLE_ITEMS_MAX ITEM_USES_MAX
ITEM_TOOL ITEM_HEAL ITEM_CURE ITEM_LIGHT ITEM_THROW ITEM_WEAPON ITEM_ARMOR
ITEM_SHIELD ITEM_AMMO ITEM_VALUABLE ITEM_KINDS
SIZE_SMALL SIZE_MEDIUM SIZE_LARGE SIZES DEFAULT_SIZE _SIZE_SYNONYMS
SLOT_WEAPON SLOT_ARMOR SLOT_SHIELD EQUIP_SLOTS _KIND_SLOTS
TARGET_NONE TARGET_SELF TARGET_UNIT TARGET_CELL
ITEM_THROW_REACH TORCH_ROUNDS AMMO_USES_MAX AMMO_PACK
HEAVY_ARMOR_SPEED_PENALTY SHIELD_AC_BONUS
WORN_SELL_NUMERATOR WORN_SELL_DENOMINATOR
ITEM_CATALOG STARTER_ITEMS
item_info item_kind item_target item_range item_uses_max item_uses_default
item_slot item_size clean_size player_size size_fits item_template
""".split()
MONEY_NAMES = "COPPER SILVER ELECTRUM GOLD PLATINUM MONEY_MAX MONEY_VERSION".split()
WORD_NAMES = ["match_item", "_match_word"]


print("=== A. фасад state.py ведёт к перенесённым модулям")
for path, module in MOVED.items():
    names = top_names(path)
    check(f"{path}: объявления есть", len(names) > 0, len(names))
    # Тот же объект, а не копия: копия означала бы, что правка баланса в каталоге не
    # доезжает до сервера, который берёт имя из state.
    same = [name for name in names
            if hasattr(S, name) and getattr(S, name) is getattr(module, name)]
    check(f"{path}: все имена видны в state тем же объектом",
          len(same) == len(names), sorted(set(names) - set(same)))
check("каталог отдал ровно 53 имени", len(top_names("dnd/content/items.py")) == 53,
      len(top_names("dnd/content/items.py")))
# Одиннадцать, а не семь: этап 36 увёз сюда 7 номиналов, этап 39 добавил 4 читателя суммы
# (clean_money, money_parts, money_line, parse_money). Число считается ПО ФАКТУ обходом
# модуля, поэтому проверка краснеет, когда имя пропадает, и требует явного решения, когда
# прибавляется, — так она и покраснела на этапе 39, что и было её работой.
check("деньги отдали ровно 11 имён: 7 номиналов и 4 читателя суммы",
      len(top_names("dnd/money.py")) == 11, len(top_names("dnd/money.py")))
# Поимённо: список из плана переноса обязан быть видим целиком. Проверка счётом пропустила
# бы подмену одного имени другим.
missing = [name for name in CATALOG_NAMES if not hasattr(S, name)]
check("все 53 имени каталога видны в state", not missing, missing)
elsewhere = [name for name in CATALOG_NAMES
             if getattr(S, name, None) is not getattr(catalog, name, object())]
check("и каждое ведёт в dnd/content/items.py", not elsewhere, elsewhere)
check("номиналы монет видны в state тем же объектом",
      all(getattr(S, name) is getattr(money, name) for name in MONEY_NAMES),
      [name for name in MONEY_NAMES if getattr(S, name) is not getattr(money, name)])
check("наведение по слову видно в state тем же объектом",
      all(getattr(S, name) is getattr(words, name) for name in WORD_NAMES),
      [name for name in WORD_NAMES if getattr(S, name) is not getattr(words, name)])
# Фасад — присваивание, а не второе объявление. Реэкспорт не второй путь, а та же дверь
# под старой вывеской, и SRC.defs обязан считать его нулём.
for name in ("item_info", "item_template", "clean_size", "size_fits", "match_item",
             "_match_word"):
    check(f"«{name}» объявлен в пакете ровно один раз", SRC.defs(name) == 1,
          (SRC.defs(name), SRC.module_of(name)))
check("state.py читателей каталога больше не объявляет",
      not any(node.name in CATALOG_NAMES + WORD_NAMES
              for node in SRC.tree("dnd/state.py").body
              if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))))
check("каталог объявлен в dnd/content/items.py",
      SRC.module_of("ITEM_CATALOG") == "dnd/content/items.py",
      SRC.module_of("ITEM_CATALOG"))
check("номиналы объявлены в dnd/money.py",
      SRC.module_of("GOLD") == "dnd/money.py", SRC.module_of("GOLD"))
check("наведение по слову объявлено в dnd/text.py",
      SRC.module_of("match_item") == "dnd/text.py", SRC.module_of("match_item"))
# Второй каталог означал бы второй прайс-лист: цена торговца и цена продажи разъехались бы
# на первой сделке. Ищем присваивание ITEM_CATALOG где угодно в пакете.
catalog_defs = [module for module, tree in SRC.trees()
                for node in tree.body
                if isinstance(node, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == "ITEM_CATALOG"
                        for t in node.targets)
                and not (isinstance(node.value, ast.Attribute)
                         and node.value.attr == "ITEM_CATALOG")]
check("каталог в пакете один", catalog_defs == ["dnd/content/items.py"], catalog_defs)


print("\n=== B. слои идут строго вниз")


def imports_of(path):
    """Модули dnd, от которых зависит файл. Уровень относительного импорта учитывается:
    у «from ..text import» module равен «text», и без level он выглядел бы плоским."""
    found = set()
    for node in ast.walk(SRC.tree(path)):
        if isinstance(node, ast.ImportFrom):
            found.add(("." * (node.level or 0)) + (node.module or ""))
        elif isinstance(node, ast.Import):
            for alias in node.names:
                found.add(alias.name)
    return found


INSIDE = ("state", "config", "rules", "world", "naming", "hexmap", "places", "dnd",
          "content", "items", "server", "prompt", "parse", "net", "google_backend")
money_imports = imports_of("dnd/money.py")
# ЯВНОЕ множество, а не «нет ничего из INSIDE»: этап 39 привёз в money.py разбор строки
# игрока (parse_money), а он зовёт _yo из dnd/text.py. Слова «text» в INSIDE не было — на
# этапе 36 text.py и был самым низом, — и проверка «ни от чего не зависит» прошла бы,
# ослепнув. Разрешён РОВНО слой буквы, обеими ветками try/except; всё прочее краснеет.
# Стандартная библиотека из сравнения выбрасывается по sys.stdlib_module_names: «re» —
# не слой проекта, и перечислять её именами значило бы держать второй список рядом.
inside_only = {name for name in money_imports
               if name.split(".")[0] not in sys.stdlib_module_names}
check("money.py зависит только от слоя слова",
      inside_only == {".text", "text"}, sorted(money_imports))
check("money.py не зависит ни от одного модуля dnd выше слоя слова",
      not any(name.strip(".").split(".")[0] in INSIDE for name in money_imports),
      sorted(money_imports))
text_imports = imports_of("dnd/text.py")
check("text.py по-прежнему не зависит ни от одного модуля dnd",
      not any(name.strip(".").split(".")[0] in INSIDE for name in text_imports),
      sorted(text_imports))
items_imports = imports_of("dnd/content/items.py")
check("каталог зависит только от нижних слоёв",
      items_imports <= {"..money", "..text", "money", "text"}, sorted(items_imports))
for path in ("dnd/content/items.py", "dnd/money.py", "dnd/content/__init__.py"):
    check(f"{path} не зовёт state обратно",
          not any(name.strip(".") == "state" for name in imports_of(path)),
          sorted(imports_of(path)))
    check(f"{path} не зовёт ни сервер, ни промпт",
          not any(name.strip(".") in ("server", "prompt") for name in imports_of(path)))
# Каталог и карта края — РАЗНЫЕ механики и знать друг друга не должны: иначе перенос
# третьей упёрся бы в цикл, как торговля упиралась в карту внутри state.py.
check("каталог не знает про мир, а мир про каталог",
      not any("world" in name or "places" in name for name in items_imports)
      and not any("content" in name or "items" in name
                  for name in imports_of("dnd/world/places.py")),
      (sorted(items_imports), sorted(imports_of("dnd/world/places.py"))))
# Инвариант 2 не тронут: клиент и журнал не знают про dnd, и новый подпакет ничего в этом
# не меняет. Заодно проверяем словом content — оно короткое и могло бы попасть случайно.
client_source = SRC.source("ui/client.py")
check("клиент не импортирует ни dnd, ни content",
      "import dnd" not in client_source and "from dnd" not in client_source
      and "import content" not in client_source and "from content" not in client_source)
check("журнал не импортирует dnd",
      "import dnd" not in SRC.source("diag.py")
      and "from dnd" not in SRC.source("diag.py"))
# Копия каталога в клиенте была бы второй реализацией правил. Ищем строковые литералы:
# слово «факел» в комментарии — текст для человека, а в коде клиента значило бы знание.
client_literals = {node.value for node in ast.walk(ast.parse(client_source))
                   if isinstance(node, ast.Constant) and isinstance(node.value, str)}
check("копии каталога в клиенте нет", not (client_literals & set(catalog.ITEM_CATALOG)),
      sorted(client_literals & set(catalog.ITEM_CATALOG)))
# Единственная законная копия числа — предел сумки в подписи «занято 3 из 20», и он обязан
# совпадать с каталогом. Разойдись они — игрок увидит «20 из 20» при полной сумке из 25.
client_consts = {}
for node in ast.parse(client_source).body:
    if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
        try:
            client_consts[node.targets[0].id] = ast.literal_eval(node.value)
        except (ValueError, TypeError, SyntaxError):
            continue
check("копия предела сумки в клиенте совпадает с каталогом",
      client_consts.get("INVENTORY_SLOTS") == catalog.INVENTORY_LIMIT,
      (client_consts.get("INVENTORY_SLOTS"), catalog.INVENTORY_LIMIT))
check("и комментарий рядом с ней указывает на новый адрес",
      "dnd/content/items.py:INVENTORY_LIMIT" in client_source)


print("\n=== C. каталог только читают")
# Запись в общую таблицу означала бы, что баланс игры зависит от порядка команд в партии.
# Ищем и присваивание в элемент, и мутирующие методы словаря.
MUTATORS = ("update", "pop", "popitem", "setdefault", "clear")
writes = []
for module, tree in SRC.trees():
    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.AugAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, ast.Subscript) \
                        and isinstance(target.value, ast.Name) \
                        and target.value.id in ("ITEM_CATALOG", "STARTER_ITEMS",
                                                "_SIZE_SYNONYMS", "_KIND_SLOTS"):
                    writes.append(f"{module}:{node.lineno}")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                and node.func.attr in MUTATORS \
                and isinstance(node.func.value, ast.Name) \
                and node.func.value.id in ("ITEM_CATALOG", "STARTER_ITEMS"):
            writes.append(f"{module}:{node.lineno} .{node.func.attr}")
check("в каталог никто не пишет", writes == [], writes)
# Самопроверка: без неё «никто не пишет» может означать «проверка ничего не ищет».
probe = ast.parse('ITEM_CATALOG["меч"] = {}\nITEM_CATALOG.update({})\n')
probe_hits = sum(1 for node in ast.walk(probe)
                 if (isinstance(node, ast.Assign)
                     and isinstance(node.targets[0], ast.Subscript))
                 or (isinstance(node, ast.Call)
                     and isinstance(node.func, ast.Attribute)
                     and node.func.attr in MUTATORS))
check("сама проверка работоспособна", probe_hits == 2, probe_hits)
# Читатели обязаны возвращать КОПИЮ записи, а не саму запись: иначе вызывающий однажды
# допишет в неё поле, и правка уедет в общую таблицу через чёрный ход.
sword = S.item_info("короткий меч")
check("item_info отдаёт копию записи, а не саму запись",
      sword is not catalog.ITEM_CATALOG["короткий меч"])
sword["damage"] = "9d9"
check("и правка копии каталог не портит",
      catalog.ITEM_CATALOG["короткий меч"]["damage"] == "1d6",
      catalog.ITEM_CATALOG["короткий меч"]["damage"])


print("\n=== D. сторожа смотрят в реестр, а не в имена файлов")
# Проверки «путь один» после переезда каталога обязаны продолжать работать. Здесь стоит
# сторож над сторожами: если проверка снова начнёт открывать файл по имени, она не
# заметит следующий перенос — а этот набор заметит.
GUARDS = ("stage22_test.py", "stage25_test.py", "stage25c_test.py", "stage29_test.py")
for name in GUARDS:
    source = SRC.source("tests/" + name)
    check(f"{name} берёт исходники из реестра", "from _sources import SRC" in source)
    check(f"{name} не открывает модули dnd по имени файла",
          'os.path.join(ROOT, "dnd"' not in source)
# И то же самое по существу: правила, которые ослепли бы, дают ожидаемый ответ на новом
# дереве. Мерку проверяет один equip_item, слот оружия — четвёрка боевых функций.
check("мерку проверяет ровно одно место", SRC.callers_of("size_fits") == {"equip_item"},
      sorted(SRC.callers_of("size_fits")))
weapon_readers = set()
for module, tree in SRC.trees():
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for inner in ast.walk(node):
            if isinstance(inner, ast.Call) and isinstance(inner.func, ast.Name) \
                    and inner.func.id == "worn_info" and len(inner.args) >= 2 \
                    and isinstance(inner.args[1], ast.Name) \
                    and inner.args[1].id == "SLOT_WEAPON":
                weapon_readers.add(node.name)
check("слот оружия для боевых чисел читает та же четвёрка",
      weapon_readers == {"attack_weapon", "player_ranged", "weapon_ammo", "attacks_view"},
      sorted(weapon_readers))
check("КД считается в одном месте", SRC.defs("armor_class") == 1, SRC.defs("armor_class"))
# Реестр обязан видеть новые модули: пустая или неполная область поиска означала бы, что
# все проверки выше проходят даром.
listed = set(SRC.files())
walked = {str(p.relative_to(ROOT)).replace(os.sep, "/")
          for p in Path(ROOT, "dnd").rglob("*.py") if "__pycache__" not in p.parts}
check("реестр совпадает с обходом каталога", listed == walked, sorted(listed ^ walked))
for path in ("dnd/content/__init__.py", "dnd/content/items.py", "dnd/money.py"):
    check(f"{path} в области поиска", path in listed)
check("область поиска выросла на новый подпакет", len(listed) >= 17, len(listed))


print("\n=== E. две ветки импорта не разъехались")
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
# У ПОДПАКЕТА плоской ветки не существует: каталога dnd/content на sys.path не бывает
# ни при одном запуске, и «from items import ...» упало бы ModuleNotFoundError. Поэтому
# try/except у items.py стоит только на нижних слоях — это проверяется по дереву.
items_tree = SRC.tree("dnd/content/items.py")
flat_inside = [node.module for node in ast.walk(items_tree)
               if isinstance(node, ast.ImportFrom) and not node.level
               and (node.module or "") not in ("money", "text")]
check("у каталога нет плоских импортов, кроме нижних слоёв", flat_inside == [],
      flat_inside)
# Прямой запуск проверяется НЕ чтением, а запуском: расхождение веток ловится только
# настоящим импортом. Ветку выбирает сам Python по отсутствию пакета.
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
check("каталог на месте целиком", len(S.ITEM_CATALOG) == 94, len(S.ITEM_CATALOG))
check("вещь опознаётся по падежу и регистру",
      S.item_info("Зельем Лечения")["name"] == "зелье лечения",
      S.item_info("Зельем Лечения"))
check("незнакомого предмета в каталоге нет", S.item_info("бластер") is None)
check("вид, цель и дальность читаются из записи",
      (S.item_kind(S.item_info("алхимический огонь")),
       S.item_target(S.item_info("алхимический огонь")),
       S.item_range(S.item_info("алхимический огонь"))) ==
      (S.ITEM_THROW, S.TARGET_UNIT, S.ITEM_THROW_REACH))
check("заряды берутся из записи, а потолок — из вида",
      (S.item_uses_default(S.item_info("зелье лечения")),
       S.item_uses_max(S.item_info("стрелы"))) == (1, S.AMMO_USES_MAX),
      (S.item_uses_default(S.item_info("зелье лечения")),
       S.item_uses_max(S.item_info("стрелы"))))
check("слот определяется видом", (S.item_slot(S.item_info("короткий меч")),
                                  S.item_slot(S.item_info("кожаный доспех")),
                                  S.item_slot(S.item_info("верёвка")))
      == (S.SLOT_WEAPON, S.SLOT_ARMOR, ""))
check("мерка приводится к слову таблицы",
      (S.clean_size("великан"), S.clean_size("гном"), S.clean_size("чушь"))
      == (S.SIZE_LARGE, S.SIZE_SMALL, S.DEFAULT_SIZE),
      (S.clean_size("великан"), S.clean_size("гном"), S.clean_size("чушь")))
hero = S.new_player()
hero["stats"] = {"СИЛ": 12, "ЛОВ": 12, "ТЕЛ": 12, "ИНТ": 12, "МДР": 12, "ХАР": 12}
hero["inventory"] = [S.item_template("короткий меч"), S.item_template("кожаный доспех"),
                     S.item_template("зелье лечения")]
check("запись сумки собирается каталогом",
      hero["inventory"][2] == {"name": "зелье лечения", "uses": 1, "damaged": False},
      hero["inventory"][2])
check("оружие надевается", S.equip_item(hero, "короткий меч")["ok"])
check("доспех надевается", S.equip_item(hero, "кожаный доспех")["ok"])
check("КД считается по надетому доспеху", S.armor_class(hero) == 12, S.armor_class(hero))
check("формула урона берётся из надетого оружия",
      S.unit_damage_formula(hero) == "1d6", S.unit_damage_formula(hero))
check("а кулаком — своя, не оружейная",
      S.unit_damage_formula(hero, unarmed=True) != "1d6",
      S.unit_damage_formula(hero, unarmed=True))
hero["hp"] = 4
used = S.use_inventory(hero, "зельем лечения")
check("зелье применилось и подняло ХП", used["ok"] and hero["hp"] > 4,
      (used.get("reason"), hero["hp"]))
check("и заряд ушёл вместе с предметом",
      all(entry["name"] != "зелье лечения" for entry in hero["inventory"]),
      hero["inventory"])
check("рассказчику видна верёвка, но не зелье",
      S.item_visible("верёвка") and not S.item_visible("зелье лечения"))
check("цена продажи вдвое ниже книжной, а порченого — вчетверо",
      (S.sell_price("кинжал"), S.sell_price("кинжал", True)) == (100, 50),
      (S.sell_price("кинжал"), S.sell_price("кинжал", True)))
check("цены каталога считаются от номиналов монет",
      S.ITEM_CATALOG["зелье лечения"]["price"] == 50 * money.GOLD,
      S.ITEM_CATALOG["зелье лечения"]["price"])
check("наведение по слову находит вещь в сумке падежом",
      S.match_item("зельем лечения", ["зелье лечения", "короткий меч"]) == 0,
      S.match_item("зельем лечения", ["зелье лечения", "короткий меч"]))
check("и началом названия, когда кандидат один",
      S.match_item("зелье", ["зелье лечения", "короткий меч"]) == 0,
      S.match_item("зелье", ["зелье лечения", "короткий меч"]))
check("а на двух зельях отказывает, а не угадывает",
      S.match_item("зелье", ["зелье лечения", "зелье силы"]) is None,
      S.match_item("зелье", ["зелье лечения", "зелье силы"]))
check("и не путает меч с мехом",
      S.match_item("мех", ["короткий меч"]) is None,
      S.match_item("мех", ["короткий меч"]))
check("стартовый набор берётся из каталога",
      all(S.item_info(name) for name in S.STARTER_ITEMS), S.STARTER_ITEMS)

print()
if bad:
    print(f"ЭТАП 36: ПРОВАЛОВ {len(bad)}")
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print(f"этап 36: все проверки прошли ({TMP})")
