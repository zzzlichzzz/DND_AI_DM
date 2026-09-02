"""Этап 30 в живом клиенте tkinter: витрина с портретом, два ряда и прокрутка колесом.

На настоящих виджетах, а не на подделке, потому что вся правка — про поведение мыши и
геометрию: сколько рядов вырастает, где стоит портрет, куда листает колесо и сбрасывается
ли прокрутка при смене лавки. Подделка виджетов проверила бы только то, что я её правильно
подделал (тот же довод, что в stage21_gui, stage22_gui и stage29_gui).

ОКНО НАРОЧНО УЗКОЕ (640). Первая редакция этого набора крутила колесо в окне 1200 px, где
все десять столбцов влезают сразу: xview честно отвечал (0.0, 1.0), прокручивать было
нечего, и набор мерил размер окна вместо кода. Правило записано в DESIGN.
"""
import json
import os
import sys
import tempfile
import tkinter as tk

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
os.environ["DND_CLIENT_SETTINGS"] = os.path.join(
    tempfile.mkdtemp(prefix="dnd_stage30_gui_"), "client.json")
os.environ["DND_LOG_DIR"] = tempfile.mkdtemp(prefix="dnd_log30_")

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


def goods(count, prefix="товар"):
    """Полка ровно в том виде, в каком её присылает сервер: цены и доступность посчитаны."""
    return [{"name": f"{prefix} {index}", "count": 1, "price": 100 * (index + 1),
             "price_text": f"{index + 1} зм", "affordable": index % 2 == 0,
             "kind": "tool", "description": f"описание {index}"}
            for index in range(count)]


def shop(count, trader="Борин", trade="кузнец", city="Камнелом", place="кузня"):
    return {"trader": trader, "trade": trade, "city": city, "place": place,
            "persona": "", "purse": "58 зм", "goods": goods(count), "sell": []}


def state_message(scene_type="торговля", battle_active=False):
    player = {"hp": 20, "max_hp": 20, "eff_max_hp": 20, "ac": 12, "description": "гном",
              "traits": "", "skills": "", "conditions": [], "mood": "", "class_name": "воин",
              "main_stats": [], "stats": {}, "stat_offer": [], "inventory": [], "gold": 5800,
              "purse": "58 зм", "death_successes": 0, "death_failures": 0, "dead": False,
              "level": 3, "xp": 0, "mana": 0, "mana_max": 0, "mana_alias": "выносливость",
              "spells": []}
    return {"type": "state", "state": {
        "round": 4, "story": "Отряд у прилавка", "premise": "", "knowledge": [],
        "private": "", "scene_type": scene_type,
        "players": {"Лич": player},
        "battle": {"active": battle_active, "ready": battle_active, "width": 15,
                   "height": 15, "walls": [], "terrain": {}, "units": {}},
        "reach": [], "spellbook": [], "attacks": [], "inventory": [], "passed": "",
        "action_budget": {"actions": 1, "bonus": 1, "used": 0, "what": "",
                          "reaction_used": 0, "move_left": None, "disengaged": False},
        "shop": {},
    }}


root = tk.Tk()
# Окно НЕ скрываем: Tk не доставляет события мыши неотображённым виджетам, а здесь
# проверяются настоящие клики и колесо.
root.geometry("640x760")
client = DndClient(root)
client.name = "Лич"
sock = FakeSock()
client.sock = sock
UI.messagebox.showerror = lambda *a, **k: None
client.handle(state_message())
root.update()


def commands():
    return [json.loads(line)["command"] for line in sock.lines if line.strip()]


def cells():
    """Квадраты товаров: кадры фиксированного размера SHOP_CELL внутри тела витрины."""
    found = []

    def walk(widget):
        for kid in widget.winfo_children():
            if isinstance(kid, tk.Frame) and kid.cget("width") == UI.SHOP_CELL \
                    and kid.cget("height") == UI.SHOP_CELL:
                found.append(kid)
            walk(kid)

    walk(client.shop_body)
    return found


def grid_shape():
    """(рядов, столбцов) по фактическому размещению квадратов в сетке."""
    rows, columns = set(), set()
    for cell in cells():
        holder = cell.master
        info = holder.grid_info()
        if info:
            rows.add(int(info["row"]))
            columns.add(int(info["column"]))
    return len(rows), len(columns)


def face_labels():
    return [kid.cget("text") for kid in _all_labels(client.shop_face)]


def _all_labels(widget):
    found = []

    def walk(node):
        for kid in node.winfo_children():
            if isinstance(kid, tk.Label):
                found.append(kid)
            walk(kid)

    walk(widget)
    return found


def body_labels():
    return [label.cget("text") for label in _all_labels(client.shop_body)]


print("=== A. портрет стоит слева от полок")
client.render_shop(shop(12))
root.update()
check("витрина показана", client._shop_shown is True)
check("кадр портрета шириной SHOP_FACE_W",
      client.shop_face.cget("width") == UI.SHOP_FACE_W, client.shop_face.cget("width"))
check("портрет упакован слева",
      client.shop_face.pack_info().get("side") == "left",
      client.shop_face.pack_info().get("side"))
check("полки упакованы правее портрета",
      client.shop_canvas.pack_info().get("side") == "left"
      and client.shop_face.winfo_x() < client.shop_canvas.winfo_x(),
      (client.shop_face.winfo_x(), client.shop_canvas.winfo_x()))
# Заглушка, а не пустой отступ: пустота слева читалась бы как сбой раскладки.
check("в кадре инициал лавочника", "Б" in face_labels(), face_labels())
check("и ремесло подписью", "кузнец" in face_labels(), face_labels())
check("имя и ремесло есть и в шапке",
      "Борин" in client.shop_head.cget("text")
      and "кузнец" in client.shop_head.cget("text"), client.shop_head.cget("text"))
check("кошелёк в шапке", "58 зм" in client.shop_head.cget("text"),
      client.shop_head.cget("text"))


print("\n=== B. двенадцать товаров городка ложатся в два ряда по шесть")
check("квадратов ровно двенадцать", len(cells()) == 12, len(cells()))
check("два ряда, шесть столбцов", grid_shape() == (2, 6), grid_shape())
# Заполнение по СТОЛБЦАМ: глаз идёт по горизонтали, поэтому первый ряд заполняется целиком.
first_row = [cell for cell in cells() if int(cell.master.grid_info()["row"]) == 0]
check("верхний ряд заполнен целиком", len(first_row) == 6, len(first_row))


print("\n=== C. двадцать товаров города НЕ выращивают третий ряд")
client.render_shop(shop(20))
root.update()
check("квадратов двадцать", len(cells()) == 20, len(cells()))
check("рядов по-прежнему два, столбцов десять", grid_shape() == (2, 10), grid_shape())
check("высота полосы не выросла вместе с товаром",
      client.shop_wrap.cget("height")
      <= 30 + UI.SHOP_ROWS * (UI.SHOP_CELL + UI.SHOP_PRICE_H + UI.SHOP_GAP) + 12,
      client.shop_wrap.cget("height"))


print("\n=== D. колесо листает полку вбок")
root.update()
before = client.shop_canvas.xview()
check("прокручивать есть что: полка шире окна", before[1] < 1.0, before)
client.shop_canvas.event_generate("<MouseWheel>", delta=-120, x=200, y=40)
root.update()
after = client.shop_canvas.xview()
check("колесо вниз листает вправо", after[0] > before[0], (before, after))
client.shop_canvas.event_generate("<MouseWheel>", delta=120, x=200, y=40)
root.update()
back = client.shop_canvas.xview()
check("колесо вверх возвращает влево", back[0] < after[0], (after, back))
# Linux-кнопки колеса тоже привязаны: клиент собирается и под них.
client.shop_canvas.event_generate("<Button-5>", x=200, y=40)
root.update()
check("Button-5 тоже листает", client.shop_canvas.xview()[0] > back[0],
      (back, client.shop_canvas.xview()))


print("\n=== E. смена лавки сбрасывает прокрутку")
# Иначе, долистав первую полку до конца, во второй лавке игрок увидел бы пустоту.
client.shop_canvas.event_generate("<MouseWheel>", delta=-120, x=200, y=40)
client.shop_canvas.event_generate("<MouseWheel>", delta=-120, x=200, y=40)
root.update()
check("прокрутка сдвинута перед сменой", client.shop_canvas.xview()[0] > 0.0,
      client.shop_canvas.xview())
client.render_shop(shop(20, trader="Вельд", trade="ювелир", city="Тарн"))
root.update()
check("прокрутка вернулась в начало", client.shop_canvas.xview()[0] == 0.0,
      client.shop_canvas.xview())
check("инициал сменился вместе с лавкой", "В" in face_labels(), face_labels())
check("и ремесло тоже", "ювелир" in face_labels(), face_labels())


print("\n=== F. пустая полка и снятие витрины")
client.render_shop(shop(0))
root.update()
check("сказано, что торговать нечем",
      any("торговать нечем" in text for text in body_labels()), body_labels())
check("квадратов нет вовсе", cells() == [], len(cells()))
# Портрет остаётся: лавочник на месте, просто товар кончился.
check("портрет остался на месте", "Б" in face_labels(), face_labels())
client.render_shop({})
root.update()
check("без торговца витрина снята", client._shop_shown is False)
client.render_shop(shop(12))
root.update()
check("и возвращается обратно", client._shop_shown is True and len(cells()) == 12,
      len(cells()))


print("\n=== G. бой прячет витрину даже при живом торговце")
# Драка в лавке — законная ситуация, и в ней нужны клетки, а не прайс-лист.
client.handle(state_message(scene_type="бой", battle_active=True))
client.render_shop(shop(12))
root.update()
check("в бою полки не показываются", client._shop_shown is False)
client.handle(state_message())
client.render_shop(shop(12))
root.update()
check("после боя витрина вернулась", client._shop_shown is True)


print("\n=== H. клик по товару открывает меню, ничего не отправляя")
# Клик ловит ЯРЛЫК с инициалом внутри квадрата, а не сам квадрат: событие мыши достаётся
# верхнему виджету под курсором, и ярлык занимает квадрат целиком.
sock.lines.clear()
opened = []
saved_popup = tk.Menu.tk_popup
tk.Menu.tk_popup = lambda self, x, y, entry="": opened.append(self)
try:
    target = _all_labels(cells()[0])[0]
    target.event_generate("<Button-1>", x=4, y=4)
    root.update()
finally:
    tk.Menu.tk_popup = saved_popup
check("меню открыто", len(opened) == 1, len(opened))
check("и ни одной команды не ушло до выбора", commands() == [], commands())


print("\n=== I. мусор в витрине не роняет вкладку")
for junk in ({"trader": "Борин", "goods": None},
             {"trader": "Борин", "goods": ["строка", None, {}]},
             {"trader": "Борин", "goods": [{"name": ""}]},
             {"goods": goods(3)}):
    try:
        client.render_shop(junk)
        root.update()
        check(f"мусор {str(junk)[:34]} обработан", True)
    except Exception as error:  # noqa: BLE001
        check(f"мусор {str(junk)[:34]} обработан", False, repr(error))
check("после мусора витрина рисуется заново",
      client.render_shop(shop(8)) is None and len(cells()) == 8, len(cells()))

root.destroy()
print()
if bad:
    print(f"ПРОВАЛЫ ({len(bad)}):")
    for name in bad:
        print("  - " + name)
    sys.exit(1)
print("этап 30 (клиент): витрина, портрет и прокрутка в порядке")
