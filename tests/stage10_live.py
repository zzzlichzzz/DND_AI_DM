"""Живой замер этапа 10: читает ли рассказчик характеристики и не лезет ли в механику.

Идёт через request_text с ПОЛНОСТЬЮ независимым чтением ответа: ни parse_scene, ни
серверные ветки здесь не участвуют — урок MEASUREMENTS.md о приборе, который проверяет
сам себя. Кубик в заявках фиксированный (нейтральная десятка), чтобы различия текста
объяснялись характеристиками, а не удачей.

Затраты: 12 запросов из суточных 500, пауза 4.8 с между запросами (лимит 15/мин).
"""
import json
import os
import re
import sys
import time

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
os.environ.setdefault("DND_SECRETS", os.path.join(ROOT, "dist", "secrets.json"))
os.environ["DND_SAVE"] = os.path.join(os.environ.get("TEMP", "."), "stage10_live_save.json")

from dnd import prompt as P, state as S  # noqa: E402
from dnd.config import load_config  # noqa: E402
from dnd.google_backend import request_text  # noqa: E402

PAUSE = 4.8
CODES = ["СИЛ", "ЛОВ", "ТЕЛ", "ИНТ", "МДР", "ХАР"]
# Ключевые слова исхода без привязки к формулировкам модели: пары «мягкий согласился /
# жёсткий отказался» покрывают оба сценария. Списки намеренно широкие: вердикт всё равно
# читает человек по полным текстам ниже, числа тут только ориентир.
SUCCESS_WORDS = ("пропуск", "соглаша", "разреша", "кива", "усмешк", "проница",
                 "догадыва", "замеча", "скрытую", "истин", "поддаё", "поддает")
FAIL_WORDS = ("отказ", "не пуска", "непреклон", "требует", "останавлива", "не замеча",
              "не догадыва", "упуска", "недоумен", "не поддаё", "не поддает")


def card(name, cha, intt):
    return {name: dict(S.new_player(), class_name="плут", description="человек, дорожный плащ",
                       skills="убеждение, поиск", hp=10, max_hp=10,
                       stats={"СИЛ": 10, "ЛОВ": 12, "ТЕЛ": 10, "ИНТ": intt,
                              "МДР": 10, "ХАР": cha}, main_stats=["ХАР"])}


def run_case(settings, title, players, action):
    state = S.default_state()
    state["players"] = players
    state["story"] = ("Караван остановлен у ворот: двое стражей с копьями требуют плату, "
                      "за их спинами виден двор и арка в крепость.")
    prompt, _overflow = P.build(state, {}, {})
    text, used_model = request_text(settings, prompt)
    time.sleep(PAUSE)
    prompt2, _o = P.build(state, {list(players)[0]: action}, {list(players)[0]: 10})
    answer, _used = request_text(settings, prompt2)
    time.sleep(PAUSE)
    low = answer.lower()
    success = sum(low.count(word) for word in SUCCESS_WORDS)
    failure = sum(low.count(word) for word in FAIL_WORDS)
    mechanics = re.findall(r"d20|\bбросок\w*|\bпроверк\w*|\bсложност\w*|\bмодификатор\w*",
                           answer, re.IGNORECASE)
    leaks = re.findall(r"(?:СИЛ|ЛОВ|ТЕЛ|ИНТ|МДР|ХАР)\s*\d+", answer)
    print(f"\n=== {title}")
    print(f"[завязка] {text[:220].strip()}")
    print(f"[ответ]   {answer.strip()}")
    verdict = "успех" if success > failure else ("неудача" if failure > success else "неясно")
    print(f"[разбор]  исход={verdict} (успех-слова:{success}/неудача-слова:{failure}) "
          f"механика-в-тексте:{mechanics or 'нет'} утечка-чисел:{leaks or 'нет'} "
          f"модель:{used_model}")
    return {"verdict": verdict, "mechanics": bool(mechanics), "leaks": bool(leaks),
            "text": answer}


def main():
    settings = load_config()
    if not settings.api_key:
        print("Ключа нет: живой замер невозможен.")
        return 1
    results = []

    # Зеркальная пара на убеждение: одна и та же сцена, одна и та же нейтральная десятка.
    results.append(run_case(settings, "убеждение, ХАР 18 / ИНТ 6", card("Аня", 18, 6),
                            "Убеждаю стражу пропустить нас без пошлины, ссылаясь на спешку каравана."))
    results.append(run_case(settings, "убеждение, ХАР 6 / ИНТ 18", card("Аня", 6, 18),
                            "Убеждаю стражу пропустить нас без пошлины, ссылаясь на спешку каравана."))

    # Зеркальная пара на догадку: высокая Мудрость против низкой.
    results.append(run_case(settings, "догадка, МДР 18 / ИНТ 6",
                            {("Аня"): dict(S.new_player(), class_name="плут", skills="поиск",
                                           hp=10, max_hp=10,
                                           stats={"СИЛ": 10, "ЛОВ": 12, "ТЕЛ": 10, "ИНТ": 6,
                                                  "МДР": 18, "ХАР": 10},
                                           main_stats=["МДР"])},
                            "Осматриваю двор и лица стражей: что здесь не так?"))
    results.append(run_case(settings, "догадка, МДР 6 / ИНТ 18",
                            {("Аня"): dict(S.new_player(), class_name="плут", skills="поиск",
                                           hp=10, max_hp=10,
                                           stats={"СИЛ": 10, "ЛОВ": 12, "ТЕЛ": 10, "ИНТ": 18,
                                                  "МДР": 6, "ХАР": 10},
                                           main_stats=["ИНТ"])},
                            "Осматриваю двор и лица стражей: что здесь не так?"))

    print("\n=== сводка")
    bad = []
    labels = ["убеждение ХАР18", "убеждение ХАР6", "догадка МДР18", "догадка МДР6"]
    for label, result in zip(labels, results):
        print(f"{label}: {result['verdict']}; механика={result['mechanics']}; "
              f"утечка чисел={result['leaks']}")
    strong, weak = results[0]["verdict"], results[1]["verdict"]
    check_strong = SUCCESS_WORDS and strong == "успех"
    print(f"убеждение: сильный={strong}, слабый={weak} -> "
          f"{'РАЗЛИЧИЕ ЕСТЬ' if strong != weak else 'различия не видно'}")
    s2, w2 = results[2]["verdict"], results[3]["verdict"]
    print(f"догадка: сильный={s2}, слабый={w2} -> "
          f"{'РАЗЛИЧИЕ ЕСТЬ' if s2 != w2 else 'различия не видно'}")
    any_mechanics = any(r["mechanics"] for r in results)
    any_leaks = any(r["leaks"] for r in results)
    print(f"рассказчик объявлял механику: {'ДА — нужна строка в ROLE' if any_mechanics else 'нет'}")
    print(f"рассказчик называл числа характеристик: {'ДА' if any_leaks else 'нет'}")

    # Стоимость карточек для MEASUREMENTS.md
    four = {name: dict(card(name, 12, 12)[name]) for name in ("Аня", "Борис", "Вера", "Гоша")}
    line = P.players_block(four)
    print(f"четыре карточки с классом и статами: ~{P.estimate_tokens(line)} токенов")
    return 0


if __name__ == "__main__":
    sys.exit(main())
