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
    from .google_backend import (HOST, SceneError, fold_event, generate_scene, list_models,
                                 model_chain, pending_compression, request_text)
    from .config import load_config
    from .state import (ITEM_AMBIGUOUS, ITEM_CHARS, ITEM_DUPLICATE, ITEM_FULL, ITEM_MISSING,
                        ITEM_TOO_MANY, PLAYER_TEXT_LIMITS, EVENT_TITLE_CHARS, INVENTORY_LIMIT,
                        KNOWLEDGE_LIMIT, apply_items, clean_options, clean_private,
                        knowledge_for, load_state, merge_knowledge, new_player, save_state,
                        trim_events)
except ImportError:
    # Поддержка прямого запуска файла из каталога dnd.
    import net
    import prompt as prompt_builder
    from google_backend import (HOST, SceneError, fold_event, generate_scene, list_models,
                                model_chain, pending_compression, request_text)
    from config import load_config
    from state import (ITEM_AMBIGUOUS, ITEM_CHARS, ITEM_DUPLICATE, ITEM_FULL, ITEM_MISSING,
                       ITEM_TOO_MANY, PLAYER_TEXT_LIMITS, EVENT_TITLE_CHARS, INVENTORY_LIMIT,
                       KNOWLEDGE_LIMIT, apply_items, clean_options, clean_private,
                       knowledge_for, load_state, merge_knowledge, new_player, save_state,
                       trim_events)

LISTEN_HOST = "0.0.0.0"
PORT = int(os.getenv("DND_PORT", "8765"))
HELP_TEXT = ("/go завершить раунд, /roll бросить d20, /secret ДЕЙСТВИЕ действие с тайным итогом, "
             "/desc ТЕКСТ описание персонажа, /traits ТЕКСТ характер, /skills ТЕКСТ умения, "
             "/mood ТЕКСТ настроение, /cond ТЕКСТ состояние, "
             "/sheet своя карточка, /hp ИМЯ ЧИСЛО, /players, "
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
        if command == "/go":
            await self.resolve_round()
        elif command == "/roll":
            await self.broadcast({"type": "chat", "message": f"{name} бросает d20: {random.randint(1, 20)}"})
        elif command.startswith("/hp "):
            parts = command.split()
            if len(parts) == 3 and parts[2].lstrip("-").isdigit() and parts[1] in self.state["players"]:
                player = self.state["players"][parts[1]]
                player["hp"] = max(0, min(player["max_hp"], int(parts[2])))
                save_state(self.state)
                await self.send_state()
            else:
                await self.send(writer, {"type": "error", "message": "Формат: /hp ИМЯ ЧИСЛО (имя должно быть в списке игроков)."})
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
        lines = [f"{name}: {player.get('hp')}/{player.get('max_hp')} HP"]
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

    async def resolve_round(self):
        async with self.lock:
            if self.resolving:
                await self.system("Раунд уже обрабатывается, подожди рассказчика.")
                return
            if not self.actions:
                await self.system("Нет действий для обработки.")
                return
            actions = dict(self.actions)
            secret = set(self.secret)
            self.actions.clear()
            self.secret.clear()
            self.resolving = True
            round_number = self.state["round"]

        rolls = {name: random.randint(1, 20) for name in actions}
        await self.broadcast({"type": "rolls", "rolls": rolls})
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
            if not public and not private:
                # Пустой ответ модели — это отказ, а не сцена. Обращаемся с ним как с ошибкой,
                # чтобы заявки вернулись в очередь и раунд не сгорел.
                error = "рассказчик вернул пустой ответ"
        if error:
            public, private, options, facts, conditions, items = "", {}, [], [], {}, {}

        async with self.lock:
            self.resolving = False
            loot = []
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
                self.state["history"].append({"round": round_number, "actions": actions,
                                              "rolls": rolls, "public": public, "private": private})
                self.state["round"] = round_number + 1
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
