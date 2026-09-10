"""Этап 20: разделение обязанностей в бою и геометрия локаций.

Шаг 1 — ЛОГ БОЯ. Разделение (тактик двигает, комментатор рассказывает) начинается не со
второго запроса, а с лога: пока фактов о бое нет нигде, кроме прозы прошлых раундов,
описанию и механике негде совпасть — механики в тексте просто не было.

- лог живёт в состоянии и переживает перезапуск (память тактика о прошлых раундах);
- вытесняется самое СТАРОЕ: свежие раунды нужнее и тактику, и рассказчику;
- строки в логе те же, что уехали игрокам в чат — одна формулировка на все три уха;
- чисел здоровья врага в логе НЕТ, только слово состояния (запрет с шага 2 боевой базы);
- тайная заявка в лог не попадает: лог уходит в промпт целиком;
- лог печатается только во время боя и только в бою пополняется;
- новая схватка начинает лог с нуля, как и инициативу.

Шаг 1б — ЛОКАЦИИ. Живая игра: все бои шли на пустом поле с двумя-тремя стенками. Причина
была в валидации, а не в модели — потолок стен 18% отбрасывал всё интереснее коридора.

- плотная геометрия (пещера, лабиринт) принимается целиком;
- запертый отряд лечится ПРОХОДАМИ, а не сносом всех стен;
- узкий коридор не расширяется: правится только замурованная фигурка;
- снимок карты уходит в промпт СХЕМОЙ, а не обрезанным списком координат;
- место сцены доходит до того, кто рисует стены;
- у построения поля свой бюджет размышлений, у комментатора свой.

Шаг 2 — НАМЕРЕНИЯ. Модель называет, зачем противник идёт в клетку, закрытым словом,
и код сверяет слово с фактическим шагом. Жалоба пользователя дословно: «враг тактически
отступил, а нейросеть такая: враг в панике убегает от тебя».

- намерение и настроение приходят закрытым списком, неизвестное слово безобидно;
- «отступает» с шагом навстречу правится в «сближается»: врёт слово, не координаты;
- намерение идёт в лог рядом с клеткой — тот, кто пишет прозу, читает манёвр и его смысл;
- ближний боец с намерением отхода не бьёт в упор в том же раунде.
"""
import asyncio
import json
import os
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="dnd_stage20_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import parse as PARSE  # noqa: E402
from dnd import prompt as P, state as S  # noqa: E402
from dnd import server as SRV  # noqa: E402
from dnd.server import GameServer  # noqa: E402

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


def player(**fields):
    base = dict(S.new_player(), hp=12, max_hp=12)
    base["stats"] = {"СИЛ": 16, "ЛОВ": 14, "ТЕЛ": 12, "ИНТ": 10, "МДР": 10, "ХАР": 10}
    base.update(fields)
    return base


def enemy(**fields):
    base = {"pos": [4, 7], "speed": 6, "is_player": False,
            "hp": 40, "max_hp": 40, "ac": 13, "attack_bonus": 3, "damage": "1d8"}
    base.update(fields)
    return base


class W:
    """Подменный writer: собирает то, что сервер отправил этому клиенту."""

    def __init__(self):
        self.sent = []

    def write(self, data):
        self.sent.append(json.loads(data.decode()))

    async def drain(self):
        pass

    def texts(self):
        return " | ".join(str(m.get("message") or "") for m in self.sent)


def flat(state):
    """Лог одной строкой: удобно искать подстроку, не заботясь о раундах."""
    return " | ".join(text for entry in (state.get("battle_log") or [])
                      for text in entry["lines"])


print("=== A. схема лога: чистка, пределы, вытеснение старого")

check("новое состояние заводит пустой лог", S.default_state()["battle_log"] == [])
check("мусор вместо лога превращается в пустой",
      S.clean_battle_log("не список") == [] and S.clean_battle_log(None) == [])
check("раунд без строк не хранится: пустая запись стоила бы токенов",
      S.clean_battle_log([{"round": 1, "lines": []}]) == [])
check("запись без номера раунда отбрасывается",
      S.clean_battle_log([{"lines": ["что-то"]}]) == [])
check("нулевой и отрицательный раунд — порча сейва",
      S.clean_battle_log([{"round": 0, "lines": ["а"]},
                          {"round": -3, "lines": ["б"]}]) == [])
check("True не считается номером раунда: bool — не int для схемы",
      S.clean_battle_log([{"round": True, "lines": ["а"]}]) == [])
check("нестроки внутри раунда выпадают, строки остаются",
      S.clean_battle_log([{"round": 2, "lines": ["живая", 7, None, "  "]}])
      == [{"round": 2, "lines": ["живая"]}])
check("перевод строки внутри записи склеивается в одну",
      S.clean_battle_log([{"round": 1, "lines": ["две\n  строки"]}])[0]["lines"][0]
      == "две строки")

long_line = "щ" * (S.BATTLE_LOG_CHARS + 40)
check("длинная строка обрезается по пределу",
      len(S.clean_battle_log([{"round": 1, "lines": [long_line]}])[0]["lines"][0])
      == S.BATTLE_LOG_CHARS)
many = S.clean_battle_log([{"round": 1,
                            "lines": [f"строка {i}" for i in range(S.BATTLE_LOG_LINES + 9)]}])
check("строк в раунде не больше предела",
      len(many[0]["lines"]) == S.BATTLE_LOG_LINES)
# Вытесняется САМОЕ СТАРОЕ, и это не мелочь: тактику нужно «что было только что»,
# а не «чем начался бой десять раундов назад».
deep = S.clean_battle_log([{"round": i, "lines": [f"р{i}"]}
                           for i in range(1, S.BATTLE_LOG_ROUNDS + 4)])
check("раундов в логе не больше предела", len(deep) == S.BATTLE_LOG_ROUNDS)
check("вытесняется самое старое, свежее остаётся",
      deep[-1]["round"] == S.BATTLE_LOG_ROUNDS + 3 and deep[0]["round"] == 4,
      [item["round"] for item in deep])

print("\n=== B. пополнение лога: один путь, замена по префиксу")

st = S.default_state()
S.log_battle_line(st, 3, "Аня заявил: бью гоблина")
S.log_battle_line(st, 3, "Аня: удар по Гоблин — 5 урона.")
check("строки одного раунда лежат вместе",
      st["battle_log"] == [{"round": 3, "lines": ["Аня заявил: бью гоблина",
                                                  "Аня: удар по Гоблин — 5 урона."]}],
      st["battle_log"])
S.log_battle_line(st, 4, "Гоблин: перешёл → [5,7].")
check("новый раунд заводится сам, задним числом ничего не создаётся",
      [item["round"] for item in st["battle_log"]] == [3, 4])
check("пустой текст ничего не добавляет",
      (S.log_battle_line(st, 4, "   ") or True) and len(st["battle_log"][-1]["lines"]) == 1)
check("мусорный раунд не пишется",
      (S.log_battle_line(st, "четыре", "текст") or True)
      and len(st["battle_log"]) == 2)

# Замена по префиксу существует ровно для перемещения игрока: клетку он примеряет
# сколько угодно раз, пока не заявил действие, и десять кликов не должны стать
# десятью строками об одном шаге.
S.log_battle_line(st, 4, "Аня: перешёл [3,7] → [4,7].", replace_prefix="Аня: перешёл ")
S.log_battle_line(st, 4, "Аня: перешёл [3,7] → [6,7].", replace_prefix="Аня: перешёл ")
steps = [text for text in st["battle_log"][-1]["lines"] if text.startswith("Аня: перешёл")]
check("примерка клеток даёт ОДНУ строку с итоговой клеткой",
      steps == ["Аня: перешёл [3,7] → [6,7]."], steps)
check("замена не трогает прошлые раунды: история неприкосновенна",
      st["battle_log"][0]["lines"][0] == "Аня заявил: бью гоблина")

print("\n=== C. лог переживает перезапуск и чинится при загрузке")

st = S.default_state()
S.log_battle_line(st, 2, "Гоблин: удар по Аня — промах.")
S.save_state(st)
loaded = S.load_state()
check("лог сохраняется и читается обратно",
      flat(loaded) == "Гоблин: удар по Аня — промах.", flat(loaded))
check("сейв без ключа получает пустой лог, а не падение",
      S.normalize({"round": 1})["battle_log"] == [])
check("битый лог в сейве чинится, а не роняет сервер",
      S.normalize({"round": 1, "battle_log": [1, "два", {"round": 5, "lines": ["жив"]}]})
      ["battle_log"] == [{"round": 5, "lines": ["жив"]}])

print("\n=== D. печать лога в промпте")

check("пустой лог не оставляет дыру в промпте", P.battle_log_block([]) == "")
check("мусор печатается как пустота", P.battle_log_block("не список") == "")
block = P.battle_log_block([{"round": 2, "lines": ["Аня: удар по Гоблин — 5 урона."]},
                            {"round": 3, "lines": ["Гоблин: перешёл → [5,7]."]}])
check("раунды печатаются заголовками, строки под ними",
      "[Раунд 2]" in block and "[Раунд 3]" in block
      and "Аня: удар по Гоблин" in block, block)
check("у блока есть шапка: это уже случилось, а не предложение",
      block.startswith("Ход боя, это уже случилось:"), block[:40])

# Лог печатается ТОЛЬКО в бою. Вне боя он ещё может лежать в состоянии (бой кончился
# этим же раундом), но говорить о прошлой схватке во время торга незачем.
st = S.default_state()
st["players"]["Аня"] = player()
S.log_battle_line(st, 2, "Аня: удар по Гоблин — 5 урона.")
st["battle"] = dict(S.default_battle(), active=True, ready=True)
st["battle"]["units"] = {"Аня": {"pos": [3, 7], "speed": 6, "is_player": True}}
st["scene_type"] = "бой"
text, _ = P.build(st, {"Аня": "бью"}, {})
check("в бою лог уходит в промпт", "Ход боя" in text)
st["battle"]["active"] = False
st["scene_type"] = "покой"
peace, _ = P.build(st, {"Аня": "иду"}, {})
check("вне боя лог в промпт не идёт", "Ход боя" not in peace)
# Порядок хронологический: как пришли (лог) → что сейчас (карта) → что решил код
# (механика этого раунда). Модель читает свежее последним.
st["battle"]["active"] = True
st["scene_type"] = "бой"
st["mechanics"] = ["Аня попал по Гоблин: 5 урона."]
text, _ = P.build(st, {"Аня": "бью"}, {})
check("порядок: ход боя, снимок карты, механика раунда",
      text.index("Ход боя") < text.index("Тактическая карта")
      < text.index("Механика этого раунда"))


print("\n=== J. геометрия локации: плотные стены принимаются, поломки правятся")

# Живая игра: все бои выглядели одинаково — открытое поле с двумя-тремя стенками.
# Причина была в валидации, а не в модели: потолок 18% отбрасывал всё интереснее
# коридора. Замер форм на 15×15 (169 внутренних клеток) стоит в комментарии к
# MAP_WALL_SHARE_MAX; здесь проверяется, что теперь эти формы ДОЖИВАЮТ до поля.
SIZE = 15


def battlefield(walls, me=(1, 5), foe=(13, 9), terrain=None):
    """Строит поле блоком КАРТА и возвращает (поле, отчёт)."""
    field = S.default_battle()
    field["active"] = True
    field["width"] = field["height"] = SIZE
    field["units"]["Аня"] = {"pos": list(me), "is_player": True, "speed": 6}
    report = S.apply_map_block(field, {"walls": [list(cell) for cell in walls],
                                       "terrain": terrain or {},
                                       "enemies": [{"name": "Гоблин", "pos": list(foe)}]},
                               level=1)
    return field, report


def cave_walls():
    """Извилистая пещера: неровные края сверху и снизу. 54% внутренних клеток."""
    cells = []
    for x in range(SIZE):
        for y in range(0, 3 + (x % 3)):
            cells.append((x, y))
        for y in range(11 - ((x * 2) % 3), SIZE):
            cells.append((x, y))
    return cells


cave, cave_report = battlefield(cave_walls(), me=(1, 5), foe=(12, 6))
check("извилистая пещера принята целиком, а не отброшена",
      len(cave["walls"]) == len(cave_walls()), len(cave["walls"]))
check("до врага в пещере можно дойти", S.units_connected(cave))
check("порог стен допускает больше половины поля",
      S.MAP_WALL_SHARE_MAX >= 0.5, S.MAP_WALL_SHARE_MAX)

maze = [(x, y) for x in range(SIZE) for y in range(SIZE)
        if (x % 2 == 0 or y % 2 == 0) and not (x % 4 == 1 or y % 4 == 1)]
labyrinth, maze_report = battlefield(maze, me=(1, 1), foe=(13, 13))
check("плотный лабиринт принят", len(labyrinth["walls"]) > SIZE * 4,
      len(labyrinth["walls"]))
check("в лабиринте прорублен путь до врага", S.units_connected(labyrinth))

# Единственный случай, когда набор по-прежнему отбрасывается целиком: свободных клеток
# не остаётся вовсе, то есть это не лабиринт, а отсутствие поля.
solid = [(x, y) for x in range(1, SIZE - 1) for y in range(1, SIZE - 1)]
filled, filled_report = battlefield(solid, me=(0, 5), foe=(SIZE - 1, 9))
check("полная заливка внутренней части отброшена", filled["walls"] == [],
      len(filled["walls"]))
check("и отчёт это объясняет", filled_report.get("walls_dropped"),
      filled_report.get("walls_dropped"))

print("\n=== K. проходы прорубаются, а не сносят геометрию")

# РАНЬШЕ при запертом отряде стены снимались ЦЕЛИКОМ: одна перегородка превращала
# пещеру в пустое поле. Решение пользователя — прокладывать дороги.
split = [(7, y) for y in range(SIZE)]
divided, divided_report = battlefield(split, me=(2, 7), foe=(12, 7))
check("перегородка уцелела, но с проходом",
      0 < len(divided["walls"]) < SIZE, len(divided["walls"]))
check("проход назван в отчёте: код правил карту и говорит об этом",
      divided_report.get("carved"), divided_report.get("carved"))
check("после прорубки отряд связан с врагом", S.units_connected(divided))
check("проход ровно один: коротчайшая дорога портит меньше стен",
      len(divided_report["carved"]) == 1, divided_report["carved"])

# Проходы рубятся ТОЛЬКО к областям, где кто-то стоит: пустая ниша за стеной никому
# не мешает и остаётся частью декорации.
niche = [(8, 8), (9, 8), (10, 8), (8, 9), (10, 9), (8, 10), (9, 10), (10, 10)]
walled, niche_report = battlefield(niche, me=(1, 5), foe=(13, 3))
check("замкнутая пустая ниша не вскрывается",
      not niche_report.get("carved") and len(walled["walls"]) == len(niche),
      (niche_report.get("carved"), len(walled["walls"])))

# Прямая проверка алгоритма, без блока КАРТА: области считаются флуд-филом.
two_rooms = {"width": 9, "height": 9, "walls": [[4, y] for y in range(9)],
             "units": {"A": {"pos": [1, 4]}, "B": {"pos": [7, 4]}}}
check("до прорубки области раздельны", not S.units_connected(two_rooms))
carved = S.carve_paths(two_rooms)
check("carve_paths вернул снятые клетки", carved, carved)
check("после прорубки области соединены", S.units_connected(two_rooms))
check("поле без стен править нечего", S.carve_paths({"width": 5, "height": 5,
                                                    "walls": [],
                                                    "units": {"A": {"pos": [0, 0]},
                                                              "B": {"pos": [4, 4]}}}) == [])
check("одинокая фигурка никого не ищет",
      S.carve_paths({"width": 9, "height": 9, "walls": [[4, y] for y in range(9)],
                     "units": {"A": {"pos": [1, 4]}}}) == [])
check("порядок стен после прорубки детерминирован: промпт не должен дрожать",
      two_rooms["walls"] == sorted(two_rooms["walls"]), two_rooms["walls"])

print("\n=== L. воздух вокруг фигурки: правится поломка, а не узкий проход")

# Порог намеренно низкий — войти и выйти. Коридор шириной в клетку это законная
# геометрия, которую промпт сам же и просит; расширять её код не имеет права.
check("порог воздуха допускает коридор шириной в клетку",
      S.MAP_UNIT_FREE_CELLS <= 2, S.MAP_UNIT_FREE_CELLS)
corridor = [(x, 6) for x in range(SIZE)] + [(x, 8) for x in range(SIZE)]
narrow, narrow_report = battlefield(corridor, me=(2, 7), foe=(12, 7))
check("коридор шириной в клетку не расширяется",
      not narrow_report.get("freed"), narrow_report.get("freed"))
check("в коридоре у фигурки ровно проход насквозь",
      S.free_neighbours(narrow, [2, 7]) == 2, S.free_neighbours(narrow, [2, 7]))

# А вот тупик на одну клетку — настоящая поломка: ходить некуда.
pocket = [(6, 6), (7, 6), (8, 6), (6, 7), (8, 7), (6, 8), (7, 8)]
boxed, boxed_report = battlefield(pocket, me=(7, 7), foe=(12, 12))
check("замурованной фигурке освободили клетку", boxed_report.get("freed"),
      boxed_report.get("freed"))
check("после правки ей есть куда шагнуть",
      S.free_neighbours(boxed, [7, 7]) >= S.MAP_UNIT_FREE_CELLS,
      S.free_neighbours(boxed, [7, 7]))
check("свободных соседей считает отдельная функция",
      S.free_neighbours({"width": 5, "height": 5, "walls": []}, [0, 0]) == 3,
      S.free_neighbours({"width": 5, "height": 5, "walls": []}, [0, 0]))

print("\n=== M. снимок карты схемой, а не списком координат")

# Список стен обрезался тридцатью парами и дописывал «и ещё 105»: модель планировала
# манёвры по полю, которого не видела. Замер: схема 281 токен против 324 у обрезанного
# списка и 669 у полного — дешевле, полнее, и форма читается глазами.
picture_field = dict(S.default_battle(), active=True, ready=True,
                     width=SIZE, height=SIZE)
picture_field["walls"] = [list(cell) for cell in cave_walls()]
picture_field["terrain"] = {"болото": [[5, 6], [5, 7]]}
picture_field["units"] = {
    "Аня": {"pos": [1, 5], "speed": 6, "is_player": True},
    "Гоблин": dict(enemy(), pos=[12, 6]),
}
snapshot = P.battle_map_block(picture_field)
check("в снимке есть схема поля", "Схема поля" in snapshot, snapshot[:80])
check("стены нарисованы знаком", P.MAP_WALL_CHAR * 5 in snapshot)
check("болото получило свой знак", P.MAP_TERRAIN_CHARS["болото"] in snapshot)
check("игрок помечен цифрой, враг буквой",
      "1 Аня (игрок)" in snapshot and "a Гоблин (враг)" in snapshot, snapshot)
check("обрезки «и ещё N» больше нет: поле показано целиком",
      "и ещё" not in snapshot, snapshot)
check("схема дешевле полного списка координат",
      P.estimate_tokens(snapshot)
      < P.estimate_tokens(", ".join(f"[{x},{y}]" for x, y in cave_walls())) * 2,
      P.estimate_tokens(snapshot))
# Число строк схемы равно высоте поля. Ряд, целиком занятый стенами, тоже строка:
# искать в нём знак свободной клетки нельзя.
rows = [line for line in snapshot.split("\n")
        if len(line) > 3 and line[:2].strip().isdigit() and line[2] == " "
        and set(line[3:]) <= set("#.~123456789abc")]
check("в схеме есть строка на каждый ряд поля", len(rows) == SIZE, len(rows))
# Сетка больше предела схемы возвращается к списку: рукотворный сейв 50×50 обязан
# играться, а не ронять сборку промпта.
huge = dict(S.default_battle(), active=True, ready=True, width=40, height=40)
huge["walls"] = [[x, 5] for x in range(40)]
huge["units"] = {"Аня": {"pos": [1, 1], "speed": 6, "is_player": True}}
big_snapshot = P.battle_map_block(huge)
check("огромное поле печатается списком, а не схемой",
      "Схема поля" not in big_snapshot and "Стены (непроходимы)" in big_snapshot,
      big_snapshot[:120])

print("\n=== N. место сцены доходит до строителя поля")

# Метка МЕСТО разбиралась с этапа 13, но модели не показывалась вовсе: тот, кто рисует
# стены, не знал, где идёт бой. Пользователь просил обратного — «он должен иметь
# информацию о том какая это локация», чтобы получались узкие пещеры, а не площадки.
placed = S.default_state()
placed["players"]["Аня"] = player()
placed["place"] = "Катакомбы, узкий ход"
placed["scene_type"] = "бой"
placed["battle"] = dict(S.default_battle(), active=True, ready=False,
                        width=SIZE, height=SIZE)
placed["battle"]["units"] = {"Аня": {"pos": [1, 7], "speed": 6, "is_player": True}}
setup_prompt, _ = P.build(placed, {}, {})
check("место сцены уходит в промпт", "Катакомбы, узкий ход" in setup_prompt)
check("промпт построения просит форму места",
      "пещера" in P.BATTLE_SETUP_ADDON and "лабиринт" in P.BATTLE_SETUP_ADDON)
check("и прямо разрешает много стен",
      "Стен не бойся" in P.BATTLE_SETUP_ADDON, "")
check("просьбы оставлять поле пустым больше нет",
      "больше, чем занятого" not in P.BATTLE_SETUP_ADDON, "")
placed["place"] = ""
empty_place, _ = P.build(placed, {}, {})
check("без места строка не печатается вовсе",
      "Место сцены:" not in empty_place, "")
# Построение поля думает своим бюджетом: это задача другого рода, чем выбор клетки.
check("бюджет размышлений построения заметно больше боевого",
      SRV.MAP_THINKING_BUDGET > SRV.BATTLE_THINKING_BUDGET,
      (SRV.MAP_THINKING_BUDGET, SRV.BATTLE_THINKING_BUDGET))
check("у комментатора бюджет наименьший: тактику он не решает",
      SRV.NARRATOR_THINKING_BUDGET < SRV.PEACE_THINKING_BUDGET,
      SRV.NARRATOR_THINKING_BUDGET)


print("\n=== O. намерения врагов: закрытый словарь вместо свободной фразы")

# Свободная формулировка была бы вторым рассказом об одном событии, и проверить её нечем.
# Закрытый список работает как тиры: слово от модели, смысл в коде — и он ПРОВЕРЯЕМ.
check("намерение узнаётся по своему слову",
      S.enemy_intent("отступает") == S.INTENT_RETREAT
      and S.enemy_intent("в укрытие") == S.INTENT_COVER
      and S.enemy_intent("обходит") == S.INTENT_FLANK)
check("синонимы понимаются: модель говорит своими словами",
      S.enemy_intent("бежит в панике") == S.INTENT_RETREAT
      and S.enemy_intent("прячется за колонну") == S.INTENT_COVER
      and S.enemy_intent("заходит во фланг") == S.INTENT_FLANK
      and S.enemy_intent("стоит") == S.INTENT_WAIT)
# Безопасное значение выбрано намеренно: если бы неизвестное слово падало в «атакует»,
# модель молчанием получала бы атаку, которой не заявляла, — код сочинял бы событие.
check("неизвестное намерение падает в безобидное «ждёт»",
      S.enemy_intent("выкидывает колесо") == S.INTENT_WAIT
      and S.enemy_intent("") == S.INTENT_WAIT
      and S.DEFAULT_INTENT == S.INTENT_WAIT)
check("настроение тоже закрытым списком",
      S.enemy_mood("в панике") == S.MOOD_AFRAID
      and S.enemy_mood("настороже") == S.MOOD_WARY
      and S.enemy_mood("ярость") == S.MOOD_ANGRY)
check("неизвестное настроение — «спокоен»",
      S.enemy_mood("меланхолично") == S.MOOD_CALM and S.DEFAULT_MOOD == S.MOOD_CALM)

# ВОТ ГЛАВНОЕ. Жалоба пользователя дословно: «враг тактически отступил, а нейросеть
# такая: враг в панике убегает от тебя». Поймать это раньше было нечем — намерение жило
# только в прозе. Теперь слово сверяется с координатами, и врёт всегда слово: фигурку
# двигает код.
check("«отступает» с шагом НАВСТРЕЧУ правится в «сближается»",
      S.verify_intent(S.INTENT_RETREAT, [10, 7], [6, 7], [[3, 7]]) == S.INTENT_CLOSE)
check("«в укрытие» с шагом навстречу тоже правится",
      S.verify_intent(S.INTENT_COVER, [10, 7], [4, 7], [[3, 7]]) == S.INTENT_CLOSE)
check("«атакует» с шагом ПРОЧЬ правится в «отступает»",
      S.verify_intent(S.INTENT_ATTACK, [4, 7], [9, 7], [[3, 7]]) == S.INTENT_RETREAT)
check("честное отступление не трогают",
      S.verify_intent(S.INTENT_RETREAT, [4, 7], [9, 7], [[3, 7]]) == S.INTENT_RETREAT)
check("честное сближение не трогают",
      S.verify_intent(S.INTENT_CLOSE, [10, 7], [5, 7], [[3, 7]]) == S.INTENT_CLOSE)
check("на месте намерение остаётся любым: «держит дистанцию» стоя законно",
      S.verify_intent(S.INTENT_HOLD, [7, 7], [7, 7], [[3, 7]]) == S.INTENT_HOLD)
check("нейтральные намерения не правятся никогда",
      S.verify_intent(S.INTENT_FLANK, [10, 7], [4, 7], [[3, 7]]) == S.INTENT_FLANK
      and S.verify_intent(S.INTENT_CALL, [4, 7], [9, 7], [[3, 7]]) == S.INTENT_CALL)
check("без игроков на поле сверять нечего",
      S.verify_intent(S.INTENT_RETREAT, [10, 7], [6, 7], []) == S.INTENT_RETREAT)
# Расстояние берётся до БЛИЖАЙШЕГО игрока: отойти от одного, подойдя к другому, —
# это сближение, и описывать это отступлением нельзя.
check("считается ближайший игрок, а не первый",
      S.verify_intent(S.INTENT_RETREAT, [8, 7], [5, 7], [[12, 7], [3, 7]])
      == S.INTENT_CLOSE)

print("\n=== P. разбор пометки намерения в блоке ХОД")

moves = PARSE.parse_move_block("", ["Гоблин: 5,7 (сближается, зол)",
                                    "Орк 6,11 (в укрытие, осторожен)",
                                    "Скелет 2,2"])
check("намерение доехало строкой, разбор слов живёт в состоянии",
      moves[0].get("traits") == "сближается, зол", moves)
check("второй враг в том же блоке тоже с пометкой",
      moves[1].get("traits") == "в укрытие, осторожен", moves[1])
# Ключа нет вовсе, если пометки не было: запись обязана выглядеть как до этапа 20 —
# её сверяют золотые наборы этапа 19в.
check("без пометки ключа traits нет вовсе",
      moves[2] == {"name": "Скелет", "pos": [2, 2]}, moves[2])
scene = PARSE.parse_scene("### ВСЕМ\nГоблин бросается вперёд.\n"
                          "ХОД:\nГоблин: 5,7 (сближается, зол)\n"
                          "Орк: 9,3 (отступает, напуган)\n"
                          "ТИП: бой\nМЕСТО: Склеп, зал", ["Аня"])
check("пометки доезжают через полный разбор сцены",
      [m.get("traits") for m in scene["moves"]]
      == ["сближается, зол", "отступает, напуган"], scene["moves"])
check("координаты в круглых скобках пометкой не считаются",
      PARSE.parse_move_block("", ["Гоблин (5, 7)"])[0].get("traits") is None,
      PARSE.parse_move_block("", ["Гоблин (5, 7)"]))

print("\n=== Q. промпт просит намерение и обещает сверку")

check("BATTLE_ADDON просит намерение и настроение в скобках",
      "(намерение, настроение)" in P.BATTLE_ADDON)
check("список намерений закрыт и назван целиком",
      all(word in P.BATTLE_ADDON for word in
          (S.INTENT_CLOSE, S.INTENT_ATTACK, S.INTENT_RETREAT, S.INTENT_COVER,
           S.INTENT_FLANK, S.INTENT_HOLD, S.INTENT_FINISH, S.INTENT_CALL,
           S.INTENT_WAIT)),
      [w for w in (S.INTENT_CLOSE, S.INTENT_ATTACK, S.INTENT_RETREAT, S.INTENT_COVER,
                   S.INTENT_FLANK, S.INTENT_HOLD, S.INTENT_FINISH, S.INTENT_CALL,
                   S.INTENT_WAIT) if w not in P.BATTLE_ADDON])
check("список настроений тоже назван целиком",
      all(word in P.BATTLE_ADDON for word in
          (S.MOOD_CALM, S.MOOD_ANGRY, S.MOOD_WARY, S.MOOD_AFRAID,
           S.MOOD_DESPERATE, S.MOOD_CONFIDENT)))
check("своих слов придумывать не разрешают",
      "своих не придумывай" in P.BATTLE_ADDON)
check("модели прямо сказано, что игра сверит слово с ходом",
      "сверит слово с ходом" in P.BATTLE_ADDON)
check("и объяснено, зачем настроение: отход не равен панике",
      "напуган" in P.BATTLE_ADDON and "по-разному" in P.BATTLE_ADDON)

print("\n=== S. промпт тактика: снимок боя без инструкций про прозу")

TACT_STATE = S.default_state()
TACT_STATE["premise"] = "Отряд ищет наместника в затопленных склепах."
TACT_STATE["place"] = "Склеп Марен, зал"
TACT_STATE["story"] = "Из воды поднимаются утопленники."
TACT_STATE["scene_type"] = "бой"
TACT_STATE["players"] = {"Аня": player(description="худая девушка в плаще",
                                       traits="осторожна", skills="взлом замков",
                                       inventory=["факел", "верёвка"],
                                       mood="напряжена", class_name="плут")}
_battle = S.default_battle()
_battle.update({"active": True, "ready": True, "width": 15, "height": 15,
                "walls": [[x, 4] for x in range(3, 11)],
                "units": {"Аня": {"pos": [1, 7], "speed": 6, "is_player": True},
                          "Гоблин": enemy(pos=[10, 7])}})
TACT_STATE["battle"] = _battle
TACT_STATE["battle_log"] = [{"round": 1, "lines": ["Аня: удар по Гоблин — промах."]}]
TACT_STATE["mechanics"] = ["Аня, удар по Гоблин: d20=7 +5 = 12 против КД 13 — промах."]
TACT_STATE["history"] = [{"round": 1, "actions": {"Аня": "бью"}, "rolls": {"Аня": 14},
                          "public": "Клинок скользит по мокрой коже.", "private": {}},
                         # Последний ход в промпт дословно не идёт (он и есть «текущая
                         # сцена»), поэтому для проверки истории нужны двое.
                         {"round": 2, "actions": {"Аня": "отступаю"}, "rolls": {"Аня": 9},
                          "public": "Аня отходит к стене.", "private": {}}]

tact, tact_overflow = P.build(TACT_STATE, {"Аня": "рублю"}, {"Аня": 16}, role=P.TACTICIAN)
single, _ = P.build(TACT_STATE, {"Аня": "рублю"}, {"Аня": 16})

check("роль тактика названа в промпте", "тактик боя" in tact, tact[:60])
check("тактику прямо сказано, что прозу пишет не он",
      "Прозу пишет НЕ ты" in tact)
check("роли рассказчика в промпте тактика нет вовсе", P.ROLE not in tact)
check("спецификации блоков прозы нет: ПРЕДМЕТЫ и ХП тактику не нужны",
      "### ПРЕДМЕТЫ" not in tact and "### ХП" not in tact and "### ВСЕМ" not in tact)
check("метки ТИП и МЕСТО у тактика не просят: тип сцены решает раунд, не он",
      "слово ТИП" not in tact and "слово МЕСТО" not in tact)
check("блок ХОД просят одним блоком и ничем больше",
      "РОВНО ОДНИМ блоком" in tact and "слово ХОД" in tact)
check("снимок карты на месте", "Схема поля" in tact and "Гоблин (враг)" in tact)
# Цена движения названа ЧИСЛАМИ, а не словом «труднопроходимо». Живой прогон показал,
# что без чисел тактик ведёт врагов на шесть клеток через болото и код отбивает каждый
# ход: раунд проходит с врагами, стоящими на месте.
check("цена шага названа числами: бюджет, диагональ, двойная цена болота",
      "БЮДЖЕТ шагов" in tact and "ВДВОЕ" in tact and "попеременно 1 и 2" in tact,
      tact[tact.find("При перемещении"):][:200])
check("журнал боя на месте: это память бойцов",
      "Ход боя, это уже случилось" in tact and "промах" in tact)
check("заявки игроков видны: тактик должен знать, что делает отряд",
      "рублю" in tact)
check("здоровье отряда видно: по нему выбирают, кого добивать",
      "Аня — плут, 12/13 HP" in tact, tact[tact.find("Отряд"):][:80])
check("характер, сумка и настроение отобраны: это опоры прозы",
      "осторожна" not in tact and "верёвка" not in tact and "напряжена" not in tact)
check("дословной истории прошлых раундов нет",
      "Предыдущие ходы" not in tact and "мокрой коже" not in tact)
check("завязки кампании у тактика нет: она про сюжет, не про клетки",
      "наместника" not in tact)
check("тактику не обещают, что проза и ХОД совпадут: прозы у него нет",
      "проза и блок ХОД" not in tact)
check("переполнения тактик не считает: сжатием занимается общий build",
      tact_overflow == [])
check("промпт тактика дешевле единого вдвое или больше",
      P.estimate_tokens(tact) * 2 <= P.estimate_tokens(single),
      (P.estimate_tokens(tact), P.estimate_tokens(single)))

# Фаза построения поля: тот же тактик, но просят КАРТУ, а не ХОД.
_battle["ready"] = False
setup, _ = P.build(TACT_STATE, {}, {}, role=P.TACTICIAN)
check("на неготовом поле тактика просят блок КАРТА",
      "слово КАРТА" in setup and "слово ХОД" not in setup)
check("образцы формы места на месте и у тактика",
      "пещера" in setup and "лабиринт" in setup)
check("число врагов тактик берёт из описания сцены, а не «из прозы»",
      "названо в описании сцены" in setup and "назвал в прозе" not in setup)
_battle["ready"] = True

print("\n=== T. промпт комментатора: проза по журналу, без предметов и ХП")

narr, _ = P.build(TACT_STATE, {"Аня": "рублю"}, {"Аня": 16}, role=P.NARRATOR)
check("роль рассказчика у комментатора та же", P.ROLE in narr)
check("блок ПРЕДМЕТЫ отобран", "### ПРЕДМЕТЫ" not in narr)
check("блок ХП отобран: здоровье ведёт код", "### ХП: Имя" not in narr)
check("блок СОСТОЯНИЕ остался: эффектов код не выдаёт", "### СОСТОЯНИЕ" in narr)
check("личный блок остался: тайны рассказывает он же", "### ТОЛЬКО" in narr)
check("метки ТИП и МЕСТО остались: конец боя объявляет он",
      "слово ТИП" in narr and "слово МЕСТО" in narr)
check("здоровье игроков он ВИДИТ", "12/13 HP" in narr)
check("инструкции водить противников у комментатора нет",
      "слово ХОД и двоеточие" not in narr)
check("ему прямо сказано не двигать противников",
      "Противников не двигай" in narr)
check("журнал назван истиной", "Журнал — истина" in narr)
check("промах велено называть промахом", "Промах называй промахом" in narr)
check("смысл намерения переворачивать запрещено",
      "Смысл не переворачивай" in narr)
check("дословная история у комментатора ОСТАЛАСЬ: проза продолжает кампанию",
      "мокрой коже" in narr)
check("завязка у комментатора осталась", "наместника" in narr)
check("комментатор дешевле единого промпта",
      P.estimate_tokens(narr) < P.estimate_tokens(single),
      (P.estimate_tokens(narr), P.estimate_tokens(single)))
# Формат комментатора и формат торговли РАЗОШЛИСЬ этапом 26: у обоих нет ХП («не будь
# вторым источником урона»), но торговле нужен блок ТОРГОВЕЦ, а бою — нет, лавок на арене
# не бывает. Раньше требование было одно и константа одна на двоих.
check("у комментатора нет ни ХП, ни торговца",
      "### ХП" not in P.FORMAT_NO_GOODS and "### ТОРГОВЕЦ" not in P.FORMAT_NO_GOODS)
check("в торговле торговец есть, а ХП нет",
      P.format_for("торговля") == P.FORMAT_TRADE
      and "### ТОРГОВЕЦ" in P.FORMAT_TRADE and "### ХП" not in P.FORMAT_TRADE)
check("роль без указания собирается как раньше, байт в байт",
      P.build(TACT_STATE, {"Аня": "рублю"}, {"Аня": 16})[0] == single)

print("\n=== X. модель боя и следующая модель цепочки")

from dnd import config as CFG  # noqa: E402
from dnd.google_backend import model_chain, next_model  # noqa: E402

check("боевая модель по умолчанию — 3.5 flash lite",
      CFG.DEFAULT_BATTLE_MODEL == "gemini-3.5-flash-lite", CFG.DEFAULT_BATTLE_MODEL)
check("настройка боевой модели читается", CFG.load_config().battle_model,
      CFG.load_config().battle_model)

_settings = CFG.load_config()._replace(model="перв",
                                       fallback_models=["втор", "трет"])
check("следующая после первой — вторая",
      next_model(_settings, "перв") == "втор", model_chain(_settings))
check("следующая после последней — никакой",
      next_model(_settings, "трет") is None)
check("незнакомая модель отправляет к началу цепочки",
      next_model(_settings, "чужая") == "перв")
check("та же модель второй раз не предлагается",
      next_model(_settings._replace(model="одна", fallback_models=["одна"]), "одна")
      is None)


print("\n=== Y. живые враги и конец боя как факт состояния")

_over = S.default_battle()
_over.update({"active": True, "ready": True})
_over["units"] = {"Аня": {"pos": [3, 7], "speed": 6, "is_player": True},
                  "Гоблин": enemy()}
check("врагов отбирает enemy_units, игроков в них нет",
      list(S.enemy_units(_over)) == ["Гоблин"], S.enemy_units(_over))
check("мусор вместо поля даёт пустой список врагов",
      S.enemy_units("строка") == {} and S.enemy_units(None) == {})
check("битый юнит врагом не считается: иначе бой не кончился бы никогда",
      S.enemy_units({"units": {"Тень": "строка"}}) == {})
check("бой с живым врагом не кончен", not S.battle_over(_over))

_won = json.loads(json.dumps(_over))
_won["units"].pop("Гоблин")
check("готовое поле без врагов — конец боя", S.battle_over(_won))
check("непостроенное поле концом боя не считается: врагов там ещё не расставляли",
      not S.battle_over(dict(_won, ready=False)))
check("неактивная карта концом боя не считается",
      not S.battle_over(dict(_won, active=False)))
check("мусор вместо поля бой не кончает", not S.battle_over("строка"))


async def scenario():
    print("\n=== E. сервер пишет в лог то же, что объявляет игрокам")
    srv = GameServer("тест")
    srv.state = S.default_state()
    w = W()
    srv.clients[w] = "Аня"
    hero = player()
    srv.state["players"]["Аня"] = hero

    def field(**kw):
        battle = S.default_battle()
        battle.update({"active": True, "ready": True, "width": 15, "height": 15})
        battle["units"] = {"Аня": {"pos": [3, 7], "speed": 6, "is_player": True},
                           "Гоблин": enemy()}
        battle.update(kw)
        return battle

    # Вне боя лог не пополняется вовсе: проверка стоит в log_battle, а не на местах.
    srv.state["battle"] = S.default_battle()
    srv.state["battle_log"] = []
    srv.log_battle("это не бой")
    check("вне боя в лог не пишется", srv.state["battle_log"] == [],
          srv.state["battle_log"])

    srv.state["players"]["Аня"] = player()
    srv.state["players"]["Аня"] = player()
    srv.state["battle"] = field()
    srv.state["battle_log"] = []
    srv.acted_this_round.clear()
    w.sent.clear()
    await srv.attack_cmd(w, "Аня", "Гоблин")
    log = flat(srv.state)
    check("удар игрока попал в лог", "Аня:" in log and "Гоблин" in log, log)
    check("в логе назван исход, а не только попытка",
          "урона" in log or "промах" in log, log)
    # Главный запрет шага 2 боевой базы держится и здесь: hp врага моделям не показывают.
    check("чисел здоровья врага в логе нет, только слово состояния",
          "40" not in log and "хп" not in log.lower(), log)
    if "урона" in log:
        unit = srv.state["battle"]["units"].get("Гоблин") or {}
        word = S.unit_wound_word(unit)
        check("состояние цели названо словом, если оно есть",
              (not word) or word in log, (word, log))

    print("\n=== F. заявки в логе, тайные — нет")
    srv.state["battle"] = field()
    srv.state["battle_log"] = []
    srv.state["players"]["Бор"] = player()
    srv.state["battle"]["units"]["Бор"] = {"pos": [3, 8], "speed": 6, "is_player": True}
    module = __import__("dnd.server", fromlist=["generate_scene"])
    saved = module.generate_scene

    async def fake(state, actions, rolls, model=None, secret=(), roll_details=None,
                   thinking_budget=0, role=None):
        from dnd.parse import parse_scene as ps
        return ps("### ВСЕМ\nБой продолжается.", list(state["players"])), None, "модель"

    module.generate_scene = fake
    try:
        srv.actions["Аня"] = "бью гоблина мечом"
        srv.actions["Бор"] = "ищу тайный ход за колонной"
        srv.secret.add("Бор")
        await srv.resolve_round()
    finally:
        module.generate_scene = saved
    log = flat(srv.state)
    check("открытая заявка попала в лог", "бью гоблина мечом" in log, log)
    check("тайная заявка в лог НЕ попала: он уходит в промпт целиком",
          "тайный ход" not in log, log)
    srv.state["players"].pop("Бор", None)

    print("\n=== G. ход врага и удар врага пишутся по одному разу")
    srv.state["battle"] = field()
    srv.state["battle"]["units"]["Гоблин"]["pos"] = [8, 7]
    srv.state["battle_log"] = []
    moved, _rejected = srv.apply_enemy_moves([{"name": "Гоблин", "pos": [6, 7]}])
    for enemy_name, target in moved:
        srv.log_battle(f"{enemy_name}: перешёл → [{target[0]},{target[1]}].")
    check("ход врага записан с новой клеткой",
          "Гоблин: перешёл → [6,7]." in flat(srv.state), flat(srv.state))

    srv.state["battle"] = field()
    srv.state["battle"]["units"]["Гоблин"]["attack_bonus"] = 7
    srv.state["battle_log"] = []
    hero["hp"] = 12
    w.sent.clear()
    done = await srv.enemy_attacks()
    log = flat(srv.state)
    check("удар врага записан", done and "Гоблин" in log, log)
    # Одно событие — одна строка. Попадание пишет announce_hp, промах — enemy_attacks,
    # и оба пути в логе не должны пересечься.
    check("удар врага записан РОВНО один раз",
          sum(1 for entry in srv.state["battle_log"]
              for text in entry["lines"] if text.startswith("Гоблин")) == 1,
          srv.state["battle_log"])
    if done and done[0][2]:
        check("формулировка в логе та же, что уехала игрокам",
              any(text in w.texts() for entry in srv.state["battle_log"]
                  for text in entry["lines"]), (log, w.texts()))

    print("\n=== H. перемещение игрока: одна строка на итоговую клетку")
    srv.state["battle"] = field()
    srv.state["battle_log"] = []
    srv.moved_this_round.clear()
    srv.move_anchor.clear()
    srv.actions.clear()
    w.sent.clear()
    await srv.battle_cmd(w, "Аня", "move Аня 4 7")
    await srv.battle_cmd(w, "Аня", "move Аня 5 7")
    await srv.battle_cmd(w, "Аня", "move Аня 6 7")
    steps = [text for entry in srv.state["battle_log"] for text in entry["lines"]
             if "перешёл" in text]
    check("три примерки дали одну строку", len(steps) == 1, steps)
    check("в строке видно откуда и куда: тактику нужен путь, не точка",
          "[3,7]" in steps[0] and "[6,7]" in steps[0], steps)

    print("\n=== I. новая схватка начинает лог с нуля")
    srv.state["battle"] = field()
    srv.state["battle_log"] = []
    S.log_battle_line(srv.state, srv.state["round"], "Гоблин: убит.")
    w.sent.clear()
    await srv.battle_cmd(w, "Аня", "start")
    check("ручной старт боя чистит лог прошлой схватки",
          srv.state["battle_log"] == [], srv.state["battle_log"])

    # Автоматический старт по типу сцены — тот же случай, и забыть его нельзя:
    # именно так бой начинается в живой игре.
    srv.state["battle"] = S.default_battle()
    srv.state["scene_type"] = "покой"
    srv.state["battle_log"] = [{"round": 1, "lines": ["Гоблин: убит."]}]
    module.generate_scene = fake

    async def fake_battle(state, actions, rolls, model=None, secret=(), roll_details=None,
                          thinking_budget=0, role=None):
        from dnd.parse import parse_scene as ps
        return ps("### ВСЕМ\nИз воды выходят твари.\nТИП: бой\nМЕСТО: Склеп, зал",
                  list(state["players"])), None, "модель"

    async def fake_hold(state, actions, rolls, model=None, secret=(), roll_details=None,
                        thinking_budget=0, role=None):
        """Враг стоит там, где стоит, но намерение называет."""
        from dnd.parse import parse_scene as ps
        return ps("### ВСЕМ\nГоблин не двигается.\n"
                  "ХОД:\nГоблин: 4,7 (держит дистанцию, осторожен)",
                  list(state["players"])), None, "модель"

    module.generate_scene = fake_battle
    try:
        srv.actions["Аня"] = "иду вперёд"
        await srv.resolve_round()
    finally:
        module.generate_scene = saved
    stale = [text for entry in (srv.state.get("battle_log") or [])
             for text in entry["lines"] if "убит" in text]
    check("автоматический старт боя тоже чистит лог", stale == [], stale)

    print("\n=== R. намерения на сервере: сверка, лог, влияние на удар")
    srv.state["scene_type"] = "бой"
    srv.state["battle"] = field()
    srv.state["battle"]["units"]["Гоблин"]["pos"] = [10, 7]
    srv.state["battle_log"] = []
    # Модель говорит «отступает», а клетка ближе к игроку. Врёт слово: фигурку двигает код.
    applied, _rejected = srv.apply_enemy_moves(
        [{"name": "Гоблин", "pos": [6, 7], "traits": "отступает, напуган"}])
    check("ход применён", applied == [("Гоблин", [6, 7])], applied)
    check("намерение исправлено по факту шага",
          srv.enemy_intents["Гоблин"][0] == S.INTENT_CLOSE, srv.enemy_intents)
    check("настроение при этом не трогают: это дело модели",
          srv.enemy_intents["Гоблин"][1] == S.MOOD_AFRAID, srv.enemy_intents)

    # Честный отход остаётся отходом, и в лог идёт вместе с настроением: именно этой
    # строки не хватало, чтобы «тактически отступил» не стало «в панике убегает».
    srv.state["battle"] = field()
    srv.state["battle"]["units"]["Гоблин"]["pos"] = [5, 7]
    srv.state["battle_log"] = []
    applied, _rejected = srv.apply_enemy_moves(
        [{"name": "Гоблин", "pos": [10, 7], "traits": "отступает, спокоен"}])
    check("честный отход не переписан",
          srv.enemy_intents["Гоблин"] == (S.INTENT_RETREAT, S.MOOD_CALM),
          srv.enemy_intents)
    for enemy_name, target in applied:
        srv.log_battle(f"{enemy_name}: перешёл → [{target[0]},{target[1]}]"
                       f"{srv.intent_mark(enemy_name)}.")
    check("намерение и настроение попали в лог рядом с клеткой",
          "(отступает, спокоен)" in flat(srv.state), flat(srv.state))

    # Пометки нет вовсе — намерение всё равно есть, безобидное.
    srv.state["battle"] = field()
    srv.apply_enemy_moves([{"name": "Гоблин", "pos": [5, 7]}])
    check("без пометки намерение безобидное",
          srv.enemy_intents["Гоблин"] == (S.INTENT_WAIT, S.MOOD_CALM),
          srv.enemy_intents)
    check("разбор нового блока ХОД сбрасывает прошлые намерения",
          list(srv.enemy_intents) == ["Гоблин"], srv.enemy_intents)

    # Единственное место, где слово ВЛИЯЕТ на механику: ближний боец, ушедший в укрытие,
    # не бьёт в упор в том же раунде. Раньше он «отступал» в прозе и тут же атаковал.
    srv.state["battle"] = field()
    hero["hp"] = 12
    srv.enemy_intents = {"Гоблин": (S.INTENT_COVER, S.MOOD_WARY)}
    check("ближний враг с намерением отхода не атакует",
          await srv.enemy_attacks() == [], srv.enemy_intents)
    srv.enemy_intents = {"Гоблин": (S.INTENT_CLOSE, S.MOOD_ANGRY)}
    check("с намерением сближения атакует как обычно",
          await srv.enemy_attacks() != [])
    # Дальнобойного это не касается: стрелять из укрытия и есть его работа.
    srv.state["battle"] = field()
    srv.state["battle"]["units"]["Гоблин"]["ranged"] = True
    srv.state["battle"]["units"]["Гоблин"]["pos"] = [9, 7]
    srv.enemy_intents = {"Гоблин": (S.INTENT_HOLD, S.MOOD_CALM)}
    check("дальнобойный стреляет и держа дистанцию",
          await srv.enemy_attacks() != [], srv.enemy_intents)

    # Враг, который остался на месте, тоже попадает в лог: ход с текущей клетки законен,
    # и рассказчику о нём знать надо.
    #
    # Слово при этом СВЕРЯЕТСЯ (этап 26): гоблин стоит в [4,7] вплотную к Ане в [3,7] и
    # называет «держит дистанцию» — а никакой дистанции он не держит, он в рукопашной.
    # Раньше такое слово давало ему право не бить (enemy_attacks пропускает намерения
    # отдаления), и живая партия увидела ровно это: «они снова не нанесли удар и даже
    # не попытались атаковать». Теперь слово отдаления вплотную становится «атакует».
    srv.state["players"]["Аня"] = player()
    srv.state["battle"] = field()
    srv.state["battle_log"] = []
    srv.state["mechanics"] = []
    srv.actions.clear()
    srv.enemy_intents = {}
    module.generate_scene = fake_hold
    try:
        srv.actions["Аня"] = "жду"
        await srv.resolve_round()
    finally:
        module.generate_scene = saved
    log = flat(srv.state)
    check("стоящий на месте враг назван в логе с намерением",
          "не сходил с места" in log, log)
    check("«держит дистанцию» вплотную исправлено на «атакует»",
          "атакует" in log and "держит дистанцию" not in log, log)

    print("\n=== U. AI двигает кодом, комментатор рассказывает одним запросом")
    srv.state["scene_type"] = "бой"
    srv.state["players"]["Аня"] = player()
    srv.state["battle"] = field()
    srv.state["battle"]["units"]["Гоблин"]["pos"] = [10, 7]
    srv.state["battle_log"] = []
    srv.state["mechanics"] = []
    srv.actions.clear()
    srv.enemy_intents = {}
    srv.state["players"]["Аня"]["hp"] = 12
    calls = []

    async def one_call(state, actions, rolls, model=None, secret=(), roll_details=None,
                       thinking_budget=0, role=None):
        """Готовый бой обращается только к комментатору."""
        from dnd.parse import parse_scene as ps
        calls.append((role, model, thinking_budget))
        return ps("### ВСЕМ\nГоблин с рычанием бросается вперёд.\nТИП: бой",
                  list(state["players"])), None, "модель"

    module.generate_scene = one_call
    try:
        srv.actions["Аня"] = "жду с копьём"
        await srv.resolve_round()
    finally:
        module.generate_scene = saved
    roles = [role for role, _model, _budget in calls]
    check("боевой раунд делает один запрос комментатору", len(calls) == 1, calls)
    check("LLM получает только роль комментатора", roles == [P.NARRATOR], roles)
    check("детерминированный AI применил ход: фигурка сдвинулась",
          srv.state["battle"]["units"]["Гоблин"]["pos"] == [4, 7],
          srv.state["battle"]["units"]["Гоблин"]["pos"])
    log = flat(srv.state)
    check("ход тактика записан в журнал ДО прозы комментатора",
          "Гоблин: перешёл → [4,7] (атакует, зол)." in log, log)
    check("проза комментатора уехала в сцену",
          "бросается вперёд" in srv.state["story"], srv.state["story"])
    check("у комментатора бюджет размышлений комментатора",
          calls[0][2] == SRV.NARRATOR_THINKING_BUDGET, calls[0])

    # Блок ХОД от комментатора отбрасывается: иначе фигурки сдвинулись бы дважды.
    srv.state["players"]["Аня"] = player()
    srv.state["battle"] = field()
    srv.state["battle"]["units"]["Гоблин"]["pos"] = [10, 7]
    srv.state["battle_log"] = []
    srv.actions.clear()

    async def narrator_moves(state, actions, rolls, model=None, secret=(),
                             roll_details=None, thinking_budget=0, role=None):
        from dnd.parse import parse_scene as ps
        if role == P.TACTICIAN:
            return ps("ХОД:\nГоблин: 9,7 (сближается, зол)",
                      list(state["players"])), None, "боевая-модель"
        return ps("### ВСЕМ\nГоблин бежит.\nХОД:\nГоблин: 5,7 (атакует, зол)\nТИП: бой",
                  list(state["players"])), None, "модель"

    module.generate_scene = narrator_moves
    try:
        srv.actions["Аня"] = "жду"
        await srv.resolve_round()
    finally:
        module.generate_scene = saved
    check("блок ХОД от комментатора отброшен: фигурка стоит там, куда её поставил AI",
          srv.state["battle"]["units"]["Гоблин"]["pos"] == [4, 7],
          srv.state["battle"]["units"]["Гоблин"]["pos"])

    print("\n=== V. отказ комментатора: вторая модель, потом раунд без прозы")
    srv.state["players"]["Аня"] = player()
    srv.state["battle"] = field()
    srv.state["battle"]["units"]["Гоблин"]["pos"] = [10, 7]
    srv.state["battle_log"] = []
    srv.actions.clear()
    spare_calls = []

    async def narrator_empty_once(state, actions, rolls, model=None, secret=(),
                                  roll_details=None, thinking_budget=0, role=None):
        """Комментатор на основной модели молчит, на резервной отвечает."""
        from dnd.parse import parse_scene as ps
        if role == P.TACTICIAN:
            return ps("ХОД:\nГоблин: 8,7 (сближается, зол)",
                      list(state["players"])), None, "боевая-модель"
        spare_calls.append(model)
        if len(spare_calls) == 1:
            return ps("", list(state["players"])), None, "модель"
        return ps("### ВСЕМ\nРезервная модель описала натиск.\nТИП: бой",
                  list(state["players"])), None, model

    module.generate_scene = narrator_empty_once
    try:
        srv.actions["Аня"] = "жду"
        await srv.resolve_round()
    finally:
        module.generate_scene = saved
    check("пустой ответ комментатора пробуется ВТОРОЙ моделью",
          len(spare_calls) == 2, spare_calls)
    check("вторая модель отличается от первой",
          spare_calls[1] and spare_calls[1] != spare_calls[0], spare_calls)
    check("проза со второй модели дошла до игроков",
          "Резервная модель описала" in srv.state["story"], srv.state["story"])

    # Обе модели молчат: раунд состоялся, прозы нет (вариант 1 пользователя).
    srv.state["players"]["Аня"] = player()
    srv.state["battle"] = field()
    srv.state["battle"]["units"]["Гоблин"]["pos"] = [10, 7]
    srv.state["battle_log"] = []
    srv.actions.clear()
    srv.state["story"] = "прошлая сцена"
    round_before = srv.state["round"]
    w.sent.clear()

    async def narrator_dead(state, actions, rolls, model=None, secret=(),
                            roll_details=None, thinking_budget=0, role=None):
        from dnd.parse import parse_scene as ps
        if role == P.TACTICIAN:
            return ps("ХОД:\nГоблин: 8,7 (сближается, зол)",
                      list(state["players"])), None, "боевая-модель"
        return None, "модель недоступна", None

    module.generate_scene = narrator_dead
    try:
        srv.actions["Аня"] = "бью с разбега"
        await srv.resolve_round()
    finally:
        module.generate_scene = saved
    check("ход AI в силе: раунд состоялся",
          srv.state["battle"]["units"]["Гоблин"]["pos"] == [4, 7],
          srv.state["battle"]["units"]["Гоблин"]["pos"])
    check("раунд сдвинулся, а не сгорел", srv.state["round"] == round_before + 1,
          (round_before, srv.state["round"]))
    check("заявка НЕ вернулась в очередь: повтор сдвинул бы врагов дважды",
          srv.actions == {}, srv.actions)
    check("прошлая проза не затёрта пустой", srv.state["story"] == "прошлая сцена",
          srv.state["story"])
    check("игрокам сказали, что раунд прошёл без прозы",
          "не описал раунд" in w.texts(), w.texts())
    check("сервер не остался в состоянии «раунд идёт»", srv.resolving is False)

    print("\n=== W. вне боя запрос по-прежнему ОДИН")
    srv.state["scene_type"] = "покой"
    srv.state["battle"] = S.default_battle()
    srv.actions.clear()
    peace_calls = []

    async def count_peace(state, actions, rolls, model=None, secret=(), roll_details=None,
                          thinking_budget=0, role=None):
        from dnd.parse import parse_scene as ps
        peace_calls.append(role)
        return ps("### ВСЕМ\nТихий вечер у костра.\nТИП: покой",
                  list(state["players"])), None, "модель"

    module.generate_scene = count_peace
    try:
        srv.actions["Аня"] = "чиню сапог"
        await srv.resolve_round()
    finally:
        module.generate_scene = saved
    check("в покое ровно один запрос и без роли", peace_calls == [None], peace_calls)
    check("вне боя бюджет размышлений мирный",
          srv.state.get("scene_type") == "покой")

    # Бой ТОЛЬКО объявлен, поля ещё нет: сцену пишет единый рассказчик, поле достраивает
    # тактик отдельным запросом. Делить нечего — противников на карте пока нет.
    srv.state["scene_type"] = "покой"
    srv.state["battle"] = S.default_battle()
    srv.actions.clear()
    start_calls = []

    async def battle_starts(state, actions, rolls, model=None, secret=(), roll_details=None,
                            thinking_budget=0, role=None):
        from dnd.parse import parse_scene as ps
        start_calls.append(role)
        if role == P.TACTICIAN:
            w_, h_ = state["battle"]["width"], state["battle"]["height"]
            return ps(f"КАРТА:\nСТЕНЫ: 5,5 6,5\nВРАГ: Скелет {w_ - 2},{h_ // 2} "
                      f"(обычный, ближний)", list(state["players"])), None, "боевая-модель"
        return ps("### ВСЕМ\nИз тьмы выходит скелет.\nТИП: бой\nМЕСТО: Склеп, зал",
                  list(state["players"])), None, "модель"

    module.generate_scene = battle_starts
    try:
        srv.actions["Аня"] = "иду вперёд"
        await srv.resolve_round()
    finally:
        module.generate_scene = saved
    check("в раунде объявления боя сцену пишет единый рассказчик",
          start_calls[0] is None, start_calls)
    check("поле достраивает ТАКТИК тем же ходом",
          P.TACTICIAN in start_calls, start_calls)
    check("поле построено", srv.state["battle"].get("ready") is True,
          srv.state["battle"].get("ready"))
    check("враг встал на поле",
          any(not u.get("is_player")
              for u in (srv.state["battle"].get("units") or {}).values()),
          srv.state["battle"].get("units"))

    print("\n=== Z. конец боя решает код, а не метка ТИП")
    # Последний враг падает от удара игрока. Раунд после этого обязан кончить бой сам,
    # не спрашивая рассказчика: до шага 4 карта висела на экране, пока модель не
    # напишет «ТИП: покой», а она забывала.
    srv.state["scene_type"] = "бой"
    srv.state["battle"] = field()
    srv.state["battle"]["units"]["Гоблин"]["hp"] = 1
    srv.state["battle"]["units"]["Гоблин"]["pos"] = [4, 7]
    srv.state["battle_log"] = []
    srv.state["mechanics"] = []
    srv.actions.clear()
    srv.acted_this_round.clear()
    srv.enemy_intents = {}
    w.sent.clear()
    await srv.send_state()
    check("сервер заметил, что противники на поле были", srv.battle_had_foes)
    # Убиваем единственным законным путём. Через /attack здесь нельзя: бросок попадания
    # случаен, и тест на конце боя стал бы плавающим. Что удар игрока доводит врага до
    # смерти этим же вызовом, проверяет блок N этапа 19.
    killed = S.apply_unit_hp(srv.state["battle"], "Гоблин", -50)
    check("враг с 1 хп убит и снят с поля",
          killed.get("dead") and "Гоблин" not in (srv.state["battle"].get("units") or {}),
          srv.state["battle"].get("units"))
    check("бой ещё активен: кончает его раунд, а не удар",
          srv.state["battle"]["active"] is True)
    check("состояние знает, что бой закончился", srv.battle_finished())

    end_calls = []

    async def after_victory(state, actions, rolls, model=None, secret=(),
                            roll_details=None, thinking_budget=0, role=None):
        from dnd.parse import parse_scene as ps
        end_calls.append(role)
        return ps("### ВСЕМ\nПоследний гоблин затих под ногами.\nТИП: покой",
                  list(state["players"])), None, "модель"

    w.sent.clear()
    module.generate_scene = after_victory
    try:
        srv.actions["Аня"] = "оглядываюсь"
        await srv.resolve_round()
    finally:
        module.generate_scene = saved
    check("победный раунд идёт ОДНИМ запросом без роли: делить уже нечего",
          end_calls == [None], end_calls)
    check("карта снята", srv.state["battle"]["active"] is False)
    check("поле помечено непостроенным", srv.state["battle"]["ready"] is False)
    check("инициатива стёрта: следующий бой кинет свою",
          srv.state["battle"]["initiative"] == {})
    check("тип сцены стал мирным сам", srv.state["scene_type"] == "покой",
          srv.state["scene_type"])
    check("игрокам объявлено окончание боя",
          "бой окончен" in w.texts().lower(), w.texts())
    check("признак «враги были» сброшен вместе с боем", srv.battle_had_foes is False)

    # Обратный случай: рассказчик пишет мирный тип, а враги живы. Слово не принимается.
    srv.state["scene_type"] = "бой"
    srv.state["battle"] = field()
    srv.state["battle"]["units"]["Гоблин"]["pos"] = [10, 7]
    srv.state["battle_log"] = []
    srv.actions.clear()
    srv.enemy_intents = {}
    await srv.send_state()

    async def peace_too_early(state, actions, rolls, model=None, secret=(),
                              roll_details=None, thinking_budget=0, role=None):
        from dnd.parse import parse_scene as ps
        if role == P.TACTICIAN:
            return ps("ХОД:\nГоблин: 9,7 (сближается, зол)",
                      list(state["players"])), None, "боевая-модель"
        return ps("### ВСЕМ\nВсё как будто стихло.\nТИП: покой",
                  list(state["players"])), None, "модель"

    module.generate_scene = peace_too_early
    try:
        srv.actions["Аня"] = "оглядываюсь"
        await srv.resolve_round()
    finally:
        module.generate_scene = saved
    check("мирный тип при живом враге отклонён: бой продолжается",
          srv.state["battle"]["active"] is True
          and srv.state["scene_type"] == "бой", srv.state["scene_type"])
    check("враг остался на поле",
          "Гоблин" in (srv.state["battle"].get("units") or {}))

    # Победный раунд не должен тут же начинать новый бой по инерции модели.
    srv.state["scene_type"] = "бой"
    srv.state["battle"] = field()
    srv.state["battle"]["units"]["Гоблин"]["hp"] = 1
    srv.state["battle"]["units"]["Гоблин"]["pos"] = [4, 7]
    srv.actions.clear()
    srv.acted_this_round.clear()
    srv.enemy_intents = {}
    await srv.send_state()
    S.apply_unit_hp(srv.state["battle"], "Гоблин", -50)

    async def new_fight_at_once(state, actions, rolls, model=None, secret=(),
                                roll_details=None, thinking_budget=0, role=None):
        from dnd.parse import parse_scene as ps
        return ps("### ВСЕМ\nИз-за угла выходят ещё двое.\nТИП: бой",
                  list(state["players"])), None, "модель"

    module.generate_scene = new_fight_at_once
    try:
        srv.actions["Аня"] = "оглядываюсь"
        await srv.resolve_round()
    finally:
        module.generate_scene = saved
    check("новый бой в победном раунде не начинается",
          srv.state["battle"]["active"] is False, srv.state["battle"]["active"])

    # Пустое поле (модель не расставила врагов) само не закрывается: его ждёт хост
    # с /enemy. Иначе бой обрывался бы, не начавшись.
    empty_field = field()
    empty_field["units"] = {"Аня": {"pos": [3, 7], "speed": 6, "is_player": True}}
    srv.state["battle"] = empty_field
    srv.battle_had_foes = False
    await srv.send_state()
    check("бой без единого расставленного врага сам не кончается",
          not srv.battle_finished())

    # /battle end хоста проходит тем же путём: карта, инициатива и тип сцены.
    srv.state["scene_type"] = "бой"
    srv.state["battle"] = field()
    w.sent.clear()
    await srv.battle_cmd(w, "Аня", "end")
    check("/battle end снял карту", srv.state["battle"]["active"] is False)
    check("/battle end вернул мирный тип", srv.state["scene_type"] == "покой",
          srv.state["scene_type"])
    check("/battle end стёр инициативу", srv.state["battle"]["initiative"] == {})


asyncio.run(scenario())

print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("этап 20: лог боя ведётся, геометрия локаций принимается и правится алгоритмом")
