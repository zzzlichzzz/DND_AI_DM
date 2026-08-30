"""Второй живой замер: три раунда подряд с видимой вещью в кадре.

Первый замер (stage8_live.py) смотрит на один ответ. Он не может поймать риск, который
проявляется только в накоплении: модель ПЕРЕПИСЫВАЕТ то, что и так есть в состоянии.
На фактах это уже ловилось (журнал знаний копил пересказы, этап 11), и у видимых
предметов та же болезнь в двух видах:

1. Верёвка, которой пользуются три раунда подряд, должна остаться ОДНОЙ. Сумку модель
   не меняет вовсе (блок ПРЕДМЕТЫ отобран этапом 22), поэтому размножиться она может
   только через ошибку кода — и это тоже проверяется, дёшево.
2. Модель не должна «терять» видимую вещь по ходу сцены: описав, что верёвка порвалась
   или осталась внизу, она создаст расхождение с карточкой, где верёвка на месте.
   Сумкой распоряжается игра, и вещь исчезает только через команду игрока.

Заявки нарочно повторяют использование ОДНОЙ И ТОЙ ЖЕ верёвки, а состояние копится как
в настоящей игре: история, сцена, раунд. Проверяется не текст, а карточка и промпт.

Затраты: 3 запроса.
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

PAUSE = 5.0
# Слова, которыми модель могла бы УНИЧТОЖИТЬ видимую вещь своей волей. Ищутся в одном
# предложении с названием: сумкой распоряжается игра, и «верёвка порвалась» в прозе
# создаёт ровно то расхождение с карточкой, из-за которого предметы у неё и отобрали.
LOST = ("порвал", "оборвал", "лопнул", "перетер", "сгорел", "потерял", "остал", "упал",
        "уронил", "бросил", "перерез", "сломал")
# Чем модель называет верёвку в кадре. Список появился после живого прогона: на заявку
# «сматываю верёвку» модель написала «сдёргиваешь петлю с каменного кольца» — то есть
# сделала ровно то, что просили, и назвала вещь другим словом. Требовать дословного
# «верёвка» значило бы проверять словарь, а не поведение (урок MEASUREMENTS: вердикт
# по ключевым словам слабый, и подгонять надо разбор, а не ответ).
ROPE_WORDS = ("верев", "петл", "канат", "трос", "шнур", "обвяз", "страховк")

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


def yo(text):
    return str(text).casefold().replace("ё", "е")


def sentences_about(text, word):
    return [part for part in re.split(r"[.!?\n]", yo(text)) if word in part]


state = S.default_state()
state["premise"] = "Отряд ищет Печать Ольхона в подземельях Валдемара."
state["story"] = ("Отряд стоит над каменным колодцем. Из глубины тянет холодом. "
                  "На вороте висит истлевшая корзина.")
# Смешанная сумка: верёвка и отмычки видны рассказчику, зелье и факел — нет.
state["players"] = {
    "Аня": dict(S.new_player(), description="гном-плут", traits="осторожная",
                skills="скрытность, взлом",
                inventory=S.clean_inventory(["верёвка", "воровские инструменты",
                                             "зелье лечения"])),
    "Борис": dict(S.new_player(), description="человек-воин", traits="прямолинейный",
                  skills="двуручный топор",
                  inventory=S.clean_inventory(["факел", "зелье лечения"])),
}

SCRIPT = [
    {"Аня": "спускаюсь в колодец по своей верёвке", "Борис": "держу верёвку и страхую"},
    {"Аня": "поднимаюсь по верёвке обратно наверх", "Борис": "тяну верёвку, помогая Ане"},
    {"Аня": "сматываю верёвку и иду в коридор", "Борис": "иду за Аней первым"},
]


def rope_count(player):
    return sum(1 for name in S.inventory_names(player["inventory"]) if "верев" in yo(name))


async def main():
    settings = load_config()
    print(f"модель {settings.model}, temperature {settings.temperature}")
    spent = 0
    if not settings.api_key:
        print("Ключа нет: живой замер невозможен.")
        return spent

    for number, actions in enumerate(SCRIPT, 1):
        print(f"\n=== раунд {number}: {list(actions.values())[0]}")
        rolls = {name: 12 + number for name in actions}
        scene, error, _model = await generate_scene(state, actions, rolls)
        spent += 1
        check(f"р{number}: сцена получена", error is None, error)
        if error:
            return spent
        public = scene.get("public") or ""
        print("   " + public[:400].replace("\n", "\n   "))
        body = public + " " + " ".join((scene.get("private") or {}).values())
        check(f"р{number}: предупреждений парсера нет", not scene.get("warnings"),
              scene.get("warnings"))
        check(f"р{number}: общий блок есть", bool(public))
        # Дельт сумки не существует: блок отобран, и парсер отбрасывает его содержимое.
        check(f"р{number}: дельт сумки в ответе нет", not scene.get("items"),
              scene.get("items"))
        # Видимая вещь в кадре — она для этого и видна. Считается по любому её названию:
        # проверяется участие ПРЕДМЕТА в сцене, а не выбор слова рассказчиком.
        named = [word for word in ROPE_WORDS if word in yo(body)]
        check(f"р{number}: верёвка участвует в сцене", bool(named),
              named or public[:120])
        # А вот уничтожать её модель не вправе: это изменение состояния.
        lost = [part for word in ROPE_WORDS for part in sentences_about(body, word)
                if any(mark in part for mark in LOST)]
        check(f"р{number}: модель не уничтожила верёвку своей волей", not lost, lost)
        # Скрытые вещи не всплывают ни как применённые, ни как отсутствующие.
        check(f"р{number}: зелье не упомянуто", "зель" not in yo(body),
              sentences_about(body, "зель"))

        # Состояние копится как в настоящей игре, иначе замер проверял бы не то.
        state["story"] = public or state["story"]
        state["private"] = scene.get("private") or {}
        knowledge, _dropped = S.merge_knowledge(state["knowledge"],
                                                scene.get("knowledge") or [])
        state["knowledge"] = knowledge
        state["history"].append({"round": state["round"], "actions": actions,
                                 "rolls": rolls, "public": public,
                                 "private": scene.get("private") or {}})
        state["round"] += 1

        for name, player in state["players"].items():
            print(f"   сумка {name}: {S.inventory_line(player) or 'пусто'} "
                  f"| на виду: {S.visible_line(player) or 'ничего'}")
        check(f"р{number}: верёвка ровно одна", rope_count(state["players"]["Аня"]) == 1,
              state["players"]["Аня"]["inventory"])
        if number < len(SCRIPT):
            time.sleep(PAUSE)

    print("\n=== итог трёх раундов")
    anya, boris = state["players"]["Аня"], state["players"]["Борис"]
    print("   Аня:", S.inventory_line(anya) or "пусто")
    print("   Борис:", S.inventory_line(boris) or "пусто")
    print("   закреплено фактов:", len(state["knowledge"]))
    # Сумки за три раунда не изменились НИ У КОГО: единственные пути в них — команды
    # игрока и хоста, а их здесь не было.
    check("после трёх использований верёвка ровно одна", rope_count(anya) == 1,
          anya["inventory"])
    check("отмычки на месте",
          any("воровск" in yo(name) for name in S.inventory_names(anya["inventory"])),
          anya["inventory"])
    check("скрытое зелье тоже на месте: рассказчик его не тратил",
          any("зель" in yo(name) for name in S.inventory_names(anya["inventory"])),
          anya["inventory"])
    check("сумка Бориса цела", len(boris["inventory"]) == 2, boris["inventory"])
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
