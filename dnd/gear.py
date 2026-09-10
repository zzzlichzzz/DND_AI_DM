"""Снаряжение: сумка, надетое и класс брони. Механика этапов 22-25 целиком.

Что здесь: чистка сумки (запись {name, uses, damaged}, слияние одинаковых со
сложением зарядов), чистка надетого, слоты, надевание/снятие (ЕДИНСТВЕННЫЙ путь
заполнения слота), мерка персонажа и доспеха, видимость предметов, строки сумки
и надетого для промпта, индекс предмета в сумке по слову (падежи и Ё/Е) и класс
брони по правилу 5e: доспех из слота, Ловкость по правилу доспеха, щит, заклинание
«Щит» состоянием.

Дом — ВЕРХНИЙ уровень рядом со state.py, как у карточки героя (этап 43): это не
справочник о мире и не место, а состояние персонажа. Вниз смотрит в каталог
предметов (dnd/content/items.py), слой слова (dnd/text.py), эффекты (dnd/effects.py)
и модификатор характеристики (dnd/vitals.py). Наверх не смотрит никто.

ГРАНИЦА. Поля карточки inventory и equipped пишут только здешние функции
(clean_inventory, equip_item, unequip_item, set_size) — но через фасад их зовёт
и сервер, и сборка сейва: normalize осталась в state.py, это её вопрос.
apply_items (добыча и покупки), use_inventory (предмет в игре: зелье лечит,
факел жжётся) и spend_item живут в dnd/inventory.py — это вопросы предмета-в-деле,
а не формы сумки.
"""


try:
    from .content.items import (DEFAULT_SIZE, EQUIP_SLOTS, INVENTORY_LIMIT,
                                ITEM_CHARS, ITEM_TOOL, SHIELD_AC_BONUS, SIZES,
                                SLOT_ARMOR, SLOT_SHIELD, SLOT_WEAPON,
                                VISIBLE_ITEMS_MAX, clean_size, item_info,
                                item_kind, item_size, item_slot, item_template,
                                item_uses_default, item_uses_max, player_size,
                                size_fits)
    from .effects import clean_conditions
    from .text import item_key, match_item
    from .vitals import ability_mod
except ImportError:
    # Прямой запуск из каталога dnd (плоские имена, урок этапа 35). Ветка законна
    # ровно потому, что gear.py — модуль ВЕРХНЕГО уровня, как state.py: его дом
    # считают по факту дерева, а не по положению в пакете.
    from content.items import (DEFAULT_SIZE, EQUIP_SLOTS, INVENTORY_LIMIT,
                               ITEM_CHARS, ITEM_TOOL, SHIELD_AC_BONUS, SIZES,
                               SLOT_ARMOR, SLOT_SHIELD, SLOT_WEAPON,
                               VISIBLE_ITEMS_MAX, clean_size, item_info,
                               item_kind, item_size, item_slot, item_template,
                               item_uses_default, item_uses_max, player_size,
                               size_fits)
    from effects import clean_conditions
    from text import item_key, match_item
    from vitals import ability_mod

try:
    from .class_features import fighting_style_ac_bonus
except ImportError:
    from class_features import fighting_style_ac_bonus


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

    Функция живёт в gear.py, а не в команде сервера, потому что правка слотов —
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
    return base + fighting_style_ac_bonus(player, armor is not None) \
        + (2 if spell_shield else 0)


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
