"""Этап 57: механические факты и журнал боя вынесены в dnd/battle_log.py."""
import ast, os, subprocess, sys
ROOT = r"D:\vajno\Godot\DND"
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
from dnd import battle_log, state as S  # noqa: E402
from _sources import SRC  # noqa: E402

bad = []
def check(name, cond, extra=""):
    print(("  OK  " if cond else "  FAIL ") + name + ("   " + str(extra) if extra else ""))
    if not cond: bad.append(name)

CONSTANTS = ["MECHANICS_LIMIT", "MECHANICS_CHARS", "BATTLE_LOG_ROUNDS",
             "BATTLE_LOG_LINES", "BATTLE_LOG_CHARS"]
FUNCTIONS = ["clean_mechanics", "clean_battle_log", "log_battle_line"]
tree = SRC.tree("dnd/battle_log.py")
top = [n.name for n in tree.body if isinstance(n, ast.FunctionDef)]
assigned = [n.targets[0].id for n in tree.body if isinstance(n, ast.Assign)
            and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name)]
check("точный состав", assigned + top == CONSTANTS + FUNCTIONS, assigned + top)
check("тождество фасада", all(getattr(S, n) is getattr(battle_log, n)
                               for n in CONSTANTS + FUNCTIONS))
check("функции единственны", all(SRC.module_of(n) == "dnd/battle_log.py" for n in FUNCTIONS))
state_defs = {n.name for n in SRC.tree("dnd/state.py").body if isinstance(n, ast.FunctionDef)}
check("state не повторяет журнал", not set(FUNCTIONS) & state_defs)
imports = [n for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))]
check("нет проектных зависимостей", not imports, imports)
check("пополнение проходит через чистку", "clean_battle_log" in SRC.calls_in("log_battle_line"))
check("normalize чистит обе ленты",
      {"clean_mechanics", "clean_battle_log"} <= SRC.calls_in("normalize"))
check("корневая схема осталась в state", SRC.module_of("normalize") == "dnd/state.py")

code = "import battle_log,state; print(state.log_battle_line is battle_log.log_battle_line)"
p = subprocess.run([sys.executable, "-X", "utf8", "-c", code], cwd=os.path.join(ROOT, "dnd"),
                   capture_output=True, text=True)
check("плоский фасад работает", p.returncode == 0 and p.stdout.strip() == "True", p.stderr[-200:])
facts = [" факт  с пробелами "] + [str(i) for i in range(S.MECHANICS_LIMIT + 2)]
clean = S.clean_mechanics(facts)
check("факты чистятся и вытесняют старое",
      len(clean) == S.MECHANICS_LIMIT and clean[-1] == str(S.MECHANICS_LIMIT + 1), clean)
rounds = [{"round": i, "lines": [" строка  %d " % i]}
          for i in range(1, S.BATTLE_LOG_ROUNDS + 3)]
clean = S.clean_battle_log(rounds)
check("журнал хранит свежие раунды",
      len(clean) == S.BATTLE_LOG_ROUNDS and clean[0]["round"] == 3, clean)
state = {}; S.log_battle_line(state, 4, "Аня: перешёл [1,1] → [2,1].")
S.log_battle_line(state, 4, "Аня: перешёл [1,1] → [3,1].", replace_prefix="Аня: перешёл ")
check("замена движения сохраняет итоговую строку",
      state["battle_log"] == [{"round": 4, "lines": ["Аня: перешёл [1,1] → [3,1]."]}], state)
check("битые аргументы безопасны", S.clean_mechanics(None) == []
      and S.clean_battle_log(None) == [] and S.log_battle_line(None, 1, "текст") is None)

print("этап 57: провалено: %d%s" % (len(bad), "" if bad else " — все проверки прошли"))
sys.exit(1 if bad else 0)
