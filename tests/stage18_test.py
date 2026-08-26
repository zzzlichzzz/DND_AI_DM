"""Этап 18: тактическая карта 2D — сетка, валидация, поиск пути, автозапуск.

Карта автоматически активируется когда тип сцены = «бой». Сервер валидирует ходы:
не сквозь стену, в пределах скорости, не на занятую клетку. BFS-поиск пути для
проверки достижимости. Клиент рисует Canvas с плавной интерполяцией.
"""
import asyncio
import json
import os
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="dnd_stage18_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import prompt as P, state as S  # noqa: E402
from dnd.server import GameServer  # noqa: E402

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


def player(**fields):
    return dict(S.new_player(), **fields)


class W:
    def __init__(self):
        self.sent = []

    def write(self, data):
        self.sent.append(json.loads(data.decode()))

    async def drain(self):
        pass

    def of(self, kind):
        return [m for m in self.sent if m.get("type") == kind]


print("\n=== A. схема карты и чистка")
empty = S.default_battle()
check("пустая карта неактивна", empty["active"] is False and empty["units"] == {})
check("мусор даёт дефолт", S.clean_battle("строка")["width"] == 20)
check("стены вне сетки выбрасываются",
      [w for w in S.clean_battle({"walls": [[5, 5], [-1, 3], [25, 25], [10, 10]]})["walls"]]
      == [[5, 5], [10, 10]])

b = {"active": True, "width": 20, "height": 20,
     "walls": [[10, 10]], "terrain": {"болото": [[18, 20]]},
     "units": {"Lich": {"pos": [3, 10], "speed": 6, "is_player": True}}}
cleaned = S.clean_battle(b)
check("юниты сохранены", set(cleaned["units"]) == {"Lich"}, cleaned["units"])

print("\n=== B. validate_move: стены, границы, занятость, скорость")
check("свободная клетка разрешена", S.validate_move(cleaned, "Lich", [4, 11])[0])
check("стена запрещена", not S.validate_move(cleaned, "Lich", [10, 10])[0])
check("за границей запрещено", not S.validate_move(cleaned, "Lich", [-1, 5])[0])
check("дальше скорости запрещено",
      not S.validate_move(cleaned, "Lich", [15, 15])[0])

print("\n=== C. BFS-поиск пути вокруг стены")
path = S.bfs_path(cleaned, [3, 10], [13, 12], "Lich")
check("путь существует вокруг стены", path is not None and len(path) > 3,
      f"длина={len(path) if path else 0}")
check("путь начинается со старта", path[0] == [3, 10] if path else False)
check("путь заканчивается целью", path[-1] == [13, 12] if path else False)

print("\n=== D. автозапуск боя по типу события")


async def scenario():
    srv = GameServer("тест")
    srv.state = S.default_state()
    w = W()
    srv.clients[w] = "Аня"
    srv.state["players"]["Аня"] = player()
    srv.actions["Аня"] = "атакую"

    module = __import__("dnd.server", fromlist=["generate_scene"])
    saved = module.generate_scene

    async def fake(state, actions, rolls, model=None, secret=(), roll_details=None, thinking_budget=0):
        return PA_parse_scene(
            "### ВСЕМ\nОгр преграждает путь!\n### ТИП: бой",
            list(state["players"])), None, "модель"

    import dnd.parse as PA_mod
    PA_parse_scene = PA_mod.parse_scene
    saved_parse = None

    # Подменяем generate_scene чтобы вернуть ТИП: бой
    async def fake_with_type(state, actions, rolls, model=None, secret=(), roll_details=None, thinking_budget=0):
        from dnd.parse import parse_scene as ps
        return ps("### ВСЕМ\nОгр преграждает путь!\n### ТИП: бой",
                  list(state["players"])), None, "модель"

    module.generate_scene = fake_with_type
    try:
        await srv.resolve_round()
    finally:
        module.generate_scene = saved

    check("тип боя активировал карту автоматически",
          srv.state.get("battle", {}).get("active") is True,
          srv.state.get("battle"))
    check("карта в состоянии имеет юнитов",
          len(srv.state.get("battle", {}).get("units", {})) > 0,
          srv.state.get("battle", {}).get("units"))

    print("\n=== E. /battle move по проводу")
    w2 = W()
    srv.clients[w2] = w2  # фиктивный
    srv.actions.clear()

    from dnd.parse import parse_scene as _ps

    async def quiet(state, actions, rolls, model=None, secret=(), roll_details=None, thinking_budget=0):
        return _ps("### ВСЕМ\nТишина.", list(state["players"])), None, "модель"

    module.generate_scene = quiet
    await srv.handle(w, "Аня", {"command": "/battle move Аня 3 3"})
    check("/battle move переместил юнита",
          srv.state["battle"]["units"].get("Аня", {}).get("pos") == [3, 3],
          srv.state["battle"]["units"].get("Аня"))

    await srv.handle(w, "Аня", {"command": "/battle end"})
    check("/battle end выключил карту", not srv.state["battle"]["active"])

    print("\n=== F. промпт содержит карту в бою")
    state_battle = dict(S.default_state())
    state_battle["scene_type"] = "бой"
    state_battle["battle"] = {
        "active": True, "width": 20, "height": 20,
        "walls": [[10, 10]], "terrain": {},
        "units": {"Lich": {"pos": [3, 10], "speed": 6}},
    }
    built, _o = P.build(state_battle, {}, {})
    check("карта в промпте боя", "Тактическая карта" in built)
    built_calm, _o2 = P.build(dict(S.default_state()), {}, {})
    check("карты нет вне боя", "Тактическая карта" not in built_calm)


asyncio.run(scenario())

print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("этап 18: тактическая карта работает")
