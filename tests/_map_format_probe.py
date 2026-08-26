"""Живой замер: что модель строит точнее — список координат или ASCII-сетку.

Вопрос, который офлайн не решается: сейчас поле просится парами «СТЕНЫ: 3,4 3,5»,
а предложение — рисовать геометрию символами с номером строки. Токены уже замерены
(разница мала и зависит от плотности), поэтому здесь мерится ТОЧНОСТЬ: сколько стен
доживает до сетки, не запирают ли они отряд, столько ли врагов, сколько названо в прозе,
и на какой дистанции они встали.

Оба формата разбираются и проходят через ОДИН И ТОТ ЖЕ state.apply_map_block, иначе
сравнивался бы не формат, а два разных валидатора.

Расход квоты: 2 формата × число сцен запросов на модель.
Запуск: python -X utf8 tests/_map_format_probe.py [модель ...]
"""
import json
import os
import re
import sys
import tempfile
import time
from urllib.parse import quote

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="dnd_mapfmt_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ.setdefault("DND_SECRETS", os.path.join(ROOT, "dist", "secrets.json"))

from dnd import net, parse as Q, prompt as P, state as S  # noqa: E402
from dnd.config import load_config  # noqa: E402
from dnd.google_backend import HOST, output_limit  # noqa: E402
from dnd.server import BATTLE_THINKING_BUDGET  # noqa: E402

PAUSE = 5.0
# --rescore пересчитывает УЖЕ сохранённые ответы текущим кодом и не тратит квоту.
RESCORE = "--rescore" in sys.argv
# --coords проверяет только координатный формат. Вопрос «координаты или сетка» решён
# (см. MEASUREMENTS), а вот исполнение боевой надстройки после её правки проверять надо —
# и три запроса вместо шести.
COORDS_ONLY = "--coords" in sys.argv
MODELS = [arg for arg in sys.argv[1:] if not arg.startswith("-")] \
    or ["gemini-3.1-flash-lite"]

# Инструкция про сетку. Держится РОВНО того же смысла, что боевая BATTLE_SETUP_ADDON,
# кроме способа записи геометрии: иначе замер сравнивал бы подробность инструкции, а не
# формат. Врагов и здесь просим координатами — у врага есть имя и скорость, в символ
# клетки это не влезает (легенда «1=Утопленник» добавила бы модели лишний уровень
# косвенности). Размер сетки, как и в боевой надстройке, задан сервером и не просится.
ASCII_SETUP_ADDON = (
    "Текущая сцена — НАЧАЛО БОЯ, поле уже размечено: размер сетки и позиции игроков стоят "
    "в снимке карты выше. Размер не меняй и не пиши.\n"
    "Кроме прозы дай блок КАРТА: с начала строки слово КАРТА и двоеточие, под ним строку "
    "СЕТКА: и затем поле рисунком, по строке на каждый ряд сверху вниз:\n"
    "номер ряда двумя цифрами, пробел, и ровно столько символов, какова ширина сетки.\n"
    "Символы: # непроходимое препятствие (колонна, валун, мебель), ~ труднопроходимая "
    "земля (грязь, обломки, вода по колено), . свободная клетка.\n"
    "Пример двух рядов сетки шириной 8: «00 ##....##» и «01 #..~~..#».\n"
    "Ряды давай ВСЕ, от 00 до последнего, и в каждом ровно ширина символов.\n"
    "ВРАГ: имя и одна пара x,y — по строке на каждого противника, после сетки.\n"
    "Обстановку показывай препятствиями: узкий коридор — стены по бокам, площадь — редкие "
    "укрытия, зал — отдельные пятна колонн. Свободного места оставляй больше, чем занятого.\n"
    "Игроков не рисуй, их ставит игра. Врагов ставь в стороне от игроков, ближе к дальнему "
    "краю поля: первый раунд должен быть сближением, а не свалкой. "
    "Врагов давай столько, сколько назвал в прозе, и не больше двенадцати."
)

# Сцены нарочно с разной нужной геометрией: плотный коридор, пустая площадь с редкими
# укрытиями и комната со мебелью. Если ASCII помогает только на плотных полях, это видно
# сразу, а не усредняется в одно число.
SCENES = [
    {"key": "склеп",
     "story": ("Лич спускается по залитой водой лестнице в узкий склеп: два ряда колонн, "
               "между ними по колено ледяной воды. Навстречу из темноты поднимаются "
               "три утопленника с раздутыми лицами."),
     "action": "бью ближайшего посохом",
     "expect_enemies": 3},
    {"key": "площадь",
     "story": ("На рыночной площади Эля пусто, только пара опрокинутых телег и колодец "
               "в середине. От четырёх углов площади к Личу идут четверо разбойников "
               "с ножами."),
     "action": "поднимаю посох и жду",
     "expect_enemies": 4},
    {"key": "библиотека",
     "story": ("Зал разрушенной библиотеки: рухнувшие стеллажи перегородили проходы, "
               "пол засыпан бумагой. Из-за дальнего стеллажа выходят два скелета "
               "с ржавыми мечами."),
     "action": "осматриваю зал",
     "expect_enemies": 2},
]

PLAYER_POS = [1, 10]
# Сетка теперь та, которую выбирает сервер (suggest_grid), а не умолчание 20×20:
# именно её модель видит в снимке карты, и по ней же проверяется, попадает ли она
# координатами в пределы поля.
GRID = None  # заполняется в make_state, чтобы не дублировать вызов
# Ряд сетки. Разделитель после номера — любой из «пробел . : )», потому что модель
# нумерует как хочет. Тело ряда — ЛЮБЫЕ непробельные символы, а не только «.#~»:
# в первом прогоне модель нарисовала игрока буквой «L» посреди ряда, регулярка такой
# ряд не признала, и проба записала «блока КАРТА нет» — то есть мерила саму себя.
# Годность ряда решается ниже по доле знакомых символов.
_ROW = re.compile(r"^(\d{1,2})[\s.:)]+(\S+)\s*$")
_FIELD_CHARS = ".#~"
# Доля знакомых символов, при которой строка считается рядом поля. 0.7 пропускает
# ряд с одной-двумя посторонними буквами и отсекает прозу, начинающуюся с числа.
_FIELD_SHARE = 0.7


def make_state(story):
    person = dict(S.new_player(), class_name="волшебник",
                  description="эльф в мокрой мантии",
                  stat_offer=[15, 14, 13, 12, 11, 10])
    S.apply_stats(person, {"СИЛ": 10, "ЛОВ": 14, "ТЕЛ": 13,
                           "ИНТ": 15, "МДР": 12, "ХАР": 11})
    st = S.default_state()
    st["players"] = {"Лич": person}
    st["scene_type"] = "бой"
    battle = S.default_battle()
    battle["active"] = True
    battle["ready"] = False
    # Поле как в игре: размер от сервера, игрок в столбце слева по центру высоты.
    battle["width"], battle["height"] = S.suggest_grid(1)
    start = S.player_start_cells(battle, 1)[0]
    PLAYER_POS[:] = start
    battle["units"]["Лич"] = {"pos": list(start), "is_player": True, "speed": 6}
    st["battle"] = battle
    st["story"] = story
    return st


def build_prompt(story, action, ascii_mode):
    """Боевой промпт первого раунда. ASCII-режим подменяет ТОЛЬКО надстройку."""
    saved = P.BATTLE_SETUP_ADDON
    if ascii_mode:
        P.BATTLE_SETUP_ADDON = ASCII_SETUP_ADDON
    try:
        text, _ = P.build(make_state(story), {"Лич": action}, {})
    finally:
        P.BATTLE_SETUP_ADDON = saved
    return text


def ask(settings, model, prompt):
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": settings.temperature,
            "maxOutputTokens": output_limit(settings, BATTLE_THINKING_BUDGET),
            "thinkingConfig": {"thinkingBudget": BATTLE_THINKING_BUDGET},
        },
    }
    path = (f"/v1beta/models/{quote(model, safe='')}:generateContent"
            f"?key={quote(settings.api_key, safe='')}")
    status, data, raw = net.request_json(HOST, path, payload,
                                        doh_endpoint=settings.doh_endpoint)
    if status != 200:
        message = ((data or {}).get("error") or {}).get("message") or (raw or "")[:140]
        return None, f"HTTP {status}: {message[:120]}"
    candidates = (data or {}).get("candidates") or []
    parts = ((candidates[0].get("content") or {}).get("parts") or []) if candidates else []
    return {"text": "".join(p.get("text", "") for p in parts),
            "finish": str(candidates[0].get("finishReason")) if candidates else "нет",
            "usage": (data or {}).get("usageMetadata") or {}}, None


def grid_to_proposal(argument, lines):
    """Сетка символами → то же предложение, что даёт parse_map_block для координат.

    Это черновик кода, который пришлось бы завести в dnd/parse.py, если формат
    победит. Жалобы на кривые ряды копятся в flaws: именно они — довод за номер ряда
    (без него потерянный ряд сдвигает всё поле ниже и код этого не видит).
    """
    size = Q._MAP_SIZE.search(str(argument or ""))
    width = int(size.group(1)) if size else None
    height = int(size.group(2)) if size else None
    rows, enemies, flaws = {}, [], []
    for raw in lines:
        line = str(raw or "").strip()
        if not line:
            continue
        head, sep, tail = line.partition(":")
        key = head.strip().lower().replace("ё", "е")
        if sep and (key.startswith("враг") or key.startswith("противник")):
            enemies.extend(Q._parse_enemy_line(tail, len(enemies) + 1))
            continue
        if sep and not _ROW.match(line):
            if width is None:
                loose = Q._MAP_SIZE.search(line)
                if loose:
                    width, height = int(loose.group(1)), int(loose.group(2))
            continue
        match = _ROW.match(line)
        if not match:
            continue
        index, body = int(match.group(1)), match.group(2)
        # Годность ряда решается по доле знакомых символов, а не регуляркой: ряд
        # с посторонней буквой (модель рисует игрока «L», хотя её не просили) остаётся
        # рядом, а строка прозы, начатая с числа, рядом не становится.
        if sum(1 for char in body if char in _FIELD_CHARS) < len(body) * _FIELD_SHARE:
            continue
        if index in rows:
            flaws.append(f"ряд {index} дважды")
            continue
        strangers = sorted({char for char in body if char not in _FIELD_CHARS})
        if strangers:
            flaws.append(f"ряд {index}: посторонние символы {''.join(strangers)}")
        rows[index] = body
    if not rows:
        return None, flaws
    if width is None:
        width = max(len(body) for body in rows.values())
    if height is None:
        height = max(rows) + 1
    walls, terrain = [], []
    for index in sorted(rows):
        body = rows[index]
        if len(body) != width:
            flaws.append(f"ряд {index}: длина {len(body)}, ожидалось {width}")
        if index >= height:
            flaws.append(f"ряд {index} вне сетки высотой {height}")
            continue
        for x, char in enumerate(body[:width]):
            if char == "#":
                walls.append([x, index])
            elif char == "~":
                terrain.append([x, index])
    missing = [y for y in range(height) if y not in rows]
    if missing:
        flaws.append(f"нет рядов: {missing[:6]}{'…' if len(missing) > 6 else ''}")
    return ({"width": width, "height": height, "walls": walls,
             "terrain": {"болото": terrain} if terrain else {},
             "enemies": enemies}, flaws)


_MARKER_WORDS = ("ВСЕМ", "ТОЛЬКО", "СОСТОЯНИЕ", "ПРЕДМЕТЫ", "ХП", "ТИП", "МЕСТО")


def _bare(line):
    # Настоящий parse.py снимает у маркера решётки и звёздочки, поэтому «### КАРТА: 20x20»
    # для игры — обычный блок КАРТА. Первый прогон пробы этого не делал и записал
    # сцене «блока КАРТА нет», хотя блок был: прибор мерил себя, а не модель.
    return str(line or "").strip().strip("*_# ").strip()


def map_lines(text):
    """Тело блока КАРТА из ответа: аргумент маркера и строки до следующего маркера."""
    argument, body = None, []
    started = False
    for raw in text.splitlines():
        line = _bare(raw)
        upper = line.upper()
        if not started:
            if upper.startswith("КАРТА"):
                argument = line.partition(":")[2]
                started = True
            continue
        if any(upper.startswith(word) for word in _MARKER_WORDS):
            break
        body.append(raw.strip())
    return argument, body


def frame_stats(text, width, height):
    """Сколько нарисованных стен лежит на рамке сетки, а сколько внутри.

    Нужно, чтобы отличить «модель залила поле» от «модель обвела поле стеной по краю»:
    рамка бесполезна (за край и так не ходят), но в долю стен попадает и одна тянет
    за собой отброс всего набора.
    """
    perimeter = inner = 0
    for raw in text.splitlines():
        # Здесь НЕЛЬЗЯ чистить строку как маркер: strip("#") срезал бы у ряда
        # «00 ####################» весь хвост, и ряд из одних стен исчезал из счёта.
        match = _ROW.match(str(raw or "").strip())
        if not match:
            continue
        y, body = int(match.group(1)), match.group(2)
        if sum(1 for c in body if c in _FIELD_CHARS) < len(body) * _FIELD_SHARE:
            continue
        for x, char in enumerate(body):
            if char != "#":
                continue
            if x == 0 or y == 0 or x >= width - 1 or y >= height - 1:
                perimeter += 1
            else:
                inner += 1
    return perimeter, inner


def score(text, ascii_mode, expect_enemies):
    """Что из ответа доживает до сетки. Валидатор один и тот же для обоих форматов."""
    argument, body = map_lines(text)
    flaws = []
    if argument is None:
        return {"блок": False}, ["блока КАРТА нет"]
    if ascii_mode:
        proposal, flaws = grid_to_proposal(argument, body)
    else:
        proposal = Q.parse_map_block(argument, body)
    if not proposal:
        return {"блок": True, "разобран": False}, flaws or ["тело не разобралось"]
    st = make_state("")
    battle = st["battle"]
    predlozheno = len(proposal.get("walls") or [])
    report = S.apply_map_block(battle, proposal)
    enemies = {name: unit for name, unit in battle["units"].items()
               if not unit.get("is_player")}
    gaps = [max(abs(u["pos"][0] - PLAYER_POS[0]), abs(u["pos"][1] - PLAYER_POS[1]))
            for u in enemies.values()]
    cells = max(1, battle["width"] * battle["height"])
    marks = {"блок": True, "разобран": True,
             "сетка": f"{battle['width']}x{battle['height']}",
             "размер_модели": report.get("size_ignored"),
             "стен_предложено": predlozheno,
             "стен_принято": report["walls"],
             "стен_снято": report.get("walls_dropped", 0),
             "местность": report["terrain"],
             "врагов": report["enemies"],
             "ждали_врагов": expect_enemies,
             "отодвинуто": report["moved"],
             "подтянуто_внутрь": report.get("clamped", 0),
             "отвергнуто": report["rejected"],
             "готово": report["ready"],
             "доля_стен": round(report["walls"] / cells, 3),
             "дистанции": sorted(gaps),
             "дистанция_в_норме": all(S.BATTLE_MIN_ENEMY_GAP <= g <= S.BATTLE_MAX_ENEMY_GAP
                                      for g in gaps) if gaps else False}
    if ascii_mode:
        perimeter, inner = frame_stats(text, battle["width"], battle["height"])
        marks["стен_на_рамке"] = perimeter
        marks["стен_внутри"] = inner
        inner_area = max(1, (battle["width"] - 2) * (battle["height"] - 2))
        marks["доля_внутренних"] = round(inner / inner_area, 3)
    return marks, flaws


def main():
    settings = load_config()
    out_path = os.path.join(ROOT, "map_format_probe.json")
    stored = []
    if os.path.exists(out_path):
        try:
            with open(out_path, encoding="utf-8") as handle:
                stored = json.load(handle)
        except (ValueError, OSError):
            stored = []
    # Пере-счёт сохранённых ответов текущим кодом. Нужен потому, что дефекты находятся
    # в самом замере (первый прогон не узнал «### КАРТА» и ряд с буквой «L»), а платить
    # квотой за собственные ошибки незачем: ответы модели уже лежат в файле.
    if RESCORE:
        for row in stored:
            marks, flaws = score(row["text"], row["format"] == "сетка",
                                 next((s["expect_enemies"] for s in SCENES
                                       if s["key"] == row["scene"]), 0))
            row["marks"], row["flaws"] = marks, flaws
            print(f"{row['model'][7:]:>18} {row['scene']:>11} {row['format']:>11}  {marks}")
            if flaws:
                print(f"{'':>43}жалобы: {'; '.join(flaws[:4])}")
        with open(out_path, "w", encoding="utf-8") as handle:
            json.dump(stored, handle, ensure_ascii=False, indent=2)
        print(f"\nпере-счёт без запросов: {len(stored)} ответов")
        return

    rows = [row for row in stored if row.get("model") not in MODELS]
    print(f"модели: {', '.join(MODELS)}; бюджет размышлений {BATTLE_THINKING_BUDGET}, "
          f"лимит вывода {output_limit(settings, BATTLE_THINKING_BUDGET)}")
    print(f"надстройка координатами ~{P.estimate_tokens(P.BATTLE_SETUP_ADDON)} токенов, "
          f"сеткой ~{P.estimate_tokens(ASCII_SETUP_ADDON)}")
    formats = (False,) if COORDS_ONLY else (False, True)
    for model in MODELS:
        print(f"\n=== {model}")
        for scene in SCENES:
            for ascii_mode in formats:
                label = "сетка" if ascii_mode else "координаты"
                prompt = build_prompt(scene["story"], scene["action"], ascii_mode)
                answer, error = ask(settings, model, prompt)
                if error:
                    print(f"{scene['key']:>11} {label:>11}  ОШИБКА {error}")
                    sys.stdout.flush()
                    time.sleep(PAUSE)
                    continue
                marks, flaws = score(answer["text"], ascii_mode, scene["expect_enemies"])
                usage = answer["usage"]
                print(f"{scene['key']:>11} {label:>11}  "
                      f"мысли {usage.get('thoughtsTokenCount', 0):>5} "
                      f"проза {usage.get('candidatesTokenCount', 0):>5} "
                      f"вход {usage.get('promptTokenCount', 0):>5}  "
                      f"{answer['finish']}")
                print(f"{'':>24}{marks}")
                if flaws:
                    print(f"{'':>24}жалобы: {'; '.join(flaws[:4])}")
                sys.stdout.flush()
                rows.append({"model": model, "scene": scene["key"], "format": label,
                             "usage": usage, "finish": answer["finish"],
                             "marks": marks, "flaws": flaws,
                             "prompt_tokens_ours": P.estimate_tokens(prompt),
                             "text": answer["text"]})
                time.sleep(PAUSE)
    with open(out_path, "w", encoding="utf-8") as handle:
        json.dump(rows, handle, ensure_ascii=False, indent=2)
    print(f"\nсырые ответы целиком: {out_path}")


if __name__ == "__main__":
    main()
