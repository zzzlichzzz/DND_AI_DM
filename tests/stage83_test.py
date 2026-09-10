# -*- coding: utf-8 -*-
"""Этап 83: классы и механические навыки имеют отдельного владельца."""
import asyncio
import ast
import json
import os
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
TMP = tempfile.mkdtemp(prefix="dnd_stage83_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import classes as C, rules as R, state as S  # noqa: E402
from dnd.server import GameServer  # noqa: E402
from _sources import SRC  # noqa: E402

bad = []


def check(name, cond, extra=""):
    print(("  OK  " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))
    if not cond:
        bad.append(name)


print("\n=== A. закрытый справочник классов и навыков")
check("распознаются только два поддержанных класса",
      C.class_name("Рыцарь") == "воин" and C.class_name("Колдун тьмы") == "волшебник"
      and C.class_name("плут") == "")
check("воин и волшебник выбирают по два навыка",
      C.class_skill_choice("воин")["choose"] == 2
      and C.class_skill_choice("волшебник")["choose"] == 2)
check("списки навыков соответствуют классу 5e",
      {"athletics", "perception", "survival"} <= set(C.class_skill_ids("воин"))
      and {"arcana", "investigation", "religion"} <= set(C.class_skill_ids("волшебник")))
check("бонус мастерства выводится из уровня",
      [R.proficiency_bonus(level) for level in (1, 2, 4, 5, 9, 13, 17, 20)]
      == [2, 2, 2, 3, 4, 5, 6, 6])

print("\n=== B. выбор при создании является механическим")
hero = S.new_player()
chosen = C.set_player_class(hero, "воин")
check("класс канонизирован и создаёт обязательный выбор",
      chosen["ok"] and hero["class_name"] == "воин"
      and hero["pending_choices"][:1] == [C.CHOICE_CLASS_SKILLS], hero)
bad_choice = C.apply_choice(hero, C.CHOICE_CLASS_SKILLS, ["arcana", "athletics"])
check("чужой и неполный набор отклоняется без мутации",
      not bad_choice["ok"] and hero["skill_proficiencies"] == [], bad_choice)
good = C.apply_choice(hero, C.CHOICE_CLASS_SKILLS, ["athletics", "perception"])
check("два законных навыка сохраняются и закрывают выбор навыков",
      good["ok"] and hero["skill_proficiencies"] == ["athletics", "perception"]
      and C.CHOICE_CLASS_SKILLS not in hero["pending_choices"], hero)
check("Атлетика даёт СИЛ и мастерство, Магия — только ИНТ",
      R.skill_bonus(dict(hero, stats={"СИЛ": 14, "ИНТ": 14}), "athletics") == 4
      and R.skill_bonus(dict(hero, stats={"СИЛ": 14, "ИНТ": 14}), "arcana") == 2)
roll = R.action_roll(dict(hero, stats={"СИЛ": 14}), "лезу по отвесной стене",
                     rng=type("Dice", (), {"randint": lambda self, a, b: 10})())
check("свободное действие распознаёт выбранный навык",
      roll["skill"] == "athletics" and roll["mod"] == 4 and roll["total"] == 14, roll)

print("\n=== C. миграция и приватная проекция выбора")
old = {"players": {"Маг": {"class_name": "волшебник", "hp": 5, "max_hp": 10}}}
S.normalize(old)
mage = old["players"]["Маг"]
check("старый сейв получает пустые владения и ожидающий выбор",
      mage["skill_proficiencies"] == []
      and mage["pending_choices"] == [C.CHOICE_CLASS_SKILLS], mage)
prompt = C.choice_prompt(mage)
check("проекция содержит стабильные id, подписи и число выбора",
      prompt["id"] == C.CHOICE_CLASS_SKILLS and prompt["choose"] == 2
      and all({"id", "label", "stat", "description"} <= set(option)
              for option in prompt["options"])
      and all(option["description"].strip() for option in prompt["options"]), prompt)
check("фасад state тождествен владельцу",
      S.apply_choice is C.apply_choice and S.choice_prompt is C.choice_prompt)


class Writer:
    def __init__(self):
        self.sent = []

    def write(self, data):
        self.sent.append(json.loads(data.decode("utf-8")))

    async def drain(self):
        pass


async def server_scenario():
    print("\n=== D. сервер валидирует выбор и рассылает state")
    srv = GameServer("тест")
    srv.state = S.default_state()
    srv.state["players"]["Аня"] = S.new_player()
    writer = Writer()
    srv.clients[writer] = "Аня"
    await srv.edit_sheet(writer, "Аня", "/class воин")
    view = srv.state_for("Аня")
    check("адресат получает choice_prompt", view["choice_prompt"]["id"] == C.CHOICE_CLASS_SKILLS)
    await srv.choose_character(writer, "Аня", "class_skills athletics perception")
    card = srv.state["players"]["Аня"]
    check("команда вызывает доменный writer", card["skill_proficiencies"] == ["athletics", "perception"])
    check("после навыков сервер предлагает следующий классовый выбор",
          srv.state_for("Аня")["choice_prompt"].get("id") == C.CHOICE_FIGHTING_STYLE)
    check("клиент получил подтверждение и новое state",
          any(m.get("type") == "system" and "Атлетика" in m.get("message", "") for m in writer.sent)
          and any(m.get("type") == "state" for m in writer.sent), writer.sent[-4:])


asyncio.run(server_scenario())

print("\n=== E. архитектурные границы")
imports = set()
for node in ast.walk(SRC.tree("dnd/classes.py")):
    if isinstance(node, ast.ImportFrom):
        imports.add("." * node.level + (node.module or ""))
    elif isinstance(node, ast.Import):
        imports.update(alias.name for alias in node.names)
check("владелец классов не импортирует state/server/UI/LLM",
      not any(part in dep for dep in imports for part in ("state", "server", "ui", "prompt", "backend")), imports)
check("структурированные навыки пишет только владелец и normalize-композиция",
      SRC.writers_of("skill_proficiencies") == {"apply_choice", "normalize", "set_player_class", "sync_pending_choices"},
      SRC.writers_of("skill_proficiencies"))
check("ожидающие выборы пишет только владелец выбора",
      SRC.writers_of("pending_choices") == {"sync_pending_choices"},
      SRC.writers_of("pending_choices"))

print("этап 83: провалено: %d%s" % (len(bad), "" if bad else " — все проверки прошли"))
sys.exit(1 if bad else 0)
