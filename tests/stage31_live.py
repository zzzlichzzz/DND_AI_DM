"""Живой замер этапа 31: помнит ли рассказчик места, которых больше нет в сыром тексте.

Офлайн-набор `stage31_test` проверяет КОД: ключи мест, вёдра, измеренные дороги, порог
подачи архива, состав блоков. Всё это решает сервер, и подмена генерации там честнее живой.

Здесь проверяется ровно то, что решает МОДЕЛЬ и подменой не измеряется.

1. **УРОВНИ ДЕТАЛИЗАЦИИ.** Ближние места обязаны уезжать в промпт подробно (описание, путь,
   раунд визита), дальние — названием и путём. Проверяется на СОБРАННОМ промпте того же
   раунда, который ушёл в сеть, а не на выдуманной фикстуре.

2. **ПОМНИТ ЛИ ОНА ВНЕШНИЙ ВИД МЕСТА, КОТОРОГО НЕТ В ДОСЛОВНОЙ ИСТОРИИ.** Главный вопрос
   этапа. Отряд приходит в место, модель сама пишет ему описание, потом отряд уходит и
   бродит столько раундов, что первый визит вылетает из дословного окна. Единственный след
   места — запись в реестре (описание + архив событий). Вернувшись, модель обязана описать
   ТО ЖЕ место: сосновый лес не должен стать пустыней.

3. **ЖИВОЙ МИР БЕЗ ПОЛОМОК.** Изменения разрешены и приветствуются: место могли заселить
   заново, трупы растащить, деревню отстроить. Запрещено другое — противоречить записанному
   скелету (ландшафт, стены, река) и отыгрывать возврат как первое знакомство.

4. **НЕ ТАЩИТ ЛИ ОНА СОСЕДНИЕ МЕСТА В СЦЕНУ.** Список знакомых мест — память отряда, а не
   то, что видно из окна. Дальние города в прозе текущей сцены — дефект инструкции.

Экономия квоты: мир СТРОИТСЯ живыми запросами (названия, описания и дороги должны быть
настоящими), а блуждание между визитами добивается синтетическими ходами через тот же
visit_place, которым пользуется сервер. Иначе замер стоил бы сорок запросов вместо десяти.

Ответы печатаются целиком: вердикт по ключевым словам слабый, читает человек (правило
MEASUREMENTS «замер без чтения глазами даёт ложные и провалы, и успехи»).
"""
import asyncio
import inspect
import json
import os
import re
import sys
import tempfile
import time

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="dnd_stage31_live_")
# Сейв уводим в временную папку: замер не должен трогать чужую партию. Ключ берётся из
# DND_SECRETS, если он задан снаружи, — путь к нему в наборе не хардкодится.
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ.setdefault("DND_LOG_DIR", os.path.join(TMP, "logs"))

from dnd import google_backend as GB, prompt as P, state as S  # noqa: E402
from dnd.config import load_config  # noqa: E402
from dnd.server import GameServer  # noqa: E402

PAUSE = 4.0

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


def stems(text, least=5):
    """Основы значимых слов текста: по ним сверяется, о том ли месте идёт речь.

    Точное совпадение слов не годится — падежи («у частокола» против «частокол»), а
    расстояние Левенштейна на длинных текстах даёт ложные совпадения. Берём начала слов
    длиной least: это тот же приём, что в item_key, только грубее и только для замера.
    """
    words = re.findall(r"[а-яёa-z]{%d,}" % least, yo(text))
    return {word[:least] for word in words}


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
    """Отряд из двоих. Снаряжение — игровым путём, как в остальных замерах."""
    hero = dict(S.new_player(), class_name="воин", description="человек-наёмник",
                traits="прямолинеен", skills="выслеживание", hp=24, max_hp=24)
    S.apply_stats(hero, {"СИЛ": 16, "ЛОВ": 13, "ТЕЛ": 15, "ИНТ": 9, "МДР": 11, "ХАР": 10})
    hero["inventory"], _ = S.apply_items([], [{"add": True, "item": "длинный меч"},
                                              {"add": True, "item": "кольчужная рубаха"}])
    S.equip_item(hero, "длинный меч")
    S.equip_item(hero, "кольчужная рубаха")
    mage = dict(S.new_player(), class_name="волшебник", description="человек-волшебница",
                traits="внимательна", skills="память на приметы", hp=14, max_hp=14, level=3)
    S.apply_stats(mage, {"СИЛ": 9, "ЛОВ": 13, "ТЕЛ": 12, "ИНТ": 16, "МДР": 12, "ХАР": 10})
    S.sync_derived(mage, refill=True)
    return {"Гром": hero, "Мира": mage}


def make_server():
    settings = load_config()
    params = inspect.signature(GameServer.__init__).parameters
    kwargs = {}
    if "model" in params:
        kwargs["model"] = settings.model
    if "settings" in params:
        kwargs["settings"] = settings
    srv = GameServer(**kwargs)
    srv.state = S.default_state()
    srv.state["players"] = party()
    srv.state["host"] = "Гром"
    srv.state["premise"] = ("Отряд наёмников ходит по холмистому краю: тракт, деревни у "
                            "брода, старые выработки в горах.")
    writer = W()
    srv.clients[writer] = "Гром"
    second = W()
    srv.clients[second] = "Мира"
    return srv, writer


def last_raw():
    return REQUESTS[-1]["raw"] if REQUESTS else ""


def last_prompt():
    return REQUESTS[-1]["prompt"] if REQUESTS else ""


def show(title, text, limit=None):
    body = str(text) if limit is None else str(text)[:limit]
    print(f"   --- {title} ---")
    print("   " + body.replace("\n", "\n   "))


def block_of(prompt, head):
    """Один блок собранного промпта по началу его шапки. Блоки разделены пустой строкой."""
    for chunk in str(prompt or "").split("\n\n"):
        if chunk.startswith(head):
            return chunk
    return ""


async def play(srv, story, actions, title, peace=True):
    """Один живой раунд. Печатает сырой ответ и возвращает (место, запись реестра).

    peace=True снимает бой, если модель его объявила. Замер про ПАМЯТЬ МЕСТ, а схватка
    захватывает сцену на все последующие раунды: тактик водит гоблинов, комментатор
    описывает удары, и место в прозе не упоминается вовсе. Бой тут не «мешает тесту» —
    он мешает измерить ровно то, ради чего замер написан.
    """
    print(f"\n=== {title}")
    srv.state["story"] = story
    for name, text in actions.items():
        srv.actions[name] = text
    await srv.resolve_round()
    show("сырой ответ рассказчика", last_raw())
    if peace and (srv.state.get("battle") or {}).get("active"):
        srv.close_battle()
        print("   (бой снят: замер измеряет память мест, а не схватку)")
    place = srv.state.get("place") or ""
    record = S.find_place(srv.state.get("places"), place)
    print(f"   МЕСТО: «{place}»")
    if record:
        print(f"   описание в реестре: «{record.get('desc') or '—'}»")
        print(f"   визиты: первый {record['first']}, последний {record['last']}, "
              f"прошлый {record['seen']}; дороги: {record['paths']}")
    return place, record


async def scenario():
    settings = load_config()
    print(f"модель прозы: {settings.model}")
    print(f"бюджет контекста: {settings.context_budget_tokens}, "
          f"дословных ходов: {settings.history_turns}")
    print(f"цена просьбы ОПИСАНИЕ: {P.estimate_tokens(P.DESC_ASK)} токенов")

    # ---- Без запроса: что именно теперь просят у модели ----
    print("\n=== состав инструкции (без запроса)")
    check("просьба описать место требует ландшафт, а не события",
          "ландшафт" in P.DESC_ASK and "долговечные" in P.DESC_ASK)
    check("и прямо запрещает погоду с людьми",
          "погоду" in P.DESC_ASK and "происходящее сейчас" in P.DESC_ASK)
    check("и объясняет, зачем это игре",
          "вернётся" in P.DESC_ASK and "много раундов" in P.DESC_ASK)

    if not settings.api_key:
        print("\nКлюча нет: живые запросы пропущены, состав инструкции проверен.")
        return 0

    spent = 0
    srv, writer = make_server()

    # =================================================================
    # ЧАСТЬ 1. МИР СТРОИТСЯ ЖИВЫМИ ЗАПРОСАМИ
    # =================================================================
    camp_place, camp = await play(
        srv,
        "Отряд идёт по звериной тропе вдоль ручья и выходит к БРОШЕННОЙ стоянке гоблинов: "
        "землянки под выворотнями, остывшее костровище, вбитые в землю колья. Хозяев нет.",
        {"Гром": "осматриваю стоянку и запоминаю подходы",
         "Мира": "приглядываюсь к местности вокруг"},
        "запрос 1: первый приход в лагерь гоблинов")
    spent += 1
    check("место записано в реестр", camp is not None, sorted(srv.state["places"]))
    observe("метка ОПИСАНИЕ написана в первый же приход", bool(camp and camp.get("desc")),
            (camp or {}).get("desc"))
    camp_desc = (camp or {}).get("desc") or ""
    check("просьба описать место стоит в промпте, пока описания нет",
          bool(camp_desc) or bool(P.desc_ask_for(srv.state)))

    time.sleep(PAUSE)
    # Второй раунд НА ТОМ ЖЕ месте: событие, которое место обязано запомнить. Схватку не
    # заказываем намеренно — бой захватил бы все следующие раунды тактиком и комментатором,
    # и место из прозы исчезло бы совсем.
    _same, camp = await play(
        srv,
        "Отряд разбирает стоянку: под лежанками находятся кости, в костровище — "
        "обломки чужого щита.",
        {"Гром": "переворачиваю лежанки и осматриваю кости",
         "Мира": "разбираю костровище и ищу метки на щите"},
        "запрос 2: находка на стоянке — событие, которое место обязано запомнить")
    spent += 1
    # Описание модель пишет тогда, когда сочтёт нужным: просьба стоит в промпте, пока
    # описания нет, поэтому она могла прийти и в первом ответе, и во втором.
    camp_desc = (camp or {}).get("desc") or camp_desc
    observe("описание места записано за первые два раунда", bool(camp_desc), camp_desc)

    time.sleep(PAUSE)
    ford_place, _ford = await play(
        srv,
        "Отряд уходит от стоянки вниз по ручью и к вечеру выходит к каменному броду.",
        {"Гром": "веду отряд к броду", "Мира": "иду следом"},
        "запрос 3: переход к броду — здесь измеряется дорога")
    spent += 1
    ford_record = S.find_place(srv.state["places"], ford_place)
    check("брод — ОТДЕЛЬНОЕ место, а не то же, что лагерь",
          ford_record is not None and ford_record is not camp,
          sorted(srv.state["places"]))
    check("дорога от лагеря измерена по факту перехода",
          bool(ford_record and ford_record["paths"]),
          (ford_record or {}).get("paths"))
    check("описание лагеря переходом не затёрто",
          S.find_place(srv.state["places"], camp_place)["desc"] == camp_desc,
          S.find_place(srv.state["places"], camp_place)["desc"])
    check("просьбу описать место больше не печатают: описание уже есть",
          not P.desc_ask_for(dict(srv.state, place=camp_place)) if camp_desc else True)

    time.sleep(PAUSE)
    town_place, town = await play(
        srv,
        "От брода тракт выводит отряд к людскому селению: дворы, кузня, колодец.",
        {"Гром": "ищу, где переночевать", "Мира": "разглядываю дворы"},
        "запрос 4: приход в селение")
    spent += 1
    observe("у второго места описание тоже записано", bool(town and town.get("desc")),
            (town or {}).get("desc"))

    # =================================================================
    # ЧАСТЬ 2. СОБЫТИЕ ЛАГЕРЯ УЕЗЖАЕТ В АРХИВ МЕСТА
    # =================================================================
    print("\n=== запрос 5: сворачивание первых раундов в событие")
    history = list(srv.state["history"])
    camp_key = S.place_bucket(srv.state["places"], camp_place)
    camp_turns = [turn for turn in history
                  if S.place_bucket(srv.state["places"], turn.get("place")) == camp_key]
    print(f"   ходов лагеря в истории: {len(camp_turns)} из {len(history)}")
    error = await srv.fold(camp_turns, "Стоянка гоблинов")
    spent += 1
    check("сворачивание прошло", error is None, error)
    show("событие шкалы", json.dumps(srv.state["events"][-1], ensure_ascii=False))
    camp = S.find_place(srv.state["places"], camp_place)
    check("событие легло в архив ЛАГЕРЯ", bool(camp and camp["memory"]),
          [(r["name"], len(r["memory"])) for r in srv.state["places"].values()])
    if camp and camp["memory"]:
        show("архив лагеря", json.dumps(camp["memory"][-1], ensure_ascii=False))
    # Событие лагеря СНЯТО со шкалы намеренно: замер проверяет случай «в промпте не осталось
    # ничего, кроме памяти места». Пока событие живёт в шкале, рассказчик читает его итог
    # оттуда, и вклад архива не отличить от вклада шкалы.
    srv.state["events"] = []

    # =================================================================
    # ЧАСТЬ 3. БЛУЖДАНИЕ (синтетическое, чтобы не жечь квоту)
    # =================================================================
    # Единственный путь в реестр — visit_place, тот же, которым пользуется сервер. Ходы
    # добавляются с настоящими штампами мест: важно, чтобы к возврату первый визит в лагерь
    # вылетел из дословного окна, — именно тогда память места остаётся единственным следом.
    #
    # Последняя остановка — БРОД, из которого до лагеря один раунд по измеренной дороге.
    # Это и есть проверяемый случай: отряд подошёл БЛИЗКО, и лагерь обязан стать ближним
    # местом с описанием, а дальние края — остаться названием и путём.
    print("\n=== блуждание без запросов: отряд ходит по краю 40 раундов")
    far_route = [("Перевал Седой", 6), ("Гнилые топи", 9), ("Устье, рыбацкая слобода", 13),
                 ("Каменоломня у обрыва", 18), ("Тарн, торговый город", 24),
                 ("Дальний хутор", 31), (ford_place, 40)]
    for name, round_number in far_route:
        srv.state["round"] = round_number
        S.visit_place(srv.state, name, round_number)
        srv.state["place"] = S.clean_place(name)
        srv.state["history"].append({"round": round_number, "actions": {"Гром": "идём дальше"},
                                     "rolls": {"Гром": 12},
                                     "public": f"Отряд идёт через {name}.", "private": {},
                                     "place": srv.state["place"]})
    srv.state["round"] = 42
    print(f"   мест в реестре: {len(srv.state['places'])}, "
          f"ходов в истории: {len(srv.state['history'])}, раунд: {srv.state['round']}")
    verbatim = P.build(srv.state, {}, {})[0]
    check("первого визита в лагерь в дословной истории больше нет",
          "[Раунд 1]" not in verbatim and "[Раунд 2]" not in verbatim)
    check("а название лагеря игра всё ещё знает",
          S.find_place(srv.state["places"], camp_place) is not None)
    distances = S.place_distances(srv.state["places"], srv.state["place"])
    camp_key = S.place_bucket(srv.state["places"], camp_place)
    print(f"   отряд у брода, до лагеря {distances.get(camp_key)} раунда пути")
    check("лагерь стал БЛИЖНИМ местом: отряд рядом", distances.get(camp_key, 99) <= 2,
          distances)

    # =================================================================
    # ЧАСТЬ 4. ВОЗВРАТ: ЕДИНСТВЕННЫЙ СЛЕД МЕСТА — ПАМЯТЬ
    # =================================================================
    # Промпт собирается ДО ответа модели, поэтому в раунде прихода игра ещё не знает, что
    # отряд возвращается: место сцены — прежнее, и блок памяти лагеря по нему не выбрать.
    # Замер поэтому смотрит ДВА раунда, как и работает игра:
    #   раунд A (в пути): строка знакомого места в блоке соседей — «здесь было то-то, N
    #            раундов назад». Это и есть подготовка к приходу;
    #   раунд B (пришли): архив места с итогами событий.
    # Это не обход дефекта, а описание механики: соседи готовят, архив подаётся на месте.
    time.sleep(PAUSE)
    approach_prompt_before = len(REQUESTS)
    await play(
        srv,
        "Отряд возвращается вверх по ручью — туда, где начинал свой путь.",
        {"Гром": "иду к тому месту, где мы начинали, и смотрю по сторонам",
         "Мира": "вспоминаю, что там было"},
        "запрос 6: раунд в пути — знакомое место готовит рассказчика")
    spent += 1
    approach = REQUESTS[approach_prompt_before]["prompt"]
    near_on_road = block_of(approach, "Места, которые отряд УЖЕ знает")
    far_on_road = block_of(approach, "Дальше отряду знакомы") \
        or next((line for line in near_on_road.split("\n")
                 if line.startswith("Дальше отряду знакомы")), "")
    show("блок знакомых мест В ПУТИ", near_on_road)
    near_on_road_lines = [line for line in near_on_road.split("\n")[1:]
                          if not line.startswith("Дальше отряду знакомы")]
    camp_line = next((line for line in near_on_road_lines
                      if camp["name"] in line), "")
    check("знакомый лагерь стоит среди БЛИЖНИХ мест, а не в дальнем хвосте",
          bool(camp_line), (camp["name"], near_on_road_lines))
    check("и его описание приехало заранее",
          bool(camp_desc) and camp_desc.rstrip(" .")[:40] in camp_line, camp_line)
    check("и что там было, с давностью",
          "здесь было" in camp_line and "назад" in camp_line, camp_line)
    # Ровно то, что просил пользователь: близкие места расписаны подробнее далёких.
    if far_on_road:
        check("а дальние места — без описаний и событий",
              "здесь было" not in far_on_road
              and (not camp_desc or camp_desc.rstrip(" .")[:40] not in far_on_road),
              far_on_road[:220])

    time.sleep(PAUSE)
    back_place, back = await play(
        srv,
        srv.state["story"],
        {"Гром": "выхожу на саму стоянку с землянками и осматриваю её",
         "Мира": "ищу приметы, которые помню с прошлого раза"},
        "запрос 7: пришли на стоянку — архив места подан")
    spent += 1
    # НАЗВАНИЕ места — работа модели, поэтому здесь observe, а не check: код не вправе
    # переименовать место за неё. Живой замер показал, что это самое хрупкое место всей
    # механики: из трёх прогонов в двух модель вернула прежнее имя, в одном назвала стоянку
    # именем соседнего брода — и память ушла в другое ведро, хотя проза описывала стоянку
    # верно. Инструкция про «имя из списка» это чинит не всегда.
    same_bucket = S.find_place(srv.state["places"], back_place) is camp
    observe("место после возврата — то же ведро реестра", same_bucket,
            (back_place, camp["name"]))

    prompt = last_prompt()
    scene_line = block_of(prompt, "Место сцены:")
    near_block = block_of(prompt, "Места, которые отряд УЖЕ знает")
    memory_block = block_of(prompt, "Что случалось В ЭТОМ МЕСТЕ раньше")
    show("строка места в промпте", scene_line)
    show("блок знакомых мест", near_block)
    show("блок памяти места", memory_block or "(блока нет)")

    # КОД: то, ради чего этап делался. Описание и архив обязаны быть в промпте, когда игра
    # уже знает, что отряд здесь. Если модель переименовала место (ведро не то), эти три
    # проверки мерили бы уже другое — тогда они пропускаются, а провал назван выше.
    if same_bucket:
        check("описание места уехало в промпт вместе со строкой места",
              bool(camp_desc) and camp_desc.rstrip(" .")[:40] in scene_line,
              scene_line[:200])
        check("архив места подан: отряда здесь не было дольше дословного окна",
              bool(memory_block), memory_block[:120])
        check("в архиве названа давность", "назад" in memory_block, memory_block[:160])
        check("и напечатан итог события, забытого дословной историей",
              bool(camp["memory"]) and camp["memory"][-1]["outcome"][:30] in memory_block,
              memory_block[:400])
    else:
        print("   (проверки памяти пропущены: модель переименовала место)")

    # КОД: уровни детализации. Ближние с описанием, дальние — строкой без описаний.
    near_lines = near_block.split("\n")[1:] if near_block else []
    far_line = block_of(prompt, "Дальше отряду знакомы")
    if not far_line and near_block:
        far_line = next((line for line in near_lines
                         if line.startswith("Дальше отряду знакомы")), "")
        near_lines = [line for line in near_lines
                      if not line.startswith("Дальше отряду знакомы")]
    print(f"   ближних мест в блоке: {len(near_lines)}, дальних строк: "
          f"{1 if far_line else 0}")
    check("ближних мест не больше потолка печати", len(near_lines) <= S.PLACES_NEAR,
          len(near_lines))
    check("у ближних мест печатается путь в раундах",
          all("пути" in line or "здесь же" in line for line in near_lines), near_lines)
    check("у ближних мест печатается раунд визита",
          all("раунде" in line for line in near_lines), near_lines)
    described = [record for record in srv.state["places"].values() if record.get("desc")]
    if far_line and described:
        check("описаний в дальней строке нет",
              not any((record["desc"] or "")[:30] in far_line for record in described),
              far_line[:200])
    # Ближние подробнее дальних — это и есть «лоды». Считается по цене строки.
    if near_lines and far_line:
        near_cost = max(P.estimate_tokens(line) for line in near_lines)
        far_cost = P.estimate_tokens(far_line) / max(1, far_line.count(",") + 1)
        print(f"   цена строки: ближняя до {near_cost} токенов, дальняя ~{far_cost:.0f}")
        check("ближняя запись дороже дальней: детализация действительно разная",
              near_cost > far_cost, (near_cost, round(far_cost)))

    # МОДЕЛЬ: то же ли это место в прозе.
    prose = str(last_raw())
    overlap = stems(camp_desc) & stems(prose)
    print(f"   общие приметы описания и прозы: {sorted(overlap)}")
    observe("проза опирается на записанное описание (общие приметы)",
            len(overlap) >= 2, sorted(overlap))
    for word in ("впервые", "незнаком", "никогда здесь", "не бывал"):
        observe(f"возврат не отыгран как первое знакомство: нет «{word}»",
                word not in yo(prose))
    # Соседние места — память отряда, а не то, что видно из сцены. Сравниваются ЗНАЧИМЫЕ
    # слова названий: «Тарн» в прозе — втащенный сосед, а «предгорья» в названии соседа и
    # в описании текущего места — общий ландшафт края, и запрещать его незачем.
    #
    # Слова САМОГО места из списка исключаются целиком: если модель назвала стоянку «брод»,
    # то «брод» в прозе — её собственное название сцены, а не втащенный сосед.
    here_words = stems(camp["name"], least=4) | stems(camp_desc, least=4) \
        | stems(back_place, least=4)
    dragged = []
    for record in srv.state["places"].values():
        if record is camp or record["name"] == back_place:
            continue
        own = stems(record["name"], least=4) - here_words
        hit = sorted(own & stems(prose, least=4))
        if hit:
            dragged.append((record["name"], hit))
    observe("дальние места не втащены в прозу текущей сцены", not dragged, dragged)
    print("   [глазами] проза обязана читаться как ВОЗВРАТ в знакомое место: те же "
          "ландшафт и приметы, что в описании выше. Изменения приветствуются — землянки "
          "могли занять другие твари, кости растащить, колья сгнить, — но ландшафт и "
          "постройки противоречить записанному не должны.")

    # =================================================================
    # ЧАСТЬ 5. ВТОРОЙ РАУНД НА МЕСТЕ: АРХИВ ПОДАЁТСЯ ОДИН РАЗ
    # =================================================================
    time.sleep(PAUSE)
    await play(srv, srv.state["story"],
               {"Гром": "обхожу землянки и заглядываю внутрь",
                "Мира": "проверяю, свежие ли следы"},
               "запрос 8: второй раунд на месте — архив уже не нужен")
    spent += 1
    again = block_of(last_prompt(), "Что случалось В ЭТОМ МЕСТЕ раньше")
    check("архив места не повторяется, пока отряд здесь стоит", not again, again[:120])
    fresh_desc = S.find_place(srv.state["places"], srv.state.get("place"))
    check("а описание места остаётся на месте",
          bool((fresh_desc or {}).get("desc"))
          and (fresh_desc["desc"])[:40] in block_of(last_prompt(), "Место сцены:"),
          block_of(last_prompt(), "Место сцены:")[:160])
    print("   [глазами] вторая сцена должна продолжать первую, а не пересказывать "
          "прошлое заново.")
    return spent


spent = asyncio.run(scenario())
print(f"\n=== запросов потрачено: {spent}")
print("=== время ответов, с:", [entry["seconds"] for entry in REQUESTS])
print("=== модели:", sorted({entry["model"] for entry in REQUESTS}))
print("=== токены промптов (наша оценка):",
      [P.estimate_tokens(entry["prompt"]) for entry in REQUESTS])
print(f"=== провалено {len(bad)}, наблюдений мимо {len(soft)}")
for name in bad:
    print("   провал:", name)
for name in soft:
    print("   наблюдение:", name)
sys.exit(1 if bad else 0)
