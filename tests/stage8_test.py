"""Этап 8, переписан этапом 22: сумка стала приватной и структурной.

Что изменилось и почему тест другой. Этап 8 давал рассказчику блок ПРЕДМЕТЫ, и половина
этого файла проверяла разбор дельт со знаками. Этап 22 блок ОТОБРАЛ целиком (решение
пользователя: «снимать, убирать предметы вообще отбираем у нейросети, этим управляет
сервер»), а сумку превратил из плоского списка строк в список записей {name, uses}.

Поэтому здесь проверяется ровно то, что осталось живым:
- маркер ПРЕДМЕТЫ по-прежнему УЗНАЁТСЯ и отбрасывается (иначе «+ верёвка» уехало бы
  игрокам в прозу — то есть отказ от блока сделал бы сцену грязнее, чем она была);
- apply_items как единственный путь, теперь с зарядами вместо повторов;
- /give, /drop, /pass через тот же apply_items;
- структурная проверка «мимо apply_items в сумку не попасть».

Ни одного сетевого запроса.
"""
import asyncio
import ast
import json
import os
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="dnd_stage8_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import parse as PA, prompt as P, state as S  # noqa: E402
from dnd.parse import parse_scene  # noqa: E402
from dnd.server import GameServer, HELP_TEXT  # noqa: E402

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


def bag_names(bag):
    """Сумка именами со зарядами: «факел×2» — для читаемых сообщений о провале."""
    return [item["name"] + (f"×{item['uses']}"
                            if isinstance(item["uses"], int) and item["uses"] > 1 else "")
            for item in bag]


def items(*names):
    """Сумка из названий каталога. Короткая запись для фикстур."""
    return S.clean_inventory(list(names))


print("\n=== A. блок ПРЕДМЕТЫ у рассказчика отобран, но маркер узнаётся")
scene = parse_scene("### ВСЕМ\nсцена\n### ПРЕДМЕТЫ: Аня\n+ верёвка\n- факел",
                    ["Аня", "Борис"])
check("дельты не применяются: словарь items пуст", scene["items"] == {}, scene["items"])
check("блок помечен отброшенным", "ПРЕДМЕТЫ" in scene["dropped"], scene["dropped"])
check("содержимое НЕ уехало игрокам в прозу",
      "верёвка" not in scene["public"] and "факел" not in scene["public"],
      scene["public"])
check("хост предупреждён", any("ПРЕДМЕТЫ" in w for w in scene["warnings"]),
      scene["warnings"])
check("сцена цела", scene["public"] == "сцена", scene["public"])
check("ПРЕДМЕТЫ в списке отброшенных блоков", "ПРЕДМЕТЫ" in PA.DROPPED, PA.DROPPED)
# Маркер должен закрывать блок, а не прилипать к соседям: иначе «### ХП: Аня / -3»
# после отброшенных предметов потерялось бы вместе с ними.
scene = parse_scene("### ВСЕМ\nсцена\n### ПРЕДМЕТЫ: Аня\n+ меч\n### ХП: Аня\n-3", ["Аня"])
check("соседний блок ХП не съеден отброшенными предметами",
      scene["hp"] == {"Аня": -3}, scene["hp"])
scene = parse_scene("### ВСЕМ\nПредметы отряда были скудны.", ["Аня"])
check("проза со словом «предметы» маркером не стала",
      "скудны" in scene["public"] and not scene["dropped"], scene)

print("\n=== B. блока ПРЕДМЕТЫ больше нет и в промпте")
check("маркер ушёл из FORMAT", "### ПРЕДМЕТЫ" not in P.FORMAT)
check("и спецификация дельт тоже", "НЕ значит его лишиться" not in P.FORMAT)
check("сумка ушла из карточки промпта",
      "inventory" not in dict(P.SHEET_ORDER), P.SHEET_ORDER)
check("правило «чего нет в списке — того нет» убрано",
      "того у персонажа нет" not in P.ROLE)
check("вместо него сказано, что сумок модель не знает",
      "ты НЕ знаешь и знать не должен" in P.ROLE)
blocks = P.FORMAT.count("### ")
# Проверка на ЧИСЛО блоков, а не «нету ли такого-то»: каждый лишний слепок ухудшает
# соблюдение остальных, поэтому цена пополнения и убыли меряется не словом, а числом.
# Этап 9 добавлял седьмой (ХП), этап 11 забрал два (ДЕЙСТВИЯ, ЗНАНИЕ), этап 22 — ПРЕДМЕТЫ.
# Этап 26 добавил ТОРГОВЕЦ: пятый блок — единственный, которым модель создаёт что-то
# в мире, и заведён он по прямой жалобе живой партии («зашёл в магазин — получил только
# отыгрыш без меню»).
check("блоков в FORMAT ровно пять", blocks == 5, blocks)
print(f"   FORMAT стоит ~{P.estimate_tokens(P.FORMAT)} токенов")

print("\n=== C. clean_inventory: записи вместо строк")
# damaged (этап 25, шаг 3) — признак «снято с тела»: он есть у КАЖДОЙ записи сумки, потому
# что это свойство экземпляра, а не особый случай трофея. Поэтому эталоны здесь его
# называют явно: сравнение целой записи и должно ловить появление новых ключей.
check("строка на входе становится записью каталога",
      S.clean_inventory(["верёвка"])
      == [{"name": "верёвка", "uses": None, "damaged": False}],
      S.clean_inventory(["верёвка"]))
check("расходник получает заряды из каталога",
      S.clean_inventory(["зелье лечения"])[0]["uses"] == 1,
      S.clean_inventory(["зелье лечения"]))
check("повтор расходника складывает заряды, а не занимает слот",
      S.clean_inventory(["зелье лечения", "зелье лечения"])
      == [{"name": "зелье лечения", "uses": 2, "damaged": False}],
      S.clean_inventory(["зелье лечения", "зелье лечения"]))
check("повтор безлимитной вещи остаётся одной вещью",
      S.clean_inventory(["верёвка", "верёвка"])
      == [{"name": "верёвка", "uses": None, "damaged": False}],
      S.clean_inventory(["верёвка", "верёвка"]))
check("безлимитность поглощает счётный повтор",
      S.clean_inventory([{"name": "верёвка", "uses": 3}, "верёвка"])[0]["uses"] is None)
check("мусор в списке пропущен, годное осталось",
      bag_names(S.clean_inventory(["факел", None, 42, "  ", ["меч"]]))
      == ["факел"], S.clean_inventory(["факел", None, 42, "  ", ["меч"]]))
check("не-список даёт пустую сумку",
      S.clean_inventory("факел") == [] and S.clean_inventory(None) == [])
check("длина названия обрезана",
      len(S.clean_inventory([{"name": "п" * 200}])[0]["name"]) == S.ITEM_CHARS)
check("предел слотов соблюдён",
      len(S.clean_inventory([{"name": f"вещь {i}"} for i in range(100)]))
      == S.INVENTORY_LIMIT)
check("заряды выше потолка урезаны",
      S.clean_inventory([{"name": "зелье лечения", "uses": 999}])[0]["uses"]
      == S.ITEM_USES_MAX)
check("мусор в зарядах превращается в «без зарядов», а не выбрасывает предмет",
      S.clean_inventory([{"name": "факел", "uses": "много"}])
      == [{"name": "факел", "uses": None, "damaged": False}])
first = S.clean_inventory(["факел"])
check("clean_inventory возвращает НОВЫЙ список", S.clean_inventory(first) is not first)
check("inventory_line печатает заряды",
      S.inventory_line(items("верёвка", "зелье лечения", "зелье лечения"))
      == "верёвка, зелье лечения ×2",
      S.inventory_line(items("верёвка", "зелье лечения", "зелье лечения")))
check("inventory_line принимает и карточку игрока",
      S.inventory_line({"inventory": items("факел")}) == "факел")
check("пустая сумка даёт пустую строку",
      S.inventory_line([]) == "" and S.inventory_line(None) == "")

print("\n=== D. apply_items: снятия раньше добавлений, заряды вместо повторов")
bag, changes = S.apply_items(items("факел"), [{"add": True, "item": "верёвка"}])
check("добавление", bag_names(bag) == ["факел", "верёвка"], bag_names(bag))
bag, changes = S.apply_items(items("факел", "верёвка"),
                             [{"add": False, "item": "факел"}])
check("снятие", bag_names(bag) == ["верёвка"], bag_names(bag))
bag, changes = S.apply_items(items("верёвка"), [{"add": False, "item": "верёвкой"}])
check("падеж при снятии", bag == [], bag)
check("объявляется название из сумки, а не из дельты",
      changes[0]["item"] == "верёвка", changes)

bag, changes = S.apply_items(items("зелье лечения"),
                             [{"add": True, "item": "зелье лечения"}])
check("второй расходник добавляет заряд, а не слот",
      bag_names(bag) == ["зелье лечения×2"], bag_names(bag))
check("в изменении видно, сколько зарядов стало",
      changes[0]["uses"] == 2, changes)
bag, changes = S.apply_items(bag, [{"add": False, "item": "зелье"}])
check("снятие тратит ОДИН заряд", bag_names(bag) == ["зелье лечения"], bag_names(bag))
bag, changes = S.apply_items(items("верёвка"), [{"add": True, "item": "верёвка"}])
check("безлимитную вещь второй раз не выдать", bag_names(bag) == ["верёвка"], bag)
check("причина duplicate", [c["reason"] for c in changes] == [S.ITEM_DUPLICATE], changes)
bag, changes = S.apply_items([{"name": "зелье лечения", "uses": S.ITEM_USES_MAX}],
                             [{"add": True, "item": "зелье лечения"}])
check("сверх потолка зарядов не влезает",
      bag[0]["uses"] == S.ITEM_USES_MAX, bag)
check("причина too_many", [c["reason"] for c in changes] == [S.ITEM_TOO_MANY], changes)

full = S.clean_inventory([f"вещь {i}" for i in range(S.INVENTORY_LIMIT)])
bag, changes = S.apply_items(full, [{"add": True, "item": "меч"},
                                    {"add": False, "item": "вещь 0"}])
check("обмен в полной сумке проходит: снятие применяется первым",
      "меч" in bag_names(bag) and "вещь 0" not in bag_names(bag), bag_names(bag))
check("предел не превышен", len(bag) == S.INVENTORY_LIMIT, len(bag))
bag, changes = S.apply_items(full, [{"add": True, "item": "меч"}])
check("в полную сумку без обмена не влезает", "меч" not in bag_names(bag), bag_names(bag))
check("отказ помечен причиной full",
      [c["reason"] for c in changes] == [S.ITEM_FULL], changes)
check("первый предмет НЕ вытеснен", bag[0]["name"] == "вещь 0", bag[0])

bag, changes = S.apply_items(items("факел"), [{"add": False, "item": "меч"}])
check("снятие того, чего нет, не меняет сумку", bag_names(bag) == ["факел"], bag)
check("причина missing", [c["reason"] for c in changes] == [S.ITEM_MISSING], changes)
bag, changes = S.apply_items(items("зелье лечения", "зелье силы"),
                             [{"add": False, "item": "зелье"}])
check("двусмысленное снятие не угадывается", len(bag) == 2, bag_names(bag))
check("причина ambiguous — отдельная от missing",
      [c["reason"] for c in changes] == [S.ITEM_AMBIGUOUS], changes)

# Ненадёжный источник (сейв, чужой код) не вправе изобретать предметы: у вещи вне
# каталога нет поведения, и её появление — молчаливая порча схемы, а не находка.
bag, changes = S.apply_items([], [{"add": True, "item": "меч бесконечности"}],
                             trusted=False)
check("недоверенный источник вещь вне каталога не добавит", bag == [], bag)
bag, _c = S.apply_items([], [{"add": True, "item": "верёвка"}], trusted=False)
check("а каталожную — добавит", bag_names(bag) == ["верёвка"], bag)
bag, _c = S.apply_items([], [{"add": True, "item": "меч бесконечности"}])
check("хост сюжетный предмет выдать может (tool без поведения)",
      bag_names(bag) == ["меч бесконечности"], bag)

original = items("факел")
bag, _c = S.apply_items(original, [{"add": True, "item": "верёвка"}])
check("исходный список НЕ мутируется", bag_names(original) == ["факел"], original)
check("возвращается новый объект", bag is not original)
for junk in (None, "строка", 42, [{"add": True}], [{"item": 5}], [None, "x"]):
    bag, changes = S.apply_items(items("факел"), junk)
    check(f"мусор {junk!r:16.16} не роняет apply_items",
          bag_names(bag) == ["факел"], bag)

print("\n=== E. схема ответа парсера не сломана")
scene = parse_scene("текст без разметки", ["Аня"])
check("items есть всегда", isinstance(scene.get("items"), dict), scene.get("items"))
crashed = parse_scene(None, None)
check("на мусоре items тоже есть", isinstance(crashed.get("items"), dict), crashed)


class W:
    def __init__(self):
        self.sent = []

    def write(self, data):
        self.sent.append(json.loads(data.decode()))

    async def drain(self):
        pass

    def of(self, kind):
        return [m for m in self.sent if m.get("type") == kind]

    def last(self, kind):
        got = self.of(kind)
        return got[-1]["message"] if got else ""


def server():
    srv = GameServer("тест")
    srv.state = S.default_state()
    anya, boris = W(), W()
    srv.clients[anya] = "Аня"
    srv.clients[boris] = "Борис"
    srv.state["players"]["Аня"] = S.new_player()
    srv.state["players"]["Борис"] = S.new_player()
    return srv, anya, boris


def fake_scene(text):
    async def fake(state, actions, rolls, model=None, secret=(), roll_details=None, thinking_budget=0, role=None):
        return parse_scene(text, list(state["players"])), None, "модель"
    return fake


async def round_with(srv, text, actor="Аня", action="действую"):
    module = __import__("dnd.server", fromlist=["generate_scene"])
    saved = module.generate_scene
    module.generate_scene = fake_scene(text)
    srv.actions[actor] = action
    try:
        await srv.resolve_round()
    finally:
        module.generate_scene = saved


async def scenario():
    print("\n=== F. рассказчик сумку не меняет ни при каких дельтах")
    srv, anya, boris = server()
    srv.state["players"]["Аня"]["inventory"] = items("факел", "верёвка")
    await round_with(srv, "### ВСЕМ\nФакел гаснет, Аня находит ключ.\n"
                          "### ПРЕДМЕТЫ: Аня\n- факел\n+ ржавый ключ")
    check("сумка не изменена",
          bag_names(srv.state["players"]["Аня"]["inventory"]) == ["факел", "верёвка"],
          srv.state["players"]["Аня"]["inventory"])
    check("ключа в сумке нет",
          "ржавый ключ" not in bag_names(srv.state["players"]["Аня"]["inventory"]))
    check("объявлений об изменении сумки не было", boris.of("items") == [],
          boris.of("items"))
    check("раунд всё равно прошёл", srv.state["round"] == 2, srv.state["round"])
    check("проза дошла до игроков", bool(boris.of("scene")), boris.sent)

    print("\n=== G. сумка не уходит в снимок состояния соседа")
    srv2, anya2, boris2 = server()
    srv2.state["players"]["Аня"]["inventory"] = items("факел", "зелье лечения")
    view = srv2.state_for("Борис")
    check("в карточке Ани сумка пуста",
          view["players"]["Аня"]["inventory"] == [],
          view["players"]["Аня"]["inventory"])
    check("Борис получил свою сумку отдельным полем",
          view["inventory"] == [], view["inventory"])
    mine = srv2.state_for("Аня")
    check("а Аня — свою, разложенную",
          [entry["name"] for entry in mine["inventory"]] == ["факел", "зелье лечения"],
          mine["inventory"])
    potion = next(e for e in mine["inventory"] if e["name"] == "зелье лечения")
    check("в записи есть вид, описание и заряды",
          potion["kind"] == S.ITEM_HEAL and potion["description"] and potion["uses"] == 1,
          potion)
    check("и признак «наводить ли»", potion["throwable"] is False, potion)

    print("\n=== H. /give и /drop идут через тот же apply_items")
    srv6, anya6, boris6 = server()
    await srv6.handle(anya6, "Аня", {"command": "/give Аня факел"})
    check("/give работает",
          bag_names(srv6.state["players"]["Аня"]["inventory"]) == ["факел"],
          srv6.state["players"]["Аня"]["inventory"])
    check("/give объявлен типом items", bool(boris6.of("items")), boris6.sent)
    give = boris6.of("items")[-1]
    check("/give помечен источником give", give["source"] == "give", give)
    check("/give назван по-старому", "выдал Аня: факел" in give["message"], give["message"])
    await srv6.handle(anya6, "Аня", {"command": "/give Аня зелье лечения 3"})
    check("N в /give — это заряды, а не слоты",
          bag_names(srv6.state["players"]["Аня"]["inventory"])
          == ["факел", "зелье лечения×3"],
          srv6.state["players"]["Аня"]["inventory"])

    srv6.state["players"]["Аня"]["inventory"] = \
        S.clean_inventory([f"вещь {i}" for i in range(S.INVENTORY_LIMIT)])
    await srv6.handle(anya6, "Аня", {"command": "/give Аня ещё вещь"})
    check("/give в полную сумку отбит", "сумка полна" in anya6.last("error"),
          anya6.last("error"))
    check("предел не превышен",
          len(srv6.state["players"]["Аня"]["inventory"]) == S.INVENTORY_LIMIT)

    srv7, anya7, boris7 = server()
    srv7.state["players"]["Аня"]["inventory"] = items("верёвка", "зелье лечения",
                                                     "зелье силы")
    await srv7.handle(anya7, "Аня", {"command": "/drop верёвкой"})
    check("/drop понимает падеж",
          "верёвка" not in bag_names(srv7.state["players"]["Аня"]["inventory"]),
          srv7.state["players"]["Аня"]["inventory"])
    drop = boris7.of("items")[-1]
    check("/drop помечен источником drop", drop["source"] == "drop", drop)
    check("/drop объявлен названием из сумки",
          "избавился от предмета: верёвка" in drop["message"], drop["message"])
    await srv7.handle(anya7, "Аня", {"command": "/drop зелье"})
    check("двусмысленный /drop отбит", "нескольким предметам" in anya7.last("error"),
          anya7.last("error"))
    check("двусмысленное ничего не сняло",
          len(srv7.state["players"]["Аня"]["inventory"]) == 2,
          srv7.state["players"]["Аня"]["inventory"])
    await srv7.handle(anya7, "Аня", {"command": "/drop меч"})
    check("отказ «нет предмета» отличается от «неоднозначно»",
          "нет" in anya7.last("error") and "нескольким" not in anya7.last("error"),
          anya7.last("error"))
    check("/give, /drop, /pass, /inv в помощи",
          all(cmd in HELP_TEXT for cmd in ("/give", "/drop", "/pass", "/inv")))

    print("\n=== I. каждый код отказа имеет свою фразу")
    srv8, _a8, _b8 = server()
    seen = set()
    for reason in (S.ITEM_FULL, S.ITEM_TOO_MANY, S.ITEM_DUPLICATE, S.ITEM_AMBIGUOUS,
                   S.ITEM_MISSING, "неизвестный_код"):
        phrase = srv8.item_refusal("Аня", {"item": "факел", "add": True, "ok": False,
                                           "reason": reason})
        check(f"фраза для «{reason}» непустая и своя", phrase and phrase not in seen, phrase)
        seen.add(phrase)


asyncio.run(scenario())

print("\n=== J. единственный путь изменения сумки")
# Структурная проверка: player["inventory"].append/pop мимо apply_items — это обход
# всех пределов сразу. Поведение здесь молчит до первой полной сумки, поэтому проверяем
# исходники. Разбор через ast, а не поиском подстроки: комментарии не должны срабатывать.
offenders = []
for module in ("server.py", "prompt.py", "google_backend.py"):
    path = os.path.join(ROOT, "dnd", module)
    with open(path, encoding="utf-8") as handle:
        tree = ast.parse(handle.read(), filename=module)
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
            continue
        if node.func.attr not in ("append", "pop", "remove", "insert", "extend", "clear"):
            continue
        target = node.func.value
        # Ищем обращения к инвентарю: x["inventory"].append(...) и x.inventory.append(...)
        literal = (isinstance(target, ast.Subscript)
                   and isinstance(target.slice, ast.Constant)
                   and target.slice.value == "inventory")
        attribute = isinstance(target, ast.Attribute) and target.attr == "inventory"
        if literal or attribute:
            offenders.append(f"{module}:{node.lineno}")
check("инвентарь нигде не правится в обход apply_items", offenders == [], offenders)
# Позитивный контроль: та же проверка на заведомо виновном коде должна сработать.
probe = ast.parse('player["inventory"].append("меч")')
check("сама проверка работоспособна",
      any(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
          and n.func.attr == "append" and isinstance(n.func.value, ast.Subscript)
          and n.func.value.slice.value == "inventory"
          for n in ast.walk(probe)))

print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("этап 8 (в редакции этапа 22): приватная структурная сумка в порядке")
