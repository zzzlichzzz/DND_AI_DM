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

Что добавил этап 33 и зачем (задача пользователя: «после игры я бы смог отправить
файл логов, а ты бы исправил возможные ошибки, как со стороны нейросети, так и со
стороны клиента или сервера»):
    * уровни DEBUG/INFO/WARN/ERROR с порогом DND_LOG_LEVEL. Разбор по логу — это
      чтение глазами, и шум служебной переписки в нём дороже, чем кажется: строку
      про сбой модели надо ВИДЕТЬ, а не искать среди тысячи рассылок состояния.
    * mark() — метка раунда в каждой строке. Без неё запись сетевого слоя нельзя
      привязать к раунду: net.py про раунды не знает и знать не должен, а «в каком
      раунде это случилось» — первый вопрос при разборе.
    * block() — многострочный кусок (сырой ответ модели) одним куском с рамкой.
      Ответ модели — единственное, что нельзя восстановить постфактум: состояние
      лежит в сейве, промпт собирается кодом заново, а ответ живёт мгновение.
    * secret() — строки, которых в журнале быть не может. Ключ Google лежит в
      строке запроса, и журнал, отправленный на разбор, — это публикация файла.
    * count()/summary() — счётчики за сессию. Сводка в конце файла отвечает на
      «что вообще случилось за партию» без вычитывания всего журнала.
    * report() — сборка ОДНОГО файла для отправки: журналов два (сервер и клиент)
      плюс их прошлые копии, а прислать на разбор нужно один.
"""
import datetime
import os
import re
import sys
import traceback

# Восемь мегабайт, а не два: с этапа 33 в журнал уходят сырые ответы модели, и
# прежний порог срезал бы партию на середине — ровно ту часть, по которой её и
# разбирают. Ответ стоит 2-4 КБ, раунд с накладными — до 8 КБ, то есть даже
# суточная кампания укладывается с запасом. При DND_LOG_PROMPTS=1 промпты кладутся
# рядом, и тогда порог доходит за несколько часов — для этого и оставлена ротация.
LIMIT_BYTES = 8 * 1024 * 1024
# Предел на один блок. Ответ модели столько не занимает никогда (лимит вывода в
# настройках — 3500 токенов), а промпт занимает; обрезка честно пишет, сколько срезала.
BLOCK_CHARS = 40000
LEVELS = ("DEBUG", "INFO", "WARN", "ERROR")
# Сколько строк между проверками размера файла. Проверять на каждой записи — это
# лишний stat на каждую строку, не проверять вовсе — потерять ротацию внутри сессии
# (а сессия теперь легко переживает свой порог).
ROTATE_EVERY = 200
_state = {"path": None, "name": "app", "echo": False, "level": "INFO",
          "mark": "", "session": "", "day": "", "lines": 0}
# Счётчики за сессию: сводка в конце журнала. Обычный dict, а не Counter, —
# порядок вставки важнее удобства: он показывает, что случилось раньше.
_counters = {}
# Строки, которые вырезаются из каждой записи. Список, а не одна строка: ключей
# может быть несколько (основной и подменённый через окружение).
_secrets = []
# Ключи Google начинаются с AIza и лежат в строке запроса. Вырезаем и по образцу,
# а не только по списку: в журнал попадают чужие тексты (сообщения об ошибках от
# API, трассировки), где ключ мог оказаться раньше, чем его успели зарегистрировать.
_KEY_PATTERNS = ((re.compile(r"key=[^&\s\"']{6,}"), "key=***"),
                 (re.compile(r"AIza[0-9A-Za-z_\-]{10,}"), "AIza***"))
# Сколько байт брать от каждого журнала в отчёт. Отчёт отправляют перепиской, и
# файл на сотню мегабайт не отправится никуда; хвост важнее начала — партия
# кончилась тем, из-за чего отчёт и собирают.
REPORT_PART_BYTES = 4 * 1024 * 1024
# Порядок склейки: от старого к новому, иначе история читается наизнанку.
REPORT_PARTS = ("server.log.1", "server.log", "client.log.1", "client.log")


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


def _rotate(path):
    """Отодвигает разросшийся журнал в .1. Одна прошлая копия, без нумерации."""
    try:
        if os.path.exists(path) and os.path.getsize(path) > LIMIT_BYTES:
            backup = path + ".1"
            if os.path.exists(backup):
                os.remove(backup)
            os.replace(path, backup)
    except OSError:
        pass


def _level_index(value):
    try:
        return LEVELS.index(str(value).upper())
    except ValueError:
        return LEVELS.index("INFO")


def set_level(value=None):
    """Порог записи. Без аргумента только сообщает текущий.

    Порог появился вместе с записью переписки клиента и сервера: на DEBUG видно
    каждое сообщение протокола (нужно, когда «у друга пусто, а у меня видно»), но
    в обычной партии это тысячи строк, среди которых теряется единственная важная.
    """
    if value is not None:
        _state["level"] = LEVELS[_level_index(value)]
    return _state["level"]


def prompts():
    """Складывать ли промпты целиком (DND_LOG_PROMPTS=1).

    По умолчанию нет, и это не экономия места, а разборчивость: промпт
    ВОССТАНОВИМ — он собирается кодом из сейва, — а ответ модели невосстановим,
    он живёт один раунд. Двадцать килобайт восстановимого текста на раунд просто
    спрятали бы в файле то, ради чего его читают.
    """
    return os.getenv("DND_LOG_PROMPTS", "").strip().lower() in ("1", "true", "on", "да")


def secret(*values):
    """Строки, которых в журнале быть не должно: ключ Google.

    Ключ едет в СТРОКЕ ЗАПРОСА к Gemini, то есть попадает в любое сообщение об
    ошибке, где эта строка упомянута. А журнал теперь собирается и отправляется на
    разбор — это публикация файла, и цена утечки здесь не «неаккуратно», а
    «чужой ключ работает». Короткие значения не берём: пустая строка или «off»
    изрешетили бы звёздочками весь текст.
    """
    for value in values:
        value = str(value or "").strip()
        if len(value) >= 8 and value not in _secrets:
            _secrets.append(value)
    return len(_secrets)


def _scrub(text):
    for value in _secrets:
        if value in text:
            text = text.replace(value, "***")
    for pattern, replacement in _KEY_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def _line(text, level):
    stamp = datetime.datetime.now().strftime("%H:%M:%S.%f")[:-3]
    tag = f"[{_state['mark']}] " if _state["mark"] else ""
    return f"{stamp} {level:5} {tag}{_scrub(str(text))}"


def _emit(lines):
    """Пишет готовые строки одним открытием файла.

    Одним, а не по строке: блок с ответом модели — это сотня строк, и сотня
    открытий файла на каждый раунд стоила бы дороже самого раунда. Дописывание, а
    не буфер в памяти: журнал нужен ровно тогда, когда процесс падает, и
    недописанный хвост в буфере — это потерянная причина падения.

    Дата пишется отдельной строкой при смене суток. В строках стоит только время:
    полная дата в каждой из них — это шум в файле, который читают глазами, а
    кампания из нескольких вечеров без дат нечитаема совсем.
    """
    if _state["echo"]:
        try:
            print("\n".join(lines), file=sys.stderr)
        except (OSError, ValueError):
            pass
    target = _state["path"]
    if not target:
        return
    today = datetime.date.today().isoformat()
    if today != _state["day"]:
        _state["day"] = today
        lines = [f"--- дата: {today} ---"] + list(lines)
    try:
        with open(target, "a", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")
    except OSError:
        return
    _state["lines"] += len(lines)
    if _state["lines"] >= ROTATE_EVERY:
        # Размер проверяем не на каждой строке: лишний stat на запись, а порог
        # в восемь мегабайт двумя сотнями строк не перескочить.
        _state["lines"] = 0
        _rotate(target)


def setup(name, echo=False):
    """Включает журнал. name — «client» или «server». echo — дублировать в stderr.

    Вызывать один раз при старте. Повторный вызов просто меняет имя файла.
    Возвращает путь к файлу или None, если файл создать не удалось: игра не должна
    падать из-за журнала, который она ведёт для себя.
    """
    _state["name"] = name
    _state["echo"] = bool(echo)
    _state["level"] = LEVELS[_level_index(os.getenv("DND_LOG_LEVEL") or _state["level"])]
    _state["mark"] = ""
    _state["lines"] = 0
    _state["day"] = ""
    _counters.clear()
    started = datetime.datetime.now()
    # Метка запуска с pid: в одном файле подряд лежат несколько сессий, и вопрос
    # «это до перезапуска или после» иначе решается по обрыву времени на глаз.
    _state["session"] = started.strftime("%Y%m%d-%H%M%S") + f"-{os.getpid()}"
    try:
        folder = _default_dir()
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, f"{name}.log")
        _rotate(path)
        _state["path"] = path
        write("=" * 60)
        write(f"старт {name}, сессия {_state['session']}, "
              f"{started.strftime('%d.%m.%Y %H:%M:%S')}, "
              f"python {sys.version.split()[0]}, "
              f"frozen={getattr(sys, 'frozen', False)}, уровень {_state['level']}")
        return path
    except OSError:
        _state["path"] = None
        return None


def path():
    """Куда пишется журнал. None — журнал не удалось открыть."""
    return _state["path"]


def session():
    """Метка текущего запуска. Пусто, если setup ещё не звали."""
    return _state["session"]


def mark(text=""):
    """Метка, которая приписывается к каждой следующей строке: обычно номер раунда.

    Ставит её сервер на границе раунда. Иначе привязать запись сетевого слоя к
    раунду нечем: net.py и google_backend.py про раунды не знают и знать не должны,
    а «в каком раунде это случилось» — первый вопрос при разборе живой партии.
    """
    _state["mark"] = " ".join(str(text or "").split())
    return _state["mark"]


def write(text, level="INFO"):
    """Строка в журнал. Никогда не бросает: журнал не может ломать игру."""
    if _level_index(level) < _level_index(_state["level"]):
        return None
    _emit([_line(text, level)])
    return None


def block(title, text, level="INFO", limit=BLOCK_CHARS):
    """Многострочный кусок в рамке: сырой ответ модели, промпт, чужой текст.

    Тело помечено «| » и без отметки времени. Так блок отличается от собственных
    строк журнала, и поиск по нему не врёт: слово ERROR из ответа модели не должно
    находиться поиском по уровню ERROR.
    """
    if _level_index(level) < _level_index(_state["level"]):
        return None
    body = str(text or "")
    cut = ""
    if len(body) > limit:
        cut = f", обрезано {len(body) - limit} симв."
        body = body[:limit]
    lines = [_line(f"--- {title}{cut} ---", level)]
    lines += ["| " + _scrub(row) for row in (body.splitlines() or [""])]
    lines.append(_line(f"--- конец: {title} ---", level))
    _emit(lines)
    return None


def info(text):
    write(text)


def debug(text):
    write(text, level="DEBUG")


def warn(text):
    write(text, level="WARN")


def error(text):
    write(text, level="ERROR")


def count(name, amount=1):
    """Счётчик события за сессию. Печатает их summary().

    Обычный dict, а не Counter: порядок вставки показывает, что случилось раньше,
    и в сводке это читается лучше сортировки по алфавиту.
    """
    try:
        _counters[name] = _counters.get(name, 0) + int(amount)
    except (TypeError, ValueError):
        pass
    return _counters.get(name)


def counters():
    return dict(_counters)


def summary(title="сводка сессии"):
    """Все счётчики одним блоком. Зовётся при остановке сервера.

    Затем, что журнал партии — это тысячи строк, а первые вопросы по нему короткие:
    сколько было раундов, сколько запросов к модели сорвалось, сколько раз разметка
    приехала битой. Без сводки на них отвечает только чтение файла целиком.
    """
    if not _counters:
        write(f"{title}: событий не записано")
        return None
    width = max(len(str(name)) for name in _counters)
    body = "\n".join(f"{str(name):<{width}}  {value}" for name, value in _counters.items())
    block(title, body)
    return None


def exception(context=""):
    """Текущее исключение с полной трассировкой. Зовётся из except-блока.

    Трассировка целиком, а не только текст ошибки: «NameError: name 'root' is not
    defined» без номера строки одинаково выглядит в десяти местах, и искать его
    приходилось глазами по коду.
    """
    head = f"исключение в {context}" if context else "исключение"
    write(head, level="ERROR")
    count("исключений")
    for line in traceback.format_exc().rstrip().splitlines():
        write("    " + line, level="ERROR")


def install_hooks(context="глобально"):
    """Ставит перехват необработанных исключений: в потоках и в главном.

    Без этого исключение в фоновом потоке клиента печаталось в отсутствующую консоль
    и терялось совсем.
    """
    def hook(kind, value, trace):
        write(f"необработанное исключение {context}", level="ERROR")
        count("необработанных исключений")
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


def _part(folder, name):
    """Один журнал для отчёта: (заголовок, текст) или None, если файла нет."""
    target = os.path.join(folder, name)
    try:
        size = os.path.getsize(target)
    except OSError:
        return None
    note = f"{name}, {size} байт"
    try:
        with open(target, "rb") as handle:
            if size > REPORT_PART_BYTES:
                handle.seek(size - REPORT_PART_BYTES)
                # Первую строку после прыжка выбрасываем: она обрезана посередине.
                handle.readline()
                note += f", в отчёт взяты последние {REPORT_PART_BYTES} байт"
            # Двоичное чтение с переводом строк вручную: журнал писался в текстовом
            # режиме, то есть уже содержит \r\n, а отчёт пишется тоже текстовым — без
            # нормализации каждая строка получала бы \r\r\n и пустую строку под собой.
            text = handle.read().decode("utf-8", "replace")
            return note, text.replace("\r\n", "\n")
    except OSError as failure:
        return note, f"[файл не прочитан: {failure}]"


def report(extra=()):
    """Собирает ОДИН файл для отправки на разбор. Возвращает путь или None.

    Зачем один: журналов минимум два (server.log и client.log), у каждого есть
    прошлая копия .1, и просьба «пришли логи» на практике превращалась в вопрос
    «а какой из них». Здесь они склеиваются в порядке времени, с шапкой про
    окружение — версия python, собранный exe или скрипт, все переменные DND_*.
    Половина разборов упирается ровно в это: у хоста одна сборка, у друга другая.

    extra — пары (заголовок, текст) от вызывающего. Сервер добавляет сводку по
    сейву, которую сам журнал получить не может: ему запрещено импортировать dnd.

    Ключи вырезаются и здесь, ещё раз: файл собирают именно для отправки наружу,
    и полагаться только на то, что в журнал они не попали, нельзя.
    """
    stamp = datetime.datetime.now()
    try:
        folder = _default_dir()
        os.makedirs(folder, exist_ok=True)
    except OSError:
        return None
    head = ["=" * 70,
            f"отчёт по партии, собран {stamp.strftime('%d.%m.%Y %H:%M:%S')}",
            "=" * 70,
            f"python {sys.version.split()[0]}, платформа {sys.platform}, "
            f"frozen={getattr(sys, 'frozen', False)}",
            f"корень игры: {_game_root()}",
            f"папка журналов: {folder}",
            f"сессия этого процесса: {_state['session'] or 'журнал не включали'}",
            "",
            "переменные окружения игры:"]
    known = [name for name in sorted(os.environ) if name.startswith("DND_")]
    head += [f"    {name}={os.environ[name]}" for name in known] or ["    ничего не задано"]
    # Значение ключа не пишем НИКОГДА, только факт его наличия: без него сервер
    # играет в локальном режиме, и это первое, что надо знать при разборе.
    head.append("    GOOGLE_API_KEY=" + ("задан" if os.getenv("GOOGLE_API_KEY") else "нет"))
    for title, text in extra or ():
        head += ["", f"--- {title} ---", str(text)]
    parts = []
    for name in REPORT_PARTS:
        piece = _part(folder, name)
        if not piece:
            continue
        note, text = piece
        parts += ["", "=" * 70, f"=== {note} ===", "=" * 70, text.rstrip("\n")]
    if not parts:
        parts = ["", "журналов в папке нет: игра ни разу не запускалась с этим путём "
                 "или запись не удалась"]
    target = os.path.join(folder, "report-" + stamp.strftime("%Y%m%d-%H%M%S") + ".log")
    try:
        with open(target, "w", encoding="utf-8") as handle:
            handle.write(_scrub("\n".join(head + parts)) + "\n")
    except OSError:
        return None
    return target
