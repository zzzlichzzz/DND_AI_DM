"""Автосжатие на сервере: срабатывает после раунда, не задерживает сцену, безопасно при гонках."""
import asyncio
import json
import socket
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(r"D:\vajno\Godot\DND")
sys.path.insert(0, str(ROOT))

import dnd.config as config
import dnd.server as srv
import dnd.state as state_mod
from dnd.config import load_config
from dnd.parse import parse_scene

config.STATE_FILE = Path(tempfile.mkdtemp()) / "save.json"
FAILS, OKS = [], []
EVENTS = []


def check(n, c, e=""):
    (OKS if c else FAILS).append(n)
    print(("  ok   " if c else "  FAIL ") + n + (f" -> {e}" if e else ""))


SCENE = ("Тяжёлый спёртый воздух подземелья давит на плечи, единственный свет — дрожащее пламя "
         "факела. Перед вами массивная дубовая дверь склепа, окованная потемневшим железом. ")

SCENE_DELAY = {"v": 0.05}
COMPRESS_DELAY = {"v": 0.05}
# Этап 7: сжатие отдаёт событие временной шкалы, а не строку конспекта.
COMPRESS_RESULT = {"event": {"title": "Печать добыта",
                             "outcome": "Отряд добыл Печать и спас Гримвальда.",
                             "from": 0, "to": 0},
                   "error": None}


async def fake_scene(state, actions, rolls, model=None, secret=(), roll_details=None, thinking_budget=0, role=None):
    EVENTS.append("scene:start")
    await asyncio.sleep(SCENE_DELAY["v"])
    EVENTS.append("scene:done")
    return parse_scene(f"[р{state['round']}] " + SCENE, list(state["players"])), None, "test-model"


async def fake_fold(settings, turns, title=""):
    """Заглушка сжатия с новой сигнатурой: состояние ей больше не нужно, только ходы."""
    EVENTS.append("compress:start")
    await asyncio.sleep(COMPRESS_DELAY["v"])
    EVENTS.append("compress:done")
    if COMPRESS_RESULT["error"]:
        return None, 0, COMPRESS_RESULT["error"]
    event = dict(COMPRESS_RESULT["event"], title=title or COMPRESS_RESULT["event"]["title"])
    rounds = [t.get("round") for t in turns if isinstance(t.get("round"), int)]
    event["from"], event["to"] = (min(rounds), max(rounds)) if rounds else (0, 0)
    return event, len(turns), None


srv.generate_scene = fake_scene
srv.fold_event = fake_fold


def digest_text(game):
    """Весь свёрнутый текст одной строкой — чтобы старые проверки читались как раньше."""
    return " ".join(e["outcome"] for e in game.state["events"])


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


class C:
    async def connect(self, port, name):
        self.r, self.w = await asyncio.open_connection("127.0.0.1", port)
        await self.r.readline()
        self.w.write((json.dumps({"name": name}) + "\n").encode()); await self.w.drain()

    async def cmd(self, t):
        self.w.write((json.dumps({"command": t}, ensure_ascii=False) + "\n").encode()); await self.w.drain()

    async def drain(self, timeout=0.8):
        out = []
        try:
            while True:
                line = await asyncio.wait_for(self.r.readline(), timeout)
                if not line:
                    break
                out.append(json.loads(line))
        except (asyncio.TimeoutError, ConnectionError, OSError):
            pass
        return out

    def kill(self):
        try:
            self.w.transport.abort()
        except Exception:
            pass


def seed_history(game, rounds):
    game.state["history"] = [
        {"round": i, "actions": {"Аня": f"д{i}"}, "rolls": {"Аня": 10},
         "public": f"[р{i}] " + SCENE, "private": {}} for i in range(1, rounds + 1)]
    game.state["round"] = rounds + 1
    game.state["story"] = game.state["history"][-1]["public"]
    game.state["events"] = []


async def main():
    port = free_port()
    settings = load_config()._replace(context_budget_tokens=3000, history_turns=1000)
    game = srv.GameServer("test-model", settings)
    server = await asyncio.start_server(game.add_client, "127.0.0.1", port)
    a = C()
    try:
        await a.connect(port, "Аня")
        await a.drain()

        # Раунд запускается САМ, как только заявились все, кто мог. Аня за столом одна,
        # поэтому её заявка всегда последняя и /go больше не нужен: отправка действия
        # и есть запуск раунда.
        async def play(action, timeout=2.0):
            await a.cmd(action)
            return await a.drain(timeout)

        def kinds(messages):
            """Типы сообщений без объявления о принятой заявке.

            Объявление «Аня записал действие. Раунд пошёл.» приходит первым и к порядку
            рассылки раунда отношения не имеет — раньше на его месте был отдельный /go.
            """
            out = []
            for message in messages:
                if message.get("type") == "system" and "записал действие" in message.get("message", ""):
                    continue
                out.append(message.get("type"))
            return out

        print("== короткая история: сжатие не запускается ==")
        EVENTS.clear()
        got = await play("иду вперёд")
        # Первый снимок — «раунд пошёл» (этап 34): сервер рассылает состояние с
        # resolving=True до первого запроса к модели, чтобы клиент показал ожидание.
        # Раньше игрок 3-22 секунды смотрел на неизменившийся экран.
        check("раунд прошёл", kinds(got)[:4] == ["state", "rolls", "scene", "state"],
              kinds(got))
        check("сжатие не вызывалось", "compress:start" not in EVENTS, EVENTS)
        check("шкала событий пуста", game.state["events"] == [], game.state["events"])

        print("== длинная история: сжатие запускается ПОСЛЕ рассылки сцены ==")
        seed_history(game, 200)
        EVENTS.clear()
        got = await play("рублю дверь")
        types = kinds(got)
        check("сцена доехала", "scene" in types, types)
        scene_index = EVENTS.index("scene:done")
        compress_index = EVENTS.index("compress:start") if "compress:start" in EVENTS else -1
        check("сжатие вызвано", compress_index >= 0, EVENTS)
        check("сжатие началось ПОСЛЕ готовности сцены", compress_index > scene_index, EVENTS)
        await asyncio.sleep(0.4)
        got += await a.drain(1.0)
        msgs = [m.get("message", "") for m in got if m.get("type") == "system"]
        check("игроки узнали о сжатии", any("Свёрнуто" in m for m in msgs), msgs)
        check("текст события игрокам НЕ ушёл",
              not any("Гримвальда" in json.dumps(m, ensure_ascii=False) for m in got),
              [m for m in got if "Гримвальда" in json.dumps(m, ensure_ascii=False)])
        check("событие записано", "Гримвальда" in digest_text(game), digest_text(game)[:50])
        check("история укорочена", len(game.state["history"]) < 50, len(game.state["history"]))
        check("свежие ходы остались", game.state["history"][-1]["round"] == 201,
              game.state["history"][-1]["round"])
        check("сейв на диске обновлён",
              "Гримвальда" in " ".join(e["outcome"] for e in state_mod.load_state()["events"]))
        check("флаг compressing сброшен", game.compressing is False)

        print("== сцена не ждёт сжатия ==")
        seed_history(game, 200)
        COMPRESS_DELAY["v"] = 2.5
        EVENTS.clear()
        loop = asyncio.get_running_loop()
        t0 = loop.time()
        got = await play("ещё действие", 1.2)
        scene_time = loop.time() - t0
        check(f"сцена пришла за {scene_time:.1f}с, не дожидаясь 2.5с сжатия",
              any(m.get("type") == "scene" for m in got) and scene_time < 2.0,
              f"{scene_time:.2f}s {kinds(got)}")
        await asyncio.sleep(2.6)
        await a.drain(0.5)
        check("сжатие всё же завершилось", digest_text(game) != "", digest_text(game)[:40])
        COMPRESS_DELAY["v"] = 0.05

        print("== два раунда подряд не запускают двойное сжатие ==")
        seed_history(game, 200)
        COMPRESS_DELAY["v"] = 1.5
        EVENTS.clear()
        await a.cmd("д1")
        await asyncio.sleep(0.3)
        await a.drain(0.3)
        await a.cmd("д2")
        await asyncio.sleep(2.2)
        await a.drain(0.5)
        check("сжатие запускалось один раз", EVENTS.count("compress:start") == 1,
              EVENTS.count("compress:start"))
        COMPRESS_DELAY["v"] = 0.05

        print("== сбой сжатия: игра продолжается, история не теряется ==")
        seed_history(game, 200)
        COMPRESS_RESULT["error"] = "Google перегружен"
        EVENTS.clear()
        before = len(game.state["history"])
        got = await play("действие при сбое")
        await asyncio.sleep(0.4)
        check("сцена пришла несмотря на сбой сжатия", any(m.get("type") == "scene" for m in got),
              kinds(got))
        check("событие не записано", game.state["events"] == [], game.state["events"])
        check("история НЕ обрезана при сбое", len(game.state["history"]) >= before,
              (before, len(game.state["history"])))
        await a.cmd("/roll")
        check("сервер работает дальше", any(m.get("type") == "chat" for m in await a.drain()), "-")
        COMPRESS_RESULT["error"] = None

        print("== размер сообщения state при длинной истории ==")
        seed_history(game, 200)
        game.state["events"] = [{"title": f"событие {i}", "outcome": "и" * 400, "from": i, "to": i}
                                for i in range(20)]
        view = game.state_for("Аня")
        payload = json.dumps({"type": "state", "state": view}, ensure_ascii=False)
        full = json.dumps({"type": "state", "state": game.state}, ensure_ascii=False)
        check(f"клиенту уходит {len(payload)} байт вместо {len(full)}", len(payload) < 4000,
              len(payload))
        check("истории в сообщении нет", "history" not in view, list(view))
        check("шкалы событий в сообщении нет", "events" not in view, list(view))
        check("счётчик раундов истории есть", view["history_rounds"] == 200,
              view["history_rounds"])
        check("счётчик событий есть", view["events_count"] == 20, view["events_count"])
        check("сообщение влезает в лимит строки asyncio (64 КиБ)", len(payload.encode()) < 65536,
              len(payload.encode()))

        print("== бюджет промпта соблюдён на реальном состоянии сервера ==")
        from dnd import prompt as prompt_mod
        seed_history(game, 300)
        text, overflow = prompt_mod.build(game.state, {"Аня": "тест"}, {"Аня": 10},
                                          budget=settings.context_budget_tokens,
                                          max_turns=settings.history_turns)
        used = prompt_mod.estimate_tokens(text)
        check(f"промпт {used} <= бюджета {settings.context_budget_tokens}",
              used <= settings.context_budget_tokens, used)
    finally:
        a.kill()
        server.close()
        await asyncio.sleep(0.2)

    print()
    print(f"РЕЗУЛЬТАТ: ok={len(OKS)} fail={len(FAILS)}")
    for f in FAILS:
        print("  FAILED:", f)
    return 1 if FAILS else 0


sys.exit(asyncio.run(main()))
