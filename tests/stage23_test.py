"""Этап 23: добыча с павших противников. Единственный способ получить вещь без хоста.

Что здесь проверяется и почему именно это.

ШАГ 1 — ПУЛ ПРИВЯЗАН К СУЩЕСТВУ, А НЕ К СЦЕНЕ. Гоблин роняет то, что носил гоблин,
где бы его ни встретили. Порядок источников тот же, что у боевых чисел: бестиарий по
имени сильнее таблицы тиров, и незнакомое существо получает пул по тиру — ровно как hp
и КД. Пустой пул обязан быть НОРМАЛЬНЫМ исходом, иначе за десять боёв отряд обрастает
мусором.

ШАГ 2 — ТИР ПЕРЕЖИВАЕТ БОЙ. Тир модель называет ОДИН РАЗ, словом в блоке КАРТА. Раньше
поле source выбрасывалось как отчётное, и восстановить его было нечем: вожак ронял бы
добычу рядового. Теперь source живёт в юните и переживает чистку сейва.

ШАГ 3 — ПАВШИЙ ЗАПОМИНАЕТСЯ ТАМ, ГДЕ УМИРАЕТ. Добыча считается в конце боя, а к тому
моменту юнита в units уже нет — его снял apply_unit_hp. Список ведётся ВНУТРИ него, а не
на четырёх местах, откуда врагу наносят урон (удар, площадь, склянка, реакция): пятое
такое место однажды появилось бы без записи.

ШАГ 4 — КОД РЕШАЕТ, МОДЕЛЬ ОПИСЫВАЕТ. Ни одного нового пути в сумку (apply_items) и ни
одного нового пути к золоту (grant_gold). Рассказчику уходит готовый факт с запретом
дописывать находки — тот же приём, которым лечился лудонарративный разрыв в уроне.

Ни одного сетевого запроса: генерация сцены не вызывается вовсе.
"""
import ast
import asyncio
import json
import os
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="dnd_stage23_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import loot as L, prompt as P, state as S  # noqa: E402
from dnd.server import GameServer  # noqa: E402
from _sources import SRC  # noqa: E402

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


class Fixed:
    """Подменный кубик: одно значение на все броски. Нужен там, где проверяется ПРАВИЛО,
    а не удача: случайный шанс означал бы случайный результат теста."""

    def __init__(self, value):
        self.value = value

    def randint(self, low, high):
        return max(low, min(high, self.value))


class Steps:
    """Кубик по списку: значения по порядку, последнее повторяется. Нужен там, где
    важен ПОРЯДОК бросков — например, «первый шанс выпал, второй нет»."""

    def __init__(self, values):
        self.values = list(values)

    def randint(self, low, high):
        value = self.values.pop(0) if len(self.values) > 1 else self.values[0]
        return max(low, min(high, value))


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


def names_of(player):
    return [item["name"] for item in S.clean_inventory(player.get("inventory"))]


print("=== A. пулы добычи: только каталог, разумные шансы, пустой пул законен")
# Названия ОБЯЗАНЫ быть записями каталога: вещь вне него ложится в сумку без поведения,
# и «ржавый кинжал» нельзя будет применить. Проверяется по всем пулам сразу, а не глазами
# — новая запись бестиария иначе однажды уехала бы в сумки безмолвной.
pools = [("бестиарий", name, entry) for name, entry in S.BESTIARY.items()]
pools += [("тир", name, entry) for name, entry in S.ENEMY_TIERS.items()]
for source, name, entry in pools:
    for item, chance in entry.get("loot") or ():
        check(f"{source} «{name}»: «{item}» есть в каталоге",
              S.item_info(item) is not None, item)
        # Шанс 100 сделал бы вещь обязательной, и «пустой пул — нормальный исход»
        # перестало бы работать: каждый бой давал бы гарантированную находку.
        check(f"{source} «{name}»: шанс «{item}» в разумных пределах",
              isinstance(chance, int) and 0 < chance < 100, chance)
    gold = entry.get("gold")
    if gold is not None:
        # Монеты формулой кубиков, а не константой: «пара монет» — это разброс.
        check(f"{source} «{name}»: золото формулой кубиков",
              isinstance(gold, str) and S.roll_damage(gold, lambda n: 1)[1], gold)
empty = [name for name, entry in S.BESTIARY.items() if not entry.get("loot")]
check("есть существа БЕЗ добычи: у зверей и нежити взять нечего", bool(empty), empty)
check("у каждого тира пул есть: незнакомое существо не должно быть беднее книжного",
      all(entry.get("loot") for entry in S.ENEMY_TIERS.values()),
      [name for name, entry in S.ENEMY_TIERS.items() if not entry.get("loot")])

print("\n=== B. loot_pool: бестиарий сильнее тира, имя со свитой узнаётся")
check("книжное существо берёт пул из бестиария",
      S.loot_pool("Гоблин")[0] == S.BESTIARY["гоблин"]["loot"], S.loot_pool("Гоблин"))
check("имя с номером и свитой всё равно узнаётся",
      S.loot_pool("Гоблин-стражник 2")[0] == S.BESTIARY["гоблин"]["loot"],
      S.loot_pool("Гоблин-стражник 2"))
check("длинный ключ раньше короткого: у лучника свой пул",
      S.loot_pool("Гоблин-лучник")[0] == S.BESTIARY["гоблин-лучник"]["loot"],
      S.loot_pool("Гоблин-лучник"))
check("бестиарий сильнее тира даже при названном тире",
      S.loot_pool("Гоблин", "вожак")[0] == S.BESTIARY["гоблин"]["loot"],
      S.loot_pool("Гоблин", "вожак"))
check("нежить не роняет ничего, и это не сбой",
      S.loot_pool("Скелет") == ((), ""), S.loot_pool("Скелет"))
check("незнакомое существо берёт пул ПО ТИРУ",
      S.loot_pool("Culty Thing", "вожак")[0] == S.ENEMY_TIERS["вожак"]["loot"],
      S.loot_pool("Culty Thing", "вожак"))
check("неизвестный тир падает в обычный, как и его hp",
      S.loot_pool("Culty Thing", "")[0] == S.ENEMY_TIERS[S.DEFAULT_TIER]["loot"],
      S.loot_pool("Culty Thing", ""))
check("подложенное в сейв слово тиром не становится",
      S.loot_pool("Culty Thing", "мусор")[0] == S.ENEMY_TIERS[S.DEFAULT_TIER]["loot"],
      S.loot_pool("Culty Thing", "мусор"))
check("пустое имя не роняет вызов", S.loot_pool("", "")[0] is not None)

print("\n=== C. roll_loot: кубик решает, потолки держатся")
one = [{"name": "Гоблин", "source": "bestiary"}]
# Ожидание пополнено этапом 25 (шаг 2): с тела падает И носимое (loot), И НАДЕТОЕ (kit).
# Оба источника у гоблина непустые, поэтому «шанс 1» отдаёт объединение, а не только пул.
GOBLIN_ALL = [item for item, _c in S.BESTIARY["гоблин"]["loot"]] \
    + list(S.creature_kit("Гоблин"))
check("шанс 1 выпадает всегда: пул и надетое отдаются целиком",
      S.roll_loot(one, rng=Fixed(1))["items"] == GOBLIN_ALL,
      S.roll_loot(one, rng=Fixed(1)))
check("шанс 100 не выпадает никогда: пустая добыча законна",
      S.roll_loot(one, rng=Fixed(100))["items"] == [],
      S.roll_loot(one, rng=Fixed(100)))
# Порог сравнивается как «выпало <= шанс»: ровно на шансе вещь падает, на единицу
# выше — нет. Иначе шанс 25 значил бы то же, что 24 или 26, и таблица врала бы.
торч = S.BESTIARY["гоблин"]["loot"][0][1]
check("на самом пороге шанса вещь падает",
      "факел" in S.roll_loot(one, rng=Fixed(торч))["items"], торч)
check("на единицу выше порога — нет",
      "факел" not in S.roll_loot(one, rng=Fixed(торч + 1))["items"], торч + 1)
# Монеты: формула даёт единицы МОНЕТЫ СУЩЕСТВА, а множитель LOOT_COIN переводит их
# в медяки хранения. У гоблина «1d4», то есть 4 серебряных на максимуме, — в 5e при нём
# лежит именно серебро, а не золото.
#
# Кубик LOOT_GOLD_CHANCE, а не 100: с этапа 25 монеты падают НЕ ВСЕГДА, и «шанс 100»
# теперь означает пустые карманы. Значение выбрано ровно на пороге кошелька, чтобы
# вещи (шансы 25 и 10) при этом не выпали и не мешали читать сумму.
монетный = S.LOOT_GOLD_CHANCE
check("монеты считаются формулой и переводятся в медяки",
      S.roll_loot(one, rng=Fixed(монетный), roller=lambda n: n)["gold"] == 4 * S.LOOT_COIN,
      S.roll_loot(one, rng=Fixed(монетный), roller=lambda n: n))
check("и складываются в разумную для 5e сумму, а не в горы золота",
      S.money_line(S.roll_loot(one, rng=Fixed(монетный),
                               roller=lambda n: n)["gold"]) == "4 см",
      S.money_line(S.roll_loot(one, rng=Fixed(монетный), roller=lambda n: n)["gold"]))
# Пул носимого у нежити пуст, кошелька у мертвеца нет — а вот меч в костяных пальцах
# есть (этап 25, шаг 2). Раньше здесь проверялось «ни вещей, ни монет»: тогда оружия
# в каталоге не было вовсе, и падать с скелета было нечему.
skeleton = S.roll_loot([{"name": "Скелет", "source": "bestiary"}], rng=Fixed(1))
check("с нежити падает надетое оружие, но не монеты",
      skeleton["items"] == list(S.creature_kit("Скелет")) and skeleton["gold"] == 0,
      skeleton)
check("а у зверя нет ни карманов, ни снаряжения",
      # damaged (этап 25, шаг 3) — что из найденного снято С ТЕЛА: у зверя пусто и оно.
      S.roll_loot([{"name": "Волк", "source": "bestiary"}], rng=Fixed(1))
      == {"items": [], "gold": 0, "damaged": []},
      S.roll_loot([{"name": "Волк", "source": "bestiary"}], rng=Fixed(1)))
# Повторы НЕ склеиваются здесь: два факела с двух гоблинов — два заряда, и складывать
# их умеет apply_items. Своей арифметики зарядов у добычи быть не должно.
pair = S.roll_loot(one * 2, rng=Fixed(1))
check("повторы остаются повторами: заряды складывает apply_items",
      pair["items"].count("факел") == 2, pair)
many = S.roll_loot(one * 20, rng=Fixed(1))
check("предметов не больше потолка набора",
      len(many["items"]) == S.LOOT_ITEMS_MAX, len(many["items"]))
check("павших считается не больше потолка списка",
      S.roll_loot(one * 200, rng=Fixed(монетный), roller=lambda n: 1)["gold"]
      == S.LOOT_MAX_FALLEN * S.LOOT_COIN,
      S.roll_loot(one * 200, rng=Fixed(монетный), roller=lambda n: 1)["gold"])
check("мусор вместо списка не роняет вызов",
      S.roll_loot("строка", rng=Fixed(1)) == {"items": [], "gold": 0, "damaged": []}
      and S.roll_loot([None, 42, {}], rng=Fixed(1))["items"] == [])
# Пул с опечаткой не должен уронить в сумку вещь без поведения. Проверяется подменой
# каталога: сами записи сторожит блок A, а здесь — устойчивость самого броска.
saved_pool = S.BESTIARY["крыса"].get("loot")
S.BESTIARY["крыса"]["loot"] = (("несуществующая вещь", 99),)
try:
    check("название вне каталога в добычу не попадает",
          S.roll_loot([{"name": "Крыса", "source": "bestiary"}],
                      rng=Fixed(1))["items"] == [])
finally:
    if saved_pool is None:
        S.BESTIARY["крыса"].pop("loot", None)
    else:
        S.BESTIARY["крыса"]["loot"] = saved_pool

print("\n=== D. делёж: по одному предмету, монеты поровну, остаток первому")
check("предметы раздаются ПО КРУГУ, а не все первому",
      S.split_loot(["a", "b", "c"], ["Аня", "Борис"])
      == {"Аня": ["a", "c"], "Борис": ["b"]},
      S.split_loot(["a", "b", "c"], ["Аня", "Борис"]))
check("один игрок берёт всё", S.split_loot(["a", "b"], ["Аня"]) == {"Аня": ["a", "b"]})
check("без получателей делёж пустой, а не падение",
      S.split_loot(["a"], []) == {} and S.split_loot(["a"], None) == {})
check("монеты делятся поровну", S.split_gold(6, ["Аня", "Борис"]) == {"Аня": 3, "Борис": 3})
check("остаток достаётся первому, а не воздуху",
      S.split_gold(7, ["Аня", "Борис"]) == {"Аня": 4, "Борис": 3},
      S.split_gold(7, ["Аня", "Борис"]))
check("монет меньше, чем людей: первый получает всё, нулей в дележе нет",
      S.split_gold(1, ["Аня", "Борис"]) == {"Аня": 1},
      S.split_gold(1, ["Аня", "Борис"]))
check("ноль монет не делится", S.split_gold(0, ["Аня"]) == {})
check("мусор в сумме превращается в ноль",
      S.split_gold(-5, ["Аня"]) == {} and S.split_gold("много", ["Аня"]) == {})

print("\n=== E. grant_gold: единственный путь пополнения кошелька")
wallet = dict(S.new_player())
check("деньги прибавляются и возвращается прибавка",
      S.grant_gold(wallet, 7) == 7 and wallet["gold"] == 7, wallet["gold"])
check("второе начисление складывается",
      S.grant_gold(wallet, 3) == 3 and wallet["gold"] == 10, wallet["gold"])
check("отрицательное начисление ничего не отнимает: это ПУТЬ ПОПОЛНЕНИЯ",
      S.grant_gold(wallet, -100) == 0 and wallet["gold"] == 10, wallet["gold"])
rich = dict(S.new_player(), gold=S.MONEY_MAX)
check("потолок кошелька держится и здесь",
      S.grant_gold(rich, 100) == 0 and rich["gold"] == S.MONEY_MAX, rich["gold"])
check("мусор вместо карточки не роняет", S.grant_gold(None, 5) == 0)

print("\n=== F. источник чисел переживает бой и сейв")
# Тир модель называет ОДИН РАЗ, в блоке КАРТА. Без этого поля добыча незнакомого
# существа выбиралась бы по тиру «обычный» независимо от того, что сказала модель.
built = S.default_battle()
built.update({"active": True, "width": 15, "height": 15})
report = S.apply_map_block(built, {"enemies": [
    {"name": "Тёмный жрец", "pos": [8, 8], "traits": "вожак, дальний"},
    {"name": "Гоблин", "pos": [9, 9]},
]}, allow_resize=False)
check("незнакомому существу источником стал НАЗВАННЫЙ тир",
      built["units"]["Тёмный жрец"].get("source") == "вожак",
      built["units"]["Тёмный жрец"].get("source"))
check("книжному существу источником стал бестиарий",
      built["units"]["Гоблин"].get("source") == "bestiary",
      built["units"]["Гоблин"].get("source"))
check("и отчёт хосту про источник не потерялся", report.get("stats"), report.get("stats"))
reloaded = S.clean_battle(built)
check("источник переживает чистку сейва",
      reloaded["units"]["Тёмный жрец"]["source"] == "вожак",
      reloaded["units"]["Тёмный жрец"])
check("подложенное в сейв слово источником не становится",
      "source" not in S.clean_unit_combat({"hp": 5, "source": "мусор"}),
      S.clean_unit_combat({"hp": 5, "source": "мусор"}))
check("unit_loot_source читает только законные слова",
      S.unit_loot_source({"source": "вожак"}) == "вожак"
      and S.unit_loot_source({"source": "мусор"}) == ""
      and S.unit_loot_source({}) == "" and S.unit_loot_source(None) == "")
# Источник — служебное поле, и модель его видеть не должна: тир в снимке карты
# подсказал бы ей, насколько опасен враг, тогда как числа врага ей не показывают вовсе.
snapshot = P.battle_map_block(dict(built, ready=True))
check("источник чисел в промпт не уходит",
      "вожак" not in snapshot and "bestiary" not in snapshot, snapshot[:200])

print("\n=== G. павший записывается там, где умирает")
field = {"active": True, "ready": True, "width": 15, "height": 15, "walls": [],
         "terrain": {}, "units": {
             "Гоблин": dict(S.enemy_stats("Гоблин"), pos=[4, 6], speed=6, is_player=False),
             "Аня": {"pos": [1, 7], "speed": 6, "is_player": True}}}
S.apply_unit_hp(field, "Гоблин", -3)
check("раненый в список павших не попадает", field.get("fallen") in (None, []),
      field.get("fallen"))
S.apply_unit_hp(field, "Гоблин", -99)
# Запись пополнена этапами 25 и 81: роль и природа восстанавливают добычу,
# исходный запас HP позволяет честно считать потери отряда после снятия фигурки.
check("убитый записан с именем, источником, HP, ролью и природой",
      field["fallen"] == [{"name": "Гоблин", "source": "bestiary",
                            "max_hp": 7,
                            "ranged": False, "nature": S.NATURE_THINKING}],
      field.get("fallen"))
check("и снят с поля тем же вызовом", "Гоблин" not in field["units"], list(field["units"]))
# Список ведёт apply_unit_hp, значит любой источник урона попадает в него сам: удар,
# площадь, склянка и реакция ходят одним путём (это сторожит структурная проверка ниже).
field["units"]["Крыса"] = dict(S.enemy_stats("Крыса"), pos=[5, 6], speed=6,
                               is_player=False)
S.apply_unit_hp(field, "Крыса", -99)
check("второй павший дописывается, а не заменяет первого",
      [entry["name"] for entry in field["fallen"]] == ["Гоблин", "Крыса"],
      field["fallen"])
check("игрок в список павших не попадает вовсе",
      S.apply_unit_hp(field, "Аня", -99)["reason"] == "is_player"
      and len(field["fallen"]) == 2, field["fallen"])
overflow = {"units": {}, "fallen": [{"name": f"труп {i}", "source": ""}
                                    for i in range(S.LOOT_MAX_FALLEN)]}
overflow["units"]["Гоблин"] = dict(S.enemy_stats("Гоблин"), pos=[0, 0], is_player=False)
S.apply_unit_hp(overflow, "Гоблин", -99)
check("список павших не растёт выше потолка: он живёт в сейве",
      len(overflow["fallen"]) == S.LOOT_MAX_FALLEN, len(overflow["fallen"]))
check("но с поля враг снимается всё равно",
      "Гоблин" not in overflow["units"], list(overflow["units"]))
check("clean_fallen выбрасывает мусор и чужие слова",
      S.clean_fallen([{"name": "Гоблин", "source": "bestiary", "nature": "разумный"},
                      {"name": "X", "source": "мусор"}, "строка", {"name": ""}, 42])
      == [{"name": "Гоблин", "source": "bestiary", "ranged": False,
           "nature": S.NATURE_THINKING},
          {"name": "X", "source": "", "ranged": False, "nature": S.NATURE_BEAST}],
      S.clean_fallen([{"name": "Гоблин", "source": "bestiary", "nature": "разумный"},
                      {"name": "X", "source": "мусор"}, "строка", {"name": ""}, 42]))
check("старый сейв без поля получает пустой список",
      S.clean_battle({"active": True})["fallen"] == []
      and S.default_battle()["fallen"] == [])
check("поле павших переживает normalize",
      S.normalize({"battle": dict(S.default_battle(), fallen=[{"name": "Гоблин"}])}
                  )["battle"]["fallen"]
      == [{"name": "Гоблин", "source": "", "ranged": False,
           "nature": S.NATURE_BEAST}])


def server(*names):
    """Сервер с игроками и пустыми сумками. Ни одного сетевого запроса."""
    srv = GameServer("тест")
    srv.state = S.default_state()
    writers = {}
    for name in names:
        writer = W()
        srv.clients[writer] = name
        srv.state["players"][name] = dict(S.new_player(), hp=20, max_hp=20)
        writers[name] = writer
    return srv, writers


def arena(srv, **units):
    """Готовое поле 15×15: игроки из состояния, враги по имени через enemy_stats."""
    battle = S.default_battle()
    battle.update({"active": True, "ready": True, "width": 15, "height": 15})
    battle["units"] = {}
    for index, name in enumerate(srv.state["players"]):
        battle["units"][name] = {"pos": [3, 6 + index], "speed": 6, "is_player": True}
    for name, pos in units.items():
        stats = S.enemy_stats(name)
        battle["units"][name] = dict(stats, pos=list(pos), speed=6, is_player=False)
    srv.state["battle"] = battle
    srv.battle_had_foes = True
    return battle


async def scenario():
    print("\n=== H. конец боя: добыча выдаётся до снятия карты")
    srv, w = server("Аня")
    field = arena(srv, Гоблин=[4, 6])
    S.apply_unit_hp(field, "Гоблин", -99)
    saved, L.random = L.random, Fixed(1)
    try:
        closed = await srv.close_if_won(1)
    finally:
        L.random = saved
    anya = srv.state["players"]["Аня"]
    check("бой закрылся по факту", closed and not srv.state["battle"]["active"],
          srv.state["battle"]["active"])
    # С этапа 25 (шаг 2) в набор входит и надетое гоблином: меч, щит, кожаный доспех.
    # Пять предметов на одного игрока — ровно та причина, по которой LOOT_KIT_CHANCE
    # низкий; здесь кубик подменён, чтобы проверялось ПРАВИЛО, а не удача.
    check("вещи из пула гоблина и его снаряжение легли в сумку",
          names_of(anya) == ["факел", "фляга масла"] + list(S.creature_kit("Гоблин")),
          names_of(anya))
    check("монеты с павшего зачислены", anya["gold"] > 0, anya["gold"])
    facts = list(srv.state["mechanics"])
    check("победа, добыча и опыт — отдельные строки без обрезки",
          len(facts) == 3 and "бой закончен" in facts[0] and "Опыт" in facts[2], facts)
    check("факт добычи запрещает дописывать находки И называет их",
          "НЕ добавляй других находок" in facts[1] and "факел" in facts[1], facts[1])
    check("каждая строка влезает в предел без обрезки",
          all(len(fact) <= S.MECHANICS_CHARS for fact in facts),
          [len(fact) for fact in facts])
    check("список павших очищен: второй раз добыча не выдастся",
          srv.state["battle"]["fallen"] == [], srv.state["battle"]["fallen"])
    check("добыча объявлена игрокам отдельным типом items",
          [m for m in w["Аня"].of("items") if m.get("source") == "loot"],
          w["Аня"].of("items"))
    check("в строке объявления не выдумывается «кто выдал»",
          "обыскал павших" in w["Аня"].texts(), w["Аня"].texts())
    check("монеты объявлены отдельно от вещей",
          "Монеты с павших" in w["Аня"].texts(), w["Аня"].texts())
    # Повторный вызов идемпотентен: battle_had_foes сброшен, и второго набора нет.
    before = list(names_of(anya))
    await srv.close_if_won(2)
    check("второй вызов не выдаёт добычу заново", names_of(anya) == before,
          names_of(anya))

    print("\n=== I. пустой пул и зверь: бой кончается без находок")
    srv, w = server("Аня")
    field = arena(srv, Волк=[4, 6])
    S.apply_unit_hp(field, "Волк", -99)
    saved, L.random = L.random, Fixed(1)
    try:
        await srv.close_if_won(1)
    finally:
        L.random = saved
    check("со зверя не падает ничего", names_of(srv.state["players"]["Аня"]) == [],
          names_of(srv.state["players"]["Аня"]))
    check("и золота тоже", srv.state["players"]["Аня"]["gold"] == 0)
    # РЕШЕНИЕ ПЕРЕСМОТРЕНО В ЭТАПЕ 34. Здесь стояло «лишней строки рассказчику не уехало:
    # молчание дешевле пустого факта», и это была экономия промпта в чистом виде. Живая
    # партия показала цену такой экономии: не получив факта о добыче, модель придумала её
    # сама — железный кинжал, горсть серебра, костяной амулет и силовой кристалл за одну
    # сессию, ни одного из них в сумках. Игрок два раунда «забирал амулет», которого не
    # существовало, и записал в отзыв: «игрокам так и хочется чтото найти, а нейросеть
    # подыгрывает, по итогу игрок ничего не получает и игроку не приятно».
    #
    # Молчание оказалось дороже пустого факта, потому что модель не различает «нечего»
    # и «мне не сказали». Теперь пустая добыча — тоже факт, и он запрещающий.
    check("пустая добыча объявляется фактом, а не молчанием",
          len(srv.state["mechanics"]) == 3
          and "не нашлось НИЧЕГО" in srv.state["mechanics"][1], srv.state["mechanics"])
    check("но бой всё равно закончился", not srv.state["battle"]["active"])
    # Нежить: оружие падает, монет нет. Проверяется вместе с концом боя, потому что
    # именно здесь видно, что кошелёк остался пустым при непустой добыче.
    srv, w = server("Аня")
    field = arena(srv, Скелет=[4, 6])
    S.apply_unit_hp(field, "Скелет", -99)
    saved, L.random = L.random, Fixed(1)
    try:
        await srv.close_if_won(1)
    finally:
        L.random = saved
    check("с мертвеца достался меч, но не деньги",
          names_of(srv.state["players"]["Аня"]) == list(S.creature_kit("Скелет"))
          and srv.state["players"]["Аня"]["gold"] == 0,
          (names_of(srv.state["players"]["Аня"]), srv.state["players"]["Аня"]["gold"]))
    # Кубик не выпал: пул есть, находок нет. Это НОРМАЛЬНЫЙ исход, а не сбой.
    srv, w = server("Аня")
    field = arena(srv, Гоблин=[4, 6])
    S.apply_unit_hp(field, "Гоблин", -99)
    saved, L.random = L.random, Fixed(100)
    try:
        await srv.close_if_won(1)
    finally:
        L.random = saved
    check("невыпавший пул даёт факт о пустых карманах, а не молчание",
          len(srv.state["mechanics"]) == 3
          and "не нашлось НИЧЕГО" in srv.state["mechanics"][1]
          and "нашли ровно это" not in srv.state["mechanics"][1], srv.state["mechanics"])

    print("\n=== J. делёж между игроками и полная сумка")
    srv, w = server("Аня", "Борис")
    field = arena(srv, Бандит=[4, 6])
    S.apply_unit_hp(field, "Бандит", -99)
    saved, L.random = L.random, Fixed(1)
    try:
        await srv.close_if_won(1)
    finally:
        L.random = saved
    anya, boris = srv.state["players"]["Аня"], srv.state["players"]["Борис"]
    # У бандита две носимые вещи и две надетые (этап 25, шаг 2) — четыре на двоих.
    BANDIT_ALL = [item for item, _c in S.BESTIARY["бандит"]["loot"]] \
        + list(S.creature_kit("Бандит"))
    check("предметы разошлись по кругу, а не свалились одному",
          len(names_of(anya)) == len(names_of(boris)) == len(BANDIT_ALL) // 2,
          (names_of(anya), names_of(boris)))
    check("и вместе они дают ровно всю добычу",
          sorted(names_of(anya) + names_of(boris)) == sorted(BANDIT_ALL),
          sorted(names_of(anya) + names_of(boris)))
    check("монеты поделены между обоими",
          anya["gold"] > 0 and boris["gold"] > 0, (anya["gold"], boris["gold"]))
    # Полная сумка одного — не причина терять находку: она предлагается остальным.
    srv, w = server("Аня", "Борис")
    srv.state["players"]["Аня"]["inventory"] = S.clean_inventory(
        [f"вещь {i}" for i in range(S.INVENTORY_LIMIT)])
    field = arena(srv, Бандит=[4, 6])
    S.apply_unit_hp(field, "Бандит", -99)
    saved, L.random = L.random, Fixed(1)
    try:
        await srv.close_if_won(1)
    finally:
        L.random = saved
    anya, boris = srv.state["players"]["Аня"], srv.state["players"]["Борис"]
    check("предел полной сумки не превышен",
          len(anya["inventory"]) == S.INVENTORY_LIMIT, len(anya["inventory"]))
    check("вещь не потеряна, а ушла тому, кому есть куда положить",
          sorted(names_of(boris)) == sorted(BANDIT_ALL), names_of(boris))
    # Совсем некуда: обе сумки полны. Тогда вещь остаётся на телах И называется в факте.
    srv, w = server("Аня")
    srv.state["players"]["Аня"]["inventory"] = S.clean_inventory(
        [f"вещь {i}" for i in range(S.INVENTORY_LIMIT)])
    field = arena(srv, Бандит=[4, 6])
    S.apply_unit_hp(field, "Бандит", -99)
    saved, L.random = L.random, Fixed(1)
    try:
        await srv.close_if_won(1)
    finally:
        L.random = saved
    facts = " | ".join(srv.state["mechanics"])
    check("не влезшее названо рассказчику, а не потеряно молча",
          "осталось лежать на телах" in facts and "зелье лечения" in facts, facts)
    check("сумка при этом не переполнена",
          len(srv.state["players"]["Аня"]["inventory"]) == S.INVENTORY_LIMIT,
          len(srv.state["players"]["Аня"]["inventory"]))

    print("\n=== K. лежачий не шарит по карманам")
    srv, w = server("Аня", "Борис")
    field = arena(srv, Гоблин=[4, 6])
    S.apply_hp(srv.state["players"]["Борис"], -30, trusted=True)
    S.apply_unit_hp(field, "Гоблин", -99)
    saved, L.random = L.random, Fixed(1)
    try:
        await srv.close_if_won(1)
    finally:
        L.random = saved
    anya, boris = srv.state["players"]["Аня"], srv.state["players"]["Борис"]
    check("вся добыча ушла тому, кто в сознании",
          len(names_of(anya)) == 2 + len(S.creature_kit("Гоблин"))
          and names_of(boris) == [], (names_of(anya), names_of(boris)))
    check("и монеты тоже", anya["gold"] > 0 and boris["gold"] == 0,
          (anya["gold"], boris["gold"]))
    # Все лежат: добыча не пропадает, но и не появляется в сумках сама.
    srv, w = server("Аня")
    field = arena(srv, Гоблин=[4, 6])
    S.apply_hp(srv.state["players"]["Аня"], -30, trusted=True)
    S.apply_unit_hp(field, "Гоблин", -99)
    saved, L.random = L.random, Fixed(1)
    try:
        await srv.close_if_won(1)
    finally:
        L.random = saved
    check("никому — значит никому: сумка пуста",
          names_of(srv.state["players"]["Аня"]) == []
          and srv.state["players"]["Аня"]["gold"] == 0,
          names_of(srv.state["players"]["Аня"]))
    check("но рассказчик знает, что на телах есть чем поживиться",
          any("без сознания" in fact for fact in srv.state["mechanics"]),
          srv.state["mechanics"])

    print("\n=== L. /battle end хостом добычи НЕ даёт")
    # Правило, а не пропуск: обыскивать тела под носом у живых врагов нельзя, а /battle
    # end при живых противниках — это отряд ушёл.
    srv, w = server("Аня")
    field = arena(srv, Гоблин=[4, 6], Орк=[5, 6])
    S.apply_unit_hp(field, "Гоблин", -99)
    srv.state["host"] = "Аня"
    saved, L.random = L.random, Fixed(1)
    try:
        await srv.battle_cmd(w["Аня"], "Аня", "end")
    finally:
        L.random = saved
    check("добыча не выдана: бой прерван, а не выигран",
          names_of(srv.state["players"]["Аня"]) == [],
          names_of(srv.state["players"]["Аня"]))
    check("и список павших стёрт вместе с боем",
          srv.state["battle"]["fallen"] == [], srv.state["battle"]["fallen"])
    # Новый бой командой хоста тоже начинается с чистого списка.
    srv, w = server("Аня")
    field = arena(srv, Гоблин=[4, 6])
    S.apply_unit_hp(field, "Гоблин", -99)
    srv.state["host"] = "Аня"
    await srv.battle_cmd(w["Аня"], "Аня", "start")
    check("ручной старт не тащит павших прошлой схватки",
          srv.state["battle"]["fallen"] == [], srv.state["battle"]["fallen"])


asyncio.run(scenario())

print("\n=== M. структурные инварианты добычи")
# Область поиска — ВЕСЬ пакет через реестр (tests/_sources.py), а не кортеж двух имён
# файлов. Правило здесь про пакет: «список павших пишут только свои функции» перестало бы
# что-либо значить, если бы новый модуль механики оказался вне области поиска. Этим
# переносом сторож не ослеп (публичные функции доступны через фасад state.py), но их адрес правилом
# не является — как показал этап 35, кортеж имён файлов молчит вместо того, чтобы краснеть.
# Список павших ведёт ТОЛЬКО apply_unit_hp и чистка. Иначе пятое место, где врагу
# наносят урон, однажды появилось бы без записи, и добыча с него пропала бы молча.
# _resolve_round — то же разрешение раунда: с этапа 27 у него есть обёртка resolve_round,
# которая снимает флаг resolving при аварии, а вся работа переехала в приватное тело.
ALLOWED_FALLEN = {"apply_unit_hp", "clean_fallen", "clean_battle", "default_battle",
                  "close_battle", "battle_cmd", "resolve_round", "_resolve_round"}
offenders = []
for module, tree in SRC.trees():
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if node.name in ALLOWED_FALLEN:
            continue
        for inner in ast.walk(node):
            targets = list(inner.targets) if isinstance(inner, ast.Assign) else (
                [inner.target] if isinstance(inner, (ast.AugAssign, ast.AnnAssign)) else [])
            for target in targets:
                if isinstance(target, ast.Subscript) \
                        and isinstance(target.slice, ast.Constant) \
                        and target.slice.value == "fallen":
                    offenders.append(f"{module}:{inner.lineno} в {node.name}")
check("список павших пишут только свои функции", offenders == [], offenders)
probe = ast.parse('def f(b):\n    b["fallen"] = []\n')
check("сама проверка работоспособна",
      any(isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Subscript)
          and n.targets[0].slice.value == "fallen" for n in ast.walk(probe)))
# Кошелёк правят только свои функции. Пополнение и списание РАЗДЕЛЕНЫ намеренно
# (grant_gold и spend_gold): проверка «хватает ли денег» есть только в списании, и одна
# функция «прибавить или отнять» позволила бы обойти её отрицательной суммой. Обе входят
# в список, потому что обе — законные единственные пути, а не потому, что их две.
ALLOWED_GOLD = {"grant_gold", "spend_gold", "clean_money", "normalize", "new_player"}
gold_writers = []
for module, tree in SRC.trees():
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if node.name in ALLOWED_GOLD:
            continue
        for inner in ast.walk(node):
            targets = list(inner.targets) if isinstance(inner, ast.Assign) else (
                [inner.target] if isinstance(inner, (ast.AugAssign, ast.AnnAssign)) else [])
            for target in targets:
                if isinstance(target, ast.Subscript) \
                        and isinstance(target.slice, ast.Constant) \
                        and target.slice.value == "gold":
                    gold_writers.append(f"{module}:{inner.lineno} в {node.name}")
check("кошелёк пополняет только grant_gold", gold_writers == [], gold_writers)
# Добыча обязана ходить через apply_items: свой append в сумку обошёл бы и заряды,
# и предел. Проверяется, что award_loot зовёт именно его и ничего не добавляет сам.
package_nodes = [node for _, tree in SRC.trees() for node in ast.walk(tree)]
award = next((node for node in package_nodes
              if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
              and node.name == "award_loot"), None)
check("функция выдачи добычи существует", award is not None)
calls = {node.func.id for node in ast.walk(award)
         if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)}
check("добыча идёт через apply_items и grant_gold, а не своим путём",
      {"apply_items", "grant_gold", "roll_loot", "split_loot", "split_gold"} <= calls,
      sorted(calls))
# Порядок вызовов: добыча ДО close_battle. Обратный порядок молча терял бы список павших,
# и тест на это не поймал бы ничего — поэтому проверяется сама последовательность.
# По номерам строк, а не порядком обхода: ast.walk идёт в ширину, и вызов под await
# лежит глубже обычного, то есть встречается позже независимо от места в коде.
closer = next((node for node in package_nodes
               if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
               and node.name == "close_if_won"), None)
order = [node.func.attr for node in sorted(
    (node for node in ast.walk(closer)
     if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
     and node.func.attr in ("award_xp", "award_loot", "close_battle")),
    key=lambda node: (node.lineno, node.col_offset))]
check("опыт и добыча считаются ДО снятия боя",
      order == ["award_xp", "award_loot", "close_battle"], order)

print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("этап 23: добыча с павших считается кодом и описывается рассказчиком")
