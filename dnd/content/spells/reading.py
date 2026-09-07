"""Чтение книги заклинаний: разбор названия, наведение, доступность, витрина.

Ни одна функция здесь не меняет ни карточку игрока, ни состояние партии — это ОТВЕТЫ по
книге. Поэтому здесь же лежит can_cast (право применить, БЕЗ побочных эффектов), а само
применение, cast_spell, живёт в dnd/character.py: оно списывает манну и вешает состояние
«щит», то есть правит карточку. Граница та же, что у каталога предметов и бестиария:
справочник отвечает «что это за заклинание», состояние — «кто его знает и чем заплатил».

Верхний слой пакета: стоит на book.py (сама книга), mana.py (цена круга), каталоге
предметов (слова наведения) и на правилах 5e (дальность, коды характеристик, размер поля).
Соседей внутри подпакета зовём строго относительно; через try/except идут только НИЖНИЕ
слои — dnd/text.py и dnd/rules.py, у которых своих зависимостей внутри dnd нет (DESIGN 3.1).
"""
try:
    from ... import rules
    from ...rules import BATTLE_FIXED_SIZE
    from ...text import _yo
except ImportError:
    import rules
    from rules import BATTLE_FIXED_SIZE
    from text import _yo

from ..items import TARGET_CELL, TARGET_NONE, TARGET_SELF, TARGET_UNIT
from .book import SPELLBOOK
from .mana import CIRCLE_COST

# Правила взяты и модулем, и отдельным именем намеренно: spell_radius режет радиус по
# BATTLE_FIXED_SIZE, а spell_range и spell_save_stat читают rules.SPELL_REACH и
# rules.STAT_CODES. Тела функций перенесены дословно, и подгонять их под один способ
# обращения значило бы править работающий код ради красоты импорта.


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
