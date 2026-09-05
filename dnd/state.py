import heapq
import json
import os
import random
import re

try:
    import diag
except ImportError:
    # Журнал необязателен: без него сейв ведёт себя как до этапа 33.
    class _NoDiag:
        debug = info = warn = error = staticmethod(lambda *a: None)
        count = staticmethod(lambda *a, **k: None)
    diag = _NoDiag()

try:
    from . import config
    from . import rules
    from . import money
    from . import text as words
    from .content import items as catalog
    from .world import hexmap, naming, places
except ImportError:
    import config
    import rules
    import money
    import text as words
    from content import items as catalog
    from world import hexmap, naming, places

# ---------------------------------------------------------------------------
# ФАСАД ПЕРЕНЕСЁННЫХ МЕХАНИК (этапы 35-36). Карта края и память мест живут в dnd/world,
# каталог предметов — в dnd/content/items.py, номиналы монет — в dnd/money.py, слой
# русского слова — в dnd/text.py. Имена остаются видны здесь, потому что state —
# единственная дверь к состоянию для сервера, промпта и тестов: переписать все места,
# где к ним обращаются, значило бы править работающий код ради самого переноса. Перенос
# сделан, чтобы файл читался, а не чтобы поменять пути обращения.
#
# Присваивание, а не «from .world.naming import (...)» в обеих ветках try/except: список
# имён, продублированный дважды, однажды разъезжается. Это уже случилось в server.py —
# его плоский блок импортов потерял clean_kind и turns_place, и прямой запуск из каталога
# dnd падал бы на NameError. Здесь такого произойти не может: список один.
#
# Присваивание даёт ещё и ТОЖДЕСТВО объектов: state.ITEM_CATALOG и items.ITEM_CATALOG —
# один и тот же словарь, а не копия. Копия означала бы, что правка баланса доезжает до
# одних механик и не доезжает до других; сверяется оператором is в tests/stage36_test.py.
# ---------------------------------------------------------------------------

# слой слова
EVENT_TITLE_CHARS = words.EVENT_TITLE_CHARS
_round_number = words._round_number
_ITEM_ENDINGS = words._ITEM_ENDINGS
ITEM_STEM_MIN = words.ITEM_STEM_MIN
_item_stem = words._item_stem
_yo = words._yo
item_key = words.item_key
match_item = words.match_item
_match_word = words._match_word

# номиналы монет
COPPER = money.COPPER
SILVER = money.SILVER
ELECTRUM = money.ELECTRUM
GOLD = money.GOLD
PLATINUM = money.PLATINUM
MONEY_MAX = money.MONEY_MAX
MONEY_VERSION = money.MONEY_VERSION

# каталог предметов
INVENTORY_LIMIT = catalog.INVENTORY_LIMIT
ITEM_CHARS = catalog.ITEM_CHARS
ITEM_DESC_CHARS = catalog.ITEM_DESC_CHARS
VISIBLE_ITEMS_MAX = catalog.VISIBLE_ITEMS_MAX
ITEM_USES_MAX = catalog.ITEM_USES_MAX
ITEM_TOOL = catalog.ITEM_TOOL
ITEM_HEAL = catalog.ITEM_HEAL
ITEM_CURE = catalog.ITEM_CURE
ITEM_LIGHT = catalog.ITEM_LIGHT
ITEM_THROW = catalog.ITEM_THROW
ITEM_WEAPON = catalog.ITEM_WEAPON
ITEM_ARMOR = catalog.ITEM_ARMOR
ITEM_SHIELD = catalog.ITEM_SHIELD
ITEM_AMMO = catalog.ITEM_AMMO
ITEM_VALUABLE = catalog.ITEM_VALUABLE
ITEM_KINDS = catalog.ITEM_KINDS
SIZE_SMALL = catalog.SIZE_SMALL
SIZE_MEDIUM = catalog.SIZE_MEDIUM
SIZE_LARGE = catalog.SIZE_LARGE
SIZES = catalog.SIZES
DEFAULT_SIZE = catalog.DEFAULT_SIZE
_SIZE_SYNONYMS = catalog._SIZE_SYNONYMS
SLOT_WEAPON = catalog.SLOT_WEAPON
SLOT_ARMOR = catalog.SLOT_ARMOR
SLOT_SHIELD = catalog.SLOT_SHIELD
EQUIP_SLOTS = catalog.EQUIP_SLOTS
_KIND_SLOTS = catalog._KIND_SLOTS
TARGET_NONE = catalog.TARGET_NONE
TARGET_SELF = catalog.TARGET_SELF
TARGET_UNIT = catalog.TARGET_UNIT
TARGET_CELL = catalog.TARGET_CELL
ITEM_THROW_REACH = catalog.ITEM_THROW_REACH
TORCH_ROUNDS = catalog.TORCH_ROUNDS
AMMO_USES_MAX = catalog.AMMO_USES_MAX
AMMO_PACK = catalog.AMMO_PACK
HEAVY_ARMOR_SPEED_PENALTY = catalog.HEAVY_ARMOR_SPEED_PENALTY
SHIELD_AC_BONUS = catalog.SHIELD_AC_BONUS
WORN_SELL_NUMERATOR = catalog.WORN_SELL_NUMERATOR
WORN_SELL_DENOMINATOR = catalog.WORN_SELL_DENOMINATOR
ITEM_CATALOG = catalog.ITEM_CATALOG
STARTER_ITEMS = catalog.STARTER_ITEMS
item_info = catalog.item_info
item_kind = catalog.item_kind
item_target = catalog.item_target
item_range = catalog.item_range
item_uses_max = catalog.item_uses_max
item_uses_default = catalog.item_uses_default
item_slot = catalog.item_slot
item_size = catalog.item_size
clean_size = catalog.clean_size
player_size = catalog.player_size
size_fits = catalog.size_fits
item_template = catalog.item_template

# имя места
PLACE_CHARS = naming.PLACE_CHARS
PLACE_WORDS_MAX = naming.PLACE_WORDS_MAX
PLACE_SCHEMA_WORDS = naming.PLACE_SCHEMA_WORDS
PLACE_NOISE_WORDS = naming.PLACE_NOISE_WORDS
PLACE_STEM_MIN = naming.PLACE_STEM_MIN
_is_schema_word = naming._is_schema_word
clean_place = naming.clean_place
_place_tokens = naming._place_tokens
same_place = naming.same_place
_place_stem = naming._place_stem
_PLACE_NOISE_STEMS = naming._PLACE_NOISE_STEMS
place_city = naming.place_city
place_spot = naming.place_spot
place_key = naming.place_key
place_bucket = naming.place_bucket
_drop_fleeting = naming._drop_fleeting
_same_stem = naming._same_stem
_stems_match = naming._stems_match
_covers = naming._covers
_bucket_of = naming._bucket_of
find_place = naming.find_place

# карта края
MAP_SIDES = hexmap.MAP_SIDES
MAP_SIDE_SYNONYMS = hexmap.MAP_SIDE_SYNONYMS
PLACE_KINDS = hexmap.PLACE_KINDS
PLACE_KIND_MARKS = hexmap.PLACE_KIND_MARKS
PLACE_KIND_SYNONYMS = hexmap.PLACE_KIND_SYNONYMS
MAP_SHIFTS = hexmap.MAP_SHIFTS
clean_side = hexmap.clean_side
clean_kind = hexmap.clean_kind
kind_by_desc = hexmap.kind_by_desc
clean_cell = hexmap.clean_cell
hex_step = hexmap.hex_step
hex_distance = hexmap.hex_distance
lay_place = hexmap.lay_place
hex_ring = hexmap.hex_ring

# реестр мест
PLACE_DESC_CHARS = places.PLACE_DESC_CHARS
PLACES_NEAR = places.PLACES_NEAR
PLACES_FAR = places.PLACES_FAR
PLACE_MEMORY_IN_PROMPT = places.PLACE_MEMORY_IN_PROMPT
PLACE_EVENT_CHARS = places.PLACE_EVENT_CHARS
place_record = places.place_record
clean_place_memory = places.clean_place_memory
clean_places = places.clean_places
map_origin = places.map_origin
fill_map_gaps = places.fill_map_gaps
visit_place = places.visit_place
describe_place = places.describe_place
remember_place_event = places.remember_place_event
place_distances = places.place_distances
places_nearby = places.places_nearby
turns_place = places.turns_place


REQUIRED = {"round": 1, "story": "Приключение начинается.", "players": {}, "history": [],
            "events": [], "premise": "", "private": {}, "knowledge": [],
            "mechanics": [], "battle_log": [], "difficulty": rules.DEFAULT_DIFFICULTY,
            "scene_type": "покой", "place": "", "town": "", "thinking_budget": 0,
            "traders": {}, "places": {}, "host": "", "trader_now": "",
            "battle": {"active": False, "width": 20, "height": 20,
                       "walls": [], "terrain": {}, "units": {}}}
# description, traits и skills задаёт игрок, mood тоже: рассказчику запрещено решать,
# что персонаж чувствует. conditions пишут оба, но по-разному: рассказчик навешивает
# ВРЕМЕННЫЙ эффект со сроком в раундах, а игрок ставит свой бессрочный и снимает всё.
#
# inventory с этапа 22 — ОДНО хранилище предметов (записи {name, uses}), и оно ПРИВАТНО:
# рассказчик его не видит и не меняет. Наполняет хост (/give) и добыча, опустошают
# использование, передача и /drop. Поля gear здесь БОЛЬШЕ НЕТ: два хранилища предметов
# с двумя пределами и двумя командами были одной сущностью, разложенной по двум полям.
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
# ---------------------------------------------------------------------------
# ДЕНЬГИ (этап 24) переехали в dnd/money.py этапом 36 — там же записано, почему кошелёк
# хранится целыми медяками и почему поле зовётся gold. Номиналы уехали потому, что от них
# считаются цены каталога предметов, а каталог уехал в dnd/content/items.py: единицы
# измерения не могут тянуть за собой файл на семь тысяч строк.
#
# Здесь остались ФУНКЦИИ кошелька (clean_money, clean_count, money_parts, money_line,
# parse_money, а ниже grant_gold и spend_gold): они правят карточку игрока, а карточка
# живёт здесь. Сами номиналы видны в фасаде наверху файла — то есть по-прежнему ВЫШЕ
# PLAYER_DEFAULTS, куда MONEY_VERSION входит частью схемы карточки.

PLAYER_DEFAULTS = {"description": "", "traits": "", "skills": "", "conditions": [], "mood": "",
                   "class_name": "",
                   "main_stats": [], "stats": {}, "stat_offer": [],
                   "inventory": [], "equipped": {},
                   # size (этап 25, шаг 3) — мерка тела для доспехов. Пустая строка, а не
                   # «средний»: пустота значит «никто не спрашивал», и её видно в карточке,
                   # а player_size отвечает за неё человеческой меркой. Записать умолчание
                   # полем значило бы утверждать выбор, которого игрок не делал.
                   "size": "",
                   "gold": 0, "money_version": MONEY_VERSION,
                   "hp": 10, "max_hp": 10,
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
            "scene_type": "покой", "place": "", "town": "", "thinking_budget": 0,
            "traders": {}, "places": {}, "host": "", "trader_now": "",
            "battle": {"active": False, "width": 20, "height": 20,
                       "walls": [], "terrain": {}, "units": {}}}


def clean_money(value):
    """Кошелёк игрока: целое число МЕДЯКОВ, не отрицательное. Мусор честно даёт ноль:
    подсовывать чужую «случайную» сумму из опечатки хуже, чем обнулить."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return 0
    return min(value, MONEY_MAX)


def clean_count(value):
    """Неотрицательное целое с тем же потолком. Для опыта: он не деньги, но чистится так же."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return 0
    return min(value, MONEY_MAX)


def money_parts(amount):
    """Раскладывает медяки на (золотые, серебряные, медные). Без электрума и платины.

    Электрум в 5e существует, но книга сама называет его редким и необязательным, а
    четыре разряда в строке кошелька читаются хуже трёх. Платина не нужна, пока в игре
    нет цен в тысячи золотых.
    """
    amount = clean_money(amount)
    gold, rest = divmod(amount, GOLD)
    silver, copper = divmod(rest, SILVER)
    return gold, silver, copper


def money_line(amount):
    """Кошелёк словами: «12 зм 5 см». Ноль — «пусто», а не «0 зм».

    Нулевые разряды пропускаются: «12 зм 0 см 3 мм» читается хуже, чем «12 зм 3 мм».
    Полный ноль называется словом, потому что «0» в интерфейсе выглядит как сбой.
    """
    gold, silver, copper = money_parts(amount)
    parts = [f"{gold} зм" for _ in (1,) if gold]
    if silver:
        parts.append(f"{silver} см")
    if copper:
        parts.append(f"{copper} мм")
    return " ".join(parts) if parts else "пусто"


def parse_money(text):
    """Разбирает «5зм», «2 зм 5 см», «50» в медяки. None — не сумма.

    Число без единицы считается ЗОЛОТЫМИ: игрок думает в золоте («хочу продать за 50»),
    и трактовать это как полсеребряного значило бы удивлять его на первой же сделке.
    Внутренние медяки — деталь хранения, и в интерфейс она протекать не должна.
    """
    raw = _yo(str(text or "")).replace(",", " ").strip()
    if not raw:
        return None
    units = {"зм": GOLD, "gp": GOLD, "з": GOLD, "g": GOLD,
             "см": SILVER, "sp": SILVER, "с": SILVER, "s": SILVER,
             "мм": COPPER, "cp": COPPER, "м": COPPER, "c": COPPER,
             "эм": ELECTRUM, "ep": ELECTRUM, "пм": PLATINUM, "pp": PLATINUM}
    total = 0
    found = False
    for number, unit in re.findall(r"(\d+)\s*([а-яa-z]*)", raw):
        unit = unit.strip()
        if unit and unit not in units:
            return None
        total += int(number) * units.get(unit, GOLD)
        found = True
    if not found:
        return None
    return clean_money(total)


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
# ── Предметы (этап 22; каталог переехал этапом 36) ───────────────────────────────
# КАТАЛОГ и его читатели живут в dnd/content/items.py. Туда же ушло описание, зачем у игры
# ОДНО хранилище предметов и почему сумка приватна: это причины самого каталога, и место
# им рядом с ним.
#
# Здесь остались механики, которые каталогом ПОЛЬЗУЮТСЯ и правят состояние партии: сумка
# (clean_inventory, apply_items, spend_item, use_inventory, match_inventory), слоты
# (equip_item, unequip_item, clean_equipped, worn_*, set_size), числа боя (armor_class,
# player_speed, attack_weapon, weapon_ammo, attacks_view), видимость для рассказчика
# (item_visible, visible_items), добыча (roll_loot, creature_kit, kit_words) и торговля
# (sell_price, trader_price, add_stock, clean_stock, stock_trade).
#
# Граница проходит ровно здесь и не случайно: каталог отвечает на вопрос «что это за
# вещь», state.py — на вопрос «у кого она и что с ней стало». Первый ответ от партии не
# зависит вовсе, второй без партии не существует.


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


def clean_inventory(items):
    """Сумка списком записей {name, uses, damaged}. Единственная форма поля inventory.

    Строка на входе принимается и превращается в запись по каталогу — это миграция
    старых сейвов, где сумка была плоским списком названий, и она обязана быть ЗДЕСЬ,
    а не в normalize: тогда любой путь в поле (сейв, команда, добыча) чинит формат.

    Одинаковые предметы сливаются в ОДИН слот со сложением зарядов, а не занимают два
    места. Это отличие от прежней сумки, где два факела были двумя строками, и оно
    вынужденное: у записи есть заряды, и «факел с одним зарядом» рядом с «факелом
    с одним зарядом» — это два слота из двадцати под одну и ту же вещь. Безлимитность
    поглощает счётный повтор в обе стороны: верёвка плюс верёвка — одна верёвка.

    damaged (этап 25, шаг 3) — «снято с тела»: вещь порублена и в крови, торговец платит
    за неё меньше (sell_price). На КД и урон не влияет вовсе. Признак хранится у записи,
    а не у названия, потому что он про ЭКЗЕМПЛЯР: купленный меч и трофейный меч — одно
    название и разная цена.

    При слиянии признак снимается, если хотя бы одна из записей целая: слить целую вещь
    с порченой и объявить результат порченым значило бы молча уменьшить кошелёк игрока.
    Случай этот возможен только в правленом руками сейве — apply_items не даёт положить
    второй экземпляр безлимитной вещи (ITEM_DUPLICATE), а всё снаряжение безлимитно.
    """
    if not isinstance(items, list):
        return []
    clean = []
    for entry in items:
        if isinstance(entry, str):
            entry = item_template(entry)
        if not isinstance(entry, dict):
            continue
        name = " ".join(str(entry.get("name") or "").split())[:ITEM_CHARS]
        if not name:
            continue
        uses = entry.get("uses")
        if isinstance(uses, bool) or not isinstance(uses, int) or uses < 1:
            # Мусор и ноль зарядов означают «зарядов нет по определению», а не
            # «выбросить»: у верёвки их нет вовсе, и терять предмет из-за битого
            # числа в сейве нельзя.
            uses = None
        else:
            uses = min(uses, item_uses_max(name))
        damaged = bool(entry.get("damaged"))
        same = next((item for item in clean
                     if item_key(item["name"]) == item_key(name)), None)
        if same is None:
            clean.append({"name": name, "uses": uses, "damaged": damaged})
        else:
            same["damaged"] = same["damaged"] and damaged
            if same["uses"] is None or uses is None:
                same["uses"] = None
            else:
                same["uses"] = min(item_uses_max(name), same["uses"] + uses)
        if len(clean) >= INVENTORY_LIMIT:
            break
    return clean


def inventory_names(inventory):
    """Названия предметов сумки списком строк. Для match_item и отчётов."""
    return [item["name"] for item in clean_inventory(inventory)]


# ---------------------------------------------------------------------------
# Надетое снаряжение (этап 25). Слот держит НАЗВАНИЕ вещи, которая лежит в сумке, а не
# копию записи и не отдельное хранилище.
#
# Почему название, а не второе поле с предметами: этап 22 уже прожил разделение сумки
# на inventory и gear, и оно кончилось миграцией — «одна сущность, разложенная по двум
# полям, расходится при первой же новой механике». Надетый меч остаётся В СУМКЕ; слот
# только помечает, что он в руках. Поэтому /drop надетого меча не оставляет висящую
# ссылку: слот чинится при первой же чистке (clean_equipped смотрит в сумку).
#
# Почему слот, а не признак у записи сумки: признак пришлось бы держать в согласии
# с правилом «один доспех на теле», то есть обходить весь список при каждом надевании.
# Слотов три, и их согласованность видна целиком.
# ---------------------------------------------------------------------------


def clean_equipped(equipped, inventory=None, size=""):
    """Слоты снаряжения из сырого словаря. Пустые слоты ОТСУТСТВУЮТ, а не хранят "".

    Вещь остаётся в слоте, только если она (1) лежит в сумке и (2) вправе там быть:
    в слот доспеха нельзя надеть верёвку. Оба условия проверяются на КАЖДОЙ чистке,
    поэтому /drop, /pass и продажа надетой вещи не оставляют висящую ссылку — снимать
    её отдельным вызовом на четырёх путях расхода было бы ровно тем повторением,
    из-за которого расходятся правила.

    inventory=None значит «сумку не проверяй»: так чистится состояние до того, как
    сумка приведена в порядок (в normalize сумка чинится раньше, но у чужого кода
    порядок может быть другим, и падать здесь нельзя).

    size (этап 25, шаг 3) — размер владельца. Задан — вещь не по мерке слетает с тела:
    доспех великана не может остаться надетым на человеке, даже если он попал в слот
    правкой сейва. Пустой размер значит «мерку не проверяй», по той же причине, по которой
    inventory=None не проверяет сумку.

    Двуручное оружие и щит вместе не живут: щит снимается. Решает это код, а не игрок,
    потому что физически нельзя держать секиру и щит, и «сам виноват» тут неуместно —
    игрок увидел бы КД, которого нет ни в одной книге.
    """
    if not isinstance(equipped, dict):
        return {}
    bag = inventory_names(inventory) if inventory is not None else None
    mark = size if size in SIZES else ""
    clean = {}
    for slot in EQUIP_SLOTS:
        name = equipped.get(slot)
        if not isinstance(name, str):
            continue
        name = " ".join(name.split())[:ITEM_CHARS]
        if not name:
            continue
        info = item_info(name)
        if info is None or item_slot(info) != slot:
            continue
        if mark and item_size(info) and item_size(info) != mark:
            continue
        if bag is not None:
            index = match_item(name, bag)
            if index is None:
                continue
            # Название приводим к тому, КАК ОНО ЛЕЖИТ в сумке: слот и сумка обязаны
            # указывать на одну строку, иначе «снять» не найдёт надетое.
            name = bag[index]
        clean[slot] = name
    if clean.get(SLOT_SHIELD) and clean.get(SLOT_WEAPON):
        weapon = item_info(clean[SLOT_WEAPON]) or {}
        if weapon.get("two_handed"):
            clean.pop(SLOT_SHIELD)
    return clean


def worn_slots(player):
    """Слоты этого игрока, вычищенные по его сумке И его мерке.

    Одна точка сборки на весь код: и КД, и урон, и снятие спрашивают отсюда, поэтому
    «надето» значит одно и то же везде. Отдельно от clean_equipped потому, что та не
    знает про карточку — ей передают сырые данные, в том числе из чужого кода.
    """
    if not isinstance(player, dict):
        return {}
    return clean_equipped(player.get("equipped"), player.get("inventory"),
                          player_size(player))


def worn_name(player, slot):
    """Название вещи в этом слоте или пустая строка."""
    if not isinstance(player, dict):
        return ""
    return worn_slots(player).get(slot, "")


def worn_info(player, slot):
    """Запись каталога вещи в этом слоте или None. Одна точка чтения снаряжения.

    Через неё смотрят КД (armor_class), урон (unit_damage_formula), дальность
    (player_ranged) и скорость (player_speed). Одно место нужно потому, что «надето»
    обязано значить одно и то же во всех расчётах: слот, прошедший чистку в одном
    месте и не прошедший в другом, дал бы КД от доспеха, которого нет в сумке.
    """
    name = worn_name(player, slot)
    return item_info(name) if name else None


def worn_items(player):
    """Названия надетых вещей списком: то, что видно со стороны. Для рассказчика.

    Порядок фиксирован (EQUIP_SLOTS): оружие, доспех, щит — так же читается человеком
    и так же не пляшет в промпте между раундами.

    Это ВТОРАЯ причина видимости вещи, помимо item_visible, и она другой природы.
    item_visible пускает к рассказчику то, за что код НИЧЕГО не считает (верёвка).
    Надетое, наоборот, считается кодом целиком — и всё равно видно, потому что видно
    ФИЗИЧЕСКИ: человек в латах со щитом опознаётся с двадцати шагов. Молчать о нём
    хуже, чем показать: именно из этого молчания рождались «лохмотья» на гоблине
    с КД 15 (см. DESIGN, «Правдоподобие добычи»).

    Расхождение прозы с механикой здесь невозможно в другую сторону: рассказчик не
    видит ни КД, ни формулы урона, а только НАЗВАНИЕ — то же, что видит любой прохожий.
    """
    if not isinstance(player, dict):
        return []
    worn = worn_slots(player)
    return [worn[slot] for slot in EQUIP_SLOTS if worn.get(slot)]


def worn_line(player):
    """«длинный меч, кольчуга, щит» — надетое одной строкой."""
    return ", ".join(worn_items(player))


# Коды отказов надевания. Как и у сумки — коды, фразы живут в server.py.
EQUIP_MISSING = "equip_missing"      # такого предмета нет в сумке
EQUIP_NOT_WEARABLE = "equip_kind"    # это не надевается (верёвка, зелье)
EQUIP_ALREADY = "equip_already"      # уже надето именно это
EQUIP_TWO_HANDED = "equip_two_hands"  # щит к двуручному оружию
EQUIP_NOT_WORN = "equip_not_worn"    # снимать нечего
EQUIP_WRONG_SIZE = "equip_size"      # доспех не той мерки (этап 25, шаг 3)


def equip_item(player, argument):
    """Надевает вещь из сумки. ЕДИНСТВЕННЫЙ путь заполнения слота.

    Возвращает {"ok", "slot", "item", "replaced", "dropped", "reason"}:
      replaced — что вытеснено из ЭТОГО слота (доспех меняют на доспех);
      dropped  — что снято по несовместимости (щит при двуручном оружии).

    Предмет ищется по сумке (match_inventory), потому что надеть можно только своё:
    слот — это пометка на вещи, которая уже у тебя, а не способ её получить.

    Отказ «уже надето» отдельным кодом, а не молчаливым успехом: игрок, надевающий
    надетое, скорее всего перепутал предмет, и «готово» скрыло бы его ошибку.
    """
    if not isinstance(player, dict):
        return {"ok": False, "reason": EQUIP_MISSING}
    bag = player["inventory"] = clean_inventory(player.get("inventory"))
    index = match_inventory(player, argument)
    if index is None:
        return {"ok": False, "reason": EQUIP_MISSING}
    name = bag[index]["name"]
    info = item_info(name)
    slot = item_slot(info)
    if not slot:
        return {"ok": False, "reason": EQUIP_NOT_WEARABLE, "item": name}
    # Мерка (этап 25, шаг 3). Проверяется ЗДЕСЬ, в единственном пути надевания, а не
    # в командах: иначе доспех великана однажды надели бы стартовым набором в normalize.
    # Владеть вещью не по мерке МОЖНО — её несут на продажу или передают великану.
    if not size_fits(player, name):
        return {"ok": False, "reason": EQUIP_WRONG_SIZE, "item": name, "slot": slot,
                "size": item_size(name)}
    worn = clean_equipped(player.get("equipped"), bag, player_size(player))
    if worn.get(slot) and item_key(worn[slot]) == item_key(name):
        return {"ok": False, "reason": EQUIP_ALREADY, "item": name, "slot": slot}
    replaced = worn.get(slot, "")
    dropped = ""
    if slot == SLOT_SHIELD:
        weapon = item_info(worn.get(SLOT_WEAPON) or "") or {}
        if weapon.get("two_handed"):
            # Щит к двуручному оружию — отказ, а не молчаливое снятие оружия: оружие
            # игрок выбрал сам, и подменять его выбор нельзя. Обратный случай (надеть
            # двуручное поверх щита) снимает щит, потому что там выбор сделан ЯВНО
            # и он про оружие.
            return {"ok": False, "reason": EQUIP_TWO_HANDED, "item": name,
                    "slot": slot, "blocker": worn.get(SLOT_WEAPON, "")}
    if slot == SLOT_WEAPON and (info or {}).get("two_handed") and worn.get(SLOT_SHIELD):
        dropped = worn[SLOT_SHIELD]
    worn[slot] = name
    if dropped:
        worn.pop(SLOT_SHIELD, None)
    player["equipped"] = clean_equipped(worn, bag, player_size(player))
    return {"ok": True, "slot": slot, "item": name, "replaced": replaced,
            "dropped": dropped, "reason": ""}


def unequip_item(player, argument=""):
    """Снимает вещь или весь слот. ЕДИНСТВЕННЫЙ путь опустошения слота.

    argument — название вещи или имя слота («доспех»): игрок говорит и так, и так,
    а различать это в двух местах значило бы завести два правила опознания.
    Пустой argument снимает НИЧЕГО и отказывает: «сними» без предмета двусмысленно
    (у персонажа может быть надето три вещи), и угадывать тут нечего.
    """
    if not isinstance(player, dict):
        return {"ok": False, "reason": EQUIP_NOT_WORN}
    bag = player["inventory"] = clean_inventory(player.get("inventory"))
    worn = clean_equipped(player.get("equipped"), bag, player_size(player))
    wanted = " ".join(str(argument or "").split())
    if not wanted:
        return {"ok": False, "reason": EQUIP_NOT_WORN}
    slot = ""
    key = item_key(wanted)
    for name in EQUIP_SLOTS:
        if item_key(name) == key:
            slot = name
            break
    if not slot:
        for candidate, name in worn.items():
            if match_item(wanted, [name]) is not None:
                slot = candidate
                break
    if not slot or not worn.get(slot):
        return {"ok": False, "reason": EQUIP_NOT_WORN}
    item = worn.pop(slot)
    player["equipped"] = clean_equipped(worn, bag, player_size(player))
    return {"ok": True, "slot": slot, "item": item, "reason": ""}


def set_size(player, text):
    """Ставит мерку персонажа и чинит слоты по ней. ЕДИНСТВЕННЫЙ путь в поле size.

    Возвращает {"ok", "size", "dropped"}: dropped — что слетело с тела, потому что стало
    не по мерке. Названо, а не сделано молча: игрок, объявивший себя гномом в доспехе
    великана, обязан узнать, что КД у него теперь другое.

    Слоты чинятся ЗДЕСЬ, а не на следующей загрузке, по той же причине, по которой
    equip_item зовёт clean_equipped сразу: КД, урон и скорость читают слот немедленно, и
    один раунд с доспехом не по мерке дал бы числа, которых нет ни в одной книге.

    Функция живёт в state.py, а не в команде сервера, потому что правка слотов —
    инвариант: поле equipped вправе писать только названные функции (это сторожит
    структурная проверка этапа). Своя запись в команде была бы вторым путём.
    """
    if not isinstance(player, dict):
        return {"ok": False, "size": DEFAULT_SIZE, "dropped": []}
    player["size"] = clean_size(text)
    bag = player["inventory"] = clean_inventory(player.get("inventory"))
    was = clean_equipped(player.get("equipped"), bag)
    player["equipped"] = clean_equipped(player.get("equipped"), bag, player_size(player))
    dropped = [was[slot] for slot in EQUIP_SLOTS
               if was.get(slot) and not player["equipped"].get(slot)]
    return {"ok": True, "size": player["size"], "dropped": dropped}


def item_visible(name):
    """Видит ли РАССКАЗЧИК этот предмет по названию. Приватность с одним исключением.

    Этап 22 сделал сумку приватной целиком, и у решения обнаружилась цена: рассказчик
    перестал опираться на вещи в сцене («без верёвки не спуститься») и отказывать в них.
    Половина смысла предмета в том, что он открывает и закрывает возможности В ПРОЗЕ,
    а не только в механике.

    Исключение выведено ПО ПРИЗНАКУ, а не списком имён (решение пользователя: «вынести
    часть предметов которые будут важны для некоторых событий и показывать исключительно
    их название»). Видно ровно то, за что код НИЧЕГО не считает: вид tool и никаких
    зарядов. У такой вещи нет ни эффекта, ни расхода, ни цели — значит рассказчик,
    описавший её применение, физически не может разойтись с механикой: механики у неё
    нет. Верёвка, воровские инструменты и любой сюжетный предмет хоста попадают сюда,
    а зелье, факел, склянка и фляга масла остаются скрытыми — у каждого свой расход
    или свой эффект, и проза о нём противоречила бы состоянию.

    Незнакомая вещь (вне каталога) ВИДНА: item_template даёт ей ровно tool без зарядов,
    и хост выдаёт такие предметы именно затем, чтобы они играли роль в сюжете.

    Этап 25 перечитал этот критерий, как и было обещано в DESIGN, и оставил его БЕЗ
    изменений — но по другой причине, чем казалось. Наброском предполагалось, что оружие
    останется видом tool и потому останется видимым; вместо этого у снаряжения появились
    СВОИ виды (weapon/armor/shield/ammo), и критерий отсёк их автоматически. Это верно:
    за меч код теперь считает урон, за доспех — КД, и проза о них расходилась бы
    с механикой ровно так же, как проза о зелье. Видимость надетого держит ДРУГОЙ
    механизм — worn_items, и он честнее: со стороны видно то, что НА персонаже, а не то,
    что лежит у него в мешке. Меч в мешке прохожему не виден, и рассказчику тоже.

    Возвращает True/False по НАЗВАНИЮ, а не по записи сумки: видимость — свойство вещи,
    а не экземпляра, и правка каталога не должна требовать обхода сейвов.

    ЦЕННОСТЬ (шаг 3) остаётся СКРЫТОЙ, и это ответ на прямой вопрос: за шкуру тролля код
    ничего не считает, то есть критерий «нет механики — видно» пустил бы её к рассказчику.
    Вид сделан отдельным от tool именно поэтому. Скрыта она потому, что видимость нужна
    была не сама по себе, а чтобы вещь ОТКРЫВАЛА возможности в сцене: без верёвки не
    спуститься, без инструментов не вскрыть. Шкура в мешке не открывает ничего — она груз
    до прилавка, и упоминание её в прозе звало бы рассказчика придумать ей применение,
    которого в игре нет. Продажу ведёт игрок командой, а не сцена.
    """
    info = item_info(name)
    if info is None:
        return bool(" ".join(str(name or "").split()))
    return item_kind(info) == ITEM_TOOL and item_uses_default(info) is None


def visible_items(player_or_items):
    """Названия предметов, которые видит рассказчик. Список строк, без зарядов.

    Зарядов здесь не бывает по построению: видны только безлимитные вещи. Описаний
    тоже нет — рассказчику уходит ТОЛЬКО название, а что вещь делает, по-прежнему знает
    один сервер.

    Список обрезан VISIBLE_ITEMS_MAX: карточки стоят в несжимаемом низу промпта, и расти
    без потолка им нельзя. Обрезаются ПОСЛЕДНИЕ — вещи в начале сумки лежат там дольше
    и вероятнее уже участвовали в сцене, а свежая находка ещё успеет пригодиться.
    """
    items = player_or_items.get("inventory") if isinstance(player_or_items, dict) \
        else player_or_items
    seen = [item["name"] for item in clean_inventory(items) if item_visible(item["name"])]
    return seen[:VISIBLE_ITEMS_MAX]


def visible_line(player_or_items):
    """«верёвка, воровские инструменты» — то, что рассказчик видит, одной строкой."""
    return ", ".join(visible_items(player_or_items))


def inventory_line(player_or_items):
    """«верёвка, зелье лечения ×3» — имена и заряды одной строкой.

    Принимает и карточку игрока, и сам список: строку печатают и /inv, и отчёты хоста,
    и клиент по своей копии данных.

    Счётчик печатается только начиная с ДВУХ: «факел ×1» выглядит как испорченный
    предмет, а не как один факел. Клиентская копия (item_uses_text) считает так же —
    два разных написания одного заряда читались бы как разные механики.

    Описания сюда НЕ входят намеренно: рассказчик сумку не видит вовсе, а игроку
    описание показывает клиент в тултипе. Функция нужна людям, не модели.
    """
    items = player_or_items.get("inventory") if isinstance(player_or_items, dict) \
        else player_or_items
    parts = []
    for item in clean_inventory(items):
        uses = item["uses"]
        parts.append(item["name"] + (f" ×{uses}" if isinstance(uses, int) and uses > 1
                                     else ""))
    return ", ".join(parts)


# Наведение по слову (match_item) с этапа 36 живёт в dnd/text.py и видно в фасаде выше:
# оно работает со СПИСКОМ названий и про сумку не знает ничего.


# Причины отказа. Коды, а не готовые фразы: state.py не знает, кому он объясняет —
# игроку в чат, хосту в консоль или панели в интерфейсе. Формулировки живут в server.py.
ITEM_MISSING = "missing"
ITEM_AMBIGUOUS = "ambiguous"
ITEM_FULL = "full"
ITEM_TOO_MANY = "too_many"
ITEM_DUPLICATE = "duplicate"
# Предмет требует наведения: исход считает сервер по карте (дальность, видимость, КД),
# а не use_item. Не ошибка игрока, а разделение ответственности, поэтому отдельный код.
ITEM_NEEDS_TARGET = "needs_target"
# Снаряжение не «применяют», его НАДЕВАЮТ (этап 25). Код отдельный, а не деградация
# в tool: молчаливое «Аня использует длинный меч» без единого следствия — ровно тот
# лудонарративный диссонанс, против которого этот этап и делался. Игроку надо сказать,
# что команда другая.
ITEM_NEEDS_EQUIP = "needs_equip"
# Боеприпас не применяется вовсе: его тратит выстрел. Отдельный код по той же причине.
ITEM_NOT_USABLE = "not_usable"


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
    """Класс брони: доспех из слота, иначе 10; плюс Ловкость по правилу доспеха и щит.

    Единственное место, где считается КД игрока (unit_ac спрашивает его для обеих
    сторон боя, клиент получает готовое число). Правило 5e целиком:

      без доспеха      — 10 + вся Ловкость;
      лёгкий доспех    — база записи + вся Ловкость (dex_max=None);
      средний          — база + Ловкость, но не больше +2 (dex_max=2);
      тяжёлый          — база, Ловкость не считается ВОВСЕ (dex_max=0), даже
                         отрицательная: в латах неповоротливость уже учтена базой;
      щит              — плюс ac_bonus сверх любого из вариантов.

    Заклинание «Щит» (состояние) прибавляет свои +2 отдельно и складывается с щитом
    в руке: это разные источники, и в 5e они тоже складываются.
    """
    dex = ability_mod(player, "ЛОВ")
    armor = worn_info(player, SLOT_ARMOR)
    if armor is None:
        base = 10 + dex
    else:
        limit = armor.get("dex_max")
        top = armor.get("ac")
        base = int(top) if isinstance(top, int) and not isinstance(top, bool) else 10
        if limit is None:
            base += dex
        elif isinstance(limit, int) and not isinstance(limit, bool) and limit > 0:
            base += min(dex, limit)
        # limit == 0 — тяжёлый доспех: Ловкость не участвует ни в плюс, ни в минус.
    shield = worn_info(player, SLOT_SHIELD)
    if shield is not None:
        bonus = shield.get("ac_bonus")
        base += bonus if isinstance(bonus, int) and not isinstance(bonus, bool) \
            else SHIELD_AC_BONUS
    # Заклинание «Щит» живёт состоянием, а не слотом: его навешивает cast_spell на
    # один раунд, и снимает его тик состояний. Слот тут занят быть не может.
    spell_shield = any(str(entry.get("text") or "").lower().startswith("щит")
                       for entry in clean_conditions((player or {}).get("conditions")))
    return base + (2 if spell_shield else 0)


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
# Пределы сетки для ПРОВЕРОК, а не для игры: размер поля фиксирован (BATTLE_FIXED_SIZE
# ниже), и suggest_grid эти два числа не читает. Оставлены затем, что `stage18_test` меряет
# ими «размер в разумных пределах» — если фиксацию однажды снимут, границы уже названы.
# История: размер просили у модели «15-25 под сцену», и замер дал 20×20 во всех шести
# ответах, потому что ровно это число она видела в снимке карты выше.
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

    В игровом пути НЕ ВЫЗЫВАЕТСЯ, и это осознанно. Функция появилась как отбраковка:
    модель рисует стены поперёк карты, и поле, где до противника не дойти, отвергалось
    целиком. Позже решение сменилось на противоположное по духу — вместо отказа код ПРАВИТ
    геометрию (`carve_paths` прорубает проходы, `clear_breathing_room` освобождает клетки
    вокруг фигур), потому что стеснённое место законно, а глухой мешок нет.

    Оставлена как ПРОВЕРКА для наборов: `stage18_test` и `stage20_test` спрашивают ею
    «после правки геометрии все ли достижимы» — то есть она мерит результат `carve_paths`,
    а не участвует в нём. Держать её здесь дешевле, чем повторять флуд-фил в двух наборах.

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

    fallen — павшие в ЭТОМ бою: [{"name", "source"}]. Список ведёт apply_unit_hp, читает
    добыча в конце схватки (этап 23). Живёт в сейве, а не в памяти сервера, в отличие от
    battle_had_foes: перезапуск посреди боя не должен отбирать у отряда добычу с тех,
    кого он уже уложил.
    """
    return {"active": False, "ready": False, "width": 20, "height": 20,
            "walls": [], "terrain": {},
            "units": {}, "initiative": {}, "fallen": []}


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


def sync_unit_speeds(state):
    """Переносит скорость игроков из карточек в юниты на карте. Возвращает изменённые имена.

    Нужна потому, что скорость с этапа 25 зависит от НАДЕТОГО (тяжёлый доспех не по силам
    отнимает две клетки), а хранится она в юните: подсветка хода, бюджет перемещения и
    проверка «дошёл ли» читают unit["speed"], и таких мест полдюжины. Пересчитывать её на
    каждом чтении значило бы протаскивать карточку игрока в геометрию, которая о карточках
    ничего не знает и знать не должна.

    Вызывается там, где карточка могла измениться: при загрузке (normalize) и перед
    рассылкой состояния — то есть после любой команды, включая надевание доспеха.
    Отдельного «обнови скорость» на местах нет намеренно: забыть его было бы легко,
    и доспех начинал бы действовать через раунд после надевания.
    """
    if not isinstance(state, dict):
        return []
    battle = state.get("battle")
    units = battle.get("units") if isinstance(battle, dict) else None
    if not isinstance(units, dict):
        return []
    players = state.get("players") if isinstance(state.get("players"), dict) else {}
    changed = []
    for name, unit in units.items():
        if not isinstance(unit, dict) or not unit.get("is_player"):
            continue
        card = players.get(name)
        if not isinstance(card, dict):
            continue
        speed = player_speed(card)
        if unit.get("speed") != speed:
            unit["speed"] = speed
            changed.append(name)
    return changed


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
            "initiative": clean_initiative(value.get("initiative")),
            "fallen": clean_fallen(value.get("fallen"))}


def clean_fallen(value):
    """Павшие в этом бою: [{"name", "source", "ranged", "nature"}]. Мусор отбрасывается.

    Источник чистится по закрытому списку (LOOT_SOURCES): подложенное в сейв слово
    иначе доехало бы до loot_pool и выбрало пул мимо и бестиария, и тиров.
    Имя без источника законно — это враг из бестиария или старый сейв, где поля не было.

    ranged и nature (этап 25, шаг 2) записываются по той же причине, по которой был записан
    источник: снаряжение павшего восстановить в конце боя больше нечем — юнита в units уже
    нет. Без роли лучник ронял бы меч, без природы паук ронял бы хоть что-то. Старый сейв
    без этих полей законен: роль тогда считается ближней, природа — зверем, и это
    честное «не знаю» вместо выдуманной находки.
    """
    if not isinstance(value, list):
        return []
    clean = []
    for entry in value[:LOOT_MAX_FALLEN]:
        if not isinstance(entry, dict):
            continue
        name = " ".join(str(entry.get("name") or "").split())[:32]
        if not name:
            continue
        source = str(entry.get("source") or "").strip()
        clean.append({"name": name,
                      "source": source if source in LOOT_SOURCES else "",
                      "ranged": bool(entry.get("ranged")),
                      "nature": enemy_nature(entry.get("nature"))})
    return clean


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
        #
        # Одна и та же строка скобок подаётся под все три слова: разбирает её _match_word
        # по трём разным таблицам синонимов, и порядок слов внутри скобок поэтому свободен.
        # Делить строку здесь значило бы требовать от модели фиксированный порядок.
        traits = enemy.get("traits") if isinstance(enemy.get("traits"), str) else ""
        stats = enemy_stats(name, traits, traits, level, nature=traits)
        # source остаётся В ЮНИТЕ (этап 23): по нему добыча узнаёт пул незнакомого
        # существа. Раньше поле выбрасывалось как отчётное, и тир, названный моделью
        # один раз в блоке КАРТА, терялся навсегда.
        units[name] = {"pos": [spot[0], spot[1]], "speed": BATTLE_DEFAULT_SPEED,
                       "is_player": False, **stats}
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


# Слова дальнего оружия в сумке. С этапа 25 это ВТОРАЯ линия, а не единственная:
# дальность задаёт НАДЕТОЕ оружие каталога, и слова нужны только там, где оружие не
# надето вовсе — предмет вне каталога («трофейный лук хоста») или сейв до слотов.
# Список короткий нарочно: ложное «у тебя есть лук» хуже отсутствующего.
RANGED_WEAPON_WORDS = ("лук", "арбалет", "праща", "дротик", "мушкет", "духовая трубка",
                       "метательн", "сюрикен", "болас")


def player_ranged(player):
    """Бьёт ли игрок издалека. Сначала надетое оружие, потом слова сумки.

    Порядок именно такой, и он важен. Надетое — это ЯВНЫЙ выбор игрока, и он сильнее
    любой догадки: воин с мечом в руках и луком в мешке дерётся мечом. Если же оружие
    не надето, вернуться к словам приходится — иначе персонаж с трофейным луком хоста
    (вещь вне каталога, слота ей нет) потерял бы дальний бой, который у него был до
    этого этапа.

    Взять оружие в руки в 5e — бесплатное действие, поэтому «в сумке есть лук» и
    «стреляю» не противоречат друг другу, пока в руках не занято другое.
    """
    if not isinstance(player, dict):
        return False
    weapon = worn_info(player, SLOT_WEAPON)
    if weapon is not None:
        return bool(weapon.get("ranged"))
    haystack = _yo(" ".join(inventory_names(player.get("inventory")))).lower()
    return any(_yo(word) in haystack for word in RANGED_WEAPON_WORDS)


def weapon_ammo(player):
    """Какой боеприпас нужен надетому оружию и сколько его есть.

    Возвращает {"needs": название|"", "have": сколько зарядов в сумке}. needs пустое —
    оружию боеприпас не нужен (меч, праща без записи), и стрелять можно всегда.

    Отдельная функция, а не проверка на месте выстрела, потому что спрашивают об этом
    двое: /attack (можно ли стрелять) и клиент (показать игроку, что стрелять нечем).
    Два разных ответа на один вопрос — это как раз тот сорт расхождения, из-за которого
    игрок видит «5 стрел» и получает отказ.
    """
    weapon = worn_info(player, SLOT_WEAPON)
    needs = str((weapon or {}).get("ammo") or "").strip()
    if not needs:
        return {"needs": "", "have": 0}
    for item in clean_inventory((player or {}).get("inventory")):
        if item_key(item["name"]) == item_key(needs):
            uses = item["uses"]
            return {"needs": needs,
                    "have": uses if isinstance(uses, int) else AMMO_USES_MAX}
    return {"needs": needs, "have": 0}


def player_speed(player):
    """Скорость игрока в клетках с учётом доспеха не по силам.

    В 5e тяжёлый доспех с требованием Силы выше вашей отнимает 10 футов — две клетки
    (HEAVY_ARMOR_SPEED_PENALTY). Считается ЗДЕСЬ, а не в поле юнита, по той же причине,
    по которой КД считается на чтении: доспех снимают и надевают, и число, записанное
    в юнит при постройке поля, отставало бы от карточки на весь бой.

    Минимум — одна клетка: обездвиженность из-за доспеха правилами не предусмотрена,
    а ноль означал бы, что игрок вообще не может отойти от врага.
    """
    speed = BATTLE_DEFAULT_SPEED
    armor = worn_info(player, SLOT_ARMOR)
    need = (armor or {}).get("strength")
    if isinstance(need, int) and not isinstance(need, bool):
        stats = clean_stats(player.get("stats")) if isinstance(player, dict) else {}
        strength = stats.get("СИЛ")
        # Нераспределённые характеристики штрафа НЕ дают: «силы неизвестны» это не
        # «силы нет». Ложный штраф хуже отсутствующего — то же правило, что у бонусов.
        if isinstance(strength, int) and not isinstance(strength, bool) \
                and strength < need:
            speed -= HEAVY_ARMOR_SPEED_PENALTY
    return max(1, speed)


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
# Сколько манны возвращается КАЖДЫЙ раунд, в любой сцене, включая бой (этап 26, решение
# пользователя: «регенерация манны не работает, хотя она должна восстанавливаться каждый
# ход на 1»). До этого регенерации не было вовсе: две константы стояли объявленными и
# никем не читались, а манна восстанавливалась только при сборке персонажа.
#
# Прежнее записанное правило («+1 только в сцене покоя, пять раундов покоя — полный
# откат») ОТМЕНЕНО тем же решением. Оно ушло целиком, а не осталось второй схемой рядом:
# при +1 каждый раунд полный откат за пять раундов покоя стал бы отдельным ускорителем,
# который надо было бы объяснять и модели, и игроку, — а копится пул и так, только ровно.
#
# В бою тоже, и это осознанная плата: длинный бой понемногу возвращает магу заговоры
# сверх заклинаний. Число маленькое ровно поэтому — одна манна за раунд не даёт второго
# Огненного шара (4) раньше четвёртого раунда, то есть выбор «залп или россыпь» остаётся.
MANA_REGEN_PER_ROUND = 1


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


def regen_mana(player, amount=MANA_REGEN_PER_ROUND):
    """Возвращает манну за раунд. Отдаёт сколько прибавилось (0 — пул полон или нет пула).

    Ровно один путь пополнения на раунд, и он здесь, а не в сервере: манна — ресурс
    состояния, и арифметика ресурса обязана жить рядом с его потолком. Иначе «не выше
    mana_max» пришлось бы повторять в каждом месте, которое манну выдаёт, — тем же
    сортом дублирования, который в уроне лечился единственным apply_hp.

    Мёртвому не возвращается: у выбывшего из игры ресурс не копится. Умирающему —
    возвращается, и это намеренно: три раунда агонии существуют, чтобы отряд успел, и
    отбирать у лежащего восстановление значило бы наказывать его дважды. Потратить её он
    всё равно не сможет, пока не встанет (can_act сторожит каждое действие).
    """
    if not isinstance(player, dict) or player.get("dead"):
        return 0
    top = player.get("mana_max")
    if not isinstance(top, int) or isinstance(top, bool) or top <= 0:
        return 0
    have = clean_mana(player.get("mana"))
    gain = max(0, min(int(amount or 0), top - have))
    if gain:
        player["mana"] = have + gain
    return gain


# Куда наводится заклинание — те же слова TARGET_*, что у предметов (объявлены вместе
# с каталогом предметов, dnd/content/items.py, и видны здесь через фасад). Один набор
# намеренно: метательная склянка наводится ровно
# так же, как заклинание, и второй набор слов означал бы вторую реализацию прицела
# в клиенте.
#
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


def attack_hit_bonus(entity, ranged=False, unarmed=False):
    """Итоговый бонус к броску попадания ЧИСЛОМ — тот же, что применит attack_check.

    Нужен витрине атак: игрок должен видеть «+4», а не догадываться. Отдельная функция,
    потому что решение «своё число или считай по карточке» живёт в unit_attack_bonus,
    а падение назад к таблице характеристик — в rules.modifier. Пересказать эту пару
    в витрине значило бы завести второе место, где написан бонус попадания, и однажды
    показать игроку одно, а бросить другое.
    """
    bonus = unit_attack_bonus(entity, ranged, unarmed)
    if bonus is not None:
        return bonus
    return rules.modifier(entity, rules.ATTACK_RANGED if ranged else rules.ATTACK_MELEE)


def attacks_view(player):
    """Разложенные атаки игрока для клиента (поле протокола, этап 29).

    Заявка пользователя: «нужно добавить механику что после одевания определённого
    оружия оно давало тебе атаки которые подходят этому оружию… а так же если у игрока
    нет оружия то у него есть кулаки, это тоже можно считать скиллом атаки».

    В 5e отдельных «умений атаки» нет: есть одно действие Атака, а оружие задаёт кубик
    урона, характеристику, досягаемость и боеприпас. Механика этого у нас была готова
    целиком (unit_damage_formula читает слот, versatile даёт вторую формулу, пустые руки
    дают PLAYER_WEAPON_DAMAGE) — не хватало ВИТРИНЫ: игрок не видел, чем бьёт, и не мог
    ударить рукой, держа лук без стрел.

    Собирает сервер по той же причине, что spellbook и reach: каталог оружия, правило
    хвата, бонус попадания и досягаемость знает только он (клиент не импортирует dnd).

    Записей ровно столько, сколько у персонажа НАСТОЯЩИХ вариантов удара: надетое
    оружие (если оно есть) и кулак. Хват отдельной записью НЕ выносится намеренно:
    двуручная формула действует, пока в другой руке нет щита, то есть выбор уже сделан
    слотом щита, и вторая кнопка либо повторяла бы первую, либо потребовала бы флажок,
    который выгодно всегда держать в одном положении. Вместо кнопки — строка grip,
    объясняющая, откуда взялась формула.

    Каждая запись самодостаточна для квадрата и тултипа:
    {name, kind, damage, damage_kind, hit, reach, ranged, target, command, nameless,
     ready, note, grip, description}. target/command/nameless — для того же аппарата
    прицеливания, которым наводятся заклинания: клиент кликает по квадрату, затем по
    врагу. nameless означает «в команде название не нужно, весь аргумент — цель».
    """
    if not isinstance(player, dict):
        return []
    view = []
    weapon = worn_info(player, SLOT_WEAPON)
    if weapon is not None:
        ranged = bool(weapon.get("ranged"))
        ammo = weapon_ammo(player)
        # Формула та же, которую применит бросок: спрашиваем единственный путь, а не
        # собираем её здесь заново из полей записи.
        formula = unit_damage_formula(player)
        versatile = str(weapon.get("versatile") or "").strip()
        one_handed = str(weapon.get("damage") or "").strip()
        grip = ""
        if versatile and one_handed:
            grip = (f"двумя руками {versatile}, со щитом {one_handed}"
                    if formula == versatile
                    else f"щит занимает руку; без щита {versatile}")
        elif weapon.get("two_handed"):
            grip = "двуручное: щит с ним не взять"
        view.append({
            "name": weapon["name"],
            "kind": "оружие",
            "damage": formula,
            "damage_kind": str(weapon.get("damage_kind") or ""),
            "hit": attack_hit_bonus(player, ranged),
            "reach": attack_reach(player, ranged),
            "ranged": ranged,
            "target": "существо",
            "command": "/attack",
            "nameless": True,
            # Готовность — только про боеприпас: остальное (осталось ли действие,
            # достаёт ли до цели) решает сервер в момент удара, и угадывать это в
            # витрине значило бы показать серый квадрат там, где удар законен.
            "ready": not (ammo["needs"] and not ammo["have"]),
            "note": (f"нечем стрелять: нужны {ammo['needs']}"
                     if ammo["needs"] and not ammo["have"]
                     else (f"боеприпас: {ammo['needs']}, осталось {ammo['have']}"
                           if ammo["needs"] else "")),
            "grip": grip,
            "description": str(weapon.get("description") or ""),
        })
    view.append({
        "name": UNARMED_NAME,
        "kind": "кулак",
        "damage": PLAYER_WEAPON_DAMAGE,
        "damage_kind": UNARMED_DAMAGE_KIND,
        "hit": attack_hit_bonus(player, False, True),
        "reach": rules.MELEE_REACH,
        "ranged": False,
        "target": "существо",
        "command": "/punch",
        "nameless": True,
        # Кулак доступен ВСЕГДА, в том числе с мечом в руках: в 5e безоружный удар
        # можно нанести вместо атаки оружием, и отнимать этот выбор у вооружённого
        # незачем. Он же единственный удар лучника, у которого кончились стрелы.
        "ready": True,
        "note": "",
        "grip": "",
        "description": "Пустые руки: всегда при тебе, бьют на одну клетку.",
    })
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
# Урон БЕЗОРУЖНОГО игрока. До этапа 25 это была «одна формула на всех» и звалась
# PLAYER_WEAPON_DAMAGE; теперь формулу даёт надетое оружие каталога, а это — кулак.
# 1d4 вместо книжного «1 + модификатор» намеренно: пустые руки не должны быть строго
# бесполезными, иначе персонаж без оружия выпадает из боя целиком, а купить оружие
# ему пока негде (шаг 3 этапа даёт его торговцам).
PLAYER_WEAPON_DAMAGE = "1d4"
# Как зовётся удар пустыми руками и чем он бьёт (этап 29). Название лежит здесь, а не
# в клиенте и не в сервере, потому что спрашивают его трое: витрина атак (подпись
# квадрата), журнал боя (строка «удар кулаком») и справка. Три написания одного слова
# разошлись бы при первой же правке.
UNARMED_NAME = "кулак"
UNARMED_DAMAGE_KIND = "дробящий"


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
    # Нежить — свойство существа, а не боя, и оно обязано переживать чистку сейва:
    # святая вода спрашивает его каждый бросок (см. unit_undead).
    if "undead" in unit:
        clean["undead"] = bool(unit.get("undead"))
    # Откуда взяты числа: «bestiary» или тир словом. Тоже свойство существа, и тоже
    # нужно переживать сейв — по нему добыча узнаёт пул незнакомого врага (loot_pool).
    # Тир модель называет ОДИН РАЗ, в блоке КАРТА, и восстановить его потом нечем.
    source = str(unit.get("source") or "").strip()
    if source in LOOT_SOURCES:
        clean["source"] = source
    # Природа (разумный/зверь) — по тем же причинам, что нежить и источник: слово модель
    # говорит один раз при постройке поля, а спрашивают её и снимок карты каждый раунд,
    # и добыча в конце боя. Чистится приведением к известному слову, а не отбрасыванием:
    # «зверь» — законный ответ на любой мусор, и он же безопаснее (снимать нечего).
    if "nature" in unit:
        clean["nature"] = enemy_nature(unit.get("nature"))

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


def attack_weapon(entity, unarmed=False):
    """Чем сущность бьёт ЭТОЙ атакой: запись каталога или None (пустые руки).

    Одна точка ответа на вопрос «оружие в деле или кулак» (этап 29). Раньше его
    задавали четыре функции подряд — формула урона, характеристика, бонус попадания и
    прибавка к урону, — и каждая читала слот сама. Пока выбор был один (что надето, тем
    и бьёшь), это работало; с появлением безоружного удара по СОБСТВЕННОМУ выбору
    игрока четыре независимых чтения означали бы четыре места, где можно забыть про
    кулак, и разойтись они могли бы молча: удар считался бы мечом, а урон кулаком.

    unarmed=True — «слот не спрашивай»: игрок бьёт руками, даже если меч при нём.
    В 5e безоружный удар доступен всегда вместо атаки оружием, и запрещать его
    вооружённому значило бы отнимать законный выбор.
    """
    if unarmed or not isinstance(entity, dict) or is_enemy_unit(entity):
        return None
    return worn_info(entity, SLOT_WEAPON)


def unit_attack_bonus(entity, ranged=False, unarmed=False):
    """Бонус к броску попадания или None, если считать по карточке.

    None, а не ноль: ноль — это законный бонус (враг с attack_bonus 0), и подменять им
    «считай сам» значило бы лишить игроков модификатора характеристики.

    Игрок получает ЧИСЛО только тогда, когда оружие меняет характеристику против
    обычного правила, — то есть у фехтовального оружия, где Ловкость выше Силы. В
    остальных случаях по-прежнему None, и бонус считает rules.modifier по своей таблице.
    Так шов остаётся один: правило «ближний от Силы, дальний от Ловкости» живёт в
    rules.CHECK_STATS и не дублируется здесь.
    """
    if isinstance(entity, dict) and isinstance(entity.get("attack_bonus"), int) \
            and not isinstance(entity.get("attack_bonus"), bool):
        return int(entity["attack_bonus"])
    if isinstance(entity, dict) and not is_enemy_unit(entity):
        stat = weapon_stat(entity, ranged, unarmed)
        if stat != ("ЛОВ" if ranged else "СИЛ"):
            # Владение оружием положено безусловно (rules.ALWAYS_PROFICIENT), поэтому
            # proficient=True: фехтовальный клинок не отнимает у воина точность.
            return rules.ability_bonus(entity, stat, True)
    return None


def unit_damage_formula(entity, unarmed=False):
    """Формула урона NdM. У врага своя, у игрока — надетое оружие, иначе кулак.

    Универсальное оружие (посох, длинный меч) бьёт двуручной формулой, ПОКА в другой
    руке нет щита. Это единственный способ узнать хват кодом, и он честный: щит на
    ремнях занимает руку физически, а без щита руки свободны. Спрашивать игрока «ты
    держишь двумя руками?» отдельным флагом значило бы завести настройку, которую
    выгодно всегда держать в одном положении.

    unarmed=True — удар кулаком по выбору игрока: слот оружия не спрашивается вовсе.
    """
    if isinstance(entity, dict) and isinstance(entity.get("damage"), str) \
            and entity["damage"].strip():
        return entity["damage"].strip()
    if is_enemy_unit(entity):
        # Враг без формулы: слабый удар, а не безвредность — бой с безвредным
        # противником нельзя проиграть.
        return UNIT_DEFAULT_DAMAGE
    weapon = attack_weapon(entity, unarmed)
    if weapon is None:
        return PLAYER_WEAPON_DAMAGE
    versatile = weapon.get("versatile")
    if isinstance(versatile, str) and versatile.strip() \
            and worn_info(entity, SLOT_SHIELD) is None:
        return versatile.strip()
    formula = weapon.get("damage")
    return formula.strip() if isinstance(formula, str) and formula.strip() \
        else PLAYER_WEAPON_DAMAGE


def weapon_stat(player, ranged=False, unarmed=False):
    """Код характеристики, от которой считается оружие игрока: «СИЛ» или «ЛОВ».

    Одна точка выбора для попадания И урона — иначе меч бил бы от Силы, а попадал от
    Ловкости, и разойтись эти два расчёта могли бы молча.

    Правило 5e: ближний бой от Силы, дальний от Ловкости, ФЕХТОВАЛЬНОЕ — от любой на
    выбор игрока. «На выбор» реализовано как ЛУЧШАЯ из двух, потому что выбор, который
    всегда делается одинаково, не выбор, а арифметика: никто не станет бить кинжалом
    от Силы 8, имея Ловкость 16.

    Кулак фехтовальным не бывает: безоружный удар в 5e считается от Силы, и Ловкость
    ему не помогает — этим монах отличается от всех прочих, а монахов в игре нет.
    """
    weapon = attack_weapon(player, unarmed)
    if (weapon or {}).get("finesse"):
        return "ЛОВ" if ability_mod(player, "ЛОВ") >= ability_mod(player, "СИЛ") else "СИЛ"
    return "ЛОВ" if ranged else "СИЛ"


def damage_bonus(entity, ranged=False, unarmed=False):
    """Прибавка к урону. У врага её нет (всё уже в формуле), у игрока — модификатор.

    Бонус ВЛАДЕНИЯ к урону не идёт: в 5e он только к попаданию. Поэтому здесь
    ability_mod, а не rules.ability_bonus.

    Характеристику выбирает weapon_stat — та же, что и для попадания.
    """
    if not isinstance(entity, dict) or is_enemy_unit(entity):
        return 0
    return ability_mod(entity, weapon_stat(entity, ranged, unarmed))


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

# Роли: чем враг бьёт. Дальность одним числом для всех (решение пользователя), разряды
# оружия добавятся позже одной строкой — на поле 15×15 разница между 8 и 12 клетками
# не играет, а лишний параметр пришлось бы просить у модели.
#
# Стоят ВЫШЕ таблицы тиров, потому что та раскладывает снаряжение по этим ключам: пусть
# ключ будет константой, а не строкой-двойником, иначе опечатка в таблице разошлась бы
# с разбором слова и молча оставила бы врага без оружия.
ROLE_MELEE = "ближний"
ROLE_RANGED = "дальний"
_ROLE_SYNONYMS = {
    ROLE_RANGED: ("дальний", "лучник", "стрелок", "арбалетчик", "метатель", "маг",
                  "колдун", "заклинатель", "шаман", "дальнобойный"),
    ROLE_MELEE: ("ближний", "рукопашный", "мечник", "воин", "боец", "громила",
                 "берсерк", "копейщик"),
}

# Тиры угрозы. Ключ — слово, которое пишет модель. Числа масштабируются уровнем отряда L:
# hp = база + шаг×L. Взято как есть по решению пользователя («берем как есть, если не
# устроит исправим»), поэтому таблица стоит одним литералом — правится в одном месте.
#
# save — ОДИН модификатор спасброска на все виды (этап 21, вариант Б). Растёт вместе с
# угрозой, но медленно: разница между слабым и вожаком должна быть в здоровье и уроне,
# а не в том, что вожак перестаёт бояться Огненного шара.
#
# loot и gold — добыча (этап 23). Пул незнакомого существа берётся по тиру ровно так же,
# как его hp и КД: тир — это запас на случай, когда карточки нет. Подробнее у LOOT_POOL.
#
# kit — НАДЕТОЕ снаряжение (этап 25, шаг 2): то, что видно со стороны и что можно снять
# с тела. Разбито по роли, потому что «дальний» уже означает лук, и это единственная
# развилка, которую код знает без новых слов от модели. Досталось только РАЗУМНЫМ: у зверя
# природа брони своя, и снимать с него нечего (см. NATURE_BEAST).
#
# Числа КД тира и его доспеха намеренно НЕ связаны формулой: тир говорит, насколько враг
# крепок, а kit — во что он одет для глаз рассказчика и для добычи. Считать КД из доспеха
# врага значило бы отдать баланс боя таблице предметов, а он выбран отдельно.
ENEMY_TIERS = {
    "слабый": {"hp": 4, "hp_per_level": 1, "ac": 11, "attack": 2, "damage": "1d6",
               "save": 0, "loot": (("факел", 15),), "gold": "1d4",
               "kit": {ROLE_MELEE: ("дубина",),
                        ROLE_RANGED: ("праща", "камни для пращи")}},
    "обычный": {"hp": 8, "hp_per_level": 2, "ac": 13, "attack": 3, "damage": "1d8",
                "save": 1, "loot": (("факел", 20), ("фляга масла", 10)), "gold": "1d6",
                "kit": {ROLE_MELEE: ("короткий меч", "кожаный доспех"),
                         ROLE_RANGED: ("короткий лук", "стрелы", "кожаный доспех")}},
    "сильный": {"hp": 15, "hp_per_level": 3, "ac": 15, "attack": 5, "damage": "2d6",
                "save": 2, "loot": (("зелье лечения", 15), ("фляга масла", 15)),
                "gold": "2d6",
                "kit": {ROLE_MELEE: ("длинный меч", "щит", "кольчужная рубаха"),
                         ROLE_RANGED: ("арбалет", "болты", "кольчужная рубаха")}},
    "вожак": {"hp": 25, "hp_per_level": 5, "ac": 16, "attack": 6, "damage": "2d8",
              "save": 3, "loot": (("зелье лечения", 30), ("воровские инструменты", 15)),
              "gold": "3d6",
              "kit": {ROLE_MELEE: ("боевой топор", "щит", "чешуйчатый доспех"),
                       ROLE_RANGED: ("длинный лук", "стрелы", "чешуйчатый доспех")}},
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
# Природа существа: носит ли оно снаряжение вообще (этап 25, шаг 2). ТРЕТЬЕ слово в
# скобках блока КАРТА, тем же приёмом, что тир и роль: слово от модели, смысл в коде.
#
# Почему слово, а не догадка по имени: кодом это не выводится в принципе. Гигантский паук
# и оживший доспех — «обычные» по тиру, и пул тира роняет им факел с флягой масла, спрятать
# которые пауку негде. Угадывать же по тексту имени значило бы вернуть ту самую эвристику,
# из-за которой у модели отобрали блок ДЕЙСТВИЯ.
#
# Умолчание — ЗВЕРЬ, и это не лень, а то же правило, по которому unit_undead отвечает
# «не нежить» про незнакомое существо: не дать добычу лучше, чем дать неуместную. Слово
# модель забудет однажды, и в этот раз отряд просто ничего не найдёт.
NATURE_BEAST = "зверь"
NATURE_THINKING = "разумный"
DEFAULT_NATURE = NATURE_BEAST
# Синонимы взяты по тому же принципу, что у тиров: не полный список типов существ 5e,
# а слова, которыми модель на самом деле называет разницу. «Гуманоид» и «нежить» здесь
# в одной колонке намеренно — скелет с мечом снаряжение носит, хоть и не разумен в
# книжном смысле; колонка отвечает на вопрос «есть ли что снять», а не на вопрос
# философии. Для нежити это ещё и единственный способ уронить ржавый меч (решение
# пользователя: «оружие падает, монет нет»).
_NATURE_SYNONYMS = {
    NATURE_THINKING: ("разумный", "разумное", "гуманоид", "человек", "человекоподобный",
                      "нежить", "скелет", "мертвец", "снаряженный", "экипированный",
                      "вооруженный", "с оружием"),
    NATURE_BEAST: ("зверь", "животное", "звериный", "тварь", "монстр", "чудовище",
                   "слизь", "растение", "элементаль", "конструкт", "безоружный",
                   "без оружия", "без снаряжения"),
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
#
# nature стоит у КАЖДОЙ записи явно (этап 25, шаг 2), даже там, где совпадает с умолчанием:
# «зверь» здесь — утверждение о существе, а не молчание. Незнакомое существо получает
# природу от модели третьим словом; книжному она известна, и спрашивать её нечего.
#
# kit — надетое, то есть ровно то, что видно со стороны и что можно снять с тела. Числа
# взяты из книжных статблоков: гоблин носит кожу со щитом (потому у него КД 15), орк
# машет секирой (её 1d12 совпадает с книжным уроном орка), у зомби и утопленника нет
# ничего вовсе (КД 8 — это голая гниющая плоть), у волка с троллем — своя шкура и когти.
# Поэтому отсутствие kit значит «снять нечего», а не «забыли заполнить».
BESTIARY = {
    "гоблин": {"hp": 7, "ac": 15, "attack": 4, "damage": "1d6+2", "role": ROLE_MELEE,
               "save": 2, "loot": (("факел", 25), ("фляга масла", 10)), "gold": "1d4",
               "nature": NATURE_THINKING,
               "kit": ("короткий меч", "щит", "кожаный доспех")},
    "скелет": {"hp": 13, "ac": 13, "attack": 4, "damage": "1d6+2", "role": ROLE_MELEE,
               "save": 2, "undead": True, "nature": NATURE_THINKING,
               # Кошелька у мертвеца нет (поля gold нет), а меч в костяных пальцах есть:
               # решение пользователя «оружие падает, монет нет».
               "kit": ("короткий меч",)},
    "зомби": {"hp": 22, "ac": 8, "attack": 3, "damage": "1d6+1", "role": ROLE_MELEE,
              "save": -2, "undead": True, "nature": NATURE_THINKING},
    "орк": {"hp": 15, "ac": 13, "attack": 5, "damage": "1d12+3", "role": ROLE_MELEE,
            "save": 1, "loot": (("фляга масла", 20), ("зелье лечения", 10)),
            "gold": "1d6", "nature": NATURE_THINKING,
            "kit": ("секира", "шипованная кожа")},
    "волк": {"hp": 11, "ac": 13, "attack": 4, "damage": "2d4+2", "role": ROLE_MELEE,
             # Клык записан по той же причине и с той же оговоркой, что шкура тролля:
             # зверь сейчас не роняет ничего, и пул ждёт адресного разрешения.
             "save": 2, "loot": (("клык зверя", 35),), "nature": NATURE_BEAST},
    "крыса": {"hp": 1, "ac": 10, "attack": 0, "damage": "1d4", "role": ROLE_MELEE,
              "save": 0, "nature": NATURE_BEAST},
    "бандит": {"hp": 11, "ac": 12, "attack": 3, "damage": "1d6+1", "role": ROLE_MELEE,
               "save": 1, "loot": (("воровские инструменты", 25), ("зелье лечения", 15)),
               "gold": "2d6", "nature": NATURE_THINKING,
               "kit": ("короткий меч", "кожаный доспех")},
    "огр": {"hp": 59, "ac": 11, "attack": 6, "damage": "2d8+4", "role": ROLE_MELEE,
            "save": -1, "loot": (("зелье лечения", 20), ("самоцвет", 15)), "gold": "2d6",
            "nature": NATURE_THINKING,
            # Доспех великана (этап 25, шаг 3) — то, чего задача 3 разбора и требовала:
            # с крупного противника падает ЧТО-ТО, а не одно зелье. Игроку он не по мерке
            # (size у записи каталога), и это ЗАКОННЫЙ трофей: его продают или отдают
            # товарищу-великану. До появления поля размера такой предмет пришлось бы либо
            # разрешить надеть человеку, либо не заводить вовсе.
            "kit": ("дубина", "доспех великана")},
    "тролль": {"hp": 84, "ac": 15, "attack": 7, "damage": "2d6+4", "role": ROLE_MELEE,
               "save": 1, "loot": (("зелье лечения", 30), ("шкура тролля", 40)),
               "gold": "3d6",
               # КД 15 у тролля — ШКУРА, а не броня: ровно тот случай, из-за которого
               # доспех нельзя выводить из КД. Природа зверя это и говорит.
               #
               # Пул с шкурой при природе зверя — НЕ противоречие, а честная запись того,
               # что с тролля можно взять. Сейчас roll_loot зверю не даёт НИЧЕГО (проверка
               # природы стоит раньше пула), и шкура не выпадет: это осознанная цена
               # решения «слизь не роняет факел». Разрешать её надо адресно — пулом
               # книжного существа, у которого он ЗАПИСАН, а не пулом тира: тир говорит
               # только «насколько опасен», и разрешение по тиру вернуло бы флягу масла
               # гигантскому пауку. Запись стоит здесь заранее, чтобы это разрешение
               # оставалось правкой одной проверки, а не поиском по бестиарию.
               "nature": NATURE_BEAST},
    "гоблин-лучник": {"hp": 7, "ac": 15, "attack": 4, "damage": "1d6+2",
                      "role": ROLE_RANGED, "save": 2,
                      "loot": (("факел", 20),), "gold": "1d4",
                      "nature": NATURE_THINKING,
                      "kit": ("короткий лук", "стрелы", "кожаный доспех")},
    "утопленник": {"hp": 22, "ac": 8, "attack": 3, "damage": "1d6+1",
                   "role": ROLE_MELEE, "save": -2, "undead": True,
                   "nature": NATURE_THINKING},
}
# Пулы добычи (этап 23) стоят ЗДЕСЬ, у записи существа, а не у сцены: гоблин роняет то,
# что носил гоблин, независимо от того, где его встретили. Формат — (название каталога,
# шанс в процентах); монеты формулой кубиков, потому что «пара монет» это разброс,
# а не константа.
#
# Отсутствие полей loot и gold — НЕ пропуск, а решение: у зверя карманов нет вовсе, а у
# мертвеца нет кошелька. Пустой пул обязан быть нормальным исходом, иначе за десять боёв
# отряд обрастает мусором (см. DESIGN, «Добыча с павших противников»).
#
# Названия только из ITEM_CATALOG — и в loot, и в kit: вещь вне каталога легла бы в сумку
# без поведения, и применить её было бы нельзя. Это проверяется тестом по всем пулам сразу,
# а не доверием к глазам: новая запись бестиария иначе однажды уехала бы в сумки безмолвной.
#
# Что чем отличается (этап 25, шаг 2). loot — то, что существо НОСИЛО С СОБОЙ: факел
# в поясной сумке, склянка за пазухой. kit — то, что на нём НАДЕТО: оружие в руке, доспех
# на теле. Разница не косметическая: kit уходит ещё и рассказчику словом («в кожаном
# доспехе, со щитом»), поэтому проза и добыча спорить друг с другом не могут — источник
# один. Шанс у kit свой и низкий (LOOT_KIT_CHANCE): меч уцелел не всегда, доспех порублен.


def unit_undead(unit, name=""):
    """Нежить ли это существо. Признак берётся из БЕСТИАРИЯ по имени, а не из слова.

    Нужно святой воде (5e: урон только по нежити и исчадиям). Угадывать по имени
    свободно нельзя: признак стоит у записи бестиария, и «скелет ключа» не станет
    нежитью, если такого существа в книге нет. Незнакомое существо нежитью НЕ считается:
    ложный урон хуже отсутствующего, потому что игрок потратит склянку и не поймёт, за что.

    Имя приходит отдельным аргументом, потому что у юнита на карте своего поля name нет
    — имя это КЛЮЧ в battle["units"]. Признак может стоять и прямо в юните (поле undead):
    так его сохраняет clean_unit_combat, чтобы бой не переспрашивал бестиарий каждый раз.
    """
    if not isinstance(unit, dict):
        return False
    if "undead" in unit:
        return bool(unit.get("undead"))
    entry = bestiary_entry(name or unit.get("name") or "")
    return bool(entry and entry.get("undead"))


# Выбор слова по таблице синонимов (_match_word) с этапа 36 живёт в dnd/text.py:
# им пользуются и мерка тела, и тир врага, и ремесло торговца — таблицы разные, приём один.


def enemy_tier(text):
    """Тир угрозы по слову модели. Неизвестное слово — «обычный», а не отказ."""
    return _match_word(text, _TIER_SYNONYMS, DEFAULT_TIER)


def enemy_role(text):
    """Роль (ближний/дальний) по слову модели. По умолчанию ближний бой."""
    return _match_word(text, _ROLE_SYNONYMS, ROLE_MELEE)


def enemy_nature(text):
    """Природа (разумный/зверь) по слову модели. По умолчанию ЗВЕРЬ.

    Умолчание выбрано в пользу «нечего снять», а не в пользу богатой добычи: слово модель
    однажды забудет, и в этот раз отряд просто не найдёт снаряжения. Обратное умолчание
    раздавало бы мечи слизям — то есть выдавало бы неверный ответ вместо честного «не знаю».
    """
    return _match_word(text, _NATURE_SYNONYMS, DEFAULT_NATURE)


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


def enemy_stats(name, tier=None, role=None, level=1, nature=None):
    """Боевые числа врага: бестиарий, иначе таблица тиров. Возвращает поля юнита.

    {"hp", "max_hp", "ac", "attack_bonus", "damage", "ranged", "source", "nature"}.
    source — «bestiary» или тир словом; уходит хосту в журнал, чтобы было видно, откуда
    числа, когда бой покажется слишком лёгким или слишком злым.

    Роль (ближний/дальний) слушается ВСЕГДА, даже для книжного существа: «Гоблин с луком»
    и «Гоблин с дубиной» — одно существо с разным оружием, и решать это модели уместно.
    Остальные числа книжного существа уровнем отряда не масштабируются: гоблин всегда
    гоблин, иначе бестиарий терял бы смысл.

    nature (этап 25, шаг 2) — третье слово модели, «разумный» или «зверь»: носит ли
    существо снаряжение. У книжного существа природа стоит в карточке и слово модели её
    не перебивает; у незнакомого другого источника нет вовсе.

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
        # Признак нежити переезжает в юнит СРАЗУ, при постройке поля: святой воде он
        # нужен каждый бросок, и спрашивать бестиарий по имени юнита в бою значило бы
        # заново разбирать «Скелет-стражник 2» на каждом ударе.
        if known.get("undead"):
            stats["undead"] = True
    else:
        key = enemy_tier(tier)
        row = ENEMY_TIERS[key]
        stats = {"hp": row["hp"] + row["hp_per_level"] * level, "ac": row["ac"],
                 "attack_bonus": row["attack"], "damage": row["damage"],
                 "save": row.get("save", 0),
                 "ranged": enemy_role(role) == ROLE_RANGED, "source": key}
    # Природа — ОДНОЙ строкой на обе ветки, через creature_nature: у книжного существа она
    # стоит в карточке и слово модели её не перебивает (тролль остаётся зверем), у
    # незнакомого другого источника нет вовсе. Правило живёт в одном месте, иначе
    # «карточка сильнее слова» пришлось бы повторять здесь и в добыче.
    stats["nature"] = creature_nature(name, nature)
    return clean_unit_combat({**stats, "max_hp": stats["hp"]}) | {"source": stats["source"]}


# ---------------------------------------------------------------------------
# Добыча с павших (этап 23). Единственный способ получить вещь без хоста: этап 22 отобрал
# предметы у рассказчика целиком, а торговцев ещё нет. Решает добычу КОД — и это не
# перестраховка, а тот же инвариант, что в уроне: модель получает готовый факт и
# описывает его.
#
# Ни одного нового пути в сумку: набор уходит через apply_items, как /give и /pass.
# ---------------------------------------------------------------------------

# Сколько павших помнит один бой. Потолок нужен потому, что список живёт в сейве: схватка
# с двадцатью скелетами не должна раздувать файл, а добыча с двадцать первого ничего
# не решает.
LOOT_MAX_FALLEN = 40
# Потолок предметов в одном наборе добычи. Пятеро павших с полными пулами дали бы
# десяток вещей на четверых игроков, и половина всё равно не влезла бы в сумки.
LOOT_ITEMS_MAX = 8
# В какой монете считается формула `gold` у существа. СЕРЕБРО, а не золото: в 5e при
# гоблине лежит несколько серебряных, и «1d6 золотых» с каждого гоблина сделало бы
# первый же бой богаче, чем продажа зелья. Множитель отдельной константой, чтобы правка
# шла в одном месте и не разъезжалась с ценами каталога.
LOOT_COIN = SILVER
# Шанс, что НАДЕТОЕ снаряжение павшего уцелело и годится в дело (этап 25, шаг 2). Низкий
# по решению пользователя: меч уцелел не всегда, доспех порублен, а иначе пять гоблинов
# дают пятнадцать предметов при потолке набора LOOT_ITEMS_MAX = 8 — половина всё равно
# не влезла бы в сумки, и добыча превратилась бы в уборку.
#
# Одно число на весь снаряд, а не своё на каждую вещь: разница «меч цел чаще, чем доспех»
# правдоподобна, но её не увидеть за игру, а таблица из семнадцати шансов правилась бы
# в семнадцати местах.
LOOT_KIT_CHANCE = 25
# Шанс, что у РАЗУМНОГО существа при себе вообще были монеты. До этапа 25 монеты падали
# всегда, и слизь гарантированно роняла 1d4 — пустые карманы обязаны быть законным
# исходом (решение пользователя: «можешь как найти у кого-то золото, так и не найти»).
# У зверя кошелька нет вовсе, и это решает не шанс, а природа: см. roll_loot.
LOOT_GOLD_CHANCE = 60
# Законные источники боевых чисел: так подписывает их enemy_stats. Добыча читает эту
# подпись у юнита, чтобы узнать пул незнакомого существа по тиру.
LOOT_SOURCES = ("bestiary",) + tuple(ENEMY_TIERS)


def unit_loot_source(unit):
    """Откуда у этого юнита числа: «bestiary» или слово тира. Пустая строка — неизвестно.

    Нужно добыче: пул незнакомого существа берётся ПО ТИРУ, а тир известен только в момент
    постройки поля (модель назвала его словом в блоке КАРТА). Поэтому источник переезжает
    в юнит сразу, как признак нежити, и переживает перезагрузку сейва.

    Без этого поля вожак ронял бы добычу рядового: имени его в бестиарии нет, и код
    молча падал бы в тир по умолчанию — то есть выдавал бы неверный ответ вместо
    честного «не знаю».
    """
    if not isinstance(unit, dict):
        return ""
    source = str(unit.get("source") or "").strip()
    return source if source in LOOT_SOURCES else ""


def unit_nature(unit, name=""):
    """Природа юнита с карты: «разумный» или «зверь». Обёртка над creature_nature.

    Сначала бестиарий по имени (карточка сильнее слова), потом поле юнита, куда слово
    модели положил enemy_stats. Незнакомое существо без слова — зверь, то есть
    «снять нечего».

    Имя отдельным аргументом по той же причине, что у unit_undead: своего поля name у
    юнита нет, имя — это КЛЮЧ в battle["units"].
    """
    if not isinstance(unit, dict):
        return DEFAULT_NATURE
    return creature_nature(name or unit.get("name") or "", unit.get("nature"))


def creature_nature(name, nature=""):
    """Природа существа по имени и слову модели. Карточка сильнее слова.

    Одна точка ответа на вопрос «носит ли оно снаряжение», чтобы правило не разъехалось
    между снимком карты, добычей и снаряжением. Книжное существо знает про себя больше:
    тролль остаётся зверем (его КД 15 — шкура), даже если модель назвала его разумным,
    а гоблин остаётся разумным, даже если третьего слова в скобках не было вовсе.
    """
    known = bestiary_entry(name)
    if known and known.get("nature"):
        return enemy_nature(known["nature"])
    return enemy_nature(nature)


def creature_kit(name, source="", ranged=False, nature=""):
    """Что НАДЕТО на существе: кортеж названий каталога. Пустой — снять нечего.

    Один источник правды на два разных дела (этап 25, шаг 2): из него берётся и слово
    рассказчику в снимке карты («снаряжение: короткий меч, щит»), и оружейная добыча. Пока
    источников было два, проза и механика расходились — гоблин с КД 15 описывался
    «в лохмотьях», а потом с него падал доспех.

    Порядок тот же, что у боевых чисел: бестиарий по ИМЕНИ сильнее таблицы тиров, и
    природа книжного существа тоже берётся из карточки (creature_nature) — аргумент nature
    решает только судьбу НЕЗНАКОМОГО существа, о котором больше спросить некого.

    Незнакомое существо получает набор по тиру И РОЛИ: «дальний» означает лук, и это
    единственная развилка, которую код знает без новых слов от модели.

    ЗВЕРЬ не носит ничего, чем бы его ни назвали числа: у паука и слизи нет рук. Проверка
    стоит раньше набора, иначе «обычный» паук получил бы короткий меч по тиру.

    Названия проверяются по каталогу: запись с опечаткой уронила бы в сумку вещь без
    поведения. Молча, а не отказом — сами таблицы сторожит тест по всем записям сразу.
    """
    if creature_nature(name, nature) == NATURE_BEAST:
        return ()
    known = bestiary_entry(name)
    if known:
        kit = known.get("kit") or ()
    else:
        row = ENEMY_TIERS[enemy_tier(source) if source in ENEMY_TIERS else DEFAULT_TIER]
        kit = row.get("kit") or {}
    if isinstance(kit, dict):
        # Разбивка по роли: у таблицы тиров она обязательна (лучник и мечник одного тира
        # носят разное), у записи бестиария законна тем же форматом — чтобы «гоблин с
        # луком» не требовал второй записи, когда его добавят.
        kit = kit.get(ROLE_RANGED if ranged else ROLE_MELEE) or ()
    clean = []
    for item in kit if isinstance(kit, (list, tuple)) else ():
        info = item_info(item) if isinstance(item, str) else None
        if info and info["name"] not in clean:
            clean.append(info["name"])
    return tuple(clean)


def unit_kit(unit, name=""):
    """Надетое на этом юните с карты. Обёртка над creature_kit для боя и снимка карты."""
    if not isinstance(unit, dict):
        return ()
    return creature_kit(name or unit.get("name") or "", unit_loot_source(unit),
                         bool(unit.get("ranged")), unit_nature(unit, name))


def kit_words(items):
    """Снаряжение существа для рассказчика: «снаряжение: короткий меч, щит, кожаный доспех».

    Нужно против того же лудонарративного диссонанса, что лечили метка «надето» у игрока
    и unit_wound_word у врага: пока модель не знала, во что враг одет, она писала лохмотья
    там, где код держит доспех, — а потом с тела падал этот доспех.

    Названия идут ИМЕНИТЕЛЬНЫМ падежом за пометкой, а не предлогами («с коротким мечом,
    в кожаном доспехе»). Предлог требует падежа, а падеж в русском не получается склейкой:
    «с короткий меч» — брак, который модель повторила бы в прозе. Правильные формы нужно
    было бы хранить вторым полем у каждой записи каталога, то есть держать два названия
    одной вещи и следить, чтобы они не разъехались. Пометка снимает вопрос: слова даны
    как перечень, а падеж — работа рассказчика, он это умеет.
    """
    kit = [item for item in (items or ()) if item_info(item)]
    return ("снаряжение: " + ", ".join(kit)) if kit else ""


def loot_pool(name, source=""):
    """Пул добычи существа: (кортеж (название, шанс в процентах), формула монет).

    Порядок источников тот же, что у боевых чисел (enemy_stats): бестиарий по ИМЕНИ
    сильнее таблицы тиров. «Гоблин 2» и «Скелет-стражник» узнаются тем же
    bestiary_entry, который дал им hp.

    Незнакомое существо получает пул по тиру — ровно как hp и КД. Неизвестный тир
    (старый сейв, где поля source ещё нет) падает в DEFAULT_TIER: пустой пул был бы
    тише, но и беднее, а тир по умолчанию — то же приближение, которым уже живут числа.

    Пустой пул — ЗАКОННЫЙ ответ: у зверя карманов нет, у мертвеца нет кошелька, и это
    записано отсутствием полей в BESTIARY, а не особым случаем здесь.

    Надетого снаряжения здесь НЕТ: оно живёт отдельно (creature_kit), потому что зависит
    ещё и от роли, и потому что его же читает снимок карты для рассказчика.

    Формула монет считается в МЕДЯКАХ и умножается на LOOT_COIN (см. там же): «1d6»
    у гоблина это 1-6 серебряных, а не золотых. В 5e у гоблина при себе именно
    несколько серебряных, и хранение в медяках позволило записать это точно.
    """
    known = bestiary_entry(name)
    if known:
        entry = known
    else:
        entry = ENEMY_TIERS[enemy_tier(source) if source in ENEMY_TIERS else DEFAULT_TIER]
    pool = entry.get("loot") or ()
    clean = tuple((str(item), int(chance)) for item, chance in pool
                  if isinstance(item, str) and isinstance(chance, int)
                  and not isinstance(chance, bool) and 0 < chance <= 100)
    gold = entry.get("gold")
    return clean, (gold if isinstance(gold, str) and "d" in gold else "")


def roll_loot(fallen, rng=None, roller=None):
    """Бросает добычу по пулам павших. Возвращает {"items", "gold", "damaged"}.

    items — названия найденного, gold — медяки, damaged — названия тех вещей из items,
    которые СНЯТЫ С ТЕЛА, а не вынуты из карманов (этап 25, шаг 3). Отдельным списком,
    а не признаком у каждой записи, по двум причинам. Первая: items остаётся списком
    строк, и split_loot делит его, ничего не зная про порчу, — делению всё равно, что
    делить. Вторая: признак нужен ровно на одном шаге (когда вещь ложится в сумку), и
    таскать его через деление парами значило бы усложнить дорогу ради одного получателя.

    Один и тот же предмет мог прийти из обоих источников (факел из кармана и факел
    с пояса): в damaged он попадёт СТОЛЬКО РАЗ, сколько его снято с тел, и получатель
    пометит порчеными ровно столько же экземпляров. Какой именно факел из двух окажется
    порченым, неважно: они неотличимы.

    Кубик кидает сервер, а не модель, по той же причине, по которой сервер кидает урон:
    иначе находка была бы литературным приёмом и случалась бы там, где интереснее сюжету.

    Повторы в списке НЕ склеиваются здесь: два факела с двух гоблинов — это два заряда,
    и складывать их умеет apply_items. Своей арифметики зарядов у добычи быть не должно.

    Названия проверяются по каталогу (item_info): пул с опечаткой уронил бы в сумку вещь
    без поведения, и применить её было бы нельзя. Молча, а не отказом — тест по всем
    пулам сразу сторожит сами записи.

    Два разных источника вещей (этап 25, шаг 2). Пул `loot` — то, что существо носило
    С СОБОЙ, каждая запись со своим шансом. Набор `kit` — то, что на нём было НАДЕТО,
    один общий шанс LOOT_KIT_CHANCE на каждую вещь: меч уцелел не всегда, доспех порублен.
    Надетое берётся тем же creature_kit, который описал врага рассказчику, — поэтому
    проза и находка спорить не могут.

    ЗВЕРЬ не даёт НИЧЕГО: ни карманов, ни кошелька, ни снаряжения. Проверка одна на все
    три источника, потому что пул незнакомого существа берётся ПО ТИРУ, а тир говорит
    только «насколько опасен», — и без неё гигантский паук по-прежнему ронял бы факел
    с флягой масла, спрятать которые ему негде.

    Монеты: формула даёт ЕДИНИЦЫ монеты существа, а не медяки напрямую, — множитель
    LOOT_COIN переводит их в медяки. Так «1d6» читается как в книге («несколько
    серебряных»), а не как «шесть медяков», которые в 5e не стоят упоминания. И теперь
    они падают НЕ ВСЕГДА: карманы разумного могут оказаться пустыми (LOOT_GOLD_CHANCE).
    """
    source = rng or random
    items = []
    damaged = []
    gold = 0
    for record in (fallen if isinstance(fallen, list) else [])[:LOOT_MAX_FALLEN]:
        if not isinstance(record, dict):
            continue
        name = " ".join(str(record.get("name") or "").split())
        if not name:
            # Запись без имени — мусор из сейва, а не безымянное существо. Тир по
            # умолчанию тут был бы хуже пропуска: правка файла руками начала бы
            # приносить добычу из ниоткуда.
            continue
        tier_source = record.get("source") or ""
        # Природа через creature_nature, а не прямо из записи: у книжного существа она
        # известна из карточки, и старый сейв без поля не должен превращать гоблина в
        # зверя — иначе миграция молча отобрала бы у него и меч, и кошелёк.
        nature = creature_nature(name, record.get("nature"))
        if nature == NATURE_BEAST:
            # У зверя нет НИЧЕГО: ни карманов, ни кошелька, ни снаряжения. Проверка стоит
            # здесь, одна на все три источника, потому что иначе «слизь роняет факел»
            # вернулось бы через пул тира — а именно с этой претензии начался шаг:
            # «у существа без оружия можно найти лук, хотя прятать его было негде».
            #
            # Отсутствие пула у зверей бестиария этого не решает: пул НЕЗНАКОМОГО существа
            # берётся по тиру, а тир говорит только «насколько опасен».
            continue
        pool, gold_formula = loot_pool(name, tier_source)
        for item, chance in pool:
            if len(items) >= LOOT_ITEMS_MAX:
                break
            if item_info(item) is None:
                continue
            if source.randint(1, 100) <= chance:
                items.append(item_info(item)["name"])
        # Надетое: тот же набор, что видел рассказчик. Свой шанс, и он низкий: меч уцелел
        # не всегда, доспех порублен. Порублен — буквально: снятое с тела помечается
        # damaged и стоит вчетверо меньше книжной цены. До шага 3 трофей продавался как
        # новый, и бой на пятерых гоблинов приносил больше, чем работа: пять кожаных
        # доспехов по 5 зм выкупа — это два зелья лечения за одну схватку.
        for item in creature_kit(name, tier_source, bool(record.get("ranged")), nature):
            if len(items) >= LOOT_ITEMS_MAX:
                break
            if source.randint(1, 100) <= LOOT_KIT_CHANCE:
                items.append(item)
                damaged.append(item)
        # Монеты падают НЕ ВСЕГДА: карманы разумного могут оказаться пустыми. Зверь сюда
        # не доходит вовсе — его отсекли выше, вместе с пулом и снаряжением.
        if gold_formula and source.randint(1, 100) <= LOOT_GOLD_CHANCE:
            total, _dice = roll_damage(gold_formula, roller)
            gold += max(0, total) * LOOT_COIN
    return {"items": items, "gold": clean_money(gold), "damaged": damaged}


def split_loot(items, names):
    """Делит набор ПО ОДНОМУ ПРЕДМЕТУ по кругу. Возвращает {имя: [названия]}.

    По кругу, а не всё первому: добыча общая, и «кто первый в словаре» — не правило.
    Мешка отряда в схеме нет, и заводить его ради добычи значило бы второе хранилище
    предметов через полгода после того, как их свели в одно (этап 22).

    Пустой список имён отдаёт пустое распределение: решать, что делать с добычей, когда
    все лежат, — дело вызывающего, а не деления.
    """
    share = {}
    names = [name for name in (names if isinstance(names, list) else []) if name]
    if not names:
        return share
    for index, item in enumerate(items if isinstance(items, list) else []):
        share.setdefault(names[index % len(names)], []).append(item)
    return share


def split_gold(amount, names):
    """Делит монеты поровну, остаток первому. Возвращает {имя: медяки}.

    Остаток первому, а не в воздух: семь монет на двоих — это четыре и три, а не три
    и три с двумя потерянными. Порядок имён задаёт вызывающий, и он же несёт смысл
    «первый» — у нас это порядок фигурок на карте.

    Делятся МЕДЯКИ, то есть делёж всегда точен: в золотых «1 золотой на двоих» пришлось
    бы либо округлять, либо терять — а в медяках это ровно 50 и 50.
    """
    names = [name for name in (names if isinstance(names, list) else []) if name]
    amount = clean_money(amount)
    if not names or not amount:
        return {}
    each, extra = divmod(amount, len(names))
    share = {name: each for name in names}
    if extra:
        share[names[0]] += extra
    return {name: value for name, value in share.items() if value}


def grant_gold(player, amount):
    """ЕДИНСТВЕННЫЙ путь ПОПОЛНЕНИЯ кошелька. Возвращает, сколько медяков легло.

    Отдельной функцией по той же причине, по которой apply_items — единственный путь
    в сумку: покупка, продажа и добыча ходят сюда, и три места, прибавляющих деньги,
    разъехались бы в потолке (clean_money режет по MONEY_MAX).

    Отрицательная сумма НИЧЕГО не отнимает: это путь пополнения, и списание живёт
    отдельно (spend_gold). Одна функция «прибавить или отнять» позволила бы уйти в минус
    через знак и обошла бы проверку «хватает ли денег».
    """
    if not isinstance(player, dict):
        return 0
    was = clean_money(player.get("gold"))
    player["gold"] = clean_money(was + clean_money(amount))
    return player["gold"] - was


def spend_gold(player, amount):
    """ЕДИНСТВЕННЫЙ путь списания. Возвращает {"ok", "paid", "left", "short"}.

    Списывает ВСЁ ИЛИ НИЧЕГО: частичная оплата означала бы, что игрок отдал деньги и не
    получил товар. Не хватило — ok=False и short показывает, сколько недостаёт; фразу
    отказа собирает сервер, как во всех остальных отказах.

    Отдельно от grant_gold, а не одной функцией со знаком: проверка «хватает ли» есть
    только здесь, и объединение позволило бы обойти её отрицательным начислением.
    """
    if not isinstance(player, dict):
        return {"ok": False, "paid": 0, "left": 0, "short": clean_money(amount)}
    have = clean_money(player.get("gold"))
    need = clean_money(amount)
    if not need:
        return {"ok": False, "paid": 0, "left": have, "short": 0}
    if have < need:
        return {"ok": False, "paid": 0, "left": have, "short": need - have}
    player["gold"] = have - need
    return {"ok": True, "paid": need, "left": player["gold"], "short": 0}


# ---------------------------------------------------------------------------
# ТОРГОВЦЫ (этап 24). Принцип тот же, что во всём проекте: модель — брокер реплик,
# сервер — бухгалтер. Рассказчик отыгрывает торговца прозой (приветствует, торгуется,
# отказывает), но купить и продать можно ТОЛЬКО командой: деньги и предметы двигают
# единственные пути (apply_items, grant_gold, spend_gold).
#
# С этапа 22 у модели нет и теоретической возможности вмешаться: сумку она не видит,
# каталог не видит, цен не знает. Инвариант «модель предлагает, код решает» здесь
# вырождается так же, как в добыче, — модель не предлагает ВООБЩЕ.
#
# КЛЮЧ ТРЁХЧАСТНЫЙ (решение пользователя): имя + город + место. «Под мостом» в Эле
# и «под мостом» в Троне — РАЗНЫЕ торговцы со своими товарами. Вернувшись в тот же
# город, отряд находит того же торговца с тем же складом: товар сохраняется не памятью
# модели, а записью на сервере, и перезапуск ничего не теряет.
# ---------------------------------------------------------------------------

# Сколько торговцев помним. Потолок нужен потому, что реестр уезжает в промпт: без
# него длинная кампания сожрала бы бюджет короткими строками «имя, город, место».
TRADERS_LIMIT = 40
# Сколько строк реестра въезжает в промпт за раз (только для ТЕКУЩЕГО города).
# Десять — потолок из наброска DESIGN: ~15 токенов на строку, то есть 150 в худшем случае.
TRADERS_IN_PROMPT = 10
# Пределы текста. Имя короче игрока: это NPC, и длинные титулы в ключ не нужны.
TRADER_NAME_CHARS = 32
TRADER_PERSONA_CHARS = 80
# Сколько разных товаров держит один торговец. Двадцать — как слотов в сумке: витрина
# длиннее не читается ни игроком в клиенте, ни моделью в промпте.
TRADER_STOCK_MAX = 20
# Сколько ОДНОГО товара бывает на складе. Больше десяти — это уже склад, а не лавка.
TRADER_COUNT_MAX = 10
# Коэффициент выкупа: сколько торговец платит за вещь от её книжной цены. В 5e прямого
# правила нет, DMG предлагает половину для обычного снаряжения — берём её.
# Целыми долями (числитель/знаменатель), а не дробью 0.5: деньги считаются в целых
# медяках, и float в цене однажды дал бы «49.99999».
SELL_NUMERATOR = 1
SELL_DENOMINATOR = 2
# Завоз товара. Числа — решение пользователя: «максимум пара предметов за раз, и не раньше
# чем через 5 ходов с последнего визита». Смысл в том, чтобы склад БЫЛ ПАМЯТЬЮ, а не
# случайной выдачей: вернувшись через раунд, отряд видит ту же полупустую полку, и только
# время восстанавливает запасы.
RESTOCK_ROUNDS = 5
RESTOCK_ITEMS_MAX = 2
RESTOCK_COUNT_MAX = 2
# Коды отказов сделки. Слова, а не фразы: формулировки живут в сервере, как у предметов
# и здоровья, а тесты сверяют код.
TRADE_NO_TRADER = "no_trader"
TRADE_NO_ITEM = "no_item"
TRADE_OUT_OF_STOCK = "out_of_stock"
TRADE_NO_MONEY = "no_money"
TRADE_BAG_FULL = "bag_full"
TRADE_NOT_BUYING = "not_buying"

# ---------------------------------------------------------------------------
# РЕМЕСЛО ЛАВКИ (этап 25, шаг 3). Слово, по которому код сам собирает полки: «/trader
# Гарен кузнец» — и на витрине мечи с доспехами, а не перечисление вручную.
#
# Приём тот же, что у тиров врагов, ролей и третьего слова: СЛОВО от человека или модели,
# смысл в коде. Причина та же, и она уже замерена: рассказчик приводит отряд к «лавке
# старого интенданта» в городе, где лавок нет (MEASUREMENTS, «Торговцы: перекос и выдуманные
# лавки»), а хост должен успеть завести её одной командой, пока сцена идёт. Перечислять
# пятнадцать позиций руками он не станет — и приведёт отряд к торговцу с пустыми полками,
# что игроку хуже выдуманной лавки.
#
# Ремесло решает ТОЛЬКО состав полок при создании. Что лавка выкупает — вопрос отдельный,
# и ответ на него «всё» (решение пользователя): деньги есть деньги, а отказ травницы взять
# латы раздражал бы сильнее, чем радовал бы правдоподобием.
#
# ТРИ РЕМЕСЛА, А НЕ ПЯТЬ (этап 30, решение пользователя: «давай упростим до: кузнец (он же
# продаёт как доспехи, так и оружие), лавочник (он же будет и травницей и лавочником),
# ювелир»). Это ближе к книге, чем прежние пять: в поселении PHB/DMG кузнец кроет и оружие,
# и доспех одной профессией, а отдельные бронник с лучником — специалисты большого города.
# Практическая причина та же, из живой партии: чем больше ремёсел, тем больше лавок надо
# обойти, а каждая лавка — это раунд и запрос к модели.
#
# Прежние слова НЕ выброшены, а стали синонимами (см. _TRADE_SYNONYMS): в сейве уже лежат
# лавки с ремеслом «бронник», и стереть слово значило бы, что вывеска перестала совпадать
# с полкой, которая на ней уже разложена.
TRADE_GENERAL = "лавочник"
TRADE_SMITH = "кузнец"
TRADE_JEWELER = "ювелир"
TRADES = (TRADE_GENERAL, TRADE_SMITH, TRADE_JEWELER)
DEFAULT_TRADE = TRADE_GENERAL
# Синонимы: хост и модель называют ремесло своими словами. Таблица шире, чем раньше,
# ровно потому, что ремёсел стало меньше: слова снятых ремёсел обязаны попасть в живое,
# иначе «бронник» от рассказчика превратился бы в лавочника с флягами масла вместо доспехов.
#
# Порядок обхода = порядок словаря (_match_word идёт по нему сверху вниз), и кузнец стоит
# первым намеренно: слово «доспех» встречается и у ювелира в описаниях, а «кузнец» — нет.
_TRADE_SYNONYMS = {
    TRADE_SMITH: ("кузнец", "кузня", "кузниц", "оружейник", "оружей", "мечник", "клинок",
                  # Слова снятых ремёсел: бронник и лучник теперь тот же кузнец.
                  "бронник", "доспешник", "латник", "броня", "доспех",
                  "лучник", "стрельник", "лучных", "стрел", "тетив"),
    TRADE_JEWELER: ("ювелир", "златокузнец", "камнерез", "самоцвет", "драгоцен",
                    "украшен", "золотых дел", "серебряных дел"),
    TRADE_GENERAL: ("лавочник", "торговец", "купец", "барахольщик", "старьевщик",
                    "бакалейщик", "интендант", "всякая всячина",
                    # Травница влилась в лавочника: зелья и травы теперь на общей полке.
                    "травница", "травник", "аптекар", "зеленщик", "знахар", "алхимик",
                    "зелья"),
}
# ЯДРО полки: лежит у ремесла ВСЕГДА, в любом поселении. (название каталога, количество).
#
# Ядро отделено от дополнения (TRADE_EXTRA) затем, чтобы деревенская лавка была бедной,
# но не бесполезной: за мечом к кузнецу можно прийти в любую дыру, а за кольчугой — нет.
#
# Ядро НАРОЧНО КОРОТКОЕ (решение пользователя: «у одного кузнеца в одном городе одни
# товары, а у другого кузнеца в другом городе будут другие»). Всё, что лежит в ядре, —
# это то, что совпадает у ВСЕХ лавок ремесла, то есть прямая плата за узнаваемость.
# Поэтому здесь остались только вещи, без которых вывеска врёт: у кузнеца оружие ближнего
# боя и какой-нибудь доспех, у лавочника свет и еда, у ювелира дешёвый камень.
#
# Латы (1500 зм) на полки НЕ попадают намеренно: цена вне игрового масштаба первых уровней,
# и позиция, которую нельзя купить никогда, — это мёртвый квадрат на витрине. Хост
# по-прежнему вправе положить их вручную.
TRADE_STOCK = {
    TRADE_SMITH: (("кинжал", 3), ("короткий меч", 2), ("кожаный доспех", 2)),
    # Зелье лечения в ядре НЕ для полноты набора, а по игровой необходимости: это
    # единственный способ восстановить здоровье покупкой, и лавка, где его случайно нет,
    # оставила бы отряд без лечения во всём поселении. Всё остальное можно не найти.
    TRADE_GENERAL: (("факел", 5), ("верёвка", 2), ("рацион", 5), ("зелье лечения", 2)),
    TRADE_JEWELER: (("агат", 3),),
}
# ДОПОЛНЕНИЕ полки: из этого пула лавка добирает товар до предела своего поселения
# (см. TOWN_STOCK). Порядок здесь НЕ важен — выбор идёт перемешиванием по сиду ключа
# лавки, чтобы две кузницы в разных городах торговали разным, но каждая — постоянно.
#
# Пул нарочно ШИРЕ, чем предел города: если бы он совпадал, «выбор по сиду» стал бы
# фикцией — все крупные лавки выложили бы одно и то же, только в другом порядке. Ровно
# поэтому у ювелира пул вырос до одиннадцати позиций: с шестью он выкладывал бы всё.
TRADE_EXTRA = {
    TRADE_SMITH: (("длинный меч", 1), ("боевой топор", 1), ("щит", 2), ("булава", 2),
                  ("боевой молот", 1), ("копьё", 2), ("посох", 2),
                  ("секира", 1), ("двуручный меч", 1), ("дубина", 1),
                  ("рапира", 1), ("скимитар", 1), ("кувалда", 1),
                  ("метательный топор", 2), ("лёгкий молот", 2), ("серп", 2),
                  ("трезубец", 1), ("кнут", 1),
                  ("шипованная кожа", 1), ("кольчужная рубаха", 1),
                  ("чешуйчатый доспех", 1), ("кольчуга", 1),
                  ("короткий лук", 2), ("длинный лук", 1), ("арбалет", 1), ("праща", 2),
                  ("тяжёлый арбалет", 1), ("ручной арбалет", 1),
                  ("стрелы", 5), ("болты", 3), ("камни для пращи", 3), ("лом", 1)),
    TRADE_GENERAL: (("фляга масла", 3), ("мех для воды", 2), ("трут и кремень", 2),
                    ("шест", 1), ("крюк-кошка", 1), ("лом", 1),
                    ("зеркальце", 1), ("святой символ", 1), ("набор травника", 1),
                    ("противоядие", 2), ("святая вода", 1), ("алхимический огонь", 1),
                    ("воровские инструменты", 1), ("кинжал", 1), ("дубина", 1),
                    ("одеяло", 3), ("мешок", 4), ("свеча", 5), ("мыло", 3),
                    ("палатка", 1), ("котелок", 2), ("кирка", 1), ("лопата", 2),
                    ("цепь", 1), ("замок", 1), ("колокольчик", 2), ("свисток", 3)),
    TRADE_JEWELER: (("гранат", 1), ("оникс", 1), ("лунный камень", 1),
                    ("жемчужина", 1), ("аметист", 1), ("янтарь", 1), ("нефрит", 1),
                    ("бирюза", 2), ("малахит", 2),
                    ("горный хрусталь", 2), ("цитрин", 1), ("сердолик", 2), ("яшма", 2),
                    ("гагат", 1), ("турмалин", 1),
                    ("серебряное кольцо", 2), ("серебряный медальон", 2),
                    ("золотой браслет", 1), ("серебряный кувшин", 1),
                    ("костяная статуэтка", 1), ("медный кубок", 1),
                    ("серебряная брошь", 2), ("гребень с самоцветами", 1),
                    ("золотая цепь", 1), ("золотое кольцо с самоцветом", 1),
                    ("самоцвет", 1), ("клык зверя", 3), ("шкура тролля", 1),
                    ("зеркальце", 1)),
}

# ---------------------------------------------------------------------------
# РАЗМЕР ПОСЕЛЕНИЯ (этап 30). Решает, СКОЛЬКО товара держит лавка: «в больших поселениях
# выбор больше» (решение пользователя).
#
# В 5e так и есть, и это единственное книжное правило про число лавок: DMG делит поселения
# на деревню, городок и город, и набор ремесленников идёт от размера, а не от удачи. Броска
# «найдётся ли кузнец» в книге нет вовсе — на кубик выносят только редкий и магический товар.
# Поэтому размер здесь ЕДИНСТВЕННЫЙ источник богатства полки, а случайность отвечает лишь
# за то, ЧТО именно из пула на неё попало.
#
# Слово, а не число: приём тот же, что у тиров врагов, ремёсел и намерений. Рассказчик и так
# знает, деревня перед отрядом или столица, — он это только что описал прозой.
TOWN_VILLAGE = "деревня"
TOWN_TOWN = "городок"
TOWN_CITY = "город"
TOWNS = (TOWN_VILLAGE, TOWN_TOWN, TOWN_CITY)
# Умолчание — СРЕДНЕЕ, а не самое бедное. Причина в старых сейвах и в молчании модели:
# место без третьего слова есть в каждой уже начатой партии, и трактовать его как деревню
# значило бы обеднить полки, которые игрок уже видел.
DEFAULT_TOWN = TOWN_TOWN
# ПОРЯДОК КЛЮЧЕЙ ЗДЕСЬ — ПРАВИЛО, А НЕ ОФОРМЛЕНИЕ. _match_word идёт по словарю сверху вниз
# и сравнивает ПОДСТРОКОЙ, а «город» — подстрока «городка». При городе первым «городок»
# опознавался бы как город, и городок исчез бы из игры совсем (проверено: так и было в первой
# редакции этого словаря). Поэтому длинные и однозначные слова стоят раньше коротких:
# сперва городок, потом деревня, и только последним город — самое короткое слово из трёх.
_TOWN_SYNONYMS = {
    TOWN_TOWN: ("городок", "городишк", "местечк", "посад", "слобод", "средний"),
    TOWN_VILLAGE: ("деревн", "деревушк", "село", "сельц", "хутор", "выселк", "застав",
                   "стойбищ", "лагер", "поселок", "посёлок", "маленьк", "крошечн"),
    TOWN_CITY: ("город", "столиц", "мегаполис", "крупный", "порт"),
}
# Сколько РАЗНЫХ товаров держит лавка в поселении такого размера. Двадцать — это ровно
# TRADER_STOCK_MAX: в большом городе полка упирается в общий потолок витрины, и это
# намеренно, чтобы предел был один, а не два разных.
#
# Числа — решение пользователя (8/12/20). Двенадцать у городка ровно закрывают две полосы
# по шесть в клиенте; восемь у деревни — полторы полосы, то есть заметно беднее города,
# но ядро ремесла на них укладывается целиком: за мечом к деревенскому кузнецу прийти можно.
TOWN_STOCK = {TOWN_VILLAGE: 8, TOWN_TOWN: 12, TOWN_CITY: TRADER_STOCK_MAX}


def town_size(text):
    """Размер поселения по слову. Неизвестное или пустое — DEFAULT_TOWN.

    Ловушка здесь ровно одна, и она уже сработала при написании: _match_word сравнивает
    ПОДСТРОКОЙ, а «город» лежит внутри «городка». Порядок ключей в _TOWN_SYNONYMS поэтому
    часть правила, а не оформление, — городок стоит раньше города. Это тот же капкан,
    из-за которого в проекте запрещено искать русское слово подстрокой без нужды («меч»
    в «клейме», «обрыв» в «обрывке»).
    """
    return _match_word(text, _TOWN_SYNONYMS, DEFAULT_TOWN)


def town_stock_limit(size):
    """Сколько разных товаров положено лавке в поселении такого размера."""
    return TOWN_STOCK.get(town_size(size), TOWN_STOCK[DEFAULT_TOWN])


def trader_key(name, city, place):
    """Ключ торговца: имя+город+место, сложенные в одну строку. Пустой — не торговец.

    Ключом служит СТРОКА, а не кортеж, по прямой причине: состояние уезжает в JSON, а
    кортеж в ключе словаря JSON не сохраняет — он стал бы строкой «('Борис', 'Эль')»
    при первой же записи, и разбирать её обратно пришлось бы регулярным выражением.

    Сравнение нечувствительно к регистру и Ё/Е тем же _yo, которым сравниваются предметы:
    модель пишет «Борис» и «борис» в разных раундах, и это ОДИН торговец.
    """
    parts = [_yo(" ".join(str(value or "").split())) for value in (name, city, place)]
    if not parts[0] or not parts[1]:
        # Без имени и города торговца нет: место без города не адресует никуда («под
        # мостом» есть в каждом городе), а безымянный торговец не отличим от лавки.
        return ""
    return "|".join(parts)


def clean_stock(value):
    """Склад торговца: [{"name", "count", "price"}]. Мусор молча отбрасывается.

    Название обязано быть ЗАПИСЬЮ КАТАЛОГА, и это главная проверка здесь: товар вне
    каталога попал бы в сумку вещью без поведения, ровно как в добыче. Незнакомое
    название отбрасывается — в отличие от /give, где хост вправе выдать сюжетный
    предмет: там за вещь отвечает человек, а тут её выдумала бы модель.

    price=None означает «книжная»: цена берётся из каталога в момент сделки. Так правка
    баланса в каталоге доезжает до всех складов сразу, а не остаётся в старых записях.
    Своё число разрешено (торговец в глуши дороже), но чистится по потолку.
    """
    if not isinstance(value, list):
        return []
    clean = []
    seen = set()
    for entry in value:
        if isinstance(entry, str):
            entry = {"name": entry}
        if not isinstance(entry, dict):
            continue
        info = item_info(entry.get("name"))
        if info is None:
            continue
        key = item_key(info["name"])
        if key in seen:
            # Один товар — одна строка витрины с количеством. Две строки «зелье» дали бы
            # игроку выбор между одинаковыми кнопками и разошлись бы в цене.
            continue
        seen.add(key)
        count = entry.get("count")
        count = count if isinstance(count, int) and not isinstance(count, bool) else 1
        price = entry.get("price")
        price = clean_money(price) if isinstance(price, int) \
            and not isinstance(price, bool) and price > 0 else None
        clean.append({"name": info["name"],
                      "count": max(0, min(count, TRADER_COUNT_MAX)),
                      "price": price})
        if len(clean) >= TRADER_STOCK_MAX:
            break
    return clean


def trader_trade(text):
    """Ремесло лавки по слову. Неизвестное — лавочник, у которого всего понемногу.

    Умолчание выбрано в пользу НЕПУСТОЙ полки: лавка без товара бесполезна игроку и
    выглядит как сбой, а «всякая всячина» — законное ремесло, встречающееся в любом городе.
    Это отличие от природы существа, где умолчание выбрано в пользу пустоты: там ложная
    добыча хуже отсутствующей, а здесь ложный товар не врёт ни о чём — цена у него книжная.
    """
    return _match_word(text, _TRADE_SYNONYMS, DEFAULT_TRADE)


def trade_named(text):
    """Ремесло, ЯВНО названное этим словом, или пустая строка. Отличать нужно вот зачем.

    trader_trade отвечает всегда: неизвестное слово у него лавочник, и это верно для
    ЗАПИСИ (лавка без ремесла — лавка со всякой всячиной). Но команда «/trader Борис
    зелье лечения» тем же ответом превратила бы «зелье лечения» в ремесло и выложила
    бы полку лавочника вместо того, чтобы принять названный товар.

    Поэтому разбор аргумента спрашивает ЗДЕСЬ: пустой ответ значит «это не ремесло, это
    что-то другое». Одна таблица синонимов на оба вопроса — второй список слов разошёлся
    бы с первым при первом же пополнении.
    """
    return _match_word(text, _TRADE_SYNONYMS, "")


def clean_trader(value):
    """Одна запись торговца. None — мусор, который держать в состоянии нельзя.

    visited — раунд последней сделки. Нужен пополнению склада («не чаще раза в 5 ходов»,
    решение пользователя) и ничему больше; ноль значит «сделок ещё не было».

    trade (этап 25, шаг 3) — ремесло словом. Хранится, потому что решает состав ЗАВОЗА
    так же, как решал состав первых полок: без него пополнение у кузнеца однажды принесло
    бы зелье. Незнакомое слово превращается в лавочника, а не отбрасывается.
    """
    if not isinstance(value, dict):
        return None
    name = " ".join(str(value.get("name") or "").split())[:TRADER_NAME_CHARS]
    city = " ".join(str(value.get("city") or "").split())[:PLACE_CHARS]
    place = " ".join(str(value.get("place") or "").split())[:PLACE_CHARS]
    if not trader_key(name, city, place):
        return None
    return {"name": name, "city": city, "place": place,
            "persona": " ".join(str(value.get("persona") or "").split())[:TRADER_PERSONA_CHARS],
            "trade": trader_trade(value.get("trade")),
            "stock": clean_stock(value.get("stock")),
            "visited": _round_number(value.get("visited"))}


def clean_traders(value):
    """Словарь торговцев целиком. Ключи пересобираются из полей записи.

    Ключ НЕ берётся из сейва как есть: правка файла руками могла бы развести ключ
    и поля («борис|эль|рынок» с именем «Клава»), и тогда поиск по городу нашёл бы
    одного, а показал другого. Пересборка делает противоречие невозможным.
    """
    if not isinstance(value, dict):
        return {}
    clean = {}
    for entry in value.values():
        record = clean_trader(entry)
        if record is None:
            continue
        key = trader_key(record["name"], record["city"], record["place"])
        if key in clean:
            continue
        clean[key] = record
        if len(clean) >= TRADERS_LIMIT:
            break
    return clean


def traders_in(traders, city):
    """Торговцы этого города, по одному разу. Пустой город — пустой список.

    Город сравнивается через same_place, а не точной строкой: модель передёргивает
    формулировки («Эль» против «город Эль»), и это уже замерено на маркере МЕСТО.
    """
    if not isinstance(traders, dict) or not clean_place(city):
        return []
    found = []
    for record in traders.values():
        if not isinstance(record, dict):
            continue
        if same_place(record.get("city"), city):
            found.append(record)
    found.sort(key=lambda item: item.get("name") or "")
    return found


def find_trader(traders, place, name="", current=""):
    """Торговец по месту сцены и, если названо, по имени. None — не найден.

    Имя опускается, когда в месте ровно один торговец: игрок в лавке говорит «/buy зелье»,
    а не «/buy Борис зелье», и требовать имя там, где выбора нет, значило бы наказывать
    за очевидное.

    current — имя лавки, к которой отряд подошёл В ЭТОЙ СЦЕНЕ (state["trader_now"],
    этап 34). Оно решает спор, когда в месте несколько лавок, а имя не названо. Это
    правка по живой партии, жалоба дословно: «Не открылся магазин с украшениями».
    В журнале видно, как это вышло: раунд 1 завёл на «торговой площади» лавочника Гримма,
    раунд 3 — ювелира Элвина в ТОМ ЖЕ месте, и с этой секунды витрина погасла у обоих.
    Полки целы, но торговец в месте перестал быть единственным, и код честно отвечал
    «не знаю кто» — на площади лавок и должно быть много, так что случай не редкий, а
    обычный.

    Спрашивать игрока было нечестно вдвойне: сцена ПРЯМО СЕЙЧАС описывает прилавок
    Элвина, то есть ответ известен, и переспрашивать значит требовать у человека то,
    что уже сказано. Двусмысленность остаётся двусмысленностью только если сцена молчит
    или называет лавку, которой в этом месте нет.
    """
    city, spot = place_city(place), place_spot(place)
    here = [record for record in traders_in(traders, city)
            if not spot or not record.get("place") or same_place(record.get("place"), spot)]
    if name:
        target = _yo(" ".join(str(name).split()))
        exact = [record for record in here if _yo(record["name"]) == target]
        if exact:
            return exact[0]
        # Частичное совпадение: «Борис» найдёт «Борис Кузнец». Единственность обязательна,
        # как в match_name: двусмысленность отдаётся человеку, а не решается наугад.
        partial = [record for record in here if target in _yo(record["name"])]
        return partial[0] if len(partial) == 1 else None
    if len(here) == 1:
        return here[0]
    if current and len(here) > 1:
        # Только ТОЧНОЕ имя: частичное совпадение тут решало бы спор наугад, а спор
        # ровно в том, кого из нескольких имел в виду игрок.
        target = _yo(" ".join(str(current).split()))
        named = [record for record in here if _yo(record["name"]) == target]
        if len(named) == 1:
            return named[0]
    return None


def trader_price(record, name):
    """Цена покупки в медяках. None — товара у этого торговца нет.

    Своя цена записи сильнее книжной, книжная берётся из каталога. Один источник на все
    сделки: и покупка, и продажа считают отсюда, иначе выкуп однажды посчитался бы
    от другой цены, чем продажа.

    Название опознаётся тем же match_item, что и в сумке: игрок пишет «зелье», а на
    витрине «зелье лечения», и требовать точного названия значило бы держать две разные
    строгости для двух списков одних и тех же вещей. Двусмысленность («зелье» при двух
    зельях на складе) даёт None, а не догадку.
    """
    line = stock_line(record, name)
    if line is None:
        return None
    if line["price"] is not None:
        return line["price"]
    info = item_info(line["name"])
    return clean_money((info or {}).get("price"))


def stock_line(record, name):
    """Строка витрины по названию или None. Одна точка опознания товара на все сделки.

    Отдельной функцией, потому что зовётся из четырёх мест (цена, покупка, снятие,
    проверка наличия), и четыре разных разбора однажды разошлись бы в том, что считать
    двусмысленностью, — ровно как это было с предметами до match_inventory.
    """
    if not isinstance(record, dict):
        return None
    stock = clean_stock(record.get("stock"))
    index = match_item(name, [line["name"] for line in stock])
    return stock[index] if index is not None else None


def sell_price(name, damaged=False):
    """Сколько торговец ПЛАТИТ за вещь. Ноль — вещь вне каталога, её не выкупают.

    Считается от книжной цены каталога, а не от цены склада: продавать дорогому торговцу
    выгоднее было бы странно — он и покупает дороже, и продаёт дороже. Половина по DMG.

    damaged — вещь снята с тела (этап 25, шаг 3): порублена, в крови и подогнана не по
    тебе. Платят вдвое меньше обычного выкупа, то есть четверть книжной цены. Решение
    пользователя: «трофейное дешевле покупного». Числа боя признак не трогает — ремонт
    у кузнеца снимет его и вернёт полную цену.

    Целочисленно с округлением ВНИЗ: лишний медяк должен оставаться у торговца, а не
    появляться из воздуха. Минимум один медяк за вещь, у которой есть цена, — иначе
    факел (1 мм) выкупался бы за ноль, и игрок не понял бы, почему сделка прошла.
    """
    info = item_info(name)
    if info is None:
        return 0
    price = clean_money(info.get("price"))
    if not price:
        return 0
    payout = price * SELL_NUMERATOR // SELL_DENOMINATOR
    if damaged:
        payout = payout * WORN_SELL_NUMERATOR // WORN_SELL_DENOMINATOR
    return max(COPPER, payout)


def take_stock(record, name, count=1):
    """Снимает товар со склада. Возвращает, сколько снято (0 — нечего снимать).

    Строка с нулём НЕ удаляется: пустая полка — это информация («было, кончилось»), и
    пополнение склада должно знать, чем эта лавка торгует. Удалять её значило бы
    превращать распроданный товар в никогда не существовавший.
    """
    if not isinstance(record, dict):
        return 0
    stock = clean_stock(record.get("stock"))
    line = stock_line({"stock": stock}, name)
    taken = 0
    if line is not None:
        for entry in stock:
            if item_key(entry["name"]) == item_key(line["name"]):
                taken = min(max(0, int(count)), entry["count"])
                entry["count"] -= taken
                break
    record["stock"] = stock
    return taken


def add_stock(record, name, count=1, price=None):
    """Кладёт товар на склад. Возвращает, сколько легло.

    Единственный путь пополнения — и продажей игрока, и завозом (restock_trader), и
    набором ремесла (stock_trade). Товар вне каталога не принимается: витрина обязана
    состоять из вещей с поведением.
    """
    if not isinstance(record, dict):
        return 0
    info = item_info(name)
    if info is None:
        return 0
    stock = clean_stock(record.get("stock"))
    key = item_key(info["name"])
    for line in stock:
        if item_key(line["name"]) == key:
            was = line["count"]
            line["count"] = min(TRADER_COUNT_MAX, was + max(0, int(count)))
            record["stock"] = stock
            return line["count"] - was
    if len(stock) >= TRADER_STOCK_MAX:
        return 0
    stock.append({"name": info["name"],
                  "count": max(0, min(int(count), TRADER_COUNT_MAX)),
                  "price": clean_money(price) if price else None})
    record["stock"] = stock
    return stock[-1]["count"]


def stock_trade(record, trade=None, size=""):
    """Раскладывает по полкам набор ремесла. Возвращает список выложенного.

    Зовётся при создании лавки: хост называет ремесло словом, а полки собирает код
    (этап 25, шаг 3). Ходит через add_stock, а не пишет склад сам, — иначе появился бы
    второй путь пополнения, и потолки (TRADER_STOCK_MAX, TRADER_COUNT_MAX) пришлось бы
    держать в двух местах.

    Уже лежащий товар НЕ трогается: add_stock прибавил бы к нему количество, и повторный
    «/trader Гарен кузнец» удваивал бы полку. Лавка, которую заводят второй раз, — это
    та же лавка, а не новая поставка; поставки делает завоз по времени.

    ДВЕ ЧАСТИ ПОЛКИ (этап 30). Живая жалоба была прямая: «у кузнеца постоянно один и тот
    же список товаров». Так и было — TRADE_STOCK раскладывался буквально, без единого
    обращения к кубику, и две кузницы в разных городах выкладывали посимвольно одно и то же.

    Теперь ядро (TRADE_STOCK) лежит у ремесла всегда, а дополнение (TRADE_EXTRA)
    ПЕРЕМЕШИВАЕТСЯ и добирается до предела поселения (town_stock_limit). Размер решает
    богатство полки, как в DMG, где набор ремесленников идёт от размера поселения.

    Перемешивание идёт по СИДУ ОТ КЛЮЧА ЛАВКИ, а не свободным кубиком, и это главное
    решение здесь: полка обязана быть ОДНОЙ И ТОЙ ЖЕ при каждом заходе. Свободный кубик
    дал бы «вернулся, а меча нет», то есть заменил бы однообразие на нечто худшее —
    склад, который не является памятью. Сид из имени+города+места означает, что две
    кузницы разных городов торгуют разным, а одна и та же кузница — постоянна, причём
    без единого лишнего байта в сейве.

    size — слово размера поселения ИЗ ТЕКУЩЕЙ СЦЕНЫ, и в записи лавки оно не хранится
    намеренно: размер нужен ровно один раз, в момент раскладки, а поле в сейве стало бы
    вторым источником правды о поселении и разошлось бы с меткой РАЗМЕР той же сцены.
    """
    if not isinstance(record, dict):
        return []
    key = trader_trade(trade if trade is not None else record.get("trade"))
    have = {item_key(line["name"]) for line in clean_stock(record.get("stock"))}
    laid = []

    def put(name, count):
        """Выложить позицию, если её ещё нет. True — легла."""
        info = item_info(name)
        if info is None or item_key(info["name"]) in have:
            return False
        if not add_stock(record, name, count):
            return False
        have.add(item_key(info["name"]))
        laid.append(f"{info['name']} ×{count}" if count > 1 else info["name"])
        return True

    for name, count in TRADE_STOCK.get(key) or ():
        put(name, count)
    limit = town_stock_limit(size)
    extra = list(TRADE_EXTRA.get(key) or ())
    # Свой генератор, а не общий random: глобальный сид принадлежит всей игре, и сдвигать
    # его раскладкой полки значило бы менять броски боя от того, в какую лавку зашёл отряд.
    random.Random(trader_key(record.get("name"), record.get("city"),
                             record.get("place"))).shuffle(extra)
    for name, count in extra:
        if len(have) >= limit:
            break
        put(name, count)
    return laid


def restock_trader(record, round_number, rng=None):
    """Завоз товара, если с последнего визита прошло достаточно раундов.

    Возвращает список пополненного («зелье лечения ×1») или пустой список.

    Правила — решение пользователя целиком: «максимум пара предметов за раз, и не раньше
    чем через 5 ходов с последнего визита». Без завоза расходники кончались бы навсегда
    (зелья в лавке конечны, а купить их больше негде), с завозом темп поставок становится
    игровым ресурсом: вернуться через десять раундов выгоднее, чем через два.

    Пополняются ТОЛЬКО те позиции, которыми лавка уже торговала, — по строкам с нулём,
    которые take_stock намеренно не удаляет. Новых товаров завоз не придумывает: чем
    торгует лавка, решает хост или сцена, а не кубик, иначе у кузнеца однажды появилось
    бы зелье лечения без всякой причины.

    Ремесло (этап 25, шаг 3) этого правила не меняет: набор TRADE_STOCK раскладывается
    ОДИН РАЗ при создании лавки, а дальше склад живёт своей памятью. Иначе завоз возвращал
    бы проданный меч у кузнеца, но не проданный меч у лавочника, и «полка помнит» стало бы
    зависеть от ремесла.

    Раунд последнего визита ОБНОВЛЯЕТСЯ здесь же: иначе второй заход в том же раунде
    завёз бы товар второй раз.
    """
    if not isinstance(record, dict):
        return []
    last = _round_number(record.get("visited"))
    now = _round_number(round_number)
    # Ноль в visited значит «сделок ещё не было»: полки такой лавки трогать не надо —
    # её склад и есть тот, что задали при создании.
    if not last or now - last < RESTOCK_ROUNDS:
        return []
    source = rng or random
    empty = [line for line in clean_stock(record.get("stock")) if not line["count"]]
    if not empty:
        record["visited"] = now
        return []
    brought = []
    for line in empty[:RESTOCK_ITEMS_MAX]:
        count = source.randint(1, RESTOCK_COUNT_MAX)
        if add_stock(record, line["name"], count):
            brought.append(f"{line['name']} ×{count}" if count > 1 else line["name"])
    record["visited"] = now
    return brought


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
    «атакует» — «отступает».

    ТРЕТЬЯ сверка (этап 26): «держит дистанцию» ВПЛОТНУЮ — тоже ложь, и она была дороже
    остальных. Слово отдаления не только описывает, оно ЕДИНСТВЕННОЕ слово модели, которое
    влияет на механику: ближний боец с таким намерением пропускает атаку (enemy_attacks).
    Враг, стоящий в клетке от героя и назвавший «держит дистанцию», получал за это право
    не бить — и живая партия увидела ровно то, на что пожаловалась: «они снова не нанесли
    удар и даже не попытались атаковать». Дистанции он при этом не держит: он в рукопашной.
    Поэтому слово отдаления, не подтверждённое РОСТОМ дистанции, вплотную становится
    «атакует». Отход, который реально увеличил разрыв, остаётся отходом, даже если враг
    всё ещё рядом, — тогда за него платят провоцированной атакой, а не безнаказанностью.
    """
    if not targets or not before or not after:
        return intent
    was = min(cell_distance(before, spot) for spot in targets)
    now = min(cell_distance(after, spot) for spot in targets)
    if now < was and intent in AWAY_INTENTS:
        return INTENT_CLOSE
    if now > was and intent in TOWARD_INTENTS:
        return INTENT_RETREAT
    if intent in AWAY_INTENTS and now <= rules.MELEE_REACH and now >= was:
        return INTENT_ATTACK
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

    Здесь же павший ЗАПИСЫВАЕТСЯ в battle["fallen"] (этап 23): добыча считается в конце
    боя, а к тому моменту юнита в units уже нет — его снял этот самый вызов. Список
    ведётся ЗДЕСЬ, а не на четырёх местах, откуда врагу наносят урон (удар, площадь,
    склянка, реакция), потому что пятое такое место однажды появилось бы без записи,
    и добыча с убитого им врага молча пропала бы.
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
        # Имя и ИСТОЧНИК чисел: по источнику loot_pool узнаёт пул незнакомого существа.
        # Записывается до pop, потому что после него спрашивать уже некого.
        #
        # Роль и природа — тем же заходом и по той же причине (этап 25, шаг 2): с тела
        # падает то, что на нём было надето, а узнать это можно только пока юнит есть.
        fallen = battle.setdefault("fallen", [])
        if isinstance(fallen, list) and len(fallen) < LOOT_MAX_FALLEN:
            fallen.append({"name": name, "source": unit_loot_source(unit),
                           "ranged": bool(unit.get("ranged")),
                           "nature": unit_nature(unit, name)})
        units.pop(name, None)
    return result


def resolve_attack(attacker, defender, ranged=False, rng=None, roller=None, unarmed=False):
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

    unarmed=True — удар кулаком вместо надетого оружия (этап 29). Признак идёт СКВОЗЬ,
    к формуле урона и к характеристике, а не подменяет числа после броска: иначе
    попадание считалось бы мечом, а урон рукой.
    """
    ac = unit_ac(defender)
    attack = rules.attack_check(attacker, ac, ranged=ranged, rng=rng,
                               bonus=unit_attack_bonus(attacker, ranged, unarmed))
    formula = unit_damage_formula(attacker, unarmed)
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
    bonus = damage_bonus(attacker, ranged, unarmed)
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
    """Применяет дельты сумки. Возвращает (новый список записей, список изменений).

    Единственный путь изменения инвентаря: и /give, и /drop, и передача, и будущая
    добыча идут сюда. Иначе проверки пришлось бы держать в четырёх местах, и они бы
    разъехались. С этапа 22 сюда НЕ ходит рассказчик — сумки он больше не видит.

    Изменение: {"add": bool, "item": str, "ok": bool, "reason": код, "uses": int|None}.
    При успешном снятии в item лежит название КАК ОНО ЛЕЖАЛО в сумке, а не как его
    назвали: игрок написал «верёвкой», а снялась «верёвка», и объявлять надо второе.

    Заряды вместо повторов. Второй факел не занимает второй слот, а добавляет заряд
    имеющемуся; снятие тратит ОДИН заряд и убирает слот, только когда он опустел. До
    этапа 22 два факела были двумя строками, но у записи есть заряды, и держать «факел
    (1 заряд)» рядом с «факел (1 заряд)» значило бы занимать два места из двадцати
    под одну и ту же вещь. Безлимитную вещь (верёвка) второй раз выдать нельзя —
    ITEM_DUPLICATE: одна верёвка и есть одна верёвка.

    trusted=False оставлен для ненадёжных источников (сейв, чужой код): тогда предмета
    вне каталога добавить нельзя. Раньше этим флагом ограничивали рассказчика, но он
    сумку больше не трогает вовсе — теперь флаг охраняет схему, а не модель.

    Снятия применяются раньше добавлений. Иначе обмен в полной сумке («+ меч», «- щит»)
    отказывал бы в мече из-за предмета, который в том же раунде уходит.

    damaged=True у дельты (этап 25, шаг 3) кладёт вещь ПОРЧЕНОЙ: так входит добыча,
    снятая с тела. Признаком дельты, а не отдельной функцией, потому что путь в сумку
    обязан остаться один: своя «положить трофей» немедленно разошлась бы с этой в
    потолках, зарядах и слиянии повторов.
    """
    bag = clean_inventory(inventory)
    changes = []
    deltas = [entry for entry in (deltas if isinstance(deltas, list) else [])
              if isinstance(entry, dict) and isinstance(entry.get("item"), str)]

    def record(add, item, reason="", uses=None):
        changes.append({"add": add, "item": item, "ok": not reason,
                        "reason": reason, "uses": uses})

    for entry in sorted(deltas, key=lambda item: bool(item.get("add"))):
        name = " ".join(entry["item"].split())[:ITEM_CHARS]
        if not name:
            continue
        if not entry.get("add"):
            index = match_item(name, [item["name"] for item in bag])
            if index is None:
                # Нет и «непонятно который» — разные отказы: во втором случае предмет есть,
                # и игроку надо сказать другое, поэтому различаем по числу разных ключей.
                key = item_key(name)
                candidates = {item_key(item["name"]) for item in bag
                              if key and item_key(item["name"])[:len(key)] == key}
                record(False, name, ITEM_AMBIGUOUS if len(candidates) > 1 else ITEM_MISSING)
                continue
            item = bag[index]
            # Снятие тратит один заряд: у зелья ×3 отдают одно зелье, а не все три.
            # Безлимитная вещь уходит целиком — делить верёвку на заряды нечем.
            if isinstance(item["uses"], int) and item["uses"] > 1:
                item["uses"] -= 1
                record(False, item["name"], uses=item["uses"])
            else:
                bag.pop(index)
                record(False, item["name"], uses=0)
            continue
        template = item_template(name, entry.get("damaged"))
        if template is None:
            record(True, name, ITEM_MISSING)
            continue
        if not trusted and item_info(template["name"]) is None:
            # Ненадёжный источник не вправе изобретать предметы: у вещи вне каталога
            # нет поведения, и её появление из сейва или чужого кода — это молчаливая
            # порча схемы, а не находка.
            record(True, name, ITEM_MISSING)
            continue
        same = next((item for item in bag
                     if item_key(item["name"]) == item_key(template["name"])), None)
        if same is not None:
            if same["uses"] is None or template["uses"] is None:
                record(True, template["name"], ITEM_DUPLICATE)
                continue
            if same["uses"] + template["uses"] > item_uses_max(template["name"]):
                record(True, template["name"], ITEM_TOO_MANY)
                continue
            same["uses"] += template["uses"]
            # Признак порчи у слитого стака живёт по правилу clean_inventory: порчен
            # только тот, у кого порчено ВСЁ. Иначе один трофейный факел, добавленный
            # к трём купленным, обесценил бы все четыре — то есть молча уменьшил бы
            # кошелёк игрока. Правило повторено здесь, а не унаследовано молчанием:
            # без этой строки признак стака зависел бы от того, чинили сумку после
            # добавления или нет.
            same["damaged"] = same["damaged"] and template["damaged"]
            record(True, same["name"], uses=same["uses"])
            continue
        if len(bag) >= limit:
            # Самое старое НЕ вытесняем: предмет — то, чем игрок рассчитывает
            # воспользоваться, и молча забрать его нельзя.
            record(True, template["name"], ITEM_FULL)
            continue
        bag.append(dict(template))
        record(True, template["name"], uses=template["uses"])
    return bag, changes


def match_inventory(player, argument):
    """Индекс предмета в сумке игрока или None. Падежи и Ё/Е понимаются.

    Одна точка опознания на все команды (/use, /pass, /drop, будущая торговля): игрок
    называет вещь как ему удобно, и три разных разбора однажды разошлись бы в том,
    что считать двусмысленностью.
    """
    if not isinstance(player, dict):
        return None
    argument = " ".join(str(argument or "").split())
    if not argument:
        return None
    return match_item(argument, inventory_names(player.get("inventory")))


def spend_item(player, index):
    """Тратит ОДИН заряд предмета в сумке. Единственный путь расхода.

    Возвращает {"spent": bool, "left": int}: spent=True — предмет израсходован
    и убран из сумки. Безлимитная вещь (uses=None) не тратится вовсе.

    Отдельная функция, потому что расход происходит в двух разных местах: у предметов
    с эффектом на месте (use_item) и у метательных, чей исход считает сервер по карте.
    Две копии «уменьшить и, если ноль, удалить» однажды разошлись бы, и склянка стала
    бы бесконечной.
    """
    if not isinstance(player, dict):
        return {"spent": False, "left": 0}
    bag = clean_inventory(player.get("inventory"))
    player["inventory"] = bag
    if not isinstance(index, int) or not 0 <= index < len(bag):
        return {"spent": False, "left": 0}
    item = bag[index]
    if item["uses"] is None:
        return {"spent": False, "left": 0}
    item["uses"] -= 1
    if item["uses"] < 1:
        bag.pop(index)
        return {"spent": True, "left": 0}
    return {"spent": False, "left": item["uses"]}


def cured_conditions(player, words):
    """Снимает состояния, чьи слова совпали с приметами предмета. Возвращает снятое.

    Приметы — куски слов («отравл»), а не полные названия: рассказчик пишет состояние
    свободным текстом («сильно отравлен», «отравление ядом гоблина»), и совпадать
    с закрытым списком оно не будет никогда. Закрытый список состояний — отдельный
    пункт плана; до него противоядие ищет по корню слова.
    """
    if not isinstance(player, dict):
        return []
    marks = [_yo(word) for word in (words or ()) if str(word or "").strip()]
    if not marks:
        return []
    kept, removed = [], []
    for entry in clean_conditions(player.get("conditions")):
        text = _yo(entry["text"])
        if any(mark in text for mark in marks):
            removed.append(entry["text"])
        else:
            kept.append(entry)
    if removed:
        player["conditions"] = kept
    return removed


def use_inventory(player, argument, roller=None):
    """Использует предмет из сумки. Логика ЗДЕСЬ, рассказчик участия не принимает.

    Возвращает разложенный результат: что использовано, какой эффект, что изменилось.
    Так предмет нельзя «перепить» хитрой формулировкой заявки: сколько бы игрок ни
    написал прозы про глоток, списывает код.

    Эффекты по видам каталога:
      tool   — состояние не меняется, использование только объявляется;
      heal   — бросок формулы каталога и лечение через ОБЫЧНЫЙ apply_hp;
      cure   — снятие состояний по приметам записи;
      light  — состояние со сроком (горящий факел модель видит в карточке);
      throw  — ОТКАЗ с кодом ITEM_NEEDS_TARGET: исход считает сервер по карте, потому
               что здесь нет ни цели, ни поля, ни правил дальности;
      weapon/armor/shield — ОТКАЗ с кодом ITEM_NEEDS_EQUIP: снаряжение надевают
               (equip_item), а не применяют. Молчаливое «использует меч» без следствий
               было бы ровно тем диссонансом, против которого сделан этап 25;
      ammo   — ОТКАЗ с кодом ITEM_NOT_USABLE: боеприпас тратит выстрел, а не игрок;
      valuable — ОТКАЗ тем же кодом: у ценности нет применения вовсе, её продают.
               Отдельный вид (kind в ответе) нужен серверу для фразы: «его тратит
               выстрел» про шкуру тролля было бы неправдой. Отказ, а не молчаливое
               объявление как у tool: игрок, потративший действие на клык, обязан
               узнать, что это ничего не даёт.

    Лечение через apply_hp, а не прямой записью в hp, по той же причине, что и везде:
    кап по максимуму, единственность пути и структурная проверка «мимо машины состояний
    не пройти» достаются бесплатно.
    """
    if not isinstance(player, dict):
        return {"ok": False, "reason": ITEM_MISSING}
    bag = clean_inventory(player.get("inventory"))
    player["inventory"] = bag
    index = match_inventory(player, argument)
    if index is None:
        key = item_key(" ".join(str(argument or "").split()))
        candidates = {item_key(item["name"]) for item in bag
                      if key and item_key(item["name"])[:len(key)] == key}
        return {"ok": False,
                "reason": ITEM_AMBIGUOUS if len(candidates) > 1 else ITEM_MISSING}
    item = bag[index]
    info = item_info(item["name"]) or {}
    kind = item_kind(info)
    result = {"ok": True, "item": item["name"], "effect": kind,
              "description": info.get("description") or "",
              "spent": False, "left": item["uses"]}
    if kind in (ITEM_WEAPON, ITEM_ARMOR, ITEM_SHIELD):
        return {"ok": False, "reason": ITEM_NEEDS_EQUIP, "item": item["name"],
                "slot": item_slot(info)}
    if kind == ITEM_AMMO:
        return {"ok": False, "reason": ITEM_NOT_USABLE, "item": item["name"],
                "kind": kind}
    if kind == ITEM_VALUABLE:
        # Ценность НЕ применяется: у неё есть цена и больше ничего. Тот же код отказа,
        # что у боеприпаса, — оба «не применяются в принципе», — но вид уходит в ответ,
        # чтобы сервер сказал ПОЧЕМУ: у стрел причина «тратит выстрел», у клыка
        # «ни на что не годен, но за него платят».
        return {"ok": False, "reason": ITEM_NOT_USABLE, "item": item["name"],
                "kind": kind}
    if kind == ITEM_THROW:
        # Наводимый предмет: цель, дальность и видимость — свойства ПОЛЯ, и решать их
        # обязан сервер (той же функцией can_reach_cell, что у удара и заклинания).
        return {"ok": False, "reason": ITEM_NEEDS_TARGET, "item": item["name"],
                "info": info}
    if kind == ITEM_HEAL:
        total, dice = roll_damage(str(info.get("heal") or "1d4"), roller)
        healed = apply_hp(player, max(1, total))
        if not healed["ok"]:
            # Лечить некого (мёртв): заряд НЕ тратим. Иначе игрок терял бы зелье
            # ровно в тот момент, когда оно и так не помогло.
            return {"ok": False, "reason": healed["reason"], "item": item["name"]}
        # Отчёт о лечении собирается ОДНИМ литералом, а не присваиванием по ключу "hp":
        # структурная проверка «единственный путь изменения hp» (stage9, блок Z) смотрит
        # именно на присваивания по ключу, и обходить её здесь было бы ровно тем сортом
        # исключения, из-за которого правило перестаёт быть правилом. То же решение,
        # что в clean_unit_combat.
        result = {**result, "heal": max(1, total), "dice": dice, "hp": healed}
    elif kind == ITEM_CURE:
        result["cured"] = cured_conditions(player, info.get("cures"))
    elif kind == ITEM_LIGHT:
        rounds = info.get("rounds")
        rounds = rounds if isinstance(rounds, int) and not isinstance(rounds, bool) \
            and rounds > 0 else CONDITION_DEFAULT_ROUNDS
        text = str(info.get("condition") or item["name"])
        add_condition(player, text, min(rounds, CONDITION_ROUNDS_MAX))
        result["condition"] = text
        result["rounds"] = min(rounds, CONDITION_ROUNDS_MAX)
    spent = spend_item(player, index)
    result["spent"] = spent["spent"]
    result["left"] = spent["left"] if not spent["spent"] else 0
    return result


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
# Какую долю запаса вправе снять ОДИН блок ХП рассказчика вне боя (этап 27).
# Треть — решение пользователя после живой партии: «урон вне боя должен быть, но для
# каких-то особых событий». Прежний предел (|дельта| <= максимум ХП в apply_hp) особым
# событием не ограничивал ничего: у персонажа первого уровня с 10 ХП модель законно
# снимала все десять одной строкой, и «бродячие собаки укусили до начала боя» могли
# положить героя раньше, чем бой вообще начался.
#
# Доля, а не число: у волшебника первого уровня и воина пятого «серьёзная рана» — это
# разные числа, а «треть запаса» одинаково читается на любом уровне. Знаменателем, а не
# дробью 0.33: здоровье целое, и float здесь однажды дал бы 3.3333.
PEACE_DAMAGE_SHARE = 3


def peace_damage_limit(player):
    """Сколько урона максимум вправе нанести рассказчик вне боя. Не меньше 1.

    Минимум единица нужен персонажу с 1-2 ХП: обрезка в ноль превратила бы законную
    ловушку в «ничего не случилось», а игрок увидел бы прозу про рану без раны.
    """
    return max(1, effective_max_hp(player) // PEACE_DAMAGE_SHARE)


def cap_peace_damage(player, delta):
    """Обрезает урон рассказчика вне боя до трети запаса. Возвращает (дельта, срезано?).

    Отдельной функцией, а не проверкой внутри apply_hp, по границе ответственности:
    apply_hp — единственный путь ЛЮБОГО изменения здоровья, включая посчитанный кодом
    урон Огненного шара, который законно бывает больше трети. Обрезать надо не «всякую
    большую дельту», а именно ту, которую придумала модель в мирной сцене.

    Лечение не трогает: предел стоит против выдуманной смерти, а не против выдуманного
    спасения, и живой замер этапа 9 на лечении перекосов не показал.
    """
    if not isinstance(delta, int) or isinstance(delta, bool) or delta >= 0:
        return delta, False
    limit = peace_damage_limit(player)
    if -delta <= limit:
        return delta, False
    return -limit, True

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

    Штамп места (этап 31) чинится тем же способом, что actions и rolls: отсутствие поля
    законно — так выглядят все ходы до этапа, и восстановить его нечем. Пустая строка
    значит «место неизвестно», и сворачивание такое событие никуда не запишет.
    """
    if "public" not in turn and "story" in turn:
        turn["public"] = turn.pop("story")
    if not isinstance(turn.get("public"), str):
        turn["public"] = ""
    turn["private"] = clean_private(turn.get("private"))
    turn["place"] = clean_place(turn.get("place"))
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
        # Миграция предметов ДО цикла дефолтов, и именно по ОТСУТСТВИЮ ключа: после
        # дефолтов пустой список неотличим от «всё потрачено», а выдавать набор заново
        # значило бы дарить верёвку при каждой загрузке. Ключ появился в сейве —
        # миграция сделана навсегда.
        #
        # Этап 22 слил два хранилища в одно. Старый сейв держит здесь ПЛОСКИЕ СТРОКИ,
        # а рядом отдельное поле gear с записями — оба переезжают в inventory записями.
        # gear после переезда удаляется: оставить его значило бы держать в сейве второе
        # хранилище, которое никто не читает, и однажды кто-нибудь его снова прочтёт.
        if "inventory" not in player and "gear" not in player:
            player["inventory"] = [item_template(name) for name in STARTER_ITEMS]
            # Стартовое снаряжение сразу НА персонаже, а не в мешке. Иначе первый бой
            # каждый новый игрок дрался бы кулаками, имея меч в сумке, — и это выглядело
            # бы поломкой, а не правилом. Надевание идёт ЕДИНСТВЕННЫМ путём (equip_item),
            # поэтому проверки слотов и двуручности здесь бесплатны.
            for name in STARTER_ITEMS:
                if item_slot(name):
                    equip_item(player, name)
        else:
            # Списки берутся ЯВНОЙ проверкой типа, а не через `or []`: строка вместо
            # списка (битый сейв, правка руками) сложилась бы ПОСИМВОЛЬНО, и сумка
            # превратилась бы в двадцать однобуквенных предметов.
            old_bag = player.get("inventory")
            old_gear = player.get("gear")
            merged = (old_bag if isinstance(old_bag, list) else []) \
                + (old_gear if isinstance(old_gear, list) else [])
            player["inventory"] = clean_inventory(merged)
        player.pop("gear", None)
        # Признак «сейв не знал про манну» снимаем ДО цикла дефолтов: он допишет
        # mana_max нулём, и после него отсутствие ключа неотличимо от истраченного
        # пула. Та же логика, что у снаряжения выше, и по той же причине.
        mana_unknown = "mana_max" not in player
        # То же и с версией единиц кошелька, и цена ошибки здесь выше: цикл дефолтов
        # допишет money_version СРАЗУ ТЕКУЩЕЙ версией, и миграция ниже решит, что сейв
        # уже новый, — кошелёк старого персонажа молча уменьшился бы в сто раз. Поймано
        # первым же прогоном миграции: 25 золотых превратились в 25 медяков.
        money_version = player.get("money_version")
        money_version = money_version if isinstance(money_version, int) \
            and not isinstance(money_version, bool) else 0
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
        # Кошелёк: единственный путь — clean_money, как apply_hp для здоровья.
        # МИГРАЦИЯ ЕДИНИЦ (этап 24): до неё кошелёк хранился в целых золотых, теперь
        # в медяках. Признак — версия, а не величина суммы: «25» в старом сейве это
        # 25 золотых, в новом 25 медяков, и различить их по числу невозможно в принципе.
        # Умножаем ДО clean_money, чтобы потолок применился к новым единицам.
        if money_version < MONEY_VERSION:
            player["gold"] = clean_money(player.get("gold")) * GOLD
        player["money_version"] = MONEY_VERSION
        player["gold"] = clean_money(player.get("gold"))
        # Уровень/опыт: мусор откатывает к первому уровню и нулю. Опыт НЕ деньги, поэтому
        # чистится своим clean_count — миграция единиц его не касается.
        level = player.get("level")
        player["level"] = level if isinstance(level, int) and not isinstance(level, bool) \
            and 1 <= level <= MAX_LEVEL else 1
        player["xp"] = clean_count(player.get("xp"))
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
        # Слоты снаряжения чинятся ПОСЛЕ сумки и по ней: вещь, которой в сумке нет,
        # из слота выпадает. Порядок обязателен — по неубранной сумке слот сверялся бы
        # со старыми строками, и надетый доспех терялся бы на каждой загрузке.
        #
        # Размер чинится ДО слотов и по той же причине: мерка решает, остаётся ли доспех
        # на теле (clean_equipped), и по неубранному полю великан в латах великана
        # разоблачался бы как человек. Незаданный размер остаётся ПУСТЫМ, а не становится
        # средним: пустота значит «никто не спрашивал», и player_size отвечает за неё
        # человеческой меркой сам. Записать «средний» здесь значило бы утверждать, что
        # игрок выбрал его, — и /size перестал бы отличаться от умолчания. Мусорное слово,
        # наоборот, приводится к размеру: «гном» игрок вводит сам и ждёт, что его поймут.
        player["size"] = clean_size(player["size"]) if player["size"].strip() else ""
        player["equipped"] = clean_equipped(player.get("equipped"), player["inventory"],
                                            player_size(player))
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
    # Скорость игроков на карте — из карточек: доспех не по силам отнимает клетки, и
    # число в юните обязано догонять снаряжение, а не отставать от него на бой.
    sync_unit_speeds(state)
    state["scene_type"] = correct_scene_type(state.get("scene_type")) or DEFAULT_SCENE_TYPE
    # Текущее место сцены (МЕСТО-маркер). Фундамент торговцев, памяти мест и дорог.
    state["place"] = clean_place(state.get("place"))
    # Размер поселения (этап 30). Хранится СЛОВОМ, а не числом позиций: число выводится
    # таблицей TOWN_STOCK, и держать его в сейве значило бы, что правка баланса не доедет
    # до уже начатых партий. Пустая строка законна — это «модель ещё не называла размер»,
    # и town_size даст умолчание там, где размер понадобится.
    town = state.get("town")
    state["town"] = town_size(town) if str(town or "").strip() else ""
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
    # Торговцы (этап 24): склад живёт на сервере, а не в памяти модели. Ключи
    # пересобираются из полей, поэтому правка сейва руками не может развести ключ
    # и запись.
    state["traders"] = clean_traders(state.get("traders"))
    # Лавка, к которой отряд подошёл ПРЯМО СЕЙЧАС (этап 34) — имя из блока ТОРГОВЕЦ
    # последней сцены. Нужна затем, что в одном месте лавок бывает несколько, а витрина
    # одна: см. find_trader. Хранится ИМЕНЕМ, а не ключом, потому что ключ пересобирается
    # из полей записи, и второй его источник в сейве разошёлся бы с первым при переезде
    # лавки в другую точку места.
    current = state.get("trader_now")
    state["trader_now"] = " ".join(current.split())[:TRADER_NAME_CHARS] \
        if isinstance(current, str) else ""
    # Память мест (этап 31). Потолка у реестра нет намеренно: построенный мир не должен
    # начинать создаваться заново, а цена промпта ограничена ВЫБОРКОЙ (ближние подробно,
    # дальние строкой), а не размером реестра. Старый сейв получает пустой словарь: восстановить
    # штампы из истории нечем — угадывать, в каком городе шёл раунд 12, значит выдумывать факты.
    state["places"] = clean_places(state.get("places"))
    # Хост — имя того, кому можно /enemy и /trader. Ставит его сервер при входе первого
    # игрока; здесь только чистка типа, потому что мусор в этом поле означал бы, что
    # хостовые команды недоступны никому (сравнение с именем игрока никогда не совпадёт).
    host = state.get("host")
    state["host"] = " ".join(host.split())[:32] if isinstance(host, str) else ""
    # Миграция идёт после проверки типов: к этому моменту events заведомо список.
    _migrate_digest(state)
    state["events"] = clean_events(state["events"])
    return state


def load_state():
    # Перенос из прежнего места (рядом с exe) в папку save/ — здесь, а не в main:
    # load_state зовут и сервер, и тесты, и это единственная точка, через которую
    # сейв попадает в игру. Перенос копией, поэтому повторный запуск старой сборки
    # по-прежнему найдёт свой файл.
    moved = config.migrate_state_file()
    if moved is not None:
        print(f"сохранение перенесено: {moved} -> {config.STATE_FILE} "
              f"(старый файл оставлен копией)")
    path = config.STATE_FILE
    if not path.exists():
        return default_state()
    try:
        return normalize(json.loads(path.read_text(encoding="utf-8")))
    except (ValueError, OSError) as error:
        backup = path.with_suffix(".broken.json")
        print(f"save.json не прочитан ({error}); старый файл сохранён как {backup.name}, начинаю с чистого состояния")
        # В журнал тоже, и уровнем ERROR: для игрока это самая тяжёлая потеря из
        # возможных — партия начинается заново, — а следом до этапа 33 была одна строка
        # в консоли сервера, которая закрывается вместе с окном.
        diag.error(f"сейв {path} не прочитан ({error}); отложен как {backup.name}, "
                   f"партия начинается с чистого состояния")
        diag.count("нечитаемых сейвов")
        try:
            os.replace(path, backup)
        except OSError:
            pass
        return default_state()


def save_state(state):
    """Пишет через временный файл: прерванное сохранение не оставит битый сейв."""
    path = config.STATE_FILE
    # Папка может не существовать: в свежей установке save/ ещё нет, а сейв пишется
    # раньше любого переноса — например, когда игрок только вошёл и назвал персонажа.
    config.ensure_save_dir(path)
    temporary = path.with_suffix(".tmp")
    try:
        temporary.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporary, path)
    except OSError as error:
        print(f"не удалось сохранить состояние: {error}")
        # Молчащая неудача записи означает, что партия идёт «в воздухе»: игроки
        # играют, а после закрытия сервера не останется ничего. Такое обязано быть
        # в журнале, иначе потеря обнаружится только в следующий вечер.
        diag.error(f"состояние не сохранено в {path}: {error}")
        diag.count("неудачных сохранений")
