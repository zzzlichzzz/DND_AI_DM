"""Применение заклинаний в бою."""

try:
    from .. import rules
    from ..state import (TARGET_CELL, TARGET_UNIT, apply_unit_hp, area_cells,
                          blocks_actions, can_cast, can_reach_cell, cast_spell, match_spell,
                          apply_abjuration_spell, save_effect,
                         save_state, spell_friendly_fire, spell_radius,
                         spell_range, spell_save_dc, spell_target,
                         unit_save_bonus, units_in_area)
    from .names import enemy_unit_name
except ImportError:
    import rules
    from state import (TARGET_CELL, TARGET_UNIT, apply_unit_hp, area_cells,
                        blocks_actions, can_cast, can_reach_cell, cast_spell, match_spell,
                        apply_abjuration_spell, save_effect,
                       save_state, spell_friendly_fire, spell_radius,
                       spell_range, spell_save_dc, spell_target,
                       unit_save_bonus, units_in_area)
    from server_logic.names import enemy_unit_name


class SpellsMixin:
    def spell_cell(self, units, rest, name):
        """Разбирает цель заклинания-по-клетке: «X Y» или имя врага. (клетка, отказ).

        Имя врага принимается наравне с координатами намеренно: «/cast Огненный шар
        Гоблин» — самая естественная запись у стола, а взрыв всё равно ложится в клетку,
        где этот гоблин стоит. Игроков по имени наводить НЕЛЬЗЯ: своих задевает только
        площадь, и делать союзника точкой прицела значило бы приглашать к опечатке,
        которая сожжёт отряд.
        """
        parts = rest.split()
        if len(parts) >= 2:
            try:
                return [int(parts[0]), int(parts[1])], ""
            except ValueError:
                pass
        target = enemy_unit_name(units, rest)
        foe = units.get(target) if target else None
        if isinstance(foe, dict) and isinstance(foe.get("pos"), list):
            return list(foe["pos"][:2]), ""
        return None, (f"Куда наводим? Формат: /cast {name} X Y "
                      f"или /cast {name} ИМЯ_ВРАГА.")

    async def cast_spell_cmd(self, writer, name, argument):
        """/cast Заклинание [ЦЕЛЬ | X Y] [!] — применить заклинание. Кнопка витрины шлёт её же.

        Порядок здесь важнее, чем в любой другой команде, потому что заклинание СТОИТ
        манны, и списывать её раньше проверок значило бы брать плату за то, чего не было:

        1. заклинание есть в книге (match_spell — имя многословно, отделить его от цели
           можно только зная каталог);
        2. круг открыт уровнем и манны хватает (can_cast, БЕЗ списания);
        3. действие раунда ещё не потрачено (или реакция — для заклинаний-реакций);
        4. цель законна: существо, клетка, дальность, прямая видимость;
        5. предупреждение о своих в площади и подтверждение;
        6. и только теперь cast_spell — списание манны и бросок урона.

        Мгновенно, а не в конце раунда (решение пользователя): симметрично /attack.
        Движение при этом делится действием — см. spend_action.

        Факт уходит в промпт ДО генерации прозы, как и у удара: рассказчик обязан знать,
        кто сгорел, прежде чем описывать вспышку.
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
            known = ", ".join(player.get("spells") or []) or "ничего"
            await self.send(writer, {"type": "error",
                                     "message": f"Формат: /cast Заклинание [ЦЕЛЬ|X Y]. "
                                                f"Изучено: {known}."})
            return
        # Подтверждение дружественного огня приезжает тем же текстом с «!» на конце:
        # клиент пересылает команду целиком, и второй формат сообщения не нужен.
        confirmed = argument.endswith("!")
        if confirmed:
            argument = argument[:-1].strip()
        info, rest = match_spell(player, argument)
        if info is None:
            known = ", ".join(player.get("spells") or []) or "ничего"
            await self.send(writer, {"type": "error",
                                     "message": f"«{argument}» не в твоих изученных "
                                                f"заклинаниях. Изучено: {known}."})
            return
        _info, refusal = can_cast(player, info["name"])
        if refusal is not None:
            if refusal.get("reason") == "circle_locked":
                await self.send(writer, {"type": "error",
                                         "message": f"Круг {refusal['circle']} тебе ещё "
                                                    f"не доступен на {player.get('level', 1)}-м "
                                                    f"уровне."})
            elif refusal.get("reason") == "no_mana":
                await self.send(writer, {"type": "error",
                                         "message": f"Манны не хватает: нужно "
                                                    f"{refusal.get('cost', '?')}, у тебя "
                                                    f"{player.get('mana', 0)}."})
            else:
                await self.send(writer, {"type": "error",
                                         "message": f"«{argument}» не в твоих изученных "
                                                    f"заклинаниях."})
            return
        # Экономика действий (этап 21, пункт 6). Заговор круга 0 тратит действие тоже:
        # «включая заговоры круга 0» — решение пользователя. Заклинание-реакция (Щит)
        # тратит РЕАКЦИЮ: в 5e это другая ячейка, и позволить магу за раунд и ударить
        # уходящего, и закрыться значило бы отдать ему два хода.
        #
        # ВНЕ БОЯ действия не считаются, и это не поблажка. Раунд мирной сцены — единица
        # рассказа произвольной длины («идём по коридору полчаса»), а не шесть секунд
        # схватки; запрещать в нём второе заклинание значило бы мерить разговор боевыми
        # шестью секундами. Экономика действий включается вместе с полем — там, где
        # у неё есть смысл.
        battle, units, me, stand_refusal = self.battle_stand(name)
        on_field = not stand_refusal
        reaction = str(info.get("type") or "action") == "reaction"
        if on_field and reaction:
            if name in self.reaction_used:
                await self.send(writer, {"type": "error",
                                         "message": f"Реакция на этот раунд уже "
                                                    f"израсходована "
                                                    f"({self.reaction_used[name]})."})
                return
        elif on_field and not self.can_spend_action(name):
            await self.send(writer, {"type": "error", "message": self.action_refusal(name)})
            return
        kind = spell_target(info)
        radius = spell_radius(info)
        center = None
        victim = ""
        # Наводить есть куда только на поле. Без карты заклинание остаётся ФАКТОМ для
        # рассказчика: цель описана прозой, и код не должен выдумывать координаты того,
        # чего нет на сетке. Так /cast работал до этапа 21, и мирные сцены этим живут.
        if on_field and kind in (TARGET_UNIT, TARGET_CELL):
            reach = spell_range(info)
            if kind == TARGET_UNIT:
                victim = enemy_unit_name(units, rest) or ""
                foe = units.get(victim) if victim else None
                if not isinstance(foe, dict):
                    foes = ", ".join(unit_name for unit_name, unit in units.items()
                                     if not unit.get("is_player")) or "никого"
                    await self.send(writer, {"type": "error",
                                             "message": f"Кого целим? Формат: /cast "
                                                        f"{info['name']} ЦЕЛЬ. На поле: "
                                                        f"{foes}."})
                    return
                center = list((foe.get("pos") or [])[:2])
            else:
                center, cell_refusal = self.spell_cell(units, rest, info["name"])
                if center is None:
                    await self.send(writer, {"type": "error", "message": cell_refusal})
                    return
            # Геометрия — та же функция, что у удара (can_reach_cell): дальность и стена
            # для заклинания значат ровно то же, что для стрелы.
            #
            # allow_self разрешён площади: шар себе под ноги — законная и очень плохая
            # идея, а «Мистический снаряд» в себя — опечатка.
            ok, reason = can_reach_cell(battle, me.get("pos"), center, reach,
                                        allow_self=bool(radius))
            if not ok:
                where = victim or f"[{center[0]},{center[1]}]"
                await self.send(writer, {"type": "error",
                                         "message": "Заклинание не легло: "
                                                    + self.attack_refusal(
                                                        reason, where, reach,
                                                        what="магия")})
                return
        # Предупреждение о своих (решение пользователя: «да, задевает, можно предупреждать
        # перед применением»). Считает СЕРВЕР и присылает список имён: геометрию знает
        # только он, а клиент не должен угадывать, кого накроет.
        if radius and center is not None and spell_friendly_fire(info) and not confirmed:
            cells = area_cells(battle, center, radius)
            friends = [unit_name for unit_name in units_in_area(battle, cells)
                       if (units.get(unit_name) or {}).get("is_player")]
            if friends:
                listed = ", ".join(friends)
                await self.send(writer, {
                    "type": "confirm",
                    "command": f"/cast {info['name']} {rest} !".replace("  ", " "),
                    "message": f"{info['name']} накроет своих: {listed}. "
                               f"Применять?"})
                return
        result = cast_spell(player, info["name"])
        if not result.get("ok"):
            # Сюда попасть можно только гонкой (манну потратили между can_cast и cast_spell),
            # и молчать об этом нельзя: игрок ждёт заклинания.
            await self.send(writer, {"type": "error",
                                     "message": f"{info['name']} не сработало "
                                                f"({result.get('reason')})."})
            return
        ward = apply_abjuration_spell(player, result.get("circle"), result.get("school"))
        if ward.get("ok"):
            await self.system(f"Магический оберег {name}: {ward['ward']}/{ward['max_ward']}.")
        if reaction and on_field:
            self.reaction_used[name] = info["name"]
        elif on_field:
            self.spend_action(name, f"заклинание {info['name']}")
        cost_part = f", {result['cost']} манна" if result["cost"] else " (заговор)"
        damage = result.get("damage")
        dice = "+".join(str(d) for d in result.get("damage_dice") or [])
        head = f"{name} колдует {result['spell']}{cost_part}: {result['description']}"
        if damage and radius and center is not None:
            await self.system(f"{head}. Взрыв в [{center[0]},{center[1]}], урон "
                              f"{result['damage_formula']} ({dice}) = {damage}.")
            await self.deal_area(player, name, result, center)
        elif damage and kind == TARGET_UNIT and victim:
            await self.system(f"{head}. Урон {result['damage_formula']} ({dice}) "
                              f"= {damage}.")
            await self.deal_spell_hit(name, result, victim)
        elif damage:
            # Урон есть, а цели нет (запись каталога без target). Факт всё равно нужен:
            # игроки видели число, и рассказчику молчать о нём нельзя.
            await self.system(f"{head}. Урон {result['damage_formula']} ({dice}) "
                              f"= {damage}.")
            self.remember_mechanics(f"{name} колдует {result['spell']}: "
                                    f"{result['description']}. Нанесено {damage} "
                                    f"{result.get('damage_kind') or ''} урона — "
                                    f"опиши попадание, но НЕ меняй это число.")
        else:
            await self.system(f"{head}.")
            self.remember_mechanics(f"{name} колдует {result['spell']} "
                                    f"({result['description']}).")
            self.log_battle(f"{name}: колдует {result['spell']}.")
        save_state(self.state)
        await self.send_state()

    async def deal_spell_hit(self, caster_name, result, target):
        """Точечное заклинание в одного врага: урон без броска попадания.

        Броска нет намеренно: «Мистический снаряд… не зная промаха» — это его книжное
        свойство, а не упрощение. Когда появится заклинание с атакой, оно пойдёт через
        deal_attack — тот путь уже есть и ждёт именно этого.
        """
        damage = int(result.get("damage") or 0)
        kind = result.get("damage_kind") or ""
        hurt = apply_unit_hp(self.state.get("battle") or {}, target, -damage)
        if hurt.get("dead"):
            await self.system(f"{target} падает и больше не встаёт.")
            self.remember_mechanics(f"{caster_name} убил {target} заклинанием "
                                    f"{result['spell']}: {damage} {kind} урона, "
                                    f"{target} мёртв и снят с поля. НЕ описывай "
                                    f"его дальнейших действий.")
            self.log_battle(f"{caster_name}: {result['spell']} по {target} — "
                            f"{damage} урона, {target} убит.")
            return
        if hurt.get("ok"):
            self.remember_mechanics(f"{caster_name} попал по {target} заклинанием "
                                    f"{result['spell']}: {damage} {kind} урона, "
                                    f"{target} ещё жив. Опиши попадание, но НЕ меняй "
                                    f"это число.")
            self.log_battle(f"{caster_name}: {result['spell']} по {target} — "
                            f"{damage} урона{self.wound_mark(target)}.")
            return
        # У врага нет чисел здоровья (старый сейв). Факт всё равно нужен.
        self.remember_mechanics(f"{caster_name} попал по {target} заклинанием "
                                f"{result['spell']}: {damage} {kind} урона.")
        self.log_battle(f"{caster_name}: {result['spell']} по {target} — {damage} урона.")

    async def deal_area(self, caster, caster_name, result, center):
        """Площадной эффект: спасброски и урон по всем накрытым. Возвращает список исходов.

        Один бросок урона на всю площадь (он уже сделан в cast_spell) — как в 5e: 8d6
        кидаются один раз, а спасбросок каждый бросает свой. Иначе Огненный шар стал бы
        лотереей, в которой один гоблин получает 8, а стоящий рядом 45.

        Спасбросок — вариант Б (решение пользователя): успех делит урон пополам, а не
        отменяет его. Порог считает spell_save_dc от карточки заклинателя, модификатор
        врага приходит одним числом из бестиария или тира (unit_save_bonus).

        Дружественный огонь применяется здесь же: своих ищут тем же units_in_area, и
        разницы между союзником и врагом в геометрии нет — она только в том, каким путём
        едет урон (apply_unit_hp врагу, apply_hp игроку).
        """
        battle = self.state.get("battle") or {}
        damage = int(result.get("damage") or 0)
        kind = result.get("damage_kind") or ""
        radius = int(result.get("radius") or 0)
        cells = area_cells(battle, center, radius)
        friendly = bool(result.get("friendly_fire"))
        dc = spell_save_dc(caster)
        save_stat = result.get("save_stat") or ""
        units = battle.get("units") or {}
        players = self.state.get("players") or {}
        # Список фиксируется ДО применения урона: убитый первым же ударом исчезает из
        # units, и обход по живому словарю потерял бы половину площади.
        caught = [unit_name for unit_name in units_in_area(battle, cells)
                  if friendly or not (units.get(unit_name) or {}).get("is_player")]
        if not caught:
            self.remember_mechanics(f"{caster_name}: {result['spell']} в "
                                    f"[{center[0]},{center[1]}] — в область НИКТО "
                                    f"не попал. Опиши взрыв, который никого не задел.")
            self.log_battle(f"{caster_name}: {result['spell']} в [{center[0]},{center[1]}] "
                            f"— никого не задело.")
            await self.system("В область не попал никто.")
            return []
        done = []
        for unit_name in caught:
            unit = units.get(unit_name)
            if not isinstance(unit, dict):
                continue
            is_player = bool(unit.get("is_player"))
            target_card = players.get(unit_name) if is_player else unit
            saved = False
            if save_stat:
                save_kind = {"ЛОВ": rules.SAVE_DEX, "СИЛ": rules.SAVE_STR}.get(
                    save_stat, rules.SAVE_DEX)
                bonus = None if is_player else unit_save_bonus(unit)
                if not is_player and bonus is None:
                    # У врага нет числа спасброска (старый сейв): считаем провал.
                    # Выдумать ему модификатор код не имеет права — так же, как он не
                    # выдумывает бонус атаки врагу без чисел.
                    bonus = 0
                effect = save_effect(target_card, save_kind)
                check = rules.save_check(target_card if is_player else None, dc,
                                          kind=save_kind, bonus=bonus,
                                          mode=effect["mode"],
                                          automatic_failure=effect["automatic_failure"])
                saved = bool(check["ok"])
                if check["automatic_failure"]:
                    await self.system(f"{unit_name}, спасбросок {save_stat}: "
                                      f"автоматический провал из-за паралича.")
                else:
                    await self.system(f"{unit_name}, спасбросок {save_stat}: "
                                      f"d20={check['roll']}{check['modifier']:+d} = "
                                      f"{check['total']} против {dc} — "
                                      f"{'успех, половина урона' if saved else 'провал'}.")
            hit = max(1, damage // rules.SAVE_HALVES) if saved else damage
            if is_player:
                # Урон площадью законно бывает больше запаса здоровья (8d6 против
                # двадцати хп волшебника), поэтому идёт через hurt_player: обычный
                # предохранитель apply_hp против выдуманных чисел здесь щадил бы игрока.
                await self.hurt_player(unit_name, hit, caster_name)
                done.append((unit_name, hit, saved, False))
                continue
            hurt = apply_unit_hp(battle, unit_name, -hit)
            dead = bool(hurt.get("dead"))
            if dead:
                await self.system(f"{unit_name} падает и больше не встаёт.")
            done.append((unit_name, hit, saved, dead))
        # Факт для рассказчика — ОДНОЙ строкой на всю площадь: кого накрыло и насколько.
        # Иначе он опишет взрыв, задевший «всех вокруг», тогда как код накрыл двоих из
        # пяти, — тот самый лудонарративный разрыв.
        #
        # Строка собрана ПЛОТНО, и каждое сокращение здесь оплачено живым прогоном:
        # `clean_mechanics` режет по MECHANICS_CHARS, а пять накрытых утопленников с
        # именами по четырнадцать символов в предел не влезали — отваливался хвост
        # со списком, то есть самое ценное. Поэтому:
        #
        # - исходы СГРУППИРОВАНЫ, а не перечислены по одному: чисел ровно два (полный
        #   урон и половина у тех, кто увернулся), значит имена можно собрать в группы;
        # - координат взрыва тут НЕТ. Комментатору они запрещены самим промптом («клетки
        #   и числа в прозе не нужны»), а тактику клетка доезжает журналом боя;
        # - запрет стоит ПЕРЕД именами: обрезка рубит конец, и терять она должна имя,
        #   а не правило.
        full = int(damage)
        half = max(1, full // rules.SAVE_HALVES)
        killed = [n for n, _h, _s, dead in done if dead]
        dodged = [n for n, _h, saved, dead in done if saved and not dead]
        struck = [n for n, _h, saved, dead in done if not saved and not dead]
        groups = []
        if killed:
            groups.append(f"убиты: {', '.join(killed)}")
        if struck:
            groups.append(f"{full} урона: {', '.join(struck)}")
        if dodged:
            groups.append(f"увернулись ({half} урона): {', '.join(dodged)}")
        listed = "; ".join(groups)
        self.remember_mechanics(f"{caster_name}: {result['spell']}, урон {kind}. "
                                f"Задело ТОЛЬКО этих, других не добавляй и числа "
                                f"не меняй. {listed}.")
        self.log_battle(f"{caster_name}: {result['spell']} в [{center[0]},{center[1]}] "
                        f"— {listed}.")
        return done
