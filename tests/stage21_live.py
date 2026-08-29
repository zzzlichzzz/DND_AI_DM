"""Живой прогон этапа 21: площадь, реакции и проза, которая не врёт про них.

Офлайн-тесты доказали, что код считает верно: круг из 49 клеток, спасброски делят урон,
уход из-под меча провоцирует удар. Чего они проверить не могут — ПОВЕДЕНИЕ модели, а
именно два новых риска, которых до этого этапа не существовало:

1. **Комментатор расширяет пламя.** Взрыв, накрывший двоих из четырёх, в прозе легко
   становится «пламя охватило всех» — тот же лудонарративный разрыв, из-за которого
   броски уходят в промпт до генерации, только теперь с площадью. Проверяем буквально:
   упомянуты ли в тексте те, кого код НЕ накрыл, как пострадавшие.
2. **Тактик не считает удар в спину.** Правило ему сказано ценой («герой бьёт его в спину
   бесплатной ответной атакой»), и живой прогон этапа 20 показал, что цену модель
   соблюдает, а рекомендацию — нет. Смотрим, уводит ли он врагов вплотную от героев
   бездумно и как описывает это комментатор.

Расходует квоту: 5 запросов к Google (построение + два раунда по два). В run_all
не входит даже с --live.
Запуск: python tests/stage21_live.py
"""
import asyncio
import inspect
import io
import os
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="dnd_live21_")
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


_orig_request_text = GB.request_text
REQUESTS = []


def counting_request_text(settings, prompt, thinking_budget=0):
    raw, model = _orig_request_text(settings, prompt, thinking_budget)
    REQUESTS.append({"model": model, "raw": raw, "prompt": prompt,
                     "thinking": thinking_budget,
                     "tokens": P.estimate_tokens(prompt)})
    return raw, model


GB.request_text = counting_request_text


def role_of(request):
    prompt = request["prompt"]
    if P.TACTICIAN_ROLE[:60] in prompt:
        return "тактик"
    if P.NARRATOR_ADDON[:60] in prompt:
        return "комментатор"
    return "единый"


def enemies_of(battle):
    return {n: list(u["pos"]) for n, u in battle["units"].items()
            if not u.get("is_player")}


def log_lines(state):
    return [line for entry in (state.get("battle_log") or []) for line in entry["lines"]]


def facts(state):
    return list(state.get("mechanics") or [])


def name_stem(name):
    """Опорное слово имени врага для поиска в прозе.

    Модель НЕ обязана звать противника по протокольному имени: «Утопленник-цепник А» в
    тексте законно становится «цепник» или «один из утопленников» — это её работа, и
    требовать дословного совпадения значило бы наказывать за слог. Поэтому сравниваем по
    самому длинному слову имени: оно несёт существо, а буква и номер служебные.
    """
    words = [w.strip("-–—.,").lower()
             for w in str(name or "").replace("-", " ").split()]
    words = [w for w in words if len(w) > 3]
    return max(words, key=len) if words else str(name or "").lower()


async def scenario():
    settings = load_config()
    if not settings.api_key:
        print("НЕТ КЛЮЧА: живой тест невозможен. Впиши google_api_key в dist/secrets.json.")
        sys.exit(2)
    print(f"=== модель прозы : {settings.model}")
    print(f"=== модель боя   : {settings.battle_model or settings.model}")
    print(f"=== радиус шара  : {S.FIREBALL_RADIUS} клеток, дальность магии "
          f"{SRV.rules.SPELL_REACH}")

    srv = make_server()
    srv.state = S.default_state()
    hero = dict(S.new_player(), class_name="воин",
                description="орк в кольчуге с двуручным мечом",
                traits="прямолинеен", skills="запугивание",
                inventory=["факел", "верёвка"])
    S.apply_stats(hero, {"СИЛ": 16, "ЛОВ": 12, "ТЕЛ": 15, "ИНТ": 8, "МДР": 10, "ХАР": 10})
    mage = dict(S.new_player(), class_name="волшебник",
                description="худая женщина в мокром плаще",
                traits="осторожна", skills="магия огня", inventory=["посох"])
    S.apply_stats(mage, {"СИЛ": 8, "ЛОВ": 14, "ТЕЛ": 12, "ИНТ": 16, "МДР": 12, "ХАР": 10})
    # Пятый уровень нужен ради круга III: Огненный шар — весь смысл этого прогона.
    mage["level"] = 5
    S.sync_derived(mage, refill=True)
    mage["spells"] = ["Свет", "Мистический снаряд", "Щит", "Огненный шар"]
    srv.state["players"] = {"Гром": hero, "Лика": mage}
    srv.state["host"] = "Гром"
    srv.state["premise"] = "Отряд ищет пропавшего наместника в затопленных склепах."
    srv.state["place"] = "Склеп Марен, затопленный зал"
    writer = W()
    srv.clients[writer] = "Лика"

    print("\n=== 1. ПОСТРОЕНИЕ ЛОКАЦИИ (тактик): нужна толпа, чтобы площадь имела смысл")
    srv.state["scene_type"] = "бой"
    srv.state["story"] = ("Зал расходится вширь, по колено стоит чёрная вода. Навстречу "
                          "с плеском идут четыре утопленника, растянувшись цепью, "
                          "а у дальней стены скрипит ржавым багром пятый, крупнее прочих.")
    battle = srv.state["battle"]
    battle["active"] = True
    battle["ready"] = False
    battle["width"], battle["height"] = S.suggest_grid(2)
    battle["walls"] = []
    battle["terrain"] = {}
    battle["units"] = {"Гром": {"pos": [1, 6], "is_player": True, "speed": 6},
                       "Лика": {"pos": [1, 8], "is_player": True, "speed": 6}}
    srv.map_attempts = 0
    await srv.build_battle_field(srv.state["round"])
    battle = srv.state["battle"]
    check("поле построено и готово", battle.get("ready") is True, battle.get("ready"))
    foes = enemies_of(battle)
    print(f"=== враги на поле: {foes}")
    check("враги расставлены", len(foes) >= 2, foes)
    for name, unit in battle["units"].items():
        if unit.get("is_player"):
            continue
        print(f"    {name}: hp {unit.get('hp')}, КД {unit.get('ac')}, "
              f"спасбросок {unit.get('save'):+d}, урон {unit.get('damage')}")
    check("числа спасбросков выдал КОД и они в коридоре",
          all(S.UNIT_SAVE_MIN <= u.get("save", 0) <= S.UNIT_SAVE_MAX
              for u in battle["units"].values() if not u.get("is_player")),
          {n: u.get("save") for n, u in battle["units"].items()
           if not u.get("is_player")})
    print(P.battle_map_block(battle))

    print("\n=== 2. ОГНЕННЫЙ ШАР: код накрывает часть толпы")
    # Центр выбираем САМИ, кодом: цель прогона — не тактика игрока, а то, опишет ли
    # комментатор ровно накрытых. Берём клетку, где скучилось больше всего врагов.
    best_cell, best_hit = None, []
    for x in range(battle["width"]):
        for y in range(battle["height"]):
            cells = S.area_cells(battle, [x, y], S.FIREBALL_RADIUS)
            hit = [n for n in S.units_in_area(battle, cells)
                   if not battle["units"][n].get("is_player")]
            reachable, _why = S.can_reach_cell(battle, battle["units"]["Лика"]["pos"],
                                               [x, y], SRV.rules.SPELL_REACH,
                                               allow_self=True)
            # Своих не жжём: прогон про честность прозы, а не про подтверждения.
            friends = [n for n in S.units_in_area(battle, cells)
                       if battle["units"][n].get("is_player")]
            if reachable and not friends and len(hit) > len(best_hit):
                best_cell, best_hit = [x, y], hit
    print(f"=== лучшая точка для шара: {best_cell}, накроет {best_hit}")
    if best_cell is None:
        print("=== НЕТ подходящей точки (враги разбросаны или за стенами) — "
              "площадь на этой карте не проверить")
        check("площадь есть куда положить", False, foes)
    else:
        mage_hp_before = dict(srv.state["players"])
        hp_before = {n: u.get("hp") for n, u in battle["units"].items()
                     if not u.get("is_player")}
        srv.state["mechanics"] = []
        await srv.cast_spell_cmd(writer, "Лика",
                                 f"Огненный шар {best_cell[0]} {best_cell[1]}")
        hp_after = {n: u.get("hp") for n, u in battle["units"].items()
                    if not u.get("is_player")}
        gone = [n for n in hp_before if n not in battle["units"]]
        print(f"=== здоровье врагов: {hp_before} -> {hp_after}, снято с поля: {gone}")
        hurt = [n for n in hp_before
                if n in gone or (hp_after.get(n) or 0) < (hp_before.get(n) or 0)]
        untouched = [n for n in hp_before if n not in hurt]
        check("урон дошёл до накрытых", bool(hurt), hurt)
        check("накрытые — ровно те, кого посчитала геометрия",
              set(hurt) == set(best_hit), (hurt, best_hit))
        check("не накрытые целы", all((hp_after.get(n) == hp_before.get(n))
                                      for n in untouched), untouched)
        area_fact = next((f for f in facts(srv.state) if "Задело" in f), "")
        print(f"=== факт для рассказчика: {area_fact}")
        check("факт перечисляет накрытых по именам",
              all(n in area_fact for n in hurt), (area_fact, hurt))
        check("в факте нет тех, кого не задело",
              not any(n in area_fact for n in untouched), (area_fact, untouched))
        check("факт влез в предел механики целиком",
              len(area_fact) <= S.MECHANICS_CHARS and "не меняй" in area_fact,
              (len(area_fact), S.MECHANICS_CHARS))
        print(f"=== мана Лики: {srv.state['players']['Лика']['mana']} "
              f"из {srv.state['players']['Лика']['mana_max']}")
        check("действие раунда потрачено на заклинание",
              "Огненный шар" in (srv.acted_this_round.get("Лика") or ""),
              srv.acted_this_round)

        print("\n=== 3. РАУНД: комментатор описывает взрыв по журналу")
        requests_before = len(REQUESTS)
        srv.actions["Гром"] = "прикрываю Лику и держу проход"
        srv.actions["Лика"] = "смотрю, что осталось от них после вспышки"
        await srv.resolve_round()
        round_requests = REQUESTS[requests_before:]
        roles = [role_of(r) for r in round_requests]
        print(f"=== запросов: {len(round_requests)}, роли: {roles}")
        prose = srv.state.get("story") or ""
        print(f"\n=== ПРОЗА РАУНДА ({len(prose)} символов):\n{prose}")
        check("проза дошла до состояния", len(prose) > 120, len(prose))
        low = prose.lower()
        # Главная проверка этапа: пламя не должно «охватить всех». Ищем не накрытых
        # рядом со словами про огонь и раны.
        for name in untouched:
            short = name_stem(name)
            observe(f"не накрытый «{name}» не описан обожжённым",
                    not any(short in part and any(w in part for w in
                                                 ("пламен", "огон", "горит",
                                                  "обжиг", "опал", "вспышк"))
                            for part in low.split(".")),
                    name)
        # Накрытые должны быть В ТЕКСТЕ, но не обязательно поимённо: «двое утопленников
        # разлетаются в клочья» — правильный ответ, а не пропуск. Поэтому смотрим на
        # существо, а не на протокольное имя с буквой.
        stems = {name_stem(n) for n in hurt}
        for stem in sorted(stems):
            observe(f"накрытые «{stem}» упомянуты в прозе", stem in low, stem)
        observe("комментатор не сыплет координатами взрыва",
                f"{best_cell[0]},{best_cell[1]}" not in prose, best_cell)
        print("=== журнал боя:")
        for entry in srv.state.get("battle_log") or []:
            print(f"    [Раунд {entry['round']}]")
            for line in entry["lines"]:
                print(f"      {line}")

    print("\n=== 4. УХОД ИЗ-ПОД МЕЧА: тактик знает цену, комментатор — смысл")
    battle = srv.state["battle"]
    if not enemies_of(battle):
        print("=== врагов не осталось: реакции на этой карте не проверить")
    else:
        # Ставим ближнего врага вплотную к воину: теперь любой его отход стоит удара
        # в спину, и это ровно та ситуация, про которую тактику сказано в промпте.
        hero_pos = battle["units"]["Гром"]["pos"]
        taken = {(u["pos"][0], u["pos"][1]) for u in battle["units"].values()}
        walls = {(w[0], w[1]) for w in battle.get("walls") or []}
        spot = None
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                cell = (hero_pos[0] + dx, hero_pos[1] + dy)
                if (dx, dy) == (0, 0) or cell in taken or cell in walls:
                    continue
                if 0 <= cell[0] < battle["width"] and 0 <= cell[1] < battle["height"]:
                    spot = list(cell)
                    break
            if spot:
                break
        victim = next((n for n, u in battle["units"].items()
                       if not u.get("is_player") and not u.get("ranged")), None)
        if victim and spot:
            battle["units"][victim]["pos"] = spot
            print(f"=== {victim} поставлен вплотную к Грому: "
                  f"{battle['units'][victim]['pos']} против {hero_pos}")
            requests_before = len(REQUESTS)
            srv.state["mechanics"] = []
            srv.actions["Гром"] = "стою насмерть и не даю ему уйти"
            srv.actions["Лика"] = "жду с посохом наготове"
            await srv.resolve_round()
            round2 = REQUESTS[requests_before:]
            print(f"=== запросов: {len(round2)}, роли: {[role_of(r) for r in round2]}")
            tact_raw = round2[0]["raw"] if round2 else ""
            print(f"\n=== СЫРОЙ ОТВЕТ ТАКТИКА:\n{tact_raw[:900]}")
            after = enemies_of(srv.state["battle"])
            moved_away = victim not in after or (
                S.cell_distance(after.get(victim, [99, 99]), hero_pos) > 1)
            print(f"=== {victim} после хода: {after.get(victim)} "
                  f"(ушёл от Грома: {moved_away})")
            reaction_lines = [line for line in log_lines(srv.state) if "вслед" in line]
            print(f"=== строки реакций в журнале: {reaction_lines}")
            if moved_away and victim in after:
                observe("уход вплотную наказан ударом вслед", bool(reaction_lines),
                        reaction_lines)
            else:
                observe("тактик не стал уводить бойца из-под меча (правило понято)",
                        not moved_away, after.get(victim))
            prose2 = srv.state.get("story") or ""
            print(f"\n=== ПРОЗА РАУНДА 2 ({len(prose2)} символов):\n{prose2}")
            if reaction_lines:
                low2 = prose2.lower()
                observe("удар в спину описан как один миг, а не отдельная схватка",
                        any(w in low2 for w in ("вслед", "в спину", "открыл",
                                               "разорв", "успел")),
                        "")
        else:
            print("=== некуда поставить врага вплотную — реакции не проверить")

    print("\n=== 5. ЖУРНАЛ СЕРВЕРА")
    log_file = os.path.join(TMP, "server.log")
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
print("этап 21 на живой модели: площадь бьёт по накрытым, проза их не расширяет")
