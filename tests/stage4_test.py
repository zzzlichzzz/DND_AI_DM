"""Этап 4, переписан под этап 11: журнал знаний вместо блока ЗНАНИЕ.

Раньше «что запомнить» отбирала модель отдельным блоком, и отбирала плохо: пересказывала
уже записанное и путала, кому что известно. Теперь журнал наполняют личные блоки сцены —
у них ровно один адресат по построению, — а в промпт журнал не уходит вовсе.

Проверяется: блок ЗНАНИЕ отброшен и не течёт ни игрокам, ни в состояние; журнал копится
из личных блоков с номером раунда; повтор не удваивает запись; чужая запись не видна;
/know, /knowledge и /forget работают на журнале.
"""
import asyncio
import json
import os
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="dnd_stage4_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import prompt as P, state as S  # noqa: E402
from dnd.parse import parse_scene  # noqa: E402
from dnd.server import GameServer  # noqa: E402

NAMES = ["Аня", "Борис", "Света"]
bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


def entry(text, knows=(), round_number=0):
    return {"text": text, "knows": list(knows), "round": round_number}


print("\n=== A. парсер: блок ЗНАНИЕ отброшен, а не переосмыслен")
r = parse_scene("""### ВСЕМ
Зал залит зелёным светом.

### ЗНАНИЕ: Аня
амулет на постаменте проклят

### ЗНАНИЕ
мост через реку обрушен""", NAMES)
check("поля knowledge в разборе больше нет", "knowledge" not in r, list(r))
check("блоки помечены отброшенными", r["dropped"] == ["ЗНАНИЕ", "ЗНАНИЕ"], r["dropped"])
check("содержимое не уехало игрокам в прозу",
      r["public"] == "Зал залит зелёным светом." and "амулет" not in r["public"], r["public"])
check("и не превратилось в личный блок", r["private"] == {}, r["private"])
check("хост предупреждён по каждому блоку",
      sum("больше не запрашивается" in w for w in r["warnings"]) == 2, r["warnings"])

r = parse_scene("### ВСЕМ\nЗнание — сила, и Аня это понимала.\nЗнания отряда были скудны.", NAMES)
check("проза со словом «Знание» не стала маркером", r["dropped"] == [], r["dropped"])
check("текст остался общим", "Знание — сила" in r["public"], r["public"])

for junk in [None, "", 0, b"x", "### ЗНАНИЕ", "### ЗНАНИЕ:", "### ЗНАНИЕ: \x00"]:
    out = parse_scene(junk, NAMES)
    check(f"мусор {junk!r:18.18} не роняет", isinstance(out, dict) and "dropped" in out)

print("\n=== B. хранение журнала: слияние, дедупликация, лимит")
base = [entry("мост обрушен")]
merged, dropped = S.merge_knowledge(base, [entry("мост обрушен")])
check("точный дубликат не копится", len(merged) == 1 and dropped == 0, merged)

merged, _ = S.merge_knowledge([entry("амулет проклят", ["Аня"], 3)],
                              [entry("Амулет  проклят", ["Аня"], 7)])
check("пересказ той же записи склеен", len(merged) == 1, merged)
check("номер раунда остался ПЕРВЫЙ: журнал про «когда узнал»",
      merged[0]["round"] == 3, merged)

# Главное правило журнала: склейка не переносит запись чужому. Проверено на живой заглушке —
# два личных блока разных игроков оказались похожи по основам, и тайна Ани уехала Борису.
merged, _ = S.merge_knowledge([entry("личный блок для Аня", ["Аня"], 1)],
                              [entry("личный блок для Борис", ["Борис"], 1)])
check("похожие записи РАЗНЫХ игроков не склеиваются", len(merged) == 2, merged)
check("и знающие не смешались",
      {tuple(item["knows"]) for item in merged} == {("Аня",), ("Борис",)}, merged)

merged, _ = S.merge_knowledge([entry("тайна", ["Аня"])], [entry("тайна")])
check("«известно всем» поглощает личную запись", merged[0]["knows"] == [], merged)
merged, _ = S.merge_knowledge([entry("тайна")], [entry("тайна", ["Аня"])])
check("обратный порядок оставляет «всем»", merged[0]["knows"] == [], merged)

many = [entry(f"запись {i}") for i in range(S.KNOWLEDGE_LIMIT + 10)]
merged, dropped = S.merge_knowledge([], many)
check("лимит соблюдён", len(merged) == S.KNOWLEDGE_LIMIT, len(merged))
check("вытеснение посчитано", dropped == 10, dropped)
check("вытеснены самые старые", merged[0]["text"] == "запись 10", merged[0])

junk = {"knowledge": [{"text": "ок", "knows": ["Аня", "Аня", 5, ""], "round": "х"},
                      {"text": "", "knows": []}, {"text": None}, "строка", 42,
                      {"knows": ["Аня"]}]}
S.normalize(junk)
check("мусор отброшен, дубли имён убраны, битый раунд стал нулём",
      junk["knowledge"] == [entry("ок", ["Аня"])], junk["knowledge"])
check("не-список заменён пустым", S.normalize({"knowledge": "строка"})["knowledge"] == [])
long_text = {"knowledge": [entry("д" * 900)]}
S.normalize(long_text)
check("длина записи ограничена",
      len(long_text["knowledge"][0]["text"]) == S.FACT_CHARS,
      len(long_text["knowledge"][0]["text"]))

print("\n=== C. фильтрация по адресату")
knowledge = [entry("мост обрушен", [], 1),
             entry("амулет проклят", ["Аня"], 2),
             entry("шёпот в стене", ["Борис", "Света"], 3)]
check("Аня видит общее и своё",
      [e["text"] for e in S.knowledge_for(knowledge, "Аня")] == ["мост обрушен", "амулет проклят"],
      S.knowledge_for(knowledge, "Аня"))
check("Борис не видит тайну Ани",
      [e["text"] for e in S.knowledge_for(knowledge, "Борис")] == ["мост обрушен", "шёпот в стене"],
      S.knowledge_for(knowledge, "Борис"))
check("посторонний видит только общее",
      S.knowledge_for(knowledge, "Кто-то")
      == [{"text": "мост обрушен", "secret": False, "round": 1}],
      S.knowledge_for(knowledge, "Кто-то"))
check("номер раунда уходит клиенту: журнал читается как хроника",
      all("round" in e for e in S.knowledge_for(knowledge, "Аня")),
      S.knowledge_for(knowledge, "Аня"))

print("\n=== D. промпт: журнала в нём НЕТ")
state = S.default_state()
state["players"] = {"Аня": S.new_player(), "Борис": S.new_player()}
state["knowledge"] = knowledge
text, _ = P.build(state, {"Аня": "иду"}, {"Аня": 10})
check("блок закреплённых фактов из промпта убран", "Закреплённые факты" not in text, text[:200])
check("и сами записи в промпт не попали",
      "амулет проклят" not in text and "шёпот в стене" not in text)
check("FORMAT больше не просит блок ЗНАНИЕ", "ЗНАНИЕ" not in P.FORMAT)
check("и ROLE не просит соблюдать, кто что знает",
      "которого у его персонажа нет" not in P.ROLE)
check("нет двойных пустых строк от выпавшего блока", "\n\n\n" not in text)
# knowledge_block осталась для /context: она отвечает, сколько журнал СТОИЛ БЫ в промпте.
check("knowledge_block ещё считает стоимость", "мост обрушен" in P.knowledge_block(knowledge))
check("пустой журнал -> пустая строка", P.knowledge_block([]) == "")
check("не-список не роняет", P.knowledge_block(None) == "")

summary = P.event_prompt([{"round": 1, "actions": {}, "rolls": {}, "public": "п",
                           "private": {"Аня": "тайна"}}], 3000)
check("сжатие велено сохранять атрибуцию", "КОМУ известен каждый секрет" in summary)
check("тайна попала в тело сжатия", "Только Аня знает: тайна" in summary)

print("\n=== E. журнал не занимает бюджет: длинная партия")
long_state = S.default_state()
long_state["players"] = {"Аня": S.new_player()}
long_state["knowledge"] = [entry("з" * S.FACT_CHARS, ["Аня"], i)
                           for i in range(S.KNOWLEDGE_LIMIT)]
long_state["history"] = [{"round": i, "actions": {"Аня": "иду" * 40},
                          "rolls": {"Аня": 10}, "public": "и" * 900, "private": {}}
                         for i in range(1, 60)]
text, overflow = P.build(long_state, {}, {}, budget=3000)
check("ходы выпали в сжатие", len(overflow) > 0, len(overflow))
check("полный журнал не съел ни одного токена бюджета", "з" * 50 not in text)
check("бюджет соблюдён", P.estimate_tokens(text) <= 3000, P.estimate_tokens(text))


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
    print("\n=== F. команды /know, /knowledge, /forget")
    srv = GameServer("тест")
    srv.state = S.default_state()
    anya, boris = W(), W()
    srv.clients[anya] = "Аня"
    srv.clients[boris] = "Борис"
    for name in ("Аня", "Борис"):
        srv.state["players"][name] = S.new_player()

    await srv.handle(anya, "Аня", {"command": "/knowledge"})
    check("пустой журнал внятен", "ничего" in anya.of("system")[-1]["message"],
          anya.of("system")[-1])

    await srv.handle(anya, "Аня", {"command": "/know   мост   через реку обрушен  "})
    check("запись сделана и пробелы схлопнуты",
          srv.state["knowledge"] == [entry("мост через реку обрушен", [], 1)],
          srv.state["knowledge"])
    check("номер раунда записан из состояния",
          srv.state["knowledge"][0]["round"] == srv.state["round"], srv.state["knowledge"])
    check("запись объявлена всем",
          any("записал в журнал" in m.get("message", "") for m in boris.of("system")),
          boris.of("system"))
    check("сейв обновлён",
          "мост через реку" in open(os.environ["DND_SAVE"], encoding="utf-8").read())

    await srv.handle(anya, "Аня", {"command": "/know"})
    check("без текста — подсказка формата",
          any("Формат: /know" in m.get("message", "") for m in anya.of("error")), anya.of("error"))

    srv.state["knowledge"].append(entry("амулет проклят", ["Аня"], 1))
    await srv.handle(anya, "Аня", {"command": "/knowledge"})
    check("Аня видит обе записи", "амулет проклят" in anya.of("system")[-1]["message"],
          anya.of("system")[-1])
    check("в отчёте есть номер раунда", "[раунд 1]" in anya.of("system")[-1]["message"],
          anya.of("system")[-1])
    await srv.handle(boris, "Борис", {"command": "/knowledge"})
    check("Борис не видит тайну Ани",
          "амулет" not in boris.of("system")[-1]["message"], boris.of("system")[-1])

    traffic = json.dumps(boris.sent, ensure_ascii=False)
    check("ГЛАВНОЕ: тайны Ани нет во всём трафике Бориса", "амулет" not in traffic)
    check("общий факт Борису виден",
          any(e["text"] == "мост через реку обрушен" and not e["secret"]
              for e in boris.of("state")[-1]["state"]["knowledge"]),
          boris.of("state")[-1]["state"]["knowledge"])

    await srv.handle(boris, "Борис", {"command": "/forget 1"})
    check("Борис убрал общую запись по своему номеру",
          [e["text"] for e in srv.state["knowledge"]] == ["амулет проклят"], srv.state["knowledge"])
    await srv.handle(boris, "Борис", {"command": "/forget 1"})
    check("чужую тайну по номеру не снять: у Бориса список пуст",
          [e["text"] for e in srv.state["knowledge"]] == ["амулет проклят"], srv.state["knowledge"])
    check("сказано про допустимый диапазон",
          any("доступно 1..0" in m.get("message", "") for m in boris.of("error")),
          boris.of("error"))
    await srv.handle(anya, "Аня", {"command": "/forget мусор"})
    check("нечисловой номер отбит", srv.state["knowledge"] != [])
    await srv.handle(anya, "Аня", {"command": "/forget 1"})
    check("Аня убрала свою запись", srv.state["knowledge"] == [], srv.state["knowledge"])

    print("\n=== G. личные блоки раунда ложатся в журнал")
    os.environ["DND_FAKE_MARKUP"] = "1"
    srv2 = GameServer("тест")
    srv2.state = S.default_state()
    wa, wb = W(), W()
    srv2.clients[wa] = "Аня"
    srv2.clients[wb] = "Борис"
    for name in ("Аня", "Борис"):
        srv2.state["players"][name] = S.new_player()
    srv2.actions["Аня"] = "иду"
    srv2.actions["Борис"] = "стою"

    server_module = __import__("dnd.server", fromlist=["generate_scene"])
    saved = server_module.generate_scene

    async def with_private(state, actions, rolls, model=None, secret=(), roll_details=None, thinking_budget=0, role=None):
        return parse_scene("### ВСЕМ\nсцена\n"
                           "### ТОЛЬКО: Аня\nты заметила, что амулет проклят\n"
                           "### ТОЛЬКО: Борис\nтебе послышался шёпот в стене",
                           list(state["players"])), None, "модель"

    server_module.generate_scene = with_private
    try:
        await srv2.resolve_round()
    finally:
        server_module.generate_scene = saved
    check("обе записи в журнале", len(srv2.state["knowledge"]) == 2, srv2.state["knowledge"])
    check("каждая адресована своему игроку",
          {tuple(e["knows"]) for e in srv2.state["knowledge"]} == {("Аня",), ("Борис",)},
          srv2.state["knowledge"])
    check("номер раунда записан",
          all(e["round"] == 1 for e in srv2.state["knowledge"]), srv2.state["knowledge"])
    check("Борис не получил запись Ани",
          "амулет" not in json.dumps(wb.sent, ensure_ascii=False))

    srv2.actions["Аня"] = "иду снова"
    srv2.actions["Борис"] = "стою снова"
    server_module.generate_scene = with_private
    try:
        await srv2.resolve_round()
    finally:
        server_module.generate_scene = saved
    check("повтор того же личного блока не удвоил журнал",
          len(srv2.state["knowledge"]) == 2, srv2.state["knowledge"])
    check("и не перенёс запись первого раунда во второй",
          all(e["round"] == 1 for e in srv2.state["knowledge"]), srv2.state["knowledge"])

    print("\n=== H. /context говорит про журнал честно")
    report = srv2.context_report()
    print("   " + report)
    check("сказано сколько записей", "В журнале записей 2" in report, report)
    check("сказано сколько личных", "личных 2" in report, report)
    check("сказано, что в промпт журнал не идёт", "в промпт журнал НЕ идёт" in report, report)
    check("вариантов действий в отчёте больше нет", "вариантов действий" not in report, report)

    print("\n=== I. перезагрузка сейва")
    reloaded = S.load_state()
    check("журнал выжил сохранение", len(reloaded["knowledge"]) == 2, reloaded["knowledge"])
    check("атрибуция выжила",
          any(e["knows"] == ["Аня"] and "амулет" in e["text"] for e in reloaded["knowledge"]),
          reloaded["knowledge"])
    text, _ = P.build(reloaded, {}, {})
    # Сам текст в промпте есть, но приходит он из ДОСЛОВНОЙ ИСТОРИИ раунда, а не из
    # журнала: история сжимается и вытесняется, а журнал жил бы в промпте вечно.
    check("блока журнала в промпте нет", "Закреплённые факты" not in text, text[:120])
    check("а память о сцене осталась историей раунда",
          "Только Аня знает" in text, text[-400:])


asyncio.run(scenario())

print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("этап 4: журнал знаний в порядке")
