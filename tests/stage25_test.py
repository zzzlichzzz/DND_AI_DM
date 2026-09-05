"""Этап 25, шаг 1: оружие и доспехи предметами. Числа боя приходят из снаряжения.

Что здесь проверяется и почему именно это.

ШАГ 1 — ЧИСЛО БОЯ ЖИВЁТ В КАТАЛОГЕ, А НЕ В КОНСТАНТЕ. До этапа урон игрока был
PLAYER_WEAPON_DAMAGE = «1d6» для всех, а КД — «10 + Ловкость» для всех: то есть меч
в сумке не значил ничего, а доспех не существовал вовсе. Теперь формулу даёт надетое
оружие, КД — надетый доспех, и оба берутся из ITEM_CATALOG по книге 5e.

ШАГ 2 — СЛОТ ОДИН НА МЕСТО НА ТЕЛЕ. Второго доспеха не бывает, а второй меч в руке —
это отдельная механика (бой двумя оружиями), которой в игре нет. Слот выводится ИЗ ВИДА
предмета, а не пишется полем записи: два поля с одним смыслом однажды разошлись бы.

ШАГ 3 — СЛОТ ССЫЛАЕТСЯ НА СУМКУ, А НЕ ДУБЛИРУЕТ ЕЁ. Этап 22 уже прожил разделение
на inventory и gear, и оно кончилось миграцией. Надетый меч ОСТАЁТСЯ в сумке; слот лишь
помечает, что он в руках. Поэтому /drop, /pass и продажа надетого не оставляют висящую
ссылку: clean_equipped сверяется с сумкой на каждой чистке.

ШАГ 4 — ВИДИМОСТЬ НАДЕТОГО ДРУГОЙ ПРИРОДЫ, ЧЕМ «НА ВИДУ». item_visible пускает
к рассказчику то, за что код НЕ считает ничего (верёвка). Снаряжение код считает целиком
и всё равно показывает — потому что его видно ФИЗИЧЕСКИ. Именно из молчания об этом
рождались «лохмотья на гоблине с КД 15».

ШАГ 5 — ПРАВИЛА 5e ЦЕЛИКОМ ИЛИ НЕ ВОВСЕ. Реализованы только проверяемые кодом свойства
(фехтовальное, универсальное, дальнее, двуручное, требование Силы, боеприпас). Помеха
Скрытности и досягаемость двух клеток НЕ реализованы намеренно: механики помехи в игре
нет, а запись без эффекта была бы обещанием, которое код не держит.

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
TMP = tempfile.mkdtemp(prefix="dnd_stage25_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import prompt as P, rules as R, state as S  # noqa: E402
from dnd.server import COMMAND_META, GameServer, HELP_TEXT, PROTO_VERSION  # noqa: E402
from _sources import SRC  # noqa: E402

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


class Fixed:
    """Подменный кубик: одно значение на все броски. Нужен там, где проверяется ПРАВИЛО."""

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


def hero(*bag, stats=None, **fields):
    """Игрок с сумкой и характеристиками. Сумка наполняется ЕДИНСТВЕННЫМ путём."""
    card = dict(S.new_player(), hp=20, max_hp=20)
    card["stats"] = dict(stats or {"СИЛ": 16, "ЛОВ": 14, "ТЕЛ": 12,
                                   "ИНТ": 10, "МДР": 10, "ХАР": 10})
    card["inventory"], _ = S.apply_items([], [{"add": True, "item": name} for name in bag])
    card.update(fields)
    return card


def worn(card):
    return S.clean_equipped(card.get("equipped"), card.get("inventory"))


def server(*names, place="Эль, рыночная площадь"):
    """Сервер с игроками. Ни одного сетевого запроса."""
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


print("=== A. каталог оружия: книжные формулы и цены")
WEAPONS = [name for name, info in S.ITEM_CATALOG.items()
           if S.item_kind(info) == S.ITEM_WEAPON]
ARMORS = [name for name, info in S.ITEM_CATALOG.items()
          if S.item_kind(info) == S.ITEM_ARMOR]
AMMO = [name for name, info in S.ITEM_CATALOG.items()
        if S.item_kind(info) == S.ITEM_AMMO]
check("оружия в каталоге больше десятка", len(WEAPONS) >= 14, len(WEAPONS))
check("доспехов шесть по мерке человека: два лёгких, два средних, два тяжёлых",
      # Доспех великана (шаг 3) в этот счёт НЕ входит: он не часть книжной лестницы
      # «лёгкий-средний-тяжёлый», а трофей с крупного врага, и мерка не даёт надеть его
      # человеку. Отбираем по отсутствию size, а не вычитанием имени: следующий такой
      # доспех тоже не должен ломать проверку.
      len([name for name in ARMORS if not S.item_size(name)]) == 6,
      sorted(ARMORS))
check("доспех не по мерке в каталоге есть, и он один",
      [name for name in ARMORS if S.item_size(name)] == ["доспех великана"],
      [name for name in ARMORS if S.item_size(name)])
check("боеприпасов три вида", len(AMMO) == 3, sorted(AMMO))
# Формула урона обязана БРОСАТЬСЯ, а не просто быть строкой: опечатка «1д8» дала бы
# тихий ноль урона, и оружие оказалось бы безвредным.
broken = [name for name in WEAPONS
          if not S.roll_damage(S.ITEM_CATALOG[name].get("damage") or "", lambda n: 1)[1]]
check("у каждого оружия бросаемая формула урона", broken == [], broken)
check("у каждого оружия назван вид урона",
      all(S.ITEM_CATALOG[name].get("damage_kind") for name in WEAPONS),
      [name for name in WEAPONS if not S.ITEM_CATALOG[name].get("damage_kind")])
check("у каждого предмета снаряжения есть книжная цена",
      all(isinstance(S.ITEM_CATALOG[name].get("price"), int)
          and S.ITEM_CATALOG[name]["price"] > 0
          for name in WEAPONS + ARMORS + AMMO),
      [name for name in WEAPONS + ARMORS + AMMO
       if not S.ITEM_CATALOG[name].get("price")])
# Книжные числа выборочно: если поедут они, поедет весь баланс, а тест — единственное
# место, где написано, какими они должны быть.
check("длинный меч: 1d8, двумя 1d10, 15 gp",
      (S.ITEM_CATALOG["длинный меч"]["damage"],
       S.ITEM_CATALOG["длинный меч"]["versatile"],
       S.ITEM_CATALOG["длинный меч"]["price"]) == ("1d8", "1d10", 15 * S.GOLD))
check("двуручный меч: 2d6 и двуручное",
      S.ITEM_CATALOG["двуручный меч"]["damage"] == "2d6"
      and S.ITEM_CATALOG["двуручный меч"]["two_handed"] is True)
check("секира: 1d12, 30 gp",
      (S.ITEM_CATALOG["секира"]["damage"], S.ITEM_CATALOG["секира"]["price"])
      == ("1d12", 30 * S.GOLD))
check("кинжал фехтовальный и стоит 2 gp",
      S.ITEM_CATALOG["кинжал"]["finesse"] is True
      and S.ITEM_CATALOG["кинжал"]["price"] == 2 * S.GOLD)
check("латы: КД 18, Ловкость не считается, Сила 15, 1500 gp",
      (S.ITEM_CATALOG["латы"]["ac"], S.ITEM_CATALOG["латы"]["dex_max"],
       S.ITEM_CATALOG["латы"]["strength"], S.ITEM_CATALOG["латы"]["price"])
      == (18, 0, 15, 1500 * S.GOLD))
check("кольчужная рубаха: КД 13 и потолок Ловкости +2",
      (S.ITEM_CATALOG["кольчужная рубаха"]["ac"],
       S.ITEM_CATALOG["кольчужная рубаха"]["dex_max"]) == (13, 2))
check("кожаный доспех: КД 11 и вся Ловкость",
      (S.ITEM_CATALOG["кожаный доспех"]["ac"],
       S.ITEM_CATALOG["кожаный доспех"]["dex_max"]) == (11, None))
check("щит даёт +2 и лежит своим видом",
      S.item_kind(S.item_info("щит")) == S.ITEM_SHIELD
      and S.ITEM_CATALOG["щит"]["ac_bonus"] == 2)
# Боеприпас носят пачками: свой потолок у вида, а не общий на каталог.
check("стрелы продаются по 20 и носятся до 50",
      S.item_uses_default(S.item_info("стрелы")) == S.AMMO_PACK == 20
      and S.item_uses_max("стрелы") == S.AMMO_USES_MAX == 50)
check("у зелья потолок остался общим: 20 стрел это набор, 20 зелий — опечатка",
      S.item_uses_max("зелье лечения") == S.ITEM_USES_MAX == 20)
check("дальнее оружие требует свой боеприпас",
      S.ITEM_CATALOG["длинный лук"]["ammo"] == "стрелы"
      and S.ITEM_CATALOG["арбалет"]["ammo"] == "болты"
      and S.ITEM_CATALOG["праща"]["ammo"] == "камни для пращи")

print("\n=== B. слот выводится из вида, а не хранится вторым полем")
check("оружие, доспех и щит знают свои слоты",
      (S.item_slot("длинный меч"), S.item_slot("латы"), S.item_slot("щит"))
      == (S.SLOT_WEAPON, S.SLOT_ARMOR, S.SLOT_SHIELD))
check("верёвка, зелье и стрелы не надеваются",
      (S.item_slot("верёвка"), S.item_slot("зелье лечения"), S.item_slot("стрелы"))
      == ("", "", ""))
check("вещь вне каталога слота не получает", S.item_slot("корона короля") == "")
check("слотов ровно три и они перечислены одним кортежем",
      S.EQUIP_SLOTS == (S.SLOT_WEAPON, S.SLOT_ARMOR, S.SLOT_SHIELD))
# Поля slot в записях каталога быть НЕ должно: тогда вид и слот могли бы разойтись.
check("в записях каталога нет отдельного поля slot",
      not any("slot" in info for info in S.ITEM_CATALOG.values()),
      [name for name, info in S.ITEM_CATALOG.items() if "slot" in info])

print("\n=== C. надевание: один слот — одна вещь, вещь остаётся в сумке")
card = hero("длинный меч", "кожаный доспех", "щит", "верёвка")
result = S.equip_item(card, "длинный меч")
check("оружие надето, слот назван", result["ok"] and result["slot"] == S.SLOT_WEAPON,
      result)
check("надетая вещь ОСТАЛАСЬ в сумке: второго хранилища нет",
      "длинный меч" in S.inventory_names(card["inventory"]),
      S.inventory_names(card["inventory"]))
check("повторное надевание того же — отказ, а не молчаливый успех",
      S.equip_item(card, "длинный меч")["reason"] == S.EQUIP_ALREADY)
check("падежи понимаются: «кинжалом» находит кинжал",
      S.equip_item(hero("кинжал"), "кинжалом")["ok"])
S.equip_item(card, "кожаный доспех")
S.equip_item(card, "щит")
check("три слота заняты разными вещами",
      worn(card) == {S.SLOT_WEAPON: "длинный меч", S.SLOT_ARMOR: "кожаный доспех",
                     S.SLOT_SHIELD: "щит"}, worn(card))
check("верёвку надеть нельзя",
      S.equip_item(card, "верёвка")["reason"] == S.EQUIP_NOT_WEARABLE)
check("чего нет в сумке — надеть нельзя",
      S.equip_item(card, "латы")["reason"] == S.EQUIP_MISSING)
# Замена в слоте: второго доспеха на теле не бывает.
card["inventory"], _ = S.apply_items(card["inventory"], [{"add": True, "item": "кольчуга"}])
swap = S.equip_item(card, "кольчуга")
check("второй доспех ВЫТЕСНЯЕТ первый, а не встаёт рядом",
      swap["ok"] and swap["replaced"] == "кожаный доспех"
      and worn(card)[S.SLOT_ARMOR] == "кольчуга", (swap, worn(card)))
check("вытесненный доспех остался в сумке",
      "кожаный доспех" in S.inventory_names(card["inventory"]))

print("\n=== D. снятие: по названию и по имени слота")
off = S.unequip_item(card, "кольчуга")
check("снятие по названию", off["ok"] and off["slot"] == S.SLOT_ARMOR
      and not worn(card).get(S.SLOT_ARMOR), (off, worn(card)))
check("снятая вещь никуда не исчезла",
      "кольчуга" in S.inventory_names(card["inventory"]))
check("снятие по ИМЕНИ СЛОТА: игрок говорит и так",
      S.unequip_item(card, "щит")["ok"] and not worn(card).get(S.SLOT_SHIELD))
check("пустой слот снимать нечего",
      S.unequip_item(card, "доспех")["reason"] == S.EQUIP_NOT_WORN)
check("без аргумента снятие отказывает: надето может быть три вещи",
      S.unequip_item(card, "")["reason"] == S.EQUIP_NOT_WORN)
check("того, чего не надето, снять нельзя",
      S.unequip_item(card, "верёвка")["reason"] == S.EQUIP_NOT_WORN)

print("\n=== E. двуручное и щит не живут вместе")
# Порядок надевания решает, что случится, и это не произвол. Двуручное поверх щита —
# выбор ЯВНЫЙ и он про оружие, поэтому щит уходит. Щит поверх двуручного — отказ:
# оружие игрок выбрал сам, и подменять его выбор нельзя.
shield_first = hero("секира", "щит")
S.equip_item(shield_first, "щит")
dropped = S.equip_item(shield_first, "секира")
check("двуручное поверх щита СНИМАЕТ щит: выбор сделан явно и он про оружие",
      dropped["ok"] and dropped["dropped"] == "щит"
      and not worn(shield_first).get(S.SLOT_SHIELD), (dropped, worn(shield_first)))
check("снятый щит остался в сумке",
      "щит" in S.inventory_names(shield_first["inventory"]))
weapon_first = hero("секира", "щит")
S.equip_item(weapon_first, "секира")
refused = S.equip_item(weapon_first, "щит")
check("щит к уже надетому двуручному — отказ с указанием помехи",
      refused["reason"] == S.EQUIP_TWO_HANDED and refused["blocker"] == "секира",
      refused)
check("оружие игрока при этом не тронуто",
      worn(weapon_first)[S.SLOT_WEAPON] == "секира")
check("щит с ОДНОРУЧНЫМ оружием законен",
      S.equip_item(hero("длинный меч", "щит"), "щит")["ok"])
# Порча сейва: щит и двуручное вписаны руками. Чистка обязана развести их сама.
broken_save = hero("секира", "щит")
broken_save["equipped"] = {S.SLOT_WEAPON: "секира", S.SLOT_SHIELD: "щит"}
check("битый сейв со щитом при двуручном чинится чисткой",
      worn(broken_save) == {S.SLOT_WEAPON: "секира"}, worn(broken_save))

print("\n=== F. чистка слотов: слот ссылается на сумку и сверяется с ней")
gone = hero("длинный меч")
S.equip_item(gone, "длинный меч")
gone["inventory"], _ = S.apply_items(gone["inventory"],
                                     [{"add": False, "item": "длинный меч"}])
check("выброшенная вещь ВЫПАДАЕТ из слота сама: висящей ссылки не остаётся",
      worn(gone) == {}, worn(gone))
check("в слот доспеха нельзя вписать оружие даже правкой сейва",
      S.clean_equipped({S.SLOT_ARMOR: "длинный меч"},
                       ["длинный меч"]) == {}, "подмена вида")
check("мусор в слотах молча отбрасывается",
      S.clean_equipped({S.SLOT_WEAPON: 7, "карман": "латы", S.SLOT_ARMOR: ""},
                       ["латы"]) == {})
check("пустые слоты ОТСУТСТВУЮТ, а не хранят пустую строку",
      "" not in worn(hero("верёвка")).values() and worn(hero("верёвка")) == {})
# inventory=None — «сумку не проверяй»: так чистится состояние до приведения сумки.
check("без сумки чистка проверяет только вид вещи",
      S.clean_equipped({S.SLOT_ARMOR: "латы"}, None) == {S.SLOT_ARMOR: "латы"})
check("название приводится к тому, как оно ЛЕЖИТ в сумке",
      S.clean_equipped({S.SLOT_ARMOR: "латами"}, ["латы"]) == {S.SLOT_ARMOR: "латы"})

print("\n=== G. КД: правило доспеха 5e целиком")
# ЛОВ 14 даёт +2, ЛОВ 18 даёт +4 — на них и видно разницу категорий.
def with_dex(value, *bag, wear=()):
    card = hero(*bag, stats={"СИЛ": 16, "ЛОВ": value, "ТЕЛ": 12,
                             "ИНТ": 10, "МДР": 10, "ХАР": 10})
    for name in wear:
        S.equip_item(card, name)
    return card


check("без доспеха: 10 + вся Ловкость",
      S.armor_class(with_dex(18)) == 14, S.armor_class(with_dex(18)))
check("лёгкий доспех: база 11 + вся Ловкость (+4)",
      S.armor_class(with_dex(18, "кожаный доспех", wear=("кожаный доспех",))) == 15)
check("средний доспех: база 13, Ловкость обрезана до +2",
      S.armor_class(with_dex(18, "кольчужная рубаха",
                             wear=("кольчужная рубаха",))) == 15)
check("тяжёлый доспех: база 18, Ловкость НЕ считается вовсе",
      S.armor_class(with_dex(18, "латы", wear=("латы",))) == 18)
# Отрицательная Ловкость в тяжёлом доспехе тоже не считается: неповоротливость уже
# учтена базой, и вычитать её второй раз было бы двойным наказанием.
check("в латах отрицательная Ловкость не отнимает КД",
      S.armor_class(with_dex(6, "латы", wear=("латы",))) == 18,
      S.armor_class(with_dex(6, "латы", wear=("латы",))))
check("без доспеха отрицательная Ловкость КД снижает",
      S.armor_class(with_dex(6)) == 8, S.armor_class(with_dex(6)))
check("щит прибавляет +2 к любому варианту",
      S.armor_class(with_dex(14, "латы", "щит", wear=("латы", "щит"))) == 20
      and S.armor_class(with_dex(14, "щит", wear=("щит",))) == 14,
      (S.armor_class(with_dex(14, "латы", "щит", wear=("латы", "щит"))),
       S.armor_class(with_dex(14, "щит", wear=("щит",)))))
# Заклинание «Щит» — ДРУГОЙ источник, состояние на раунд, и с щитом в руке складывается:
# в 5e они тоже складываются.
spelled = with_dex(14, "щит", wear=("щит",))
S.add_condition(spelled, "Щит", 1)
check("заклинание «Щит» складывается со щитом в руке",
      S.armor_class(spelled) == 16, S.armor_class(spelled))
check("доспех в сумке, но НЕ надетый, КД не даёт",
      S.armor_class(with_dex(14, "латы")) == 12,
      S.armor_class(with_dex(14, "латы")))
# КД считается на ЧТЕНИИ, а не пишется в карточку: иначе снятый доспех продолжал бы
# защищать до следующей перезагрузки.
check("поля ac в карточке нет: КД выводится, а не хранится",
      "ac" not in S.new_player(), sorted(S.new_player()))

print("\n=== H. урон: формула из надетого оружия, хват решает код")
check("безоружный бьёт кулаком 1d4, а не мечом",
      S.unit_damage_formula(hero()) == S.PLAYER_WEAPON_DAMAGE == "1d4")
def armed(*bag, wear=()):
    card = hero(*bag)
    for name in wear:
        S.equip_item(card, name)
    return card


check("длинный меч без щита бьёт ДВУРУЧНОЙ формулой 1d10",
      S.unit_damage_formula(armed("длинный меч", wear=("длинный меч",))) == "1d10")
check("тот же меч со щитом бьёт одноручной 1d8",
      S.unit_damage_formula(armed("длинный меч", "щит",
                                  wear=("длинный меч", "щит"))) == "1d8")
check("двуручный меч всегда 2d6: универсальности у него нет",
      S.unit_damage_formula(armed("двуручный меч", wear=("двуручный меч",))) == "2d6")
check("булава без универсальности не меняется от щита",
      S.unit_damage_formula(armed("булава", wear=("булава",))) == "1d6"
      and S.unit_damage_formula(armed("булава", "щит", wear=("булава", "щит"))) == "1d6")
check("меч в сумке без надевания урона не даёт",
      S.unit_damage_formula(armed("двуручный меч")) == S.PLAYER_WEAPON_DAMAGE)
check("у врага своя формула, и снаряжение игрока её не касается",
      S.unit_damage_formula({"ac": 13, "damage": "1d12+3"}) == "1d12+3")
check("враг без формулы бьёт слабо, но не безвредно",
      S.unit_damage_formula({"ac": 13}) == S.UNIT_DEFAULT_DAMAGE == "1d4")

print("\n=== I. характеристика оружия: фехтовальное берёт ЛУЧШУЮ")
strong = {"СИЛ": 18, "ЛОВ": 10, "ТЕЛ": 12, "ИНТ": 10, "МДР": 10, "ХАР": 10}
nimble = {"СИЛ": 8, "ЛОВ": 18, "ТЕЛ": 12, "ИНТ": 10, "МДР": 10, "ХАР": 10}


def fighter(stats, *bag, wear=()):
    card = hero(*bag, stats=stats)
    for name in wear:
        S.equip_item(card, name)
    return card


check("обычное оружие в ближнем бою — от Силы",
      S.weapon_stat(fighter(nimble, "булава", wear=("булава",))) == "СИЛ")
check("дальнее оружие — от Ловкости",
      S.weapon_stat(fighter(strong, "длинный лук", wear=("длинный лук",)),
                    ranged=True) == "ЛОВ")
check("кинжал у ловкача считается от Ловкости",
      S.weapon_stat(fighter(nimble, "кинжал", wear=("кинжал",))) == "ЛОВ")
check("тот же кинжал у силача считается от Силы: берётся ЛУЧШАЯ",
      S.weapon_stat(fighter(strong, "кинжал", wear=("кинжал",))) == "СИЛ")
check("урон фехтовального идёт от той же характеристики, что попадание",
      S.damage_bonus(fighter(nimble, "кинжал", wear=("кинжал",))) == 4,
      S.damage_bonus(fighter(nimble, "кинжал", wear=("кинжал",))))
# Бонус попадания: обычному оружию по-прежнему None («считай по карточке»), потому что
# правило «ближний от СИЛ, дальний от ЛОВ» живёт в rules.CHECK_STATS и дублировать его
# в state нельзя. Число приходит ТОЛЬКО когда оружие меняет характеристику.
check("обычному оружию бонус попадания считает rules, а не state",
      S.unit_attack_bonus(fighter(nimble, "булава", wear=("булава",))) is None)
check("фехтовальное у ловкача отдаёт готовое число с владением",
      S.unit_attack_bonus(fighter(nimble, "кинжал", wear=("кинжал",)))
      == 4 + R.PROFICIENCY_BONUS,
      S.unit_attack_bonus(fighter(nimble, "кинжал", wear=("кинжал",))))
check("у врага прописанный бонус сильнее любого вывода",
      S.unit_attack_bonus({"ac": 13, "attack_bonus": 5}) == 5)
# Ноль — законный бонус врага, и подменять им «считай по карточке» нельзя.
check("нулевой бонус врага остаётся нулём, а не превращается в None",
      S.unit_attack_bonus({"ac": 13, "attack_bonus": 0}) == 0)

print("\n=== J. дальний бой: надетое сильнее слов, боеприпас обязателен")
check("надетый лук открывает дальний бой",
      S.player_ranged(armed("длинный лук", wear=("длинный лук",))))
check("надетый МЕЧ закрывает дальний бой, даже если лук лежит в сумке",
      not S.player_ranged(armed("длинный меч", "длинный лук", wear=("длинный меч",))),
      "явный выбор сильнее догадки")
check("лук в сумке без надетого оружия по-прежнему открывает выстрел",
      S.player_ranged(armed("длинный лук")), "вторая линия для вещей вне каталога")
check("трофейное оружие вне каталога узнаётся по слову",
      S.player_ranged(hero()) is False
      and S.player_ranged({"inventory": [{"name": "эльфийский лук", "uses": None}]}))
bowman = armed("длинный лук", "стрелы", wear=("длинный лук",))
ammo = S.weapon_ammo(bowman)
check("лук знает свой боеприпас и его количество",
      (ammo["needs"], ammo["have"]) == ("стрелы", S.AMMO_PACK), ammo)
empty = armed("длинный лук", wear=("длинный лук",))
check("без стрел лук честно говорит, что стрелять нечем",
      S.weapon_ammo(empty) == {"needs": "стрелы", "have": 0}, S.weapon_ammo(empty))
check("мечу боеприпас не нужен",
      S.weapon_ammo(armed("длинный меч", wear=("длинный меч",)))["needs"] == "")
check("праща требует камни, а не стрелы",
      S.weapon_ammo(armed("праща", "стрелы", wear=("праща",)))
      == {"needs": "камни для пращи", "have": 0})
check("досягаемость выстрела книжная, удара — одна клетка",
      S.attack_reach(bowman) == R.RANGED_REACH
      and S.attack_reach(armed("булава", wear=("булава",))) == R.MELEE_REACH)

print("\n=== K. скорость: тяжёлый доспех не по силам отнимает клетки")
weak = {"СИЛ": 10, "ЛОВ": 12, "ТЕЛ": 12, "ИНТ": 10, "МДР": 10, "ХАР": 10}
mighty = {"СИЛ": 15, "ЛОВ": 12, "ТЕЛ": 12, "ИНТ": 10, "МДР": 10, "ХАР": 10}
check("без доспеха скорость обычная",
      S.player_speed(hero()) == S.BATTLE_DEFAULT_SPEED == 6)
check("латы при Силе 10 отнимают две клетки",
      S.player_speed(fighter(weak, "латы", wear=("латы",)))
      == S.BATTLE_DEFAULT_SPEED - S.HEAVY_ARMOR_SPEED_PENALTY == 4)
check("латы при Силе 15 штрафа не дают: требование выполнено",
      S.player_speed(fighter(mighty, "латы", wear=("латы",))) == 6)
check("кольчуга требует Силу 13: при 10 штраф есть",
      S.player_speed(fighter(weak, "кольчуга", wear=("кольчуга",))) == 4)
check("средний доспех требований Силы не имеет",
      S.player_speed(fighter(weak, "чешуйчатый доспех",
                             wear=("чешуйчатый доспех",))) == 6)
# Нераспределённые характеристики штрафа не дают: «силы неизвестны» это не «силы нет».
blank = hero("латы")
blank["stats"] = {}
S.equip_item(blank, "латы")
check("нераспределённые характеристики штрафа НЕ дают: ложный хуже отсутствующего",
      S.player_speed(blank) == 6, S.player_speed(blank))
check("доспех в сумке скорость не отнимает",
      S.player_speed(fighter(weak, "латы")) == 6)

print("\n=== L. /use снаряжением НЕ работает: у него другая команда")
res = S.use_inventory(armed("длинный меч", wear=("длинный меч",)), "длинный меч")
check("оружие нельзя «использовать»: отказ с кодом needs_equip",
      not res["ok"] and res["reason"] == S.ITEM_NEEDS_EQUIP
      and res["slot"] == S.SLOT_WEAPON, res)
check("доспех тоже надевают, а не применяют",
      S.use_inventory(hero("латы"), "латы")["reason"] == S.ITEM_NEEDS_EQUIP)
check("боеприпас не применяется вовсе: его тратит выстрел",
      S.use_inventory(hero("стрелы"), "стрелы")["reason"] == S.ITEM_NOT_USABLE)
check("зелье применяется по-прежнему",
      S.use_inventory(dict(hero("зелье лечения"), hp=5), "зелье")["ok"])
# Молчаливая деградация в tool была бы ХУЖЕ отказа: «Аня использует меч» без единого
# следствия — ровно тот диссонанс, против которого сделан этап.
check("снаряжение не деградирует в tool молча",
      S.item_kind(S.item_info("латы")) == S.ITEM_ARMOR != S.ITEM_TOOL)

print("\n=== M. видимость: надетое видно, сумка нет")
seen = armed("длинный меч", "кожаный доспех", "щит", "верёвка", "зелье лечения",
             wear=("длинный меч", "кожаный доспех", "щит"))
check("оружие и доспех НЕ попадают в «на виду»: код за них считает",
      S.visible_items(seen) == ["верёвка"], S.visible_items(seen))
check("надетое видно отдельным списком, и порядок слотов фиксирован",
      S.worn_items(seen) == ["длинный меч", "кожаный доспех", "щит"],
      S.worn_items(seen))
check("надетое строкой для промпта",
      S.worn_line(seen) == "длинный меч, кожаный доспех, щит", S.worn_line(seen))
check("ненадетое оружие НЕ видно: меч в мешке прохожему не виден",
      S.worn_items(armed("двуручный меч")) == [],
      S.worn_items(armed("двуручный меч")))
check("критерий item_visible не изменился: tool без зарядов",
      S.item_visible("верёвка") and not S.item_visible("зелье лечения")
      and not S.item_visible("длинный меч") and not S.item_visible("латы"))
card_text = P.players_block({"Аня": seen})
check("в промпте стоит метка «надето» с названиями",
      "надето: длинный меч, кожаный доспех, щит" in card_text, card_text)
check("КД и формулы урона в промпте НЕТ: их считает код",
      "1d8" not in card_text and "КД" not in card_text, card_text)
check("метка «на виду» осталась отдельной от «надето»",
      "на виду: верёвка" in card_text, card_text)
check("у безоружного метки «надето» нет вовсе",
      "надето" not in P.players_block({"Аня": hero("верёвка")}))
check("ROLE запрещает рассказчику переодевать персонажей",
      "надето" in P.ROLE and "переодевай" in P.ROLE)

print("\n=== N. сервер: команды /equip, /unequip, /gear")


async def scenario():
    srv, w = server("Аня", "Борис")
    anya = w["Аня"]
    player = srv.state["players"]["Аня"]
    player["inventory"], _ = S.apply_items(
        player["inventory"], [{"add": True, "item": name}
                              for name in ("длинный меч", "латы", "щит", "верёвка",
                                           "длинный лук", "стрелы")])
    player["stats"] = {"СИЛ": 16, "ЛОВ": 14, "ТЕЛ": 12, "ИНТ": 10, "МДР": 10, "ХАР": 10}
    await srv.equip_cmd(anya, "Аня", "длинный меч")
    check("надевание объявлено ВСЕМ: снаряжение видно со стороны",
          "Аня берёт: длинный меч" in anya.texts()
          and "Аня берёт" in w["Борис"].texts(), anya.texts())
    check("в объявлении сразу видны новые числа",
          "КД 12" in anya.texts() and "1d10" in anya.texts(), anya.texts())
    anya.sent.clear()
    await srv.equip_cmd(anya, "Аня", "щит")
    check("щит с одноручным мечом надевается, урон падает до одноручного",
          "1d8" in anya.texts() and "КД 14" in anya.texts(), anya.texts())
    anya.sent.clear()
    await srv.equip_cmd(anya, "Аня", "латы")
    check("латы дали КД 18 и не сложились с Ловкостью",
          "КД 20" in anya.texts(), anya.texts())
    anya.sent.clear()
    await srv.equip_cmd(anya, "Аня", "верёвка")
    check("верёвку надеть нельзя: отказ игроку, а не общее объявление",
          anya.of("error") and "не надевается" in anya.texts(), anya.texts())
    anya.sent.clear()
    await srv.equip_cmd(anya, "Аня", "")
    check("без аргумента подсказан список надеваемого",
          "Надеть можно" in anya.texts() and "длинный лук" in anya.texts(),
          anya.texts())
    anya.sent.clear()
    await srv.unequip_cmd(anya, "Аня", "доспех")
    check("снятие по имени слота работает и объявлено",
          "убирает латы" in anya.texts() and "КД 14" in anya.texts(), anya.texts())
    anya.sent.clear()
    await srv.unequip_cmd(anya, "Аня", "латы")
    check("повторное снятие отказано",
          anya.of("error") and "нечего снимать" in anya.texts(), anya.texts())
    report = srv.gear_report("Аня")
    check("/gear печатает слоты, КД, урон и скорость",
          "оружие: длинный меч" in report and "доспех: пусто" in report
          and "КД 14" in report and "урон 1d8" in report and "скорость 6" in report,
          report)
    # Лук со стрелами: /gear обязан показать боеприпас, потому что от него зависит,
    # можно ли вообще стрелять.
    await srv.equip_cmd(anya, "Аня", "длинный лук")
    check("двуручный лук снял щит сам",
          not S.worn_name(srv.state["players"]["Аня"], S.SLOT_SHIELD),
          S.worn_items(srv.state["players"]["Аня"]))
    check("/gear показал боеприпас с остатком",
          "стрелы, осталось 20" in srv.gear_report("Аня"), srv.gear_report("Аня"))
    srv.state["players"]["Аня"]["inventory"], _ = S.apply_items(
        srv.state["players"]["Аня"]["inventory"],
        [{"add": False, "item": "стрелы"}] * 20)
    check("без стрел /gear прямо говорит, что стрелять нечем",
          "стрелять нечем" in srv.gear_report("Аня"), srv.gear_report("Аня"))

    print("\n=== O. состояние по проводу: worn, slot, equipped, подписи")
    view = srv.state_for("Аня")
    check("надетое приезжает строкой в карточке игрока",
          "длинный лук" in (view["players"]["Аня"].get("worn") or ""),
          view["players"]["Аня"].get("worn"))
    check("КД в карточке считается сервером и учитывает доспех",
          view["players"]["Аня"]["ac"] == S.armor_class(srv.state["players"]["Аня"]))
    check("чужое надетое ВИДНО, в отличие от сумки",
          "worn" in view["players"]["Борис"], sorted(view["players"]["Борис"]))
    bow = next(entry for entry in view["inventory"] if entry["name"] == "длинный лук")
    check("в записи сумки приехали слот и признак надетого",
          bow["slot"] == S.SLOT_WEAPON and bow["equipped"] is True, bow)
    check("подпись оружия собрана сервером готовой строкой",
          "1d8" in bow["damage_text"] and "нужны стрелы" in bow["damage_text"]
          and "двуручное" in bow["damage_text"], bow["damage_text"])
    plate = next(entry for entry in view["inventory"] if entry["name"] == "латы")
    check("подпись доспеха объясняет и Ловкость, и требование Силы",
          "КД 18" in plate["ac_text"] and "Ловкость не считается" in plate["ac_text"]
          and "Сила 15" in plate["ac_text"], plate["ac_text"])
    rope = next(entry for entry in view["inventory"] if entry["name"] == "верёвка")
    check("у обычной вещи слот пуст, а боевых подписей нет",
          rope["slot"] == "" and rope["damage_text"] == "" and rope["ac_text"] == "",
          rope)

    print("\n=== P. бой: выстрел без стрел запрещён и не тратит действие")
    srv, w = server("Аня")
    anya = w["Аня"]
    player = srv.state["players"]["Аня"]
    player["stats"] = {"СИЛ": 16, "ЛОВ": 14, "ТЕЛ": 12, "ИНТ": 10, "МДР": 10, "ХАР": 10}
    player["inventory"], _ = S.apply_items(player["inventory"],
                                           [{"add": True, "item": "длинный лук"}])
    S.equip_item(player, "длинный лук")
    srv.state["battle"] = {"active": True, "ready": True, "width": 15, "height": 15,
                           "walls": [], "terrain": {},
                           "units": {"Аня": {"pos": [1, 7], "speed": 6, "is_player": True},
                                     "Гоблин": {"pos": [7, 7], "speed": 6,
                                                "is_player": False, "hp": 60,
                                                "max_hp": 60,
                                                "ac": 13, "attack_bonus": 3,
                                                "damage": "1d6"}}}
    await srv.attack_cmd(anya, "Аня", "Гоблин")
    check("выстрел без стрел отклонён и назвал, чего не хватает",
          anya.of("error") and "Стрелять нечем" in anya.texts()
          and "стрелы" in anya.texts(), anya.texts())
    check("действие при отказе НЕ потрачено: игрок ещё может ударить",
          "Аня" not in srv.acted_this_round, srv.acted_this_round)
    player["inventory"], _ = S.apply_items(player["inventory"],
                                           [{"add": True, "item": "стрелы"}])
    anya.sent.clear()
    await srv.attack_cmd(anya, "Аня", "Гоблин")
    check("со стрелами выстрел прошёл",
          not anya.of("error") and "выстрел" in anya.texts(), anya.texts())
    left = S.weapon_ammo(player)
    check("выстрел потратил РОВНО одну стрелу, попал он или нет",
          left["have"] == S.AMMO_PACK - 1, left)
    # Промах тоже уносит стрелу: расход на выстрел, а не на попадание.
    srv.acted_this_round.clear()
    before = S.weapon_ammo(player)["have"]
    await srv.attack_cmd(anya, "Аня", "Гоблин")
    check("второй выстрел снова уменьшил запас",
          S.weapon_ammo(player)["have"] == before - 1, S.weapon_ammo(player))

    print("\n=== Q. скорость на карте догоняет доспех в тот же миг")
    srv, w = server("Аня")
    anya = w["Аня"]
    player = srv.state["players"]["Аня"]
    player["stats"] = {"СИЛ": 10, "ЛОВ": 12, "ТЕЛ": 12, "ИНТ": 10, "МДР": 10, "ХАР": 10}
    player["inventory"], _ = S.apply_items(player["inventory"],
                                           [{"add": True, "item": "латы"}])
    srv.state["battle"] = {"active": True, "ready": True, "width": 15, "height": 15,
                           "walls": [], "terrain": {},
                           "units": {"Аня": {"pos": [1, 7], "speed": 6,
                                             "is_player": True}}}
    await srv.equip_cmd(anya, "Аня", "латы")
    check("латы не по силам сразу урезали скорость юнита на карте",
          srv.state["battle"]["units"]["Аня"]["speed"] == 4,
          srv.state["battle"]["units"]["Аня"]["speed"])
    await srv.unequip_cmd(anya, "Аня", "латы")
    check("снятие вернуло скорость",
          srv.state["battle"]["units"]["Аня"]["speed"] == 6,
          srv.state["battle"]["units"]["Аня"]["speed"])
    check("скорость врага чужим карточкам не подчиняется",
          S.sync_unit_speeds({"battle": {"units": {"Гоблин": {"speed": 6,
                                                             "is_player": False}}},
                              "players": {}}) == [])


asyncio.run(scenario())

print("\n=== R. сейв: слоты переживают загрузку и чинятся по сумке")
fresh = S.normalize({"players": {"Аня": {}}})["players"]["Аня"]
check("новый игрок получает стартовый набор с оружием и доспехом",
      set(S.inventory_names(fresh["inventory"])) == set(S.STARTER_ITEMS),
      S.inventory_names(fresh["inventory"]))
check("стартовое снаряжение сразу НАДЕТО: иначе первый бой шёл бы кулаками",
      worn(fresh) == {S.SLOT_WEAPON: "короткий меч",
                      S.SLOT_ARMOR: "кожаный доспех"}, worn(fresh))
check("у нового игрока урон и КД от снаряжения, а не константы",
      S.unit_damage_formula(fresh) == "1d6" and S.armor_class(fresh) == 11,
      (S.unit_damage_formula(fresh), S.armor_class(fresh)))
saved = json.loads(json.dumps({"players": {"Аня": dict(
    S.new_player(), inventory=[{"name": "латы", "uses": None}],
    equipped={S.SLOT_ARMOR: "латы"})}}))
loaded = S.normalize(saved)["players"]["Аня"]
check("надетое переживает загрузку сейва",
      worn(loaded) == {S.SLOT_ARMOR: "латы"}, worn(loaded))
orphan = S.normalize({"players": {"Аня": dict(
    S.new_player(), inventory=[{"name": "верёвка", "uses": None}],
    equipped={S.SLOT_ARMOR: "латы", S.SLOT_WEAPON: "секира"})}})["players"]["Аня"]
check("слот на вещь, которой нет в сумке, чистится при загрузке",
      worn(orphan) == {}, worn(orphan))
check("мусор вместо словаря слотов не роняет загрузку",
      S.normalize({"players": {"Аня": dict(S.new_player(),
                                           equipped="латы")}})["players"]["Аня"]
      ["equipped"] == {})
# Старый сейв (до этапа 25) поля equipped не знал вовсе — и это НЕ повод выдавать
# стартовый набор заново: сумка у персонажа уже есть.
old = S.normalize({"players": {"Аня": {"inventory": [{"name": "верёвка", "uses": None}],
                                       "gold": 5}}})["players"]["Аня"]
check("сейв без поля equipped получает пустые слоты, а не новый набор",
      old["equipped"] == {} and S.inventory_names(old["inventory"]) == ["верёвка"],
      (old["equipped"], S.inventory_names(old["inventory"])))
check("скорость юнитов игроков синхронизируется при загрузке",
      S.normalize({"players": {"Аня": dict(
          S.new_player(), stats={"СИЛ": 8, "ЛОВ": 10, "ТЕЛ": 10, "ИНТ": 10,
                                 "МДР": 10, "ХАР": 10},
          inventory=[{"name": "латы", "uses": None}],
          equipped={S.SLOT_ARMOR: "латы"})},
          "battle": {"active": True, "width": 15, "height": 15, "walls": [],
                     "terrain": {},
                     "units": {"Аня": {"pos": [1, 1], "speed": 6,
                                       "is_player": True}}}})
      ["battle"]["units"]["Аня"]["speed"] == 4)

print("\n=== S. структурные инварианты: слот правят только свои функции")
# Область — ВЕСЬ пакет через реестр: этап 36 увёз слоты и каталог в dnd/content/items.py,
# и проверка по кортежу («state.py», «server.py») с этого дня охраняла бы два файла
# вместо правила.

# Слот заполняется ТОЛЬКО через equip_item/unequip_item и чинится clean_equipped.
# Иначе очередная команда однажды впишет вещь напрямую, и КД, урон и скорость разойдутся
# с тем, что лежит в сумке, — та же болезнь, от которой лечили inventory и gold.
#
# set_size добавлен шагом 3 и по той же причине, что normalize: смена мерки СНИМАЕТ
# доспех не по размеру, и это чистка слотов, а не второй путь надевания — она ничего
# не надевает и ходит через тот же clean_equipped.
ALLOWED_EQUIP = {"equip_item", "unequip_item", "clean_equipped", "normalize",
                 "new_player", "set_size"}
offenders = []
for module, tree in SRC.trees():
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if node.name in ALLOWED_EQUIP:
            continue
        for inner in ast.walk(node):
            targets = list(inner.targets) if isinstance(inner, ast.Assign) else (
                [inner.target] if isinstance(inner, (ast.AugAssign, ast.AnnAssign)) else [])
            for target in targets:
                if isinstance(target, ast.Subscript) \
                        and isinstance(target.slice, ast.Constant) \
                        and target.slice.value == "equipped":
                    offenders.append(f"{module}:{inner.lineno} в {node.name}")
check("слоты правят только equip_item и unequip_item", offenders == [], offenders)
probe = ast.parse('def f(p):\n    p["equipped"] = {}\n')
check("сама проверка слотов работоспособна",
      any(isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Subscript)
          and n.targets[0].slice.value == "equipped" for n in ast.walk(probe)))

tree = SRC.tree("dnd/server.py")
by_name = {node.name: node for node in ast.walk(tree)
           if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}


def calls_of(func_name):
    node = by_name.get(func_name)
    return {inner.func.id if isinstance(inner.func, ast.Name) else
            (inner.func.attr if isinstance(inner.func, ast.Attribute) else "")
            for inner in ast.walk(node) if isinstance(inner, ast.Call)} if node else set()


check("equip_cmd ходит через equip_item и синхронизирует скорость",
      {"equip_item", "sync_unit_speeds"} <= calls_of("equip_cmd"),
      sorted(calls_of("equip_cmd")))
check("unequip_cmd ходит через unequip_item и синхронизирует скорость",
      {"unequip_item", "sync_unit_speeds"} <= calls_of("unequip_cmd"),
      sorted(calls_of("unequip_cmd")))
# Боеприпас тратится ЕДИНСТВЕННЫМ путём расхода зарядов — тем же, что у зелья.
check("выстрел тратит боеприпас через spend_item, а не своей арифметикой",
      {"weapon_ammo", "spend_item"} <= calls_of("attack_cmd"),
      sorted(calls_of("attack_cmd")))
# КД считается в ОДНОМ месте. Если второе появится, «10 +» всплывёт вне armor_class.
# Область поиска — весь пакет: с этапа 36 поле dex_max описано в dnd/content/items.py, и
# новый счёт КД мог бы поселиться там же. Записи каталога под проверку не попадают: она
# смотрит ВНУТРЬ функций, а ITEM_CATALOG — присваивание верхнего уровня.
# armor_ac_text в сервере разрешён поимённо: он не считает КД, а печатает игроку словами
# «ЛОВ не выше +2» из записи доспеха. Это вывод, а не арифметика, и обходить его через
# armor_class нечем — тот возвращает одно число.
AC_READERS = ("armor_class", "armor_ac_text")
extra_ac = [f"{module}:{node.lineno}"
            for module, tree in SRC.trees()
            for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name not in AC_READERS
            and any(isinstance(inner, ast.Constant) and inner.value == "dex_max"
                    for inner in ast.walk(node))]
check("правило Ловкости в доспехе читается только в armor_class", extra_ac == [],
      extra_ac)
check("и сам счёт КД в пакете один", SRC.defs("armor_class") == 1,
      SRC.defs("armor_class"))

print("\n=== T. клиент: подписи, протокол и никакого каталога")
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
check("клиент и сервер на одном протоколе",
      client_consts.get("CLIENT_PROTO") == PROTO_VERSION >= 23,
      (client_consts.get("CLIENT_PROTO"), PROTO_VERSION))
actions = client_consts.get("ITEM_ACTIONS") or {}
check("у каждого вида, включая снаряжение, есть подпись пункта меню",
      set(S.ITEM_KINDS) <= set(actions), sorted(set(S.ITEM_KINDS) - set(actions)))
check("оружие, доспех и щит подписаны ОДИНАКОВО: поступок один",
      actions.get("weapon") == actions.get("armor") == actions.get("shield") == "Надеть",
      {k: actions.get(k) for k in ("weapon", "armor", "shield")})
check("боеприпас честно говорит, что не применяется",
      "ельзя" in str(actions.get("ammo")), actions.get("ammo"))
check("клиент шлёт /equip и /unequip, а не правит слоты сам",
      "/equip {name}" in client_source and "/unequip {name}" in client_source)
# Инвариант 2: числа и правила снаряжения в клиенте не живут.
for token in ("dex_max", "ac_bonus", "versatile", "two_handed", "HEAVY_ARMOR"):
    check(f"копии правила «{token}» в клиенте нет", token not in client_source)
check("клиент по-прежнему не импортирует dnd",
      not any(str(getattr(node, "module", "") or "").startswith("dnd")
              or any(alias.name.startswith("dnd") for alias in getattr(node, "names", []))
              for node in ast.walk(client_tree)
              if isinstance(node, (ast.Import, ast.ImportFrom))))

print("\n=== U. таблица команд знает новые команды")
for keyword in ("/equip", "/unequip", "/gear"):
    check(f"{keyword} есть в таблице", keyword in COMMAND_META, sorted(COMMAND_META))
    check(f"{keyword} упомянут в справке", keyword in HELP_TEXT, keyword)
check("надеть и снять — поступок: без сознания запрещены",
      COMMAND_META["/equip"] is False and COMMAND_META["/unequip"] is False,
      (COMMAND_META["/equip"], COMMAND_META["/unequip"]))
check("/gear только смотрит и разрешён лежачему, как /inv",
      COMMAND_META["/gear"] is True and COMMAND_META["/inv"] is True)

print()
if bad:
    print(f"ПРОВАЛЫ ({len(bad)}):")
    for name in bad:
        print("  - " + name)
    sys.exit(1)
print("Все проверки этапа 25 (шаг 1) зелёные.")


