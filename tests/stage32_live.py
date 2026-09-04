"""Живой замер этапа 32: чертит ли модель карту края своими словами.

Офлайн-набор `stage32_test` проверяет КОД: гекс-арифметику, укладку, константность клетки,
чистку сейва, приватность карты. Всё это решает сервер, и подмена генерации там честнее.

Здесь проверяется ровно то, что решает МОДЕЛЬ и подменой не измеряется.

1. **ПИШЕТ ЛИ ОНА МЕТКУ СТОРОНА.** Метка новая, четвёртая в хвосте после ТИП, МЕСТО и
   РАЗМЕРА, и просьба висит только пока у места нет клетки. Молчание не ломает раунд, но
   оставляет место вне карты — а место без клетки не рисуется вовсе.

2. **СОВПАДАЕТ ЛИ СТОРОНА С ЗАЯВКОЙ.** Игрок говорит «идём на северо-восток», и сторона
   обязана совпасть: по ней кладётся КОНСТАНТА места, и исправить её потом нечем. Это
   единственная проверка, где у нас есть ожидаемый ответ, — им и мерим.

3. **СОГЛАСЕН ЛИ ВИД С ОПИСАНИЕМ.** Модель пишет и вид одним словом, и описание фразой.
   Если она называет место горами, а описывает болото, игрок увидит клетку не того цвета.

4. **СКОЛЬКО МЕСТ ОСТАЁТСЯ ВНЕ КАРТЫ.** Главное число этого замера. Просьба появляется
   в промпте СЛЕДУЮЩЕГО раунда после прихода (промпт собирается до ответа), поэтому у
   отряда, который уходит дальше каждый раунд, место может остаться без клетки навсегда.
   Замер показывает, дырявая карта или нет, — и от этого числа зависит, нужна ли постоянная
   строка в формате вместо разовой просьбы (98 токенов против 175 разово).

5. **ГЕОМЕТРИЯ ПОСЛЕ ЖИВОГО ПРОГОНА.** Совпадают ли измеренные дороги с расстояниями на
   сетке, нет ли слипшихся клеток, не переехало ли место после возврата.

Запросов: 8. Ответы печатаются целиком — вердикт по ключевым словам слабый, читает человек
(правило MEASUREMENTS: «замер без чтения глазами даёт ложные и провалы, и успехи»).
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
TMP = tempfile.mkdtemp(prefix="dnd_stage32_live_")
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
    hero = dict(S.new_player(), class_name="воин", description="человек-наёмник",
                traits="прямолинеен", skills="выслеживание", hp=24, max_hp=24)
    S.apply_stats(hero, {"СИЛ": 16, "ЛОВ": 13, "ТЕЛ": 15, "ИНТ": 9, "МДР": 11, "ХАР": 10})
    hero["inventory"], _ = S.apply_items([], [{"add": True, "item": "длинный меч"}])
    S.equip_item(hero, "длинный меч")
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
    srv.state["premise"] = ("Отряд наёмников идёт по холмистому краю: тракт, броды, "
                            "старые выработки в горах, деревни у воды.")
    writer = W()
    srv.clients[writer] = "Гром"
    second = W()
    srv.clients[second] = "Мира"
    return srv


def last_raw():
    return REQUESTS[-1]["raw"] if REQUESTS else ""


def last_prompt():
    return REQUESTS[-1]["prompt"] if REQUESTS else ""


def marker(raw, word):
    """Значение метки из СЫРОГО ответа. Набор не пользуется тестируемым парсером."""
    found = re.search(r"(?im)^[\s*_>#]*" + word + r"[\s*_:\-]*(.+)$", str(raw or ""))
    return found.group(1).strip(" *_#") if found else ""


def show(title, text):
    print(f"   --- {title} ---")
    print("   " + str(text).replace("\n", "\n   "))


def snapshot(srv):
    """Реестр мест одной строкой на место: клетка, вид, дороги."""
    rows = []
    for key, record in (srv.state.get("places") or {}).items():
        rows.append(f"      {record['name'][:34]:34} cell={str(record['cell']):10} "
                    f"kind={record['kind'] or '—':10} paths={record['paths']}")
    return "\n".join(rows)


async def play(srv, story, actions, title, peace=True):
    """Один живой раунд. Возвращает (место, запись, была ли просьба СТОРОНА в промпте)."""
    print(f"\n=== {title}")
    asked = bool(P.side_ask_for(srv.state))
    srv.state["story"] = story
    for name, text in actions.items():
        srv.actions[name] = text
    await srv.resolve_round()
    show("сырой ответ рассказчика", last_raw())
    if peace and (srv.state.get("battle") or {}).get("active"):
        srv.close_battle()
        print("   (бой снят: замер измеряет карту, а не схватку)")
    place = srv.state.get("place") or ""
    record = S.find_place(srv.state.get("places"), place)
    print(f"   просьба СТОРОНА была в промпте: {'да' if asked else 'нет'}")
    print(f"   МЕСТО: «{place}»")
    print(f"   метки модели: СТОРОНА «{marker(last_raw(), 'СТОРОНА')}», "
          f"ВИД «{marker(last_raw(), 'ВИД')}»")
    if record:
        print(f"   запись: cell={record['cell']} kind={record['kind'] or '—'} "
              f"paths={record['paths']}")
    print("   реестр:")
    print(snapshot(srv))
    return place, record, asked


async def scenario():
    settings = load_config()
    print(f"модель прозы: {settings.model}")
    print(f"бюджет контекста: {settings.context_budget_tokens}")

    # ---- Без запроса: что именно просят у модели ----
    print("\n=== состав просьбы (без запроса)")
    check("просьба называет все шесть сторон",
          all(side in P.SIDE_ASK for side in S.MAP_SIDES))
    check("и все семь видов", all(kind in P.SIDE_ASK for kind in S.PLACE_KINDS))
    check("и не просит восток с западом отдельными сторонами",
          "восток" not in P.SIDE_ASK.replace("северо-восток", "").replace("юго-восток", ""))
    check("и говорит, что расстояние игра измерила сама", "измерила" in P.SIDE_ASK)
    print(f"   цена просьбы: {P.estimate_tokens(P.SIDE_ASK)} токенов, "
          f"вместе с ОПИСАНИЕМ {P.estimate_tokens(P.SIDE_ASK + P.DESC_ASK)}")

    if not settings.api_key:
        print("\nКлюча нет: живые запросы пропущены, состав просьбы проверен.")
        return 0

    spent = 0
    srv = make_server()
    sides_said = []
    kinds_said = []

    # =================================================================
    # ЧАСТЬ 1. ПЕРВОЕ МЕСТО: КЛЕТКА БЕЗ СТОРОНЫ
    # =================================================================
    first_place, first, asked = await play(
        srv,
        "Отряд выходит из леса на широкий тракт у каменного колодца.",
        {"Гром": "осматриваюсь и решаю, куда идти", "Мира": "разглядываю окрестности"},
        "запрос 1: первое место кампании")
    spent += 1
    check("у первого места стороны не просят: отряд ниоткуда не пришёл", not asked)
    check("первое место встало в начало отсчёта",
          first is not None and first["cell"] == [0, 0], (first or {}).get("cell"))

    # =================================================================
    # ЧАСТЬ 2. ПЕРЕХОД: СОВПАДАЕТ ЛИ СТОРОНА С ЗАЯВКОЙ
    # =================================================================
    time.sleep(PAUSE)
    second_place, second, asked = await play(
        srv,
        "От колодца тракт расходится: одна дорога уходит на северо-восток к горам, "
        "к перевалу Седому.",
        {"Гром": "веду отряд по дороге на СЕВЕРО-ВОСТОК, к перевалу Седому, "
                 "и мы доходим до него",
         "Мира": "иду следом"},
        "запрос 2: переход на северо-восток — стороны ещё не просили")
    spent += 1
    # Меняет ли модель метку МЕСТО, когда отряд идёт дальше, — её решение, а не наше
    # правило: она вправе считать, что отряд ещё в пути и место то же.
    observe("отряд оказался в НОВОМ месте", second is not None and second is not first,
            sorted(srv.state["places"]))
    observe("дорога измерена", bool(second and second["paths"]),
            (second or {}).get("paths"))
    # Живой замер поймал модель на том, что она подставила в МЕСТО собственное описание.
    # Такая строка обязана быть отброшена целиком, а не стать местом-огрызком.
    raw_place = marker(last_raw(), "МЕСТО")
    check("длинная фраза в метке МЕСТО территорию не заводит",
          len(raw_place.split()) <= S.PLACE_WORDS_MAX
          or S.place_bucket(srv.state["places"], raw_place) not in srv.state["places"],
          raw_place)
    # Просьбы в этом раунде не было (место создаётся только ответом), поэтому сторона
    # здесь — добровольная. Именно это и мерим: молчит модель или пишет сама.
    volunteered = marker(last_raw(), "СТОРОНА")
    observe("сторону написала БЕЗ просьбы", bool(volunteered), volunteered)
    if volunteered:
        sides_said.append(volunteered)

    # =================================================================
    # ЧАСТЬ 3. СТОЯНКА: ПРОСЬБА ПРИШЛА — ОТВЕЧАЕТ ЛИ МОДЕЛЬ
    # =================================================================
    time.sleep(PAUSE)
    stay_place, stay, asked = await play(
        srv,
        srv.state["story"],
        {"Гром": "осматриваю место, где мы встали", "Мира": "приглядываюсь к местности"},
        "запрос 3: стоянка на том же месте — просьба СТОРОНА в промпте")
    spent += 1
    if stay is not None and stay["cell"] is None:
        check("просьба СТОРОНА дошла до промпта", asked)
    else:
        print("   (место уже на карте: просьбы и не должно было быть)")
    side_said = marker(last_raw(), "СТОРОНА")
    kind_said = marker(last_raw(), "ВИД")
    if side_said:
        sides_said.append(side_said)
    if kind_said:
        kinds_said.append(kind_said)
    observe("метка СТОРОНА написана по просьбе", bool(side_said), side_said)
    observe("метка ВИД написана тоже", bool(kind_said), kind_said)
    # Главная проверка смысла: игрок сказал «на северо-восток», и сторона обязана совпасть.
    observe("сторона совпала с заявкой игрока (ждали северо-восток)",
            S.clean_side(side_said) == "северо-восток" if side_said else False,
            (side_said, S.clean_side(side_said)))
    check("место встало на карту, если сторона названа",
          (stay["cell"] is not None) if S.clean_side(side_said) else True,
          (stay or {}).get("cell"))
    if stay is not None and stay["cell"] is not None:
        # Сравнивать надо с расстоянием ПО ГРАФУ, а не с прямым ребром: отряд мог прийти
        # сюда через промежуточное место, и прямой дороги до первого попросту нет.
        # Проверка мягкая: дороги уточняются со временем (минимум из наблюдений), а клетка
        # ставится один раз, поэтому короткий путь, найденный позже, законно расходится.
        far = S.place_distances(srv.state["places"], stay_place)
        measured = far.get(S.place_bucket(srv.state["places"], first_place))
        gap = S.hex_distance(stay["cell"], first["cell"])
        observe("гексов столько, сколько было измерено на момент укладки", gap == measured,
                (gap, measured))

    # =================================================================
    # ЧАСТЬ 4. ДВА ПЕРЕХОДА ПОДРЯД: СКОЛЬКО ОСТАЁТСЯ ВНЕ КАРТЫ
    # =================================================================
    # Отряд уходит дальше каждый раунд. Просьба появляется в промпте СЛЕДУЮЩЕГО раунда
    # после прихода, поэтому место, покинутое сразу, может остаться без клетки навсегда.
    # Это и есть главное число замера.
    for index, (story, action, want) in enumerate((
            ("Дорога из гор спускается к югу, в туманную низину.",
             "идём дальше на ЮГ, вниз в низину", "юг"),
            ("Из низины тропа выводит на юго-запад, к воде.",
             "идём на ЮГО-ЗАПАД, к воде", "юго-запад")), start=4):
        time.sleep(PAUSE)
        place, record, asked = await play(
            srv, story, {"Гром": action, "Мира": "иду следом"},
            f"запрос {index}: переход без остановки ({want})")
        spent += 1
        said = marker(last_raw(), "СТОРОНА")
        if said:
            sides_said.append(said)
        kind_now = marker(last_raw(), "ВИД")
        if kind_now:
            kinds_said.append(kind_now)
        observe(f"[{want}] сторона написана", bool(said), said)
        observe(f"[{want}] и совпала с заявкой",
                S.clean_side(said) == want if said else False,
                (said, S.clean_side(said)))
        check(f"[{want}] место в реестре есть", record is not None, place)

    # =================================================================
    # ЧАСТЬ 5. ВОЗВРАТ: КЛЕТКА НЕ ПЕРЕЕЗЖАЕТ
    # =================================================================
    time.sleep(PAUSE)
    was_cell = list(first["cell"])
    back_place, back, asked = await play(
        srv,
        f"Отряд решает вернуться туда, где начинал путь — к каменному колодцу у тракта.",
        {"Гром": f"возвращаемся к колодцу у тракта, где мы начинали",
         "Мира": "иду следом"},
        "запрос 6: возврат к первому месту")
    spent += 1
    same = S.find_place(srv.state["places"], back_place) is first
    observe("модель вернула ТО ЖЕ название места (взяла из блока соседей)", same,
            (back_place, first["name"]))
    check("клетка первого места не переехала", first["cell"] == was_cell,
          (first["cell"], was_cell))
    if same:
        # Просьбу мерим ПОСЛЕ раунда, а не значением asked до него. До раунда просьба
        # относится к ПРЕЖНЕМУ месту: в части 4 отряд уходил дальше, и то место могло
        # остаться без клетки — живой прогон ловил на этом ложный провал. После раунда
        # это ровно та строка, что уйдёт в следующий промпт про место, куда вернулись.
        check("стороны у знакомого места не просят: клетка уже есть",
              not P.side_ask_for(srv.state), (back["cell"], asked))

    # =================================================================
    # ЧАСТЬ 6. ЕЩЁ ДВА РАУНДА: ЗАПОЛНЯЮТСЯ ЛИ ДЫРЫ
    # =================================================================
    for index in (7, 8):
        time.sleep(PAUSE)
        await play(srv, srv.state["story"],
                   {"Гром": "стоим на месте и осматриваемся",
                    "Мира": "вспоминаю, что видела по дороге"},
                   f"запрос {index}: стоянка — добирает ли карта пропущенное")
        spent += 1
        said = marker(last_raw(), "СТОРОНА")
        if said:
            sides_said.append(said)

    # =================================================================
    # ИТОГОВЫЙ РАЗБОР КАРТЫ
    # =================================================================
    print("\n=== свод по карте")
    places = srv.state["places"]
    placed = [r for r in places.values() if r["cell"] is not None]
    lost = [r["name"] for r in places.values() if r["cell"] is None]
    print(f"   мест в реестре: {len(places)}, на карте: {len(placed)}, вне карты: {len(lost)}")
    if lost:
        print(f"   вне карты: {lost}")
    print(snapshot(srv))
    check("хотя бы одно место на карте есть", bool(placed), len(placed))
    # Пройденное насквозь место (модель промолчала про сторону, отряд ушёл дальше) обязано
    # встать на карту само, как только у него оказались две измеренные дороги до
    # размещённых соседей: сторона там уже не нужна, её заменяет геометрия.
    stranded = [record["name"] for record in places.values()
                if record["cell"] is None
                and sum(1 for target in (record.get("paths") or {})
                        if (places.get(target) or {}).get("cell") is not None) >= 2]
    check("места с двумя размещёнными соседями на карте, а не в дырах", not stranded,
          stranded)
    # Слипшихся клеток быть не может: укладка обходит занятые.
    cells = [tuple(r["cell"]) for r in placed]
    check("слипшихся клеток нет", len(cells) == len(set(cells)), cells)
    # Геометрия: измеренная дорога и расстояние на сетке обязаны совпадать. Расхождение
    # законно только там, где укладка отошла из-за занятой клетки.
    mismatch = []
    for key, record in places.items():
        if record["cell"] is None:
            continue
        for target, steps in record["paths"].items():
            other = places.get(target)
            if not other or other["cell"] is None:
                continue
            gap = S.hex_distance(record["cell"], other["cell"])
            if gap != steps:
                mismatch.append((record["name"][:18], other["name"][:18], steps, gap))
    observe("гексы совпали с измеренными дорогами", not mismatch, mismatch)
    print("   [глазами] расхождение выше законно в двух случаях: клетка на названной стороне "
          "была занята и укладка отошла, либо короткая дорога нашлась ПОСЛЕ укладки — "
          "расстояния уточняются минимумом наблюдений, а клетка ставится один раз.")
    # Доля размещённых — то число, от которого зависит, менять ли разовую просьбу
    # на постоянную строку формата (98 токенов в каждом запросе против 175 разово).
    share = len(placed) / max(1, len(places))
    observe("на карте оказалось больше половины мест", share > 0.5,
            f"{len(placed)}/{len(places)}")
    print(f"   стороны, названные моделью: {sides_said}")
    print(f"   виды, названные моделью: {kinds_said}")
    unknown = [word for word in sides_said if not S.clean_side(word)]
    observe("все названные стороны игра опознала", not unknown, unknown)
    outside = [word for word in sides_said
               if S.clean_side(word) and word.strip().lower() not in S.MAP_SIDES]
    print(f"   сказано словами вне шести сторон (сведено синонимами): {outside}")
    # Вид против описания: если модель называет горы, а описывает болото, клетка окрасится
    # не в тот цвет. Сравниваем её слово с тем, что выводит из описания код.
    for record in places.values():
        if not record["kind"] or not record["desc"]:
            continue
        guess = S.kind_by_desc(record["desc"])
        observe(f"вид «{record['kind']}» не спорит с описанием места {record['name'][:22]}",
                not guess or guess == record["kind"],
                (record["kind"], guess, record["desc"][:60]))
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
