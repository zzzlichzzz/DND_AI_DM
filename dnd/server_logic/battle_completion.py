try:
    from ..state import (apply_items, battle_over, can_act, clean_fallen, creature_xp,
                          default_battle, enemy_units, grant_experience, grant_gold,
                          money_line, roll_loot, save_state,
                         split_gold, split_loot)
    from .contract import EMPTY_LOOT_FACT
except ImportError:
    from state import (apply_items, battle_over, can_act, clean_fallen, creature_xp,
                        default_battle, enemy_units, grant_experience, grant_gold,
                        money_line, roll_loot, save_state,
                       split_gold, split_loot)
    from server_logic.contract import EMPTY_LOOT_FACT

try:
    import diag
except ImportError:
    class _NoDiag:
        info = staticmethod(lambda *a: None)
    diag = _NoDiag()


class BattleCompletionMixin:
    def note_battle_foes(self):
        """Запоминает, что на поле стояли противники. Возвращает признак.

        Нужно концу боя по факту: «врагов не осталось» кончает бой только тогда, когда
        они там были. Признак ставится по ходу игры, а не выводится в момент проверки, —
        к этому моменту последний противник уже снят с поля, и отличить «всех перебили»
        от «не расставили ни одного» было бы нечем.

        Зовётся из send_state, потому что рассылка идёт после КАЖДОГО изменения поля
        (постройка карты, /enemy, /battle start): один вызов в общем месте надёжнее
        пяти на местах, из которых одно однажды забудется.
        """
        if enemy_units(self.state.get("battle") or {}):
            self.battle_had_foes = True
        return self.battle_had_foes

    def battle_finished(self):
        """Кончился ли бой по факту: поле построено, живых врагов нет, а они были.

        Решение о конце боя переезжает сюда из метки ТИП рассказчика (этап 20, шаг 4).
        Раньше бой заканчивала МОДЕЛЬ, и это ломалось в обе стороны: она писала
        «ТИП: покой» при трёх живых гоблинах — бой обрывался посреди схватки; или не
        писала его после гибели последнего врага — игроки оставались на боевой карте
        и платили за боевой промпт, пока хост не вмешается через /battle end.

        Факт же проверяется однозначно: убитый враг снимается с поля тем же вызовом,
        который свёл его здоровье к нулю (apply_unit_hp), поэтому пустое от врагов
        готовое поле И ЕСТЬ конец боя.
        """
        return bool(self.battle_had_foes and battle_over(self.state.get("battle") or {}))

    async def close_if_won(self, round_number):
        """Закрывает бой, если живых противников не осталось. Возвращает, закрылся ли.

        Отдельным методом, потому что зовётся из разрешения раунда ДВА раза: после ударов
        противников и после провоцированных атак. Последний враг может пасть в любой из
        этих моментов, и проверять надо оба — иначе комментатор напишет боевую сцену без
        боя, а промпт продолжит стоить как боевой. Второй вызов ничего не делает, если
        первый уже закрыл бой (battle_had_foes сброшен).
        """
        if not self.battle_finished():
            return False
        # Добыча считается ДО close_battle: он стирает список павших вместе с остальным
        # состоянием одного боя. И до объявления победы — рассказчик должен получить оба
        # факта разом, иначе он опишет победу в одном раунде, а находку в следующем.
        xp = await self.award_xp()
        loot = await self.award_loot()
        calmed = self.close_battle()
        save_state(self.state)
        diag.info(f"бой окончен по факту в раунде {round_number}: "
                  f"живых противников на поле нет")
        # Факт уходит в промпт: рассказчик обязан описать победу, а не продолжать
        # схватку по инерции. Без этой строки он видел бы только последний удар.
        self.remember_mechanics("Противников на поле больше нет — бой закончен. "
                                "Опиши, чем кончилась схватка и что видят герои "
                                "теперь, и не вводи новых врагов.")
        # Добыча — ОТДЕЛЬНАЯ строка, а не хвост победной. clean_mechanics режет каждую
        # запись по MECHANICS_CHARS, и склеенная строка теряла бы конец: у четверых
        # игроков перечень находок в один предел не влезает, а обрезка съела бы именно
        # его. Обе строки едут в ОДНОМ промпте, так что рассказчик видит их разом.
        if loot:
            self.remember_mechanics(loot)
        if xp:
            self.remember_mechanics(xp)
        await self.system("Противников на поле не осталось: бой окончен."
                          + (f" Тип сцены: {calmed}." if calmed else ""))
        return True

    async def award_xp(self):
        """Делит XP павших поровну между участниками победившего отряда."""
        battle = self.state.get("battle") or {}
        fallen = clean_fallen(battle.get("fallen"))
        participants = [name for name, unit in (battle.get("units") or {}).items()
                        if isinstance(unit, dict) and unit.get("is_player")
                        and name in (self.state.get("players") or {})]
        total = sum(creature_xp(entry.get("name"), entry.get("source"))
                    for entry in fallen)
        if not participants or total <= 0:
            return ""
        base, extra = divmod(total, len(participants))
        awards = {}
        levels = []
        for index, name in enumerate(participants):
            amount = base + (1 if index < extra else 0)
            result = grant_experience(self.state["players"][name], amount)
            awards[name] = result["added"]
            if result["levels_gained"]:
                levels.append(f"{name} достигает {result['level']}-го уровня")
        save_state(self.state)
        phrase = ", ".join(f"{name} +{amount}" for name, amount in awards.items())
        await self.system("Опыт за победу: " + phrase + "."
                          + ((" " + "; ".join(levels) + ".") if levels else ""))
        await self.send_state()
        return "Опыт за побеждённых начислен кодом: " + phrase + "."

    async def award_loot(self):
        """Добыча с павших этого боя. Возвращает готовый факт для рассказчика или "".

        Порядок «модель предлагает — код решает» здесь вырожден: модель не предлагает
        вовсе, она ОПИСЫВАЕТ посчитанное. Ровно как с уроном, и по той же причине —
        иначе находка случалась бы там, где интереснее сюжету.

        Предметы идут ЕДИНСТВЕННЫМ путём (apply_items), монеты — единственным путём
        (grant_gold). Делятся по одному предмету на игрока В СОЗНАНИИ: лежачий не шарит
        по карманам, и мешка отряда в схеме нет (этап 22 свёл предметы в одно хранилище,
        и заводить второе ради добычи значило бы отменять то решение).

        Отказ по сумке не выбрасывает вещь сразу: она предлагается остальным. Полная
        сумка одного рядом с пустой сумкой другого — не причина терять находку, а
        причина отдать её тому, кому есть куда положить. Что не взял НИКТО, остаётся
        на телах и называется в факте: молча переполнять предел нельзя, а молча терять
        вещь — тем более.
        """
        battle = self.state.get("battle") or {}
        fallen = clean_fallen(battle.get("fallen"))
        if not fallen:
            return ""
        haul = roll_loot(fallen)
        # Получатели — те, кто стоял на карте и в сознании. Порядок фигурок, а не порядок
        # словаря игроков: «первый» в делении золота должен значить что-то игровое.
        takers = [unit_name for unit_name, unit in (battle.get("units") or {}).items()
                  if isinstance(unit, dict) and unit.get("is_player")
                  and can_act(self.state["players"].get(unit_name) or {})]
        if not takers:
            # Все лежат: добыча не пропадает, но и не появляется в сумках сама. Это
            # честнее, чем вложить меч в руку человеку без сознания.
            if haul["items"] or haul["gold"]:
                return ("На телах есть чем поживиться, но все герои без сознания — "
                        "добыча осталась лежать.")
            return EMPTY_LOOT_FACT
        got = {}
        left = []
        # Снятое с тела помечается порченым (этап 25, шаг 3): такая вещь стоит вчетверо
        # меньше книжной цены. Список названий из roll_loot расходуется по одному —
        # если тот же факел пришёл и из кармана, и с пояса, порченым ляжет ровно один.
        # Счётчиком, а не признаком у каждой вещи: делению добычи (split_loot) про порчу
        # знать незачем, оно делит названия.
        spoiled = list(haul.get("damaged") or [])

        def hand(taker, item, damaged):
            """Пробует отдать вещь одному игроку. Возвращает название, если легла."""
            player = self.state["players"].get(taker)
            if not isinstance(player, dict):
                return ""
            player["inventory"], changes = apply_items(
                player["inventory"], [{"add": True, "item": item, "damaged": damaged}])
            done = [change for change in changes if change["ok"]]
            return done[0]["item"] if done else ""

        for taker, items in split_loot(haul["items"], takers).items():
            for item in items:
                # Свой ход первым, остальные — по кругу от него: правило деления
                # остаётся «по одному каждому», а отказ не превращается в потерю.
                order = [taker] + [other for other in takers if other != taker]
                damaged = item in spoiled
                for candidate in order:
                    placed = hand(candidate, item, damaged)
                    if placed:
                        got.setdefault(candidate, []).append(placed)
                        # Порча списывается только когда вещь ЛЕГЛА: иначе трофей, не
                        # влезший ни в одну сумку, съел бы пометку у следующего такого же.
                        if damaged:
                            spoiled.remove(item)
                        break
                else:
                    left.append(item)
        coins = split_gold(haul["gold"], takers)
        for taker, amount in coins.items():
            grant_gold(self.state["players"].get(taker) or {}, amount)
        if not got and not coins and not left:
            # ПУСТАЯ ДОБЫЧА — ТОЖЕ ФАКТ (этап 34). Раньше здесь стояло `return ""`, то
            # есть рассказчик не получал о добыче ничего, и пустоту он заполнял сам.
            # Живая партия, жалоба дословно: «игрокам так и хочется чтото найти, а
            # нейросеть подыгрывает, по итогу игрок ничего не получает и игроку не
            # приятно». В журнале это видно построчно: проза выдала железный кинжал,
            # горсть серебра, костяной амулет и силовой кристалл — в сумках не появилось
            # НИ ОДНОЙ из этих вещей, потому что зверь и конструкт не дают ничего, а
            # роняет добычу только код.
            #
            # Молчание кода тут хуже отказа: модель не различает «нечего» и «мне не
            # сказали», а придумать находку ей проще, чем описать пустые карманы.
            diag.info(f"добыча: павших {len(fallen)}, не выпало ничего")
            return EMPTY_LOOT_FACT
        save_state(self.state)
        await self.announce_items([{"name": taker, "add": True, "items": items,
                                    "actor": "", "source": "loot"}
                                   for taker, items in got.items()])
        if coins:
            # Названо money_line, а не числом медяков: медь — деталь хранения, и «+50»
            # в объявлении читалось бы как пятьдесят монет вместо пяти серебряных
            # (этап 25, шаг 2 — поймано живым замером). Кошелёк в карточке печатается
            # тем же money_line, и расхождение бросалось бы в глаза сразу.
            await self.system("Монеты с павших: "
                              + ", ".join(f"{taker} +{money_line(amount)}"
                                          for taker, amount in coins.items()) + ".")
        await self.send_state()
        # Факт рассказчику: перечислением, чтобы он описал ИМЕННО это. Запрет стоит
        # первым, до имён: clean_mechanics режет хвост, и терять он должен название
        # предмета, а не правило (тот же порядок, что в факте о площади).
        parts = []
        if got:
            parts.append("; ".join(f"{taker}: {', '.join(items)}"
                                   for taker, items in got.items()))
        if coins:
            # Тоже словами игрока, а не медяками: рассказчик перепишет число в прозу как
            # есть, и «нашли пятьдесят монет» вместо «пять серебряных» — это тот же
            # лудонарративный разрыв, что лечился в уроне, только в кошельке.
            parts.append(f"монеты: {money_line(sum(coins.values()))}")
        if left:
            parts.append(f"осталось лежать на телах: {', '.join(left)}")
        if not parts:
            return EMPTY_LOOT_FACT
        diag.info("добыча: " + "; ".join(parts))
        return ("На телах нашли ровно это, НЕ добавляй других находок: "
                + ". ".join(parts) + ".")

    def close_battle(self):
        """Снимает бой: карта уходит с экрана, инициатива стирается, сцена мирная.

        Возвращает новый тип сцены, если он сменился, иначе пустую строку — объявление
        делает вызывающий, потому что объявления уходят игрокам вне блокировки.

        Тип сцены сбрасывается в «покой» ЗДЕСЬ, а не отдельной строкой на каждом вызове:
        иначе оставался бы тип «бой» при неактивной карте, и промпт следующего раунда
        просил бы построить поле для боя, которого нет (addon_for смотрит на battle.ready).

        Счётчики боя обнуляются тем же движением, что и в начале схватки: карта, попытки
        построения и намерения противников — состояние ОДНОГО боя.
        """
        battle = self.state.setdefault("battle", default_battle())
        battle["active"] = False
        battle["ready"] = False
        # Инициатива живёт ровно один бой: следующая схватка кидает свою. Иначе прошлый
        # бросок молча решал бы порядок в новом бою.
        battle["initiative"] = {}
        # Павшие — память ОБ ЭТОМ бое, как и журнал: добыча за них уже выдана (award_loot
        # зовётся до close_battle), и уносить список в следующую схватку значило бы
        # выдать её второй раз.
        battle["fallen"] = []
        self.battle_had_foes = False
        self.map_attempts = 0
        self.enemy_intents.clear()
        # Счётчики раунда, привязанные к полю: реакции, отходы и позиции для
        # провоцированных атак. Без боя они бессмысленны, и оставлять их значило бы
        # унести в следующую схватку израсходованную реакцию.
        self.reaction_used.clear()
        self.acted_this_round.clear()
        self.action_surge_active.clear()
        self.bonus_used.clear()
        self.disengaged.clear()
        self.enemy_before.clear()
        self.round_origin.clear()
        self.move_left.clear()
        if self.state.get("scene_type") == "бой":
            self.state["scene_type"] = "покой"
            return "покой"
        return ""
