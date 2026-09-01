"""Этап 14: типы событий — промпт подстраивается под происходящее.

Модель помечает ответ маркером ### ТИП:, сервер приводит слово к канону (синонимы,
опечатки), хранит в состоянии и на следующем раунде подставляет: свой формат (в торговле
БЕЗ блоков ХП и ПРЕДМЕТЫ), надстройку-инструкцию, бейдж в клиенте. В торговле блоки
ХП/ПРЕДМЕТЫ не применяются вовсе — сделки существуют только в командах.

Проверяется вся цепочка: разбор маркера, коррекция мусора, сборка промпта по типу,
применение и подавление на сервере, /тип как аварийный люк, бейдж клиента.
"""
import asyncio
import json
import os
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="dnd_stage14_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import parse as PA, prompt as P, state as S  # noqa: E402
from dnd.server import CLIENT_FIELDS, GameServer  # noqa: E402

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

    def texts(self):
        return " | ".join(str(m.get("message") or "") for m in self.sent)


print("\n=== A. парсер: маркер ТИП")
r = PA.parse_scene("### ВСЕМ\nсцена\n### ТИП: бой", ["Аня"])
check("тип разобран", r["scene_type"] == "бой", r)
check("и он не съел соседний текст", r["public"] == "сцена")
r = PA.parse_scene("### ТИП: торговля\n### ТОЛЬКО: Аня\nшёпот", ["Аня"])
check("порядок маркеров не важен",
      r["scene_type"] == "торговля" and r["private"] == {"Аня": "шёпот"}, r)
r = PA.parse_scene("### ВСЕМ\nсцена", ["Аня"])
check("без маркера — None (не «покой»: это решает состояние)", r["scene_type"] is None)
r = PA.parse_scene("### ВСЕМ\nсцена\n### ТИП: бой\n### ТИП: торговля", ["Аня"])
check("несколько маркеров — побеждает последний", r["scene_type"] == "торговля")
r = PA.parse_scene("### ТИПОЛОГИЯ сцены важна\nтекст", ["Аня"])
check("слово с продолжением НЕ маркер", "ТИПОЛОГИЯ" in r["public"], r["public"])

print("\n=== B. коррекция мусора: синонимы, префикс, опечатки")
cases = [
    ("бой", "бой"), ("битва", "бой"), ("Сражение", "бой"), ("нападение", "бой"),
    ("магазин", "торговля"), ("Купец", "торговля"), ("лавка", "торговля"),
    ("покой", "покой"), ("отдых", "покой"), ("Трактир", "покой"),
]
for raw, expected in cases:
    got = S.correct_scene_type(raw)
    check(f"{raw!r} -> {expected}", got == expected, got)
check("уникальный префикс от трёх букв", S.correct_scene_type("торго") == "торговля")
check("опечатка с первой буквой ловится", S.correct_scene_type("боь") == "бой")
check("мусор — None, а не догадка", S.correct_scene_type("чушь собачья") is None)
check("пустое — None", S.correct_scene_type("") is None and S.correct_scene_type(None) is None)

print("\n=== C. нормализация состояния")
box = {"players": {}, "scene_type": "сражение"}
S.normalize(box)
check("синоним признан при загрузке", box["scene_type"] == "бой", box["scene_type"])
box = {"players": {}, "scene_type": 42}
S.normalize(box)
check("мусор при загрузке откатывает к покою", box["scene_type"] == "покой")

print("\n=== D. промпт меняется по типу")
base_state = {"players": {"Аня": player()}, "story": "сцена", "history": [],
              "premise": "", "events": [], "knowledge": [], "private": {},
              "mechanics": [], "round": 3}
default = P.build(dict(base_state, scene_type="покой"), {}, {})[0]
# У боя две фазы: без готовой карты промпт просит её построить, с готовой — ведёт бой.
battle_setup = P.build(dict(base_state, scene_type="бой"), {}, {})[0]
ready_battle = {"active": True, "ready": True, "width": 20, "height": 20,
                "walls": [], "terrain": {}, "units": {}}
battle = P.build(dict(base_state, scene_type="бой", battle=ready_battle), {}, {})[0]
trade = P.build(dict(base_state, scene_type="торговля"), {}, {})[0]
check("покой: полный формат, без надстроек",
      P.FORMAT in default and "БОЙ." not in default and "ТОРГОВЛЯ" not in default)
check("бой: полный формат плюс надстройка",
      P.FORMAT in battle and "Текущая сцена — БОЙ." in battle)
check("первый раунд боя просит построить карту",
      "НАЧАЛО БОЯ" in battle_setup and "КАРТА" in battle_setup
      and "Текущая сцена — БОЙ." not in battle_setup)
check("с готовой картой инструкция построения УХОДИТ из промпта",
      "НАЧАЛО БОЯ" not in battle and "СТЕНЫ:" not in battle)
check("торговля: надстройка на месте", "ТОРГОВЛЯ" in trade)
check("торговля: БЕЗ блока ПРЕДМЕТЫ", "### ПРЕДМЕТЫ: Имя" not in trade)
check("торговля: БЕЗ блока ХП", "### ХП: Имя" not in trade)
check("торговля: остальные блоки на месте",
      "### ВСЕМ" in trade and "### СОСТОЯНИЕ: Имя" in trade
      and "/buy" in trade and "/sell" in trade)
# Блок ТОРГОВЕЦ есть в ОБОИХ форматах (этап 26), и в мирном он важнее: в лавку входят
# из мирной сцены, а формат выбирается по типу ПРОШЛОГО раунда. Будь он только в торговом,
# первый вход в лавку — тот самый случай из живой партии — снова дал бы одну прозу.
check("торговец описан и в мирном формате, и в торговом",
      "### ТОРГОВЕЦ" in default and "### ТОРГОВЕЦ" in trade)
# Число блоков падало дважды (этап 11 убрал ДЕЙСТВИЯ и ЗНАНИЕ, этап 22 — ПРЕДМЕТЫ)
# и один раз выросло: этап 26 добавил ТОРГОВЕЦ.
check("формат покоя — пять блоков", default.count("### ") == 5, default.count("### "))
check("формат торговли — четыре блока", trade.count("### ") == 4, trade.count("### "))
check("надстройка стоит сразу после формата",
      battle.index(P.FORMAT) + len(P.FORMAT) + 2 == battle.index("Текущая сцена — БОЙ."),
      battle[:400])
tokens_default = P.estimate_tokens(P.format_for("покой"))
tokens_trade = P.estimate_tokens(P.format_for("торговля"))
print(f"   формат: покой ~{tokens_default} токенов, торговля ~{tokens_trade}, "
      f"бой ~{P.estimate_tokens(P.format_for('бой'))}")


async def scenario():
    print("\n=== E. раунд целиком: тип применяется, объявляется, торговля глушит блоки")
    srv = GameServer("тест")
    srv.state = S.default_state()
    anya, boris = W(), W()
    srv.clients[anya] = "Аня"
    srv.clients[boris] = "Борис"
    for name in ("Аня", "Борис"):
        srv.state["players"][name] = player(max_hp=10)

    module = __import__("dnd.server", fromlist=["generate_scene"])
    saved = module.generate_scene
    srv.actions["Аня"] = "атакую огра"
    srv.actions["Борис"] = "страшую"

    def faker(text):
        async def fake(state, actions, rolls, model=None, secret=(), roll_details=None, thinking_budget=0, role=None):
            return PA.parse_scene(text, list(state["players"])), None, "модель"
        return fake

    module.generate_scene = faker(
        "### ВСЕМ\nОгр преграждает путь.\n### ХП: Аня\n-4\n"
        "### ПРЕДМЕТЫ: Аня\n+ рог огра\n### ТИП: бой")
    try:
        await srv.resolve_round()
    finally:
        module.generate_scene = saved

    check("тип боя записан в состояние", srv.state["scene_type"] == "бой")
    check("смена типа объявлена игрокам",
          any("Тип сцены: бой" in m.get("message", "") for m in anya.of("system")),
          anya.texts())
    # С этапа 27 в раунде, где бой ТОЛЬКО объявлен, блок ХП отбрасывается целиком:
    # урон первой стычки обязан прийти броском, а не прозой (живая партия получила укус
    # бродячих собак до инициативы). Проверка поэтому обратная прежней — здоровье
    # не изменилось, — и это ровно та граница, которую этап и вводил.
    check("урон в раунде завязки боя НЕ применён: бой начинается с броска",
          srv.state["players"]["Аня"]["hp"] == 10,
          srv.state["players"]["Аня"]["hp"])
    # Предметы рассказчика с этапа 22 не применяются НИКОГДА, ни в бою, ни в покое:
    # сумки приватны, и вещи выдаёт только игра. Блок ХП при этом по-прежнему живой —
    # в этом и смысл проверки: отбор одного блока не задел соседний.
    check("предмет из прозы НЕ применён даже в бою",
          srv.state["players"]["Аня"]["inventory"] == [],
          srv.state["players"]["Аня"]["inventory"])
    check("клиенту уходит тип для бейджа",
          anya.of("state")[-1]["state"].get("scene_type") == "бой",
          anya.of("state")[-1]["state"].get("scene_type"))

    print("\n=== F. торговля: те же блоки рассказчика не применяются")
    srv.state["players"]["Аня"]["hp"] = 8
    srv.actions["Аня"] = "покупаю верёвку"
    anya.sent.clear()
    module.generate_scene = faker(
        "### ВСЕМ\nТорговец Гриш раскладывает товар.\n"
        "### ПРЕДМЕТЫ: Аня\n+ бесплатный меч\n### ХП: Аня\n-9\n### ТИП: торговля")
    try:
        await srv.resolve_round()
    finally:
        module.generate_scene = saved
    check("тип сменился на торговлю", srv.state["scene_type"] == "торговля")
    check("урон из лавки НЕ применён: здоровье меняет не рассказчик",
          srv.state["players"]["Аня"]["hp"] == 8, srv.state["players"]["Аня"]["hp"])
    check("предмет из лавки НЕ применён: вещи выдаёт только /give",
          srv.state["players"]["Аня"]["inventory"] == [],
          srv.state["players"]["Аня"]["inventory"])
    check("и сообщений об этом игрокам нет",
          not any("бесплатный меч" in m.get("message", "") for m in anya.of("items")),
          anya.of("items"))

    print("\n=== G. мусорный тип: прежний живёт, хост предупреждён")
    import io as _io
    import contextlib
    buffer = _io.StringIO()
    srv.actions["Аня"] = "иду дальше"
    with contextlib.redirect_stdout(buffer):
        module.generate_scene = faker("### ВСЕМ\nсцена\n### ТИП: чушь собачья")
        try:
            await srv.resolve_round()
        finally:
            module.generate_scene = saved
    log = buffer.getvalue()
    check("нераспознанное слово не сменило тип", srv.state["scene_type"] == "торговля")
    check("хост предупреждён в консоли", "не распознано" in log, log[-200:])

    print("\n=== H. /тип — аварийный люк")
    srv5 = GameServer("тест")
    srv5.state = S.default_state()
    w5 = W()
    srv5.clients[w5] = "Аня"
    srv5.state["players"]["Аня"] = player()
    await srv5.handle(w5, "Аня", {"command": "/тип"})
    check("без аргумента показывает текущий",
          "покой" in w5.of("system")[-1]["message"], w5.of("system")[-1])
    await srv5.handle(w5, "Аня", {"command": "/тип битва"})
    check("синоним понимается и записан каноном",
          srv5.state["scene_type"] == "бой", srv5.state["scene_type"])
    await srv5.handle(w5, "Аня", {"command": "/type чушь"})
    check("мусор отказан с вариантами",
          "Варианты: покой, бой, торговля" in w5.of("error")[-1]["message"],
          w5.of("error")[-1])
    await srv5.handle(w5, "Аня", {"command": "/тип бой"})
    check("повтор без шума", any("уже" in m.get("message", "")
                                 for m in w5.of("system")), w5.of("system")[-1])


asyncio.run(scenario())

print("\n=== I. клиент: бейдж типа рядом с раундом")
os.environ["DND_CLIENT_SETTINGS"] = os.path.join(TMP, "cs14.json")
import tkinter as tk  # noqa: E402

from ui.client import DndClient  # noqa: E402

root = tk.Tk()
root.withdraw()
client = DndClient(root)
client.handle({"type": "state", "state": {
    "round": 7, "scene_type": "торговля", "story": "", "premise": "", "players": {},
    "knowledge": [], "private": ""}})
check("бейдж виден у неспокойного типа",
      "Раунд 7 · торговля" in client.round_label.cget("text"),
      client.round_label.cget("text"))
client.handle({"type": "state", "state": {
    "round": 8, "scene_type": "покой", "story": "", "premise": "", "players": {},
    "knowledge": [], "private": ""}})
check("покой не печатается: это фон",
      client.round_label.cget("text").strip() == "Раунд 8",
      client.round_label.cget("text"))
root.destroy()

print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("этап 14: типы событий работают по всей цепочке")
