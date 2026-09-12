# -*- coding: utf-8 -*-
"""Этап 84: особенности классов 1-2 уровней и отдых имеют доменных владельцев."""
import asyncio
import ast
import os
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
TMP = tempfile.mkdtemp(prefix="dnd_stage84_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import class_features as F, classes as C, rest as Rest, state as S  # noqa: E402
from dnd.server import GameServer  # noqa: E402
from _sources import SRC  # noqa: E402

bad = []


def check(name, cond, extra=""):
    print(("  OK  " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))
    if not cond:
        bad.append(name)


class FixedRng:
    def __init__(self, *values):
        self.values = list(values)

    def randint(self, low, high):
        value = self.values.pop(0)
        assert low <= value <= high
        return value


def fighter(level=1, **extra):
    card = S.new_player()
    card.update({"class_name": "воин", "level": level, "hp": 4, "max_hp": 10,
                 "stats": {"СИЛ": 16, "ЛОВ": 14, "ТЕЛ": 14,
                           "ИНТ": 10, "МДР": 10, "ХАР": 10},
                 "skill_proficiencies": ["athletics", "perception"]})
    card.update(extra)
    C.sync_pending_choices(card)
    F.sync_class_features(card)
    return card


def wizard(level=2, **extra):
    card = S.new_player()
    card.update({"class_name": "волшебник", "level": level, "hp": 8, "max_hp": 8,
                 "mana": 0, "mana_max": 5,
                 "stats": {"СИЛ": 8, "ЛОВ": 14, "ТЕЛ": 12,
                           "ИНТ": 16, "МДР": 12, "ХАР": 10},
                 "skill_proficiencies": ["arcana", "investigation"]})
    card.update(extra)
    C.sync_pending_choices(card)
    F.sync_class_features(card)
    return card


print("\n=== A. выборы и ресурсы классов")
warrior = fighter()
check("воин первого уровня выбирает боевой стиль",
      C.CHOICE_FIGHTING_STYLE in warrior["pending_choices"], warrior)
style = C.apply_choice(warrior, C.CHOICE_FIGHTING_STYLE, [F.STYLE_ARCHERY])
check("стиль хранится стабильным id", style["ok"] and warrior["fighting_style"] == F.STYLE_ARCHERY)
check("у воина первого уровня есть Второе дыхание, но нет Рывка",
      warrior["class_resources"] == {F.SECOND_WIND: 1, F.HIT_DICE: 1},
      warrior["class_resources"])
mage = wizard(spells=["Щит"])
check("волшебник второго уровня выбирает традицию",
      C.CHOICE_ARCANE_TRADITION in mage["pending_choices"], mage)
tradition = C.apply_choice(mage, C.CHOICE_ARCANE_TRADITION, [F.TRADITION_ABJURATION])
F.sync_class_features(mage)
check("Ограждение сохраняется и открывает ресурсы школы",
      tradition["ok"] and mage["arcane_tradition"] == F.TRADITION_ABJURATION
      and mage["class_resources"][F.ARCANE_RECOVERY] == 1,
      mage)

print("\n=== B. особенности воина имеют реальные последствия")
archer = dict(warrior)
check("Стрельба даёт +2 к попаданию только дальним оружием",
      F.fighting_style_hit_bonus(archer, ranged=True, unarmed=False) == 2
      and F.fighting_style_hit_bonus(archer, ranged=False, unarmed=False) == 0)
defender = fighter(fighting_style=F.STYLE_DEFENSE,
                   inventory=[{"name": "кольчуга", "uses": None}],
                   equipped={"доспех": "кольчуга"})
check("Защита даёт +1 КД только в доспехе",
      S.armor_class(defender) == 17 and F.fighting_style_ac_bonus(defender, True) == 1)
duelist = fighter(fighting_style=F.STYLE_DUELING,
                  inventory=[{"name": "длинный меч", "uses": None},
                             {"name": "щит", "uses": None}],
                  equipped={"оружие": "длинный меч", "щит": "щит"})
check("Дуэлянт добавляет +2 к одноручному урону",
      F.fighting_style_damage_bonus(duelist, ranged=False, unarmed=False,
                                    weapon=S.worn_info(duelist, S.SLOT_WEAPON)) == 2)
wind = F.use_second_wind(defender, rng=FixedRng(6))
check("Второе дыхание лечит 1d10+уровень и тратит заряд",
      wind["ok"] and wind["rolled"] == 7 and defender["hp"] == 11
      and defender["class_resources"][F.SECOND_WIND] == 0, (wind, defender))
level_two = fighter(level=2, class_resources={F.SECOND_WIND: 0, F.HIT_DICE: 2})
F.sync_class_features(level_two)
surge = F.use_action_surge(level_two)
check("Рывок открывается на втором уровне и расходуется",
      surge["ok"] and level_two["class_resources"][F.ACTION_SURGE] == 0, level_two)

print("\n=== C. отдых и магические ресурсы")
resting = fighter(level=2, hp=3, max_hp=12,
                  class_resources={F.SECOND_WIND: 0, F.ACTION_SURGE: 0, F.HIT_DICE: 2})
short = Rest.short_rest(resting, hit_dice=1, rng=FixedRng(5))
check("короткий отдых тратит кость хитов, лечит и восстанавливает особенности",
      short["ok"] and resting["hp"] == 10
      and resting["class_resources"][F.HIT_DICE] == 1
      and resting["class_resources"][F.SECOND_WIND] == 1
      and resting["class_resources"][F.ACTION_SURGE] == 1, (short, resting))
for make_card in (fighter, wizard):
    for label, hp, max_hp, constitution, rolls, expected in (
        ("negative roll", 1, 10, 6, (1,), 0),
        ("zero roll", 1, 10, 6, (2,), 0),
        ("mixed rolls", 1, 10, 6, (1, 5), 3),
        ("near HP cap", 7, 10, 6, (5,), 1),
        ("full HP", 8, 10, 6, (5,), 0),
        ("roll above max HP", 1, 3, 14, (5,), 4),
    ):
        card = make_card(level=len(rolls), hp=hp, max_hp=max_hp)
        card["stats"]["ТЕЛ"] = constitution
        result = Rest.short_rest(card, hit_dice=len(rolls), rng=FixedRng(*rolls))
        check(f"short rest {make_card.__name__}: {label}",
              result["ok"] and result["healed"] == expected
              and card["hp"] == hp + expected and S.state_of(card) == S.ALIVE
              and result["hit_dice_spent"] == len(rolls)
              and card["class_resources"][F.HIT_DICE] == 0, (result, card))
    exhausted = Rest.short_rest(card, hit_dice=1, rng=FixedRng())
    check(f"short rest {make_card.__name__}: exhausted hit dice",
          exhausted["ok"] and exhausted["hit_dice_spent"] == 0
          and exhausted["healed"] == 0 and card["hp"] == hp + expected, exhausted)
mage["mana"] = 0
recovery = Rest.short_rest(mage, arcane_recovery=True)
check("Тайное восстановление возвращает манну один раз до долгого отдыха",
      recovery["ok"] and recovery["mana_gained"] == 1
      and mage["class_resources"][F.ARCANE_RECOVERY] == 0
      and Rest.short_rest(mage, arcane_recovery=True)["mana_gained"] == 0, mage)
long = Rest.long_rest(mage)
check("долгий отдых возвращает здоровье, манну, кости и Тайное восстановление",
      long["ok"] and mage["hp"] == S.effective_max_hp(mage)
      and mage["mana"] == mage["mana_max"]
      and mage["class_resources"][F.ARCANE_RECOVERY] == 1, (long, mage))
check("манна больше не восстанавливается каждым раундом",
      S.MANA_REGEN_PER_ROUND == 0 and S.mana_max_for_level(2) == 3)

print("\n=== D. Школа Ограждения и Магический оберег")
mage["mana"] = mage["mana_max"]
cast = S.cast_spell(mage, "Щит", round_number=1)
ward = F.apply_abjuration_spell(mage, cast.get("circle"), cast.get("school"))
check("Щит размечен школой и создаёт оберег 2*уровень+ИНТ",
      cast.get("school") == F.TRADITION_ABJURATION and ward["created"]
      and mage["class_resources"][F.ARCANE_WARD_HP] == 7, (cast, ward, mage))
absorbed = F.absorb_damage(mage, 5)
check("оберег принимает урон раньше здоровья",
      absorbed == {"incoming": 5, "absorbed": 5, "remaining": 0, "ward": 2}, absorbed)
second = F.absorb_damage(mage, 6)
check("остаток после оберега доходит до HP",
      second == {"incoming": 6, "absorbed": 2, "remaining": 4, "ward": 0}, second)

print("\n=== E. миграция сохраняет израсходованные ресурсы")
old = {"players": {"Воин": {"class_name": "воин", "level": 2,
                                "hp": 10, "max_hp": 10,
                                "skill_proficiencies": ["athletics", "perception"],
                                "fighting_style": F.STYLE_DEFENSE,
                                "class_resources": {F.SECOND_WIND: 0,
                                                    F.ACTION_SURGE: 0,
                                                    F.HIT_DICE: 0}}}}
S.normalize(old)
saved = old["players"]["Воин"]
check("явные нули не превращаются в бесплатные заряды при загрузке",
      saved["class_resources"][F.SECOND_WIND] == 0
      and saved["class_resources"][F.ACTION_SURGE] == 0
      and saved["class_resources"][F.HIT_DICE] == 0, saved)
check("фасад сохраняет identity новых доменов",
      S.use_second_wind is F.use_second_wind and S.short_rest is Rest.short_rest)


async def server_scenario():
    print("\n=== F. серверная экономика даёт Рывку ровно второе действие")
    srv = GameServer("тест")
    srv.state = S.default_state()
    card = fighter(level=2, fighting_style=F.STYLE_DEFENSE)
    card["class_resources"][F.ACTION_SURGE] = 1
    srv.state["players"]["Аня"] = card
    srv.spend_action("Аня", "первое действие")
    check("без Рывка второе действие недоступно", not srv.can_spend_action("Аня"))
    result = srv.activate_action_surge("Аня")
    check("после Рывка второе действие доступно", result["ok"] and srv.can_spend_action("Аня"))
    srv.spend_action("Аня", "второе действие")
    check("третье действие запрещено", not srv.can_spend_action("Аня")
          and srv.action_used_count("Аня") == 2)
    check("проекция показывает два действия и расход bonus action",
          srv.state_for("Аня")["action_budget"]["actions"] == 2
          and srv.state_for("Аня")["action_budget"]["used"] == 2)


asyncio.run(server_scenario())

print("\n=== G. архитектурные границы")
for path in ("dnd/class_features.py", "dnd/rest.py"):
    imports = set()
    for node in ast.walk(SRC.tree(path)):
        if isinstance(node, ast.ImportFrom):
            imports.add("." * node.level + (node.module or ""))
        elif isinstance(node, ast.Import):
            imports.update(alias.name for alias in node.names)
    check(path + " не импортирует state/server/UI/LLM",
          not any(part in dep for dep in imports
                  for part in ("state", "server", "ui", "prompt", "backend")), imports)
check("ресурсы класса пишут только их владельцы и normalize",
      SRC.writers_of("class_resources")
      == {"clear_class_features", "reconcile_class_features",
          "set_player_class", "sync_class_features"},
      SRC.writers_of("class_resources"))

print("этап 84: провалено: %d%s" % (len(bad), "" if bad else " — все проверки прошли"))
sys.exit(1 if bad else 0)
