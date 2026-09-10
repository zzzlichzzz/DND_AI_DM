"""Использование и метание предметов."""

try:
    from ..state import (HP_DEAD, ITEM_AMBIGUOUS, ITEM_CURE, ITEM_HEAL,
                         ITEM_LIGHT, ITEM_NEEDS_EQUIP, ITEM_NEEDS_TARGET,
                         ITEM_NOT_USABLE, ITEM_THROW, ITEM_VALUABLE,
                          apply_unit_hp, blocks_actions, can_reach_cell, cell_distance,
                         inventory_line, inventory_names, item_info, item_kind,
                         item_range, resolve_attack, roll_damage, rounds_word,
                         save_state, spend_item, unit_undead, use_inventory)
    from .names import enemy_unit_name
except ImportError:
    from state import (HP_DEAD, ITEM_AMBIGUOUS, ITEM_CURE, ITEM_HEAL,
                       ITEM_LIGHT, ITEM_NEEDS_EQUIP, ITEM_NEEDS_TARGET,
                       ITEM_NOT_USABLE, ITEM_THROW, ITEM_VALUABLE,
                        apply_unit_hp, blocks_actions, can_reach_cell, cell_distance,
                       inventory_line, inventory_names, item_info, item_kind,
                       item_range, resolve_attack, roll_damage, rounds_word,
                       save_state, spend_item, unit_undead, use_inventory)
    from server_logic.names import enemy_unit_name


class ItemActionsMixin:
    async def use_item(self, writer, name, argument):
        """/use ПРЕДМЕТ [ЦЕЛЬ] — использовать предмет из сумки. Логика на сервере.

        Разделение труда: код решает ИСХОД (зелье лечит по формуле каталога и тратится,
        верёвка не кончается, склянка летит по правилам броска), рассказчик получает
        готовый факт механикой раунда и описывает его словами. Так предмет нельзя
        «перепить» хитрой формулировкой заявки: сколько бы игрок ни написал прозы про
        глоток, списывает код.

        Использование ТРАТИТ ДЕЙСТВИЕ раунда (5e, решение пользователя: «берем книжный
        вариант»). Но только В БОЮ — ровно как у заклинаний: раунд мирной сцены это
        единица рассказа произвольной длины, и мерить разговор шестью секундами схватки
        значило бы запрещать второй глоток за полчаса пути. Вне боя ограничения нет
        вовсе (решение пользователя: «снять ограничение»), прежнее «один предмет за
        раунд» отменено — его заменила настоящая экономика действий.

        Метательный предмет (алхимический огонь, святая вода) наводится и считается
        ЗДЕСЬ, потому что дальность и видимость — свойства поля: use_inventory возвращает
        отказ ITEM_NEEDS_TARGET, и дальше работает throw_item тем же аппаратом, что удар.

        Без сознания команда недоступна через allowed(): выпить зелье — поступок.
        """
        player = self.state["players"].get(name)
        if player is None:
            await self.send(writer, {"type": "error", "message": "Тебя нет в списке игроков."})
            return
        if blocks_actions(player):
            await self.send(writer, {"type": "error",
                                     "message": f"{name} парализован и не может действовать."})
            return
        argument = " ".join(argument.split())
        if not argument:
            await self.send(writer, {"type": "error",
                                     "message": f"Формат: /use ПРЕДМЕТ. У тебя: "
                                                f"{inventory_line(player) or 'ничего'}."})
            return
        # Действие считается только на поле: битва мерит время раундами, мирная сцена нет.
        _battle, _units, _me, stand_refusal = self.battle_stand(name)
        on_field = not stand_refusal
        if on_field and not self.can_spend_action(name):
            await self.send(writer, {"type": "error", "message": self.action_refusal(name)})
            return
        # Метательный предмет отделяется ДО применения: у него в аргументе ещё и цель,
        # и опознавать предмет надо по началу строки, а не по всей.
        thrown = self.match_throw(player, argument)
        if thrown is not None:
            await self.throw_item(writer, name, thrown, on_field)
            return
        result = use_inventory(player, argument)
        if not result["ok"]:
            if result["reason"] == ITEM_NEEDS_TARGET:
                await self.send(writer, {"type": "error",
                                         "message": f"«{result['item']}» надо в кого-то "
                                                    f"бросить: /use {result['item']} ЦЕЛЬ."})
                return
            if result["reason"] == ITEM_NEEDS_EQUIP:
                # Снаряжение НАДЕВАЮТ. Отказ с точной командой, а не молчаливое
                # «использовал меч» без следствий: команда другая, и игрок должен её
                # увидеть, а не догадываться, почему ничего не изменилось.
                await self.send(writer, {"type": "error",
                                         "message": f"«{result['item']}» надевают, а не "
                                                    f"применяют: /equip {result['item']}."})
                return
            if result["reason"] == ITEM_NOT_USABLE:
                # Один код отказа, две причины. Различает их ВИД из ответа: у стрел
                # применения нет потому, что их тратит выстрел, у шкуры — потому что
                # она вообще ни на что не годна, кроме продажи. Сказать про клык «его
                # тратит выстрел» было бы неправдой, а общая фраза не подсказала бы
                # игроку, что делать дальше.
                if result.get("kind") == ITEM_VALUABLE:
                    await self.send(writer, {"type": "error",
                                             "message": f"«{result['item']}» ни на что не "
                                                        f"годится, кроме продажи: /sell "
                                                        f"{result['item']} у торговца."})
                    return
                await self.send(writer, {"type": "error",
                                         "message": f"«{result['item']}» сам по себе не "
                                                    f"применяется — его тратит выстрел."})
                return
            if result["reason"] == ITEM_AMBIGUOUS:
                await self.send(writer, {"type": "error",
                                         "message": f"«{argument}» подходит сразу к нескольким "
                                                    f"предметам. Назови точнее: "
                                                    f"{inventory_line(player)}."})
                return
            if result["reason"] == HP_DEAD:
                await self.send(writer, {"type": "error",
                                         "message": "Мёртвому зелье не поможет."})
                return
            await self.send(writer, {"type": "error",
                                     "message": f"«{argument}» у тебя нет. При себе: "
                                                f"{inventory_line(player) or 'пусто'}."})
            return
        if on_field:
            self.spend_action(name, f"использовал {result['item']}")
        save_state(self.state)
        if result["effect"] == ITEM_HEAL:
            # Объявление здоровья несёт и структуру, и фразу, и идёт игрокам; а вот в
            # механику для рассказчика уходит ОСОБАЯ строка с явным «уже применено».
            # Иначе модель читала бы «Аня восстанавливает 3 HP» как происходящее и
            # добавляла те же 3 HP блоком ХП — двойное лечение из чистого пересказа.
            note = (f"{name} выпил зелье: +{result['heal']} HP уже применено игрой, "
                    f"теперь {result['hp']['hp']}/{result['hp']['max_hp']} HP. "
                    f"Лечение не дублируй и блок ХП для этого не нужен.")
            await self.announce_hp(name, result["hp"], source="item", actor=name,
                                   mechanics_text=note)
        elif result["effect"] == ITEM_CURE:
            if result["cured"]:
                await self.system(f"{name} использует {result['item']}: снято — "
                                  f"{', '.join(result['cured'])}.")
                self.remember_mechanics(f"{name} применил {result['item']} и избавился "
                                        f"от состояния: {', '.join(result['cured'])}. "
                                        f"Игра эффект уже сняла.")
            else:
                # Ничего не сняло — предмет всё равно потрачен: выпить противоядие
                # наудачу это выбор игрока, и отменять его код не вправе.
                await self.system(f"{name} использует {result['item']}, но снимать "
                                  f"было нечего.")
                self.remember_mechanics(f"{name} применил {result['item']} впустую: "
                                        f"снимать было нечего.")
        elif result["effect"] == ITEM_LIGHT:
            await self.system(f"{name} использует {result['item']}: "
                              f"{result['description']} "
                              f"({rounds_word(result['rounds'])}).")
            self.remember_mechanics(f"{name} зажёг {result['item']}: "
                                    f"{result['description']} Состояние "
                                    f"«{result['condition']}» игра уже навесила на "
                                    f"{rounds_word(result['rounds'])}.")
        else:
            await self.system(f"{name} использует {result['item']}: {result['description']}")
            # Факт для рассказчика: он не видел ни предмета, ни описания в карточке
            # (сервер — источник правды), поэтому описание едет вместе с использованием.
            self.remember_mechanics(f"{name} использовал предмет {result['item']} "
                                    f"({result['description']}).")
        if result["spent"]:
            await self.system(f"{name} израсходовал «{result['item']}».")
        elif result["left"]:
            await self.system(f"У «{result['item']}» осталось зарядов: {result['left']}.")
        await self.send_state()

    @staticmethod
    def match_throw(player, argument):
        """Метательный предмет по началу строки: (индекс, имя, запись, остаток) или None.

        Отдельно от match_inventory, потому что у метательного в аргументе есть ХВОСТ —
        цель: «/use алхимический огонь Гоблин». Опознать предмет можно только по началу
        строки, и по той же причине, по которой это делает match_spell для заклинаний:
        названия многословны, и отделить имя от цели можно лишь зная каталог.
        """
        if not isinstance(player, dict):
            return None
        raw = " ".join(str(argument or "").split())
        names = inventory_names(player.get("inventory"))
        best = None
        for index, item_name in enumerate(names):
            info = item_info(item_name)
            if info is None or item_kind(info) != ITEM_THROW:
                continue
            folded = item_name.casefold().replace("ё", "е")
            head = raw.casefold().replace("ё", "е")
            if head == folded or head.startswith(folded + " "):
                if best is None or len(folded) > len(best[1].casefold()):
                    best = (index, item_name, info, raw[len(item_name):].strip())
        return best

    async def throw_item(self, writer, name, thrown, on_field):
        """Бросок метательного предмета: попадание, урон, расход. Тем же аппаратом, что удар.

        Здесь сходится всё то же, что в /attack: дальность и прямая видимость поля
        (can_reach_cell), бросок попадания против КД (rules.attack_check внутри
        resolve_attack), урон кубиком сервера и снятие фигурки при нуле здоровья
        (apply_unit_hp). Модель не участвует ни в чём — получает готовый факт.

        Святая вода по живому существу НЕ тратится и урона не наносит (5e: только по
        нежити и исчадиям). Признак нежити стоит в бестиарии, а не угадывается по имени;
        промах игрока это его выбор, а вот отобрать склянку за неверную цель значило бы
        наказать за незнание бестиария, которого он не видит.
        """
        index, item_name, info, rest = thrown
        player = self.state["players"].get(name)
        if not on_field:
            await self.send(writer, {"type": "error",
                                     "message": f"«{item_name}» бросают в бою: цель нужна "
                                                f"на карте."})
            return
        battle, units, me, refusal = self.battle_stand(name)
        if refusal:
            await self.send(writer, {"type": "error", "message": refusal})
            return
        victim = enemy_unit_name(units, rest) or ""
        foe = units.get(victim) if victim else None
        if not isinstance(foe, dict):
            foes = ", ".join(unit_name for unit_name, unit in units.items()
                             if not unit.get("is_player")) or "никого"
            await self.send(writer, {"type": "error",
                                     "message": f"Кого целим? Формат: /use {item_name} ЦЕЛЬ. "
                                                f"На поле: {foes}."})
            return
        reach = item_range(info)
        ok, why = can_reach_cell(battle, me.get("pos"), foe.get("pos"), reach)
        if not ok:
            await self.send(writer, {"type": "error",
                                     "message": f"Бросок не выйдет: {why} "
                                                f"(дальность {reach})."})
            return
        if info.get("undead_only") and not unit_undead(foe, victim):
            await self.send(writer, {"type": "error",
                                     "message": f"{victim} — не нежить, святая вода ему "
                                                f"безвредна. Склянка осталась при тебе."})
            return
        # Порядок как у /attack: сначала тратим действие и заряд, потом считаем исход.
        # Иначе промах оставлял бы склянку в сумке, и бросать можно было бы до попадания.
        self.spend_action(name, f"бросил {item_name}")
        spent = spend_item(player, index)
        distance = cell_distance(me.get("pos"), foe.get("pos"))
        hit = resolve_attack(player, foe, ranged=True, distance=distance)
        kind = info.get("damage_kind") or ""
        if not hit["ok"]:
            # Ключ разложенного броска — modifier, а НЕ bonus (rules.attack_check): под
            # прежним именем строка падала KeyError ровно на промахе, то есть путь
            # «метнул и не попал» не работал вовсе. Модификатор печатается со знаком:
            # у метательного он бывает отрицательным, и «+-1» выглядело бы опечаткой.
            fact = (f"{name} бросил {item_name} в {victim} и промахнулся "
                    f"(бросок {hit['attack']['roll']}{hit['attack']['modifier']:+d} против "
                    f"КД {hit['attack']['dc']}). Склянка разбилась впустую.")
            self.remember_mechanics(fact)
            self.log_battle(f"{name}: {item_name} в {victim} — промах.")
            await self.system(f"{name} метнул {item_name} в {victim} и промахнулся.")
        else:
            formula = str(info.get("damage") or "1d4")
            total, dice = roll_damage(formula)
            if hit["critical"]:
                extra, extra_dice = roll_damage(formula)
                total += extra
                dice += extra_dice
            result = apply_unit_hp(battle, victim, -max(1, total))
            hp_left = result.get("hp", 0) if result.get("ok") else 0
            dead = bool(result.get("ok") and result.get("dead"))
            fact = (f"{name} попал в {victim} броском {item_name}: "
                    f"{max(1, total)} {kind} урона"
                    + (f", {victim} убит." if dead
                       else f", у {victim} осталось {hp_left} HP."))
            self.remember_mechanics(fact)
            self.log_battle(f"{name}: {item_name} в {victim} — "
                            f"{max(1, total)} урона{', убит' if dead else ''}.")
            await self.system(f"{name} метнул {item_name} в {victim}: "
                              f"{max(1, total)} урона (кубики {dice})."
                              + (f" {victim} падает." if dead else ""))
        if spent["spent"]:
            await self.system(f"{name} израсходовал «{item_name}».")
        save_state(self.state)
        await self.close_if_won(self.state["round"])
        await self.send_state()
