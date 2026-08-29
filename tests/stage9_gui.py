"""Клиент этапа 9: сообщение hp в журнале и состояние в карточке игрока.

Проверяется на настоящем tkinter-окне (withdraw), а не на подделке: смысл ветки в том,
что строка попадает в журнал с нужным тегом, а состояние — в карточку, и это свойства
виджетов, а не логики.
"""
import os
import sys
import tkinter as tk

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
# Обязательно ДО импорта клиента: иначе он прочитает боевой client.json и намусорит
# в корне проекта файлами настроек.
os.environ["DND_CLIENT_SETTINGS"] = os.path.join(
    os.environ.get("TEMP", "."), "stage9_client_probe.json")

from ui.client import DndClient, condition_line  # noqa: E402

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


def labels_of(widget, found=None):
    found = [] if found is None else found
    for child in widget.winfo_children():
        if isinstance(child, tk.Label):
            found.append(child)
        labels_of(child, found)
    return found


def texts_of(widget):
    return [label.cget("text") for label in labels_of(widget)]


def hp_message(**fields):
    base = {"type": "hp", "name": "Аня", "delta": 0, "hp": 0, "max_hp": 10,
            "state": "dying", "was_state": "dying", "successes": 0, "failures": 0,
            "auto_fail": False, "roll": None, "source": "scene", "actor": "",
            "message": "текст"}
    base.update(fields)
    return base


print("\n=== строка о здоровье попадает в журнал и красится по смыслу")
client.handle(hp_message(delta=-3, hp=7, state="alive", was_state="alive",
                         message="Аня получает 3 урона, 7/10 HP."))
check("урон в журнале", "Аня получает 3 урона" in log_text(), log_text())
check("урон покрашен как убыль", "loss" in (tags_of("3 урона") or ()), tags_of("3 урона"))

client.handle(hp_message(delta=4, hp=10, state="alive", was_state="alive",
                         message="Аня восстанавливает 4 HP, 10/10 HP."))
check("лечение в журнале", "восстанавливает 4" in log_text())
check("лечение покрашено как прибыль", "gain" in (tags_of("восстанавливает") or ()),
      tags_of("восстанавливает"))

# Главное отличие от предметов: спасброск идёт с НУЛЕВОЙ дельтой, и по знаку он был бы
# неотличим от «ничего не произошло», хотя это самое важное сообщение раунда.
client.handle(hp_message(source="save", roll=7, failures=1,
                         message="Спасброск от смерти, Аня: d20=7 против 10, 0/10 HP, "
                                 "успехов 0 из 3, провалов 1 из 3."))
check("спасброск в журнале", "Спасброск от смерти" in log_text())
check("спасброск покрашен как смертельная угроза",
      "mortal" in (tags_of("Спасброск") or ()), tags_of("Спасброск"))

client.handle(hp_message(state="dead", was_state="dying", failures=3, source="save", roll=4,
                         message="Спасброск от смерти, Аня: d20=4 против 10, 0/10 HP, МЁРТВ."))
check("смерть покрашена отдельно", "mortal" in (tags_of("МЁРТВ") or ()), tags_of("МЁРТВ"))

client.handle(hp_message(delta=1, hp=1, state="alive", was_state="dying", source="aid",
                         actor="Борис", roll=15,
                         message="Помощь, Аня: Борис бросает d20=15 против 10 — "
                                 "успех, 1/10 HP, снова в сознании."))
check("удачная помощь видна", "снова в сознании" in log_text())
check("и покрашена как прибыль: персонаж вернулся в игру",
      "gain" in (tags_of("Помощь") or ()), tags_of("Помощь"))

client.handle(hp_message(delta=1, hp=1, state="alive", was_state="dying", source="save",
                         roll=20, message="Спасброск от смерти, Аня: d20=20 против 10 — "
                                          "натуральная 20!, 1/10 HP, снова в сознании."))
check("возвращение в сознание покрашено как прибыль",
      "gain" in (tags_of("натуральная 20") or ()), tags_of("натуральная 20"))
check("теги смерти и убыли разного цвета",
      client.log.tag_cget("mortal", "foreground") != client.log.tag_cget("loss", "foreground"))

print("\n=== состояние видно в карточке игрока")
client.handle({"type": "state", "state": {
    "round": 5, "story": "сцена", "premise": "", "knowledge": [],
    "private": "", "players": {
        "Аня": {"hp": 0, "max_hp": 10, "description": "гном", "traits": "", "skills": "взлом",
                "conditions": [], "mood": "", "inventory": ["факел"],
                "death_successes": 1, "death_failures": 2, "dead": False},
        "Борис": {"hp": 8, "max_hp": 10, "description": "", "traits": "", "skills": "",
                  "conditions": [], "mood": "", "inventory": [],
                  "death_successes": 0, "death_failures": 0, "dead": False}}}})
texts = texts_of(client.players)
check("умирающий подписан с счётчиками",
      any("при смерти" in text and "провалов 2 из 3" in text for text in texts), texts)
check("у здорового подписи состояния нет",
      not any("при смерти" in text and "Борис" in text for text in texts), texts)
check("сумки в карточке больше нет: она приватна (этап 22)",
      not any("при себе" in text for text in texts), texts)
# Цифры здоровья краснеют вместе с состоянием: «0 / 10 HP» само по себе не говорит,
# что персонаж ещё жив и его можно спасти.
reds = [label.cget("fg") for label in labels_of(client.players)
        if "Аня" in str(label.cget("text"))]
check("строка умирающего выделена цветом", reds and reds[0] != "#f4f1ea", reds)

# Состояния «стабилизирован» больше нет: три успеха возвращают персонажа в игру,
# поэтому в карточке бывает либо «при смерти», либо «мёртв», либо ничего.
for fields, expected in (({"hp": 1}, ""), ({"dead": True}, "мёртв")):
    player = {"hp": 0, "max_hp": 10, "description": "", "traits": "", "skills": "",
              "conditions": [], "mood": "", "inventory": [], "death_successes": 0,
              "death_failures": 0, "dead": False}
    player.update(fields)
    client.handle({"type": "state", "state": {
        "round": 6, "story": "с", "premise": "", "knowledge": [],
        "private": "", "players": {"Аня": player}}})
    shown = texts_of(client.players)
    if expected:
        check(f"в карточке написано «{expected}»",
              any(expected in text for text in shown), shown)
    else:
        check("поднявшийся выглядит как обычный живой",
              not any("при смерти" in text or "мёртв" in text for text in shown), shown)

print("\n=== эффекты со сроком в карточке")
client.handle({"type": "state", "state": {
    "round": 7, "story": "с", "premise": "", "knowledge": [], "private": "",
    "players": {"Аня": {"hp": 6, "max_hp": 10, "description": "", "traits": "", "skills": "",
                        "conditions": [{"text": "отравлена", "rounds": 2},
                                       {"text": "проклята", "rounds": None}],
                        "mood": "", "inventory": [], "death_successes": 0,
                        "death_failures": 0, "dead": False}}}})
shown = texts_of(client.players)
check("срок эффекта виден игроку",
      any("отравлена (2 раунда)" in text for text in shown), shown)
check("бессрочный печатается без скобок",
      any("проклята" in text and "проклята (" not in text for text in shown), shown)
# Строка из старого сейва тоже должна показаться: клиент не имеет права её потерять.
client.handle({"type": "state", "state": {
    "round": 8, "story": "с", "premise": "", "knowledge": [], "private": "",
    "players": {"Аня": {"hp": 6, "max_hp": 10, "description": "", "traits": "", "skills": "",
                        "conditions": "Ранен (стабилизирован)", "mood": "", "inventory": [],
                        "death_successes": 0, "death_failures": 0, "dead": False}}}})
check("строка вместо списка не теряется",
      any("Ранен (стабилизирован)" in text for text in texts_of(client.players)),
      texts_of(client.players))

print("\n=== копия condition_line совпадает с серверной")
# Клиенту запрещено импортировать dnd (инвариант 2), поэтому строка состояния у него своя.
# Две разные формулировки одного состояния в игре и в окне были бы хуже дубля кода,
# поэтому сверяем их дословно на всех состояниях.
sys.path.insert(0, ROOT)
from dnd import state as S  # noqa: E402

for title, fields in (("живой", {"hp": 7}),
                      ("умирающий", {"hp": 0, "death_successes": 1, "death_failures": 2}),
                      ("поднятый спасбросками", {"hp": S.STABILIZE_HP}),
                      ("мёртвый", {"hp": 0, "dead": True})):
    person = dict(S.new_player(), **fields)
    mine, theirs = condition_line(person), S.condition_line(person)
    # Серверная строка добавляет «без сознания» для умирающего: в промпте это важно,
    # в узкой панели клиента — лишний перенос строки. Сверяем начало, а не байты.
    check(f"{title}: клиент и сервер согласны",
          theirs.startswith(mine.split(",")[0]) if mine else theirs == "",
          f"{mine!r} vs {theirs!r}")

# То же и для эффектов: два разных написания срока читались бы как разные механики.
from ui.client import conditions_text  # noqa: E402

for effects in ([{"text": "отравлена", "rounds": 1}],
                [{"text": "отравлена", "rounds": 2}],
                [{"text": "отравлена", "rounds": 5}],
                [{"text": "проклята", "rounds": None}],
                [{"text": "ранена", "rounds": 2}, {"text": "хромает", "rounds": None}],
                "Ранен (стабилизирован)"):
    person = dict(S.new_player(), conditions=effects)
    check(f"эффекты {str(effects)[:34]!r:36.36} совпадают",
          conditions_text(person) == S.conditions_line(person),
          f"{conditions_text(person)!r} vs {S.conditions_line(person)!r}")

print("\n=== мусор и старый сервер не роняют клиент")
for junk in ({"type": "hp"}, {"type": "hp", "message": None},
             {"type": "hp", "delta": "много", "message": "дельта строкой"},
             {"type": "hp", "state": None, "was_state": None, "message": "состояние пустое"},
             {"type": "state", "state": {"players": {"Аня": {"hp": None}}}},
             {"type": "state", "state": {"players": {"Аня": "строка"}}},
             {"type": "state", "state": {"players": {"Аня": {"hp": 0, "death_failures": None}}}}):
    client.handle(junk)
check("слово None в журнал не попало", "None" not in log_text(), log_text()[-200:])
check("дельта строкой не уронила клиент", "дельта строкой" in log_text())
check("состояние без полей не уронило клиент", "состояние пустое" in log_text())
check("клиент жив", client.log.winfo_exists() == 1)

root.destroy()
print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("клиент этапа 9 в порядке")
