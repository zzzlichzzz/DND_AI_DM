"""Этап 21 в живом клиенте tkinter: прицеливание заклинанием и честная витрина ресурсов.

Проверяется на настоящих виджетах, а не на подделке, потому что весь смысл этих правок —
в поведении мыши: клик по квадрату способности включает прицел, следующий клик по карте
отправляет /cast, наведение рисует красную площадь, а обычный клик по врагу по-прежнему
означает атаку. Подделка виджетов проверила бы только то, что я её правильно подделал.

Правила при этом остаются на сервере: клиент лишь спрашивает то, что сервер велел
спросить полем target, и рисует радиус, который сервер прислал. Ни дальность, ни стены,
ни законность цели он не решает — здесь это тоже проверяется (клик уходит командой даже
туда, куда сервер потом откажет).
"""
import json
import os
import sys
import tempfile
import tkinter as tk

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
os.environ["DND_CLIENT_SETTINGS"] = os.path.join(
    tempfile.mkdtemp(prefix="dnd_stage21_gui_"), "client.json")
os.environ["DND_LOG_DIR"] = tempfile.mkdtemp(prefix="dnd_log21_")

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


SPELLBOOK = [
    {"name": "Свет", "circle": 0, "cost": 0, "damage": None, "damage_kind": "",
     "description": "мягкий свет", "target": "нет", "range": 12, "radius": 0,
     "friendly_fire": False},
    {"name": "Мистический снаряд", "circle": 1, "cost": 1, "damage": "3d4",
     "damage_kind": "силовой", "description": "три дротика", "target": "существо",
     "range": 12, "radius": 0, "friendly_fire": False},
    {"name": "Щит", "circle": 1, "cost": 1, "damage": None, "damage_kind": "",
     "description": "барьер", "target": "себя", "range": 12, "radius": 0,
     "friendly_fire": False},
    {"name": "Огненный шар", "circle": 3, "cost": 4, "damage": "8d6",
     "damage_kind": "огненный", "description": "взрыв пламени", "target": "клетка",
     "range": 12, "radius": 4, "friendly_fire": True},
]


def field(**kw):
    battle = {"active": True, "ready": True, "width": 15, "height": 15,
              "walls": [], "terrain": {},
              "units": {"Лич": {"pos": [3, 7], "speed": 6, "is_player": True},
                        "Гоблин": {"pos": [7, 7], "speed": 6, "is_player": False,
                                   "hp": 7, "max_hp": 7},
                        "Бор": {"pos": [4, 7], "speed": 6, "is_player": True}}}
    battle.update(kw)
    return battle


def state_message(battle=None, reach=None, budget=None, mana=20, spellbook=None):
    player = {"hp": 20, "max_hp": 20, "eff_max_hp": 20, "ac": 12,
              "description": "", "traits": "", "skills": "", "conditions": [],
              "mood": "", "class_name": "волшебник", "main_stats": [],
              "stats": {"СИЛ": 10, "ЛОВ": 14, "ТЕЛ": 13, "ИНТ": 16, "МДР": 12, "ХАР": 11},
              "stat_offer": [], "inventory": [], "gear": [], "gold": 0,
              "death_successes": 0, "death_failures": 0, "dead": False,
              "level": 5, "xp": 0, "mana": mana, "mana_max": 20,
              "mana_alias": "манна",
              "spells": ["Свет", "Мистический снаряд", "Щит", "Огненный шар"]}
    return {"type": "state", "state": {
        "round": 3, "story": "Бой идёт", "premise": "", "knowledge": [],
        "private": "", "scene_type": "бой",
        "players": {"Лич": player, "Бор": dict(player, mana=0, mana_max=0)},
        "battle": battle if battle is not None else field(),
        "reach": reach if reach is not None else [[3, 6], [3, 8], [2, 7]],
        "spellbook": SPELLBOOK if spellbook is None else spellbook,
        "action_budget": budget or {"actions": 1, "bonus": 1, "used": 0, "what": "",
                                    "reaction_used": 0, "move_left": 6,
                                    "disengaged": False},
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
    """Квадраты способностей: ярлыки с одной заглавной буквой внутри сетки витрины."""
    found = []

    def walk(widget):
        for kid in widget.winfo_children():
            if isinstance(kid, tk.Label) and len(kid.cget("text")) == 1:
                found.append(kid)
            walk(kid)

    walk(client.skills_body)
    return found


def square_of(name):
    """Квадрат заклинания по первой букве названия."""
    letter = name[:1].upper()
    for label in squares():
        if label.cget("text") == letter:
            return label
    return None


client.handle(state_message())
client.show_tab("скиллы")
root.update()

print("=== A. витрина ресурсов говорит правду о трате")
resources = client.resources_label.cget("text")
check("манна, действие и доп.действие в одну строку",
      "Манна[20\\20]" in resources and "действие[1\\1]" in resources
      and "доп.действие[1\\1]" in resources, resources)
check("в бою рядом стоят реакция и остаток шагов",
      "реакция[1\\1]" in resources and "шаги[6]" in resources, resources)
client.handle(state_message(budget={"actions": 1, "bonus": 1, "used": 1,
                                    "what": "заклинание Огненный шар",
                                    "reaction_used": 1, "move_left": 3,
                                    "disengaged": True}))
root.update()
spent = client.resources_label.cget("text")
# Вот то, из-за чего строка перестала быть витриной: потраченное действие обязано
# показываться нулём, иначе игрок жмёт вторую способность и получает отказ без причины.
check("потраченное действие показано нулём, а не максимумом",
      "действие[0\\1]" in spent, spent)
check("израсходованная реакция тоже",
      "реакция[0\\1]" in spent, spent)
check("остаток шагов после действия — число от сервера",
      "шаги[3]" in spent, spent)
check("отход отмечен словом", "отход" in spent, spent)
# Вне боя move_left не приходит вовсе: реакции и шаги в мирной сцене бессмысленны.
client.handle(state_message(budget={"actions": 1, "bonus": 1, "used": 0, "what": "",
                                    "reaction_used": 0, "move_left": None,
                                    "disengaged": False}))
root.update()
peace = client.resources_label.cget("text")
check("вне поля строка не пухнет реакцией и шагами",
      "реакция" not in peace and "шаги" not in peace, peace)
client.handle(state_message())
root.update()

print("\n=== B. квадраты способностей нарисованы и различимы")
ball = square_of("Огненный шар")
bolt = square_of("Мистический снаряд")
check("квадраты способностей нарисованы", ball is not None and bolt is not None,
      [s.cget("text") for s in squares()])

print("\n=== C. клик по квадрату: без цели — сразу, с целью — прицел")
# Сначала НАСТОЯЩИЙ клик мышью по квадрату: привязка должна быть на месте, иначе всё
# остальное в этом файле проверяло бы метод, до которого игрок не может дотянуться.
clear()
if bolt is not None:
    bolt.event_generate("<Button-1>", x=4, y=4)
    root.update()
check("живой клик по доступному квадрату включает прицел",
      (client.aiming or {}).get("name") == "Мистический снаряд" and commands() == [],
      (client.aiming, commands()))
client.cancel_aim()
clear()
client.begin_aim({"name": "Свет", "target": "нет", "radius": 0})
check("заклинание без цели уходит немедленно",
      commands() == ["/cast Свет"], commands())
check("и прицел не включается", client.aiming is None, client.aiming)
clear()
client.begin_aim({"name": "Щит", "target": "себя", "radius": 0})
check("заклинание на себя тоже уходит сразу",
      commands() == ["/cast Щит"], commands())
clear()
client.begin_aim({"name": "Огненный шар", "target": "клетка", "radius": 4})
check("наводимое заклинание ничего не отправляет, а включает прицел",
      commands() == [] and (client.aiming or {}).get("name") == "Огненный шар",
      (commands(), client.aiming))
check("статус объясняет, что делать дальше",
      "клетку" in client.status.cget("text"), client.status.cget("text"))
# Повторный клик по тому же квадрату — способ выйти из режима, не выстрелив.
client.begin_aim({"name": "Огненный шар", "target": "клетка", "radius": 4})
check("повторный клик по способности снимает прицел",
      client.aiming is None and commands() == [], (client.aiming, commands()))

print("\n=== D. клик по карте с наведённым заклинанием отправляет /cast")
cell = client._battle_cell
clear()
client.begin_aim({"name": "Огненный шар", "target": "клетка", "radius": 4})
probe = type("E", (), {"x": cell * 9 + cell // 2, "y": cell * 6 + cell // 2})()
client._on_canvas_click(probe)
check("клетка ушла координатами", commands() == ["/cast Огненный шар 9 6"], commands())
check("прицел снят после выстрела", client.aiming is None, client.aiming)
# Наведение на существо: сервер просил ЦЕЛЬ, значит клиент отправляет имя, а не клетку.
clear()
client.begin_aim({"name": "Мистический снаряд", "target": "существо", "radius": 0})
foe_probe = type("E", (), {"x": cell * 7 + cell // 2, "y": cell * 7 + cell // 2})()
client._on_canvas_click(foe_probe)
check("цель ушла ИМЕНЕМ, а не координатами",
      commands() == ["/cast Мистический снаряд Гоблин"], commands())
# Пустая клетка при наведении на существо — промах мышью, а не команда: прицел остаётся.
clear()
client.begin_aim({"name": "Мистический снаряд", "target": "существо", "radius": 0})
empty = type("E", (), {"x": cell * 11 + cell // 2, "y": cell * 2 + cell // 2})()
client._on_canvas_click(empty)
check("щелчок по пустой клетке цели не выдумывает", commands() == [], commands())
check("и прицел остаётся включённым: игрок хотел выбрать цель",
      (client.aiming or {}).get("name") == "Мистический снаряд", client.aiming)
check("статус подсказывает щёлкнуть по врагу",
      "врагу" in client.status.cget("text"), client.status.cget("text"))
# Дальняя клетка уходит командой, хотя сервер по ней откажет: правила знает он.
clear()
client.begin_aim({"name": "Огненный шар", "target": "клетка", "radius": 4})
far = type("E", (), {"x": cell * 14 + cell // 2, "y": cell * 14 + cell // 2})()
client._on_canvas_click(far)
check("клиент не решает за сервер: заведомо далёкая клетка всё равно отправлена",
      commands() == ["/cast Огненный шар 14 14"], commands())

print("\n=== E. прицел перехватывает клик у хода и у атаки")
clear()
client.begin_aim({"name": "Огненный шар", "target": "клетка", "radius": 4})
reachable = type("E", (), {"x": cell * 3 + cell // 2, "y": cell * 6 + cell // 2})()
client._on_canvas_click(reachable)
check("клик по достижимой клетке при прицеле — каст, а не перемещение",
      commands() == ["/cast Огненный шар 3 6"], commands())
clear()
client.begin_aim({"name": "Огненный шар", "target": "клетка", "radius": 4})
client._on_canvas_click(foe_probe)
check("клик по врагу при прицеле — каст, а не атака",
      commands() == ["/cast Огненный шар 7 7"], commands())
# Без прицела всё работает как раньше: ход и атака.
clear()
client._on_canvas_click(reachable)
check("без прицела достижимая клетка снова означает ход",
      commands() == ["/battle move Лич 3 6"], commands())
clear()
client._on_canvas_click(foe_probe)
check("без прицела клик по врагу снова означает атаку",
      commands() == ["/attack Гоблин"], commands())

print("\n=== F. красная площадь рисуется под курсором")
client.cancel_aim()
cv = client.battle_canvas
check("до прицела красного слоя нет", not cv.find_withtag("aim_layer"))
client.begin_aim({"name": "Огненный шар", "target": "клетка", "radius": 4})
motion = type("E", (), {"x": cell * 7 + cell // 2, "y": cell * 7 + cell // 2})()
client._on_canvas_motion(motion)
painted = cv.find_withtag("aim_layer")
# Круг радиуса 4 — 49 клеток; за краем карты столько же, сколько и на сервере.
check("площадь подсвечена кругом того же радиуса, что у сервера",
      len(painted) == 49, len(painted))
fills = {cv.itemcget(i, "fill") for i in painted}
check("подсветка красная, как договорено", fills == {"#4a1414"}, fills)
# Курсор двинулся — пятно переехало, а не размножилось.
client._on_canvas_motion(type("E", (), {"x": cell * 8 + cell // 2,
                                        "y": cell * 8 + cell // 2})())
check("подсветка не копится при движении мыши",
      len(cv.find_withtag("aim_layer")) == 49,
      len(cv.find_withtag("aim_layer")))
client.cancel_aim("снято")
check("отмена убирает красное пятно", not cv.find_withtag("aim_layer"))
check("и говорит об этом в статусе", client.status.cget("text") == "снято",
      client.status.cget("text"))
# Точечное заклинание площади не рисует: подсвечивать нечего.
client.begin_aim({"name": "Мистический снаряд", "target": "существо", "radius": 0})
client._on_canvas_motion(motion)
check("точечное заклинание красного круга не рисует",
      not cv.find_withtag("aim_layer"))
client.cancel_aim()

print("\n=== G. подтверждение дружественного огня спрашивает игрока")
clear()
asked = {}


def yes(title, text, **kw):
    asked["title"], asked["text"] = title, text
    return True


def no(title, text, **kw):
    asked["title"], asked["text"] = title, text
    return False


UI.messagebox.askyesno = yes
client.handle({"type": "confirm", "command": "/cast Огненный шар 7 7 !",
               "message": "Огненный шар накроет своих: Бор. Применять?"})
check("игрока спросили, а не сожгли молча", "Бор" in asked.get("text", ""), asked)
check("согласие отправляет ТУ ЖЕ команду, что прислал сервер",
      commands() == ["/cast Огненный шар 7 7 !"], commands())
clear()
UI.messagebox.askyesno = no
client.begin_aim({"name": "Огненный шар", "target": "клетка", "radius": 4})
client.handle({"type": "confirm", "command": "/cast Огненный шар 7 7 !",
               "message": "Огненный шар накроет своих: Бор. Применять?"})
check("отказ ничего не отправляет", commands() == [], commands())
check("и снимает прицел: игрок передумал", client.aiming is None, client.aiming)
check("подтверждение без команды не роняет клиент",
      client.handle({"type": "confirm", "message": "без команды"}) is None)

print("\n=== H. недоступное по манне не кликается")
client.handle(state_message(mana=0))
client.show_tab("скиллы")
root.update()
clear()
grey = square_of("Огненный шар")
check("серый квадрат нарисован", grey is not None)
if grey is not None:
    grey.event_generate("<Button-1>", x=4, y=4)
    root.update()
check("клик по недоступному заклинанию ничего не отправляет",
      commands() == [] and client.aiming is None, (commands(), client.aiming))

print("\n=== I. версия протокола совпадает с серверной")
sys.path.insert(0, ROOT)
from dnd.server import PROTO_VERSION  # noqa: E402
check("клиент и сервер говорят на одном протоколе",
      UI.CLIENT_PROTO == PROTO_VERSION == 19,
      (UI.CLIENT_PROTO, PROTO_VERSION))

root.destroy()

print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("этап 21 (клиент): прицеливание, красная площадь и честная витрина работают")
