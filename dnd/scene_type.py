"""Канонические типы сцены и распознавание слов модели и пользователя.

Модуль не знает о корневом сейве, сервере или промпте. Он отвечает только на
вопрос, к какому из закрытых типов относится сырое слово, включая синонимы,
уникальные префиксы и небольшие опечатки.
"""

try:
    from .text import _yo
except ImportError:
    from text import _yo


# Типы событий (этап 14). Слова нарочно непохожие друг на друга: опечатка в «бой» не
# должна проскользнуть в «торговлю». Канон — то, что лежит в состоянии и печатается
# в надстройку промпта; синонимы — то, как модель реально называет происходящее.
SCENE_TYPES = ("покой", "бой", "торговля")
DEFAULT_SCENE_TYPE = "покой"
_SCENE_SYNONYMS = {
    "бой": ("битва", "сражение", "драка", "схватка", "стычка", "нападение", "засада"),
    "торговля": ("магазин", "торговец", "купец", "лавка", "сделка", "торг", "рынок"),
    "покой": ("отдых", "привал", "лагерь", "трактир", "разговор", "сон", "дорога",
              "путь", "тишина"),
}


def _word_distance(first, second):
    """Расстояние Левенштейна для опечаток в слове типа. Локальная копия: state.py
    не импортирует parse (парсер — про ответы модели, здесь — нормализация данных)."""
    if first == second:
        return 0
    previous = list(range(len(second) + 1))
    for index, left in enumerate(first, 1):
        current = [index]
        for position, right in enumerate(second, 1):
            current.append(min(previous[position] + 1, current[position - 1] + 1,
                               previous[position - 1] + (left != right)))
        previous = current
    return previous[-1]


def correct_scene_type(raw):
    """Приводит сырой ответ модели к каноническому типу или None.

    Лестница признания — та же, что у имён игроков: точное слово, синоним, уникальный
    префикс (от трёх букв), опечатка до двух правок с совпадающей первой буквой. Модель
    пишет «сражение» и «нападение», но должна получить ровно тот тип, ради которого
    существует надстройка промпта; нераспознанное — None, и сервер оставит прежний тип.

    None НЕ значит «ошибка»: это «я не понял, а гадать нельзя» — неправильное признание
    дало бы сцене чужой формат.
    """
    word = _yo(str(raw or "")).strip().strip(".,!?:;-_— ")
    if not word:
        return None
    if word in SCENE_TYPES:
        return word
    for canonical in SCENE_TYPES:
        if word in (_yo(item) for item in _SCENE_SYNONYMS[canonical]):
            return canonical
    matches = [item for item in SCENE_TYPES
               if len(word) >= 3 and item.startswith(word)]
    if len(matches) == 1:
        return matches[0]
    for canonical in SCENE_TYPES:
        candidates = [canonical] + [ _yo(item) for item in _SCENE_SYNONYMS[canonical]]
        for candidate in candidates:
            if word[0] == candidate[0] and _word_distance(word, candidate) <= 2:
                return canonical
    return None
