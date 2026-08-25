import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)

TMP = tempfile.mkdtemp(prefix="dnd_stage0_live_")
SET = os.path.join(TMP, "client.json")
os.environ["DND_CLIENT_SETTINGS"] = SET

from ui import client as C  # noqa: E402
import tkinter as tk  # noqa: E402

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


def clear():
    if os.path.exists(SET):
        os.remove(SET)


def pump(app, root, seconds):
    end = time.time() + seconds
    while time.time() < end:
        root.update()
        time.sleep(0.05)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


print("\n12) TCP есть, но это НЕ наш сервер (молчит) -> настройки не пишутся")
clear()
port = free_port()
listener = socket.socket()
listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
listener.bind(("127.0.0.1", port))
listener.listen(1)
held = []
threading.Thread(target=lambda: held.append(listener.accept()), daemon=True).start()

root = tk.Tk()
app = C.DndClient(root)
app.host.delete(0, "end"); app.host.insert(0, "127.0.0.1")
app.port.delete(0, "end"); app.port.insert(0, str(port))
app.name_entry.delete(0, "end"); app.name_entry.insert(0, "Молчун")
app.connect()
pump(app, root, 2.0)
check("TCP соединение установлено", app.sock is not None)
check("файл настроек НЕ создан", not os.path.exists(SET), os.path.exists(SET))
root.destroy()
listener.close()

print("\n13) настоящий dnd-сервер -> настройки пишутся после hello")
clear()
port = free_port()
env = dict(os.environ)
env["DND_PORT"] = str(port)
env["DND_SAVE"] = os.path.join(TMP, "save.json")
# Ключа нет: сервер идёт в локальный режим, ни одного обращения к Google.
env["DND_SECRETS"] = os.path.join(TMP, "нет-ключа.json")
env["PYTHONIOENCODING"] = "utf-8"
proc = subprocess.Popen([sys.executable, "server.py"], cwd=ROOT, env=env,
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                        encoding="utf-8", errors="replace")
time.sleep(2.5)
if proc.poll() is not None:
    print("  сервер не поднялся:\n", proc.stdout.read())
    sys.exit(1)

root = tk.Tk()
app = C.DndClient(root)
check("поля пусты до первого подключения", app.name_entry.get() == "" and app.host.get() == "127.0.0.1")
app.port.delete(0, "end"); app.port.insert(0, str(port))
app.name_entry.delete(0, "end"); app.name_entry.insert(0, "Аня")
app.connect()
pump(app, root, 3.0)
check("кнопка показывает Подключено", app.connect_button.cget("text") == "Подключено",
      app.connect_button.cget("text"))
check("файл настроек создан", os.path.exists(SET))
if os.path.exists(SET):
    saved = json.load(open(SET, encoding="utf-8"))
    check("записан ник Аня", saved.get("name") == "Аня", saved)
    check("записан порт сервера", saved.get("port") == str(port), saved)
check("сервер прислал сцену в поле story", "Приключение" in app.story.get("1.0", "end"),
      repr(app.story.get("1.0", "end").strip()[:60]))
root.destroy()

print("\n14) перезапуск клиента -> поля предзаполнены, подключение одной кнопкой")
root = tk.Tk()
app = C.DndClient(root)
check("Имя предзаполнено", app.name_entry.get() == "Аня", repr(app.name_entry.get()))
check("Порт предзаполнен", app.port.get() == str(port), repr(app.port.get()))
check("Сервер предзаполнен", app.host.get() == "127.0.0.1", repr(app.host.get()))
app.connect()
pump(app, root, 3.0)
check("подключился без ручного ввода", app.connect_button.cget("text") == "Подключено",
      app.connect_button.cget("text"))
root.destroy()

proc.terminate()
try:
    proc.wait(timeout=5)
except subprocess.TimeoutExpired:
    proc.kill()

print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("живая проверка пройдена")
