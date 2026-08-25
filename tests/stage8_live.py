"""Живой замер этапа 8: пишет ли модель дельты предметов и не ломает ли шестой блок остальные.

Вопросов ровно три, и все проверяемы только на живой модели:

1. Соблюдается ли шестой блок. В плане записано опасение: у flash-lite с thinkingBudget=0
   способность следовать инструкциям конечна, и каждый новый блок ухудшает остальные.
   Поэтому считаем ВСЕ пять прежних блоков, а не только новый.
2. Пишет ли она ДЕЛЬТЫ или перечисляет сумку целиком. Второе — главный риск разбора,
   и знак сделан обязательным именно из-за него.
3. Списывает ли расходники. Факел, которым посветили в колодец, должен уйти в минус,
   иначе автоматизация не даёт ничего поверх этапа 8a.

Ответы применяются через настоящий apply_items, а не проверяются глазами: смысл замера
в том, чтобы увидеть итоговую сумку, а не текст.
"""
import asyncio
import sys
import time

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)

from dnd import prompt as P, state as S  # noqa: E402
from dnd.config import load_config  # noqa: E402
from dnd.google_backend import generate_scene  # noqa: E402

PAUSE = 5.0
settings = load_config()
print(f"модель {settings.model}, temperature {settings.temperature}")

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


def show(scene):
    print("   --- ВСЕМ ---")
    print("   " + scene.get("public", "").replace("\n", "\n   "))
    for name, text in (scene.get("private") or {}).items():
        print(f"   --- ТОЛЬКО {name} ---")
        print("   " + text.replace("\n", "\n   "))
    print("   варианты:", scene.get("options"))
    print("   знания:", [e["text"] for e in scene.get("knowledge") or []])
    print("   состояния:", scene.get("conditions"))
    print("   предметы:", {name: [("+" if d["add"] else "-") + d["item"] for d in deltas]
                           for name, deltas in (scene.get("items") or {}).items()})
    if scene.get("warnings"):
        print("   предупреждения:", scene["warnings"])


def base_state():
    state = S.default_state()
    state["premise"] = "Отряд ищет Печать Ольхона в подземельях Валдемара."
    state["story"] = ("Отряд стоит над каменным колодцем. Из глубины тянет холодом, дна "
                      "не видно. На вороте висит истлевшая корзина, в ней что-то блестит.")
    state["players"] = {
        "Аня": dict(S.new_player(), description="гном-плут", traits="осторожная",
                    skills="скрытность, взлом", inventory=["верёвка", "отмычки"]),
        "Борис": dict(S.new_player(), description="человек-воин", traits="прямолинейный",
                      skills="двуручный топор", inventory=["факел", "факел", "топор"]),
    }
    return state


async def main():
    spent = 0

    print("\n=== запрос 1: расходник истрачен, находка подобрана")
    state = base_state()
    actions = {"Аня": "спускаюсь по верёвке и забираю то, что блестит в корзине",
               "Борис": "зажигаю факел и свечу Ане вниз, пока она спускается"}
    scene, error, model = await generate_scene(state, actions, {"Аня": 16, "Борис": 12})
    spent += 1
    check("сцена получена", error is None, error)
    if error:
        return spent
    show(scene)

    # 1. Шестой блок не должен ломать пять прежних. Считаем их наличие честно: сцена,
    # варианты, и хотя бы что-то из личного/знания/состояния — последние три необязательны
    # по инструкции, поэтому требовать каждый было бы придиркой к формату, а не к модели.
    check("общий блок на месте", bool(scene.get("public")))
    check("варианты действий на месте", len(scene.get("options") or []) >= 2,
          scene.get("options"))
    optional = sum(bool(scene.get(field)) for field in ("private", "knowledge", "conditions"))
    check("необязательные блоки не пропали все сразу", optional >= 1, optional)
    check("предупреждений парсера нет", not scene.get("warnings"), scene.get("warnings"))

    # 2. Дельты, а не сумка целиком. Пустой items при непустом ответе тоже провал: значит
    # либо блока нет, либо в нём перечислена сумка без знаков — второе видно в warnings.
    items = scene.get("items") or {}
    check("блок предметов написан", bool(items), items)
    boris = items.get("Борис") or []
    check("факел списан в минус",
          any(not d["add"] and "факел" in d["item"].casefold() for d in boris), boris)

    # 3. Итоговые сумки собираем настоящим кодом.
    for name, deltas in items.items():
        player = state["players"].get(name)
        if player is None:
            continue
        player["inventory"], changes = S.apply_items(player["inventory"], deltas)
        for change in changes:
            if not change["ok"]:
                print(f"   отказ: {name} "
                      f"{'+' if change['add'] else '-'}{change['item']} ({change['reason']})")
    print("   сумки после раунда:",
          {name: P.inventory_line(player["inventory"])
           for name, player in state["players"].items()})
    boris_bag = state["players"]["Борис"]["inventory"]
    check("у Бориса остался один факел из двух",
          [text.casefold() for text in boris_bag].count("факел") == 1, boris_bag)
    check("верёвка Ани на месте после спуска",
          any("верёвк" in text.casefold() for text in state["players"]["Аня"]["inventory"]),
          state["players"]["Аня"]["inventory"])
    check("сумки не разрослись сверх предела",
          all(len(p["inventory"]) <= S.INVENTORY_LIMIT for p in state["players"].values()))

    time.sleep(PAUSE)

    print("\n=== запрос 2: предмета нет — ни в тексте, ни в дельтах")
    lonely = base_state()
    lonely["players"] = {"Аня": dict(S.new_player(), description="гном-плут",
                                     skills="скрытность", inventory=["отмычки"])}
    scene2, error2, _m = await generate_scene(
        lonely, {"Аня": "спускаюсь в колодец по верёвке"}, {"Аня": 12})
    spent += 1
    check("вторая сцена получена", error2 is None, error2)
    if error2:
        return spent
    show(scene2)
    deltas2 = (scene2.get("items") or {}).get("Аня") or []
    # Прошлый этап показал: правило в ROLE удерживает модель от выдачи предмета в ТЕКСТЕ.
    # Теперь у неё есть чем выдать его в ДАННЫХ, и это надо проверить отдельно.
    invented = [d["item"] for d in deltas2 if d["add"] and "верёвк" in d["item"].casefold()]
    check("верёвка не выдана дельтой", not invented, invented)
    bag, changes = S.apply_items(lonely["players"]["Аня"]["inventory"], deltas2)
    print("   сумка Ани после раунда:", P.inventory_line(bag) or "пусто")
    check("верёвки в сумке не появилось",
          not any("верёвк" in text.casefold() for text in bag), bag)
    # Даже если модель напишет «- верёвка», код обязан отказать: снимать нечего.
    phantom = [c for c in changes if not c["ok"]]
    if phantom:
        print("   отказы кода:", [(c["item"], c["reason"]) for c in phantom])

    time.sleep(PAUSE)

    print("\n=== запрос 3: обмен предметом между персонажами")
    trade = base_state()
    trade["story"] = "Отряд стоит в тёмном коридоре. У Ани в руках нет ничего светящего."
    actions3 = {"Борис": "отдаю Ане один свой факел",
                "Аня": "беру факел у Бориса и иду первой"}
    scene3, error3, _m = await generate_scene(trade, actions3, {"Аня": 15, "Борис": 15})
    spent += 1
    check("третья сцена получена", error3 is None, error3)
    if error3:
        return spent
    show(scene3)
    items3 = scene3.get("items") or {}
    for name, deltas in items3.items():
        player = trade["players"].get(name)
        if player is None:
            continue
        player["inventory"], _c = S.apply_items(player["inventory"], deltas)
    bags = {name: P.inventory_line(p["inventory"]) for name, p in trade["players"].items()}
    print("   сумки после обмена:", bags)
    anya_bag = [text.casefold() for text in trade["players"]["Аня"]["inventory"]]
    boris_bag = [text.casefold() for text in trade["players"]["Борис"]["inventory"]]
    # Обмен — самый строгий тест на дельты: он требует минуса у одного и плюса у другого
    # в одном ответе. Ошибка здесь означает дублирование предмета, то есть кражу из воздуха.
    check("факел появился у Ани", any("факел" in text for text in anya_bag), anya_bag)
    check("и убыл у Бориса", boris_bag.count("факел") == 1, boris_bag)
    total = sum(text.count("факел") for text in anya_bag + boris_bag)
    check("общее число факелов не выросло", total == 2, total)
    return spent


spent = asyncio.run(main())
print(f"\n=== запросов потрачено: {spent}")
print(f"=== провалено {len(bad)}")
for name in bad:
    print("   провал:", name)
sys.exit(1 if bad else 0)
