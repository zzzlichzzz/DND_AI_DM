"""Этап 10: встроенное создание персонажа на настоящем tkinter."""
import json
import os
import sys
import tkinter as tk
from tkinter import ttk

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
os.environ["DND_CLIENT_SETTINGS"] = os.path.join(
    os.environ.get("TEMP", "."), "stage10_client_probe.json")

import ui.client as UI  # noqa: E402
from ui.client import DndClient, STAT_CODES  # noqa: E402

bad = []


def check(name, condition, extra=""):
    if not condition:
        bad.append(name)
    print(("  OK   " if condition else "  FAIL ") + name
          + ("  " + str(extra) if extra else ""))


class FakeSock:
    def __init__(self):
        self.lines = []

    def sendall(self, data):
        self.lines.append(data.decode())


def player(**changes):
    value = {
        "hp": 10, "max_hp": 10, "description": "", "traits": "", "skills": "",
        "conditions": [], "mood": "", "class_name": "", "skill_proficiencies": [],
        "pending_choices": [], "stats": {}, "stat_offer": [], "inventory": [],
        "death_successes": 0, "death_failures": 0, "stable": False, "dead": False,
    }
    value.update(changes)
    return value


def state_message(*, complete=False, primary_stat="", prompt=None, **player_fields):
    return {"type": "state", "state": {
        "round": 1, "story": "", "premise": "", "knowledge": [], "private": "",
        "players": {"Аня": player(**player_fields)},
        "character_creation": {"complete": complete, "missing": [],
                               "primary_stat": primary_stat},
        "choice_prompt": {} if prompt is None else prompt,
    }}


def commands(sock):
    return [json.loads(line)["command"] for line in sock.lines if line.strip()]


def labels(widget):
    found = []

    def walk(node):
        for child in node.winfo_children():
            if isinstance(child, tk.Label):
                found.append(str(child.cget("text")))
            walk(child)

    walk(widget)
    return found


root = tk.Tk()
root.geometry("1100x700")
client = DndClient(root)
client.name = "Аня"
sock = FakeSock()
client.sock = sock
dialogs = []
UI.messagebox.showerror = lambda *args, **_kwargs: dialogs.append(args)
UI.messagebox.askyesno = lambda *_args, **_kwargs: True

skills_prompt = {
    "id": "class_skills", "choose": 2,
    "options": [
        {"id": "athletics", "label": "Атлетика", "stat": "СИЛ",
         "description": "Лазать, прыгать и удерживать противника."},
        {"id": "perception", "label": "Внимательность", "stat": "МДР",
         "description": "Замечать скрытые угрозы."},
        {"id": "survival", "label": "Выживание", "stat": "МДР",
         "description": "Идти по следу и ориентироваться."},
    ],
}

print("\n=== до завершения справа видна только встроенная форма")
client.handle(state_message(primary_stat="СИЛ", prompt=skills_prompt,
                            class_name="воин", stat_offer=[18, 16, 14, 12, 10, 8]))
root.update()
window = client.char_window
check("форма создана один раз внутри клиента", window is not None
      and window.frame.winfo_toplevel() == root)
check("форма показана", bool(window.frame.winfo_manager()), window.frame.winfo_manager())
check("панель кнопок вкладок скрыта", not client.tabs_bar.winfo_manager())
check("тело обычных вкладок скрыто", not client.tab_body.winfo_manager())
check("создание не открыло Toplevel", not [child for child in root.winfo_children()
                                            if isinstance(child, tk.Toplevel)])
check("повторное открытие не создаёт новый объект", (client.open_character() is None
      and client.char_window is window))

print("\n=== форма прокручивается локально, Save остаётся в футере")
check("использованы Canvas и вертикальный scrollbar",
      isinstance(window.canvas, tk.Canvas) and isinstance(window.scrollbar, ttk.Scrollbar)
      and str(window.scrollbar.cget("orient")) == "vertical")
check("колесо привязано к форме", bool(window.canvas.bind("<MouseWheel>"))
      and bool(window.content.bind("<MouseWheel>")))
check("глобального bind_all для колеса нет", not root.bind_all("<MouseWheel>"))
check("Save находится вне прокручиваемого содержимого",
      window.save_button.winfo_manager() == "pack"
      and window.save_button.master is not window.content
      and window.save_button.winfo_toplevel() == root)
root.update_idletasks()
before = window.canvas.yview()
window.canvas.event_generate("<MouseWheel>", delta=-120)
root.update()
check("колесо двигает встроенный Canvas", window.canvas.yview() != before,
      (before, window.canvas.yview()))

print("\n=== основная характеристика только читается из состояния")
primary_text = str(window.primary_label.cget("text"))
check("показана автоматическая СИЛ", "СИЛ" in primary_text, primary_text)
check("объяснено автоматическое назначение", "автоматически" in primary_text
      or "определяет класс" in primary_text, primary_text)
check("ручных переключателей основной характеристики нет",
      not hasattr(window, "main_vars") and not hasattr(window, "main_checks"))

print("\n=== серверные варианты создания встроены, а не открыты popup-окном")
choice_texts = [str(child.cget("text")) for child in window.choice_frame.winfo_children()
                if isinstance(child, tk.Checkbutton)]
check("варианты используют label, stat и description сервера",
      any("Атлетика (СИЛ)" in text and "Лазать" in text for text in choice_texts)
      and any("Внимательность (МДР)" in text and "угрозы" in text
              for text in choice_texts), choice_texts)
check("class_skills не создаёт ChoiceWindow", client.choice_window is None)
check("id вариантов сохранены для команды",
      set(window.choice_vars) == {"athletics", "perception", "survival"},
      set(window.choice_vars))

print("\n=== Save отправляет выбор и характеристики, но никогда не /main")
window.entries["description"].insert(0, "гном-воин")
window.choice_vars["athletics"].set(1)
window.choice_vars["perception"].set(1)
for code in STAT_CODES:
    while window.assign.get(code) is None:
        window.step(code, 1)
before_state = dict(client.state["players"]["Аня"])
window.save()
sent = commands(sock)
check("описание отправлено", "/desc гном-воин" in sent, sent)
check("встроенный выбор отправлен закрытыми id",
      "/choose class_skills athletics perception" in sent, sent)
check("разложение отправлено одной /stats", len([c for c in sent
                                                  if c.startswith("/stats ")]) == 1, sent)
check("/main не отправляется", not any(c.startswith("/main") for c in sent), sent)
check("локальное состояние не мутировало", client.state["players"]["Аня"] == before_state)

print("\n=== fighting_style также остаётся встроенным")
style_prompt = {
    "id": "fighting_style", "choose": 1,
    "options": [{"id": "defense", "label": "Оборона",
                 "description": "+1 к КД в доспехе."}],
}
client.handle(state_message(primary_stat="СИЛ", prompt=style_prompt,
                            class_name="воин", stats={code: 12 for code in STAT_CODES}))
root.update()
check("боевой стиль нарисован в форме", set(window.choice_vars) == {"defense"})
check("боевой стиль не открыл ChoiceWindow", client.choice_window is None)

print("\n=== завершение скрывает создание и возвращает обычные вкладки")
complete_stats = {code: 12 for code in STAT_CODES}
client.handle(state_message(complete=True, primary_stat="СИЛ", class_name="воин",
                            stats=complete_stats))
root.update()
check("форма скрыта после complete", not window.frame.winfo_manager())
check("кнопки вкладок показаны", bool(client.tabs_bar.winfo_manager()))
check("тело вкладок показано", bool(client.tab_body.winfo_manager()))
client.show_tab("инвентарь")
check("обычные вкладки снова переключаются", client.active_tab == "инвентарь")

print("\n=== выбор развития после завершения остаётся ChoiceWindow")
progress_prompt = {
    "id": "arcane_tradition", "choose": 1,
    "options": [{"id": "evocation", "label": "Школа воплощения",
                 "description": "Управление разрушительной магией."}],
}
client.handle(state_message(complete=True, primary_stat="ИНТ", prompt=progress_prompt,
                            class_name="волшебник", stats=complete_stats))
root.update()
check("прогрессия открыла popup", client.choice_window is not None
      and client.choice_window.top.winfo_exists())
check("popup содержит серверное описание",
      any("разрушительной магией" in text for text in [
          str(child.cget("text")) for child in client.choice_window.body.winfo_children()
          if isinstance(child, tk.Label)])
      or "evocation" in client.choice_window.vars)
client.choice_window.close()
spells_prompt = {
    "id": "wizard_spells_2", "choose": 2,
    "options": [{"id": "shield", "label": "Щит", "description": "Защитная реакция."},
                {"id": "misty_step", "label": "Туманный шаг",
                 "description": "Короткая телепортация."}],
}
client.handle(state_message(complete=True, primary_stat="ИНТ", prompt=spells_prompt,
                            class_name="волшебник", stats=complete_stats))
root.update()
check("выбор заклинаний второго уровня тоже открыл popup",
      client.choice_window is not None and client.choice_window.top.winfo_exists()
      and set(client.choice_window.vars) == {"shield", "misty_step"})
client.choice_window.close()

print("\n=== мусор состояния не роняет встроенную форму")
for message in ({"type": "state", "state": {"players": {}}},
                {"type": "state"}, {"type": "limits", "limits": None}):
    client.handle(message)
check("форма и клиент живы", window.frame.winfo_exists() and client.log.winfo_exists())

root.destroy()
print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("клиент этапа 10: встроенное создание персонажа в порядке")
