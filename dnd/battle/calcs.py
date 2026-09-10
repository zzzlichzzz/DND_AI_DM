"""Бросок попадания и урон одним кубиком: бонус попадания, прибавка урона и сам удар.

Дом — НИЖНИЙ слой пакета dnd/battle, как stats и intent: знает правила броска
(rules), механические эффекты, карточку героя и боевые числа юнита (.stats), но не
поле боя и не корневое состояние. Разбор броска здесь не зависит от геометрии: дальность и прямую
видимость проверяет вызывающий ДО обращения сюда (can_attack живёт в
dnd/battle/motion.py), потому что бросок обязан быть проверяемым без карты.

Граница: разрешение атаки по клетке и досягаемость живут в motion.py, а витрина,
боеприпасы и применение урона к юниту — в combat.py. Здесь только разложенный
результат броска; здоровье применяет тот, кто знает, кого бьют.
"""

try:
    from .. import rules
except ImportError:
    # Плоская ветка для сборки без пакета dnd (этап 35, этап 47): при переносе
    # в упакованный клиент относительные импорты рвутся, и тогда нужен голый
    # модуль. Кубик бросает код, а не модель.
    import rules

try:
    from ..vitals import ability_mod
except ImportError:
    from vitals import ability_mod

try:
    from ..effects import PARALYZED, attack_roll_mode, has_condition
except ImportError:
    from effects import PARALYZED, attack_roll_mode, has_condition

try:
    from ..class_features import (fighting_style_damage_bonus,
                                  fighting_style_hit_bonus)
except ImportError:
    from class_features import fighting_style_damage_bonus, fighting_style_hit_bonus

from .stats import (is_enemy_unit, roll_damage, unit_ac, unit_attack_bonus,
                     unit_damage_formula, weapon_stat, attack_weapon)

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
    return rules.modifier(entity, rules.ATTACK_RANGED if ranged else rules.ATTACK_MELEE) \
        + fighting_style_hit_bonus(entity, ranged, unarmed)


def damage_bonus(entity, ranged=False, unarmed=False):
    """Прибавка к урону. У врага её нет (всё уже в формуле), у игрока — модификатор.

    Бонус ВЛАДЕНИЯ к урону не идёт: в 5e он только к попаданию. Поэтому здесь
    ability_mod, а не rules.ability_bonus.

    Характеристику выбирает weapon_stat — та же, что и для попадания.
    """
    if not isinstance(entity, dict) or is_enemy_unit(entity):
        return 0
    return ability_mod(entity, weapon_stat(entity, ranged, unarmed)) \
        + fighting_style_damage_bonus(entity, ranged, unarmed,
                                      weapon=attack_weapon(entity, unarmed))


def resolve_attack(attacker, defender, ranged=False, rng=None, roller=None, unarmed=False,
                   mode=rules.ROLL_NORMAL, distance=None):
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

    mode проходит сквозь к rules.attack_check: источник преимущества знает вызывающий,
    а выбор одного из двух d20 остаётся общим правилом.
    """
    mode = rules.combine_roll_modes(mode, attack_roll_mode(attacker, defender))
    ac = unit_ac(defender)
    attack = rules.attack_check(attacker, ac, ranged=ranged, rng=rng,
                                bonus=unit_attack_bonus(attacker, ranged, unarmed), mode=mode)
    formula = unit_damage_formula(attacker, unarmed)
    forced_critical = bool(attack["ok"] and has_condition(defender, PARALYZED)
                           and isinstance(distance, int) and distance <= rules.MELEE_REACH)
    critical = bool(attack["crit_success"] or forced_critical)
    result = {"ok": attack["ok"], "attack": attack, "formula": formula,
              "damage": 0, "damage_dice": [], "damage_bonus": 0,
              "critical": critical, "forced_critical": forced_critical}
    if not attack["ok"]:
        return result
    total, dice = roll_damage(formula, roller)
    if critical:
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
