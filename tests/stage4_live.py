import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time

ROOT = r"D:\vajno\Godot\DND"
TMP = tempfile.mkdtemp(prefix="dnd_stage4_live_")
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

    def ask(self, command, predicate, timeout=3):
        seen = len(self.inbox)
        self.send(command)
        end = time.time() + timeout
        while time.time() < end:
            for m in list(self.inbox)[seen:]:
                if predicate(m):
                    return m
            time.sleep(0.05)
        return None

    def state(self):
        got = self.ask("/players", lambda m: m.get("type") == "state")
        return got["state"] if got else None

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

print("\n1) закрепление факта видно всем")
anya = Peer(PORT, "Аня")
boris = Peer(PORT, "Борис")
anya.wait(lambda m: m.get("type") == "state", 3)
boris.wait(lambda m: m.get("type") == "state", 3)

anya.send("/know мост через реку обрушен")
time.sleep(0.8)
# Объявление всем сменило слово этапом 8: «записал в журнал» вместо «закрепил факт» —
# мерка этапа 4 краснела на живой формулировке, дифференциальный прогон на снимке
# дерева ДО этапа 41 показал те же семь провалов: старая мерка, не регрессия.
check("объявлено всем", "записал в журнал" in boris.raw())
check("факт у Ани в состоянии",
      any(e["text"] == "мост через реку обрушен" for e in anya.state()["knowledge"]),
      anya.state()["knowledge"])
check("факт у Бориса в состоянии",
      any(e["text"] == "мост через реку обрушен" for e in boris.state()["knowledge"]))

print("\n2) тайный факт из сейва не уходит чужому")
anya.close()
boris.close()
server.terminate()
server.wait(timeout=5)
saved = json.load(open(SAVE, encoding="utf-8"))
saved["knowledge"].append({"text": "СЕКРЕТ-АНИ амулет проклят", "knows": ["Аня"]})
saved["knowledge"].append({"text": "СЕКРЕТ-БОРИСА шёпот в стене", "knows": ["Борис"]})
json.dump(saved, open(SAVE, "w", encoding="utf-8"), ensure_ascii=False, indent=2)

server = subprocess.Popen([sys.executable, "server.py"], cwd=ROOT, env=env,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                          encoding="utf-8", errors="replace")
time.sleep(2.5)
anya = Peer(PORT, "Аня")
boris = Peer(PORT, "Борис")
sveta = Peer(PORT, "Света")
for p in (anya, boris, sveta):
    p.wait(lambda m: m.get("type") == "state", 3)
time.sleep(0.5)

sa = [e["text"] for e in anya.state()["knowledge"]]
sb = [e["text"] for e in boris.state()["knowledge"]]
ss = [e["text"] for e in sveta.state()["knowledge"]]
check("Аня видит общий и свой", sa == ["мост через реку обрушен", "СЕКРЕТ-АНИ амулет проклят"], sa)
check("Борис видит общий и свой", sb == ["мост через реку обрушен", "СЕКРЕТ-БОРИСА шёпот в стене"], sb)
check("Света видит только общий", ss == ["мост через реку обрушен"], ss)

print("\n   ГЛАВНОЕ: чужой факт не должен уйти по сокету")
check("в трафике Ани нет секрета Бориса", "СЕКРЕТ-БОРИСА" not in anya.raw())
check("в трафике Бориса нет секрета Ани", "СЕКРЕТ-АНИ" not in boris.raw())
check("в трафике Светы нет ничьих секретов",
      "СЕКРЕТ-АНИ" not in sveta.raw() and "СЕКРЕТ-БОРИСА" not in sveta.raw())

print("\n3) /knowledge и /forget по своему списку")
# Заголовок отчёта — «Твой журнал (N):» (этап 8): слово «известно» из него ушло.
got = anya.ask("/knowledge", lambda m: m.get("type") == "system" and "Твой журнал" in m.get("message", ""))
check("Аня видит два факта", got and "СЕКРЕТ-АНИ" in got["message"], got)
got = sveta.ask("/knowledge", lambda m: m.get("type") == "system" and "Твой журнал" in m.get("message", ""))
check("у Светы один факт", got and "1." in got["message"] and "2." not in got["message"], got)

sveta.send("/forget 2")
err = sveta.wait(lambda m: m.get("type") == "error" and "доступно 1..1" in m.get("message", ""), 3)
check("Света не может снять то, чего не видит", err is not None, err)
saved = json.load(open(SAVE, encoding="utf-8"))
check("секреты на диске целы", len(saved["knowledge"]) == 3, saved["knowledge"])

print("\n4) /context у хоста")
# Потолок журнала поднят 20 → 40 (этап 8, источник сменился на личные блоки сцены),
# и /context теперь честно говорит, что журнал в промпт НЕ идёт.
got = anya.ask("/context", lambda m: m.get("type") == "system" and "Контекст" in m.get("message", ""))
check("показано число фактов", "В журнале записей 3 из 40" in got["message"], got["message"])
check("показано число тайных", "из них личных 2" in got["message"], got["message"])

print("\n5) раунд: факты от рассказчика и переживание сжатия")
anya.send("осматриваю мост")
time.sleep(0.6)
anya.send("/go")
anya.wait(lambda m: m.get("type") == "scene", 10)
time.sleep(0.8)
saved = json.load(open(SAVE, encoding="utf-8"))
# Раунд с локальной моделью добавляет личный блок («[локальный режим] личный блок…») —
# это не потеря фактов, а работа механики: раунд пишется в журнал отдельно от истории.
facts = [e["text"] for e in saved["knowledge"]]
check("факты не потерялись после раунда",
      all(t in facts for t in ("мост через реку обрушен",
                               "СЕКРЕТ-АНИ амулет проклят",
                               "СЕКРЕТ-БОРИСА шёпот в стене")),
      saved["knowledge"])
check("история пишется отдельно от фактов", len(saved["history"]) == 1)
# Запись журнала получила поле round (этап 8): сравниваем словарь-надмножество,
# иначе точное равенство словарей краснеет на новом поле.
check("атрибуция на диске цела",
      any(e.get("text") == "СЕКРЕТ-АНИ амулет проклят" and e.get("knows") == ["Аня"]
          for e in saved["knowledge"]),
      saved["knowledge"])

print("\n6) переподключение возвращает свои факты, но не чужие")
anya.close()
anya2 = Peer(PORT, "Аня")
st = anya2.wait(lambda m: m.get("type") == "state", 3)["state"]
check("свой факт вернулся",
      any(e["text"] == "СЕКРЕТ-АНИ амулет проклят" and e["secret"] for e in st["knowledge"]),
      st["knowledge"])
check("чужого по-прежнему нет", "СЕКРЕТ-БОРИСА" not in anya2.raw())

for p in (anya2, boris, sveta):
    p.close()
server.terminate()
try:
    server.wait(timeout=5)
except subprocess.TimeoutExpired:
    server.kill()
log = server.stdout.read() if server.stdout else ""
check("в консоли хоста нет трейсбеков", "Traceback" not in log, log[-400:] if log else "")

print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("этап 4 подтверждён живьём")
