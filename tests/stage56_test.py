"""Этап 56: карточная композиция вынесена из state.py в dnd/character.py."""
import ast, os, subprocess, sys
ROOT = r"D:\vajno\Godot\DND"
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
from dnd import character, rules, state as S  # noqa: E402
from _sources import SRC  # noqa: E402

bad = []
def check(name, cond, extra=""):
    print(("  OK  " if cond else "  FAIL ") + name + ("   " + str(extra) if extra else ""))
    if not cond: bad.append(name)

ROSTER = ["character_creation_status", "level_for_xp", "grant_experience",
          "apply_stats", "set_stat", "sync_derived", "cast_spell",
          "spell_save_dc", "condition_line"]
top = [n.name for n in SRC.tree("dnd/character.py").body if isinstance(n, ast.FunctionDef)]
check("точный состав карточного домена", top == ROSTER, top)
check("тождество фасада", all(getattr(S, n) is getattr(character, n) for n in ROSTER))
check("функции единственны в своём домене",
      all(SRC.module_of(n) == "dnd/character.py" for n in ROSTER))
spell_homes = [path for path in SRC.files() if any(
    isinstance(n, ast.FunctionDef) and n.name == "spell_save_dc"
    for n in SRC.tree(path).body)]
check("spell_save_dc намеренно имеет карточную и арифметическую реализации",
      SRC.defs("spell_save_dc") == 2
      and spell_homes == ["dnd/character.py", "dnd/rules.py"], spell_homes)
state_defs = {n.name for n in SRC.tree("dnd/state.py").body if isinstance(n, ast.FunctionDef)}
check("state не повторяет функции", not set(ROSTER) & state_defs, sorted(set(ROSTER) & state_defs))

imports = set()
for n in ast.walk(SRC.tree("dnd/character.py")):
    if isinstance(n, ast.ImportFrom): imports.add("." * n.level + (n.module or ""))
    elif isinstance(n, ast.Import): imports.update(a.name for a in n.names)
expected = {".", "rules", ".classes", "classes", ".effects", "effects", ".vitals", "vitals",
            ".class_features", "class_features",
            ".battle.stats", "battle.stats", ".content.spells.mana", "content.spells.mana",
            ".content.spells.reading", "content.spells.reading"}
check("закрытые зависимости направлены вниз", imports == expected, sorted(imports))
check("нет зависимости вверх", not ({".state", "state", ".server", "server"} & imports))
check("apply_stats и set_stat пересчитывают производные",
      "sync_derived" in SRC.calls_in("apply_stats") and "sync_derived" in SRC.calls_in("set_stat"))
check("единый writer XP применяет уровень и производные",
      {"level_for_xp", "sync_derived", "set_hp"} <= SRC.calls_in("grant_experience"))
check("cast_spell использует проверку, бросок и эффекты",
      {"can_cast", "roll_damage", "add_condition"} <= SRC.calls_in("cast_spell"))
check("корневая сборка сейва осталась в state.py",
      all(SRC.module_of(n) == "dnd/state.py" for n in ("normalize", "new_player", "default_state")))

code = "import character,state; print(state.cast_spell is character.cast_spell)"
p = subprocess.run([sys.executable, "-X", "utf8", "-c", code], cwd=os.path.join(ROOT, "dnd"),
                   capture_output=True, text=True)
check("плоский фасад работает", p.returncode == 0 and p.stdout.strip() == "True", p.stderr[-200:])

hero = S.new_player(); hero["stat_offer"] = [18, 16, 14, 12, 10, 8]
layout = dict(zip(rules.STAT_CODES, [18, 16, 14, 12, 10, 8]))
r = S.apply_stats(hero, layout)
check("характеристики запираются и производные заполнены",
      r["ok"] and hero["stats"] == layout and hero["stat_offer"] == [] and hero["hp"] > 0, r)
check("точечная правка работает", S.set_stat(hero, "ТЕЛ", 15)["ok"] and hero["stats"]["ТЕЛ"] == 15)
mage = S.new_player(); mage["class_name"] = "волшебник"; mage["level"] = 1
mage["stats"] = {code: 12 for code in rules.STAT_CODES}; S.sync_derived(mage, refill=True)
spell = S.cast_spell(mage, "Мистический снаряд", roller=lambda sides: sides)
check("заклинание списывает манну и бросает урон",
      spell["ok"] and spell["cost"] == 2 and spell["damage"] > 0
      and mage["mana"] == mage["mana_max"] - 2, spell)
dying = S.new_player(); dying["hp"] = 0
check("строка состояния сохранена", "при смерти" in S.condition_line(dying))
check("битые аргументы безопасны", S.spell_save_dc(None) == rules.SPELL_SAVE_BASE + rules.PROFICIENCY_BONUS)

print("этап 56: провалено: %d%s" % (len(bad), "" if bad else " — все проверки прошли"))
sys.exit(1 if bad else 0)
