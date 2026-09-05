"""Реестр исходников для структурных проверок. Общий для всех наборов.

Зачем он есть. Проверки вида «visit_place объявлен один раз» до этапа 35 читали
ОДИН файл: `state_source.count("def visit_place(") == 1`. Пока весь код лежал в
state.py, это работало. Но стоит вынести функцию в отдельный модуль — и такая
проверка не краснеет, а ОСЛЕПНЕТ: в state.py объявления больше нет, count даёт 0,
проверка `== 1` падает; исправить её проще всего, подставив новый файл, и вот тут
теряется смысл — «единственный путь» перестаёт означать «единственный во всём
пакете». Сторож, который смотрит в один файл, охраняет один файл, а не правило.

Поэтому область поиска задаётся ОБХОДОМ КАТАЛОГА, а не списком имён файлов. Новый
модуль попадает под все проверки в тот момент, когда он появляется на диске, и
забыть дописать его в кортеж невозможно — кортежа нет.

Использование:
    from _sources import SRC
    SRC.defs("visit_place") == 1          # объявлений во всём пакете dnd
    SRC.count("_is_schema_word(") == 2    # вхождений подстроки во всём пакете
    "fill_map_gaps" in SRC.calls_in("visit_place")
    SRC.callers_of("size_fits") == {"equip_item"}
    SRC.writers_of("cell") == {...}
    SRC.module_of("visit_place") == "dnd/world/places.py"
    SRC.source("ui/client.py")            # отдельный файл вне пакета
"""
import ast
import io
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _walk(folder):
    # Каталоги кэша интерпретатора не исходники: .pyc попал бы в склейку мусором.
    found = []
    for base, dirs, names in os.walk(os.path.join(ROOT, folder)):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for name in sorted(names):
            if name.endswith(".py"):
                path = os.path.relpath(os.path.join(base, name), ROOT)
                found.append(path.replace(os.sep, "/"))
    return sorted(found)


class _Sources(object):
    """Ленивое чтение и разбор: набор может спросить один файл, а не весь пакет."""

    def __init__(self, folder="dnd"):
        self.folder = folder
        self._text = {}
        self._tree = {}
        self._files = None

    def files(self):
        """Модули области поиска — относительные пути через прямой слеш."""
        if self._files is None:
            self._files = _walk(self.folder)
            if not self._files:
                # Пустая область означала бы, что все проверки ниже проходят даром.
                raise RuntimeError("реестр исходников пуст: " + self.folder)
        return list(self._files)

    def source(self, relpath):
        """Текст одного файла. Путь от корня проекта, слеши любые."""
        key = relpath.replace("\\", "/")
        if key not in self._text:
            full = os.path.join(ROOT, *key.split("/"))
            self._text[key] = io.open(full, encoding="utf-8").read()
        return self._text[key]

    def text(self):
        """Склейка всех модулей области: для проверок «встречается ли строка»."""
        return "\n".join(self.source(path) for path in self.files())

    def tree(self, relpath):
        key = relpath.replace("\\", "/")
        if key not in self._tree:
            self._tree[key] = ast.parse(self.source(key), filename=key)
        return self._tree[key]

    def trees(self):
        return [(path, self.tree(path)) for path in self.files()]

    def count(self, needle):
        """Сколько раз подстрока встречается во всей области."""
        return sum(self.source(path).count(needle) for path in self.files())

    def defs(self, name):
        """Сколько раз имя ОБЪЯВЛЕНО как функция. Фасадные присваивания не считаются:
        `visit_place = places.visit_place` не содержит «def », и это верно — реэкспорт
        не второй путь, а та же дверь под старой вывеской."""
        total = 0
        for _, tree in self.trees():
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                        and node.name == name:
                    total += 1
        return total

    def module_of(self, name):
        """Где имя объявлено (функция, класс или присваивание верхнего уровня).
        Реэкспорт `Имя = модуль.Имя` пропускается: иначе фасад отвечал бы за всех."""
        for path, tree in self.trees():
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) \
                        and node.name == name:
                    return path
                if isinstance(node, ast.Assign) and len(node.targets) == 1 \
                        and isinstance(node.targets[0], ast.Name) \
                        and node.targets[0].id == name:
                    value = node.value
                    if isinstance(value, ast.Attribute) and value.attr == name:
                        continue
                    return path
        return None

    def calls_in(self, name):
        """Имена, которые вызывает функция name. Замена хрупким срезам вида
        `state_source.split("def visit_place(")[1][:5200]`: срез ломался от каждой
        правки длины функции, а разбор дерева знает границы тела точно."""
        called = set()
        for _, tree in self.trees():
            for node in ast.walk(tree):
                if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                        or node.name != name:
                    continue
                for inner in ast.walk(node):
                    if not isinstance(inner, ast.Call):
                        continue
                    target = inner.func
                    if isinstance(target, ast.Name):
                        called.add(target.id)
                    elif isinstance(target, ast.Attribute):
                        called.add(target.attr)
        return called

    def callers_of(self, name):
        """Функции, которые зовут name где-нибудь в области поиска. Обратная сторона
        calls_in: там «кого зовёт эта функция», здесь «кто зовёт эту». Нужна правилам
        вида «мерку проверяет ровно одно место»: имя файла в такой проверке лишнее —
        правило про единственность вызова во всём пакете, а не в одном модуле."""
        callers = set()
        for _, tree in self.trees():
            for node in ast.walk(tree):
                if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                for inner in ast.walk(node):
                    if not isinstance(inner, ast.Call):
                        continue
                    target = inner.func
                    if isinstance(target, ast.Name) and target.id == name:
                        callers.add(node.name)
                    elif isinstance(target, ast.Attribute) and target.attr == name:
                        callers.add(node.name)
        return callers

    def writers_of(self, key):
        """Функции, которые пишут запись[key] = ... где-нибудь в области поиска."""
        writers = set()
        for _, tree in self.trees():
            for node in ast.walk(tree):
                if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                for inner in ast.walk(node):
                    if not isinstance(inner, ast.Assign):
                        continue
                    for target in inner.targets:
                        if isinstance(target, ast.Subscript) \
                                and isinstance(target.slice, ast.Constant) \
                                and target.slice.value == key:
                            writers.add(node.name)
        return writers


SRC = _Sources("dnd")
