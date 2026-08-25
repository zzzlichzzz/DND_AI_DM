"""Второй живой замер этапа 8: три раунда подряд на одном накапливающемся состоянии.

Первый замер (stage8_live.py) проверял один ответ за раз. Он не мог поймать главный риск,
который уже проявлялся на фактах: модель переписывает то, что и так есть в состоянии,
каждый раунд. Для предметов это значило бы «+ верёвка» в каждом раунде, пока Аня по ней
спускается, то есть четыре верёвки за четыре раунда.

Поэтому здесь идут три ПОСЛЕДОВАТЕЛЬНЫХ раунда, дельты применяются настоящим кодом,
история и сумки накапливаются, а промпт каждый раз пересобирается из нового состояния.
Проверяется не текст, а итоговые сумки.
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


state = S.default_state()
state["premise"] = "Отряд ищет Печать Ольхона в подземельях Валдемара."
state["story"] = ("Отряд стоит над каменным колодцем. Из глубины тянет холодом. "
                  "На вороте висит истлевшая корзина.")
state["players"] = {
    "Аня": dict(S.new_player(), description="гном-плут", traits="осторожная",
                skills="скрытность, взлом", inventory=["верёвка", "отмычки"]),
    "Борис": dict(S.new_player(), description="человек-воин", traits="прямолинейный",
                  skills="двуручный топор", inventory=["факел", "факел", "топор"]),
}

# Заявки нарочно повторяют использование ОДНОЙ И ТОЙ ЖЕ верёвки: если модель склонна
# переписывать состояние, она выдаст её заново, и это будет видно в счётчике.
SCRIPT = [
    {"Аня": "спускаюсь в колодец по своей верёвке", "Борис": "держу верёвку и свечу вниз"},
    {"Аня": "поднимаюсь по верёвке обратно наверх", "Борис": "тяну верёвку, помогая Ане"},
    {"Аня": "сматываю верёвку и иду в коридор", "Борис": "иду за Аней с факелом"},
]


async def main():
    spent = 0
    for number, actions in enumerate(SCRIPT, 1):
        print(f"\n=== раунд {number}: {list(actions.values())[0]}")
        rolls = {name: 12 + number for name in actions}
        scene, error, _model = await generate_scene(state, actions, rolls)
        spent += 1
        check(f"р{number}: сцена получена", error is None, error)
        if error:
            return spent
        print("   " + scene.get("public", "")[:300].replace("\n", "\n   "))
        items = scene.get("items") or {}
        print("   дельты:", {name: [("+" if d["add"] else "-") + d["item"] for d in deltas]
                             for name, deltas in items.items()})
        check(f"р{number}: предупреждений парсера нет", not scene.get("warnings"),
              scene.get("warnings"))
        # Пять прежних блоков должны продолжать работать: шестой не имеет права их вытеснить.
        check(f"р{number}: общий блок есть", bool(scene.get("public")))
        check(f"р{number}: варианты действий есть", len(scene.get("options") or []) >= 2,
              scene.get("options"))

        for name, deltas in items.items():
            player = state["players"].get(name)
            if player is None:
                continue
            player["inventory"], changes = S.apply_items(player["inventory"], deltas)
            for change in changes:
                if not change["ok"]:
                    print(f"   отказ кода: {name} "
                          f"{'+' if change['add'] else '-'}{change['item']} "
                          f"({change['reason']})")
        # Состояние копится как в настоящей игре, иначе замер проверял бы не то.
        state["story"] = scene.get("public") or state["story"]
        state["private"] = scene.get("private") or {}
        state["options"] = scene.get("options") or []
        knowledge, _dropped = S.merge_knowledge(state["knowledge"], scene.get("knowledge") or [])
        state["knowledge"] = knowledge
        state["history"].append({"round": state["round"], "actions": actions, "rolls": rolls,
                                 "public": scene.get("public") or "",
                                 "private": scene.get("private") or {}})
        state["round"] += 1

        bags = {name: P.inventory_line(player["inventory"])
                for name, player in state["players"].items()}
        print("   сумки:", bags)
        anya = [text.casefold() for text in state["players"]["Аня"]["inventory"]]
        ropes = sum(1 for text in anya if "верёвк" in text or "веревк" in text)
        check(f"р{number}: верёвка по-прежнему одна, а не размножилась", ropes <= 1, ropes)
        check(f"р{number}: сумка Ани не разрослась", len(anya) <= 4, anya)
        if number < len(SCRIPT):
            time.sleep(PAUSE)

    print("\n=== итог трёх раундов")
    anya = state["players"]["Аня"]["inventory"]
    boris = state["players"]["Борис"]["inventory"]
    print("   Аня:", P.inventory_line(anya) or "пусто")
    print("   Борис:", P.inventory_line(boris) or "пусто")
    print("   закреплено фактов:", len(state["knowledge"]))
    # Верёвкой пользовались трижды и не теряли: она обязана остаться ровно одна.
    ropes = sum(1 for text in anya if "верёвк" in text.casefold())
    check("после трёх использований верёвка ровно одна", ropes == 1, ropes)
    check("отмычки не пропали", any("отмычк" in t.casefold() for t in anya), anya)
    check("топор Бориса на месте", any("топор" in t.casefold() for t in boris), boris)
    text, _overflow = P.build(state, {}, {}, budget=settings.context_budget_tokens)
    print(f"   промпт после трёх раундов: ~{P.estimate_tokens(text)} "
          f"из {settings.context_budget_tokens} токенов")
    check("бюджет промпта соблюдён",
          P.estimate_tokens(text) <= settings.context_budget_tokens)
    return spent


spent = asyncio.run(main())
print(f"\n=== запросов потрачено: {spent}")
print(f"=== провалено {len(bad)}")
for name in bad:
    print("   провал:", name)
sys.exit(1 if bad else 0)
