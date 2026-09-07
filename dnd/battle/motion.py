"""Движение и пути: дальность удара и маршруты по клеткам поля боя.

Дом двенадцати имён — ВЕРХНИЙ слой пакета dnd/battle (этап 50): состояние
(state) и сервер не знает, зато умеет геометрию (.geometry), поле (.field)
и числа юнитов (.stats). Здесь бой отвечает на ровно тот вопрос, который
задаёт КЛЕТКЕ: достанет ли юнит до цели (can_reach_cell, can_attack,
attack_reach), куда он дойдёт за ход и с какой ценой (reachable_cells,
validate_move, move_cost) и как проложить маршрут через занятые клетки
(bfs_path с последующим apply_move).

Применение хода к переданному состоянию и списание шагов выполняет apply_move здесь же.
Наверх — ни одной зависимости: все импорты либо вниз по пакету, либо
в нижние слои проекта (правила, каталог, снаряжение, слой русского слова).
"""

import heapq

try:
    from .. import rules
    from ..effects import MOVEMENT_BLOCKED, blocks_movement
except ImportError:
    # Плоская ветка для запуска из каталога dnd и сборки без пакета (этап 35).
    import rules
    from effects import MOVEMENT_BLOCKED, blocks_movement

try:
    from ..content.items import SLOT_WEAPON
    from ..gear import inventory_names, worn_info
    from ..text import _yo
except ImportError:
    from content.items import SLOT_WEAPON
    from gear import inventory_names, worn_info
    from text import _yo

from .field import BATTLE_DEFAULT_SPEED, MOVE_CELL_TAKEN
from .geometry import cell_distance, has_line_of_sight, is_wall
from .stats import is_enemy_unit



# Слова дальнего оружия в сумке. С этапа 25 это ВТОРАЯ линия, а не единственная:
# дальность задаёт НАДЕТОЕ оружие каталога, и слова нужны только там, где оружие не
# надето вовсе — предмет вне каталога («трофейный лук хоста») или сейв до слотов.
# Список короткий нарочно: ложное «у тебя есть лук» хуже отсутствующего.


RANGED_WEAPON_WORDS = ("лук", "арбалет", "праща", "дротик", "мушкет", "духовая трубка",
                       "метательн", "сюрикен", "болас")


def player_ranged(player):
    """Бьёт ли игрок издалека. Сначала надетое оружие, потом слова сумки.

    Порядок именно такой, и он важен. Надетое — это ЯВНЫЙ выбор игрока, и он сильнее
    любой догадки: воин с мечом в руках и луком в мешке дерётся мечом. Если же оружие
    не надето, вернуться к словам приходится — иначе персонаж с трофейным луком хоста
    (вещь вне каталога, слота ей нет) потерял бы дальний бой, который у него был до
    этого этапа.

    Взять оружие в руки в 5e — бесплатное действие, поэтому «в сумке есть лук» и
    «стреляю» не противоречат друг другу, пока в руках не занято другое.
    """
    if not isinstance(player, dict):
        return False
    weapon = worn_info(player, SLOT_WEAPON)
    if weapon is not None:
        return bool(weapon.get("ranged"))
    haystack = _yo(" ".join(inventory_names(player.get("inventory")))).lower()
    return any(_yo(word) in haystack for word in RANGED_WEAPON_WORDS)


def attack_reach(entity, ranged=None):
    """Досягаемость атаки в клетках: ближний бой 1, дальний RANGED_REACH.

    ranged=None — «спроси сущность»: у врага признак прописан в юните (роль из блока
    КАРТА), у игрока он выводится из сумки (player_ranged). Одно место, где написано,
    кто чем достаёт; таблица оружия заменит вторую половину, не тронув вызовы.
    """
    if ranged is None:
        if is_enemy_unit(entity):
            ranged = bool(entity.get("ranged"))
        else:
            ranged = player_ranged(entity)
    return rules.RANGED_REACH if ranged else rules.MELEE_REACH


def can_reach_cell(battle, from_pos, target_pos, reach, allow_self=False):
    """Достаю ли я отсюда до ЭТОЙ КЛЕТКИ. Возвращает (можно, причина).

    Обобщение can_attack на клетку (этап 21): удар, выстрел, точечное заклинание и
    наведение площади спрашивают ровно одно и то же — «дотянусь ли я до точки, и не
    мешает ли камень». Разница между ними только в числе досягаемости и в том,
    разрешено ли целить в себя, поэтому оба стали параметрами, а не отдельными
    реализациями геометрии.

    allow_self=True нужен площади: Огненный шар в клетку под собой — законная (и очень
    плохая) идея, а удар себя мечом — опечатка.

    Причина — КОД словом («далеко», «стена», «сам себя», «нет позиции»), а не готовая
    фраза: её печатает сервер, а тесты сверяют по ней.
    """
    if not (isinstance(from_pos, (list, tuple)) and isinstance(target_pos, (list, tuple))):
        return False, "нет позиции"
    if not allow_self and list(from_pos[:2]) == list(target_pos[:2]):
        return False, "сам себя"
    if cell_distance(from_pos, target_pos) > max(0, int(reach or 0)):
        return False, "далеко"
    if not has_line_of_sight(battle, from_pos, target_pos):
        return False, "стена"
    return True, ""


def can_attack(battle, attacker_pos, target_pos, entity=None, ranged=None):
    """Можно ли отсюда ударить туда. Возвращает (можно, причина).

    Тонкая обёртка над can_reach_cell: она отвечает за геометрию, а здесь остаётся
    единственное, что специфично для атаки, — досягаемость по оружию (attack_reach).
    Попадание считает resolve_attack, и разделение намеренное: бросок не должен зависеть
    от геометрии, иначе его нельзя проверить без карты.
    """
    return can_reach_cell(battle, attacker_pos, target_pos,
                          attack_reach(entity, ranged))


def reachable_cells(battle, unit_name, dash=False, origin=None, budget=None, entity=None):
    """Клетки, достижимые юнитом за один ход, с ценой пути до каждой.

    Возвращает {(x, y): цена}. Клетка отсчёта в результат НЕ входит.

    origin — откуда считать бюджет. По умолчанию текущая позиция юнита, но сервер
    передаёт сюда ЯКОРЬ начала отрезка движения: игрок переставляет маркер сколько
    угодно раз, и если бы бюджет отсчитывался от последней примерки, повторные клики
    уносили бы его через всю карту шагами по шесть клеток.

    budget — сколько клеток ОСТАЛОСЬ (этап 21, решение пользователя): «если игрок из 6
    дальности потратил 3, а после активировал что-то, то его дальность из той точки где
    он активировал будет уже на 3 меньше». Действие не обнуляет движение и не
    восстанавливает его: остаток переносится через действие вместе с новым якорём.
    None значит «полная скорость» — так ходят враги и так считается начало раунда.

    Правила стоимости (вариант DMG «1-2-1-2», решение пользователя вместо
    упрощения PHB): ортогональный шаг стоит 1, диагональный — попеременно 1 и 2
    (первая диагональ 1, вторая 2, третья 1…). Без этого правила диагональ
    бесплатна, и радиус движения по диагонали оказывается в 1.41 раза дальше,
    чем по прямой, — на глаз это выглядит как ошибка, потому что ею и является.

    Клетка труднопроходимой местности УДВАИВАЕТ цену входа (болото ×2).

    Дейкстра по расширенному состоянию (клетка, чётность использованных
    диагоналей): цена диагонали зависит от истории пути, поэтому чётность —
    часть состояния поиска, а не свойство клетки. Иначе жадный обход давал бы
    неоптимальные цены на картах со смесью прямых и диагональных участков.

    Стены непроходимы. Занятые клетки нельзя ЗАНЯТЬ, но можно пройти мимо:
    отряд не должен запирать сам себя в коридоре.
    """
    units = battle.get("units") or {}
    unit = units.get(unit_name)
    if not isinstance(unit, dict):
        return {}
    if blocks_movement(entity if entity is not None else unit):
        return {}
    pos = origin if origin is not None else (unit.get("pos") or [0, 0])
    speed = unit.get("speed")
    speed = speed if isinstance(speed, int) and speed > 0 else BATTLE_DEFAULT_SPEED
    if isinstance(budget, int) and not isinstance(budget, bool):
        # Остаток движения приходит уже посчитанным. Отрицательный (порча состояния)
        # означает «идти некуда», а не «иди назад».
        budget = max(0, budget)
    else:
        budget = speed * (2 if dash else 1)
    width = battle.get("width", 20)
    height = battle.get("height", 20)
    walls = set((w[0], w[1]) for w in battle.get("walls") or [])
    rough = _terrain_set(battle)
    occupied = _occupied_set(battle, unit_name)

    start = (pos[0], pos[1])
    # best[(cell, parity)] — минимальная цена достижения с такой чётностью диагоналей.
    best = {(start, 0): 0}
    heap = [(0, start, 0)]
    reached = {}
    while heap:
        cost, cell, parity = heapq.heappop(heap)
        if cost > best.get((cell, parity), float("inf")):
            continue
        if cell != start:
            # Клетка достижима; храним минимум по обеим чётностям.
            if cost < reached.get(cell, float("inf")):
                reached[cell] = cost
        if cost >= budget:
            continue
        cx, cy = cell
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                if dx == 0 and dy == 0:
                    continue
                nx, ny = cx + dx, cy + dy
                if not (0 <= nx < width and 0 <= ny < height):
                    continue
                if (nx, ny) in walls:
                    continue
                diagonal = dx != 0 and dy != 0
                # Вторая диагональ в пути стоит 2 — отсюда попеременность.
                step = (2 if parity else 1) if diagonal else 1
                if (nx, ny) in rough:
                    step *= 2
                new_cost = cost + step
                if new_cost > budget:
                    continue
                new_parity = (1 - parity) if diagonal else parity
                key = ((nx, ny), new_parity)
                if new_cost < best.get(key, float("inf")):
                    best[key] = new_cost
                    heapq.heappush(heap, (new_cost, (nx, ny), new_parity))
    # Занятые клетки достижимы транзитом, но встать в них нельзя.
    return {cell: cost for cell, cost in reached.items() if cell not in occupied}


def validate_move(battle, unit_name, target_pos, dash=False, origin=None, budget=None,
                  entity=None):
    """Проверяет ход юнита на карте. Возвращает (ok, причина).

    Дальность считается тем же аппаратом, что рисует подсветку у клиента
    (reachable_cells): если бы валидация и подсветка считали по-разному, игрок
    видел бы доступную клетку и получал отказ по ней. Один источник геометрии.

    origin — якорь начала отрезка движения, budget — остаток клеток; см. reachable_cells.

    Причина «клетка занята» возвращается КОДОМ (MOVE_CELL_TAKEN), а не свободной фразой:
    по ней сервер отличает отказ, который стоит повторить после чужого хода, от
    окончательного. Отряд врагов ходит колонной, и второй в строю идёт ровно туда,
    откуда первый ещё не ушёл, — см. server.apply_enemy_moves.
    """
    units = battle.get("units", {})
    unit = units.get(unit_name)
    if unit is None:
        return False, "юнит не найден"
    tx, ty = target_pos[0], target_pos[1]
    width, height = battle["width"], battle["height"]
    if not (0 <= tx < width and 0 <= ty < height):
        return False, "вне карты"
    if is_wall(battle, [tx, ty]):
        return False, "стена"
    for other_name, other in units.items():
        if other_name != unit_name and other["pos"][0] == tx and other["pos"][1] == ty:
            return False, MOVE_CELL_TAKEN
    anchor = origin if origin is not None else (unit.get("pos") or [0, 0])
    if [tx, ty] == [anchor[0], anchor[1]]:
        return True, ""
    actor = entity if entity is not None else unit
    if blocks_movement(actor):
        return False, MOVEMENT_BLOCKED
    reach = reachable_cells(battle, unit_name, dash=dash, origin=anchor, budget=budget,
                            entity=actor)
    if (tx, ty) not in reach:
        if isinstance(budget, int) and not isinstance(budget, bool):
            # Остаток называется числом: «слишком далеко» после потраченного движения
            # выглядит как ошибка игры, если не сказать, сколько шагов осталось.
            return False, (f"слишком далеко или путь перекрыт "
                           f"(осталось шагов: {max(0, budget)})")
        limit = (unit.get("speed") or BATTLE_DEFAULT_SPEED) * (2 if dash else 1)
        return False, f"слишком далеко или путь перекрыт (бюджет {limit})"
    return True, ""


def move_cost(battle, unit_name, target_pos, origin=None, budget=None, entity=None):
    """Во сколько клеток обошёлся ход в эту точку. Недостижимая — None.

    Нужна учёту остатка движения (этап 21): сервер должен ЗНАТЬ цену уже сделанного
    шага, чтобы вычесть её из бюджета. Считается тем же reachable_cells, что и
    подсветка с валидацией, — цена шага обязана быть одна во всех трёх местах.
    """
    if not (isinstance(target_pos, (list, tuple)) and len(target_pos) >= 2):
        return None
    anchor = origin
    if anchor is None:
        unit = (battle.get("units") or {}).get(unit_name)
        anchor = (unit or {}).get("pos") or [0, 0]
    if [target_pos[0], target_pos[1]] == [anchor[0], anchor[1]]:
        return 0
    reach = reachable_cells(battle, unit_name, origin=anchor, budget=budget, entity=entity)
    return reach.get((target_pos[0], target_pos[1]))


def apply_move(battle, unit_name, target_pos):
    """Перемещает юнита после валидации. Позиция хранится как [x, y]."""
    units = battle.get("units", {})
    if unit_name in units:
        units[unit_name]["pos"] = [target_pos[0], target_pos[1]]


def _terrain_set(battle):
    """Множество клеток труднопроходимой местности."""
    result = set()
    for cells in (battle.get("terrain") or {}).values():
        for c in cells if isinstance(cells, list) else []:
            result.add((c[0], c[1]))
    return result


def _occupied_set(battle, exclude_name=""):
    """Множество занятых юнитами клеток (кроме исключённого юнита)."""
    result = set()
    for name, unit in (battle.get("units") or {}).items():
        if name == exclude_name:
            continue
        pos = unit.get("pos")
        if isinstance(pos, (list, tuple)) and len(pos) >= 2:
            result.add((pos[0], pos[1]))
    return result


def bfs_path(battle, start, goal, exclude_name=""):
    """BFS-поиск кратчайшего пути между двумя точками карты.

    Возвращает список клеток пути (включая старт и цель) или None если путь не существует.
    Стены блокируют, занятые клетки — проходимы (обойти можно рядом).
    Диагональные шаги разрешены как в DnD 5e.
    """
    width = battle.get("width", 20)
    height = battle.get("height", 20)
    walls = set((w[0], w[1]) for w in battle.get("walls", []))
    occupied = _occupied_set(battle, exclude_name)
    terrain = _terrain_set(battle)

    start_t = (start[0], start[1])
    goal_t = (goal[0], goal[1])
    if start_t == goal_t:
        return [list(start)]
    if start_t in walls or goal_t in walls:
        return None

    # 8 направлений (диагонали тоже, как в DnD 5e)
    directions = [(dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                  if (dx, dy) != (0, 0)]

    visited = {start_t}
    queue = [(start_t, [start_t])]
    while queue:
        (cx, cy), path = queue.pop(0)
        for dx, dy in directions:
            nx, ny = cx + dx, cy + dy
            next_cell = (nx, ny)
            if next_cell in visited or next_cell in walls:
                continue
            if not (0 <= nx < width and 0 <= ny < height):
                continue
            # Целевая клетка может быть занята другим юнитом — встать рядом нельзя,
            # но пройти через неё можно (для поиска пути это не стена).
            new_path = path + [next_cell]
            if next_cell == goal_t:
                return [list(p) for p in new_path]
            # Не можем встать на клетку, занятую другим юнитом (проходным).
            if next_cell in occupied:
                continue
            visited.add(next_cell)
            queue.append((next_cell, new_path))
    return None
    bonus_shield = any(str(entry.get("text") or "").lower().startswith("щит")
                       for entry in clean_conditions((player or {}).get("conditions")))
    return 10 + ability_mod(player, "ЛОВ") + (2 if bonus_shield else 0)
