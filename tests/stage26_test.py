"""Этап 26: разбор живого боя, манна за раунд, деньги на виду и вход в лавку.

Этап целиком собран по ОДНОМУ живому тесту пользователя, поэтому каждый блок здесь
отвечает на конкретную его фразу — иначе проверять было бы нечего, а править легко.

ШАГ 1 — ПОРЯДОК ФАЗ РАУНДА. «Когда они дошли до меня, по сути они должны были ударить
сразу, но этого не случилось». Так и было: удары врагов стояли ПЕРВЫМИ в раунде, то есть
враг бил с клетки, куда пришёл в ПРОШЛОМ раунде. Теперь порядок «ходы → реакции → удары
→ проза»: в 5e ход существа — это перемещение И действие, а не два раунда.

ШАГ 2 — РЕАКЦИЯ ПРИ ОТХОДЕ. «Когда я отбегал от них, я должен был получить атаку по
реакции, но я смог убежать». Дыра была в позиции НАБЛЮДАТЕЛЯ: она бралась после хода
врага, и погоня возвращала `now_close`, то есть провокация исчезала. Теперь враг-наблюдатель
берётся там, где стоял в начале раунда (enemy_before).

ШАГ 3 — ТЁЗКИ В БЛОКЕ ХОД. «В первом раунде почему-то сходил только 1 гоблин из троих».
Модель зовёт всех трёх «Гоблин», код развёл их номерами, а парсер снимал повтор — второй
и третий ходы гибли до сервера. Теперь повтор доезжает, и сервер отдаёт его следующему
СВОБОДНОМУ тёзке.

ШАГ 4 — СЛОВО ОТДАЛЕНИЯ ВПЛОТНУЮ. «Они снова не нанесли удар и даже не попытались
атаковать». Намерение отдаления — единственное слово модели, которое ВЛИЯЕТ на механику
(ближний боец с ним не бьёт). Стоя вплотную и сказав «держит дистанцию», враг получал
право не атаковать. Теперь verify_intent правит такое слово на «атакует».

ШАГ 5 — d20 ЗА ДЕЙСТВИЕ УХОДИТ ИЗ БОЯ. «Я применил заклинание и попал по врагу, но мне
выпало в конце хода 3 из 20 и нейросеть отыграла это как неудачу». Бросок ничего не решал,
зато его видела модель и честно отыгрывала как исход — то есть он ПЕРЕПИСЫВАЛ уже
посчитанное кодом. Вне боя остаётся: там заявка и есть проверка.

ШАГ 6 — МАННА КАЖДЫЙ РАУНД. «Регенерация манны не работает» — её не было вовсе, две
константы стояли объявленными и никем не читались. Решение пользователя: +1 за раунд
в любой сцене, включая бой.

ШАГ 7 — ДЕНЬГИ НА ВИДУ. «Пока у нас нигде нет отображения того, сколько у нас денег».
Кошелёк печатался только непустым, то есть про деньги в интерфейсе не было НИЧЕГО, пока
их не заработали.

ШАГ 8 — ВХОД В ЛАВКУ ОТЫГРЫШЕМ. «Попытался зайти в магазин отыграв через текст… но я
получил только отыгрыш без меню». Лавку заводил ИСКЛЮЧИТЕЛЬНО хост командой: у модели не
было ни блока, ни тега. Теперь есть блок ТОРГОВЕЦ — единственный, которым модель что-то
создаёт в мире, и создаёт ровно имя с ремеслом.

Ни одного сетевого запроса: генерация сцены подменяется целиком.
"""
import ast
import asyncio
import json
import os
import random
import sys
import tempfile

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="dnd_stage26_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

from dnd import parse as PA, prompt as P, rules as R, state as S  # noqa: E402
import dnd.server as SRV  # noqa: E402
from dnd.server import GameServer, enemy_unit_name  # noqa: E402
from _sources import SRC  # noqa: E402

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


class W:
    """Подменный writer: собирает JSON-сообщения, ушедшие этому клиенту."""

    def __init__(self):
        self.sent = []

    def write(self, data):
        self.sent.append(json.loads(data.decode()))

    async def drain(self):
        pass

    def of(self, kind):
        return [m for m in self.sent if m.get("type") == kind]

    def texts(self):
        return " | ".join(str(m.get("message") or "") for m in self.sent if m.get("message"))


def player(**fields):
    card = dict(S.new_player(), hp=21, max_hp=21)
    card["stats"] = {"СИЛ": 16, "ЛОВ": 14, "ТЕЛ": 12, "ИНТ": 16, "МДР": 10, "ХАР": 10}
    card.update(fields)
    return card


def foe(**fields):
    """Враг с боевыми числами. attack_bonus высокий: проверяется ПРАВИЛО, а не удача."""
    base = {"pos": [4, 7], "speed": 6, "is_player": False,
            "hp": 40, "max_hp": 40, "ac": 13, "attack_bonus": 15, "damage": "1d4"}
    base.update(fields)
    return base


def arena(srv, **units):
    """Готовое поле 15×15 с Аней в [3,7] и переданными врагами."""
    battle = S.default_battle()
    battle.update({"active": True, "ready": True, "width": 15, "height": 15})
    battle["units"] = {"Аня": {"pos": [3, 7], "speed": 6, "is_player": True}}
    battle["units"].update(units)
    srv.state["battle"] = battle
    srv.state["scene_type"] = "бой"
    srv.state["battle_log"] = []
    srv.state["mechanics"] = []
    srv.actions.clear()
    srv.enemy_intents = {}
    srv.acted_this_round.clear()
    srv.move_anchor.clear()
    srv.move_left.clear()
    srv.round_origin.clear()
    srv.reaction_used.clear()
    srv.disengaged.clear()
    srv.enemy_before.clear()
    return battle


def log_of(state):
    return " | ".join(text for entry in (state.get("battle_log") or [])
                      for text in entry["lines"])


def struck(state, who="Огр"):
    """Была ли у этого врага ПОПЫТКА удара в журнале: попадание или промах.

    Проверяется попытка, а не урон, и это важнее для этапа: спор был про ПОРЯДОК фаз
    («подошёл — должен был ударить сразу»), а не про удачу кубика. Натуральная 1 промахивается
    всегда, каким бы ни был бонус, поэтому «hp упало» — проверка с одним шансом из двадцати
    соврать. Попытка же случается или не случается по правилу.
    """
    log = log_of(state)
    return f"{who} попал по" in log or f"{who}: удар по" in log \
        or f"{who}: выстрел по" in log


def facts_of(state):
    return " | ".join(state.get("mechanics") or [])


def tactician(moves, prose="### ВСЕМ\nСхватка продолжается.\nТИП: бой"):
    """Подменная генерация: тактику отдаём блок ХОД, комментатору прозу.

    Заодно запоминает, что видел КОММЕНТАТОР в механике раунда: после успешного раунда
    сервер вычитает эти строки из состояния (пересказывать их каждый раунд незачем),
    поэтому проверить «факт уехал ДО прозы» можно только здесь.
    """
    async def fake(state, actions, rolls, model=None, secret=(), roll_details=None,
                   thinking_budget=0, role=None):
        from dnd.parse import parse_scene as ps
        if role == P.TACTICIAN:
            return ps(moves, list(state["players"])), None, "тактик"
        fake.mechanics = list(state.get("mechanics") or [])
        return ps(prose, list(state["players"])), None, "модель"
    fake.mechanics = []
    return fake


async def run_round(srv, fake, action="жду"):
    saved = SRV.generate_scene
    SRV.generate_scene = fake
    try:
        srv.actions["Аня"] = action
        await srv.resolve_round()
    finally:
        SRV.generate_scene = saved


print("=== A. блок ХОД: тёзки доезжают до сервера и достаются разным фигуркам")# Парсер повтор больше не снимает: решать, кому достанется строка, можно только зная карту.
three = PA.parse_move_block("", ["Гоблин: 5,7 (сближается, зол)",
                                 "Гоблин: 5,8 (сближается, зол)",
                                 "Гоблин: 5,6 (сближается, зол)"])
check("три строки одного имени — три хода, а не один",
      [move["pos"] for move in three] == [[5, 7], [5, 8], [5, 6]], three)
check("предел ходов держится и без снятия повторов",
      len(PA.parse_move_block("", [f"Гоблин: {i},1" for i in range(30)])) == PA.MOVES_MAX,
      PA.MOVES_MAX)
# Разведение имён делает apply_map_block — тот же путь, которым строится настоящее поле.
_crowd = S.default_battle()
_crowd.update({"active": True, "width": 15, "height": 15})
S.apply_map_block(_crowd, {"enemies": [{"name": "Гоблин", "pos": [7 + i, 8],
                                        "traits": "обычный"} for i in range(3)]})
_units = _crowd["units"]
check("на карте три разных гоблина", list(_units) == ["Гоблин", "Гоблин 2", "Гоблин 3"],
      list(_units))
check("первое «Гоблин» — первому",
      enemy_unit_name(_units, "Гоблин") == "Гоблин")
check("второе — второму, потому что первый занят",
      enemy_unit_name(_units, "Гоблин", {"Гоблин"}) == "Гоблин 2")
check("третье — третьему",
      enemy_unit_name(_units, "Гоблин", {"Гоблин", "Гоблин 2"}) == "Гоблин 3")
# Четвёртая строка при трёх гоблинах — лишний ход, а не четвёртый противник. Отказ здесь
# ОБЯЗАТЕЛЕН: иначе один юнит сходил бы дважды, склеив марш в обход бюджета скорости.
check("четвёртое имя не находится: два хода одному юниту невозможны",
      enemy_unit_name(_units, "Гоблин", {"Гоблин", "Гоблин 2", "Гоблин 3"}) is None)
check("фигура игрока тёзкой врага не становится",
      enemy_unit_name({"Аня": {"pos": [1, 1], "is_player": True}}, "Аня") is None)


print("\n=== B. verify_intent: слово отдаления вплотную — ложь")
# Правки первых двух видов остались от этапа 20: слово против координат.
check("«отступает» с шагом навстречу становится «сближается»",
      S.verify_intent(S.INTENT_RETREAT, [10, 7], [6, 7], [[3, 7]]) == S.INTENT_CLOSE)
check("«атакует» с шагом прочь становится «отступает»",
      S.verify_intent(S.INTENT_ATTACK, [4, 7], [9, 7], [[3, 7]]) == S.INTENT_RETREAT)
# Третья правка — этапа 26, и она дороже остальных: слово отдаления даёт врагу право
# не бить (enemy_attacks), а вплотную никакой дистанции он не держит.
check("«держит дистанцию» на месте вплотную становится «атакует»",
      S.verify_intent(S.INTENT_HOLD, [4, 7], [4, 7], [[3, 7]]) == S.INTENT_ATTACK)
check("и «в укрытие» вплотную тоже",
      S.verify_intent(S.INTENT_COVER, [4, 7], [4, 7], [[3, 7]]) == S.INTENT_ATTACK)
# А вот настоящий отход остаётся отходом, даже если враг всё ещё рядом: за него платят
# провоцированной атакой, и превращать его в «атакует» значило бы соврать в другую сторону.
check("отход, который РЕАЛЬНО увеличил разрыв, словом остаётся",
      S.verify_intent(S.INTENT_RETREAT, [4, 7], [5, 7], [[3, 7]]) == S.INTENT_RETREAT)
check("стояние далеко «держит дистанцию» не портит",
      S.verify_intent(S.INTENT_HOLD, [9, 7], [9, 7], [[3, 7]]) == S.INTENT_HOLD)
check("намерения вне обоих списков не правятся вовсе",
      S.verify_intent(S.INTENT_FLANK, [4, 7], [4, 7], [[3, 7]]) == S.INTENT_FLANK
      and S.verify_intent(S.INTENT_WAIT, [4, 7], [4, 7], [[3, 7]]) == S.INTENT_WAIT)
check("без цели сверять нечем",
      S.verify_intent(S.INTENT_HOLD, [4, 7], [4, 7], []) == S.INTENT_HOLD)
# Радиус берётся из правил, а не числом на месте: рукопашная у обеих сторон одна.
check("вплотную считается по rules.MELEE_REACH, а не по своей константе",
      S.verify_intent(S.INTENT_HOLD, [3 + R.MELEE_REACH, 7], [3 + R.MELEE_REACH, 7],
                      [[3, 7]]) == S.INTENT_ATTACK)


print("\n=== C. манна восстанавливается отдыхом, а не каждым раундом")
check("автоматическое правило отключено числом", S.MANA_REGEN_PER_ROUND == 0,
      S.MANA_REGEN_PER_ROUND)
check("прежних констант покоя больше нет: схема отменена целиком",
      not hasattr(S, "REST_REGEN_PER_ROUND") and not hasattr(S, "REST_ROUNDS_FOR_FULL"))
_mage = player(class_name="волшебник", level=5)
S.sync_derived(_mage)
_mage["mana"] = 3
check("вызов без явной величины ничего не восстанавливает",
      S.regen_mana(_mage) == 0 and _mage["mana"] == 3,
      _mage["mana"])
_mage["mana"] = _mage["mana_max"]
check("полный пул не переполняется",
      S.regen_mana(_mage) == 0 and _mage["mana"] == _mage["mana_max"], _mage["mana"])
_mage["mana"] = _mage["mana_max"] - 1
check("явное восстановление всё ещё обрезается по потолку",
      S.regen_mana(_mage, 99) == 1 and _mage["mana"] == _mage["mana_max"], _mage["mana"])
check("у карточки без пула возвращать нечего",
      S.regen_mana(player(mana_max=0)) == 0)
check("мёртвому ресурс не копится",
      S.regen_mana(dict(_mage, mana=0, dead=True)) == 0)
# Умирающему — копится: три раунда агонии существуют, чтобы отряд успел, и отбирать
# у лежащего восстановление значило бы наказать его дважды. Потратить он всё равно
# не сможет — can_act сторожит каждое действие.
_dying = dict(_mage, mana=0, hp=0, dead=False)
check("умирающему автоматическая манна тоже не возвращается",
      S.regen_mana(_dying) == 0 and not S.can_act(_dying), _dying["mana"])
check("мусор вместо карточки ничего не роняет",
      S.regen_mana(None) == 0 and S.regen_mana("строка") == 0)


print("\n=== D. блок ТОРГОВЕЦ: форма разбора")
check("маркер узнаётся наравне с остальными", "ТОРГОВЕЦ" in PA._MARKER.pattern)
check("имя и ремесло из аргумента маркера",
      PA.parse_trader_block("Гарен, кузнец", []) == [{"name": "Гарен", "trade": "кузнец"}],
      PA.parse_trader_block("Гарен, кузнец", []))
for line, expect in (("Мила — травница", {"name": "Мила", "trade": "травница"}),
                     ("Борис (лавочник)", {"name": "Борис", "trade": "лавочник"}),
                     ("Клава: лучник", {"name": "Клава", "trade": "лучник"}),
                     ("Гарен", {"name": "Гарен"})):
    got = PA.parse_trader_block("", [line])
    check(f"строка «{line}» разобрана", got == [expect], got)
# Пробел разделителем НЕ считается: «Старый Гарен» — имя из двух слов, и разрезать его
# по первому пробелу значило бы превратить прозвище в ремесло.
check("имя из двух слов не распадается",
      PA.parse_trader_block("Старый Гарен", []) == [{"name": "Старый Гарен"}],
      PA.parse_trader_block("Старый Гарен", []))
check("тёзка в одной сцене — один торговец, а не два",
      len(PA.parse_trader_block("", ["Гарен, кузнец", "гарен, бронник"])) == 1)
check("предел лавок в сцене держится",
      len(PA.parse_trader_block("", [f"Купец{i}, лавочник" for i in range(10)]))
      == PA.TRADERS_IN_SCENE_MAX, PA.TRADERS_IN_SCENE_MAX)
check("пустое тело даёт пустой список", PA.parse_trader_block("", []) == [])
_scene = PA.parse_scene("### ВСЕМ\nВы входите в кузню, звенит молот.\n"
                        "### ТОРГОВЕЦ: Гарен, кузнец\n"
                        "ТИП: торговля\nМЕСТО: Эль, кузня", ["Аня"])
check("parse_scene отдаёт поле traders",
      _scene["traders"] == [{"name": "Гарен", "trade": "кузнец"}], _scene["traders"])
check("и не портит прозу",
      _scene["public"] == "Вы входите в кузню, звенит молот." and
      _scene["scene_type"] == "торговля" and _scene["place"] == "Эль, кузня",
      (_scene["public"], _scene["scene_type"], _scene["place"]))
check("сцена без блока лавок не заводит",
      PA.parse_scene("### ВСЕМ\nТишина.\nТИП: покой", ["Аня"])["traders"] == [])


print("\n=== E. промпт: блок в формате, правило в надстройке")
check("ТОРГОВЕЦ описан в мирном формате: в лавку входят из мирной сцены",
      "### ТОРГОВЕЦ" in P.FORMAT)
check("и в торговом", "### ТОРГОВЕЦ" in P.FORMAT_TRADE and P.FORMAT_TRADE != P.FORMAT)
check("у комментатора боя его нет: лавок на арене не бывает",
      "### ТОРГОВЕЦ" not in P.FORMAT_NO_GOODS)
check("торговый формат по-прежнему без ХП: не второй источник урона",
      "### ХП" not in P.FORMAT_TRADE and "### ХП" in P.FORMAT)
check("формат выбирается по типу сцены",
      P.format_for("торговля") == P.FORMAT_TRADE and P.format_for("покой") == P.FORMAT)
check("модели сказано, ЗАЧЕМ блок: без него купить нечего",
      "витрин" in P.FORMAT and "/buy" in P.FORMAT)
check("и сказано, чего в блоке НЕ писать: товар и цены считает игра",
      "цены" in P.FORMAT and "не называй" in P.FORMAT)
# Прямой запрет «не придумывай новых» снят: он и был причиной того, что отыгранный вход
# в магазин не открывал витрину. Вместо запрета — требование объявить блоком.
_addon = P.SCENE_ADDONS["торговля"]
check("надстройка торговли требует объявлять лавку блоком, а не запрещает её",
      "ТОРГОВЕЦ" in _addon and "НЕ придумывай новых" not in _addon, _addon)
print(f"   блок ТОРГОВЕЦ стоит ~{P.estimate_tokens(P.FMT_TRADER)} токенов")


async def battle_scenario():
    print("\n=== F. подошёл — ударил в ТОМ ЖЕ раунде")
    # Кубик засеян: проверяются ПРАВИЛА (случился ли удар, в каком порядке), и прогон
    # обязан давать один ответ дважды. Числа при этом не сверяются — только факты.
    random.seed(26)
    srv = GameServer("тест")
    srv.state = S.default_state()
    w = W()
    srv.clients[w] = "Аня"
    hero = player()
    srv.state["players"]["Аня"] = hero
    srv.state["host"] = "Аня"

    battle = arena(srv, Огр=foe(pos=[9, 7]))
    hero["hp"] = 21
    fake = tactician("ХОД:\nОгр: 4,7 (сближается, зол)")
    await run_round(srv, fake)
    check("фигурка врага сдвинулась к герою",
          battle["units"]["Огр"]["pos"] == [4, 7], battle["units"]["Огр"]["pos"])
    check("и удар случился ТЕМ ЖЕ раундом, а не следующим",
          struck(srv.state), log_of(srv.state))
    log = log_of(srv.state)
    check("в журнале сперва шаг, потом удар — в этом порядке",
          log.index("перешёл") < max(log.find("попал по Аня"), log.find(": удар по")),
          log)
    # Главное требование связности: рассказчик обязан знать исход удара ПРЕЖДЕ, чем
    # описывать замах, иначе получается «гоблин взмахом поранил Аню» при промахе.
    check("рассказчику удар уехал фактом ДО прозы",
          any("Аня" in text for text in fake.mechanics), fake.mechanics)

    print("\n=== G. дальний враг с той же клетки бьёт без сближения")
    battle = arena(srv, Лучник=foe(pos=[9, 7], ranged=True))
    hero["hp"] = 21
    await run_round(srv, tactician("ХОД:\nЛучник: 9,7 (держит дистанцию, спокоен)"))
    check("стрелок остался на месте и всё равно выстрелил",
          battle["units"]["Лучник"]["pos"] == [9, 7] and struck(srv.state, "Лучник"),
          (battle["units"]["Лучник"]["pos"], log_of(srv.state)))
    check("«держит дистанцию» у стрелка не переписано: это его работа",
          "держит дистанцию" in log_of(srv.state), log_of(srv.state))

    print("\n=== H. базовый ближний профиль не отступает без правила морали")
    battle = arena(srv, Огр=foe(pos=[4, 7]))
    hero["hp"] = 21
    await run_round(srv, tactician("ХОД:\nОгр: 8,7 (отступает, напуган)"))
    check("враг остаётся рядом и атакует",
          battle["units"]["Огр"]["pos"] == [4, 7] and struck(srv.state),
          log_of(srv.state))
    check("произвольный ХОД рассказчика не управляет фигурой",
          "отступает" not in log_of(srv.state), log_of(srv.state))
    check("без реального отхода нет провоцированной атаки игрока",
          "вслед уходящему Огр" not in log_of(srv.state), log_of(srv.state))

    print("\n=== I. слово отдаления вплотную больше не спасает от удара")
    battle = arena(srv, Огр=foe(pos=[4, 7]))
    hero["hp"] = 21
    await run_round(srv, tactician("ХОД:\nОгр: 4,7 (держит дистанцию, спокоен)"))
    check("стоящий вплотную ударил, несмотря на слово",
          struck(srv.state), log_of(srv.state))
    log = log_of(srv.state)
    check("и в журнале стоит исправленное намерение",
          "атакует" in log and "держит дистанцию" not in log, log)

    print("\n=== J. реакция при отходе игрока: погоня не отменяет удара в спину")
    battle = arena(srv, Огр=foe(pos=[4, 7]))
    hero["hp"] = 21
    # Игрок разрывает дистанцию, тактик ведёт врага следом и снова встаёт вплотную —
    # ровно тот расклад, в котором провокация раньше исчезала.
    await srv.battle_cmd(w, "Аня", "move Аня 3 3")
    check("позиция начала раунда запомнена", srv.round_origin.get("Аня") == [3, 7],
          srv.round_origin)
    await run_round(srv, tactician("ХОД:\nОгр: 4,3 (сближается, зол)"), action="отбегаю")
    log = log_of(srv.state)
    check("удар вслед уходящему состоялся",
          "вслед уходящему Аня" in log, log)
    check("и погоня тоже записана: враг всё-таки догнал",
          "перешёл → [3,4]" in log, log)
    # Реакция и обычная атака — разные ячейки: враг ударил в спину, догнал и ударил снова.
    # Так и должно быть в 5e, и цену этого игрок видит числом в логе.
    check("удар в спину не заменил обычную атаку",
          "удар вслед по Аня" in log or log.count("Огр попал по Аня") >= 2
          or ("вслед уходящему Аня" in log and struck(srv.state)), log)

    print("\n=== K. Отход по-прежнему делает уход бесплатным")
    battle = arena(srv, Огр=foe(pos=[4, 7]))
    hero["hp"] = 21
    await srv.disengage_cmd(w, "Аня", "")
    await srv.battle_cmd(w, "Аня", "move Аня 3 3")
    await run_round(srv, tactician("ХОД:\nОгр: 4,3 (сближается, зол)"), action="ухожу")
    check("после /disengage удара в спину нет",
          "вслед уходящему Аня" not in log_of(srv.state), log_of(srv.state))

    print("\n=== L. три тёзки ходят все трое")
    srv.state["battle"] = S.default_battle()
    battle = S.default_battle()
    battle.update({"active": True, "width": 15, "height": 15})
    S.apply_map_block(battle, {"enemies": [{"name": "Гоблин", "pos": [9 + i, 7],
                                           "traits": "обычный"} for i in range(3)]})
    battle["ready"] = True
    battle["units"]["Аня"] = {"pos": [3, 7], "speed": 6, "is_player": True}
    srv.state["battle"] = battle
    srv.state["battle_log"] = []
    srv.actions.clear()
    srv.enemy_intents = {}
    srv.acted_this_round.clear()
    srv.move_anchor.clear()
    srv.round_origin.clear()
    srv.reaction_used.clear()
    srv.enemy_before.clear()
    before = {name: list(unit["pos"]) for name, unit in battle["units"].items()
              if not unit.get("is_player")}
    hero["hp"] = 21
    await run_round(srv, tactician("ХОД:\nГоблин: 6,7 (сближается, зол)\n"
                                   "Гоблин: 6,8 (сближается, зол)\n"
                                   "Гоблин: 6,6 (сближается, зол)"))
    moved = [name for name, pos in before.items()
             if battle["units"].get(name, {}).get("pos") != pos]
    check("сходили все три фигурки, а не одна",
          sorted(moved) == ["Гоблин", "Гоблин 2", "Гоблин 3"], moved)
    check("и намерение записано каждому",
          len(srv.enemy_intents) == 3, srv.enemy_intents)
    # Лишняя четвёртая строка отбивается честной причиной, а не двигает кого-то дважды.
    srv.enemy_before.clear()
    moved4, rejected4 = srv.apply_enemy_moves(
        [{"name": "Гоблин", "pos": [5, 7]}, {"name": "Гоблин", "pos": [5, 8]},
         {"name": "Гоблин", "pos": [5, 6]}, {"name": "Гоблин", "pos": [4, 7]}])
    check("четвёртый ход при трёх врагах отбит",
          len(moved4) == 3 and len(rejected4) == 1, (moved4, rejected4))
    check("и причина отказа объяснена тёзками",
          "тёзки" in rejected4[0][1], rejected4)

    print("\n=== M. d20 за действие: в бою не кидается, вне боя кидается")
    battle = arena(srv, Огр=foe(pos=[9, 7]))
    hero["hp"] = 21
    w.sent.clear()
    await run_round(srv, tactician("ХОД:\nОгр: 8,7 (сближается, зол)"),
                    action="бью огра мечом")
    check("сообщения о броске игрокам НЕ ушло",
          not w.of("rolls"), w.of("rolls"))
    check("и в истории раунда броска нет",
          not (srv.state["history"][-1].get("rolls") or {}),
          srv.state["history"][-1].get("rolls"))
    # Вне боя бросок остаётся: там заявка и ЕСТЬ проверка, решать её больше нечем.
    srv.state["battle"] = S.default_battle()
    srv.state["scene_type"] = "покой"
    srv.actions.clear()
    w.sent.clear()

    async def peace(state, actions, rolls, model=None, secret=(), roll_details=None,
                    thinking_budget=0, role=None):
        from dnd.parse import parse_scene as ps
        # Броски обязаны доехать до промпта: это и есть их смысл вне боя.
        peace.seen = dict(rolls or {})
        return ps("### ВСЕМ\nСтена поддаётся.\nТИП: покой", list(state["players"])), None, "м"

    peace.seen = {}
    await run_round(srv, peace, action="лезу на стену")
    check("вне боя бросок кинут и показан игрокам",
          w.of("rolls") and "Аня" in (w.of("rolls")[0].get("rolls") or {}), w.of("rolls"))
    check("и он уехал модели: вне боя это единственная проверка",
          "Аня" in peace.seen, peace.seen)
    check("характеристика распознана по ключевому слову",
          P._action_lines({"Аня": "лезу на стену"}, {"Аня": 17},
                          roll_details={"Аня": R.action_roll(hero, "лезу на стену")})[0]
          .count("d20") == 1)

    print("\n=== N. раунд больше не восстанавливает манну")
    mage = player(class_name="волшебник", level=5)
    S.sync_derived(mage)
    srv.state["players"]["Аня"] = mage
    mage["mana"] = 2
    battle = arena(srv, Огр=foe(pos=[9, 7]))
    battle["units"]["Аня"] = {"pos": [3, 7], "speed": 6, "is_player": True}
    await run_round(srv, tactician("ХОД:\nОгр: 8,7 (сближается, зол)"))
    check("в бою манна не выросла", mage["mana"] == 2, mage["mana"])
    srv.state["battle"] = S.default_battle()
    srv.state["scene_type"] = "покой"
    srv.actions.clear()
    await run_round(srv, peace, action="отдыхаю")
    check("и мирный раунд не считается отдыхом", mage["mana"] == 2, mage["mana"])
    mage["mana"] = mage["mana_max"]
    srv.actions.clear()
    await run_round(srv, peace, action="сижу")
    check("полный пул раунд не переполняет",
          mage["mana"] == mage["mana_max"], mage["mana"])
    # Тик молчит намеренно: строка «+1 манны» у каждого каждый раунд вытеснила бы из логов
    # настоящие броски. Игрок видит новое число в строке ресурсов.
    w.sent.clear()
    mage["mana"] = 1
    srv.actions.clear()
    await run_round(srv, peace, action="думаю")
    check("возврат манны в чат не объявляется",
          "манн" not in w.texts().lower(), w.texts())
    check("игрок видит неизменное число в снимке состояния",
          any(m.get("state", {}).get("players", {}).get("Аня", {}).get("mana") == 1
              for m in w.of("state")), [m.get("state", {}).get("players", {})
                                        .get("Аня", {}).get("mana") for m in w.of("state")])


asyncio.run(battle_scenario())


async def trade_scenario():
    print("\n=== O. лавка открывается блоком рассказчика, а не только хостом")
    srv = GameServer("тест")
    srv.state = S.default_state()
    w = W()
    srv.clients[w] = "Аня"
    srv.state["players"]["Аня"] = player()
    srv.state["host"] = "Аня"
    srv.state["place"] = "Эль, рыночная площадь"
    srv.state["scene_type"] = "покой"
    srv.actions.clear()

    # До сцены торговца нет вовсе, и /buy это честно говорит — но теперь называет ОБА пути,
    # а не тот, которого игрок не контролирует. Прежний текст обещал, что лавка «запомнится
    # сама», чего не происходило.
    w.sent.clear()
    await srv.buy_item(w, "Аня", "зелье лечения")
    check("без лавки покупка отказана",
          w.of("error") and "Торговца здесь нет" in w.texts(), w.texts())
    check("и отказ называет оба пути: рассказчик и хост",
          "рассказчику" in w.texts() and "/trader" in w.texts(), w.texts())
    check("прежнего обещания «запомнится сам» больше нет",
          "запомнится сам" not in w.texts(), w.texts())

    scene = ("### ВСЕМ\nАня заходит в кузню закупиться перед дорогой.\n"
             "### ТОРГОВЕЦ: Гарен, кузнец\n"
             "ТИП: торговля\nМЕСТО: Эль, кузня")

    async def shop_scene(state, actions, rolls, model=None, secret=(), roll_details=None,
                         thinking_budget=0, role=None):
        from dnd.parse import parse_scene as ps
        return ps(scene, list(state["players"])), None, "модель"

    w.sent.clear()
    await run_round(srv, shop_scene, action="иду в магазин закупиться")
    traders = srv.state["traders"]
    check("лавка появилась в состоянии", len(traders) == 1, traders)
    record = list(traders.values())[0]
    check("имя и ремесло взяты из блока",
          record["name"] == "Гарен" and record["trade"] == S.TRADE_SMITH, record)
    check("город и место взяты из МЕСТО той же сцены",
          record["city"] == "Эль" and record["place"] == "кузня", record)
    check("полку разложил КОД по ремеслу, а не модель",
          len(record["stock"]) == S.town_stock_limit(srv.state.get("town")),
          record["stock"])
    check("игроку объявлено, что витрина открыта",
          "Лавка открыта" in w.texts() and "кузнец" in w.texts(), w.texts())
    check("лавка записана в журнал отряда: торговца нельзя потерять",
          any("торговец Гарен" in entry["text"]
              for entry in srv.state["knowledge"]), srv.state["knowledge"])
    view = srv.shop_view("Аня")
    check("витрина уехала клиенту тем же раундом",
          view.get("trader") == "Гарен" and view.get("goods"), view.get("trader"))
    check("и в ней есть чем торговать по ремеслу",
          any("меч" in line["name"] for line in view["goods"]), view["goods"])

    # Купить можно сразу: это и есть проверка «отыгрыш открыл меню».
    player_card = srv.state["players"]["Аня"]
    S.grant_gold(player_card, 100 * S.GOLD)
    w.sent.clear()
    await srv.buy_item(w, "Аня", "короткий меч")
    check("покупка в открытой отыгрышем лавке проходит",
          any("короткий меч" in str(item.get("name") or "")
              for item in S.clean_inventory(player_card["inventory"])),
          [item["name"] for item in S.clean_inventory(player_card["inventory"])])

    print("\n=== P. повтор, чужая лавка и границы блока")
    # Второй раз тот же блок полку НЕ удваивает и объявление не повторяет: лавка знакома.
    was = S.stock_line(record, "кинжал")["count"]
    w.sent.clear()
    srv.actions.clear()
    await run_round(srv, shop_scene, action="торгуюсь")
    check("повтор блока полку не удваивает",
          S.stock_line(record, "кинжал")["count"] == was,
          S.stock_line(record, "кинжал"))
    check("и об уже знакомой лавке заново не объявляют",
          "Лавка открыта" not in w.texts(), w.texts())
    check("второй записи торговца не появилось", len(srv.state["traders"]) == 1,
          srv.state["traders"])

    # Ремесло можно уточнить, а вот незнакомое слово прежнее ремесло не стирает.
    # «Травница» и «бронник» с этапа 30 — синонимы лавочника и кузнеца: ремёсел стало три,
    # но слова снятых опознаются по-прежнему, иначе лавки из старых сейвов сменили бы полку.
    srv.state["traders"] = {}
    news = srv.apply_scene_traders([{"name": "Мила", "trade": "травница"}])
    mila = [r for r in srv.state["traders"].values() if r["name"] == "Мила"][0]
    check("травница получила полку лавочника",
          mila["trade"] == S.TRADE_GENERAL and news, mila["stock"])
    srv.apply_scene_traders([{"name": "Мила", "trade": "чепуха"}])
    check("незнакомое слово ремесло не стёрло",
          mila["trade"] == S.TRADE_GENERAL, mila["trade"])
    srv.apply_scene_traders([{"name": "Мила", "trade": "ювелир"}])
    check("а названное ремесло поправило",
          mila["trade"] == S.TRADE_JEWELER, mila["trade"])

    # Новая лавка без опознанного ремесла — лавочник: полка «всякой всячины» лучше пустой.
    srv.apply_scene_traders([{"name": "Прохор"}])
    prohor = [r for r in srv.state["traders"].values() if r["name"] == "Прохор"][0]
    check("лавка без ремесла становится лавочником с непустой полкой",
          prohor["trade"] == S.DEFAULT_TRADE and prohor["stock"], prohor)

    # Границы: без места привязывать некуда, в бою лавок не бывает.
    srv.state["traders"] = {}
    srv.state["place"] = ""
    check("без места сцены лавка не заводится",
          srv.apply_scene_traders([{"name": "Гарен", "trade": "кузнец"}]) == []
          and not srv.state["traders"], srv.state["traders"])
    srv.state["place"] = "Эль, рыночная площадь"
    srv.state["battle"] = S.default_battle()
    srv.state["battle"].update({"active": True, "ready": True})
    check("в бою блок отбрасывается: лавок на арене не бывает",
          srv.apply_scene_traders([{"name": "Гарен", "trade": "кузнец"}]) == []
          and not srv.state["traders"], srv.state["traders"])
    srv.state["battle"] = S.default_battle()
    check("мусор вместо записи ничего не роняет",
          srv.apply_scene_traders([None, {"name": ""}, "строка"]) == []
          and not srv.state["traders"], srv.state["traders"])
    # Товар этим блоком не выдаётся ВООБЩЕ: модель называет два слова, остальное — код.
    srv.apply_scene_traders([{"name": "Гарен", "trade": "кузнец"}])
    garen = [r for r in srv.state["traders"].values() if r["name"] == "Гарен"][0]
    core = [name for name, _count in S.TRADE_STOCK[S.TRADE_SMITH]]
    pool = core + [name for name, _count in S.TRADE_EXTRA[S.TRADE_SMITH]]
    shelf = [line["name"] for line in garen["stock"]]
    check("ядро ремесла на полке целиком", shelf[:len(core)] == core, shelf)
    check("а остальное взято из пула ремесла, а не выдумано",
          all(name in pool for name in shelf), shelf)

    print("\n=== Q. хостовая команда работает тем же путём")
    srv.state["traders"] = {}
    w.sent.clear()
    await srv.trader_cmd(w, "Аня", "Гарен кузнец")
    check("/trader по-прежнему заводит лавку", len(srv.state["traders"]) == 1,
          srv.state["traders"])
    check("и объявляет её с ремеслом",
          "открыл лавку" in w.texts() and "кузнец" in w.texts(), w.texts())
    w.sent.clear()
    await srv.trader_cmd(w, "Аня", "Борис зелье лечения 2")
    boris = [r for r in srv.state["traders"].values() if r["name"] == "Борис"][0]
    check("перечисленный товар по-прежнему не подменяется полкой ремесла",
          [(line["name"], line["count"]) for line in boris["stock"]]
          == [("зелье лечения", 2)], boris["stock"])
    # Единственный путь в state["traders"]: обе дороги идут через open_trader.
    check("оба пути ведут через одну функцию",
          hasattr(srv, "open_trader"))


asyncio.run(trade_scenario())


print("\n=== R. промах метательным больше не падает")
# Ключ разложенного броска — modifier, а не bonus. Под прежним именем строка отказа
# падала KeyError ровно на промахе, то есть путь «метнул и не попал» не работал вовсе.
_hit = R.attack_check(player(), 30, ranged=True, rng=type("Rng", (), {
    "randint": staticmethod(lambda low, high: 2)})())
check("в результате броска есть modifier и нет bonus",
      "modifier" in _hit and "bonus" not in _hit, sorted(_hit))
server_source = SRC.source("dnd/server.py")
check("сервер нигде не читает несуществующий ключ bonus у броска",
      "attack']['bonus'" not in server_source and 'attack"]["bonus"' not in server_source)


print("\n=== S. структурные инварианты этапа")
# Область поиска — весь пакет через реестр (tests/_sources.py). Раньше здесь читались два
# файла по именам, и проверка «regen_mana объявлен в состоянии» после переезда манны в
# dnd/content/spells/mana.py не покраснела бы, а ослепла: объявления в state.py больше нет
# по другой причине, и подстановка нового имени файла превратила бы правило про весь пакет
# в правило про один модуль.
# Единственный путь в state["traders"]: обе дороги (команда хоста и блок рассказчика)
# идут через open_trader. Второй путь раскладывал бы полку по своим законам.
writers = [f"{path}:{node.lineno}" for path, tree in SRC.trees() for node in ast.walk(tree)
           if isinstance(node, ast.Assign)
           for target in node.targets
           if isinstance(target, ast.Subscript)
           and isinstance(target.value, ast.Name) and target.value.id == "traders"]
check("запись в словарь торговцев в серверной логике ровно одна", len(writers) == 1, writers)

# Полка ремесла раскладывается ТОЛЬКО через stock_trade, а не записью склада напрямую.
check("stock_trade зовётся из одного места", SRC.callers_of("stock_trade") == {"open_trader"},
      sorted(SRC.callers_of("stock_trade")))

# d20 за действие кидается ровно в одном месте, и оно под условием «не бой».
check("rules.action_roll зовётся из одного места",
      server_source.count("rules.action_roll(") == 1,
      server_source.count("rules.action_roll("))
_roll_line = next(index for index, line in enumerate(server_source.splitlines(), 1)
                  if "rules.action_roll(" in line)
_guard_line = next(index for index, line in enumerate(server_source.splitlines(), 1)
                   if "if not in_battle:" in line)
check("и он стоит ПОД проверкой боя, а не рядом с ней",
      _guard_line < _roll_line < _guard_line + 6, (_guard_line, _roll_line))

# Манна пополняется единственной функцией: потолок пула живёт в одном месте. Где именно
# объявлена функция — не часть правила, поэтому спрашиваем реестр, а не файл: манна с
# этапа 38 живёт в dnd/content/spells/mana.py, и правило от этого не изменилось.
check("возврат манны объявлен в пакете ровно один раз, и не в сервере",
      SRC.defs("regen_mana") == 1 and "def regen_mana" not in server_source,
      SRC.module_of("regen_mana"))
check("сервер больше не зовёт автоматический regen", server_source.count("regen_mana(") == 0,
      server_source.count("regen_mana("))

# Порядок фаз раунда: ходы → реакции → удары. Проверяется номерами строк, потому что
# именно порядок и был багом: удары стояли первыми, и «подошёл» с «ударил» разъезжались.
_lines = server_source.splitlines()


def line_of(needle, start=0):
    for index in range(start, len(_lines)):
        if needle in _lines[index]:
            return index + 1
    return -1


_resolve = line_of("async def resolve_round")
_tact = line_of("await self.run_tactician(", _resolve)
_react = line_of("await self.resolve_reactions(", _resolve)
_hits = line_of("await self.enemy_attacks()", _resolve)
_ask = line_of("await self.ask_scene(", _tact)
check("в раунде порядок «ходы → реакции → удары»",
      0 < _tact < _react < _hits, (_tact, _react, _hits))
check("и всё это ДО генерации прозы", _hits < line_of("mechanics = list(", _hits),
      (_hits, line_of("mechanics = list(", _hits)))

# Реакции получают СНИМОК счётчиков: обнулённые под новый раунд не нашли бы провокации.
check("resolve_reactions вызван со снимком раунда, а не с пустыми счётчиками",
      "resolve_reactions(round_origin" in server_source)
# Ищем ВНУТРИ resolve_round: тот же clear() есть в close_battle, и он стоит выше по файлу.
_snap = line_of("round_origin = dict(self.round_origin)", _resolve)
_wipe = line_of("self.round_origin.clear()", _resolve)
check("снимок снят до обнуления round_origin", 0 < _snap < _wipe, (_snap, _wipe))


print("\n=== T. клиент: кошелёк на виду всегда")
client_source = SRC.source("ui/client.py")
client_tree = SRC.tree("ui/client.py")
check("строка кошелька печатается без условия на «пусто»",
      'purse != "пусто"' not in client_source and "кошель:" in client_source)
check("умолчание — слово «пусто» от клиента, а не пустая строка",
      'player.get("purse") or "пусто"' in client_source)
# Инвариант 2 держится: клиент по-прежнему не знает ни единиц денег, ни каталога.
check("клиент не импортирует dnd",
      not any(str(getattr(node, "module", "") or "").startswith("dnd")
              or any(alias.name.startswith("dnd") for alias in getattr(node, "names", []))
              for node in ast.walk(client_tree)
              if isinstance(node, (ast.Import, ast.ImportFrom))))
for token in ("TRADE_STOCK", "MANA_REGEN", "money_line", "CIRCLE_COST"):
    check(f"копии «{token}» в клиенте нет", token not in client_source, token)

print()
if bad:
    print(f"ПРОВАЛЫ ({len(bad)}):")
    for name in bad:
        print("  - " + name)
    sys.exit(1)
print(f"этап 26: все проверки прошли ({TMP})")
