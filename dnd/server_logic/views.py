"""Готовые клиентские представления серверного состояния.

Проекции намеренно не отдают внутренние архивы: клиенту не нужна атрибуция тайн
и фактов, которыми распоряжается только серверный рассказчик.
"""

try:
    from .. import rules
    from ..state import (DEFAULT_TRADE, EQUIP_SLOTS, HEAVY_ARMOR_SPEED_PENALTY,
                         ITEM_ARMOR, ITEM_SHIELD, ITEM_THROW, ITEM_TOOL, ITEM_WEAPON,
                         TARGET_SELF, clean_cell, clean_inventory, clean_money,
                         clean_stock, find_place, item_info, item_kind, item_range,
                         item_size, item_slot, item_target, money_line, player_size,
                         sell_price, trader_price, worn_name)
except ImportError:
    import rules
    from state import (DEFAULT_TRADE, EQUIP_SLOTS, HEAVY_ARMOR_SPEED_PENALTY,
                       ITEM_ARMOR, ITEM_SHIELD, ITEM_THROW, ITEM_TOOL, ITEM_WEAPON,
                       TARGET_SELF, clean_cell, clean_inventory, clean_money,
                       clean_stock, find_place, item_info, item_kind, item_range,
                       item_size, item_slot, item_target, money_line, player_size,
                       sell_price, trader_price, worn_name)


class ViewsMixin:
    # Архив не входит в проекцию: атрибуцию тайн выполняет только серверный рассказчик.
    def map_view(self):
        """Карта края для клиента: список размещённых мест и текущее место отряда.

        Что уходит: название, клетка, описание, вид, размер поселения, раунды визитов,
        соседи с временем пути. Что НЕ уходит: архив событий места (тайны) и ключи реестра
        (внутреннее устройство, по которому клиенту нечего решать).

        Места без клетки пропускаются: рисовать их негде, а выдумать координату нельзя —
        сторону, с которой отряд туда пришёл, игра не знает.
        """
        places = self.state.get("places") or {}
        here_key = ""
        current = find_place(places, self.state.get("place"))
        for key, record in places.items():
            if record is current:
                here_key = key
                break
        spots = []
        for key, record in places.items():
            if not isinstance(record, dict):
                continue
            cell = clean_cell(record.get("cell"))
            if cell is None:
                continue
            spots.append({
                "name": record.get("name") or "",
                "cell": cell,
                "desc": record.get("desc") or "",
                "kind": record.get("kind") or "",
                "first": record.get("first") or 0,
                "last": record.get("last") or 0,
                # Время пути до соседей — в РАУНДАХ и по названиям, а не по ключам: клиент
                # печатает это в подсказке, и ключи реестра ему не нужны.
                "roads": {(places.get(target) or {}).get("name") or "": steps
                          for target, steps in (record.get("paths") or {}).items()
                          if target in places},
                "here": key == here_key,
            })
        # Порядок задан явно — по клетке: словарь мест обходится в порядке появления, и
        # без сортировки перерисовка меняла бы порядок наложения тайлов друг на друга.
        spots.sort(key=lambda item: (item["cell"][1], item["cell"][0]))
        return {"places": spots, "place": self.state.get("place") or ""}

    def shop_view(self, name):
        """Витрина для клиента: {"trader", "place", "persona", "purse", "goods": [...]}.

        Пустой словарь, а не None: клиент рисует вкладку по схеме, и отсутствие ключа
        ему пришлось бы разбирать особым случаем — тем же решением, что у пустой сумки
        в публичной карточке.

        В каждой записи товара есть ВСЁ для кнопки и тултипа, включая готовую строку цены
        и признак «хватает ли денег»: клиент не знает ни единиц хранения, ни кошелька
        в медяках, и считать доступность сам не должен. Тот же принцип, что у reach:
        сервер решает, клиент рисует.

        Своя цена продажи (sell) уезжает рядом с ценой покупки, потому что игрок решает
        «купить или сначала продать лишнее» одним взглядом.

        Ремесло лавки (этап 25, шаг 3) едет в витрину, чтобы игрок читал полку как
        осмысленную: «кузнец» объясняет, почему здесь мечи и нет зелий, а заодно говорит,
        стоит ли идти сюда за доспехом.
        """
        record, _rest = self.trader_here()
        if record is None:
            return {}
        player = (self.state.get("players") or {}).get(name) or {}
        purse = clean_money(player.get("gold"))
        goods = []
        for line in clean_stock(record.get("stock")):
            price = trader_price(record, line["name"]) or 0
            info = item_info(line["name"]) or {}
            goods.append({
                "name": line["name"],
                "count": line["count"],
                "price": price,
                "price_text": money_line(price),
                "affordable": bool(line["count"]) and purse >= price,
                "kind": item_kind(info) if info else ITEM_TOOL,
                "description": info.get("description") or "",
            })
        # Что игрок может продать здесь и за сколько: список собирается из ЕГО сумки,
        # потому что продавать он может только своё. Вещи без книжной цены сюда не
        # попадают — их никто не выкупит, и показывать по ним кнопку значило бы обещать
        # сделку, которая отказом закончится.
        #
        # Цена считается С УЧЁТОМ ПОРЧИ (этап 25, шаг 3): трофейный доспех стоит вчетверо
        # меньше книжного, и витрина, обещавшая половину, соврала бы игроку до сделки.
        offers = []
        for item in clean_inventory(player.get("inventory")):
            payout = sell_price(item["name"], item["damaged"])
            if not payout:
                continue
            offers.append({"name": item["name"], "price": payout,
                           "price_text": money_line(payout),
                           "damaged": item["damaged"]})
        return {"trader": record["name"], "city": record.get("city") or "",
                "place": record.get("place") or "",
                "persona": record.get("persona") or "",
                "trade": record.get("trade") or DEFAULT_TRADE,
                "purse": money_line(purse), "goods": goods, "sell": offers}

    def inventory_view(self, name):
        """Разложенная сумка адресата для клиента (протокол 22).

        Клиент не импортирует dnd (инвариант 2), поэтому каталог предметов, их описания,
        дальность броска и правила применения знает ТОЛЬКО сервер и присылает готовый
        список — как reach, spellbook и action_budget.

        Каждая запись самодостаточна для отрисовки квадрата и тултипа:
        {name, uses, kind, description, target, range, throwable, slot, equipped,
        damage_text, ac_text, damaged, size_text}. kind клиенту нужен не для правил,
        а для подписи: «выпить», «зажечь», «метнуть», «надеть» — игрок должен видеть,
        что делает пункт меню, до того как ткнёт. Правила при этом остаются на сервере:
        клиент не решает, законна ли цель, он только рисует и спрашивает.

        Боевые числа приезжают ГОТОВЫМИ СТРОКАМИ (damage_text «1d8 рубящий», ac_text
        «КД 16, Ловкость не считается»), а не полями: собрать из dex_max и strength
        читаемую подпись значило бы держать половину правил доспеха в клиенте.

        damaged и size_text — по той же причине (этап 25, шаг 3). Признак порчи клиент
        печатает пометкой, а НЕ считает по нему цену: выкуп знает sell_price на сервере.
        Мерка приезжает готовой фразой («впору только великану») вместе с признаком, чтобы
        клиент не сравнивал размер вещи с размером игрока сам — это правило, и повторённое
        в клиенте оно однажды разошлось бы с equip_item.
        """
        player = (self.state.get("players") or {}).get(name)
        if not isinstance(player, dict):
            return []
        worn = {slot: worn_name(player, slot) for slot in EQUIP_SLOTS}
        mine = player_size(player)
        view = []
        for item in clean_inventory(player.get("inventory")):
            info = item_info(item["name"])
            kind = item_kind(info) if info else ITEM_TOOL
            slot = item_slot(info) if info else ""
            mark = item_size(info) if info else ""
            view.append({
                "name": item["name"],
                "uses": item["uses"],
                "kind": kind,
                "description": (info or {}).get("description") or "",
                "target": item_target(info) if info else TARGET_SELF,
                "range": item_range(info) if info else 0,
                "throwable": kind == ITEM_THROW,
                "slot": slot,
                "equipped": bool(slot and worn.get(slot) == item["name"]),
                "damage_text": self.weapon_damage_text(info),
                "ac_text": self.armor_ac_text(info),
                "damaged": item["damaged"],
                # Пустая строка у вещи без мерки И у вещи, которая игроку впору: подпись
                # нужна ровно там, где она объясняет отказ, а «впору тебе» на каждом
                # доспехе была бы шумом.
                "size_text": (f"впору только {mark} — тебе ({mine}) не по мерке"
                              if mark and mark != mine else ""),
            })
        return view

    @staticmethod
    def weapon_damage_text(info):
        """«1d8 рубящий (двумя руками 1d10)» или пустая строка. Подпись оружия.

        Строку собирает сервер, потому что правило универсального хвата (двуручная
        формула действует, пока в другой руке нет щита) — правило, а не форматирование,
        и клиент, пересказавший его своими словами, однажды пересказал бы неверно.
        """
        if not isinstance(info, dict) or item_kind(info) != ITEM_WEAPON:
            return ""
        text = " ".join(part for part in (str(info.get("damage") or ""),
                                          str(info.get("damage_kind") or "")) if part)
        if info.get("versatile"):
            text += f" (двумя руками {info['versatile']})"
        if info.get("ranged"):
            text += f", бьёт на {rules.RANGED_REACH} клеток"
        if info.get("ammo"):
            text += f", нужны {info['ammo']}"
        if info.get("two_handed"):
            text += ", двуручное"
        if info.get("finesse"):
            text += ", фехтовальное"
        return text

    @staticmethod
    def armor_ac_text(info):
        """«КД 16, Ловкость не считается, нужна Сила 13» или пустая строка."""
        if not isinstance(info, dict):
            return ""
        kind = item_kind(info)
        if kind == ITEM_SHIELD:
            bonus = info.get("ac_bonus")
            good = isinstance(bonus, int) and not isinstance(bonus, bool)
            return f"+{bonus if good else 2} к КД, занимает руку"
        if kind != ITEM_ARMOR:
            return ""
        parts = [f"КД {info.get('ac')}"]
        limit = info.get("dex_max")
        if limit is None:
            parts.append("плюс вся Ловкость")
        elif limit:
            parts.append(f"плюс Ловкость не больше +{limit}")
        else:
            parts.append("Ловкость не считается")
        need = info.get("strength")
        if isinstance(need, int) and not isinstance(need, bool):
            parts.append(f"нужна Сила {need}, иначе "
                         f"−{HEAVY_ARMOR_SPEED_PENALTY} клетки скорости")
        return ", ".join(parts)
