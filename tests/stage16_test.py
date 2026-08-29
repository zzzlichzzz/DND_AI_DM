"""Этап 16: характеристики влияют на броски и производные статы.

По правилам DnD: модификатор характеристики = (значение-10)//2, он добавляется к d20
за действие, когда понятно, какую характеристику задевает заявка (пока сервер
распознаёт по ключевым словам — финальное слово будет за блоком проверки от модели).
Производные: КД = 10 + ЛОВ; максимум HP = база от хоста + ТЕЛ (минимум 1), и ВСЁ
здоровье капается этим эффективным максимумом. Манна вместо ячеек заклинаний —
решение пользователя для будущего этапа заклинаний.
"""
import asyncio
import json
import os
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="dnd_stage16_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import prompt as P, rules as R, state as S  # noqa: E402
from dnd.server import GameServer  # noqa: E402

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


def player(**fields):
    base = S.new_player()
    base["stats"] = {"СИЛ": 10, "ЛОВ": 10, "ТЕЛ": 10, "ИНТ": 10, "МДР": 10, "ХАР": 10}
    base.update(fields)
    return base


class W:
    def __init__(self):
        self.sent = []

    def write(self, data):
        self.sent.append(json.loads(data.decode()))

    async def drain(self):
        pass

    def of(self, kind):
        return [m for m in self.sent if m.get("type") == kind]


print("\n=== A. распознавание характеристики по заявке")
cases = [
    ("вломлюсь в дверь плечом", "СИЛ"),
    ("перепрыгиваю провал", "СИЛ"),
    ("крадусь мимо стражи", "ЛОВ"),
    ("стреляю из лука", "ЛОВ"),
    ("держусь на ногах под градом ударов", "ТЕЛ"),
    ("вспоминаю легенды об этом месте", "ИНТ"),
    ("замечаю дрожь в её голосе", "МДР"),
    ("убеждаю стражу пропустить нас", "ХАР"),
]
for text, expected in cases:
    check(f"{text!r} -> {expected}", R.detect_ability(text) == expected,
          R.detect_ability(text))
check("нейтральное действие — None (голый d20)",
      R.detect_ability("иду вперёд") is None)

print("\n=== B. action_roll: кубик, модификатор, итог")
actor = player(stats={"СИЛ": 16, "ЛОВ": 12, "ТЕЛ": 10, "ИНТ": 10, "МДР": 10, "ХАР": 14},
               main_stats=["СИЛ"])
result = R.action_roll(actor, "вломлюсь в дверь", type("D", (), {"randint":
                       staticmethod(lambda a, b: 14)})())
check("кубик зафиксирован", result["roll"] == 14, result)
check("характеристика распознана", result["code"] == "СИЛ", result)
check("модификатор с бонусом мастерства: +3+2",
      result["mod"] == 5 and result["total"] == 19, result)
neutral = R.action_roll(actor, "иду вперёд", type("D", (), {"randint":
                        staticmethod(lambda a, b: 7)})())
check("без распознанной — голый кубик",
      neutral["code"] == "" and neutral["mod"] == 0 and neutral["total"] == 7, neutral)
not_main = dict(actor, main_stats=["ХАР"])
res2 = R.action_roll(not_main, "вломлюсь в дверь",
                     type("D", (), {"randint": staticmethod(lambda a, b: 14)})())
check("без основной характеристики только свойство: +3",
      res2["mod"] == 3 and res2["total"] == 17, res2)

print("\n=== C. производные: КД и эффективный максимум HP")
tank = player(stats={"СИЛ": 10, "ЛОВ": 16, "ТЕЛ": 16, "ИНТ": 10, "МДР": 10, "ХАР": 8},
              max_hp=10)
check("КД = 10 + ЛОВ(+3)", S.armor_class(tank) == 13, S.armor_class(tank))
check("эффективный максимум = база + ТЕЛ(+3)", S.effective_max_hp(tank) == 13,
      S.effective_max_hp(tank))
frail = player(stats={"СИЛ": 10, "ЛОВ": 8, "ТЕЛ": 6, "ИНТ": 10, "МДР": 10, "ХАР": 10},
               max_hp=4)
check("слабое телосложение не убивает максимум (минимум 1)",
      S.effective_max_hp(frail) >= 1, S.effective_max_hp(frail))

print("\n=== D. всё здоровье капается эффективным максимумом")
r = S.apply_hp(tank, -13)
check("урон в размер эффективного максимума применён", r["ok"] is True and tank["hp"] == 0, r)
tank2 = player(stats={"СИЛ": 10, "ЛОВ": 16, "ТЕЛ": 16, "ИНТ": 10, "МДР": 10, "ХАР": 8},
               max_hp=10, hp=12)
r = S.apply_hp(tank2, -11)
check("лечение/урон считают от 13", tank2["hp"] == 1 and r["max_hp"] == 13,
      (tank2["hp"], r["max_hp"]))
r = S.apply_hp(tank2, -50)
check("страховка от выброса жива: дельта больше эффективного максимума отклонена",
      r["ok"] is False and r["reason"] == "hp_too_big" and tank2["hp"] == 1, r)
r = S.set_hp(player(max_hp=10, stats={"СИЛ": 18, "ЛОВ": 10, "ТЕЛ": 18, "ИНТ": 10,
                                      "МДР": 10, "ХАР": 10}), 99)
check("/hp зажимается эффективным максимумом", r["hp"] == 14, r)

print("\n=== E. зелье лечит по формуле каталога, а кап берёт ЭФФЕКТИВНЫЙ максимум")
# С этапа 22 зелье лечит книжные 2d4+2, а не долю максимума: доля делала зелье тем
# сильнее, чем крепче персонаж, то есть награждала уже сильного. Но проверять здесь надо
# то же, что и раньше — что лечение идёт через apply_hp и упирается в ЭФФЕКТИВНЫЙ
# максимум (база плюс модификатор Телосложения), а не в поле max_hp.
potion_drinker = player(stats={"СИЛ": 10, "ЛОВ": 10, "ТЕЛ": 18, "ИНТ": 10, "МДР": 10,
                               "ХАР": 10}, max_hp=10, hp=6)
potion_drinker["inventory"] = S.clean_inventory(["зелье лечения"])
r = S.use_inventory(potion_drinker, "зелье", roller=lambda sides: sides)
check("формула каталога 2d4+2 на максимуме кубиков даёт 10", r.get("heal") == 10, r)
check("но здоровье упёрлось в эффективный максимум 14 (база 10 + ТЕЛ +4)",
      potion_drinker["hp"] == 14, potion_drinker["hp"])
check("лечение шло через apply_hp: в результате есть отчёт машины состояний",
      r["hp"]["max_hp"] == 14 and r["hp"]["state"] == "alive", r["hp"])


async def scenario():
    print("\n=== F. раунд целиком: детали броска в сообщении и в промпте")
    srv = GameServer("тест")
    srv.state = S.default_state()
    w = W()
    srv.clients[w] = "Аня"
    srv.state["players"]["Аня"] = player(
        stats={"СИЛ": 16, "ЛОВ": 12, "ТЕЛ": 10, "ИНТ": 10, "МДР": 10, "ХАР": 10},
        main_stats=["СИЛ"])
    srv.actions["Аня"] = "вломлюсь в дверь плечом"

    captured = {}
    module = __import__("dnd.server", fromlist=["generate_scene"])
    saved = module.generate_scene
    saved_roll = R.action_roll
    # Кубик фиксированный: проверяем ПРОВОДКУ деталей, а не удачу.
    R.action_roll = lambda actor, text, rng=None: {
        "roll": 14, "code": "СИЛ", "mod": 5, "total": 19}
    srv.actions["Аня"] = "вломлюсь в дверь плечом"

    async def fake(state, actions, rolls, model=None, secret=(), roll_details=None, thinking_budget=0, role=None):
        captured["rolls"] = dict(rolls)
        captured["details"] = json.loads(json.dumps(roll_details or {}))
        from dnd.parse import parse_scene
        return parse_scene("### ВСЕМ\nДверь поддаётся.", list(state["players"])), None, "модель"

    module.generate_scene = fake
    try:
        await srv.resolve_round()
    finally:
        module.generate_scene = saved
        R.action_roll = saved_roll

    detail = captured["details"]["Аня"]
    check("в генератор уехали детали: кубик, код, модификатор, итог",
          detail == {"roll": 14, "code": "СИЛ", "mod": 5, "total": 19}, captured["details"])
    total = captured["rolls"]["Аня"]
    check("итог = кубик + модификатор", total == 19, captured["rolls"])

    built = P.build(srv.state, {"Аня": "вломлюсь в дверь плечом"},
                    {"Аня": total}, roll_details=captured["details"])[0]
    check("промпт показывает состав итога",
          "(d20=14 СИЛ+5, итог 19)" in built, built[-400:])
    plain = P.build(srv.state, {"Аня": "иду"}, {"Аня": 9})[0]
    check("без деталей строка прежняя: (d20=9)", "(d20=9)" in plain, plain[-200:])

    rolls_msg = w.of("rolls")[-1]
    check("игрокам ушли итоги", rolls_msg["rolls"]["Аня"] == 19, rolls_msg)
    check("и детали рядом для разбора в журнале",
          rolls_msg["details"]["Аня"]["code"] == "СИЛ", rolls_msg)
    check("и детали рядом для разбора в журнале",
          rolls_msg["details"]["Аня"]["code"] == "СИЛ", rolls_msg)


asyncio.run(scenario())

print("\n=== G. клиент: разбор броска в журнале и КД в карточке")
os.environ["DND_CLIENT_SETTINGS"] = os.path.join(TMP, "cs16.json")
import tkinter as tk  # noqa: E402

from ui.client import DndClient  # noqa: E402

root = tk.Tk()
root.withdraw()
client = DndClient(root)
client.handle({"type": "rolls", "rolls": {"Аня": 17},
               "details": {"Аня": {"roll": 14, "code": "СИЛ", "mod": 3}}})
check("журнал показывает состав броска",
      "Аня d20=14+3 (СИЛ)=17" in client.log.get("1.0", "end"),
      client.log.get("1.0", "end"))
client.handle({"type": "state", "state": {
    "round": 2, "scene_type": "бой", "place": "", "story": "", "premise": "",
    "knowledge": [], "private": "",
    "players": {"Аня": dict(player(), ac=13)}}})
texts = []
def walk(widget):
    for child in widget.winfo_children():
        if isinstance(child, tk.Label):
            texts.append(str(child.cget("text")))
        walk(child)
walk(client.players)
check("КД виден в карточке игрока", any("КД 13" in t for t in texts), texts)
client.handle({"type": "state", "state": {
    "round": 3, "scene_type": "покой", "place": "", "story": "", "premise": "",
    "knowledge": [], "private": "",
    "players": {"Аня": player()}}})
texts.clear()
walk(client.players)
check("без КД поле не рисуется", not any("КД" in t for t in texts), texts)
root.destroy()

print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("этап 16: характеристики влияют на броски и статы")
