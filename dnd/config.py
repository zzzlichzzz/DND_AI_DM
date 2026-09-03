import json
import os
import shutil
import sys
from pathlib import Path
from typing import NamedTuple


def _root():
    """Каталог, рядом с которым лежат secrets.json и папка save.

    В собранном exe __file__ указывает во временную папку распаковки, поэтому
    ориентируемся на сам исполняемый файл — иначе ключ не найдётся,
    а сохранение уйдёт в temp и потеряется при выходе.
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


ROOT = _root()
# Папка, куда игра пишет ВСЁ своё: сейв, настройки клиента, журналы диагностики
# (этап 28, решение пользователя: «создадим папку save и там будет храниться вся
# информация о сохранении игроков, никаких папок в системе или appdata про
# сохранения»). Одна папка на всё даёт игроку простое правило: удалил save —
# начал заново. Раньше сейв лежал рядом с exe, а журналы в %LOCALAPPDATA%, и
# «я удалил сохранение» не означало «партии больше нет».
SAVE_DIR = Path(os.getenv("DND_SAVE_DIR") or (ROOT / "save"))
# Имя файла сейва одной строкой: оно нужно в трёх местах (путь по умолчанию, прежнее
# место, признак «путь не переопределяли»), и разъехавшиеся написания означали бы, что
# перенос ищет один файл, а игра пишет другой.
STATE_NAME = "save.json"
DEFAULT_STATE_FILE = SAVE_DIR / STATE_NAME
# Пути можно переопределить: удобно, когда ключ держат вне папки игры,
# или когда игра стоит в каталоге без прав на запись.
STATE_FILE = Path(os.getenv("DND_SAVE") or DEFAULT_STATE_FILE)
SECRETS_FILE = Path(os.getenv("DND_SECRETS") or (ROOT / "secrets.json"))
# Прежнее место сейва — рядом с exe. Ключ здесь НЕ упомянут намеренно: secrets.json
# не сохранение, его кладёт хост руками, и переносить его значило бы сломать каждую
# уже собранную установку.
LEGACY_STATE_FILE = ROOT / STATE_NAME


def ensure_save_dir(path=None):
    """Создаёт папку под файл сейва. True — папка есть.

    Нужна отдельной функцией, потому что путь теперь на уровень глубже: без неё
    первое сохранение в свежей установке падало бы внутрь `except OSError` в
    save_state и партия терялась бы молча, с одной строкой в консоли.
    """
    target = Path(path or STATE_FILE)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        return True
    except OSError as error:
        print(f"не удалось создать папку {target.parent} ({error})")
        return False


def migrate_state_file():
    """Переносит сейв из прежнего места в папку save/. Возвращает путь-источник или None.

    КОПИЕЙ, а не переименованием (решение пользователя: «старое оставлять копией»):
    сейв — единственное, что нельзя восстановить, и решать, удалять ли прежнюю
    партию, должен игрок, а не программа при первом запуске новой сборки.

    Ничего не делает в трёх случаях: путь задан вручную через DND_SAVE (хозяин знает,
    где его сейв, и подменять ему файл нельзя), новый файл уже есть (иначе перенос
    затирал бы свежую партию старой при каждом запуске), старого файла нет вовсе.
    """
    if STATE_FILE != DEFAULT_STATE_FILE:
        return None
    if STATE_FILE.exists() or not LEGACY_STATE_FILE.exists():
        return None
    if not ensure_save_dir(STATE_FILE):
        return None
    try:
        shutil.copy2(LEGACY_STATE_FILE, STATE_FILE)
    except OSError as error:
        print(f"сейв не перенесён в {STATE_FILE} ({error}); играю по старому файлу")
        return None
    return LEGACY_STATE_FILE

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
# Контекст модели 1 048 576 токенов, а минутный лимит тира считает ВХОДНЫЕ токены и равен
# 250 000 — то есть узкое место не здесь. 16 000 стояли с тех времён, когда в промпт уходило
# несколько сотен токенов, и смысла в них больше нет: промпт вырос (роль, формат, карточки,
# знакомые места), и ограничение съедало место у СЫРОГО ТЕКСТА — дословной истории, которая
# и есть короткая память рассказчика.
#
# 20 000 — решение пользователя: «я просто хочу дать больше места сырому тексту». Это ~150
# раундов дословной истории при калибровке 2.4 символа на токен, и восьмая часть минутного
# лимита на запрос: даже боевой раунд (два запроса, тактик и комментатор) остаётся с запасом.
DEFAULT_CONTEXT_BUDGET = 20000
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
