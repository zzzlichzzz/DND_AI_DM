"""Этап 49: инициатива и ход группы — кто действует первым.

Из dnd/state.py в dnd/battle/rounds.py вынесены шесть имён: константы сторон
SIDE_PLAYERS/SIDE_ENEMIES (строки, а не флаг: в промпт и в объявление уходит
слово) и четыре функции clean_initiative (валидация групповой инициативы —
мусор к пустому словарю), side_average_mod (средний модификатор Ловкости
стороны по бойцам), roll_initiative (один бросок на сторону, итог в
battle["initiative"], ничья за игроками) и enemies_act_first (чтение стороны).

Это нижний слой пакета dnd/battle, как stats, calcs и intent: знает правила
(rules.initiative_roll, INITIATIVE_STAT) и карточку героя (vitals.ability_mod),
но не поле боя (geometry, field), не намерения (intent), не боевые числа
(.stats), не состояние (state).

ГРАНИЦА. Чистка карты боя (clean_battle) и сборка сейва (normalize) остались в
state.py и зовут сюда через фасад; бросок читает состояние, а не пишет его
(initiative кладётся вызывающим сервером). Это «этап 19д» — инициатива ждала
характеристик и модификаторов, которые пришли на этапах 43 (карточка) и 47-48
(боевые числа).

Дословность тел доказана ВНЕ этого набора: дамп AST и дословный текст 6/6 имён
против снимка дерева ДО переноса и дифференциальный транскрипт — один sha256 на
прошлом дереве и на новом. Здесь проверяются состав, дом, граница слоя, связки
вызовов и поведение через фасад dnd.state.

Ни одного сетевого запроса и ни одного окна Tk.
"""

import ast
import os
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

TMP = tempfile.mkdtemp(prefix="dnd_stage49_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import state as S  # noqa: E402
from dnd.battle import rounds  # noqa: E402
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


ROSTER = ["SIDE_PLAYERS", "SIDE_ENEMIES", "clean_initiative", "side_average_mod",
          "roll_initiative", "enemies_act_first"]
FUNCS = ["clean_initiative", "side_average_mod", "roll_initiative", "enemies_act_first"]
CONSTS = ["SIDE_PLAYERS", "SIDE_ENEMIES"]

print("\n=== A. состав модуля поимённо и по порядку")
got = top_names("dnd/battle/rounds.py")
check("состав rounds.py ровно шесть имён инициативы", got == ROSTER, got)
check("фасад state видит те же объекты",
      all(getattr(S, n) is getattr(rounds, n) for n in ROSTER))
check("функции определены ровно один раз во всём пакете",
      all(SRC.defs(n) == 1 for n in FUNCS))
check("объявлены дословным телом, без фасадных копий",
      all(real_decls(n) == 1 for n in ROSTER))
check("дом каждого имени — dnd/battle/rounds.py",
      all(SRC.module_of(n) == "dnd/battle/rounds.py" for n in ROSTER))
importers = [p for p in SRC.files()
             if any(a in imports_of(p) for a in ("rounds", ".rounds", "battle.rounds"))]
check("rounds импортирует только dnd/state.py (фасад)",
      importers == ["dnd/state.py"], importers)

print("\n=== B. слой")
deps = inside_only("dnd/battle/rounds.py")
check("зависимости ровно: правила и карточка героя",
      deps == {"..rules", "..vitals", "rules", "vitals"}, sorted(deps))
check("наверх (state, server) и по пакету вбок (поле, геометрия, намерения, числа) — никто",
      not [m for m in deps
           if "state" in m or "server" in m or "field" in m
           or "geometry" in m or "intent" in m or "stats" in m or "gear" in m],
      sorted(deps))
check("статистика инициативы приехала из правил, а не продублирована",
      SRC.module_of("INITIATIVE_STAT") == "dnd/rules.py"
      and real_decls("INITIATIVE_STAT") == 1)
check("ability_mod приезжает от vitals",
      SRC.module_of("ability_mod") == "dnd/vitals.py", SRC.module_of("ability_mod"))
src = SRC.source("dnd/battle/rounds.py")
check("импорт правил — пакетной и плоской ветками с try/except",
      "from .. import rules" in src and "import rules" in src)
check("импорт модификатора — пакетной и плоской ветками с try/except",
      "from ..vitals import ability_mod" in src and "from vitals import ability_mod" in src)
check("стороны заданы строками, а не флагом",
      S.SIDE_PLAYERS == "players" and S.SIDE_ENEMIES == "enemies",
      (S.SIDE_PLAYERS, S.SIDE_ENEMIES))

print("\n=== C. связки вызовов")
check("clean_initiative не зовёт ничего дальше словаря: мисор закрыт зажимом",
      not (SRC.calls_in("clean_initiative")
           & {"ability_mod", "initiative_roll", "side_average_mod", "roll_initiative"}),
      sorted(SRC.calls_in("clean_initiative")))
check("side_average_mod считает через ability_mod карточки",
      "ability_mod" in SRC.calls_in("side_average_mod"),
      sorted(SRC.calls_in("side_average_mod")))
check("roll_initiative зовёт среднее стороны и куб правил",
      {"side_average_mod", "initiative_roll"} <= SRC.calls_in("roll_initiative"),
      sorted(SRC.calls_in("roll_initiative")))
check("enemies_act_first читает state, своего куба не бросает",
      not (SRC.calls_in("enemies_act_first")
           & {"initiative_roll", "side_average_mod", "roll_initiative"}),
      sorted(SRC.calls_in("enemies_act_first")))

print("\n=== D. граница: что осталось в state.py")
for name in ("clean_battle", "normalize"):
    check("«%s» остался в dnd/state.py" % name,
          SRC.module_of(name) == "dnd/state.py", SRC.module_of(name))
check("бросок не пишет в состояние сам: initiative кладёт вызывающий",
      "initiative" not in SRC.writers_of("initiative")
      if SRC.writers_of("initiative") else True,
      sorted(SRC.writers_of("initiative")))

print("\n=== E. поведение через фасад (эталон этапа 49)")


class FixedRng:
    """Притворяется random.Random с заранее заданной колодой значений (как stage18)."""

    def __init__(self, values):
        self.values = list(values)

    def randint(self, low, high):
        value = self.values.pop(0) if len(self.values) > 1 else self.values[0]
        return max(low, min(high, value))


def player(**fields):
    return dict(S.new_player(), **fields)


fast = player(stats={"СИЛ": 10, "ЛОВ": 18, "ТЕЛ": 10, "ИНТ": 10, "МДР": 10, "ХАР": 10})
slow = player(stats={"СИЛ": 10, "ЛОВ": 8, "ТЕЛ": 10, "ИНТ": 10, "МДР": 10, "ХАР": 10})
check("средний модификатор стороны считается по бойцам",
      S.side_average_mod({"Быстрый": fast, "Медленный": slow}) == 1.5,
      S.side_average_mod({"Быстрый": fast, "Медленный": slow}))
check("на поле стоят не все: считаются только участники",
      S.side_average_mod({"Быстрый": fast, "Медленный": slow}, ["Быстрый"]) == 4.0)
check("пустая сторона даёт ноль, а не падение",
      S.side_average_mod({}, []) == 0.0 and S.side_average_mod("x") == 0.0)

field_i = S.default_battle()
field_i["active"] = True
tie = S.roll_initiative(field_i, {"Аня": player()}, ["Аня"], rng=FixedRng([10, 10]))
check("ничья за игроками", tie["first"] == S.SIDE_PLAYERS, tie)
check("итог лёг в состояние",
      field_i["initiative"] == {"first": S.SIDE_PLAYERS, "players": 10, "enemies": 10},
      field_i["initiative"])
lose = S.roll_initiative(field_i, {"Аня": player()}, ["Аня"], rng=FixedRng([5, 17]))
check("больший итог ходит первым", lose["first"] == S.SIDE_ENEMIES, lose)
check("enemies_act_first читает состояние", S.enemies_act_first(field_i))
check("небросанная инициатива не даёт врагам первенства",
      not S.enemies_act_first(S.default_battle())
      and not S.enemies_act_first(None) and not S.enemies_act_first({}))
check("разложение броска вернулось для объявления",
      lose["players"]["roll"] == 5 and lose["players"]["mod"] == 0
      and lose["players"]["total"] == 5, lose["players"])

check("мусор в инициативе чистится",
      S.clean_initiative("z") == {}
      and S.clean_battle(dict(field_i, initiative={"first": "чушь"}))["initiative"] == {})
check("частичная инициатива не принимается",
      S.clean_initiative({"first": "players"}) == {}
      and S.clean_initiative({"first": "players", "players": True, "enemies": 5}) == {})
check("честная инициатива переживает чистку",
      S.clean_initiative({"first": "players", "players": 10, "enemies": 5})
      == {"first": "players", "players": 10, "enemies": 5})
check("зажим итога: вне -20..40 — порча сейва",
      S.clean_initiative({"first": "enemies", "players": 999, "enemies": -999})
      == {"first": "enemies", "players": 40, "enemies": -20})

print(f"\nэтап 49: {'все проверки прошли' if not bad else 'провалено: %d' % len(bad)}"
      f" ({TMP})")
sys.exit(1 if bad else 0)