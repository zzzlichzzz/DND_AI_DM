import json
import os
import sys
from pathlib import Path
from typing import NamedTuple


def _root():
    """Каталог, рядом с которым лежат secrets.json и save.json.

    В собранном exe __file__ указывает во временную папку распаковки, поэтому
    ориентируемся на сам исполняемый файл — иначе ключ не найдётся,
    а сохранение уйдёт в temp и потеряется при выходе.
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


ROOT = _root()
# Пути можно переопределить: удобно, когда ключ держат вне папки игры,
# или когда игра стоит в каталоге без прав на запись.
STATE_FILE = Path(os.getenv("DND_SAVE") or (ROOT / "save.json"))
SECRETS_FILE = Path(os.getenv("DND_SECRETS") or (ROOT / "secrets.json"))

# Проверено на живом API: gemma-4-26b-a4b-it и gemma-4-31b-it выдают пересказ промпта
# по-английски вместо сцены и думают 25 секунд. gemini-2.5-* сняты с обслуживания (404).
# gemini-3.1-flash-lite: 5/5 успешных запросов, 2 секунды, чистая русская проза.
DEFAULT_MODEL = "gemini-3.1-flash-lite"
# Лимит бесплатного тира считается отдельно для каждой модели, а 503 "high demand"
# у популярных моделей ловится регулярно. При 429/503/404 сервер идёт по цепочке дальше.
#
# В цепочке ТОЛЬКО lite-модели (этап 27, решение пользователя: «модели flash стоит убрать
# из списка, проблема у них в том что они постоянно заняты, а flash lite оставить»).
# Живая партия встала на минуту с лишним именно на них: обычная flash отвечала 503, каждая
# попытка ждала свой таймаут, и раунд висел, пока цепочка доходила до конца. Держать в
# запасе модель, которая почти всегда занята, — это не запас, а гарантированная задержка.
DEFAULT_FALLBACKS = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite-preview"]
# Модель для БОЕВЫХ запросов: ходы противников и построение поля (решение пользователя —
# «3.5 flash lite основным для боевого а так же для построения локаций»). Внешний замер
# дал ей 100/100 против 97/100 у основной, а в бою цена ошибки выше: там модель не
# рассказывает, а решает, куда шагнуть и как выглядит место.
#
# Пустая строка = «та же, что основная»: так настройку можно погасить, не выясняя,
# какое имя модели подставить вместо неё.
DEFAULT_BATTLE_MODEL = "gemini-3.5-flash-lite"
# Системный DNS отдаёт NXDOMAIN на домен Gemini, а прямой выход Google блокирует по гео.
# DoH-анлокер решает и то, и другое. Пустая строка = только системный DNS.
DEFAULT_DOH = "https://xbox-dns.ru/dns-query"
# 700 токенов целиком уходили в размышления модели, до сцены не доходило ничего.
# С этапа 3 ответ состоит из общего блока, личных блоков и вариантов действий, поэтому
# при трёх игроках 2500 становилось тесно. Потолок ничего не стоит: это лимит, не резерв.
DEFAULT_MAX_TOKENS = 3500
DEFAULT_TEMPERATURE = 0.8
# Контекст модели 1 048 576 токенов, но минутный лимит тира считает ВХОДНЫЕ токены,
# поэтому раздувать промпт незачем. 16000 — это ~60 раундов дословной истории,
# при калибровке 2.4 символа на токен для русского текста.
DEFAULT_CONTEXT_BUDGET = 16000
# Предохранитель: сколько ходов максимум идёт в промпт дословно.
DEFAULT_HISTORY_TURNS = 40
# Сжатое прошлое не должно расти без предела. С этапа 7 это бюджет всей временной шкалы
# событий, а не длина одного конспекта. Имя ключа оставлено прежним намеренно: новое поле
# в secrets.json пришлось бы дописывать вручную в каждой уже существующей установке.
DEFAULT_DIGEST_CHARS = 3000
# Сколько ждать ОДИН ответ модели, секунды (этап 27). Раньше здесь ничего не было, а
# в сетевом слое стояло 90 на попытку — и живая партия встала на минуту с лишним: три
# попытки на каждый из двух адресов, потом следующая модель цепочки, и так пять раз.
# Замер живых прогонов: проза приходит за ~2 с, боевой раунд за 5-15 с, построение
# карты с бюджетом 3072 — до 25 с. Тридцать секунд — это «модель молчит», а не «думает».
DEFAULT_REQUEST_TIMEOUT = 30
# Сколько ждать раунд ЦЕЛИКОМ: все попытки, все адреса и вся цепочка моделей. Дедлайн
# абсолютный и общий, потому что дефект был именно в перемножении лимитов, а не в одном
# из них. Раунд, не уложившийся сюда, честно объявляется неудавшимся: заявки возвращаются
# в очередь, и игрок жмёт ещё раз, а не смотрит в замерший экран.
DEFAULT_ROUND_TIMEOUT = 75


class Settings(NamedTuple):
    api_key: str
    model: str
    fallback_models: list
    doh_endpoint: str
    max_output_tokens: int
    temperature: float
    context_budget_tokens: int
    history_turns: int
    digest_max_chars: int
    # Модель боевых запросов. Пустая строка = основная. Поле стоит последним и со
    # значением по умолчанию намеренно: старые сейвы и вызовы `_replace` не должны
    # ломаться от нового поля.
    battle_model: str = ""
    # Тайминги генерации (этап 27). Тоже с умолчаниями и в конце — по той же причине:
    # тестовые наборы собирают Settings позиционно.
    request_timeout: int = DEFAULT_REQUEST_TIMEOUT
    round_timeout: int = DEFAULT_ROUND_TIMEOUT


def _read_secrets():
    if not SECRETS_FILE.exists():
        return {}
    try:
        data = json.loads(SECRETS_FILE.read_text(encoding="utf-8"))
    except (ValueError, OSError) as error:
        print(f"secrets.json не прочитан ({error}); беру значения по умолчанию")
        return {}
    return data if isinstance(data, dict) else {}


def _number(value, default, cast):
    try:
        return cast(value)
    except (TypeError, ValueError):
        return default


def _model_list(value, default):
    if isinstance(value, str):
        value = [part.strip() for part in value.split(",")]
    if not isinstance(value, list):
        return list(default)
    models = [str(item).strip() for item in value if str(item).strip()]
    return models or list(default)


def load_config():
    secrets = _read_secrets()
    api_key = os.getenv("GOOGLE_API_KEY") or secrets.get("google_api_key") or ""
    model = os.getenv("GOOGLE_MODEL") or secrets.get("google_model") or DEFAULT_MODEL
    fallback_value = os.getenv("GOOGLE_FALLBACK_MODELS") or secrets.get("fallback_models", DEFAULT_FALLBACKS)
    battle_model = (os.getenv("DND_BATTLE_MODEL")
                    or secrets.get("battle_model", DEFAULT_BATTLE_MODEL) or "").strip()
    doh = os.getenv("DND_DOH", secrets.get("doh_endpoint", DEFAULT_DOH))
    return Settings(
        api_key=api_key,
        model=model,
        fallback_models=_model_list(fallback_value, DEFAULT_FALLBACKS),
        doh_endpoint="" if doh in (None, "none", "off") else doh,
        max_output_tokens=_number(secrets.get("max_output_tokens", DEFAULT_MAX_TOKENS), DEFAULT_MAX_TOKENS, int),
        temperature=_number(secrets.get("temperature", DEFAULT_TEMPERATURE), DEFAULT_TEMPERATURE, float),
        context_budget_tokens=max(1000, _number(os.getenv("DND_CONTEXT_BUDGET")
                                                or secrets.get("context_budget_tokens", DEFAULT_CONTEXT_BUDGET),
                                                DEFAULT_CONTEXT_BUDGET, int)),
        history_turns=max(0, _number(secrets.get("history_turns", DEFAULT_HISTORY_TURNS),
                                     DEFAULT_HISTORY_TURNS, int)),
        digest_max_chars=max(300, _number(secrets.get("digest_max_chars", DEFAULT_DIGEST_CHARS),
                                          DEFAULT_DIGEST_CHARS, int)),
        battle_model=battle_model,
        # Минимумы, а не просто числа: таймаут в одну секунду сделал бы игру
        # неработающей, и «настроил и забыл» здесь опаснее лишней задержки.
        request_timeout=max(5, _number(os.getenv("DND_REQUEST_TIMEOUT")
                                       or secrets.get("request_timeout", DEFAULT_REQUEST_TIMEOUT),
                                       DEFAULT_REQUEST_TIMEOUT, int)),
        round_timeout=max(15, _number(os.getenv("DND_ROUND_TIMEOUT")
                                      or secrets.get("round_timeout", DEFAULT_ROUND_TIMEOUT),
                                      DEFAULT_ROUND_TIMEOUT, int)),
    )
