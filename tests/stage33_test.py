"""Этап 33: журнал партии, который можно отправить на разбор.

Заявка пользователя дословно: «я собираюсь запускаться с другом в игру, так что мне
нужно чтобы ты сделал так чтобы у меня был файл который занимается логами, после игры
я бы смог тогда отправить тебе файл логов и ты бы его прочитал, а после бы исправил
возможные ошибки, как со стороны нейросети, так и со стороны клиента или сервера».

Отсюда три требования, и проверяется именно они:
  * ОДИН файл на отправку. Журналов минимум четыре (server.log, client.log и их
    прошлые копии), и «пришли логи» превращалось в «а какой из них».
  * Читаемость глазами. Уровни и метка раунда — не украшение: без них запись
    сетевого слоя нельзя привязать к раунду, а важная строка тонет в переписке
    протокола. Поэтому DEBUG по умолчанию молчит.
  * Ключ Google в отчёт не попадает НИКОГДА. Отчёт собирают ровно для того, чтобы
    отправить наружу, а ключ едет в строке запроса к Gemini, то есть попадает в
    любое сообщение об ошибке, где эта строка упомянута.

Что должно оказаться в журнале, чтобы разбор был возможен:
  A. уровни и порог записи;
  B. вырезание ключа — и по списку, и по образцу, без регистрации;
  C. метка раунда и блоки с сырым текстом;
  D. счётчики, сводка и трассировки;
  E. сборка отчёта одним файлом;
  F. журнал не роняет игру и не растёт без предела;
  G. живой раунд сервера: заявки, начало, конец, битая разметка, отказ генерации;
  H. ответ модели: токены, finishReason, блокировка фильтром;
  I. структурные инварианты (заглушки diag, ключ не уходит в путь запроса).

Ни одного сетевого запроса и ни одного окна Tk.
"""
import ast
import asyncio
import json
import os
import shutil
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="dnd_stage33_")
# Журнал набора живёт в своей папке: прогон run_all.py задаёт общую, и проверки
# ротации затирали бы записи соседних наборов.
os.environ["DND_LOG_DIR"] = os.path.join(TMP, "logs")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")
os.environ.pop("DND_LOG_LEVEL", None)
os.environ.pop("DND_LOG_PROMPTS", None)

import diag  # noqa: E402
from dnd import google_backend as GB, parse as PA, state as S  # noqa: E402
import dnd.server as SRV  # noqa: E402
from dnd.server import GameServer  # noqa: E402

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


def fresh(label):
    """Пустой журнал в своей папке. Возвращает путь к файлу."""
    os.environ["DND_LOG_DIR"] = os.path.join(TMP, label)
    diag.set_level("INFO")
    return diag.setup("server")


def text_of(path=None):
    target = path or diag.path()
    if not target or not os.path.exists(target):
        return ""
    with open(target, encoding="utf-8") as handle:
        return handle.read()


def lines_of(level, path=None):
    """Строки ЖУРНАЛА нужного уровня. Тело блоков не считается: оно помечено «| ».

    Различение здесь не педантизм: в сырой ответ модели попадает любое слово, и без
    пометки поиск по уровню находил бы уровни, придуманные рассказчиком.
    """
    return [line for line in text_of(path).splitlines()
            if not line.startswith("| ") and f" {level:5} " in line]


KEY = "AIzaSyD-ПоддельныйКлюч-1234567890"


print("=== A. уровни и порог записи")
log = fresh("уровни")
check("журнал открылся", bool(log), log)
check("шапка называет сессию и дату",
      "сессия" in text_of() and "старт server" in text_of())
diag.info("обычная строка")
diag.debug("подробность")
check("INFO пишется", "обычная строка" in text_of())
check("DEBUG по умолчанию молчит", "подробность" not in text_of())
diag.set_level("DEBUG")
diag.debug("подробность после порога")
check("на DEBUG пишется всё", "подробность после порога" in text_of())
diag.set_level("WARN")
diag.info("это уже не нужно")
diag.warn("а это нужно")
check("на WARN обычные строки отсекаются", "это уже не нужно" not in text_of())
check("предупреждение проходит", "а это нужно" in text_of())
check("мусорный уровень не роняет и даёт INFO", diag.set_level("чепуха") == "INFO")
os.environ["DND_LOG_LEVEL"] = "debug"
log = fresh("уровень-из-окружения")
check("порог читается из DND_LOG_LEVEL при старте", diag.set_level() == "DEBUG")
check("и назван в шапке", "уровень DEBUG" in text_of())
os.environ.pop("DND_LOG_LEVEL", None)


print("\n=== B. ключ Google в журнал не попадает")
log = fresh("ключ")
diag.secret(KEY)
diag.info(f"запрос ушёл с ключом {KEY} внутри")
check("зарегистрированный ключ заменён", KEY not in text_of() and "***" in text_of())
log = fresh("ключ-без-регистрации")
# Регистрация сделана в main сервера, но журнал пишут и до неё (сборка отчёта,
# сообщения об ошибках от чужого кода). Поэтому есть второй заслон — по образцу.
diag.info("путь /v1beta/models/x:generateContent?key=AIzaSyD-СовсемДругойКлюч999")
check("ключ в строке запроса вырезан без регистрации",
      "AIzaSyD-СовсемДругойКлюч999" not in text_of() and "key=***" in text_of())
diag.info("в тексте ошибки мелькнул AIzaSyC0000000000000000000")
check("ключ по образцу AIza вырезан",
      "AIzaSyC0000000000000000000" not in text_of() and "AIza***" in text_of())
diag.secret("off")
diag.info("значение off осталось значением off")
check("короткие значения секретами не считаются",
      "off осталось значением off" in text_of())


print("\n=== C. метка раунда и блоки сырого текста")
log = fresh("метка")
diag.mark("р7")
diag.info("сцена запрошена")
check("метка приписана к строке", "[р7] сцена запрошена" in text_of())
check("mark сообщает текущую метку", diag.mark("р8") == "р8")
diag.mark("")
diag.info("вне раунда")
check("пустая метка снимает приписку",
      "[р8]" not in text_of().split("вне раунда")[-1]
      and " INFO  вне раунда" in text_of())
was_errors = len(lines_of("ERROR"))
diag.block("сырой ответ модели", "ОБЩЕЕ:\nздесь слово ERROR внутри ответа\nконец")
body = text_of()
check("у блока есть начало и конец",
      "--- сырой ответ модели ---" in body and "--- конец: сырой ответ модели ---" in body)
check("тело помечено вертикальной чертой", "| ОБЩЕЕ:" in body)
check("слово ERROR из ответа не подделывает уровень журнала",
      len(lines_of("ERROR")) == was_errors, len(lines_of("ERROR")))
check("ни одна строка тела не выглядит строкой журнала",
      all(line.startswith("| ")
          for line in body.splitlines()
          if "здесь слово ERROR" in line or line.endswith("| конец")))
diag.block("длинный", "я" * 100, limit=10)
check("блок обрезается и говорит, сколько срезал", "обрезано 90 симв." in text_of())
check("после обрезки тело осталось", "| " + "я" * 10 in text_of())
diag.mark("")


print("\n=== D. счётчики, сводка и трассировки")
log = fresh("счётчики")
diag.count("раундов")
diag.count("раундов")
diag.count("отказов модели", 3)
check("счётчик накапливает", diag.counters().get("раундов") == 2, diag.counters())
check("шаг счётчика задаётся", diag.counters().get("отказов модели") == 3)
check("мусорный шаг не роняет", diag.count("раундов", "чепуха") == 2)
diag.summary()
check("сводка перечислила счётчики",
      "| раундов" in text_of() and "| отказов модели" in text_of(), )
try:
    raise ValueError("нарочно")
except ValueError:
    diag.exception("проверке трассировки")
check("трассировка попадает целиком",
      "ValueError: нарочно" in text_of() and "проверке трассировки" in text_of())
check("исключения считаются", diag.counters().get("исключений") == 1, diag.counters())
log = fresh("пустая-сводка")
diag.summary()
check("сводка без событий не падает", "событий не записано" in text_of())


print("\n=== E. отчёт одним файлом")
folder = os.path.join(TMP, "отчёт")
os.environ["DND_LOG_DIR"] = folder
diag.set_level("INFO")
diag.setup("server")
diag.secret(KEY)
diag.info(f"серверная строка с ключом {KEY}")
server_log = diag.path()
diag.setup("client")
diag.info("клиентская строка")
report = diag.report(extra=[("состояние партии", "раунд: 12")])
check("отчёт собран", bool(report) and os.path.exists(report), report)
paper = text_of(report)
check("в отчёте есть шапка про окружение",
      "отчёт по партии" in paper and "python" in paper and "переменные окружения" in paper)
check("в отчёте есть обе половины журнала",
      "серверная строка" in paper and "клиентская строка" in paper)
check("оба файла названы по имени",
      "=== server.log," in paper and "=== client.log," in paper)
check("сервер идёт раньше клиента: история читается по порядку",
      paper.index("=== server.log,") < paper.index("=== client.log,"))
check("переданная снаружи выжимка попала в отчёт",
      "состояние партии" in paper and "раунд: 12" in paper)
check("ключ в отчёт не попал", KEY not in paper)
check("про ключ сказано только, задан он или нет", "GOOGLE_API_KEY=" in paper)
check("отчёт не переносит переводы строк дважды", "\r\r" not in paper)
second = diag.report()
check("повторный отчёт не вкладывает предыдущий",
      text_of(second).count("отчёт по партии") == 1)
# Большой журнал берётся хвостом: партия кончилась тем, из-за чего отчёт и собирают.
saved_part = diag.REPORT_PART_BYTES
diag.REPORT_PART_BYTES = 200
with open(server_log, "a", encoding="utf-8") as handle:
    handle.write("начало, которое должно быть срезано\n" + "хвост записи\n" * 40)
tail = text_of(diag.report())
diag.REPORT_PART_BYTES = saved_part
check("большой журнал обрезан по началу", "начало, которое должно быть срезано" not in tail)
check("и об обрезке сказано прямо", "взяты последние" in tail)
empty = os.path.join(TMP, "пустая-папка")
os.environ["DND_LOG_DIR"] = empty
diag._state["path"] = None
report = diag.report()
check("без журналов отчёт всё равно собирается", bool(report), report)
check("и честно говорит, что журналов нет", "журналов в папке нет" in text_of(report))


print("\n=== F. журнал не роняет игру и не растёт без предела")
log = fresh("устойчивость")
diag._state["path"] = None
check("запись без файла возвращает None", diag.write("в никуда") is None)
check("блок без файла возвращает None", diag.block("а", "б") is None)
check("сводка без файла не падает", diag.summary() is None)
# Папка, которой быть не может: путь ведёт ВНУТРЬ файла. Так проверяется главный
# инвариант журнала — он не имеет права уронить игру, для которой ведётся.
busy = os.path.join(TMP, "занято.txt")
with open(busy, "w", encoding="utf-8") as handle:
    handle.write("это файл, а не папка")
os.environ["DND_LOG_DIR"] = os.path.join(busy, "logs")
check("недоступный путь даёт None, а не исключение", diag.setup("server") is None)
check("и путь сброшен", diag.path() is None)
check("запись в закрытый журнал молчит", diag.write("после закрытия") is None)

saved_limit = diag.LIMIT_BYTES
diag.LIMIT_BYTES = 100
log = fresh("ротация")
diag.info("строка первой сессии, после которой файл перерос порог " + "х" * 200)
log = fresh("ротация")
check("разросшийся журнал отодвинут в .1", os.path.exists(log + ".1"))
check("новый файл начат с шапки",
      "старт server" in text_of() and "первой сессии" not in text_of())
saved_every = diag.ROTATE_EVERY
diag.ROTATE_EVERY = 3
for number in range(12):
    diag.info(f"строка {number} " + "х" * 100)
check("ротация срабатывает и внутри сессии",
      os.path.getsize(diag.path()) <= diag.LIMIT_BYTES + 4096,
      os.path.getsize(diag.path()))
diag.LIMIT_BYTES, diag.ROTATE_EVERY = saved_limit, saved_every


print("\n=== G. живой раунд сервера пишет в журнал")


class W:
    """Подменный writer: собирает JSON-сообщения, ушедшие этому клиенту."""

    def __init__(self):
        self.sent = []

    def write(self, data):
        self.sent.append(json.loads(data.decode()))

    async def drain(self):
        pass

    def get_extra_info(self, _key):
        return ("26.1.2.3", 51000)

    def close(self):
        pass

    async def wait_closed(self):
        pass


class R:
    """Подменный reader: отдаёт заготовленные строки и закрывается."""

    def __init__(self, lines):
        self.lines = list(lines)

    async def readline(self):
        if not self.lines:
            return b""
        return (json.dumps(self.lines.pop(0), ensure_ascii=False) + "\n").encode()


def server(*names):
    srv = GameServer("тест")
    srv.state = S.default_state()
    writers = {}
    for name in names or ("Аня",):
        srv.state["players"][name] = dict(S.new_player(), hp=10, max_hp=10)
        handle = W()
        srv.clients[handle] = name
        writers[name] = handle
    srv.state["host"] = (names or ("Аня",))[0]
    return srv, writers


def faker(text, error=None):
    async def fake(state, actions, rolls, model=None, secret=(), roll_details=None,
                   thinking_budget=0, role=None):
        if error:
            return None, error, None
        return PA.parse_scene(text, list(state["players"])), None, "модель"
    return fake


async def run_round(srv, text, action="иду вперёд", who="Аня", error=None):
    saved = SRV.generate_scene
    SRV.generate_scene = faker(text, error)
    try:
        srv.actions[who] = action
        await srv.resolve_round()
    finally:
        SRV.generate_scene = saved


log = fresh("раунд")
srv, _writers = server("Аня")
asyncio.run(run_round(srv, "### ВСЕМ\nОтряд идёт по тракту.", action="иду на север"))
body = text_of()
check("заявки раунда записаны", "раунд начат: Аня — иду на север" in body, )
check("метка раунда стоит на строках раунда", "[р1] раунд начат" in body)
check("конец раунда записан со временем", "раунд отработан за" in body)
check("раунды посчитаны", diag.counters().get("раундов") == 1, diag.counters())
check("метка снята после раунда", diag.mark() == "", diag.mark())

log = fresh("битая-разметка")
srv, _writers = server("Аня")
# Блок ДЕЙСТВИЯ у модели больше не запрашивается: его приход означает, что она пишет
# по прежней инструкции. Парсер такие блоки складывал в dropped, а читать их было некому.
asyncio.run(run_round(srv, "### ВСЕМ\nПроза.\n### ДЕЙСТВИЯ\n- осмотреться\n"
                           "### ХП: Некто\n-2"))
body = text_of()
check("блоки прежнего формата попали в журнал",
      "прежнего формата" in body and "ДЕЙСТВИЯ" in body)
check("предупреждения разметки записаны", "разметка раунда 1" in body)
check("и посчитаны", diag.counters().get("предупреждений разметки", 0) >= 1,
      diag.counters())

log = fresh("отказ-генерации")
srv, _writers = server("Аня")
asyncio.run(run_round(srv, "", error="Google перегружен (503)"))
check("отказ рассказчика записан уровнем ERROR",
      any("не состоялся" in line for line in lines_of("ERROR")), lines_of("ERROR"))
check("раунды без сцены посчитаны", diag.counters().get("раундов без сцены") == 1,
      diag.counters())

log = fresh("рукопожатие")
srv, _writers = server()
srv.state["players"].clear()
handle = W()
asyncio.run(srv.add_client(R([{"name": "Аня"}, {"command": "/players"}]), handle))
body = text_of()
check("вход записан с адресом и протоколом",
      "вошёл Аня с 26.1.2.3:51000" in body and "протокол сервера" in body)
check("команда игрока записана", "← Аня: /players" in body)
check("выход записан", "вышел Аня" in body)
check("подключения посчитаны", diag.counters().get("подключений") == 1, diag.counters())

log = fresh("ошибка-команды")
srv, _writers = server()
srv.state["players"].clear()


async def broken(*_a, **_k):
    raise ValueError("нарочно сломано")


srv.allowed = broken
handle = W()
asyncio.run(srv.add_client(R([{"name": "Аня"}, {"command": "/players"}]), handle))
body = text_of()
check("ошибка обработки команды даёт трассировку",
      "ValueError: нарочно сломано" in body and "обработке команды" in body)
check("и ошибки команд посчитаны",
      diag.counters().get("ошибок обработки команд") == 1, diag.counters())
check("игроку ушёл ответ про внутреннюю ошибку",
      any(message.get("type") == "error" for message in handle.sent))


print("\n=== H. ответ модели: токены, обрыв, фильтр")
log = fresh("ответ-модели")
answer = {"candidates": [{"finishReason": "STOP",
                          "content": {"parts": [{"text": "проза"}]}}],
          "usageMetadata": {"promptTokenCount": 5320, "candidatesTokenCount": 412,
                            "thoughtsTokenCount": 123, "totalTokenCount": 5855}}
GB._log_answer("модель-1", 512, 200, answer, 2.34, 3500)
body = text_of()
check("токены промпта и ответа записаны",
      "токены промпта 5320" in body and "ответа 412" in body, )
check("мысли записаны вместе с бюджетом", "мыслей 123 из 512" in body)
check("время и лимит вывода записаны", "за 2.3 с" in body and "лимит вывода 3500" in body)
check("успешный ответ не поднимает предупреждений", not lines_of("WARN"), lines_of("WARN"))
GB._log_answer("модель-1", 0, 200,
               {"candidates": [{"finishReason": "MAX_TOKENS", "content": {}}]}, 1.0, 900)
check("оборванный ответ — предупреждение",
      any("finishReason=MAX_TOKENS" in line for line in lines_of("WARN")), lines_of("WARN"))
check("и он посчитан по причине",
      diag.counters().get("ответов с finishReason=MAX_TOKENS") == 1, diag.counters())
GB._log_answer("модель-1", 0, 200, {"promptFeedback": {"blockReason": "SAFETY"}}, 1.0, 900)
check("блокировка фильтром — предупреждение",
      any("фильтром безопасности" in line for line in lines_of("WARN")))
check("и она посчитана", diag.counters().get("блокировок фильтром") == 1)


print("\n=== I. структурные инварианты")
sources = {}
for name in ("diag.py", os.path.join("dnd", "net.py"), os.path.join("dnd", "state.py"),
             os.path.join("dnd", "google_backend.py"), os.path.join("dnd", "server.py"),
             os.path.join("ui", "client.py"), os.path.join("tests", "run_all.py")):
    with open(os.path.join(ROOT, name), encoding="utf-8") as handle:
        sources[name] = handle.read()

# Инвариант с этапа 28: журнал живёт в корне и про dnd не знает, иначе его нельзя
# было бы импортировать в клиент.
check("журнал не импортирует dnd",
      "import dnd" not in sources["diag.py"] and "from dnd" not in sources["diag.py"])
check("клиент по-прежнему не импортирует dnd",
      not any(str(getattr(node, "module", "") or "").startswith("dnd")
              or any(alias.name.startswith("dnd") for alias in getattr(node, "names", []))
              for node in ast.walk(ast.parse(sources[os.path.join("ui", "client.py")]))
              if isinstance(node, (ast.Import, ast.ImportFrom))))
# Журнал необязателен для всех, кто им пользуется: отсутствие модуля не имеет права
# ронять ни раунд, ни сеть, ни сейв.
for name in (os.path.join("dnd", "net.py"), os.path.join("dnd", "state.py"),
             os.path.join("dnd", "google_backend.py"), os.path.join("dnd", "server.py"),
             os.path.join("ui", "client.py")):
    source = sources[name]
    check(f"{os.path.basename(name)} переживает отсутствие журнала",
          "import diag" in source and "except ImportError" in source
          and "_NoDiag" in source)
# Ключ едет в строке запроса, и в журнал уходит путь БЕЗ неё. Один заслон в таком
# месте ненадёжен, поэтому проверяется именно отсутствие пути в записях сети.
net_source = sources[os.path.join("dnd", "net.py")]
check("сетевой слой пишет путь без строки запроса",
      'path.split("?")[0]' in net_source)
check("и ни одна его запись не подставляет путь целиком",
      not any("diag." in line and "{path}" in line
              for line in net_source.splitlines()))
server_source = sources[os.path.join("dnd", "server.py")]
check("у сервера есть сборка отчёта одной командой", '"--report"' in server_source)
check("сводка пишется при остановке сервера", "diag.summary()" in server_source)
check("ключ регистрируется как секрет до первого запроса",
      "diag.secret(settings.api_key)" in server_source)
check("выжимка по сейву собирается на стороне dnd, а не в журнале",
      "def save_summary" in server_source)
check("набор включён в общий прогон",
      '"stage33_test"' in sources[os.path.join("tests", "run_all.py")])

diag._state["path"] = None
shutil.rmtree(TMP, ignore_errors=True)

print()
if bad:
    print(f"ЭТАП 33: ПРОВАЛОВ {len(bad)}")
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("этап 33: все проверки прошли")
