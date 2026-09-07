"""Инициатива и ход группы: кто действует первым.

Дом — НИЖНИЙ слой пакета dnd/battle, как stats, calcs и intent: знает правила
(rules) и карточку героя (vitals.ability_mod), но не поле боя и не состояние.
Инициатива групповая, а не пошаговая — решение пользователя: один бросок на
сторону, и весь раунд стоит один вызов к модели, а не N.

Стороны заданы строками, а не флагом: в промпт и в объявление уходит слово, и
третья сторона (нейтралы, звери) когда-нибудь встанет рядом без правки схемы.
Разложение броска (кубик и модификатор) нужно ровно один раз — в объявлении и
в журнале в момент броска, — поэтому в сейве хранятся только ИТОГИ и сторона.

Граница: чистка карты боя (clean_battle) и сборка сейва (normalize) остались в
state.py и зовут сюда через фасад; бросок читает состояние, а не пишет его
(initiative кладётся вызывающим сервером).
"""

try:
    from .. import rules
except ImportError:
    # Плоская ветка для сборки без пакета dnd (этап 35, этап 47). Кубик бросает
    # код, а не модель.
    import rules

try:
    from ..vitals import ability_mod
except ImportError:
    from vitals import ability_mod

SIDE_PLAYERS = "players"


SIDE_ENEMIES = "enemies"


def clean_initiative(value):
    """Валидирует групповую инициативу. Мусор — пустой словарь, то есть «не кидали».

    Хранятся только ИТОГИ и сторона: разложение броска (кубик и модификатор) нужно ровно
    один раз — в объявлении и в журнале в момент броска, — а держать его в сейве значило бы
    показывать игрокам числа, которые уже нельзя перепроверить.
    """
    if not isinstance(value, dict):
        return {}
    first = value.get("first")
    if first not in (SIDE_PLAYERS, SIDE_ENEMIES):
        return {}
    totals = {}
    for side in (SIDE_PLAYERS, SIDE_ENEMIES):
        number = value.get(side)
        if not isinstance(number, int) or isinstance(number, bool):
            return {}
        # Итог d20 с модификатором: разумные пределы, всё вне них — порча сейва.
        totals[side] = max(-20, min(40, number))
    return {"first": first, SIDE_PLAYERS: totals[SIDE_PLAYERS],
            SIDE_ENEMIES: totals[SIDE_ENEMIES]}


def side_average_mod(players, names=None):
    """Средний модификатор Ловкости стороны игроков. Дробь не округляется здесь.

    Считается по тем, кто РЕАЛЬНО в бою: имена приходят от сервера (юниты на карте),
    а не берутся из всех карточек, иначе игрок, вошедший в лобби и не вставший на поле,
    менял бы инициативу отряда. Мёртвых отсекает сервер тем же списком.

    Пустая сторона даёт ноль, а не исключение: бой с одним хостом на карте — законный бой.
    """
    if not isinstance(players, dict):
        return 0.0
    chosen = [player for name, player in players.items()
              if isinstance(player, dict) and (names is None or name in names)]
    if not chosen:
        return 0.0
    return sum(ability_mod(player, rules.INITIATIVE_STAT) for player in chosen) / len(chosen)


def roll_initiative(battle, players, names=None, rng=None):
    """Кидает групповую инициативу и кладёт итог в battle["initiative"].

    Возвращает разложенный отчёт для объявления и журнала:
    {"first", "players": {"roll", "mod", "total"}, "enemies": {...}}.

    Групповая, а не пошаговая — решение пользователя. Каждый участник со своим кубиком
    потребовал бы очереди ходов, то есть отдельного обращения к модели на каждого
    противника: N запросов и N×токенов там, где сейчас весь раунд стоит один вызов.
    Сторона с большей суммой действует первой.

    У врагов модификатор НУЛЕВОЙ, и это не забывчивость: карточек и характеристик у них
    нет вовсе (враги живут только на карте, см. enemy_cmd), а выдумывать им Ловкость код
    не имеет права — числа берутся из данных, а не из воздуха. Когда этап 19д даст врагам
    характеристики, бонус придёт оттуда и менять придётся только эту строку.

    НИЧЬЯ — за игроками. Проигрывать при равенстве значило бы наказывать отряд за
    совпадение, у которого нет причины; перебрасывать — тратить кубики на то, что
    в групповой схеме всё равно решается одним числом.
    """
    party_mod = side_average_mod(players, names)
    party = rules.initiative_roll(party_mod, rng)
    enemies = rules.initiative_roll(0, rng)
    first = SIDE_PLAYERS if party["total"] >= enemies["total"] else SIDE_ENEMIES
    if isinstance(battle, dict):
        battle["initiative"] = {"first": first, SIDE_PLAYERS: party["total"],
                                SIDE_ENEMIES: enemies["total"]}
    return {"first": first, SIDE_PLAYERS: party, SIDE_ENEMIES: enemies}


def enemies_act_first(battle):
    """Инициатива за врагами? Небросанная инициатива значит «нет»: бой играется как раньше."""
    if not isinstance(battle, dict):
        return False
    return (battle.get("initiative") or {}).get("first") == SIDE_ENEMIES
