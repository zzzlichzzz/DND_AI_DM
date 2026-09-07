"""Боевые числа юнитов: профиль, КД, атака, урон, спасбросок, природа и снаряжение.

Что здесь: профиль класса (от ТЕЛ к жизни, манне, заклинаниям и умениям),
числа врага и игрока из снаряжения (бонус атаки, формула урона, спасбросок),
«это ли враг», происхождение и природа существа, источник добычи, степень раны
и чистка боевых полей карточки при повороте к бою. Бросок кубика (roll_damage)
тоже здесь: и заклинанию, и оружию, и добыче нужен один и тот же закон.

Дом — НИЖНИЙ слой пакета dnd/battle, как intent: числа юнита знают только
справочники мира (бестиарий, каталог), карточку героя (vitals), снаряжение
(gear) и самих себя. Поле и намерения выше них не нужны им; их сюда же
притянуло замыкание зависимостей, доказанное на этапе 47.

ГРАНИЦА. Команды боя (attack_cmd, use_cmd) остались на сервере, применение
урона к юниту и разрешение атаки по клетке (apply_unit_hp, resolve_attack) —
в state.py: это вопросы боя в ходе, а не числа. Лут и движение тоже ждут
своих этапов. Фасад dnd/state.py пере-экспортирует всё здешнее.
"""


import re
import random

try:
    from .. import rules
    from ..config import _number
    from ..text import _yo
    from ..vitals import ability_mod
except ImportError:
    # Прямой запуск из каталога dnd (плоские имена, урок этапа 35). Ветка законна
    # ровно потому, что stats.py — модуль нижнего слоя пакета, как intent.py
    # (эта же попытка-фолбэк), и его дом считают по факту дерева.
    import rules
    from config import _number
    from text import _yo
    from vitals import ability_mod

try:
    from ..gear import armor_class, worn_info
    from ..content.bestiary import (DEFAULT_NATURE, ENEMY_TIERS, ROLE_RANGED,
                                    bestiary_entry, creature_kit, creature_nature,
                                    enemy_nature, enemy_role, enemy_tier)
    from ..content.items import SLOT_SHIELD, SLOT_WEAPON
except ImportError:
    from gear import armor_class, worn_info
    from content.bestiary import (DEFAULT_NATURE, ENEMY_TIERS, ROLE_RANGED,
                                  bestiary_entry, creature_kit, creature_nature,
                                  enemy_nature, enemy_role, enemy_tier)
    from content.items import SLOT_SHIELD, SLOT_WEAPON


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


def unit_kit(unit, name=""):
    """Надетое на этом юните с карты. Обёртка над creature_kit для боя и снимка карты."""
    if not isinstance(unit, dict):
        return ()
    return creature_kit(name or unit.get("name") or "", unit_loot_source(unit),
                         bool(unit.get("ranged")), unit_nature(unit, name))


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
