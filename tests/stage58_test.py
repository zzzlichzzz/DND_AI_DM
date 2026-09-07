"""Этап 58: шкала событий и миграция digest вынесены в dnd/events.py."""
import ast, os, subprocess, sys
ROOT = r"D:\vajno\Godot\DND"
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
from dnd import events, state as S, text  # noqa: E402
from _sources import SRC  # noqa: E402

bad = []
def check(name, cond, extra=""):
    print(("  OK  " if cond else "  FAIL ") + name + ("   " + str(extra) if extra else ""))
    if not cond: bad.append(name)

CONSTANTS = ["EVENTS_LIMIT", "EVENT_CHARS", "EVENT_ASK_CHARS"]
FUNCTIONS = ["clean_events", "trim_events", "_migrate_digest"]
tree = SRC.tree("dnd/events.py")
top = [n.name for n in tree.body if isinstance(n, ast.FunctionDef)]
assigned = [n.targets[0].id for n in tree.body if isinstance(n, ast.Assign)
            and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name)]
check("точный состав", assigned + top == CONSTANTS + FUNCTIONS, assigned + top)
check("тождество фасада", all(getattr(S, n) is getattr(events, n)
                               for n in CONSTANTS + FUNCTIONS))
check("функции единственны", all(SRC.module_of(n) == "dnd/events.py" for n in FUNCTIONS))
state_defs = {n.name for n in SRC.tree("dnd/state.py").body if isinstance(n, ast.FunctionDef)}
check("state не повторяет шкалу", not set(FUNCTIONS) & state_defs)
imports = set()
for n in ast.walk(tree):
    if isinstance(n, ast.ImportFrom): imports.add("." * n.level + (n.module or ""))
    elif isinstance(n, ast.Import): imports.update(a.name for a in n.names)
check("закрытая зависимость только на слой слова", imports == {".text", "text"}, imports)
check("нет зависимости вверх", not ({".state", "state", ".server", "server"} & imports))
check("используются единые помощники слова",
      events.EVENT_TITLE_CHARS is text.EVENT_TITLE_CHARS and events._round_number is text._round_number)
check("trim_events проходит через clean_events", "clean_events" in SRC.calls_in("trim_events"))
normalize_calls = SRC.calls_in("normalize")
check("normalize сохраняет миграцию и чистку", {"_migrate_digest", "clean_events"} <= normalize_calls)
check("корневая схема осталась в state", SRC.module_of("normalize") == "dnd/state.py")

code = "import events,state; print(state.clean_events is events.clean_events)"
p = subprocess.run([sys.executable, "-X", "utf8", "-c", code], cwd=os.path.join(ROOT, "dnd"),
                   capture_output=True, text=True)
check("плоский фасад работает", p.returncode == 0 and p.stdout.strip() == "True", p.stderr[-200:])
raw = [{"title": " Старая  арка ", "outcome": " итог\nарки ", "from": "1", "to": 2}]
clean = S.clean_events(raw)
check("событие чистится по прежней схеме",
      clean == [{"title": "Старая арка", "outcome": "итог арки", "from": 0, "to": 2}], clean)
wide = [{"title": str(i), "outcome": "x" * 400, "from": i, "to": i} for i in range(5)]
kept, dropped = S.trim_events(wide, 900)
check("бюджет вытесняет старое", dropped == 3 and [x["title"] for x in kept] == ["3", "4"], kept)
migrated = S.normalize({"digest": "старый итог", "events": [
    {"title": "новое", "outcome": "событие", "from": 1, "to": 2}]})
check("digest мигрирует перед существующей шкалой",
      [x["title"] for x in migrated["events"]] == ["Ранее", "новое"]
      and "digest" not in migrated, migrated["events"])
check("миграция идемпотентна", S.normalize(migrated)["events"] == migrated["events"])
check("битые аргументы безопасны", S.clean_events(None) == [] and S.trim_events([], 0) == ([], 0))

print("этап 58: провалено: %d%s" % (len(bad), "" if bad else " — все проверки прошли"))
sys.exit(1 if bad else 0)
