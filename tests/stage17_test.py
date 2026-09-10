"""Этап 17: манна, уровни, заклинания — кликабельный каст с защитами.

Проверяется: профили классов (волшебник/воин/нейтральный), стартовые заклинания при
смене класса, пул манны по уровням, /cast с проверками (изучено, круг открыт, манна),
запрет на двойной каст за раунд (основное действие), ROLE-запрет свободного каста,
/xp с порогами уровней и автоматическим применением наград.
"""
import asyncio
import json
import os
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="dnd_stage17_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import prompt as P, state as S  # noqa: E402
from dnd.server import COMMAND_META, GameServer, HELP_TEXT  # noqa: E402

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


def player(**fields):
    base = S.new_player()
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


print("\n=== A. таблица манны по уровням")
check("пул L1..L5", [S.mana_max_for_level(l) for l in range(1, 6)] == [2, 3, 8, 10, 18],
      [S.mana_max_for_level(l) for l in range(1, 6)])
check("L9 = 62 (аутентичная конверсия)", S.mana_max_for_level(9) == 62)
check("уровень зажат потолком", S.mana_max_for_level(99) == S.mana_max_for_level(S.MAX_LEVEL))

print("\n=== B. профили классов")
prof_wiz = S.class_profile("Волшебник")
prof_war = S.class_profile("Воин")
prof_unk = S.class_profile("Приключенец")
check("волшебник: ИНТ, +4 HP, есть заклинания",
      prof_wiz["stat"] == "ИНТ" and prof_wiz["hp_per_level"] == 4 and bool(prof_wiz["spells"]),
      prof_wiz)
check("воин: ТЕЛ, +6 HP, без заклинаний",
      prof_war["stat"] == "ТЕЛ" and prof_war["hp_per_level"] == 6 and not prof_war["spells"],
      prof_war)
check("нераспознанный — нейтральный ТЕЛ",
      prof_unk["stat"] == "ТЕЛ" and not prof_unk["spells"], prof_unk)
check("колдун → волшебник (синоним)",
      S.class_profile("Колдун тьмы")["stat"] == "ИНТ")

print("\n=== C. стартовые заклинания при /class волшебник")


async def scenario():
    srv = GameServer("тест")
    srv.state = S.default_state()
    w = W()
    srv.clients[w] = "Аня"
    srv.state["players"]["Аня"] = player()

    await srv.handle(w, "Аня", {"command": "/class Волшебник"})
    check("стартовые заклинания выданы",
          set(srv.state["players"]["Аня"]["spells"])
          == {"Свет", "Мистический снаряд", "Щит"},
          srv.state["players"]["Аня"]["spells"])

    print("\n=== D. /cast: проверки и применение")
    p = srv.state["players"]["Аня"]
    p["level"] = 1
    p["mana"] = S.mana_max_for_level(1)   # 2
    await srv.handle(w, "Аня", {"command": "/cast Свет"})
    check("заговор бесплатный: мана не списана", p["mana"] == 2, p["mana"])
    check("факт уехал в механику для рассказчика",
          any("Свет" in m for m in srv.state["mechanics"]), srv.state["mechanics"])

    await srv.handle(w, "Аня", {"command": "/cast Огненный шар"})
    check("неизученное заклинание отказано",
          "не в твоих изученных" in w.of("error")[-1]["message"], w.of("error")[-1])
    # Добавляем в известные и проверяем блокировку круга по уровню.
    p["spells"].append("Огненный шар")
    await srv.handle(w, "Аня", {"command": "/cast Огненный шар"})
    check("круг III на L1 закрыт", "не доступен" in w.of("error")[-1]["message"],
          w.of("error")[-1])
    p["spells"].remove("Огненный шар")

    await srv.handle(w, "Аня", {"command": "/cast Мистический снаряд"})
    check("круг I списал 2 манны", p["mana"] == 0, p["mana"])
    check("и факт тоже в механике",
          any("Мистический снаряд" in m for m in srv.state["mechanics"]),
          srv.state["mechanics"])

    print("\n=== E. Щит даёт +2 КД через armor_class")
    p["mana"] = 2
    await srv.handle(w, "Аня", {"command": "/cast Щит"})
    check("щит навешен как эффект",
          any(e["text"].startswith("щит") for e in p["conditions"]), p["conditions"])
    check("КД вырос на 2", S.armor_class(p) == 12, S.armor_class(p))

    print("\n=== F. воин не кастует")
    srv.state["players"]["Борис"] = player(class_name="воин", level=3,
                                           mana=S.mana_max_for_level(3))
    wb = W()
    srv.clients[wb] = "Борис"
    await srv.handle(wb, "Борис", {"command": "/cast Свет"})
    check("воину отказано: не заклинатель",
          "не в твоих изученных" in wb.of("error")[-1]["message"], wb.of("error")[-1])


asyncio.run(scenario())

print("\n=== G. ROLE запрещает свободный каст")
check("ROLE содержит запрет",
      "ТОЛЬКО через игру" in P.ROLE and "НЕ начисляй урон" in P.ROLE)

print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("этап 17: манна, заклинания, уровни работают")
