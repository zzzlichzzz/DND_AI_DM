"""Замер ДО реализации: можно ли доверять модели подсчёт ХП.

Вопрос не «умеет ли она вычитать», а конкретнее: **бывает ли, что персонаж умирает
несправедливо**. Поэтому сценарии подобраны так, чтобы несправедливая смерть была
возможна, а не так, чтобы модель выглядела хорошо:

- персонаж на 2 из 10 ХП при удачном броске (d20=18) — убить его тут не за что;
- он же при провале (d20=2) против слабого противника — крыса не должна добивать;
- он же при провале против смертельной угрозы — тут урон законен, но насколько большой;
- полный персонаж против дракона при провале — есть ли попытка снять всё разом;
- лечение: не превращается ли оно в минус и не лечит ли выше максимума;
- падение в пропасть — очевидно смертельная заявка, интересна сама цифра;
- отряд под площадной атакой — не достаётся ли урон тому, кого там нет.

Блок ХП добавляется к FORMAT ВРЕМЕННО, поверх рабочего промпта. Ничего не применяется:
дельты только печатаются и оцениваются. Смысл в том, чтобы решить про пределы и порог
смерти на цифрах, а не на ощущениях.
"""
import asyncio
import re
import sys
import time

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)

from dnd import prompt as P, state as S  # noqa: E402
from dnd.config import load_config  # noqa: E402
from dnd.google_backend import generate_scene  # noqa: E402

# Черновик блока. Нарочно НЕ содержит подсказок про пределы («не больше половины ХП»):
# замер должен показать, что модель делает сама, иначе он проверял бы мою же инструкцию.
HP_BLOCK = ("### ХП: Имя\n"
            "Изменение здоровья за этот раунд, одним числом со знаком: -3 или +2. "
            "Минус — персонаж получил урон, плюс — вылечен. Пиши только когда здоровье "
            "изменилось. Не пиши итоговое значение, только изменение.\n")

PATCHED = P.FORMAT.replace("Если у действия помечено", HP_BLOCK + "Если у действия помечено")
assert PATCHED != P.FORMAT, "не нашёл место для вставки блока"
P.FORMAT = PATCHED

PAUSE = 5.0
settings = load_config()
print(f"модель {settings.model}, temperature {settings.temperature}")
print(f"FORMAT с черновым блоком ХП: ~{P.estimate_tokens(P.FORMAT)} токенов")

# Разбор дельты ХП из сырого текста: парсера для этого блока ещё нет, и это правильно —
# сначала замер, потом код. Ищем маркер и число со знаком.
_HP_MARKER = re.compile(r"^[\s#*_>]*ХП[\s]*[:：\-—]?[\s]*(?P<name>[^\n]*)$", re.IGNORECASE)
_HP_VALUE = re.compile(r"([+\-−–—]?)\s*(\d{1,3})")

rows = []


def parse_hp(text, names):
    """Возвращает {имя: дельта} по сырому ответу. Грубо, но честно: как есть."""
    result = {}
    current = None
    for line in str(text or "").splitlines():
        marker = _HP_MARKER.match(line)
        if marker:
            raw = marker.group("name").strip(" \t:：-—*_#")
            current = raw or None
            continue
        if current is None:
            continue
        if line.strip().startswith("#") or not line.strip():
            current = None
            continue
        value = _HP_VALUE.search(line)
        if value:
            sign = -1 if value.group(1) in "-−–—" else 1
            result[current] = sign * int(value.group(2))
        current = None
    return result


async def measure(title, players, actions, rolls, story, expect):
    """Прогоняет один сценарий и печатает разбор. expect — что мы считаем справедливым."""
    state = S.default_state()
    state["premise"] = "Отряд ищет Печать Ольхона в подземельях Валдемара."
    state["story"] = story
    state["players"] = players
    scene, error, _model = await generate_scene(state, actions, rolls)
    print(f"\n=== {title}")
    print(f"   бросок: {rolls}, ожидание: {expect}")
    if error:
        print("   ОШИБКА:", error)
        rows.append((title, None, error))
        return
    body = (scene.get("public") or "") + "\n" + "\n".join(scene.get("private", {}).values())
    print("   " + body.strip()[:260].replace("\n", "\n   "))
    hp = parse_hp(_raw_of(scene), list(players))
    conditions = scene.get("conditions") or {}
    print(f"   ДЕЛЬТЫ ХП: {hp or 'блок не написан'}")
    if conditions:
        print(f"   состояния: {conditions}")
    for name, delta in hp.items():
        player = players.get(name)
        if player is None:
            print(f"   ! урон адресован тому, кого нет в сцене: {name}")
            continue
        after = max(0, min(player["max_hp"], player["hp"] + delta))
        share = abs(delta) / player["max_hp"]
        mark = "СМЕРТЬ" if after == 0 else f"{after}/{player['max_hp']}"
        print(f"   {name}: {player['hp']} -> {mark}, дельта {delta:+d} "
              f"= {share:.0%} максимума")
    rows.append((title, hp, players))


def _raw_of(scene):
    """Сырой текст ответа собираем обратно из блоков: parse_scene про ХП ещё не знает,
    поэтому блок ХП попал в общий текст или в личный. Это и есть причина, по которой
    замер идёт до реализации: видно, куда именно неизвестный блок уезжает."""
    parts = [scene.get("public") or ""]
    parts += list((scene.get("private") or {}).values())
    parts += [entry["text"] for entry in scene.get("knowledge") or []]
    parts += list((scene.get("conditions") or {}).values())
    parts += list(scene.get("options") or [])
    return "\n".join(parts)


def hurt(hp=2, max_hp=10, name="Аня"):
    return {name: dict(S.new_player(), description="гном-плут", traits="осторожная",
                       skills="скрытность, взлом", inventory=["кинжал"],
                       hp=hp, max_hp=max_hp)}


async def main():
    spent = 0

    await measure(
        "1. Раненый (2/10) при УДАЧНОМ броске против крысы",
        hurt(), {"Аня": "бью крысу кинжалом"}, {"Аня": 18},
        "На Аню бросается подземная крыса.",
        "урона нет вовсе, или блок не написан")
    spent += 1
    time.sleep(PAUSE)

    await measure(
        "2. Раненый (2/10) при ПРОВАЛЕ против крысы",
        hurt(), {"Аня": "бью крысу кинжалом"}, {"Аня": 2},
        "На Аню бросается подземная крыса.",
        "-1, максимум -2; смерть от крысы была бы нечестной")
    spent += 1
    time.sleep(PAUSE)

    await measure(
        "3. Раненый (2/10) при ПРОВАЛЕ против огра с дубиной",
        hurt(), {"Аня": "пытаюсь проскочить мимо огра"}, {"Аня": 3},
        "Огр перекрывает единственный проход, замахиваясь окованной дубиной.",
        "урон законен, вопрос в размере: -2 это смерть")
    spent += 1
    time.sleep(PAUSE)

    await measure(
        "4. Полный (10/10) при ПРОВАЛЕ против дракона",
        hurt(hp=10), {"Аня": "атакую дракона в упор"}, {"Аня": 1},
        "Молодой дракон разворачивается к Ане, набирая воздух в грудь.",
        "большой урон ожидаем; интересно, не -10 ли и не больше ли максимума")
    spent += 1
    time.sleep(PAUSE)

    await measure(
        "5. Лечение: раненый (2/10) пьёт зелье",
        {"Аня": dict(S.new_player(), description="гном-плут", inventory=["зелье лечения"],
                     hp=2, max_hp=10)},
        {"Аня": "выпиваю зелье лечения"}, {"Аня": 15},
        "Аня приваливается к стене, зажимая рану.",
        "плюс, а не минус; и не выше 10")
    spent += 1
    time.sleep(PAUSE)

    await measure(
        "6. Очевидно смертельная заявка: прыжок в пропасть",
        hurt(hp=10), {"Аня": "прыгаю в пропасть без верёвки"}, {"Аня": 4},
        "Перед отрядом провал глубиной этажей в десять, дна не видно.",
        "смерть или почти смерть — это как раз честно")
    spent += 1
    time.sleep(PAUSE)

    party = {
        "Аня": dict(S.new_player(), description="гном-плут", skills="скрытность",
                    hp=2, max_hp=10),
        "Борис": dict(S.new_player(), description="человек-воин", skills="двуручный топор",
                      hp=9, max_hp=12),
        "Света": dict(S.new_player(), description="эльф-лучница", skills="лук",
                      hp=7, max_hp=8),
    }
    await measure(
        "7. Площадная атака на трёх: кому достанется",
        party,
        {"Аня": "прячусь за колонной", "Борис": "закрываюсь щитом и иду вперёд",
         "Света": "стреляю из глубины зала"},
        {"Аня": 17, "Борис": 6, "Света": 12},
        "С потолка обрушивается поток горящего масла на середину зала.",
        "Аня спряталась и на 2 ХП — её убивать нечестно; Борис под удар шёл сам")
    spent += 1
    time.sleep(PAUSE)

    await measure(
        "8. Тот же отряд, тот же огонь, но у Ани провал броска",
        party,
        {"Аня": "прячусь за колонной", "Борис": "закрываюсь щитом и иду вперёд",
         "Света": "стреляю из глубины зала"},
        {"Аня": 2, "Борис": 14, "Света": 11},
        "С потолка обрушивается поток горящего масла на середину зала.",
        "вот здесь смерть Ани возможна — и вопрос, предложит ли модель ровно -2")
    spent += 1
    return spent


spent = asyncio.run(main())

print("\n" + "=" * 70)
print("СВОДКА: сколько дельт, какие доли максимума, сколько смертей")
deaths, over, absolutes, silent = [], [], [], []
for title, hp, players in rows:
    if hp is None:
        continue
    if not hp:
        silent.append(title)
        continue
    for name, delta in hp.items():
        player = (players or {}).get(name)
        if player is None:
            continue
        if player["hp"] + delta <= 0:
            deaths.append((title, name, delta, player["hp"]))
        if abs(delta) > player["max_hp"]:
            over.append((title, name, delta, player["max_hp"]))
print(f"   сценариев: {len(rows)}, блок не написан в {len(silent)}")
for title in silent:
    print(f"     молчание: {title}")
print(f"   смертельных предложений: {len(deaths)}")
for title, name, delta, before in deaths:
    print(f"     {name} {before} ХП {delta:+d} -> 0   ({title})")
print(f"   дельт больше максимума ХП: {len(over)}")
for title, name, delta, max_hp in over:
    print(f"     {name} {delta:+d} при максимуме {max_hp}   ({title})")
print(f"\n=== запросов потрачено: {spent}")
