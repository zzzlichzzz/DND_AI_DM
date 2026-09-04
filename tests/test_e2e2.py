"""Регрессия после правок: протокол, устойчивость к сбоям генерации, состояние."""
import asyncio
import json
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

config.STATE_FILE = Path(tempfile.mkdtemp()) / "save.json"

FAILS, OKS = [], []
CALLS = []
MODE = {"v": "ok"}


async def fake_scene(state, actions, rolls, model=None, secret=(), roll_details=None, thinking_budget=0, role=None):
    # secret появился на этапе 3 (/secret), разобранная сцена вместо строки — тоже.
    CALLS.append({"actions": dict(actions), "rolls": dict(rolls), "model": model,
                  "round": state["round"], "story_in": state["story"], "secret": set(secret)})
    await asyncio.sleep(0.05)
    if MODE["v"] == "ok":
        text = f"[СЦЕНА r{state['round']}] " + "; ".join(f"{n}:{a}" for n, a in actions.items())
        return parse_scene(text, list(state["players"])), None, model
    if MODE["v"] == "error":
        return None, "тестовая ошибка Google API", None
    raise IndexError("list index out of range")   # имитация необработанного падения


srv.generate_scene = fake_scene


def check(name, cond, extra=""):
    (OKS if cond else FAILS).append(name)
    print(("  ok   " if cond else "  FAIL ") + name + (f" -> {extra}" if extra else ""))


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


class C:
    def __init__(self, name):
        self.name = name

    async def connect(self, port):
        self.r, self.w = await asyncio.open_connection("127.0.0.1", port)
        hello = json.loads(await self.r.readline())
        self.w.write((json.dumps({"name": self.name}, ensure_ascii=False) + "\n").encode())
        await self.w.drain()
        return hello

    async def cmd(self, text):
        self.w.write((json.dumps({"command": text}, ensure_ascii=False) + "\n").encode())
        await self.w.drain()

    async def raw(self, data):
        self.w.write(data); await self.w.drain()

    async def drain(self, timeout=0.7):
        out = []
        try:
            while True:
                line = await asyncio.wait_for(self.r.readline(), timeout)
                if not line:
                    out.append({"type": "__EOF__"}); break
                out.append(json.loads(line))
        except (asyncio.TimeoutError, ConnectionError, OSError):
            pass
        return out

    def kill(self):
        try:
            self.w.transport.abort()
        except Exception:
            pass


async def main():
    port = free_port()
    game = srv.GameServer("test-model")
    server = await asyncio.start_server(game.add_client, "127.0.0.1", port)
    a, b = C("Аня"), C("Боря")
    try:
        print("== базовый протокол ==")
        h = await a.connect(port)
        check("hello первым", h.get("type") == "hello", h)
        msgs = await a.drain()
        st = next((m["state"] for m in msgs if m.get("type") == "state"), None)
        check("state после имени", st and "Аня" in st["players"], msgs)
        check("игрок получил дефолты hp", st and st["players"]["Аня"]["max_hp"] == 10, st)
        await b.connect(port); await b.drain(); await a.drain()

        print("== удачный раунд: запускается САМ, когда заявились оба ==")
        await a.cmd("Иду к двери")
        first = await a.drain()
        check("после первой заявки раунд ждёт второго",
              game.state["round"] == 1 and not CALLS,
              (game.state["round"], [m.get("type") for m in first]))
        await b.cmd("Бью гоблина")
        got = await a.drain(2.5)
        types = [m.get("type") for m in got if not (
            m.get("type") == "system" and "записал действие" in m.get("message", ""))]
        # Первый снимок — «раунд пошёл» (этап 34): состояние с resolving=True уезжает
        # игрокам до первого запроса к модели, иначе экран 3-22 секунды не меняется ничем.
        check("state -> rolls -> scene -> state",
              types == ["state", "rolls", "scene", "state"], types)
        final = got[-1]["state"]
        check("раунд продвинулся", final["round"] == 2, final["round"])
        check("история записана", final["history_rounds"] == 1, final["history_rounds"])
        check("история НЕ рассылается клиентам", "history" not in final, list(final))
        check("оба действия в промпте", set(CALLS[-1]["actions"]) == {"Аня", "Боря"}, CALLS[-1]["actions"])
        await b.drain(2.0)

        print("== сбой генерации: раунд не сгорает, сцена не портится ==")
        MODE["v"] = "error"
        story_before = game.state["story"]
        round_before = game.state["round"]
        await a.cmd("прячусь за колонной")
        await a.drain(); await b.drain()
        # Заявился только один из двоих, поэтому раунд запускаем вручную: проверяется сбой
        # генерации, а не условие автозапуска.
        await a.cmd("/go")
        got = await a.drain(2.5)
        types = [m.get("type") for m in got]
        check("клиент НЕ вылетел", "__EOF__" not in types, types)
        check("пришло сообщение об ошибке", "error" in types, types)
        err = next((m for m in got if m.get("type") == "error"), {})
        check("в ошибке есть причина", "тестовая ошибка" in err.get("message", ""), err)
        check("story не испорчена текстом ошибки", game.state["story"] == story_before, game.state["story"][:60])
        check("раунд не продвинулся", game.state["round"] == round_before, game.state["round"])
        check("действие возвращено в очередь", game.actions.get("Аня") == "прячусь за колонной", game.actions)
        check("флаг resolving сброшен", game.resolving is False)
        check("lock отпущен", not game.lock.locked())
        # Автоперезапуск после ошибки НЕ срабатывает намеренно: иначе сервер молотил бы
        # по недоступному API в цикле, пока модель не оживёт.
        check("вернувшаяся в очередь заявка не запустила раунд заново",
              len([c for c in CALLS if c["round"] == round_before]) == 1,
              [c["round"] for c in CALLS])
        await b.drain()

        print("== повторный /go после починки доигрывает сохранённое действие ==")
        MODE["v"] = "ok"
        await a.cmd("/go")
        got = await a.drain(2.5)
        types = [m.get("type") for m in got]
        check("раунд доигран", types == ["state", "rolls", "scene", "state"], types)
        check("действие не потерялось", "Аня" in CALLS[-1]["actions"], CALLS[-1]["actions"])
        check("раунд продвинулся теперь", game.state["round"] == round_before + 1, game.state["round"])
        await b.drain(2.0)

        print("== необработанное исключение внутри генерации не рвёт соединение ==")
        MODE["v"] = "boom"
        await a.cmd("бросаю факел")
        await a.drain(); await b.drain()
        await a.cmd("/go")
        got = await a.drain(2.5)
        types = [m.get("type") for m in got]
        check("клиент жив при IndexError в генераторе", "__EOF__" not in types, types)
        check("пришла ошибка, а не тишина", "error" in types, types)
        MODE["v"] = "ok"
        await b.drain()
        await a.cmd("/roll")
        check("сервер обслуживает дальше", any(m.get("type") == "chat" for m in await a.drain()), "-")
        await b.drain()

        print("== мусор от клиента ==")
        await a.raw("не json\n".encode())
        got = await a.drain()
        check("битый JSON НЕ рвёт соединение (было: рвал)", not any(m.get("type") == "__EOF__" for m in got), [m.get("type") for m in got])
        check("на битый JSON приходит ошибка", any(m.get("type") == "error" for m in got), got)
        await a.raw("[1,2,3]\n".encode())
        got = await a.drain()
        check("JSON-массив игнорируется без падения", not any(m.get("type") == "__EOF__" for m in got), got)
        await a.cmd("/roll")
        check("соединение рабочее после мусора", any(m.get("type") == "chat" for m in await a.drain()), "-")
        await b.drain()

        print("== /hp ==")
        await a.cmd("/hp Боря 3")
        got = await a.drain()
        st = next((m["state"] for m in got if m.get("type") == "state"), None)
        check("/hp меняет hp", st and st["players"]["Боря"]["hp"] == 3, st)
        await b.drain()
        await a.cmd("/hp Нетакой 5")
        got = await a.drain()
        check("/hp с неизвестным игроком даёт подсказку (было: тишина)", any(m.get("type") == "error" for m in got), got)

        print("== второй /go во время обработки ==")
        MODE["v"] = "ok"
        await a.cmd("действие для гонки")
        await a.drain(); await b.drain()
        task = asyncio.create_task(game.resolve_round())
        await asyncio.sleep(0.01)
        await b.cmd("/go")
        got = await b.drain(2.5)
        msgs = [m.get("message", "") for m in got if m.get("type") == "system"]
        check("второй /go отбит понятным сообщением", any("уже обрабатывается" in m for m in msgs), msgs)
        await task
        await a.drain(2.0); await b.drain(2.0)

        print("== новый игрок входит во время генерации ==")
        async def slow(state, actions, rolls, model=None, secret=(), roll_details=None, thinking_budget=0, role=None):
            await asyncio.sleep(2.0)
            return parse_scene("медленная сцена", list(state["players"])), None, model
        srv.generate_scene = slow
        await a.cmd("медленное действие")
        await a.drain(); await b.drain()
        asyncio.create_task(game.resolve_round())
        await asyncio.sleep(0.4)
        check("resolving выставлен", game.resolving is True)
        late = C("Опоздавший")
        loop = asyncio.get_running_loop()
        t0 = loop.time()
        await late.connect(port)
        got = await late.drain(1.0)
        elapsed = loop.time() - t0
        check("новый игрок входит сразу, не ждёт нейросеть", elapsed < 1.5 and any(m.get("type") == "state" for m in got),
              f"{elapsed:.2f}s, {[m.get('type') for m in got]}")
        await asyncio.sleep(2.2)
        srv.generate_scene = fake_scene
        await a.drain(1.0); await b.drain(1.0); late.kill()

        print("== состояние на диске ==")
        reloaded = state_mod.load_state()
        check("сейв читается и нормализуется", "players" in reloaded and reloaded["round"] >= 1, reloaded["round"])
        check("временный файл .tmp не остался", not config.STATE_FILE.with_suffix(".tmp").exists())
    finally:
        a.kill(); b.kill()
        server.close()
        await asyncio.sleep(0.2)

    print()
    print(f"РЕЗУЛЬТАТ: ok={len(OKS)} fail={len(FAILS)}")
    for f in FAILS:
        print("  FAILED:", f)
    return 1 if FAILS else 0


sys.exit(asyncio.run(main()))
