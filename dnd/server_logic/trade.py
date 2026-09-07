try:
    from ..state import (INVENTORY_LIMIT, ITEM_DUPLICATE, ITEM_FULL, ITEM_MISSING,
                         ITEM_TOO_MANY, TRADERS_LIMIT, TRADER_COUNT_MAX, TRADES,
                         TRADE_BAG_FULL, TRADE_NOT_BUYING, TRADE_NO_ITEM,
                         TRADE_NO_MONEY, TRADE_NO_TRADER, TRADE_OUT_OF_STOCK,
                         add_stock, apply_items, clean_inventory, clean_stock,
                         clean_trader, clean_traders, find_trader, grant_gold, item_info,
                         match_inventory, merge_knowledge, money_line, place_city,
                         place_spot, restock_trader, save_state, sell_price, spend_gold,
                         stock_line, stock_trade, take_stock, trade_named, trader_key,
                         trader_price, traders_in)
except ImportError:
    from state import (INVENTORY_LIMIT, ITEM_DUPLICATE, ITEM_FULL, ITEM_MISSING,
                       ITEM_TOO_MANY, TRADERS_LIMIT, TRADER_COUNT_MAX, TRADES,
                       TRADE_BAG_FULL, TRADE_NOT_BUYING, TRADE_NO_ITEM,
                       TRADE_NO_MONEY, TRADE_NO_TRADER, TRADE_OUT_OF_STOCK,
                       add_stock, apply_items, clean_inventory, clean_stock,
                       clean_trader, clean_traders, find_trader, grant_gold, item_info,
                       match_inventory, merge_knowledge, money_line, place_city,
                       place_spot, restock_trader, save_state, sell_price, spend_gold,
                       stock_line, stock_trade, take_stock, trade_named, trader_key,
                       trader_price, traders_in)

try:
    import diag
except ImportError:
    class _NoDiag:
        info = warn = staticmethod(lambda *a: None)
    diag = _NoDiag()


class TradeMixin:
    def trader_here(self, argument=""):
        """Торговец в текущем месте. Возвращает (запись, остаток аргумента).

        Имя торговца ищется в НАЧАЛЕ аргумента, и только если в месте их несколько:
        в лавке с одним торговцем игрок пишет «/buy зелье», и требовать имя там, где
        выбора нет, значило бы наказывать за очевидное. Разбор идёт «самое длинное
        совпадение имени», как у заклинаний в match_spell, — иначе «Борис Кузнец»
        распался бы на имя «Борис» и товар «Кузнец».

        Когда лавок в месте несколько, а имя не названо, спор решает state["trader_now"] —
        лавка из блока ТОРГОВЕЦ этой сцены (этап 34). Единственная точка, через которую
        она попадает в поиск: и витрина, и /shop, и обе сделки ходят сюда.
        """
        traders = self.state.get("traders") or {}
        place = self.state.get("place") or ""
        current = self.state.get("trader_now") or ""
        words = argument.split()
        # Пробуем откусить имя: сначала два слова, потом одно. Больше двух слов в имени
        # торговца не бывает по пределу TRADER_NAME_CHARS и по здравому смыслу.
        for size in (2, 1):
            if len(words) <= size:
                continue
            found = find_trader(traders, place, " ".join(words[:size]))
            if found is not None:
                return found, " ".join(words[size:])
        return find_trader(traders, place, current=current), argument

    def trade_refusal(self, code, **fields):
        """Фраза отказа сделки по коду. Коды живут в state, формулировки здесь — как
        у предметов и здоровья."""
        if code == TRADE_NO_TRADER:
            here = traders_in(self.state.get("traders") or {},
                              place_city(self.state.get("place")))
            if not here:
                # Формулировка честная (этап 26). Раньше здесь стояло «приведите отряд
                # к торговцу в сцене, и он запомнится сам» — и это было неправдой: сам
                # он не запоминался, лавку заводил только хост командой. Теперь путь
                # действительно есть, но зависит он от рассказчика: лавка появляется,
                # когда тот объявит её блоком ТОРГОВЕЦ. Игроку поэтому называются оба
                # пути, а не тот, которого он не контролирует.
                return ("Торговца здесь нет. Скажите рассказчику, что идёте в лавку: "
                        "как он приведёт вас к торговцу, витрина откроется сама. "
                        "Хост может открыть её сразу: /trader ИМЯ РЕМЕСЛО.")
            names = ", ".join(f"{record['name']}"
                              + (f" ({record['place']})" if record.get("place") else "")
                              for record in here)
            return f"Кто именно? Здесь торгуют: {names}. Назови имя: /buy ИМЯ ПРЕДМЕТ."
        if code == TRADE_NO_ITEM:
            return (f"«{fields.get('item')}» у {fields.get('trader')} не найти. "
                    f"Что на витрине — покажет /shop.")
        if code == TRADE_OUT_OF_STOCK:
            return f"«{fields.get('item')}» у {fields.get('trader')} кончился."
        if code == TRADE_NO_MONEY:
            return (f"Не хватает {money_line(fields.get('short') or 0)}: "
                    f"«{fields.get('item')}» стоит {money_line(fields.get('price') or 0)}, "
                    f"а при тебе {money_line(fields.get('have') or 0)}.")
        if code == TRADE_BAG_FULL:
            return (f"Сумка полна: {INVENTORY_LIMIT} предметов. Деньги не тронуты — "
                    f"сначала /drop лишнее.")
        if code == TRADE_NOT_BUYING:
            return (f"«{fields.get('item')}» никто не выкупит: у этой вещи нет книжной "
                    f"цены. Такое можно только /drop.")
        return f"Сделка не вышла ({code})."

    def shop_report(self, name):
        """Витрина словами. Одна на /shop и на подсказки в отказах."""
        player = self.state["players"].get(name)
        purse = money_line((player or {}).get("gold"))
        record, _rest = self.trader_here()
        if record is None:
            return self.trade_refusal(TRADE_NO_TRADER)
        stock = clean_stock(record.get("stock"))
        where = f", {record['place']}" if record.get("place") else ""
        head = f"{record['name']} ({record['city']}{where}). При тебе {purse}."
        if record.get("persona"):
            head += f" {record['persona']}."
        if not stock:
            return head + "\nПолки пусты — сегодня торговать нечем."
        lines = [head, "На витрине:"]
        for line in stock:
            price = trader_price(record, line["name"])
            info = item_info(line["name"]) or {}
            left = "кончился" if not line["count"] else f"{line['count']} шт"
            lines.append(f"  {line['name']} — {money_line(price or 0)}, {left}. "
                         f"{info.get('description') or ''}".rstrip())
        lines.append("Купить: /buy ПРЕДМЕТ. Продать своё: /sell ПРЕДМЕТ "
                     f"(выкуп — половина книжной цены).")
        return "\n".join(lines)

    async def visit_trader(self, record):
        """Отмечает визит и завозит товар, если лавка достаточно долго ждала.

        Зовётся из обеих сделок, а не из показа витрины: «визит» — это сделка (решение
        пользователя), и разглядывание полок ничего не меняет. Иначе игрок открывал бы
        /shop раз в пять раундов и получал завоз бесплатно.

        Завоз объявляется вслух, потому что это ИЗМЕНЕНИЕ МИРА между посещениями: без
        строки в журнале «зелье снова появилось» выглядело бы как сбой памяти лавки.
        """
        brought = restock_trader(record, self.state.get("round") or 0)
        if brought:
            await self.system(f"{record['name']} успел пополнить запасы: "
                              f"{', '.join(brought)}.")
        return brought

    async def buy_item(self, writer, name, argument):
        """/buy [ИМЯ] ПРЕДМЕТ — купить у торговца в этом месте.

        Порядок операций здесь ЕДИНСТВЕННО правильный и обратному не подлежит: сначала
        проверяется место в сумке, потом списываются деньги, потом снимается товар.
        Иначе игрок остался бы без денег и без предмета — та же ошибка, от которой
        pass_item проверяет полную сумку получателя ДО снятия у дающего.
        """
        player = self.state["players"].get(name)
        if player is None:
            await self.send(writer, {"type": "error",
                                     "message": "Тебя нет в списке игроков."})
            return
        record, rest = self.trader_here(" ".join(argument.split()))
        if record is None:
            await self.send(writer, {"type": "error",
                                     "message": self.trade_refusal(TRADE_NO_TRADER)})
            return
        item = " ".join(rest.split())
        if not item:
            await self.send(writer, {"type": "system", "message": self.shop_report(name)})
            return
        # Завоз ДО сделки: игрок должен покупать из того склада, который видит после
        # прихода, а не из вчерашнего. Если лавка ждала пять раундов, зелье появится
        # именно сейчас — и купить его можно тем же ходом.
        await self.visit_trader(record)
        line = stock_line(record, item)
        if line is None:
            await self.send(writer, {"type": "error",
                                     "message": self.trade_refusal(
                                         TRADE_NO_ITEM, item=item,
                                         trader=record["name"])})
            return
        if not line["count"]:
            await self.send(writer, {"type": "error",
                                     "message": self.trade_refusal(
                                         TRADE_OUT_OF_STOCK, item=line["name"],
                                         trader=record["name"])})
            return
        price = trader_price(record, line["name"]) or 0
        # Место в сумке проверяется ПОКУПКОЙ ВПУСТУЮ на копии: apply_items — единственный,
        # кто знает про заряды, пределы и дубликаты, и повторять его правила здесь значило
        # бы завести вторую реализацию, которая однажды разойдётся с первой.
        #
        # Копия, а не «применить и откатить»: откат означал бы, что сумка на миг менялась,
        # и любая ошибка между изменением и откатом оставила бы игрока с чужим предметом.
        _probe, changes = apply_items(list(player["inventory"]),
                                      [{"add": True, "item": line["name"]}])
        failed = [change for change in changes if not change["ok"]]
        if failed:
            code = TRADE_BAG_FULL if failed[0]["reason"] in (ITEM_FULL, ITEM_TOO_MANY,
                                                            ITEM_DUPLICATE) else TRADE_NO_ITEM
            await self.send(writer, {"type": "error",
                                     "message": self.item_refusal("тебя", failed[0])
                                     if code == TRADE_NO_ITEM
                                     else self.trade_refusal(TRADE_BAG_FULL)})
            return
        paid = spend_gold(player, price)
        if not paid["ok"]:
            await self.send(writer, {"type": "error",
                                     "message": self.trade_refusal(
                                         TRADE_NO_MONEY, item=line["name"], price=price,
                                         have=paid["left"], short=paid["short"])})
            return
        # Настоящее зачисление — тем же единственным путём, а не записью результата
        # проверки: структурный сторож (stage12) требует, чтобы сумка менялась только
        # вызовом apply_items, и обходить его присваиванием копии было бы ровно тем
        # сортом исключения, из-за которого правило перестаёт быть правилом.
        player["inventory"], _done = apply_items(
            player["inventory"], [{"add": True, "item": line["name"]}])
        take_stock(record, line["name"], 1)
        record["visited"] = self.state.get("round") or 0
        save_state(self.state)
        await self.announce_items([{"name": name, "add": True, "items": [line["name"]],
                                    "actor": record["name"], "source": "buy"}])
        await self.system(f"{name} купил «{line['name']}» у {record['name']} за "
                          f"{money_line(price)}. В кошеле осталось "
                          f"{money_line(paid['left'])}.")
        # Рассказчику — факт сделки БЕЗ описания предмета: сумку он не видит (этап 22),
        # и знать, что именно куплено, ему незачем. Но саму сделку он описать обязан,
        # иначе торговец в прозе продолжит расхваливать товар, который уже продан.
        self.remember_mechanics(f"{name} купил у {record['name']} «{line['name']}» "
                                f"за {money_line(price)} — сделка уже совершена игрой. "
                                f"Опиши её, но НЕ предлагай передать вещь или деньги.")
        await self.send_state()

    async def sell_item(self, writer, name, argument):
        """/sell [ИМЯ] ПРЕДМЕТ — продать свою вещь торговцу за половину книжной цены.

        Торговец денег при себе НЕ хранит (решение пользователя): выкуп не ограничен его
        кошельком, потому что кошелька у него нет вовсе. Ограничение одно — вещь должна
        иметь книжную цену, иначе выкупать нечего.
        """
        player = self.state["players"].get(name)
        if player is None:
            await self.send(writer, {"type": "error",
                                     "message": "Тебя нет в списке игроков."})
            return
        record, rest = self.trader_here(" ".join(argument.split()))
        if record is None:
            await self.send(writer, {"type": "error",
                                     "message": self.trade_refusal(TRADE_NO_TRADER)})
            return
        item = " ".join(rest.split())
        if not item:
            await self.send(writer, {"type": "error",
                                     "message": "Формат: /sell ПРЕДМЕТ. Что при себе — "
                                                "покажет /inv."})
            return
        index = match_inventory(player, item)
        if index is None:
            await self.send(writer, {"type": "error",
                                     "message": self.item_refusal("тебя",
                                                                  {"item": item,
                                                                   "reason": ITEM_MISSING})})
            return
        entry = clean_inventory(player["inventory"])[index]
        goods = entry["name"]
        # Порча снижает выкуп (этап 25, шаг 3): трофей стоит четверть книжной цены, а не
        # половину. Признак берётся у ЭКЗЕМПЛЯРА из сумки, а не у названия: купленный меч
        # и снятый с тела меч зовутся одинаково.
        payout = sell_price(goods, entry["damaged"])
        if not payout:
            await self.send(writer, {"type": "error",
                                     "message": self.trade_refusal(TRADE_NOT_BUYING,
                                                                   item=goods)})
            return
        # Завоз считается и на продаже: визит — это любая сделка, и приходить продавать
        # не должно быть способом заморозить склад лавки.
        await self.visit_trader(record)
        # Снятие через apply_items, как /drop: заряды тратятся по одному, и продать
        # «зелье ×3» значит продать одно зелье.
        player["inventory"], changes = apply_items(player["inventory"],
                                                   [{"add": False, "item": goods}])
        failed = [change for change in changes if not change["ok"]]
        if failed:
            await self.send(writer, {"type": "error",
                                     "message": self.item_refusal("тебя", failed[0])})
            return
        grant_gold(player, payout)
        # На полку товар ложится ЦЕЛЫМ: у витрины признака порчи нет, и заводить его там
        # значило бы держать вторую копию правила цены. Смысл при этом не теряется —
        # торговец вещь починил и перепродаёт как обычную, за книжную цену.
        add_stock(record, goods, 1)
        record["visited"] = self.state.get("round") or 0
        save_state(self.state)
        await self.announce_items([{"name": name, "add": False, "items": [goods],
                                    "actor": record["name"], "source": "sell"}])
        # Порча называется В ОБЪЯВЛЕНИИ: игрок, получивший вчетверо меньше книжной цены,
        # обязан узнать причину — иначе выкуп читается как ошибка счёта.
        spoiled = " (снято с тела, потому дешевле)" if entry["damaged"] else ""
        await self.system(f"{name} продал «{goods}»{spoiled} {record['name']} за "
                          f"{money_line(payout)}. В кошеле "
                          f"{money_line(player.get('gold'))}.")
        self.remember_mechanics(f"{name} продал {record['name']} «{goods}» за "
                                f"{money_line(payout)} — сделка уже совершена игрой. "
                                f"Опиши её, но НЕ предлагай передать вещь или деньги.")
        await self.send_state()

    def open_trader(self, trader_name, trade="", goods=(), persona=""):
        """Заводит или пополняет лавку в ТЕКУЩЕМ месте. Возвращает (запись, полка, новая?).

        Запись None — имя не годится или место сцены неизвестно. ЕДИНСТВЕННЫЙ путь в
        state["traders"]: им ходят все три способа открыть лавку — хостовая команда
        /trader, блок ТОРГОВЕЦ от рассказчика (этап 26) и дебаг-сценарий. Второй путь
        означал бы, что полка раскладывается по двум разным законам, а расходиться им
        негде — TRADE_STOCK один.

        Город и место берутся из state["place"], а не из аргумента: место ставит
        рассказчик маркером МЕСТО, и второй источник правды о том, где отряд, не нужен.

        Полка ремесла раскладывается ОДИН РАЗ, при создании лавки, и через stock_trade
        (то есть через add_stock), а не записью склада напрямую: иначе второй путь
        пополнения разошёлся бы с первым в потолках. Уже лежащее stock_trade не трогает,
        поэтому повторный вызов полку не удваивает.

        Полка НЕ раскладывается, когда товар перечислен явно, а ремесло не названо: тот,
        кто перечислил, уже сказал, чем торгует лавка, и досыпать ему восемь позиций
        «всякой всячины» значило бы переспорить прямое указание.
        """
        city = place_city(self.state.get("place"))
        if not city:
            return None, [], False, [], []
        traders = self.state.setdefault("traders", {})
        spot = place_spot(self.state.get("place"))
        key = trader_key(trader_name, city, spot)
        known_before = key in traders
        record = traders.get(key) or clean_trader({"name": trader_name, "city": city,
                                                   "place": spot, "trade": trade,
                                                   "persona": persona})
        if record is None:
            return None, [], False, [], []
        # Ремесло названо — переписываем: и хост вправе поправить «/trader Гарен бронник»,
        # и рассказчик вправе уточнить ремесло у лавки, которую сам же завёл прошлой сценой.
        # Не названо — остаётся прежнее, а не откатывается к лавочнику: молча стереть
        # ремесло значило бы менять состав будущего завоза.
        if trade:
            record["trade"] = trade
        goods = [good for good in goods if good]
        # Размер поселения (этап 30) берётся из СОСТОЯНИЯ, а не из аргумента, и по той же
        # причине, что город с местом: слово ставит рассказчик меткой РАЗМЕР, и второй
        # источник правды о том, деревня перед отрядом или столица, разошёлся бы с первым.
        laid = stock_trade(record, size=self.state.get("town")) \
            if not known_before and (trade or not goods) else []
        added, skipped = [], []
        for good in goods:
            words = good.split()
            count = 1
            if len(words) > 1 and words[-1].isdigit():
                count = max(1, min(int(words[-1]), TRADER_COUNT_MAX))
                good = " ".join(words[:-1])
            if add_stock(record, good, count):
                added.append(f"{good} ×{count}" if count > 1 else good)
            else:
                skipped.append(good)
        traders[key] = record
        if len(traders) > TRADERS_LIMIT:
            self.state["traders"] = clean_traders(traders)
        # Лавка, к которой отряд подошёл ПРЯМО СЕЙЧАС (этап 34). Ставится здесь, потому
        # что это единственный путь в state["traders"] — и все три способа открыть лавку
        # (блок ТОРГОВЕЦ, /trader хоста, дебаг-сценарий) означают одно и то же: отряд
        # стоит у ЭТОГО прилавка. Без такой памяти вторая лавка в месте гасила витрину
        # обеим (см. find_trader).
        self.state["trader_now"] = record["name"]
        # Запись в журнал ИГРОКА при первой встрече (решение пользователя: «игрок физически
        # не может потерять торговца»). Структурная строка, а не проза: журнал ищется
        # по подстроке, и слово «торговец» в начале даёт готовый фильтр «вбил торговец —
        # увидел всех своих».
        #
        # Известна ВСЕМ (knows=[]), потому что лавка в городе — не тайна: её видит весь
        # отряд, который в эту лавку пришёл.
        if not known_before:
            note = (f"торговец {record['name']}, город {record['city']}"
                    + (f", место {record['place']}" if record.get("place") else ""))
            knowledge, dropped = merge_knowledge(
                self.state["knowledge"],
                [{"text": note, "knows": [], "round": self.state.get("round") or 0}])
            self.state["knowledge"] = knowledge
            if dropped:
                print(f"вытеснено записей журнала по лимиту: {dropped}")
        return record, laid, not known_before, added, skipped

    def apply_scene_traders(self, entries):
        """Лавки из блока ТОРГОВЕЦ рассказчика. Возвращает список объявлений для чата.

        Тот самый шаг, которого не хватало живой партии: игрок отыграл «зашёл в магазин
        закупиться перед приключением» и получил одну прозу, потому что завести торговца
        мог только хост командой. Теперь рассказчик, приведший отряд к лавке, объявляет её
        структурно — и витрина открывается тем же раундом.

        Инвариант «модель предлагает, код решает» тут не нарушен, а применён в полную силу:
        модель называет ровно два слова (имя и ремесло), а всё, чем можно злоупотребить, —
        товар, цены, количество, кошелёк — остаётся за кодом. Полку раскладывает TRADE_STOCK
        по тому же ремеслу, что у хостовой команды. Выдать себе меч этим блоком нельзя:
        меч придётся купить за деньги, которых модель не видит.

        Место обязано быть известно: город берётся из МЕСТО той же сцены. Порядок вызова
        поэтому строгий — после разбора места, до отправки состояния.
        """
        if not entries:
            return []
        if not place_city(self.state.get("place")):
            diag.warn("ТОРГОВЕЦ: место сцены неизвестно, лавку некуда привязать")
            return []
        # Только в торговой сцене (и в мирной): открывать лавку посреди схватки нельзя.
        # Не запрет ради запрета — в бою модель водит противников, и «ТОРГОВЕЦ» там
        # почти наверняка обрывок прошлой сцены, а не лавка на арене.
        if (self.state.get("battle") or {}).get("active"):
            diag.warn("ТОРГОВЕЦ: блок пришёл во время боя — отброшен")
            return []
        news = []
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            trader_name = " ".join(str(entry.get("name") or "").split())
            if not trader_name:
                continue
            # Ремесло через trade_named, а не trader_trade: неопознанное слово должно
            # остаться пустым, чтобы не переписать ремесло уже известной лавки мусором.
            # Новая лавка без опознанного ремесла станет лавочником — это сделает
            # clean_trader, у которого умолчание ровно такое.
            trade = trade_named(entry.get("trade"))
            record, laid, created, _added, _skipped = self.open_trader(trader_name, trade)
            if record is None:
                diag.warn(f"ТОРГОВЕЦ: «{trader_name}» не годится в имя торговца")
                continue
            where = record["city"] + (f", {record['place']}" if record.get("place") else "")
            if created:
                diag.info(f"ТОРГОВЕЦ: лавка {record['name']}, {record['trade']} ({where})"
                          + (f", полка: {', '.join(laid)}" if laid else ""))
                news.append(f"Лавка открыта: {record['name']}, {record['trade']} ({where}). "
                            f"Товар смотри в витрине или командой /shop.")
            else:
                diag.info(f"ТОРГОВЕЦ: лавка {record['name']} уже знакома ({where})")
        if news:
            save_state(self.state)
        return news

    async def trader_cmd(self, writer, name, argument):
        """/trader ИМЯ [РЕМЕСЛО | ТОВАР, ТОВАР...] — завести или пополнить лавку (хост).

        Город и место берутся из ТЕКУЩЕГО места сцены, а не из аргумента: место ставит
        рассказчик маркером МЕСТО, и просить хоста повторить его руками значило бы
        заводить второй источник правды о том, где отряд находится.

        РЕМЕСЛО одним словом («/trader Гарен кузнец») — главный способ (этап 25, шаг 3):
        код сам раскладывает полку из TRADE_STOCK. Причина в замере: модель заводит в прозе
        «лавку старого интенданта» в городе, где лавок нет (MEASUREMENTS, «Торговцы: перекос
        и выдуманные лавки»), и хост должен успеть завести её командой, пока сцена идёт.
        Перечислять пятнадцать позиций руками он не станет — заведёт лавку с пустыми полками,
        что игроку хуже выдуманной.

        Ремеслом считается ТОЛЬКО первое слово после имени и только если оно в таблице
        синонимов (trade_named): иначе «/trader Борис зелье лечения» опознал бы «зелье»
        как травницу и выложил бы её полку вместо названного товара. Остальные слова —
        товар, как было раньше; оба способа работают в одной команде.

        Без товаров и без ремесла — лавка лавочника: полка «всякой всячины» лучше пустой.
        Повторный вызов НЕ удваивает полку (stock_trade не трогает уже лежащее), а товар
        добавляет к тому, что есть.

        Сама запись делается общим open_trader — тем же, которым лавку открывает блок
        ТОРГОВЕЦ рассказчика (этап 26). Команда отвечает только за разбор аргумента и за
        объявления: два пути в state["traders"] раскладывали бы полку по двум законам.
        """
        if name != self.state.get("host"):
            await self.send(writer, {"type": "error",
                                     "message": "Заводить торговцев может только хост."})
            return
        parts = [chunk.strip() for chunk in " ".join(argument.split()).split(",")]
        head = parts[0].split() if parts else []
        if not head:
            await self.send(writer, {"type": "error",
                                     "message": "Формат: /trader ИМЯ РЕМЕСЛО или "
                                                "/trader ИМЯ ТОВАР, ТОВАР. Ремесло: "
                                                + ", ".join(TRADES)
                                                + ". Город и место берутся из сцены."})
            return
        if not place_city(self.state.get("place")):
            await self.send(writer, {"type": "error",
                                     "message": "Место сцены неизвестно, торговца некуда "
                                                "привязать. Дождись маркера МЕСТО "
                                                "от рассказчика."})
            return
        trader_name = head[0]
        # Ремесло — только ПЕРВОЕ слово после имени и только если оно опознано таблицей
        # (trade_named, а не trader_trade): у второго неизвестное слово превращается
        # в лавочника, и «/trader Борис зелье лечения» выложил бы полку вместо товара.
        trade = trade_named(head[1]) if len(head) > 1 else ""
        # Первый товар может стоять в той же части, что имя: «/trader Борис зелье лечения».
        # Слово ремесла из этой части вычёркивается — иначе оно поехало бы ещё и в товар.
        rest = head[2:] if trade else head[1:]
        goods = [" ".join(rest)] if rest else []
        goods += [chunk for chunk in parts[1:] if chunk]
        record, laid, _created, added, skipped = self.open_trader(trader_name, trade, goods)
        if record is None:
            await self.send(writer, {"type": "error",
                                     "message": f"«{trader_name}» не годится в имя торговца."})
            return
        save_state(self.state)
        where = record["city"] + (f", {record['place']}" if record.get("place") else "")
        tail = f" Товар: {', '.join(added)}." if added else ""
        # Ремесло называется в объявлении: игрок должен понимать, ЧЕМ эта лавка торгует,
        # до того как откроет витрину, — иначе список полок он читает как случайный.
        await self.system(f"{name} открыл лавку: {record['name']}, "
                          f"{record['trade']} ({where}).{tail}")
        if laid:
            await self.send(writer, {"type": "system",
                                     "message": f"Полка {record['trade']}: "
                                                f"{', '.join(laid)}."})
        if skipped:
            await self.send(writer, {"type": "error",
                                     "message": f"Не в каталоге и на полку не легло: "
                                                f"{', '.join(skipped)}. Витрина состоит "
                                                f"только из вещей с поведением."})
        await self.send_state()

    def traders_report(self):
        """Все знакомые торговцы по городам. Для хоста и для игрока: список общий."""
        traders = self.state.get("traders") or {}
        if not traders:
            return "Торговцев пока нет ни одного."
        cities = {}
        for record in traders.values():
            cities.setdefault(record["city"], []).append(record)
        lines = [f"Знакомые торговцы ({len(traders)}):"]
        for city in sorted(cities):
            people = sorted(cities[city], key=lambda item: item["name"])
            for record in people:
                where = f", {record['place']}" if record.get("place") else ""
                stock = clean_stock(record.get("stock"))
                goods = sum(line["count"] for line in stock)
                lines.append(f"  {record['name']} — {city}{where}, товара {goods}")
        return "\n".join(lines)
