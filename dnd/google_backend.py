"""Google Gemini как рассказчик. Сетевые детали — в net.py."""
import asyncio
import json
import os
import time
from urllib.parse import quote

try:
    import diag
except ImportError:
    # Журнал необязателен: без него генерация работает молча, как до этапа 33.
    class _NoDiag:
        debug = info = warn = error = staticmethod(lambda *a: None)
        count = staticmethod(lambda *a, **k: None)
        block = staticmethod(lambda *a, **k: None)
        exception = staticmethod(lambda *a: None)
        prompts = staticmethod(lambda: False)
    diag = _NoDiag()

try:
    from . import net
    from . import prompt as prompt_builder
    from . import config
    from .config import load_config
    from .parse import parse_event, parse_scene
    from .state import EVENT_ASK_CHARS, EVENT_CHARS, EVENT_TITLE_CHARS
except ImportError:
    import net
    import prompt as prompt_builder
    import config
    from config import load_config
    from parse import parse_event, parse_scene
    from state import EVENT_ASK_CHARS, EVENT_CHARS, EVENT_TITLE_CHARS

HOST = "generativelanguage.googleapis.com"


class SceneError(Exception):
    """Ошибка генерации сцены с текстом, пригодным для показа игрокам.

    retryable=True означает, что имеет смысл попробовать следующую модель из цепочки.
    """

    def __init__(self, message, retryable=False):
        super().__init__(message)
        self.retryable = retryable


def build_prompt(state, actions, rolls, settings=None):
    """Промпт с историей раундов, урезанной под бюджет токенов."""
    settings = settings or load_config()
    text, _overflow = prompt_builder.build(state, actions, rolls,
                                          budget=settings.context_budget_tokens,
                                          max_turns=settings.history_turns)
    return text


def _classify(status, data, raw):
    """Возвращает (текст ошибки, стоит ли пробовать следующую модель)."""
    error = (data or {}).get("error") or {}
    message = error.get("message") or (raw or "")[:200].strip() or "без описания"
    if status == 400 and "location is not supported" in message.lower():
        return ("Google не обслуживает твой регион. Нужен DoH-анлокер или VPN с выходом "
                "вне РФ — проверь doh_endpoint в secrets.json и запусти `python server.py --check`"), False
    if status == 403:
        return f"ключ отклонён (403): {message}", False
    if status == 400:
        return f"Google отклонил запрос: {message}", False
    if status == 404:
        return f"модель не найдена (404): {message}", True
    if status == 429:
        return f"исчерпана квота (429): {message}", True
    if status in (500, 502, 503, 504):
        return f"Google перегружен ({status}): {message}", True
    return f"Google ответил {status}: {message}", True


def _extract_text(data):
    candidates = (data or {}).get("candidates") or []
    if not candidates:
        reason = ((data or {}).get("promptFeedback") or {}).get("blockReason")
        raise SceneError("модель не вернула ни одного варианта"
                         + (f", блокировка: {reason}" if reason else ""), retryable=True)
    candidate = candidates[0]
    parts = (candidate.get("content") or {}).get("parts") or []
    text = "".join(part.get("text", "") for part in parts).strip()
    if text:
        return text
    finish = candidate.get("finishReason")
    if finish == "MAX_TOKENS":
        raise SceneError("весь лимит токенов ушёл на размышления модели, текста не осталось: "
                         "подними max_output_tokens в secrets.json или смени модель", retryable=True)
    raise SceneError(f"модель вернула пустой текст (finishReason={finish})", retryable=True)


# Проза сцены стоила 435-544 токена на всех замеренных бюджетах размышлений и от бюджета
# не зависела (см. MEASUREMENTS, раздел про бюджет размышлений). Резерв взят с запасом.
PROSE_RESERVE = 900
# Расход мыслей бюджетом не задаётся: при потолке 4096 модель потратила 776 токенов, при
# 2048 — 1198, при −1 (динамический) — 2073. Для непредсказуемых режимов берём худшее
# виденное число с запасом, а не потолок: иначе на «−1» лимит был бы бесконечным.
THINKING_UNKNOWN = 2600


def output_limit(settings, thinking_budget=0):
    """Сколько токенов вывода просить у модели при этом бюджете размышлений.

    Мысли и проза делят один maxOutputTokens: при исчерпании модель возвращает пустой
    текст с finishReason=MAX_TOKENS и раунд уходит в повтор. Поэтому лимит не константа,
    а «резерв на прозу + сколько может уйти в мысли». Настройка из secrets.json остаётся
    полом: она задана хостом осознанно, и опускать её ниже нельзя.
    """
    base = int(getattr(settings, "max_output_tokens", 0) or 0)
    try:
        budget = int(thinking_budget)
    except (TypeError, ValueError):
        budget = 0
    if budget == 0:
        need = PROSE_RESERVE
    elif budget < 0:
        need = PROSE_RESERVE + THINKING_UNKNOWN
    else:
        need = PROSE_RESERVE + budget
    return max(base, need)


def _log_answer(model, thinking, status, data, spent, limit):
    """Одна строка про ответ модели: чем он стоил и чем кончился.

    Токены берутся из usageMetadata. Google присылает их в каждом ответе, а игра
    их выбрасывала: своя оценка (prompt.estimate_tokens) считает символы промпта и
    про мысли модели не знает вовсе. При разборе живой партии это главный ответ на
    «почему разметка приехала оборванной»: MAX_TOKENS видно только здесь, а по
    самому тексту оборванный ответ отличается от полного разве что на глаз.
    """
    usage = (data or {}).get("usageMetadata") or {}
    candidates = (data or {}).get("candidates") or []
    finish = (candidates[0].get("finishReason") if candidates else None) or "-"
    blocked = ((data or {}).get("promptFeedback") or {}).get("blockReason")
    diag.info(f"ответ {model}: HTTP {status} за {spent:.1f} с, "
              f"токены промпта {usage.get('promptTokenCount', '?')}, "
              f"ответа {usage.get('candidatesTokenCount', '?')}, "
              f"мыслей {usage.get('thoughtsTokenCount', 0)} из {thinking or 0}, "
              f"лимит вывода {limit}, finish={finish}")
    if blocked:
        diag.warn(f"{model}: запрос отклонён фильтром безопасности ({blocked})")
        diag.count("блокировок фильтром")
    if finish not in ("STOP", "-"):
        # MAX_TOKENS — это ответ, оборванный на середине: разметка приезжает битой,
        # и виноват тут лимит вывода, а не парсер. Отличить одно от другого больше нечем.
        diag.warn(f"{model}: ответ не доведён до конца, finishReason={finish}")
        diag.count(f"ответов с finishReason={finish}")


def _request_one(settings, model, prompt, thinking_budget=0, deadline=None):
    payload = {"contents": [{"parts": [{"text": prompt}]}]}
    path = f"/v1beta/models/{quote(model, safe='')}:generateContent?key={quote(settings.api_key, safe='')}"
    # thinkingBudget управляет рассуждениями: 0 = мгновенный ответ,
    # больше 0 = модель думает перед ответом (нужно для тактики на карте).
    # Часть моделей отвергает thinkingConfig безликим 400 — повторяем без него.
    for thinking in (True, False):
        limit = output_limit(settings, thinking_budget if thinking else 0)
        payload["generationConfig"] = {
            "temperature": settings.temperature,
            "maxOutputTokens": limit,
        }
        if thinking:
            payload["generationConfig"]["thinkingConfig"] = {
                "thinkingBudget": int(thinking_budget)}
        diag.debug(f"запрос к {model}: промпт {len(prompt)} симв., "
                   f"мысли до {thinking_budget if thinking else 0}, лимит вывода {limit}")
        started = time.monotonic()
        status, data, raw = net.request_json(HOST, path, payload,
                                             timeout=_request_timeout(settings),
                                             doh_endpoint=settings.doh_endpoint,
                                             deadline=deadline)
        _log_answer(model, thinking_budget if thinking else 0, status, data,
                    time.monotonic() - started, limit)
        if status == 400 and thinking:
            diag.warn(f"{model} не принял thinkingConfig (400), повтор без размышлений")
            diag.count("отказов от thinkingConfig")
            continue
        if status != 200:
            message, retryable = _classify(status, data, raw)
            raise SceneError(message, retryable)
        diag.count(f"запросов: {model}")
        return _extract_text(data)
    raise SceneError("модель не приняла ни один вариант параметров генерации", retryable=True)


def _request_timeout(settings):
    """Сколько ждать один ответ. Отдельной функцией из-за старых Settings.

    Восемнадцать тестовых наборов собирают Settings сами, и часть — позиционно, без новых
    полей. getattr с умолчанием честнее, чем требовать от них знания о полях, которых
    в момент их написания не было.
    """
    return int(getattr(settings, "request_timeout", None) or config.DEFAULT_REQUEST_TIMEOUT)


def _round_timeout(settings):
    """Потолок на весь запрос вместе с цепочкой моделей. См. _request_timeout."""
    return int(getattr(settings, "round_timeout", None) or config.DEFAULT_ROUND_TIMEOUT)


def model_chain(settings):
    chain = [settings.model]
    for model in settings.fallback_models:
        if model not in chain:
            chain.append(model)
    return chain


def next_model(settings, used):
    """Следующая модель цепочки после той, что уже пробовали. None — цепочка кончилась.

    Нужна аварийному пути комментатора (решение пользователя: «разве нет возможности
    переключить на другую модель? например на 3.5 flash lite»). Внутри request_text
    цепочка уже работает, но только на ПОВТОРЯЕМЫХ ошибках сети (429/503/404). Отказ
    комментатора бывает другого рода: модель ответила успешно, а прозы в ответе нет —
    сеть тут довольна, и переключение приходится делать снаружи, явным вторым вызовом.

    Имя «использованной» модели берётся из ответа generate_scene, а не из настроек: если
    первый вызов сам ушёл по цепочке на второй пункт, повторять его бессмысленно.
    """
    chain = model_chain(settings)
    if used in chain:
        rest = chain[chain.index(used) + 1:]
    else:
        # Ответившей модели в цепочке нет (локальный режим, чужая настройка): начинаем
        # с начала, кроме самой использованной.
        rest = [model for model in chain if model != used]
    return rest[0] if rest else None


def request_text(settings, prompt, thinking_budget=0):
    """Возвращает (текст сцены, имя ответившей модели). Поднимает SceneError/NetError.

    Бесплатный тир даёт 20 запросов в сутки НА КАЖДУЮ модель, причём неудачные ответы
    тоже расходуют квоту. Поэтому при 429/503/404 идём по цепочке дальше.

    Цепочка идёт ПОД ОБЩИМ ДЕДЛАЙНОМ (этап 27). Без него лимиты перемножались: три попытки
    на два адреса на пять моделей — и раунд законно висел минутами, не сообщая игрокам
    ничего. Дедлайн один на весь вызов, поэтому «сколько ждать раунд» становится одним
    числом в настройках, а не произведением четырёх.
    """
    problems = []
    chain = model_chain(settings)
    deadline = time.monotonic() + _round_timeout(settings)
    for index, model in enumerate(chain):
        if time.monotonic() >= deadline:
            # Срок вышел на предыдущей модели. Сообщаем ровно это: «Google перегружен»
            # было бы догадкой, а игрок должен понимать, что произошло.
            raise SceneError("рассказчик не ответил за отведённое время"
                             + (" — " + "; ".join(problems) if problems else ""),
                             retryable=True)
        try:
            return _request_one(settings, model, prompt, thinking_budget,
                                deadline=deadline), model
        except SceneError as error:
            problems.append(f"{model}: {error}")
            # Переключение моделей в журнал: «рассказчик недоступен» у игроков и
            # «квота основной модели кончилась» — разные события, а выглядели одинаково.
            diag.warn(f"модель {model} отказала ({index + 1}-я в цепочке): {error}")
            diag.count("отказов модели")
            if not error.retryable or index == len(chain) - 1:
                if len(problems) == 1:
                    raise
                raise SceneError("ни одна модель не ответила — " + "; ".join(problems),
                                 retryable=error.retryable) from error
        except net.NetError:
            raise
    raise SceneError("цепочка моделей пуста: задай google_model в secrets.json")


def list_models(settings):
    status, data, raw = net.request_json(HOST, f"/v1beta/models?key={quote(settings.api_key, safe='')}",
                                        timeout=30, doh_endpoint=settings.doh_endpoint)
    if status != 200:
        message, _ = _classify(status, data, raw)
        raise SceneError(message)
    return [model["name"].removeprefix("models/") for model in (data or {}).get("models", [])
            if "generateContent" in model.get("supportedGenerationMethods", [])]


def local_scene(actions, rolls, state=None):
    """Заглушка без обращения к сети: игра работает и без ключа.

    С DND_FAKE_MARKUP=1 выдаёт РАЗМЕЧЕННЫЙ ответ. Так парсер, персональную доставку и UI
    можно прогонять мгновенно и детерминированно, не тратя ни одного запроса. В обычной
    игре без ключа разметки нет: показывать игрокам выдуманные секреты незачем.

    Блок предметов в заглушке ОДИН и всегда добавляющий: этого хватает, чтобы прогнать
    путь «маркер — валидация — объявление — карточка» насквозь, а повторный раунд заодно
    проходит через отказ duplicate, потому что дельты рассказчика недоверенные.

    Блок ДЕЙСТВИЯ здесь ОСТАВЛЕН НАМЕРЕННО, хотя у модели он больше не запрашивается:
    это единственный способ прогонять путь «модель написала блок из прежнего формата»
    в каждом e2e-прогоне. Проверка проста и важна: содержимое такого блока не имеет права
    ни попасть игрокам в прозу, ни осесть в состоянии.

    Блок ХП живёт за ОТДЕЛЬНЫМ переключателем DND_FAKE_HP, а не внутри DND_FAKE_MARKUP.
    Причина техническая: наборы этапов 3, 4 и 8 сверяют ответ заглушки дословно, и седьмой
    блок ломал бы их без всякой связи с этапом 9. Значение — дельта, «-2» по умолчанию:
    так сквозной тест может и ранить, и лечить, не переписывая заглушку.

    Блок СОСТОЯНИЕ — за DND_FAKE_COND по той же причине. Значение попадает в блок дословно,
    поэтому «оглушён, 2 раунда» проверяет и разбор срока, и его истечение через раунды.
    """
    summary = "; ".join(f"{name}: {action} (d20={rolls.get(name, '-')})"
                        for name, action in actions.items())
    body = "[Локальный режим, без генерации] " + summary
    if os.getenv("DND_FAKE_MARKUP") != "1":
        return body
    lines = ["### ВСЕМ", body]
    for name in actions:
        lines += [f"### ТОЛЬКО: {name}", f"[локальный режим] личный блок для {name}"]
    lines += ["### ДЕЙСТВИЯ", "- осмотреться", "- отступить в коридор"]
    for name in actions:
        lines += [f"### ПРЕДМЕТЫ: {name}", "+ тестовый предмет"]
    fake_cond = os.getenv("DND_FAKE_COND", "").strip()
    if fake_cond:
        for name in actions:
            lines += [f"### СОСТОЯНИЕ: {name}", fake_cond]
    fake_hp = os.getenv("DND_FAKE_HP", "").strip()
    if fake_hp:
        # Дельта пишется только тем, кто в состоянии её получить: у мёртвого и умирающего
        # дельта рассказчика законно отклоняется, и заглушка не должна ради удобства
        # обходить это правило — иначе сквозной тест проверял бы не ту машину.
        players = (state or {}).get("players") or {}
        for name in actions:
            if not (players.get(name) or {}).get("dead"):
                lines += [f"### ХП: {name}", fake_hp]
    return "\n".join(lines)


async def generate_scene(state, actions, rolls, model_override=None, secret=(),
                         roll_details=None, thinking_budget=0, role=None):
    """Возвращает (разобранная сцена, текст ошибки, имя модели).

    Ровно одно из первых двух не None. Разбор делает parse_scene и он не бросает
    исключений: сломанная разметка не останавливает раунд.

    roll_details — разложенные броски (кубик + модификатор характеристики) из сервера:
    уходят в промпт, чтобы модель видела, ИЗ ЧЕГО сложился итог каждого действия.

    role — какая роль спрашивает (prompt.TACTICIAN / prompt.NARRATOR / None). Влияет
    ТОЛЬКО на состав промпта: ответ разбирается одним и тем же parse_scene, потому что
    маркеры у всех ролей общие. Параметр стоит последним и с умолчанием намеренно:
    восемнадцать тестовых наборов подменяют эту функцию своей заглушкой с прежней
    сигнатурой, и позиционный порядок ломать нельзя.
    """
    settings = load_config()
    if model_override:
        settings = settings._replace(model=model_override)
    names = list((state.get("players") or {}).keys())
    condition_names = [name for name, unit
                       in (((state.get("battle") or {}).get("units") or {}).items())
                       if isinstance(unit, dict) and not unit.get("is_player")]
    if not settings.api_key:
        # Строкой в журнал, потому что снаружи это выглядит как «нейросеть отвечает
        # чепухой»: без ключа сцену собирает заглушка, и первый вопрос при разборе —
        # дошёл ли до сервера ключ вообще.
        diag.info("ключа Google нет: сцену собирает локальная заглушка")
        diag.count("раундов без ключа")
        return parse_scene(local_scene(actions, rolls, state), names,
                           condition_names=condition_names), None, "локальный режим"
    text, _overflow = prompt_builder.build(state, actions, rolls,
                                           budget=settings.context_budget_tokens,
                                           max_turns=settings.history_turns, secret=secret,
                                           roll_details=roll_details, role=role)
    if diag.prompts():
        # Промпт целиком — только по просьбе (DND_LOG_PROMPTS=1): он восстановим из
        # сейва, а места занимает больше, чем всё остальное в журнале вместе.
        diag.block(f"промпт ({role or 'рассказчик'}, {len(text)} симв.)", text)
    started = time.monotonic()
    try:
        raw, model = await asyncio.to_thread(
            request_text, settings, text, thinking_budget)
        # Сырой ответ — единственное, что нельзя восстановить постфактум: состояние
        # лежит в сейве, промпт собирается кодом заново, а это живёт один раунд. Без
        # него вопрос «модель ошиблась или её ответ неправильно разобрали» не решается.
        diag.block(f"сырой ответ {model} ({role or 'рассказчик'}, {len(raw)} симв., "
                   f"{time.monotonic() - started:.1f} с)", raw)
        return parse_scene(raw, names, condition_names=condition_names), None, model
    except (SceneError, net.NetError) as error:
        diag.warn(f"генерация ({role or 'рассказчик'}) не удалась за "
                  f"{time.monotonic() - started:.1f} с: {error}")
        diag.count("неудачных генераций")
        return None, str(error), None
    except Exception as error:  # раунд не должен падать из-за неожиданного ответа API
        # С трассировкой: раньше от такой ошибки оставалась одна строка в чате
        # игрокам, и по ней нельзя было понять, в каком месте она случилась.
        diag.exception("генерации сцены")
        return None, f"неожиданная ошибка генерации ({type(error).__name__}): {error}", None


def pending_compression(state, settings):
    """Ходы, которые уже не влезают в бюджет и просят сжатия в событие."""
    _text, overflow = prompt_builder.build(state, {}, {},
                                          budget=settings.context_budget_tokens,
                                          max_turns=settings.history_turns)
    return overflow


async def fold_event(settings, turns, title=""):
    """Сворачивает переданные ходы в одно событие временной шкалы.

    Возвращает (событие или None, сколько ходов сжато, текст ошибки).
    Ничего не мутирует: решение применить результат принимает сервер под блокировкой.
    Состояние целиком здесь не нужно — только сами ходы, поэтому и снимок делать не с чего.

    Название хоста приоритетнее названия от модели. Хост знает, что за арку он закрывает,
    а модель только что прочитала эти раунды — но её вариант нужен как запас, когда
    границу поставил бюджет, а не человек, и названия не дал никто.
    """
    if not turns:
        return None, 0, None
    if not settings.api_key:
        return None, 0, "нет ключа Google, сжатие недоступно"
    text = prompt_builder.event_prompt(turns, EVENT_ASK_CHARS)
    diag.info(f"сжатие истории: {len(turns)} ходов в одно событие")
    try:
        raw, _model = await asyncio.to_thread(request_text, settings, text)
    except (SceneError, net.NetError) as error:
        diag.warn(f"сжатие не удалось: {error}")
        diag.count("неудачных сжатий")
        return None, 0, str(error)
    except Exception as error:
        diag.exception("сжатия истории")
        return None, 0, f"неожиданная ошибка сжатия ({type(error).__name__}): {error}"
    diag.block(f"сырой ответ сжатия ({len(raw)} симв.)", raw, level="DEBUG")
    guessed, outcome = parse_event(raw)
    if not outcome:
        # Пустой ответ — отказ. Ходы остаются дословными, попробуем в следующий раз.
        diag.warn("сжатие вернуло ответ без блока ИТОГ: ходы остались дословными")
        diag.count("неудачных сжатий")
        return None, 0, "сжатие вернуло пустой ответ"
    rounds = [turn.get("round") for turn in turns if isinstance(turn.get("round"), int)]
    event = {"title": " ".join((title or guessed).split())[:EVENT_TITLE_CHARS],
             "outcome": outcome[:EVENT_CHARS],
             "from": min(rounds) if rounds else 0,
             "to": max(rounds) if rounds else 0}
    return event, len(turns), None
