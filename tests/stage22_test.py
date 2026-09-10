"""Этап 22 на сервере: ОДНО приватное хранилище предметов, наводимые вещи, передача.

Что именно проверяется здесь и почему не в других файлах.

Этап 22 сделал три разные вещи, и первые две уже сторожат переписанные stage8/stage8a
(маркер ПРЕДМЕТЫ отобран, apply_items с зарядами) и stage12 (виды каталога через
use_inventory). Незакрытым остался КЛЕЙ между ними — то, что живёт в server.py и
проверяется только вживую:

ШАГ 1 — МИГРАЦИЯ ДВУХ ХРАНИЛИЩ В ОДНО. До этапа сумка «при себе» (плоские строки,
их менял рассказчик) и снаряжение gear (записи с поведением на сервере) противоречили
друг другу. Живой сейв держит ОБА поля, и переезд обязан быть без потерь: заряды
сохранены, повторы слиты, поле gear исчезло — иначе в сейве останется второй инвентарь,
который никто не читает, и однажды кто-нибудь его снова прочтёт.

ШАГ 2 — ПРИВАТНОСТЬ. Содержимое сумки не уходит нейросети ВОВСЕ (решение пользователя:
«нейросеть не видит того что у тебя в инвентаре, сервер является тем кто знает и как
используются предметы»). Поэтому проверяется отсутствие: ни названий, ни описаний, ни
самого каталога в промпте, и чужая сумка не приезжает соседу в снимке состояния.

ШАГ 3 — ПРЕДМЕТ КАК ПОСТУПОК НА КАРТЕ. Метательная склянка считается ТЕМ ЖЕ аппаратом,
что удар и заклинание (can_reach_cell, resolve_attack, apply_unit_hp), использование
тратит действие раунда, а передача — бесплатное взаимодействие, одно за ход.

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
TMP = tempfile.mkdtemp(prefix="dnd_stage22_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import prompt as P, rules as R, state as S  # noqa: E402
from dnd.server import GameServer, PROTO_VERSION  # noqa: E402
from _sources import SRC  # noqa: E402

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


class Fixed:
    """Подменный кубик: одно значение на все броски. Нужен там, где проверяется
    ПРАВИЛО, а не удача: случайный урон означал бы случайный результат теста."""

    def __init__(self, value):
        self.value = value

    def randint(self, low, high):
        return max(low, min(high, self.value))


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


def names_of(player_or_bag):
    bag = player_or_bag.get("inventory") if isinstance(player_or_bag, dict) \
        else player_or_bag
    return [item["name"] for item in S.clean_inventory(bag)]


def items(*names):
    return S.clean_inventory(list(names))


print("=== A. каталог: у каждой записи есть поведение, описание и цена")
for name, info in S.ITEM_CATALOG.items():
    # Вид обязан быть ИЗВЕСТНЫМ, а не деградировавшим: item_kind терпит опечатку в
    # записи и тихо превращает её в tool, поэтому здесь сверяется само поле каталога.
    check(f"«{name}»: вид известен", info.get("kind") in S.ITEM_KINDS, info.get("kind"))
    check(f"«{name}»: описание одной фразой в пределах",
          bool(info.get("description"))
          and len(info["description"]) <= S.ITEM_DESC_CHARS,
          len(info.get("description") or ""))
    # Цена пока не используется НИЧЕМ (торговцы следующим пунктом плана), но стоять
    # обязана у всех: второй прайс-лист рядом с этим разъехался бы на первой же сделке.
    check(f"«{name}»: цена по книге стоит", isinstance(info.get("price"), int)
          and info["price"] > 0, info.get("price"))
    check(f"«{name}»: название влезает в слот", len(name) <= S.ITEM_CHARS, len(name))
throwables = [name for name, info in S.ITEM_CATALOG.items()
              if S.item_kind(info) == S.ITEM_THROW]
check("наводимые предметы в каталоге есть", bool(throwables), throwables)
for name in throwables:
    info = S.ITEM_CATALOG[name]
    check(f"«{name}» наводится в существо на книжные {S.ITEM_THROW_REACH} клеток",
          S.item_target(info) == S.TARGET_UNIT
          and S.item_range(info) == S.ITEM_THROW_REACH,
          (S.item_target(info), S.item_range(info)))
    check(f"«{name}»: формула урона своя, а не выдуманная на месте",
          isinstance(info.get("damage"), str) and "d" in info["damage"], info.get("damage"))
for name, info in S.ITEM_CATALOG.items():
    if S.item_kind(info) != S.ITEM_THROW:
        # Отсутствие дальности у ненаводимого — не пропуск, а признак: зелье пьют, а не
        # бросают, и разрешить ему цель значило бы спросить её у игрока.
        check(f"«{name}» цель не спрашивает", S.item_range(info) == 0, S.item_range(info))
check("стартовый набор весь из каталога",
      all(S.item_info(name) for name in S.STARTER_ITEMS), S.STARTER_ITEMS)
# Незнакомое название принимается как вещь без поведения: хост вправе выдать сюжетный
# предмет, и терять его из-за отсутствия записи хуже, чем принять «показать и передать».
check("вещь вне каталога деградирует в инструмент, а не отвергается",
      S.item_kind(S.item_info("родовой меч")) == S.ITEM_TOOL
      and S.item_template("родовой меч")
      == {"name": "родовой меч", "uses": None, "damaged": False})

print("\n=== B. два хранилища слились в одно, и старый сейв это переживает")
check("поля gear в схеме карточки больше нет",
      "gear" not in S.PLAYER_DEFAULTS, list(S.PLAYER_DEFAULTS))
# Сейв ДО темы предметов: ни inventory, ни gear. Миграция по ОТСУТСТВИЮ ключа — после
# дефолтов пустой список неотличим от «всё потрачено», и набор дарился бы каждую загрузку.
fresh = S.normalize({"players": {"Аня": {"description": "гном", "hp": 7, "max_hp": 10}}})
check("сейв без обоих полей получает стартовый набор",
      names_of(fresh["players"]["Аня"]) == list(S.STARTER_ITEMS),
      fresh["players"]["Аня"]["inventory"])
# Сейв этапа 12: сумка строками ПЛЮС снаряжение записями. Оба переезжают в одно поле.
both = S.normalize({"players": {"Аня": {
    "inventory": ["факел"],
    "gear": [{"name": "верёвка", "kind": "tool", "uses": None},
             {"name": "зелье лечения", "kind": "heal", "uses": 3}]}}})
bag = both["players"]["Аня"]["inventory"]
check("оба хранилища слиты в одно, порядок сохранён",
      names_of(bag) == ["факел", "верёвка", "зелье лечения"], names_of(bag))
check("заряды снаряжения перенесены, а не обнулены", bag[2]["uses"] == 3, bag)
check("поле gear из сейва исчезло", "gear" not in both["players"]["Аня"],
      list(both["players"]["Аня"]))
check("лишний ключ kind из записи снаряжения отброшен",
      # Ключи записи сумки пополнились damaged (этап 25, шаг 3): «снято с тела» — свойство
      # экземпляра, и оно законно живёт здесь. Проверка по-прежнему ЗАКРЫТАЯ: лишний kind
      # из старого сейва должен отвалиться, а новый ключ добавляться осознанно.
      all(set(item) == {"name", "uses", "damaged"} for item in bag), bag)
# Только gear (сейв, где сумкой не пользовались): набор НЕ дарится, ключ есть.
only_gear = S.normalize({"players": {"Аня": {"gear": [{"name": "верёвка", "uses": None}]}}})
check("сейв с одним gear получает его содержимое, а не стартовый набор",
      names_of(only_gear["players"]["Аня"]) == ["верёвка"],
      only_gear["players"]["Аня"]["inventory"])
# Одна и та же вещь в двух хранилищах — это одна вещь: заряды складываются.
merged = S.normalize({"players": {"Аня": {
    "inventory": ["зелье лечения"],
    "gear": [{"name": "зелье лечения", "uses": 2}]}}})
check("одна вещь из двух хранилищ склеилась в один слот",
      merged["players"]["Аня"]["inventory"]
      == [{"name": "зелье лечения", "uses": 3, "damaged": False}],
      merged["players"]["Аня"]["inventory"])
again = S.normalize(json.loads(json.dumps(merged)))
check("повторная загрузка ничего не дарит и не удваивает",
      again["players"]["Аня"]["inventory"]
      == [{"name": "зелье лечения", "uses": 3, "damaged": False}],
      again["players"]["Аня"]["inventory"])
spent = S.normalize({"players": {"Аня": {"inventory": []}}})
check("пустая сумка — это «всё потрачено», а не «сейв старый»",
      spent["players"]["Аня"]["inventory"] == [], spent["players"]["Аня"]["inventory"])
# Битые данные: строка вместо списка сложилась бы ПОСИМВОЛЬНО и дала бы двадцать
# однобуквенных предметов, поэтому оба поля берутся явной проверкой типа.
junk = S.normalize({"players": {"Аня": {"inventory": "строка", "gear": "тоже строка"}}})
check("строка вместо списков не рассыпается по буквам",
      junk["players"]["Аня"]["inventory"] == [], junk["players"]["Аня"]["inventory"])
over = S.normalize({"players": {"Аня": {
    "inventory": [f"вещь {i}" for i in range(15)],
    "gear": [{"name": f"снаряга {i}", "uses": 1} for i in range(15)]}}})
check("переезд не превышает предел слотов",
      len(over["players"]["Аня"]["inventory"]) == S.INVENTORY_LIMIT,
      len(over["players"]["Аня"]["inventory"]))
check("и не вытесняет старое молча: первый предмет на месте",
      names_of(over["players"]["Аня"])[0] == "вещь 0",
      names_of(over["players"]["Аня"])[:2])

print("\n=== C. видимость: рассказчик знает названия вещей без механики, и только их")
# Признак выведен ПО ВИДУ, а не списком имён (решение пользователя: «вынести часть
# предметов которые будут важны для некоторых событий и показывать исключительно их
# название»). Видно ровно то, за что код ничего не считает: tool без зарядов. Проверяется
# именно ПРАВИЛО по всему каталогу, а не перечень — иначе новая запись каталога однажды
# уехала бы модели молча.
for name, info in S.ITEM_CATALOG.items():
    expected = S.item_kind(info) == S.ITEM_TOOL and S.item_uses_default(info) is None
    check(f"«{name}»: видимость совпадает с отсутствием механики",
          S.item_visible(name) is expected,
          (S.item_kind(info), S.item_uses_default(info), S.item_visible(name)))
check("верёвка и отмычки видны: за них код не считает НИЧЕГО",
      S.item_visible("верёвка") and S.item_visible("воровские инструменты"))
check("зелье, факел и склянки скрыты: у каждого свой расход или эффект",
      not any(S.item_visible(name) for name in
              ("зелье лечения", "факел", "алхимический огонь", "святая вода",
               "противоядие", "фляга масла")))
# Расходуемый инструмент (фляга масла) — самый тонкий случай: вид tool, но заряд есть,
# и проза «разлил масло» разошлась бы с сумкой, где заряд остался.
check("расходуемый инструмент скрыт, хотя он тоже tool",
      S.item_kind(S.item_info("фляга масла")) == S.ITEM_TOOL
      and not S.item_visible("фляга масла"))
check("вещь вне каталога видна: хост выдаёт её ради сюжета",
      S.item_visible("родовой меч") and S.item_visible("ржавый ключ"))
check("пустое название не видно и не роняет",
      not S.item_visible("") and not S.item_visible(None) and not S.item_visible("   "))
check("падеж и Ё узнаются: видимость — свойство вещи, а не написания",
      S.item_visible("верёвкой") and S.item_visible("веревка"))

bag = items("зелье лечения", "святая вода", "верёвка", "воровские инструменты", "факел")
check("из смешанной сумки видна только безмеханическая часть",
      S.visible_items(bag) == ["верёвка", "воровские инструменты"], S.visible_items(bag))
check("строкой то же самое, без зарядов и описаний",
      S.visible_line(bag) == "верёвка, воровские инструменты", S.visible_line(bag))
check("visible_line принимает и карточку игрока",
      S.visible_line({"inventory": bag}) == "верёвка, воровские инструменты")
check("сумка из одних расходников не даёт НИЧЕГО",
      S.visible_items(items("зелье лечения", "факел")) == [])
check("мусор вместо сумки не роняет",
      S.visible_items(None) == [] and S.visible_line("строка") == "")
# Предел нужен, потому что карточки лежат в НЕСЖИМАЕМОМ низу промпта: без него полная
# сумка четверых игроков росла бы в бюджете без потолка.
many = items(*[f"вещь {i}" for i in range(S.INVENTORY_LIMIT)])
check("видимых не больше предела",
      len(S.visible_items(many)) == S.VISIBLE_ITEMS_MAX, len(S.visible_items(many)))
check("обрезаются последние: старые вещи вероятнее уже в сцене",
      S.visible_items(many)[0] == "вещь 0", S.visible_items(many)[:2])

print("\n=== C2. приватность: каталог и поведение предметов в промпт не уходят")
loaded = {"Аня": dict(S.new_player(), description="гном-плут",
                      inventory=items("зелье лечения", "святая вода", "верёвка"))}
card = P.players_block(loaded)
check("скрытые предметы в карточку не попали",
      "зелье" not in card and "святая вода" not in card, card)
check("видимый — попал, под своей меткой", "на виду: верёвка" in card, card)
check("метка НЕ называется «при себе»: список неполный, и слово должно отличаться",
      "при себе" not in card, card)
check("ни зарядов, ни описаний рядом с ним",
      "×" not in card and "крюк" not in card, card)
check("а сама карточка на месте", "гном-плут" in card, card)
# Каталог модель не видит: ни описаний, ни цен, ни списка названий в инструкциях. Иначе
# она стала бы предлагать вещи, которых у персонажа нет, и «отказ по инвентарю» вернулся
# бы в игру. Названия видимых вещей приходят ТОЛЬКО из карточки конкретного игрока.
whole = P.ROLE + P.FORMAT + P.FORMAT_NO_GOODS
for name, info in S.ITEM_CATALOG.items():
    check(f"описание «{name}» не уехало в инструкции", info["description"] not in whole)
check("цен в инструкциях нет",
      not any(f"{info['price']} зол" in whole for info in S.ITEM_CATALOG.values()))
# «верёвка» в ROLE стоит НАМЕРЕННО — как пример правила «есть верёвка, спуск возможен».
# Это инструкция, а не данные, и проверяется здесь, чтобы разница была зафиксирована.
check("верёвка в ROLE — это пример правила, а не список вещей игрока",
      "есть верёвка" in P.ROLE and "на виду" in P.ROLE)
state_with_bags = dict(S.default_state(), players={
    name: dict(S.new_player(), inventory=items(*S.ITEM_CATALOG))
    for name in ("Аня", "Борис")})
text, _overflow = P.build(state_with_bags, {"Аня": "иду вперёд"}, {"Аня": 12})
for name, info in S.ITEM_CATALOG.items():
    check(f"описание «{name}» в собранный промпт не попало", info["description"] not in text)
    if not S.item_visible(name):
        check(f"скрытый «{name}» в промпт не попал", name not in text)
cards_full = P.estimate_tokens(P.players_block(state_with_bags["players"]))
# Ровно та часть полного каталога, которая ВИДНА, и в том же порядке. Раньше здесь стояли
# две вещи списком («верёвка, воровские инструменты»), и проверка сломалась, когда каталог
# вырос вместе с торговцами: видимых записей стало больше двух. Список поэтому считается
# из самого каталога — так проверяется ПРАВИЛО «цена карточки = цена видимой части»,
# а не совпадение с конкретным набором вещей.
visible_of_catalog = S.visible_items(items(*S.ITEM_CATALOG))
cards_visible_only = P.estimate_tokens(P.players_block({
    name: dict(S.new_player(), inventory=items(*visible_of_catalog))
    for name in ("Аня", "Борис")}))
cards_empty = P.estimate_tokens(P.players_block(
    {name: dict(S.new_player()) for name in ("Аня", "Борис")}))
# Цена карточки зависит от числа ВИДИМЫХ вещей, а не от размера сумки: полный каталог
# стоит ровно столько же, сколько его видимая часть, взятая отдельной сумкой.
check("цена карточки не зависит от размера сумки, только от видимой части",
      cards_full == cards_visible_only,
      (cards_full, cards_visible_only, cards_empty, visible_of_catalog))
check("а скрытая часть не стоит ничего",
      P.estimate_tokens(P.players_block({
          name: dict(S.new_player(), inventory=items("зелье лечения", "факел",
                                                     "святая вода", "противоядие"))
          for name in ("Аня", "Борис")})) == cards_empty)
check("prompt своего рендера сумки не держит вовсе",
      not hasattr(P, "inventory_line") and not hasattr(P, "gear_line"))

print("\n=== D. копии констант в клиенте не разъехались с сервером")
# Клиенту запрещено импортировать dnd (инвариант 2), поэтому пределы и подписи он
# держит копиями. Копия, которая разошлась, врёт игроку: «занято 3 из 20» при другом
# пределе или пункт меню без подписи у нового вида предмета. Читаем ИСХОДНИК через ast,
# а не импортом: тянуть tkinter в офлайн-набор незачем.
with open(os.path.join(ROOT, "ui", "client.py"), encoding="utf-8") as handle:
    client_tree = ast.parse(handle.read(), filename="client.py")
client_consts = {}
for node in client_tree.body:
    if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
        try:
            client_consts[node.targets[0].id] = ast.literal_eval(node.value)
        except (ValueError, TypeError, SyntaxError):
            continue
check("клиент знает тот же предел слотов",
      client_consts.get("INVENTORY_SLOTS") == S.INVENTORY_LIMIT,
      (client_consts.get("INVENTORY_SLOTS"), S.INVENTORY_LIMIT))
check("клиент и сервер на одном протоколе",
      client_consts.get("CLIENT_PROTO") == PROTO_VERSION,
      (client_consts.get("CLIENT_PROTO"), PROTO_VERSION))
actions = client_consts.get("ITEM_ACTIONS") or {}
check("у каждого вида предмета есть подпись пункта меню",
      set(S.ITEM_KINDS) <= set(actions), (sorted(actions), S.ITEM_KINDS))
check("подписи разные там, где разные поступки",
      actions.get(S.ITEM_HEAL) != actions.get(S.ITEM_THROW), actions)
check("сумки нет в порядке полей карточки у клиента",
      "inventory" not in dict(client_consts.get("SHEET_ORDER") or ()),
      client_consts.get("SHEET_ORDER"))

def server(**bags):
    """Сервер с игроками и их сумками. Ни одного сетевого запроса."""
    srv = GameServer("тест")
    srv.state = S.default_state()
    writers = {}
    for name, bag in bags.items():
        writer = W()
        srv.clients[writer] = name
        srv.state["players"][name] = dict(S.new_player(), hp=20, max_hp=20,
                                          inventory=items(*bag))
        writers[name] = writer
    return srv, writers


def arena(srv, **units):
    """Готовое поле 15×15 с игроками из состояния и врагами из бестиария."""
    battle = S.default_battle()
    battle.update({"active": True, "ready": True, "width": 15, "height": 15})
    battle["units"] = {}
    for index, name in enumerate(srv.state["players"]):
        battle["units"][name] = {"pos": [3, 6 + index], "speed": 6, "is_player": True}
    for name, pos in units.items():
        stats = S.enemy_stats(name)
        battle["units"][name] = dict(stats, pos=list(pos), speed=6, is_player=False,
                                     max_hp=stats["hp"])
    srv.state["battle"] = battle
    srv.battle_had_foes = True
    return battle


async def scenario():
    print("\n=== E. приватность по проводу: своя сумка адресату, чужой нет")
    srv, w = server(Аня=("факел", "зелье лечения"), Борис=("топор",))
    mine = srv.state_for("Аня")
    check("своя сумка приезжает отдельным полем разложенной",
          [entry["name"] for entry in mine["inventory"]] == ["факел", "зелье лечения"],
          mine["inventory"])
    check("в записи есть всё для отрисовки и ничего лишнего",
          # damaged и size_text добавлены протоколом 23: пометка «[повреждено]» и фраза
          # про мерку. Оба — ГОТОВЫЕ данные от сервера: клиент не считает по ним ни цену,
          # ни право надеть, он их печатает.
          all(set(entry) == {"name", "uses", "kind", "description", "target", "range",
                             "throwable", "slot", "equipped", "damage_text", "ac_text",
                             "damaged", "size_text"}
              for entry in mine["inventory"]),
          mine["inventory"][0])
    check("сумка вырезана из ВСЕХ публичных карточек, включая свою",
          all(card["inventory"] == [] for card in mine["players"].values()),
          {name: card["inventory"] for name, card in mine["players"].items()})
    others = srv.state_for("Борис")
    check("чужого содержимого соседу не приходит вовсе",
          [entry["name"] for entry in others["inventory"]] == ["топор"]
          and others["players"]["Аня"]["inventory"] == [],
          (others["inventory"], others["players"]["Аня"]["inventory"]))
    # Ключ остаётся пустым списком, а не удаляется: клиент рисует карточку по схеме,
    # и отсутствие поля ему пришлось бы разбирать особым случаем.
    check("ключ inventory в карточке остаётся, просто пустой",
          all("inventory" in card for card in mine["players"].values()))
    nobody = srv.state_for("Мурзилка")
    check("незнакомому имени приходит пустая сумка, а не падение",
          nobody["inventory"] == [], nobody["inventory"])

    print("\n=== F. использование тратит действие, но только в бою")
    srv, w = server(Аня=("зелье лечения", "факел"))
    anya = srv.state["players"]["Аня"]
    S.apply_hp(anya, -10)
    arena(srv, Гоблин=[9, 9])
    saved_rng, S.random = S.random, Fixed(4)
    try:
        await srv.use_item(w["Аня"], "Аня", "зелье")
    finally:
        S.random = saved_rng
    check("зелье применено и объявлено", "восстанавливает" in w["Аня"].texts(),
          w["Аня"].texts())
    check("действие раунда потрачено именно предметом",
          "зелье лечения" in (srv.acted_this_round.get("Аня") or ""),
          srv.acted_this_round)
    check("остаток зарядов назван словами", "осталось зарядов" in w["Аня"].texts()
          or "израсходовал" in w["Аня"].texts(), w["Аня"].texts())
    w["Аня"].sent.clear()
    await srv.use_item(w["Аня"], "Аня", "факел")
    check("второй предмет в бою отбит по ДЕЙСТВИЮ, а не по предметам",
          "Действия на этот раунд уже потрачены" in w["Аня"].texts(), w["Аня"].texts())
    check("и факел цел", "факел" in names_of(anya), anya["inventory"])
    # Вне боя предела нет вовсе (решение пользователя «снять ограничение»): раунд мирной
    # сцены — единица рассказа произвольной длины, и мерить разговор шестью секундами
    # схватки значило бы запрещать второй глоток за полчаса пути.
    srv.state["battle"] = S.default_battle()
    srv.acted_this_round.clear()
    w["Аня"].sent.clear()
    await srv.use_item(w["Аня"], "Аня", "факел")
    check("вне боя предмет применяется свободно", not w["Аня"].of("error"),
          w["Аня"].texts())
    check("и действие вне боя не тратится", not srv.acted_this_round,
          srv.acted_this_round)
    check("состояние от факела навешено со сроком",
          any(entry["text"] == "горящий факел" for entry in anya["conditions"]),
          anya["conditions"])
    check("рассказчику уехал готовый факт с описанием предмета",
          any("Просмол" in text for text in srv.state["mechanics"]),
          srv.state["mechanics"])

    print("\n=== G. метательное: тот же аппарат, что удар и заклинание")
    srv, w = server(Аня=("алхимический огонь", "святая вода"))
    anya = srv.state["players"]["Аня"]
    writer = w["Аня"]

    def battle_reset(**units):
        anya["inventory"] = items("алхимический огонь", "святая вода")
        srv.acted_this_round.clear()
        srv.state["mechanics"] = []
        srv.state["battle_log"] = []
        writer.sent.clear()
        return arena(srv, **units)

    battle_reset(Гоблин=[4, 6])
    srv.state["battle"] = S.default_battle()
    await srv.use_item(writer, "Аня", "алхимический огонь Гоблин")
    check("вне боя бросать некуда: цель нужна на карте",
          "бросают в бою" in writer.texts(), writer.texts())

    battle_reset(Гоблин=[4, 6])
    await srv.use_item(writer, "Аня", "алхимический огонь")
    check("без цели показан формат и список врагов на поле",
          "Кого целим" in writer.texts() and "Гоблин" in writer.texts(), writer.texts())
    check("склянка при этом цела и действие не тронуто",
          "алхимический огонь" in names_of(anya) and not srv.acted_this_round,
          (names_of(anya), srv.acted_this_round))

    battle_reset(Гоблин=[12, 6])
    await srv.use_item(writer, "Аня", "алхимический огонь Гоблин")
    check("далёкая цель отклонена словами про дальность броска",
          "далеко" in writer.texts() and str(S.ITEM_THROW_REACH) in writer.texts(),
          writer.texts())
    check("за отказ по дальности заряд не берётся",
          "алхимический огонь" in names_of(anya), names_of(anya))
    # Стена рубит бросок тем же has_line_of_sight, которым рубит удар и заклинание.
    battle_reset(Гоблин=[5, 6])
    srv.state["battle"]["walls"] = [[4, 6]]
    await srv.use_item(writer, "Аня", "алхимический огонь Гоблин")
    check("стена рубит бросок насмерть", "стена" in writer.texts(), writer.texts())
    check("и тоже бесплатно",
          "алхимический огонь" in names_of(anya) and not srv.acted_this_round,
          (names_of(anya), srv.acted_this_round))

    # Попадание: урон доходит до фигурки, а не описывается словами.
    field = battle_reset(Гоблин=[4, 6])
    goblin = field["units"]["Гоблин"]
    # Натуральная 20 удваивает кубики; цель должна пережить удар, поскольку этот
    # сценарий проверяет изменение HP, а завершение боя покрыто ниже отдельно.
    goblin["hp"] = goblin["max_hp"] = 100
    was = goblin["hp"]
    saved_r, saved_s = R.random, S.random
    R.random, S.random = Fixed(20), Fixed(4)
    try:
        await srv.use_item(writer, "Аня", "алхимический огонь Гоблин")
    finally:
        R.random, S.random = saved_r, saved_s
    check("здоровье врага реально уменьшилось",
          field["units"]["Гоблин"]["hp"] < was, (was, field["units"]["Гоблин"]["hp"]))
    check("игрокам показаны кубики и итог",
          "урона" in writer.texts() and "кубики" in writer.texts(), writer.texts())
    check("склянка израсходована", "алхимический огонь" not in names_of(anya),
          names_of(anya))
    check("действие потрачено броском",
          "бросил" in (srv.acted_this_round.get("Аня") or ""), srv.acted_this_round)
    facts = " | ".join(srv.state.get("mechanics") or [])
    check("факт с числом и видом урона ушёл рассказчику ДО прозы",
          "огненный" in facts and "Гоблин" in facts, facts)
    check("бросок записан в журнал боя",
          any("алхимический огонь в Гоблин" in line
              for entry in (srv.state.get("battle_log") or [])
              for line in entry["lines"]), srv.state.get("battle_log"))

    # Святая вода по живому: 5e бьёт только нежить, и склянку за незнание бестиария
    # отбирать нельзя — игрок его не видит.
    battle_reset(Гоблин=[4, 6])
    await srv.use_item(writer, "Аня", "святая вода Гоблин")
    check("по живому святая вода отказывает, а не наносит урон",
          "не нежить" in writer.texts(), writer.texts())
    check("склянка осталась при игроке, и действие тоже",
          "святая вода" in names_of(anya) and not srv.acted_this_round,
          (names_of(anya), srv.acted_this_round))
    field = battle_reset(Скелет=[4, 6])
    check("признак нежити переехал в юнит при постройке поля",
          S.unit_undead(field["units"]["Скелет"], "Скелет"), field["units"]["Скелет"])
    # Проверяем именно урон святой воды, а не завершение боя: случайный стартовый запас
    # скелета иногда был ниже критического урона, и apply_unit_hp законно снимал последнюю
    # фигурку с поля до следующей проверки.
    field["units"]["Скелет"]["hp"] = 100
    field["units"]["Скелет"]["max_hp"] = 100
    was = field["units"]["Скелет"]["hp"]
    saved_r, saved_s = R.random, S.random
    R.random, S.random = Fixed(20), Fixed(4)
    try:
        await srv.use_item(writer, "Аня", "святая вода Скелет")
    finally:
        R.random, S.random = saved_r, saved_s
    check("по нежити святая вода бьёт",
          field["units"]["Скелет"]["hp"] < was,
          (was, field["units"]["Скелет"]["hp"]))
    check("и вид урона свой, излучающий",
          "излучающий" in " | ".join(srv.state.get("mechanics") or []),
          srv.state.get("mechanics"))

    # Последний враг, павший от склянки, кончает бой — тем же путём, что от удара.
    field = battle_reset(Крыса=[4, 6])
    saved_r, saved_s = R.random, S.random
    R.random, S.random = Fixed(20), Fixed(4)
    try:
        await srv.use_item(writer, "Аня", "алхимический огонь Крыса")
    finally:
        R.random, S.random = saved_r, saved_s
    check("убитая склянкой крыса снята с поля", "Крыса" not in field["units"],
          list(field["units"]))
    check("бой закончился по факту, а не по метке рассказчика",
          not srv.state["battle"]["active"] and "бой окончен" in writer.texts(),
          (srv.state["battle"]["active"], writer.texts()))

    print("\n=== H. передача: бесплатное взаимодействие, но одно за ход")
    srv, w = server(Аня=("факел", "зелье лечения", "зелье лечения"), Борис=())
    anya, boris = srv.state["players"]["Аня"], srv.state["players"]["Борис"]
    await srv.pass_item(w["Аня"], "Аня", "Борис факелом")
    check("падеж в названии понят", "факел" not in names_of(anya), names_of(anya))
    check("предмет лёг получателю", names_of(boris) == ["факел"], names_of(boris))
    passes = [m for m in w["Борис"].of("items") if m.get("source") == "pass"]
    check("передача объявлена типом items с обоими участниками",
          passes and "Аня передал Борис: факел" in passes[-1]["message"],
          w["Борис"].of("items"))
    check("действие раунда передачей НЕ тратится: она бесплатна",
          not srv.acted_this_round, srv.acted_this_round)
    check("рассказчику ушёл факт передачи без описания предмета",
          any("передал" in text for text in srv.state["mechanics"])
          and not any("Просмол" in text for text in srv.state["mechanics"]),
          srv.state["mechanics"])
    w["Аня"].sent.clear()
    await srv.pass_item(w["Аня"], "Аня", "Борис зелье лечения")
    check("вторая передача за раунд отбита с указанием первой",
          "уже передавал" in w["Аня"].texts() and "факел" in w["Аня"].texts(),
          w["Аня"].texts())
    check("и зелье осталось при владельце",
          names_of(anya) == ["зелье лечения"], names_of(anya))
    # Заряды: передаётся ОДИН, а не весь слот. Отдать одно зелье из трёх — это отдать
    # одно зелье.
    srv.passed_this_round.clear()
    await srv.pass_item(w["Аня"], "Аня", "Борис зелье лечения")
    check("передан один заряд, а не весь слот",
          anya["inventory"][0]["uses"] == 1
          and next(i for i in boris["inventory"]
                   if i["name"] == "зелье лечения")["uses"] == 1,
          (anya["inventory"], boris["inventory"]))
    srv.passed_this_round.clear()
    w["Аня"].sent.clear()
    await srv.pass_item(w["Аня"], "Аня", "Аня зелье")
    check("себе передавать нечего", "Себе передавать нечего" in w["Аня"].texts(),
          w["Аня"].texts())
    w["Аня"].sent.clear()
    await srv.pass_item(w["Аня"], "Аня", "Мурзилка зелье")
    check("неизвестному игроку отказ с перечислением своих",
          "нет в списке" in w["Аня"].texts() and "Борис" in w["Аня"].texts(),
          w["Аня"].texts())
    w["Аня"].sent.clear()
    await srv.pass_item(w["Аня"], "Аня", "Борис")
    check("без предмета показан формат и своя сумка",
          "Формат: /pass" in w["Аня"].texts(), w["Аня"].texts())
    # Лежащему вещь в руку не вложить: он её не возьмёт и не применит. То же правило,
    # по которому /use запрещён без сознания.
    S.apply_hp(boris, -boris["max_hp"], trusted=True)
    w["Аня"].sent.clear()
    before = list(names_of(anya))
    await srv.pass_item(w["Аня"], "Аня", "Борис зелье")
    check("лежащему передать нельзя", "принять предмет не может" in w["Аня"].texts(),
          w["Аня"].texts())
    check("и предмет остался у дающего", names_of(anya) == before, names_of(anya))
    # Полная сумка получателя: предмет НЕ должен исчезнуть из игры, поэтому снятие
    # проверяется после успешной выдачи, а не до.
    S.apply_hp(boris, boris["max_hp"], trusted=True)
    boris["inventory"] = items(*[f"вещь {i}" for i in range(S.INVENTORY_LIMIT)])
    srv.passed_this_round.clear()
    w["Аня"].sent.clear()
    before = list(names_of(anya))
    await srv.pass_item(w["Аня"], "Аня", "Борис зелье")
    check("в полную сумку передача отбита", "сумка полна" in w["Аня"].texts(),
          w["Аня"].texts())
    check("предмет не исчез из игры: он у дающего",
          names_of(anya) == before, names_of(anya))
    check("и предел получателя не превышен",
          len(boris["inventory"]) == S.INVENTORY_LIMIT, len(boris["inventory"]))
    check("неудачная передача не съела право на ход",
          "Аня" not in srv.passed_this_round, srv.passed_this_round)
    # Признак passed уезжает клиенту: он гасит пункт «Передать» до следующего раунда.
    srv.passed_this_round["Аня"] = "факел"
    check("клиент узнаёт о трате взаимодействия полем passed",
          srv.state_for("Аня")["passed"] == "факел",
          srv.state_for("Аня")["passed"])
    check("а соседу это поле про него самого, а не про чужой ход",
          srv.state_for("Борис")["passed"] == "", srv.state_for("Борис")["passed"])


asyncio.run(scenario())

print("\n=== I. структурные инварианты одного хранилища")
# Второго пути в сумку нет: и заряды, и пределы живут в apply_items. Проверяются
# ИСХОДНИКИ через ast, потому что поведение здесь молчит до первой полной сумки.
# Область — ВЕСЬ пакет через реестр tests/_sources.py: до этапа 36 здесь стоял кортеж
# четырёх имён файлов, и переезд каталога в dnd/content/items.py такую проверку не
# уронил бы, а ослепил.
# Слово gear должно остаться ТОЛЬКО в комментариях миграции и истории. Живого кода,
# читающего второе хранилище, быть не может: иначе оно вернётся через чёрный ход.
alive_gear = []
for module, tree in SRC.trees():
    source = SRC.source(module)
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and node.value == "gear":
            # Единственное законное упоминание — снос поля при миграции (pop/get в
            # normalize). Остальное значило бы, что второе хранилище живо.
            line = source.splitlines()[node.lineno - 1]
            if "pop(" in line or "player.get(" in line or '"gear" not in' in line \
                    or '"gear" in' in line:
                continue
            alive_gear.append(f"{module}:{node.lineno}")
check("живого кода про поле gear не осталось", alive_gear == [], alive_gear)
check("миграция gear при этом НА МЕСТЕ: старый сейв ещё существует",
      SRC.count('player.pop("gear", None)') == 1,
      SRC.count('player.pop("gear", None)'))
# Заряды тратит только spend_item: две копии «уменьшить и, если ноль, удалить» однажды
# разошлись бы, и склянка стала бы бесконечной.
uses_writers = []
for module, tree in SRC.trees():
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if node.name in ("clean_inventory", "apply_items", "spend_item", "item_template",
                         "item_uses_default", "normalize"):
            continue
        for inner in ast.walk(node):
            targets = list(inner.targets) if isinstance(inner, ast.Assign) else (
                [inner.target] if isinstance(inner, (ast.AugAssign, ast.AnnAssign)) else [])
            for target in targets:
                if isinstance(target, ast.Subscript) \
                        and isinstance(target.slice, ast.Constant) \
                        and target.slice.value == "uses":
                    uses_writers.append(f"{module}:{inner.lineno} в {node.name}")
check("заряды правит только spend_item и чистка", uses_writers == [], uses_writers)
probe = ast.parse("def foo(i):\n    i['uses'] -= 1\n")
check("сама проверка работоспособна",
      any(isinstance(n, ast.AugAssign) and isinstance(n.target, ast.Subscript)
          and n.target.slice.value == "uses" for n in ast.walk(probe)))
# Клиент не импортирует dnd — инвариант 2. Каталог, дальность и правила знает сервер,
# и копия каталога в клиенте означала бы вторую реализацию правил.
imports = []
for node in ast.walk(client_tree):
    if isinstance(node, ast.Import):
        imports += [alias.name for alias in node.names]
    elif isinstance(node, ast.ImportFrom):
        imports.append(node.module or "")
check("клиент по-прежнему не импортирует dnd",
      not any(name.startswith("dnd") for name in imports), imports)
client_source = open(os.path.join(ROOT, "ui", "client.py"), encoding="utf-8").read()
# Копия каталога в клиенте означала бы вторую реализацию правил. Ищем СТРОКОВЫЕ
# ЛИТЕРАЛЫ через ast, а не подстроки: слово «факел» в комментарии-примере — это текст
# для человека, а вот 'факел' в коде означал бы, что клиент про предмет что-то знает.
client_literals = {node.value for node in ast.walk(client_tree)
                   if isinstance(node, ast.Constant) and isinstance(node.value, str)}
check("копии каталога предметов в клиенте нет",
      not (client_literals & set(S.ITEM_CATALOG)),
      sorted(client_literals & set(S.ITEM_CATALOG)))

print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("этап 22 (сервер): одно приватное хранилище, наводимые предметы и передача в порядке")
