"""Сквозная проверка этапа 9 через настоящие сокеты: два клиента, реальный сервер.

Ключа не требует: DND_FAKE_MARKUP=1 плюс DND_FAKE_HP задают размеченный ответ с блоком ХП.
Проверяется то, чего офлайновые тесты не видят: доходят ли сообщения hp до ОБОИХ игроков
по проводу, и переживают ли состояние умирающего и счётчики спасбросков перезапуск сервера.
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
TMP = tempfile.mkdtemp(prefix="dnd_stage9_e2e_")
PORT = "8793"
SAVE = os.path.join(TMP, "save.json")

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


class Client:
    """Читает в фоновом потоке, как настоящий клиент.

    Поток, а не таймаут на сокете: после сработавшего таймаута буфер socket.makefile
    остаётся в неопределённом состоянии, и следующее чтение уже ничего не отдаёт.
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
            return [message for message in self.messages if message.get("type") == kind]

    def state(self):
        states = self.of("state")
        return states[-1]["state"] if states else {}

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


def start_server(fake_hp=None):
    env = dict(os.environ, DND_PORT=PORT, DND_SAVE=SAVE, PYTHONIOENCODING="utf-8",
               DND_FAKE_MARKUP="1", DND_SECRETS=os.path.join(TMP, "no-key.json"))
    if fake_hp is None:
        env.pop("DND_FAKE_HP", None)
    else:
        env["DND_FAKE_HP"] = fake_hp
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


print("=== запускаю сервер в локальном режиме с разметкой")
server = start_server()
log = ""
try:
    anya, boris = Client("Аня"), Client("Борис")
    anya.wait(0.8)

    print("\n=== /hp 0 доходит до обоих игроков")
    anya.clear()
    boris.clear()
    anya.cmd("/hp Аня 0")
    anya.wait()
    for who, client in (("автор команды", anya), ("сосед", boris)):
        messages = client.of("hp")
        check(f"{who} получил сообщение hp", bool(messages), client.wait(0)[-2:])
        if messages:
            check(f"{who} видит готовую строку",
                  "падает при смерти" in messages[-1]["message"], messages[-1]["message"])
            check(f"{who} видит структуру",
                  messages[-1]["name"] == "Аня" and messages[-1]["hp"] == 0
                  and messages[-1]["state"] == "dying", messages[-1])
    check("состояние умирающего видно обоим в карточке",
          boris.state()["players"]["Аня"]["hp"] == 0
          and boris.state()["players"]["Аня"]["dead"] is False,
          boris.state()["players"]["Аня"])

    print("\n=== заявка умирающего отбита по проводу")
    anya.clear()
    anya.cmd("бегу к выходу")
    anya.wait()
    check("игрок получил отказ с объяснением",
          any("при смерти" in m.get("message", "") for m in anya.of("error")), anya.of("error"))
    check("а не «записал действие»",
          not any("записал действие" in m.get("message", "") for m in anya.of("system")),
          anya.of("system"))
    # Правка карточки — метаданные, а не поступок: она должна работать и без сознания.
    anya.clear()
    anya.cmd("/desc гном-плут со шрамом")
    anya.wait()
    check("правка карточки разрешена",
          anya.state()["players"]["Аня"]["description"] == "гном-плут со шрамом",
          anya.state()["players"]["Аня"]["description"])

    print("\n=== спасброски в раунде доходят до обоих")
    # Раунд здесь запускается ТОЛЬКО командой /go, и заявок не подаём вовсе.
    #
    # Так пришлось переписать: раньше тест отправлял заявку Бориса и рассчитывал, что
    # раунд её дождётся команды. На самом деле автозапуск срабатывал НЕМЕДЛЕННО —
    # условие «все, кто мог, заявились» уже выполнено, ведь Аня при смерти и заявляться
    # не может. Первый (незаметный для теста) раунд съедал спасброск, буферы после него
    # чистились, а второй раунд по /go спасбросков уже не давал, если первый поднял Аню
    # натуральной двадцаткой. Отсюда плавающий провал «Аня видит спасброск» примерно
    # в каждом шестом прогоне — на чистом коде тоже.
    #
    # Состояние «при смерти» ставим заново доверенным путём: предыдущие проверки могли
    # её поднять. Двумя шагами (доверху, потом в ноль), потому что из мёртвого состояния
    # одним /hp 0 не выйти — счётчик провалов остался бы полным.
    anya.cmd("/hp Аня 10")
    anya.wait(0.5)
    anya.cmd("/hp Аня 0")
    anya.wait(0.5)
    anya.clear()
    boris.clear()
    boris.cmd("/go")
    boris.wait(2.5)
    for who, client in (("Аня", anya), ("Борис", boris)):
        saves = [m for m in client.of("hp") if m["source"] == "save"]
        check(f"{who} видит спасброск", bool(saves), client.of("hp"))
        if saves:
            check(f"{who} видит бросок и порог",
                  "d20=" in saves[0]["message"] and "против 10" in saves[0]["message"],
                  saves[0]["message"])
    person = saved()["players"]["Аня"]
    check("счётчик спасбросков записан в сейв",
          person["death_successes"] + person["death_failures"] > 0
          or person["hp"] > 0 or person["dead"], person)

    print("\n=== /aid по проводу")
    # Помощь может и не удаться с первого раза — кубик настоящий. Повторяем, пока
    # состояние не изменится или пока попытки не кончатся: тест проверяет доставку
    # и применение, а не удачу.
    #
    # Сначала возвращаем Аню в состояние «при смерти» доверенным путём: сперва
    # поднимаем доверху, потом роняем в ноль. Двумя шагами, а не одним, потому что
    # предыдущий раунд спасбросков мог оставить её и поднятой (натуральная 20 или три
    # успеха), и МЁРТВОЙ (три провала) — из смерти в «при смерти» одним /hp 0 не
    # выйти, счётчик провалов остался бы полным. Без этой подготовки цикл ниже выходил
    # на первой же проверке, не отправив ни одного /aid, и проверка «попытки помощи
    # объявлены» падала на пустом списке примерно в каждом третьем прогоне.
    anya.cmd("/hp Аня 10")
    anya.wait(0.6)
    anya.cmd("/hp Аня 0")
    anya.wait(0.6)
    before = saved()["players"]["Аня"]
    check("подготовка: Аня снова при смерти, а не поднята и не мертва",
          before["hp"] == 0 and not before["dead"]
          and before["death_failures"] < 3, before)
    boris.clear()
    anya.clear()
    raised = False
    for _ in range(12):
        person = saved()["players"]["Аня"]
        if person["dead"] or person["hp"] > 0:
            break
        boris.cmd("/aid Аня")
        boris.wait(0.6)
        if saved()["players"]["Аня"]["hp"] > 0:
            raised = True
            break
    aids = [m for m in boris.of("hp") if m["source"] == "aid"]
    check("попытки помощи объявлены", bool(aids), boris.of("hp")[-2:])
    check("и доходят до второго игрока",
          bool([m for m in anya.of("hp") if m["source"] == "aid"]), anya.of("hp")[-2:])
    if aids:
        check("в объявлении есть бросок и помогающий",
              "d20=" in aids[-1]["message"] and aids[-1]["actor"] == "Борис", aids[-1])
    person = saved()["players"]["Аня"]
    # Удачная помощь теперь ПОДНИМАЕТ на ноги, а не оставляет лежать «стабилизированной»:
    # ровно из этого тупика живая партия не смогла выбраться.
    check("после удачной помощи персонаж в игре",
          (person["hp"] > 0 and person["death_failures"] == 0) if raised else not raised, person)

    print("\n=== урон от рассказчика применяется и объявляется")
    anya.close()
    boris.close()
finally:
    log = stop(server)

server = start_server(fake_hp="-3")
try:
    anya, boris = Client("Аня"), Client("Борис")
    anya.wait(1.0)
    # Аня после первой части лежит или стабилизирована. Поднимаем её руками: /hp хоста
    # работает всегда, и это же проверяет, что подъём чистит счётчики.
    anya.cmd("/hp Аня 10")
    anya.wait(0.6)
    check("хост поднял персонажа обратно",
          saved()["players"]["Аня"]["hp"] == 10
          and saved()["players"]["Аня"]["death_failures"] == 0,
          saved()["players"]["Аня"])
    # Дельта заглушки — РОВНО треть запаса (этап 27): вне боя рассказчик не вправе снять
    # больше, лишнее срезается. Раньше здесь стояло -4, и с введением предела каждый
    # раунд молча превращался в -3 — тест считал по своим числам и разъезжался с игрой.
    # Взято -3, чтобы проверялась доставка и машина состояний, а не обрезка: у неё
    # свой набор (stage27_test, блок D).
    #
    # Чистим ДО заявок: раунд запускается сам после последней, и clear() после неё стёр бы
    # его сообщения.
    anya.clear()
    boris.clear()
    anya.cmd("лезу в трещину")
    boris.cmd("свечу факелом")
    anya.wait(2.5)
    for who, client in (("Аня", anya), ("Борис", boris)):
        scene_hp = [m for m in client.of("hp") if m["source"] == "scene"]
        check(f"{who} видит урон от рассказчика", bool(scene_hp), client.of("hp"))
        if scene_hp:
            check(f"{who} видит структуру урона",
                  scene_hp[-1]["delta"] == -3 and scene_hp[-1]["max_hp"] == 10, scene_hp[-1])
    check("урон применён обоим",
          saved()["players"]["Аня"]["hp"] == 7 and saved()["players"]["Борис"]["hp"] == 7,
          {name: person["hp"] for name, person in saved()["players"].items()})

    print("\n=== добивающий урон роняет при смерти, а не убивает")
    # Три раунда по трети запаса: 10 → 7 → 4 → 1 → 0. Раундов на один больше, чем было
    # с прежней дельтой, и это ровно то, чего добивался этап 27: прозой персонажа теперь
    # не уложить одним абзацем, только доработать до нуля.
    for round_text in (("лезу дальше", "иду за ней"), ("лезу ещё", "страхую")):
        anya.clear()
        anya.cmd(round_text[0])
        boris.cmd(round_text[1])
        anya.wait(2.5)
    person = saved()["players"]["Аня"]
    check("после трёх ран персонаж на исходе, но жив",
          person["hp"] == 1 and person["dead"] is False, person)
    anya.clear()
    anya.cmd("срываюсь вниз")
    boris.cmd("тянусь за ней")
    anya.wait(2.5)
    person = saved()["players"]["Аня"]
    check("последний урон уложил при смерти, а НЕ убил",
          person["hp"] == 0 and person["dead"] is False, person)
    falls = [m for m in anya.of("hp") if m.get("state") == "dying"]
    check("падение при смерти объявлено", bool(falls), anya.of("hp")[-2:])

    print("\n=== раунд из одних спасбросков: оба лежат, заявок нет")
    # Проверять перезапуск на нулевых счётчиках бессмысленно: ноль равен нулю и без
    # сохранения. Поэтому сначала накручиваем настоящий счётчик, а уже потом перезапускаем.
    #
    # Автозапуск здесь НЕ срабатывает намеренно: заявок у лежащих нет по правилам,
    # то есть условие «все, кто мог, заявились» не наступает никогда. Прокрутить
    # спасброски может только человек командой /go — иначе сервер молотил бы раунды
    # сам, без единого живого участника.
    anya.clear()
    boris.clear()
    anya.cmd("/go")
    anya.wait(2.5)
    saves = [m for m in anya.of("hp") if m["source"] == "save"]
    check("спасброски кинуты обоим лежащим",
          len({m["name"] for m in saves}) == 2, [m["message"] for m in saves])
    check("раунд без единой заявки всё равно прошёл",
          anya.state().get("round", 1) > 1, anya.state().get("round"))
    people = saved()["players"]
    check("счётчики в сейве стали ненулевыми",
          any(person["death_successes"] or person["death_failures"]
              or person["hp"] > 0 or person["dead"] for person in people.values()),
          {name: (p["death_successes"], p["death_failures"], p["hp"], p["dead"])
           for name, p in people.items()})
    # Перед выключением фиксируем ЗАВЕДОМО непустое состояние: спасброски настоящие,
    # и раунд выше мог поднять Аню натуральной двадцаткой — тогда после перезапуска
    # сравнивать было бы нечего (ноль равен нулю и без сохранения). Роняем её в «при
    # смерти» доверенным путём: это подготовка следующей проверки, а не её предмет.
    anya.cmd("/hp Аня 0")
    anya.wait(0.6)
    anya.close()
    boris.close()
finally:
    log += stop(server)

print("\n=== перезапуск сервера: состояние и счётчики переживают")
before = saved()["players"]["Аня"]
# Что именно уцелело — неважно, важно чтобы было НЕ пустое значение по умолчанию.
# Проверка «есть что терять» держит любое из четырёх: успехи, провалы, смерть или ноль
# ХП. Все они могли сложиться по-разному: кубики настоящие, а раундов спасбросков
# прошло несколько.
check("до перезапуска у Ани есть что терять",
      bool(before["death_successes"] or before["death_failures"]
           or before["dead"] or before["hp"] == 0), before)
server = start_server()
try:
    anya = Client("Аня")
    anya.wait(1.0)
    person = anya.state()["players"]["Аня"]
    check("состояние на месте после перезапуска",
          person["hp"] == before["hp"] and person["dead"] == before["dead"],
          f"{before} -> {person}")
    check("счётчики спасбросков не сброшены перезапуском",
          person["death_successes"] == before["death_successes"]
          and person["death_failures"] == before["death_failures"],
          f"{before} -> {person}")
    # Механика для промпта тоже живёт в сейве: перезапуск не должен терять броски,
    # которые игроки уже увидели, иначе следующая сцена разойдётся с чатом.
    check("механика для промпта уцелела в сейве",
          isinstance(saved().get("mechanics"), list), saved().get("mechanics"))
    anya.clear()
    anya.cmd("встаю и бегу")
    anya.wait()
    if before["hp"] == 0 and not before["dead"]:
        check("после перезапуска заявка умирающего всё ещё отбивается",
              any("при смерти" in m.get("message", "") for m in anya.of("error")),
              anya.of("error"))
    else:
        # Аня могла умереть или подняться на настоящих кубиках. Если она в игре, отказа
        # быть НЕ должно — это и есть исправление тупика; если мертва, отказ обязателен.
        if person["dead"]:
            check("мёртвой заявка отбивается", bool(anya.of("error")), anya.of("error"))
        else:
            check("поднявшаяся снова играет без отказов",
                  not anya.of("error"), anya.of("error"))
    anya.close()
finally:
    log += stop(server)

print("\n=== журнал сервера")
for line in log.splitlines():
    if "ХП" in line or "Traceback" in line or "разметка" in line:
        print("   " + line)
check("в журнале сервера нет трейсбеков", "Traceback" not in log)

print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("этап 9 по проводу в порядке")
