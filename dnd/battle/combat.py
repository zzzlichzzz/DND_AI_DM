"""Применение боя к карте: урон врагу, разложенные атаки и площадь эффектов.

Дом — ВЕРХНИЙ слой пакета dnd/battle (как motion): знает каталог и снаряжение
(gear, content, text), правила (rules), характеристики героя (vitals) и младшие
модули боя (field, geometry, stats, calcs, motion). Здесь собирается ВИТРИНА
атаки для клиента и ЕДИНСТВЕННЫЙ путь урона по врагу на карте.

Граница: карточная композиция (cast_spell, sync_derived) живёт в character.py,
здоровье героя (apply_hp) — в vitals.py, а чистка сейва (clean_battle, normalize)
остаётся в state.py. Построение готовой сцены находится в scene.py.
Здесь — бой с существами на карте: нанести удар, показать, чем бьёт, и посчитать
шквал.

Зависимости вниз: field (размер поля), geometry (стены, круг), stats (формула
урона, профиль, чистка боевых полей), calcs (бонус попадания), motion (дальность).
Слой — верхний: читает снаряжение и каталог так же, как и движение.
"""

try:
    from .. import rules
except ImportError:
    # Плоская ветка для сборки без пакета dnd (этап 35, этап 47).
    import rules

try:
    from ..rules import BATTLE_FIXED_SIZE
except ImportError:
    from rules import BATTLE_FIXED_SIZE

try:
    from ..vitals import clean_stats
except ImportError:
    from vitals import clean_stats

try:
    from ..content.items import (
        AMMO_USES_MAX, SLOT_ARMOR, SLOT_WEAPON, HEAVY_ARMOR_SPEED_PENALTY,
    )
except ImportError:
    from content.items import (
        AMMO_USES_MAX, SLOT_ARMOR, SLOT_WEAPON, HEAVY_ARMOR_SPEED_PENALTY,
    )

try:
    from ..gear import clean_inventory, worn_info
except ImportError:
    from gear import clean_inventory, worn_info

try:
    from ..text import item_key
except ImportError:
    from text import item_key

from .field import BATTLE_DEFAULT_SPEED
from .geometry import has_line_of_sight
from .stats import (
    PLAYER_WEAPON_DAMAGE, clean_unit_combat,
    unit_damage_formula, unit_loot_source, unit_nature,
)
try:
    from ..classes import class_profile
except ImportError:
    from classes import class_profile
from .calcs import attack_hit_bonus
from .motion import attack_reach

def weapon_ammo(player):
    """Какой боеприпас нужен надетому оружию и сколько его есть.

    Возвращает {"needs": название|"", "have": сколько зарядов в сумке}. needs пустое —
    оружию боеприпас не нужен (меч, праща без записи), и стрелять можно всегда.

    Отдельная функция, а не проверка на месте выстрела, потому что спрашивают об этом
    двое: /attack (можно ли стрелять) и клиент (показать игроку, что стрелять нечем).
    Два разных ответа на один вопрос — это как раз тот сорт расхождения, из-за которого
    игрок видит «5 стрел» и получает отказ.
    """
    weapon = worn_info(player, SLOT_WEAPON)
    needs = str((weapon or {}).get("ammo") or "").strip()
    if not needs:
        return {"needs": "", "have": 0}
    for item in clean_inventory((player or {}).get("inventory")):
        if item_key(item["name"]) == item_key(needs):
            uses = item["uses"]
            return {"needs": needs,
                    "have": uses if isinstance(uses, int) else AMMO_USES_MAX}
    return {"needs": needs, "have": 0}


def player_speed(player):
    """Скорость игрока в клетках с учётом доспеха не по силам.

    В 5e тяжёлый доспех с требованием Силы выше вашей отнимает 10 футов — две клетки
    (HEAVY_ARMOR_SPEED_PENALTY). Считается ЗДЕСЬ, а не в поле юнита, по той же причине,
    по которой КД считается на чтении: доспех снимают и надевают, и число, записанное
    в юнит при постройке поля, отставало бы от карточки на весь бой.

    Минимум — одна клетка: обездвиженность из-за доспеха правилами не предусмотрена,
    а ноль означал бы, что игрок вообще не может отойти от врага.
    """
    speed = BATTLE_DEFAULT_SPEED
    armor = worn_info(player, SLOT_ARMOR)
    need = (armor or {}).get("strength")
    if isinstance(need, int) and not isinstance(need, bool):
        stats = clean_stats(player.get("stats")) if isinstance(player, dict) else {}
        strength = stats.get("СИЛ")
        # Нераспределённые характеристики штрафа НЕ дают: «силы неизвестны» это не
        # «силы нет». Ложный штраф хуже отсутствующего — то же правило, что у бонусов.
        if isinstance(strength, int) and not isinstance(strength, bool) \
                and strength < need:
            speed -= HEAVY_ARMOR_SPEED_PENALTY
    return max(1, speed)


def area_cells(battle, center, radius):
    """Клетки площади: КРУГ радиуса вокруг центра, обрезанный стенами и картой.

    Возвращает список [x, y] в порядке обхода (по строкам), центр ВКЛЮЧЁН.

    Круг по евклидову расстоянию, а НЕ квадрат по cell_distance, и это важное отличие
    от дальности. Дальность считается «шахматным королём» (диагональ = один шаг), потому
    что она про досягаемость на сетке; площадь взрыва — про физику, и клетка «через две
    диагонали» дальше от вспышки, чем клетка «через две по прямой». Квадрат при радиусе 4
    накрыл бы 81 клетку из 225, то есть треть карты, причём углами, до которых пламя
    объективно не доходит; круг даёт 49 — ровно тот книжный Огненный шар, который
    страшно бросать себе под ноги, но который не сжигает всю пещеру.

    Стена площадь РЕЖЕТ (has_line_of_sight от центра): пламя не заворачивает за камень.
    Проверка идёт от ЦЕНТРА взрыва, а не от заклинателя, потому что взрывается снаряд
    в точке, а не рука в тылу; линия «заклинатель → центр» проверяется отдельно, там,
    где решается право применить.

    Сама клетка-стена в площадь не входит: гореть камню нечем, а рисовать красным
    непроходимое значило бы обещать игроку, что там кто-то может стоять.
    """
    if not isinstance(battle, dict):
        return []
    if not (isinstance(center, (list, tuple)) and len(center) >= 2):
        return []
    radius = max(0, int(radius or 0))
    cx, cy = int(center[0]), int(center[1])
    width = int(battle.get("width") or BATTLE_FIXED_SIZE)
    height = int(battle.get("height") or BATTLE_FIXED_SIZE)
    walls = {(w[0], w[1]) for w in battle.get("walls") or []}
    limit = radius * radius
    cells = []
    for y in range(cy - radius, cy + radius + 1):
        for x in range(cx - radius, cx + radius + 1):
            if not (0 <= x < width and 0 <= y < height):
                continue
            if (x - cx) ** 2 + (y - cy) ** 2 > limit:
                continue
            if (x, y) in walls:
                continue
            if not has_line_of_sight(battle, [cx, cy], [x, y]):
                continue
            cells.append([x, y])
    return cells


def units_in_area(battle, cells, skip=()):
    """Имена юнитов, стоящих в этих клетках. Порядок — как в units, детерминированно.

    skip — кого не считать (обычно сам заклинатель: своим же шаром в упор он себя
    не поджигает, потому что стоит вне пятна… а если стоит внутри — поджигает, и
    решает это вызывающий, а не эта функция).

    Отдельно от area_cells, потому что клетки нужны и БЕЗ юнитов: клиент подсвечивает
    площадь при наведении, когда никто в неё ещё не попал.
    """
    if not isinstance(battle, dict):
        return []
    spots = {(c[0], c[1]) for c in cells or []
             if isinstance(c, (list, tuple)) and len(c) >= 2}
    skip = {str(name) for name in (skip or ())}
    hit = []
    for name, unit in (battle.get("units") or {}).items():
        if name in skip or not isinstance(unit, dict):
            continue
        pos = unit.get("pos") or []
        if len(pos) >= 2 and (pos[0], pos[1]) in spots:
            hit.append(name)
    return hit


def attacks_view(player):
    """Разложенные атаки игрока для клиента (поле протокола, этап 29).

    Заявка пользователя: «нужно добавить механику что после одевания определённого
    оружия оно давало тебе атаки которые подходят этому оружию… а так же если у игрока
    нет оружия то у него есть кулаки, это тоже можно считать скиллом атаки».

    В 5e отдельных «умений атаки» нет: есть одно действие Атака, а оружие задаёт кубик
    урона, характеристику, досягаемость и боеприпас. Механика этого у нас была готова
    целиком (unit_damage_formula читает слот, versatile даёт вторую формулу, пустые руки
    дают PLAYER_WEAPON_DAMAGE) — не хватало ВИТРИНЫ: игрок не видел, чем бьёт, и не мог
    ударить рукой, держа лук без стрел.

    Собирает сервер по той же причине, что spellbook и reach: каталог оружия, правило
    хвата, бонус попадания и досягаемость знает только он (клиент не импортирует dnd).

    Записей ровно столько, сколько у персонажа НАСТОЯЩИХ вариантов удара: надетое
    оружие (если оно есть) и кулак. Хват отдельной записью НЕ выносится намеренно:
    двуручная формула действует, пока в другой руке нет щита, то есть выбор уже сделан
    слотом щита, и вторая кнопка либо повторяла бы первую, либо потребовала бы флажок,
    который выгодно всегда держать в одном положении. Вместо кнопки — строка grip,
    объясняющая, откуда взялась формула.

    Каждая запись самодостаточна для квадрата и тултипа:
    {name, kind, damage, damage_kind, hit, reach, ranged, target, command, nameless,
     ready, note, grip, description}. target/command/nameless — для того же аппарата
    прицеливания, которым наводятся заклинания: клиент кликает по квадрату, затем по
    врагу. nameless означает «в команде название не нужно, весь аргумент — цель».
    """
    if not isinstance(player, dict):
        return []
    view = []
    weapon = worn_info(player, SLOT_WEAPON)
    if weapon is not None:
        ranged = bool(weapon.get("ranged"))
        ammo = weapon_ammo(player)
        # Формула та же, которую применит бросок: спрашиваем единственный путь, а не
        # собираем её здесь заново из полей записи.
        formula = unit_damage_formula(player)
        versatile = str(weapon.get("versatile") or "").strip()
        one_handed = str(weapon.get("damage") or "").strip()
        grip = ""
        if versatile and one_handed:
            grip = (f"двумя руками {versatile}, со щитом {one_handed}"
                    if formula == versatile
                    else f"щит занимает руку; без щита {versatile}")
        elif weapon.get("two_handed"):
            grip = "двуручное: щит с ним не взять"
        view.append({
            "name": weapon["name"],
            "kind": "оружие",
            "damage": formula,
            "damage_kind": str(weapon.get("damage_kind") or ""),
            "hit": attack_hit_bonus(player, ranged),
            "reach": attack_reach(player, ranged),
            "ranged": ranged,
            "target": "существо",
            "command": "/attack",
            "nameless": True,
            # Готовность — только про боеприпас: остальное (осталось ли действие,
            # достаёт ли до цели) решает сервер в момент удара, и угадывать это в
            # витрине значило бы показать серый квадрат там, где удар законен.
            "ready": not (ammo["needs"] and not ammo["have"]),
            "note": (f"нечем стрелять: нужны {ammo['needs']}"
                     if ammo["needs"] and not ammo["have"]
                     else (f"боеприпас: {ammo['needs']}, осталось {ammo['have']}"
                           if ammo["needs"] else "")),
            "grip": grip,
            "description": str(weapon.get("description") or ""),
        })
    view.append({
        "name": UNARMED_NAME,
        "kind": "кулак",
        "damage": PLAYER_WEAPON_DAMAGE,
        "damage_kind": UNARMED_DAMAGE_KIND,
        "hit": attack_hit_bonus(player, False, True),
        "reach": rules.MELEE_REACH,
        "ranged": False,
        "target": "существо",
        "command": "/punch",
        "nameless": True,
        # Кулак доступен ВСЕГДА, в том числе с мечом в руках: в 5e безоружный удар
        # можно нанести вместо атаки оружием, и отнимать этот выбор у вооружённого
        # незачем. Он же единственный удар лучника, у которого кончились стрелы.
        "ready": True,
        "note": "",
        "grip": "",
        "description": "Пустые руки: всегда при тебе, бьют на одну клетку.",
    })
    return view


def action_budget(player):
    """Сколько действий и дополнительных действий у персонажа за раунд.

    Пока это только ВИТРИНА: заявка по-прежнему одна на раунд, экономика действий
    не разведена (скилл ещё не стал самостоятельной заявкой). Функция здесь, а не в
    клиенте, потому что число зависит от класса и уровня — правила знает сервер.

    База 5e: одно действие и одно дополнительное. Прибавка берётся из профиля
    класса (extra_actions) — шов под прокачку воина, у которого действий станет
    больше одного. Возвращает {"actions": N, "bonus": M}.
    """
    if not isinstance(player, dict):
        return {"actions": 1, "bonus": 1}
    profile = class_profile(player.get("class_name"))
    extra = int(profile.get("extra_actions") or 0)
    return {"actions": max(1, 1 + extra), "bonus": 1}


# Как зовётся удар пустыми руками и чем он бьёт (этап 29). Название лежит здесь, а не
# в клиенте и не в сервере, потому что спрашивают его трое: витрина атак (подпись
# квадрата), журнал боя (строка «удар кулаком») и справка. Три написания одного слова
# разошлись бы при первой же правке.
UNARMED_NAME = "кулак"


UNARMED_DAMAGE_KIND = "дробящий"


LOOT_MAX_FALLEN = 40


def apply_unit_hp(battle, name, delta):
    """ЕДИНСТВЕННЫЙ путь изменения здоровья врага на карте. Разложенный результат.

    У врагов нет карточки, спасбросков и состояния «при смерти»: ноль здоровья — это
    смерть сразу, и фигурка снимается с поля тем же вызовом. Так и должно быть — три
    раунда агонии существуют ради того, чтобы отряд успел спасти товарища, а спасать
    гоблина никто не станет.

    Снятие с поля живёт здесь, а не в сервере, ровно по той же причине, по которой
    apply_hp держит машину состояний: иначе «убит» и «исчез с карты» разъехались бы,
    и мёртвый враг остался бы стоять препятствием.

    Здесь же павший ЗАПИСЫВАЕТСЯ в battle["fallen"] (этап 23): добыча считается в конце
    боя, а к тому моменту юнита в units уже нет — его снял этот самый вызов. Список
    ведётся ЗДЕСЬ, а не на четырёх местах, откуда врагу наносят урон (удар, площадь,
    склянка, реакция), потому что пятое такое место однажды появилось бы без записи,
    и добыча с убитого им врага молча пропала бы.
    """
    units = (battle or {}).get("units") if isinstance(battle, dict) else None
    unit = units.get(name) if isinstance(units, dict) else None
    if not isinstance(unit, dict):
        return {"ok": False, "reason": "no_unit"}
    if unit.get("is_player"):
        # Игрок на карте — это карточка; ЕГО здоровье меняет только apply_hp.
        return {"ok": False, "reason": "is_player"}
    if not isinstance(unit.get("hp"), int) or isinstance(unit.get("hp"), bool):
        return {"ok": False, "reason": "no_hp"}
    if isinstance(delta, bool) or not isinstance(delta, int) or not delta:
        return {"ok": False, "reason": "no_change"}
    was = int(unit["hp"])
    top = int(unit.get("max_hp") or was or 1)
    now = max(0, min(top, was + delta))
    combat = clean_unit_combat({**unit, "hp": now, "max_hp": top})
    unit.update(combat)
    result = {"ok": True, "name": name, "delta": delta, "was": was, "hp": now,
              "max_hp": top, "dead": now <= 0}
    if now <= 0:
        # Имя и ИСТОЧНИК чисел: по источнику loot_pool узнаёт пул незнакомого существа.
        # Записывается до pop, потому что после него спрашивать уже некого.
        #
        # Роль и природа — тем же заходом и по той же причине (этап 25, шаг 2): с тела
        # падает то, что на нём было надето, а узнать это можно только пока юнит есть.
        fallen = battle.setdefault("fallen", [])
        if isinstance(fallen, list) and len(fallen) < LOOT_MAX_FALLEN:
            fallen.append({"name": name, "source": unit_loot_source(unit),
                            "max_hp": top,
                            "ranged": bool(unit.get("ranged")),
                            "nature": unit_nature(unit, name)})
        units.pop(name, None)
    return result
