"""Команды и представления предметов персонажа."""

try:
    from ..state import (INVENTORY_LIMIT, ITEM_AMBIGUOUS, ITEM_CATALOG, ITEM_CHARS,
                         ITEM_DUPLICATE, ITEM_FULL, ITEM_MISSING, ITEM_TOO_MANY,
                         ITEM_USES_MAX, ITEM_VALUABLE, apply_items, can_act, clean_inventory,
                         condition_line, inventory_line, inventory_names, item_info, item_kind,
                         item_size, item_slot, match_inventory, money_line, player_size,
                         save_state, worn_name)
except ImportError:
    from state import (INVENTORY_LIMIT, ITEM_AMBIGUOUS, ITEM_CATALOG, ITEM_CHARS,
                       ITEM_DUPLICATE, ITEM_FULL, ITEM_MISSING, ITEM_TOO_MANY,
                       ITEM_USES_MAX, ITEM_VALUABLE, apply_items, can_act, clean_inventory,
                       condition_line, inventory_line, inventory_names, item_info, item_kind,
                       item_size, item_slot, match_inventory, money_line, player_size,
                       save_state, worn_name)


class ItemsMixin:
    async def give_item(self, writer, name, argument):
        """/give ИМЯ ПРЕДМЕТ [N] — выдать предмет. Право хоста, а не владельца.

        Положить себе предмет — это заявление о мире («я нашёл легендарный меч»), поэтому
        команда адресная: имя получателя обязательно, даже когда выдаёшь самому себе.
        Выдача объявляется всем — иначе подложить себе что угодно было бы бесплатно и тихо.

        Имя получателя нужно точное, как в /hp: угадывать, кому отдать вещь, опаснее,
        чем попросить набрать имя правильно. В отказе перечислены доступные имена.

        N — сколько экземпляров, то есть сколько ЗАРЯДОВ (этап 22): «/give Аня зелье
        лечения 3» даёт одно зелье с тремя глотками, а не три слота из двадцати. Команда
        /givegear, которая раньше выдавала снаряжение отдельным хранилищем, исчезла
        вместе с самим хранилищем: одна сущность — одна команда.

        Название вне каталога принимается (item_template отдаёт вещь без поведения):
        хост вправе выдать сюжетный предмет, и терять его из-за отсутствия записи хуже,
        чем принять как вещь, которую можно только показать и передать.
        """
        parts = argument.split()
        if len(parts) < 2:
            await self.send(writer, {"type": "error",
                                     "message": f"Формат: /give ИМЯ ПРЕДМЕТ [N], например "
                                                f"/give Аня зелье лечения 2. "
                                                f"В каталоге: {self.catalog_line()}."})
            return
        target = parts[0]
        times = int(parts[-1]) if len(parts) > 2 and parts[-1].isdigit() else 1
        times = max(1, min(times, ITEM_USES_MAX))
        item = " ".join(parts[1:-1]) if len(parts) > 2 and parts[-1].isdigit() \
            else " ".join(parts[1:])
        item = " ".join(item.split())[:ITEM_CHARS]
        if not item:
            await self.send(writer, {"type": "error",
                                     "message": "Формат: /give ИМЯ ПРЕДМЕТ [N]."})
            return
        player = self.state["players"].get(target)
        if player is None:
            known = ", ".join(self.state["players"]) or "никого"
            await self.send(writer, {"type": "error",
                                     "message": f"Игрока «{target}» нет в списке. Есть: {known}."})
            return
        # Через apply_items, а не прямым append: пределы и правила проверяются в одном месте.
        # Повторы одного предмета складываются в заряды, поэтому N дельт, а не N слотов.
        player["inventory"], changes = apply_items(
            player["inventory"], [{"add": True, "item": item}] * times)
        done = [change for change in changes if change["ok"]]
        failed = [change for change in changes if not change["ok"]]
        if not done:
            await self.send(writer, {"type": "error",
                                     "message": self.item_refusal(target, failed[0])})
            return
        if failed:
            # Часть зарядов легла, часть нет: молчать нельзя — хост должен знать, что
            # выдал меньше, чем просил.
            await self.send(writer, {"type": "system",
                                     "message": f"Выдано {len(done)} из {times}: "
                                                f"{self.item_refusal(target, failed[0])}"})
        shown = done[-1]["item"] + (f" ×{done[-1]['uses']}"
                                    if isinstance(done[-1].get("uses"), int)
                                    and done[-1]["uses"] > 1 else "")
        save_state(self.state)
        await self.announce_items([{"name": target, "add": True, "items": [shown],
                                    "actor": name, "source": "give"}])
        await self.send_state()


    @staticmethod
    def catalog_line():
        """Названия каталога предметов одной строкой. Для подсказок в отказах."""
        return ", ".join(ITEM_CATALOG)


    def item_refusal(self, target, change):
        """Фраза отказа по коду причины. Коды приходят из state, формулировки живут здесь."""
        item = change["item"]
        if change["reason"] == ITEM_FULL:
            return (f"У {target} сумка полна: {INVENTORY_LIMIT} предметов. "
                    f"Сначала /drop лишнее.")
        if change["reason"] == ITEM_TOO_MANY:
            return (f"У {target} «{item}» уже {ITEM_USES_MAX} — больше зарядов "
                    f"в один слот не влезает.")
        if change["reason"] == ITEM_DUPLICATE:
            # Безлимитная вещь: вторая верёвка это та же верёвка. Отказ адресован
            # человеку, который её выдаёт, поэтому объясняем причину, а не код.
            return f"«{item}» у {target} уже есть, а зарядов у этой вещи нет — второй не нужен."
        if change["reason"] == ITEM_AMBIGUOUS:
            return (f"«{item}» подходит сразу к нескольким предметам. "
                    f"Назови точнее, что при себе — покажет /inv.")
        if change["reason"] == ITEM_MISSING:
            return f"«{item}» у {target} нет. Смотри /inv."
        # Новый код причины не должен превращаться в тихое «ничего не произошло».
        return f"«{item}» не получилось ({change['reason']}). Смотри /inv."


    @staticmethod
    def item_line(change):
        """Готовая фраза об изменении сумки. Одна на все источники изменений."""
        goods = ", ".join(str(item) for item in change["items"])
        name, actor = change["name"], change.get("actor") or ""
        if change.get("source") == "give":
            return f"{actor} выдал {name}: {goods}"
        if change.get("source") == "drop":
            return f"{name} избавился от предмета: {goods}"
        if change.get("source") == "loot":
            # Добыча без «кто выдал»: её выдала игра, а не человек за столом, и подставлять
            # сюда имя хоста значило бы врать о происхождении вещи.
            return f"{name} обыскал павших: {goods}"
        if change.get("source") == "buy":
            return f"{name} купил у {actor}: {goods}"
        if change.get("source") == "sell":
            return f"{name} продал {actor}: {goods}"
        if change.get("source") == "pass":
            # Передача — единственный источник, где важны ОБА участника: игрок должен
            # видеть, к кому вещь ушла, иначе «Аня теряет зелье» читается как потеря.
            return (f"{actor} передал {name}: {goods}" if change["add"]
                    else f"{name} отдал предмет: {goods}")
        return f"{name} {'получает' if change['add'] else 'теряет'}: {goods}"


    async def announce_items(self, changes):
        """Рассылает изменения сумок отдельным типом сообщения, а не только текстом в чат.

        Тип items несёт и структуру (кто, что, плюс или минус, откуда), и готовую строку
        в поле message. Клиент, который про этот тип не знает, покажет строку — так работает
        текущий tkinter-клиент через общую ветку add_log. Клиент, который знает, может
        подсветить прибыль и убыль или анимировать сумку, не разбирая текст обратно.
        Это и есть подготовка к переносу в интерфейс: чтобы туда не пришлось тащить парсинг
        фразы «Аня получает: факел x2».
        """
        for change in changes:
            if not change.get("items"):
                continue
            await self.broadcast({"type": "items", "name": change["name"],
                                  "add": bool(change["add"]),
                                  "items": list(change["items"]),
                                  "source": change.get("source") or "scene",
                                  "actor": change.get("actor") or "",
                                  "message": self.item_line(change)})


    async def drop_item(self, writer, name, argument):
        """Выбросить или потратить свой предмет. Право игрока: избавиться от своего —
        заявление о себе, и обмануть им никого нельзя."""
        player = self.state["players"].get(name)
        if player is None:
            await self.send(writer, {"type": "error", "message": "Тебя нет в списке игроков."})
            return
        argument = " ".join(argument.split())
        if not argument:
            await self.send(writer, {"type": "error",
                                     "message": "Формат: /drop ПРЕДМЕТ. Что при себе — покажет /inv."})
            return
        player["inventory"], changes = apply_items(player["inventory"],
                                                   [{"add": False, "item": argument}])
        failed = [change for change in changes if not change["ok"]]
        if failed:
            await self.send(writer, {"type": "error",
                                     "message": self.item_refusal("тебя", failed[0])})
            return
        # Название берём из результата, а не из ввода: игрок написал «верёвкой»,
        # а снялась «верёвка», и объявлять надо то, что лежало в сумке.
        item = changes[0]["item"]
        save_state(self.state)
        await self.announce_items([{"name": name, "add": False, "items": [item],
                                    "actor": name, "source": "drop"}])
        await self.send_state()


    async def pass_item(self, writer, name, argument):
        """/pass ИМЯ ПРЕДМЕТ — передать предмет другому игроку.

        В 5e передача вещи — БЕСПЛАТНОЕ взаимодействие с предметом, а не действие
        (решение пользователя: «берем книжный вариант»). Поэтому действие раунда она не
        тратит, но одна за раунд: книжное «одно бесплатное взаимодействие в ход» — это
        ровно тот предел, который отличает передачу от раздачи всего рюкзака за миг.

        Передача идёт ОДНОЙ парой дельт через apply_items, и снятие проверяется ПЕРВЫМ:
        иначе полная сумка получателя оставила бы предмет снятым у дающего и не выданным
        никому — вещь исчезла бы из игры.

        Расстояние не проверяется, и это осознанно: отряд считается стоящим рядом, пока
        не появится правило «на расстоянии вытянутой руки». На поле боя это уже неверно,
        и когда дойдёт очередь до дальности передачи, проверять её будет can_reach_cell —
        тот же аппарат, что у удара и заклинания.
        """
        player = self.state["players"].get(name)
        if player is None:
            await self.send(writer, {"type": "error", "message": "Тебя нет в списке игроков."})
            return
        parts = argument.split()
        if len(parts) < 2:
            await self.send(writer, {"type": "error",
                                     "message": f"Формат: /pass ИМЯ ПРЕДМЕТ. У тебя: "
                                                f"{inventory_line(player) or 'пусто'}."})
            return
        target, item_text = parts[0], " ".join(parts[1:])
        if target == name:
            await self.send(writer, {"type": "error",
                                     "message": "Себе передавать нечего — предмет и так твой."})
            return
        receiver = self.state["players"].get(target)
        if receiver is None:
            known = ", ".join(n for n in self.state["players"] if n != name) or "никого"
            await self.send(writer, {"type": "error",
                                     "message": f"Игрока «{target}» нет в списке. Есть: {known}."})
            return
        if not can_act(receiver):
            # Лежащему без сознания вещь в руку не вложить: он её не возьмёт и не
            # применит. Это то же правило, по которому /use запрещён без сознания.
            await self.send(writer, {"type": "error",
                                     "message": f"{target} {condition_line(receiver)} — "
                                                f"принять предмет не может."})
            return
        passed = self.passed_this_round.get(name)
        if passed:
            await self.send(writer, {"type": "error",
                                     "message": f"В этом раунде ты уже передавал предмет "
                                                f"(«{passed}»). Свободное взаимодействие "
                                                f"с предметом одно за ход."})
            return
        index = match_inventory(player, item_text)
        if index is None:
            await self.send(writer, {"type": "error",
                                     "message": f"«{item_text}» у тебя нет или непонятно, "
                                                f"который. При себе: "
                                                f"{inventory_line(player) or 'пусто'}."})
            return
        item_name = inventory_names(player.get("inventory"))[index]
        # Сначала пробуем ПОЛОЖИТЬ получателю, и только при успехе снимаем у дающего:
        # обратный порядок терял бы предмет, когда сумка получателя полна.
        receiver["inventory"], got = apply_items(receiver["inventory"],
                                                 [{"add": True, "item": item_name}])
        failed = [change for change in got if not change["ok"]]
        if failed:
            await self.send(writer, {"type": "error",
                                     "message": self.item_refusal(target, failed[0])})
            return
        player["inventory"], gone = apply_items(player["inventory"],
                                                [{"add": False, "item": item_name}])
        if not all(change["ok"] for change in gone):
            # Снять не удалось, хотя match_inventory предмет нашёл: единственный путь
            # сюда — рассинхрон схемы. Откатываем выдачу, иначе предмет размножится.
            receiver["inventory"], _back = apply_items(
                receiver["inventory"], [{"add": False, "item": item_name}])
            await self.send(writer, {"type": "error",
                                     "message": f"«{item_name}» передать не удалось."})
            return
        self.passed_this_round[name] = item_name
        save_state(self.state)
        await self.announce_items([{"name": target, "add": True, "items": [item_name],
                                    "actor": name, "source": "pass"}])
        # Рассказчику — факт передачи, но БЕЗ описания предмета: он и не должен знать,
        # что это за вещь. Передача из рук в руки видна со стороны, и её стоит описать.
        self.remember_mechanics(f"{name} передал {target} предмет ({item_name}).")
        await self.send_state()


    def inventory_report(self, name):
        """Своя сумка словами. Одна на все предметы: хранилище теперь одно (этап 22)."""
        player = self.state["players"].get(name)
        if not player:
            return "Тебя нет в списке игроков."
        bag = clean_inventory(player.get("inventory"))
        purse = money_line(player.get("gold"))
        if not bag:
            return (f"При себе пусто, в кошеле {purse}. Предметы выдаёт хост командой "
                    f"/give ИМЯ ПРЕДМЕТ, а находки приносит игра.")
        lines = [f"При себе ({len(bag)} из {INVENTORY_LIMIT}), в кошеле {purse}:"]
        for item in bag:
            info = item_info(item["name"]) or {}
            charges = ("не расходуется" if item["uses"] is None
                       else f"осталось {item['uses']}")
            about = info.get("description") or "предмет без описания"
            slot = item_slot(info) if info else ""
            # Порча и мерка называются В СПИСКЕ (этап 25, шаг 3): по этим двум признакам
            # игрок решает, что нести на продажу, и узнавать их из отказа команды было бы
            # поздно. Пометка короткая — подробности печатает клиент в тултипе.
            marks = " [повреждено]" if item["damaged"] else ""
            mark = item_size(info) if info else ""
            if mark and mark != player_size(player):
                marks += f" [не по мерке: {mark}]"
            # Надетое помечается прямо в списке: иначе игрок не отличит меч в руке от
            # меча в мешке, а от этого зависят и урон, и КД. Подсказка команды тоже
            # разная — надетое снимают, ненадетое надевают.
            if slot and worn_name(player, slot) == item["name"]:
                lines.append(f"  {item['name']}{marks} [надето] — {about} ({charges}). "
                             f"/unequip {item['name']}")
            elif slot:
                lines.append(f"  {item['name']}{marks} — {about} ({charges}). "
                             f"/equip {item['name']}")
            elif item_kind(info) == ITEM_VALUABLE:
                # У ценности нет применения вовсе, и подсказывать /use значило бы вести
                # игрока к отказу. Единственное, что с ней делают, — продают.
                lines.append(f"  {item['name']}{marks} — {about}. "
                             f"/sell {item['name']} у торговца")
            else:
                lines.append(f"  {item['name']}{marks} — {about} ({charges}). "
                             f"/use {item['name']} или /pass ИМЯ {item['name']}")
        return "\n".join(lines)
