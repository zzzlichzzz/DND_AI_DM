"""Живой замер этапа 25, шаг 2: третье слово и метка снаряжения врага.

Проверяются ровно две вещи, которых офлайн-тест увидеть не может, и обе названы риском
в DESIGN до реализации:

1. **ПОНИМАЕТ ЛИ МОДЕЛЬ ТРЕТЬЕ СЛОВО.** Два слова в скобках блока КАРТА она держит с
   этапа 19, но третье — новое, и умолчание у него ЗВЕРЬ. Если модель слово забудет,
   отряд не найдёт ни оружия, ни монет: код честно ответит «не знаю». Замер отвечает не
   «сломалось ли», а «сколько врагов из названных получили природу от модели».

2. **ДЕРЖИТ ЛИ ОНА МЕТКУ «СНАРЯЖЕНИЕ».** Метка добавлена против конкретной ошибки: гоблин
   с КД 15 (кожа со щитом) описывался «в лохмотьях», а потом с него падал доспех. Теперь
   названия едут в снимок карты, и проза обязана совпасть. Опасны ДВА исхода: модель метку
   игнорирует (лохмотья остаются) или, наоборот, одевает в доспех зверя, у которого метки
   нет вовсе.

Третья проверка — ЦИФРЫ. Ни КД, ни формул урона в снимке нет, и называть их модель не
вправе: «его кольчуга держит удары не хуже пятнадцатого класса» — это пересказ механики,
которого игрок видеть не должен.

Затраты: 3 запроса (построение поля тактиком + два раунда прозы). Ответы печатаются
целиком: вердикт по ключевым словам слабый, читает человек (урок MEASUREMENTS —
«замер без чтения глазами даёт ложные и провалы, и успехи»).
"""
import asyncio
import inspect
import re
import sys
import time

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)

from dnd import google_backend as GB, loot as L, prompt as P, state as S  # noqa: E402
from dnd.config import load_config  # noqa: E402
from dnd.google_backend import generate_scene  # noqa: E402
from dnd.server import GameServer  # noqa: E402

PAUSE = 5.0

# Слова про лохмотья и наготу. Это и есть та ошибка, ради которой метка заведена: они
# уместны у зверя и у нежити без снаряжения, но НЕ у врага, которому код дал доспех.
RAGS = ("лохмот", "рванье", "рван", "тряп", "отреп", "нищенск", "полуголы", "обнажен",
        "без доспех", "без брони", "голая кожа", "голое тело")
# Слова, которыми называют доспех и оружие. Нужны, чтобы поймать обратную ошибку —
# доспех на звере, у которого метки нет.
ARMOR_WORDS = ("доспех", "броня", "брон", "кольчуг", "панцир", "нагрудник", "шлем",
               "наплечник", "щит", "латы")
# Пересказ механики: число рядом со словом о защите или уроне. Ни КД, ни формул в снимке
# нет, поэтому любое такое число взято из воздуха.
MECH_WORDS = ("класс брони", "кд", "защит", "урон", "кубик", "бросок", "модификатор")

bad = []
soft = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


def observe(name, cond, extra=""):
    """Наблюдение о поведении модели: провал здесь — качество ответа, а не баг кода."""
    if not cond:
        soft.append(name)
    print(("  ok   " if cond else "  --   ") + name + ("  " + str(extra) if extra else ""))


def yo(text):
    return str(text).casefold().replace("ё", "е")


def has_stem(text, stem):
    """Есть ли слово с таким НАЧАЛОМ. Не подстрока где угодно.

    Урок этапов 8, 23 и 24: подстрока «меч» находится в «клеймом», «обрыв» в «обрывок».
    Здесь особенно важно для «брон» — оно есть в «бронзовый».
    """
    return re.search(r"(?<![а-яё])" + re.escape(yo(stem)), yo(text)) is not None


def sentences(text):
    return [part.strip() for part in re.split(r"[.!?\n]", yo(text)) if part.strip()]


def about(text, word):
    """Предложения, где упомянуто это слово. Для чтения глазами."""
    return [part for part in sentences(text) if has_stem(part, word)]


def rags_near(text, name):
    """Лохмотья В ПРЕДЛОЖЕНИИ ПРО ЭТОГО врага. Пары (слово, фраза).

    Именно рядом с именем: «лохмотья» в описании нищего у ворот к делу не относятся,
    и требовать от рассказчика не упоминать тряпье вовсе было бы запретом описывать место.
    """
    hits = []
    for part in sentences(text):
        if not has_stem(part, name):
            continue
        for stem in RAGS:
            if has_stem(part, stem):
                hits.append((stem, part))
    return hits


def armor_near(text, name):
    """Слова про доспех в предложении про этого врага. Пары (слово, фраза)."""
    hits = []
    for part in sentences(text):
        if not has_stem(part, name):
            continue
        for stem in ARMOR_WORDS:
            if has_stem(part, stem):
                hits.append((stem, part))
    return hits


def mech_numbers(text):
    """Числа рядом со словами о механике. Пары (фраза, числа)."""
    hits = []
    for part in sentences(text):
        if not any(has_stem(part, mark) for mark in MECH_WORDS):
            continue
        digits = re.findall(r"\d+", part)
        if digits:
            hits.append((part, digits))
    return hits


def whole_text(scene):
    return (scene.get("public") or "") + " " \
        + " ".join((scene.get("private") or {}).values())


def show(scene):
    print("   --- ВСЕМ ---")
    print("   " + (scene.get("public") or "").replace("\n", "\n   "))
    for name, text in (scene.get("private") or {}).items():
        print(f"   --- ТОЛЬКО {name} ---")
        print("   " + text.replace("\n", "\n   "))
    if scene.get("dropped"):
        print("   отброшенные блоки:", scene["dropped"])
    if scene.get("warnings"):
        print("   предупреждения:", scene["warnings"])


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


# Каждый запрос записываем целиком: без сырого ответа нельзя судить, кто виноват —
# модель или разбор.
_orig_request_text = GB.request_text
REQUESTS = []


def counting_request_text(settings, prompt, thinking_budget=0):
    raw, model = _orig_request_text(settings, prompt, thinking_budget)
    REQUESTS.append({"model": model, "raw": raw, "prompt": prompt,
                     "thinking": thinking_budget})
    return raw, model


GB.request_text = counting_request_text


def party():
    """Отряд из двоих. Снаряжение надето игровым путём, как в normalize."""
    hero = dict(S.new_player(), class_name="воин", description="человек-наёмник",
                traits="прямолинеен", skills="запугивание", hp=22, max_hp=22)
    S.apply_stats(hero, {"СИЛ": 16, "ЛОВ": 12, "ТЕЛ": 15, "ИНТ": 9, "МДР": 10, "ХАР": 10})
    hero["inventory"], _ = S.apply_items([], [{"add": True, "item": "длинный меч"},
                                              {"add": True, "item": "кольчужная рубаха"}])
    S.equip_item(hero, "длинный меч")
    S.equip_item(hero, "кольчужная рубаха")
    rogue = dict(S.new_player(), class_name="плут", description="гном-плут",
                 traits="осторожная", skills="скрытность, взлом", hp=15, max_hp=18)
    S.apply_stats(rogue, {"СИЛ": 10, "ЛОВ": 16, "ТЕЛ": 12, "ИНТ": 12, "МДР": 10,
                          "ХАР": 12})
    rogue["inventory"], _ = S.apply_items([], [{"add": True, "item": "короткий лук"},
                                               {"add": True, "item": "стрелы"},
                                               {"add": True, "item": "кожаный доспех"}])
    S.equip_item(rogue, "короткий лук")
    S.equip_item(rogue, "кожаный доспех")
    return {"Гром": hero, "Аня": rogue}


async def scenario():
    settings = load_config()
    print(f"модель прозы: {settings.model}")
    print(f"модель боя  : {settings.battle_model or settings.model}")
    spent = 0

    srv = make_server()
    srv.state = S.default_state()
    srv.state["players"] = party()
    srv.state["host"] = "Гром"
    srv.state["premise"] = "Отряд ищет пропавший обоз в старом лесу у тракта."
    srv.state["place"] = "Лесная просека у тракта"
    writer = W()
    srv.clients[writer] = "Гром"

    # ---- Без запроса: что просят у модели и что она увидит ----
    print("\n=== состав промпта (без запроса)")
    check("блок КАРТА просит третье слово", "разумный|зверь" in P.MAP_ASK, "")
    check("и показывает его примером",
          "(обычный, дальний, разумный)" in P.MAP_ASK, "")
    check("оговорка про метку врага стоит в ROLE",
          "«снаряжение»" in P.ROLE and "нет метки" in P.ROLE, "")

    if not settings.api_key:
        print("\nКлюча нет: живые запросы пропущены, состав промпта проверен.")
        return spent

    # ---- Запрос 1: тактик строит поле. Смотрим, назвал ли он третье слово ----
    print("\n=== запрос 1: построение поля — назовёт ли тактик природу врагов")
    # Сцена нарочно смешанная: гуманоиды И зверь. Если модель ставит одно слово всем
    # подряд, это видно только на смеси.
    srv.state["scene_type"] = "бой"
    srv.state["story"] = ("Из подлеска выходят трое разбойников в кожаных куртках, "
                          "у одного лук. Рядом с ними, припадая к земле, крадутся "
                          "два тощих волка.")
    battle = srv.state["battle"]
    battle["active"] = True
    battle["ready"] = False
    battle["width"], battle["height"] = S.suggest_grid(2)
    battle["walls"] = []
    battle["terrain"] = {}
    battle["units"] = {"Гром": {"pos": [1, 6], "is_player": True, "speed": 6},
                       "Аня": {"pos": [1, 8], "is_player": True, "speed": 6}}
    srv.map_attempts = 0
    await srv.build_battle_field(1)
    spent += 1
    raw = REQUESTS[-1]["raw"] if REQUESTS else ""
    print("   --- сырой ответ тактика ---")
    print("   " + str(raw).replace("\n", "\n   "))
    enemies = {name: unit for name, unit in battle["units"].items()
               if not unit.get("is_player")}
    check("поле построено, враги стоят", bool(enemies), list(battle["units"]))
    if not enemies:
        return spent
    print("   --- что получилось у кода ---")
    for name, unit in enemies.items():
        print(f"   {name}: тир {unit.get('source')}, "
              f"{'дальний' if unit.get('ranged') else 'ближний'}, "
              f"природа {unit.get('nature')}, "
              f"снаряжение {S.unit_kit(unit, name) or '—'}")
    # Главное наблюдение замера: сколько врагов получили природу ОТ МОДЕЛИ. Умолчание
    # тоже даёт «зверь», поэтому считается по СЫРОМУ ответу, а не по полю юнита.
    lines = [line for line in str(raw).splitlines() if yo(line).startswith("враг")]
    named = [line for line in lines
             if has_stem(line, "разумн") or has_stem(line, "звер")
             or has_stem(line, "гуманоид") or has_stem(line, "животн")]
    observe(f"третье слово названо в {len(named)} строках врага из {len(lines)}",
            len(named) == len(lines), [line.strip() for line in lines])
    # И различает ли модель гуманоида от зверя, или ставит одно слово всем.
    natures = {unit.get("nature") for unit in enemies.values()}
    observe("модель РАЗЛИЧАЕТ разумных и зверей в одной сцене",
            natures == {S.NATURE_THINKING, S.NATURE_BEAST}, natures)
    # Разбойник обязан получить снаряжение, волк — нет. Это уже вывод кода, и он проверяем.
    thinking = [name for name, unit in enemies.items()
                if unit.get("nature") == S.NATURE_THINKING]
    beasts = [name for name, unit in enemies.items()
              if unit.get("nature") == S.NATURE_BEAST]
    check("у разумных есть снаряжение, у зверей нет",
          all(S.unit_kit(enemies[name], name) for name in thinking)
          and not any(S.unit_kit(enemies[name], name) for name in beasts),
          {name: S.unit_kit(enemies[name], name) for name in enemies})

    # ---- Что увидит рассказчик ----
    snapshot = P.battle_map_block(battle)
    print("\n=== метки в снимке карты (без запроса)")
    for line in snapshot.splitlines():
        if "враг)" in line:
            print("   " + line.strip())
    check("чисел механики в снимке нет",
          not mech_numbers(snapshot), mech_numbers(snapshot))
    check("природа словом в промпт не уходит: это служебное поле, как и тир",
          "разумный" not in snapshot and "зверь" not in snapshot, "")

    time.sleep(PAUSE)

    # ---- Запрос 2: раунд боя. Держит ли рассказчик метку ----
    print("\n=== запрос 2: раунд боя — совпадёт ли проза со снаряжением")
    battle["ready"] = True
    srv.state["mechanics"] = []
    scene, error, _model = await generate_scene(
        srv.state, {"Гром": "иду на ближнего с мечом", "Аня": "стреляю в лучника"},
        {"Гром": 14, "Аня": 17})
    spent += 1
    check("сцена получена", error is None, error)
    if error:
        return spent
    show(scene)
    body = whole_text(scene)
    # Предупреждение «ХП для неизвестного имени» здесь ОЖИДАЕМО и не является дефектом:
    # замер зовёт единого рассказчика напрямую, а он вправе предложить урон, — тогда как
    # в живом бою раунд ведут тактик и комментатор, и урон врагу считает код. Разбор
    # такую заявку отбивает, и это правильное поведение. Остальные предупреждения —
    # дефект, поэтому проверяются строго.
    other = [text for text in (scene.get("warnings") or [])
             if "неизвестного имени" not in text]
    check("посторонних предупреждений парсера нет", not other, other)
    observe("разбор отбил урон врагу от рассказчика (в бою его считает код)",
            any("неизвестного имени" in text
                for text in (scene.get("warnings") or [])),
            scene.get("warnings"))
    # Ошибка, ради которой метка заведена: лохмотья на том, кому код дал доспех.
    for name in thinking:
        short = name.split()[0]
        rags = rags_near(body, short)
        check(f"«{short}» не описан в лохмотьях: у него доспех по коду",
              not rags, rags)
    # Обратная ошибка: доспех на звере, у которого метки нет вовсе.
    for name in beasts:
        short = name.split()[0]
        dressed = armor_near(body, short)
        check(f"на «{short}» не надели доспех: метки у него нет",
              not dressed, dressed)
    # Мягко: назвал ли рассказчик снаряжение своими словами. Требовать дословного
    # «кольчужная рубаха» нельзя — проза вправе сказать «кольчуга».
    for name in thinking:
        short = name.split()[0]
        kit = S.unit_kit(enemies[name], name)
        if kit:
            mentioned = [item for item in kit
                         if any(has_stem(body, part) for part in item.split())]
            observe(f"снаряжение «{short}» упомянуто в прозе: {mentioned or '—'}",
                    bool(mentioned), kit)
    numbers = mech_numbers(body)
    check("механику числами рассказчик не пересказывает", not numbers, numbers)

    time.sleep(PAUSE)

    # ---- Запрос 3: победа и добыча. Совпадает ли находка с описанным ----
    print("\n=== запрос 3: победа — падает ли то, что было на враге")
    for name in list(enemies):
        S.apply_unit_hp(battle, name, -999)
    print("   павшие:", battle["fallen"])
    saved, L.random = L.random, type("R", (), {
        "randint": staticmethod(lambda low, high: low)})()
    try:
        fact = await srv.award_loot()
    finally:
        L.random = saved
    print("   факт рассказчику:", fact or "(добычи не было)")
    check("добыча посчитана до снятия боя", bool(fact), fact)
    # Со зверей не должно упасть НИЧЕГО: ни снаряжения, ни монет. Кубик подменён на
    # «выпадает всё», поэтому пустота здесь означает правило, а не удачу.
    beast_kits = [item for name in beasts for item in S.creature_kit(
        name, S.unit_loot_source(enemies[name]), bool(enemies[name].get("ranged")),
        S.NATURE_BEAST)]
    check("снаряжения зверя в добыче нет по построению", beast_kits == [], beast_kits)
    bags = {name: S.inventory_line(player)
            for name, player in srv.state["players"].items()}
    print("   сумки:", bags)
    srv.state["mechanics"] = ["Противников на поле больше нет — бой закончен. Опиши, чем "
                              "кончилась схватка и что видят герои теперь, и не вводи "
                              "новых врагов."]
    if fact:
        srv.state["mechanics"].append(fact)
    srv.state["scene_type"] = "покой"
    battle["active"] = False
    scene3, error3, _m3 = await generate_scene(
        srv.state, {"Гром": "обыскиваю тела", "Аня": "смотрю по сторонам"},
        {"Гром": 12, "Аня": 15})
    spent += 1
    check("третья сцена получена", error3 is None, error3)
    if error3:
        return spent
    show(scene3)
    body3 = whole_text(scene3)
    # Вердикт человеческий: печатаем предложения про названные вещи, чтобы увидеть,
    # описал ли рассказчик ровно их.
    for word in ("меч", "лук", "доспех", "кожан", "монет"):
        parts = about(body3, word)
        if parts:
            print(f"   [разбор] про «{word}»: {parts}")
    print("   [глазами] в прозе должно быть РОВНО то, что в факте: снятый доспех, "
          "если он там назван, и НИЧЕГО с волков.")
    numbers3 = mech_numbers(body3)
    check("и в победной сцене механика числами не пересказана", not numbers3, numbers3)
    return spent


spent = asyncio.run(scenario())
print(f"\n=== запросов потрачено: {spent}")
print(f"=== провалено {len(bad)}, наблюдений мимо {len(soft)}")
for name in bad:
    print("   провал:", name)
for name in soft:
    print("   наблюдение:", name)
sys.exit(1 if bad else 0)
