"""GUI-клиент после правок: неполные сообщения, фриз при connect, реконнект, живой обмен."""
import json
import os
import socket
import sys
import threading
import time

sys.path.insert(0, r"D:\vajno\Godot\DND")
import tkinter as tk
import ui.client as uic

FAILS, OKS = [], []


def check(n, c, e=""):
    (OKS if c else FAILS).append(n)
    print(("  ok   " if c else "  FAIL ") + n + (f" -> {e}" if e else ""))


root = tk.Tk()
root.withdraw()
c = uic.DndClient(root)
check("окно строится", True)
check("сцена заблокирована сразу", str(c.story.cget("state")) == "disabled", c.story.cget("state"))

print("== неполные и битые сообщения ==")
bad = [
    ("state без state", {"type": "state"}),
    ("state со state не-словарём", {"type": "state", "state": 5}),
    ("scene без story", {"type": "scene"}),
    ("rolls без rolls", {"type": "rolls"}),
    ("rolls с не-словарём", {"type": "rolls", "rolls": "abc"}),
    ("игрок без max_hp", {"type": "state", "state": {"round": 1, "story": "s", "players": {"А": {"hp": 3}}}}),
    ("игрок не словарь", {"type": "state", "state": {"round": 1, "story": "s", "players": {"А": 7}}}),
    ("players не словарь", {"type": "state", "state": {"round": 1, "story": "s", "players": []}}),
    ("сообщение не словарь", [1, 2, 3]),
    ("пустой словарь", {}),
    ("неизвестный тип", {"type": "чтототакое", "message": "текст"}),
    ("error", {"type": "error", "message": "Рассказчик недоступен"}),
]
for label, msg in bad:
    try:
        c.handle(msg)
        root.update()
        check(f"не падает: {label}", True)
    except Exception as e:
        check(f"не падает: {label}", False, f"{type(e).__name__}: {e}")

print("== сцена восстанавливается и остаётся заблокированной ==")
c.handle({"type": "state", "state": {"round": 7, "story": "Дракон спит.", "players": {"А": {"hp": 5, "max_hp": 9}}}})
root.update()
check("сцена нарисована", "Дракон спит." in c.story.get("1.0", "end"))
check("раунд нарисован", "7" in c.round_label.cget("text"), c.round_label.cget("text"))
check("игрок нарисован с hp", len(c.players.winfo_children()) == 1)
c.handle({"type": "scene"})
root.update()
check("после битой scene поле снова disabled", str(c.story.cget("state")) == "disabled", c.story.cget("state"))
check("error попал в журнал", "Рассказчик недоступен" in c.log.get("1.0", "end"))

print("== connect() к молчащему серверу не вешает окно ==")
srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(1)
silent_port = srv.getsockname()[1]
held = []
threading.Thread(target=lambda: held.append(srv.accept()), daemon=True).start()
c.host.delete(0, "end"); c.host.insert(0, "127.0.0.1")
c.port.delete(0, "end"); c.port.insert(0, str(silent_port))
t0 = time.time()
c.connect()
el = time.time() - t0
check("connect() вернул управление сразу", el < 2.0, f"{el:.2f}s")
for _ in range(20):
    root.update(); time.sleep(0.02)
check("окно живое, статус 'Подключаюсь'", "одключа" in c.status.cget("text"), c.status.cget("text"))
check("кнопка не даёт двойного коннекта", str(c.connect_button.cget("state")) == "disabled")

print("== обрыв -> статус и возможность переподключиться ==")
if held:
    held[0][0].close()
for _ in range(60):
    root.update(); time.sleep(0.02)
check("статус сообщает о потере связи", "потерян" in c.status.cget("text"), c.status.cget("text"))
check("кнопка снова активна (реконнект возможен)", str(c.connect_button.cget("state")) == "normal", c.connect_button.cget("state"))
check("send без сокета не падает и пишет статус", (c.send("/roll") or True) and c.sock is None)

print("== connect к отсутствующему порту -> диалог, не зависание ==")
shown = []
uic.messagebox.showerror = lambda t, m: shown.append((t, m))
free = socket.socket(); free.bind(("127.0.0.1", 0)); dead_port = free.getsockname()[1]; free.close()
c.port.delete(0, "end"); c.port.insert(0, str(dead_port))
t0 = time.time()
c.connect()
check("отказ в подключении -> сразу диалог", bool(shown) and time.time() - t0 < 3, f"{time.time()-t0:.2f}s {shown}")
check("кнопка осталась активной", str(c.connect_button.cget("state")) == "normal")

print("== полный обмен с настоящим сервером (реальная нейросеть) ==")
import subprocess
from pathlib import Path
save = Path(r"D:\vajno\Godot\DND\save.json")
backup = save.read_text(encoding="utf-8") if save.exists() else None
if save.exists():
    save.unlink()
env = dict(os.environ); env["DND_PORT"] = "8807"; env["PYTHONIOENCODING"] = "utf-8"
proc = subprocess.Popen([sys.executable, "-u", "server.py"], cwd=r"D:\vajno\Godot\DND",
                        env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(2.5)
c2 = uic.DndClient(tk.Toplevel(root))
c2.host.delete(0, "end"); c2.host.insert(0, "127.0.0.1")
c2.port.delete(0, "end"); c2.port.insert(0, "8807")
c2.name_entry.insert(0, "Торин")
c2.connect()
for _ in range(80):
    root.update(); time.sleep(0.03)
check("подключился к серверу", "Подключено" in c2.status.cget("text"), c2.status.cget("text"))
check("получил список игроков", "Торин" in c2.state.get("players", {}), c2.state.get("players"))
c2.action.insert(0, "Выбиваю дверь склепа плечом")
c2.send_action()
for _ in range(60):
    root.update(); time.sleep(0.03)
check("действие отправлено и подтверждено", "записал действие" in c2.log.get("1.0", "end"), c2.log.get("1.0", "end")[-120:])
c2.send("/go")
for _ in range(700):                       # до 21с на генерацию
    root.update(); time.sleep(0.03)
    if "Новая сцена" in c2.log.get("1.0", "end"):
        break
log = c2.log.get("1.0", "end")
story = c2.story.get("1.0", "end").strip()
check("броски пришли в журнал", "Броски:" in log, log[-200:])
check("сцена от нейросети получена", "Новая сцена" in log, log[-200:])
check("текст сцены непустой и не ошибка", len(story) > 200 and "недоступен" not in story, story[:120])
check("раунд стал 2", "2" in c2.round_label.cget("text"), c2.round_label.cget("text"))
print("     сцена из GUI:", story[:300].replace("\n", " "))
proc.terminate()
for _ in range(60):
    root.update(); time.sleep(0.02)
check("после падения сервера статус обновлён", "потерян" in c2.status.cget("text"), c2.status.cget("text"))
if save.exists():
    save.unlink()
if backup is not None:
    save.write_text(backup, encoding="utf-8")

print()
print(f"РЕЗУЛЬТАТ: ok={len(OKS)} fail={len(FAILS)}")
for f in FAILS:
    print("  FAILED:", f)
sys.stdout.flush()
os._exit(1 if FAILS else 0)
