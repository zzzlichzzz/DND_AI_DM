"""Сквозная проверка этапа 8 через настоящие сокеты: два клиента, реальный сервер.

Ключа не требует: DND_FAKE_MARKUP=1 заставляет локальную заглушку выдавать размеченный
ответ с блоком ПРЕДМЕТЫ. Проверяется то, чего офлайновые тесты не видят: доходят ли
сообщения items до ОБОИХ игроков по проводу, и переживает ли инвентарь перезапуск сервера.
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time

ROOT = r"D:\vajno\Godot\DND"
TMP = tempfile.mkdtemp(prefix="dnd_stage8_e2e_")
PORT = "8791"
SAVE = os.path.join(TMP, "save.json")

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


class Client:
    """Читает в фоновом потоке, как настоящий клиент.

    Поток, а не таймаут на сокете: после сработавшего таймаута буфер socket.makefile
    остаётся в неопределённом состоянии, и следующее чтение уже ничего не отдаёт. Первая
    версия этого теста именно так и «теряла» все сообщения после первого ожидания.
    """

    def __init__(self, name):
        self.name = name
        self.messages = []
        self.lock = threading.Lock()
        self.sock = socket.create_connection(("127.0.0.1", int(PORT)), timeout=10)
        self.sock.settimeout(None)
        self.reader = self.sock.makefile("r", encoding="utf-8")
        self.reader.readline()  # hello
        self.send({"name": name})
        threading.Thread(target=self.loop, daemon=True).start()

    def loop(self):
        try:
            while True:
                line = self.reader.readline()
                if not line:
                    return
                with self.lock:
                    self.messages.append(json.loads(line))
        except (OSError, ValueError):
            pass

    def send(self, obj):
        self.sock.sendall((json.dumps(obj, ensure_ascii=False) + "\n").encode())

    def cmd(self, text):
        self.send({"command": text})
        time.sleep(0.4)

    def wait(self, seconds=1.2):
        time.sleep(seconds)
        with self.lock:
            return list(self.messages)

    def clear(self):
        with self.lock:
            self.messages.clear()

    def of(self, kind):
        with self.lock:
            return [m for m in self.messages if m.get("type") == kind]

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


def start_server():
    env = dict(os.environ, DND_PORT=PORT, DND_SAVE=SAVE, PYTHONIOENCODING="utf-8",
               DND_FAKE_MARKUP="1", DND_SECRETS=os.path.join(TMP, "no-key.json"))
    process = subprocess.Popen([sys.executable, os.path.join(ROOT, "server.py")],
                               cwd=ROOT, env=env,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               text=True, encoding="utf-8", errors="replace")
    time.sleep(2.0)
    return process


def stop(process):
    process.terminate()
    try:
        return process.communicate(timeout=10)[0] or ""
    except subprocess.TimeoutExpired:
        process.kill()
        return process.communicate()[0] or ""


print("=== запускаю сервер в локальном режиме с разметкой")
server = start_server()
log = ""
try:
    anya, boris = Client("Аня"), Client("Борис")
    anya.wait(0.8)

    print("\n=== /give доходит до обоих игроков")
    anya.clear()
    boris.clear()
    anya.cmd("/give Борис факел")
    anya.wait()
    for who, client in (("выдавший", anya), ("получатель", boris)):
        items = client.of("items")
        check(f"{who} получил сообщение items", bool(items), client.wait(0)[-2:])
        if items:
            check(f"{who} видит готовую строку", "выдал Борис: факел" in items[-1]["message"],
                  items[-1]["message"])
            check(f"{who} видит структуру",
                  items[-1]["name"] == "Борис" and items[-1]["add"] is True
                  and items[-1]["source"] == "give", items[-1])
    state = boris.of("state")[-1]["state"]
    check("сумка Бориса в состоянии у Бориса",
          state["players"]["Борис"]["inventory"] == ["факел"],
          state["players"]["Борис"]["inventory"])
    state = anya.of("state")[-1]["state"]
    check("и та же сумка видна Ане: инвентарь публичен",
          state["players"]["Борис"]["inventory"] == ["факел"],
          state["players"]["Борис"]["inventory"])

    print("\n=== рассказчик меняет сумки в раунде")
    # Чистим ДО заявок: раунд запускается сам после последней, и clear() после неё стёр бы
    # сообщения того самого раунда, который проверяем.
    anya.clear()
    boris.clear()
    anya.cmd("осматриваю склеп")
    boris.cmd("свечу факелом")
    anya.wait(2.5)
    for who, client in (("Аня", anya), ("Борис", boris)):
        gains = [m for m in client.of("items") if m["add"]]
        check(f"{who} видит выдачу от рассказчика", len(gains) == 2, client.of("items"))
        check(f"{who} видит источник scene",
              all(m["source"] == "scene" for m in gains), gains)
    state = anya.of("state")[-1]["state"]
    check("предмет от рассказчика лёг в сумку Ани",
          "тестовый предмет" in state["players"]["Аня"]["inventory"],
          state["players"]["Аня"]["inventory"])
    check("и в сумку Бориса тоже",
          "тестовый предмет" in state["players"]["Борис"]["inventory"],
          state["players"]["Борис"]["inventory"])

    print("\n=== второй раунд: повтор отклоняется, а не удваивает сумку")
    anya.clear()
    boris.clear()
    # Заявка одна из двух, поэтому раунд запускаем вручную: проверяется отклонение
    # повторной выдачи, а не условие автозапуска.
    anya.cmd("иду дальше")
    anya.cmd("/go")
    anya.wait(2.5)
    state = anya.of("state")[-1]["state"]
    check("тестовый предмет не удвоился",
          state["players"]["Аня"]["inventory"].count("тестовый предмет") == 1,
          state["players"]["Аня"]["inventory"])
    check("про отклонённый повтор игрокам не писали",
          [m for m in anya.of("items") if m["add"]] == [], anya.of("items"))

    print("\n=== /inv и /drop по проводу")
    boris.clear()
    boris.cmd("/inv")
    boris.wait()
    report = [m["message"] for m in boris.of("system")]
    check("/inv показал сумку", any("факел" in text for text in report), report)
    boris.clear()
    boris.cmd("/drop факел")
    boris.wait()
    drops = [m for m in boris.of("items") if not m["add"]]
    check("/drop объявлен типом items", bool(drops), boris.wait(0)[-3:])
    state = boris.of("state")[-1]["state"]
    check("факел ушёл из сумки", "факел" not in state["players"]["Борис"]["inventory"],
          state["players"]["Борис"]["inventory"])

    anya.close()
    boris.close()
    saved = json.loads(open(SAVE, encoding="utf-8").read())
    check("сумки записаны в сейв",
          "тестовый предмет" in saved["players"]["Аня"]["inventory"],
          saved["players"]["Аня"]["inventory"])
finally:
    log = stop(server)

print("\n=== перезапуск сервера: сумки переживают")
server = start_server()
try:
    anya = Client("Аня")
    anya.wait(1.0)
    state = anya.of("state")[-1]["state"]
    check("сумка на месте после перезапуска",
          "тестовый предмет" in state["players"]["Аня"]["inventory"],
          state["players"]["Аня"]["inventory"])
    anya.close()
finally:
    log += stop(server)

print("\n=== журнал сервера")
for line in log.splitlines():
    if "предметы" in line or "Traceback" in line or "ошибка" in line:
        print("   " + line)
check("в журнале сервера нет трейсбеков", "Traceback" not in log)
check("отклонённый повтор напечатан хосту", "duplicate" in log)

print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("этап 8 по проводу в порядке")
