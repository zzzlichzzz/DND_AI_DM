"""Этап 8: автоматический инвентарь. Маркер ПРЕДМЕТЫ, дельты, валидация, объявление.

Ни одного сетевого запроса: разбор и применение проверяются на дословных текстах.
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


def deltas(text):
    """Дельты из блока ПРЕДМЕТЫ для Ани."""
    scene = parse_scene(f"### ВСЕМ\nсцена\n### ПРЕДМЕТЫ: Аня\n{text}", ["Аня", "Борис"])
    return scene["items"].get("Аня", []), scene["warnings"]


def names(entries):
    return [(("+" if e["add"] else "-") + e["item"]) for e in entries]


print("\n=== A. разбор дельт: знак обязателен")
got, _w = deltas("+ верёвка\n- факел")
check("плюс и минус", names(got) == ["+верёвка", "-факел"], names(got))
got, _w = deltas("+верёвка\n-факел")
check("без пробела после знака", names(got) == ["+верёвка", "-факел"], names(got))
for dash in ("−", "–", "—"):
    got, _w = deltas(f"{dash} факел")
    check(f"минус в начертании «{dash}»", names(got) == ["-факел"], names(got))
got, _w = deltas("* верёвка\n• факел")
check("маркер списка без знака НЕ дельта", got == [], names(got))

# Главное решение этапа: строка без знака отбрасывается. Модель охотно перечисляет всю
# сумку целиком, и если считать такие строки добавлениями, инвентарь удваивался бы каждый
# раунд. Проверяем ровно этот случай.
got, warns = deltas("факел\nверёвка\nзелье лечения")
check("перечисленная сумка НЕ становится добавлениями", got == [], names(got))
check("хост предупреждён про блок без знаков",
      any("нет ни одной дельты" in w for w in warns), warns)

got, _w = deltas("+ верёвка\nфакел\n- зелье")
check("годные дельты из смешанного блока берутся",
      names(got) == ["+верёвка", "-зелье"], names(got))
got, warns = deltas("нет")
check("«нет» — не предмет", got == [], names(got))
got, _w = deltas("- нет")
check("«- нет» не снимает предмет «нет»", got == [], names(got))
got, _w = deltas("+ ")
check("знак без названия игнорируется", got == [], names(got))
got, _w = deltas("+ ФАКЕЛ")
check("регистр названия сохраняется как пришёл", names(got) == ["+ФАКЕЛ"], names(got))

print("\n=== B. количество разбирается, а хранится повторами")
for text in ("+ факел x2", "+ факел х2", "+ факел *2", "+ факел (2)", "+ 2 факела",
             "+ факел 2 шт", "+ факел x 2"):
    got, _w = deltas(text)
    check(f"«{text}» даёт две записи", len(got) == 2 and all(e["add"] for e in got),
          names(got))
got, _w = deltas("+ факел x2")
check("две записи одинаковы", got[0]["item"] == got[1]["item"], names(got))
got, _w = deltas("+ зелье 3")
check("число в хвосте без x тоже считается", len(got) == 3, names(got))
# Название магического предмета важнее подсчёта: распад «меча +2» на два «меча +» был бы
# хуже любого промаха в количестве, поэтому знак перед числом количеством не считается.
got, _w = deltas("+ меч +2")
check("«меч +2» не превращается в два меча", len(got) == 1, names(got))
check("и название магического предмета не обрезано",
      got and got[0]["item"] == "меч +2", names(got))
got, _w = deltas("+ щит -1")
check("«щит -1» тоже цел", len(got) == 1 and got[0]["item"] == "щит -1", names(got))
got, _w = deltas("+ факел x999")
check("абсурдное количество урезано", len(got) <= PA.ITEMS_MAX, len(got))
got, _w = deltas("\n".join(f"+ вещь {i}" for i in range(50)))
check("штучный предел блока соблюдён", len(got) == PA.ITEMS_MAX, len(got))

print("\n=== C. адресация блока")
scene = parse_scene("### ВСЕМ\nсцена\n### ПРЕДМЕТЫ: Аня\n+ верёвка\n"
                    "### ПРЕДМЕТЫ: Борис\n- топор", ["Аня", "Борис"])
check("двум адресатам — разные дельты",
      names(scene["items"]["Аня"]) == ["+верёвка"]
      and names(scene["items"]["Борис"]) == ["-топор"], scene["items"])
scene = parse_scene("### ВСЕМ\nсцена\n### ПРЕДМЕТЫ: Аня и Борис\n+ факел", ["Аня", "Борис"])
check("список адресатов получает одну и ту же дельту",
      names(scene["items"]["Аня"]) == ["+факел"]
      and names(scene["items"]["Борис"]) == ["+факел"], scene["items"])
scene = parse_scene("### ВСЕМ\nсцена\n### ПРЕДМЕТЫ: Анна\n+ факел", ["Аня", "Борис"])
check("опечатка в имени опознана", names(scene["items"].get("Аня", [])) == ["+факел"],
      scene["items"])
scene = parse_scene("### ВСЕМ\nсцена\n### ПРЕДМЕТЫ: Мурзилка\n+ факел", ["Аня", "Борис"])
check("неизвестный адресат — ничего не применяем", scene["items"] == {}, scene["items"])
check("и предупреждаем хоста",
      any("предметы для неизвестного имени" in w for w in scene["warnings"]),
      scene["warnings"])
scene = parse_scene("### ВСЕМ\nсцена\n### ПРЕДМЕТЫ\n+ факел", ["Аня"])
check("блок без имени не применяется никому", scene["items"] == {}, scene["items"])
scene = parse_scene("### ВСЕМ\nсцена\n### ПРЕДМЕТЫ: Аня\n+ верёвка\n"
                    "### ПРЕДМЕТЫ: Аня\n- факел", ["Аня"])
check("повторный маркер дописывает, а не затирает",
      names(scene["items"]["Аня"]) == ["+верёвка", "-факел"], scene["items"])

print("\n=== D. маркер не съедает прозу")
for line in ("Предметы отряда были скудны.", "предметы валялись на полу",
             "Все предметы, что были у Ани, пропали."):
    scene = parse_scene(f"### ВСЕМ\n{line}\n+ факел", ["Аня"])
    check(f"проза «{line[:28]}...» не стала маркером",
          scene["items"] == {} and line in scene["public"], scene["items"])
scene = parse_scene("### ВСЕМ\nсцена\n**### ПРЕДМЕТЫ: Аня**\n+ факел", ["Аня"])
check("маркер в звёздочках работает", names(scene["items"].get("Аня", [])) == ["+факел"],
      scene["items"])
scene = parse_scene("предметы: Аня\n+ факел", ["Аня"])
check("голое слово строчными не маркер", scene["items"] == {}, scene["items"])
scene = parse_scene("### ПРЕДМЕТЫ: Аня\n+ факел", ["Аня"])
check("ответ из одного блока предметов разбирается",
      scene["public"] == "" and names(scene["items"].get("Аня", [])) == ["+факел"], scene)

print("\n=== E. схема ответа парсера не сломана")
scene = parse_scene("текст без разметки", ["Аня"])
check("items есть всегда", isinstance(scene.get("items"), dict), scene.get("items"))
check("items пуст, когда блока нет", scene["items"] == {}, scene["items"])
crashed = parse_scene(None, None)
check("на мусоре items тоже есть", isinstance(crashed.get("items"), dict), crashed)

print("\n=== F. apply_items: снятия раньше добавлений")
bag, changes = S.apply_items(["факел"], [{"add": True, "item": "верёвка"}])
check("добавление", bag == ["факел", "верёвка"], bag)
bag, changes = S.apply_items(["факел", "верёвка"], [{"add": False, "item": "факел"}])
check("снятие", bag == ["верёвка"], bag)
bag, changes = S.apply_items(["факел"], [{"add": False, "item": "факелы"}])
check("падеж при снятии", bag == [], bag)
check("объявляется название из сумки, а не из дельты",
      changes[0]["item"] == "факел", changes)

full = [f"вещь {i}" for i in range(S.INVENTORY_LIMIT)]
bag, changes = S.apply_items(full, [{"add": True, "item": "меч"},
                                    {"add": False, "item": "вещь 0"}])
check("обмен в полной сумке проходит: снятие применяется первым",
      "меч" in bag and "вещь 0" not in bag, bag)
check("предел не превышен", len(bag) == S.INVENTORY_LIMIT, len(bag))
bag, changes = S.apply_items(full, [{"add": True, "item": "меч"}])
check("в полную сумку без обмена не влезает", "меч" not in bag, bag)
check("отказ помечен причиной full",
      [c["reason"] for c in changes] == [S.ITEM_FULL], changes)
check("первый предмет НЕ вытеснен", bag[0] == "вещь 0", bag[0])

bag, changes = S.apply_items(["факел"], [{"add": False, "item": "меч"}])
check("снятие того, чего нет, не меняет сумку", bag == ["факел"], bag)
check("причина missing", [c["reason"] for c in changes] == [S.ITEM_MISSING], changes)
bag, changes = S.apply_items(["зелье лечения", "зелье силы"],
                             [{"add": False, "item": "зелье"}])
check("двусмысленное снятие не угадывается", len(bag) == 2, bag)
check("причина ambiguous — отдельная от missing",
      [c["reason"] for c in changes] == [S.ITEM_AMBIGUOUS], changes)

# Замерено на живой модели за шесть раундов: она дважды переписала предмет, которым
# персонаж просто ВОСПОЛЬЗОВАЛСЯ. Сначала ложным минусом («смотал верёвку» → «- верёвка»),
# а после правки промпта — ложным плюсом («укладывает верёвку в сумку» → «+ верёвка»).
# Формулировку правил дважды, и она только меняла форму ошибки. Дальше решает код:
# из ненадёжного источника предмет, который уже есть, не добавляется.
bag, changes = S.apply_items(["верёвка", "отмычки"], [{"add": True, "item": "верёвка"}],
                             trusted=False)
check("рассказчик не может выдать то, что уже есть", bag == ["верёвка", "отмычки"], bag)
check("причина duplicate", [c["reason"] for c in changes] == [S.ITEM_DUPLICATE], changes)
bag, _c = S.apply_items(["верёвка"], [{"add": True, "item": "верёвки"}], trusted=False)
check("повтор ловится по основе, а не по точному написанию", bag == ["верёвка"], bag)
bag, _c = S.apply_items(["верёвка"], [{"add": True, "item": "факел"}], trusted=False)
check("новый предмет рассказчик выдать может", bag == ["верёвка", "факел"], bag)
# Цена решения: законную находку второго экземпляра рассказчик выдать не сможет, это
# делает хост через /give. Промах осознанный и односторонний — проверяем, что /give умеет.
bag, changes = S.apply_items(["факел"], [{"add": True, "item": "факел"}], trusted=True)
check("хост второй экземпляр выдать может", bag == ["факел", "факел"], bag)
check("по умолчанию источник доверенный",
      S.apply_items(["факел"], [{"add": True, "item": "факел"}])[0] == ["факел", "факел"])
# Обмен «отдал и получил обратно» в одном раунде: снятие идёт первым, поэтому повтор
# не срабатывает и предмет остаётся. Иначе честная передача туда-обратно теряла бы вещь.
bag, changes = S.apply_items(["факел"], [{"add": True, "item": "факел"},
                                         {"add": False, "item": "факел"}], trusted=False)
check("снять и выдать тот же предмет за раунд не теряет его", bag == ["факел"], bag)

# Предел на число одинаковых остаётся для доверенного источника: пять верёвок от /give —
# это опечатка или спам, а не находка.
bag, changes = S.apply_items([], [{"add": True, "item": "верёвка"}] * 8)
check("повторные выдачи от хоста упираются в предел",
      len(bag) == S.ITEM_SAME_MAX, bag)
check("лишние помечены too_many",
      all(c["reason"] == S.ITEM_TOO_MANY for c in changes if not c["ok"]), changes)
bag, changes = S.apply_items(["верёвка"] * S.ITEM_SAME_MAX,
                             [{"add": True, "item": "верёвки"}])
check("предел считается по основе, а не по точному названию",
      len(bag) == S.ITEM_SAME_MAX, bag)

bag, changes = S.apply_items(["факел", "факел"], [{"add": False, "item": "факел"}])
check("из двух снимается один", bag == ["факел"], bag)
bag, _c = S.apply_items(["факел"], [{"add": True, "item": "п" * 200}])
check("длинное название обрезано", len(bag[-1]) == S.ITEM_CHARS, len(bag[-1]))
bag, _c = S.apply_items(["факел"], [{"add": True, "item": "   "}])
check("пустое название игнорируется", bag == ["факел"], bag)

original = ["факел"]
bag, _c = S.apply_items(original, [{"add": True, "item": "меч"}])
check("исходный список НЕ мутируется", original == ["факел"], original)
check("возвращается новый объект", bag is not original)
for junk in (None, "строка", 42, [{"add": True}], [{"item": 5}], [None, "x"]):
    bag, changes = S.apply_items(["факел"], junk)
    check(f"мусор {junk!r:16.16} не роняет apply_items", bag == ["факел"], bag)

print("\n=== G. ROLE и FORMAT")
check("блок ПРЕДМЕТЫ появился в FORMAT", "### ПРЕДМЕТЫ" in P.FORMAT)
check("сказано, что перечислять сумку нельзя", "Всю сумку НЕ перечисляй" in P.FORMAT)
check("сказано, что строки без знака игнорируются", "без знака игнорируются" in P.FORMAT)
check("расходники упомянуты", "Расходники" in P.FORMAT)
# Правка после живого замера: модель списывала предмет, которым просто воспользовались.
check("сказано, что использовать — не значит лишиться",
      "НЕ значит его лишиться" in P.FORMAT)
check("есть указание не писать минус при сомнении",
      "Если сомневаешься" in P.FORMAT)
# Правило «сам список не меняй» противоречило бы новому блоку. Прямое противоречие внутри
# промпта — худший вид инструкции: модель выбирает, какую половину слушать.
check("устаревший запрет менять список убран", "Сам список не меняй" not in P.ROLE)
check("правило про предмет из воздуха на месте", "НЕ выдавай ему этот предмет" in P.ROLE)
check("правило «чего нет — того нет» на месте", "того у персонажа нет" in P.ROLE)
blocks = P.FORMAT.count("### ")
# Проверка на ЧИСЛО блоков, а не на «есть ли ПРЕДМЕТЫ»: смысл её в том, что каждый новый
# вид блока слегка ухудшает соблюдение всех остальных, поэтому блоки добавляются по одному
# с замером. Этап 9 добавил седьмой — ХП, а этап 11 убрал два: ДЕЙСТВИЯ ломали игру
# предметами, ЗНАНИЕ собирало пересказы. Число правится сознательно вместе с этапом,
# иначе проверка молча перестала бы что-либо охранять.
check("блоков в FORMAT ровно пять (семь минус ДЕЙСТВИЯ и ЗНАНИЕ)", blocks == 5, blocks)
check("блок предметов среди них", "### ПРЕДМЕТЫ: Имя" in P.FORMAT)
check("убранных блоков в FORMAT нет",
      "ДЕЙСТВИЯ" not in P.FORMAT and "ЗНАНИЕ" not in P.FORMAT)
print(f"   FORMAT стоит ~{P.estimate_tokens(P.FORMAT)} токенов")

print("\n=== H. дословные ответы живой модели")
# Побочная находка замера этапа 8: в блоке ЗНАНИЕ модель написала «Медальон вибрирует при
# касании: Аня.» — с точкой после имени. Блок ЗНАНИЕ с этапа 11 не запрашивается, и срез
# дублированного имени вместе с ним уехал; теперь проверяем главное — что такой блок
# отбрасывается целиком и его текст не оказывается ни в прозе, ни в личном блоке.
scene = parse_scene("### ВСЕМ\nсцена\n### ЗНАНИЕ: Аня\nМедальон вибрирует при касании: Аня.",
                    ["Аня"])
check("блок ЗНАНИЕ отброшен целиком",
      scene["dropped"] == ["ЗНАНИЕ"] and "Медальон" not in scene["public"]
      and scene["private"] == {}, scene)

# Снято с gemini-3.1-flash-lite. Инвентарь Ани: факел, верёвка, отмычки.
LIVE_GOOD = """### ВСЕМ
Аня подносит факел к решётке, и пламя выхватывает из темноты ржавый замок. Отмычки входят
неохотно, но замок поддаётся. Факел, догорев, шипит и гаснет в луже.

### ДЕЙСТВИЯ
- спуститься в колодец на верёвке
- обыскать сторожку

### ПРЕДМЕТЫ: Аня
- факел
+ ржавый ключ"""
scene = parse_scene(LIVE_GOOD, ["Аня", "Борис"])
check("живой ответ разобран", names(scene["items"]["Аня"]) == ["-факел", "+ржавый ключ"],
      scene["items"])
bag, changes = S.apply_items(["факел", "верёвка", "отмычки"], scene["items"]["Аня"])
check("сумка после живого ответа верна", bag == ["верёвка", "отмычки", "ржавый ключ"], bag)
check("отказов не было", all(c["ok"] for c in changes), changes)
check("блок ДЕЙСТВИЯ из того же ответа отброшен и не тронул предметы",
      scene["dropped"] == ["ДЕЙСТВИЯ"] and "верёвке" not in scene["public"],
      (scene["dropped"], scene["public"]))

# Тот же прогон, где модель перечислила сумку целиком вместо дельт. Это ровно то, из-за
# чего знак сделан обязательным: без него сумка Ани удвоилась бы.
LIVE_DUMP = """### ВСЕМ
Аня открывает замок.

### ПРЕДМЕТЫ: Аня
факел
верёвка
отмычки
ржавый ключ"""
scene = parse_scene(LIVE_DUMP, ["Аня"])
check("сумка целиком не применяется", scene["items"] == {}, scene["items"])
bag, _c = S.apply_items(["факел", "верёвка", "отмычки"], scene["items"].get("Аня", []))
check("инвентарь не удвоился", bag == ["факел", "верёвка", "отмычки"], bag)
naive = [line for line in LIVE_DUMP.splitlines() if line.strip() in ("факел", "верёвка")]
check("проверка способна упасть: строки без знака в тексте действительно есть", bool(naive))

# Модель снимает предмет, которого нет: проверено на дословной сцене с пустой сумкой.
LIVE_PHANTOM = """### ВСЕМ
Аня шарит по поясу, но факела там нет.

### ПРЕДМЕТЫ: Аня
- факел"""
scene = parse_scene(LIVE_PHANTOM, ["Аня"])
bag, changes = S.apply_items(["верёвка"], scene["items"]["Аня"])
check("снятие фантома не портит сумку", bag == ["верёвка"], bag)
check("фантом помечен отказом", [c["reason"] for c in changes] == [S.ITEM_MISSING], changes)

# Живой обмен предметом между персонажами: минус у одного, плюс у другого в одном ответе.
LIVE_TRADE = """### ВСЕМ
Борис протягивает Ане один из своих факелов.

### ПРЕДМЕТЫ: Аня
+ факел

### ПРЕДМЕТЫ: Борис
- факел"""
scene = parse_scene(LIVE_TRADE, ["Аня", "Борис"])
anya_bag, _c = S.apply_items(["верёвка"], scene["items"]["Аня"])
boris_bag, _c = S.apply_items(["факел", "факел", "топор"], scene["items"]["Борис"])
check("при обмене предмет не размножился",
      anya_bag.count("факел") == 1 and boris_bag.count("факел") == 1,
      (anya_bag, boris_bag))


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
    print("\n=== I. раунд применяет дельты и объявляет их")
    srv, anya, boris = server()
    srv.state["players"]["Аня"]["inventory"] = ["факел", "верёвка"]
    await round_with(srv, "### ВСЕМ\nФакел гаснет, Аня находит ключ.\n"
                          "### ПРЕДМЕТЫ: Аня\n- факел\n+ ржавый ключ")
    check("сумка изменена рассказчиком",
          srv.state["players"]["Аня"]["inventory"] == ["верёвка", "ржавый ключ"],
          srv.state["players"]["Аня"]["inventory"])
    check("сумка уехала в сейв",
          "ржавый ключ" in open(os.environ["DND_SAVE"], encoding="utf-8").read())
    items = boris.of("items")
    check("изменения объявлены всем, а не только владельцу", len(items) == 2, items)
    check("прибыль и убыль — отдельные сообщения",
          sorted(m["add"] for m in items) == [False, True], items)
    gain = next(m for m in items if m["add"])
    print("   " + gain["message"])
    check("в сообщении есть готовая строка", "получает: ржавый ключ" in gain["message"],
          gain["message"])
    check("в сообщении есть структура для интерфейса",
          gain["name"] == "Аня" and gain["items"] == ["ржавый ключ"]
          and gain["source"] == "scene", gain)
    loss = next(m for m in items if not m["add"])
    check("убыль названа теряет", "теряет: факел" in loss["message"], loss["message"])
    check("состояние разослано: клиент видит и текст, и цифры", bool(boris.of("state")))

    print("\n=== J. валидация отказывает молча для игроков")
    srv2, anya2, boris2 = server()
    srv2.state["players"]["Аня"]["inventory"] = ["верёвка"]
    await round_with(srv2, "### ВСЕМ\nАня шарит по поясу, но факела нет.\n"
                           "### ПРЕДМЕТЫ: Аня\n- факел")
    check("фантом не изменил сумку", srv2.state["players"]["Аня"]["inventory"] == ["верёвка"],
          srv2.state["players"]["Аня"]["inventory"])
    check("игрокам про сбой механики не сообщали", boris2.of("items") == [],
          boris2.of("items"))
    check("раунд всё равно прошёл", srv2.state["round"] == 2, srv2.state["round"])

    srv3, anya3, _b3 = server()
    srv3.state["players"]["Аня"]["inventory"] = [f"вещь {i}" for i in range(S.INVENTORY_LIMIT)]
    await round_with(srv3, "### ВСЕМ\nАня находит меч.\n### ПРЕДМЕТЫ: Аня\n+ меч")
    check("в полную сумку рассказчик не втискивает",
          len(srv3.state["players"]["Аня"]["inventory"]) == S.INVENTORY_LIMIT,
          len(srv3.state["players"]["Аня"]["inventory"]))
    check("и ничего не вытеснил", srv3.state["players"]["Аня"]["inventory"][0] == "вещь 0")

    srv4, anya4, _b4 = server()
    await round_with(srv4, "### ВСЕМ\nсцена\n### ПРЕДМЕТЫ: Мурзилка\n+ меч")
    check("выдуманный игрок не создан", "Мурзилка" not in srv4.state["players"],
          list(srv4.state["players"]))
    check("сумки живых игроков не тронуты",
          srv4.state["players"]["Аня"]["inventory"] == [], srv4.state["players"]["Аня"])

    print("\n=== K. ошибка модели не портит сумку")
    srv5, anya5, _b5 = server()
    srv5.state["players"]["Аня"]["inventory"] = ["факел"]
    module = __import__("dnd.server", fromlist=["generate_scene"])
    saved = module.generate_scene

    async def broken(state, actions, rolls, model=None, secret=(), roll_details=None, thinking_budget=0, role=None):
        return None, "квота кончилась", None

    module.generate_scene = broken
    srv5.actions["Аня"] = "жгу паутину"
    try:
        await srv5.resolve_round()
    finally:
        module.generate_scene = saved
    check("при отказе модели сумка цела", srv5.state["players"]["Аня"]["inventory"] == ["факел"],
          srv5.state["players"]["Аня"]["inventory"])
    check("заявка возвращена в очередь", srv5.actions.get("Аня") == "жгу паутину",
          srv5.actions)

    print("\n=== L. /give и /drop идут через тот же apply_items")
    srv6, anya6, boris6 = server()
    await srv6.handle(anya6, "Аня", {"command": "/give Аня факел"})
    check("/give работает", srv6.state["players"]["Аня"]["inventory"] == ["факел"],
          srv6.state["players"]["Аня"]["inventory"])
    check("/give объявлен типом items", bool(boris6.of("items")), boris6.sent)
    give = boris6.of("items")[-1]
    check("/give помечен источником give", give["source"] == "give", give)
    check("/give назван по-старому", "выдал Аня: факел" in give["message"], give["message"])

    srv6.state["players"]["Аня"]["inventory"] = [f"вещь {i}" for i in range(S.INVENTORY_LIMIT)]
    await srv6.handle(anya6, "Аня", {"command": "/give Аня ещё вещь"})
    check("/give в полную сумку отбит", "сумка полна" in anya6.last("error"),
          anya6.last("error"))
    check("предел не превышен",
          len(srv6.state["players"]["Аня"]["inventory"]) == S.INVENTORY_LIMIT)

    srv7, anya7, boris7 = server()
    srv7.state["players"]["Аня"]["inventory"] = ["верёвка", "зелье лечения", "зелье силы"]
    await srv7.handle(anya7, "Аня", {"command": "/drop верёвкой"})
    check("/drop понимает падеж", "верёвка" not in srv7.state["players"]["Аня"]["inventory"],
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
    check("/give, /drop, /inv по-прежнему в помощи",
          all(cmd in HELP_TEXT for cmd in ("/give", "/drop", "/inv")))

    print("\n=== M. каждый код отказа имеет свою фразу")
    srv8, _a8, _b8 = server()
    seen = set()
    for reason in (S.ITEM_FULL, S.ITEM_TOO_MANY, S.ITEM_DUPLICATE, S.ITEM_AMBIGUOUS,
                   S.ITEM_MISSING, "неизвестный_код"):
        phrase = srv8.item_refusal("Аня", {"item": "факел", "add": True, "ok": False,
                                           "reason": reason})
        check(f"фраза для «{reason}» непустая и своя", phrase and phrase not in seen, phrase)
        seen.add(phrase)

    print("\n=== O. рассказчику дельты идут как ненадёжные, командам — как доверенные")
    srv9, anya9, boris9 = server()
    srv9.state["players"]["Аня"]["inventory"] = ["верёвка"]
    await round_with(srv9, "### ВСЕМ\nАня сматывает верёвку.\n"
                           "### ПРЕДМЕТЫ: Аня\n+ верёвка")
    check("повторная выдача от рассказчика отклонена",
          srv9.state["players"]["Аня"]["inventory"] == ["верёвка"],
          srv9.state["players"]["Аня"]["inventory"])
    check("игрокам про это не сообщали", boris9.of("items") == [], boris9.of("items"))
    await srv9.handle(anya9, "Аня", {"command": "/give Аня верёвка"})
    check("а хост второй экземпляр выдать может",
          srv9.state["players"]["Аня"]["inventory"] == ["верёвка", "верёвка"],
          srv9.state["players"]["Аня"]["inventory"])


asyncio.run(scenario())

print("\n=== N. единственный путь изменения сумки")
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
print("этап 8: автоматический инвентарь в порядке")
