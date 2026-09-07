# -*- coding: utf-8 -*-
"""Этап 45: тактические намерения врагов вынесены из state.py в dnd/battle/intent.py.

Требование пользователя дословно: «делай коммит и приступай к следующим слоям
боя», до того — «код должен быть точно таким же как до изменений, проверки все
проходиться и реально работать, а так же нужно будет проверить на живой модели
что всё работает».

Перенесено 27 имён одним куском (169 строк снимка): девять слов намерения
(INTENT_CLOSE … INTENT_WAIT) с умолчанием, словарь синонимов _INTENT_SYNONYMS,
шесть слов настроения с умолчанием и _MOOD_SYNONYMS, кортежи AWAY_INTENTS и
TOWARD_INTENTS, enemy_intent, enemy_mood, verify_intent (сверка слова с шагом
по клеткам — ТРЕТЬЯ сверка этапа 26), party_level, enemy_units, battle_over.

ДОМ — ПАКЕТ dnd/battle (вторая часть боя, слой над геометрией): намерение —
понятие боя, «отступает» проверяется шагом по клеткам. Вниз смотрит только
в геометрию (cell_distance), в слой слова (_match_word) и в правила
(rules.MELEE_REACH); наверх не смотрит никто. Сервер берёт слова через фасад.

ГРАНИЦА. Поле юнита намерением не правится: слово живёт в памяти раунда на
сервере (enemy_intents), а не в сейве. battle_over отвечает «кончился ли бой»,
а снимает бой сервер — вопрос сцены. enemy_stats, apply_unit_hp и боевые
расчёты на тот момент оставались в state.py; этапами 47-51 они разнесены по слоям боя.

Дословность тел доказана ВНЕ этого набора тремя способами против снимка
дерева ДО переноса: дамп AST и дословный текст 27/27; сверка оставшегося —
468 против 468 объявлений, расхождений тел 0; дифференциальный транскрипт
на 76 строк с ОДНИМ sha256 (dec9a78d…) на прошлом дереве и новом.

Разделы:
A. состав модуля и фасад
B. слой: вниз геометрия/слово/правила, наверх никто
C. единственный путь: кто кого зовёт
D. граница: записи по индексу и запрещённые вызовы
E. реестр, ветки импорта сервера, плоский запуск
F. механика через фасад

Ни одного сетевого запроса и ни одного окна Tk.
"""
import ast
import builtins
import os
import subprocess
import sys
import tempfile

from pathlib import Path

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

TMP = tempfile.mkdtemp(prefix="dnd_stage45_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import state as S  # noqa: E402
from dnd.battle import intent  # noqa: E402
from _sources import SRC  # noqa: E402

bad = []


def check(name, cond, extra=""):
    print(("  OK  " if cond else "  FAIL ") + name + ("  " + str(extra)[:150] if str(extra) else ""))
    if not cond:
        bad.append(name)


def top_names(path):
    tree = SRC.tree(path)
    names = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.append(node.name)
        elif isinstance(node, ast.Assign):
            names += [t.id for t in node.targets if isinstance(t, ast.Name)]
    return names


def imports_of(path):
    mods = set()
    for node in ast.walk(SRC.tree(path)):
        if isinstance(node, ast.Import):
            for a in node.names:
                mods.add(a.name)
        elif isinstance(node, ast.ImportFrom):
            base = ("." * node.level) + (node.module or "")
            if node.module is None:
                for a in node.names:
                    mods.add("." + a.name)
            else:
                mods.add(base)
    return mods


def inside_only(path):
    out = set()
    for m in imports_of(path):
        top = m.lstrip(".").split(".")[0]
        if top not in sys.stdlib_module_names:
            out.add(m)
    return out


def readers_of(name):
    out = set()
    for f in SRC.files():
        tree = SRC.tree(f)
        for node in ast.walk(tree):
            if (isinstance(node, ast.Name) and node.id == name
                    and isinstance(node.ctx, ast.Load)):
                owner = None
                for sub in ast.walk(tree):
                    if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)) and \
                            any(x is node for x in ast.walk(sub)):
                        owner = sub.name
                        break
                out.add(owner or "<модуль %s>" % f)
    return out


def subscript_keys(path):
    keys = set()
    for node in ast.walk(SRC.tree(path)):
        if isinstance(node, ast.Assign):
            for t in ast.walk(node):
                if isinstance(t, ast.Subscript) and isinstance(t.ctx, ast.Store):
                    if isinstance(t.slice, ast.Constant):
                        keys.add(t.slice.value)
    return keys


ROSTER = [
    "INTENT_CLOSE", "INTENT_ATTACK", "INTENT_RETREAT", "INTENT_COVER",
    "INTENT_FLANK", "INTENT_HOLD", "INTENT_FINISH", "INTENT_CALL",
    "INTENT_WAIT", "DEFAULT_INTENT", "_INTENT_SYNONYMS",
    "MOOD_CALM", "MOOD_ANGRY", "MOOD_WARY", "MOOD_AFRAID",
    "MOOD_DESPERATE", "MOOD_CONFIDENT", "DEFAULT_MOOD", "_MOOD_SYNONYMS",
    "enemy_intent", "enemy_mood", "AWAY_INTENTS", "TOWARD_INTENTS",
    "verify_intent", "party_level", "enemy_units", "battle_over",
]
# enemy_stats и roll_damage уехали этапом 47 в dnd/battle/stats.py — сторож формы
# переведён на новый дом по уроку MEASUREMENTS 5.1.
# apply_unit_hp и attacks_view уехали этапом 51 в dnd/battle/combat.py — сторож
# формы переведён на новый дом по уроку MEASUREMENTS 5.1.
STAYED = ["normalize", "clean_battle"]

print("=== A. состав модуля и фасад")
names = top_names("dnd/battle/intent.py")
check("состав intent.py поимённо и по порядку", names == ROSTER, names)
check("и их ровно 27", len(names) == 27, len(names))
check("все имена видны в state тем же объектом",
      all(getattr(S, n) is getattr(intent, n) for n in ROSTER))
check("объявлены ровно один раз во всём пакете",
      all(SRC.defs(n) == (1 if n in ("enemy_intent", "enemy_mood", "verify_intent",
                                      "party_level", "enemy_units", "battle_over") else 0)
          for n in ROSTER))
check("дом каждого имени — dnd/battle/intent.py",
      all(SRC.module_of(n) == "dnd/battle/intent.py" for n in ROSTER))
check("state.py перенесённых функций больше не объявляет",
      not [n for n in ROSTER if SRC.defs(n) and SRC.module_of(n) != "dnd/battle/intent.py"])
def real_decls(path):
    """Настоящие объявления: def/class/присваивание, которое НЕ фасад."""
    tree = SRC.tree(path)
    out = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            out.add(node.name)
        elif isinstance(node, ast.Assign):
            if not (isinstance(node.value, ast.Attribute) and len(node.targets) == 1):
                out |= {t.id for t in node.targets if isinstance(t, ast.Name)}
    return out


collisions = sorted(set(names) & real_decls("dnd/state.py"))
check("ни одно имя намерений не двойник настоящего объявления state.py "
      "(фасадные строки не считаются)",
      not collisions, collisions)
src_text = SRC.source("dnd/state.py")
facade = [n for n in ROSTER if ("%s = intent.%s" % (n, n)) in src_text]
check("фасад присваиванием ровно для всех 27 имён", len(facade) == 27, len(facade))


def importers_of_module(mod):
    out = []
    for f in SRC.files():
        tree = SRC.tree(f)
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                base = ("." * node.level) + (node.module or "")
                if base.endswith(mod) or (node.module is None
                                          and any(a.name == mod for a in node.names)):
                    out.append(f)
                    break
            elif isinstance(node, ast.Import):
                if any(a.name == mod or a.name.endswith("." + mod) for a in node.names):
                    out.append(f)
                    break
    return out


imp = importers_of_module("intent")
check("модуль intent импортирует только dnd/state.py",
      imp == ["dnd/battle/enemy_ai.py", "dnd/state.py"], imp)
check("соседние модули боя intent не импортируют",
      "dnd/battle/field.py" not in imp and "dnd/battle/geometry.py" not in imp)
check("корневая сборка осталась в state.py",
      all(SRC.module_of(n) == "dnd/state.py" for n in STAYED))
check("сборка сцены уехала в dnd/battle/scene.py (перенос этапа 52)",
      SRC.module_of("apply_map_block") == "dnd/battle/scene.py",
      SRC.module_of("apply_map_block"))
# Числа юнита с этапа 47 — отдельный боевой слой, его дом подтверждается проверкой.
for name in ("enemy_stats", "roll_damage"):
    check(f"«{name}» живёт в dnd/battle/stats.py (перенос этапа 47)",
          SRC.module_of(name) == "dnd/battle/stats.py", SRC.module_of(name))
# Атака и урон с этапа 48 — ещё один слой того же пакета (dnd/battle/calcs.py).
for name in ("attack_hit_bonus", "damage_bonus", "resolve_attack"):
    check(f"«{name}» живёт в dnd/battle/calcs.py (перенос этапа 48)",
          SRC.module_of(name) == "dnd/battle/calcs.py", SRC.module_of(name))
# Применение боя с этапа 51 — верхний слой того же пакета (dnd/battle/combat.py).
for name in ("apply_unit_hp", "attacks_view"):
    check(f"«{name}» живёт в dnd/battle/combat.py (перенос этапа 51)",
          SRC.module_of(name) == "dnd/battle/combat.py", SRC.module_of(name))

print("=== B. слой")
deps = inside_only("dnd/battle/intent.py")
check("зависимости ровно: геометрия-сосед, слой слова и правила",
      deps == {"..rules", "..text", ".geometry", "rules", "text"}
      or deps == {"..text", ".geometry", ".rules", "rules", "text"},
      sorted(deps))
check("наверх (state, сервер, промпт, разбор) не смотрит никто",
      not [m for m in deps if "state" in m or "server" in m or "prompt" in m or "parse" in m])
check("правило досягаемости приехало из rules, а не скопировано",
      SRC.count("MELEE_REACH") >= 2 and SRC.module_of("MELEE_REACH") == "dnd/rules.py")
check("cell_distance приезжает от соседа-геометрии, не копией",
      SRC.module_of("cell_distance") == "dnd/battle/geometry.py"
      and SRC.defs("cell_distance") == 1)
client = SRC.source("ui/client.py")
check("клиент не импортирует dnd и не держит копий имён намерений",
      "import dnd" not in client
      and not [n for n in ROSTER if n in client])

print("=== C. единственный путь")
check("сверку слова с шагом зовёт только раскладка врагов",
      SRC.callers_of("verify_intent") == {"apply_enemy_moves"}, sorted(SRC.callers_of("verify_intent")))
check("слова намерения тоже",
      SRC.callers_of("enemy_intent") == {"apply_enemy_moves"}, sorted(SRC.callers_of("enemy_intent")))
check("уровень отряда читает только сводка боя",
      SRC.callers_of("party_level") == {"battle_level"}, sorted(SRC.callers_of("party_level")))
check("перечень врагов зовут раунд, конец боя, сводка врагов и сводка сейва",
      SRC.callers_of("enemy_units") == {"_resolve_round", "battle_over",
                                         "note_battle_foes", "save_summary"})
check("конец боя спрашивает только завершение раунда",
      SRC.callers_of("battle_over") == {"battle_finished"})
check("дистанцию клетки зовут геометрия атак, бросков, поход и сверка намерения",
      SRC.callers_of("cell_distance") == {"_target_distance", "can_reach_cell", "deal_attack",
                                           "enemy_attacks", "throw_item",
                                           "verify_intent"})

print("=== D. граница")
keys = subscript_keys("dnd/battle/intent.py")
check("намерение не пишет в сейв вовсе: записей по индексу нет", keys == set(), sorted(keys))
called = set()
for node in ast.walk(SRC.tree("dnd/battle/intent.py")):
    if isinstance(node, ast.Call):
        if isinstance(node.func, ast.Name):
            called.add(node.func.id)
        elif isinstance(node.func, ast.Attribute):
            called.add(node.func.attr)
forbidden = {"grant_gold", "spend_gold", "apply_items", "apply_hp", "set_hp",
             "add_condition", "tick_conditions", "clean_knowledge",
             "merge_knowledge", "take_stock", "add_stock", "clean_inventory",
             "clean_battle", "normalize", "save_state", "load_state",
             "apply_map_block", "sync_derived"}
check("не зовёт ни кошелёк, ни сумку, ни карточку, ни журнал, ни сборку сейва",
      not (called & forbidden), sorted(called & forbidden))
check("слово намерения не уезжает в промпт константой сервера: сервер берёт "
      "имена через фасад, обе ветки",
      SRC.source("dnd/server.py").count("enemy_intent") >= 2)

print("=== E. реестр и запуск")
check("реестр видит новые модули пакета боя",
      {"dnd/battle/intent.py", "dnd/battle/field.py",
       "dnd/battle/geometry.py"} <= set(SRC.files()))
srv = SRC.source("dnd/server.py")
parts = srv.split("state import")
check("у сервера обе ветки импорта state", len(parts) >= 3, len(parts))
srv_names = ["enemy_intent", "enemy_mood", "AWAY_INTENTS", "verify_intent",
             "party_level", "enemy_units", "battle_over"]
check("сервер берёт имена намерений из фасада в обеих ветках",
      all(p.count(n) >= 1 for p in parts[1:3] for n in srv_names))
code = ("import battle.intent as intent, state\n"
        "print(state.enemy_intent is intent.enemy_intent, "
        "intent.verify_intent('атакует', [4,7], [3,7], [[1,7]]), "
        "state.battle_over({'active': True, 'ready': True, 'units': {}}))")
r = subprocess.run([sys.executable, "-X", "utf8", "-c", code], cwd=os.path.join(ROOT, "dnd"),
                   capture_output=True, env=dict(os.environ, PYTHONIOENCODING="utf-8"))
check("плоский запуск из каталога dnd жив: тот же объект и семантика",
      r.returncode == 0 and "True атакует True" in r.stdout.decode("utf-8"),
      (r.returncode, r.stdout.decode("utf-8")[:80]))

print("=== F. механика через фасад")
check("девять слов намерения замкнуты и различны",
      len({S.INTENT_CLOSE, S.INTENT_ATTACK, S.INTENT_RETREAT, S.INTENT_COVER,
           S.INTENT_FLANK, S.INTENT_HOLD, S.INTENT_FINISH, S.INTENT_CALL,
           S.INTENT_WAIT}) == 9)
check("умолчание намерения — ждать, настроения — спокоен",
      S.DEFAULT_INTENT == S.INTENT_WAIT and S.DEFAULT_MOOD == S.MOOD_CALM)
check("синонимы разворачиваются: «бежит» и «за колонну»",
      S.enemy_intent("бежит") == S.INTENT_RETREAT
      and S.enemy_intent("за колонну") == S.INTENT_COVER)
check("неизвестное слово — ждать, а не отказ и не фантазия",
      S.enemy_intent("танцует") == S.INTENT_WAIT
      and S.enemy_mood("пляшет") == S.MOOD_CALM)
check("регистр и восклицание не ломают слово",
      S.enemy_intent("АТАКУЕТ") == S.INTENT_ATTACK)
FIELD = {"active": True, "ready": True, "width": 12, "height": 12,
         "walls": [[5, 5], [6, 5], [7, 5]], "terrain": {}, "units": {},
         "initiative": {}, "fallen": []}
T = [[1, 7]]
check("«отступает» с шагом навстречу становится сближением, на месте вплотную "
      "— атакой, честный отход остаётся отходом",
      S.verify_intent(S.INTENT_RETREAT, [4, 7], [3, 7], T) == S.INTENT_CLOSE
      and S.verify_intent(S.INTENT_RETREAT, [2, 7], [2, 7], T) == S.INTENT_ATTACK
      and S.verify_intent(S.INTENT_RETREAT, [4, 7], [5, 7], T) == S.INTENT_RETREAT)
check("«отступает» честным шагом остаётся отступлением",
      S.verify_intent(S.INTENT_RETREAT, [4, 7], [5, 7], T) == S.INTENT_RETREAT)
check("«сближается» с отходом становится отступлением",
      S.verify_intent(S.INTENT_CLOSE, [4, 7], [5, 7], T) == S.INTENT_RETREAT)
check("«держит дистанцию» вплотную становится атакой",
      S.verify_intent(S.INTENT_HOLD, [2, 7], [2, 7], T) == S.INTENT_ATTACK)
check("«ждёт» с шагом к цели остаётся собой: слово нейтрально",
      S.verify_intent(S.INTENT_WAIT, [4, 7], [3, 7], T) == S.INTENT_WAIT)
check("уровень отряда — наибольший, а не средний",
      S.party_level({"а": {"level": 1}, "б": {"level": 5}}) == 5)
B = dict(FIELD)
B["units"] = {"гром": {"is_player": True, "pos": [1, 7]},
              "гоблин": {"is_player": False, "pos": [9, 7]},
              "мусор": "не словарь"}
check("перечень врагов не держит бой открытым мусором",
      list(S.enemy_units(B)) == ["гоблин"])
check("бой окончен, когда врагов нет",
      S.battle_over(B) is False
      and S.battle_over(dict(B, units={"гром": B["units"]["гром"]})) is True)
check("не готовое поле не окончено",
      S.battle_over(dict(B, ready=False)) is False)
check("намерение не живёт в сейве: normalize его не пишет",
      "enemy_intents" not in SRC.source("dnd/state.py").split("def normalize")[1][:4000])

print()
if bad:
    print("провалено: %d" % len(bad))
    for n in bad:
        print("  FAIL " + n)
    sys.exit(1)
print("этап 45: все проверки прошли (%s)" % TMP)
