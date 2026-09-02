"""Этап 25, шаг 3: мерка доспеха, трофеи и ремесло лавки.

Что здесь проверяется и почему именно это.

ШАГ 1 — МЕРКА СТАЛА ПОЛЕМ, А НЕ ТЕКСТОМ. Задача 3 из «Правдоподобия добычи» была
заблокирована данными: размер игрока негде было взять — раса лежала в `description`
свободным текстом («гном-плут»), и разбирать её строкой значило заводить эвристику
по тексту, из-за которой у модели отобрали блок ДЕЙСТВИЯ. Теперь размер — поле `size`
и команда `/size`, а книжное правило 5e («доспех делают под размер существа») проверяется
в ЕДИНСТВЕННОМ пути надевания.

ШАГ 2 — ТРОФЕЙ ДЕШЕВЛЕ ПОКУПНОГО. Решение пользователя. До шага снятый с тела доспех
продавался как новый, и бой на пятерых гоблинов приносил больше, чем работа. Признак
`damaged` живёт у ЭКЗЕМПЛЯРА записи сумки, а не у названия: купленный меч и трофейный
меч зовутся одинаково, а стоят по-разному. На КД и урон признак не влияет вовсе —
ослаблять числа значило бы выдумывать правило, которого в 5e нет.

ШАГ 3 — ЦЕННОСТЬ КАК ОТДЕЛЬНЫЙ ВИД. Шкура тролля ничего не делает и стоит денег.
Отдельный вид, а не `tool` с ценой, по двум причинам: `tool` без зарядов ВИДЕН
рассказчику (`item_visible`), а груз в мешке возможностей в сцене не открывает; и
«применить» у ценности обязано отказывать словами, а не молча объявлять использование.

ШАГ 4 — РЕМЕСЛО ЛАВКИ ОДНИМ СЛОВОМ. Тот же приём, что тиры врагов, роли и третье слово:
слово от человека, смысл в коде. Причина замерена — модель заводит в прозе «лавку старого
интенданта» посреди сцены (MEASUREMENTS, «Торговцы: перекос и выдуманные лавки»), и хост
не станет перечислять пятнадцать позиций руками.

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
TMP = tempfile.mkdtemp(prefix="dnd_stage25c_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import prompt as P, state as S  # noqa: E402
from dnd.server import COMMAND_META, GameServer, HELP_TEXT, PROTO_VERSION  # noqa: E402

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


def hero(*bag, size="", **fields):
    """Игрок с сумкой. Сумка наполняется ЕДИНСТВЕННЫМ путём (apply_items)."""
    card = dict(S.new_player(), hp=20, max_hp=20)
    card["stats"] = {"СИЛ": 16, "ЛОВ": 14, "ТЕЛ": 12, "ИНТ": 10, "МДР": 10, "ХАР": 10}
    card["inventory"], _ = S.apply_items([], [{"add": True, "item": name} for name in bag])
    if size:
        S.set_size(card, size)
    card.update(fields)
    return card


def bag_of(player):
    return [item["name"] for item in S.clean_inventory(player.get("inventory"))]


def entry_of(player, name):
    return next((item for item in S.clean_inventory(player.get("inventory"))
                 if S.item_key(item["name"]) == S.item_key(name)), None)


def server(*names, place="Эль, рыночная площадь"):
    """Сервер с игроками в заданном месте. Ни одного сетевого запроса."""
    srv = GameServer("тест")
    srv.state = S.default_state()
    srv.state["place"] = place
    srv.state["host"] = names[0] if names else ""
    writers = {}
    for name in names:
        writer = W()
        srv.clients[writer] = name
        srv.state["players"][name] = hero()
        writers[name] = writer
    return srv, writers


def field(*enemies):
    """Поле 15×15 с врагами: (имя, пометка в скобках). Строится ИГРОВЫМ путём."""
    battle = S.default_battle()
    battle.update({"active": True, "width": 15, "height": 15})
    S.apply_map_block(battle, {"enemies": [
        {"name": name, "pos": [7 + index, 8], "traits": traits}
        for index, (name, traits) in enumerate(enemies)]}, allow_resize=False)
    battle["ready"] = True
    return battle


print("=== A. размер: три значения, слова расы, безопасное умолчание")
check("значений три, и они перечислены одним кортежем",
      S.SIZES == (S.SIZE_SMALL, S.SIZE_MEDIUM, S.SIZE_LARGE), S.SIZES)
# Три, а не книжные шесть: механика одна (подходит доспех или нет), и tiny/huge/gargantuan
# ничего к ней не добавляют, пока нет правил захвата и укрытия.
check("умолчание — человеческая мерка: так игра вела себя до этапа",
      S.DEFAULT_SIZE == S.SIZE_MEDIUM, S.DEFAULT_SIZE)
# Слова расы в таблице синонимов — это НЕ разбор описания: игрок вводит их сам в ответ
# на прямой вопрос, и хранится всё равно «маленький».
for word, expect in (("гном", S.SIZE_SMALL), ("полурослик", S.SIZE_SMALL),
                     ("великан", S.SIZE_LARGE), ("огр", S.SIZE_LARGE),
                     ("человек", S.SIZE_MEDIUM), ("эльф", S.SIZE_MEDIUM),
                     ("КРУПНЫЙ", S.SIZE_LARGE)):
    check(f"слово «{word}» → {expect}", S.clean_size(word) == expect, S.clean_size(word))
check("незнакомое слово даёт средний размер, а не отказ",
      S.clean_size("тифлинг-бард") == S.DEFAULT_SIZE, S.clean_size("тифлинг-бард"))
check("пустое и мусорное — тоже средний",
      S.clean_size("") == S.DEFAULT_SIZE and S.clean_size(None) == S.DEFAULT_SIZE
      and S.clean_size(42) == S.DEFAULT_SIZE)
check("player_size отвечает по карточке, и мусор его не роняет",
      S.player_size({"size": "гном"}) == S.SIZE_SMALL
      and S.player_size({}) == S.DEFAULT_SIZE and S.player_size(None) == S.DEFAULT_SIZE)

print("\n=== B. мерка вещи: пустая у всех, кроме доспехов не по фигуре")
# Пустота, а не «средний», намеренно: верёвка и зелье никому не «по размеру», и записывать
# им человеческий размер значило бы утверждать, что гному они не подходят.
marked = [name for name, info in S.ITEM_CATALOG.items() if S.item_size(info)]
check("мерка стоит ровно у тех вещей, где она осмысленна",
      marked == ["доспех великана"], marked)
check("у верёвки, зелья и лат мерки нет вовсе",
      (S.item_size("верёвка"), S.item_size("зелье лечения"), S.item_size("латы"))
      == ("", "", ""))
check("item_size принимает и название, и запись",
      S.item_size("доспех великана") == S.item_size(S.ITEM_CATALOG["доспех великана"])
      == S.SIZE_LARGE)
check("мусор в поле size вещи приводится к пустоте, а не к выдуманному размеру",
      S.item_size({"size": "гигантский"}) == "" and S.item_size(None) == "")
check("вещь без мерки подходит всем",
      S.size_fits({"size": S.SIZE_SMALL}, "латы")
      and S.size_fits({"size": S.SIZE_LARGE}, "верёвка"))
check("доспех великана впору только великану",
      S.size_fits({"size": S.SIZE_LARGE}, "доспех великана")
      and not S.size_fits({"size": S.SIZE_MEDIUM}, "доспех великана")
      and not S.size_fits({"size": S.SIZE_SMALL}, "доспех великана"))

print("\n=== C. надевание: мерка проверяется в ЕДИНСТВЕННОМ пути")
human = hero("доспех великана", "кольчуга")
denied = S.equip_item(human, "доспех великана")
check("человеку доспех великана не надеть, и отказ назван своим кодом",
      not denied["ok"] and denied["reason"] == S.EQUIP_WRONG_SIZE, denied)
check("в отказе названа мерка вещи: игроку надо знать, кому она впору",
      denied["size"] == S.SIZE_LARGE, denied)
check("вещь при этом ОСТАЛАСЬ в сумке: владеть не по мерке можно",
      "доспех великана" in bag_of(human), bag_of(human))
# Владение не по мерке — смысл решения пользователя: «если передать его другому игроку,
# который является великаном по расе, то тот смог бы его одеть».
giant = hero("доспех великана", size="великан")
allowed = S.equip_item(giant, "доспех великана")
check("великану тот же доспех надевается",
      allowed["ok"] and S.worn_name(giant, S.SLOT_ARMOR) == "доспех великана", allowed)
check("и КД считается от него, как от любого доспеха",
      S.armor_class(giant) == 16, S.armor_class(giant))
check("свой доспех человеку по-прежнему по мерке",
      S.equip_item(human, "кольчуга")["ok"] and S.worn_name(human, S.SLOT_ARMOR) == "кольчуга")
# Проверка стоит в equip_item, а не в командах: иначе доспех великана однажды надели бы
# стартовым набором в normalize, минуя все фразы отказа.
sources = {}
for module in ("state.py", "server.py"):
    with open(os.path.join(ROOT, "dnd", module), encoding="utf-8") as handle:
        sources[module] = handle.read()
size_checkers = []
for module, source in sources.items():
    tree = ast.parse(source, filename=module)
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for inner in ast.walk(node):
            if isinstance(inner, ast.Call) and isinstance(inner.func, ast.Name) \
                    and inner.func.id == "size_fits":
                size_checkers.append(f"{module}:{node.name}")
check("мерку проверяет ровно одно место — путь надевания",
      size_checkers == ["state.py:equip_item"], size_checkers)

print("\n=== D. смена мерки снимает то, что стало не по размеру")
grown = hero("доспех великана", size="великан")
S.equip_item(grown, "доспех великана")
shrunk = S.set_size(grown, "гном")
check("мерка записана словом из таблицы, а не как ввёл игрок",
      grown["size"] == S.SIZE_SMALL, grown["size"])
check("доспех слетел с тела в тот же миг, а не на следующей загрузке",
      S.worn_name(grown, S.SLOT_ARMOR) == "", S.worn_slots(grown))
check("и слетевшее НАЗВАНО: КД у игрока теперь другое",
      shrunk["dropped"] == ["доспех великана"], shrunk)
check("вещь осталась в сумке: снята с тела, а не потеряна",
      "доспех великана" in bag_of(grown), bag_of(grown))
check("КД упало до безбронного",
      S.armor_class(grown) == 10 + S.ability_mod(grown, "ЛОВ"), S.armor_class(grown))
kept = hero("кольчуга", size="человек")
S.equip_item(kept, "кольчуга")
same = S.set_size(kept, "гном")
check("вещь без мерки смену размера переживает: она подходит всем",
      same["dropped"] == [] and S.worn_name(kept, S.SLOT_ARMOR) == "кольчуга", same)
check("set_size устойчив к мусору вместо карточки",
      S.set_size(None, "гном")["ok"] is False)

print("\n=== E. сейв: размер чинится ДО слотов и по нему")
fresh = S.normalize({"players": {"Аня": {}}})["players"]["Аня"]
# Пустая строка, а не «средний»: пустота значит «никто не спрашивал», и её видно
# в карточке, а player_size отвечает за неё человеческой меркой.
check("новый игрок стартует без заданной мерки, но ведёт себя как человек",
      fresh["size"] == "" and S.player_size(fresh) == S.DEFAULT_SIZE, fresh["size"])
check("слово расы в сейве приводится к размеру: игрок ждёт, что его поймут",
      S.normalize({"players": {"Аня": {"size": "великан"}}})
      ["players"]["Аня"]["size"] == S.SIZE_LARGE)
check("мусор вместо строки откатывает к пустоте, а не роняет загрузку",
      S.normalize({"players": {"Аня": {"size": 42}}})["players"]["Аня"]["size"] == "")
# Правка сейва руками: доспех великана в слоте человека. Мерка обязана снять его при
# загрузке — иначе КД считался бы от вещи, которую персонаж физически не носит.
hacked = S.normalize({"players": {"Аня": dict(
    S.new_player(), size="человек",
    inventory=[{"name": "доспех великана", "uses": None}],
    equipped={S.SLOT_ARMOR: "доспех великана"})}})["players"]["Аня"]
check("доспех не по мерке слетает при загрузке сейва",
      S.worn_slots(hacked) == {}, S.worn_slots(hacked))
check("а у великана тот же сейв остаётся надетым",
      S.worn_name(S.normalize({"players": {"Аня": dict(
          S.new_player(), size="великан",
          inventory=[{"name": "доспех великана", "uses": None}],
          equipped={S.SLOT_ARMOR: "доспех великана"})}})["players"]["Аня"],
          S.SLOT_ARMOR) == "доспех великана")
# Порядок обязателен: по неубранному полю размера великан в своём доспехе разоблачался
# бы как человек. Проверяется тем же способом, что «слоты после сумки».
body = ast.parse(sources["state.py"], filename="state.py")
normalize_node = next(node for node in ast.walk(body)
                      if isinstance(node, ast.FunctionDef) and node.name == "normalize")
order = []
for inner in ast.walk(normalize_node):
    if isinstance(inner, ast.Assign) and isinstance(inner.targets[0], ast.Subscript) \
            and isinstance(inner.targets[0].slice, ast.Constant) \
            and inner.targets[0].slice.value in ("size", "equipped", "inventory"):
        order.append(inner.targets[0].slice.value)
check("в normalize сумка чинится раньше размера, а размер раньше слотов",
      order.index("inventory") < order.index("size") < order.index("equipped"), order)

print("\n=== F. ценность: цена есть, применения нет, рассказчику не видна")
values = [name for name, info in S.ITEM_CATALOG.items()
          if S.item_kind(info) == S.ITEM_VALUABLE]
check("ценности в каталоге есть, и их несколько", len(values) >= 3, sorted(values))
check("у каждой ценности есть цена: иначе её незачем нести",
      all(S.ITEM_CATALOG[name].get("price") for name in values),
      [name for name in values if not S.ITEM_CATALOG[name].get("price")])
check("ценность не надевается: слота у неё нет",
      all(S.item_slot(name) == "" for name in values))
check("и зарядов у неё нет: она ничего не расходует",
      all(S.item_uses_default(S.ITEM_CATALOG[name]) is None for name in values))
# Главная причина отдельного вида: критерий видимости пустил бы tool без зарядов
# к рассказчику, а груз в мешке возможностей в сцене не открывает.
check("ценность рассказчику НЕ видна, хотя механики у неё нет",
      not any(S.item_visible(name) for name in values),
      [name for name in values if S.item_visible(name)])
check("а верёвка по-прежнему видна: она открывает возможности в сцене",
      S.item_visible("верёвка") and S.item_visible("воровские инструменты"))
trophy = hero("шкура тролля", "верёвка")
check("в «на виду» уезжает верёвка, а шкура нет",
      S.visible_items(trophy) == ["верёвка"], S.visible_items(trophy))
used = S.use_inventory(trophy, "шкура")
check("применить ценность нельзя, и это ОТКАЗ, а не молчаливый успех",
      not used["ok"] and used["reason"] == S.ITEM_NOT_USABLE, used)
check("вид уезжает в ответе: серверу нужно объяснить ПОЧЕМУ",
      used["kind"] == S.ITEM_VALUABLE, used)
check("заряд при отказе не тратится и вещь остаётся",
      bag_of(trophy) == ["шкура тролля", "верёвка"], bag_of(trophy))
check("у боеприпаса тот же код отказа, но другой вид",
      S.use_inventory(hero("стрелы"), "стрелы")["kind"] == S.ITEM_AMMO)

print("\n=== G. трофей: признак у экземпляра, цена вчетверо ниже книжной")
# Признак хранится у ЗАПИСИ сумки, а не у названия, потому что он про экземпляр:
# купленный меч и снятый с тела меч зовутся одинаково, а стоят по-разному.
check("у каждой записи сумки есть признак порчи, и по умолчанию он снят",
      S.clean_inventory(["кольчуга"]) == [{"name": "кольчуга", "uses": None,
                                           "damaged": False}],
      S.clean_inventory(["кольчуга"]))
check("item_template умеет положить вещь порченой",
      S.item_template("кольчуга", True)["damaged"] is True)
check("мусор в признаке читается как «целая», а не роняет запись",
      S.clean_inventory([{"name": "кольчуга", "damaged": "ага"}])[0]["damaged"] is True
      and S.clean_inventory([{"name": "кольчуга", "damaged": None}])[0]["damaged"] is False)
# Выкуп: половина книжной цены у целой вещи (DMG), половина от этого у порченой.
check("целая кольчуга выкупается за половину книжной цены",
      S.sell_price("кольчуга") == 75 * S.GOLD // 2, S.sell_price("кольчуга"))
check("порченая — за половину от этого, то есть четверть книжной",
      S.sell_price("кольчуга", True) == 75 * S.GOLD // 4,
      S.sell_price("кольчуга", True))
check("доли названы константами, а не числами в коде",
      (S.WORN_SELL_NUMERATOR, S.WORN_SELL_DENOMINATOR) == (1, 2),
      (S.WORN_SELL_NUMERATOR, S.WORN_SELL_DENOMINATOR))
check("минимум один медяк остаётся и у порченой вещи с грошовой ценой",
      S.sell_price("факел", True) == S.COPPER, S.sell_price("факел", True))
check("вещь вне каталога не выкупают ни целой, ни порченой",
      S.sell_price("корона короля") == 0 and S.sell_price("корона короля", True) == 0)
# Признак снимает только ЦЕНУ: ослаблять КД значило бы выдумывать правило, которого
# в 5e нет, а ремонт у кузнеца однажды снимет признак и вернёт полную цену.
spoiled = hero()
spoiled["inventory"], _ = S.apply_items(
    spoiled["inventory"], [{"add": True, "item": "кольчуга", "damaged": True}])
S.equip_item(spoiled, "кольчуга")
check("порченый доспех даёт те же КД: числа боя признак не трогает",
      S.armor_class(spoiled) == 16, S.armor_class(spoiled))
check("и надевается он как обычный",
      S.worn_name(spoiled, S.SLOT_ARMOR) == "кольчуга")
# Слияние стака: порчен только тот, у кого порчено ВСЁ. Иначе один трофейный факел,
# добавленный к трём купленным, молча обесценил бы все четыре.
mixed, _ = S.apply_items([{"name": "факел", "uses": 1, "damaged": False}],
                         [{"add": True, "item": "факел", "damaged": True}])
check("целое плюс порченое даёт ЦЕЛЫЙ стак: кошелёк игрока не уменьшается молча",
      mixed[0]["damaged"] is False and mixed[0]["uses"] == 2, mixed)
both_bad, _ = S.apply_items([{"name": "факел", "uses": 1, "damaged": True}],
                            [{"add": True, "item": "факел", "damaged": True}])
check("порченое плюс порченое остаётся порченым",
      both_bad[0]["damaged"] is True, both_bad)
check("и чистка сумки считает так же, а не иначе",
      S.clean_inventory([{"name": "факел", "uses": 1, "damaged": True},
                         {"name": "факел", "uses": 1, "damaged": False}])[0]["damaged"]
      is False)
check("apply_items без признака кладёт вещь целой: покупка не портит товар",
      S.apply_items([], [{"add": True, "item": "кольчуга"}])[0][0]["damaged"] is False)

print("\n=== H. добыча: снятое с тела помечено, вынутое из карманов нет")
one = [{"name": "Гоблин", "source": "bestiary", "ranged": False,
        "nature": S.NATURE_THINKING}]
haul = S.roll_loot(one, rng=Fixed(1))
check("список порченого едет отдельным полем, а не признаком у каждой вещи",
      set(haul) == {"items", "gold", "damaged"}, sorted(haul))
# Отдельным списком: items остаётся списком строк, и split_loot делит его, ничего
# не зная про порчу. Признак нужен ровно на одном шаге — когда вещь ложится в сумку.
check("порченым помечено ровно НАДЕТОЕ, а не носимое в карманах",
      haul["damaged"] == list(S.creature_kit("Гоблин")), haul)
check("а факел из кармана цел: его не рубили",
      "факел" in haul["items"] and "факел" not in haul["damaged"], haul)
check("зверь не даёт ни вещей, ни порченого",
      S.roll_loot([{"name": "Волк", "source": "bestiary", "nature": S.NATURE_BEAST}],
                  rng=Fixed(1))["damaged"] == [])
check("не выпавшее снаряжение в список порченого не попадает",
      S.roll_loot(one, rng=Fixed(S.LOOT_KIT_CHANCE + 1))["damaged"] == [],
      S.roll_loot(one, rng=Fixed(S.LOOT_KIT_CHANCE + 1)))
# Один и тот же предмет мог прийти из обоих источников: в damaged он попадёт столько раз,
# сколько его снято с тел, и получатель пометит порчеными ровно столько же экземпляров.
twice = S.roll_loot(one * 2, rng=Fixed(1))
check("два тела дают два порченых экземпляра, а не один",
      twice["damaged"].count("короткий меч") == 2, twice["damaged"])

print("\n=== I. огр и ценности в пулах: с крупного врага падает ЧТО-ТО")
# Задача 3 разбора требовала именно этого: до шага бой с огром давал одно зелье.
check("у огра в наборе появился доспех великана",
      "доспех великана" in S.creature_kit("Огр"), S.creature_kit("Огр"))
check("и он законный трофей: игроку не по мерке, но продать можно",
      S.item_size("доспех великана") == S.SIZE_LARGE
      and S.sell_price("доспех великана") > 0)
ogre = S.roll_loot([{"name": "Огр", "source": "bestiary", "ranged": False,
                     "nature": S.NATURE_THINKING}], rng=Fixed(1))
check("бой с огром приносит доспех, и он помечен снятым с тела",
      "доспех великана" in ogre["items"] and "доспех великана" in ogre["damaged"], ogre)
check("самоцвет из карманов огра приходит целым",
      "самоцвет" in ogre["items"] and "самоцвет" not in ogre["damaged"], ogre)
# Шкура тролля и клык зверя записаны в пулы ЗВЕРЕЙ, и это осознанная цена решения
# «слизь не роняет факел»: проверка природы стоит раньше пула, и они не выпадут.
check("шкура записана в пул тролля",
      any(item == "шкура тролля" for item, _ in S.loot_pool("Тролль")[0]),
      S.loot_pool("Тролль")[0])
check("но зверь по-прежнему не даёт НИЧЕГО: разрешать надо адресно",
      S.roll_loot([{"name": "Тролль", "source": "bestiary"}], rng=Fixed(1))["items"] == [],
      S.roll_loot([{"name": "Тролль", "source": "bestiary"}], rng=Fixed(1)))
check("и клык волка тоже ждёт разрешения, а не выпадает по тиру",
      S.roll_loot([{"name": "Волк", "source": "bestiary"}], rng=Fixed(1))["items"] == [])
# Пулы тиров ценностей НЕ получили: тир говорит только «насколько опасен», и разрешение
# по тиру вернуло бы флягу масла гигантскому пауку.
tier_pools = [item for row in S.ENEMY_TIERS.values()
              for item, _ in (row.get("loot") or ())
              if S.item_kind(S.item_info(item)) == S.ITEM_VALUABLE]
check("в пулах тиров ценностей нет: иначе трофей достался бы кому угодно",
      tier_pools == [], tier_pools)
# Названия только из каталога — и в пулах, и в наборах: вещь вне каталога легла бы
# в сумку без поведения.
strangers = [item for entry in list(S.BESTIARY.values()) + list(S.ENEMY_TIERS.values())
             for item, _ in (entry.get("loot") or ())
             if S.item_info(item) is None]
check("все новые записи пулов есть в каталоге", strangers == [], strangers)
kits = []
for entry in list(S.BESTIARY.values()) + list(S.ENEMY_TIERS.values()):
    kit = entry.get("kit") or ()
    parts = list(kit.values()) if isinstance(kit, dict) else [kit]
    kits += [name for group in parts for name in group if S.item_info(name) is None]
check("и все названия наборов тоже", kits == [], kits)

print("\n=== J. ремесло лавки: слово от хоста, полки от кода")
# Ремёсел стало ТРИ вместо пяти (этап 30, решение пользователя): кузнец кроет оружие и
# доспехи одной вывеской, лавочник впитал травницу, появился ювелир. Слова снятых ремёсел
# живут синонимами — их проверка ниже.
check("ремёсла перечислены одним кортежем",
      len(S.TRADES) == 3 and S.DEFAULT_TRADE in S.TRADES, S.TRADES)
check("у каждого ремесла есть ядро полок",
      set(S.TRADE_STOCK) == set(S.TRADES),
      set(S.TRADES) ^ set(S.TRADE_STOCK))
check("и пул дополнения тоже у каждого",
      set(S.TRADE_EXTRA) == set(S.TRADES),
      set(S.TRADES) ^ set(S.TRADE_EXTRA))
shelf_strangers = [name for table in (S.TRADE_STOCK, S.TRADE_EXTRA)
                   for rows in table.values() for name, _ in rows
                   if S.item_info(name) is None]
check("все товары полок есть в каталоге: витрина — вещи с поведением",
      shelf_strangers == [], shelf_strangers)
# Полка обязана быть РАЗНОЙ по ценам, иначе игрок видит витрину, где всё либо по карману,
# либо нет, и выбора не делает. Считается по ЯДРУ ВМЕСТЕ С ПУЛОМ: ядро с этапа 30 нарочно
# короткое (три позиции), и разброс цен обеспечивает уже полная полка, а не оно одно.
for trade in S.TRADES:
    rows = S.TRADE_STOCK[trade] + S.TRADE_EXTRA[trade]
    prices = sorted(S.clean_money((S.item_info(name) or {}).get("price")) for name, _ in rows)
    check(f"полка «{trade}» разная по ценам", prices[-1] >= prices[0] * 3,
          (trade, prices[0], prices[-1]))
check("латы на полки не попадают: цена вне масштаба первых уровней",
      not any(name == "латы" for table in (S.TRADE_STOCK, S.TRADE_EXTRA)
              for rows in table.values() for name, _ in rows))
# Слова снятых ремёсел обязаны опознаваться: в сейве уже лежат лавки «бронник», и стереть
# слово значило бы, что вывеска перестала совпадать с разложенной под ней полкой.
for word, expect in (("оружейник", S.TRADE_SMITH), ("доспешник", S.TRADE_SMITH),
                     ("стрельник", S.TRADE_SMITH), ("бронник", S.TRADE_SMITH),
                     ("лучник", S.TRADE_SMITH),
                     ("знахарь", S.TRADE_GENERAL), ("травница", S.TRADE_GENERAL),
                     ("аптекарь", S.TRADE_GENERAL),
                     ("камнерез", S.TRADE_JEWELER), ("ювелир", S.TRADE_JEWELER),
                     ("интендант", S.TRADE_GENERAL)):
    check(f"синоним «{word}» → {expect}", S.trader_trade(word) == expect,
          S.trader_trade(word))
# Два вопроса, одна таблица. trader_trade отвечает ВСЕГДА (лавка без ремесла — лавка
# со всякой всячиной); trade_named отвечает только на явно названное слово, иначе
# «/trader Борис зелье лечения» превратил бы товар в ремесло.
check("незнакомое слово для ЗАПИСИ становится лавочником",
      S.trader_trade("зелье лечения") == S.DEFAULT_TRADE
      and S.trader_trade("") == S.DEFAULT_TRADE)
check("а для РАЗБОРА КОМАНДЫ то же слово ремеслом не считается",
      S.trade_named("зелье лечения") == "" and S.trade_named("") == ""
      and S.trade_named("кузнец") == S.TRADE_SMITH)
check("ремесло хранится в записи торговца и переживает чистку",
      S.clean_trader({"name": "Гарен", "city": "Эль", "place": "рынок",
                      "trade": "оружейник"})["trade"] == S.TRADE_SMITH)
check("запись без ремесла получает лавочника, а не пустоту",
      S.clean_trader({"name": "Гарен", "city": "Эль"})["trade"] == S.DEFAULT_TRADE)
shelf = S.clean_trader({"name": "Гарен", "city": "Эль", "trade": "кузнец"})
laid = S.stock_trade(shelf)
# Выложено ЯДРО ПЛЮС ДОПОЛНЕНИЕ до предела поселения (этап 30). Размер не назван, значит
# умолчание — городок; сколько именно позиций, знает town_stock_limit, и дублировать это
# число здесь нельзя: правка баланса тогда ломала бы набор молча.
check("stock_trade выложил полку по размеру поселения",
      len(laid) == S.town_stock_limit(""), (len(laid), S.town_stock_limit("")))
check("ядро ремесла лежит целиком",
      all(S.stock_line(shelf, name) is not None for name, _ in S.TRADE_STOCK[S.TRADE_SMITH]),
      [name for name, _ in S.TRADE_STOCK[S.TRADE_SMITH]])
check("повторный вызов полку НЕ удваивает: лавка та же, а не новая поставка",
      S.stock_trade(shelf) == []
      and S.stock_line(shelf, "кинжал")["count"] == 3,
      S.stock_line(shelf, "кинжал"))
check("завоз ремесло не пересматривает: склад живёт своей памятью",
      S.restock_trader(shelf, 99) == [], shelf["visited"])
check("stock_trade устойчив к мусору вместо записи", S.stock_trade(None) == [])
# Полки собирает ТОТ ЖЕ add_stock, что продажа игрока: второй путь пополнения разошёлся
# бы с первым в потолках TRADER_STOCK_MAX и TRADER_COUNT_MAX.
stock_node = next(node for node in ast.walk(ast.parse(sources["state.py"]))
                  if isinstance(node, ast.FunctionDef) and node.name == "stock_trade")
check("набор ремесла ложится через add_stock, а не пишет склад сам",
      "add_stock" in {inner.func.id for inner in ast.walk(stock_node)
                      if isinstance(inner, ast.Call) and isinstance(inner.func, ast.Name)})


async def scenario():
    print("\n=== K. /size: своя команда, потому что мерка решает механику")
    srv, w = server("Аня")
    anya = w["Аня"]
    player = srv.state["players"]["Аня"]
    await srv.size_cmd(anya, "Аня", "")
    check("без аргумента команда показывает мерку и говорит, зачем она",
          "мерка" in anya.texts().lower() and "доспех" in anya.texts(), anya.texts())
    check("и честно называет, что поле не задано",
          "умолчани" in anya.texts(), anya.texts())
    anya.sent.clear()
    await srv.size_cmd(anya, "Аня", "великан")
    check("слово расы записалось размером",
          player["size"] == S.SIZE_LARGE, player["size"])
    check("в ответе видны и мерка, и КД: числа считает сервер",
          S.SIZE_LARGE in anya.texts() and "КД" in anya.texts(), anya.texts())
    player["inventory"], _ = S.apply_items(
        player["inventory"], [{"add": True, "item": "доспех великана"}])
    await srv.equip_cmd(anya, "Аня", "доспех великана")
    check("великан трофейный доспех надевает",
          S.worn_name(player, S.SLOT_ARMOR) == "доспех великана",
          S.worn_slots(player))
    anya.sent.clear()
    await srv.size_cmd(anya, "Аня", "гном")
    check("смена мерки сняла доспех и НАЗВАЛА это игроку",
          S.worn_name(player, S.SLOT_ARMOR) == ""
          and "не по мерке" in anya.texts(), anya.texts())
    check("и сказала, что вещь осталась в сумке, а не потерялась",
          "в сумке" in anya.texts() and "доспех великана" in bag_of(player),
          (anya.texts(), bag_of(player)))
    anya.sent.clear()
    await srv.equip_cmd(anya, "Аня", "доспех великана")
    check("теперь надевание отказывает фразой про мерку, а не кодом",
          "не по мерке" in anya.texts() and "Продай" in anya.texts(), anya.texts())
    check("фраза отказа заведена в таблице сервера, а не собрана на месте",
          S.EQUIP_WRONG_SIZE in GameServer.EQUIP_REFUSALS,
          sorted(GameServer.EQUIP_REFUSALS))
    anya.sent.clear()
    await srv.send(anya, {"type": "system", "message": srv.gear_report("Аня")})
    check("/gear печатает мерку и подсказывает команду",
          S.SIZE_SMALL in anya.texts() and "/size" in anya.texts(), anya.texts())

    print("\n=== L. трофей проходит весь путь: бой → сумка → прилавок")
    srv, w = server("Аня")
    anya = w["Аня"]
    battle = field(("Гоблин", "обычный, ближний, разумный"))
    battle["units"]["Аня"] = {"pos": [3, 6], "speed": 6, "is_player": True}
    srv.state["battle"] = battle
    srv.battle_had_foes = True
    S.apply_unit_hp(battle, "Гоблин", -99)
    saved, S.random = S.random, Fixed(1)
    try:
        await srv.close_if_won(1)
    finally:
        S.random = saved
    player = srv.state["players"]["Аня"]
    armor = entry_of(player, "кожаный доспех")
    torch = entry_of(player, "факел")
    check("снятое с тела легло в сумку ПОРЧЕНЫМ",
          armor is not None and armor["damaged"] is True, armor)
    check("а вынутое из карманов — целым: рубили доспех, не факел",
          torch is not None and torch["damaged"] is False, torch)
    # Порча идёт через apply_items признаком дельты: своей «положить трофей» нет,
    # иначе путь в сумку раздвоился бы.
    hand_node = next(node for node in ast.walk(ast.parse(sources["server.py"]))
                     if isinstance(node, ast.FunctionDef) and node.name == "hand")
    check("трофей кладётся тем же apply_items, что покупка и передача",
          "apply_items" in {inner.func.id for inner in ast.walk(hand_node)
                            if isinstance(inner, ast.Call)
                            and isinstance(inner.func, ast.Name)})
    # Прилавок: цена трофея вчетверо ниже книжной, и это видно ДО сделки.
    srv.state["place"] = "Эль, рыночная площадь"
    record = S.clean_trader({"name": "Гарен", "city": "Эль", "place": "рыночная площадь",
                             "trade": "бронник"})
    S.stock_trade(record)
    srv.state["traders"] = {S.trader_key("Гарен", "Эль", "рыночная площадь"): record}
    view = srv.shop_view("Аня")
    offer = next(line for line in view["sell"] if line["name"] == "кожаный доспех")
    check("витрина обещает цену ТРОФЕЯ, а не книжную: иначе она врёт до сделки",
          offer["price"] == S.sell_price("кожаный доспех", True)
          and offer["damaged"] is True, offer)
    check("и ремесло лавки уезжает клиенту: полка должна читаться осмысленной",
          view["trade"] == S.TRADE_SMITH, view.get("trade"))
    anya.sent.clear()
    was = player["gold"]
    await srv.sell_item(anya, "Аня", "кожаный доспех")
    check("выкуп трофея посчитан по признаку экземпляра",
          player["gold"] - was == S.sell_price("кожаный доспех", True),
          (player["gold"] - was, S.sell_price("кожаный доспех", True)))
    check("причина низкой цены НАЗВАНА: иначе выкуп читается как ошибка счёта",
          "снято с тела" in anya.texts(), anya.texts())
    check("на полку вещь легла целой: у витрины признака порчи нет",
          S.stock_line(record, "кожаный доспех")["count"] >= 1,
          S.stock_line(record, "кожаный доспех"))

    print("\n=== M. /trader ИМЯ РЕМЕСЛО: полка собирается кодом")
    srv, w = server("Аня", "Борис")
    anya = w["Аня"]
    await srv.trader_cmd(anya, "Аня", "Гарен кузнец")
    record = list(srv.state["traders"].values())[0]
    check("ремесло опознано и записано", record["trade"] == S.TRADE_SMITH, record["trade"])
    check("полка собрана кодом, а не перечислена руками",
          len(record["stock"]) == S.town_stock_limit(srv.state.get("town")),
          record["stock"])
    check("ремесло названо в объявлении: игрок должен знать, чем торгуют",
          "кузнец" in anya.texts(), anya.texts())
    check("и выложенное показано хосту",
          "Полка" in anya.texts() and "короткий меч" in anya.texts(), anya.texts())
    anya.sent.clear()
    await srv.trader_cmd(anya, "Аня", "Гарен кузнец")
    check("повторная команда полку не удваивает",
          S.stock_line(record, "кинжал")["count"] == 3, S.stock_line(record, "кинжал"))
    # Главная развилка разбора аргумента: товар не должен превращаться в ремесло.
    anya.sent.clear()
    await srv.trader_cmd(anya, "Аня", "Борис зелье лечения 2")
    boris_shop = [r for r in srv.state["traders"].values() if r["name"] == "Борис"][0]
    check("«зелье лечения» осталось ТОВАРОМ, а не стало ремеслом травницы",
          [(line["name"], line["count"]) for line in boris_shop["stock"]]
          == [("зелье лечения", 2)], boris_shop["stock"])
    check("перечисленный товар не досыпается полкой лавочника",
          "Полка" not in anya.texts(), anya.texts())
    anya.sent.clear()
    await srv.trader_cmd(anya, "Аня", "Клава")
    klava = [r for r in srv.state["traders"].values() if r["name"] == "Клава"][0]
    check("совсем пустая команда даёт полку лавочника: пустая лавка бесполезна",
          klava["trade"] == S.DEFAULT_TRADE
          and len(klava["stock"]) == S.town_stock_limit(srv.state.get("town")),
          klava["stock"])
    anya.sent.clear()
    await srv.trader_cmd(anya, "Аня", "Мирта травница кольчуга")
    mirta = [r for r in srv.state["traders"].values() if r["name"] == "Мирта"][0]
    # «Травница» с этапа 30 — синоним лавочника: отдельного ремесла больше нет, зато
    # слово по-прежнему опознаётся, и зелья лежат на общей полке.
    check("ремесло и товар работают в одной команде",
          mirta["trade"] == S.TRADE_GENERAL
          and S.stock_line(mirta, "кольчуга") is not None
          and S.stock_line(mirta, "зелье лечения") is not None, mirta["stock"])
    anya.sent.clear()
    await srv.trader_cmd(anya, "Аня", "Гарен бронник")
    check("хост вправе поправить ремесло уже заведённой лавки: бронник — тот же кузнец",
          record["trade"] == S.TRADE_SMITH, record["trade"])
    anya.sent.clear()
    await srv.trader_cmd(anya, "Аня", "")
    check("подсказка формата называет ремёсла",
          "Ремесло" in anya.texts() and S.TRADE_SMITH in anya.texts(), anya.texts())

    print("\n=== N. ценность в сумке: отказ применения ведёт к продаже")
    srv, w = server("Аня")
    anya = w["Аня"]
    player = srv.state["players"]["Аня"]
    player["inventory"], _ = S.apply_items(
        player["inventory"], [{"add": True, "item": "шкура тролля"}])
    await srv.use_item(anya, "Аня", "шкура")
    check("отказ объясняет, что делать: продать, а не применить",
          "продажи" in anya.texts() and "/sell" in anya.texts(), anya.texts())
    check("про выстрел в отказе речи нет: это не боеприпас",
          "выстрел" not in anya.texts(), anya.texts())
    anya.sent.clear()
    await srv.send(anya, {"type": "system", "message": srv.inventory_report("Аня")})
    check("/inv подсказывает /sell для ценности, а не /use",
          "/sell шкура тролля" in anya.texts(), anya.texts())
    view = srv.inventory_view("Аня")
    line = next(item for item in view if item["name"] == "шкура тролля")
    check("клиенту едет вид valuable: подпись пункта меню его дело",
          line["kind"] == S.ITEM_VALUABLE, line)


asyncio.run(scenario())

print("\n=== O. промпт: ремесло уезжает, товар по-прежнему нет")
traders = {}
for name, spot, trade in (("Гарен", "рыночная площадь", "кузнец"),
                          ("Мирта", "травяной переулок", "ювелир")):
    record = S.clean_trader({"name": name, "city": "Эль", "place": spot, "trade": trade,
                             "stock": [{"name": "зелье лечения", "count": 3}]})
    traders[S.trader_key(name, "Эль", spot)] = record
block = P.traders_block(traders, "Эль, рыночная площадь")
check("ремесло названо у каждой лавки: иначе модель пошлёт за латами к ювелиру",
      S.TRADE_SMITH in block and S.TRADE_JEWELER in block, block)
# Ремесло — ЛИЦО лавки: оно не меняется и стоит одно слово. Товар — состояние, которым
# распоряжается код, и модель его не видит вовсе (как не видит сумку с этапа 22).
check("товар и количество в промпт не попали",
      "зелье" not in block and "3" not in block, block)
check("другой город — блока нет вовсе",
      P.traders_block(traders, "Хармонд, площадь") == "")

print("\n=== P. протокол и клиент: пометки печатаются, правила не копируются")
with open(os.path.join(ROOT, "ui", "client.py"), encoding="utf-8") as handle:
    client_source = handle.read()
client_tree = ast.parse(client_source, filename="client.py")
client_consts = {}
for node in client_tree.body:
    if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
        try:
            client_consts[node.targets[0].id] = ast.literal_eval(node.value)
        except (ValueError, TypeError, SyntaxError):
            continue
check("версия протокола поднята и совпадает у клиента с сервером",
      client_consts.get("CLIENT_PROTO") == PROTO_VERSION >= 23,
      (client_consts.get("CLIENT_PROTO"), PROTO_VERSION))
actions = client_consts.get("ITEM_ACTIONS") or {}
check("у ценности есть своя подпись пункта меню",
      set(S.ITEM_KINDS) <= set(actions) and "продаж" in str(actions.get("valuable")),
      actions.get("valuable"))
check("виды без применения перечислены одним списком, а не условиями по месту",
      set(client_consts.get("ITEM_INERT_KINDS") or ()) == {"ammo", "valuable"},
      client_consts.get("ITEM_INERT_KINDS"))
check("клиент печатает пометку порчи, а не считает по ней цену",
      "[повреждено]" in client_source and "sell_price" not in client_source)
check("и мерку печатает готовой строкой от сервера",
      "size_text" in client_source
      and not any(word in client_source for word in ("маленький", "большой")))
# Инвариант 2: клиент не импортирует dnd и правил снаряжения не знает.
for token in ("WORN_SELL", "SIZES", "TRADE_STOCK", "item_size"):
    check(f"копии «{token}» в клиенте нет", token not in client_source, token)
check("клиент по-прежнему не импортирует dnd",
      not any(str(getattr(node, "module", "") or "").startswith("dnd")
              or any(alias.name.startswith("dnd") for alias in getattr(node, "names", []))
              for node in ast.walk(client_tree)
              if isinstance(node, (ast.Import, ast.ImportFrom))))

print("\n=== Q. таблица команд знает /size")
check("/size есть в таблице", "/size" in COMMAND_META, sorted(COMMAND_META))
check("/size упомянут в справке", "/size" in HELP_TEXT, "/size")
# Мерка — метаданные о персонаже, как описание и характер, а не его поступок.
check("/size разрешён без сознания, как правка карточки",
      COMMAND_META["/size"] is True, COMMAND_META["/size"])
check("а надевание по-прежнему запрещено: доспех без сознания не застёгивают",
      COMMAND_META["/equip"] is False)

print()
if bad:
    print(f"ПРОВАЛЫ ({len(bad)}):")
    for name in bad:
        print("  - " + name)
    sys.exit(1)
print("Все проверки этапа 25 (шаг 3) зелёные.")
