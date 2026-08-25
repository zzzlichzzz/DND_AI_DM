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
TMP = tempfile.mkdtemp(prefix="dnd_stage2_live_")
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

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


PORT = free_port()
SAVE = os.path.join(TMP, "save.json")
env = dict(os.environ)
env.update({"DND_PORT": str(PORT), "DND_SAVE": SAVE,
            "DND_SECRETS": os.path.join(TMP, "no-key.json"), "PYTHONIOENCODING": "utf-8"})
server = subprocess.Popen([sys.executable, "server.py"], cwd=ROOT, env=env,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(2.5)

print("\n1) два игрока, раунд, схема истории на диске")
anya = Peer(PORT, "Аня")
boris = Peer(PORT, "Борис")
anya.wait(lambda m: m.get("type") == "state", 3)
boris.wait(lambda m: m.get("type") == "state", 3)
anya.send("осматриваю замок")
boris.send("прикрываю Аню")
time.sleep(0.8)
anya.send("/go")
scene_a = anya.wait(lambda m: m.get("type") == "scene", 8)
scene_b = boris.wait(lambda m: m.get("type") == "scene", 8)
check("оба получили сцену", scene_a is not None and scene_b is not None)
check("поле private присутствует и пусто",
      scene_a.get("private") == "" and scene_b.get("private") == "",
      (scene_a.get("private"), scene_b.get("private")))
check("общий текст идентичен", scene_a["story"] == scene_b["story"])
saved = json.load(open(SAVE, encoding="utf-8"))
check("история на диске в схеме v2",
      set(saved["history"][0]) == {"round", "actions", "rolls", "public", "private"},
      sorted(saved["history"][0]))
check("корневой private в сейве", saved["private"] == {}, saved.get("private"))
check("в state клиента есть private", anya.state().get("private") == "")

print("\n2) подложим личные блоки в сейв и перезапустим — доставка адресная")
anya.close()
boris.close()
server.terminate()
server.wait(timeout=5)
saved = json.load(open(SAVE, encoding="utf-8"))
saved["private"] = {"Аня": "ты заметила свежие следы у порога",
                    "Борис": "тебе послышался шёпот за спиной"}
saved["history"][0]["private"] = {"Аня": "под дверью была записка"}
json.dump(saved, open(SAVE, "w", encoding="utf-8"), ensure_ascii=False, indent=2)

server = subprocess.Popen([sys.executable, "server.py"], cwd=ROOT, env=env,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(2.5)
anya = Peer(PORT, "Аня")
boris = Peer(PORT, "Борис")
sa = anya.wait(lambda m: m.get("type") == "state", 3)["state"]
sb = boris.wait(lambda m: m.get("type") == "state", 3)["state"]
check("Аня получила свой блок", sa["private"] == "ты заметила свежие следы у порога", sa["private"])
check("Борис получил свой блок", sb["private"] == "тебе послышался шёпот за спиной", sb["private"])

print("\n   ГЛАВНОЕ: чужой текст не должен уйти по сокету вообще")
anya_raw = json.dumps(anya.inbox, ensure_ascii=False)
boris_raw = json.dumps(boris.inbox, ensure_ascii=False)
check("в трафике Ани нет текста Бориса", "шёпот" not in anya_raw)
check("в трафике Бориса нет текста Ани", "следы" not in boris_raw)
check("в трафике никого нет истории и её секретов",
      "записка" not in anya_raw and "записка" not in boris_raw)

print("\n3) третий игрок без личного блока")
sveta = Peer(PORT, "Света")
ss = sveta.wait(lambda m: m.get("type") == "state", 3)["state"]
check("Света получила пустой private", ss["private"] == "", ss["private"])
check("в трафике Светы нет чужих секретов",
      not any(w in json.dumps(sveta.inbox, ensure_ascii=False) for w in ("следы", "шёпот", "записка")))

print("\n4) новый раунд затирает личные блоки прошлого")
anya.send("иду дальше")
time.sleep(0.6)
anya.send("/go")
anya.wait(lambda m: m.get("type") == "scene", 8)
time.sleep(0.8)
check("после раунда личный блок Ани сброшен", anya.state().get("private") == "",
      anya.state().get("private"))
saved = json.load(open(SAVE, encoding="utf-8"))
check("прошлый ход сохранил свои личные блоки",
      saved["history"][0]["private"] == {"Аня": "под дверью была записка"},
      saved["history"][0]["private"])
check("новый ход записан с пустым private", saved["history"][1]["private"] == {})

print("\n5) GUI показывает личный блок только его владельцу")
for p in (anya, boris, sveta):
    p.close()
server.terminate()
server.wait(timeout=5)
saved = json.load(open(SAVE, encoding="utf-8"))
saved["story"] = "Зал залит зелёным светом."
saved["private"] = {"Аня": "СЕКРЕТ-АНИ: следы у порога", "Борис": "СЕКРЕТ-БОРИСА: шёпот"}
json.dump(saved, open(SAVE, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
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
app.port.delete(0, "end"); app.port.insert(0, "{PORT}")
app.name_entry.delete(0, "end"); app.name_entry.insert(0, "Аня")
app.connect()
end = time.time() + 3
while time.time() < end:
    root.update(); time.sleep(0.05)
print("STORY>>>" + app.story.get("1.0", "end").strip().replace(chr(10), " | ") + "<<<")
root.destroy()
'''
path = os.path.join(TMP, "gui.py")
open(path, "w", encoding="utf-8").write(gui)
env2 = dict(os.environ)
env2["PYTHONIOENCODING"] = "utf-8"
res = subprocess.run([sys.executable, path], capture_output=True, text=True,
                     encoding="utf-8", errors="replace", env=env2, timeout=60)
print("  " + res.stdout.strip())
if res.stderr.strip():
    print("   stderr:", res.stderr.strip()[:500])
out = res.stdout
check("общая сцена в окне", "Зал залит зелёным светом" in out)
check("свой личный блок показан", "СЕКРЕТ-АНИ" in out)
check("заголовок личного блока показан", "Только для тебя" in out)
check("чужой личный блок в окне отсутствует", "СЕКРЕТ-БОРИСА" not in out)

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
print("этап 2 подтверждён живьём")
