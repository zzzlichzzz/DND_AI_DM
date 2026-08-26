"""Этап 18b: карта боя в живом клиенте tkinter и журнал диагностики.

Проверяется на настоящих виджетах, а не на подделке: карта рисуется, клик по
достижимой клетке отправляет /battle move, клик по недостижимой не отправляет
ничего, перемещение юнита не роняет отрисовку (был NameError на `root`),
а всякая ошибка ложится в файл журнала.
"""
import io
import json
import os
import sys
import tempfile
import tkinter as tk

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
os.environ["DND_CLIENT_SETTINGS"] = os.path.join(
    os.environ.get("TEMP", "."), "stage18_client_probe.json")
LOG_DIR = tempfile.mkdtemp(prefix="dnd_log_")
os.environ["DND_LOG_DIR"] = LOG_DIR

import diag  # noqa: E402
import ui.client as UI  # noqa: E402
from ui.client import DndClient, MAP_DEFAULT_HEIGHT  # noqa: E402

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


LOG_PATH = diag.setup("probe")
root = tk.Tk()
root.withdraw()
client = DndClient(root)
client.name = "Лич"
sock = FakeSock()
client.sock = sock
UI.messagebox.showerror = lambda *a, **k: None


def commands():
    return [json.loads(line)["command"] for line in sock.lines if line.strip()]


def clear():
    sock.lines.clear()


def log_text():
    if not LOG_PATH or not os.path.exists(LOG_PATH):
        return ""
    return io.open(LOG_PATH, encoding="utf-8").read()


def state_message(battle, reach, **extra):
    player = {"hp": 12, "max_hp": 10, "eff_max_hp": 12, "ac": 12,
              "description": "", "traits": "", "skills": "", "conditions": [],
              "mood": "", "class_name": "волшебник", "main_stats": [],
              "stats": {"СИЛ": 10, "ЛОВ": 14, "ТЕЛ": 13, "ИНТ": 15, "МДР": 12, "ХАР": 11},
              "stat_offer": [], "inventory": [], "gear": [], "gold": 0,
              "death_successes": 0, "death_failures": 0, "dead": False,
              "level": 1, "xp": 0, "mana": 4, "mana_max": 4,
              "mana_alias": "манна", "spells": ["Свет", "Мистический снаряд"]}
    payload = {"round": 2, "story": "Бой", "premise": "", "knowledge": [],
               "private": "", "scene_type": "бой",
               "players": {"Лич": player}, "battle": battle, "reach": reach}
    payload.update(extra)
    return {"type": "state", "state": payload}


def battle_field(pos=(2, 2), walls=(), enemies=(), ready=True, size=(18, 12)):
    units = {"Лич": {"pos": [pos[0], pos[1]], "is_player": True, "speed": 6}}
    for name, cell in enemies:
        units[name] = {"pos": [cell[0], cell[1]], "is_player": False, "speed": 6}
    return {"active": True, "ready": ready, "width": size[0], "height": size[1],
            "walls": [list(w) for w in walls], "terrain": {"болото": [[5, 5]]},
            "units": units}


print("\n=== A. карта рисуется и содержит всё присланное")
field = battle_field(walls=((7, 1), (7, 2), (7, 3)),
                     enemies=(("Скелет-1", (12, 3)), ("Скелет-2", (13, 7))))
reach = [[x, y] for x in range(1, 6) for y in range(1, 6) if (x, y) != (2, 2)]
client.handle(state_message(field, reach))
canvas = client.battle_canvas
check("холст карты создан", canvas is not None)
items = canvas.find_all() if canvas else []
check("на холсте есть объекты", len(items) > 0, len(items))
ovals = [i for i in items if canvas.type(i) == "oval"]
check("три фигурки: игрок и два врага", len(ovals) == 3, len(ovals))
rects = [i for i in items if canvas.type(i) == "rectangle"]
check("стены и подсветка нарисованы прямоугольниками",
      len(rects) >= len(field["walls"]) + len(reach), len(rects))
texts = [canvas.itemcget(i, "text") for i in items if canvas.type(i) == "text"]
check("имена врагов подписаны",
      any("Скелет" in t for t in texts), [t for t in texts if t])
check("размер холста под сетку",
      canvas.winfo_reqwidth() > 100 and canvas.winfo_reqheight() > 80,
      (canvas.winfo_reqwidth(), canvas.winfo_reqheight()))

print("\n=== B. клик по клетке")
cell = client._battle_cell
clear()
event = type("E", (), {"x": 4 * cell + cell // 2, "y": 4 * cell + cell // 2})()
client._on_canvas_click(event)
check("клик по достижимой клетке отправил перемещение",
      commands() == ["/battle move Лич 4 4"], commands())
clear()
far = type("E", (), {"x": 15 * cell + 2, "y": 9 * cell + 2})()
client._on_canvas_click(far)
check("клик вне радиуса ничего не отправил", commands() == [], commands())
check("и объяснён в журнале", "вне радиуса" in log_text())
clear()
home = type("E", (), {"x": 2 * cell + 2, "y": 2 * cell + 2})()
client._on_canvas_click(home)
check("клик по себе ничего не отправил", commands() == [], commands())

print("\n=== C. пустой reach объясняется, а не молчит")
clear()
client.handle(state_message(battle_field(), []))
client._on_canvas_click(type("E", (), {"x": 4 * cell + 2, "y": 4 * cell + 2})())
check("без достижимых клеток команда не уходит", commands() == [], commands())
check("причина записана в журнал",
      "не прислал ни одной достижимой" in log_text())

print("\n=== D. перемещение юнита не роняет отрисовку (регресс NameError root)")
before_errors = log_text().count("ERROR")
client.handle(state_message(battle_field(pos=(2, 2)), reach))
client.handle(state_message(battle_field(pos=(5, 4)), reach))
root.update()
# Прогоняем таймеры анимации: без self.root они падали с NameError на каждом кадре.
for _ in range(20):
    root.update()
after_errors = log_text().count("ERROR")
check("анимация перемещения не дала ни одной ошибки",
      after_errors == before_errors, log_text()[-400:] if after_errors else "")
check("панель игроков продолжает рисоваться после перемещения",
      len(client.players.winfo_children()) > 0)

print("\n=== D2. быстрые перерисовки не оставляют копий юнита")
clear()
errors_before_d2 = log_text().count("ERROR")
# Три состояния подряд БЕЗ прокрутки таймеров между ними: вторая и третья
# перерисовки застают предыдущую анимацию незавершённой. Раньше запись о фигурке
# обновлялась только на последнем кадре, поэтому новая волна брала УДАЛЁННУЮ
# фигурку и заводила цепочку таймеров рядом со старой — на карте плодились копии.
client.handle(state_message(battle_field(pos=(2, 2)), reach))
client.handle(state_message(battle_field(pos=(6, 3)), reach))
client.handle(state_message(battle_field(pos=(10, 8)), reach))
client.handle(state_message(battle_field(pos=(4, 11)), reach))
for _ in range(60):
    root.update()
canvas_now = client.battle_canvas
ovals_now = [i for i in canvas_now.find_all() if canvas_now.type(i) == "oval"]
texts_now = [t for t in (canvas_now.itemcget(i, "text")
                         for i in canvas_now.find_all()
                         if canvas_now.type(i) == "text") if t]
expected_units = len(battle_field()["units"])
check(f"фигурок ровно по числу юнитов ({expected_units}), копий нет",
      len(ovals_now) == expected_units,
      f"овалов {len(ovals_now)}, подписей {len(texts_now)}: {texts_now}")
check("и подписей тоже по числу юнитов", len(texts_now) == expected_units, texts_now)
d2_errors = log_text().count("ERROR") - errors_before_d2
check("гонка анимаций не дала ни одной ошибки", d2_errors == 0,
      log_text()[-300:] if d2_errors else "")
# Фигурка игрока обязана оказаться в финальной позиции последнего состояния.
final = battle_field()["units"]["Лич"]["pos"]
px = final[0] * client._battle_cell + client._battle_cell // 2
py = final[1] * client._battle_cell + client._battle_cell // 2
near_final = []
for i in ovals_now:
    x1, y1, x2, y2 = canvas_now.coords(i)
    near_final.append((abs((x1 + x2) / 2 - px), abs((y1 + y2) / 2 - py)))
player_r = max(4, client._battle_cell // 3)
check("после прокрутки таймеров кто-то стоит в финальной клетке",
      any(dx <= player_r and dy <= player_r + 12 for dx, dy in near_final),
      sorted(near_final)[:3])

print("\n=== E. карточка показывает производные статы")
labels = []


def walk(widget):
    for child in widget.winfo_children():
        try:
            labels.append(str(child.cget("text")))
        except tk.TclError:
            pass
        walk(child)


walk(client.players)
joined = " | ".join(labels)
check("эффективный максимум HP, а не база", "12 / 12 HP" in joined, joined[:200])
check("КД от сервера", "КД 12" in joined, joined[:200])
check("манна рядом с HP в одной строке",
      any("HP" in text and "манна" in text for text in labels), joined[:200])
check("заклинания видны игроку", "Мистический снаряд" in joined)

print("\n=== F. карта уходит вместе с концом боя")


def map_hidden(c):
    value = c.scene_split.paneconfigure(c.map_wrap, "hide")
    if isinstance(value, tuple):
        value = value[-1]
    return str(value) in ("1", "True", "true")


client.handle(state_message({"active": False, "ready": False, "width": 18,
                             "height": 12, "walls": [], "terrain": {}, "units": {}}, []))
check("панель карты спрятана", map_hidden(client))
check("холст пережил конец боя: высота ползунка доживёт",
      client.battle_canvas is not None)
client.handle(state_message(field, reach))
check("и возвращается при новом бое", not map_hidden(client))

print("\n=== H. поле ввода видно даже на маленьком окне с картой")
# Отдельный клиент на стеснённом окне: минимальный размер из build() плюс карта.
# Регресс: нижний блок пакуется последним сверху вниз и отрезается, когда карта
# боя съедает вертикаль — игрок оставался без поля ввода.
small = tk.Toplevel(root)
client_small = DndClient(small)
# Тесную геометрию ставим ПОСЛЕ конструктора: build() сам вписывает окно в экран
# и перетёр бы размер, заданный заранее.
small.geometry("900x520")
client_small.name = "Лич"
client_small.sock = FakeSock()
UI.messagebox.showerror = lambda *a, **k: None
client_small.handle(state_message(battle_field(walls=((7, 1), (7, 2)),
                                               enemies=(("Скелет-1", (12, 3)),)), reach))
small.update_idletasks()
small.update()


def bottom_visible(widget, window):
    """Виджет целиком в пределах окна по вертикали."""
    if not widget.winfo_ismapped():
        return False
    return widget.winfo_rooty() + widget.winfo_height() \
        <= window.winfo_rooty() + window.winfo_height() + 1


action_frame = client_small.action.master
send_buttons = [w for w in action_frame.winfo_children() if isinstance(w, tk.Button)]
check("поле ввода отображено", client_small.action.winfo_ismapped())
check("кнопка отправки отображена", bool(send_buttons) and send_buttons[0].winfo_ismapped())
check("поле ввода целиком в окне", bottom_visible(client_small.action, small),
      (client_small.action.winfo_rooty(), client_small.action.winfo_height(),
       small.winfo_rooty(), small.winfo_height()))
if send_buttons:
    check("кнопка отправки целиком в окне", bottom_visible(send_buttons[0], small),
          (send_buttons[0].winfo_rooty(), send_buttons[0].winfo_height()))
check("подсказка над вводом на месте", client_small.hint.winfo_ismapped()
      and bottom_visible(client_small.hint, small))
check("журнал на месте", client_small.log.winfo_ismapped()
      and bottom_visible(client_small.log, small))
check("карта при этом открыта", client_small.battle_canvas is not None
      and client_small.battle_canvas.winfo_ismapped())
check("ввод НИЖЕ карты: порядок колонки правильный",
      client_small.action.winfo_rooty() > client_small.battle_canvas.winfo_rooty())

print("\n=== I. карта на всю ширину, саш делит высоту, колесо листает поле")
# Отдельный высокий клиент: на минимуме в 520px сашу некуда двигаться —
# нижний блок и минимумы панелей съедают почти весь запас.
big = tk.Toplevel(root)
big.geometry("900x760")
client_big = DndClient(big)
client_big.name = "Лич"
client_big.sock = FakeSock()
UI.messagebox.showerror = lambda *a, **k: None
client_big.handle(state_message(battle_field(walls=((7, 1),),
                                             enemies=(("Скелет-1", (12, 3)),)), reach))
split = client_big.scene_split
cv2 = client_big.battle_canvas
left_col = client_big.action.master
big.update_idletasks()
big.update()
check("в сплиттере две панели: карта и текст", len(split.panes()) == 2,
      len(split.panes()))
check("карта заняла всю ширину колонки",
      cv2.winfo_width() >= left_col.winfo_width() * 0.93,
      (cv2.winfo_width(), left_col.winfo_width()))
check("панель боя по умолчанию ниже прежней на треть",
      cv2.winfo_height() <= MAP_DEFAULT_HEIGHT + 6, cv2.winfo_height())
# Ползунок: сдвигаем саш вниз — верхняя панель (карта) растёт.
canvas_h_before = cv2.winfo_height()
sash_x, sash_y = split.sash_coord(0)
split.sash_place(0, sash_x, sash_y + 120)
big.update()
check("саш двинулся: панель карты выросла",
      cv2.winfo_height() >= canvas_h_before + 60,
      (canvas_h_before, cv2.winfo_height()))
check("после сдвига саша ввод всё ещё виден",
      bottom_visible(client_big.action, big))
# Колесо прокручивает поле вниз; поле выше панели — скроллить есть куда.
map_px_h = battle_field()["height"] * client_big._battle_cell
if map_px_h > cv2.winfo_height():
    before_y = cv2.yview()[0]
    cv2.event_generate("<MouseWheel>", delta=-240)
    big.update()
    check("колесо прокручивает поле вниз", cv2.yview()[0] > before_y,
          (before_y, cv2.yview()[0]))
else:
    check("колесо прокручивает поле вниз", False,
          f"поле {map_px_h}px не выше панели {cv2.winfo_height()}px")
    before_y = 0
# Регресс клика после прокрутки: координаты обязаны браться через canvasx/canvasy.
# Хелперы commands()/clear() смотрят в сокет ГЛАВНОГО клиента, а тут свой сокет.
cv2.yview_moveto(0)
big.update()
big_sock_lines = client_big.sock.lines
big_sock_lines.clear()
cell2 = client_big._battle_cell
probe = type("E", (), {"x": cell2 * 3 + cell2 // 2,
                       "y": cell2 * 3 + cell2 // 2})()
client_big._on_canvas_click(probe)
sent_big = [json.loads(line)["command"] for line in big_sock_lines if line.strip()]
check("клик после сброса прокрутки попадает в ту же клетку [3,3]",
      sent_big == ["/battle move Лич 3 3"], sent_big)
small.destroy()
big.destroy()
small.destroy()

print("\n=== G. журнал диагностики")
check("файл журнала создан", bool(LOG_PATH) and os.path.exists(LOG_PATH), LOG_PATH)
text = log_text()
check("в журнале есть снимок карты", "карта 18x12" in text)
check("снимок считает врагов", "врагов 2" in text, [l for l in text.splitlines()
                                                    if "карта 18x12" in l][:1])
check("перемещение записано", "перемещение Лич" in text)
diag.error("тестовая запись об ошибке")
check("уровень ERROR пишется", "тестовая запись об ошибке" in log_text())
try:
    raise ValueError("нарочно")
except ValueError:
    diag.exception("проверке трассировки")
check("трассировка попадает в журнал целиком",
      "ValueError: нарочно" in log_text() and "проверке трассировки" in log_text())
check("журнал не роняет игру при недоступном пути",
      diag.write("после закрытия") is None)

print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("этап 18b: карта в клиенте и журнал в порядке")
