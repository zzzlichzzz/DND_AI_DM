"""Этап 34: правки по журналу живой партии (30 раундов, двое игроков, 04.09.2026).

Каждая проверка здесь стоит за конкретной строкой из отзыва игрока или за конкретной
строкой журнала той партии. Ни одной проверки «на всякий случай».

1. «я почему то постоянно получаю неоправданный урон». В раундах 19 и 26 бой кончался
   ПО ФАКТУ (пал последний враг), проза пересказывала схватку — и модель дописывала
   «ХП: Lich -4» за удар, который код уже списал броском в раунде 17. Во второй раз она
   объяснилась прямо внутри блока: «(урон в 17 раунде не был списан, учитываю сейчас)».
   Четыре честных хита превратились в десять из десяти запаса. Теперь блок ХП в раунде
   конца боя отбрасывается — симметрично раунду ЗАВЯЗКИ боя, где так с этапа 27.

2. «Не открылся магазин с украшениями». Раунд 1 завёл на «торговой площади» лавочника
   Гримма, раунд 3 — ювелира Элвина в ТОМ ЖЕ месте, и витрина погасла у обоих: торговец
   в месте перестал быть единственным, а find_trader честно отвечал «не знаю кто».
   На площади лавок и должно быть много. Теперь спор решает лавка ИЗ СЦЕНЫ.

3. «не хватает информации о том что идет загрузка». Раунд шёл от 3 до 22 секунд, и всё
   это время экран не менялся ничем. Теперь в снимке состояния есть resolving, и он
   уезжает игрокам ДО первого запроса к модели.

4. «игрокам так и хочется чтото найти, а нейросеть подыгрывает, по итогу игрок ничего
   не получает». Проза выдала железный кинжал, серебро, костяной амулет и силовой
   кристалл — в сумках не появилось ни одного. Пустая добыча стала ФАКТОМ с запретом
   выдумывать, а промпту добавлен прямой запрет обещать находки прозой.

5. «личный блок для неизвестного имени «Mime» ушёл в общий текст» (WARN раунда 17).
   Игрок зарегистрирован как «Мим», модель написала латиницей, и тайна одного игрока
   уехала всем. Латинские двойники букв теперь узнаются последней ступенью match_name.

Ни одного сетевого запроса и ни одного окна Tk.
"""
import ast
import asyncio
import json
import os
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="dnd_stage34_")
# Своя папка журнала: прогон run_all.py задаёт общую, и чтение записей путалось бы
# с записями соседних наборов.
os.environ["DND_LOG_DIR"] = os.path.join(TMP, "logs")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")
os.environ.pop("DND_LOG_LEVEL", None)

import diag  # noqa: E402
from dnd import parse as PA, prompt as P, state as S  # noqa: E402
import dnd.server as SRV  # noqa: E402
from dnd.server import GameServer  # noqa: E402
from tests._sources import SRC  # noqa: E402

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


class W:
    """Подменный writer: собирает то, что сервер отправил этому клиенту."""

    def __init__(self):
        self.sent = []

    def write(self, data):
        self.sent.append(json.loads(data.decode()))

    async def drain(self):
        pass

    def of(self, kind):
        return [message for message in self.sent if message.get("type") == kind]

    def texts(self):
        return " | ".join(str(message.get("message") or "") for message in self.sent)


class Fixed:
    """Кубик с одним значением на все броски: проверяется правило, а не удача."""

    def __init__(self, value):
        self.value = value

    def randint(self, low, high):
        return max(low, min(high, self.value))


def server(*names):
    """Сервер с игроками и пустыми сумками. Ни одного сетевого запроса."""
    srv = GameServer("тест")
    srv.state = S.default_state()
    writers = {}
    for name in names or ("Аня",):
        writer = W()
        srv.clients[writer] = name
        srv.state["players"][name] = dict(S.new_player(), hp=9, max_hp=9)
        writers[name] = writer
    srv.state["host"] = (names or ("Аня",))[0]
    return srv, writers


def arena(srv, **units):
    """Готовое поле 15×15: игроки из состояния, враги по имени через enemy_stats."""
    battle = S.default_battle()
    battle.update({"active": True, "ready": True, "width": 15, "height": 15})
    battle["units"] = {}
    for index, name in enumerate(srv.state["players"]):
        battle["units"][name] = {"pos": [3, 6 + index], "speed": 6, "is_player": True}
    for name, pos in units.items():
        stats = S.enemy_stats(name)
        battle["units"][name] = dict(stats, pos=list(pos), speed=6, is_player=False)
    srv.state["battle"] = battle
    srv.battle_had_foes = True
    return battle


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


def log_text():
    target = diag.path()
    if not target or not os.path.exists(target):
        return ""
    with open(target, encoding="utf-8") as handle:
        return handle.read()


def log_lines(level):
    """Строки журнала нужного уровня. Тело блоков («| ») не считается: в сырой ответ
    модели попадает любое слово, и без этого поиск находил бы уровни из её прозы."""
    return [line for line in log_text().splitlines()
            if not line.startswith("| ") and f" {level:5} " in line]


diag.setup("server")


# Проза победного раунда — дословно по форме той, что пришла в живом раунде 26: сначала
# описание конца схватки, потом блок ХП с доначислением старого урона.
VICTORY = ("### ВСЕМ\nГолем рассыпается, тишина.\n\n"
           "### ХП: Аня\n-4\n(урон 17 раунда не был списан, учитываю сейчас)\n\n"
           "ТИП: покой\nМЕСТО: Каменная Гряда, шахты\nРАЗМЕР: городок\n")


async def scenario():
    print("=== A. урон в раунде, которым бой закончился")
    srv, writers = server("Аня")
    field = arena(srv, Гоблин=[4, 6])
    S.apply_unit_hp(field, "Гоблин", -99)
    saved, S.random = S.random, Fixed(100)
    try:
        await run_round(srv, VICTORY)
    finally:
        S.random = saved
    anya = srv.state["players"]["Аня"]
    check("бой закрылся по факту", not srv.state["battle"]["active"])
    check("хиты не тронуты: доначисление отброшено", anya["hp"] == 9, anya["hp"])
    check("в журнале сказано, почему отброшено",
          any("этим раундом бой" in line and "закончился" in line
              for line in log_lines("WARN")), log_lines("WARN")[-2:])
    check("игрок не увидел объявления об уроне",
          not writers["Аня"].of("hp"), writers["Аня"].of("hp"))

    print("\n=== B. предохранитель узкий: мирный урон и состояния целы")
    # Тот же блок ХП, но бой в этом раунде не кончался: урон обязан примениться,
    # обрезанный по трети запаса. Иначе правка отняла бы ловушки, лаву и пропасть.
    srv, writers = server("Аня")
    await run_round(srv, "### ВСЕМ\nПол провалился.\n\n### ХП: Аня\n-4\n\nТИП: покой\n")
    anya = srv.state["players"]["Аня"]
    check("мирный урон применён и срезан до трети", anya["hp"] == 6, anya["hp"])
    check("обрезка записана в журнал",
          any("срезан" in line for line in log_lines("WARN")), log_lines("WARN")[-1:])
    check("применённые хиты теперь тоже в журнале",
          any("ХП Аня: -3" in line for line in log_lines("INFO")), log_lines("INFO")[-3:])
    # Состояния в победном раунде остаются: отбирается ровно блок ХП.
    srv, writers = server("Аня")
    field = arena(srv, Гоблин=[4, 6])
    S.apply_unit_hp(field, "Гоблин", -99)
    saved, S.random = S.random, Fixed(100)
    try:
        await run_round(srv, "### ВСЕМ\nПобеда.\n\n### СОСТОЯНИЕ: Аня\nранен, 2 раунда\n\n"
                             "### ХП: Аня\n-4\n\nТИП: покой\n")
    finally:
        S.random = saved
    anya = srv.state["players"]["Аня"]
    check("состояние в победном раунде применилось",
          any(entry["text"].startswith("ранен")
              for entry in S.clean_conditions(anya.get("conditions"))),
          anya.get("conditions"))
    check("а хиты — нет", anya["hp"] == 9, anya["hp"])

    print("\n=== C. лавка из сцены решает спор нескольких лавок в месте")
    srv, writers = server("Аня")
    srv.state["place"] = "Каменная Гряда, торговая площадь"
    srv.state["town"] = "городок"
    srv.state["players"]["Аня"]["gold"] = 10000
    srv.open_trader("Гримм", "лавочник")
    check("первая лавка запомнилась как текущая",
          srv.state["trader_now"] == "Гримм", srv.state["trader_now"])
    srv.open_trader("Элвин", "ювелир")
    check("вторая лавка стала текущей", srv.state["trader_now"] == "Элвин",
          srv.state["trader_now"])
    traders = srv.state["traders"]
    check("обе записи целы: затирания не было", len(traders) == 2, sorted(traders))
    check("без памяти о сцене спор остаётся спором",
          S.find_trader(traders, srv.state["place"]) is None)
    record, rest = srv.trader_here()
    check("витрина открыта у той лавки, к которой подошли",
          record is not None and record["name"] == "Элвин",
          record and record["name"])
    check("остаток аргумента не тронут", rest == "", rest)
    view = srv.shop_view("Аня")
    check("в витрине полка ювелира, а не лавочника",
          bool(view.get("trader"))
          and any("агат" == good["name"] for good in view.get("goods") or []),
          [good["name"] for good in (view.get("goods") or [])][:4])
    check("/shop называет ювелира", "Элвин" in srv.shop_report("Аня"),
          srv.shop_report("Аня")[:80])
    # Имя игрока сильнее памяти о сцене: он вправе вернуться к прежнему прилавку.
    found, tail = srv.trader_here("Гримм факел")
    check("названное имя сильнее лавки из сцены",
          found is not None and found["name"] == "Гримм" and tail == "факел",
          (found and found["name"], tail))
    # Лавка, которой в этом месте нет, предпочтения не получает: спор остаётся спором.
    srv.state["trader_now"] = "Борн"
    check("чужое имя в памяти не выбирает наугад", srv.trader_here()[0] is None)

    print("\n=== D. отряд ушёл — память о прилавке очищается")
    srv, writers = server("Аня")
    srv.state["place"] = "Каменная Гряда, торговая площадь"
    srv.state["town"] = "городок"
    srv.open_trader("Гримм", "лавочник")
    await run_round(srv, "### ВСЕМ\nОтряд уходит на тракт.\n\nТИП: покой\n"
                         "МЕСТО: Каменная Гряда, северные ворота шахты\n")
    check("память о лавке снята вместе со сменой места",
          srv.state["trader_now"] == "", srv.state["trader_now"])
    check("сама лавка из реестра не исчезла", len(srv.state["traders"]) == 1)
    # Лавка из блока ТОРГОВЕЦ той же сцены встаёт текущей: место применяется РАНЬШЕ.
    srv, writers = server("Аня")
    srv.state["place"] = "Каменная Гряда, торговая площадь"
    srv.state["town"] = "городок"
    await run_round(srv, "### ВСЕМ\nЗа поворотом прилавок.\n\n### ТОРГОВЕЦ\nМарта, лавочник\n\n"
                         "ТИП: торговля\nМЕСТО: Каменная Гряда, лавка Марты\n")
    check("лавка из сцены стала текущей в новом месте",
          srv.state["trader_now"] == "Марта", srv.state["trader_now"])
    check("витрина её нашла", srv.trader_here()[0] is not None)

    print("\n=== E. ожидание раунда видно клиенту")
    srv, writers = server("Аня")
    check("в покое флага нет", srv.state_for("Аня")["resolving"] is False)
    srv.resolving = True
    check("под разрешением флаг поднят", srv.state_for("Аня")["resolving"] is True)
    srv.resolving = False
    srv, writers = server("Аня")
    await run_round(srv, "### ВСЕМ\nСцена.\n\nТИП: покой\n")
    snapshots = [message["state"].get("resolving")
                 for message in writers["Аня"].of("state")]
    check("первый снимок раунда сказал «идёт»", snapshots and snapshots[0] is True,
          snapshots)
    check("последний снимок снял ожидание", snapshots and snapshots[-1] is False,
          snapshots)

    print("\n=== F. пустая добыча объявляется, а не молчит")
    srv, writers = server("Аня")
    field = arena(srv, Волк=[4, 6])
    S.apply_unit_hp(field, "Волк", -99)
    saved, S.random = S.random, Fixed(100)
    try:
        loot = await srv.award_loot()
    finally:
        S.random = saved
    check("со зверя не выпало ничего",
          not S.clean_inventory(srv.state["players"]["Аня"].get("inventory"))
          and srv.state["players"]["Аня"]["gold"] == 0)
    check("но факт рассказчику уехал", "не нашлось НИЧЕГО" in loot, loot[:60])
    check("и факт запрещает выдумывать", "Не выдумывай находок" in loot, loot[-60:])
    check("формулировка одна на все ветви", loot == SRV.EMPTY_LOOT_FACT)


asyncio.run(scenario())


print("\n=== G. имена латиницей: похожие буквы")
check("«Mime» находит «Мим»", PA.match_name("Mime", ["Lich", "Мим"]) == "Мим",
      PA.match_name("Mime", ["Lich", "Мим"]))
check("«Mim» тоже", PA.match_name("Mim", ["Lich", "Мим"]) == "Мим")
check("латинское имя по-прежнему своё", PA.match_name("Lich", ["Lich", "Мим"]) == "Lich")
check("кириллица не крадёт латинское имя",
      PA.match_name("Мим", ["Lich", "Мим"]) == "Мим")
check("непохожее слово не сопоставляется", PA.match_name("Zorg", ["Lich", "Мим"]) is None)
# Свой алфавит ближе похожего: при живом «Mim» в отряде «Mime» достаётся ему, а не «Миму».
# Ступень двойников стоит последней именно для этого.
check("одноалфавитный сосед сильнее двойника",
      PA.match_name("Mime", ["Мим", "Mim"]) == "Mim",
      PA.match_name("Mime", ["Мим", "Mim"]))
# Двусмысленность внутри самой ступени остаётся двусмысленностью: два имени, сходящихся
# по виду букв, дают None, а не догадку. Тайна, ушедшая не тому, хуже ушедшей всем.
check("двое похожих — отказ, а не догадка",
      PA.match_name("Mim", ["Мим", "Мин"]) is None,
      PA.match_name("Mim", ["Мим", "Мин"]))
check("прежняя ступень опечатки цела", PA.match_name("Анна", ["Аня", "Борис"]) == "Аня")
check("длинная фраза именем не становится",
      PA.match_name("Аня встала и пошла к двери", ["Аня"]) is None)
scene = PA.parse_scene("### ВСЕМ\nобщее\n\n### ТОЛЬКО: Mime\nтолько ему\n\nТИП: покой\n",
                       ["Lich", "Мим"])
check("личный блок латиницей доехал адресату",
      scene["private"].get("Мим") == "только ему", scene["private"])
check("и в общий текст не утёк", "только ему" not in scene["public"], scene["public"])
# Блок применён, но подмена имени ЗАПИСАНА: «опознано как» — честная бухгалтерия, по ней
# хост видит, что модель зовёт игрока не его именем. Чего быть не должно — это отказа.
check("отказа по неизвестному имени больше нет",
      not any("не применён" in warning or "ушёл в общий текст" in warning
              for warning in scene["warnings"]), scene["warnings"])
check("подмена имени записана хосту",
      any("опознано как" in warning for warning in scene["warnings"]),
      scene["warnings"])

print("\n=== H. промпт: три правки словами")
check("ХП запрещает доначисление задним числом",
      "задним числом" in P.FMT_HP, P.FMT_HP[-120:])
check("ТОРГОВЕЦ запрещает отговорку закрытой дверью",
      "горн остыл" in P.FMT_TRADER and "лавка ЕСТЬ" in P.FMT_TRADER,
      P.FMT_TRADER[-120:])
check("роль запрещает обещать находки прозой",
      "НАХОДКИ ОБЪЯВЛЯЕТ ИГРА" in P.ROLE, "НАХОДКИ" in P.ROLE)
check("намекать на находку по-прежнему можно",
      "блеск в трещине" in P.ROLE)
# Цена правок: спецификация едет в каждом промпте, и рост обязан быть виден.
check("формат не раздулся", P.estimate_tokens(P.FORMAT) <= 1750,
      P.estimate_tokens(P.FORMAT))

print("\n=== I. структурные инварианты этапа")
with open(os.path.join(ROOT, "dnd", "state.py"), encoding="utf-8") as handle:
    state_source = handle.read()
with open(os.path.join(ROOT, "dnd", "server.py"), encoding="utf-8") as handle:
    server_source = handle.read()
with open(os.path.join(ROOT, "ui", "client.py"), encoding="utf-8") as handle:
    client_source = handle.read()
check("trader_now в схеме состояния", "trader_now" in S.REQUIRED
      and "trader_now" in S.default_state(), sorted(S.REQUIRED)[:3])
dirty = S.default_state()
dirty["trader_now"] = {"нет": "строки"}
S.normalize(dirty)
check("мусор в памяти о лавке чистится", dirty["trader_now"] == "", dirty["trader_now"])
long_name = S.default_state()
long_name["trader_now"] = "и" * 200
S.normalize(long_name)
check("длина имени лавки ограничена",
      len(long_name["trader_now"]) == S.TRADER_NAME_CHARS, len(long_name["trader_now"]))
check("предпочтение живёт в одной функции поиска",
      SRC.count("find_trader(traders, place, current=current)") == 1)
check("флаг ожидания собирается в снимке состояния",
      'view["resolving"]' in server_source)
check("клиент показывает ожидание", "def set_waiting" in client_source
      and 'state.get("resolving")' in client_source)
check("клиент по-прежнему не знает про dnd",
      not any(isinstance(node, (ast.Import, ast.ImportFrom))
              and "dnd" in ast.dump(node)
              for node in ast.walk(ast.parse(client_source))))
check("похожие буквы объявлены таблицей, а не разбросаны",
      state_source.count("_LOOKALIKE") == 0)
with open(os.path.join(ROOT, "dnd", "parse.py"), encoding="utf-8") as handle:
    parse_source = handle.read()
check("свёртка по виду букв — отдельная функция", "def _look(" in parse_source
      and "_LOOKALIKE" in parse_source)
with open(os.path.join(ROOT, "tests", "run_all.py"), encoding="utf-8") as handle:
    registered = handle.read()
check("набор зарегистрирован в прогоне", "stage34_test" in registered)
check("набор интерфейса зарегистрирован", "stage34_gui" in registered)

print()
if bad:
    print(f"ЭТАП 34: ПРОВАЛОВ {len(bad)}")
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print(f"этап 34: все проверки прошли ({TMP})")
