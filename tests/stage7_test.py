import asyncio
import json
import os
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="dnd_stage7_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import google_backend as G, prompt as P, state as S  # noqa: E402
from dnd.parse import parse_event  # noqa: E402
from dnd.server import GameServer  # noqa: E402

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


def turn(number, public="итог раунда", private=None):
    return {"round": number, "actions": {"Аня": "иду вперёд"}, "rolls": {"Аня": 12},
            "public": public, "private": private or {}}


print("\n=== A. разбор ответа сжатия")
title, outcome = parse_event("НАЗВАНИЕ: Драка с волками\nИТОГ: стая отступила, Аня ранена")
check("название разобрано", title == "Драка с волками", repr(title))
check("итог разобран", outcome == "стая отступила, Аня ранена", repr(outcome))

title, outcome = parse_event("**НАЗВАНИЕ:** Ночь в трактире\n**ИТОГ:** староста обещал 50 золотых")
check("markdown вокруг маркера снят", title == "Ночь в трактире", repr(title))
check("markdown в итоге снят", outcome == "староста обещал 50 золотых", repr(outcome))

title, outcome = parse_event("ИТОГ: без названия, зато с итогом")
check("без названия итог всё равно есть", (title, outcome) == ("", "без названия, зато с итогом"),
      (title, outcome))

title, outcome = parse_event("Просто текст без всякой разметки, две\nстроки")
check("без разметки весь ответ становится итогом",
      title == "" and outcome == "Просто текст без всякой разметки, две строки", (title, outcome))

title, outcome = parse_event("НАЗВАНИЕ: Погоня\nИТОГ: первая строка\nвторая строка\n\nтретья")
check("многострочный итог склеен",
      outcome == "первая строка вторая строка третья", repr(outcome))

title, outcome = parse_event("Итог этого боя был печален для всех.\nИтоги подводить рано.")
check("проза со словом «Итог» без двоеточия не маркер",
      outcome == "Итог этого боя был печален для всех. Итоги подводить рано.", repr(outcome))

title, outcome = parse_event("НАЗВАНИЕ: «Кровь Валдемара»\nИТОГ: печать вскрыта")
check("кавычки в названии сняты", title == "Кровь Валдемара", repr(title))

title, outcome = parse_event("НАЗВАНИЕ: Первое\nНАЗВАНИЕ: Второе\nИТОГ: текст")
check("второе название игнорируется", title == "Первое", repr(title))

for junk in [None, "", 0, b"x", "НАЗВАНИЕ:", "ИТОГ:", "\x00", [], {"a": 1}]:
    out = parse_event(junk)
    check(f"мусор {junk!r:12.12} не роняет разбор",
          isinstance(out, tuple) and len(out) == 2 and isinstance(out[0], str))

print("\n=== B. состояние: схема, лимиты, миграция")
events = S.clean_events([
    {"title": "Драка", "outcome": "стая\nотступила", "from": 1, "to": 9},
    {"title": None, "outcome": "без названия", "from": "10", "to": -5},
    {"title": "нет итога", "outcome": "   "},
    "мусор", None, 42, {"outcome": "только итог"},
])
check("битые записи выброшены", len(events) == 3, events)
check("переводы строк в итоге схлопнуты", events[0]["outcome"] == "стая отступила", events[0])
check("нестроковое название стало пустым", events[1]["title"] == "", events[1])
check("нечисловые границы обнулены", (events[1]["from"], events[1]["to"]) == (0, 0), events[1])
check("схема ровно из четырёх полей",
      all(set(e) == {"title", "outcome", "from", "to"} for e in events), events)

long_event = S.clean_events([{"title": "т" * 200, "outcome": "и" * 2000, "from": 1, "to": 2}])[0]
check("название обрезано", len(long_event["title"]) == S.EVENT_TITLE_CHARS, len(long_event["title"]))
check("итог обрезан", len(long_event["outcome"]) == S.EVENT_CHARS, len(long_event["outcome"]))
check("просим у модели меньше, чем режем", S.EVENT_ASK_CHARS < S.EVENT_CHARS)

many = S.clean_events([{"title": f"№{i}", "outcome": f"итог {i}", "from": i, "to": i}
                       for i in range(100)])
check("штучный предел соблюдён", len(many) == S.EVENTS_LIMIT, len(many))
check("выпадают самые старые", many[0]["title"] == f"№{100 - S.EVENTS_LIMIT}", many[0])

wide = [{"title": f"№{i}", "outcome": "и" * 400, "from": i, "to": i} for i in range(10)]
kept, dropped = S.trim_events(wide, 1000)
check("бюджет шкалы соблюдён",
      sum(len(e["title"]) + len(e["outcome"]) for e in kept) <= 1000, kept)
check("выпавшие посчитаны", dropped == 10 - len(kept), (dropped, len(kept)))
check("свежее событие осталось", kept[-1]["title"] == "№9", kept[-1])

kept, dropped = S.trim_events([{"title": "одно", "outcome": "и" * 5000, "from": 1, "to": 2}], 100)
check("единственное событие не выпадает даже сверх бюджета", len(kept) == 1 and dropped == 0,
      (len(kept), dropped))

old_save = {"round": 5, "story": "сцена", "players": {}, "history": [],
            "digest": "Отряд дошёл до деревни. Только Аня знает про амулет.",
            "premise": "", "private": {}, "options": [], "knowledge": []}
migrated = S.normalize(json.loads(json.dumps(old_save)))
check("старый конспект стал первым событием",
      len(migrated["events"]) == 1 and "амулет" in migrated["events"][0]["outcome"],
      migrated["events"])
check("название миграции понятное", migrated["events"][0]["title"] == "Ранее", migrated["events"])
check("границ раундов у миграции нет",
      (migrated["events"][0]["from"], migrated["events"][0]["to"]) == (0, 0), migrated["events"])
check("поле digest исчезло из состояния", "digest" not in migrated, list(migrated))
check("digest убран из схемы", "digest" not in S.REQUIRED and "digest" not in S.default_state())
check("events есть в схеме", S.REQUIRED.get("events") == [] and S.default_state()["events"] == [])

mixed = S.normalize({"digest": "старое", "events": [{"title": "новое", "outcome": "уже было",
                                                    "from": 1, "to": 2}]})
check("миграция встаёт ПЕРЕД существующей шкалой",
      [e["title"] for e in mixed["events"]] == ["Ранее", "новое"], mixed["events"])
check("миграция идемпотентна", S.normalize(json.loads(json.dumps(mixed)))["events"]
      == mixed["events"])

print("\n=== C. промпт")
timeline = [{"title": "Драка с волками", "outcome": "стая отступила", "from": 1, "to": 9},
            {"title": "", "outcome": "переход через болото", "from": 10, "to": 10},
            {"title": "Ранее", "outcome": "древность", "from": 0, "to": 0}]
block = P.events_block(timeline)
print("   " + block.replace("\n", "\n   "))
check("диапазон раундов подписан", "Раунды 1-9. Драка с волками: стая отступила" in block, block)
check("один раунд в единственном числе", "Раунд 10: переход через болото" in block, block)
check("событие без границ без подписи раундов", "Ранее: древность" in block, block)
check("пустая шкала не даёт блока", P.events_block([]) == "" and P.events_block(None) == "")

state = dict(S.default_state(), events=timeline, premise="завязка",
             players={"Аня": dict(S.PLAYER_DEFAULTS)}, story="сейчас",
             history=[turn(i) for i in range(1, 6)])
text, overflow = P.build(state, {"Аня": "иду"}, {"Аня": 15}, budget=16000)
check("шкала попала в промпт", "Драка с волками" in text)
check("шкала стоит в голове, до карточек",
      text.index("Драка с волками") < text.index("Игроки:"), )
check("шкала после завязки", text.index("завязка") < text.index("Драка с волками"))
check("прежней формулировки конспекта нет", "сжатый пересказ" not in text)

big = [{"title": f"событие {i}", "outcome": "и" * 400, "from": i, "to": i} for i in range(30)]
state_big = dict(state, events=big, history=[turn(i) for i in range(1, 40)])
text_big, overflow_big = P.build(state_big, {}, {}, budget=6000)
check("бюджет соблюдён даже с огромной шкалой",
      P.estimate_tokens(text_big) <= 6000, P.estimate_tokens(text_big))
check("за бюджет вытеснена история, а не шкала целиком",
      len(overflow_big) > 0 and "событие 29" in text_big, len(overflow_big))
check("из шкалы выпали самые старые события", "событие 0:" not in text_big)
check("шкала в состоянии не тронута", len(state_big["events"]) == 30)

floor = P.build(dict(S.default_state(), events=big), {}, {}, budget=50)[0]
check("при абсурдном бюджете остаётся одно событие, а не ноль",
      floor.count("событие ") == 1 and "событие 29" in floor, floor.count("событие "))

ask = P.event_prompt([turn(11), turn(12)], S.EVENT_ASK_CHARS)
check("промпт просит НАЗВАНИЕ", "НАЗВАНИЕ:" in ask)
check("промпт просит ИТОГ", "ИТОГ:" in ask)
check("промпт передаёт предел итога", str(S.EVENT_ASK_CHARS) in ask)
check("промпт хранит атрибуцию тайн", "КОМУ известен каждый секрет" in ask)
check("промпт запрещает добавлять лишнее", "чего нет в этих раундах" in ask)
check("сворачиваемые раунды в промпте", "[Раунд 11]" in ask and "[Раунд 12]" in ask)
# Замерено на живой модели: шкала как опора заставляла её повторять тайны прошлых событий.
check("прошлая шкала в промпт сжатия НЕ уходит",
      "Что было раньше" not in ask and "Драка с волками" not in ask)
check("промпт сжатия не растёт вместе с кампанией",
      len(P.event_prompt([turn(11)], 400)) == len(ask) - len(P._turn_block(turn(12))) - 2,
      (len(ask), len(P.event_prompt([turn(11)], 400))))
check("summary_prompt больше нет", not hasattr(P, "summary_prompt"))
check("compress_history больше нет", not hasattr(G, "compress_history"))


class W:
    def __init__(self):
        self.sent = []

    def write(self, data):
        self.sent.append(json.loads(data.decode()))

    async def drain(self):
        pass

    def of(self, kind):
        return [m for m in self.sent if m.get("type") == kind]

    def texts(self):
        return " ".join(json.dumps(m, ensure_ascii=False) for m in self.sent)


def server(rounds=6, budget=16000):
    srv = GameServer("тест")
    srv.settings = srv.settings._replace(api_key="ключ-для-теста", context_budget_tokens=budget,
                                         digest_max_chars=3000)
    srv.state = S.default_state()
    srv.state["players"]["Аня"] = dict(S.PLAYER_DEFAULTS)
    srv.state["history"] = [turn(i) for i in range(1, rounds + 1)]
    srv.state["round"] = rounds + 1
    srv.state["story"] = "текущая сцена"
    w = W()
    srv.clients[w] = "Аня"
    return srv, w


def reply(text):
    def fake(settings, prompt, *rest):
        return text, "тестовая-модель"
    return fake


async def scenario():
    print("\n=== D. команда /event")
    srv, w = server()
    saved = G.request_text
    G.request_text = reply("НАЗВАНИЕ: Драка с волками\nИТОГ: стая отступила, Аня ранена")
    try:
        await srv.handle(w, "Аня", {"command": "/event Драка с волками"})
    finally:
        G.request_text = saved
    check("событие добавлено", len(srv.state["events"]) == 1, srv.state["events"])
    check("название взято у человека, не у модели",
          srv.state["events"][0]["title"] == "Драка с волками", srv.state["events"][0])
    check("итог от модели", "стая отступила" in srv.state["events"][0]["outcome"])
    check("границы раундов из свёрнутых ходов",
          (srv.state["events"][0]["from"], srv.state["events"][0]["to"]) == (1, 6),
          srv.state["events"][0])
    check("дословная история очищена", srv.state["history"] == [], srv.state["history"])
    check("свёрнутое уехало в сейв",
          "стая отступила" in open(os.environ["DND_SAVE"], encoding="utf-8").read())
    check("игрокам объявлено сворачивание",
          any("Свёрнуто 6 раундов" in m["message"] for m in w.of("system")), w.of("system"))

    srv, w = server()
    G.request_text = reply("НАЗВАНИЕ: Ночь в трактире\nИТОГ: староста обещал денег")
    try:
        await srv.handle(w, "Аня", {"command": "/event"})
    finally:
        G.request_text = saved
    check("без названия от человека берётся название модели",
          srv.state["events"][0]["title"] == "Ночь в трактире", srv.state["events"])

    srv, w = server(rounds=0)
    await srv.handle(w, "Аня", {"command": "/event Пустота"})
    check("сворачивать нечего — ошибка, а не запрос к модели",
          any("нечего" in m["message"] for m in w.of("error")), w.of("error"))

    print("\n=== E. отказ модели ничего не портит")
    srv, w = server()
    G.request_text = reply("")
    try:
        await srv.handle(w, "Аня", {"command": "/event Провал"})
    finally:
        G.request_text = saved
    check("шкала пуста после отказа", srv.state["events"] == [], srv.state["events"])
    check("история цела после отказа", len(srv.state["history"]) == 6, len(srv.state["history"]))
    check("флаг сжатия снят", srv.compressing is False)
    check("игроку сказано, что не вышло",
          any("Свернуть не удалось" in m["message"] for m in w.of("error")), w.of("error"))

    srv, w = server()

    def boom(settings, prompt, *rest):
        raise RuntimeError("сеть упала")

    G.request_text = boom
    try:
        await srv.handle(w, "Аня", {"command": "/event Обрыв"})
    finally:
        G.request_text = saved
    check("исключение сети не роняет сервер", len(srv.state["history"]) == 6)
    check("флаг сжатия снят после исключения", srv.compressing is False)

    srv, w = server()
    srv.settings = srv.settings._replace(api_key="")
    await srv.handle(w, "Аня", {"command": "/event Без ключа"})
    check("без ключа сжатие отказывает внятно",
          any("нет ключа" in m["message"] for m in w.of("error")), w.of("error"))
    check("история без ключа цела", len(srv.state["history"]) == 6)

    print("\n=== F. гонка: раунды во время сжатия не теряются")
    srv, w = server()
    started = asyncio.Event()
    release = asyncio.Event()

    def slow(settings, prompt, *rest):
        started.set()
        # request_text вызывается через asyncio.to_thread, поэтому блокирующее ожидание здесь
        # не мешает циклу событий обрабатывать раунды.
        asyncio.run_coroutine_threadsafe(release.wait(), loop).result(5)
        return "НАЗВАНИЕ: Долгое сжатие\nИТОГ: свёрнуто", "тестовая-модель"

    loop = asyncio.get_running_loop()
    G.request_text = slow
    task = asyncio.create_task(srv.handle(w, "Аня", {"command": "/event Долгое"}))
    await asyncio.wait_for(started.wait(), 5)
    srv.state["history"].append(turn(7, public="новый раунд во время сжатия"))
    second = W()
    srv.clients[second] = "Борис"
    await srv.handle(second, "Борис", {"command": "/event Второе"})
    check("второе сворачивание отбито",
          any("уже идёт" in m["message"] for m in second.of("error")), second.of("error"))
    release.set()
    try:
        await asyncio.wait_for(task, 5)
    finally:
        G.request_text = saved
    check("свежий раунд остался дословным",
          [t["round"] for t in srv.state["history"]] == [7], srv.state["history"])
    check("свёрнуто ровно то, что уходило в сжатие",
          (srv.state["events"][0]["from"], srv.state["events"][0]["to"]) == (1, 6),
          srv.state["events"])

    print("\n=== G. текст события не утекает игрокам")
    srv, w = server()
    G.request_text = reply("НАЗВАНИЕ: Тайна Ани\nИТОГ: Только Аня знает, что амулет проклят")
    try:
        await srv.handle(w, "Аня", {"command": "/event Тайна"})
    finally:
        G.request_text = saved
    check("итог события не ушёл в чат", "амулет проклят" not in w.texts(), w.texts()[:200])
    check("название ушло", "Тайна" in w.texts())
    state_view = srv.state_for("Борис")
    check("в состоянии для игрока нет текста событий",
          "амулет" not in json.dumps(state_view, ensure_ascii=False), state_view)
    check("счётчик событий есть", state_view.get("events_count") == 1, state_view.get("events_count"))
    check("поля digest_chars больше нет", "digest_chars" not in state_view, list(state_view))

    w.sent.clear()
    await srv.handle(w, "Аня", {"command": "/events"})
    report = w.of("system")[-1]["message"]
    print("   " + report.replace("\n", "\n   "))
    check("/events показывает название и раунды",
          "Тайна" in report and "Раунды 1-6" in report, report)
    check("/events НЕ показывает итог", "амулет" not in report, report)

    srv2, w2 = server(rounds=0)
    await srv2.handle(w2, "Аня", {"command": "/events"})
    check("пустая шкала описана словами",
          "пока нет" in w2.of("system")[-1]["message"], w2.of("system")[-1])

    print("\n=== H. предохранитель по бюджету")
    srv, w = server(rounds=12, budget=900)
    check("переполнение бюджета видно", len(G.pending_compression(srv.state, srv.settings)) > 0)
    G.request_text = reply("НАЗВАНИЕ: Автосжатие\nИТОГ: свёрнуто по бюджету")
    try:
        await srv.maybe_compress()
    finally:
        G.request_text = saved
    check("предохранитель свернул часть истории",
          len(srv.state["events"]) == 1 and len(srv.state["history"]) < 12,
          (srv.state["events"], len(srv.state["history"])))
    check("название придумала модель, человек не участвовал",
          srv.state["events"][0]["title"] == "Автосжатие", srv.state["events"])

    print("\n=== I. шкала не растёт без предела")
    srv, w = server(rounds=2)
    srv.settings = srv.settings._replace(digest_max_chars=600)
    srv.state["events"] = [{"title": f"№{i}", "outcome": "и" * 300, "from": i, "to": i}
                           for i in range(5)]
    G.request_text = reply("НАЗВАНИЕ: Новое\nИТОГ: " + "н" * 300)
    try:
        await srv.handle(w, "Аня", {"command": "/event Новое"})
    finally:
        G.request_text = saved
    total = sum(len(e["title"]) + len(e["outcome"]) for e in srv.state["events"])
    check("шкала обрезана по бюджету настроек", total <= 600, total)
    check("новое событие на месте", srv.state["events"][-1]["title"] == "Новое",
          srv.state["events"][-1])

    print("\n=== J. /context знает про шкалу")
    report = srv.context_report()
    print("   " + report)
    check("контекст сообщает число событий", "Свёрнуто событий" in report, report)
    check("контекст сообщает бюджет шкалы", "симв шкалы" in report, report)
    check("прежнего слова «Конспект» нет", "Конспект" not in report, report)
    check("/event и /events есть в помощи",
          "/event" in __import__("dnd.server", fromlist=["HELP_TEXT"]).HELP_TEXT
          and "/events" in __import__("dnd.server", fromlist=["HELP_TEXT"]).HELP_TEXT)


asyncio.run(scenario())

print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("этап 7: события как границы сжатия в порядке")
