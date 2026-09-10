"""Прямые атаки участников боя."""

try:
    from ..gear import match_inventory
    from ..inventory import spend_item
    from ..state import (apply_unit_hp, attack_reach, blocks_actions, can_attack,
                          cell_distance, player_ranged, resolve_attack, save_state,
                          unit_wound_word, weapon_ammo)
    from .names import enemy_unit_name
except ImportError:
    from gear import match_inventory
    from inventory import spend_item
    from state import (apply_unit_hp, attack_reach, blocks_actions, can_attack,
                       cell_distance, player_ranged, resolve_attack, save_state,
                       unit_wound_word, weapon_ammo)
    from server_logic.names import enemy_unit_name


class DirectAttacksMixin:
    def wound_mark(self, unit_name):
        """«, тяжело ранен» для лога, или пустая строка. Состояние врага СЛОВОМ.

        Чисел здоровья врага в логе нет намеренно: лог читают обе модели, а hp и КД
        противника им не показывают с шага 2 боевой базы — эти числа ведёт код, и
        ссылаться на них модели незачем. Слово при этом нужно: без него рассказчик пишет
        «гоблин бодро налетает» про того, в ком осталась единица.
        """
        unit = ((self.state.get("battle") or {}).get("units") or {}).get(unit_name)
        word = unit_wound_word(unit) if isinstance(unit, dict) else ""
        return f", {unit_name} {word}" if word else ""

    def attack_refusal(self, reason, target, reach, what="атака"):
        """Фраза отказа по коду причины. Коды живут в state.can_reach_cell, слова здесь.

        Так же, как hp_refusal: один код — одна формулировка, и тесты сверяют код,
        а не текст.

        what — чем именно не достали («атака», «заклинание»). Один набор слов на удар и
        на заклинание, потому что причина у них ОДНА И ТА ЖЕ (геометрию считает
        can_reach_cell для обоих), и две формулировки про стену разъехались бы.
        """
        if reason == "далеко":
            return (f"{target} слишком далеко: твоя {what} достаёт на {reach} "
                    f"{'клетку' if reach == 1 else 'клеток'}.")
        if reason == "стена":
            return f"между тобой и {target} стена — ни ударить, ни выстрелить."
        if reason == "сам себя":
            return "себя бить не надо."
        return f"ударить {target} не получилось ({reason})."

    async def attack_cmd(self, writer, name, argument, unarmed=False):
        """/attack ЦЕЛЬ — ударить врага на карте. Основное действие, одно за раунд.

        Здесь сходится всё, что делает бой боем: дальность и прямая видимость (поле),
        бросок попадания против КД (правила), урон (кубик сервера) и снятие фигурки
        с поля при нуле здоровья (состояние). Модель не участвует НИ В ЧЁМ из этого —
        она получает готовый факт через remember_mechanics и описывает его словами.

        Порядок проверок — от самой дешёвой к самой дорогой и от самой понятной игроку
        к самой технической: бой идёт, я на карте, цель существует, действие ещё есть,
        достаю ли я до неё. Иначе игрок получал бы «слишком далеко» в ответ на удар
        вне боя.

        Факт кладётся в механику ДО генерации прозы (это и есть ответ на «нейросеть
        должна понимать когда попала, а когда нет ещё до события сервера»): иначе
        рассказчик напишет «гоблин взмахом поранил Аню» там, где код посчитал промах.

        unarmed=True — это /punch, удар кулаком (этап 29). Одна команда на оба случая
        намеренно: право на удар, поиск цели, трата действия и объявление факта у них
        совпадают полностью, а различаются только формула, характеристика и досягаемость,
        и всё это решает признак, идущий сквозь resolve_attack. Вторая реализация удара
        разошлась бы с первой на первой же правке — ровно так уже случилось с реакцией
        (см. MEASUREMENTS, этап 26).
        """
        player = self.state["players"].get(name)
        if player is None:
            await self.send(writer, {"type": "error", "message": "Тебя нет в списке игроков."})
            return
        if blocks_actions(player):
            await self.send(writer, {"type": "error",
                                     "message": f"{name} парализован и не может действовать."})
            return
        battle, units, me, refusal = self.battle_stand(name)
        if refusal:
            await self.send(writer, {"type": "error",
                                     "message": refusal.replace("Бой не идёт.",
                                                                "Бой не идёт — бить некого.")})
            return
        argument = " ".join(argument.split())
        keyword = "/punch" if unarmed else "/attack"
        if not argument:
            foes = ", ".join(unit_name for unit_name, unit in units.items()
                             if not unit.get("is_player")) or "никого"
            await self.send(writer, {"type": "error",
                                     "message": f"Формат: {keyword} ЦЕЛЬ. На поле: {foes}."})
            return
        # Потраченное действие проверяется РАНЬШЕ поиска цели. Иначе игрок, уже ударивший
        # и добивший противника, получал бы на вторую попытку «такого врага нет» — ответ
        # формально верный и полностью бесполезный: причина не в имени, а в том, что бить
        # уже нечем. Право на удар важнее того, по кому именно бьют.
        if not self.can_spend_action(name):
            await self.send(writer, {"type": "error", "message": self.action_refusal(name)})
            return
        target = enemy_unit_name(units, argument)
        foe = units.get(target) if target else None
        if not isinstance(foe, dict):
            foes = ", ".join(unit_name for unit_name, unit in units.items()
                             if not unit.get("is_player")) or "никого"
            await self.send(writer, {"type": "error",
                                     "message": f"«{argument}» нет на поле. Есть: {foes}."})
            return
        # Кулаком бьют вплотную всегда, чем бы ни был занят слот оружия: лучник,
        # ударивший рукой, не стреляет — и досягаемость у него не лучная.
        ranged = False if unarmed else player_ranged(player)
        # Боеприпас проверяется ДО броска и до траты действия: «выстрелил из лука без
        # стрел» — ровно тот лудонарративный диссонанс, против которого работает весь
        # этот этап. Отказ идёт раньше spend_action, потому что действие не потрачено:
        # игрок ничего не сделал, и наказывать его раундом за отсутствие стрел незачем —
        # пусть ударит тем же действием в ближнем бою.
        ammo = weapon_ammo(player) if ranged else {"needs": "", "have": 0}
        if ammo["needs"] and not ammo["have"]:
            await self.send(writer, {"type": "error",
                                     "message": f"Стрелять нечем: нужны {ammo['needs']}. "
                                                f"Купи их у торговца, ударь кулаком "
                                                f"(/punch ЦЕЛЬ) или бей в ближнем бою."})
            return
        ok, reason = can_attack(battle, me.get("pos"), foe.get("pos"), player, ranged)
        if not ok:
            await self.send(writer, {"type": "error",
                                     "message": "Атака не вышла: "
                                                + self.attack_refusal(reason, target,
                                                                      attack_reach(player, ranged))})
            return
        self.spend_action(name, f"удар кулаком по {target}" if unarmed
                          else f"удар по {target}")
        # Боеприпас тратится на ВЫСТРЕЛ, а не на попадание: промах уносит стрелу так же,
        # как попадание. Расход идёт единственным путём (spend_item), тем же, которым
        # тратятся заряды зелья, — своей арифметики у боеприпаса быть не должно.
        if ammo["needs"]:
            index = match_inventory(player, ammo["needs"])
            if index is not None:
                spend_item(player, index)
        await self.deal_attack(player, name, target, foe, ranged, unarmed=unarmed)
        save_state(self.state)
        await self.send_state()

    async def punch_cmd(self, writer, name, argument):
        """/punch ЦЕЛЬ — ударить кулаком, даже если оружие в руках.

        Отдельная команда, а не флаг у /attack, потому что для игрока это отдельная
        кнопка в витрине атак, и клиент шлёт её тем же аппаратом прицеливания, что
        заклинания. Вся работа — в attack_cmd: здесь только имя.
        """
        await self.attack_cmd(writer, name, argument, unarmed=True)

    async def deal_attack(self, attacker, attacker_name, target, defender, ranged,
                          unarmed=False):
        """Один удар игрока по врагу: бросок, урон, снятие с поля. Объявляет и запоминает.

        Отдельно от команды, потому что тем же путём пойдут заклинания с атакой: команда
        занимается правом на удар, а этот метод — самим ударом.
        """
        units = ((self.state.get("battle") or {}).get("units") or {})
        attacker_unit = units.get(attacker_name) or {}
        defender_unit = units.get(target) or {}
        distance = cell_distance(attacker_unit.get("pos"), defender_unit.get("pos"))
        result = resolve_attack(attacker, defender, ranged=ranged, unarmed=unarmed,
                                distance=distance)
        attack = result["attack"]
        weapon = "удар кулаком" if unarmed else ("выстрел" if ranged else "удар")
        head = (f"{attacker_name}, {weapon} по {target}: "
                f"d20={attack['roll']}{attack['modifier']:+d} = {attack['total']} "
                f"против КД {attack['dc']}")
        if not result["ok"]:
            tail = " — натуральная 1, промах" if attack["crit_fail"] else " — промах"
            await self.system(head + tail + ".")
            # Промах ТОЖЕ уходит в промпт, и это главное в шаге 3: без него рассказчик
            # опишет ранение там, где его не было.
            self.remember_mechanics(f"{attacker_name} промахнулся по {target} "
                                    f"({weapon} не достиг цели) — опиши промах, "
                                    f"раны у {target} нет.")
            self.log_battle(f"{attacker_name}: {weapon} по {target} — промах.")
            return result
        crit = " — КРИТ!" if result["critical"] else ""
        dice = "+".join(str(d) for d in result["damage_dice"])
        bonus = f"{result['damage_bonus']:+d}" if result["damage_bonus"] else ""
        hurt = apply_unit_hp(self.state.get("battle") or {}, target, -result["damage"])
        await self.system(f"{head}{crit} — попадание. Урон {result['formula']} "
                          f"({dice}){bonus} = {result['damage']}.")
        if hurt.get("dead"):
            await self.system(f"{target} падает и больше не встаёт.")
            self.remember_mechanics(f"{attacker_name} убил {target}: {result['damage']} "
                                    f"урона, {target} мёртв и снят с поля. НЕ описывай "
                                    f"его дальнейших действий.")
            self.log_battle(f"{attacker_name}: {weapon} по {target} — {result['damage']} "
                            f"урона, {target} убит.")
        elif hurt.get("ok"):
            self.remember_mechanics(f"{attacker_name} попал по {target}: "
                                    f"{result['damage']} урона, {target} ещё жив. "
                                    f"Опиши попадание, но НЕ меняй это число.")
            # В логе состояние цели СЛОВОМ, а не числами: лог читают обе модели, а hp
            # врага им не показывают — этот запрет держится с шага 2 боевой базы.
            wound = self.wound_mark(target)
            self.log_battle(f"{attacker_name}: {weapon} по {target} — {result['damage']} "
                            f"урона{wound}.")
        else:
            # У врага нет чисел здоровья (старый сейв или /enemy до шага 3). Факт всё
            # равно нужен: попадание случилось, и рассказчик о нём знать обязан.
            self.remember_mechanics(f"{attacker_name} попал по {target}: "
                                    f"{result['damage']} урона.")
            self.log_battle(f"{attacker_name}: {weapon} по {target} — "
                            f"{result['damage']} урона.")
        return result
