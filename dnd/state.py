import json
import os

try:
    from . import config
except ImportError:
    import config

REQUIRED = {"round": 1, "story": "Приключение начинается.", "players": {}, "history": [],
            "events": [], "premise": "", "private": {}, "options": [], "knowledge": []}
# description, traits и skills задаёт игрок, mood тоже: рассказчику запрещено решать,
# что персонаж чувствует. conditions пишет и рассказчик (навязанный эффект), и игрок,
# чтобы снять залипшее. inventory наполняет хост (/give) и опустошает игрок (/drop):
# положить себе предмет — заявление о мире, выбросить свой — заявление о себе.
#
# ВНИМАНИЕ: dict(PLAYER_DEFAULTS) больше не годится для нового игрока — список inventory
# оказался бы общим для всех. Заводить игрока только через new_player().
PLAYER_DEFAULTS = {"description": "", "traits": "", "skills": "", "conditions": "", "mood": "",
                   "inventory": [], "hp": 10, "max_hp": 10}


def new_player():
    """Свежая карточка. Отдельная функция, а не dict(PLAYER_DEFAULTS): shallow-копия
    отдала бы всем игрокам ОДИН список предметов, и находка одного пополняла бы сумки всех."""
    return {key: list(value) if isinstance(value, list) else value
            for key, value in PLAYER_DEFAULTS.items()}
# Предел на каждое текстовое поле карточки. Всё это уходит в промпт каждый раунд,
# поэтому длину ограничиваем в состоянии, а не надеемся на совесть игрока.
PLAYER_TEXT_LIMITS = {"description": 300, "traits": 150, "skills": 200,
                      "conditions": 150, "mood": 120}
# Дословную историю на диске держим щедро: сколько из неё уйдёт в промпт,
# решает бюджет токенов, а не этот предел.
HISTORY_LIMIT = 200


def default_state():
    return {"round": 1, "story": "Приключение начинается.", "players": {}, "history": [],
            "events": [], "premise": "", "private": {}, "options": [], "knowledge": []}


# Варианты действий приходят от модели, поэтому длину и количество ограничиваем здесь,
# а не надеемся, что она послушалась инструкции.
OPTIONS_LIMIT = 6
OPTION_CHARS = 120
# Закреплённые факты. Уходят в промпт КАЖДЫЙ раунд и никогда не сжимаются, поэтому предел
# жёсткий: 20 записей по 200 символов — это ~1700 токенов, около десятой доли бюджета.
KNOWLEDGE_LIMIT = 20
FACT_CHARS = 200
# Временная шкала событий — замена прозаического конспекта (этап 7). Штучный предел здесь
# страховочный: настоящий ограничитель — общий бюджет шкалы в символах, он живёт в настройках
# (digest_max_chars) и применяется в trim_events, потому что state.py настроек не видит.
EVENTS_LIMIT = 30
EVENT_TITLE_CHARS = 60
# Предел на итог одного события. Модель просят уложиться в EVENT_ASK_CHARS, а обрезаем по
# этому, с запасом: обрезка рубит фразу посередине, и запас нужен, чтобы это было редкостью.
EVENT_CHARS = 500
EVENT_ASK_CHARS = 400
# Инвентарь. Уходит в промпт каждый раунд в карточке игрока, поэтому предел жёсткий.
# 20 предметов по 40 символов — это ~330 токенов на игрока в худшем случае, а реально
# втрое меньше: названия предметов короткие.
INVENTORY_LIMIT = 20
ITEM_CHARS = 40


def clean_options(options):
    if not isinstance(options, list):
        return []
    return [text.strip()[:OPTION_CHARS] for text in options[:OPTIONS_LIMIT]
            if isinstance(text, str) and text.strip()]


def clean_knowledge(entries):
    """Проверяет и приводит факты к схеме {text, knows}. Лимит НЕ применяет.

    knows — список имён игроков, которым факт известен. Пустой список означает «известно
    всем». Третьего состояния нет намеренно: факт, которого не знает никто, незачем
    закреплять отдельно от текста сцены.

    Обрезка по KNOWLEDGE_LIMIT живёт в normalize и merge_knowledge. Если резать здесь,
    лишние факты отсекались бы ещё до слияния, и счётчик вытеснения всегда был бы нулём —
    хост не узнал бы, что закреплённое навсегда молча теряется.
    """
    if not isinstance(entries, list):
        return []
    clean = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        text = entry.get("text")
        if not isinstance(text, str) or not text.strip():
            continue
        knows = entry.get("knows")
        knows = [name for name in knows if isinstance(name, str) and name.strip()] \
            if isinstance(knows, list) else []
        clean.append({"text": " ".join(text.split())[:FACT_CHARS],
                      "knows": sorted(set(knows))})
    return clean


# Слова короче этого в сравнении фактов не участвуют: предлоги и союзы совпадают всегда.
FACT_WORD_MIN = 4
# Сравниваем усечённые основы, а не слова целиком. Русские падежи иначе ломают сравнение:
# «амулет» и «амулета», «проклят» и «проклятие» — это одно и то же для смысла факта.
FACT_STEM = 5
# Меньше двух значимых основ — сравниваем только точно: по одной основе «амуле»
# склеилось бы несвязанное.
FACT_WORDS_FOR_FUZZY = 2


def _fact_stems(text):
    # Ё и Е — одна буква, см. _yo: иначе «зелёное зелье» и «зеленое зелье» заняли бы
    # два слота из двадцати.
    cleaned = "".join(char if char.isalnum() or char.isspace() else " " for char in _yo(text))
    return {word[:FACT_STEM] for word in cleaned.split() if len(word) >= FACT_WORD_MIN}


def _same_fact(first, second):
    """Один ли это факт, сказанный разными словами.

    Замерено на живой модели: она переписывает уже закреплённый факт другими словами
    каждый раунд, несмотря на прямой запрет в промпте. Точного сравнения текстов не хватает,
    иначе двадцать слотов забьются пересказами одного и того же.

    Правило — вложенность основ. «Проклятие амулета» вложено в «Аня подслушала, что амулет
    проклят», значит это один факт.

    Правило намеренно СТРОГОЕ, а не пороговое. Ошибки несимметричны: склеить два разных
    факта значит потерять закреплённый навсегда, причём молча. Не склеить пересказ значит
    занять лишний слот из двадцати — это видно в /context и снимается через /forget.
    Поэтому пересказы с новыми подробностями останутся отдельными записями, и это осознанно.
    """
    if first.casefold() == second.casefold():
        return True
    left, right = _fact_stems(first), _fact_stems(second)
    if len(left) < FACT_WORDS_FOR_FUZZY or len(right) < FACT_WORDS_FOR_FUZZY:
        return False
    return left <= right or right <= left


def merge_knowledge(existing, additions):
    """Добавляет факты, склеивая повторы.

    Модель охотно повторяет один и тот же факт каждый раунд, поэтому дубликаты не копятся:
    у уже известного факта только расширяется список знающих. При склейке остаётся более
    подробная формулировка — она информативнее для мастера.

    Возвращает (новый список, сколько вытеснено по лимиту).
    """
    result = clean_knowledge(existing)
    for entry in clean_knowledge(additions):
        known = next((item for item in result if _same_fact(item["text"], entry["text"])), None)
        if known is None:
            result.append(entry)
            continue
        if len(entry["text"]) > len(known["text"]):
            known["text"] = entry["text"]
        if entry["knows"] and known["knows"]:
            known["knows"] = sorted(set(known["knows"]) | set(entry["knows"]))
        else:
            # Пустой список — «известно всем», он поглощает любой частный список.
            known["knows"] = []
    dropped = max(0, len(result) - KNOWLEDGE_LIMIT)
    return result[-KNOWLEDGE_LIMIT:], dropped


def knowledge_for(knowledge, name):
    """Факты, которые вправе видеть этот игрок, с признаком тайности.

    Признак нужен клиенту: игрок должен понимать, что именно он знает в одиночку, иначе
    смысла в приватности нет — он проговорится, просто не догадавшись, что это тайна.
    """
    return [{"text": entry["text"], "secret": bool(entry["knows"])}
            for entry in clean_knowledge(knowledge)
            if not entry["knows"] or name in entry["knows"]]


def _round_number(value):
    return value if isinstance(value, int) and value > 0 else 0


def clean_events(entries):
    """Проверяет и приводит события к схеме {title, outcome, from, to}.

    Границы раундов — плоские числа, а не пара в списке: проверять одно поле проще,
    чем список из двух элементов, который битый сейв может прислать любой длины.

    Итог сворачивается в одну строку: шкала уходит в промпт целиком, и переводы строк
    внутри события мешали бы отличать одно событие от другого.
    """
    if not isinstance(entries, list):
        return []
    clean = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        outcome = entry.get("outcome")
        if not isinstance(outcome, str) or not outcome.strip():
            continue
        title = entry.get("title")
        clean.append({"title": " ".join(title.split())[:EVENT_TITLE_CHARS]
                               if isinstance(title, str) else "",
                      "outcome": " ".join(outcome.split())[:EVENT_CHARS],
                      "from": _round_number(entry.get("from")),
                      "to": _round_number(entry.get("to"))})
    return clean[-EVENTS_LIMIT:]


def trim_events(entries, limit_chars):
    """Держит шкалу в бюджете символов: лишнее выпадает с самого старого конца.

    Возвращает (события, сколько выпало).

    Последнее событие не выпадает никогда, даже если одно оно длиннее бюджета. Иначе
    длинный итог свежей арки обнулял бы всю шкалу целиком — тихая потеря всего прошлого
    вместо потери самого древнего.
    """
    events = clean_events(entries)
    limit = max(EVENT_CHARS, limit_chars)
    total = sum(len(item["title"]) + len(item["outcome"]) for item in events)
    dropped = 0
    while len(events) > 1 and total > limit:
        gone = events.pop(0)
        total -= len(gone["title"]) + len(gone["outcome"])
        dropped += 1
    return events, dropped


def _migrate_digest(state):
    """Старый прозаический конспект становится первым событием шкалы.

    До этапа 7 всё сжатое прошлое лежало одной строкой в digest. Выбросить её значит
    потерять начало чужой партии при обновлении, поэтому она въезжает на шкалу как
    событие без границ раундов: настоящих границ у неё никогда и не было.
    """
    legacy = state.pop("digest", "")
    if isinstance(legacy, str) and legacy.strip():
        state["events"] = [{"title": "Ранее", "outcome": legacy, "from": 0, "to": 0}] \
                          + (state["events"] if isinstance(state.get("events"), list) else [])


# Падежные окончания русских существительных, от длинных к коротким: порядок важен,
# берётся первое совпавшее. Список нарочно небольшой — пропущенное совпадение безопасно
# (предмет не найдётся, игрок увидит отказ), а лишнее склеивание снимет НЕ ТОТ предмет.
_ITEM_ENDINGS = ("ами", "ями", "ов", "ев", "ей", "ой", "ые", "ых", "ам", "ям", "ах", "ях",
                 "ом", "ем", "у", "ю", "ы", "и", "а", "я", "е", "о", "ь")
# Короче этого основа не режется: у коротких слов окончание неотличимо от корня.
ITEM_STEM_MIN = 3


def _item_stem(word):
    for ending in _ITEM_ENDINGS:
        if word.endswith(ending) and len(word) - len(ending) >= ITEM_STEM_MIN:
            return word[:-len(ending)]
    return word


# Ё и Е считаем одной буквой. Замерено на живой модели: в одной и той же сессии она пишет
# и «верёвку», и «веревка». Игроки печатают то же самое кто как. Без нормализации /drop
# веревка не находил бы «верёвку», а на этапе 8 модель предлагала бы снять предмет,
# которого якобы нет.
def _yo(text):
    return str(text).casefold().replace("ё", "е")


def item_key(text):
    """Ключ сравнения предметов: «верёвка», «верёвки» и «верёвкой» дают одно и то же.

    Почему НЕ расстояние Левенштейна, которым сопоставляются ники: у ников нет открытого
    словаря, их 4-6 и выбирают их люди, избегая похожих. Названия предметов — сотни слов,
    и коротких среди них полно: «меч» и «мех», «лук» и «люк», «кол» и «кот», «нож» и «ноги»
    различаются одной-двумя правками. Отсечение падежного окончания ловит «ножи»/«нож»
    и при этом оставляет «нож» и «ноги» разными предметами.
    """
    letters = "".join(char if char.isalnum() or char.isspace() else " " for char in _yo(text))
    return tuple(_item_stem(word) for word in letters.split())


def clean_inventory(items):
    """Названия предметов списком строк.

    Дубликаты РАЗРЕШЕНЫ намеренно: два факела — это два факела, и снятие одного не должно
    убирать оба. На экране они сворачиваются в «факел x2», то есть повтор в данных стоит
    дешевле, чем поле со счётчиком: снятие одного экземпляра — это удаление одного элемента.
    """
    if not isinstance(items, list):
        return []
    clean = []
    for text in items:
        if not isinstance(text, str):
            continue
        text = " ".join(text.split())[:ITEM_CHARS]
        if text:
            clean.append(text)
    return clean[:INVENTORY_LIMIT]


def match_item(raw, items):
    """Индекс предмета в сумке или None. Лестница: точно, по основам, по началу названия.

    На каждой ступени нужен единственный кандидат — как в match_name. Но однозначность
    считается по РАЗНЫМ ключам, а не по числу совпадений: два одинаковых факела это один
    предмет в двух экземплярах, а «зелье» при «зелье лечения» и «зелье силы» — настоящая
    двусмысленность, и угадывать её нельзя.
    """
    items = [text for text in items if isinstance(text, str)]
    target = " ".join(str(raw).split()).casefold()
    if not target or not items:
        return None
    exact = [index for index, text in enumerate(items) if text.casefold() == target]
    if exact:
        return exact[0]
    key = item_key(target)
    if not key:
        return None
    same = [index for index, text in enumerate(items) if item_key(text) == key]
    if same:
        return same[0]
    starts = [index for index, text in enumerate(items) if item_key(text)[:len(key)] == key]
    if len({item_key(items[index]) for index in starts}) == 1:
        return starts[0]
    return None


# Причины отказа. Коды, а не готовые фразы: state.py не знает, кому он объясняет —
# игроку в чат, хосту в консоль или панели в интерфейсе. Формулировки живут в server.py.
ITEM_MISSING = "missing"
ITEM_AMBIGUOUS = "ambiguous"
ITEM_FULL = "full"
ITEM_TOO_MANY = "too_many"
ITEM_DUPLICATE = "duplicate"
# Сколько экземпляров одного предмета терпим, когда предмет выдаёт человек. Два факела —
# это два факела, а пять верёвок — уже признак опечатки или спама.
ITEM_SAME_MAX = 4


def apply_items(inventory, deltas, limit=INVENTORY_LIMIT, trusted=True):
    """Применяет дельты сумки. Возвращает (новый список, список изменений).

    Единственный путь изменения инвентаря: и рассказчик, и /give, и /drop идут сюда.
    Иначе проверки пришлось бы держать в трёх местах, и они бы разъехались.

    Изменение: {"add": bool, "item": str, "ok": bool, "reason": код}. При успешном снятии
    в item лежит название КАК ОНО ЛЕЖАЛО в сумке, а не как его назвали: игрок написал
    «верёвкой», а снялась «верёвка», и объявлять надо второе.

    trusted=False — источник дельт ненадёжен (рассказчик). Тогда добавление предмета,
    который в сумке УЖЕ ЕСТЬ, отклоняется. Причина замерена, а не предположена: за шесть
    живых раундов модель дважды переписала предмет, которым персонаж просто воспользовался,
    — сначала ложным минусом («смотал верёвку» → «- верёвка»), потом, после правки промпта,
    ложным плюсом («укладывает верёвку в сумку» → «+ верёвка»). Это та же болезнь, что
    у закреплённых фактов: модель пересказывает то, что и так есть в состоянии. Формулировку
    я правил дважды, и она только меняла форму ошибки, поэтому дальше решает код.

    Цена решения: законную находку ВТОРОГО экземпляра того же предмета рассказчик выдать
    не сможет — второй факел придётся выдать хосту через /give. Промах осознанный: он
    виден и лечится одной командой, а тихо размножающиеся верёвки не видны, пока игрок
    не откроет /inv и не начнёт спорить.

    Снятия применяются раньше добавлений. Иначе обмен в полной сумке («+ меч», «- щит»)
    отказывал бы в мече из-за предмета, который в том же раунде уходит. Цена: если модель
    в одном блоке и выдала предмет, и потратила его, снятие не найдёт что снимать и
    предмет останется. Это редкость и она видна, а отказ при обмене был бы постоянным.
    """
    bag = clean_inventory(inventory)
    changes = []
    deltas = [entry for entry in (deltas if isinstance(deltas, list) else [])
              if isinstance(entry, dict) and isinstance(entry.get("item"), str)]

    def record(add, item, reason=""):
        changes.append({"add": add, "item": item, "ok": not reason, "reason": reason})

    for entry in sorted(deltas, key=lambda item: bool(item.get("add"))):
        name = " ".join(entry["item"].split())[:ITEM_CHARS]
        if not name:
            continue
        if not entry.get("add"):
            index = match_item(name, bag)
            if index is None:
                # Нет и «непонятно который» — разные отказы: во втором случае предмет есть,
                # и игроку надо сказать другое, поэтому различаем по числу разных ключей.
                key = item_key(name)
                candidates = {item_key(text) for text in bag
                              if key and item_key(text)[:len(key)] == key}
                record(False, name, ITEM_AMBIGUOUS if len(candidates) > 1 else ITEM_MISSING)
                continue
            record(False, bag.pop(index))
            continue
        if len(bag) >= limit:
            # Самое старое НЕ вытесняем: предмет — то, чем игрок рассчитывает
            # воспользоваться, и молча забрать его нельзя.
            record(True, name, ITEM_FULL)
            continue
        key = item_key(name)
        same = sum(1 for text in bag if item_key(text) == key) if key else 0
        if same and not trusted:
            record(True, name, ITEM_DUPLICATE)
            continue
        if same >= ITEM_SAME_MAX:
            record(True, name, ITEM_TOO_MANY)
            continue
        bag.append(name)
        record(True, name)
    return bag, changes


def clean_private(private):
    """Личные блоки: имя игрока -> текст, который видит только он.

    Мусор молча отбрасывается: битый сейв не должен ронять сервер.
    """
    if not isinstance(private, dict):
        return {}
    return {name: text.strip() for name, text in private.items()
            if isinstance(name, str) and isinstance(text, str) and text.strip()}


def normalize_turn(turn):
    """Приводит ход к схеме v2.

    До v2 публичная сцена лежала в поле story. Переносим в public, чтобы старые сейвы
    и старая история читались без отдельного кода совместимости в промпте и сервере.
    """
    if "public" not in turn and "story" in turn:
        turn["public"] = turn.pop("story")
    if not isinstance(turn.get("public"), str):
        turn["public"] = ""
    turn["private"] = clean_private(turn.get("private"))
    for field in ("actions", "rolls"):
        if not isinstance(turn.get(field), dict):
            turn[field] = {}
    return turn


def normalize(state):
    """Достраивает недостающие поля, чтобы старый или обрезанный сейв не ронял сервер."""
    if not isinstance(state, dict):
        return default_state()
    for key, fallback in REQUIRED.items():
        value = state.get(key)
        if type(value) is not type(fallback):
            state[key] = fallback if not isinstance(fallback, (dict, list)) else type(fallback)()
    if not isinstance(state["round"], int) or state["round"] < 1:
        state["round"] = 1
    players = state["players"]
    for name, player in list(players.items()):
        if not isinstance(player, dict):
            players[name] = new_player()
            continue
        for field, fallback in PLAYER_DEFAULTS.items():
            if not isinstance(player.get(field), type(fallback)):
                player[field] = list(fallback) if isinstance(fallback, list) else fallback
        for field, limit in PLAYER_TEXT_LIMITS.items():
            player[field] = player[field].strip()[:limit]
        # clean_inventory всегда возвращает НОВЫЙ список: даже если сейв или чужой код
        # отдали двум игрокам один и тот же объект, после загрузки сумки разъедутся.
        player["inventory"] = clean_inventory(player["inventory"])
        player["max_hp"] = max(1, player["max_hp"])
        player["hp"] = max(0, min(player["max_hp"], player["hp"]))
    state["history"] = [item for item in state["history"] if isinstance(item, dict)][-HISTORY_LIMIT:]
    for turn in state["history"]:
        normalize_turn(turn)
    state["private"] = clean_private(state.get("private"))
    state["options"] = clean_options(state.get("options"))
    state["knowledge"] = clean_knowledge(state.get("knowledge"))[-KNOWLEDGE_LIMIT:]
    # Миграция идёт после проверки типов: к этому моменту events заведомо список.
    _migrate_digest(state)
    state["events"] = clean_events(state["events"])
    return state


def load_state():
    path = config.STATE_FILE
    if not path.exists():
        return default_state()
    try:
        return normalize(json.loads(path.read_text(encoding="utf-8")))
    except (ValueError, OSError) as error:
        backup = path.with_suffix(".broken.json")
        print(f"save.json не прочитан ({error}); старый файл сохранён как {backup.name}, начинаю с чистого состояния")
        try:
            os.replace(path, backup)
        except OSError:
            pass
        return default_state()


def save_state(state):
    """Пишет через временный файл: прерванное сохранение не оставит битый сейв."""
    path = config.STATE_FILE
    temporary = path.with_suffix(".tmp")
    try:
        temporary.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporary, path)
    except OSError as error:
        print(f"не удалось сохранить состояние: {error}")
