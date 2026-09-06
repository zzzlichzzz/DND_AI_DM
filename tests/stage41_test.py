"""Этап 41: журнал знаний отряда вынесен из state.py в dnd/journal.py.

Требование пользователя дословно: «теперь можно продолжать таким же способом переносить и
другие файлы механики в state.py в свои отдельные скрипты и места по папкам… правила те же,
чтобы проверки работали и код не был никак изменён, а так же всё работало так же как и до
рефакторинга».

Перенесено 11 имён — 5 пределов и 6 функций — целиком в dnd/journal.py: схема записи
{text, knows, round}, обрезка длинной записи по границе предложения, основы слов и
сравнение записей «одно и то же, сказанное иначе», склейка повторов в пределах одного
адресата и выборка записей, которые вправе видеть конкретный игрок.

ПОЧЕМУ МОДУЛЬ ВЕРХНЕГО УРОВНЯ. У журнала ровно одна зависимость — слой русского слова
(dnd/text.py): `_yo`, потому что Ё и Е одна буква, и `_round_number` для номера раунда. Ни
каталога, ни бестиария, ни карты края он не знает, поэтому dnd/content и dnd/world ему не
дом: журнал — не справочник о мире и не имя места, а память ПАРТИИ. Тот же дом и по той же
причине, что у dnd/money.py (этап 39): одна дверь вниз, к слову.

ГРАНИЦА. Уехало всё, что отвечает «что записано, кто это знает и одно ли это с прежней
записью». Осталось в state.py: normalize (пишет поле state["knowledge"] и режет его по
пределу при сборке сейва) и ВСЯ ШКАЛА СОБЫТИЙ — clean_events, trim_events, _migrate_digest
с их пределами. Событие отвечает на другой вопрос: «что случилось и когда», у него свой
бюджет символов (digest_max_chars) и своя миграция старого сейва. Механику выбирают по
вопросу, а не по соседству в файле — то же правило, что развело кошелёк и цены на этапах
39-40.

Дословность тел доказана ВНЕ этого набора тремя способами (дамп AST и дословный текст всех
11 имён против дерева до переноса: 11 из 11; сверка ВСЕГО оставшегося в state.py: 468
объявлений против 468, уехало 11, появилось 0, расхождений в телах 0; дифференциальный
транскрипт на 371 строку с одним sha256 на обоих деревьях). Здесь проверяется то, чего
сверка деревьев проверить не может, — устройство переноса и работа механики через фасад.

A. СОСТАВ И ФАСАД. Все 11 имён видны в state.py и обязаны быть ТЕМ ЖЕ объектом: копия
   означала бы, что правка предела доехала до одних механик и не доехала до других.

B. СЛОЙ. Зависимость ровно одна и вниз: dnd/text.py. Наверх (state, server, prompt, parse)
   не смотрит ни одна строка, и ни один модуль НИЖЕ журнала на него не смотрит.

C. ЕДИНСТВЕННЫЙ ПУТЬ. Пересказы склеивает один _same_fact, основы считает один
   _fact_stems, форму записи приводит один clean_knowledge — и каждый предел читает ровно
   то правило, которому он принадлежит.

D. ГРАНИЦА МЕХАНИКИ. В dnd/journal.py нет ни одной записи в поля карточки (gold, inventory,
   hp, conditions) и ни одного вызова кошелька, сумки и урона: правятся только ключи самой
   записи журнала — text, knows, round. Шкала событий осталась в state.py целиком.

E. ДВЕ ВЕТКИ ИМПОРТА. journal.py лежит рядом со state.py, поэтому у него законна ветка
   try/except с плоским путём. Проверяется настоящим subprocess: ветку выбирает сам Python,
   чтением такое не ловится (урок этапа 35).

F. РАБОТА МЕХАНИКИ через фасад: обрезка по границе предложения и жёсткий срез, чистка
   мусора и схема записи, основы с Ё/Е, склейка пересказов, ЗАЩИТА ТАЙНЫ (личные блоки
   разных игроков не склеиваются), потолок журнала со счётчиком вытеснения, выборка по
   адресату с признаком тайности и сборка сейва целиком.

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
TMP = tempfile.mkdtemp(prefix="dnd_stage41_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import journal, state as S, text as words  # noqa: E402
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

    «from . import journal» имени модуля в module не держит вовсе — оно лежит в списке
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

    Нужно отдельно от SRC.callers_of: предел не зовут, его читают, а «сколько мест знает
    про потолок журнала» — тот же вопрос единственного пути, что и «кто зовёт склейку».
    Фасадное присваивание чтением не считается: справа от знака стоит journal.Имя, то есть
    Attribute, а не Name."""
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

    Строгая проверка слоя, сильнее поиска слов по тексту: потянись журнал хоть за одним
    именем из state.py — за clean_events, за сумкой, за кошельком, — оно всплывёт здесь,
    как бы ни было написано. Локальные переменные, аргументы и встроенные имена снимаются:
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


# Порядок здесь тот же, что в файле, и он не алфавитный намеренно: каждый предел стоит
# ВПЛОТНУЮ к тому правилу, которое его читает, — потолок журнала и длина записи над
# чисткой, три предела сравнения над основами. Список сверяется с фактическим составом
# модуля: расхождение краснеет и требует решения, а не подгоняется под факт
# (правило «считать по факту», MEASUREMENTS 5.2).
MOVED = ["KNOWLEDGE_LIMIT", "FACT_CHARS", "_trim_fact", "clean_knowledge", "FACT_WORD_MIN",
         "FACT_STEM", "FACT_WORDS_FOR_FUZZY", "_fact_stems", "_same_fact", "merge_knowledge",
         "knowledge_for"]
MOVED_CONSTS = ["KNOWLEDGE_LIMIT", "FACT_CHARS", "FACT_WORD_MIN", "FACT_STEM",
                "FACT_WORDS_FOR_FUZZY"]
MOVED_FUNCS = ["_trim_fact", "clean_knowledge", "_fact_stems", "_same_fact", "merge_knowledge",
               "knowledge_for"]
# Осталось в state.py: сборка сейва целиком и ШКАЛА СОБЫТИЙ со своими пределами.
STAYED = ["normalize", "clean_events", "trim_events", "_migrate_digest", "EVENTS_LIMIT",
          "EVENT_CHARS", "EVENT_ASK_CHARS"]

print("=== A. состав модуля и фасад state.py")
names = top_names("dnd/journal.py")
check("в dnd/journal.py ровно 11 имён верхнего уровня", len(names) == 11, len(names))
check("состав модуля поимённо и в том же порядке, что в файле", names == MOVED, names)
check("пределов 5, функций 6",
      len(MOVED_CONSTS) == 5 and len(MOVED_FUNCS) == 6 and
      sorted(MOVED_CONSTS + MOVED_FUNCS) == sorted(MOVED), len(MOVED))
missing = [name for name in MOVED if not hasattr(S, name)]
check("все 11 имён видны через фасад dnd.state", not missing, missing)
other = [name for name in MOVED if getattr(S, name, None) is not getattr(journal, name)]
check("и видны ТЕМ ЖЕ объектом, а не копией", not other, other)
wrong_home = {name: SRC.module_of(name) for name in MOVED
              if SRC.module_of(name) != "dnd/journal.py"}
check("дом каждого имени — dnd/journal.py", not wrong_home, wrong_home)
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
check("все 11 имён стоят в фасаде присваиванием", set(MOVED) <= facade,
      sorted(set(MOVED) - facade))
# Фасад «Имя = journal.Имя» ТИХО перекрыл бы одноимённую функцию state.py (или был бы
# перекрыт ею — по порядку строк), и сервер получил бы не то тело, которое читает человек.
# Считается по факту состава файлов, а не по списку (урок пробы на отказ этапа 40).
collisions = sorted(set(names) & (state_declared - set(MOVED)))
check("ни одно имя журнала не двойник имени из state.py", not collisions, collisions)
stayed_home = {name: SRC.module_of(name) for name in STAYED
               if SRC.module_of(name) != "dnd/state.py"}
check("сборка сейва и вся шкала событий остались в state.py", not stayed_home, stayed_home)
importers = sorted(path for path in SRC.files()
                   if any(name.endswith("journal") for name in imports_of(path))
                   and path != "dnd/journal.py")
check("дверь одна: журнал импортирует только dnd/state.py", importers == ["dnd/state.py"],
      importers)
state_readers = {owner for name in MOVED for owner in readers_of(name)
                 if owner not in ("<модуль dnd/journal.py>",)
                 and SRC.module_of(owner if SRC.defs(owner) else "normalize") == "dnd/state.py"}
check("в state.py журнальные имена читает только normalize", state_readers == {"normalize"},
      sorted(state_readers))

print("\n=== B. слой: журнал стоит НАД словом и больше ни над чем")
deps = inside_only("dnd/journal.py")
check("зависимость ровно одна и это слой слова", deps == {".text", "text"}, sorted(deps))
check("наверх не смотрит никто: ни state, ни сервер, ни промпт, ни разбор, ни правила",
      not (deps & {".state", "state", ".server", "server", ".prompt", "prompt", ".parse",
                   "parse", ".rules", "rules", ".config", "config", "."}), sorted(deps))
check("справочники журналу не нужны вовсе: ни каталог, ни бестиарий, ни карта края",
      not any("content" in name or "world" in name or "money" in name for name in deps),
      sorted(deps))
check("слой слова сам ни от чего не зависит — путь кончается", inside_only("dnd/text.py") == set(),
      sorted(inside_only("dnd/text.py")))
check("слово взято тем же объектом, а не переписано рядом",
      journal._yo is words._yo and journal._round_number is words._round_number)
below = {path: sorted(inside_only(path)) for path in SRC.files()
         if path not in ("dnd/journal.py", "dnd/state.py")
         and any(name.endswith("journal") for name in imports_of(path))}
check("ни один модуль НИЖЕ журнала на него не смотрит", not below, below)
client = SRC.source("ui/client.py") if "ui/client.py" in SRC.files() else \
    open(os.path.join(ROOT, "ui", "client.py"), encoding="utf-8").read()
check("клиент не импортирует dnd вовсе", "import dnd" not in client)
copies = [name for name in MOVED if name in client]
check("и не держит копий журнальных имён: панель знаний живёт с того, что прислал сервер",
      not copies, copies)

print("\n=== C. единственный путь")
check("форму записи приводит один clean_knowledge",
      SRC.callers_of("clean_knowledge") == {"knowledge_for", "merge_knowledge", "normalize"},
      sorted(SRC.callers_of("clean_knowledge")))
check("обрезку зовёт только чистка", SRC.callers_of("_trim_fact") == {"clean_knowledge"},
      sorted(SRC.callers_of("_trim_fact")))
check("основы слов считает только сравнение", SRC.callers_of("_fact_stems") == {"_same_fact"},
      sorted(SRC.callers_of("_fact_stems")))
check("пересказ узнаёт только склейка", SRC.callers_of("_same_fact") == {"merge_knowledge"},
      sorted(SRC.callers_of("_same_fact")))
check("склейку сервер зовёт из трёх мест: раунд, /know и лавка",
      SRC.callers_of("merge_knowledge") == {"_resolve_round", "add_fact", "open_trader"},
      sorted(SRC.callers_of("merge_knowledge")))
check("выборку по адресату — из трёх: сейв игроку, /forget и отчёт",
      SRC.callers_of("knowledge_for") == {"forget_fact", "knowledge_report", "state_for"},
      sorted(SRC.callers_of("knowledge_for")))
# Предел читает ровно то правило, которому он принадлежит: разъехавшийся второй читатель
# означал бы, что у одного потолка два закона (то же, что проверялось у MONEY_MAX на 39).
check("длину записи читает только чистка", readers_of("FACT_CHARS") == {"clean_knowledge"},
      sorted(readers_of("FACT_CHARS")))
check("порог слова и длину основы читают только основы",
      readers_of("FACT_WORD_MIN") == {"_fact_stems"} == readers_of("FACT_STEM"),
      (sorted(readers_of("FACT_WORD_MIN")), sorted(readers_of("FACT_STEM"))))
check("порог нечёткого сравнения читает только сравнение",
      readers_of("FACT_WORDS_FOR_FUZZY") == {"_same_fact"},
      sorted(readers_of("FACT_WORDS_FOR_FUZZY")))
# Потолок журнала знают три места, и это не разъезд: склейка режет при добавлении, normalize
# при сборке сейва, а context_report показывает хосту «записей 12 из 40». Первые два — один
# закон в двух точках входа, третий вообще не правит журнал.
check("потолок журнала читают ровно три места",
      readers_of("KNOWLEDGE_LIMIT") == {"merge_knowledge", "normalize", "context_report"},
      sorted(readers_of("KNOWLEDGE_LIMIT")))
check("саму запись журнала правит только склейка",
      SRC.writers_of("text") == {"merge_knowledge"} and SRC.writers_of("knows") == {"merge_knowledge"},
      (sorted(SRC.writers_of("text")), sorted(SRC.writers_of("knows"))))

print("\n=== D. граница механики")
keys = subscript_keys("dnd/journal.py")
check("журнал правит только ключи самой записи: text, knows, round",
      keys == {"text", "knows", "round"}, sorted(keys))
card = [key for key in ("gold", "inventory", "equipped", "hp", "mana", "conditions", "stats",
                        "traders", "battle", "events") if key in keys]
check("ни одного поля карточки и ни одного чужого куска сейва журнал не пишет", not card, card)
forbidden = {"grant_gold", "spend_gold", "apply_items", "apply_hp", "sync_derived",
             "add_condition", "normalize", "clean_events", "trim_events", "save_state"}
# Вызовы ищутся по ВСЕМУ файлу и вместе с точкой: `state.clean_events(...)` — такой же вызов,
# как `clean_events(...)`. Обход по списку своих функций слепнет дважды — на точке и на любой
# НОВОЙ функции в модуле; проба на отказ этапа 41 прошла ровно в эту щель, как чёрный список
# слоёв на `from . import` этапом раньше.
called = set()
for node in ast.walk(SRC.tree("dnd/journal.py")):
    if isinstance(node, ast.Call):
        if isinstance(node.func, ast.Name):
            called.add(node.func.id)
        elif isinstance(node.func, ast.Attribute):
            called.add(node.func.attr)
check("и не зовёт ни кошелёк, ни сумку, ни урон, ни сборку сейва, ни шкалу событий",
      not (called & forbidden), sorted(called & forbidden))
check("журнал не тянется ни за одним именем из state.py и ниоткуда сверху",
      foreign_names("dnd/journal.py") == set(), sorted(foreign_names("dnd/journal.py")))
check("поле journal-а в сейве собирает normalize", "normalize" in SRC.writers_of("knowledge"),
      sorted(SRC.writers_of("knowledge")))

print("\n=== E. две ветки импорта и реестр")
check("реестр видит новый модуль без правки списков вручную",
      "dnd/journal.py" in SRC.files(), len(SRC.files()))
branches = []
for chunk in SRC.source("dnd/server.py").split("state import")[1:]:
    head = chunk.split(")")[0]
    branches.append({word.strip(" ,()\n\\") for word in head.replace("\n", " ").split(",")
                     if word.strip(" ,()\n\\")})
check("у сервера две ветки импорта state", len(branches) == 2, len(branches))
if len(branches) == 2:
    check("списки имён в ветках совпадают", branches[0] == branches[1],
          sorted(branches[0] ^ branches[1]))
    check("журнальные имена сервер берёт из фасада, а не из dnd.journal напрямую",
          {"KNOWLEDGE_LIMIT", "merge_knowledge", "knowledge_for"} <= branches[0] and
          "journal" not in inside_only("dnd/server.py"),
          sorted(inside_only("dnd/server.py") & {"journal", ".journal"}))
FLAT = ("import journal;"
        "got, dropped = journal.merge_knowledge([], [{'text': 'Амулет проклят',"
        " 'knows': [], 'round': 2}]);"
        "print(len(got), got[0]['round'], journal.KNOWLEDGE_LIMIT,"
        " len(journal._fact_stems('Амулёт проклят')))")
env = dict(os.environ, PYTHONIOENCODING="utf-8")
flat = subprocess.run([sys.executable, "-X", "utf8", "-c", FLAT],
                      cwd=os.path.join(ROOT, "dnd"), capture_output=True, text=True,
                      encoding="utf-8", env=env, timeout=120)
check("плоский запуск journal.py работает и считает то же самое",
      flat.returncode == 0 and flat.stdout.strip() == "1 2 40 2",
      (flat.returncode, flat.stdout.strip(), flat.stderr.strip()[-200:]))
for module in ("state", "server"):
    done = subprocess.run([sys.executable, "-X", "utf8", "-c", f"import {module}"],
                          cwd=os.path.join(ROOT, "dnd"), capture_output=True, text=True,
                          encoding="utf-8", env=env, timeout=120)
    check(f"плоский запуск {module}.py по-прежнему поднимается", done.returncode == 0,
          done.stderr.strip()[-200:])

print("\n=== F. работа механики через фасад")
LONG = ("Отряд нашёл в подвале сундук с бумагами старого приказчика. Бумаги описывают "
        "тайный ход под рекой. Ход выводит к башне, но его затопило весной.")
check("короткая запись не режется вовсе", S._trim_fact("Амулет проклят", 300) == "Амулет проклят")
soft = S._trim_fact("а" * 40 + ". " + "б" * 40, 60)
check("режет по границе предложения, если она не дальше трети от лимита",
      soft == "а" * 40 + "." and len(soft) <= 60, soft[-5:])
hard = S._trim_fact("Кратко. " + "а" * 100, 60)
check("жёсткий срез, если точка отступает слишком далеко",
      hard == ("Кратко. " + "а" * 100)[:60] and not hard.endswith("."), hard[-5:])
check("закрывающая кавычка после точки остаётся",
      S._trim_fact("Он сказал: «беги.» " + "а" * 100, 24) == "Он сказал: «беги.»",
      S._trim_fact("Он сказал: «беги.» " + "а" * 100, 24))
check("длинный пересказ не длиннее предела и кончается фразой",
      len(S._trim_fact(LONG, 100)) <= 100 and S._trim_fact(LONG, 100).endswith("."),
      S._trim_fact(LONG, 100))
entry = S.clean_knowledge([{"text": "  Амулет   проклят  ", "knows": ["Мира", "Мира", "", None,
                                                                     "Гром"], "round": 7}])
check("чистка даёт ровно схему {text, knows, round}",
      len(entry) == 1 and set(entry[0]) == {"text", "knows", "round"}, entry)
check("пробелы схлопываются, знающие сортируются и не повторяются",
      entry[0]["text"] == "Амулет проклят" and entry[0]["knows"] == ["Гром", "Мира"], entry[0])
check("номер раунда идёт через слой слова", entry[0]["round"] == 7, entry[0]["round"])
check("мусор выбрасывается молча",
      S.clean_knowledge([None, 5, "строка", {}, {"text": ""}, {"text": "  "},
                         {"knows": ["Гром"]}]) == [], S.clean_knowledge([None, 5]))
check("не список — пустой журнал", S.clean_knowledge("мусор") == [] == S.clean_knowledge(None))
check("запись длиннее предела обрезается по FACT_CHARS",
      len(S.clean_knowledge([{"text": "я" * 500, "round": 1}])[0]["text"]) == S.FACT_CHARS)
check("чистка потолка НЕ применяет: вытеснение считает склейка",
      len(S.clean_knowledge([{"text": f"Факт {i}", "round": i}
                             for i in range(S.KNOWLEDGE_LIMIT + 20)])) == S.KNOWLEDGE_LIMIT + 20)
check("Ё и Е — одна буква",
      S._fact_stems("Амулёт проклят") == S._fact_stems("амулет ПРОКЛЯТ"),
      sorted(S._fact_stems("Амулёт проклят")))
check("слова короче порога в основы не идут",
      S._fact_stems("он был там у нас") == set(), sorted(S._fact_stems("он был там у нас")))
check("основа усечена по FACT_STEM",
      all(len(stem) <= S.FACT_STEM for stem in S._fact_stems("приказчик разговаривал")),
      sorted(S._fact_stems("приказчик разговаривал")))
check("пересказ теми же словами — одна запись",
      S._same_fact("Амулет проклят", "проклят амулет"))
check("подробнее прежнего — тоже одна",
      S._same_fact("Амулет проклят", "Аня подслушала, что амулет проклят"))
check("разные записи не склеиваются",
      not S._same_fact("Мост сгорел весной", "Ключ от южных ворот у писаря"))
check("запись из одной значимой основы сравнивается только точно",
      S._same_fact("Ключ", "Ключ") and not S._same_fact("Ключ", "Ключ от ворот"))
base = [{"text": "Амулет проклят", "knows": [], "round": 2}]
got, dropped = S.merge_knowledge(base, [{"text": "Амулет проклят и жжёт руку", "knows": [],
                                         "round": 9}])
check("у склеенной записи остаётся подробная формулировка",
      len(got) == 1 and got[0]["text"] == "Амулет проклят и жжёт руку", got)
check("а раунд остаётся ПЕРВЫЙ: журнал про «когда я узнал»", got[0]["round"] == 2, got[0])
zero, _ = S.merge_knowledge([{"text": "Амулет проклят", "knows": [], "round": 0}],
                            [{"text": "Амулет проклят", "knows": [], "round": 5}])
check("нулевой раунд старого сейва получает время от первого пересказа",
      zero[0]["round"] == 5, zero[0])
public, _ = S.merge_knowledge([{"text": "Амулет проклят", "knows": ["Мира"], "round": 2}],
                             [{"text": "Амулет проклят", "knows": [], "round": 6}])
check("общая запись поглощает личную: известное всем известно и ему",
      len(public) == 1 and public[0]["knows"] == [], public)
secret, _ = S.merge_knowledge([{"text": "личный блок для Ани", "knows": ["Аня"], "round": 1}],
                             [{"text": "личный блок для Бориса", "knows": ["Борис"],
                               "round": 1}])
check("ЗАЩИТА ТАЙНЫ: личные блоки разных игроков не склеиваются",
      len(secret) == 2 and [rec["knows"] for rec in secret] == [["Аня"], ["Борис"]], secret)
apart, _ = S.merge_knowledge([{"text": "Амулет проклят", "knows": [], "round": 1}],
                            [{"text": "Мост сгорел весной", "knows": [], "round": 2}])
check("разные записи ложатся рядом", len(apart) == 2, [rec["text"] for rec in apart])
check("мусор в добавке ничего не портит",
      S.merge_knowledge(base, [None, "", {"text": ""}, 7])[0] == base)
# Записи для потолка нарочно с ОДНОЙ значимой основой на каждую: «Запись 7» — это «запис»,
# а число короче FACT_WORD_MIN и в основы не идёт. Одна основа значит сравнение только
# точное, и записи остаются разными. Взял было «Факт номер 7» — и все шестьдесят склеились
# в одну: у них совпадают обе основы («факт», «номер»), то есть для механики это один и тот
# же пересказ. Проверка ниже это и закрепляет: сперва пересказы, потом потолок.
same, _ = S.merge_knowledge([], [{"text": f"Факт номер {i}", "knows": [], "round": i}
                                 for i in range(60)])
check("шестьдесят пересказов с теми же основами — одна запись, а не шестьдесят",
      len(same) == 1, [rec["text"] for rec in same])
many = [{"text": f"Запись {i}", "knows": [], "round": i}
        for i in range(S.KNOWLEDGE_LIMIT + 20)]
full, lost = S.merge_knowledge([], many)
check("потолок журнала соблюдён, вытеснение посчитано",
      len(full) == S.KNOWLEDGE_LIMIT and lost == 20, (len(full), lost))
check("вытесняется НАЧАЛО, свежее остаётся",
      full[0]["text"] == "Запись 20" and full[-1]["text"] == f"Запись {len(many) - 1}",
      (full[0]["text"], full[-1]["text"]))
JOURNAL = [{"text": "Амулет проклят", "knows": [], "round": 1},
           {"text": "Мира читала руны", "knows": ["Мира"], "round": 2},
           {"text": "Гром слышал стук", "knows": ["Гром"], "round": 3}]
mine = S.knowledge_for(JOURNAL, "Гром")
check("игрок видит общее и своё, но не чужое",
      [rec["text"] for rec in mine] == ["Амулет проклят", "Гром слышал стук"], mine)
check("и видит, что именно знает в одиночку",
      [rec["secret"] for rec in mine] == [False, True] and set(mine[0]) ==
      {"text", "secret", "round"}, mine)
check("посторонний видит только общее",
      [rec["text"] for rec in S.knowledge_for(JOURNAL, "Ольша")] == ["Амулет проклят"],
      S.knowledge_for(JOURNAL, "Ольша"))
check("мусорный журнал никому ничего не показывает",
      S.knowledge_for([None, "", {"text": ""}], "Гром") == [])
save = {"round": 3, "story": "Отряд в подвале.", "players": {},
        "knowledge": [None, {"text": "  Амулет   проклят ", "knows": ["Мира", "Мира"],
                             "round": "семь"}, {"text": ""}] + many,
        "events": [{"title": "Нашли сундук", "outcome": "успех", "from": 1, "to": 2}, None]}
done = S.normalize(dict(save))
check("normalize чистит журнал и режет его по потолку",
      len(done["knowledge"]) == S.KNOWLEDGE_LIMIT, len(done["knowledge"]))
check("и приводит записи к схеме",
      all(set(rec) == {"text", "knows", "round"} for rec in done["knowledge"]),
      done["knowledge"][0])
check("шкала событий рядом не пострадала",
      done["events"] == [{"title": "Нашли сундук", "outcome": "успех", "from": 1, "to": 2}],
      done["events"])
check("normalize дважды даёт то же самое", S.normalize(dict(done)) == done)
old = S.normalize({"round": 1, "digest": "Отряд шёл лесом.", "knowledge": []})
check("миграция старого сейва с digest на месте: событие, а не запись журнала",
      old["knowledge"] == [] and old["events"] and old["events"][0]["title"], old["events"])

print()
if bad:
    print("ПРОВАЛЕНО:")
    for name in bad:
        print("  -", name)
    sys.exit(1)
print(f"этап 41: все проверки прошли ({TMP})")
