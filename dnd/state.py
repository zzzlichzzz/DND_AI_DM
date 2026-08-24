import json
import os

try:
    from . import config
    from . import rules
except ImportError:
    import config
    import rules

REQUIRED = {"round": 1, "story": "Приключение начинается.", "players": {}, "history": [],
            "events": [], "premise": "", "private": {}, "options": [], "knowledge": [],
            "mechanics": []}
# description, traits и skills задаёт игрок, mood тоже: рассказчику запрещено решать,
# что персонаж чувствует. conditions пишет и рассказчик (навязанный эффект), и игрок,
# чтобы снять залипшее. inventory наполняет хост (/give) и опустошает игрок (/drop):
# положить себе предмет — заявление о мире, выбросить свой — заявление о себе.
#
# death_successes, death_failures, stable, dead — машина «при смерти» из 5e (этап 9).
# Счётчики хранятся в состоянии, а не выводятся из истории: спасброски идут раундами,
# и восстанавливать их из прозы прошлых сцен было бы гаданием.
#
# ВНИМАНИЕ: dict(PLAYER_DEFAULTS) больше не годится для нового игрока — список inventory
# оказался бы общим для всех. Заводить игрока только через new_player().
PLAYER_DEFAULTS = {"description": "", "traits": "", "skills": "", "conditions": "", "mood": "",
                   "inventory": [], "hp": 10, "max_hp": 10,
                   "death_successes": 0, "death_failures": 0, "stable": False, "dead": False}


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
            "events": [], "premise": "", "private": {}, "options": [], "knowledge": [],
            "mechanics": []}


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
# Механика, о которой рассказчик ещё не знает: спасброски от смерти и попытки помощи
# (этап 9). Живёт в состоянии, а не только в памяти сервера, чтобы перезапуск не терял
# броски, которые игроки уже увидели: сцена после перезапуска иначе разошлась бы с чатом.
# Предел нужен потому, что при недоступной модели раунд не сгорает и факты копятся.
MECHANICS_LIMIT = 12
MECHANICS_CHARS = 200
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


# Состояния персонажа. Строки, а не набор флагов: состояние надо печатать в промпт,
# в карточку и в объявление, и три места, каждое со своим «если dead, иначе если...»,
# разъехались бы при первом же новом состоянии.
ALIVE = "alive"
DYING = "dying"
STABLE = "stable"
DEAD = "dead"
# Причины отказа изменить здоровье. Как и у предметов — коды, фразы живут в server.py.
HP_DEAD = "hp_dead"
HP_TOO_BIG = "hp_too_big"
HP_NO_CHANGE = "hp_no_change"
HP_NOT_DYING = "hp_not_dying"


def state_of(player):
    """Состояние по правилам 5e: жив, при смерти, стабилизирован, мёртв.

    Считается из полей, а не хранится отдельным полем. Отдельное поле пришлось бы
    держать в согласии с hp при каждом изменении, и первое же расхождение («dead, но
    hp 7») было бы неотличимо от нормы. Здесь противоречие невозможно по построению.
    """
    if not isinstance(player, dict):
        return ALIVE
    if player.get("dead"):
        return DEAD
    if int(player.get("hp") or 0) > 0:
        return ALIVE
    return STABLE if player.get("stable") else DYING


def can_act(player):
    """Может ли персонаж заявлять действия.

    Без сознания — значит без сознания. Это отказ игроку, и он уместен: он часть правил
    5e, а не сбой механики. Отряд при этом видит спасброски каждый раунд и может помочь,
    поэтому игрок не выключен из игры, а поставлен в положение, из которого его вытаскивают.
    """
    return state_of(player) == ALIVE


def _reset_death(player):
    """Сброс машины смерти. Отдельной функцией, потому что вызывается из четырёх мест
    (лечение, натуральная 20, /hp хоста, стабилизация) и забыть одно поле было бы легко."""
    player["death_successes"] = 0
    player["death_failures"] = 0
    player["stable"] = False
    player["dead"] = False


def _result(player, delta=0, reason="", was=0, was_state=ALIVE, **extra):
    """Единая форма ответа всех функций здоровья.

    И готовые числа, и состояние до/после: server.py по этому собирает и фразу игроку,
    и структуру для интерфейса, ничего не досчитывая. Досчитывать было бы вторым местом,
    где живут правила.
    """
    answer = {"ok": not reason, "reason": reason, "delta": delta,
              "was": was, "hp": int(player.get("hp") or 0),
              "max_hp": int(player.get("max_hp") or 1),
              "was_state": was_state, "state": state_of(player),
              "successes": int(player.get("death_successes") or 0),
              "failures": int(player.get("death_failures") or 0),
              "auto_fail": False, "roll": None}
    answer.update(extra)
    return answer


def apply_hp(player, delta, trusted=False):
    """ЕДИНСТВЕННЫЙ путь изменения здоровья. Возвращает разложенный результат.

    Через неё идут все четыре источника: дельта рассказчика, /hp хоста, спасброски
    и лечение. Ровно как apply_items для сумки, и по той же причине: правила, разложенные
    по четырём вызовам, разъезжаются, а разъехавшись — тихо.

    Правила 5e, которые здесь живут:

    - ноль ХП — это НЕ смерть, а состояние «при смерти». Смерть наступает по трём
      провалам спасброска, то есть минимум через три раунда, в которые отряд всё видит;
    - урон по персонажу при смерти — автоматический провал спасброска. Отдельного броска
      не будет: удар по лежащему и есть провал;
    - любое лечение выводит из состояния целиком: hp = размер лечения, счётчики с нуля.
      Не «hp += delta», потому что складывать с нулём незачем, а формулировка «встал
      с тем, что влили» ближе к правилу «healing brings you back to 1 hp or more».

    trusted=True — источник человек (/hp хоста). Тогда сняты ОБА предохранителя: и предел
    на размер дельты, и запрет менять мёртвого. Человек должен иметь возможность поднять
    персонажа руками, в том числе после окончательной смерти: механика не должна
    оказываться сильнее людей за столом.

    trusted=False — дельта от рассказчика. Предел |delta| <= max_hp: правило massive
    damage мы намеренно не реализуем (летальность даёт недосягаемость персонажа, а не
    число), поэтому дельта больше максимума не значит ничего, кроме того, что модель
    сочиняет. Замер этапа 9, 52 живых запроса: модель считает урон разумно по ситуации
    (крыса -1/-2, огр -1/-2, пропасть -10, лава -9) и ни разу не превысила максимум —
    то есть предел не рабочий инструмент, а страховка от выброса.

    Чего здесь НЕТ намеренно: проверки «а не слишком ли мало у него осталось». Модель
    не смотрит на остаток здоровья (замерено: раненый на 2/10 умирал в 2 случаях из 6),
    и первым порывом было попросить её смотреть. Предостережение в промпте нечестные
    смерти убрало, но сломало законные: прыжок с высоты десяти этажей стал давать -4.
    Поэтому смерть от нуля ХП не запрещается вовсе — она просто перестаёт быть мгновенной.
    """
    if not isinstance(player, dict):
        return _result({}, reason=HP_NO_CHANGE)
    was = int(player.get("hp") or 0)
    was_state = state_of(player)
    max_hp = max(1, int(player.get("max_hp") or 1))
    # Дельта принимается только целым числом или строкой с числом. bool и float отвергаем
    # явно: int(True) это 1, а int(1.9) это 1, то есть чужая опечатка молча превратилась бы
    # в настоящее изменение здоровья. Из игры сюда всегда приходит int — нецелое значит
    # битые данные, и правильный ответ на них «ничего не делать».
    if isinstance(delta, bool) or isinstance(delta, float):
        return _result(player, reason=HP_NO_CHANGE, was=was, was_state=was_state)
    try:
        delta = int(delta)
    except (TypeError, ValueError):
        return _result(player, reason=HP_NO_CHANGE, was=was, was_state=was_state)
    if not delta:
        return _result(player, reason=HP_NO_CHANGE, was=was, was_state=was_state)
    if was_state == DEAD and not trusted:
        return _result(player, delta=delta, reason=HP_DEAD, was=was, was_state=was_state)
    if abs(delta) > max_hp and not trusted:
        return _result(player, delta=delta, reason=HP_TOO_BIG, was=was, was_state=was_state)

    if delta > 0:
        # Лечение. Из нуля поднимает целиком: и мёртвого (только руками хоста),
        # и стабилизированного, и умирающего.
        _reset_death(player)
        player["hp"] = min(max_hp, (was if was > 0 else 0) + delta)
        return _result(player, delta=delta, was=was, was_state=was_state)

    if was > 0:
        player["hp"] = max(0, was + delta)
        if player["hp"] == 0:
            # Упал в первый раз: счётчики с нуля, спасброски начнутся со следующего раунда.
            _reset_death(player)
        return _result(player, delta=delta, was=was, was_state=was_state)

    # Урон по тому, кто уже на нуле. Стабилизация при этом слетает: он снова умирает.
    player["stable"] = False
    return _record_death_failure(player, delta=delta, was=was, was_state=was_state,
                                 auto_fail=True)


def _record_death_failure(player, count=1, **extra):
    """Провал спасброска. Три провала — смерть.

    Провалы и успехи считаются до порога и не сбрасываются между раундами: в 5e это
    накопительный счёт, и именно он даёт отряду три раунда на вмешательство.
    """
    player["death_failures"] = min(rules.DEATH_FAILS_NEEDED,
                                   int(player.get("death_failures") or 0) + count)
    if player["death_failures"] >= rules.DEATH_FAILS_NEEDED:
        player["dead"] = True
    return _result(player, **extra)


def apply_death_save(player, roll):
    """Применяет УЖЕ брошенный спасброск. Кубик кидает rules, состояние меняет этот модуль.

    Разделение нужно для тестов: машину состояний надо проверять на дословных числах
    (20, 1, 10, 9), а не на том, что выдал генератор.

    Правила: 10 и выше — успех, три успеха дают стабилизацию; 9 и ниже — провал, три
    провала дают смерть; натуральная 20 — персонаж поднимается на 1 ХП немедленно;
    натуральная 1 — два провала сразу.
    """
    if not isinstance(player, dict):
        return _result({}, reason=HP_NOT_DYING)
    was, was_state = int(player.get("hp") or 0), state_of(player)
    if was_state != DYING:
        # Спасброск кидает только умирающий. Стабилизированный не кидает по правилам,
        # живому и мёртвому кидать нечего.
        return _result(player, reason=HP_NOT_DYING, was=was, was_state=was_state)
    try:
        roll = int(roll)
    except (TypeError, ValueError):
        return _result(player, reason=HP_NOT_DYING, was=was, was_state=was_state)

    if roll == rules.CRIT_SUCCESS:
        # Натуральная 20 — не просто успех: персонаж приходит в себя с 1 ХП.
        _reset_death(player)
        player["hp"] = min(max(1, int(player.get("max_hp") or 1)), 1)
        return _result(player, delta=1, was=was, was_state=was_state, roll=roll)
    if roll == rules.CRIT_FAIL:
        return _record_death_failure(player, count=2, was=was, was_state=was_state, roll=roll)
    if roll >= rules.DEATH_SAVE_DC:
        player["death_successes"] = min(rules.DEATH_SAVES_NEEDED,
                                        int(player.get("death_successes") or 0) + 1)
        if player["death_successes"] >= rules.DEATH_SAVES_NEEDED:
            # Стабилизация: спасброски прекращаются, счётчики обнуляются. ХП остаётся 0 —
            # стабилизированный без сознания, пока его не подлечат.
            _reset_death(player)
            player["stable"] = True
        return _result(player, was=was, was_state=was_state, roll=roll)
    return _record_death_failure(player, was=was, was_state=was_state, roll=roll)


def stabilize(player):
    """Успешная помощь товарища: /aid с прошедшим броском.

    Стабилизирует умирающего и НЕ трогает никого другого. Проверка состояния здесь,
    а не в server.py, по той же причине, что и всё остальное: правило должно жить
    в одном месте, иначе появится второй путь в состояние «стабилизирован».
    """
    if not isinstance(player, dict):
        return _result({}, reason=HP_NOT_DYING)
    was, was_state = int(player.get("hp") or 0), state_of(player)
    if was_state != DYING:
        return _result(player, reason=HP_NOT_DYING, was=was, was_state=was_state)
    _reset_death(player)
    player["stable"] = True
    return _result(player, was=was, was_state=was_state)


def set_hp(player, value, trusted=True):
    """/hp хоста: абсолютное значение превращается в дельту и уходит в apply_hp.

    Абсолют не пишется напрямую именно поэтому: иначе появился бы второй путь в поле hp,
    и вся машина состояний (стабилизация, счётчики, смерть) обходилась бы одной командой.
    Пересчёт в дельту стоит две строки и держит единственность пути.

    Возвращает результат apply_hp. Ноль обрабатывается особо: «поставить ровно 0» — это
    не «ничего не менять», а «уложить персонажа», и дельты для этого может не хватить,
    когда он уже на нуле.
    """
    if not isinstance(player, dict):
        return _result({}, reason=HP_NO_CHANGE)
    max_hp = max(1, int(player.get("max_hp") or 1))
    try:
        target = max(0, min(max_hp, int(value)))
    except (TypeError, ValueError):
        return _result(player, reason=HP_NO_CHANGE)
    return apply_hp(player, target - int(player.get("hp") or 0), trusted=trusted)


def condition_line(player):
    """Состояние словами: «при смерти, провалов 2 из 3». Пустая строка для живого.

    Одна функция на промпт, карточку и отчёты. Клиент повторяет её текст своей копией:
    импортировать dnd ему запрещено (инвариант 2), а два разных описания одного состояния
    в игре и в окне были бы хуже дубля кода.
    """
    state = state_of(player)
    if state == DEAD:
        return "мёртв"
    if state == STABLE:
        return "стабилизирован, без сознания"
    if state == DYING:
        successes = int(player.get("death_successes") or 0)
        failures = int(player.get("death_failures") or 0)
        return (f"при смерти, без сознания, успехов {successes} из "
                f"{rules.DEATH_SAVES_NEEDED}, провалов {failures} из "
                f"{rules.DEATH_FAILS_NEEDED}")
    return ""


def clean_mechanics(entries):
    """Строки о механике этого раунда. Самое старое вытесняется первым.

    Вытесняется старое, а не новое: рассказчику нужнее знать, что персонаж только что
    умер, чем что он два раунда назад провалил первый спасброск.
    """
    if not isinstance(entries, list):
        return []
    clean = [" ".join(text.split())[:MECHANICS_CHARS] for text in entries
             if isinstance(text, str) and text.strip()]
    return clean[-MECHANICS_LIMIT:]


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


def _normalize_death(player):
    """Приводит здоровье и машину смерти в согласие. Работает и на старых сейвах, и на битых.

    Зажим hp в 0..max_hp живёт здесь, а не в normalize, намеренно: тогда ВСЕ записи в поля
    здоровья собраны в функциях здоровья этого модуля, и структурная проверка «нигде мимо
    apply_hp» может проверять это дословно, а не с оговорками.

    Старый сейв четырёх новых полей не содержит вовсе — их достраивает общий цикл по
    PLAYER_DEFAULTS, и достраивает нулями, то есть «жив». Это верно: до этапа 9 нуля
    ХП без смерти не существовало, а персонаж на нуле в старом сейве был просто без
    сознания без всякой механики.

    Здесь чинится другое — ПРОТИВОРЕЧИЯ. Признак «стабилизирован» при 7 ХП или счётчик
    провалов 5 из 3 не должны быть неотличимы от нормы: state_of по ним посчитает
    состояние, которого не бывает, и игрок увидит «стабилизирован» у здорового.

    Правило простое: hp > 0 значит жив, и никакой машины смерти при нём нет. Оно же
    делает /hp хоста бесплатно корректным — поднял руками, и все счётчики ушли.
    Обратное правило (мёртвый лежит на нуле) тоже применяется: dead при 7 ХП значит,
    что кто-то правил сейв руками, и живучесть тут важнее буквы файла — доверяем ХП.
    """
    player["max_hp"] = max(1, player["max_hp"])
    player["hp"] = max(0, min(player["max_hp"], player["hp"]))
    for field in ("death_successes", "death_failures"):
        value = player.get(field)
        player[field] = value if isinstance(value, int) and not isinstance(value, bool) else 0
    player["death_successes"] = max(0, min(rules.DEATH_SAVES_NEEDED, player["death_successes"]))
    player["death_failures"] = max(0, min(rules.DEATH_FAILS_NEEDED, player["death_failures"]))
    player["stable"] = bool(player.get("stable"))
    player["dead"] = bool(player.get("dead"))
    if player["hp"] > 0:
        _reset_death(player)
        return
    if player["dead"]:
        # Мёртвый не кидает спасбросков и не бывает стабилизированным: чистим, чтобы
        # condition_line не сообщал про провалы того, кто уже умер.
        player["stable"] = False
        player["death_successes"] = 0
        player["death_failures"] = rules.DEATH_FAILS_NEEDED
    elif player["stable"]:
        player["death_successes"] = 0
        player["death_failures"] = 0
    elif player["death_failures"] >= rules.DEATH_FAILS_NEEDED:
        # Три провала без признака смерти — тот же случай: считаем по счётчику.
        player["dead"] = True
        player["death_successes"] = 0
    elif player["death_successes"] >= rules.DEATH_SAVES_NEEDED:
        # И симметрично: три успеха означают стабилизацию, даже если признак потерялся.
        player["stable"] = True
        player["death_successes"] = 0
        player["death_failures"] = 0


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
        # Здоровье и машина смерти чинятся в одном месте: зажим hp живёт там же, где
        # согласование признаков, иначе «единственный путь в поле hp» был бы на словах.
        _normalize_death(player)
    state["history"] = [item for item in state["history"] if isinstance(item, dict)][-HISTORY_LIMIT:]
    for turn in state["history"]:
        normalize_turn(turn)
    state["private"] = clean_private(state.get("private"))
    state["options"] = clean_options(state.get("options"))
    state["mechanics"] = clean_mechanics(state.get("mechanics"))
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
