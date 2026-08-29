import asyncio
import json
import os
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="dnd_stage3_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import prompt as P, state as S  # noqa: E402
from dnd import google_backend as G  # noqa: E402
from dnd.server import GameServer  # noqa: E402

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


print("\n=== A. промпт: спецификация формата и действия строками")
state = S.default_state()
state["players"] = {"Аня": dict(S.PLAYER_DEFAULTS, skills="взлом"),
                    "Борис": dict(S.PLAYER_DEFAULTS)}
text, _ = P.build(state, {"Аня": "вскрываю замок", "Борис": "жду"},
                  {"Аня": 17, "Борис": 4}, secret={"Борис"})
tail = text[text.index("Действия этого раунда"):]
print("   ---\n   " + tail.replace("\n", "\n   ") + "\n   ---")
check("действие и бросок в одной строке", "Аня (d20=17): вскрываю замок" in text, )
check("тайная заявка помечена", "Борис (d20=4), результат сообщи только ему: жду" in text)
check("спецификация формата в промпте", "### ТОЛЬКО: Имя" in text)
check("формат стоит в голове, сразу после роли",
      text.index(P.FORMAT) < text.index("Действия этого раунда")
      and text.index(P.ROLE) < text.index(P.FORMAT), text[:80])
check("сказано, что личный блок необязателен", "не пиши его вовсе" in text)
check("запрет markdown", "ни markdown" in text)
check("правило про тайный итог", "должен попасть в личный блок" in text)

nothing = P.actions_block({}, {})
check("нет заявок — внятная строка", nothing == "Действий в этом раунде нет.", nothing)
check("бросок отсутствует — строка без d20",
      P.actions_block({"Аня": "иду"}, {}) == "Действия этого раунда:\nАня: иду",
      P.actions_block({"Аня": "иду"}, {}))
check("мусорные rolls не роняют", "Аня: иду" in P.actions_block({"Аня": "иду"}, None))
check("мусорные actions не роняют", P.actions_block(None, None) == "Действий в этом раунде нет.")

turn = {"round": 2, "actions": {"Аня": "лезу"}, "rolls": {"Аня": 11}, "public": "итог",
        "private": {"Аня": "секрет"}}
block = P._turn_block(turn)
check("история: раунд, действие с броском, итог, секрет",
      block == "[Раунд 2]\nАня (d20=11): лезу\nИтог: итог\nТолько Аня знает: секрет", repr(block))
check("метка [Раунд для /context сохранена", "[Раунд " in block)

print("\n=== B. локальный режим с разметкой (для отладки без сети)")
os.environ.pop("DND_FAKE_MARKUP", None)
plain = G.local_scene({"Аня": "иду"}, {"Аня": 5})
check("без флага разметки нет", "###" not in plain and "Локальный режим" in plain, plain)
os.environ["DND_FAKE_MARKUP"] = "1"
marked = G.local_scene({"Аня": "иду", "Борис": "стою"}, {"Аня": 5, "Борис": 9})
check("с флагом есть все три маркера",
      all(m in marked for m in ("### ВСЕМ", "### ТОЛЬКО: Аня", "### ТОЛЬКО: Борис", "### ДЕЙСТВИЯ")),
      marked)
# Блок ДЕЙСТВИЯ в заглушке оставлен НАМЕРЕННО, хотя модель о нём больше не просят:
# так каждый прогон проверяет, что содержимое блока прежнего формата не течёт игрокам.
check("ДЕЙСТВИЯ в заглушке — это проверка отбрасывания, а не запрос формата",
      "### ДЕЙСТВИЯ" not in P.FORMAT and "ДЕЙСТВИЯ" in marked, "")


async def scenario():
    print("\n=== C. раунд с личными блоками и отброшенным блоком ДЕЙСТВИЯ")
    srv = GameServer("тест-модель")
    srv.state = S.default_state()

    class W:
        def __init__(self):
            self.sent = []

        def write(self, data):
            self.sent.append(json.loads(data.decode()))

        async def drain(self):
            pass

        def of(self, kind):
            return [m for m in self.sent if m.get("type") == kind]

    anya, boris = W(), W()
    srv.clients[anya] = "Аня"
    srv.clients[boris] = "Борис"
    for name in ("Аня", "Борис"):
        srv.state["players"][name] = dict(S.PLAYER_DEFAULTS)

    await srv.handle(anya, "Аня", {"command": "осматриваю дверь"})
    check("одной заявки из двух не хватает: раунд ждёт Бориса",
          srv.state["round"] == 1 and srv.actions == {"Аня": "осматриваю дверь"},
          (srv.state["round"], srv.actions))
    check("и Ане сказано, кого ждём",
          any("Ждём: Борис" in m.get("message", "") for m in anya.of("system")),
          [m.get("message") for m in anya.of("system")])
    # Вторая заявка — последняя, значит раунд запускается САМ, без /go.
    await srv.handle(boris, "Борис", {"command": "/secret обшариваю карманы трактирщика"})
    check("тайная заявка была записана", "Борис" in srv.state["history"][-1]["actions"],
          srv.state["history"][-1]["actions"])
    check("раунд запустился сам после последней заявки", srv.state["round"] == 2,
          srv.state["round"])
    # Смотрим ТОЛЬКО объявления: текст сцены в локальном режиме пересказывает заявки
    # дословно, и это свойство заглушки, а не утечка — живой рассказчик пишет прозу.
    announced = " ".join(m.get("message", "") for m in anya.of("system") + boris.of("system"))
    check("текст тайной заявки не объявлен никому", "трактирщика" not in announced, announced)
    check("факт тайной заявки объявлен", "записал тайное действие" in announced)
    check("и сказано, что раунд пошёл", "Раунд пошёл." in announced)

    check("секретный набор очищен после раунда", srv.secret == set(), srv.secret)
    turn = srv.state["history"][-1]
    check("личные блоки в истории", set(turn["private"]) == {"Аня", "Борис"}, turn["private"])
    check("личный блок Ани в состоянии", "Аня" in srv.state["private"], srv.state["private"])
    check("поля вариантов в состоянии больше нет", "options" not in srv.state, list(srv.state))
    check("варианты из заглушки не осели ни в сцене, ни в истории",
          "осмотреться" not in srv.state["story"]
          and "осмотреться" not in json.dumps(turn, ensure_ascii=False),
          (srv.state["story"], turn))

    sa = anya.of("scene")[-1]
    sb = boris.of("scene")[-1]
    check("Аня получила свой блок", "для Аня" in sa["private"], sa["private"])
    check("Борис получил свой блок", "для Борис" in sb["private"], sb["private"])
    check("чужого блока в сцене Ани нет", "для Борис" not in json.dumps(sa, ensure_ascii=False))
    check("чужого блока в сцене Бориса нет", "для Аня" not in json.dumps(sb, ensure_ascii=False))
    check("общий блок одинаков", sa["story"] == sb["story"])
    check("маркеры не утекли в текст", "###" not in sa["story"] and "###" not in sa["private"])
    check("вариантов действий в рассылке состояния нет",
          "options" not in anya.of("state")[-1]["state"],
          list(anya.of("state")[-1]["state"]))

    full = json.dumps(anya.sent, ensure_ascii=False)
    check("ГЛАВНОЕ: во всём трафике Ани нет блока Бориса", "для Борис" not in full)

    print("\n=== D. пустой ответ модели трактуется как отказ")
    srv2 = GameServer("тест-модель")
    srv2.state = S.default_state()
    w = W()
    srv2.clients[w] = "Аня"
    srv2.state["players"]["Аня"] = dict(S.PLAYER_DEFAULTS)
    srv2.actions["Аня"] = "иду"
    srv2.secret.add("Аня")

    async def empty(*args, **kwargs):
        return {"public": "", "private": {}, "conditions": {}, "items": {}, "hp": {},
                "dropped": [], "warnings": []}, None, "модель"

    original = __import__("dnd.server", fromlist=["generate_scene"])
    saved = original.generate_scene
    original.generate_scene = empty
    try:
        await srv2.resolve_round()
    finally:
        original.generate_scene = saved
    check("сцена не затёрта пустотой", srv2.state["story"] == "Приключение начинается.",
          srv2.state["story"])
    check("раунд не увеличен", srv2.state["round"] == 1)
    check("заявка возвращена в очередь", srv2.actions.get("Аня") == "иду", srv2.actions)
    check("тайная пометка возвращена", srv2.secret == {"Аня"}, srv2.secret)
    check("игрокам сообщена ошибка", any("пустой ответ" in m.get("message", "")
                                        for m in w.of("error")), w.of("error"))
    check("resolving снят, раунд можно повторить", srv2.resolving is False)

    print("\n=== E. ошибка сети: тайная пометка тоже возвращается")
    srv3 = GameServer("тест-модель")
    srv3.state = S.default_state()
    w3 = W()
    srv3.clients[w3] = "Аня"
    srv3.state["players"]["Аня"] = dict(S.PLAYER_DEFAULTS)
    srv3.actions["Аня"] = "иду"
    srv3.secret.add("Аня")

    async def boom(*args, **kwargs):
        return None, "сеть недоступна", None

    original.generate_scene = boom
    try:
        await srv3.resolve_round()
    finally:
        original.generate_scene = saved
    check("заявка возвращена", srv3.actions.get("Аня") == "иду")
    check("тайная пометка возвращена", srv3.secret == {"Аня"})
    check("сцена не затёрта мусором", srv3.state["story"] == "Приключение начинается.",
          srv3.state["story"])

    print("\n=== F. модель выдумала имя — блок уходит в общий текст")
    srv4 = GameServer("тест-модель")
    srv4.state = S.default_state()
    w4 = W()
    srv4.clients[w4] = "Аня"
    srv4.state["players"]["Аня"] = dict(S.PLAYER_DEFAULTS)
    srv4.actions["Аня"] = "иду"

    async def hallucinate(state, actions, rolls, model=None, secret=(), roll_details=None, thinking_budget=0, role=None):
        from dnd.parse import parse_scene
        return parse_scene("### ВСЕМ\nобщее\n### ТОЛЬКО: Мурзилка\nвыдуманный секрет",
                           list(state["players"])), None, "модель"

    original.generate_scene = hallucinate
    try:
        await srv4.resolve_round()
    finally:
        original.generate_scene = saved
    check("раунд прошёл, не встал", srv4.state["round"] == 2)
    check("текст не потерян", "выдуманный секрет" in srv4.state["story"], srv4.state["story"])
    check("личных блоков не создано", srv4.state["private"] == {}, srv4.state["private"])

    print("\n=== G. /secret без текста")
    srv5 = GameServer("тест-модель")
    srv5.state = S.default_state()
    w5 = W()
    srv5.clients[w5] = "Аня"
    srv5.state["players"]["Аня"] = dict(S.PLAYER_DEFAULTS)
    await srv5.handle(w5, "Аня", {"command": "/secret"})
    check("подсказан формат", any("Формат: /secret" in m.get("message", "") for m in w5.of("error")),
          w5.of("error"))
    check("заявка не создана", srv5.actions == {} and srv5.secret == set())
    await srv5.handle(w5, "Аня", {"command": "/secrets что-то"})
    # Слеш-опечатка не становится действием (урок живого сейва «/gevigear»): возвращается
    # ошибка с подсказкой ближайшей команды, текст никуда не уходит.
    check("опечатка /secrets возвращает ошибку с подсказкой /secret",
          w5.of("error") and "Не знаю команду" in w5.of("error")[-1]["message"]
          and "/secret" in w5.of("error")[-1]["message"], w5.of("error")[-1])
    check("и заявкой она тоже не стала", srv5.actions == {} and srv5.secret == set(),
          (srv5.actions, srv5.secret))


asyncio.run(scenario())

print("\n=== H. поле вариантов из старого сейва отбрасывается")
# Варианты действий были у модели до этого этапа. Поле в сейве остаётся у любого, кто
# играл раньше, и нормализация обязана его убрать: иначе клиент получал бы список,
# который никто больше не обновляет.
legacy = {"options": ["ок", "старый вариант"], "story": "сцена"}
S.normalize(legacy)
check("поля options в состоянии не осталось", "options" not in legacy, list(legacy))
check("остальное состояние цело", legacy["story"] == "сцена", legacy["story"])
check("мусор вместо списка тоже уходит без падения",
      "options" not in S.normalize({"options": "строка"}))

print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("этап 3: серверная часть в порядке")
