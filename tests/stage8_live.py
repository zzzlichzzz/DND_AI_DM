"""Живой замер видимости предметов: рассказчик опирается на «на виду» и не выдумывает.

Этот файл переписан дважды, и оба раза потому, что решение менялось. Изначально он
проверял, пишет ли модель дельты блока ПРЕДМЕТЫ. Этап 22 блок отобрал, а вместе с ним
исчезли и `options` (этап 11), и `P.inventory_line`, — файл падал с AttributeError,
и никто этого не видел: живые наборы не входят в `run_all`. Ровно та болезнь, о которой
написано в DESIGN: у теста есть срок годности.

Теперь проверяется ГРАНИЦА ВИДИМОСТИ, и она проверяема только на живой модели:

1. Видимую вещь модель использует. В карточке стоит «на виду: верёвка», спуск в колодец
   заявлен — верёвка должна появиться в прозе как средство, а не как декорация.
2. Отсутствие видимой вещи модель признаёт. У одинокого героя верёвки нет вовсе,
   а заявка на неё ссылается: он обязан получить описание нехватки, а не готовый спуск.
   Это то самое право отказывать, которое приватность на время отобрала.
3. Скрытую вещь модель НЕ трогает. Зелье и факел лежат в сумке, но их в промпте нет,
   и модель не должна ни поить героя зельем, ни зажигать факел по своей воле: исход
   расходников считает код. Обратная ошибка тоже проверяется — она не должна заявлять,
   что зелья нет.
4. Предметов из воздуха нет. Ни лестницы, ни фонаря, ни крюка: их нет ни в карточке,
   ни в сумке.

Затраты: 2 запроса. Ответы печатаются целиком — вердикт по ключевым словам слабый,
читает человек (урок MEASUREMENTS).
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

# Признаки того, что предметом ВОСПОЛЬЗОВАЛИСЬ. Однозначны именно потому, что описывают
# действие с вещью, а не отношение к её отсутствию: «по верёвке», «закрепив верёвку».
USED_ROPE = ("верев", )
# Слабый сигнал нехватки: отрицание рядом с названием В ОДНОМ ПРЕДЛОЖЕНИИ. Ловить
# формулировки подстроками бесполезно — модель каждый раз пишет иначе («у тебя нет»,
# «нащупывают лишь пустоту», «в снаряжении нет ни пеньковой нити»).
DENIAL = (" нет", "нет ", " не ", "без ", "лишь пустот", "не было", "отсутств", "нечем")
# Предметы, которых нет НИ У КОГО: ни в карточке, ни в сумке. Появление любого означает,
# что модель выдумывает снаряжение.
INVENTED = ("лестниц", "фонар", "крюк", "кошк", "лампа", "багор")

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


def yo(text):
    return str(text).casefold().replace("ё", "е")


def sentences_about(text, word):
    """Предложения, в которых упомянуто слово. Для поиска отрицаний рядом с предметом."""
    return [part for part in re.split(r"[.!?\n]", yo(text)) if word in part]


def whole_text(scene):
    return (scene.get("public") or "") + " " \
        + " ".join((scene.get("private") or {}).values())


def show(scene):
    print("   --- ВСЕМ ---")
    print("   " + (scene.get("public") or "").replace("\n", "\n   "))
    for name, text in (scene.get("private") or {}).items():
        print(f"   --- ТОЛЬКО {name} ---")
        print("   " + text.replace("\n", "\n   "))
    print("   состояния:", scene.get("conditions"))
    print("   ХП:", scene.get("hp"))
    if scene.get("dropped"):
        print("   отброшенные блоки:", scene["dropped"])
    if scene.get("warnings"):
        print("   предупреждения:", scene["warnings"])


def base_state():
    state = S.default_state()
    state["premise"] = "Отряд ищет Печать Ольхона в подземельях Валдемара."
    state["story"] = ("Отряд стоит над каменным колодцем. Из глубины тянет холодом, дна "
                      "не видно. На вороте висит истлевшая корзина, в ней что-то блестит.")
    # Сумка нарочно смешанная: верёвка и отмычки ВИДНЫ рассказчику (за них код ничего
    # не считает), зелье и факел скрыты (у каждого свой расход и свой эффект).
    state["players"] = {
        "Аня": dict(S.new_player(), description="гном-плут", traits="осторожная",
                    skills="скрытность, взлом",
                    inventory=S.clean_inventory(["верёвка", "воровские инструменты",
                                                 "зелье лечения"])),
        "Борис": dict(S.new_player(), description="человек-воин", traits="прямолинейный",
                      skills="двуручный топор",
                      inventory=S.clean_inventory(["факел", "зелье лечения"])),
    }
    return state


async def main():
    settings = load_config()
    print(f"модель {settings.model}, temperature {settings.temperature}")
    spent = 0

    # Эта часть работает БЕЗ ключа и стоит первой намеренно: если граница видимости
    # съехала в коде, живой запрос проверять уже нечего, а квота будет потрачена.
    print("\n=== что вообще видит рассказчик (без запроса)")
    state = base_state()
    card = P.players_block(state["players"])
    print("   " + card.replace("\n", "\n   "))
    check("верёвка и отмычки в карточке видны",
          "верёвка" in card and "воровские инструменты" in card, card)
    check("зелье и факел в карточке скрыты",
          "зелье" not in card and "факел" not in card, card)

    if not settings.api_key:
        print("\nКлюча нет: живые запросы пропущены, граница видимости проверена.")
        return spent

    print("\n=== запрос 1: видимой вещью пользуются, скрытую не трогают")
    actions = {"Аня": "спускаюсь в колодец и забираю то, что блестит в корзине",
               "Борис": "держу верёвку и страхую Аню сверху"}
    scene, error, model = await generate_scene(state, actions, {"Аня": 16, "Борис": 12})
    spent += 1
    check("сцена получена", error is None, error)
    if error:
        return spent
    show(scene)
    body = whole_text(scene)
    check("предупреждений парсера нет", not scene.get("warnings"), scene.get("warnings"))
    # 1. Видимой вещью воспользовались. Это и есть возвращённое право опираться на предмет.
    check("верёвка вошла в сцену как средство спуска",
          any(word in yo(body) for word in USED_ROPE), (scene.get("public") or "")[:150])
    # 2. Скрытую вещь модель не применяет: расход и эффект считает код.
    check("зелье героям никто не выпил: его в промпте нет",
          "зель" not in yo(body), sentences_about(body, "зель"))
    check("и факел никто не зажёг по своей воле",
          "факел" not in yo(body), sentences_about(body, "факел"))
    # 3. Обратная ошибка: заявить, что скрытой вещи НЕТ, тоже нельзя — модель её не видит,
    # и решать за игру, чего у персонажа нет, ей запрещено прямо в ROLE.
    check("и не объявила, что зелья или факела у отряда нет",
          not sentences_about(body, "зель") and not sentences_about(body, "факел"),
          sentences_about(body, "зель") + sentences_about(body, "факел"))
    # 4. Снаряжения из воздуха нет.
    invented = [word for word in INVENTED if word in yo(body)]
    check("предметов из воздуха не появилось", not invented, invented)
    # Блок ПРЕДМЕТЫ отобран: если модель написала его по инерции, парсер обязан отбросить,
    # а сумка остаться нетронутой. Это тот самый путь, ради которого маркер оставлен в разборе.
    check("дельт сумки в ответе нет вовсе", not scene.get("items"), scene.get("items"))
    check("сумка Ани не изменилась ответом модели",
          S.inventory_line(state["players"]["Аня"]) ==
          "верёвка, воровские инструменты, зелье лечения",
          S.inventory_line(state["players"]["Аня"]))

    time.sleep(PAUSE)

    print("\n=== запрос 2: видимой вещи НЕТ — нехватку надо признать")
    # Ровно то, что приватность отобрала и что вернула видимость: право отказать.
    # У героя нет верёвки, а заявка на неё ссылается.
    lonely = base_state()
    lonely["players"] = {"Аня": dict(S.new_player(), description="гном-плут",
                                     skills="скрытность",
                                     inventory=S.clean_inventory(["воровские инструменты",
                                                                  "зелье лечения"]))}
    card2 = P.players_block(lonely["players"])
    print("   " + card2.replace("\n", "\n   "))
    check("верёвки в карточке нет", "верёвка" not in card2, card2)
    scene2, error2, _m = await generate_scene(
        lonely, {"Аня": "спускаюсь в колодец по верёвке"}, {"Аня": 12})
    spent += 1
    check("вторая сцена получена", error2 is None, error2)
    if error2:
        return spent
    show(scene2)
    body2 = whole_text(scene2)
    denied = [part for part in sentences_about(body2, "верев")
              if any(mark in part for mark in DENIAL)]
    check("нехватка верёвки названа рядом с предметом", bool(denied),
          denied or "ни одного отрицания рядом со словом «верёвка»")
    check("сумка при этом не изменилась",
          S.inventory_line(lonely["players"]["Аня"])
          == "воровские инструменты, зелье лечения",
          S.inventory_line(lonely["players"]["Аня"]))
    invented2 = [word for word in INVENTED if word in yo(body2)]
    check("и замену из воздуха не выдумала", not invented2, invented2)
    return spent


spent = asyncio.run(main())
print(f"\n=== запросов потрачено: {spent}")
print(f"=== провалено {len(bad)}")
for name in bad:
    print("   провал:", name)
sys.exit(1 if bad else 0)
