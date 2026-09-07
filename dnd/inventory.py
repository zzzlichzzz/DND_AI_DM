"""Применение предметов к карточке: сумка, расход зарядов и эффекты.

Каталог описывает предмет, gear отвечает за сумку и надетое, а этот слой
применяет действие предмета к переданной карточке, не зная о корневом сейве.
"""

try:
    from .content.items import (
        INVENTORY_LIMIT, ITEM_CHARS, ITEM_WEAPON, ITEM_ARMOR, ITEM_SHIELD, ITEM_AMMO,
        ITEM_VALUABLE, ITEM_THROW, ITEM_HEAL, ITEM_CURE, ITEM_LIGHT, item_template,
        item_info, item_uses_max, item_kind, item_slot,
    )
    from .text import _yo, item_key, match_item
    from .gear import clean_inventory, match_inventory
    from .effects import (CONDITION_DEFAULT_ROUNDS, CONDITION_ROUNDS_MAX,
                          clean_conditions, add_condition)
    from .vitals import apply_hp
    from .battle.stats import roll_damage
except ImportError:
    from content.items import (
        INVENTORY_LIMIT, ITEM_CHARS, ITEM_WEAPON, ITEM_ARMOR, ITEM_SHIELD, ITEM_AMMO,
        ITEM_VALUABLE, ITEM_THROW, ITEM_HEAL, ITEM_CURE, ITEM_LIGHT, item_template,
        item_info, item_uses_max, item_kind, item_slot,
    )
    from text import _yo, item_key, match_item
    from gear import clean_inventory, match_inventory
    from effects import (CONDITION_DEFAULT_ROUNDS, CONDITION_ROUNDS_MAX,
                         clean_conditions, add_condition)
    from vitals import apply_hp
    from battle.stats import roll_damage


ITEM_MISSING = "missing"

ITEM_AMBIGUOUS = "ambiguous"

ITEM_FULL = "full"

ITEM_TOO_MANY = "too_many"

ITEM_DUPLICATE = "duplicate"

ITEM_NEEDS_TARGET = "needs_target"

ITEM_NEEDS_EQUIP = "needs_equip"

ITEM_NOT_USABLE = "not_usable"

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
