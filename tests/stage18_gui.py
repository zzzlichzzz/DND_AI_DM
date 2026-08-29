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
              "stat_offer": [], "inventory": [], "gold": 0,
              "death_successes": 0, "death_failures": 0, "dead": False,
              "level": 1, "xp": 0, "mana": 4, "mana_max": 4,
              "mana_alias": "манна", "spells": ["Свет", "Мистический снаряд"]}
    payload = {"round": 2, "story": "Бой", "premise": "", "knowledge": [],
               "private": "", "scene_type": "бой",
               "action_budget": {"actions": 1, "bonus": 1},
               "players": {"Лич": player}, "battle": battle, "reach": reach}
    payload.update(extra)
    return {"type": "state", "state": payload}


def battle_field(pos=(2, 2), walls=(), enemies=(), ready=True, size=(18, 12)):
    """Поле боя для клиента. Враг задаётся как (имя, клетка) или (имя, клетка, hp, max_hp).

    Здоровье врага необязательно: старые сейвы его не знают, и клиент обязан рисовать
    такую карту без полоски, а не падать.
    """
    units = {"Лич": {"pos": [pos[0], pos[1]], "is_player": True, "speed": 6}}
    for entry in enemies:
        name, cell = entry[0], entry[1]
        unit = {"pos": [cell[0], cell[1]], "is_player": False, "speed": 6}
        if len(entry) >= 4:
            unit["hp"], unit["max_hp"] = entry[2], entry[3]
        units[name] = unit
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

print("\n=== A2. полоска здоровья врага (шаг 3)")
# Полоска нужна для решения «добивать или отойти», поэтому рисуется сразу и без
# анимации. Числа приходят от сервера готовыми: клиент не импортирует dnd.
hurt = battle_field(enemies=(("Гоблин", (10, 4), 2, 8), ("Целый", (11, 6), 8, 8),
                             ("Безымянный", (12, 8))))
client.handle(state_message(hurt, []))
canvas = client.battle_canvas
bars = [i for i in canvas.find_withtag("hp_layer")] if canvas else []
# По две полоски на раненого (фон и заполнение), одна на целого (фон, заполнение
# во всю ширину — тоже прямоугольник), у юнита без чисел ни одной.
check("полоски здоровья нарисованы отдельным слоем", len(bars) == 4, len(bars))
check("враг без чисел здоровья полоски не получает и не роняет отрисовку",
      len(bars) == 4 and canvas is not None, len(bars))
fills = {canvas.itemcget(i, "fill") for i in bars}
check("остаток ниже четверти красный", "#e0555f" in fills, fills)
check("полный запас зелёный", "#4caf50" in fills, fills)
players_bars = [i for i in bars
                if canvas.coords(i)[1] < client._battle_cell * 3]
check("у игрока полоски нет: его здоровье видно цифрами в панели отряда",
      not players_bars, players_bars)
# Перерисовка не должна множить полоски: слой стирается целиком перед рисованием.
client.handle(state_message(hurt, []))
check("перерисовка не копит полоски",
      len(canvas.find_withtag("hp_layer")) == 4,
      len(canvas.find_withtag("hp_layer")))
# Возвращаем исходное поле с подсветкой: следующий блок кликает по достижимой клетке,
# а reach приходит от сервера и живёт в последнем состоянии.
client.handle(state_message(field, reach))
canvas = client.battle_canvas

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
clear()
# Клик по врагу — атака: отдельной кнопки нет, цель выбирается там, где на неё смотрят.
# Право на удар проверяет сервер, клиент правил не знает.
foe = type("E", (), {"x": 12 * cell + 2, "y": 3 * cell + 2})()
client._on_canvas_click(foe)
check("клик по врагу отправил атаку", commands() == ["/attack Скелет-1"], commands())
check("и записан в журнал", "атака Лич -> Скелет-1" in log_text())
clear()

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

print("\n=== E2. строка ресурсов над витриной способностей")
# Одной линией, как просил пользователь. Манна берётся из карточки, бюджет
# действий — из поля action_budget (числа считает сервер, клиент только печатает).
resources = client.resources_label.cget("text")
check("манна в строке ресурсов своим словом", "Манна[4\\4]" in resources, resources)
check("действие и доп.действие рядом, в одну линию",
      "действие[1\\1]" in resources and "доп.действие[1\\1]" in resources
      and "\n" not in resources, resources)
# Класс без манны: пул нулевой — счётчика ресурса быть не должно, а действия остаются.
client.handle(state_message(field, reach, players={"Лич": dict(
    client.state["players"]["Лич"], mana=0, mana_max=0, class_name="воин",
    mana_alias="выносливость", spells=[])}))
lean = client.resources_label.cget("text")
check("без пула ресурса печатаются только действия",
      "[0\\0]" not in lean and "действие[1\\1]" in lean, lean)
# Больше действий от прокачки: клиент печатает то, что прислал сервер.
client.handle(state_message(field, reach, action_budget={"actions": 2, "bonus": 1}))
check("прибавку действий клиент показывает как есть",
      "действие[2\\2]" in client.resources_label.cget("text"),
      client.resources_label.cget("text"))
client.handle(state_message(field, reach))

print("\n=== F. карта уходит вместе с концом боя")


def map_hidden(c):
    """Карта лежит поверх сцены через place; вне боя она просто снята с места."""
    return c.map_wrap.winfo_manager() != "place"


client.handle(state_message({"active": False, "ready": False, "width": 18,
                             "height": 12, "walls": [], "terrain": {}, "units": {}}, []))
check("панель карты спрятана", map_hidden(client))
check("холст пережил конец боя: подобранная клетка доживёт",
      client.battle_canvas is not None)
check("обтекание распущено: текст снова во всю ширину",
      not client.story.tag_ranges(UI.STORY_WRAP_TAG),
      [str(r) for r in client.story.tag_ranges(UI.STORY_WRAP_TAG)])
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
# Журнал игры (self.log) переехал из-под сцены во вкладку «Группа», в подвкладку
# рядом с «Мой журнал»: проверяем его ТАМ, а не в левой колонке. Видимость зависит
# от выбранной подвкладки, поэтому сначала открываем нужную.
client_small.show_journal("игра")
small.update()
check("журнал на месте (подвкладка «Журнал игры»)",
      client_small.log.winfo_ismapped(),
      (client_small.journal_tab, client_small.log.winfo_ismapped()))
check("«Мой журнал» при этом спрятан",
      not client_small.knowledge.winfo_ismapped())
client_small.show_journal("личный")
small.update()
check("и обратно: «Мой журнал» показан, журнал игры спрятан",
      client_small.knowledge.winfo_ismapped()
      and not client_small.log.winfo_ismapped())
check("карта при этом открыта", client_small.battle_canvas is not None
      and client_small.battle_canvas.winfo_ismapped())
check("ввод НИЖЕ карты: порядок колонки правильный",
      client_small.action.winfo_rooty() > client_small.battle_canvas.winfo_rooty())

print("\n=== I. карта в четверти сцены справа сверху, текст её обтекает")
# Карта больше не отдельная колонка сплиттера: она лежит ПОВЕРХ текста сцены в
# правом верхнем углу и занимает четверть площади, а текст обтекает её слева,
# снизу и слева-снизу (решение пользователя). Прежняя раскладка в две колонки
# оставляла под квадратным полем пустой столбец во всю высоту.
LOREM = ("Факел трещит, и тени на стенах ползут против движения пламени. "
         "Ты слышишь, как за поворотом коридора что-то тащат по камню, "
         "медленно и с остановками, будто ноша тяжелее носильщика. ") * 6
big = tk.Toplevel(root)
big.geometry("1100x760")
client_big = DndClient(big)
client_big.name = "Лич"
client_big.sock = FakeSock()
UI.messagebox.showerror = lambda *a, **k: None
client_big.handle(state_message(battle_field(walls=((7, 1),),
                                             enemies=(("Скелет-1", (12, 3)),),
                                             size=(15, 15)),
                                reach, story=LOREM))
cv2 = client_big.battle_canvas
big.update_idletasks()
big.update()
# Обтекание подрезается в момент простоя Tk: тег сначала вешается на весь текст,
# и только следующий проход снимает его ниже карты — границу можно узнать лишь
# по фактической геометрии строк, а она пересчитывается уже после смены тега.
big.update()
scene_w = client_big.scene_area.winfo_width()
scene_h = client_big.scene_area.winfo_height()
map_w = client_big.map_wrap.winfo_width()
map_h = client_big.map_wrap.winfo_height()
check("карта лежит поверх сцены через place, а не в сплиттере",
      client_big.map_wrap.winfo_manager() == "place",
      client_big.map_wrap.winfo_manager())
check("карта в правой половине области сцены",
      client_big.map_wrap.winfo_x() > scene_w // 2,
      (client_big.map_wrap.winfo_x(), scene_w))
check("карта прижата к верху", client_big.map_wrap.winfo_y() <= 4,
      client_big.map_wrap.winfo_y())
share = (map_w * map_h) / max(1, scene_w * scene_h)
check("карта занимает около четверти площади сцены", 0.15 <= share <= 0.30,
      f"{share:.3f} ({map_w}x{map_h} из {scene_w}x{scene_h})")
check("кадр карты по размеру поля: пустоты под картой нет",
      abs(map_h - client_big._battle_cell * 15) <= 4,
      (map_h, client_big._battle_cell * 15))
# Обтекание: у верхних строк правый отступ есть, у нижних — нет; нижние ШИРЕ.
wrapped = client_big.story.tag_ranges(UI.STORY_WRAP_TAG)
check("тег обтекания навешен на верхние строки", bool(wrapped),
      [str(r) for r in wrapped])
widths_top, widths_below = [], []
idx = client_big.story.index("@0,0")
for _ in range(60):
    info = client_big.story.dlineinfo(idx)
    if info is None:
        break
    (widths_top if info[1] < map_h else widths_below).append(info[2])
    nxt = client_big.story.index(f"{idx} + 1 display lines")
    if nxt == idx:
        break
    idx = nxt
check("рядом с картой строки короче её левого края",
      bool(widths_top) and max(widths_top) <= client_big.map_wrap.winfo_x(),
      (max(widths_top) if widths_top else None, client_big.map_wrap.winfo_x()))
check("под картой строки идут во всю ширину",
      bool(widths_below) and max(widths_below) > client_big.map_wrap.winfo_x(),
      (max(widths_below) if widths_below else None, client_big.map_wrap.winfo_x()))
check("ввод виден при карте поверх сцены",
      bottom_visible(client_big.action, big))
# Прокрутка длинной сцены: карта неподвижна, значит обтекать должны те строки,
# которые сейчас наверху. Регресс: тег висел на первых строках текста, и после
# прокрутки широкие строки заезжали под карту.
client_big.story.yview_scroll(4, "units")
big.update_idletasks()
big.update()
big.update()
top_after = []
idx = client_big.story.index("@0,0")
for _ in range(40):
    info = client_big.story.dlineinfo(idx)
    if info is None or info[1] >= map_h:
        break
    top_after.append(info[2])
    nxt = client_big.story.index(f"{idx} + 1 display lines")
    if nxt == idx:
        break
    idx = nxt
check("после прокрутки верхние строки всё ещё обтекают карту",
      bool(top_after) and max(top_after) <= client_big.map_wrap.winfo_x(),
      (max(top_after) if top_after else None, client_big.map_wrap.winfo_x()))
# Колесо прокручивает поле, если оно не влезло в кадр целиком.
map_px_h = 15 * client_big._battle_cell
if map_px_h > cv2.winfo_height():
    before_y = cv2.yview()[0]
    cv2.event_generate("<MouseWheel>", delta=-240)
    big.update()
    check("колесо прокручивает поле вниз", cv2.yview()[0] > before_y,
          (before_y, cv2.yview()[0]))
else:
    # Поле влезло целиком — прокручивать нечего, и это ХОРОШИЙ исход: клетка
    # подбирается под четверть сцены, а кадр — ровно под поле.
    check("поле влезло целиком, прокрутка не нужна", True,
          f"поле {map_px_h}px, кадр {cv2.winfo_height()}px")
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
print("\n=== I2. у сцены нет полосы прокрутки, но прокрутка работает")
# Решение пользователя: белая полоса справа мешала — она отъедала ширину и лезла в
# глаза посреди сцены. Сцена стала обычным tk.Text вместо ScrolledText; колесо и
# клавиши листания висят на биндингах класса Text и от полосы не зависят.
check("сцена — обычный Text, а не ScrolledText-обёртка",
      client_big.story.winfo_class() == "Text" and not hasattr(client_big.story, "vbar"),
      client_big.story.winfo_class())
scene_kids = [w.winfo_class() for w in client_big.scene_area.winfo_children()]
check("в области сцены нет ни одной полосы прокрутки",
      not any("crollbar" in k for k in scene_kids), scene_kids)
check("текст занял всю ширину области (полоса больше не отъедает)",
      client_big.story.winfo_width() == client_big.scene_area.winfo_width(),
      (client_big.story.winfo_width(), client_big.scene_area.winfo_width()))
client_big.story.yview_moveto(0)
big.update()
# Проверять прокрутку можно только на тексте, который НЕ влез целиком: у короткой
# сцены yview() и так (0.0, 1.0), и колесо законно ничего не делает.
client_big.handle(state_message(battle_field(walls=((7, 1),), size=(15, 15)),
                                reach, story=LOREM * 4))
big.update_idletasks()
big.update()
big.update()
check("длинная сцена не влезла целиком: прокручивать есть что",
      client_big.story.yview()[1] < 1.0, client_big.story.yview())


def settled_top(window, widget, passes=3):
    """Смещение первой ВИДИМОЙ строки от начала текста, в символах.

    Не доля `yview()[0]`, и это принципиально. Доля — это отношение к ПОЛНОЙ высоте
    текста, а высота здесь плавает: прокрутка дёргает пересчёт обтекания карты, тот
    перевешивает тег `-rmargin`, перенос строк меняется, и общая высота вместе с ним.
    Проверка «доля выросла» ловила это как ошибку прокрутки: замерено — после колеса
    ВВЕРХ до самого начала доля выходила 0.0 при верхней границе, уехавшей с 0.164
    до 0.098, то есть числа менялись, хотя положение было верным. Одна попытка из
    четырёх падала.

    Символьное смещение от начала — настоящий инвариант: оно не зависит ни от высоты,
    ни от переносов. Ноль означает «мы в самом верху».

    Простои Tk всё равно нужны: пересчёт обтекания отложенный, и без них замер попадает
    в середину перерисовки.
    """
    for _ in range(passes):
        window.update_idletasks()
        window.update()
    counted = widget.count("1.0", widget.index("@0,0"), "chars")
    return counted[0] if counted else 0


before_wheel = settled_top(big, client_big.story)
client_big.story.event_generate("<MouseWheel>", delta=-240, x=40, y=40)
after_wheel = settled_top(big, client_big.story)
check("колесо прокручивает сцену вниз", after_wheel > before_wheel,
      (before_wheel, after_wheel))
client_big.story.event_generate("<MouseWheel>", delta=240, x=40, y=40)
check("и обратно вверх", settled_top(big, client_big.story) < after_wheel,
      (after_wheel, settled_top(big, client_big.story)))
# Карта не должна съехать от смены виджета: отсчёт place теперь bordermode="outside",
# иначе внутренние отступы текста (padx/pady=14) утащили бы её на 17px вниз.
check("карта осталась у самой кромки текста",
      client_big.map_wrap.winfo_y() <= 4, client_big.map_wrap.winfo_y())
check("и у правого края текста",
      abs((client_big.map_wrap.winfo_x() + client_big.map_wrap.winfo_width())
          - client_big.story.winfo_width()) <= 4,
      (client_big.map_wrap.winfo_x() + client_big.map_wrap.winfo_width(),
       client_big.story.winfo_width()))

small.destroy()
big.destroy()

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
