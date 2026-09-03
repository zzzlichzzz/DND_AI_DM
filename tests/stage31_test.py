"""Этап 31: память мест — долгая память мира, которая подаётся порциями.

Требование пользователя дословно: «долгая память как сохранение информации которое не
храниться на прямую в нейросети, а даётся только по мере необходимости». И задача, ради
которой всё делается: «игрок который убил группу гоблинов в лагере гоблинов, снова пришел
туда, а там рассказчик может обыграть что: вы помните как тут была бойня с гоблинами, это
было так давно… И чтобы такое было когда игрока давно не было на локации, а не каждый раз
когда он туда заходит».

Что проверяется:
  * ключ места — основы слов ГОРОДА, шум («в Эле», «городок Эль») не заводит второй мир;
  * реестр без потолка: построенный мир не должен начинать создаваться заново;
  * расстояния ИЗМЕРЯЮТСЯ по приходам и складываются транзитивно (Дейкстра по графу);
  * блок знакомых мест в промпте ПОСТОЯННО, ближние подробно, дальние строкой («лоды»);
  * архив событий подаётся ТОЛЬКО когда прошлый визит выпал из дословной истории;
  * метка ОПИСАНИЕ просится, только пока описания нет;
  * бюджет 20000 живёт в одном месте, дубля NARRATOR_ADDON в промпте нет.

Ни одного сетевого запроса: генерация подменяется целиком.
"""
import ast
import asyncio
import json
import os
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="dnd_stage31_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import config as CFG, parse as PA, prompt as P, state as S  # noqa: E402
import dnd.server as SRV  # noqa: E402
from dnd.server import GameServer, PROTO_VERSION  # noqa: E402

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


def scene(place, desc="", extra=""):
    """Ответ модели с меткой МЕСТО и, если надо, ОПИСАНИЕ."""
    lines = ["### ВСЕМ", "Сцена идёт своим чередом.", f"### МЕСТО: {place}"]
    if desc:
        lines.append(f"### ОПИСАНИЕ: {desc}")
    if extra:
        lines.append(extra)
    lines.append("### ТИП: покой")
    return "\n".join(lines)


def walk(state, *steps):
    """Проводит отряд по маршруту [(место, раунд)], как это делает раунд сервера."""
    for place, round_number in steps:
        S.visit_place(state, place, round_number)
        state["place"] = S.clean_place(place)
        state["round"] = round_number + 1
    return state


print("=== A. ключ места: город, падежи и шум")
# Точка внутри города НЕ расщепляет ведро — иначе история Эля рассыпалась бы на десяток
# записей по одной, а блок памяти въезжал бы в промпт каждые пару раундов.
same_key = ["Эль, рыночная площадь", "Эль, таверна «Пьяный дракон»", "город Эль",
            "городок Эль, ворота", "в Эле, у брода", "Эля, окраина"]
keys = {place: S.place_key(place) for place in same_key}
check("все формулировки одного города дают ОДИН ключ",
      len(set(keys.values())) == 1, keys)
check("и ключ непустой", all(keys.values()), keys)
check("другой город — другой ключ",
      S.place_key("Трон, мост") != S.place_key("Эль, рынок"),
      (S.place_key("Трон, мост"), S.place_key("Эль, рынок")))
# «Дорога в Эль» — НЕ Эль: пока отряд в пути, он не в городе, и дорога не должна стать
# дорогой в саму себя.
check("дорога в город — отдельное место",
      S.place_key("дорога в Эль") != S.place_key("Эль"),
      (S.place_key("дорога в Эль"), S.place_key("Эль")))
check("слово-схема ключа не даёт вовсе", S.place_key("Город") == "", S.place_key("Город"))
check("пустое место ключа не даёт", S.place_key("") == "" and S.place_key(None) == "")
# Вид места («лагерь», «брод») — ЧАСТЬ названия: выброси его, и «Лагерь, костёр» останется
# без ключа, то есть выпадет из памяти мира целиком.
check("вид места остаётся в ключе", S.place_key("Лагерь, костёр") != "",
      S.place_key("Лагерь, костёр"))
check("разные лагеря — разные места",
      S.place_key("Лагерь гоблинов") != S.place_key("Лагерь орков"))

print("\n=== B. подбор ведра: уточнение названия против чужого места")
pool = {S.place_key("Лагерь гоблинов"): S.place_record("Лагерь гоблинов"),
        S.place_key("Эль"): S.place_record("Эль")}
check("уточнённое название попадает в старое ведро",
      S.place_bucket(pool, "Лагерь гоблинов у ручья") == S.place_key("Лагерь гоблинов"),
      S.place_bucket(pool, "Лагерь гоблинов у ручья"))
check("и обратно: потеря хвоста тоже",
      S.place_bucket(pool, "Лагерь гоблинов, землянки") == S.place_key("Лагерь гоблинов"))
# Односложный ключ требует точного совпадения: иначе «Лагерь» притянул бы и гоблинов,
# и орков, а «дорога в Эль» слилась бы с Элем.
one_word = {S.place_key("Лагерь"): S.place_record("Лагерь")}
check("обобщённое односложное название не притягивает чужое",
      S.place_bucket(one_word, "Лагерь гоблинов") != S.place_key("Лагерь"),
      S.place_bucket(one_word, "Лагерь гоблинов"))
check("дорога не сливается с городом",
      S.place_bucket(pool, "дорога в Эль") != S.place_key("Эль"),
      S.place_bucket(pool, "дорога в Эль"))
check("незнакомое место получает свой ключ",
      S.place_bucket(pool, "Трон, мост") == S.place_key("Трон, мост"))
check("find_place ищет тем же правилом",
      S.find_place(pool, "в Эле, у брода") is pool[S.place_key("Эль")])
check("незнакомое место не находится", S.find_place(pool, "Курган") is None)


print("\n=== C. визиты и измеренные дороги")
world = walk(S.default_state(),
             ("Эль, рынок", 5), ("Лагерь гоблинов, землянки", 8), ("Трон, мост", 12))
el = S.find_place(world["places"], "Эль")
camp = S.find_place(world["places"], "Лагерь гоблинов")
tron = S.find_place(world["places"], "Трон")
check("реестр держит все три места", len(world["places"]) == 3, sorted(world["places"]))
check("раунд первого визита записан", (el["first"], camp["first"], tron["first"]) == (5, 8, 12),
      (el["first"], camp["first"], tron["first"]))
check("дорога измерена по приходу: Эль→лагерь три раунда",
      el["paths"][S.place_key("Лагерь гоблинов")] == 3, el["paths"])
check("и записана у ОБОИХ концов", camp["paths"][S.place_key("Эль")] == 3, camp["paths"])
check("прямой дороги Эль→Трон нет: туда не ходили",
      S.place_key("Трон") not in el["paths"], el["paths"])
# Транзитивность: A→B шли, B→C шли, значит A→C через B — настоящий маршрут известной длины.
far = S.place_distances(world["places"], "Эль, рынок")
check("но расстояние считается через граф: 3+4=7",
      far[S.place_key("Трон")] == 7, far)
check("до себя расстояния нет", S.place_key("Эль") not in far, far)
# Минимум из наблюдений: крюк через подземелье не делает город дальше.
short = walk(world, ("Эль, у брода", 14))
check("короткий путь побеждает: прямой возврат за 2 раунда",
      S.find_place(short["places"], "Эль")["paths"][S.place_key("Трон")] == 2,
      S.find_place(short["places"], "Эль")["paths"])
long_way = walk(short, ("Трон, мост", 40))
check("долгий проход НЕ портит уже измеренное",
      S.find_place(long_way["places"], "Эль")["paths"][S.place_key("Трон")] == 2,
      S.find_place(long_way["places"], "Эль")["paths"])
# Пребывание не то же, что приход: пока отряд стоит на месте, «когда были в прошлый раз»
# не меняется, иначе ответом всегда было бы «в прошлом раунде».
staying = walk(S.default_state(), ("Эль, рынок", 3), ("Эль, таверна", 4), ("Эль, ворота", 5))
check("стоянка в городе визита не переоткрывает",
      S.find_place(staying["places"], "Эль")["seen"] == 0,
      S.find_place(staying["places"], "Эль")["seen"])
check("но последний раунд обновляется",
      S.find_place(staying["places"], "Эль")["last"] == 5)
returned = walk(staying, ("Курган", 9), ("Эль, рынок", 20))
check("возврат запоминает ПРОШЛОЕ пребывание",
      S.find_place(returned["places"], "Эль")["seen"] == 5,
      S.find_place(returned["places"], "Эль")["seen"])
check("мусорное место в реестр не попадает",
      S.visit_place(S.default_state(), "Город", 3) is None)


print("\n=== D. описание места: скелет, а не сводка новостей")
described = walk(S.default_state(), ("Эль, рынок", 2))
check("описание пишется", S.describe_place(described, "Эль, рынок",
                                          "городок в холмах у соснового леса, частокол"))
check("и читается по любой формулировке места",
      "холмах" in S.find_place(described["places"], "в Эле, у брода")["desc"])
check("описание незнакомого места записать некуда",
      not S.describe_place(described, "Курган", "осевший холм"))
check("пустое описание не записывается",
      not S.describe_place(described, "Эль, рынок", "   "))
long_desc = "и" * (S.PLACE_DESC_CHARS + 50)
S.describe_place(described, "Эль, рынок", long_desc)
check("длина описания обрезана",
      len(S.find_place(described["places"], "Эль")["desc"]) == S.PLACE_DESC_CHARS,
      len(S.find_place(described["places"], "Эль")["desc"]))
# Просьба описать место платится один раз на место, а не каждый раунд.
check("у нового места описание просят", bool(P.desc_ask_for(dict(described,
                                                                 place="Курган, плита"))))
S.describe_place(described, "Эль, рынок", "городок в холмах")
check("у знакомого — не просят", not P.desc_ask_for(dict(described, place="Эль, рынок")))
check("без места вовсе — не просят", not P.desc_ask_for(dict(described, place="")))


print("\n=== E. блок знакомых мест: ближние подробно, дальние строкой")
big = S.default_state()
route = [("Эль, рынок", 3), ("Лагерь гоблинов", 6), ("Трон, мост", 10),
         ("Курган, плита", 13), ("Брод у камней", 15), ("Гнилые топи", 18),
         ("Перевал Седой", 22), ("Каменоломня", 27)]
walk(big, *route)
for place, text in (("Эль", "городок в холмах у соснового леса, каменный частокол"),
                    ("Лагерь гоблинов", "землянки за поваленными соснами, брод ниже"),
                    ("Трон", "деревня на выселках, сгоревшая мельница")):
    S.describe_place(big, place, text)
S.remember_place_event(big, "Лагерь гоблинов",
                       {"title": "Засада гоблинов", "outcome": "перебили пятерых у частокола",
                        "from": 6, "to": 7}, spot="у ручья")
block = P.places_block(big["places"], "Каменоломня", big["round"])
check("блок собрался", block, block[:60])
check("шапка запрещает выдумывать новые места рядом",
      "новых мест не выдумывай" in block, block[:200])
check("и называет список ПАМЯТЬЮ, а не видимым из сцены", "ПАМЯТЬ отряда" in block)
near, far = S.places_nearby(big["places"], "Каменоломня")
check("ближних не больше шести", len(near) <= S.PLACES_NEAR, len(near))
check("шесть — потолок печати, а не свойство карты", S.PLACES_NEAR == 6, S.PLACES_NEAR)
check("ближние отсортированы по пути",
      [cost for _r, cost in near] == sorted(cost for _r, cost in near),
      [cost for _r, cost in near])
check("дальние идут ПОСЛЕ ближних",
      all(cost >= near[-1][1] for _r, cost in far) if near and far else True)
check("у ближнего печатается описание", "землянки за поваленными соснами" in block)
check("и раунд визита вместе с давностью",
      "был в раунде 6" in block and "назад" in block, block)
check("последнее событие места названо", "Засада гоблинов" in block)
check("место начала пути помечено", "отсюда начался путь отряда" in block, block)
# Дальние — «совсем чуть чуть информации»: название и путь, без описаний и памяти.
tail = block.split("Дальше отряду знакомы")[-1]
check("у дальних описаний нет", "частокол" not in tail, tail)
check("дальние стоят одной строкой", tail.count("\n") == 0, tail)
check("цена блока в пределах замера (до 500 токенов)",
      P.estimate_tokens(block) <= 500, P.estimate_tokens(block))
check("пустой реестр блока не даёт", P.places_block({}, "Эль", 3) == "")
check("незнакомое место соседей не имеет",
      P.places_block(big["places"], "Незнакомый край", big["round"]) == "")


print("\n=== F. архив места: подаётся редко, а не каждый визит")
# Порог не выбран числом: граница (horizon) — самый старый раунд, ещё представленный
# в промпте. Свежее границы рассказчик и так читает дословно, и второй показ был бы дублём.
memo = walk(S.default_state(), ("Лагерь гоблинов", 6), ("Эль", 9), ("Лагерь гоблинов", 48))
S.remember_place_event(memo, "Лагерь гоблинов",
                       {"title": "Засада гоблинов", "outcome": "перебили пятерых у частокола",
                        "from": 6, "to": 7}, spot="у ручья")
camp = S.find_place(memo["places"], "Лагерь гоблинов")
check("прошлое пребывание запомнено", camp["seen"] == 6, camp["seen"])
old = P.place_memory_block(camp, 49, horizon=40)
check("после долгого отсутствия блок подаётся", old, old[:60])
check("давность посчитана кодом", "42 раунда назад" in old, old)
check("точка внутри города сохранена в записи", "у ручья" in old, old)
check("итог события напечатан", "перебили пятерых" in old, old)
check("шапка отдаёт суждение модели", "решаешь ты" in old, old[:200])
check("и запрещает пересказывать список игрокам", "не пересказывай" in old)
fresh = P.place_memory_block(camp, 49, horizon=5)
check("если прошлый визит ещё виден в промпте — блока нет вовсе", fresh == "", fresh)
first_time = walk(S.default_state(), ("Овраг", 2))
S.remember_place_event(first_time, "Овраг",
                       {"title": "Драка", "outcome": "подрались с волками", "from": 2, "to": 2})
check("в первый заход архива не показываем: он и так в дословных ходах",
      P.place_memory_block(S.find_place(first_time["places"], "Овраг"), 3, horizon=1) == "")
# Событие, ещё лежащее в шкале, печатается БЕЗ итога: факт рассказчик прочитал выше, а
# «что это было здесь и как давно» — новые сведения, которых у события шкалы нет.
S.remember_place_event(memo, "Лагерь гоблинов",
                       {"title": "Вторая стычка", "outcome": "снова дрались у землянок",
                        "from": 44, "to": 45})
mixed = P.place_memory_block(camp, 49, horizon=40)
check("свежее событие названо без итога",
      "Вторая стычка" in mixed and "снова дрались" not in mixed, mixed)
check("а старое — с итогом", "перебили пятерых" in mixed, mixed)
check("записей печатается не больше трёх",
      S.PLACE_MEMORY_IN_PROMPT == 3, S.PLACE_MEMORY_IN_PROMPT)
check("мусорной записи не бывает", P.place_memory_block(None, 5) == "")
long_event = {"title": "Долгий бой", "outcome": "и" * (S.PLACE_EVENT_CHARS + 100),
              "from": 3, "to": 3}
S.remember_place_event(memo, "Эль", long_event)
check("итог записи обрезан один раз при записи",
      len(S.find_place(memo["places"], "Эль")["memory"][-1]["outcome"]) == S.PLACE_EVENT_CHARS,
      len(S.find_place(memo["places"], "Эль")["memory"][-1]["outcome"]))


print("\n=== G. событие достаётся месту большинства своих ходов")
turns = [{"round": i, "place": "Эль, рынок"} for i in range(1, 11)]
turns.append({"round": 11, "place": "Трон, мост"})
check("арка в Эле не уезжает в Трон из-за последнего хода",
      S.place_key(S.turns_place(turns)) == S.place_key("Эль"), S.turns_place(turns))
check("ничья решается свежестью",
      S.place_key(S.turns_place([{"round": 1, "place": "Эль"},
                                 {"round": 2, "place": "Трон"}])) == S.place_key("Трон"))
check("ходы без места места не дают", S.turns_place([{"round": 1}, {"round": 2}]) == "")
check("пустой список тоже", S.turns_place([]) == "" and S.turns_place(None) == "")


print("\n=== H. сейв: чистка, слияние разъехавшихся записей, старые партии")
raw = {"плохой ключ": {"name": "Лагерь гоблинов", "first": 3, "last": 3,
                       "paths": {S.place_key("Эль"): 2},
                       "memory": [{"round": 3, "outcome": "бойня", "title": "Бойня"}]},
       "второй": {"name": "Лагерь гоблинов у ручья", "first": 9, "last": 9, "paths": {},
                  "memory": [{"round": 9, "outcome": "вернулись", "title": "Возврат"}]},
       "город": {"name": "Эль", "first": 1, "last": 4,
                 "paths": {S.place_key("Лагерь гоблинов"): 2}},
       "мусор": {"name": "Город"},
       "не словарь": "строка"}
clean = S.clean_places(raw)
check("ключи пересобраны из имён", set(clean) == {S.place_key("Эль"),
                                                 S.place_key("Лагерь гоблинов")}, sorted(clean))
check("разъехавшиеся записи одного места слиты", len(clean) == 2, sorted(clean))
merged = clean[S.place_key("Лагерь гоблинов")]
check("память обеих записей сохранена", len(merged["memory"]) == 2, merged["memory"])
check("память отсортирована по раунду",
      [item["round"] for item in merged["memory"]] == [3, 9], merged["memory"])
check("первый визит — самый ранний из слитых", merged["first"] == 3, merged["first"])
check("последний — самый поздний", merged["last"] == 9, merged["last"])
check("ребро доехало до слитого ведра",
      clean[S.place_key("Эль")]["paths"].get(S.place_key("Лагерь гоблинов")) == 2,
      clean[S.place_key("Эль")]["paths"])
check("мусорное место выброшено",
      all(record["name"] != "Город" for record in clean.values()), sorted(clean))
check("ребро в несуществующее место выброшено",
      all(target in clean for record in clean.values() for target in record["paths"]))
check("битый реестр даёт пустой", S.clean_places("строка") == {} and S.clean_places(None) == {})
# Старый сейв (партия до этапа 31) обязан читаться: восстановить штампы нечем, и
# выдумывать, в каком городе шёл раунд 12, было бы ложью.
legacy = {"round": 9, "story": "сцена", "players": {}, "premise": "", "private": {},
          "knowledge": [], "events": [],
          "history": [{"round": 1, "actions": {}, "rolls": {}, "public": "было дело"}]}
migrated = S.normalize(json.loads(json.dumps(legacy)))
check("реестр мест в старом сейве пуст, а не битый", migrated["places"] == {},
      migrated["places"])
check("ход без штампа получает пустое место",
      migrated["history"][0]["place"] == "", migrated["history"][0])
check("схема требует places", "places" in S.REQUIRED and "places" in S.default_state())
check("потолка у реестра нет: мир не должен создаваться заново",
      not any(name.startswith("PLACES_LIMIT") for name in dir(S)),
      [name for name in dir(S) if "PLACES" in name])
wide = S.default_state()
walk(wide, *[(f"Место {i}", i * 2 + 1) for i in range(40)])
check("сорок мест живут в реестре без вытеснения", len(wide["places"]) == 40,
      len(wide["places"]))
check("и переживают нормализацию", len(S.clean_places(wide["places"])) == 40,
      len(S.clean_places(wide["places"])))


print("\n=== I. раунд сервера: метка ОПИСАНИЕ, штамп хода, реестр")


async def rounds():
    srv, writers = server("Аня")
    await run_round(srv, scene("Эль, рыночная площадь",
                               desc="городок в холмах у соснового леса, каменный частокол",
                               extra="### РАЗМЕР: городок"))
    place = S.find_place(srv.state["places"], "Эль")
    check("место попало в реестр за один раунд", place is not None, sorted(srv.state["places"]))
    check("описание записано", "холмах" in (place or {}).get("desc", ""), place)
    check("ход получил штамп места",
          srv.state["history"][-1]["place"] == "Эль, рыночная площадь",
          srv.state["history"][-1].get("place"))
    check("схема хода выросла ровно на place",
          set(srv.state["history"][-1]) == {"round", "actions", "rolls", "public",
                                            "private", "place"},
          sorted(srv.state["history"][-1]))
    check("размер поселения по-прежнему пишется", srv.state["town"] == "городок",
          srv.state["town"])

    await run_round(srv, scene("Лагерь гоблинов, землянки"))
    camp = S.find_place(srv.state["places"], "Лагерь гоблинов")
    check("второе место записано", camp is not None, sorted(srv.state["places"]))
    check("дорога измерена сервером", camp["paths"].get(S.place_key("Эль")) == 1,
          camp["paths"])
    check("смена локации объявлена игрокам",
          any("Локация: Лагерь" in m.get("message", "")
              for m in writers["Аня"].of("system")), writers["Аня"].texts())

    # Та же локация другими словами: ни нового места, ни повторного объявления.
    before = len(srv.state["places"])
    await run_round(srv, scene("Лагерь гоблинов у ручья"))
    check("уточнение названия нового места не создаёт",
          len(srv.state["places"]) == before, sorted(srv.state["places"]))
    check("и название обновилось на свежее",
          S.find_place(srv.state["places"], "Лагерь гоблинов")["name"]
          == "Лагерь гоблинов у ручья",
          S.find_place(srv.state["places"], "Лагерь гоблинов")["name"])

    # Молчание модели визит НЕ теряет: отряд, стоящий в лагере, не считается ушедшим.
    quiet = len(srv.state["places"])
    await run_round(srv, "### ВСЕМ\nТишина у костра.\n### ТИП: покой")
    check("раунд без метки МЕСТО реестр не портит",
          len(srv.state["places"]) == quiet, sorted(srv.state["places"]))
    check("последний раунд визита всё равно обновлён",
          S.find_place(srv.state["places"], "Лагерь гоблинов")["last"] == srv.state["round"] - 1,
          S.find_place(srv.state["places"], "Лагерь гоблинов")["last"])

    # Описание принимается и когда его не просили: место могло измениться до неузнаваемости.
    await run_round(srv, scene("Эль, рыночная площадь", desc="выгоревший дотла посад"))
    check("перезапись описания разрешена",
          "выгоревший" in S.find_place(srv.state["places"], "Эль")["desc"],
          S.find_place(srv.state["places"], "Эль")["desc"])

    # Сворачивание: событие уезжает в архив места по большинству ходов.
    saved_fold = SRV.fold_event

    async def fake_fold(settings, turns, title=""):
        rounds_seen = [t.get("round") for t in turns if isinstance(t.get("round"), int)]
        return ({"title": title or "Дела в Эле", "outcome": "отряд обошёл весь город",
                 "from": min(rounds_seen), "to": max(rounds_seen)}, len(turns), None)

    SRV.fold_event = fake_fold
    try:
        history = list(srv.state["history"])
        error = await srv.fold(history, "Дела в Эле")
    finally:
        SRV.fold_event = saved_fold
    check("сворачивание прошло", error is None, error)
    check("событие легло в шкалу", len(srv.state["events"]) == 1, srv.state["events"])
    archived = [record for record in srv.state["places"].values() if record["memory"]]
    check("и в архив ровно одного места", len(archived) == 1,
          [(r["name"], len(r["memory"])) for r in srv.state["places"].values()])
    check("архив достался месту большинства ходов",
          archived[0] is S.find_place(srv.state["places"], "Лагерь гоблинов"),
          archived[0]["name"])
    check("точка внутри города записана в архив",
          archived[0]["memory"][-1]["spot"] != "", archived[0]["memory"][-1])
    check("история обрезана как раньше", srv.state["history"] == [], srv.state["history"])
    return srv


srv_after = asyncio.run(rounds())


print("\n=== J. промпт целиком: блок на месте, дубля надстройки нет, бюджет один")
prompt_text, _overflow = P.build(srv_after.state, {"Аня": "смотрю"}, {"Аня": 14})
check("блок знакомых мест уехал в промпт",
      "Места, которые отряд УЖЕ знает" in prompt_text, prompt_text[:80])
check("описание места видно рассказчику", "выгоревший дотла посад" in prompt_text)
check("место сцены по-прежнему стоит строкой", "Место сцены:" in prompt_text)
# Дубль NARRATOR_ADDON: он входит в NARRATOR_ROLE, и второй раз добавлять его нельзя.
# Проверяется по СОБРАННОМУ промпту, а не по определениям констант, — именно поэтому
# дефект и прожил с этапа 20: глазами по коду он не виден.
narrator_text, _ = P.build(srv_after.state, {}, {}, role=P.NARRATOR)
check("надстройка комментатора в промпте ровно один раз",
      narrator_text.count(P.NARRATOR_ADDON) == 1,
      narrator_text.count(P.NARRATOR_ADDON))
check("и роль рассказчика тоже одна", narrator_text.count(P.ROLE) == 1,
      narrator_text.count(P.ROLE))
tact_text, _ = P.build(srv_after.state, {}, {}, role=P.TACTICIAN)
check("тактику блок мест не нужен: он рисует поле, а не водит отряд по миру",
      "Места, которые отряд УЖЕ знает" not in tact_text)
# Бюджет живёт в одном месте: правка config должна доезжать до вызова без аргументов.
check("бюджет по умолчанию 20000", CFG.DEFAULT_CONTEXT_BUDGET == 20000,
      CFG.DEFAULT_CONTEXT_BUDGET)
check("build берёт бюджет из config, а не из литерала в подписи",
      P.build.__defaults__[0] is None and P.build.__defaults__[1] is None,
      P.build.__defaults__[:2])
big_state = dict(srv_after.state,
                 history=[{"round": i, "actions": {"Аня": "иду"}, "rolls": {"Аня": 10},
                           "public": "проза " * 40, "private": {}, "place": "Эль, рынок"}
                          for i in range(1, 120)])
default_text, default_overflow = P.build(big_state, {}, {})
check("промпт по умолчанию соблюдает бюджет 20000",
      P.estimate_tokens(default_text) <= CFG.DEFAULT_CONTEXT_BUDGET,
      P.estimate_tokens(default_text))
check("и берёт больше ходов, чем прежние 16000",
      P.build(big_state, {}, {}, budget=CFG.DEFAULT_CONTEXT_BUDGET, max_turns=200)[0]
      .count("[Раунд ")
      > P.build(big_state, {}, {}, budget=16000, max_turns=200)[0].count("[Раунд "),
      (P.build(big_state, {}, {}, max_turns=200)[0].count("[Раунд "),
       P.build(big_state, {}, {}, budget=16000, max_turns=200)[0].count("[Раунд ")))
check("предел ходов по умолчанию тоже из config",
      CFG.DEFAULT_HISTORY_TURNS == 40 and default_text.count("[Раунд ") <= 40,
      default_text.count("[Раунд "))


print("\n=== K. структурные инварианты этапа")
with open(os.path.join(ROOT, "dnd", "state.py"), encoding="utf-8") as handle:
    state_source = handle.read()
with open(os.path.join(ROOT, "dnd", "prompt.py"), encoding="utf-8") as handle:
    prompt_source = handle.read()
with open(os.path.join(ROOT, "dnd", "server.py"), encoding="utf-8") as handle:
    server_source = handle.read()
with open(os.path.join(ROOT, "ui", "client.py"), encoding="utf-8") as handle:
    client_source = handle.read()
client_tree = ast.parse(client_source, filename="client.py")

# Единственный путь в реестр мест. Второй означал бы, что «путь измеряется минимумом» и
# «визит отличается от пребывания» надо соблюдать в каждом вызове по отдельности.
check("visit_place объявлен один раз",
      state_source.count("def visit_place(") == 1)
check("и зовётся из сервера ровно один раз",
      server_source.count("visit_place(") == 1, server_source.count("visit_place("))
check("state[\"places\"] в сервере напрямую не пишется",
      'self.state["places"] =' not in server_source)
check("ключ места считает одна функция", state_source.count("def place_key(") == 1)
check("и ведро подбирает одна", state_source.count("def place_bucket(") == 1)
# Правило подбора живёт в двух функциях (по названию и по ключу) — обе обязаны быть
# согласованы, поэтому проверяется, что вторая ссылается на первую словами.
check("подбор по ключу объяснён через подбор по названию",
      "Правило то же, что в place_bucket" in state_source)
check("описание пишет одна функция", state_source.count("def describe_place(") == 1)
check("архив пополняет одна функция",
      state_source.count("def remember_place_event(") == 1)
check("и зовётся она только из сворачивания",
      server_source.count("remember_place_event(") == 1,
      server_source.count("remember_place_event("))
# Бюджет и предел ходов — одно место. Литералы в подписи build были вторым источником
# правды: правка config.py не доезжала ни до одного вызова без явного аргумента.
check("в prompt.py нет литерала 16000", "16000" not in prompt_source)
check("бюджет берётся из config", "config.DEFAULT_CONTEXT_BUDGET" in prompt_source)
check("предел ходов тоже", "config.DEFAULT_HISTORY_TURNS" in prompt_source)
check("надстройка комментатора добавляется в head один раз",
      prompt_source.count("head = [NARRATOR_ROLE") == 1
      and "NARRATOR_ADDON]" not in prompt_source.split("head = [NARRATOR_ROLE")[1][:80],
      prompt_source.split("head = [NARRATOR_ROLE")[1][:80])
# Клиент правил не знает: реестр мест — серверная память, и копий его в интерфейсе быть
# не должно. То же требование, что к таблицам полок на этапе 30.
check("клиент не импортирует dnd",
      not any(str(getattr(node, "module", "") or "").startswith("dnd")
              or any(alias.name.startswith("dnd") for alias in getattr(node, "names", []))
              for node in ast.walk(client_tree)
              if isinstance(node, (ast.Import, ast.ImportFrom))))
for token in ("place_key", "place_bucket", "PLACES_NEAR", "PLACE_NOISE_WORDS",
              "place_distances", "PLACE_MEMORY_IN_PROMPT"):
    check(f"копии «{token}» в клиенте нет", token not in client_source, token)
# Реестр мест клиенту не рассылается: это текст мастера (память хранит чужие тайны),
# как шкала событий и журнал знаний.
check("places не уходит игрокам", "places" not in SRV.CLIENT_FIELDS, SRV.CLIENT_FIELDS)
check("протокол не понижен", PROTO_VERSION >= 24, PROTO_VERSION)
# Механика работает БЕЗ команд (требование пользователя): ни одной новой команды этап
# не добавляет.
check("новых команд этап не вводит",
      "/places" not in server_source and "/место" not in server_source)

print()
if bad:
    print(f"ПРОВАЛЫ ({len(bad)}):")
    for name in bad:
        print("  - " + name)
    sys.exit(1)
print(f"этап 31: все проверки прошли ({TMP})")
check("переполнение по-прежнему считается", len(default_overflow) > 0, len(default_overflow))
check("блок мест не выдавливает несжимаемый низ",
      "Действий в этом раунде нет" in default_text or "Действия этого раунда" in default_text)
