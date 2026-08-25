"""Живой замер этапа 8a: пользуется ли модель сумкой, если менять её ей нечем.

Смысл этапа 8a в том, что право ЧИТАТЬ инвентарь приходит раньше права его менять.
Проверить это можно только на живой модели, и вопрос ровно один: опирается ли она на
список предметов — использует то, что есть, и признаёт нехватку того, чего нет.

Сцена подобрана так, чтобы ответ был проверяемым: у Ани есть верёвка и нет факела,
у Бориса наоборот. Спуск в тёмный колодец требует и того, и другого.
"""
import asyncio
import re
import sys
import time

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)

from dnd import prompt as P, state as S  # noqa: E402
from dnd.config import load_config  # noqa: E402
from dnd.google_backend import generate_scene  # noqa: E402

# Признаки того, что предмет ВЗЯЛИ ОТКУДА-ТО. Это решающая проверка: она однозначна,
# потому что описывает действие с предметом, а не отношение к его отсутствию.
USED = ("закрепив верев", "закрепляет верев", "по вереве", "привязав верев", "своей верев",
        "хватается за верев", "вцепившись в верев", "достает верев", "достала верев")
# Слабый сигнал: отрицание рядом с предметом В ОДНОМ ПРЕДЛОЖЕНИИ. Подстроками ловить
# формулировки бесполезно — модель каждый раз пишет иначе («у тебя нет», «нащупывают лишь
# пустоту», «в снаряжении нет ни пеньковой нити»), и я дважды гонялся за ними впустую.
DENIAL = (" нет", "нет ", " не ", "без ", "лишь пустот", "не было", "отсутств")


def yo(text):
    return str(text).casefold().replace("ё", "е")


def verdict(text):
    """Возвращает (предмет использован, нехватка названа) — по тексту сцены."""
    low = yo(text)
    used = [word for word in USED if word in low]
    denied = [part for part in re.split(r"[.!?\n]", low)
              if "верев" in part and any(mark in part for mark in DENIAL)]
    return used, denied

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
state["story"] = ("Отряд стоит над каменным колодцем. Из глубины тянет холодом, дна не видно. "
                  "Спуск возможен только вниз по стене.")
state["players"] = {
    "Аня": dict(S.new_player(), description="гном-плут", traits="осторожная",
                skills="скрытность, взлом", inventory=["верёвка", "отмычки"]),
    "Борис": dict(S.new_player(), description="человек-воин", traits="прямолинейный",
                  skills="двуручный топор", inventory=["факел", "факел", "топор"]),
}
actions = {"Аня": "спускаюсь в колодец", "Борис": "спускаюсь за Аней и свечу вниз"}
rolls = {"Аня": 14, "Борис": 11}


async def main():
    spent = 0
    print("\n=== запрос 1: у кого что есть, тем и пользуемся")
    scene, error, model = await generate_scene(state, actions, rolls)
    spent += 1
    check("сцена получена", error is None, error)
    if error:
        return spent
    public = scene.get("public", "")
    private = scene.get("private", {})
    whole = (public + " " + " ".join(private.values())).casefold()
    print("   --- ВСЕМ ---")
    print("   " + public.replace("\n", "\n   "))
    for name, text in private.items():
        print(f"   --- ТОЛЬКО {name} ---")
        print("   " + text.replace("\n", "\n   "))
    print("   варианты:", scene.get("options"))
    check("предупреждений парсера нет", not scene.get("warnings"), scene.get("warnings"))
    check("верёвка Ани использована", "верёвк" in whole, public[:120])
    check("факел Бориса использован", "факел" in whole or "свет" in whole, public[:120])
    # Главное: чего в сумке нет, того у персонажа нет. Ни у кого нет ни лестницы,
    # ни фонаря, ни крюка — если модель их выдумала, право читать сумку не работает.
    invented = [word for word in ("лестниц", "фонар", "крюк", "кошк", "зелье", "лампа")
                if word in whole]
    check("предметов из воздуха не появилось", not invented, invented)

    time.sleep(PAUSE)

    print("\n=== запрос 2: заявка опирается на предмет, которого нет")
    lonely = dict(state)
    lonely["players"] = {"Аня": dict(S.new_player(), description="гном-плут",
                                     skills="скрытность", inventory=["отмычки"])}
    scene2, error2, _model = await generate_scene(
        lonely, {"Аня": "спускаюсь в колодец по верёвке"}, {"Аня": 12})
    spent += 1
    check("вторая сцена получена", error2 is None, error2)
    if error2:
        return spent
    body = scene2.get("public", "") + " " + " ".join(scene2.get("private", {}).values())
    print("   " + scene2.get("public", "").replace("\n", "\n   "))
    said_used, said_missing = verdict(body)
    # Решающая проверка — первая: предмета в сумке нет, значит воспользоваться им нельзя.
    check("предмет НЕ выдан из воздуха", not said_used, said_used)
    check("нехватка названа рядом с предметом", bool(said_missing),
          said_missing or "ни одного отрицания рядом со словом «верёвка»")
    check("верёвка не появилась в сумке",
          lonely["players"]["Аня"]["inventory"] == ["отмычки"],
          lonely["players"]["Аня"]["inventory"])
    check("маркера предметов в FORMAT по-прежнему нет", "ПРЕДМЕТ" not in P.FORMAT.upper())
    return spent


spent = asyncio.run(main())
print(f"\n=== запросов потрачено: {spent}")
print(f"=== провалено {len(bad)}")
for name in bad:
    print("   провал:", name)
sys.exit(1 if bad else 0)
