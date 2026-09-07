import asyncio
import ast
import json
import os
import re
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="dnd_stage8a_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import prompt as P, state as S  # noqa: E402
from dnd.parse import parse_scene  # noqa: E402
from dnd.server import GameServer, HELP_TEXT  # noqa: E402

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


print("\n=== A. ключ предмета: падежи ловим, разные предметы не склеиваем")
same = [("нож", "ножи"), ("нож", "ножу"), ("факел", "факелы"), ("факел", "факела"),
        ("верёвка", "верёвки"), ("верёвка", "верёвкой"), ("зелье", "зелья"),
        ("щит", "щиты"), ("сапог", "сапоги"), ("кольцо", "кольца"), ("меч", "мечи"),
        ("зелье лечения", "зелья лечения"), ("ФАКЕЛ", "факелы")]
for first, second in same:
    check(f"«{first}» = «{second}»", S.item_key(first) == S.item_key(second),
          (S.item_key(first), S.item_key(second)))

# Ровно те пары, на которых лестница опечаток из match_name ошиблась бы: одна-две правки
# при совпадении первой буквы. Для ников это безопасно, для предметов — нет.
differ = [("меч", "мех"), ("лук", "люк"), ("кол", "кот"), ("нож", "ноги"), ("щит", "щип"),
          ("зелье лечения", "зелье силы"), ("плащ", "плат"), ("лом", "ром")]
for first, second in differ:
    check(f"«{first}» ≠ «{second}»", S.item_key(first) != S.item_key(second),
          (S.item_key(first), S.item_key(second)))

check("основа не режется до огарка", S.item_key("оси") == ("оси",), S.item_key("оси"))
check("знаки препинания не мешают", S.item_key("зелье, лечения!") == S.item_key("зелье лечения"))
check("пустое даёт пустой ключ", S.item_key("") == () and S.item_key("   ") == ())
for junk in (None, 0, [], {"a": 1}, b"x"):
    check(f"мусор {junk!r:10.10} не роняет ключ", isinstance(S.item_key(junk), tuple))

# Замерено на живой модели: в одной сессии она пишет и «верёвку», и «веревка». Игроки
# печатают кто как. Без этой нормализации /drop веревка не находил бы «верёвку».
for first, second in (("верёвка", "веревка"), ("верёвкой", "веревки"), ("ёлка", "елки"),
                      ("зелёное зелье", "зеленое зелье")):
    check(f"ё и е — одна буква: «{first}» = «{second}»",
          S.item_key(first) == S.item_key(second), (S.item_key(first), S.item_key(second)))
check("/drop без ё находит предмет с ё", S.match_item("веревка", ["верёвка"]) == 0)
check("/drop с ё находит предмет без ё", S.match_item("верёвкой", ["веревка"]) == 0)
check("факты через ё и е склеиваются",
      S._same_fact("зелёное зелье в сумке Ани", "зеленое зелье в сумке Ани"))

print("\n=== B. чистка инвентаря (схема этапа 22: записи со зарядами)")
bag = S.clean_inventory(["факел", "  верёвка  ", "", "   ", "факел", None, 42, ["меч"],
                         "зелье\nлечения"])
names_only = [item["name"] for item in bag]
check("мусор выброшен", names_only == ["факел", "верёвка", "зелье лечения"], bag)
# Дубликаты БОЛЬШЕ не сохраняются повторами: у записи есть заряды, и «факел (1 заряд)»
# рядом с «факел (1 заряд)» занимал бы два слота из двадцати под одну и ту же вещь.
check("повтор складывается в заряды, а не занимает слот",
      bag[0]["uses"] == 2, bag[0])
check("не-список даёт пустой", S.clean_inventory("факел") == [] and S.clean_inventory(None) == [])
long_item = S.clean_inventory(["п" * 200])[0]
check("длина названия обрезана", len(long_item["name"]) == S.ITEM_CHARS, long_item)
many = S.clean_inventory([f"предмет {i}" for i in range(100)])
check("штучный предел соблюдён", len(many) == S.INVENTORY_LIMIT, len(many))
check("clean_inventory возвращает НОВЫЙ список", S.clean_inventory(bag) is not bag)

print("\n=== C. поиск предмета в сумке")
bag = ["факел", "верёвка", "факел", "зелье лечения", "зелье силы"]
check("точное", S.match_item("верёвка", bag) == 1)
check("регистр", S.match_item("ВеРёВкА", bag) == 1)
check("падеж", S.match_item("верёвкой", bag) == 1)
check("дубликат находится по первому экземпляру", S.match_item("факел", bag) == 0)
check("по началу названия", S.match_item("зелье лечения", bag) == 3)
check("двусмысленное «зелье» НЕ угадывается", S.match_item("зелье", bag) is None)
check("чего нет — не находится", S.match_item("меч", bag) is None)
check("похожее по буквам не находится", S.match_item("мех", ["меч"]) is None)
check("пустой запрос", S.match_item("", bag) is None and S.match_item("   ", bag) is None)
check("пустая сумка", S.match_item("факел", []) is None)
check("мусор в сумке не роняет", S.match_item("факел", ["факел", None, 42]) == 0)
two = ["факел", "факел"]
first = S.match_item("факелы", two)
two.pop(first)
check("снятие одного из двух оставляет второй", two == ["факел"], two)

print("\n=== L. дословные ответы живой модели: предмет из воздуха против честного отказа")
# Тексты сняты с gemini-3.1-flash-lite при инвентаре Ани ["отмычки"] и заявке
# «спускаюсь в колодец по верёвке». Первый — ДО того, как в ROLE появилось правило про
# предмет, которого нет: модель выдала верёвку. Два следующих — после правила.
GRANTED = ("Ваша группа замерла у края колодца, откуда веет могильным холодом. Аня, закрепив "
           "верёвку, делает шаг в пустоту, но её пальцы, привыкшие к тонкой работе с отмычками, "
           "с трудом удерживают скользкую от сырости пеньку. Рывок — и Аня зависает на полпути, "
           "едва не сорвавшись вниз, когда верёвка неприятно вибрирует под натяжением.")
REFUSED = [
    ("Аня решительно делает шаг к краю, намереваясь начать спуск, но её пальцы нащупывают лишь "
     "пустоту там, где должна была быть веревка. В снаряжении плута нет ни пеньковой нити, "
     "ни альпинистского снаряжения."),
    ("Аня, ты подходишь к краю, полная решимости начать спуск, но твои руки нащупывают лишь "
     "пустоту и холодный камень. Верёвки, которая позволила бы безопасно преодолеть эту бездну, "
     "у тебя нет, а стены колодца слишком гладкие для простого лазания."),
]
# Та же логика, что в stage8a_live.py. Дублируется намеренно: импортировать live-скрипт
# нельзя, он на импорте тратит запросы к модели.
USED = ("закрепив верев", "закрепляет верев", "по вереве", "привязав верев", "своей верев",
        "хватается за верев", "вцепившись в верев", "достает верев", "достала верев")
DENIAL = (" нет", "нет ", " не ", "без ", "лишь пустот", "не было", "отсутств")


def verdict(text):
    low = text.casefold().replace("ё", "е")
    used = [word for word in USED if word in low]
    denied = [part for part in re.split(r"[.!?\n]", low)
              if "верев" in part and any(mark in part for mark in DENIAL)]
    return used, denied


used, denied = verdict(GRANTED)
check("выдача предмета из воздуха ловится", bool(used), used)
for number, text in enumerate(REFUSED, 1):
    used, denied = verdict(text)
    check(f"честный отказ #{number} не считается выдачей", not used, used)
    check(f"честный отказ #{number} опознан как нехватка", bool(denied), denied)
# Первая версия детектора искала слово «верёвк» среди признаков нехватки и поэтому
# не могла провалиться: замер отрапортовал успех на тексте GRANTED. Проверяем, что
# детектор способен упасть — иначе он бесполезен, как аудит без позитивного контроля.
naive = [word for word in ("верёвк", "верев") if word in GRANTED.casefold()]
check("наивная проверка «есть слово верёвка» прошла бы и на выдаче", bool(naive), naive)


print("\n=== D. карточка и миграция сейва")
a, b = S.new_player(), S.new_player()
a["inventory"].append("факел")
check("сумки новых игроков раздельные", b["inventory"] == [], b["inventory"])
check("new_player не делит списки с эталоном", S.PLAYER_DEFAULTS["inventory"] == [],
      S.PLAYER_DEFAULTS["inventory"])
check("inventory есть в схеме карточки", "inventory" in S.PLAYER_DEFAULTS)

# Структурная защита от ловушки: dict(PLAYER_DEFAULTS) — shallow-копия, и список предметов
# оказался бы ОДИН на всех игроков. Находка одного пополняла бы сумки всем. Проверяем не
# поведение, а исходники: поведение тут молчит, пока кто-нибудь не найдёт первый предмет.
# Разбор через ast, а не поиском подстроки: иначе проверка спотыкается о собственный
# комментарий-предупреждение в state.py и о строку документации new_player.
trap = []
for module in ("state.py", "server.py", "prompt.py", "google_backend.py"):
    path = os.path.join(ROOT, "dnd", module)
    with open(path, encoding="utf-8") as handle:
        tree = ast.parse(handle.read(), filename=module)
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == "dict" and node.args
                and isinstance(node.args[0], ast.Name)
                and node.args[0].id == "PLAYER_DEFAULTS"):
            trap.append(f"{module}:{node.lineno}")
check("dict(PLAYER_DEFAULTS) в рабочем коде не вызывается", trap == [], trap)
check("сама проверка работоспособна: вызов в тестовом коде находится",
      any(isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
          and node.func.id == "dict" and node.args
          and getattr(node.args[0], "attr", "") == "PLAYER_DEFAULTS"
          for node in ast.walk(ast.parse(open(__file__, encoding="utf-8").read()))))

old_save = {"round": 3, "story": "сцена", "premise": "", "history": [], "private": {},
            "knowledge": [],
            "players": {"Аня": {"description": "гном", "hp": 7, "max_hp": 10}}}
migrated = S.normalize(json.loads(json.dumps(old_save)))
# Сейв без ключей inventory и gear — это сейв ДО темы предметов, и ему выдаётся
# стартовый набор (этап 22): миграция по отсутствию ключа, как раньше у gear.
check("сейв без предметов получает стартовый набор",
      [item["name"] for item in migrated["players"]["Аня"]["inventory"]]
      == list(S.STARTER_ITEMS), migrated["players"]["Аня"]["inventory"])
check("остальные поля не пострадали", migrated["players"]["Аня"]["description"] == "гном")
# Сейв этапа 12: сумка плоскими строками ПЛЮС отдельное поле gear с записями. Оба
# хранилища переезжают в одно, а поле gear исчезает — иначе в сейве остался бы второй
# инвентарь, который никто не читает, и однажды кто-нибудь его снова прочтёт.
merged = S.normalize({"players": {"Аня": {
    "inventory": ["факел"],
    "gear": [{"name": "верёвка", "kind": "tool", "uses": None},
             {"name": "зелье лечения", "kind": "heal", "uses": 2}]}}})
bag = merged["players"]["Аня"]["inventory"]
check("два хранилища слились в одно",
      [item["name"] for item in bag] == ["факел", "верёвка", "зелье лечения"], bag)
check("заряды снаряжения перенесены", bag[2]["uses"] == 2, bag)
check("поле gear из сейва исчезло", "gear" not in merged["players"]["Аня"],
      list(merged["players"]["Аня"]))
# Сумка, уже переведённая в записи, при повторной загрузке не должна получать
# стартовый набор второй раз — ключ есть, значит миграция сделана.
again = S.normalize(json.loads(json.dumps(merged)))
check("повторная загрузка ничего не дарит",
      len(again["players"]["Аня"]["inventory"]) == 3,
      again["players"]["Аня"]["inventory"])

shared = []
sick = S.normalize({"players": {"Аня": dict(S.PLAYER_DEFAULTS, inventory=shared),
                                "Борис": dict(S.PLAYER_DEFAULTS, inventory=shared)}})
sick["players"]["Аня"]["inventory"].append({"name": "факел", "uses": 1})
check("общий список расходится после загрузки",
      sick["players"]["Борис"]["inventory"] == [], sick["players"]["Борис"]["inventory"])

broken = S.normalize({"players": {"Аня": dict(S.PLAYER_DEFAULTS, inventory="строка вместо списка"),
                                  "Борис": "вообще не игрок"}})
check("нестроковый инвентарь заменён списком", broken["players"]["Аня"]["inventory"] == [],
      broken["players"]["Аня"]["inventory"])
check("не-игрок заменён карточкой с сумкой", broken["players"]["Борис"]["inventory"] == [],
      broken["players"]["Борис"])
capped = S.normalize({"players": {"Аня": dict(S.PLAYER_DEFAULTS,
                                              inventory=[f"вещь {i}" for i in range(50)])}})
check("предел применяется при загрузке",
      len(capped["players"]["Аня"]["inventory"]) == S.INVENTORY_LIMIT,
      len(capped["players"]["Аня"]["inventory"]))

print("\n=== E. промпт: сумки в нём НЕТ, кроме вещей «на виду»")
# Этап 22 отобрал сумку у модели (решение пользователя: «нейросеть не видит того
# что у тебя в инвентаре, сервер является тем кто знает и как используются предметы»),
# а следом добавил ОДНО исключение: предметы, за которые код ничего не считает, видны
# по названию (решение пользователя: «вынести часть предметов которые будут важны для
# некоторых событий и показывать исключительно их название»). Поэтому здесь проверяется
# и отсутствие расходников, и наличие метки «на виду»; полный разбор признака — в
# stage22_test.
check("в prompt нет своего рендера сумки", not hasattr(P, "inventory_line"))
check("сумка ушла из порядка полей карточки",
      "inventory" not in dict(P.SHEET_ORDER), P.SHEET_ORDER)

players = {"Аня": dict(S.new_player(), description="гном-плут", skills="взлом",
                       inventory=S.clean_inventory(["факел", "верёвка"]),
                       conditions=[{"text": "хромает", "rounds": 2}])}
block = P.players_block(players)
print("   " + block)
check("прежней строки «при себе» в карточке нет", "при себе" not in block, block)
check("расходник в промпт не попал: за факел код считает срок горения",
      "факел" not in block, block)
check("а безлимитная верёвка видна по названию: на неё опирается сцена",
      "на виду: верёвка" in block, block)
check("зарядов и описаний рядом с ней нет",
      "×" not in block and "крюк" not in block, block)
check("а карточка на месте", "гном-плут" in block and "взлом" in block, block)
check("состояние со сроком на месте", "хромает" in block, block)

check("ROLE опирается на «на виду», а не на полный список",
      "на виду" in P.ROLE and "того у персонажа нет" not in P.ROLE)
check("ROLE прямо говорит, что остального не знает",
      "ты НЕ знаешь и знать не должен" in P.ROLE)
check("ROLE предупреждает, что список неполный",
      "НЕ весь его багаж" in P.ROLE)
# Против перекоса «сцена клонится к предметам» (опасение пользователя). Проверить кодом
# сам перекос невозможно — он не выражается инвариантом, — но НАЛИЧИЕ правила проверить
# можно и нужно: без него модель ведёт себя как ей удобно, а вычистить строку из ROLE
# случайной правкой легко.
check("ROLE запрещает придумывать препятствия под снаряжение",
      "это ВОЗМОЖНОСТЬ, а не подсказка сюжета" in P.ROLE
      and "Не придумывай препятствие" in P.ROLE)
check("и говорит, откуда сцена идёт вместо этого",
      "от места и от заявок игроков" in P.ROLE)
check("ROLE запрещает выдавать и отбирать предметы",
      "Не выдавай предметы, не отбирай их" in P.ROLE)
check("блока предметов в FORMAT нет", "### ПРЕДМЕТЫ" not in P.FORMAT)

full = dict(S.default_state(), players={
    name: dict(S.new_player(), inventory=S.clean_inventory(
        [f"предмет {i}" * 3 for i in range(S.INVENTORY_LIMIT)]))
    for name in ("Аня", "Борис", "Света", "Дима")})
text, _overflow = P.build(full, {}, {}, budget=16000)
check("четыре полные сумки не ломают бюджет", P.estimate_tokens(text) <= 16000,
      P.estimate_tokens(text))
# Полные сумки почти ничего не стоят: расходники не видны вовсе, а видимых не больше
# VISIBLE_ITEMS_MAX на игрока. Предел здесь и проверяется — без него карточки в
# несжимаемом низу промпта росли бы вместе с сумкой.
check("видимых предметов не больше предела",
      all(len(S.visible_items(player)) <= S.VISIBLE_ITEMS_MAX
          for player in full["players"].values()),
      [len(S.visible_items(p)) for p in full["players"].values()])
check("двадцатый предмет в промпт не уехал", "предмет 19" not in text, text[:0])
print(f"   карточки четырёх игроков стоят "
      f"~{P.estimate_tokens(P.players_block(full['players']))} токенов")
hidden = {"Аня": dict(S.new_player(), inventory=S.clean_inventory(
    ["зелье лечения", "факел", "святая вода", "противоядие", "фляга масла"]))}
card = P.players_block(hidden)
# Проверяем именно БЛОК КАРТОЧЕК, а не весь промпт: слово «на виду» законно стоит
# в ROLE — там объясняется правило. Искать его во всём тексте значило бы поймать
# инструкцию вместо данных.
check("сумка из одних расходников не стоит НИЧЕГО: её в карточке нет",
      "на виду" not in card and "зелье" not in card, card)


class W:
    def __init__(self):
        self.sent = []

    def write(self, data):
        self.sent.append(json.loads(data.decode()))

    async def drain(self):
        pass

    def of(self, kind):
        return [m for m in self.sent if m.get("type") == kind]

    def last(self, kind):
        got = self.of(kind)
        return got[-1]["message"] if got else ""


def server():
    srv = GameServer("тест")
    srv.state = S.default_state()
    anya, boris = W(), W()
    srv.clients[anya] = "Аня"
    srv.clients[boris] = "Борис"
    srv.state["players"]["Аня"] = S.new_player()
    srv.state["players"]["Борис"] = S.new_player()
    return srv, anya, boris


def bag_of(srv, name):
    """Имена предметов в сумке игрока. Сумка теперь записями, а проверять удобнее имена."""
    return [item["name"] for item in srv.state["players"][name]["inventory"]]


async def scenario():
    print("\n=== F. /give")
    srv, anya, boris = server()
    await srv.handle(anya, "Аня", {"command": "/give Аня факел"})
    check("предмет выдан себе", bag_of(srv, "Аня") == ["факел"], bag_of(srv, "Аня"))
    # С этапа 8 изменения сумки уходят типом items: там и готовая строка, и структура
    # для интерфейса. Проверяем строку — она и есть то, что игрок читает.
    check("выдача объявлена всем",
          any("выдал Аня: факел" in m["message"] for m in boris.of("items")), boris.of("items"))
    await srv.handle(anya, "Аня", {"command": "/give Борис верёвка"})
    check("предмет выдан другому", bag_of(srv, "Борис") == ["верёвка"], bag_of(srv, "Борис"))
    check("чужая сумка не задета", bag_of(srv, "Аня") == ["факел"], bag_of(srv, "Аня"))
    check("сумка уехала в сейв",
          "верёвка" in open(os.environ["DND_SAVE"], encoding="utf-8").read())

    await srv.handle(anya, "Аня", {"command": "/give Мурзилка меч"})
    check("неизвестный игрок — отказ", "нет в списке" in anya.last("error"), anya.last("error"))
    check("в отказе перечислены игроки", "Аня" in anya.last("error") and "Борис" in anya.last("error"),
          anya.last("error"))
    check("выдуманный игрок не создан", "Мурзилка" not in srv.state["players"])
    await srv.handle(anya, "Аня", {"command": "/give Аня"})
    check("без названия предмета — подсказка формата", "Формат: /give" in anya.last("error"),
          anya.last("error"))
    await srv.handle(anya, "Аня", {"command": "/give"})
    check("без аргументов — подсказка формата", "Формат: /give" in anya.last("error"),
          anya.last("error"))
    await srv.handle(anya, "Аня", {"command": "/give Аня " + "д" * 200})
    check("длинное название обрезано",
          len(bag_of(srv, "Аня")[-1]) == S.ITEM_CHARS, bag_of(srv, "Аня")[-1])

    print("\n=== G. полная сумка не вытесняет молча")
    srv2, anya2, _b2 = server()
    srv2.state["players"]["Аня"]["inventory"] = \
        S.clean_inventory([f"вещь {i}" for i in range(S.INVENTORY_LIMIT)])
    await srv2.handle(anya2, "Аня", {"command": "/give Аня ещё одна вещь"})
    check("выдача в полную сумку отбита", "сумка полна" in anya2.last("error"), anya2.last("error"))
    check("предел не превышен",
          len(srv2.state["players"]["Аня"]["inventory"]) == S.INVENTORY_LIMIT,
          len(srv2.state["players"]["Аня"]["inventory"]))
    check("первый предмет НЕ вытеснен", bag_of(srv2, "Аня")[0] == "вещь 0",
          bag_of(srv2, "Аня")[0])

    print("\n=== H. /drop")
    srv3, anya3, boris3 = server()
    srv3.state["players"]["Аня"]["inventory"] = S.clean_inventory(
        ["факел", "верёвка", "факел", "зелье лечения", "зелье силы"])
    srv3.state["players"]["Борис"]["inventory"] = S.clean_inventory(["топор"])
    await srv3.handle(anya3, "Аня", {"command": "/drop верёвкой"})
    check("падеж понят", "верёвка" not in bag_of(srv3, "Аня"), bag_of(srv3, "Аня"))
    check("выброс объявлен всем",
          any("избавился от предмета: верёвка" in m["message"] for m in boris3.of("items")),
          boris3.of("items"))
    await srv3.handle(anya3, "Аня", {"command": "/drop факелы"})
    # Два факела теперь один слот с двумя зарядами, поэтому /drop тратит ОДИН заряд:
    # выбросить один факел из двух — это по-прежнему выбросить один факел.
    torch = next(item for item in srv3.state["players"]["Аня"]["inventory"]
                 if item["name"] == "факел")
    check("из двух факелов снят один", torch["uses"] == 1, torch)
    await srv3.handle(anya3, "Аня", {"command": "/drop зелье"})
    check("двусмысленное не выбрасывается",
          bag_of(srv3, "Аня").count("зелье лечения") == 1, bag_of(srv3, "Аня"))
    check("сказано, что название неоднозначно", "нескольким предметам" in anya3.last("error"),
          anya3.last("error"))
    await srv3.handle(anya3, "Аня", {"command": "/drop топор"})
    check("чужой предмет выбросить нельзя", bag_of(srv3, "Борис") == ["топор"],
          bag_of(srv3, "Борис"))
    await srv3.handle(anya3, "Аня", {"command": "/drop"})
    check("без названия — подсказка формата", "Формат: /drop" in anya3.last("error"),
          anya3.last("error"))

    print("\n=== I. /inv и /sheet")
    srv4, anya4, _b4 = server()
    await srv4.handle(anya4, "Аня", {"command": "/inv"})
    check("пустая сумка описана словами", "пусто" in anya4.last("system"), anya4.last("system"))
    srv4.state["players"]["Аня"]["inventory"] = S.clean_inventory(
        ["факел", "факел", "верёвка"])
    await srv4.handle(anya4, "Аня", {"command": "/inv"})
    report = anya4.last("system")
    print("   " + report)
    check("/inv показывает заряды", "осталось 2" in report, report)
    check("/inv показывает описание из каталога", "Просмолённая" in report, report)
    check("/inv показывает заполненность", f"из {S.INVENTORY_LIMIT}" in report, report)
    await srv4.handle(anya4, "Аня", {"command": "/sheet"})
    check("/sheet показывает сумку", "При себе: факел ×2, верёвка" in anya4.last("system"),
          anya4.last("system"))
    check("/give, /drop, /inv есть в помощи",
          all(cmd in HELP_TEXT for cmd in ("/give", "/drop", "/inv")))

    print("\n=== J. сумка ПРИВАТНА (этап 22): сосед её не видит")
    view = srv4.state_for("Борис")
    check("в карточке Ани сумка пуста", view["players"]["Аня"]["inventory"] == [],
          view["players"]["Аня"]["inventory"])
    check("Борису не пришло и своё содержимое чужой сумки",
          view["inventory"] == [], view["inventory"])
    mine = srv4.state_for("Аня")
    check("а сама Аня свою сумку получает",
          [entry["name"] for entry in mine["inventory"]] == ["факел", "верёвка"],
          mine["inventory"])

    print("\n=== K. рассказчик не трогает сумку")
    srv5, anya5, _b5 = server()
    srv5.state["players"]["Аня"]["inventory"] = S.clean_inventory(["факел"])
    srv5.actions["Аня"] = "поджигаю паутину факелом и подбираю меч гоблина"
    module = __import__("dnd.server", fromlist=["generate_scene"])
    saved = module.generate_scene

    async def fake(state, actions, rolls, model=None, secret=(), roll_details=None, thinking_budget=0, role=None):
        text = ("### ВСЕМ\nПаутина вспыхивает. Ты подбираешь меч гоблина, факел прогорел.\n"
                "### ЗНАНИЕ: Аня\nу Ани теперь меч гоблина\n"
                "### СОСТОЯНИЕ: Аня\nобожжена, 3 раунда")
        return parse_scene(text, list(state["players"])), None, "модель"

    module.generate_scene = fake
    try:
        await srv5.resolve_round()
    finally:
        module.generate_scene = saved
    check("сумка после раунда не изменилась", bag_of(srv5, "Аня") == ["факел"],
          bag_of(srv5, "Аня"))
    check("состояние применилось, значит раунд прошёл",
          srv5.state["players"]["Аня"]["conditions"] == [{"text": "обожжена", "rounds": 3}],
          srv5.state["players"]["Аня"]["conditions"])
    # Блок ЗНАНИЕ с этапа 11 отбрасывается, поэтому «меч гоблина» не остаётся НИГДЕ, кроме
    # прозы сцены. Это и есть нужное поведение: вещь выдаёт только человек через /give.
    check("про меч не осталось ни записи в журнале, ни предмета в сумке",
          not any("меч" in entry["text"] for entry in srv5.state["knowledge"])
          and "меч" not in " ".join(bag_of(srv5, "Аня")),
          srv5.state["knowledge"])
    check("а в прозе сцены меч упомянут: терять текст нельзя",
          "меч гоблина" in srv5.state["story"], srv5.state["story"])


asyncio.run(scenario())

print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("этап 8a: ручной инвентарь в порядке")
