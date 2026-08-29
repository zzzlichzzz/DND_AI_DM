"""Этап 22 в живом клиенте tkinter: вкладка «Инвентарь», меню предмета, приватность.

Проверяется на настоящих виджетах, а не на подделке, потому что весь смысл этих правок —
в поведении мыши: клик по квадрату предмета открывает МЕНЮ, пункт «Использовать» шлёт
/use, «Передать» раскрывается списком товарищей и гаснет после первой передачи за раунд,
а метательная склянка вместо применения включает тот же прицел, что у Огненного шара.
Подделка виджетов проверила бы только то, что я её правильно подделал.

Правила при этом остаются на сервере: клиент рисует то, что пришло полем inventory,
и не решает ни дальность броска, ни законность цели, ни хватит ли действия.
"""
import json
import os
import sys
import tempfile
import tkinter as tk

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
os.environ["DND_CLIENT_SETTINGS"] = os.path.join(
    tempfile.mkdtemp(prefix="dnd_stage22_gui_"), "client.json")
os.environ["DND_LOG_DIR"] = tempfile.mkdtemp(prefix="dnd_log22_")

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


# Разложенная сумка ровно в том виде, в каком её присылает сервер (протокол 20):
# каталог, описания и дальность знает только он.
BAG = [
    {"name": "зелье лечения", "uses": 2, "kind": "heal",
     "description": "Рубиновая склянка; глоток затягивает раны (2d4+2).",
     "target": "себя", "range": 0, "throwable": False},
    {"name": "верёвка", "uses": None, "kind": "tool",
     "description": "Пеньковая верёвка пятнадцати метров, с крюком на конце.",
     "target": "себя", "range": 0, "throwable": False},
    {"name": "алхимический огонь", "uses": 1, "kind": "throw",
     "description": "Липкая смесь вспыхивает от воздуха: склянка бьётся и жжёт.",
     "target": "существо", "range": 4, "throwable": True},
]


def field(**kw):
    battle = {"active": True, "ready": True, "width": 15, "height": 15,
              "walls": [], "terrain": {},
              "units": {"Лич": {"pos": [3, 7], "speed": 6, "is_player": True},
                        "Гоблин": {"pos": [5, 7], "speed": 6, "is_player": False,
                                   "hp": 7, "max_hp": 7},
                        "Бор": {"pos": [4, 7], "speed": 6, "is_player": True}}}
    battle.update(kw)
    return battle


def state_message(bag=None, passed="", battle=None):
    player = {"hp": 20, "max_hp": 20, "eff_max_hp": 20, "ac": 12,
              "description": "гном", "traits": "", "skills": "взлом", "conditions": [],
              "mood": "", "class_name": "воин", "main_stats": [],
              "stats": {"СИЛ": 16, "ЛОВ": 12, "ТЕЛ": 14, "ИНТ": 10, "МДР": 10, "ХАР": 10},
              "stat_offer": [], "inventory": [], "gold": 0,
              "death_successes": 0, "death_failures": 0, "dead": False,
              "level": 3, "xp": 0, "mana": 0, "mana_max": 0,
              "mana_alias": "выносливость", "spells": []}
    return {"type": "state", "state": {
        "round": 3, "story": "Бой идёт", "premise": "", "knowledge": [],
        "private": "", "scene_type": "бой",
        "players": {"Лич": player, "Бор": dict(player, description="эльф")},
        "battle": battle if battle is not None else field(),
        "reach": [[3, 6], [3, 8], [2, 7]],
        "spellbook": [],
        "inventory": BAG if bag is None else bag,
        "passed": passed,
        "action_budget": {"actions": 1, "bonus": 1, "used": 0, "what": "",
                          "reaction_used": 0, "move_left": 6, "disengaged": False},
    }}


root = tk.Tk()
# Окно НЕ скрываем (в отличие от stage18_gui): здесь проверяются настоящие клики мышью
# через event_generate, а Tk не доставляет события неотображённым виджетам.
root.geometry("1200x800")
client = DndClient(root)
client.name = "Лич"
sock = FakeSock()
client.sock = sock
UI.messagebox.showerror = lambda *a, **k: None


def commands():
    return [json.loads(line)["command"] for line in sock.lines if line.strip()]


def clear():
    sock.lines.clear()


def squares():
    """Квадраты предметов: ярлыки с одной заглавной буквой внутри витрины."""
    found = []

    def walk(widget):
        for kid in widget.winfo_children():
            if isinstance(kid, tk.Label) and len(kid.cget("text")) == 1:
                found.append(kid)
            walk(kid)

    walk(client.inventory_body)
    return found


def square_of(name):
    """Квадрат предмета по первой букве названия."""
    letter = name[:1].upper()
    for label in squares():
        if label.cget("text") == letter:
            return label
    return None


def labels_of(widget):
    found = []

    def walk(node):
        for kid in node.winfo_children():
            if isinstance(kid, tk.Label):
                found.append(kid.cget("text"))
            walk(kid)

    walk(widget)
    return found


# Меню Tk модально: tk_popup ждёт выбора и в тесте повис бы. Подменяем показ на запись,
# а сами пункты вызываем напрямую — проверяется СОДЕРЖИМОЕ меню и его команды, а показ
# отдельным делом проверяется тем, что метод вообще позвался.
popups = []
tk.Menu.tk_popup = lambda self, x, y, entry="": popups.append((self, x, y))

client.handle(state_message())
client.show_tab("инвентарь")
root.update()

print("=== A. вкладка «Инвентарь» больше не заглушка")
texts = labels_of(client.tabs["инвентарь"])
check("слова про «раздел в работе» больше нет",
      not any("в работе" in text for text in texts), texts)
check("заголовок вкладки на месте", any(text == "Инвентарь" for text in texts), texts)
check("строка заполненности посчитана слотами",
      client.inventory_label.cget("text") == "Занято слотов: 3 из 20",
      client.inventory_label.cget("text"))
check("кнопка вкладки есть в панели", "инвентарь" in client.tab_buttons)

print("\n=== B. квадраты предметов нарисованы")
potion = square_of("зелье лечения")
rope = square_of("верёвка")
fire = square_of("алхимический огонь")
check("три квадрата на три предмета", len(squares()) == 3,
      [s.cget("text") for s in squares()])
check("квадраты опознаются по названию",
      potion is not None and rope is not None and fire is not None,
      [s.cget("text") for s in squares()])

print("\n=== C. живой клик по квадрату открывает меню")
popups.clear()
clear()
potion.event_generate("<Button-1>", x=4, y=4)
root.update()
check("меню показано", len(popups) == 1, popups)
check("сам клик команду НЕ отправляет: сначала выбор", commands() == [], commands())
menu = popups[-1][0]
entries = [menu.entrycget(index, "label") for index in range(menu.index("end") + 1)
           if menu.type(index) != "separator"]
check("в меню есть пункт применения, передача и выброс",
      any("Выпить" in text for text in entries)
      and any("Передать" in text for text in entries)
      and "Выбросить" in entries, entries)
# Подпись пункта зависит от вида предмета: игрок должен видеть, что произойдёт, ДО клика.
check("зелье предлагают именно выпить", entries[0] == "Выпить", entries)

print("\n=== D. пункты меню отправляют команды сервера")
clear()
menu.invoke(0)
check("«Выпить» шлёт /use", commands() == ["/use зелье лечения"], commands())
clear()
menu.invoke(menu.index("end"))
check("«Выбросить» шлёт /drop", commands() == ["/drop зелье лечения"], commands())

print("\n=== E. передача: список товарищей, себя в нём нет")
popups.clear()
rope.event_generate("<Button-1>", x=4, y=4)
root.update()
menu = popups[-1][0]
share_index = next(index for index in range(menu.index("end") + 1)
                   if menu.type(index) == "cascade")
share = menu.nametowidget(menu.entrycget(share_index, "menu"))
mates = [share.entrycget(index, "label") for index in range(share.index("end") + 1)]
check("в списке передачи есть товарищ", "Бор" in mates, mates)
check("а себя в списке нет", "Лич" not in mates, mates)
clear()
share.invoke(0)
check("выбор товарища шлёт /pass ИМЯ ПРЕДМЕТ",
      commands() == ["/pass Бор верёвка"], commands())
check("верёвке предлагают «Использовать», а не «Выпить»",
      menu.entrycget(0, "label") == "Использовать", menu.entrycget(0, "label"))

print("\n=== F. после передачи за раунд пункт гаснет")
client.handle(state_message(passed="верёвка"))
root.update()
popups.clear()
square_of("верёвка").event_generate("<Button-1>", x=4, y=4)
root.update()
menu = popups[-1][0]
share_index = next(index for index in range(menu.index("end") + 1)
                   if menu.type(index) == "cascade")
check("пункт передачи выключен", menu.entrycget(share_index, "state") == "disabled",
      menu.entrycget(share_index, "state"))
check("и сказано, что уже передавал",
      "верёвка" in menu.entrycget(share_index, "label"),
      menu.entrycget(share_index, "label"))
client.handle(state_message())
root.update()

print("\n=== G. метательное включает прицел, а не применяется на месте")
popups.clear()
clear()
square_of("алхимический огонь").event_generate("<Button-1>", x=4, y=4)
root.update()
menu = popups[-1][0]
check("подпись пункта говорит о выборе цели",
      "Метнуть" in menu.entrycget(0, "label")
      and "цель" in menu.entrycget(0, "label"), menu.entrycget(0, "label"))
menu.invoke(0)
check("прицел включён на предмете",
      (client.aiming or {}).get("name") == "алхимический огонь", client.aiming)
check("команда пока НЕ ушла: ждём клик по карте", commands() == [], commands())
check("в прицеле запомнена команда /use, а не /cast",
      (client.aiming or {}).get("command") == "/use", client.aiming)

print("\n=== H. клик по карте бросает склянку тем же прицелом, что заклинание")
clear()
cell = getattr(client, "_battle_cell", 16)
client.battle_canvas.event_generate("<Button-1>",
                                    x=int(5 * cell + cell / 2),
                                    y=int(7 * cell + cell / 2))
root.update()
check("клик по врагу отправил /use с целью",
      commands() == ["/use алхимический огонь Гоблин"], commands())
check("прицел снят после броска", client.aiming is None, client.aiming)

print("\n=== I. пустая сумка объясняет себя, а не молчит")
client.handle(state_message(bag=[]))
root.update()
texts = labels_of(client.inventory_body)
check("пустая витрина объясняет, откуда берутся вещи",
      any("Сумка пуста" in text for text in texts), texts)
check("строка заполненности тоже сказала про пустоту",
      client.inventory_label.cget("text") == "Сумка пуста",
      client.inventory_label.cget("text"))
check("квадратов не осталось", squares() == [], squares())

print("\n=== J. мусор от сервера окно не роняет")
for junk in (None, "строка", 42, [None, 42, {}, {"name": ""}],
             [{"name": "нечто", "uses": "много", "kind": "неизвестный вид"}]):
    client.handle(state_message(bag=junk))
    root.update()
check("клиент жив после мусора", client.inventory_body.winfo_exists() == 1)
check("предмет с чужим видом всё равно нарисован",
      len(squares()) == 1, [s.cget("text") for s in squares()])
popups.clear()
squares()[0].event_generate("<Button-1>", x=4, y=4)
root.update()
check("и его меню открывается с безопасной подписью",
      popups and popups[-1][0].entrycget(0, "label") == "Использовать",
      popups[-1][0].entrycget(0, "label") if popups else None)

print("\n=== K. сумка соседа не показывается нигде")
client.handle(state_message())
root.update()
card_texts = labels_of(client.players)
check("в карточках игроков нет строки «при себе»",
      not any("при себе" in text for text in card_texts), card_texts)
check("и названий предметов там тоже нет",
      not any("верёвка" in text or "зелье" in text for text in card_texts), card_texts)
check("SHEET_ORDER клиента сумку не упоминает",
      "inventory" not in dict(UI.SHEET_ORDER), UI.SHEET_ORDER)
check("копии рендера сумки в клиенте больше нет",
      not hasattr(UI, "inventory_line") and not hasattr(UI, "gear_line"))

print("\n=== L. версия протокола совпадает с серверной")
from dnd.server import PROTO_VERSION  # noqa: E402
check("клиент и сервер говорят на одном протоколе",
      UI.CLIENT_PROTO == PROTO_VERSION, (UI.CLIENT_PROTO, PROTO_VERSION))
check("номер поднят до 20: схема сумки изменилась", PROTO_VERSION >= 20, PROTO_VERSION)

root.destroy()

print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("этап 22 (клиент): витрина инвентаря, меню предмета и приватность работают")
