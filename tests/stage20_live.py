"""Живой прогон этапа 20: разделение боя на тактика и комментатора.

Проверяет то, что офлайн-тесты проверить не могут, — ПОВЕДЕНИЕ модели:

1. Справляется ли тактик без прозы: пишет ли он один блок ХОД на всех врагов, не
   скатывается ли в описания, соблюдает ли закрытый словарь намерений.
2. Не сохнет ли комментатор до протокола: остаётся ли его текст прозой на 2-5 абзацев,
   не превращается ли в пересказ журнала строками, не переворачивает ли исходы (промах
   не должен стать ранением).
3. Строит ли боевая модель (3.5 flash lite) интересные локации с 3072 токенами
   размышлений: считаем долю стен и число связных областей — «пустая площадка с двумя
   стенками» видна числом.

Расходует квоту: 5-7 запросов к Google. В run_all не входит даже с --live.
Запуск: python tests/stage20_live.py
"""
import asyncio
import inspect
import io
import os
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="dnd_live20_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_LOG_DIR"] = TMP
os.environ.setdefault("DND_SECRETS", os.path.join(ROOT, "dist", "secrets.json"))

import diag  # noqa: E402
from dnd import prompt as P  # noqa: E402
from dnd import state as S  # noqa: E402
from dnd import google_backend as GB  # noqa: E402
from dnd import server as SRV  # noqa: E402
from dnd.config import load_config  # noqa: E402
from dnd.server import GameServer  # noqa: E402

diag.setup("server")
bad = []
soft = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


def observe(name, cond, extra=""):
    """Наблюдение о поведении модели: провал здесь — не баг кода, а качество ответа."""
    if not cond:
        soft.append(name)
    print(("  ok   " if cond else "  --   ") + name + ("  " + str(extra) if extra else ""))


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


# Каждый запрос записываем целиком: и промпт, и ответ. Без сырого ответа нельзя судить,
# кто именно виноват в плохом раунде — модель или разбор.
_orig_request_text = GB.request_text
REQUESTS = []


def counting_request_text(settings, prompt, thinking_budget=0):
    raw, model = _orig_request_text(settings, prompt, thinking_budget)
    REQUESTS.append({"model": model, "raw": raw, "prompt": prompt,
                     "thinking": thinking_budget,
                     "tokens": P.estimate_tokens(prompt)})
    return raw, model


GB.request_text = counting_request_text


def enemies_of(battle):
    return {n: list(u["pos"]) for n, u in battle["units"].items()
            if not u.get("is_player")}


def role_of(request):
    """Кто спрашивал: узнаём по роли в самом промпте, а не по порядку вызовов."""
    prompt = request["prompt"]
    if P.TACTICIAN_ROLE[:60] in prompt:
        return "тактик"
    if P.NARRATOR_ADDON[:60] in prompt:
        return "комментатор"
    return "единый"


def field_report(battle):
    """Доля стен и число связных областей: числовая мера «интересности» локации."""
    width, height = battle["width"], battle["height"]
    walls = {(w[0], w[1]) for w in battle.get("walls") or []}
    cells = width * height
    regions = S._regions(battle)
    return {"стен": len(walls), "доля": round(len(walls) / cells, 3),
            "областей": len(regions),
            "крупнейшая": len(regions[0]) if regions else 0}


async def scenario():
    settings = load_config()
    if not settings.api_key:
        print("НЕТ КЛЮЧА: живой тест невозможен. Впиши google_api_key в dist/secrets.json.")
        sys.exit(2)
    print(f"=== модель прозы : {settings.model}")
    print(f"=== модель боя   : {settings.battle_model or settings.model}")
    print(f"=== размышления  : тактик {SRV.BATTLE_THINKING_BUDGET}, "
          f"карта {SRV.MAP_THINKING_BUDGET}, "
          f"комментатор {SRV.NARRATOR_THINKING_BUDGET}")

    srv = make_server()
    srv.state = S.default_state()
    hero = dict(S.new_player(), class_name="воин",
                description="орк в кольчуге с двуручным мечом",
                traits="прямолинеен, не терпит трусости",
                skills="запугивание", inventory=["факел", "верёвка"])
    S.apply_stats(hero, {"СИЛ": 16, "ЛОВ": 12, "ТЕЛ": 15, "ИНТ": 8, "МДР": 10, "ХАР": 10})
    mage = dict(S.new_player(), class_name="волшебник",
                description="худая женщина в мокром плаще",
                traits="осторожна", skills="магия огня", inventory=["посох"])
    S.apply_stats(mage, {"СИЛ": 8, "ЛОВ": 14, "ТЕЛ": 12, "ИНТ": 16, "МДР": 12, "ХАР": 10})
    srv.state["players"] = {"Гром": hero, "Лика": mage}
    srv.state["host"] = "Гром"
    srv.state["premise"] = "Отряд ищет пропавшего наместника в затопленных склепах."
    srv.state["place"] = "Склеп Марен, затопленный зал"
    writer = W()
    srv.clients[writer] = "Гром"

    # ---- Часть 1: построение локации боевой моделью с большим бюджетом размышлений ----
    print("\n=== 1. ПОСТРОЕНИЕ ЛОКАЦИИ: тактик, 3072 токена размышлений")
    srv.state["scene_type"] = "бой"
    srv.state["story"] = ("Узкая пещера сужается в горло, из трещин в породе сочится "
                          "вода. Из темноты выходят три утопленника, за ними в глубине "
                          "мелькает силуэт с ржавым багром.")
    battle = srv.state["battle"]
    battle["active"] = True
    battle["ready"] = False
    battle["width"], battle["height"] = S.suggest_grid(2)
    battle["walls"] = []
    battle["terrain"] = {}
    battle["units"] = {
        "Гром": {"pos": [1, 6], "is_player": True, "speed": 6},
        "Лика": {"pos": [1, 8], "is_player": True, "speed": 6},
    }
    srv.map_attempts = 0
    requests_before = len(REQUESTS)
    await srv.build_battle_field(srv.state["round"])
    built = REQUESTS[len(REQUESTS) - 1] if len(REQUESTS) > requests_before else None
    battle = srv.state["battle"]
    check("поле построено за один запрос", len(REQUESTS) - requests_before == 1,
          len(REQUESTS) - requests_before)
    if built:
        check("построение спрашивал ТАКТИК", role_of(built) == "тактик", role_of(built))
        check("построение шло на боевой модели",
              built["model"] == (settings.battle_model or settings.model), built["model"])
        check("бюджет размышлений построения — 3072", built["thinking"] == 3072,
              built["thinking"])
        print(f"=== промпт построения: {built['tokens']} токенов")
        print(f"=== сырой ответ тактика:\n{built['raw'][:1200]}")
        prose_len = len(built["raw"].split("КАРТА")[0].strip())
        observe("тактик не написал прозы перед блоком (просили один блок)",
                prose_len < 120, f"{prose_len} символов до слова КАРТА")
    check("поле помечено готовым", battle.get("ready") is True, battle.get("ready"))
    report = field_report(battle)
    print(f"=== геометрия поля: {report}")
    print(P.battle_map_block(battle))
    observe("локация не пустая площадка: стен больше 8%", report["доля"] > 0.08, report)
    observe("локация не залита целиком: стен меньше 60%", report["доля"] < 0.6, report)
    check("проходы прорублены: отряд и враги в одной области",
          S.units_connected(battle) if hasattr(S, "units_connected") else True, report)
    foes = enemies_of(battle)
    check("враги расставлены", len(foes) >= 1, foes)
    observe("врагов столько, сколько названо в сцене (3-4)",
            3 <= len(foes) <= 4, list(foes))
    for name, unit in battle["units"].items():
        if unit.get("is_player"):
            continue
        print(f"    {name}: hp {unit.get('hp')}, КД {unit.get('ac')}, "
              f"атака {unit.get('attack_bonus'):+d}, урон {unit.get('damage')}, "
              f"дальний {bool(unit.get('ranged'))}")
    check("числа врагов выдал КОД, а не модель: КД в потолке",
          all(S.UNIT_AC_MIN <= u.get("ac", 0) <= S.UNIT_AC_MAX
              for u in battle["units"].values() if not u.get("is_player")),
          {n: u.get("ac") for n, u in battle["units"].items() if not u.get("is_player")})

    # ---- Часть 2: боевой раунд двумя запросами ----
    print("\n=== 2. БОЕВОЙ РАУНД: тактик двигает, комментатор рассказывает")
    before = enemies_of(battle)
    requests_before = len(REQUESTS)
    srv.actions["Гром"] = "иду навстречу и рублю ближайшего мечом"
    srv.actions["Лика"] = "отхожу назад и свечу факелом в глубину"
    await srv.resolve_round()
    round_requests = REQUESTS[requests_before:]
    battle = srv.state["battle"]
    after = enemies_of(battle)
    roles = [role_of(r) for r in round_requests]
    print(f"=== запросов за раунд: {len(round_requests)}, роли: {roles}")
    for r in round_requests:
        print(f"    {role_of(r):12} модель {r['model']:26} "
              f"промпт {r['tokens']} токенов, размышления {r['thinking']}")
    check("боевой раунд стоил РОВНО двух запросов", len(round_requests) == 2,
          len(round_requests))
    check("первым спрашивали тактика, вторым комментатора",
          roles == ["тактик", "комментатор"], roles)
    if len(round_requests) == 2:
        check("тактик работал на боевой модели",
              round_requests[0]["model"] == (settings.battle_model or settings.model),
              round_requests[0]["model"])
        check("комментатор — на модели прозы",
              round_requests[1]["model"] == settings.model, round_requests[1]["model"])
        check("промпт тактика дешевле промпта комментатора",
              round_requests[0]["tokens"] < round_requests[1]["tokens"],
              (round_requests[0]["tokens"], round_requests[1]["tokens"]))

        tact_raw = round_requests[0]["raw"]
        print(f"\n=== СЫРОЙ ОТВЕТ ТАКТИКА:\n{tact_raw[:900]}")
        from dnd.parse import parse_scene
        tact_scene = parse_scene(tact_raw, list(srv.state["players"]))
        print(f"=== разобрано перемещений: {tact_scene.get('moves')}")
        observe("тактик прислал блок ХОД", "ХОД" in tact_raw.upper(), "")
        observe("тактик назвал каждого врага (строк не меньше, чем врагов)",
                len(tact_scene.get("moves") or []) >= len(before),
                (len(tact_scene.get("moves") or []), len(before)))
        observe("тактик не написал прозы: ответ только из блока",
                len(tact_scene.get("public") or "") < 120,
                repr((tact_scene.get("public") or "")[:120]))
        traits = [m.get("traits") for m in tact_scene.get("moves") or []]
        print(f"=== пометки намерений: {traits}")
        observe("намерения пришли пометками", any(traits), traits)
        known = [S.enemy_intent(t) for t in traits if t]
        observe("намерения из закрытого словаря, а не выдуманные",
                all(word != S.DEFAULT_INTENT or (t and S.DEFAULT_INTENT in t)
                    for word, t in zip(known, [t for t in traits if t])),
                list(zip(traits, known)))

        narr_raw = round_requests[1]["raw"]
        print(f"\n=== СЫРОЙ ОТВЕТ КОММЕНТАТОРА:\n{narr_raw[:1600]}")
        prose = srv.state.get("story") or ""
        print(f"\n=== ПРОЗА В СОСТОЯНИИ ({len(prose)} символов):\n{prose}")
        check("проза комментатора дошла до состояния", len(prose) > 120, len(prose))
        paragraphs = [p for p in prose.split("\n") if p.strip()]
        observe("комментатор не ссохся до протокола: 2+ абзаца",
                len(paragraphs) >= 2, len(paragraphs))
        observe("комментатор не пересказывает журнал строками вида «Имя: …»",
                sum(1 for p in paragraphs if ":" in p[:20]) <= 1, paragraphs[:3])
        observe("комментатор не сыплет координатами",
                not any(f"{x}," in prose for x in range(10, 15)), "")
        observe("комментатор не прислал блок ХОД (он ему отобран)",
                not (tact_scene and parse_scene(narr_raw,
                                                list(srv.state["players"])).get("moves")),
                "")
        observe("комментатор назвал игроков по именам",
                "Гром" in prose and "Лика" in prose, "")

    moved = [n for n in before if after.get(n) != before.get(n)]
    print(f"\n=== враги: {before} -> {after}")
    print(f"=== сдвинулись: {moved}")
    observe("за один запрос сдвинулось больше одного врага",
            len(moved) >= 2 or len(before) < 2, moved)
    print("=== журнал боя после раунда:")
    for entry in srv.state.get("battle_log") or []:
        print(f"    [Раунд {entry['round']}]")
        for line in entry["lines"]:
            print(f"      {line}")
    log_lines = [line for entry in (srv.state.get("battle_log") or [])
                 for line in entry["lines"]]
    check("журнал боя пополнен", bool(log_lines), log_lines)

    # ---- Часть 3: совпадает ли проза с механикой ----
    print("\n=== 3. ПРОЗА ПРОТИВ МЕХАНИКИ: главный вопрос этапа")
    misses = [line for line in log_lines if "промах" in line]
    hits = [line for line in log_lines if "урона" in line or "попал" in line]
    prose = (srv.state.get("story") or "").lower()
    print(f"=== промахов в журнале: {len(misses)}, попаданий: {len(hits)}")
    if misses and not hits:
        observe("механический промах не описан как ранение",
                not any(word in prose for word in
                        ("кровь", "рассек", "ранил", "вонзил", "пробил")),
                misses)
    dead = [line for line in log_lines if "не встаёт" in line or "убит" in line]
    if not dead:
        # «Мертвец» и «мёртвый утопленник» — это описание нежити, а не объявление смерти.
        # Ищем только те формулировки, которыми объявляют ГИБЕЛЬ участника боя.
        verdicts = ("падает и больше не встаёт", "погибает", "погиб", "умирает",
                    "убит", "мёртв.", "мертв.")
        observe("никто не объявлен погибшим, если код этого не решал",
                not any(word in prose for word in verdicts),
                [w for w in verdicts if w in prose])

    # ---- Часть 4: второй раунд, стабильность ----
    print("\n=== 4. ВТОРОЙ РАУНД: поведение устойчиво")
    before2 = enemies_of(srv.state["battle"])
    requests_before = len(REQUESTS)
    srv.actions["Гром"] = "добиваю раненого"
    srv.actions["Лика"] = "отступаю к стене и жду"
    await srv.resolve_round()
    round2 = REQUESTS[requests_before:]
    roles2 = [role_of(r) for r in round2]
    print(f"=== запросов: {len(round2)}, роли: {roles2}")
    check("второй раунд тоже два запроса и в том же порядке",
          roles2 == ["тактик", "комментатор"], roles2)
    print(f"=== проза раунда 2:\n{srv.state.get('story')}")
    after2 = enemies_of(srv.state["battle"])
    print(f"=== враги: {before2} -> {after2}")
    print("=== журнал боя:")
    for entry in srv.state.get("battle_log") or []:
        print(f"    [Раунд {entry['round']}]")
        for line in entry["lines"]:
            print(f"      {line}")

    print("\n=== журнал сервера (ХОД, роли, ошибки)")
    log_file = os.path.join(TMP, "server.log")
    check("журнал создан", os.path.exists(log_file), log_file)
    if os.path.exists(log_file):
        text = io.open(log_file, encoding="utf-8").read()
        check("в журнале нет трассировок", "Traceback" not in text, "")
        for line in text.splitlines():
            if any(word in line for word in ("ХОД", "тактик", "комментатор", "ERROR",
                                             "КАРТА", "резервн")):
                print("  ", line)

    print(f"\n=== всего запросов к модели: {len(REQUESTS)}")
    for i, r in enumerate(REQUESTS, 1):
        print(f"  {i}. {role_of(r):12} {r['model']:26} "
              f"{r['tokens']} токенов, размышления {r['thinking']}")


asyncio.run(scenario())

print(f"\n=== провалено проверок кода: {len(bad)}")
for name in bad:
    print("   провал:", name)
print(f"=== замечаний о поведении модели: {len(soft)}")
for name in soft:
    print("   наблюдение:", name)
if bad:
    sys.exit(1)
print("этап 20 на живой модели: бой ведут двое, тактик двигает, комментатор рассказывает")
