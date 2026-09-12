"""Короткий и долгий отдых одной карточки без сети и состояния партии."""

try:
    from . import rules
    from .class_features import (ARCANE_RECOVERY, HIT_DICE, recharge_long_rest,
                                 recharge_short_rest, sync_class_features)
    from .vitals import ability_mod, apply_hp, effective_max_hp
except ImportError:
    import rules
    from class_features import (ARCANE_RECOVERY, HIT_DICE, recharge_long_rest,
                                recharge_short_rest, sync_class_features)
    from vitals import ability_mod, apply_hp, effective_max_hp


def short_rest(player, hit_dice=0, arcane_recovery=False, rng=None):
    if not isinstance(player, dict):
        return {"ok": False, "reason": "no_player", "healed": 0, "mana_gained": 0}
    sync_class_features(player)
    resources = player.get("class_resources") or {}
    requested = max(0, int(hit_dice or 0))
    spent = min(requested, int(resources.get(HIT_DICE) or 0))
    healed = 0
    die_size = 10 if player.get("class_name") == "воин" else 6
    for _ in range(spent):
        source = rng if rng is not None else rules.random
        healing = max(0, source.randint(1, die_size) + ability_mod(player, "ТЕЛ"))
        missing_hp = max(0, effective_max_hp(player) - int(player.get("hp") or 0))
        result = apply_hp(player, min(healing, missing_hp))
        if result.get("ok"):
            healed += int(result.get("delta") or 0)
    mana_gained = 0
    if arcane_recovery and resources.get(ARCANE_RECOVERY, 0) > 0:
        have = max(0, int(player.get("mana") or 0))
        top = max(0, int(player.get("mana_max") or 0))
        mana_gained = min(1, max(0, top - have))
        if mana_gained:
            player["mana"] = have + mana_gained
            resources[ARCANE_RECOVERY] = 0
    recharge_short_rest(player)
    # recharge_short_rest пересобирает схему; уже потраченная кость и Arcane Recovery
    # должны пережить это, а восстанавливаются здесь только особенности воина.
    resources = player.get("class_resources") or {}
    resources[HIT_DICE] = max(0, int(resources.get(HIT_DICE) or 0) - spent)
    if ARCANE_RECOVERY in resources and arcane_recovery and mana_gained:
        resources[ARCANE_RECOVERY] = 0
    return {"ok": True, "reason": "", "hit_dice_spent": spent,
            "healed": healed, "mana_gained": mana_gained}


def long_rest(player):
    if not isinstance(player, dict):
        return {"ok": False, "reason": "no_player"}
    before_hp = int(player.get("hp") or 0)
    apply_hp(player, effective_max_hp(player) - before_hp)
    top = max(0, int(player.get("mana_max") or 0))
    before_mana = max(0, int(player.get("mana") or 0))
    player["mana"] = top
    recharge_long_rest(player)
    return {"ok": True, "reason": "", "healed": max(0, int(player.get("hp") or 0) - before_hp),
            "mana_gained": max(0, top - before_mana)}
