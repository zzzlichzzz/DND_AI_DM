import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time

ROOT = r"D:\vajno\Godot\DND"
TMP = tempfile.mkdtemp(prefix="dnd_stage3_live_")
bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class Peer:
    def __init__(self, port, name):
        self.inbox = []
        self.closed = False
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=5)
        self.sock.settimeout(None)
        self.file = self.sock.makefile("r", encoding="utf-8")
        threading.Thread(target=self._loop, daemon=True).start()
        self.wait(lambda m: m.get("type") == "hello", 3)
        self.sock.sendall((json.dumps({"name": name}, ensure_ascii=False) + "\n").encode())

    def _loop(self):
        try:
            while True:
                line = self.file.readline()
                if not line:
                    break
                self.inbox.append(json.loads(line))
        except (OSError, ValueError):
            pass
        finally:
            self.closed = True

    def send(self, command):
        self.sock.sendall((json.dumps({"command": command}, ensure_ascii=False) + "\n").encode())

    def wait(self, predicate, timeout=3):
        end = time.time() + timeout
        while time.time() < end:
            for m in list(self.inbox):
                if predicate(m):
                    return m
            time.sleep(0.05)
        return None

    def state(self, timeout=3):
        seen = len(self.inbox)
        self.send("/players")
        end = time.time() + timeout
        while time.time() < end:
            for m in list(self.inbox)[seen:]:
                if m.get("type") == "state":
                    return m["state"]
            time.sleep(0.05)
        return None

    def raw(self):
        return json.dumps(self.inbox, ensure_ascii=False)

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


PORT = free_port()
SAVE = os.path.join(TMP, "save.json")
env = dict(os.environ)
env.update({"DND_PORT": str(PORT), "DND_SAVE": SAVE,
            "DND_SECRETS": os.path.join(TMP, "no-key.json"),
            "DND_FAKE_MARKUP": "1", "PYTHONIOENCODING": "utf-8"})
server = subprocess.Popen([sys.executable, "server.py"], cwd=ROOT, env=env,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                          encoding="utf-8", errors="replace")
time.sleep(2.5)
if server.poll() is not None:
    print("сервер не поднялся:", server.stdout.read())
    sys.exit(1)

print("\n1) раунд с личными блоками: изоляция в сыром трафике")
anya = Peer(PORT, "Аня")
boris = Peer(PORT, "Борис")
anya.wait(lambda m: m.get("type") == "state", 3)
boris.wait(lambda m: m.get("type") == "state", 3)
anya.send("/skills взлом, скрытность")
boris.send("/skills двуручный топор")
time.sleep(0.8)
anya.send("осматриваю дверь")
boris.send("/secret обшариваю карманы трактирщика")
time.sleep(0.8)

check("текст тайной заявки не ушёл даже автору обратно",
      "трактирщика" not in anya.raw(), "утечка Ане")
check("Аня видит только факт тайной заявки", "записал тайное действие" in anya.raw())

anya.send("/go")
sa = anya.wait(lambda m: m.get("type") == "scene", 10)
sb = boris.wait(lambda m: m.get("type") == "scene", 10)
check("оба получили сцену", sa is not None and sb is not None)
check("Аня получила свой личный блок", "для Аня" in (sa or {}).get("private", ""), sa)
check("Борис получил свой личный блок", "для Борис" in (sb or {}).get("private", ""), sb)
check("общий текст одинаков", sa["story"] == sb["story"])
check("маркеров в тексте нет", "###" not in sa["story"] and "###" not in sa["private"])

time.sleep(0.8)
check("ГЛАВНОЕ: в трафике Ани нет блока Бориса", "для Борис" not in anya.raw())
check("ГЛАВНОЕ: в трафике Бориса нет блока Ани", "для Аня" not in boris.raw())

print("\n2) варианты действий")
st = anya.state()
check("варианты пришли в состоянии", st["options"] == ["осмотреться", "отступить в коридор"],
      st.get("options"))
check("варианты у Бориса те же", boris.state()["options"] == st["options"])

print("\n3) сейв: схема и содержимое")
saved = json.load(open(SAVE, encoding="utf-8"))
turn = saved["history"][-1]
check("ход в схеме v2 с личными блоками",
      set(turn) == {"round", "actions", "rolls", "public", "private"} and len(turn["private"]) == 2,
      sorted(turn))
check("тайная заявка сохранена в истории",
      turn["actions"]["Борис"] == "обшариваю карманы трактирщика", turn["actions"])
check("варианты в сейве", saved["options"] == ["осмотреться", "отступить в коридор"])

print("\n4) переподключение возвращает свой личный блок")
anya.close()
anya2 = Peer(PORT, "Аня")
st = anya2.wait(lambda m: m.get("type") == "state", 3)["state"]
check("личный блок вернулся", "для Аня" in st["private"], st["private"])
check("чужого блока по-прежнему нет", "для Борис" not in anya2.raw())

print("\n5) третий игрок: чужих секретов не видит")
sveta = Peer(PORT, "Света")
ss = sveta.wait(lambda m: m.get("type") == "state", 3)["state"]
check("у Светы пустой личный блок", ss["private"] == "", ss["private"])
check("в трафике Светы нет чужих блоков",
      "для Аня" not in sveta.raw() and "для Борис" not in sveta.raw())

print("\n6) следующий раунд затирает личные блоки, история их хранит")
sveta.send("осматриваюсь")
time.sleep(0.6)
sveta.send("/go")
sveta.wait(lambda m: m.get("type") == "scene", 10)
time.sleep(0.8)
st = anya2.state()
check("Аня больше не видит прошлый личный блок", "для Аня" not in st["private"], st["private"])
saved = json.load(open(SAVE, encoding="utf-8"))
check("прошлый ход хранит свои блоки", len(saved["history"][0]["private"]) == 2)
check("новый ход хранит блок Светы", "Света" in saved["history"][1]["private"],
      saved["history"][1]["private"])

print("\n7) /context и сжатие на новой схеме")
anya2.send("/context")
report = anya2.wait(lambda m: m.get("type") == "system" and "Контекст" in m.get("message", ""), 3)
check("/context считает раунды", report and "Дословно 1 ходов" in report["message"],
      report["message"] if report else None)

for p in (anya2, boris, sveta):
    p.close()
server.terminate()
try:
    server.wait(timeout=5)
except subprocess.TimeoutExpired:
    server.kill()
log = server.stdout.read() if server.stdout else ""
check("в консоли хоста нет трейсбеков", "Traceback" not in log, log[-400:] if log else "")

print("\n8) GUI: личный блок, варианты кнопками, клик подставляет текст")
PORT2 = free_port()
env["DND_PORT"] = str(PORT2)
env["DND_SAVE"] = os.path.join(TMP, "save_gui.json")
server = subprocess.Popen([sys.executable, "server.py"], cwd=ROOT, env=env,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(2.5)

gui = f'''
import os, sys, time
os.environ["DND_CLIENT_SETTINGS"] = r"{os.path.join(TMP, 'cg.json')}"
sys.path.insert(0, r"{ROOT}")
import tkinter as tk
from ui import client as C
root = tk.Tk()
app = C.DndClient(root)
def pump(sec):
    end = time.time() + sec
    while time.time() < end:
        root.update(); time.sleep(0.05)
app.port.delete(0, "end"); app.port.insert(0, "{PORT2}")
app.name_entry.delete(0, "end"); app.name_entry.insert(0, "Аня")
app.connect(); pump(3)
print("OPTIONS_EMPTY:", len(app.options.winfo_children()) == 0)
app.action.insert(0, "иду вперёд"); app.send_action(); pump(1)
app.action.insert(0, "/go"); app.send_action(); pump(5)
print("STORY>>>" + app.story.get("1.0", "end").strip().replace(chr(10), " | ") + "<<<")
buttons = []
for child in app.options.winfo_children():
    for w in child.winfo_children():
        if isinstance(w, tk.Button):
            buttons.append(w)
print("BUTTONS:", [b.cget("text") for b in buttons])
if buttons:
    buttons[0].invoke(); pump(0.5)
    print("FIELD_AFTER_CLICK:", repr(app.action.get()))
root.destroy()
print("EXIT OK")
'''
path = os.path.join(TMP, "gui.py")
open(path, "w", encoding="utf-8").write(gui)
env2 = dict(os.environ)
env2["PYTHONIOENCODING"] = "utf-8"
res = subprocess.run([sys.executable, path], capture_output=True, text=True,
                     encoding="utf-8", errors="replace", env=env2, timeout=90)
print("  " + res.stdout.strip().replace("\n", "\n  "))
if res.stderr.strip():
    print("   stderr:", res.stderr.strip()[:500])
out = res.stdout
check("до раунда вариантов нет", "OPTIONS_EMPTY: True" in out)
check("общий блок в окне", "Локальный режим" in out)
check("заголовок личного блока", "Только для тебя" in out)
check("свой личный блок в окне", "для Аня" in out)
check("маркеров в окне нет", "###" not in out)
check("варианты стали кнопками",
      "BUTTONS: ['осмотреться', 'отступить в коридор']" in out, out)
check("клик подставил текст в поле", "FIELD_AFTER_CLICK: 'осмотреться'" in out)
check("окно закрылось чисто", "EXIT OK" in out and res.returncode == 0, res.returncode)

server.terminate()
try:
    server.wait(timeout=5)
except subprocess.TimeoutExpired:
    server.kill()

print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("этап 3 подтверждён живьём")
