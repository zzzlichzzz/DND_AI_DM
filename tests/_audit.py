"""Разовый аудит на мёртвый код и дубли. Не входит в run_all — служебный.

Ищет то, что легко разъезжается при быстрых правках: дублированные ветки диспетчера,
повторные импорты одного имени, функции, которые больше никто не вызывает.
"""
import io
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

server = io.open(os.path.join(ROOT, "dnd", "server.py"), encoding="utf-8").read()
state = io.open(os.path.join(ROOT, "dnd", "state.py"), encoding="utf-8").read()
client = io.open(os.path.join(ROOT, "ui", "client.py"), encoding="utf-8").read()

print("=== дублированные ветки диспетчера")
for command in ("/think", "/battle", "/cast", "/enemy", "/xp", "/difficulty"):
    branches = len(re.findall(r'partition\(" "\)\[0\] == "' + re.escape(command) + '"', server))
    flag = "ДУБЛЬ" if branches > 1 else "ок"
    print(f"  {command:12} ветвей: {branches}  {flag}")

print("\n=== повторные импорты одного имени в server.py")
head = server[:server.index("LISTEN_HOST")]
for name in ("apply_move", "default_battle", "reachable_cells", "validate_move",
             "effective_max_hp", "armor_class", "apply_map_block",
             "BATTLE_DEFAULT_SPEED", "mana_max_for_level"):
    hits = len(re.findall(r"\b" + name + r"\b", head))
    # Два блока импорта (try/except) — норма ровно 2.
    flag = "ок" if hits <= 2 else f"ЛИШНИЕ ({hits})"
    print(f"  {name:22} {hits}  {flag}")

print("\n=== возможный мёртвый код в state.py")
for fn in ("_chebyshev", "move_cost", "bfs_path", "roll_damage", "reachable_cells",
           "apply_map_block", "sync_derived"):
    uses = len(re.findall(r"\b" + fn + r"\(", state)) - 1
    in_server = len(re.findall(r"\b" + fn + r"\(", server))
    in_tests = 0
    tests_dir = os.path.join(ROOT, "tests")
    for entry in os.listdir(tests_dir):
        if entry.endswith(".py"):
            body = io.open(os.path.join(tests_dir, entry), encoding="utf-8").read()
            in_tests += len(re.findall(r"\b" + fn + r"\(", body))
    total = uses + in_server + in_tests
    flag = "МЁРТВЫЙ" if total == 0 else "ок"
    print(f"  {fn:18} state:{uses} server:{in_server} tests:{in_tests}  {flag}")

print("\n=== клиент не импортирует dnd")
bad = re.findall(r"^\s*(?:import|from)\s+(?:dnd|\.\.dnd)\b", client, re.M)
print("  нарушений:", len(bad), bad or "ок")
