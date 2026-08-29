"""Сквозная проверка предметов через настоящие сокеты: два клиента, реальный сервер.

Ключа не требует: DND_FAKE_MARKUP=1 заставляет локальную заглушку выдавать размеченный
ответ, в том числе блок ПРЕДМЕТЫ — тот самый, который этап 22 у рассказчика ОТОБРАЛ.
Поэтому здесь проверяется по проводу главное свойство приватной сумки:

- изменения сумки доходят до обоих игроков сообщением items (это событие стола);
- а САМО содержимое чужой сумки в снимке состояния НЕ приходит;
- дельты рассказчика не применяются, и хост видит это в журнале сервера;
- /use, /pass и /drop работают по проводу, и сумка переживает перезапуск сервера.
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


def bag_names(entries):
    """Имена предметов из разложенной сумки протокола 20."""
    return [entry.get("name") for entry in entries if isinstance(entry, dict)]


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

    print("\n=== а СОДЕРЖИМОЕ сумки приватно")
    state = boris.of("state")[-1]["state"]
    check("Борис получил свою сумку отдельным полем",
          bag_names(state.get("inventory")) == ["факел"], state.get("inventory"))
    check("и в его записи есть описание из каталога",
          "Просмол" in (state["inventory"][0].get("description") or ""),
          state["inventory"][0])
    check("в публичной карточке сумка пуста",
          state["players"]["Борис"]["inventory"] == [],
          state["players"]["Борис"]["inventory"])
    state = anya.of("state")[-1]["state"]
    check("Ане содержимое чужой сумки НЕ пришло",
          state["players"]["Борис"]["inventory"] == [],
          state["players"]["Борис"]["inventory"])
    check("и своя сумка у Ани пуста, а не подменена чужой",
          state.get("inventory") == [], state.get("inventory"))

    print("\n=== рассказчик сумки НЕ меняет")
    # Чистим ДО заявок: раунд запускается сам после последней, и clear() после неё стёр бы
    # сообщения того самого раунда, который проверяем.
    anya.clear()
    boris.clear()
    anya.cmd("осматриваю склеп")
    boris.cmd("свечу факелом")
    anya.wait(2.5)
    for who, client in (("Аня", anya), ("Борис", boris)):
        gains = [m for m in client.of("items") if m["add"]]
        check(f"{who} не получил выдачи от рассказчика", gains == [], gains)
    state = anya.of("state")[-1]["state"]
    check("предмета из блока рассказчика в сумке нет",
          "тестовый предмет" not in bag_names(state.get("inventory")),
          state.get("inventory"))
    check("раунд при этом состоялся", state["round"] >= 2, state["round"])

    print("\n=== /use по проводу: код применяет эффект и тратит заряд")
    boris.clear()
    boris.cmd("/give Борис зелье лечения")
    boris.wait(0.6)
    boris.clear()
    boris.cmd("/use зелье")
    boris.wait()
    system = [m["message"] for m in boris.of("system")]
    check("израсходованное зелье объявлено",
          any("израсходовал" in text for text in system), system)
    state = boris.of("state")[-1]["state"]
    check("зелье исчезло из сумки",
          "зелье лечения" not in bag_names(state.get("inventory")),
          state.get("inventory"))

    print("\n=== /pass по проводу: предмет переходит из рук в руки")
    anya.clear()
    boris.clear()
    boris.cmd("/pass Аня факел")
    boris.wait()
    passes = [m for m in anya.of("items") if m.get("source") == "pass"]
    check("передача объявлена типом items", bool(passes), anya.of("items"))
    if passes:
        check("в строке видно, кто кому передал",
              "Борис передал Аня: факел" in passes[-1]["message"], passes[-1]["message"])
    state = anya.of("state")[-1]["state"]
    check("факел лёг в сумку Ани", bag_names(state.get("inventory")) == ["факел"],
          state.get("inventory"))
    state = boris.of("state")[-1]["state"]
    check("и ушёл из сумки Бориса",
          "факел" not in bag_names(state.get("inventory")), state.get("inventory"))
    boris.clear()
    boris.cmd("/pass Аня зелье лечения")
    boris.wait()
    errors = [m["message"] for m in boris.of("error")]
    check("вторая передача за раунд отбита",
          any("уже передавал" in text for text in errors), errors)

    print("\n=== /inv и /drop по проводу")
    anya.clear()
    anya.cmd("/inv")
    anya.wait()
    report = [m["message"] for m in anya.of("system")]
    check("/inv показал сумку с описанием",
          any("факел" in text and "Просмол" in text for text in report), report)
    anya.clear()
    anya.cmd("/drop факел")
    anya.wait()
    drops = [m for m in anya.of("items") if not m["add"]]
    check("/drop объявлен типом items", bool(drops), anya.wait(0)[-3:])
    state = anya.of("state")[-1]["state"]
    check("факел ушёл из сумки",
          "факел" not in bag_names(state.get("inventory")), state.get("inventory"))

    print("\n=== сейв")
    anya.cmd("/give Аня верёвка")
    anya.wait(0.6)
    anya.close()
    boris.close()
    saved = json.loads(open(SAVE, encoding="utf-8").read())
    bag = saved["players"]["Аня"]["inventory"]
    check("сумка записана в сейв ЗАПИСЯМИ, а не строками",
          bag and isinstance(bag[0], dict) and "uses" in bag[0], bag)
    check("верёвка в сейве", "верёвка" in [item["name"] for item in bag], bag)
    check("поля gear в сейве нет", "gear" not in saved["players"]["Аня"],
          list(saved["players"]["Аня"]))
finally:
    log = stop(server)

print("\n=== перезапуск сервера: сумки переживают")
server = start_server()
try:
    anya = Client("Аня")
    anya.wait(1.0)
    state = anya.of("state")[-1]["state"]
    check("сумка на месте после перезапуска",
          "верёвка" in bag_names(state.get("inventory")), state.get("inventory"))
    anya.close()
finally:
    log += stop(server)

print("\n=== журнал сервера")
for line in log.splitlines():
    if "ПРЕДМЕТЫ" in line or "Traceback" in line or "ошибка" in line:
        print("   " + line)
check("в журнале сервера нет трейсбеков", "Traceback" not in log)
# Блок отбрасывает уже ПАРСЕР (parse.DROPPED), поэтому до сервера дельты не доходят
# вовсе — хост видит предупреждение разбора. Это и есть нужный след: по нему понятно,
# что модель по инерции пишет блок, которого в формате больше нет.
check("отброшенный блок рассказчика напечатан хосту",
      "больше не запрашивается" in log)

print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("предметы по проводу в порядке: сумка приватна, изменения видны всем")
