"""Эффекты: навязанные состояния и их механические последствия.

Что здесь лежит. Всё, что отвечает на вопрос «какой эффект на персонаже и сколько ему
осталось»: пределы записи и срока, чистка навязанного списка, навешивание с обновлением
срока, истечение за раунд, склонение «2 раунда» и строка эффектов для промпта и карточки.

ДОМ — ВЕРХНИЙ УРОВЕНЬ, рядом со state.py, и это не «место, где было свободно». Эффекты —
не справочник о мире и не место, а состояние СУЩЕСТВА: внутрь dnd/content их класть
нельзя (каталог отвечает «что это за вещь», а не «что с героем»), внутрь dnd/world тоже
(эффекты не про место). Единственная зависимость — нижний слой rules: он задаёт закрытые
режимы d20 и виды спасбросков, а effects компонует их из состояний.

ГРАНИЦА. Правила записи эффекта живут здесь: схема {text, rounds}, обрезка, потолки,
склонение и механические последствия точных закрытых подписей. Поле conditions пишут
add_condition и tick_conditions (оба здесь: навешивание и истечение), снятие — игрок
командой /cond (condition_cmd в сервере) и лечение (cured_conditions в inventory.py),
миграцию старых сейвов делает normalize. Всё остальное — hp, gold, inventory, equipped —
этому модулю не принадлежит.

Порядок внутри файла идёт сверху вниз (пределы, потом функции), поэтому деление на
модули остаётся возможным в любой день и ни одной строки кода не изменится.
"""

try:
    from . import rules
except ImportError:
    import rules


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

BLINDED = "blinded"
RESTRAINED = "restrained"
PARALYZED = "paralyzed"
MECHANICAL_CONDITIONS = (BLINDED, RESTRAINED, PARALYZED)
MOVEMENT_BLOCKED = "состояние запрещает движение"
_CONDITION_ALIASES = {
    "blinded": BLINDED,
    "ослеплен": BLINDED, "ослеплена": BLINDED, "ослеплено": BLINDED,
    "ослеплены": BLINDED,
    "restrained": RESTRAINED,
    "опутан": RESTRAINED, "опутана": RESTRAINED, "опутано": RESTRAINED,
    "опутаны": RESTRAINED,
    "paralyzed": PARALYZED, "paralysed": PARALYZED,
    "парализован": PARALYZED, "парализована": PARALYZED,
    "парализовано": PARALYZED, "парализованы": PARALYZED,
}


def condition_kind(text):
    """Закрытый механический вид точной подписи эффекта или None."""
    word = " ".join(str(text or "").strip().casefold().replace("ё", "е").split())
    return _CONDITION_ALIASES.get(word)


def condition_kinds(entity):
    """Множество механических состояний существа из общего поля conditions."""
    if not isinstance(entity, dict):
        return set()
    return {kind for entry in clean_conditions(entity.get("conditions"))
            for kind in [condition_kind(entry.get("text"))] if kind}


def has_condition(entity, kind):
    return kind in condition_kinds(entity)


def blocks_movement(entity):
    return bool(condition_kinds(entity) & {RESTRAINED, PARALYZED})


def blocks_actions(entity):
    return has_condition(entity, PARALYZED)


def blocks_reactions(entity):
    return has_condition(entity, PARALYZED)


def can_opportunity_attack(entity):
    kinds = condition_kinds(entity)
    return PARALYZED not in kinds and BLINDED not in kinds


def attack_roll_mode(attacker, defender):
    """Режим атаки из состояний обеих сторон по 5e."""
    attack_kinds = condition_kinds(attacker)
    defend_kinds = condition_kinds(defender)
    sources = []
    if attack_kinds & {BLINDED, RESTRAINED}:
        sources.append(rules.ROLL_DISADVANTAGE)
    if defend_kinds & {BLINDED, RESTRAINED, PARALYZED}:
        sources.append(rules.ROLL_ADVANTAGE)
    return rules.combine_roll_modes(*sources)


def save_effect(entity, kind):
    """Режим и автоматический провал спасброска из состояний."""
    kinds = condition_kinds(entity)
    automatic = PARALYZED in kinds and kind in (rules.SAVE_STR, rules.SAVE_DEX)
    mode = (rules.ROLL_DISADVANTAGE
            if RESTRAINED in kinds and kind == rules.SAVE_DEX else rules.ROLL_NORMAL)
    return {"mode": mode, "automatic_failure": automatic}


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
        kind = condition_kind(text)
        same = next((item for item in clean
                     if item["text"].casefold() == text.casefold()
                     or (kind and condition_kind(item["text"]) == kind)), None)
        if same is None:
            clean.append({"text": text, "rounds": rounds})
        elif same["rounds"] is not None:
            same["rounds"] = None if rounds is None else max(same["rounds"], rounds)
    if len(clean) <= CONDITIONS_LIMIT:
        return clean
    mechanical = [item for item in clean if condition_kind(item["text"])]
    decorative = [item for item in clean if not condition_kind(item["text"])]
    return (mechanical + decorative)[:CONDITIONS_LIMIT]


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
