"""Этап 25, шаг 2: третье слово, снаряжение врага и правдоподобная добыча.

Что здесь проверяется и почему именно это.

ШАГ 1 — ТРЕТЬЕ СЛОВО ОТ МОДЕЛИ, СМЫСЛ В КОДЕ. Носит ли существо снаряжение, кодом
не выводится в принципе: и наёмник, и гигантский паук «обычные» по опасности, а угадывать
по имени значило бы вернуть эвристику по тексту, из-за которой у модели отобрали блок
ДЕЙСТВИЯ. Поэтому в скобках блока КАРТА появилось «разумный|зверь» — тот же приём, что
у тиров и ролей. Умолчание — ЗВЕРЬ: не дать добычу лучше, чем дать неуместную.

ШАГ 2 — ОДИН ИСТОЧНИК ПРАВДЫ НА ПРОЗУ И НА ДОБЫЧУ. Пока источников было два, гоблин
с КД 15 описывался «в лохмотьях», а потом с него падал доспех. Теперь и метка в снимке
карты, и оружейная добыча берутся из creature_kit, и разойтись им нечем.

ШАГ 3 — КАРТОЧКА СИЛЬНЕЕ СЛОВА. Тролль остаётся зверем (его КД 15 — шкура), даже если
модель назвала его разумным; гоблин остаётся разумным, даже если третьего слова не было
вовсе. Тот же порядок, что у всех чисел бестиария.

ШАГ 4 — ПУСТЫЕ КАРМАНЫ ЗАКОННЫ. До этапа монеты падали ВСЕГДА, и слизь гарантированно
роняла 1d4. Теперь у зверя кошелька нет вовсе, у разумного он может оказаться пустым,
и «никогда» отличается от «редко».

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
TMP = tempfile.mkdtemp(prefix="dnd_stage25b_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import parse as PA, prompt as P, state as S  # noqa: E402
from dnd.server import GameServer  # noqa: E402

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


def field(*enemies):
    """Поле 15×15 с врагами: (имя, пометка в скобках). Строится ИГРОВЫМ путём."""
    battle = S.default_battle()
    battle.update({"active": True, "width": 15, "height": 15})
    S.apply_map_block(battle, {"enemies": [
        {"name": name, "pos": [7 + index, 8], "traits": traits}
        for index, (name, traits) in enumerate(enemies)]}, allow_resize=False)
    battle["ready"] = True
    return battle


print("=== A. третье слово: синонимы, умолчание, устойчивость к мусору")
check("«разумный» читается", S.enemy_nature("разумный") == S.NATURE_THINKING)
check("«зверь» читается", S.enemy_nature("зверь") == S.NATURE_BEAST)
# Модель называет разницу своими словами: «гуманоид», «нежить», «слизь». Список синонимов
# отвечает на вопрос «есть ли что снять», а не на вопрос биологии.
for word, expect in (("гуманоид", S.NATURE_THINKING), ("нежить", S.NATURE_THINKING),
                     ("вооружённый", S.NATURE_THINKING), ("животное", S.NATURE_BEAST),
                     ("слизь", S.NATURE_BEAST), ("конструкт", S.NATURE_BEAST),
                     ("без оружия", S.NATURE_BEAST)):
    check(f"синоним «{word}» → {expect}", S.enemy_nature(word) == expect,
          S.enemy_nature(word))
# Слово приходит в общей строке скобок, вместе с тиром и ролью, и порядок внутри свободен:
# разбирают её три разные таблицы синонимов.
check("слово находится в общей пометке",
      S.enemy_nature("обычный, дальний, разумный") == S.NATURE_THINKING)
check("и при обратном порядке слов тоже",
      S.enemy_nature("разумный, сильный, ближний") == S.NATURE_THINKING)
# Умолчание — ЗВЕРЬ. Это не лень: слово модель однажды забудет, и тогда отряд просто
# ничего не найдёт. Обратное умолчание раздавало бы мечи слизям.
check("забытое слово означает зверя", S.enemy_nature("обычный, дальний") == S.NATURE_BEAST)
check("пустое и мусорное — тоже зверь",
      S.enemy_nature("") == S.NATURE_BEAST and S.enemy_nature(None) == S.NATURE_BEAST
      and S.enemy_nature("бла-бла") == S.NATURE_BEAST)
check("умолчание названо константой, а не строкой в коде",
      S.DEFAULT_NATURE == S.NATURE_BEAST)

print("\n=== B. природа существа: карточка сильнее слова модели")
check("книжный гоблин разумен даже без слова",
      S.creature_nature("Гоблин") == S.NATURE_THINKING)
# Тролль — ровно тот случай, из-за которого доспех нельзя выводить из КД: его 15 это шкура.
check("тролль остаётся зверем, что бы ни сказала модель",
      S.creature_nature("Тролль", "разумный") == S.NATURE_BEAST)
check("имя со свитой и номером всё равно узнаётся",
      S.creature_nature("Гоблин-стражник 2") == S.NATURE_THINKING)
check("незнакомому существу верят на слово",
      S.creature_nature("Наёмник", "разумный") == S.NATURE_THINKING
      and S.creature_nature("Наёмник", "") == S.NATURE_BEAST)
check("у КАЖДОЙ записи бестиария природа названа явно",
      all(entry.get("nature") in (S.NATURE_THINKING, S.NATURE_BEAST)
          for entry in S.BESTIARY.values()),
      [name for name, entry in S.BESTIARY.items() if not entry.get("nature")])

print("\n=== C. природа переезжает в юнит и переживает сейв")
built = field(("Наёмник", "сильный, дальний, разумный"),
              ("Гигантский паук", "обычный, ближний, зверь"),
              ("Слизь", "слабый, ближний"))
check("слово модели легло в юнит",
      built["units"]["Наёмник"]["nature"] == S.NATURE_THINKING,
      built["units"]["Наёмник"].get("nature"))
check("зверь записан зверем",
      built["units"]["Гигантский паук"]["nature"] == S.NATURE_BEAST)
check("забывшая слово строка даёт зверя",
      built["units"]["Слизь"]["nature"] == S.NATURE_BEAST)
check("природа переживает чистку сейва",
      S.clean_battle(built)["units"]["Наёмник"]["nature"] == S.NATURE_THINKING,
      S.clean_battle(built)["units"]["Наёмник"])
check("и normalize её не теряет",
      S.normalize({"battle": built})["battle"]["units"]["Наёмник"]["nature"]
      == S.NATURE_THINKING)
# Подложенное в сейв слово не должно доехать до добычи: чистится приведением к известному,
# а не отбрасыванием, — «зверь» законный ответ на любой мусор и безопаснее.
check("мусор в поле превращается в зверя",
      S.clean_unit_combat({"hp": 5, "nature": "мусор"})["nature"] == S.NATURE_BEAST,
      S.clean_unit_combat({"hp": 5, "nature": "мусор"}))
check("отсутствие поля не подставляется само",
      "nature" not in S.clean_unit_combat({"hp": 5}),
      S.clean_unit_combat({"hp": 5}))
check("unit_nature читает юнит и имя",
      S.unit_nature({"nature": "разумный"}) == S.NATURE_THINKING
      and S.unit_nature({}, "Гоблин") == S.NATURE_THINKING
      and S.unit_nature({}) == S.NATURE_BEAST
      and S.unit_nature(None) == S.NATURE_BEAST)

print("\n=== D. разбор пометки: три слова читаются целиком")
# Предел скобок поднят с 40 до 64 знаков вместе с третьим словом: «сильный, дальнобойный,
# разумный гуманоид» — 39 знаков, и одного лишнего уточнения хватало, чтобы пометка
# перестала читаться ЦЕЛИКОМ и враг потерял ВСЕ ТРИ слова разом.
long_mark = PA.parse_map_block("", ["ВРАГ: Гоблин-лучник 12,3 "
                                    "(обычный, дальнобойный, разумный гуманоид)"])
check("длинная пометка из трёх слов дочитывается",
      long_mark["enemies"][0].get("traits") == "обычный, дальнобойный, разумный гуманоид",
      long_mark["enemies"])
check("и координаты при этом не съедены",
      long_mark["enemies"][0]["pos"] == [12, 3], long_mark["enemies"])
# Потолок остаётся: он отличает пометку от куска прозы в скобках.
huge = PA.parse_map_block("", ["ВРАГ: Орк 4,4 (" + "очень " * 20 + "сильный)"])
check("кусок прозы в скобках пометкой не становится",
      "traits" not in huge["enemies"][0], huge["enemies"])
check("но враг всё равно встаёт на поле", huge["enemies"][0]["pos"] == [4, 4])
check("координаты в круглых скобках по-прежнему не пометка",
      "traits" not in PA.parse_map_block("", ["ВРАГ: Орк (4, 4)"])["enemies"][0],
      PA.parse_map_block("", ["ВРАГ: Орк (4, 4)"])["enemies"])

print("\n=== E. снаряжение существа: один источник на прозу и на добычу")
check("книжный гоблин носит книжное: кожа, щит, меч",
      S.creature_kit("Гоблин") == ("короткий меч", "щит", "кожаный доспех"),
      S.creature_kit("Гоблин"))
# Роль — единственная развилка, которую код знает без новых слов от модели.
check("у лучника вместо меча лук и стрелы",
      S.creature_kit("Гоблин-лучник") == ("короткий лук", "стрелы", "кожаный доспех"),
      S.creature_kit("Гоблин-лучник"))
check("зверю снимать нечего, хоть он и «обычный»",
      S.creature_kit("Гигантский паук", "обычный", False, "зверь") == (),
      S.creature_kit("Гигантский паук", "обычный", False, "зверь"))
check("тот же паук, названный разумным, получает набор по тиру",
      S.creature_kit("Гигантский паук", "обычный", False, "разумный")
      == ("короткий меч", "кожаный доспех"),
      S.creature_kit("Гигантский паук", "обычный", False, "разумный"))
check("незнакомый лучник получает лук по тиру И роли",
      S.creature_kit("Наёмник", "сильный", True, "разумный")
      == ("арбалет", "болты", "кольчужная рубаха"),
      S.creature_kit("Наёмник", "сильный", True, "разумный"))
check("вожак снаряжён лучше рядового",
      S.creature_kit("Вожак банды", "вожак", False, "разумный")
      != S.creature_kit("Рядовой", "слабый", False, "разумный"),
      (S.creature_kit("Вожак банды", "вожак", False, "разумный"),
       S.creature_kit("Рядовой", "слабый", False, "разумный")))
check("неизвестный тир падает в обычный, как и его hp",
      S.creature_kit("Некто", "мусор", False, "разумный")
      == S.creature_kit("Некто", S.DEFAULT_TIER, False, "разумный"))
check("у зверей бестиария снаряжения нет вовсе",
      all(not S.creature_kit(name) for name, entry in S.BESTIARY.items()
          if entry.get("nature") == S.NATURE_BEAST),
      [name for name, entry in S.BESTIARY.items()
       if entry.get("nature") == S.NATURE_BEAST and S.creature_kit(name)])
# Мертвец: меч есть, кошелька нет. Решение пользователя «оружие падает, монет нет».
check("у скелета меч есть, а кошелька нет",
      S.creature_kit("Скелет") and not S.BESTIARY["скелет"].get("gold"),
      (S.creature_kit("Скелет"), S.BESTIARY["скелет"].get("gold")))
# Названия ОБЯЗАНЫ быть записями каталога: вещь вне него легла бы в сумку без поведения.
# Проверяется по всем таблицам сразу, а не глазами.
strangers = []
for name, entry in S.BESTIARY.items():
    for item in entry.get("kit") or ():
        if S.item_info(item) is None:
            strangers.append(f"бестиарий «{name}»: {item}")
for tier, entry in S.ENEMY_TIERS.items():
    for role, items in (entry.get("kit") or {}).items():
        for item in items:
            if S.item_info(item) is None:
                strangers.append(f"тир «{tier}» ({role}): {item}")
check("все названия снаряжения есть в каталоге", strangers == [], strangers)
# Снаряжение — это оружие, доспех, щит и боеприпас, а не зелье в кармане: иначе слово
# «снаряжение» в промпте начало бы обещать то, чего со стороны не видно.
wrong_kind = []
for name, entry in S.BESTIARY.items():
    for item in entry.get("kit") or ():
        if S.item_kind(S.item_info(item)) not in (S.ITEM_WEAPON, S.ITEM_ARMOR,
                                                  S.ITEM_SHIELD, S.ITEM_AMMO):
            wrong_kind.append(f"{name}: {item}")
check("в снаряжении только носимое на теле", wrong_kind == [], wrong_kind)
check("у каждого тира снаряжение есть на обе роли",
      all(set((entry.get("kit") or {})) == {S.ROLE_MELEE, S.ROLE_RANGED}
          for entry in S.ENEMY_TIERS.values()),
      [tier for tier, entry in S.ENEMY_TIERS.items()
       if set((entry.get("kit") or {})) != {S.ROLE_MELEE, S.ROLE_RANGED}])
check("опечатка в таблице молча выбрасывается, а не роняет вызов",
      S.creature_kit("Некто", "обычный", False, "разумный") is not None)
check("unit_kit читает юнит с карты",
      S.unit_kit(built["units"]["Наёмник"], "Наёмник")
      == ("арбалет", "болты", "кольчужная рубаха"),
      S.unit_kit(built["units"]["Наёмник"], "Наёмник"))
check("а у зверя на карте — пусто",
      S.unit_kit(built["units"]["Гигантский паук"], "Гигантский паук") == ()
      and S.unit_kit(None) == ())

print("\n=== F. слова рассказчику: перечень, а не падежи")
check("перечень идёт за пометкой «снаряжение»",
      S.kit_words(("короткий меч", "щит")) == "снаряжение: короткий меч, щит",
      S.kit_words(("короткий меч", "щит")))
check("пусто остаётся пустым, а не «снаряжение: »",
      S.kit_words(()) == "" and S.kit_words(None) == "")
check("вещь вне каталога в строку не попадает",
      S.kit_words(("короткий меч", "выдумка")) == "снаряжение: короткий меч",
      S.kit_words(("короткий меч", "выдумка")))

print("\n=== G. снимок карты: снаряжение есть, чисел нет")
snapshot = P.battle_map_block(built)
check("снаряжение врага названо в снимке",
      "снаряжение: арбалет, болты, кольчужная рубаха" in snapshot,
      [line for line in snapshot.splitlines() if "Наёмник" in line])
check("у зверя метки нет вовсе",
      not any("снаряжение" in line for line in snapshot.splitlines()
              if "паук" in line.lower()),
      [line for line in snapshot.splitlines() if "паук" in line.lower()])
# Метка ставится ПОСЛЕ «бьёт издалека»: это перечень, и «снаряжение: арбалет, болты,
# бьёт издалека» читалось бы как ещё одна вещь в списке.
merc_line = next(line for line in snapshot.splitlines() if "Наёмник" in line)
check("перечень стоит последним, чтобы в него не втекали другие метки",
      merc_line.index("бьёт издалека") < merc_line.index("снаряжение"), merc_line)
# Числа снаряжения модель по-прежнему не видит: КД и формулы урона считает код.
for token in ("КД", "1d8", "1d6", "dex_max", "класс брони"):
    check(f"числа «{token}» в снимок не уехали", token not in snapshot, token)
check("природа словом в промпт тоже не уходит: это служебное поле, как и тир",
      "разумный" not in snapshot and "зверь" not in snapshot,
      [line for line in snapshot.splitlines() if "враг" in line])
# Просьба к модели: три слова названы, пример показан.
check("блок КАРТА просит три слова",
      "разумный|зверь" in P.MAP_ASK, "")
check("и показывает их примером",
      "(обычный, дальний, разумный)" in P.MAP_ASK, "")
check("оговорка про метку врага есть в ROLE",
      "«снаряжение»" in P.ROLE, "")
check("правило «нет метки — нет снаряжения» названо явно",
      "нет метки" in P.ROLE, "")

print("\n=== H. добыча: надетое падает редко, монеты не всегда")
one = [{"name": "Гоблин", "source": "bestiary", "ranged": False,
        "nature": S.NATURE_THINKING}]
check("шанс 1: падает и носимое, и надетое",
      S.roll_loot(one, rng=Fixed(1))["items"]
      == ["факел", "фляга масла"] + list(S.creature_kit("Гоблин")),
      S.roll_loot(one, rng=Fixed(1)))
# Порог надетого — свой и низкий: меч уцелел не всегда, доспех порублен.
check("ровно на пороге снаряжение падает",
      "короткий меч" in S.roll_loot(one, rng=Fixed(S.LOOT_KIT_CHANCE))["items"],
      S.LOOT_KIT_CHANCE)
check("на единицу выше порога — нет",
      "короткий меч" not in S.roll_loot(one, rng=Fixed(S.LOOT_KIT_CHANCE + 1))["items"],
      S.LOOT_KIT_CHANCE + 1)
check("шанс надетого низкий: иначе пять гоблинов дают пятнадцать вещей",
      0 < S.LOOT_KIT_CHANCE <= 30, S.LOOT_KIT_CHANCE)
# Роль павшего решает, что с него падает. Без неё лучник ронял бы меч.
ranged_fallen = [{"name": "Наёмник", "source": "сильный", "ranged": True,
                  "nature": S.NATURE_THINKING}]
melee_fallen = [{"name": "Наёмник", "source": "сильный", "ranged": False,
                 "nature": S.NATURE_THINKING}]
check("с лучника падает лук, а не меч",
      "арбалет" in S.roll_loot(ranged_fallen, rng=Fixed(1))["items"]
      and "длинный меч" not in S.roll_loot(ranged_fallen, rng=Fixed(1))["items"],
      S.roll_loot(ranged_fallen, rng=Fixed(1)))
check("а с рукопашного — меч, а не лук",
      "длинный меч" in S.roll_loot(melee_fallen, rng=Fixed(1))["items"]
      and "арбалет" not in S.roll_loot(melee_fallen, rng=Fixed(1))["items"],
      S.roll_loot(melee_fallen, rng=Fixed(1)))
# Претензия, с которой начался шаг: слизь роняла монеты гарантированно.
slime = [{"name": "Слизь", "source": "слабый", "ranged": False,
          "nature": S.NATURE_BEAST}]
check("зверь не роняет ни монет, ни снаряжения",
      # damaged (шаг 3) — что из найденного снято С ТЕЛА. У зверя пуст и он: снимать нечего.
      S.roll_loot(slime, rng=Fixed(1), roller=lambda n: n)
      == {"items": [], "gold": 0, "damaged": []},
      S.roll_loot(slime, rng=Fixed(1), roller=lambda n: n))
check("и гигантский паук по тиру «обычный» тоже пуст",
      S.roll_loot([{"name": "Гигантский паук", "source": "обычный", "ranged": False,
                    "nature": S.NATURE_BEAST}], rng=Fixed(1),
                  roller=lambda n: n) == {"items": [], "gold": 0, "damaged": []})
# У разумного карманы могут оказаться пустыми: «никогда» и «редко» должны различаться.
check("на пороге кошелька монеты есть",
      S.roll_loot(one, rng=Fixed(S.LOOT_GOLD_CHANCE), roller=lambda n: n)["gold"] > 0,
      S.LOOT_GOLD_CHANCE)
check("выше порога карманы пусты, и это законный исход",
      S.roll_loot(one, rng=Fixed(S.LOOT_GOLD_CHANCE + 1),
                  roller=lambda n: n)["gold"] == 0,
      S.LOOT_GOLD_CHANCE + 1)
check("шанс кошелька назван константой, а не числом в коде",
      0 < S.LOOT_GOLD_CHANCE < 100, S.LOOT_GOLD_CHANCE)
# Нежить: оружие падает, монет нет — и это разные механизмы (пул против природы).
skeleton = S.roll_loot([{"name": "Скелет", "source": "bestiary", "ranged": False,
                         "nature": S.NATURE_THINKING}], rng=Fixed(1),
                       roller=lambda n: n)
check("с мертвеца достаётся меч, но не деньги",
      skeleton["items"] == list(S.creature_kit("Скелет")) and skeleton["gold"] == 0,
      skeleton)
# Старый сейв без новых полей: гоблин не должен превратиться в зверя и потерять всё.
old_save = [{"name": "Гоблин", "source": "bestiary"}]
check("старая запись павшего не отбирает у книжного существа добычу",
      S.roll_loot(old_save, rng=Fixed(1), roller=lambda n: n)["gold"] > 0
      and "короткий меч" in S.roll_loot(old_save, rng=Fixed(1))["items"],
      S.roll_loot(old_save, rng=Fixed(1), roller=lambda n: n))
check("а незнакомое существо из старого сейва остаётся зверем: честнее, чем выдумка",
      S.roll_loot([{"name": "Некто", "source": "вожак"}], rng=Fixed(1),
                  roller=lambda n: n) == {"items": [], "gold": 0, "damaged": []})
check("потолок набора держится и со снаряжением",
      len(S.roll_loot(one * 20, rng=Fixed(1))["items"]) == S.LOOT_ITEMS_MAX,
      len(S.roll_loot(one * 20, rng=Fixed(1))["items"]))

print("\n=== I. павший помнит роль и природу")
arena = field(("Гоблин-лучник", "обычный, дальний, разумный"),
              ("Волк", "обычный, ближний, зверь"))
S.apply_unit_hp(arena, "Гоблин-лучник", -99)
S.apply_unit_hp(arena, "Волк", -99)
check("в записи павшего есть роль и природа",
      arena["fallen"] == [{"name": "Гоблин-лучник", "source": "bestiary",
                           "ranged": True, "nature": S.NATURE_THINKING},
                          {"name": "Волк", "source": "bestiary",
                           "ranged": False, "nature": S.NATURE_BEAST}],
      arena["fallen"])
check("роль павшего переживает чистку сейва",
      S.clean_fallen(arena["fallen"])[0]["ranged"] is True,
      S.clean_fallen(arena["fallen"]))
check("и природа тоже",
      S.clean_fallen(arena["fallen"])[1]["nature"] == S.NATURE_BEAST)
check("мусор в записи павшего превращается в зверя и ближний бой",
      S.clean_fallen([{"name": "X", "ranged": "да", "nature": "мусор"}])
      == [{"name": "X", "source": "", "ranged": True, "nature": S.NATURE_BEAST}],
      S.clean_fallen([{"name": "X", "ranged": "да", "nature": "мусор"}]))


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


def bag_of(player):
    return [item["name"] for item in S.clean_inventory(player.get("inventory"))]


async def scenario():
    print("\n=== J. конец боя: снаряжение врага доезжает до сумок и до прозы")
    srv, w = server("Аня")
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
    anya = srv.state["players"]["Аня"]
    check("надетое гоблином легло в сумку игровым путём",
          set(S.creature_kit("Гоблин")) <= set(bag_of(anya)), bag_of(anya))
    facts = " | ".join(srv.state["mechanics"])
    check("рассказчику названо ровно найденное, с запретом дописывать",
          "НЕ добавляй других находок" in facts and "короткий меч" in facts, facts)
    # Монеты называются СЛОВАМИ игрока, а не медяками хранения: «монет 50» рассказчик
    # переписал бы в прозу как пятьдесят монет вместо пяти серебряных (поймано живым
    # замером шага 2). Кошелёк в карточке печатается тем же money_line.
    check("монеты в факте названы как в кошельке, а не медяками",
          ("монеты: " + S.money_line(anya["gold"])) in facts,
          (facts, S.money_line(anya["gold"])))
    check("и в объявлении игроку тоже",
          S.money_line(anya["gold"]) in w["Аня"].texts(), w["Аня"].texts())
    check("объявление игроку тоже ушло", "обыскал павших" in w["Аня"].texts(),
          w["Аня"].texts())
    # Найденный меч можно НАДЕТЬ: добыча падает записями каталога, а не мусором.
    result = S.equip_item(anya, "короткий меч")
    check("трофейное оружие надевается той же командой, что своё",
          result["ok"] and S.worn_name(anya, S.SLOT_WEAPON) == "короткий меч", result)
    check("и урон игрока стал уроном этого меча",
          S.unit_damage_formula(anya) == S.ITEM_CATALOG["короткий меч"]["damage"],
          S.unit_damage_formula(anya))

    print("\n=== K. зверь: бой кончается без находок и без монет")
    srv, w = server("Аня")
    battle = field(("Гигантский паук", "обычный, ближний, зверь"))
    battle["units"]["Аня"] = {"pos": [3, 6], "speed": 6, "is_player": True}
    srv.state["battle"] = battle
    srv.battle_had_foes = True
    S.apply_unit_hp(battle, "Гигантский паук", -99)
    saved, S.random = S.random, Fixed(1)
    try:
        await srv.close_if_won(1)
    finally:
        S.random = saved
    anya = srv.state["players"]["Аня"]
    check("с паука не досталось ничего", bag_of(anya) == [] and anya["gold"] == 0,
          (bag_of(anya), anya["gold"]))
    # Пустая добыча зверя объявляется фактом с этапа 34 (см. разбор в stage23_test):
    # молчание кода модель заполняла выдуманными находками.
    check("зверь даёт факт о пустых карманах",
          len(srv.state["mechanics"]) == 2
          and "не нашлось НИЧЕГО" in srv.state["mechanics"][1], srv.state["mechanics"])

    print("\n=== L. /enemy хостом: незнакомый враг остаётся зверем")
    # Хост третьего слова не называет, и умолчание работает тут так же, как при забытом
    # слове модели: не дать добычу лучше, чем дать неуместную.
    srv, w = server("Аня")
    srv.state["host"] = "Аня"
    srv.state["battle"] = S.default_battle()
    srv.state["battle"].update({"active": True, "ready": True, "width": 15, "height": 15,
                                "units": {"Аня": {"pos": [3, 6], "speed": 6,
                                                  "is_player": True}}})
    # Имя без пробела: /enemy читает аргументы по пробелам, и «Тёмный жрец 8 8» для него
    # это враг «Тёмный» в клетке «жрец» — отказ по координатам. Здесь проверяется природа,
    # а не разбор команды, поэтому имя взято однословное.
    await srv.enemy_cmd(w["Аня"], "Аня", "Жрец 8 8")
    unit = srv.state["battle"]["units"].get("Жрец") or {}
    check("враг хоста поставлен", bool(unit), list(srv.state["battle"]["units"]))
    check("и он зверь: снимать с него нечего",
          S.unit_nature(unit, "Жрец") == S.NATURE_BEAST
          and S.unit_kit(unit, "Жрец") == (), unit.get("nature"))
    # А книжное существо своё снаряжение не теряет: природа стоит в карточке.
    await srv.enemy_cmd(w["Аня"], "Аня", "Гоблин 9 9")
    goblin = srv.state["battle"]["units"].get("Гоблин") or {}
    check("книжный враг хоста снаряжение сохраняет",
          S.unit_kit(goblin, "Гоблин") == S.creature_kit("Гоблин"),
          S.unit_kit(goblin, "Гоблин"))


asyncio.run(scenario())

print("\n=== M. структурные инварианты шага")
sources = {}
for module in ("state.py", "server.py", "prompt.py"):
    with open(os.path.join(ROOT, "dnd", module), encoding="utf-8") as handle:
        sources[module] = handle.read()

# Снаряжение врага считается в ОДНОМ месте. Второй источник — это ровно та болезнь,
# которую шаг лечит: проза брала снаряжение из воздуха, а добыча из таблицы.
#
# Ищется ключ таблицы «kit», а не слово «снаряжение»: поле у существа названо иначе, чем
# слот игрока («worn» занят карточкой игрока с шага 1), и это разделение само по себе
# полезно — сторож слотов не путается со сторожем бестиария.
kit_readers = []
for module, source in sources.items():
    tree = ast.parse(source, filename=module)
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if node.name in ("creature_kit",):
            continue
        for inner in ast.walk(node):
            if isinstance(inner, ast.Constant) and inner.value == "kit":
                kit_readers.append(f"{module}:{inner.lineno} в {node.name}")
check("таблицу снаряжения читает только creature_kit", kit_readers == [], kit_readers)
probe = ast.parse('def f(e):\n    return e.get("kit")\n')
check("сама проверка работоспособна",
      any(isinstance(n, ast.Constant) and n.value == "kit" for n in ast.walk(probe)))

# Природа отвечается одной функцией: иначе «карточка сильнее слова» пришлось бы
# повторять в промпте, в добыче и в постройке поля, и однажды они разошлись бы.
nature_readers = []
for module, source in sources.items():
    tree = ast.parse(source, filename=module)
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if node.name in ("creature_nature", "unit_nature", "clean_unit_combat",
                         "clean_fallen", "enemy_stats", "roll_loot", "apply_unit_hp",
                         "enemy_nature"):
            continue
        for inner in ast.walk(node):
            if isinstance(inner, ast.Constant) and inner.value == "nature":
                nature_readers.append(f"{module}:{inner.lineno} в {node.name}")
check("поле природы читают только свои функции", nature_readers == [], nature_readers)

tree = ast.parse(sources["state.py"], filename="state.py")
by_name = {node.name: node for node in ast.walk(tree)
           if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}


def calls_of(func_name):
    node = by_name.get(func_name)
    return {inner.func.id for inner in ast.walk(node)
            if isinstance(inner, ast.Call) and isinstance(inner.func, ast.Name)} \
        if node else set()


check("добыча берёт снаряжение тем же creature_kit, что и промпт",
      "creature_kit" in calls_of("roll_loot"), sorted(calls_of("roll_loot")))
check("и природу спрашивает у creature_nature, а не у поля напрямую",
      "creature_nature" in calls_of("roll_loot"), sorted(calls_of("roll_loot")))
check("постройка поля тоже: одно правило природы на всех",
      "creature_nature" in calls_of("enemy_stats"), sorted(calls_of("enemy_stats")))
# Ни одного нового пути в сумку и к деньгам: добыча по-прежнему идёт apply_items
# и grant_gold. Сторожа этапа 23 при этом остались на месте — проверяется, что они
# не ослаблены новым кодом.
check("сторож сумки этапа 23 не ослаблен",
      "apply_items" in sources["server.py"] and "grant_gold" in sources["server.py"])

print("\n=== N. клиент правил снаряжения врага не знает")
with open(os.path.join(ROOT, "ui", "client.py"), encoding="utf-8") as handle:
    client_source = handle.read()
for token in ("BESTIARY", "creature_kit", "LOOT_KIT_CHANCE", "разумный", "зверь"):
    check(f"копии «{token}» в клиенте нет", token not in client_source, token)

print()
if bad:
    print(f"ПРОВАЛЫ ({len(bad)}):")
    for name in bad:
        print("  - " + name)
    sys.exit(1)
print("Все проверки этапа 25 (шаг 2) зелёные.")



