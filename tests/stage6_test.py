"""Этап 6, переписан под этап 11: состояния со СРОКОМ, которые снимает код.

Раньше conditions было строкой, которую рассказчик перезаписывал и должен был сам снять
словом «нет». На живой партии он этого не сделал: оба персонажа получили «Ранен
(стабилизирован)» и остались с ним до конца сессии. Теперь эффект навешивается на N
раундов, срок тикает в коде, а снятие — тоже дело кода.

Проверяется: разбор срока, дефолт в один раунд, потолок, тик и истечение, дедуп повторов,
/cond игрока (бессрочный и сброс), миграция строки из старого сейва, публичность.
"""
import asyncio
import json
import os
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="dnd_stage6_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import prompt as P, state as S  # noqa: E402
from dnd.parse import parse_scene  # noqa: E402
from dnd.server import GameServer, CONDITION_CLEARED, SHEET_COMMANDS  # noqa: E402

NAMES = ["Аня", "Борис", "Света"]
bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


print("\n=== A. парсер: блок СОСТОЯНИЕ со сроком")
r = parse_scene("""### ВСЕМ
Ловушка срабатывает с щелчком.

### СОСТОЯНИЕ: Аня
ранена, 3 раунда

### СОСТОЯНИЕ: Борис
напуган, 2 раунда""", NAMES)
check("состояния разобраны с текстом и сроком",
      r["conditions"] == {"Аня": ("ранена", 3), "Борис": ("напуган", 2)}, r["conditions"])
check("общий блок цел", r["public"] == "Ловушка срабатывает с щелчком.")
check("без предупреждений", r["warnings"] == [], r["warnings"])

r = parse_scene("### СОСТОЯНИЕ: Аня и Борис\nотравлены, 4 раунда", NAMES)
check("список адресатов", r["conditions"] == {"Аня": ("отравлены", 4),
                                             "Борис": ("отравлены", 4)}, r["conditions"])

r = parse_scene("### ВСЕМ\nобщее\n### СОСТОЯНИЕ: Мурзилка\nранен, 2 раунда", NAMES)
check("состояние выдуманному имени НЕ применено", r["conditions"] == {}, r["conditions"])
check("хост предупреждён", any("не применено" in w for w in r["warnings"]), r["warnings"])
check("общий текст не испорчен", r["public"] == "общее")

r = parse_scene("### ВСЕМ\nСостояние отряда было плачевным.\nСостояния дел никто не знал.", NAMES)
check("проза со словом «Состояние» не маркер", r["conditions"] == {}, r["conditions"])
check("текст остался общим", "Состояние отряда" in r["public"])

r = parse_scene("### СОСТОЯНИЕ: Аня\n  ранена   и    ослаблена  , 2 раунда", NAMES)
check("пробелы схлопнуты, срок отделён",
      r["conditions"] == {"Аня": ("ранена и ослаблена", 2)}, r["conditions"])

for junk in [None, "", 0, b"x", "### СОСТОЯНИЕ", "### СОСТОЯНИЕ:", "### СОСТОЯНИЕ: \x00"]:
    out = parse_scene(junk, NAMES)
    check(f"мусор {junk!r:20.20} не роняет",
          isinstance(out, dict) and out.get("conditions") == {})

print("\n=== B. остальные блоки в одном ответе, отброшенные — отдельно")
r = parse_scene("""### ВСЕМ
Общая сцена.
### ТОЛЬКО: Аня
личное
### ДЕЙСТВИЯ
- бежать
### ЗНАНИЕ: Борис
он видел печать
### СОСТОЯНИЕ: Аня
ранена, 1 раунд
### ХП: Аня
-2""", NAMES)
check("общий", r["public"] == "Общая сцена.")
check("личный", r["private"] == {"Аня": "личное"})
check("состояние", r["conditions"] == {"Аня": ("ранена", 1)})
check("здоровье", r["hp"] == {"Аня": -2}, r["hp"])
check("ДЕЙСТВИЯ и ЗНАНИЕ отброшены",
      r["dropped"] == ["ДЕЙСТВИЯ", "ЗНАНИЕ"], r["dropped"])
check("их содержимое не осело в прозе",
      "бежать" not in r["public"] and "печать" not in r["public"], r["public"])

print("\n=== C. clean_conditions: схема, пределы, дедуп, миграция")
check("список записей чистится",
      S.clean_conditions([{"text": " ранена ", "rounds": 3}]) == [{"text": "ранена", "rounds": 3}],
      S.clean_conditions([{"text": " ранена ", "rounds": 3}]))
check("строка из старого сейва становится бессрочным эффектом",
      S.clean_conditions("Ранен (стабилизирован)")
      == [{"text": "Ранен (стабилизирован)", "rounds": None}],
      S.clean_conditions("Ранен (стабилизирован)"))
check("пустая строка даёт пусто", S.clean_conditions("") == [])
check("мусорный срок становится бессрочным, а не выбрасывает эффект",
      S.clean_conditions([{"text": "ранена", "rounds": "три"}])
      == [{"text": "ранена", "rounds": None}],
      S.clean_conditions([{"text": "ранена", "rounds": "три"}]))
check("нулевой и отрицательный срок тоже бессрочны",
      S.clean_conditions([{"text": "а", "rounds": 0}, {"text": "б", "rounds": -5}])
      == [{"text": "а", "rounds": None}, {"text": "б", "rounds": None}])
check("срок зажат потолком",
      S.clean_conditions([{"text": "ранена", "rounds": 999}])[0]["rounds"]
      == S.CONDITION_ROUNDS_MAX)
check("длина текста ограничена",
      len(S.clean_conditions([{"text": "п" * 900, "rounds": 2}])[0]["text"]) == S.CONDITION_CHARS)
check("число эффектов ограничено",
      len(S.clean_conditions([{"text": f"эффект {i}", "rounds": 2} for i in range(10)]))
      == S.CONDITIONS_LIMIT)
check("повтор того же эффекта не копится, а берёт больший срок",
      S.clean_conditions([{"text": "ранена", "rounds": 2}, {"text": "Ранена", "rounds": 5}])
      == [{"text": "ранена", "rounds": 5}],
      S.clean_conditions([{"text": "ранена", "rounds": 2}, {"text": "Ранена", "rounds": 5}]))
check("бессрочный поглощает срочный: игрок сильнее рассказчика",
      S.clean_conditions([{"text": "ранена", "rounds": 2},
                          {"text": "ранена", "rounds": None}])[0]["rounds"] is None)
check("мусор вместо списка даёт пусто", S.clean_conditions(42) == [])
check("записи без текста выбрасываются",
      S.clean_conditions([{"rounds": 2}, {"text": "   ", "rounds": 2}, 5, None]) == [])

print("\n=== D. add_condition / tick_conditions / conditions_line")
p = S.new_player()
S.add_condition(p, "отравлена", 2)
check("эффект навешен", p["conditions"] == [{"text": "отравлена", "rounds": 2}], p["conditions"])
check("строка для промпта со сроком",
      S.conditions_line(p) == "отравлена (2 раунда)", S.conditions_line(p))
check("первый тик уменьшает срок, эффект жив",
      S.tick_conditions(p) == [] and p["conditions"] == [{"text": "отравлена", "rounds": 1}],
      p["conditions"])
check("второй тик снимает и сообщает об этом",
      S.tick_conditions(p) == ["отравлена"] and p["conditions"] == [], p["conditions"])
p = S.new_player()
S.add_condition(p, "проклята", None)
check("бессрочный эффект тик не берёт",
      S.tick_conditions(p) == [] and p["conditions"] == [{"text": "проклята", "rounds": None}],
      p["conditions"])
check("бессрочный печатается без скобок", S.conditions_line(p) == "проклята",
      S.conditions_line(p))
p = S.new_player()
S.add_condition(p, "ранена", 1)
S.add_condition(p, "напугана", 3)
check("два эффекта в строке через запятую",
      S.conditions_line(p) == "ранена (1 раунд), напугана (3 раунда)", S.conditions_line(p))
check("тик снимает только истёкший",
      S.tick_conditions(p) == ["ранена"]
      and p["conditions"] == [{"text": "напугана", "rounds": 2}], p["conditions"])
check("тик по мусору не роняет", S.tick_conditions(None) == [])
check("пустой список даёт пустую строку", S.conditions_line(S.new_player()) == "")

print("\n=== E. миграция сейва: строка становится списком")
old = {"players": {"Аня": {"conditions": "Ранен (стабилизирован)", "hp": 5, "max_hp": 10}}}
S.normalize(old)
check("строка перенесена, а не потеряна",
      old["players"]["Аня"]["conditions"] == [{"text": "Ранен (стабилизирован)", "rounds": None}],
      old["players"]["Аня"]["conditions"])
junk = {"players": {"Б": {"conditions": 42, "hp": 5, "max_hp": 10}}}
S.normalize(junk)
check("мусор вместо поля даёт пустой список", junk["players"]["Б"]["conditions"] == [])
check("conditions больше не в текстовых пределах",
      "conditions" not in S.PLAYER_TEXT_LIMITS, S.PLAYER_TEXT_LIMITS)

print("\n=== F. промпт: срок виден модели, снимать его она не должна")
check("mood правит игрок командой", "/mood" in SHEET_COMMANDS)
check("cond больше НЕ обычное поле карточки: у него свой обработчик",
      "/cond" not in SHEET_COMMANDS, sorted(SHEET_COMMANDS))
check("ROLE велит играть от настроения, а не переписывать",
      "задаёт сам игрок" in P.ROLE and "не переписывай" in P.ROLE)
check("FORMAT запрещает мастеру писать эмоции",
      "Эмоции и намерения персонажа тоже не пиши" in P.FORMAT, P.FORMAT[:0])
check("FORMAT описывает СОСТОЯНИЕ", "### СОСТОЯНИЕ: Имя" in P.FORMAT)
check("FORMAT требует срок", "Срок обязателен" in P.FORMAT)
check("FORMAT говорит про дефолт в один раунд",
      "продержится один раунд" in P.FORMAT)
check("FORMAT запрещает снимать эффекты словом «нет»",
      "Снимать эффекты НЕ надо" in P.FORMAT)
check("FORMAT запрещает пересказывать механику смерти",
      "«при смерти» и «без сознания» игра считает" in P.FORMAT)

players = {"Аня": dict(S.new_player(), description="гном-плут", traits="недоверчивая",
                       skills="взлом", mood="в ярости после гибели брата",
                       conditions=[{"text": "ранена", "rounds": 2}])}
block = P.players_block(players)
print("   " + block.replace("\n", "\n   "))
check("настроение в промпте", "настроение: в ярости" in block, block)
check("состояние в промпте со сроком", "состояние: ранена (2 раунда)" in block, block)
check("порядок: сначала состояние, потом настроение",
      block.index("состояние:") < block.index("настроение:"))


class W:
    def __init__(self):
        self.sent = []

    def write(self, data):
        self.sent.append(json.loads(data.decode()))

    async def drain(self):
        pass

    def of(self, kind):
        return [m for m in self.sent if m.get("type") == kind]


async def scenario():
    print("\n=== G. команды /mood и /cond")
    srv = GameServer("тест")
    srv.state = S.default_state()
    w = W()
    srv.clients[w] = "Аня"
    srv.state["players"]["Аня"] = S.new_player()

    await srv.handle(w, "Аня", {"command": "/mood"})
    check("без текста показывает текущее", "не задано" in w.of("system")[-1]["message"],
          w.of("system")[-1])
    await srv.handle(w, "Аня", {"command": "/mood злая и настороженная"})
    check("настроение записано", srv.state["players"]["Аня"]["mood"] == "злая и настороженная",
          srv.state["players"]["Аня"])
    await srv.handle(w, "Аня", {"command": "/cond"})
    check("пустой /cond показывает, что висит",
          "ничего не висит" in w.of("system")[-1]["message"], w.of("system")[-1])
    await srv.handle(w, "Аня", {"command": "/cond ранена"})
    check("свой эффект бессрочный: игрок сам его и снимет",
          srv.state["players"]["Аня"]["conditions"] == [{"text": "ранена", "rounds": None}],
          srv.state["players"]["Аня"]["conditions"])
    await srv.handle(w, "Аня", {"command": "/cond нет"})
    check("«/cond нет» снимает все свои эффекты",
          srv.state["players"]["Аня"]["conditions"] == [],
          srv.state["players"]["Аня"]["conditions"])
    await srv.handle(w, "Аня", {"command": "/cond " + "п" * 900})
    check("длина эффекта обрезана",
          len(srv.state["players"]["Аня"]["conditions"][0]["text"]) == S.CONDITION_CHARS,
          srv.state["players"]["Аня"]["conditions"])
    await srv.handle(w, "Аня", {"command": "/mood " + "я" * 500})
    check("длина настроения обрезана",
          len(srv.state["players"]["Аня"]["mood"]) == S.PLAYER_TEXT_LIMITS["mood"],
          len(srv.state["players"]["Аня"]["mood"]))
    await srv.handle(w, "Аня", {"command": "/sheet"})
    report = w.of("system")[-1]["message"]
    check("/sheet показывает настроение и состояние",
          "Настроение:" in report and "Состояние:" in report, report)

    print("\n=== H. эффект от рассказчика: навешен, объявлен, снят по сроку")
    srv2 = GameServer("тест")
    srv2.state = S.default_state()
    w2 = W()
    srv2.clients[w2] = "Аня"
    srv2.state["players"]["Аня"] = dict(S.new_player(), mood="спокойна")
    srv2.actions["Аня"] = "лезу в ловушку"

    module = __import__("dnd.server", fromlist=["generate_scene"])
    saved = module.generate_scene

    def faker(text):
        async def fake(state, actions, rolls, model=None, secret=(), roll_details=None, thinking_budget=0, role=None):
            return parse_scene(text, list(state["players"])), None, "модель"
        return fake

    module.generate_scene = faker("### ВСЕМ\nловушка сработала\n"
                                  "### СОСТОЯНИЕ: Аня\nранена, 2 раунда")
    try:
        await srv2.resolve_round()
    finally:
        module.generate_scene = saved
    # Новый эффект не тикает в момент появления: сначала действует полный заявленный срок.
    check("эффект применён и не потерял раунд при появлении",
          srv2.state["players"]["Аня"]["conditions"] == [{"text": "ранена", "rounds": 2}],
          srv2.state["players"]["Аня"]["conditions"])
    check("появление эффекта объявлено игрокам",
          any("получает состояние: ранена" in m.get("message", "") for m in w2.of("system")),
          w2.of("system"))
    check("настроение игрока НЕ затронуто", srv2.state["players"]["Аня"]["mood"] == "спокойна",
          srv2.state["players"]["Аня"])
    check("эффект уехал в сейв",
          "ранена" in open(os.environ["DND_SAVE"], encoding="utf-8").read())

    srv2.actions["Аня"] = "отдыхаю"
    w2.sent.clear()
    module.generate_scene = faker("### ВСЕМ\nтишина")
    try:
        await srv2.resolve_round()
    finally:
        module.generate_scene = saved
    check("следующий раунд уменьшил срок старого эффекта",
          srv2.state["players"]["Аня"]["conditions"] == [{"text": "ранена", "rounds": 1}],
          srv2.state["players"]["Аня"]["conditions"])
    srv2.actions["Аня"] = "отдыхаю"
    w2.sent.clear()
    module.generate_scene = faker("### ВСЕМ\nтишина")
    try:
        await srv2.resolve_round()
    finally:
        module.generate_scene = saved
    check("срок вышел — эффект снял КОД, а не модель",
          srv2.state["players"]["Аня"]["conditions"] == [],
          srv2.state["players"]["Аня"]["conditions"])
    check("снятие объявлено игрокам",
          any("больше не «ранена»" in m.get("message", "") for m in w2.of("system")),
          w2.of("system"))

    print("\n=== I. эффект без срока живёт один раунд")
    srv3 = GameServer("тест")
    srv3.state = S.default_state()
    w3 = W()
    srv3.clients[w3] = "Аня"
    srv3.state["players"]["Аня"] = S.new_player()
    srv3.actions["Аня"] = "иду"
    module.generate_scene = faker("### ВСЕМ\nсцена\n### СОСТОЯНИЕ: Аня\nоглушена")
    try:
        await srv3.resolve_round()
    finally:
        module.generate_scene = saved
    check("эффект без срока живёт заявленный один раунд",
          srv3.state["players"]["Аня"]["conditions"] == [{"text": "оглушена", "rounds": 1}],
          srv3.state["players"]["Аня"]["conditions"])
    check("игрок увидел появление без преждевременного снятия",
          any("получает состояние: оглушена" in m.get("message", "") for m in w3.of("system"))
          and not any("больше не «оглушена»" in m.get("message", "") for m in w3.of("system")),
          [m.get("message") for m in w3.of("system")])

    print("\n=== J. рассказчик снимать эффекты не умеет")
    srv4 = GameServer("тест")
    srv4.state = S.default_state()
    srv4.state["players"]["Аня"] = S.new_player()
    S.add_condition(srv4.state["players"]["Аня"], "проклята", None)
    for word in sorted(CONDITION_CLEARED):
        applied = srv4.apply_conditions({"Аня": (word.upper(), None)})
        check(f"«{word}» от модели ничего не снимает",
              applied == []
              and srv4.state["players"]["Аня"]["conditions"] == [{"text": "проклята",
                                                                  "rounds": None}],
              srv4.state["players"]["Аня"]["conditions"])
    applied = srv4.apply_conditions({"Мурзилка": ("ранен", 2)})
    check("состояние несуществующему игроку не роняет",
          applied == [] and "Мурзилка" not in srv4.state["players"])
    srv4.apply_conditions({"Аня": ("п" * 900, 999)})
    long_effect = [e for e in srv4.state["players"]["Аня"]["conditions"]
                   if set(e["text"]) == {"п"}]
    check("длина и срок от модели зажаты",
          len(long_effect[0]["text"]) == S.CONDITION_CHARS
          and long_effect[0]["rounds"] == S.CONDITION_ROUNDS_MAX, long_effect)

    print("\n=== K. состояние видно всем, это не тайна")
    st = srv4.state_for("Борис")
    check("эффекты Ани в карточке у Бориса",
          st["players"]["Аня"]["conditions"] != [], st["players"]["Аня"])
    check("настроение тоже публично", "mood" in st["players"]["Аня"])


asyncio.run(scenario())

print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("этап 6: состояния со сроком в порядке")
