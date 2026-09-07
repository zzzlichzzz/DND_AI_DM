"""Детерминированное планирование ходов противников на готовом поле боя.

Модуль не меняет поле, не бросает кубы и не знает о сервере или LLM. Он выдаёт
предложения прежнего формата ``{name, pos, traits}``; валидация и применение остаются
у серверного контроллера, а атаки, реакции и урон — у существующих владельцев.
"""

try:
    from ..effects import blocks_actions
    from ..vitals import can_act
except ImportError:
    from effects import blocks_actions
    from vitals import can_act

from .geometry import cell_distance
from .intent import (INTENT_ATTACK, INTENT_CLOSE, INTENT_HOLD, INTENT_WAIT,
                     MOOD_ANGRY, MOOD_CALM, MOOD_WARY)
from .motion import can_attack, reachable_cells
from .stats import is_enemy_unit


def _living_targets(battle, players):
    targets = []
    for name, unit in (battle.get("units") or {}).items():
        card = players.get(name)
        pos = unit.get("pos") if isinstance(unit, dict) else None
        if (not isinstance(unit, dict) or not unit.get("is_player")
                or not isinstance(card, dict) or not can_act(card)
                or not isinstance(pos, (list, tuple)) or len(pos) < 2):
            continue
        targets.append((name, unit))
    return targets


def _target_distance(pos, targets):
    """Дистанция до ближайшей цели с прямым направлением как вторичным критерием."""
    return min((cell_distance(pos, unit["pos"]),
                abs(pos[0] - unit["pos"][0]) + abs(pos[1] - unit["pos"][1]))
               for _name, unit in targets)


def _can_attack_any(battle, pos, enemy, targets, ranged):
    return any(can_attack(battle, pos, unit["pos"], enemy, ranged)[0]
               for _name, unit in targets)


def _advance_key(cell, targets):
    return (*_target_distance(cell, targets), cell[1], cell[0])


def plan_enemy_moves(battle, players):
    """Возвращает одно детерминированное предложение на каждого противника.

    Ближний профиль сближается до удара. Дальний остаётся на месте, если уже видит
    законную цель, иначе делает минимально необходимый шаг к клетке для выстрела.
    Неподвижный или лишённый действия противник остаётся на месте.
    """
    if not isinstance(battle, dict):
        return []
    players = players if isinstance(players, dict) else {}
    targets = _living_targets(battle, players)
    proposals = []
    reserved = set()
    for name, enemy in (battle.get("units") or {}).items():
        if not isinstance(enemy, dict) or enemy.get("is_player") or not is_enemy_unit(enemy):
            continue
        pos = list((enemy.get("pos") or [])[:2])
        if len(pos) < 2:
            continue
        if not targets or blocks_actions(enemy):
            proposals.append({"name": name, "pos": pos,
                              "traits": f"{INTENT_WAIT}, {MOOD_CALM}"})
            continue

        ranged = bool(enemy.get("ranged"))
        can_hit_now = _can_attack_any(battle, pos, enemy, targets, ranged)
        reached = reachable_cells(battle, name)
        candidates = [pos] + [list(cell) for cell in reached if cell not in reserved]
        if can_hit_now:
            target = pos
        else:
            firing = [cell for cell in candidates
                      if _can_attack_any(battle, cell, enemy, targets, ranged)]
            if firing:
                if ranged:
                    target = min(firing, key=lambda cell: (
                        0 if cell == pos else reached.get(tuple(cell), 10 ** 9),
                        -_target_distance(cell, targets)[0], cell[1], cell[0]))
                else:
                    target = min(firing, key=lambda cell: (
                        0 if cell == pos else reached.get(tuple(cell), 10 ** 9),
                        *_target_distance(cell, targets), cell[1], cell[0]))
            else:
                target = min(candidates, key=lambda cell: _advance_key(cell, targets))
        reserved.add(tuple(target))

        can_hit_after = _can_attack_any(battle, target, enemy, targets, ranged)
        if ranged:
            intent, mood = INTENT_HOLD, MOOD_WARY
        elif can_hit_after:
            intent, mood = INTENT_ATTACK, MOOD_ANGRY
        else:
            intent, mood = INTENT_CLOSE, MOOD_ANGRY
        proposals.append({"name": name, "pos": target,
                          "traits": f"{intent}, {mood}"})
    return proposals
