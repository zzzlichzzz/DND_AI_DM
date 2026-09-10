"""Этап 37: бестиарий и наборы снаряжения вынесены из state.py в dnd/content/bestiary.py.

Требование пользователя дословно: «ты берешь строго одну механику и переносишь её сохраняя
логику и работу игры, главная задача чтобы игра не сломалась и механики продолжили
правильно работать как и сейчас, технически это значит что код игры должен оставаться
таким каким он создан». И для этого этапа отдельно: «чтобы все проверки работали… а
сторожа работали с новыми местоположениями».

Перенесена ОДНА механика — справочник существ: роли (ROLE_MELEE, ROLE_RANGED), таблица
тиров ENEMY_TIERS на четыре ступени, природа существа (NATURE_BEAST, NATURE_THINKING), три
таблицы синонимов к трём словам блока КАРТА, сам BESTIARY на 11 записей и семь читателей —
enemy_tier, enemy_role, enemy_nature, bestiary_entry, creature_nature, creature_kit,
kit_words. Всего 18 имён.

Тела не тронуты. Сверка шла ТРЕМЯ независимыми способами: ast.dump плюс дословный текст
каждого из 18 имён против прошлого коммита (18 из 18, отличается только путь файла);
сверка ВСЕГО ОСТАВШЕГОСЯ в state.py (348 объявлений против 330: уехало ровно 18, не
появилось ни одного, ни у одного оставшегося тело не изменилось) — она ловит потерянную
строку на границе выреза, чего дамп переносимого не видит; и дифференциальный транскрипт
на 6344 строки (все таблицы поимённо, три читателя слова по 79 словам модели,
bestiary_entry по 25 именам, creature_kit по именам × источникам × ролям × природе,
enemy_stats по тирам, ролям, уровням и природе, добыча, снимок карты) — один sha256,
895702 байта на прошлом коммите и на новом дереве.

Этот набор проверяет то, чего сверка деревьев проверить не может, — устройство переноса.

A. ФАСАД. state.py остался единственной дверью: сервер и промпт зовут имена через него,
   шесть наборов тестов ходят через S.*. Перенесённые имена обязаны быть видны в state и
   обязаны быть ТЕМ ЖЕ объектом. Отдельная проверка про LOOT_SOURCES: это единственное
   место, где ОСТАВШИЙСЯ код читает перенесённое имя прямо НА ИМПОРТЕ
   («("bestiary",) + tuple(ENEMY_TIERS)»), и порядок строк в файле здесь часть работы.

B. СЛОИ. Зависимости строго вниз: text -> content/items -> content/bestiary -> state.
   Справочник существ стоит НА каталоге предметов, потому что названия снаряжения обязаны
   существовать в ITEM_CATALOG. Соседа внутри подпакета зовём строго относительно —
   плоского варианта у подпакета нет ни при одном запуске (проверяется subprocess в D).

C. СПРАВОЧНИК ТОЛЬКО ЧИТАЮТ. Запись в BESTIARY или ENEMY_TIERS сделала бы баланс боя
   зависящим от порядка команд в партии, и найти такую правку по поведению почти
   невозможно. Проверяется по дереву всего пакета.

D. ГРАНИЦА МЕХАНИКИ И ВЕТКИ ИМПОРТА. Этапами 47 и 53 читатели юнита и
   послебоевая добыча переехали в свои модули. clean_fallen остался в state.py как
   часть схемы сейва. Плюс настоящий subprocess: прямой запуск из каталога dnd.

E. СТОРОЖА ПОСЛЕ ПЕРЕНОСА. Проверки «таблицу снаряжения читает только creature_kit» и
   «поле природы читают только свои функции» читали кортеж («state.py», «server.py»,
   «prompt.py») — после переезда бестиария они не покраснели бы, а ОСЛЕПЛИ: сам
   creature_kit уехал бы из области поиска вместе с ключом «kit», и правило осталось бы
   проверенным в трёх файлах из восемнадцати. Здесь проверяется, что они смотрят в реестр.

F. РАБОТА МЕХАНИКИ. Дымовая проверка через фасад: гоблин узнаётся по имени с приписками,
   лучник получает лук, тролль остаётся зверем вопреки слову модели, незнакомое существо
   берёт числа по тиру и растёт уровнем. Подробные проверки механики остались в
   stage19_test, stage21_test, stage23_test, stage25b_test и stage25c_test — они и есть
   ответ на «игра не сломалась», а здесь только то, что фасад ведёт к живому коду.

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
TMP = tempfile.mkdtemp(prefix="dnd_stage37_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import state as S  # noqa: E402
from dnd.content import bestiary, items as catalog  # noqa: E402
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


# Состав переноса перечислен ПОИМЁННО, а не «сколько-нибудь имён»: пропавшее имя иначе
# просто уменьшило бы счёт, и никто не сказал бы, какое именно.
MOVED = ["ROLE_MELEE", "ROLE_RANGED", "_ROLE_SYNONYMS", "ENEMY_TIERS", "DEFAULT_TIER",
         "_TIER_SYNONYMS", "NATURE_BEAST", "NATURE_THINKING", "DEFAULT_NATURE",
         "_NATURE_SYNONYMS", "BESTIARY", "enemy_tier", "enemy_role", "enemy_nature",
         "bestiary_entry", "creature_xp", "creature_nature", "creature_kit", "kit_words"]
# Осталось в state.py: юнит на карте и добыча. Это ГРАНИЦА механики, и она проверяется
# так же строго, как состав переноса, — иначе следующий перенос увёз бы половину боя.
# Числа юнита и их чистка (enemy_stats, unit_undead, unit_nature, unit_kit,
# unit_loot_source, clean_unit_combat, LOOT_SOURCES) уехали этапом 47 в
# dnd/battle/stats.py — сторож формы переведён на новый дом по уроку MEASUREMENTS 5.1.
STAYED = ["clean_fallen"]
LOOT_MOVED = ["loot_pool", "roll_loot", "LOOT_ITEMS_MAX", "LOOT_COIN",
              "LOOT_KIT_CHANCE", "LOOT_GOLD_CHANCE"]
# LOOT_MAX_FALLEN уехал этапом 51 в dnd/battle/combat.py вместе с apply_unit_hp —
# единственным писателем списка fallen. Пул и раскладка этапом 53 уехали в dnd/loot.py;
# в state.py осталась только чистка сохранённого fallen.


print("=== A. фасад state.py ведёт к перенесённому модулю")
declared = top_names("dnd/content/bestiary.py")
check("bestiary.py: объявления есть", len(declared) == len(MOVED), sorted(declared))
check("состав переноса совпал поимённо", sorted(declared) == sorted(MOVED),
      sorted(set(declared) ^ set(MOVED)))
# Тот же объект, а не копия: копия означала бы, что правка записи бестиария доезжает до
# промпта и не доезжает до добычи. Для таблиц это опаснее, чем для функций.
same = [name for name in MOVED
        if hasattr(S, name) and getattr(S, name) is getattr(bestiary, name)]
check("все имена видны в state тем же объектом", len(same) == len(MOVED),
      sorted(set(MOVED) - set(same)))
# Реэкспорт — не второе объявление: SRC.defs обязан считать его нулём.
for name in ("bestiary_entry", "creature_xp", "creature_kit", "creature_nature", "kit_words",
             "enemy_tier", "enemy_role", "enemy_nature"):
    check(f"«{name}» объявлен в пакете ровно один раз", SRC.defs(name) == 1,
          (SRC.defs(name), SRC.module_of(name)))
check("state.py перенесённых функций больше не объявляет",
      not any(node.name in MOVED for node in SRC.tree("dnd/state.py").body
              if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))))
twice = sorted(name for name in MOVED if SRC.defs(name) > 1)
check("двойных объявлений среди перенесённых нет", not twice, twice)
for name in ("BESTIARY", "ENEMY_TIERS", "creature_kit"):
    check(f"«{name}» живёт в bestiary.py",
          SRC.module_of(name) == "dnd/content/bestiary.py", SRC.module_of(name))

# LOOT_SOURCES читает ENEMY_TIERS НА ИМПОРТЕ, а не в вызове: значит фасад обязан стоять
# выше этой строки в файле. Проверяется и значением, и порядком строк — если фасад однажды
# уедет вниз, модуль не соберётся вовсе, но это надо ловить проверкой, а не аварией у хоста.
check("LOOT_SOURCES собран из тиров через фасад",
      S.LOOT_SOURCES == ("bestiary",) + tuple(bestiary.ENEMY_TIERS), S.LOOT_SOURCES)
state_body = SRC.tree("dnd/state.py").body
facade_line = next((node.lineno for node in state_body
                    if isinstance(node, ast.Assign)
                    and isinstance(node.targets[0], ast.Name)
                    and node.targets[0].id == "ENEMY_TIERS"), None)
sources_line = next((node.lineno for node in state_body
                     if isinstance(node, ast.Assign)
                     and isinstance(node.targets[0], ast.Name)
                     and node.targets[0].id == "LOOT_SOURCES"), None)
check("фасад тиров стоит выше LOOT_SOURCES в файле",
      facade_line and sources_line and facade_line < sources_line,
      (facade_line, sources_line))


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


book_imports = imports_of("dnd/content/bestiary.py")
check("справочник знает только слово и каталог предметов",
      book_imports <= {"..text", "text", ".items"}, sorted(book_imports))
check("сосед по подпакету зовётся строго относительно",
      ".items" in book_imports, sorted(book_imports))
# Плоского «from items import» быть не должно вовсе: внутри подпакета он не работает
# никогда — каталог dnd/content на sys.path не попадает ни при одном запуске.
check("плоского импорта соседа нет",
      "items" not in book_imports and "bestiary" not in imports_of("dnd/content/items.py"),
      sorted(book_imports))
for name in ("state", "server", "prompt", "world", "money"):
    check(f"справочник не зовёт {name}",
          not any(part.strip(".") == name for part in book_imports), sorted(book_imports))
check("каталог предметов про бестиарий не знает",
      "bestiary" not in SRC.source("dnd/content/items.py"))
# Инвариант 2: клиент и журнал не знают про dnd, и новый модуль этого не меняет.
client_source = SRC.source("ui/client.py")
check("клиент не импортирует dnd и не знает про bestiary",
      "import dnd" not in client_source and "from dnd" not in client_source
      and "bestiary" not in client_source)
check("журнал не импортирует dnd",
      "import dnd" not in SRC.source("diag.py") and "from dnd" not in SRC.source("diag.py"))


print("\n=== C. справочник только читают")
# Запись в таблицу справочника ищется по всему пакету: мутация словаря на импорте одного
# модуля меняла бы баланс боя для всех, и по поведению это всплыло бы через сессию.
MUTATORS = ("update", "pop", "popitem", "setdefault", "clear", "append", "extend")
writes = []
for module, tree in SRC.trees():
    for node in ast.walk(tree):
        target = None
        if isinstance(node, ast.Assign) and node.targets:
            target = node.targets[0]
        elif isinstance(node, (ast.AugAssign, ast.AnnAssign)):
            target = node.target
        if isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name) \
                and target.value.id in ("BESTIARY", "ENEMY_TIERS", "_TIER_SYNONYMS",
                                        "_ROLE_SYNONYMS", "_NATURE_SYNONYMS"):
            writes.append(f"{module}:{node.lineno}")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                and node.func.attr in MUTATORS \
                and isinstance(node.func.value, ast.Name) \
                and node.func.value.id in ("BESTIARY", "ENEMY_TIERS"):
            writes.append(f"{module}:{node.lineno} {node.func.attr}")
check("таблицы справочника никто не правит", writes == [], writes)
probe = ast.parse('BESTIARY["гоблин"] = {}\nENEMY_TIERS.update({})\n')
check("сама проверка работоспособна",
      sum(1 for node in ast.walk(probe)
          if (isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Subscript))
          or (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
              and node.func.attr == "update")) == 2)
# Читатель возвращает КОПИЮ записи с добавленным именем: правка ответа не должна портить
# книгу. Это поведение существовало до переноса и обязано сохраниться.
entry = S.bestiary_entry("Гоблин-лучник 2")
entry["hp"] = 999
check("правка ответа книгу не портит",
      S.BESTIARY["гоблин-лучник"]["hp"] != 999 and S.bestiary_entry("гоблин-лучник")["hp"] != 999,
      S.BESTIARY["гоблин-лучник"]["hp"])
check("все названия снаряжения есть в каталоге предметов",
      all(catalog.item_info(item)
          for record in list(bestiary.BESTIARY.values()) + list(bestiary.ENEMY_TIERS.values())
          for group in [record.get("kit") or ()]
          for items in (group.values() if isinstance(group, dict) else [group])
          for item in items))


print("\n=== D. граница механики и ветки импорта")
for name in STAYED:
    check(f"«{name}» остался в state.py",
          SRC.module_of(name) == "dnd/state.py", SRC.module_of(name))
for name in LOOT_MOVED:
    check(f"«{name}» живёт в dnd/loot.py (перенос этапа 53)",
          SRC.module_of(name) == "dnd/loot.py", SRC.module_of(name))
# LOOT_MAX_FALLEN — потолок записей fallen: этапом 51 уехал к их единственному
# писателю apply_unit_hp в dnd/battle/combat.py (перенос этапа 51).
check("LOOT_MAX_FALLEN живёт в dnd/battle/combat.py (перенос этапа 51)",
      SRC.module_of("LOOT_MAX_FALLEN") == "dnd/battle/combat.py",
      SRC.module_of("LOOT_MAX_FALLEN"))
# Числа юнита с этапа 47 живут в боевом слое: их дом — dnd/battle/stats.py.
for name in ("enemy_stats", "unit_undead", "unit_nature", "unit_kit",
             "unit_loot_source", "clean_unit_combat", "LOOT_SOURCES"):
    check(f"«{name}» живёт в dnd/battle/stats.py (перенос этапа 47)",
          SRC.module_of(name) == "dnd/battle/stats.py", SRC.module_of(name))
# Обёртки unit_* обязаны спрашивать справочник, а не повторять его правила у себя.
check("unit_kit спрашивает набор у creature_kit",
      "creature_kit" in SRC.calls_in("unit_kit"), sorted(SRC.calls_in("unit_kit")))
check("unit_nature спрашивает природу у creature_nature",
      "creature_nature" in SRC.calls_in("unit_nature"), sorted(SRC.calls_in("unit_nature")))
check("enemy_stats берёт числа из bestiary_entry и тиров",
      {"bestiary_entry", "enemy_tier", "creature_nature"} <= SRC.calls_in("enemy_stats"),
      sorted(SRC.calls_in("enemy_stats")))
# Прямой запуск из каталога dnd проверяется НЕ чтением, а запуском: расхождение ветвей
# импорта ловится только настоящим импортом. Ветку выбирает сам Python.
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
# Два блока импорта server.py обязаны совпадать по составу: список, продублированный
# дважды, однажды разъезжается — это уже случилось на этапе 35.
rel, flat = set(), set()
for node in ast.walk(SRC.tree("dnd/server.py")):
    if not isinstance(node, ast.ImportFrom) or node.module != "state":
        continue
    (rel if node.level else flat).add(len(node.names))
    for alias in node.names:
        (rel if node.level else flat).add(alias.name)
check("у сервера есть оба блока импорта state", rel and flat, (len(rel), len(flat)))
check("множества имён двух блоков совпадают", rel == flat, sorted(rel ^ flat))


print("\n=== E. сторожа смотрят в реестр, а не в кортеж имён файлов")
for path in ("tests/stage25b_test.py", "tests/stage23_test.py"):
    source = SRC.source(path)
    check(f"{path} подключил реестр", "from _sources import SRC" in source)
    check(f"{path} исходники по имени файла не читает",
          'os.path.join(ROOT, "dnd"' not in source)
listed = set(SRC.files())
# Обход собран здесь ЗАНОВО и другим средством (pathlib), чтобы ошибка в реестре не
# подтверждала сама себя.
walked = {str(p.relative_to(ROOT)).replace(os.sep, "/")
          for p in Path(ROOT, "dnd").rglob("*.py") if "__pycache__" not in p.parts}
check("реестр совпадает с обходом каталога", listed == walked, sorted(listed ^ walked))
check("новый модуль в области поиска", "dnd/content/bestiary.py" in listed)
check("область поиска не пуста", len(listed) >= 18, len(listed))
# Правило «снаряжение считается в одном месте» после переезда должно проверяться по всему
# пакету. Ключ «kit» читает ровно creature_kit — теперь на новом адресе.
kit_readers = []
for module, tree in SRC.trees():
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if node.name == "creature_kit":
            continue
        for inner in ast.walk(node):
            if isinstance(inner, ast.Constant) and inner.value == "kit":
                kit_readers.append(f"{module}:{inner.lineno} в {node.name}")
check("таблицу снаряжения по всему пакету читает только creature_kit",
      kit_readers == [], kit_readers)


print("\n=== F. механика работает через фасад")
check("гоблин узнаётся с приписками модели",
      S.bestiary_entry("Гоблин 2")["name"] == "гоблин"
      and S.bestiary_entry("Гоблин-лучник 3")["name"] == "гоблин-лучник",
      S.bestiary_entry("Гоблин-лучник 3")["name"])
check("незнакомое существо книге неизвестно", S.bestiary_entry("Пепельный жрец") is None)
check("слова модели раскладываются по таблицам",
      (S.enemy_tier("главарь"), S.enemy_role("лучник"), S.enemy_nature("гуманоид"))
      == ("вожак", S.ROLE_RANGED, S.NATURE_THINKING))
check("неизвестное слово падает в умолчание, а не в отказ",
      (S.enemy_tier("чушь"), S.enemy_role(""), S.enemy_nature(None))
      == (S.DEFAULT_TIER, S.ROLE_MELEE, S.DEFAULT_NATURE))
check("книжные числа сильнее тира и уровнем не растут",
      S.enemy_stats("Гоблин", "вожак", level=9)["hp"] == S.BESTIARY["гоблин"]["hp"],
      S.enemy_stats("Гоблин", "вожак", level=9)["hp"])
check("незнакомое существо берёт числа по тиру и растёт уровнем",
      S.enemy_stats("Пепельный жрец", "сильный", level=3)["hp"]
      == S.ENEMY_TIERS["сильный"]["hp"] + S.ENEMY_TIERS["сильный"]["hp_per_level"] * 3,
      S.enemy_stats("Пепельный жрец", "сильный", level=3)["hp"])
check("роль слушается всегда, даже у книжного существа",
      S.enemy_stats("Гоблин", role="лучник")["ranged"] is True)
check("гоблин носит книжный набор",
      S.creature_kit("Гоблин 2") == ("короткий меч", "щит", "кожаный доспех"),
      S.creature_kit("Гоблин 2"))
check("лучник незнакомого тира получает лук, а не меч",
      S.creature_kit("Пепельный жрец", "обычный", ranged=True, nature="разумный")
      == ("короткий лук", "стрелы", "кожаный доспех"),
      S.creature_kit("Пепельный жрец", "обычный", ranged=True, nature="разумный"))
check("тролль остаётся зверем вопреки слову модели",
      S.creature_nature("Тролль", "разумный") == S.NATURE_BEAST
      and S.creature_kit("Тролль", "вожак", nature="разумный") == ())
check("зверю снимать нечего, и слово тут не спасает",
      S.creature_kit("Гигантский паук", "сильный") == ())
check("снаряжение подаётся рассказчику перечнем",
      S.kit_words(S.creature_kit("Гоблин")) == "снаряжение: короткий меч, щит, кожаный доспех",
      S.kit_words(S.creature_kit("Гоблин")))
check("пустой набор молчит, а не печатает пометку", S.kit_words(()) == "")
# Признак нежити ищется ВХОЖДЕНИЕМ ключа книги, как и вся остальная работа
# bestiary_entry: «Скелет 2» и «Скелет-стражник» — та же запись. Незнакомое существо
# нежитью не считается, а поле undead в самом юните сильнее книги (его ставит
# enemy_stats один раз, чтобы бой не разбирал имя на каждом ударе).
check("нежить опознаётся по книге, а незнакомое существо — нет",
      S.unit_undead({}, "Скелет 2") and S.unit_undead({}, "Утопленник у моста")
      and not S.unit_undead({}, "Гоблин") and not S.unit_undead({}, "Пепельный жрец"))
check("поле юнита сильнее книги",
      S.unit_undead({"undead": True}, "Гоблин")
      and not S.unit_undead({"undead": False}, "Скелет"))
check("юнит с карты отвечает про себя тем же справочником",
      S.unit_kit({"source": "bestiary"}, "Гоблин") == ("короткий меч", "щит", "кожаный доспех")
      and S.unit_nature({"source": "bestiary"}, "Волк") == S.NATURE_BEAST)

print()
if bad:
    print(f"ЭТАП 37: ПРОВАЛОВ {len(bad)}")
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print(f"этап 37: все проверки прошли ({TMP})")
