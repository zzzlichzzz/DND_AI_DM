"""Клиент этапа 8: сообщение items рисуется в журнале и красится по знаку.

Проверяется на настоящем tkinter-окне (withdraw), а не на подделке: смысл ветки в том,
что она попадает в журнал и получает тег, а это свойство виджета.
"""
import os
import sys
import tkinter as tk

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
os.environ["DND_CLIENT_SETTINGS"] = os.path.join(
    os.environ.get("TEMP", "."), "stage8_client_probe.json")

from ui.client import DndClient  # noqa: E402

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


root = tk.Tk()
root.withdraw()
client = DndClient(root)
client.name = "Аня"


def log_text():
    return client.log.get("1.0", "end")


def tags_of(needle):
    """Теги той строки журнала, в которой встретился текст."""
    index = client.log.search(needle, "1.0", "end")
    if not index:
        return None
    return client.log.tag_names(index)


print("\n=== прибыль и убыль попадают в журнал")
client.handle({"type": "items", "name": "Аня", "add": True, "items": ["ржавый ключ"],
               "source": "scene", "actor": "", "message": "Аня получает: ржавый ключ"})
check("строка прибыли в журнале", "Аня получает: ржавый ключ" in log_text(), log_text())
check("прибыль покрашена тегом gain", "gain" in (tags_of("получает") or ()),
      tags_of("получает"))

client.handle({"type": "items", "name": "Аня", "add": False, "items": ["факел"],
               "source": "scene", "actor": "", "message": "Аня теряет: факел"})
check("строка убыли в журнале", "Аня теряет: факел" in log_text())
check("убыль покрашена тегом loss", "loss" in (tags_of("теряет") or ()), tags_of("теряет"))
check("теги настроены разными цветами",
      client.log.tag_cget("gain", "foreground") != client.log.tag_cget("loss", "foreground"))

print("\n=== мусор и старый сервер не роняют клиент")
# Сервер старой версии типа items не пришлёт, но битое сообщение прислать может кто угодно.
# Явный message: None — не выдумка: get("message", "") подставляет пустоту только когда
# ключа НЕТ, поэтому None давал в журнале строку «None».
for junk in ({"type": "items"}, {"type": "items", "add": True},
             {"type": "items", "message": None}, {"type": "items", "message": ""},
             {"type": "system", "message": None}, {"type": "error", "message": None},
             {"type": "items", "items": "строка", "message": "текст без структуры"}):
    client.handle(junk)
check("слово None в журнал не попало", "None" not in log_text(), log_text()[-200:])
check("пустая ошибка не оставила голое «ОШИБКА:»",
      "ОШИБКА" not in log_text(), log_text()[-200:])
check("items без структуры всё равно показан", "текст без структуры" in log_text())
check("клиент жив", client.log.winfo_exists() == 1)

print("\n=== сумки в карточке игрока БОЛЬШЕ НЕТ (этап 22: она приватна)")
client.handle({"type": "state", "state": {
    "round": 4, "story": "сцена", "premise": "", "options": [], "knowledge": [],
    "private": "", "inventory": [
        {"name": "факел", "uses": 2, "kind": "light", "description": "Просмолённая палка.",
         "target": "себя", "range": 0, "throwable": False},
        {"name": "верёвка", "uses": None, "kind": "tool", "description": "Пеньковая.",
         "target": "себя", "range": 0, "throwable": False}],
    "players": {
        "Аня": {"hp": 8, "max_hp": 10, "description": "гном", "traits": "", "skills": "взлом",
                "conditions": "", "mood": "", "inventory": []}}}})
labels = []


def collect(widget):
    for child in widget.winfo_children():
        if isinstance(child, tk.Label):
            labels.append(child.cget("text"))
        collect(child)


collect(client.players)
check("сумки в карточке нет", not any("при себе" in text for text in labels), labels)
check("и названий предметов тоже",
      not any("факел" in text or "верёвка" in text for text in labels), labels)
# Своя сумка живёт на вкладке «Инвентарь» отдельным полем состояния. Здесь проверяем
# только то, что она вообще нарисовалась: подробности — в stage22_gui.
inv_labels = []
collect_target = client.inventory_body
for child in collect_target.winfo_children():
    inv_labels.append(child)
check("витрина инвентаря получила предметы", bool(inv_labels), inv_labels)
check("строка заполненности посчитана",
      "2 из" in client.inventory_label.cget("text"), client.inventory_label.cget("text"))
check("журнал не потерян после state", "Аня получает: ржавый ключ" in log_text())

root.destroy()
print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("клиент этапа 8 в порядке")
