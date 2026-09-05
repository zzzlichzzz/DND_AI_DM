"""Этап 35: карта края и память мест вынесены из state.py в отдельные модули.

Требование пользователя дословно: «твоя задача сделать код более чистым и вынести
механики в отдельные файлы и группировать всю игру по папкам… ты берешь строго одну
механику и переносишь её сохраняя логику и работу игры, главная задача чтобы игра не
сломалась и механики продолжили правильно работать как и сейчас, технически это значит
что код игры должен оставаться таким каким он создан».

Перенесена ОДНА механика — место на карте края: dnd/text.py (русское слово и номер
раунда), dnd/world/naming.py (имя места), dnd/world/hexmap.py (гекс-сетка),
dnd/world/places.py (реестр посещённого). Тела функций скопированы ДОСЛОВНО; сверка
шла по ast.dump каждого из 58 имён против HEAD — все 58 совпали посимвольно в дереве.
Этот набор проверяет то, что сверка деревьев проверить не может: устройство переноса.

A. ФАСАД. state.py остался единственной дверью: сервер берёт из него 226 имён одним
   импортом, prompt зовёт state_module.*, двадцать наборов тестов ходят через S.*.
   Поэтому перенесённые имена обязаны быть видны в state и обязаны быть ТЕМ ЖЕ объектом,
   а не копией — иначе правка правила в модуле не доедет до сервера.

B. СЛОИ. Зависимости строго вниз: text -> naming -> hexmap -> places -> state. Цикл
   здесь не «некрасиво», а неработающий импорт пакета: до переноса торговля и карта
   ссылались друг на друга внутри одного файла, и разложить их по модулям без разрыва
   этой связи было нельзя. Стены проверяются деревом импортов, а не договорённостью.

C. ЕДИНСТВЕННЫЙ ПУТЬ ПОСЛЕ ПЕРЕНОСА. Сторожа этапов 31 и 32 читали ОДИН файл
   (`state_source.count("def visit_place(") == 1`) и после переноса не покраснели бы, а
   ослепли: объявления в state.py больше нет, а count(0) != 1 исправляется подстановкой
   нового файла — и правило «единственный во всём пакете» тихо превращается в «в этом
   файле». Область поиска теперь задаёт обход каталога (tests/_sources.py), и здесь
   проверяется сам реестр: он обязан видеть все модули пакета, включая новые.

D. ДВЕ ВЕТКИ ИМПОРТА. Каждый модуль dnd умеет запускаться и как часть пакета, и прямо
   из каталога dnd. Список имён, продублированный в двух ветках, однажды разъезжается —
   это УЖЕ случилось: плоский блок server.py потерял девять имён (TOWNS, clean_kind,
   turns_place и другие), и прямой запуск падал бы на NameError. Проверяется деревом:
   множества имён двух блоков совпадают.

E. РАБОТА МЕХАНИКИ. Дымовая проверка через фасад: визит кладёт первое место в начало
   отсчёта, дорога измеряется раундами, гекс считает расстояние. Подробные проверки
   механики остались в stage31_test и stage32_test — они и есть главный ответ на «игра
   не сломалась», а здесь только то, что фасад ведёт к живому коду.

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
TMP = tempfile.mkdtemp(prefix="dnd_stage35_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import state as S, text as words  # noqa: E402
from dnd.world import hexmap, naming, places  # noqa: E402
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
    "dnd/text.py": words,
    "dnd/world/naming.py": naming,
    "dnd/world/hexmap.py": hexmap,
    "dnd/world/places.py": places,
}


print("=== A. фасад state.py ведёт к перенесённым модулям")
moved_names = []
for path, module in MOVED.items():
    names = top_names(path)
    moved_names += names
    check(f"{path}: объявления есть", len(names) > 0, len(names))
    # Тот же объект, а не копия: копия означала бы, что правка правила в модуле не
    # доезжает до сервера, который берёт имя из state.
    same = [name for name in names
            if hasattr(S, name) and getattr(S, name) is getattr(module, name)]
    check(f"{path}: все имена видны в state тем же объектом",
          len(same) == len(names), sorted(set(names) - set(same)))
check("перенесено 60 имён", len(moved_names) == 60, len(moved_names))
# Было 58: этап 36 опустил в слой слова ещё два имени — match_item и _match_word. Число
# здесь считается по ФАКТУ (имена верхнего уровня четырёх модулей), а не по списку, и
# растёт вместе с ними: важно, чтобы имена не ПРОПАДАЛИ незамеченными.
# Фасад — присваивание, а не второе объявление. Реэкспорт не второй путь, а та же дверь
# под старой вывеской, и SRC.defs обязан считать его нулём.
for name in ("visit_place", "clean_place", "hex_step", "item_key"):
    check(f"«{name}» объявлен в пакете ровно один раз", SRC.defs(name) == 1,
          (SRC.defs(name), SRC.module_of(name)))
check("state.py перенесённых функций больше не объявляет",
      not any(node.name in moved_names
              for node in SRC.tree("dnd/state.py").body
              if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))))
# Ни одно перенесённое имя не должно объявляться дважды в пакете: два объявления и есть
# тот самый второй путь, от которого механику берегли этапы 31 и 32.
twice = sorted(name for name in set(moved_names) if SRC.defs(name) > 1)
check("двойных объявлений среди перенесённых нет", not twice, twice)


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


text_imports = imports_of("dnd/text.py")
check("text.py не зависит ни от одного модуля dnd",
      not any(name.strip(".").split(".")[0] in ("state", "config", "rules", "world",
                                                "naming", "hexmap", "places", "dnd")
              for name in text_imports), sorted(text_imports))
naming_imports = imports_of("dnd/world/naming.py")
check("naming не знает ни сетки, ни реестра",
      not any("hexmap" in name or "places" in name for name in naming_imports),
      sorted(naming_imports))
hexmap_imports = imports_of("dnd/world/hexmap.py")
check("hexmap не знает реестра",
      not any("places" in name for name in hexmap_imports), sorted(hexmap_imports))
for path in MOVED:
    check(f"{path} не зовёт state обратно",
          not any(name.strip(".") == "state" for name in imports_of(path)),
          sorted(imports_of(path)))
# Пакет world про сервер и промпт не знает вовсе: иначе перенос следующей механики
# упёрся бы в цикл, как торговля упиралась в карту внутри state.py.
for path in ("dnd/world/naming.py", "dnd/world/hexmap.py", "dnd/world/places.py"):
    check(f"{path} не зовёт ни сервер, ни промпт",
          not any(name.strip(".") in ("server", "prompt") for name in imports_of(path)))
# Инвариант 2 этапов 28-33 не тронут: клиент и журнал по-прежнему не знают про dnd, и
# новый пакет ничего в этом не меняет.
client_source = SRC.source("ui/client.py")
check("клиент не импортирует ни dnd, ни world",
      "import dnd" not in client_source and "from dnd" not in client_source
      and "import world" not in client_source and "from world" not in client_source)
check("журнал не импортирует dnd",
      "import dnd" not in SRC.source("diag.py")
      and "from dnd" not in SRC.source("diag.py"))


print("\n=== C. реестр исходников видит весь пакет")
listed = set(SRC.files())
# Обход собран здесь ЗАНОВО и другим средством (pathlib), чтобы ошибка в реестре не
# подтверждала сама себя: сторож, доверяющий проверяемому, проверяет своё отражение.
walked = {str(p.relative_to(ROOT)).replace(os.sep, "/")
          for p in Path(ROOT, "dnd").rglob("*.py") if "__pycache__" not in p.parts}
check("реестр совпадает с обходом каталога", listed == walked,
      sorted(listed ^ walked))
for path in MOVED:
    check(f"{path} в области поиска", path in listed)
check("подпакет world виден", "dnd/world/__init__.py" in listed)
# Пустая область означала бы, что каждая проверка «объявлено один раз» проходит даром.
check("область поиска не пуста", len(listed) >= 14, len(listed))


print("\n=== D. две ветки импорта не разъехались")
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
# Прямой запуск из каталога dnd проверяется НЕ чтением, а запуском: расхождение веток
# ловится только настоящим импортом. Ветку выбирает сам Python по отсутствию пакета.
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


print("\n=== E. механика работает через фасад")
state = {"places": {}, "place": ""}
first = S.visit_place(state, "Эль, площадь", 1, side="")
check("первое место встаёт в начало отсчёта", first["cell"] == [0, 0], first["cell"])
state["place"] = "Эль, площадь"
second = S.visit_place(state, "Лес, тропа", 4, side="север")
check("второе место легло по стороне", second["cell"] == [0, -3], second["cell"])
check("дорога измерена раундами", second["paths"].get(S.place_key("Эль, площадь")) == 3,
      second["paths"])
check("расстояние считается по гексу", S.hex_distance([0, 0], [0, -3]) == 3)
check("ближние места находятся",
      [record["name"] for record, _ in S.places_nearby(state["places"], "Лес, тропа")[0]]
      == ["Эль, площадь"])
check("основы слов сравниваются как прежде",
      S.item_key("верёвки") == S.item_key("верёвка")
      and S.place_key("Эль, площадь") == S.place_key("эль, площади"))
# Два разных правила сравнения места остались разными: same_place смотрит СЛОВА (вложенность
# множеств), place_key режет ОСНОВЫ. Перенос в один модуль их не сблизил — иначе «площадь»
# и «площади» стали бы одним местом для сцены, а не только для ведра реестра.
check("сравнение сцены по-прежнему по словам, а не по основам",
      S.same_place("Эль, рынок", "Эль, рынок у ворот")
      and not S.same_place("Эль, рынок", "Трон, под мостом"))
check("слово-схема названием места не становится", S.clean_place("Город, точка") == "")

print()
if bad:
    print(f"ЭТАП 35: ПРОВАЛОВ {len(bad)}")
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print(f"этап 35: все проверки прошли ({TMP})")
