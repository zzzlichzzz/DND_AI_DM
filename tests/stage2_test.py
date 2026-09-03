import asyncio
import json
import os
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)

TMP = tempfile.mkdtemp(prefix="dnd_stage2_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import prompt as P, state as S  # noqa: E402
from dnd.server import GameServer  # noqa: E402

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


print("\n=== A. миграция схемы истории")
old = {"round": 4, "story": "текущая", "players": {}, "digest": "", "premise": "",
       "history": [{"round": 1, "actions": {"Аня": "иду"}, "rolls": {"Аня": 12}, "story": "было раз"},
                   {"round": 2, "actions": {}, "rolls": {}, "story": "было два"}]}
S.normalize(old)
check("story переехал в public", [t["public"] for t in old["history"]] == ["было раз", "было два"],
      old["history"])
check("поля story в ходах больше нет", all("story" not in t for t in old["history"]))
check("private добавлен пустым", all(t["private"] == {} for t in old["history"]))
check("actions и rolls сохранены", old["history"][0]["actions"] == {"Аня": "иду"})
check("корневой story не тронут", old["story"] == "текущая")
check("корневой private появился", old["private"] == {})

junk = {"history": [{"round": 1, "story": 5, "actions": "нет", "rolls": None,
                     "private": {"Аня": "секрет", "Б": 7, 9: "х", "В": "   "}}],
        "private": "не словарь"}
S.normalize(junk)
t = junk["history"][0]
check("нестроковый public заменён", t["public"] == "", t)
check("мусорные actions/rolls заменены", t["actions"] == {} and t["rolls"] == {}, t)
check("в private остался только валидный ключ", t["private"] == {"Аня": "секрет"}, t["private"])
check("корневой private не-словарь заменён", junk["private"] == {}, junk["private"])

double = json.loads(json.dumps(old))
S.normalize(double)
check("повторная нормализация идемпотентна", double["history"] == old["history"])

print("\n=== B. промпт видит личные блоки и знает, кому что известно")
state = {"round": 3, "story": "зал с зелёным светом", "players": {},
         "private": {"Аня": "ты заметила свежие следы"},
         "history": [{"round": 1, "actions": {"Аня": "лезу"}, "rolls": {"Аня": 18},
                      "public": "дверь открылась",
                      "private": {"Аня": "под дверью записка", "Борис": "тебе послышался шёпот"}},
                     {"round": 2, "actions": {}, "rolls": {}, "public": "предыдущая", "private": {}}],
         "digest": "", "premise": ""}
text, _ = P.build(state, {"Аня": "иду вперёд"}, {"Аня": 9})
print("   --- хвост промпта:")
print("   " + text[text.index("Игроки:"):].replace("\n", "\n   "))
check("личный блок текущей сцены в промпте", "Только Аня знает: ты заметила свежие следы" in text)
check("личные блоки истории с адресатом", "Только Аня знает: под дверью записка" in text
      and "Только Борис знает: тебе послышался шёпот" in text)
check("публичный итог истории на месте", "Итог: дверь открылась" in text)
check("ROLE велит верить блоку Игроки", "только из блока «Игроки»" in P.ROLE)

empty = dict(state, private={}, history=[{"round": 1, "actions": {}, "rolls": {},
                                          "public": "п", "private": {}}])
text2, _ = P.build(empty, {}, {})
check("без личных блоков ни одной лишней строки", "Только" not in text2)

legacy = {"round": 2, "story": "с", "players": {}, "digest": "", "premise": "", "private": {},
          "history": [{"round": 1, "actions": {}, "rolls": {}, "story": "ненормализованный"},
                      {"round": 2, "actions": {}, "rolls": {}, "public": "п"}]}
text3, _ = P.build(legacy, {}, {})
check("ненормализованный ход всё равно читается", "Итог: ненормализованный" in text3, text3)

print("\n=== C. персональная доставка")


class FakeWriter:
    def __init__(self, name):
        self.name = name
        self.sent = []
        self.broken = False

    def write(self, data):
        if self.broken:
            raise ConnectionResetError("сокет мёртв")
        self.sent.append(json.loads(data.decode()))

    async def drain(self):
        pass

    def of(self, kind):
        return [m for m in self.sent if m.get("type") == kind]


async def scenario():
    srv = GameServer("тест-модель")
    srv.state = S.default_state()
    anya, boris = FakeWriter("Аня"), FakeWriter("Борис")
    srv.clients[anya] = "Аня"
    srv.clients[boris] = "Борис"
    for name in ("Аня", "Борис"):
        srv.state["players"][name] = dict(S.PLAYER_DEFAULTS)

    srv.state["story"] = "общая сцена"
    srv.state["private"] = {"Аня": "личное для Ани"}

    await srv.send_state()
    a = anya.of("state")[-1]["state"]
    b = boris.of("state")[-1]["state"]
    check("Аня получила свой личный блок", a["private"] == "личное для Ани", a["private"])
    check("Борис НЕ получил личный блок Ани", b["private"] == "", b["private"])
    check("общая сцена у обоих одинаковая", a["story"] == b["story"] == "общая сцена")
    check("история и шкала событий клиентам не уходят",
          "history" not in a and "events" not in a, sorted(a))
    check("счётчики на месте", "history_rounds" in a and "events_count" in a)

    await srv.send_scene("новая общая", {"Борис": "личное для Бориса"}, "модель-X")
    a = anya.of("scene")[-1]
    b = boris.of("scene")[-1]
    check("сцена: общий текст обоим", a["story"] == b["story"] == "новая общая")
    check("сцена: личное только Борису", b["private"] == "личное для Бориса" and a["private"] == "",
          (a["private"], b["private"]))
    check("имя модели передано", a["model"] == "модель-X")

    print("\n=== D. мёртвый получатель не ломает рассылку")
    anya.broken = True
    before = len(boris.sent)
    await srv.send_scene("после обрыва", {}, None)
    check("Борис всё равно получил", len(boris.sent) > before)
    check("мёртвый writer удалён из clients", anya not in srv.clients, list(srv.clients.values()))
    await srv.send_state()
    check("повторная рассылка не падает", boris.of("state")[-1]["state"]["story"] == "общая сцена")

    print("\n=== E. раунд целиком: схема истории и рассылка")
    srv2 = GameServer("тест-модель")
    srv2.state = S.default_state()
    w = FakeWriter("Аня")
    srv2.clients[w] = "Аня"
    srv2.state["players"]["Аня"] = dict(S.PLAYER_DEFAULTS)
    srv2.actions["Аня"] = "осматриваю дверь"
    await srv2.resolve_round()
    turn = srv2.state["history"][-1]
    check("ход записан с public и private",
          set(turn) == {"round", "actions", "rolls", "public", "private", "place"},
          sorted(turn))
    check("public не пуст", turn["public"], turn["public"])
    check("private пуст — этап 3 его заполнит", turn["private"] == {})
    check("корневой private сброшен", srv2.state["private"] == {})
    check("раунд увеличен", srv2.state["round"] == 2)
    check("сцена разослана персонально", w.of("scene")[-1]["private"] == "", w.of("scene")[-1])
    check("сейв на диске в новой схеме",
          "public" in json.load(open(os.environ["DND_SAVE"], encoding="utf-8"))["history"][0])

    print("\n=== F. повторная загрузка сейва после раунда")
    reloaded = S.load_state()
    check("сейв читается без потерь", reloaded["history"][-1]["public"] == turn["public"])
    check("private на месте", reloaded["history"][-1]["private"] == {})
    text, _ = P.build(reloaded, {}, {})
    check("промпт собирается из перезагруженного сейва", "Текущая сцена:" in text)

    print("\n=== G. /context и сжатие не сломались")
    check("/context работает", "Контекст" in srv2.context_report(), srv2.context_report())
    from dnd.google_backend import pending_compression
    from dnd.config import load_config
    check("pending_compression не падает на новой схеме",
          pending_compression(reloaded, load_config()) == [])
    summary = P.event_prompt(reloaded["history"], 3000)
    check("event_prompt читает public", turn["public"] in summary)


asyncio.run(scenario())

print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("этап 2: труба доставки готова")
