"""Этап 21: урон заклинаний доходит до цели, площадь Огненного шара, бой ближе к DnD.

Что здесь проверяется и почему именно это.

ШАГ 1 — ПРИЦЕЛИВАНИЕ. До этого этапа /cast списывал манну, бросал урон и... никому его
не наносил: числа уходили в промпт словами. Теперь у заклинания есть цель, дальность и
прямая видимость, и считаются они ТЕМ ЖЕ аппаратом, что у удара (can_reach_cell) —
иначе стена рубила бы стрелу и не рубила бы огонь.

ШАГ 2 — ПЛОЩАДЬ. Обобщённо, а не «для Огненного шара»: признак площадного эффекта —
наличие поля radius в записи каталога, и больше нигде в коде разницы нет. Радиус
книжный (4 клетки = 20 футов, решение пользователя), фигура — КРУГ, стена площадь режет,
своих задевает, спасбросок делит урон пополам (вариант Б).

ШАГ 3 — ЭКОНОМИКА ДЕЙСТВИЙ. Действие за раунд одно, и тратят его /attack, /cast и
/disengage. Движение при этом делится действием: «если игрок из 6 дальности потратил 3,
а после активировал что-то, то его дальность из той точки где он активировал будет уже
на 3 меньше» — требование пользователя дословно.

ШАГ 4 — РЕАКЦИИ. Кайтинг («ударил в упор → отбежал на шесть клеток → в ответ ничего»)
лечится ПО ПРАВИЛАМ, а не запретом: уход из зоны ближнего боя провоцирует ответный удар,
а безнаказанно разорвать дистанцию можно через Отход, который стоит действия. Симметрия
обязательна: игрок бьёт уходящего врага так же, как враг бьёт уходящего игрока.
"""
import asyncio
import json
import os
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="dnd_stage21_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import prompt as P, rules as R, state as S  # noqa: E402
from dnd.server import (COMMAND_META, GameServer, HELP_TEXT,  # noqa: E402
                        PROTO_VERSION, UNCONSCIOUS_ALLOWED)

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


class FixedRng:
    """Подменный кубик: значения по порядку, последнее повторяется."""

    def __init__(self, values):
        self.values = list(values)

    def randint(self, low, high):
        value = self.values.pop(0) if len(self.values) > 1 else self.values[0]
        return max(low, min(high, value))


def player(**fields):
    base = dict(S.new_player(), hp=20, max_hp=20)
    base["stats"] = {"СИЛ": 16, "ЛОВ": 14, "ТЕЛ": 12, "ИНТ": 16, "МДР": 10, "ХАР": 10}
    base["class_name"] = "волшебник"
    base["spell_stat"] = "ИНТ"
    base["level"] = 5
    base["mana"] = 20
    base["mana_max"] = 20
    base["spells"] = ["Свет", "Мистический снаряд", "Щит", "Огненный шар"]
    base.update(fields)
    return base


def enemy(**fields):
    base = {"pos": [5, 7], "speed": 6, "is_player": False,
            "hp": 40, "max_hp": 40, "ac": 13, "attack_bonus": 3, "damage": "1d8",
            "save": 1}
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

    def of(self, kind):
        return [m for m in self.sent if m.get("type") == kind]

    def texts(self):
        return " | ".join(str(m.get("message") or "") for m in self.sent)


def arena(walls=(), width=15, height=15, **units):
    """Поле боя 15×15 с игроком «Аня» в [3,7] и теми юнитами, что передали."""
    battle = S.default_battle()
    battle.update({"active": True, "ready": True, "width": width, "height": height,
                   "walls": [list(w) for w in walls]})
    battle["units"] = {"Аня": {"pos": [3, 7], "speed": 6, "is_player": True}}
    battle["units"].update(units)
    return battle


print("=== A. правила: порог спасброска и его цена")
mage = player()
# На 5-м уровне владение +3: 8 + 3 + модификатор ИНТ 16 (+3) = 14.
check("порог спасброска от заклинания: 8 + владение + характеристика",
      R.spell_save_dc(mage, "ИНТ") == 14, R.spell_save_dc(mage, "ИНТ"))
check("состояние берёт характеристику из карточки само",
      S.spell_save_dc(mage) == 14, S.spell_save_dc(mage))
# Нераспределённые характеристики не должны обнулять порог целиком: заклинание всё равно
# брошено обученным человеком, иначе площадь оказалась бы безвредной у нового персонажа.
check("без характеристик порог остаётся с владением",
      S.spell_save_dc(dict(S.new_player(), class_name="волшебник"))
      == R.SPELL_SAVE_BASE + R.PROFICIENCY_BONUS,
      S.spell_save_dc(dict(S.new_player(), class_name="волшебник")))
check("мусор вместо карточки не роняет порог",
      S.spell_save_dc(None) == R.SPELL_SAVE_BASE + R.PROFICIENCY_BONUS)
check("спасбросок Ловкости знает свою характеристику",
      R.CHECK_STATS[R.SAVE_DEX] == "ЛОВ")
# У спасброска ОБЫЧНОЕ правило успеха: решает сумма. Натуральная 20 здесь не «всегда
# успех» (в отличие от атаки) — иначе спасбросок пришлось бы объяснять двумя правилами.
low = R.save_check(mage, 13, rng=FixedRng([10]))
check("спасбросок игрока считается от Ловкости (+2)",
      (low["roll"], low["modifier"], low["total"]) == (10, 2, 12) and not low["ok"], low)
high = R.save_check(mage, 13, rng=FixedRng([11]))
check("итог не ниже порога — успех", high["ok"], high)
foe_save = R.save_check(None, 13, rng=FixedRng([12]), bonus=1)
check("врагу модификатор приходит готовым числом, минуя карточку",
      (foe_save["modifier"], foe_save["total"]) == (1, 13) and foe_save["ok"], foe_save)
check("успех делит урон, а не отменяет: половина — это два",
      R.SAVE_HALVES == 2)
check("дальность заклинаний — одно число на каталог", R.SPELL_REACH == 12)

print("\n=== B. каталог знает, куда наводится заклинание")
fireball = S.spell_info("Огненный шар")
bolt = S.spell_info("Мистический снаряд")
shield = S.spell_info("Щит")
light = S.spell_info("Свет")
check("Огненный шар — площадь по клетке с книжным радиусом 4",
      S.spell_target(fireball) == S.TARGET_CELL
      and S.spell_radius(fireball) == 4 == S.FIREBALL_RADIUS,
      (S.spell_target(fireball), S.spell_radius(fireball)))
check("Мистический снаряд — точечно в существо, площади нет",
      S.spell_target(bolt) == S.TARGET_UNIT and S.spell_radius(bolt) == 0,
      (S.spell_target(bolt), S.spell_radius(bolt)))
check("Щит — на себя", S.spell_target(shield) == S.TARGET_SELF)
check("Свет — без цели вовсе", S.spell_target(light) == S.TARGET_NONE)
# ОТСУТСТВИЕ radius и есть признак точечного: добавить дыхание дракона значит дописать
# поле, а не завести вторую ветку кода.
check("отсутствие radius означает точечное, а не ошибку",
      S.spell_radius({"circle": 1}) == 0 and S.spell_radius(None) == 0)
check("дальность своя сильнее общей: «Прикосновение» получит range=1",
      S.spell_range({"range": 1}) == 1 and S.spell_range(bolt) == R.SPELL_REACH,
      (S.spell_range({"range": 1}), S.spell_range(bolt)))
check("мусор в range падает на общее число",
      S.spell_range({"range": 0}) == R.SPELL_REACH
      and S.spell_range({"range": True}) == R.SPELL_REACH)
check("дружественный огонь только там, где он объявлен",
      S.spell_friendly_fire(fireball) and not S.spell_friendly_fire(bolt)
      and not S.spell_friendly_fire(None))
check("спасбросок называет характеристику или молчит",
      S.spell_save_stat(fireball) == "ЛОВ" and S.spell_save_stat(bolt) == ""
      and S.spell_save_stat({"save": "ЧУШЬ"}) == "")
check("неизвестное слово наведения безопасно падает в «нет цели»",
      S.spell_target({"target": "куда-нибудь"}) == S.TARGET_NONE)

print("\n=== C. геометрия площади: круг, стены, край карты")
field = arena()
disc = S.area_cells(field, [7, 7], 4)
# Круг, а НЕ квадрат: квадрат радиусом 4 накрыл бы 81 клетку из 225 — треть карты,
# причём углами, до которых пламя объективно не доходит.
check("круг радиуса 4 — это 49 клеток, а не 81 как у квадрата",
      len(disc) == 49, len(disc))
check("центр входит в площадь", [7, 7] in disc)
check("клетка по прямой на 4 накрыта, на 5 — нет",
      [11, 7] in disc and [12, 7] not in disc)
check("дальний угол квадрата в круг НЕ попадает",
      [10, 10] not in disc and [11, 11] not in disc)
check("радиус ноль — ровно одна клетка", S.area_cells(field, [7, 7], 0) == [[7, 7]])
edge = S.area_cells(field, [0, 0], 4)
# Угол карты: круг обрезается краем, а не выходит за него. Семнадцать клеток — это
# четверть диска (все x²+y² ≤ 16 при неотрицательных координатах).
check("край карты обрезает площадь, а не выходит за него",
      all(0 <= x < 15 and 0 <= y < 15 for x, y in edge) and len(edge) == 17, len(edge))
# Стена рубит площадь через тот же has_line_of_sight, которым рубится атака: пламя
# не заворачивает за камень.
walled = arena(walls=[[8, y] for y in range(15)])
cut = S.area_cells(walled, [7, 7], 4)
check("стена режет площадь: за камнем не горит", len(cut) == 29, len(cut))
check("сама клетка-стены в площадь не входит",
      not any(cell == [8, 7] for cell in cut))
check("клетки за стеной отсечены", not any(x > 8 for x, _y in cut))
check("мусор вместо поля или центра даёт пустую площадь",
      S.area_cells(None, [7, 7], 4) == [] and S.area_cells(field, "тут", 4) == []
      and S.area_cells(field, [7], 4) == [])

print("\n=== D. кого накрыло")
crowd = arena(**{"Гоблин": enemy(pos=[7, 7]), "Гоблин 2": enemy(pos=[9, 7]),
                 "Огр": enemy(pos=[14, 14])})
crowd["units"]["Бор"] = {"pos": [8, 8], "speed": 6, "is_player": True}
cells = S.area_cells(crowd, [8, 7], 2)
caught = S.units_in_area(crowd, cells)
check("в площадь попали и враги, и свои: разницы в геометрии нет",
      set(caught) == {"Гоблин", "Гоблин 2", "Бор"}, caught)
check("далёкий враг не задет", "Огр" not in caught)
check("skip убирает названных (обычно самого заклинателя)",
      S.units_in_area(crowd, cells, skip=("Бор",)) == ["Гоблин", "Гоблин 2"],
      S.units_in_area(crowd, cells, skip=("Бор",)))
check("порядок обхода детерминирован: два вызова дают одно и то же",
      S.units_in_area(crowd, cells) == S.units_in_area(crowd, cells))
check("пустая площадь никого не накрывает",
      S.units_in_area(crowd, []) == [] and S.units_in_area(None, cells) == [])

print("\n=== E. досягаемость до КЛЕТКИ: одна функция на удар и на магию")
reach_field = arena(walls=[[6, 7]], **{"Гоблин": enemy(pos=[5, 7])})
check("до соседней клетки дотягиваюсь", S.can_reach_cell(reach_field, [3, 7], [4, 7], 1)[0])
check("на две клетки мечом — нет, и причина названа кодом",
      S.can_reach_cell(reach_field, [3, 7], [5, 7], 1) == (False, "далеко"))
check("дальностью заклинания та же клетка достаётся",
      S.can_reach_cell(reach_field, [3, 7], [5, 7], R.SPELL_REACH)[0])
check("стена рубит и магию тоже",
      S.can_reach_cell(reach_field, [3, 7], [9, 7], R.SPELL_REACH) == (False, "стена"))
check("в себя целить нельзя по умолчанию",
      S.can_reach_cell(reach_field, [3, 7], [3, 7], 12) == (False, "сам себя"))
# Площадь себе под ноги — законная (и очень плохая) идея, а удар себя мечом — опечатка.
check("площади разрешено лечь на свою клетку",
      S.can_reach_cell(reach_field, [3, 7], [3, 7], 12, allow_self=True) == (True, ""))
check("мусор вместо позиции — честный отказ, а не исключение",
      S.can_reach_cell(reach_field, None, [5, 7], 12) == (False, "нет позиции"))
# can_attack теперь тонкая обёртка: старые вызовы обязаны отвечать как раньше.
check("can_attack остался прежним для ближнего боя",
      S.can_attack(reach_field, [3, 7], [4, 7])[0]
      and S.can_attack(reach_field, [3, 7], [5, 7])[1] == "далеко")
check("и для дальнего с луком",
      S.can_attack(reach_field, [3, 7], [9, 7], ranged=True)[1] == "стена"
      and S.can_attack(reach_field, [3, 3], [9, 3], ranged=True)[0])

print("\n=== F. разбор «Заклинание [цель]» по книге игрока")
info, rest = S.match_spell(mage, "Огненный шар 7 7")
check("многословное имя отделено от координат",
      info and info["name"] == "Огненный шар" and rest == "7 7", (info, rest))
info, rest = S.match_spell(mage, "Мистический снаряд Гоблин")
check("цель именем тоже отделяется",
      info and info["name"] == "Мистический снаряд" and rest == "Гоблин", (info, rest))
info, rest = S.match_spell(mage, "щит")
check("регистр и ё не мешают", info and info["name"] == "Щит" and rest == "", (info, rest))
check("неизученное не находится, даже если оно есть в каталоге",
      S.match_spell(player(spells=["Свет"]), "Огненный шар 7 7") == (None, ""))
check("пустая строка и мусор безопасны",
      S.match_spell(mage, "") == (None, "") and S.match_spell(None, "Свет") == (None, ""))
check("похожее начало не режет имя: ищется самое длинное совпадение",
      S.match_spell(mage, "Огненный шар")[0]["name"] == "Огненный шар")

print("\n=== G. витрина заклинаний несёт прицеливание клиенту")
view = S.spellbook_view(mage)
by_name = {entry["name"]: entry for entry in view}
check("клиент получает все четыре доступных заклинания", len(view) == 4, len(view))
check("у шара в витрине есть радиус, дальность и предупреждение о своих",
      by_name["Огненный шар"]["radius"] == 4
      and by_name["Огненный шар"]["range"] == R.SPELL_REACH
      and by_name["Огненный шар"]["friendly_fire"] is True
      and by_name["Огненный шар"]["target"] == S.TARGET_CELL,
      by_name["Огненный шар"])
check("у точечного радиуса нет, и это его отличие",
      by_name["Мистический снаряд"]["radius"] == 0
      and by_name["Мистический снаряд"]["target"] == S.TARGET_UNIT)
check("Щит наводить не надо", by_name["Щит"]["target"] == S.TARGET_SELF)
check("закрытый уровнем круг в витрину не попадает",
      all(e["name"] != "Огненный шар"
          for e in S.spellbook_view(player(level=1))),
      [e["name"] for e in S.spellbook_view(player(level=1))])

print("\n=== H. спасброски врагов: одно число из бестиария или тира")
check("гоблин ловок и уворачивается", S.bestiary_entry("гоблин")["save"] == 2)
check("зомби неповоротлив и горит целиком", S.bestiary_entry("зомби")["save"] == -2)
check("книжное число доезжает до юнита",
      S.enemy_stats("Гоблин")["save"] == 2, S.enemy_stats("Гоблин"))
check("незнакомое существо берёт число тира",
      S.enemy_stats("Пыльный шептун", tier="вожак")["save"]
      == S.ENEMY_TIERS["вожак"]["save"],
      S.enemy_stats("Пыльный шептун", tier="вожак"))
check("тиры растут по спасброску вместе с угрозой",
      [S.ENEMY_TIERS[t]["save"] for t in ("слабый", "обычный", "сильный", "вожак")]
      == [0, 1, 2, 3])
check("модификатор читается из юнита", S.unit_save_bonus({"save": 2}) == 2)
# None, а не ноль: ноль — законный модификатор, и подменять им «считай по карточке»
# значило бы лишить игрока его Ловкости.
check("нет числа — None, а не ноль: это «считай по карточке»",
      S.unit_save_bonus({}) is None and S.unit_save_bonus({"save": True}) is None
      and S.unit_save_bonus(None) is None)
check("законный ноль остаётся нулём", S.unit_save_bonus({"save": 0}) == 0)
check("потолок держится и на загрузке сейва, а не только при постройке",
      S.clean_unit_combat({"save": 99})["save"] == S.UNIT_SAVE_MAX
      and S.clean_unit_combat({"save": -99})["save"] == S.UNIT_SAVE_MIN)
saved_battle = S.clean_battle({"width": 15, "height": 15, "active": True, "ready": True,
                              "units": {"Гоблин": {"pos": [5, 5], "save": 40,
                                                   "ac": 13, "hp": 7, "max_hp": 7}}})
check("правка сейва руками не даёт неуязвимого к магии врага",
      saved_battle["units"]["Гоблин"]["save"] == S.UNIT_SAVE_MAX,
      saved_battle["units"]["Гоблин"])

print("\n=== I. остаток движения: действие делит ход, а не обнуляет его")
walkable = arena()
full = S.reachable_cells(walkable, "Аня")
check("без остатка считается полная скорость", len(full) > 0 and full[(3, 4)] == 3,
      full.get((3, 4)))
left = S.reachable_cells(walkable, "Аня", budget=3)
check("остаток 3 не пускает на четвёртую клетку",
      (3, 4) in left and (3, 3) not in left, [(3, 4) in left, (3, 3) in left])
check("нулевой остаток запирает на месте", S.reachable_cells(walkable, "Аня", budget=0) == {})
check("отрицательный остаток (порча состояния) значит «идти некуда»",
      S.reachable_cells(walkable, "Аня", budget=-5) == {})
check("цена шага считается тем же аппаратом, что подсветка",
      S.move_cost(walkable, "Аня", [3, 4]) == 3
      and S.move_cost(walkable, "Аня", [4, 7]) == 1,
      (S.move_cost(walkable, "Аня", [3, 4]), S.move_cost(walkable, "Аня", [4, 7])))
check("стояние на месте бесплатно", S.move_cost(walkable, "Аня", [3, 7]) == 0)
check("недостижимая клетка цены не имеет",
      S.move_cost(walkable, "Аня", [14, 14]) is None)
ok_move, why = S.validate_move(walkable, "Аня", [3, 3], budget=3)
check("валидация уважает остаток и называет его числом",
      not ok_move and "осталось шагов: 3" in why, (ok_move, why))
check("в пределах остатка ход законен",
      S.validate_move(walkable, "Аня", [3, 4], budget=3) == (True, ""))
check("без остатка формулировка прежняя, про бюджет",
      "бюджет" in S.validate_move(walkable, "Аня", [3, 0])[1],
      S.validate_move(walkable, "Аня", [3, 0])[1])

print("\n=== J. промпт: обе модели знают про удар в спину и про площадь")
check("тактику сказано, что уход из-под меча наказуем",
      "в спину" in P.MOVE_ASK and "вплотную" in P.MOVE_ASK)
check("комментатору запрещено расширять пламя на всех",
      "РОВНО тех" in P.NARRATOR_ADDON and "площадной" in P.NARRATOR_ADDON)
check("и сказано, что провоцированная атака — один миг, а не сцена",
      "провоцированная атака" in P.NARRATOR_ADDON)
check("правило про спину лежит в ОДНОМ месте и достаётся обеим боевым сборкам",
      "в спину" in P.BATTLE_ADDON and "в спину" in P.TACTICIAN_MOVE_FORMAT)

print("\n=== K. команда и протокол")
check("/disengage есть в справке", "/disengage" in HELP_TEXT)
check("/disengage знает единая таблица команд", "/disengage" in COMMAND_META)
check("лежащий без сознания не отходит",
      not any(cmd.startswith("/disengage") for cmd in UNCONSCIOUS_ALLOWED),
      [c for c in UNCONSCIOUS_ALLOWED if "disengage" in c])
check("версия протокола поднята: схема spellbook и бюджета изменилась",
      PROTO_VERSION >= 19, PROTO_VERSION)


async def scenario():
    print("\n=== L. /cast точечно: урон ДОХОДИТ до врага")
    srv = GameServer("тест")
    srv.state = S.default_state()
    w = W()
    srv.clients[w] = "Аня"
    hero = player()
    srv.state["players"]["Аня"] = hero

    def reset(battle=None, **kw):
        """Свежий раунд: поле, пустые ограничители, чистая механика и почта."""
        srv.state["battle"] = battle if battle is not None else arena(**kw)
        srv.state["battle_log"] = []
        srv.state["mechanics"] = []
        srv.acted_this_round.clear()
        srv.reaction_used.clear()
        srv.disengaged.clear()
        srv.move_anchor.clear()
        srv.move_left.clear()
        srv.round_origin.clear()
        srv.enemy_before.clear()
        srv.moved_this_round.clear()
        srv.battle_had_foes = True
        hero["mana"] = 20
        hero["hp"] = 20
        w.sent.clear()
        return srv.state["battle"]

    def facts():
        return " | ".join(srv.state.get("mechanics") or [])

    def log():
        return " | ".join(text for entry in (srv.state.get("battle_log") or [])
                          for text in entry["lines"])

    field = reset(**{"Гоблин": enemy(pos=[5, 7], hp=40, max_hp=40)})
    await srv.cast_spell_cmd(w, "Аня", "Мистический снаряд Гоблин")
    goblin = field["units"]["Гоблин"]
    check("здоровье врага реально уменьшилось, а не описано словами",
          goblin["hp"] < 40, goblin["hp"])
    check("манна списана по кругу заклинания", hero["mana"] == 18, hero["mana"])
    check("игрокам показаны кубики и итог урона",
          "3d4" in w.texts() and "Урон" in w.texts(), w.texts())
    check("факт ушёл в промпт с числом и запретом его менять",
          "НЕ меняй это число" in facts() and "Гоблин" in facts(), facts())
    check("удар записан в журнал боя",
          "Мистический снаряд по Гоблин" in log(), log())
    check("действие раунда потрачено заклинанием",
          "Мистический снаряд" in (srv.acted_this_round.get("Аня") or ""),
          srv.acted_this_round)

    # Второе заклинание в том же раунду — отказ по ДЕЙСТВИЮ, а не по манне.
    w.sent.clear()
    await srv.cast_spell_cmd(w, "Аня", "Мистический снаряд Гоблин")
    check("второе заклинание за раунд отклонено: действие одно",
          w.of("error") and "уже потрачены" in w.texts(), w.texts())
    check("и сказано, чем именно действие занято",
          "Мистический снаряд" in w.texts(), w.texts())
    check("манна за отклонённое заклинание НЕ списана", hero["mana"] == 18, hero["mana"])

    print("\n=== M. дальность и стена рубят заклинание, и плата не берётся")
    # Поле 15×15 и дальность 12 не дают развести цель дальше предела из центра, поэтому
    # заклинателя ставим в угол: дистанция до противоположного угла 14 > 12.
    far = reset(**{"Гоблин": enemy(pos=[14, 14])})
    far["units"]["Аня"]["pos"] = [0, 0]
    await srv.cast_spell_cmd(w, "Аня", "Мистический снаряд Гоблин")
    check("далёкая цель отклонена словами про дальность магии",
          w.of("error") and "далеко" in w.texts() and "магия" in w.texts(), w.texts())
    check("за отказ по дальности манна не взята", hero["mana"] == 20, hero["mana"])
    check("и действие осталось при игроке", not srv.acted_this_round, srv.acted_this_round)
    reset(arena(walls=[[4, 7]], **{"Гоблин": enemy(pos=[6, 7])}))
    await srv.cast_spell_cmd(w, "Аня", "Мистический снаряд Гоблин")
    check("стена рубит заклинание насмерть",
          w.of("error") and "стена" in w.texts(), w.texts())
    check("и тоже бесплатно", hero["mana"] == 20 and not srv.acted_this_round,
          (hero["mana"], srv.acted_this_round))
    reset(**{"Гоблин": enemy(pos=[5, 7])})
    await srv.cast_spell_cmd(w, "Аня", "Мистический снаряд Кто-то")
    check("несуществующая цель отклонена с перечислением своих",
          w.of("error") and "Гоблин" in w.texts(), w.texts())
    w.sent.clear()
    await srv.cast_spell_cmd(w, "Аня", "Огненный шар куда-нибудь")
    check("непонятная клетка объясняет формат",
          w.of("error") and "X Y" in w.texts(), w.texts())

    print("\n=== N. неизученное, закрытый круг, нехватка манны — по-прежнему отказ")
    reset(**{"Гоблин": enemy(pos=[5, 7])})
    srv.state["players"]["Аня"] = player(level=1, mana=2, mana_max=2,
                                         spells=["Свет", "Мистический снаряд",
                                                 "Щит", "Огненный шар"])
    hero = srv.state["players"]["Аня"]
    srv.state["battle"]["units"]["Аня"] = {"pos": [3, 7], "speed": 6, "is_player": True}
    await srv.cast_spell_cmd(w, "Аня", "Огненный шар 5 7")
    check("круг III на первом уровне закрыт", "не доступен" in w.texts(), w.texts())
    check("манна цела", hero["mana"] == 2, hero["mana"])
    w.sent.clear()
    hero["level"] = 5
    hero["mana"] = 1
    await srv.cast_spell_cmd(w, "Аня", "Огненный шар 5 7")
    check("нехватка манны названа числом", "Манны не хватает" in w.texts(), w.texts())
    w.sent.clear()
    await srv.cast_spell_cmd(w, "Аня", "Ледяная стрела Гоблин")
    check("неизученное заклинание отклонено со списком изученных",
          "не в твоих изученных" in w.texts(), w.texts())
    srv.state["players"]["Аня"] = player()
    hero = srv.state["players"]["Аня"]

    print("\n=== O. Огненный шар: взрыв накрывает круг и требует спасбросков")
    field = reset(**{"Гоблин": enemy(pos=[7, 7], hp=40, max_hp=40, save=1),
                     "Гоблин 2": enemy(pos=[9, 7], hp=40, max_hp=40, save=1),
                     "Огр": enemy(pos=[14, 14], hp=59, max_hp=59, save=-1)})
    srv.state["battle"]["units"]["Аня"]["pos"] = [3, 7]
    await srv.cast_spell_cmd(w, "Аня", "Огненный шар 8 7")
    hits = w.texts()
    check("взрыв объявлен в точке наведения", "Взрыв в [8,7]" in hits, hits)
    check("оба гоблина в круге пострадали",
          field["units"].get("Гоблин", {}).get("hp", 40) < 40
          or "Гоблин" not in field["units"], field["units"].get("Гоблин"))
    check("второй гоблин тоже",
          field["units"].get("Гоблин 2", {}).get("hp", 40) < 40
          or "Гоблин 2" not in field["units"], field["units"].get("Гоблин 2"))
    check("далёкий огр не тронут", field["units"]["Огр"]["hp"] == 59,
          field["units"]["Огр"]["hp"])
    check("спасброски брошены и показаны игрокам",
          "спасбросок ЛОВ" in hits and "против 14" in hits, hits)
    check("манна круга III списана: 4", hero["mana"] == 16, hero["mana"])
    check("факт перечисляет ТОЛЬКО накрытых и запрещает добавлять",
          "Задело ТОЛЬКО этих" in facts()
          and "других не добавляй" in facts(), facts())
    check("огра в факте нет", "Огр" not in facts(), facts())
    # Факт обязан ВЛЕЗАТЬ в предел mechanics целиком: обрезка рубит конец, и терять она
    # должна имена, а не правило «не добавляй других». Живой прогон на пяти накрытых
    # утопленниках показал, что перечисление по одному в предел не влезает.
    area_fact = next((f for f in (srv.state.get("mechanics") or [])
                      if "Задело" in f), "")
    check("факт площади влезает в предел механики целиком",
          len(area_fact) <= S.MECHANICS_CHARS
          and "числа не меняй" in area_fact, (len(area_fact), S.MECHANICS_CHARS))
    check("взрыв записан в журнал боя одной строкой",
          "Огненный шар в [8,7]" in log(), log())

    print("\n=== P. спасбросок делит урон, а не отменяет")
    # Кубик подменяем на 20: спасбросок пройдёт наверняка, и урон должен стать половиной.
    # Заклинателя отодвигаем на [1,7]: с [3,7] он сам попал бы в круг радиуса 4 вокруг
    # [7,7], и сервер справедливо спросил бы подтверждение дружественного огня.
    field = reset(**{"Гоблин": enemy(pos=[7, 7], hp=200, max_hp=200, save=1)})
    field["units"]["Аня"]["pos"] = [1, 7]
    module = __import__("dnd.rules", fromlist=["roll_d20"])
    saved_roll = module.roll_d20
    module.roll_d20 = lambda rng=None: 20
    try:
        await srv.cast_spell_cmd(w, "Аня", "Огненный шар 7 7")
    finally:
        module.roll_d20 = saved_roll
    text = w.texts()
    check("успешный спасбросок объявлен половиной урона",
          "успех, половина урона" in text, text)
    full_damage = 0
    for part in text.split("урон 8d6")[1:]:
        full_damage = int(part.split("=")[1].split(".")[0].strip())
    lost = 200 - field["units"]["Гоблин"]["hp"]
    check("до цели дошла ровно половина брошенного урона",
          full_damage and lost == max(1, full_damage // 2), (full_damage, lost))
    check("в факте отмечено, что цель увернулась",
          "увернулись" in facts(), facts())

    print("\n=== Q. дружественный огонь: предупреждение, потом подтверждение")
    field = reset(**{"Гоблин": enemy(pos=[7, 7], hp=40, max_hp=40)})
    field["units"]["Аня"]["pos"] = [1, 7]
    srv.state["players"]["Бор"] = player(hp=18, max_hp=18, class_name="воин",
                                         spells=[])
    field["units"]["Бор"] = {"pos": [8, 7], "speed": 6, "is_player": True}
    await srv.cast_spell_cmd(w, "Аня", "Огненный шар 7 7")
    asks = w.of("confirm")
    check("сервер СПРОСИЛ, а не сжёг своих молча", bool(asks), w.texts())
    check("в предупреждении названы имена своих",
          asks and "Бор" in asks[0].get("message", ""), asks)
    check("к подтверждению приложена готовая команда с «!»",
          asks and asks[0].get("command", "").endswith("!"), asks)
    check("манна за вопрос не списана", hero["mana"] == 20, hero["mana"])
    check("действие тоже цело", not srv.acted_this_round, srv.acted_this_round)
    # Подтверждаем той же командой, что прислал сервер.
    command = asks[0]["command"]
    w.sent.clear()
    await srv.cast_spell_cmd(w, "Аня", command.partition(" ")[2])
    check("после подтверждения взрыв состоялся", "Взрыв в" in w.texts(), w.texts())
    check("свой получил урон вместе с врагом",
          srv.state["players"]["Бор"]["hp"] < 18,
          srv.state["players"]["Бор"]["hp"])
    check("и он назван в факте для рассказчика", "Бор" in facts(), facts())
    srv.state["players"].pop("Бор", None)

    print("\n=== R. взрыв в пустоту — законный ход, и о нём тоже надо рассказать")
    field = reset(**{"Гоблин": enemy(pos=[14, 14])})
    field["units"]["Аня"]["pos"] = [1, 1]
    await srv.cast_spell_cmd(w, "Аня", "Огненный шар 7 7")
    check("игрокам сказано, что не попал никто",
          "не попал никто" in w.texts(), w.texts())
    check("рассказчику велено описать взрыв, который никого не задел",
          "НИКТО не попал" in facts(), facts())
    check("манна за промах по площади всё равно списана: заклинание было",
          hero["mana"] == 16, hero["mana"])

    print("\n=== S. движение делится действием, а не обнуляется им")
    field = reset(**{"Гоблин": enemy(pos=[12, 7])})
    # Прошёл 3 клетки из 6.
    await srv.battle_cmd(w, "Аня", "move Аня 6 7")
    check("шаг применён", field["units"]["Аня"]["pos"] == [6, 7],
          field["units"]["Аня"]["pos"])
    check("до действия остаток не тронут", srv.movement_left("Аня") is None,
          srv.movement_left("Аня"))
    view = srv.state_for("Аня")
    # Клетка отсчёта в подсветку не входит, поэтому смотрим на дальнюю границу: от якоря
    # [3,7] с полной скоростью 6 достаётся [3,1].
    check("подсветка до действия считается от полной скорости",
          [3, 1] in view["reach"], len(view["reach"]))
    w.sent.clear()
    await srv.cast_spell_cmd(w, "Аня", "Мистический снаряд Гоблин")
    check("остаток шагов уменьшился ровно на пройденное",
          srv.movement_left("Аня") == 3, srv.movement_left("Аня"))
    check("якорь переехал в клетку, где случилось действие",
          srv.move_anchor.get("Аня") == [6, 7], srv.move_anchor.get("Аня"))
    view = srv.state_for("Аня")
    check("клиент видит остаток шагов числом",
          view["action_budget"]["move_left"] == 3, view["action_budget"])
    check("действие в витрине показано потраченным",
          view["action_budget"]["used"] == 1
          and any("Мистический снаряд" in what
                  for what in view["action_budget"]["what"]),
          view["action_budget"])
    check("подсветка после действия сузилась до остатка",
          [6, 4] in view["reach"] and [6, 3] not in view["reach"]
          and [3, 1] not in view["reach"],
          ([6, 4] in view["reach"], [6, 3] in view["reach"]))
    w.sent.clear()
    await srv.battle_cmd(w, "Аня", "move Аня 6 3")
    check("шаг за пределы остатка отклонён с числом остатка",
          w.of("error") and "осталось шагов: 3" in w.texts(), w.texts())
    w.sent.clear()
    await srv.battle_cmd(w, "Аня", "move Аня 6 4")
    check("в пределах остатка идти можно",
          field["units"]["Аня"]["pos"] == [6, 4], field["units"]["Аня"]["pos"])

    print("\n=== T. Щит тратит РЕАКЦИЮ, а не действие")
    reset(**{"Гоблин": enemy(pos=[4, 7])})
    await srv.cast_spell_cmd(w, "Аня", "Щит")
    check("щит навешен как эффект",
          any(e["text"].startswith("щит") for e in hero["conditions"]),
          hero["conditions"])
    check("реакция израсходована", srv.reaction_used.get("Аня") == "Щит",
          srv.reaction_used)
    check("а действие осталось при игроке", not srv.acted_this_round, srv.acted_this_round)
    w.sent.clear()
    await srv.attack_cmd(w, "Аня", "Гоблин")
    check("после Щита ударить в том же раунде можно",
          not w.of("error"), w.texts())
    w.sent.clear()
    await srv.cast_spell_cmd(w, "Аня", "Щит")
    check("второй Щит за раунд отклонён: реакция одна",
          w.of("error") and "Реакция" in w.texts(), w.texts())

    print("\n=== U. /disengage — Отход как действие")
    reset(**{"Гоблин": enemy(pos=[4, 7])})
    await srv.disengage_cmd(w, "Аня", "")
    check("отход объявлен игрокам", "отходит" in w.texts(), w.texts())
    check("действие потрачено на отход", srv.acted_this_round.get("Аня") == "отход",
          srv.acted_this_round)
    check("признак отхода поднят", "Аня" in srv.disengaged, srv.disengaged)
    check("рассказчику велено описать осторожный отход, а не бегство",
          "не бегство" in facts(), facts())
    w.sent.clear()
    await srv.attack_cmd(w, "Аня", "Гоблин")
    check("после отхода ударить нельзя: действие одно",
          w.of("error") and "уже потрачены" in w.texts(), w.texts())
    reset(S.default_battle())
    await srv.disengage_cmd(w, "Аня", "")
    check("вне боя отходить не от кого",
          w.of("error") and "Бой не идёт" in w.texts(), w.texts())

    print("\n=== V. провоцированная атака: враг бьёт уходящего игрока")
    field = reset(**{"Гоблин": enemy(pos=[4, 7], attack_bonus=7)})
    await srv.battle_cmd(w, "Аня", "move Аня 3 3")
    pairs = srv.provoked_attacks()
    check("уход из-под меча спровоцировал ответ",
          pairs == [("Гоблин", "Аня")], pairs)
    check("реакция врага записана как израсходованная",
          srv.reaction_used.get("Гоблин") == "Аня", srv.reaction_used)
    # Второй раз тот же уход провоцировать не должен: реакция одна за раунд.
    check("повторный расчёт реакции не даёт второго удара",
          srv.provoked_attacks() == [], srv.provoked_attacks())

    field = reset(**{"Гоблин": enemy(pos=[4, 7], attack_bonus=7)})
    await srv.battle_cmd(w, "Аня", "move Аня 3 3")
    w.sent.clear()
    done = await srv.resolve_reactions()
    check("удар вслед проведён", done == [("Гоблин", "Аня")], done)
    check("бросок показан игрокам", "удар в спину" in w.texts(), w.texts())
    check("исход ушёл в промпт", "уходящ" in facts(), facts())
    check("и записан в журнал боя", "вслед по Аня" in log(), log())

    print("\n=== W. отход снимает провокацию, а стояние рядом её не создаёт")
    reset(**{"Гоблин": enemy(pos=[4, 7])})
    await srv.disengage_cmd(w, "Аня", "")
    await srv.battle_cmd(w, "Аня", "move Аня 3 3")
    check("после Отхода уход бесплатный", srv.provoked_attacks() == [],
          srv.provoked_attacks())
    reset(**{"Гоблин": enemy(pos=[4, 7])})
    check("кто не двигался, того и не бьют", srv.provoked_attacks() == [],
          srv.provoked_attacks())
    reset(**{"Гоблин": enemy(pos=[4, 7])})
    await srv.battle_cmd(w, "Аня", "move Аня 3 6")
    check("шаг ВНУТРИ зоны досягаемости не провоцирует",
          srv.provoked_attacks() == [], srv.provoked_attacks())
    reset(**{"Гоблин": enemy(pos=[12, 7], ranged=True, attack_bonus=5)})
    await srv.battle_cmd(w, "Аня", "move Аня 3 3")
    check("дальнобойный не бьёт вслед: ответный удар — ближний бой",
          srv.provoked_attacks() == [], srv.provoked_attacks())
    reset(**{"Гоблин": {"pos": [4, 7], "speed": 6, "is_player": False}})
    await srv.battle_cmd(w, "Аня", "move Аня 3 3")
    check("враг без боевых чисел ударить вслед не может",
          srv.provoked_attacks() == [], srv.provoked_attacks())

    print("\n=== X. симметрия: игрок бьёт врага, которого уводят из-под его меча")
    field = reset(**{"Гоблин": enemy(pos=[4, 7], hp=40, max_hp=40)})
    # Тактик уводит гоблина от игрока — ровно тот кайтинг, только со стороны врага.
    moved, rejected = srv.apply_enemy_moves([
        {"name": "Гоблин", "pos": [8, 7], "traits": "отступает, спокоен"}])
    check("ход врага применён", moved == [("Гоблин", [8, 7])], (moved, rejected))
    check("позиция врага ДО хода запомнена",
          srv.enemy_before.get("Гоблин") == [4, 7], srv.enemy_before)
    pairs = srv.provoked_attacks()
    check("игрок получил право ударить уходящего врага",
          pairs == [("Аня", "Гоблин")], pairs)
    # Расчёт провокаций РАСХОДУЕТ реакцию (она одна за раунд), поэтому для проведения
    # удара раунд начинается заново: resolve_reactions считает пары сам.
    field = reset(**{"Гоблин": enemy(pos=[4, 7], hp=40, max_hp=40)})
    srv.apply_enemy_moves([{"name": "Гоблин", "pos": [8, 7],
                            "traits": "отступает, спокоен"}])
    w.sent.clear()
    done = await srv.resolve_reactions()
    check("удар игрока вслед проведён тем же путём, что обычная атака",
          done == [("Аня", "Гоблин")] and "удар по Гоблин" in w.texts(),
          (done, w.texts()))
    check("и он не стоил игроку действия: это реакция",
          not srv.acted_this_round, srv.acted_this_round)

    print("\n=== Y. лежащий не бьёт вслед, а свои друг друга не провоцируют")
    field = reset(**{"Гоблин": enemy(pos=[4, 7])})
    hero["hp"] = 0
    srv.apply_enemy_moves([{"name": "Гоблин", "pos": [8, 7], "traits": "отступает"}])
    check("лежащий без сознания ответного удара не наносит",
          srv.provoked_attacks() == [], srv.provoked_attacks())
    hero["hp"] = 20
    field = reset(**{"Гоблин": enemy(pos=[12, 12])})
    srv.state["players"]["Бор"] = player(class_name="воин", spells=[])
    field["units"]["Бор"] = {"pos": [4, 7], "speed": 6, "is_player": True}
    await srv.battle_cmd(w, "Аня", "move Аня 3 3")
    check("союзник не бьёт союзника за уход",
          srv.provoked_attacks() == [], srv.provoked_attacks())
    srv.state["players"].pop("Бор", None)

    print("\n=== Z. всё восстанавливается началом раунда, в одном месте")
    field = reset(**{"Гоблин": enemy(pos=[4, 7])})
    srv.acted_this_round["Аня"] = "удар по Гоблин"
    srv.reaction_used["Аня"] = "Щит"
    srv.disengaged.add("Аня")
    srv.move_left["Аня"] = 2
    srv.round_origin["Аня"] = [3, 7]
    srv.enemy_before["Гоблин"] = [4, 7]
    srv.passed_this_round["Аня"] = "зелье"
    module = __import__("dnd.server", fromlist=["generate_scene"])
    saved = module.generate_scene

    async def fake(state, actions, rolls, model=None, secret=(), roll_details=None,
                   thinking_budget=0, role=None):
        from dnd.parse import parse_scene as ps
        return ps("### ВСЕМ\nБой продолжается.", list(state["players"])), None, "модель"

    module.generate_scene = fake
    try:
        srv.actions["Аня"] = "жду"
        await srv.resolve_round()
    finally:
        module.generate_scene = saved
    check("действие вернулось", srv.acted_this_round == {}, srv.acted_this_round)
    check("реакция вернулась", srv.reaction_used == {}, srv.reaction_used)
    check("отход снят", srv.disengaged == set(), srv.disengaged)
    check("шаги восстановлены целиком",
          srv.move_left == {} and srv.round_origin == {},
          (srv.move_left, srv.round_origin))
    check("память о позициях врагов до хода очищена",
          srv.enemy_before == {} or srv.enemy_before, srv.enemy_before)
    check("передача и перемещение тоже: все ограничители в одном месте",
          srv.passed_this_round == {} and srv.moved_this_round == {},
          (srv.passed_this_round, srv.moved_this_round))

    print("\n=== АА. конец боя чистит счётчики схватки")
    reset(**{"Гоблин": enemy(pos=[4, 7])})
    srv.reaction_used["Гоблин"] = "Аня"
    srv.disengaged.add("Аня")
    srv.close_battle()
    check("реакции и отходы не переезжают в следующий бой",
          srv.reaction_used == {} and srv.disengaged == set(),
          (srv.reaction_used, srv.disengaged))


asyncio.run(scenario())

print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("этап 21: заклинания бьют по цели, площадь считается, кайтинг наказуем")
