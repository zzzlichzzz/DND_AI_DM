"""Этап 52: верхний связующий слой боевой сцены вынесен в dnd/battle/scene.py.

Дословно перенесены sync_unit_speeds и apply_map_block. Первый переносит скорость
из карточки игрока в юнит на карте; второй принимает предложение модели, строит
играбельную сцену и возвращает отчёт. state.py остаётся фасадом.

Дословность доказана вне набора против снимка дерева до переноса: исходный текст
и AST обеих функций совпали, SHA-256 AST-транскрипта
7e179a76bf9016df3abaae636a2eb5f22cf107b7cc28ea37d2a5e5e168997014.
"""

import ast
import os
import subprocess
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

TMP = tempfile.mkdtemp(prefix="dnd_stage52_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import state as S  # noqa: E402
from dnd.battle import scene  # noqa: E402
from _sources import SRC  # noqa: E402

bad = []


def check(name, cond, extra=""):
    print(("  OK  " if cond else "  FAIL ") + name + ("   " + str(extra) if extra else ""))
    if not cond:
        bad.append(name)


def top_names(path):
    names = []
    for node in SRC.tree(path).body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.append(node.name)
        elif isinstance(node, ast.Assign):
            names.extend(t.id for t in node.targets if isinstance(t, ast.Name))
    return names


def import_modules(path):
    out = set()
    for node in ast.walk(SRC.tree(path)):
        if isinstance(node, ast.Import):
            out.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            prefix = "." * node.level
            if node.module:
                out.add(prefix + node.module)
            else:
                out.update(prefix + a.name for a in node.names)
    return out


ROSTER = ["sync_unit_speeds", "apply_map_block"]

print("\n=== A. состав и фасад")
check("scene.py содержит ровно две функции в порядке переноса",
      top_names("dnd/battle/scene.py") == ROSTER, top_names("dnd/battle/scene.py"))
check("фасад state видит те же объекты",
      all(getattr(S, n) is getattr(scene, n) for n in ROSTER))
check("обе функции объявлены ровно один раз во всём пакете",
      all(SRC.defs(n) == 1 for n in ROSTER))
check("дом обеих функций — dnd/battle/scene.py",
      all(SRC.module_of(n) == "dnd/battle/scene.py" for n in ROSTER))
state_defs = {n.name for n in SRC.tree("dnd/state.py").body if isinstance(n, ast.FunctionDef)}
check("state.py не содержит повторных объявлений", not set(ROSTER) & state_defs,
      sorted(set(ROSTER) & state_defs))
facade = {n.targets[0].id for n in SRC.tree("dnd/state.py").body
          if isinstance(n, ast.Assign) and len(n.targets) == 1
          and isinstance(n.targets[0], ast.Name) and isinstance(n.value, ast.Attribute)
          and getattr(n.value.value, "id", "") == "scene"
          and n.value.attr == n.targets[0].id}
check("фасад присваиванием ровно для двух имён", facade == set(ROSTER), facade)

print("\n=== B. верхний слой без зависимости вверх")
deps = import_modules("dnd/battle/scene.py")
check("scene зависит ровно от combat, field и stats",
      deps == {".combat", ".field", ".stats"}, sorted(deps))
check("scene не импортирует state, server, parse или prompt",
      not [d for d in deps if any(x in d for x in ("state", "server", "parse", "prompt"))])
check("вызовы карты замкнуты на прежние нижние механики",
      {"_free_cell_away", "enemy_stats", "carve_paths", "clear_breathing_room"}
      <= SRC.calls_in("apply_map_block"), sorted(SRC.calls_in("apply_map_block")))
check("синхронизация скорости спрашивает только player_speed",
      "player_speed" in SRC.calls_in("sync_unit_speeds"),
      sorted(SRC.calls_in("sync_unit_speeds")))
for name in ("clean_battle", "clean_fallen", "normalize"):
    check("%s остался в state.py" % name,
          SRC.module_of(name) == "dnd/state.py", SRC.module_of(name))

print("\n=== C. плоский запуск")
code = (
    "import battle.scene as scene, state; "
    "b=state.default_battle(); b['units']['Герой']={'pos':[1,10],'speed':1,'is_player':True}; "
    "s={'players':{'Герой':state.new_player()},'battle':b}; "
    "print(state.apply_map_block is scene.apply_map_block, scene.sync_unit_speeds(s))"
)
p = subprocess.run([sys.executable, "-X", "utf8", "-c", code], cwd=os.path.join(ROOT, "dnd"),
                   capture_output=True, env=dict(os.environ, PYTHONIOENCODING="utf-8"))
out = p.stdout.decode("utf-8", errors="replace").strip()
check("плоский импорт жив и фасад тождествен", p.returncode == 0 and out == "True ['Герой']",
      (p.returncode, out, p.stderr.decode("utf-8", errors="replace")[-200:]))

print("\n=== D. sync_unit_speeds через фасад")
plain = S.new_player()
heavy = S.new_player()
heavy["stats"] = {"СИЛ": 8, "ЛОВ": 10, "ТЕЛ": 10, "ИНТ": 10, "МДР": 10, "ХАР": 10}
heavy["inventory"] = [{"name": "кольчуга", "equipment": "доспех"}]
heavy["equipped"] = {"доспех": "кольчуга"}
state = {"players": {"Аня": plain, "Бор": heavy},
         "battle": {"units": {
             "Аня": {"pos": [1, 1], "speed": 1, "is_player": True},
             "Бор": {"pos": [1, 2], "speed": 6, "is_player": True},
             "Гоблин": {"pos": [8, 8], "speed": 6, "is_player": False},
         }}}
changed = S.sync_unit_speeds(state)
check("обновлены только изменившиеся игроки", changed == ["Аня", "Бор"], changed)
check("обычная и штрафная скорости записаны в юниты",
      state["battle"]["units"]["Аня"]["speed"] == S.BATTLE_DEFAULT_SPEED
      and state["battle"]["units"]["Бор"]["speed"] == S.BATTLE_DEFAULT_SPEED - 2)
check("повтор идемпотентен", S.sync_unit_speeds(state) == [])
check("битые оболочки дают пустой результат",
      S.sync_unit_speeds(None) == [] and S.sync_unit_speeds({}) == [])

print("\n=== E. apply_map_block через фасад")
battle = S.default_battle()
battle["width"] = battle["height"] = 15
battle["units"] = {"Герой": {"pos": [1, 7], "speed": 6, "is_player": True}}
proposal = {
    "width": 20, "height": 20,
    "walls": [[3, 3], [3, 4], [1, 7], [99, 99]],
    "terrain": {"вода": [[4, 4], [99, 99]]},
    "enemies": [
        {"name": "Гоблин", "pos": [8, 7]},
        {"name": "Гоблин", "pos": [30, 30], "traits": "дальний разумный"},
    ],
}
report = S.apply_map_block(battle, proposal)
foes = {n: u for n, u in battle["units"].items() if not u.get("is_player")}
check("размер модели проигнорирован, размер сервера сохранён",
      report.get("size_ignored") == [20, 20] and (battle["width"], battle["height"]) == (15, 15),
      report)
check("игрок сохранён, стена на нём и стена за краем отвергнуты",
      "Герой" in battle["units"] and [1, 7] not in battle["walls"]
      and [99, 99] not in battle["walls"] and report["rejected"] >= 2)
check("местность принята только внутри поля",
      battle["terrain"] == {"вода": [[4, 4]]}, battle["terrain"])
check("два одноимённых врага разведены и получили боевые числа",
      set(foes) == {"Гоблин", "Гоблин 2"}
      and all(isinstance(u.get("hp"), int) and u.get("max_hp") for u in foes.values()), foes)
check("враг за краем прижат, поле готово",
      report.get("clamped") == 1 and report["ready"] and battle["ready"], report)
check("все фигуры внутри, не в стенах и связаны",
      all(0 <= u["pos"][0] < 15 and 0 <= u["pos"][1] < 15
          and u["pos"] not in battle["walls"] for u in battle["units"].values())
      and S.units_connected(battle), {n: u["pos"] for n, u in battle["units"].items()})
empty = S.default_battle()
empty_report = S.apply_map_block(empty, {"walls": [], "terrain": {}, "enemies": []})
check("пустая карта остаётся неготовой для повторной попытки модели",
      not empty_report["ready"] and not empty["ready"])
check("битый вызов возвращает нулевой отчёт без исключения",
      S.apply_map_block(None, None) == {"width": 0, "height": 0, "walls": 0,
                                       "terrain": 0, "enemies": 0,
                                       "rejected": 0, "moved": 0})

print("\nэтап 52: провалено: %d%s" % (len(bad), "" if bad else " — все проверки прошли"))
sys.exit(1 if bad else 0)
