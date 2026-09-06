"""Этап 27: два бага-стоппера живой партии плюс граница мирного урона.

Этап собран по одному сообщению пользователя после живой игры, поэтому каждый блок
отвечает на конкретную его фразу.

ШАГ 1 — ЗАВИСАНИЕ РАУНДА. «Я сходил, но игра решила остановиться, уже около минуты
ничего не происходит и враги не ходят и рассказчик никак не реагирует, хотя я отправил
уже 3 сообщения». Причин было три, и все три складывались:
  * флаг `resolving` поднимался в начале разрешения и снимался в самом конце, а между
    ними — сеть, разбор, десяток применений к состоянию. Исключение на этом пути (а
    `handle` их глотает, чтобы не выкинуть игрока) оставляло флаг поднятым НАВСЕГДА;
  * лимиты ожидания ПЕРЕМНОЖАЛИСЬ: 90 секунд на соединение × 3 попытки × 2 адреса ×
    5 моделей цепочки, плюс сон 2 и 4 секунды между попытками;
  * заявка в замерший раунд получала ответ «Раунд пошёл» — то есть игра уверяла, что
    всё в порядке, ровно когда всё стояло.

ШАГ 2 — ОДИН И ТОТ ЖЕ ТОРГОВЕЦ. «Сейчас я удалил сохранение, а мне всё равно попадается
Гарен кузнец из города Город». Утечка была не в сейве, а в промпте: имя «Гарен» стояло
ОБРАЗЦОМ в описании блока ТОРГОВЕЦ, а «Город» — схемой в описании маркера МЕСТО. Модель
копировала пример дословно, и лавка привязывалась к городу, которого нет, — то есть
к любому городу, потому что `same_place` сравнивает слова.

ШАГ 3 — УРОН ВНЕ БОЯ. «Попал на бродячих собак и получил урон вне боя до того, как
начался бой с ними… в любом случае урон вне боя должен быть, но для каких-то особых
событий». Предел был один — |дельта| <= максимум ХП, — то есть у героя с 10 запаса
модель законно снимала все десять одной строкой прозы. Теперь вне боя не больше трети
запаса, а в раунде, где бой ТОЛЬКО объявлен, блок ХП отбрасывается целиком: первая
стычка обязана прийти броском.

ШАГ 4 — ЦЕПОЧКА МОДЕЛЕЙ. «Модели flash стоит убрать из списка, проблема у них в том что
они постоянно заняты, а flash lite оставить, плюс пытаться делать запрос чаще».

Ни одного сетевого запроса: генерация подменяется целиком, сеть — заглушкой.
"""
import ast
import asyncio
import json
import os
import sys
import tempfile
import time

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="dnd_stage27_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import config as C, net as NET, parse as PA, prompt as P, state as S  # noqa: E402
import dnd.google_backend as GB  # noqa: E402
import dnd.server as SRV  # noqa: E402
from dnd.server import GameServer  # noqa: E402
from _sources import SRC  # noqa: E402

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

    def texts(self):
        return " | ".join(str(m.get("message") or "") for m in self.sent if m.get("message"))


def player(**fields):
    card = dict(S.new_player(), hp=10, max_hp=10)
    card.update(fields)
    return card


def server(*names):
    srv = GameServer("тест")
    srv.state = S.default_state()
    writers = {}
    for name in names or ("Аня",):
        srv.state["players"][name] = player()
        handle = W()
        srv.clients[handle] = name
        writers[name] = handle
    srv.state["host"] = (names or ("Аня",))[0]
    return srv, writers


def faker(text, error=None):
    """Подменная генерация с готовым ответом."""
    async def fake(state, actions, rolls, model=None, secret=(), roll_details=None,
                   thinking_budget=0, role=None):
        if error:
            return None, error, None
        return PA.parse_scene(text, list(state["players"])), None, "модель"
    return fake


async def run_round(srv, fake, action="иду вперёд", who="Аня"):
    saved = SRV.generate_scene
    SRV.generate_scene = fake
    try:
        srv.actions[who] = action
        await srv.resolve_round()
    finally:
        SRV.generate_scene = saved


print("=== A. промпт больше не диктует имя торговца и слово «Город»")
# Главное: в спецификации блока ТОРГОВЕЦ нет ГОТОВОГО имени. Модель копирует пример
# охотнее, чем читает правило (это уже замерено на блоке ВРАГ), и один образец давал
# одного лавочника на весь мир — трижды подряд в разных сессиях.
check("имени-образца в блоке ТОРГОВЕЦ нет", "Гарен" not in P.FMT_TRADER, P.FMT_TRADER[:80])
check("вместо него описана СТРОКА, а не значение",
      "имя лавочника" in P.FMT_TRADER and "ремесло одним словом" in P.FMT_TRADER)
check("и сказано придумать имя самому",
      "ПРИДУМАЙ САМ" in P.FMT_TRADER and "повторять чужое имя" in P.FMT_TRADER)
# Слово «Город» стояло схемой формата, и модель приняла её за значение.
check("схемы «Город, точка» в описании МЕСТА больше нет",
      "«Город, точка»" not in P.FMT_TAIL, P.FMT_TAIL[:120])
check("вместо неё требование собственного названия",
      "СОБСТВЕННОЕ НАЗВАНИЕ" in P.FMT_TAIL)
check("а слова-заглушки названы запрещёнными",
      "описание формата, а не имя" in P.FMT_TAIL)
# Пример города при этом ОСТАЛСЯ («Эль, таверна»), и это не забывчивость: без примера
# формата модель ставит один уровень вместо двух. Опасен образец ИМЕНИ ЛАВОЧНИКА
# (он создаёт сущность в мире) и слово-схема; пример места сущностей не создаёт.
check("пример формы места остался, чтобы уровней было два", "Эль," in P.FMT_TAIL)
# Блоки формата собираются из тех же кусков: правка одного места доезжает во все три.
for label, spec in (("полный", P.FORMAT), ("торговый", P.FORMAT_TRADE)):
    check(f"{label} формат собран из правленого куска", "Гарен" not in spec)


print("\n=== B. слово-схема не становится местом")
# Проверка кодом, а не только формулировкой: правку промпта модель может проигнорировать,
# и это уже случалось (правило MEASUREMENTS «сказанное словом — угадывается»).
for raw in ("Город, рыночный квартал", "город Город", "Города, площадь",
            "Точка, где-то", "место, тут", "поселение, окраина", "Название, тут",
            "Деревня, колодец"):
    check(f"«{raw}» отклонено как описание формата", S.clean_place(raw) == "", raw)
# Настоящие названия не пострадали, включая обыденно звучащие и уточнённые словом «город».
for raw in ("Эль, рынок", "Городок, кузня", "Брод, пристань", "Город Эль, рынок",
            "Деревня Дубки, колодец", "Старая Пристань у Брода, док", "Лес"):
    check(f"«{raw}» осталось местом", S.clean_place(raw) == raw, S.clean_place(raw))
# Отбрасывается ВСЯ строка, а не только город: точка без города никуда не адресует,
# а «неизвестно» честнее ложной привязки — на неизвестном месте лавка просто не откроется.
check("город не подменяется точкой", S.place_city("Город, рынок") == "")
check("и точка не остаётся сиротой", S.place_spot("Город, рынок") == "")
# Список слов — единственный источник, и проверка идёт по ОСНОВАМ (падежи склейкой
# не собираются, это правило проекта).
check("список слов-схем существует и непустой", bool(S.PLACE_SCHEMA_WORDS))
check("сравнение по основам, а не по подстроке",
      S.clean_place("Городище, вал") == "Городище, вал",
      S.clean_place("Городище, вал"))


async def place_scenario():
    print("\n=== C. подставленная схема не доезжает до состояния и до лавки")
    srv, w = server("Аня")
    srv.state["place"] = "Эль, рыночная площадь"
    await run_round(srv, faker("### ВСЕМ\nТы на площади.\n"
                               "### ТОРГОВЕЦ\nГарен, кузнец\n"
                               "ТИП: торговля\nМЕСТО: Город, рыночный квартал"))
    check("место осталось прежним, схема не записана",
          srv.state["place"] == "Эль, рыночная площадь", srv.state["place"])
    # Лавка при этом открылась — в ПРЕЖНЕМ городе, а не в выдуманном «Городе».
    garen = [record for record in (srv.state.get("traders") or {}).values()]
    check("лавка привязана к настоящему городу",
          garen and garen[0]["city"] == "Эль", garen)
    check("а не к слову-схеме",
          not any(record["city"].lower() == "город" for record in garen), garen)

    print("\n=== D. урон вне боя срезан до трети запаса")
    srv, w = server("Аня")
    srv.state["players"]["Аня"] = player(hp=10, max_hp=10)
    await run_round(srv, faker("### ВСЕМ\nЛовушка щёлкает.\n### ХП: Аня\n-9\nТИП: покой"))
    check("девять урона стали тремя: треть от 10",
          srv.state["players"]["Аня"]["hp"] == 7,
          srv.state["players"]["Аня"]["hp"])
    # Обрезка, а не отказ: отброшенная дельта означала бы прозу про рану без раны.
    hp_msgs = [m for m in w["Аня"].of("hp") if m.get("source") == "scene"]
    check("урон всё же объявлен игроку", bool(hp_msgs), w["Аня"].of("hp"))
    # Законный урон в пределах трети не трогается вовсе.
    srv.state["players"]["Аня"] = player(hp=10, max_hp=10)
    await run_round(srv, faker("### ВСЕМ\nКамень бьёт по плечу.\n"
                               "### ХП: Аня\n-2\nТИП: покой"))
    check("урон в пределах трети проходит как есть",
          srv.state["players"]["Аня"]["hp"] == 8,
          srv.state["players"]["Аня"]["hp"])
    # Лечение предел не трогает: он стоит против выдуманной смерти, не против спасения.
    await run_round(srv, faker("### ВСЕМ\nОтвар помогает.\n### ХП: Аня\n+2\nТИП: покой"))
    check("лечение не срезается", srv.state["players"]["Аня"]["hp"] == 10,
          srv.state["players"]["Аня"]["hp"])

    print("\n=== E. в раунде завязки боя блок ХП отброшен целиком")
    srv, w = server("Аня")
    srv.state["players"]["Аня"] = player(hp=10, max_hp=10)
    await run_round(srv, faker("### ВСЕМ\nИз подворотни выскакивают собаки.\n"
                               "### ХП: Аня\n-3\nТИП: бой"))
    check("бой объявлен", srv.state["scene_type"] == "бой", srv.state["scene_type"])
    check("а укус до инициативы не применён",
          srv.state["players"]["Аня"]["hp"] == 10,
          srv.state["players"]["Аня"]["hp"])
    # Мирная сцена боя не объявляет, поэтому ловушки и лава этой проверкой не задеты:
    # у них тип «покой», и они проходят путём выше (блок D).

    print("\n=== F. урон в идущем бою считает код, а не проза")
    # На готовом поле формат комментатора блока ХП не содержит вовсе (этап 20), но если
    # модель напишет его по инерции, обрезка мирного предела применяться НЕ должна:
    # там урон законно бывает больше трети (Огненный шар это 8d6).
    srv, w = server("Аня")
    srv.state["players"]["Аня"] = player(hp=10, max_hp=10)
    battle = S.default_battle()
    battle.update({"active": True, "ready": True, "width": 15, "height": 15})
    battle["units"] = {"Аня": {"pos": [3, 7], "speed": 6, "is_player": True},
                       "Огр": {"pos": [9, 9], "speed": 6, "is_player": False,
                               "hp": 20, "max_hp": 20, "ac": 12, "damage": "1d4"}}
    srv.state["battle"] = battle
    srv.state["scene_type"] = "бой"
    hurt = srv.apply_scene_hp({"Аня": -8}, during_battle=True)
    check("в бою дельта не срезается по трети",
          srv.state["players"]["Аня"]["hp"] == 2, srv.state["players"]["Аня"]["hp"])
    check("и применение объявлено", len(hurt) == 1, hurt)

    print("\n=== G. заявка в идущий раунд не получает «Раунд пошёл»")
    srv, w = server("Аня")
    srv.actions["Аня"] = "иду вперёд"
    srv.resolving = True
    try:
        line = srv.waiting_line()
    finally:
        srv.resolving = False
    check("пока идёт разрешение, игроку говорят правду",
          "следующий" in line and "Раунд пошёл" not in line, line)
    check("а когда никто не ждёт — прежняя фраза", srv.waiting_line() == "Раунд пошёл.",
          srv.waiting_line())

    print("\n=== H. авария в раунде не запирает сервер навсегда")
    srv, w = server("Аня")
    # Ломаем не генерацию: её исключения ask_scene ловит сам и раунд идёт по ветке
    # «рассказчик недоступен». Дефект был в ДРУГОМ — в том, что любой сбой ПОСЛЕ
    # подъёма флага оставлял его поднятым, а таких мест на пути раунда десятки.
    # Спасброски подходят идеально: они стоят сразу после `self.resolving = True`.
    saved_saves = srv.roll_death_saves

    def explode():
        raise RuntimeError("сломалось посреди раунда")

    srv.roll_death_saves = explode
    try:
        srv.actions["Аня"] = "иду вперёд"
        try:
            await srv.resolve_round()
            check("авария действительно случилась", False)
        except RuntimeError:
            pass
    finally:
        srv.roll_death_saves = saved_saves
    # Ключевое: флаг снят. До этапа 27 он остался бы True, и сервер перестал бы вести
    # раунды до перезапуска — ровно то, что видела живая партия.
    check("флаг разрешения снят после аварии", srv.resolving is False, srv.resolving)
    check("игрокам сказано, что раунд оборвался",
          "оборвал" in w["Аня"].texts(), w["Аня"].texts())
    # И сервер действительно снова работает: следующий раунд проходит насквозь.
    await run_round(srv, faker("### ВСЕМ\nСцена после сбоя.\nТИП: покой"))
    check("следующий раунд прошёл нормально",
          srv.state["story"] == "Сцена после сбоя.", srv.state["story"])
    check("и номер раунда сдвинулся", srv.state["round"] >= 2, srv.state["round"])

    print("\n=== I. чужой идущий раунд аварийным снятием не задет")
    # Признак владения передаётся списком, а не чтением флага: иначе аварийное снятие
    # освободило бы ЧУЖОЙ, ещё живой раунд.
    srv, w = server("Аня")
    srv.resolving = True
    try:
        # auto=True: молчаливый отказ «раунд уже идёт». Своего флага этот вызов не ставил.
        await srv.resolve_round(auto=True)
        check("вызов, который флага не ставил, его и не снимает", srv.resolving is True)
    finally:
        srv.resolving = False


asyncio.run(place_scenario())


print("\n=== J. цепочка моделей: только lite")
# Обычная flash почти всегда занята (503 «high demand»), и держать её в запасе значило
# не «запас», а гарантированную задержку: каждая попытка ждала свой таймаут.
check("в умолчаниях нет flash-не-lite",
      all("flash-lite" in name or "lite" in name for name in C.DEFAULT_FALLBACKS),
      C.DEFAULT_FALLBACKS)
check("цепочка короткая: основная плюс две",
      len(C.DEFAULT_FALLBACKS) == 2, C.DEFAULT_FALLBACKS)
_settings = C.load_config()._replace(model=C.DEFAULT_MODEL,
                                    fallback_models=list(C.DEFAULT_FALLBACKS))
check("в собранной цепочке нет обычной flash",
      not any(name.endswith("flash") or "flash-preview" in name
              for name in GB.model_chain(_settings)),
      GB.model_chain(_settings))


print("\n=== K. дедлайн раунда: лимиты больше не перемножаются")
check("таймаут одного запроса есть в настройках и он секунды, а не полторы минуты",
      5 <= C.DEFAULT_REQUEST_TIMEOUT <= 60, C.DEFAULT_REQUEST_TIMEOUT)
check("и есть общий потолок на весь раунд",
      C.DEFAULT_ROUND_TIMEOUT >= C.DEFAULT_REQUEST_TIMEOUT, C.DEFAULT_ROUND_TIMEOUT)
_live = C.load_config()
check("настройки отдают оба числа", _live.request_timeout > 0 and _live.round_timeout > 0,
      (_live.request_timeout, _live.round_timeout))
# Старые Settings (их собирают восемнадцать тестовых наборов, часть позиционно) не должны
# ломаться от новых полей: читаем через getattr с умолчанием.
_old = C.Settings(api_key="k", model="m", fallback_models=["a"], doh_endpoint="",
                  max_output_tokens=1, temperature=0.5, context_budget_tokens=1000,
                  history_turns=1, digest_max_chars=300)
check("старый Settings без новых полей читается",
      GB._request_timeout(_old) == C.DEFAULT_REQUEST_TIMEOUT
      and GB._round_timeout(_old) == C.DEFAULT_ROUND_TIMEOUT,
      (GB._request_timeout(_old), GB._round_timeout(_old)))

# Цепочка обязана бросить отказ, а не идти дальше, когда срок вышел. Проверяется без
# сети: подменяем один запрос на «долгий и неудачный».
_calls = {"n": 0}


def slow_fail(settings, model, prompt, thinking_budget=0, deadline=None):
    _calls["n"] += 1
    time.sleep(0.05)
    raise GB.SceneError("Google перегружен (503)", retryable=True)


_saved_one = GB._request_one
GB._request_one = slow_fail
try:
    tiny = _live._replace(model="a", fallback_models=["b", "c", "d", "e"],
                          round_timeout=15, request_timeout=5)
    # Срок ещё не вышел — цепочка проходится целиком и отказывает по последней модели.
    try:
        GB.request_text(tiny, "промпт")
        check("цепочка без срока всё равно отказывает", False)
    except GB.SceneError as error:
        check("отказ называет все опробованные модели",
              "ни одна модель не ответила" in str(error), str(error))
    check("опробованы все пять", _calls["n"] == 5, _calls["n"])

    # А теперь срок мал, а каждая модель отвечает медленно: цепочка обязана оборваться
    # на середине. Это и есть исправление — раньше пять моделей по 90 секунд на попытку
    # складывались в минуты, и игрок смотрел в замерший экран без единой ошибки.
    def slower_fail(settings, model, prompt, thinking_budget=0, deadline=None):
        _calls["n"] += 1
        time.sleep(0.6)
        raise GB.SceneError("Google перегружен (503)", retryable=True)

    GB._request_one = slower_fail
    _calls["n"] = 0
    short = _live._replace(model="a", fallback_models=["b", "c", "d", "e"],
                          round_timeout=1, request_timeout=5)
    try:
        GB.request_text(short, "промпт")
        check("истёкший срок обрывает цепочку", False)
    except GB.SceneError as error:
        check("истёкший срок обрывает цепочку",
              "за отведённое время" in str(error), str(error)[:90])
    check("и до конца цепочки дело не дошло", 0 < _calls["n"] < 5, _calls["n"])
finally:
    GB._request_one = _saved_one


print("\n=== L. сетевой слой: дедлайн и короткая пауза")
_slept = []
_saved_sleep = NET.time.sleep
_saved_resolve = NET.resolve


def fake_resolve(host, doh_endpoint=None, timeout=15):
    return ["203.0.113.1"]


NET.resolve = fake_resolve
NET.time.sleep = lambda seconds: _slept.append(seconds)
try:
    # Пауза между попытками была 2 и 4 секунды — восемь секунд сна на трёх попытках.
    class Boom:
        def __init__(self, *args, **kwargs):
            pass

        def request(self, *args, **kwargs):
            raise OSError("сеть недоступна")

        def getresponse(self):
            raise OSError("сеть недоступна")

        def close(self):
            pass

    _saved_conn = NET._PinnedHTTPSConnection
    NET._PinnedHTTPSConnection = Boom
    try:
        try:
            NET.request_json("host", "/path", {"a": 1}, doh_endpoint="", attempts=3)
            check("недоступная сеть даёт NetError", False)
        except NET.NetError as error:
            check("недоступная сеть даёт NetError", True, str(error)[:60])
        check("пауза между попытками меньше секунды",
              _slept and all(pause < 1 for pause in _slept), _slept)
        # С истёкшим дедлайном не спим вовсе и не открываем соединений.
        _slept.clear()
        try:
            NET.request_json("host", "/path", {"a": 1}, doh_endpoint="", attempts=3,
                             deadline=time.monotonic() - 1)
            check("истёкший дедлайн обрывает попытки", False)
        except NET.NetError as error:
            check("истёкший дедлайн обрывает попытки",
                  "время" in str(error), str(error)[:80])
        check("и сна при истёкшем дедлайне нет", _slept == [], _slept)
    finally:
        NET._PinnedHTTPSConnection = _saved_conn
finally:
    NET.time.sleep = _saved_sleep
    NET.resolve = _saved_resolve


print("\n=== M. структурные инварианты этапа")
with open(os.path.join(ROOT, "dnd", "server.py"), encoding="utf-8") as handle:
    server_source = handle.read()
with open(os.path.join(ROOT, "dnd", "state.py"), encoding="utf-8") as handle:
    state_source = handle.read()
server_tree = ast.parse(server_source, filename="server.py")

# Флаг resolving снимается в обёртке, и снятие там ровно одно на аварийном пути.
_lines = server_source.splitlines()


def line_of(needle, start=0):
    for index in range(start, len(_lines)):
        if needle in _lines[index]:
            return index + 1
    return -1


_wrapper = line_of("async def resolve_round")
_body = line_of("async def _resolve_round")
_finally = line_of("finally:", _wrapper)
check("у разрешения раунда есть обёртка и приватное тело",
      0 < _wrapper < _body, (_wrapper, _body))
check("обёртка снимает флаг в finally, а не в удачной ветке",
      0 < _finally < _body, (_finally, _body))
check("снятие идёт по признаку владения, а не по чтению флага",
      "if acquired and self.resolving" in server_source)
# Обрезка мирного урона живёт в состоянии, а не в сервере: правило — там же, где apply_hp.
# С этапа 43 правило переехало в dnd/vitals.py вместе с apply_hp; сторож переведён
# с чтения state.py текстом на реестр (MEASUREMENTS 5.1): держится за правило
# «объявлено один раз и не в сервере», а не за конкретный файл.
check("предел мирного урона объявлен в состоянии",
      SRC.defs("cap_peace_damage") == 1
      and SRC.module_of("cap_peace_damage") != "dnd/server.py",
      (SRC.defs("cap_peace_damage"), SRC.module_of("cap_peace_damage")))
check("и зовётся из сервера один раз",
      server_source.count("cap_peace_damage(") == 1,
      server_source.count("cap_peace_damage("))
check("доля запаса — одна константа",
      SRC.module_of("PEACE_DAMAGE_SHARE") == "dnd/vitals.py",
      SRC.module_of("PEACE_DAMAGE_SHARE"))
# Единственный путь применения дельт рассказчика остался единственным.
check("apply_scene_hp зовётся из одного места",
      server_source.count("self.apply_scene_hp(") == 1,
      server_source.count("self.apply_scene_hp("))
# Слова-схемы места проверяются в одном месте — внутри clean_place. Ищется во всём пакете
# dnd (реестр tests/_sources.py), а не в state.py: с этапа 35 имя места живёт в
# dnd/world/naming.py, и сторож по одному файлу перестал бы что-либо охранять.
check("clean_place — единственный сторож слов-схем",
      SRC.count("_is_schema_word(") == 2,
      SRC.count("_is_schema_word("))
# Инвариант 2 не тронут: клиент по-прежнему не знает правил.
with open(os.path.join(ROOT, "ui", "client.py"), encoding="utf-8") as handle:
    client_source = handle.read()
client_tree = ast.parse(client_source, filename="client.py")
check("клиент не импортирует dnd",
      not any(str(getattr(node, "module", "") or "").startswith("dnd")
              or any(alias.name.startswith("dnd") for alias in getattr(node, "names", []))
              for node in ast.walk(client_tree)
              if isinstance(node, (ast.Import, ast.ImportFrom))))
for token in ("PEACE_DAMAGE_SHARE", "PLACE_SCHEMA_WORDS", "round_timeout"):
    check(f"копии «{token}» в клиенте нет", token not in client_source, token)

print()
if bad:
    print(f"ПРОВАЛЫ ({len(bad)}):")
    for name in bad:
        print("  - " + name)
    sys.exit(1)
print(f"этап 27: все проверки прошли ({TMP})")
