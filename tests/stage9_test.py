"""Этап 9: смерть по правилам DnD 5e. Машина состояний, спасброски, /aid, маркер ХП.

Ни одного сетевого запроса: кубик подменяется, разбор проверяется на дословных текстах.
Смысл набора — покрыть ВСЕ переходы машины состояний, включая натуральные 20 и 1.
"""
import asyncio
import ast
import json
import os
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="dnd_stage9_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import parse as PA, prompt as P, rules as R, state as S  # noqa: E402
from dnd.parse import parse_scene  # noqa: E402
from dnd.server import GameServer  # noqa: E402

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


class Dice:
    """Подменный генератор: выдаёт заранее заданные броски по порядку.

    Нужен потому, что машину состояний надо проверять на дословных числах (20, 1, 10, 9),
    а не на том, что выпало. Последнее значение повторяется, чтобы тест не падал
    с IndexError, если код кинет кубик на один раз больше ожидаемого, — такой промах
    должен ловиться проверкой состояния, а не исключением в служебном классе.
    """

    def __init__(self, *values):
        self.values = list(values)
        self.used = []

    def randint(self, low, high):
        value = self.values.pop(0) if len(self.values) > 1 else self.values[0]
        self.used.append(value)
        return max(low, min(high, value))


def player(hp=10, max_hp=10, **fields):
    return dict(S.new_player(), hp=hp, max_hp=max_hp, **fields)


def brief(person):
    """Короткая сводка состояния для вывода при провале."""
    return (f"hp={person['hp']} {S.state_of(person)} "
            f"+{person['death_successes']}/-{person['death_failures']}")


print("\n=== A. схема игрока и миграция старых сейвов")
fresh = S.new_player()
for field, value in (("death_successes", 0), ("death_failures", 0), ("dead", False)):
    check(f"новый игрок: {field} = {value!r}", fresh.get(field) == value, fresh.get(field))
check("поля stable в схеме больше нет: состояния «жив, но не играет» не существует",
      "stable" not in fresh, sorted(fresh))
old = {"players": {"Аня": {"description": "гном", "hp": 3, "max_hp": 10}}}
S.normalize(old)
migrated = old["players"]["Аня"]
check("старый сейв достроен без падения",
      all(field in migrated for field in ("death_successes", "death_failures", "dead")), migrated)
check("и достроен как «жив»", S.state_of(migrated) == S.ALIVE, brief(migrated))
check("описание из старого сейва не потеряно", migrated["description"] == "гном")

# Главная миграция этапа 11: персонаж, лежавший «стабилизированным», поднимается на ноги.
# Ровно этот случай сломал живую партию — два игрока с hp=0 и stable=True не могли ни
# действовать, ни встать, и четыре раунда ушли в пустые сцены.
stuck = {"players": {"Аня": {"hp": 0, "max_hp": 10, "stable": True}}}
S.normalize(stuck)
raised = stuck["players"]["Аня"]
check("стабилизированный из старого сейва встал на ноги",
      raised["hp"] == S.STABILIZE_HP and S.state_of(raised) == S.ALIVE, brief(raised))
check("и может действовать", S.can_act(raised) is True)
check("устаревшее поле убрано из сейва, чтобы не поднимать его дважды",
      "stable" not in raised, sorted(raised))

# Противоречия в сейве не должны быть неотличимы от нормы: state_of посчитал бы по ним
# состояние, которого не бывает.
broken = {"players": {"Аня": {"hp": 7, "max_hp": 10, "dead": True,
                             "death_failures": 3, "death_successes": 2}}}
S.normalize(broken)
fixed = broken["players"]["Аня"]
check("hp>0 отменяет dead", S.state_of(fixed) == S.ALIVE, brief(fixed))
check("и счётчики обнулены", fixed["death_successes"] == 0 and fixed["death_failures"] == 0,
      brief(fixed))
# Обратная сторона: три провала без флага dead — это всё-таки смерть.
counted = {"players": {"Аня": {"hp": 0, "max_hp": 10, "death_failures": 3}}}
S.normalize(counted)
check("три провала без флага dead считаются смертью",
      S.state_of(counted["players"]["Аня"]) == S.DEAD, brief(counted["players"]["Аня"]))
counted = {"players": {"Аня": {"hp": 0, "max_hp": 10, "death_successes": 3}}}
S.normalize(counted)
check("три успеха в сейве тоже поднимают на ноги",
      S.state_of(counted["players"]["Аня"]) == S.ALIVE
      and counted["players"]["Аня"]["hp"] == S.STABILIZE_HP,
      brief(counted["players"]["Аня"]))
junk = {"players": {"Аня": {"hp": 0, "max_hp": 10, "death_failures": "много",
                            "death_successes": None, "stable": "да", "dead": 0}}}
S.normalize(junk)
check("мусор в счётчиках не роняет normalize",
      isinstance(junk["players"]["Аня"]["death_failures"], int), junk["players"]["Аня"])
huge = {"players": {"Аня": {"hp": 0, "max_hp": 10, "death_failures": 99}}}
S.normalize(huge)
check("счётчик выше порога зажат",
      huge["players"]["Аня"]["death_failures"] == R.DEATH_FAILS_NEEDED,
      huge["players"]["Аня"]["death_failures"])

print("\n=== B. ноль ХП — не смерть, а состояние «при смерти»")
anya = player()
result = S.apply_hp(anya, -10)
check("падение до нуля даёт dying", S.state_of(anya) == S.DYING, brief(anya))
check("персонаж НЕ мёртв", anya["dead"] is False, brief(anya))
check("переход состояния в результате", result["was_state"] == S.ALIVE
      and result["state"] == S.DYING, result)
check("счётчики начинаются с нуля",
      result["successes"] == 0 and result["failures"] == 0, brief(anya))
check("умирающий не действует", S.can_act(anya) is False)
check("в карточке видно состояние и счётчики",
      "при смерти" in S.condition_line(anya) and "0 из 3" in S.condition_line(anya),
      S.condition_line(anya))
# Урон сверх нуля не уводит здоровье в минус: иначе лечение +2 «поднимало» бы до -3.
deep = player(hp=2)
S.apply_hp(deep, -2)
check("здоровье не уходит ниже нуля", deep["hp"] == 0, brief(deep))

print("\n=== C. спасброски: три успеха поднимают на ноги")
anya = player(hp=0)
for number, roll in enumerate((14, 10, 19), 1):
    result = S.apply_death_save(anya, roll)
    check(f"успех {number} засчитан (d20={roll})", result["ok"] and result["roll"] == roll,
          result)
# Раньше три успеха давали состояние «стабилизирован, без сознания» на нуле ХП, из которого
# не было выхода ни у игрока, ни у отряда. Теперь исход — подъём: персонаж снова играет.
check("три успеха вернули в игру", S.state_of(anya) == S.ALIVE, brief(anya))
check("поднялся ровно на STABILIZE_HP", anya["hp"] == S.STABILIZE_HP, brief(anya))
check("счётчики сброшены", anya["death_successes"] == 0 and anya["death_failures"] == 0,
      brief(anya))
check("и он снова действует", S.can_act(anya) is True)
check("спасброски прекратились",
      S.apply_death_save(anya, 3)["reason"] == S.HP_NOT_DYING, brief(anya))
check("в карточке больше нечего писать про сознание",
      S.condition_line(anya) == "", S.condition_line(anya))
check("подъём отражён дельтой", result["delta"] == S.STABILIZE_HP, result)
check("и переходом состояния",
      result["was_state"] == S.DYING and result["state"] == S.ALIVE, result)

print("\n=== D. спасброски: три провала убивают")
anya = player(hp=0)
for roll in (9, 2):
    S.apply_death_save(anya, roll)
check("после двух провалов ещё жив", S.state_of(anya) == S.DYING, brief(anya))
S.apply_death_save(anya, 5)
check("третий провал убивает", S.state_of(anya) == S.DEAD, brief(anya))
check("мёртвый не действует", S.can_act(anya) is False)
check("мёртвому спасброски не кидаются",
      S.apply_death_save(anya, 20)["reason"] == S.HP_NOT_DYING, brief(anya))
check("в карточке просто «мёртв»", S.condition_line(anya) == "мёртв", S.condition_line(anya))

print("\n=== E. натуральная 20 и натуральная 1")
anya = player(hp=0)
S.apply_death_save(anya, 9)
result = S.apply_death_save(anya, 20)
check("натуральная 20 поднимает на 1 ХП", anya["hp"] == 1 and S.state_of(anya) == S.ALIVE,
      brief(anya))
check("и сбрасывает накопленный провал", anya["death_failures"] == 0, brief(anya))
check("это отражено в результате как переход",
      result["was_state"] == S.DYING and result["state"] == S.ALIVE, result)
check("поднявшийся снова действует", S.can_act(anya) is True)

anya = player(hp=0)
result = S.apply_death_save(anya, 1)
check("натуральная 1 даёт СРАЗУ два провала", result["failures"] == 2, result)
check("но не убивает с первого раза", S.state_of(anya) == S.DYING, brief(anya))
S.apply_death_save(anya, 7)
check("следующий обычный провал добивает", S.state_of(anya) == S.DEAD, brief(anya))

anya = player(hp=0)
S.apply_death_save(anya, 1)
S.apply_death_save(anya, 1)
check("две натуральные единицы убивают", S.state_of(anya) == S.DEAD, brief(anya))
check("счётчик провалов не растёт выше порога",
      anya["death_failures"] == R.DEATH_FAILS_NEEDED, brief(anya))

print("\n=== F. порог ровно 10, а не 11")
for roll, expect_success in ((10, True), (9, False), (11, True), (2, False)):
    anya = player(hp=0)
    S.apply_death_save(anya, roll)
    got = anya["death_successes"] == 1
    check(f"d20={roll} — {'успех' if expect_success else 'провал'}", got == expect_success,
          brief(anya))

print("\n=== G. смешанная последовательность: подъём именно на третьем успехе")
anya = player(hp=0)
history = []
for roll in (15, 3, 15, 3, 15):
    S.apply_death_save(anya, roll)
    history.append(f"{roll}:{S.state_of(anya)}+{anya['death_successes']}/-{anya['death_failures']}")
check("успехи и провалы копятся независимо", S.state_of(anya) == S.ALIVE, history)
check("два провала не помешали подняться", anya["death_failures"] == 0, history)
check("поднялся на STABILIZE_HP", anya["hp"] == S.STABILIZE_HP, brief(anya))

print("\n=== H. урон по лежащему — автоматический провал")
anya = player(hp=0)
result = S.apply_hp(anya, -3)
check("урон умирающему считается провалом", result["failures"] == 1, result)
check("и помечен как автоматический", result["auto_fail"] is True, result)
check("здоровье осталось нулём", anya["hp"] == 0, brief(anya))
S.apply_hp(anya, -1)
S.apply_hp(anya, -1)
check("три удара по лежащему убивают", S.state_of(anya) == S.DEAD, brief(anya))

# Тот, кого только что подняли спасбросками, стоит на одном ХП: следующий удар снова
# укладывает его при смерти. Это и есть замена «стабилизированного» — он в игре, но на грани.
raised = player(hp=S.STABILIZE_HP)
result = S.apply_hp(raised, -2)
check("удар по поднявшемуся снова кладёт его при смерти",
      S.state_of(raised) == S.DYING, brief(raised))
check("но это НЕ автоматический провал: он был в сознании",
      result["auto_fail"] is False and raised["death_failures"] == 0, result)

print("\n=== I. лечение выводит из состояния целиком")
anya = player(hp=0)
S.apply_death_save(anya, 4)
S.apply_death_save(anya, 14)
result = S.apply_hp(anya, 8)
check("лечение из нуля даёт ровно размер лечения", anya["hp"] == 8, brief(anya))
check("все счётчики сброшены",
      anya["death_successes"] == 0 and anya["death_failures"] == 0, brief(anya))
check("состояние снова alive", S.state_of(anya) == S.ALIVE, brief(anya))
check("переход виден в результате",
      result["was_state"] == S.DYING and result["state"] == S.ALIVE, result)
top = player(hp=8)
S.apply_hp(top, 5)
check("лечение не поднимает выше максимума", top["hp"] == 10, brief(top))

print("\n=== J. права: рассказчик слабее хоста")
dead = player(hp=0, dead=True)
result = S.apply_hp(dead, -2)
check("дельта рассказчика мёртвому отклонена", result["reason"] == S.HP_DEAD, result)
result = S.apply_hp(dead, 5)
check("и лечение от рассказчика мёртвому тоже", result["reason"] == S.HP_DEAD, result)
check("мёртвый остался мёртвым", S.state_of(dead) == S.DEAD, brief(dead))
result = S.set_hp(dead, 6)
check("а хост мёртвого поднимает", S.state_of(dead) == S.ALIVE and dead["hp"] == 6, brief(dead))
check("после подъёма счётчики чистые", dead["death_failures"] == 0, brief(dead))

anya = player()
result = S.apply_hp(anya, -50)
check("дельта больше максимума отклонена", result["reason"] == S.HP_TOO_BIG, result)
check("здоровье не изменилось", anya["hp"] == 10, brief(anya))
result = S.apply_hp(anya, -10)
check("дельта РОВНО в максимум проходит", result["ok"] and anya["hp"] == 0, brief(anya))
anya = player()
check("хосту предел не мешает", S.set_hp(anya, 0)["ok"] and anya["hp"] == 0, brief(anya))
check("нулевая дельта — не изменение",
      S.apply_hp(player(), 0)["reason"] == S.HP_NO_CHANGE)
for junk in (None, "три", [], {}, True, 1.9):
    result = S.apply_hp(player(), junk)
    check(f"мусор вместо дельты не применяется ({junk!r})",
          not result["ok"] and result["reason"] == S.HP_NO_CHANGE, result["reason"])

print("\n=== K. set_hp — тот же путь, что и всё остальное")
anya = player()
S.set_hp(anya, 0)
check("/hp в ноль укладывает при смерти", S.state_of(anya) == S.DYING, brief(anya))
S.apply_death_save(anya, 5)
S.set_hp(anya, 0)
check("повторный /hp 0 не сбрасывает счётчик провалов",
      anya["death_failures"] == 1, brief(anya))
S.set_hp(anya, 4)
check("/hp поднимает и чистит машину смерти",
      S.state_of(anya) == S.ALIVE and anya["death_failures"] == 0, brief(anya))
S.set_hp(anya, 999)
check("/hp зажимается по максимуму", anya["hp"] == 10, brief(anya))
S.set_hp(anya, -5)
check("/hp зажимается по нулю", anya["hp"] == 0, brief(anya))
check("и это тоже даёт dying", S.state_of(anya) == S.DYING, brief(anya))

print("\n=== L. stabilize только для умирающего")
anya = player(hp=0)
S.apply_death_save(anya, 4)
result = S.stabilize(anya)
check("помощь поднимает умирающего на ноги", S.state_of(anya) == S.ALIVE, brief(anya))
check("ровно на STABILIZE_HP", anya["hp"] == S.STABILIZE_HP, brief(anya))
check("накопленный провал забыт", anya["death_failures"] == 0, brief(anya))
check("переход отражён", result["was_state"] == S.DYING and result["state"] == S.ALIVE, result)
check("и дельта посчитана", result["delta"] == S.STABILIZE_HP, result)
for person, title in ((player(), "живого"), (player(hp=S.STABILIZE_HP), "поднятого"),
                      (player(hp=0, dead=True), "мёртвого")):
    check(f"стабилизировать {title} нельзя",
          S.stabilize(person)["reason"] == S.HP_NOT_DYING, brief(person))


print("\n=== M. rules: кубик, порог и шов под характеристики")
check("порог спасброска ровно 10", R.DEATH_SAVE_DC == 10)
check("нужно три успеха и три провала",
      R.DEATH_SAVES_NEEDED == 3 and R.DEATH_FAILS_NEEDED == 3)
check("модификатор пока честный ноль", R.modifier("Аня", R.AID) == 0)
result = R.check("Аня", R.AID, 10, Dice(13))
check("check раскладывает бросок",
      result["roll"] == 13 and result["total"] == 13 and result["ok"] is True, result)
check("и помечает критичность по КУБИКУ, а не по сумме",
      R.check("Аня", R.AID, 10, Dice(20))["crit_success"] is True
      and R.check("Аня", R.AID, 10, Dice(1))["crit_fail"] is True)
check("порог сравнивается с итогом",
      R.check("Аня", R.AID, 15, Dice(14))["ok"] is False)
check("спасброск идёт через тот же check",
      R.death_save("Аня", Dice(10))["dc"] == R.DEATH_SAVE_DC)
check("бросок помощи тоже", R.aid_check("Борис", Dice(10))["dc"] == R.AID_DC)
# Шов проверяется поведением, а не чтением исходников: подменяем заглушку и смотрим,
# что бросок помощи её УЧИТЫВАЕТ. Если когда-нибудь кто-то посчитает бонус на месте,
# этот тест упадёт.
original = R.modifier
try:
    R.modifier = lambda actor, kind: 5 if kind == R.AID else 0
    check("бросок помощи учитывает модификатор из заглушки",
          R.aid_check("Борис", Dice(7))["ok"] is True)
    check("а спасброску от смерти модификатор не положен по правилам",
          R.death_save("Аня", Dice(7))["ok"] is False)
finally:
    R.modifier = original

print("\n=== N. маркер ХП в парсере")


def hp_of(text, names=("Аня", "Борис")):
    scene = parse_scene(f"### ВСЕМ\nсцена\n{text}", list(names))
    return scene["hp"], scene["warnings"]


got, _w = hp_of("### ХП: Аня\n-3")
check("минус разобран", got == {"Аня": -3}, got)
got, _w = hp_of("### ХП: Аня\n+8")
check("плюс разобран", got == {"Аня": 8}, got)
got, _w = hp_of("### HP: Аня\n-2")
check("латинское HP работает наравне с русским", got == {"Аня": -2}, got)
for dash in ("−", "–", "—"):
    got, _w = hp_of(f"### ХП: Аня\n{dash}4")
    check(f"минус в начертании «{dash}»", got == {"Аня": -4}, got)
got, _w = hp_of("### ХП: Аня\n- 3")
check("пробел после знака не мешает", got == {"Аня": -3}, got)
got, _w = hp_of("### ХП: Аня\n-3 (укус крысы)")
check("пояснение после числа не мешает", got == {"Аня": -3}, got)
got, _w = hp_of("### ХП: Аня\n**-3**")
check("markdown вокруг числа не мешает", got == {"Аня": -3}, got)

# Главное решение блока: знак ОБЯЗАТЕЛЕН. Голое «3» неотличимо от абсолютного значения,
# и принять его за урон значит убить персонажа за чужую опечатку.
got, warns = hp_of("### ХП: Аня\n3")
check("число БЕЗ знака не применяется", got == {}, got)
check("и хост об этом предупреждён", any("нет числа со знаком" in w for w in warns), warns)
got, warns = hp_of("### ХП: Аня\n7/10")
check("итоговое значение вида «7/10» не применяется", got == {}, got)
check("и про непонятную строку хост предупреждён",
      any("нет числа со знаком" in w for w in warns), warns)
got, _w = hp_of("### ХП: Аня\nнет")
check("«нет» — не изменение", got == {}, got)
got, _w = hp_of("### ХП: Аня\n+0")
check("нулевая дельта не изменение", got == {}, got)
got, _w = hp_of("### ХП: Аня\nбез изменений")
check("«без изменений» тоже", got == {}, got)
# Голый «0» — то, что модель ПИШЕТ на живом замере про лежащего без сознания персонажа.
# Знака при нём нет, но это явное «ничего», а не непонятная строка: применять нечего,
# и ругаться в консоль хосту тоже не о чем, иначе он привыкнет не читать предупреждения.
got, warns = hp_of("### ХП: Аня\n0")
check("голый «0» — изменений нет", got == {}, got)
check("и про него хоста НЕ предупреждают", warns == [], warns)
got, _w = hp_of("### ХП: Аня\nАня ранена\n-3")
check("проза перед числом не мешает найти дельту", got == {"Аня": -3}, got)
got, _w = hp_of("### ХП: Аня\n-2\n-1")
check("расписанный по строкам урон НЕ складывается", got == {"Аня": -2}, got)
got, _w = hp_of("### ХП: Аня\n-99999")
check("абсурдная дельта урезана, а не отброшена",
      got == {"Аня": -PA.HP_DELTA_MAX}, got)

got, _w = hp_of("### ХП: Аня\n-3\n### ХП: Борис\n-1")
check("двум адресатам — свои дельты", got == {"Аня": -3, "Борис": -1}, got)
got, _w = hp_of("### ХП: Аня и Борис\n-2")
check("список адресатов получает одну дельту", got == {"Аня": -2, "Борис": -2}, got)
got, _w = hp_of("### ХП: Анна\n-3")
check("опечатка в имени опознана", got == {"Аня": -3}, got)
got, warns = hp_of("### ХП: Мурзилка\n-3")
check("неизвестный адресат — не применяем никому", got == {}, got)
check("и предупреждаем хоста",
      any("изменение ХП для неизвестного имени" in w for w in warns), warns)
got, warns = hp_of("### ХП\n-3")
check("блок без имени не применяется никому", got == {}, got)

# Повторный блок ИГНОРИРУЕТСЯ, в отличие от предметов: дважды учтённый урон убивает
# несправедливо, то есть ломает ровно то, ради чего сделан этот этап.
got, warns = hp_of("### ХП: Аня\n-2\n### ХП: Аня\n-4")
check("повторный блок не складывается", got == {"Аня": -2}, got)
check("и про это сказано хосту", any("повторный блок ХП" in w for w in warns), warns)

print("\n=== O. блок ХП не ломает соседей")
scene = parse_scene("### ВСЕМ\nОгр бьёт Аню.\n"
                    "### ХП: Аня\n-5\n"
                    "### ПРЕДМЕТЫ: Аня\n- факел\n"
                    "### СОСТОЯНИЕ: Аня\nранена, 2 раунда\n"
                    "### ЗНАНИЕ: Аня\nогр боится огня\n"
                    "### ДЕЙСТВИЯ\n- бежать\n- драться\n"
                    "### ТОЛЬКО: Борис\nты заметил щель в стене", ["Аня", "Борис"])
check("ХП разобран", scene["hp"] == {"Аня": -5}, scene["hp"])
# ПРЕДМЕТЫ с этапа 22 отбираются у рассказчика: маркер узнаётся, содержимое отброшено.
# Главное здесь то же, что и раньше — отброшенный блок не портит СОСЕДЕЙ.
check("предметы отброшены, а не применены", scene["items"] == {}, scene["items"])
check("состояние целое со сроком", scene["conditions"] == {"Аня": ("ранена", 2)},
      scene["conditions"])
check("ЗНАНИЕ, ДЕЙСТВИЯ и ПРЕДМЕТЫ отброшены и соседей не тронули",
      set(scene["dropped"]) == {"ЗНАНИЕ", "ДЕЙСТВИЯ", "ПРЕДМЕТЫ"}, scene["dropped"])
check("личный блок цел", "щель" in scene["private"].get("Борис", ""), scene["private"])
check("общий текст цел", "Огр бьёт Аню." in scene["public"], scene["public"])
check("содержимое отброшенных блоков в прозу не попало",
      "боится огня" not in scene["public"] and "драться" not in scene["public"]
      and "факел" not in scene["public"], scene["public"])

# Это был старый дефект парсера, найденный замером этапа 9: до появления UNKNOWN
# «### ХП: Аня / +8» после блока предметов превращалось в предмет с названием «8».
# Проверка осталась осмысленной и после отбора предметов: блок ПРЕДМЕТЫ по-прежнему
# разбирается, и его тело по-прежнему не должно съедать следующий маркер.
scene = parse_scene("### ВСЕМ\nсцена\n### ПРЕДМЕТЫ: Аня\n+ зелье\n### ХП: Аня\n+8",
                    ["Аня"])
check("ХП после предметов не потерялось", scene["hp"] == {"Аня": 8}, scene["hp"])
check("а предметы не применились", scene["items"] == {}, scene["items"])
scene = parse_scene("### ВСЕМ\nсцена\n### ХП: Аня\n-3\n### ЗНАНИЕ: Аня\nдверь заперта",
                    ["Аня"])
check("ХП перед отброшенным блоком остаётся дельтой",
      scene["hp"] == {"Аня": -3} and scene["dropped"] == ["ЗНАНИЕ"], scene)

print("\n=== P. проза не превращается в блок ХП")
for line in ("ХП отряда никого не волновало.", "Хп у неё почти не осталось.",
             "### ХПОСЛЕДСТВИЯ", "### ХПА: Аня"):
    scene = parse_scene(f"### ВСЕМ\n{line}", ["Аня"])
    check(f"«{line[:34]}» не даёт дельты", scene["hp"] == {}, scene["hp"])
scene = parse_scene("### ВСЕМ\nОгр зарычал.\n### ХП: Аня встала и пошла к двери", ["Аня"])
check("строка-маркер с прозой вместо числа текст не теряет",
      "встала и пошла" in scene["public"], scene["public"])

print("\n=== Q. промпт: состояние в карточке, запреты в роли, блок в формате")
state = S.default_state()
state["players"] = {"Аня": player(hp=0), "Борис": player(hp=7)}
block = P.players_block(state["players"])
check("состояние умирающего попало в карточку промпта",
      "при смерти" in block and "провалов 0 из 3" in block, block)
check("состояние стоит сразу после цифр здоровья",
      block.index("при смерти") < block.index("Борис"), block)
check("у здорового ничего лишнего не появилось",
      "Борис — 7/10 HP" in block, block)
# Строки «стабилизирован» больше не существует: три успеха возвращают персонажа в игру.
raised = dict(state["players"])
raised["Аня"] = player(hp=S.STABILIZE_HP)
check("поднявшийся выглядит как обычный живой",
      f"Аня — {S.STABILIZE_HP}/10 HP" in P.players_block(raised)
      and "без сознания" not in P.players_block(raised), P.players_block(raised))
state["players"]["Аня"] = player(hp=0, dead=True)
check("мёртвый подписан", "мёртв" in P.players_block(state["players"]))

check("в ROLE запрещено решать, кто жив",
      "НЕ решай, жив персонаж или мёртв" in P.ROLE)
check("в ROLE запрещено описывать действия лежащего",
      "лежит без сознания" in P.ROLE and "НЕ говорит" in P.ROLE)
# Просьбы «не убивай» быть НЕ должно: замер этапа 9 показал, что предостережение убирает
# нечестные смерти вместе с законными — прыжок с высоты десяти этажей давал -4.
for banned in ("не убивай", "хотя бы 1 ХП", "оставляй", "недопустима"):
    check(f"в промпте НЕТ предостережения «{banned}»",
          banned not in P.ROLE and banned not in P.FORMAT)
check("блок ХП описан в FORMAT", "### ХП: Имя" in P.FORMAT)
check("и требует знак", "числ" in P.FORMAT and "знаком" in P.FORMAT)
# Этап 11 убрал два блока: ДЕЙСТВИЯ ломали игру предметами (модель предлагала действие
# с вещью, которой нет), ЗНАНИЕ собирало пересказы уже записанного. Этап 22 убрал третий —
# ПРЕДМЕТЫ: сумки стали приватными, и рассказчик их больше не меняет. Этап 26 добавил
# ТОРГОВЕЦ — единственный блок, которым модель что-то создаёт, и то лишь имя с ремеслом.
check("блоков в FORMAT ровно пять", P.FORMAT.count("### ") == 5, P.FORMAT.count("### "))
# FORMAT стоит в голове промпта, сразу после роли: он полностью статичен и удлиняет
# неизменный префикс, за который держится кэш. Живой замер разницы в соблюдении между
# головой и хвостом не показал, поэтому побеждает кэш.
head = P.build(state, {}, {})[0]
check("FORMAT по-прежнему сразу после ROLE",
      head.index(P.FORMAT) == len(P.ROLE) + 2, head.index(P.FORMAT))

state["mechanics"] = ["Спасброск от смерти, Аня: d20=14 против 10, 0/10 HP, успехов 1 из 3."]
text, _o = P.build(state, {"Борис": "бью огра"}, {"Борис": 13})
check("механика попала в промпт", "Спасброск от смерти, Аня" in text)
check("механика стоит перед заявками",
      text.index("Спасброск от смерти") < text.index("Действия этого раунда"), )
# Несжимаемый низ: механика не имеет права выпасть из промпта по бюджету, иначе сцена
# разойдётся с числами, которые игроки уже увидели в чате.
tight, _o = P.build(state, {"Борис": "бью огра"}, {"Борис": 13}, budget=1)
check("механика не выпадает даже при нулевом бюджете",
      "Спасброск от смерти, Аня" in tight)
check("пустая механика не оставляет дыру в промпте",
      "Механика" not in P.build(S.default_state(), {}, {})[0])


class Writer:
    """Поддельный сокет: собирает то, что сервер отправил этому клиенту."""

    def __init__(self):
        self.sent = []

    def write(self, blob):
        self.sent.append(json.loads(blob.decode()))

    async def drain(self):
        pass

    def of(self, kind):
        return [message for message in self.sent if message.get("type") == kind]

    def clear(self):
        self.sent.clear()


def server(hp=10):
    game = GameServer("тестовая-модель")
    game.state = S.default_state()
    anya, boris = Writer(), Writer()
    game.clients = {anya: "Аня", boris: "Борис"}
    game.state["players"] = {"Аня": player(hp=hp), "Борис": player()}
    return game, anya, boris


async def scenario():
    print("\n=== R. /hp хостом: работает всегда и объявляется всем")
    game, anya, boris = server()
    await game.handle(anya, "Аня", {"command": "/hp Аня 0"})
    check("/hp 0 уложил при смерти", S.state_of(game.state["players"]["Аня"]) == S.DYING,
          brief(game.state["players"]["Аня"]))
    for who, client in (("автор команды", anya), ("сосед", boris)):
        messages = client.of("hp")
        check(f"{who} получил сообщение hp", bool(messages), client.sent[-2:])
        if messages:
            check(f"{who} видит готовую строку",
                  "падает при смерти" in messages[-1]["message"], messages[-1]["message"])
            check(f"{who} видит структуру",
                  messages[-1]["name"] == "Аня" and messages[-1]["hp"] == 0
                  and messages[-1]["state"] == S.DYING
                  and messages[-1]["source"] == "host", messages[-1])
    anya.clear()
    await game.handle(anya, "Аня", {"command": "/hp Аня абв"})
    check("нечисло даёт подсказку формата", bool(anya.of("error")), anya.sent)
    anya.clear()
    await game.handle(anya, "Аня", {"command": "/hp Мурзилка 5"})
    check("неизвестное имя даёт подсказку со списком",
          anya.of("error") and "нет в списке" in anya.of("error")[0]["message"], anya.sent)
    check("и никого не создало", "Мурзилка" not in game.state["players"])

    # Право хоста поднять мёртвого руками: механика не должна быть сильнее людей за столом.
    game.state["players"]["Аня"]["dead"] = True
    anya.clear()
    await game.handle(anya, "Аня", {"command": "/hp Аня 5"})
    check("/hp работает даже для мёртвого",
          S.state_of(game.state["players"]["Аня"]) == S.ALIVE,
          brief(game.state["players"]["Аня"]))
    check("и это объявлено", bool(anya.of("hp")), anya.sent)

    print("\n=== S. умирающий не действует, но не выключен из игры")
    game, anya, boris = server()
    S.apply_hp(game.state["players"]["Аня"], -10)
    anya.clear()
    await game.handle(anya, "Аня", {"command": "бегу к выходу"})
    check("свободная заявка отбита", bool(anya.of("error")), anya.sent)
    check("в отказе объяснены правила",
          "спасброск" in anya.of("error")[0]["message"], anya.of("error"))
    check("в отказе подсказана помощь",
          "/aid" in anya.of("error")[0]["message"], anya.of("error"))
    check("заявка НЕ записана", "Аня" not in game.actions, game.actions)
    anya.clear()
    await game.handle(anya, "Аня", {"command": "/secret крадусь в тень"})
    check("тайная заявка тоже отбита", bool(anya.of("error")) and "Аня" not in game.actions)
    anya.clear()
    await game.handle(anya, "Аня", {"command": "/drop факел"})
    check("/drop отбит: без сознания вещь из сумки не достать", bool(anya.of("error")))
    # А вот метаданные править можно: это про персонажа, а не его поступок.
    anya.clear()
    await game.handle(anya, "Аня", {"command": "/desc гном-плут со шрамом"})
    check("правка карточки разрешена",
          game.state["players"]["Аня"]["description"] == "гном-плут со шрамом",
          game.state["players"]["Аня"]["description"])
    for allowed in ("/sheet", "/inv", "/players", "/help", "/roll"):
        anya.clear()
        await game.handle(anya, "Аня", {"command": allowed})
        check(f"{allowed} разрешён без сознания", not anya.of("error"), anya.sent)
    # Мёртвому объясняют другое. Состояния «стабилизирован» больше нет, поэтому третьего
    # объяснения не осталось: либо лежишь при смерти и кидаешь спасброски, либо мёртв,
    # либо играешь.
    game.state["players"]["Аня"]["dead"] = True
    anya.clear()
    await game.handle(anya, "Аня", {"command": "встаю"})
    check("мёртвому сказано про /hp", "/hp" in anya.of("error")[0]["message"], anya.of("error"))
    game.state["players"]["Аня"] = player(hp=S.STABILIZE_HP)
    anya.clear()
    await game.handle(anya, "Аня", {"command": "встаю"})
    check("поднявшийся действует без отказов", not anya.of("error"), anya.sent)

    print("\n=== T. спасброски идут ДО генерации и объявляются")
    game, anya, boris = server()
    S.apply_hp(game.state["players"]["Аня"], -10)
    game.state["mechanics"] = []
    anya.clear()
    boris.clear()
    # Раунд из одних спасбросков — законный раунд: умирающий имеет право прокрутить свои
    # броски, даже если он в отряде один и заявлять действия ему нечем.
    await game.handle(boris, "Борис", {"command": "/go"})
    saves = [m for m in anya.of("hp") if m["source"] == "save"]
    check("спасброск объявлен", bool(saves), anya.of("hp"))
    check("сосед его тоже видит", bool([m for m in boris.of("hp") if m["source"] == "save"]),
          boris.of("hp"))
    if saves:
        check("в объявлении есть бросок и порог",
              "d20=" in saves[0]["message"] and "против 10" in saves[0]["message"],
              saves[0]["message"])
        check("и структура с броском", isinstance(saves[0]["roll"], int), saves[0])
    check("раунд без заявок не встал", game.state["round"] == 2, game.state["round"])
    # Кубик здесь настоящий, поэтому проверяем ФАКТ записи, а не конкретное число:
    # натуральная 20 поднимает персонажа и обнуляет счётчики, и это тоже верный итог.
    stored = json.loads(open(os.environ["DND_SAVE"], encoding="utf-8").read())["players"]["Аня"]
    check("итог спасброска записан в сейв",
          stored["death_successes"] + stored["death_failures"] > 0
          or stored["hp"] > 0 or stored["dead"], stored)

    # Живому спасбросков не кидают.
    game, anya, boris = server()
    await game.handle(anya, "Аня", {"command": "иду вперёд"})
    anya.clear()
    await game.handle(anya, "Аня", {"command": "/go"})
    check("живому спасбросков не кидают",
          [m for m in anya.of("hp") if m["source"] == "save"] == [], anya.of("hp"))
    check("а d20 за действие брошен", bool(anya.of("rolls")), anya.sent)

    print("\n=== U. пустой раунд остаётся пустым")
    game, anya, boris = server()
    anya.clear()
    await game.handle(anya, "Аня", {"command": "/go"})
    check("без заявок и без умирающих раунд не идёт",
          any("Нет действий" in m.get("message", "") for m in anya.of("system")), anya.sent)
    check("номер раунда не вырос", game.state["round"] == 1, game.state["round"])

    print("\n=== V. заявка сгоревшая между вводом и /go")
    game, anya, boris = server()
    await game.handle(anya, "Аня", {"command": "иду вперёд"})
    # Состояние изменилось ПОСЛЕ заявки: так бывает от /hp хоста или от урона в прошлом
    # раунде. Проверять надо на момент разрешения раунда, а не ввода.
    S.apply_hp(game.state["players"]["Аня"], -10)
    anya.clear()
    boris.clear()
    await game.handle(boris, "Борис", {"command": "/go"})
    check("заявка упавшего не отыгралась",
          all("иду вперёд" not in json.dumps(m, ensure_ascii=False) for m in anya.of("scene")),
          anya.of("scene"))
    check("и об этом сказано всем",
          any("не отыгрывается" in m.get("message", "") for m in boris.of("system")),
          boris.of("system"))

    print("\n=== W. /aid: бросок делает код")
    game, anya, boris = server()
    S.apply_hp(game.state["players"]["Аня"], -10)
    boris.clear()
    original = R.modifier
    try:
        # Успех и провал подделываем через заглушку модификатора, а не через подмену
        # random: так проверяется ещё и то, что шов под характеристики работает.
        R.modifier = lambda actor, kind: 100
        await game.handle(boris, "Борис", {"command": "/aid Аня"})
        check("успешная помощь поднимает на ноги",
              S.state_of(game.state["players"]["Аня"]) == S.ALIVE,
              brief(game.state["players"]["Аня"]))
        messages = [m for m in boris.of("hp") if m["source"] == "aid"]
        check("помощь объявлена", bool(messages), boris.of("hp"))
        if messages:
            check("в объявлении есть бросок", "d20=" in messages[-1]["message"],
                  messages[-1]["message"])
            check("и указан помогающий", messages[-1]["actor"] == "Борис", messages[-1])
        check("сосед тоже видит помощь",
              bool([m for m in anya.of("hp") if m["source"] == "aid"]), anya.of("hp"))

        game, anya, boris = server()
        S.apply_hp(game.state["players"]["Аня"], -10)
        R.modifier = lambda actor, kind: -100
        boris.clear()
        await game.handle(boris, "Борис", {"command": "/aid Аня"})
        check("провал помощи не поднимает",
              S.state_of(game.state["players"]["Аня"]) == S.DYING,
              brief(game.state["players"]["Аня"]))
        check("но объявлен", bool([m for m in boris.of("hp") if m["source"] == "aid"]),
              boris.of("hp"))
        check("и сказано, что можно повторить",
              "снова" in [m for m in boris.of("hp") if m["source"] == "aid"][-1]["message"])
        check("провал попытки не сжёг счётчики",
              game.state["players"]["Аня"]["death_failures"] == 0,
              brief(game.state["players"]["Аня"]))
        # Повторная попытка в том же раунде разрешена: раундов до смерти всего три,
        # и отбирать попытку из-за одного кубика значит превращать помощь в лотерею.
        R.modifier = lambda actor, kind: 100
        await game.handle(boris, "Борис", {"command": "/aid Аня"})
        check("повторная попытка разрешена",
              S.state_of(game.state["players"]["Аня"]) == S.ALIVE,
              brief(game.state["players"]["Аня"]))
    finally:
        R.modifier = original

    game, anya, boris = server()
    boris.clear()
    await game.handle(boris, "Борис", {"command": "/aid Аня"})
    check("помогать живому нечему",
          boris.of("error") and "не при смерти" in boris.of("error")[0]["message"],
          boris.of("error"))
    boris.clear()
    await game.handle(boris, "Борис", {"command": "/aid Мурзилка"})
    check("неизвестное имя — подсказка со списком",
          boris.of("error") and "нет в списке" in boris.of("error")[0]["message"],
          boris.of("error"))
    boris.clear()
    await game.handle(boris, "Борис", {"command": "/aid"})
    check("без имени — подсказка формата",
          boris.of("error") and "Формат: /aid" in boris.of("error")[0]["message"],
          boris.of("error"))
    S.apply_hp(game.state["players"]["Аня"], -10)
    S.apply_hp(game.state["players"]["Борис"], -10)
    boris.clear()
    await game.handle(boris, "Борис", {"command": "/aid Аня"})
    check("лежащий не помогает лежащему",
          boris.of("error") and "без сознания" in boris.of("error")[0]["message"],
          boris.of("error"))

    print("\n=== X. дельты рассказчика: применяются и объявляются")
    game, anya, boris = server()
    os.environ["DND_FAKE_MARKUP"] = "1"
    os.environ["DND_FAKE_HP"] = "-4"
    try:
        await game.handle(anya, "Аня", {"command": "лезу в трещину"})
        anya.clear()
        await game.handle(anya, "Аня", {"command": "/go"})
        # С этапа 27 мирный урон рассказчика обрезан по трети запаса: у Ани 10 максимум,
        # значит предел 3, и заявленные -4 доезжают как -3. Проверяется здесь именно
        # ПРИМЕНЕНИЕ (блок ХП живой), а сама обрезка — ниже своим случаем.
        check("урон рассказчика применён", game.state["players"]["Аня"]["hp"] == 7,
              brief(game.state["players"]["Аня"]))
        scene_hp = [m for m in anya.of("hp") if m["source"] == "scene"]
        check("и объявлен", bool(scene_hp), anya.of("hp"))
        if scene_hp:
            check("в объявлении сказано про урон",
                  "урона" in scene_hp[-1]["message"], scene_hp[-1]["message"])
        # Урон, который рассказчик описал сам, в промпт следующего раунда НЕ уезжает:
        # положить рядом с ним текст, который просит скопировать, — та самая болезнь,
        # которую этап 7 вылечил удалением опоры из промпта сжатия.
        check("обычный урон не копится для промпта", game.state["mechanics"] == [],
              game.state["mechanics"])

        # Уложить прозой всё ещё можно, но только того, кто уже избит: у Ани остаётся 2,
        # и законная треть добивает её до нуля. Это и есть новая граница — рассказчик
        # добавляет к ране, а не решает судьбу с одного абзаца.
        S.set_hp(game.state["players"]["Аня"], 2)
        os.environ["DND_FAKE_HP"] = "-6"
        await game.handle(anya, "Аня", {"command": "лезу дальше"})
        anya.clear()
        await game.handle(anya, "Аня", {"command": "/go"})
        check("добивающий урон уложил при смерти",
              S.state_of(game.state["players"]["Аня"]) == S.DYING,
              brief(game.state["players"]["Аня"]))
        # А вот ПЕРЕХОД состояния рассказчик знать обязан: это решил не он.
        check("переход состояния запомнен для промпта",
              any("при смерти" in text for text in game.state["mechanics"]),
              game.state["mechanics"])

        # Абсурдная дельта вне боя не отклоняется, а СРЕЗАЕТСЯ до трети (этап 27).
        # Отказ означал бы прозу про смертельный удар без всякого урона, то есть
        # тот же лудонарративный диссонанс с другой стороны.
        os.environ["DND_FAKE_HP"] = "-50"
        game.state["players"]["Борис"] = player()
        await game.handle(boris, "Борис", {"command": "бью огра"})
        await game.handle(boris, "Борис", {"command": "/go"})
        check("абсурдная дельта вне боя срезана до трети запаса",
              game.state["players"]["Борис"]["hp"] == 7,
              brief(game.state["players"]["Борис"]))
    finally:
        os.environ.pop("DND_FAKE_MARKUP", None)
        os.environ.pop("DND_FAKE_HP", None)

    print("\n=== Y. фразы отказов и объявлений")
    game, _a, _b = server()
    seen = set()
    for reason in (S.HP_DEAD, S.HP_TOO_BIG, S.HP_NO_CHANGE, S.HP_NOT_DYING, "новый_код"):
        phrase = game.hp_refusal("Аня", {"reason": reason, "delta": -50, "max_hp": 10})
        check(f"фраза для «{reason}» непустая и своя", phrase and phrase not in seen, phrase)
        seen.add(phrase)
    # Натуральные 20 и 1 должны читаться в чате: это самые важные броски этапа.
    person = player(hp=0)
    result = S.apply_death_save(person, 20)
    check("натуральная 20 подписана в объявлении",
          "натуральная 20" in game.hp_line("Аня", result, source="save"),
          game.hp_line("Аня", result, source="save"))
    person = player(hp=0)
    result = S.apply_death_save(person, 1)
    check("натуральная 1 подписана",
          "натуральная 1" in game.hp_line("Аня", result, source="save"),
          game.hp_line("Аня", result, source="save"))
    person = player(hp=0)
    S.apply_death_save(person, 5)
    S.apply_death_save(person, 5)
    result = S.apply_death_save(person, 5)
    check("смерть объявляется заметно",
          "МЁРТВ" in game.hp_line("Аня", result, source="save"),
          game.hp_line("Аня", result, source="save"))
    person = player(hp=0)
    result = S.apply_hp(person, -2)
    check("автопровал объяснён словами",
          "автоматический провал" in game.hp_line("Аня", result),
          game.hp_line("Аня", result))
    person = player(hp=3)
    result = S.apply_hp(person, 4)
    check("лечение не выглядит уроном",
          "восстанавливает 4" in game.hp_line("Аня", result), game.hp_line("Аня", result))
    check("в /sheet видно состояние",
          "при смерти" in server(hp=0)[0].sheet_report("Аня"),
          server(hp=0)[0].sheet_report("Аня"))
    check("/aid есть в справке", "/aid" in __import__("dnd.server", fromlist=["HELP_TEXT"]).HELP_TEXT)


asyncio.run(scenario())

print("\n=== Z. единственный путь изменения здоровья")
# Структурная проверка, как для инвентаря на этапе 8: прямое присваивание player["hp"]
# в обход apply_hp обходит ВСЮ машину состояний сразу — стабилизацию, счётчики, смерть.
# Поведение такое молчит до первого нуля, поэтому проверяем исходники. Через ast, а не
# поиском подстроки: комментарии и строки документации не должны срабатывать.
HP_FIELDS = ("hp", "dead", "stable", "death_successes", "death_failures")
offenders = []
for module in ("server.py", "prompt.py", "google_backend.py", "parse.py", "rules.py"):
    path = os.path.join(ROOT, "dnd", module)
    with open(path, encoding="utf-8") as handle:
        tree = ast.parse(handle.read(), filename=module)
    for node in ast.walk(tree):
        targets = []
        if isinstance(node, ast.Assign):
            targets = list(node.targets)
        elif isinstance(node, (ast.AugAssign, ast.AnnAssign)):
            targets = [node.target]
        for target in targets:
            literal = (isinstance(target, ast.Subscript)
                       and isinstance(target.slice, ast.Constant)
                       and target.slice.value in HP_FIELDS)
            attribute = isinstance(target, ast.Attribute) and target.attr in HP_FIELDS
            if literal or attribute:
                offenders.append(f"{module}:{node.lineno}")
check("здоровье нигде не правится в обход apply_hp", offenders == [], offenders)
# Позитивный контроль: та же проверка на заведомо виновном коде должна сработать.
# Проверка, которая не может упасть, опаснее её отсутствия.
probe = ast.parse('player["hp"] = 0\nplayer["dead"] = True\nplayer["hp"] -= 3')
found = []
for node in ast.walk(probe):
    targets = list(node.targets) if isinstance(node, ast.Assign) else (
        [node.target] if isinstance(node, (ast.AugAssign, ast.AnnAssign)) else [])
    for target in targets:
        if (isinstance(target, ast.Subscript) and isinstance(target.slice, ast.Constant)
                and target.slice.value in HP_FIELDS):
            found.append(node.lineno)
check("сама проверка работоспособна и ловит обычное и составное присваивание",
      len(found) == 3, found)
# И ещё одна: state.py менять hp имеет право, но только внутри своих функций здоровья.
# Проверяем, что вне них он этого не делает — иначе «единственный путь» был бы на словах.
with open(os.path.join(ROOT, "dnd", "state.py"), encoding="utf-8") as handle:
    state_tree = ast.parse(handle.read(), filename="state.py")
ALLOWED_FUNCTIONS = {"apply_hp", "set_hp", "apply_death_save", "stabilize", "_reset_death",
                     "_record_death_failure", "_raise_from_dying", "_normalize_death",
                     "new_player"}
strays = []
for node in state_tree.body:
    if isinstance(node, ast.FunctionDef) and node.name not in ALLOWED_FUNCTIONS:
        for inner in ast.walk(node):
            targets = list(inner.targets) if isinstance(inner, ast.Assign) else (
                [inner.target] if isinstance(inner, (ast.AugAssign, ast.AnnAssign)) else [])
            for target in targets:
                if (isinstance(target, ast.Subscript) and isinstance(target.slice, ast.Constant)
                        and target.slice.value in HP_FIELDS):
                    strays.append(f"state.py:{inner.lineno} в {node.name}")
check("в state.py здоровье правят только функции здоровья", strays == [], strays)

print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("этап 9: смерть по правилам 5e в порядке")


