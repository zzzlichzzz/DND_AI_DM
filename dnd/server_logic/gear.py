"""Команды надетого снаряжения и мерки персонажа."""

try:
    from ..state import (EQUIP_ALREADY, EQUIP_MISSING, EQUIP_NOT_WEARABLE,
                         EQUIP_NOT_WORN, EQUIP_SLOTS, EQUIP_TWO_HANDED,
                         EQUIP_WRONG_SIZE, SIZES, armor_class, clean_inventory,
                         equip_item, item_slot, player_size, player_speed, save_state,
                         set_size, sync_unit_speeds, unequip_item, unit_damage_formula,
                         weapon_ammo, worn_line, worn_name)
except ImportError:
    from state import (EQUIP_ALREADY, EQUIP_MISSING, EQUIP_NOT_WEARABLE,
                       EQUIP_NOT_WORN, EQUIP_SLOTS, EQUIP_TWO_HANDED,
                       EQUIP_WRONG_SIZE, SIZES, armor_class, clean_inventory,
                       equip_item, item_slot, player_size, player_speed, save_state,
                       set_size, sync_unit_speeds, unequip_item, unit_damage_formula,
                       weapon_ammo, worn_line, worn_name)


class GearMixin:
    EQUIP_REFUSALS = {
        EQUIP_MISSING: "такого предмета у тебя нет.",
        EQUIP_NOT_WEARABLE: "это не надевается — только оружие, доспех и щит.",
        EQUIP_ALREADY: "это уже надето.",
        EQUIP_TWO_HANDED: "щит не взять: в руках двуручное оружие.",
        EQUIP_NOT_WORN: "нечего снимать. Слоты: оружие, доспех, щит.",
        # Мерка (этап 25, шаг 3). Фраза говорит, что вещь ОСТАЁТСЯ у игрока: доспех не
        # по размеру продают или отдают товарищу, и отказ не должен читаться как «выброси».
        # Книжное правило 5e названо прямо, чтобы отказ не выглядел прихотью кода.
        EQUIP_WRONG_SIZE: "не по мерке: доспех шьют под размер тела. Продай его или "
                          "отдай тому, кому он впору.",
    }


    def gear_report(self, name):
        """Что надето и что это даёт. Числа считает сервер и печатает готовыми."""
        player = self.state["players"].get(name)
        if not player:
            return "Тебя нет в списке игроков."
        lines = []
        for slot in EQUIP_SLOTS:
            item = worn_name(player, slot)
            lines.append(f"  {slot}: {item}" if item else f"  {slot}: пусто")
        ammo = weapon_ammo(player)
        tail = ""
        if ammo["needs"]:
            tail = (f" Боеприпас: {ammo['needs']}, осталось {ammo['have']}."
                    if ammo["have"] else
                    f" Боеприпаса нет: нужны {ammo['needs']}, стрелять нечем.")
        return ("Надето:\n" + "\n".join(lines)
                + f"\nКД {armor_class(player)}, урон {unit_damage_formula(player)}, "
                + f"скорость {player_speed(player)}." + tail
                + f"\nМерка: {player_size(player)}"
                + ("" if player.get("size") else " (по умолчанию)")
                + " — /size СЛОВО меняет."
                + "\n/equip ПРЕДМЕТ надеть, /unequip ПРЕДМЕТ|СЛОТ снять.")


    async def equip_cmd(self, writer, name, argument):
        """/equip ПРЕДМЕТ — надеть оружие, доспех или щит.

        Действия НЕ тратит, и это книжно: в 5e взять оружие в руки — бесплатное
        действие, а надеть доспех — минуты вне боя. Мерить это раундами значило бы
        завести таймер, за которым игрок не следит, а злоупотребить нечем: КД от смены
        доспеха посреди боя не вырастет само, доспех сперва надо купить или найти.
        """
        player = self.state["players"].get(name)
        if player is None:
            await self.send(writer, {"type": "error",
                                     "message": "Тебя нет в списке игроков."})
            return
        argument = " ".join(argument.split())
        if not argument:
            wearable = [item["name"] for item in clean_inventory(player.get("inventory"))
                        if item_slot(item["name"])]
            await self.send(writer, {"type": "error",
                                     "message": "Формат: /equip ПРЕДМЕТ. Надеть можно: "
                                                + (", ".join(wearable) or "нечего")})
            return
        result = equip_item(player, argument)
        if not result["ok"]:
            await self.send(writer, {"type": "error",
                                     "message": "Не вышло: " + self.EQUIP_REFUSALS.get(
                                         result["reason"], "не получилось.")})
            return
        # Скорость юнита на карте обязана догнать доспех в тот же миг: подсветка хода
        # рисуется по unit["speed"], и игрок увидел бы шесть клеток, а получил четыре.
        sync_unit_speeds(self.state)
        save_state(self.state)
        tail = ""
        if result["replaced"]:
            tail += f" Снято: {result['replaced']}."
        if result["dropped"]:
            tail += f" Щит убран: {result['dropped']} с двуручным не держат."
        # Объявление ОБЩЕЕ, а не личное: надетое видно со стороны, и отряд вправе знать,
        # кто во что оделся, — той же логикой, по которой это видит рассказчик.
        await self.system(f"{name} берёт: {result['item']} ({result['slot']}).{tail} "
                          f"КД {armor_class(player)}, урон {unit_damage_formula(player)}.")
        await self.send_state()


    async def unequip_cmd(self, writer, name, argument):
        """/unequip ПРЕДМЕТ|СЛОТ — снять надетое. Вещь остаётся в сумке."""
        player = self.state["players"].get(name)
        if player is None:
            await self.send(writer, {"type": "error",
                                     "message": "Тебя нет в списке игроков."})
            return
        argument = " ".join(argument.split())
        if not argument:
            await self.send(writer, {"type": "error",
                                     "message": "Формат: /unequip ПРЕДМЕТ или /unequip "
                                                + "|".join(EQUIP_SLOTS)})
            return
        result = unequip_item(player, argument)
        if not result["ok"]:
            await self.send(writer, {"type": "error",
                                     "message": "Не вышло: " + self.EQUIP_REFUSALS.get(
                                         result["reason"], "не получилось.")})
            return
        sync_unit_speeds(self.state)
        save_state(self.state)
        await self.system(f"{name} убирает {result['item']} ({result['slot']}). "
                          f"КД {armor_class(player)}, урон {unit_damage_formula(player)}.")
        await self.send_state()


    async def size_cmd(self, writer, name, argument):
        """/size СЛОВО — мерка тела для доспехов (этап 25, шаг 3).

        Своя команда, а не поле в /desc, потому что размер РЕШАЕТ механику: по нему
        отказывает надевание, и слово, спрятанное в свободном описании, пришлось бы
        угадывать поиском по тексту — ровно та эвристика, из-за которой у модели отобрали
        блок ДЕЙСТВИЯ.

        Слово свободное: игрок пишет «гном» или «великан», а хранится «маленький» или
        «большой» (clean_size). Незнакомое слово даёт СРЕДНИЙ размер, а не отказ, — это
        человеческая мерка, то есть поведение игры до появления поля.

        Правит только СВОЮ карточку: имя берётся из соединения. Мерка — часть персонажа,
        и менять её другому игроку незачем даже хосту.
        """
        player = self.state["players"].get(name)
        if player is None:
            await self.send(writer, {"type": "error",
                                     "message": "Тебя нет в списке игроков."})
            return
        argument = " ".join(argument.split())
        if not argument:
            await self.send(writer, {"type": "system",
                                     "message": f"Твоя мерка: {player_size(player)}"
                                                + ("" if player.get("size")
                                                   else " (по умолчанию, поле не задано)")
                                                + f". Формат: /size {'|'.join(SIZES)} "
                                                  f"или словом расы («гном», «великан»). "
                                                  f"По мерке шьют доспехи: чужой не надеть."})
            return
        # Через set_size, а не записью в поле: мерка чинит слоты (доспех не по мерке
        # слетает с тела), и правка equipped обязана идти единственным путём — иначе
        # КД считался бы от вещи, которую игрок уже не носит.
        result = set_size(player, argument)
        sync_unit_speeds(self.state)
        save_state(self.state)
        tail = ""
        if result["dropped"]:
            tail = (f" Слетело как не по мерке: {', '.join(result['dropped'])} — "
                    f"вещь осталась в сумке.")
        await self.send(writer, {"type": "system",
                                 "message": f"Мерка: {result['size']}. "
                                            f"КД {armor_class(player)}, надето: "
                                            f"{worn_line(player) or 'ничего'}.{tail}"})
        await self.send_state()
