# -*- coding: utf-8 -*-
"""Этап 47: боевые числа юнитов вынесены в dnd/battle/stats.py.

Требование пользователя дословно: «всё правильно, приступай» после того, как были
предложены этапы 47-51, и ранее: «код должен быть точно таким же как до изменений,
проверки все проходиться и реально работать», «все проверки должны выполнять свои
действия и правильно реагировать на проблемы которые могут появиться если код будет
иметь ошибки».

Перенесено 29 имён одним замыканием (этап 47):
  функции (16): roll_damage, clean_unit_combat, is_enemy_unit, unit_ac,
     attack_weapon, unit_attack_bonus, unit_damage_formula, weapon_stat,
     unit_save_bonus, unit_undead, enemy_stats, unit_loot_source, unit_nature,
     unit_kit, unit_wound_word, class_profile;
  константы (13): UNIT_HP_MAX, UNIT_AC_MIN, UNIT_AC_MAX, UNIT_ATTACK_MIN,
     UNIT_ATTACK_MAX, UNIT_SAVE_MIN, UNIT_SAVE_MAX, UNIT_DEFAULT_DAMAGE,
     PLAYER_WEAPON_DAMAGE, LOOT_SOURCES, CLASS_PROFILES, DEFAULT_PROFILE,
     _CLASS_SYNONYMS.

Дом — НИЖНИЙ слой пакета dnd/battle, рядом с intent: числа юнита знают только
справочники мира (content/bestiary, content/items), карточку героя (vitals),
снаряжение (gear), правила (rules) и слой слова с конфигом. Вниз по пакету боя
(intent, field, geometry) и наверх (state, server) не смотрит никто из них.

ГРАНИЦА. «Какие у существа числа» отвечает dnd/battle/stats.py; «что происходит
в бою» (apply_unit_hp — применение урона к юниту, attacks_view — снимок боя
для промпта) на тот момент оставалось в state.py; этапом 51 перенесено в combat.py. Разложенный бросок попадания
и урона (attack_hit_bonus, damage_bonus, resolve_attack) с этапа 48 живёт
в соседнем слое пакета dnd/battle/calcs.py. Фасад dnd/state.py пере-экспортирует
всё здешнее, и сервер продолжает звать бой через фасад, как звал.

Дословность тел доказана ВНЕ этого набора тремя способами (MEASUREMENTS, раздел 5):
дамп AST и дословный текст 29/29 имён против снимка дерева ДО переноса; сверка
всего оставшегося в state.py (объявлений, расхождений тел 0); дифференциальный
транскрипт на один командный блок — ОДИН sha256 на прошлом дереве и на новом.
Здесь проверяется состав, дом, граница слоя, связки вызовов и поведение через
фасад dnd.state — проверки не «ходят по коду», а вычисляют, и ловят подмену числа,
тира или порога раньше, чем их уронит игровой сюжет.

Ни одного сетевого запроса и ни одного окна Tk.
"""

import ast
import os
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

TMP = tempfile.mkdtemp(prefix="dnd_stage47_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import state as S  # noqa: E402
from dnd.content.bestiary import ENEMY_TIERS  # noqa: E402
from _sources import SRC  # noqa: E402

bad = []


def check(name, cond, extra=""):
    mark = "  OK  " if cond else "  FAIL "
    print(mark + name + ("   " + str(extra) if extra else ""))
    if not cond:
        bad.append(name)


def top_names(path):
    tree = SRC.tree(path)
    names = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.append(node.name)
        elif isinstance(node, ast.Assign):
            names.extend(t.id for t in node.targets if isinstance(t, ast.Name))
    return names


def import_modules(path):
    """Только МОДУЛИ импорта (from X import n даёт X, а не n)."""
    out = set()
    for node in ast.walk(SRC.tree(path)):
        if isinstance(node, ast.Import):
            for a in node.names:
                out.add(a.name)
        elif isinstance(node, ast.ImportFrom):
            prefix = "." * node.level
            if node.module:
                out.add(prefix + node.module)
            else:
                for a in node.names:
                    out.add(prefix + a.name)
    return out


def imports_of(path):
    """Модули и отдельные имена импорта; `from . import X` раскрывается в `.X`."""
    out = set()
    for node in ast.walk(SRC.tree(path)):
        if isinstance(node, ast.Import):
            for a in node.names:
                out.add(a.name)
        elif isinstance(node, ast.ImportFrom):
            prefix = "." * node.level
            if node.module:
                out.add(prefix + node.module)
            for a in node.names:
                out.add(prefix + a.name)
    return out


def inside_only(path):
    std = set(sys.stdlib_module_names)
    return {m for m in import_modules(path) if (m.lstrip(".").split(".")[0] or m) not in std}


def real_decls(name):
    """Настоящие объявления имени во всём пакете: def и не-фасадные присваивания."""
    total = 0
    for path, tree in SRC.trees():
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
                total += 1
            elif isinstance(node, ast.Assign) and len(node.targets) == 1 \
                    and isinstance(node.targets[0], ast.Name) \
                    and node.targets[0].id == name:
                value = node.value
                if isinstance(value, ast.Attribute) and value.attr == name:
                    continue
                total += 1
    return total


def facade_exports():
    """Все присваивания `Имя = stats.Имя` в теле state.py."""
    out = {}
    for node in SRC.tree("dnd/state.py").body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 \
                and isinstance(node.targets[0], ast.Name) \
                and isinstance(node.value, ast.Attribute) \
                and isinstance(node.value.value, ast.Name) \
                and node.value.value.id == "stats":
            out[node.targets[0].id] = node.value.attr
    return out


ROSTER = ["roll_damage", "UNIT_HP_MAX", "UNIT_AC_MIN", "UNIT_AC_MAX",
          "UNIT_ATTACK_MIN", "UNIT_ATTACK_MAX", "UNIT_SAVE_MIN", "UNIT_SAVE_MAX",
          "UNIT_DEFAULT_DAMAGE", "PLAYER_WEAPON_DAMAGE", "clean_unit_combat",
          "is_enemy_unit", "unit_ac", "attack_weapon", "unit_attack_bonus",
          "unit_damage_formula", "weapon_stat", "unit_save_bonus", "unit_undead",
          "enemy_stats", "LOOT_SOURCES", "unit_loot_source", "unit_nature",
          "unit_kit", "unit_wound_word", "CLASS_PROFILES", "DEFAULT_PROFILE",
          "_CLASS_SYNONYMS", "class_profile"]

print("\n=== A. состав модуля поимённо и по порядку")
got = top_names("dnd/battle/stats.py")
check("в dnd/battle/stats.py ровно 29 имён в порядке переноса", got == ROSTER, got)
missing = [n for n in ROSTER if n not in got]
check("нет посторонних имён: состав не разъехался", not missing, missing)
for name in ROSTER:
    check("дом «%s» — dnd/battle/stats.py" % name,
          SRC.module_of(name) == "dnd/battle/stats.py", SRC.module_of(name))
for name in ROSTER:
    check("«%s» объявлен ровно один раз во всём пакете" % name,
          real_decls(name) == 1, real_decls(name))
facade = facade_exports()
missing_facade = [n for n in ROSTER if n not in facade]
check("фасад state.py пере-экспортирует все 29 имён", not missing_facade,
      missing_facade)
wrong_alias = [n for n in ROSTER if n in facade and facade[n] != n]
check("каждое имя фасада указывает на самого себя", not wrong_alias, wrong_alias)

print("\n=== B. слой: от кого зависит боевые числа")
deps = inside_only("dnd/battle/stats.py")
allowed = {"rules", "config", "text", "vitals", "gear", "content.bestiary",
           "content.items", "..rules", "..config", "..text", "..vitals", "..gear",
           "..content.bestiary", "..content.items"}
echo = inside_only("dnd/battle/intent.py")
bad_deps = sorted(deps - allowed)
check("зависимости — закрытый набор носителей чисел и слоя слова", not bad_deps,
      bad_deps)
up = [d for d in deps if "state" in d or "server" in d or "prompt" in d or "parse" in d]
check("наверх (state, сервер, промпт, разбор) не смотрит никто", not up, up)
down = [d for d in deps if "intent" in d or "field" in d or "geometry" in d]
check("вниз по пакету боя (intent, field, geometry) не смотрит никто", not down,
      down)
check("свой общий круг у stats и intent — правила, слой слова и карточка",
      {"..rules", "..text"} <= deps and {"..rules", "..text"} <= echo,
      {"stats": sorted(deps), "intent": sorted(echo)})
importers = [p for p in SRC.files() if p != "dnd/battle/stats.py"
             and any(a in imports_of(p) for a in ("stats", ".stats", "battle.stats"))]
# Этап 53: добыча считает формулу монет тем же roll_damage из stats.
check("импортёр stats — фасад, боевые слои, character, inventory и добыча, больше никто",
      importers == ["dnd/battle/calcs.py", "dnd/battle/combat.py", "dnd/battle/enemy_ai.py",
                    "dnd/battle/motion.py", "dnd/battle/scene.py", "dnd/character.py",
                    "dnd/inventory.py", "dnd/loot.py",
                    "dnd/state.py"],
      importers)

print("\n=== C. связки вызовов: числа не дублируются в фасаде")
check("unit_ac спрашивает КД у armor_class",
      {"is_enemy_unit", "armor_class"} <= SRC.calls_in("unit_ac"),
      sorted(SRC.calls_in("unit_ac")))
check("attack_weapon читает слот через worn_info",
      {"is_enemy_unit", "worn_info"} <= SRC.calls_in("attack_weapon"),
      sorted(SRC.calls_in("attack_weapon")))
check("unit_damage_formula собирает оружие из attack_weapon",
      {"attack_weapon"} <= SRC.calls_in("unit_damage_formula"),
      sorted(SRC.calls_in("unit_damage_formula")))
check("weapon_stat выбирает характеристику через ability_mod",
      {"attack_weapon", "ability_mod"} <= SRC.calls_in("weapon_stat"),
      sorted(SRC.calls_in("weapon_stat")))
check("unit_attack_bonus ведёт фехтование через weapon_stat",
      {"weapon_stat", "is_enemy_unit", "ability_bonus"} <= SRC.calls_in("unit_attack_bonus"),
      sorted(SRC.calls_in("unit_attack_bonus")))
check("enemy_stats собирает числа из bestiary_entry и таблицы тиров",
      {"bestiary_entry", "enemy_tier", "enemy_role", "creature_nature",
       "clean_unit_combat"} <= SRC.calls_in("enemy_stats"),
      sorted(SRC.calls_in("enemy_stats")))
check("clean_unit_combat валидирует формулу урона через roll_damage",
      {"roll_damage", "enemy_nature"} <= SRC.calls_in("clean_unit_combat"),
      sorted(SRC.calls_in("clean_unit_combat")))
check("unit_undead и unit_nature спрашивают бестиарий/природу",
      {"bestiary_entry"} <= SRC.calls_in("unit_undead")
      and {"creature_nature"} <= SRC.calls_in("unit_nature"),
      (sorted(SRC.calls_in("unit_undead")), sorted(SRC.calls_in("unit_nature"))))
check("unit_kit собирает набор из source, снаряжения и природы",
      {"creature_kit", "unit_loot_source", "unit_nature"} <= SRC.calls_in("unit_kit"),
      sorted(SRC.calls_in("unit_kit")))
check("unit_loot_source не вычисляет тиры сам (только подпись пула)",
      "enemy_tier" not in SRC.calls_in("unit_loot_source"),
      sorted(SRC.calls_in("unit_loot_source")))
check("class_profile склоняет имя через слой слова (_yo)",
      "_yo" in SRC.calls_in("class_profile"), sorted(SRC.calls_in("class_profile")))

print("\n=== D. граница механики после последующих переносов")
# apply_unit_hp, attacks_view, player_speed и weapon_ammo уехали этапом 51 в
# dnd/battle/combat.py (слой применения боя) — сторож формы переведён на новый дом
# по уроку MEASUREMENTS 5.1.
for name in ("apply_unit_hp", "attacks_view",
             "player_speed", "weapon_ammo"):
    check("«%s» живёт в dnd/battle/combat.py (перенос этапа 51)" % name,
          SRC.module_of(name) == "dnd/battle/combat.py", SRC.module_of(name))
# player_ranged и can_attack уехали этапом 50 в dnd/battle/motion.py (слой движения) —
# сторож формы переведён на новый дом по уроку MEASUREMENTS 5.1.
for name in ("player_ranged", "can_attack"):
    check("«%s» живёт в dnd/battle/motion.py (перенос этапа 50)" % name,
          SRC.module_of(name) == "dnd/battle/motion.py", SRC.module_of(name))
# Бросок попадания и урон с этапа 48 живут в dnd/battle/calcs.py — слое того же
# пакета; граница «атака/урон не в state.py» сторожится здесь же.
for name in ("attack_hit_bonus", "damage_bonus", "resolve_attack"):
    check("«%s» живёт в dnd/battle/calcs.py (перенос этапа 48)" % name,
          SRC.module_of(name) == "dnd/battle/calcs.py", SRC.module_of(name))

print("\n=== E. поведение: границы чисел")
check("пороги не поплыли: HP/КД/атака/спасбросок", S.UNIT_HP_MAX == 999
      and S.UNIT_AC_MIN == 5 and S.UNIT_AC_MAX == 17
      and S.UNIT_ATTACK_MIN == -5 and S.UNIT_ATTACK_MAX == 7
      and S.UNIT_SAVE_MIN == -3 and S.UNIT_SAVE_MAX == 7,
      (S.UNIT_HP_MAX, S.UNIT_AC_MIN, S.UNIT_AC_MAX, S.UNIT_ATTACK_MIN,
       S.UNIT_ATTACK_MAX, S.UNIT_SAVE_MIN, S.UNIT_SAVE_MAX))
check("урон по умолчанию и кулак — слабый удар, а не ноль",
      S.UNIT_DEFAULT_DAMAGE == "1d4" and S.PLAYER_WEAPON_DAMAGE == "1d4",
      (S.UNIT_DEFAULT_DAMAGE, S.PLAYER_WEAPON_DAMAGE))
check("LEGAL sources совпадают с подписью enemy_stats",
      S.LOOT_SOURCES == ("bestiary",) + tuple(ENEMY_TIERS), S.LOOT_SOURCES)
c = S.clean_unit_combat
caps = c({"hp": 9999, "max_hp": 9999, "ac": 999, "attack_bonus": 99, "save": -99})
check("потолки держат выпирающие числа", caps["ac"] == S.UNIT_AC_MAX
      and caps["attack_bonus"] == S.UNIT_ATTACK_MAX and caps["save"] == S.UNIT_SAVE_MIN
      and caps["hp"] == S.UNIT_HP_MAX, caps)
check("мусорные поля чистятся, законные флаги переживают сейв",
      c({"damage": "табак", "ranged": 1, "nature": "мусор", "source": "мусор",
         "undead": 1}) == {"ranged": True, "undead": True, "nature": "зверь"},
      c({"damage": "табак", "ranged": 1, "nature": "мусор", "source": "мусор",
         "undead": 1}))
check("hp без max_hp достраивается тем же числом", c({"hp": 5}) ==
      {"hp": 5, "max_hp": 5}, c({"hp": 5}))
check("hp выше потолка срезается до max_hp", c({"hp": 50, "max_hp": 10}) ==
      {"hp": 10, "max_hp": 10}, c({"hp": 50, "max_hp": 10}))
check("«hp нет» и «hp равен нулю» — разные вещи",
      c({}) == {} and c({"hp": 0, "max_hp": 9})["hp"] == 0
      and c({"max_hp": 9}) == {"hp": 9, "max_hp": 9},
      (c({}), c({"hp": 0, "max_hp": 9}), c({"max_hp": 9})))
check("спасбросок 99 срезается до потолка", c({"save": 99}) == {"save": S.UNIT_SAVE_MAX},
      c({"save": 99}))

print("\n=== F. поведение: враг и его числа")
enemy = S.enemy_stats("Гоблин")
check("книжный гоблин", enemy["hp"] == 7 and enemy["ac"] == 15
      and enemy["attack_bonus"] == 4 and enemy["save"] == 2
      and enemy["damage"] == "1d6+2" and enemy["source"] == "bestiary"
      and enemy["nature"] == "разумный", enemy)
check("уровень отряда не масштабирует книжного существа",
      S.enemy_stats("Гоблин", level=9)["hp"] == 7, S.enemy_stats("Гоблин", level=9))
tier1 = S.enemy_stats("Некто", "вожак", level=1)
tier6 = S.enemy_stats("Некто", "вожак", level=6)
check("тир растёт с уровнем", tier6["hp"] > tier1["hp"]
      and tier6["source"] == "вожак", (tier1, tier6))
check("роль (дальний) слушается даже у книжного существа",
      S.enemy_stats("Гоблин", role="дальний")["ranged"]
      and not S.enemy_stats("Гоблин")["ranged"],
      (S.enemy_stats("Гоблин", role="дальний"), S.enemy_stats("Гоблин")))
check("is_enemy_unit — по прописанному КД, у героя его нет",
      S.is_enemy_unit({"ac": 15}) and not S.is_enemy_unit(dict(S.new_player()))
      and not S.is_enemy_unit(None), (S.is_enemy_unit({"ac": 15}),
                                      S.is_enemy_unit(dict(S.new_player()))))
check("unit_ac: готовое число сильнее вывода из карточки",
      S.unit_ac({"ac": 13}) == 13 and S.unit_ac(S.new_player()) == S.armor_class(S.new_player()),
      (S.unit_ac({"ac": 13}), S.unit_ac(S.new_player())))
check("у врага без формулы — слабый удар, а не безвредность",
      S.unit_damage_formula({"ac": 15}) == S.UNIT_DEFAULT_DAMAGE,
      S.unit_damage_formula({"ac": 15}))
check("нежить переживает сейв и спрашивает бестиарий по имени",
      S.unit_undead({"undead": True}) and not S.unit_undead({}, "Гоблин")
      and S.unit_undead({}, "Скелет"), (S.unit_undead({}, "Скелет"),
                                        S.unit_undead({}, "Гоблин")))

print("\n=== G. поведение: оружие, природа, добыча, слово о ране")
hero = S.new_player()
check("пустые руки: слот не спрашивается, кулак от силы, бонус считает rules",
      S.attack_weapon(dict(hero)) is None
      and S.weapon_stat(dict(hero)) == "СИЛ"
      and S.weapon_stat(dict(hero), ranged=True) == "ЛОВ"
      and S.unit_attack_bonus(dict(hero)) is None
      and S.unit_damage_formula(dict(hero)) == "1d4",
      (S.attack_weapon(dict(hero)), S.weapon_stat(dict(hero)),
       S.unit_attack_bonus(dict(hero)), S.unit_damage_formula(dict(hero))))
check("бонус атаки врага — число, у игрока — None (считает характеристика)",
      S.unit_attack_bonus({"attack_bonus": 3}) == 3
      and S.unit_attack_bonus({"attack_bonus": True}) is None,
      (S.unit_attack_bonus({"attack_bonus": 3}),
       S.unit_attack_bonus({"attack_bonus": True})))
check("спасбросок существа зажат своим коридором",
      S.unit_save_bonus({"save": -99}) == S.UNIT_SAVE_MIN
      and S.unit_save_bonus({"save": 99}) == S.UNIT_SAVE_MAX
      and S.unit_save_bonus({}) is None,
      (S.unit_save_bonus({"save": -99}), S.unit_save_bonus({"save": 99})))
check("природа: карточка сильнее слова, мусор — «зверь»",
      S.unit_nature({"nature": "разумный"}) == "разумный"
      and S.unit_nature({}, "Гоблин") == "разумный"
      and S.unit_nature({}) == S.DEFAULT_NATURE
      and S.unit_nature({"name": "Гоблин", "nature": "зверь"}) == "разумный",
      (S.unit_nature({}), S.unit_nature({"name": "Гоблин", "nature": "зверь"})))
check("источник добычи — только подпись enemy_stats",
      S.unit_loot_source({"source": "вожак"}) == "вожак"
      and S.unit_loot_source({"source": "мусор"}) == ""
      and S.unit_loot_source({}) == "" and S.unit_loot_source(None) == "",
      (S.unit_loot_source({"source": "вожак"}), S.unit_loot_source({"source": "мусор"})))
check("набор юнита собирается из бестиария, а не из воздуха",
      S.unit_kit({}, "Гоблин") == ("короткий меч", "щит", "кожаный доспех")
      and S.unit_kit({}) == (), (S.unit_kit({}, "Гоблин"), S.unit_kit({})))
check("слово о ране по доле здоровья, а не по числам",
      S.unit_wound_word({"hp": 8, "max_hp": 10}) == "ранен"
      and S.unit_wound_word({"hp": 5, "max_hp": 10}) == "ранен"
      and S.unit_wound_word({"hp": 2, "max_hp": 10}) == "едва держится"
      and S.unit_wound_word({"hp": 10, "max_hp": 10}) == ""
      and S.unit_wound_word({"hp": 0, "max_hp": 10}) == ""
      and S.unit_wound_word({}) == "",
      (S.unit_wound_word({"hp": 8, "max_hp": 10}),
       S.unit_wound_word({"hp": 5, "max_hp": 10}),
       S.unit_wound_word({"hp": 2, "max_hp": 10}),
       S.unit_wound_word({"hp": 10, "max_hp": 10})))

print("\n=== H. поведение: профиль класса и бросок кубика")
warrior = S.class_profile("воин")
check("профиль класса идёт из справочника, dnd/gear не копируется",
      warrior["stat"] == "ТЕЛ" and warrior["name"] == "воин"
      and warrior["alias"] == "выносливость", warrior)
check("синоним «рыцарь» играет как воин",
      S.class_profile("рыцарь")["name"] == "воин",
      S.class_profile("рыцарь"))
check("чародей играет как волшебник (заклинатель ИНТ)",
      S.class_profile("чародей")["stat"] == "ИНТ"
      and S.class_profile("чародей")["spells"], S.class_profile("чародей"))
check("нераспознанный класс — нейтральный профиль без имени",
      "name" not in S.class_profile("") and "name" not in S.class_profile(None)
      and S.class_profile("")["stat"] == "ТЕЛ",
      (S.class_profile(""), S.class_profile(None)))
check("бросок урона: плоская прибавка не попадает в кубики",
      S.roll_damage("1d6+2", lambda n: 3) == (5, [3])
      and S.roll_damage("2d6+3", lambda n: 3) == (9, [3, 3]),
      (S.roll_damage("1d6+2", lambda n: 3), S.roll_damage("2d6+3", lambda n: 3)))
check("мусорная формула — не урон (враг бьёт по умолчанию)",
      S.roll_damage("") == (0, []) and S.roll_damage("много") == (0, []),
      (S.roll_damage(""), S.roll_damage("много")))

print()
if bad:
    print("провалено проверок: %d" % len(bad))
    for x in bad:
        print("  FAIL", x)
    sys.exit(1)
print("этап 47: все проверки прошли (%s)" % TMP)
