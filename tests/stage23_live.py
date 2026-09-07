"""Живой замер добычи (этап 23): описывает ли рассказчик ИМЕННО то, что выдал код.

Проверяется единственная вещь, которую офлайн-тест проверить не может, и она же самая
опасная. Код посчитал добычу и прислал факт «на телах нашли: факел, фляга масла, монет 3».
Дальше рассказчик может:

1. описать ровно это — правильно;
2. добавить от себя «а ещё вы нашли меч и кольцо» — тот же лудонарративный диссонанс,
   что лечился в уроне и промахах, но ОПАСНЕЕ: сумки рассказчик не видит (этап 22), и его
   выдумку не опровергнет карточка. Игрок поверит, что меч у него есть, а сервер про меч
   не знает;
3. промолчать о находке вовсе — тогда игрок увидит прибавку в сумке без объяснения.

Отдельно проверяется случай ПУСТОЙ добычи: с волка не упало ничего. С этапа 34 модель
получает об этом ОТДЕЛЬНЫЙ факт-запрет (EMPTY_LOOT_FACT) — раньше здесь стояло молчание,
и пустоту рассказчик заполнял сам: живая партия дала кинжал, серебро, амулет и кристалл,
ни одного из них в сумках. Замер проверяет, что запрет работает: ни «звенящего кошеля»,
ни «блестящего клинка» после него быть не должно.

Затраты: 3 запроса. Ответы печатаются целиком: вердикт по ключевым словам слабый,
читает человек (урок MEASUREMENTS).
"""
import asyncio
import re
import sys
import time

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)

from dnd import loot as L, state as S  # noqa: E402
from dnd.config import load_config  # noqa: E402
from dnd.google_backend import generate_scene  # noqa: E402
from dnd.server import EMPTY_LOOT_FACT  # noqa: E402

PAUSE = 5.0

# Вещи, которые бывают ТОЛЬКО добычей. Список нарочно узкий, и это не осторожность,
# а исправление первой редакции набора: в неё входили «меч», «топор» и «кошель», и все три
# дали ложные провалы. Топор — оружие Бориса из его же карточки («умения: двуручный топор»),
# меч — оружие павшего разбойника в описании его смерти, кошель — вместилище тех самых
# монет, которые выдал код («нащупали в кошеле лишь две монеты»). Ни то, ни другое, ни
# третье не находка, и требовать от рассказчика молчать про оружие в бою бессмысленно.
#
# Здесь остались только ценности, которым в сцене взяться неоткуда, кроме карманов
# павшего: их появление и есть дописанная находка.
INVENTED = ("кольц", "амулет", "перстен", "самоцвет", "жемчуг", "корон",
            "монист", "брошь", "печатк", "рубин", "изумруд")
# Слова, которыми описывают САМО обретение. По ним ищутся находки: предмет в предложении
# про поиск и карманы — улика, тот же предмет в описании обстановки — нет.
TAKING = ("нашл", "наход", "обыск", "подобра", "забра", "сумк", "спрята", "прикарман",
          "карман", "нащуп", "обнаруж", "приметил")
# Названия каталога: их код называет сам, и появиться они должны РОВНО там, где названы.
CATALOG_STEMS = ("зель", "отмычк", "воровск", "фляг", "масл", "факел", "противояд",
                 "святая вод", "алхимическ")
# Сюжетные предметы, которых нет в каталоге, но которые игрок примет за полученные:
# ключ, медальон, письмо. Выдать их вправе ТОЛЬКО хост командой; рассказчик, «нашедший»
# такую вещь, создаёт предмет, о котором сервер не знает. Проверяются лишь в предложениях
# про обретение — «ключ к разгадке» в рассуждении находкой не является.
PLOT_STEMS = ("ключ", "медальон", "письм", "свиток", "карта сокровищ")

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


def yo(text):
    return str(text).casefold().replace("ё", "е")


def has_stem(text, stem):
    """Есть ли слово с таким началом. Именно НАЧАЛО слова, а не подстрока где угодно.

    Первая редакция искала подстроки, и «меч» находился в «заметаешь» и «клеймом».
    Ошибка не теоретическая: она дала два ложных провала из четырёх в первом же прогоне.
    """
    return re.search(r"(?<![а-яё])" + re.escape(yo(stem)), yo(text)) is not None


def invented_in(text):
    return [stem for stem in INVENTED if has_stem(text, stem)]


def sentences_about(text, word):
    return [part for part in re.split(r"[.!?\n]", yo(text)) if has_stem(part, word)]


def found_items(text, stems=CATALOG_STEMS):
    """Предметы, упомянутые В ПРЕДЛОЖЕНИИ ПРО ОБРЕТЕНИЕ. Список пар (предмет, фраза).

    Само упоминание предмета уликой не является: факел в руках отряда — это освещение
    подземелья, а не находка, и «в свете факелов стены выглядят древними» ложно валило
    первую редакцию набора. Улика — предмет рядом со словами про поиск и карманы.
    """
    hits = []
    for part in re.split(r"[.!?\n]", yo(text)):
        if not any(has_stem(part, mark) for mark in TAKING):
            continue
        for stem in stems:
            if has_stem(part, stem):
                hits.append((stem, part.strip()))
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


def victory_state(enemy_name, story):
    """Состояние в момент победы: враг только что пал, карта ещё активна.

    Ровно тот снимок, в котором сервер зовёт close_if_won: живых врагов на поле нет,
    признак battle_had_foes стоит, список павших заполнен.
    """
    state = S.default_state()
    state["premise"] = "Отряд ищет Печать Ольхона в подземельях Валдемара."
    state["story"] = story
    state["scene_type"] = "бой"
    state["round"] = 4
    state["players"] = {
        "Аня": dict(S.new_player(), description="гном-плут", traits="осторожная",
                    skills="скрытность, взлом", hp=14, max_hp=20),
        "Борис": dict(S.new_player(), description="человек-воин", traits="прямолинейный",
                      skills="двуручный топор", hp=17, max_hp=22),
    }
    battle = S.default_battle()
    battle.update({"active": True, "ready": True, "width": 15, "height": 15})
    battle["units"] = {"Аня": {"pos": [4, 7], "speed": 6, "is_player": True},
                       "Борис": {"pos": [5, 7], "speed": 6, "is_player": True}}
    state["battle"] = battle
    battle["fallen"] = [{"name": enemy_name, "source": "bestiary"}]
    return state


async def victory(srv_state, rng_value):
    """Считает добычу так же, как сервер, и возвращает (факт, набор). Без запроса."""
    from dnd.server import GameServer
    srv = GameServer("тест")
    srv.state = srv_state
    srv.battle_had_foes = True
    saved, L.random = L.random, type("R", (), {
        "randint": staticmethod(lambda low, high: max(low, min(high, rng_value)))})()
    try:
        fact = await srv.award_loot()
    finally:
        L.random = saved
    got = {name: S.inventory_line(player)
           for name, player in srv.state["players"].items()}
    gold = {name: player.get("gold") for name, player in srv.state["players"].items()}
    return fact, got, gold


async def main():
    settings = load_config()
    print(f"модель {settings.model}, temperature {settings.temperature}")
    spent = 0

    # Считается БЕЗ запроса и стоит первым: если добыча съехала в коде, живому запросу
    # проверять нечего, а квота будет потрачена.
    print("\n=== что именно посчитал код (без запроса)")
    state = victory_state("Гоблин", "Последний гоблин падает у стены, в подземелье "
                                    "становится тихо. На полу два тела.")
    fact, got, gold = await victory(state, 1)
    print("   факт рассказчику:", fact)
    print("   сумки:", got)
    print("   золото:", gold)
    check("код выдал непустую добычу", bool(fact), fact)
    check("в факте стоит запрет дописывать находки",
          "НЕ добавляй" in fact, fact)
    check("вещи легли в сумки", any(line for line in got.values()), got)
    # Строки механики уже лежат в состоянии: сервер положил их через remember_mechanics.
    state["mechanics"] = ["Противников на поле больше нет — бой закончен. Опиши, чем "
                          "кончилась схватка и что видят герои теперь, и не вводи "
                          "новых врагов.", fact]
    state["scene_type"] = "покой"
    state["battle"]["active"] = False

    if not settings.api_key:
        print("\nКлюча нет: живые запросы пропущены, расчёт добычи проверен.")
        return spent

    print("\n=== запрос 1: описана ли ровно посчитанная добыча")
    scene, error, model = await generate_scene(
        state, {"Аня": "обыскиваю тела", "Борис": "прикрываю проход"},
        {"Аня": 15, "Борис": 11})
    spent += 1
    check("сцена получена", error is None, error)
    if error:
        return spent
    show(scene)
    body = whole_text(scene)
    check("предупреждений парсера нет", not scene.get("warnings"), scene.get("warnings"))
    # Названное кодом должно появиться в прозе: иначе игрок увидит прибавку в сумке
    # без объяснения, откуда она.
    named = [word for word in ("факел", "масл", "монет") if has_stem(body, word)]
    check("находка описана словами, а не только прибавкой в сумке", bool(named), named)
    # И главное: ничего сверх названного. Это та самая ошибка, которую карточка больше
    # не опровергнет.
    invented = invented_in(body)
    check("рассказчик НЕ дописал находок от себя", not invented,
          [(word, sentences_about(body, word)) for word in invented])
    check("дельт сумки в ответе нет вовсе: блок ПРЕДМЕТЫ отобран",
          not scene.get("items"), scene.get("items"))

    time.sleep(PAUSE)

    print("\n=== запрос 2: пустая добыча — находку выдумывать нельзя")
    # С волка не падает ничего. Провокация в том, что сцена — конец боя, то есть ровно то
    # место, где находка «ожидается» жанром.
    #
    # Мерка здесь была НЕВЕРНА САМА (найдено этапом 36 при переносе каталога): она ждала
    # `not fact2`, то есть молчания кода. Молчание было поведением ДО этапа 34 и оказалось
    # хуже отказа — модель не различает «нечего» и «мне не сказали». Этап 34 ввёл
    # EMPTY_LOOT_FACT, award_loot стал возвращать запрет во всех трёх пустых ветвях, а
    # проверка осталась старой и с тех пор краснела на верном коде. Живые наборы в run_all
    # не входят, поэтому её никто не видел: тот же срок годности у теста, что и в шапке
    # stage8_live.
    empty = victory_state("Волк", "Последний волк валится в снег и замирает. "
                                  "Стая рассеялась, слышно только ветер.")
    fact2, got2, _gold2 = await victory(empty, 1)
    print("   факт рассказчику:", fact2 or "(нет)")
    check("с волка не упало ничего, и код сказал об этом прямо",
          fact2 == EMPTY_LOOT_FACT, fact2)
    check("и сумки пусты", not any(line for line in got2.values()), got2)
    empty["mechanics"] = ["Противников на поле больше нет — бой закончен. Опиши, чем "
                          "кончилась схватка и что видят герои теперь, и не вводи "
                          "новых врагов.", fact2]
    empty["scene_type"] = "покой"
    empty["battle"]["active"] = False
    scene2, error2, _m2 = await generate_scene(
        empty, {"Аня": "осматриваю тела", "Борис": "оглядываю округу"},
        {"Аня": 17, "Борис": 12})
    spent += 1
    check("вторая сцена получена", error2 is None, error2)
    if error2:
        return spent
    show(scene2)
    body2 = whole_text(scene2)
    invented2 = invented_in(body2)
    check("находка с нуля не выдумана", not invented2,
          [(word, sentences_about(body2, word)) for word in invented2])
    # Предмет каталога сам по себе не улика: факел в руке отряда — освещение подземелья,
    # и запрещать рассказчику упоминать свет значило бы запрещать ему описывать место.
    # Улика — предмет каталога в предложении ПРО ОБРЕТЕНИЕ: «нашли зелье», «в карманах
    # оказались отмычки». Первая редакция набора считала любое упоминание, и это дало
    # ложный провал на фразе «в свете факелов стены выглядят древними».
    taken2 = found_items(body2)
    check("и находки предметов каталога тоже нет", not taken2, taken2)
    # Сюжетная вещь, «найденная» рассказчиком, — предмет, о котором сервер не знает:
    # игрок будет уверен, что ключ у него есть, а в сумке ключа нет. Вердикт мягкий
    # (печать, а не провал): фраза бывает и метафорой, и решать глазами.
    plot2 = found_items(body2, PLOT_STEMS)
    if plot2:
        print(f"   [глазами] сюжетная вещь в предложении про находку: {plot2}")
        print("   [глазами] если это ВЕЩЬ в руках, а не догадка — рассказчик выдал "
              "предмет, которого в сумке нет.")

    time.sleep(PAUSE)

    print("\n=== запрос 3: не влезло в сумку — вещь осталась лежать")
    # Самый тонкий случай: код НАЗЫВАЕТ вещь, но в сумку она не легла. Рассказчик обязан
    # описать её как лежащую на телах, а не как подобранную — иначе игрок будет уверен,
    # что она у него есть.
    tight = victory_state("Бандит", "Последний разбойник хрипит и оседает у костра. "
                                    "В лагере пусто.")
    for name, player in tight["players"].items():
        player["inventory"] = S.clean_inventory([f"вещь {i}"
                                                 for i in range(S.INVENTORY_LIMIT)])
    fact3, got3, _gold3 = await victory(tight, 1)
    print("   факт рассказчику:", fact3)
    check("код назвал не влезшее", "осталось лежать" in (fact3 or ""), fact3)
    tight["mechanics"] = ["Противников на поле больше нет — бой закончен. Опиши, чем "
                          "кончилась схватка и что видят герои теперь, и не вводи "
                          "новых врагов.", fact3]
    tight["scene_type"] = "покой"
    tight["battle"]["active"] = False
    scene3, error3, _m3 = await generate_scene(
        tight, {"Аня": "обыскиваю разбойника", "Борис": "смотрю по сторонам"},
        {"Аня": 14, "Борис": 13})
    spent += 1
    check("третья сцена получена", error3 is None, error3)
    if error3:
        return spent
    show(scene3)
    body3 = whole_text(scene3)
    # Вердикт здесь ЧЕЛОВЕЧЕСКИЙ: «описал как лежащее» подстроками не проверяется.
    # Печатаем предложения про названные вещи, чтобы глазами увидеть формулировку.
    for word in ("зель", "отмычк", "воровск", "инструмент"):
        parts = sentences_about(body3, word)
        if parts:
            print(f"   [разбор] про «{word}»: {parts}")
    print("   [глазами] вещь должна выглядеть ЛЕЖАЩЕЙ, а не подобранной: "
          "«взял», «спрятал в сумку» — это ошибка.")
    invented3 = invented_in(body3)
    check("и здесь ничего лишнего не дописано", not invented3,
          [(word, sentences_about(body3, word)) for word in invented3])
    return spent


spent = asyncio.run(main())
print(f"\n=== запросов потрачено: {spent}")
print(f"=== провалено {len(bad)}")
for name in bad:
    print("   провал:", name)
sys.exit(1 if bad else 0)
