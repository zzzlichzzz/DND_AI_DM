"""Обрыв соединения с RST (тот самый WinError 64), устойчивость save.json."""
import asyncio
import json
import socket
import struct
import sys
import tempfile
import traceback
from pathlib import Path

ROOT = Path(r"D:\vajno\Godot\DND")
sys.path.insert(0, str(ROOT))

import dnd.config as config
import dnd.server as srv
from dnd.parse import parse_scene
import dnd.state as state_mod

config.STATE_FILE = Path(tempfile.mkdtemp()) / "save.json"

FAILS, OKS = [], []
TRACEBACKS = []


def check(n, c, e=""):
    (OKS if c else FAILS).append(n)
    print(("  ok   " if c else "  FAIL ") + n + (f" -> {e}" if e else ""))


async def scene(state, actions, rolls, model=None, secret=(), roll_details=None, thinking_budget=0, role=None):
    # Этап 3: сервер ждёт разобранную сцену и передаёт secret.
    return parse_scene("сцена", list(state["players"])), None, "test"


srv.generate_scene = scene


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


async def main():
    port = free_port()
    game = srv.GameServer("m")
    server = await asyncio.start_server(game.add_client, "127.0.0.1", port)

    loop = asyncio.get_running_loop()

    def catch(loop_, context):
        TRACEBACKS.append(context.get("message", "") + " | " + repr(context.get("exception")))

    loop.set_exception_handler(catch)

    print("== резкий обрыв с RST (SO_LINGER=0) — воспроизведение WinError 64 ==")
    for i in range(6):
        s = socket.create_connection(("127.0.0.1", port), timeout=5)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
        await asyncio.to_thread(s.recv, 4096)  # hello
        s.sendall((json.dumps({"name": f"Рвущийся{i}"}, ensure_ascii=False) + "\n").encode())
        await asyncio.sleep(0.15)
        s.sendall((json.dumps({"command": "какое-то действие"}, ensure_ascii=False) + "\n").encode())
        await asyncio.sleep(0.05)
        s.close()  # RST вместо FIN
        await asyncio.sleep(0.25)

    check("сервер жив после 6 обрывов с RST", True)
    check("необработанных исключений в event loop нет", not TRACEBACKS, TRACEBACKS[:2])

    print("== обрыв во время рассылки сцены ==")
    victims = []
    for i in range(4):
        s = socket.create_connection(("127.0.0.1", port), timeout=5)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
        await asyncio.to_thread(s.recv, 4096)
        s.sendall((json.dumps({"name": f"Игрок{i}"}, ensure_ascii=False) + "\n").encode())
        victims.append(s)
    await asyncio.sleep(0.3)
    good = socket.create_connection(("127.0.0.1", port), timeout=5)
    await asyncio.to_thread(good.recv, 4096)
    good.sendall((json.dumps({"name": "Живой"}, ensure_ascii=False) + "\n").encode())
    await asyncio.sleep(0.3)
    good.sendall((json.dumps({"command": "живу"}, ensure_ascii=False) + "\n").encode())
    await asyncio.sleep(0.2)
    for s in victims:
        s.close()
    good.sendall((json.dumps({"command": "/go"}, ensure_ascii=False) + "\n").encode())
    await asyncio.sleep(1.2)
    good.settimeout(2)

    def slurp():
        data = b""
        try:
            while True:
                chunk = good.recv(65536)
                if not chunk:
                    break
                data += chunk
        except (socket.timeout, TimeoutError, OSError):
            pass
        return data

    received = await asyncio.to_thread(slurp)
    kinds = [json.loads(x)["type"] for x in received.decode("utf-8", "replace").splitlines() if x.strip()]
    check("живой клиент получил сцену несмотря на обрывы", "scene" in kinds, kinds)
    check("мёртвые клиенты выкинуты из списка", len(game.clients) <= 1, len(game.clients))
    check("исключений в event loop по-прежнему нет", not TRACEBACKS, TRACEBACKS[:2])
    good.close()
    server.close()
    await asyncio.sleep(0.3)

    print("== save.json: битый, пустой, обрезанный, старого формата ==")
    cases = [
        ("битый JSON", "{ это не json"),
        ("пустой файл", ""),
        ("обрезанный на середине", '{"round": 3, "story": "текст", "play'),
        ("массив вместо объекта", "[1,2,3]"),
        ("нет ключа players", '{"round": 5, "story": "s"}'),
        ("players не словарь", '{"round": 2, "story": "s", "players": [], "history": []}'),
        ("игрок без max_hp", '{"round": 2, "story": "s", "players": {"А": {"hp": 4}}, "history": []}'),
        ("hp больше max_hp", '{"round": 2, "story": "s", "players": {"А": {"hp": 99, "max_hp": 10}}, "history": []}'),
        ("round строкой", '{"round": "пять", "story": "s", "players": {}, "history": []}'),
        ("history не список", '{"round": 1, "story": "s", "players": {}, "history": 5}'),
    ]
    for label, content in cases:
        path = Path(tempfile.mkdtemp()) / "save.json"
        config.STATE_FILE = path
        path.write_text(content, encoding="utf-8")
        try:
            st = state_mod.load_state()
            ok = (isinstance(st, dict) and isinstance(st.get("players"), dict)
                  and isinstance(st.get("history"), list) and isinstance(st.get("round"), int)
                  and st["round"] >= 1 and isinstance(st.get("story"), str))
            extra = ""
            if ok and st["players"]:
                p = next(iter(st["players"].values()))
                ok = p["hp"] <= p["max_hp"] and p["hp"] >= 0
                extra = f"hp={p['hp']}/{p['max_hp']}"
            check(f"save.json: {label}", ok, extra or str(st)[:70])
        except Exception as e:
            check(f"save.json: {label}", False, f"{type(e).__name__}: {e}")

    print("== сервер стартует на битом сейве ==")
    path = Path(tempfile.mkdtemp()) / "save.json"
    config.STATE_FILE = path
    path.write_text("{ сломано", encoding="utf-8")
    try:
        g = srv.GameServer("m")
        check("GameServer создался на битом сейве", g.state["round"] == 1, g.state)
        check("битый сейв отложен в .broken.json", path.with_suffix(".broken.json").exists())
    except Exception as e:
        check("GameServer создался на битом сейве", False, f"{type(e).__name__}: {e}")

    print("== атомарная запись ==")
    path = Path(tempfile.mkdtemp()) / "save.json"
    config.STATE_FILE = path
    state_mod.save_state(state_mod.default_state())
    check("файл записан", path.exists())
    check(".tmp не остался", not path.with_suffix(".tmp").exists())
    check("записанное читается", state_mod.load_state()["round"] == 1)

    print()
    print(f"РЕЗУЛЬТАТ: ok={len(OKS)} fail={len(FAILS)}")
    for f in FAILS:
        print("  FAILED:", f)
    return 1 if FAILS else 0


sys.exit(asyncio.run(main()))
