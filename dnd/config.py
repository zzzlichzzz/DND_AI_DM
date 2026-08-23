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
DEFAULT_FALLBACKS = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite-preview",
                      "gemini-3-flash-preview", "gemini-3.5-flash"]
JUSTWOKER_DEFAULT_MODEL = "claude-opus-4-8"
JUSTWOKER_DEFAULT_FALLBACKS = ["claude-opus-4-8-thinking", "claude-opus-5",
                                "claude-opus-5-thinking"]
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


class Settings(NamedTuple):
    provider: str
    api_key: str
    model: str
    fallback_models: list
    doh_endpoint: str
    max_output_tokens: int
    temperature: float
    context_budget_tokens: int
    history_turns: int
    digest_max_chars: int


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
    provider = (os.getenv("DND_PROVIDER") or secrets.get("provider") or "google").strip().lower()
    if provider not in ("google", "justwoker"):
        provider = "google"
    if provider == "justwoker":
        default_model = JUSTWOKER_DEFAULT_MODEL
        default_fallbacks = JUSTWOKER_DEFAULT_FALLBACKS
        api_key = os.getenv("JUSTWOKER_API_KEY") or secrets.get("justwoker_api_key") or ""
        model = os.getenv("JUSTWOKER_MODEL") or secrets.get("justwoker_model") or default_model
        fallback_value = (os.getenv("JUSTWOKER_FALLBACK_MODELS")
                          or secrets.get("justwoker_fallback_models", default_fallbacks))
    else:
        default_model = DEFAULT_MODEL
        default_fallbacks = DEFAULT_FALLBACKS
        api_key = os.getenv("GOOGLE_API_KEY") or secrets.get("google_api_key") or ""
        model = os.getenv("GOOGLE_MODEL") or secrets.get("google_model") or default_model
        fallback_value = os.getenv("GOOGLE_FALLBACK_MODELS") or secrets.get("fallback_models", default_fallbacks)
    doh = os.getenv("DND_DOH", secrets.get("doh_endpoint", DEFAULT_DOH))
    return Settings(
        provider=provider,
        api_key=api_key,
        model=model,
        fallback_models=_model_list(fallback_value, default_fallbacks),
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
    )
