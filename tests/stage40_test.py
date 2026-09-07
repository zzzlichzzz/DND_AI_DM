"""Этап 40: торговля вынесена из state.py в dnd/trade.py.

Требование пользователя дословно: «ты берешь строго одну механику и переносишь её сохраняя
логику и работу игры, главная задача чтобы игра не сломалась и механики продолжили
правильно работать как и сейчас, технически это значит что код игры должен оставаться
таким каким он создан». Про раскладку отдельно: «если файл в будущем не вырастет до 3-х
тыс строк, то можно оставить в одном trade.py… файл вряд ли будет часто редактироваться».

Перенесено 49 имён — 32 таблицы и константы плюс 17 функций — целиком в dnd/trade.py:
ключ лавки, три ремесла с синонимами, ядро и пул полок, размер поселения и ёмкость
витрины, склад с ценами и выкупом, раскладка полки по сиду, завоз по времени, реестр
лавок города и поиск лавки по месту сцены.

ПОЧЕМУ МОДУЛЬ ВЕРХНЕГО УРОВНЯ, А НЕ ВНУТРИ content — это главное, что проверяет раздел B.
Торговля стоит на ДВУХ справочниках сразу: цены и ключи вещей из dnd/content/items.py,
город и место из dnd/world/naming.py. Положи её в content — появился бы боковой импорт
content → world, которого в проекте нет (это проверяет stage36_test: «каталог не знает про
мир, а мир про каталог»); положи в world — тот же импорт в обратную сторону. Значит дом
торговли слоем ВЫШЕ обоих справочников, рядом со state.py, и путь у неё ровно один: вниз.

ГРАНИЦА. Уехало всё, что отвечает «какая это лавка», «что у неё на полке» и «сколько это
стоит». Остались в state.py: grant_gold, spend_gold, split_gold (правят поле gold живой
карточки), apply_items и clean_inventory (сумка игрока), normalize (сборка сейва целиком).
Та же граница, что у книги заклинаний: справочник отвечает, состояние меняет. Формулировки
отказов тоже не уехали: код отказа — слово (TRADE_NO_MONEY), фразу собирает сервер.

Дословность тел доказана ВНЕ этого набора тремя способами (дамп AST против прошлого
коммита, сверка всего оставшегося в state.py, дифференциальный транскрипт с одним sha256
на обоих деревьях). Здесь проверяется то, чего сверка деревьев проверить не может, —
устройство переноса и работа механики через фасад.

A. ФАСАД. state.py остаётся единственной дверью: сервер берёт из него 226 имён, тесты
   ходят через S.*. Все 49 имён обязаны быть видны в state и обязаны быть ТЕМ ЖЕ
   объектом: копия означала бы, что правка потолка витрины доехала до одних механик и не
   доехала до других.

B. СЛОЙ. Зависимости trade.py идут строго вниз и ровно к четырём модулям: каталог
   предметов, деньги, слово, имя места. Наверх (state, server, prompt, parse, rules) не
   смотрит ни одна строка, и ни один модуль СПРАВОЧНИКОВ не смотрит на торговлю — иначе
   слой бы замкнулся.

C. ЕДИНСТВЕННЫЙ ПУТЬ. Склад лавки пишут ровно две функции — add_stock и take_stock, и обе
   в dnd/trade.py. Полка раскладывается одним stock_trade, и сервер зовёт его из одного
   места (open_trader). Второй путь означал бы два закона у одной витрины.

D. ГРАНИЦА МЕХАНИКИ. В dnd/trade.py нет ни одной записи в gold, inventory, equipped, hp,
   mana и conditions и ни одного вызова кошелька и сумки. Меняется только СКЛАД ЛАВКИ —
   запись реестра, а не персонаж.

E. ДВЕ ВЕТКИ ИМПОРТА. trade.py лежит рядом со state.py, поэтому у него законна ветка
   try/except с плоскими путями. Проверяется настоящим subprocess: ветку выбирает сам
   Python, чтением такое не ловится (урок этапа 35).

F. РАБОТА МЕХАНИКИ через фасад: ключ лавки, чистка склада и записи, ремесло по слову,
   размер поселения с его капканом («город» внутри «городка»), реестр и поиск лавки по
   месту сцены, цены и выкуп, снятие и добавление с потолками, раскладка полки по сиду,
   завоз по времени и сделка целиком вместе с кошельком, который остался в state.py.

Ни одного сетевого запроса и ни одного окна Tk.
"""
import ast
import os
import random
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
TMP = tempfile.mkdtemp(prefix="dnd_stage40_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import state as S, trade  # noqa: E402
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
    у «from .money import» module равен «money», и без level импорт выглядел бы плоским.

    «from . import state» имени модуля в module не держит вовсе — оно лежит в списке
    имён. Без разбора этой формы такая зависимость выглядит просто точкой, и проверка
    «наверх не смотрит никто» пропустила бы её молча (проба на отказ это и показала)."""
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


# Порядок здесь тот же, что в файле: сперва слова и таблицы, потом склад, потом реестр.
# Список сверяется с фактическим составом модуля — расхождение краснеет и требует
# решения, а не подгоняется под факт (правило «считать по факту», MEASUREMENTS 5.2).
MOVED_CONSTS = ["TRADERS_LIMIT", "TRADERS_IN_PROMPT", "TRADER_NAME_CHARS",
                "TRADER_PERSONA_CHARS", "TRADER_STOCK_MAX", "TRADER_COUNT_MAX",
                "SELL_NUMERATOR", "SELL_DENOMINATOR", "RESTOCK_ROUNDS",
                "RESTOCK_ITEMS_MAX", "RESTOCK_COUNT_MAX", "TRADE_NO_TRADER",
                "TRADE_NO_ITEM", "TRADE_OUT_OF_STOCK", "TRADE_NO_MONEY", "TRADE_BAG_FULL",
                "TRADE_NOT_BUYING", "TRADE_GENERAL", "TRADE_SMITH", "TRADE_JEWELER",
                "TRADES", "DEFAULT_TRADE", "_TRADE_SYNONYMS", "TRADE_STOCK", "TRADE_EXTRA",
                "TOWN_VILLAGE", "TOWN_TOWN", "TOWN_CITY", "TOWNS", "DEFAULT_TOWN",
                "_TOWN_SYNONYMS", "TOWN_STOCK"]
MOVED_FUNCS = ["town_size", "town_stock_limit", "trader_key", "clean_stock", "trader_trade",
               "trade_named", "clean_trader", "clean_traders", "traders_in", "find_trader",
               "trader_price", "stock_line", "sell_price", "take_stock", "add_stock",
               "stock_trade", "restock_trader"]
MOVED = MOVED_CONSTS + MOVED_FUNCS
# Осталось в state.py: всё, что правит КАРТОЧКУ, плюс сборка сейва целиком.
# clean_inventory уехал этапом 46 в dnd/gear.py (сумка и надетое) — сторож формы
# переведён на новый дом по уроку MEASUREMENTS 5.1, а не выключен.
STAYED = ["normalize"]
WALLET_MOVED = ["grant_gold", "spend_gold", "split_gold"]
INVENTORY_MOVED = ["apply_items"]


print("=== A. фасад state.py ведёт в dnd/trade.py")
names = top_names("dnd/trade.py")
check("состав trade.py совпал поимённо и по порядку", names == MOVED, names)
check("перенесено ровно 49 имён: 32 таблицы и 17 функций",
      (len(MOVED), len(MOVED_CONSTS), len(MOVED_FUNCS)) == (49, 32, 17), len(names))
# Тот же объект, а не копия: копия означала бы, что правка таблицы товаров не доезжает
# до сервера, который берёт имя из state.
same = [name for name in names
        if hasattr(S, name) and getattr(S, name) is getattr(trade, name)]
check("все имена trade.py видны в state тем же объектом",
      len(same) == len(names), sorted(set(names) - set(same)))
# Фасад — присваивание, а не второе объявление: реэкспорт обязан считаться нулём.
for name in MOVED_FUNCS:
    check(f"«{name}» объявлен в пакете ровно один раз", SRC.defs(name) == 1,
          (SRC.defs(name), SRC.module_of(name)))
for name in MOVED:
    check(f"«{name}» живёт в dnd/trade.py", SRC.module_of(name) == "dnd/trade.py",
          SRC.module_of(name))
check("state.py перенесённых функций больше не объявляет",
      not any(node.name in set(MOVED_FUNCS)
              for node in SRC.tree("dnd/state.py").body
              if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))))
# Двойник имени опаснее потери: фасад «Имя = trade.Имя» ТИХО перекрыл бы одноимённую
# функцию state.py (или был бы перекрыт ею — по порядку строк), и сервер получил бы не то
# тело, которое читает человек. Считается по факту состава файла, а не по списку выше.
state_declared = set(top_names("dnd/state.py")) - set(MOVED)
collisions = sorted(set(names) & state_declared)
check("ни одно имя торговли не двойник имени из state.py", not collisions, collisions)
# Дверь одна: торговлю импортирует ровно один модуль — фасад. Если бы сервер или промпт
# брали dnd.trade напрямую, «единственная дверь к состоянию» перестала бы быть правилом
# и правка фасада однажды не доехала бы до второго читателя.
importers = sorted(path for path in SRC.files()
                   if path != "dnd/trade.py"
                   and {".trade", "trade", "dnd.trade"} & imports_of(path))
check("dnd/trade.py импортирует только фасад state.py", importers == ["dnd/state.py"],
      importers)
# Торговые имена читаются в state.py только ВНУТРИ функций (единственный читатель —
# normalize). Значит порядок строк здесь не правило: разбери кто-нибудь фасад ниже, ничего
# не упало бы на импорте. Это отличие от денег этапа 39, где MONEY_VERSION читает
# PLAYER_DEFAULTS в момент импорта, и от LOOT_SOURCES этапа 37.
module_level = set()
for node in SRC.tree("dnd/state.py").body:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        continue
    if isinstance(node, ast.Assign) and len(node.targets) == 1 \
            and isinstance(node.targets[0], ast.Name) and node.targets[0].id in set(MOVED):
        continue  # сам фасад
    for inner in ast.walk(node):
        if isinstance(inner, ast.Name) and inner.id in set(MOVED):
            module_level.add(inner.id)
check("на импорте state.py торговые имена не читает никто", not module_level,
      sorted(module_level))
readers = {node.name for node in ast.walk(SRC.tree("dnd/state.py"))
           if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
           for inner in ast.walk(node)
           if isinstance(inner, ast.Name) and inner.id in set(MOVED)}
check("в state.py торговлю читает только сборка сейва", readers == {"normalize"},
      sorted(readers))


print("\n=== B. слой торговли смотрит только вниз, и потому лежит НАД справочниками")
inside = inside_only("dnd/trade.py")
check("trade.py зависит РОВНО от каталога, денег, слова и имени места, обеими ветками",
      inside == {".content.items", "content.items", ".money", "money", ".text", "text",
                 ".world.naming", "world.naming"},
      sorted(inside))
check("trade.py не зовёт ни state, ни сервер, ни промпт, ни разбор, ни правила",
      not (inside & {".state", "state", ".server", "server", ".prompt", "prompt",
                     ".parse", "parse", ".rules", "rules", ".config", "config"}),
      sorted(inside))
# Вот причина, по которой торговля НЕ внутри content и НЕ внутри world: два справочника,
# на которых она стоит, друг о друге не знают. Проверяется здесь же, а не «по памяти»,
# потому что именно это свойство делает верхний уровень единственным законным местом.
check("каталог предметов про мир не знает",
      not (inside_only("dnd/content/items.py") & {"..world", ".world", "world",
                                                  "..world.naming", "world.naming"}),
      sorted(inside_only("dnd/content/items.py")))
check("имя места про каталог не знает",
      not (inside_only("dnd/world/naming.py") & {"..content", ".content", "content",
                                                 "..content.items", "content.items"}),
      sorted(inside_only("dnd/world/naming.py")))
# И обратно: ни один модуль СПРАВОЧНИКОВ не смотрит на торговлю. Смотрел бы — слой
# замкнулся бы кольцом, и «путь ровно один, вниз» стало бы неправдой.
looking_up = sorted(path for path in SRC.files()
                    if (path.startswith("dnd/content/") or path.startswith("dnd/world/")
                        or path in ("dnd/text.py", "dnd/money.py", "dnd/rules.py"))
                    and {".trade", "..trade", "trade", "dnd.trade"} & imports_of(path))
check("справочники и слои ниже торговлю не импортируют", not looking_up, looking_up)
# Инвариант 2: клиент не знает ни цен, ни таблиц товаров — сервер присылает готовую
# витрину строками. Копия таблицы в клиенте разошлась бы с полкой на сервере.
client_source = SRC.source("ui/client.py")
check("клиент не импортирует dnd", "import dnd" not in client_source
      and "from dnd" not in client_source)
for token in ("TRADE_STOCK", "TRADE_EXTRA", "TOWN_STOCK", "trader_price", "sell_price",
              "town_stock_limit", "SELL_NUMERATOR", "TRADER_STOCK_MAX"):
    check(f"копии «{token}» в клиенте нет", token not in client_source)


print("\n=== C. единственный путь к складу лавки")
# Склад пишут ровно две функции, и обе в торговле. Третья означала бы, что потолки
# TRADER_STOCK_MAX и TRADER_COUNT_MAX соблюдаются в одних местах и нет в других — ровно
# тот сорт дублирования, который в уроне лечился единственным apply_hp.
check("ключ stock пишут только add_stock и take_stock",
      SRC.writers_of("stock") == {"add_stock", "take_stock"},
      sorted(SRC.writers_of("stock")))
check("количество товара пишет только add_stock",
      SRC.writers_of("count") == {"add_stock"}, sorted(SRC.writers_of("count")))
for name in ("add_stock", "take_stock"):
    check(f"«{name}» живёт в dnd/trade.py", SRC.module_of(name) == "dnd/trade.py")
check("набор ремесла ложится через add_stock, а не пишет склад сам",
      "add_stock" in SRC.calls_in("stock_trade"), sorted(SRC.calls_in("stock_trade")))
check("завоз ложится тем же add_stock", "add_stock" in SRC.calls_in("restock_trader"),
      sorted(SRC.calls_in("restock_trader")))
check("товар опознаётся одним stock_line",
      SRC.callers_of("stock_line") == {"buy_item", "take_stock", "trader_price"},
      sorted(SRC.callers_of("stock_line")))
check("и таблица чисел витрины одна", SRC.count("TOWN_STOCK = {") == 1,
      SRC.count("TOWN_STOCK = {"))
server_source = SRC.source("dnd/server.py")
check("полку раскладывает сервер ровно из одного места",
      server_source.count("stock_trade(") == 1, server_source.count("stock_trade("))
# Сид полки — ключ лавки, и это главное свойство механики: две кузницы разных городов
# торгуют разным, а одна и та же — постоянна. Свободный кубик дал бы «вернулся, а меча
# нет». Проверяется тем, что раскладка вообще зовёт trader_key.
check("раскладка полки берёт сид от ключа лавки",
      "trader_key" in SRC.calls_in("stock_trade") and "Random" in SRC.calls_in("stock_trade"),
      sorted(SRC.calls_in("stock_trade")))


print("\n=== D. граница механики: кошелёк вынесен, сумка осталась в состоянии")
for name in STAYED:
    check(f"«{name}» остался в dnd/state.py", SRC.module_of(name) == "dnd/state.py",
          SRC.module_of(name))
for name in WALLET_MOVED:
    check(f"«{name}» уехал в dnd/wallet.py", SRC.module_of(name) == "dnd/wallet.py",
          SRC.module_of(name))
for name in INVENTORY_MOVED:
    check(f"«{name}» уехал в dnd/inventory.py", SRC.module_of(name) == "dnd/inventory.py",
          SRC.module_of(name))
check("поле gold правят ровно три места",
      SRC.writers_of("gold") == {"grant_gold", "spend_gold", "normalize"},
      sorted(SRC.writers_of("gold")))
trade_tree = SRC.tree("dnd/trade.py")
written = set()
for node in ast.walk(trade_tree):
    if not isinstance(node, ast.Assign):
        continue
    for target in node.targets:
        if isinstance(target, ast.Subscript) and isinstance(target.slice, ast.Constant):
            written.add(target.slice.value)
check("торговля пишет только склад лавки: stock, count, visited",
      written == {"stock", "count", "visited"}, sorted(written))
for key in ("gold", "inventory", "equipped", "hp", "mana", "conditions"):
    check(f"в trade.py нет записи в «{key}»", key not in written)
called = set()
for node in ast.walk(trade_tree):
    if isinstance(node, ast.Call):
        target = node.func
        if isinstance(target, ast.Name):
            called.add(target.id)
        elif isinstance(target, ast.Attribute):
            called.add(target.attr)
for name in ("grant_gold", "spend_gold", "split_gold", "apply_items", "apply_hp",
             "sync_derived", "add_condition", "normalize"):
    check(f"trade.py не зовёт «{name}»", name not in called)
# Размер поселения в записи лавки НЕ хранится: второй источник правды о поселении
# разошёлся бы с меткой РАЗМЕР той же сцены. Ищется по ДЕРЕВУ тела функции, а не срезом
# текста между двумя «def» — срез держался за соседство, а не за правило.
words_in_clean = {node.value for node in ast.walk(
    next(node for node in ast.walk(trade_tree)
         if isinstance(node, ast.FunctionDef) and node.name == "clean_trader"))
    if isinstance(node, ast.Constant) and isinstance(node.value, str)
    and len(node.value) < 20}  # длинные строки — докстринг, а не ключи записи
check("размер в записи лавки не хранится", "size" not in words_in_clean,
      sorted(words_in_clean))
# Формулировки отказов не уехали: код отказа — слово, фразу собирает сервер. Проверяется
# тем, что все шесть кодов сервер читает, а сам trade.py их только объявляет.
codes = ["TRADE_NO_TRADER", "TRADE_NO_ITEM", "TRADE_OUT_OF_STOCK", "TRADE_NO_MONEY",
         "TRADE_BAG_FULL", "TRADE_NOT_BUYING"]
check("все коды отказа читает сервер",
      all(server_source.count(code) >= 1 for code in codes),
      [code for code in codes if code not in server_source])
check("коды — слова, а не фразы",
      all(isinstance(getattr(S, code), str) and " " not in getattr(S, code)
          for code in codes), [getattr(S, code) for code in codes])


print("\n=== E. реестр и две ветки импорта")
listed = set(SRC.files())
walked = {str(p.relative_to(ROOT)).replace(os.sep, "/")
          for p in Path(ROOT, "dnd").rglob("*.py") if "__pycache__" not in p.parts}
check("реестр совпадает с обходом каталога", listed == walked, sorted(listed ^ walked))
check("dnd/trade.py в области поиска", "dnd/trade.py" in listed)
rel, flat = set(), set()
for node in ast.walk(SRC.tree("dnd/server.py")):
    if not isinstance(node, ast.ImportFrom) or node.module != "state":
        continue
    for alias in node.names:
        (rel if node.level else flat).add(alias.name)
check("у сервера есть оба блока импорта state", rel and flat, (len(rel), len(flat)))
check("множества имён двух блоков совпадают", rel == flat, sorted(rel ^ flat))
check("торговые имена сервер берёт через фасад",
      {"find_trader", "stock_trade", "take_stock", "add_stock", "trader_price",
       "sell_price", "clean_traders", "restock_trader", "town_size"} <= rel,
      sorted({"find_trader", "stock_trade", "take_stock", "add_stock", "trader_price",
              "sell_price", "clean_traders", "restock_trader", "town_size"} - rel))
# Прямой запуск из каталога dnd проверяется ЗАПУСКОМ: расхождение веток ловится только
# настоящим импортом. Ветка законна ровно потому, что trade.py — модуль ВЕРХНЕГО уровня:
# при cwd=dnd каталоги content и world попадают на путь поиска. Для модуля ВНУТРИ
# подпакета такой ветки не существует вовсе (урок этапа 35).
env = dict(os.environ)
env["PYTHONIOENCODING"] = "utf-8"
env["DND_SAVE"] = os.path.join(TMP, "flat.json")
for module in ("trade", "state", "server"):
    proc = subprocess.run([sys.executable, "-X", "utf8", "-c",
                           f"import {module}; print({module}.__name__)"],
                          cwd=os.path.join(ROOT, "dnd"), env=env,
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=120)
    check(f"плоский запуск {module}.py из каталога dnd работает",
          proc.returncode == 0, (proc.stderr or "").strip()[-300:])
# И плоская ветка обязана дать РАБОТАЮЩУЮ механику, а не просто импортироваться: у неё
# другой путь к каталогу и к имени места, и потеря любого проявилась бы NameError на
# первой же полке.
proc = subprocess.run(
    [sys.executable, "-X", "utf8", "-c",
     "import trade;"
     "shop={'name':'Гарен','city':'Эль','place':'рынок','trade':'кузнец','stock':[],"
     "'visited':0};"
     "laid=trade.stock_trade(shop,'кузнец','деревня');"
     "print(len(laid), trade.trader_price(shop,'короткий меч'),"
     " trade.sell_price('короткий меч'),"
     " trade.find_trader({'k':shop},'Эль, рынок') is shop)"],
    cwd=os.path.join(ROOT, "dnd"), env=env, capture_output=True, text=True,
    encoding="utf-8", errors="replace", timeout=120)
check("плоская ветка раскладывает полку, считает цену и находит лавку",
      proc.returncode == 0 and proc.stdout.strip() == "8 1000 500 True",
      (proc.stdout.strip(), (proc.stderr or "").strip()[-200:]))


print("\n=== F. механика работает через фасад")
print("-- ключ лавки")
check("ключ трёхчастный и в одном регистре",
      S.trader_key("Борис", "Эль", "рынок") == "борис|эль|рынок",
      S.trader_key("Борис", "Эль", "рынок"))
check("регистр и Ё/Е не различаются: это ОДИН торговец",
      S.trader_key("БОРИС", "ЭЛЬ", "Тёмный лес")
      == S.trader_key("борис", "эль", "темный лес"),
      (S.trader_key("БОРИС", "ЭЛЬ", "Тёмный лес"),
       S.trader_key("борис", "эль", "темный лес")))
check("без имени или без города торговца нет",
      (S.trader_key("", "Эль", "рынок"), S.trader_key("Борис", "", "рынок"),
       S.trader_key(None, None, None)) == ("", "", ""),
      (S.trader_key("", "Эль", "рынок"), S.trader_key("Борис", "", "рынок")))
check("место можно опустить, город нельзя",
      S.trader_key("Борис", "Эль", "") == "борис|эль|",
      S.trader_key("Борис", "Эль", ""))
check("«под мостом» в двух городах — разные лавки",
      S.trader_key("Ким", "Эль", "под мостом") != S.trader_key("Ким", "Трон", "под мостом"))

print("-- ремесло лавки по слову")
check("три ремесла, умолчание — лавочник",
      (S.TRADES, S.DEFAULT_TRADE) == (("лавочник", "кузнец", "ювелир"), "лавочник"),
      (S.TRADES, S.DEFAULT_TRADE))
for word, expect in (("кузнец", S.TRADE_SMITH), ("кузня", S.TRADE_SMITH),
                     ("оружейник", S.TRADE_SMITH), ("бронник", S.TRADE_SMITH),
                     ("латник", S.TRADE_SMITH), ("лучник", S.TRADE_SMITH),
                     ("ювелир", S.TRADE_JEWELER), ("камнерез", S.TRADE_JEWELER),
                     ("самоцветы", S.TRADE_JEWELER), ("травница", S.TRADE_GENERAL),
                     ("аптекарь", S.TRADE_GENERAL), ("интендант", S.TRADE_GENERAL),
                     ("барахольщик", S.TRADE_GENERAL)):
    check(f"«{word}» → {expect}", S.trader_trade(word) == expect, S.trader_trade(word))
check("незнакомое слово — лавочник с непустой полкой",
      (S.trader_trade("звездочёт"), S.trader_trade(""), S.trader_trade(None))
      == (S.TRADE_GENERAL,) * 3,
      (S.trader_trade("звездочёт"), S.trader_trade(None)))
# trader_trade отвечает ВСЕГДА, trade_named — только когда ремесло названо явно. Иначе
# «/trader Борис зелье лечения» выложил бы полку лавочника вместо названного товара.
check("явно названное ремесло отличается от умолчания",
      (S.trade_named("кузнец"), S.trade_named("бронник"), S.trade_named("зелье лечения"),
       S.trade_named("Борис"), S.trade_named("")) == ("кузнец", "кузнец", "", "", ""),
      (S.trade_named("зелье лечения"), S.trade_named("Борис")))

print("-- размер поселения")
check("три размера, умолчание — городок",
      (S.TOWNS, S.DEFAULT_TOWN) == (("деревня", "городок", "город"), "городок"),
      (S.TOWNS, S.DEFAULT_TOWN))
# Капкан порядка: «город» — подстрока «городка». При городе первым городок исчез бы из
# игры совсем (так и было в первой редакции таблицы).
check("«городок» не становится «городом»",
      (S.town_size("городок"), S.town_size("шахтёрский городок"),
       S.town_size("городишко")) == ("городок",) * 3,
      (S.town_size("городок"), S.town_size("городишко")))
for word, expect in (("деревня", S.TOWN_VILLAGE), ("хутор", S.TOWN_VILLAGE),
                     ("село", S.TOWN_VILLAGE), ("посад", S.TOWN_TOWN),
                     ("местечко", S.TOWN_TOWN), ("город", S.TOWN_CITY),
                     ("столица", S.TOWN_CITY), ("портовый город", S.TOWN_CITY)):
    check(f"«{word}» → {expect}", S.town_size(word) == expect, S.town_size(word))
check("молчание модели — городок, а не деревня",
      (S.town_size(""), S.town_size(None), S.town_size("чушь")) == (S.DEFAULT_TOWN,) * 3,
      (S.town_size(""), S.town_size("чушь")))
check("ёмкость витрины 8/12/20 по размеру",
      (S.town_stock_limit("деревня"), S.town_stock_limit("городок"),
       S.town_stock_limit("город")) == (8, 12, 20),
      (S.town_stock_limit("деревня"), S.town_stock_limit("городок"),
       S.town_stock_limit("город")))
check("предел города равен общему потолку витрины",
      S.town_stock_limit("город") == S.TRADER_STOCK_MAX)
check("неизвестный размер даёт предел городка",
      (S.town_stock_limit(""), S.town_stock_limit("чушь"))
      == (S.TOWN_STOCK[S.DEFAULT_TOWN],) * 2)

print("-- чистка склада")
check("мусор вместо склада — пустая полка",
      (S.clean_stock(None), S.clean_stock("склад"), S.clean_stock(42),
       S.clean_stock([None, 5, [], {}])) == ([],) * 4,
      (S.clean_stock("склад"), S.clean_stock([None, 5])))
check("строкой заданный товар становится записью",
      S.clean_stock(["факел"]) == [{"name": "факел", "count": 1, "price": None}],
      S.clean_stock(["факел"]))
check("товара вне каталога на витрине не бывает",
      S.clean_stock(["бластер", {"name": "звездолёт", "count": 3}]) == [],
      S.clean_stock(["бластер"]))
check("количество режется потолком, отрицательное становится нулём",
      [line["count"] for line in S.clean_stock(
          [{"name": "факел", "count": 99}, {"name": "верёвка", "count": -5},
           {"name": "рацион", "count": True}])] == [S.TRADER_COUNT_MAX, 0, 1],
      [line["count"] for line in S.clean_stock(
          [{"name": "факел", "count": 99}, {"name": "верёвка", "count": -5},
           {"name": "рацион", "count": True}])])
check("своя цена чистится, мусорная становится книжной",
      [line["price"] for line in S.clean_stock(
          [{"name": "факел", "price": 50}, {"name": "верёвка", "price": 0},
           {"name": "рацион", "price": True}, {"name": "мешок", "price": "дорого"}])]
      == [50, None, None, None],
      [line["price"] for line in S.clean_stock([{"name": "факел", "price": 50}])])
check("один товар — одна строка витрины",
      len(S.clean_stock(["факел", "факел", {"name": "Факел", "count": 2}])) == 1,
      S.clean_stock(["факел", "факел"]))
long_stock = [{"name": name, "count": 1} for name in
              list(dict.fromkeys(name for name, _ in S.TRADE_EXTRA[S.TRADE_SMITH]))]
check("длинный склад режется потолком витрины",
      len(S.clean_stock(long_stock)) == S.TRADER_STOCK_MAX,
      (len(long_stock), len(S.clean_stock(long_stock))))

print("-- чистка записи лавки")
check("мусор вместо записи — None",
      (S.clean_trader(None), S.clean_trader("Борис"), S.clean_trader({}),
       S.clean_trader({"name": "Борис"}), S.clean_trader({"city": "Эль"})) == (None,) * 5,
      (S.clean_trader({}), S.clean_trader({"name": "Борис"})))
record = S.clean_trader({"name": "  Гарен  Кузнец ", "city": "Эль", "place": "рынок",
                         "persona": "хмурый", "trade": "бронник",
                         "stock": ["короткий меч", "бластер"], "visited": 7})
check("поля записи ровно те, что нужны механике",
      set(record) == {"name", "city", "place", "persona", "trade", "stock", "visited"},
      sorted(record))
check("пробелы схлопнуты, ремесло канонизировано, мусор со склада убран",
      (record["name"], record["trade"], [line["name"] for line in record["stock"]],
       record["visited"]) == ("Гарен Кузнец", "кузнец", ["короткий меч"], 7),
      record)
long_record = S.clean_trader({"name": "Б" * 200, "city": "Э" * 200, "place": "Р" * 200,
                              "persona": "П" * 200})
check("длины имени и описания режутся потолками",
      (len(long_record["name"]), len(long_record["persona"]))
      == (S.TRADER_NAME_CHARS, S.TRADER_PERSONA_CHARS),
      (len(long_record["name"]), len(long_record["persona"])))
check("незнакомое ремесло не отбрасывает запись, а делает лавочником",
      S.clean_trader({"name": "Ким", "city": "Эль", "trade": "звездочёт"})["trade"]
      == S.TRADE_GENERAL)

print("-- реестр лавок")
many = {f"k{i}": {"name": f"Торговец {i}", "city": "Эль", "place": "рынок"}
        for i in range(50)}
cleaned = S.clean_traders(many)
check("реестр режется потолком памяти", len(cleaned) == S.TRADERS_LIMIT,
      (len(many), len(cleaned)))
check("мусор вместо реестра — пустой реестр",
      (S.clean_traders(None), S.clean_traders([]), S.clean_traders("реестр")) == ({},) * 3)
# Ключ пересобирается из полей: правка сейва руками могла бы развести ключ и запись, и
# поиск по городу нашёл бы одного, а показал другого.
skewed = S.clean_traders({"борис|эль|рынок": {"name": "Клава", "city": "Трон",
                                              "place": "мост"}})
check("ключ пересобирается из полей записи",
      list(skewed) == ["клава|трон|мост"], list(skewed))
check("битая запись выбрасывается, целая остаётся",
      list(S.clean_traders({"a": {"name": "Ким", "city": "Эль"}, "b": None,
                            "c": {"city": "Эль"}})) == ["ким|эль|"],
      list(S.clean_traders({"a": {"name": "Ким", "city": "Эль"}, "b": None})))

print("-- поиск лавки по месту сцены")
shops = {}
for name, city, place in (("Гарен", "Эль", "рынок"), ("Мирта", "Эль", "травяной переулок"),
                          ("Гримм", "Эль", "торговая площадь"),
                          ("Элвин", "Эль", "торговая площадь"),
                          ("Гарен", "Трон", "рынок")):
    row = S.clean_trader({"name": name, "city": city, "place": place,
                          "trade": "кузнец" if name == "Гарен" else "лавочник"})
    shops[S.trader_key(name, city, place)] = row
check("город сравнивается по смыслу, а не строкой",
      [row["name"] for row in S.traders_in(shops, "город Эль")]
      == ["Гарен", "Гримм", "Мирта", "Элвин"],
      [row["name"] for row in S.traders_in(shops, "город Эль")])
check("чужой город своих лавок не отдаёт",
      [row["name"] for row in S.traders_in(shops, "Трон")] == ["Гарен"],
      [row["name"] for row in S.traders_in(shops, "Трон")])
check("пустой город — пустой список",
      (S.traders_in(shops, ""), S.traders_in(None, "Эль")) == ([], []))
check("в месте одна лавка — имя спрашивать незачем",
      (S.find_trader(shops, "Эль, травяной переулок") or {}).get("name") == "Мирта",
      S.find_trader(shops, "Эль, травяной переулок"))
check("тёзка из другого города не путается",
      (S.find_trader(shops, "Трон, рынок") or {}).get("city") == "Трон",
      S.find_trader(shops, "Трон, рынок"))
check("частичное имя находит лавку",
      (S.find_trader(shops, "Эль, рынок", "гарен") or {}).get("name") == "Гарен")
check("двусмысленность в месте отдаётся человеку, а не решается наугад",
      S.find_trader(shops, "Эль, торговая площадь") is None,
      S.find_trader(shops, "Эль, торговая площадь"))
# Правка по живой партии («Не открылся магазин с украшениями»): спор решает лавка, к
# которой отряд подошёл В ЭТОЙ СЦЕНЕ, потому что сцена прямо сейчас описывает её прилавок.
check("спор в месте решает лавка текущей сцены",
      (S.find_trader(shops, "Эль, торговая площадь", "", "Элвин") or {}).get("name")
      == "Элвин",
      S.find_trader(shops, "Эль, торговая площадь", "", "Элвин"))
check("но только точным именем: частичное решало бы спор наугад",
      S.find_trader(shops, "Эль, торговая площадь", "", "Эл") is None)
check("названная лавка, которой в месте нет, — не найдена",
      S.find_trader(shops, "Эль, рынок", "Мирта") is None)
check("лавки чужого города не находятся вовсе",
      S.find_trader(shops, "Прага, рынок", "Гарен") is None)

print("-- цены, выкуп и склад")
shop = S.clean_trader({"name": "Гарен", "city": "Эль", "place": "рынок", "trade": "кузнец",
                       "stock": [{"name": "короткий меч", "count": 2},
                                 {"name": "зелье лечения", "count": 1, "price": 6000}]})
check("книжная цена берётся из каталога",
      S.trader_price(shop, "короткий меч") == S.item_info("короткий меч")["price"],
      S.trader_price(shop, "короткий меч"))
check("своя цена записи сильнее книжной",
      S.trader_price(shop, "зелье лечения") == 6000,
      (S.trader_price(shop, "зелье лечения"), S.item_info("зелье лечения")["price"]))
check("товара нет — цены нет",
      (S.trader_price(shop, "кольчуга"), S.trader_price(None, "факел"),
       S.trader_price(shop, "бластер")) == (None, None, None))
check("название опознаётся неточно, как в сумке",
      S.trader_price(shop, "короткий") == S.item_info("короткий меч")["price"])
check("выкуп — половина книжной цены, трофей — четверть",
      (S.sell_price("короткий меч"), S.sell_price("короткий меч", True))
      == (S.item_info("короткий меч")["price"] * S.SELL_NUMERATOR // S.SELL_DENOMINATOR,
          S.item_info("короткий меч")["price"] // 4),
      (S.sell_price("короткий меч"), S.sell_price("короткий меч", True)))
check("вещь вне каталога не выкупается", S.sell_price("бластер") == 0)
check("минимум один медяк за вещь с ценой", S.sell_price("факел") >= S.COPPER,
      S.sell_price("факел"))
# Строка с нулём НЕ удаляется: пустая полка это информация («было, кончилось»), и завоз
# должен знать, чем эта лавка торгует.
check("снять можно не больше, чем лежит", S.take_stock(shop, "короткий меч", 5) == 2,
      shop["stock"])
check("распроданная строка остаётся на витрине с нулём",
      [(line["name"], line["count"]) for line in shop["stock"]]
      == [("короткий меч", 0), ("зелье лечения", 1)], shop["stock"])
check("из пустой строки снять нечего", S.take_stock(shop, "короткий меч") == 0)
check("снятие с мусора не падает", S.take_stock(None, "факел") == 0)
check("добавление возвращает, сколько легло", S.add_stock(shop, "короткий меч", 3) == 3,
      shop["stock"])
check("количество одного товара упирается в потолок",
      S.add_stock(shop, "короткий меч", 99) == S.TRADER_COUNT_MAX - 3,
      [line for line in shop["stock"] if line["name"] == "короткий меч"])
check("товар вне каталога на склад не принимается",
      (S.add_stock(shop, "бластер"), S.add_stock(None, "факел")) == (0, 0))
full = S.clean_trader({"name": "Полка", "city": "Эль", "place": "склад",
                       "stock": long_stock})
check("новая позиция не влезает в полную витрину",
      (len(full["stock"]), S.add_stock(full, "золотое кольцо с самоцветом")) == (20, 0),
      len(full["stock"]))

print("-- раскладка полки по сиду ключа")


def lay(name, city, place, trade_word, size):
    row = S.clean_trader({"name": name, "city": city, "place": place, "trade": trade_word})
    laid = S.stock_trade(row, trade_word, size)
    return row, laid


village, laid_village = lay("Гарен", "Эль", "рынок", "кузнец", "деревня")
check("ядро ремесла ложится в любом поселении",
      {"кинжал", "короткий меч", "кожаный доспех"}
      <= {line["name"] for line in village["stock"]},
      [line["name"] for line in village["stock"]])
check("длина полки ровно по размеру поселения",
      len(village["stock"]) == S.town_stock_limit("деревня"), len(village["stock"]))
check("выложенное совпадает с полкой", len(laid_village) == len(village["stock"]))
city_row, _ = lay("Гарен", "Эль", "рынок", "кузнец", "город")
check("в городе полка богаче",
      len(city_row["stock"]) == S.town_stock_limit("город") > len(village["stock"]),
      (len(city_row["stock"]), len(village["stock"])))
check("ни одной вещи мимо таблиц ремесла",
      {line["name"] for line in city_row["stock"]}
      <= {name for name, _ in S.TRADE_STOCK[S.TRADE_SMITH]}
      | {name for name, _ in S.TRADE_EXTRA[S.TRADE_SMITH]},
      sorted({line["name"] for line in city_row["stock"]}
             - ({name for name, _ in S.TRADE_STOCK[S.TRADE_SMITH]}
                | {name for name, _ in S.TRADE_EXTRA[S.TRADE_SMITH]})))
again, _ = lay("Гарен", "Эль", "рынок", "кузнец", "город")
check("одна и та же лавка торгует тем же: полка это память",
      [line["name"] for line in again["stock"]]
      == [line["name"] for line in city_row["stock"]],
      [line["name"] for line in again["stock"]][:5])
other_city, _ = lay("Гарен", "Трон", "рынок", "кузнец", "город")
check("та же вывеска в другом городе торгует другим",
      [line["name"] for line in other_city["stock"]]
      != [line["name"] for line in city_row["stock"]])
other_name, _ = lay("Ким", "Эль", "рынок", "кузнец", "город")
check("другое имя в том же месте — другая полка",
      [line["name"] for line in other_name["stock"]]
      != [line["name"] for line in city_row["stock"]])
# Лавка, которую заводят второй раз, — та же лавка, а не новая поставка. Поставки делает
# завоз по времени.
before = [(line["name"], line["count"]) for line in city_row["stock"]]
second = S.stock_trade(city_row, "кузнец", "город")
check("повторная раскладка полку не удваивает",
      not second and [(line["name"], line["count"]) for line in city_row["stock"]] == before,
      second)
for word, table in ((S.TRADE_SMITH, S.TRADE_STOCK[S.TRADE_SMITH]),
                    (S.TRADE_GENERAL, S.TRADE_STOCK[S.TRADE_GENERAL]),
                    (S.TRADE_JEWELER, S.TRADE_STOCK[S.TRADE_JEWELER])):
    row, _ = lay("Лавка", "Эль", word, word, "городок")
    check(f"ядро «{word}» на полке целиком",
          {name for name, _ in table} <= {line["name"] for line in row["stock"]},
          [line["name"] for line in row["stock"]])
check("у лавочника в ядре есть зелье лечения: иначе поселение без лечения",
      "зелье лечения" in {name for name, _ in S.TRADE_STOCK[S.TRADE_GENERAL]})
check("раскладка мусора не падает", S.stock_trade(None) == [])
# Свой генератор, а не общий random: глобальный сид принадлежит всей игре, и сдвигать его
# раскладкой полки значило бы менять броски боя от того, в какую лавку зашёл отряд.
random.seed(12345)
roll_before = [random.random() for _ in range(3)]
random.seed(12345)
lay("Сид", "Эль", "рынок", "кузнец", "город")
check("раскладка не сдвигает общий генератор игры",
      [random.random() for _ in range(3)] == roll_before)

print("-- завоз по времени")
depleted = S.clean_trader({"name": "Гарен", "city": "Эль", "place": "рынок",
                           "trade": "кузнец",
                           "stock": [{"name": "короткий меч", "count": 0},
                                     {"name": "кинжал", "count": 0},
                                     {"name": "щит", "count": 0},
                                     {"name": "кожаный доспех", "count": 2}],
                           "visited": 10})
check("без сделок склад не трогается: visited=0 значит «не было»",
      S.restock_trader(dict(depleted, visited=0), 99, random.Random(1)) == [])
check("раньше срока завоза нет",
      S.restock_trader(depleted, 10 + S.RESTOCK_ROUNDS - 1, random.Random(1)) == [],
      S.RESTOCK_ROUNDS)
names_before = [line["name"] for line in depleted["stock"]]
empty_before = {line["name"] for line in depleted["stock"] if not line["count"]}
brought = S.restock_trader(depleted, 10 + S.RESTOCK_ROUNDS, random.Random(1))
# Завоз отвечает СТРОКАМИ для человека («кинжал ×2»), поэтому имя из ответа вынимается,
# а не сравнивается целиком: иначе проверка молча пропускала бы всё, что привезли парой.
brought_names = {name.split(" ×")[0] for name in brought}
check("завоз не больше пары позиций за раз",
      0 < len(brought) <= S.RESTOCK_ITEMS_MAX, brought)
check("состав витрины завозом не меняется: пополняются старые строки",
      [line["name"] for line in depleted["stock"]] == names_before,
      [line["name"] for line in depleted["stock"]])
check("привозят только то, что кончилось", brought_names <= empty_before,
      (sorted(brought_names), sorted(empty_before)))
check("количество завоза в пределах правила",
      all(0 < line["count"] <= S.RESTOCK_COUNT_MAX for line in depleted["stock"]
          if line["name"] in brought_names),
      [(line["name"], line["count"]) for line in depleted["stock"]])
check("непроданный товар завоз не трогает",
      [(line["name"], line["count"]) for line in depleted["stock"]
       if line["name"] == "кожаный доспех"] == [("кожаный доспех", 2)],
      [(line["name"], line["count"]) for line in depleted["stock"]])
check("раунд визита обновлён, второй заход в том же раунде пуст",
      depleted["visited"] == 10 + S.RESTOCK_ROUNDS
      and S.restock_trader(depleted, 10 + S.RESTOCK_ROUNDS, random.Random(1)) == [],
      depleted["visited"])
never_empty = S.clean_trader({"name": "Мирта", "city": "Эль", "place": "переулок",
                              "stock": [{"name": "факел", "count": 5}], "visited": 1})
check("полной лавке завозить нечего, но визит отмечается",
      S.restock_trader(never_empty, 50, random.Random(1)) == []
      and never_empty["visited"] == 50, never_empty["visited"])
check("завоз мусора не падает", S.restock_trader(None, 10) == [])

print("-- сделка целиком: склад лавки и кошелёк карточки")
# Кошелёк остался в state.py, склад уехал в trade.py — сделка обязана по-прежнему сходиться
# в одном раунде. Это и есть «механика продолжила работать»: два дома, один порядок.
buyer = dict(S.new_player(), gold=2000)
deal = S.clean_trader({"name": "Гарен", "city": "Эль", "place": "рынок", "trade": "кузнец",
                       "stock": [{"name": "короткий меч", "count": 1}]})
price = S.trader_price(deal, "короткий меч")
paid = S.spend_gold(buyer, price)
taken = S.take_stock(deal, "короткий меч")
buyer["inventory"], _ = S.apply_items(buyer["inventory"],
                                      [{"add": True, "item": "короткий меч"}])
check("покупка: деньги списаны, товар снят, вещь в сумке",
      (paid["ok"], taken, buyer["gold"], price,
       any(line["name"] == "короткий меч" for line in buyer["inventory"]))
      == (True, 1, 2000 - price, S.item_info("короткий меч")["price"], True),
      (paid, taken, buyer["gold"]))
check("товар кончился, но строка витрины осталась",
      [(line["name"], line["count"]) for line in deal["stock"]] == [("короткий меч", 0)],
      deal["stock"])
short = S.spend_gold(buyer, 10 ** 6)
check("нехватка денег — отказ без списания и без движения склада",
      short["ok"] is False and buyer["gold"] == 2000 - price, (short, buyer["gold"]))
payout = S.sell_price("короткий меч")
was = buyer["gold"]
S.grant_gold(buyer, payout)
back = S.add_stock(deal, "короткий меч", 1)
check("продажа: заплачена половина книжной цены, вещь легла на склад",
      (payout, buyer["gold"], back) == (S.item_info("короткий меч")["price"] // 2,
                                        was + payout, 1),
      (payout, buyer["gold"], back))
check("трофей с тела дешевле покупного",
      S.sell_price("короткий меч", True) < S.sell_price("короткий меч"))

print("-- сборка сейва чистит реестр через фасад")
state = dict(S.default_state(),
             traders={"мусор": None, "борис|эль|рынок": {"name": "Клава", "city": "Трон",
                                                         "place": "мост"},
                      "ok": {"name": "Гарен", "city": "Эль", "place": "рынок",
                             "trade": "бронник", "stock": ["короткий меч", "бластер"]}},
             trader_now="Гарен", town="ХУТОР")
S.normalize(state)
check("битые записи реестра выброшены, ключи пересобраны",
      sorted(state["traders"]) == ["гарен|эль|рынок", "клава|трон|мост"],
      sorted(state["traders"]))
check("ремесло и склад после загрузки канонизированы",
      (state["traders"]["гарен|эль|рынок"]["trade"],
       [line["name"] for line in state["traders"]["гарен|эль|рынок"]["stock"]])
      == ("кузнец", ["короткий меч"]),
      state["traders"]["гарен|эль|рынок"])
check("размер поселения в сейве канонизируется словом",
      state["town"] == S.TOWN_VILLAGE, state["town"])
check("лавка текущей сцены хранится именем, а не ключом",
      state["trader_now"] == "Гарен", state["trader_now"])

print()
if bad:
    print(f"ЭТАП 40: ПРОВАЛОВ {len(bad)}")
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print(f"этап 40: все проверки прошли ({TMP})")
