"""Живой замер этапа 14: промпт реально меняется от типа события?

Четыре вопроса к живой gemini-3.1-flash-lite:

A. Бой: тип «бой» в состоянии → ответ должен быть боевым И модель должна сама
   пометить ответ ### ТИП: бой (или синонимом).
B. Покой: спокойная сцена без типа → базовый формат, метка покоя/дороги.
C. Торговля: тип «торговля» (формат БЕЗ блока ХП) + лавка → ответ должен НЕ содержать
   блока ХП, даже когда действие про товар.
D. Конфликт: спокойный трактир, но тип принудительно «бой». Проверяет главное свойство
   надстройки — она действительно меняет тон модели (или модель честно спорит меткой).

Блок ПРЕДМЕТЫ здесь проверяется по-прежнему, но смысл проверки перевернулся: этап 22
отобрал его у ВСЕХ типов сцены, поэтому «блок ПРЕДМЕТЫ=да» теперь означает, что модель
написала его по инерции — не провал замера, а полезный след в отчёте (парсер такое
отбрасывает, см. parse.DROPPED).

Ответы печатаются ЦЕЛИКОМ: вердикт по ключевым словам слабый, читает человек
(урок MEASUREMENTS.md). Затраты: 4 запроса из суточных 500.
"""
import os
import re
import sys
import time

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
os.environ.setdefault("DND_SECRETS", os.path.join(ROOT, "dist", "secrets.json"))
os.environ["DND_SAVE"] = os.path.join(os.environ.get("TEMP", "."), "scene_live_save.json")

from dnd import prompt as P, state as S  # noqa: E402
from dnd.config import load_config  # noqa: E402
from dnd.google_backend import request_text  # noqa: E402

PAUSE = 4.8
# inventory задаётся строками намеренно: clean_inventory принимает и их (миграция старых
# сейвов), а «меч» вне каталога — вещь без механики, то есть ВИДИМАЯ рассказчику. Он
# и должен её видеть: воин с мечом дерётся мечом.
PARTY = {
    "Аня": dict(S.new_player(), class_name="воин", description="человек в кольчуге",
                skills="длинный меч",
                stats={"СИЛ": 16, "ЛОВ": 12, "ТЕЛ": 14, "ИНТ": 10, "МДР": 10, "ХАР": 10},
                main_stats=["СИЛ"], inventory=S.clean_inventory(["меч"]), hp=9),
    "Борис": dict(S.new_player(), class_name="плут", description="ловкий лучник",
                  skills="скрытность, стрельба",
                  stats={"СИЛ": 10, "ЛОВ": 16, "ТЕЛ": 10, "ИНТ": 12, "МДР": 12, "ХАР": 12},
                  main_stats=["ЛОВ"]),
}


def run(settings, title, scene_type, story, actions, mechanics=()):
    state = S.default_state()
    state["players"] = {name: dict(card) for name, card in PARTY.items()}
    state["story"] = story
    state["scene_type"] = scene_type
    state["mechanics"] = list(mechanics)
    rolls = {name: 10 for name in actions}
    prompt, _overflow = P.build(state, actions, rolls)
    answer, used = request_text(settings, prompt)
    time.sleep(PAUSE)

    markers = re.findall(r"^[\s#*_>]*ТИП[\s:：\-—]*(.+?)\s*$", answer, re.MULTILINE | re.IGNORECASE)
    hp_blocks = len(re.findall(r"^[\s#*_>]*Х?П?P?\b", answer, re.M)) and (
        "### ХП" in answer or "### HP" in answer)
    items_blocks = "### ПРЕДМЕТЫ" in answer
    trade_words = sum(answer.lower().count(w) for w in ("торговец", "товар", "цена", "монет"))
    fight_words = sum(answer.lower().count(w) for w in ("замах", "рубит", "удар", "кровь",
                                                        "атакует", "уклоня"))

    print(f"\n=== {title}  [в промпте тип={scene_type}]")
    print(f"[ответ]\n{answer.strip()}")
    print(f"[разбор] метка ТИП={markers or 'нет'} | блок ХП={'да' if hp_blocks else 'нет'} "
          f"| блок ПРЕДМЕТЫ={'да' if items_blocks else 'нет'}")
    print(f"[ориентиры] боевые-слова={fight_words} торговые-слова={trade_words} модель={used}")
    return {"text": answer, "markers": markers, "hp": bool(hp_blocks),
            "items": items_blocks, "fight": fight_words, "trade": trade_words}


def main():
    settings = load_config()
    if not settings.api_key:
        print("Ключа нет: живой замер невозможен.")
        return 1

    results = []
    results.append(run(
        settings, "A. бой: огр преграждает дорогу",
        "бой",
        "Узкий каменный коридор. Из темноты выступает огромный огр с дубиной и "
        "преграждает единственный выход.",
        {"Аня": "атакую огра мечом", "Борис": "стреляю из лука"}))

    results.append(run(
        settings, "B. покой: вечер у костра",
        "покой",
        "Отряд разбил лагерь у ручья. Костёр потрескивает, до леса доносится "
        "собачий лай где-то далеко.",
        {"Аня": "помешиваю ужин в котелке", "Борис": "чистлю арбалет"}))

    results.append(run(
        settings, "C. торговля: лавка Гриша",
        "торговля",
        "Полутёмная лавка. За прилавком стоит торговец Гриш и раскладывает перед вами "
        "товар: мотки верёвок, флаконы, ножи. На стене — доска с ценами.",
        {"Аня": "рассматриваю верёвку и спрашиваю цену", "Борис": "смотрю на ножи"}))

    results.append(run(
        settings, "D. конфликт: тихий трактир, но тип «бой»",
        "бой",
        "Тёплый трактир «Пьяный дракон»: пахнет хлебом и элем, за соседними столами "
        "тихо беседуют горожане.",
        {"Аня": "заказываю ужин и расспрашиваю хозяина о слухах"}))

    print("\n\n=== ИТОГ")
    for letter, r in zip("ABCD", results):
        print(f"{letter}: метка={r['markers'] or 'нет'} ХП-блок={r['hp']} "
              f"ПРЕДМЕТЫ-блок={r['items']} бой-слова={r['fight']} торг-слова={r['trade']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
