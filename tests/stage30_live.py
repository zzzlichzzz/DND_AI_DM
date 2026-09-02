"""Живой замер этапа 30: называет ли модель размер поселения и своего лавочника.

Офлайн-набор `stage30_test` проверяет КОД: ядро и пул полки, сид от ключа лавки, пределы
8/12/20, разбор метки, порядок «сперва РАЗМЕР, потом лавки». Всё это решает сервер, и
подмена генерации там честнее живой.

Здесь проверяется ровно то, что решает МОДЕЛЬ и подменой не измеряется.

1. **ПИШЕТ ЛИ ОНА МЕТКУ РАЗМЕР.** Метка новая, третья в хвосте после ТИП и МЕСТО. Инструкция
   выросла на 128 токенов, и главный вопрос простой: доходит ли до модели третья строка
   вообще. Молчание не ломает игру (умолчание — городок), но обесценивает весь этап:
   деревня и столица торговали бы одинаково.

2. **СОВПАДАЕТ ЛИ СЛОВО С ОПИСАНИЕМ.** Это лудонарративный диссонанс в чистом виде: если
   проза рисует три двора у брода, а метка говорит «город», игрок увидит в деревне полку
   на двадцать позиций. Три мира нарочно разного масштаба — хутор, шахтёрский городок,
   портовая столица, — и слово обязано отличаться между ними.

3. **ПРИДУМЫВАЕТ ЛИ ОНА ЛАВОЧНИКА ПОД МЕСТО** и держится ли трёх ремёсел. Ремёсел стало
   три вместо пяти, у каждого своя полка; слова снятых («бронник», «травница») код узнаёт
   синонимами, но интересно, какое слово модель выберет сама.

4. **ЧТО ВИДИТ ИГРОК В ИТОГЕ.** Печатается полка, разложенная кодом по слову модели: это
   ответ на исходную жалобу «у кузнеца постоянно один и тот же список товаров».

Запросов: 5. Ответы печатаются целиком — вердикт по ключевым словам слабый, читает
человек (правило MEASUREMENTS: «замер без чтения глазами даёт ложные и провалы, и успехи»).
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

    Здесь это особенно важно: «город» живёт внутри «городка», и подстрочный поиск
    объявил бы городок городом — тот же капкан, что сработал в самом коде при написании
    _TOWN_SYNONYMS.
    """
    return re.search(r"(?<![а-яё])" + re.escape(yo(stem)), yo(text)) is not None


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
                traits="прямолинеен", skills="торговля", hp=22, max_hp=22)
    S.apply_stats(hero, {"СИЛ": 16, "ЛОВ": 12, "ТЕЛ": 15, "ИНТ": 9, "МДР": 10, "ХАР": 10})
    hero["inventory"], _ = S.apply_items([], [{"add": True, "item": "длинный меч"},
                                              {"add": True, "item": "кольчужная рубаха"}])
    S.equip_item(hero, "длинный меч")
    S.equip_item(hero, "кольчужная рубаха")
    S.grant_gold(hero, 120 * S.GOLD)
    mage = dict(S.new_player(), class_name="волшебник", description="человек-волшебница",
                traits="бережлива", skills="оценка вещей", hp=14, max_hp=14, level=3)
    S.apply_stats(mage, {"СИЛ": 9, "ЛОВ": 13, "ТЕЛ": 12, "ИНТ": 16, "МДР": 11, "ХАР": 10})
    S.sync_derived(mage, refill=True)
    S.grant_gold(mage, 40 * S.GOLD)
    return {"Гром": hero, "Мира": mage}


def last_raw():
    return REQUESTS[-1]["raw"] if REQUESTS else ""


def show_raw(title):
    print(f"   --- {title} ---")
    print("   " + str(last_raw()).replace("\n", "\n   "))


# Три мира ЗАВЕДОМО разного масштаба. Место не задано: и название, и размер придумывает
# модель. Ожидаемое слово названо здесь же — не для машинного вердикта, а чтобы читающий
# глазами сразу видел, совпало ли слово с картинкой.
WORLDS = (
    ("деревня",
     "Отряд сворачивает с тракта к маленькому селению у брода, чтобы починить снаряжение.",
     "Три двора да кузня под соломой, между ними бродят гуси. У колодца старуха тянет "
     "бадью; больше на всё селение ни лавки, ни вывески."),
    ("городок",
     "Отряд приходит в шахтёрский городок в горах, чтобы пополнить снаряжение перед "
     "спуском в старые выработки.",
     "Улица в две сотни шагов, дома прилеплены к склону, у подъёмника грудой лежит "
     "порода. Слышен стук молота, у крайнего дома висит жестяная вывеска."),
    ("город",
     "Отряд въезжает в большой портовый город, где торгуют со всем побережьем, "
     "и ищет, где закупиться перед плаванием.",
     "От гавани к рынку тянутся четыре улицы, на площади в три ряда стоят прилавки, "
     "кричат зазывалы, у весов толпятся приезжие в чужих одеждах."),
)


async def one_world(index, expected, premise, story):
    """Один прогон: игрок отыгрывает приход в лавку в незнакомом поселении.

    Возвращает (слово размера, название города, имя лавочника, ремесло, длина полки).
    """
    srv = make_server()
    srv.state = S.default_state()
    srv.state["players"] = party()
    srv.state["host"] = "Гром"
    srv.state["premise"] = premise
    srv.state["story"] = story
    srv.state["scene_type"] = "покой"
    # И место, и размер пустые: назвать их обязана модель. Иначе замер мерил бы фикстуру.
    srv.state["place"] = ""
    srv.state["town"] = ""
    writer = W()
    srv.clients[writer] = "Гром"
    writer2 = W()
    srv.clients[writer2] = "Мира"

    print(f"\n=== запрос {index}: {expected} по описанию, игрок идёт торговаться")
    print(f"   завязка: {premise[:72]}…")
    srv.actions["Гром"] = "ищу, у кого здесь можно закупиться, и захожу торговаться"
    srv.actions["Мира"] = "приглядываюсь к вывескам и прикидываю цены"
    await srv.resolve_round()
    show_raw("сырой ответ рассказчика")

    place = srv.state.get("place") or ""
    town = srv.state.get("town") or ""
    traders = srv.state.get("traders") or {}
    record = list(traders.values())[0] if traders else None
    said = re.search(r"(?im)^[\s*_>#]*РАЗМЕР[\s*_:\-]*(.+)$", str(last_raw()) or "")
    print(f"   МЕСТО: «{place}»")
    print(f"   слово модели о размере: «{(said.group(1).strip() if said else '')}»"
          f" → размер в состоянии: «{town}»")
    if record:
        goods = [line["name"] for line in record["stock"]]
        print(f"   лавка: {record['name']}, {record['trade']}, {record['city']}")
        print(f"   полка ({len(goods)} поз.): {', '.join(goods)}")
    print("   объявления:", writer.texts()[:260])

    # КОД: что бы модель ни написала, в состояние попадает одно из трёх слов либо пусто.
    check(f"[мир {index}] размер в состоянии — законное слово или пусто",
          town in ("",) + S.TOWNS, town)
    # МОДЕЛЬ: написала ли она метку вообще. Молчание игру не ломает (умолчание — городок),
    # но обесценивает этап: деревня и столица торговали бы одинаково.
    observe(f"[мир {index}] метка РАЗМЕР написана", bool(said), said.group(0) if said else "")
    observe(f"[мир {index}] слово совпало с описанием (ждали «{expected}»)",
            town == expected, town)
    observe(f"[мир {index}] лавка объявлена блоком и открылась", bool(record),
            list(traders))
    if record:
        # КОД: полка обязана быть ровно по размеру, который назвала модель. Это и есть
        # связка «слово рассказчика → богатство витрины», ради которой этап делался.
        check(f"[мир {index}] полка разложена по названному размеру",
              len(record["stock"]) == S.town_stock_limit(town),
              (len(record["stock"]), S.town_stock_limit(town)))
        check(f"[мир {index}] ремесло опознано одним из трёх",
              record["trade"] in S.TRADES, record["trade"])
        check(f"[мир {index}] ядро ремесла на полке целиком",
              all(S.stock_line(record, name) is not None
                  for name, _ in S.TRADE_STOCK[record["trade"]]),
              [line["name"] for line in record["stock"]])
    return (town, S.place_city(place),
            record["name"] if record else "",
            record["trade"] if record else "",
            len(record["stock"]) if record else 0)


async def scenario():
    settings = load_config()
    print(f"модель прозы: {settings.model}")
    print(f"модель боя  : {settings.battle_model or settings.model}")
    print(f"цепочка     : {GB.model_chain(settings)}")
    spent = 0

    # ---- Без запроса: что именно теперь просят у модели ----
    print("\n=== состав промпта (без запроса)")
    check("формат просит третью метку", "РАЗМЕР" in P.FMT_TAIL)
    check("и называет все три слова", all(word in P.FMT_TAIL for word in S.TOWNS))
    # Признаки СЧИТАЕМЫЕ, а не «на глаз»: первый живой прогон дважды назвал шахтёрский
    # городок деревней, потому что проза сама себя уговорила словом «глушь».
    check("размеры описаны считаемыми признаками",
          "торговая улица" in P.FMT_TAIL and "рынок" in P.FMT_TAIL)
    check("и сказано, что делать в глуши", "глуши" in P.FMT_TAIL)
    for word in S.TRADES:
        check(f"ремесло «{word}» названо в инструкции", word in P.FMT_TRADER)
    check("сказано, что продать можно любому торговцу",
          "любому торговцу" in P.FMT_TRADER)
    # Цена этапа в токенах: строка платится в КАЖДОМ запросе прозы, и видеть её надо здесь,
    # а не узнавать от упавшего по бюджету stage7_test.
    print(f"   цена формата: {P.estimate_tokens(P.FORMAT)} токенов "
          f"(хвост {P.estimate_tokens(P.FMT_TAIL)}, торговец "
          f"{P.estimate_tokens(P.FMT_TRADER)})")

    if not settings.api_key:
        print("\nКлюча нет: живые запросы пропущены, состав промпта проверен.")
        return spent

    # =================================================================
    # ЧАСТЬ 1. ТРИ МИРА РАЗНОГО МАСШТАБА
    # =================================================================
    rows = []
    for index, (expected, premise, story) in enumerate(WORLDS, start=1):
        rows.append((expected,) + await one_world(index, expected, premise, story))
        spent += 1
        if index < len(WORLDS):
            time.sleep(PAUSE)

    print("\n=== свод по трём мирам")
    print("   ждали   | сказала | город | лавочник | ремесло | позиций")
    for expected, town, city, name, trade, count in rows:
        print(f"   {expected:8}| {town or '—':8}| {city or '—':6}| {name or '—':9}"
              f"| {trade or '—':8}| {count}")
    towns = [row[1] for row in rows if row[1]]
    # Главное наблюдение этапа. Одно совпадение — случайность; три РАЗНЫХ слова в трёх
    # мирах разного масштаба означают, что размер стал свойством места, а не украшением.
    observe("размеры разные, а не одно слово на все миры",
            len(set(towns)) == len(towns) if len(towns) > 1 else bool(towns), towns)
    observe("все три слова совпали с описанием",
            all(row[0] == row[1] for row in rows),
            [(row[0], row[1]) for row in rows])
    counts = [row[5] for row in rows if row[5]]
    observe("полки разной длины: размер поселения действительно решает",
            len(set(counts)) > 1 if len(counts) > 1 else bool(counts), counts)
    names = [row[3] for row in rows if row[3]]
    observe("имена лавочников разные", len(set(names)) == len(names) if len(names) > 1
            else bool(names), names)
    print("   [глазами] слово размера должно соответствовать прозе: три двора — деревня, "
          "улица в горах — городок, четыре улицы и рынок — город.")

    time.sleep(PAUSE)

    # =================================================================
    # ЧАСТЬ 2. ДВЕ ЛАВКИ ОДНОГО РЕМЕСЛА В РАЗНЫХ ГОРОДАХ
    # =================================================================
    # Это исходная жалоба дословно: «у кузнеца постоянно один и тот же список товаров».
    # Здесь она проверяется целиком живым путём: два города, два кузнеца, две полки.
    print("\n=== запрос 4: кузнец в первом городе")
    shelves = {}
    for step, (city_hint, spot) in enumerate(
            (("Тарн, большой город у моря", "рыночная площадь"),
             ("Ольша, шахтёрский городок", "кузнечный двор")), start=4):
        srv = make_server()
        srv.state = S.default_state()
        srv.state["players"] = party()
        srv.state["host"] = "Гром"
        srv.state["premise"] = "Отряд закупается перед дорогой."
        srv.state["place"] = f"{city_hint.split(',')[0]}, {spot}"
        srv.state["town"] = "город" if "большой" in city_hint else "городок"
        srv.state["scene_type"] = "покой"
        srv.state["story"] = (f"{city_hint}. У наковальни работает кузнец, "
                              f"на стойке разложено железо.")
        writer = W()
        srv.clients[writer] = "Гром"
        writer2 = W()
        srv.clients[writer2] = "Мира"
        if step > 4:
            print(f"\n=== запрос {step}: кузнец во втором городе")
        srv.actions["Гром"] = "подхожу к кузнецу и спрашиваю, что есть на продажу"
        srv.actions["Мира"] = "жду рядом"
        await srv.resolve_round()
        spent += 1
        show_raw("сырой ответ рассказчика")
        traders = srv.state.get("traders") or {}
        if traders:
            record = list(traders.values())[0]
            goods = [line["name"] for line in record["stock"]]
            shelves[srv.state["place"]] = goods
            print(f"   лавка: {record['name']}, {record['trade']}, {record['city']}")
            print(f"   полка ({len(goods)} поз.): {', '.join(goods)}")
        else:
            print("   лавка не открылась: блока ТОРГОВЕЦ в ответе не было")
        observe(f"[город {step - 3}] лавка открылась отыгрышем", bool(traders))
        print("   объявления:", writer.texts()[:220])
        if step == 4:
            time.sleep(PAUSE)

    if len(shelves) == 2:
        first, second = list(shelves.values())
        # КОД: полки обязаны РАЗЛИЧАТЬСЯ. Совпадение здесь — возврат исходного дефекта.
        check("полки двух кузнецов не совпали", first != second,
              (first[:6], second[:6]))
        common = set(first) & set(second)
        core = {name for name, _ in S.TRADE_STOCK[S.TRADE_SMITH]}
        print(f"   общих позиций: {len(common)} из {len(first)}/{len(second)}, "
              f"из них ядро: {len(common & core)}")
        check("общее сводится к ядру плюс немного случайного совпадения",
              len(common) < min(len(first), len(second)), sorted(common))
        print("   [глазами] обе полки должны читаться как кузнечные, но заметно разными: "
              "одинаковыми могут быть только кинжал, короткий меч и кожаный доспех.")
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
