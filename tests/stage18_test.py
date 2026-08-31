"""Этап 18: тактическая карта 2D — сетка, валидация, поиск пути, автозапуск.

Карта автоматически активируется когда тип сцены = «бой». Сервер валидирует ходы:
не сквозь стену, в пределах скорости, не на занятую клетку. BFS-поиск пути для
проверки достижимости. Клиент рисует Canvas с плавной интерполяцией.
"""
import asyncio
import json
import os
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="dnd_stage18_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import prompt as P, state as S  # noqa: E402
from dnd import rules as R  # noqa: E402
from dnd.parse import MOVES_MAX as S_PARSE_MOVES_MAX  # noqa: E402
from dnd.server import GameServer, BATTLE_THINKING_BUDGET as SRV_BATTLE_THINKING, \
    PEACE_THINKING_BUDGET as SRV_PEACE_THINKING  # noqa: E402

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


def player(**fields):
    return dict(S.new_player(), **fields)


class FixedRng:
    """Подменный генератор кубиков: дословные значения по порядку, как в stage10_test.

    Нужен инициативе: она сравнивает два броска, и без подмены проверить «ничья за
    игроками» было бы нечем — случайный прогон подтверждал бы это раз в двадцать раз.
    """

    def __init__(self, values):
        self.values = list(values)

    def randint(self, low, high):
        value = self.values.pop(0) if len(self.values) > 1 else self.values[0]
        return max(low, min(high, value))


class W:
    def __init__(self):
        self.sent = []

    def write(self, data):
        self.sent.append(json.loads(data.decode()))

    async def drain(self):
        pass

    def of(self, kind):
        return [m for m in self.sent if m.get("type") == kind]


print("\n=== A. схема карты и чистка")
empty = S.default_battle()
check("пустая карта неактивна", empty["active"] is False and empty["units"] == {})
check("мусор даёт дефолт", S.clean_battle("строка")["width"] == 20)
check("стены вне сетки выбрасываются",
      [w for w in S.clean_battle({"walls": [[5, 5], [-1, 3], [25, 25], [10, 10]]})["walls"]]
      == [[5, 5], [10, 10]])

b = {"active": True, "width": 20, "height": 20,
     "walls": [[10, 10]], "terrain": {"болото": [[18, 20]]},
     "units": {"Lich": {"pos": [3, 10], "speed": 6, "is_player": True}}}
cleaned = S.clean_battle(b)
check("юниты сохранены", set(cleaned["units"]) == {"Lich"}, cleaned["units"])

print("\n=== B. validate_move: стены, границы, занятость, скорость")
check("свободная клетка разрешена", S.validate_move(cleaned, "Lich", [4, 11])[0])
check("стена запрещена", not S.validate_move(cleaned, "Lich", [10, 10])[0])
check("за границей запрещено", not S.validate_move(cleaned, "Lich", [-1, 5])[0])
check("дальше скорости запрещено",
      not S.validate_move(cleaned, "Lich", [15, 15])[0])

print("\n=== C. BFS-поиск пути вокруг стены")
path = S.bfs_path(cleaned, [3, 10], [13, 12], "Lich")
check("путь существует вокруг стены", path is not None and len(path) > 3,
      f"длина={len(path) if path else 0}")
check("путь начинается со старта", path[0] == [3, 10] if path else False)
check("путь заканчивается целью", path[-1] == [13, 12] if path else False)

print("\n=== D. автозапуск боя по типу события")


async def scenario():
    srv = GameServer("тест")
    srv.state = S.default_state()
    w = W()
    srv.clients[w] = "Аня"
    srv.state["players"]["Аня"] = player()
    srv.actions["Аня"] = "атакую"

    module = __import__("dnd.server", fromlist=["generate_scene"])
    saved = module.generate_scene

    async def fake(state, actions, rolls, model=None, secret=(), roll_details=None, thinking_budget=0, role=None):
        return PA_parse_scene(
            "### ВСЕМ\nОгр преграждает путь!\n### ТИП: бой",
            list(state["players"])), None, "модель"

    import dnd.parse as PA_mod
    PA_parse_scene = PA_mod.parse_scene
    saved_parse = None

    # Подменяем generate_scene чтобы вернуть ТИП: бой
    async def fake_with_type(state, actions, rolls, model=None, secret=(), roll_details=None, thinking_budget=0, role=None):
        from dnd.parse import parse_scene as ps
        return ps("### ВСЕМ\nОгр преграждает путь!\n### ТИП: бой",
                  list(state["players"])), None, "модель"

    module.generate_scene = fake_with_type
    try:
        await srv.resolve_round()
    finally:
        module.generate_scene = saved

    check("тип боя активировал карту автоматически",
          srv.state.get("battle", {}).get("active") is True,
          srv.state.get("battle"))
    check("карта в состоянии имеет юнитов",
          len(srv.state.get("battle", {}).get("units", {})) > 0,
          srv.state.get("battle", {}).get("units"))

    print("\n=== D2. поле достраивается ТЕМ ЖЕ ходом (build_battle_field)")
    # На раунде активации боя fake_with_type карту не прислал, поэтому поле пустое,
    # но ready остаётся False и одна попытка уже потрачена. Теперь отдельным запросом
    # строим поле: fake возвращает блок КАРТА со стенами и врагом.
    async def fake_map(state, actions, rolls, model=None, secret=(),
                       roll_details=None, thinking_budget=0, role=None):
        from dnd.parse import parse_scene as ps
        w, h = state["battle"]["width"], state["battle"]["height"]
        text = ("### ВСЕМ\nОгр надвигается.\n### КАРТА\n"
                "СТЕНЫ: 5,5 6,5\n"
                f"ВРАГ: Огр {w // 2},{h // 2}")
        return ps(text, list(state["players"])), None, "модель"

    srv.map_attempts = 0
    srv.state["battle"]["ready"] = False
    module.generate_scene = fake_map
    try:
        await srv.build_battle_field(srv.state["round"])
    finally:
        module.generate_scene = saved
    battle_after = srv.state.get("battle", {})
    check("поле помечено готовым после достройки", battle_after.get("ready") is True,
          battle_after.get("ready"))
    check("стены построены тем же ходом", len(battle_after.get("walls") or []) > 0,
          battle_after.get("walls"))
    check("враг встал на поле тем же ходом",
          any(not u.get("is_player") for u in (battle_after.get("units") or {}).values()),
          battle_after.get("units"))
    # Достройка идемпотентна: поле готово, повторный вызов не должен слать новый запрос
    # и не должен ничего портить.
    called = {"n": 0}

    async def fake_count(state, actions, rolls, model=None, secret=(),
                         roll_details=None, thinking_budget=0, role=None):
        called["n"] += 1
        from dnd.parse import parse_scene as ps
        return ps("### ВСЕМ\nтишина", list(state["players"])), None, "модель"

    module.generate_scene = fake_count
    try:
        await srv.build_battle_field(srv.state["round"])
    finally:
        module.generate_scene = saved
    check("готовое поле не перестраивается повторным запросом", called["n"] == 0,
          called["n"])

    print("\n=== E. /battle move по проводу")
    w2 = W()
    srv.clients[w2] = w2  # фиктивный
    srv.actions.clear()

    from dnd.parse import parse_scene as _ps

    async def quiet(state, actions, rolls, model=None, secret=(), roll_details=None, thinking_budget=0, role=None):
        return _ps("### ВСЕМ\nТишина.", list(state["players"])), None, "модель"

    module.generate_scene = quiet
    # Цель берём из радиуса, который сервер сам считает: игрок больше не стоит
    # в углу [0,0], а встаёт по центру левого края, и жёсткая клетка [3,3]
    # оказывалась вне бюджета хода.
    reach = sorted(S.reachable_cells(srv.state["battle"], "Аня"))
    check("сервер считает радиус хода для игрока", len(reach) > 0, len(reach))
    target = reach[len(reach) // 2]
    await srv.handle(w, "Аня", {"command": f"/battle move Аня {target[0]} {target[1]}"})
    check("/battle move переместил юнита",
          srv.state["battle"]["units"].get("Аня", {}).get("pos") == list(target),
          (srv.state["battle"]["units"].get("Аня"), target))
    second = reach[0]
    await srv.handle(w, "Аня", {"command": f"/battle move Аня {second[0]} {second[1]}"})
    check("вторая перестановка в том же раунде принята — лимита нет",
          srv.state["battle"]["units"]["Аня"]["pos"] == list(second),
          srv.state["battle"]["units"]["Аня"]["pos"])
    check("игрок стоит не в углу карты",
          srv.state["battle"]["units"]["Аня"]["pos"] != [0, 0])

    await srv.handle(w, "Аня", {"command": "/battle end"})
    check("/battle end выключил карту", not srv.state["battle"]["active"])

    print("\n=== F. промпт содержит карту в бою")
    state_battle = dict(S.default_state())
    state_battle["scene_type"] = "бой"
    state_battle["battle"] = {
        "active": True, "width": 20, "height": 20,
        "walls": [[10, 10]], "terrain": {},
        "units": {"Lich": {"pos": [3, 10], "speed": 6}},
    }
    built, _o = P.build(state_battle, {}, {})
    check("карта в промпте боя", "Тактическая карта" in built)
    built_calm, _o2 = P.build(dict(S.default_state()), {}, {})
    check("карты нет вне боя", "Тактическая карта" not in built_calm)

    print("\n=== G. геометрия: диагональ дороже, местность вдвое")
    geo = S.default_battle()
    geo["active"] = True
    geo["units"]["A"] = {"pos": [10, 10], "is_player": True, "speed": 6}
    reach = S.reachable_cells(geo, "A")
    straight = max(x for (x, y) in reach if y == 10) - 10
    diagonal = max(abs(x - 10) for (x, y) in reach if abs(x - 10) == abs(y - 10))
    check("по прямой ровно на скорость", straight == 6, straight)
    check("по диагонали меньше: 1-2-1-2 вместо бесплатной",
          diagonal == 4, diagonal)
    check("диагональ не дальше прямой", diagonal < straight, (diagonal, straight))
    swamp = S.default_battle()
    swamp["active"] = True
    swamp["units"]["A"] = {"pos": [0, 0], "is_player": True, "speed": 6}
    swamp["terrain"] = {"болото": [[x, 0] for x in range(1, 10)]}
    swamp["walls"] = [[x, 1] for x in range(0, 10)]
    reach_swamp = S.reachable_cells(swamp, "A")
    far = max(x for (x, y) in reach_swamp if y == 0)
    check("болото режет дальность вдвое", far == 3, far)
    wall = S.default_battle()
    wall["active"] = True
    wall["units"]["A"] = {"pos": [0, 0], "is_player": True, "speed": 6}
    wall["walls"] = [[1, y] for y in range(0, 8)]
    check("стена не пропускает",
          not any(x > 1 for (x, y) in S.reachable_cells(wall, "A")))
    ok_far, why = S.validate_move(geo, "A", [10 + 6, 10])
    check("валидация согласна с подсветкой по прямой", ok_far, why)
    ok_diag, why_diag = S.validate_move(geo, "A", [10 + 5, 10 + 5])
    check("валидация отвергает 5 диагоналей при скорости 6",
          not ok_diag, why_diag)

    print("\n=== H. якорь раунда: перестановка не копится")
    anchor_battle = S.default_battle()
    anchor_battle["active"] = True
    anchor_battle["units"]["A"] = {"pos": [10, 10], "is_player": True, "speed": 6}
    S.apply_move(anchor_battle, "A", [14, 10])
    ok_second, why_second = S.validate_move(anchor_battle, "A", [18, 10],
                                            origin=[10, 10])
    check("вторая перестановка считается от ЯКОРЯ, а не от текущей клетки",
          not ok_second, why_second)
    ok_back, _ = S.validate_move(anchor_battle, "A", [12, 10], origin=[10, 10])
    check("в пределах якоря перестановка разрешена", ok_back)

    print("\n=== I. двухфазная карта: модель строит поле блоком КАРТА")
    from dnd.parse import parse_scene as parse_any
    scene_map = parse_any(
        "### ВСЕМ\nТрое гоблинов в узком проходе.\n"
        "### КАРТА: 18x12\n"
        "СТЕНЫ: 5,5 5,6 5,7 99,99\n"
        "БОЛОТО: 8,8 8,9\n"
        "ВРАГ: Гоблин-лучник 15,3\n"
        "ВРАГ: Гоблин-вожак 14,8\n"
        "### ТИП: бой", ["Аня"])
    check("блок КАРТА разобран", isinstance(scene_map.get("map"), dict),
          scene_map.get("map"))
    proposal = scene_map["map"]
    check("размер сетки прочитан",
          (proposal["width"], proposal["height"]) == (18, 12), proposal)
    check("враги с координатами прочитаны", len(proposal["enemies"]) == 2,
          proposal["enemies"])
    field = S.default_battle()
    field["active"] = True
    field["units"]["Аня"] = {"pos": [0, 0], "is_player": True, "speed": 6}
    # allow_resize=True — здесь проверяется именно разбор размера из блока. В игре размер
    # выбирает сервер (suggest_grid), и по умолчанию флаг выключен; отдельная проверка
    # на это ниже, в блоке Q.
    report = S.apply_map_block(field, proposal, allow_resize=True)
    check("поле построено и помечено готовым", field["ready"] is True)
    check("сетка приняла размер модели",
          (field["width"], field["height"]) == (18, 12))
    check("стена за краем сетки отвергнута поштучно",
          report["walls"] == 3 and report["rejected"] >= 1, report)
    check("враги встали на карту", report["enemies"] == 2,
          {n: u["pos"] for n, u in field["units"].items()})
    check("игрок на карте не сброшен перестройкой",
          field["units"]["Аня"]["pos"] == [0, 0])
    check("болото попало в местность", field["terrain"].get("болото") == [[8, 8], [8, 9]],
          field["terrain"])
    check("враги отодвинуты от игроков на дистанцию сближения",
          all(max(abs(u["pos"][0] - 0), abs(u["pos"][1] - 0)) >= S.BATTLE_MIN_ENEMY_GAP
              for n, u in field["units"].items() if not u.get("is_player")),
          {n: u["pos"] for n, u in field["units"].items() if not u.get("is_player")})
    print("\n=== J. враги вплотную к отряду разводятся, а не отвергаются")
    tight = S.default_battle()
    tight["active"] = True
    tight["units"]["Аня"] = {"pos": [1, 10], "is_player": True, "speed": 6}
    tight_report = S.apply_map_block(tight, {
        "width": 20, "height": 20, "walls": [], "terrain": {},
        "enemies": [{"name": "Гоблин-1", "pos": [1, 9]},
                    {"name": "Гоблин-2", "pos": [2, 10]},
                    {"name": "Гоблин-3", "pos": [1, 11]}]})
    placed_enemies = {n: u["pos"] for n, u in tight["units"].items()
                      if not u.get("is_player")}
    check("все три врага на карте, ни один не потерян",
          tight_report["enemies"] == 3, tight_report)
    check("их пришлось отодвинуть", tight_report["moved"] == 3, tight_report)
    check("после развода никто не стоит ближе минимума",
          all(max(abs(p[0] - 1), abs(p[1] - 10)) >= S.BATTLE_MIN_ENEMY_GAP
              for p in placed_enemies.values()), placed_enemies)
    check("и не в одной клетке друг с другом",
          len({tuple(p) for p in placed_enemies.values()}) == 3, placed_enemies)
    print("\n=== K. стартовые клетки отряда: край, но не угол")
    cells = S.player_start_cells(S.default_battle(), 4)
    check("четыре клетки без повторов", len({tuple(c) for c in cells}) == 4, cells)
    check("никто не в углу [0,0]", [0, 0] not in cells, cells)
    check("отряд стоит рядом, у левого края",
          all(c[0] <= 1 for c in cells) and max(c[1] for c in cells)
          - min(c[1] for c in cells) <= 3, cells)
    narrow = dict(S.default_battle(), height=6)
    check("на низкой карте клетки не выходят за край",
          all(0 <= c[1] < 6 for c in S.player_start_cells(narrow, 8)),
          S.player_start_cells(narrow, 8))
    setup_prompt = P.build(dict(S.default_state(), scene_type="бой",
                                battle=dict(field, ready=False)), {}, {})[0]
    ready_prompt = P.build(dict(S.default_state(), scene_type="бой",
                                battle=field), {}, {})[0]
    check("до постройки промпт просит карту", "НАЧАЛО БОЯ" in setup_prompt)
    check("после постройки инструкция УХОДИТ из промпта",
          "НАЧАЛО БОЯ" not in ready_prompt and "Текущая сцена — БОЙ." in ready_prompt)
    check("инструкция постройки заметно дороже пустоты",
          P.estimate_tokens(P.BATTLE_SETUP_ADDON) > 60,
          P.estimate_tokens(P.BATTLE_SETUP_ADDON))
    repeat = S.apply_map_block(field, {"width": 40, "height": 40, "walls": [],
                                       "terrain": {}, "enemies": []},
                               allow_resize=True)
    check("повторная постройка возможна только по решению сервера, не парсера",
          field["width"] == 40, field["width"])

    print("\n=== L. плотная геометрия принимается, проходы прорубаются")
    # РАНЬШЕ здесь проверялось обратное: любой крупный набор стен отбрасывался целиком,
    # и запертый отряд лечился сносом всей геометрии. Живая игра показала цену такого
    # лечения — все бои шли на пустом поле с двумя-тремя стенками, потому что ничего
    # интереснее не проходило валидацию. Решение пользователя: карта важнее, а запертых
    # игроков «можно решить алгоритмом который будет прокладывать дороги».
    flood = S.default_battle()
    flood["active"] = True
    flood["units"]["Аня"] = {"pos": [1, 10], "is_player": True, "speed": 6}
    # Тот самый живой замер: модель залила прямоугольник 12×10 на карте 20×20.
    # Теперь это законная пещерная стенка — 99 внутренних клеток из 324, то есть 31%.
    flood_report = S.apply_map_block(flood, {
        "width": 20, "height": 20,
        "walls": [[x, y] for x in range(12) for y in range(10)],
        "terrain": {}, "enemies": [{"name": "Утопленник", "pos": [1, 13]}]})
    check("крупный массив стен принят, а не отброшен", len(flood["walls"]) == 120,
          len(flood["walls"]))
    check("отбрасывать было нечего", flood_report.get("walls_dropped") is None,
          flood_report)
    check("враг при этом на карте", flood_report["enemies"] == 1, flood_report)
    check("и до него можно дойти", S.units_connected(flood))
    # Стена во всю высоту делит карту пополам. Раньше снималась целиком, теперь
    # пробивается проход: перегородка остаётся перегородкой, но с дверью.
    trap = S.default_battle()
    trap["active"] = True
    trap["units"]["Аня"] = {"pos": [1, 10], "is_player": True, "speed": 6}
    trap_report = S.apply_map_block(trap, {
        "width": 20, "height": 20,
        "walls": [[3, y] for y in range(20)],
        "terrain": {}, "enemies": [{"name": "Орк", "pos": [15, 10]}]})
    check("перегородка уцелела, но с проходом",
          0 < len(trap["walls"]) < 20, trap["walls"])
    check("проход прорублен и назван в отчёте", trap_report.get("carved"),
          trap_report.get("carved"))
    check("после прорубки отряд связан с врагом", S.units_connected(trap))
    check("units_connected видит настоящее запирание",
          not S.units_connected({"width": 20, "height": 20,
                                 "walls": [[3, y] for y in range(20)],
                                 "units": {"A": {"pos": [1, 1]},
                                           "B": {"pos": [15, 1]}}}))
    # Проходы рубятся ТОЛЬКО к областям, где кто-то стоит: пустая ниша за стеной
    # никому не мешает и остаётся декорацией.
    niche = S.default_battle()
    niche["active"] = True
    niche["units"]["Аня"] = {"pos": [1, 10], "is_player": True, "speed": 6}
    closed = [[8, 8], [9, 8], [10, 8], [8, 9], [10, 9], [8, 10], [9, 10], [10, 10]]
    niche_report = S.apply_map_block(niche, {
        "width": 20, "height": 20, "walls": closed, "terrain": {},
        "enemies": [{"name": "Орк", "pos": [15, 10]}]})
    check("замкнутая пустая ниша не вскрывается",
          not niche_report.get("carved") and len(niche["walls"]) == len(closed),
          (niche_report.get("carved"), len(niche["walls"])))
    # Полная заливка внутренней части — не лабиринт, а отсутствие поля. Единственный
    # случай, когда набор по-прежнему отбрасывается целиком.
    dead = S.default_battle()
    dead["active"] = True
    dead["units"]["Аня"] = {"pos": [0, 10], "is_player": True, "speed": 6}
    dead_report = S.apply_map_block(dead, {
        "width": 20, "height": 20,
        "walls": [[x, y] for x in range(1, 19) for y in range(1, 19)],
        "terrain": {}, "enemies": [{"name": "Орк", "pos": [19, 10]}]})
    check("полная заливка внутренней части отброшена", dead["walls"] == [],
          len(dead["walls"]))
    check("и это названо в отчёте", dead_report.get("walls_dropped"),
          dead_report.get("walls_dropped"))
    # Играбельность не сводится к связности: юнит в нише с одним выходом достижим,
    # но ходить ему некуда. Клетки вокруг фигурок освобождаются.
    boxed = S.default_battle()
    boxed["active"] = True
    boxed["units"]["Аня"] = {"pos": [5, 5], "is_player": True, "speed": 6}
    boxed_report = S.apply_map_block(boxed, {
        "width": 20, "height": 20,
        "walls": [[4, 4], [5, 4], [6, 4], [4, 5], [6, 5], [4, 6], [5, 6]],
        "terrain": {}, "enemies": [{"name": "Орк", "pos": [15, 10]}]})
    check("замурованной фигурке освободили клетки",
          S.free_neighbours(boxed, [5, 5]) >= S.MAP_UNIT_FREE_CELLS,
          S.free_neighbours(boxed, [5, 5]))
    check("освобождение отражено в отчёте", boxed_report.get("freed"),
          boxed_report.get("freed"))
    ok_walls = S.default_battle()
    ok_walls["active"] = True
    ok_walls["units"]["Аня"] = {"pos": [1, 10], "is_player": True, "speed": 6}
    ok_report = S.apply_map_block(ok_walls, {
        "width": 20, "height": 20,
        "walls": [[7, 1], [7, 2], [7, 3], [12, 8]],
        "terrain": {}, "enemies": [{"name": "Орк", "pos": [15, 10]}]})
    check("разумные стены остаются на месте", len(ok_walls["walls"]) == 4,
          ok_walls["walls"])
    check("и поле помечено готовым", ok_walls["ready"] is True)

    print("\n=== M. блок КАРТА без врагов не считается построенным полем")
    no_foes = S.default_battle()
    no_foes["active"] = True
    no_foes["units"]["Аня"] = {"pos": [1, 10], "is_player": True, "speed": 6}
    empty_report = S.apply_map_block(no_foes, {"width": 20, "height": 20,
                                              "walls": [], "terrain": {},
                                              "enemies": []})
    check("ready остался False — промпт попросит построение снова",
          no_foes["ready"] is False, empty_report)
    check("отчёт честно говорит про ready", empty_report["ready"] is False)
    check("предел попыток задан и невелик",
          2 <= S.MAP_BUILD_ATTEMPTS <= 5, S.MAP_BUILD_ATTEMPTS)

    print("\n=== N. поломки формата из замера бюджета размышлений")
    # Оба случая пришли из живых ответов gemini-3.1-flash-lite на боевом промпте
    # (тесты/_thinking_probe.py, бюджеты 1024/4096 и 2048). Каждый стоил боя целиком:
    # в первом случае поле не строилось, во втором на карте оставался один враг из трёх.
    no_commas = parse_any(
        "### ВСЕМ\nТрое утопленников.\n"
        "### КАРТА: 20x20\n"
        "СТЕНЫ: 0 0 0 1 0 2\n"
        "БОЛОТО: 1 10 2 10\n"
        "ВРАГ: Утопленник1 5 10\n"
        "ВРАГ: Утопленник2 6 11\n"
        "### ТИП: бой", ["Аня"])
    loose = no_commas.get("map") or {}
    check("координаты без запятых прочитаны как пары",
          loose.get("walls") == [[0, 0], [0, 1], [0, 2]], loose.get("walls"))
    check("враги без запятых прочитаны", len(loose.get("enemies") or []) == 2,
          loose.get("enemies"))
    check("имя врага не утащило координаты",
          [e["name"] for e in loose["enemies"]] == ["Утопленник1", "Утопленник2"],
          loose.get("enemies"))
    # Разбор без запятых берёт ДВА ПОСЛЕДНИХ числа строки, а не первое встреченное:
    # иначе «Гоблин 2 5 10» отдал бы позицию [2,5] и потерял номер из имени.
    numbered = parse_any("### КАРТА: 20x20\nВРАГ: Гоблин 2 5 10\n### ТИП: бой", ["Аня"])
    check("номер в имени врага не спутан с координатой",
          (numbered.get("map") or {}).get("enemies")
          == [{"name": "Гоблин 2", "pos": [5, 10]}],
          (numbered.get("map") or {}).get("enemies"))
    with_commas = parse_any("### КАРТА: 20x20\nВРАГ: Гоблин 2 15,3\n### ТИП: бой", ["Аня"])
    check("с запятыми имя тоже сохраняет номер",
          (with_commas.get("map") or {}).get("enemies")
          == [{"name": "Гоблин 2", "pos": [15, 3]}],
          (with_commas.get("map") or {}).get("enemies"))
    broken = parse_any("### КАРТА: 20x20\nВРАГ: Гоблин 5\n### ТИП: бой", ["Аня"])
    check("одинокое число координатой не считается",
          not ((broken.get("map") or {}).get("enemies")),
          (broken.get("map") or {}).get("enemies"))
    twins = S.default_battle()
    twins["active"] = True
    twins["units"]["Аня"] = {"pos": [1, 10], "is_player": True, "speed": 6}
    twins_report = S.apply_map_block(twins, {
        "width": 20, "height": 20, "walls": [], "terrain": {},
        "enemies": [{"name": "Утопленник", "pos": [6, 10]},
                    {"name": "Утопленник", "pos": [7, 9]},
                    {"name": "Утопленник", "pos": [7, 11]}]})
    check("три одноимённых врага все встали на карту",
          twins_report["enemies"] == 3, twins_report)
    check("имена разведены, а не потеряны",
          len({n for n, u in twins["units"].items() if not u.get("is_player")}) == 3,
          list(twins["units"]))

    print("\n=== O. лимит вывода растёт вместе с бюджетом размышлений")
    # Мысли и проза делят maxOutputTokens: при исчерпании модель возвращает пустой текст
    # с finishReason=MAX_TOKENS. Замер дал прозу 435-544 токена и расход мыслей до 2073,
    # поэтому лимит считается как «резерв на прозу + бюджет», а не берётся константой.
    from dnd import google_backend as GB

    class Cfg:
        max_output_tokens = 3500

    small = type("Small", (), {"max_output_tokens": 1200})()
    check("настройка хоста — пол, ниже неё не опускаемся",
          GB.output_limit(Cfg(), 0) == 3500, GB.output_limit(Cfg(), 0))
    check("большой бюджет поднимает лимит выше настройки",
          GB.output_limit(Cfg(), 4096) > 3500, GB.output_limit(Cfg(), 4096))
    check("на скромной настройке бюджет всё равно получает место",
          GB.output_limit(small, 1024) >= 1024 + GB.PROSE_RESERVE,
          GB.output_limit(small, 1024))
    check("динамический бюджет считается по худшему виденному расходу",
          GB.output_limit(small, -1) == GB.PROSE_RESERVE + GB.THINKING_UNKNOWN,
          GB.output_limit(small, -1))
    check("мусор вместо числа не ломает лимит",
          GB.output_limit(Cfg(), None) == 3500 and GB.output_limit(Cfg(), "x") == 3500)
    check("боевой бюджет сервера ненулевой и не динамический",
          isinstance(SRV_BATTLE_THINKING, int) and SRV_BATTLE_THINKING > 0,
          SRV_BATTLE_THINKING)
    # Вне боя размышления тоже включены (решение пользователя): замер дал 123 токена
    # мыслей при потолке 512 — связность почти бесплатна. Но бой должен думать глубже,
    # иначе тактика на сетке проседает.
    check("вне боя размышления включены, но скромнее боевых",
          0 < SRV_PEACE_THINKING < SRV_BATTLE_THINKING,
          (SRV_PEACE_THINKING, SRV_BATTLE_THINKING))
    # Ключевое условие, из-за которого мирный бюджет ничего не стоит: он не поднимает
    # лимит вывода выше настройки хоста, то есть проза остаётся с тем же местом.
    check("мирный бюджет не поднимает лимит вывода над настройкой",
          GB.output_limit(Cfg(), SRV_PEACE_THINKING) == 3500,
          GB.output_limit(Cfg(), SRV_PEACE_THINKING))

    print("\n=== P. разбор блока КАРТА терпит вольности записи")
    # Каждый случай ниже раньше терял геометрию МОЛЧА: поле строилось, ready вставал,
    # и ни хост, ни тест не видели, что половина стен не доехала. Просить формат строже
    # уже пробовали (см. MEASUREMENTS): модель пишет так, как пишет.
    from dnd.parse import _coord_pairs, _parse_enemy_line, parse_map_block
    check("пары в скобках читаются",
          _coord_pairs("(3,4) [3,5]", 120) == [[3, 4], [3, 5]],
          _coord_pairs("(3,4) [3,5]", 120))
    check("пробел после запятой не ломает пару",
          _coord_pairs("3, 4 5, 6 7,8", 120) == [[3, 4], [5, 6], [7, 8]],
          _coord_pairs("3, 4 5, 6 7,8", 120))
    check("потерянная запятая в конце списка не теряет клетку",
          _coord_pairs("5,5 5,6 5 7", 120) == [[5, 5], [5, 6], [5, 7]],
          _coord_pairs("5,5 5,6 5 7", 120))
    check("координата за пределом сетки координат отброшена, соседняя цела",
          _coord_pairs("999,999 3,4", 120) == [[3, 4]],
          _coord_pairs("999,999 3,4", 120))
    check("предел числа пар соблюдается", len(_coord_pairs("1,1 2,2 3,3", 2)) == 2)
    two_lines = parse_map_block("20x15", ["СТЕНЫ: 0,0 0,1", "СТЕНЫ: 5,5 5,6"])
    check("вторая строка СТЕНЫ дополняет первую, а не стирает",
          two_lines["walls"] == [[0, 0], [0, 1], [5, 5], [5, 6]], two_lines["walls"])
    wrapped = parse_map_block("20x15", ["СТЕНЫ: 0,0 0,1", "0,2 0,3", "ВРАГ: Орк 9,9"])
    check("перенос длинного списка на новую строку не теряет хвост",
          wrapped["walls"] == [[0, 0], [0, 1], [0, 2], [0, 3]], wrapped["walls"])
    check("и следующий ключ переключает накопление",
          len(wrapped["enemies"]) == 1, wrapped["enemies"])
    swamp = parse_map_block("20x15", ["БОЛОТО: 1,1", "2,2 3,3"])
    check("продолжение работает и для местности",
          swamp["terrain"] == {"болото": [[1, 1], [2, 2], [3, 3]]}, swamp["terrain"])
    # «20 на 15» модель пишет не реже «20x15», а сетка без размера молча берёт умолчание
    # 20×20 — то есть арена перестаёт соответствовать описанной в прозе.
    ru_size = parse_map_block("20 на 15", [])
    check("размер сетки словом «на» прочитан",
          (ru_size["width"], ru_size["height"]) == (20, 15), ru_size)
    size_line = parse_map_block("", ["20x15", "СТЕНЫ: 1,1"])
    check("размер отдельной строкой не считается стеной",
          (size_line["width"], size_line["height"], size_line["walls"])
          == (20, 15, [[1, 1]]), size_line)
    pair = _parse_enemy_line("Гоблин 5,10; Орк 6,11", 1)
    check("два врага в одной строке — это два врага",
          pair == [{"name": "Гоблин", "pos": [5, 10]},
                   {"name": "Орк", "pos": [6, 11]}], pair)
    check("пробел после запятой не утаскивает координату в имя",
          _parse_enemy_line("Утопленник 5, 10", 1)
          == [{"name": "Утопленник", "pos": [5, 10]}],
          _parse_enemy_line("Утопленник 5, 10", 1))
    check("тире перед координатой не оставляет висячего пробела в имени",
          _parse_enemy_line("Скелет — 7,3", 1) == [{"name": "Скелет", "pos": [7, 3]}],
          _parse_enemy_line("Скелет — 7,3", 1))
    check("вторая безымянная пара не становится вторым врагом",
          _parse_enemy_line("Гоблин 5,5 5,6", 1) == [{"name": "Гоблин", "pos": [5, 5]}],
          _parse_enemy_line("Гоблин 5,5 5,6", 1))
    check("безымянный первый враг получает имя по порядку",
          _parse_enemy_line("7,12", 3) == [{"name": "Враг 3", "pos": [7, 12]}],
          _parse_enemy_line("7,12", 3))
    check("строка без пары координат врагом не считается",
          _parse_enemy_line("Гоблин 5", 1) == []
          and _parse_enemy_line("совсем без чисел", 1) == [])
    check("предел числа врагов соблюдается",
          len(parse_map_block("20x20", [f"ВРАГ: Г{i} 1,{i}" for i in range(20)])["enemies"])
          == 12)
    check("блок совсем без чисел не становится картой",
          parse_map_block("", ["просто проза без координат"]) is None)

    print("\n=== Q. замер форматов карты: имя с номером и обвод сетки")
    # Оба случая — живые ответы с пробы tests/_map_format_probe.py (см. MEASUREMENTS,
    # «Замер форматов построения карты»). Каждый ломал бой молча.
    #
    # 1. «ВРАГ: Скелет 1, 15, 10» — модель нумерует противников и валит номер
    # с координатами в одну цепочку запятых. Читалось как «Скелет» в клетке [1, 15]:
    # имя теряло номер (дальше их разводил код, но уже вслепую), а фигура вставала
    # в другой угол карты. Лечится по чётности цепочки: пара — это два числа,
    # значит нечётная цепочка начинается с числа из имени.
    numbered_chain = _parse_enemy_line("Скелет 1, 15, 10", 1)
    check("номер в имени, слитый с координатами запятой, отделён",
          numbered_chain == [{"name": "Скелет 1", "pos": [15, 10]}], numbered_chain)
    check("имя без номера в такой же записи не пострадало",
          _parse_enemy_line("Скелет, 15, 10", 1)
          == [{"name": "Скелет", "pos": [15, 10]}],
          _parse_enemy_line("Скелет, 15, 10", 1))
    check("координаты в скобках после номера тоже читаются",
          _parse_enemy_line("Скелет 1 [9, 8]", 1)
          == [{"name": "Скелет 1", "pos": [9, 8]}],
          _parse_enemy_line("Скелет 1 [9, 8]", 1))
    check("чётная цепочка запятых не расшивается",
          _parse_enemy_line("Гоблин 5,10; Орк 6,11", 1)
          == [{"name": "Гоблин", "pos": [5, 10]}, {"name": "Орк", "pos": [6, 11]}],
          _parse_enemy_line("Гоблин 5,10; Орк 6,11", 1))
    check("расшивка не задела стены",
          _coord_pairs("3,4 3,5 3,6", 120) == [[3, 4], [3, 5], [3, 6]],
          _coord_pairs("3,4 3,5 3,6", 120))

    # 2. Обвод сетки стеной по краю. Модель рисует комнату рамкой: на сетке 20×20
    # это 76 клеток из 400 — 19%, то есть порог заливки переваливался ОДНОЙ рамкой,
    # и вместе с ней отбрасывались настоящие препятствия внутри. За край карты
    # всё равно не ходят, поэтому обод в долю больше не входит.
    def field_with(walls, size=20):
        battle = S.default_battle()
        battle["active"] = True
        battle["width"] = battle["height"] = size
        battle["units"]["Аня"] = {"pos": [1, 1], "is_player": True, "speed": 6}
        return battle, S.apply_map_block(battle, {
            "width": size, "height": size, "walls": walls, "terrain": {},
            "enemies": [{"name": "Гоблин", "pos": [size - 2, size - 2]}]})

    frame = [[x, 0] for x in range(20)] + [[x, 19] for x in range(20)] \
        + [[0, y] for y in range(1, 19)] + [[19, y] for y in range(1, 19)]
    columns = [[6, y] for y in range(6, 11)] + [[13, y] for y in range(6, 11)]
    battle_frame, report_frame = field_with(frame + columns)
    check("обвод сетки по краю сам по себе не отбрасывается",
          report_frame["walls"] == len(frame) + len(columns), report_frame)
    check("и колонны внутри обвода уцелели",
          all(cell in battle_frame["walls"] for cell in columns))
    check("бой на обведённом поле построен", report_frame["ready"] is True)
    # Заливка ВСЕЙ внутренней части — единственный случай, когда набор отбрасывается
    # целиком: это не лабиринт, а отсутствие поля. Рамка уходит вместе с ней, потому
    # что осмысленной геометрии в таком наборе всё равно не остаётся.
    flood = [[x, y] for x in range(1, 19) for y in range(1, 19)]
    _, report_flood = field_with(frame + flood)
    check("заливка внутренней части отброшена вместе с рамкой",
          report_flood["walls"] == 0, report_flood)
    check("отчёт называет число снятых стен",
          report_flood.get("walls_dropped") == len(frame) + len(flood) - 1,
          report_flood.get("walls_dropped"))
    # Порог считается от внутренней площади, поэтому на маленькой сетке он строже
    # в абсолютных числах, а не «столько же стен, сколько на большой».
    small_flood = [[x, y] for x in range(1, 9) for y in range(1, 9)]
    _, report_small = field_with(small_flood, size=10)
    check("на сетке 10×10 заливка тоже отброшена",
          report_small["walls"] == 0, report_small)
    check("но враг на такой сетке всё равно встал", report_small["enemies"] == 1,
          report_small)

    # 3. Модель вправе прислать сетку МЕНЬШЕ умолчания, а игроков расставляют до этого:
    # столбец у левого края по центру высоты 20 даёт y=10, что за краем сетки 15×10.
    # Фигура рисовалась вне поля, а reachable_cells считал ходы из несуществующей клетки.
    shrink = S.default_battle()
    shrink["active"] = True
    for index, who in enumerate(("Аня", "Борис", "Света")):
        shrink["units"][who] = {"pos": [1, 10 + index], "is_player": True, "speed": 6}
    shrink_report = S.apply_map_block(shrink, {
        "width": 15, "height": 10, "walls": [], "terrain": {},
        "enemies": [{"name": "Гоблин", "pos": [8, 5]}]}, allow_resize=True)
    spots = [tuple(unit["pos"]) for unit in shrink["units"].values()]
    check("сетка уменьшилась, как просила модель",
          (shrink["width"], shrink["height"]) == (15, 10), shrink_report)
    check("все фигуры остались внутри сетки",
          all(0 <= x < 15 and 0 <= y < 10 for x, y in spots), spots)
    check("прижатые к границе игроки не слиплись в одну клетку",
          len(set(spots)) == len(spots), spots)
    check("поле построено и отряд связан с врагом",
          shrink_report["ready"] and S.units_connected(shrink), shrink_report)
    # Обратная проверка: без смены размера никого не двигаем — иначе правка ползала бы
    # по позициям в каждом бою.
    still = S.default_battle()
    still["active"] = True
    still["units"]["Аня"] = {"pos": [1, 10], "is_player": True, "speed": 6}
    S.apply_map_block(still, {"width": 20, "height": 20, "walls": [[5, 5]],
                              "terrain": {},
                              "enemies": [{"name": "Гоблин", "pos": [9, 10]}]},
                      allow_resize=True)
    check("при том же размере сетки игрок не смещается",
          still["units"]["Аня"]["pos"] == [1, 10], still["units"]["Аня"]["pos"])

    print("\n=== R. размер сетки и дистанцию врагов задаёт сервер")
    # Обе правки — из замера форматов карты. Инструкция «размер 15-25 под сцену» дала
    # 20×20 в шести ответах из шести (модель повторяла число из снимка карты), а
    # «5-10 клеток от игроков» выполнялась в 3 случаях из 6 с промахами в ОБЕ стороны.
    # Решение пользователя: то, что выводится из состояния, считает код, а модель
    # выражает сцену стенами.
    solo = S.suggest_grid(1)
    party = S.suggest_grid(6)
    check("размер сетки в разумных пределах",
          all(S.BATTLE_GRID_MIN <= value <= S.BATTLE_GRID_MAX
              for value in solo + party), (solo, party))
    check("большой отряд получает поле не ниже маленького",
          party[1] >= solo[1], (solo, party))
    check("ширина вмещает столбец отряда, дальность врага и ход на манёвр",
          solo[0] >= S.BATTLE_START_X + S.BATTLE_MAX_ENEMY_GAP or
          solo[0] == S.BATTLE_GRID_MAX, solo)
    check("медленный отряд получает поле не больше быстрого",
          S.suggest_grid(4, 4)[0] <= S.suggest_grid(4, 8)[0],
          (S.suggest_grid(4, 4), S.suggest_grid(4, 8)))
    check("мусор вместо отряда не ломает расчёт",
          S.suggest_grid(0) == S.suggest_grid(1) and S.suggest_grid(None, None)[0] > 0,
          (S.suggest_grid(0), S.suggest_grid(None, None)))
    # Размер из блока КАРТА по умолчанию НЕ применяется, но и блок из-за него не бракуется:
    # стены в нём законны, а размер модель пишет по привычке.
    keep = S.default_battle()
    keep["active"] = True
    keep["width"], keep["height"] = S.suggest_grid(1)
    keep["units"]["Аня"] = {"pos": [1, keep["height"] // 2],
                            "is_player": True, "speed": 6}
    keep_report = S.apply_map_block(keep, {
        "width": 40, "height": 40, "walls": [[5, 5]], "terrain": {},
        "enemies": [{"name": "Гоблин", "pos": [8, 6]}]})
    check("размер модели проигнорирован",
          (keep["width"], keep["height"]) == S.suggest_grid(1), keep_report)
    check("но отчёт честно называет то, что предложили",
          keep_report.get("size_ignored") == [40, 40], keep_report)
    check("стены и враги из того же блока приняты",
          keep_report["walls"] == 1 and keep_report["enemies"] == 1, keep_report)
    # Враг за краем сетки теперь подтягивается внутрь, а не отбрасывается: размер поля
    # выбирает сервер, модель его знает только из снимка, и её промах по краю — наша вина.
    far = S.default_battle()
    far["active"] = True
    far["width"], far["height"] = S.suggest_grid(1)
    far["units"]["Аня"] = {"pos": [1, far["height"] // 2], "is_player": True, "speed": 6}
    far_report = S.apply_map_block(far, {
        "width": None, "height": None, "walls": [], "terrain": {},
        "enemies": [{"name": "Дальний", "pos": [39, 39]},
                    {"name": "Ближний", "pos": [2, far["height"] // 2]}]})
    spots = {name: unit["pos"] for name, unit in far["units"].items()
             if not unit.get("is_player")}
    check("оба врага на карте", far_report["enemies"] == 2, far_report)
    check("врага за краем подтянули внутрь сетки",
          all(0 <= x < far["width"] and 0 <= y < far["height"]
              for x, y in spots.values()), spots)
    check("отчёт называет число подтянутых", far_report.get("clamped") == 1, far_report)
    anchor = far["units"]["Аня"]["pos"]
    gaps = [max(abs(x - anchor[0]), abs(y - anchor[1])) for x, y in spots.values()]
    check("дистанция до каждого врага в коридоре сближения",
          all(S.BATTLE_MIN_ENEMY_GAP <= gap <= S.BATTLE_MAX_ENEMY_GAP for gap in gaps),
          (spots, gaps))
    check("поле построено", far_report["ready"] is True, far_report)

    print("\n=== S. враги двигаются по блоку ХОД (этап 19в)")
    # Модель предлагает ходы врагов блоком ХОД, код их валидирует и применяет —
    # тем же validate_move, что и ход игрока. Двигать можно только неигрока.
    from dnd.parse import parse_move_block, parse_scene as _ps_move
    # Форма блока: имя с номером сохраняется, координата не утаскивается в имя.
    moves = parse_move_block("", ["Утопленник1: 6,13", "Гоблин 2: 5,7"])
    check("блок ХОД разобран построчно",
          moves == [{"name": "Утопленник1", "pos": [6, 13]},
                    {"name": "Гоблин 2", "pos": [5, 7]}], moves)
    scene_moves = _ps_move("### ВСЕМ\nОгр наступает.\n### ХОД\nОгр: 4,5",
                           ["Лич"])
    check("parse_scene отдаёт поле moves", scene_moves.get("moves") ==
          [{"name": "Огр", "pos": [4, 5]}], scene_moves.get("moves"))
    # Несколько врагов в ОДНОЙ строке — это несколько ходов, а не один. Жалоба живой
    # партии: за запрос двигался один враг, остальные стояли.
    crowd = parse_move_block("", ["Гоблин 5,5; Орк 6,11", "Скелет: 7,7"])
    check("несколько врагов в одной строке — несколько ходов",
          crowd == [{"name": "Гоблин", "pos": [5, 5]},
                    {"name": "Орк", "pos": [6, 11]},
                    {"name": "Скелет", "pos": [7, 7]}], crowd)
    # Но список клеток одного юнита вторым врагом не становится: безымянную пару
    # отбрасывает разбор строки врага.
    path_line = parse_move_block("", ["Гоблин: 5,5 5,6"])
    check("безымянная вторая пара не считается вторым врагом",
          path_line == [{"name": "Гоблин", "pos": [5, 5]}], path_line)
    # Повтор имени ЗДЕСЬ больше не отбрасывается (этап 26): три строки «Гоблин» — это,
    # скорее всего, три разных гоблина, которых код развёл номерами на карте. Пока повтор
    # снимался в парсере, второй и третий ходы исчезали до сервера, и живая партия видела
    # «сходил только 1 гоблин из троих». Кому достанется каждая строка, решает сервер по
    # свободным тёзкам (см. блок про enemy_unit_name ниже).
    dup = parse_move_block("", ["Огр: 5,5", "огр: 9,9"])
    check("повтор имени доезжает до сервера, а не гибнет в разборе",
          dup == [{"name": "Огр", "pos": [5, 5]}, {"name": "огр", "pos": [9, 9]}], dup)
    check("предел ходов держится",
          len(parse_move_block("", [f"Враг{i}: {i},1" for i in range(30)]))
          == S_PARSE_MOVES_MAX, S_PARSE_MOVES_MAX)

    # Готовое поле: игрок и враг на местах, врагу есть куда шагнуть в пределах скорости.
    srv.state["battle"] = S.default_battle()
    b = srv.state["battle"]
    b["active"] = True
    b["ready"] = True
    b["width"], b["height"] = 20, 20
    b["units"]["Аня"] = {"pos": [1, 10], "is_player": True, "speed": 6}
    b["units"]["Огр"] = {"pos": [10, 10], "is_player": False, "speed": 6}
    b["units"]["Гоблин"] = {"pos": [12, 10], "is_player": False, "speed": 6}

    applied, rejected = srv.apply_enemy_moves([
        {"name": "Огр", "pos": [8, 10]},          # законный: 2 клетки в пределах 6
        {"name": "Аня", "pos": [2, 10]},          # игрок — двигать нельзя
        {"name": "Гоблин", "pos": [1, 1]},        # слишком далеко
        {"name": "Нежить", "pos": [3, 3]},        # нет такого юнита
    ])
    moved = {name: pos for name, pos in applied}
    reasons = {name: reason for name, reason in rejected}
    check("законный ход врага применён", moved.get("Огр") == [8, 10], applied)
    check("позиция врага в состоянии обновилась",
          b["units"]["Огр"]["pos"] == [8, 10], b["units"]["Огр"])
    check("игрока модель не двигает", "Аня" in reasons and
          b["units"]["Аня"]["pos"] == [1, 10], (reasons, b["units"]["Аня"]))
    check("слишком далёкий ход отбит", "Гоблин" in reasons, reasons)
    check("несуществующий юнит отбит", "Нежить" in reasons, reasons)
    check("применён ровно один ход", len(applied) == 1, applied)
    # Опечатка в имени врага не имеет права указать на фигуру игрока.
    check("похожее на игрока имя не двигает игрока",
          srv.apply_enemy_moves([{"name": "Ання", "pos": [2, 10]}])[0] == []
          and b["units"]["Аня"]["pos"] == [1, 10], b["units"]["Аня"])

    print("\n--- S2. отряд врагов ходит колонной, а не по одному за запрос")
    # Причина жалобы: три «Прислужника» стоят колонной, и второй идёт в клетку,
    # которую первый ещё не освободил. При одном проходе сверху вниз порядок строк
    # решал, сдвинется он или нет. Строим ровно тот случай из живого сейва.
    column = S.default_battle()
    column["active"] = True
    column["ready"] = True
    column["width"], column["height"] = 17, 15
    column["units"]["Lich"] = {"pos": [4, 6], "is_player": True, "speed": 6}
    column["units"]["Прислужник"] = {"pos": [6, 4], "is_player": False, "speed": 6}
    column["units"]["Прислужник 2"] = {"pos": [6, 5], "is_player": False, "speed": 6}
    column["units"]["Прислужник 3"] = {"pos": [6, 9], "is_player": False, "speed": 6}
    srv.state["battle"] = column
    # Порядок строк НЕВЫГОДНЫЙ: второй метит в клетку первого, а тот ещё не ушёл.
    col_applied, col_rejected = srv.apply_enemy_moves([
        {"name": "Прислужник 2", "pos": [6, 4]},
        {"name": "Прислужник", "pos": [5, 3]},
        {"name": "Прислужник 3", "pos": [6, 8]},
    ])
    col_moved = {name: pos for name, pos in col_applied}
    check("все три врага сдвинулись за ОДИН ответ модели",
          len(col_applied) == 3, col_applied)
    check("первый ушёл со своей клетки", col_moved.get("Прислужник") == [5, 3], col_moved)
    check("второй занял освободившуюся клетку",
          col_moved.get("Прислужник 2") == [6, 4], col_moved)
    check("третий тоже пошёл", col_moved.get("Прислужник 3") == [6, 8], col_moved)
    check("отказов нет", col_rejected == [], col_rejected)
    check("состояние согласовано: никто не в одной клетке",
          len({tuple(u["pos"]) for u in column["units"].values()})
          == len(column["units"]), column["units"])

    # Настоящая занятая клетка (чужой юнит никуда не идёт) по-прежнему отбивается,
    # и цикл проходов на этом заканчивается, а не крутится.
    stuck_applied, stuck_rejected = srv.apply_enemy_moves([
        {"name": "Прислужник 3", "pos": [4, 6]},  # клетка игрока, игрок не двигается
    ])
    check("занятая клетка отбита, повторы не бесконечны",
          stuck_applied == [] and len(stuck_rejected) == 1, (stuck_applied, stuck_rejected))
    check("причина — код занятости", stuck_rejected[0][1] == S.MOVE_CELL_TAKEN,
          stuck_rejected)
    # Имя с потерянным пробелом сопоставляется с юнитом на карте: модель пишет
    # «Прислужник2» там, где стоит «Прислужник 2».
    typo_applied, _typo_rejected = srv.apply_enemy_moves([
        {"name": "Прислужник2", "pos": [7, 4]},
    ])
    check("имя без пробела опознано",
          [name for name, _ in typo_applied] == ["Прислужник 2"], typo_applied)

    # На НЕготовом поле ходы не применяются: юнитов ещё нет, координаты бессмысленны.
    srv.state["battle"] = b
    b["ready"] = False
    none_applied, none_rejected = srv.apply_enemy_moves([{"name": "Огр", "pos": [7, 10]}])
    check("на недостроенном поле ходы не применяются",
          none_applied == [] and none_rejected == [] and
          b["units"]["Огр"]["pos"] == [8, 10],
          (none_applied, none_rejected, b["units"]["Огр"]["pos"]))
    b["ready"] = True

    # Снимок карты помечает, кто враг, а кто игрок: без этого просьба «двигай врагов»
    # беспредметна — модель не отличает свои фигуры от чужих.
    snapshot = P.battle_map_block(b)
    check("снимок карты помечает игрока", "Аня (игрок)" in snapshot, snapshot)
    check("снимок карты помечает врага", "Огр (враг)" in snapshot, snapshot)
    check("снимок перечисляет врагов чек-листом",
          "Врагов на поле 2" in snapshot and "Огр, Гоблин" in snapshot, snapshot)
    # Боевая надстройка просит блок ХОД и запрещает трогать игроков.
    check("BATTLE_ADDON просит блок ХОД", "ХОД" in P.BATTLE_ADDON, P.BATTLE_ADDON[:40])
    check("BATTLE_ADDON запрещает двигать игроков",
          "игрок" in P.BATTLE_ADDON.lower(), "")
    check("BATTLE_ADDON требует ход ВСЕМ врагам за один ответ",
          "ВСЕМ врагам" in P.BATTLE_ADDON, "")

    print("\n=== T. групповая инициатива (этап 19г)")
    # Одна сторона — один бросок, модификатор средний по отряду. Это упрощение 5e
    # ради одного запроса на раунд: пошаговая очередь стоила бы N обращений к модели.
    quick = R.initiative_roll(2, rng=FixedRng([15]))
    check("бросок разложен: кубик, модификатор, итог",
          quick == {"roll": 15, "mod": 2, "total": 17}, quick)
    check("дробный средний модификатор округляется вниз",
          R.initiative_roll(1.5, rng=FixedRng([10]))["mod"] == 1)
    fast = player(stats={"СИЛ": 10, "ЛОВ": 18, "ТЕЛ": 10, "ИНТ": 10, "МДР": 10, "ХАР": 10})
    slow = player(stats={"СИЛ": 10, "ЛОВ": 8, "ТЕЛ": 10, "ИНТ": 10, "МДР": 10, "ХАР": 10})
    check("средний модификатор стороны считается по бойцам",
          S.side_average_mod({"Быстрый": fast, "Медленный": slow}) == 1.5,
          S.side_average_mod({"Быстрый": fast, "Медленный": slow}))
    check("на поле стоят не все: считаются только участники",
          S.side_average_mod({"Быстрый": fast, "Медленный": slow}, ["Быстрый"]) == 4.0)
    check("пустая сторона даёт ноль, а не падение",
          S.side_average_mod({}, []) == 0.0)

    field_i = S.default_battle()
    field_i["active"] = True
    # Игроки берут ничью: 10+0 против 10+0 — сторона отряда не должна проигрывать.
    tie = S.roll_initiative(field_i, {"Аня": player()}, ["Аня"], rng=FixedRng([10, 10]))
    check("ничья за игроками", tie["first"] == S.SIDE_PLAYERS, tie)
    check("итог лёг в состояние",
          field_i["initiative"] == {"first": S.SIDE_PLAYERS, "players": 10, "enemies": 10},
          field_i["initiative"])
    lose = S.roll_initiative(field_i, {"Аня": player()}, ["Аня"], rng=FixedRng([5, 17]))
    check("больший итог ходит первым", lose["first"] == S.SIDE_ENEMIES, lose)
    check("enemies_act_first читает состояние", S.enemies_act_first(field_i))
    check("небросанная инициатива не даёт врагам первенства",
          not S.enemies_act_first(S.default_battle()))
    check("мусор в инициативе чистится",
          S.clean_battle(dict(field_i, initiative={"first": "чушь"}))["initiative"] == {},
          "")
    check("частичная инициатива не принимается",
          S.clean_battle(dict(field_i, initiative={"first": "players"}))["initiative"] == {})
    check("честная инициатива переживает чистку",
          S.clean_battle(field_i)["initiative"]["first"] == S.SIDE_ENEMIES)
    # Промпт сообщает порядок словами, без чисел: числа уже объявлены игрокам.
    snap_first = P.battle_map_block(dict(field_i, units={
        "Аня": {"pos": [1, 5], "is_player": True, "speed": 6}}))
    check("снимок карты сообщает инициативу врагов",
          "Инициатива за врагами" in snap_first, snap_first)
    check("чисел броска в промпте нет", "d20" not in snap_first, snap_first)

    # Сервер: бой по типу сцены кидает инициативу сам, а конец боя её забывает.
    srv.state["players"] = {"Аня": player(hp=10, max_hp=10)}
    srv.state["battle"] = S.default_battle()
    srv.state["scene_type"] = "покой"
    await srv.battle_cmd(W(), "Аня", "start")
    started = srv.state["battle"]
    check("/battle start кидает инициативу", bool(started.get("initiative")),
          started.get("initiative"))
    check("сторона выбрана из двух известных",
          started["initiative"]["first"] in (S.SIDE_PLAYERS, S.SIDE_ENEMIES),
          started["initiative"])
    phrase = srv.initiative_phrase({"first": S.SIDE_PLAYERS,
                                    "players": {"roll": 14, "mod": 2, "total": 16},
                                    "enemies": {"roll": 9, "mod": 0, "total": 9}})
    check("фраза объявления показывает оба итога и кто первый",
          "16" in phrase and "9" in phrase and "Отряд действует первым" in phrase, phrase)
    await srv.battle_cmd(W(), "Аня", "end")
    check("конец боя забывает инициативу",
          srv.state["battle"]["initiative"] == {}, srv.state["battle"]["initiative"])

    print("\n=== U. бюджет действий уходит клиенту готовыми числами")
    # Строка ресурсов во вкладке «Скиллы» («Манна[5\10], действие[1\1],
    # доп.действие[1\1]») печатается клиентом, но числа считает СЕРВЕР: клиент не
    # импортирует dnd и про класс с уровнем ничего не знает. С этапа 21 к максимумам
    # прибавились траты раунда, и строка перестала быть витриной.
    mage = player(hp=10, max_hp=10)
    mage["class_name"] = "волшебник"
    check("база 5e: одно действие и одно дополнительное",
          S.action_budget(mage) == {"actions": 1, "bonus": 1}, S.action_budget(mage))
    fighter = player(hp=10, max_hp=10)
    fighter["class_name"] = "рыцарь"
    fighter["level"] = 5
    check("воин пока тоже с одним действием (шов под прокачку)",
          S.action_budget(fighter) == {"actions": 1, "bonus": 1},
          S.action_budget(fighter))
    check("мусор вместо карточки не роняет расчёт",
          S.action_budget(None) == {"actions": 1, "bonus": 1})
    check("профиль класса несёт надбавку действий",
          S.class_profile("воин").get("extra_actions") == 0,
          S.class_profile("воин"))
    # Прибавка считается в ОДНОМ месте: подкрутили профиль — выросло и в бюджете.
    saved = S.CLASS_PROFILES["воин"]["extra_actions"]
    S.CLASS_PROFILES["воин"]["extra_actions"] = 1
    check("надбавка профиля попадает в бюджет",
          S.action_budget(fighter) == {"actions": 2, "bonus": 1},
          S.action_budget(fighter))
    S.CLASS_PROFILES["воин"]["extra_actions"] = saved
    srv.state["players"] = {"Аня": mage}
    view = srv.state_for("Аня")
    budget = view.get("action_budget") or {}
    check("состояние адресата несёт action_budget",
          budget.get("actions") == 1 and budget.get("bonus") == 1, budget)
    # С этапа 21 бюджет ещё и ЧЕСТНЫЙ: рядом с максимумами едут потраченное действие,
    # израсходованная реакция и остаток шагов — клиент печатает по ним «действие[0\1]».
    check("рядом с максимумами едут траты раунда",
          budget.get("used") == 0 and budget.get("reaction_used") == 0
          and "move_left" in budget, budget)
    check("и spellbook рядом с ним",
          isinstance(view.get("spellbook"), list), type(view.get("spellbook")))
    check("незнакомое имя не роняет сборку состояния",
          (srv.state_for("Никто").get("action_budget") or {}).get("actions") == 1,
          srv.state_for("Никто").get("action_budget"))


asyncio.run(scenario())

print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("этап 18: тактическая карта работает")
