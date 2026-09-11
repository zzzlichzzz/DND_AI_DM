"""Этап 82: опыт за побеждённых противников начисляет код."""
import asyncio
import json
import os
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="dnd_stage82_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import character as C, state as S  # noqa: E402
from dnd.content import bestiary as B  # noqa: E402
from dnd.server import GameServer  # noqa: E402

bad = []


def check(name, condition, extra=""):
    print(("  OK  " if condition else "  FAIL ") + name
          + ("  " + str(extra) if extra else ""))
    if not condition:
        bad.append(name)


class W:
    def __init__(self):
        self.sent = []

    def write(self, data):
        self.sent.append(json.loads(data.decode("utf-8")))

    async def drain(self):
        pass


def player(level=1, xp=0):
    card = S.new_player()
    card.update({"level": level, "xp": xp, "hp": 10, "max_hp": 10,
                 "class_name": "воин",
                 "stats": {code: 10 for code in S.rules.STAT_CODES}})
    return card


def won_battle(*players, fallen):
    battle = S.default_battle()
    battle.update({"active": True, "ready": True, "width": 15, "height": 15,
                   "fallen": list(fallen), "units": {}})
    for index, name in enumerate(players):
        battle["units"][name] = {"pos": [2, 2 + index], "speed": 6,
                                 "is_player": True}
    return battle


print("=== A. стоимость существ является контентом")
check("книжные значения близки к таблице опыта 5e",
      B.creature_xp("Гоблин", "вожак") == 50
      and B.creature_xp("Орк") == 100
      and B.creature_xp("Огр") == 450
      and B.creature_xp("Тролль") == 1800)
check("бестиарий по имени сильнее fallback-тира",
      B.creature_xp("Гоблин", "вожак") == B.BESTIARY["гоблин"]["xp"])
check("неизвестное существо получает опыт по сохранённому тиру",
      B.creature_xp("Каменный страж", "сильный") == B.ENEMY_TIERS["сильный"]["xp"])
check("неизвестные и битые значения безопасны",
      B.creature_xp("", "") == B.ENEMY_TIERS[B.DEFAULT_TIER]["xp"]
      and B.creature_xp(None, "мусор") == B.ENEMY_TIERS[B.DEFAULT_TIER]["xp"])


print("\n=== B. единый writer опыта и уровня")
hero = player(xp=290)
result = C.grant_experience(hero, 20)
check("опыт складывается и пересекает классический порог 300",
      result["added"] == 20 and hero["xp"] == 310 and hero["level"] == 2, result)
check("повышение увеличивает максимум и текущее HP через карточный домен",
      result["levels_gained"] == 1 and hero["max_hp"] > 10 and hero["hp"] > 10,
      (result, hero))
check("производные уровня синхронизированы", hero["mana_max"] == S.mana_max_for_level(2))
check("воин второго уровня сразу получает ресурс Рывка",
      hero["class_resources"].get(S.ACTION_SURGE) == 1, hero["class_resources"])
mage = S.new_player()
mage.update({"class_name": "волшебник", "level": 1, "xp": 290,
             "skill_proficiencies": ["arcana", "history"]})
S.sync_pending_choices(mage)
mage_level = C.grant_experience(mage, 20)
check("волшебник второго уровня сразу получает выбор традиции",
      mage_level["levels_gained"] == 1
      and S.CHOICE_ARCANE_TRADITION in mage["pending_choices"]
      and S.choice_prompt(mage).get("id") == S.CHOICE_ARCANE_TRADITION,
      (mage_level, mage))
prompt_server = GameServer("тест")
prompt_server.state = S.default_state()
prompt_server.state["players"]["Мира"] = mage
check("новый выбор сразу попадает в персональное сетевое состояние",
      prompt_server.state_for("Мира").get("choice_prompt", {}).get("id")
      == S.CHOICE_ARCANE_TRADITION,
      prompt_server.state_for("Мира").get("choice_prompt"))
before = dict(hero)
refused = C.grant_experience(hero, -100)
check("награда не отнимает опыт", refused["added"] == 0 and hero == before, refused)
check("фасад сохраняет тождество writer",
      S.grant_experience is C.grant_experience)


async def server_scenario():
    print("\n=== C. победа делит опыт между участниками")
    srv = GameServer("тест")
    srv.state = S.default_state()
    srv.state["players"] = {"Аня": player(xp=280), "Борис": player()}
    srv.state["battle"] = won_battle(
        "Аня", "Борис",
        fallen=[{"name": "Гоблин", "source": "bestiary", "max_hp": 7},
                {"name": "Орк", "source": "bestiary", "max_hp": 15}])
    srv.battle_had_foes = True
    writers = {name: W() for name in srv.state["players"]}
    for name, writer in writers.items():
        srv.clients[writer] = name
    closed = await srv.close_if_won(1)
    check("150 XP разделены поровну между двумя героями",
          closed and srv.state["players"]["Аня"]["xp"] == 355
          and srv.state["players"]["Борис"]["xp"] == 75,
          {name: card["xp"] for name, card in srv.state["players"].items()})
    check("порог уровня применяется тем же writer",
          srv.state["players"]["Аня"]["level"] == 2)
    texts = " | ".join(message.get("message", "")
                       for writer in writers.values() for message in writer.sent)
    check("награда объявлена сетевым клиентам",
          "Опыт за победу" in texts and "+75" in texts, texts)
    check("факт опыта доступен рассказчику до очистки боя",
          any("опыт" in fact.lower() for fact in srv.state["mechanics"]),
          srv.state["mechanics"])
    previous = {name: card["xp"] for name, card in srv.state["players"].items()}
    await srv.close_if_won(2)
    check("повторная проверка победы не начисляет опыт повторно",
          previous == {name: card["xp"] for name, card in srv.state["players"].items()})

    print("\n=== D. ручное завершение не является победой")
    manual = GameServer("тест")
    manual.state = S.default_state()
    manual.state["players"]["Аня"] = player()
    manual.state["host"] = "Аня"
    manual.state["battle"] = S.default_battle()
    manual.state["battle"].update({"active": True, "ready": True,
                                    "units": {
                                        "Аня": {"pos": [2, 2], "speed": 6,
                                                 "is_player": True},
                                        "Орк": dict(S.enemy_stats("Орк"), pos=[3, 2],
                                                     speed=6, is_player=False)},
                                    "fallen": [{"name": "Гоблин",
                                                "source": "bestiary"}]})
    writer = W()
    manual.clients[writer] = "Аня"
    await manual.battle_cmd(writer, "Аня", "end")
    check("/battle end не выдаёт XP за незавершённую победу",
          manual.state["players"]["Аня"]["xp"] == 0)


asyncio.run(server_scenario())


async def tcp_scenario():
    print("\n=== E. XP виден через настоящий TCP и переживает сохранение")
    srv = GameServer("тест")
    socket = await asyncio.start_server(srv.add_client, "127.0.0.1", 0)
    port = socket.sockets[0].getsockname()[1]
    reader, writer = await asyncio.open_connection("127.0.0.1", port)

    async def recv():
        line = await asyncio.wait_for(reader.readline(), 2)
        return json.loads(line.decode("utf-8"))

    try:
        hello = await recv()
        writer.write((json.dumps({"name": "Аня"}, ensure_ascii=False) + "\n").encode())
        await writer.drain()
        await recv()
        await recv()
        srv.state["players"]["Аня"].update(player())
        srv.state["battle"] = won_battle(
            "Аня", fallen=[{"name": "Орк", "source": "bestiary", "max_hp": 15}])
        srv.battle_had_foes = True
        await srv.close_if_won(1)
        await srv.send_state()
        messages = []
        while True:
            try:
                messages.append(await asyncio.wait_for(recv(), 0.2))
            except asyncio.TimeoutError:
                break
        state_message = next((item for item in reversed(messages)
                              if item.get("type") == "state"), {})
        shown = ((state_message.get("state") or {}).get("players") or {}).get("Аня", {})
        check("TCP state содержит начисленный опыт", shown.get("xp") == 100, messages)
        check("начисленный опыт сохранён на диск",
              S.load_state()["players"]["Аня"]["xp"] == 100)
        check("handshake не меняет протокол", hello.get("type") == "hello", hello)
    finally:
        writer.close()
        await writer.wait_closed()
        socket.close()
        await socket.wait_closed()


asyncio.run(tcp_scenario())

print("\nэтап 82: провалено:", len(bad))
if bad:
    for name in bad:
        print("  -", name)
    raise SystemExit(1)
print("этап 82: все проверки прошли")
