"""Этап 19: боевая база — попадание, урон, здоровье врага на карте.

Шаг 1 плана боевой базы: вид проверки ATTACK в rules и единый resolve_attack для обеих
сторон. Проверяется именно то, чем атака ОТЛИЧАЕТСЯ от обычной проверки d20:

- характеристика зависит от вида атаки (ближний бой СИЛ, дальний ЛОВ);
- бонус владения оружием идёт ВСЕГДА, а не за основную характеристику класса;
- натуральная 20 попадает при любом КД, натуральная 1 промахивается при любом итоге;
- крит удваивает КУБИКИ урона, а модификатор прибавляется один раз;
- КД, бонус атаки и формула урона берутся из ОДНОГО места для игрока и для врага;
- здоровье врага меняется только через apply_unit_hp, и ноль снимает фигурку с поля.

Шаг 2: враг стал существом — бестиарий сильнее таблицы тиров, тир и роль приезжают
СЛОВАМИ из блока КАРТА, числа выдаёт код.

Шаг 3: дальность и прямая видимость, команда /attack, ответный удар врагов. Результат
броска попадания уходит в промпт ДО генерации прозы — иначе рассказчик описывает
ранение там, где код посчитал промах.

Модель во всём этом не участвует и чисел не видит.
"""
import ast
import asyncio
import json
import os
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="dnd_stage19_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import rules as R, state as S  # noqa: E402
from dnd.server import GameServer, HELP_TEXT, UNCONSCIOUS_ALLOWED  # noqa: E402

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


class FixedRng:
    """Подменный кубик: дословные значения по порядку. Последнее повторяется."""

    def __init__(self, values):
        self.values = list(values)

    def randint(self, low, high):
        value = self.values.pop(0) if len(self.values) > 1 else self.values[0]
        return max(low, min(high, value))


def player(**fields):
    base = dict(S.new_player(), hp=10, max_hp=10)
    base["stats"] = {"СИЛ": 16, "ЛОВ": 14, "ТЕЛ": 12, "ИНТ": 10, "МДР": 10, "ХАР": 10}
    base.update(fields)
    return base


def enemy(**fields):
    base = {"pos": [5, 5], "speed": 6, "is_player": False,
            "hp": 8, "max_hp": 8, "ac": 13, "attack_bonus": 3, "damage": "1d8"}
    base.update(fields)
    return base


class W:
    """Подменный writer: собирает то, что сервер отправил этому клиенту."""

    def __init__(self):
        self.sent = []

    def write(self, data):
        self.sent.append(json.loads(data.decode()))

    async def drain(self):
        pass

    def of(self, kind):
        return [m for m in self.sent if m.get("type") == kind]

    def texts(self):
        return " | ".join(str(m.get("message") or "") for m in self.sent)


print("\n=== A. бонус попадания: характеристика по виду атаки, владение всегда")
hero = player()
check("ближний бой считается от Силы (+3) с владением (+2)",
      R.modifier(hero, R.ATTACK_MELEE) == 5, R.modifier(hero, R.ATTACK_MELEE))
check("дальний бой считается от Ловкости (+2) с владением (+2)",
      R.modifier(hero, R.ATTACK_RANGED) == 4, R.modifier(hero, R.ATTACK_RANGED))
# Владение оружием в 5e не зависит от того, что у класса главное: воин с высокой Силой
# не обязан выбирать между ней и точностью удара.
check("владение оружием не требует основной характеристики",
      hero.get("main_stats") in (None, [], ()) and R.modifier(hero, R.ATTACK_MELEE) == 5,
      hero.get("main_stats"))
check("обычная проверка по-прежнему требует основной характеристики",
      R.modifier(player(), R.AID) == 0, R.modifier(player(), R.AID))
main = player(main_stats=["МДР"])
check("основная характеристика даёт владение обычной проверке",
      R.modifier(main, R.AID) == 2, R.modifier(main, R.AID))
check("виды атак лежат в таблице характеристик",
      R.CHECK_STATS[R.ATTACK_MELEE] == "СИЛ" and R.CHECK_STATS[R.ATTACK_RANGED] == "ЛОВ")
check("спасброску от смерти модификатор так и не положен",
      R.DEATH_SAVE not in R.CHECK_STATS)
check("мусор вместо карточки даёт честный ноль",
      R.modifier("Аня", R.ATTACK_MELEE) == 0 and R.modifier(None, R.ATTACK_RANGED) == 0)
check("нераспределённые характеристики не дают даже владения",
      R.modifier(dict(S.new_player()), R.ATTACK_MELEE) == 0)

print("\n=== B. бросок попадания: натуральные 20 и 1 сильнее суммы")
hit = R.attack_check(hero, 13, rng=FixedRng([15]))
check("бросок разложен: кубик, бонус, итог, порог",
      (hit["roll"], hit["modifier"], hit["total"], hit["dc"]) == (15, 5, 20, 13), hit)
check("итог не ниже КД — попадание", hit["ok"] and not hit["crit_success"], hit)
check("итог ниже КД — промах", not R.attack_check(hero, 19, rng=FixedRng([10]))["ok"])
# Ровно тот случай, из-за которого атака не обёртка над check(): у обычной проверки
# исход решает сумма, у атаки — кубик.
wall = R.attack_check(hero, 99, rng=FixedRng([20]))
check("натуральная 20 попадает при любом КД", wall["ok"] and wall["crit_success"], wall)
flop = R.attack_check(hero, 2, rng=FixedRng([1]))
check("натуральная 1 промахивается при любом итоге",
      not flop["ok"] and flop["crit_fail"], flop)
check("вид атаки виден в отчёте",
      R.attack_check(hero, 10, rng=FixedRng([10]))["kind"] == R.ATTACK_MELEE)
check("дальность атаки едет отчётом: ближний бой одна клетка",
      R.attack_check(hero, 10, rng=FixedRng([10]))["reach"] == R.MELEE_REACH == 1)
check("дальний бой достаёт одним числом для всех",
      R.attack_check(hero, 10, ranged=True, rng=FixedRng([10]))["reach"]
      == R.RANGED_REACH == 8)
# Врагу карточку не выдумываем: бонус приходит готовым числом, бросок тот же самый.
foe_roll = R.attack_check({"нет": "карточки"}, 12, rng=FixedRng([9]), bonus=3)
check("готовый бонус минует карточку",
      (foe_roll["modifier"], foe_roll["total"], foe_roll["ok"]) == (3, 12, True), foe_roll)
check("бонус ноль — это бонус, а не «считай сам»",
      R.attack_check(hero, 10, rng=FixedRng([10]), bonus=0)["modifier"] == 0)

print("\n=== C. КД, бонус и урон берутся из одного места для обеих сторон")
foe = enemy()
check("КД врага — прописанное число", S.unit_ac(foe) == 13, S.unit_ac(foe))
check("КД игрока считается из карточки", S.unit_ac(hero) == S.armor_class(hero) == 12,
      S.unit_ac(hero))
check("враг узнаётся по прописанному КД",
      S.is_enemy_unit(foe) and not S.is_enemy_unit(hero))
check("бонус атаки врага прописан, у игрока считается",
      S.unit_attack_bonus(foe) == 3 and S.unit_attack_bonus(hero) is None)
check("формула урона: у врага своя, у игрока оружие по умолчанию",
      S.unit_damage_formula(foe) == "1d8"
      and S.unit_damage_formula(hero) == S.PLAYER_WEAPON_DAMAGE)
check("враг без формулы бьёт слабо, но не безвредно",
      S.unit_damage_formula(enemy(damage=None)) == S.UNIT_DEFAULT_DAMAGE)
check("прибавка к урону: у игрока модификатор, у врага ноль",
      S.damage_bonus(hero) == 3 and S.damage_bonus(hero, ranged=True) == 2
      and S.damage_bonus(foe) == 0)

print("\n=== D. resolve_attack: единый путь, крит удваивает кубики")
strike = S.resolve_attack(hero, foe, rng=FixedRng([15]), roller=lambda n: 4)
check("попадание: кубик урона плюс модификатор Силы",
      strike["ok"] and strike["damage"] == 7 and strike["damage_dice"] == [4]
      and strike["damage_bonus"] == 3, strike)
crit = S.resolve_attack(hero, foe, rng=FixedRng([20]), roller=lambda n: 4)
check("крит удваивает КУБИКИ, а модификатор прибавляет один раз",
      crit["damage"] == 11 and crit["damage_dice"] == [4, 4], crit)
miss = S.resolve_attack(hero, foe, rng=FixedRng([2]), roller=lambda n: 4)
check("промах даёт ноль урона, а не отсутствие поля",
      not miss["ok"] and miss["damage"] == 0 and miss["damage_dice"] == [], miss)
back = S.resolve_attack(foe, hero, rng=FixedRng([12]), roller=lambda n: 5)
check("враг бьёт тем же путём: свой бонус, своя формула, без прибавки",
      back["ok"] and back["attack"]["modifier"] == 3 and back["formula"] == "1d8"
      and back["damage"] == 5, back)
weak = player()
weak["stats"] = {"СИЛ": 1, "ЛОВ": 10, "ТЕЛ": 10, "ИНТ": 10, "МДР": 10, "ХАР": 10}
tiny = S.resolve_attack(weak, enemy(ac=5), rng=FixedRng([20]), roller=lambda n: 1)
check("урон не лечит: минимум единица даже с отрицательным модификатором",
      tiny["damage"] == 1, tiny)
check("дальний бой считается от Ловкости",
      S.resolve_attack(hero, foe, ranged=True, rng=FixedRng([15]),
                       roller=lambda n: 3)["attack"]["modifier"] == 4)

print("\n=== E. боевые поля юнита: потолки держатся и при чистке сейва")
check("КД выше потолка обрезается",
      S.clean_unit_combat({"hp": 5, "ac": 25})["ac"] == S.UNIT_AC_MAX == 17)
check("бонус атаки выше потолка обрезается",
      S.clean_unit_combat({"hp": 5, "attack_bonus": 50})["attack_bonus"]
      == S.UNIT_ATTACK_MAX == 7)
check("мусорная формула урона не принимается",
      "damage" not in S.clean_unit_combat({"hp": 5, "damage": "много"}))
check("юнит без здоровья остаётся без здоровья, а не мёртвым",
      "hp" not in S.clean_unit_combat({"ac": 13}))
check("hp без максимума достраивает максимум",
      S.clean_unit_combat({"hp": 6}) == {"hp": 6, "max_hp": 6})
check("hp выше максимума прижимается",
      S.clean_unit_combat({"hp": 30, "max_hp": 8})["hp"] == 8)
check("признак дальнего боя переживает чистку",
      S.clean_unit_combat({"hp": 4, "ranged": 1})["ranged"] is True)
# Потолки должны держаться на ЗАГРУЗКЕ, иначе «гоблин с КД 25» приезжает правкой сейва.
loaded = S.clean_battle({"active": True, "width": 15, "height": 15,
                         "units": {"Гоблин": enemy(ac=25, attack_bonus=30),
                                   "Аня": {"pos": [1, 7], "speed": 6, "is_player": True}}})
check("чистка карты обрезает КД врага до потолка",
      loaded["units"]["Гоблин"]["ac"] == S.UNIT_AC_MAX, loaded["units"]["Гоблин"])
check("здоровье врага переживает загрузку",
      loaded["units"]["Гоблин"]["hp"] == 8, loaded["units"]["Гоблин"])
check("игроку боевые поля в юнит не пишутся",
      "ac" not in loaded["units"]["Аня"] and "hp" not in loaded["units"]["Аня"],
      loaded["units"]["Аня"])

print("\n=== F. apply_unit_hp: единственный путь и снятие с поля")
field = {"active": True, "ready": True, "width": 15, "height": 15,
         "walls": [], "terrain": {},
         "units": {"Гоблин": enemy(), "Аня": {"pos": [1, 7], "speed": 6,
                                              "is_player": True}}}
hurt = S.apply_unit_hp(field, "Гоблин", -3)
check("урон уменьшает здоровье и разложен",
      hurt["ok"] and (hurt["was"], hurt["hp"], hurt["dead"]) == (8, 5, False), hurt)
check("лечение не выше максимума",
      S.apply_unit_hp(field, "Гоблин", +99)["hp"] == 8)
killed = S.apply_unit_hp(field, "Гоблин", -99)
check("ноль здоровья — смерть сразу, без спасбросков",
      killed["dead"] and killed["hp"] == 0, killed)
check("мёртвый снят с поля тем же вызовом",
      "Гоблин" not in field["units"], list(field["units"]))
check("игрока этот путь не трогает: его здоровье ведёт apply_hp",
      S.apply_unit_hp(field, "Аня", -3)["reason"] == "is_player")
check("несуществующий юнит не роняет вызов",
      S.apply_unit_hp(field, "Никого", -3)["reason"] == "no_unit")
check("юнит без здоровья (старый сейв) не убивается нулём",
      S.apply_unit_hp({"units": {"Тень": {"pos": [2, 2], "is_player": False}}},
                      "Тень", -3)["reason"] == "no_hp")
check("нулевая дельта ничего не делает",
      S.apply_unit_hp({"units": {"Тень": enemy()}}, "Тень", 0)["reason"] == "no_change")
check("мусор вместо карты не роняет вызов",
      S.apply_unit_hp("строка", "Тень", -1)["reason"] == "no_unit")

print("\n=== G. здоровье врага правится только через apply_unit_hp")
# Структурная проверка, как для инвентаря на этапе 8 и здоровья игрока на этапе 9:
# прямое присваивание unit["hp"] обходит снятие фигурки с поля, и мёртвый враг остаётся
# стоять препятствием. Через ast, а не поиском подстроки: комментарии не должны срабатывать.
#
# Список разрешённых функций — ЗАКРЫТЫЙ и общий на оба здоровья: карточку игрока ведут
# функции этапа 9 (они же перечислены в его блоке Z), юнита на карте — apply_unit_hp
# с чисткой. Новая функция, пишущая hp, обязана попасть сюда осознанно, а не потому,
# что проверка смотрит только на своё поле.
ALLOWED_HP_FUNCTIONS = {
    # Здоровье врага на карте (шаг 3): единственный путь и его чистка.
    "apply_unit_hp", "clean_unit_combat", "_number",
    # Здоровье игрока (этап 9): машина состояний «жив / при смерти / мёртв».
    "apply_hp", "set_hp", "apply_death_save", "stabilize", "_reset_death",
    "_record_death_failure", "_raise_from_dying", "_normalize_death", "new_player",
    # Уровень поднимает максимум здоровья (этап 17) — тоже осознанный путь.
    "grant_xp",
}
offenders = []
for module in ("state.py", "server.py", "prompt.py", "parse.py", "rules.py"):
    with open(os.path.join(ROOT, "dnd", module), encoding="utf-8") as handle:
        tree = ast.parse(handle.read(), filename=module)
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if node.name in ALLOWED_HP_FUNCTIONS:
            continue
        for inner in ast.walk(node):
            targets = list(inner.targets) if isinstance(inner, ast.Assign) else (
                [inner.target] if isinstance(inner, (ast.AugAssign, ast.AnnAssign)) else [])
            for target in targets:
                if (isinstance(target, ast.Subscript)
                        and isinstance(target.slice, ast.Constant)
                        and target.slice.value in ("hp", "max_hp")):
                    offenders.append(f"{module}:{inner.lineno} в {node.name}")
check("здоровье нигде не правится в обход единственных путей", offenders == [], offenders)
probe = ast.parse('def f(u):\n    u["hp"] = 0\n    u["max_hp"] -= 1\n')
found = [n.lineno for n in ast.walk(probe)
         if isinstance(n, (ast.Assign, ast.AugAssign))
         and isinstance((n.targets[0] if isinstance(n, ast.Assign) else n.target),
                        ast.Subscript)]
check("сама проверка работоспособна", len(found) == 2, found)

print("\n=== H. бестиарий сильнее таблицы тиров")
# «чтобы это применялось к монстрам которых нет в нашей базе сервера, если же мы добавим
# базу в сервер, то основа будет браться от туда» — порядок источников проверяется прямо.
gob = S.enemy_stats("Гоблин")
check("книжное существо берёт числа из бестиария",
      gob["source"] == "bestiary" and (gob["hp"], gob["ac"]) == (7, 15), gob)
check("бестиарий не масштабируется уровнем отряда: гоблин всегда гоблин",
      S.enemy_stats("Гоблин", level=9)["hp"] == 7)
check("имя со свитой и номером всё равно узнаётся",
      S.enemy_stats("Гоблин-стражник 2")["source"] == "bestiary")
check("длинный ключ проверяется раньше короткого",
      S.enemy_stats("Гоблин-лучник")["ranged"] is True
      and S.enemy_stats("Гоблин")["ranged"] is False)
check("роль от модели сильнее книжной: лук в руках того же гоблина",
      S.enemy_stats("Гоблин", role="дальний")["ranged"] is True)
unknown = S.enemy_stats("Пепельный жрец", "сильный", "дальний", 3)
check("незнакомое существо считается по таблице тиров",
      unknown["source"] == "сильный"
      and unknown["hp"] == S.ENEMY_TIERS["сильный"]["hp"]
      + S.ENEMY_TIERS["сильный"]["hp_per_level"] * 3, unknown)
check("тир масштабируется уровнем отряда",
      S.enemy_stats("Некто", "обычный", level=5)["hp"]
      > S.enemy_stats("Некто", "обычный", level=1)["hp"])
check("неизвестное слово тира падает в «обычный», а не в отказ",
      S.enemy_stats("Некто", "чушь")["source"] == S.DEFAULT_TIER)
check("тир без слова вовсе — тоже «обычный»",
      S.enemy_stats("Некто")["source"] == S.DEFAULT_TIER)
check("синонимы тира узнаются словами модели",
      S.enemy_tier("главарь стаи") == "вожак" and S.enemy_tier("элитный страж") == "сильный"
      and S.enemy_tier("мелкий прислужник") == "слабый")
check("роль по синониму: лучник и шаман бьют издалека",
      S.enemy_role("лучник") == S.ROLE_RANGED and S.enemy_role("шаман") == S.ROLE_RANGED)
check("роль по умолчанию — ближний бой", S.enemy_role("") == S.ROLE_MELEE)
# Потолок держится и здесь: тир с завышенными числами не пролезет мимо clean_unit_combat.
check("вожак не превышает потолок КД",
      S.enemy_stats("Некто", "вожак", level=9)["ac"] <= S.UNIT_AC_MAX)
check("книжный тролль не превышает потолок точности",
      S.enemy_stats("Тролль")["attack_bonus"] <= S.UNIT_ATTACK_MAX)
# Плоская прибавка в формуле нужна именно бестиарию: «1d6+2» у гоблина.
check("формула с прибавкой считается вместе с ней",
      S.roll_damage("1d6+2", lambda n: 3) == (5, [3]), S.roll_damage("1d6+2", lambda n: 3))
check("прибавка не попадает в список кубиков и не удваивается критом",
      S.resolve_attack(enemy(damage="1d6+2"), player(), rng=FixedRng([20]),
                       roller=lambda n: 3)["damage"] == 10,
      S.resolve_attack(enemy(damage="1d6+2"), player(), rng=FixedRng([20]),
                       roller=lambda n: 3))
check("уровень отряда — наибольший, а не средний",
      S.party_level({"Аня": player(level=1), "Бор": player(level=5)}) == 5)
check("считаются только бойцы на поле",
      S.party_level({"Аня": player(level=1), "Бор": player(level=5)}, ["Аня"]) == 1)
check("пустой отряд даёт первый уровень", S.party_level({}) == 1)

print("\n=== I. тир и роль приезжают словами из блока КАРТА")
from dnd import parse as PARSE  # noqa: E402
from dnd import prompt as PROMPT  # noqa: E402

line = PARSE._parse_enemy_line("Гоблин-лучник 15,3 (обычный, дальний)", 1)
check("пометка в скобках отделена от имени",
      line == [{"name": "Гоблин-лучник", "pos": [15, 3], "traits": "обычный, дальний"}],
      line)
pair = PARSE._parse_enemy_line("Гоблин 5,10 (слабый); Орк 6,11 (вожак, ближний)", 1)
check("у каждого врага в строке своя пометка",
      [e["traits"] for e in pair] == ["слабый", "вожак, ближний"], pair)
check("пометка перед координатами тоже читается",
      PARSE._parse_enemy_line("(сильный) Огр 3,4", 1)[0]["traits"] == "сильный")
# Квадратные скобки модель ставит вокруг КООРДИНАТ, и съесть их значило бы потерять позицию.
check("координаты в квадратных скобках не считаются пометкой",
      PARSE._parse_enemy_line("Скелет 1 [9, 8]", 1)
      == [{"name": "Скелет 1", "pos": [9, 8]}],
      PARSE._parse_enemy_line("Скелет 1 [9, 8]", 1))
check("круглые скобки без букв — это тоже координаты, а не тир",
      PARSE._parse_enemy_line("Скелет (9, 8)", 1)[0]["pos"] == [9, 8],
      PARSE._parse_enemy_line("Скелет (9, 8)", 1))
check("строка без пометки выглядит как до шага 3",
      PARSE._parse_enemy_line("Гоблин 5,10", 1) == [{"name": "Гоблин", "pos": [5, 10]}])
block = PARSE.parse_map_block("15x15", ["ВРАГ: Гоблин 8,5 (слабый, дальний)"])
check("пометка доезжает до предложения карты",
      block["enemies"][0]["traits"] == "слабый, дальний", block["enemies"])
# Промпт должен ПРОСИТЬ слова и запрещать числа: иначе модель напишет «КД 25».
check("надстройка построения просит тир и роль словами",
      "слабый" in PROMPT.BATTLE_SETUP_ADDON and "дальний" in PROMPT.BATTLE_SETUP_ADDON,
      "")
check("и прямо запрещает писать числа",
      "чисел не пиши" in PROMPT.BATTLE_SETUP_ADDON, "")

print("\n=== J. поле боя раздаёт врагам боевые числа")
field2 = S.default_battle()
field2["active"] = True
field2["width"], field2["height"] = 15, 15
field2["units"]["Аня"] = {"pos": [1, 7], "speed": 6, "is_player": True}
report = S.apply_map_block(field2, {
    "walls": [], "terrain": {},
    "enemies": [{"name": "Гоблин", "pos": [10, 7], "traits": "слабый, дальний"},
                {"name": "Пепельный жрец", "pos": [11, 5], "traits": "вожак"}]},
    level=2)
built = field2["units"]
check("врага можно ударить: у него есть здоровье и КД",
      isinstance(built["Гоблин"].get("hp"), int)
      and isinstance(built["Гоблин"].get("ac"), int), built["Гоблин"])
check("книжный гоблин взял книжные числа",
      built["Гоблин"]["hp"] == 7 and built["Гоблин"]["ac"] == 15, built["Гоблин"])
check("роль из пометки сильнее книжной",
      built["Гоблин"]["ranged"] is True, built["Гоблин"])
check("незнакомый вожак посчитан по тиру с уровнем отряда",
      built["Пепельный жрец"]["hp"]
      == S.ENEMY_TIERS["вожак"]["hp"] + S.ENEMY_TIERS["вожак"]["hp_per_level"] * 2,
      built["Пепельный жрец"])
check("отчёт говорит, откуда взялись числа каждого",
      report["stats"] == {"Гоблин": "bestiary", "Пепельный жрец": "вожак"},
      report.get("stats"))
check("игроку боевые поля так и не приписаны",
      "hp" not in built["Аня"] and "ac" not in built["Аня"], built["Аня"])
# Врага без пометки терять нельзя: он назван в прозе, и бой без него не начнётся.
plain = S.default_battle()
plain["active"] = True
S.apply_map_block(plain, {"enemies": [{"name": "Тень", "pos": [9, 9]}]})
check("враг без пометки всё равно получает числа",
      isinstance(plain["units"]["Тень"].get("hp"), int), plain["units"]["Тень"])

print("\n=== K. состояние врага уходит в промпт СЛОВОМ, без чисел")
# Тот же лудонарративный диссонанс, что и с броском попадания: без слова рассказчик
# описывает «бодрый натиск» существа, в котором осталась единица здоровья.
check("целый враг пометки не получает",
      S.unit_wound_word({"hp": 8, "max_hp": 8}) == "")
check("половина здоровья — «ранен»",
      S.unit_wound_word({"hp": 4, "max_hp": 8}) == "ранен")
check("четверть — «тяжело ранен»",
      S.unit_wound_word({"hp": 2, "max_hp": 8}) == "тяжело ранен")
check("остаток — «едва держится»",
      S.unit_wound_word({"hp": 1, "max_hp": 20}) == "едва держится")
check("юнит без чисел слова не получает",
      S.unit_wound_word({"pos": [1, 1]}) == "" and S.unit_wound_word(None) == "")
snap = PROMPT.battle_map_block({
    "active": True, "width": 15, "height": 15, "walls": [], "terrain": {},
    "units": {"Аня": {"pos": [1, 7], "speed": 6, "is_player": True},
              "Гоблин": dict(enemy(hp=2, max_hp=8, ranged=True), pos=[9, 7])}})
check("снимок карты называет состояние врага словом",
      "тяжело ранен" in snap, snap)
check("снимок сообщает, что враг бьёт издалека", "бьёт издалека" in snap, snap)
check("чисел здоровья врага в промпте нет",
      "2/8" not in snap and "хп" not in snap.lower(), snap)
# КД ищем в КАРТОЧКАХ юнитов, а не во всём блоке: схема поля нумерует строки, и «13»
# там законно стоит номером ряда. Проверять надо то, что модели рассказывают о враге.
cards = "\n".join(line for line in snap.split("\n") if "(враг)" in line or "(игрок)" in line)
check("КД врага модели не показывают",
      "КД" not in snap and "13" not in cards, cards)
check("состояние игрока на карте не дублируется: оно в его карточке",
      snap.count("ранен") == 1, snap)


print("\n=== L. дальность и прямая видимость: стена рубит атаку насмерть")
# Решение пользователя: «через стену сейчас нельзя стрелять и радиус атаки через стену
# не сработает». Дальность — свойство ПОЛЯ, а не броска, поэтому проверяется отдельно
# от resolve_attack: бросок обязан считаться и без карты.
arena = {"active": True, "ready": True, "width": 15, "height": 15,
         "walls": [[5, 5], [5, 6], [5, 7]], "terrain": {}, "units": {}}
check("клетки считаются по «шахматному королю»: диагональ — один шаг",
      S.cell_distance([0, 0], [3, 3]) == 3 and S.cell_distance([0, 0], [0, 4]) == 4)
check("мусор вместо позиции даёт заведомо недостижимое расстояние",
      S.cell_distance(None, [1, 1]) == 999)
check("луч включает обе крайние клетки",
      S.line_cells([3, 5], [7, 5])
      == [[3, 5], [4, 5], [5, 5], [6, 5], [7, 5]], S.line_cells([3, 5], [7, 5]))
check("луч в ту же клетку — одна клетка", S.line_cells([2, 2], [2, 2]) == [[2, 2]])
check("стена на пути перекрывает обзор",
      not S.has_line_of_sight(arena, [3, 5], [7, 5]))
check("чистая линия обзор не перекрывает",
      S.has_line_of_sight(arena, [3, 1], [7, 1]))
check("поле без стен видно насквозь",
      S.has_line_of_sight({"walls": []}, [0, 0], [14, 14]))
# Клетки самих участников не проверяются: фигурка, оказавшаяся в стене после
# перестройки поля, обязана и бить, и получать удары.
check("свою и целевую клетку луч не считает препятствием",
      S.has_line_of_sight(arena, [4, 5], [5, 5])
      and S.has_line_of_sight(arena, [5, 5], [6, 5]))
check("ближний бой достаёт на клетку, включая диагональ",
      S.can_attack(arena, [3, 1], [4, 2])[0] and not S.can_attack(arena, [3, 1], [5, 1])[0])
check("причина отказа — код словом, а не готовая фраза",
      S.can_attack(arena, [3, 1], [5, 1])[1] == "далеко")
check("дальний бой достаёт на RANGED_REACH клеток",
      S.can_attack(arena, [3, 1], [11, 1], ranged=True)[0]
      and not S.can_attack(arena, [3, 1], [12, 1], ranged=True)[0])
check("стена рубит и дальнюю атаку",
      S.can_attack(arena, [3, 5], [7, 5], ranged=True) == (False, "стена"),
      S.can_attack(arena, [3, 5], [7, 5], ranged=True))
check("сам себя ударить нельзя",
      S.can_attack(arena, [3, 1], [3, 1])[1] == "сам себя")
check("дальность спрашивается у самого врага: лучник достаёт дальше",
      S.can_attack(arena, [3, 1], [8, 1], enemy(ranged=True))[0]
      and not S.can_attack(arena, [3, 1], [8, 1], enemy())[0])
check("у игрока по умолчанию ближний бой",
      S.attack_reach(player()) == S.rules.MELEE_REACH)
check("другие фигуры обзор не перекрывают: строй не наказывается",
      S.has_line_of_sight({"walls": [], "units": {"Друг": {"pos": [4, 5]}}},
                          [3, 5], [5, 5]))


print("\n=== M. /attack: право на удар и его последствия")


async def scenario():
    srv = GameServer("тест")
    srv.state = S.default_state()
    w = W()
    srv.clients[w] = "Аня"
    hero = player(hp=12, max_hp=12)
    srv.state["players"]["Аня"] = hero

    def field(**kw):
        battle = S.default_battle()
        battle.update({"active": True, "ready": True, "width": 15, "height": 15})
        # Здоровья врагу с запасом: одним удачным ударом (крит 2d6+3 = до 15) его быть
        # убить нельзя, иначе проверки про «второй удар» и «стена» ловили бы то живого,
        # то убранного с поля противника — плавающий тест хуже отсутствующего.
        battle["units"] = {"Аня": {"pos": [3, 7], "speed": 6, "is_player": True},
                           "Гоблин": dict(enemy(hp=40, max_hp=40), pos=[4, 7])}
        battle.update(kw)
        return battle

    # Бить вне боя нельзя: иначе игрок получал бы «слишком далеко» там, где боя нет.
    srv.state["battle"] = S.default_battle()
    w.sent.clear()
    await srv.attack_cmd(w, "Аня", "Гоблин")
    check("вне боя атака отклонена", w.of("error") and "Бой не идёт" in w.texts(),
          w.texts())

    srv.state["battle"] = field()
    w.sent.clear()
    await srv.attack_cmd(w, "Аня", "Кто-то")
    check("несуществующая цель отклонена с перечислением своих",
          w.of("error") and "Гоблин" in w.texts(), w.texts())
    w.sent.clear()
    await srv.attack_cmd(w, "Аня", "")
    check("без аргумента показан формат и список цели",
          w.of("error") and "/attack ЦЕЛЬ" in w.texts(), w.texts())

    # Удар по соседней клетке: попадание или промах — оба исхода законны, но объявление
    # и факт для промпта должны быть в любом случае.
    srv.state["battle"] = field()
    srv.acted_this_round.clear()
    srv.state["mechanics"] = []
    w.sent.clear()
    await srv.attack_cmd(w, "Аня", "Гоблин")
    check("удар по соседней клетке разрешён", not w.of("error"), w.texts())
    check("бросок объявлен игрокам с КД и итогом",
          "против КД 13" in w.texts() and "d20=" in w.texts(), w.texts())
    check("действие потрачено", "Гоблин" in (srv.acted_this_round.get("Аня") or ""),
          srv.acted_this_round)
    facts = " | ".join(srv.state.get("mechanics") or [])
    check("факт удара ушёл в промпт ДО генерации прозы",
          ("попал по Гоблин" in facts or "промахнулся по Гоблин" in facts
           or "убил Гоблин" in facts), facts)
    # Вот то, из-за чего весь шаг: промах обязан попасть в промпт словом «промах»,
    # иначе рассказчик опишет ранение, которого механика не считала.
    if "промахнулся" in facts:
        check("промах прямо говорит, что раны нет", "раны у Гоблин нет" in facts, facts)
    else:
        check("попадание просит не менять число",
              "НЕ меняй это число" in facts or "мёртв" in facts, facts)

    w.sent.clear()
    await srv.attack_cmd(w, "Аня", "Гоблин")
    check("второй удар за раунд отклонён: действие одно",
          w.of("error") and "уже потрачены" in w.texts(), w.texts())
    check("и сказано, что оно вернётся в следующем раунде",
          "восстановится в следующем" in w.texts(), w.texts())

    # Далеко и за стеной. Оба отказа — про поле, а не про бросок.
    srv.state["battle"] = field()
    srv.state["battle"]["units"]["Гоблин"]["pos"] = [10, 7]
    srv.acted_this_round.clear()
    w.sent.clear()
    await srv.attack_cmd(w, "Аня", "Гоблин")
    check("далёкая цель отклонена, действие не потрачено",
          w.of("error") and "далеко" in w.texts() and not srv.acted_this_round,
          (w.texts(), srv.acted_this_round))
    srv.state["battle"] = field(walls=[[4, 7]])
    srv.state["battle"]["units"]["Гоблин"]["pos"] = [5, 7]
    hero["inventory"] = ["короткий лук"]
    w.sent.clear()
    await srv.attack_cmd(w, "Аня", "Гоблин")
    check("стена рубит атаку насмерть даже с луком",
          w.of("error") and "стена" in w.texts(), w.texts())
    check("лук в сумке открывает дальний бой",
          S.player_ranged(hero) and not S.player_ranged(player()))
    # С луком по чистой линии дальняя цель достаётся.
    srv.state["battle"] = field()
    srv.state["battle"]["units"]["Гоблин"]["pos"] = [9, 7]
    srv.acted_this_round.clear()
    w.sent.clear()
    await srv.attack_cmd(w, "Аня", "Гоблин")
    check("с луком дальняя цель достаётся, и это выстрел",
          not w.of("error") and "выстрел" in w.texts(), w.texts())
    hero["inventory"] = []

    print("\n=== N. смерть врага снимает его с поля")
    srv.state["battle"] = field()
    srv.state["battle"]["units"]["Гоблин"].update({"hp": 1, "max_hp": 8, "ac": 1})
    srv.acted_this_round.clear()
    srv.state["mechanics"] = []
    w.sent.clear()
    await srv.attack_cmd(w, "Аня", "Гоблин")
    # КД 1 в юните обрезается потолком до UNIT_AC_MIN=5, попадание почти гарантировано,
    # но кубик всё же кубик: проверяем связку «умер → снят → факт», когда он умер.
    if "Гоблин" not in srv.state["battle"]["units"]:
        facts = " | ".join(srv.state.get("mechanics") or [])
        check("мёртвый враг снят с поля и это сказано игрокам",
              "больше не встаёт" in w.texts(), w.texts())
        check("промпту запрещено описывать действия мёртвого",
              "НЕ описывай" in facts, facts)
    else:
        check("промах по умирающему врагу тоже законен",
              "промах" in w.texts(), w.texts())

    print("\n=== O. враги отвечают, и это происходит ДО генерации прозы")
    srv.state["battle"] = field()
    srv.state["battle"]["units"]["Гоблин"]["attack_bonus"] = 7
    srv.state["mechanics"] = []
    w.sent.clear()
    done = await srv.enemy_attacks()
    check("враг рядом атакует игрока", done and done[0][:2] == ("Гоблин", "Аня"), done)
    facts = " | ".join(srv.state.get("mechanics") or [])
    check("исход удара врага ушёл в промпт", "Гоблин" in facts, facts)
    if done and done[0][2]:
        check("попадание врага объявлено сообщением hp",
              w.of("hp"), [m.get("type") for m in w.sent])
        check("здоровье игрока уменьшилось", hero["hp"] < 12, hero["hp"])
    else:
        check("промах врага прямо говорит, что раны нет",
              "раны у Аня нет" in facts, facts)

    # Никого в досягаемости — никто не бьёт. Это и есть «сближение раундом раньше».
    srv.state["battle"] = field()
    srv.state["battle"]["units"]["Гоблин"]["pos"] = [12, 7]
    w.sent.clear()
    check("далёкий враг не бьёт", await srv.enemy_attacks() == [])
    # Лежащих не добивают: три раунда агонии существуют, чтобы отряд успел помочь.
    srv.state["battle"] = field()
    hero["hp"] = 0
    check("враг не добивает лежащего", await srv.enemy_attacks() == [])
    hero["hp"] = 12
    # Стена спасает и здесь: один аппарат геометрии на обе стороны.
    srv.state["battle"] = field(walls=[[4, 7]])
    srv.state["battle"]["units"]["Гоблин"]["pos"] = [5, 7]
    check("враг за стеной не бьёт", await srv.enemy_attacks() == [])
    # Враг без чисел (старый сейв) не атакует: выдумывать ему бонус код не имеет права.
    srv.state["battle"] = field()
    srv.state["battle"]["units"]["Гоблин"] = {"pos": [4, 7], "speed": 6,
                                              "is_player": False}
    check("враг без боевых чисел не атакует", await srv.enemy_attacks() == [])
    # На недостроенном поле драться нельзя: юнитов ещё нет.
    srv.state["battle"] = field(ready=False)
    check("на недостроенном поле враги не бьют", await srv.enemy_attacks() == [])

    print("\n=== P. действие восстанавливается следующим раундом")
    srv.state["battle"] = field()
    srv.acted_this_round["Аня"] = "Гоблин"
    srv.passed_this_round["Аня"] = "зелье"
    srv.moved_this_round["Аня"] = [3, 7]
    module = __import__("dnd.server", fromlist=["generate_scene"])
    saved = module.generate_scene

    async def fake(state, actions, rolls, model=None, secret=(), roll_details=None,
                   thinking_budget=0, role=None):
        from dnd.parse import parse_scene as ps
        return ps("### ВСЕМ\nБой продолжается.", list(state["players"])), None, "модель"

    module.generate_scene = fake
    try:
        srv.actions["Аня"] = "жду"
        await srv.resolve_round()
    finally:
        module.generate_scene = saved
    check("атака восстановлена началом раунда", srv.acted_this_round == {},
          srv.acted_this_round)
    check("вместе с передачей и перемещением: все ограничители в одном месте",
          srv.passed_this_round == {} and srv.moved_this_round == {},
          (srv.passed_this_round, srv.moved_this_round))

    print("\n=== Q. команда встроена в справку и правила стола")
    check("/attack есть в справке", "/attack" in HELP_TEXT)
    check("лежащий без сознания не атакует",
          not any(cmd.startswith("/attack") for cmd in UNCONSCIOUS_ALLOWED),
          [c for c in UNCONSCIOUS_ALLOWED if "attack" in c])
    check("отказы объясняются словами по коду причины",
          "стена" in srv.attack_refusal("стена", "Гоблин", 1)
          and "далеко" in srv.attack_refusal("далеко", "Гоблин", 1),
          srv.attack_refusal("далеко", "Гоблин", 1))
    check("единственное число клетки не ломает фразу",
          "1 клетку" in srv.attack_refusal("далеко", "Гоблин", 1),
          srv.attack_refusal("далеко", "Гоблин", 1))


asyncio.run(scenario())

print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("этап 19: попадание, урон и здоровье врага работают")
