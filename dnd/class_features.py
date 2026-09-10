"""Механические особенности классов и их расходуемые ресурсы.

Модуль меняет только переданную карточку и не знает о сервере, корневом сейве или UI.
Допустимые выборы принадлежат ``classes.py``; здесь живут их игровые последствия.
"""

try:
    from . import rules
    from .classes import (STYLE_ARCHERY, STYLE_DEFENSE, STYLE_DUELING,
                          TRADITION_ABJURATION, class_name)
    from .vitals import ability_mod, apply_hp, effective_max_hp
except ImportError:
    import rules
    from classes import (STYLE_ARCHERY, STYLE_DEFENSE, STYLE_DUELING,
                         TRADITION_ABJURATION, class_name)
    from vitals import ability_mod, apply_hp, effective_max_hp


SECOND_WIND = "second_wind"
ACTION_SURGE = "action_surge"
ARCANE_RECOVERY = "arcane_recovery"
HIT_DICE = "hit_dice"
ARCANE_WARD_ACTIVE = "arcane_ward_active"
ARCANE_WARD_HP = "arcane_ward_hp"


def _count(value, maximum):
    if isinstance(value, bool) or not isinstance(value, int):
        return maximum
    return max(0, min(maximum, value))


def clean_class_resources(player):
    """Закрытая схема ресурсов, доступных классу на текущем уровне."""
    if not isinstance(player, dict):
        return {}
    raw = player.get("class_resources")
    raw = raw if isinstance(raw, dict) else {}
    level = max(1, min(20, int(player.get("level") or 1)))
    kind = class_name(player.get("class_name"))
    clean = {}
    if kind == "воин":
        clean[SECOND_WIND] = _count(raw.get(SECOND_WIND), 1)
        clean[HIT_DICE] = _count(raw.get(HIT_DICE), level)
        if level >= 2:
            clean[ACTION_SURGE] = _count(raw.get(ACTION_SURGE), 1)
    elif kind == "волшебник":
        clean[HIT_DICE] = _count(raw.get(HIT_DICE), level)
        clean[ARCANE_RECOVERY] = _count(raw.get(ARCANE_RECOVERY), 1)
        if player.get("arcane_tradition") == TRADITION_ABJURATION:
            clean[ARCANE_WARD_ACTIVE] = bool(raw.get(ARCANE_WARD_ACTIVE))
            ward = raw.get(ARCANE_WARD_HP)
            clean[ARCANE_WARD_HP] = max(0, int(ward)) \
                if isinstance(ward, int) and not isinstance(ward, bool) else 0
    return clean


def sync_class_features(player):
    """Собирает ресурсы после создания, загрузки, смены класса или уровня."""
    if not isinstance(player, dict):
        return {}
    player["class_resources"] = clean_class_resources(player)
    return player["class_resources"]


def reconcile_class_features(player):
    """Инициализирует новые ресурсы, но сохраняет явно потраченные нули."""
    if not isinstance(player, dict):
        return {}
    raw = player.get("class_resources")
    raw = dict(raw) if isinstance(raw, dict) else {}
    level = max(1, min(20, int(player.get("level") or 1)))
    kind = class_name(player.get("class_name"))
    if kind == "воин":
        raw.setdefault(SECOND_WIND, 1)
        raw.setdefault(HIT_DICE, level)
        if level >= 2:
            raw.setdefault(ACTION_SURGE, 1)
    elif kind == "волшебник":
        raw.setdefault(HIT_DICE, level)
        raw.setdefault(ARCANE_RECOVERY, 1)
        if player.get("arcane_tradition") == TRADITION_ABJURATION:
            raw.setdefault(ARCANE_WARD_ACTIVE, False)
            raw.setdefault(ARCANE_WARD_HP, 0)
    player["class_resources"] = raw
    return sync_class_features(player)


def clear_class_features(player):
    if not isinstance(player, dict):
        return
    player["fighting_style"] = ""
    player["arcane_tradition"] = ""
    player["class_resources"] = {}


def fighting_style_hit_bonus(player, ranged=False, unarmed=False):
    return 2 if isinstance(player, dict) and not unarmed and ranged \
        and player.get("fighting_style") == STYLE_ARCHERY else 0


def fighting_style_ac_bonus(player, armored=False):
    return 1 if isinstance(player, dict) and armored \
        and player.get("fighting_style") == STYLE_DEFENSE else 0


def fighting_style_damage_bonus(player, ranged=False, unarmed=False, weapon=None):
    if not isinstance(player, dict) or ranged or unarmed \
            or player.get("fighting_style") != STYLE_DUELING \
            or not isinstance(weapon, dict):
        return 0
    # Двуручное оружие и универсальный хват без щита не являются одноручным ударом.
    if weapon.get("two_handed"):
        return 0
    return 2


def use_second_wind(player, rng=None):
    """Дополнительное действие воина: 1d10 + уровень, один раз между отдыхами."""
    sync_class_features(player)
    resources = player.get("class_resources") or {}
    if class_name(player.get("class_name")) != "воин" or resources.get(SECOND_WIND, 0) <= 0:
        return {"ok": False, "reason": "unavailable", "rolled": 0, "healed": 0}
    if int(player.get("hp") or 0) >= effective_max_hp(player):
        return {"ok": False, "reason": "full_hp", "rolled": 0, "healed": 0}
    source = rng if rng is not None else rules.random
    die = source.randint(1, 10)
    rolled = die + max(1, int(player.get("level") or 1))
    result = apply_hp(player, rolled)
    if not result.get("ok"):
        return {"ok": False, "reason": result.get("reason"), "rolled": rolled, "healed": 0}
    resources[SECOND_WIND] = 0
    return {"ok": True, "reason": "", "rolled": rolled,
            "healed": result.get("delta", 0), "hp": result.get("hp")}


def use_action_surge(player):
    """Расходует заряд Рывка; дополнительное действие хранится только в памяти раунда."""
    sync_class_features(player)
    resources = player.get("class_resources") or {}
    if class_name(player.get("class_name")) != "воин" \
            or int(player.get("level") or 1) < 2 \
            or resources.get(ACTION_SURGE, 0) <= 0:
        return {"ok": False, "reason": "unavailable"}
    resources[ACTION_SURGE] = 0
    return {"ok": True, "reason": ""}


def ward_max(player):
    return max(0, 2 * max(1, int(player.get("level") or 1)) + ability_mod(player, "ИНТ")) \
        if isinstance(player, dict) else 0


def apply_abjuration_spell(player, circle, school):
    """Создаёт либо укрепляет Магический оберег после успешного каста Ограждения."""
    sync_class_features(player)
    resources = player.get("class_resources") or {}
    if player.get("arcane_tradition") != TRADITION_ABJURATION \
            or school != TRADITION_ABJURATION or int(circle or 0) < 1:
        return {"ok": False, "created": False, "gained": 0, "ward": 0}
    top = ward_max(player)
    active = bool(resources.get(ARCANE_WARD_ACTIVE))
    was = int(resources.get(ARCANE_WARD_HP) or 0)
    now = top if not active else min(top, was + 2 * int(circle))
    resources[ARCANE_WARD_ACTIVE] = True
    resources[ARCANE_WARD_HP] = now
    return {"ok": True, "created": not active, "gained": now - was,
            "ward": now, "max_ward": top}


def absorb_damage(player, damage):
    """Поглощает входящий урон оберегом; оставшийся урон применяет вызывающий слой."""
    incoming = max(0, int(damage or 0))
    resources = player.get("class_resources") if isinstance(player, dict) else None
    resources = resources if isinstance(resources, dict) else {}
    if not isinstance(player, dict) or player.get("arcane_tradition") != TRADITION_ABJURATION:
        return {"incoming": incoming, "absorbed": 0, "remaining": incoming, "ward": 0}
    ward = int(resources.get(ARCANE_WARD_HP) or 0) \
        if resources.get(ARCANE_WARD_ACTIVE) else 0
    absorbed = min(incoming, max(0, ward))
    resources[ARCANE_WARD_HP] = max(0, ward - absorbed)
    return {"incoming": incoming, "absorbed": absorbed,
            "remaining": incoming - absorbed, "ward": resources.get(ARCANE_WARD_HP, 0)}


def recharge_short_rest(player):
    sync_class_features(player)
    resources = player.get("class_resources") or {}
    if SECOND_WIND in resources:
        resources[SECOND_WIND] = 1
    if ACTION_SURGE in resources:
        resources[ACTION_SURGE] = 1
    return resources


def recharge_long_rest(player):
    sync_class_features(player)
    resources = recharge_short_rest(player)
    level = max(1, int(player.get("level") or 1))
    if HIT_DICE in resources:
        resources[HIT_DICE] = level
    if ARCANE_RECOVERY in resources:
        resources[ARCANE_RECOVERY] = 1
    if ARCANE_WARD_ACTIVE in resources:
        resources[ARCANE_WARD_ACTIVE] = False
        resources[ARCANE_WARD_HP] = 0
    return resources


def class_actions(player):
    """Готовая приватная витрина доступных классовых команд для клиента."""
    if not isinstance(player, dict):
        return []
    sync_class_features(player)
    resources = player.get("class_resources") or {}
    actions = []
    if SECOND_WIND in resources:
        actions.append({"id": SECOND_WIND, "label": "Второе дыхание",
                        "command": "/feature second_wind",
                        "available": resources[SECOND_WIND] > 0,
                        "reason": "заряд израсходован" if not resources[SECOND_WIND] else ""})
    if ACTION_SURGE in resources:
        actions.append({"id": ACTION_SURGE, "label": "Рывок",
                        "command": "/feature action_surge",
                        "available": resources[ACTION_SURGE] > 0,
                        "reason": "заряд израсходован" if not resources[ACTION_SURGE] else ""})
    return actions
