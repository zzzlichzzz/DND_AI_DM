try:
    from ..state import (GOLD, add_stock, apply_items, clean_money, clean_place,
                         grant_gold, money_line, save_state, take_stock)
except ImportError:
    from state import (GOLD, add_stock, apply_items, clean_money, clean_place,
                       grant_gold, money_line, save_state, take_stock)


class DebugMixin:
    # Витрина дебаг-лавки: восемь позиций разного порядка цен (решение пользователя).
    # От факела за медяк до зелья за 50 зм — так на полке сразу видны все три состояния
    # квадрата: по карману, не по карману и кончилось. Последняя позиция намеренно
    # с нулём: пустую полку иначе пришлось бы получать покупкой.
    DEBUG_SHOP_STOCK = (("факел", 3), ("шест", 2), ("фляга масла", 4), ("мех для воды", 2),
                        ("лом", 1), ("зеркальце", 1), ("зелье лечения", 2),
                        ("крюк-кошка", 0))
    # Сколько денег выдать. 50 зм = 5000 медяков: хватит на всё дешёвое и ровно на одно
    # зелье, то есть после покупки зелья остальное станет серым — видно оба состояния.
    DEBUG_PURSE = 50 * GOLD
    # Что положить в сумку для проверки продажи: одна дорогая вещь и одна дешёвая.
    DEBUG_BAG = ("воровские инструменты", "верёвка")
    DEBUG_PLACE = "Эль, рыночная площадь"
    # Имя торговца НЕ «Борис»: так зовут одного из игроков в примерах, и строка «Борис
    # купил у Борис» в журнале читается как ошибка. Дебаг должен быть однозначным.
    DEBUG_TRADER = "Гарен"

    def debug_report(self):
        """Список дебаг-сценариев, по одному на строку.

        Собирается ИЗ ТАБЛИЦЫ DEBUG_SCENARIOS, а не пишется рядом руками: иначе список
        и обработчик разъехались бы ровно так же, как разъезжались справка и диспетчер
        до COMMAND_META (этап 15).
        """
        lines = ["Дебаг-сценарии (только хост, мир меняется сразу):"]
        for keyword, (_handler, about) in sorted(self.DEBUG_SCENARIOS.items()):
            lines.append(f"  /debug {keyword} — {about}")
        lines.append("Всё остальное живёт обычными командами: /shop витрина, "
                     "/buy и /sell сделки, /traders знакомые лавки, /inv сумка.")
        return "\n".join(lines)

    async def debug_cmd(self, writer, name, argument):
        """/debug [СЦЕНАРИЙ] — список дебаг-сценариев или запуск одного из них."""
        keyword = " ".join(argument.split()).lower()
        if not keyword:
            await self.send(writer, {"type": "system", "message": self.debug_report()})
            return
        entry = self.DEBUG_SCENARIOS.get(keyword)
        if entry is None:
            known = ", ".join(sorted(self.DEBUG_SCENARIOS))
            await self.send(writer, {"type": "error",
                                     "message": f"Не знаю сценарий «{keyword}». "
                                                f"Есть: {known}. Список: /debug."})
            return
        if name != self.state.get("host"):
            await self.send(writer, {"type": "error",
                                     "message": "Дебаг-сценарии меняют мир, поэтому "
                                                "доступны только хосту. Список — /debug."})
            return
        await entry[0](self, writer, name)

    async def debug_shop(self, writer, name):
        """Ставит отряд к торговцу: место, лавка с товаром, деньги и вещи на продажу.

        Ставится ЧЕРЕЗ ТЕ ЖЕ единственные пути, что в игре (add_stock, grant_gold,
        apply_items), а не записью в состояние. Иначе дебаг показывал бы состояние,
        которого игра создать не может, — и проверял бы не игру, а сам себя.
        """
        self.state["place"] = clean_place(self.DEBUG_PLACE)
        # Лавка заводится ТЕМ ЖЕ путём, что в игре (open_trader → add_stock), а не записью
        # в состояние. Иначе дебаг показывал бы состояние, которого игра создать не может,
        # то есть проверял бы не игру, а сам себя.
        #
        # Ремесло не называется намеренно: витрина дебага перечислена руками (восемь
        # позиций разного порядка цен), и полка лавочника поверх неё сделала бы картинку
        # случайной. Персона задана — по ней видно, что характер лавки доезжает до промпта.
        record, _laid, _created, _added, _skipped = self.open_trader(
            self.DEBUG_TRADER, goods=[f"{goods} {count}" for goods, count
                                      in self.DEBUG_SHOP_STOCK if count],
            persona="щурится и считает медяки")
        for goods, count in self.DEBUG_SHOP_STOCK:
            if not count:
                # Позиция «кончилось»: положить и снять, а не записать нулём руками.
                # Полка с нулём — это след торговли (см. take_stock), и получаться она
                # должна тем же способом, что в игре.
                add_stock(record, goods, 1)
                take_stock(record, goods, 1)
        # Деньги и вещи получают ВСЕ игроки, а не только хост. Игра многопользовательская,
        # и главное, что нужно проверять в лавке руками, — это как покупка одного видна
        # остальным: купил последнее зелье — у соседа полка опустела в тот же миг. С одним
        # платёжеспособным игроком такую проверку не сделать вовсе.
        for player in self.state["players"].values():
            if not isinstance(player, dict):
                continue
            grant_gold(player, max(0, self.DEBUG_PURSE - clean_money(player.get("gold"))))
            player["inventory"], _changes = apply_items(
                player["inventory"], [{"add": True, "item": goods}
                                      for goods in self.DEBUG_BAG])
        # Тип сцены — торговля: надстройка промпта и без модели ставится честно, а игрок
        # видит бейдж «раунд N · торговля», то есть ровно ту сцену, что в игре.
        self.state["scene_type"] = "торговля"
        save_state(self.state)
        await self.system(f"[дебаг] {name} открыл лавку {self.DEBUG_TRADER}а "
                          f"в «{self.state['place']}»: "
                          f"{len(self.DEBUG_SHOP_STOCK)} позиций на полках, "
                          f"у каждого игрока в кошеле {money_line(self.DEBUG_PURSE)}. "
                          f"Витрина — на сцене, продажа — из инвентаря.")
        await self.send_state()

    # Таблица сценариев: слово → (обработчик, описание для /debug). Единственный
    # источник и для списка, и для запуска — как COMMAND_META для команд.
    DEBUG_SCENARIOS = {
        "shop": (debug_shop, "попасть сразу к торговцу: лавка с товаром, деньги и "
                             "вещи на продажу"),
    }
