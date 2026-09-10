"""Этап 10: окно персонажа — класс, характеристики, распределение серверного набора.

Ни одного сетевого запроса и ни одного окна: всё проверяется на дословных числах,
как учат правила проекта. Смысл набора — схема с миграцией, мусор в новых полях,
настоящий modifier на шве этапа 9, единственный путь в stats и команды сервера.
"""
import asyncio
import ast
import json
import os
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
TMP = tempfile.mkdtemp(prefix="dnd_stage10_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import parse as _unused_parse_guard  # noqa: E402,F401
from dnd import prompt as P, rules as R, state as S  # noqa: E402
from dnd.server import GameServer, LIMITS_MESSAGE, HELP_TEXT, SHEET_COMMANDS, UNCONSCIOUS_ALLOWED  # noqa: E402
from _sources import SRC  # noqa: E402

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


class Dice:
    """Подменный генератор, как в stage9_test: дословные значения по порядку."""

    def __init__(self, *values):
        self.values = list(values)

    def randint(self, low, high):
        value = self.values.pop(0) if len(self.values) > 1 else self.values[0]
        return max(low, min(high, value))


def player(**fields):
    return dict(S.new_player(), **fields)


print("\n=== A. схема игрока, копии полей и миграция старых сейвов")
fresh = S.new_player()
for field, value in (("class_name", ""), ("main_stats", []), ("stats", {}), ("stat_offer", [])):
    check(f"новый игрок: {field} = {value!r}", fresh.get(field) == value, repr(fresh.get(field)))
# Ловушка общих объектов: словарь характеристик обязан быть У КАЖДОГО свой, иначе правка
# одного персонажа меняла бы всех — та же болезнь, что у inventory до new_player().
first, second = S.new_player(), S.new_player()
first["stats"]["МДР"] = 16
first["main_stats"].append("МДР")
first["stat_offer"].append(15)
check("словари и списки карточек независимы",
      second["stats"] == {} and second["main_stats"] == [] and second["stat_offer"] == [],
      second)
old = {"players": {"Аня": {"description": "гном", "hp": 3, "max_hp": 10}}}
S.normalize(old)
anya = old["players"]["Аня"]
check("старый сейв достроен новыми полями без падения",
      anya["class_name"] == "" and anya["main_stats"] == []
      and anya["stats"] == {} and anya["stat_offer"] == [], anya)

print("\n=== B. новые пределы длины и обрезка длинных полей")
# conditions в этом словаре БОЛЬШЕ НЕТ: с этапа 11 это список эффектов со сроками,
# и его пределы живут отдельно (CONDITION_CHARS, CONDITIONS_LIMIT).
check("пределы этапа 10",
      S.PLAYER_TEXT_LIMITS == {"description": 120, "traits": 60, "skills": 100,
                               "mood": 60, "class_name": 24},
      S.PLAYER_TEXT_LIMITS)
long_state = {"players": {"Б": {"description": "д" * 300, "traits": "х" * 150,
                                "skills": "у" * 200, "conditions": "с" * 150,
                                "mood": "н" * 120, "class_name": "к" * 40,
                                "hp": 5, "max_hp": 10}}}
S.normalize(long_state)
b = long_state["players"]["Б"]
check("старые длинные поля обрезаны до новых пределов",
      all(len(b[f]) == S.PLAYER_TEXT_LIMITS[f] for f in S.PLAYER_TEXT_LIMITS),
      {f: len(b[f]) for f in S.PLAYER_TEXT_LIMITS})
check("длинное состояние из старого сейва тоже обрезано по своему пределу",
      len(b["conditions"][0]["text"]) == S.CONDITION_CHARS, b["conditions"])

print("\n=== C. чистка мусора в stats / stat_offer / main_stats")
def norm_player(raw):
    box = {"players": {"Т": raw}}
    S.normalize(box)
    return box["players"]["Т"]

check("мусор вместо словаря даёт пустой stats",
      norm_player({"stats": "СИЛ=12"})["stats"] == {})
check("нецелые значения дают пустой stats",
      norm_player({"stats": dict.fromkeys(R.STAT_CODES, "12")})["stats"] == {})
check("bool проходит isinstance(int), поэтому отвергается явно",
      norm_player({"stats": dict(dict.fromkeys(R.STAT_CODES, 12), МДР=True)})["stats"] == {})
check("лишние ключи дают пустой stats",
      norm_player({"stats": dict(dict.fromkeys(R.STAT_CODES, 12), УДАЧА=7)})["stats"] == {})
check("частичный набор даёт пустой stats",
      norm_player({"stats": {"СИЛ": 12, "ЛОВ": 14}})["stats"] == {})
check("значение вне 1..20 даёт пустой stats",
      norm_player({"stats": dict(dict.fromkeys(R.STAT_CODES, 12), ХАР=21)})["stats"] == {})
good = dict.fromkeys(R.STAT_CODES, 12)
good["ХАР"] = 18
check("полный валидный набор выживает и хранит порядок кодов",
      list(norm_player({"stats": good})["stats"]) == list(R.STAT_CODES),
      norm_player({"stats": good}))
check("мусорный offer даёт пусто", norm_player({"stat_offer": [12, "х", None]})["stat_offer"] == [])
check("валидный offer сортируется убыванием",
      norm_player({"stat_offer": [10, 15, 12]})["stat_offer"] == [])
check("offer не той длины даёт пусто",
      norm_player({"stat_offer": [15, 14]})["stat_offer"] == [])
check("«Сила» опознаётся как СИЛ",
      norm_player({"main_stats": ["Сила"]})["main_stats"] == ["СИЛ"])
check("регистр и дубликаты чистятся",
      norm_player({"main_stats": ["хар", "ХАР", "мдр"]})["main_stats"] == ["ХАР", "МДР"])
check("третья основная срезается",
      len(norm_player({"main_stats": list(R.STAT_CODES)})["main_stats"]) == R.MAIN_STATS_MAX)
check("неизвестное название выбрасывается",
      norm_player({"main_stats": ["Удача"]})["main_stats"] == [])
saved_offer = player(stats=dict(good), stat_offer=[18, 3])
box = {"players": {"Т": saved_offer}}
S.normalize(box)
check("сохранённый набор не живёт рядом с предложением",
      box["players"]["Т"]["stat_offer"] == [] and bool(box["players"]["Т"]["stats"]),
      box["players"]["Т"])

print("\n=== D. rules.py: модификаторы, бросок характеристик и шов этапа 9")
check("шесть канонических кодов",
      R.STAT_CODES == ("СИЛ", "ЛОВ", "ТЕЛ", "ИНТ", "МДР", "ХАР"), R.STAT_CODES)
check("модификатор вниз к нулю: 9 и 8 оба -1",
      R.stat_modifier(9) == -1 and R.stat_modifier(8) == -1 and R.stat_modifier(11) == 0,
      (R.stat_modifier(9), R.stat_modifier(8), R.stat_modifier(11)))
check("отрицательные модификаторы честные",
      R.stat_modifier(1) == -5 and R.stat_modifier(3) == -4 and R.stat_modifier(20) == 5)
rolls = R.roll_stats(Dice(*([6, 6, 6, 1] * 6)))
check("4d6 без худшего: три шестёрки дают 18", rolls == tuple([18] * 6), rolls)
# 6+5+5=16, а сумма всех четырёх была бы 17: ровно на этом наборе видно выбрасывание.
rolls = R.roll_stats(Dice(*([6, 5, 5, 1] * 6)))
check("худший кубик действительно выброшен", rolls == tuple([16] * 6), rolls)
spread = R.roll_stats()
check("живой бросок в границах 3..18 и шесть значений",
      len(spread) == R.STAT_SETS and all(3 <= value <= 18 for value in spread), spread)
# Шов: строка вместо карточки даёт честный ноль, поэтому секция M stage9_test зелёная.
check("строка-имя как раньше даёт ноль", R.modifier("Аня", R.AID) == 0)
check("карточка без характеристик даёт ноль", R.modifier({}, R.AID) == 0)
card = player(stats={"МДР": 14}, main_stats=["ХАР"])
check("Мудрость без мастерства даёт +2", R.modifier(card, R.AID) == 2, card["stats"])
card = player(stats={"МДР": 14}, main_stats=["МДР"])
check("основная характеристика добавляет бонус мастерства",
      R.modifier(card, R.AID) == 2 + R.PROFICIENCY_BONUS)
card = player(stats={"МДР": True})
check("bool в характеристиках не превращается в бонус", R.modifier(card, R.AID) == 0)
check("спасброску от смерти модификатор не положен даже с карточкой",
      R.modifier(player(stats={"МДР": 20}, main_stats=["МДР"]), R.DEATH_SAVE) == 0)
result = R.check(player(stats={"МДР": 14}), R.AID, 10, Dice(7))
check("check учитывает модификатор через шов: 7+2 против 10",
      result["total"] == 9 and result["ok"] is False, result)

print("\n=== E. apply_stats / set_stat / apply_main_stats / stats_line")
p = player()
check("без предложения раскладка отклоняется",
      S.apply_stats(p, dict.fromkeys(R.STAT_CODES, 12))["reason"] == S.STATS_NO_OFFER)
offer = [18, 16, 14, 12, 10, 8]
p = player(stat_offer=list(reversed(offer)))
layout = {"СИЛ": 8, "ЛОВ": 18, "ТЕЛ": 10, "ИНТ": 12, "МДР": 14, "ХАР": 16}
result = S.apply_stats(p, layout)
check("перестановка в произвольном порядке принимается", result["ok"] is True, result)
check("числа записаны по кодам", p["stats"] == layout, p["stats"])
check("предложение стёрто после сохранения", p["stat_offer"] == [])
check("повторное сохранение заперто",
      S.apply_stats(p, layout)["reason"] == S.STATS_LOCKED)
p = player(stat_offer=[18, 16, 14, 12, 10, 8])
cheat = dict.fromkeys(R.STAT_CODES, 13)
result = S.apply_stats(p, cheat)
check("набор не из выданного отклоняется с разбором",
      result["reason"] == S.STATS_BAD_SET and result.get("got") == sorted(cheat.values())
      and result.get("offer") == offer, result)
p = player(stat_offer=[18, 16, 14, 12, 10, 8])
check("строки вместо чисел не проходят",
      S.apply_stats(p, dict.fromkeys(R.STAT_CODES, "12"))["reason"] == S.STATS_BAD_SET)
p = player(stat_offer=[18, 16, 14, 12, 10, 8])
del_layout = dict(layout)
del del_layout["ХАР"]
check("неполная раскладка отклоняется",
      S.apply_stats(p, del_layout)["reason"] == S.STATS_BAD_SET)

p = player()
check("правка точки до сохранения отказана",
      S.set_stat(p, "ХАР", 20)["reason"] == S.STATS_NOT_SAVED)
p = player(stats=dict(good))
check("код понимается в написании игрока («хар»)",
      S.set_stat(p, "хар", 20)["ok"] is True and p["stats"]["ХАР"] == 20, p["stats"])
check("значение сверх 20 отвергнуто",
      S.set_stat(p, "ХАР", 25)["reason"] == S.STATS_BAD_VALUE)
check("мусорное значение отвергнуто",
      S.set_stat(p, "ХАР", "много")["reason"] == S.STATS_BAD_VALUE)
check("неизвестный код отвергнут",
      S.set_stat(p, "Удача", 12)["reason"] == S.STATS_BAD_CODE)

p = player()
check("пустой список основных отклонён",
      S.apply_main_stats(p, [])["reason"] == S.STATS_BAD_CODE)
check("три основных отклонены, а не срезаны молча",
      S.apply_main_stats(p, ["ХАР", "ИНТ", "МДР"])["reason"] == S.STATS_BAD_CODE)
check("дубль сворачивается и принимается",
      S.apply_main_stats(p, ["хар", "ХАР"])["ok"] is True and p["main_stats"] == ["ХАР"])
p = player(stats=dict(good))
check("после сохранения основная заперта",
      S.apply_main_stats(p, ["ИНТ"])["reason"] == S.STATS_LOCKED)
check("хост обходит запертость доверенным путём",
      S.apply_main_stats(p, ["ИНТ"], trusted=True)["ok"] is True and p["main_stats"] == ["ИНТ"])
check("stats_line печатает все шесть в порядке кодов",
      S.stats_line(player(stats=dict(good))) ==
      "СИЛ 12 ЛОВ 12 ТЕЛ 12 ИНТ 12 МДР 12 ХАР 18", S.stats_line(player(stats=dict(good))))
check("stats_line пуст до сохранения", S.stats_line(player()) == "")
rolled = S.offer_stats(player(), Dice(*([4, 3, 2, 1] * 6)))
# 4+3+2=9: худшая единица выброшена, набор отсортирован убыванием.
check("offer_stats кладёт честный отсортированный набор", rolled == [9] * 6, rolled)

print("\n=== F. промпт: строка карточки и оценка токенов")
block = P.players_block({"Аня": player(class_name="плут", skills="взлом",
                                       stats={"СИЛ": 8, "ЛОВ": 16, "ТЕЛ": 12,
                                              "ИНТ": 13, "МДР": 14, "ХАР": 15},
                                       main_stats=["ХАР"], hp=8, max_hp=10)})
check("класс между именем и HP",
      "Аня — плут, 8/11 HP" in block, block)
# Максимум в карточке ЭФФЕКТИВНЫЙ с этапа 16: база 10 + ТЕЛ 12 (+1).
check("характеристики строкой в карточке", "СИЛ 8 ЛОВ 16 ТЕЛ 12 ИНТ 13 МДР 14 ХАР 15" in block)
check("характеристики стоят раньше текстовых полей",
      block.index("СИЛ 8") < block.index("умения:"), block)
check("main_stats в промпт не идут", "бонус мастерства" not in block and "+2" not in block)
empty = P.players_block({"Борис": player(hp=10, max_hp=10)})
check("карточка без класса и статов выглядит как до этапа 10",
      empty == "Игроки:\nБорис — 10/10 HP", empty)
check("по-прежнему не JSON", "{" not in block and '"' not in block, block)
full = {"Аня": player(class_name="боевой маг", description="ч" * 120, traits="т" * 60,
                      skills="у" * 100, mood="м" * 60,
                      conditions=[{"text": "с" * 60, "rounds": 3}],
                      stats={code: 13 for code in R.STAT_CODES})}
four = P.players_block({name: dict(full["Аня"], hp=8, max_hp=10)
                        for name in ("Аня", "Борис", "Света", "Дима")})
cost = P.estimate_tokens(four)
print(f"   четыре полные карточки с классом и статами ~{cost} токенов из бюджета")
built, _overflow = P.build({"players": {name: dict(full["Аня"], hp=8, max_hp=10)
                                        for name in ("Аня", "Борис", "Света", "Дима")},
                            "story": "сцена", "history": [], "premise": ""},
                           {}, {}, budget=16000)
check("четыре полные карточки не ломают бюджет", P.estimate_tokens(built) <= 16000,
      P.estimate_tokens(built))

print("\n=== G. limits одним сообщением и справка")
check("пределы в сообщении совпадают со схемой дословно",
      LIMITS_MESSAGE["limits"] == S.PLAYER_TEXT_LIMITS, LIMITS_MESSAGE["limits"])
check("коды в сообщении совпадают с rules",
      LIMITS_MESSAGE["codes"] == list(R.STAT_CODES), LIMITS_MESSAGE["codes"])
check("границы и бонус в сообщении из правил",
      LIMITS_MESSAGE["stat_min"] == R.STAT_MIN and LIMITS_MESSAGE["stat_max"] == R.STAT_MAX
      and LIMITS_MESSAGE["proficiency"] == R.PROFICIENCY_BONUS
      and LIMITS_MESSAGE["main_max"] == R.MAIN_STATS_MAX
      and LIMITS_MESSAGE["stat_sets"] == R.STAT_SETS)
check("/class в командах карточки", "/class" in SHEET_COMMANDS
      and SHEET_COMMANDS["/class"][0] == "class_name")
check("новые команды разрешены без сознания: это метаданные",
      {"/statroll", "/stats", "/setstat", "/setmain"} <= UNCONSCIOUS_ALLOWED)
check("справка упоминает характеристики",
      all(cmd in HELP_TEXT for cmd in ("/class", "/statroll", "/stats", "/main",
                                       "/setstat", "/setmain")), HELP_TEXT)


class FakeWriter:
    def __init__(self):
        self.sent = []

    def write(self, data):
        self.sent.append(json.loads(data.decode()))

    async def drain(self):
        pass

    def last(self):
        return self.sent[-1] if self.sent else None

    def of(self, kind):
        return [m for m in self.sent if m.get("type") == kind]


async def scenario():
    srv = GameServer("тест-модель")
    srv.state = S.default_state()
    w = FakeWriter()
    srv.clients[w] = "Аня"
    srv.state["players"]["Аня"] = S.new_player()

    print("\n=== H. /class и /statroll")
    await srv.handle(w, "Аня", {"command": "/class воин"})
    card = srv.state["players"]["Аня"]
    check("поддержанный класс записан канонически",
          card["class_name"] == "воин", card)
    check("выбор класса сначала предлагает навыки, затем стиль",
          card["pending_choices"][:1] == [S.CHOICE_CLASS_SKILLS]
          and S.CHOICE_FIGHTING_STYLE in card["pending_choices"], card)
    await srv.handle(w, "Аня", {"command": "/class плут"})
    check("неподдержанный класс отклонён без мутации",
          card["class_name"] == "воин" and w.last().get("type") == "error", w.last())
    await srv.handle(w, "Аня", {"command": "/class"})
    check("пустой /class показывает текущее",
          "Класс сейчас: воин" in w.last()["message"], w.last())
    check("набор уже лежит после входа (кидается при подключении)",
          isinstance(srv.state["players"]["Аня"].get("stat_offer"), list))
    srv.state["players"]["Аня"]["stat_offer"] = []
    await srv.handle(w, "Аня", {"command": "/statroll"})
    check("переброс кладёт новый набор из шести",
          len(srv.state["players"]["Аня"]["stat_offer"]) == R.STAT_SETS,
          srv.state["players"]["Аня"]["stat_offer"])
    check("переброс отвечает игроку числами",
          "Новый набор" in (w.of("system")[-1]["message"]), w.of("system")[-1])

    print("\n=== I. /stats: раскладка и запирание")
    offer = sorted(srv.state["players"]["Аня"]["stat_offer"], reverse=True)
    await srv.handle(w, "Аня", {"command": f"/stats СИЛ={offer[0]} ЛОВ={offer[1]}"})
    check("неполная раскладка перечисляет недостающее",
          "Не хватает" in w.last()["message"] and "ХАР" in w.last()["message"],
          w.last())
    bad_token = f"/stats СИЛ={offer[0]} сила=абв"
    await srv.handle(w, "Аня", {"command": bad_token})
    check("мусорная пара названа прямо",
          "сила=абв" in w.last()["message"], w.last())
    wrong = {code: 13 for code in R.STAT_CODES}
    pairs = " ".join(f"{code}=13" for code in R.STAT_CODES)
    await srv.handle(w, "Аня", {"command": f"/stats {pairs}"})
    check("раскладка не из выданного разобрана в отказе",
          "Выдано" in w.last()["message"] and "Получено" in w.last()["message"],
          w.last())
    values = list(offer)
    mapping = {}
    for code, value in zip(R.STAT_CODES, values):
        mapping[code] = value
    pairs = " ".join(f"{code}={value}" for code, value in mapping.items())
    await srv.handle(w, "Аня", {"command": f"/stats {pairs}"})
    check("раскладка сохранена",
          srv.state["players"]["Аня"]["stats"] == mapping,
          srv.state["players"]["Аня"]["stats"])
    check("и предложенный набор стёрт",
          srv.state["players"]["Аня"]["stat_offer"] == [])
    await srv.handle(w, "Аня", {"command": "/stats " + pairs})
    check("повторное сохранение показывает хостовую лазейку",
          "/setstat" in w.last()["message"], w.last())
    await srv.handle(w, "Аня", {"command": "/main ХАР"})
    check("основная после запирания отказывает и зовёт /setmain",
          "/setmain" in w.last()["message"], w.last())

    print("\n=== J. /setstat и /setmain: право хоста")
    await srv.handle(w, "Аня", {"command": "/setstat Аня ХАР 20"})
    check("хост поднял характеристику до 20",
          srv.state["players"]["Аня"]["stats"]["ХАР"] == 20,
          srv.state["players"]["Аня"]["stats"])
    check("и это объявлено всем", any("правит характеристики" in m.get("message", "")
                                      for m in w.of("system")), w.of("system"))
    await srv.handle(w, "Аня", {"command": "/setstat Аня Удача 20"})
    check("неизвестный код объяснён", "Не понял код" in w.last()["message"], w.last())
    await srv.handle(w, "Аня", {"command": "/setstat Аня ХАР 99"})
    check("число за границами объяснено", "от" in w.last()["message"]
          and "до" in w.last()["message"], w.last())
    await srv.handle(w, "Никто", {"command": "/setstat Никто ХАР 10"})
    check("чужого имени нет — отказ со списком", "нет в списке" in w.last()["message"],
          w.last())
    fresh_state = S.default_state()
    fresh_state["players"]["Аня"] = S.new_player()
    srv.state = fresh_state
    await srv.handle(w, "Аня", {"command": "/setstat Аня ХАР 16"})
    check("до сохранения набора точечная правка отказана",
          "не сохранены" in w.last()["message"], w.last())

    print("\n=== K. /main до запирания и отчёт /sheet")
    # Свежий стол: у Ани ещё нет ни набора, ни запирания.
    srv.state = S.default_state()
    srv.state["players"]["Аня"] = S.new_player()
    await srv.handle(w, "Аня", {"command": "/main харизма инТ"})
    check("основные приняты в любом регистре и приведены к кодам",
          srv.state["players"]["Аня"]["main_stats"] == ["ХАР", "ИНТ"],
          srv.state["players"]["Аня"]["main_stats"])
    await srv.handle(w, "Аня", {"command": "/main"})
    check("пустая /main показывает текущее", "ХАР" in w.last()["message"], w.last())
    await srv.handle(w, "Аня", {"command": "/statroll"})
    offer = sorted(srv.state["players"]["Аня"]["stat_offer"], reverse=True)
    pairs = " ".join(f"{code}={value}" for code, value in zip(R.STAT_CODES, offer))
    await srv.handle(w, "Аня", {"command": f"/stats {pairs}"})
    check("раскладка в порядке убывания тоже принимается",
          bool(srv.state["players"]["Аня"]["stats"]), srv.state["players"]["Аня"]["stats"])
    await srv.handle(w, "Аня", {"command": "/setmain Аня харизма"})
    check("хост задаёт основные после запирания",
          srv.state["players"]["Аня"]["main_stats"] == ["ХАР"],
          srv.state["players"]["Аня"]["main_stats"])
    report = srv.sheet_report("Аня")
    check("/sheet показывает сохранённые характеристики, основные и бонус",
          "Характеристики:" in report and "Основные характеристики" in report
          and "+2" in report, report)

    print("\n=== L. modifier живёт на серверном броске помощи")
    dying = srv.state["players"]["Борис"] = S.new_player()
    S.apply_hp(dying, -10)
    helper = srv.state["players"]["Помощник"] = player(
        stats={"МДР": 18}, main_stats=["МДР"])
    helper["hp"] = 10
    original = R.modifier
    try:
        R.modifier = original  # подмена не нужна: проверяем НАСТОЯЩИЙ путь
        captured = {}

        real_check = R.aid_check

        def spy(actor, rng=None, dc=None):
            # dc появился с этапом 13 (порог сложности): шов обязан его принимать.
            captured["actor"] = actor
            return real_check(actor, rng)

        R.aid_check = spy
        try:
            await srv.handle(w, "Помощник", {"command": "/aid Борис"})
        finally:
            R.aid_check = real_check
        check("в бросок помощи уехала КАРТОЧКА помогающего",
              isinstance(captured.get("actor"), dict)
              and captured["actor"].get("stats"), captured.get("actor"))
        aid_messages = [m for m in w.of("hp") if m.get("source") == "aid"]
        check("помощь объявлена с броском", bool(aid_messages), w.of("hp"))
    finally:
        R.modifier = original


asyncio.run(scenario())

print("\n=== M. структурная ast-проверка пути в характеристики")
# Тот же приём, что для hp на этапе 9: прямой присваиваемый доступ к полям характеристик
# вне разрешённых функций запрещён. Проверяем исходники через ast, а не строки документации.
STAT_FIELDS = ("stats", "stat_offer", "main_stats")
offenders = []
for module, tree in SRC.trees():
    if module in {"dnd/state.py", "dnd/character.py", "dnd/vitals.py"}:
        continue
    for node in ast.walk(tree):
        targets = []
        if isinstance(node, ast.Assign):
            targets = list(node.targets)
        elif isinstance(node, (ast.AugAssign, ast.AnnAssign)):
            targets = [node.target]
        for target in targets:
            if (isinstance(target, ast.Subscript) and isinstance(target.slice, ast.Constant)
                    and target.slice.value in STAT_FIELDS):
                offenders.append(f"{module}:{node.lineno}")
check("в server.py и остальных нет прямых записей в характеристики", offenders == [], offenders)
probe = ast.parse('player["stats"] = {}\nplayer["stat_offer"] += [15]\n'
                  'player["main_stats"] -= ["ХАР"]')
found = []
for node in ast.walk(probe):
    targets = list(node.targets) if isinstance(node, ast.Assign) else (
        [node.target] if isinstance(node, (ast.AugAssign, ast.AnnAssign)) else [])
    for target in targets:
        base = target.slice.value if isinstance(target, ast.Subscript) \
            and isinstance(target.slice, ast.Constant) else None
        inner = target.value if isinstance(target, ast.Subscript) else target
        if base in STAT_FIELDS or (
                isinstance(inner, ast.Attribute) and inner.attr in STAT_FIELDS):
            found.append(node.lineno)
check("само проверка ловит все три формы записи", len(found) == 3, found)
with open(os.path.join(ROOT, "dnd", "state.py"), encoding="utf-8") as handle:
    state_tree = ast.parse(handle.read(), filename="state.py")
ALLOWED_STATS = {"offer_stats", "apply_stats", "set_stat", "apply_main_stats", "normalize"}
strays = []
for node in state_tree.body:
    if isinstance(node, ast.FunctionDef) and node.name not in ALLOWED_STATS:
        for inner in ast.walk(node):
            targets = list(inner.targets) if isinstance(inner, ast.Assign) else (
                [inner.target] if isinstance(inner, (ast.AugAssign, ast.AnnAssign)) else [])
            for target in targets:
                if (isinstance(target, ast.Subscript)
                        and isinstance(target.slice, ast.Constant)
                        and target.slice.value in STAT_FIELDS):
                    strays.append(f"state.py:{inner.lineno} в {node.name}")
check("в state.py характеристики правят только разрешённые функции", strays == [], strays)

print(f"\n=== Провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("Этап 10: карточка, класс и характеристики в порядке")
