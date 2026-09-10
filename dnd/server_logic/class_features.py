"""Серверные команды классовых особенностей и отдыха."""

try:
    from ..state import (ACTION_SURGE, SECOND_WIND, can_act, long_rest, save_state,
                         short_rest, use_second_wind)
except ImportError:
    from state import (ACTION_SURGE, SECOND_WIND, can_act, long_rest, save_state,
                       short_rest, use_second_wind)


class ClassFeaturesMixin:
    async def feature_cmd(self, writer, name, argument):
        player = (self.state.get("players") or {}).get(name)
        if not isinstance(player, dict) or not can_act(player):
            await self.send(writer, {"type": "error", "message": "Сейчас особенность недоступна."})
            return
        feature = " ".join(str(argument or "").lower().split())
        if feature == SECOND_WIND:
            if name in self.bonus_used:
                await self.send(writer, {"type": "error", "message": "Дополнительное действие уже потрачено."})
                return
            result = use_second_wind(player)
            if not result.get("ok"):
                await self.send(writer, {"type": "error", "message": "Второе дыхание сейчас недоступно."})
                return
            self.spend_bonus_action(name, "Второе дыхание")
            message = f"{name} использует Второе дыхание и восстанавливает {result['healed']} HP."
        elif feature == ACTION_SURGE:
            result = self.activate_action_surge(name)
            if not result.get("ok"):
                await self.send(writer, {"type": "error", "message": "Рывок сейчас недоступен."})
                return
            message = f"{name} использует Рывок и получает ещё одно действие в этом раунде."
        else:
            await self.send(writer, {"type": "error", "message": "Формат: /feature second_wind|action_surge."})
            return
        save_state(self.state)
        await self.system(message)
        await self.send_state()

    async def rest_cmd(self, writer, name, argument):
        player = (self.state.get("players") or {}).get(name)
        if not isinstance(player, dict) or not can_act(player):
            await self.send(writer, {"type": "error", "message": "Сейчас отдых недоступен."})
            return
        if (self.state.get("battle") or {}).get("active"):
            await self.send(writer, {"type": "error", "message": "Во время боя отдыхать нельзя."})
            return
        parts = str(argument or "").lower().split()
        if not parts or parts[0] not in ("short", "long"):
            await self.send(writer, {"type": "error", "message": "Формат: /rest short [кости] [recover] или /rest long."})
            return
        if parts[0] == "long":
            result = long_rest(player)
            label = "долгий отдых"
        else:
            dice = next((int(part) for part in parts[1:] if part.isdigit()), 0)
            result = short_rest(player, hit_dice=dice, arcane_recovery="recover" in parts[1:])
            label = "короткий отдых"
        save_state(self.state)
        await self.system(f"{name} завершает {label}: +{result.get('healed', 0)} HP, "
                          f"+{result.get('mana_gained', 0)} манны.")
        await self.send_state()
