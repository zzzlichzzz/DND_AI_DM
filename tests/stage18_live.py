"""Живой прогон боя: модель объявляет бой, строит поле, игрок ходит. Расходует квоту.

Не входит в run_all даже с --live: два-три запроса к модели и запись в журнал.
Запуск: python tests/stage18_live.py
"""
import asyncio
import inspect
import io
import os
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="dnd_live18_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_LOG_DIR"] = TMP
os.environ.setdefault("DND_SECRETS", os.path.join(ROOT, "dist", "secrets.json"))

import diag  # noqa: E402
from dnd import state as S  # noqa: E402
from dnd.config import load_config  # noqa: E402
from dnd.server import GameServer  # noqa: E402

diag.setup("server")
bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


class W:
    def __init__(self):
        self.sent = []

    def write(self, data):
        self.sent.append(data)

    async def drain(self):
        pass

    def get_extra_info(self, *_a):
        return ("1.2.3.4", 1)

    def is_closing(self):
        return False


def make_server():
    """Собирает сервер, не завися от точной сигнатуры __init__."""
    settings = load_config()
    params = inspect.signature(GameServer.__init__).parameters
    kwargs = {}
    if "model" in params:
        kwargs["model"] = settings.model
    if "settings" in params:
        kwargs["settings"] = settings
    return GameServer(**kwargs)


async def scenario():
    srv = make_server()
    srv.state = S.default_state()
    person = dict(S.new_player(), class_name="волшебник",
                  description="эльф в мокрой мантии",
                  stat_offer=[15, 14, 13, 12, 11, 10])
    S.apply_stats(person, {"СИЛ": 10, "ЛОВ": 14, "ТЕЛ": 13,
                           "ИНТ": 15, "МДР": 12, "ХАР": 11})
    srv.state["players"] = {"Лич": person}
    srv.state["host"] = "Лич"
    srv.state["premise"] = "Отряд ищет реликвию в затопленном склепе."
    srv.state["story"] = ("Лич спускается по залитой водой лестнице. Из темноты "
                          "слышен плеск и скрежет костей: навстречу поднимаются "
                          "три утопленника.")
    writer = W()
    srv.clients[writer] = "Лич"

    print("=== манна после создания персонажа")
    check("пул полон, а не ноль",
          person["mana"] == person["mana_max"] and person["mana_max"] > 0,
          f"{person['mana']}/{person['mana_max']}")
    check("HP полное с учётом ТЕЛ",
          person["hp"] == S.effective_max_hp(person),
          f"{person['hp']}/{S.effective_max_hp(person)}")

    print("\n=== раунд 1: модель должна объявить бой")
    srv.actions["Лич"] = "поднимаю посох и готовлюсь к драке"
    await srv.resolve_round()
    battle = srv.state["battle"]
    print(f"   тип сцены: {srv.state['scene_type']}, бой активен: {battle['active']}")
    if not battle["active"]:
        print("   модель боя не объявила — включаю вручную (проверяем механику, не модель)")
        await srv.battle_cmd(writer, "Лич", "start")
        battle = srv.state["battle"]
    check("карта включена", battle["active"] is True)
    # ready может быть уже True: с build_battle_field поле строится ТЕМ ЖЕ ходом,
    # что объявлен бой, отдельным запросом. Раньше схема была двухфазной (объявили —
    # построили следующим раундом), и тест ждал ready=False; теперь принимаем оба
    # исхода, а построенность проверяем ниже.
    print(f"   поле готово сразу: {battle['ready']} (build_battle_field)")
    check("игрок поставлен на карту", "Лич" in battle["units"], battle["units"])

    print("\n=== добираем построение, если поле ещё не готово")
    # Модель может прислать пустой блок или заливку стенами: тогда сервер просит
    # построение снова. Даём столько раундов, сколько разрешено попыток.
    attempts = 1
    while not battle["ready"] and attempts < 4:
        attempts += 1
        print(f"   поле не готово, раунд построения №{attempts}")
        srv.actions["Лич"] = "оглядываю склеп"
        await srv.resolve_round()
        battle = srv.state["battle"]
        enemies = {n: u["pos"] for n, u in battle["units"].items()
                   if not u.get("is_player")}
        print(f"   сетка {battle['width']}x{battle['height']}, стен {len(battle['walls'])}, "
              f"враги: {enemies}")
    enemies = {n: u["pos"] for n, u in battle["units"].items()
               if not u.get("is_player")}
    print(f"   сетка {battle['width']}x{battle['height']}, стен {len(battle['walls'])}, "
          f"местность {sum(len(v) for v in battle['terrain'].values())}")
    print(f"   враги при построении: {enemies}")
    # Дистанцию сближения проверяем ИМЕННО здесь, сразу после построения, до боевых
    # раундов: как только пойдут раунды с блоком ХОД, враги начнут приближаться, и
    # «дистанция для сближения» станет измерять уже сомкнувшийся строй, а не расстановку.
    gaps_built = [max(abs(p[0] - battle["units"]["Лич"]["pos"][0]),
                      abs(p[1] - battle["units"]["Лич"]["pos"][1]))
                  for p in enemies.values()]
    check("поле построено", battle["ready"] is True)
    check("на поле есть противники", len(enemies) > 0, enemies)
    check("игрок остался на месте после постройки", "Лич" in battle["units"])
    check("ни один враг не стоит в стене",
          not any(list(pos) in battle["walls"] for pos in enemies.values()))
    check("враги не в одной клетке с игроком",
          battle["units"]["Лич"]["pos"] not in list(enemies.values()))
    check("стены не запечатали отряд от противников",
          S.units_connected(battle),
          {"стен": len(battle["walls"]), "юниты": {n: u["pos"]
                                                   for n, u in battle["units"].items()}})
    check("стены не залили карту",
          len(battle["walls"]) <= battle["width"] * battle["height"]
          * S.MAP_WALL_SHARE_MAX, len(battle["walls"]))
    # Дистанция сближения замерена при построении (gaps_built): модель ставит врагов
    # в 4..10 клетках, но код держит верхнюю границу, подтягивая слишком далёких. Нижняя
    # граница — не жёсткое правило, а пожелание: если модель поставила вплотную, это
    # видно в логе, но бой всё равно играбелен. Поэтому здесь ПЕЧАТАЕМ, а не валим тест.
    print(f"   дистанции при построении: {gaps_built} "
          f"(целевой коридор {S.BATTLE_MIN_ENEMY_GAP}..{S.BATTLE_MAX_ENEMY_GAP})")
    if not all(g >= S.BATTLE_MIN_ENEMY_GAP for g in gaps_built):
        print("   ВНИМАНИЕ: модель поставила врага ближе минимума — бой начнётся "
              "почти вплотную. Не баг кода, но замер для промпта.")
    check("хотя бы один враг в пределах верхней границы дистанции",
          any(g <= S.BATTLE_MAX_ENEMY_GAP for g in gaps_built), gaps_built)

    print("\n=== перемещение игрока по проводу")
    view = srv.state_for("Лич")
    reach = view["reach"]
    print(f"   достижимых клеток: {len(reach)}")
    check("сервер прислал радиус хода", len(reach) > 0)
    if reach:
        target = reach[len(reach) // 2]
        srv.actions.clear()
        await srv.battle_cmd(writer, "Лич", f"move Лич {target[0]} {target[1]}")
        moved = battle["units"]["Лич"]["pos"]
        check("игрок переместился", moved == list(target), (moved, target))
        second = reach[0]
        await srv.battle_cmd(writer, "Лич", f"move Лич {second[0]} {second[1]}")
        check("вторая перестановка тоже принята (лимита нет)",
              battle["units"]["Лич"]["pos"] == list(second),
              battle["units"]["Лич"]["pos"])
        srv.actions["Лич"] = "заявка отправлена"
        errors_before = len([m for m in writer.sent if b"error" in m])
        await srv.battle_cmd(writer, "Лич", "move Лич 0 0")
        check("после заявки позиция закрыта",
              len([m for m in writer.sent if b"error" in m]) > errors_before)

    print("\n=== журнал сервера")
    log_file = os.path.join(TMP, "server.log")
    check("журнал создан", os.path.exists(log_file), log_file)
    if os.path.exists(log_file):
        text = io.open(log_file, encoding="utf-8").read()
        check("в журнале нет трассировок", "Traceback" not in text)
        for line in text.splitlines():
            if "КАРТА" in line or "ERROR" in line:
                print("  ", line)


asyncio.run(scenario())

print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("этап 18 на живой модели в порядке")
