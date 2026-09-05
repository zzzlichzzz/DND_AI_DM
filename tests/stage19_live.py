"""Живой прогон этапа 19в-бис/19г: двигаются ли ВСЕ враги за один ответ и инициатива.

Прямая проверка жалобы: раньше за один ответ модели сдвигался ровно один враг, и на
сближение отряда уходило три единицы квоты. Здесь считаем РЕАЛЬНОЕ число запросов к
модели на один боевой раунд и число сдвинувшихся врагов, а также разбираем сырой блок
ХОД, чтобы видеть, сколько строк модель прислала.

Число запросов на раунд с введением роли ТАКТИК стало ДВА, а не одно: тактик двигает
всех врагов сразу, комментатор рассказывает по журналу боя. Важное свойство осталось тем
же — число фиксировано и не растёт с числом противников. Блок ХОД ищется в ответе
ТАКТИКА (он в раунде первый), а не в последнем ответе: в ответе комментатора его нет
по построению.

Расходует квоту: несколько запросов к Google. В run_all не входит даже с --live.
Запуск: python tests/stage19_live.py
"""
import asyncio
import inspect
import io
import os
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="dnd_live19_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_LOG_DIR"] = TMP
os.environ.setdefault("DND_SECRETS", os.path.join(ROOT, "dist", "secrets.json"))

import diag  # noqa: E402
from dnd import state as S  # noqa: E402
from dnd import prompt as P  # noqa: E402
from dnd import google_backend as GB  # noqa: E402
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
    settings = load_config()
    params = inspect.signature(GameServer.__init__).parameters
    kwargs = {}
    if "model" in params:
        kwargs["model"] = settings.model
    if "settings" in params:
        kwargs["settings"] = settings
    return GameServer(**kwargs)


# Считаем ВСЕ обращения к модели и сохраняем сырые ответы. Именно счётчик запросов —
# ответ на вопрос пользователя: один боевой раунд = один запрос, а не N.
_orig_request_text = GB.request_text
REQUESTS = []


def counting_request_text(settings, prompt, thinking_budget=0):
    raw, model = _orig_request_text(settings, prompt, thinking_budget)
    REQUESTS.append({"model": model, "raw": raw, "prompt": prompt})
    return raw, model


GB.request_text = counting_request_text


def enemies_of(battle):
    return {n: list(u["pos"]) for n, u in battle["units"].items()
            if not u.get("is_player")}


async def scenario():
    settings = load_config()
    if not settings.api_key:
        print("НЕТ КЛЮЧА: живой тест невозможен. Впиши google_api_key в dist/secrets.json.")
        sys.exit(2)

    srv = make_server()
    srv.state = S.default_state()
    person = dict(S.new_player(), class_name="воин",
                  description="орк в кольчуге с двуручным мечом")
    S.apply_stats(person, {"СИЛ": 16, "ЛОВ": 12, "ТЕЛ": 15,
                           "ИНТ": 8, "МДР": 10, "ХАР": 10})
    srv.state["players"] = {"Гром": person}
    srv.state["host"] = "Гром"
    srv.state["premise"] = "Отряд пробивается через логово гоблинов."
    writer = W()
    srv.clients[writer] = "Гром"

    # Ставим ГОТОВОЕ поле боя сразу, с тремя врагами колонной на расстоянии сближения.
    # Так первый же боевой запрос — это фаза ВЕДЕНИЯ (блок ХОД), а не построения:
    # проверяем ровно тот путь, на который жаловались.
    battle = srv.state["battle"]
    battle["active"] = True
    battle["ready"] = True
    battle["width"], battle["height"] = 20, 15
    battle["walls"] = []
    battle["terrain"] = {}
    battle["units"] = {
        "Гром": {"pos": [2, 7], "is_player": True, "speed": 6},
        "Гоблин": {"pos": [14, 6], "is_player": False, "speed": 6},
        "Гоблин 2": {"pos": [14, 7], "is_player": False, "speed": 6},
        "Гоблин 3": {"pos": [14, 8], "is_player": False, "speed": 6},
    }
    srv.state["scene_type"] = "бой"
    srv.state["story"] = ("Гоблины выстроились у дальней стены пещеры, скалят зубы "
                          "и поднимают ржавые тесаки. Гром стоит у входа.")
    # Инициатива для боя, начатого вручную (поле мы выставили руками, минуя активацию).
    report = srv.roll_battle_initiative(battle)
    print(f"=== инициатива: {srv.initiative_phrase(report)}")
    check("инициатива легла в состояние", bool(battle.get("initiative")),
          battle.get("initiative"))

    before = enemies_of(battle)
    print(f"=== враги до раунда: {before}")
    print(f"=== снимок карты в промпте:\n{P.battle_map_block(battle)}\n")

    print("=== боевой раунд: игрок бьёт, модель должна двинуть ВСЕХ гоблинов")
    requests_before = len(REQUESTS)
    srv.actions["Гром"] = "иду навстречу гоблинам и рублю ближайшего мечом"
    await srv.resolve_round()
    requests_this_round = len(REQUESTS) - requests_before

    battle = srv.state["battle"]
    after = enemies_of(battle)
    print(f"=== враги после раунда: {after}")
    print(f"=== запросов к модели за раунд: {requests_this_round}")

    # Сырой блок ХОД: его присылает ТАКТИК, а он в раунде идёт первым (server.run_tactician
    # вызывается до рассказчика). Читать REQUESTS[-1] нельзя — последний ответ раунда
    # принадлежит комментатору, и блока ХОД в нём нет по построению.
    round_requests = REQUESTS[requests_before:]
    tactician_raw = ""
    for request in round_requests:
        if "ХОД" in (request.get("raw") or ""):
            tactician_raw = request["raw"]
            break
    last_raw = tactician_raw or (round_requests[0]["raw"] if round_requests else "")
    move_scene = None
    if last_raw:
        from dnd.parse import parse_scene
        move_scene = parse_scene(last_raw, ["Гром"])
        print(f"=== блок ХОД разобран в {len(move_scene.get('moves') or [])} перемещений: "
              f"{move_scene.get('moves')}")
        has_move_marker = "ХОД" in last_raw
        print(f"=== в ответе тактика есть маркер ХОД: {has_move_marker}")

    moved_names = [n for n in before if after.get(n) != before.get(n)]
    print(f"=== реально сдвинулись: {moved_names}")

    # ГЛАВНОЕ: раунд на ГОТОВОМ поле стоит ДВУХ запросов — тактик и комментатор.
    #
    # Здесь стояло «РОВНО одного», и это была неверная мерка, а не дефект кода. Проверку
    # писал коммит 6a4b23d, роль ТАКТИК ввёл более поздний e4823be: с тех пор боевой раунд
    # намеренно разделён на два запроса (server.battle_led → run_tactician, затем
    # рассказчик по журналу боя). Число запросов замерено без сети на прошлом коммите и на
    # новом дереве — одинаково, переносом механик оно не менялось. Смысл проверки при этом
    # сохранён: запросов ФИКСИРОВАННОЕ число, а не по одному на каждого врага.
    check("боевой раунд стоил двух запросов: тактик и комментатор",
          requests_this_round == 2, requests_this_round)
    # Модель должна была прислать блок ХОД с несколькими строками. Это зависит от модели,
    # поэтому провал здесь — сигнал «модель не поняла инструкцию», а не баг кода.
    if move_scene is not None:
        check("модель прислала блок ХОД хотя бы на одного врага",
              len(move_scene.get("moves") or []) >= 1, move_scene.get("moves"))
        check("модель попыталась двинуть НЕСКОЛЬКИХ врагов за один ответ "
              "(суть починки)", len(move_scene.get("moves") or []) >= 2,
              move_scene.get("moves"))
    # А код должен был применить все законные ходы за этот единственный ответ тактика.
    check("за один запрос сдвинулось больше одного врага "
          "(раньше двигался ровно один)", len(moved_names) >= 2, moved_names)
    check("никто из врагов не залез в клетку игрока или друг друга",
          len({tuple(p) for p in after.values()}
              | {tuple(battle["units"]["Гром"]["pos"])})
          == len(after) + 1, after)
    check("все сдвинувшиеся враги приблизились к игроку",
          all(abs(after[n][0] - battle["units"]["Гром"]["pos"][0])
              <= abs(before[n][0] - 2) for n in moved_names), (before, after))

    print("\n=== журнал сервера (строки ХОД и ошибки)")
    log_file = os.path.join(TMP, "server.log")
    check("журнал создан", os.path.exists(log_file), log_file)
    if os.path.exists(log_file):
        text = io.open(log_file, encoding="utf-8").read()
        check("в журнале нет трассировок", "Traceback" not in text, "")
        for line in text.splitlines():
            if "ХОД" in line or "ERROR" in line or "инициатив" in line.lower():
                print("  ", line)

    print("\n=== второй боевой раунд: убеждаемся, что поведение стабильно")
    before2 = enemies_of(battle)
    requests_before = len(REQUESTS)
    srv.actions["Гром"] = "отступаю на шаг и рублю с замахом"
    await srv.resolve_round()
    requests_this_round = len(REQUESTS) - requests_before
    battle = srv.state["battle"]
    after2 = enemies_of(battle)
    moved2 = [n for n in before2 if after2.get(n) != before2.get(n)]
    print(f"=== раунд 2: запросов {requests_this_round}, сдвинулись {moved2}")
    print(f"=== враги: {before2} -> {after2}")
    check("второй раунд тоже двумя запросами", requests_this_round == 2,
          requests_this_round)


asyncio.run(scenario())

print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("этап 19 на живой модели: враги ходят все за один запрос, инициатива работает")
