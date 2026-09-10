"""Мораль отряда противников и детерминированное решение о бегстве.

Модуль не знает о сервере, сети и LLM. Он определяет причины проверки, бросает d20
через переданный RNG и является единственным игровым writer поля ``morale`` у врага.
"""

try:
    from .. import rules
except ImportError:
    import rules


MORALE_HALF_HP = "half_hp"
MORALE_LEADER_FALLEN = "leader_fallen"
MORALE_CAUSES = (MORALE_HALF_HP, MORALE_LEADER_FALLEN)
MORALE_DC = 10


def clean_morale(value):
    """Очищает сохранённое состояние морали; пустое состояние не создаёт."""
    if not isinstance(value, dict):
        return None
    checked = []
    for cause in value.get("checked") if isinstance(value.get("checked"), list) else []:
        if cause in MORALE_CAUSES and cause not in checked:
            checked.append(cause)
    broken = bool(value.get("broken"))
    if not checked and not broken:
        return None
    return {"broken": broken, "checked": checked}


def morale_broken(entity):
    morale = clean_morale(entity.get("morale")) if isinstance(entity, dict) else None
    return bool(morale and morale["broken"])


def morale_causes(battle):
    """Возвращает активные причины проверки для всего вражеского отряда."""
    if not isinstance(battle, dict):
        return ()
    current = 0
    maximum = 0
    for unit in (battle.get("units") or {}).values():
        if not isinstance(unit, dict) or unit.get("is_player"):
            continue
        hp = unit.get("hp")
        top = unit.get("max_hp")
        if isinstance(hp, int) and not isinstance(hp, bool) \
                and isinstance(top, int) and not isinstance(top, bool) and top > 0:
            current += max(0, min(hp, top))
            maximum += top
    leader_fallen = False
    for fallen in battle.get("fallen") if isinstance(battle.get("fallen"), list) else []:
        if not isinstance(fallen, dict):
            continue
        top = fallen.get("max_hp")
        if isinstance(top, int) and not isinstance(top, bool) and top > 0:
            maximum += top
        if fallen.get("source") == "вожак":
            leader_fallen = True
    causes = []
    if maximum > 0 and current * 2 <= maximum:
        causes.append(MORALE_HALF_HP)
    if leader_fallen:
        causes.append(MORALE_LEADER_FALLEN)
    return tuple(causes)


def apply_morale_checks(battle, rng=None):
    """Проверяет новые причины для каждого живого врага и сохраняет результат.

    Каждая причина проверяется ровно один раз. Уже сломленный враг новых бросков не
    делает. Бонус берётся из существующего спасброска юнита, поэтому новые боевые
    числа и отдельная характеристика в сетевой схеме не требуются.
    """
    causes = morale_causes(battle)
    if not causes or not isinstance(battle, dict):
        return []
    reports = []
    for name, unit in (battle.get("units") or {}).items():
        if not isinstance(unit, dict) or unit.get("is_player") or morale_broken(unit):
            continue
        morale = clean_morale(unit.get("morale")) or {"broken": False, "checked": []}
        new_causes = [cause for cause in causes if cause not in morale["checked"]]
        if not new_causes:
            continue
        roll = rules.roll_d20(rng)
        bonus = unit.get("save")
        bonus = bonus if isinstance(bonus, int) and not isinstance(bonus, bool) else 0
        total = roll + bonus
        ok = total >= MORALE_DC
        morale["checked"].extend(new_causes)
        morale["broken"] = not ok
        unit["morale"] = morale
        reports.append({"name": name, "causes": tuple(new_causes), "roll": roll,
                        "bonus": bonus, "total": total, "dc": MORALE_DC, "ok": ok})
    return reports
