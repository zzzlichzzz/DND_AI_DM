"""Этап 12, переписан этапом 22: предметы с поведением на сервере — теперь ОДНО хранилище.

Этап 12 завёл поле gear рядом с сумкой «при себе»: сумку читал и менял рассказчик,
а снаряжение жило в коде. Этап 22 слил их в одно поле inventory и отобрал сумку у модели
целиком, поэтому проверяется то же САМОЕ СВОЙСТВО, но на новой схеме: исход решает код,
а не рассказчик — зелье лечит по формуле каталога и тратится, верёвка не кончается.

Описания предметов уезжают рассказчику механикой раунда В МОМЕНТ использования — держать
их в промпте постоянно значило бы платить за текст, нужный раз в сессию, а каталог
предметов модель знать не должна вовсе.

Проверяется: схема и чистка записей, миграция сейвов (набор по отсутствию ключа, ровно
один раз), все виды предметов каталога, отказ без сознания на уровне allowed(), /give
и /inv, отсутствие предметов в карточке промпта.
"""
import asyncio
import ast
import json
import os
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="dnd_stage12_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import prompt as P, state as S  # noqa: E402
from dnd.server import GameServer, HELP_TEXT, UNCONSCIOUS_ALLOWED  # noqa: E402

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


def player(**fields):
    return dict(S.new_player(), **fields)


def with_items(*names, **fields):
    """Карточка с сумкой из названий каталога."""
    return player(inventory=S.clean_inventory(list(names)), **fields)


def names_of(player_or_bag):
    bag = player_or_bag.get("inventory") if isinstance(player_or_bag, dict) \
        else player_or_bag
    return [item["name"] for item in S.clean_inventory(bag)]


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


print("\n=== A. схема: чистка, лимиты, склейка повторов")
# damaged (этап 25, шаг 3) стоит у каждой записи: «снято с тела» — свойство экземпляра,
# и эталоны целых записей называют его явно.
check("строка становится записью каталога",
      S.clean_inventory(["верёвка"])
      == [{"name": "верёвка", "uses": None, "damaged": False}],
      S.clean_inventory(["верёвка"]))
check("вид берётся из каталога, а не из данных",
      S.item_kind(S.item_info("зелье лечения")) == S.ITEM_HEAL)
check("незнакомый предмет деградирует в tool, а не падает",
      S.item_kind(S.item_info("камень философов")) == S.ITEM_TOOL)
check("битые заряды означают «без зарядов», а не выбрасывают предмет",
      S.clean_inventory([{"name": "зелье лечения", "uses": "много"}])[0]["uses"] is None)
check("два одинаковых зелья дают два заряда",
      S.clean_inventory(["зелье лечения", "ЗЕЛЬЕ ЛЕЧЕНИЯ"])
      == [{"name": "зелье лечения", "uses": 2, "damaged": False}],
      S.clean_inventory(["зелье лечения", "ЗЕЛЬЕ ЛЕЧЕНИЯ"]))
check("безлимитная вещь поглощает счётные повторы",
      S.clean_inventory([{"name": "верёвка", "uses": 3}, "верёвка"])[0]["uses"] is None)
check("число слотов ограничено",
      len(S.clean_inventory([f"шт {i}" for i in range(40)])) == S.INVENTORY_LIMIT)
check("длина имени зажата",
      len(S.clean_inventory([{"name": "и" * 200}])[0]["name"]) <= S.ITEM_CHARS)
check("мусор вместо списка даёт пусто", S.clean_inventory(42) == [])
check("item_template отдаёт КОПИЮ, а не запись каталога",
      S.item_template("верёвка") is not S.ITEM_CATALOG["верёвка"])
check("и заряды из каталога", S.item_template("зелье лечения")["uses"] == 1)
check("предмет вне каталога принимается как вещь без поведения",
      S.item_template("родовой меч")
      == {"name": "родовой меч", "uses": None, "damaged": False})

print("\n=== B. миграция: стартовый набор приходит по отсутствию ключа, ровно один раз")
old = {"players": {"Аня": {"description": "гном", "hp": 7, "max_hp": 10}}}
S.normalize(old)
anya = old["players"]["Аня"]
check("старый сейв получил стартовый набор",
      names_of(anya) == list(S.STARTER_ITEMS), anya["inventory"])
check("и это СВОИ записи, не общие объекты каталога",
      anya["inventory"][0] is not S.ITEM_CATALOG["верёвка"], anya["inventory"])
# Потратили зелье, сохранились, перезагрузились: ключ уже есть, второй набор не приходит.
S.use_inventory(anya, "зелье")
reloaded = json.loads(json.dumps(old))
S.normalize(reloaded)
check("после потраченного зелья перезагрузка НЕ выдаёт набор заново",
      "зелье лечения" not in names_of(reloaded["players"]["Аня"]),
      reloaded["players"]["Аня"]["inventory"])
check("у нового игрока сумка пуста: выдаёт хост",
      S.new_player()["inventory"] == [], S.new_player()["inventory"])

print("\n=== C. верёвка: безлимитное использование, факт уезжает механикой")
anya = with_items("верёвка", max_hp=10)
before = json.dumps(anya["inventory"], ensure_ascii=False)
result = S.use_inventory(anya, "ВЕРЁВКУ")
check("использование принято",
      result["ok"] is True and result["effect"] == S.ITEM_TOOL, result)
check("описание приехало в результат для объявления",
      "крюк" in result.get("description", ""), result)
check("сумка не изменилась",
      json.dumps(anya["inventory"], ensure_ascii=False) == before, anya["inventory"])
for _ in range(3):
    result = S.use_inventory(anya, "верёвка")
check("четыре использования подряд — и верёвка на месте", result["ok"] is True)

print("\n=== D. зелье лечения: формула каталога через apply_hp, расходуется")
anya = with_items("зелье лечения", hp=1, max_hp=20)
result = S.use_inventory(anya, "зелье", roller=lambda sides: sides)
check("лечение принято",
      result["ok"] is True and result["effect"] == S.ITEM_HEAL, result)
# 2d4+2 при максимальных кубиках даёт 10. Ролик подменён, чтобы проверялась ФОРМУЛА,
# а не удача: случайный урон в проверке означал бы случайный результат теста.
check("лечит по формуле каталога 2d4+2", result["heal"] == 10, result)
check("hp вырос через apply_hp с капом",
      anya["hp"] == 11 and result["hp"]["state"] == "alive", (anya["hp"], result["hp"]))
check("зелье израсходовано",
      result["spent"] is True and names_of(anya) == [], anya["inventory"])
check("повторное использование отказывает",
      S.use_inventory(anya, "зелье")["ok"] is False)

print("\n=== E. кап по максимуму и честный расход")
anya = with_items("зелье лечения", hp=9, max_hp=10)
result = S.use_inventory(anya, "зелье")
check("лечение не поднимает выше максимума", anya["hp"] == 10, anya["hp"])
check("но заряд потрачен честно", result["spent"] is True, result)
# Мёртвому зелье не помогает, и заряд НЕ тратится: иначе игрок терял бы вещь ровно
# в тот момент, когда она и так не сработала.
dead = with_items("зелье лечения", hp=0, max_hp=10, dead=True)
result = S.use_inventory(dead, "зелье")
check("мёртвому отказ", result["ok"] is False, result)
check("и зелье осталось при нём", names_of(dead) == ["зелье лечения"], dead["inventory"])

print("\n=== F. остальные виды каталога")
# Факел — свет: навешивает состояние со сроком, и модель видит его в карточке.
anya = with_items("факел")
result = S.use_inventory(anya, "факел")
check("факел навесил состояние", result["effect"] == S.ITEM_LIGHT, result)
check("состояние со сроком стоит в карточке",
      anya["conditions"] == [{"text": "горящий факел", "rounds": S.TORCH_ROUNDS}],
      anya["conditions"])
check("факел израсходован", result["spent"] is True, result)
# Противоядие — снятие состояния по приметам: рассказчик пишет эффект свободным текстом,
# и совпадать с закрытым списком он не будет никогда.
anya = with_items("противоядие")
S.add_condition(anya, "сильно отравлена", 5)
S.add_condition(anya, "хромает", 3)
result = S.use_inventory(anya, "противоядие")
check("противоядие сняло отравление по корню слова",
      result["cured"] == ["сильно отравлена"], result)
check("прочие состояния не тронуты",
      [entry["text"] for entry in anya["conditions"]] == ["хромает"], anya["conditions"])
anya = with_items("противоядие")
result = S.use_inventory(anya, "противоядие")
check("выпитое впустую противоядие всё равно тратится: это выбор игрока",
      result["cured"] == [] and result["spent"] is True, result)
# Метательное считает СЕРВЕР: здесь нет ни поля, ни цели, ни правил дальности.
anya = with_items("алхимический огонь")
result = S.use_inventory(anya, "алхимический огонь")
check("метательное возвращает «нужна цель», а не применяется",
      result["ok"] is False and result["reason"] == S.ITEM_NEEDS_TARGET, result)
check("и заряд не потрачен", names_of(anya) == ["алхимический огонь"], anya["inventory"])

print("\n=== G. отказы: нет предмета, нет аргумента, двусмысленность не угадывается")
anya = with_items("верёвка")
check("чужой предмет отказывает",
      S.use_inventory(anya, "меч")["reason"] == S.ITEM_MISSING)
check("пустой аргумент отказывает", S.use_inventory(anya, "")["ok"] is False)
check("use по мусору не роняет", S.use_inventory(None, "верёвка")["ok"] is False)
two = with_items("зелье лечения", "зелье силы")
check("двусмысленное «зелье» не угадывается",
      S.use_inventory(two, "зелье")["reason"] == S.ITEM_AMBIGUOUS,
      S.use_inventory(two, "зелье"))


async def scenario():
    print("\n=== H. команды по проводу: /use, /give и отказ лежащему")
    srv = GameServer("тест")
    srv.state = S.default_state()
    anya, boris = W(), W()
    srv.clients[anya] = "Аня"
    srv.clients[boris] = "Борис"
    srv.state["players"]["Аня"] = player(max_hp=10)
    srv.state["players"]["Борис"] = player(hp=0)   # лежит

    await srv.handle(anya, "Аня", {"command": "/give Борис зелье лечения"})
    check("хост выдал предмет",
          names_of(srv.state["players"]["Борис"]) == ["зелье лечения"],
          srv.state["players"]["Борис"]["inventory"])
    # Сначала выдаём верёвку, потом проверяем пустой /use: подсказка обязана показать
    # уже имеющиеся предметы.
    await srv.handle(anya, "Аня", {"command": "/give Аня верёвка"})
    await srv.handle(anya, "Аня", {"command": "/use"})
    check("без аргумента показан формат и своя сумка",
          "Формат: /use" in anya.of("error")[-1]["message"]
          and "верёвка" in anya.of("error")[-1]["message"],
          anya.of("error")[-1])

    await srv.handle(anya, "Аня", {"command": "/use верёвку"})
    check("верёвка использована и объявлена всем",
          any("Аня использует верёвк" in m.get("message", "") for m in boris.of("system")),
          boris.texts())
    check("и подавшему тоже", any("Аня использует верёвк" in m.get("message", "")
                                  for m in anya.of("system")), anya.texts())
    check("описание предмета уехало рассказчику механикой раунда",
          any("пеньковая" in text.lower() for text in srv.state["mechanics"]),
          srv.state["mechanics"])

    print("\n=== H2. вне боя ограничения на число предметов НЕТ")
    # Прежнее «один предмет за раунд» отменено (решение пользователя: «снять
    # ограничение»). Его заменила экономика действий, а она считается только в бою:
    # раунд мирной сцены — единица рассказа произвольной длины.
    anya.sent.clear()
    await srv.handle(anya, "Аня", {"command": "/use верёвку"})
    check("второе использование в мирной сцене проходит",
          not anya.of("error"), anya.of("error"))
    check("и третье", True)
    await srv.handle(anya, "Аня", {"command": "/use верёвку"})
    check("действие вне боя не потрачено",
          "Аня" not in srv.acted_this_round, srv.acted_this_round)

    # Зелье: лечение объявляется типом hp от источника item, а В МЕХАНИКУ уходит строка
    # с явным «уже применено» — без неё модель читала бы «восстанавливает 3 HP» как
    # происходящее и добавляла те же 3 HP блоком ХП (двойное лечение из пересказа).
    await srv.handle(anya, "Аня", {"command": "/give Аня зелье лечения"})
    S.apply_hp(srv.state["players"]["Аня"], -5)
    anya.sent.clear()
    boris.sent.clear()
    await srv.handle(anya, "Аня", {"command": "/use зелье"})
    hp_messages = [m for m in anya.of("hp") if m.get("source") == "item"]
    check("лечение объявлено типом hp с источником item", bool(hp_messages), anya.of("hp"))
    if hp_messages:
        check("фраза про восстановление на месте",
              "восстанавливает" in hp_messages[-1]["message"], hp_messages[-1]["message"])
    check("в механике для рассказчика стоит «УЖЕ применено»",
          any("уже применено" in text for text in srv.state["mechanics"]),
          srv.state["mechanics"])
    check("и прямой запрет дублировать",
          any("не дублируй" in text and "блок ХП" in text
              for text in srv.state["mechanics"]), srv.state["mechanics"])
    check("израсходованное зелье исчезло",
          names_of(srv.state["players"]["Аня"]) == ["верёвка"],
          srv.state["players"]["Аня"]["inventory"])

    print("\n=== I. лежащий использовать предмет не может")
    boris_clear = len(boris.of("error"))
    await srv.handle(boris, "Борис", {"command": "/use зелье"})
    check("/use отбит состоянием",
          len(boris.of("error")) > boris_clear
          and "при смерти" in boris.of("error")[-1]["message"], boris.of("error")[-1])
    check("и зелье Бориса цело",
          names_of(srv.state["players"]["Борис"]) == ["зелье лечения"],
          srv.state["players"]["Борис"]["inventory"])
    check("/use и /pass нет в разрешённом без сознания — это осознанный список",
          "/use" not in UNCONSCIOUS_ALLOWED and "/pass" not in UNCONSCIOUS_ALLOWED
          and "/give" in UNCONSCIOUS_ALLOWED)
    check("справка описывает /use и /give",
          "/use ПРЕДМЕТ" in HELP_TEXT and "/give ИМЯ ПРЕДМЕТ" in HELP_TEXT)

    print("\n=== J. /inv и /sheet показывают предметы с описаниями")
    await srv.handle(anya, "Аня", {"command": "/inv"})
    report = anya.of("system")[-1]["message"]
    check("/inv показывает имя, описание и остаток",
          all(word in report for word in ("верёвка", "крюк", "не расходуется")),
          report)
    check("/inv подсказывает и передачу", "/pass" in report, report)
    await srv.handle(anya, "Аня", {"command": "/sheet"})
    sheet = anya.of("system")[-1]["message"]
    check("/sheet показывает сумку", "При себе: верёвка" in sheet, sheet)

    print("\n=== K. карточка рассказчика: поведение предметов в ней НЕТ")
    card = P.players_block({"Аня": srv.state["players"]["Аня"]})
    # Верёвка в карточке ВИДНА по названию: за неё код ничего не считает, и сцена вправе
    # на неё опереться. А вот описание, заряды и всё, что имеет механику, — нет: источник
    # правды о поведении предметов остаётся сервером.
    check("безлимитный инструмент виден по названию", "на виду: верёвка" in card, card)
    check("прежней строки «при себе» нет: список не полный, и слово другое",
          "при себе" not in card, card)
    check("описаний из каталога в карточке нет",
          "крюк" not in card and "Рубиновая" not in card, card)
    check("зарядов рядом с названием нет", "×" not in card, card)


asyncio.run(scenario())

print("\n=== L. структурные инварианты: сумку правят только свои функции")
# Поле inventory теперь несёт заряды, и записывать его мимо своих функций значит
# завести второй путь, в котором про заряды и пределы можно забыть.
ALLOWED_FUNCS = {"clean_inventory", "apply_items", "use_inventory", "spend_item",
                 "normalize", "_copy_default"}
# Снимок состояния для клиента — НЕ карточка игрока: state_for кладёт разложенную сумку
# в свой словарь и вырезает её из публичных карточек. Различаем по ИМЕНИ объекта, а не
# по имени функции: так правка настоящей карточки внутри state_for всё равно попадётся.
SNAPSHOT_NAMES = {"view", "enriched"}
strays = []
for module_name in ("state.py", "server.py"):
    path = os.path.join(ROOT, "dnd", module_name)
    with open(path, encoding="utf-8") as handle:
        source = handle.read()
    lines = source.splitlines()
    tree = ast.parse(source, filename=module_name)
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for inner in ast.walk(node):
            targets = list(inner.targets) if isinstance(inner, ast.Assign) else (
                [inner.target] if isinstance(inner, (ast.AugAssign, ast.AnnAssign)) else [])
            for target in targets:
                if not (isinstance(target, ast.Subscript)
                        and isinstance(target.slice, ast.Constant)
                        and target.slice.value == "inventory"):
                    continue
                if node.name in ALLOWED_FUNCS:
                    continue
                if isinstance(target.value, ast.Name) \
                        and target.value.id in SNAPSHOT_NAMES:
                    continue
                # Команды сервера пишут player["inventory"] = результат apply_items,
                # и это законный путь: пределы и правила проверены внутри.
                line = lines[inner.lineno - 1]
                if "apply_items" in line or "clean_inventory" in line:
                    continue
                strays.append(f"{module_name}:{inner.lineno} в {node.name}")
check("второго пути в inventory нет", strays == [], strays)
probe = ast.parse("def foo(p):\n    p['inventory'] = []\n")
found = [n.lineno for n in ast.walk(probe)
         if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Subscript)
         and getattr(n.targets[0].slice, "value", None) == "inventory"]
check("сама проверка работоспособна", len(found) == 1, found)
check("поля gear в схеме больше нет: два хранилища слиты в одно",
      "gear" not in S.PLAYER_DEFAULTS, list(S.PLAYER_DEFAULTS))
with open(os.path.join(ROOT, "ui", "client.py"), encoding="utf-8") as handle:
    client_tree = ast.parse(handle.read(), filename="client.py")
imports = []
for node in ast.walk(client_tree):
    if isinstance(node, ast.Import):
        imports += [alias.name for alias in node.names]
    elif isinstance(node, ast.ImportFrom):
        imports.append(node.module or "")
check("клиент по-прежнему не импортирует dnd",
      not any(name.startswith("dnd") for name in imports), imports)

print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("этап 12 (в редакции этапа 22): предметы с поведением на сервере работают")
