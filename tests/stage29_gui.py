"""Этап 29 в живом клиенте tkinter: раздел «Атаки» и вкладка «Задания».

Проверяется на настоящих виджетах, а не на подделке, потому что весь смысл правки —
в поведении мыши: клик по квадрату атаки включает прицел, следующий клик по врагу
отправляет /attack или /punch, а лук без стрел серый и не кликается. Подделка виджетов
проверила бы только то, что я её правильно подделал.

Правила при этом остаются на сервере: формулы урона, бонус попадания, досягаемость и
готовность приезжают готовым полем attacks (протокол 24). Клиент ничего не считает —
здесь это тоже проверяется: он шлёт команду даже туда, куда сервер потом откажет.
"""
import json
import os
import sys
import tempfile
import tkinter as tk

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
os.environ["DND_CLIENT_SETTINGS"] = os.path.join(
    tempfile.mkdtemp(prefix="dnd_stage29_gui_"), "client.json")
os.environ["DND_LOG_DIR"] = tempfile.mkdtemp(prefix="dnd_log29_")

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


# Витрина атак ровно в том виде, в каком её присылает сервер (протокол 24): формулы,
# бонусы и досягаемость посчитаны там, клиент их не выводит.
SWORD = {"name": "длинный меч", "kind": "оружие", "damage": "1d10",
         "damage_kind": "рубящий", "hit": 5, "reach": 1, "ranged": False,
         "target": "существо", "command": "/attack", "nameless": True, "ready": True,
         "note": "", "grip": "двумя руками 1d10, со щитом 1d8",
         "description": "Прямой клинок с долом."}
BOW = {"name": "короткий лук", "kind": "оружие", "damage": "1d6",
       "damage_kind": "колющий", "hit": 4, "reach": 8, "ranged": True,
       "target": "существо", "command": "/attack", "nameless": True, "ready": False,
       "note": "нечем стрелять: нужны стрелы", "grip": "двуручное: щит с ним не взять",
       "description": "Гнутый лук в полтора локтя."}
FIST = {"name": "кулак", "kind": "кулак", "damage": "1d4", "damage_kind": "дробящий",
        "hit": 5, "reach": 1, "ranged": False, "target": "существо",
        "command": "/punch", "nameless": True, "ready": True, "note": "", "grip": "",
        "description": "Пустые руки: всегда при тебе, бьют на одну клетку."}
SPELLBOOK = [
    {"name": "Мистический снаряд", "circle": 1, "cost": 2, "damage": "3d4",
     "damage_kind": "силовой", "description": "три дротика", "target": "существо",
     "range": 12, "radius": 0, "friendly_fire": False},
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


def state_message(attacks=None, spellbook=None, mana=0, mana_max=0, klass="воин",
                  class_actions=None, choice_prompt=None):
    player = {"hp": 20, "max_hp": 20, "eff_max_hp": 20, "ac": 12,
              "description": "гном", "traits": "", "skills": "", "conditions": [],
              "mood": "", "class_name": klass, "main_stats": [],
              "stats": {"СИЛ": 16, "ЛОВ": 12, "ТЕЛ": 14, "ИНТ": 10, "МДР": 10, "ХАР": 10},
              "stat_offer": [], "inventory": [], "gold": 0,
              "death_successes": 0, "death_failures": 0, "dead": False,
              "level": 3, "xp": 0, "mana": mana, "mana_max": mana_max,
              "mana_alias": "выносливость", "spells": []}
    return {"type": "state", "state": {
        "round": 3, "story": "Бой идёт", "premise": "", "knowledge": [],
        "private": "", "scene_type": "бой",
        "players": {"Лич": player, "Бор": dict(player, description="эльф")},
        "battle": field(),
        "reach": [[3, 6], [3, 8], [2, 7]],
        "spellbook": [] if spellbook is None else spellbook,
        "attacks": [SWORD, FIST] if attacks is None else attacks,
        "inventory": [],
        "passed": "",
        "action_budget": {"actions": 1, "bonus": 1, "used": 0, "what": "",
                           "reaction_used": 0, "move_left": 6, "disengaged": False},
        "class_actions": [] if class_actions is None else class_actions,
        "choice_prompt": {} if choice_prompt is None else choice_prompt,
        "character_creation": {"complete": True, "missing": [],
                               "primary_stat": "ИНТ" if klass == "волшебник" else "СИЛ"},
    }}


root = tk.Tk()
# Окно НЕ скрываем (как в stage21_gui и stage22_gui): проверяются настоящие клики мышью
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
    """Квадраты витрины: ярлыки с одной заглавной буквой внутри тела вкладки."""
    found = []

    def walk(widget):
        for kid in widget.winfo_children():
            if isinstance(kid, tk.Label) and len(kid.cget("text")) == 1:
                found.append(kid)
            walk(kid)

    walk(client.skills_body)
    return found


def square_of(name):
    """Квадрат по первой букве названия."""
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


def buttons_of(widget):
    found = []

    def walk(node):
        for kid in node.winfo_children():
            if isinstance(kid, tk.Button):
                found.append(kid)
            walk(kid)

    walk(widget)
    return found


client.handle(state_message())
client.show_tab("скиллы")
root.update()

print("=== A. раздел «Атаки» нарисован над заклинаниями")
texts = labels_of(client.tabs["скиллы"])
check("заголовок раздела на месте", "Атаки" in texts, texts)
check("сказано, что удар стоит действия раунда",
      any("действие раунда" in text for text in texts), texts)
check("два квадрата: меч и кулак", len(squares()) == 2,
      [s.cget("text") for s in squares()])
check("квадрат меча опознаётся", square_of("длинный меч") is not None)
check("квадрат кулака опознаётся", square_of("кулак") is not None)
# Немаг без заклинаний больше не читает «здесь появятся боевые приёмы»: приёмы уже здесь.
check("заглушка про будущие приёмы заменена ссылкой на атаки выше",
      any("атаки выше" in text for text in texts)
      and not any("появятся боевые приёмы" in text for text in texts), texts)

print("\n=== B. клик по квадрату меча включает прицел, а не бьёт наугад")
clear()
sword = square_of("длинный меч")
sword.event_generate("<Button-1>", x=4, y=4)
root.update()
check("ничего не отправлено до выбора цели", commands() == [], commands())
check("прицел включён и помнит команду",
      isinstance(client.aiming, dict) and client.aiming.get("command") == "/attack",
      client.aiming)
check("в строке состояния сказано, что выбрать",
      "выбери цель" in client.status.cget("text"), client.status.cget("text"))

print("\n=== C. клик по врагу на карте отправляет удар БЕЗ названия оружия")
# Это и есть nameless: «/attack длинный меч Гоблин» сервер прочитал бы как имя врага
# «длинный меч Гоблин» и отказал бы «такого нет на поле».
clear()
cell = getattr(client, "_battle_cell", 16)
client.battle_canvas.event_generate("<Button-1>", x=5 * cell + 2, y=7 * cell + 2)
root.update()
check("ушла команда удара по имени врага", commands() == ["/attack Гоблин"], commands())
check("прицел снят после выстрела", client.aiming is None, client.aiming)

print("\n=== D. кулак шлёт свою команду")
clear()
fist = square_of("кулак")
fist.event_generate("<Button-1>", x=4, y=4)
root.update()
check("прицел взял /punch из записи",
      isinstance(client.aiming, dict) and client.aiming.get("command") == "/punch",
      client.aiming)
client.battle_canvas.event_generate("<Button-1>", x=5 * cell + 2, y=7 * cell + 2)
root.update()
check("ушёл именно /punch", commands() == ["/punch Гоблин"], commands())

print("\n=== E. повторный клик по тому же квадрату снимает прицел")
clear()
fist = square_of("кулак")
fist.event_generate("<Button-1>", x=4, y=4)
root.update()
fist.event_generate("<Button-1>", x=4, y=4)
root.update()
check("прицел снят, ничего не отправлено",
      client.aiming is None and commands() == [], (client.aiming, commands()))

print("\n=== F. лук без стрел серый и не кликается")
client.handle(state_message(attacks=[BOW, FIST]))
client.show_tab("скиллы")
root.update()
clear()
# «Короткий лук» и «кулак» дают ОДНУ И ТУ ЖЕ букву в квадрате, поэтому здесь берём их
# по порядку, а не по имени. Это не обход проверки, а известный предел временной
# «текстуры» из инициала: до картинок два предмета на одну букву внешне неразличимы,
# и различает их тултип. Порядок задаёт сервер, клиент его не сортирует.
bow, fist = squares()[0], squares()[1]
check("оба квадрата нарисованы", len(squares()) == 2,
      [s.cget("text") for s in squares()])
check("лук серый", bow.cget("fg") == "#6b7280", bow.cget("fg"))
check("а кулак нет", fist.cget("fg") == "#f4f1ea", fist.cget("fg"))
bow.event_generate("<Button-1>", x=4, y=4)
root.update()
check("клик по неготовой атаке ничего не отправляет и не включает прицел",
      commands() == [] and client.aiming is None, (commands(), client.aiming))
# Кулак при этом остался рабочим: это и есть выход для лучника без стрел.
fist.event_generate("<Button-1>", x=4, y=4)
root.update()
check("а кулак рядом по-прежнему кликается",
      isinstance(client.aiming, dict) and client.aiming.get("command") == "/punch",
      client.aiming)
client.cancel_aim()

print("\n=== G. атаки и заклинания живут в одной витрине, атаки выше")
client.handle(state_message(attacks=[SWORD, FIST], spellbook=SPELLBOOK,
                            mana=5, mana_max=10, klass="волшебник"))
client.show_tab("скиллы")
root.update()
letters = [s.cget("text") for s in squares()]
check("квадратов три: меч, кулак, заклинание", len(letters) == 3, letters)
check("порядок: сначала атаки, потом заклинание",
      letters.index("Д") < letters.index("М") and letters.index("К") < letters.index("М"),
      letters)
texts = labels_of(client.tabs["скиллы"])
check("обе полосы-заголовка на месте",
      "Атаки" in texts and any("руг" in text for text in texts), texts)
# Клик по заклинанию по-прежнему уходит с названием: там оно и есть аргумент.
clear()
bolt = square_of("Мистический снаряд")
bolt.event_generate("<Button-1>", x=4, y=4)
root.update()
client.battle_canvas.event_generate("<Button-1>", x=5 * cell + 2, y=7 * cell + 2)
root.update()
check("заклинание уходит С названием, атака — без",
      commands() == ["/cast Мистический снаряд Гоблин"], commands())

print("\n=== H. пустая витрина не роняет вкладку")
client.handle(state_message(attacks=[]))
client.show_tab("скиллы")
root.update()
check("без атак раздел не рисуется", square_of("кулак") is None, squares())
check("и клиент жив", client.tabs["скиллы"].winfo_exists())
client.handle(state_message(attacks="мусор"))
root.update()
check("мусор вместо списка тоже не роняет", client.tabs["скиллы"].winfo_exists())

print("\n=== I. вкладка «Задания» — заготовка")
check("кнопка вкладки есть в панели", "задания" in client.tab_buttons)
check("и стоит справа от «Скиллы»",
      list(client.tab_titles).index("задания") > list(client.tab_titles).index("скиллы"),
      list(client.tab_titles))
client.show_tab("задания")
root.update()
check("вкладка переключилась", client.active_tab == "задания", client.active_tab)
quest_texts = labels_of(client.tabs["задания"])
check("заголовок на месте", "Задания" in quest_texts, quest_texts)
check("честно сказано, что заданий пока нет",
      any("Заданий пока нет" in text for text in quest_texts), quest_texts)
check("и объяснено, что здесь будет",
      any("поручения" in text for text in quest_texts), quest_texts)
# Ни одной команды вкладка не отправляет: это заготовка, а не работающий список.
clear()
client.handle(state_message())
root.update()
check("обновление состояния на пустой вкладке ничего не шлёт",
      commands() == [], commands())

print("\n=== J. выбор развития открывается отдельным окном")
clear()
client.handle(state_message(
    class_actions=[{"id": "second_wind", "label": "Второе дыхание",
                    "command": "/feature second_wind", "available": True}],
    choice_prompt={"id": "arcane_tradition", "choose": 1,
                   "options": [{"id": "evocation", "label": "Школа воплощения",
                                 "stat": "ИНТ",
                                 "description": "Управлять разрушительной магией."},
                               {"id": "abjuration", "label": "Школа ограждения",
                                "stat": "ИНТ",
                                "description": "Защищать союзников магией."}]}))
client.show_tab("скиллы")
root.update()
buttons = {button.cget("text"): button for button in buttons_of(client.skills_body)}
check("вкладка показывает переход к выбору и классовую особенность",
      "Требуется выбор развития — открыть" in buttons and "Второе дыхание" in buttons,
      sorted(buttons))
check("окно выбора открылось автоматически",
      client.choice_window is not None and client.choice_window.top.winfo_exists(),
      client.choice_window)
choice_labels = labels_of(client.choice_window.top)
choice_options = []

def collect_choice_options(widget):
    for child in widget.winfo_children():
        if isinstance(child, tk.Checkbutton):
            choice_options.append(child.cget("text"))
        collect_choice_options(child)

collect_choice_options(client.choice_window.top)
check("окно объясняет варианты и характеристику традиции",
      any("Школа воплощения (ИНТ)" in text and "разрушительной магией" in text
          for text in choice_options)
      and any("Школа ограждения (ИНТ)" in text and "Защищать союзников" in text
              for text in choice_options), choice_options)
client.choice_window.vars["evocation"].set(1)
client.choice_window.submit()
buttons["Второе дыхание"].invoke()
root.update()
check("окно и кнопка отправляют только готовые серверные команды",
      commands() == ["/choose arcane_tradition evocation", "/feature second_wind"], commands())
client.handle(state_message(class_actions=[]))
root.update()
check("выполненный выбор закрывает окно", client.choice_window is None,
      client.choice_window)

print("\n=== K. карточка явно показывает уровень и опыт")
client.handle(state_message())
root.update()
player_labels = labels_of(client.players)
check("уровень и опыт видны без открытия редактора",
      any("уровень 3" in text and "опыт 0" in text for text in player_labels),
      player_labels)

print("\n=== L. версия протокола совпадает с серверной")
from dnd.server import PROTO_VERSION  # noqa: E402
check("клиент и сервер говорят на одном протоколе",
      UI.CLIENT_PROTO == PROTO_VERSION == 27, (UI.CLIENT_PROTO, PROTO_VERSION))

root.destroy()

print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("этап 29 (клиент): атаки квадратами, кулак своей командой, «Задания» на месте")
