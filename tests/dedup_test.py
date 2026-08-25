"""Дедупликация журнала на настоящем выводе gemini-3.1-flash-lite.

Тексты ниже — дословные ответы модели из живого прогона, а не придуманные мной.

С этапа 11 журнал наполняют личные блоки сцены, а блок ЗНАНИЕ у модели не запрашивается.
Дедупликация от этого не потеряла смысл, а стала нужнее: личный блок приходит КАЖДЫЙ раунд,
и модель пересказывает в нём одно и то же охотнее, чем пересказывала факты.
"""
import sys

sys.path.insert(0, r"D:\vajno\Godot\DND")
from dnd import state as S  # noqa: E402
from dnd.parse import parse_scene  # noqa: E402

NAMES = ["Аня", "Борис", "Света"]
bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


def entry(text, knows=(), round_number=0):
    return {"text": text, "knows": list(knows), "round": round_number}


# Что уже лежало в журнале перед раундом.
PINNED = [entry("герб Валдемара открывается только кровью его потомка", [], 2),
          entry("Аня подслушала, что амулет проклят", ["Аня"], 3)]

# Дословный блок из живого ответа модели: она переписала уже закреплённое
# и продублировала имя в текст, несмотря на прямые запреты в промпте.
REAL = """### ВСЕМ
Топор Бориса высекает искры из герба.

### ТОЛЬКО: Аня
Амулет холодит ладонь.

### ЗНАНИЕ: Аня
Амулет проклят: Аня

### СОСТОЯНИЕ: Аня
Проклята, 3 раунда"""

print("\n=== A. блок ЗНАНИЕ отброшен, остальное разобрано")
got = parse_scene(REAL, NAMES)
check("блок ЗНАНИЕ помечен отброшенным", got["dropped"] == ["ЗНАНИЕ"], got["dropped"])
check("его содержимое не уехало ни в прозу, ни в личное",
      "Амулет проклят" not in got["public"] and "проклят" not in got["private"].get("Аня", ""),
      (got["public"], got["private"]))
check("остальные блоки не пострадали",
      got["private"] == {"Аня": "Амулет холодит ладонь."}
      and got["conditions"] == {"Аня": ("Проклята", 3)},
      (got["private"], got["conditions"]))

print("\n=== B. личный блок ложится в журнал и не копится пересказами")
# Ровно то, что делает сервер: личный блок с адресатом и номером раунда.
journal = [entry(text, [name], 7) for name, text in got["private"].items()]
merged, _ = S.merge_knowledge(PINNED, journal)
check("запись добавилась", len(merged) == 3, [e["text"] for e in merged])
check("и адресована только Ане",
      [e for e in merged if "холодит" in e["text"]][0]["knows"] == ["Аня"], merged)

merged2, _ = S.merge_knowledge(merged, journal)
check("повтор того же блока список не растит", len(merged2) == 3, [e["text"] for e in merged2])
check("и не сдвигает номер раунда",
      [e for e in merged2 if "холодит" in e["text"]][0]["round"] == 7, merged2)

# Десять раундов подряд модель повторяет то же самое разными словами.
# Правило склейки СТРОГОЕ: пересказ с новой подробностью остаётся отдельной записью.
# Это осознанный выбор — потерять запись хуже, чем занять лишний слот.
state = list(PINNED)
for wording in ["Амулет проклят", "амулет на постаменте проклят", "Проклятие амулета",
                "Амулет проклят и вытягивает силы", "проклят амулет"]:
    state, _ = S.merge_knowledge(state, [entry(wording, ["Аня"], 8)])
print("      итог: " + " | ".join(e["text"] for e in state))
check("пять пересказов не дали пяти записей", len(state) < 2 + 5, len(state))
check("чистые пересказы без новых слов склеились", len(state) <= 4, [e["text"] for e in state])
check("морфология учтена: «Проклятие амулета» не отдельная запись",
      not any(e["text"] == "Проклятие амулета" for e in state), [e["text"] for e in state])
check("«проклят амулет» тоже склеился",
      not any(e["text"] == "проклят амулет" for e in state), [e["text"] for e in state])

print("\n=== C. разные записи НЕ склеиваются")
pairs = [("Борис солгал трактирщику", "Аня солгала страже"),
         ("мост через реку обрушен", "трактир «Три вепря» сгорел"),
         ("герб открывается кровью потомка", "дверь заперта на три засова"),
         ("Света обещала вернуть книгу", "Борис обещал заплатить за постой")]
for first, second in pairs:
    merged, _ = S.merge_knowledge([entry(first)], [entry(second)])
    check(f"«{first[:24]}» и «{second[:24]}» раздельно", len(merged) == 2,
          [e["text"] for e in merged])

print("\n=== C2. записи РАЗНЫХ игроков не склеиваются, даже похожие")
# Найдено на живой заглушке: «личный блок для Аня» и «личный блок для Борис» совпали
# по основам, склеились, и запись Ани стала видна Борису. Тайна дороже слота.
for first, second in [("личный блок для Аня", "личный блок для Борис"),
                      ("ты слышишь шёпот в стене", "ты слышишь шёпот в стене")]:
    merged, _ = S.merge_knowledge([entry(first, ["Аня"], 1)], [entry(second, ["Борис"], 1)])
    check(f"«{first[:26]}» у Ани и Бориса раздельно", len(merged) == 2,
          [(e["text"], e["knows"]) for e in merged])
    check("аудитории не смешались",
          {tuple(e["knows"]) for e in merged} == {("Аня",), ("Борис",)}, merged)

print("\n=== D. одно значимое слово не склеивает наугад")
merged, _ = S.merge_knowledge([entry("амулет")], [entry("амулет проклят и опасен")])
check("короткая запись сравнивается только точно", len(merged) == 2, [e["text"] for e in merged])

print("\n=== E. подробная формулировка вытесняет краткую")
merged, _ = S.merge_knowledge([entry("мост обрушен", [], 2)],
                              [entry("мост обрушен, брод южнее деревни", [], 9)])
check("осталась одна запись", len(merged) == 1, [e["text"] for e in merged])
check("и это подробная", merged[0]["text"] == "мост обрушен, брод южнее деревни", merged)
check("а раунд остался первый", merged[0]["round"] == 2, merged)

merged, _ = S.merge_knowledge([entry("мост обрушен, брод южнее деревни")],
                              [entry("мост обрушен")])
check("обратный порядок не теряет подробность",
      merged[0]["text"] == "мост обрушен, брод южнее деревни", merged)

print("\n=== F. регистр, пунктуация и лишние пробелы")
for wording in ["АМУЛЕТ ПРОКЛЯТ", "амулет  проклят!", "«амулет проклят»", "Амулет — проклят."]:
    merged, _ = S.merge_knowledge([entry("амулет проклят")], [entry(wording)])
    check(f"{wording!r:22.22} склеено", len(merged) == 1, [e["text"] for e in merged])

print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("дедупликация журнала держит настоящий вывод модели")
