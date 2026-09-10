"""Классы персонажей, закрытые навыки и выборы развития карточки."""

try:
    from .text import _yo
except ImportError:
    from text import _yo


SKILLS = {
    "acrobatics": {"label": "Акробатика", "stat": "ЛОВ",
                    "description": "Равновесие, трюки и безопасное приземление."},
    "animal_handling": {"label": "Уход за животными", "stat": "МДР",
                        "description": "Успокоить, понять или направить животное."},
    "arcana": {"label": "Магия", "stat": "ИНТ",
               "description": "Знания о заклинаниях, чарах и магических явлениях."},
    "athletics": {"label": "Атлетика", "stat": "СИЛ",
                  "description": "Лазание, прыжки, плавание и силовая борьба."},
    "history": {"label": "История", "stat": "ИНТ",
                "description": "Знания о народах, войнах, правителях и прошлом."},
    "insight": {"label": "Проницательность", "stat": "МДР",
                "description": "Понять намерения, эмоции и распознать ложь."},
    "intimidation": {"label": "Запугивание", "stat": "ХАР",
                     "description": "Добиться своего угрозой или давлением."},
    "investigation": {"label": "Расследование", "stat": "ИНТ",
                      "description": "Искать улики и делать выводы по найденным фактам."},
    "medicine": {"label": "Медицина", "stat": "МДР",
                 "description": "Оказать первую помощь и определить состояние существа."},
    "perception": {"label": "Внимательность", "stat": "МДР",
                   "description": "Заметить скрытую опасность, звук или движение."},
    "religion": {"label": "Религия", "stat": "ИНТ",
                 "description": "Знания о богах, культах, обрядах и нежити."},
    "survival": {"label": "Выживание", "stat": "МДР",
                 "description": "Следопытство, ориентирование и жизнь в дикой местности."},
}

CLASS_PROFILES = {
    "волшебник": {"alias": "манна", "stat": "ИНТ", "hp_per_level": 4,
                   "spells": ("Свет", "Мистический снаряд", "Щит"),
                   "extra_actions": 0,
                   "skills": ("arcana", "history", "insight", "investigation",
                              "medicine", "religion"), "skill_count": 2},
    "воин": {"alias": "выносливость", "stat": "ТЕЛ", "hp_per_level": 6,
              "spells": (), "extra_actions": 0,
              "skills": ("acrobatics", "animal_handling", "athletics", "history",
                         "insight", "intimidation", "perception", "survival"),
              "skill_count": 2},
}

DEFAULT_PROFILE = {"alias": "манна", "stat": "ТЕЛ", "hp_per_level": 6,
                   "spells": (), "extra_actions": 0, "skills": (), "skill_count": 0}

_CLASS_SYNONYMS = {
    "волшебник": ("маг", "колдун", "чародей", "волшебни"),
    "воин": ("воин", "рыцарь", "боец", "варвар"),
}

CHOICE_CLASS_SKILLS = "class_skills"
CHOICE_FIGHTING_STYLE = "fighting_style"
CHOICE_ARCANE_TRADITION = "arcane_tradition"
STYLE_ARCHERY = "archery"
STYLE_DEFENSE = "defense"
STYLE_DUELING = "dueling"
TRADITION_ABJURATION = "abjuration"
FIGHTING_STYLES = {
    STYLE_ARCHERY: {"label": "Стрельба", "description": "+2 к дальним атакам оружием"},
    STYLE_DEFENSE: {"label": "Защита", "description": "+1 КД в доспехе"},
    STYLE_DUELING: {"label": "Дуэлянт", "description": "+2 к урону одноручным оружием"},
}
ARCANE_TRADITIONS = {
    TRADITION_ABJURATION: {"label": "Школа Ограждения",
                           "description": "заклинания Ограждения питают Магический оберег"},
}


def class_name(value):
    text = _yo(str(value or ""))
    if not text.strip():
        return ""
    for name in CLASS_PROFILES:
        if _yo(name) in text or name in text:
            return name
    for name, synonyms in _CLASS_SYNONYMS.items():
        if any(_yo(alias) in text for alias in synonyms):
            return name
    return ""


def class_profile(value):
    name = class_name(value)
    return {**CLASS_PROFILES[name], "name": name} if name else dict(DEFAULT_PROFILE)


def class_skill_ids(value):
    return tuple(class_profile(value).get("skills") or ())


def class_skill_choice(value):
    profile = class_profile(value)
    return {"id": CHOICE_CLASS_SKILLS, "choose": int(profile.get("skill_count") or 0),
            "options": tuple(profile.get("skills") or ())}


def clean_skill_proficiencies(value):
    if not isinstance(value, list):
        return []
    result = []
    for item in value:
        skill = str(item or "").strip().lower()
        if skill in SKILLS and skill not in result:
            result.append(skill)
    return result


def sync_pending_choices(player):
    if not isinstance(player, dict):
        return []
    allowed = set(class_skill_ids(player.get("class_name")))
    chosen = [skill for skill in clean_skill_proficiencies(player.get("skill_proficiencies"))
              if skill in allowed]
    player["skill_proficiencies"] = chosen
    count = class_skill_choice(player.get("class_name"))["choose"]
    pending = [CHOICE_CLASS_SKILLS] if count and len(chosen) != count else []
    level = max(1, int(player.get("level") or 1))
    kind = class_name(player.get("class_name"))
    if kind == "воин" and player.get("fighting_style") not in FIGHTING_STYLES:
        pending.append(CHOICE_FIGHTING_STYLE)
    if kind == "волшебник" and level >= 2 \
            and player.get("arcane_tradition") not in ARCANE_TRADITIONS:
        pending.append(CHOICE_ARCANE_TRADITION)
    player["pending_choices"] = pending
    return list(player["pending_choices"])


def set_player_class(player, value):
    if not isinstance(player, dict):
        return {"ok": False, "reason": "no_player", "class_name": ""}
    name = class_name(value)
    if not name:
        return {"ok": False, "reason": "unknown_class", "class_name": ""}
    changed = player.get("class_name") != name
    player["class_name"] = name
    if changed:
        player["skill_proficiencies"] = []
        player["fighting_style"] = ""
        player["arcane_tradition"] = ""
        player["class_resources"] = {}
    sync_pending_choices(player)
    try:
        from .class_features import reconcile_class_features
    except ImportError:
        from class_features import reconcile_class_features
    reconcile_class_features(player)
    return {"ok": True, "reason": "", "class_name": name,
            "pending_choices": list(player["pending_choices"])}


def apply_choice(player, choice_id, selections):
    if not isinstance(player, dict):
        return {"ok": False, "reason": "unknown_choice"}
    values = list(selections) if isinstance(selections, (list, tuple)) else []
    if choice_id == CHOICE_FIGHTING_STYLE:
        selected = str(values[0] if len(values) == 1 else "")
        if class_name(player.get("class_name")) != "воин" or selected not in FIGHTING_STYLES:
            return {"ok": False, "reason": "not_allowed"}
        player["fighting_style"] = selected
        sync_pending_choices(player)
        try:
            from .class_features import reconcile_class_features
        except ImportError:
            from class_features import reconcile_class_features
        reconcile_class_features(player)
        return {"ok": True, "reason": "", "selected": [selected]}
    if choice_id == CHOICE_ARCANE_TRADITION:
        selected = str(values[0] if len(values) == 1 else "")
        if class_name(player.get("class_name")) != "волшебник" \
                or int(player.get("level") or 1) < 2 or selected not in ARCANE_TRADITIONS:
            return {"ok": False, "reason": "not_allowed"}
        player["arcane_tradition"] = selected
        sync_pending_choices(player)
        try:
            from .class_features import reconcile_class_features
        except ImportError:
            from class_features import reconcile_class_features
        reconcile_class_features(player)
        return {"ok": True, "reason": "", "selected": [selected]}
    if choice_id != CHOICE_CLASS_SKILLS:
        return {"ok": False, "reason": "unknown_choice"}
    choice = class_skill_choice(player.get("class_name"))
    selected = clean_skill_proficiencies(values)
    if len(selected) != choice["choose"]:
        return {"ok": False, "reason": "wrong_count", "choose": choice["choose"]}
    if any(skill not in choice["options"] for skill in selected):
        return {"ok": False, "reason": "not_allowed", "options": list(choice["options"])}
    player["skill_proficiencies"] = selected
    sync_pending_choices(player)
    return {"ok": True, "reason": "", "selected": list(selected)}


def choice_prompt(player):
    pending = player.get("pending_choices") if isinstance(player, dict) else None
    if not isinstance(pending, list) or not pending:
        return {}
    choice_id = pending[0]
    if choice_id == CHOICE_FIGHTING_STYLE:
        return {"id": choice_id, "choose": 1,
                "options": [{"id": key, **value} for key, value in FIGHTING_STYLES.items()]}
    if choice_id == CHOICE_ARCANE_TRADITION:
        return {"id": choice_id, "choose": 1,
                "options": [{"id": key, **value} for key, value in ARCANE_TRADITIONS.items()]}
    if choice_id != CHOICE_CLASS_SKILLS:
        return {}
    choice = class_skill_choice(player.get("class_name"))
    return {"id": CHOICE_CLASS_SKILLS, "choose": choice["choose"],
            "options": [{"id": skill, **SKILLS[skill]} for skill in choice["options"]]}


def skill_label(skill):
    return str((SKILLS.get(str(skill or "")) or {}).get("label") or skill or "")
