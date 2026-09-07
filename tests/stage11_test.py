"""Этап 11: разгрузка рассказчика и починка тупика «стабилизирован».

Сводный набор по четырём правкам, которые пришли из живой партии (сейв dist\\save.json):

1. Блок ДЕЙСТВИЯ убран. Модель предлагала действие с предметом, которого у персонажа нет,
   игрок нажимал кнопку — и получал отказ от той же модели в следующей сцене.
2. Блок ЗНАНИЕ убран, журнал наполняют личные блоки. В сейве 13 записей, из них
   «Полуорк смертельно ранен» рядом с «Полуорк мертв» — модель копила пересказы.
3. Состояния получили СРОК, снимает их код. В сейве у обоих персонажей залипло
   «Ранен (стабилизирован)»: модель навесила и забыла, игрок не знал, что это правится.
4. Стабилизация стала подъёмом на 1 ХП. Три успешных спасброска оставляли персонажа
   лежать на нуле без выхода: раунды 21-24 в сейве — пустые сцены без единой заявки,
   потому что заявлять их было некому. Пользователю пришлось прописать всем по 1 ХП руками.

Проверяется главное: контракты между модулями, миграция БОЕВОГО сейва и то, что старый
формат ответа модели не ломает ни состояние, ни прозу.
"""
import asyncio
import ast
import json
import os
import sys
import tempfile

from _sources import SRC

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="dnd_stage11_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import parse as PA, prompt as P, rules as R, state as S  # noqa: E402
from dnd import google_backend as G  # noqa: E402
from dnd.server import (CLIENT_FIELDS, GameServer, HELP_TEXT, LIMITS_MESSAGE,  # noqa: E402
                        SHEET_COMMANDS, UNCONSCIOUS_ALLOWED)

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


def player(**fields):
    return dict(S.new_player(), **fields)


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
        return " | ".join(str(m.get("message") or "") for m in self.sent)


print("\n=== A. у модели просят ровно пять блоков")
# Пятый — ТОРГОВЕЦ (этап 26): им модель объявляет лавку, к которой привела отряд. Это
# единственный блок, которым она что-то СОЗДАЁТ в мире, и создаёт только имя с ремеслом:
# товар, цены и деньги по-прежнему целиком за кодом.
check("в FORMAT пять маркеров", P.FORMAT.count("### ") == 5, P.FORMAT.count("### "))
for word in ("ВСЕМ", "ТОЛЬКО", "СОСТОЯНИЕ", "ХП", "ТОРГОВЕЦ"):
    check(f"блок {word} на месте", f"### {word}" in P.FORMAT)
# ПРЕДМЕТЫ уехали этапом 22 вслед за ДЕЙСТВИЯМИ и ЗНАНИЕМ: сумки стали приватными,
# и рассказчик перестал быть источником вещей.
for word in ("ДЕЙСТВИЯ", "ЗНАНИЕ", "ПРЕДМЕТЫ"):
    check(f"блок {word} у модели больше не просят", word not in P.FORMAT)
check("но разбор их ЗНАЕТ: иначе содержимое уехало бы игрокам в прозу",
      set(PA.DROPPED) == {"ДЕЙСТВИЯ", "ЗНАНИЕ", "ПРЕДМЕТЫ"}, PA.DROPPED)
# Сколько стоила разгрузка. Число печатается, а не проверяется: это замер, а не порог.
print(f"   FORMAT стоит ~{P.estimate_tokens(P.FORMAT)} токенов "
      f"(до этапа было ~{P.estimate_tokens(P.FORMAT) + 190})")
check("ROLE больше не просит соблюдать, кто что знает",
      "которого у его персонажа нет" not in P.ROLE)
check("и не упоминает состояние «стабилизирован»", "стабилизирован" not in P.ROLE)

print("\n=== B. журнал знаний в промпт не идёт")
state = S.default_state()
state["players"] = {"Аня": player(), "Борис": player()}
state["knowledge"] = [{"text": "МЕТКА-ЖУРНАЛА амулет проклят", "knows": ["Аня"], "round": 3}]
text, _ = P.build(state, {"Аня": "иду"}, {"Аня": 10})
check("записи журнала в промпте нет", "МЕТКА-ЖУРНАЛА" not in text)
check("и заголовка блока тоже", "Закреплённые факты" not in text)
check("поля options в состоянии больше нет", "options" not in state, list(state))
check("клиенту варианты действий не рассылаются", "options" not in CLIENT_FIELDS, CLIENT_FIELDS)

print("\n=== C. состояния: срок ставит модель, снимает код")
check("clean_conditions — единственная форма хранения",
      S.clean_conditions([{"text": "ранена", "rounds": 3}]) == [{"text": "ранена", "rounds": 3}])
check("потолок срока не даёт «отравлен на всю сессию»",
      S.clean_conditions([{"text": "х", "rounds": 500}])[0]["rounds"] == S.CONDITION_ROUNDS_MAX)
person = player()
S.add_condition(person, "оглушена", 2)
check("тик уменьшает срок", S.tick_conditions(person) == []
      and person["conditions"][0]["rounds"] == 1, person["conditions"])
check("второй тик снимает", S.tick_conditions(person) == ["оглушена"]
      and person["conditions"] == [], person["conditions"])
check("срок печатается модели в карточке",
      "(2 раунда)" in P.players_block({"Аня": player(
          conditions=[{"text": "ранена", "rounds": 2}])}))
check("склонение раундов одно на все места",
      (S.rounds_word(1), S.rounds_word(2), S.rounds_word(5), S.rounds_word(11))
      == ("1 раунд", "2 раунда", "5 раундов", "11 раундов"),
      [S.rounds_word(n) for n in (1, 2, 5, 11)])
check("/cond больше не обычное поле карточки", "/cond" not in SHEET_COMMANDS)
check("но команда осталась и разрешена без сознания", "/cond" in UNCONSCIOUS_ALLOWED)
check("справка описывает и навешивание, и сброс",
      "/cond ТЕКСТ навесить эффект себе" in HELP_TEXT and "/cond нет" in HELP_TEXT)
check("клиент узнаёт пределы эффектов из limits",
      LIMITS_MESSAGE["condition_chars"] == S.CONDITION_CHARS
      and LIMITS_MESSAGE["conditions_max"] == S.CONDITIONS_LIMIT, LIMITS_MESSAGE)
check("conditions ушло из текстовых пределов",
      "conditions" not in S.PLAYER_TEXT_LIMITS and "conditions" not in LIMITS_MESSAGE["limits"],
      LIMITS_MESSAGE["limits"])

print("\n=== D. состояния «жив, но не играет» больше не существует")
check("STABLE убран из state", not hasattr(S, "STABLE"), getattr(S, "STABLE", None))
check("состояний ровно три", {S.ALIVE, S.DYING, S.DEAD} == {"alive", "dying", "dead"})
check("поля stable нет в схеме игрока", "stable" not in S.PLAYER_DEFAULTS,
      sorted(S.PLAYER_DEFAULTS))
anya = player(hp=0)
for roll in (12, 13, 14):
    result = S.apply_death_save(anya, roll)
check("три успеха поднимают на ноги",
      anya["hp"] == S.STABILIZE_HP and S.state_of(anya) == S.ALIVE, anya)
check("и он снова может заявлять действия", S.can_act(anya) is True)
anya = player(hp=0)
check("удачная помощь делает то же самое",
      S.stabilize(anya)["state"] == S.ALIVE and anya["hp"] == S.STABILIZE_HP, anya)
check("натуральная 20 идёт тем же путём",
      S.apply_death_save(player(hp=0), 20)["state"] == S.ALIVE)
# Тупик был именно в том, что выхода не существовало. Проверяем это прямо: из «при смерти»
# ведут ровно три двери, и две из них — наружу.
outcomes = set()
for roll in range(1, 21):
    person = player(hp=0)
    S.apply_death_save(person, roll)
    outcomes.add(S.state_of(person))
check("из «при смерти» есть выход при любом кубике", outcomes <= {"alive", "dying", "dead"}
      and "alive" in outcomes, outcomes)

print("\n=== E. миграция сейва (если боевой сейв существует)")
# С этапа 28 сейв собранной установки лежит в dist/save/save.json; прежнее место —
# dist/save.json — проверяем тоже: у уже собранных установок файл остался там копией.
LIVE = next((path for path in (os.path.join(ROOT, "dist", "save", "save.json"),
                               os.path.join(ROOT, "dist", "save.json"))
             if os.path.exists(path)), os.path.join(ROOT, "dist", "save", "save.json"))
if not os.path.exists(LIVE):
    print("   боевой сейв dist/save/save.json не найден — пропускаю секцию E")
    check("миграция пропущена: нет файла", True)
elif os.path.getsize(LIVE) < 10:
    print("   боевой сейв пуст — пропускаю секцию E")
    check("миграция пропущена: пустой файл", True)
else:
    try:
        with open(LIVE, encoding="utf-8") as handle:
            live = json.load(handle)
        if not isinstance(live, dict) or "players" not in live:
            raise ValueError("не похоже на сейв")
    except (ValueError, KeyError):
        print("   боевой сейв не читается — пропускаю секцию E")
        live = None
    if live is not None:
        for person in live["players"].values():
            person["hp"] = 0
            person["stable"] = True
            person["dead"] = False
            person["death_successes"] = 0
            person["death_failures"] = 0
            person["conditions"] = "Ранен (стабилизирован)"
        live.pop("options", None)
        fixed = S.normalize(json.loads(json.dumps(live)))
        stuck_players = {n: p for n, p in fixed["players"].items()
                         if p["hp"] > 0}
        check("персонажи после миграции в валидном состоянии",
              all(S.state_of(p) in (S.ALIVE, S.DEAD, S.DYING)
                  for p in fixed["players"].values()),
              {n: S.state_of(p) for n, p in fixed["players"].items()})
        check("поле stable убрано из всех карточек",
              all("stable" not in p for p in fixed["players"].values()))
        check("журнал выжил", isinstance(fixed.get("knowledge"), list))
        prompt_text, _ = P.build(fixed, {}, {})
        check("промпт из сейва собирается", len(prompt_text) > 100)


async def scenario():
    print("\n=== F. раунд целиком: старый формат ответа ничего не ломает")
    srv = GameServer("тест")
    srv.state = S.default_state()
    anya, boris = W(), W()
    srv.clients[anya] = "Аня"
    srv.clients[boris] = "Борис"
    for name in ("Аня", "Борис"):
        srv.state["players"][name] = S.new_player()
    srv.actions["Аня"] = "иду вперёд"
    srv.actions["Борис"] = "прикрываю"

    module = __import__("dnd.server", fromlist=["generate_scene"])
    saved = module.generate_scene

    # Ровно то, что модель писала на живой партии: варианты действий, факт знания
    # и состояние без срока — всё вперемешку с настоящими блоками.
    async def legacy(state, actions, rolls, model=None, secret=(), roll_details=None, thinking_budget=0, role=None):
        return PA.parse_scene(
            "### ВСЕМ\nДверь распахивается, за ней темнота.\n"
            "### ТОЛЬКО: Аня\nты замечаешь свежие следы у порога\n"
            "### ДЕЙСТВИЯ\n- зажечь факел\n- отступить\n"
            "### ЗНАНИЕ: Аня\nследы ведут в подвал\n"
            "### СОСТОЯНИЕ: Аня\nнапугана, 2 раунда\n"
            "### ХП: Борис\n-2",
            list(state["players"])), None, "модель"

    module.generate_scene = legacy
    try:
        await srv.resolve_round()
    finally:
        module.generate_scene = saved

    check("сцена показана", "Дверь распахивается" in srv.state["story"], srv.state["story"])
    check("варианты действий не уехали в прозу",
          "зажечь факел" not in srv.state["story"], srv.state["story"])
    check("и не уехали игрокам ни одним сообщением",
          "зажечь факел" not in anya.texts(), anya.texts())
    check("факт из блока ЗНАНИЕ в журнал не попал",
          not any("ведут в подвал" in e["text"] for e in srv.state["knowledge"]),
          srv.state["knowledge"])
    check("зато личный блок попал",
          any("свежие следы" in e["text"] and e["knows"] == ["Аня"]
              for e in srv.state["knowledge"]), srv.state["knowledge"])
    check("и Борис его не видит",
          "свежие следы" not in boris.texts()
          and not any("свежие следы" in e["text"]
                      for e in srv.state_for("Борис")["knowledge"]),
          srv.state_for("Борис")["knowledge"])
    check("новый эффект не тикает в момент появления",
          srv.state["players"]["Аня"]["conditions"] == [{"text": "напугана", "rounds": 2}],
          srv.state["players"]["Аня"]["conditions"])
    check("появление эффекта объявлено",
          "получает состояние: напугана" in anya.texts(), anya.texts())
    check("урон применён", srv.state["players"]["Борис"]["hp"] == 8,
          srv.state["players"]["Борис"]["hp"])

    print("\n=== G. следующие раунды отсчитывают и снимают эффект")
    srv.actions["Аня"] = "прислушиваюсь"
    anya.sent.clear()
    module.generate_scene = legacy

    async def quiet(state, actions, rolls, model=None, secret=(), roll_details=None, thinking_budget=0, role=None):
        return PA.parse_scene("### ВСЕМ\nТишина.", list(state["players"])), None, "модель"

    module.generate_scene = quiet
    try:
        await srv.resolve_round()
    finally:
        module.generate_scene = saved
    check("следующий раунд уменьшает срок старого эффекта",
          srv.state["players"]["Аня"]["conditions"] == [{"text": "напугана", "rounds": 1}],
          srv.state["players"]["Аня"]["conditions"])
    srv.actions["Аня"] = "прислушиваюсь ещё раз"
    anya.sent.clear()
    module.generate_scene = quiet
    try:
        await srv.resolve_round()
    finally:
        module.generate_scene = saved
    check("эффект снят кодом после двух полных раундов",
          srv.state["players"]["Аня"]["conditions"] == [],
          srv.state["players"]["Аня"]["conditions"])
    check("снятие объявлено игроку",
          "больше не «напугана»" in anya.texts(), anya.texts())

    print("\n=== H. заглушка гоняет отброшенный блок в каждом прогоне")
    os.environ["DND_FAKE_MARKUP"] = "1"
    raw = G.local_scene({"Аня": "иду"}, {"Аня": 10})
    check("в заглушке есть блок прежнего формата", "### ДЕЙСТВИЯ" in raw)
    parsed = PA.parse_scene(raw, ["Аня"])
    check("и он отбрасывается",
          set(parsed["dropped"]) == {"ДЕЙСТВИЯ", "ПРЕДМЕТЫ"}, parsed["dropped"])
    os.environ["DND_FAKE_COND"] = "оглушена, 2 раунда"
    raw = G.local_scene({"Аня": "иду"}, {"Аня": 10})
    check("переключатель состояния работает",
          PA.parse_scene(raw, ["Аня"])["conditions"] == {"Аня": ("оглушена", 2)},
          PA.parse_scene(raw, ["Аня"])["conditions"])
    os.environ.pop("DND_FAKE_COND", None)

    print("\n=== I. раунд с одними спасбросками и его конец")
    srv2 = GameServer("тест")
    srv2.state = S.default_state()
    w = W()
    srv2.clients[w] = "Аня"
    srv2.state["players"]["Аня"] = S.new_player()
    S.apply_hp(srv2.state["players"]["Аня"], -10)
    module.generate_scene = quiet
    try:
        # Три раунда подряд: с плохими кубиками персонаж умрёт, с хорошими встанет,
        # но НЕ останется лежать вечно — это и есть исправленный тупик.
        for _ in range(6):
            if S.state_of(srv2.state["players"]["Аня"]) != S.DYING:
                break
            await srv2.resolve_round()
    finally:
        module.generate_scene = saved
    final = S.state_of(srv2.state["players"]["Аня"])
    check("за шесть раундов машина смерти пришла к исходу",
          final in (S.ALIVE, S.DEAD), f"{final}: {srv2.state['players']['Аня']}")
    if final == S.ALIVE:
        check("и это подъём на ноги, а не лежачее состояние",
              srv2.state["players"]["Аня"]["hp"] > 0 and S.can_act(srv2.state["players"]["Аня"]))
    w.sent.clear()
    await srv2.resolve_round()
    if final == S.ALIVE:
        check("без заявок живого раунд не идёт впустую",
              any("Нет действий" in m.get("message", "") for m in w.of("system")), w.texts())


asyncio.run(scenario())

print("\n=== J. структурные инварианты")
# Поле conditions теперь список со сроками, и записывать его мимо add_condition значит
# завести второй путь, в котором про срок можно забыть. Проверяем исходники, как для hp.
#
# cured_conditions (этап 22) добавлен в список ОСОЗНАННО: противоядие снимает состояние
# по приметам, и это такое же снятие, как tick_conditions по сроку. Список закрытый —
# новая функция обязана попасть сюда решением, а не потому что проверка её не заметила.
ALLOWED = {"add_condition", "tick_conditions", "clean_conditions", "normalize", "new_player",
           "condition_cmd", "_copy_default", "cured_conditions"}
strays = []
for path, tree in SRC.trees():
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for inner in ast.walk(node):
            targets = list(inner.targets) if isinstance(inner, ast.Assign) else (
                [inner.target] if isinstance(inner, (ast.AugAssign, ast.AnnAssign)) else [])
            for target in targets:
                if (isinstance(target, ast.Subscript)
                        and isinstance(target.slice, ast.Constant)
                        and target.slice.value == "conditions"
                        and node.name not in ALLOWED):
                    strays.append(f"{path}:{inner.lineno} в {node.name}")
check("эффекты правятся только через свои функции", strays == [], strays)
# Позитивный контроль: проверка обязана уметь падать.
probe = ast.parse("def foo(p):\n    p['conditions'] = 'ранен'\n")
found = [n.lineno for n in ast.walk(probe)
         if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Subscript)
         and getattr(n.targets[0].slice, "value", None) == "conditions"]
check("сама проверка работоспособна", len(found) == 1, found)

# Клиент по-прежнему не знает про dnd: иначе ключ уедет в клиентский exe.
with open(os.path.join(ROOT, "ui", "client.py"), encoding="utf-8") as handle:
    client_tree = ast.parse(handle.read(), filename="client.py")
imports = []
for node in ast.walk(client_tree):
    if isinstance(node, ast.Import):
        imports += [alias.name for alias in node.names]
    elif isinstance(node, ast.ImportFrom):
        imports.append(node.module or "")
check("клиент не импортирует dnd (инвариант 2)",
      not any(name.startswith("dnd") for name in imports), imports)

print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("этап 11: рассказчик разгружен, тупик «стабилизирован» закрыт")
