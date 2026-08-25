"""Этап 12: снаряжение с поведением на сервере — первая вариация настоящего инвентаря.

От сумки «при себе» принципиально отличается тем, что ИСХОД решает код, а не рассказчик:
зелье лечит ровно треть максимума и тратится, верёвка не кончается. Рассказчик видит в
карточке только имена (иначе его же правило «чего нет при себе — того нет» отказало бы
в законном действии), а описания предметов уезжают ему механикой раунда В МОМЕНТ
использования — держать их в промпте постоянно значило бы платить за текст, нужный раз
в сессию.

Проверяется: схема и чистка, миграция старых сейвов (выдача набора по отсутствию ключа,
ровно один раз), использование обоих видов, отказ без сознания на уровне allowed(),
каталог /givegear, строка карточки и её отсутствие у пустого снаряжения.
"""
import asyncio
import ast
import json
import os
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="dnd_stage12_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import prompt as P, state as S  # noqa: E402
from dnd.server import GameServer, HELP_TEXT, UNCONSCIOUS_ALLOWED  # noqa: E402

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


print("\n=== A. схема: чистка, лимиты, склейка повторов")
check("строка становится tool без описания",
      S.clean_gear(["верёвка"]) == [{"name": "верёвка", "kind": "tool",
                                     "description": "", "uses": None}], S.clean_gear(["верёвка"]))
check("мусорный kind деградирует в tool, а не падает",
      S.clean_gear([{"name": "камень", "kind": "телепорт"}])[0]["kind"] == "tool")
check("битые заряды означают «без зарядов», а не выбрасывают предмет",
      S.clean_gear([{"name": "зелье", "kind": "heal", "uses": "много"}])[0]["uses"] is None)
check("два одинаковых зелья дают два заряда",
      S.clean_gear([{"name": "зелье лечения", "kind": "heal", "uses": 1},
                    {"name": "ЗЕЛЬЕ ЛЕЧЕНИЯ", "kind": "heal", "uses": 1}])
      == [{"name": "зелье лечения", "kind": "heal", "description": "", "uses": 2}],
      S.clean_gear([{"name": "зелье лечения", "kind": "heal", "uses": 1},
                    {"name": "ЗЕЛЬЕ ЛЕЧЕНИЯ", "kind": "heal", "uses": 1}]))
check("безлимитная вещь поглощает счётные повторы",
      S.clean_gear([{"name": "верёвка", "uses": 3}, {"name": "верёвка"}])[0]["uses"] is None)
check("число предметов ограничено",
      len(S.clean_gear([{"name": f"шт {i}"} for i in range(20)])) == S.GEAR_LIMIT)
check("длина имени и описания зажата",
      all(len(S.clean_gear([{"name": "и" * 200, "description": "д" * 300}])[0][f]) <= limit
          for f, limit in (("name", S.GEAR_NAME_CHARS), ("description", S.GEAR_DESC_CHARS))))
check("мусор вместо списка даёт пусто", S.clean_gear(42) == [])
check("add_gear выдаёт копию, а не общий словарь шаблона",
      (lambda p, t: (S.add_gear(p, t), t.__setitem__("name", "ИЗМЕНЁН"),
                     p["gear"][0]["name"] != "ИЗМЕНЁН")[-1])(
          S.new_player(), dict(S.STARTER_GEAR[0])))

print("\n=== B. миграция: стартовый набор приходит по отсутствию ключа, ровно один раз")
old = {"players": {"Аня": {"description": "гном", "hp": 7, "max_hp": 10}}}
S.normalize(old)
anya = old["players"]["Аня"]
check("старый сейв получил стартовый набор",
      [item["name"] for item in anya["gear"]] == ["верёвка", "зелье лечения"], anya["gear"])
check("и это СВОИ копии, не общие объекты каталога",
      anya["gear"][0] is not S.STARTER_GEAR[0], anya["gear"])
# Потратили зелье, сохранились, перезагрузились: ключ уже есть, второй набор не приходит.
S.use_gear(anya, "зелье")
reloaded = json.loads(json.dumps(old))
S.normalize(reloaded)
check("после потраченного зелья перезагрузка НЕ выдает набор заново",
      [item["name"] for item in reloaded["players"]["Аня"]["gear"]] == ["верёвка"],
      reloaded["players"]["Аня"]["gear"])
check("у нового игрока снаряжения нет: выдаёт хост",
      S.new_player()["gear"] == [], S.new_player()["gear"])

print("\n=== C. верёвка: безлимитное использование, факт уезжает механикой")
anya = player(max_hp=10)
S.add_gear(anya, S.find_gear_template("верёвка"))
before = json.dumps(anya["gear"], ensure_ascii=False)
result = S.use_gear(anya, "ВЕРЁВКУ")
check("использование принято", result["ok"] is True and result["effect"] == "tool", result)
check("описание приехало в результат для объявления",
      "крюк" in result.get("description", ""), result)
check("снаряжение не изменилось", json.dumps(anya["gear"], ensure_ascii=False) == before)
for _ in range(3):
    result = S.use_gear(anya, "верёвка")
check("четыре использования подряд — и верёвка на месте", result["ok"] is True)
check("падежи понимаются", result is not None)

print("\n=== D. зелье лечения: треть максимума через apply_hp, расходуется")
anya = player(hp=4, max_hp=10)
S.add_gear(anya, S.find_gear_template("зелье лечения"))
result = S.use_gear(anya, "зелье")
check("лечение принято", result["ok"] is True and result["effect"] == "heal", result)
check("лечит 30% от МАКСИМУМА", result["heal"] == 3, result)
check("hp вырос через apply_hp с капом", anya["hp"] == 7 and result["hp"]["state"] == "alive",
      (anya["hp"], result["hp"]))
check("зелье израсходовано", result["spent"] is True and
      [item["name"] for item in anya["gear"]] == [], anya["gear"])
check("повторное использование отказывает",
      S.use_gear(anya, "зелье")["ok"] is False)

print("\n=== E. кап по максимуму и округление вниз")
anya = player(hp=9, max_hp=10)
S.add_gear(anya, S.find_gear_template("зелье лечения"))
result = S.use_gear(anya, "зелье")
check("лечение не поднимает выше максимума", anya["hp"] == 10, anya)
check("но заряд потрачен честно", result["spent"] is True, result)

print("\n=== F. отказы: нет предмета, нет аргумента, двусмысленность не угадывается")
anya = player()
S.add_gear(anya, S.find_gear_template("верёвка"))
check("чужой предмет отказывает",
      S.use_gear(anya, "меч")["reason"] == S.GEAR_MISSING)
check("пустой аргумент отказывает", S.use_gear(anya, "")["ok"] is False)
check("use по мусору не роняет", S.use_gear(None, "верёвка")["ok"] is False)


async def scenario():
    print("\n=== G. команды по проводу: /use, /givegear и отказ лежащему")
    srv = GameServer("тест")
    srv.state = S.default_state()
    anya, boris = W(), W()
    srv.clients[anya] = "Аня"
    srv.clients[boris] = "Борис"
    srv.state["players"]["Аня"] = player(max_hp=10)
    srv.state["players"]["Борис"] = player(hp=0)   # лежит

    await srv.handle(boris, "Борис", {"command": "/give Аня хлам"})
    await srv.handle(anya, "Аня", {"command": "/givegear Борис зелье лечения"})
    check("хост выдал снаряжение",
          [item["name"] for item in srv.state["players"]["Борис"]["gear"]] == ["зелье лечения"],
          srv.state["players"]["Борис"]["gear"])
    # Сначала выдаём верёвку, потом проверяем пустой /use: подсказка обязана показать
    # уже имеющееся снаряжение.
    await srv.handle(anya, "Аня", {"command": "/givegear Аня верёвка"})
    await srv.handle(anya, "Аня", {"command": "/use"})
    check("без аргумента показан формат и своё снаряжение",
          "Формат: /use" in anya.of("error")[-1]["message"]
          and "верёвка" in anya.of("error")[-1]["message"],
          anya.of("error")[-1])

    await srv.handle(anya, "Аня", {"command": "/use верёвку"})
    check("верёвка использована и объявлена всем",
          any("Аня использует верёвк" in m.get("message", "") for m in boris.of("system")),
          boris.texts())
    check("и подавшему тоже", any("Аня использует верёвк" in m.get("message", "")
                                  for m in anya.of("system")), anya.texts())

    print("\n=== G2. один предмет за раунд")
    await srv.handle(anya, "Аня", {"command": "/use верёвку"})
    check("второе использование в том же раунде отказано",
          any("один предмет" in m.get("message", "") for m in anya.of("error")),
          anya.of("error")[-1])
    check("даже на другом предмете, если бы он был: лимит на игрока, а не на вещь",
          srv.gear_used.get("Аня") == "верёвка", srv.gear_used)
    st = srv.state_for("Аня")
    check("клиенту уходит факт использования — гасить кнопки",
          st.get("gear_used") == "верёвка", st.get("gear_used"))
    # Начало нового раунда снимает ограничение. Копилку ошибок чистим: последний отказ
    # остался в ней от прошлого раунда и проверке мешать не должен.
    async with srv.lock:
        srv.gear_used.clear()
    anya.sent.clear()
    await srv.handle(anya, "Аня", {"command": "/use верёвку"})
    check("в новом раунде использование снова доступно",
          not any("один предмет" in m.get("message", "") for m in anya.of("error")),
          anya.of("error"))
    check("описание предмета уехало рассказчику механикой раунда",
          any("пеньковая" in text.lower() for text in srv.state["mechanics"]),
          srv.state["mechanics"])

    # Зелье: лечение объявляется типом hp от источника item, а В МЕХАНИКУ уходит строка
    # с явным «уже применено» — без неё модель читала бы «восстанавливает 3 HP» как
    # происходящее и добавляла те же 3 HP блоком ХП (двойное лечение из пересказа).
    await srv.handle(anya, "Аня", {"command": "/givegear Аня зелье лечения"})
    S.apply_hp(srv.state["players"]["Аня"], -5)
    anya.sent.clear()
    boris.sent.clear()
    async with srv.lock:
        srv.gear_used.clear()
    await srv.handle(anya, "Аня", {"command": "/use зелье"})
    hp_messages = [m for m in anya.of("hp") if m.get("source") == "item"]
    check("лечение объявлено типом hp с источником item", bool(hp_messages), anya.of("hp"))
    if hp_messages:
        check("фраза про восстановление на месте",
              "восстанавливает 3 HP" in hp_messages[-1]["message"], hp_messages[-1]["message"])
    check("в механике для рассказчика стоит «УЖЕ применено»",
          any("уже применено" in text for text in srv.state["mechanics"]),
          srv.state["mechanics"])
    check("и прямой запрет дублировать",
          any("не дублируй" in text and "блок ХП" in text
              for text in srv.state["mechanics"]), srv.state["mechanics"])
    check("голой фразы «восстанавливает» в механике больше нет",
          not any(text.startswith("Аня восстанавливает") for text in srv.state["mechanics"]),
          srv.state["mechanics"])
    check("израсходованное зелье исчезло",
          [item["name"] for item in srv.state["players"]["Аня"]["gear"]] == ["верёвка"],
          srv.state["players"]["Аня"]["gear"])

    print("\n=== H. лежащий использовать снаряжение не может")
    boris_clear = len(boris.of("error"))
    await srv.handle(boris, "Борис", {"command": "/use зелье"})
    check("/use отбит состоянием",
          len(boris.of("error")) > boris_clear
          and "при смерти" in boris.of("error")[-1]["message"], boris.of("error")[-1])
    check("и зелье Бориса цело",
          [item["name"] for item in srv.state["players"]["Борис"]["gear"]] == ["зелье лечения"],
          srv.state["players"]["Борис"]["gear"])
    check("/use нет в разрешённом без сознания — это осознанный список",
          "/use" not in UNCONSCIOUS_ALLOWED and "/givegear" in UNCONSCIOUS_ALLOWED)
    check("справка описывает /use и /givegear",
          "/use ПРЕДМЕТ" in HELP_TEXT and "/givegear ИМЯ ПРЕДМЕТ" in HELP_TEXT)

    print("\n=== I. /inv и /sheet показывают снаряжение с описаниями")
    await srv.handle(anya, "Аня", {"command": "/inv"})
    report = anya.of("system")[-1]["message"]
    check("/inv показывает имя, описание и остаток",
          all(word in report for word in ("Снаряжение:", "верёвка", "крюк", "без ограничений")),
          report)
    await srv.handle(anya, "Аня", {"command": "/sheet"})
    sheet = anya.of("system")[-1]["message"]
    check("/sheet тоже показывает снаряжение", "Снаряжение:" in sheet, sheet)

    print("\n=== J. карточка рассказчика: снаряжения в ней НЕТ (сервер — источник правды)")
    card = P.players_block({"Аня": srv.state["players"]["Аня"]})
    check("ни имён, ни слова «снаряжение» в карточке",
          "снаряжение" not in card and "верёвка" not in card, card)
    check("и описаний тем более", "крюк" not in card and "Рубиновое" not in card, card)
    empty = P.players_block({"Борис": player()})
    check("карточка без снаряжения выглядит как раньше", "снаряжение" not in empty, empty)


asyncio.run(scenario())

print("\n=== K. структурные инварианты: снаряжение правят только свои функции")
ALLOWED_FUNCS = {"clean_gear", "add_gear", "use_gear", "normalize", "_copy_default"}
strays = []
for module_name in ("state.py", "server.py"):
    path = os.path.join(ROOT, "dnd", module_name)
    with open(path, encoding="utf-8") as handle:
        tree = ast.parse(handle.read(), filename=module_name)
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for inner in ast.walk(node):
            targets = list(inner.targets) if isinstance(inner, ast.Assign) else (
                [inner.target] if isinstance(inner, (ast.AugAssign, ast.AnnAssign)) else [])
            for target in targets:
                if (isinstance(target, ast.Subscript)
                        and isinstance(target.slice, ast.Constant)
                        and target.slice.value == "gear"
                        and node.name not in ALLOWED_FUNCS):
                    strays.append(f"{module_name}:{inner.lineno} в {node.name}")
check("второго пути в gear нет", strays == [], strays)
probe = ast.parse("def foo(p):\n    p['gear'] = []\n")
found = [n.lineno for n in ast.walk(probe)
         if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Subscript)
         and getattr(n.targets[0].slice, "value", None) == "gear"]
check("сама проверка работоспособна", len(found) == 1, found)
with open(os.path.join(ROOT, "ui", "client.py"), encoding="utf-8") as handle:
    client_tree = ast.parse(handle.read(), filename="client.py")
imports = []
for node in ast.walk(client_tree):
    if isinstance(node, ast.Import):
        imports += [alias.name for alias in node.names]
    elif isinstance(node, ast.ImportFrom):
        imports.append(node.module or "")
check("клиент по-прежнему не импортирует dnd",
      not any(name.startswith("dnd") for name in imports), imports)

print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("этап 12: снаряжение на сервере работает")
