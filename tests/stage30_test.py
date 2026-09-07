"""Этап 30: полки лавок, размер поселения и витрина с портретом.

Собран по живой жалобе пользователя: «у кузнеца постоянно один и тот же список товаров:
кинжал, дубина, короткий меч, длинный меч, боевой топор, булава, боевой молот и щит», плюс
«попробовал попасть в другую лавку, а мне не дали».

Жалоба оказалась верной дважды. Полка раскладывалась БЕЗ единого обращения к кубику —
TRADE_STOCK выкладывался буквально, и две кузницы в разных городах давали посимвольно
одинаковые полки. А у поселения не было НИКАКОГО свойства вовсе: бросок кубика, о котором
рассказчик написал прозой («тебе не повезло, других лавок не нашлось»), не выполнялся
никогда, потому что второй лавки в состоянии не существовало.

Что сделано:
  * три ремесла вместо пяти (решение пользователя): кузнец кроет оружие и доспехи, лавочник
    впитал травницу, добавился ювелир. Слова снятых ремёсел остались синонимами;
  * полка = ЯДРО ремесла (лежит всегда) + ДОПОЛНЕНИЕ из пула, перемешанное по сиду от ключа
    лавки. Своя полка у каждой лавки, но постоянная: вернулся — товар тот же;
  * размер поселения (деревня 8 / городок 12 / город 20 позиций) — метка РАЗМЕР рядом с
    ТИП и МЕСТО, плюс аварийный люк /поселение для хоста;
  * витрина: портрет лавочника слева, полки вправо с прокруткой колесом (проверяется в
    stage30_gui на настоящих виджетах — здесь только серверная часть).

Ни одного сетевого запроса: генерация подменяется целиком.
"""
import ast
import asyncio
import json
import os
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="dnd_stage30_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import parse as PA, prompt as P, state as S  # noqa: E402
import dnd.server as SRV  # noqa: E402
from dnd.server import GameServer, PROTO_VERSION  # noqa: E402

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


class W:
    """Подменный writer: собирает JSON-сообщения, ушедшие этому клиенту."""

    def __init__(self):
        self.sent = []

    def write(self, data):
        self.sent.append(json.loads(data.decode()))

    async def drain(self):
        pass

    def of(self, kind):
        return [m for m in self.sent if m.get("type") == kind]

    def texts(self):
        return " | ".join(str(m.get("message") or "") for m in self.sent if m.get("message"))


def server(*names):
    srv = GameServer("тест")
    srv.state = S.default_state()
    writers = {}
    for name in names or ("Аня",):
        srv.state["players"][name] = dict(S.new_player(), hp=10, max_hp=10)
        handle = W()
        srv.clients[handle] = name
        writers[name] = handle
    srv.state["host"] = (names or ("Аня",))[0]
    return srv, writers


def faker(text):
    async def fake(state, actions, rolls, model=None, secret=(), roll_details=None,
                   thinking_budget=0, role=None):
        return PA.parse_scene(text, list(state["players"])), None, "модель"
    return fake


async def run_round(srv, fake, action="иду вперёд", who="Аня"):
    saved = SRV.generate_scene
    SRV.generate_scene = fake
    try:
        srv.actions[who] = action
        await srv.resolve_round()
    finally:
        SRV.generate_scene = saved


def shelf(name, city, spot="рынок", trade="кузнец", size=""):
    """Свежая лавка с разложенной полкой. Возвращает (запись, список названий)."""
    record = S.clean_trader({"name": name, "city": city, "place": spot, "trade": trade})
    S.stock_trade(record, size=size)
    return record, [line["name"] for line in record["stock"]]


print("=== A. три ремесла, слова снятых остались синонимами")
check("ремёсел ровно три", len(S.TRADES) == 3, S.TRADES)
check("и это лавочник, кузнец, ювелир",
      set(S.TRADES) == {S.TRADE_GENERAL, S.TRADE_SMITH, S.TRADE_JEWELER}, S.TRADES)
check("умолчание — лавочник: лавка без вывески торгует всякой всячиной",
      S.DEFAULT_TRADE == S.TRADE_GENERAL, S.DEFAULT_TRADE)
# Слова снятых ремёсел обязаны опознаваться: в сейве уже лежат лавки «бронник», и стереть
# слово значило бы, что вывеска перестала совпадать с разложенной под ней полкой.
for word, expect in (("бронник", S.TRADE_SMITH), ("доспешник", S.TRADE_SMITH),
                     ("латник", S.TRADE_SMITH), ("лучник", S.TRADE_SMITH),
                     ("стрельник", S.TRADE_SMITH), ("оружейник", S.TRADE_SMITH),
                     ("травница", S.TRADE_GENERAL), ("аптекарь", S.TRADE_GENERAL),
                     ("зеленщик", S.TRADE_GENERAL), ("знахарь", S.TRADE_GENERAL),
                     ("алхимик", S.TRADE_GENERAL),
                     ("камнерез", S.TRADE_JEWELER), ("ювелир", S.TRADE_JEWELER)):
    check(f"«{word}» → {expect}", S.trader_trade(word) == expect, S.trader_trade(word))
# «Доспех» есть и у кузнеца, и у ювелира («украшения»), поэтому кузнец в таблице первым.
check("слово «доспехи» ведёт к кузнецу, а не к ювелиру",
      S.trader_trade("доспехи") == S.TRADE_SMITH, S.trader_trade("доспехи"))


print("\n=== B. размер поселения: слово, а не число")
check("размеров три", len(S.TOWNS) == 3, S.TOWNS)
check("умолчание СРЕДНЕЕ, а не самое бедное",
      S.DEFAULT_TOWN == S.TOWN_TOWN, S.DEFAULT_TOWN)
check("числа позиций — решение пользователя: 8 / 12 / 20",
      (S.town_stock_limit("деревня"), S.town_stock_limit("городок"),
       S.town_stock_limit("город")) == (8, 12, 20),
      (S.town_stock_limit("деревня"), S.town_stock_limit("городок"),
       S.town_stock_limit("город")))
check("предел города — тот же потолок витрины, а не второе число",
      S.TOWN_STOCK[S.TOWN_CITY] == S.TRADER_STOCK_MAX,
      (S.TOWN_STOCK[S.TOWN_CITY], S.TRADER_STOCK_MAX))
# ГЛАВНАЯ ловушка этапа, сработавшая при написании: _match_word сравнивает ПОДСТРОКОЙ, а
# «город» лежит внутри «городка». В первой редакции словаря город стоял первым, и средний
# размер исчезал из игры целиком. Порядок ключей — часть правила.
check("«городок» не опознаётся городом", S.town_size("городок") == S.TOWN_TOWN,
      S.town_size("городок"))
check("«городишко» тоже городок", S.town_size("городишко") == S.TOWN_TOWN,
      S.town_size("городишко"))
check("а «город» остался городом", S.town_size("город") == S.TOWN_CITY,
      S.town_size("город"))
for word, expect in (("деревня", S.TOWN_VILLAGE), ("деревушка", S.TOWN_VILLAGE),
                     ("село", S.TOWN_VILLAGE), ("хутор", S.TOWN_VILLAGE),
                     ("застава", S.TOWN_VILLAGE), ("посёлок", S.TOWN_VILLAGE),
                     ("местечко", S.TOWN_TOWN), ("посад", S.TOWN_TOWN),
                     ("столица", S.TOWN_CITY), ("портовый город", S.TOWN_CITY)):
    check(f"«{word}» → {expect}", S.town_size(word) == expect, S.town_size(word))
check("незнакомое слово даёт умолчание, а не пустоту",
      S.town_size("нечто") == S.DEFAULT_TOWN and S.town_size("") == S.DEFAULT_TOWN,
      S.town_size("нечто"))
check("мусор вместо слова не роняет разбор",
      S.town_size(None) == S.DEFAULT_TOWN and S.town_size(17) == S.DEFAULT_TOWN)
# Хранится СЛОВОМ, не числом позиций: правка баланса должна доезжать до начатых партий.
state = S.normalize(dict(S.default_state(), town="ГОРОДОК"))
check("в состоянии лежит слово канонического вида", state["town"] == S.TOWN_TOWN,
      state["town"])
check("пустой размер остаётся пустым, а не подменяется умолчанием",
      S.normalize(dict(S.default_state(), town=""))["town"] == "",
      S.normalize(dict(S.default_state(), town=""))["town"])
check("мусор в поле состояния вычищается",
      S.normalize(dict(S.default_state(), town=["город"]))["town"] == "",
      S.normalize(dict(S.default_state(), town=["город"]))["town"])
check("поле town есть в свежем состоянии", "town" in S.default_state())


print("\n=== C. метка РАЗМЕР разбирается рядом с ТИП и МЕСТО")
scene = PA.parse_scene("### ВСЕМ\nОтряд выходит на площадь.\n"
                       "ТИП: покой\nМЕСТО: Эль, рыночная площадь\nРАЗМЕР: городок",
                       ["Аня"])
check("размер разобран", scene["size"] == "городок", scene["size"])
check("и не съел место", scene["place"] == "Эль, рыночная площадь", scene["place"])
check("и не съел тип", scene["scene_type"] == "покой", scene["scene_type"])
# Отдельным маркером, а не третьим словом в МЕСТО: место сравнивается через same_place
# целиком, и «Эль, рынок, городок» стало бы ДРУГИМ местом, разъехавшись с торговцами.
check("размер в место не попал",
      "городок" not in scene["place"], scene["place"])
check("проза не забрала строку метки",
      "РАЗМЕР" not in scene["public"] and "городок" not in scene["public"],
      scene["public"])
# Голое слово со строчной буквой маркером НЕ считается, и это общее правило разбора:
# иначе строка прозы «размер зала поражает» съела бы следующий абзац как чужой блок.
check("метка в обёртке из звёздочек и решёток распознаётся",
      PA.parse_scene("### ВСЕМ\nТекст.\n**РАЗМЕР:** деревня",
                     ["Аня"])["size"] == "деревня"
      and PA.parse_scene("### ВСЕМ\nТекст.\n### размер: деревня",
                         ["Аня"])["size"] == "деревня")
check("а голое слово строчными маркером не стало",
      PA.parse_scene("### ВСЕМ\nТекст.\nразмер зала поражает", ["Аня"])["size"] is None)


print("\n=== D. полка: ядро всегда, дополнение из пула")
check("у каждого ремесла есть и ядро, и пул",
      set(S.TRADE_STOCK) == set(S.TRADES) == set(S.TRADE_EXTRA),
      (set(S.TRADE_STOCK), set(S.TRADE_EXTRA)))
# Пул обязан быть ШИРЕ предела большого города, иначе выбор по сиду становится фикцией:
# при пуле в 12 позиций все лавки городка выложили бы одно и то же в другом порядке.
for trade in S.TRADES:
    pool = len(S.TRADE_STOCK[trade]) + len(S.TRADE_EXTRA[trade])
    check(f"пул «{trade}» шире полки большого города", pool > S.TOWN_STOCK[S.TOWN_CITY],
          (pool, S.TOWN_STOCK[S.TOWN_CITY]))
strangers = [name for table in (S.TRADE_STOCK, S.TRADE_EXTRA)
             for rows in table.values() for name, _ in rows if S.item_info(name) is None]
check("все товары полок есть в каталоге", strangers == [], strangers)
smith, smith_names = shelf("Гарен", "Эль")
check("ядро ремесла лежит целиком и первым",
      smith_names[:len(S.TRADE_STOCK[S.TRADE_SMITH])]
      == [name for name, _ in S.TRADE_STOCK[S.TRADE_SMITH]], smith_names)
check("полка добрана до предела поселения",
      len(smith_names) == S.town_stock_limit(""), (len(smith_names), S.town_stock_limit("")))
pool_smith = {name for name, _ in S.TRADE_STOCK[S.TRADE_SMITH]} \
    | {name for name, _ in S.TRADE_EXTRA[S.TRADE_SMITH]}
check("ничего вне пула ремесла на полку не попало",
      all(name in pool_smith for name in smith_names), smith_names)
# Зелье лечения — ЕДИНСТВЕННЫЙ способ купить лечение, поэтому оно в ядре лавочника, а не
# в пуле: деревня, где его случайно не выложили, оставила бы отряд без лечения на регион.
_, village_goods = shelf("Мила", "Дубки", trade="лавочник", size="деревня")
check("зелье лечения есть даже у деревенского лавочника",
      "зелье лечения" in village_goods, village_goods)
check("а ядро целиком укладывается даже в деревенскую полку",
      all(name in village_goods for name, _ in S.TRADE_STOCK[S.TRADE_GENERAL]),
      village_goods)


print("\n=== E. своя полка у каждой лавки, но постоянная")
# Жалоба была ровно об этом: «у кузнеца постоянно один и тот же список товаров». Полка
# раскладывалась буквально из TRADE_STOCK, без обращения к кубику вовсе.
a_rec, a_goods = shelf("Гарен", "Эль")
b_rec, b_goods = shelf("Борин", "Камнелом")
check("две кузницы разных городов торгуют РАЗНЫМ", a_goods != b_goods,
      (a_goods[:6], b_goods[:6]))
check("но обе держат ядро ремесла",
      all(name in a_goods and name in b_goods
          for name, _ in S.TRADE_STOCK[S.TRADE_SMITH]))
# Две лавки ОДНОГО города тоже разные: сид берётся из имени+города+места, а не из города.
c_rec, c_goods = shelf("Ульф", "Эль", spot="кузнечный ряд")
check("две лавки одного города тоже разные", a_goods != c_goods, (a_goods[:6], c_goods[:6]))
# И главное: полка ПОСТОЯННА. Свободный кубик дал бы «вернулся, а меча нет» — то есть
# заменил бы однообразие на склад, который не является памятью.
again, again_goods = shelf("Гарен", "Эль")
check("та же лавка при повторной раскладке даёт ту же полку", again_goods == a_goods,
      (a_goods[:6], again_goods[:6]))
check("и количества совпадают",
      [line["count"] for line in again["stock"]] == [line["count"] for line in a_rec["stock"]])
# Размер поселения решает БОГАТСТВО, а не состав: деревенская полка — начало городской.
_, poor = shelf("Гарен", "Эль", size="деревня")
_, rich = shelf("Гарен", "Эль", size="город")
check("деревня беднее города", len(poor) < len(rich), (len(poor), len(rich)))
check("и деревенская полка — начало городской, а не другой набор",
      rich[:len(poor)] == poor, (poor, rich[:len(poor)]))
check("город упирается в потолок витрины", len(rich) == S.TRADER_STOCK_MAX, len(rich))
# Раскладка полки НЕ должна сдвигать общий кубик: иначе броски боя зависели бы от того,
# в какую лавку зашёл отряд.
S.random.seed(12345)
before = [S.random.randint(1, 20) for _ in range(5)]
S.random.seed(12345)
shelf("Кто-то", "Где-то")
after = [S.random.randint(1, 20) for _ in range(5)]
check("раскладка полки не тронула общий генератор", before == after, (before, after))


print("\n=== F. каталог: мёртвых записей больше нет")
# До этапа 30 в каталоге лежали 51 запись, а на полках — 30: шестнадцать предметов
# не продавались НИКЕМ и достать их было нельзя вовсе. Позиция без единого источника —
# это тот же дефект, что константа без читателя (правило MEASUREMENTS этапа 26).
on_shelves = {name for table in (S.TRADE_STOCK, S.TRADE_EXTRA)
              for rows in table.values() for name, _ in rows}
loot_names = set()
for table in (S.BESTIARY, S.ENEMY_TIERS):
    for entry in table.values():
        for name, _chance in entry.get("loot") or ():
            loot_names.add(name)
        kit = entry.get("kit") or ()
        parts = list(kit.values()) if isinstance(kit, dict) else [kit]
        for group in parts:
            loot_names.update(group)
starter = set(S.STARTER_ITEMS)
unreachable = sorted(name for name in S.ITEM_CATALOG
                     if name not in on_shelves | loot_names | starter)
# Латы (1500 зм) не по карману первым уровням, доспех великана не по мерке игрока —
# оба лежат намеренно и названы здесь по именам, чтобы список не разрастался молча.
check("недостижимых предметов не осталось, кроме двух названных",
      set(unreachable) <= {"латы", "доспех великана"}, unreachable)
check("каталог заметно вырос", len(S.ITEM_CATALOG) >= 90, len(S.ITEM_CATALOG))
# Новое оружие обязано быть полноценным: без формулы урона оно даёт кулак вместо клинка.
weapons = [name for name, info in S.ITEM_CATALOG.items()
           if S.item_kind(info) == S.ITEM_WEAPON]
broken = [name for name in weapons if not (S.ITEM_CATALOG[name].get("damage") or "")]
check("у каждого оружия есть формула урона", broken == [], broken)
kinds = [name for name in weapons if not (S.ITEM_CATALOG[name].get("damage_kind") or "")]
check("и вид урона словом", kinds == [], kinds)
priceless = [name for name, info in S.ITEM_CATALOG.items()
             if not S.clean_money(info.get("price"))]
check("у каждого товара есть цена: иначе его нельзя ни купить, ни продать",
      priceless == [], priceless)
# Украшения ювелира — ценности: применять их нельзя, продавать можно. Единственное
# исключение названо по имени — полированное стальное зеркальце: это ювелирная работа,
# и держать его у ювелира правдоподобнее, чем прятать в скобяной лавке (у лавочника
# оно тоже есть: одну вещь вправе продавать двое).
jeweler_pool = {name for name, _ in S.TRADE_STOCK[S.TRADE_JEWELER]} \
    | {name for name, _ in S.TRADE_EXTRA[S.TRADE_JEWELER]}
wrong_kind = [name for name in jeweler_pool
              if S.item_kind(S.item_info(name)) != S.ITEM_VALUABLE]
check("полка ювелира — ценности, кроме названного исключения",
      set(wrong_kind) <= {"зеркальце"}, wrong_kind)
check("и они разного разряда цены: выбор должен быть осмысленным",
      len({S.clean_money(S.item_info(name)["price"]) for name in jeweler_pool}) >= 4,
      sorted({S.clean_money(S.item_info(name)["price"]) for name in jeweler_pool}))
# Новое оружие проходит теми же расчётами, что старое: витрина атак его уже знает.
card = dict(S.new_player(), stats={"СИЛ": 14, "ЛОВ": 16, "ТЕЛ": 12,
                                   "ИНТ": 10, "МДР": 10, "ХАР": 10})
card["inventory"], _ = S.apply_items(card["inventory"], [{"add": True, "item": "рапира"}])
S.equip_item(card, "рапира")
check("надетая рапира даёт свою формулу", S.unit_damage_formula(card) == "1d8",
      S.unit_damage_formula(card))
check("и как фехтовальная считается от ЛОВ",
      S.weapon_stat(card) == "ЛОВ", S.weapon_stat(card))
view = S.attacks_view(card)
check("витрина атак знает новое оружие",
      any(entry["name"] == "рапира" for entry in view),
      [entry["name"] for entry in view])


print("\n=== G. раунд: метка РАЗМЕР доезжает до состояния и до полки")


async def scenario():
    srv, w = server("Аня")
    anya = w["Аня"]

    scene = ("### ВСЕМ\nОтряд входит в тесную деревушку у брода.\n"
             "ТИП: покой\nМЕСТО: Брод, кузня у моста\nРАЗМЕР: деревня")
    await run_round(srv, faker(scene), action="иду в деревню")
    check("размер записан в состояние", srv.state["town"] == S.TOWN_VILLAGE,
          srv.state["town"])
    check("и место записано рядом", srv.state["place"] == "Брод, кузня у моста",
          srv.state["place"])
    # Молчание модели прежнее слово НЕ стирает: метка появилась позже игры, и партия,
    # где рассказчик её иногда забывает, не должна терять размер города.
    srv.actions.clear()
    await run_round(srv, faker("### ВСЕМ\nОни идут дальше по улице.\nТИП: покой"),
                    action="иду дальше")
    check("молчание модели размер не стёрло", srv.state["town"] == S.TOWN_VILLAGE,
          srv.state["town"])
    # Новое слово переписывает: отряд ушёл из деревни в город.
    srv.actions.clear()
    await run_round(srv, faker("### ВСЕМ\nК вечеру они видят стены столицы.\n"
                               "ТИП: покой\nМЕСТО: Тарн, воротный рынок\nРАЗМЕР: город"),
                    action="иду к городу")
    check("новое слово размер переписало", srv.state["town"] == S.TOWN_CITY,
          srv.state["town"])
    check("незнакомое слово даёт умолчание, а не пустоту",
          S.town_size("нечто") == S.DEFAULT_TOWN)

    # ГЛАВНОЕ: лавка, открытая ТОЙ ЖЕ сценой, что назвала размер, обязана разложиться
    # по НОВОМУ размеру. Порядок в _resolve_round поэтому «сперва РАЗМЕР, потом лавки».
    srv2, w2 = server("Аня")
    village = ("### ВСЕМ\nВ деревне единственная кузня.\n"
               "### ТОРГОВЕЦ\nХьюг, кузнец\n"
               "ТИП: торговля\nМЕСТО: Дубки, кузня\nРАЗМЕР: деревня")
    await run_round(srv2, faker(village), action="иду к кузнецу")
    record = list(srv2.state["traders"].values())[0]
    check("лавка открылась блоком ТОРГОВЕЦ", record["name"] == "Хьюг", record)
    check("и полка разложена по размеру ИЗ ЭТОЙ ЖЕ сцены",
          len(record["stock"]) == S.town_stock_limit(S.TOWN_VILLAGE),
          (len(record["stock"]), S.town_stock_limit(S.TOWN_VILLAGE)))
    check("ядро ремесла в деревне на месте",
          all(S.stock_line(record, name) is not None
              for name, _ in S.TRADE_STOCK[S.TRADE_SMITH]),
          [line["name"] for line in record["stock"]])

    srv3, w3 = server("Аня")
    city = ("### ВСЕМ\nНа торговой улице столицы гремят молоты.\n"
            "### ТОРГОВЕЦ\nВельд, кузнец\n"
            "ТИП: торговля\nМЕСТО: Тарн, торговая улица\nРАЗМЕР: город")
    await run_round(srv3, faker(city), action="иду к кузнецу")
    big = list(srv3.state["traders"].values())[0]
    check("в городе полка втрое богаче деревенской",
          len(big["stock"]) == S.town_stock_limit(S.TOWN_CITY),
          len(big["stock"]))
    check("и это разные лавки разных городов: состав не совпал",
          [line["name"] for line in big["stock"]]
          != [line["name"] for line in record["stock"]])

    print("\n=== H. /поселение: аварийный люк хоста")
    srv4, w4 = server("Аня")
    anya4 = w4["Аня"]
    await srv4.set_town_size(anya4, "Аня", "")
    check("без аргумента команда показывает текущее и варианты",
          "не назван" in anya4.texts() and S.TOWN_CITY in anya4.texts(), anya4.texts())
    check("и называет, сколько позиций держит полка",
          str(S.town_stock_limit("")) in anya4.texts(), anya4.texts())
    anya4.sent.clear()
    await srv4.set_town_size(anya4, "Аня", "деревня")
    check("слово принято", srv4.state["town"] == S.TOWN_VILLAGE, srv4.state["town"])
    check("и объявлено всем: размер — свойство стола, а не личное",
          anya4.of("system") and "деревня" in anya4.texts(), anya4.texts())
    # Незнакомое слово не отказ, а умолчание: команда — люк, и спорить с хостом о
    # формулировке ей незачем.
    anya4.sent.clear()
    await srv4.set_town_size(anya4, "Аня", "нечто непонятное")
    check("незнакомое слово даёт умолчание, а не ошибку",
          srv4.state["town"] == S.DEFAULT_TOWN, srv4.state["town"])
    # Уже открытые лавки НЕ перекладываются: склад — память о покупках и завозах,
    # пересборка вернула бы проданный меч.
    srv4.state["place"] = "Эль, рынок"
    srv4.state["town"] = S.TOWN_VILLAGE
    rec, laid, created, _added, _skipped = srv4.open_trader("Гарен", "кузнец")
    was = [line["name"] for line in rec["stock"]]
    anya4.sent.clear()
    await srv4.set_town_size(anya4, "Аня", "город")
    check("смена размера уже открытую полку не тронула",
          [line["name"] for line in rec["stock"]] == was, rec["stock"])
    check("а игроку про это сказано прямо",
          "уже открытые" in anya4.texts(), anya4.texts())
    # Новая лавка после смены — уже по новому размеру.
    srv4.state["place"] = "Эль, оружейный ряд"
    rec2, _laid2, _c2, _a2, _s2 = srv4.open_trader("Ульф", "кузнец")
    check("новая лавка разложена по новому размеру",
          len(rec2["stock"]) == S.town_stock_limit(S.TOWN_CITY), len(rec2["stock"]))

    print("\n=== I. витрина: ремесло и полка уезжают клиенту")
    srv5, w5 = server("Аня")
    srv5.state["place"] = "Тарн, торговая улица"
    srv5.state["town"] = S.TOWN_CITY
    S.grant_gold(srv5.state["players"]["Аня"], 50 * S.GOLD)
    srv5.open_trader("Вельд", "ювелир")
    view = srv5.shop_view("Аня")
    check("витрина отдаёт имя и ремесло",
          view.get("trader") == "Вельд" and view.get("trade") == S.TRADE_JEWELER, view)
    check("и полку целиком, а не первые шесть позиций",
          len(view.get("goods") or []) == S.town_stock_limit(S.TOWN_CITY),
          len(view.get("goods") or []))
    check("в каждой записи готовая строка цены и признак доступности",
          all("price_text" in line and "affordable" in line for line in view["goods"]))
    check("кошелёк уехал словами, а не медяками",
          isinstance(view.get("purse"), str) and view["purse"], view.get("purse"))

    print("\n=== J. промпт: размер уезжает словом, число позиций — нет")
    prompt_state = dict(S.default_state(), place="Тарн, торговая улица", town=S.TOWN_CITY,
                        players={"Аня": dict(S.PLAYER_DEFAULTS)}, story="сцена")
    text, _over = P.build(prompt_state, {"Аня": "иду"}, {})
    check("размер назван словом", "Размер поселения: город" in text, text[:0])
    check("а число позиций модели не показано",
          str(S.town_stock_limit(S.TOWN_CITY)) not in text.split("Размер поселения")[1][:80],
          text.split("Размер поселения")[1][:80])
    check("размер стоит рядом с местом: одно свойство места",
          abs(text.index("Размер поселения") - text.index("Место сцены")) < 120)
    empty = dict(prompt_state, town="")
    check("без размера строки нет вовсе",
          "Размер поселения" not in P.build(empty, {}, {})[0])
    # Инструкция просит третью метку и объясняет, что делать в глуши.
    check("формат просит третью строку", "РАЗМЕР" in P.FMT_TAIL, P.FMT_TAIL[:60])
    check("и называет все три слова",
          all(word in P.FMT_TAIL for word in S.TOWNS), P.FMT_TAIL[-200:])
    check("сказано, как отличать размеры по описанию",
          "торговая улица" in P.FMT_TAIL and "рынок" in P.FMT_TAIL, P.FMT_TAIL[-200:])
    check("и что делать в глуши", "глуши" in P.FMT_TAIL, P.FMT_TAIL[-200:])
    # Три ремесла названы с пояснениями, и сказано главное правило торга.
    for word in S.TRADES:
        check(f"ремесло «{word}» названо в инструкции", word in P.FMT_TRADER, word)
    check("сказано, что продать можно любому, а купить — по ремеслу",
          "любому торговцу" in P.FMT_TRADER, P.FMT_TRADER[-160:])
    # Цена в токенах: формат вырос, и это надо видеть, а не узнавать от упавшего stage7.
    # Потолок поднят на этапе 31: в хвост добавлена строка «место из списка зови его же
    # словами» (48 токенов) — без неё модель через сорок раундов переименовывает знакомое
    # место, и вся его память остаётся в ведре, которого никто не спрашивает.
    #
    # Поднят снова на этапе 34, на 125 токенов, и оба раза по живому дефекту. В ХП добавлен
    # запрет доначислять урон задним числом (модель списала один и тот же удар трижды,
    # игрок получил 10 из 10 запаса вместо 4), в ТОРГОВЦА — запрет отговариваться закрытой
    # дверью (игрок пришёл к кузнецу и получил остывший горн вместо полки). Формулировки
    # обеих правок нарочно сжаты до одной-двух фраз: спецификация едет в каждом промпте,
    # и подробное объяснение стоило бы вчетверо дороже при том же действии.
    check("формат остался в разумных пределах",
          P.estimate_tokens(P.FORMAT) <= 1750, P.estimate_tokens(P.FORMAT))


asyncio.run(scenario())


print("\n=== K. структурные инварианты этапа")
# Область поиска — РЕЕСТР (обход каталога dnd), а не пара имён файлов. До этапа 40 здесь
# читались state.py и server.py текстом, и это работало, пока торговля лежала в state.py.
# После переезда в dnd/trade.py проверки «объявлен один раз» дали бы 0 == 1, а срез
# state_source.split("def clean_trader") упал бы IndexError — то есть форма ломалась
# раньше правила (MEASUREMENTS 5.1). Сторож, читающий один файл, охраняет файл.
sys.path.insert(0, os.path.join(ROOT, "tests"))
from _sources import SRC  # noqa: E402

with open(os.path.join(ROOT, "dnd", "server.py"), encoding="utf-8") as handle:
    server_source = handle.read()
with open(os.path.join(ROOT, "ui", "client.py"), encoding="utf-8") as handle:
    client_source = handle.read()
client_tree = ast.parse(client_source, filename="client.py")

# Полка раскладывается ОДНИМ путём. Второй означал бы два закона у одной витрины —
# ровно тот дефект, из-за которого на этапе 26 заводили open_trader.
check("stock_trade объявлен один раз во всём пакете",
      SRC.defs("stock_trade") == 1, (SRC.defs("stock_trade"), SRC.module_of("stock_trade")))
check("и зовётся из сервера ровно из open_trader",
      SRC.callers_of("stock_trade") == {"open_trader"},
      sorted(SRC.callers_of("stock_trade")))
# Размер поселения читается из состояния, а не передаётся по цепочке вызовов: второй
# источник правды о поселении разошёлся бы с меткой РАЗМЕР той же сцены. Ключ "size"
# ищется по ДЕРЕВУ тела функции, а не срезом текста: срез держался за соседство «def».
check("размер в записи лавки не хранится",
      "size" not in {node.value for node in ast.walk(
          next(node for _path, tree in SRC.trees() for node in ast.walk(tree)
               if isinstance(node, ast.FunctionDef) and node.name == "clean_trader"))
          if isinstance(node, ast.Constant) and isinstance(node.value, str)},
      "clean_trader")
check("предел позиций считает одна функция", SRC.defs("town_stock_limit") == 1,
      SRC.defs("town_stock_limit"))
check("и таблица чисел одна", SRC.count("TOWN_STOCK = {") == 1,
      SRC.count("TOWN_STOCK = {"))
check("слово размера канонизирует одна функция", SRC.defs("town_size") == 1,
      SRC.defs("town_size"))
# Метка разбирается в parse, применяется в server, и оба места единственные.
check("state[\"town\"] пишется только разбором сцены и командой хоста",
      server_source.count('self.state["town"] =') == 2,
      server_source.count('self.state["town"] ='))
# Инвариант 2: клиент правил не знает. Числа полок, слова размеров и таблицы ремёсел
# в нём появиться не должны — иначе полка на витрине разойдётся с полкой на сервере.
check("клиент не импортирует dnd",
      not any(str(getattr(node, "module", "") or "").startswith("dnd")
              or any(alias.name.startswith("dnd") for alias in getattr(node, "names", []))
              for node in ast.walk(client_tree)
              if isinstance(node, (ast.Import, ast.ImportFrom))))
for token in ("TOWN_STOCK", "TRADE_EXTRA", "TRADE_STOCK", "town_stock_limit",
              "TOWNS", "PLACE_SCHEMA_WORDS"):
    check(f"копии «{token}» в клиенте нет", token not in client_source, token)
# Витрина: портрет и прокрутка — части одного тела, и сброс прокрутки при смене лавки
# обязателен (иначе, долистав первую полку, во второй игрок увидит пустоту).
check("портрет рисует отдельный метод",
      client_source.count("def _shop_portrait(") == 1)
check("колесо мыши обрабатывается одним методом",
      client_source.count("def _on_shop_wheel(") == 1)
check("прокрутка сбрасывается при показе витрины",
      "xview_moveto(0.0)" in client_source)
check("протокол не понижен", PROTO_VERSION >= 24, PROTO_VERSION)

print()
if bad:
    print(f"ПРОВАЛЫ ({len(bad)}):")
    for name in bad:
        print("  - " + name)
    sys.exit(1)
print(f"этап 30: все проверки прошли ({TMP})")

