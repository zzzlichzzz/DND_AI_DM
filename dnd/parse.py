"""Разбор размеченного ответа рассказчика.

Модель размечает ответ маркерами с начала строки:

    ### ВСЕМ
    Общая часть сцены.

    ### ТОЛЬКО: Аня
    То, что узнала только Аня.

    ### ДЕЙСТВИЯ
    - осмотреть тело
    - расспросить трактирщика

    ### ЗНАНИЕ: Аня
    амулет проклят

    ### СОСТОЯНИЕ: Аня
    ранена, хромает

    ### ПРЕДМЕТЫ: Аня
    + верёвка
    - факел

Блок ЗНАНИЕ закрепляет факт, который нельзя забывать. Без имён после двоеточия факт
считается известным всем. Такие факты живут отдельно от конспекта и не сжимаются.

Блок ПРЕДМЕТЫ — дельты сумки, а не её новое содержимое. Пропущенная дельта делает
инвентарь слегка устаревшим, а забытый в абсолютном списке предмет — молча исчезнувшим.
Разбор только переводит строки в дельты; решает, что применить, state.apply_items.

Блок СОСТОЯНИЕ описывает навязанный эффект: ранен, отравлен, напуган. Это законная
territory мастера — такое с персонажем делают. Эмоции персонажа мастер НЕ задаёт,
их пишет сам игрок командой /mood.

Почему маркеры, а не JSON: проза внутри JSON требует экранирования кавычек и переводов
строк, flash-lite ломает это регулярно, и один сбитый бэкслеш убивает весь ответ целиком.
Маркеры деградируют мягко.

ГЛАВНОЕ ТРЕБОВАНИЕ: парсер не имеет права выбросить исключение и не имеет права
оставить раунд без сцены. Если разметки нет вовсе, весь ответ становится общим блоком
и игра продолжается. Перегенерации из-за формата не бывает.

Здесь же живёт parse_event — разбор ответа на сжатие раундов в событие временной шкалы.
Это отдельный запрос со своим промптом, поэтому и разбор отдельный.
"""
import re

PUBLIC = "ВСЕМ"
PRIVATE = "ТОЛЬКО"
OPTIONS = "ДЕЙСТВИЯ"
KNOWLEDGE = "ЗНАНИЕ"
CONDITION = "СОСТОЯНИЕ"
ITEMS = "ПРЕДМЕТЫ"

# Маркер ловим по началу строки. Терпим любое число #, ведущие пробелы, обёртку в * и _,
# цитату >, отсутствие двоеточия, любой регистр.
# Дефиса в заборе намеренно нет: иначе строка прозы «- Всем стало ясно» стала бы маркером.
_MARKER = re.compile(
    r"^(?P<fence>[\s#*_>]*)(?P<word>ВСЕМ|ТОЛЬКО|ДЕЙСТВИЯ|ЗНАНИЕ|СОСТОЯНИЕ|ПРЕДМЕТЫ)"
    r"[ \t]*[:：\-—]?[ \t]*(?P<rest>.*?)[ \t]*[*_#]*[ \t]*$",
    re.IGNORECASE)
# Голое слово без решётки и звёздочек принимаем только заглавными: иначе строка
# «Всем стало ясно, что дверь заперта» съела бы следующий абзац как чужой блок.
_BARE_FENCE = re.compile(r"[#*_>]")
# Имя после ТОЛЬКО: ник не длиннее 32, немного запаса на опечатки. Плюс предел на число
# слов — ник это одно-два слова, а не предложение с запятыми.
NAME_MAX = 36
NAME_MAX_WORDS = 6
# Блок ДЕЙСТВИЯ: сколько вариантов и какой длины принимаем.
OPTIONS_MAX = 6
OPTION_CHARS = 120
# Блок ЗНАНИЕ: сколько фактов за один раунд и какой длины. Общий предел на всё
# накопленное живёт в state.py — здесь только защита от одного болтливого ответа.
FACTS_MAX = 5
FACT_CHARS = 200
# Блок ПРЕДМЕТЫ: сколько дельт за один раунд на одного персонажа. Предел жёсткий, потому
# что это единственная защита от «модель решила переписать сумку целиком»: за раунд честно
# меняется одна-две вещи, а десяток дельт — признак того, что она сочиняет, а не считает.
ITEMS_MAX = 6
# Маркеры ВСЕМ и ДЕЙСТВИЯ аргумента не имеют, поэтому хвост должен быть пустым
# или чисто знаковым. Так «Действия отряда были опрометчивы» не станет маркером.
_PUNCT_ONLY = re.compile(r"^[\s:：.\-—*_#]*$")
_BULLET = re.compile(r"^[\s]*(?:[-—*•·]|\d+[.)])[\s]*")
# Строка, которая ВЫГЛЯДИТ маркером, но им не является: «### ХП: Аня», «### ИТОГ».
# Такая строка обязана ЗАКРЫТЬ текущий блок, а не прилипнуть к нему.
#
# Найдено замером этапа 9 и оказалось старым дефектом: неизвестный маркер после
# «### ПРЕДМЕТЫ» превращал «### ХП: Аня / +8» в предмет с названием «8», а после
# «### ЗНАНИЕ» закреплял факты «ХП» и «3». То есть выдуманный моделью блок портил
# структурные данные, а не просто терялся.
#
# Требуем настоящую решётку: по одним звёздочкам нельзя, иначе «**ОГР ЗАРЫЧАЛ**»
# отрезало бы кусок прозы. Требуем слово ЦЕЛИКОМ заглавными и минимум из двух букв,
# и запрещаем строчную букву сразу за ним: иначе «### Аня осматривает зал» — обычный
# markdown-заголовок в прозе — считался бы маркером и отрезал бы следующий абзац.
_MARKERISH = re.compile(r"^[\s]*#{1,6}[ \t*_]*(?P<word>[А-ЯЁA-Z][А-ЯЁA-Z0-9]{1,23})"
                        r"(?![а-яёa-z])")
UNKNOWN = "НЕИЗВЕСТНО"


def _classify(line):
    """Возвращает (тип блока, аргумент) либо None, если строка не маркер.

    Для строки, похожей на маркер, но с неизвестным словом, возвращает (UNKNOWN, слово):
    такая строка закрывает предыдущий блок, а её содержимое отбрасывается.
    """
    match = _MARKER.match(line)
    if not match:
        # Не наш маркер. Но если это вообще похоже на маркер — «### ХП: Аня», «### ИТОГ» —
        # он всё равно обязан закрыть текущий блок, иначе чужой текст прилипнет к нашим
        # структурным данным.
        strange = _MARKERISH.match(line)
        if strange:
            return (UNKNOWN, strange.group("word").strip())
        return None
    word, rest, fence = match.group("word"), match.group("rest"), match.group("fence")
    bare = not _BARE_FENCE.search(fence or "")
    if bare and word != word.upper():
        return None
    upper = word.upper()
    if upper in (PUBLIC, OPTIONS):
        if _PUNCT_ONLY.match(rest):
            return (upper, "")
        # «### ВСЕМ и Ане» маркером ВСЕМ не является, но решётка выдаёт намерение
        # начать новый блок. Закрываем текущий, чтобы хвост не прилип.
        return (UNKNOWN, upper) if _BARE_FENCE.search(fence or "") else None
    name = rest.strip(" \t:：-—*_#")
    # ЗНАНИЕ без имён — факт, известный всем. У ТОЛЬКО адресат обязателен.
    if upper == KNOWLEDGE and not name:
        return (KNOWLEDGE, "")
    if not name or len(name) > NAME_MAX or len(name.split()) > NAME_MAX_WORDS:
        return (UNKNOWN, upper) if _BARE_FENCE.search(fence or "") else None
    return (upper, name)


def _distance(first, second):
    """Расстояние Левенштейна. Нужно, чтобы «Анна» и «аня» находили «Аня»."""
    if first == second:
        return 0
    previous = list(range(len(second) + 1))
    for index, left in enumerate(first, 1):
        current = [index]
        for position, right in enumerate(second, 1):
            current.append(min(previous[position] + 1, current[position - 1] + 1,
                               previous[position - 1] + (left != right)))
        previous = current
    return previous[-1]


def _fold(text):
    return " ".join(text.split()).casefold()


def match_name(raw, names):
    """Лестница сопоставления: точное, без регистра, префикс, подстрока, опечатка.

    На каждой ступени требуется единственный кандидат. Двусмысленность передаётся
    следующей, более мягкой ступени, а не решается наугад.

    Опечатка допускается до двух правок, но только при совпадении первой буквы. Иначе
    «Оля» и «Аня» тоже оказались бы в двух правках друг от друга. Модель портит окончание
    («Аня» → «Анна»), а не начало.
    """
    names = [name for name in names if isinstance(name, str) and name]
    if not names:
        return None
    if raw in names:
        return raw
    target = _fold(raw)
    if not target:
        return None

    def typo(name):
        folded = _fold(name)
        if not folded or folded[0] != target[0]:
            return False
        return _distance(target, folded) <= (1 if len(folded) <= 2 else 2)

    def substring(name):
        folded = _fold(name)
        # Длинную фразу не сопоставляем с коротким именем: «Аня встала и пошла...»
        # не должно опознаваться как «Аня».
        if len(target) > len(folded) * 2:
            return False
        return target in folded or folded in target

    rungs = [
        [name for name in names if _fold(name) == target],
        # Только как сокращение: «Бор» -> «Борис». Обратное направление ловило бы любую
        # фразу, начинающуюся с имени, — «Аня встала и пошла» опознавалось бы как «Аня».
        [name for name in names if _fold(name).startswith(target)],
        [name for name in names if substring(name)],
        [name for name in names if typo(name)],
    ]
    for candidates in rungs:
        if len(candidates) == 1:
            return candidates[0]
    return None


# Модель может адресовать блок нескольким персонажам сразу. Поддерживаем это честно:
# отбрасывать такой блок значит терять текст, а отдавать первому — терять его для остальных.
_SPLIT_NAMES = re.compile(r"\s*(?:[,;/+&]|\bи\b|\band\b)\s*", re.IGNORECASE)


def match_names(argument, names):
    """Возвращает (список опознанных имён, список неопознанных частей)."""
    matched, unknown = [], []
    for part in _SPLIT_NAMES.split(argument):
        part = part.strip()
        if not part:
            continue
        name = match_name(part, names)
        if name is None:
            unknown.append(part)
        elif name not in matched:
            matched.append(name)
    return matched, unknown


def _clean_options(chunk):
    options = []
    for line in chunk.splitlines():
        line = _BULLET.sub("", line).strip(" \t*_#—-")
        if line and len(options) < OPTIONS_MAX:
            options.append(line[:OPTION_CHARS])
    return options


def _clean_facts(chunk, addressees=()):
    """Одна строка — один факт. Модель охотнее пишет списком, чем абзацем.

    Замерено на живой модели: она дублирует имя внутрь текста факта («Амулет проклят: Аня»),
    хотя имя уже стоит после двоеточия в маркере и хотя инструкция это запрещает. Хвост
    срезаем, иначе факт отрендерится как «Знает только Аня: Амулет проклят: Аня».

    Точка после имени в срезаемый хвост входит: замерено на этапе 8, модель написала
    «Медальон вибрирует при касании: Аня.» — с точкой, и без неё хвост не срезался.
    """
    facts = []
    for line in chunk.splitlines():
        line = _BULLET.sub("", line).strip(" \t*_#—-")
        for name in addressees:
            line = re.sub(rf"[\s]*[:：\-—(\[]+\s*{re.escape(name)}\s*[)\]]*[.;,!]*\s*$", "",
                          line, flags=re.IGNORECASE)
        line = line.strip(" \t:：—-()[]")
        if line and len(facts) < FACTS_MAX:
            facts.append(line[:FACT_CHARS])
    return facts


# Дельта предмета: знак, потом название. Знак обязателен — см. _clean_items.
# Минус принимаем во всех начертаниях, которыми модель его пишет: дефис, минус, тире.
_DELTA = re.compile(r"^[\s*_>#]*(?P<sign>[+＋]|[-−–—])[\s]*(?P<rest>.+?)[\s*_#]*$")
# Количество: «факел x2», «факел х2», «факел *2», «факел (2)», «2 факела».
# Латинская x и кириллическая х выглядят одинаково, и модель пишет обе.
# Число со своим знаком количеством НЕ считается: «меч +2» и «щит -1» — это названия
# магических предметов, и распад «меча +2» на два «меча +» был бы хуже любого промаха
# в подсчёте. Поэтому знак перед числом запрещён явно.
_COUNT_TAIL = re.compile(r"(?<![+\-−–—])[\s]*[(\[]?\s*(?:[xх×*]|шт\.?)?\s*(?P<count>\d{1,3})\s*"
                         r"(?:шт\.?)?\s*[)\]]?$", re.IGNORECASE)
_COUNT_HEAD = re.compile(r"^(?P<count>\d{1,3})\s*(?:шт\.?)?\s+(?P<rest>.+)$")
# Больше этого за один раунд одному персонажу не выдают. Спорные «+ факел x50» — признак
# того, что модель сочиняет, а не считает, и такую дельту лучше урезать, чем применить.
ITEM_COUNT_MAX = 10
# Чем модель обозначает «изменений нет». Без этого «- нет» снимало бы предмет «нет».
ITEMS_NOTHING = {"нет", "ничего", "без изменений", "не изменилось", "пусто", "-", "—"}


def _split_count(text):
    """Возвращает (название, количество). Количество всегда 1..ITEM_COUNT_MAX."""
    head = _COUNT_HEAD.match(text)
    if head:
        # «2 факела» — но «2 меча» так и останется «меча»: приводить к именительному
        # нечем, а item_key в state всё равно сравнивает усечённые основы.
        return head.group("rest").strip(), min(int(head.group("count")), ITEM_COUNT_MAX)
    tail = _COUNT_TAIL.search(text)
    if tail and tail.start() > 0:
        return text[:tail.start()].strip(), min(int(tail.group("count")), ITEM_COUNT_MAX)
    return text.strip(), 1


def _clean_items(chunk):
    """Дельты сумки: [{"add": bool, "item": str}]. Два экземпляра — две записи.

    Знак ОБЯЗАТЕЛЕН. Строка без знака отбрасывается, и это главное решение здесь: модель
    охотно пишет под маркером всю сумку целиком, и если считать такие строки добавлениями,
    каждый раунд удваивал бы инвентарь. Пропущенная дельта делает сумку слегка устаревшей,
    а перечисленная целиком сумка — вдвое большей, причём молча.

    Количество разбирается здесь, а хранится повторами: «+ факел x2» — две записи. Так
    снятие одного факела остаётся удалением одного элемента, без арифметики над счётчиками.
    """
    deltas = []
    for line in chunk.splitlines():
        match = _DELTA.match(line)
        if not match:
            continue
        name, count = _split_count(match.group("rest").strip(" \t*_#:："))
        name = " ".join(name.split())
        if not name or name.casefold() in ITEMS_NOTHING:
            continue
        add = match.group("sign") in "+＋"
        for _ in range(min(count, max(0, ITEMS_MAX - len(deltas)))):
            deltas.append({"add": add, "item": name})
    return deltas




# Ответ сжатия размечен двумя строками: НАЗВАНИЕ и ИТОГ. Отдельный разбор, а не parse_scene:
# у сжатия другой промпт, другой ответ и другая цена ошибки — сцену терять нельзя,
# а событие без названия вполне работает.
_EVENT_LINE = re.compile(r"^[\s#*_>]*(?P<word>НАЗВАНИЕ|ИТОГ)[\s]*[:：\-—][ \t]*(?P<rest>.*?)"
                         r"[ \t]*[*_#]*[ \t]*$", re.IGNORECASE)


def parse_event(text):
    """Разбирает ответ сжатия: возвращает (название, итог). Не бросает исключений.

    Двоеточие или тире после слова обязательно, в отличие от маркеров сцены: строка
    «Итог этого боя был печален» — обычная проза, и съедать её как маркер нельзя.

    Если строки НАЗВАНИЕ нет, название пустое, а итогом становится весь ответ. Событие
    без имени читается хуже, но потерять из-за формата десяток свёрнутых раундов — хуже.
    """
    title, outcome = "", []
    try:
        for line in str(text or "").splitlines():
            match = _EVENT_LINE.match(line)
            if match and match.group("word").upper() == "НАЗВАНИЕ":
                title = title or match.group("rest").strip(" \t:：-—*_#»«\"")
            elif match:
                outcome.append(match.group("rest").strip(" \t*_#"))
            else:
                outcome.append(line)
        return title, " ".join("\n".join(outcome).split())
    except Exception:
        # Сюда попасть не должно, но сжатие не имеет права уронить фоновую задачу.
        return "", " ".join(str(text or "").split())


def parse_scene(text, names):
    """Разбирает ответ модели. Никогда не бросает исключений.

    Возвращает словарь: public, private {имя: текст}, options [строки],
    knowledge [{text, knows}], conditions {имя: текст}, items {имя: [{add, item}]},
    warnings [строки].
    Предупреждения предназначены хосту, игрокам их показывать не нужно.
    """
    warnings = []
    empty = {"public": str(text or "").strip(), "private": {}, "options": [],
             "knowledge": [], "conditions": {}, "items": {}, "warnings": warnings}
    try:
        return _parse(str(text or ""), list(names or []), warnings)
    except Exception as error:
        # Сюда попасть не должно, но раунд важнее чистоты: отдаём текст как общий.
        warnings.append(f"парсер упал ({type(error).__name__}: {error}), весь ответ стал общим")
        return empty


def _parse(text, names, warnings):
    chunks = [(PUBLIC, "", [])]
    for line in text.splitlines():
        marker = _classify(line)
        if marker and marker[0] == UNKNOWN:
            # Строка, похожая на маркер, но с неизвестным словом или негодным аргументом.
            # Главное: она ЗАКРЫВАЕТ текущий блок. Сама строка при этом остаётся текстом —
            # иначе «### ТОЛЬКО: Аня встала и пошла к двери» потеряло бы прозу, а терять
            # текст запрещено. Куда уходит содержимое, решается ниже.
            chunks.append((UNKNOWN, marker[1], [line]))
        elif marker:
            chunks.append((marker[0], marker[1], []))
        else:
            chunks[-1][2].append(line)

    public_parts, options_parts, private, knowledge = [], [], {}, []
    conditions = {}
    items = {}
    for kind, argument, lines in chunks:
        body = "\n".join(lines).strip()
        if not body:
            continue
        if kind == UNKNOWN:
            # В общий текст, а не в мусор: тот же выбор, что для личного блока с
            # неопознанным именем. Игрок увидит лишнюю строку разметки — это косметика,
            # а потерянный абзац сцены не восстановить. Хосту говорим: по предупреждению
            # видно, что модель просит блок, которого в формате нет.
            warnings.append(f"неизвестный блок «{argument}» ушёл в общий текст")
            public_parts.append(body)
            continue
        if kind == PUBLIC:
            public_parts.append(body)
        elif kind == OPTIONS:
            options_parts.append(body)
        elif kind == ITEMS:
            matched, _unknown = match_names(argument, names)
            if not matched:
                # Выдать вещь не тому игроку хуже, чем не выдать никому: сцена и так
                # описала происходящее словами, а чужая сумка — это уже неверное состояние.
                warnings.append(f"предметы для неизвестного имени «{argument}» не применены")
                continue
            deltas = _clean_items(body)
            if not deltas:
                # Модель написала маркер, но без знаков: скорее всего перечислила сумку
                # целиком. Молчать нельзя — иначе хост не узнает, почему ничего не изменилось.
                warnings.append(f"в блоке предметов «{argument}» нет ни одной дельты со знаком "
                                f"+ или -, применять нечего")
                continue
            for name in matched:
                # Повторный маркер того же адресата дописывает, а не перезатирает: дельты
                # складываются, в отличие от состояния, которое заменяется целиком.
                items.setdefault(name, []).extend(deltas)
        elif kind == CONDITION:
            matched, _unknown = match_names(argument, names)
            if not matched:
                # Приписать «отравлен» не тому игроку хуже, чем не приписать никому:
                # состояние держится раундами, а текст сцены и так всё описал.
                warnings.append(f"состояние для неизвестного имени «{argument}» не применено")
                continue
            for name in matched:
                conditions[name] = " ".join(body.split())
        elif kind == KNOWLEDGE:
            knows = []
            if argument:
                knows, unknown = match_names(argument, names)
                if not knows:
                    # Факт без опознанного адресата не закрепляем: приписать его не тому
                    # хуже, чем не закрепить вовсе — сам факт всё равно есть в тексте сцены.
                    warnings.append(f"факт для неизвестного имени «{argument}» не закреплён")
                    continue
                for part in unknown:
                    warnings.append(f"в маркере знания «{argument}» не опознано имя «{part}»")
            for fact in _clean_facts(body, knows):
                knowledge.append({"text": fact, "knows": list(knows)})
        else:
            matched, unknown = match_names(argument, names)
            if not matched:
                # Ни одного адресата. Текст не теряем и раунд не останавливаем, но хост
                # должен знать: возможно, модель придумала персонажа.
                warnings.append(f"личный блок для неизвестного имени «{argument}» "
                                f"ушёл в общий текст")
                public_parts.append(body)
                continue
            # О частях списка сообщаем только когда часть адресатов всё же опознана:
            # иначе на одну ошибку хост получал бы два предупреждения об одном и том же.
            for part in unknown:
                warnings.append(f"в маркере «{argument}» не опознано имя «{part}»")
            if len(matched) == 1 and matched[0] != argument.strip():
                warnings.append(f"имя «{argument}» опознано как «{matched[0]}»")
            for name in matched:
                # Повторный маркер того же адресата дописывает, а не перезатирает.
                private[name] = f"{private[name]}\n\n{body}" if name in private else body

    if len(chunks) == 1:
        warnings.append("в ответе нет ни одного маркера, весь текст стал общим")
    return {"public": "\n\n".join(public_parts).strip(),
            "private": private,
            "options": _clean_options("\n".join(options_parts)),
            "knowledge": knowledge,
            "conditions": conditions,
            "items": items,
            "warnings": warnings}
