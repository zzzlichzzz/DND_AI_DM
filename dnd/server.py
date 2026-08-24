import argparse
import asyncio
import json
import os
import random
import socket
import sys

try:
    from . import net
    from . import prompt as prompt_builder
    from . import rules
    from .google_backend import (HOST, SceneError, fold_event, generate_scene, list_models,
                                 model_chain, pending_compression, request_text)
    from .config import load_config
    from .state import (DEAD, DYING, HP_DEAD, HP_NOT_DYING, HP_NO_CHANGE, HP_TOO_BIG,
                        ITEM_AMBIGUOUS, ITEM_CHARS, ITEM_DUPLICATE, ITEM_FULL, ITEM_MISSING,
                        ITEM_TOO_MANY, PLAYER_TEXT_LIMITS, EVENT_TITLE_CHARS, INVENTORY_LIMIT,
                        KNOWLEDGE_LIMIT, STABLE, apply_death_save, apply_hp, apply_items,
                        can_act, clean_mechanics, clean_options, clean_private, condition_line,
                        knowledge_for, load_state, merge_knowledge, new_player, save_state,
                        set_hp, stabilize, state_of, trim_events)
except ImportError:
    # Поддержка прямого запуска файла из каталога dnd.
    import net
    import prompt as prompt_builder
    import rules
    from google_backend import (HOST, SceneError, fold_event, generate_scene, list_models,
                                model_chain, pending_compression, request_text)
    from config import load_config
    from state import (DEAD, DYING, HP_DEAD, HP_NOT_DYING, HP_NO_CHANGE, HP_TOO_BIG,
                       ITEM_AMBIGUOUS, ITEM_CHARS, ITEM_DUPLICATE, ITEM_FULL, ITEM_MISSING,
                       ITEM_TOO_MANY, PLAYER_TEXT_LIMITS, EVENT_TITLE_CHARS, INVENTORY_LIMIT,
                       KNOWLEDGE_LIMIT, STABLE, apply_death_save, apply_hp, apply_items,
                       can_act, clean_mechanics, clean_options, clean_private, condition_line,
                       knowledge_for, load_state, merge_knowledge, new_player, save_state,
                       set_hp, stabilize, state_of, trim_events)

LISTEN_HOST = "0.0.0.0"
PORT = int(os.getenv("DND_PORT", "8765"))
HELP_TEXT = ("/go завершить раунд, /roll бросить d20, /secret ДЕЙСТВИЕ действие с тайным итогом, "
             "/desc ТЕКСТ описание персонажа, /traits ТЕКСТ характер, /skills ТЕКСТ умения, "
             "/mood ТЕКСТ настроение, /cond ТЕКСТ состояние, "
             "/sheet своя карточка, /hp ИМЯ ЧИСЛО, /players, "
             "/aid ИМЯ помочь умирающему товарищу, "
             "/give ИМЯ ПРЕДМЕТ выдать предмет, /drop ПРЕДМЕТ выбросить свой, /inv своя сумка, "
             "/know ТЕКСТ закрепить факт, /knowledge что закреплено, /forget НОМЕР, "
             "/event НАЗВАНИЕ свернуть законченную арку, /events что уже свёрнуто, "
             "/premise ТЕКСТ задать завязку, /context показать контекст, /help, /quit")
# Команды, которыми игрок правит собственную карточку. Чужую править нельзя: имя берётся
# из соединения, а не из аргумента, поэтому подставить чужого персонажа невозможно.
# mood задаёт только игрок: ROLE запрещает рассказчику решать, что персонаж чувствует.
# cond рассказчик тоже пишет — эффект навязывают извне, — но игрок может снять залипшее.
SHEET_COMMANDS = {"/desc": ("description", "Описание"),
                  "/traits": ("traits", "Характер"),
                  "/skills": ("skills", "Умения"),
                  "/mood": ("mood", "Настроение"),
                  "/cond": ("conditions", "Состояние")}
# Что разрешено персонажу без сознания. Правка карточки — метаданные о персонаже,
# а не его поступок: описание и характер игрок вправе дописывать всегда. /roll ничего
# не меняет и остаётся настольным инструментом. /go разрешён ВСЕМ намеренно: иначе
# одинокий умирающий игрок не смог бы прокрутить собственные спасброски, и игра встала бы
# насмерть — механика оказалась бы сильнее людей за столом.
#
# Запрещены: свободный текст (заявка действия), /secret, /aid и /drop. Первые три —
# поступки персонажа, а /drop потому, что достать вещь из сумки без сознания нельзя.
# Хостовые команды (/hp, /give, /know, /premise, /event) остаются: они про стол, а не
# про персонажа, и отбивать их значило бы наказывать человека за состояние его героя.
UNCONSCIOUS_ALLOWED = {"/go", "/roll", "/sheet", "/players", "/inv", "/knowledge", "/events",
                       "/context", "/help", "/quit", "/hp", "/know", "/forget", "/event",
                       "/premise", "/give", *SHEET_COMMANDS}
# Чем рассказчик снимает состояние: писать пустой блок он не станет, а «нет» напишет.
CONDITION_CLEARED = {"нет", "ничего", "нету", "здоров", "здорова", "норма", "нормально", "-", "—"}
# Клиенту нужны только эти поля. История и конспект — серверный контекст для модели;
# рассылать их значит гонять сотни килобайт каждому игроку каждый раунд.
CLIENT_FIELDS = ("round", "story", "players", "premise", "options")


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
        view["private"] = (self.state.get("private") or {}).get(name, "")
        # Факты тоже фильтруются по адресату: иначе список закреплённых тайн выдал бы,
        # что известно соседу.
        view["knowledge"] = knowledge_for(self.state.get("knowledge"), name)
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
                self.state["players"].setdefault(name, new_player())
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
            if name and writer not in self.displaced:
                await self.system(f"{name} отключился.")
            self.displaced.discard(writer)
            await self.close_writer(writer)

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
        elif command == "/sheet":
            await self.send(writer, {"type": "system", "message": self.sheet_report(name)})
        elif command.partition(" ")[0] == "/give":
            await self.give_item(writer, name, command.partition(" ")[2])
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
            await self.system(f"{name} записал тайное действие. /go запускает ход.")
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
        elif command == "/context":
            await self.send(writer, {"type": "system", "message": self.context_report()})
        elif command == "/help":
            await self.send(writer, {"type": "system", "message": HELP_TEXT})
        elif command == "/quit":
            await self.close_writer(writer)
        else:
            self.actions[name] = command
            await self.system(f"{name} записал действие. /go запускает ход.")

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
        if state == STABLE:
            return (f"{name} стабилизирован, но без сознания, и действовать не может. "
                    f"Нужно лечение: /hp ИМЯ ЧИСЛО от хоста или зелье от товарища по сюжету.")
        return (f"{name} при смерти и без сознания — действовать нельзя. Каждый раунд "
                f"идёт спасброск от смерти: три успеха стабилизируют, три провала убивают. "
                f"Товарищ может помочь командой /aid {name}.")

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

    async def aid(self, writer, name, argument):
        """/aid ИМЯ — попытка стабилизировать умирающего товарища.

        Команда, а не свободный текст, потому что бросок делает КОД. Свободная заявка
        «пытаюсь помочь Ане» ушла бы рассказчику, и он описал бы исход сам — то есть решил
        бы за игру, выжил персонаж или нет.

        Бросок идёт через rules.aid_check, то есть через ту же check, где живёт заглушка
        модификатора. Когда появятся характеристики, этот вызов менять не придётся:
        Мудрость, бонус мастерства и владение Медициной приедут внутрь modifier().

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
        check = rules.aid_check(name)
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
                                             f"d20={check['roll']} против {check['dc']} — "
                                             f"не удалось, можно попробовать снова."})
            self.remember_mechanics(f"{name} пытался стабилизировать {target} и не смог "
                                    f"(бросок {check['roll']} против {check['dc']}).")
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
                    f"против {rules.DEATH_SAVE_DC}{mark.get(result.get('roll'), '')}")
        elif source == "aid":
            head = f"Помощь, {name}: {actor} бросает d20={(check or {}).get('roll')} " \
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
                          STABLE: "стабилизирован, без сознания",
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

    async def announce_hp(self, name, result, source="scene", actor="", check=None):
        """Рассылает изменение здоровья отдельным типом сообщения, как items на этапе 8.

        И готовая строка в message, и структура: имя, дельта, текущие ХП, состояние, бросок.
        Объявляется КАЖДОЕ изменение и КАЖДЫЙ переход состояния — иначе код тихо применяет
        чужое решение, и бред заметят через час. Для здоровья это критичнее, чем для сумки:
        лишний факел не убивает.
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
            self.remember_mechanics(message["message"])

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
        lines.append(f"При себе: {prompt_builder.inventory_line(player.get('inventory')) or 'пусто'}")
        return "\n".join(lines)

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

    def inventory_report(self, name):
        player = self.state["players"].get(name)
        if not player:
            return "Тебя нет в списке игроков."
        line = prompt_builder.inventory_line(player.get("inventory"))
        if not line:
            return "При себе пусто. Предметы выдаёт /give ИМЯ ПРЕДМЕТ."
        return f"При себе ({len(player['inventory'])} из {INVENTORY_LIMIT}): {line}"

    async def add_fact(self, writer, name, text):
        """Закрепляет факт, известный всем. Приватные факты приходят от рассказчика."""
        text = " ".join(text.split())
        if not text:
            await self.send(writer, {"type": "error",
                                     "message": "Формат: /know ТЕКСТ. Факт закрепляется "
                                                "навсегда и не попадает под сжатие."})
            return
        knowledge, dropped = merge_knowledge(self.state["knowledge"], [{"text": text, "knows": []}])
        self.state["knowledge"] = knowledge
        save_state(self.state)
        # Закрепление объявляем всем: так тихо подложить себе «я нашёл легендарный меч»
        # не получится, а хост всегда может убрать факт через /forget.
        await self.system(f"{name} закрепил факт: {text}")
        if dropped:
            print(f"вытеснено закреплённых фактов по лимиту: {dropped}")
        await self.send_state()

    def knowledge_report(self, name):
        facts = knowledge_for(self.state["knowledge"], name)
        if not facts:
            return "Закреплённых фактов, известных тебе, нет."
        numbered = "\n".join(
            f"{number}. {entry['text']}" + (" — знаешь только ты" if entry["secret"] else "")
            for number, entry in enumerate(facts, 1))
        return f"Тебе известно ({len(facts)}):\n{numbered}"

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
        await self.system(f"{name} снял закреплённый факт: {target}")
        await self.send_state()

    def apply_conditions(self, conditions):
        """Навязанные эффекты от рассказчика. Вызывается под блокировкой из resolve_round.

        Инвариант 1 не нарушен: conditions — свободный текст, из него ничего не считается.
        Это память о навешенном эффекте, а не механика. ХП по-прежнему меняет только человек.
        """
        limit = PLAYER_TEXT_LIMITS["conditions"]
        for name, text in conditions.items():
            player = self.state["players"].get(name)
            if player is None:
                continue
            player["conditions"] = "" if text.casefold() in CONDITION_CLEARED else text[:limit]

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
            check = rules.death_save(name)
            result = apply_death_save(player, check["roll"])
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

    async def resolve_round(self):
        async with self.lock:
            if self.resolving:
                await self.system("Раунд уже обрабатывается, подожди рассказчика.")
                return
            # Заявка могла быть подана до того, как персонаж упал: /hp или урон
            # рассказчика меняют состояние между заявкой и /go. Проверяем ещё раз здесь,
            # потому что состояние на момент РАЗРЕШЕНИЯ раунда важнее, чем на момент ввода.
            refused = [name for name in self.actions
                       if not can_act(self.state["players"].get(name, {}))]
            for name in refused:
                self.actions.pop(name, None)
                self.secret.discard(name)
            dying = [name for name, player in self.state["players"].items()
                     if state_of(player) == DYING]
            if not self.actions and not dying:
                await self.system("Нет действий для обработки.")
                return
            # Раунд с одними спасбросками — законный раунд, а не пустой: умирающий имеет
            # право прокрутить свои три броска, даже если он в отряде один и заявлять
            # действия ему нечем.
            actions = dict(self.actions)
            secret = set(self.secret)
            self.actions.clear()
            self.secret.clear()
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
        rolls = {name: random.randint(1, 20) for name in actions}
        if rolls:
            await self.broadcast({"type": "rolls", "rolls": rolls})
        # Снимок того, что уйдёт в промпт: при ошибке генерации эти факты должны остаться
        # в состоянии и уйти в промпт следующей попытки — игроки их уже увидели.
        mechanics = list(self.state.get("mechanics") or [])
        # Запрос к модели идёт без удержания блокировки: иначе новые игроки не смогут войти.
        try:
            scene, error, model = await generate_scene(self.state, actions, rolls, self.model, secret)
        except Exception as failure:
            # Иначе resolving остался бы True и сервер навсегда перестал бы вести раунды.
            scene, error, model = None, f"неожиданная ошибка ({type(failure).__name__}): {failure}", None

        if scene:
            # Предупреждения парсера видит только хост в консоли сервера: игрокам знать,
            # что модель ошиблась именем, незачем, а хосту это единственный след.
            for warning in scene.get("warnings") or []:
                print(f"разметка раунда {round_number}: {warning}")
            # Обращение через get, а не по индексу: KeyError здесь лежит вне try выше
            # и оставил бы resolving=True навсегда, то есть сервер перестал бы вести раунды.
            public = scene.get("public") or ""
            private = clean_private(scene.get("private"))
            options = clean_options(scene.get("options"))
            facts = scene.get("knowledge") or []
            conditions = scene.get("conditions") or {}
            items = scene.get("items") or {}
            health = scene.get("hp") or {}
            if not public and not private:
                # Пустой ответ модели — это отказ, а не сцена. Обращаемся с ним как с ошибкой,
                # чтобы заявки вернулись в очередь и раунд не сгорел.
                error = "рассказчик вернул пустой ответ"
        if error:
            public, private, options, facts, conditions, items, health = "", {}, [], [], {}, {}, {}

        async with self.lock:
            self.resolving = False
            loot = []
            hurt = []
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
                self.state["options"] = options
                knowledge, dropped = merge_knowledge(self.state["knowledge"], facts)
                self.state["knowledge"] = knowledge
                if dropped:
                    print(f"вытеснено закреплённых фактов по лимиту: {dropped}")
                self.apply_conditions(conditions)
                loot = self.apply_scene_items(items)
                hurt = self.apply_scene_hp(health)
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
        await self.send_scene(public, private, model)
        # Изменения сумок объявляются отдельно, а не только цифрами в карточке: код применил
        # чужое решение, и это должно быть видно, иначе бред заметят через час.
        await self.announce_items(loot)
        # Здоровье — после сцены и по той же причине, только цена выше: смерть персонажа
        # не должна быть выводом из прозы, её объявляет игра.
        for name, result in hurt:
            await self.announce_hp(name, result, source="scene")
        await self.send_state()
        # Сжатие запускаем после рассылки сцены, чтобы игроки не ждали лишний запрос.
        asyncio.create_task(self.maybe_compress())

    def context_report(self):
        """Что уйдёт в модель на следующем раунде."""
        text, overflow = prompt_builder.build(self.state, {}, {},
                                             budget=self.settings.context_budget_tokens,
                                             max_turns=self.settings.history_turns)
        used = prompt_builder.estimate_tokens(text)
        knowledge = self.state.get("knowledge") or []
        secret_facts = sum(1 for entry in knowledge if entry.get("knows"))
        pinned = prompt_builder.knowledge_block(knowledge)
        timeline = prompt_builder.events_block(self.state.get("events"))
        return (f"Контекст: ~{used} из {self.settings.context_budget_tokens} токенов. "
                f"Дословно {text.count('[Раунд ')} ходов, всего в логе {len(self.state['history'])}. "
                f"Свёрнуто событий {len(self.state.get('events') or [])}, "
                f"{len(timeline)} из {self.settings.digest_max_chars} симв шкалы, "
                f"~{prompt_builder.estimate_tokens(timeline)} токенов. "
                f"Закреплено фактов {len(knowledge)} из {KNOWLEDGE_LIMIT}, из них тайных "
                f"{secret_facts}, ~{prompt_builder.estimate_tokens(pinned)} токенов, не сжимаются. "
                f"Личных блоков в сцене {len(self.state.get('private') or {})}, "
                f"вариантов действий {len(self.state.get('options') or [])}. "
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
