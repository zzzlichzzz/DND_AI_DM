"""Команды карточки и характеристик персонажа."""

try:
    from .. import rules
    from .contract import SHEET_COMMANDS
    from ..state import (_stat_code, PLAYER_TEXT_LIMITS, STATS_BAD_CODE,
                          STATS_BAD_SET, STATS_BAD_VALUE, STATS_LOCKED,
                          STATS_NO_OFFER, STATS_NOT_SAVED, ability_mod,
                          apply_main_stats, apply_stats, class_profile,
                          condition_line, conditions_line, inventory_line,
                          apply_choice, grant_experience, offer_stats, save_state,
                          set_player_class, skill_label,
                         set_stat, stats_line)
except ImportError:
    import rules
    from server_logic.contract import SHEET_COMMANDS
    from state import (_stat_code, PLAYER_TEXT_LIMITS, STATS_BAD_CODE,
                        STATS_BAD_SET, STATS_BAD_VALUE, STATS_LOCKED,
                        STATS_NO_OFFER, STATS_NOT_SAVED, ability_mod,
                        apply_main_stats, apply_stats, class_profile,
                        condition_line, conditions_line, inventory_line,
                        apply_choice, grant_experience, offer_stats, save_state,
                        set_player_class, skill_label,
                       set_stat, stats_line)


class CharacterMixin:
    async def edit_sheet(self, writer, name, command):
        """Правка своей карточки: /desc, /traits, /skills. Без аргумента показывает текущее."""
        keyword, _, text = command.partition(" ")
        field, label = SHEET_COMMANDS[keyword]
        player = self.state["players"].get(name)
        if player is None:
            await self.send(writer, {"type": "error", "message": "Тебя нет в списке игроков."})
            return
        text = " ".join(text.split())[:PLAYER_TEXT_LIMITS[field]]
        if not text:
            await self.send(writer, {"type": "system",
                                     "message": f"{label} сейчас: {player.get(field) or 'не задано'}"})
            return
        if field == "class_name":
            result = set_player_class(player, text)
            if not result["ok"]:
                await self.send(writer, {"type": "error",
                                         "message": "Поддерживаются классы: воин и волшебник."})
                return
        else:
            player[field] = text
        # При смене класса выдаём стартовые заклинания профиля, если их ещё нет:
        # волшебник получает Свет/Снаряд/Щит, воин — ничего (приёмы позже).
        if field == "class_name":
            profile = class_profile(text)
            if profile.get("spells") and not player.get("spells"):
                player["spells"] = list(profile["spells"])
        save_state(self.state)
        await self.send(writer, {"type": "system", "message": f"{label} обновлено."})
        # Карточки публичны и лежат в state, поэтому рассылки состояния достаточно.
        # Отдельного объявления не делаем: на старте игры это девять сообщений подряд.
        await self.send_state()

    async def choose_character(self, writer, name, argument):
        """Применяет закрытый выбор создания или повышения уровня."""
        player = self.state["players"].get(name)
        if player is None:
            await self.send(writer, {"type": "error", "message": "Тебя нет в списке игроков."})
            return
        parts = argument.split()
        if len(parts) < 2:
            await self.send(writer, {"type": "error",
                                     "message": "Формат: /choose class_skills НАВЫК НАВЫК."})
            return
        result = apply_choice(player, parts[0], parts[1:])
        if not result["ok"]:
            await self.send(writer, {"type": "error",
                                     "message": "Этот выбор недоступен или заполнен неверно."})
            return
        save_state(self.state)
        labels = ", ".join(skill_label(skill) for skill in result["selected"])
        await self.send(writer, {"type": "system", "message": f"Выбраны навыки: {labels}."})
        await self.send_state()

    def sheet_report(self, name):
        player = self.state["players"].get(name)
        if not player:
            return "Тебя нет в списке игроков."
        health = f"{name}: {player.get('hp')}/{player.get('max_hp')} HP"
        dying = condition_line(player)
        lines = [f"{health} — {dying}" if dying else health]
        for keyword, (field, label) in SHEET_COMMANDS.items():
            lines.append(f"{label}: {player.get(field) or f'не задано, задай через {keyword} ТЕКСТ'}")
        lines.append(f"Состояние: {conditions_line(player) or 'ничего не висит'}")
        stats = stats_line(player)
        if stats:
            lines.append(f"Характеристики: {stats}")
            mains = ", ".join(rules.STAT_TITLES.get(code, code)
                              for code in player.get("main_stats") or [])
            if mains:
                lines.append(f"Основные характеристики: {mains} — к ним идёт бонус "
                             f"мастерства +{rules.proficiency_bonus(player.get('level'))}")
        elif player.get("stat_offer"):
            offer = ", ".join(str(value) for value in sorted(player["stat_offer"], reverse=True))
            lines.append(f"Характеристики не разложены. Предложено: {offer}. "
                         f"Окно персонажа или /stats СИЛ=12 ЛОВ=16 …")
        else:
            lines.append("Характеристики ещё не брошены: перезаход или /statroll.")
        lines.append(f"При себе: {inventory_line(player) or 'пусто'}")
        return "\n".join(lines)

    async def stat_roll(self, writer, name):
        """Переброс набора на раскладку. Разрешён только до сохранения характеристик.

        Кнопку окна обслуживает та же команда: кнопки всегда остаются транспортом,
        игрок их не набирает. Счётчика попыток нет по решению пользователя — пока набор
        не заперт, переброс бесплатен; после сохранения числа правит только хост.
        """
        player = self.state["players"].get(name)
        if player is None:
            await self.send(writer, {"type": "error", "message": "Тебя нет в списке игроков."})
            return
        if stats_line(player):
            await self.send(writer, {"type": "error",
                                     "message": "Характеристики уже сохранены. Меняет их только "
                                                f"хост: /setstat ИМЯ КОД ЧИСЛО."})
            return
        offer = offer_stats(player)
        save_state(self.state)
        shown = ", ".join(str(value) for value in sorted(offer, reverse=True))
        await self.send(writer, {"type": "system",
                                 "message": f"Новый набор: {shown}. Разложи значения по шести "
                                            f"характеристикам и сохрани."})
        await self.send_state()

    @staticmethod
    def parse_layout(argument):
        """«СИЛ=12 ЛОВ=16 …» -> ({код: число}, непонятные куски).

        Регистр и полные названия («Харизма=14») понимаются: команда набирается руками
        редко, но и редкий набор не должен угадываться молча.
        """
        layout, bad = {}, []
        for token in argument.split():
            raw_code, sep, raw_value = token.partition("=")
            code = _stat_code(raw_code) if sep else None
            value = None
            if sep and raw_value.lstrip("-+").isdigit():
                try:
                    value = int(raw_value)
                except ValueError:
                    value = None
            if code is None or value is None:
                bad.append(token)
            else:
                layout[code] = value
        return layout, bad

    def stats_refusal(self, result):
        """Фраза отказа по коду причины. Коды приходят из state, формулировки живут здесь."""
        reason = result.get("reason")
        if reason == STATS_LOCKED:
            return ("Характеристики уже сохранены и меняются только хостом: "
                    "/setstat ИМЯ КОД ЧИСЛО.")
        if reason == STATS_NO_OFFER:
            return ("Сервер не предлагал набор: он кидается при входе или командой /statroll, "
                    "пока характеристики не сохранены.")
        if reason == STATS_BAD_SET:
            offer = ", ".join(str(value) for value in result.get("offer", []))
            got = ", ".join(str(value) for value in result.get("got", []))
            return (f"Раскладка обязана быть перестановкой выданного набора. "
                    f"Выдано: {offer}. Получено: {got}.")
        if reason == STATS_BAD_CODE:
            return f"Не понял название характеристики. Коды: {', '.join(rules.STAT_CODES)}."
        return f"Сохранить раскладку не получилось ({reason})."

    async def stats_save(self, writer, name, argument):
        """/stats СИЛ=12 ЛОВ=16 … — сохранить раскладку предложенного набора. Один раз.

        Без аргумента показывает текущее, как остальные команды карточки. Отсутствие
        какой-то из шести характеристик — отказ с перечислением недостающего, а не догадка:
        молчаливая дописка нулями превратила бы опечатку в персонажа с ХАР=0.
        """
        player = self.state["players"].get(name)
        if player is None:
            await self.send(writer, {"type": "error", "message": "Тебя нет в списке игроков."})
            return
        if not argument.strip():
            saved = stats_line(player)
            if saved:
                await self.send(writer, {"type": "system",
                                         "message": f"Сохранено: {saved}."})
            else:
                offer = sorted(player.get("stat_offer") or [], reverse=True)
                hint = ", ".join(str(value) for value in offer) or "набор ещё не брошен"
                await self.send(writer, {"type": "system",
                                         "message": f"Формат: /stats СИЛ=12 ЛОВ=16 … "
                                                    f"На раскладку предложено: {hint}."})
            return
        layout, bad = self.parse_layout(argument)
        if bad:
            await self.send(writer, {"type": "error",
                                     "message": f"Не понял {', '.join(bad)}. Формат пары: "
                                                f"КОД=ЧИСЛО, например СИЛ=14."})
            return
        missing = [code for code in rules.STAT_CODES if code not in layout]
        if missing:
            await self.send(writer, {"type": "error",
                                     "message": f"Не хватает: {', '.join(missing)}. "
                                                f"Все шесть: {', '.join(rules.STAT_CODES)}."})
            return
        result = apply_stats(player, layout)
        if not result["ok"]:
            await self.send(writer, {"type": "error", "message": self.stats_refusal(result)})
            return
        save_state(self.state)
        await self.send(writer, {"type": "system",
                                 "message": f"Характеристики сохранены: {stats_line(player)}. "
                                            f"Теперь их меняет только хост."})
        await self.send_state()

    async def main_stats_cmd(self, writer, name, argument):
        """/main ХАР [ИНТ] — основные характеристики класса.

        Запираются вместе со stats: от основной идёт бонус мастерства к проверкам, и
        переставлять её перед каждой проверкой — та же болезнь, что переставлять числа.
        Поэтому окно отправляет /main ДО /stats, а опоздавшему вручную отказ показывает
        хостовую /setmain — человек за столом сильнее механики.
        """
        player = self.state["players"].get(name)
        if player is None:
            await self.send(writer, {"type": "error", "message": "Тебя нет в списке игроков."})
            return
        codes = argument.split()
        if not codes:
            current = ", ".join(rules.STAT_TITLES.get(code, code)
                                for code in player.get("main_stats") or []) or "не выбраны"
            await self.send(writer, {"type": "system",
                                     "message": f"Основные характеристики сейчас: {current}. "
                                                f"Формат: /main КОД [КОД], например /main ХАР."})
            return
        result = apply_main_stats(player, codes)
        if not result["ok"]:
            if result["reason"] == STATS_LOCKED:
                phrase = ("Характеристики уже сохранены, основная меняется только хостом: "
                          "/setmain ИМЯ КОД [КОД].")
            elif result["reason"] == STATS_BAD_CODE:
                phrase = (f"Не понял «{argument}». Названия: {', '.join(rules.STAT_CODES)} "
                          f"или полностью («Харизма»). Не больше двух, без повторов.")
            else:
                phrase = f"Не получилось ({result['reason']})."
            await self.send(writer, {"type": "error", "message": phrase})
            return
        save_state(self.state)
        mains = ", ".join(rules.STAT_TITLES[code] for code in result["main_stats"])
        await self.send(writer, {"type": "system",
                                 "message": f"Основные характеристики: {mains}. К проверкам "
                                            f"по ним идёт бонус мастерства "
                                            f"+{rules.proficiency_bonus(player.get('level'))}."})

    async def set_stat_cmd(self, writer, name, argument):
        """/setstat ИМЯ КОД ЧИСЛО — точечная правка хоста после сохранения набора.

        Работает только по СОХРАНЁННОМУ набору: правка до сохранения сделала бы словарь
        частичным, а частичный отбрасывается целиком при следующей загрузке — хост молча
        потерял бы всё. До сохранения существует ровно один путь: /statroll и раскладка.
        """
        parts = argument.split()
        if len(parts) != 3:
            await self.send(writer, {"type": "error",
                                     "message": "Формат: /setstat ИМЯ КОД ЧИСЛО, например "
                                                "/setstat Аня ХАР 16. После сохранения набора."})
            return
        target = parts[0]
        player = self.state["players"].get(target)
        if player is None:
            known = ", ".join(self.state["players"]) or "никого"
            await self.send(writer, {"type": "error",
                                     "message": f"Игрока «{target}» нет в списке. Есть: {known}."})
            return
        value = int(parts[2]) if parts[2].lstrip("-+").isdigit() else None
        result = set_stat(player, parts[1], value)
        if not result["ok"]:
            reason = result["reason"]
            if reason == STATS_NOT_SAVED:
                phrase = (f"у {target} характеристики ещё не сохранены: сначала /statroll "
                          f"и раскладка.")
            elif reason == STATS_BAD_CODE:
                phrase = f"Не понял код. Коды: {', '.join(rules.STAT_CODES)}."
            elif reason == STATS_BAD_VALUE:
                phrase = (f"Число должно быть целым от {rules.STAT_MIN} до {rules.STAT_MAX}, "
                          f"а не «{parts[2]}».")
            else:
                phrase = f"Не получилось ({reason})."
            await self.send(writer, {"type": "error", "message": phrase})
            return
        save_state(self.state)
        await self.system(f"{name} правит характеристики, {target}: {stats_line(player)}.")
        await self.send_state()

    async def set_main_cmd(self, writer, name, argument):
        """/setmain ИМЯ КОД [КОД] — правка хостом основных характеристик после запирания.

        Через apply_main_stats с trusted=True: обход запрета для хоста осознанный, тот же
        приём, что trusted у /hp. Механика не должна оказываться сильнее людей за столом.
        """
        parts = argument.split()
        if len(parts) < 2:
            await self.send(writer, {"type": "error",
                                     "message": "Формат: /setmain ИМЯ КОД [КОД], например "
                                                "/setmain Аня ХАР ИНТ."})
            return
        target, codes = parts[0], parts[1:]
        player = self.state["players"].get(target)
        if player is None:
            known = ", ".join(self.state["players"]) or "никого"
            await self.send(writer, {"type": "error",
                                     "message": f"Игрока «{target}» нет в списке. Есть: {known}."})
            return
        result = apply_main_stats(player, codes, trusted=True)
        if not result["ok"]:
            if result["reason"] == STATS_BAD_CODE:
                phrase = (f"Не понял названия. Коды: {', '.join(rules.STAT_CODES)} или "
                          f"полностью («Харизма»). Не больше двух, без повторов.")
            else:
                phrase = f"Не получилось ({result['reason']})."
            await self.send(writer, {"type": "error", "message": phrase})
            return
        save_state(self.state)
        mains = ", ".join(rules.STAT_TITLES[code] for code in result["main_stats"])
        await self.system(f"{name} задаёт основные характеристики {target}: {mains}.")
        await self.send_state()

    async def grant_xp(self, writer, name, argument):
        """/xp ЧИСЛО [ИМЯ] — начислить опыт. Хосту и любому игроку: стол один.

        Пороги уровней классические DnD. При достижении порога уровень растёт
        автоматически: пересчитываются пул манны, открываются круги, добавляется
        максимум HP (база класса + ТЕЛ).
        """
        parts = argument.split()
        if not parts or not parts[0].lstrip("-+").isdigit():
            await self.send(writer, {"type": "error",
                                     "message": "Формат: /xp ЧИСЛО [ИМЯ]. "
                                                "Без имени опыт получает говорящий."})
            return
        amount = int(parts[0])
        target = parts[1] if len(parts) > 1 else name
        player = self.state["players"].get(target)
        if player is None:
            known = ", ".join(self.state["players"]) or "никого"
            await self.send(writer, {"type": "error",
                                     "message": f"Игрока «{target}» нет в списке. Есть: {known}."})
            return
        result = grant_experience(player, amount, allow_negative=True)
        save_state(self.state)
        if result["levels_gained"]:
            await self.system(f"{target} достигает {result['level']}-го уровня! "
                              f"Максимум HP +{result['hp_gained']}.")
        else:
            await self.system(f"{name} даёт {target} {result['added']} опыта.")
        await self.send_state()
