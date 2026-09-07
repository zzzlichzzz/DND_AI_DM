"""Этап 15: аудит-база — единая таблица команд, МЕСТО-маркер, золото.

Проход «аудит + база»: до торговцев и памяти мест нужно, чтобы (1) список команд
жил в одном месте и не расходился с диспетчером и справкой, (2) место сцены
приходило от модели маркером МЕСТО и хранилось в состоянии, (3) золото уже было
в схеме игрока — тогда торговцы лягут без отдельной миграции старых сейвов.
"""
import ast
import asyncio
import json
import os
import re
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="dnd_stage15_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import parse as PA, prompt as P, state as S  # noqa: E402
from dnd.server import (COMMAND_META, GameServer, HELP_TEXT, KNOWN_COMMANDS,  # noqa: E402
                        SHEET_COMMANDS, UNCONSCIOUS_ALLOWED)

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


print("\n=== A. таблица команд: диспетчер и справка покрыты полностью")
with open(os.path.join(ROOT, "dnd", "server.py"), encoding="utf-8") as handle:
    server_source = handle.read()
# Извлекаем только ПЕРВОЕ слово каждой строки-команды. Карточные команды сгруппированы
# в SHEET_COMMANDS нового дома контракта, остальные должны остаться в диспетчере.
meta_keys = set(COMMAND_META)
meta_first_words = {k.split()[0] for k in meta_keys}
sheet_words = {key.split()[0] for key in SHEET_COMMANDS}
undispatched = sorted(kw for kw in meta_first_words - sheet_words
                      if f'"{kw}' not in server_source)
check("каждая команда из таблицы есть в коде сервера", undispatched == [], undispatched)
# Команд-призраков проверяем через ast: ищем строковые литералы в handle(),
# начинающиеся со слеша, которых нет в COMMAND_META.
tree = ast.parse(server_source, filename="server.py")
handle_node = next(n for n in ast.walk(tree)
                   if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                   and n.name == "handle")
ghost_candidates = set()
for node in ast.walk(handle_node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value.startswith("/"):
        first_word = node.value.split()[0] if node.value.split() else ""
        if len(first_word) > 2 and first_word not in meta_first_words:
            ghost_candidates.add(first_word)
check("в таблице нет команд-призраков",
      len(ghost_candidates) == 0, sorted(ghost_candidates) or "пусто")
check("KNOWN_COMMANDS собран из таблицы",
      set(KNOWN_COMMANDS) == meta_keys, sorted(set(KNOWN_COMMANDS) ^ meta_keys))
missing_help = sorted(k.split()[0] for k in meta_keys
                      if k.split()[0] not in HELP_TEXT)
check("справка упоминает каждую команду", missing_help == [], missing_help)

print("\n=== B. маркер МЕСТО: разбор и нормализация")
r = PA.parse_scene("### ВСЕМ\nсцена\n### ТИП: бой\n### МЕСТО: Эль, таверна «Пьяный дракон»",
                   ["Аня"])
check("место разобрано целиком",
      r["place"] == "Эль, таверна «Пьяный дракон»", r["place"])
check("тип рядом не потерян", r["scene_type"] == "бой")
r = PA.parse_scene("### МЕСТО\n### ВСЕМ\nтекст", ["Аня"])
check("пустой маркер места — None", r["place"] is None, r["place"])
r = PA.parse_scene("### ВСЕМ\nМестом действия стала вся долина.", ["Аня"])
check("проза со словом «Местом» не маркер", r["place"] is None, r["public"])

check("clean_place схлопывает пробелы и режет хвост",
      S.clean_place("  Эль,,   таверна. ") == "Эль,, таверна", S.clean_place("  Эль,,   таверна. "))
check("не-строка даёт пустоту", S.clean_place(42) == "")
check("мусор без букв — не место", S.clean_place("%$#@") == "")
check("та же локация другими словами распознаётся",
      S.same_place("Эль, таверна «Пьяный дракон»", "эль таверна пьяный дракон"))
check("передёргивание слова не смена локации",
      S.same_place("Лесная тропа, два часа от Эля", "лесная тропа в двух часах от эля"))
check("другое место — другое",
      not S.same_place("Эль, рынок", "Трон, под мостом"))
box = {"players": {}, "place": "г" * 200}
S.normalize(box)
check("длина места ограничена",
      len(box["place"]) == S.PLACE_CHARS, len(box["place"]))
box = {"players": {}}
S.normalize(box)
check("старый сейв получает пустое место", box["place"] == "")

print("\n=== C. кошелёк в схеме игрока")
fresh = S.new_player()
check("новый игрок без денег", fresh["gold"] == 0, fresh["gold"])
# Этап 24 сменил ЕДИНИЦЫ хранения: было целое число золотых, стало медяков. Старый сейв
# обязан пережить это без потерь, поэтому проверяется не число, а ЦЕННОСТЬ: 25 золотых
# из старого сейва должны остаться 25 золотыми, а не превратиться в 25 медяков.
box = {"players": {"Аня": {"gold": 25, "hp": 5, "max_hp": 10}}}
S.normalize(box)
check("золото из старого сейва не обесценилось",
      box["players"]["Аня"]["gold"] == 25 * S.GOLD
      and S.money_line(box["players"]["Аня"]["gold"]) == "25 зм",
      box["players"]["Аня"]["gold"])
check("и повторная загрузка не умножает его снова",
      S.normalize(box)["players"]["Аня"]["gold"] == 25 * S.GOLD,
      box["players"]["Аня"]["gold"])
box = {"players": {"Б": {"gold": "мешок", "hp": 5, "max_hp": 10}}}
S.normalize(box)
check("мусорный кошелёк обнуляется честно", box["players"]["Б"]["gold"] == 0)
box = {"players": {"В": {"gold": -7, "hp": 5, "max_hp": 10}}}
S.normalize(box)
check("отрицательный кошелёк обнуляется", box["players"]["В"]["gold"] == 0)


async def scenario():
    print("\n=== D. сервер: место от модели меняется и объявляется один раз")
    srv = GameServer("тест")
    srv.state = S.default_state()
    w = W()
    srv.clients[w] = "Аня"
    srv.state["players"]["Аня"] = player()
    srv.actions["Аня"] = "иду"
    srv.actions["Борис"] = "страшую"
    w2 = W()
    srv.clients[w2] = "Борис"

    module = __import__("dnd.server", fromlist=["generate_scene"])
    saved = module.generate_scene

    def faker(text):
        async def fake(state, actions, rolls, model=None, secret=(), roll_details=None, thinking_budget=0, role=None):
            return PA.parse_scene(text, list(state["players"])), None, "модель"
        return fake

    module.generate_scene = faker(
        "### ВСЕМ\nВы входите в Эль.\n### МЕСТО: Эль, рыночная площадь\n### ТИП: покой")
    try:
        await srv.resolve_round()
    finally:
        module.generate_scene = saved
    check("место записано в состояние", srv.state["place"] == "Эль, рыночная площадь",
          srv.state["place"])
    check("смена места объявлена игрокам",
          any("Локация: Эль" in m.get("message", "") for m in w.of("system")), w.texts())

    # Та же локация в следующем раунде — повторного объявления быть не должно.
    w.sent.clear()
    srv.actions["Аня"] = "осматриваюсь"
    module.generate_scene = faker(
        "### ВСЕМ\nТишина на площади.\n### МЕСТО: Эль, рыночная площадь")
    try:
        await srv.resolve_round()
    finally:
        module.generate_scene = saved
    check("та же локация не объявляется повторно",
          not any("Локация:" in m.get("message", "") for m in w.of("system")), w.texts())

    print("\n=== E. мусорное место: прежнее живёт, хост предупреждён")
    import io as _io
    import contextlib
    buffer = _io.StringIO()
    srv.actions["Аня"] = "иду дальше"
    with contextlib.redirect_stdout(buffer):
        module.generate_scene = faker("### ВСЕМ\nсцена\n### МЕСТО: %$#@")
        try:
            await srv.resolve_round()
        finally:
            module.generate_scene = saved
    check("нераспознанное место не сменило локацию",
          srv.state["place"] == "Эль, рыночная площадь", srv.state["place"])
    check("хост предупреждён", "МЕСТО" in buffer.getvalue() or "место" in buffer.getvalue(),
          buffer.getvalue()[-200:])


asyncio.run(scenario())

print("\n=== F. клиент: кошелёк в карточке и место в бейдже")
os.environ["DND_CLIENT_SETTINGS"] = os.path.join(TMP, "cs15.json")
import tkinter as tk  # noqa: E402

from ui.client import DndClient  # noqa: E402

root = tk.Tk()
root.withdraw()
client = DndClient(root)
# Кошелёк приезжает ГОТОВОЙ СТРОКОЙ (поле purse, протокол 21): с этапа 24 деньги
# хранятся в медяках, и число «3000» клиент напечатал бы как 3000 золотых вместо 30.
# Строку собирает сервер, потому что единицы знает только он.
client.handle({"type": "state", "state": {
    "round": 4, "scene_type": "торговля", "place": "Эль, рынок", "story": "",
    "premise": "", "knowledge": [], "private": "",
    "players": {"Аня": dict(player(), gold=3000, purse="30 зм")}}})
texts = []
def walk(widget):
    for child in widget.winfo_children():
        if isinstance(child, tk.Label):
            texts.append(str(child.cget("text")))
        walk(child)
walk(client.players)
check("кошелёк показан строкой от сервера", any("кошель: 30 зм" in t for t in texts), texts)
client.round_label.configure(text="")
texts.clear()
client.handle({"type": "state", "state": {
    "round": 4, "scene_type": "торговля", "place": "Эль, рынок", "story": "",
    "premise": "", "players": {"Аня": dict(player(), purse="пусто")},
    "knowledge": [], "private": ""}})
walk(client.players)
# Пустой кошелёк тоже печатается (этап 26). Прежнее «не рисуем пустой» экономило строку,
# а стоило понимания: пока денег нет, в интерфейсе про них НИЧЕГО, и живая партия,
# получив 60 монет, их не нашла. «Пусто» — это тоже сведение.
check("пустой кошелёк показан словом", any("кошель: пусто" in t for t in texts), texts)
check("бейдж содержит тип и раунд",
      "Раунд 4 · торговля" in client.round_label.cget("text"),
      client.round_label.cget("text"))
root.destroy()

print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("этап 15: база готова — команды, место, золото")
