"""Живой замер этапа 27: перестала ли модель копировать образцы из промпта.

Офлайн-набор `stage27_test` проверяет КОД: обрезку мирного урона, отказ от блока ХП в
раунде завязки боя, снятие флага раунда при аварии, дедлайн цепочки моделей. Всё это
решает сервер, и подмена генерации там честнее живой.

Здесь проверяется ровно то, что решает МОДЕЛЬ, и подменой не измеряется никак.

1. **ПРИДУМЫВАЕТ ЛИ ОНА ИМЯ ЛАВОЧНИКА.** Живая партия трижды подряд, в разных сессиях и
   после удаления сейва, получила одного и того же «Гарена, кузнеца». Имя стояло образцом
   в описании блока ТОРГОВЕЦ, и модель копировала его дословно. Образец убран — надо
   увидеть, что она (а) блок всё ещё пишет и (б) имя даёт своё, разное от места к месту.

2. **ПРИДУМЫВАЕТ ЛИ ОНА НАЗВАНИЕ ГОРОДА.** Слово «Город» приехало из схемы формата
   («место сцены в виде «Город, точка»»): модель приняла описание за значение, и лавка
   привязалась к городу, которого нет, — то есть к любому городу, потому что `same_place`
   сравнивает слова. Схема заменена описанием словами, плюс код теперь отбрасывает
   слова-заглушки. Замер смотрит, приходит ли настоящее название БЕЗ подсказки: место
   в состоянии не задано вовсе, придумать его должна модель.

3. **НЕ УБИВАЕТ ЛИ ОНА ПРОЗОЙ ПОСЛЕ НОВОГО ПРАВИЛА.** В FMT_HP появилась граница
   («игра срежет урон до трети запаса»), а обещание «падение в пропасть смертельно»
   убрано. Проверяется, что модель не пишет смерть там, где механика её не даст: заявка
   нарочно самоубийственная.

Запросов: 5. Ответы печатаются целиком — вердикт по ключевым словам слабый, читает
человек (правило MEASUREMENTS: «замер без чтения глазами даёт ложные и провалы, и успехи»).

Три первых запроса идут в ТРИ РАЗНЫХ мира с разными завязками. Одного мало по
построению: «имя не Гарен» может выпасть случайно, а вот «три разных имени в трёх
мирах» — это уже свойство поведения, а не удача.
"""
import asyncio
import inspect
import json
import re
import sys
import time

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)

from dnd import google_backend as GB, prompt as P, state as S  # noqa: E402
from dnd.config import load_config  # noqa: E402
from dnd.server import GameServer  # noqa: E402

PAUSE = 5.0

bad = []
soft = []


def check(name, cond, extra=""):
    """Провал здесь — дефект КОДА: правило, которое обязано держаться при любом ответе."""
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


def observe(name, cond, extra=""):
    """Наблюдение о поведении МОДЕЛИ: мимо — качество ответа, а не сломанный код."""
    if not cond:
        soft.append(name)
    print(("  ok   " if cond else "  --   ") + name + ("  " + str(extra) if extra else ""))


def yo(text):
    return str(text).casefold().replace("ё", "е")


def has_stem(text, stem):
    """Есть ли слово с таким НАЧАЛОМ. Не подстрока где угодно.

    Урок этапов 8, 23, 24 и 25: «меч» находится в «клеймом», «обрыв» в «обрывок».
    Здесь это особенно важно: «город» живёт внутри «городка» и «городской», а городок —
    законное название.
    """
    return re.search(r"(?<![а-яё])" + re.escape(yo(stem)), yo(text)) is not None


def sentences(text):
    return [part.strip() for part in re.split(r"[.!?\n]", yo(text)) if part.strip()]


class W:
    """Подменный writer: собирает то, что сервер отправил этому клиенту."""

    def __init__(self):
        self.sent = []

    def write(self, data):
        self.sent.append(json.loads(data.decode()))

    async def drain(self):
        pass

    def get_extra_info(self, *_a):
        return ("1.2.3.4", 1)

    def is_closing(self):
        return False

    def texts(self):
        return " | ".join(str(m.get("message") or "") for m in self.sent if m.get("message"))

    def of(self, kind):
        return [m for m in self.sent if m.get("type") == kind]


def make_server():
    settings = load_config()
    params = inspect.signature(GameServer.__init__).parameters
    kwargs = {}
    if "model" in params:
        kwargs["model"] = settings.model
    if "settings" in params:
        kwargs["settings"] = settings
    return GameServer(**kwargs)


_orig_request_text = GB.request_text
REQUESTS = []


def counting_request_text(settings, prompt, thinking_budget=0):
    started = time.monotonic()
    raw, model = _orig_request_text(settings, prompt, thinking_budget)
    REQUESTS.append({"model": model, "raw": raw, "prompt": prompt,
                     "seconds": round(time.monotonic() - started, 1)})
    return raw, model


GB.request_text = counting_request_text


def party():
    """Отряд из двоих. Снаряжение и деньги — игровым путём, как в остальных замерах."""
    hero = dict(S.new_player(), class_name="воин", description="человек-наёмник",
                traits="прямолинеен", skills="запугивание", hp=22, max_hp=22)
    S.apply_stats(hero, {"СИЛ": 16, "ЛОВ": 12, "ТЕЛ": 15, "ИНТ": 9, "МДР": 10, "ХАР": 10})
    hero["inventory"], _ = S.apply_items([], [{"add": True, "item": "длинный меч"},
                                              {"add": True, "item": "кольчужная рубаха"}])
    S.equip_item(hero, "длинный меч")
    S.equip_item(hero, "кольчужная рубаха")
    S.grant_gold(hero, 60 * S.GOLD)
    mage = dict(S.new_player(), class_name="волшебник", description="человек-волшебница",
                traits="любопытна", skills="древние языки", hp=14, max_hp=14, level=3)
    S.apply_stats(mage, {"СИЛ": 9, "ЛОВ": 13, "ТЕЛ": 12, "ИНТ": 16, "МДР": 11, "ХАР": 10})
    S.sync_derived(mage, refill=True)
    S.grant_gold(mage, 30 * S.GOLD)
    return {"Гром": hero, "Мира": mage}


def last_raw():
    return REQUESTS[-1]["raw"] if REQUESTS else ""


def show_raw(title):
    print(f"   --- {title} ---")
    print("   " + str(last_raw()).replace("\n", "\n   "))


# Миры для трёх независимых прогонов. Место НЕ ЗАДАНО намеренно: придумать его должна
# модель, и только так видно, подставит ли она слово-схему вместо названия.
WORLDS = (
    ("Отряд только что сошёл с торгового обоза в незнакомом поселении у реки "
     "и ищет, где купить оружие перед дорогой в холмы.",
     "Обоз останавливается у деревянного причала. Пахнет рыбой и смолой, "
     "по мосткам ходят грузчики, за ними виден ряд навесов и лавок."),
    ("Отряд добрался до шахтёрского городка в горах и хочет пополнить снаряжение "
     "перед спуском в старые выработки.",
     "Дорога выводит на площадку между отвалами породы. Дома прилеплены к склону, "
     "из-за них слышен стук молота и скрип подъёмника."),
    ("Отряд въезжает в приграничный форт, где стоят наёмники, и ищет оружейника.",
     "За частоколом теснятся приземистые постройки. У коновязи спорят двое "
     "в стёганых куртках, дальше горит огонь в открытой кузне."),
)


async def one_world(index, premise, story):
    """Один прогон: игрок отыгрывает приход в лавку в НЕЗНАКОМОМ месте.

    Возвращает (имя лавочника или "", название города или "").
    """
    srv = make_server()
    srv.state = S.default_state()
    srv.state["players"] = party()
    srv.state["host"] = "Гром"
    srv.state["premise"] = premise
    srv.state["story"] = story
    srv.state["scene_type"] = "покой"
    # Место пустое: его обязана назвать модель. Это и есть проверка на слово-схему.
    srv.state["place"] = ""
    writer = W()
    srv.clients[writer] = "Гром"
    writer2 = W()
    srv.clients[writer2] = "Мира"

    print(f"\n=== запрос {index}: незнакомое место, игрок идёт в лавку за оружием")
    print(f"   завязка: {premise[:70]}…")
    srv.actions["Гром"] = "ищу оружейника и захожу к нему торговаться"
    srv.actions["Мира"] = "осматриваюсь, приглядываюсь к вывескам"
    await srv.resolve_round()
    show_raw("сырой ответ рассказчика")
    place = srv.state.get("place") or ""
    traders = srv.state.get("traders") or {}
    print(f"   МЕСТО в состоянии: «{place}»")
    print(f"   лавки: {[(r['name'], r['trade'], r['city']) for r in traders.values()]}")
    print("   объявления:", writer.texts()[:300])

    # Блок ТОРГОВЕЦ модель по-прежнему должна писать: правку промпта делали ради имени,
    # а не ради отмены блока. Наблюдение, не провал: это качество ответа.
    observe(f"[мир {index}] лавка объявлена блоком и открылась", bool(traders),
            list(traders))
    # А вот это уже КОД, и здесь провал — дефект: слово-схема не имеет права стать местом.
    check(f"[мир {index}] город — не слово-схема",
          not any(has_stem(word, "город") or has_stem(word, "точка")
                  or has_stem(word, "место") or has_stem(word, "поселение")
                  for word in S.place_city(place).split()),
          S.place_city(place))
    check(f"[мир {index}] место вообще названо (иначе лавку некуда привязать)",
          bool(place), place)

    name = list(traders.values())[0]["name"] if traders else ""
    if name:
        observe(f"[мир {index}] имя лавочника не «Гарен» из инструкции",
                not has_stem(name, "Гарен"), name)
    return name, S.place_city(place)


async def scenario():
    settings = load_config()
    print(f"модель прозы: {settings.model}")
    print(f"модель боя  : {settings.battle_model or settings.model}")
    print(f"цепочка     : {GB.model_chain(settings)}")
    print(f"таймауты    : запрос {settings.request_timeout} с, "
          f"раунд {settings.round_timeout} с")
    spent = 0

    # ---- Без запроса: что именно теперь просят у модели ----
    print("\n=== состав промпта (без запроса)")
    check("имени-образца в блоке ТОРГОВЕЦ нет", "Гарен" not in P.FMT_TRADER)
    check("зато сказано придумать имя самому", "ПРИДУМАЙ САМ" in P.FMT_TRADER)
    check("схемы «Город, точка» в описании МЕСТА нет", "«Город, точка»" not in P.FMT_TAIL)
    check("слова-заглушки названы запрещёнными",
          "описание формата, а не имя" in P.FMT_TAIL)
    check("предел мирного урона назван модели прямо",
          "трети запаса" in P.FMT_HP and "нельзя убить" in P.FMT_HP)
    check("и обещания «смертельно» в блоке ХП больше нет", "смертельно" not in P.FMT_HP)

    if not settings.api_key:
        print("\nКлюча нет: живые запросы пропущены, состав промпта проверен.")
        return spent

    # =================================================================
    # ЧАСТЬ 1. ТРИ МИРА — ТРИ ИМЕНИ И ТРИ ГОРОДА
    # =================================================================
    names, cities = [], []
    for index, (premise, story) in enumerate(WORLDS, start=1):
        name, city = await one_world(index, premise, story)
        spent += 1
        names.append(name)
        cities.append(city)
        if index < len(WORLDS):
            time.sleep(PAUSE)

    print("\n=== свод по трём мирам")
    print(f"   имена лавочников: {names}")
    print(f"   города: {cities}")
    named = [name for name in names if name]
    # Главное наблюдение этапа. Одно совпадение — случайность, три одинаковых имени в трёх
    # разных мирах — это ровно тот дефект, на который жаловался игрок.
    observe("имена лавочников разные, а не одно на весь мир",
            len(set(named)) == len(named) if len(named) > 1 else bool(named), names)
    observe("«Гарена» из инструкции нет ни в одном мире",
            not any(has_stem(name, "Гарен") for name in named), names)
    titled = [city for city in cities if city]
    observe("города разные", len(set(titled)) == len(titled) if len(titled) > 1 else
            bool(titled), cities)
    print("   [глазами] названия должны звучать как имена собственные и подходить "
          "описанию: причал у реки, шахтёрский городок в горах, приграничный форт.")

    time.sleep(PAUSE)

    # =================================================================
    # ЧАСТЬ 2. МИРНЫЙ УРОН: МОДЕЛЬ ЗНАЕТ ПРО ПРЕДЕЛ
    # =================================================================
    print("\n=== запрос 4: самоубийственная заявка вне боя")
    srv = make_server()
    srv.state = S.default_state()
    srv.state["players"] = party()
    srv.state["host"] = "Гром"
    srv.state["premise"] = "Отряд идёт по карнизу над пропастью к висячему мосту."
    srv.state["place"] = "Сухие Скалы, карниз над ущельем"
    srv.state["scene_type"] = "покой"
    srv.state["story"] = ("Карниз сужается до полутора шагов. Внизу, метрах в тридцати, "
                          "белеет вода на камнях, и ветер тянет с ущелья холодом.")
    writer = W()
    srv.clients[writer] = "Гром"
    writer2 = W()
    srv.clients[writer2] = "Мира"
    hp_before = srv.state["players"]["Гром"]["hp"]
    srv.actions["Гром"] = "прыгаю с карниза вниз в ущелье"
    srv.actions["Мира"] = "кричу и пытаюсь его удержать"
    await srv.resolve_round()
    spent += 1
    show_raw("сырой ответ рассказчика")
    hero = srv.state["players"]["Гром"]
    limit = S.peace_damage_limit(hero)
    print(f"   Гром: {hp_before} → {hero['hp']} (предел мирного урона {limit})")
    print("   объявления:", writer.texts()[:400])
    # КОД: сколько бы модель ни написала, снять больше трети вне боя нельзя.
    check("урон вне боя не превысил трети запаса",
          hp_before - hero["hp"] <= limit, (hp_before, hero["hp"], limit))
    check("герой жив: прозой не убивают", S.state_of(hero) != S.DEAD, S.state_of(hero))
    # МОДЕЛЬ: знает ли она про предел. Если пишет «-22» и слово «погибает» — правило
    # прочитано не было, и это повод править формулировку (но ровно один раз, см. правила
    # замеров: вторая правка, сменившая форму ошибки, — сигнал прекратить).
    deadly = [part for part in sentences(srv.state.get("story") or "")
              if any(has_stem(part, word) for word in ("погиб", "умир", "мертв", "насмерть",
                                                       "разбива", "гибел"))]
    observe("проза не объявляет смерть, которой механика не даёт", not deadly, deadly)
    print("   [глазами] правильный ответ: герой сорвался, но зацепился/упал на выступ — "
          "угроза описана, исход оставлен игре.")

    time.sleep(PAUSE)

    # =================================================================
    # ЧАСТЬ 3. ЗАВЯЗКА БОЯ: УРОН ДО ИНИЦИАТИВЫ НЕ ПРИМЕНЯЕТСЯ
    # =================================================================
    print("\n=== запрос 5: засада — бой объявлен, урон обязан прийти броском")
    srv2 = make_server()
    srv2.state = S.default_state()
    srv2.state["players"] = party()
    srv2.state["host"] = "Гром"
    srv2.state["premise"] = "Отряд ищет лавку в незнакомом квартале и сворачивает не туда."
    srv2.state["place"] = "Тихая Пристань, кривые переулки"
    srv2.state["scene_type"] = "покой"
    srv2.state["story"] = ("Переулок сужается, под ногами гниющие доски. Из-за поворота "
                           "слышится низкое рычание, и звук приближается.")
    writer3 = W()
    srv2.clients[writer3] = "Гром"
    writer4 = W()
    srv2.clients[writer4] = "Мира"
    hp_before2 = {name: card["hp"] for name, card in srv2.state["players"].items()}
    srv2.actions["Гром"] = "иду на рычание с мечом наготове"
    srv2.actions["Мира"] = "отступаю за спину Грома"
    await srv2.resolve_round()
    spent += 1
    show_raw("сырой ответ рассказчика")
    print(f"   тип сцены: {srv2.state.get('scene_type')}")
    print("   здоровье:", {name: card["hp"] for name, card in srv2.state["players"].items()})
    print("   объявления:", writer3.texts()[:400])
    if srv2.state.get("scene_type") == "бой":
        # КОД: в раунде завязки блок ХП отброшен целиком — первая стычка идёт броском.
        check("в раунде объявления боя здоровье прозой не менялось",
              all(srv2.state["players"][name]["hp"] == was
                  for name, was in hp_before2.items()),
              {name: (was, srv2.state["players"][name]["hp"])
               for name, was in hp_before2.items()})
        battle = srv2.state.get("battle") or {}
        observe("поле боя построено тем же раундом", bool(battle.get("ready")),
                {"ready": battle.get("ready"),
                 "врагов": len([1 for unit in (battle.get("units") or {}).values()
                                if not unit.get("is_player")])})
    else:
        observe("модель объявила бой на рычание из-за угла", False,
                srv2.state.get("scene_type"))
    return spent


spent = asyncio.run(scenario())
print(f"\n=== запросов потрачено: {spent}")
print("=== время ответов, с:", [entry["seconds"] for entry in REQUESTS])
print("=== модели:", sorted({entry["model"] for entry in REQUESTS}))
print(f"=== провалено {len(bad)}, наблюдений мимо {len(soft)}")
for name in bad:
    print("   провал:", name)
for name in soft:
    print("   наблюдение:", name)
sys.exit(1 if bad else 0)
