"""Этап 34, интерфейс: надпись ожидания раунда и витрина, выбранная сценой.

Живая партия, жалоба игрока дословно: «не хватает информации о том что идет загрузка».
Раунд занимал от 3 до 22 секунд (замерено по журналу той же партии), и всё это время
экран не менялся ничем: ни надписи, ни курсора, ни счётчика. Игрок не знал, ушла ли
заявка и ждать ему или нажимать снова.

Здесь проверяется настоящее дерево виджетов Tk, а не исходник: строка состояния и бейдж
у номера раунда — то, на что игрок смотрит, и подменять их проверкой подстроки в файле
значило бы проверять свои же намерения.

Ни одного сетевого запроса: сообщения подкладываются прямо в handle.
"""
import os
import sys
import tempfile
import tkinter as tk

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
os.environ["DND_CLIENT_SETTINGS"] = os.path.join(
    tempfile.mkdtemp(prefix="dnd_stage34_gui_"), "client.json")
os.environ["DND_LOG_DIR"] = tempfile.mkdtemp(prefix="dnd_log34_")

import ui.client as UI  # noqa: E402
from ui.client import DndClient  # noqa: E402

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


class FakeSock:
    def __init__(self):
        self.lines = []

    def sendall(self, data):
        self.lines.append(data.decode())


def state_message(resolving=False, scene="покой"):
    player = {"hp": 9, "max_hp": 9, "eff_max_hp": 9, "ac": 10, "description": "",
              "traits": "", "skills": "", "conditions": [], "mood": "", "class_name": "",
              "main_stats": [], "stats": {}, "stat_offer": [], "inventory": [], "gold": 0,
              "purse": "пусто", "death_successes": 0, "death_failures": 0, "state": "жив",
              "level": 1, "xp": 0, "mana": 0, "mana_max": 0, "spells": [], "equipped": {},
              "size": "", "worn": ""}
    return {"type": "state", "state": {
        "round": 12, "story": "Отряд стоит у прилавка.", "premise": "",
        "history_rounds": 3, "events_count": 0, "knowledge": [], "private": "",
        "scene_type": scene, "players": {"Лич": player},
        "battle": {"active": False, "ready": False, "width": 15, "height": 15,
                   "walls": [], "terrain": {}, "units": {}},
        "reach": [], "spellbook": [], "attacks": [], "inventory": [], "passed": "",
        "action_budget": {"actions": 1, "bonus": 1, "used": 0, "what": "",
                          "reaction_used": 0, "move_left": None, "disengaged": False},
        "shop": {}, "map": {"place": "", "places": []},
        "resolving": resolving,
    }}


root = tk.Tk()
root.geometry("640x760")
client = DndClient(root)
client.name = "Лич"
client.sock = FakeSock()
UI.messagebox.showerror = lambda *a, **k: None
client.status_base = "Подключено к 127.0.0.1:8765 как Лич"
client.status.configure(text=client.status_base)

print("=== A. раунд пошёл: надпись и счётчик")
client.handle(state_message(resolving=True))
root.update()
check("строка состояния говорит про раунд",
      client.status.cget("text").startswith("Рассказчик описывает раунд"),
      client.status.cget("text"))
check("бейдж раунда помечен", "пишет" in client.round_label.cget("text"),
      client.round_label.cget("text"))
check("номер раунда из бейджа не потерялся",
      "12" in client.round_label.cget("text"), client.round_label.cget("text"))
# Секунды растут: неподвижная надпись через двадцать секунд сама читается зависанием.
client.waiting_since -= 7
client.tick_waiting()
root.update()
check("счётчик считает секунды", "7 с" in client.status.cget("text"),
      client.status.cget("text"))
# Поле заявки НЕ блокируется намеренно: заявку во время генерации подать можно,
# она уйдёт в следующий раунд, и сервер об этом пишет сам.
check("поле заявки осталось рабочим", str(client.action.cget("state")) == "normal",
      client.action.cget("state"))

print("\n=== B. сцена приехала: ожидание гаснет")
client.handle(state_message(resolving=False, scene="торговля"))
root.update()
check("строка состояния вернулась",
      client.status.cget("text") == "Подключено к 127.0.0.1:8765 как Лич",
      client.status.cget("text"))
check("бейдж вернулся к типу сцены",
      client.round_label.cget("text") == "Раунд 12 · торговля",
      client.round_label.cget("text"))
check("ожидание снято", client.waiting_since is None, client.waiting_since)
# Лишний тик после конца раунда ничего не переписывает: иначе надпись возвращалась бы
# сама через полсекунды после сцены.
client.tick_waiting()
root.update()
check("тик после конца раунда молчит",
      client.status.cget("text") == "Подключено к 127.0.0.1:8765 как Лич",
      client.status.cget("text"))

print("\n=== C. обрыв во время ожидания: причина не затирается")
client.handle(state_message(resolving=True))
root.update()
client.disconnect("Соединение с сервером потеряно: сервер закрыл соединение")
root.update()
check("причина обрыва в строке состояния",
      "потеряно" in client.status.cget("text"), client.status.cget("text"))
client.tick_waiting()
root.update()
check("счётчик не перебивает причину",
      "потеряно" in client.status.cget("text"), client.status.cget("text"))

root.destroy()

print()
if bad:
    print(f"ЭТАП 34 (GUI): ПРОВАЛОВ {len(bad)}")
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("этап 34 (GUI): все проверки прошли")
