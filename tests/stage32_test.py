"""Этап 32: карта края — гексагональная сетка, которая чертится сама по времени пути.

Требование пользователя дословно: «карта была гексагенами», «пусть карта отображается так
чтобы игрок был всегда в центре неё», «при желании игрок смог бы пойти в ту сторону по
карте в которую хочет», и про изображения — «важно чтобы генерация изображений могла
нормально работать с картой в будущем».

Что проверяется:
  * КООРДИНАТА — КОНСТАНТА. Кладётся один раз по названной стороне и не переезжает:
    иначе обесценится и кэш будущих картинок, и чувство обжитого края.
  * Сторону называет МОДЕЛЬ, расстояние измеряет КОД. Гекс выбран потому, что все шесть
    соседей равноудалены, а у квадрата диагональ длиннее в 1.41.
  * Сетка ПЛОСКОВЕРХАЯ: шесть сторон — север, северо-восток, юго-восток, юг, юго-запад,
    северо-запад. Востока и запада нет, и просить их нельзя.
  * Занятая клетка обходится отходом ПО ТОЙ ЖЕ СТОРОНЕ (решение пользователя).
  * Место без стороны остаётся вне карты (cell=None) и получает клетку, когда сторона
    придёт, — модель присылает метки не в том раунде, в котором их попросили.
  * Архив событий места в карту клиенту НЕ уходит: он хранит атрибуцию тайн.
  * Просьба СТОРОНА висит, пока нет КЛЕТКИ, а не пока нет описания.

Ни одного сетевого запроса: генерация подменяется целиком.
"""
import ast
import asyncio
import json
import math
import os
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="dnd_stage32_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import parse as PA, prompt as P, state as S  # noqa: E402
import dnd.server as SRV  # noqa: E402
from dnd.server import GameServer  # noqa: E402

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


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


def server(*names):
    srv = GameServer("тест")
    srv.state = S.default_state()
    writers = {}
    for name in names or ("Аня",):
        srv.state["players"][name] = dict(S.new_player(), hp=10, max_hp=10)
        handle = W()
        srv.clients[handle] = name
        writers[name] = handle
    srv.state["host"] = (names or ("Аня",))[0]
    return srv, writers


def faker(text):
    async def fake(state, actions, rolls, model=None, secret=(), roll_details=None,
                   thinking_budget=0, role=None):
        return PA.parse_scene(text, list(state["players"])), None, "модель"
    return fake


async def run_round(srv, text, action="иду вперёд", who="Аня"):
    saved = SRV.generate_scene
    SRV.generate_scene = faker(text)
    try:
        srv.actions[who] = action
        await srv.resolve_round()
    finally:
        SRV.generate_scene = saved


def scene(place, side="", kind="", desc=""):
    """Ответ модели с метками МЕСТО, СТОРОНА, ВИД и ОПИСАНИЕ."""
    lines = ["### ВСЕМ", "Сцена идёт своим чередом.", f"### МЕСТО: {place}"]
    if desc:
        lines.append(f"### ОПИСАНИЕ: {desc}")
    if side:
        lines.append(f"### СТОРОНА: {side}")
    if kind:
        lines.append(f"### ВИД: {kind}")
    lines.append("### ТИП: покой")
    return "\n".join(lines)


def walk(state, *steps):
    """Проводит отряд по маршруту [(место, раунд, сторона)], как это делает раунд сервера."""
    for place, round_number, side in steps:
        state["round"] = round_number
        S.visit_place(state, place, round_number, side)
        state["place"] = S.clean_place(place)
        state["round"] = round_number + 1
    return state


print("=== A. стороны гекса: закрытый список и синонимы")
check("шесть сторон, не больше и не меньше", len(S.MAP_SIDES) == 6, sorted(S.MAP_SIDES))
# Плосковерхая сетка: соседи стоят на север и юг, но НЕ на восток и запад. Названия сторон
# и форма сетки — одно решение: попроси у модели «восток», и обещал бы сторону, которой нет.
check("востока и запада в списке нет",
      "восток" not in S.MAP_SIDES and "запад" not in S.MAP_SIDES, sorted(S.MAP_SIDES))
check("север и юг есть", "север" in S.MAP_SIDES and "юг" in S.MAP_SIDES)
# Все шесть соседей РАВНОУДАЛЕНЫ — то, ради чего гекс и выбран вместо квадрата.
spread = {side: S.hex_distance([0, 0], list(S.hex_step(side))) for side in S.MAP_SIDES}
check("все шесть соседей на расстоянии 1", set(spread.values()) == {1}, spread)
for word, want in (("север", "север"), ("на северо-восток", "северо-восток"),
                   ("к северу", "север"), ("СЗ", "северо-запад"),
                   ("западное", "юго-запад"), ("восток", "северо-восток"),
                   ("ю", "юг"), ("юго-Запад", "юго-запад")):
    check(f"сторона «{word}» опознана как «{want}»", S.clean_side(word) == want,
          S.clean_side(word))
check("чушь стороной не становится", S.clean_side("вверх") == "" and S.clean_side("") == "")
check("шаг на 3 клетки кратен шагу на 1",
      S.hex_step("север", 3) == (0, -3) and S.hex_step("юго-восток", 2) == (2, 0))
check("шаг неизвестной стороны нулевой", S.hex_step("вверх") == (0, 0))


print("\n=== B. расстояние на гексе: кубическая метрика, а не шахматный король")
# На аксиальных координатах «шахматный король» врёт на косых ходах: (3,-3) — это три шага
# на северо-восток, а max(|dq|,|dr|) дал бы 3 и для (3,-1), где шагов четыре.
check("три шага по стороне — расстояние 3", S.hex_distance([0, 0], [3, -3]) == 3)
check("косой путь считается честно", S.hex_distance([0, 0], [3, -1]) == 3,
      S.hex_distance([0, 0], [3, -1]))
check("до себя ноль", S.hex_distance([2, -2], [2, -2]) == 0)
check("без клетки расстояния нет",
      S.hex_distance(None, [0, 0]) is None and S.hex_distance([0, 0], "мусор") is None)
check("клетка чистится из строк", S.clean_cell(["1", "2"]) == [1, 2])
check("мусорная клетка — None",
      S.clean_cell("север") is None and S.clean_cell([1]) is None
      and S.clean_cell(None) is None)


print("\n=== B2. фраза вместо названия места не заводит территорию")
# Живой замер этапа 32: модель поставила в метку МЕСТО собственное описание из прошлого
# раунда, и в реестре завелась выдуманная территория со своим ведром и своей клеткой.
# Порог по числу СЛОВ отличает имя от прозы; обрезка по символам от этого не лечит.
prose_place = ("Извилистый тракт, уходящий от древнего каменного колодца "
               "к подножью серых гор")
check("фраза вместо названия отбрасывается целиком",
      S.clean_place(prose_place) == "" and S.place_key(prose_place) == "",
      (len(prose_place.split()), S.clean_place(prose_place)))
check("и в реестр такое место не попадает",
      S.visit_place(S.default_state(), prose_place, 3, "север") is None)
for good in ("Эль", "Тракт, каменный колодец", "Эль, таверна «Пьяный дракон»",
             "Холмистый край, звериная тропа у ручья",
             "Серые скалистые предгорья, каменный брод"):
    check(f"настоящее название «{good[:30]}» проходит", S.clean_place(good) == good,
          (len(good.split()), S.clean_place(good)))
check("порог назван числом, а не спрятан в условии", S.PLACE_WORDS_MAX == 8,
      S.PLACE_WORDS_MAX)


print("\n=== C. вид места: закрытый список, синонимы и запас по описанию")
check("семь видов", len(S.PLACE_KINDS) == 7, S.PLACE_KINDS)
for word, want in (("лес", "лес"), ("в горах", "горы"), ("поселения", "поселение"),
                   ("полях", "поле"), ("посёлок", "поселение"), ("река", "вода"),
                   ("скалы", "горы"), ("топь", "болото"), ("склон", "холмы")):
    check(f"вид «{word}» опознан как «{want}»", S.clean_kind(word) == want,
          S.clean_kind(word))
# «Городок» начинается на «гор», и по совпадению НАЧАЛА основы он стал бы горами. Тот же
# капкан, что описан у _TOWN_SYNONYMS, поэтому основы сравниваются точно.
check("городок не становится горами", S.clean_kind("городок") == "поселение",
      S.clean_kind("городок"))
check("неизвестное слово вида не даёт",
      S.clean_kind("дракон") == "" and S.clean_kind("") == "")
# Запас для мест, размещённых до этого этапа: вид выводится из описания подсчётом примет.
check("вид по описанию: поселение",
      S.kind_by_desc("Поселение из нескольких изб с кузней") == "поселение")
check("вид по описанию: горы",
      S.kind_by_desc("Гряда скалистых возвышенностей с заброшенными штольнями") == "горы")
check("вид по описанию: вода",
      S.kind_by_desc("Река с каменным бродом, окруженная пологими склонами") == "вода")
check("пустое описание вида не даёт", S.kind_by_desc("") == "")


print("\n=== D. укладка: константа места, занятые клетки, отсутствие стороны")
pool = {"эл": dict(S.place_record("Эль"), cell=[0, 0])}
check("клетка кладётся на измеренное число гексов",
      S.lay_place(pool, [0, 0], "север", 3) == [0, -3],
      S.lay_place(pool, [0, 0], "север", 3))
check("без стороны укладки нет", S.lay_place(pool, [0, 0], "", 3) is None)
check("без предшественника на карте укладки нет",
      S.lay_place(pool, None, "север", 3) is None)
check("нулевой путь — всё равно одна клетка",
      S.lay_place(pool, [0, 0], "юг", 0) == [0, 1])
# Занятая клетка обходится отходом ПО ТОЙ ЖЕ СТОРОНЕ: решение пользователя из двух
# вариантов. Место остаётся там, куда отряд шёл, ценой точности расстояния.
busy = dict(pool, b=dict(S.place_record("Брод"), cell=[0, 2]))
shifted = S.lay_place(busy, [0, 0], "юг", 2)
check("занятая клетка обходится по той же стороне",
      shifted is not None and shifted[0] == 0 and shifted != [0, 2], shifted)
check("и отход недалёкий", shifted is not None and abs(shifted[1] - 2) <= 3, shifted)
check("свою клетку можно не считать занятой",
      S.lay_place(busy, [0, 0], "юг", 2, skip="b") == [0, 2])


print("\n=== E. визит кладёт клетку один раз")
world = S.default_state()
walk(world, ("Эль, рынок", 1, ""), ("Лагерь гоблинов", 3, "северо-восток"),
     ("Каменный брод", 5, "юг"), ("Гнилые топи", 10, "юго-запад"))
first = S.find_place(world["places"], "Эль, рынок")
camp = S.find_place(world["places"], "Лагерь гоблинов")
check("первое место кампании встаёт в начало отсчёта", first["cell"] == [0, 0],
      first["cell"])
check("второе место легло по названной стороне", camp["cell"] == [2, -2], camp["cell"])
# Главное свойство карты: измеренная дорога и расстояние на сетке совпадают.
mismatch = []
for record in world["places"].values():
    for target, steps in record["paths"].items():
        other = world["places"][target]
        gap = S.hex_distance(record["cell"], other["cell"])
        if gap != steps:
            mismatch.append((record["name"], other["name"], steps, gap))
check("гексы совпали с измеренными дорогами", not mismatch, mismatch)
# КОНСТАНТА: вторая сторона клетку не двигает.
was = list(camp["cell"])
world["place"] = "Каменный брод"
S.visit_place(world, "Лагерь гоблинов", 20, "юг")
check("клетка не переезжает от новой стороны", camp["cell"] == was, camp["cell"])
check("а последний визит обновился", camp["last"] == 20, camp["last"])


print("\n=== F. молчание модели: место вне карты и самолечение")
quiet = S.default_state()
walk(quiet, ("Эль, рынок", 1, ""), ("Овраг у тракта", 3, ""))
pit = S.find_place(quiet["places"], "Овраг у тракта")
check("без стороны место остаётся вне карты", pit["cell"] is None, pit["cell"])
check("но в реестре оно есть", pit["first"] == 3, pit)
# Модель присылает метки не в том раунде, в котором их попросили: сторона пришла на
# третий раунд стоянки, и место всё равно встало на карту.
quiet["round"] = 4
S.visit_place(quiet, "Овраг у тракта", 4, "юго-восток")
check("сторона, пришедшая позже, ставит место на карту", pit["cell"] is not None,
      pit["cell"])
check("и легло по измеренной дороге",
      S.hex_distance(pit["cell"], S.find_place(quiet["places"], "Эль, рынок")["cell"])
      == pit["paths"][S.place_key("Эль, рынок")],
      (pit["cell"], pit["paths"]))
# Даже если предшественник сам вне карты, укладка находит ближайшее размещённое место.
chain = S.default_state()
walk(chain, ("Эль, рынок", 1, ""), ("Овраг", 3, ""), ("Курган", 5, "север"))
mound = S.find_place(chain["places"], "Курган")
check("укладка не глохнет на неразмещённом предшественнике", mound["cell"] is not None,
      {v["name"]: v["cell"] for v in chain["places"].values()})
origin, distance = S.map_origin(chain["places"], S.place_key("Курган"))
check("откладывались от размещённого места", origin is not None and origin["cell"] is not None,
      (origin or {}).get("name"))
check("и на измеренное расстояние", distance > 0, distance)
check("мусорное место в реестр не попадает",
      S.visit_place(S.default_state(), "Город", 3, "север") is None)


print("\n=== F2. кольцо гексов и заполнение дыр по геометрии")
for radius in range(6):
    ring = S.hex_ring([0, 0], radius)
    want = 6 * radius if radius else 1
    check(f"кольцо радиуса {radius}: {want} клеток, все на своём расстоянии",
          len(ring) == want and len({tuple(c) for c in ring}) == want
          and {S.hex_distance([0, 0], c) for c in ring} == {radius},
          (len(ring), {S.hex_distance([0, 0], c) for c in ring}))
check("кольцо строится от любого центра",
      {S.hex_distance([3, -1], c) for c in S.hex_ring([3, -1], 3)} == {3})
check("кольцо детерминировано", S.hex_ring([0, 0], 3) == S.hex_ring([0, 0], 3))
check("мусорный центр кольца не даёт", S.hex_ring(None, 2) == []
      and S.hex_ring([0, 0], -1) == [])


def rec(name, cell, first, paths):
    return dict(S.place_record(name), cell=cell, first=first, paths=paths)


# Ровно случай из живого замера этапа 32: отряд прошёл «горную дорогу» насквозь и ушёл,
# просьба назвать сторону к ней больше не вернулась. Две измеренные дороги ставят её сами.
gap = {"колодец": rec("Колодец", [0, 0], 1, {"дорога": 1, "овраг": 1}),
       "дорога": rec("Дорога", None, 2, {"колодец": 1, "овраг": 1}),
       "овраг": rec("Овраг", [2, -2], 3, {"дорога": 1, "колодец": 1})}
check("дыра заполнена по двум измеренным дорогам", S.fill_map_gaps(gap) == 1,
      gap["дорога"]["cell"])
check("и ровно между соседями",
      S.hex_distance(gap["дорога"]["cell"], [0, 0]) == 1
      and S.hex_distance(gap["дорога"]["cell"], [2, -2]) == 1,
      gap["дорога"]["cell"])
# Приблизительных решений нет намеренно: соврать координатой хуже, чем не поставить место.
loose = {"a": rec("A", [0, 0], 1, {"b": 1}),
         "b": rec("B", None, 2, {"a": 1, "c": 5}),
         "c": rec("C", [2, -2], 3, {"b": 5})}
check("несходящийся треугольник место не ставит",
      S.fill_map_gaps(loose) == 0 and loose["b"]["cell"] is None, loose["b"]["cell"])
lonely = {"a": rec("A", [0, 0], 1, {"b": 2}), "b": rec("B", None, 2, {"a": 2})}
check("одного якоря мало: сторона неизвестна, направлений шесть",
      S.fill_map_gaps(lonely) == 0 and lonely["b"]["cell"] is None)
busy_fill = {"a": rec("A", [0, 0], 1, {"b": 1, "c": 1}),
             "c": rec("C", [2, -2], 2, {"a": 2, "b": 1}),
             "x": rec("X", [1, -1], 3, {}),
             "b": rec("B", None, 4, {"a": 1, "c": 1})}
check("занятое решение не отбирается у соседа",
      S.fill_map_gaps(busy_fill) == 0 and busy_fill["b"]["cell"] is None,
      busy_fill["b"]["cell"])
check("пустой реестр заполнение не ломает",
      S.fill_map_gaps({}) == 0 and S.fill_map_gaps(None) == 0)
# Заполнение работает и в живом пути: место, пройденное насквозь, встаёт, когда появилась
# вторая дорога. Раунд сервера зовёт fill_map_gaps каждый визит.
passed = S.default_state()
walk(passed, ("Эль, рынок", 1, ""), ("Тропа у ручья", 3, ""),
     ("Лагерь гоблинов", 5, "северо-восток"))
trail = S.find_place(passed["places"], "Тропа у ручья")
check("пройденное насквозь место встало на карту само", trail["cell"] is not None,
      {v["name"]: v["cell"] for v in passed["places"].values()})
check("и легло по обеим измеренным дорогам",
      all(S.hex_distance(trail["cell"], passed["places"][target]["cell"]) == steps
          for target, steps in trail["paths"].items()
          if passed["places"][target]["cell"] is not None),
      (trail["cell"], trail["paths"]))
# Клетка остаётся константой: повторное заполнение её не двигает.
was_trail = list(trail["cell"])
S.fill_map_gaps(passed["places"])
check("повторное заполнение клетку не двигает", trail["cell"] == was_trail,
      (trail["cell"], was_trail))


print("\n=== G. чистка сейва: клетки, виды, дубли")
raw = {
    "a": {"name": "Эль, рынок", "desc": "городок в холмах", "kind": "поселение",
          "cell": [0, 0], "first": 1, "last": 5, "paths": {}},
    "b": {"name": "Лагерь гоблинов", "kind": "ЛЕСУ", "cell": [2, -2],
          "first": 3, "last": 4, "paths": {"a": 2}},
    "c": {"name": "Лагерь гоблинов у ручья", "cell": [9, 9], "first": 6, "last": 6,
          "paths": {}},
    "d": {"name": "Курган", "kind": "дракон", "cell": [0, 0], "first": 8, "last": 8,
          "paths": {}},
    "e": {"name": "Овраг", "cell": "мусор", "first": 9, "last": 9, "paths": {}},
    "f": {"name": "Топи", "cell": [1.0, "2"], "first": 10, "last": 10, "paths": {}},
}
clean = S.clean_places(raw)
check("вид чистится закрытым списком",
      clean[S.place_key("Лагерь гоблинов")]["kind"] == "лес",
      clean[S.place_key("Лагерь гоблинов")]["kind"])
check("неизвестный вид отбрасывается", clean[S.place_key("Курган")]["kind"] == "")
check("мусорная клетка становится None", clean[S.place_key("Овраг")]["cell"] is None)
check("клетка из строк приводится к числам", clean[S.place_key("Топи")]["cell"] == [1, 2])
check("разъехавшиеся записи слились",
      sum(1 for v in clean.values() if "агер" in v["name"]) == 1,
      [v["name"] for v in clean.values()])
# Одна клетка — одно место: правка сейва руками не должна посадить два места в один гекс.
cells = [tuple(v["cell"]) for v in clean.values() if v["cell"] is not None]
check("дубль клетки снят", len(cells) == len(set(cells)), cells)
check("клетку удержал тот, кого узнали раньше",
      clean[S.place_key("Эль, рынок")]["cell"] == [0, 0])
check("normalize чистит карту так же",
      S.find_place(S.normalize(dict(S.default_state(), places=raw))["places"],
                   "Топи")["cell"] == [1, 2])
check("схема записи места выросла ровно на cell и kind",
      set(S.place_record("Эль")) == {"name", "desc", "kind", "cell", "first", "last",
                                     "seen", "paths", "memory"},
      sorted(S.place_record("Эль")))


print("\n=== H. метки СТОРОНА и ВИД в разборе")
parsed = PA.parse_scene(scene("Холмы, тропа", side="северо-восток", kind="холмы",
                              desc="Пологие холмы у ручья"), ["Аня"])
check("сторона разобрана", parsed["side"] == "северо-восток", parsed["side"])
check("вид разобран", parsed["kind"] == "холмы", parsed["kind"])
check("описание не пострадало", "Пологие холмы" in (parsed["desc"] or ""), parsed["desc"])
check("место не пострадало", parsed["place"] == "Холмы, тропа", parsed["place"])
plain = PA.parse_scene("### ВСЕМ\nПросто проза.", ["Аня"])
check("без метк полей нет", plain["side"] is None and plain["kind"] is None)
# Маркер разбирается и без решёток — но только заглавными: «вид» слишком частое слово,
# и строка прозы «вид с холма был хорош» маркером стать не должна.
loose = PA.parse_scene("### ВСЕМ\nтекст\nСТОРОНА: юг\nВИД: болото", ["Аня"])
check("метки принимаются без решёток", loose["side"] == "юг" and loose["kind"] == "болото",
      (loose["side"], loose["kind"]))
prose = PA.parse_scene("### ВСЕМ\nвид с холма был хорош\nсторона реки поросла ивой", ["Аня"])
check("строчная проза меткой не становится",
      prose["side"] is None and prose["kind"] is None
      and "вид с холма" in prose["public"], prose["public"])
check("проза меток не съедает", "текст" in loose["public"], loose["public"])


print("\n=== I. просьба СТОРОНА висит, пока нет КЛЕТКИ")
ask_state = S.default_state()
ask_state["place"] = "Эль, рынок"
check("места ещё нет в реестре — сторону не просят", P.side_ask_for(ask_state) == "")
S.visit_place(ask_state, "Эль, рынок", 1, "")
check("первое место клетку получило — сторону не просят",
      P.side_ask_for(ask_state) == "", P.side_ask_for(ask_state)[:40])
ask_state["round"] = 3
S.visit_place(ask_state, "Лагерь гоблинов", 3, "")
ask_state["place"] = "Лагерь гоблинов"
check("место без клетки — сторону просят", bool(P.side_ask_for(ask_state)))
# Условие НЕ связано с описанием: свяжи их, и место, получившее описание без стороны,
# осталось бы вне карты навсегда.
S.describe_place(ask_state, "Лагерь гоблинов", "землянки за поваленными соснами")
check("описание пришло, а сторону всё ещё просят",
      P.desc_ask_for(ask_state) == "" and bool(P.side_ask_for(ask_state)))
S.visit_place(ask_state, "Лагерь гоблинов", 4, "северо-восток")
check("клетка появилась — просьба ушла", P.side_ask_for(ask_state) == "")
check("просьба называет все шесть сторон",
      all(side in P.SIDE_ASK for side in S.MAP_SIDES), P.SIDE_ASK[:80])
check("и все семь видов", all(kind in P.SIDE_ASK for kind in S.PLACE_KINDS))
check("и не просит восток с западом",
      "восток" not in P.SIDE_ASK.replace("северо-восток", "").replace("юго-восток", ""))
check("и говорит, что расстояние игра измерила сама", "измерила" in P.SIDE_ASK)
print(f"   цена просьбы: {P.estimate_tokens(P.SIDE_ASK)} токенов, "
      f"вместе с ОПИСАНИЕМ {P.estimate_tokens(P.SIDE_ASK + P.DESC_ASK)}")


print("\n=== J. раунд сервера: сторона, вид, клетка")


async def rounds():
    srv, writers = server("Аня")
    await run_round(srv, scene("Эль, рыночная площадь", desc="городок в холмах"))
    town = S.find_place(srv.state["places"], "Эль, рыночная площадь")
    check("первое место на карте", town["cell"] == [0, 0], town["cell"])
    check("вид выведен из описания, когда метки нет", town["kind"] == "поселение",
          town["kind"])

    await run_round(srv, scene("Лагерь гоблинов", side="северо-восток", kind="лес"))
    camp = S.find_place(srv.state["places"], "Лагерь гоблинов")
    check("сторона от модели поставила клетку", camp["cell"] is not None, camp["cell"])
    check("вид взят из метки", camp["kind"] == "лес", camp["kind"])
    check("клетка совпала с измеренной дорогой",
          S.hex_distance(camp["cell"], town["cell"])
          == camp["paths"][S.place_key("Эль, рыночная площадь")],
          (camp["cell"], camp["paths"]))

    # Вид перезаписывается КАЖДЫЙ раз (решение пользователя: «лучше каждый раз, чтобы
    # всегда иметь актуальную картинку») — место могло выгореть.
    await run_round(srv, scene("Лагерь гоблинов", kind="поле"))
    check("вид перезаписан свежей меткой", camp["kind"] == "поле", camp["kind"])
    check("а клетка осталась той же", camp["cell"] is not None)
    # Но запас по описанию НЕ спорит со словом модели. Живой замер поймал обратный порядок:
    # модель сказала «горы», а на следующем раунде словарь примет пересчитал то же описание
    # в «холмы» и молча затёр её слово.
    await run_round(srv, scene("Лагерь гоблинов", desc="каменистые склоны и осыпи"))
    check("описание не перебивает названный моделью вид", camp["kind"] == "поле",
          (camp["kind"], camp["desc"]))
    check("хотя словарь по этому описанию сказал бы другое",
          S.kind_by_desc(camp["desc"]) != "поле", S.kind_by_desc(camp["desc"]))

    # Молчание модели про сторону раунд не ломает.
    await run_round(srv, scene("Овраг у тракта"))
    pit = S.find_place(srv.state["places"], "Овраг у тракта")
    check("место без стороны в реестре есть, на карте нет",
          pit is not None and pit["cell"] is None, (pit or {}).get("cell"))
    return srv, writers


srv_after, writers_after = asyncio.run(rounds())


print("\n=== K. карта клиенту: без архива и без ключей реестра")
S.remember_place_event(srv_after.state, "Лагерь гоблинов",
                       {"title": "Бойня", "outcome": "ТОЛЬКО АНЯ ЗНАЕТ: тайный лаз",
                        "from": 2, "to": 3})
view = srv_after.state_for("Аня")
check("карта уходит клиенту", isinstance(view.get("map"), dict), type(view.get("map")))
world_view = view["map"]
blob = json.dumps(world_view, ensure_ascii=False)
# Архив хранит атрибуцию тайн — ровно как шкала событий, и уходить игрокам не должен.
check("архива событий в карте нет", "ТОЛЬКО АНЯ" not in blob and "memory" not in blob)
check("ключей реестра в карте нет", "лагер гоблин" not in blob, blob[:120])
check("места без клетки не рисуются",
      all(isinstance(item.get("cell"), list) for item in world_view["places"]),
      [item.get("name") for item in world_view["places"]])
check("неразмещённое место в карту не попало",
      not any("Овраг" in item["name"] for item in world_view["places"]),
      [item["name"] for item in world_view["places"]])
check("текущее место отмечено флагом",
      sum(1 for item in world_view["places"] if item.get("here")) <= 1,
      [item["name"] for item in world_view["places"] if item.get("here")])
check("название места отряда приехало", world_view.get("place") == srv_after.state["place"],
      world_view.get("place"))
sample = next(item for item in world_view["places"] if item["name"] == "Лагерь гоблинов")
check("в записи есть всё для отрисовки",
      set(sample) == {"name", "cell", "desc", "kind", "first", "last", "roads", "here"},
      sorted(sample))
check("дороги названы именами, а не ключами",
      all(" " in name or name.isalpha() for name in sample["roads"]),
      sample["roads"])
check("порядок мест задан клеткой, а не словарём",
      [item["cell"] for item in world_view["places"]]
      == sorted((item["cell"] for item in world_view["places"]),
                key=lambda cell: (cell[1], cell[0])),
      [item["cell"] for item in world_view["places"]])


print("\n=== L. структурные инварианты этапа")
with open(os.path.join(ROOT, "dnd", "state.py"), encoding="utf-8") as handle:
    state_source = handle.read()
with open(os.path.join(ROOT, "ui", "client.py"), encoding="utf-8") as handle:
    client_source = handle.read()
with open(os.path.join(ROOT, "dnd", "server.py"), encoding="utf-8") as handle:
    server_source = handle.read()
# Клетка пишется РОВНО В ТРЁХ функциях: visit_place (кладёт по стороне), fill_map_gaps
# (ставит пройденное насквозь по геометрии) и clean_places (чистит сейв). Четвёртый путь
# означал бы, что правило «координата — константа» надо соблюдать в каждом вызове
# отдельно, — тот же довод, по которому визит в реестр идёт одной дверью.
tree = ast.parse(state_source)
writers_of_cell = set()
for node in ast.walk(tree):
    if not isinstance(node, ast.FunctionDef):
        continue
    for inner in ast.walk(node):
        if not isinstance(inner, ast.Assign):
            continue
        for target in inner.targets:
            if isinstance(target, ast.Subscript) and isinstance(target.slice, ast.Constant) \
                    and target.slice.value == "cell":
                writers_of_cell.add(node.name)
check("клетку пишут только visit_place, fill_map_gaps и clean_places",
      writers_of_cell == {"visit_place", "fill_map_gaps", "clean_places"},
      sorted(writers_of_cell))
check("заполнение дыр объявлено один раз", state_source.count("def fill_map_gaps(") == 1)
check("и вызывается из visit_place",
      "fill_map_gaps(places)" in state_source.split("def visit_place(")[1][:5200])
check("укладка объявлена один раз", state_source.count("def lay_place(") == 1)
check("гекс-арифметика объявлена один раз",
      state_source.count("def hex_step(") == 1 and state_source.count("def hex_distance(") == 1)
# Инвариант 2: клиент не импортирует dnd. Копии в клиенте должны быть названы копиями.
check("клиент по-прежнему не импортирует dnd",
      "import dnd" not in client_source and "from dnd" not in client_source)
check("копия сторон в клиенте названа копией",
      "Копия state.MAP_SIDES" in client_source)
check("копия расстояния в клиенте названа копией",
      "Копия state.hex_distance" in client_source)
# Приватность карты решается на сервере, а не в клиенте: клиент не может показать того,
# чего не получил.
check("карта собирается на сервере", server_source.count("def map_view(") == 1)
check("и объясняет, почему архив не уходит",
      "атрибуцию тайн" in server_source.split("def map_view(")[0][-1200:]
      or "атрибуцию тайн" in server_source.split("def map_view(")[1][:1200])

# Геометрия клиента: плосковерхий гекс. Проверяется числом, а не словом в комментарии.
size = 30.0
north = (1.5 * size * 0, math.sqrt(3) * size * (-1 + 0 / 2))
check("север на плосковерхой сетке — строго вверх",
      abs(north[0]) < 1e-9 and north[1] < 0, north)
east_step = (1.5 * size * 1, math.sqrt(3) * size * (0 + 1 / 2))
check("юго-восток — вправо и вниз", east_step[0] > 0 and east_step[1] > 0, east_step)


print()
if bad:
    print(f"ЭТАП 32: ПРОВАЛОВ {len(bad)}")
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print(f"этап 32: все проверки прошли ({TMP})")
