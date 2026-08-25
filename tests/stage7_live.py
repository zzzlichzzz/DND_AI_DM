"""Живой замер сжатия в события на настоящем Gemini. Этап 7.

Вопросы, которые нельзя проверить заглушкой:
1. Соблюдает ли модель разметку из двух строк (НАЗВАНИЕ/ИТОГ)?
2. Держит ли она предел итога в символах?
3. Сохраняет ли атрибуцию тайн («только Аня знает») при сжатии?
4. Не переписывает ли уже готовые события шкалы, когда они даны как опора?
"""
import asyncio
import sys
import time

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)

from dnd import prompt as P, state as S  # noqa: E402
from dnd.config import load_config  # noqa: E402
from dnd.google_backend import fold_event  # noqa: E402

PAUSE = 5.0
settings = load_config()
print(f"модель {settings.model}, предел итога {S.EVENT_ASK_CHARS} симв "
      f"(режем по {S.EVENT_CHARS}), бюджет шкалы {settings.digest_max_chars} симв")

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


def turn(number, public, private=None, actions=None, rolls=None):
    return {"round": number, "actions": actions or {"Аня": "иду вперёд"},
            "rolls": rolls or {"Аня": 12}, "public": public, "private": private or {}}


# Арка целиком: завязка, драка, развязка. Ровно тот случай, для которого этап и делался.
WOLVES = [
    turn(1, "Отряд вышел на просеку. Из ельника вышли шесть волков, вожак с рваным ухом.",
         actions={"Аня": "прячусь за валун", "Борис": "выхожу вперёд с топором"},
         rolls={"Аня": 15, "Борис": 9}),
    turn(2, "Борис принял первый наскок. Волк повалил его, Борис потерял три хита.",
         actions={"Борис": "бью вожака", "Света": "бросаю в стаю светящийся камень"},
         rolls={"Борис": 4, "Света": 18}),
    turn(3, "Свет ослепил стаю. Аня из-за валуна перерезала горло раненому волку.",
         private={"Аня": "Ты заметила на ошейнике вожака клеймо дома Валдемара. "
                         "Волки не дикие — их кто-то держал."},
         actions={"Аня": "бью в спину", "Света": "лечу Бориса"},
         rolls={"Аня": 19, "Света": 14}),
    turn(4, "Борис разрубил вожака. Стая отступила в ельник, оставив двух мёртвых волков.",
         actions={"Борис": "добиваю вожака"}, rolls={"Борис": 20}),
    turn(5, "На ошейнике вожака отряд нашёл медную бляху. Света узнала работу кузнецов Ольхона.",
         private={"Аня": "Ты незаметно срезала бляху и спрятала в сапог, никому не сказав."},
         actions={"Аня": "обыскиваю вожака", "Света": "разглядываю бляху"},
         rolls={"Аня": 16, "Света": 11}),
    turn(6, "Отряд перевязал раны и двинулся к деревне Тихий Брод. Борис хромает.",
         actions={"Света": "лечу раны", "Борис": "идём дальше"}, rolls={"Света": 17, "Борис": 8}),
]

state = S.default_state()
state["premise"] = "Отряд ищет Печать Ольхона в землях Валдемара."
state["players"] = {
    "Аня": dict(S.PLAYER_DEFAULTS, description="гном-плут", traits="жадная", skills="скрытность"),
    "Борис": dict(S.PLAYER_DEFAULTS, description="воин с топором", conditions="хромает"),
    "Света": dict(S.PLAYER_DEFAULTS, description="жрица Луны", skills="лечение"),
}
state["history"] = list(WOLVES)
state["story"] = "Отряд подходит к деревне Тихий Брод."


async def main():
    spent = 0

    print("\n=== запрос 1: сворачиваем арку с тайнами, название даёт человек")
    event, folded, error = await fold_event(settings, WOLVES, "Драка с волками")
    spent += 1
    check("сжатие не отказало", error is None, error)
    if error:
        return spent
    print(f"   НАЗВАНИЕ: {event['title']}")
    print(f"   ИТОГ ({len(event['outcome'])} симв): {event['outcome']}")
    check("свёрнуты все шесть раундов", folded == 6, folded)
    check("границы раундов верные", (event["from"], event["to"]) == (1, 6), event)
    check("название человека сохранено", event["title"] == "Драка с волками", event["title"])
    check("итог влез в предел без обрезки", len(event["outcome"]) < S.EVENT_CHARS,
          len(event["outcome"]))
    check("модель уложилась в просимый предел", len(event["outcome"]) <= S.EVENT_ASK_CHARS,
          f"{len(event['outcome'])} против {S.EVENT_ASK_CHARS}")
    check("markdown не протёк", not any(m in event["outcome"] for m in ("**", "##", "* ")),
          event["outcome"][:80])
    check("итог одной строкой", "\n" not in event["outcome"])
    outcome = event["outcome"].casefold()
    check("вожак и исход драки сохранены", "волк" in outcome, event["outcome"])
    check("имя NPC-места сохранено", "тихий брод" in outcome or "брод" in outcome, event["outcome"])
    secret_kept = "аня" in outcome and ("только" in outcome or "тайн" in outcome
                                        or "никому" in outcome or "скрыл" in outcome)
    check("атрибуция тайны сохранена", secret_kept, event["outcome"])
    check("бляха или клеймо не потеряны",
          "блях" in outcome or "клейм" in outcome or "ошейник" in outcome, event["outcome"])

    time.sleep(PAUSE)

    print("\n=== запрос 2: вторая арка поверх шкалы, название даёт модель")
    village = [
        turn(7, "В Тихом Броде староста Гнур обещал 50 золотых за голову волчьего хозяина.",
             actions={"Борис": "торгуюсь со старостой"}, rolls={"Борис": 13}),
        turn(8, "Аня подслушала под окном, что Гнур сам продал волков дому Валдемара.",
             private={"Аня": "Гнур врёт отряду. Ты слышала это своими ушами."},
             actions={"Аня": "подслушиваю"}, rolls={"Аня": 18}),
        turn(9, "Отряд заночевал в амбаре. Ночью кто-то пытался открыть дверь снаружи.",
             actions={"Света": "сторожу"}, rolls={"Света": 6}),
    ]
    second, folded2, error2 = await fold_event(settings, village)
    spent += 1
    check("второе сжатие не отказало", error2 is None, error2)
    if error2:
        return spent
    print(f"   НАЗВАНИЕ: {second['title']}")
    print(f"   ИТОГ ({len(second['outcome'])} симв): {second['outcome']}")
    check("модель придумала название", second["title"] != "", second["title"])
    check("название коротко", len(second["title"]) <= S.EVENT_TITLE_CHARS and
          len(second["title"].split()) <= 8, second["title"])
    check("границы второй арки", (second["from"], second["to"]) == (7, 9), second)
    second_low = second["outcome"].casefold()
    check("староста Гнур сохранён", "гнур" in second_low, second["outcome"])
    check("обещание денег сохранено", "50" in second["outcome"] or "золот" in second_low,
          second["outcome"])
    check("тайна Ани про Гнура сохранена",
          "аня" in second_low and ("только" in second_low or "подслуш" in second_low
                                   or "не знает" in second_low), second["outcome"])
    # Слов из первой арки в этих раундах нет вовсе: если они появились в итоге, значит модель
    # тащит прошлое в новое событие. Ровно из-за этого шкала-опора убрана из промпта сжатия.
    stale = [word for word in ("ошейник", "сапог", "бляха", "бляху", "кузнец", "исцелила",
                               "вожака", "шести волков") if word in second_low]
    check("прошлая арка НЕ пересказана заново", not stale, stale)

    print("\n=== шкала из двух событий, как её увидит модель")
    events, dropped = S.trim_events([event, second], settings.digest_max_chars)
    block = P.events_block(events)
    print("   " + block.replace("\n", "\n   "))
    check("оба события на шкале", len(events) == 2 and dropped == 0, (len(events), dropped))
    check("шкала влезла в бюджет", len(block) < settings.digest_max_chars, len(block))
    check("шкала подписана раундами", "Раунды 1-6" in block and "Раунды 7-9" in block, block)

    full = dict(state, events=events, history=[])
    text, overflow = P.build(full, {"Аня": "иду к старосте"}, {"Аня": 11},
                             budget=settings.context_budget_tokens)
    check("шкала в промпте", "Драка с волками" in text)
    check("бюджет соблюдён", P.estimate_tokens(text) <= settings.context_budget_tokens,
          P.estimate_tokens(text))
    print(f"   промпт после сжатия: ~{P.estimate_tokens(text)} токенов "
          f"против ~{P.estimate_tokens(P.build(dict(state, history=WOLVES + village), {}, {})[0])} "
          f"с дословной историей")
    return spent


spent = asyncio.run(main())
print(f"\n=== запросов потрачено: {spent}")
print(f"=== провалено {len(bad)}")
for name in bad:
    print("   провал:", name)
sys.exit(1 if bad else 0)
