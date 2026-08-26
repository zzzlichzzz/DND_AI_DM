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
from dnd.server import GameServer, BATTLE_THINKING_BUDGET as SRV_BATTLE_THINKING, \
    PEACE_THINKING_BUDGET as SRV_PEACE_THINKING  # noqa: E402

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


def player(**fields):
    return dict(S.new_player(), **fields)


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

    async def fake(state, actions, rolls, model=None, secret=(), roll_details=None, thinking_budget=0):
        return PA_parse_scene(
            "### ВСЕМ\nОгр преграждает путь!\n### ТИП: бой",
            list(state["players"])), None, "модель"

    import dnd.parse as PA_mod
    PA_parse_scene = PA_mod.parse_scene
    saved_parse = None

    # Подменяем generate_scene чтобы вернуть ТИП: бой
    async def fake_with_type(state, actions, rolls, model=None, secret=(), roll_details=None, thinking_budget=0):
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

    print("\n=== E. /battle move по проводу")
    w2 = W()
    srv.clients[w2] = w2  # фиктивный
    srv.actions.clear()

    from dnd.parse import parse_scene as _ps

    async def quiet(state, actions, rolls, model=None, secret=(), roll_details=None, thinking_budget=0):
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

    print("\n=== L. заливка стенами и запирание отряда отбрасываются")
    flood = S.default_battle()
    flood["active"] = True
    flood["units"]["Аня"] = {"pos": [1, 10], "is_player": True, "speed": 6}
    # Живой замер: модель залила прямоугольник 12x10 = 120 стен на карте 20x20,
    # то есть запечатала половину поля вместе с отрядом.
    flood_report = S.apply_map_block(flood, {
        "width": 20, "height": 20,
        "walls": [[x, y] for x in range(12) for y in range(10)],
        "terrain": {}, "enemies": [{"name": "Утопленник", "pos": [1, 13]}]})
    check("заливка стенами отброшена целиком", flood["walls"] == [],
          len(flood["walls"]))
    check("отчёт объясняет отброс", flood_report.get("walls_dropped") == 120,
          flood_report)
    check("враг при этом на карте", flood_report["enemies"] == 1, flood_report)
    trap = S.default_battle()
    trap["active"] = True
    trap["units"]["Аня"] = {"pos": [1, 10], "is_player": True, "speed": 6}
    trap_report = S.apply_map_block(trap, {
        "width": 20, "height": 20,
        "walls": [[3, y] for y in range(20)],
        "terrain": {}, "enemies": [{"name": "Орк", "pos": [15, 10]}]})
    check("стена во всю высоту снята: до врага должно быть можно дойти",
          trap["walls"] == [], trap["walls"])
    check("и это отражено в отчёте", trap_report.get("walls_dropped") == 20,
          trap_report)
    check("связность проверяется прямо", S.units_connected(trap))
    walled = {"width": 20, "height": 20,
              "walls": [[3, y] for y in range(20)],
              "units": {"A": {"pos": [1, 1]}, "B": {"pos": [15, 1]}}}
    check("units_connected видит настоящее запирание",
          not S.units_connected(walled))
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
    # А заливка внутренней части по-прежнему отбрасывается целиком — вместе с рамкой,
    # потому что осмысленной геометрии в таком наборе всё равно нет.
    flood = [[x, y] for x in range(2, 14) for y in range(2, 14)]
    _, report_flood = field_with(frame + flood)
    check("заливка внутренней части отброшена вместе с рамкой",
          report_flood["walls"] == 0, report_flood)
    check("отчёт называет число снятых стен",
          report_flood.get("walls_dropped") == len(frame) + len(flood),
          report_flood.get("walls_dropped"))
    # Порог считается от внутренней площади, поэтому на маленькой сетке он строже
    # в абсолютных числах, а не «столько же стен, сколько на большой».
    small_flood = [[x, y] for x in range(2, 6) for y in range(2, 6)]
    _, report_small = field_with(small_flood, size=10)
    check("на сетке 10×10 та же заливка отброшена",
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


asyncio.run(scenario())

print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("этап 18: тактическая карта работает")
