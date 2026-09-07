"""Сборка боевой сцены: карта от модели и скорость игроков на ней.

Верхний связующий слой пакета dnd/battle. Поле чинит геометрию, stats строит
числа врага, combat вычисляет скорость по карточке, а этот модуль применяет всё
это к изменяемой сцене боя и возвращает отчёт серверу.

Граница: чистка и миграция сейва (clean_battle, clean_fallen, normalize)
остаются в dnd/state.py. Здесь меняется только уже созданная боевая сцена.
"""

from .combat import player_speed
from .field import (
    BATTLE_DEFAULT_SPEED, BATTLE_MAX_ENEMY_GAP, BATTLE_MAX_SIZE,
    BATTLE_MIN_ENEMY_GAP, MAP_WALL_SHARE_MAX, _free_cell_away,
    carve_paths, clear_breathing_room,
)
from .stats import enemy_stats


def sync_unit_speeds(state):
    """Переносит скорость игроков из карточек в юниты на карте. Возвращает изменённые имена.

    Нужна потому, что скорость с этапа 25 зависит от НАДЕТОГО (тяжёлый доспех не по силам
    отнимает две клетки), а хранится она в юните: подсветка хода, бюджет перемещения и
    проверка «дошёл ли» читают unit["speed"], и таких мест полдюжины. Пересчитывать её на
    каждом чтении значило бы протаскивать карточку игрока в геометрию, которая о карточках
    ничего не знает и знать не должна.

    Вызывается там, где карточка могла измениться: при загрузке (normalize) и перед
    рассылкой состояния — то есть после любой команды, включая надевание доспеха.
    Отдельного «обнови скорость» на местах нет намеренно: забыть его было бы легко,
    и доспех начинал бы действовать через раунд после надевания.
    """
    if not isinstance(state, dict):
        return []
    battle = state.get("battle")
    units = battle.get("units") if isinstance(battle, dict) else None
    if not isinstance(units, dict):
        return []
    players = state.get("players") if isinstance(state.get("players"), dict) else {}
    changed = []
    for name, unit in units.items():
        if not isinstance(unit, dict) or not unit.get("is_player"):
            continue
        card = players.get(name)
        if not isinstance(card, dict):
            continue
        speed = player_speed(card)
        if unit.get("speed") != speed:
            unit["speed"] = speed
            changed.append(name)
    return changed


def apply_map_block(battle, proposal, keep_players=True, allow_resize=False, level=1):
    """Строит сетку по предложению модели. Возвращает отчёт о том, что принято.

    Инвариант «модель предлагает, код решает», распространённый на пространство:
    модель присылает стены, местность и врагов, а сервер решает, что из этого законно.
    Отвергается молча и поштучно, а не блоком целиком: одна стена за краем сетки
    не повод остаться без поля.

    keep_players — сохранить уже стоящих на карте игроков. Их позиции ставит игра,
    и перестройка поля не должна их сбрасывать; но если игрок оказался в стене,
    которую модель только что нарисовала, стена уступает — фигурка уже там стоит.

    allow_resize — принять размер сетки из предложения. По умолчанию НЕТ: размер выбирает
    сервер (`suggest_grid`) при активации боя, потому что замер показал, что модель на
    просьбу «выбери размер» повторяет то число, которое видит в снимке карты, — 20×20 во
    всех шести ответах. Флаг оставлен для хоста и тестов, которым нужна конкретная сетка.

    level — уровень отряда: им масштабируется таблица тиров для врагов, которых нет
    в бестиарии (см. enemy_stats). Книжные существа уровнем не масштабируются.
    """
    report = {"width": 0, "height": 0, "walls": 0, "terrain": 0, "enemies": 0,
              "rejected": 0, "moved": 0}
    if not isinstance(battle, dict) or not isinstance(proposal, dict):
        return report
    width = proposal.get("width")
    height = proposal.get("height")
    if isinstance(width, int) and isinstance(height, int) and \
            5 <= width <= BATTLE_MAX_SIZE and 5 <= height <= BATTLE_MAX_SIZE:
        if allow_resize:
            battle["width"], battle["height"] = width, height
        elif (width, height) != (battle["width"], battle["height"]):
            # Не ошибка и не повод браковать блок: размер модель пишет по привычке,
            # а стены в нём законны. Хосту это видно в отчёте.
            report["size_ignored"] = [width, height]
    report["width"], report["height"] = battle["width"], battle["height"]

    players = {name: unit for name, unit in (battle.get("units") or {}).items()
               if unit.get("is_player")} if keep_players else {}
    # Сетка могла УМЕНЬШИТЬСЯ: игроки расставлены до построения поля (столбец у левого
    # края по центру высоты 20), а модель вправе прислать «КАРТА: 15x10». Тогда фигура
    # с y=10 оказывалась ЗА краем: карта её рисует вне поля, а reachable_cells честно
    # считает ходы из несуществующей клетки. Возвращаем внутрь по ближайшей границе,
    # а не отбрасываем: игрок в бою есть, вопрос только где он стоит.
    #
    # Прижатие к границе сводит соседние фигуры в одну клетку (y=10 и y=11 оба станут 9),
    # поэтому занятая клетка разводится поиском ближайшей свободной — тем же, которым
    # расставляются враги, только без требования дистанции.
    taken = set()
    for unit in players.values():
        pos = unit.get("pos")
        if not (isinstance(pos, (list, tuple)) and len(pos) >= 2):
            continue
        spot = (max(0, min(battle["width"] - 1, pos[0])),
                max(0, min(battle["height"] - 1, pos[1])))
        if spot in taken:
            spot = _free_cell_away(battle, spot, taken, 0, []) or spot
        unit["pos"] = [spot[0], spot[1]]
        taken.add(spot)

    walls = []
    seen = set()
    for entry in proposal.get("walls") or []:
        if not (isinstance(entry, (list, tuple)) and len(entry) == 2):
            continue
        x, y = entry[0], entry[1]
        if not (isinstance(x, int) and isinstance(y, int)
                and 0 <= x < battle["width"] and 0 <= y < battle["height"]):
            report["rejected"] += 1
            continue
        if (x, y) in taken or (x, y) in seen:
            report["rejected"] += 1
            continue
        seen.add((x, y))
        walls.append([x, y])
    # Слишком много стен — это не препятствия, а заливка области: замер живой модели
    # дал 120 стен подряд, запечатавших половину карты вместе с отрядом. Отбрасываем
    # весь набор, а не подрезаем: половина заливки — стена посреди пустоты,
    # то есть бессмысленная геометрия вместо честного «стен нет».
    #
    # Считается только ВНУТРЕННЯЯ часть набора. Стена на внешнем ободе сетки (x=0,
    # y=0, x=w-1, y=h-1) — это обвод комнаты: за край и так не ходят, такая стена лишь
    # сужает арену на клетку. На сетке 20×20 обод стоит 76 клеток из 400, то есть 19%
    # — он один переваливал порог и уносил с собой всю осмысленную геометрию.
    # Замер форматов карты: на трёх сценах из шести стены отбрасывались целиком
    # именно из-за обода, при десятке настоящих препятствий внутри.
    inner = [w for w in walls
             if 0 < w[0] < battle["width"] - 1 and 0 < w[1] < battle["height"] - 1]
    inner_area = max(1, (battle["width"] - 2) * (battle["height"] - 2))
    if len(inner) > int(inner_area * MAP_WALL_SHARE_MAX):
        report["rejected"] += len(walls)
        report["walls_dropped"] = len(walls)
        walls = []
        seen = set()
    battle["walls"] = walls
    report["walls"] = len(walls)

    terrain = {}
    for zone, cells in (proposal.get("terrain") or {}).items():
        valid = [[c[0], c[1]] for c in cells or []
                 if isinstance(c, (list, tuple)) and len(c) == 2
                 and isinstance(c[0], int) and isinstance(c[1], int)
                 and 0 <= c[0] < battle["width"] and 0 <= c[1] < battle["height"]
                 and (c[0], c[1]) not in seen]
        if valid:
            terrain[str(zone)[:20]] = valid
            report["terrain"] += len(valid)
    battle["terrain"] = terrain

    units = dict(players)
    player_cells = [(u["pos"][0], u["pos"][1]) for u in players.values()]
    for enemy in proposal.get("enemies") or []:
        if not isinstance(enemy, dict):
            continue
        pos = enemy.get("pos")
        name = str(enemy.get("name") or "").strip()[:32]
        if not name or not (isinstance(pos, (list, tuple)) and len(pos) == 2):
            report["rejected"] += 1
            continue
        x, y = pos[0], pos[1]
        if not (isinstance(x, int) and isinstance(y, int)):
            report["rejected"] += 1
            continue
        # Клетка за краем сетки — теперь чаще НАША вина, а не ошибка модели: размер поля
        # выбирает сервер, а модель размера не знает наверняка и мыслит привычными 20×20.
        # Поэтому прижимаем внутрь, как игроков при уменьшении сетки, а не отбрасываем:
        # врага, названного в прозе, терять нельзя — без него бой не начнётся.
        if not (0 <= x < battle["width"] and 0 <= y < battle["height"]):
            report["clamped"] = report.get("clamped", 0) + 1
            x = max(0, min(battle["width"] - 1, x))
            y = max(0, min(battle["height"] - 1, y))
        # Тёзка уже на карте. Раньше такого врага отбрасывали, и это стоило боя:
        # в живом замере модель назвала всех трёх противников «Утопленник», из троих
        # на поле остался один. Имена нужны только для адресации, поэтому код их
        # разводит сам — это то же «модель предлагает, код решает», что и с клетками.
        if name in units:
            base = name[:28]
            suffix = 2
            while f"{base} {suffix}" in units and suffix < 20:
                suffix += 1
            candidate = f"{base} {suffix}"
            if candidate in units:
                report["rejected"] += 1
                continue
            name = candidate
        # Модель промахивается дистанцией в ОБЕ стороны: кладёт вплотную (бой начинается
        # свалкой) или по углам сетки (бой начинается тремя ходами по пустому полю).
        # Подтягиваем к ближайшей законной клетке, а не отвергаем: место расстановки
        # она выбрала осмысленно, ошиблась только дальностью.
        spot = _free_cell_away(battle, (x, y), seen | taken,
                               BATTLE_MIN_ENEMY_GAP, player_cells,
                               max_gap=BATTLE_MAX_ENEMY_GAP)
        if spot is None:
            report["rejected"] += 1
            continue
        if spot != (x, y):
            report["moved"] += 1
        taken.add(spot)
        # Боевые числа врага: бестиарий по имени, иначе таблица тиров по слову модели.
        # Считаются ЗДЕСЬ, при постановке на поле, а не при первом ударе: hp врага видно
        # на карте с начала боя, и «сколько в нём осталось» не должно зависеть от того,
        # успел ли кто-то по нему попасть.
        #
        # Одна и та же строка скобок подаётся под все три слова: разбирает её _match_word
        # по трём разным таблицам синонимов, и порядок слов внутри скобок поэтому свободен.
        # Делить строку здесь значило бы требовать от модели фиксированный порядок.
        traits = enemy.get("traits") if isinstance(enemy.get("traits"), str) else ""
        stats = enemy_stats(name, traits, traits, level, nature=traits)
        # source остаётся В ЮНИТЕ (этап 23): по нему добыча узнаёт пул незнакомого
        # существа. Раньше поле выбрасывалось как отчётное, и тир, названный моделью
        # один раз в блоке КАРТА, терялся навсегда.
        units[name] = {"pos": [spot[0], spot[1]], "speed": BATTLE_DEFAULT_SPEED,
                       "is_player": False, **stats}
        report.setdefault("stats", {})[name] = stats["source"]
        report["enemies"] += 1
    battle["units"] = units
    # Стены не должны запирать отряд отдельно от противников. РАНЬШЕ в этом случае стены
    # снимались ЦЕЛИКОМ, и одна неудачная перегородка превращала пещеру в пустое поле —
    # то есть код наказывал за интересную карту. Теперь проходы прорубаются: пещера
    # остаётся пещерой, а дойти до врага можно. Решение пользователя.
    #
    # Порядок важен: сперва дороги между областями, потом воздух вокруг фигурок. Обратный
    # порядок освободил бы клетки, которые дорога всё равно пробьёт.
    carved = carve_paths(battle)
    if carved:
        report["carved"] = carved
    freed = clear_breathing_room(battle)
    if freed:
        report["freed"] = freed
    report["walls"] = len(battle.get("walls") or [])
    # Поле считается построенным только если на нём есть с кем драться. Пустой блок
    # КАРТА (модель прислала маркер без врагов) оставляет ready=False, и следующий
    # раунд попросит построение снова — иначе игроки стояли бы на пустой сетке
    # до конца боя.
    has_enemies = any(not u.get("is_player") for u in units.values())
    battle["ready"] = bool(has_enemies)
    report["ready"] = battle["ready"]
    return report
