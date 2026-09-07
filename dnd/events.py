"""Временная шкала событий и миграция старого прозаического конспекта."""

try:
    from .text import EVENT_TITLE_CHARS, _round_number
except ImportError:
    from text import EVENT_TITLE_CHARS, _round_number


# Временная шкала событий — замена прозаического конспекта (этап 7). Штучный предел здесь
# страховочный: настоящий ограничитель — общий бюджет шкалы в символах, он живёт в настройках
# (digest_max_chars) и применяется в trim_events, потому что state.py настроек не видит.
EVENTS_LIMIT = 30
# Предел на итог одного события. Модель просят уложиться в EVENT_ASK_CHARS, а обрезаем по
# этому, с запасом: обрезка рубит фразу посередине, и запас нужен, чтобы это было редкостью.
EVENT_CHARS = 500
EVENT_ASK_CHARS = 400


def clean_events(entries):
    """Проверяет и приводит события к схеме {title, outcome, from, to}.

    Границы раундов — плоские числа, а не пара в списке: проверять одно поле проще,
    чем список из двух элементов, который битый сейв может прислать любой длины.

    Итог сворачивается в одну строку: шкала уходит в промпт целиком, и переводы строк
    внутри события мешали бы отличать одно событие от другого.
    """
    if not isinstance(entries, list):
        return []
    clean = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        outcome = entry.get("outcome")
        if not isinstance(outcome, str) or not outcome.strip():
            continue
        title = entry.get("title")
        clean.append({"title": " ".join(title.split())[:EVENT_TITLE_CHARS]
                               if isinstance(title, str) else "",
                      "outcome": " ".join(outcome.split())[:EVENT_CHARS],
                      "from": _round_number(entry.get("from")),
                      "to": _round_number(entry.get("to"))})
    return clean[-EVENTS_LIMIT:]


def trim_events(entries, limit_chars):
    """Держит шкалу в бюджете символов: лишнее выпадает с самого старого конца.

    Возвращает (события, сколько выпало).

    Последнее событие не выпадает никогда, даже если одно оно длиннее бюджета. Иначе
    длинный итог свежей арки обнулял бы всю шкалу целиком — тихая потеря всего прошлого
    вместо потери самого древнего.
    """
    events = clean_events(entries)
    limit = max(EVENT_CHARS, limit_chars)
    total = sum(len(item["title"]) + len(item["outcome"]) for item in events)
    dropped = 0
    while len(events) > 1 and total > limit:
        gone = events.pop(0)
        total -= len(gone["title"]) + len(gone["outcome"])
        dropped += 1
    return events, dropped


def _migrate_digest(state):
    """Старый прозаический конспект становится первым событием шкалы.

    До этапа 7 всё сжатое прошлое лежало одной строкой в digest. Выбросить её значит
    потерять начало чужой партии при обновлении, поэтому она въезжает на шкалу как
    событие без границ раундов: настоящих границ у неё никогда и не было.
    """
    legacy = state.pop("digest", "")
    if isinstance(legacy, str) and legacy.strip():
        state["events"] = [{"title": "Ранее", "outcome": legacy, "from": 0, "to": 0}] \
                          + (state["events"] if isinstance(state.get("events"), list) else [])
