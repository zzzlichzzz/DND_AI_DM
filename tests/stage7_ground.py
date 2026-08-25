"""Одна проверка: из-за чего второе событие пересказывает тайны первого.

Замер этапа 7 показал: во втором событии модель повторила тайны из первого («клеймо
Валдемара на ошейнике», «бляха в сапоге»), хотя промпт прямо запрещает пересказывать
прошлые события. Гипотеза: виновата не непослушность, а двусмысленность моего промпта.
Прошлая шкала дана как опора И ТУТ ЖЕ велено «обязательно сохраняй, кому известен каждый
секрет» — модель честно сохранила секреты из опоры.

Проверка: тот же набор раундов без опоры. Если повторов не станет, опору надо убрать.
"""
import asyncio
import sys
import time

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)

from dnd import prompt as P, state as S  # noqa: E402
from dnd.config import load_config  # noqa: E402
from dnd.google_backend import fold_event  # noqa: E402

settings = load_config()

FIRST = {"title": "Драка с волками", "from": 1, "to": 6,
         "outcome": "Отряд отбил атаку шести волков, убив двоих, включая вожака. Борис ранен, "
                    "Света исцелила отряд. Найденная бляха кузнецов Ольхона осталась у Ани. "
                    "Цель: деревня Тихий Брод. Только Аня знает: на ошейнике вожака было "
                    "клеймо дома Валдемара, и она спрятала бляху у себя в сапоге."}

VILLAGE = [
    {"round": 7, "actions": {"Борис": "торгуюсь со старостой"}, "rolls": {"Борис": 13},
     "public": "В Тихом Броде староста Гнур обещал 50 золотых за голову волчьего хозяина.",
     "private": {}},
    {"round": 8, "actions": {"Аня": "подслушиваю"}, "rolls": {"Аня": 18},
     "public": "Аня подслушала под окном, что Гнур сам продал волков дому Валдемара.",
     "private": {"Аня": "Гнур врёт отряду. Ты слышала это своими ушами."}},
    {"round": 9, "actions": {"Света": "сторожу"}, "rolls": {"Света": 6},
     "public": "Отряд заночевал в амбаре. Ночью кто-то пытался открыть дверь снаружи.",
     "private": {}},
]

state = S.default_state()
state["premise"] = "Отряд ищет Печать Ольхона в землях Валдемара."
state["players"] = {"Аня": dict(S.PLAYER_DEFAULTS), "Борис": dict(S.PLAYER_DEFAULTS),
                    "Света": dict(S.PLAYER_DEFAULTS)}

# Слова, которых во сворачиваемых раундах НЕТ вовсе: они могут прийти только из опоры.
LEAKED = ["ошейник", "сапог", "бляха", "бляху", "кузнец", "исцелила", "тихий брод"]


def leaks(text):
    low = text.casefold()
    return [word for word in LEAKED if word in low]


async def main():
    print("=== A. со шкалой как опорой (как сейчас)")
    with_ground, _folded, error = await fold_event(dict(state, events=[FIRST]), settings, VILLAGE)
    print("   ошибка:", error)
    if with_ground:
        print(f"   {with_ground['title']} ({len(with_ground['outcome'])} симв)")
        print("   " + with_ground["outcome"])
        print("   ПРОТЕЧКИ из опоры:", leaks(with_ground["outcome"]) or "нет")

    time.sleep(5)

    print("\n=== B. без опоры")
    without, _folded2, error2 = await fold_event(dict(state, events=[]), settings, VILLAGE)
    print("   ошибка:", error2)
    if without:
        print(f"   {without['title']} ({len(without['outcome'])} симв)")
        print("   " + without["outcome"])
        print("   ПРОТЕЧКИ из опоры:", leaks(without["outcome"]) or "нет")
        low = without["outcome"].casefold()
        print("   Гнур на месте:", "гнур" in low)
        print("   тайна Ани на месте:", "аня" in low and ("только" in low or "подслуш" in low))
        print("   название придумано:", repr(without["title"]))

    print(f"\n=== запросов потрачено: 2")


asyncio.run(main())
