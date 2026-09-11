"""Карточная композиция: характеристики, производные поля и применение заклинаний.

Модуль правит одну карточку игрока, но не знает о корневом сейве, сервере или сцене.
"""

try:
    from . import rules
    from .effects import add_condition
    from .vitals import (ALIVE, DEAD, DYING, STATS_BAD_CODE, STATS_BAD_SET,
                         STATS_BAD_VALUE, STATS_LOCKED, STATS_NOT_SAVED,
                         STATS_NO_OFFER, _stat_code, ability_mod, apply_hp,
                         clean_offer, clean_stats, effective_max_hp, set_hp,
                         state_of)
    from .classes import (class_name, class_profile, class_skill_choice, primary_stat,
                          sync_pending_choices)
    from .class_features import reconcile_class_features
    from .battle.stats import roll_damage
    from .content.spells.mana import CIRCLE_COST, clean_mana, mana_max_for_level
    from .content.spells.reading import (can_cast, spell_friendly_fire,
                                         spell_radius, spell_range,
                                         spell_save_stat, spell_target)
except ImportError:
    import rules
    from effects import add_condition
    from vitals import (ALIVE, DEAD, DYING, STATS_BAD_CODE, STATS_BAD_SET,
                        STATS_BAD_VALUE, STATS_LOCKED, STATS_NOT_SAVED,
                        STATS_NO_OFFER, _stat_code, ability_mod, apply_hp,
                        clean_offer, clean_stats, effective_max_hp, set_hp,
                        state_of)
    from classes import (class_name, class_profile, class_skill_choice, primary_stat,
                         sync_pending_choices)
    from class_features import reconcile_class_features
    from battle.stats import roll_damage
    from content.spells.mana import CIRCLE_COST, clean_mana, mana_max_for_level
    from content.spells.reading import (can_cast, spell_friendly_fire,
                                        spell_radius, spell_range,
                                         spell_save_stat, spell_target)


XP_THRESHOLDS = (0, 300, 900, 2700, 6500, 14000, 23000, 34000)


def character_creation_status(player):
    """Готовность карточки к игре; выборы дальнейших уровней сюда не входят."""
    if not isinstance(player, dict):
        return {"complete": False, "missing": ["class", "class_skills", "stats"],
                "primary_stat": ""}
    missing = []
    kind = class_name(player.get("class_name"))
    if not kind:
        missing.append("class")
    choice = class_skill_choice(kind)
    allowed = set(choice["options"])
    selected = player.get("skill_proficiencies")
    selected = selected if isinstance(selected, list) else []
    if choice["choose"] and (len(selected) != choice["choose"]
                             or any(skill not in allowed for skill in selected)):
        missing.append("class_skills")
    if kind == "воин" and not player.get("fighting_style"):
        missing.append("fighting_style")
    if set((player.get("stats") or {}).keys()) != set(rules.STAT_CODES):
        missing.append("stats")
    return {"complete": not missing, "missing": missing,
            "primary_stat": primary_stat(kind)}


def level_for_xp(xp):
    """Уровень по накопленному опыту; таблица пока ограничена доступным контентом."""
    amount = max(0, int(xp or 0)) if not isinstance(xp, bool) else 0
    level = 1
    for threshold in XP_THRESHOLDS[1:]:
        if amount < threshold:
            break
        level += 1
    return level


def grant_experience(player, amount, allow_negative=False):
    """ЕДИНСТВЕННЫЙ игровой writer XP/level одной карточки."""
    if not isinstance(player, dict) or isinstance(amount, bool) or not isinstance(amount, int) \
            or (amount <= 0 and not allow_negative):
        return {"ok": False, "added": 0, "xp": int(player.get("xp") or 0)
                if isinstance(player, dict) else 0, "level": int(player.get("level") or 1)
                if isinstance(player, dict) else 1, "levels_gained": 0, "hp_gained": 0}
    old_level = max(1, int(player.get("level") or 1))
    old_xp = max(0, int(player.get("xp") or 0))
    player["xp"] = max(0, old_xp + amount)
    new_level = level_for_xp(player["xp"])
    hp_gained = 0
    if new_level > old_level:
        profile = class_profile(player.get("class_name"))
        per_level = max(1, profile["hp_per_level"] + ability_mod(player, "ТЕЛ"))
        hp_gained = per_level * (new_level - old_level)
        player["max_hp"] = int(player.get("max_hp") or 1) + hp_gained
        set_hp(player, min(player["max_hp"], int(player.get("hp") or 0) + hp_gained))
        player["level"] = new_level
        sync_derived(player)
        # Повышение может открыть обязательный выбор или новый ресурс класса.
        sync_pending_choices(player)
        reconcile_class_features(player)
    return {"ok": True, "added": player["xp"] - old_xp, "xp": player["xp"],
            "level": int(player.get("level") or old_level),
            "levels_gained": max(0, new_level - old_level), "hp_gained": hp_gained}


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
    try:
        from .classes import sync_pending_choices
        from .class_features import reconcile_class_features
    except ImportError:
        from classes import sync_pending_choices
        from class_features import reconcile_class_features
    sync_pending_choices(player)
    reconcile_class_features(player)
    return {"ok": True, "reason": "", "code": real, "value": value}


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
              "school": str(info.get("school") or ""),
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


def spell_save_dc(player):
    """Порог спасброска против заклинаний ЭТОГО игрока: 8 + владение + характеристика.

    Заклинательную характеристику знает профиль класса (spell_stat: ИНТ у волшебника),
    поэтому берётся из карточки, а арифметика остаётся в rules — там же, где живут
    все прочие пороги.
    """
    if not isinstance(player, dict):
        return rules.SPELL_SAVE_BASE + rules.proficiency_bonus(1)
    stat = str(player.get("spell_stat") or "")
    if stat not in rules.STAT_CODES:
        stat = class_profile(player.get("class_name")).get("stat") or ""
    return rules.spell_save_dc(player, stat)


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
