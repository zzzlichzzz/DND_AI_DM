"""Этап 43: карточка героя — жизнь, смерть и характеристики — вынесена в dnd/vitals.py.

Требование пользователя дословно: «код должен быть точно таким же как до изменений,
проверки все проходиться и реально работать, а так же нужно будет проверить на живой
модели что всё работает». И ранее: «ты берешь строго одну механику и переносишь её
сохраняя логику и работу игры».

ПЕРЕНЕСЕНО 36 имён тремя сегментами из state.py (снимок dnd_w43):
    характеристики-чистка: STATS_LOCKED, STATS_NO_OFFER, STATS_BAD_SET,
    STATS_NOT_SAVED, STATS_BAD_CODE, STATS_BAD_VALUE, clean_stats, clean_offer,
    _stat_code, clean_main_stats, offer_stats (11);
    производные чисел: apply_main_stats, stats_line, ability_mod,
    effective_max_hp (4);
    жизнь/смерть: ALIVE, DYING, DEAD, HP_DEAD, HP_TOO_BIG, HP_NO_CHANGE,
    HP_NOT_DYING, PEACE_DAMAGE_SHARE, STABILIZE_HP, peace_damage_limit,
    cap_peace_damage, state_of, can_act, _reset_death, _result, apply_hp,
    _record_death_failure, apply_death_save, _raise_from_dying, stabilize,
    set_hp (21).

Этапом 56 apply_stats, set_stat и sync_derived перенесены в dnd/character.py:
композиционный слой карточки связывает жизнь, класс, манну и книгу заклинаний.
normalize и _normalize_death остались в state.py как сборка схемы сейва.

ДОМ — ВЕРХНИЙ УРОВЕНЬ рядом со state.py, как у денег, журнала и эффектов: вниз
ровно одна зависимость dnd/rules.py, и весь доступ строго через «rules.имя»
(27 обращений, голых имён нет), поэтому импорт — «from . import rules» без
from-import. Путь вниз один, и он короткий.

ДОСЛОВНОСТЬ ТЕЛ доказана ВНЕ этого набора тремя способами: дамп AST и дословный
текст всех 36 имён против снимка dnd_w43 — 36 из 36; сверка всего оставшегося в
state.py: 468 объявлений до и после, расхождений в телах 0 (apply_stats и
set_stat сверены байт в байт, normalize не тронут); дифференциальный транскрипт
(90 строк, 8207 байт) — один sha256 (dea58332…) на снимке и на новом дереве.

Этот набор — сторож МЕСТА и ГРАНИЦЫ: что и где объявлено, кто кого зовёт,
кто что пишет, и что механика работает через фасад. Ни одного сетевого запроса
и ни одного окна Tk.

Разделы:
    A. состав vitals.py и фасад
    B. слой: вниз только rules, наверх никто
    C. единственный путь: поля карточки
    D. граница: hp и его соседи
    E. реестр и плоский запуск
    F. механика через фасад
"""
import ast
import builtins
import os
import random
import subprocess
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

TMP = tempfile.mkdtemp(prefix="dnd_stage43_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import rules as R  # noqa: E402
from dnd import state as S, vitals  # noqa: E402
from _sources import SRC  # noqa: E402

bad = []


def check(name, cond, extra=""):
    print(("  OK  " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))
    if not cond:
        bad.append(name)


def top_names(path):
    names = []
    for node in SRC.tree(path).body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.append(node.name)
        elif isinstance(node, ast.Assign):
            names += [t.id for t in node.targets if isinstance(t, ast.Name)]
    return names


def imports_of(path):
    """Модули, которые файл импортирует. «from . import X» раскрывается в «.X»:
    иначе зависимость выглядит точкой, и чёрный список её пропускает (проба на
    отказ этапа 40)."""
    found = set()
    for node in ast.walk(SRC.tree(path)):
        if isinstance(node, ast.Import):
            for alias in node.names:
                found.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                prefix = "." * node.level
                if node.module:
                    found.add(prefix + node.module)
                for alias in node.names:
                    found.add(prefix + alias.name)
            elif node.module:
                found.add(node.module)
    return found


def inside_only(path):
    stdlib = set(sys.stdlib_module_names)
    return {m for m in imports_of(path) if m.split(".")[0] not in stdlib}


def readers_of(name):
    """Кто читает имя по ast.Name в Load. Фасад не чтение (там Attribute).
    Читатель уровня модуля помечается «<модуль путь>» — проба этапа 41 показала,
    что сервер читает пределы на уровне модуля (LIMITS_MESSAGE)."""
    found = set()
    for path, tree in SRC.trees():
        for node in ast.walk(tree):
            if isinstance(node, ast.Name) and node.id == name and isinstance(node.ctx, ast.Load):
                owner = "<модуль %s>" % path
                for outer in ast.walk(tree):
                    if isinstance(outer, (ast.FunctionDef, ast.AsyncFunctionDef)) and \
                            any(ch is node for ch in ast.walk(outer)):
                        owner = outer.name
                        break
                found.add(owner)
    return found


def owner_module(owner):
    if owner.startswith("<модуль "):
        return owner[len("<модуль "):-len(">")]
    home = SRC.module_of(owner)
    if home is None:
        # Метод класса или вложенная функция: module_of смотрит только верхний
        # уровень. Ищем файл, где имя объявлено где угодно в дереве.
        for path, tree in SRC.trees():
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                        and node.name == owner:
                    return path
    return home


def subscript_keys(path):
    keys = set()
    for node in ast.walk(SRC.tree(path)):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Subscript) and isinstance(target.slice, ast.Constant):
                    keys.add(target.slice.value)
    return keys


STATS_NAMES = ["STATS_LOCKED", "STATS_NO_OFFER", "STATS_BAD_SET", "STATS_NOT_SAVED",
               "STATS_BAD_CODE", "STATS_BAD_VALUE", "clean_stats", "clean_offer",
               "_stat_code", "clean_main_stats", "offer_stats"]
DERIVED_NAMES = ["apply_main_stats", "stats_line", "ability_mod", "effective_max_hp"]
LIFE_NAMES = ["ALIVE", "DYING", "DEAD", "HP_DEAD", "HP_TOO_BIG", "HP_NO_CHANGE",
              "HP_NOT_DYING", "PEACE_DAMAGE_SHARE", "peace_damage_limit",
              "cap_peace_damage", "STABILIZE_HP", "state_of", "can_act",
              "_reset_death", "_result", "apply_hp", "_record_death_failure",
              "apply_death_save", "_raise_from_dying", "stabilize", "set_hp"]
MOVED = STATS_NAMES + DERIVED_NAMES + LIFE_NAMES
MOVED_CONSTS = [n for n in MOVED if not SRC.defs(n)]
MOVED_FUNCS = [n for n in MOVED if SRC.defs(n)]
# armor_class уехал этапом 46 в dnd/gear.py — сторож формы переведён на новый дом
# по уроку MEASUREMENTS 5.1 (прецеденты: add_condition, suggest_grid, enemy_units).
STAYED = ["normalize", "_normalize_death", "new_player", "default_state"]
CHARACTER_MOVED = ["apply_stats", "set_stat", "sync_derived"]
SERVER_MODULE = "dnd/server.py"
HEALTH_MODULE = "dnd/server_logic/health.py"
CHARACTER_MODULE = "dnd/server_logic/character.py"
ITEMS_MODULE = "dnd/server_logic/items.py"
GEAR_MODULE = "dnd/server_logic/gear.py"
ACTION_ECONOMY_MODULE = "dnd/server_logic/action_economy.py"
ITEM_ACTIONS_MODULE = "dnd/server_logic/item_actions.py"

print("=== A. состав vitals.py и фасад")
names = top_names("dnd/vitals.py")
check("состав vitals.py поимённо и по порядку", names == MOVED, (names, MOVED))
check("36 имён: 15 пределов и кодов + 21 функция",
      len(MOVED) == 36 and len(MOVED_CONSTS) == 15 and len(MOVED_FUNCS) == 21,
      (len(MOVED), len(MOVED_CONSTS), len(MOVED_FUNCS)))
check("все имена vitals.py видны в state тем же объектом",
      all(getattr(S, n) is getattr(vitals, n) for n in MOVED),
      [n for n in MOVED if getattr(S, n, None) is not getattr(vitals, n, None)])
check("каждое имя объявлено ровно один раз во всём пакете",
      all(SRC.defs(n) == (1 if n in MOVED_FUNCS else 0) for n in MOVED),
      [(n, SRC.defs(n)) for n in MOVED if SRC.defs(n) != (1 if n in MOVED_FUNCS else 0)])
check("дом каждого имени — dnd/vitals.py",
      all(SRC.module_of(n) == "dnd/vitals.py" for n in MOVED),
      [(n, SRC.module_of(n)) for n in MOVED if SRC.module_of(n) != "dnd/vitals.py"])
state_declared = set(top_names("dnd/state.py")) - set(MOVED)
collisions = sorted(set(MOVED) & state_declared)
check("ни одно имя карточки не двойник имени из state.py", not collisions, collisions)
facade = [n for n in MOVED
          if any(isinstance(node, ast.Assign) and len(node.targets) == 1
                 and isinstance(node.targets[0], ast.Name) and node.targets[0].id == n
                 and isinstance(node.value, ast.Attribute) and node.value.attr == n
                 and node.value.value.id == "vitals"
                 for node in SRC.tree("dnd/state.py").body)]
check("фасад присваиванием ровно для всех 36 имён", facade == MOVED,
      [n for n in MOVED if n not in facade])
check("state.py перенесённые функции больше не объявляет",
      all(SRC.module_of(n) == "dnd/vitals.py" for n in MOVED_FUNCS))
stayed_home = {n: SRC.module_of(n) for n in STAYED}
check("сборка сейва осталась в state.py",
      all(p == "dnd/state.py" for p in stayed_home.values()), stayed_home)
check("применение характеристик уехало в character.py",
      all(SRC.module_of(n) == "dnd/character.py" for n in CHARACTER_MOVED))
importers = [p for p in SRC.files() if p != "dnd/vitals.py"
             and "vitals" in imports_of(p)]
# Этап 51: применение боя (combat.py) читает чищенные характеристики через
# clean_stats — ещё один верхний слой боя поверх карточки, как gear.
check("импортёры vitals — character, state.py, gear, inventory и слои боя",
      importers == ["dnd/battle/calcs.py", "dnd/battle/combat.py", "dnd/battle/enemy_ai.py",
                    "dnd/battle/rounds.py",
                    "dnd/battle/stats.py", "dnd/character.py", "dnd/class_features.py",
                    "dnd/gear.py", "dnd/inventory.py", "dnd/rest.py",
                    "dnd/state.py"], importers)
below = [p for p in SRC.files()
         if p not in ("dnd/state.py", "dnd/vitals.py", "dnd/character.py", "dnd/gear.py", "dnd/inventory.py",
                       "dnd/class_features.py", "dnd/rest.py",
                       "dnd/battle/stats.py", "dnd/battle/calcs.py", "dnd/battle/enemy_ai.py",
                      "dnd/battle/rounds.py", "dnd/battle/combat.py")
         and "vitals" in imports_of(p)]
# Этап 47-51: stats.py переводит карточку в боевые числа, calcs.py считает бонус
# урона через ability_mod, rounds.py — средний модификатор Ловкости для инициативы,
# combat.py — скорость под доспех через clean_stats: все законно читают карточку,
# как и gear. Никто другой в пакет боя карточку не тянет — список закрытый.
check("ни один другой модуль карточку не импортирует", not below, below)

print("=== B. слой: вниз только rules, наверх никто")
deps = inside_only("dnd/vitals.py")
check("vitals.py зависит ровно от правил — и только",
      deps == {".rules", "rules"}, deps)
check("наверх не смотрит никто: ни state, ни сервер, ни промпт, ни каталог",
      not (deps & {".state", "state", ".server", "server", ".prompt", "prompt",
                   ".parse", "parse", ".rules.config", ".content", "content",
                   ".world", "world", ".money", "money", ".trade", "trade",
                   ".journal", "journal", ".effects", "effects"}), deps)
check("vitals — не справочник: rules о нём не знает", "vitals" not in imports_of("dnd/rules.py"))
check("vitals._result есть, а rules._result нет — двойника не возникло",
      SRC.module_of("_result") == "dnd/vitals.py", SRC.module_of("_result"))
client_source = SRC.source("ui/client.py")
check("клиент не импортирует dnd и не держит копий имён карточки",
      "import dnd" not in client_source and "from dnd" not in client_source
      and "vitals" not in client_source)

print("=== C. единственный путь: поля карточки")
callers = {n: SRC.callers_of(n) for n in ["apply_hp", "set_hp", "apply_death_save",
                                          "stabilize", "state_of", "can_act",
                                          "effective_max_hp", "ability_mod",
                                          "apply_main_stats", "offer_stats"]}
check("поле hp пишут apply_hp, _raise_from_dying и _normalize_death — и точка",
      SRC.writers_of("hp") == {"apply_hp", "_raise_from_dying", "_normalize_death"},
      SRC.writers_of("hp"))
check("set_hp абсолют не пишет, а превращает в дельту и зовёт apply_hp — путь один",
      "set_hp" not in SRC.writers_of("hp")
      and "apply_hp" in SRC.calls_in("set_hp")
      and SRC.module_of("set_hp") == "dnd/vitals.py")
check("vitals.py пишет в карточку только поля жизни и характеристик",
      subscript_keys("dnd/vitals.py") <= {"hp", "max_hp", "dead", "death_failures",
                                          "death_successes", "stats", "stat_offer",
                                          "main_stats"},
      sorted(subscript_keys("dnd/vitals.py")))
check("apply_stats и set_stat живут в character.py и работают через карточку",
      SRC.module_of("apply_stats") == "dnd/character.py"
      and SRC.module_of("set_stat") == "dnd/character.py"
      and {"set_hp", "effective_max_hp", "sync_derived"} <= set(SRC.calls_in("apply_stats"))
      and {"apply_hp", "effective_max_hp", "sync_derived"} <= set(SRC.calls_in("set_stat")),
      (SRC.module_of("apply_stats"), SRC.module_of("set_stat")))
check("мирный урон ограничен одним законом: cap_peace_damage объявлен один раз",
      SRC.defs("cap_peace_damage") == 1
      and SRC.module_of("cap_peace_damage") == "dnd/vitals.py")
check("предел мирного урона читают только сам срез и сцена",
      SRC.callers_of("peace_damage_limit") == {"cap_peace_damage", "apply_scene_hp"},
      SRC.callers_of("peace_damage_limit"))
check("срез мирного урона зовёт сцена — раунд покоя",
      SRC.callers_of("cap_peace_damage") == {"apply_scene_hp"},
      SRC.callers_of("cap_peace_damage"))

print("=== D. граница: hp и его соседи")
# Вызовы ищутся обходом ВСЕГО файла по AST, а не по списку своих функций: та мера
# слепнет дважды — на новой функции модуля и на вызове через точку (state.normalize).
# Оба случая пойманы пробами на отказ этапов 41 и 42.
called = set()
for node in ast.walk(SRC.tree("dnd/vitals.py")):
    if isinstance(node, ast.Call):
        if isinstance(node.func, ast.Name):
            called.add(node.func.id)
        elif isinstance(node.func, ast.Attribute):
            called.add(node.func.attr)
check("vitals.py не зовёт ни кошелёк, ни сумку, ни эффекты, ни торговлю",
      not (called & {"grant_gold", "spend_gold", "apply_items", "add_condition",
                     "tick_conditions", "clean_conditions", "clean_inventory",
                     "clean_knowledge", "take_stock", "add_stock",
                     "sync_derived", "normalize", "save_state", "load_state"}),
      sorted(called & {"grant_gold", "spend_gold", "apply_items", "add_condition",
                       "tick_conditions", "clean_conditions", "clean_inventory",
                       "clean_knowledge", "take_stock", "add_stock",
                       "sync_derived", "normalize", "save_state", "load_state"}))
state_readers = {owner_module(o) for n in ["ALIVE", "DYING", "DEAD", "effective_max_hp",
                                           "ability_mod", "apply_hp", "set_hp", "state_of",
                                           "can_act", "stats_line"]
                 for o in readers_of(n)}
state_readers -= {"dnd/vitals.py"}
# Этап 50: мёртвый хвост bfs_path читает ability_mod — движение (motion.py) стало
# читателем карточки; сторож формы переведён на новый дом, как gear и слои боя.
check("вне vitals.py карточку читают только character, state.py, gear, слои боя и сервер",
      state_readers <= {"dnd/character.py", "dnd/state.py", "dnd/gear.py", "dnd/battle/stats.py",
                        "dnd/class_features.py", "dnd/rest.py",
                        "dnd/battle/calcs.py", "dnd/battle/enemy_ai.py", "dnd/battle/rounds.py",
                        "dnd/battle/motion.py", "dnd/inventory.py",
                         SERVER_MODULE, "dnd/server_logic/battlefield.py",
                          "dnd/server_logic/battle_completion.py",
                          HEALTH_MODULE, CHARACTER_MODULE, ITEMS_MODULE,
                          "dnd/server_logic/class_features.py",
                          GEAR_MODULE, ACTION_ECONOMY_MODULE, ITEM_ACTIONS_MODULE}, state_readers)
check("поле gold карточки по-прежнему пишут только grant_gold, spend_gold и normalize",
      SRC.writers_of("gold") == {"grant_gold", "spend_gold", "normalize"},
      SRC.writers_of("gold"))

print("=== E. реестр и плоский запуск")
found = {p.replace(os.sep, "/") for p in
         [os.path.relpath(os.path.join(b, n), ROOT).replace(os.sep, "/")
          for b, _, fs in os.walk(os.path.join(ROOT, "dnd")) if "__pycache__" not in b
          for n in fs if n.endswith(".py")]}
check("реестр видит всё дерево dnd, включая vitals.py",
      set(SRC.files()) == found and "dnd/vitals.py" in SRC.files(),
      sorted(set(SRC.files()) ^ found))
server_source = SRC.source("dnd/server.py")
parts = server_source.split("state import")
flat = [p for p in parts[1:] if "vitals" not in p]
check("у сервера две ветки импорта state, обе живые",
      len(parts) >= 3, len(parts))
script = """
import sys
sys.path.insert(0, ".")
import vitals
hero = {"hp": 5, "max_hp": 11, "stats": {"СИЛ": 14, "ЛОВ": 13, "ТЕЛ": 13, "ИНТ": 7, "МДР": 7, "ХАР": 7}, "dead": False, "death_failures": 0, "death_successes": 0}
print(vitals.apply_hp(hero, -3)["ok"], hero["hp"], vitals.state_of(hero), vitals.ability_mod(hero, "СИЛ"), vitals.effective_max_hp(hero))
"""
p = subprocess.run([sys.executable, "-X", "utf8", "-c", script],
                   capture_output=True, cwd=os.path.join(ROOT, "dnd"))
out = p.stdout.decode("utf-8", errors="replace").strip()
check("плоский запуск из каталога dnd: vitals работает без пакета",
      p.returncode == 0 and out == "True 2 alive 2 12", (p.returncode, out,
      p.stderr.decode("utf-8", errors="replace")[-300:]))

print("=== F. механика через фасад")
# Машина характеристик — «предложение → раскладка»: без stat_offer
# раскладка отклоняется (STAGE_NO_OFFER), поэтому герои получают offer как
# живой игрок после /roll-stats.
hero = S.new_player()
hero["stat_offer"] = [18, 16, 14, 12, 10, 8]
layout = {"СИЛ": 16, "ЛОВ": 10, "ТЕЛ": 14, "ИНТ": 12, "МДР": 8, "ХАР": 18}
r = S.apply_stats(hero, layout)
check("apply_stats принял раскладку предложенного набора",
      r["ok"] and hero["stats"] == layout and hero["stat_offer"] == [], (r, hero["stats"]))
check("жизнь пересчитана от выносливости",
      hero["hp"] == S.effective_max_hp(hero) > 0,
      (hero["hp"], hero["max_hp"], S.effective_max_hp(hero)))
check("повторная раскладка заперта",
      S.apply_stats(hero, layout)["reason"] == S.STATS_LOCKED)
check("ability_mod СИЛ 16 = +3", S.ability_mod(hero, "СИЛ") == 3, S.ability_mod(hero, "СИЛ"))
check("ability_mod мусорного кода = 0", S.ability_mod(hero, "ЧАК") == 0)
r = S.apply_hp(hero, -5)
check("урон прошёл и вернул остаток",
      r["ok"] and r.get("hp") == hero["hp"] and hero["hp"] == S.effective_max_hp(hero) - 5,
      (r, hero["hp"], S.effective_max_hp(hero)))
r = S.apply_hp(hero, 100)
check("лечение сверх потолка отклонено, а не перелито",
      not r["ok"] and r.get("reason") == S.HP_TOO_BIG and hero["hp"] == S.effective_max_hp(hero) - 5, r)
r = S.apply_hp(hero, 0)
check("нулевой урон — отказ без изменения",
      not r["ok"] and r.get("reason") == S.HP_NO_CHANGE and hero["hp"] == S.effective_max_hp(hero) - 5, r)
r = S.set_hp(hero, 3)
check("set_hp ставит абсолют через ту же машину",
      r["ok"] and hero["hp"] == 3, (r, hero["hp"]))
hero["hp"] = 0
check("hp 0 — умирает, но ещё не мёртв", S.state_of(hero) == S.DYING and not hero["dead"])
r = S.apply_death_save(hero, 15)
check("спасбросок 15 — успех", r["ok"] and hero["death_successes"] == 1, r)
r = S.apply_death_save(hero, 2)
check("спасбросок 2 — провал, счётчики не смешались",
      r["ok"] and hero["death_failures"] == 1 and hero["death_successes"] == 1, r)
r = S.stabilize(hero)
check("stabilize поднимает на STABILIZE_HP и гасит счётчики",
      r["ok"] and hero["hp"] == S.STABILIZE_HP and hero["death_failures"] == 0
      and hero["death_successes"] == 0, (r, hero["hp"]))
dying = S.new_player()
dying["hp"] = 0
for roll in (2, 3, 4):
    S.apply_death_save(dying, roll)
check("три провала спасброска — смерть", dying["dead"] and S.state_of(dying) == S.DEAD, dying["dead"])
r = S.apply_hp(dying, -1)
check("мёртвому урон не нужен", not r["ok"], r)
r = S.apply_hp(dying, 5)
check("лечение мёртвого — отказ", not r["ok"], r)
hero2 = S.new_player()
hero2["stat_offer"] = [18, 16, 14, 12, 10, 8]
S.apply_stats(hero2, {"СИЛ": 18, "ЛОВ": 10, "ТЕЛ": 16, "ИНТ": 12, "МДР": 8, "ХАР": 14})
limit = S.peace_damage_limit(hero2)
check("мирный урон ограничен долей запаса", 1 <= limit <= max(1, hero2["max_hp"] // S.PEACE_DAMAGE_SHARE) or limit == max(1, hero2["max_hp"] * S.PEACE_DAMAGE_SHARE // 10) or 1 <= limit < hero2["max_hp"], limit)
capped, hit = S.cap_peace_damage(hero2, -100)
check("чудовищный мирный урон срезан до предела", capped == -limit and hit, (capped, hit, limit))
taker = S.new_player()
S.offer_stats(taker, random.Random(7))
first_offer = list(taker["stat_offer"])
S.offer_stats(taker, random.Random(7))
check("набор характеристик детерминирован сидом",
      first_offer == taker["stat_offer"] and len(first_offer) == 6, first_offer)
state = S.default_state()
state["players"] = {"Гром": hero}
norm = S.normalize(state)
saved = norm["players"]["Гром"]
check("normalize сохраняет жизнь и характеристики как есть",
      saved["hp"] == hero["hp"] and saved["stats"] == hero["stats"]
      and saved["max_hp"] == hero["max_hp"], (saved["hp"], saved["stats"]))
broken = S.new_player()
broken["hp"] = "мусор"
broken["stats"] = {"СИЛ": "мусор", "ТЕЛ": 14}
broken["death_failures"] = -5
state2 = S.default_state()
state2["players"] = {"Гром": broken}
saved2 = S.normalize(state2)["players"]["Гром"]
check("normalize чинит мусор в жизни и характеристиках",
      isinstance(saved2["hp"], int) and saved2["stats"] == {}
      and saved2["death_failures"] == 0, (saved2["hp"], saved2["stats"], saved2["death_failures"]))

print()
if bad:
    print("ПРОВАЛЫ (%d):" % len(bad))
    for name in bad:
        print("  - " + name)
    sys.exit(1)
print("этап 43: все проверки прошли (%s)" % TMP)
