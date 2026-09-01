"""Глубокий санитарный скан save.json: логика, а не только схема.

Проверяет то, что normalize не обязан чинить, но что должно быть СОГЛАСОВАНО:
машина смерти против hp и dead, границы счётчиков, ключи истории/журнала против
списка игроков (включая ушедших), монотонность раундов, лимиты сумок/снаряжения,
валидность типов и сложности. Возвращает код: 0 — чисто, 1 — есть замечания.

Путь можно передать первым аргументом. Без аргумента ищет сейв собранной установки:
с этапа 28 он лежит в dist/save/save.json, до него лежал в dist/save.json.
"""
import json
import os
import sys

sys.path.insert(0, r"D:\vajno\Godot\DND")
from dnd import state as S
from dnd import rules as R

DIST = r"D:\vajno\Godot\DND\dist"
CANDIDATES = (os.path.join(DIST, "save", "save.json"), os.path.join(DIST, "save.json"))
PATH = sys.argv[1] if len(sys.argv) > 1 else next(
    (path for path in CANDIDATES if os.path.exists(path)), CANDIDATES[0])

problems = []
notes = []


def problem(message):
    problems.append(message)


with open(PATH, encoding="utf-8") as handle:
    data = json.load(handle)

data = S.normalize(data)   # как при загрузке сервера
known_names = set(data["players"])
current_round = data["round"]

if data["difficulty"] not in R.DIFFICULTIES:
    problem(f"неизвестная сложность {data['difficulty']!r}")
if data.get("scene_type") not in S.SCENE_TYPES:
    problem(f"неизвестный тип сцены {data['scene_type']!r}")

for name, p in data["players"].items():
    hp, max_hp = p["hp"], p["max_hp"]
    if hp < 0 or hp > max_hp:
        problem(f"{name}: hp {hp} вне 0..{max_hp}")
    if p["dead"] and hp != 0:
        problem(f"{name}: мёртв при hp={hp}")
    if not p["dead"] and hp == 0 and p["death_failures"] >= R.DEATH_FAILS_NEEDED:
        problem(f"{name}: три провала, но dead=False")
    if p["death_successes"] and p["death_failures"]:
        problem(f"{name}: успехи ({p['death_successes']}) и провалы "
                f"({p['death_failures']}) одновременно — машина смерти так не умеет")
    for code, value in p["stats"].items():
        if code not in R.STAT_CODES:
            problem(f"{name}: чужая характеристика {code}")
        elif not R.STAT_MIN <= value <= R.STAT_MAX:
            problem(f"{name}: {code}={value} вне 1..20")
    unknown_mains = set(p["main_stats"]) - set(R.STAT_CODES)
    if unknown_mains:
        problem(f"{name}: основные характеристики вне таблицы: {unknown_mains}")
    if len(p["inventory"]) > S.INVENTORY_LIMIT:
        problem(f"{name}: в сумке {len(p['inventory'])} слотов (лимит {S.INVENTORY_LIMIT})")
    # Сумка с этапа 22 — список записей {name, uses}, и второго хранилища (gear) больше
    # нет: normalize сливает его сюда и удаляет. Оставшееся в сейве поле gear значит,
    # что файл писала старая сборка.
    if "gear" in p:
        problem(f"{name}: в сейве осталось поле gear — сохранял сервер до этапа 22")
    for item in p["inventory"]:
        if not isinstance(item, dict) or not str(item.get("name") or "").strip():
            problem(f"{name}: в сумке запись без имени: {item!r}")
            continue
        uses = item.get("uses")
        if uses is not None and not (isinstance(uses, int) and not isinstance(uses, bool)
                                     and 1 <= uses <= S.ITEM_USES_MAX):
            problem(f"{name}: у предмета {item['name']!r} заряды {uses!r}")
        if S.item_info(item["name"]) is None:
            notes.append(f"{name}: предмет {item['name']!r} вне каталога — "
                         f"поведения у него нет, только название")
    for entry in p["conditions"]:
        rounds = entry["rounds"]
        if rounds is not None and not 1 <= rounds <= S.CONDITION_ROUNDS_MAX:
            problem(f"{name}: эффект «{entry['text']}» со сроком {rounds}")

last_round = 0
for turn in data["history"]:
    number = turn.get("round", 0)
    if number <= last_round:
        problem(f"история: раунд {number} идёт после {last_round} — порядок нарушен")
    last_round = number
    strangers = set(turn.get("actions", {})) - known_names
    if strangers:
        notes.append(f"раунд {number}: заявки от отсутствующих игроков {sorted(strangers)}")

for entry in data["knowledge"]:
    strangers = set(entry["knows"]) - known_names
    if strangers:
        problem(f"журнал: запись адресована отсутствующим {sorted(strangers)}: "
                f"{entry['text'][:40]!r}")
    if entry["round"] and entry["round"] >= current_round:
        problem(f"журнал: запись из «будущего» (раунд {entry['round']} при текущем "
                f"{current_round}): {entry['text'][:40]!r}")

for event in data["events"]:
    if event["to"] and event["to"] >= current_round + 1:
        problem(f"шкала: событие «{event['title']}» заканчивается в будущем "
                f"(раунд {event['to']})")

print(f"файл: {PATH}")
print(f"раунд {current_round}, игроков {len(known_names)}, "
      f"история {len(data['history'])}, журнал {len(data['knowledge'])}, "
      f"событий {len(data['events'])}, тип сцены «{data['scene_type']}», "
      f"сложность «{data['difficulty']}»")
for note in notes:
    print("примечание:", note)
if problems:
    print(f"\nПРОБЛЕМЫ ({len(problems)}):")
    for message in problems:
        print(" !", message)
    sys.exit(1)
print("\nлогических ошибок не найдено")
