import heapq
import json
import os
import random
import re

try:
    from . import config
    from . import rules
except ImportError:
    import config
    import rules

REQUIRED = {"round": 1, "story": "Приключение начинается.", "players": {}, "history": [],
            "events": [], "premise": "", "private": {}, "knowledge": [],
            "mechanics": [], "battle_log": [], "difficulty": rules.DEFAULT_DIFFICULTY,
            "scene_type": "покой", "place": "", "thinking_budget": 0,
            "battle": {"active": False, "width": 20, "height": 20,
                       "walls": [], "terrain": {}, "units": {}}}
# description, traits и skills задаёт игрок, mood тоже: рассказчику запрещено решать,
# что персонаж чувствует. conditions пишут оба, но по-разному: рассказчик навешивает
# ВРЕМЕННЫЙ эффект со сроком в раундах, а игрок ставит свой бессрочный и снимает всё.
# inventory наполняет хост (/give) и опустошает игрок (/drop): положить себе предмет —
# заявление о мире, выбросить свой — заявление о себе.
#
# death_successes, death_failures, dead — машина «при смерти» из 5e (этап 9). Счётчики
# хранятся в состоянии, а не выводятся из истории: спасброски идут раундами,
# и восстанавливать их из прозы прошлых сцен было бы гаданием.
#
# Признака «стабилизирован» здесь БОЛЬШЕ НЕТ. Он был тупиком: три успешных спасброска
# останавливали броски, но оставляли персонажа на нуле ХП без сознания, и поднять его
# было нечем, кроме /hp от хоста. На живой партии оба игрока так и легли до конца сессии,
# а раунды 21-24 ушли в пустые сцены, потому что заявлять действия было некому. Теперь
# стабилизация — это подъём на 1 ХП, и состояния «жив, но не играет» не существует.
#
# ВНИМАНИЕ: dict(PLAYER_DEFAULTS) больше не годится для нового игрока — список inventory
# оказался бы общим для всех. Заводить игрока только через new_player().
PLAYER_DEFAULTS = {"description": "", "traits": "", "skills": "", "conditions": [], "mood": "",
                   "class_name": "",
                   "main_stats": [], "stats": {}, "stat_offer": [],
                   "inventory": [], "gear": [], "gold": 0, "hp": 10, "max_hp": 10,
                   "death_successes": 0, "death_failures": 0, "dead": False,
                   "level": 1, "xp": 0, "mana": 0, "mana_max": 0,
                   "mana_alias": "манна", "spell_stat": "", "spells": []}


def _copy_default(value):
    """Копия значения по умолчанию нужной глубины.

    Список и словарь обязаны копиться: иначе все игроки получили бы ОДИН объект, и
    первая же запись в характеристики одного персонажа изменила бы всех. Это тот же
    урок, что с inventory до new_player(), только про словари.
    """
    if isinstance(value, list):
        return list(value)
    if isinstance(value, dict):
        return dict(value)
    return value


def new_player():
    """Свежая карточка. Отдельная функция, а не dict(PLAYER_DEFAULTS): shallow-копия
    отдала бы всем игрокам ОДИН список предметов, а после этапа 10 — и один словарь
    характеристик."""
    return {key: _copy_default(value) for key, value in PLAYER_DEFAULTS.items()}
# Предел на каждое текстовое поле карточки. Всё это уходит в промпт каждый раунд,
# поэтому длину ограничиваем в состоянии, а не надеемся на совесть игрока.
#
# Пределы этапа 10 сильно ниже прежних (описание 300→120 и так далее): карточка каждого
# игрока уходит в промпт КАЖДОГО раунда, подробности рассказываются в игре, а не в
# карточке. class_name добавлен как обычное текстовое поле — класс у нас словесный.
#
# conditions здесь БОЛЬШЕ НЕТ: это больше не строка, а список эффектов со сроками,
# и его предел живёт отдельно (CONDITION_CHARS, CONDITIONS_LIMIT).
PLAYER_TEXT_LIMITS = {"description": 120, "traits": 60, "skills": 100,
                      "mood": 60, "class_name": 24}
# Дословную историю на диске держим щедро: сколько из неё уйдёт в промпт,
# решает бюджет токенов, а не этот предел.
HISTORY_LIMIT = 200


def default_state():
    return {"round": 1, "story": "Приключение начинается.", "players": {}, "history": [],
            "events": [], "premise": "", "private": {}, "knowledge": [],
            "mechanics": [], "battle_log": [], "difficulty": rules.DEFAULT_DIFFICULTY,
            "scene_type": "покой", "place": "", "thinking_budget": 0,
            "battle": {"active": False, "width": 20, "height": 20,
                       "walls": [], "terrain": {}, "units": {}}}


# Текущее место сцены: «Город, точка» одной строкой (МЕСТО-маркер). Фундамент для
# привязки торговцев, памяти мест и статистики дорог — пока только хранение.
PLACE_CHARS = 60


def clean_place(raw):
    """Нормализует название места. Пустая строка = «неизвестно/мусор».

    Мусором считается и строка без букв («%$#@»): модель иногда выдаёт шум вместо
    названия, и принимать его за локацию значило бы навсегда испортить привязку
    торговцев и память места.
    """
    if not isinstance(raw, str):
        return ""
    text = " ".join(raw.split()).strip(" \t.,;:!—-")
    if not text or not any(ch.isalpha() for ch in text):
        return ""
    return text[:PLACE_CHARS]


def clean_gold(value):
    """Золото игрока: целое, не отрицательное. Мусор честно превращается в ноль:
    подсовывать чужую «случайную» сумму из опечатки хуже, чем обнулить."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return 0
    return min(value, 999999)


def _place_tokens(text):
    """Слова локации для сравнения: без пунктуации, Ё=Е, короткие слова долой."""
    tokens = set()
    for chunk in str(text or "").replace(",", " ").replace("«", " ").replace("»", " ").split():
        word = _yo(chunk).strip(" .!?:;()—-\"")
        if len(word) >= 2:
            tokens.add(word)
    return tokens


def same_place(first, second):
    """Та же ли это локация, сказанная разными словами.

    Живой замер: модель держит формулировку дословно раундами, но иногда передёргивает
    слова и падежи («два часа» против «в двух часах»). Точное множество такое передёргивание
    не прощает, поэтому правило двухступенчатое: вложенность множеств ИЛИ доля общих слов
    не меньше половины объединения. Подмена локации («Эль, рынок» против «Трон, под мостом»)
    даёт нулевую долю и отсекается уверенно.
    """
    left, right = _place_tokens(first), _place_tokens(second)
    if not left or not right:
        return False
    if left == right or left <= right or right <= left:
        return True
    common = len(left & right)
    union = len(left | right)
    return union > 0 and common / union >= 0.5


# Типы событий (этап 14). Слова нарочно непохожие друг на друга: опечатка в «бой» не
# должна проскользнуть в «торговлю». Канон — то, что лежит в состоянии и печатается
# в надстройку промпта; синонимы — то, как модель реально называет происходящее.
SCENE_TYPES = ("покой", "бой", "торговля")
DEFAULT_SCENE_TYPE = "покой"
_SCENE_SYNONYMS = {
    "бой": ("битва", "сражение", "драка", "схватка", "стычка", "нападение", "засада"),
    "торговля": ("магазин", "торговец", "купец", "лавка", "сделка", "торг", "рынок"),
    "покой": ("отдых", "привал", "лагерь", "трактир", "разговор", "сон", "дорога",
              "путь", "тишина"),
}


def _word_distance(first, second):
    """Расстояние Левенштейна для опечаток в слове типа. Локальная копия: state.py
    не импортирует parse (парсер — про ответы модели, здесь — нормализация данных)."""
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


def correct_scene_type(raw):
    """Приводит сырой ответ модели к каноническому типу или None.

    Лестница признания — та же, что у имён игроков: точное слово, синоним, уникальный
    префикс (от трёх букв), опечатка до двух правок с совпадающей первой буквой. Модель
    пишет «сражение» и «нападение», но должна получить ровно тот тип, ради которого
    существует надстройка промпта; нераспознанное — None, и сервер оставит прежний тип.

    None НЕ значит «ошибка»: это «я не понял, а гадать нельзя» — неправильное признание
    дало бы сцене чужой формат.
    """
    word = _yo(str(raw or "")).strip().strip(".,!?:;-_— ")
    if not word:
        return None
    if word in SCENE_TYPES:
        return word
    for canonical in SCENE_TYPES:
        if word in (_yo(item) for item in _SCENE_SYNONYMS[canonical]):
            return canonical
    matches = [item for item in SCENE_TYPES
               if len(word) >= 3 and item.startswith(word)]
    if len(matches) == 1:
        return matches[0]
    for canonical in SCENE_TYPES:
        candidates = [canonical] + [ _yo(item) for item in _SCENE_SYNONYMS[canonical]]
        for candidate in candidates:
            if word[0] == candidate[0] and _word_distance(word, candidate) <= 2:
                return canonical
    return None


# Журнал знаний. С этого этапа это ПАМЯТКА ИГРОКА, а не опора рассказчика: в промпт
# записи больше не уходят (см. prompt.py), поэтому предел уже не про токены, а про то,
# сколько человек способен прочитать в панели. Поднят с двадцати, потому что источник
# сменился: раньше записи отбирала модель под маркером ЗНАНИЕ, а теперь в журнал ложится
# каждый личный блок сцены, то есть запись-две за раунд.
KNOWLEDGE_LIMIT = 40
# Длина записи. Выросла с 200: раньше это была строка, которую писала модель под маркером
# ЗНАНИЕ, а теперь — личный блок сцены целиком, то есть один-три предложения прозы.
# Обрезка посередине фразы в журнале выглядит как потеря, а токены за него больше
# не платятся: в промпт журнал не идёт.
FACT_CHARS = 300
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
# Предел на строку. Поднят с 200 по живому прогону этапа 21: площадной эффект пишет ОДНУ
# строку на всю площадь, и в неё входит список накрытых по именам. Пять утопленников с
# именами вида «Крупный утопленник» давали 198 символов — то есть следующий такой бой
# терял бы хвост списка, а вместе с ним и смысл факта. Цена запаса мала: строк не больше
# MECHANICS_LIMIT, и почти все они короткие (спасбросок, удар), поэтому потолок работает
# как страховка от выброса, а не как обычный размер.
MECHANICS_CHARS = 280
# Лог боя: что РЕАЛЬНО произошло на карте, раунд за раундом, готовыми строками.
#
# От mechanics отличается сроком жизни, и это главное. mechanics — факты ОДНОГО раунда:
# они уходят в промпт и тут же стираются, иначе рассказчику каждый раунд пересказывались
# бы одни и те же спасброски. Лог живёт всю схватку и служит ПАМЯТЬЮ о ней: по нему видно,
# что игрок делал в прошлых раундах (умный противник обязан это помнить, а снимок карты
# показывает только «сейчас»), и по нему же описываются события боя — не по догадкам
# о том, что могло случиться между двумя снимками.
#
# Шесть раундов покрывают обычную стычку целиком и стоят ~750 токенов при верхней оценке.
# Предел строк на раунд страховочный: при недоступной модели раунд не сгорает, и факты
# копятся, а лог не имеет права раздуть промпт.
BATTLE_LOG_ROUNDS = 6
BATTLE_LOG_LINES = 14
BATTLE_LOG_CHARS = 160
# Предел на итог одного события. Модель просят уложиться в EVENT_ASK_CHARS, а обрезаем по
# этому, с запасом: обрезка рубит фразу посередине, и запас нужен, чтобы это было редкостью.
EVENT_CHARS = 500
EVENT_ASK_CHARS = 400
# Инвентарь. Уходит в промпт каждый раунд в карточке игрока, поэтому предел жёсткий.
# 20 предметов по 40 символов — это ~330 токенов на игрока в худшем случае, а реально
# втрое меньше: названия предметов короткие.
INVENTORY_LIMIT = 20
ITEM_CHARS = 40
# Снаряжение (этап 12): структурированные предметы с ПОВЕДЕНИЕМ на сервере. От сумки
# «при себе» отличаются принципиально: сумку читает рассказчик и меняет дельтами,
# а снаряжение живёт в коде — использование решает сервер, рассказчик только описывает.
GEAR_NAME_CHARS = 40
GEAR_DESC_CHARS = 120
GEAR_LIMIT = 10
# Виды снаряжения. kind определяет, что делает /use: heal лечит долю максимума здоровья
# и расходуется, tool ничего не тратит и просто объявляется. Неизвестный вид деградирует
# в tool: безопасное поведение лучше падения или выдуманных эффектов.
GEAR_KINDS = ("tool", "heal")
# Зелье лечения возвращает ДОЛЮ МАКСИМУМА здоровья, а не утраченного. Процент от
# утраченного сделал бы зелье тем слабее, чем здоровее персонаж, то есть наказывал бы
# за грамотную игру — пить его стало бы выгодно только на пороге смерти.
HEAL_POTION_SHARE = 0.3
# Стартовый набор для теста этапа. Выдаётся ОДИН РАЗ — старым сейвам, у которых поля
# gear ещё нет (см. normalize); новые игроки стартуют с пустым снаряжением.
STARTER_GEAR = (
    {"name": "верёвка", "kind": "tool",
     "description": "Пеньковая верёвка с крюком, двадцать метров.",
     "uses": None},
    {"name": "зелье лечения", "kind": "heal",
     "description": "Рубиновое зелье; восстанавливает треть здоровья.",
     "uses": 1},
)


def starter_gear():
    """Своя копия стартового набора каждому игроку: общие словари разъехались бы при первом же использовании."""
    return [dict(entry) for entry in STARTER_GEAR]


def clean_gear(value):
    """Снаряжение списком записей {name, description, kind, uses}.

    uses=None — предмет без зарядов (верёвка), число — сколько осталось. Строка на входе
    становится безымянным tool: так старые тесты и ручной ввод не ломают схему.

    Повтор того же имени НЕ занимает второй слот, а сливается: два зелья дают uses=2,
    а повтор безлимитной вещи оставляет её безлимитной. Иначе верёвка из двух источников
    занимала бы два места из десяти, хотя это одна верёвка.
    """
    if not isinstance(value, list):
        return []
    clean = []
    for entry in value:
        if isinstance(entry, str):
            entry = {"name": entry}
        if not isinstance(entry, dict):
            continue
        name = " ".join(str(entry.get("name") or "").split())[:GEAR_NAME_CHARS]
        if not name:
            continue
        description = " ".join(str(entry.get("description") or "").split())[:GEAR_DESC_CHARS]
        kind = entry.get("kind") if entry.get("kind") in GEAR_KINDS else "tool"
        uses = entry.get("uses")
        if isinstance(uses, bool) or not isinstance(uses, int) or uses < 1:
            # Мусор и ноль зарядов означают «без зарядов учтено», а не «выбросить»:
            # у tool зарядов нет по определению, и терять предмет из-за битого числа нельзя.
            uses = None
        same = next((item for item in clean if item["name"].casefold() == name.casefold()), None)
        if same is None:
            clean.append({"name": name, "kind": kind, "description": description, "uses": uses})
        elif same["uses"] is None or uses is None:
            # Безлимитность поглощает счётный повтор в ОБЕ стороны: верёвка + «ещё одна
            # верёвка с тремя узлами» это всё равно одна безлимитная верёвка.
            same["uses"] = None
        else:
            same["uses"] += uses
        if len(clean) >= GEAR_LIMIT:
            break
    return clean


def add_gear(player, entry, times=1):
    """Выдаёт снаряжение. Единственный путь добавления, как apply_items для сумки."""
    if not isinstance(player, dict) or not isinstance(entry, dict):
        return []
    for _ in range(max(1, int(times))):
        player["gear"] = clean_gear((player.get("gear") or []) + [entry])
    return player["gear"]


def use_gear(player, argument):
    """Использует предмет снаряжения. Логика ЗДЕСЬ, рассказчик участие не принимает.

    Возвращает разложенный результат: что использовано, какой эффект, что изменилось.
    Эффектов пока два: tool — ничего не тратит, использование только объявляется;
    heal — лечит HEAL_POTION_SHARE от максимума через ОБЫЧНЫЙ apply_hp и расходует заряд.
    Лечение через apply_hp, а не прямой записью в hp, по той же причине, что и везде:
    кап по максимуму, единственность пути и структурная проверка «мимо машины состояний
    не пройти» достаются бесплатно.

    Предмет опознаётся тем же match_item, что и сумка: падежи и Ё/Е понимаются,
    двусмысленность не угадывается.
    """
    if not isinstance(player, dict):
        return {"ok": False, "reason": GEAR_MISSING}
    gear = clean_gear(player.get("gear"))
    player["gear"] = gear
    argument = " ".join(str(argument or "").split())
    index = match_item(argument, [item["name"] for item in gear]) \
        if argument else None
    if index is None:
        return {"ok": False, "reason": GEAR_MISSING}
    item = gear[index]
    if item["kind"] == "heal":
        heal = max(1, int(effective_max_hp(player) * HEAL_POTION_SHARE))
        result = apply_hp(player, heal)
        if not result["ok"]:
            return {"ok": False, "reason": result["reason"], "item": item["name"]}
        item["uses"] -= 1
        spent = False
        if item["uses"] < 1:
            gear.pop(index)
            spent = True
        player["gear"] = gear
        return {"ok": True, "item": item["name"], "effect": "heal",
                "heal": heal, "hp": result, "spent": spent,
                "left": item["uses"] if not spent else 0}
    # tool: состояние не меняется, использование только объявляется.
    return {"ok": True, "item": item["name"], "effect": "tool",
            "description": item["description"]}


def gear_line(player):
    """«верёвка, зелье лечения ×2» — имена для карточки рассказчика и панели клиента.

    Описания сюда НЕ входят намеренно: они уезжают рассказчику только в момент
    использования механикой раунда. Постоянно держать их в промпте значило бы платить
    за текст, который нужен раз в сессию, — а каталог снаряжения рассказчик знать не должен.
    """
    parts = []
    for item in clean_gear((player or {}).get("gear")):
        parts.append(item["name"] + (f" ×{item['uses']}" if item["uses"] else ""))
    return ", ".join(parts)


def find_gear_template(name):
    """Шаблон из стартового каталога по названию. Для /givegear хоста."""
    target = _yo(name)
    for entry in STARTER_GEAR:
        if _yo(entry["name"]) == target:
            return dict(entry)
    return None
# Навязанные эффекты (ранен, отравлен, напуган). С этого этапа — список записей
# {"text": ..., "rounds": N | None}, а не одна строка. Причина в живой партии: модель
# вписала обоим персонажам «Ранен (стабилизирован)» и это осталось до конца сессии, потому
# что снять эффект было некому — она про него забывала, а игрок не знал, что это правится
# командой /cond. Теперь срок ставится при навешивании, а снимает эффект код.
CONDITIONS_LIMIT = 4
CONDITION_CHARS = 60
# Сколько раундов живёт эффект, если модель срока не назвала. Один: короткая память лучше
# вечной, а если эффект важен, модель навесит его снова в следующей же сцене.
CONDITION_DEFAULT_ROUNDS = 1
# Дольше этого эффект от рассказчика не держится. «Отравлен на 50 раундов» — не решение
# мастера, а промах: полсотни раундов это вся сессия, и переживать её должны последствия
# в прозе, а не строка в карточке. Игрок своим /cond ставит бессрочный эффект — ему можно,
# он сам его и снимет.
CONDITION_ROUNDS_MAX = 10


def clean_conditions(value):
    """Эффекты списком записей {"text": str, "rounds": int | None}.

    rounds=None означает «бессрочно»: так ставит эффект сам игрок командой /cond.
    Число означает, сколько ещё раундов эффект держится; ноль до списка не доходит.

    Строка на входе принимается и превращается в один бессрочный эффект. Это миграция
    старых сейвов, где conditions было полем-строкой, и она обязана быть здесь, а не
    в normalize: тогда любой путь в поле (сейв, рассказчик, команда) чинит формат.
    """
    if isinstance(value, str):
        text = " ".join(value.split())[:CONDITION_CHARS]
        return [{"text": text, "rounds": None}] if text else []
    if not isinstance(value, list):
        return []
    clean = []
    for entry in value:
        if isinstance(entry, str):
            entry = {"text": entry, "rounds": None}
        if not isinstance(entry, dict):
            continue
        text = entry.get("text")
        if not isinstance(text, str) or not text.strip():
            continue
        rounds = entry.get("rounds")
        if isinstance(rounds, bool) or not isinstance(rounds, int) or rounds < 1:
            # Мусор и «ноль раундов» превращаются в бессрочное, а не в исчезновение:
            # эффект уже описан в сцене словами, и терять его молча хуже, чем передержать.
            rounds = None
        else:
            rounds = min(rounds, CONDITION_ROUNDS_MAX)
        text = " ".join(text.split())[:CONDITION_CHARS]
        # Повтор того же эффекта не копится, а обновляет срок: модель охотно навешивает
        # «ранен» каждый раунд, и без этого четыре слота забились бы одним словом.
        same = next((item for item in clean if item["text"].casefold() == text.casefold()), None)
        if same is None:
            clean.append({"text": text, "rounds": rounds})
        elif same["rounds"] is not None:
            same["rounds"] = None if rounds is None else max(same["rounds"], rounds)
    return clean[:CONDITIONS_LIMIT]


def add_condition(player, text, rounds=CONDITION_DEFAULT_ROUNDS):
    """Навешивает эффект. Возвращает новый список эффектов.

    Единственный путь в поле conditions, как apply_hp для здоровья: и рассказчик, и /cond
    идут сюда, иначе срок пришлось бы выставлять в двух местах и одно бы забылось.
    """
    if not isinstance(player, dict):
        return []
    current = clean_conditions(player.get("conditions"))
    player["conditions"] = clean_conditions(current + [{"text": text, "rounds": rounds}])
    return player["conditions"]


def tick_conditions(player):
    """Уменьшает сроки на один раунд и возвращает список истёкших эффектов.

    Вызывается сервером один раз за раунд. Снимает эффекты КОД, а не модель: это второе
    решение, вытекающее из того же бага. Просить модель помнить, что она навесила три
    раунда назад, — та же болезнь, что просить её не пересказывать закреплённые факты:
    она пересказывает и забывает, а игрок остаётся с залипшей строкой в карточке.
    """
    if not isinstance(player, dict):
        return []
    expired, kept = [], []
    for entry in clean_conditions(player.get("conditions")):
        if entry["rounds"] is None:
            kept.append(entry)
            continue
        entry["rounds"] -= 1
        if entry["rounds"] > 0:
            kept.append(entry)
        else:
            expired.append(entry["text"])
    player["conditions"] = kept
    return expired


def rounds_word(count):
    """«1 раунд», «2 раунда», «5 раундов» — склонение для сообщений игрокам.

    Живёт здесь, а не в server.py, потому что тем же склонением подписывается срок
    в карточке (conditions_line), и два разных написания одного числа читались бы
    как разные механики.
    """
    count = abs(int(count))
    if count % 10 == 1 and count % 100 != 11:
        return f"{count} раунд"
    if count % 10 in (2, 3, 4) and count % 100 not in (12, 13, 14):
        return f"{count} раунда"
    return f"{count} раундов"


def conditions_line(player):
    """«отравлен (2 раунда), хромает» — для промпта, карточки и /sheet.

    Срок печатается ДЛЯ МОДЕЛИ намеренно: иначе она не понимает, почему эффект вдруг
    исчезнет, и продолжает описывать хромоту после того, как код её снял.
    """
    parts = []
    for entry in clean_conditions((player or {}).get("conditions")):
        rounds = entry["rounds"]
        parts.append(entry["text"] if rounds is None
                     else f"{entry['text']} ({rounds_word(rounds)})")
    return ", ".join(parts)


def _trim_fact(text, limit):
    """Режет запись журнала по ГРАНИЦЕ ПРЕДЛОЖЕНИЯ, а не посередине слова.

    Живой сейв показал обрез «…невын» — в панели это выглядит как поломка, а не как
    экономия. Правило: если в отрезанном куске есть конец предложения и он отступает
    от лимита не дальше чем на треть, режем по нему; иначе честный жёсткий срез —
    запись без точки лучше записи, потерявшей половину смысла.
    """
    if len(text) <= limit:
        return text
    cut = text[:limit]
    best = -1
    for sep in (".", "!", "?", "…"):
        pos = cut.rfind(sep)
        if pos > best:
            best = pos
    if best >= limit * 2 // 3:
        return cut[:best + 1].rstrip(" \t").rstrip(",;:—-") + (
            cut[best + 1:best + 2] if cut[best + 1:best + 2] in "\"»)" else "")
    return cut


def clean_knowledge(entries):
    """Проверяет и приводит записи журнала к схеме {text, knows, round}. Лимит НЕ применяет.

    knows — список имён игроков, которым запись известна. Пустой список означает «известно
    всем». Третьего состояния нет намеренно: то, чего не знает никто, незачем держать
    отдельно от текста сцены.

    round — номер раунда, в котором запись появилась. Нужен только людям: журнал стал
    памяткой игрока, и «Раунд 7: под латами скелет» читается как хроника, а плоский
    список без времени — как свалка. Ноль означает «неизвестно когда» (запись из старого
    сейва или от команды /know до этого этапа).

    Обрезка по KNOWLEDGE_LIMIT живёт в normalize и merge_knowledge. Если резать здесь,
    лишние записи отсекались бы ещё до слияния, и счётчик вытеснения всегда был бы нулём —
    хост не узнал бы, что журнал молча теряет начало.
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
        clean.append({"text": _trim_fact(" ".join(text.split()), FACT_CHARS),
                      "knows": sorted(set(knows)),
                      "round": _round_number(entry.get("round"))})
    return clean


# Слова короче этого в сравнении записей не участвуют: предлоги и союзы совпадают всегда.
FACT_WORD_MIN = 4
# Сравниваем усечённые основы, а не слова целиком. Русские падежи иначе ломают сравнение:
# «амулет» и «амулета», «проклят» и «проклятие» — это одно и то же для смысла записи.
FACT_STEM = 5
# Меньше двух значимых основ — сравниваем только точно: по одной основе «амуле»
# склеилось бы несвязанное.
FACT_WORDS_FOR_FUZZY = 2


def _fact_stems(text):
    # Ё и Е — одна буква, см. _yo: иначе «зелёное зелье» и «зеленое зелье» заняли бы
    # два слота журнала.
    cleaned = "".join(char if char.isalnum() or char.isspace() else " " for char in _yo(text))
    return {word[:FACT_STEM] for word in cleaned.split() if len(word) >= FACT_WORD_MIN}


def _same_fact(first, second):
    """Одна ли это запись, сказанная разными словами.

    Замерено на живой модели: она переписывает то же самое другими словами каждый раунд,
    несмотря на прямой запрет в промпте. Точного сравнения текстов не хватает, иначе
    журнал забьётся пересказами одного и того же.

    Правило — вложенность основ. «Проклятие амулета» вложено в «Аня подслушала, что амулет
    проклят», значит это одна запись.

    Правило намеренно СТРОГОЕ, а не пороговое. Ошибки несимметричны: склеить два разных
    факта значит потерять один молча. Не склеить пересказ значит занять лишний слот —
    это видно в самом журнале и снимается через /forget. Поэтому пересказы с новыми
    подробностями останутся отдельными записями, и это осознанно.
    """
    if first.casefold() == second.casefold():
        return True
    left, right = _fact_stems(first), _fact_stems(second)
    if len(left) < FACT_WORDS_FOR_FUZZY or len(right) < FACT_WORDS_FOR_FUZZY:
        return False
    return left <= right or right <= left


def merge_knowledge(existing, additions):
    """Добавляет записи в журнал, склеивая повторы.

    Модель охотно пересказывает то же самое каждый раунд, поэтому дубликаты не копятся:
    у уже известной записи остаётся более подробная формулировка, но номер раунда
    сохраняется ПЕРВЫЙ — журнал отвечает на вопрос «когда я это узнал», а не «когда мне
    это повторили».

    Склейка идёт ТОЛЬКО В ПРЕДЕЛАХ ОДНОГО АДРЕСАТА, и это не мелочь, а защита тайны.
    Раньше склейка объединяла списки знающих, и на живой заглушке два личных блока разных
    игроков — «личный блок для Аня» и «личный блок для Борис» — оказались похожи по
    основам, склеились, и запись Ани стала видна Борису. Теперь источник журнала —
    личные блоки, у каждого ровно один адресат, объединять списки незачем, а цена
    ошибки — выданная чужая тайна.

    Исключение одно: общая запись (пустой список знающих) поглощает личную с тем же
    смыслом. Это безопасно по направлению — то, что известно всем, известно и ему.

    Возвращает (новый список, сколько вытеснено по лимиту).
    """
    result = clean_knowledge(existing)
    for entry in clean_knowledge(additions):
        known = next((item for item in result
                      if (not item["knows"] or item["knows"] == entry["knows"]
                          or not entry["knows"])
                      and _same_fact(item["text"], entry["text"])), None)
        if known is None:
            result.append(entry)
            continue
        if len(entry["text"]) > len(known["text"]):
            known["text"] = entry["text"]
        if not known["round"]:
            # Раунд остаётся ПЕРВЫЙ, но нулевой раундом не считается: так запись из
            # старого сейва получает время от первого же пересказа, а не остаётся без него.
            known["round"] = entry["round"]
        if not entry["knows"]:
            # Пустой список — «известно всем», он поглощает частный.
            known["knows"] = []
    dropped = max(0, len(result) - KNOWLEDGE_LIMIT)
    return result[-KNOWLEDGE_LIMIT:], dropped


def knowledge_for(knowledge, name):
    """Записи журнала, которые вправе видеть этот игрок, с признаком тайности.

    Признак нужен клиенту: игрок должен понимать, что именно он знает в одиночку, иначе
    смысла в приватности нет — он проговорится, просто не догадавшись, что это тайна.
    Номер раунда идёт туда же: без него журнал читается как свалка, а не как хроника.
    """
    return [{"text": entry["text"], "secret": bool(entry["knows"]), "round": entry["round"]}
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
GEAR_MISSING = "gear_missing"
# Сколько экземпляров одного предмета терпим, когда предмет выдаёт человек. Два факела —
# это два факела, а пять верёвок — уже признак опечатки или спама.
ITEM_SAME_MAX = 4


# Характеристики (этап 10). Причины отказа — по тому же правилу, что у предметов
# и здоровья: коды здесь, формулировки для людей в server.py.
STATS_LOCKED = "stats_locked"      # раскладка уже сохранена, повторное /stats нельзя
STATS_NO_OFFER = "stats_no_offer"  # сервер не кидал набор или он уже потрачен
STATS_BAD_SET = "stats_bad_set"    # раскладка не перестановка выданного набора
STATS_NOT_SAVED = "stats_not_saved"  # точечная правка хоста до сохранения набора
STATS_BAD_CODE = "stat_bad_code"   # неизвестный код характеристики
STATS_BAD_VALUE = "stat_bad_value"  # значение не число или вне разумных пределов


def clean_stats(value):
    """Шесть сохранённых характеристик. Всё-или-ничего: мусор даёт пустой словарь.

    Почему НЕ «мусор заменяем десятками»: непустой stats означает ЗАПЕРТЫЙ набор,
    и починенные десятки выглядели бы как честно сохранённые — противоречие стало бы
    неотличимо от нормы, а игрок навсегда лишился бы права раскладывать. Пустой словарь
    видно сразу: окно предложит бросок заново. Это тот же принцип, что и во всём
    проекте: код не сочиняет числа, которые никто не бросал.

    bool отвергается явно: True проходит isinstance(int), а это мусор из чужого JSON.
    Порядок ключей канонический, чтобы сейв не прыгал при пересохранении.
    """
    if not isinstance(value, dict) or set(value) != set(rules.STAT_CODES):
        return {}
    for code in rules.STAT_CODES:
        item = value[code]
        if isinstance(item, bool) or not isinstance(item, int):
            return {}
        if not rules.STAT_MIN <= item <= rules.STAT_MAX:
            return {}
    return {code: value[code] for code in rules.STAT_CODES}


def clean_offer(value):
    """Предложенный на раскладку набор: ровно шесть чисел в границах или ничего."""
    if not isinstance(value, list) or len(value) != rules.STAT_SETS:
        return []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, int):
            return []
        if not rules.STAT_MIN <= item <= rules.STAT_MAX:
            return []
    return sorted(value, reverse=True)


def _stat_code(raw):
    """Опознаёт характеристику в написании игрока: код, полное название, любой регистр.

    Сейв правят руками, а команды набирают люди: «хар», «Харизма» и «ХАР» — одно
    и то же. Ё и Е сведены, как в сравнении предметов.
    """
    if not isinstance(raw, str):
        return None
    text = raw.strip().casefold().replace("ё", "е")
    for code in rules.STAT_CODES:
        if text == code.casefold():
            return code
    for code, title in rules.STAT_TITLES.items():
        if text == title.casefold().replace("ё", "е"):
            return code
    return None


def clean_main_stats(value):
    """Основные характеристики класса: ноль-две, без повторов, только известные коды.

    Неизвестные названия выбрасываются молча, а не роняют сервер: битый сейв не должен
    стоить игроку карточки. Лишние сверх двух срезаются — порядок в списке значим.
    """
    if not isinstance(value, list):
        return []
    seen = []
    for raw in value:
        code = _stat_code(raw)
        if code is not None and code not in seen:
            seen.append(code)
    return seen[:rules.MAIN_STATS_MAX]


def offer_stats(player, rng=None):
    """Кидает набор на раскладку и кладёт его в карточку.

    Кубик здесь, а не в окне: клиенту нельзя доверять генерацию, которую потом
    проверяет сервер, иначе проверка живёт в одном месте на словах. Набор хранится
    в состоянии, поэтому переживает перезапуск сервера и переустановку Windows.
    """
    player["stat_offer"] = clean_offer(list(rules.roll_stats(rng)))
    return player["stat_offer"]


def apply_stats(player, layout):
    """ЕДИНСТВЕННЫЙ путь записи шести характеристик. Возвращает результат с кодом причины.

    Раскладка обязана быть перестановкой выданного набора: ни потерь, ни дублей, ни чисел
    из воздуха. Это не античит против жадности — сервер кидает кубик именно затем, чтобы
    бросок что-то значил; проверка страхует от бага клиента, который разложит не то,
    и от ручной правки команды в чате.

    После сохранения stat_offer стирается: оставшийся лежать набор звал бы к перебросу
    уже запертого. Повторное /stats даёт STATS_LOCKED — числа переставлять перед каждой
    проверкой нельзя, иначе характеристики теряют смысл.
    """
    if not isinstance(player, dict):
        return {"ok": False, "reason": STATS_NO_OFFER, "stats": {}}
    stats = clean_stats(player.get("stats"))
    if stats:
        return {"ok": False, "reason": STATS_LOCKED, "stats": stats}
    offer = clean_offer(player.get("stat_offer"))
    if not offer:
        return {"ok": False, "reason": STATS_NO_OFFER, "stats": {}}
    if not isinstance(layout, dict) or set(layout) != set(rules.STAT_CODES):
        return {"ok": False, "reason": STATS_BAD_SET, "stats": {}}
    values = []
    for code in rules.STAT_CODES:
        item = layout.get(code)
        if isinstance(item, bool) or not isinstance(item, int):
            return {"ok": False, "reason": STATS_BAD_SET, "stats": {}}
        values.append(item)
    # Мультисет-сравнение через сортировку ОБОИХ наборов: clean_offer хранит набор
    # убыванием для окна, раскладка приходит в любом порядке. Наборы короткие,
    # читаемость важнее скорости.
    if sorted(values) != sorted(offer):
        return {"ok": False, "reason": STATS_BAD_SET, "stats": {},
                "offer": sorted(offer, reverse=True), "got": sorted(values)}
    result = {}
    for code, value in zip(rules.STAT_CODES, values):
        result[code] = value
    player["stats"] = result
    player["stat_offer"] = []
    # Персонаж выходит в приключение на ПОЛНОМ здоровье и с ПОЛНЫМ пулом манны.
    # Без этого бонус Телосложения приезжал только в максимум (карточка показывала
    # «10/12» — свежесозданный персонаж уже ранен на два очка, которых не получал),
    # а манна стояла «0 из 4»: колдовать нечем с первого раунда. Здоровье двигается
    # через set_hp — единственный путь в поле hp обязан оставаться единственным.
    sync_derived(player, refill=True)
    set_hp(player, effective_max_hp(player))
    return {"ok": True, "reason": "", "stats": dict(result)}


def set_stat(player, code, value):
    """Точечная правка одной характеристики хостом. Работает ТОЛЬКО по сохранённому набору.

    До сохранения править нечего и вредно: одна изменённая характеристика сделала бы
    словарь частичным, а clean_stats отбрасывает частичное целиком — хост бы молча
    потерял весь набор при следующей загрузке сейва. Поэтому сначала игрок сохраняет
    (или хост сам раскладывает через apply_stats), потом правит здесь.

    Значение за пределами 1..20 отвергается, а не зажимается: молчаливая правка ввода
    хуже отказа, хост перешлёт число сам.
    """
    real = _stat_code(code)
    if real is None:
        return {"ok": False, "reason": STATS_BAD_CODE, "code": code}
    if isinstance(value, bool) or not isinstance(value, int) \
            or not rules.STAT_MIN <= value <= rules.STAT_MAX:
        return {"ok": False, "reason": STATS_BAD_VALUE, "code": real, "value": value}
    if not isinstance(player, dict) or not clean_stats(player.get("stats")):
        return {"ok": False, "reason": STATS_NOT_SAVED, "code": real, "value": value}
    before_max = effective_max_hp(player)
    player["stats"][real] = value
    # Правка Телосложения двигает и ТЕКУЩЕЕ здоровье на ту же величину — как в DnD,
    # где рост живучести задним числом добавляет очки за все уровни. Иначе усиленный
    # хостом персонаж оставался бы «раненым» на разницу, которую никто не наносил;
    # а ослабленный получал бы hp больше нового максимума, и его пришлось бы зажимать
    # отдельной проверкой в другом месте.
    if real == "ТЕЛ":
        after_max = effective_max_hp(player)
        delta = after_max - before_max
        if delta and state_of(player) == ALIVE:
            # Через apply_hp: правка живучести — такое же изменение здоровья, как
            # лечение, и обходить машину состояний ей незачем.
            apply_hp(player, delta)
    sync_derived(player)
    return {"ok": True, "reason": "", "code": real, "value": value}


def apply_main_stats(player, codes, trusted=False):
    """Основные характеристики класса. Запираются вместе со stats.

    Текст класса можно переписывать сколько угодно — слова ничего не решают. Основная
    характеристика решает: от неё идёт бонус мастерства к проверкам, и переставлять её
    перед каждой проверкой — та же болезнь, из-за которой заперты сами числа.

    trusted=True — путь хоста (/setmain): запертый набор им обходится, ровно как /hp
    обходит машину смерти. Механика не должна оказываться сильнее людей за столом.
    Проверка кодов при этом остаётся: право человека сильнее замка, но не сильнее схемы.

    Больше двух кодов — отказ, а не тихий срез: окно физически не позволяет третий,
    значит сюда он попадает только ручной командой, и об опечатке надо сказать.
    """
    if not isinstance(player, dict):
        return {"ok": False, "reason": STATS_BAD_CODE, "main_stats": []}
    if not trusted and clean_stats(player.get("stats")):
        return {"ok": False, "reason": STATS_LOCKED,
                "main_stats": list(player.get("main_stats") or [])}
    unique = []
    for raw in codes if isinstance(codes, list) else []:
        code = _stat_code(raw)
        if code is None:
            return {"ok": False, "reason": STATS_BAD_CODE, "main_stats": []}
        if code not in unique:
            unique.append(code)
    if not unique or len(unique) > rules.MAIN_STATS_MAX:
        return {"ok": False, "reason": STATS_BAD_CODE, "main_stats": []}
    player["main_stats"] = unique
    return {"ok": True, "reason": "", "main_stats": list(unique)}


def stats_line(player):
    """«СИЛ 12 ЛОВ 16 ТЕЛ 10 ИНТ 13 МДР 8 ХАР 14» — строка для промпта и /sheet.

    Одна функция на все места вывода: два разных формата одного и того же разъехались бы
    при первой же правке. Пустая строка, пока набор не сохранён, — пустое поле в промпте
    не стоит ничего.
    """
    stats = clean_stats(player.get("stats")) if isinstance(player, dict) else {}
    if not stats:
        return ""
    return " ".join(f"{code} {stats[code]}" for code in rules.STAT_CODES)


# Производные статы по правилам DnD (этап 16). max_hp в карточке хранит БАЗУ от хоста
# без телосложения; эффективный максимум считается на чтении и учитывается везде, где
# здоровье капается. КД пока только для отображения: механической атаки ещё нет.
def ability_mod(player, code):
    """(значение - 10) // 2 через правила. Мусорная характеристика даёт честный ноль."""
    stats = clean_stats(player.get("stats")) if isinstance(player, dict) else {}
    value = stats.get(code)
    if not isinstance(value, int) or isinstance(value, bool):
        return 0
    return rules.stat_modifier(value)


def effective_max_hp(player):
    """Максимум здоровья с бонусом Телосложения (минимум 1).

    База от хоста может быть любой, бонус не должен утопить персонажа ниже единицы:
    даже у ослабленного проклятием (ТЕЛ 1, мод -5) остаётся живой максимум.
    """
    base = int((player or {}).get("max_hp") or 1)
    return max(1, base + ability_mod(player, "ТЕЛ"))


def armor_class(player):
    """Класс брони без доспехов: 10 + модификатор Ловкости + щит."""
    bonus_shield = any(str(entry.get("text") or "").lower().startswith("щит")
                       for entry in clean_conditions((player or {}).get("conditions")))
    return 10 + ability_mod(player, "ЛОВ") + (2 if bonus_shield else 0)


# Тактическая карта (этап 18). Координаты [x, y], начало [0, 0].
BATTLE_DEFAULT_SPEED = 6
BATTLE_MAX_SIZE = 50
# Отказ «клетка занята» — КОД, а не фраза: сервер по нему решает, стоит ли повторить
# ход после того, как сдвинулся сосед. Остальные отказы (стена, далеко) окончательны,
# и различать их по тексту незачем. Слово при этом человекочитаемое: оно уходит хосту
# в журнал как есть.
MOVE_CELL_TAKEN = "клетка занята"
# Столбец, в котором встаёт отряд. Тот же, что в player_start_cells: нулевой край
# упирал фигуру в две стены и отрезал половину радиуса хода.
BATTLE_START_X = 1
# Ближе этого врагов не ставим при построении поля: модель охотно кладёт их вплотную
# к игрокам, и первый раунд боя превращается в свалку без единого хода. Дистанция
# в 4 клетки при скорости 6 оставляет выбор: сближаться или бить издалека.
BATTLE_MIN_ENEMY_GAP = 4
# И дальше этого тоже не ставим. Замер форматов карты: инструкцию «5-10 клеток» модель
# выполнила в 3 случаях из 6, промахиваясь в ОБЕ стороны — разбойников по углам сетки
# (18 клеток от игрока) она считала честной расстановкой. Такой бой начинается тремя
# ходами по пустому полю. Дистанцию теперь держит код, а не просьба в промпте.
BATTLE_MAX_ENEMY_GAP = 10
# Пределы сетки, которую сервер выбирает сам (см. suggest_grid). Раньше размер просили
# у модели «15-25 под сцену» — замер дал 20×20 во всех шести ответах, потому что ровно
# это число она видела в снимке карты выше. Просить выбор, который заведомо не делается,
# незачем: размер выводится из отряда и скорости, а сцену модель выражает стенами.
BATTLE_GRID_MIN = 15
BATTLE_GRID_MAX = 25
# Размер поля для ВСЕХ боёв (решение пользователя после живой игры): 15×15. Раньше
# сетка выводилась из отряда и скорости и гуляла от 15 до 25 — на глаз это давало
# бои разной «крупности» без выигрыша, а мелкая клетка на широком поле хуже читалась.
# Оценка пользователя: 15×15 «выглядит достаточно большим, чтобы видеть что происходит,
# и не таким уж маленьким». Сцену модель по-прежнему выражает СТЕНАМИ — узкий коридор
# это стены по бокам на поле любого размера, поэтому фиксация размера ничего не отнимает.
BATTLE_FIXED_SIZE = 15
# Доля сетки, которую разрешено занять стенами.
#
# Было 0.18 — и это оказалось главной причиной, по которой все бои шли на пустом поле
# с двумя-тремя стенками. Замер форм на сетке 15×15 (внутренняя площадь 169 клеток):
# зал с колоннами 3%, коридор ширины три 15%, две камеры с проходом 18% — впритык,
# решётка колонн через клетку 21%, плотный лабиринт 43%, извилистая пещера с неровными
# краями 54%. Всё, что интереснее коридора, отбрасывалось целиком. Модель не «ленилась»:
# открытое пространство было единственным, что проходило валидацию.
#
# Теперь 0.6 (решение пользователя: «потолок стен не важен, главное чтобы локация
# выглядела интересной, а не просто пустой — пещеры, лабиринты, комнаты с противниками»).
# Пещера проходит, лабиринт проходит, а полностью залитое поле — нет.
#
# Смысл потолка изменился. Раньше он был ЕДИНСТВЕННОЙ защитой от непроходимой карты,
# и потому был строгим. Теперь геометрию правит алгоритм: carve_paths прорубает дороги
# между отрезанными областями, clear_breathing_room освобождает клетки вокруг
# замурованных фигурок. Доля осталась только против вырождения — набора, в котором
# свободных клеток меньше, чем нужно для боя.
#
# Доля считается от ВНУТРЕННЕЙ площади и без стен на внешнем ободе — см. apply_map_block.
MAP_WALL_SHARE_MAX = 0.6
# Сколько свободных соседних клеток обязано быть у каждой фигурки.
#
# Двойка — это НЕ «побольше воздуха», а ровно случай коридора: войти и выйти. Фигурка
# в проходе шириной в клетку имеет двух соседей и признаётся законной, поэтому узкие горла
# (то, что мы сами же просим строить) остаются нетронутыми. Правится только настоящая
# поломка: замурованный юнит с одним выходом или вовсе без выхода.
#
# Порог 3 пробовался и отвергнут: при нём код расширял коридор шириной в клетку, то есть
# ломал именно ту геометрию, ради которой поднимался потолок стен.
MAP_UNIT_FREE_CELLS = 2
# Сколько раундов подряд просить у модели карту, если она присылает пустой блок.
# Без предела промпт просил бы построение вечно, съедая ~190 токенов каждый раунд.
MAP_BUILD_ATTEMPTS = 3


def _regions(battle, walls=None):
    """Связные области проходимых клеток. Список множеств, самая большая первой.

    Диагональ считается проходом, как и в units_connected: один аппарат геометрии
    на обе задачи, иначе «связно» для проверки и «связно» для прокладки дорог
    разошлись бы, и carve_paths рубил бы проходы там, где они уже есть.
    """
    width, height = battle.get("width", 20), battle.get("height", 20)
    blocked = walls if walls is not None else {(w[0], w[1]) for w in battle.get("walls") or []}
    seen = set()
    found = []
    for y in range(height):
        for x in range(width):
            if (x, y) in blocked or (x, y) in seen:
                continue
            area = {(x, y)}
            stack = [(x, y)]
            seen.add((x, y))
            while stack:
                cx, cy = stack.pop()
                for dx in (-1, 0, 1):
                    for dy in (-1, 0, 1):
                        if dx == 0 and dy == 0:
                            continue
                        cell = (cx + dx, cy + dy)
                        if cell in seen or cell in blocked:
                            continue
                        if not (0 <= cell[0] < width and 0 <= cell[1] < height):
                            continue
                        seen.add(cell)
                        area.add(cell)
                        stack.append(cell)
            found.append(area)
    found.sort(key=len, reverse=True)
    return found


def carve_paths(battle):
    """Прорубает проходы между отрезанными частями карты. Возвращает снятые клетки.

    Решение пользователя: запертый отряд — не повод сносить всю геометрию, «это можно
    решить алгоритмом который будет прокладывать дороги между закрытыми частями карт».
    Раньше при недостижимости стены удалялись ЦЕЛИКОМ, и одна неудачная перегородка
    превращала пещеру в пустое поле — то есть наказывала за интересную карту.

    Как это работает: области проходимых клеток считаются флуд-филом, и каждая, где
    кто-то стоит, соединяется с САМОЙ БОЛЬШОЙ областью. Проход рубится по прямой между
    ближайшей парой клеток двух областей — коротчайшая дорога портит меньше всего стен.
    Соединяются только области С ЮНИТАМИ: пустая ниша за стеной никому не мешает и
    остаётся частью декорации.

    Снятые клетки возвращаются списком, чтобы хост видел в отчёте, что код правил карту.
    """
    if not isinstance(battle, dict):
        return []
    walls = {(w[0], w[1]) for w in battle.get("walls") or []}
    if not walls:
        return []
    spots = [(u["pos"][0], u["pos"][1]) for u in (battle.get("units") or {}).values()
             if isinstance(u.get("pos"), (list, tuple)) and len(u["pos"]) >= 2]
    if len(spots) < 2:
        return []
    removed = []
    # Предел проходов страховочный: каждый проход соединяет одну область, а их не больше,
    # чем юнитов. Цикл конечен по построению — после соединения областей становится меньше.
    for _attempt in range(len(spots) + 1):
        areas = _regions(battle, walls)
        if not areas:
            break
        main = areas[0]
        # Область с юнитом, оторванная от главной. Юнит В СТЕНЕ (после перестройки поля)
        # своей области не имеет вовсе — его пропускаем: он и так стоит где стоит.
        stranded = None
        for area in areas[1:]:
            if any(spot in area for spot in spots):
                stranded = area
                break
        if stranded is None:
            # Либо всё соединено, либо оставшиеся юниты стоят внутри стен.
            if all(spot in main or spot in walls for spot in spots):
                break
            # Юнит в стене — единственный оставшийся случай, чинить нечего.
            break
        # Ближайшая пара клеток двух областей: коротчайший проход портит меньше стен.
        best = None
        for cell in stranded:
            for target in main:
                distance = max(abs(cell[0] - target[0]), abs(cell[1] - target[1]))
                if best is None or distance < best[0]:
                    best = (distance, cell, target)
        if best is None:
            break
        _distance, start, finish = best
        for cell in line_cells(list(start), list(finish)):
            key = (cell[0], cell[1])
            if key in walls:
                walls.discard(key)
                removed.append([cell[0], cell[1]])
        battle["walls"] = [[x, y] for x, y in walls]
    # Порядок стен восстанавливаем детерминированным: множество перемешивает, а снимок
    # карты обязан выглядеть одинаково при одинаковом входе — иначе кэш префикса промпта
    # ломался бы на ровном месте и тесты плавали бы.
    battle["walls"] = sorted([x, y] for x, y in walls)
    return removed


def free_neighbours(battle, pos, walls=None):
    """Сколько проходимых клеток вокруг этой. Занятые юнитами считаются свободными.

    Юниты не учитываются намеренно: фигурки двигаются, стены нет. Вопрос здесь про
    геометрию, а не про сиюминутную расстановку.
    """
    if not (isinstance(pos, (list, tuple)) and len(pos) >= 2):
        return 0
    width, height = battle.get("width", 20), battle.get("height", 20)
    blocked = walls if walls is not None else {(w[0], w[1]) for w in battle.get("walls") or []}
    count = 0
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            if dx == 0 and dy == 0:
                continue
            cell = (pos[0] + dx, pos[1] + dy)
            if 0 <= cell[0] < width and 0 <= cell[1] < height and cell not in blocked:
                count += 1
    return count


def clear_breathing_room(battle):
    """Освобождает клетки вокруг ЗАМУРОВАННЫХ фигурок. Возвращает снятые стены.

    Связность и играбельность — разные вещи: юнит в тупике на одну клетку формально
    достижим, но ходить ему некуда, и раунд сводится к «стою и бью того, кто подошёл».

    Порог намеренно низкий (MAP_UNIT_FREE_CELLS = 2, то есть войти и выйти): узкие горла
    и коридоры шириной в клетку — законная геометрия, которую мы сами просим строить,
    и расширять её код не имеет права. Правится только настоящая поломка.
    """
    if not isinstance(battle, dict):
        return []
    walls = {(w[0], w[1]) for w in battle.get("walls") or []}
    if not walls:
        return []
    width, height = battle.get("width", 20), battle.get("height", 20)
    centre = ((width - 1) / 2, (height - 1) / 2)
    removed = []
    for unit in (battle.get("units") or {}).values():
        pos = unit.get("pos")
        if not (isinstance(pos, (list, tuple)) and len(pos) >= 2):
            continue
        need = MAP_UNIT_FREE_CELLS - free_neighbours(battle, pos, walls)
        if need <= 0:
            continue
        around = []
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                if dx == 0 and dy == 0:
                    continue
                cell = (pos[0] + dx, pos[1] + dy)
                if cell in walls:
                    around.append(cell)
        # Ближе к центру — раньше: открываем дорогу внутрь карты, а не в угол.
        around.sort(key=lambda cell: (cell[0] - centre[0]) ** 2 + (cell[1] - centre[1]) ** 2)
        for cell in around[:need]:
            walls.discard(cell)
            removed.append([cell[0], cell[1]])
    if removed:
        battle["walls"] = sorted([x, y] for x, y in walls)
    return removed


def units_connected(battle, units=None):
    """Все юниты в одной связной области? Флуд-фил по проходимым клеткам.

    Нужно потому, что модель охотно рисует стены поперёк карты и запирает отряд
    в углу: бой, в котором до противника физически не дойти, хуже боя на пустом поле.
    Занятые клетки проходимы — иначе своя же фигурка считалась бы преградой.
    """
    units = units if units is not None else (battle.get("units") or {})
    spots = [(u["pos"][0], u["pos"][1]) for u in units.values()
             if isinstance(u.get("pos"), (list, tuple)) and len(u["pos"]) >= 2]
    if len(spots) < 2:
        return True
    width, height = battle.get("width", 20), battle.get("height", 20)
    walls = {(w[0], w[1]) for w in battle.get("walls") or []}
    start = spots[0]
    seen = {start}
    stack = [start]
    while stack:
        cx, cy = stack.pop()
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                if dx == 0 and dy == 0:
                    continue
                cell = (cx + dx, cy + dy)
                if cell in seen or cell in walls:
                    continue
                if not (0 <= cell[0] < width and 0 <= cell[1] < height):
                    continue
                seen.add(cell)
                stack.append(cell)
    return all(spot in seen for spot in spots)


def player_start_cells(battle, count):
    """Стартовые клетки отряда: столбец у левого края, по центру высоты.

    Угол [0,0] выглядел как «меня забыли на карте» и упирал игрока в две стены,
    отрезая половину радиуса хода. Центр по вертикали даёт полный круг движения.
    """
    height = battle.get("height", 20)
    middle = height // 2
    cells = []
    for index in range(max(0, count)):
        # Раскладываем от центра вверх-вниз: 0, +1, -1, +2, -2…
        step = (index + 1) // 2
        offset = step if index % 2 == 0 else -step
        y = max(0, min(height - 1, middle + offset))
        cells.append([BATTLE_START_X if battle.get("width", 20) > 2 else 0, y])
    return cells


def suggest_grid(players, speed=BATTLE_DEFAULT_SPEED):
    """Размер сетки боя: считает СЕРВЕР, а не модель. Сейчас — фиксированные 15×15.

    Замер форматов карты (MEASUREMENTS): на просьбу «разумный размер 15-25, выбери под
    сцену» модель ответила 20×20 во всех шести случаях — узкий склеп получил то же поле,
    что рыночная площадь. Причина видна в промпте: там одновременно стоят снимок
    «Тактическая карта 20×20» и просьба выбрать размер, и модель повторяет то, что видит.
    Просить решение, которое заведомо не принимается, — шум в инструкции.

    Поэтому размер выбирает код. РАНЬШЕ он выводился из состояния (столбец отряда +
    предельная дистанция до врага + ход на манёвр, высота от размера отряда), и сетка
    гуляла в пределах 15..25. Теперь размер ОДИН на все бои — BATTLE_FIXED_SIZE (решение
    пользователя по итогам живой игры): поле 15×15 читается целиком, клетка не мельчает,
    и бои перестают отличаться «крупностью» без причины.

    Аргументы (отряд, скорость) сохранены НАМЕРЕННО: вызывающий код в server.py их уже
    передаёт, а вернуть переменный размер — вопрос одной строки, если 15×15 окажется мало.

    Сцену модель по-прежнему выражает СТЕНАМИ, и это не потеря: узкий коридор — это стены
    по бокам на поле любого размера.
    """
    return BATTLE_FIXED_SIZE, BATTLE_FIXED_SIZE


def _free_cell_away(battle, wanted, blocked, min_gap, players, max_gap=None):
    """Ближайшая к wanted свободная клетка на законной дистанции от игроков.

    Возвращает None, если такой не нашлось: тогда врага честно не ставим, а не
    впихиваем вплотную. Спираль по расстоянию — чтобы враг остался примерно там,
    куда его задумала модель.

    max_gap задаёт и верхнюю границу: враг за пределом дальности подтягивается ближе.
    Замер показал, что модель промахивается дистанцией в обе стороны, а бой, начинающийся
    тремя ходами по пустому полю, ничем не лучше свалки вплотную.
    """
    width, height = battle.get("width", 20), battle.get("height", 20)

    def far_enough(cell):
        gaps = [max(abs(cell[0] - p[0]), abs(cell[1] - p[1])) for p in players]
        if not gaps:
            return True
        if min(gaps) < min_gap:
            return False
        # Верхняя граница считается по БЛИЖАЙШЕМУ игроку: враг обязан быть в пределах
        # дальности хотя бы от кого-то из отряда, иначе на растянутой партии он всегда
        # оказывался бы «слишком далеко» от дальнего края строя.
        return max_gap is None or min(gaps) <= max_gap

    if wanted not in blocked and far_enough(wanted) and \
            0 <= wanted[0] < width and 0 <= wanted[1] < height:
        return wanted
    for radius in range(1, max(width, height)):
        for dx in range(-radius, radius + 1):
            for dy in range(-radius, radius + 1):
                if max(abs(dx), abs(dy)) != radius:
                    continue
                cell = (wanted[0] + dx, wanted[1] + dy)
                if not (0 <= cell[0] < width and 0 <= cell[1] < height):
                    continue
                if cell in blocked or not far_enough(cell):
                    continue
                return cell
    return None


def default_battle():
    """Пустая карта боя. Активируется типом события «бой».

    ready — построена ли сетка. Пока False, промпт просит модель выдать блок КАРТА;
    как только она это сделала, инструкция построения уходит из промпта навсегда
    (до следующего боя), и остаётся только чтение снимка.

    initiative — групповая инициатива стороны (см. roll_initiative). Пустой словарь
    значит «ещё не кидали»: бой без инициативы играется как до этапа 19г, и это важно
    для старых сейвов, где поля просто нет.
    """
    return {"active": False, "ready": False, "width": 20, "height": 20,
            "walls": [], "terrain": {},
            "units": {}, "initiative": {}}


# Кто действует первым. Строки, а не флаг: в промпт и в объявление уходит слово, и третья
# сторона (нейтралы, звери) когда-нибудь встанет рядом без правки схемы.
SIDE_PLAYERS = "players"
SIDE_ENEMIES = "enemies"


def clean_initiative(value):
    """Валидирует групповую инициативу. Мусор — пустой словарь, то есть «не кидали».

    Хранятся только ИТОГИ и сторона: разложение броска (кубик и модификатор) нужно ровно
    один раз — в объявлении и в журнале в момент броска, — а держать его в сейве значило бы
    показывать игрокам числа, которые уже нельзя перепроверить.
    """
    if not isinstance(value, dict):
        return {}
    first = value.get("first")
    if first not in (SIDE_PLAYERS, SIDE_ENEMIES):
        return {}
    totals = {}
    for side in (SIDE_PLAYERS, SIDE_ENEMIES):
        number = value.get(side)
        if not isinstance(number, int) or isinstance(number, bool):
            return {}
        # Итог d20 с модификатором: разумные пределы, всё вне них — порча сейва.
        totals[side] = max(-20, min(40, number))
    return {"first": first, SIDE_PLAYERS: totals[SIDE_PLAYERS],
            SIDE_ENEMIES: totals[SIDE_ENEMIES]}


def side_average_mod(players, names=None):
    """Средний модификатор Ловкости стороны игроков. Дробь не округляется здесь.

    Считается по тем, кто РЕАЛЬНО в бою: имена приходят от сервера (юниты на карте),
    а не берутся из всех карточек, иначе игрок, вошедший в лобби и не вставший на поле,
    менял бы инициативу отряда. Мёртвых отсекает сервер тем же списком.

    Пустая сторона даёт ноль, а не исключение: бой с одним хостом на карте — законный бой.
    """
    if not isinstance(players, dict):
        return 0.0
    chosen = [player for name, player in players.items()
              if isinstance(player, dict) and (names is None or name in names)]
    if not chosen:
        return 0.0
    return sum(ability_mod(player, rules.INITIATIVE_STAT) for player in chosen) / len(chosen)


def roll_initiative(battle, players, names=None, rng=None):
    """Кидает групповую инициативу и кладёт итог в battle["initiative"].

    Возвращает разложенный отчёт для объявления и журнала:
    {"first", "players": {"roll", "mod", "total"}, "enemies": {...}}.

    Групповая, а не пошаговая — решение пользователя. Каждый участник со своим кубиком
    потребовал бы очереди ходов, то есть отдельного обращения к модели на каждого
    противника: N запросов и N×токенов там, где сейчас весь раунд стоит один вызов.
    Сторона с большей суммой действует первой.

    У врагов модификатор НУЛЕВОЙ, и это не забывчивость: карточек и характеристик у них
    нет вовсе (враги живут только на карте, см. enemy_cmd), а выдумывать им Ловкость код
    не имеет права — числа берутся из данных, а не из воздуха. Когда этап 19д даст врагам
    характеристики, бонус придёт оттуда и менять придётся только эту строку.

    НИЧЬЯ — за игроками. Проигрывать при равенстве значило бы наказывать отряд за
    совпадение, у которого нет причины; перебрасывать — тратить кубики на то, что
    в групповой схеме всё равно решается одним числом.
    """
    party_mod = side_average_mod(players, names)
    party = rules.initiative_roll(party_mod, rng)
    enemies = rules.initiative_roll(0, rng)
    first = SIDE_PLAYERS if party["total"] >= enemies["total"] else SIDE_ENEMIES
    if isinstance(battle, dict):
        battle["initiative"] = {"first": first, SIDE_PLAYERS: party["total"],
                                SIDE_ENEMIES: enemies["total"]}
    return {"first": first, SIDE_PLAYERS: party, SIDE_ENEMIES: enemies}


def enemies_act_first(battle):
    """Инициатива за врагами? Небросанная инициатива значит «нет»: бой играется как раньше."""
    if not isinstance(battle, dict):
        return False
    return (battle.get("initiative") or {}).get("first") == SIDE_ENEMIES


def clean_battle(value):
    """Валидирует состояние карты боя.

    Стены и юниты списками координат; юниты с позициями внутри сетки.
    Мусор молча отбрасывается — битая карта хуже отсутствующей.
    """
    if not isinstance(value, dict):
        return default_battle()
    width = value.get("width")
    height = value.get("height")
    if not isinstance(width, int) or not isinstance(height, int) or \
            width < 5 or height < 5 or width > BATTLE_MAX_SIZE or height > BATTLE_MAX_SIZE:
        width, height = 20, 20
    walls = []
    seen = set()
    for entry in value.get("walls") if isinstance(value.get("walls"), list) else []:
        if isinstance(entry, (list, tuple)) and len(entry) == 2:
            x, y = entry[0], entry[1]
            if isinstance(x, int) and isinstance(y, int) and 0 <= x < width and 0 <= y < height:
                key = (x, y)
                if key not in seen:
                    seen.add(key)
                    walls.append([x, y])
    terrain = {}
    raw_terrain = value.get("terrain")
    if isinstance(raw_terrain, dict):
        for zone_name, cells in raw_terrain.items():
            if not isinstance(zone_name, str) or not zone_name.strip():
                continue
            valid = []
            if isinstance(cells, list):
                for entry in cells:
                    if isinstance(entry, (list, tuple)) and len(entry) == 2:
                        x, y = entry[0], entry[1]
                        if isinstance(x, int) and isinstance(y, int) and \
                                0 <= x < width and 0 <= y < height:
                            valid.append([x, y])
            if valid:
                terrain[zone_name.strip()[:20]] = valid
    units = {}
    raw_units = value.get("units")
    if isinstance(raw_units, dict):
        for name, unit in raw_units.items():
            if not isinstance(name, str) or not name.strip():
                continue
            if not isinstance(unit, dict):
                continue
            pos = unit.get("pos")
            if not (isinstance(pos, (list, tuple)) and len(pos) == 2 and
                    isinstance(pos[0], int) and isinstance(pos[1], int)):
                continue
            speed = unit.get("speed")
            speed = speed if isinstance(speed, int) and speed > 0 else BATTLE_DEFAULT_SPEED
            # Боевые поля (hp/КД/атака/урон) есть только у врагов и только с шага 3.
            # Чистка идёт через clean_unit_combat, потому что потолки КД и атаки должны
            # держаться и на загрузке сейва, а не только при постройке поля: иначе
            # «гоблин с КД 25» приезжал бы правкой save.json.
            units[name.strip()[:32]] = {
                "pos": [pos[0], pos[1]],
                "speed": speed,
                "is_player": bool(unit.get("is_player")),
                **({} if unit.get("is_player") else clean_unit_combat(unit)),
            }
    active = bool(value.get("active"))
    return {"active": active, "ready": bool(value.get("ready")),
            "width": width, "height": height,
            "walls": walls, "terrain": terrain, "units": units,
            "initiative": clean_initiative(value.get("initiative"))}


def apply_map_block(battle, proposal, keep_players=True, allow_resize=False, level=1):
    """Строит сетку по предложению модели. Возвращает отчёт о том, что принято.

    Инвариант «модель предлагает, код решает», распространённый на пространство:
    модель присылает стены, местность и врагов, а сервер решает, что из этого законно.
    Отвергается молча и поштучно, а не блоком целиком: одна стена за краем сетки
    не повод остаться без поля.

    keep_players — сохранить уже стоящих на карте игроков. Их позиции ставит игра,
    и перестройка поля не должна их сбрасывать; но если игрок оказался в стене,
    которую модель только что нарисовала, стена уступает — фигурка уже там стоит.

    allow_resize — принять размер сетки из предложения. По умолчанию НЕТ: размер выбирает
    сервер (`suggest_grid`) при активации боя, потому что замер показал, что модель на
    просьбу «выбери размер» повторяет то число, которое видит в снимке карты, — 20×20 во
    всех шести ответах. Флаг оставлен для хоста и тестов, которым нужна конкретная сетка.

    level — уровень отряда: им масштабируется таблица тиров для врагов, которых нет
    в бестиарии (см. enemy_stats). Книжные существа уровнем не масштабируются.
    """
    report = {"width": 0, "height": 0, "walls": 0, "terrain": 0, "enemies": 0,
              "rejected": 0, "moved": 0}
    if not isinstance(battle, dict) or not isinstance(proposal, dict):
        return report
    width = proposal.get("width")
    height = proposal.get("height")
    if isinstance(width, int) and isinstance(height, int) and \
            5 <= width <= BATTLE_MAX_SIZE and 5 <= height <= BATTLE_MAX_SIZE:
        if allow_resize:
            battle["width"], battle["height"] = width, height
        elif (width, height) != (battle["width"], battle["height"]):
            # Не ошибка и не повод браковать блок: размер модель пишет по привычке,
            # а стены в нём законны. Хосту это видно в отчёте.
            report["size_ignored"] = [width, height]
    report["width"], report["height"] = battle["width"], battle["height"]

    players = {name: unit for name, unit in (battle.get("units") or {}).items()
               if unit.get("is_player")} if keep_players else {}
    # Сетка могла УМЕНЬШИТЬСЯ: игроки расставлены до построения поля (столбец у левого
    # края по центру высоты 20), а модель вправе прислать «КАРТА: 15x10». Тогда фигура
    # с y=10 оказывалась ЗА краем: карта её рисует вне поля, а reachable_cells честно
    # считает ходы из несуществующей клетки. Возвращаем внутрь по ближайшей границе,
    # а не отбрасываем: игрок в бою есть, вопрос только где он стоит.
    #
    # Прижатие к границе сводит соседние фигуры в одну клетку (y=10 и y=11 оба станут 9),
    # поэтому занятая клетка разводится поиском ближайшей свободной — тем же, которым
    # расставляются враги, только без требования дистанции.
    taken = set()
    for unit in players.values():
        pos = unit.get("pos")
        if not (isinstance(pos, (list, tuple)) and len(pos) >= 2):
            continue
        spot = (max(0, min(battle["width"] - 1, pos[0])),
                max(0, min(battle["height"] - 1, pos[1])))
        if spot in taken:
            spot = _free_cell_away(battle, spot, taken, 0, []) or spot
        unit["pos"] = [spot[0], spot[1]]
        taken.add(spot)

    walls = []
    seen = set()
    for entry in proposal.get("walls") or []:
        if not (isinstance(entry, (list, tuple)) and len(entry) == 2):
            continue
        x, y = entry[0], entry[1]
        if not (isinstance(x, int) and isinstance(y, int)
                and 0 <= x < battle["width"] and 0 <= y < battle["height"]):
            report["rejected"] += 1
            continue
        if (x, y) in taken or (x, y) in seen:
            report["rejected"] += 1
            continue
        seen.add((x, y))
        walls.append([x, y])
    # Слишком много стен — это не препятствия, а заливка области: замер живой модели
    # дал 120 стен подряд, запечатавших половину карты вместе с отрядом. Отбрасываем
    # весь набор, а не подрезаем: половина заливки — стена посреди пустоты,
    # то есть бессмысленная геометрия вместо честного «стен нет».
    #
    # Считается только ВНУТРЕННЯЯ часть набора. Стена на внешнем ободе сетки (x=0,
    # y=0, x=w-1, y=h-1) — это обвод комнаты: за край и так не ходят, такая стена лишь
    # сужает арену на клетку. На сетке 20×20 обод стоит 76 клеток из 400, то есть 19%
    # — он один переваливал порог и уносил с собой всю осмысленную геометрию.
    # Замер форматов карты: на трёх сценах из шести стены отбрасывались целиком
    # именно из-за обода, при десятке настоящих препятствий внутри.
    inner = [w for w in walls
             if 0 < w[0] < battle["width"] - 1 and 0 < w[1] < battle["height"] - 1]
    inner_area = max(1, (battle["width"] - 2) * (battle["height"] - 2))
    if len(inner) > int(inner_area * MAP_WALL_SHARE_MAX):
        report["rejected"] += len(walls)
        report["walls_dropped"] = len(walls)
        walls = []
        seen = set()
    battle["walls"] = walls
    report["walls"] = len(walls)

    terrain = {}
    for zone, cells in (proposal.get("terrain") or {}).items():
        valid = [[c[0], c[1]] for c in cells or []
                 if isinstance(c, (list, tuple)) and len(c) == 2
                 and isinstance(c[0], int) and isinstance(c[1], int)
                 and 0 <= c[0] < battle["width"] and 0 <= c[1] < battle["height"]
                 and (c[0], c[1]) not in seen]
        if valid:
            terrain[str(zone)[:20]] = valid
            report["terrain"] += len(valid)
    battle["terrain"] = terrain

    units = dict(players)
    player_cells = [(u["pos"][0], u["pos"][1]) for u in players.values()]
    for enemy in proposal.get("enemies") or []:
        if not isinstance(enemy, dict):
            continue
        pos = enemy.get("pos")
        name = str(enemy.get("name") or "").strip()[:32]
        if not name or not (isinstance(pos, (list, tuple)) and len(pos) == 2):
            report["rejected"] += 1
            continue
        x, y = pos[0], pos[1]
        if not (isinstance(x, int) and isinstance(y, int)):
            report["rejected"] += 1
            continue
        # Клетка за краем сетки — теперь чаще НАША вина, а не ошибка модели: размер поля
        # выбирает сервер, а модель размера не знает наверняка и мыслит привычными 20×20.
        # Поэтому прижимаем внутрь, как игроков при уменьшении сетки, а не отбрасываем:
        # врага, названного в прозе, терять нельзя — без него бой не начнётся.
        if not (0 <= x < battle["width"] and 0 <= y < battle["height"]):
            report["clamped"] = report.get("clamped", 0) + 1
            x = max(0, min(battle["width"] - 1, x))
            y = max(0, min(battle["height"] - 1, y))
        # Тёзка уже на карте. Раньше такого врага отбрасывали, и это стоило боя:
        # в живом замере модель назвала всех трёх противников «Утопленник», из троих
        # на поле остался один. Имена нужны только для адресации, поэтому код их
        # разводит сам — это то же «модель предлагает, код решает», что и с клетками.
        if name in units:
            base = name[:28]
            suffix = 2
            while f"{base} {suffix}" in units and suffix < 20:
                suffix += 1
            candidate = f"{base} {suffix}"
            if candidate in units:
                report["rejected"] += 1
                continue
            name = candidate
        # Модель промахивается дистанцией в ОБЕ стороны: кладёт вплотную (бой начинается
        # свалкой) или по углам сетки (бой начинается тремя ходами по пустому полю).
        # Подтягиваем к ближайшей законной клетке, а не отвергаем: место расстановки
        # она выбрала осмысленно, ошиблась только дальностью.
        spot = _free_cell_away(battle, (x, y), seen | taken,
                               BATTLE_MIN_ENEMY_GAP, player_cells,
                               max_gap=BATTLE_MAX_ENEMY_GAP)
        if spot is None:
            report["rejected"] += 1
            continue
        if spot != (x, y):
            report["moved"] += 1
        taken.add(spot)
        # Боевые числа врага: бестиарий по имени, иначе таблица тиров по слову модели.
        # Считаются ЗДЕСЬ, при постановке на поле, а не при первом ударе: hp врага видно
        # на карте с начала боя, и «сколько в нём осталось» не должно зависеть от того,
        # успел ли кто-то по нему попасть.
        traits = enemy.get("traits") if isinstance(enemy.get("traits"), str) else ""
        stats = enemy_stats(name, traits, traits, level)
        units[name] = {"pos": [spot[0], spot[1]], "speed": BATTLE_DEFAULT_SPEED,
                       "is_player": False,
                       **{key: value for key, value in stats.items() if key != "source"}}
        report.setdefault("stats", {})[name] = stats["source"]
        report["enemies"] += 1
    battle["units"] = units
    # Стены не должны запирать отряд отдельно от противников. РАНЬШЕ в этом случае стены
    # снимались ЦЕЛИКОМ, и одна неудачная перегородка превращала пещеру в пустое поле —
    # то есть код наказывал за интересную карту. Теперь проходы прорубаются: пещера
    # остаётся пещерой, а дойти до врага можно. Решение пользователя.
    #
    # Порядок важен: сперва дороги между областями, потом воздух вокруг фигурок. Обратный
    # порядок освободил бы клетки, которые дорога всё равно пробьёт.
    carved = carve_paths(battle)
    if carved:
        report["carved"] = carved
    freed = clear_breathing_room(battle)
    if freed:
        report["freed"] = freed
    report["walls"] = len(battle.get("walls") or [])
    # Поле считается построенным только если на нём есть с кем драться. Пустой блок
    # КАРТА (модель прислала маркер без врагов) оставляет ready=False, и следующий
    # раунд попросит построение снова — иначе игроки стояли бы на пустой сетке
    # до конца боя.
    has_enemies = any(not u.get("is_player") for u in units.values())
    battle["ready"] = bool(has_enemies)
    report["ready"] = battle["ready"]
    return report


def _cell_key(pos):
    return f"{pos[0]},{pos[1]}"


def is_wall(battle, pos):
    """Стена ли эта клетка."""
    return any(w[0] == pos[0] and w[1] == pos[1] for w in battle.get("walls", []))


def cell_distance(first, second):
    """Расстояние в клетках по варианту «шахматного короля» (chebyshev).

    Диагональ считается за один шаг, как и ортогональный ход, — иначе дальность атаки
    расходилась бы с тем, что игрок видит на сетке: клетка «через угол» выглядит соседней,
    и объяснять, почему до неё «две клетки», было бы нечем.

    Это НЕ то же, что цена движения (там диагональ попеременно 1 и 2, вариант DMG):
    движение — про потраченные силы, дальность — про геометрию. Смешивать их значило бы
    сделать досягаемость меча зависящей от того, сколько диагоналей боец уже прошёл.
    """
    if not (isinstance(first, (list, tuple)) and len(first) >= 2):
        return 999
    if not (isinstance(second, (list, tuple)) and len(second) >= 2):
        return 999
    return max(abs(int(first[0]) - int(second[0])), abs(int(first[1]) - int(second[1])))


def line_cells(start, end):
    """Клетки на прямой между двумя точками, ВКЛЮЧАЯ обе. Алгоритм Брезенхэма.

    Нужна прямой видимости: «стена рубит атаку насмерть» (решение пользователя), а значит
    надо знать, что лежит на пути луча. Целочисленный Брезенхэм, а не вещественная
    трассировка, потому что сетка целочисленная, и игрок должен видеть ровно те клетки,
    по которым считает код.
    """
    if not (isinstance(start, (list, tuple)) and len(start) >= 2):
        return []
    if not (isinstance(end, (list, tuple)) and len(end) >= 2):
        return []
    x0, y0 = int(start[0]), int(start[1])
    x1, y1 = int(end[0]), int(end[1])
    dx, dy = abs(x1 - x0), abs(y1 - y0)
    step_x = 1 if x1 >= x0 else -1
    step_y = 1 if y1 >= y0 else -1
    error = dx - dy
    cells = []
    # Предохранитель по числу шагов: на битых координатах цикл не должен стать вечным.
    for _ in range(dx + dy + 2):
        cells.append([x0, y0])
        if (x0, y0) == (x1, y1):
            break
        doubled = error * 2
        if doubled > -dy:
            error -= dy
            x0 += step_x
        if doubled < dx:
            error += dx
            y0 += step_y
    return cells


def has_line_of_sight(battle, start, end):
    """Видно ли из одной клетки другую: стена на прямой — нет.

    Стена рубит атаку насмерть (решение пользователя): через камень не стреляют и не
    рубят. Клетки самих участников не проверяются — иначе фигурка, оказавшаяся в стене
    после перестройки поля, не могла бы ни ударить, ни быть ударенной.

    Другие ЮНИТЫ обзор НЕ перекрывают. В 5e они дают только укрытие (+2 КД), а не запрет,
    и делать союзника непроницаемым значило бы наказывать отряд за строй.

    Этой же функцией потом обрежется площадь Огненного шара.
    """
    if not isinstance(battle, dict):
        return True
    walls = {(w[0], w[1]) for w in battle.get("walls") or []}
    if not walls:
        return True
    path = line_cells(start, end)
    return not any((cell[0], cell[1]) in walls for cell in path[1:-1] or [])


# Слова дальнего оружия в сумке и снаряжении игрока. Таблицы оружия пока нет (это
# отдельная задача), поэтому дальний бой открывается НАЛИЧИЕМ подходящего предмета —
# по тому же принципу, по которому rules.ABILITY_HINTS угадывает характеристику по
# словам заявки. Список короткий нарочно: ложное «у тебя есть лук» хуже отсутствующего.
RANGED_WEAPON_WORDS = ("лук", "арбалет", "праща", "дротик", "мушкет", "духовая трубка",
                       "метательн", "сюрикен", "болас")


def player_ranged(player):
    """Есть ли у игрока дальнее оружие. Смотрит сумку и снаряжение.

    Нужно, потому что дальность атаки задаётся оружием, а таблицы оружия ещё нет.
    Когда она появится, менять придётся только эту функцию: место вызова спрашивает
    «может ли он стрелять», а не «что у него в руках».
    """
    if not isinstance(player, dict):
        return False
    names = [str(item) for item in (player.get("inventory") or [])
             if isinstance(item, str)]
    names += [str(item.get("name") or "") for item in (player.get("gear") or [])
              if isinstance(item, dict)]
    haystack = _yo(" ".join(names)).lower()
    return any(_yo(word) in haystack for word in RANGED_WEAPON_WORDS)


def attack_reach(entity, ranged=None):
    """Досягаемость атаки в клетках: ближний бой 1, дальний RANGED_REACH.

    ranged=None — «спроси сущность»: у врага признак прописан в юните (роль из блока
    КАРТА), у игрока он выводится из сумки (player_ranged). Одно место, где написано,
    кто чем достаёт; таблица оружия заменит вторую половину, не тронув вызовы.
    """
    if ranged is None:
        if is_enemy_unit(entity):
            ranged = bool(entity.get("ranged"))
        else:
            ranged = player_ranged(entity)
    return rules.RANGED_REACH if ranged else rules.MELEE_REACH


def can_reach_cell(battle, from_pos, target_pos, reach, allow_self=False):
    """Достаю ли я отсюда до ЭТОЙ КЛЕТКИ. Возвращает (можно, причина).

    Обобщение can_attack на клетку (этап 21): удар, выстрел, точечное заклинание и
    наведение площади спрашивают ровно одно и то же — «дотянусь ли я до точки, и не
    мешает ли камень». Разница между ними только в числе досягаемости и в том,
    разрешено ли целить в себя, поэтому оба стали параметрами, а не отдельными
    реализациями геометрии.

    allow_self=True нужен площади: Огненный шар в клетку под собой — законная (и очень
    плохая) идея, а удар себя мечом — опечатка.

    Причина — КОД словом («далеко», «стена», «сам себя», «нет позиции»), а не готовая
    фраза: её печатает сервер, а тесты сверяют по ней.
    """
    if not (isinstance(from_pos, (list, tuple)) and isinstance(target_pos, (list, tuple))):
        return False, "нет позиции"
    if not allow_self and list(from_pos[:2]) == list(target_pos[:2]):
        return False, "сам себя"
    if cell_distance(from_pos, target_pos) > max(0, int(reach or 0)):
        return False, "далеко"
    if not has_line_of_sight(battle, from_pos, target_pos):
        return False, "стена"
    return True, ""


def can_attack(battle, attacker_pos, target_pos, entity=None, ranged=None):
    """Можно ли отсюда ударить туда. Возвращает (можно, причина).

    Тонкая обёртка над can_reach_cell: она отвечает за геометрию, а здесь остаётся
    единственное, что специфично для атаки, — досягаемость по оружию (attack_reach).
    Попадание считает resolve_attack, и разделение намеренное: бросок не должен зависеть
    от геометрии, иначе его нельзя проверить без карты.
    """
    return can_reach_cell(battle, attacker_pos, target_pos,
                          attack_reach(entity, ranged))


def reachable_cells(battle, unit_name, dash=False, origin=None, budget=None):
    """Клетки, достижимые юнитом за один ход, с ценой пути до каждой.

    Возвращает {(x, y): цена}. Клетка отсчёта в результат НЕ входит.

    origin — откуда считать бюджет. По умолчанию текущая позиция юнита, но сервер
    передаёт сюда ЯКОРЬ начала отрезка движения: игрок переставляет маркер сколько
    угодно раз, и если бы бюджет отсчитывался от последней примерки, повторные клики
    уносили бы его через всю карту шагами по шесть клеток.

    budget — сколько клеток ОСТАЛОСЬ (этап 21, решение пользователя): «если игрок из 6
    дальности потратил 3, а после активировал что-то, то его дальность из той точки где
    он активировал будет уже на 3 меньше». Действие не обнуляет движение и не
    восстанавливает его: остаток переносится через действие вместе с новым якорём.
    None значит «полная скорость» — так ходят враги и так считается начало раунда.

    Правила стоимости (вариант DMG «1-2-1-2», решение пользователя вместо
    упрощения PHB): ортогональный шаг стоит 1, диагональный — попеременно 1 и 2
    (первая диагональ 1, вторая 2, третья 1…). Без этого правила диагональ
    бесплатна, и радиус движения по диагонали оказывается в 1.41 раза дальше,
    чем по прямой, — на глаз это выглядит как ошибка, потому что ею и является.

    Клетка труднопроходимой местности УДВАИВАЕТ цену входа (болото ×2).

    Дейкстра по расширенному состоянию (клетка, чётность использованных
    диагоналей): цена диагонали зависит от истории пути, поэтому чётность —
    часть состояния поиска, а не свойство клетки. Иначе жадный обход давал бы
    неоптимальные цены на картах со смесью прямых и диагональных участков.

    Стены непроходимы. Занятые клетки нельзя ЗАНЯТЬ, но можно пройти мимо:
    отряд не должен запирать сам себя в коридоре.
    """
    units = battle.get("units") or {}
    unit = units.get(unit_name)
    if not isinstance(unit, dict):
        return {}
    pos = origin if origin is not None else (unit.get("pos") or [0, 0])
    speed = unit.get("speed")
    speed = speed if isinstance(speed, int) and speed > 0 else BATTLE_DEFAULT_SPEED
    if isinstance(budget, int) and not isinstance(budget, bool):
        # Остаток движения приходит уже посчитанным. Отрицательный (порча состояния)
        # означает «идти некуда», а не «иди назад».
        budget = max(0, budget)
    else:
        budget = speed * (2 if dash else 1)
    width = battle.get("width", 20)
    height = battle.get("height", 20)
    walls = set((w[0], w[1]) for w in battle.get("walls") or [])
    rough = _terrain_set(battle)
    occupied = _occupied_set(battle, unit_name)

    start = (pos[0], pos[1])
    # best[(cell, parity)] — минимальная цена достижения с такой чётностью диагоналей.
    best = {(start, 0): 0}
    heap = [(0, start, 0)]
    reached = {}
    while heap:
        cost, cell, parity = heapq.heappop(heap)
        if cost > best.get((cell, parity), float("inf")):
            continue
        if cell != start:
            # Клетка достижима; храним минимум по обеим чётностям.
            if cost < reached.get(cell, float("inf")):
                reached[cell] = cost
        if cost >= budget:
            continue
        cx, cy = cell
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                if dx == 0 and dy == 0:
                    continue
                nx, ny = cx + dx, cy + dy
                if not (0 <= nx < width and 0 <= ny < height):
                    continue
                if (nx, ny) in walls:
                    continue
                diagonal = dx != 0 and dy != 0
                # Вторая диагональ в пути стоит 2 — отсюда попеременность.
                step = (2 if parity else 1) if diagonal else 1
                if (nx, ny) in rough:
                    step *= 2
                new_cost = cost + step
                if new_cost > budget:
                    continue
                new_parity = (1 - parity) if diagonal else parity
                key = ((nx, ny), new_parity)
                if new_cost < best.get(key, float("inf")):
                    best[key] = new_cost
                    heapq.heappush(heap, (new_cost, (nx, ny), new_parity))
    # Занятые клетки достижимы транзитом, но встать в них нельзя.
    return {cell: cost for cell, cost in reached.items() if cell not in occupied}


def validate_move(battle, unit_name, target_pos, dash=False, origin=None, budget=None):
    """Проверяет ход юнита на карте. Возвращает (ok, причина).

    Дальность считается тем же аппаратом, что рисует подсветку у клиента
    (reachable_cells): если бы валидация и подсветка считали по-разному, игрок
    видел бы доступную клетку и получал отказ по ней. Один источник геометрии.

    origin — якорь начала отрезка движения, budget — остаток клеток; см. reachable_cells.

    Причина «клетка занята» возвращается КОДОМ (MOVE_CELL_TAKEN), а не свободной фразой:
    по ней сервер отличает отказ, который стоит повторить после чужого хода, от
    окончательного. Отряд врагов ходит колонной, и второй в строю идёт ровно туда,
    откуда первый ещё не ушёл, — см. server.apply_enemy_moves.
    """
    units = battle.get("units", {})
    unit = units.get(unit_name)
    if unit is None:
        return False, "юнит не найден"
    tx, ty = target_pos[0], target_pos[1]
    width, height = battle["width"], battle["height"]
    if not (0 <= tx < width and 0 <= ty < height):
        return False, "вне карты"
    if is_wall(battle, [tx, ty]):
        return False, "стена"
    for other_name, other in units.items():
        if other_name != unit_name and other["pos"][0] == tx and other["pos"][1] == ty:
            return False, MOVE_CELL_TAKEN
    anchor = origin if origin is not None else (unit.get("pos") or [0, 0])
    if [tx, ty] == [anchor[0], anchor[1]]:
        return True, ""
    reach = reachable_cells(battle, unit_name, dash=dash, origin=anchor, budget=budget)
    if (tx, ty) not in reach:
        if isinstance(budget, int) and not isinstance(budget, bool):
            # Остаток называется числом: «слишком далеко» после потраченного движения
            # выглядит как ошибка игры, если не сказать, сколько шагов осталось.
            return False, (f"слишком далеко или путь перекрыт "
                           f"(осталось шагов: {max(0, budget)})")
        limit = (unit.get("speed") or BATTLE_DEFAULT_SPEED) * (2 if dash else 1)
        return False, f"слишком далеко или путь перекрыт (бюджет {limit})"
    return True, ""


def move_cost(battle, unit_name, target_pos, origin=None, budget=None):
    """Во сколько клеток обошёлся ход в эту точку. Недостижимая — None.

    Нужна учёту остатка движения (этап 21): сервер должен ЗНАТЬ цену уже сделанного
    шага, чтобы вычесть её из бюджета. Считается тем же reachable_cells, что и
    подсветка с валидацией, — цена шага обязана быть одна во всех трёх местах.
    """
    if not (isinstance(target_pos, (list, tuple)) and len(target_pos) >= 2):
        return None
    anchor = origin
    if anchor is None:
        unit = (battle.get("units") or {}).get(unit_name)
        anchor = (unit or {}).get("pos") or [0, 0]
    if [target_pos[0], target_pos[1]] == [anchor[0], anchor[1]]:
        return 0
    reach = reachable_cells(battle, unit_name, origin=anchor, budget=budget)
    return reach.get((target_pos[0], target_pos[1]))


def apply_move(battle, unit_name, target_pos):
    """Перемещает юнита после валидации. Позиция хранится как [x, y]."""
    units = battle.get("units", {})
    if unit_name in units:
        units[unit_name]["pos"] = [target_pos[0], target_pos[1]]


def _terrain_set(battle):
    """Множество клеток труднопроходимой местности."""
    result = set()
    for cells in (battle.get("terrain") or {}).values():
        for c in cells if isinstance(cells, list) else []:
            result.add((c[0], c[1]))
    return result


def _occupied_set(battle, exclude_name=""):
    """Множество занятых юнитами клеток (кроме исключённого юнита)."""
    result = set()
    for name, unit in (battle.get("units") or {}).items():
        if name == exclude_name:
            continue
        pos = unit.get("pos")
        if isinstance(pos, (list, tuple)) and len(pos) >= 2:
            result.add((pos[0], pos[1]))
    return result


def bfs_path(battle, start, goal, exclude_name=""):
    """BFS-поиск кратчайшего пути между двумя точками карты.

    Возвращает список клеток пути (включая старт и цель) или None если путь не существует.
    Стены блокируют, занятые клетки — проходимы (обойти можно рядом).
    Диагональные шаги разрешены как в DnD 5e.
    """
    width = battle.get("width", 20)
    height = battle.get("height", 20)
    walls = set((w[0], w[1]) for w in battle.get("walls", []))
    occupied = _occupied_set(battle, exclude_name)
    terrain = _terrain_set(battle)

    start_t = (start[0], start[1])
    goal_t = (goal[0], goal[1])
    if start_t == goal_t:
        return [list(start)]
    if start_t in walls or goal_t in walls:
        return None

    # 8 направлений (диагонали тоже, как в DnD 5e)
    directions = [(dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                  if (dx, dy) != (0, 0)]

    visited = {start_t}
    queue = [(start_t, [start_t])]
    while queue:
        (cx, cy), path = queue.pop(0)
        for dx, dy in directions:
            nx, ny = cx + dx, cy + dy
            next_cell = (nx, ny)
            if next_cell in visited or next_cell in walls:
                continue
            if not (0 <= nx < width and 0 <= ny < height):
                continue
            # Целевая клетка может быть занята другим юнитом — встать рядом нельзя,
            # но пройти через неё можно (для поиска пути это не стена).
            new_path = path + [next_cell]
            if next_cell == goal_t:
                return [list(p) for p in new_path]
            # Не можем встать на клетку, занятую другим юнитом (проходным).
            if next_cell in occupied:
                continue
            visited.add(next_cell)
            queue.append((next_cell, new_path))
    return None
    bonus_shield = any(str(entry.get("text") or "").lower().startswith("щит")
                       for entry in clean_conditions((player or {}).get("conditions")))
    return 10 + ability_mod(player, "ЛОВ") + (2 if bonus_shield else 0)


# Манна (этап 17): универсальная валюта способностей. Пул = аутентичная конверсия
# ячеек полного заклинателя DnD по уровням, где круг I стоит 1 манну, II — 2, III — 4…
# Таблица одна для всех классов: алиас отображения снимает вопрос «чей ресурс».
CASTER_SLOTS = {
    1: (2, 0, 0, 0, 0),
    2: (3, 1, 0, 0, 0),
    3: (4, 2, 0, 0, 0),
    4: (4, 3, 0, 0, 0),
    5: (4, 3, 2, 0, 0),
    6: (4, 3, 3, 0, 0),
    7: (4, 3, 3, 1, 0),
    8: (4, 3, 3, 2, 0),
    9: (4, 3, 3, 3, 1),
    10: (4, 3, 3, 3, 2),
}
CIRCLE_COST = (1, 2, 4, 8, 16)   # круг N стоит 2^(N-1)
MAX_LEVEL = max(CASTER_SLOTS)
REST_ROUNDS_FOR_FULL = 5         # раундов покоя подряд до полного отката манны
REST_REGEN_PER_ROUND = 1


def mana_max_for_level(level):
    """Пул манны: сумма ячеек уровня, пересчитанных в манну по стоимости кругов."""
    slots = CASTER_SLOTS.get(max(1, min(int(level or 1), MAX_LEVEL)), (0,) * 5)
    return sum(count * cost for count, cost in zip(slots, CIRCLE_COST))


def sync_derived(player, refill=False):
    """Пересчитывает производные статы от класса и уровня. Вызывается из normalize
    и при смене класса, чтобы манна/алиас/заклинания всегда соответствовали профилю.

    Пул манны: базовая таблица уровня + модификатор профильной характеристики.
    У воина (без заклинаний) пул тоже есть — это «выносливость» для приёмов.
    Заклинания выдаются один раз при первом распознавании класса; смена на другой
    класс их не отбирает — игрок мог уже их использовать.

    refill=True — залить пул доверху. Так делается ровно в двух случаях: персонаж
    только что собран (запер характеристики) и сейв не знал про манну вовсе.
    По умолчанию False, иначе каждая загрузка сейва восстанавливала бы истраченное,
    и манна перестала бы быть ресурсом.
    """
    profile = class_profile(player.get("class_name"))
    level = max(1, int(player.get("level") or 1))
    player["mana_alias"] = profile["alias"]
    player["spell_stat"] = profile["stat"]
    pool = mana_max_for_level(level) + ability_mod(player, profile["stat"])
    player["mana_max"] = max(0, pool)
    if refill:
        player["mana"] = player["mana_max"]
    # Манна не выше пула (после снижения характеристики, например).
    if clean_mana(player.get("mana")) > player["mana_max"]:
        player["mana"] = player["mana_max"]
    # Стартовые заклинания профиля, если ещё не выданы.
    if profile.get("spells") and not player.get("spells"):
        player["spells"] = list(profile["spells"])
    return player


def clean_mana(value):
    """Текущая манна: целое ≥ 0. Мусор честно превращается в ноль."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return 0
    return value


# Куда наводится заклинание. Слова, а не флаги: их читает и сервер (что просить у
# игрока), и клиент (протокол), и запись каталога — а новый вид наведения не должен
# требовать правки сигнатур.
TARGET_NONE = "нет"      # ни цели, ни клетки: «Свет» горит сам по себе
TARGET_SELF = "себя"     # только на себя, цель спрашивать не надо («Щит»)
TARGET_UNIT = "существо" # конкретный юнит на карте («Мистический снаряд»)
TARGET_CELL = "клетка"   # точка поля, возможно пустая («Огненный шар»)
# Радиус Огненного шара в клетках. КНИЖНЫЕ 4 (20 футов при клетке 5 футов) — решение
# пользователя: «брать книжные, пока минимально отходим от ДнД». Круг радиуса 4 — это
# 49 клеток на поле 15×15, то есть пятая часть карты: заклинание третьего круга обязано
# ощущаться как событие, и цена ошибки в наведении соответствующая — свои горят тоже.
FIREBALL_RADIUS = 4


# Каталог заклинаний v1 (два класса — волшебник и воин; у воина заклинаний нет).
# effect: что делает КОД при касте. "fact" — только факт для рассказчика,
# "shield" — эффект «щит» на 1 раунд (+2 КД через armor_class).
# damage: формула урона для броска сервером. None — заклинание без урона.
# Модель НЕ видит этот каталог: она получает готовый факт применения с уже
# посчитанным уроном, потому что бросок кубика — работа кода, а не рассказчика.
#
# Прицеливание (этап 21). Четыре поля, и все четыре — про ПОЛЕ, а не про эффект:
#
# target — кого просить у игрока: TARGET_SELF (на себя), TARGET_UNIT (существо),
#   TARGET_CELL (клетка поля), TARGET_NONE (ни того, ни другого). Разница между
#   «Мистическим снарядом» и «Огненным шаром» именно здесь: снаряд летит в врага,
#   шар взрывается в точке, и точка может быть пустой.
# range — дальность в клетках. Отсутствие поля значит SPELL_REACH (одно число на
#   каталог, решение пользователя); «Прикосновение» напишет range=1.
# radius — радиус площади. ОТСУТСТВИЕ поля и есть признак точечного заклинания:
#   больше нигде в коде разницы «точечное/площадное» нет, и добавить дыхание дракона
#   значит дописать radius, а не новую ветку.
# friendly_fire — задевает ли своих (решение пользователя: «да, задевает»). Живёт
#   в записи, потому что это свойство заклинания: у лечащей площади его не будет.
# save — код характеристики спасброска или отсутствие поля («спасброска нет»).
#   При успехе урон делится (rules.SAVE_HALVES) — вариант Б, решение пользователя.
SPELLBOOK = {
    "Свет": {"circle": 0, "type": "action", "effect": "fact", "damage": None,
             "target": TARGET_NONE,
             "description": "палочка вспыхивает мягким светом, освещая проход"},
    "Мистический снаряд": {"circle": 1, "type": "action", "effect": "fact",
                           "damage": "3d4", "damage_kind": "силовой",
                           "target": TARGET_UNIT,
                           "description": "три дротика чистой силы несутся к цели, "
                                          "не зная промаха"},
    "Щит": {"circle": 1, "type": "reaction", "effect": "shield", "damage": None,
            "target": TARGET_SELF,
            "description": "мерцающий барьер встаёт между вами и опасностью"},
    "Огненный шар": {"circle": 3, "type": "action", "effect": "fact",
                     "damage": "8d6", "damage_kind": "огненный",
                     "target": TARGET_CELL, "radius": FIREBALL_RADIUS,
                     "friendly_fire": True, "save": "ЛОВ",
                     "description": "сгусток пламени срывается с пальцев и взрывается "
                                    "вспышкой, опаляя всё вокруг"},
}


def roll_damage(formula, roller=None):
    """Бросает урон по формуле NdM или NdM+K. Возвращает (сумма, список кубиков).

    Кубик кидает СЕРВЕР, а не модель: иначе урон был бы литературным приёмом,
    а не механикой, и «критический удар» случался бы там, где интереснее сюжету.

    Плоская прибавка (+K) нужна бестиарию: у существ 5e урон записан именно так
    («1d6+2» у гоблина), и выбрасывать её значило бы тихо ослаблять всех книжных
    монстров. В список кубиков она НЕ попадает — там только то, что выпало, потому
    что крит удваивает кубики и не должен удваивать прибавку.
    """
    if not isinstance(formula, str) or "d" not in formula:
        return 0, []
    body = formula.strip()
    flat = 0
    match = re.search(r"([+-]\s*\d+)\s*$", body)
    if match:
        try:
            flat = int(match.group(1).replace(" ", ""))
        except ValueError:
            flat = 0
        body = body[:match.start()]
    head, _, tail = body.partition("d")
    try:
        count, sides = int(head), int(tail)
    except ValueError:
        return 0, []
    count = max(1, min(count, 40))
    sides = max(2, min(sides, 100))
    flat = max(-20, min(20, flat))
    roll = roller or (lambda n: random.randint(1, n))
    dice = [roll(sides) for _ in range(count)]
    return sum(dice) + flat, dice


def match_spell(player, text):
    """Разбирает «Заклинание [цель]» по книге игрока. Возвращает (info, остаток).

    (None, "") — ничего похожего в изученных нет.

    Разбор нужен именно здесь, а не в сервере: имена заклинаний многословны
    («Мистический снаряд»), и отделить имя от цели можно ТОЛЬКО зная каталог. Ищется
    самое ДЛИННОЕ совпадение по началу строки — иначе «Огненный шар» распался бы на
    «Огненный» и цель «шар», если однажды в книге появится односложный «Огненный».

    Ищется по книге ИГРОКА, а не по всему каталогу: /cast Огненный шар от волшебника
    первого уровня — это «ты такого не знаешь», а не «неверная цель».
    """
    raw = " ".join(str(text or "").split())
    if not isinstance(player, dict) or not raw:
        return None, ""
    folded = _yo(raw).lower()
    best = None
    for name in player.get("spells") or []:
        info = spell_info(name) if isinstance(name, str) else None
        if info is None:
            continue
        key = _yo(info["name"]).lower()
        if folded == key or folded.startswith(key + " "):
            if best is None or len(key) > len(_yo(best["name"]).lower()):
                best = info
    if best is None:
        return None, ""
    rest = raw[len(best["name"]):].strip() if len(raw) > len(best["name"]) else ""
    return best, rest


def spell_info(name):
    """Метаданные заклинания из каталога или None."""
    target = _yo(name)
    for book_name, info in SPELLBOOK.items():
        if _yo(book_name) == target:
            return {**info, "name": book_name}
    return None


def spell_target(info):
    """Куда наводится заклинание: TARGET_* по записи каталога.

    Отдельная функция, а не чтение поля на местах: у старой записи (или у той, что
    допишут не подумав) поля может не быть, и «неизвестно куда» должно падать в
    безопасное TARGET_NONE — заклинание без цели применится на себя и никого не ранит,
    тогда как выдуманная цель ударила бы по случайному юниту.
    """
    if not isinstance(info, dict):
        return TARGET_NONE
    value = str(info.get("target") or "").strip()
    return value if value in (TARGET_NONE, TARGET_SELF, TARGET_UNIT, TARGET_CELL) \
        else TARGET_NONE


def spell_range(info):
    """Дальность заклинания в клетках. Своё поле сильнее общего числа.

    Общее число (rules.SPELL_REACH) — решение пользователя: одна дальность на каталог,
    исключение пишется полем. Так «Прикосновение» получит range=1, не заводя таблицы
    дальностей на четыре записи.
    """
    if isinstance(info, dict):
        value = info.get("range")
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            return value
    return rules.SPELL_REACH


def spell_radius(info):
    """Радиус площади в клетках. Ноль — заклинание точечное.

    Ноль, а не None: он складывается и сравнивается без проверок на местах, а
    «площадь радиусом ноль» — это ровно одна клетка, то есть точечное попадание.
    Отсутствие поля radius в записи и есть признак точечного заклинания.
    """
    if isinstance(info, dict):
        value = info.get("radius")
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            return min(value, BATTLE_FIXED_SIZE)
    return 0


def spell_friendly_fire(info):
    """Задевает ли заклинание своих. По умолчанию НЕТ.

    Решение пользователя — «да, задевает» — записано в самом заклинании (Огненный шар),
    а не сделано поведением по умолчанию: у лечащей или защитной площади дружественный
    огонь был бы прямо противоположен смыслу, и тихо получить его она не должна.
    """
    return bool(isinstance(info, dict) and info.get("friendly_fire"))


def spell_save_stat(info):
    """Код характеристики спасброска от заклинания или "" — спасброска нет."""
    if isinstance(info, dict):
        code = str(info.get("save") or "").strip()
        if code in rules.STAT_CODES:
            return code
    return ""


def area_cells(battle, center, radius):
    """Клетки площади: КРУГ радиуса вокруг центра, обрезанный стенами и картой.

    Возвращает список [x, y] в порядке обхода (по строкам), центр ВКЛЮЧЁН.

    Круг по евклидову расстоянию, а НЕ квадрат по cell_distance, и это важное отличие
    от дальности. Дальность считается «шахматным королём» (диагональ = один шаг), потому
    что она про досягаемость на сетке; площадь взрыва — про физику, и клетка «через две
    диагонали» дальше от вспышки, чем клетка «через две по прямой». Квадрат при радиусе 4
    накрыл бы 81 клетку из 225, то есть треть карты, причём углами, до которых пламя
    объективно не доходит; круг даёт 49 — ровно тот книжный Огненный шар, который
    страшно бросать себе под ноги, но который не сжигает всю пещеру.

    Стена площадь РЕЖЕТ (has_line_of_sight от центра): пламя не заворачивает за камень.
    Проверка идёт от ЦЕНТРА взрыва, а не от заклинателя, потому что взрывается снаряд
    в точке, а не рука в тылу; линия «заклинатель → центр» проверяется отдельно, там,
    где решается право применить.

    Сама клетка-стена в площадь не входит: гореть камню нечем, а рисовать красным
    непроходимое значило бы обещать игроку, что там кто-то может стоять.
    """
    if not isinstance(battle, dict):
        return []
    if not (isinstance(center, (list, tuple)) and len(center) >= 2):
        return []
    radius = max(0, int(radius or 0))
    cx, cy = int(center[0]), int(center[1])
    width = int(battle.get("width") or BATTLE_FIXED_SIZE)
    height = int(battle.get("height") or BATTLE_FIXED_SIZE)
    walls = {(w[0], w[1]) for w in battle.get("walls") or []}
    limit = radius * radius
    cells = []
    for y in range(cy - radius, cy + radius + 1):
        for x in range(cx - radius, cx + radius + 1):
            if not (0 <= x < width and 0 <= y < height):
                continue
            if (x - cx) ** 2 + (y - cy) ** 2 > limit:
                continue
            if (x, y) in walls:
                continue
            if not has_line_of_sight(battle, [cx, cy], [x, y]):
                continue
            cells.append([x, y])
    return cells


def units_in_area(battle, cells, skip=()):
    """Имена юнитов, стоящих в этих клетках. Порядок — как в units, детерминированно.

    skip — кого не считать (обычно сам заклинатель: своим же шаром в упор он себя
    не поджигает, потому что стоит вне пятна… а если стоит внутри — поджигает, и
    решает это вызывающий, а не эта функция).

    Отдельно от area_cells, потому что клетки нужны и БЕЗ юнитов: клиент подсвечивает
    площадь при наведении, когда никто в неё ещё не попал.
    """
    if not isinstance(battle, dict):
        return []
    spots = {(c[0], c[1]) for c in cells or []
             if isinstance(c, (list, tuple)) and len(c) >= 2}
    skip = {str(name) for name in (skip or ())}
    hit = []
    for name, unit in (battle.get("units") or {}).items():
        if name in skip or not isinstance(unit, dict):
            continue
        pos = unit.get("pos") or []
        if len(pos) >= 2 and (pos[0], pos[1]) in spots:
            hit.append(name)
    return hit


def circle_unlock_level(circle):
    """С какого уровня доступен круг: II с 3-го, III с 5-го, IV с 7-го, V с 9-го."""
    return {0: 1, 1: 1, 2: 3, 3: 5, 4: 7, 5: 9}.get(int(circle or 0), 99)


def spell_circle_cost(circle):
    """Стоимость заклинания круга в манне. Заговоры (круг 0) бесплатны."""
    circle = int(circle or 0)
    return CIRCLE_COST[circle - 1] if circle >= 1 else 0


def spellbook_view(player):
    """Разложенный spellbook игрока для клиента (поле протокола, шаг 2).

    Клиент не импортирует dnd (инвариант 2), поэтому каталог заклинаний, стоимости
    кругов и уровни открытия знает ТОЛЬКО сервер и присылает готовый список — как
    reach и производные статы. Возвращаем лишь то, что игрок ЗНАЕТ и чей круг открыт
    по его уровню: заклинание чужого/закрытого круга в витрине показывать нельзя.

    Каждая запись самодостаточна для отрисовки квадрата и тултипа:
    {name, circle, cost, damage, damage_kind, description} плюс прицеливание
    {target, range, radius, friendly_fire} (протокол 19). Прицеливание нужно клиенту,
    чтобы знать, ЧТО спрашивать после клика по квадрату: цель, клетку или ничего, —
    и чтобы подсветить площадь при наведении. Правила при этом остаются на сервере:
    клиент не решает, законна ли клетка, он только рисует и спрашивает.
    Доступность по манне (серый/цветной) клиент считает сам из текущей манны карточки —
    она меняется каждый ход, а каталог нет.
    """
    if not isinstance(player, dict):
        return []
    level = max(1, int(player.get("level") or 1))
    view = []
    seen = set()
    for name in player.get("spells") or []:
        if not isinstance(name, str):
            continue
        info = spell_info(name)
        if info is None:
            continue
        key = _yo(info["name"])
        if key in seen:
            continue  # дубль в списке изученных не должен двоить квадрат
        seen.add(key)
        circle = int(info.get("circle") or 0)
        if level < circle_unlock_level(circle):
            continue  # круг ещё не открыт уровнем — прячем целиком
        view.append({
            "name": info["name"],
            "circle": circle,
            "cost": spell_circle_cost(circle),
            "damage": info.get("damage"),
            "damage_kind": info.get("damage_kind") or "",
            "description": info.get("description") or "",
            "target": spell_target(info),
            "range": spell_range(info),
            "radius": spell_radius(info),
            "friendly_fire": spell_friendly_fire(info),
        })
    # Порядок стабильный: по кругу, затем по имени — клиент рисует группами кругов.
    view.sort(key=lambda entry: (entry["circle"], entry["name"]))
    return view


def action_budget(player):
    """Сколько действий и дополнительных действий у персонажа за раунд.

    Пока это только ВИТРИНА: заявка по-прежнему одна на раунд, экономика действий
    не разведена (скилл ещё не стал самостоятельной заявкой). Функция здесь, а не в
    клиенте, потому что число зависит от класса и уровня — правила знает сервер.

    База 5e: одно действие и одно дополнительное. Прибавка берётся из профиля
    класса (extra_actions) — шов под прокачку воина, у которого действий станет
    больше одного. Возвращает {"actions": N, "bonus": M}.
    """
    if not isinstance(player, dict):
        return {"actions": 1, "bonus": 1}
    profile = class_profile(player.get("class_name"))
    extra = int(profile.get("extra_actions") or 0)
    return {"actions": max(1, 1 + extra), "bonus": 1}


def can_cast(player, name):
    """Право применить заклинание, БЕЗ побочных эффектов. Возвращает (info, отказ).

    Отказ — тот же словарь, что у cast_spell ({"ok": False, "reason": …}), или None.
    Нужна порядку проверок в сервере: наводить заклинание (цель, дальность, стена) можно
    только после того, как выяснено, что оно вообще доступно, — а списывать манну надо
    ПОСЛЕ наводки, иначе игрок платил бы за заклинание, которое не легло. Без этой
    функции пришлось бы либо списывать манну заранее, либо повторять проверку круга
    в сервере, то есть держать правило в двух местах.
    """
    if not isinstance(player, dict):
        return None, {"ok": False, "reason": "no_spell"}
    known = [n for n in player.get("spells") or [] if isinstance(n, str)]
    info = next((spell_info(n) for n in known if spell_info(n)
                 and _yo(spell_info(n)["name"]) == _yo(name)), None)
    if info is None:
        return None, {"ok": False, "reason": "no_spell"}
    level = int(player.get("level") or 1)
    if level < circle_unlock_level(info["circle"]):
        return info, {"ok": False, "reason": "circle_locked", "circle": info["circle"]}
    cost = CIRCLE_COST[info["circle"] - 1] if info["circle"] >= 1 else 0
    if player.get("mana", 0) < cost:
        return info, {"ok": False, "reason": "no_mana", "cost": cost}
    return info, None


def cast_spell(player, name, round_number=0, roller=None):
    """Кастует заклинание из изученных. Единственный путь применения.

    Проверяет известность, открытость круга уровнем и манну (стоимость = 2^(круг−1))
    через can_cast — те же проверки, что сервер делает ДО наводки, одним кодом.
    Эффект применяет здесь же: fact — ничего кроме записи, shield — эффект со сроком
    один раунд (+2 КД через armor_class). Урон бросает сервер, а не модель.
    Возвращает разложенный результат.

    В результат едет и ПРИЦЕЛИВАНИЕ (target/range/radius/friendly_fire/save_stat,
    этап 21): манну списала эта функция, а урон разносит сервер, и спрашивать каталог
    второй раз он не должен — иначе появилось бы второе место, знающее про заклинания.

    Внимание к порядку: геометрию (достаёт ли до цели) проверяет ВЫЗЫВАЮЩИЙ, ДО вызова.
    Здесь манна уже списывается, и отказ по дальности после списания означал бы плату
    за заклинание, которого не было.
    """
    info, refusal = can_cast(player, name)
    if refusal is not None:
        return refusal
    cost = CIRCLE_COST[info["circle"] - 1] if info["circle"] >= 1 else 0
    player["mana"] = player.get("mana", 0) - cost
    result = {"ok": True, "spell": info["name"], "circle": info["circle"],
              "cost": cost, "type": info["type"], "description": info["description"],
              "mana_left": player.get("mana", 0),
              "target": spell_target(info), "range": spell_range(info),
              "radius": spell_radius(info),
              "friendly_fire": spell_friendly_fire(info),
              "save_stat": spell_save_stat(info)}
    if info.get("damage"):
        total, dice = roll_damage(info["damage"], roller)
        result["damage"] = total
        result["damage_dice"] = dice
        result["damage_formula"] = info["damage"]
        result["damage_kind"] = info.get("damage_kind") or ""
    if info["effect"] == "shield":
        add_condition(player, "щит (+2 КД)", rounds=1)
        result["shield"] = True
    return result


# ---------------------------------------------------------------------------
# Бой: попадание и урон (шаг 3). Единый путь для обеих сторон.
#
# Инвариант «модель предлагает — код решает» здесь доведён до предела: модель НЕ видит
# ни КД, ни кубика, ни модификаторов. Она получает готовый факт («Аня попала, 7 урона»)
# ДО генерации прозы — иначе рассказчик написал бы «гоблин взмахом поранил Аню» там,
# где код уже посчитал промах. Это то же требование связности, что у mechanics_block.
# ---------------------------------------------------------------------------

# Боевые параметры врага на карте. У игрока их нет и быть не должно: его КД считается
# из карточки (armor_class), бонус атаки — из характеристик. У врага карточки нет вовсе,
# поэтому числа прописываются в юнит при постройке поля.
#
# Потолки живут ЗДЕСЬ, в одном месте, и применяются при чистке карты, а не только при
# постройке: иначе «гоблин с КД 25» пришёл бы в игру через правку сейва или через
# следующий источник параметров, и предел пришлось бы дублировать.
UNIT_HP_MAX = 999
UNIT_AC_MIN = 5
UNIT_AC_MAX = 17
UNIT_ATTACK_MIN = -5
UNIT_ATTACK_MAX = 7
# Пределы модификатора спасброска врага (этап 21). Тот же коридор, что у бонуса атаки,
# и по той же причине: одно место, где написан предел, и он применяется при чистке
# карты, а не только при постройке.
UNIT_SAVE_MIN = -3
UNIT_SAVE_MAX = 7
# Урон по умолчанию, если у врага формула не прописана: слабый удар, а не ноль. Ноль
# означал бы безвредного противника, и бой с ним нельзя проиграть.
UNIT_DEFAULT_DAMAGE = "1d4"
# Оружие игрока v1: одна формула на всех. Таблица оружия — отдельная задача, а до неё
# честнее одно видимое число, чем разные числа, выведенные из свободного текста сумки.
# Модификатор характеристики прибавляется к урону по правилам 5e (СИЛ в ближнем бою,
# ЛОВ в дальнем), бонус владения к урону НЕ идёт — он только к попаданию.
PLAYER_WEAPON_DAMAGE = "1d6"


def clean_unit_combat(unit):
    """Боевые поля юнита из сырого словаря. Возвращает только то, что законно.

    Отсутствующее поле не подставляется значением по умолчанию: «hp нет» и «hp равен
    нулю» — разные вещи, и юнит без hp (старый сейв, поле построено до шага 3) должен
    остаться без hp, а не оказаться мгновенно мёртвым.

    Здоровье собирается в локальных переменных и попадает в словарь ОДНИМ литералом,
    а не присваиванием по ключу: структурная проверка «единственный путь изменения hp»
    (stage9, блок Z) смотрит именно на присваивания по ключу, и обходить её здесь было бы
    ровно тем сортом исключения, из-за которого правило перестаёт быть правилом.
    """
    if not isinstance(unit, dict):
        return {}
    clean = {}
    for field, low, high in (("ac", UNIT_AC_MIN, UNIT_AC_MAX),
                             ("attack_bonus", UNIT_ATTACK_MIN, UNIT_ATTACK_MAX),
                             ("save", UNIT_SAVE_MIN, UNIT_SAVE_MAX)):
        value = unit.get(field)
        if isinstance(value, int) and not isinstance(value, bool):
            clean[field] = max(low, min(high, value))
    damage = unit.get("damage")
    if isinstance(damage, str) and roll_damage(damage, lambda n: 1)[1]:
        clean["damage"] = damage.strip()[:8]
    if "ranged" in unit:
        clean["ranged"] = bool(unit.get("ranged"))

    def _number(field, low, high):
        value = unit.get(field)
        if isinstance(value, int) and not isinstance(value, bool):
            return max(low, min(high, value))
        return None

    health = _number("hp", 0, UNIT_HP_MAX)
    top = _number("max_hp", 1, UNIT_HP_MAX)
    # hp без max_hp и наоборот: достраиваем второе тем же числом. Полумера здесь хуже
    # обоих полных вариантов — полоса здоровья на карте рисуется по отношению hp/max_hp.
    if health is not None and top is None:
        top = max(1, health)
    if top is not None and health is None:
        health = top
    if health is None:
        return clean
    return {**clean, "hp": min(health, top), "max_hp": top}


def is_enemy_unit(entity):
    """Это боец с карты, а не карточка игрока?

    Признак — прописанный КД. Одно место, где написано это различие, потому что от него
    зависят все три источника боевых чисел: КД, бонус атаки и урон. У игрока КД считается
    из карточки (armor_class) и в данных не лежит; у врага карточки нет вовсе, поэтому
    числа прописаны прямо в юните при постройке поля.
    """
    return isinstance(entity, dict) and isinstance(entity.get("ac"), int) \
        and not isinstance(entity.get("ac"), bool)


def unit_ac(entity):
    """КД цели: готовое число юнита сильнее вывода из карточки.

    Одна функция на обе стороны, потому что бросок попадания обязан быть один.
    """
    if is_enemy_unit(entity):
        return int(entity["ac"])
    return armor_class(entity)


def unit_attack_bonus(entity, ranged=False):
    """Бонус к броску попадания или None, если считать по карточке.

    None, а не ноль: ноль — это законный бонус (враг с attack_bonus 0), и подменять им
    «считай сам» значило бы лишить игроков модификатора характеристики.
    """
    if isinstance(entity, dict) and isinstance(entity.get("attack_bonus"), int) \
            and not isinstance(entity.get("attack_bonus"), bool):
        return int(entity["attack_bonus"])
    return None


def unit_damage_formula(entity):
    """Формула урона NdM. У врага своя, у игрока — оружие по умолчанию."""
    if isinstance(entity, dict) and isinstance(entity.get("damage"), str) \
            and entity["damage"].strip():
        return entity["damage"].strip()
    # Враг без формулы: слабый удар, а не безвредность — бой с безвредным
    # противником нельзя проиграть.
    return UNIT_DEFAULT_DAMAGE if is_enemy_unit(entity) else PLAYER_WEAPON_DAMAGE


def damage_bonus(entity, ranged=False):
    """Прибавка к урону. У врага её нет (всё уже в формуле), у игрока — модификатор.

    Бонус ВЛАДЕНИЯ к урону не идёт: в 5e он только к попаданию. Поэтому здесь
    ability_mod, а не rules.ability_bonus.
    """
    if not isinstance(entity, dict) or is_enemy_unit(entity):
        return 0
    return ability_mod(entity, "ЛОВ" if ranged else "СИЛ")


def unit_save_bonus(entity):
    """Модификатор спасброска существа или None — «считай по карточке».

    ОДНО число на все спасброски (решение пользователя, вариант Б: «одно число save
    в тирах и бестиарии»). Разводить спасброски по шести характеристикам значило бы
    просить у модели или выдумывать шесть чисел на каждого гоблина; книжные монстры
    почти всегда имеют один заметный спасбросок, и это число его и изображает.

    None, а не ноль, по той же причине, что в unit_attack_bonus: ноль — законный
    модификатор, и подменять им «считай по карточке» значило бы лишить игрока
    его Ловкости, когда площадь однажды полетит в отряд.
    """
    if isinstance(entity, dict):
        value = entity.get("save")
        if isinstance(value, int) and not isinstance(value, bool):
            return max(UNIT_SAVE_MIN, min(UNIT_SAVE_MAX, int(value)))
    return None


def spell_save_dc(player):
    """Порог спасброска против заклинаний ЭТОГО игрока: 8 + владение + характеристика.

    Заклинательную характеристику знает профиль класса (spell_stat: ИНТ у волшебника),
    поэтому берётся из карточки, а арифметика остаётся в rules — там же, где живут
    все прочие пороги.
    """
    if not isinstance(player, dict):
        return rules.SPELL_SAVE_BASE + rules.PROFICIENCY_BONUS
    stat = str(player.get("spell_stat") or "")
    if stat not in rules.STAT_CODES:
        stat = class_profile(player.get("class_name")).get("stat") or ""
    return rules.spell_save_dc(player, stat)


# ---------------------------------------------------------------------------
# Откуда берутся боевые числа врага (решение пользователя)
#
# Два источника, в строгом порядке: сначала БЕСТИАРИЙ, потом таблица тиров.
#
# «чтобы это применялось к монстрам которых нет в нашей базе сервера, если же мы добавим
# базу в сервер, то основа будет браться от туда» — поэтому bestiary_entry ищется первым
# по имени, и таблица тиров работает только для незнакомых существ. Бестиарий пока
# намеренно маленький: это заготовка с местом под пополнение существами из DnD, а не
# попытка перенести Monster Manual целиком.
#
# Модель в обоих случаях называет СЛОВО, а не числа: «(обычный, дальний)». Дизбаланс вроде
# «КД 25 у обычного гоблина» становится невозможен по построению, а не отлавливается
# проверкой; строка словами и в токенах дешевле четырёх чисел. Сырые числа с обрезкой в
# коридор дали бы то же самое, но с лишним шагом и с тяготением модели к круглому «КД 15»
# у всех подряд.
# ---------------------------------------------------------------------------

# Тиры угрозы. Ключ — слово, которое пишет модель. Числа масштабируются уровнем отряда L:
# hp = база + шаг×L. Взято как есть по решению пользователя («берем как есть, если не
# устроит исправим»), поэтому таблица стоит одним литералом — правится в одном месте.
#
# save — ОДИН модификатор спасброска на все виды (этап 21, вариант Б). Растёт вместе с
# угрозой, но медленно: разница между слабым и вожаком должна быть в здоровье и уроне,
# а не в том, что вожак перестаёт бояться Огненного шара.
ENEMY_TIERS = {
    "слабый": {"hp": 4, "hp_per_level": 1, "ac": 11, "attack": 2, "damage": "1d6",
               "save": 0},
    "обычный": {"hp": 8, "hp_per_level": 2, "ac": 13, "attack": 3, "damage": "1d8",
                "save": 1},
    "сильный": {"hp": 15, "hp_per_level": 3, "ac": 15, "attack": 5, "damage": "2d6",
                "save": 2},
    "вожак": {"hp": 25, "hp_per_level": 5, "ac": 16, "attack": 6, "damage": "2d8",
              "save": 3},
}
DEFAULT_TIER = "обычный"
# Синонимы тиров: модель называет угрозу своими словами, и «главарь» с «вожаком» —
# одно и то же существо. Неизвестное слово падает в «обычный», а не в отказ: враг,
# названный в прозе, должен встать на поле.
_TIER_SYNONYMS = {
    "слабый": ("слабый", "слабак", "мелкий", "рядовой", "прислужник", "мелочь",
               "хилый", "трус"),
    "обычный": ("обычный", "рядовой боец", "средний", "обыкновенный", "простой"),
    "сильный": ("сильный", "крепкий", "элитный", "элита", "ветеран", "мощный",
                "здоровяк", "тяжелый"),
    "вожак": ("вожак", "главарь", "лидер", "босс", "предводитель", "командир",
              "матриарх", "альфа"),
}
# Роли: чем враг бьёт. Дальность одним числом для всех (решение пользователя), разряды
# оружия добавятся позже одной строкой — на поле 15×15 разница между 8 и 12 клетками
# не играет, а лишний параметр пришлось бы просить у модели.
ROLE_MELEE = "ближний"
ROLE_RANGED = "дальний"
_ROLE_SYNONYMS = {
    ROLE_RANGED: ("дальний", "лучник", "стрелок", "арбалетчик", "метатель", "маг",
                  "колдун", "заклинатель", "шаман", "дальнобойный"),
    ROLE_MELEE: ("ближний", "рукопашный", "мечник", "воин", "боец", "громила",
                 "берсерк", "копейщик"),
}

# Бестиарий (заготовка, шаг 3). Существа DnD с книжными числами: если враг найден здесь,
# тир не применяется вовсе — база берётся отсюда, как решил пользователь. Уровень отряда
# книжные числа НЕ масштабирует: смысл бестиария в том, что гоблин всегда гоблин, и
# отряд девятого уровня должен чувствовать разницу между ним и огром.
#
# Поля те же, что у юнита на карте: hp, ac, attack (бонус попадания), damage, role, save.
# save — модификатор спасброска, взят как книжный модификатор Ловкости существа: гоблин
# ловок (+2) и уворачивается от огня, зомби неповоротлив (−2) и горит целиком. Одно число
# на все виды спасбросков — то же упрощение, что в таблице тиров.
# Пополняется свободно — это словарь, а не код.
BESTIARY = {
    "гоблин": {"hp": 7, "ac": 15, "attack": 4, "damage": "1d6+2", "role": ROLE_MELEE,
               "save": 2},
    "скелет": {"hp": 13, "ac": 13, "attack": 4, "damage": "1d6+2", "role": ROLE_MELEE,
               "save": 2},
    "зомби": {"hp": 22, "ac": 8, "attack": 3, "damage": "1d6+1", "role": ROLE_MELEE,
              "save": -2},
    "орк": {"hp": 15, "ac": 13, "attack": 5, "damage": "1d12+3", "role": ROLE_MELEE,
            "save": 1},
    "волк": {"hp": 11, "ac": 13, "attack": 4, "damage": "2d4+2", "role": ROLE_MELEE,
             "save": 2},
    "крыса": {"hp": 1, "ac": 10, "attack": 0, "damage": "1d4", "role": ROLE_MELEE,
              "save": 0},
    "бандит": {"hp": 11, "ac": 12, "attack": 3, "damage": "1d6+1", "role": ROLE_MELEE,
               "save": 1},
    "огр": {"hp": 59, "ac": 11, "attack": 6, "damage": "2d8+4", "role": ROLE_MELEE,
            "save": -1},
    "тролль": {"hp": 84, "ac": 15, "attack": 7, "damage": "2d6+4", "role": ROLE_MELEE,
               "save": 1},
    "гоблин-лучник": {"hp": 7, "ac": 15, "attack": 4, "damage": "1d6+2",
                      "role": ROLE_RANGED, "save": 2},
    "утопленник": {"hp": 22, "ac": 8, "attack": 3, "damage": "1d6+1",
                   "role": ROLE_MELEE, "save": -2},
}


def _match_word(text, table, default):
    """Слово из таблицы синонимов по свободному тексту. Неизвестное — default."""
    folded = _yo(str(text or "")).lower()
    if not folded.strip():
        return default
    for key, synonyms in table.items():
        for word in synonyms:
            if _yo(word) in folded:
                return key
    return default


def enemy_tier(text):
    """Тир угрозы по слову модели. Неизвестное слово — «обычный», а не отказ."""
    return _match_word(text, _TIER_SYNONYMS, DEFAULT_TIER)


def enemy_role(text):
    """Роль (ближний/дальний) по слову модели. По умолчанию ближний бой."""
    return _match_word(text, _ROLE_SYNONYMS, ROLE_MELEE)


def bestiary_entry(name):
    """Существо из бестиария по имени или None.

    Имя приходит от модели со всем, что она к нему приписала: «Гоблин-лучник 2»,
    «скелет-стражник». Поэтому ищется ВХОЖДЕНИЕ ключа, и более длинные ключи проверяются
    первыми — иначе «гоблин-лучник» нашёлся бы как «гоблин» и потерял дальний бой.
    Номер в имени («Гоблин 2») не мешает: цифры в ключах не участвуют.
    """
    folded = _yo(str(name or "")).lower()
    if not folded.strip():
        return None
    for key in sorted(BESTIARY, key=len, reverse=True):
        if _yo(key) in folded:
            return {**BESTIARY[key], "name": key}
    return None


def enemy_stats(name, tier=None, role=None, level=1):
    """Боевые числа врага: бестиарий, иначе таблица тиров. Возвращает поля юнита.

    {"hp", "max_hp", "ac", "attack_bonus", "damage", "ranged", "source"}. source —
    «bestiary» или тир словом; уходит хосту в журнал, чтобы было видно, откуда числа,
    когда бой покажется слишком лёгким или слишком злым.

    Роль (ближний/дальний) слушается ВСЕГДА, даже для книжного существа: «Гоблин с луком»
    и «Гоблин с дубиной» — одно существо с разным оружием, и решать это модели уместно.
    Остальные числа книжного существа уровнем отряда не масштабируются: гоблин всегда
    гоблин, иначе бестиарий терял бы смысл.

    Потолки (UNIT_AC_MAX, UNIT_ATTACK_MAX) накладывает clean_unit_combat — один предел
    на все источники, включая правку сейва руками.
    """
    level = max(1, int(level or 1))
    known = bestiary_entry(name)
    if known:
        stats = {"hp": known["hp"], "ac": known["ac"],
                 "attack_bonus": known["attack"], "damage": known["damage"],
                 "save": known.get("save", 0),
                 "ranged": (enemy_role(role) if role else known["role"]) == ROLE_RANGED,
                 "source": "bestiary"}
    else:
        key = enemy_tier(tier)
        row = ENEMY_TIERS[key]
        stats = {"hp": row["hp"] + row["hp_per_level"] * level, "ac": row["ac"],
                 "attack_bonus": row["attack"], "damage": row["damage"],
                 "save": row.get("save", 0),
                 "ranged": enemy_role(role) == ROLE_RANGED, "source": key}
    return clean_unit_combat({**stats, "max_hp": stats["hp"]}) | {"source": stats["source"]}


# ---------------------------------------------------------------------------
# Тактические намерения врагов (этап 20). Модель называет, ЗАЧЕМ противник идёт в клетку,
# закрытым словом — и это ключ ко всему разделению обязанностей.
#
# Свободная формулировка не годится: она стала бы вторым рассказом об одном событии,
# и проверить её нечем — ровно та болезнь, из-за которой проза расходилась с механикой.
# Закрытый список работает как тиры врагов: слово от модели, смысл в коде. И главное,
# он ПРОВЕРЯЕМ: «отступает» с шагом навстречу игроку — противоречие, которое код видит
# и правит по факту движения, а не просит не допускать.
INTENT_CLOSE = "сближается"
INTENT_ATTACK = "атакует"
INTENT_RETREAT = "отступает"
INTENT_COVER = "в укрытие"
INTENT_FLANK = "обходит"
INTENT_HOLD = "держит дистанцию"
INTENT_FINISH = "добивает"
INTENT_CALL = "зовёт подмогу"
INTENT_WAIT = "ждёт"
DEFAULT_INTENT = INTENT_WAIT
# Синонимы: модель говорит своими словами, а «бежит» и «отступает» — одно намерение.
# Порядок проверки — порядок словаря, поэтому длинные и однозначные слова стоят раньше.
_INTENT_SYNONYMS = {
    INTENT_FINISH: ("добивает", "добить", "дожимает", "заканчивает раненого"),
    INTENT_COVER: ("в укрытие", "укрытие", "прячется", "за стену", "за колонну",
                   "укрывается", "спрятаться"),
    INTENT_FLANK: ("обходит", "обход", "фланг", "во фланг", "с тыла", "за спину",
                   "окружает"),
    INTENT_HOLD: ("держит дистанцию", "дистанцию", "издалека", "стреляет",
                  "не подпускает", "на расстоянии"),
    INTENT_RETREAT: ("отступает", "отход", "отходит", "назад", "бежит", "убегает",
                     "спасается", "выходит из боя"),
    INTENT_CLOSE: ("сближается", "сближение", "подходит", "наступает", "бросается",
                   "идёт на", "атакует в движении", "рвётся"),
    INTENT_ATTACK: ("атакует", "нападает", "бьёт", "рубит", "стреляет в упор",
                    "удар"),
    INTENT_CALL: ("зовёт подмогу", "зовёт", "подмогу", "трубит", "кричит",
                  "поднимает тревогу"),
    INTENT_WAIT: ("ждёт", "стоит", "на месте", "выжидает", "не двигается"),
}
# Настроение: с каким лицом враг это делает. Нужно против расхождения, на которое прямо
# указал пользователь: тактический отход не должен описываться как паническое бегство.
MOOD_CALM = "спокоен"
MOOD_ANGRY = "зол"
MOOD_WARY = "осторожен"
MOOD_AFRAID = "напуган"
MOOD_DESPERATE = "в отчаянии"
MOOD_CONFIDENT = "уверен"
DEFAULT_MOOD = MOOD_CALM
_MOOD_SYNONYMS = {
    MOOD_DESPERATE: ("в отчаянии", "отчаян", "обречён", "терять нечего"),
    MOOD_AFRAID: ("напуган", "страх", "боится", "в панике", "паника", "трусит"),
    MOOD_WARY: ("осторожен", "осторожно", "настороже", "опасается", "сторожк"),
    MOOD_CONFIDENT: ("уверен", "нагл", "самоуверен", "торжеству", "предвкуша"),
    MOOD_ANGRY: ("зол", "ярост", "взбешён", "рычит", "в бешенстве", "разъярён"),
    MOOD_CALM: ("спокоен", "спокойно", "холодно", "ровно", "невозмутим"),
}


def enemy_intent(text):
    """Намерение врага по слову модели. Неизвестное — «ждёт», а не отказ.

    Безопасное значение выбрано намеренно: «ждёт» ничего не обещает прозе. Если бы
    неизвестное слово падало в «атакует», модель молчанием получала бы атаку, которой
    не заявляла, — то есть код сочинял бы событие.
    """
    return _match_word(text, _INTENT_SYNONYMS, DEFAULT_INTENT)


def enemy_mood(text):
    """Настроение врага по слову модели. Неизвестное — «спокоен»."""
    return _match_word(text, _MOOD_SYNONYMS, DEFAULT_MOOD)


# Намерения, которые означают ОТДАЛЕНИЕ от врага. Ими проверяется, не разошлось ли слово
# с движением: «отступает» ближе к игроку — противоречие.
AWAY_INTENTS = (INTENT_RETREAT, INTENT_COVER, INTENT_HOLD)
# Намерения, которые означают ПРИБЛИЖЕНИЕ.
TOWARD_INTENTS = (INTENT_CLOSE, INTENT_ATTACK, INTENT_FINISH)


def verify_intent(intent, before, after, targets):
    """Согласует намерение с фактическим шагом. Возвращает слово, которое пойдёт в прозу.

    Здесь весь смысл закрытого словаря. Пользователь описал болезнь прямо: «враг
    тактически отступил, а нейросеть такая: враг в панике убегает от тебя». Раньше
    поймать это было нечем — намерение жило только в прозе. Теперь намерение приходит
    словом, шаг приходит координатами, и код СВЕРЯЕТ их: если слово говорит «отступает»,
    а фигурка встала ближе к ближайшему игроку, врёт слово, потому что фигурку двигает код.

    Правится, а не отбрасывается: враг всё равно куда-то пошёл, и рассказать об этом
    надо верно. Приближение с «отступает» становится «сближается», отдаление с
    «атакует» — «отступает». Стоял на месте — намерение остаётся любым: «держит
    дистанцию» и «ждёт» на месте законны, как и «атакует» с текущей клетки.
    """
    if not targets or not before or not after:
        return intent
    was = min(cell_distance(before, spot) for spot in targets)
    now = min(cell_distance(after, spot) for spot in targets)
    if now < was and intent in AWAY_INTENTS:
        return INTENT_CLOSE
    if now > was and intent in TOWARD_INTENTS:
        return INTENT_RETREAT
    return intent


def party_level(players, names=None):
    """Уровень отряда для масштаба тиров: НАИБОЛЬШИЙ уровень среди бойцов.

    Наибольший, а не средний: смысл масштаба в том, чтобы бой не был тривиальным для
    сильнейшего, а средний уровень в смешанном отряде занижал бы врагов ровно там, где
    сильный персонаж и так решает бой один.
    """
    if not isinstance(players, dict):
        return 1
    levels = [max(1, int(player.get("level") or 1))
              for name, player in players.items()
              if isinstance(player, dict) and (names is None or name in names)]
    return max(levels) if levels else 1


def enemy_units(battle):
    """Живые противники на поле: словарь имя → юнит. Мёртвых здесь нет по построению.

    Живые, а не «все»: убитый враг снимается с поля тем же вызовом, который свёл его hp
    к нулю (apply_unit_hp), поэтому присутствие на карте И ЕСТЬ жизнь. Отдельного поля
    «мёртв» намеренно нет — иначе труп остался бы препятствием, а два признака смерти
    однажды разъехались бы.

    Признак противника — НЕ отсутствие is_player, а именно `is_player is False`
    вместе с проверкой словаря: битый сейв с юнитом-строкой не должен считаться врагом
    и держать бой открытым вечно.
    """
    units = (battle or {}).get("units") if isinstance(battle, dict) else None
    if not isinstance(units, dict):
        return {}
    return {name: unit for name, unit in units.items()
            if isinstance(unit, dict) and not unit.get("is_player")}


def battle_over(battle):
    """Бой кончился по факту: поле построено, а живых противников на нём не осталось.

    Это ответ на вопрос «кто решает конец боя». До этапа 20 решала МОДЕЛЬ: сервер ждал
    метки ТИП: покой, и пока рассказчик её не написал, бой продолжался с пустым полем —
    а если он писал её раньше времени, бой обрывался при трёх живых гоблинах. Оба исхода
    — та же болезнь, от которой лечится вся боевая база: числа и факты ведёт код, слова
    остаются модели.

    Требование `ready` обязательно. Поле строится отдельным запросом, и между активацией
    боя и приходом блока КАРТА врагов на карте нет вовсе — без этой проверки бой
    заканчивался бы в тот же миг, когда начался.
    """
    if not isinstance(battle, dict):
        return False
    if not (battle.get("active") and battle.get("ready")):
        return False
    return not enemy_units(battle)


def unit_wound_word(unit):
    """Состояние врага СЛОВОМ по доле оставшегося здоровья. Пустая строка — «цел».

    Слово, а не число, потому что число модели знать незачем: она не считает урон и не
    должна ссылаться на hp в прозе. А слово нужно против того же лудонарративного
    диссонанса, из-за которого броски уходят в промпт ДО генерации: без него рассказчик
    описывает «бодрый натиск» существа, в котором осталась единица здоровья.

    Порогов три, а не пять: чем мельче шкала, тем чаще модель начнёт пересказывать её
    вместо описания сцены.
    """
    if not isinstance(unit, dict):
        return ""
    health, top = unit.get("hp"), unit.get("max_hp")
    if not isinstance(health, int) or isinstance(health, bool) or health <= 0:
        return ""
    if not isinstance(top, int) or isinstance(top, bool) or top <= 0:
        return ""
    share = health / top
    if share >= 0.99:
        return ""
    if share >= 0.5:
        return "ранен"
    if share >= 0.25:
        return "тяжело ранен"
    return "едва держится"


def apply_unit_hp(battle, name, delta):
    """ЕДИНСТВЕННЫЙ путь изменения здоровья врага на карте. Разложенный результат.

    У врагов нет карточки, спасбросков и состояния «при смерти»: ноль здоровья — это
    смерть сразу, и фигурка снимается с поля тем же вызовом. Так и должно быть — три
    раунда агонии существуют ради того, чтобы отряд успел спасти товарища, а спасать
    гоблина никто не станет.

    Снятие с поля живёт здесь, а не в сервере, ровно по той же причине, по которой
    apply_hp держит машину состояний: иначе «убит» и «исчез с карты» разъехались бы,
    и мёртвый враг остался бы стоять препятствием.
    """
    units = (battle or {}).get("units") if isinstance(battle, dict) else None
    unit = units.get(name) if isinstance(units, dict) else None
    if not isinstance(unit, dict):
        return {"ok": False, "reason": "no_unit"}
    if unit.get("is_player"):
        # Игрок на карте — это карточка; ЕГО здоровье меняет только apply_hp.
        return {"ok": False, "reason": "is_player"}
    if not isinstance(unit.get("hp"), int) or isinstance(unit.get("hp"), bool):
        return {"ok": False, "reason": "no_hp"}
    if isinstance(delta, bool) or not isinstance(delta, int) or not delta:
        return {"ok": False, "reason": "no_change"}
    was = int(unit["hp"])
    top = int(unit.get("max_hp") or was or 1)
    now = max(0, min(top, was + delta))
    combat = clean_unit_combat({**unit, "hp": now, "max_hp": top})
    unit.update(combat)
    result = {"ok": True, "name": name, "delta": delta, "was": was, "hp": now,
              "max_hp": top, "dead": now <= 0}
    if now <= 0:
        units.pop(name, None)
    return result


def resolve_attack(attacker, defender, ranged=False, rng=None, roller=None):
    """Атака: бросок попадания, затем урон. Один путь для игрока и для врага.

    Возвращает разложенный результат: {"ok", "attack": {…}, "damage", "damage_dice",
    "damage_bonus", "formula"}. Здоровье НЕ применяет — цель может быть карточкой
    (apply_hp) или юнитом на карте (apply_unit_hp), и выбор делает вызывающий, потому
    что только он знает, кого бьют.

    Крит удваивает КУБИКИ, а не итог: модификатор прибавляется один раз, как в 5e.
    Промах даёт нулевой урон, а не отсутствие поля: рассказчику нужен факт «промахнулся»,
    и ноль читается однозначнее, чем None.

    Дальность и прямая видимость сюда НЕ входят: это свойства ПОЛЯ, а не броска, и
    проверять их обязан вызывающий до обращения сюда (шаг 3). reach в отчёте броска
    лежит подсказкой — сколько клеток достаёт эта атака.
    """
    ac = unit_ac(defender)
    attack = rules.attack_check(attacker, ac, ranged=ranged, rng=rng,
                               bonus=unit_attack_bonus(attacker, ranged))
    formula = unit_damage_formula(attacker)
    result = {"ok": attack["ok"], "attack": attack, "formula": formula,
              "damage": 0, "damage_dice": [], "damage_bonus": 0}
    if not attack["ok"]:
        return result
    total, dice = roll_damage(formula, roller)
    if attack["crit_success"]:
        for _ in range(rules.CRIT_DICE_MULTIPLIER - 1):
            extra, extra_dice = roll_damage(formula, roller)
            total += extra
            dice += extra_dice
    bonus = damage_bonus(attacker, ranged)
    # Урон не может лечить: сумма кубиков с отрицательным модификатором остаётся
    # минимум единицей, как в 5e.
    result["damage"] = max(1, total + bonus)
    result["damage_dice"] = dice
    result["damage_bonus"] = bonus
    return result


# Классы (этап 17). Профиль — всё, что код знает о классе: алиас ресурса в клиенте,
# профильная характеристика для пула манны, база HP за уровень, стартовые заклинания.
# Нераспознанный свободный текст класса даёт нейтральный профиль по умолчанию.
# extra_actions — надбавка к действию за раунд СВЕРХ базового одного. Сейчас у всех
# ноль; поле стоит здесь как шов под прокачку воина («потом действий может быть
# больше чем 1, будет зависеть от прокачки»), чтобы прибавка считалась в одном месте.
CLASS_PROFILES = {
    "волшебник": {"alias": "манна", "stat": "ИНТ", "hp_per_level": 4,
                  "spells": ("Свет", "Мистический снаряд", "Щит"),
                  "extra_actions": 0},
    "воин": {"alias": "выносливость", "stat": "ТЕЛ", "hp_per_level": 6, "spells": (),
             "extra_actions": 0},
}
DEFAULT_PROFILE = {"alias": "манна", "stat": "ТЕЛ", "hp_per_level": 6, "spells": (),
                   "extra_actions": 0}
# Синонимы классов: «колдун» играет как волшебник (заклинатель ИНТ).
_CLASS_SYNONYMS = {
    "волшебник": ("маг", "колдун", "чародей", "волшебни"),
    "воин": ("воин", "рыцарь", "боец", "варвар"),
}


def class_profile(class_name):
    """Профиль класса по свободному тексту карточки.

    Лестница признания: точное слово, вхождение синонима или имени класса в текст
    («Колдун тьмы» — волшебник). Нераспознанный класс — нейтральный профиль:
    алиас «манна», ТЕЛ, без заклинаний.
    """
    text = _yo(str(class_name or ""))
    if not text.strip():
        return dict(DEFAULT_PROFILE)
    for name, profile in CLASS_PROFILES.items():
        if _yo(name) in text or name in text:
            return {**profile, "name": name}
    for name, synonyms in _CLASS_SYNONYMS.items():
        if any(syn in text for syn in (_yo(s) for s in synonyms)):
            return {**CLASS_PROFILES[name], "name": name}
    return dict(DEFAULT_PROFILE)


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
#
# STABLE больше НЕ СУЩЕСТВУЕТ. Он был единственным состоянием «жив, но не играет», и
# на живой партии именно оно всё и остановило: три успешных спасброска прекращали броски,
# но оставляли персонажа на нуле ХП без сознания — а поднять его было нечем, кроме /hp
# от хоста. Оба игрока так и пролежали до конца сессии, четыре раунда ушли в пустые сцены.
# Теперь стабилизация — это подъём на 1 ХП, то есть исход, а не новое ожидание.
ALIVE = "alive"
DYING = "dying"
DEAD = "dead"
# Причины отказа изменить здоровье. Как и у предметов — коды, фразы живут в server.py.
HP_DEAD = "hp_dead"
HP_TOO_BIG = "hp_too_big"
HP_NO_CHANGE = "hp_no_change"
HP_NOT_DYING = "hp_not_dying"
# На сколько поднимается стабилизированный. Единица, как в 5e при лечении с нуля:
# персонаж возвращается в игру, но остаётся на грани, и следующий удар снова его уложит.
STABILIZE_HP = 1


def state_of(player):
    """Состояние по правилам 5e: жив, при смерти, мёртв.

    Считается из полей, а не хранится отдельным полем. Отдельное поле пришлось бы
    держать в согласии с hp при каждом изменении, и первое же расхождение («dead, но
    hp 7») было бы неотличимо от нормы. Здесь противоречие невозможно по построению.
    """
    if not isinstance(player, dict):
        return ALIVE
    if player.get("dead"):
        return DEAD
    return ALIVE if int(player.get("hp") or 0) > 0 else DYING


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
    player["dead"] = False


def _result(player, delta=0, reason="", was=0, was_state=ALIVE, **extra):
    """Единая форма ответа всех функций здоровья.

    И готовые числа, и состояние до/после: server.py по этому собирает и фразу игроку,
    и структуру для интерфейса, ничего не досчитывая. Досчитывать было бы вторым местом,
    где живут правила.
    """
    answer = {"ok": not reason, "reason": reason, "delta": delta,
              "was": was, "hp": int(player.get("hp") or 0),
              "max_hp": effective_max_hp(player),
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
    max_hp = effective_max_hp(player)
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
        # и умирающего.
        _reset_death(player)
        player["hp"] = min(max_hp, (was if was > 0 else 0) + delta)
        return _result(player, delta=delta, was=was, was_state=was_state)

    if was > 0:
        player["hp"] = max(0, was + delta)
        if player["hp"] == 0:
            # Упал в первый раз: счётчики с нуля, спасброски начнутся со следующего раунда.
            _reset_death(player)
        return _result(player, delta=delta, was=was, was_state=was_state)

    # Урон по тому, кто уже на нуле — автоматический провал спасброска.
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


def apply_death_save(player, roll, dc=None):
    """Применяет УЖЕ брошенный спасбросок. Кубик кидает rules, состояние меняет этот модуль.

    Разделение нужно для тестов: машину состояний надо проверять на дословных числах
    (20, 1, 10, 9), а не на том, что выдал генератор.

    dc — порог сложности. None значит каноничную десятку. Порог живёт здесь, а не только
    в rules.death_save, потому что решение о судьбе броска принимает ЭТА функция: иначе
    на низкой сложности check говорил бы «успех», а счётчик всё равно считал бы провал.
    """
    if not isinstance(player, dict):
        return _result({}, reason=HP_NOT_DYING)
    was, was_state = int(player.get("hp") or 0), state_of(player)
    if was_state != DYING:
        # Спасброск кидает только умирающий: живому и мёртвому кидать нечего.
        return _result(player, reason=HP_NOT_DYING, was=was, was_state=was_state)
    try:
        roll = int(roll)
    except (TypeError, ValueError):
        return _result(player, reason=HP_NOT_DYING, was=was, was_state=was_state)
    threshold = int(dc or rules.DEATH_SAVE_DC)

    if roll == rules.CRIT_SUCCESS:
        # Натуральная 20 — не просто успех: персонаж приходит в себя немедленно.
        return _raise_from_dying(player, was, was_state, roll=roll, dc=threshold)
    if roll == rules.CRIT_FAIL:
        return _record_death_failure(player, count=2, was=was, was_state=was_state,
                                     roll=roll, dc=threshold)
    if roll >= threshold:
        player["death_successes"] = min(rules.DEATH_SAVES_NEEDED,
                                        int(player.get("death_successes") or 0) + 1)
        if player["death_successes"] >= rules.DEATH_SAVES_NEEDED:
            return _raise_from_dying(player, was, was_state, roll=roll, dc=threshold)
        return _result(player, was=was, was_state=was_state, roll=roll, dc=threshold)
    return _record_death_failure(player, was=was, was_state=was_state, roll=roll,
                                 dc=threshold)


def _raise_from_dying(player, was, was_state, **extra):
    """Поднимает умирающего на STABILIZE_HP. Единственный путь наружу из «при смерти».

    Одна функция на три повода (три успеха, натуральная 20, удачный /aid) именно потому,
    что исход у них теперь одинаковый: три места с «hp = 1» разъехались бы при первой же
    правке правила, а расхождение было бы неотличимо от нормы.
    """
    _reset_death(player)
    player["hp"] = min(max(1, int(player.get("max_hp") or 1)), STABILIZE_HP)
    return _result(player, delta=player["hp"] - was, was=was, was_state=was_state, **extra)


def stabilize(player):
    """Успешная помощь товарища: /aid с прошедшим броском.

    Поднимает умирающего на STABILIZE_HP и НЕ трогает никого другого. Проверка состояния
    здесь, а не в server.py, по той же причине, что и всё остальное: правило должно жить
    в одном месте, иначе появится второй путь из состояния «при смерти».
    """
    if not isinstance(player, dict):
        return _result({}, reason=HP_NOT_DYING)
    was, was_state = int(player.get("hp") or 0), state_of(player)
    if was_state != DYING:
        return _result(player, reason=HP_NOT_DYING, was=was, was_state=was_state)
    return _raise_from_dying(player, was, was_state)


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
    max_hp = effective_max_hp(player)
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

    Речь про машину смерти, а не про навязанные эффекты: последние живут в поле conditions
    и печатаются conditions_line. Два разных смысла в одном имени — наследство этапа 9,
    и разводить их обратно дороже, чем терпеть похожие названия.
    """
    state = state_of(player)
    if state == DEAD:
        return "мёртв"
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


def clean_battle_log(rounds):
    """Лог боя: список раундов, каждый — {"round": N, "lines": [строки]}.

    Чистится так же строго, как остальное состояние: битый сейв не должен ни ронять
    сервер, ни раздувать промпт. Вытесняется САМОЕ СТАРОЕ — свежие раунды нужнее и
    тактику (что игрок делал только что), и рассказчику (о чём писать сейчас).

    Пустой раунд не хранится: строка «в этом раунде ничего не произошло» стоила бы
    токенов и не сообщала бы ничего.
    """
    if not isinstance(rounds, list):
        return []
    clean = []
    for entry in rounds:
        if not isinstance(entry, dict):
            continue
        number = entry.get("round")
        if not isinstance(number, int) or isinstance(number, bool) or number < 1:
            continue
        lines = [" ".join(text.split())[:BATTLE_LOG_CHARS]
                 for text in (entry.get("lines") if isinstance(entry.get("lines"), list) else [])
                 if isinstance(text, str) and text.strip()]
        if not lines:
            continue
        clean.append({"round": number, "lines": lines[:BATTLE_LOG_LINES]})
    return clean[-BATTLE_LOG_ROUNDS:]


def log_battle_line(state, round_number, text, replace_prefix=None):
    """Дописывает строку в лог текущего раунда боя. Единственный путь пополнения.

    Строки те же, что уходят игрокам в чат, и это не экономия усилий, а тот же принцип,
    по которому mechanics живёт готовыми фразами: одна формулировка на чат, на память
    тактика и на прозу рассказчика. Разойтись трём описаниям одного удара просто негде,
    когда описание одно.

    Раунды не заводятся заранее: строка приходит — раунд появляется. Иначе лог полнился
    бы пустыми раундами мирных сцен.

    replace_prefix — заменить строку текущего раунда, начинающуюся так же. Нужно ровно
    для перемещения игрока: клетку он примеряет сколько угодно раз, пока не заявил
    действие, и десять кликов дали бы десять строк «перешёл» об одном шаге. Заменяется
    ТОЛЬКО в текущем раунде: прошлые раунды — уже история, править её нельзя.
    """
    if not isinstance(state, dict) or not isinstance(round_number, int):
        return
    text = " ".join(str(text or "").split())
    if not text:
        return
    log = state.get("battle_log")
    if not isinstance(log, list):
        log = []
        state["battle_log"] = log
    if log and log[-1].get("round") == round_number:
        lines = log[-1].setdefault("lines", [])
        if replace_prefix:
            for index, existing in enumerate(lines):
                if existing.startswith(replace_prefix):
                    lines[index] = text
                    state["battle_log"] = clean_battle_log(log)
                    return
        lines.append(text)
    else:
        log.append({"round": round_number, "lines": [text]})
    state["battle_log"] = clean_battle_log(log)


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

    Старый сейв новых полей не содержит вовсе — их достраивает общий цикл по
    PLAYER_DEFAULTS, и достраивает нулями, то есть «жив». Это верно: до этапа 9 нуля
    ХП без смерти не существовало, а персонаж на нуле в старом сейве был просто без
    сознания без всякой механики.

    Здесь чинится другое — ПРОТИВОРЕЧИЯ. Счётчик провалов 5 из 3 или dead при 7 ХП
    не должны быть неотличимы от нормы: state_of по ним посчитает состояние, которого
    не бывает.

    Правило простое: hp > 0 значит жив, и никакой машины смерти при нём нет. Оно же
    делает /hp хоста бесплатно корректным — поднял руками, и все счётчики ушли.
    Обратное правило (мёртвый лежит на нуле) тоже применяется: dead при 7 ХП значит,
    что кто-то правил сейв руками, и живучесть тут важнее буквы файла — доверяем ХП.

    МИГРАЦИЯ стабилизированных: поле stable из схемы убрано, и персонаж, лежавший на нуле
    со признаком «стабилизирован», поднимается на STABILIZE_HP. Это ровно тот случай,
    который сломал живую партию: в сейве два таких персонажа, и после загрузки они обязаны
    оказаться в игре, а не в состоянии, которого больше не существует. Выбор в пользу
    подъёма, а не «пусть кидают спасброски заново»: свои три успеха они уже отыграли.
    """
    player["max_hp"] = max(1, player["max_hp"])
    player["hp"] = max(0, min(player["max_hp"], player["hp"]))
    for field in ("death_successes", "death_failures"):
        value = player.get(field)
        player[field] = value if isinstance(value, int) and not isinstance(value, bool) else 0
    player["death_successes"] = max(0, min(rules.DEATH_SAVES_NEEDED, player["death_successes"]))
    player["death_failures"] = max(0, min(rules.DEATH_FAILS_NEEDED, player["death_failures"]))
    player["dead"] = bool(player.get("dead"))
    # Поле старой схемы. Забираем ЗНАЧЕНИЕ и убираем сам ключ: иначе он остался бы в сейве
    # навсегда и следующая загрузка снова поднимала бы персонажа, которого уже уложили.
    was_stable = bool(player.pop("stable", False))
    if player["hp"] > 0:
        _reset_death(player)
        return
    if player["dead"]:
        # Мёртвый не кидает спасбросков: чистим, чтобы condition_line не сообщал
        # про провалы того, кто уже умер.
        player["death_successes"] = 0
        player["death_failures"] = rules.DEATH_FAILS_NEEDED
        return
    if player["death_failures"] >= rules.DEATH_FAILS_NEEDED:
        # Три провала без признака смерти — считаем по счётчику.
        player["dead"] = True
        player["death_successes"] = 0
        return
    if was_stable or player["death_successes"] >= rules.DEATH_SAVES_NEEDED:
        # Стабилизация теперь означает подъём, поэтому и старый признак, и добитый до трёх
        # счётчик успехов дают один результат: персонаж в игре на STABILIZE_HP.
        _reset_death(player)
        player["hp"] = min(player["max_hp"], STABILIZE_HP)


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
        # Миграция снаряжения ДО цикла дефолтов, и именно по ОТСУТСТВИЮ ключа: после
        # дефолтов пустой список неотличим от «предметы потрачены», а выделять их заново
        # значило бы выдавать верёвку при каждой загрузке. Ключ появился в сейве —
        # миграция сделана навсегда.
        if "gear" not in player:
            player["gear"] = starter_gear()
        # Признак «сейв не знал про манну» снимаем ДО цикла дефолтов: он допишет
        # mana_max нулём, и после него отсутствие ключа неотличимо от истраченного
        # пула. Та же логика, что у снаряжения выше, и по той же причине.
        mana_unknown = "mana_max" not in player
        for field, fallback in PLAYER_DEFAULTS.items():
            if not isinstance(player.get(field), type(fallback)):
                # conditions пропускаем: старый сейв держит там СТРОКУ, и общая проверка
                # типов выбросила бы залипший эффект вместо того, чтобы его перенести.
                # Формат чинит clean_conditions ниже — он строку и понимает.
                if field == "conditions" and isinstance(player.get(field), str):
                    continue
                player[field] = _copy_default(fallback)
        for field, limit in PLAYER_TEXT_LIMITS.items():
            player[field] = player[field].strip()[:limit]
        # Золото: единственный путь — clean_gold, как apply_hp для здоровья.
        player["gold"] = clean_gold(player.get("gold"))
        # Уровень/опыт: мусор откатывает к первому уровню и нулю.
        level = player.get("level")
        player["level"] = level if isinstance(level, int) and not isinstance(level, bool) \
            and 1 <= level <= MAX_LEVEL else 1
        player["xp"] = clean_gold(player.get("xp"))
        # Манна: текущая не выше пула уровня; профиль класса пересчитывается из текста
        # карточки при каждой загрузке. Сейв, который про манну не знал вовсе (нет
        # ключа mana_max), заливается доверху: это миграция, а не восстановление
        # истраченного — иначе старые персонажи навсегда остались бы с нулём.
        fresh = mana_unknown
        player["mana"] = clean_mana(player.get("mana"))
        sync_derived(player, refill=fresh)
        player.setdefault("spells", [])
        player["conditions"] = clean_conditions(player.get("conditions"))
        # clean_inventory всегда возвращает НОВЫЙ список: даже если сейв или чужой код
        # отдали двум игрокам один и тот же объект, после загрузки сумки разъедутся.
        player["inventory"] = clean_inventory(player["inventory"])
        # Характеристики чистятся всё-или-ничего, поэтому частичный или мусорный набор
        # превращается в пустой — «не разложено», и окно предложит бросок заново.
        # _copy_default выше обязан отдать СВОЙ словарь каждому игроку, иначе правка
        # характеристик одного персонажа меняла бы всех.
        player["stats"] = clean_stats(player.get("stats"))
        player["stat_offer"] = clean_offer(player.get("stat_offer"))
        player["main_stats"] = clean_main_stats(player.get("main_stats"))
        if player["stats"]:
            # Запертый набор не живёт рядом с предложением на раскладку: это противоречие,
            # которое зовёт к перебросу уже сохранённого. Чинится стиранием предложения.
            player["stat_offer"] = []
        # Здоровье и машина смерти чинятся в одном месте: зажим hp живёт там же, где
        # согласование признаков, иначе «единственный путь в поле hp» был бы на словах.
        _normalize_death(player)
    state["history"] = [item for item in state["history"] if isinstance(item, dict)][-HISTORY_LIMIT:]
    for turn in state["history"]:
        normalize_turn(turn)
    # Тактическая карта: если нет или битая — создаём пустую.
    raw_battle = state.get("battle")
    state["battle"] = clean_battle(raw_battle)
    state["scene_type"] = correct_scene_type(state.get("scene_type")) or DEFAULT_SCENE_TYPE
    state["place"] = clean_place(state.get("place"))
    # Текущее место сцены (МЕСТО-маркер). Фундамент торговцев, памяти мест и дорог.
    state["place"] = clean_place(state.get("place"))
    # Сложность — слово из таблицы правил. Мусор и чужие слова откатывают к средней:
    # играть с неизвестным порогом хуже, чем с дефолтным.
    word = str(state.get("difficulty") or "").strip().lower().replace("ё", "е")
    state["difficulty"] = word if word in rules.DIFFICULTIES else rules.DEFAULT_DIFFICULTY
    # options из схемы убраны вместе с блоком ДЕЙСТВИЯ. Старый сейв держит там список —
    # он просто выпадает при следующем сохранении, терять там нечего: варианты действий
    # переписывались каждый раунд и смысла вне текущей сцены не имели.
    state.pop("options", None)
    state["mechanics"] = clean_mechanics(state.get("mechanics"))
    # Лог боя (этап 20): память о схватке. В сейве живёт затем, чтобы перезапуск сервера
    # посреди боя не отнимал у противников память о том, что игрок делал в прошлых раундах.
    state["battle_log"] = clean_battle_log(state.get("battle_log"))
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
