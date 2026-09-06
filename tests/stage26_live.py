"""Живой замер этапа 26: то, чего офлайн-тест увидеть не может.

Офлайн-набор `stage26_test` проверяет ПРАВИЛА: порядок фаз, снимок счётчиков, разведение
тёзок, отказ от d20 в бою. Всё это код решает сам, и подменная генерация там честнее живой —
она даёт ровно тот блок, который нужен проверке.

Здесь проверяется ДРУГОЕ: три вещи, которые решает модель, и ни одну из них подменой
не измерить.

1. **НАПИШЕТ ЛИ МОДЕЛЬ БЛОК ТОРГОВЕЦ.** Это главный риск этапа. Блок новый, пятый в
   формате, и вся починка «зашёл в магазин — получил только отыгрыш» держится на том, что
   модель его назовёт. Не назовёт — витрина не откроется, и жалоба вернётся ровно в том же
   виде. Замер отвечает не «сломалось ли», а «пишет ли модель блок, когда игрок отыгрывает
   приход в лавку».

2. **НЕ РАЗЪЕХАЛАСЬ ЛИ ПРОЗА С УДАРОМ ТЕМ ЖЕ РАУНДОМ.** Порядок фаз изменился: враг теперь
   подходит и бьёт в одном раунде. Комментатор читает журнал, где эти две строки стоят
   рядом, и обязан рассказать обе. Опасны два исхода: он описывает только подход
   («гоблин бросается к тебе») и молчит про удар, который игрок увидел числом, — или,
   наоборот, описывает два удара там, где был один.

3. **НЕ СБИЛО ЛИ ОТСУТСТВИЕ d20 СУЖДЕНИЕ МОДЕЛИ В БОЮ.** Строка действий в бою стала
   короче: `Аня: бью гоблина` вместо `Аня (d20=14 СИЛ+3, итог 17): бью гоблина`. Раньше
   модель опиралась на число, теперь опоры нет — и это правильно (исход считает код), но
   надо увидеть, не начала ли она выдумывать исход сама.

Заодно проверяется четвёртое, дешёвое: **называет ли тактик тёзок номерами**. Если да,
разведение тёзок на сервере в живой игре просто не понадобится; если нет — понадобится,
и это будет видно.

Затраты: 8 запросов. Ответы печатаются целиком: вердикт по ключевым словам слабый, читает
человек (урок MEASUREMENTS — «замер без чтения глазами даёт ложные и провалы, и успехи»).

Почему восемь, а не четыре. Расстановку врагов выбирает тактик, и с дальнего края поля
он за раунд до отряда не добегает — значит ни «подошёл и ударил», ни реакция при отходе
в первом раунде могут не наступить вовсе. Поэтому последний раунд ставит врага вплотную
хостовой командой `/enemy`: это игровой путь, а не правка состояния, и там провокация
обязана случиться. Провал в этом раунде — дефект кода, а не расстановки.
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

    Урок этапов 8, 23, 24 и 25: подстрока «меч» находится в «клеймом», «обрыв» в «обрывок»,
    «брон» в «бронзовый». Три ложных провала в прошлых замерах были именно из-за этого.
    """
    return re.search(r"(?<![а-яё])" + re.escape(yo(stem)), yo(text)) is not None


def sentences(text):
    return [part.strip() for part in re.split(r"[.!?\n]", yo(text)) if part.strip()]


def about(text, word):
    """Предложения, где упомянуто это слово. Для чтения глазами."""
    return [part for part in sentences(text) if has_stem(part, word)]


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


# Каждый запрос записываем целиком: без сырого ответа нельзя судить, кто виноват —
# модель или разбор. Плюс здесь это единственный способ увидеть, ЧТО уехало в промпт:
# броски из блока действий убраны, и проверить это можно только на живом тексте.
_orig_request_text = GB.request_text
REQUESTS = []


def counting_request_text(settings, prompt, thinking_budget=0):
    raw, model = _orig_request_text(settings, prompt, thinking_budget)
    REQUESTS.append({"model": model, "raw": raw, "prompt": prompt,
                     "thinking": thinking_budget})
    return raw, model


GB.request_text = counting_request_text


def party():
    """Отряд из двоих: воин и волшебница. Снаряжение надето игровым путём."""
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
    mage["inventory"], _ = S.apply_items([], [{"add": True, "item": "кинжал"},
                                             {"add": True, "item": "кожаный доспех"}])
    S.equip_item(mage, "кинжал")
    S.equip_item(mage, "кожаный доспех")
    S.grant_gold(mage, 30 * S.GOLD)
    return {"Гром": hero, "Мира": mage}


def last_raw():
    return REQUESTS[-1]["raw"] if REQUESTS else ""


def last_prompt():
    return REQUESTS[-1]["prompt"] if REQUESTS else ""


def show_raw(title):
    print(f"   --- {title} ---")
    print("   " + str(last_raw()).replace("\n", "\n   "))


def struck_by(log, name):
    """Была ли у этого врага ПОПЫТКА удара в журнале: попадание или промах.

    Попытка, а не урон: спор этапа был про ПОРЯДОК фаз («подошёл — должен ударить сразу»),
    а не про удачу кубика. Натуральная 1 промахивается всегда, и проверка по «hp упало»
    врала бы в одном случае из двадцати.
    """
    return (f"{name} попал по" in log or f"{name}: удар по" in log
            or f"{name}: выстрел по" in log)


def actions_tail(prompt_text):
    """Блок «Действия этого раунда» из промпта. Только он и относится к текущему ходу.

    Искать «d20=» по ВСЕМУ промпту нельзя: дословная история прошлых ходов законно несёт
    броски мирных раундов — вне боя кубик остался. Первый прогон замера на этом и споткнулся:
    в бою броска не было, а в промпте он нашёлся из истории закупки в лавке.
    """
    lines = str(prompt_text or "").splitlines()
    for index, line in enumerate(lines):
        if line.startswith("Действия этого раунда"):
            return "\n".join(lines[index:])
    return ""


async def scenario():
    settings = load_config()
    print(f"модель прозы: {settings.model}")
    print(f"модель боя  : {settings.battle_model or settings.model}")
    spent = 0

    # ---- Без запроса: что вообще просят у модели ----
    print("\n=== состав промпта (без запроса)")
    check("блок ТОРГОВЕЦ есть в мирном формате: в лавку входят из мирной сцены",
          "### ТОРГОВЕЦ" in P.FORMAT)
    check("и модели сказано, зачем он: иначе купить нечего",
          "витрин" in P.FORMAT and "/buy" in P.FORMAT)
    check("товар и цены модели запрещены прямо",
          "цены" in P.FORMAT and "не называй" in P.FORMAT)
    check("у комментатора боя блока нет: лавок на арене не бывает",
          "### ТОРГОВЕЦ" not in P.FORMAT_NO_GOODS)

    if not settings.api_key:
        print("\nКлюча нет: живые запросы пропущены, состав промпта проверен.")
        return spent

    # =================================================================
    # ЧАСТЬ 1. ЛАВКА ОТКРЫВАЕТСЯ ОТЫГРЫШЕМ
    # =================================================================
    srv = make_server()
    srv.state = S.default_state()
    srv.state["players"] = party()
    srv.state["host"] = "Гром"
    srv.state["premise"] = "Отряд собирается в поход к старым шахтам и пополняет припасы."
    srv.state["place"] = "Эль, рыночная площадь"
    srv.state["scene_type"] = "покой"
    srv.state["story"] = ("Утро в Эле. На рыночной площади уже стучат ставни лавок, "
                          "пахнет углём из кузни и травами из-под навеса.")
    writer = W()
    srv.clients[writer] = "Гром"
    writer2 = W()
    srv.clients[writer2] = "Мира"

    print("\n=== запрос 1: игрок ОТЫГРЫВАЕТ приход в лавку — напишет ли модель блок")
    print("   заявка: «иду в кузницу закупиться перед походом»")
    check("торговцев в игре пока нет вовсе", not srv.state["traders"],
          srv.state["traders"])
    srv.actions["Гром"] = "иду в кузницу закупиться оружием перед походом"
    srv.actions["Мира"] = "разглядываю навес травницы"
    await srv.resolve_round()
    spent += 1
    show_raw("сырой ответ рассказчика")
    # Главное наблюдение замера. Провал здесь — не сломанный код, а неназванный блок:
    # витрина не откроется, и жалоба «отыгрыш без меню» вернётся.
    traders = srv.state.get("traders") or {}
    observe("модель написала блок ТОРГОВЕЦ, и лавка появилась",
            bool(traders), list(traders))
    raw_has_block = "ТОРГОВЕЦ" in str(last_raw()).upper()
    observe("маркер ТОРГОВЕЦ виден в сыром ответе", raw_has_block, "")
    print("   объявления игрокам:", writer.texts()[:400])

    if traders:
        # Разбирается ТЕКУЩАЯ лавка, а не первая в реестре, и это тоже правка неверной
        # мерки, а не кода. Модель вправе открыть в одном раунде НЕСКОЛЬКО лавок, и в
        # живом прогоне так и вышло: Гром шёл в кузню, Мира — к навесу травницы, ответ
        # принёс два блока ТОРГОВЕЦ (Торн, кузнец и Марта, травница → лавочник по
        # синонимам). Витрину сервер показывает ТЕКУЩЕЙ лавке — последней открытой,
        # trader_now, — а замер сравнивал её с первой записью реестра и краснел на верном
        # поведении. Проверено дифференциальной пробой на том же ответе модели: дерево до
        # переноса торговли и после дают один sha256, обе лавки в реестре, витрина у
        # Марты в обоих.
        record = S.find_trader(traders, srv.state["place"], "",
                               srv.state.get("trader_now")) or list(traders.values())[0]
        print(f"   лавка: {record['name']}, ремесло {record['trade']}, "
              f"место {record['city']}, {record['place']}")
        print(f"   полка: {[line['name'] for line in record['stock']]}")
        # А вот это уже КОД, и здесь провал — дефект. Модель назвала два слова; всё
        # остальное обязано быть собрано игрой.
        check("ремесло опознано таблицей, а не оставлено словом модели",
              record["trade"] in S.TRADES, record["trade"])
        # Здесь стояла неверная мерка, а не дефект кода: полка сравнивалась с одним
        # базовым списком TRADE_STOCK, а этап 30 добавил добор из TRADE_EXTRA до потолка
        # по размеру поселения (town_stock_limit), и у кузнеца в безымянном поселении на
        # полке 12 позиций, а не три. Проверку писал живой замер этапа 26, добор пришёл
        # позже — этапом 30, и с тех пор она краснела зря. Смысл сохранён: полку
        # собирает КОД по ремеслу, а модель называет только два слова.
        shelf = [line["name"] for line in record["stock"]]
        base = [name for name, _count in S.TRADE_STOCK[record["trade"]]]
        extra = {name for name, _count in S.TRADE_EXTRA.get(record["trade"]) or ()}
        stray = [name for name in shelf if name not in set(base) | extra]
        check("полка начинается с обязательного набора ремесла",
              shelf[:len(base)] == base, shelf)
        check("полка собрана кодом по ремеслу: ни одной вещи мимо таблиц",
              bool(shelf) and not stray, stray or shelf)
        check("полка не выше потолка поселения",
              len(shelf) <= S.town_stock_limit(srv.state.get("town")),
              (len(shelf), S.town_stock_limit(srv.state.get("town"))))
        check("город и место взяты из МЕСТО сцены, а не из блока",
              record["city"] == S.place_city(srv.state["place"]), record["city"])
        check("лавка записана в журнал отряда: потерять торговца нельзя",
              any("торговец" in entry["text"] for entry in srv.state["knowledge"]),
              srv.state["knowledge"])
        check("игрокам объявлено, что витрина открыта",
              "Лавка открыта" in writer.texts(), writer.texts()[-200:])
        # Открыла модель одну лавку или несколько — объявлена обязана быть КАЖДАЯ: игрок,
        # чей герой шёл к другому прилавку, иначе про свою лавку не узнает.
        announced = [rec["name"] for rec in traders.values()
                     if f"Лавка открыта: {rec['name']}" in writer.texts()]
        check("объявлена каждая открытая лавка, а не только последняя",
              len(announced) == len(traders), (announced, list(traders)))
        view = srv.shop_view("Гром")
        check("витрина уехала клиенту тем же раундом",
              view.get("trader") == record["name"] and bool(view.get("goods")),
              (view.get("trader"), record["name"]))
        # И покупка работает СРАЗУ: это и есть проверка «отыгрыш открыл меню».
        writer.sent.clear()
        goods = [line["name"] for line in view.get("goods") or []]
        wanted = next((name for name in goods
                       if S.trader_price(record, name) is not None
                       and S.trader_price(record, name) <= 60 * S.GOLD), None)
        if wanted:
            await srv.buy_item(writer, "Гром", wanted)
            bag = [item["name"] for item
                   in S.clean_inventory(srv.state["players"]["Гром"]["inventory"])]
            check(f"покупка «{wanted}» в открытой отыгрышем лавке прошла",
                  any(S.item_key(name) == S.item_key(wanted) for name in bag), bag)
            print("   после покупки:", writer.texts()[:200])
    else:
        print("   [глазами] блока нет. Смотри сырой ответ выше: если модель описала "
              "лавку прозой, но маркер не поставила, править надо слова в FORMAT, "
              "а не код.")

    # Цены и товар модель называть не вправе: витрины она не видит.
    body = (srv.state.get("story") or "")
    numbers = [part for part in sentences(body)
               if any(has_stem(part, word) for word in ("зм", "золот", "серебр", "монет",
                                                        "цена", "стоит"))
               and re.search(r"\d", part)]
    if numbers:
        print(f"   [глазами] числа рядом с деньгами: {numbers}")
        print("   [глазами] витрины модель не видит; названная цена — обещание, "
              "которого сервер не выполнит.")

    time.sleep(PAUSE)

    # =================================================================
    # ЧАСТЬ 2. БОЙ: ПОДОШЁЛ — УДАРИЛ ТЕМ ЖЕ РАУНДОМ
    # =================================================================
    print("\n=== запрос 2: тактик строит поле (трое одинаковых врагов нарочно)")
    # Трое ОДНОГО вида — ровно тот расклад, на котором ломались тёзки. Плюс сцена
    # заставляет модель поставить их далеко: проверяем именно сближение.
    srv.state["scene_type"] = "бой"
    srv.state["place"] = "Старый тракт у шахт"
    srv.state["story"] = ("С холма к отряду сбегают трое гоблинов с ржавыми тесаками. "
                          "До них ещё десяток шагов открытой дороги.")
    srv.state["battle_log"] = []
    srv.state["mechanics"] = []
    battle = srv.state["battle"]
    battle["active"] = True
    battle["ready"] = False
    battle["width"], battle["height"] = S.suggest_grid(2)
    battle["walls"] = []
    battle["terrain"] = {}
    battle["units"] = {"Гром": {"pos": [1, 6], "is_player": True, "speed": 6},
                       "Мира": {"pos": [1, 8], "is_player": True, "speed": 6}}
    srv.map_attempts = 0
    await srv.build_battle_field(1)
    spent += 1
    show_raw("сырой ответ тактика (поле)")
    foes = {name: unit for name, unit in battle["units"].items()
            if not unit.get("is_player")}
    check("поле построено, враги стоят", bool(foes), list(battle["units"]))
    if not foes:
        return spent
    for name, unit in foes.items():
        print(f"   {name}: клетка {unit['pos']}, тир {unit.get('source')}, "
              f"КД {unit.get('ac')}, hp {unit.get('hp')}")
    # Позиции КОПИЕЙ: foes держит ссылки на те же словари, что battle["units"], и после
    # хода «до» и «после» оказались бы одним и тем же значением.
    before_pos = {name: list(unit["pos"]) for name, unit in foes.items()}
    # Развела ли модель тёзок САМА. «Мимо» здесь — не дефект, а подтверждение, что правка
    # нужна: модель написала три строки «Гоблин», код пронумеровал их, и без разведения
    # на сервере второй и третий ходы отбрасывались бы как повтор имени. Ровно жалоба
    # «сходил только 1 гоблин из троих».
    doubles = [name for name in foes if re.search(r"\s\d+$", name)]
    observe(f"модель назвала тёзок по-разному (иначе номера ставит код): {list(foes)}",
            not doubles, f"пронумеровано кодом: {doubles}")

    time.sleep(PAUSE)

    print("\n=== запросы 3-4: боевой раунд — подошёл и ударил в ОДНОМ раунде")
    battle["ready"] = True
    hero = srv.state["players"]["Гром"]
    mage = srv.state["players"]["Мира"]
    hero["hp"] = 22
    mage["hp"] = 14
    mana_before = mage["mana"]
    writer.sent.clear()
    writer2.sent.clear()
    srv.state["mechanics"] = []
    srv.actions["Гром"] = "жду с мечом, держу строй"
    srv.actions["Мира"] = "смотрю, что будут делать гоблины"
    await srv.resolve_round()
    spent += 2
    # Промпт КОММЕНТАТОРА — последний запрос раунда. В нём и проверяется, что броски ушли.
    commentator = last_prompt()
    tail = actions_tail(commentator)
    print("   блок действий в промпте комментатора:")
    print("   " + tail.replace("\n", "\n   "))
    check("d20 за действие в боевой заявке отсутствует",
          "d20=" not in tail, [line for line in tail.splitlines() if "d20=" in line])
    log = " | ".join(text for entry in (srv.state.get("battle_log") or [])
                     for text in entry["lines"])
    print("   журнал боя:", log)
    print("   механика рассказчику:", srv.state.get("mechanics"))
    print("   объявления игрокам:", writer.texts()[:600])
    # Отдал ли тактик ход КАЖДОМУ тёзке. Это и есть живая проверка правки: он пишет три
    # строки, а различает их или нет — его дело. Отбитых ходов «все тёзки уже сходили»
    # быть не должно ни одного.
    tact_raw = str(REQUESTS[-2]["raw"] if len(REQUESTS) >= 2 else "")
    move_lines = [line.strip() for line in tact_raw.splitlines()
                  if re.search(r"\d+\s*,\s*\d+", line) and not yo(line).startswith("карта")]
    print("   строки блока ХОД от тактика:", move_lines)
    observe(f"тактик дал ход каждому из {len(foes)} врагов: строк {len(move_lines)}",
            len(move_lines) >= len(foes), move_lines)
    moved = [name for name in before_pos
             if battle["units"].get(name, {}).get("pos") != before_pos[name]]
    check("враги сдвинулись по блоку ХОД тактика", bool(moved), moved)
    # Каждый враг должен быть УПОМЯНУТ: сдвинулся, остался на месте с намерением или
    # получил отказ. Молчание о враге — это и есть потерянный ход.
    silent = [name for name in before_pos
              if name not in srv.enemy_intents]
    check("ни один враг не потерян: ход назначен каждому", not silent,
          (silent, list(srv.enemy_intents)))
    # Главная проверка этапа в живом виде: тот, кто ДОШЁЛ вплотную, ударил тем же раундом.
    close = [name for name, unit in battle["units"].items()
             if not unit.get("is_player")
             and min(S.cell_distance(unit.get("pos"), battle["units"][who]["pos"])
                     for who in ("Гром", "Мира")) <= 1]
    print("   вплотную к отряду:", close)
    if close:
        struck = [name for name in close if struck_by(log, name)]
        check("подошедший вплотную враг ударил ТЕМ ЖЕ раундом", bool(struck),
              (close, log))
    else:
        print("   [глазами] никто не дошёл вплотную за один раунд — расстановка была "
              "далёкой. Проверка удара переносится на следующий раунд ниже.")
    check("манна вернулась за раунд", mage["mana"] >= min(mage["mana_max"],
                                                          mana_before + 1),
          (mana_before, mage["mana"], mage["mana_max"]))
    prose = srv.state.get("story") or ""
    print("   --- проза комментатора ---")
    print("   " + prose.replace("\n", "\n   "))
    # Разъехалась ли проза с журналом. Вердикт человеческий: печатаем предложения про
    # удар и про подход, чтобы увидеть, рассказаны ли ОБА события.
    for word in ("удар", "ранил", "промах", "подбег", "сближ", "бросил"):
        parts = about(prose, word)
        if parts:
            print(f"   [разбор] про «{word}»: {parts}")
    print("   [глазами] в прозе должно быть РОВНО то, что в журнале: и сближение, "
          "и удар (или промах) того же врага, без выдуманных попаданий.")
    # Числа механики в прозе — пересказ, которого игрок видеть не должен.
    mech = [part for part in sentences(prose)
            if any(has_stem(part, word) for word in ("кд", "класс брони", "урон", "кубик",
                                                     "бросок", "модификатор", "хп"))
            and re.search(r"\d", part)]
    check("механику числами комментатор не пересказывает", not mech, mech)

    time.sleep(PAUSE)

    print("\n=== запросы 5-6: второй раунд — игрок отбегает из-под меча")
    # Тот самый расклад из жалобы: игрок разрывает дистанцию, враг гонится следом.
    # Реакция обязана сработать, даже если враг догнал.
    hero["hp"] = 22
    mage["hp"] = 14
    writer.sent.clear()
    srv.state["mechanics"] = []
    # Куда отбегать, считает тот же аппарат, что подсвечивает клетки игроку: берём
    # достижимую клетку, максимально далёкую от ближайшего врага. Своё число здесь было бы
    # догадкой — в первом прогоне замера клетка [6,2] оказалась вне бюджета скорости,
    # и отход не состоялся вовсе.
    foe_cells = [unit["pos"] for name, unit in battle["units"].items()
                 if not unit.get("is_player")]
    was_close = bool(foe_cells) and min(
        S.cell_distance(battle["units"]["Гром"]["pos"], cell) for cell in foe_cells) <= 1
    reach = S.reachable_cells(battle, "Гром")
    away = max(reach, key=lambda cell: min(S.cell_distance(list(cell), spot)
                                           for spot in foe_cells)) if reach and foe_cells \
        else None
    print(f"   Гром стоит в {battle['units']['Гром']['pos']}, вплотную к врагу: {was_close}")
    if away:
        await srv.battle_cmd(writer, "Гром", f"move Гром {away[0]} {away[1]}")
        print(f"   Гром отбежал в {list(away)}, origin {srv.round_origin.get('Гром')}")
    else:
        print("   отбегать некуда: достижимых клеток нет")
    srv.actions["Гром"] = "разрываю дистанцию и отхожу к камням"
    srv.actions["Мира"] = "жду и смотрю"
    await srv.resolve_round()
    spent += 2
    log2 = " | ".join(text for entry in (srv.state.get("battle_log") or [])
                      for text in entry["lines"])
    print("   журнал боя (2 раунда):", log2)
    print("   объявления игрокам:", writer.texts()[:600])
    # Второй раунд — второй шанс увидеть «подошёл и ударил»: за один раунд с дальней
    # расстановки враг обычно не добегает, и требовать удара в первом было бы требованием
    # к расстановке тактика, а не к коду.
    close2 = [name for name, unit in battle["units"].items()
              if not unit.get("is_player")
              and min(S.cell_distance(unit.get("pos"), battle["units"][who]["pos"])
                      for who in ("Гром", "Мира")) <= 1]
    print("   вплотную к отряду после второго раунда:", close2)
    if close2:
        struck2 = [name for name in close2 if struck_by(log2, name)]
        check("дошедший вплотную враг ударил в том же раунде (2)", bool(struck2),
              (close2, log2))
    reaction = "вслед уходящему" in log2
    # Провал только когда провокация ОБЯЗАНА была случиться: игрок стоял вплотную и ушёл.
    # Иначе это наблюдение — расстановка тактика от нас не зависит.
    if was_close and away:
        check("уход из-под меча дал ответный удар", reaction, log2)
    else:
        observe("ответный удар вслед (если было от кого уходить)", reaction, log2)
    prose2 = srv.state.get("story") or ""
    print("   --- проза комментатора (2) ---")
    print("   " + prose2.replace("\n", "\n   "))
    if reaction:
        parts = [part for part in sentences(prose2)
                 if any(has_stem(part, word) for word in ("вслед", "в спину", "спину",
                                                          "открыл", "отход", "отступ"))]
        observe("комментатор рассказал про удар вслед", bool(parts), parts)
    check("во втором боевом промпте броска за действие тоже нет",
          "d20=" not in actions_tail(last_prompt()), "")

    time.sleep(PAUSE)

    print("\n=== запросы 7-8: реакция ГАРАНТИРОВАННО — врага ставим вплотную сами")
    # Первые два раунда реакцию не проверили: расстановку выбирает тактик, и вплотную
    # к отходящему игроку врага может не оказаться. Ставим его хостовой командой /enemy —
    # это игровой путь, а не правка состояния, — и тогда провокация ОБЯЗАНА случиться.
    # Ровно тот расклад из жалобы: «отбегал, а атаки по реакции не было».
    hero["hp"] = 22
    for name in [unit for unit in list(battle["units"]) if not battle["units"][unit].get("is_player")]:
        battle["units"].pop(name, None)
    battle["units"]["Гром"]["pos"] = [7, 7]
    srv.state["players"]["Мира"]["hp"] = 14
    battle["units"]["Мира"]["pos"] = [7, 9]
    writer.sent.clear()
    srv.state["battle_log"] = []
    srv.state["mechanics"] = []
    await srv.enemy_cmd(writer, "Гром", "Головорез 8 7")
    print("   поставлен вплотную:", battle["units"].get("Головорез", {}).get("pos"))
    check("враг стоит вплотную к Грому",
          S.cell_distance(battle["units"]["Головорез"]["pos"],
                          battle["units"]["Гром"]["pos"]) <= 1,
          battle["units"].get("Головорез"))
    # Отбегаем на максимум от него: клетку выбирает тот же reachable_cells, что подсветка.
    reach2 = S.reachable_cells(battle, "Гром")
    far = max(reach2, key=lambda cell: S.cell_distance(
        list(cell), battle["units"]["Головорез"]["pos"]))
    await srv.battle_cmd(writer, "Гром", f"move Гром {far[0]} {far[1]}")
    print(f"   Гром отбежал {srv.round_origin.get('Гром')} → {list(far)}, "
          f"дистанция до врага "
          f"{S.cell_distance(list(far), battle['units']['Головорез']['pos'])}")
    writer.sent.clear()
    srv.actions["Гром"] = "отскакиваю от головореза за камни"
    srv.actions["Мира"] = "жду"
    await srv.resolve_round()
    spent += 2
    log3 = " | ".join(text for entry in (srv.state.get("battle_log") or [])
                      for text in entry["lines"])
    print("   журнал боя:", log3)
    print("   объявления игрокам:", writer.texts()[:600])
    # Вот это уже безусловный провал, если не сработало: игрок стоял вплотную и ушёл.
    check("уход из-под меча дал ответный удар в спину",
          "вслед уходящему Гром" in log3, log3)
    # Повод ищем в ПРОМПТЕ комментатора, а не в состоянии: после удачного раунда сервер
    # вычитает механику из состояния (пересказывать её каждый раунд незачем), и к этому
    # моменту список уже пуст. Промпт — единственное место, где видно, что модель ЗНАЛА
    # причину удара, а не только его исход.
    prompt3 = last_prompt()
    check("повод удара уехал рассказчику словами, а не только исход",
          "разорвал дистанцию" in prompt3,
          [line for line in prompt3.splitlines() if "уходящ" in line])
    prose3 = srv.state.get("story") or ""
    print("   --- проза комментатора (3) ---")
    print("   " + prose3.replace("\n", "\n   "))
    parts3 = [part for part in sentences(prose3)
              if any(has_stem(part, word) for word in ("вслед", "спину", "открыл",
                                                       "отход", "отступ", "отскок",
                                                       "разрыв"))]
    observe("комментатор рассказал про удар вслед уходящему", bool(parts3), parts3)
    print("   [глазами] удар в спину — не обычный замах: в прозе должно читаться, "
          "что герой открылся, разрывая дистанцию.")
    return spent


spent = asyncio.run(scenario())
print(f"\n=== запросов потрачено: {spent}")
print(f"=== провалено {len(bad)}, наблюдений мимо {len(soft)}")
for name in bad:
    print("   провал:", name)
for name in soft:
    print("   наблюдение:", name)
sys.exit(1 if bad else 0)
