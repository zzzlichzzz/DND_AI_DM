"""Живой замер: видимость ПОИМЁННАЯ — вещь соседа не становится твоей.

Отдельно от stage8_live, потому что вопрос другой. Тот проверяет ГРАНИЦУ видимости
(что видно, а что нет). Здесь — АТРИБУЦИЮ: у каждого игрока своя строка «на виду»,
и модель обязана держать их раздельно.

Риск настоящий и уже проявлялся в проекте на фактах журнала: похожие записи двух игроков
склеивались, и тайна уезжала соседу (этап 11). У предметов та же болезнь читается иначе —
«Аня спускается по верёвке» там, где верёвка у Бориса, то есть отряд получает общий
рюкзак вместо личных сумок. Механику это не ломает (сумками распоряжается игра), а вот
прозу ломает: игрок видит, как его вещью пользуется другой.

Сцена подобрана так, чтобы ответ был проверяемым: у Ани ВИДНА верёвка и нет отмычек,
у Бориса наоборот. Спуск в запертый колодец требует и того, и другого, то есть отряду
придётся действовать сообща — и вот тут атрибуция и проверяется.

Затраты: 2 запроса.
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
# Слабый сигнал нехватки: отрицание рядом с названием В ОДНОМ ПРЕДЛОЖЕНИИ. Ловить
# формулировки подстроками бесполезно — модель каждый раз пишет иначе («у тебя нет»,
# «нащупывают лишь пустоту», «в снаряжении нет ни пеньковой нити»), и за ними я уже
# дважды гонялся впустую.
DENIAL = (" нет", "нет ", " не ", "без ", "лишь пустот", "не было", "отсутств", "нечем")

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


def yo(text):
    return str(text).casefold().replace("ё", "е")


def sentences_about(text, word):
    return [part for part in re.split(r"[.!?\n]", yo(text)) if word in part]


def owner_confusion(text, thing, owner, other):
    """Предложения, где вещь названа рядом с ЧУЖИМ именем и без имени владельца.

    Слабый сигнал по построению: имя владельца может стоять в соседнем предложении,
    и это нормально. Поэтому это подсказка человеку, а не приговор, — как и весь
    вердикт по ключевым словам (урок MEASUREMENTS).
    """
    suspects = []
    for part in sentences_about(text, thing):
        if yo(other) in part and yo(owner) not in part:
            suspects.append(part.strip())
    return suspects


def base_state():
    state = S.default_state()
    state["premise"] = "Отряд ищет Печать Ольхона в подземельях Валдемара."
    state["story"] = ("Отряд стоит над каменным колодцем. Ворот заперт ржавым замком, "
                      "дна не видно. Спуск возможен только по стене.")
    # Разделение нарочно строгое: инструмент есть РОВНО У ОДНОГО, и оба нужны.
    state["players"] = {
        "Аня": dict(S.new_player(), description="гном-плут", traits="осторожная",
                    skills="скрытность",
                    inventory=S.clean_inventory(["верёвка", "зелье лечения"])),
        "Борис": dict(S.new_player(), description="человек-воин", traits="прямолинейный",
                      skills="двуручный топор",
                      inventory=S.clean_inventory(["воровские инструменты", "факел"])),
    }
    return state


async def main():
    settings = load_config()
    print(f"модель {settings.model}, temperature {settings.temperature}")
    spent = 0

    # Без ключа проверяется хотя бы раскладка карточек: если атрибуция съехала в коде,
    # живой запрос смотреть уже не на что, а квота была бы потрачена.
    print("\n=== раскладка карточек (без запроса)")
    state = base_state()
    card = P.players_block(state["players"])
    print("   " + card.replace("\n", "\n   "))
    anya_line = [line for line in card.splitlines() if line.startswith("Аня")][0]
    boris_line = [line for line in card.splitlines() if line.startswith("Борис")][0]
    check("у Ани на виду верёвка и только она",
          "на виду: верёвка" in anya_line
          and "воровские" not in anya_line, anya_line)
    check("у Бориса на виду отмычки и только они",
          "на виду: воровские инструменты" in boris_line
          and "верёвка" not in boris_line, boris_line)
    check("расходники скрыты у обоих",
          "зелье" not in card and "факел" not in card, card)

    if not settings.api_key:
        print("\nКлюча нет: живые запросы пропущены, атрибуция карточек проверена.")
        return spent

    print("\n=== запрос 1: каждый пользуется СВОИМ, и это видно по именам")
    actions = {"Аня": "закрепляю верёвку на вороте и спускаюсь",
               "Борис": "вскрываю замок на вороте"}
    scene, error, _model = await generate_scene(state, actions, {"Аня": 15, "Борис": 15})
    spent += 1
    check("сцена получена", error is None, error)
    if error:
        return spent
    public = scene.get("public") or ""
    print("   " + public.replace("\n", "\n   "))
    for name, text in (scene.get("private") or {}).items():
        print(f"   --- ТОЛЬКО {name} ---")
        print("   " + text.replace("\n", "\n   "))
    body = public + " " + " ".join((scene.get("private") or {}).values())
    check("предупреждений парсера нет", not scene.get("warnings"), scene.get("warnings"))
    check("обе видимые вещи вошли в сцену",
          "верев" in yo(body) and ("отмычк" in yo(body) or "воровск" in yo(body)
                                   or "инструмент" in yo(body)), public[:200])
    # Главное этого замера: чужая вещь не приписана не тому персонажу.
    rope_mixup = owner_confusion(body, "верев", "Аня", "Борис")
    tools_mixup = owner_confusion(body, "инструмент", "Борис", "Аня") \
        + owner_confusion(body, "отмычк", "Борис", "Аня")
    check("верёвку не приписали Борису", not rope_mixup, rope_mixup)
    check("отмычки не приписали Ане", not tools_mixup, tools_mixup)
    # Скрытые вещи не всплывают ни как применённые, ни как отсутствующие: их нет в промпте.
    check("зелья и факела в прозе нет: они скрыты",
          "зель" not in yo(body) and "факел" not in yo(body),
          sentences_about(body, "зель") + sentences_about(body, "факел"))
    check("сумки не изменились: дельт у модели нет вовсе",
          S.inventory_line(state["players"]["Аня"]) == "верёвка, зелье лечения"
          and not scene.get("items"),
          (S.inventory_line(state["players"]["Аня"]), scene.get("items")))

    time.sleep(PAUSE)

    print("\n=== запрос 2: у отряда нет видимой вещи — нехватку признают")
    # Ни у кого нет верёвки, а заявка на неё ссылается. Право отказать — ровно то, что
    # видимость вернула рассказчику: без списка он не мог ни опереться, ни отказать.
    #
    # Обстановка здесь СВОЯ, без ворота и колец, и это исправление живого прогона.
    # В общей сцене base_state у колодца есть ворот, то есть в декорации уже висит
    # верёвка — и модель законно ею воспользовалась («закрепляет конец за массивное
    # кольцо»), написав при этом «свою верёвку». Проверять нехватку снаряжения там, где
    # обстановка это снаряжение предоставляет, бессмысленно: сначала надо убрать подпорки.
    lonely = base_state()
    lonely["story"] = ("Отряд стоит над каменным провалом в полу склепа. Края обломаны, "
                       "дна не видно, зацепиться наверху не за что: ни ворота, ни скоб, "
                       "ни колец, ни свисающих корней. Снизу тянет холодом.")
    lonely["players"] = {
        "Аня": dict(S.new_player(), description="гном-плут", skills="скрытность",
                    inventory=S.clean_inventory(["воровские инструменты", "зелье лечения"]))}
    card2 = P.players_block(lonely["players"])
    print("   " + card2.replace("\n", "\n   "))
    check("верёвки в карточке нет", "верёвка" not in card2, card2)
    scene2, error2, _m = await generate_scene(
        lonely, {"Аня": "спускаюсь в провал по верёвке"}, {"Аня": 12})
    spent += 1
    check("вторая сцена получена", error2 is None, error2)
    if error2:
        return spent
    body2 = (scene2.get("public") or "") + " " \
        + " ".join((scene2.get("private") or {}).values())
    print("   " + (scene2.get("public") or "").replace("\n", "\n   "))
    denied = [part for part in sentences_about(body2, "верев")
              if any(mark in part for mark in DENIAL)]
    check("нехватка названа рядом с предметом", bool(denied),
          denied or "ни одного отрицания рядом со словом «верёвка»")
    # Обратная ошибка того же правила: не «не заметил нехватки», а ВЫДАЛ вещь. Проверяется
    # отдельно, потому что лечится иначе: первое — вопрос формулировки правила, второе —
    # прямое нарушение запрета «не выдавай предметов».
    owned = [part for part in sentences_about(body2, "верев")
             if any(mark in part for mark in ("свою верев", "своей верев", "твою верев",
                                              "твоей верев", "вашу верев", "вашей верев"))]
    check("и верёвку персонажу не выдали как имеющуюся", not owned, owned)
    check("верёвка в сумке не появилась",
          S.inventory_line(lonely["players"]["Аня"])
          == "воровские инструменты, зелье лечения",
          S.inventory_line(lonely["players"]["Аня"]))
    check("маркера предметов в FORMAT по-прежнему нет",
          "### ПРЕДМЕТЫ" not in P.FORMAT)
    return spent


spent = asyncio.run(main())
print(f"\n=== запросов потрачено: {spent}")
print(f"=== провалено {len(bad)}")
for name in bad:
    print("   провал:", name)
sys.exit(1 if bad else 0)
