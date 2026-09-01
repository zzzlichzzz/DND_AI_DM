"""Журнал диагностики: файл с трассировками, чтобы баги искались без наблюдений.

Зачем отдельный модуль, а не print: у клиента консоли нет вовсе (собран с --windowed),
и всё, что он печатал, уходило в никуда. Именно поэтому NameError в анимации карты жил
незамеченным — исключение съедалось обработчиком очереди, а сообщение печаталось в
несуществующий stdout. Теперь оно ляжет в файл рядом с игрой.

Один модуль на клиент и сервер: инвариант «клиент не импортирует dnd» соблюдён, потому
что модуль лежит в корне и от dnd не зависит. По той же причине путь к папке save
здесь ВЫЧИСЛЯЕТСЯ заново, а не берётся из dnd/config.py.

Куда пишет (этап 28):
    <корень игры>\\save\\logs\\client.log (или server.log)
    переопределяется переменными DND_LOG_DIR и DND_SAVE_DIR

Раньше журналы уходили в %LOCALAPPDATA%\\DND\\logs. Убрано по решению пользователя
(«никаких папок в системе или appdata») и по делу: игрок, удаливший сохранение, вправе
считать, что от партии не осталось ничего, а журнал переживал удаление и лежал там,
где его никто не найдёт, — при разборе живого зависания путь пришлось называть вручную.

Ротация: файл больше LIMIT_BYTES переименовывается в .1 (одна копия). Без ротации
журнал за длинную кампанию вырос бы до сотен мегабайт, а с бесконечной историей —
занял бы диск; одна прошлая копия покрывает случай «упало, перезапустил, смотрю».
"""
import datetime
import os
import sys
import traceback

LIMIT_BYTES = 2 * 1024 * 1024
_state = {"path": None, "name": "app", "echo": False}


def _game_root():
    """Корень установки: рядом с exe у сборки, корень проекта у скрипта.

    Копия логики dnd/config.py:_root() и ui/client.py:settings_path(). Дублирование
    осознанное: этот модуль обязан работать и в клиенте, которому запрещено знать
    про пакет dnd, и до того, как настройки прочитаны.
    """
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def _default_dir():
    override = os.getenv("DND_LOG_DIR", "").strip()
    if override:
        return override
    base = os.getenv("DND_SAVE_DIR", "").strip() or os.path.join(_game_root(), "save")
    return os.path.join(base, "logs")


def setup(name, echo=False):
    """Включает журнал. name — «client» или «server». echo — дублировать в stderr.

    Вызывать один раз при старте. Повторный вызов просто меняет имя файла.
    Возвращает путь к файлу или None, если файл создать не удалось: игра не должна
    падать из-за журнала, который она ведёт для себя.
    """
    _state["name"] = name
    _state["echo"] = bool(echo)
    try:
        folder = _default_dir()
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, f"{name}.log")
        if os.path.exists(path) and os.path.getsize(path) > LIMIT_BYTES:
            backup = path + ".1"
            try:
                if os.path.exists(backup):
                    os.remove(backup)
                os.replace(path, backup)
            except OSError:
                pass
        _state["path"] = path
        write("=" * 60)
        write(f"старт {name}, python {sys.version.split()[0]}, "
              f"frozen={getattr(sys, 'frozen', False)}")
        return path
    except OSError:
        _state["path"] = None
        return None


def path():
    """Куда пишется журнал. None — журнал не удалось открыть."""
    return _state["path"]


def write(text, level="INFO"):
    """Строка в журнал. Никогда не бросает: журнал не может ломать игру."""
    stamp = datetime.datetime.now().strftime("%H:%M:%S.%f")[:-3]
    line = f"{stamp} {level:5} {text}"
    if _state["echo"]:
        try:
            print(line, file=sys.stderr)
        except (OSError, ValueError):
            pass
    target = _state["path"]
    if not target:
        return
    try:
        with open(target, "a", encoding="utf-8") as handle:
            handle.write(line + "\n")
    except OSError:
        pass


def info(text):
    write(text)


def warn(text):
    write(text, level="WARN")


def error(text):
    write(text, level="ERROR")


def exception(context=""):
    """Текущее исключение с полной трассировкой. Зовётся из except-блока.

    Трассировка целиком, а не только текст ошибки: «NameError: name 'root' is not
    defined» без номера строки одинаково выглядит в десяти местах, и искать его
    приходилось глазами по коду.
    """
    head = f"исключение в {context}" if context else "исключение"
    write(head, level="ERROR")
    for line in traceback.format_exc().rstrip().splitlines():
        write("    " + line, level="ERROR")


def install_hooks(context="глобально"):
    """Ставит перехват необработанных исключений: в потоках и в главном.

    Без этого исключение в фоновом потоке клиента печаталось в отсутствующую консоль
    и терялось совсем.
    """
    def hook(kind, value, trace):
        write(f"необработанное исключение {context}", level="ERROR")
        for line in traceback.format_exception(kind, value, trace):
            for part in line.rstrip().splitlines():
                write("    " + part, level="ERROR")

    sys.excepthook = hook
    try:
        import threading

        def thread_hook(args):
            hook(args.exc_type, args.exc_value, args.exc_traceback)

        threading.excepthook = thread_hook
    except (ImportError, AttributeError):
        pass
