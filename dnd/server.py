import argparse
import asyncio
import json
import os
import random
import socket
import sys

try:
    import diag
except ImportError:
    class _NoDiag:
        setup = staticmethod(lambda *a, **k: None)
        path = staticmethod(lambda: None)
        info = warn = error = staticmethod(lambda *a: None)
        exception = staticmethod(lambda *a: None)
        install_hooks = staticmethod(lambda *a: None)
    diag = _NoDiag()

try:
    from . import net
    from . import prompt as prompt_builder
    from . import rules
    from .google_backend import (HOST, SceneError, fold_event, generate_scene, list_models,
                                 model_chain, pending_compression, request_text)
    from .config import load_config
    from .parse import match_name
    from .state import (_stat_code, CONDITION_CHARS, CONDITION_DEFAULT_ROUNDS,
                        CONDITION_ROUNDS_MAX, CONDITIONS_LIMIT, DEAD, DYING, GEAR_MISSING,
                        HP_DEAD,
                        HP_NOT_DYING, HP_NO_CHANGE,
                        HP_TOO_BIG, ITEM_AMBIGUOUS, ITEM_CHARS, ITEM_DUPLICATE, ITEM_FULL,
                        ITEM_MISSING, ITEM_TOO_MANY, PLAYER_TEXT_LIMITS, EVENT_TITLE_CHARS,
                        INVENTORY_LIMIT, KNOWLEDGE_LIMIT, STATS_BAD_CODE,
                        STATS_BAD_SET, STATS_BAD_VALUE, STATS_LOCKED, STATS_NO_OFFER,
                        STATS_NOT_SAVED, add_condition, add_gear, apply_death_save, apply_hp,
                        apply_items,
                        apply_main_stats, apply_stats, armor_class, can_act, clean_conditions, clean_gear, clean_place,
                        BATTLE_DEFAULT_SPEED, MOVE_CELL_TAKEN, roll_initiative,
                        SIDE_ENEMIES, SIDE_PLAYERS,
                        clean_mechanics, cast_spell, clean_private, class_profile,
                        ability_mod, apply_move, condition_line, conditions_line,
                        correct_scene_type,
                        effective_max_hp, find_gear_template, gear_line,
                        apply_map_block, MAP_BUILD_ATTEMPTS, player_start_cells,
                        reachable_cells, same_place, suggest_grid,
                        knowledge_for, load_state,
                        merge_knowledge, new_player, offer_stats, rounds_word, save_state,                         mana_max_for_level, SCENE_TYPES, clean_battle, default_battle,
                        set_hp, spellbook_view,
                        set_stat, stabilize, state_of, stats_line, tick_conditions,
                        trim_events, use_gear,
                        validate_move)
except ImportError:
    # Поддержка прямого запуска файла из каталога dnd.
    import net
    import prompt as prompt_builder
    import rules
    from google_backend import (HOST, SceneError, fold_event, generate_scene, list_models,
                                model_chain, pending_compression, request_text)
    from config import load_config
    from parse import match_name
    from state import (_stat_code, CONDITION_CHARS, CONDITION_DEFAULT_ROUNDS,
                       CONDITION_ROUNDS_MAX, CONDITIONS_LIMIT, DEAD, DYING, GEAR_MISSING,
                       HP_DEAD,
                       HP_NOT_DYING, HP_NO_CHANGE,
                       HP_TOO_BIG, ITEM_AMBIGUOUS, ITEM_CHARS, ITEM_DUPLICATE, ITEM_FULL,
                       ITEM_MISSING, ITEM_TOO_MANY, PLAYER_TEXT_LIMITS, EVENT_TITLE_CHARS,
                       INVENTORY_LIMIT, KNOWLEDGE_LIMIT, STATS_BAD_CODE,
                       STATS_BAD_SET, STATS_BAD_VALUE, STATS_LOCKED, STATS_NO_OFFER,
                       STATS_NOT_SAVED, add_condition, add_gear, apply_death_save, apply_hp,
                       apply_items,
                       apply_main_stats, apply_stats, armor_class, can_act, clean_conditions, clean_gear, clean_place,
                       apply_move, BATTLE_DEFAULT_SPEED, default_battle,
                       MOVE_CELL_TAKEN, roll_initiative,
                       SIDE_ENEMIES, SIDE_PLAYERS,
                       clean_mechanics, cast_spell, clean_private, class_profile,
                       ability_mod, clean_battle, mana_max_for_level,
                       condition_line, conditions_line,
                       correct_scene_type,
                       effective_max_hp, find_gear_template, gear_line,
                       apply_map_block, MAP_BUILD_ATTEMPTS, player_start_cells,
                       reachable_cells, same_place, suggest_grid,
                       knowledge_for, load_state,
                       merge_knowledge, new_player, offer_stats, rounds_word, save_state, SCENE_TYPES,
                       set_hp, spellbook_view,
                       set_stat, stabilize, state_of, stats_line, tick_conditions,
                       trim_events, use_gear,
                       validate_move)

LISTEN_HOST = "0.0.0.0"
PORT = int(os.getenv("DND_PORT", "8765"))
HELP_TEXT = ("/go начать раунд, не дожидаясь остальных (обычно он начинается сам, когда "
             "заявились все), /roll бросить d20, /secret ДЕЙСТВИЕ действие с тайным итогом, "
             "/use ПРЕДМЕТ использовать снаряжение (логика на сервере, один предмет за раунд), "
             "/desc ТЕКСТ описание персонажа, /traits ТЕКСТ характер, /skills ТЕКСТ умения, "
             "/mood ТЕКСТ настроение, /class ТЕКСТ класс персонажа, "
             "/cond ТЕКСТ навесить эффект себе, /cond нет снять все эффекты, "
             "/statroll кинуть характеристики заново, /stats СИЛ=12 ... сохранить раскладку, "
             "/main КОД [КОД] основные характеристики класса, "
             "/sheet своя карточка, /hp ИМЯ ЧИСЛО, "
             "/setstat ИМЯ КОД ЧИСЛО и /setmain ИМЯ КОД [КОД] — правка хоста после сохранения, "
             "/players, "
             "/aid ИМЯ помочь умирающему товарищу, "
             "/give ИМЯ ПРЕДМЕТ выдать предмет, /drop ПРЕДМЕТ выбросить свой, /inv своя сумка, "
             "/givegear ИМЯ ПРЕДМЕТ [N] выдать снаряжение (хост), "
             "/difficulty НИЗКАЯ|СРЕДНЯЯ|ВЫСОКАЯ порог успеха d20 для всех проверок, "
             "/cast ЗАКЛИНАНИЕ применить заклинание, /xp ЧИСЛО [ИМЯ] дать опыт, "
             "/think ЧИСЛО уровень рассуждений модели (0=выкл, 512=средне), "
              "/battle start|end|move ИМЯ X Y — тактическая карта, "
              "/enemy ИМЯ X Y [скорость] — враг на карту (хост), "
             "/тип (/type) БОЙ|ТОРГОВЛЯ|ПОКОЙ тип сцены вручную (обычно её ставит рассказчик), "
             "/know ТЕКСТ записать в свой журнал, /knowledge что записано, /forget НОМЕР, "
             "/event НАЗВАНИЕ свернуть законченную арку, /events что уже свёрнуто, "
             "/premise ТЕКСТ задать завязку, /context показать контекст, /help, /quit")
# Команды, которыми игрок правит собственную карточку. Чужую править нельзя: имя берётся
# из соединения, а не из аргумента, поэтому подставить чужого персонажа невозможно.
# mood задаёт только игрок: ROLE запрещает рассказчику решать, что персонаж чувствует.
# class_name — обычное текстовое поле карточки: слова ничего не решают, поэтому правится
# всегда, в отличие от main_stats, которые запираются вместе с характеристиками.
#
# /cond здесь БОЛЬШЕ НЕТ: conditions стало списком эффектов со сроками, и общая правка
# «заменить поле текстом» для него не годится. У команды свой обработчик condition_cmd.
SHEET_COMMANDS = {"/desc": ("description", "Описание"),
                  "/traits": ("traits", "Характер"),
                  "/skills": ("skills", "Умения"),
                  "/mood": ("mood", "Настроение"),
                  "/class": ("class_name", "Класс")}
# Что разрешено персонажу без сознания. Правка карточки — метаданные о персонаже,
# а не его поступок: описание и характер игрок вправе дописывать всегда. /roll ничего
# не меняет и остаётся настольным инструментом. /go разрешён ВСЕМ намеренно: иначе
# одинокий умирающий игрок не смог бы прокрутить собственные спасброски, и игра встала бы
# насмерть — механика оказалась бы сильнее людей за столом. Автозапуск раунда этого случая
# не покрывает: заявок у лежащего нет по правилам, значит и «все заявились» не наступит.
#
# Запрещены: свободный текст (заявка действия), /secret, /aid и /drop. Первые три —
# поступки персонажа, а /drop потому, что достать вещь из сумки без сознания нельзя.
# Хостовые команды (/hp, /give, /know, /premise, /event) остаются: они про стол, а не
# про персонажа, и отбивать их значило бы наказывать человека за состояние его героя.
# /use в этом списке НАМЕРЕННО НЕТ. Использовать предмет — поступок: без сознания
# зелье не выпить, верёвку не удержать. Отказ придёт от allowed() с объяснением состояния.
# SHEET_COMMANDS входят через COMMAND_META (все карточные поля разрешены лежащему).
# Версия протокола сервер→клиент. Растёт при изменениях схемы state/сообщений; клиент,
# увидев чужой номер, предупредит в журнале, что сборки разъехались — вместо тихих
# «у друга всё видно, а у меня пусто».
PROTO_VERSION = 16
# Пределы, которые клиент должен знать до ввода, одним сообщением с числами. Схему полей
# сервер НЕ присылает — но без чисел клиент разрешит 400 символов, сервер молча обрежет
# до 120, и игрок потеряет хвост, не поняв почему.
LIMITS_MESSAGE = {"type": "limits",
                  "proto": PROTO_VERSION,
                  "limits": dict(PLAYER_TEXT_LIMITS),
                  "name_limit": 32,
                  "stat_min": rules.STAT_MIN,
                  "stat_max": rules.STAT_MAX,
                  "stat_sets": rules.STAT_SETS,
                  "main_max": rules.MAIN_STATS_MAX,
                  "proficiency": rules.PROFICIENCY_BONUS,
                  "condition_chars": CONDITION_CHARS,
                  "conditions_max": CONDITIONS_LIMIT,
                  "codes": list(rules.STAT_CODES)}
# Чем игрок обозначает «снять всё»: /cond нет. Рассказчику это больше не нужно — эффекты
# он только навешивает, снимает их код по истечении срока.
CONDITION_CLEARED = {"нет", "ничего", "нету", "здоров", "здорова", "норма", "нормально", "-", "—"}
# Потолок размышлений в бою. Замер (MEASUREMENTS) показал, что бюджет — это потолок,
# а не заказ: при 512 модель израсходовала 123 токена мыслей, то есть бой шёл почти
# без размышлений. 1024 дал 937 токенов — настоящую работу за тот же лимит вывода.
BATTLE_THINKING_BUDGET = 1024
# Потолок вне боя (решение пользователя). Раньше здесь стоял ноль ради экономии, но замер
# показал, что 512 — это ~123 токена мыслей, то есть цена связности мизерная: лимит вывода
# от такого бюджета даже не поднимается (`output_limit` берёт максимум с настройкой хоста,
# а 900 + 512 меньше 3500). Мысли в контекст не входят и в историю не пишутся, так что
# накопления тоже нет.
#
# Чего этот бюджет НЕ обещает: связность вне боя замером не проверена. Известно только,
# что расход мал и лимит вывода не страдает; выигрыш в качестве прозы — предположение.
PEACE_THINKING_BUDGET = 512
# Клиенту нужны только эти поля. История и конспект — серверный контекст для модели;
# рассылать их значит гонять сотни килобайт каждому игроку каждый раунд.
# options убраны вместе с блоком ДЕЙСТВИЯ: варианты «что попробовать» модель больше
# не пишет, а старое поле в сейве отбрасывается при нормализации.
CLIENT_FIELDS = ("round", "story", "players", "premise", "scene_type", "battle")


# ЕДИНАЯ ТАБЛИЦА КОМАНД: ключевое слово -> разрешено ли лежачему.
# Единственный источник для трёх мест сразу: подсказчика опечаток (KNOWN_COMMANDS),
# списка разрешённого без сознания (UNCONSCIOUS_ALLOWED) и проверки покрытия справки
# в stage15_test (диспетчер handle обязан знать каждую команду отсюда, а справка —
# упоминать каждую). До таблицы эти места вели вручную и уже разъезжались: /тип был
# в диспетчере, но подсказчик о нём не знал.
COMMAND_META = {
    "/go": True, "/roll": True, "/secret": False, "/use": False,
    "/give": True, "/givegear": True, "/drop": False, "/inv": True,
    "/desc": True, "/traits": True, "/skills": True, "/mood": True,
    "/class": True, "/cond": True,
    "/statroll": True, "/stats": True, "/main": True,
    "/setstat": True, "/setmain": True, "/sheet": True,
    "/hp": True, "/aid": False, "/players": True,
    "/know": True, "/knowledge": True, "/forget": True,
    "/event": True, "/events": True,
    "/premise": True, "/context": True, "/difficulty": True,
    "/тип": True, "/type": True,
    "/cast Заклинание": False, "/xp ЧИСЛО [ИМЯ]": True,
    "/think ЧИСЛО": True,
    "/battle start|end|move ИМЯ X Y": True,
    "/enemy ИМЯ X Y [скорость]": True,
    "/help": True, "/quit": True,
}
KNOWN_COMMANDS = tuple(COMMAND_META)
# Что разрешено персонажу без сознания. Правка карточки — метаданные о персонаже,
# а не его поступок; /roll ничего не меняет; /go разрешён ВСЕМ намеренно: иначе
# одинокий умирающий не прокрутит свои спасброски (автозапуск этого случая не
# покрывает: заявок у лежащего нет по правилам). /use здесь НАМЕРЕННО НЕТ: выпить
# зелье — поступок. Хостовые команды остаются: они про стол, а не про персонажа.
UNCONSCIOUS_ALLOWED = {keyword for keyword, allowed in COMMAND_META.items() if allowed}


def _distance(first, second):
    """Расстояние Левенштейна для подсказки ближайшей команды. Локальная копия: зависеть
    от приватной функции парсера ради десяти строк — плохой обмен."""
    if first == second:
        return 0
    previous = list(range(len(second) + 1))
    for index, left in enumerate(first, 1):
        current = [index]
        for position, right in enumerate(second, 1):
            current.append(min(previous[position] + 1, current[position - 1] + 1,
                               previous[position - 1] + (left != right)))
        previous = current
    return previous[-1]


def nearest_commands(raw):
    """До трёх известных команд, похожих на опечатку. Без совпадений — пусто."""
    word = raw.strip().lower().replace("ё", "е")
    if not word:
        return []
    scored = []
    for known in KNOWN_COMMANDS:
        candidate = known.lower().replace("ё", "е")
        distance = _distance(word.lstrip("/"), candidate.lstrip("/"))
        if distance <= 2:
            scored.append((distance, known))
    scored.sort()
    return [name for _score, name in scored[:3]]


def _squash(name):
    """Имя без пробелов и регистра: «Прислужник2» и «Прислужник 2» — одно и то же.

    Нужно ходам врагов. Обычная лестница match_name здесь ошибается ПРЕДСКАЗУЕМО:
    у «Прислужник2» единственное совпадение по подстроке — «Прислужник» (его имя
    целиком входит в написанное), то есть ход второго прислужника молча уезжал первому.
    Номер в имени противника несёт смысл, и терять его нельзя, поэтому сначала
    сравниваем без пробелов, а к лестнице сходства идём только потом.
    """
    return "".join(str(name or "").split()).casefold()


def enemy_unit_name(units, raw_name):
    """Имя юнита на карте по тому, как его написала модель. None — не нашлось.

    Ступени: точное имя, затем имя без пробелов, затем обычная лестница match_name.
    Сопоставляется ТОЛЬКО с неигроками: опечатка в имени врага не имеет права указать
    на фигуру игрока — её двигают лишь сами игроки.
    """
    if isinstance(units.get(raw_name), dict) and not units[raw_name].get("is_player"):
        return raw_name
    foes = [name for name, unit in (units or {}).items()
            if isinstance(unit, dict) and not unit.get("is_player")]
    squashed = _squash(raw_name)
    exact = [name for name in foes if _squash(name) == squashed]
    if len(exact) == 1:
        return exact[0]
    return match_name(str(raw_name or ""), foes)


class GameServer:
    def __init__(self, model, settings=None):
        self.clients = {}
        self.actions = {}
        # Игроки, чью заявку рассказчик должен отыграть в личном блоке (/secret).
        self.secret = set()
        # Соединения, вытесненные переподключением под тем же именем. Нужны, чтобы их
        # завершение не объявляло «отключился» про игрока, который только что вошёл.
        self.displaced = set()
        self.lock = asyncio.Lock()
        self.state = load_state()
        self.model = model
        self.settings = settings or load_config()
        self.resolving = False
        self.compressing = False
        # Снаряжение, использованное в текущем раунде: {имя игрока: имя предмета}.
        # Правило пользователя: за один ход — не больше одного предмета, на любой вид,
        # включая безлимитную верёвку. Живёт в памяти, как и заявки: раунд без /go-истории
        # перезапуска не переживает, и это нормально.
        self.gear_used = {}
        # Юниты, переместившиеся в текущем раунде: {имя: [x, y]}.
        # Один ход перемещения за раунд, без исключений. Сбрасывается началом раунда.
        self.moved_this_round = {}
        # Позиция каждого юнита на начало раунда: бюджет хода считается от неё,
        # сколько бы раз игрок ни переставлял маркер до отправки заявки.
        self.move_anchor = {}
        # Сколько раз подряд просили у модели карту и не получили годной. Живёт
        # в памяти сервера, а не в сейве: это счётчик текущего боя.
        self.map_attempts = 0

    async def send(self, writer, message):
        writer.write((json.dumps(message, ensure_ascii=False) + "\n").encode())
        await writer.drain()

    async def broadcast(self, message):
        for writer in list(self.clients):
            try:
                await self.send(writer, message)
            except Exception:
                self.clients.pop(writer, None)

    async def system(self, text):
        await self.broadcast({"type": "system", "message": text})

    def state_for(self, name):
        """Состояние для одного игрока: общая сцена плюс только его личный текст.

        Фильтрация делается здесь, а не в клиенте. Не ради стойкости — транспорт всё равно
        без TLS, — а потому что так проще: клиент, который не получил чужого текста,
        не может его случайно показать.
        """
        view = {key: self.state.get(key) for key in CLIENT_FIELDS}
        view["history_rounds"] = len(self.state.get("history", []))
        # Только счётчик. Текст событий игрокам не уходит: сжатие сохраняет атрибуцию тайн
        # («только Аня знает»), то есть шкала событий — это текст мастера, а не отряда.
        view["events_count"] = len(self.state.get("events") or [])
        # Свой использованный за раунд предмет: клиент гасит кнопки снаряжения до конца хода.
        view["gear_used"] = self.gear_used.get(name, "")
        # Достижимые клетки считает СЕРВЕР и присылает готовым списком. Клиент не
        # импортирует dnd (инвариант), а дублировать геометрию диагоналей и местности
        # в двух реализациях — верный способ показать игроку клетку, по которой
        # придёт отказ. Один источник правил, клиент только рисует.
        battle_now = self.state.get("battle") or {}
        if battle_now.get("active") and name in (battle_now.get("units") or {}) \
                and name not in self.actions:
            # От якоря, а не от текущей позиции: подсветка обязана оставаться той же,
            # пока игрок примеряет разные клетки, — иначе радиус «ехал» бы за маркером
            # и следующий клик уводил дальше разрешённого.
            anchor = self.move_anchor.get(name)
            view["reach"] = [[x, y] for (x, y) in
                             reachable_cells(battle_now, name, origin=anchor)]
        else:
            view["reach"] = []
        view["private"] = (self.state.get("private") or {}).get(name, "")
        # Факты тоже фильтруются по адресату: иначе список закреплённых тайн выдал бы,
        # что известно соседу.
        view["knowledge"] = knowledge_for(self.state.get("knowledge"), name)
        # Производные статы считает сервер и рассылает готовыми: у клиента нет доступа
        # к правилам, и дублировать формулы в двух местах — верный способ разъехаться.
        players_view = {}
        for pname, player in (view.get("players") or {}).items():
            if isinstance(player, dict):
                enriched = dict(player)
                enriched["eff_max_hp"] = effective_max_hp(player)
                enriched["ac"] = armor_class(player)
                players_view[pname] = enriched
            else:
                players_view[pname] = player
        view["players"] = players_view
        # Разложенный spellbook ТОЛЬКО адресата: каталог заклинаний, стоимости кругов
        # и уровни открытия знает лишь сервер (клиент не импортирует dnd). Клиент рисует
        # витрину «Скиллы» из этого списка, доступность по манне считает сам. Чужие
        # книги не шлём — вкладка показывает только свои способности.
        me = (self.state.get("players") or {}).get(name)
        view["spellbook"] = spellbook_view(me) if isinstance(me, dict) else []
        return view

    async def send_state(self, writer=None):
        """Состояние собирается под каждого получателя, поэтому broadcast здесь не годится."""
        for target in ([writer] if writer is not None else list(self.clients)):
            message = {"type": "state", "state": self.state_for(self.clients.get(target, ""))}
            try:
                await self.send(target, message)
            except Exception:
                self.clients.pop(target, None)

    async def send_scene(self, public, private, model):
        """Общий блок всем, личный — только адресату."""
        for target in list(self.clients):
            message = {"type": "scene", "story": public, "model": model,
                       "private": private.get(self.clients[target], "")}
            try:
                await self.send(target, message)
            except Exception:
                self.clients.pop(target, None)

    @staticmethod
    async def close_writer(writer):
        # Разрыв на стороне клиента не должен превращаться в traceback сервера.
        try:
            writer.close()
            await writer.wait_closed()
        except Exception:
            pass

    async def add_client(self, reader, writer):
        name = None
        try:
            await self.send(writer, {"type": "hello", "message": "Введите имя персонажа:"})
            line = await reader.readline()
            if not line:
                return
            greeting = json.loads(line)
            raw_name = greeting.get("name") if isinstance(greeting, dict) else None
            name = (str(raw_name)[:32].strip() if raw_name else "") or "Игрок"
            async with self.lock:
                # Одно имя — одно соединение. Иначе self.actions[name] у двух тёзок
                # затирается: игрок видит «записал действие», а в раунд уходит текст соседа.
                # Вытесняем старое соединение, а не отбиваем новое: при обрыве связи сервер
                # узнаёт о смерти сокета не сразу, и отбивка не пускала бы игрока обратно.
                stale = [old for old, existing in self.clients.items() if existing == name]
                for old in stale:
                    self.clients.pop(old, None)
                    self.displaced.add(old)
                self.clients[writer] = name
                player = self.state["players"].setdefault(name, new_player())
                # Набор на раскладку кидается при входе, если персонаж ещё не сохранял
                # характеристики: окно открывается с готовыми числами, без лишнего круга
                # по сети. Переброс до сохранения — кнопкой окна (/statroll).
                if not player.get("stats") and not player.get("stat_offer"):
                    offer_stats(player)
                save_state(self.state)
            for old in stale:
                # Ввод-вывод вне блокировки: закрытие сокета не должно держать остальных.
                try:
                    await self.send(old, {"type": "error",
                                          "message": f"Твоё подключение под именем «{name}» вытеснено "
                                                     f"новым. Если это не переподключение, "
                                                     f"договоритесь о разных именах."})
                except Exception:
                    pass
                await self.close_writer(old)
            await self.send_state(writer)
            await self.system(f"{name} подключился.")
            # Пределы длины и границы характеристик едут ПОСЛЕ объявления: у рукопожатия
            # есть контракт «состояние, затем system», на который завязаны наборы проверок.
            # Клиент принимает limits в любой момент и пересчитывает окно сам.
            await self.send(writer, LIMITS_MESSAGE)
            while line := await reader.readline():
                try:
                    message = json.loads(line)
                except ValueError:
                    await self.send(writer, {"type": "error", "message": "Не разобрал сообщение."})
                    continue
                if isinstance(message, dict):
                    try:
                        await self.handle(writer, name, message)
                    except (ConnectionError, OSError):
                        raise
                    except Exception as error:
                        # Баг в обработчике не должен выкидывать игрока из игры.
                        print(f"ошибка обработки команды от {name}: {type(error).__name__}: {error}")
                        await self.send(writer, {"type": "error",
                                                 "message": "Внутренняя ошибка сервера, команда не выполнена."})
        except (ConnectionError, OSError):
            pass
        except Exception as error:
            print(f"ошибка в соединении {name or '?'}: {type(error).__name__}: {error}")
        finally:
            self.clients.pop(writer, None)
            # Вытесненное соединение молчит: игрок под этим именем уже в игре,
            # объявлять его отключение значит врать остальным.
            displaced = writer in self.displaced
            if name and not displaced:
                await self.system(f"{name} отключился.")
            self.displaced.discard(writer)
            await self.close_writer(writer)
            # Уход игрока может оказаться последним, чего ждал стол: раунд без кнопки
            # «Завершить» иначе повис бы до чьей-нибудь новой заявки или ручного /go.
            # Вытеснение сюда не считается: игрок под этим именем остался за столом.
            if not displaced:
                await self.maybe_resolve()

    def pending_names(self):
        """Кто ещё не заявил действие в этом раунде.

        Считаются только ПОДКЛЮЧЁННЫЕ игроки, которые МОГУТ действовать. Оба условия
        обязательны, иначе раунд повис бы навсегда: отключившийся не заявит ничего,
        а лежащему без сознания заявка запрещена правилами.

        Имя берётся из self.clients, а не из state["players"]: в состоянии остаются все,
        кто когда-либо входил, и ушедший месяц назад игрок блокировал бы стол.
        """
        waiting = []
        for name in dict.fromkeys(self.clients.values()):
            if not name or name in self.actions:
                continue
            if can_act(self.state["players"].get(name, {})):
                waiting.append(name)
        return waiting

    async def maybe_resolve(self):
        """Запускает раунд, когда все, кто мог заявиться, заявились.

        Это замена кнопке «Завершить раунд». Раньше раунд начинался только по /go, и это
        был лишний шаг: игроки всё равно жали её сразу, как только отправлял последний.

        Условие ровно одно — пустой список ожидающих при непустых заявках. Кубики,
        спасброски и порядок рассылки не меняются вовсе: вся работа по-прежнему в
        resolve_round, а здесь только решение «пора».

        Молча ничего не делает, если не пора: это фоновая проверка после каждой заявки,
        и объявлять «ещё не все» на весь стол значило бы спамить чат.
        """
        if self.resolving or not self.actions or self.pending_names():
            return
        await self.resolve_round(auto=True)

    async def handle(self, writer, name, message):
        command = str(message.get("command", "")).strip()
        if not command:
            return
        if not await self.allowed(writer, name, command):
            return
        if command == "/go":
            await self.resolve_round()
        elif command == "/roll":
            await self.broadcast({"type": "chat", "message": f"{name} бросает d20: {random.randint(1, 20)}"})
        elif command.startswith("/hp "):
            await self.set_health(writer, name, command)
        elif command.partition(" ")[0] == "/aid":
            await self.aid(writer, name, command.partition(" ")[2])
        elif command == "/players":
            await self.send_state(writer)
        elif command.partition(" ")[0] in SHEET_COMMANDS:
            await self.edit_sheet(writer, name, command)
        elif command.partition(" ")[0] == "/cond":
            await self.condition_cmd(writer, name, command.partition(" ")[2])
        elif command == "/sheet":
            await self.send(writer, {"type": "system", "message": self.sheet_report(name)})
        elif command == "/statroll":
            await self.stat_roll(writer, name)
        elif command.partition(" ")[0] == "/stats":
            await self.stats_save(writer, name, command.partition(" ")[2])
        elif command.partition(" ")[0] == "/main":
            await self.main_stats_cmd(writer, name, command.partition(" ")[2])
        elif command.partition(" ")[0] == "/setstat":
            await self.set_stat_cmd(writer, name, command.partition(" ")[2])
        elif command.partition(" ")[0] == "/setmain":
            await self.set_main_cmd(writer, name, command.partition(" ")[2])
        elif command.partition(" ")[0] == "/give":
            await self.give_item(writer, name, command.partition(" ")[2])
        elif command.partition(" ")[0] == "/use":
            await self.use_item(writer, name, command.partition(" ")[2])
        elif command.partition(" ")[0] == "/givegear":
            await self.give_gear(writer, name, command.partition(" ")[2])
        elif command.partition(" ")[0] == "/drop":
            await self.drop_item(writer, name, command.partition(" ")[2])
        elif command == "/inv":
            await self.send(writer, {"type": "system", "message": self.inventory_report(name)})
        elif command.partition(" ")[0] == "/secret":
            text = command.partition(" ")[2].strip()
            if not text:
                await self.send(writer, {"type": "error",
                                         "message": "Формат: /secret ДЕЙСТВИЕ. Итог такого "
                                                    "действия рассказчик сообщит только тебе."})
                return
            self.actions[name] = text
            self.secret.add(name)
            # Наружу, как и для обычной заявки, уходит только факт: сам текст никто не видит.
            await self.system(f"{name} записал тайное действие. {self.waiting_line()}")
            await self.maybe_resolve()
        elif command.partition(" ")[0] == "/know":
            await self.add_fact(writer, name, command.partition(" ")[2])
        elif command == "/knowledge":
            await self.send(writer, {"type": "system", "message": self.knowledge_report(name)})
        elif command.partition(" ")[0] == "/forget":
            await self.forget_fact(writer, name, command.partition(" ")[2])
        elif command.partition(" ")[0] == "/event":
            await self.close_event(writer, name, command.partition(" ")[2])
        elif command == "/events":
            await self.send(writer, {"type": "system", "message": self.events_report()})
        elif command.startswith("/premise"):
            text = command[len("/premise"):].strip()[:600]
            if not text:
                await self.send(writer, {"type": "system",
                                         "message": f"Завязка сейчас: {self.state.get('premise') or 'не задана'}"})
                return
            self.state["premise"] = text
            save_state(self.state)
            await self.system(f"{name} задал завязку приключения.")
            await self.send_state()
        elif command.partition(" ")[0] == "/context":
            await self.send(writer, {"type": "system", "message": self.context_report()})
        elif command.partition(" ")[0] == "/think":
            await self.set_thinking(writer, name, command.partition(" ")[2])
        elif command.partition(" ")[0] == "/difficulty":
            await self.set_difficulty(writer, name, command.partition(" ")[2])
        elif command.partition(" ")[0] in ("/тип", "/type"):
            await self.set_scene_type(writer, name, command.partition(" ")[2])
        elif command.partition(" ")[0] == "/battle":
            await self.battle_cmd(writer, name, command.partition(" ")[2])
        elif command.partition(" ")[0] == "/enemy":
            await self.enemy_cmd(writer, name, command.partition(" ")[2])
        elif command.partition(" ")[0] == "/cast":
            await self.cast_spell_cmd(writer, name, command.partition(" ")[2])
        elif command.partition(" ")[0] == "/xp":
            await self.grant_xp(writer, name, command.partition(" ")[2])
        elif command == "/help":
            await self.send(writer, {"type": "system", "message": HELP_TEXT})
        elif command == "/quit":
            await self.close_writer(writer)
        elif command.startswith("/"):
            # Живой сейв: «/gevigear» вместо «/givegear» ушёл рассказчику как действие,
            # и он «сломал» зелье, которого механически не было. Слеш — это явное намерение
            # отдать команду; несостоявшаяся команда обязана вернуться ошибкой с подсказкой,
            # а не превращаться в художественное действие с чужими последствиями.
            hint = nearest_commands(command.partition(" ")[0])
            extra = f" Похожие команды: {', '.join(hint)}." if hint else ""
            await self.send(writer, {"type": "error",
                                     "message": f"Не знаю команду «{command.partition(' ')[0]}»."
                                                f"{extra} Весь список: /help."})
            return
        else:
            self.actions[name] = command
            await self.system(f"{name} записал действие. {self.waiting_line()}")
            # Раунд запускается САМ, когда заявились все, кто мог. Проверка идёт после
            # объявления: игрок должен увидеть, что его заявка принята, даже если сцена
            # начнёт генерироваться в ту же секунду.
            await self.maybe_resolve()

    def waiting_line(self):
        """«Ждём: Борис» или «Раунд пошёл.» — хвост объявления о принятой заявке.

        Нужен, потому что без кнопки «Завершить раунд» игрок иначе не понимает, чего ждёт
        стол: раньше ответом было «жми /go», теперь — «ждём вот этих людей».
        """
        waiting = self.pending_names()
        if not waiting:
            return "Раунд пошёл."
        return "Ждём: " + ", ".join(waiting) + ". Раунд начнётся сам или по /go."

    def _difficulty_dc(self):
        """Порог успеха d20 по текущей сложности. Один метод на все проверки: спасброски,
        помощь и будущие виды обязаны читать порог ОТСЮДА, иначе уровни разъедутся —
        и на «высокой» кто-то продолжит проходить с десяткой."""
        word = str(self.state.get("difficulty") or "").strip().lower().replace("ё", "е")
        return int(rules.DIFFICULTIES.get(word, rules.DEATH_SAVE_DC))

    async def set_thinking(self, writer, name, argument):
        """/think ЧИСЛО — установить thinking-бюджет модели.

        Больше размышлений = точнее тактика и геометрия на карте, но дороже по токенам.
        Ноль означает не «выключить», а «решай по типу сцены»: в бою тогда действует
        BATTLE_THINKING_BUDGET, вне боя — PEACE_THINKING_BUDGET. Отдельного «выключить
        насовсем» нет намеренно: на карте без размышлений модель считает дистанции хуже,
        а вне боя размышления почти ничего не стоят.

        Число — потолок, а не заказ: по замеру при 512 модель тратила ~120 токенов мыслей,
        при 1024 — ~940. Ставить меньше 512 смысла нет, это почти ноль.
        """
        word = argument.strip()
        if not word.lstrip("-").isdigit():
            await self.send(writer, {"type": "error",
                                     "message": "Формат: /think ЧИСЛО "
                                                "(0 = по типу сцены, 512, 1024, 2048)."})
            return
        budget = max(0, int(word))
        self.state["thinking_budget"] = budget
        save_state(self.state)
        label = (f"по типу сцены (в бою {BATTLE_THINKING_BUDGET}, "
                 f"вне боя {PEACE_THINKING_BUDGET})" if budget == 0
                 else f"потолок {budget}")
        await self.system(f"{name} установил рассуждения: {label}.")
        await self.send_state()

    async def set_difficulty(self, writer, name, argument):
        """/difficulty НИЗКАЯ|СРЕДНЯЯ|ВЫСОКАЯ — порог успеха d20 для всей партии.

        Меняется одним игроком намеренно: проект доверяет столу (/hp тоже доступен всем),
        а делить игроков на хоста и подчинённых в интерфейсе нечем. Сложность живёт
        в состоянии, то есть переживает перезапуск и действует на все проверки кода:
        спасброски от смерти, /aid, будущие виды.
        """
        word = " ".join(argument.split()).lower().replace("ё", "е")
        if not word:
            current = self.state.get("difficulty")
            await self.send(writer, {"type": "system",
                                     "message": f"Сложность сейчас: {current} "
                                                f"(проверки с {self._difficulty_dc()}+). "
                                                f"Варианты: низкая, средняя, высокая."})
            return
        if word not in rules.DIFFICULTIES:
            await self.send(writer, {"type": "error",
                                     "message": f"Не знаю сложность «{argument}». "
                                                f"Варианты: низкая (7+), средняя (10+), "
                                                f"высокая (14+)."})
            return
        if word == self.state.get("difficulty"):
            await self.send(writer, {"type": "system",
                                     "message": f"Сложность уже {word}."})
            return
        self.state["difficulty"] = word
        save_state(self.state)
        await self.system(f"{name} установил сложность «{word}»: "
                          f"проверки d20 проходят с {rules.DIFFICULTIES[word]}+. "
                          f"Спасброски от смерти тоже.")
        await self.send_state()

    async def set_scene_type(self, writer, name, argument):
        """/тип ТИП — ручное переопределение типа события. Аварийный люк.

        Штатно тип помечает сама модель маркером ### ТИП:, и сервер его признаёт. Команда
        нужна на случай, когда модель застряла в чужом типе (пишет боевые сцены после
        конца боя) — тогда хост перекручивает вручную, не дожидаясь следующей разметки.
        """
        word = " ".join(argument.split())
        canonical = correct_scene_type(word) if word else None
        if not word:
            current = self.state.get("scene_type")
            await self.send(writer, {"type": "system",
                                     "message": f"Тип сцены сейчас: {current}. "
                                                f"Варианты: {', '.join(SCENE_TYPES)}. "
                                                f"Модель обычно ставит его сама."})
            return
        if canonical is None:
            await self.send(writer, {"type": "error",
                                     "message": f"Не знаю тип «{word}». "
                                                f"Варианты: {', '.join(SCENE_TYPES)}."})
            return
        if canonical == self.state.get("scene_type"):
            await self.send(writer, {"type": "system",
                                     "message": f"Тип сцены уже «{canonical}»."})
            return
        self.state["scene_type"] = canonical
        save_state(self.state)
        await self.system(f"{name} установил тип сцены: {canonical}.")
        await self.send_state()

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
        """
        battle = self.state.get("battle") or {}
        if not (battle.get("active") and battle.get("ready")):
            return [], []
        units = battle.get("units") or {}
        applied, rejected = [], []
        pending = []
        for move in moves or []:
            raw_name = move.get("name")
            pos = move.get("pos")
            if not isinstance(pos, (list, tuple)) or len(pos) < 2:
                rejected.append((raw_name, "нет клетки"))
                continue
            name = enemy_unit_name(units, raw_name)
            unit = units.get(name) if name else None
            if not isinstance(unit, dict):
                # Юнита нет вовсе, либо написанное имя указало на игрока — фигуры
                # игроков модель не двигает, их переставляют сами игроки.
                rejected.append((raw_name, "нет такого врага на карте"))
                continue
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

    async def allowed(self, writer, name, command):
        """Может ли этот игрок сейчас отдать эту команду. Отказ уже отправлен.

        Единственный отказ игроку во всём проекте, который является ЧАСТЬЮ ПРАВИЛ,
        а не сбоем механики: персонаж без сознания не действует. Поэтому он идёт игроку
        в чат с объяснением, а не хосту в консоль, как отказы по предметам, — игрок
        должен понимать, что происходит и чего ждать.
        """
        player = self.state["players"].get(name)
        if player is None or can_act(player):
            return True
        keyword = command.partition(" ")[0]
        if keyword in UNCONSCIOUS_ALLOWED:
            return True
        await self.send(writer, {"type": "error", "message": self.unconscious_refusal(name, player)})
        return False

    @staticmethod
    def unconscious_refusal(name, player):
        """Почему заявка не принята и что теперь будет. Второе важнее первого."""
        state = state_of(player)
        if state == DEAD:
            return (f"{name} мёртв и больше не действует. Поднять персонажа может только "
                    f"хост командой /hp ИМЯ ЧИСЛО.")
        return (f"{name} при смерти и без сознания — действовать нельзя. Каждый раунд "
                f"идёт спасброск от смерти: три успеха поднимают на ноги, три провала "
                f"убивают. Товарищ может помочь командой /aid {name}.")

    async def set_health(self, writer, name, command):
        """/hp ИМЯ ЧИСЛО — право хоста, работает ВСЕГДА и перекрывает любое состояние.

        Включая смерть: человек за столом должен иметь возможность поднять персонажа
        руками, иначе механика оказывается сильнее людей. Поэтому trusted=True снимает
        и запрет менять мёртвого, и предел на размер дельты.

        Абсолютное значение уходит в state.set_hp, который пересчитывает его в дельту
        и зовёт apply_hp. Прямая запись в player["hp"] запрещена структурно (тест разбирает
        исходники через ast): иначе одна команда обходила бы всю машину состояний.
        """
        parts = command.split()
        if len(parts) != 3 or not parts[2].lstrip("-+").isdigit():
            await self.send(writer, {"type": "error",
                                     "message": "Формат: /hp ИМЯ ЧИСЛО, например /hp Аня 7. "
                                                "Работает всегда, даже для мёртвого."})
            return
        target = parts[1]
        player = self.state["players"].get(target)
        if player is None:
            known = ", ".join(self.state["players"]) or "никого"
            await self.send(writer, {"type": "error",
                                     "message": f"Игрока «{target}» нет в списке. Есть: {known}."})
            return
        result = set_hp(player, int(parts[2]))
        if not result["ok"]:
            await self.send(writer, {"type": "error",
                                     "message": self.hp_refusal(target, result)})
            return
        save_state(self.state)
        await self.announce_hp(target, result, source="host", actor=name)
        await self.send_state()
        # /hp меняет СПИСОК ожидающих: уложенный больше не заявится, и если он был
        # последним, кого ждал стол, раунд должен пойти сам. Обратный случай безопасен —
        # поднятый добавляется в ожидающих, и maybe_resolve просто ничего не сделает.
        await self.maybe_resolve()

    async def aid(self, writer, name, argument):
        """/aid ИМЯ — попытка стабилизировать умирающего товарища.

        Команда, а не свободный текст, потому что бросок делает КОД. Свободная заявка
        «пытаюсь помочь Ане» ушла бы рассказчику, и он описал бы исход сам — то есть решил
        бы за игру, выжил персонаж или нет.

        Бросок идёт через rules.aid_check — тот же check, где живёт modifier. С этапа 10
        она читает карточку помогающего: Мудрость плюс бонус мастерства за основную
        характеристику класса (у жреца это МДР — он помогает лучше). Карточка передаётся
        вместо имени именно поэтому: из строки характеристику не достать, а rules про
        список игроков знать не должен.


        Провал попытку не сжигает: в следующем раунде можно попробовать снова. Это честнее,
        чем в правилах (там действие тратится), и осознанно: раундов до смерти всего три,
        и отбирать у отряда попытку из-за одного кубика значит превращать помощь в лотерею.
        """
        argument = " ".join(argument.split())
        if not argument:
            dying = [who for who, player in self.state["players"].items()
                     if state_of(player) == DYING]
            hint = ", ".join(dying) if dying else "сейчас никто не при смерти"
            await self.send(writer, {"type": "error",
                                     "message": f"Формат: /aid ИМЯ. При смерти: {hint}."})
            return
        target = argument if argument in self.state["players"] else None
        if target is None:
            known = ", ".join(self.state["players"]) or "никого"
            await self.send(writer, {"type": "error",
                                     "message": f"Игрока «{argument}» нет в списке. Есть: {known}."})
            return
        player = self.state["players"][target]
        if state_of(player) != DYING:
            await self.send(writer, {"type": "error",
                                     "message": f"{target} не при смерти, помогать нечему "
                                                f"({condition_line(player) or 'жив и в сознании'})."})
            return
        if not can_act(self.state["players"].get(name, {})):
            # Лежащий не помогает лежащему. Проверка здесь, а не в allowed: /aid должен
            # остаться в списке разрешённого для живых, а этот отказ объясняет причину.
            await self.send(writer, {"type": "error",
                                     "message": f"{name} сам без сознания и помочь не может."})
            return
        check = rules.aid_check(self.state["players"][name], dc=self._difficulty_dc())
        if check["ok"]:
            result = stabilize(player)
            save_state(self.state)
            await self.announce_hp(target, result, source="aid", actor=name, check=check)
        else:
            # Провал тоже объявляется: отряд должен видеть, что попытка была и что она
            # не удалась, иначе следующий раунд начнётся с вопроса «а ты помог или нет».
            await self.broadcast({"type": "hp", "name": target, "delta": 0,
                                  "hp": player.get("hp", 0), "max_hp": player.get("max_hp", 1),
                                  "state": state_of(player), "was_state": state_of(player),
                                  "successes": player.get("death_successes", 0),
                                  "failures": player.get("death_failures", 0),
                                  "source": "aid", "actor": name, "roll": check["roll"],
                                  "message": f"Помощь, {target}: {name} бросает "
                                             f"{self.roll_text(check)} против {check['dc']} — "
                                             f"не удалось, можно попробовать снова."})
            self.remember_mechanics(f"{name} пытался стабилизировать {target} и не смог "
                                    f"(бросок {self.roll_text(check)} против {check['dc']}).")
        await self.send_state()

    def hp_refusal(self, target, result):
        """Фраза отказа по коду причины. Коды приходят из state, формулировки живут здесь."""
        reason = result.get("reason")
        if reason == HP_DEAD:
            return f"{target} мёртв, изменить его здоровье может только хост через /hp."
        if reason == HP_TOO_BIG:
            return (f"дельта {result.get('delta'):+d} больше максимума здоровья "
                    f"{result.get('max_hp')} — это не урон, а сбой, применять нельзя.")
        if reason == HP_NO_CHANGE:
            return f"здоровье {target} не изменилось."
        if reason == HP_NOT_DYING:
            return f"{target} не при смерти, спасброски ему не нужны."
        # Новый код причины не должен превращаться в тихое «ничего не произошло».
        return f"изменить здоровье {target} не получилось ({reason})."

    @staticmethod
    def roll_text(check):
        """«d20=7» или «d20=7+3=10», когда модификатор ненулевой.

        Игрок должен видеть, откуда взялся итог: молчаливый скачок броска выглядел бы
        как ошибка. Пока у всех персонажей бонуса нет, строка остаётся прежней, поэтому
        старые проверки на подстроку «d20=» не ломаются.
        """
        roll = (check or {}).get("roll")
        bonus = (check or {}).get("modifier") or 0
        return f"d20={roll}" if not bonus else f"d20={roll}+{bonus}={(check or {}).get('total')}"

    @staticmethod
    def hp_line(name, result, source="scene", actor="", check=None):
        """Готовая фраза об изменении здоровья. Одна на все источники.

        Строка собирается здесь, а не в клиенте, ровно по той же причине, что и у предметов:
        в интерфейс уйдёт структура, а разбирать фразу обратно на части не придётся.

        Имя всегда стоит в ИМЕНИТЕЛЬНОМ падеже, поэтому фразы построены через двоеточие,
        а не «Борис стабилизирует Аню». Склонять ники нечем: их придумывают игроки, и
        «Борис стабилизирует Аня» читалось бы как сбой программы. Двоеточие некрасивее,
        но верно для любого имени, включая нерусские.
        """
        delta, hp, max_hp = result["delta"], result["hp"], result["max_hp"]
        state, was_state = result["state"], result["was_state"]
        if source == "save":
            mark = {rules.CRIT_SUCCESS: " — натуральная 20!",
                    rules.CRIT_FAIL: " — натуральная 1, это два провала!"}
            head = (f"Спасброск от смерти, {name}: d20={result.get('roll')} "
                    f"против {result.get('dc') or rules.DEATH_SAVE_DC}"
                    f"{mark.get(result.get('roll'), '')}")
        elif source == "aid":
            head = f"Помощь, {name}: {actor} бросает {GameServer.roll_text(check)} " \
                   f"против {(check or {}).get('dc')} — успех"
        elif source == "host":
            head = f"{actor} задаёт здоровье, {name}: {hp}/{max_hp}"
        elif delta < 0:
            # «Урон», а не «получает N HP»: второе читается как прибавка здоровья.
            head = f"{name} получает {abs(delta)} урона"
        elif delta > 0:
            head = f"{name} восстанавливает {delta} HP"
        else:
            head = name
        parts = [head]
        if source != "host":
            parts.append(f"{hp}/{max_hp} HP")
        # Переход состояния — главное в сообщении, поэтому он в конце, где взгляд
        # останавливается, и словами, а не кодом.
        if state != was_state:
            parts.append({DYING: "падает при смерти, без сознания",
                          DEAD: "МЁРТВ",
                          "alive": "снова в сознании"}.get(state, state))
        elif state == DYING:
            parts.append(f"успехов {result['successes']} из {rules.DEATH_SAVES_NEEDED}, "
                         f"провалов {result['failures']} из {rules.DEATH_FAILS_NEEDED}")
        if result.get("auto_fail"):
            # Удар по лежащему — автоматический провал, отдельного броска не будет.
            # Без этой строки игрок не поймёт, почему счётчик провалов вырос без кубика.
            parts.append("удар по лежащему — автоматический провал спасброска")
        return ", ".join(parts) + "."

    async def announce_hp(self, name, result, source="scene", actor="", check=None,
                          mechanics_text=None):
        """Рассылает изменение здоровья отдельным типом сообщения, как items на этапе 8.

        И готовая строка в message, и структура: имя, дельта, текущие ХП, состояние, бросок.
        Объявляется КАЖДОЕ изменение и КАЖДЫЙ переход состояния — иначе код тихо применяет
        чужое решение, и это должно быть видно, иначе бред заметят через час. Для здоровья
        это критичнее, чем для сумки: лишний факел не убивает.

        mechanics_text — замена строки, которая уходит в промпт. Нужна для источников,
        где дословная фраза провоцирует модель на повтор (зелье: «восстанавливает 3 HP»
        читалось как просьба добавить те же 3 HP блоком ХП).
        """
        message = {"type": "hp", "name": name, "delta": result["delta"],
                   "hp": result["hp"], "max_hp": result["max_hp"],
                   "state": result["state"], "was_state": result["was_state"],
                   "successes": result["successes"], "failures": result["failures"],
                   "auto_fail": bool(result.get("auto_fail")),
                   "roll": result.get("roll") if source != "aid" else (check or {}).get("roll"),
                   "source": source, "actor": actor,
                   "message": self.hp_line(name, result, source, actor, check)}
        await self.broadcast(message)
        # Та же фраза уходит в промпт следующей генерации: одна формулировка на игрока
        # и на рассказчика, поэтому сцена не может разойтись с числами.
        #
        # Но НЕ всякая: урон от самого рассказчика он уже описал словами в этой же сцене,
        # и пересказывать ему «Аня получает 3 HP» на следующем раунде значило бы положить
        # рядом текст, который просит скопировать, — ровно та болезнь, которую этап 7
        # вылечил удалением опоры из промпта сжатия. Из сцены запоминаем только ПЕРЕХОД
        # состояния: то, что персонаж упал при смерти, модель сама не решала и знать
        # об этом обязана.
        if source != "scene" or result["state"] != result["was_state"]:
            self.remember_mechanics(mechanics_text or message["message"])

    async def edit_sheet(self, writer, name, command):
        """Правка своей карточки: /desc, /traits, /skills. Без аргумента показывает текущее."""
        keyword, _, text = command.partition(" ")
        field, label = SHEET_COMMANDS[keyword]
        player = self.state["players"].get(name)
        if player is None:
            await self.send(writer, {"type": "error", "message": "Тебя нет в списке игроков."})
            return
        text = " ".join(text.split())[:PLAYER_TEXT_LIMITS[field]]
        if not text:
            await self.send(writer, {"type": "system",
                                     "message": f"{label} сейчас: {player.get(field) or 'не задано'}"})
            return
        player[field] = text
        # При смене класса выдаём стартовые заклинания профиля, если их ещё нет:
        # волшебник получает Свет/Снаряд/Щит, воин — ничего (приёмы позже).
        if field == "class_name":
            profile = class_profile(text)
            if profile.get("spells") and not player.get("spells"):
                player["spells"] = list(profile["spells"])
        save_state(self.state)
        await self.send(writer, {"type": "system", "message": f"{label} обновлено."})
        # Карточки публичны и лежат в state, поэтому рассылки состояния достаточно.
        # Отдельного объявления не делаем: на старте игры это девять сообщений подряд.
        await self.send_state()

    def sheet_report(self, name):
        player = self.state["players"].get(name)
        if not player:
            return "Тебя нет в списке игроков."
        health = f"{name}: {player.get('hp')}/{player.get('max_hp')} HP"
        dying = condition_line(player)
        lines = [f"{health} — {dying}" if dying else health]
        for keyword, (field, label) in SHEET_COMMANDS.items():
            lines.append(f"{label}: {player.get(field) or f'не задано, задай через {keyword} ТЕКСТ'}")
        lines.append(f"Состояние: {conditions_line(player) or 'ничего не висит'}")
        for item in clean_gear(player.get("gear")):
            charges = ("без ограничений" if item["uses"] is None
                       else f"осталось {item['uses']}")
            lines.append(f"Снаряжение: {item['name']} — {item['description']} ({charges})")
        stats = stats_line(player)
        if stats:
            lines.append(f"Характеристики: {stats}")
            mains = ", ".join(rules.STAT_TITLES.get(code, code)
                              for code in player.get("main_stats") or [])
            if mains:
                lines.append(f"Основные характеристики: {mains} — к ним идёт бонус "
                             f"мастерства +{rules.PROFICIENCY_BONUS}")
        elif player.get("stat_offer"):
            offer = ", ".join(str(value) for value in sorted(player["stat_offer"], reverse=True))
            lines.append(f"Характеристики не разложены. Предложено: {offer}. "
                         f"Окно персонажа или /stats СИЛ=12 ЛОВ=16 …")
        else:
            lines.append("Характеристики ещё не брошены: перезаход или /statroll.")
        lines.append(f"При себе: {prompt_builder.inventory_line(player.get('inventory')) or 'пусто'}")
        return "\n".join(lines)

    async def stat_roll(self, writer, name):
        """Переброс набора на раскладку. Разрешён только до сохранения характеристик.

        Кнопку окна обслуживает та же команда: кнопки всегда остаются транспортом,
        игрок их не набирает. Счётчика попыток нет по решению пользователя — пока набор
        не заперт, переброс бесплатен; после сохранения числа правит только хост.
        """
        player = self.state["players"].get(name)
        if player is None:
            await self.send(writer, {"type": "error", "message": "Тебя нет в списке игроков."})
            return
        if stats_line(player):
            await self.send(writer, {"type": "error",
                                     "message": "Характеристики уже сохранены. Меняет их только "
                                                f"хост: /setstat ИМЯ КОД ЧИСЛО."})
            return
        offer = offer_stats(player)
        save_state(self.state)
        shown = ", ".join(str(value) for value in sorted(offer, reverse=True))
        await self.send(writer, {"type": "system",
                                 "message": f"Новый набор: {shown}. Разложи значения по шести "
                                            f"характеристикам и сохрани."})
        await self.send_state()

    @staticmethod
    def parse_layout(argument):
        """«СИЛ=12 ЛОВ=16 …» -> ({код: число}, непонятные куски).

        Регистр и полные названия («Харизма=14») понимаются: команда набирается руками
        редко, но и редкий набор не должен угадываться молча.
        """
        layout, bad = {}, []
        for token in argument.split():
            raw_code, sep, raw_value = token.partition("=")
            code = _stat_code(raw_code) if sep else None
            value = None
            if sep and raw_value.lstrip("-+").isdigit():
                try:
                    value = int(raw_value)
                except ValueError:
                    value = None
            if code is None or value is None:
                bad.append(token)
            else:
                layout[code] = value
        return layout, bad

    def stats_refusal(self, result):
        """Фраза отказа по коду причины. Коды приходят из state, формулировки живут здесь."""
        reason = result.get("reason")
        if reason == STATS_LOCKED:
            return ("Характеристики уже сохранены и меняются только хостом: "
                    "/setstat ИМЯ КОД ЧИСЛО.")
        if reason == STATS_NO_OFFER:
            return ("Сервер не предлагал набор: он кидается при входе или командой /statroll, "
                    "пока характеристики не сохранены.")
        if reason == STATS_BAD_SET:
            offer = ", ".join(str(value) for value in result.get("offer", []))
            got = ", ".join(str(value) for value in result.get("got", []))
            return (f"Раскладка обязана быть перестановкой выданного набора. "
                    f"Выдано: {offer}. Получено: {got}.")
        if reason == STATS_BAD_CODE:
            return f"Не понял название характеристики. Коды: {', '.join(rules.STAT_CODES)}."
        return f"Сохранить раскладку не получилось ({reason})."

    async def stats_save(self, writer, name, argument):
        """/stats СИЛ=12 ЛОВ=16 … — сохранить раскладку предложенного набора. Один раз.

        Без аргумента показывает текущее, как остальные команды карточки. Отсутствие
        какой-то из шести характеристик — отказ с перечислением недостающего, а не догадка:
        молчаливая дописка нулями превратила бы опечатку в персонажа с ХАР=0.
        """
        player = self.state["players"].get(name)
        if player is None:
            await self.send(writer, {"type": "error", "message": "Тебя нет в списке игроков."})
            return
        if not argument.strip():
            saved = stats_line(player)
            if saved:
                await self.send(writer, {"type": "system",
                                         "message": f"Сохранено: {saved}."})
            else:
                offer = sorted(player.get("stat_offer") or [], reverse=True)
                hint = ", ".join(str(value) for value in offer) or "набор ещё не брошен"
                await self.send(writer, {"type": "system",
                                         "message": f"Формат: /stats СИЛ=12 ЛОВ=16 … "
                                                    f"На раскладку предложено: {hint}."})
            return
        layout, bad = self.parse_layout(argument)
        if bad:
            await self.send(writer, {"type": "error",
                                     "message": f"Не понял {', '.join(bad)}. Формат пары: "
                                                f"КОД=ЧИСЛО, например СИЛ=14."})
            return
        missing = [code for code in rules.STAT_CODES if code not in layout]
        if missing:
            await self.send(writer, {"type": "error",
                                     "message": f"Не хватает: {', '.join(missing)}. "
                                                f"Все шесть: {', '.join(rules.STAT_CODES)}."})
            return
        result = apply_stats(player, layout)
        if not result["ok"]:
            await self.send(writer, {"type": "error", "message": self.stats_refusal(result)})
            return
        save_state(self.state)
        await self.send(writer, {"type": "system",
                                 "message": f"Характеристики сохранены: {stats_line(player)}. "
                                            f"Теперь их меняет только хост."})
        await self.send_state()

    async def main_stats_cmd(self, writer, name, argument):
        """/main ХАР [ИНТ] — основные характеристики класса.

        Запираются вместе со stats: от основной идёт бонус мастерства к проверкам, и
        переставлять её перед каждой проверкой — та же болезнь, что переставлять числа.
        Поэтому окно отправляет /main ДО /stats, а опоздавшему вручную отказ показывает
        хостовую /setmain — человек за столом сильнее механики.
        """
        player = self.state["players"].get(name)
        if player is None:
            await self.send(writer, {"type": "error", "message": "Тебя нет в списке игроков."})
            return
        codes = argument.split()
        if not codes:
            current = ", ".join(rules.STAT_TITLES.get(code, code)
                                for code in player.get("main_stats") or []) or "не выбраны"
            await self.send(writer, {"type": "system",
                                     "message": f"Основные характеристики сейчас: {current}. "
                                                f"Формат: /main КОД [КОД], например /main ХАР."})
            return
        result = apply_main_stats(player, codes)
        if not result["ok"]:
            if result["reason"] == STATS_LOCKED:
                phrase = ("Характеристики уже сохранены, основная меняется только хостом: "
                          "/setmain ИМЯ КОД [КОД].")
            elif result["reason"] == STATS_BAD_CODE:
                phrase = (f"Не понял «{argument}». Названия: {', '.join(rules.STAT_CODES)} "
                          f"или полностью («Харизма»). Не больше двух, без повторов.")
            else:
                phrase = f"Не получилось ({result['reason']})."
            await self.send(writer, {"type": "error", "message": phrase})
            return
        save_state(self.state)
        mains = ", ".join(rules.STAT_TITLES[code] for code in result["main_stats"])
        await self.send(writer, {"type": "system",
                                 "message": f"Основные характеристики: {mains}. К проверкам "
                                            f"по ним идёт бонус мастерства "
                                            f"+{rules.PROFICIENCY_BONUS}."})

    async def set_stat_cmd(self, writer, name, argument):
        """/setstat ИМЯ КОД ЧИСЛО — точечная правка хоста после сохранения набора.

        Работает только по СОХРАНЁННОМУ набору: правка до сохранения сделала бы словарь
        частичным, а частичный отбрасывается целиком при следующей загрузке — хост молча
        потерял бы всё. До сохранения существует ровно один путь: /statroll и раскладка.
        """
        parts = argument.split()
        if len(parts) != 3:
            await self.send(writer, {"type": "error",
                                     "message": "Формат: /setstat ИМЯ КОД ЧИСЛО, например "
                                                "/setstat Аня ХАР 16. После сохранения набора."})
            return
        target = parts[0]
        player = self.state["players"].get(target)
        if player is None:
            known = ", ".join(self.state["players"]) or "никого"
            await self.send(writer, {"type": "error",
                                     "message": f"Игрока «{target}» нет в списке. Есть: {known}."})
            return
        value = int(parts[2]) if parts[2].lstrip("-+").isdigit() else None
        result = set_stat(player, parts[1], value)
        if not result["ok"]:
            reason = result["reason"]
            if reason == STATS_NOT_SAVED:
                phrase = (f"у {target} характеристики ещё не сохранены: сначала /statroll "
                          f"и раскладка.")
            elif reason == STATS_BAD_CODE:
                phrase = f"Не понял код. Коды: {', '.join(rules.STAT_CODES)}."
            elif reason == STATS_BAD_VALUE:
                phrase = (f"Число должно быть целым от {rules.STAT_MIN} до {rules.STAT_MAX}, "
                          f"а не «{parts[2]}».")
            else:
                phrase = f"Не получилось ({reason})."
            await self.send(writer, {"type": "error", "message": phrase})
            return
        save_state(self.state)
        await self.system(f"{name} правит характеристики, {target}: {stats_line(player)}.")
        await self.send_state()

    async def set_main_cmd(self, writer, name, argument):
        """/setmain ИМЯ КОД [КОД] — правка хостом основных характеристик после запирания.

        Через apply_main_stats с trusted=True: обход запрета для хоста осознанный, тот же
        приём, что trusted у /hp. Механика не должна оказываться сильнее людей за столом.
        """
        parts = argument.split()
        if len(parts) < 2:
            await self.send(writer, {"type": "error",
                                     "message": "Формат: /setmain ИМЯ КОД [КОД], например "
                                                "/setmain Аня ХАР ИНТ."})
            return
        target, codes = parts[0], parts[1:]
        player = self.state["players"].get(target)
        if player is None:
            known = ", ".join(self.state["players"]) or "никого"
            await self.send(writer, {"type": "error",
                                     "message": f"Игрока «{target}» нет в списке. Есть: {known}."})
            return
        result = apply_main_stats(player, codes, trusted=True)
        if not result["ok"]:
            if result["reason"] == STATS_BAD_CODE:
                phrase = (f"Не понял названия. Коды: {', '.join(rules.STAT_CODES)} или "
                          f"полностью («Харизма»). Не больше двух, без повторов.")
            else:
                phrase = f"Не получилось ({result['reason']})."
            await self.send(writer, {"type": "error", "message": phrase})
            return
        save_state(self.state)
        mains = ", ".join(rules.STAT_TITLES[code] for code in result["main_stats"])
        await self.system(f"{name} задаёт основные характеристики {target}: {mains}.")
        await self.send_state()

    async def give_item(self, writer, name, argument):
        """Выдать предмет игроку. Право хоста, а не владельца.

        Положить себе предмет — это заявление о мире («я нашёл легендарный меч»), поэтому
        команда адресная: имя получателя обязательно, даже когда выдаёшь самому себе.
        Выдача объявляется всем — иначе подложить себе что угодно было бы бесплатно и тихо.

        Имя получателя нужно точное, как в /hp: угадывать, кому отдать вещь, опаснее,
        чем попросить набрать имя правильно. В отказе перечислены доступные имена.
        """
        target, _, item = argument.strip().partition(" ")
        item = " ".join(item.split())[:ITEM_CHARS]
        if not target or not item:
            await self.send(writer, {"type": "error",
                                     "message": "Формат: /give ИМЯ ПРЕДМЕТ, например "
                                                "/give Аня верёвка."})
            return
        player = self.state["players"].get(target)
        if player is None:
            known = ", ".join(self.state["players"]) or "никого"
            await self.send(writer, {"type": "error",
                                     "message": f"Игрока «{target}» нет в списке. Есть: {known}."})
            return
        # Через apply_items, а не прямым append: пределы и правила проверяются в одном месте.
        player["inventory"], changes = apply_items(player["inventory"],
                                                   [{"add": True, "item": item}])
        failed = [change for change in changes if not change["ok"]]
        if failed:
            await self.send(writer, {"type": "error",
                                     "message": self.item_refusal(target, failed[0])})
            return
        save_state(self.state)
        await self.announce_items([{"name": target, "add": True, "items": [item],
                                    "actor": name, "source": "give"}])
        await self.send_state()

    def item_refusal(self, target, change):
        """Фраза отказа по коду причины. Коды приходят из state, формулировки живут здесь."""
        item = change["item"]
        if change["reason"] == ITEM_FULL:
            return (f"У {target} сумка полна: {INVENTORY_LIMIT} предметов. "
                    f"Сначала /drop лишнее.")
        if change["reason"] == ITEM_TOO_MANY:
            return f"У {target} и так слишком много «{item}», больше не влезает."
        if change["reason"] == ITEM_DUPLICATE:
            # Сюда попадает только рассказчик: у /give trusted=True. Игроку эта фраза
            # не показывается, она печатается хосту в консоль.
            return f"«{item}» у {target} уже есть, повторная выдача отклонена."
        if change["reason"] == ITEM_AMBIGUOUS:
            return (f"«{item}» подходит сразу к нескольким предметам. "
                    f"Назови точнее, что при себе — покажет /inv.")
        if change["reason"] == ITEM_MISSING:
            return f"«{item}» у {target} нет. Смотри /inv."
        # Новый код причины не должен превращаться в тихое «ничего не произошло».
        return f"«{item}» не получилось ({change['reason']}). Смотри /inv."

    @staticmethod
    def item_line(change):
        """Готовая фраза об изменении сумки. Одна на все три источника изменений."""
        goods = prompt_builder.inventory_line(change["items"])
        name, actor = change["name"], change.get("actor") or ""
        if change.get("source") == "give":
            return f"{actor} выдал {name}: {goods}"
        if change.get("source") == "drop":
            return f"{name} избавился от предмета: {goods}"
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

    def apply_scene_items(self, items):
        """Дельты сумок от рассказчика. Вызывается под блокировкой из resolve_round.

        Возвращает список изменений в форме announce_items. Отказы туда НЕ попадают: они
        печатаются хосту в консоль. Игроку сообщение «рассказчик пытался снять факел,
        которого нет» рассказывает про сбой механики, а не про игру, и в сцене всё равно
        уже описано словами; хосту же это единственный след, что модель путается.

        Инвариант 1 ослаблен осознанно, как и планировалось: модель предлагает, код решает.
        Все пределы проверяет apply_items, и ни одной вещи мимо него не проходит.
        """
        changed = []
        for name, deltas in (items or {}).items():
            player = self.state["players"].get(name)
            if player is None:
                continue
            player["inventory"], changes = apply_items(player["inventory"], deltas,
                                                       trusted=False)
            for change in changes:
                if not change["ok"]:
                    print(f"предметы {name}: "
                          f"{'выдать' if change['add'] else 'снять'} «{change['item']}» "
                          f"не удалось ({change['reason']})")
            for add in (True, False):
                goods = [change["item"] for change in changes
                         if change["ok"] and change["add"] is add]
                if goods:
                    changed.append({"name": name, "add": add, "items": goods,
                                    "source": "scene"})
        return changed

    async def use_item(self, writer, name, argument):
        """/use ПРЕДМЕТ — использовать снаряжение. Логика на сервере, рассказчик в стороне.

        Разделение труда: код решает ИСХОД (зелье лечит ровно треть максимума и тратится,
        верёвка не кончается), рассказчик получает готовый факт механикой раунда и описывает
        его словами. Так предмет нельзя «перепить» хитрой формулировкой заявки: сколько бы
        игрок ни написал прозы про глоток, списывает код.

        За один раунд — ОДИН предмет на игрока, без исключений для безлимитных (решение
        пользователя). Ограничение держит self.gear_used и снимается началом следующего
        раунда; перезапуск сервера его забывает, как и незаявленные действия.

        Без сознания команда недоступна через allowed(): выпить зелье — поступок.
        """
        player = self.state["players"].get(name)
        if player is None:
            await self.send(writer, {"type": "error", "message": "Тебя нет в списке игроков."})
            return
        used = self.gear_used.get(name)
        if used:
            await self.send(writer, {"type": "error",
                                     "message": f"В этом раунде снаряжение уже использовано "
                                                f"(«{used}»). За один ход — один предмет."})
            return
        argument = " ".join(argument.split())
        if not argument:
            own = gear_line(player)
            await self.send(writer, {"type": "error",
                                     "message": f"Формат: /use ПРЕДМЕТ. У тебя: {own or 'ничего'}."})
            return
        result = use_gear(player, argument)
        if not result["ok"]:
            own = gear_line(player)
            await self.send(writer, {"type": "error",
                                     "message": f"«{argument}» в снаряжении не найдено или "
                                                f"использовать нельзя. Твоё снаряжение: "
                                                f"{own or 'пусто'}."})
            return
        # Запоминаем ПОСЛЕ успеха и ДО объявлений: рассылка уходит вне блокировки, и без
        # этой строки второй быстрый клик по кнопке успел бы пройти до конца раунда.
        self.gear_used[name] = result["item"]
        save_state(self.state)
        if result["effect"] == "heal":
            # Объявление здоровья несёт и структуру, и фразу, и идёт игрокам; а вот в
            # механику для рассказчика уходит ОСОБАЯ строка с явным «уже применено».
            # Иначе модель читала бы «Аня восстанавливает 3 HP» как происходящее и
            # добавляла те же 3 HP блоком ХП — двойное лечение из чистого пересказа.
            note = (f"{name}: зелье лечения, +{result['heal']} HP уже применено игрой, "
                    f"теперь {result['hp']['hp']}/{result['hp']['max_hp']} HP. "
                    f"Лечение не дублируй и блок ХП для этого не нужен.")
            await self.announce_hp(name, result["hp"], source="item", actor=name,
                                   mechanics_text=note)
            if result["spent"]:
                await self.system(f"{name} израсходовал «{result['item']}».")
            else:
                await self.system(f"У «{result['item']}» осталось зарядов: {result['left']}.")
        else:
            line = (f"{name} использует {result['item']}: {result['description']}.")
            await self.system(line)
            # Факт для рассказчика: он не видел ни предмета, ни описания в карточке
            # (сервер — источник правды), поэтому описание едет вместе с использованием.
            self.remember_mechanics(f"{name} использовал снаряжение {result['item']} "
                                    f"({result['description']}).")
        await self.send_state()

    async def grant_xp(self, writer, name, argument):
        """/xp ЧИСЛО [ИМЯ] — начислить опыт. Хосту и любому игроку: стол один.

        Пороги уровней классические DnD. При достижении порога уровень растёт
        автоматически: пересчитываются пул манны, открываются круги, добавляется
        максимум HP (база класса + ТЕЛ).
        """
        parts = argument.split()
        if not parts or not parts[0].lstrip("-+").isdigit():
            await self.send(writer, {"type": "error",
                                     "message": "Формат: /xp ЧИСЛО [ИМЯ]. "
                                                "Без имени опыт получает говорящий."})
            return
        amount = int(parts[0])
        target = parts[1] if len(parts) > 1 else name
        player = self.state["players"].get(target)
        if player is None:
            known = ", ".join(self.state["players"]) or "никого"
            await self.send(writer, {"type": "error",
                                     "message": f"Игрока «{target}» нет в списке. Есть: {known}."})
            return
        old_level = int(player.get("level") or 1)
        player["xp"] = max(0, int(player.get("xp") or 0) + amount)
        new_level = 1
        for threshold in (300, 900, 2700, 6500, 14000, 23000, 34000):
            if player["xp"] >= threshold:
                new_level += 1
        if new_level > old_level:
            profile = class_profile(player.get("class_name"))
            con_mod = ability_mod(player, "ТЕЛ")
            hp_gain = profile["hp_per_level"] + con_mod
            for level in range(old_level, new_level):
                # Через set_hp: единственный путь в поле hp. База max_hp растёт
                # отдельно (это не здоровье, а константа уровня), но текущее hp
                # прибавляется через машину состояний.
                player["max_hp"] = int(player.get("max_hp") or 1) + max(1, hp_gain)
                result = set_hp(player, min(int(player.get("max_hp") or 1),
                                              int(player.get("hp") or 0) + max(1, hp_gain)))
            player["level"] = new_level
            save_state(self.state)
            await self.system(f"{target} достигает {new_level}-го уровня! "
                              f"Максимум HP +{max(1, hp_gain)}, пул манны теперь "
                              f"{mana_max_for_level(new_level)}.")
        else:
            save_state(self.state)
            await self.system(f"{name} даёт {target} {amount} опыта.")
        await self.send_state()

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
            srv_battle["units"] = {n: u for n, u in (srv_battle.get("units") or {}).items()
                                   if u.get("is_player")}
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
            self.state["battle"]["active"] = False
            # Инициатива живёт один бой, как и при автоматическом завершении по типу сцены.
            self.state["battle"]["initiative"] = {}
            save_state(self.state)
            await self.system(f"{name} завершил бой на карте.")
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
            # Якорь: позиция на НАЧАЛО раунда. Бюджет всегда считается от него, иначе
            # повторные клики складывались бы в марш через всю карту.
            unit = (battle.get("units") or {}).get(unit_name)
            if unit is None:
                await self.send(writer, {"type": "error",
                                         "message": f"{unit_name} не на карте."})
                return
            anchor = self.move_anchor.setdefault(unit_name, list(unit.get("pos") or [0, 0]))
            dash = "dash" in argument.lower()
            ok, reason = validate_move(battle, unit_name, [tx, ty], dash=dash,
                                       origin=anchor)
            if not ok:
                await self.send(writer, {"type": "error",
                                         "message": f"Ход отклонён: {reason}."})
                return
            apply_move(battle, unit_name, [tx, ty])
            self.moved_this_round[unit_name] = [tx, ty]
            save_state(self.state)
            # Рассылка без объявления в чат: примерка позиции — не событие, а
            # координация. Иначе десять кликов дали бы десять строк системных сообщений.
            await self.send_state()
        else:
            await self.send(writer, {"type": "error",
                                     "message": "Формат: /battle start|end|"
                                                "move ИМЯ X Y [dash]"})

    async def enemy_cmd(self, writer, name, argument):
        """/enemy ИМЯ X Y [скорость] — поставить врага на карту (только хост).

        Враги живут только на карте: у них нет карточки в state["players"], потому что
        их здоровьем и судьбой управляет рассказчик словами, а не код. Карта — про
        ПОЗИЦИИ, не про механику врагов.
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
        battle["units"][enemy_name] = {"pos": [tx, ty], "is_player": False,
                                       "speed": speed}
        save_state(self.state)
        await self.system(f"{name} ставит {enemy_name} на [{tx}, {ty}].")
        await self.send_state()

    async def cast_spell_cmd(self, writer, name, argument):
        """/cast Заклинание [цель] — применить заклинание. Кнопка пула шлёт её же.

        Проверки в порядке важности: заклинание изучено, круг открыт уровнем,
        манны хватает. Списывает манну, кладёт факт механикой раунда — рассказчик
        описывает плетение магии словами, но исход решает код.
        """
        player = self.state["players"].get(name)
        if player is None:
            await self.send(writer, {"type": "error", "message": "Тебя нет в списке игроков."})
            return
        argument = " ".join(argument.split())
        if not argument:
            known = ", ".join(player.get("spells") or []) or "ничего"
            await self.send(writer, {"type": "error",
                                     "message": f"Формат: /cast Заклинание. Изучено: {known}."})
            return
        result = cast_spell(player, argument)
        if not result["ok"]:
            reason = result.get("reason")
            if reason == "circle_locked":
                await self.send(writer, {"type": "error",
                                         "message": f"Круг {result['circle']} тебе ещё "
                                                    f"не доступен на {player.get('level', 1)}-м "
                                                    f"уровне."})
            elif reason == "no_mana":
                await self.send(writer, {"type": "error",
                                         "message": f"Манны не хватает: нужно "
                                                    f"{result.get('cost', '?')}, у тебя "
                                                    f"{player.get('mana', 0)}."})
            else:
                await self.send(writer, {"type": "error",
                                         "message": f"«{argument}» не в твоих изученных "
                                                    f"заклинаниях."})
            return
        save_state(self.state)
        cost_part = f", {result['cost']} манна" if result["cost"] else " (заговор)"
        # Урон бросил сервер. Игроку показываем кубики, модели — только итог:
        # ей нужен факт «нанесено 11 силового урона», а не разложение по d4.
        damage = result.get("damage")
        if damage:
            dice = "+".join(str(d) for d in result.get("damage_dice") or [])
            kind = result.get("damage_kind") or ""
            line = (f"{name} колдует {result['spell']}{cost_part}: "
                    f"{result['description']}. Урон {result['damage_formula']} "
                    f"({dice}) = {damage}.")
            fact = (f"{name} колдует {result['spell']}: {result['description']}. "
                    f"Нанесено {damage} {kind} урона — опиши попадание, "
                    f"но НЕ меняй это число.".replace("  ", " "))
        else:
            line = (f"{name} колдует {result['spell']}{cost_part}: "
                    f"{result['description']}.")
            fact = f"{name} колдует {result['spell']} ({result['description']})."
        await self.system(line)
        self.remember_mechanics(fact)
        await self.send_state()

    async def give_gear(self, writer, name, argument):
        """/givegear ИМЯ ПРЕДМЕТ [N] — выдать снаряжение из каталога. Право хоста.

        Каталог пока стартовый (верёвка, зелье), поэтому выдача идёт по шаблону: так
        описание и поведение предмета не набираются руками и не расходятся с теми,
        что уже у других игроков. Когда появятся торговцы и генерация предметов,
        источник шаблонов расширится, а команда останется.
        """
        parts = argument.split()
        if len(parts) < 2:
            await self.send(writer, {"type": "error",
                                     "message": f"Формат: /givegear ИМЯ ПРЕДМЕТ [N]. "
                                                f"В каталоге: верёвка, зелье лечения."})
            return
        target = parts[0]
        times = int(parts[-1]) if len(parts) > 2 and parts[-1].isdigit() else 1
        template_name = " ".join(parts[1:-1]) if len(parts) > 2 and parts[-1].isdigit() \
            else " ".join(parts[1:])
        player = self.state["players"].get(target)
        if player is None:
            known = ", ".join(self.state["players"]) or "никого"
            await self.send(writer, {"type": "error",
                                     "message": f"Игрока «{target}» нет в списке. Есть: {known}."})
            return
        template = find_gear_template(template_name)
        if template is None:
            await self.send(writer, {"type": "error",
                                     "message": f"«{template_name}» нет в каталоге снаряжения. "
                                                f"Есть: верёвка, зелье лечения."})
            return
        add_gear(player, template, times)
        save_state(self.state)
        shown = template["name"] + (f" ×{times}" if times > 1 else "")
        await self.system(f"{name} выдал {target} снаряжение: {shown}.")
        await self.send_state()

    def inventory_report(self, name):
        player = self.state["players"].get(name)
        if not player:
            return "Тебя нет в списке игроков."
        lines = []
        bag = prompt_builder.inventory_line(player.get("inventory"))
        if bag:
            lines.append(f"При себе ({len(player['inventory'])} из {INVENTORY_LIMIT}): {bag}")
        else:
            lines.append("При себе пусто. Предметы выдаёт /give ИМЯ ПРЕДМЕТ.")
        for item in clean_gear(player.get("gear")):
            charges = ("без ограничений" if item["uses"] is None
                       else f"осталось {item['uses']}")
            lines.append(f"Снаряжение: {item['name']} — {item['description']} ({charges}). "
                         f"Использование: /use {item['name']}")
        if not any(line.startswith("Снаряжение") for line in lines):
            lines.append("Снаряжения нет — выдаёт хост (/givegear).")
        return "\n".join(lines)

    async def add_fact(self, writer, name, text):
        """Пишет запись в журнал, известную всем. Личные записи приходят из личных блоков сцены."""
        text = " ".join(text.split())
        if not text:
            await self.send(writer, {"type": "error",
                                     "message": "Формат: /know ТЕКСТ. Запись остаётся "
                                                "в журнале и не попадает под сжатие."})
            return
        knowledge, dropped = merge_knowledge(self.state["knowledge"],
                                             [{"text": text, "knows": [],
                                               "round": self.state.get("round") or 0}])
        self.state["knowledge"] = knowledge
        save_state(self.state)
        # Запись объявляем всем: так тихо подложить себе «я нашёл легендарный меч»
        # не получится, а хост всегда может убрать её через /forget.
        await self.system(f"{name} записал в журнал: {text}")
        if dropped:
            print(f"вытеснено записей журнала по лимиту: {dropped}")
        await self.send_state()

    def knowledge_report(self, name):
        facts = knowledge_for(self.state["knowledge"], name)
        if not facts:
            return "В журнале пока ничего нет."
        numbered = "\n".join(
            f"{number}. " + (f"[раунд {entry['round']}] " if entry["round"] else "")
            + entry["text"] + (" — знаешь только ты" if entry["secret"] else "")
            for number, entry in enumerate(facts, 1))
        return f"Твой журнал ({len(facts)}):\n{numbered}"

    async def forget_fact(self, writer, name, argument):
        """Номер берётся из СВОЕГО списка /knowledge: чужие тайны нумеровать нечем."""
        facts = knowledge_for(self.state["knowledge"], name)
        argument = argument.strip()
        if not argument.isdigit() or not 1 <= int(argument) <= len(facts):
            await self.send(writer, {"type": "error",
                                     "message": f"Формат: /forget НОМЕР из /knowledge "
                                                f"(доступно 1..{len(facts)})."})
            return
        target = facts[int(argument) - 1]["text"]
        self.state["knowledge"] = [entry for entry in self.state["knowledge"]
                                   if entry["text"] != target]
        save_state(self.state)
        await self.system(f"{name} убрал из журнала запись: {target}")
        await self.send_state()

    def apply_conditions(self, conditions):
        """Навязанные эффекты от рассказчика. Вызывается под блокировкой из resolve_round.

        Возвращает [(имя, текст, срок)] по навешенным — сервер объявляет их игрокам.
        Объявляем намеренно: эффект теперь имеет срок и исчезнет сам, и если про его
        появление не сказать, игрок увидит только исчезновение и решит, что это сбой.

        Инвариант 1 не нарушен: текст эффекта свободный, из него ничего не считается.
        Единственное, что код берёт у модели, — СРОК, и он зажат в 1..CONDITION_ROUNDS_MAX
        (state.clean_conditions). ХП по-прежнему меняет только человек.
        """
        applied = []
        for name, entry in (conditions or {}).items():
            player = self.state["players"].get(name)
            if player is None:
                continue
            text, rounds = entry if isinstance(entry, tuple) else (entry, None)
            text = " ".join(str(text).split())
            if not text or text.casefold() in CONDITION_CLEARED:
                # Снимать эффекты рассказчик больше не умеет: это делает код по сроку.
                # Хосту говорим, потому что «нет» в блоке значит, что модель ещё живёт
                # прежним форматом, и это видно только в консоли.
                print(f"состояние {name}: «{text}» — снимать эффекты рассказчику нельзя, "
                      f"срок отслеживает игра")
                continue
            rounds = rounds if rounds is not None else CONDITION_DEFAULT_ROUNDS
            add_condition(player, text[:CONDITION_CHARS], rounds)
            # Обратно читаем из состояния: clean_conditions мог зажать срок по потолку
            # или обновить уже висящий эффект, и объявлять надо то, что получилось.
            final = next((item for item in player["conditions"]
                          if item["text"].casefold() == text[:CONDITION_CHARS].casefold()), None)
            applied.append((name, final["text"], final["rounds"]) if final
                           else (name, text[:CONDITION_CHARS], rounds))
        return applied

    def expire_conditions(self):
        """Снимает эффекты, у которых кончился срок. Вызывается под блокировкой раз в раунд.

        Возвращает [(имя, текст)] по снятым. Снимает КОД, а не модель, и это второе
        исправление того же бага: на живой партии модель навесила «Ранен (стабилизирован)»
        и больше про эффект не вспомнила — он остался в карточке до конца сессии.
        """
        gone = []
        for name, player in self.state["players"].items():
            for text in tick_conditions(player):
                gone.append((name, text))
        return gone

    async def condition_cmd(self, writer, name, argument):
        """/cond ТЕКСТ — навесить себе эффект БЕЗ срока. /cond нет — снять все свои.

        Бессрочный, в отличие от эффектов рассказчика: игрок ставит его себе сам и сам
        же снимает, поэтому залипнуть у него он может только по своей воле. Без аргумента
        показывает текущие — как остальные команды карточки.
        """
        player = self.state["players"].get(name)
        if player is None:
            await self.send(writer, {"type": "error", "message": "Тебя нет в списке игроков."})
            return
        argument = " ".join(argument.split())
        if not argument:
            current = conditions_line(player)
            await self.send(writer, {"type": "system",
                                     "message": f"Состояние сейчас: {current or 'ничего не висит'}. "
                                                f"/cond ТЕКСТ навесить, /cond нет снять всё."})
            return
        if argument.casefold() in CONDITION_CLEARED:
            player["conditions"] = []
            save_state(self.state)
            await self.send(writer, {"type": "system", "message": "Все эффекты сняты."})
            await self.send_state()
            return
        add_condition(player, argument[:CONDITION_CHARS], rounds=None)
        save_state(self.state)
        await self.send(writer, {"type": "system",
                                 "message": f"Состояние: {conditions_line(player)}"})
        await self.send_state()

    def roll_death_saves(self):
        """Спасброски всех умирающих. Вызывается под блокировкой ДО сборки промпта.

        Возвращает [(имя, результат)]. Кубик кидает rules, состояние меняет state,
        а решение «сейчас пора кидать» принимается здесь: только этот модуль знает,
        что начался раунд.

        Почему до генерации, а не после: результат уходит в промпт фактом. Если кинуть
        кубик после, модель напишет «Аня приходит в себя», а счётчик скажет «третий
        провал», и игрок увидит противоречие внутри одного сообщения. Броски за действия
        так работают с самого начала проекта — здесь то же правило, а не оптимизация.
        """
        results = []
        for name, player in self.state["players"].items():
            if state_of(player) != DYING:
                continue
            # Карточка, а не имя: modifier читает характеристики из неё. Спасброску
            # от смерти бонус не положен по правилам, и DEATH_SAVE отсутствует в таблице
            # видов проверок — так что содержимое карточки здесь ни на что не влияет,
            # но шов остаётся единым: actor всегда карточка.
            check = rules.death_save(player, dc=self._difficulty_dc())
            result = apply_death_save(player, check["roll"], dc=check["dc"])
            if result["ok"]:
                results.append((name, result))
        return results

    def apply_scene_hp(self, deltas):
        """Дельты здоровья от рассказчика. Вызывается под блокировкой из resolve_round.

        Возвращает [(имя, результат)] по применённым. Отказы печатаются хосту, как и
        по предметам: игроку сообщение «рассказчик предложил -50» рассказывает про сбой
        механики, а не про игру.

        trusted не передаётся, то есть False: у рассказчика меньше прав, чем у хоста —
        он не может ни превысить максимум здоровья дельтой, ни тронуть мёртвого.
        """
        results = []
        for name, delta in (deltas or {}).items():
            player = self.state["players"].get(name)
            if player is None:
                continue
            result = apply_hp(player, delta)
            if not result["ok"]:
                print(f"ХП {name}: дельта {delta:+d} не применена ({result['reason']})")
                continue
            results.append((name, result))
        return results

    async def resolve_round(self, auto=False):
        """Разрешает раунд. auto=True — запуск не по команде, а «все заявились».

        Разница только в молчании: у автозапуска два безобидных повода ничего не сделать
        (раунд уже идёт, заявок не осталось), и объявлять их на весь стол значило бы
        спамить чат после каждой заявки. Проверки при этом остаются те же и под той же
        блокировкой — состояние между быстрой проверкой в maybe_resolve и захватом
        блокировки могло измениться.
        """
        async with self.lock:
            if self.resolving:
                if not auto:
                    await self.system("Раунд уже обрабатывается, подожди рассказчика.")
                return
            # Заявка могла быть подана до того, как персонаж упал: /hp или урон
            # рассказчика меняют состояние между заявкой и запуском раунда. Проверяем ещё
            # раз здесь, потому что состояние на момент РАЗРЕШЕНИЯ важнее, чем на момент ввода.
            refused = [name for name in self.actions
                       if not can_act(self.state["players"].get(name, {}))]
            for name in refused:
                self.actions.pop(name, None)
                self.secret.discard(name)
            dying = [name for name, player in self.state["players"].items()
                     if state_of(player) == DYING]
            if not self.actions and not dying:
                if not auto:
                    await self.system("Нет действий для обработки.")
                return
            # Раунд с одними спасбросками — законный раунд, а не пустой: умирающий имеет
            # право прокрутить свои три броска, даже если он в отряде один и заявлять
            # действия ему нечем.
            actions = dict(self.actions)
            secret = set(self.secret)
            self.actions.clear()
            self.secret.clear()
            # Новый ход — новое снаряжение: ограничение «один предмет за раунд» снимается
            # здесь же, под блокировкой, чтобы между снятием и стартом генерации никто
            # не успел использовать второй предмет «в старом» раунде.
            self.gear_used.clear()
            self.moved_this_round.clear()
            self.move_anchor.clear()
            self.resolving = True
            round_number = self.state["round"]
            saves = self.roll_death_saves()
            if saves:
                save_state(self.state)

        for name in refused:
            await self.system(f"Заявка {name} не отыгрывается: "
                              f"{condition_line(self.state['players'].get(name, {}))}.")
        for name, result in saves:
            await self.announce_hp(name, result, source="save")
        # Бросок за действие: d20 + модификатор характеристики, которую задевает заявка
        # (этап 16, ключевые слова; финальное слово останется за блоком проверки от
        # модели). Детали едут и игрокам (прозрачно, откуда итог), и в промпт.
        rolls = {}
        roll_details = {}
        for name in actions:
            breakdown = rules.action_roll(self.state["players"].get(name, {}), actions[name])
            rolls[name] = breakdown["total"]
            roll_details[name] = breakdown
        if rolls:
            await self.broadcast({"type": "rolls", "rolls": rolls,
                                  "details": roll_details})
        # Снимок того, что уйдёт в промпт: при ошибке генерации эти факты должны остаться
        # в состоянии и уйти в промпт следующей попытки — игроки их уже увидели.
        mechanics = list(self.state.get("mechanics") or [])
        # Запрос к модели идёт без удержания блокировки: иначе новые игроки не смогут войти.
        try:
            # Thinking-бюджет: из состояния (хост может переопределить через настройки).
            # В бою больше (тактика на сетке), вне боя меньше, но НЕ ноль.
            # Числа подогнаны замером (MEASUREMENTS, «Бюджет размышлений»): бюджет — это
            # ПОТОЛОК, а не заказ. При потолке 512 модель тратила 123 токена, при 1024 —
            # 937. Динамический −1 не берём: он дал 2073 токена и непредсказуем.
            #
            # Вне боя стоит 512, а не ноль (решение пользователя): 123 токена мыслей
            # не поднимают лимит вывода вовсе (900 + 512 < 3500 в secrets.json) и не входят
            # в контекст, то есть связность покупается почти бесплатно.
            scene_type_now = self.state.get("scene_type") or "покой"
            host_override = self.state.get("thinking_budget")
            thinking = int(host_override) if isinstance(host_override, int) and host_override > 0 \
                else (BATTLE_THINKING_BUDGET if scene_type_now == "бой"
                      else PEACE_THINKING_BUDGET)
            scene, error, model = await generate_scene(
                self.state, actions, rolls, self.model, secret,
                roll_details=roll_details, thinking_budget=thinking)
        except Exception as failure:
            # Иначе resolving остался бы True и сервер навсегда перестал бы вести раунды.
            diag.exception(f"генерации сцены раунда {round_number}")
            scene, error, model = None, f"неожиданная ошибка ({type(failure).__name__}): {failure}", None

        if scene:
            # Предупреждения парсера видит только хост в консоли сервера: игрокам знать,
            # что модель ошиблась именем, незачем, а хосту это единственный след.
            for warning in scene.get("warnings") or []:
                print(f"разметка раунда {round_number}: {warning}")
                diag.warn(f"разметка раунда {round_number}: {warning}")
            # Обращение через get, а не по индексу: KeyError здесь лежит вне try выше
            # и оставил бы resolving=True навсегда, то есть сервер перестал бы вести раунды.
            public = scene.get("public") or ""
            private = clean_private(scene.get("private"))
            conditions = scene.get("conditions") or {}
            items = scene.get("items") or {}
            health = scene.get("hp") or {}
            if not public and not private:
                # Пустой ответ модели — это отказ, а не сцена. Обращаемся с ним как с ошибкой,
                # чтобы заявки вернулись в очередь и раунд не сгорел.
                error = "рассказчик вернул пустой ответ"
        if error:
            public, private, conditions, items, health = "", {}, {}, {}, {}

        async with self.lock:
            self.resolving = False
            loot = []
            hurt = []
            effects = []
            expired = []
            type_changed = None
            place_changed = None
            map_report = None
            # Разложенный бросок групповой инициативы, если бой начался этим раундом.
            # Объявляется ПОСЛЕ рассылки блокировки, как и всё остальное.
            initiative = None
            # Бой активировался ИМЕННО в этом раунде: поле надо достроить тем же ходом,
            # не дожидаясь следующего запроса. Флаг ставит блок активации ниже.
            battle_activated = False
            if error:
                # Действия возвращаем, чтобы раунд не сгорел. Сцену не портим текстом ошибки.
                for player_name, action in actions.items():
                    self.actions.setdefault(player_name, action)
                self.secret |= secret
                message = f"Рассказчик недоступен: {error}. Действия сохранены, попробуй /go ещё раз."
                print("ошибка генерации:", error)
            else:
                self.state["story"] = public
                self.state["private"] = private
                # Тип сцены: сырое слово от модели признаёт state.correct_scene_type.
                # Распознал — тип сменился и объявляется; мусор — прежний тип живёт,
                # хосту предупреждение (это сигнал, что модель пишет странное).
                previous_type = self.state.get("scene_type")
                raw_type = scene.get("scene_type")
                if raw_type:
                    canonical = correct_scene_type(raw_type)
                    if canonical is None:
                        print(f"тип сцены: слово «{raw_type}» не распознано, "
                              f"остаётся «{previous_type}»")
                    elif canonical != previous_type:
                        self.state["scene_type"] = canonical
                        type_changed = canonical
                    # Бой автоматически активирует тактическую карту. Поле помечается
                    # НЕготовым: следующий промпт попросит модель его построить, и она
                    # построит под ту сцену, которую только что описала. Игроки встают
                    # столбцом слева и по одному на клетку — двое в одной клетке
                    # сломали бы валидацию хода («клетка занята») на первом же шаге.
                    if canonical == "бой" and not self.state.get("battle", {}).get("active"):
                        battle = self.state["battle"]
                        battle["active"] = True
                        battle["ready"] = False
                        self.map_attempts = 0
                        battle["walls"] = []
                        battle["terrain"] = {}
                        # Враги прошлого боя уходят с поля: их убили или от них ушли.
                        battle["units"] = {name: unit for name, unit
                                           in (battle.get("units") or {}).items()
                                           if unit.get("is_player")}
                        newcomers = [pname for pname, pdata
                                     in self.state["players"].items()
                                     if pname not in battle["units"]
                                     and state_of(pdata) != DEAD]
                        # Размер сетки выбирает СЕРВЕР, а не модель (см. suggest_grid):
                        # на просьбу «выбери размер под сцену» замер дал 20×20 во всех
                        # шести ответах — ровно то число, которое стояло у неё в снимке.
                        # Сервер же знает и размер отряда, и скорость.
                        alive = len(newcomers) + len(battle["units"])
                        battle["width"], battle["height"] = suggest_grid(alive)
                        cells = player_start_cells(battle, len(newcomers))
                        for pname, cell in zip(newcomers, cells):
                            battle["units"][pname] = {
                                "pos": cell, "speed": BATTLE_DEFAULT_SPEED,
                                "is_player": True}
                        # Групповая инициатива (этап 19г): один бросок на сторону,
                        # средний модификатор ЛОВ по тем, кто РЕАЛЬНО встал на поле.
                        # Кидается ровно один раз за бой — здесь, при активации: заново
                        # каждый раунд означало бы, что «первые» меняются без причины
                        # посреди схватки, а этого нет ни в 5e, ни в замысле.
                        initiative = self.roll_battle_initiative(battle)
                        # Бой начался этим раундом. Поле достроим тем же ходом
                        # дополнительным запросом, а не следующим раундом, — иначе
                        # игрок увидел бы пустую сетку и не понял, что делать.
                        battle_activated = True
                    # Бой кончился — карта уходит с экрана, чтобы не мешать покою.
                    elif canonical in ("покой", "торговля") \
                            and self.state.get("battle", {}).get("active"):
                        self.state["battle"]["active"] = False
                        self.state["battle"]["ready"] = False
                        # Инициатива живёт ровно один бой: следующая схватка кидает свою.
                        # Иначе прошлый бросок молча решал бы порядок в новом бою.
                        self.state["battle"]["initiative"] = {}
                # Место: чистит clean_place; смена объявляется один раз. Это фундамент
                # торговцев (привязка к городу) и памяти мест.
                new_place = clean_place(scene.get("place"))
                if scene.get("place") and not new_place:
                    raw_place = " ".join(str(scene.get("place")).split())
                    print(f"МЕСТО: «{raw_place}» не распознано как место — "
                          f"остаётся «{self.state.get('place') or 'неизвестно'}»")
                # «Сменилось» — это ДРУГАЯ локация, а не та же, сказанная чуть иначе:
                # модель иногда передёргивает слова, и объявлять «Локация: …» на каждом
                # таком передёргивании значило бы спамить чат каждый раунд.
                if new_place and not same_place(self.state.get("place"), new_place):
                    self.state["place"] = new_place
                    place_changed = new_place
                elif new_place:
                    # Та же локация другими словами: молча обновим формулировку,
                    # чтобы следующее сравнение шло от свежего текста.
                    self.state["place"] = new_place
                # Личный блок ложится в журнал игрока. Это замена блока ЗНАНИЕ: раньше
                # модель отбирала «что запомнить» отдельной строкой, и отбирала плохо —
                # пересказывала уже записанное и путала, кому что известно. Личный блок
                # для этого годится лучше по построению: он и есть «то, что узнал только
                # он», адресат в нём уже указан маркером, а повторы снимает merge_knowledge.
                journal = [{"text": text, "knows": [player_name], "round": round_number}
                           for player_name, text in private.items()]
                knowledge, dropped = merge_knowledge(self.state["knowledge"], journal)
                self.state["knowledge"] = knowledge
                if dropped:
                    print(f"вытеснено записей журнала по лимиту: {dropped}")
                effects = self.apply_conditions(conditions)
                # Блок КАРТА строит поле боя. Принимается только когда бой активен и
                # поля ещё нет: иначе модель, повторившая маркер по инерции, перерисовала
                # бы арену посреди схватки и стёрла расстановку.
                battle_now = self.state.get("battle") or {}
                if scene.get("map") and battle_now.get("active") \
                        and not battle_now.get("ready"):
                    map_report = apply_map_block(battle_now, scene["map"])
                    diag.info(f"КАРТА построена: {map_report}")
                    # Размер сетки задаёт сервер, поэтому «модель прислала свой» — это
                    # норма, а не ошибка; в журнал идёт для того, чтобы было видно,
                    # насколько инструкция про «размер не пиши» соблюдается.
                    if map_report.get("size_ignored"):
                        diag.info(f"КАРТА: размер модели {map_report['size_ignored']} "
                                  f"проигнорирован, поле "
                                  f"{battle_now['width']}×{battle_now['height']}")
                    if map_report.get("clamped"):
                        diag.info(f"КАРТА: врагов подтянуто внутрь сетки — "
                                  f"{map_report['clamped']}")
                    if not battle_now.get("ready"):
                        # Блок пришёл, но врагов в нём не было. Считаем попытки:
                        # просить построение вечно значит вечно платить ~190 токенов
                        # за инструкцию, которую модель не выполняет.
                        self.map_attempts += 1
                        diag.warn(f"КАРТА без противников, попытка "
                                  f"{self.map_attempts} из {MAP_BUILD_ATTEMPTS}")
                        if self.map_attempts >= MAP_BUILD_ATTEMPTS:
                            battle_now["ready"] = True
                            diag.warn("сдаюсь: бой пойдёт на пустом поле, "
                                      "врагов расставит хост через /enemy")
                            await self.system("Рассказчик не расставил противников на "
                                              "карте. Хост может добавить их командой "
                                              "/enemy ИМЯ X Y.")
                elif scene.get("map"):
                    print("КАРТА: блок пришёл, но поле уже построено или боя нет — отброшен")
                    diag.warn("КАРТА отброшена: поле уже построено или боя нет")
                elif battle_now.get("active") and not battle_now.get("ready") \
                        and not battle_activated:
                    # Бой идёт, поля нет, и модель блок не прислала. Хосту это надо
                    # видеть: иначе игроки стоят на пустой сетке и не понимают, почему.
                    # На раунде АКТИВАЦИИ боя молчим: поле сейчас достроится отдельным
                    # запросом (build_battle_field), пустое поле здесь — норма.
                    self.map_attempts += 1
                    print("КАРТА: бой активен, но модель не прислала блок — поле пустое")
                    diag.warn(f"блок КАРТА не пришёл, попытка {self.map_attempts} "
                              f"из {MAP_BUILD_ATTEMPTS}")
                    if self.map_attempts >= MAP_BUILD_ATTEMPTS:
                        battle_now["ready"] = True
                        diag.warn("сдаюсь: инструкция построения уходит из промпта")
                # В торговле блоки ПРЕДМЕТЫ и ХП у модели отобраны самим форматом; если
                # она всё же их написала, код молча не применяет — иначе лавка стала бы
                # вторым источником предметов и урона рядом с /buy.
                if self.state.get("scene_type") == "торговля":
                    if items or health:
                        print(f"торговля: отброшены блоки рассказчика "
                              f"(предметов {len(items)}, хп {len(health)})")
                else:
                    loot = self.apply_scene_items(items)
                    hurt = self.apply_scene_hp(health)
                # Перемещения врагов из блока ХОД (этап 19в). Применяются только на
                # готовом поле и только к неигрокам; проверку дистанции и стен делает
                # validate_move — тот же аппарат, что и для хода игрока. Модель
                # ПРЕДЛАГАЕТ ход, код РЕШАЕТ, законен ли он.
                moved_enemies, rejected_moves = self.apply_enemy_moves(scene.get("moves") or [])
                for enemy_name, target in moved_enemies:
                    diag.info(f"ХОД: {enemy_name} → {target}")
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
                # Сроки эффектов тикают ПОСЛЕ навешивания новых: иначе эффект, выданный
                # в этой же сцене на один раунд, исчез бы, не дожив до следующей.
                expired = self.expire_conditions()
                self.state["history"].append({"round": round_number, "actions": actions,
                                              "rolls": rolls, "public": public, "private": private})
                self.state["round"] = round_number + 1
                # Механика этого раунда уже уехала в промпт и в чат: держать её дальше
                # значит пересказывать рассказчику одни и те же спасброски каждый раунд.
                # Ровно та болезнь, которую этап 7 вылечил удалением опоры из промпта сжатия.
                # Сравниваем со СНИМКОМ, а не чистим целиком: пока шёл запрос, могла
                # добавиться свежая строка (второй игрок успел позвать /aid), и её
                # рассказчик ещё не видел.
                self.state["mechanics"] = [text for text in (self.state.get("mechanics") or [])
                                           if text not in mechanics]
                save_state(self.state)
                message = None

        if message:
            await self.broadcast({"type": "error", "message": message})
            return
        if model and model != self.model:
            # Полезно знать: основная модель кончилась, работаем на резервной.
            await self.system(f"Сцену написала резервная модель {model}.")
        if type_changed:
            await self.system(f"Тип сцены: {type_changed}.")
        if initiative:
            # Числа объявляются игрокам, как у спасбросков: порядок ходов решил код,
            # и решение должно быть проверяемым.
            await self.system(self.initiative_phrase(initiative))
        if place_changed:
            await self.system(f"Локация: {place_changed}.")
        await self.send_scene(public, private, model)
        # Изменения сумок объявляются отдельно, а не только цифрами в карточке: код применил
        # чужое решение, и это должно быть видно, иначе бред заметят через час.
        await self.announce_items(loot)
        # Эффекты объявляются по той же причине, и особенно их СНЯТИЕ: снимает их код по
        # сроку, и без объявления игрок увидел бы, что «отравлен» пропал из карточки сам,
        # то есть решил бы, что это сбой.
        for name, text, rounds in effects:
            await self.system(f"{name} получает состояние: {text}"
                              + (f", {rounds_word(rounds)}." if rounds else "."))
        for name, text in expired:
            await self.system(f"{name} больше не «{text}»: срок эффекта вышел.")
        # Здоровье — после сцены и по той же причине, только цена выше: смерть персонажа
        # не должна быть выводом из прозы, её объявляет игра.
        for name, result in hurt:
            await self.announce_hp(name, result, source="scene")
        # Бой активировался этим раундом, а поле ещё пустое: достраиваем его тем же ходом
        # отдельным запросом, чтобы игрок не увидел голую сетку. Делается ПОСЛЕ рассылки
        # прозы (игрок уже читает завязку боя, пока строится карта) и вне блокировки — это
        # сетевой вызов. Ошибка построения не рушит раунд: поле останется пустым, и хост
        # добьёт его через /enemy, ровно как в старой двухфазной схеме.
        if battle_activated:
            await self.build_battle_field(round_number)
        await self.send_state()
        # Сжатие запускаем после рассылки сцены, чтобы игроки не ждали лишний запрос.
        asyncio.create_task(self.maybe_compress())
        # Пока шла генерация, игроки могли заявить действия на следующий раунд: их вызовы
        # maybe_resolve отбились по resolving=True, и без этой строки очередь висела бы
        # до чьей-нибудь новой заявки. Отдельной задачей, а не вызовом: иначе цепочка
        # заготовленных раундов росла бы стеком вызовов.
        #
        # Важно, что это ПОСЛЕ ветки ошибки с её return: при недоступной модели заявки
        # возвращаются в очередь, ожидающих не остаётся, и автоперезапуск здесь молотил бы
        # по API в цикле.
        asyncio.create_task(self.maybe_resolve())

    async def build_battle_field(self, round_number):
        """Достраивает поле боя тем же ходом, когда бой только что начался.

        Раньше карта строилась ТОЛЬКО следующим раундом: сцена объявляла бой, поле
        помечалось неготовым, и до следующей заявки игрока экран показывал пустую сетку
        с одной его фигурой. Решение пользователя — строить сразу: отдельный запрос к
        модели ровно за блоком КАРТА, применение через тот же apply_map_block, что и в
        обычном раунде.

        Отдельный запрос, а не разбор уже полученной сцены: сцена активации боя ещё не
        просила карту (в тот момент scene_type только менялся на «бой»), поэтому блока
        КАРТА в ней нет. Зато теперь battle.active=True и ready=False, значит промпт
        построения соберётся сам через addon_for.

        Ошибка запроса поле не рушит: остаётся пустым, хост добьёт /enemy. Именно так
        вела себя старая двухфазная схема при недоступной модели.
        """
        battle_now = self.state.get("battle") or {}
        if not (battle_now.get("active") and not battle_now.get("ready")):
            return
        scene, error, _model = await generate_scene(
            self.state, {}, {}, self.model, thinking_budget=BATTLE_THINKING_BUDGET)
        async with self.lock:
            battle_now = self.state.get("battle") or {}
            # Пока шёл запрос, бой мог кончиться или поле — построиться (второй игрок
            # успел прокрутить раунд). Тогда достраивать нечего.
            if not (battle_now.get("active") and not battle_now.get("ready")):
                return
            if error or not scene or not scene.get("map"):
                self.map_attempts += 1
                diag.warn(f"достройка поля: карта не пришла ({error or 'нет блока'}), "
                          f"попытка {self.map_attempts} из {MAP_BUILD_ATTEMPTS}")
                if self.map_attempts >= MAP_BUILD_ATTEMPTS:
                    battle_now["ready"] = True
                    diag.warn("сдаюсь: бой пойдёт на пустом поле, врагов добавит /enemy")
                    save_state(self.state)
                    await self.system("Рассказчик не построил поле боя. Можно ходить и "
                                      "начинать бой; хост добавит противников через "
                                      "/enemy ИМЯ X Y.")
                    return
                save_state(self.state)
                await self.system("Поле боя ещё не построено — заяви действие, "
                                  "рассказчик достроит его следующим ходом.")
                return
            map_report = apply_map_block(battle_now, scene["map"])
            diag.info(f"достройка поля: {map_report}")
            if map_report.get("size_ignored"):
                diag.info(f"достройка: размер модели {map_report['size_ignored']} "
                          f"проигнорирован, поле "
                          f"{battle_now['width']}×{battle_now['height']}")
            if map_report.get("clamped"):
                diag.info(f"достройка: врагов подтянуто внутрь сетки — "
                          f"{map_report['clamped']}")
            if not battle_now.get("ready"):
                self.map_attempts += 1
                diag.warn(f"достройка: карта без противников, попытка "
                          f"{self.map_attempts} из {MAP_BUILD_ATTEMPTS}")
                if self.map_attempts >= MAP_BUILD_ATTEMPTS:
                    battle_now["ready"] = True
                    diag.warn("сдаюсь: бой пойдёт на пустом поле, врагов добавит /enemy")
                    await self.system("Рассказчик не расставил противников. Хост может "
                                      "добавить их командой /enemy ИМЯ X Y.")
            save_state(self.state)
        await self.send_state()

    def context_report(self):
        """Что уйдёт в модель на следующем раунде."""
        text, overflow = prompt_builder.build(self.state, {}, {},
                                             budget=self.settings.context_budget_tokens,
                                             max_turns=self.settings.history_turns)
        used = prompt_builder.estimate_tokens(text)
        knowledge = self.state.get("knowledge") or []
        secret_facts = sum(1 for entry in knowledge if entry.get("knows"))
        # Сколько журнал СТОИЛ БЫ, если вернуть его модели. Сам он в промпт больше не идёт,
        # но это то число, которое понадобится, когда речь снова зайдёт о памяти рассказчика.
        pinned = prompt_builder.knowledge_block(knowledge)
        timeline = prompt_builder.events_block(self.state.get("events"))
        return (f"Контекст: ~{used} из {self.settings.context_budget_tokens} токенов. "
                f"Дословно {text.count('[Раунд ')} ходов, всего в логе {len(self.state['history'])}. "
                f"Свёрнуто событий {len(self.state.get('events') or [])}, "
                f"{len(timeline)} из {self.settings.digest_max_chars} симв шкалы, "
                f"~{prompt_builder.estimate_tokens(timeline)} токенов. "
                f"В журнале записей {len(knowledge)} из {KNOWLEDGE_LIMIT}, из них личных "
                f"{secret_facts}; в промпт журнал НЕ идёт "
                f"(стоил бы ~{prompt_builder.estimate_tokens(pinned)} токенов). "
                f"Личных блоков в сцене {len(self.state.get('private') or {})}. "
                f"Ждут сжатия {len(overflow)} ходов.")

    def events_report(self):
        """Названия и границы раундов, но НЕ итоги.

        Итог события хранит атрибуцию тайн, поэтому показывать его в общем чате нельзя.
        Хост читает полный текст в консоли сервера — там он печатается при сворачивании.
        """
        events = self.state.get("events") or []
        if not events:
            return "Свёрнутых событий пока нет, вся история дословная."
        numbered = "\n".join(
            f"{number}. " + ". ".join(part for part in (prompt_builder.round_span(entry),
                                                        entry.get("title") or "без названия")
                                      if part)
            for number, entry in enumerate(events, 1))
        return f"Свёрнуто событий ({len(events)}):\n{numbered}"

    async def close_event(self, writer, name, title):
        """Закрывает арку по команде человека: всё дословное прошлое станет одним событием.

        Границу ставит человек, а не модель. Маркера для этого в промпте намеренно нет:
        шестой вид блока ухудшил бы соблюдение остальных пяти, а взамен дал бы только
        подсказку — решение всё равно за хостом. Предохранитель по бюджету на месте,
        поэтому забытая команда ничего не теряет: сжатие просто случится позже и в
        произвольном месте, то есть ровно как до этого этапа.

        Свежий раунд не щадим: он и так уходит в промпт отдельно, как «Текущая сцена».
        """
        title = " ".join(title.split())[:EVENT_TITLE_CHARS]
        async with self.lock:
            if self.compressing:
                await self.send(writer, {"type": "error",
                                         "message": "Сжатие уже идёт, подожди."})
                return
            turns = list(self.state.get("history") or [])
            if not turns:
                await self.send(writer, {"type": "error",
                                         "message": "Сворачивать нечего: дословной истории нет."})
                return
            self.compressing = True
            # Копия ходов, а не всего состояния: запрос идёт без блокировки, и меняться
            # под руками у него ничего не должно.
            snapshot = json.loads(json.dumps(turns, ensure_ascii=False))
        await self.system(f"{name} закрывает событие «{title or 'без названия'}», "
                          f"рассказчик сворачивает {len(turns)} раундов.")
        error = await self.fold(snapshot, title)
        if error:
            await self.send(writer, {"type": "error",
                                     "message": f"Свернуть не удалось: {error}. "
                                                f"История цела, попробуй ещё раз."})

    async def fold(self, turns, title):
        """Общий путь сворачивания для команды и для предохранителя по бюджету.

        Возвращает текст ошибки или None. Вход: compressing уже выставлен под блокировкой.
        """
        try:
            event, folded, error = await fold_event(self.settings, turns, title)
        except Exception as failure:
            event, folded, error = None, 0, f"{type(failure).__name__}: {failure}"

        async with self.lock:
            self.compressing = False
            if error or not event or not folded:
                if error:
                    print("сжатие контекста не удалось:", error)
                return error or "сжатие не дало результата"
            events, dropped = trim_events((self.state.get("events") or []) + [event],
                                          self.settings.digest_max_chars)
            self.state["events"] = events
            # Свежие ходы могли добавиться, пока шло сжатие — режем только сжатый хвост.
            self.state["history"] = self.state["history"][folded:]
            save_state(self.state)
        # Полный текст события — хосту в консоль. В чат уходит только название: итог
        # хранит чужие тайны.
        print(f"событие «{event['title']}» из {folded} раундов: {event['outcome']}")
        if dropped:
            print(f"вытеснено событий по бюджету шкалы: {dropped}")
        await self.system(f"Свёрнуто {folded} раундов в событие "
                          f"«{event['title'] or 'без названия'}».")
        await self.send_state()
        return None

    async def maybe_compress(self):
        """Предохранитель: сворачивает не влезшие в бюджет ходы, если человек не успел.

        Границу здесь ставит переполнение бюджета, то есть она попадает в произвольное
        место и может разрезать арку пополам. Это хуже, чем /event, но лучше, чем молча
        выкидывать старые ходы из промпта.
        """
        async with self.lock:
            if self.compressing:
                return
            turns = pending_compression(self.state, self.settings)
            if not turns:
                return
            self.compressing = True
            snapshot = json.loads(json.dumps(turns, ensure_ascii=False))
        await self.fold(snapshot, "")


def run_check(settings):
    chain = model_chain(settings)
    print(f"основная модель   : {settings.model}")
    print(f"резервные         : {', '.join(chain[1:]) or 'нет'}")
    print(f"провайдер         : {settings.provider}")
    print(f"ключ API          : {'задан' if settings.api_key else 'НЕ ЗАДАН — сервер пойдёт в локальный режим'}")
    print(f"DoH-эндпоинт      : {settings.doh_endpoint or 'выключен, только системный DNS'}")
    print(f"лимит токенов     : {settings.max_output_tokens}")
    print(f"бюджет контекста  : {settings.context_budget_tokens} токенов "
          f"(до {settings.history_turns} ходов дословно, шкала событий "
          f"до {settings.digest_max_chars} симв.)")
    # Лимиты бесплатного тира на gemini-3.1-flash-lite: 500 запросов в сутки, 15 в минуту,
    # 250 000 входных токенов в минуту. Считаются отдельно для каждой модели.
    print(f"лимиты тира       : 500 запросов в сутки на модель, 15 в минуту — "
          f"для пошаговой игры не ограничение")

    try:
        print(f"системный DNS     : {HOST} -> {socket.gethostbyname(HOST)}")
    except OSError as error:
        print(f"системный DNS     : не резолвит ({error.strerror or error}) — DoH обязателен")

    try:
        addresses = net.resolve(HOST, settings.doh_endpoint)
        print(f"адрес для запроса : {', '.join(addresses)}")
    except net.NetError as error:
        print(f"адрес для запроса : ПРОВАЛ — {error}")
        return 1

    if not settings.api_key:
        print("\nБез ключа проверять API нечего. Впиши ключ выбранного провайдера в secrets.json.")
        return 1

    try:
        models = list_models(settings)
    except (SceneError, net.NetError) as error:
        print(f"список моделей    : ПРОВАЛ — {error}")
        return 1
    print(f"список моделей    : доступно {len(models)}")

    missing = [name for name in chain if name not in models]
    for name in chain:
        print(f"  {name:32} {'НЕ НАЙДЕНА' if name in missing else 'есть'}")
    if settings.model in missing:
        suggestions = ", ".join(m for m in models if m.startswith("gemini"))
        print(f"\nОсновная модель недоступна. Подходящие: {suggestions[:200]}")
        return 1

    try:
        text, used = request_text(settings, "Ответь одним словом по-русски: работает")
    except (SceneError, net.NetError) as error:
        print(f"пробная генерация : ПРОВАЛ — {error}")
        return 1
    print(f"пробная генерация : ok на модели {used}, ответ: {text[:60]!r}")
    if used != settings.model:
        print("  ВНИМАНИЕ: основная модель не ответила, сработала резервная. "
              "Возможно, суточная квота основной уже израсходована.")
    print("\nВсё в порядке, можно запускать сервер.")
    return 0


def main():
    # В собранном exe вывод при перенаправлении буферизуется блоками, и лог кажется пустым,
    # а кодировка берётся не консольная. В терминале оставляем как есть, в файл пишем UTF-8.
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream.isatty():
                stream.reconfigure(line_buffering=True)
            else:
                stream.reconfigure(encoding="utf-8", line_buffering=True)
        except (AttributeError, OSError, ValueError):
            pass
    parser = argparse.ArgumentParser(description="DND AI DM server")
    parser.add_argument("--model", help="имя модели Google")
    parser.add_argument("--list-models", action="store_true", help="показать доступные модели")
    parser.add_argument("--check", action="store_true", help="проверить сеть, ключ и модель")
    args = parser.parse_args()

    # Журнал в файл вдобавок к консоли: у сервера консоль есть, но она закрывается
    # вместе с окном, и разбираться в упавшей сессии постфактум было нечем.
    log_path = diag.setup("server")
    diag.install_hooks("на сервере")
    if log_path:
        print(f"журнал: {log_path}")

    settings = load_config()
    if args.model:
        settings = settings._replace(model=args.model)

    if args.check:
        raise SystemExit(run_check(settings))

    if args.list_models:
        if not settings.api_key:
            print("API key не найден: создай secrets.json или задай переменную выбранного провайдера.")
            return
        try:
            print("\n".join(list_models(settings)))
        except (SceneError, net.NetError) as error:
            print(f"Не удалось получить список моделей: {error}")
        return

    print(f"DND server: {LISTEN_HOST}:{PORT}, model={settings.model}, "
          f"fallback={','.join(model_chain(settings)[1:]) or '-'}, "
          f"{settings.provider} API={'on' if settings.api_key else 'off'}, "
          f"DoH={settings.doh_endpoint or 'off'}")

    async def run():
        server = await asyncio.start_server(GameServer(settings.model, settings).add_client,
                                           LISTEN_HOST, PORT)
        async with server:
            await server.serve_forever()

    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        print("\nСервер остановлен.")


if __name__ == "__main__":
    main()
