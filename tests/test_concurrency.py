"""Проверка многопользовательского поведения во время долгого запроса к нейросети."""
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
import dnd.state as state_mod
import dnd.server as srv
from dnd.parse import parse_scene

tmp = Path(tempfile.mkdtemp()) / "save.json"
config.STATE_FILE = tmp
state_mod.STATE_FILE = tmp

SLOW = 6.0


async def slow_scene(state, actions, rolls, model=None, secret=(), roll_details=None, thinking_budget=0, role=None):
    # Этап 3: сцена приходит разобранной, плюс параметр secret.
    await asyncio.sleep(SLOW)
    return parse_scene("медленная сцена", list(state["players"])), None, "test"


srv.generate_scene = slow_scene

FAILS, OKS = [], []


def check(n, c, e=""):
    (OKS if c else FAILS).append(n)
    print(("  ok   " if c else "  FAIL ") + n + (f" -> {e}" if e else ""))


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


class C:
    async def connect(self, port, name):
        self.r, self.w = await asyncio.open_connection("127.0.0.1", port)
        await self.r.readline()
        self.w.write((json.dumps({"name": name}) + "\n").encode()); await self.w.drain()

    async def cmd(self, t):
        self.w.write((json.dumps({"command": t}, ensure_ascii=False) + "\n").encode()); await self.w.drain()

    async def read_one(self, timeout):
        line = await asyncio.wait_for(self.r.readline(), timeout)
        return json.loads(line)

    async def drain(self, timeout=0.5):
        out = []
        try:
            while True:
                out.append(await self.read_one(timeout))
        except (asyncio.TimeoutError, ConnectionError, OSError):
            pass
        return out


async def main():
    port = free_port()
    game = srv.GameServer("m")
    server = await asyncio.start_server(game.add_client, "127.0.0.1", port)
    a, b = C(), C()
    try:
        await a.connect(port, "Аня"); await a.drain()
        await b.connect(port, "Боря"); await b.drain(); await a.drain()

        await a.cmd("бью")
        await a.drain(); await b.drain()
        await a.cmd("/go")
        await asyncio.sleep(1.0)   # генерация идёт (6с)

        print(f"== пока нейросеть думает ({SLOW}с) ==")
        # Было «lock захвачен на всё время запроса». Именно это и чинили: под блокировкой
        # никто не мог войти в игру, пока идёт генерация. Теперь запрос к модели идёт БЕЗ
        # блокировки, а от параллельного раунда защищает флаг resolving. Следующая проверка
        # в этом же файле требует ровно этого, то есть старое условие ей противоречило.
        check("lock НЕ держится во время запроса к нейросети", not game.lock.locked(),
              game.lock.locked())
        check("от второго раунда защищает флаг resolving", game.resolving is True, game.resolving)

        # новый игрок пытается зайти
        t0 = time.time()
        late = C()
        await late.connect(port, "Опоздавший")
        try:
            st = await late.read_one(timeout=SLOW + 3)
            el = time.time() - t0
            check("новый игрок получает state сразу, а не после генерации", el < 2.0, f"ждал {el:.1f}с (генерация {SLOW}с)")
        except asyncio.TimeoutError:
            check("новый игрок получает state сразу", False, "не дождался вовсе")

        # другой игрок пытается действовать
        t1 = time.time()
        await b.cmd("прячусь")
        got = await b.drain(1.5)
        el2 = time.time() - t1
        check("другой игрок может подать действие во время генерации", any(x.get("type") == "system" for x in got), f"ждал {el2:.1f}с, получил {[x.get('type') for x in got]}")

        # второй /go во время генерации
        await a.cmd("/go")
        rest = await a.drain(SLOW + 4)
        types = [x["type"] for x in rest]
        check("первый /go всё-таки завершился сценой", "scene" in types, types)
        n_scenes = types.count("scene")
        print(f"   сцен получено за оба /go: {n_scenes}; типы: {types}")
        check("второй /go не потерял действие 'прячусь'", n_scenes >= 2 or "прячусь" not in json.dumps(game.state, ensure_ascii=False), f"scenes={n_scenes}")
    finally:
        for cl in (a, b):
            try:
                cl.w.transport.abort()
            except Exception:
                pass
        server.close()
        await asyncio.sleep(0.2)

    print()
    print(f"РЕЗУЛЬТАТ: ok={len(OKS)} fail={len(FAILS)}")
    for f in FAILS:
        print("  FAILED:", f)


asyncio.run(main())
