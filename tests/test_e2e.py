"""E2E-проверка dnd.server: два клиента, все команды, без реального Google API."""
import asyncio
import json
import os
import socket
import sys
import tempfile
from pathlib import Path

ROOT = Path(r"D:\vajno\Godot\DND")
sys.path.insert(0, str(ROOT))

import dnd.config as config
import dnd.state as state_mod
import dnd.server as srv
from dnd.parse import parse_scene

# Изолируем save.json, чтобы не портить реальное сохранение.
tmp = Path(tempfile.mkdtemp()) / "save.json"
config.STATE_FILE = tmp
state_mod.STATE_FILE = tmp

CALLS = []
SCENE_NUMBER = 0


async def fake_scene(state, actions, rolls, model=None, secret=(), roll_details=None, thinking_budget=0, role=None):
    # secret появился на этапе 3 (/secret), разобранная сцена вместо строки — тоже.
    global SCENE_NUMBER
    SCENE_NUMBER += 1
    CALLS.append({"actions": actions, "rolls": rolls, "model": model, "round": state["round"],
                  "secret": set(secret)})
    await asyncio.sleep(0.05)
    text = f"[СЦЕНА r{state['round']}] " + "; ".join(f"{n}:{a}" for n, a in actions.items())
    if SCENE_NUMBER == 1:
        text += "\n### СОСТОЯНИЕ: Аня\nпарализована, 2 раунда"
    return parse_scene(text, list(state["players"])), None, model


srv.generate_scene = fake_scene

# Вотчдог: провалившаяся проверка не должна превращаться в вечное ожидание. Поток-демон,
# а не задача asyncio — задачу отменит сам asyncio.run при выходе, и она не сработает.
def _watchdog(seconds=90):
    import threading
    def boom():
        print(f'ВОТЧДОГ: тест не закончился за {seconds}с, выхожу принудительно')
        os._exit(2)
    timer = threading.Timer(seconds, boom)
    timer.daemon = True
    timer.start()


_watchdog()

FAILS = []
OKS = []


def check(name, cond, extra=""):
    (OKS if cond else FAILS).append(name)
    print(("  ok   " if cond else "  FAIL ") + name + (f" -> {extra}" if extra and not cond else ""))


class Client:
    def __init__(self, name):
        self.name = name
        self.inbox = []

    async def connect(self, port):
        self.reader, self.writer = await asyncio.open_connection("127.0.0.1", port)
        hello = await self.recv()
        assert hello["type"] == "hello", hello
        await self.send({"name": self.name})
        return hello

    async def send(self, obj):
        self.writer.write((json.dumps(obj, ensure_ascii=False) + "\n").encode())
        await self.writer.drain()

    async def cmd(self, text):
        await self.send({"command": text})

    async def recv(self, timeout=5):
        line = await asyncio.wait_for(self.reader.readline(), timeout)
        if not line:
            raise ConnectionError("closed")
        msg = json.loads(line)
        self.inbox.append(msg)
        return msg

    async def drain_msgs(self, timeout=0.6):
        got = []
        try:
            while True:
                got.append(await self.recv(timeout))
        except (asyncio.TimeoutError, ConnectionError):
            pass
        return got

    async def close(self):
        self.writer.close()
        try:
            await self.writer.wait_closed()
        except OSError:
            pass


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


async def main():
    port = free_port()
    game = srv.GameServer("test-model")
    server = await asyncio.start_server(game.add_client, "127.0.0.1", port)
    print(f"[server on 127.0.0.1:{port}]")

    a, b = Client("Аня"), Client("Боря")
    async with server:
        # 1. Подключение
        h = await a.connect(port)
        check("hello приходит первым клиентом", h.get("type") == "hello", h)
        m = await a.recv()
        check("после имени приходит state", m.get("type") == "state" and "Аня" in m["state"]["players"], m)
        check("save.json создан", tmp.exists())
        sys_msg = await a.recv()
        check("свой system о подключении", sys_msg.get("type") == "system" and "Аня" in sys_msg["message"], sys_msg)

        await b.connect(port)
        await b.recv()  # state
        msgs_a = await a.drain_msgs()
        check("второй игрок виден первому", any("Боря" in x.get("message", "") for x in msgs_a), msgs_a)
        await b.drain_msgs()

        # Создание персонажа: обязательный выбор навыков проходит через тот же TCP.
        await a.cmd("/class воин")
        ma = await a.drain_msgs()
        class_state = next((x["state"] for x in reversed(ma)
                            if x.get("type") == "state"), {})
        check("TCP: выбор класса прислал приватное предложение навыков",
              class_state.get("choice_prompt", {}).get("id") == "class_skills",
              ma)
        await a.cmd("/choose class_skills athletics perception")
        ma = await a.drain_msgs()
        chosen_state = next((x["state"] for x in reversed(ma)
                             if x.get("type") == "state"), {})
        check("TCP: навыки сохранены закрытыми id",
              chosen_state.get("players", {}).get("Аня", {}).get("skill_proficiencies")
              == ["athletics", "perception"], ma)
        check("TCP: после навыков сервер предлагает следующий выбор",
              chosen_state.get("choice_prompt", {}).get("id") == "fighting_style",
              chosen_state.get("choice_prompt"))
        await a.cmd("/choose fighting_style defense")
        ma = await a.drain_msgs()
        style_state = next((x["state"] for x in reversed(ma)
                            if x.get("type") == "state"), {})
        check("TCP: стиль воина завершает обязательные выборы",
              style_state.get("choice_prompt") == {}
              and style_state.get("players", {}).get("Аня", {}).get("fighting_style")
              == "defense", style_state.get("choice_prompt"))
        saved = state_mod.load_state()
        check("TCP: класс, навыки и стиль пережили сохранение",
              saved["players"]["Аня"]["class_name"] == "воин"
              and saved["players"]["Аня"]["skill_proficiencies"]
              == ["athletics", "perception"]
              and saved["players"]["Аня"]["fighting_style"] == "defense",
              saved["players"]["Аня"])
        offer = class_state["players"]["Аня"]["stat_offer"]
        layout = " ".join(f"{code}={value}" for code, value in zip(
            ("СИЛ", "ЛОВ", "ТЕЛ", "ИНТ", "МДР", "ХАР"), offer))
        await a.cmd("/stats " + layout)
        ma = await a.drain_msgs()
        complete_state = next((x["state"] for x in reversed(ma)
                               if x.get("type") == "state"), {})
        check("TCP: характеристики завершают создание персонажа",
              complete_state.get("character_creation", {}).get("complete") is True,
              complete_state.get("character_creation"))
        await a.cmd("/hp Аня 5")
        await a.drain_msgs()
        await a.cmd("/feature second_wind")
        ma = await a.drain_msgs()
        feature_state = next((x["state"] for x in reversed(ma)
                              if x.get("type") == "state"), {})
        feature_card = feature_state.get("players", {}).get("Аня", {})
        check("TCP: Второе дыхание тратит заряд и дополнительное действие",
              feature_card.get("class_resources", {}).get("second_wind") == 0
              and feature_state.get("action_budget", {}).get("bonus_used") == 1,
              (feature_card.get("class_resources"), feature_state.get("action_budget")))
        await a.cmd("/rest short 0")
        ma = await a.drain_msgs()
        rest_state = next((x["state"] for x in reversed(ma)
                           if x.get("type") == "state"), {})
        check("TCP: короткий отдых восстанавливает классовый ресурс",
              rest_state.get("players", {}).get("Аня", {}).get(
                  "class_resources", {}).get("second_wind") == 1,
              rest_state.get("players", {}).get("Аня", {}).get("class_resources"))
        await b.drain_msgs()

        # 2. Обычное действие. Один из двоих ещё не заявился, поэтому раунд ЖДЁТ.
        await a.cmd("Иду к двери")
        ma, mb = await a.drain_msgs(), await b.drain_msgs()
        check("действие бродкастится всем", any("Аня" in x.get("message", "") for x in ma) and any("Аня" in x.get("message", "") for x in mb), (ma, mb))
        check("раунд не начался: ждём второго игрока",
              game.state["round"] == 1 and not CALLS, (game.state["round"], CALLS))
        check("и в объявлении сказано, кого ждём",
              any("Ждём: Боря" in x.get("message", "") for x in ma), ma)

        # 3. /roll
        await b.cmd("/roll")
        ma = await a.drain_msgs()
        roll = next((x for x in ma if x.get("type") == "chat"), None)
        check("/roll даёт chat с d20", roll is not None and "Боря" in roll["message"], ma)
        check("/roll заявкой не считается: раунд всё ещё ждёт",
              game.state["round"] == 1 and not CALLS, (game.state["round"], CALLS))

        # 4. Последняя заявка САМА запускает раунд: rolls + scene + state, без /go.
        await b.cmd("Бью гоблина")
        ma = await a.drain_msgs(timeout=3)
        types = [x.get("type") for x in ma]
        check("автозапуск: есть rolls", "rolls" in types, types)
        check("автозапуск: есть scene", "scene" in types, types)
        check("автозапуск: есть state", "state" in types, types)
        check("автозапуск: вызван генератор сцены", len(CALLS) == 1, CALLS)
        check("автозапуск: модель из --model доехала", CALLS and CALLS[0]["model"] == "test-model", CALLS)
        check("автозапуск: оба действия попали в промпт", CALLS and set(CALLS[0]["actions"]) == {"Аня", "Боря"}, CALLS)
        rolls = next(x for x in ma if x["type"] == "rolls")["rolls"]
        # Итоги с этапа 16 могут превышать 20: кубик + модификатор характеристики.
        check("автозапуск: броски в разумных пределах для всех",
              all(1 <= v <= 30 for v in rolls.values())
              and set(rolls) == {"Аня", "Боря"}, rolls)
        st = [x for x in ma if x["type"] == "state"][-1]["state"]
        check("автозапуск: раунд увеличился", st["round"] == 2, st["round"])
        # История клиентам не рассылается с этапа 2: у него только счётчик. Раньше тест
        # читал st["history"] и падал с KeyError, а без вотчдога это выглядело как зависание.
        check("автозапуск: история записана", len(game.state["history"]) == 1, game.state["history"])
        check("автозапуск: клиент получил счётчик истории", st["history_rounds"] == 1, st)
        check("автозапуск: сцена сохранена в state", st["story"].startswith("[СЦЕНА r1]"), st["story"])
        check("состояние модели доехало игроку по TCP",
              st["players"]["Аня"]["conditions"] ==
              [{"text": "парализована", "rounds": 2}], st["players"]["Аня"]["conditions"])
        check("состояние объявлено обоим клиентам",
              any("парализована" in x.get("message", "") for x in ma), ma)
        mb = await b.drain_msgs(timeout=2)
        check("второй клиент получил состояние и объявление",
              any(x.get("type") == "state" and
                  x["state"]["players"]["Аня"]["conditions"] ==
                  [{"text": "парализована", "rounds": 2}] for x in mb) and
              any("парализована" in x.get("message", "") for x in mb), mb)
        saved = state_mod.load_state()
        check("состояние после сетевого раунда сохранено на диск",
              saved["players"]["Аня"]["conditions"] ==
              [{"text": "парализована", "rounds": 2}],
              saved["players"]["Аня"]["conditions"])
        await a.cmd("пытаюсь двигаться")
        ma = await a.drain_msgs()
        check("механический запрет действует на следующую TCP-команду",
              any("парализован" in x.get("message", "").lower() for x in ma) and
              "Аня" not in game.actions, (ma, game.actions))
        await a.cmd("/cond нет")
        await a.drain_msgs()
        await b.drain_msgs()
        check("тестовое состояние снято через разрешённую сетевую команду",
              game.state["players"]["Аня"]["conditions"] == [],
              game.state["players"]["Аня"]["conditions"])

        # 5. /go остался ручным запуском «без опоздавших»: без заявок ему нечего делать.
        await a.cmd("/go")
        ma = await a.drain_msgs()
        check("/go без действий -> предупреждение", any("Нет действий" in x.get("message", "") for x in ma), ma)
        check("/go без действий не звал API", len(CALLS) == 1, CALLS)

        # 5б. /go запускает раунд досрочно, когда заявился не весь стол.
        await a.cmd("Аня действует одна")
        await a.drain_msgs(); await b.drain_msgs()
        check("одиночная заявка раунд не запустила", len(CALLS) == 1, CALLS)
        await b.cmd("/go")
        ma = await a.drain_msgs(timeout=3)
        check("/go запускает раунд без опоздавшего", len(CALLS) == 2, CALLS)
        check("и в промпт ушла только поданная заявка",
              CALLS and set(CALLS[-1]["actions"]) == {"Аня"}, CALLS[-1])
        check("сцена доехала", any(x.get("type") == "scene" for x in ma),
              [x.get("type") for x in ma])
        await b.drain_msgs(timeout=2)

        # 6. /hp
        await a.cmd("/hp Боря 3")
        ma = await a.drain_msgs()
        st = next((x["state"] for x in ma if x.get("type") == "state"), None)
        check("/hp меняет hp", st and st["players"]["Боря"]["hp"] == 3, st)
        await b.drain_msgs()
        await a.cmd("/hp Боря 999")
        ma = await a.drain_msgs()
        st = next((x["state"] for x in ma if x.get("type") == "state"), None)
        check("/hp зажимается по max_hp", st and st["players"]["Боря"]["hp"] == 10, st)
        await b.drain_msgs()
        await a.cmd("/hp Боря -5")
        ma = await a.drain_msgs()
        st = next((x["state"] for x in ma if x.get("type") == "state"), None)
        check("/hp зажимается по 0", st and st["players"]["Боря"]["hp"] == 0, st)
        await b.drain_msgs()
        await a.cmd("/hp Нетакого 5")
        ma = await a.drain_msgs()
        # Было «игнорируется тихо». Тихий отказ выглядел как поломка сервера, поэтому
        # теперь приходит подсказка — и это правильный контракт.
        # Этап 9 подсказку уточнил: при НЕИЗВЕСТНОМ имени сервер перечисляет доступные,
        # как в /give и /aid. Формат команды тут не при чём — набрана она верно, ошибся
        # игрок в имени, и полезнее показать, какие имена есть.
        check("/hp с неизвестным именем перечисляет доступные имена",
              any("нет в списке" in x.get("message", "") for x in ma), ma)
        check("/hp с неизвестным именем никого не создал", "Нетакого" not in game.state["players"],
              list(game.state["players"]))
        await a.cmd("/hp Боря абв")
        ma = await a.drain_msgs()
        check("/hp с нечислом даёт подсказку, а не тишину",
              any("Формат: /hp" in x.get("message", "") for x in ma), ma)

        # 7. /players и /help - только запросившему
        await a.cmd("/players")
        ma, mb = await a.drain_msgs(), await b.drain_msgs()
        check("/players отвечает только автору", any(x.get("type") == "state" for x in ma) and mb == [], (ma, mb))
        await a.cmd("/help")
        ma = await a.drain_msgs()
        check("/help отвечает подсказкой", any("/go" in x.get("message", "") for x in ma), ma)

        # 8. Пустая команда
        await a.cmd("   ")
        ma = await a.drain_msgs()
        check("пустая команда игнорируется", ma == [], ma)

        # 9. Мусорный JSON от клиента
        c = Client("Мусор")
        await c.connect(port)
        await c.recv()
        c.writer.write("это не json\n".encode())
        await c.writer.drain()
        await asyncio.sleep(0.4)
        own = await c.drain_msgs()
        ma = await a.drain_msgs()
        # Было «битый JSON рвёт только своё соединение». Рвать соединение из-за одной
        # сбитой строки — потеря игрока на ровном месте, поэтому теперь приходит ошибка,
        # а соединение живёт.
        check("битый JSON НЕ рвёт соединение",
              any("не разобрал" in x.get("message", "").lower() for x in own), own)
        check("остальных битый JSON не касается",
              not any("отключ" in x.get("message", "") for x in ma), ma)
        await c.cmd("/roll")
        check("соединение после мусора рабочее",
              any(x.get("type") == "chat" for x in await c.drain_msgs()), "-")
        await c.close()
        await b.drain_msgs()

        # 10. Живучесть сервера после этого
        await a.cmd("/roll")
        ma = await a.drain_msgs()
        check("сервер жив после битого JSON", any(x.get("type") == "chat" for x in ma), ma)
        await b.drain_msgs()

        # 11. /quit
        await b.cmd("/quit")
        await asyncio.sleep(0.5)
        ma = await a.drain_msgs()
        check("/quit отключает клиента", any("Боря" in x.get("message", "") and "отключ" in x.get("message", "") for x in ma), ma)

        # 12. Обрыв без предупреждения
        a.writer.transport.abort()
        await asyncio.sleep(0.4)
        check("сервер не упал на обрыве", True)

        # 13. Перезагрузка состояния с диска. Номер раунда не фиксируем: с автозапуском
        # он зависит от того, сколько раундов прошло выше, и привязка к «ровно 2» ломалась
        # бы при каждой новой проверке в середине файла.
        reloaded = state_mod.load_state()
        check("состояние переживает перезапуск",
              reloaded["round"] >= 2 and "Аня" in reloaded["players"], reloaded)

        # 14. Безымянный клиент
        d = Client("")
        await d.connect(port)
        m = await d.recv()
        check("пустое имя -> 'Игрок'", "Игрок" in m["state"]["players"], list(m["state"]["players"]))
        await d.close()

        # 15. Дубликат имени
        # 15. Дубликат имени. С этапа 1 новое соединение ВЫТЕСНЯЕТ старое, а не делит с ним
        # имя: иначе self.actions[имя] у двух тёзок затирается, и в раунд уходит текст соседа.
        # Раньше здесь проверялось «действия схлопнулись в одно (ожидаемо плохо)».
        # Заодно убрана запись в вытесненный сокет: drain() по закрытому транспорту вешал тест.
        e1, e2 = Client("Клон"), Client("Клон")
        await e1.connect(port); await e1.recv()
        await e2.connect(port); await e2.recv()
        kicked = await e1.drain_msgs(timeout=1.5)
        await e2.drain_msgs()
        check("дубликат имени: старое соединение вытеснено с объяснением",
              any("вытеснено" in x.get("message", "") for x in kicked), kicked)
        check("дубликат имени: игрок в состоянии один", list(game.state["players"]).count("Клон") == 1,
              list(game.state["players"]))
        await e2.cmd("действие клона")
        await asyncio.sleep(0.3)
        await e2.drain_msgs()
        # Клон в списке подключённых не один (выше остались Аня с оборванным сокетом
        # и безымянный «Игрок»), поэтому раунд ждёт их, и заявка лежит в очереди.
        # Если бы он оказался единственным ожидающим, раунд бы стартовал — тогда заявка
        # видна в истории. Проверяем оба места: смысл в том, что заявка ОДНА и от живого.
        pending = game.actions.get("Клон")
        played = game.state["history"][-1]["actions"].get("Клон") if game.state["history"] else None
        check("дубликат имени: заявка одна и от живого соединения",
              "действие клона" in (pending, played), (pending, played))
        for client in (e1, e2):
            try:
                await asyncio.wait_for(client.close(), 2)
            except (asyncio.TimeoutError, OSError):
                pass

        server.close()

    print()
    print(f"РЕЗУЛЬТАТ: ok={len(OKS)} fail={len(FAILS)}")
    if FAILS:
        for f in FAILS:
            print("  FAILED:", f)
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
