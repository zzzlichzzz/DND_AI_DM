"""Этап 32 в живом клиенте tkinter: вкладка «Карта», гексы, подсказка и клик.

На настоящих виджетах, а не на подделке, потому что вся правка — про геометрию и мышь:
какого размера выходит клетка, попадает ли курсор в место, что кладётся в поле заявки при
клике по знакомому месту и по пустой клетке. Подделка виджетов проверила бы только то, что
я её правильно подделал (тот же довод, что в stage21_gui, stage29_gui и stage30_gui).

ОКНО НАРОЧНО УЗКОЕ (640): карта живёт в правой панели, и мерить её надо в той тесноте, в
которой она работает у игрока, а не в развёрнутом на весь экран окне.
"""
import json
import math
import os
import sys
import tempfile
import tkinter as tk

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
os.environ["DND_CLIENT_SETTINGS"] = os.path.join(
    tempfile.mkdtemp(prefix="dnd_stage32_gui_"), "client.json")
os.environ["DND_LOG_DIR"] = tempfile.mkdtemp(prefix="dnd_log32_")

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


class Click:
    """Событие мыши: клиенту нужны только координаты внутри холста."""

    def __init__(self, x, y):
        self.x = int(x)
        self.y = int(y)


def spot(name, cell, kind="", desc="", roads=None, here=False, last=0):
    return {"name": name, "cell": list(cell), "desc": desc, "kind": kind,
            "first": 1, "last": last or 1, "roads": roads or {}, "here": here}


WORLD = {"place": "Гнилые топи", "places": [
    spot("Эль, рынок", (0, 0), "поселение", "городок в холмах у соснового леса",
         {"Лагерь гоблинов": 2}, last=1),
    spot("Лагерь гоблинов", (2, -2), "лес", "землянки за поваленными соснами",
         {"Эль, рынок": 2, "Гнилые топи": 3}, last=4),
    spot("Гнилые топи", (2, 1), "болото", "", {"Лагерь гоблинов": 3}, here=True, last=9),
]}


def state_message(world):
    player = {"hp": 20, "max_hp": 20, "eff_max_hp": 20, "ac": 12, "description": "гном",
              "traits": "", "skills": "", "conditions": [], "mood": "", "class_name": "воин",
              "main_stats": [], "stats": {}, "stat_offer": [], "inventory": [], "gold": 5800,
              "purse": "58 зм", "death_successes": 0, "death_failures": 0, "state": "жив",
              "level": 1, "xp": 0, "mana": 0, "mana_max": 0, "spells": [], "equipped": {},
              "size": "средний", "worn": ""}
    return {"type": "state", "state": {
        "round": 9, "story": "Отряд стоит у топей.", "premise": "", "history_rounds": 3,
        "events_count": 0, "knowledge": [], "private": "", "scene_type": "покой",
        "players": {"Лич": player},
        "battle": {"active": False, "ready": False, "width": 15, "height": 15,
                   "walls": [], "terrain": {}, "units": {}},
        "reach": [], "spellbook": [], "attacks": [], "inventory": [], "passed": "",
        "action_budget": {"actions": 1, "bonus": 1, "used": 0, "what": "",
                          "reaction_used": 0, "move_left": None, "disengaged": False},
        "shop": {}, "map": world,
    }}


root = tk.Tk()
# Окно НЕ скрываем: Tk не доставляет события мыши неотображённым виджетам, а здесь
# проверяются настоящие клики и наведение.
root.geometry("640x760")
client = DndClient(root)
client.name = "Лич"
client.sock = FakeSock()
UI.messagebox.showerror = lambda *a, **k: None
client.handle(state_message(WORLD))
root.update()


def kinds_of(shape):
    canvas = client.map_canvas
    return [item for item in canvas.find_all() if canvas.type(item) == shape]


print("=== A. вкладка появилась и переключается")
check("кнопка вкладки есть", "карта" in client.tab_buttons, sorted(client.tab_buttons))
check("подпись «Карта»", client.tab_titles.get("карта") == "Карта")
check("кадр вкладки есть", "карта" in client.tabs)
check("вкладка стоит последней, справа от «Задания»",
      list(client.tab_titles)[-1] == "карта", list(client.tab_titles))
client.show_tab("карта")
root.update()
check("вкладка открылась", client.active_tab == "карта")
check("холст карты виден", client.map_canvas.winfo_ismapped())


print("\n=== B. гексы, дороги и подпись места")
client.render_map(WORLD)
root.update()
check("нарисовано три гекса", len(kinds_of("polygon")) == 3, len(kinds_of("polygon")))
check("дороги нарисованы и не продублированы", len(kinds_of("line")) == 2,
      len(kinds_of("line")))
check("раскладка попаданий собрана", sorted(client.map_cells) == [(0, 0), (2, -2), (2, 1)],
      sorted(client.map_cells))
check("место отряда подписано над картой",
      "Гнилые топи" in client.map_here.cget("text"), client.map_here.cget("text"))
here_cell = client.map_cells[(2, 1)]
check("отряд в ЦЕНТРЕ холста",
      abs(here_cell[0] - client.map_canvas.winfo_width() / 2) < 2
      and abs(here_cell[1] - client.map_canvas.winfo_height() / 2) < 2,
      (round(here_cell[0]), round(here_cell[1]),
       client.map_canvas.winfo_width(), client.map_canvas.winfo_height()))
print(f"   холст {client.map_canvas.winfo_width()}x{client.map_canvas.winfo_height()}, "
      f"клетка {here_cell[2]:.0f} px")
# Все гексы обязаны лежать ВНУТРИ холста: без прокрутки уехавшее за край место исчезает.
size = here_cell[2]
outside = [item["name"] for (x, y, _s, item) in client.map_cells.values()
           if x < -1 or y < -1 or x > client.map_canvas.winfo_width() + 1
           or y > client.map_canvas.winfo_height() + 1]
check("ни одно место не уехало за край", not outside, outside)
check("клетка не мельче предела на картинку и не крупнее потолка",
      6.0 <= size <= 54.0, size)
# Цвет клетки — по виду места. Палитра в клиенте, вид приходит от сервера.
fills = {client.map_canvas.itemcget(item, "fill") for item in kinds_of("polygon")}
check("виды покрашены разными цветами", len(fills) == 3, fills)
check("цвет болота из палитры", UI.MAP_KIND_COLORS["болото"] in fills, fills)


print("\n=== C. плосковерхая геометрия: север строго вверх")
# Соседняя клетка на север обязана оказаться ровно над отрядом, иначе слово «север»
# в подсказке и в заявке означало бы не то, что игрок видит.
north = client._hex_center([2, 0], [2, 1], 30.0, 100.0, 100.0)
check("север — строго вверх", abs(north[0] - 100.0) < 1e-6 and north[1] < 100.0, north)
south_east = client._hex_center([3, 1], [2, 1], 30.0, 100.0, 100.0)
check("юго-восток — вправо и вниз",
      south_east[0] > 100.0 and south_east[1] > 100.0, south_east)
north_west = client._hex_center([1, 1], [2, 1], 30.0, 100.0, 100.0)
check("северо-запад — влево и вверх",
      north_west[0] < 100.0 and north_west[1] < 100.0, north_west)


print("\n=== D. подсказка по наведению")
x, y, _s, _item = client.map_cells[(0, 0)]
client._on_world_motion(Click(x, y))
root.update()
check("подсказка поднялась", client.map_tip is not None)
check("и знает, о какой клетке она", client.map_tip_key == (0, 0), client.map_tip_key)
tip_text = ""
if client.map_tip is not None:
    for kid in client.map_tip.winfo_children():
        tip_text = kid.cget("text")
check("в подсказке название", "Эль, рынок" in tip_text, tip_text[:60])
check("и описание", "городок в холмах" in tip_text, tip_text[:80])
check("и вид места", "поселение" in tip_text, tip_text)
check("и время пути до соседа", "Лагерь гоблинов" in tip_text and "2 р." in tip_text,
      tip_text)
# Архив событий в карту не приходит вовсе, но проверим, что подсказка не выдумывает его.
check("подсказка не показывает того, чего сервер не присылал",
      "тайн" not in tip_text.lower())
client._on_world_motion(Click(2, 2))
root.update()
check("на пустом месте подсказка гаснет", client.map_tip is None)


print("\n=== E. клик кладёт заявку в поле, но не отправляет")
client.action.delete(0, "end")
client._on_world_click(Click(x, y))
check("по знакомому месту — «идём к …»",
      client.action.get() == "идём к «Эль, рынок»", repr(client.action.get()))
check("в сеть ничего не ушло", not client.sock.lines, client.sock.lines)
client.action.delete(0, "end")
client._on_world_click(Click(here_cell[0], here_cell[1]))
check("клик по своему месту заявки не создаёт", client.action.get() == "",
      repr(client.action.get()))
# Пустая клетка: игрок вправе пойти в сторону, где ещё ничего нет.
step = size * 1.9
for label, dx, dy, want in (("вверх", 0, -step, "север"),
                            ("вниз", 0, step, "юг"),
                            ("вправо-вверх", step * 0.87, -step * 0.5, "северо-восток"),
                            ("вправо-вниз", step * 0.87, step * 0.5, "юго-восток"),
                            ("влево-вниз", -step * 0.87, step * 0.5, "юго-запад"),
                            ("влево-вверх", -step * 0.87, -step * 0.5, "северо-запад")):
    client.action.delete(0, "end")
    client._on_world_click(Click(here_cell[0] + dx, here_cell[1] + dy))
    check(f"пустая клетка {label} — «идём на {want}»",
          client.action.get() == f"идём на {want}", repr(client.action.get()))
check("сторон в клиентской копии ровно шесть", len(UI.MAP_SIDE_STEPS) == 6)


print("\n=== F. карта растёт: клетка мельчает, отряд остаётся в центре")
big = {"place": "Гнилые топи", "places": list(WORLD["places"])}
for index in range(12):
    big["places"].append(spot(f"Место {index}", (2 + index % 5, 1 - index // 2), "поле"))
client.render_map(big)
root.update()
grown = client.map_cells[(2, 1)]
check("клетка стала мельче", grown[2] < size, (round(size, 1), round(grown[2], 1)))
check("отряд по-прежнему в центре",
      abs(grown[0] - client.map_canvas.winfo_width() / 2) < 2, round(grown[0], 1))
outside = [item["name"] for (px, py, _s, item) in client.map_cells.values()
           if px < -1 or py < -1 or px > client.map_canvas.winfo_width() + 1
           or py > client.map_canvas.winfo_height() + 1]
check("и на большой карте всё влезло", not outside, outside)
print(f"   мест {len(big['places'])}, клетка {grown[2]:.0f} px")


print("\n=== G. пустая карта и мусор")
client.render_map({"places": [], "place": ""})
root.update()
check("пустая карта объясняет себя, а не молчит",
      len(kinds_of("text")) == 1 and not kinds_of("polygon"),
      (len(kinds_of("text")), len(kinds_of("polygon"))))
check("подпись места пуста", client.map_here.cget("text") == "",
      client.map_here.cget("text"))
for junk in (None, {}, {"places": None}, {"places": ["строка", None, {}]},
             {"places": [{"name": "без клетки"}]},
             {"places": [{"name": "мусорная клетка", "cell": "север"}]},
             {"places": [{"name": "Х", "cell": [0, 0], "roads": None}]}):
    try:
        client.render_map(junk)
        root.update()
        check(f"мусор {str(junk)[:38]} обработан", True)
    except Exception as error:  # noqa: BLE001
        check(f"мусор {str(junk)[:38]} обработан", False, repr(error))
check("после мусора карта рисуется заново",
      client.render_map(WORLD) is None and len(kinds_of("polygon")) == 3,
      len(kinds_of("polygon")))
# Карта приходит внутри state: проверяем весь путь, а не только render_map.
client.handle(state_message(WORLD))
root.update()
check("карта пришла состоянием и нарисовалась", len(kinds_of("polygon")) == 3,
      len(kinds_of("polygon")))
client.handle(state_message({"places": [], "place": ""}))
root.update()
check("и опустела состоянием тоже", not kinds_of("polygon"), len(kinds_of("polygon")))

root.destroy()
print()
if bad:
    print(f"ПРОВАЛЫ ({len(bad)}):")
    for name in bad:
        print("  - " + name)
    sys.exit(1)
print("этап 32 (клиент): карта края, подсказки и клик в заявку в порядке")
