"""Этап 39: арифметика денежной суммы вынесена из state.py в dnd/money.py.

Требование пользователя дословно: «ты берешь строго одну механику и переносишь её сохраняя
логику и работу игры, главная задача чтобы игра не сломалась и механики продолжили
правильно работать как и сейчас, технически это значит что код игры должен оставаться
таким каким он создан».

Перенесено 4 имени, все — в dnd/money.py, к номиналам, которые уехали туда ещё этапом 36:
* clean_money  — чистка суммы, потолок MONEY_MAX;
* money_parts  — раскладка медяков на (золотые, серебряные, медные);
* money_line   — сумма словами для человека («12 зм 5 см», ноль — «пусто»);
* parse_money  — разбор слова игрока в медяки («2 зм 5 см», «50» = 50 золотых).

ПОЧЕМУ ЭТО ОДНА МЕХАНИКА, А НЕ ЧЕТЫРЕ ФУНКЦИИ. Все четыре отвечают на вопрос «что такое
сумма» и ни одной карточки не касаются: на входе число или текст, на выходе число или
текст. Этап 36 увёз в money.py единицы измерения, а читателей единиц оставил наверху —
это был недобранный хвост, из-за которого следующая механика (торговля) упиралась бы в
единственную зависимость наверх: clean_money читают clean_stock, trader_price, sell_price
и add_stock.

ГРАНИЦА. На момент этапа 39 кошелёк карточки оставался в state.py; этапом 54
split_gold, grant_gold и spend_gold перенесены в dnd/wallet.py. Рядом с корневой
нормализацией остался clean_count — тело у него почти близнец
clean_money, но чистит он ОПЫТ, а опыт не деньги: миграция единиц (×100 по money_version)
его не касается. Та же граница, что у книги заклинаний этапом 38: can_cast отвечает,
cast_spell меняет.

Тела не тронуты, и это доказано тремя способами, ни один из которых не заменяет другой:
дамп ast.dump плюс дословный текст каждого из 4 имён против прошлого коммита (4 из 4,
отличается только строка пути); сверка ВСЕГО ОСТАВШЕГОСЯ в state.py (309 объявлений
против 305: уехало ровно 4, появилось 0, изменилось 0, потеряно фасадных 0);
дифференциальный транскрипт на 445 строк — 28195 байт, один sha256 на прошлом коммите
и на новом дереве.

Этот набор проверяет то, чего сверка деревьев проверить не может — устройство переноса.

A. ФАСАД. state.py остаётся единственной дверью: сервер берёт из него 226 имён, тесты
   ходят через S.*. Перенесённые имена обязаны быть видны в state и обязаны быть ТЕМ ЖЕ
   объектом, иначе правка потолка кошелька доехала бы до одних механик и не доехала бы
   до других.

B. СЛОЙ. У money.py впервые появилась зависимость — dnd/text.py, и она вниз: parse_money
   читает слово игрока через _yo. Ниже слоя буквы нет ничего, так что цикл невозможен по
   построению. Наверх (state, server, content, world) не смотрит ни одна строка.

C. ЕДИНСТВЕННЫЙ ПУТЬ. Потолок кошелька применяется ровно одной функцией: clean_money.
   Второй путь означал бы, что MONEY_MAX соблюдается в одних местах и нет в других —
   ровно тот сорт дублирования, который в уроне лечился единственным apply_hp. Здесь же
   проверяется, что clean_count остался наверху и остался ОТДЕЛЬНОЙ функцией.

D. ГРАНИЦА МЕХАНИКИ. Поле gold правят ровно три функции кошелька и normalize.

E. ДВЕ ВЕТКИ ИМПОРТА. money.py лежит рядом со state.py, поэтому у него законна ветка
   try/except на слое слова. Прямой запуск из каталога dnd проверяется настоящим
   subprocess: ветку выбирает сам Python, чтением такое не ловится.

F. РАБОТА МЕХАНИКИ через фасад: чистка мусора, потолок, раскладка, строка с пропуском
   нулевых разрядов, разбор с единицами и без, round-trip печать→разбор, миграция сейва
   по версии единиц, цена и выкуп, делёж добычи.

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
TMP = tempfile.mkdtemp(prefix="dnd_stage39_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import money, state as S, text as words  # noqa: E402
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


MOVED_NAMES = ["clean_money", "money_parts", "money_line", "parse_money"]
COIN_NAMES = ["COPPER", "SILVER", "ELECTRUM", "GOLD", "PLATINUM", "MONEY_MAX",
              "MONEY_VERSION"]
# Осталось в state.py: всё, что ПРАВИТ карточку, плюс чистка опыта. grant_xp сюда не
# входит намеренно — это метод сервера (команда хоста), а не функция состояния.
STAYED = ["clean_count", "normalize"]
WALLET_MOVED = ["split_gold", "grant_gold", "spend_gold"]


print("=== A. фасад state.py ведёт в dnd/money.py")
names = top_names("dnd/money.py")
check("состав money.py совпал поимённо", names == COIN_NAMES + MOVED_NAMES, names)
# Тот же объект, а не копия: копия означала бы, что правка потолка кошелька не доезжает
# до сервера, который берёт имя из state.
same = [name for name in names
        if hasattr(S, name) and getattr(S, name) is getattr(money, name)]
check("все имена money.py видны в state тем же объектом",
      len(same) == len(names), sorted(set(names) - set(same)))
check("перенесено ровно 4 имени", len(MOVED_NAMES) == 4)
# Фасад — присваивание, а не второе объявление: реэкспорт обязан считаться нулём.
for name in MOVED_NAMES:
    check(f"«{name}» объявлен в пакете ровно один раз", SRC.defs(name) == 1,
          (SRC.defs(name), SRC.module_of(name)))
    check(f"«{name}» живёт в dnd/money.py", SRC.module_of(name) == "dnd/money.py",
          SRC.module_of(name))
check("state.py перенесённых функций больше не объявляет",
      not any(node.name in MOVED_NAMES
              for node in SRC.tree("dnd/state.py").body
              if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))))
# Порядок внутри money.py: money_parts читает GOLD и SILVER, parse_money — все пять
# номиналов, clean_money — потолок. Все они обязаны стоять ВЫШЕ читателей, иначе модуль
# упал бы на импорте. Проверяется номерами строк, а не доверием к глазам (урок этапа 37).
lines = {}
for node in SRC.tree("dnd/money.py").body:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        lines[node.name] = node.lineno
    elif isinstance(node, ast.Assign):
        for target in node.targets:
            if isinstance(target, ast.Name):
                lines[target.id] = node.lineno
check("номиналы объявлены выше читателей",
      max(lines[name] for name in COIN_NAMES) < min(lines[name] for name in MOVED_NAMES),
      (max(lines[name] for name in COIN_NAMES), min(lines[name] for name in MOVED_NAMES)))
check("money_parts объявлен выше money_line, который его зовёт",
      lines["money_parts"] < lines["money_line"])
# Версия единиц входит в СХЕМУ КАРТОЧКИ, и PLAYER_DEFAULTS читает её на импорте. Значит
# фасад обязан стоять выше PLAYER_DEFAULTS — как и на этапе 37 с LOOT_SOURCES.
state_lines = {}
for node in SRC.tree("dnd/state.py").body:
    if isinstance(node, ast.Assign):
        for target in node.targets:
            if isinstance(target, ast.Name):
                state_lines.setdefault(target.id, node.lineno)
check("фасад денег стоит выше PLAYER_DEFAULTS",
      max(state_lines[name] for name in COIN_NAMES + MOVED_NAMES)
      < state_lines["PLAYER_DEFAULTS"],
      (max(state_lines[name] for name in COIN_NAMES + MOVED_NAMES),
       state_lines["PLAYER_DEFAULTS"]))


print("\n=== B. слой денег смотрит только вниз")


def imports_of(path):
    """Модули, от которых зависит файл. Уровень относительного импорта учитывается:
    у «from .text import» module равен «text», и без level импорт выглядел бы плоским."""
    found = set()
    for node in ast.walk(SRC.tree(path)):
        if isinstance(node, ast.ImportFrom):
            found.add(("." * (node.level or 0)) + (node.module or ""))
        elif isinstance(node, ast.Import):
            for alias in node.names:
                found.add(alias.name)
    return found


money_imports = imports_of("dnd/money.py")
# Стандартная библиотека из сравнения выбрасывается по sys.stdlib_module_names: «re» —
# не слой проекта, и перечислять её именами значило бы держать второй список рядом.
inside = {name for name in money_imports
          if name.split(".")[0] not in sys.stdlib_module_names}
check("money.py зависит РОВНО от слоя слова, обеими ветками",
      inside == {".text", "text"}, sorted(money_imports))
check("money.py не зовёт ни state, ни сервер, ни промпт, ни каталог",
      not (inside & {".state", "state", ".server", "server", ".prompt", "prompt",
                     ".content", "content", ".rules", "rules"}), sorted(inside))
check("text.py по-прежнему не зависит ни от чего в dnd",
      not {name for name in imports_of("dnd/text.py")
           if name.split(".")[0] not in sys.stdlib_module_names},
      sorted(imports_of("dnd/text.py")))
# Слово, которым разбирается сумма, — то же самое, которым сравниваются предметы и
# названия мест. Второго не завелось: иначе «5 ЗМ» разбиралось бы по одним правилам Ё/Е,
# а «зелье лечения» по другим.
check("разбор суммы берёт _yo из слоя слова, а не свою копию",
      money._yo is words._yo and SRC.defs("_yo") == 1,
      (SRC.defs("_yo"), SRC.module_of("_yo")))
# Инвариант 2: клиент не знает ни денег, ни их формата — сервер присылает готовую строку.
client_source = SRC.source("ui/client.py")
check("клиент не импортирует dnd", "import dnd" not in client_source
      and "from dnd" not in client_source)
for token in ("money_line", "parse_money", "clean_money", "MONEY_MAX", "MONEY_VERSION"):
    check(f"копии «{token}» в клиенте нет", token not in client_source)
# Строка кошелька собирается в одном месте на всю игру: и промпт, и клиент, и отчёты
# берут готовое money_line. Вторая раскладка на «зм/см/мм» разошлась бы с первой.
coin_words = [module for module, tree in SRC.trees()
              for node in ast.walk(tree)
              if isinstance(node, ast.Constant) and isinstance(node.value, str)
              and node.value.strip() in ("зм", "см", "мм")
              and module != "dnd/money.py"]
check("слова номиналов пишет только dnd/money.py", coin_words == [], coin_words)


print("\n=== C. потолок кошелька применяет ровно одна функция")
# Кто читает MONEY_MAX именем, а не через функцию: два законных места (сами чистилки) и
# ни одного больше. Третье означало бы правило, соблюдаемое по памяти.
#
# Именно ЧТЕНИЕ ИМЕНИ, а не callers_of: MONEY_MAX — константа, её никто не «вызывает»,
# и проверка через callers_of вернула бы пустое множество, то есть проходила бы всегда.
readers = set()
for module, tree in SRC.trees():
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for inner in ast.walk(node):
            if isinstance(inner, ast.Name) and inner.id == "MONEY_MAX":
                readers.add(node.name)
check("MONEY_MAX читают только две чистилки", readers == {"clean_money", "clean_count"},
      sorted(readers))
check("сторож чтения имени умеет ловить (самопроверка)",
      "clean_money" in readers and len(readers) == 2, sorted(readers))
check("clean_count остался в state.py отдельной функцией",
      SRC.module_of("clean_count") == "dnd/state.py" and SRC.defs("clean_count") == 1,
      (SRC.module_of("clean_count"), SRC.defs("clean_count")))
# Опыт чистится своим путём, и это не дубль: миграция единиц кошелька его не касается.
check("опыт чистится clean_count, и зовёт его только сборка сейва",
      SRC.callers_of("clean_count") == {"normalize"},
      sorted(SRC.callers_of("clean_count")))
check("clean_count поле gold не пишет", "clean_count" not in SRC.writers_of("gold"),
      sorted(SRC.writers_of("gold")))


print("\n=== D. граница механики: кошелёк карточки вынесен отдельным слоем")
for name in STAYED:
    check(f"«{name}» остался в dnd/state.py", SRC.module_of(name) == "dnd/state.py",
          SRC.module_of(name))
for name in WALLET_MOVED:
    check(f"«{name}» уехал в dnd/wallet.py", SRC.module_of(name) == "dnd/wallet.py",
          SRC.module_of(name))
check("поле gold правят ровно три места",
      SRC.writers_of("gold") == {"grant_gold", "spend_gold", "normalize"},
      sorted(SRC.writers_of("gold")))
for name in ("grant_gold", "spend_gold", "split_gold"):
    check(f"«{name}» считает через clean_money", "clean_money" in SRC.calls_in(name),
          sorted(SRC.calls_in(name)))
check("money.py карточку не трогает: gold в нём не пишется",
      not any(isinstance(node, ast.Assign)
              and any(isinstance(t, ast.Subscript)
                      and isinstance(t.slice, ast.Constant) and t.slice.value == "gold"
                      for t in node.targets)
              for node in ast.walk(SRC.tree("dnd/money.py"))))
# Миграция единиц (×100) живёт в одном месте — normalize. Второе означало бы, что сейв
# можно домножить дважды, и кошелёк вырос бы в сто раз на ровном месте.
check("версию единиц пишет только normalize",
      SRC.writers_of("money_version") == {"normalize"},
      sorted(SRC.writers_of("money_version")))


print("\n=== E. реестр и две ветки импорта")
listed = set(SRC.files())
walked = {str(p.relative_to(ROOT)).replace(os.sep, "/")
          for p in Path(ROOT, "dnd").rglob("*.py") if "__pycache__" not in p.parts}
check("реестр совпадает с обходом каталога", listed == walked, sorted(listed ^ walked))
check("dnd/money.py в области поиска", "dnd/money.py" in listed)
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
check("денежные имена сервер берёт через фасад",
      {"clean_money", "money_line", "parse_money"} <= rel,
      sorted({"clean_money", "money_line", "parse_money"} - rel))
# Прямой запуск из каталога dnd проверяется ЗАПУСКОМ: расхождение веток ловится только
# настоящим импортом. Проверяются все три — money сам по себе, state и server.
env = dict(os.environ)
env["PYTHONIOENCODING"] = "utf-8"
env["DND_SAVE"] = os.path.join(TMP, "flat.json")
for module in ("money", "state", "server"):
    proc = subprocess.run([sys.executable, "-X", "utf8", "-c",
                           f"import {module}; print({module}.__name__)"],
                          cwd=os.path.join(ROOT, "dnd"), env=env,
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=120)
    check(f"плоский запуск {module}.py из каталога dnd работает",
          proc.returncode == 0, (proc.stderr or "").strip()[-300:])
# И плоская ветка обязана дать РАБОТАЮЩИЙ разбор, а не просто импортироваться: у неё
# другой путь к _yo, и потеря его проявилась бы NameError на первой сумме.
proc = subprocess.run([sys.executable, "-X", "utf8", "-c",
                       "import money; print(money.parse_money('2 зм 5 см'), "
                       "money.money_line(250))"],
                      cwd=os.path.join(ROOT, "dnd"), env=env,
                      capture_output=True, text=True, encoding="utf-8",
                      errors="replace", timeout=120)
check("плоская ветка разбирает и печатает сумму",
      proc.returncode == 0 and proc.stdout.strip() == "250 2 зм 5 см",
      (proc.stdout.strip(), (proc.stderr or "").strip()[-200:]))


print("\n=== F. механика работает через фасад")
check("мусор в сумме честно становится нулём",
      (S.clean_money(-5), S.clean_money(None), S.clean_money(True), S.clean_money("50"),
       S.clean_money(3.0)) == (0, 0, 0, 0, 0),
      (S.clean_money(-5), S.clean_money(True), S.clean_money("50")))
check("потолок кошелька режет, а не переполняется",
      (S.clean_money(S.MONEY_MAX), S.clean_money(S.MONEY_MAX + 1),
       S.clean_money(10 ** 20)) == (S.MONEY_MAX,) * 3,
      S.clean_money(10 ** 20))
check("медяки раскладываются на три номинала",
      (S.money_parts(0), S.money_parts(1), S.money_parts(205), S.money_parts(12345))
      == ((0, 0, 0), (0, 0, 1), (2, 0, 5), (123, 4, 5)),
      (S.money_parts(205), S.money_parts(12345)))
check("нулевые разряды в строке пропускаются",
      (S.money_line(1203), S.money_line(1200), S.money_line(3), S.money_line(0))
      == ("12 зм 3 мм", "12 зм", "3 мм", "пусто"),
      (S.money_line(1203), S.money_line(1200), S.money_line(3), S.money_line(0)))
check("«50» это 50 золотых, а не 50 медяков", S.parse_money("50") == 50 * S.GOLD,
      S.parse_money("50"))
check("единицы разбираются, включая латиницу и электрум",
      (S.parse_money("5зм"), S.parse_money("2 зм 5 см"), S.parse_money("10 pp"),
       S.parse_money("1 эм")) == (500, 250, 10000, 50),
      (S.parse_money("5зм"), S.parse_money("2 зм 5 см"), S.parse_money("10 pp")))
check("не сумма — это None, а не догадка",
      S.parse_money("чушь") is None and S.parse_money("") is None
      and S.parse_money("5 мечей") is None,
      (S.parse_money("чушь"), S.parse_money("5 мечей")))
# Round-trip: печать и разбор — обратные операции. Расхождение означало бы, что игрок
# видит одну сумму, а вводит другую. Ноль законно выпадает: «пусто» числом не разбирается.
broken = [amount for amount in (1, 9, 10, 99, 100, 101, 205, 999, 1000, 1234, 99999,
                                123456, 1000000)
          if S.parse_money(S.money_line(amount)) != amount]
check("строка кошелька разбирается обратно в то же число", not broken, broken)
check("ноль печатается словом и словом же не разбирается",
      S.money_line(0) == "пусто" and S.parse_money("пусто") is None)
# Миграция сейва: версия единиц решает, умножать ли на сто. Признак — версия, а не
# величина суммы: «25» в старом сейве это 25 золотых, в новом 25 медяков.
old = dict(S.new_player(), gold=25)
old.pop("money_version", None)
state = dict(S.default_state(), players={"Аня": old})
S.normalize(state)
done = state["players"]["Аня"]
check("старый сейв домножается на сто ровно один раз",
      (done["gold"], done["money_version"], S.money_line(done["gold"]))
      == (2500, S.MONEY_VERSION, "25 зм"),
      (done["gold"], done["money_version"]))
S.normalize(state)
check("повторная загрузка кошелёк не раздувает",
      state["players"]["Аня"]["gold"] == 2500, state["players"]["Аня"]["gold"])
fresh = dict(S.new_player(), gold=25, money_version=S.MONEY_VERSION)
state = dict(S.default_state(), players={"Боря": fresh})
S.normalize(state)
check("новый сейв остаётся в медяках", state["players"]["Боря"]["gold"] == 25,
      state["players"]["Боря"]["gold"])
# Цена и выкуп: обе считаются от clean_money, и обе через каталог. Половина по DMG,
# трофей вчетверо дешевле книжной цены.
check("выкуп — половина книжной цены, трофей — четверть",
      (S.sell_price("короткий меч"), S.sell_price("короткий меч", True))
      == (S.item_info("короткий меч")["price"] // 2,
          S.item_info("короткий меч")["price"] // 4),
      (S.sell_price("короткий меч"), S.sell_price("короткий меч", True)))
check("вещь вне каталога не выкупается", S.sell_price("бластер") == 0)
check("минимум один медяк за вещь с ценой",
      S.sell_price("факел") >= S.COPPER, S.sell_price("факел"))
# Кошелёк карточки: пополнение, списание всё-или-ничего, делёж с остатком первому.
buyer = dict(S.new_player(), gold=1000)
check("пополнение отдаёт, сколько легло", S.grant_gold(buyer, 500) == 500)
check("отрицательное пополнение ничего не отнимает",
      S.grant_gold(buyer, -100) == 0 and buyer["gold"] == 1500, buyer["gold"])
paid = S.spend_gold(buyer, 2000)
check("нехватка денег — отказ без списания",
      paid["ok"] is False and paid["short"] == 500 and buyer["gold"] == 1500, paid)
paid = S.spend_gold(buyer, 1500)
check("списание всё-или-ничего", paid["ok"] and paid["left"] == 0 == buyer["gold"], paid)
check("делёж поровну, остаток первому",
      S.split_gold(7, ["А", "Б"]) == {"А": 4, "Б": 3}, S.split_gold(7, ["А", "Б"]))
# Монет меньше, чем участников: делить нечего, и всё уходит первому целиком. Нулевые доли
# в ответ не попадают — «Б получил 0 медяков» это не выдача, а шум в объявлении сервера.
check("монет меньше, чем участников — всё первому, без нулевых долей",
      S.split_gold(2, ["А", "Б", "В"]) == {"А": 2},
      S.split_gold(2, ["А", "Б", "В"]))
# Полка лавки: цены на ней тоже идут через clean_money — то есть перенос обязан быть
# незаметен для торговли, которая поедет следующей.
shop = {"name": "Гарен", "city": "Эль", "place": "рынок", "trade": "кузнец",
        "stock": [], "visited": 0}
S.stock_trade(shop, "кузнец", "городок")
check("на полке кузнеца есть ядро ремесла",
      {"кинжал", "короткий меч", "кожаный доспех"}
      <= {line["name"] for line in shop["stock"]},
      [line["name"] for line in shop["stock"]])
check("цена товара берётся из каталога и печатается словами",
      (S.trader_price(shop, "короткий меч"),
       S.money_line(S.trader_price(shop, "короткий меч")))
      == (S.item_info("короткий меч")["price"], "10 зм"),
      (S.trader_price(shop, "короткий меч"),
       S.money_line(S.trader_price(shop, "короткий меч"))))

print()
if bad:
    print(f"ЭТАП 39: ПРОВАЛОВ {len(bad)}")
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print(f"этап 39: все проверки прошли ({TMP})")
