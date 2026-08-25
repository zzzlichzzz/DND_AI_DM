"""Проверка GUI-клиента без человека: рендер сообщений, зависания, реконнект."""
import json
import socket
import sys
import threading
import time
from pathlib import Path

ROOT = Path(r"D:\vajno\Godot\DND")
sys.path.insert(0, str(ROOT))

FAILS, OKS = [], []


def check(name, cond, extra=""):
    (OKS if cond else FAILS).append(name)
    print(("  ok   " if cond else "  FAIL ") + name + (f" -> {extra}" if extra else ""))


import tkinter as tk
from ui.client import DndClient

root = tk.Tk()
root.withdraw()
c = DndClient(root)
check("окно клиента строится без ошибок", True)
check("дефолты в полях", c.host.get() == "127.0.0.1" and c.port.get() == "8765", (c.host.get(), c.port.get()))

print("== обработка входящих сообщений ==")
state = {"round": 4, "story": "Дракон спит на золоте.", "players": {"Аня": {"hp": 6, "max_hp": 10}}, "history": []}
c.handle({"type": "state", "state": state})
root.update()
check("state рисует сцену", "Дракон спит" in c.story.get("1.0", "end"), c.story.get("1.0", "end")[:40])
check("state рисует раунд", "4" in c.round_label.cget("text"), c.round_label.cget("text"))
check("state рисует игроков", len(c.players.winfo_children()) == 1)

c.handle({"type": "scene", "story": "Дракон открывает глаз."})
root.update()
check("scene заменяет сцену", "Дракон открывает глаз." in c.story.get("1.0", "end"))
c.handle({"type": "rolls", "rolls": {"Аня": 20}})
c.handle({"type": "system", "message": "тест системы"})
c.handle({"type": "chat", "message": "тест чата"})
root.update()
log = c.log.get("1.0", "end")
check("rolls/system/chat попадают в журнал", "Аня=20" in log and "тест системы" in log and "тест чата" in log, log.replace("\n", "|"))

print("== устойчивость GUI к неполным данным ==")
try:
    c.handle({"type": "state", "state": {"round": 5, "story": "s", "players": {"Боря": {"hp": 3}}}})
    root.update()
    check("игрок без max_hp не роняет GUI", True)
except Exception as e:
    check("игрок без max_hp не роняет GUI", False, f"{type(e).__name__}: {e}")

try:
    c.handle({"type": "scene"})
    check("scene без story не роняет GUI", True)
except Exception as e:
    check("scene без story не роняет GUI", False, f"{type(e).__name__}: {e}")

try:
    c.handle({"type": "rolls"})
    check("rolls без rolls не роняет GUI", True)
except Exception as e:
    check("rolls без rolls не роняет GUI", False, f"{type(e).__name__}: {e}")

try:
    c.handle({"type": "state"})
    check("state без state не роняет GUI", True)
except Exception as e:
    check("state без state не роняет GUI", False, f"{type(e).__name__}: {e}")

print("== можно ли редактировать сцену руками (не должно) ==")
check("поле сцены заблокировано после state", str(c.story.cget("state")) == "disabled", c.story.cget("state"))

print("== send без подключения ==")
try:
    c.sock = None
    c.send("/roll")
    check("send без сокета не падает", True)
except Exception as e:
    check("send без сокета не падает", False, f"{type(e).__name__}: {e}")

print("== подключение к молчащему порту (риск фриза GUI) ==")
srv = socket.socket()
srv.bind(("127.0.0.1", 0))
srv.listen(1)
silent_port = srv.getsockname()[1]
accepted = []
threading.Thread(target=lambda: accepted.append(srv.accept()), daemon=True).start()

c2 = DndClient(tk.Toplevel(root))
c2.host.delete(0, "end"); c2.host.insert(0, "127.0.0.1")
c2.port.delete(0, "end"); c2.port.insert(0, str(silent_port))
done = threading.Event()
err = []


def try_connect():
    try:
        c2.connect()
    except Exception as e:
        err.append(e)
    done.set()


threading.Thread(target=try_connect, daemon=True).start()
frozen = not done.wait(6)
check("connect() к молчащему серверу НЕ вешает поток GUI", not frozen,
      "поток заблокирован >6с на readline() -> окно замерзает намертво" if frozen else "")

print("== реконнект после обрыва ==")
check("кнопка 'Подключиться' блокируется навсегда (нет реконнекта)",
      str(c.connect_button.cget("state")) == "normal",
      "после разрыва подключиться заново нельзя без перезапуска приложения")

print()
print(f"РЕЗУЛЬТАТ: ok={len(OKS)} fail={len(FAILS)}")
for f in FAILS:
    print("  FAILED:", f)
root.destroy()
sys.stdout.flush()
import os
os._exit(1 if FAILS else 0)
