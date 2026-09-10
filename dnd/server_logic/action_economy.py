"""Экономика действий, движение и провоцированные реакции."""

try:
    from .. import rules
    from ..state import (BATTLE_DEFAULT_SPEED, blocks_actions, can_act,
                          can_opportunity_attack, can_reach_cell, is_enemy_unit,
                          move_cost, resolve_attack, save_state, use_action_surge)
except ImportError:
    import rules
    from state import (BATTLE_DEFAULT_SPEED, blocks_actions, can_act,
                       can_opportunity_attack, can_reach_cell, is_enemy_unit,
                       move_cost, resolve_attack, save_state, use_action_surge)


class ActionEconomyMixin:
    def action_used_count(self, name):
        value = self.acted_this_round.get(name)
        if isinstance(value, list):
            return len(value)
        return 1 if value else 0

    def action_capacity(self, name):
        return 2 if name in self.action_surge_active else 1

    def can_spend_action(self, name):
        return self.action_used_count(name) < self.action_capacity(name)

    def action_descriptions(self, name):
        value = self.acted_this_round.get(name)
        return list(value) if isinstance(value, list) else ([value] if value else [])

    def spend_bonus_action(self, name, what):
        if name in self.bonus_used:
            return False
        self.bonus_used[name] = what
        return True

    def activate_action_surge(self, name):
        player = (self.state.get("players") or {}).get(name)
        if name in self.action_surge_active:
            return {"ok": False, "reason": "active"}
        result = use_action_surge(player)
        if result.get("ok"):
            self.action_surge_active.add(name)
        return result

    def action_refusal(self, name):
        """Отказ «действие на этот раунд уже потрачено» с указанием, на что именно.

        Одна формулировка на все траты действия (/attack, /cast, /disengage): игрок
        должен видеть не «нельзя», а ЧЕМ он занят, — иначе выбор между ударом и
        заклинанием выглядит случайным запретом.
        """
        used = ", ".join(self.action_descriptions(name)) or "действие"
        return (f"Действия на этот раунд уже потрачены "
                f"({used}). "
                f"Оно восстановится в следующем раунде.")

    def movement_left(self, name):
        """Сколько клеток движения осталось у юнита от текущего якоря. None — полная скорость.

        None, а не число скорости: reachable_cells сама знает скорость юнита, и дублировать
        её здесь значило бы завести второе место, где написано, кто как быстро ходит.
        """
        value = self.move_left.get(name)
        return value if isinstance(value, int) and not isinstance(value, bool) else None

    def spend_action(self, name, what):
        """Тратит действие раунда и ЗАКРЕПЛЯЕТ пройденное движение.

        Второе здесь не побочный эффект, а суть требования пользователя: «если игрок из 6
        дальности потратил 3, а после активировал что-то, то его дальность из той точки где
        он активировал будет уже на 3 меньше». Поэтому в момент действия считается цена
        уже сделанного шага (move_cost тем же аппаратом, что подсветка и валидация), она
        вычитается из остатка, а якорь переезжает в текущую клетку. Движение в 5e можно
        разрывать вокруг действия — и вторая половина шагов пойдёт уже отсюда.

        Одна функция на все траты (/attack, /cast, /disengage): если бы каждая команда
        двигала якорь сама, одна из них однажды забыла бы это сделать, и игрок получил бы
        полную скорость после удара.
        """
        previous = self.action_descriptions(name)
        previous.append(what)
        self.acted_this_round[name] = previous[0] if len(previous) == 1 else previous
        battle = self.state.get("battle") or {}
        unit = ((battle.get("units") or {}).get(name))
        if not isinstance(unit, dict):
            return
        here = list(unit.get("pos") or [0, 0])
        anchor = self.move_anchor.get(name)
        if anchor is None:
            # Игрок не двигался: якорь ставится сейчас, остаток — полная скорость.
            self.move_anchor[name] = here
            return
        spent = move_cost(battle, name, here, origin=anchor,
                          budget=self.movement_left(name),
                          entity=(self.state.get("players") or {}).get(name))
        if spent is None:
            # Клетка недостижима от якоря (перестройка поля, правка сейва). Считаем
            # движение израсходованным целиком: выдумать цену пути честнее нельзя,
            # а «бесплатно» подарило бы игроку полный ход.
            spent = self.movement_left(name)
            spent = spent if spent is not None else \
                (unit.get("speed") or BATTLE_DEFAULT_SPEED)
        left = self.movement_left(name)
        if left is None:
            left = unit.get("speed") or BATTLE_DEFAULT_SPEED
        self.move_left[name] = max(0, left - int(spent))
        self.move_anchor[name] = here

    def battle_stand(self, name):
        """Где игрок стоит в идущем бою. Возвращает (battle, units, me, отказ словами).

        Одна проверка на все боевые команды (/attack, /cast, /disengage): «бой идёт»,
        «поле готово», «я на карте». Три команды с тремя копиями этих проверок разошлись
        бы формулировками, а игрок обязан получать один и тот же ответ на один и тот же
        вопрос.

        Отказ возвращается ТЕКСТОМ, а не отправляется: команда сама решает, слать его
        ошибкой или проглотить (заклинание на себя вне боя законно).
        """
        battle = self.state.get("battle") or {}
        units = battle.get("units") or {}
        if not (battle.get("active") and battle.get("ready")):
            return battle, units, None, "Бой не идёт."
        me = units.get(name)
        if not isinstance(me, dict):
            return battle, units, None, "Тебя нет на поле боя."
        return battle, units, me, ""

    async def disengage_cmd(self, writer, name, argument=""):
        """/disengage — Отход. Действие раунда: движение больше не провоцирует атак.

        Это ответ на кайтинг ПО ПРАВИЛАМ, а не запретом (в 5e движение законно разрывать
        вокруг действия, и запрещать это неверно). Хочешь уйти от врага безнаказанно —
        трать на это действие и не бей в этом раунде. Хочешь ударить и убежать — получишь
        провоцированную атаку в спину.

        Отход не даёт ни лишних шагов, ни скорости: он снимает ровно реакции противников.
        """
        player = self.state["players"].get(name)
        if player is None:
            await self.send(writer, {"type": "error", "message": "Тебя нет в списке игроков."})
            return
        if blocks_actions(player):
            await self.send(writer, {"type": "error",
                                     "message": f"{name} парализован и не может действовать."})
            return
        _battle, _units, me, refusal = self.battle_stand(name)
        if refusal:
            await self.send(writer, {"type": "error",
                                     "message": refusal.replace(
                                         "Бой не идёт.",
                                         "Бой не идёт — отходить не от кого.")})
            return
        if not self.can_spend_action(name):
            await self.send(writer, {"type": "error", "message": self.action_refusal(name)})
            return
        self.spend_action(name, "отход")
        self.disengaged.add(name)
        left = self.movement_left(name)
        speed = (me.get("speed") or BATTLE_DEFAULT_SPEED)
        left = speed if left is None else left
        await self.system(f"{name} отходит: до конца раунда его перемещение не вызывает "
                          f"ответных атак (осталось шагов: {left}).")
        self.remember_mechanics(f"{name} совершил Отход: он разрывает дистанцию "
                                f"осторожно, не подставляясь, и ответных ударов по нему "
                                f"не будет. Опиши осторожный отход, а не бегство.")
        self.log_battle(f"{name}: отход (движение без ответных атак).")
        save_state(self.state)
        await self.send_state()

    def provoked_attacks(self, origins=None, disengaged=None, used=None):
        """Кто у кого спровоцировал атаку своим движением. Возвращает список пар.

        Правило (5e, Opportunity Attack, упрощённое до пары «где стоял → где стоит»):
        если существо ПОКИНУЛО зону досягаемости ближнего боя противника, тот вправе
        ударить в ответ. Один раз за раунд на каждого — это реакция, и она общая с Щитом.

        origins / disengaged / used — данные ЗАКАНЧИВАЮЩЕГОСЯ раунда. По умолчанию берутся
        текущие счётчики сервера, и так их читают команды и тесты. Но `resolve_round`
        передаёт СНИМОК, и это не украшение, а исправление дыры (этап 26): счётчики раунда
        обнуляются в начале разрешения, чтобы игроки могли заявляться на новый раунд, пока
        генерируется проза, — то есть к моменту расчёта реакций `round_origin` был уже
        пуст. Провокация за уход игрока не срабатывала ВООБЩЕ НИКОГДА, и живая партия
        увидела ровно это: «когда я отбегал от них, я должен был получить атаку по реакции,
        но я смог убежать».

        Путь между двумя клетками НЕ разбирается, и это осознанное упрощение. Разбирать
        его нельзя по устройству игры: игрок примеряет клетки сколько угодно раз
        (move_anchor), то есть «путь» — это не то, что он прошёл, а то, что он щёлкал.
        Пара «клетка начала раунда → клетка конца» проверяема и объяснима: был рядом,
        стал далеко — получил в спину.

        Провокация СИММЕТРИЧНА: игрок бьёт врага, которого тактик уводит из-под меча,
        точно так же, как враг бьёт уходящего игрока. Иначе умный противник получил бы
        право безнаказанно кайтить отряд — тот самый дефект, только с другой стороны.

        Дальнобойные не провоцируют: в 5e ответный удар — это удар ближнего боя. Стрелок,
        стоящий в десяти клетках, не «достаёт» уходящего.

        ПОЗИЦИЯ НАБЛЮДАТЕЛЯ берётся на МОМЕНТ ЧУЖОГО ШАГА, а не на конец раунда (этап 26).
        Внутри раунда игроки двигаются раньше врагов, поэтому:
          — игрок уходит → враг ещё стоит там, где стоял в начале раунда (enemy_before);
          — враг уходит → игрок уже стоит там, где закончил своё перемещение (текущая клетка).
        Иначе погоня отменяла бы удар, который враг заработал в тот миг, когда цель
        открылась: тактик ведёт врага следом, `now_close` снова становится истинным, и
        провокация исчезает.
        """
        battle = self.state.get("battle") or {}
        if not (battle.get("active") and battle.get("ready")):
            return []
        origins = self.round_origin if origins is None else origins
        disengaged = self.disengaged if disengaged is None else disengaged
        used = self.reaction_used if used is None else used
        units = battle.get("units") or {}
        players = self.state.get("players") or {}
        pairs = []
        # Кто откуда ушёл: игроки — от позиции начала раунда, враги — от позиции до
        # своего хода. Оба источника пишутся там, где движение применяется.
        movers = {}
        for mover, origin in origins.items():
            if mover in units and isinstance(origin, list):
                movers[mover] = origin
        for mover, origin in self.enemy_before.items():
            if mover in units and isinstance(origin, list):
                movers[mover] = origin
        for mover, origin in movers.items():
            unit = units.get(mover)
            if not isinstance(unit, dict):
                continue
            here = list((unit.get("pos") or [])[:2])
            if not here or here == list(origin[:2]):
                continue  # не двигался — провоцировать нечем
            if mover in disengaged:
                continue  # Отход: движение не вызывает ответных атак
            mover_is_player = bool(unit.get("is_player"))
            for watcher_name, watcher in units.items():
                if watcher_name == mover:
                    continue
                if bool(watcher.get("is_player")) == mover_is_player:
                    continue  # свои друг друга не провоцируют
                if watcher.get("is_player"):
                    card = players.get(watcher_name)
                    if not isinstance(card, dict) or not can_act(card) \
                            or not can_opportunity_attack(card):
                        continue  # лежащий не бьёт в ответ
                elif not is_enemy_unit(watcher) or not can_opportunity_attack(watcher):
                    continue  # у врага нет боевых чисел — бить ему нечем
                if watcher_name in used:
                    continue  # реакция за раунд одна, и она общая с Щитом
                # Где стоял наблюдатель, когда мимо него проходили. Для врага это клетка
                # ДО его собственного хода: игрок ушёл раньше, чем тактик повёл погоню,
                # и удар в спину заработан именно тогда. Для игрока — текущая клетка: он
                # своё перемещение уже сделал, враг двигается после него.
                if mover_is_player:
                    watch_pos = self.enemy_before.get(watcher_name) \
                        or watcher.get("pos")
                else:
                    watch_pos = watcher.get("pos")
                # Был в зоне ближнего боя и вышел из неё. Обе проверки по МЕЛЬКОМУ
                # радиусу: провоцирует уход из-под меча, а не выход из зоны обстрела.
                was_close, _r1 = can_reach_cell(battle, watch_pos, origin,
                                                rules.MELEE_REACH)
                now_close, _r2 = can_reach_cell(battle, watch_pos, here,
                                                rules.MELEE_REACH)
                if was_close and not now_close:
                    pairs.append((watcher_name, mover))
                    used[watcher_name] = mover
        return pairs

    async def resolve_reactions(self, origins=None, disengaged=None, used=None):
        """Проводит провоцированные атаки за обе стороны. Возвращает список исходов.

        Вызывается ОДИН раз за раунд, в разрешении, после ходов врагов: только к этому
        моменту известны конечные позиции всех, а значит и то, кто откуда ушёл.

        Считать реакцию на клик нельзя: примерка клеток бесплатна и повторяема, и
        ответный удар прилетал бы за каждое нажатие мыши.

        origins / disengaged / used — снимок счётчиков заканчивающегося раунда; см.
        provoked_attacks. Обнулённые счётчики нового раунда сюда передавать нельзя:
        провокация тогда не находится вовсе.
        """
        pairs = self.provoked_attacks(origins, disengaged, used)
        if not pairs:
            return []
        battle = self.state.get("battle") or {}
        units = battle.get("units") or {}
        players = self.state.get("players") or {}
        done = []
        for watcher_name, mover in pairs:
            watcher = units.get(watcher_name)
            target = units.get(mover)
            if not isinstance(watcher, dict) or not isinstance(target, dict):
                continue
            await self.system(f"{mover} выходит из-под удара {watcher_name} — "
                              f"провоцированная атака (реакция).")
            # Сам ПОВОД уходит в промпт и в журнал отдельной строкой, а не только исход.
            # Иначе рассказчик видит «Гоблин попал по Аня» и описывает это как обычный
            # замах, тогда как случилось другое: она открылась, разрывая дистанцию.
            # Причина удара — половина его смысла в тексте.
            self.remember_mechanics(f"{mover} разорвал дистанцию и открылся: "
                                    f"{watcher_name} бьёт вслед уходящему "
                                    f"(провоцированная атака, реакция).")
            self.log_battle(f"{watcher_name}: удар вслед уходящему {mover}.")
            if watcher.get("is_player"):
                card = players.get(watcher_name)
                if not isinstance(card, dict):
                    continue
                # Игрок бьёт уходящего врага тем же путём, что и по своей заявке:
                # deal_attack объявляет, применяет урон и кладёт факт в промпт.
                await self.deal_attack(card, watcher_name, mover, target, False)
                done.append((watcher_name, mover))
                continue
            card = players.get(mover)
            if not isinstance(card, dict):
                continue
            result = resolve_attack(watcher, card, ranged=False,
                                    distance=rules.MELEE_REACH)
            attack = result["attack"]
            head = (f"{watcher_name}, удар в спину по {mover}: "
                    f"d20={attack['roll']}{attack['modifier']:+d} = {attack['total']} "
                    f"против КД {attack['dc']}")
            if not result["ok"]:
                await self.system(head + " — промах.")
                self.remember_mechanics(f"{watcher_name} ударил вслед уходящему {mover} "
                                        f"и промахнулся — опиши промах, раны у {mover} нет.")
                self.log_battle(f"{watcher_name}: удар вслед по {mover} — промах.")
                done.append((watcher_name, mover))
                continue
            crit = " — КРИТ!" if result["critical"] else ""
            await self.system(f"{head}{crit} — попадание.")
            await self.hurt_player(mover, result["damage"], watcher_name)
            self.log_battle(f"{watcher_name}: удар вслед по {mover} — "
                            f"{result['damage']} урона.")
            done.append((watcher_name, mover))
        if done:
            save_state(self.state)
        return done
