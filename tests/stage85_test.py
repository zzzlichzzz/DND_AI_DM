# -*- coding: utf-8 -*-
"""Этап 85: создание встроено в клиент, а развитие волшебника даёт понятный выбор."""
import os
import sys

ROOT = r"D:\vajno\Godot\DND"
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]

from dnd import classes as C, rules as R, state as S  # noqa: E402
from dnd.server import GameServer  # noqa: E402

bad = []


def check(name, condition, extra=""):
    print(("  OK  " if condition else "  FAIL ") + name
          + ("  " + str(extra) if extra else ""))
    if not condition:
        bad.append(name)


print("=== A. основная характеристика выводится из класса")
fighter = S.new_player()
C.set_player_class(fighter, "воин")
check("воин получает Силу без ручного выбора",
      fighter["main_stats"] == ["СИЛ"], fighter["main_stats"])
wizard = S.new_player()
C.set_player_class(wizard, "волшебник")
check("волшебник получает Интеллект без ручного выбора",
      wizard["main_stats"] == ["ИНТ"], wizard["main_stats"])
old = {"players": {"Маг": {"class_name": "волшебник", "main_stats": ["ХАР"],
                              "hp": 10, "max_hp": 10}}}
S.normalize(old)
check("старый ручной выбор исправляется миграцией",
      old["players"]["Маг"]["main_stats"] == ["ИНТ"], old["players"]["Маг"])


print("\n=== B. сервер явно сообщает, закончено ли создание")
blank = S.character_creation_status(S.new_player())
check("новая карточка требует класс и характеристики",
      not blank["complete"] and {"class", "stats"} <= set(blank["missing"]),
      blank)
fighter["skill_proficiencies"] = ["athletics", "perception"]
fighter["fighting_style"] = C.STYLE_DEFENSE
fighter["stats"] = {code: 12 for code in R.STAT_CODES}
C.sync_pending_choices(fighter)
complete = S.character_creation_status(fighter)
check("воин завершён только после стиля, навыков и шести характеристик",
      complete == {"complete": True, "missing": [], "primary_stat": "СИЛ"}, complete)
srv = GameServer("тест")
srv.state = S.default_state()
srv.state["players"]["Воин"] = fighter
check("статус создания едет в персональном state",
      srv.state_for("Воин")["character_creation"]["complete"] is True,
      srv.state_for("Воин").get("character_creation"))


print("\n=== C. второй уровень волшебника предлагает школу и два заклинания")
wizard.update({"level": 2, "skill_proficiencies": ["arcana", "history"],
               "stats": {code: 12 for code in R.STAT_CODES}})
C.sync_pending_choices(wizard)
check("сначала предлагается школа, затем изучение заклинаний",
      wizard["pending_choices"] == [C.CHOICE_ARCANE_TRADITION,
                                     C.CHOICE_WIZARD_LEVEL_2_SPELLS],
      wizard["pending_choices"])
school_prompt = C.choice_prompt(wizard)
check("школа подробно объясняет Магический оберег",
      school_prompt["id"] == C.CHOICE_ARCANE_TRADITION
      and "оберег" in school_prompt["options"][0]["description"].lower()
      and "урон" in school_prompt["options"][0]["description"].lower(), school_prompt)
school = C.apply_choice(wizard, C.CHOICE_ARCANE_TRADITION,
                        [C.TRADITION_ABJURATION])
spell_prompt = C.choice_prompt(wizard)
check("после школы предлагаются два заклинания с описаниями",
      school["ok"] and spell_prompt["id"] == C.CHOICE_WIZARD_LEVEL_2_SPELLS
      and spell_prompt["choose"] == 2 and len(spell_prompt["options"]) >= 3
      and all(option.get("description") for option in spell_prompt["options"]), spell_prompt)
ids = [option["id"] for option in spell_prompt["options"][:2]]
before = list(wizard["spells"])
wrong = C.apply_choice(wizard, C.CHOICE_WIZARD_LEVEL_2_SPELLS, [ids[0]])
check("неполный выбор не меняет книгу", not wrong["ok"] and wizard["spells"] == before, wrong)
learned = C.apply_choice(wizard, C.CHOICE_WIZARD_LEVEL_2_SPELLS, ids)
check("два законных заклинания добавляются один раз и закрывают выбор",
      learned["ok"] and all(name in wizard["spells"] for name in learned["labels"])
      and C.CHOICE_WIZARD_LEVEL_2_SPELLS not in wizard["pending_choices"], wizard)


print("этап 85: провалено: %d%s" % (len(bad), "" if bad else " — все проверки прошли"))
sys.exit(1 if bad else 0)
