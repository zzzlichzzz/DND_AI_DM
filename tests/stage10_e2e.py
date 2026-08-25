"""Сквозная проверка этапа 10 через настоящие сокеты: два клиента, реальный сервер.

Ключа не требует: DND_FAKE_MARKUP=1. Проверяется то, чего офлайн не видит: limits и
предложенный набор доходят по проводу при входе, раскладка переживает перезапуск
сервера, после сохранения игрок заперт, а хостовая правка объявляется всем.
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
TMP = tempfile.mkdtemp(prefix="dnd_stage10_e2e_")
PORT = "8794"
SAVE = os.path.join(TMP, "save.json")

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


class Client:
    """Читает в фоновом потоке: буфер makefile после таймаута ненадёжен (урок этапа 8)."""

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
            return [message for message in self.messages if message.get("type") == kind]

    def state(self):
        states = self.of("state")
        return states[-1]["state"] if states else {}

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


def start_server():
    env = dict(os.environ, DND_PORT=PORT, DND_SAVE=SAVE, PYTHONIOENCODING="utf-8",
               DND_FAKE_MARKUP="1", DND_SECRETS=os.path.join(TMP, "no-key.json"))
    env.pop("DND_FAKE_HP", None)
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


def saved():
    return json.loads(open(SAVE, encoding="utf-8").read())


log = ""
print("=== запускаю сервер в локальном режиме с разметкой")
server = start_server()
try:
    anya, boris = Client("Аня"), Client("Борис")
    anya.wait(1.0)

    print("\n=== limits одним сообщением доходит до каждого при входе")
    for who, client in (("Аня", anya), ("Борис", boris)):
        limits_messages = client.of("limits")
        check(f"{who} получила пределы", bool(limits_messages), client.of("limits"))
        if limits_messages:
            limits = limits_messages[-1]
            check(f"{who}: предел описания равен 120",
                  limits.get("limits", {}).get("description") == 120, limits)
            check(f"{who}: коды характеристик едут числом полей",
                  isinstance(limits.get("codes"), list) and len(limits["codes"]) == 6,
                  limits.get("codes"))

    print("\n=== набор на раскладку приезжает вместе с первым состоянием")
    for who, client in (("Аня", anya), ("Борис", boris)):
        offer = client.state().get("players", {}).get(client.name, {}).get("stat_offer")
        check(f"{who} видит свой набор из шести",
              isinstance(offer, list) and len(offer) == 6, offer)

    print("\n=== /class и /main до сохранения, затем /stats запирает")
    anya.cmd("/class плут")
    anya.cmd("/main ХАР")
    offer = sorted(anya.state()["players"]["Аня"]["stat_offer"], reverse=True)
    pairs = " ".join(f"{code}={value}" for code, value in zip(
        ["СИЛ", "ЛОВ", "ТЕЛ", "ИНТ", "МДР", "ХАР"], offer))
    anya.cmd(f"/stats {pairs}")
    anya.wait(0.6)
    person = anya.state()["players"]["Аня"]
    check("раскладка сохранена в состоянии", bool(person["stats"]), person["stats"])
    check("основная характеристика записана", person["main_stats"] == ["ХАР"], person["main_stats"])
    check("класс записан", person["class_name"] == "плут", person["class_name"])
    check("набор стёрт после сохранения", person["stat_offer"] == [], person["stat_offer"])
    check("сосед видит карточку Ани с классом и статами",
          boris.state()["players"]["Аня"]["class_name"] == "плут"
          and bool(boris.state()["players"]["Аня"]["stats"]),
          boris.state()["players"]["Аня"])

    print("\n=== повторная раскладка отбита, переброс закрыт")
    anya.clear()
    anya.cmd("/stats " + pairs)
    anya.wait()
    check("повторное сохранение объясняет хостовую правку",
          any("/setstat" in m.get("message", "") for m in anya.of("error")), anya.of("error"))
    anya.clear()
    anya.cmd("/statroll")
    anya.wait()
    check("переброс после сохранения запрещён",
          any("уже сохранены" in m.get("message", "") for m in anya.of("error")),
          anya.of("error"))
    # После clear() последних состояний может не быть: отказы состояние не рассылают.
    # Источник истины для «ничего не изменилось» — сейв.
    check("состояние не изменилось от отказов",
          saved()["players"]["Аня"]["stats"] ==
          dict(zip(["СИЛ", "ЛОВ", "ТЕЛ", "ИНТ", "МДР", "ХАР"], offer)),
          saved()["players"]["Аня"]["stats"])

    print("\n=== переброс у того, кто ещё не сохранился, работает")
    first_offer = list(boris.state()["players"]["Борис"]["stat_offer"])
    boris.clear()
    boris.cmd("/statroll")
    boris.wait(0.6)
    second_offer = boris.state()["players"]["Борис"]["stat_offer"]
    check("переброс отвечает игроку", any("Новый набор" in m.get("message", "")
                                          for m in boris.of("system")), boris.of("system")[-2:])
    check("набор остался валидным: шесть значений",
          isinstance(second_offer, list) and len(second_offer) == 6,
          (first_offer, second_offer))

    print("\n=== хостовая точечная правка объявляется всем")
    anya.clear()
    boris.clear()
    anya.cmd("/setstat Аня ХАР 20")
    anya.wait(0.6)
    check("правка применена", saved()["players"]["Аня"]["stats"]["ХАР"] == 20,
          saved()["players"]["Аня"]["stats"])
    check("и объявлена соседу",
          any("правит характеристики" in m.get("message", "") for m in boris.of("system")),
          boris.of("system"))

    print("\n=== сейв согласован с тем, что видно клиентам")
    on_disk = saved()["players"]["Аня"]
    check("в сейве класс, основная и запертый набор",
          on_disk["class_name"] == "плут" and on_disk["main_stats"] == ["ХАР"]
          and on_disk["stats"].get("ХАР") == 20 and on_disk["stat_offer"] == [], on_disk)
    anya.close()
    boris.close()
finally:
    log += stop(server)

print("\n=== перезапуск сервера: характеристики переживают")
server = start_server()
try:
    anya = Client("Аня")
    anya.wait(1.0)
    person = anya.state()["players"]["Аня"]
    check("запертый набор на месте", person["stats"].get("ХАР") == 20, person["stats"])
    check("класс и основная на месте",
          person["class_name"] == "плут" and person["main_stats"] == ["ХАР"],
          (person["class_name"], person["main_stats"]))
    check("набор на раскладку не вернулся из ниоткуда", person["stat_offer"] == [],
          person["stat_offer"])
    anya.clear()
    offer = sorted(person["stat_offer"] or [])
    anya.cmd("/stats СИЛ=1 ЛОВ=1 ТЕЛ=1 ИНТ=1 МДР=1 ХАР=1" if not offer else "/stats")
    anya.wait()
    check("после перезапуска игрок всё ещё заперт",
          any("уже сохранены" in m.get("message", "") or "/setstat" in m.get("message", "")
              for m in anya.of("error")), anya.of("error"))
    anya.close()
finally:
    log += stop(server)

print("\n=== журнал сервера")
check("в журнале сервера нет трейсбеков", "Traceback" not in log)

print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("этап 10 по проводу в порядке")
