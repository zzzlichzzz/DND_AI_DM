"""Карточка героя: жизнь, смерть и характеристики.

Что здесь:
- коды отказов характеристик (STATS_*) и жизни (HP_*, ALIVE/DYING/DEAD);
- чистка характеристик, слот-код, выданный набор, основные характеристики
  класса, строка для промпта, модификатор характеристики и производный
  потолок здоровья;
- урон и лечение (apply_hp, set_hp), мирный урон с потолком, состояние героя
  (state_of, can_act), спасброски смерти, стабилизация и подъём умирающего.

Дом — ВЕРХНИЙ уровень, рядом со state.py, как у dnd/journal.py и dnd/effects.py:
это не справочник о мире и не место, а состояние персонажа. Вниз смотрит только
в dnd/rules.py (пределы характеристик, кубики спасбросков, модификатор) — и
строго через «rules.имя», поэтому достаточно «from . import rules».

ГРАНИЦА. Поле карточки hp правят apply_hp, set_hp, _reset_death и
_record_death_failure — все живут здесь. Раскладка набора (apply_stats,
set_stat) осталась в state.py: обе запускают sync_derived — пересчёт манны,
алиаса и стартовых заклинаний от профиля класса, а класс и книга заклинаний —
не карточка. Ровно как зелье лечения на этапе 42 осталось в state.py, потому
что его вопрос — сумка. Кошелёк и эффекты карточке тоже не принадлежат: у них
свои дома (dnd/money.py, dnd/effects.py). Снаряжение (armor_class), производные
от класса (sync_derived) и сборка сейва (normalize, _normalize_death)
остались в state.py.
"""

try:
    from . import rules
except ImportError:
    # Прямой запуск из каталога dnd (без пакета). Ветка законна ровно потому,
    # что vitals.py — модуль ВЕРХНЕГО уровня, как state.py (урок этапа 35).
    import rules

# Характеристики (этап 10). Причины отказа — по тому же правилу, что у предметов
# и здоровья: коды здесь, формулировки для людей в server.py.
STATS_LOCKED = "stats_locked"      # раскладка уже сохранена, повторное /stats нельзя
STATS_NO_OFFER = "stats_no_offer"  # сервер не кидал набор или он уже потрачен
STATS_BAD_SET = "stats_bad_set"    # раскладка не перестановка выданного набора
STATS_NOT_SAVED = "stats_not_saved"  # точечная правка хоста до сохранения набора
STATS_BAD_CODE = "stat_bad_code"   # неизвестный код характеристики
STATS_BAD_VALUE = "stat_bad_value"  # значение не число или вне разумных пределов


def clean_stats(value):
    """Шесть сохранённых характеристик. Всё-или-ничего: мусор даёт пустой словарь.

    Почему НЕ «мусор заменяем десятками»: непустой stats означает ЗАПЕРТЫЙ набор,
    и починенные десятки выглядели бы как честно сохранённые — противоречие стало бы
    неотличимо от нормы, а игрок навсегда лишился бы права раскладывать. Пустой словарь
    видно сразу: окно предложит бросок заново. Это тот же принцип, что и во всём
    проекте: код не сочиняет числа, которые никто не бросал.

    bool отвергается явно: True проходит isinstance(int), а это мусор из чужого JSON.
    Порядок ключей канонический, чтобы сейв не прыгал при пересохранении.
    """
    if not isinstance(value, dict) or set(value) != set(rules.STAT_CODES):
        return {}
    for code in rules.STAT_CODES:
        item = value[code]
        if isinstance(item, bool) or not isinstance(item, int):
            return {}
        if not rules.STAT_MIN <= item <= rules.STAT_MAX:
            return {}
    return {code: value[code] for code in rules.STAT_CODES}


def clean_offer(value):
    """Предложенный на раскладку набор: ровно шесть чисел в границах или ничего."""
    if not isinstance(value, list) or len(value) != rules.STAT_SETS:
        return []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, int):
            return []
        if not rules.STAT_MIN <= item <= rules.STAT_MAX:
            return []
    return sorted(value, reverse=True)


def _stat_code(raw):
    """Опознаёт характеристику в написании игрока: код, полное название, любой регистр.

    Сейв правят руками, а команды набирают люди: «хар», «Харизма» и «ХАР» — одно
    и то же. Ё и Е сведены, как в сравнении предметов.
    """
    if not isinstance(raw, str):
        return None
    text = raw.strip().casefold().replace("ё", "е")
    for code in rules.STAT_CODES:
        if text == code.casefold():
            return code
    for code, title in rules.STAT_TITLES.items():
        if text == title.casefold().replace("ё", "е"):
            return code
    return None


def clean_main_stats(value):
    """Основные характеристики класса: ноль-две, без повторов, только известные коды.

    Неизвестные названия выбрасываются молча, а не роняют сервер: битый сейв не должен
    стоить игроку карточки. Лишние сверх двух срезаются — порядок в списке значим.
    """
    if not isinstance(value, list):
        return []
    seen = []
    for raw in value:
        code = _stat_code(raw)
        if code is not None and code not in seen:
            seen.append(code)
    return seen[:rules.MAIN_STATS_MAX]


def offer_stats(player, rng=None):
    """Кидает набор на раскладку и кладёт его в карточку.

    Кубик здесь, а не в окне: клиенту нельзя доверять генерацию, которую потом
    проверяет сервер, иначе проверка живёт в одном месте на словах. Набор хранится
    в состоянии, поэтому переживает перезапуск сервера и переустановку Windows.
    """
    player["stat_offer"] = clean_offer(list(rules.roll_stats(rng)))
    return player["stat_offer"]


def apply_main_stats(player, codes, trusted=False):
    """Основные характеристики класса. Запираются вместе со stats.

    Текст класса можно переписывать сколько угодно — слова ничего не решают. Основная
    характеристика решает: от неё идёт бонус мастерства к проверкам, и переставлять её
    перед каждой проверкой — та же болезнь, из-за которой заперты сами числа.

    trusted=True — путь хоста (/setmain): запертый набор им обходится, ровно как /hp
    обходит машину смерти. Механика не должна оказываться сильнее людей за столом.
    Проверка кодов при этом остаётся: право человека сильнее замка, но не сильнее схемы.

    Больше двух кодов — отказ, а не тихий срез: окно физически не позволяет третий,
    значит сюда он попадает только ручной командой, и об опечатке надо сказать.
    """
    if not isinstance(player, dict):
        return {"ok": False, "reason": STATS_BAD_CODE, "main_stats": []}
    if not trusted and clean_stats(player.get("stats")):
        return {"ok": False, "reason": STATS_LOCKED,
                "main_stats": list(player.get("main_stats") or [])}
    unique = []
    for raw in codes if isinstance(codes, list) else []:
        code = _stat_code(raw)
        if code is None:
            return {"ok": False, "reason": STATS_BAD_CODE, "main_stats": []}
        if code not in unique:
            unique.append(code)
    if not unique or len(unique) > rules.MAIN_STATS_MAX:
        return {"ok": False, "reason": STATS_BAD_CODE, "main_stats": []}
    player["main_stats"] = unique
    return {"ok": True, "reason": "", "main_stats": list(unique)}


def stats_line(player):
    """«СИЛ 12 ЛОВ 16 ТЕЛ 10 ИНТ 13 МДР 8 ХАР 14» — строка для промпта и /sheet.

    Одна функция на все места вывода: два разных формата одного и того же разъехались бы
    при первой же правке. Пустая строка, пока набор не сохранён, — пустое поле в промпте
    не стоит ничего.
    """
    stats = clean_stats(player.get("stats")) if isinstance(player, dict) else {}
    if not stats:
        return ""
    return " ".join(f"{code} {stats[code]}" for code in rules.STAT_CODES)


# Производные статы по правилам DnD (этап 16). max_hp в карточке хранит БАЗУ от хоста
# без телосложения; эффективный максимум считается на чтении и учитывается везде, где
# здоровье капается. КД пока только для отображения: механической атаки ещё нет.
def ability_mod(player, code):
    """(значение - 10) // 2 через правила. Мусорная характеристика даёт честный ноль."""
    stats = clean_stats(player.get("stats")) if isinstance(player, dict) else {}
    value = stats.get(code)
    if not isinstance(value, int) or isinstance(value, bool):
        return 0
    return rules.stat_modifier(value)


def effective_max_hp(player):
    """Максимум здоровья с бонусом Телосложения (минимум 1).

    База от хоста может быть любой, бонус не должен утопить персонажа ниже единицы:
    даже у ослабленного проклятием (ТЕЛ 1, мод -5) остаётся живой максимум.
    """
    base = int((player or {}).get("max_hp") or 1)
    return max(1, base + ability_mod(player, "ТЕЛ"))


# Состояния персонажа. Строки, а не набор флагов: состояние надо печатать в промпт,
# в карточку и в объявление, и три места, каждое со своим «если dead, иначе если...»,
# разъехались бы при первом же новом состоянии.
#
# STABLE больше НЕ СУЩЕСТВУЕТ. Он был единственным состоянием «жив, но не играет», и
# на живой партии именно оно всё и остановило: три успешных спасброска прекращали броски,
# но оставляли персонажа на нуле ХП без сознания — а поднять его было нечем, кроме /hp
# от хоста. Оба игрока так и пролежали до конца сессии, четыре раунда ушли в пустые сцены.
# Теперь стабилизация — это подъём на 1 ХП, то есть исход, а не новое ожидание.
ALIVE = "alive"
DYING = "dying"
DEAD = "dead"
# Причины отказа изменить здоровье. Как и у предметов — коды, фразы живут в server.py.
HP_DEAD = "hp_dead"
HP_TOO_BIG = "hp_too_big"
HP_NO_CHANGE = "hp_no_change"
HP_NOT_DYING = "hp_not_dying"
# Какую долю запаса вправе снять ОДИН блок ХП рассказчика вне боя (этап 27).
# Треть — решение пользователя после живой партии: «урон вне боя должен быть, но для
# каких-то особых событий». Прежний предел (|дельта| <= максимум ХП в apply_hp) особым
# событием не ограничивал ничего: у персонажа первого уровня с 10 ХП модель законно
# снимала все десять одной строкой, и «бродячие собаки укусили до начала боя» могли
# положить героя раньше, чем бой вообще начался.
#
# Доля, а не число: у волшебника первого уровня и воина пятого «серьёзная рана» — это
# разные числа, а «треть запаса» одинаково читается на любом уровне. Знаменателем, а не
# дробью 0.33: здоровье целое, и float здесь однажды дал бы 3.3333.
PEACE_DAMAGE_SHARE = 3


def peace_damage_limit(player):
    """Сколько урона максимум вправе нанести рассказчик вне боя. Не меньше 1.

    Минимум единица нужен персонажу с 1-2 ХП: обрезка в ноль превратила бы законную
    ловушку в «ничего не случилось», а игрок увидел бы прозу про рану без раны.
    """
    return max(1, effective_max_hp(player) // PEACE_DAMAGE_SHARE)


def cap_peace_damage(player, delta):
    """Обрезает урон рассказчика вне боя до трети запаса. Возвращает (дельта, срезано?).

    Отдельной функцией, а не проверкой внутри apply_hp, по границе ответственности:
    apply_hp — единственный путь ЛЮБОГО изменения здоровья, включая посчитанный кодом
    урон Огненного шара, который законно бывает больше трети. Обрезать надо не «всякую
    большую дельту», а именно ту, которую придумала модель в мирной сцене.

    Лечение не трогает: предел стоит против выдуманной смерти, а не против выдуманного
    спасения, и живой замер этапа 9 на лечении перекосов не показал.
    """
    if not isinstance(delta, int) or isinstance(delta, bool) or delta >= 0:
        return delta, False
    limit = peace_damage_limit(player)
    if -delta <= limit:
        return delta, False
    return -limit, True

# На сколько поднимается стабилизированный. Единица, как в 5e при лечении с нуля:
# персонаж возвращается в игру, но остаётся на грани, и следующий удар снова его уложит.
STABILIZE_HP = 1


def state_of(player):
    """Состояние по правилам 5e: жив, при смерти, мёртв.

    Считается из полей, а не хранится отдельным полем. Отдельное поле пришлось бы
    держать в согласии с hp при каждом изменении, и первое же расхождение («dead, но
    hp 7») было бы неотличимо от нормы. Здесь противоречие невозможно по построению.
    """
    if not isinstance(player, dict):
        return ALIVE
    if player.get("dead"):
        return DEAD
    return ALIVE if int(player.get("hp") or 0) > 0 else DYING


def can_act(player):
    """Может ли персонаж заявлять действия.

    Без сознания — значит без сознания. Это отказ игроку, и он уместен: он часть правил
    5e, а не сбой механики. Отряд при этом видит спасброски каждый раунд и может помочь,
    поэтому игрок не выключен из игры, а поставлен в положение, из которого его вытаскивают.
    """
    return state_of(player) == ALIVE


def _reset_death(player):
    """Сброс машины смерти. Отдельной функцией, потому что вызывается из четырёх мест
    (лечение, натуральная 20, /hp хоста, стабилизация) и забыть одно поле было бы легко."""
    player["death_successes"] = 0
    player["death_failures"] = 0
    player["dead"] = False


def _result(player, delta=0, reason="", was=0, was_state=ALIVE, **extra):
    """Единая форма ответа всех функций здоровья.

    И готовые числа, и состояние до/после: server.py по этому собирает и фразу игроку,
    и структуру для интерфейса, ничего не досчитывая. Досчитывать было бы вторым местом,
    где живут правила.
    """
    answer = {"ok": not reason, "reason": reason, "delta": delta,
              "was": was, "hp": int(player.get("hp") or 0),
              "max_hp": effective_max_hp(player),
              "was_state": was_state, "state": state_of(player),
              "successes": int(player.get("death_successes") or 0),
              "failures": int(player.get("death_failures") or 0),
              "auto_fail": False, "roll": None}
    answer.update(extra)
    return answer


def apply_hp(player, delta, trusted=False):
    """ЕДИНСТВЕННЫЙ путь изменения здоровья. Возвращает разложенный результат.

    Через неё идут все четыре источника: дельта рассказчика, /hp хоста, спасброски
    и лечение. Ровно как apply_items для сумки, и по той же причине: правила, разложенные
    по четырём вызовам, разъезжаются, а разъехавшись — тихо.

    Правила 5e, которые здесь живут:

    - ноль ХП — это НЕ смерть, а состояние «при смерти». Смерть наступает по трём
      провалам спасброска, то есть минимум через три раунда, в которые отряд всё видит;
    - урон по персонажу при смерти — автоматический провал спасброска. Отдельного броска
      не будет: удар по лежащему и есть провал;
    - любое лечение выводит из состояния целиком: hp = размер лечения, счётчики с нуля.
      Не «hp += delta», потому что складывать с нулём незачем, а формулировка «встал
      с тем, что влили» ближе к правилу «healing brings you back to 1 hp or more».

    trusted=True — источник человек (/hp хоста). Тогда сняты ОБА предохранителя: и предел
    на размер дельты, и запрет менять мёртвого. Человек должен иметь возможность поднять
    персонажа руками, в том числе после окончательной смерти: механика не должна
    оказываться сильнее людей за столом.

    trusted=False — дельта от рассказчика. Предел |delta| <= max_hp: правило massive
    damage мы намеренно не реализуем (летальность даёт недосягаемость персонажа, а не
    число), поэтому дельта больше максимума не значит ничего, кроме того, что модель
    сочиняет. Замер этапа 9, 52 живых запроса: модель считает урон разумно по ситуации
    (крыса -1/-2, огр -1/-2, пропасть -10, лава -9) и ни разу не превысила максимум —
    то есть предел не рабочий инструмент, а страховка от выброса.

    Чего здесь НЕТ намеренно: проверки «а не слишком ли мало у него осталось». Модель
    не смотрит на остаток здоровья (замерено: раненый на 2/10 умирал в 2 случаях из 6),
    и первым порывом было попросить её смотреть. Предостережение в промпте нечестные
    смерти убрало, но сломало законные: прыжок с высоты десяти этажей стал давать -4.
    Поэтому смерть от нуля ХП не запрещается вовсе — она просто перестаёт быть мгновенной.
    """
    if not isinstance(player, dict):
        return _result({}, reason=HP_NO_CHANGE)
    was = int(player.get("hp") or 0)
    was_state = state_of(player)
    max_hp = effective_max_hp(player)
    # Дельта принимается только целым числом или строкой с числом. bool и float отвергаем
    # явно: int(True) это 1, а int(1.9) это 1, то есть чужая опечатка молча превратилась бы
    # в настоящее изменение здоровья. Из игры сюда всегда приходит int — нецелое значит
    # битые данные, и правильный ответ на них «ничего не делать».
    if isinstance(delta, bool) or isinstance(delta, float):
        return _result(player, reason=HP_NO_CHANGE, was=was, was_state=was_state)
    try:
        delta = int(delta)
    except (TypeError, ValueError):
        return _result(player, reason=HP_NO_CHANGE, was=was, was_state=was_state)
    if not delta:
        return _result(player, reason=HP_NO_CHANGE, was=was, was_state=was_state)
    if was_state == DEAD and not trusted:
        return _result(player, delta=delta, reason=HP_DEAD, was=was, was_state=was_state)
    if abs(delta) > max_hp and not trusted:
        return _result(player, delta=delta, reason=HP_TOO_BIG, was=was, was_state=was_state)

    if delta > 0:
        # Лечение. Из нуля поднимает целиком: и мёртвого (только руками хоста),
        # и умирающего.
        _reset_death(player)
        player["hp"] = min(max_hp, (was if was > 0 else 0) + delta)
        return _result(player, delta=delta, was=was, was_state=was_state)

    if was > 0:
        player["hp"] = max(0, was + delta)
        if player["hp"] == 0:
            # Упал в первый раз: счётчики с нуля, спасброски начнутся со следующего раунда.
            _reset_death(player)
        return _result(player, delta=delta, was=was, was_state=was_state)

    # Урон по тому, кто уже на нуле — автоматический провал спасброска.
    return _record_death_failure(player, delta=delta, was=was, was_state=was_state,
                                 auto_fail=True)


def _record_death_failure(player, count=1, **extra):
    """Провал спасброска. Три провала — смерть.

    Провалы и успехи считаются до порога и не сбрасываются между раундами: в 5e это
    накопительный счёт, и именно он даёт отряду три раунда на вмешательство.
    """
    player["death_failures"] = min(rules.DEATH_FAILS_NEEDED,
                                   int(player.get("death_failures") or 0) + count)
    if player["death_failures"] >= rules.DEATH_FAILS_NEEDED:
        player["dead"] = True
    return _result(player, **extra)


def apply_death_save(player, roll, dc=None):
    """Применяет УЖЕ брошенный спасбросок. Кубик кидает rules, состояние меняет этот модуль.

    Разделение нужно для тестов: машину состояний надо проверять на дословных числах
    (20, 1, 10, 9), а не на том, что выдал генератор.

    dc — порог сложности. None значит каноничную десятку. Порог живёт здесь, а не только
    в rules.death_save, потому что решение о судьбе броска принимает ЭТА функция: иначе
    на низкой сложности check говорил бы «успех», а счётчик всё равно считал бы провал.
    """
    if not isinstance(player, dict):
        return _result({}, reason=HP_NOT_DYING)
    was, was_state = int(player.get("hp") or 0), state_of(player)
    if was_state != DYING:
        # Спасброск кидает только умирающий: живому и мёртвому кидать нечего.
        return _result(player, reason=HP_NOT_DYING, was=was, was_state=was_state)
    try:
        roll = int(roll)
    except (TypeError, ValueError):
        return _result(player, reason=HP_NOT_DYING, was=was, was_state=was_state)
    threshold = int(dc or rules.DEATH_SAVE_DC)

    if roll == rules.CRIT_SUCCESS:
        # Натуральная 20 — не просто успех: персонаж приходит в себя немедленно.
        return _raise_from_dying(player, was, was_state, roll=roll, dc=threshold)
    if roll == rules.CRIT_FAIL:
        return _record_death_failure(player, count=2, was=was, was_state=was_state,
                                     roll=roll, dc=threshold)
    if roll >= threshold:
        player["death_successes"] = min(rules.DEATH_SAVES_NEEDED,
                                        int(player.get("death_successes") or 0) + 1)
        if player["death_successes"] >= rules.DEATH_SAVES_NEEDED:
            return _raise_from_dying(player, was, was_state, roll=roll, dc=threshold)
        return _result(player, was=was, was_state=was_state, roll=roll, dc=threshold)
    return _record_death_failure(player, was=was, was_state=was_state, roll=roll,
                                 dc=threshold)


def _raise_from_dying(player, was, was_state, **extra):
    """Поднимает умирающего на STABILIZE_HP. Единственный путь наружу из «при смерти».

    Одна функция на три повода (три успеха, натуральная 20, удачный /aid) именно потому,
    что исход у них теперь одинаковый: три места с «hp = 1» разъехались бы при первой же
    правке правила, а расхождение было бы неотличимо от нормы.
    """
    _reset_death(player)
    player["hp"] = min(max(1, int(player.get("max_hp") or 1)), STABILIZE_HP)
    return _result(player, delta=player["hp"] - was, was=was, was_state=was_state, **extra)


def stabilize(player):
    """Успешная помощь товарища: /aid с прошедшим броском.

    Поднимает умирающего на STABILIZE_HP и НЕ трогает никого другого. Проверка состояния
    здесь, а не в server.py, по той же причине, что и всё остальное: правило должно жить
    в одном месте, иначе появится второй путь из состояния «при смерти».
    """
    if not isinstance(player, dict):
        return _result({}, reason=HP_NOT_DYING)
    was, was_state = int(player.get("hp") or 0), state_of(player)
    if was_state != DYING:
        return _result(player, reason=HP_NOT_DYING, was=was, was_state=was_state)
    return _raise_from_dying(player, was, was_state)


def set_hp(player, value, trusted=True):
    """/hp хоста: абсолютное значение превращается в дельту и уходит в apply_hp.

    Абсолют не пишется напрямую именно поэтому: иначе появился бы второй путь в поле hp,
    и вся машина состояний (стабилизация, счётчики, смерть) обходилась бы одной командой.
    Пересчёт в дельту стоит две строки и держит единственность пути.

    Возвращает результат apply_hp. Ноль обрабатывается особо: «поставить ровно 0» — это
    не «ничего не менять», а «уложить персонажа», и дельты для этого может не хватить,
    когда он уже на нуле.
    """
    if not isinstance(player, dict):
        return _result({}, reason=HP_NO_CHANGE)
    max_hp = effective_max_hp(player)
    try:
        target = max(0, min(max_hp, int(value)))
    except (TypeError, ValueError):
        return _result(player, reason=HP_NO_CHANGE)
    return apply_hp(player, target - int(player.get("hp") or 0), trusted=trusted)
