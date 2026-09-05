"""Этап 24: торговцы, деньги в медяках и дебаг-режим. Первый выход вещей ИЗ игры за плату.

Что здесь проверяется и почему именно это.

ШАГ 1 — ЕДИНИЦА ХРАНЕНИЯ ОДНА, И ОНА САМАЯ МЕЛКАЯ. Кошелёк считается в МЕДЯКАХ, потому
что в PHB половина снаряжения стоит дешевле золотого (факел 1 cp, рацион 5 sp), и хранение
в целых золотых округляло всё это до единицы: факел стоил как верёвка. Дробные золотые
отвергнуты сразу — выкуп по коэффициенту дал бы «0.30000000000000004 золотого».

ШАГ 2 — МИГРАЦИЯ ИДЁТ ПО ВЕРСИИ, А НЕ ПО ВЕЛИЧИНЕ. «25» в старом сейве это 25 ЗОЛОТЫХ,
в новом — 25 медяков, и различить их по числу невозможно в принципе. Поэтому в карточке
живёт money_version, и признак снимается ДО цикла дефолтов: цикл дописал бы версию сразу
текущей, миграция решила бы, что сейв новый, и кошелёк уменьшился бы в сто раз МОЛЧА.
Эта ошибка была здесь и была поймана именно проверкой ценности, а не числа.

ШАГ 3 — ДЕНЕГ ДВА ПУТИ, И ЭТО НАМЕРЕННО. grant_gold только пополняет, spend_gold только
списывает и только «всё или ничего». Одна функция со знаком позволила бы обойти проверку
«хватает ли» отрицательным начислением — ровно тот сорт лазейки, из-за которого сумка
живёт единственным apply_items.

ШАГ 4 — ЦЕНА ЖИВЁТ В КАТАЛОГЕ, А НЕ У ТОРГОВЦА. price=None на складе значит «книжная»,
и берётся она в момент сделки. Так правка баланса доезжает до всех лавок сразу. Выкуп
считается ОТ КНИЖНОЙ цены, а не от цены склада: иначе у дорогого торговца было бы
выгоднее и покупать, и продавать.

ШАГ 5 — СКЛАД ЭТО ПАМЯТЬ, А НЕ ТАЙМЕР. Завоз пополняет только позиции с нулём (то есть
те, которыми лавка уже торговала), считается от последнего ВИЗИТА и только у той лавки,
куда пришли. Игра многопользовательская: покупка одного игрока видна остальным в тот же
миг, потому что витрина собирается сервером под каждого получателя.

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
TMP = tempfile.mkdtemp(prefix="dnd_stage24_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import prompt as P, state as S  # noqa: E402
from dnd.server import COMMAND_META, GameServer, HELP_TEXT  # noqa: E402

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


class Fixed:
    """Подменный кубик: одно значение на все броски. Нужен там, где проверяется ПРАВИЛО,
    а не удача."""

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

    def of(self, kind):
        return [m for m in self.sent if m.get("type") == kind]

    def texts(self):
        return " | ".join(str(m.get("message") or "") for m in self.sent if m.get("message"))

    def shop(self):
        """Витрина из ПОСЛЕДНЕГО состояния, пришедшего этому клиенту."""
        states = self.of("state")
        return (states[-1]["state"].get("shop") or {}) if states else {}

    def purse(self, name):
        states = self.of("state")
        players = (states[-1]["state"].get("players") or {}) if states else {}
        return (players.get(name) or {}).get("purse")


def server(*names, place="Эль, рыночная площадь", host=None):
    """Сервер с игроками в заданном месте. Ни одного сетевого запроса."""
    srv = GameServer("тест")
    srv.state = S.default_state()
    srv.state["place"] = place
    srv.state["host"] = host or (names[0] if names else "")
    writers = {}
    for name in names:
        writer = W()
        srv.clients[writer] = name
        srv.state["players"][name] = dict(S.new_player(), hp=20, max_hp=20)
        writers[name] = writer
    return srv, writers


def trader(srv, name="Гарен", stock=(), persona="", place=None):
    """Заводит торговца ТЕМИ ЖЕ путями, что игра: clean_trader + add_stock."""
    where = place if place is not None else srv.state.get("place")
    record = S.clean_trader({"name": name, "city": S.place_city(where),
                             "place": S.place_spot(where), "persona": persona})
    for goods, count in stock:
        if count:
            S.add_stock(record, goods, count)
        else:
            S.add_stock(record, goods, 1)
            S.take_stock(record, goods, 1)
    key = S.trader_key(name, record["city"], record["place"])
    srv.state.setdefault("traders", {})[key] = record
    return record


def bag(player):
    return [line["name"] for line in S.clean_inventory(player.get("inventory"))]


print("=== A. деньги: чистка, разряды, слова")
check("отрицательное и мусор дают ноль",
      (S.clean_money(-5), S.clean_money("12"), S.clean_money(True), S.clean_money(3.7))
      == (0, 0, 0, 0),
      (S.clean_money(-5), S.clean_money("12"), S.clean_money(True), S.clean_money(3.7)))
check("потолок кошелька не пробить", S.clean_money(10 ** 12) == S.MONEY_MAX,
      S.clean_money(10 ** 12))
check("разряды считаются от самой мелкой единицы",
      S.money_parts(12345) == (123, 4, 5), S.money_parts(12345))
check("ноль называется словом, а не «0 зм»", S.money_line(0) == "пусто", S.money_line(0))
check("нулевые разряды пропускаются",
      (S.money_line(1), S.money_line(100), S.money_line(1234))
      == ("1 мм", "1 зм", "12 зм 3 см 4 мм"),
      (S.money_line(1), S.money_line(100), S.money_line(1234)))
# Число без единицы — ЗОЛОТЫЕ: игрок думает в золоте, медяки это деталь хранения,
# и протекать в интерфейс она не должна.
check("«50» это 50 золотых, а не 50 медяков", S.parse_money("50") == 50 * S.GOLD,
      S.parse_money("50"))
check("единицы читаются слитно и вразбивку",
      (S.parse_money("5зм"), S.parse_money("2 зм 5 см"), S.parse_money("10 pp"))
      == (5 * S.GOLD, 2 * S.GOLD + 5 * S.SILVER, 10 * S.PLATINUM),
      (S.parse_money("5зм"), S.parse_money("2 зм 5 см"), S.parse_money("10 pp")))
check("не сумма — None, а не ноль",
      S.parse_money("чушь") is None and S.parse_money("") is None,
      (S.parse_money("чушь"), S.parse_money("")))

print("\n=== B. миграция старого сейва: по ВЕРСИИ, а не по величине суммы")
# Проверяется ЦЕННОСТЬ, а не число: «25» в старом сейве значит 25 золотых, и после
# миграции кошелёк обязан остаться теми же 25 золотыми, как бы они ни хранились.
old = {"players": {"Аня": {"gold": 25}}, "round": 1}
S.normalize(old)
migrated = old["players"]["Аня"]
check("25 золотых из старого сейва остались 25 золотыми",
      migrated["gold"] == 25 * S.GOLD and S.money_line(migrated["gold"]) == "25 зм",
      (migrated["gold"], S.money_line(migrated["gold"])))
check("версия единиц записана в карточку",
      migrated.get("money_version") == S.MONEY_VERSION, migrated.get("money_version"))
S.normalize(old)
check("повторная нормализация НЕ умножает второй раз",
      old["players"]["Аня"]["gold"] == 25 * S.GOLD, old["players"]["Аня"]["gold"])
# Свежая карточка уже в новых единицах, и трогать её миграция не имеет права.
fresh = {"players": {"Борис": dict(S.new_player(), gold=250)}, "round": 1}
S.normalize(fresh)
check("новый сейв миграция не трогает",
      fresh["players"]["Борис"]["gold"] == 250, fresh["players"]["Борис"]["gold"])
# Позитивный контроль: без признака версии карточка считается СТАРОЙ. Если это перестанет
# работать, проверка выше начнёт проходить вслепую.
probe = {"players": {"Х": {"gold": 1}}, "round": 1}
S.normalize(probe)
check("сама миграция работоспособна: 1 без версии стал золотым",
      probe["players"]["Х"]["gold"] == S.GOLD, probe["players"]["Х"]["gold"])

print("\n=== C. два пути к кошельку: пополнение и списание разделены")
player = S.new_player()
check("свежий кошелёк пуст и уже в новых единицах",
      player["gold"] == 0 and player.get("money_version") == S.MONEY_VERSION, player["gold"])
check("списание с пустого не проходит и не уводит в минус",
      S.spend_gold(player, 10) == {"ok": False, "paid": 0, "left": 0, "short": 10},
      S.spend_gold(player, 10))
S.grant_gold(player, 500)
check("пополнение зачислило", player["gold"] == 500, player["gold"])
S.grant_gold(player, -400)
check("отрицательное пополнение ничего не отнимает", player["gold"] == 500, player["gold"])
result = S.spend_gold(player, 200)
check("списание всё-или-ничего отдаёт остаток",
      result["ok"] and result["paid"] == 200 and result["left"] == 300, result)
result = S.spend_gold(player, 10 ** 9)
# Запрошенное чистится по потолку кошелька ДО сравнения, поэтому недостаток считается
# от MONEY_MAX: списать больше, чем вообще может лежать в кошельке, никто не вправе.
check("не хватило — кошелёк не тронут и назван недостаток",
      not result["ok"] and player["gold"] == 300
      and result["short"] == S.MONEY_MAX - 300, (result, player["gold"]))
check("делёж идёт в МЕДЯКАХ, поэтому золотой на двоих точен",
      S.split_gold(S.GOLD, ["А", "Б"]) == {"А": 50, "Б": 50},
      S.split_gold(S.GOLD, ["А", "Б"]))

print("\n=== D. каталог: книжные цены в медяках, все видны рассказчику")
prices = {name: (S.item_info(name) or {}).get("price") for name in S.ITEM_CATALOG}
# Число записей проверяется НЕ константой (этап 25 дописал оружие и доспехи, и сверять
# каталог с числом «17» значило бы править тест при каждом пополнении), а тем, что
# записи этапа 24 на месте: снаряжение добавляется, а не заменяет книжную мелочь.
STAGE24_ITEMS = ("зелье лечения", "факел", "верёвка", "воровские инструменты",
                 "фляга масла", "алхимический огонь", "святая вода", "противоядие",
                 "мех для воды", "трут и кремень", "рацион", "лом", "шест",
                 "крюк-кошка", "зеркальце", "святой символ", "набор травника")
check("все 17 записей этапа 24 на месте",
      all(name in S.ITEM_CATALOG for name in STAGE24_ITEMS),
      [name for name in STAGE24_ITEMS if name not in S.ITEM_CATALOG])
# Эти две цены были ОШИБКОЙ до этапа 24: факел стоил 1 золотой вместо 1 медяка (×100),
# фляга масла — 1 золотой вместо 1 серебряного (×10). Именно они и потребовали медь.
check("факел стоит книжный медяк, а не золотой", prices["факел"] == 1 * S.COPPER,
      prices["факел"])
check("фляга масла стоит книжный серебряный", prices["фляга масла"] == 1 * S.SILVER,
      prices["фляга масла"])
check("зелье лечения — книжные 50 зм", prices["зелье лечения"] == 50 * S.GOLD,
      prices["зелье лечения"])
check("рацион и трут дешевле золотого: без меди их было не положить",
      prices["рацион"] == 5 * S.SILVER and prices["трут и кремень"] == 5 * S.SILVER,
      (prices["рацион"], prices["трут и кремень"]))
check("у каждой записи каталога есть цена",
      all(isinstance(price, int) and price > 0 for price in prices.values()),
      [name for name, price in prices.items() if not price])
# Цена одна на всю игру: второй прайс-лист разошёлся бы с первым на первой же правке
# баланса. Поэтому выкуп считается из ЭТОГО же поля.
check("выкуп — половина книжной цены, вниз",
      S.sell_price("зелье лечения") == 25 * S.GOLD, S.sell_price("зелье лечения"))
check("выкуп дешёвой вещи не обнуляется: минимум медяк",
      S.sell_price("факел") == 1 * S.COPPER, S.sell_price("факел"))
check("вещь вне каталога не выкупают вовсе", S.sell_price("корона короля") == 0,
      S.sell_price("корона короля"))

print("\n=== E. ключ торговца и разбор места")
check("ключ — строка, а не кортеж: кортеж в JSON стал бы «('Борис',)»",
      isinstance(S.trader_key("Борис", "Эль", "рынок"), str),
      type(S.trader_key("Борис", "Эль", "рынок")).__name__)
check("регистр и Ё в ключе не различаются",
      S.trader_key("ФЁДОР", "Эль", "рынок") == S.trader_key("федор", "эль", "Рынок"),
      (S.trader_key("ФЁДОР", "Эль", "рынок"), S.trader_key("федор", "эль", "Рынок")))
check("без города ключа нет", S.trader_key("Борис", "", "рынок") == "",
      S.trader_key("Борис", "", "рынок"))
check("«Эль, рынок» делится на город и точку",
      (S.place_city("Эль, рынок"), S.place_spot("Эль, рынок")) == ("Эль", "рынок"),
      (S.place_city("Эль, рынок"), S.place_spot("Эль, рынок")))
check("место без запятой целиком считается городом",
      (S.place_city("Лес"), S.place_spot("Лес")) == ("Лес", ""),
      (S.place_city("Лес"), S.place_spot("Лес")))

print("\n=== F. склад: только каталог, одна строка на товар, цена из каталога")
stock = S.clean_stock([{"name": "зелье лечения", "count": 2},
                       "факел",
                       {"name": "зелье лечения", "count": 9},
                       {"name": "корона короля", "count": 1},
                       {"name": "лом", "count": 3, "price": 999},
                       "мусор"])
names = [line["name"] for line in stock]
check("вещь вне каталога отброшена: товар без поведения не нужен",
      "корона короля" not in names, names)
check("дубликат товара не даёт второй строки", names.count("зелье лечения") == 1, names)
check("строка из строки читается как товар с одной штукой",
      {"name": "факел", "count": 1} in [{"name": l["name"], "count": l["count"]}
                                        for l in stock], stock)
check("своя цена сохранена", any(line["price"] == 999 for line in stock), stock)
record = S.clean_trader({"name": "Гарен", "city": "Эль", "place": "рынок",
                         "stock": [{"name": "зелье лечения", "count": 1}]})
check("цена без своей берётся из каталога в момент сделки",
      S.trader_price(record, "зелье лечения") == 50 * S.GOLD,
      S.trader_price(record, "зелье лечения"))
check("товара нет — цены нет вовсе", S.trader_price(record, "лом") is None,
      S.trader_price(record, "лом"))
check("товар опознаётся по части названия, как в сумке",
      (S.stock_line(record, "зелье") or {}).get("name") == "зелье лечения",
      S.stock_line(record, "зелье"))

print("\n=== G. снятие и пополнение склада")
record = S.clean_trader({"name": "Гарен", "city": "Эль", "place": "рынок"})
S.add_stock(record, "факел", 3)
check("пополнение завело строку", S.stock_line(record, "факел")["count"] == 3, record["stock"])
check("снято ровно столько, сколько было", S.take_stock(record, "факел", 5) == 3,
      record["stock"])
# Пустая полка это ИНФОРМАЦИЯ «было, кончилось»: по ней завоз узнаёт, чем лавка торгует.
# Удалить её значило бы превратить распроданный товар в никогда не существовавший.
check("строка с нулём НЕ удаляется",
      S.stock_line(record, "факел") is not None
      and S.stock_line(record, "факел")["count"] == 0, record["stock"])
check("вещь вне каталога на склад не положить", S.add_stock(record, "корона короля") == 0,
      record["stock"])

print("\n=== H. завоз: память склада, а не таймер")
record = S.clean_trader({"name": "Гарен", "city": "Эль", "place": "рынок"})
S.add_stock(record, "зелье лечения", 1)
S.take_stock(record, "зелье лечения", 1)
# visited=0 значит «сделок ещё не было»: склад такой лавки задан при создании, и
# трогать его нельзя, иначе завоз считался бы от начала кампании.
check("без визитов завоза нет вовсе", S.restock_trader(record, 99) == [], record["stock"])
record["visited"] = 1
check("раньше срока завоза нет",
      S.restock_trader(record, 1 + S.RESTOCK_ROUNDS - 1) == [], record["stock"])
brought = S.restock_trader(record, 1 + S.RESTOCK_ROUNDS, rng=Fixed(2))
check("через срок пополнилась именно пустая позиция",
      brought and "зелье лечения" in brought[0]
      and S.stock_line(record, "зелье лечения")["count"] == 2, (brought, record["stock"]))
check("раунд визита обновлён здесь же: второй заход не завезёт дважды",
      record["visited"] == 1 + S.RESTOCK_ROUNDS
      and S.restock_trader(record, 1 + S.RESTOCK_ROUNDS) == [], record)
# Новых товаров завоз не придумывает: чем торгует лавка, решает хост или сцена, иначе
# у кузнеца однажды появилось бы зелье лечения без всякой причины.
full = S.clean_trader({"name": "Кузнец", "city": "Эль", "place": "кузня",
                       "stock": [{"name": "лом", "count": 2}], "visited": 1})
check("непустые полки завоз не расширяет новым товаром",
      S.restock_trader(full, 50) == []
      and [line["name"] for line in full["stock"]] == ["лом"], full["stock"])

print("\n=== I. поиск торговца: имя нужно только при выборе")
srv, _w = server("Аня")
one = trader(srv, "Гарен", [("факел", 2)])
check("один торговец в месте находится без имени",
      (S.find_trader(srv.state["traders"], srv.state["place"]) or {}).get("name") == "Гарен",
      S.find_trader(srv.state["traders"], srv.state["place"]))
trader(srv, "Клава", [("лом", 1)])
check("двое без имени — None: выбор за игроком, а не за кодом",
      S.find_trader(srv.state["traders"], srv.state["place"]) is None,
      S.find_trader(srv.state["traders"], srv.state["place"]))
check("по имени находится нужный",
      (S.find_trader(srv.state["traders"], srv.state["place"], "Клава") or {}).get("name")
      == "Клава", S.find_trader(srv.state["traders"], srv.state["place"], "Клава"))
# Сравнение города через same_place, а не точной строкой: модель передёргивает
# формулировки («Эль» против «город Эль»), это уже замерено на маркере МЕСТО.
check("город узнаётся, сказанный другими словами",
      len(S.traders_in(srv.state["traders"], "город Эль")) == 2,
      S.traders_in(srv.state["traders"], "город Эль"))
check("торговцы чужого города здесь не считаются",
      S.traders_in(srv.state["traders"], "Хармонд") == [],
      S.traders_in(srv.state["traders"], "Хармонд"))


async def scenario():
    print("\n=== J. /trader: лавка от хоста и запись в журнал отряда")
    srv, w = server("Аня", "Борис")
    anya = w["Аня"]
    await srv.buy_item(anya, "Аня", "зелье")
    check("без лавки покупка отказана понятно, а не молча",
          "Торговца здесь нет" in anya.texts(), anya.texts())
    anya.sent.clear()
    await srv.trader_cmd(anya, "Аня", "Гарен зелье лечения 2, факел 3")
    check("товар из одной строки разобран по запятым",
          "зелье лечения ×2" in anya.texts() and "факел ×3" in anya.texts(), anya.texts())
    # Город и место берутся из ТЕКУЩЕЙ сцены, а не из аргумента: место ставит рассказчик
    # маркером МЕСТО, и второй источник правды о том, где отряд, не нужен.
    record = list(srv.state["traders"].values())[0]
    check("лавка привязана к месту сцены, а не к аргументу",
          (record["city"], record["place"]) == ("Эль", "рыночная площадь"), record)
    # Запись известна ВСЕМУ отряду (knows=[]): лавка в городе не тайна, её видит каждый,
    # кто в неё пришёл. Структурная строка, а не проза: журнал ищется по подстроке.
    notes = [entry["text"] for entry in srv.state["knowledge"]]
    check("торговец записан в журнал структурной строкой",
          notes == ["торговец Гарен, город Эль, место рыночная площадь"], notes)
    check("запись общая, а не личная",
          all(not entry.get("knows") for entry in srv.state["knowledge"]),
          srv.state["knowledge"])
    anya.sent.clear()
    await srv.trader_cmd(anya, "Аня", "Гарен лом")
    check("повторный /trader добавляет товар, а не двоит запись журнала",
          len(srv.state["knowledge"]) == 1
          and S.stock_line(record, "лом") is not None, (srv.state["knowledge"], record))
    boris = w["Борис"]
    boris.sent.clear()
    await srv.trader_cmd(boris, "Борис", "Клава верёвка")
    check("не хост лавку не заводит",
          "только хост" in boris.texts() and len(srv.state["traders"]) == 1,
          boris.texts())
    # Место сцены неизвестно — привязать лавку некуда, и это отказ, а не «город пусто».
    srv.state["place"] = ""
    anya.sent.clear()
    await srv.trader_cmd(anya, "Аня", "Клава верёвка")
    check("без места сцены лавку не завести",
          "Место сцены неизвестно" in anya.texts(), anya.texts())

    print("\n=== K. покупка: порядок операций и отказы")
    srv, w = server("Аня")
    anya = w["Аня"]
    trader(srv, "Гарен", [("зелье лечения", 1), ("верёвка", 2)])
    await srv.buy_item(anya, "Аня", "зелье")
    player = srv.state["players"]["Аня"]
    check("без денег товар не уходит и склад цел",
          "Не хватает" in anya.texts() and bag(player) == []
          and S.stock_line(srv.state["traders"]["гарен|эль|рыночная площадь"],
                           "зелье")["count"] == 1, anya.texts())
    S.grant_gold(player, 60 * S.GOLD)
    anya.sent.clear()
    await srv.buy_item(anya, "Аня", "зелье")
    record = srv.state["traders"]["гарен|эль|рыночная площадь"]
    check("вещь в сумке, деньги списаны, товар снят с полки",
          bag(player) == ["зелье лечения"] and player["gold"] == 10 * S.GOLD
          and S.stock_line(record, "зелье")["count"] == 0,
          (bag(player), player["gold"], record["stock"]))
    check("покупка объявлена типом items с источником buy",
          [m for m in anya.of("items") if m.get("source") == "buy"], anya.of("items"))
    check("в строке названы и покупатель, и торговец",
          "Аня купил у Гарен" in anya.texts(), anya.texts())
    # Рассказчику уходит ФАКТ сделки без описания вещи: сумку он не видит (этап 22), но
    # описать сделку обязан, иначе торговец в прозе продолжит хвалить проданный товар.
    check("рассказчику ушёл факт с запретом переигрывать сделку",
          any("сделка уже совершена" in fact for fact in srv.state["mechanics"]),
          srv.state["mechanics"])
    anya.sent.clear()
    await srv.buy_item(anya, "Аня", "зелье")
    check("кончившийся товар отказан своим кодом",
          "кончился" in anya.texts(), anya.texts())
    anya.sent.clear()
    await srv.buy_item(anya, "Аня", "арбалет")
    check("товара нет в лавке — отказ с подсказкой /shop",
          "не найти" in anya.texts() and "/shop" in anya.texts(), anya.texts())

    print("\n=== L. полная сумка: деньги НЕ тронуты, товар на полке")
    # Порядок операций buy_item единственно правильный: место в сумке проверяется
    # покупкой ВПУСТУЮ на копии, и только потом списываются деньги. Иначе игрок остался
    # бы без денег и без предмета.
    srv, w = server("Аня")
    anya = w["Аня"]
    trader(srv, "Гарен", [("верёвка", 2)])
    player = srv.state["players"]["Аня"]
    S.grant_gold(player, 50 * S.GOLD)
    # Забиваем сумку под предел ТЕМ ЖЕ единственным путём, что игра.
    filler = [{"add": True, "item": name} for name in list(S.ITEM_CATALOG)]
    player["inventory"], _ = S.apply_items(player["inventory"], filler)
    while len(S.clean_inventory(player["inventory"])) < S.INVENTORY_LIMIT:
        before = len(S.clean_inventory(player["inventory"]))
        player["inventory"], _ = S.apply_items(
            player["inventory"], [{"add": True, "item": f"сувенир {before}",
                                   "trusted": True}])
        if len(S.clean_inventory(player["inventory"])) == before:
            break
    purse_before = player["gold"]
    anya.sent.clear()
    await srv.buy_item(anya, "Аня", "верёвка")
    record = srv.state["traders"]["гарен|эль|рыночная площадь"]
    check("сумка полна — отказ назвал предел",
          "Сумка полна" in anya.texts(), anya.texts())
    check("деньги остались при игроке", player["gold"] == purse_before, player["gold"])
    check("товар остался на полке", S.stock_line(record, "верёвка")["count"] == 2,
          record["stock"])

    print("\n=== M. продажа: выкуп половиной, вещь уходит торговцу")
    srv, w = server("Аня")
    anya = w["Аня"]
    trader(srv, "Гарен", [("факел", 1)])
    player = srv.state["players"]["Аня"]
    player["inventory"], _ = S.apply_items(player["inventory"],
                                           [{"add": True, "item": "зелье лечения"},
                                            {"add": True, "item": "амулет предков",
                                             "trusted": True}])
    await srv.sell_item(anya, "Аня", "зелье")
    record = srv.state["traders"]["гарен|эль|рыночная площадь"]
    check("выкуп зачислен половиной книжной цены",
          player["gold"] == 25 * S.GOLD, player["gold"])
    check("проданное легло на полку торговцу",
          S.stock_line(record, "зелье") is not None
          and S.stock_line(record, "зелье")["count"] == 1, record["stock"])
    check("продажа объявлена типом items с источником sell",
          [m for m in anya.of("items") if m.get("source") == "sell"], anya.of("items"))
    anya.sent.clear()
    # Вещь без книжной цены выкупать нечем: у неё нет цены ни в каталоге, ни у торговца.
    await srv.sell_item(anya, "Аня", "амулет")
    check("сюжетную вещь без цены никто не выкупает",
          "нет книжной цены" in anya.texts()
          and "амулет предков" in bag(player), (anya.texts(), bag(player)))
    anya.sent.clear()
    await srv.sell_item(anya, "Аня", "катапульта")
    check("чего нет в сумке, того не продать", anya.texts(), anya.texts())

    print("\n=== N. многопользовательское: покупка одного видна остальным сразу")
    # Витрина НЕ хранится у клиента: она собирается сервером под каждого получателя
    # и рассылается после каждого изменения. Иначе второй игрок покупал бы то, что
    # первый уже унёс.
    srv, w = server("Аня", "Борис")
    trader(srv, "Гарен", [("зелье лечения", 1)])
    for player in srv.state["players"].values():
        S.grant_gold(player, 50 * S.GOLD)
    await srv.send_state()
    def left(writer):
        goods = [g for g in writer.shop().get("goods") or []
                 if g["name"] == "зелье лечения"]
        return (goods[0]["count"], goods[0]["affordable"]) if goods else None
    check("до сделки оба видят товар доступным",
          left(w["Аня"]) == (1, True) and left(w["Борис"]) == (1, True),
          (left(w["Аня"]), left(w["Борис"])))
    check("кошелёк едет клиенту СТРОКОЙ, а не числом медяков",
          w["Борис"].purse("Борис") == "50 зм", w["Борис"].purse("Борис"))
    for writer in w.values():
        writer.sent.clear()
    await srv.buy_item(w["Аня"], "Аня", "зелье")
    check("после покупки Ани полка пуста и у Бориса",
          left(w["Борис"]) == (0, False), left(w["Борис"]))
    check("Борису это видно БЕЗ его собственного действия",
          w["Борис"].of("state"), len(w["Борис"].sent))
    w["Борис"].sent.clear()
    await srv.buy_item(w["Борис"], "Борис", "зелье")
    check("второму игроку кончившийся товар не продают",
          "кончился" in w["Борис"].texts()
          and srv.state["players"]["Борис"]["gold"] == 50 * S.GOLD,
          w["Борис"].texts())

    print("\n=== O. витрина для клиента: сервер считает, клиент рисует")
    srv, w = server("Аня")
    trader(srv, "Гарен", [("зелье лечения", 2), ("факел", 0)], persona="скупой")
    player = srv.state["players"]["Аня"]
    S.grant_gold(player, 2 * S.GOLD)
    player["inventory"], _ = S.apply_items(player["inventory"],
                                           [{"add": True, "item": "верёвка"}])
    view = srv.shop_view("Аня")
    goods = {entry["name"]: entry for entry in view["goods"]}
    check("витрина знает торговца, место и характер",
          (view["trader"], view["city"], view["persona"]) == ("Гарен", "Эль", "скупой"),
          view)
    check("кошелёк в витрине тоже строкой", view["purse"] == "2 зм", view["purse"])
    # Клиент единиц хранения не знает и доступность сам не считает — тот же принцип,
    # что у reach: сервер решает, клиент рисует.
    check("дорогой товар помечен недоступным вместе с готовой ценой",
          goods["зелье лечения"]["affordable"] is False
          and goods["зелье лечения"]["price_text"] == "50 зм",
          goods["зелье лечения"])
    check("кончившийся товар недоступен, но с полки не исчез",
          goods["факел"]["count"] == 0 and goods["факел"]["affordable"] is False,
          goods["факел"])
    check("у товара есть описание и вид для тултипа",
          goods["зелье лечения"]["description"] and goods["зелье лечения"]["kind"],
          goods["зелье лечения"])
    check("что можно продать здесь — тоже от сервера",
          [offer for offer in view["sell"] if offer["name"] == "верёвка"
           and offer["price_text"] == "5 см"], view["sell"])
    srv.state["place"] = "Подземелье"
    check("нет торговца — витрины нет вовсе, а не пустая панель",
          srv.shop_view("Аня") == {}, srv.shop_view("Аня"))

    print("\n=== P. завоз считается ТОЛЬКО у той лавки, куда пришли")
    srv, w = server("Аня")
    anya = w["Аня"]
    first = trader(srv, "Гарен", [("зелье лечения", 1)])
    second = trader(srv, "Клава", [("зелье лечения", 1)], place="Эль, под мостом")
    player = srv.state["players"]["Аня"]
    S.grant_gold(player, S.MONEY_MAX)
    srv.state["round"] = 1
    await srv.buy_item(anya, "Аня", "Гарен зелье")
    srv.state["place"] = "Эль, под мостом"
    await srv.buy_item(anya, "Аня", "Клава зелье")
    check("обе полки пусты, у обеих отмечен визит",
          first["visited"] == 1 and second["visited"] == 1
          and S.stock_line(first, "зелье")["count"] == 0
          and S.stock_line(second, "зелье")["count"] == 0, (first, second))
    srv.state["round"] = 1 + S.RESTOCK_ROUNDS
    srv.state["place"] = "Эль, рыночная площадь"
    anya.sent.clear()
    saved, S.random = S.random, Fixed(1)
    try:
        await srv.buy_item(anya, "Аня", "Гарен зелье")
    finally:
        S.random = saved
    check("у Гарена завоз случился и объявлен вслух",
          "пополнить запасы" in anya.texts(), anya.texts())
    # Ключевое: завоз — это ПАМЯТЬ ЛАВКИ, а не тик по раундам. Клава ждёт своего визита.
    check("у Клавы полка так и пуста: к ней не приходили",
          S.stock_line(second, "зелье")["count"] == 0
          and second["visited"] == 1, second)
    # Показ витрины визитом не считается: иначе /shop раз в пять раундов давал бы завоз
    # бесплатно, ничего не покупая.
    srv.state["round"] = 99
    before = dict(second)
    srv.state["place"] = "Эль, под мостом"
    srv.shop_report("Аня")
    check("просмотр витрины завоза не даёт",
          second["visited"] == before["visited"]
          and S.stock_line(second, "зелье")["count"] == 0, second)

    print("\n=== Q. /debug: список из таблицы, сценарий ставит мир игровыми путями")
    srv, w = server("Аня", "Борис")
    anya, boris = w["Аня"], w["Борис"]
    await srv.debug_cmd(anya, "Аня", "")
    report = anya.texts()
    check("список перечисляет каждый сценарий из таблицы",
          all(f"/debug {word}" in report for word in srv.DEBUG_SCENARIOS), report)
    check("список подсказывает обычные команды, а не заменяет их",
          "/shop" in report and "/buy" in report, report)
    boris.sent.clear()
    await srv.debug_cmd(boris, "Борис", "")
    check("список виден и не хосту: знать о возможности не опасно",
          "Дебаг-сценарии" in boris.texts(), boris.texts())
    boris.sent.clear()
    await srv.debug_cmd(boris, "Борис", "shop")
    check("запуск сценария не хосту запрещён: мир меняется",
          "только хосту" in boris.texts() and not srv.state["traders"], boris.texts())
    anya.sent.clear()
    await srv.debug_cmd(anya, "Аня", "чушь")
    check("неизвестный сценарий назван вместе со списком известных",
          "Не знаю сценарий" in anya.texts() and "shop" in anya.texts(), anya.texts())
    anya.sent.clear()
    await srv.debug_cmd(anya, "Аня", "shop")
    record = list(srv.state["traders"].values())[0]
    stock = {line["name"]: line["count"] for line in S.clean_stock(record["stock"])}
    check("лавка заведена с обещанным составом",
          stock == {name: count for name, count in srv.DEBUG_SHOP_STOCK}, stock)
    # Пустая полка получена add_stock + take_stock, а не записью нуля: иначе дебаг
    # показывал бы состояние, которого игра создать не может.
    check("позиция «кончилось» есть, и это след торговли",
          stock.get("крюк-кошка") == 0, stock)
    check("сцена и место поставлены как в игре",
          (srv.state["scene_type"], srv.state["place"])
          == ("торговля", srv.DEBUG_PLACE), (srv.state["scene_type"], srv.state["place"]))
    # Деньги и вещи получают ВСЕ игроки: главное, что проверяют руками, — как покупка
    # одного видна остальным, и с одним платёжеспособным игроком этого не сделать.
    check("кошелёк и сумка выданы каждому игроку, а не одному хосту",
          all(player["gold"] == srv.DEBUG_PURSE
              and set(srv.DEBUG_BAG) <= set(bag(player))
              for player in srv.state["players"].values()),
          {name: (player["gold"], bag(player))
           for name, player in srv.state["players"].items()})
    anya.sent.clear()
    await srv.debug_cmd(anya, "Аня", "shop")
    check("повторный запуск не удваивает кошелёк",
          srv.state["players"]["Аня"]["gold"] == srv.DEBUG_PURSE,
          srv.state["players"]["Аня"]["gold"])
    # И сразу проверяем, что подготовленным миром можно ИГРАТЬ обычными командами.
    anya.sent.clear()
    await srv.buy_item(anya, "Аня", "лом")
    check("в дебаг-лавке покупка работает обычной командой",
          "лом" in bag(srv.state["players"]["Аня"]), bag(srv.state["players"]["Аня"]))

    print("\n=== R. хост назначается входом первого игрока")
    # Дефект, найденный при подготовке дебаг-режима: поле state["host"] читали /enemy
    # и /trader, а записывать его было НЕКОМУ — ключа не было ни в схеме, ни в
    # normalize. Обе команды всегда отвечали «может только хост», то есть /enemy был
    # мёртв с появления, а торговцев не мог завести никто.
    srv = GameServer("тест")
    srv.state = S.default_state()
    check("в свежем состоянии хоста ещё нет", srv.state["host"] == "", srv.state["host"])

    class Pipe:
        """Пара reader/writer для add_client: одно имя, потом конец связи."""

        def __init__(self, name):
            self.lines = [json.dumps({"name": name}) + "\n", ""]
            self.sent = []

        async def readline(self):
            return self.lines.pop(0).encode() if self.lines else b""

        def write(self, data):
            self.sent.append(json.loads(data.decode()))

        async def drain(self):
            pass

        def close(self):
            pass

        async def wait_closed(self):
            pass

        def get_extra_info(self, *args, **kwargs):
            return ("127.0.0.1", 1)

    first, second = Pipe("Аня"), Pipe("Борис")
    await srv.add_client(first, first)
    check("первый вошедший стал хостом", srv.state["host"] == "Аня", srv.state["host"])
    await srv.add_client(second, second)
    check("второй хоста не отбирает", srv.state["host"] == "Аня", srv.state["host"])
    # Роль переживает перезапуск через сейв: порядок входа в следующий раз ничего
    # не меняет.
    saved = json.loads(json.dumps(srv.state))
    S.normalize(saved)
    check("хост переживает нормализацию сейва", saved["host"] == "Аня", saved["host"])
    # Но если хоста в списке игроков больше нет (карточку удалили руками), роль обязана
    # перейти вошедшему — иначе хостовые команды остались бы недоступны навсегда.
    srv.state["host"] = "Призрак"
    third = Pipe("Гром")
    await srv.add_client(third, third)
    check("хост-призрак сменяется вошедшим", srv.state["host"] == "Гром",
          srv.state["host"])
    srv.state["host"] = 12345
    S.normalize(srv.state)
    check("мусор в поле хоста чистится до пустой строки", srv.state["host"] == "",
          srv.state["host"])


asyncio.run(scenario())

print("\n=== S. промпт: реестр без товара, только свой город")
traders = {}
for name, spot, persona in (("Гарен", "рыночная площадь", "скупой кузнец"),
                            ("Клава", "под мостом", "")):
    record = S.clean_trader({"name": name, "city": "Эль", "place": spot,
                             "persona": persona,
                             "stock": [{"name": "зелье лечения", "count": 3}]})
    traders[S.trader_key(name, "Эль", spot)] = record
block = P.traders_block(traders, "Эль, рыночная площадь")
check("реестр называет торговцев города", "Гарен" in block and "Клава" in block, block)
check("место и характер названы", "рыночная площадь" in block and "скупой" in block, block)
# Ремесло (этап 25, шаг 3) в реестр ВХОДИТ, и это не противоречит правилу ниже. Товар —
# состояние, которым распоряжается код (цены и количество меняются командами игрока).
# Ремесло — лицо лавки: оно не меняется, стоит одно слово и отвечает на вопрос «к кому
# идти за доспехом». Без него модель посылает отряд за латами к зеленщику.
check("ремесло лавки названо: иначе модель не отличит кузнеца от травницы",
      S.DEFAULT_TRADE in block or "кузнец" in block, block)
# Витрина — данные кода: цены и количество меняются командами игрока, и модель их
# не видит вовсе (как не видит сумку с этапа 22). Иначе проза о товаре разошлась бы
# с механикой ровно так же, как расходился урон.
check("товар и цены в промпт НЕ попадают",
      "зелье" not in block and "50" not in block and "3" not in block, block)
check("другой город — блока нет вообще",
      P.traders_block(traders, "Хармонд, площадь") == "",
      P.traders_block(traders, "Хармонд, площадь"))
check("без места блока нет", P.traders_block(traders, "") == "",
      P.traders_block(traders, ""))
check("предел числа строк соблюдён",
      len(P.traders_block(traders, "Эль, рынок", limit=1).strip().splitlines()) <= 2,
      P.traders_block(traders, "Эль, рынок", limit=1))
# Правило про новые лавки живёт в надстройке сцены, а не в шапке реестра: шапка уезжает
# каждый раунд, надстройка — только в торговых сценах.
#
# С этапа 26 правило ДРУГОЕ: заводить лавку можно, но объявить её надо блоком ТОРГОВЕЦ.
# Прежний прямой запрет снят — он и был причиной того, что отыгранный вход в магазин
# не открывал витрину.
addon = P.SCENE_ADDONS.get("торговля", "")
check("надстройка торговли требует объявлять новую лавку блоком",
      "ТОРГОВЕЦ" in addon and "не сможет ничего" in addon, addon)

print("\n=== T. структурные инварианты денег и склада")
# Область поиска — РЕЕСТР (обход каталога dnd), а не пара имён файлов. До этапа 39 здесь
# стоял кортеж ("state.py", "server.py"), и он был безопасен ровно пока кошелёк целиком
# лежал в state.py. Этап 39 увёз clean_money в dnd/money.py — имя в списке разрешённых
# ниже стало указывать в файл, которого проверка не читает вовсе, а этап 40 увезёт склад,
# и «правят только take_stock и add_stock» проверялось бы в двух файлах из двадцати двух.
# Сторож, читающий один файл, охраняет файл, а не правило (MEASUREMENTS 5.1).
sys.path.insert(0, os.path.join(ROOT, "tests"))
from _sources import SRC  # noqa: E402


def writers_outside(key, allowed):
    """Функции всего пакета, которые пишут запись[key] мимо разрешённых. С адресом."""
    found = []
    for module, tree in SRC.trees():
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if node.name in allowed:
                continue
            for inner in ast.walk(node):
                targets = list(inner.targets) if isinstance(inner, ast.Assign) else (
                    [inner.target] if isinstance(inner, (ast.AugAssign, ast.AnnAssign))
                    else [])
                for target in targets:
                    if isinstance(target, ast.Subscript) \
                            and isinstance(target.slice, ast.Constant) \
                            and target.slice.value == key:
                        found.append(f"{module}:{inner.lineno} в {node.name}")
    return found


# Кошелёк правят только свои функции. Пополнение и списание РАЗДЕЛЕНЫ намеренно:
# проверка «хватает ли» есть только в spend_gold, и одна функция со знаком позволила бы
# обойти её отрицательным начислением.
ALLOWED_GOLD = {"grant_gold", "spend_gold", "normalize", "new_player"}
offenders = writers_outside("gold", ALLOWED_GOLD)
check("кошелёк меняют только grant_gold и spend_gold", offenders == [], offenders)
probe = ast.parse('def f(p):\n    p["gold"] = 1\n')
check("сама проверка кошелька работоспособна",
      any(isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Subscript)
          and n.targets[0].slice.value == "gold" for n in ast.walk(probe)))
check("область поиска — весь пакет, а не пара файлов", len(SRC.files()) >= 20,
      len(SRC.files()))

# Склад меняют только take_stock и add_stock. Иначе очередная команда однажды правила бы
# count напрямую, и «кончилось» разошлось бы с тем, что видит игрок.
ALLOWED_STOCK = {"take_stock", "add_stock", "clean_stock", "clean_trader"}
stock_offenders = writers_outside("stock", ALLOWED_STOCK) \
    + writers_outside("count", ALLOWED_STOCK)
check("склад правят только take_stock и add_stock", stock_offenders == [], stock_offenders)

# Сделки обязаны ходить через единственные пути сумки и кошелька. Если завтра кто-то
# впишет вещь присваиванием, проверка это назовёт — так уже случилось в этапе 24,
# когда купленный предмет писался копией probe (поймал stage12).
with open(os.path.join(ROOT, "dnd", "server.py"), encoding="utf-8") as handle:
    server_source = handle.read()
tree = ast.parse(server_source, filename="server.py")
by_name = {node.name: node for node in ast.walk(tree)
           if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}


def calls_of(func_name):
    node = by_name.get(func_name)
    return {inner.func.id if isinstance(inner.func, ast.Name) else
            (inner.func.attr if isinstance(inner.func, ast.Attribute) else "")
            for inner in ast.walk(node) if isinstance(inner, ast.Call)} if node else set()


check("buy_item ходит через apply_items, spend_gold и take_stock",
      {"apply_items", "spend_gold", "take_stock"} <= calls_of("buy_item"),
      sorted(calls_of("buy_item")))
check("sell_item ходит через apply_items, grant_gold и add_stock",
      {"apply_items", "grant_gold", "add_stock"} <= calls_of("sell_item"),
      sorted(calls_of("sell_item")))
check("debug_shop ставит мир игровыми путями, а не записью в состояние",
      {"add_stock", "take_stock", "grant_gold", "apply_items"} <= calls_of("debug_shop"),
      sorted(calls_of("debug_shop")))
# Завоз зовётся только из сделок: visit_trader стоит в buy_item и sell_item и НЕ стоит
# в shop_report — «визит это сделка», иначе просмотр витрины давал бы завоз бесплатно.
check("завоз привязан к сделкам, а не к показу витрины",
      "visit_trader" in calls_of("buy_item") and "visit_trader" in calls_of("sell_item")
      and "visit_trader" not in calls_of("shop_report"),
      (sorted(calls_of("buy_item")), sorted(calls_of("shop_report"))))

print("\n=== U. таблица команд знает новые команды")
for keyword in ("/buy", "/sell", "/shop", "/trader", "/traders", "/debug"):
    check(f"{keyword} есть в таблице", keyword in COMMAND_META, sorted(COMMAND_META))
    check(f"{keyword} упомянут в справке", keyword in HELP_TEXT, keyword)
# Сделка — поступок, и лежачему она запрещена; посмотреть витрину можно и лежа.
check("/buy и /sell запрещены без сознания",
      COMMAND_META["/buy"] is False and COMMAND_META["/sell"] is False,
      (COMMAND_META["/buy"], COMMAND_META["/sell"]))
check("/shop и /debug разрешены всегда: это про стол, а не про поступок",
      COMMAND_META["/shop"] is True and COMMAND_META["/debug"] is True,
      (COMMAND_META["/shop"], COMMAND_META["/debug"]))

print()
if bad:
    print(f"ПРОВАЛЫ ({len(bad)}):")
    for name in bad:
        print("  - " + name)
else:
    print("Все проверки этапа 24 зелёные.")
sys.exit(1 if bad else 0)
