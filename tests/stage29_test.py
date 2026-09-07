"""Этап 29: атаки от надетого оружия, кулаки как атака и вкладка «Задания».

Заявка пользователя дословно: «сейчас нет от оружия эффектов, а именно атак которые
должны появляться от того что ты одел оружие, нужно добавить механику что после одевания
определённого оружия оно давало тебе атаки которые подходят этому оружию… а так же если
у игрока нет оружия то у него есть кулаки, это тоже можно считать скиллом атаки» и «сделай
просто еще одну вкладку справа от "скиллы", это будет вкладка "задания", заготовка
на будущее».

Что здесь важно понимать про 5e: отдельных «умений атаки» в правилах НЕТ. Есть одно
действие Атака, а оружие задаёт кубик урона, характеристику, досягаемость и боеприпас;
кулак — это Безоружный удар, доступный всегда. Поэтому этап добавляет не новую боевую
систему, а ВИТРИНУ существующей плюс один настоящий пробел: ударить рукой, держа оружие,
было нельзя вовсе.

Блоки:
  A. attacks_view: что видит игрок при разном снаряжении;
  B. кулак сквозь единый путь удара (формула, характеристика, бонус, досягаемость);
  C. /punch: команда, право на удар, трата действия, факт рассказчику;
  D. лучник без стрел бьёт рукой — тот случай, ради которого /punch и нужен;
  E. витрина в снимке состояния и протокол;
  F. структурные инварианты: единственный путь удара, признак идёт сквозь, клиент
     не знает правил;
  G. справка и таблица команд.

Ни одного сетевого запроса и ни одного окна Tk: клиентская часть проверяется в
stage29_gui на настоящих виджетах.
"""
import ast
import asyncio
import json
import os
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="dnd_stage29_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import rules as R, state as S  # noqa: E402
from dnd.server import COMMAND_META, GameServer, HELP_TEXT, PROTO_VERSION  # noqa: E402
from _sources import SRC  # noqa: E402

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


class Fixed:
    """Подменный кубик: одно значение на все броски. Проверяется ПРАВИЛО, а не удача."""

    def __init__(self, value):
        self.value = value

    def randint(self, low, high):
        return max(low, min(high, self.value))


class W:
    """Подменный writer: собирает JSON-сообщения, ушедшие этому клиенту."""

    def __init__(self):
        self.sent = []

    def write(self, data):
        self.sent.append(json.loads(data.decode()))

    async def drain(self):
        pass

    def texts(self):
        return " | ".join(str(m.get("message") or "") for m in self.sent if m.get("message"))


STATS = {"СИЛ": 16, "ЛОВ": 14, "ТЕЛ": 12, "ИНТ": 10, "МДР": 10, "ХАР": 10}


def hero(**fields):
    card = dict(S.new_player(), hp=20, max_hp=20, stats=dict(STATS))
    card.update(fields)
    return card


def armed(*items, wear=(), **fields):
    """Игрок с предметами в сумке и надетым через ЕДИНСТВЕННЫЙ путь (equip_item)."""
    card = hero(inventory=[{"name": name, "uses": None} for name in items], **fields)
    for name in wear:
        S.equip_item(card, name)
    return card


def by_kind(view, kind):
    return next((entry for entry in view if entry.get("kind") == kind), None)


print("=== A. витрина атак: что игрок видит при разном снаряжении")
# Пустые руки: ровно один вариант удара, и он есть ВСЕГДА. До этого этапа игрок не видел
# ни того, что кулаком можно бить, ни формулы этого удара.
bare = S.attacks_view(hero())
check("без оружия витрина не пуста: остаётся кулак", len(bare) == 1, bare)
fist = by_kind(bare, "кулак")
check("кулак назван словом из состояния, а не строкой в двух местах",
      fist and fist["name"] == S.UNARMED_NAME, fist)
check("урон кулака — та же константа, что применит бросок",
      fist["damage"] == S.PLAYER_WEAPON_DAMAGE == "1d4", fist["damage"])
check("вид урона у кулака дробящий", fist["damage_kind"] == S.UNARMED_DAMAGE_KIND, fist)
check("кулак достаёт на одну клетку", fist["reach"] == R.MELEE_REACH == 1, fist["reach"])
check("кулак всегда готов", fist["ready"] is True, fist)
check("бьёт кулак своей командой", fist["command"] == "/punch", fist["command"])

# Надетое оружие: появляется ВТОРОЙ вариант, и это ровно то, чего просил пользователь —
# «после одевания определённого оружия оно давало тебе атаки которые подходят оружию».
sword = S.attacks_view(armed("длинный меч", wear=("длинный меч",)))
check("надетый меч добавил атаку рядом с кулаком", len(sword) == 2, sword)
blade = by_kind(sword, "оружие")
check("оружейная атака названа по оружию", blade["name"] == "длинный меч", blade["name"])
check("формула — двуручная, потому что щита нет", blade["damage"] == "1d10", blade["damage"])
check("хват объяснён строкой, а не отдельной кнопкой",
      "двумя руками 1d10" in blade["grip"] and "со щитом 1d8" in blade["grip"], blade["grip"])
check("бьёт оружие обычной командой", blade["command"] == "/attack", blade["command"])
check("кулак не исчез: с мечом в руках бить рукой законно",
      by_kind(sword, "кулак") is not None, sword)

# Щит меняет формулу того же оружия — не кнопкой, а слотом. Витрина обязана показывать
# ТУ ЖЕ формулу, которую применит бросок, иначе игрок читает одно, а получает другое.
shielded = S.attacks_view(armed("длинный меч", "щит", wear=("длинный меч", "щит")))
one_hand = by_kind(shielded, "оружие")
check("со щитом формула одноручная", one_hand["damage"] == "1d8", one_hand["damage"])
check("и хват объясняет, куда делась двуручная",
      "щит занимает руку" in one_hand["grip"], one_hand["grip"])
check("витрина и бросок считают одну формулу",
      one_hand["damage"] == S.unit_damage_formula(
          armed("длинный меч", "щит", wear=("длинный меч", "щит"))),
      one_hand["damage"])

# Двуручное без универсальности: хват назван, но выбора нет.
two = by_kind(S.attacks_view(armed("двуручный меч", wear=("двуручный меч",))), "оружие")
check("двуручное честно говорит про щит",
      two["damage"] == "2d6" and "щит с ним не взять" in two["grip"], two)

# Дальнее оружие: досягаемость и боеприпас — из того же аппарата, что проверяет удар.
bow = by_kind(S.attacks_view(armed("короткий лук", "стрелы", wear=("короткий лук",))),
              "оружие")
check("лук бьёт на дальнюю досягаемость",
      bow["ranged"] is True and bow["reach"] == R.RANGED_REACH == 8, bow)
check("боеприпас назван и посчитан",
      "стрелы" in bow["note"] and bow["ready"] is True, bow["note"])
dry = by_kind(S.attacks_view(armed("короткий лук", wear=("короткий лук",))), "оружие")
check("лук без стрел помечен как неготовый",
      dry["ready"] is False and "нечем стрелять" in dry["note"], dry)

# Бонус попадания приходит ЧИСЛОМ и совпадает с тем, что применит attack_check.
check("бонус попадания равен бонусу броска",
      blade["hit"] == R.modifier(armed("длинный меч", wear=("длинный меч",)),
                                 R.ATTACK_MELEE),
      (blade["hit"], R.modifier(armed("длинный меч", wear=("длинный меч",)),
                                R.ATTACK_MELEE)))
# Фехтовальное оружие меняет характеристику, и витрина обязана это показать: иначе игрок
# с высокой Ловкостью не поймёт, почему кинжал точнее меча.
nimble = armed("кинжал", wear=("кинжал",),
               stats={"СИЛ": 8, "ЛОВ": 18, "ТЕЛ": 12, "ИНТ": 10, "МДР": 10, "ХАР": 10})
dagger = by_kind(S.attacks_view(nimble), "оружие")
check("фехтовальный кинжал считает попадание от Ловкости",
      dagger["hit"] == R.ability_bonus(nimble, "ЛОВ", True) == 6, dagger["hit"])
# А кулак у того же персонажа — от Силы: безоружный удар фехтовальным не бывает.
check("кулак того же героя считает от Силы, а не от Ловкости",
      by_kind(S.attacks_view(nimble), "кулак")["hit"]
      == R.ability_bonus(nimble, "СИЛ", True) == 1,
      by_kind(S.attacks_view(nimble), "кулак")["hit"])
check("мусор вместо карточки даёт пустую витрину, а не исключение",
      S.attacks_view(None) == [] and S.attacks_view("Аня") == [])


print("\n=== B. кулак идёт СКВОЗЬ единый путь удара, а не подменяет числа после")
punchy = armed("длинный меч", wear=("длинный меч",))
check("формула кулака у вооружённого — кулачная",
      S.unit_damage_formula(punchy, unarmed=True) == S.PLAYER_WEAPON_DAMAGE,
      S.unit_damage_formula(punchy, unarmed=True))
check("а без признака — оружейная",
      S.unit_damage_formula(punchy) == "1d10", S.unit_damage_formula(punchy))
check("характеристика кулака у фехтовальщика — Сила",
      S.weapon_stat(nimble, unarmed=True) == "СИЛ"
      and S.weapon_stat(nimble) == "ЛОВ",
      (S.weapon_stat(nimble, unarmed=True), S.weapon_stat(nimble)))
check("прибавка к урону кулака считается от Силы",
      S.damage_bonus(nimble, unarmed=True) == S.ability_mod(nimble, "СИЛ") == -1,
      S.damage_bonus(nimble, unarmed=True))
check("бонус попадания кулаком не берёт фехтовальную поправку",
      S.unit_attack_bonus(nimble, unarmed=True) is None,
      S.unit_attack_bonus(nimble, unarmed=True))
check("attack_weapon отвечает на вопрос «оружие или рука» одним местом",
      S.attack_weapon(punchy)["name"] == "длинный меч"
      and S.attack_weapon(punchy, unarmed=True) is None,
      S.attack_weapon(punchy, unarmed=True))
check("у врага attack_weapon всегда пусто: слотов у него нет",
      S.attack_weapon({"ac": 13, "damage": "1d8"}) is None)
# Сам бросок: попадание одно и то же, урон разный. Кубик фиксирован, проверяется правило.
foe = {"ac": 5, "hp": 30, "max_hp": 30, "damage": "1d6"}
hit_weapon = S.resolve_attack(punchy, foe, rng=Fixed(15), roller=lambda n: n)
hit_fist = S.resolve_attack(punchy, foe, rng=Fixed(15), roller=lambda n: n, unarmed=True)
check("удар оружием бросает оружейную формулу",
      hit_weapon["formula"] == "1d10", hit_weapon["formula"])
check("удар кулаком — кулачную",
      hit_fist["formula"] == "1d4", hit_fist["formula"])
check("бонус попадания у обоих одинаковый: это одно и то же действие Атака",
      hit_weapon["attack"]["modifier"] == hit_fist["attack"]["modifier"],
      (hit_weapon["attack"]["modifier"], hit_fist["attack"]["modifier"]))
check("урон кулаком меньше оружейного при одинаковых кубиках",
      hit_fist["damage"] < hit_weapon["damage"],
      (hit_fist["damage"], hit_weapon["damage"]))
check("прибавка Силы к кулаку идёт, как в 5e",
      hit_fist["damage_bonus"] == S.ability_mod(punchy, "СИЛ") == 3,
      hit_fist["damage_bonus"])


def field(*enemies):
    """Поле 15×15 с врагами. Строится ИГРОВЫМ путём, как в наборах этапа 25."""
    battle = S.default_battle()
    battle.update({"active": True, "width": 15, "height": 15})
    S.apply_map_block(battle, {"enemies": [
        {"name": name, "pos": list(pos), "traits": "обычный, ближний, разумный"}
        for name, pos in enemies]}, allow_resize=False)
    battle["ready"] = True
    return battle


def server(player, *enemies, at=(6, 8)):
    """Сервер с одним игроком на готовом поле. Ни одного сетевого запроса."""
    srv = GameServer("тест")
    srv.state = S.default_state()
    srv.state["players"]["Аня"] = player
    srv.state["host"] = "Аня"
    battle = field(*enemies)
    battle["units"]["Аня"] = {"pos": list(at), "speed": 6, "is_player": True}
    srv.state["battle"] = battle
    srv.state["scene_type"] = "бой"
    writer = W()
    srv.clients[writer] = "Аня"
    return srv, writer


async def punch_scenarios():
    print("\n=== C. /punch: команда есть, действие тратится, факт уходит рассказчику")
    srv, w = server(armed("длинный меч", wear=("длинный меч",)), ("Гоблин", (7, 8)))
    # Кубик подменяется в rules, а не в state: бросок попадания идёт через
    # rules.roll_d20, и подмена state.random его не задела бы вовсе — набор
    # проверял бы удачу вместо правила.
    saved, R.random = R.random, Fixed(19)
    try:
        await srv.handle(w, "Аня", {"command": "/punch Гоблин"})
    finally:
        R.random = saved
    check("удар кулаком объявлен игрокам",
          "удар кулаком" in w.texts(), w.texts())
    check("действие раунда потрачено именно на него",
          "кулаком" in srv.acted_this_round.get("Аня", ""),
          srv.acted_this_round)
    facts = " | ".join(srv.state["mechanics"])
    check("факт лёг в механику ДО прозы", "Гоблин" in facts, facts)
    goblin = (srv.state["battle"]["units"].get("Гоблин") or {})
    check("враг получил урон", goblin.get("hp", 99) < 7
          or "Гоблин" not in srv.state["battle"]["units"], goblin)
    # Второй удар в тот же раунд отбивается тем же отказом, что у /attack: действие одно.
    w.sent.clear()
    await srv.handle(w, "Аня", {"command": "/punch Гоблин"})
    check("второй удар за раунд отбит, и сказано чем занят",
          "уже потрачено" in w.texts() and "кулаком" in w.texts(), w.texts())

    print("\n=== C2. отказы /punch говорят про кулак, а не про меч")
    srv, w = server(armed("длинный меч", wear=("длинный меч",)), ("Гоблин", (14, 14)))
    await srv.handle(w, "Аня", {"command": "/punch Гоблин"})
    check("кулаком не достать через полкарты",
          "слишком далеко" in w.texts() and "1 клетку" in w.texts(), w.texts())
    w.sent.clear()
    await srv.handle(w, "Аня", {"command": "/punch"})
    check("без цели подсказан формат именно /punch",
          "/punch ЦЕЛЬ" in w.texts(), w.texts())
    check("действие при отказе не потрачено", "Аня" not in srv.acted_this_round,
          srv.acted_this_round)

    print("\n=== D. лучник без стрел: то, ради чего /punch и нужен")
    # Раньше это был тупик: /attack отказывал по боеприпасу, а другого удара не было.
    srv, w = server(armed("короткий лук", wear=("короткий лук",)), ("Гоблин", (7, 8)))
    await srv.handle(w, "Аня", {"command": "/attack Гоблин"})
    check("выстрел без стрел отбит", "Стрелять нечем" in w.texts(), w.texts())
    check("и отказ САМ называет выход — кулак", "/punch" in w.texts(), w.texts())
    check("действие не потрачено на несостоявшийся выстрел",
          "Аня" not in srv.acted_this_round, srv.acted_this_round)
    w.sent.clear()
    saved, R.random = R.random, Fixed(19)
    try:
        await srv.handle(w, "Аня", {"command": "/punch Гоблин"})
    finally:
        R.random = saved
    check("рукой лучник ударил вплотную", "удар кулаком" in w.texts(), w.texts())
    check("и это стоило ему действия", "Аня" in srv.acted_this_round, srv.acted_this_round)
    # Стрелы при этом не тратились: их нет, и списывать нечего.
    check("боеприпас не списан ниоткуда",
          S.weapon_ammo(srv.state["players"]["Аня"])["have"] == 0)

    print("\n=== E. витрина едет в снимке состояния адресату")
    srv, w = server(armed("длинный меч", wear=("длинный меч",)), ("Гоблин", (7, 8)))
    view = srv.state_for("Аня")
    check("поле attacks есть в снимке", isinstance(view.get("attacks"), list), view.keys())
    check("в нём и оружие, и кулак",
          {entry["kind"] for entry in view["attacks"]} == {"оружие", "кулак"},
          view["attacks"])
    check("витрина собрана тем же attacks_view, что проверен выше",
          view["attacks"] == S.attacks_view(srv.state["players"]["Аня"]))
    # Чужая витрина не приезжает: как spellbook и сумка, это личное дело адресата.
    srv.state["players"]["Бор"] = armed("двуручный меч", wear=("двуручный меч",))
    other = srv.state_for("Бор")
    check("у другого игрока своя витрина, а не чужая",
          by_kind(other["attacks"], "оружие")["name"] == "двуручный меч",
          other["attacks"])
    check("новичок без карточки получает пустую витрину, а не исключение",
          srv.state_for("Никто")["attacks"] == [])


asyncio.run(punch_scenarios())


print("\n=== F. структурные инварианты")
# Исходники берём из реестра, а не открываем по имени: перенос механики в подпакет
# (этапы 35-36) не должен превращать проверку «путь один» в проверку одного файла.
state_source = SRC.source("dnd/state.py")
server_source = SRC.source("dnd/server.py")
client_source = SRC.source("ui/client.py")

# Удар остаётся ОДНИМ путём. Вторая реализация «удара кулаком» рядом с обычным ударом —
# ровно тот дефект, из-за которого реакция не работала четыре этапа (MEASUREMENTS, 26).
check("resolve_attack по-прежнему единственный расчёт удара",
      SRC.defs("resolve_attack") == 1 and SRC.count("def resolve_unarmed") == 0,
      SRC.defs("resolve_attack"))
check("attack_cmd один, и /punch зовёт его же",
      server_source.count("async def attack_cmd") == 1
      and "await self.attack_cmd(writer, name, argument, unarmed=True)" in server_source)
check("deal_attack тоже один",
      server_source.count("async def deal_attack") == 1)
# Слот оружия читается через attack_weapon, а не четырьмя независимыми чтениями: иначе
# признак «бью рукой» можно забыть в одном из них, и попадание посчитается мечом, а урон
# кулаком. Ищем по ВСЕМУ пакету: SLOT_WEAPON с этапа 36 живёт в dnd/content/items.py, и
# новое чтение слота могло бы появиться рядом с ним, а не в state.py.
weapon_readers = set()
for _path, _tree in SRC.trees():
    for node in ast.walk(_tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for inner in ast.walk(node):
            if isinstance(inner, ast.Call) and isinstance(inner.func, ast.Name) \
                    and inner.func.id == "worn_info" and len(inner.args) >= 2 \
                    and isinstance(inner.args[1], ast.Name) \
                    and inner.args[1].id == "SLOT_WEAPON":
                weapon_readers.add(node.name)
check("слот оружия для БОЕВЫХ чисел читает только attack_weapon",
      weapon_readers == {"attack_weapon", "player_ranged", "weapon_ammo", "attacks_view"},
      sorted(weapon_readers))
# Признак unarmed обязан идти сквозь всю четвёрку, иначе расчёты разойдутся молча.
# unit_damage_formula, weapon_stat, unit_attack_bonus и attack_weapon с этапа 47 живут
# в dnd/battle/stats.py, остальные — в state.py; ищем по всему пакету.
for name in ("unit_damage_formula", "weapon_stat", "damage_bonus", "unit_attack_bonus",
             "resolve_attack", "attack_weapon", "attack_hit_bonus"):
    node = next(n for _path, _tree in SRC.trees()
                for n in ast.walk(_tree)
                if isinstance(n, ast.FunctionDef) and n.name == name)
    args = [arg.arg for arg in node.args.args]
    check(f"{name} принимает признак unarmed", "unarmed" in args, args)
# Витрина оружия живёт в слое боя и зовётся сервером один раз. Витрина заклинаний
# (spellbook_view), рядом с которой она когда-то стояла, уехала этапом 38 в
# dnd/content/spells/reading.py: она отвечает по книге, а эта считает по карточке бойца.
# С этапа 51 витрина — в dnd/battle/combat.py (слой применения боя), куда переехали
# её соседи weapon_ammo и player_speed; state.py держит только фасад.
combat_source = SRC.source("dnd/battle/combat.py")
check("attacks_view объявлен в слое боя, а не в сервере",
      "def attacks_view" in combat_source and "def attacks_view" not in server_source)
check("и зовётся из сервера один раз",
      server_source.count("attacks_view(me)") == 1
      and server_source.count("attacks_view") == 3,  # импорт ×2 + вызов
      server_source.count("attacks_view"))
# Инвариант 2: клиент не знает ни формул, ни каталога оружия.
client_tree = ast.parse(client_source, filename="client.py")
check("клиент не импортирует dnd",
      not any(str(getattr(node, "module", "") or "").startswith("dnd")
              or any(alias.name.startswith("dnd") for alias in getattr(node, "names", []))
              for node in ast.walk(client_tree)
              if isinstance(node, (ast.Import, ast.ImportFrom))))
for token in ("PLAYER_WEAPON_DAMAGE", "UNARMED_NAME", "versatile", "finesse",
              "MELEE_REACH", "PROFICIENCY_BONUS"):
    check(f"копии «{token}» в клиенте нет", token not in client_source, token)
client_consts = {}
for node in client_tree.body:
    if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
        try:
            client_consts[node.targets[0].id] = ast.literal_eval(node.value)
        except (ValueError, TypeError, SyntaxError):
            continue
check("протокол поднят и совпадает у клиента с сервером",
      client_consts.get("CLIENT_PROTO") == PROTO_VERSION == 24,
      (client_consts.get("CLIENT_PROTO"), PROTO_VERSION))


print("\n=== G. справка и таблица команд знают про /punch")
check("/punch есть в таблице команд",
      any(key.split()[0] == "/punch" for key in COMMAND_META), sorted(COMMAND_META))
check("и лежачему запрещён, как удар",
      COMMAND_META.get("/punch ЦЕЛЬ") is False, COMMAND_META.get("/punch ЦЕЛЬ"))
check("справка упоминает /punch", "/punch" in HELP_TEXT)
check("и объясняет, зачем он при оружии в руках",
      "даже если оружие в руках" in HELP_TEXT)

print()
if bad:
    print(f"ПРОВАЛЫ ({len(bad)}):")
    for name in bad:
        print("  - " + name)
    sys.exit(1)
print(f"этап 29: все проверки прошли ({TMP})")
