"""Тактическое поле, инициатива и ходы противников."""

try:
    from .. import prompt as prompt_builder
    from ..state import (AWAY_INTENTS, BATTLE_DEFAULT_SPEED, DEAD,
                         MOVE_CELL_TAKEN, SIDE_ENEMIES, SIDE_PLAYERS,
                          apply_move, blocks_actions, can_act, can_attack, cell_distance,
                         clean_mechanics, default_battle, enemy_intent,
                         enemy_mood, enemy_stats, is_enemy_unit,
                         log_battle_line, party_level, player_start_cells,
                         resolve_attack, roll_initiative, save_state,
                         state_of, suggest_grid, validate_move, verify_intent)
    from .contract import BATTLE_THINKING_BUDGET
    from .names import enemy_unit_name
except ImportError:
    import prompt as prompt_builder
    from state import (AWAY_INTENTS, BATTLE_DEFAULT_SPEED, DEAD,
                       MOVE_CELL_TAKEN, SIDE_ENEMIES, SIDE_PLAYERS,
                        apply_move, blocks_actions, can_act, can_attack, cell_distance,
                       clean_mechanics, default_battle, enemy_intent,
                       enemy_mood, enemy_stats, is_enemy_unit,
                       log_battle_line, party_level, player_start_cells,
                       resolve_attack, roll_initiative, save_state,
                       state_of, suggest_grid, validate_move, verify_intent)
    from server_logic.contract import BATTLE_THINKING_BUDGET
    from server_logic.names import enemy_unit_name

try:
    import diag
except ImportError:
    class _NoDiag:
        info = warn = debug = count = staticmethod(lambda *a, **k: None)
    diag = _NoDiag()


class BattlefieldMixin:
    def player_spots(self, battle=None):
        """Клетки игроков на поле. Нужны, чтобы судить «ближе» и «дальше» от отряда."""
        battle = battle if battle is not None else (self.state.get("battle") or {})
        return [list(unit["pos"]) for unit in (battle.get("units") or {}).values()
                if unit.get("is_player") and isinstance(unit.get("pos"), (list, tuple))
                and len(unit["pos"]) >= 2]

    def apply_enemy_moves(self, moves):
        """Применяет перемещения врагов из блока ХОД. Возвращает (применённые, отбитые).

        Двигать можно ТОЛЬКО неигрока: право переставлять фигуры игроков остаётся за
        самими игроками (/battle move). Это тот же инвариант, что для здоровья и кубов:
        модель ПРЕДЛАГАЕТ ход, а КОД решает, законен ли он. Проверка дистанции и стен —
        через validate_move, тем же аппаратом, что и ход игрока: один источник геометрии.

        Применяется только на ГОТОВОМ поле (battle.ready): на недостроенном юнитов ещё
        нет, а координаты в блоке ХОД относились бы к несуществующей сетке.

        Ход врага считается ОТ его текущей позиции (origin не передаём): у врага нет
        якоря начала раунда, как у игрока, примеряющего клетки, — он ходит один раз.

        ХОДЫ ПРИМЕНЯЮТСЯ ПРОХОДАМИ, а не одним списком сверху вниз. Причина — жалоба
        живой партии: за запрос сдвигался один враг. Отряд врагов стоит колонной
        (`Прислужник` [6,4], `Прислужник 2` [6,5], `Прислужник 3` [6,9]), и модель
        честно двигает их строем: первый идёт в клетку, второй — в ту, которую первый
        только что освободил. При проходе сверху вниз это работает лишь тогда, когда
        модель угадала порядок строк; в обратном порядке второй получал «клетка занята»
        и оставался стоять. Поэтому отказ ИМЕННО по занятости откладывается и пробуется
        снова, пока очередной проход хоть что-то двигает. Остальные отказы (стена, далеко,
        игрок, нет юнита) окончательны — повтор их не изменит.

        Имя сопоставляется через enemy_unit_name: модель пишет «Прислужник2» там, где на
        карте стоит «Прислужник 2», и терять из-за пробела целый ход противника незачем.
        Сопоставление идёт только с НЕигроками, иначе опечатка в имени врага могла бы
        указать на фигуру игрока.

        ТЁЗКИ (этап 26): каждое опознанное имя ЗАНИМАЕТСЯ и больше не предлагается. Модель
        зовёт всех трёх «Гоблин», потому что в прозе они и есть три гоблина, а на карте
        код развёл их номерами. Раньше вторая и третья строки указывали на того же первого
        юнита, и отбрасывались как повтор — жалоба живой партии «сходил только один гоблин
        из троих». Теперь повтор достаётся следующему свободному тёзке; когда свободных
        не осталось, ход отбивается честной причиной, а не молча.

        НАМЕРЕНИЯ (этап 20) складываются в self.enemy_intents: {имя: (намерение, настроение)}.
        Они не возвращаются вместе с ходами намеренно — форма (имя, клетка) сверяется
        золотыми наборами этапа 19в, а намерение нужно другому месту (логу и прозе).
        Каждое сверяется с фактическим шагом через state.verify_intent: слово от модели
        против координат от кода, и при расхождении правится слово.
        """
        battle = self.state.get("battle") or {}
        self.enemy_intents = {}
        # Позиции врагов ДО хода нужны провоцированным атакам (этап 21): без них
        # «ушёл из-под меча» не отличить от «стоял на месте». Пишется здесь, потому что
        # это единственное место, где враги двигаются.
        self.enemy_before = {}
        if not (battle.get("active") and battle.get("ready")):
            return [], []
        units = battle.get("units") or {}
        for unit_name, unit in units.items():
            if isinstance(unit, dict) and not unit.get("is_player"):
                self.enemy_before[unit_name] = list((unit.get("pos") or [])[:2])
        applied, rejected = [], []
        pending = []
        # Намерения и позиции ДО хода: слово сверяется с шагом, а шаг виден только
        # по сравнению «откуда» и «куда».
        wanted = {}
        before = {}
        targets = self.player_spots(battle)
        # Кому ход уже назначен: тёзка, названный второй раз, достаётся следующей фигурке.
        claimed = set()
        for move in moves or []:
            raw_name = move.get("name")
            pos = move.get("pos")
            if not isinstance(pos, (list, tuple)) or len(pos) < 2:
                rejected.append((raw_name, "нет клетки"))
                continue
            name = enemy_unit_name(units, raw_name, claimed)
            unit = units.get(name) if name else None
            if not isinstance(unit, dict):
                # Юнита нет вовсе, либо написанное имя указало на игрока — фигуры
                # игроков модель не двигает, их переставляют сами игроки. Либо все тёзки
                # с таким именем уже сходили: четвёртая строка «Гоблин» при трёх гоблинах
                # на карте — это лишний ход, а не четвёртый противник.
                rejected.append((raw_name, "нет такого врага на карте"
                                 if not claimed else
                                 "нет такого врага на карте или все тёзки уже сходили"))
                continue
            claimed.add(name)
            traits = move.get("traits")
            wanted[name] = (enemy_intent(traits), enemy_mood(traits))
            before[name] = list(unit.get("pos") or [])
            target = [int(pos[0]), int(pos[1])]
            if target == list(unit.get("pos") or []):
                # Остался на месте — законно, но применять нечего. Промпт просит строку
                # на каждого врага, поэтому «стоит где стоял» — обычный ответ, не ошибка.
                continue
            pending.append((name, target))
        # Проходы: каждый повторяет только те ходы, что упёрлись в занятую клетку.
        # Цикл конечен по построению — проход без единого применения прекращает его.
        while pending:
            blocked = []
            moved_this_pass = False
            for name, target in pending:
                ok, reason = validate_move(battle, name, target)
                if ok:
                    apply_move(battle, name, target)
                    applied.append((name, target))
                    moved_this_pass = True
                elif reason == MOVE_CELL_TAKEN:
                    blocked.append((name, target))
                else:
                    rejected.append((name, reason))
            if not moved_this_pass:
                # Ни один из оставшихся не сдвинулся: дальше повторять нечего.
                rejected.extend((name, MOVE_CELL_TAKEN) for name, _cell in blocked)
                break
            pending = blocked
        # Сверка намерения с фактом. Делается ПОСЛЕ всех проходов: до них неизвестно,
        # сдвинулся ли враг вообще — отбитый ход означает, что слово «сближается»
        # относится к шагу, которого не было.
        for name, (intent, mood) in wanted.items():
            unit = units.get(name) or {}
            after = list(unit.get("pos") or [])
            self.enemy_intents[name] = (
                verify_intent(intent, before.get(name), after, targets), mood)
        return applied, rejected

    def roll_battle_initiative(self, battle):
        """Кидает групповую инициативу для этого боя. Возвращает разложенный отчёт.

        Сторона игроков — те, кто РЕАЛЬНО встал на карту: имена берутся из units, а не
        из всех карточек. Иначе игрок, вошедший в лобби и не участвующий в бою, менял бы
        среднюю Ловкость отряда — и, значит, порядок ходов в схватке, где его нет.

        Арифметика и хранение — в state.roll_initiative, кубик — в rules: здесь только
        выбор стороны, потому что о том, кто стоит на поле, знает сервер.
        """
        party = [name for name, unit in (battle.get("units") or {}).items()
                 if unit.get("is_player")]
        return roll_initiative(battle, self.state.get("players") or {}, party)

    @staticmethod
    def initiative_phrase(report):
        """Одна фраза про бросок инициативы: числа и кто первый.

        Числа показываются игрокам намеренно, как у спасбросков: порядок ходов — решение
        кода, и оно должно быть проверяемым, а не «игра сказала». Формулировка одна на
        объявление и журнал, поэтому она собирается здесь, а не на местах.
        """
        party = report[SIDE_PLAYERS]
        foes = report[SIDE_ENEMIES]
        who = "Отряд" if report["first"] == SIDE_PLAYERS else "Противники"
        return (f"Инициатива: отряд d20={party['roll']}{party['mod']:+d} "
                f"= {party['total']}, противники d20={foes['roll']}{foes['mod']:+d} "
                f"= {foes['total']}. {who} действует первым.")

    def intent_mark(self, unit_name):
        """« (отступает, спокоен)» для лога, или пустая строка.

        Намерение уже сверено с фактическим шагом в apply_enemy_moves, поэтому здесь
        только печать. Идёт в лог рядом с клеткой, а не отдельным каналом: тот, кто
        пишет прозу, должен прочитать манёвр и его смысл в одном месте, иначе снова
        начнёт домысливать — «отступил» превратится в «убежал в панике».
        """
        pair = self.enemy_intents.get(unit_name)
        return f" ({pair[0]}, {pair[1]})" if pair else ""

    def battle_model(self):
        """Имя модели для боевых запросов: тактик и построение поля.

        Настройка `battle_model` (secrets.json / DND_BATTLE_MODEL) по умолчанию ставит
        3.5 flash lite — решение пользователя по внешнему замеру (100/100 против 97/100
        у основной). Пустая настройка означает «та же, что основная», поэтому здесь
        просто возврат к self.model, а не отдельная ветка на вызовах.
        """
        return getattr(self.settings, "battle_model", "") or self.model

    def log_battle(self, text, replace_prefix=None):
        """Кладёт строку в лог боя текущего раунда. Пишется ТОЛЬКО во время боя.

        Отдельно от remember_mechanics, потому что у двух списков разный срок жизни:
        mechanics стирается в конце раунда (иначе рассказчику пересказывались бы одни и
        те же броски), а лог живёт всю схватку и служит памятью о ней. Часто одно и то же
        событие идёт в оба: как факт «этого раунда» и как строка истории боя.

        Проверка активности здесь, а не на местах: вызовов много, и забыть её в одном
        из них означало бы лог, который растёт в мирной сцене.
        """
        if not (self.state.get("battle") or {}).get("active"):
            return
        log_battle_line(self.state, self.state.get("round"), text,
                        replace_prefix=replace_prefix)

    def remember_mechanics(self, text):
        """Кладёт факт для промпта следующей генерации, с предохранителем по числу строк.

        Живёт в состоянии, а не в памяти сервера: перезапуск не должен терять броски,
        которые игроки уже увидели, иначе сцена после перезапуска разошлась бы с чатом.
        Обрезка и вытеснение старого — в state.clean_mechanics, чтобы предел был один.

        Сохраняет сразу. Иначе пришлось бы помнить про сейв в четырёх местах, откуда
        объявляется здоровье, и одно из них наверняка забылось бы: объявление уходит
        игрокам ПОСЛЕ save_state, потому что рассылка идёт вне блокировки.
        """
        self.state["mechanics"] = clean_mechanics(list(self.state.get("mechanics") or []) + [text])
        save_state(self.state)

    async def battle_cmd(self, writer, name, argument):
        """/battle start|end|move ИМЯ X Y — управление тактической картой.

        start: активирует карту (модель получает снимок в промпте).
        end: деактивирует.
        move: /battle move ИМЯ X Y — валидирует и перемещает юнита.
        """
        parts = argument.split()
        sub = parts[0] if parts else ""
        if sub == "start":
            srv_battle = self.state.setdefault("battle", default_battle())
            srv_battle["active"] = True
            # Поле помечается НЕготовым: промпт следующего раунда попросит модель его
            # построить. Ручной старт ничем не отличается от автоматического — иначе
            # хост получал бы пустую сетку без стен и врагов.
            srv_battle["ready"] = False
            srv_battle["walls"] = []
            srv_battle["terrain"] = {}
            self.map_attempts = 0
            # Противников на новом поле ещё нет: до их расстановки бой не заканчивается
            # сам по себе. См. battle_finished — без этого сброса ручной старт закрывался
            # бы первым же раундом, если прошлая схватка успела оставить признак.
            self.battle_had_foes = False
            # Павшие прошлой схватки в новую не переносятся: добыча за них уже выдана.
            srv_battle["fallen"] = []
            srv_battle["units"] = {n: u for n, u in (srv_battle.get("units") or {}).items()
                                   if u.get("is_player")}
            # Лог прошлой схватки в новую не переносится: он память ОБ ЭТОМ бое, и
            # «Гоблин убит» из позавчерашней стычки только запутал бы обе модели.
            self.state["battle_log"] = []
            # Игроки без позиции встают на карту: столбцом у левого края по центру
            # высоты. Врагов расставит модель блоком КАРТА, хост может добавить /enemy.
            newcomers = [pname for pname, pdata in self.state["players"].items()
                         if pname not in srv_battle["units"]
                         and isinstance(pdata, dict) and state_of(pdata) != DEAD]
            # Размер сетки — решение сервера, то же что при автоматическом старте.
            srv_battle["width"], srv_battle["height"] = suggest_grid(
                len(newcomers) + len(srv_battle["units"]))
            for pname, cell in zip(newcomers, player_start_cells(srv_battle,
                                                                 len(newcomers))):
                srv_battle["units"][pname] = {
                    "pos": cell, "is_player": True, "speed": BATTLE_DEFAULT_SPEED}
            placed = len(newcomers)
            # Инициатива кидается и здесь: ручной старт ничем не отличается от
            # автоматического, иначе бой от /battle start шёл бы вообще без порядка ходов.
            initiative = self.roll_battle_initiative(srv_battle)
            save_state(self.state)
            tail = f", игроков на карте: {placed}" if placed else ""
            await self.system(f"{name} начал бой на карте "
                              f"{srv_battle['width']}×{srv_battle['height']}{tail}. "
                              f"Поле построит рассказчик в следующем раунде.")
            await self.system(self.initiative_phrase(initiative))
        elif sub == "end":
            # Ручное завершение идёт тем же путём, что автоматическое: карта, инициатива,
            # счётчики и тип сцены снимаются в close_battle. Хост вправе закончить бой
            # при живых противниках — это его стол, и код ему не судья; в отличие от
            # модели, которой мирный тип при живых врагах не принимается.
            #
            # Добыча тут НЕ выдаётся, и это правило, а не пропуск: /battle end при живых
            # врагах — это отряд ушёл, а обыскивать тела под носом у живых противников
            # нельзя. Победа же по факту (все враги пали) идёт другим путём, через
            # close_if_won, и там добыча выдаётся до close_battle.
            calmed = self.close_battle()
            save_state(self.state)
            await self.system(f"{name} завершил бой на карте."
                              + (f" Тип сцены: {calmed}." if calmed else ""))
        elif sub == "move" and len(parts) >= 4:
            unit_name = parts[1]
            try:
                tx, ty = int(parts[2]), int(parts[3])
            except ValueError:
                await self.send(writer, {"type": "error",
                                         "message": "Формат: /battle move ИМЯ X Y"})
                return
            battle = self.state.get("battle", {})
            # Переставлять маркер можно СКОЛЬКО УГОДНО РАЗ, пока заявка не отправлена
            # (решение пользователя): позиция — часть заявки, а не отдельный поступок.
            # После заявки ход закрыт: иначе игрок правил бы расстановку, уже зная,
            # что заявили остальные.
            if unit_name in self.actions:
                await self.send(writer, {"type": "error",
                                         "message": f"{unit_name} уже заявил действие — "
                                                    f"позиция закрыта до конца раунда."})
                return
            # Якорь: позиция на начало ОТРЕЗКА движения. До действия это позиция начала
            # раунда, после действия — клетка, в которой действие случилось (см.
            # spend_action). Бюджет всегда считается от якоря и от ОСТАТКА клеток, иначе
            # повторные клики складывались бы в марш через всю карту, а удар в середине
            # хода возвращал бы полную скорость.
            unit = (battle.get("units") or {}).get(unit_name)
            if unit is None:
                await self.send(writer, {"type": "error",
                                         "message": f"{unit_name} не на карте."})
                return
            anchor = self.move_anchor.setdefault(unit_name, list(unit.get("pos") or [0, 0]))
            # Позиция на начало раунда запоминается ОТДЕЛЬНО от якоря и только раз:
            # по ней считается провоцированная атака («ушёл из-под меча»), а якорь
            # к концу раунда может уже переехать.
            self.round_origin.setdefault(unit_name, list(unit.get("pos") or [0, 0]))
            dash = "dash" in argument.lower()
            ok, reason = validate_move(battle, unit_name, [tx, ty], dash=dash,
                                       origin=anchor,
                                       budget=self.movement_left(unit_name),
                                       entity=(self.state.get("players") or {}).get(unit_name))
            if not ok:
                await self.send(writer, {"type": "error",
                                         "message": f"Ход отклонён: {reason}."})
                return
            apply_move(battle, unit_name, [tx, ty])
            self.moved_this_round[unit_name] = [tx, ty]
            # Перемещение — событие боя, и в лог оно идёт СРАЗУ, а не в конце раунда:
            # позиция могла бы понадобиться тактику уже сейчас (второй игрок ещё думает).
            # Строка ЗАМЕНЯЕТСЯ по префиксу с именем: игрок примеряет клетки сколько
            # угодно раз, и десять кликов не должны стать десятью строками об одном шаге.
            # Показывается путь «откуда → куда» от начала РАУНДА, а не от якоря: после
            # удара якорь переезжает, и путь от него выглядел бы как топтание на месте,
            # тогда как тактику нужно видеть именно сближение или отход.
            origin = self.round_origin.get(unit_name) or anchor
            dash_mark = " бегом" if dash else ""
            self.log_battle(f"{unit_name}: перешёл [{origin[0]},{origin[1]}] → "
                            f"[{tx},{ty}]{dash_mark}.",
                            replace_prefix=f"{unit_name}: перешёл ")
            save_state(self.state)
            # Рассылка без объявления в чат: примерка позиции — не событие, а
            # координация. Иначе десять кликов дали бы десять строк системных сообщений.
            await self.send_state()
        else:
            await self.send(writer, {"type": "error",
                                     "message": "Формат: /battle start|end|"
                                                "move ИМЯ X Y [dash]"})

    def battle_level(self, battle=None):
        """Уровень отряда для масштаба врагов: по тем, кто РЕАЛЬНО на поле.

        По участникам боя, а не по всем карточкам: игрок, вошедший в лобби и не
        вставший на карту, не должен делать противников злее. Ровно тот же принцип,
        по которому считается средний модификатор инициативы (side_average_mod).
        """
        battle = battle if isinstance(battle, dict) else (self.state.get("battle") or {})
        names = [name for name, unit in (battle.get("units") or {}).items()
                 if isinstance(unit, dict) and unit.get("is_player")]
        return party_level(self.state.get("players") or {}, names or None)

    async def enemy_cmd(self, writer, name, argument):
        """/enemy ИМЯ X Y [скорость] — поставить врага на карту (только хост).

        Враги живут только на карте: карточки в state["players"] у них нет. Но боевые
        числа с шага 3 у них есть, и берутся они из ТОГО ЖЕ источника, что при постройке
        поля (enemy_stats: бестиарий по имени, иначе таблица тиров). Иначе враг, которого
        хост поставил руками, был бы неуязвим — по нему нельзя было бы попасть, потому
        что бить некого.
        """
        if name != self.state.get("host"):
            await self.send(writer, {"type": "error",
                                     "message": "Ставить врагов может только хост."})
            return
        parts = argument.split()
        if len(parts) < 3:
            await self.send(writer, {"type": "error",
                                     "message": "Формат: /enemy ИМЯ X Y [скорость]"})
            return
        enemy_name = parts[0]
        try:
            tx, ty = int(parts[1]), int(parts[2])
        except ValueError:
            await self.send(writer, {"type": "error",
                                     "message": "Координаты — целые числа."})
            return
        speed = BATTLE_DEFAULT_SPEED
        if len(parts) >= 4:
            try:
                speed = max(1, int(parts[3]))
            except ValueError:
                pass
        battle = self.state.setdefault("battle", default_battle())
        if not battle.get("active"):
            await self.send(writer, {"type": "error",
                                     "message": "Бой не активен: сначала /battle start."})
            return
        width, height = battle.get("width", 20), battle.get("height", 20)
        if not (0 <= tx < width and 0 <= ty < height):
            await self.send(writer, {"type": "error",
                                     "message": f"Клетка вне карты {width}×{height}."})
            return
        stats = enemy_stats(enemy_name, level=self.battle_level(battle))
        # source остаётся в юните: добыча читает его, чтобы узнать пул врага, которого
        # нет в бестиарии (этап 23). Хост ставит врагов руками, и его противники не
        # должны быть беднее расставленных моделью.
        #
        # Природу (разумный/зверь) хост не называет, и незнакомое существо становится
        # ЗВЕРЕМ — то есть без снаряжения. Это то же умолчание, что при забытом третьем
        # слове модели, и по той же причине: не дать добычу лучше, чем дать неуместную.
        # Книжное существо природу знает само, поэтому «/enemy Гоблин» меч не теряет.
        battle["units"][enemy_name] = {"pos": [tx, ty], "is_player": False,
                                       "speed": speed, **stats}
        save_state(self.state)
        await self.system(f"{name} ставит {enemy_name} на [{tx}, {ty}] "
                          f"({stats['hp']} хп, КД {stats['ac']}).")
        await self.send_state()

    async def enemy_attacks(self):
        """Враги бьют игроков. Возвращает список объявлений, уже разосланных.

        Вызывается в разрешении раунда ПОСЛЕ ходов противников и ДО генерации прозы.
        «До прозы» — требование связности, то же, из-за которого спасброски уходят
        в промпт заранее: модель обязана знать, попал ли гоблин, ПРЕЖДЕ чем описывать
        его замах, иначе получается «гоблин взмахом поранил Аню» при механическом промахе.

        «После ходов» — исправление этапа 26. Раньше удары стояли первыми, и враг бил
        с клетки, в которую пришёл в ПРОШЛОМ раунде: подошёл — бьёт в следующем. Живая
        партия прочитала это как поломку, и справедливо: «когда они дошли до меня, они
        должны были ударить сразу, но этого не случилось». В 5e ход существа — это
        перемещение И действие, а не два раунда, поэтому подошедший враг бьёт тем же
        раундом, с той клетки, куда шагнул.

        Цель выбирает КОД, а не модель: ближайший достижимый игрок в сознании. Лежащих
        не добивают — в 5e это возможно, но в живой игре означает мгновенную смерть без
        шанса на помощь, а три раунда агонии существуют ровно для того, чтобы отряд успел.
        """
        battle = self.state.get("battle") or {}
        if not (battle.get("active") and battle.get("ready")):
            return []
        units = battle.get("units") or {}
        players = self.state.get("players") or {}
        done = []
        for foe_name, foe in list(units.items()):
            if foe.get("is_player") or not is_enemy_unit(foe) or blocks_actions(foe):
                continue
            ranged = bool(foe.get("ranged"))
            # Намерение ЭТОГО раунда: с этапа 26 ходы применяются раньше ударов, поэтому
            # слово и шаг относятся к одному ходу — враг, который только что ушёл в укрытие
            # или разорвал дистанцию, в рукопашную не бросается. Это единственное место,
            # где слово от модели ВЛИЯЕТ на механику, и влияние узкое: ближний боец
            # с намерением отхода не атакует. Дальнобойный стреляет из укрытия — для него
            # «держит дистанцию» и есть его работа.
            #
            # Соврать этим словом больше нельзя: verify_intent сверил его с фактическим
            # шагом, и «держит дистанцию» вплотную к герою уже превратилось в «атакует».
            # До той сверки враг получал право не бить, стоя в рукопашной, — ровно то,
            # на что пожаловалась живая партия.
            intent = (self.enemy_intents.get(foe_name) or (None, None))[0]
            if not ranged and intent in AWAY_INTENTS:
                continue
            reachable = []
            for target_name, unit in units.items():
                if not unit.get("is_player"):
                    continue
                target = players.get(target_name)
                if not isinstance(target, dict) or not can_act(target):
                    continue
                ok, _reason = can_attack(battle, foe.get("pos"), unit.get("pos"),
                                         foe, ranged)
                if ok:
                    reachable.append((cell_distance(foe.get("pos"), unit.get("pos")),
                                      target_name))
            if not reachable:
                # В журнал (этап 34), потому что это самое частое «а почему враг ничего
                # не сделал». В живой партии голем два раунда подряд получал от тактика
                # «сближается», но становился в трёх-пяти клетках от отряда, а рукопашная
                # достаёт на одну: молчаливый continue выглядел как сломанная механика,
                # хотя механика как раз работала. Уровень DEBUG: в бою таких строк по
                # одной на врага за раунд, и в обычном журнале они бы шумели.
                diag.debug(f"{foe_name}: бить некого — досягаемых целей нет "
                           f"({'дальний' if ranged else 'ближний'}, клетка {foe.get('pos')})")
                continue
            # Ближайший, при равенстве — первый по порядку юнитов. Детерминированно:
            # иначе один и тот же расклад давал бы разные цели в двух прогонах.
            reachable.sort(key=lambda pair: pair[0])
            distance, target_name = reachable[0]
            target = players[target_name]
            result = resolve_attack(foe, target, ranged=ranged, distance=distance)
            attack = result["attack"]
            weapon = "выстрел" if ranged else "удар"
            head = (f"{foe_name}, {weapon} по {target_name}: "
                    f"d20={attack['roll']}{attack['modifier']:+d} = {attack['total']} "
                    f"против КД {attack['dc']}")
            if not result["ok"]:
                tail = " — натуральная 1, промах" if attack["crit_fail"] else " — промах"
                await self.system(head + tail + ".")
                diag.info(head + tail)
                diag.count("промахов врагов")
                self.remember_mechanics(f"{foe_name} атаковал {target_name} и промахнулся "
                                        f"— опиши промах, раны у {target_name} нет.")
                self.log_battle(f"{foe_name}: {weapon} по {target_name} — промах.")
                done.append((foe_name, target_name, False))
                continue
            crit = " — КРИТ!" if result["critical"] else ""
            await self.system(f"{head}{crit} — попадание.")
            diag.info(f"{head}{crit} — попадание")
            await self.hurt_player(target_name, result["damage"], foe_name)
            done.append((foe_name, target_name, True))
        if done:
            save_state(self.state)
        return done

    def log_enemy_moves(self, moved_enemies, rejected_moves):
        """Записывает ходы противников в журнал боя и в диагностику хоста.

        Отдельным методом, потому что путей стало два: обычный раунд (ходы приехали в
        общей сцене) и разделённый бой (ходы приехали от тактика первым запросом).
        Формулировка обязана быть одна на оба — журнал читает комментатор, и «перешёл →»
        в одном случае против «сходил в» в другом означало бы, что проза зависит от того,
        каким путём шёл раунд.
        """
        for enemy_name, target in moved_enemies:
            diag.info(f"ХОД: {enemy_name} → {target}")
            # Ход врага в лог боя: без него следующий раунд не знает, что
            # противник только что обошёл отряд с фланга, и «внезапный» удар
            # из-за спины выглядел бы для рассказчика необъяснимым.
            #
            # Намерение и настроение идут В ЛОГЕ рядом с клеткой, а не отдельным
            # каналом. Это и есть ответ на «враг тактически отступил, а нейросеть
            # такая: враг в панике убегает»: тот, кто пишет прозу, читает
            # «отступает, спокоен» — уже сверенное кодом с фактическим шагом.
            self.log_battle(f"{enemy_name}: перешёл → [{target[0]},{target[1]}]"
                            f"{self.intent_mark(enemy_name)}.")
        # Враг, который остался на месте, но намерение назвал: «держит дистанцию»
        # с текущей клетки — законный ход, и рассказчику о нём знать надо.
        standing = set(self.enemy_intents) - {name for name, _ in moved_enemies}
        for enemy_name in sorted(standing):
            intent, mood = self.enemy_intents[enemy_name]
            self.log_battle(f"{enemy_name}: не сходил с места ({intent}, {mood}).")
        for enemy_name, reason in rejected_moves:
            diag.warn(f"ХОД отбит: {enemy_name} — {reason}")
        # Сколько врагов модель не упомянула вовсе. Это главный след жалобы
        # «за запрос двигался один враг»: промпт просит строку на каждого, и
        # расхождение видно хосту числом, а не по ощущению от картинки.
        battle_after = self.state.get("battle") or {}
        if battle_after.get("active") and battle_after.get("ready"):
            foes = [unit_name for unit_name, unit
                    in (battle_after.get("units") or {}).items()
                    if not unit.get("is_player")]
            named = {name for name, _ in moved_enemies} | \
                    {name for name, _ in rejected_moves}
            silent = [unit_name for unit_name in foes if unit_name not in named]
            if silent:
                diag.warn(f"ХОД: модель не назвала {len(silent)} из {len(foes)} "
                          f"врагов — {', '.join(silent)}")

    def battle_led(self):
        """Идёт ли бой на ГОТОВОМ поле: тогда раунд ведут двое — тактик и комментатор.

        Разделение включается только здесь и только в этом случае. Вне боя делить нечего,
        а в раунде, где бой ТОЛЬКО объявлен, поля ещё нет: сцену пишет обычный рассказчик,
        а поле достраивает build_battle_field отдельным запросом тактика.
        """
        battle = self.state.get("battle") or {}
        return bool(self.state.get("scene_type") == "бой" and battle.get("active")
                    and battle.get("ready"))

    async def run_tactician(self, actions, rolls, secret, roll_details, round_number):
        """Первый запрос боевого раунда: ходы противников. Возвращает, применял ли ходы.

        Идёт ДО комментатора и сразу пишет в журнал боя: комментатор рассказывает именно
        по журналу, поэтому шаг противника обязан быть записан раньше, чем собран его
        промпт. Иначе разделение бессмысленно — второй вызов не узнал бы, что случилось.

        Отказ тактика раунд не рушит: противники остаются на месте, бой продолжается.
        Второй моделью здесь НЕ добиваем (в отличие от комментатора): стоящий враг —
        понятный и почти безобидный исход, а лишний запрос стоит квоты.
        """
        thinking = BATTLE_THINKING_BUDGET
        scene, error, model = await self.ask_scene(
            prompt_builder.TACTICIAN, thinking, self.battle_model(), actions, rolls,
            secret, roll_details, round_number)
        if error or not scene:
            diag.warn(f"тактик раунда {round_number} не ответил: {error or 'пусто'}")
            await self.system("Тактик боя не ответил: противники остались на месте.")
            return False
        for warning in scene.get("warnings") or []:
            diag.warn(f"разметка тактика раунда {round_number}: {warning}")
        if scene.get("public"):
            # Тактика просили ответить одним блоком. Прозу из его ответа игрокам НЕ
            # показываем: рассказывает комментатор, и два рассказа об одном раунде —
            # это ровно тот разнобой, от которого уходили.
            diag.info(f"тактик раунда {round_number} написал прозу вне блока "
                      f"({len(scene['public'])} симв.) — отброшена")
        async with self.lock:
            moved, rejected = self.apply_enemy_moves(scene.get("moves") or [])
            self.log_enemy_moves(moved, rejected)
            save_state(self.state)
        if model and model != self.battle_model():
            diag.info(f"ходы противников написала резервная модель {model}")
        return True
