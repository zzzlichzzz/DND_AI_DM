try:
    from ..state import (CONDITION_CHARS, CONDITION_DEFAULT_ROUNDS, add_condition,
                         condition_kind, conditions_line, save_state, tick_conditions)
    from .contract import CONDITION_CLEARED
except ImportError:
    from state import (CONDITION_CHARS, CONDITION_DEFAULT_ROUNDS, add_condition,
                       condition_kind, conditions_line, save_state, tick_conditions)
    from server_logic.contract import CONDITION_CLEARED


class EffectsMixin:
    def apply_conditions(self, conditions):
        """Навязанные эффекты от рассказчика. Вызывается под блокировкой из resolve_round.

        Возвращает [(имя, текст, срок)] по навешенным — сервер объявляет их игрокам.
        Объявляем намеренно: эффект теперь имеет срок и исчезнет сам, и если про его
        появление не сказать, игрок увидит только исчезновение и решит, что это сбой.

        Точные закрытые подписи механических состояний распознаёт dnd.effects; прочий
        текст остаётся декоративным. Рассказчик только предлагает подпись и срок, а все
        последствия вычисляет код.
        """
        applied = []
        for name, entry in (conditions or {}).items():
            entity = self.state["players"].get(name)
            if entity is None:
                unit = (((self.state.get("battle") or {}).get("units") or {}).get(name))
                entity = unit if isinstance(unit, dict) and not unit.get("is_player") else None
            if entity is None:
                continue
            text, rounds = entry if isinstance(entry, tuple) else (entry, None)
            text = " ".join(str(text).split())
            if not text or text.casefold() in CONDITION_CLEARED:
                # Снимать эффекты рассказчик больше не умеет: это делает код по сроку.
                # Хосту говорим, потому что «нет» в блоке значит, что модель ещё живёт
                # прежним форматом, и это видно только в консоли.
                print(f"состояние {name}: «{text}» — снимать эффекты рассказчику нельзя, "
                      f"срок отслеживает игра")
                continue
            rounds = rounds if rounds is not None else CONDITION_DEFAULT_ROUNDS
            add_condition(entity, text[:CONDITION_CHARS], rounds)
            # Обратно читаем из состояния: clean_conditions мог зажать срок по потолку
            # или обновить уже висящий эффект, и объявлять надо то, что получилось.
            wanted_kind = condition_kind(text)
            final = next((item for item in entity["conditions"]
                          if item["text"].casefold() == text[:CONDITION_CHARS].casefold()
                          or (wanted_kind and condition_kind(item["text"]) == wanted_kind)), None)
            applied.append((name, final["text"], final["rounds"]) if final
                           else (name, text[:CONDITION_CHARS], rounds))
        return applied

    def expire_conditions(self):
        """Снимает эффекты, у которых кончился срок. Вызывается под блокировкой раз в раунд.

        Возвращает [(имя, текст)] по снятым. Снимает КОД, а не модель, и это второе
        исправление того же бага: на живой партии модель навесила «Ранен (стабилизирован)»
        и больше про эффект не вспомнила — он остался в карточке до конца сессии.
        """
        gone = []
        for name, player in self.state["players"].items():
            for text in tick_conditions(player):
                gone.append((name, text))
        for name, unit in (((self.state.get("battle") or {}).get("units") or {}).items()):
            if isinstance(unit, dict) and not unit.get("is_player"):
                for text in tick_conditions(unit):
                    gone.append((name, text))
        return gone

    async def condition_cmd(self, writer, name, argument):
        """/cond ТЕКСТ — навесить себе эффект БЕЗ срока. /cond нет — снять все свои.

        Бессрочный, в отличие от эффектов рассказчика: игрок ставит его себе сам и сам
        же снимает, поэтому залипнуть у него он может только по своей воле. Без аргумента
        показывает текущие — как остальные команды карточки.
        """
        player = self.state["players"].get(name)
        if player is None:
            await self.send(writer, {"type": "error", "message": "Тебя нет в списке игроков."})
            return
        argument = " ".join(argument.split())
        if not argument:
            current = conditions_line(player)
            await self.send(writer, {"type": "system",
                                     "message": f"Состояние сейчас: {current or 'ничего не висит'}. "
                                                f"/cond ТЕКСТ навесить, /cond нет снять всё."})
            return
        if argument.casefold() in CONDITION_CLEARED:
            player["conditions"] = []
            save_state(self.state)
            await self.send(writer, {"type": "system", "message": "Все эффекты сняты."})
            await self.send_state()
            return
        add_condition(player, argument[:CONDITION_CHARS], rounds=None)
        save_state(self.state)
        await self.send(writer, {"type": "system",
                                 "message": f"Состояние: {conditions_line(player)}"})
        await self.send_state()
