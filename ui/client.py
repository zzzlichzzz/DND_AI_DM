import json
import math
import os
import queue
import socket
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox, scrolledtext, ttk

try:
    import diag
except ImportError:
    # Клиент обязан запускаться даже без модуля журнала: заглушка молча съедает вызовы.
    class _NoDiag:
        @staticmethod
        def setup(*_a, **_k):
            return None

        @staticmethod
        def path():
            return None

        @staticmethod
        def info(*_a):
            pass

        warn = error = debug = info

        @staticmethod
        def exception(*_a):
            pass

        @staticmethod
        def install_hooks(*_a):
            pass

        # Добавлено этапом 33 вместе с уровнями и счётчиками: без этих имён
        # отсутствие журнала роняло бы клиент на AttributeError.
        @staticmethod
        def count(*_a, **_k):
            return None

        @staticmethod
        def block(*_a, **_k):
            return None

        @staticmethod
        def session():
            return ""

    diag = _NoDiag()

SETTINGS_FILE = "client.json"
# Папка, в которой игра держит всё своё: сейв хоста, настройки клиента, журналы
# (этап 28). Имя копией из dnd/config.py:SAVE_DIR — клиенту запрещено импортировать
# dnd, а совпадать эти два места обязаны, иначе игрок увидит две папки вместо одной.
SAVE_DIR_NAME = "save"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = "8765"
# Версия протокола, которую понимает этот клиент. Сервер присылает свою в limits;
# несовпадение не рвёт подключение, но честно предупреждат в журнале — разъехавшиеся
# сборки были причиной «у друга всё видно, а у меня пусто».
#
# 19: у заклинаний появилось прицеливание (target/range/radius/friendly_fire в spellbook),
# у бюджета действий — потраченное (used/reaction_used/move_left), и сервер шлёт тип
# «confirm» (подтверждение дружественного огня). Старый клиент не сможет ни навести
# Огненный шар, ни увидеть, что действие израсходовано.
#
# 20: сумка стала приватной. В карточках игроков поле inventory теперь ВСЕГДА пусто,
# а своя сумка приходит отдельным полем state['inventory'] разложенными записями
# ({name, uses, kind, description, target, range, throwable}). Вкладка «Инвентарь»
# рисуется из него; поля gear/gear_used больше нет.
#
# 23: у записей сумки появились damaged («снято с тела», выкуп вчетверо ниже книжной цены)
# и size_text (готовая фраза про мерку), у витрины — ремесло лавки. Клиент печатает
# пометку «[повреждено]» и гасит пункт применения у ценностей: без этого трофей выглядел
# бы как купленная вещь, а цена продажи — как ошибка счёта.
#
# 24: атаки от оружия и кулаки. Приехало поле attacks — чем игрок бьёт прямо сейчас
# (записи {name, kind, damage, damage_kind, hit, reach, ranged, target, command,
# nameless, ready, note, grip, description}), и команда /punch ЦЕЛЬ. Вкладка «Скиллы»
# рисует их квадратами над заклинаниями и наводит тем же прицелом; появилась вкладка
# «Задания» (пока заготовка). Формулы и бонусы считает сервер — клиент правил не знает.
CLIENT_PROTO = 26
# Столько же, сколько обрезает сервер, иначе клиент и сервер зовут игрока по-разному.
NAME_LIMIT = 32
HINT_OFFLINE = "Подключись, затем опиши персонажа: /desc, /traits, /skills"
PRIVATE_HEADER = "Только для тебя"
# Палитра: основной текст, приглушённый, золотой акцент, светлое золото для личного текста.
INK, DIM, GOLD, PALE_GOLD = "#f4f1ea", "#aeb6c5", "#d5a85b", "#e8d9b5"
# Затычка заменена настоящим интерфейсом (этап 10): подсказка ведёт к кнопке окна,
# а не к набору команд вручную.
# Порядок и подписи полей карточки в панели игроков. Тот же порядок, что в промпте.
# conditions здесь НЕТ: это список эффектов со сроками, его печатает conditions_text.
# inventory здесь тоже НЕТ (этап 22): сумка приватна, в чужих карточках она всегда
# пуста, а своя живёт на вкладке «Инвентарь» — показывать её ещё и в карточке значило бы
# двоить одно и то же и намекать, что чужую тоже видно.
SHEET_ORDER = (("description", ""), ("traits", "характер"), ("skills", "умения"),
               ("mood", "настроение"))
# Размеры панели боя. Карта лежит ПОВЕРХ текста сцены в правом верхнем углу, а
# текст её обтекает — слева, снизу и слева-снизу (решение пользователя). Раньше
# область сцены делилась сплиттером на две колонки, и под квадратным полем
# оставался пустой столбец во всю высоту; теперь под картой сразу идёт текст.
# MAP_DEFAULT_WIDTH/HEIGHT — заявочный размер кадра до первого замера, он же
# размер-заглушка при подборе клетки. MAP_SCENE_SHARE — доля ПЛОЩАДИ области
# сцены под карту («всего четверть пространства сцены»). MAP_SIDE_LIMIT —
# предохранитель по каждой стороне: на вытянутом окне четверть площади сама по
# себе позволила бы полю занять всю высоту или всю ширину, и обтекать было бы
# нечем. MAP_GUTTER_PX — зазор между картой и текстом, чтобы буквы не липли к
# рамке поля.
MAP_DEFAULT_WIDTH = 320
MAP_DEFAULT_HEIGHT = 176
MAP_FALLBACK_WIDTH = 320
MAP_SCENE_SHARE = 0.25
MAP_SIDE_LIMIT = 0.6
MAP_GUTTER_PX = 12
# Сдвиг карты от кромки текста. Отрицательный x — вглубь от правого края (anchor="ne").
# Режим отсчёта задан явно (`bordermode="outside"`), потому что по умолчанию place
# считает от ВНУТРЕННЕЙ области и прибавляет отступы текста (padx/pady=14): после
# отказа от ScrolledText карта уехала бы на 17px вниз от кромки, а не на 2, как
# согласовано визуально.
MAP_PLACE_X = -2
MAP_PLACE_Y = 2
# Тег обтекания в тексте сцены: строки под ним получают правый отступ равный
# ширине карты, и переносятся раньше, оставляя место под поле боя.
STORY_WRAP_TAG = "beside_map"

# Цвета клеток карты края по виду места (этап 32). Список видов закрыт на сервере
# (state.PLACE_KINDS), здесь только палитра; пустой ключ — вид неизвестен.
#
# Копией правил это не является: клиент не решает, какого вида место, — вид приходит
# готовым словом в view["map"], как и всё остальное на карте. Здесь ровно то, что клиенту
# и положено знать: чем красить.
MAP_KIND_COLORS = {
    "поселение": "#6b5a3e",
    "лес": "#2f4a33",
    "горы": "#4a4a56",
    "холмы": "#4a4433",
    "болото": "#3d3520",
    "вода": "#20304a",
    "поле": "#4a5236",
    "": "#2a3040",
}
# Шесть сторон гекса и шаг по каждой. Копия state.MAP_SIDES по инварианту 2 (клиенту
# запрещено импортировать dnd). Нужна ровно для одного: назвать словом сторону, в которую
# игрок щёлкнул по пустой клетке, — чтобы заявка читалась «идём на северо-восток», а не
# «идём в клетку 3,-1». Механики здесь нет: это геометрия сетки и шесть слов.
MAP_SIDE_STEPS = (("север", 0, -1), ("северо-восток", 1, -1), ("юго-восток", 1, 0),
                  ("юг", 0, 1), ("юго-запад", -1, 1), ("северо-запад", -1, 0))


def _hex_distance(first, second):
    """Расстояние между клетками гекс-карты. Копия state.hex_distance по инварианту 2.

    Клиенту запрещено импортировать dnd, а радиус окна карты считать надо: по нему
    подбирается размер клетки. Формула на три строки и от правил игры не зависит —
    это геометрия сетки, а не механика.
    """
    dq = int(first[0]) - int(second[0])
    dr = int(first[1]) - int(second[1])
    return max(abs(dq), abs(dr), abs(dq + dr))

# Копия dnd/rules.py:STAT_CODES и dnd/server.py:LIMITS_MESSAGE. Клиенту запрещено
# импортировать dnd (инвариант 2), а живое подключение сверяет числа сообщением limits —
# копия нужна только чтобы окно работало до его прихода и при мусорном сообщении.
STAT_CODES = ("СИЛ", "ЛОВ", "ТЕЛ", "ИНТ", "МДР", "ХАР")
STAT_TITLES = {"СИЛ": "Сила", "ЛОВ": "Ловкость", "ТЕЛ": "Телосложение",
               "ИНТ": "Интеллект", "МДР": "Мудрость", "ХАР": "Харизма"}
# Что покрывает характеристика при живом рассказчике. Формулировки про действия,
# а не про правила: игрок решает, что заявлять, глядя на сильные стороны персонажа.
# Упоминание /aid у Мудрости — не украшение: modifier читает AID именно отсюда.
STAT_HINTS = {
    "СИЛ": "Тяжёлые грузы, взлом грубой силой, удержать дверь, забраться без лестницы.",
    "ЛОВ": "Скрытность, акробатика, ловушки и западни, стрельба, кто действует первым.",
    "ТЕЛ": "Выносливость, сопротивление яду и болезни, держать удар, не утонуть.",
    "ИНТ": "Память и знания, головоломки, древние языки, оценка стоимости редкой вещи.",
    "МДР": "Внимательность, чутьё на ложь, выживание, первая помощь. "
           "От Мудрости идёт бросок помощи лежащему (/aid).",
    "ХАР": "Убеждение, обман, торг, первое впечатление, выступление перед толпой.",
}
DEFAULT_LIMITS = {"description": 120, "traits": 60, "skills": 100,
                  "mood": 60, "class_name": 24,
                  "stat_min": 1, "stat_max": 20, "main_max": 2,
                  "condition_chars": 60, "conditions_max": 4}


def stat_modifier(value):
    """Копия dnd/rules.py:stat_modifier — предпросмотр модификатора в окне."""
    return (int(value) - 10) // 2


class Tooltip:
    """Всплывающая подсказка. В tkinter её нет, поэтому двадцать строк здесь.

    Подсказка привязана к виджету и умирает вместе с ним: строки характеристик
    пересоздаются при каждом шаге раскладки, и висящие за мёртвыми ярлыками окна
    превратились бы в мусор на экране.
    """

    def __init__(self, widget, text):
        self.widget = widget
        self.text = text
        self.tip = None
        widget.bind("<Enter>", self.show)
        widget.bind("<Leave>", self.hide)
        widget.bind("<ButtonPress>", self.hide)

    def show(self, _event=None):
        if self.tip is not None:
            return
        # Чуть ниже виджета, но не дальше края экрана: подсказка у нижней границы
        # обязана раскрыться НАД виджетом, иначе её саму не видно.
        self.tip = tk.Toplevel(self.widget)
        self.tip.wm_overrideredirect(True)
        label = tk.Label(self.tip, text=self.text, justify="left", bg="#11141a",
                         fg="#f4f1ea", relief="solid", borderwidth=1, wraplength=280,
                         padx=8, pady=5, font=("Segoe UI", 9))
        label.pack()
        self.tip.update_idletasks()
        width = self.tip.winfo_reqwidth()
        height = self.tip.winfo_reqheight()
        x = self.widget.winfo_rootx() + 14
        below = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        screen_h = self.widget.winfo_screenheight()
        y = below if below + height < screen_h else self.widget.winfo_rooty() - height - 6
        self.tip.wm_geometry(f"+{max(0, min(x, self.widget.winfo_screenwidth() - width))}+{y}")

    def hide(self, _event=None):
        if self.tip is not None:
            self.tip.destroy()
            self.tip = None


# Сколько слотов в сумке. Копия dnd/content/items.py:INVENTORY_LIMIT по инварианту 2
# (клиенту запрещено импортировать dnd). Нужна только подписи «занято 3 из 20»:
# пределы держит сервер, и разойтись числам страшно только на глаз игрока.
INVENTORY_SLOTS = 20


def item_uses_text(uses):
    """«×3» или пусто. Заряды предмета для подписи квадрата и тултипа.

    Отдельная функция, потому что заряды печатаются в трёх местах (квадрат, тултип,
    строка меню), и «×0» вместо пустоты выглядело бы как испорченный предмет.
    """
    return f"×{uses}" if isinstance(uses, int) and not isinstance(uses, bool) \
        and uses > 1 else ""


# Что делает пункт «Использовать» для каждого вида предмета. Подписи, а не правила:
# правила знает сервер и присылает kind готовым (протокол 20). Игрок обязан видеть,
# что произойдёт, ДО того как ткнёт — «выпить» и «метнуть» это очень разные поступки.
#
# Снаряжение (протокол 22) сюда тоже входит, и подпись у него ОДНА на три вида:
# «Надеть». Оружие, доспех и щит различаются слотом, а поступок у них один, и три
# разных слова («взять», «облачиться», «повесить») были бы украшением, за которым
# игроку пришлось бы догадываться, что это то же действие. Боеприпас не применяется
# вовсе — его тратит выстрел, — поэтому у него честное «Нельзя применить».
#
# valuable (протокол 23) — ценность: шкура, клык, самоцвет. Применения у неё нет вовсе,
# её носят до прилавка, поэтому подпись говорит прямо: «Только на продажу». Пункт при
# этом остаётся серым, а не исчезает, — по той же причине, что у боеприпаса: усечённое
# меню читалось бы как поломка.
ITEM_ACTIONS = {"heal": "Выпить", "cure": "Выпить", "light": "Зажечь",
                "throw": "Метнуть", "tool": "Использовать",
                "weapon": "Надеть", "armor": "Надеть", "shield": "Надеть",
                "ammo": "Нельзя применить", "valuable": "Только на продажу"}
# Виды, у которых пункт применения СЕРЫЙ: применить их нельзя в принципе, и сервер
# отказал бы словами. Список здесь, а не условиями по месту, чтобы третий такой вид
# добавлялся одной строкой и не потребовал искать все ветки меню.
ITEM_INERT_KINDS = ("ammo", "valuable")

# --- Витрина торговца (протокол 21) ---
# Лавка — РЕЖИМ СЦЕНЫ, как карта боя, а не панель персонажа: в бою не торгуют, в лавке
# не воюют, и одновременно они не нужны никогда.
#
# Но расположена она ИНАЧЕ, чем карта (решение пользователя): полосой на всю ширину
# сверху, текст сцены под ней. Причина не только в том, что «полки» так и выглядят.
# Карта висит в углу, и текст обтекает её через тег с правым отступом, граница которого
# считается вручную по экранным координатам строк (см. reflow_story и _trim_story_wrap) —
# самый хрупкий код в клиенте. Полосе на всю ширину обтекание не нужно вовсе: она просто
# упакована выше текста, и место делит pack. Заодно под квадратом появляется место
# для цены, а сам квадрат можно сделать крупнее — рассмотреть товар.
#
# Сколько рядов полок. Два — как просил пользователь; товар, не влезший в два ряда,
# уезжает вправо и достаётся прокруткой, а не третьим рядом: полоса не должна расти
# в высоту, отнимая её у текста сцены.
SHOP_ROWS = 2
# Размер квадрата товара. Крупнее предметного (32) и крупнее прежней витрины в углу (44):
# полка на всю ширину это позволяет, а игрок должен видеть товар, а не его инициал.
SHOP_CELL = 64
# Отступ между квадратами и запас под подпись цены.
SHOP_GAP = 8
SHOP_PRICE_H = 20
# Ширина места под ПОРТРЕТ торговца слева (этап 30, решение пользователя: «оставалось
# небольшое пространство для картинки торговца слева»). Картинок в игре пока нет — здесь
# стоит заглушка с инициалом лавочника, и генерация изображений встанет ровно сюда.
#
# Место занято КАДРОМ, а не отступом: пустой отступ выглядел бы как ошибка раскладки,
# а рамка с инициалом читается как «здесь будет портрет».
SHOP_FACE_W = 96


# Спасбросков нужно три в каждую сторону, как в 5e. Числа продублированы из dnd/rules.py
# по той же причине, что и остальные копии: клиент не имеет права импортировать dnd.
DEATH_SAVES_NEEDED = 3
DEATH_FAILS_NEEDED = 3

# --- Справочник заклинаний для вкладки «Скиллы» ---
# Каталог заклинаний, стоимости кругов и уровни открытия знает ТОЛЬКО сервер:
# клиенту запрещено импортировать dnd (инвариант 2). Сервер присылает разложенный
# spellbook игрока полем state['spellbook'] (протокол 16) — как reach и производные
# статы. Здесь остаётся лишь названия групп кругов для разделительных полос: это
# чисто оформительский текст, к игровым правилам он не привязан.
CIRCLE_TITLES = {0: "Заговоры", 1: "Заклинания первого круга",
                 2: "Заклинания второго круга", 3: "Заклинания третьего круга",
                 4: "Заклинания четвёртого круга", 5: "Заклинания пятого круга"}


def condition_line(player):
    """Состояние машины смерти словами. Копия dnd/state.py:condition_line.

    Считается на клиенте из полей, а не приходит готовой строкой, потому что состояние
    надо показывать в карточке при КАЖДОЙ перерисовке, а не только в момент изменения:
    игрок, подключившийся посреди боя, обязан увидеть, что его товарищ умирает.

    Состояния «стабилизирован» больше нет: три успешных спасброска поднимают персонажа
    на ноги, поэтому между «при смерти» и «жив» ничего не осталось.
    """
    player = player if isinstance(player, dict) else {}
    if player.get("dead"):
        return "мёртв"
    try:
        hp = int(player.get("hp") or 0)
    except (TypeError, ValueError):
        return ""
    if hp > 0:
        return ""
    successes = player.get("death_successes") or 0
    failures = player.get("death_failures") or 0
    return (f"при смерти, успехов {successes} из {DEATH_SAVES_NEEDED}, "
            f"провалов {failures} из {DEATH_FAILS_NEEDED}")


def rounds_word(count):
    """«1 раунд», «2 раунда», «5 раундов». Копия dnd/effects.py:rounds_word (этап 42).

    Копия, а не импорт, по тому же правилу, что и остальные: клиенту запрещено
    импортировать dnd (инвариант 2). Два разных написания одного срока читались бы
    как разные механики, поэтому наборы сверяют эти функции дословно.
    """
    count = abs(int(count))
    if count % 10 == 1 and count % 100 != 11:
        return f"{count} раунд"
    if count % 10 in (2, 3, 4) and count % 100 not in (12, 13, 14):
        return f"{count} раунда"
    return f"{count} раундов"


def conditions_text(player):
    """«отравлен (2 раунда), хромает» — копия dnd/effects.py:conditions_line (этап 42).

    Эффекты приходят списком записей со сроком. Мусор от сервера окно не роняет:
    строка из старого сейва понимается как один бессрочный эффект.
    """
    raw = player.get("conditions") if isinstance(player, dict) else None
    if isinstance(raw, str):
        return " ".join(raw.split())
    if not isinstance(raw, list):
        return ""
    parts = []
    for entry in raw:
        if isinstance(entry, str):
            entry = {"text": entry, "rounds": None}
        if not isinstance(entry, dict):
            continue
        text = " ".join(str(entry.get("text") or "").split())
        if not text:
            continue
        rounds = entry.get("rounds")
        if isinstance(rounds, int) and not isinstance(rounds, bool) and rounds > 0:
            parts.append(f"{text} ({rounds_word(rounds)})")
        else:
            parts.append(text)
    return ", ".join(parts)


def stats_text(player):
    """«СИЛ 12 ЛОВ 16 …» для панели игроков. Копия dnd/state.py:stats_line по той же
    причине, что и inventory_line: клиенту запрещено импортировать dnd."""
    stats = player.get("stats") if isinstance(player, dict) else None
    if not isinstance(stats, dict) or not stats:
        return ""
    parts = []
    for code in STAT_CODES:
        value = stats.get(code)
        if isinstance(value, int) and not isinstance(value, bool):
            parts.append(f"{code} {value}")
    return " ".join(parts)


# Каждому полю карточки — своя команда. Ключи схемы и команды сервера исторически
# не совпадают (description -> /desc), поэтому соответствие живёт одной таблицей.
# conditions здесь НЕТ: эффекты навешивает рассказчик со сроком, а /cond игрока — отдельная
# команда с другим смыслом, и окно её не отправляет.
FIELD_COMMANDS = {"class_name": "/class", "description": "/desc", "traits": "/traits",
                  "skills": "/skills", "mood": "/mood"}

# Клиент не импортирует dnd. Эти стабильные protocol IDs нужны только для формы;
# сервер остаётся владельцем допустимых наборов и повторно проверяет каждый выбор.
CLASS_SKILLS = {
    "волшебник": (("arcana", "Магия"), ("history", "История"),
                   ("insight", "Проницательность"),
                   ("investigation", "Расследование"), ("medicine", "Медицина"),
                   ("religion", "Религия")),
    "воин": (("acrobatics", "Акробатика"),
              ("animal_handling", "Уход за животными"), ("athletics", "Атлетика"),
              ("history", "История"), ("insight", "Проницательность"),
              ("intimidation", "Запугивание"), ("perception", "Внимательность"),
              ("survival", "Выживание")),
}
CLASS_SKILL_COUNT = 2


class CharacterWindow:
    """Окно создания и правки персонажа (этап 10).

    Вся подача и ввод — здесь; итог уходит на сервер обычными командами, и окно само
    ничего не пишет в состояние клиента. Кнопки «+»/«−» шагают по ЗНАЧЕНИЯМ выданного
    набора, а не прибавляют единицу: сервер кинул 4d6 без худшего и проверяет, что
    раскладка — перестановка его набора, поэтому «+1» создало бы число, которого никто
    не бросал, и законно её отверг бы.
    """

    def __init__(self, client):
        self.client = client
        self.top = tk.Toplevel(client.root)
        self.top.title("Персонаж")
        # Высота стартовая, не финальная: после сборки окно подгоняется под содержимое,
        # иначе на крупном шрифте нижние характеристики оказываются за нижней кромкой
        # и игрок узнаёт о них, только растянув окно руками.
        self.top.geometry("580x680")
        self.top.configure(bg="#171a21")
        self.top.transient(client.root)
        self.fitted_signature = None
        # Закрытие крестом обязано обнулить ссылку у клиента, иначе кнопка «Персонаж»
        # считала бы окно открытым и больше никогда его не показала.
        self.top.protocol("WM_DELETE_WINDOW", self.close)
        # Поля карточки: (ключ схемы, подпись). Класс первым — он определяет персонажа.
        # Состояния здесь нет: эффекты навешивает игра со сроком, и поле для ручного
        # ввода рядом с ними выглядело бы как способ снять чужой эффект, которым оно
        # не является.
        self.fields = (("class_name", "Класс"), ("description", "Описание"),
                       ("traits", "Характер"), ("skills", "Умения"),
                       ("mood", "Настроение"))
        # Известные классы для выпадающего списка. Свободный текст тоже можно ввести:
        # сервер распознаёт синонимы («колдун» = волшебник), нераспознанное даёт
        # нейтральный профиль.
        self.class_choices = ("волшебник", "воин")
        self.entries = {}
        self.counters = {}
        self.skill_vars = {}
        self.main_vars = {code: tk.IntVar(value=0) for code in STAT_CODES}
        self.mains_initialized = False
        # Разложение: код характеристики -> выбранное значение или None.
        self.assign = {}
        self.offer_signature = None
        self.reroll_button = None
        self.save_button = None
        self.stats_head = None
        self.status_label = None
        self.build()
        self.refresh()
        self.fit_height()

    def fit_height(self):
        """Подгоняет высоту окна под содержимое, не выше экрана.

        Требуемая высота считается самим Tk по настоящим шрифтам и отступам, а не
        подобрана на глаз: при масштабировании Windows 125-150% вёрстка «на глаз»
        режет низ. Ручное растягивание пользователем не перетирается: подгонка
        повторяется только когда сменился предложенный набор — то есть изменилась
        сама структура, а не значения в уже видимых строках.
        """
        try:
            self.top.update_idletasks()
            needed = self.top.winfo_reqheight()
            limit = self.top.winfo_screenheight() - 120
            self.top.geometry(f"580x{max(420, min(needed, limit))}")
        except tk.TclError:
            pass

    def build(self):
        head = tk.Frame(self.top, bg="#171a21")
        head.pack(fill="x", padx=14, pady=(12, 4))
        tk.Label(head, text="Карточка персонажа", fg="#f4f1ea", bg="#171a21",
                 font=("Segoe UI", 13, "bold")).pack(side="left")
        tk.Label(head, text="подробности рассказываются в игре, а не здесь",
                 fg="#6b7280", bg="#171a21", font=("Segoe UI", 8, "italic")).pack(side="right")
        sheet = tk.Frame(self.top, bg="#20252f", padx=12, pady=10)
        sheet.pack(fill="x", padx=12)
        for key, label in self.fields:
            row = tk.Frame(sheet, bg="#20252f")
            row.pack(fill="x", pady=2)
            tk.Label(row, text=label, fg="#aeb6c5", bg="#20252f",
                     width=11, anchor="w", font=("Segoe UI", 9)).pack(side="left")
            if key == "class_name":
                # Класс — выпадающий список: печатать «волшебник» руками незачем,
                # а опечатка уводила бы в нейтральный профиль без заклинаний.
                entry = ttk.Combobox(row, values=list(self.class_choices),
                                     state="readonly", font=("Segoe UI", 10))
                entry.pack(side="left", fill="x", expand=True, ipady=3)
            else:
                entry = tk.Entry(row, bg="#2d3440", fg="#f4f1ea",
                                 insertbackground="white",
                                 relief="flat", font=("Segoe UI", 10))
                entry.pack(side="left", fill="x", expand=True, ipady=3)
            counter = tk.Label(row, text="", width=4, fg="#6b7280", bg="#20252f",
                               font=("Segoe UI", 8), anchor="e")
            counter.pack(side="left", padx=(6, 0))
            entry.bind("<KeyRelease>", lambda _event, key=key: self.update_counter(key))
            entry.bind("<<ComboboxSelected>>", self.on_class_selected if key == "class_name"
                       else lambda _event, key=key: self.update_counter(key))
            self.entries[key] = entry
            self.counters[key] = counter
        self.skill_head = tk.Label(
            self.top, text="Классовые навыки: выбери два", fg="#d5a85b", bg="#171a21",
            anchor="w", font=("Segoe UI", 9, "bold"))
        self.skill_head.pack(fill="x", padx=14, pady=(10, 2))
        self.skill_frame = tk.Frame(self.top, bg="#171a21")
        self.skill_frame.pack(fill="x", padx=14)
        self.rebuild_skill_choices()
        mains_note = tk.Label(
            self.top,
            text="Основная характеристика класса — к проверкам по ней идёт бонус "
                 f"мастерства (+{self.client.limits.get('proficiency', 2)}), "
                 "не больше двух.",
            fg="#aeb6c5", bg="#171a21", anchor="w", justify="left",
            wraplength=540, font=("Segoe UI", 9))
        mains_note.pack(fill="x", padx=14, pady=(10, 2))
        Tooltip(mains_note,
                "Бонус мастерства добавляется к броскам d20 по выбранной характеристике. "
                "Например, жрец с основной Мудростью помогает лежащему лучше: бросок помощи "
                "идёт от МДР.")
        mains = tk.Frame(self.top, bg="#171a21")
        mains.pack(fill="x", padx=14)
        self.main_checks = {}
        self.main_hints = {}
        for code in STAT_CODES:
            # В подписи только сокращение: шесть подписей вида «Телосложение (ТЕЛ)» не
            # укладывались в ряд и последние характеристики уезжали за кромку окна.
            # Полное имя и смысл никуда не делись — они в подсказке по наведению.
            self.main_checks[code] = tk.Checkbutton(
                mains, text=code, variable=self.main_vars[code],
                command=lambda c=code: self.on_main(c), bg="#171a21", fg="#f4f1ea",
                selectcolor="#2d3440", activebackground="#171a21",
                activeforeground="#f4f1ea", font=("Segoe UI", 9))
            self.main_checks[code].pack(side="left", padx=(0, 10))
            self.main_hints[code] = Tooltip(
                self.main_checks[code], f"{STAT_TITLES[code]} ({code}). {STAT_HINTS[code]}")
        self.stats_head = tk.Label(self.top, text="", fg="#d5a85b", bg="#171a21",
                                   anchor="w", justify="left", wraplength=540,
                                   font=("Segoe UI", 9))
        self.stats_head.pack(fill="x", padx=14, pady=(10, 2))
        self.stats_frame = tk.Frame(self.top, bg="#171a21")
        self.stats_frame.pack(fill="both", expand=True, padx=14)
        buttons = tk.Frame(self.top, bg="#171a21")
        buttons.pack(fill="x", padx=14, pady=(8, 4))
        self.reroll_button = tk.Button(buttons, text="Бросить заново", command=self.reroll,
                                       bg="#353d4d", fg="white", relief="flat", padx=10)
        self.reroll_button.pack(side="left")
        # Правило переброса видно по наведению, а не объясняется абзацем в интерфейсе:
        # до сохранения это обычное действие, после — кнопка всё равно выключена.
        Tooltip(self.reroll_button,
                "Переброс бесплатен, пока набор не сохранён. После сохранения характеристики "
                "меняет только хост командой /setstat.")
        self.save_button = tk.Button(buttons, text="Сохранить", command=self.save,
                                     bg="#35a370", fg="white", relief="flat", padx=14)
        self.save_button.pack(side="right")
        self.status_label = tk.Label(self.top, text="", fg="#d98f6a", bg="#171a21",
                                     anchor="w", justify="left", wraplength=540,
                                     font=("Segoe UI", 8))
        self.status_label.pack(fill="x", padx=14, pady=(0, 10))

    def player(self):
        players = self.client.state.get("players") if isinstance(self.client.state, dict) else None
        me = players.get(self.client.name) if isinstance(players, dict) else None
        return me if isinstance(me, dict) else {}

    def locked(self):
        """Непустой stats означает сохранённый набор — тот же признак, что на сервере.

        Отдельного флага нет намеренно, как и в dnd/state.py: противоречие «заперто,
        но значений четыре» невозможно по построению.
        """
        stats = self.player().get("stats")
        return isinstance(stats, dict) and bool(stats)

    def close(self):
        self.client.char_window = None
        self.top.destroy()

    def update_counter(self, key):
        limit = self.client.limits.get(key, 120)
        left = limit - len(self.entries[key].get())
        color = "#e0555f" if left < 0 else ("#7fd6a2" if left * 4 < limit else "#6b7280")
        self.counters[key].configure(text=str(left), fg=color)

    def on_class_selected(self, _event=None):
        self.update_counter("class_name")
        self.rebuild_skill_choices()

    def rebuild_skill_choices(self):
        selected = {skill for skill, var in self.skill_vars.items() if var.get()}
        for widget in self.skill_frame.winfo_children():
            widget.destroy()
        self.skill_vars = {}
        class_id = self.entries.get("class_name").get().strip().lower() \
            if self.entries.get("class_name") else ""
        options = CLASS_SKILLS.get(class_id, ())
        self.skill_head.configure(text="Классовые навыки: выбери два" if options
                                  else "Классовые навыки появятся после выбора класса")
        for index, (skill, label) in enumerate(options):
            var = tk.IntVar(value=1 if skill in selected else 0)
            self.skill_vars[skill] = var
            tk.Checkbutton(self.skill_frame, text=label, variable=var,
                           bg="#171a21", fg="#f4f1ea", selectcolor="#2d3440",
                           activebackground="#171a21", activeforeground="#f4f1ea",
                           font=("Segoe UI", 9)).grid(row=index // 2, column=index % 2,
                                                      sticky="w", padx=(0, 18))

    def selected_class_skills(self):
        return [skill for skill, var in self.skill_vars.items() if var.get()]

    def on_main(self, code):
        chosen = [c for c in STAT_CODES if self.main_vars[c].get()]
        max_main = int(self.client.limits.get("main_max", 2) or 2)
        if len(chosen) > max_main and self.main_vars[code].get():
            # Третья галочка молча снимается: разрешённых мест два, и это видно сразу,
            # а не отказом сервера после отправки.
            self.main_vars[code].set(0)

    def remaining(self):
        """Свободные значения набора: выданное минус уже разложенное."""
        offer = list(self.offer_values())
        for value in (v for v in self.assign.values() if v is not None):
            if value in offer:
                offer.remove(value)
        return sorted(offer)

    def offer_values(self):
        """Предложенный набор или пусто. Мусор от сервера окно не роняет."""
        raw = self.player().get("stat_offer")
        if not isinstance(raw, list) or len(raw) != len(STAT_CODES):
            return []
        values = [value for value in raw
                  if isinstance(value, int) and not isinstance(value, bool)]
        return values if len(values) == len(raw) else []

    def step(self, code, direction):
        """«+»/«−» выбирает следующее/предыдущее свободное значение выданного набора.

        Равные значения различаются экземплярами, а не величиной: при наборе 12,12,12
        вторая «12» назначается кнопкой «+» через возврат к минимуму свободных, когда
        больших не осталось. Так раскладка физически не может содержать число вне набора
        или дубли сверх выпавших.
        """
        current = self.assign.get(code)
        pool = self.remaining()
        if not pool:
            return
        if direction > 0:
            higher = [value for value in pool if current is None or value > current]
            pick = min(higher) if higher else min(pool)
        else:
            lower = [value for value in pool if current is None or value < current]
            pick = max(lower) if lower else max(pool)
        self.assign[code] = pick
        self.rebuild_stats()

    def reroll(self):
        # Кнопка остаётся транспортом: переброс делает та же команда /statroll.
        self.client.send("/statroll")

    def save(self):
        client = self.client
        if not client.sock:
            client.status.configure(text="Нет подключения к серверу")
            return
        over = [label for key, label in self.fields
                if len(self.entries[key].get()) > client.limits.get(key, 120)]
        if over:
            messagebox.showerror("Слишком длинно", "Сократи поля: " + ", ".join(over))
            return
        commands = [f"{FIELD_COMMANDS[key]} {self.entries[key].get().strip()}"
                    for key, _label in self.fields if self.entries[key].get().strip()]
        class_id = self.entries["class_name"].get().strip().lower()
        if class_id in CLASS_SKILLS:
            selected_skills = self.selected_class_skills()
            if len(selected_skills) != CLASS_SKILL_COUNT:
                messagebox.showerror(
                    "Классовые навыки",
                    f"Для класса нужно выбрать ровно {CLASS_SKILL_COUNT} навыка.")
                return
            commands.append("/choose class_skills " + " ".join(selected_skills))
        mains = [code for code in STAT_CODES if self.main_vars[code].get()]
        complete = bool(self.offer_values()) \
            and all(value is not None for value in self.assign.values()) \
            and set(self.assign) == set(STAT_CODES)
        partial = any(value is not None for value in self.assign.values()) and not complete
        if not self.locked():
            if mains:
                commands.append("/main " + " ".join(mains))
            if complete:
                pairs = " ".join(f"{code}={self.assign[code]}" for code in STAT_CODES)
                commands.append("/stats " + pairs)
            elif partial:
                answer = messagebox.askyesno(
                    "Раскладка не полна",
                    "Не все значения разложены. Сохранить карточку без характеристик?")
                if not answer:
                    return
                self.status_label.configure(
                    text="Сохранено без характеристик: раскладка не была полной.")
        for command in commands:
            client.send(command)
        # Подтверждением служит ответ сервера и новое состояние: локально числа
        # «сохранёнными» не объявляются — запертость решает только сервер.
        if complete and not self.locked():
            self.status_label.configure(text="Отправлено. Запирание подтвердит сервер.")

    def rebuild_stats(self):
        for widget in self.stats_frame.winfo_children():
            widget.destroy()
        stats = self.player().get("stats")
        stats = stats if isinstance(stats, dict) else {}
        offer = self.offer_values()
        if self.locked():
            self.stats_head.configure(
                text="Характеристики сохранены. Дальше их меняет только хост.")
            for code in STAT_CODES:
                value = stats.get(code)
                shown = f"{value} ({stat_modifier(value):+d})" \
                    if isinstance(value, int) and not isinstance(value, bool) else "—"
                title = tk.Label(self.stats_frame,
                                 text=f"{STAT_TITLES[code]}: {shown}",
                                 fg="#6b7280", bg="#171a21", width=24, anchor="w",
                                 font=("Segoe UI", 10))
                title.grid(row=STAT_CODES.index(code), column=0, columnspan=3,
                           sticky="w", pady=2)
                Tooltip(title, STAT_HINTS[code])
            self.reroll_button.configure(state="disabled")
            return
        self.reroll_button.configure(state="normal")
        if offer:
            signature = tuple(sorted(offer))
            if signature != self.offer_signature:
                # Новый бросок — новое разложение. Старый выбор стирается только здесь:
                # обновления состояния по чужим поводам не должны сносить ввод.
                self.offer_signature = signature
                self.assign = {code: None for code in STAT_CODES}
                # Структура изменилась (появились шесть строк) — окно обязано показать
                # их целиком, а не ждать, пока игрок догадается растянуть рамку.
                self.fit_height()
            self.stats_head.configure(
                text=f"Разложи предложенный набор по характеристикам: "
                     f"{', '.join(str(v) for v in sorted(offer, reverse=True))}")
            for code in STAT_CODES:
                row = STAT_CODES.index(code)
                current = self.assign.get(code)
                mark = f"{current} ({stat_modifier(current):+d})" if current is not None else "—"
                title = tk.Label(self.stats_frame, text=STAT_TITLES[code],
                                 fg="#f4f1ea", bg="#171a21",
                                 width=12, anchor="w", font=("Segoe UI", 10))
                title.grid(row=row, column=0, sticky="w", pady=1)
                Tooltip(title, STAT_HINTS[code])
                tk.Label(self.stats_frame, text=mark, fg="#d5a85b", bg="#171a21",
                         width=8, anchor="center", font=("Segoe UI", 10, "bold")).grid(
                    row=row, column=1)
                tk.Button(self.stats_frame, text="−", command=lambda c=code: self.step(c, -1),
                          bg="#353d4d", fg="white", relief="flat", width=3).grid(row=row,
                                                                                 column=2)
                tk.Button(self.stats_frame, text="+", command=lambda c=code: self.step(c, 1),
                          bg="#353d4d", fg="white", relief="flat", width=3).grid(row=row,
                                                                                 column=3,
                                                                                 padx=(6, 0),
                                                                                 pady=1)
            free = sorted(offer)
            for value in (v for v in self.assign.values() if v is not None):
                if value in free:
                    free.remove(value)
            tail = ", ".join(str(value) for value in free) or "всё разложено"
            tk.Label(self.stats_frame, text=f"Осталось разложить: {tail}",
                     fg="#aeb6c5", bg="#171a21", anchor="w",
                     font=("Segoe UI", 9, "italic")).grid(row=len(STAT_CODES), column=0,
                                                          columnspan=4, sticky="w", pady=(8, 0))
        else:
            self.assign = {}
            self.offer_signature = None
            self.stats_head.configure(
                text="Набор ещё не брошен. Нажми «Бросить заново» — кубик кидает сервер.")

    def refresh(self):
        """Синхронизация окна с последним состоянием сервера.

        Текстовые поля перезаписываются, только если в них сейчас не печатают: иначе
        каждое чужое действие стирало бы ввод посередине слова. Галочки основных
        характеристик берутся из состояния один раз, дальше их ведёт игрок — иначе
        сервер затирал бы выбор между кликами.
        """
        me = self.player()
        for key, _label in self.fields:
            fresh = me.get(key) if isinstance(me.get(key), str) else ""
            entry = self.entries[key]
            if entry.get() != fresh and getattr(entry, "focus_get", lambda: None)() != entry:
                entry.delete(0, "end")
                entry.insert(0, fresh)
                self.update_counter(key)
        current_options = set(self.skill_vars)
        expected_options = {skill for skill, _label in CLASS_SKILLS.get(
            self.entries["class_name"].get().strip().lower(), ())}
        if current_options != expected_options:
            self.rebuild_skill_choices()
        owned = me.get("skill_proficiencies") if isinstance(
            me.get("skill_proficiencies"), list) else []
        for skill, var in self.skill_vars.items():
            var.set(1 if skill in owned else 0)
        if not self.mains_initialized:
            mains = me.get("main_stats") if isinstance(me.get("main_stats"), list) else []
            for code in STAT_CODES:
                self.main_vars[code].set(1 if code in mains else 0)
            self.mains_initialized = True
        # Запертый набор запирает и основные характеристики: сервер бы отказал, значит
        # и интерфейс не должен делать вид, что выбор возможен.
        locked = self.locked()
        checkbox_state = "disabled" if locked else "normal"
        for code in STAT_CODES:
            self.main_checks[code].configure(state=checkbox_state)
        self.rebuild_stats()


class ChoiceWindow:
    """Обязательный серверный выбор при создании или повышении уровня."""

    def __init__(self, client, prompt):
        self.client = client
        self.prompt = prompt if isinstance(prompt, dict) else {}
        self.vars = {}
        self.top = tk.Toplevel(client.root)
        self.top.title("Повышение уровня")
        self.top.configure(bg="#171a21")
        self.top.transient(client.root)
        self.top.protocol("WM_DELETE_WINDOW", self.close)
        self.body = tk.Frame(self.top, bg="#171a21", padx=16, pady=14)
        self.body.pack(fill="both", expand=True)
        self.build()

    def build(self):
        self.choice_id = str(self.prompt.get("id") or "")
        self.choose = max(1, int(self.prompt.get("choose") or 1))
        options = self.prompt.get("options")
        options = options if isinstance(options, list) else []
        tk.Label(self.body, text="Развитие персонажа", fg="#f4f1ea", bg="#171a21",
                 font=("Segoe UI", 14, "bold")).pack(anchor="w")
        tk.Label(self.body, text=f"Выбери {self.choose} из доступных вариантов.",
                 fg="#aeb6c5", bg="#171a21", font=("Segoe UI", 9)).pack(
                     anchor="w", pady=(2, 12))
        choices = tk.Frame(self.body, bg="#20252f", padx=10, pady=8)
        choices.pack(fill="both", expand=True)
        for option in options:
            if not isinstance(option, dict) or not option.get("id"):
                continue
            option_id = str(option["id"])
            variable = tk.IntVar(value=0)
            self.vars[option_id] = variable
            label = str(option.get("label") or option_id)
            stat = str(option.get("stat") or "")
            description = str(option.get("description") or "")
            suffix = f" ({stat})" if stat else ""
            text = label + suffix + (f"\n{description}" if description else "")
            check = tk.Checkbutton(choices, text=text, variable=variable, anchor="w",
                                   justify="left", wraplength=420, bg="#20252f",
                                   fg="#f4f1ea", selectcolor="#2d3440",
                                   activebackground="#20252f", activeforeground="#f4f1ea",
                                   font=("Segoe UI", 10))
            check.pack(fill="x", pady=3)
            if description:
                Tooltip(check, f"{label}{suffix}\n{description}")
        self.status = tk.Label(self.body, text="", fg="#d5a85b", bg="#171a21",
                               anchor="w", font=("Segoe UI", 9))
        self.status.pack(fill="x", pady=(10, 4))
        tk.Button(self.body, text="Подтвердить выбор", command=self.submit,
                  bg="#4d7cfe", fg="white", relief="flat", pady=7,
                  font=("Segoe UI", 10, "bold")).pack(fill="x")
        self.top.update_idletasks()
        width = min(520, self.top.winfo_screenwidth() - 80)
        height = min(max(260, self.top.winfo_reqheight()), self.top.winfo_screenheight() - 120)
        self.top.geometry(f"{width}x{height}")

    def submit(self):
        selected = [option_id for option_id, variable in self.vars.items() if variable.get()]
        if len(selected) != self.choose:
            self.status.configure(text=f"Нужно выбрать ровно {self.choose}.")
            return
        self.client.send(f"/choose {self.choice_id} {' '.join(selected)}")
        self.status.configure(text="Выбор отправлен серверу.")

    def close(self):
        try:
            self.top.destroy()
        finally:
            self.client.choice_window = None


def settings_path():
    """Файл настроек лежит в папке save рядом с exe, а не во временной папке распаковки.

    Логика намеренно повторяет dnd/config.py, а не импортируется оттуда: клиент не
    должен знать про пакет dnd, иначе в клиентский exe попадёт код работы с Google
    API вместе с путём к ключу. build.py отдельно исключает модуль dnd из сборки.

    С этапа 28 файл лежит на уровень глубже — в save/ (решение пользователя: одна
    папка на всё, что игра о себе помнит). DND_SAVE_DIR переносит её целиком,
    DND_CLIENT_SETTINGS по-прежнему задаёт сам файл и старше по приоритету.
    """
    direct = os.getenv("DND_CLIENT_SETTINGS")
    if direct:
        return direct
    if getattr(sys, "frozen", False):
        base = os.path.dirname(os.path.abspath(sys.executable))
    else:
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    folder = os.getenv("DND_SAVE_DIR", "").strip() or os.path.join(base, SAVE_DIR_NAME)
    return os.path.join(folder, SETTINGS_FILE)


def legacy_settings_path():
    """Прежнее место файла настроек — рядом с exe. Для переноса при первом запуске."""
    if getattr(sys, "frozen", False):
        base = os.path.dirname(os.path.abspath(sys.executable))
    else:
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, SETTINGS_FILE)


def _clean(value, limit):
    if not isinstance(value, (str, int)) or isinstance(value, bool):
        return ""
    return str(value).strip()[:limit]


def load_settings():
    """Запомненные ник, адрес и порт. Битый или недоступный файл — не повод падать.

    Если нового файла нет, а старый (рядом с exe) есть — читаем старый: игрок не
    должен заново набирать адрес друга только потому, что сборка сменила папку.
    Перепишется он уже по новому пути, при первом же успешном подключении.
    """
    path = settings_path()
    if not os.path.exists(path):
        legacy = legacy_settings_path()
        if legacy != path and os.path.exists(legacy):
            path = legacy
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    port = _clean(data.get("port"), 5)
    return {
        "name": _clean(data.get("name"), NAME_LIMIT),
        "host": _clean(data.get("host"), 64) or DEFAULT_HOST,
        "port": port if port.isdigit() else DEFAULT_PORT,
    }


def save_settings(values):
    """Обрыв записи не страшен: следующий запуск не прочитает файл и возьмёт значения по умолчанию."""
    path = settings_path()
    try:
        # Папку создаём здесь же: у клиента её может не быть вовсе — сейв пишет
        # только хост, а игрок запускает один DND-client.exe в пустом каталоге.
        folder = os.path.dirname(path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(values, handle, ensure_ascii=False, indent=2)
    except OSError:
        pass


class DndClient:
    def __init__(self, root):
        self.root = root
        self.sock = None
        self.reader = None
        self.name = ""
        self.state = {}
        # Что уже продублировано в журнал: сцена и состояние приносят один и тот же
        # личный текст подряд, и без этого каждая запись двоилась бы.
        self.mirrored_private = ""
        self.settings = load_settings()
        # Пределы полей и границы характеристик. Стартуют копией DEFAULT_LIMITS и
        # перезаписываются сообщением limits от сервера: числа должны совпадать,
        # иначе клиент разрешит больше, чем сервер примет, а хвост молча обрежется.
        self.limits = dict(DEFAULT_LIMITS)
        self.char_window = None
        self.choice_window = None
        # Окно настроек одно, как и окно персонажа: повторный клик поднимает существующее.
        # Кнопки сложности живут в нём; до открытия словарь пуст, и подсветка по состоянию
        # просто ничего не делает.
        self.settings_window = None
        self.diff_buttons = {}
        self.think_buttons = {}
        self.inbox = queue.Queue()
        self.build()
        self.root.after(50, self.pump)

    def build(self):
        self.root.title("DND AI DM")
        # Стартовый размер вписываем в экран. Фиксированные 1100x700 на ноутбуке
        # с панелью задач физически не помещались, и нижняя кромка клиента уходила
        # под неё вместе с полем ввода.
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        self.root.geometry(f"{min(1100, screen_w - 40)}x{min(700, screen_h - 80)}")
        self.root.minsize(800, 520)
        self.root.configure(bg="#171a21")
        top = tk.Frame(self.root, bg="#20252f", padx=14, pady=10)
        top.pack(fill="x")
        tk.Label(top, text="DND AI DM", fg="#f4f1ea", bg="#20252f", font=("Segoe UI", 18, "bold")).pack(side="left")
        # Поля входа (Сервер/Порт/Имя) держим в кадрах: после подключения их прячем
        # (pack_forget), при разрыве возвращаем на место. Пока ждёшь перезапуска
        # сервера, не нужно перезаполнять адрес — он вернётся с прежним значением.
        # Кадры пакуются side="left" в порядке объявления, метка входа встаёт за ними.
        self.conn_fields = []
        for label, attr, value, width in [("Сервер", "host", self.settings["host"], 18),
                                          ("Порт", "port", self.settings["port"], 8),
                                          ("Имя", "name_entry", self.settings["name"], 20)]:
            field = tk.Frame(top, bg="#20252f")
            field.pack(side="left")
            tk.Label(field, text=label, fg="#aeb6c5", bg="#20252f").pack(side="left", padx=(24, 5))
            entry = tk.Entry(field, width=width, bg="#2d3440", fg="#f4f1ea", insertbackground="white", relief="flat")
            entry.insert(0, value)
            entry.pack(side="left")
            setattr(self, attr, entry)
            self.conn_fields.append(field)
        self.connect_button = tk.Button(top, text="Подключиться", command=self.connect, bg="#4d7cfe", fg="white", relief="flat", padx=12)
        self.connect_button.pack(side="right")
        # «Персонаж» переехал из правой панели СЮДА, вплотную слева к «Подключиться»:
        # карточку заполняют до и во время игры, ей место рядом с входом, а не среди
        # игровых вкладок справа. Пакуется side="right" после connect_button, поэтому
        # оказывается непосредственно левее него.
        tk.Button(top, text="Персонаж", command=self.open_character,
                  bg="#4d7cfe", fg="white", relief="flat", padx=12).pack(
                      side="right", padx=(0, 8))
        tk.Button(top, text="Настройки", command=self.open_settings,
                  bg="#353d4d", fg="white", relief="flat", padx=10,
                  font=("Segoe UI", 9)).pack(side="right", padx=(0, 8))
        body = tk.PanedWindow(self.root, orient="horizontal", bg="#171a21", sashwidth=5)
        body.pack(fill="both", expand=True, padx=12, pady=12)
        left = tk.Frame(body, bg="#171a21")
        right = tk.Frame(body, bg="#20252f", padx=12, pady=12)
        body.add(left, stretch="always", minsize=520)
        body.add(right, minsize=220)
        # Метки «Текущая сцена» над полем сцены больше нет: это единственный крупный
        # блок текста слева, подпись лишь занимала строку и поясняла очевидное.
        #
        # КОМПОНОВКА СЦЕНЫ: текст занимает область целиком, карта боя лежит ПОВЕРХ
        # него в правом верхнем углу, а текст её ОБТЕКАЕТ — слева, снизу и слева-снизу
        # (решение пользователя). Прошлая версия делила область сплиттером на две
        # колонки: карта справа, текст слева. Поле квадратное, поэтому под картой
        # оставался пустой столбец во всю высоту — ровно то, что пользователь просил
        # убрать. Сплиттера здесь больше нет: обтекание в двух колонках недостижимо,
        # одна панель не может быть L-образной.
        #
        # Обтекание сделано правым отступом (tag -rmargin) у верхних строк текста:
        # они переносятся раньше, оставляя справа полосу под карту; ниже карты отступ
        # снимается и строки идут во всю ширину. Это тот же приём, которым обтекание
        # рисует браузер, только границу приходится считать самим — см. reflow_story.
        self.scene_area = tk.Frame(left, bg="#171a21")
        self.scene_area.pack(fill="both", expand=True)
        # Заявочная высота минимальна НАМЕРЕННО: это нижний предел раскладки, а не
        # видимый размер — сцена растягивается через expand на всё, что осталось.
        # Большая заявка суммировалась с журналом в высоту, которой нет даже на
        # большом мониторе. width заявочная по той же причине: без неё Text просит
        # 80 знаков (~700px) и раздувает левую колонку.
        # Сцена — обычный tk.Text, а НЕ ScrolledText (решение пользователя): полосы
        # прокрутки у неё быть не должно. Прокрутка при этом работает — колесо, Home/End
        # и клавиши листания висят на биндингах класса Text и от полосы не зависят.
        # Раньше здесь стоял ScrolledText, и белая полоса справа мешала: она отъедала
        # ширину у текста и лезла в глаза посреди сцены. Журналы в правой колонке
        # полосы сохранили — там она к месту, записи листают часто и целенаправленно.
        self.story = tk.Text(self.scene_area, height=2, width=20, wrap="word", bg="#20252f", fg="#f4f1ea", insertbackground="white", relief="flat", padx=14, pady=14, font=("Segoe UI", 12))
        self.story.configure(state="disabled")
        self.story.pack(fill="both", expand=True)
        # Тег обтекания: правый отступ строк рядом с картой. Значение выставляется
        # в reflow_story по фактическому размеру поля.
        self.story.tag_configure(STORY_WRAP_TAG, rmargin=0)
        # Прокрутка сцены двигает строки под неподвижной картой, поэтому обтекание
        # надо пересчитывать. У чистого Text обработчик свободен (двигать ползунок
        # больше некому), поэтому вешаем свой напрямую.
        self.story.configure(yscrollcommand=self._on_story_scroll)
        # Карта боя создаётся ПОСЛЕ текста, чтобы лежать выше него в порядке
        # наложения, и размещается через place — единственный менеджер, который
        # позволяет виджету висеть над упакованным соседом. Кадр держит РОВНО размер
        # поля: пустоты под картой больше нет, ниже сразу идёт текст сцены.
        self.map_wrap = tk.Frame(self.scene_area, bg="#11141a",
                                 width=MAP_DEFAULT_WIDTH, height=MAP_DEFAULT_HEIGHT)
        # Размер кадра держим ЗА холстом: без этого Frame берёт запрос у ребёнка,
        # холст — у подобранной клетки, а клетка считается от размера кадра.
        # Замкнутый круг раздувал карту и отжимал текст сцены до пары слов в строке.
        self.map_wrap.pack_propagate(False)
        # Смена размера области сцены меняет и подобранную клетку, и границу
        # обтекания. Слушаем ОБЛАСТЬ, а не холст: холст теперь сам следует за
        # клеткой, и его Configure — следствие, а не причина.
        self._map_last_box = (0, 0)
        self.scene_area.bind("<Configure>", self._on_scene_resize)
        # Витрина торговца: ПОЛОСА НА ВСЮ ШИРИНУ выше текста сцены (решение пользователя),
        # то есть сцена делится по горизонтали — полки сверху, проза снизу.
        #
        # Кадр упакован в scene_area ПЕРЕД текстом и side="top", поэтому pack сам отдаёт
        # ему высоту сверху, а тексту оставляет остальное. Обтекание здесь не нужно вовсе,
        # в отличие от карты боя: та висит в углу через place, и текст обходит её ручным
        # правым отступом — самый хрупкий код в клиенте. Полосе достаточно pack.
        #
        # ВАЖЕН ПОРЯДОК: pack раздаёт место по порядку упаковки, а self.story упакован
        # выше в этом же методе. Поэтому здесь стоит before=self.story — иначе полка
        # встала бы ПОД текстом и при нехватке высоты обрезалась бы первой.
        self.shop_wrap = tk.Frame(self.scene_area, bg="#11141a",
                                  highlightthickness=1, highlightbackground="#2a3040")
        self.shop_wrap.pack_propagate(False)
        self.shop_head = tk.Label(self.shop_wrap, text="", fg=GOLD, bg="#11141a",
                                  anchor="w", justify="left",
                                  font=("Segoe UI", 10, "bold"), padx=8, pady=4)
        self.shop_head.pack(fill="x")
        # Тело витрины делится на две части (этап 30): слева МЕСТО ПОД ПОРТРЕТ торговца,
        # справа полки. Пропорция задана шириной кадра портрета, а не весами: полки должны
        # получать всю остальную ширину, сколько бы её ни было.
        self.shop_row = tk.Frame(self.shop_wrap, bg="#11141a")
        self.shop_row.pack(fill="both", expand=True, padx=6, pady=(0, 6))
        self.shop_face = tk.Frame(self.shop_row, width=SHOP_FACE_W, bg="#11141a")
        self.shop_face.pack(side="left", fill="y")
        self.shop_face.pack_propagate(False)
        # Полки на ХОЛСТЕ, потому что товара бывает больше, чем влезает в два ряда по
        # ширине окна (в большом городе — до двадцати позиций). Сжимать квадраты нельзя:
        # тогда пропадает то, ради чего полка и делалась крупной. Прежний комментарий
        # обещал горизонтальную прокрутку, которой в коде не было вовсе.
        self.shop_canvas = tk.Canvas(self.shop_row, bg="#11141a", highlightthickness=0)
        self.shop_canvas.pack(side="left", fill="both", expand=True)
        self.shop_body = tk.Frame(self.shop_canvas, bg="#11141a")
        self.shop_window = self.shop_canvas.create_window((0, 0), window=self.shop_body,
                                                          anchor="nw")
        # Колесо листает полки ВБОК, без Shift: полоса широкая и низкая, вертикали в ней
        # нет вовсе, поэтому привычный жест здесь означает «дальше по полке».
        self.shop_canvas.configure(xscrollincrement=SHOP_CELL // 2)
        for target in (self.shop_canvas, self.shop_body):
            target.bind("<MouseWheel>", self._on_shop_wheel)
            target.bind("<Button-4>", lambda _e: self.shop_canvas.xview_scroll(-2, "units"))
            target.bind("<Button-5>", lambda _e: self.shop_canvas.xview_scroll(2, "units"))
        self.shop_body.bind("<Configure>", lambda _e: self.shop_canvas.configure(
            scrollregion=self.shop_canvas.bbox("all")))
        # Признак «витрина сейчас на экране»: по нему решается, надо ли её убирать,
        # и не пересчитывается ли зря раскладка текста.
        self._shop_shown = False
        # Личный блок отличается цветом и курсивом: иначе игрок не видит границу между
        # тем, что знают все, и тем, что знает только он.
        self.story.tag_configure("private_header", foreground=GOLD, spacing1=12, spacing3=4,
                                 font=("Segoe UI", 10, "bold"))
        self.story.tag_configure("private", foreground=PALE_GOLD, font=("Segoe UI", 12, "italic"))
        # Нижний блок (журнал, подсказка, ввод) пакуется side="bottom" В ПЕРВУЮ
        # очередь, снизу вверх: pack раздаёт место по порядку упаковки, поэтому
        # упакованные первыми нижние виджеты гарантируют себе место при любой тесноте.
        # Раньше они шли последними сверху вниз — и именно их отрезало, когда карта
        # боя съедала вертикаль; поле ввода оказывалось за нижней кромкой окна.
        action = tk.Frame(left, bg="#171a21")
        action.pack(side="bottom", fill="x")
        self.action = tk.Entry(action, bg="#2d3440", fg="#f4f1ea", insertbackground="white", relief="flat", font=("Segoe UI", 11))
        self.action.pack(side="left", fill="x", expand=True, ipady=9)
        self.action.bind("<Return>", lambda _: self.send_action())
        tk.Button(action, text="Отправить действие", command=self.send_action, bg="#35a370", fg="white", relief="flat", padx=12).pack(side="left", padx=(8, 0))
        # Подсказка живёт прямо над полем ввода: именно здесь игрок решает, что писать.
        self.hint = tk.Label(left, text=HINT_OFFLINE, fg="#d5a85b", bg="#171a21", anchor="w",
                             justify="left", font=("Segoe UI", 9))
        self.hint.pack(side="bottom", fill="x", pady=(0, 5))
        # Журнал игры (self.log) переехал ОТСЮДА во вкладку «Группа», в подвкладку
        # рядом с «Мой журнал»: два потока текста (личные записи и общий журнал)
        # теснились под сценой и отъедали высоту у поля боя. Теперь левая колонка —
        # только сцена, карта и ввод. Метки «Журнал» здесь тоже больше нет.
        # Карта вне боя просто снимается с place, а её кадр остаётся жив: холст,
        # прокрутка и подобранная клетка доживают до следующего боя.
        self.map_wrap.place_forget()
        # Кнопки «Завершить раунд» здесь БОЛЬШЕ НЕТ: раунд начинается сам, когда заявились
        # все, кто мог. Она была лишним шагом — игроки всё равно жали её сразу после
        # последней заявки. Команда /go на сервере осталась: ею хост запускает раунд
        # досрочно, когда кто-то отошёл от компьютера, а стол ждать не хочет.
        # Правая панель разбита на ГОРИЗОНТАЛЬНЫЕ ВКЛАДКИ: «группа» (раунд, игроки,
        # журнал — то, что было тут раньше), «инвентарь» (пока заглушка) и «скиллы»
        # (spellbook игрока квадратиками по кругам). Левая часть (сцена, карта, ввод)
        # видна всегда — вкладки переключают только правую колонку.
        self.battle_canvas = None
        self._unit_anims = {}
        # Заклинание, которым игрок целится прямо сейчас, или None. Запись — та же, что
        # пришла в spellbook: клиенту нужны из неё radius (что подсветить) и target
        # (что спрашивать). Правила по-прежнему на сервере — прицел только рисует.
        self.aiming = None
        # Поколение анимации на юнит: защита от расслоения при быстрых кликах.
        self._anim_gen = {}
        self.active_tab = "группа"
        self.tab_buttons = {}
        # Подписи вкладок отдельно от кнопок: к «Скиллы» добавляется маркер «•», когда
        # в spellbook появилось новое заклинание, а игрок вкладку не открыл. Сигнал
        # об изучении нового (шаг 2): сервер прислал spellbook длиннее виденного.
        #
        # «Задания» (этап 29) — ЗАГОТОВКА по прямой заявке пользователя: «сделай просто
        # еще одну вкладку справа от "скиллы", это будет вкладка "задания", заготовка
        # на будущее». Механики квестов в игре пока нет вовсе, поэтому вкладка пустая
        # и честно об этом говорит, а не изображает работающий список.
        self.tab_titles = {"группа": "Группа", "инвентарь": "Инвентарь",
                           "скиллы": "Скиллы", "задания": "Задания", "карта": "Карта"}
        # Сколько заклинаний в spellbook игрок уже видел на открытой вкладке «Скиллы».
        # Прирост над этим числом — «новое», отмечаем точкой на кнопке.
        self.skills_seen = 0
        self.skills_new = False
        tabs_bar = tk.Frame(right, bg="#20252f")
        tabs_bar.pack(fill="x", pady=(0, 8))
        for key, label in (("группа", "Группа"), ("инвентарь", "Инвентарь"),
                           ("скиллы", "Скиллы"), ("задания", "Задания"),
                           ("карта", "Карта")):
            button = tk.Button(
                tabs_bar, text=label, command=lambda k=key: self.show_tab(k),
                bg="#353d4d", fg="white", relief="flat", padx=8, pady=5,
                font=("Segoe UI", 9, "bold"))
            button.pack(side="left", fill="x", expand=True, padx=(0, 2))
            self.tab_buttons[key] = button
        # Контейнер вкладок: все кадры создаются сразу, показывается один.
        # pack_forget/pack переключает видимость, содержимое не пересоздаётся.
        tab_body = tk.Frame(right, bg="#20252f")
        tab_body.pack(fill="both", expand=True)
        self.tabs = {
            "группа": tk.Frame(tab_body, bg="#20252f"),
            "инвентарь": tk.Frame(tab_body, bg="#20252f"),
            "скиллы": tk.Frame(tab_body, bg="#20252f"),
            "задания": tk.Frame(tab_body, bg="#20252f"),
            "карта": tk.Frame(tab_body, bg="#20252f"),
        }

        # --- Вкладка «группа»: раунд, «начать без остальных», игроки, журнал ---
        group = self.tabs["группа"]
        # Досрочный запуск: не «Завершить раунд», а именно «начать без опоздавших».
        # Команда /go на сервере досрочно запускает раунд, когда кто-то отошёл.
        # Кнопки «Бросить d20» больше нет: броски автоматические, сервер кидает сам.
        tk.Button(group, text="Начать раунд без остальных", command=lambda: self.send("/go"),
                  bg="#b86b32", fg="white", relief="flat", pady=6,
                  font=("Segoe UI", 8)).pack(fill="x")
        self.round_label = tk.Label(group, text="Раунд 1", fg="#d5a85b", bg="#20252f", font=("Segoe UI", 15, "bold"), anchor="w")
        self.round_label.pack(fill="x", pady=(18, 0))
        tk.Label(group, text="Игроки", fg="#f4f1ea", bg="#20252f", font=("Segoe UI", 13, "bold"), anchor="w").pack(fill="x", pady=(18, 8))
        self.players = tk.Frame(group, bg="#20252f")
        self.players.pack(fill="both", expand=True)
        # Журнал с ДВУМЯ подвкладками: «Мой журнал» (личные записи, что узнал именно
        # ты) и «Журнал игры» (общий поток событий — бывший self.log из-под сцены).
        # Переключаются как основные вкладки. На неактивной подвкладке в скобках —
        # счётчик непрочитанного: игрок должен видеть, что пропустил что-то в закрытой.
        self.journal_tab = "личный"
        self.journal_titles = {"личный": "Мой журнал", "игра": "Журнал игры"}
        self.journal_unread = {"личный": 0, "игра": 0}
        # Сколько записей «Моего журнала» игрок уже видел: журнал перерисовывается
        # целиком каждый state, поэтому непрочитанное считаем как прирост от виденного.
        self.knowledge_seen = 0
        self.journal_buttons = {}
        journal_bar = tk.Frame(group, bg="#20252f")
        journal_bar.pack(fill="x", pady=(14, 6))
        for key in ("личный", "игра"):
            button = tk.Button(
                journal_bar, text=self.journal_titles[key],
                command=lambda k=key: self.show_journal(k),
                bg="#353d4d", fg="white", relief="flat", padx=8, pady=4,
                font=("Segoe UI", 9, "bold"))
            button.pack(side="left", fill="x", expand=True, padx=(0, 2))
            self.journal_buttons[key] = button
        journal_body = tk.Frame(group, bg="#20252f")
        journal_body.pack(fill="x")
        # width заявочная и НАМЕРЕННО мала: по умолчанию ScrolledText просит 80 знаков
        # (~520px), и правая колонка раздувалась до половины окна, хотя карточки игроков
        # свёрстаны под wraplength=200. Отобранная ширина уходит тексту сцены и карте.
        self.knowledge = scrolledtext.ScrolledText(journal_body, height=8, width=24, wrap="word", bg="#11141a",
                                                  fg=DIM, relief="flat", state="disabled",
                                                  font=("Segoe UI", 9), padx=6, pady=6)
        self.knowledge.tag_configure("secret", foreground=GOLD)
        self.knowledge.tag_configure("common", foreground=DIM)
        self.knowledge.tag_configure("nothing", foreground="#6b7280", font=("Segoe UI", 9, "italic"))
        # Журнал игры (общий поток): переехал из-под сцены сюда, в подвкладку.
        self.log = scrolledtext.ScrolledText(journal_body, height=8, width=24, wrap="word", bg="#11141a",
                                             fg="#aeb6c5", relief="flat", state="disabled",
                                             font=("Segoe UI", 9), padx=6, pady=6)
        # Прибыль и убыль предметов красим: с этапа 8 сумку меняет рассказчик, и в общем
        # потоке журнала такие строки иначе теряются — а игрок должен заметить, что у него
        # что-то забрали, до того, как оно понадобится.
        self.log.tag_configure("gain", foreground="#7fd6a2")
        self.log.tag_configure("loss", foreground="#d98f6a")
        # Смерть и переход в «при смерти» красим отдельно от обычной убыли: строка
        # «Аня МЁРТВА» не должна выглядеть так же, как потеря факела.
        self.log.tag_configure("mortal", foreground="#e0555f", font=("Segoe UI", 9, "bold"))
        self.show_journal("личный")

        # --- Вкладка «инвентарь»: предметы игрока квадратиками ---
        inv = self.tabs["инвентарь"]
        tk.Label(inv, text="Инвентарь", fg="#f4f1ea", bg="#20252f",
                 font=("Segoe UI", 13, "bold"), anchor="w").pack(fill="x", pady=(4, 8))
        # Строка «сколько занято» над витриной: сумка не бездонна, и игрок должен
        # видеть заполнение до того, как находка не влезет.
        self.inventory_label = tk.Label(inv, text="", fg="#aeb6c5", bg="#20252f",
                                        anchor="w", font=("Segoe UI", 9))
        self.inventory_label.pack(fill="x", pady=(0, 8))
        # Контейнер перерисовывается целиком в render_inventory при каждом state:
        # заряды и доступность меняются каждый ход.
        self.inventory_body = tk.Frame(inv, bg="#20252f")
        self.inventory_body.pack(fill="both", expand=True)

        # --- Вкладка «скиллы»: атаки и spellbook игрока квадратиками ---
        skills = self.tabs["скиллы"]
        tk.Label(skills, text="Способности", fg="#f4f1ea", bg="#20252f",
                 font=("Segoe UI", 13, "bold"), anchor="w").pack(fill="x", pady=(4, 8))
        # Строка ресурсов ОДНОЙ линией над витриной (запрос пользователя):
        # «Манна[5\10], действие[1\1], доп.действие[1\1]». Здесь, а не в карточке
        # игрока, потому что решение «чем ударить» принимается глядя на квадраты, и
        # остаток ресурсов должен быть в том же взгляде. Числа приходят от сервера:
        # манна из карточки, бюджет действий полем action_budget (протокол 17).
        self.resources_label = tk.Label(skills, text="", fg="#aeb6c5", bg="#20252f",
                                        anchor="w", font=("Segoe UI", 9))
        self.resources_label.pack(fill="x", pady=(0, 8))
        # Контейнер перерисовывается целиком в render_skills при каждом state:
        # серый/цветной статус квадрата зависит от текущей манны и от боеприпаса.
        # Атаки и заклинания рисуются в ОДНОМ теле, друг под другом: это один и тот же
        # вопрос «чем я действую в этом раунде», и действие у них общее — одно за раунд.
        self.skills_body = tk.Frame(skills, bg="#20252f")
        self.skills_body.pack(fill="both", expand=True)

        # --- Вкладка «задания»: заготовка под квесты ---
        quests = self.tabs["задания"]
        tk.Label(quests, text="Задания", fg="#f4f1ea", bg="#20252f",
                 font=("Segoe UI", 13, "bold"), anchor="w").pack(fill="x", pady=(4, 8))
        # Пустая вкладка по заявке пользователя («заготовка на будущее»). Текст честно
        # говорит, что механики ещё нет: заглушка, изображающая работающий список,
        # читалась бы как поломка — игрок ждал бы записей и не понимал, почему их нет.
        self.quests_body = tk.Frame(quests, bg="#20252f")
        self.quests_body.pack(fill="both", expand=True)
        tk.Label(self.quests_body,
                 text="Заданий пока нет. Здесь появятся поручения, которые отряд взял "
                      "на себя: кто попросил, что обещал и чем это кончилось.",
                 fg="#6b7280", bg="#20252f", justify="left", anchor="w",
                 wraplength=200, font=("Segoe UI", 9, "italic")).pack(fill="x")

        # --- Вкладка «карта»: гексагональная карта края (этап 32) ---
        world = self.tabs["карта"]
        tk.Label(world, text="Карта края", fg="#f4f1ea", bg="#20252f",
                 font=("Segoe UI", 13, "bold"), anchor="w").pack(fill="x", pady=(4, 6))
        # Подпись места отряда: на самой карте название не печатается (в клетку не влезает),
        # а знать, где ты стоишь, нужно всегда.
        self.map_here = tk.Label(world, text="", fg="#d5a85b", bg="#20252f", anchor="w",
                                 justify="left", wraplength=200, font=("Segoe UI", 9, "bold"))
        self.map_here.pack(fill="x", pady=(0, 6))
        # Холст карты. БЕЗ прокрутки: решение пользователя — «пусть карта отображается так,
        # чтобы игрок был всегда в центре». Размер клетки поэтому подбирается под размах
        # карты и панель, а не наоборот; карта растёт — клетки мельчают.
        self.map_canvas = tk.Canvas(world, bg="#11141a", highlightthickness=1,
                                    highlightbackground="#2a3040")
        self.map_canvas.pack(fill="both", expand=True)
        self.map_canvas.bind("<Motion>", self._on_world_motion)
        self.map_canvas.bind("<Leave>", lambda _e: self._hide_world_tip())
        self.map_canvas.bind("<Button-1>", self._on_world_click)
        # Перерисовка при изменении размера панели: клетка считается от ширины холста,
        # и без этого карта осталась бы размером с прошлую компоновку.
        self.map_canvas.bind("<Configure>", lambda _e: self.render_map())
        # Последние данные карты от сервера и раскладка «клетка -> место» для попадания
        # курсором. Раскладка пересобирается при каждой отрисовке.
        self.map_data = {"places": [], "place": ""}
        self.map_cells = {}
        self.map_tip = None
        self.map_tip_key = None
        tk.Label(world, text="Наведи на клетку — покажет, что за место. Щелчок кладёт "
                             "в поле заявки «иду к …».",
                 fg="#6b7280", bg="#20252f", justify="left", anchor="w",
                 wraplength=200, font=("Segoe UI", 8, "italic")).pack(fill="x", pady=(6, 0))

        self.show_tab("группа")

        self.status = tk.Label(self.root, text="Не подключено", anchor="w", bg="#11141a", fg="#aeb6c5", padx=12, pady=6)
        self.status.pack(fill="x")
        # Ожидание раунда (этап 34). Строка состояния — не единственное место, где это
        # видно: бейдж у номера раунда стоит там, куда игрок смотрит, читая сцену. Обе
        # надписи восстанавливаются из этих полей, поэтому «пишет» не может остаться
        # висеть после конца раунда: снимок с resolving=False приходит обязательно —
        # и по нормальному пути, и по ветке ошибки генерации.
        self.status_base = "Не подключено"
        self.badge_base = ""
        self.waiting_since = None
        # Заглушка с самого старта, как и подсказка: пустой ящик без объяснения хуже.
        self.render_knowledge([])
        self.render_skills()
        self.render_inventory()

    def connect(self):
        """Только устанавливает TCP. Рукопожатие уходит в поток, чтобы окно не замерзало."""
        host, port = self.host.get().strip(), self.port.get().strip()
        try:
            sock = socket.create_connection((host, int(port)), timeout=8)
        except (OSError, ValueError) as error:
            # В журнал, а не только в окно с ошибкой: у собранного клиента консоли нет,
            # а «не подключается» — самая частая жалоба при игре по Radmin. Текст ошибки
            # различает «сервер не запущен» и «адрес закрыт файрволом».
            diag.warn(f"подключение к {host}:{port} не удалось: "
                      f"{type(error).__name__}: {error}")
            diag.count("неудачных подключений")
            messagebox.showerror("Ошибка подключения", str(error))
            return
        sock.settimeout(None)
        self.sock = sock
        self.reader = sock.makefile("r", encoding="utf-8")
        self.name = self.name_entry.get().strip()[:NAME_LIMIT] or "Игрок"
        self.connect_button.configure(state="disabled", text="Подключение...")
        self.status.configure(text=f"Подключаюсь к {host}:{port} как {self.name}...")
        threading.Thread(target=self.receive_loop, args=(sock, self.reader), daemon=True).start()

    def remember(self):
        """Пишем настройки только после рукопожатия: значит адрес рабочий, а на нём наш сервер.

        По самому TCP-connect сохранять нельзя — соединение может открыться с чем угодно.
        """
        self.settings = {"name": self.name,
                         "host": self.host.get().strip()[:64] or DEFAULT_HOST,
                         "port": self.port.get().strip()[:5] or DEFAULT_PORT}
        save_settings(self.settings)

    def disconnect(self, reason):
        self.sock = None
        self.reader = None
        self.connect_button.configure(state="normal", text="Подключиться")
        # Сначала гасим ожидание, потом пишем причину: иначе тикающий счётчик раунда
        # затёр бы её через полсекунды, и игрок не узнал бы, из-за чего вылетел.
        self.waiting_since = None
        self.status_base = reason
        self.status.configure(text=reason)
        self.show_conn_fields(True)
        self.update_hint()

    def show_conn_fields(self, visible):
        """Прячет или возвращает поля входа (Сервер/Порт/Имя).

        После рукопожатия поля не нужны и лишь занимают место; при разрыве они
        возвращаются с прежними значениями, чтобы не перезаполнять адрес, пока
        ждёшь перезапуска сервера. Порядок восстановления держим через before=,
        иначе кадры встали бы правее кнопок (pack side="left" добавляет в конец).
        """
        fields = getattr(self, "conn_fields", [])
        if visible:
            anchor = self.connect_button
            for field in reversed(fields):
                try:
                    field.pack(side="left", before=anchor)
                except tk.TclError:
                    field.pack(side="left")
                anchor = field
        else:
            for field in fields:
                field.pack_forget()

    def draw_battle_map(self, battle):
        """Рисует тактическую сетку с плавной интерполяцией юнитов.

        Карта живёт ПОКА ИДЁТ БОЙ: не удаляется при перерисовке состояния,
        не исчезает при подключении нового игрока посреди боя.
        Статика (сетка, стены, местность) рисуется каждый раз, но это дёшево.
        Юниты интерполируются от старой позиции к новой за 300 мс.

        Обёрнута в перехват намеренно: падение отрисовки карты не должно уносить
        с собой панель игроков и журнал, которые рисуются после неё.
        """
        try:
            self._draw_battle_map(battle)
        except Exception:
            diag.exception("отрисовке карты боя")

    def _draw_battle_map(self, battle):
        width = battle.get("width", 20)
        height = battle.get("height", 20)
        # Клетка подбирается под ЧЕТВЕРТЬ площади сцены (половина стороны по каждой
        # оси): карта лежит поверх текста в правом верхнем углу, а текст её обтекает.
        # Кадр держит РОВНО размер поля — пустоты под картой нет, ниже сразу текст.
        if self.battle_canvas is None:
            self.battle_canvas = tk.Canvas(
                self.map_wrap, bg="#11141a", highlightthickness=1,
                highlightbackground="#2a3040",
                height=MAP_DEFAULT_HEIGHT)
            cv_new = self.battle_canvas
            cv_new.bind("<Button-1>", self._on_canvas_click)
            # Движение мыши нужно только прицелу: он рисует красную площадь под
            # курсором. Обработчик дешёвый и выходит сразу, когда прицел выключен.
            cv_new.bind("<Motion>", self._on_canvas_motion)
            # Правая кнопка снимает прицел: выйти из режима, не выстрелив.
            cv_new.bind("<Button-3>", lambda _e: self.cancel_aim("прицел снят"))
            # Прокрутка поля: колесо — вверх/вниз, Shift+колесо и наклон колеса —
            # вбок. Средняя кнопка (нажатое колесо) тащит карту как рукой. Остаётся
            # на случай, когда окно слишком узкое и поле всё же не влезло целиком.
            for seq in ("<MouseWheel>", "<Shift-MouseWheel>"):
                cv_new.bind(seq, self._on_map_wheel)
            # Button-4/5 — прокрутка колесом на Linux-подобных платформах.
            cv_new.bind("<Button-4>", lambda e: cv_new.yview_scroll(-3, "units"))
            cv_new.bind("<Button-5>", lambda e: cv_new.yview_scroll(3, "units"))
            cv_new.bind("<Shift-Button-4>", lambda e: cv_new.xview_scroll(-3, "units"))
            cv_new.bind("<Shift-Button-5>", lambda e: cv_new.xview_scroll(3, "units"))
            cv_new.bind("<Button-2>", lambda e: cv_new.scan_mark(e.x, e.y))
            cv_new.bind("<B2-Motion>", lambda e: cv_new.scan_dragto(e.x, e.y, gain=1))
            cv_new.configure(yscrollincrement=36, xscrollincrement=36)
            # Холст заполняет кадр целиком, а кадр подогнан под поле: лишнего холста
            # под сеткой не остаётся. Ужимать холст по содержимому нельзя —
            # pack_propagate у кадра выключен именно чтобы разорвать круг
            # «кадр от холста, холст от клетки, клетка от кадра».
            cv_new.pack(side="top", fill="both", expand=True)
            self._battle_w = width
            self._battle_h = height
            self._battle_cell = max(10, min(28, MAP_FALLBACK_WIDTH // width))
            self._map_last_box = (0, 0)
            self._unit_anims = {}
            self._anim_gen = {}

        cv = self.battle_canvas

        # Бюджет карты — ЧЕТВЕРТЬ ПЛОЩАДИ сцены (MAP_SCENE_SHARE). Считаем через
        # площадь, а не «половина стороны по каждой оси»: поле квадратное, сцена —
        # нет, и от половины ширины с половиной высоты выходила бы то седьмая часть
        # площади, то треть, смотря какое окно. Наибольшая клетка, при которой поле
        # укладывается в долю площади: cell = sqrt(share*W*H / (w*h)).
        # Спрашиваем размер У ОБЛАСТИ СЦЕНЫ, а не у холста: холст теперь сам зависит
        # от подобранной клетки, и его размер — это прошлый кадр, а не свободное место.
        scene_w = self.scene_area.winfo_width()
        scene_h = self.scene_area.winfo_height()
        if scene_w <= 80:
            scene_w = MAP_FALLBACK_WIDTH * 2
        if scene_h <= 80:
            scene_h = MAP_DEFAULT_HEIGHT * 2
        area_budget = scene_w * scene_h * MAP_SCENE_SHARE
        by_area = int((area_budget / max(1, width * height)) ** 0.5)
        # Предохранители по сторонам: на вытянутом окне доля площади сама по себе
        # позволила бы карте занять всю высоту или всю ширину, и текст остался бы
        # без места для обтекания.
        by_side = min(int(scene_w * MAP_SIDE_LIMIT) // width,
                      int(scene_h * MAP_SIDE_LIMIT) // height)
        cell = max(10, min(28, by_area, by_side))
        map_px_w = width * cell
        map_px_h = height * cell
        if cell != getattr(self, "_battle_cell", 0) or \
                width != getattr(self, "_battle_w", 0) or \
                height != getattr(self, "_battle_h", 0):
            cv.delete("all")
            self._unit_anims = {}
            self._anim_gen = {}
            self._battle_cell = cell
            self._battle_w = width
            self._battle_h = height
        # Кадр ровно по полю плюс рамка холста (highlightthickness по 1 с каждой
        # стороны). Если поле не влезло даже минимальной клеткой — кадр ограничен
        # сторонами сцены, а остаток поля листается колесом.
        frame_w = min(int(scene_w * MAP_SIDE_LIMIT), map_px_w + 2)
        frame_h = min(int(scene_h * MAP_SIDE_LIMIT), map_px_h + 2)
        self.map_wrap.configure(width=frame_w, height=frame_h)
        self._place_battle_map(frame_w, frame_h)
        try:
            # Вся карта живёт в scrollregion; видимое окно в неё листается колесом.
            cv.configure(scrollregion=(0, 0, map_px_w, map_px_h))
        except tk.TclError:
            pass

        # Статика: сетка + стены + местность (рисуются каждый раз поверх,
        # но это дёшево — несколько сотен прямоугольников).
        cv.delete("grid_layer")
        for x in range(width):
            cv.create_line(x * cell, 0, x * cell, map_px_h,
                           fill="#1a1e26", tags="grid_layer")
        for y in range(height):
            cv.create_line(0, y * cell, map_px_w, y * cell,
                           fill="#1a1e26", tags="grid_layer")
        for wall in battle.get("walls", []):
            x, y = wall[0], wall[1]
            cv.create_rectangle(x * cell, y * cell, (x + 1) * cell, (y + 1) * cell,
                                fill="#4a4a5a", outline="#6a6a7a",
                                tags="grid_layer")
        colors = {"болото": "#3d3520", "вода": "#20304a", "огонь": "#4a2010"}
        for zone_name, cells in (battle.get("terrain") or {}).items():
            color = colors.get(zone_name.lower(), "#3d3520")
            for c in cells:
                x, y = c[0], c[1]
                cv.create_rectangle(x * cell + 1, y * cell + 1,
                                    (x + 1) * cell - 1, (y + 1) * cell - 1,
                                    fill=color, outline="", tags="grid_layer")
        cv.tag_lower("grid_layer")

        # Юниты: интерполция позиции от старой к новой за 300 мс. Позиции приходят
        # от сервера и одинаковы у всех: перемещение отправляется кликом сразу,
        # чтобы отряд мог координироваться до отправки заявок.
        units = battle.get("units") or {}
        anim_duration_ms = 300
        steps = 12
        interval_ms = anim_duration_ms // steps

        for name, unit in units.items():
            tx, ty = unit["pos"][0], unit["pos"][1]
            target_px = tx * cell + cell // 2
            target_py = ty * cell + cell // 2
            is_player = unit.get("is_player", False)
            color = "#4d7cfe" if is_player else "#e0555f"
            r = max(4, cell // 3)

            key = name
            prev = self._unit_anims.get(key)
            if prev is not None:
                # Незаконченную цепочку таймеров гасим немедленно: без этого быстрый
                # клик застал анимацию в полёте, брал из записи УЖЕ УДАЛЁННУЮ фигурку
                # (запись обновлялась только на последнем кадре) и заводил новую
                # цепочку рядом со старой. Старые цепочки жили сами по себе со своими
                # фигурками-сиротами — отсюда «расслоение» и копии игрока на карте.
                pending = prev.get("after_id")
                if pending:
                    try:
                        self.root.after_cancel(pending)
                    except Exception:
                        pass
                old_canvas_id = prev.get("oval_id")
                old_text_id = prev.get("text_id")
                # from_* обновляется каждым кадром, поэтому здесь всегда ТО, ГДЕ
                # фигурка видна прямо сейчас: новая анимация стартует без прыжка.
                start_px = prev.get("from_x", target_px)
                start_py = prev.get("from_y", target_py)
            else:
                # Новый юнит появляется на месте без анимации.
                start_px, start_py = target_px, target_py
                old_canvas_id = None
                old_text_id = None

            # Поколение анимации юнита. Новая перерисовка увеличивает счётчик, и
            # старая цепочка на ближайшем же кадре видит чужой номер и умирает.
            # Вторая линия обороны после after_cancel: колбэки, уже стоящие в очереди,
            # отменить нельзя, но им можно запретить работать.
            gen = self._anim_gen.get(key, 0) + 1
            self._anim_gen[key] = gen

            if start_px == target_px and start_py == target_py:
                # Уже на месте — просто рисуем финальную позицию.
                if old_canvas_id:
                    cv.coords(old_canvas_id,
                              target_px - r, target_py - r,
                              target_px + r, target_py + r)
                    cv.coords(old_text_id, target_px, target_py + r + 8)
                else:
                    oval_id = cv.create_oval(
                        target_px - r, target_py - r,
                        target_px + r, target_py + r,
                        fill=color, outline="white", width=1)
                    text_id = cv.create_text(
                        target_px, target_py + r + 8, text=name[:8],
                        fill="#f4f1ea", font=("Segoe UI", max(6, cell // 4)))
                    self._unit_anims[key] = {"oval_id": oval_id, "text_id": text_id,
                                             "from_x": target_px, "from_y": target_py}
                continue

            # Анимация: плавное движение от старой позиции к новой.
            if old_canvas_id:
                cv.delete(old_canvas_id)
                cv.delete(old_text_id)
            oval_id = cv.create_oval(
                start_px - r, start_py - r, start_px + r, start_py + r,
                fill=color, outline="white", width=1)
            text_id = cv.create_text(start_px, start_py, text=name[:8],
                                     fill="#f4f1ea",
                                     font=("Segoe UI", max(6, cell // 4)))
            # Записываем СРАЗУ, а не по завершении: следующее состояние может прийти
            # раньше конца анимации, и оно обязано найти живую фигурку, а не удалённую.
            # Параметры кадра лежат здесь же: кадр — МЕТОД класса, и ему передаётся
            # одна запись вместо десятка позиционных аргументов.
            record = {"oval_id": oval_id, "text_id": text_id,
                      "from_x": start_px, "from_y": start_py,
                      "canvas": cv, "radius": r, "steps": steps,
                      "interval": interval_ms,
                      "start": (start_px, start_py),
                      "target": (target_px, target_py)}
            self._unit_anims[key] = record
            self._animate_unit(record, key, gen, 0)

        # Полоски здоровья врагов. Отдельным слоем и БЕЗ анимации: полоска нужна для
        # решения «добивать или отойти», и читаться она должна сразу, а не догонять
        # фигурку 300 мс. Числа приходят от сервера готовыми (клиент не импортирует dnd);
        # у игроков полоски нет — их здоровье видно в панели отряда цифрами.
        cv.delete("hp_layer")
        bar_h = max(2, cell // 6)
        for name, unit in units.items():
            if unit.get("is_player"):
                continue
            hp = unit.get("hp")
            top = unit.get("max_hp")
            if not isinstance(hp, int) or not isinstance(top, int) or top <= 0:
                continue
            share = max(0.0, min(1.0, hp / top))
            x0 = unit["pos"][0] * cell + 2
            x1 = (unit["pos"][0] + 1) * cell - 2
            y0 = unit["pos"][1] * cell + 1
            cv.create_rectangle(x0, y0, x1, y0 + bar_h,
                                fill="#3a1c1c", outline="", tags="hp_layer")
            if share > 0:
                # Цвет по остатку: зелёный, жёлтый, красный. Тот же смысл, что у слова
                # состояния в промпте, — видно, кто на исходе, без чтения чисел.
                color = "#4caf50" if share > 0.5 else ("#d4a017" if share > 0.25
                                                       else "#e0555f")
                cv.create_rectangle(x0, y0, x0 + (x1 - x0) * share, y0 + bar_h,
                                    fill=color, outline="", tags="hp_layer")

        # Порядок слоёв: подсветка ниже юнитов, сетка ниже подсветки. Иначе синие
        # квадраты рисуются поверх фигурок и прячут их.
        self._highlight_reach(cv, cell)
        cv.tag_lower("move_radius")
        cv.tag_lower("grid_layer")

        # Чистим анимации исчезнувших юнитов: гасим их цепочки таймеров, иначе
        # ушедший с карты юнит продолжал бы жить невидимой цепочкой after().
        active_names = set(units.keys())
        gone = [nm for nm in self._unit_anims if nm not in active_names]
        for nm in gone:
            info = self._unit_anims.pop(nm)
            self._anim_gen.pop(nm, None)
            pending = info.get("after_id")
            if pending:
                try:
                    self.root.after_cancel(pending)
                except Exception:
                    pass
            cv.delete(info["oval_id"])
            cv.delete(info["text_id"])

    def _animate_unit(self, record, key, gen, step):
        """Один кадр анимации юнита. Метод, а НЕ вложенная функция — и это баг-фикс.

        Раньше кадр был замыканием, объявленным внутри цикла по юнитам, и рекурсивный
        вызов шёл через `lambda s=step+1: animate(s)`. Имя `animate` в этой lambda
        разрешалось ПОЗДНО — в момент срабатывания таймера, из окружения цикла, где
        оно к тому времени указывало на замыкание ПОСЛЕДНЕГО юнита. Поэтому второй
        кадр первого врага двигал уже второго врага (своими sx/sy по умолчанию), а
        первый застывал на месте после нулевого кадра. Отсюда жалоба живой партии:
        «один противник походил, второй долго стоит, пока что-то не случится» —
        второй доезжал только на следующей полной перерисовке, то есть на следующем
        состоянии от сервера. Модель тут не виновата: запрос был один и правильный,
        ломалась именно отрисовка.

        Проверка поколения остаётся: колбэки, уже стоящие в очереди Tk, отменить
        нельзя, но им можно запретить работать.
        """
        if self._anim_gen.get(key) != gen:
            return
        cv = record["canvas"]
        r = record["radius"]
        steps = record["steps"]
        sx, sy = record["start"]
        ex, ey = record["target"]
        t = step / steps
        cx = sx + (ex - sx) * t
        cy = sy + (ey - sy) * t
        try:
            cv.coords(record["oval_id"], cx - r, cy - r, cx + r, cy + r)
            cv.coords(record["text_id"], cx, cy + r + 8)
        except tk.TclError:
            # Холст пересобрали посреди анимации — кадр просто пропускаем.
            return
        record["from_x"], record["from_y"] = cx, cy
        if step < steps:
            record["after_id"] = self.root.after(
                record["interval"],
                lambda: self._animate_unit(record, key, gen, step + 1))
        else:
            record.pop("after_id", None)

    def _highlight_reach(self, cv, cell):
        """Рисует достижимые клетки из списка, присланного сервером.

        Своей геометрии у клиента нет намеренно: диагонали по варианту DMG (1-2-1-2)
        и удвоение за местность считает сервер тем же кодом, которым потом валидирует
        ход. Пока это были две реализации, подсветка обещала клетки, по которым
        приходил отказ.

        Пустой список — ход уже закрыт заявкой, подсветка гаснет сама.

        Tk не понимает 8-значный hex с альфой, поэтому заливка — готовый тёмно-синий,
        а не полупрозрачный синий.
        """
        cv.delete("move_radius")
        for pair in (self.state.get("reach") or []):
            if not (isinstance(pair, (list, tuple)) and len(pair) >= 2):
                continue
            x, y = pair[0], pair[1]
            cv.create_rectangle(
                x * cell + 2, y * cell + 2,
                (x + 1) * cell - 2, (y + 1) * cell - 2,
                outline="#4d7cfe", width=1, fill="#1c2a4a",
                tags="move_radius")
        cv.tag_lower("move_radius")

    def _on_map_wheel(self, event):
        """Колесо над картой листает поле по вертикали, Shift+колесо — по горизонтали.

        delta на Windows кратен 120; шаг в 3 инкремента (по 36px) даёт привычную
        скорость прокрутки. Без Shift крутим вертикаль.
        """
        if self.battle_canvas is None:
            return
        step = -3 if event.delta > 0 else 3
        try:
            if event.state & 0x0001:  # Shift зажат
                self.battle_canvas.xview_scroll(step, "units")
            else:
                self.battle_canvas.yview_scroll(step, "units")
        except tk.TclError:
            pass

    def _place_battle_map(self, frame_w, frame_h):
        """Кладёт карту в правый верхний угол ТЕКСТА сцены и обновляет обтекание.

        place, а не pack: только он даёт виджету висеть НАД упакованным соседом.
        in_=self.story принципиально: якорь берётся от самого текстового поля — карта
        обязана стоять у кромки ТЕКСТА, а не у кромки области, у которой могут быть
        свои отступы.

        bordermode="outside" задан явно. По умолчанию place отсчитывает от внутренней
        области, куда Tk включает `padx/pady` текста (по 14), и карта уезжала на 17px
        вниз от кромки вместо согласованных двух. Пока сцена была ScrolledText, разницы
        не было видно: там текст лежал во вложенном кадре, и отступы в отсчёт не попадали.
        """
        try:
            self.map_wrap.place(in_=self.story, relx=1.0, x=MAP_PLACE_X, y=MAP_PLACE_Y,
                                anchor="ne", bordermode="outside")
        except tk.TclError:
            return
        self.reflow_story(frame_w, frame_h)

    def hide_battle_map(self):
        """Снимает карту с места и распускает обтекание текста.

        Кадр и холст остаются живы: подобранная клетка и позиция прокрутки
        доживают до следующего боя.
        """
        try:
            self.map_wrap.place_forget()
        except tk.TclError:
            pass
        self.reflow_story(0, 0)

    def _on_shop_wheel(self, event):
        """Колесо над витриной листает полки ВБОК.

        Без Shift и без вертикали: полоса витрины низкая и широкая, товар уходит вправо,
        и вертикально листать в ней нечего. Тот же жест на карте боя означает вертикаль,
        и это не противоречие — там поле высокое.
        """
        canvas = getattr(self, "shop_canvas", None)
        if canvas is None:
            return
        try:
            canvas.xview_scroll(-2 if event.delta > 0 else 2, "units")
        except tk.TclError:
            pass

    def render_shop(self, shop):
        """Витрина торговца ПОЛОСОЙ над текстом сцены: полки сверху, проза снизу.

        Пустой словарь (торговца здесь нет) снимает полосу целиком — панель, висящая
        девять сцен из десяти, только отнимала бы высоту у текста.

        Карта боя имеет ПРИОРИТЕТ: если идёт бой, витрина не показывается даже при живом
        торговце. Драка в лавке — законная ситуация, и в ней игроку нужны клетки, а не
        прайс-лист; после боя полка вернётся сама.
        """
        goods = shop.get("goods") if isinstance(shop, dict) else None
        goods = [entry for entry in (goods if isinstance(goods, list) else [])
                 if isinstance(entry, dict) and str(entry.get("name") or "").strip()]
        battle = self.state.get("battle") if isinstance(self.state, dict) else None
        in_battle = isinstance(battle, dict) and battle.get("active")
        if not isinstance(shop, dict) or not shop.get("trader") or in_battle:
            self.hide_shop()
            return
        where = ", ".join(part for part in (shop.get("city"), shop.get("place")) if part)
        head = f"Лавка: {shop.get('trader')}"
        # Ремесло (протокол 23) стоит сразу за именем: оно объясняет состав полок, и
        # игрок должен читать витрину как осмысленную, а не как случайный набор.
        if shop.get("trade"):
            head += f", {shop['trade']}"
        head += f" · {where}" if where else ""
        head += f"   ·   при тебе {shop.get('purse') or 'пусто'}"
        if shop.get("persona"):
            head += f"   ·   {shop['persona']}"
        try:
            self.shop_head.configure(text=head)
        except tk.TclError:
            return
        self._shop_portrait(shop)
        for widget in self.shop_body.winfo_children():
            widget.destroy()
        if not goods:
            tk.Label(self.shop_body, text="Полки пусты — сегодня торговать нечем.",
                     fg="#6b7280", bg="#11141a",
                     font=("Segoe UI", 10, "italic")).pack(fill="x", pady=8)
            rows = 1
        else:
            # Раскладка по СТОЛБЦАМ: товар заполняет верхнюю полку, потом нижнюю. Это
            # важнее, чем кажется: при заполнении по строкам («первые два товара в один
            # столбец») полки читались бы вертикально, а глаз идёт по горизонтали.
            #
            # Число столбцов считается ОТ РЯДОВ, а не от ширины окна: два ряда по шесть
            # (решение пользователя) — это про то, сколько видно сразу, а не сколько
            # положено. Товар за краем достаётся колесом мыши, поэтому в большом городе
            # на полке законно лежат все двадцать позиций.
            rows = min(SHOP_ROWS, len(goods)) or 1
            columns = (len(goods) + rows - 1) // rows
            grid = tk.Frame(self.shop_body, bg="#11141a")
            grid.pack(fill="both", expand=True)
            for index, entry in enumerate(goods):
                self._shop_cell(grid, entry, index % columns, index // columns)
        # Высота полосы считается по числу рядов: полка не должна отнимать у текста
        # больше, чем ей нужно. Ширину не задаём вовсе — pack растянет на всю сцену.
        head_h = 30
        self.shop_wrap.configure(height=head_h + rows * (SHOP_CELL + SHOP_PRICE_H + SHOP_GAP) + 12)
        try:
            self.shop_wrap.pack(side="top", fill="x", before=self.story, pady=(0, 6))
        except tk.TclError:
            return
        # Прокрутка начинается СЛЕВА при каждой смене лавки: иначе, зайдя во вторую лавку
        # после того как долистал первую до конца, игрок увидел бы пустоту вместо полки.
        try:
            self.shop_canvas.xview_moveto(0.0)
        except tk.TclError:
            pass
        self._shop_shown = True

    def _shop_portrait(self, shop):
        """Место под портрет торговца слева от полок.

        Картинок в игре пока нет (генерация изображений — отдельный шаг), поэтому здесь
        заглушка: рамка с инициалом и ремеслом. Кадр, а не пустой отступ, по прямой
        причине — пустота слева читалась бы как сбой раскладки, а рамка с буквой
        объясняет, что здесь появится лицо лавочника.
        """
        face = getattr(self, "shop_face", None)
        if face is None:
            return
        for widget in face.winfo_children():
            widget.destroy()
        name = str(shop.get("trader") or "")
        box = tk.Frame(face, width=SHOP_FACE_W - 10, height=SHOP_CELL + SHOP_PRICE_H,
                       bg="#232833", highlightthickness=1, highlightbackground="#39404f")
        box.pack(pady=(4, 0))
        box.pack_propagate(False)
        tk.Label(box, text=name[:1].upper() or "?", fg="#8b93a3", bg="#232833",
                 font=("Segoe UI", 22, "bold")).pack(expand=True)
        tk.Label(face, text=str(shop.get("trade") or "")[:14], fg="#6b7280", bg="#11141a",
                 font=("Segoe UI", 7)).pack()

    def _shop_cell(self, grid, entry, column, row):
        """Один товар на полке: крупный квадрат, под ним цена и остаток.

        Серый квадрат означает «не по карману или кончилось», и признак приходит от
        сервера полем affordable: кошелёк хранится в медяках, клиент единиц не знает
        и считать доступность сам не должен. Тот же приём, что у заклинаний без манны.

        Цена и остаток стоят ПОД квадратом обычными подписями, а не в тултипе: игрок
        сравнивает цены глазами, и заставлять его наводиться на каждый товар значило бы
        превращать покупку в перебор.
        """
        name = str(entry.get("name") or "")
        ok = bool(entry.get("affordable"))
        count = entry.get("count") or 0
        holder = tk.Frame(grid, bg="#11141a")
        holder.grid(row=row, column=column, padx=SHOP_GAP // 2, pady=(4, 0), sticky="n")
        # Колесо над квадратом тоже листает полку: без этой привязки жест переставал
        # работать ровно там, где курсор чаще всего и находится — на товаре.
        holder.bind("<MouseWheel>", self._on_shop_wheel)
        cell = tk.Frame(holder, width=SHOP_CELL, height=SHOP_CELL,
                        bg="#2d3440" if ok else "#232833",
                        highlightthickness=1,
                        highlightbackground="#d5a85b" if ok else "#39404f")
        cell.pack()
        cell.pack_propagate(False)
        face = tk.Label(cell, text=name[:1].upper(),
                        fg="#f4f1ea" if ok else "#6b7280",
                        bg="#2d3440" if ok else "#232833",
                        font=("Segoe UI", 20, "bold"))
        face.pack(expand=True, fill="both")
        face.bind("<Button-1>",
                  lambda event, item=dict(entry): self.open_shop_menu(event, item))
        face.bind("<MouseWheel>", self._on_shop_wheel)
        # Название под квадратом: пока вместо картинок стоят инициалы, без подписи
        # витрина превращается в набор букв. Обрезается по ширине квадрата.
        tk.Label(holder, text=name[:11], fg="#aeb6c5" if ok else "#6b7280", bg="#11141a",
                 font=("Segoe UI", 7)).pack()
        tk.Label(holder,
                 text=str(entry.get("price_text") or "") if count else "кончился",
                 fg="#d5a85b" if ok else "#6b7280", bg="#11141a",
                 font=("Segoe UI", 9, "bold")).pack()
        line = "\u2500" * 22
        left = "кончился" if not count else f"осталось {count} шт"
        why = "" if ok else ("\nНе хватает денег" if count else "")
        Tooltip(face, f"{name}\n{line}\nЦена: {entry.get('price_text')}\n{left}\n{line}\n"
                      f"{entry.get('description') or 'описания нет'}{why}\n{line}\n"
                      f"Клик — купить")

    def open_shop_menu(self, event, entry):
        """Меню товара: купить. Отдельным меню, а не мгновенной покупкой по клику.

        Клик покупает сразу только в играх, где покупку легко отменить. Здесь деньги
        списываются насовсем, и промах мышью стоил бы игроку зелья, поэтому между
        кликом и сделкой стоит один осознанный шаг — как у предметов в сумке.
        """
        name = str(entry.get("name") or "").strip()
        if not name:
            return
        menu = tk.Menu(self.root, tearoff=0, bg="#20252f", fg="#f4f1ea",
                       activebackground="#4d7cfe", activeforeground="white",
                       font=("Segoe UI", 9))
        if entry.get("affordable"):
            menu.add_command(label=f"Купить за {entry.get('price_text')}",
                             command=lambda: self.send(f"/buy {name}"))
        elif not entry.get("count"):
            menu.add_command(label="Кончился", state="disabled")
        else:
            menu.add_command(label=f"Не хватает денег ({entry.get('price_text')})",
                             state="disabled")
        menu.add_separator()
        menu.add_command(label="Что при себе", command=lambda: self.show_tab("инвентарь"))
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def hide_shop(self):
        """Убирает полосу витрины. Текст сцены забирает высоту обратно сам.

        Проверка _shop_shown нужна не для скорости: hide_shop зовётся при каждом
        состоянии, а pack_forget уже убранного кадра ничего не ломает. Она нужна, чтобы
        не трогать раскладку зря — pack_forget заставляет Tk пересчитать всю колонку,
        а сцена в этот момент может анимировать карту боя.
        """
        if not getattr(self, "_shop_shown", False):
            return
        try:
            self.shop_wrap.pack_forget()
        except tk.TclError:
            pass
        self._shop_shown = False

    def reflow_story(self, frame_w, frame_h):
        """Обтекание: строки сцены рядом с картой получают правый отступ.

        Обтекания в tkinter нет, поэтому считаем сами. Приём: тег с -rmargin
        сужает строки, к которым применён, — они переносятся раньше, и справа
        остаётся полоса под карту. Тег нужен только на строках, попадающих в высоту
        карты; ниже её текст идёт во всю ширину. Так и получается L-образная область
        текста: слева от карты, под ней и слева-снизу.

        Здесь тег вешается на ВЕСЬ текст, а лишнее снимается вторым проходом
        (_trim_story_wrap) в момент простоя Tk. Разделение обязательно: границу
        считать можно только по фактической геометрии строк, а она пересчитывается
        уже после того, как тег изменил перенос. Считать её же в этом вызове —
        значит спрашивать раскладку, которой ещё нет: первая попытка так и дала
        границу в 14 символов вместо четырнадцати строк.
        """
        story = getattr(self, "story", None)
        if story is None:
            return
        try:
            story.tag_remove(STORY_WRAP_TAG, "1.0", "end")
            if frame_w <= 0 or frame_h <= 0:
                story.tag_configure(STORY_WRAP_TAG, rmargin=0)
                self._wrap_limit_px = 0
                return
            story.tag_configure(STORY_WRAP_TAG, rmargin=frame_w + MAP_GUTTER_PX)
            story.tag_add(STORY_WRAP_TAG, "1.0", "end")
            self._wrap_limit_px = frame_h + 2
            self.root.after_idle(self._trim_story_wrap)
        except tk.TclError:
            pass

    def _trim_story_wrap(self):
        """Оставляет отступ обтекания только на строках, стоящих РЯДОМ с картой.

        Границы считаются в ЭКРАННЫХ координатах поля, а не от начала текста:
        карта висит у верхнего края и при прокрутке не двигается, поэтому обтекать
        её должны те строки, которые сейчас видны в верхней части поля. Первая
        строка берётся по индексу «@0,0» — это верхняя видимая, а не первая в
        тексте; без этого прокрученная сцена теряла обтекание целиком и заезжала
        под карту.

        Идём по ОТОБРАЖАЕМЫМ строкам: при wrap="word" абзац — одна логическая
        строка, и логические индексы здесь бесполезны.
        """
        story = getattr(self, "story", None)
        limit = getattr(self, "_wrap_limit_px", 0)
        if story is None or limit <= 0:
            return
        if getattr(self, "_wrap_busy", False):
            # Перевешивание тега само меняет раскладку и дёргает прокрутку, а та
            # просит новый пересчёт. Без этого замка проход вызывал бы сам себя.
            return
        self._wrap_busy = True
        try:
            top = story.index("@0,0")
            index = top
            for _ in range(400):
                info = story.dlineinfo(index)
                if info is None:
                    break
                if info[1] >= limit:
                    break
                nxt = story.index(f"{index} + 1 display lines")
                if nxt == index:
                    break
                index = nxt
            # Обтекание ровно на видимой верхней полосе: ниже карты отступ не нужен.
            #
            # Со строк ВЫШЕ окна тег не снимается, и это не небрежность. Снятие правого
            # отступа меняет перенос, то есть высоту текста, лежащего выше видимой
            # области, — а прокрутка Tk отсчитывается от этой высоты. После такой правки
            # первая доля yview уезжала в минус (замерено −0.10), и следующее колесо
            # крутило от испорченного начала отсчёта: сцена «прокручивалась вверх» из
            # нулевого положения. Строки выше окна всё равно не видны, а лишний отступ
            # на них ничего не портит: вернувшись к верху, игрок увидит те же обтекающие
            # строки, что и раньше.
            story.tag_add(STORY_WRAP_TAG, top, index)
            story.tag_remove(STORY_WRAP_TAG, index, "end")
        except tk.TclError:
            pass
        finally:
            self._wrap_busy = False

    def _on_story_scroll(self, first, last):
        """Прокрутка сцены сдвигает строки под неподвижной картой.

        Полосы прокрутки у сцены нет намеренно (см. создание self.story), поэтому
        обработчик занят только пересчётом обтекания: двигать ползунок больше некому.
        Без пересчёта достаточно было прокрутить длинную сцену на пару строк, чтобы
        широкие строки уехали под карту.
        """
        if getattr(self, "_wrap_limit_px", 0) > 0 and not getattr(self, "_wrap_busy", False):
            self.root.after_idle(self._trim_story_wrap)

    def _on_scene_resize(self, event):
        """Смена размера области сцены меняет и клетку, и обтекание — перерисовка.

        Debounce через after_idle: Configure сыплется пачками при перетаскивании
        границ окна и саша между колонками, полная перерисовка на каждый пиксель
        не нужна.
        """
        box = (event.width, event.height)
        if box == getattr(self, "_map_last_box", (0, 0)):
            return
        self._map_last_box = box
        self.root.after_idle(self._redraw_map_after_resize)

    def _redraw_map_after_resize(self):
        state = getattr(self, "state", None)
        battle = (state or {}).get("battle")
        if isinstance(battle, dict) and battle.get("active") and self.battle_canvas:
            self.draw_battle_map(battle)

    def _on_canvas_click(self, event):
        """Клик по карте отправляет перемещение сразу — его видят ВСЕ игроки.

        Так решено пользователем: позиция нужна для координации отряда, поэтому она
        не может ждать отправки заявки. Переставлять маркер можно сколько угодно раз,
        пока заявка не отправлена: сервер считает бюджет от якоря начала раунда,
        а не от последней примерки, поэтому повторные клики не уносят через карту.

        Клетка проверяется по присланному списку достижимых — это подсказка, а не
        авторизация: сервер всё равно валидирует ход.
        """
        if self.battle_canvas is None or not self.state:
            return
        battle = self.state.get("battle") or {}
        if not battle.get("active"):
            return
        units = battle.get("units") or {}
        if self.name not in units:
            diag.warn(f"клик по карте: «{self.name}» нет среди юнитов "
                      f"{sorted(units)} — сервер не поставил игрока на поле")
            self.status.configure(text="Тебя нет на карте боя")
            return
        cell = getattr(self, "_battle_cell", 16)
        # Координаты берутся В СИСТЕМЕ КАРТЫ, а не окна: после прокрутки колесом
        # видимый верх — не верх поля, и клик обязан попадать в клетку под курсором.
        cv = self.battle_canvas
        gx, gy = int(cv.canvasx(event.x) // cell), int(cv.canvasy(event.y) // cell)
        if not (0 <= gx < battle.get("width", 20) and 0 <= gy < battle.get("height", 20)):
            return
        # Прицеливание заклинанием перехватывает клик ПЕРВЫМ: пока прицел включён, карта
        # означает «куда колдую», а не «куда иду» и не «кого бью». Иначе клик по врагу
        # с наведённым шаром ушёл бы обычной атакой.
        if isinstance(self.aiming, dict):
            self.finish_aim(gx, gy, units)
            return
        here = units[self.name].get("pos") or [0, 0]
        if [gx, gy] == [here[0], here[1]]:
            return
        # Клик по врагу — АТАКА, а не попытка встать в его клетку. Отдельной кнопки нет
        # намеренно: цель выбирается там, где игрок на неё смотрит, а занятая клетка всё
        # равно недостижима для хода, то есть этот клик раньше просто ничего не делал.
        # Право на удар (дальность, стена, осталось ли действие) проверяет СЕРВЕР —
        # клиент не знает правил и не должен угадывать отказ.
        for unit_name, unit in units.items():
            if unit.get("is_player"):
                continue
            pos = unit.get("pos") or []
            if len(pos) >= 2 and [pos[0], pos[1]] == [gx, gy]:
                diag.info(f"атака {self.name} -> {unit_name} [{gx},{gy}]")
                self.send(f"/attack {unit_name}")
                return
        reach = {(c[0], c[1]) for c in (self.state.get("reach") or [])}
        if (gx, gy) not in reach:
            # Пустой reach — частая причина «клик не работает»: либо заявка уже
            # отправлена, либо сервер не прислал список. Различаем в журнале.
            if not reach:
                diag.warn(f"клик [{gx},{gy}]: сервер не прислал ни одной достижимой "
                          f"клетки (ход закрыт заявкой или reach пуст)")
                self.status.configure(text="Ход уже сделан или карта не готова")
            else:
                diag.info(f"клик [{gx},{gy}] вне радиуса ({len(reach)} клеток доступно)")
                self.status.configure(text="Клетка вне радиуса хода")
            return
        diag.info(f"перемещение {self.name}: [{here[0]},{here[1]}] -> [{gx},{gy}]")
        self.send(f"/battle move {self.name} {gx} {gy}")

    def finish_aim(self, gx, gy, units):
        """Клик по карте с наведённым заклинанием, предметом или атакой: шлёт команду и снимает прицел.

        Законность (дальность, стена, осталось ли действие, кого накроет) проверяет
        СЕРВЕР — клиент правил не знает. Он лишь переводит клик в понятную команду:
        по существу — имя цели, по клетке — координаты.

        Команда берётся из записи прицела (поле command): заклинание уходит через /cast,
        метательный предмет через /use, удар через /attack или /punch. Один режим
        прицеливания на все случаи намеренно — для игрока это одно и то же движение,
        и вторая реализация подсветки разошлась бы с первой.

        Признак nameless (протокол 24) означает «названия в команде нет, весь аргумент —
        цель»: у удара оружие не выбирается словом, его определяет слот, и «/attack
        длинный меч Гоблин» сервер прочитал бы как имя врага «длинный меч Гоблин».
        """
        entry = self.aiming if isinstance(self.aiming, dict) else {}
        name = str(entry.get("name") or "")
        kind = str(entry.get("target") or "нет")
        command = str(entry.get("command") or "/cast")
        # Пустая часть с названием — для команд, которым нужна только цель.
        label = "" if entry.get("nameless") else f" {name}"
        if kind == "существо":
            for unit_name, unit in (units or {}).items():
                if unit.get("is_player"):
                    continue
                pos = unit.get("pos") or []
                if len(pos) >= 2 and [pos[0], pos[1]] == [gx, gy]:
                    diag.info(f"{command} {name} по {unit_name} [{gx},{gy}]")
                    self.send(f"{command}{label} {unit_name}")
                    self.cancel_aim()
                    return
            # Пустая клетка при наведении на существо — не команда, а промах мышью.
            # Прицел остаётся включённым: игрок явно хотел выбрать цель.
            self.status.configure(text=f"{name} наводится на существо — щёлкни по врагу")
            return
        diag.info(f"{command} {name} в клетку [{gx},{gy}]")
        self.send(f"{command}{label} {gx} {gy}")
        self.cancel_aim()

    def _on_canvas_motion(self, event):
        """Подсветка площади под курсором, пока включён прицел.

        Красным, как и договорено: «наведение Огненного шара показывает площадь красным».
        Геометрию клиент считает САМ и только для картинки — круг того же радиуса, что
        прислал сервер. Стены он при этом не учитывает: обрезание площади камнем — это
        правило, и решает его сервер при применении. Показывать «предполагаемый» круг
        честнее, чем угадывать правило и разойтись с настоящим взрывом.
        """
        if not isinstance(self.aiming, dict) or self.battle_canvas is None:
            return
        radius = int(self.aiming.get("radius") or 0)
        cv = self.battle_canvas
        cv.delete("aim_layer")
        if radius <= 0:
            return
        cell = getattr(self, "_battle_cell", 16)
        battle = (self.state or {}).get("battle") or {}
        width = battle.get("width", 20)
        height = battle.get("height", 20)
        cx, cy = int(cv.canvasx(event.x) // cell), int(cv.canvasy(event.y) // cell)
        if not (0 <= cx < width and 0 <= cy < height):
            return
        limit = radius * radius
        for y in range(cy - radius, cy + radius + 1):
            for x in range(cx - radius, cx + radius + 1):
                if not (0 <= x < width and 0 <= y < height):
                    continue
                if (x - cx) ** 2 + (y - cy) ** 2 > limit:
                    continue
                cv.create_rectangle(x * cell + 1, y * cell + 1,
                                    (x + 1) * cell - 1, (y + 1) * cell - 1,
                                    outline="#e0555f", width=1, fill="#4a1414",
                                    tags="aim_layer")
        # Ниже фигурок, но выше сетки: пятно не должно прятать тех, кого накроет.
        cv.tag_lower("aim_layer")
        cv.tag_lower("move_radius")
        cv.tag_lower("grid_layer")

    def open_settings(self):
        """Окно настроек партии. Пока здесь только сложность, окно заводится с запасом:
        следующие кандидаты — приватность сумки, темп пополнения торговцев.

        Сложность одна на партию и меняется любым игроком (тот же уровень доверия, что
        у /hp), поэтому окно открыто всегда, включая офлайн: команда просто не уйдёт,
        а статус честно скажет про отсутствие подключения.
        """
        if self.settings_window is not None:
            try:
                self.settings_window.lift()
                self.settings_window.focus_set()
                return
            except tk.TclError:
                # Окно уже разрушено Tk, ссылка осталась висеть — заводим новое.
                self.settings_window = None
        win = tk.Toplevel(self.root)
        win.title("Настройки")
        win.configure(bg="#171a21")
        win.transient(self.root)
        win.protocol("WM_DELETE_WINDOW", self.close_settings)
        tk.Label(win, text="Настройки партии", fg="#f4f1ea", bg="#171a21",
                 font=("Segoe UI", 12, "bold")).pack(anchor="w", padx=16, pady=(14, 2))
        # Сложность
        tk.Label(win, text="Сложность — порог успеха d20:", fg="#aeb6c5", bg="#171a21",
                 font=("Segoe UI", 9)).pack(anchor="w", padx=16, pady=(8, 2))
        self.diff_buttons = {}
        for label, threshold in (("Низкая", "7+"), ("Средняя", "10+"), ("Высокая", "14+")):
            key = label.lower()
            button = tk.Button(
                win, text=f"{label} — успех с {threshold}",
                command=lambda k=key: self.send(f"/difficulty {k}"),
                bg="#353d4d", fg="white", relief="flat", pady=4,
                font=("Segoe UI", 9), anchor="w", padx=12)
            button.pack(fill="x", padx=16, pady=2)
            self.diff_buttons[key] = button
        # Уровень рассуждений (thinking budget) — влияет на расход токенов
        tk.Label(win, text="Рассуждения модели (расход токенов):",
                 fg="#aeb6c5", bg="#171a21",
                 font=("Segoe UI", 9)).pack(anchor="w", padx=16, pady=(12, 2))
        tk.Label(win, text="Больше рассуждений = точнее тактика, но дороже.",
                 fg="#6b7280", bg="#171a21",
                 font=("Segoe UI", 8)).pack(anchor="w", padx=16)
        self.think_buttons = {}
        # Подписи — по замеру расхода, а не по числу в кнопке: бюджет это потолок, и модель
        # тратит заметно меньше. При 512 ушло 123 токена мыслей, при 1024 — 937, при 2048 —
        # около 1200. Прежние подписи «Средне (~512)» обещали расход, которого нет.
        # Ноль здесь не «выключить», а «решай по сцене»: сервер сам ставит 1024 в бою
        # и 512 вне боя — размышления теперь идут всегда, просто разной глубины.
        think_options = (("По сцене (бой глубже)", 0),
                         ("Мало (~120 мыслей)", 512),
                         ("Средне (~900 мыслей)", 1024),
                         ("Много (~1200 мыслей)", 2048))
        for label, budget in think_options:
            key = str(budget)
            button = tk.Button(
                win, text=label,
                command=lambda b=budget: self.send(f"/think {b}"),
                bg="#353d4d", fg="white", relief="flat", pady=4,
                font=("Segoe UI", 9), anchor="w", padx=12)
            button.pack(fill="x", padx=16, pady=2)
            self.think_buttons[key] = button
        self.refresh_diff_buttons()
        # Высота по содержимому
        win.update_idletasks()
        win.geometry(f"340x{max(200, min(win.winfo_reqheight(), win.winfo_screenheight() - 120))}")
        self.settings_window = win

    def close_settings(self):
        if self.settings_window is not None:
            try:
                self.settings_window.destroy()
            except tk.TclError:
                pass
            self.settings_window = None
        # Мёртвые кнопки нельзя оставлять в ссылках: refresh_diff_buttons попытается
        # их настроить и упадёт с TclError при каждом обновлении состояния.
        self.diff_buttons = {}
        self.think_buttons = {}

    def refresh_diff_buttons(self):
        """Подсветка активной сложности и уровня рассуждений по присланным данным.

        Кнопки живут в окне настроек, которое может быть закрыто — тогда ссылки на них
        мертвы, и configure бросает TclError. Проверяем существование перед настройкой.
        """
        diff = str((self.state or {}).get("difficulty") or "").lower().replace("ё", "е")
        thinking = str((self.state or {}).get("thinking_budget") or "0")
        for buttons, active_key in ((self.diff_buttons, diff),
                                    (self.think_buttons, thinking)):
            for key, button in (buttons or {}).items():
                try:
                    active = key == active_key
                    button.configure(bg="#4d7cfe" if active else "#353d4d")
                except tk.TclError:
                    pass

    def open_character(self):
        """Открывает окно персонажа. Окно одно: повторный клик выводит существующее вперёд.

        Доступно всегда, а не только при первом входе: описание и характер игрок дописывает
        по ходу игры. Офлайн окно тоже откроется, а «Сохранить» честно скажет про отсутствие
        подключения — так интерфейс один и тот же в обоих состояниях.
        """
        if self.char_window is not None:
            try:
                self.char_window.top.lift()
                self.char_window.top.focus_set()
                return
            except tk.TclError:
                # Окно уже разрушено Tk, ссылка осталась висеть — заводим новую.
                self.char_window = None
        self.char_window = CharacterWindow(self)

    def refresh_character(self):
        if self.char_window is not None:
            try:
                self.char_window.refresh()
            except tk.TclError:
                self.char_window = None

    def apply_limits(self, message):
        """Числа из сообщения limits перезаписывают копию дефолтов.

        Мусорные поля пропускаются по одному: битое значение предела не должно
        обнулять остальные числа, без которых окно резало бы ввод зря.
        """
        numbers = {}
        limits = message.get("limits")
        if isinstance(limits, dict):
            numbers.update(limits)
        for key in ("name_limit", "stat_min", "stat_max", "stat_sets",
                    "main_max", "proficiency"):
            numbers[key] = message.get(key)
        for key, value in numbers.items():
            if isinstance(value, int) and not isinstance(value, bool) and value > 0:
                self.limits[key] = value
        server_proto = message.get("proto")
        if isinstance(server_proto, int) and server_proto != CLIENT_PROTO:
            newer = server_proto > CLIENT_PROTO
            self.add_log(
                f"[внимание] Версия {'сервера' if newer else 'клиента'} новее твоей "
                f"({server_proto} против {CLIENT_PROTO}): часть интерфейса может "
                f"отображаться неправильно. Обнови "
                f"{'DND-client.exe' if newer else 'DND-server.exe'} у обеих сторон.")
            # И в журнал (этап 33). Комментарий у CLIENT_PROTO обещал это с самого
            # появления версии, но запись шла только в окно журнала игрока: в
            # присланном файле разъехавшиеся сборки не опознавались никак, хотя это
            # и есть причина «у друга всё видно, а у меня пусто».
            diag.warn(f"протокол разъехался: сервер {server_proto}, клиент {CLIENT_PROTO}")
            diag.count("расхождений протокола")

    def send_json(self, message):
        self.sock.sendall((json.dumps(message, ensure_ascii=False) + "\n").encode())

    def send(self, command):
        if not self.sock:
            self.status.configure(text="Нет подключения к серверу")
            diag.warn(f"команда «{command}» не отправлена: нет подключения")
            return
        try:
            # Каждая отправка — в журнал. Со стороны сервера видно только то, что
            # ДОШЛО; когда игрок говорит «я нажал, а ничего не произошло», сверять
            # приходится два файла, и у клиента должна быть своя половина записи.
            diag.info(f"→ серверу: {command[:300]}")
            self.send_json({"command": command})
        except OSError:
            diag.exception(f"отправке команды «{command}»")
            self.disconnect("Соединение потеряно")

    def open_choice(self):
        prompt = self.state.get("choice_prompt") if isinstance(self.state, dict) else None
        if not isinstance(prompt, dict) or not prompt:
            return
        if self.choice_window is not None:
            try:
                self.choice_window.top.lift()
                self.choice_window.top.focus_set()
                return
            except tk.TclError:
                self.choice_window = None
        self.choice_window = ChoiceWindow(self, prompt)

    def refresh_choice(self):
        prompt = self.state.get("choice_prompt") if isinstance(self.state, dict) else None
        prompt = prompt if isinstance(prompt, dict) else {}
        current = self.choice_window.prompt if self.choice_window is not None else {}
        if not prompt:
            if self.choice_window is not None:
                self.choice_window.close()
            return
        if self.choice_window is not None and current != prompt:
            self.choice_window.close()
        if self.choice_window is None:
            self.open_choice()

    def send_action(self):
        text = self.action.get().strip()
        if text:
            self.send(text)
            self.action.delete(0, "end")

    def receive_loop(self, sock, reader):
        """Живёт в отдельном потоке и только кладёт сообщения в очередь."""
        try:
            greeting = reader.readline()
            if not greeting:
                raise ConnectionError("сервер закрыл соединение")
            self.inbox.put(("__hello__", json.loads(greeting)))
            sock.sendall((json.dumps({"name": self.name}, ensure_ascii=False) + "\n").encode())
            while True:
                line = reader.readline()
                if not line:
                    raise ConnectionError("сервер закрыл соединение")
                self.inbox.put(("message", json.loads(line)))
        except (OSError, ConnectionError, ValueError) as error:
            self.inbox.put(("__lost__", str(error) or type(error).__name__))

    def set_waiting(self, active):
        """Включает и выключает надпись «рассказчик пишет». Идемпотентна.

        Правка по живой партии (этап 34), жалоба дословно: «не хватает информации о том
        что идет загрузка». Раунд занимал от 3 до 22 секунд, и всё это время экран не
        менялся ничем — игрок не знал, ушла ли заявка и ждать ли ему.

        Секунды показываются намеренно: неподвижная надпись «ждите» через двадцать секунд
        сама выглядит зависанием, а растущее число говорит, что сервер жив. Кнопку заявки
        при этом НЕ блокируем: заявку во время генерации подать можно, она уйдёт в
        следующий раунд, и сервер об этом честно пишет.
        """
        if active:
            if self.waiting_since is None:
                self.waiting_since = time.monotonic()
                self.tick_waiting()
            return
        self.waiting_since = None
        self.status.configure(text=self.status_base)
        if self.badge_base:
            self.round_label.configure(text=self.badge_base)

    def tick_waiting(self):
        """Обновляет счётчик ожидания раз в полсекунды, пока раунд не кончится."""
        if self.waiting_since is None:
            return
        spent = int(time.monotonic() - self.waiting_since)
        self.status.configure(text=f"Рассказчик описывает раунд… {spent} с")
        if self.badge_base:
            self.round_label.configure(text=f"{self.badge_base} · пишет…")
        self.root.after(500, self.tick_waiting)

    def pump(self):
        """Разбирает очередь в главном потоке Tk."""
        try:
            while True:
                kind, payload = self.inbox.get_nowait()
                if kind == "__hello__":
                    self.connect_button.configure(text="Подключено")
                    self.status_base = (f"Подключено к {self.host.get()}:{self.port.get()} "
                                        f"как {self.name}")
                    self.status.configure(text=self.status_base)
                    diag.info(f"рукопожатие принято от {self.host.get()}:{self.port.get()}, "
                              f"имя {self.name}, протокол клиента {CLIENT_PROTO}")
                    self.remember()
                    # Рукопожатие принято — прячем поля входа: адрес рабочий, место
                    # под правой панелью и вкладками важнее. Вернутся при разрыве.
                    self.show_conn_fields(False)
                    self.add_log(str(payload.get("message", "")) if isinstance(payload, dict) else "")
                elif kind == "__lost__":
                    # WARN, а не info: обрыв — это конец партии для игрока, и в
                    # присланном журнале он должен находиться поиском по уровню.
                    diag.warn(f"соединение потеряно: {payload}")
                    diag.count("обрывов связи")
                    self.disconnect(f"Соединение с сервером потеряно: {payload}")
                else:
                    try:
                        diag.debug("← сервер: "
                                   + str(payload.get("type") if isinstance(payload, dict) else "?"))
                        self.handle(payload)
                    except Exception as error:
                        # Ошибка отрисовки одного сообщения не должна ни молча ломать
                        # панель до следующего сообщения, ни убивать цикл after().
                        # Живой сейв/сессия: «панель пустая, журнал не обновляется»
                        # лечится видимым следом здесь и сейчас.
                        #
                        # print сюда не годится: клиент собран с --windowed и консоли
                        # у него нет, поэтому трассировка уходила в никуда. Именно так
                        # NameError в анимации карты прожил незамеченным.
                        kind_of = payload.get("type") if isinstance(payload, dict) else "?"
                        diag.exception(f"обработке сообщения type={kind_of}")
                        self.add_log(f"[ошибка интерфейса] {type(error).__name__}: {error}")
        except queue.Empty:
            pass
        finally:
            self.root.after(50, self.pump)

    def set_story(self, public, private=""):
        self.story.configure(state="normal")
        self.story.delete("1.0", "end")
        self.story.insert("end", public)
        if private:
            self.story.insert("end", f"\n{PRIVATE_HEADER}\n", "private_header")
            self.story.insert("end", private, "private")
        self.story.configure(state="disabled")
        # Текст заменён целиком, вместе с ним стёрся и тег обтекания — вешаем заново
        # по текущему размеру карты. Без этого новая сцена заезжала бы под поле боя.
        if self.map_wrap.winfo_manager() == "place":
            self.reflow_story(self.map_wrap.winfo_reqwidth(),
                              self.map_wrap.winfo_reqheight())
        self.mirror_private(private)

    def mirror_private(self, private):
        """Личный текст дублируется в журнал.

        set_story стирает сцену целиком, поэтому при следующем раунде свой блок иначе
        терялся бы безвозвратно. Журнал append-only и это переживает.
        Сравнение с предыдущим нужно потому, что за сценой сразу приходит состояние
        с тем же текстом — без него каждая запись двоилась бы.
        """
        if private and private != self.mirrored_private:
            self.mirrored_private = private
            self.add_log(f"[{PRIVATE_HEADER}] {private}")

    def render_knowledge(self, knowledge):
        """Журнал игрока: что он узнал и в каком раунде.

        Личное красится золотом, общее приглушённым — как и раньше. Номер раунда стоит
        впереди: журнал наполняется личными блоками сцены каждый раунд, и без времени
        десяток записей читается как свалка.
        """
        self.knowledge.configure(state="normal")
        self.knowledge.delete("1.0", "end")
        shown = 0
        for entry in knowledge if isinstance(knowledge, list) else []:
            if not isinstance(entry, dict):
                continue
            text = str(entry.get("text") or "").strip()
            if not text:
                continue
            shown += 1
            number = entry.get("round")
            head = f"[{number}] " if isinstance(number, int) and number > 0 else ""
            self.knowledge.insert("end", f"• {head}{text}\n",
                                  "secret" if entry.get("secret") else "common")
        if not shown:
            self.knowledge.insert("end", "пока ничего не записано", "nothing")
        self.knowledge.configure(state="disabled")
        # Непрочитанное в «Моём журнале»: журнал перерисовывается целиком каждый
        # state, поэтому новизну считаем как прирост числа записей над виденным.
        # Если подвкладка сейчас открыта — всё считается прочитанным сразу.
        if hasattr(self, "journal_unread"):
            if getattr(self, "journal_tab", "личный") == "личный":
                self.knowledge_seen = shown
                self.journal_unread["личный"] = 0
            else:
                self.journal_unread["личный"] = max(0, shown - self.knowledge_seen)
            self.refresh_journal_buttons()

    def show_journal(self, key):
        """Переключает подвкладку журнала: «Мой журнал» ↔ «Журнал игры».

        Активный поток показан (pack), неактивный спрятан (pack_forget). На кнопке
        неактивной подвкладки печатается счётчик непрочитанного в скобках, чтобы
        игрок видел: в закрытой вкладке что-то появилось. Открытие подвкладки
        обнуляет её счётчик — игрок «прочитал» накопленное.
        """
        if key not in getattr(self, "journal_buttons", {}):
            return
        self.journal_tab = key
        self.journal_unread[key] = 0
        widgets = {"личный": self.knowledge, "игра": self.log}
        for name, widget in widgets.items():
            if name == key:
                widget.pack(fill="x")
            else:
                widget.pack_forget()
        self.refresh_journal_buttons()

    def refresh_journal_buttons(self):
        """Подпись и цвет кнопок подвкладок журнала.

        Активная — синяя без счётчика; неактивная — тёмная, и если в ней есть
        непрочитанное, к названию добавляется «(N)».
        """
        for name, button in getattr(self, "journal_buttons", {}).items():
            title = self.journal_titles[name]
            unread = self.journal_unread.get(name, 0)
            if name != self.journal_tab and unread > 0:
                title = f"{title} ({unread})"
            try:
                button.configure(
                    text=title,
                    bg="#4d7cfe" if name == self.journal_tab else "#353d4d")
            except tk.TclError:
                pass

    def show_tab(self, key):
        """Переключает видимую вкладку правой панели.

        Все кадры созданы заранее; здесь только прячем текущий и показываем
        выбранный (pack_forget/pack), содержимое не пересоздаётся. Активная кнопка
        подсвечивается синим, как активная сложность в настройках.
        """
        if key not in self.tabs:
            return
        for name, frame in self.tabs.items():
            frame.pack_forget()
        self.tabs[key].pack(fill="both", expand=True)
        self.active_tab = key
        # Открыли «Скиллы» — маркер нового гаснет, показанное считается прочитанным.
        if key == "скиллы":
            self.skills_new = False
            spellbook = self.state.get("spellbook") if isinstance(self.state, dict) else None
            self.skills_seen = len(spellbook) if isinstance(spellbook, list) else 0
        self.refresh_tab_titles()

    def refresh_tab_titles(self):
        """Подписи и цвет кнопок вкладок. К «Скиллы» добавляет «•» при новом скилле."""
        for name, button in getattr(self, "tab_buttons", {}).items():
            title = self.tab_titles.get(name, name)
            if name == "скиллы" and getattr(self, "skills_new", False):
                title = f"{title} •"
            try:
                button.configure(
                    text=title,
                    bg="#4d7cfe" if name == self.active_tab else "#353d4d")
            except tk.TclError:
                pass

    def render_map(self, world=None):
        """Рисует вкладку «Карта»: гексы знакомых мест, отряд в центре.

        Данные приходят готовыми от сервера (view["map"]): клетки, описания, вид, время
        пути. Клиент правил игры не знает — он и здесь только рисует, как с полем боя.

        БЕЗ ПРОКРУТКИ, отряд в центре: решение пользователя. Размер клетки поэтому
        подбирается под размах карты и размер холста, а не наоборот, — карта растёт,
        клетки мельчают. Радиус берётся по самому дальнему месту ОТ ОТРЯДА, потому что
        центр карты — он, и симметричное окно вокруг него обязано вместить всех.

        Когда появятся картинки, они лягут в тот же гекс: место под них уже есть, а
        порог, ниже которого рисовать картинку бессмысленно, назван в MEASUREMENTS
        (раздел 6) — 40 px по ширине клетки.
        """
        if world is not None:
            self.map_data = world if isinstance(world, dict) else {"places": [], "place": ""}
        spots = [item for item in (self.map_data.get("places") or [])
                 if isinstance(item, dict) and isinstance(item.get("cell"), list)]
        canvas = self.map_canvas
        canvas.delete("all")
        self.map_cells = {}
        here = self.map_data.get("place") or ""
        self.map_here.configure(text=f"Отряд здесь: {here}" if here else "")
        width = max(canvas.winfo_width(), 40)
        height = max(canvas.winfo_height(), 40)
        if not spots:
            canvas.create_text(width // 2, height // 2, width=width - 20,
                               text="Карта пуста. Она чертится сама, пока отряд ходит: "
                                    "каждое новое место встаёт на клетку по времени пути.",
                               fill="#6b7280", font=("Segoe UI", 8, "italic"),
                               justify="center")
            return
        center = next((item["cell"] for item in spots if item.get("here")),
                      spots[0]["cell"])
        radius = 0
        for item in spots:
            radius = max(radius, _hex_distance(item["cell"], center))
        across = 2 * radius + 1
        # Наибольшая клетка, при которой поле радиуса radius влезает по обеим осям.
        # Сетка ПЛОСКОВЕРХАЯ (см. state.MAP_SIDES): ширина поля = R*(3*radius+2),
        # высота = sqrt(3)*R*across.
        size = min((width - 6) / (3 * radius + 2),
                   (height - 6) / (math.sqrt(3) * across))
        size = max(6.0, min(size, 54.0))
        origin_x, origin_y = width / 2, height / 2
        for item in spots:
            x, y = self._hex_center(item["cell"], center, size, origin_x, origin_y)
            self._draw_hex(x, y, size, item)
        # Дороги поверх гексов выглядели бы трещиной, поэтому линии уводятся под них
        # (tag_lower). Считать их раньше гексов незачем: раскладка попаданий собирается
        # в _draw_hex, и порядок обхода на неё не влияет.
        for item in spots:
            x, y = self._hex_center(item["cell"], center, size, origin_x, origin_y)
            for name in (item.get("roads") or {}):
                other = next((o for o in spots if o.get("name") == name), None)
                if other is None or other["name"] <= item["name"]:
                    continue
                ox, oy = self._hex_center(other["cell"], center, size, origin_x, origin_y)
                canvas.create_line(x, y, ox, oy, fill="#2a3040", width=2, tags="road")
        canvas.tag_lower("road")

    @staticmethod
    def _hex_center(cell, center, size, origin_x, origin_y):
        """Экранный центр клетки. Плосковерхая сетка: x от q, y от r и половины q."""
        q = int(cell[0]) - int(center[0])
        r = int(cell[1]) - int(center[1])
        return (origin_x + 1.5 * size * q,
                origin_y + math.sqrt(3) * size * (r + q / 2))

    def _draw_hex(self, x, y, size, item):
        """Один гекс: подложка по виду места, рамка, короткая подпись.

        Ключ раскладки попаданий — центр и размер: попадание считается по расстоянию до
        центра, а не по многоугольнику. Разница видна только в углах гекса, и цена ошибки
        там — подсказка о соседнем месте, тогда как честная проверка вхождения в
        шестиугольник стоила бы двадцати строк геометрии в клиенте.
        """
        points = []
        for corner in range(6):
            # Плосковерхий гекс: первый угол смотрит вправо (угол 0), а не вверх.
            angle = math.radians(60 * corner)
            points.extend((x + size * math.cos(angle), y + size * math.sin(angle)))
        fill = MAP_KIND_COLORS.get(item.get("kind"), MAP_KIND_COLORS[""])
        outline = "#d5a85b" if item.get("here") else "#3a4354"
        self.map_canvas.create_polygon(points, fill=fill, outline=outline,
                                       width=3 if item.get("here") else 1)
        if size >= 18:
            # Подпись — первое слово названия: в клетку не влезает больше, а полное имя
            # покажет подсказка. Ниже 18 px не печатаем вовсе: буквы слились бы в кашу.
            label = (item.get("name") or "").split(",")[0].split()[:1]
            if label:
                self.map_canvas.create_text(x, y, text=label[0][:9], fill="#f4f1ea",
                                            font=("Segoe UI", max(6, int(size / 4))))
        self.map_cells[(item["cell"][0], item["cell"][1])] = (x, y, size, item)

    def _world_at(self, x, y):
        """Место под курсором или None. Ближайший центр в пределах своего радиуса."""
        best, best_gap = None, None
        for (x0, y0, size, item) in self.map_cells.values():
            gap = math.hypot(x - x0, y - y0)
            if gap <= size * 0.9 and (best_gap is None or gap < best_gap):
                best, best_gap = item, gap
        return best

    def _on_world_motion(self, event):
        """Подсказка о месте под курсором: название, описание, визит, дороги."""
        item = self._world_at(event.x, event.y)
        if item is None:
            self._hide_world_tip()
            return
        key = (item["cell"][0], item["cell"][1])
        if key == self.map_tip_key:
            return
        self._hide_world_tip()
        lines = [item.get("name") or "место без названия"]
        if item.get("desc"):
            lines.append(item["desc"])
        if item.get("kind"):
            lines.append(f"вид: {item['kind']}")
        if item.get("last"):
            lines.append(f"последний раз здесь были в раунде {item['last']}")
        roads = ", ".join(f"{name} — {steps} р." for name, steps
                          in (item.get("roads") or {}).items() if name)
        if roads:
            lines.append(f"пути: {roads}")
        self.map_tip_key = key
        self.map_tip = tk.Toplevel(self.map_canvas)
        self.map_tip.wm_overrideredirect(True)
        tk.Label(self.map_tip, text="\n".join(lines), justify="left", bg="#11141a",
                 fg="#f4f1ea", relief="solid", borderwidth=1, wraplength=260,
                 padx=8, pady=5, font=("Segoe UI", 9)).pack()
        self.map_tip.update_idletasks()
        # Подсказка ставится ниже курсора, но не за краем экрана — та же логика, что
        # у класса Tooltip. Своя реализация нужна потому, что Tooltip привязан к ВИДЖЕТУ,
        # а здесь подсказка меняется от клетки под курсором внутри одного холста.
        tip_w = self.map_tip.winfo_reqwidth()
        tip_h = self.map_tip.winfo_reqheight()
        px = self.map_canvas.winfo_rootx() + event.x + 14
        py = self.map_canvas.winfo_rooty() + event.y + 16
        screen_w = self.map_canvas.winfo_screenwidth()
        screen_h = self.map_canvas.winfo_screenheight()
        if py + tip_h > screen_h:
            py = self.map_canvas.winfo_rooty() + event.y - tip_h - 8
        self.map_tip.wm_geometry(f"+{max(0, min(px, screen_w - tip_w))}+{max(0, py)}")

    def _hide_world_tip(self):
        if self.map_tip is not None:
            try:
                self.map_tip.destroy()
            except tk.TclError:
                pass
        self.map_tip = None
        self.map_tip_key = None

    def _on_world_click(self, event):
        """Клик КЛАДЁТ заявку в поле ввода, но не отправляет её.

        По знакомому месту — «идём к «Эль, рынок»». По пустой клетке — «идём на
        северо-восток»: игрок вправе пойти в сторону, где ещё ничего нет, и это прямое
        требование пользователя («при желании игрок смог бы пойти в ту сторону по карте
        в которую хочет»).

        Не команда и не телепорт — обычная заявка словами, как всё остальное в игре
        («желательно чтобы всё работало без команд»). Отправку игрок делает сам: он должен
        видеть, что именно уйдёт рассказчику, и вправе дописать «осторожно, вдоль ручья».
        Дойдёт ли отряд — решает рассказчик: по дороге может случиться засада.
        """
        item = self._world_at(event.x, event.y)
        if item is not None and item.get("here"):
            return
        if item is not None:
            text = f"идём к «{item.get('name')}»"
        else:
            side = self._side_at(event.x, event.y)
            if not side:
                return
            text = f"идём на {side}"
        self.action.delete(0, "end")
        self.action.insert(0, text)
        self.action.focus_set()

    def _side_at(self, x, y):
        """Сторона гекса, в которую щёлкнули от клетки отряда. Пустая строка — некуда.

        Считается по ЭКРАННОМУ направлению от центра карты, а не по клеткам: у пустой
        клетки записи нет, а угол от центра известен всегда. Шаг стороны переводится в
        экранные координаты тем же преобразованием, каким рисуются гексы, — иначе «вверх
        и вправо» на экране назвалось бы не той стороной.
        """
        here = next((entry for entry in self.map_cells.values() if entry[3].get("here")),
                    None)
        if here is None:
            return ""
        x0, y0, size, _item = here
        dx, dy = x - x0, y - y0
        if math.hypot(dx, dy) < size * 0.9:
            return ""
        best, best_dot = "", None
        for name, dq, dr in MAP_SIDE_STEPS:
            sx = 1.5 * size * dq
            sy = math.sqrt(3) * size * (dr + dq / 2)
            length = math.hypot(sx, sy) or 1.0
            dot = (dx * sx + dy * sy) / length
            if best_dot is None or dot > best_dot:
                best, best_dot = name, dot
        return best

    def render_inventory(self):
        """Рисует вкладку «Инвентарь»: предметы квадратами 32×32, клик — меню.

        Сумка приходит готовым полем state['inventory'] от сервера (протокол 20):
        каталог предметов, их описания, дальность броска и правила применения знает
        только он, клиент dnd не импортирует. И приходит ТОЛЬКО своя — в этом состоит
        приватность сумки, а не в том, что клиент вежливо не показывает чужую.

        По клику открывается меню (запрос пользователя: «по нажатию вылезает меню и там
        появляется пара вариантов»): использовать, передать другому игроку и выбросить.
        Метательный предмет вместо применения включает прицел — тот же режим, что у
        Огненного шара, потому что для игрока это одно и то же движение.
        """
        body = getattr(self, "inventory_body", None)
        if body is None:
            return
        for widget in body.winfo_children():
            widget.destroy()
        items = self.state.get("inventory") if isinstance(self.state, dict) else None
        items = [entry for entry in (items if isinstance(items, list) else [])
                 if isinstance(entry, dict) and str(entry.get("name") or "").strip()]
        label = getattr(self, "inventory_label", None)
        if label is not None:
            try:
                label.configure(text=f"Занято слотов: {len(items)} из {INVENTORY_SLOTS}"
                                if items else "Сумка пуста")
            except tk.TclError:
                pass
        if not items:
            tk.Label(body, text="Сумка пуста. Предметы выдаёт хост, а находки "
                                "приносит игра.",
                     fg="#6b7280", bg="#20252f", justify="left", anchor="w",
                     wraplength=200, font=("Segoe UI", 9, "italic")).pack(fill="x")
            return
        grid = tk.Frame(body, bg="#20252f")
        grid.pack(fill="x", pady=(4, 0))
        per_row = 5
        for index, entry in enumerate(items):
            name = str(entry.get("name") or "")
            uses = entry.get("uses")
            # Надетое обведено другим цветом (протокол 22): меч в руке и меч в мешке
            # дают разный урон, и различать их по тултипу было бы жестоко. Рамка, а не
            # значок: значок пришлось бы вписать в квадрат 32×32 поверх буквы.
            worn = bool(entry.get("equipped"))
            cell = tk.Frame(grid, width=32, height=32, bg="#2d3440",
                            highlightthickness=2 if worn else 1,
                            highlightbackground="#7bd88f" if worn else "#4d7cfe")
            cell.grid(row=index // per_row, column=index % per_row, padx=3, pady=3)
            cell.pack_propagate(False)
            # Инициал названия как временная «текстура» 32×32 до картинок — тем же
            # приёмом, что у заклинаний: витрины должны выглядеть одинаково.
            face = tk.Label(cell, text=name[:1].upper(), fg="#f4f1ea", bg="#2d3440",
                            font=("Segoe UI", 12, "bold"))
            face.pack(expand=True, fill="both")
            face.bind("<Button-1>",
                      lambda event, item=entry: self.open_item_menu(event, item))
            counted = item_uses_text(uses)
            charges = ("не расходуется" if uses is None else f"осталось {uses}")
            line = "\u2500" * 22
            action = ITEM_ACTIONS.get(str(entry.get("kind") or "tool"), "Использовать")
            aim = ""
            if entry.get("throwable"):
                aim = f"\nБросок: цель на карте, дальность {entry.get('range') or 0}"
            # Боевые подписи приезжают ГОТОВЫМИ строками: правила доспеха и хвата знает
            # сервер, и пересказывать их здесь значило бы держать половину правил в двух
            # местах (инвариант 2 — клиент не импортирует dnd).
            about = str(entry.get("damage_text") or entry.get("ac_text") or "")
            gear = f"\n{about}" if about else ""
            if entry.get("slot"):
                gear += f"\nСлот: {entry['slot']}" + (" (надето)" if worn else "")
            # Порча и мерка (протокол 23) — обе строки от сервера, обе объясняют ЦЕНУ
            # и ОТКАЗ. «[повреждено]» стоит в первой строке тултипа рядом с названием,
            # потому что это свойство самого предмета, а не деталь снаряжения: игрок
            # выбирает, что продать, по этой пометке.
            spoiled = " [повреждено]" if entry.get("damaged") else ""
            if spoiled:
                gear += "\nСнято с тела: выкуп вчетверо ниже книжной цены"
            if entry.get("size_text"):
                gear += f"\nНе по мерке: {entry['size_text']}"
            Tooltip(face, f"{name}{spoiled} {counted}".strip() + f"\n{line}\n"
                          f"Заряды: {charges}{gear}\n{line}\n"
                          f"{entry.get('description') or 'описания нет'}{aim}\n{line}\n"
                          f"Клик — меню ({action.lower()}, передать, выбросить)")

    def open_item_menu(self, event, entry):
        """Меню предмета по клику: использовать, передать, выбросить.

        Правила по-прежнему на сервере: меню только отправляет команды. Пункт «Передать»
        гаснет, когда передача в этом раунде уже была (сервер присылает признак passed) —
        в 5e бесплатное взаимодействие с предметом одно за ход, и лучше показать это
        серым пунктом, чем отказом после клика.
        """
        name = str(entry.get("name") or "").strip()
        if not name:
            return
        menu = tk.Menu(self.root, tearoff=0, bg="#20252f", fg="#f4f1ea",
                       activebackground="#4d7cfe", activeforeground="white",
                       font=("Segoe UI", 9))
        action = ITEM_ACTIONS.get(str(entry.get("kind") or "tool"), "Использовать")
        slot = str(entry.get("slot") or "")
        if slot:
            # Снаряжение (протокол 22): первым пунктом стоит «Надеть» или «Снять», потому
            # что это главное, что с ним делают. Пункт ОДИН, а не два серых: надетое
            # снимают, ненадетое надевают, и второе состояние показывать нечем.
            if entry.get("equipped"):
                menu.add_command(label=f"Снять ({slot})",
                                 command=lambda: self.send(f"/unequip {name}"))
            else:
                menu.add_command(label=f"{action} ({slot})",
                                 command=lambda: self.send(f"/equip {name}"))
        elif entry.get("throwable"):
            # Метательное наводится: тот же прицел, что у заклинаний, но команда /use.
            menu.add_command(label=f"{action} (выбрать цель)",
                             command=lambda: self.begin_aim(dict(entry), command="/use"))
        elif str(entry.get("kind") or "") in ITEM_INERT_KINDS:
            # Боеприпас тратит выстрел, ценность не применяется вовсе. Пункт серый,
            # а не отсутствует, — иначе меню стрел выглядело бы усечённым по ошибке.
            menu.add_command(label=action, state="disabled")
        else:
            menu.add_command(label=action, command=lambda: self.send(f"/use {name}"))
        passed = str(self.state.get("passed") or "") if isinstance(self.state, dict) else ""
        others = [pname for pname in (self.state.get("players") or {})
                  if pname != self.name] if isinstance(self.state, dict) else []
        share = tk.Menu(menu, tearoff=0, bg="#20252f", fg="#f4f1ea",
                        activebackground="#4d7cfe", activeforeground="white",
                        font=("Segoe UI", 9))
        for other in others:
            share.add_command(label=other,
                              command=lambda who=other: self.send(f"/pass {who} {name}"))
        if not others:
            share.add_command(label="некому — ты один", state="disabled")
        menu.add_cascade(label="Передать" + (f" (уже передал «{passed}»)" if passed else ""),
                         menu=share, state="disabled" if passed else "normal")
        # «Продать» появляется ТОЛЬКО когда торговец рядом (решение пользователя:
        # «взаимодействие между торговцем и персонажем будет через инвентарь… появляется
        # дополнительная кнопка продать»). Цена приезжает от сервера списком shop["sell"]:
        # выкуп считается от книжной цены, и клиент её не знает.
        #
        # Пункта нет вовсе, а не серым: серый пункт «Продать» в подземелье выглядел бы
        # как поломка, тогда как «Передать» серым осмысленно — передача возможна всегда,
        # просто уже потрачена в этом раунде.
        shop = self.state.get("shop") if isinstance(self.state, dict) else None
        offers = (shop or {}).get("sell") if isinstance(shop, dict) else None
        offer = next((entry for entry in (offers if isinstance(offers, list) else [])
                      if isinstance(entry, dict) and entry.get("name") == name), None)
        if isinstance(shop, dict) and shop.get("trader"):
            if offer is not None:
                # Порча названа в самом пункте: игрок видит причину низкой цены до клика,
                # а не после сделки. Признак берёт из предложения сервера, а не считает
                # сам — выкуп знает только он.
                spoiled = " (повреждено)" if offer.get("damaged") else ""
                menu.add_command(
                    label=f"Продать {shop['trader']} за {offer.get('price_text')}{spoiled}",
                    command=lambda: self.send(f"/sell {name}"))
            else:
                # Вещь без книжной цены выкупать некому, и это свойство вещи, а не
                # ситуации: показываем причину, а не прячем пункт.
                menu.add_command(label="Продать нельзя: нет цены", state="disabled")
        menu.add_separator()
        menu.add_command(label="Выбросить", command=lambda: self.send(f"/drop {name}"))
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def render_skills(self):
        """Рисует вкладку «Скиллы»: сначала атаки, затем заклинания квадратами 32×32.

        Список заклинаний приходит готовым полем state['spellbook'] от сервера,
        список атак — полем state['attacks']; с протокола 26 рядом также приходят
        обязательный choice_prompt и доступные class_actions. Каталог,
        стоимости, уровни открытия, формулы урона, бонусы попадания и досягаемость знает
        только он, клиент dnd не импортирует. В обоих списках уже отобрано то, что игроку
        доступно, — клиенту остаётся разложить и покрасить.

        Атаки СВЕРХУ намеренно: удар доступен всегда и всем, а заклинания — только магам
        и только с манной. Раздел, который у половины персонажей пуст, не должен стоять
        первым. Действие при этом общее: и удар, и заклинание тратят одно действие
        раунда, поэтому оба раздела живут в одной витрине, а не на разных вкладках.

        Недоступные по манне заклинания рисуются серыми и расцвечиваются, когда манны
        хватает, поэтому метод зовётся при каждом обновлении состояния.
        """
        body = getattr(self, "skills_body", None)
        if body is None:
            return
        for widget in body.winfo_children():
            widget.destroy()
        me = {}
        players = self.state.get("players") if isinstance(self.state, dict) else None
        if isinstance(players, dict) and isinstance(players.get(self.name), dict):
            me = players[self.name]
        try:
            mana = int(me.get("mana") or 0)
        except (TypeError, ValueError):
            mana = 0
        self.render_resources(me)
        choice = self.state.get("choice_prompt") if isinstance(self.state, dict) else None
        if isinstance(choice, dict) and choice:
            tk.Button(body, text="Требуется выбор развития — открыть",
                      command=self.open_choice, bg="#473d2d", fg="#f4f1ea",
                      activebackground="#5a4c35").pack(fill="x", pady=(0, 8))
        class_actions = self.state.get("class_actions") if isinstance(self.state, dict) else None
        for entry in class_actions if isinstance(class_actions, list) else []:
            if not isinstance(entry, dict):
                continue
            button = tk.Button(body, text=str(entry.get("label") or entry.get("id") or "Особенность"),
                               command=lambda cmd=str(entry.get("command") or ""): self.send(cmd),
                               state="normal" if entry.get("available") else "disabled",
                               bg="#2d3440", fg="#f4f1ea", activebackground="#3a4150")
            button.pack(fill="x", pady=(0, 4))
        self.render_attacks(body)
        # spellbook уже отобран сервером (известные + открытые по уровню). Раскладываем
        # по кругам для разделительных полос; порядок внутри — как прислал сервер.
        spellbook = self.state.get("spellbook") if isinstance(self.state, dict) else None
        by_circle = {}
        for entry in spellbook if isinstance(spellbook, list) else []:
            if not isinstance(entry, dict) or not str(entry.get("name") or "").strip():
                continue
            circle = int(entry.get("circle") or 0)
            by_circle.setdefault(circle, []).append(entry)
        # Сигнал об изучении нового: сервер прислал spellbook длиннее виденного.
        # Если вкладка «Скиллы» открыта — считаем показанное прочитанным сразу;
        # иначе ставим маркер, пока игрок не откроет вкладку.
        total = sum(len(items) for items in by_circle.values())
        if self.active_tab == "скиллы":
            self.skills_seen = total
            self.skills_new = False
        else:
            self.skills_new = total > self.skills_seen
        self.refresh_tab_titles()
        if not by_circle:
            # «Знаю ли я вообще заклинания» больше не видно клиенту: сервер шлёт только
            # доступное. Различаем два случая по классу карточки — маг без открытых
            # кругов и класс, у которого заклинаний нет вовсе.
            klass = str(me.get("class_name") or "").strip().lower()
            caster = any(word in klass for word in
                         ("маг", "волшебн", "колдун", "чароде"))
            note = ("Пока нет доступных способностей: открывай круги, повышая уровень."
                    if caster else
                    "Класс без заклинаний — в бою работают атаки выше.")
            tk.Label(body, text=note, fg="#6b7280", bg="#20252f", justify="left",
                     anchor="w", wraplength=200,
                     font=("Segoe UI", 9, "italic")).pack(fill="x")
            return
        for circle in sorted(by_circle):
            # Разделительная полоса с названием группы кругов. Стоимость берём из
            # первого заклинания круга — она общая для круга (сервер посчитал).
            cost = int(by_circle[circle][0].get("cost") or 0)
            sep = tk.Frame(body, bg="#20252f")
            sep.pack(fill="x", pady=(8, 4))
            tk.Label(sep, text=CIRCLE_TITLES.get(circle, f"Круг {circle}"),
                     fg="#d5a85b", bg="#20252f", anchor="w",
                     font=("Segoe UI", 9, "bold")).pack(side="left")
            cost_text = "бесплатно" if cost == 0 else f"{cost} манны"
            tk.Label(sep, text=cost_text, fg="#6b7280", bg="#20252f", anchor="e",
                     font=("Segoe UI", 8)).pack(side="right")
            tk.Frame(body, bg="#2a3040", height=1).pack(fill="x")
            # Сетка квадратов: перенос по ширине, ~5 в ряд. Квадрат 32×32 под будущую
            # картинку; пока внутри инициал названия. Серый — не хватает манны.
            grid = tk.Frame(body, bg="#20252f")
            grid.pack(fill="x", pady=(4, 0))
            per_row = 5
            for index, entry in enumerate(by_circle[circle]):
                name = str(entry.get("name") or "")
                cost = int(entry.get("cost") or 0)
                affordable = mana >= cost
                fg = "#f4f1ea" if affordable else "#6b7280"
                border = "#4d7cfe" if affordable else "#3a4150"
                cell = tk.Frame(grid, width=32, height=32, bg="#2d3440",
                                highlightthickness=1, highlightbackground=border)
                cell.grid(row=index // per_row, column=index % per_row,
                          padx=3, pady=3)
                cell.pack_propagate(False)
                # Инициал заклинания как временная «текстура» 32×32 до картинок.
                face = tk.Label(cell, text=name[:1].upper(), fg=fg, bg="#2d3440",
                                font=("Segoe UI", 12, "bold"))
                face.pack(expand=True, fill="both")
                # Клик по квадрату: заклинание без цели уходит сразу, наводимое включает
                # прицеливание по карте (этап 21). Куда наводить, говорит сервер полем
                # target — клиент правил не знает и не угадывает.
                if affordable:
                    face.bind("<Button-1>",
                              lambda _e, item=entry: self.begin_aim(item))
                # Тултип: название → стоимость → урон → описание, разделённые линиями.
                damage = entry.get("damage")
                damage_kind = entry.get("damage_kind") or ""
                cost_text = "бесплатно" if cost == 0 else f"{cost} манны"
                damage_line = (f"{damage} {damage_kind}".strip() if damage else "нет")
                line = "\u2500" * 22
                # Прицеливание в тултипе: игрок должен видеть, что шар накроет круг
                # радиусом 4 и задевает своих, ДО того как ткнёт им в толпу.
                aim = {"существо": "цель на карте", "клетка": "точка на карте",
                       "себя": "на себя", "нет": "без цели"}.get(
                    str(entry.get("target") or "нет"), "без цели")
                radius = int(entry.get("radius") or 0)
                reach = int(entry.get("range") or 0)
                aim_line = aim + (f", дальность {reach}" if reach and aim not in
                                  ("на себя", "без цели") else "")
                if radius:
                    aim_line += (f", радиус {radius}"
                                 + (", задевает своих"
                                    if entry.get("friendly_fire") else ""))
                text = (f"{name}\n{line}\n"
                        f"Стоимость: {cost_text}\n{line}\n"
                        f"Урон: {damage_line}\n{line}\n"
                        f"Наведение: {aim_line}\n{line}\n"
                        f"{entry.get('description') or ''}")
                # Тултип на заполняющем ярлыке, а не на рамке: <Leave> рамки срабатывает
                # при переходе курсора на дочерний виджет, и тултип на рамке мигал бы.
                Tooltip(face, text)

    def render_attacks(self, body):
        """Раздел «Атаки» витрины: чем игрок бьёт прямо сейчас (протокол 24).

        Список приходит готовым полем state['attacks']: надетое оружие и кулак, у каждой
        записи формула урона, бонус попадания, досягаемость и готовность. Клиент ничего
        не считает — он не знает ни каталога оружия, ни правила хвата, ни того, что кулак
        бьёт от Силы. Ровно как со заклинаниями и достижимыми клетками.

        Квадраты те же 32×32, что у заклинаний, и клик работает тем же прицелом: сервер
        говорит полем target «существо», клиент включает наведение, следующий клик по
        врагу отправляет команду. Второй аппарат наведения для удара развёлся бы с первым.

        Серым рисуется только НЕГОТОВОЕ (лук без стрел). Остальные отказы — потраченное
        действие, слишком далеко, стена — решает сервер в момент удара: угадывать их здесь
        значило бы гасить квадрат там, где удар законен.
        """
        attacks = self.state.get("attacks") if isinstance(self.state, dict) else None
        attacks = [entry for entry in (attacks if isinstance(attacks, list) else [])
                   if isinstance(entry, dict) and str(entry.get("name") or "").strip()]
        if not attacks:
            return
        sep = tk.Frame(body, bg="#20252f")
        sep.pack(fill="x", pady=(0, 4))
        tk.Label(sep, text="Атаки", fg="#d5a85b", bg="#20252f", anchor="w",
                 font=("Segoe UI", 9, "bold")).pack(side="left")
        tk.Label(sep, text="действие раунда", fg="#6b7280", bg="#20252f", anchor="e",
                 font=("Segoe UI", 8)).pack(side="right")
        tk.Frame(body, bg="#2a3040", height=1).pack(fill="x")
        grid = tk.Frame(body, bg="#20252f")
        grid.pack(fill="x", pady=(4, 0))
        per_row = 5
        for index, entry in enumerate(attacks):
            name = str(entry.get("name") or "")
            ready = bool(entry.get("ready", True))
            fg = "#f4f1ea" if ready else "#6b7280"
            # Рамка атак зелёная, а не синяя: игрок должен различать «ударить» и
            # «наколдовать» одним взглядом, не читая подписей.
            border = "#35a370" if ready else "#3a4150"
            cell = tk.Frame(grid, width=32, height=32, bg="#2d3440",
                            highlightthickness=1, highlightbackground=border)
            cell.grid(row=index // per_row, column=index % per_row, padx=3, pady=3)
            cell.pack_propagate(False)
            face = tk.Label(cell, text=name[:1].upper(), fg=fg, bg="#2d3440",
                            font=("Segoe UI", 12, "bold"))
            face.pack(expand=True, fill="both")
            if ready:
                face.bind("<Button-1>",
                          lambda _e, item=entry: self.begin_aim(
                              item, command=str(item.get("command") or "/attack")))
            damage = str(entry.get("damage") or "")
            kind = str(entry.get("damage_kind") or "")
            try:
                hit = int(entry.get("hit") or 0)
            except (TypeError, ValueError):
                hit = 0
            try:
                reach = int(entry.get("reach") or 1)
            except (TypeError, ValueError):
                reach = 1
            line = "\u2500" * 22
            parts = [name, line,
                     f"Урон: {damage} {kind}".strip(),
                     f"Попадание: d20{hit:+d}",
                     f"Достаёт: {reach} " + ("клетка" if reach == 1 else "клеток")]
            if entry.get("grip"):
                parts.append(f"Хват: {entry['grip']}")
            if entry.get("note"):
                parts.append(entry["note"])
            parts += [line, str(entry.get("description") or "")]
            Tooltip(face, "\n".join(part for part in parts if part))

    def begin_aim(self, entry, command="/cast"):
        """Клик по квадрату способности, предмета или атаки: применить сразу или включить прицел.

        Куда наводить, решает СЕРВЕР полем target: клиент не импортирует dnd и правил
        не знает. «себя»/«нет» уходят немедленно (цель спрашивать нечего), «существо»
        и «клетка» включают режим прицела — следующий клик по карте отправит команду.

        command — чем применяем: /cast для заклинания, /use для предмета, /attack или
        /punch для удара. Один режим прицеливания на все случаи: для игрока это одно
        движение, и вторая реализация подсветки однажды разошлась бы с первой.

        Повторный клик по тому же квадрату прицел снимает: способ выйти из режима,
        не делая случайного выстрела.
        """
        if not isinstance(entry, dict):
            return
        name = str(entry.get("name") or "").strip()
        if not name:
            return
        kind = str(entry.get("target") or "нет")
        if kind not in ("существо", "клетка"):
            diag.info(f"{command} без наведения: {name}")
            self.send(f"{command} {name}")
            return
        current = (self.aiming or {}).get("name") if self.aiming else None
        if current == name:
            self.cancel_aim("прицел снят")
            return
        self.aiming = dict(entry, command=command)
        what = "цель" if kind == "существо" else "клетку"
        self.status.configure(text=f"{name}: выбери {what} на карте "
                                   f"(ещё раз по способности — отмена)")
        diag.info(f"прицеливание {name} ({kind}, радиус {entry.get('radius')})")
        # Красная подсветка площади рисуется при движении мыши по карте: без неё
        # игрок не увидит, кого накроет, пока не выстрелит.
        if self.battle_canvas is not None:
            self.battle_canvas.configure(cursor="crosshair")

    def cancel_aim(self, reason=""):
        """Выключает режим прицеливания и убирает подсветку площади."""
        self.aiming = None
        if self.battle_canvas is not None:
            try:
                self.battle_canvas.delete("aim_layer")
                self.battle_canvas.configure(cursor="")
            except tk.TclError:
                pass
        if reason:
            self.status.configure(text=reason)

    def render_resources(self, me):
        """Строка ресурсов над витриной способностей.

        Одной линией, как просил пользователь: «Манна[5\\10], действие[1\\1],
        доп.действие[1\\1]». Слово ресурса берётся из карточки (mana_alias): у
        волшебника «манна», у воина «выносливость» — в сейве это одно поле, но
        игрок должен видеть своё слово.

        Бюджет действий приходит готовым полем action_budget (протокол 19): сколько
        действий даёт класс с уровнем и сколько уже потрачено, знает сервер. С этапа 21
        это НЕ витрина — слева от дроби стоит остаток, а рядом печатаются реакция и
        остаток шагов, потому что теперь действие действительно тратится (/attack,
        /cast, /disengage), и врать этой строке больше нечем.
        """
        label = getattr(self, "resources_label", None)
        if label is None:
            return
        me = me if isinstance(me, dict) else {}

        def number(value, default=0):
            try:
                return int(value)
            except (TypeError, ValueError):
                return default

        alias = str(me.get("mana_alias") or "манна").capitalize()
        mana_max = number(me.get("mana_max"))
        budget = self.state.get("action_budget") if isinstance(self.state, dict) else None
        budget = budget if isinstance(budget, dict) else {}
        actions = max(1, number(budget.get("actions"), 1))
        bonus = max(0, number(budget.get("bonus"), 1))
        used = max(0, min(actions, number(budget.get("used"), 0)))
        parts = []
        if mana_max > 0:
            parts.append(f"{alias}[{number(me.get('mana'))}\\{mana_max}]")
        parts.append(f"действие[{actions - used}\\{actions}]")
        bonus_used = max(0, min(bonus, number(budget.get("bonus_used"), 0)))
        parts.append(f"доп.действие[{bonus - bonus_used}\\{bonus}]")
        # Реакция и остаток шагов печатаются только в бою: вне поля они бессмысленны,
        # а строка ресурсов не должна пухнуть в мирной сцене.
        move_left = budget.get("move_left")
        if isinstance(move_left, int):
            reaction_left = 1 - max(0, min(1, number(budget.get("reaction_used"), 0)))
            parts.append(f"реакция[{reaction_left}\\1]")
            parts.append(f"шаги[{move_left}]")
        if budget.get("disengaged"):
            parts.append("отход")
        try:
            label.configure(text=", ".join(parts))
        except tk.TclError:
            pass

    def render_players(self, players):
        for widget in self.players.winfo_children():
            widget.destroy()
        for name, player in (players if isinstance(players, dict) else {}).items():
            player = player if isinstance(player, dict) else {}
            card = tk.Frame(self.players, bg="#20252f")
            card.pack(fill="x", pady=(0, 10))
            mine = "  (ты)" if name == self.name else ""
            hp, max_hp = player.get("hp", "?"), player.get("eff_max_hp") or player.get("max_hp", "?")
            dying = condition_line(player)
            # Класс вписывается в шапку карточки: он определяет персонажа и должен
            # читаться раньше описаний. Пустой не печатается — панель игроков обязана
            # выглядеть как до этапа 10, пока классом никто не занял. КД приходит
            # от сервера (10 + Ловкость + щит) уже посчитанным.
            klass = str(player.get("class_name") or "").strip()
            level = max(1, int(player.get("level") or 1))
            xp = max(0, int(player.get("xp") or 0))
            ac = player.get("ac")
            ac_part = f" · КД {ac}" if isinstance(ac, int) and not isinstance(ac, bool) else ""
            # Ресурс способностей стоит В ОДНОЙ строке с здоровьем: это второй счётчик,
            # по которому игрок решает, что делать в раунде, и разносить их по строкам
            # значит заставлять искать глазами. Алиас приходит от сервера по классу:
            # волшебник видит «манна», воин — «выносливость», хотя в сейве одно поле.
            mana_max = player.get("mana_max")
            mana_part = ""
            if isinstance(mana_max, int) and mana_max > 0:
                alias = str(player.get("mana_alias") or "манна")
                mana_part = f" · {player.get('mana', 0)}/{mana_max} {alias}"
            title = f"{name}{mine} — {klass}" if klass else f"{name}{mine}"
            # Цифры здоровья краснеют вместе с состоянием: «0 / 10 HP» само по себе
            # не говорит, что персонаж ещё жив и его можно спасти. Максимум здесь
            # эффективный (с Телосложением) — сервер присылает уже пересчитанным.
            tk.Label(card, text=f"{title}   {hp} / {max_hp} HP{ac_part}{mana_part}",
                     justify="left", anchor="w", wraplength=200,
                     fg="#e0555f" if dying else "#f4f1ea", bg="#20252f",
                     font=("Segoe UI", 10, "bold")).pack(fill="x")
            tk.Label(card, text=f"уровень {level} · опыт {xp}", justify="left",
                     anchor="w", fg="#aeb6c5", bg="#20252f",
                     font=("Segoe UI", 8, "bold")).pack(fill="x")
            # Заклинания остаются В КЛИЕНТЕ и в state — модель их не видит (решение
            # пользователя): она получает готовый факт применения, а не список, который
            # на поздних уровнях занимал бы десятки строк промпта.
            spells = player.get("spells") or []
            if spells:
                names = ", ".join(str(s) for s in spells[:6])
                more = f" и ещё {len(spells)-6}" if len(spells) > 6 else ""
                tk.Label(card, text=f"заклинания: {names}{more}",
                         justify="left", anchor="w", wraplength=200,
                         fg="#b9a3ff", bg="#20252f",
                         font=("Segoe UI", 8)).pack(fill="x")
            if dying:
                tk.Label(card, text=dying, justify="left", anchor="w", wraplength=200,
                         fg="#e0555f", bg="#20252f", font=("Segoe UI", 8, "bold")).pack(fill="x")
            stats = stats_text(player)
            if stats:
                tk.Label(card, text=stats, justify="left", anchor="w", wraplength=200,
                         fg=GOLD, bg="#20252f", font=("Segoe UI", 8)).pack(fill="x")
            # Навязанные эффекты со сроками. Отдельной строкой и своим цветом, а не в общем
            # списке полей карточки: срок тикает каждый раунд, и это единственное, что
            # в карточке меняется само.
            effects = conditions_text(player)
            if effects:
                tk.Label(card, text=f"состояние: {effects}", justify="left", anchor="w",
                         wraplength=200, fg="#d98f6a", bg="#20252f",
                         font=("Segoe UI", 8)).pack(fill="x")
            # Кошелёк: строку собирает СЕРВЕР (поле purse, протокол 21). Считать её здесь
            # нельзя — деньги хранятся в медяках, а клиент единиц не знает; напечатав
            # число как есть, он завысил бы сумму в сто раз.
            #
            # Печатается ВСЕГДА, включая «пусто» (этап 26). Прежнее «пустой не показываем»
            # выглядело разумной экономией строки, а на деле означало, что про деньги в
            # интерфейсе нет НИЧЕГО, пока их не заработали: живая партия получила 60 монет
            # с гоблинов и не нашла их («пока у нас нигде нет отображения того, сколько у
            # нас денег»). Пустой кошелёк — это тоже сведение: игрок должен видеть, что
            # деньги в игре есть и что у него их ноль, а не догадываться.
            purse = str(player.get("purse") or "пусто")
            tk.Label(card, text=f"кошель: {purse}", justify="left", anchor="w",
                     fg="#d5a85b", bg="#20252f",
                     font=("Segoe UI", 8)).pack(fill="x")
            # Надетое (протокол 22): строку собирает сервер по тем же слотам, по которым
            # считает КД. Стоит РЯДОМ с КД намеренно — число в шапке иначе выглядит
            # взявшимся из воздуха, а теперь у него видна причина. Показываем и чужое:
            # снаряжение видно со стороны, в отличие от сумки.
            worn = str(player.get("worn") or "")
            if worn:
                tk.Label(card, text=f"надето: {worn}", justify="left", anchor="w",
                         wraplength=200, fg="#8fb4d9", bg="#20252f",
                         font=("Segoe UI", 8)).pack(fill="x")
            # Сумки в карточке НЕТ (этап 22): она приватна, и своя живёт на вкладке
            # «Инвентарь» отдельным полем состояния. Кнопок снаряжения здесь тоже больше
            # нет — предметы применяются из витрины, где видно описание и заряды.
            for field, label in SHEET_ORDER:
                value = str(player.get(field) or "").strip()
                if not value:
                    continue
                tk.Label(card, text=f"{label}: {value}" if label else value, justify="left",
                         anchor="w", wraplength=200, fg="#aeb6c5", bg="#20252f",
                         font=("Segoe UI", 8)).pack(fill="x")

    def update_hint(self):
        """Показывает свои умения. Пустую подсказку не печатаем.

        Назойливую строку «Умения не заданы…» убрали: она висела под сценой у
        каждого, кто не заполнил карточку, и мозолила глаза. Теперь при отсутствии
        умений подсказка просто пустая — заполнить карточку зовёт кнопка «Персонаж».
        """
        if not self.sock:
            self.hint.configure(text=HINT_OFFLINE)
            return
        players = self.state.get("players")
        player = players.get(self.name) if isinstance(players, dict) else None
        skills = str((player or {}).get("skills") or "").strip()
        self.hint.configure(text=f"Твои умения: {skills}" if skills else "")

    def handle(self, message):
        if not isinstance(message, dict):
            return
        kind = message.get("type")
        if kind == "state":
            state = message.get("state")
            if not isinstance(state, dict):
                return
            self.state = state
            self.refresh_choice()
            # Бейдж типа события рядом с номером раунда: бой/торговля меняют тон сцены,
            # и игрок должен видеть, почему сменилась подача. «Покой» не печатается —
            # это фон, а не режим.
            scene = str(state.get("scene_type") or "покой")
            badge = f"Раунд {state.get('round', 1)}" + (f" · {scene}" if scene != "покой" else "")
            self.badge_base = badge
            self.round_label.configure(text=badge)
            # Ожидание раунда: сервер прислал снимок с поднятым флагом ещё до первого
            # запроса к модели, и снимет его в конце — по любому из путей.
            self.set_waiting(bool(state.get("resolving")))
            # Подсветка активной сложности в окне настроек: сервер прислал слово — красим
            # его кнопку. Окно может быть закрыто — метод просто не найдёт кнопок.
            self.refresh_diff_buttons()
            # Тактическая карта: кладём её поверх сцены или снимаем. Холст при конце
            # боя НЕ уничтожается: подобранная клетка и позиция прокрутки доживают
            # до следующего боя.
            battle = state.get("battle")
            if isinstance(battle, dict) and battle.get("active"):
                # Снимок состояния карты в журнал: «карта без противников» иначе
                # неотличимо от «клиент карту не получил» и от «модель её не строила».
                units = battle.get("units") or {}
                diag.info(f"карта {battle.get('width')}x{battle.get('height')} "
                          f"ready={battle.get('ready')} стен={len(battle.get('walls') or [])} "
                          f"местность={sum(len(v) for v in (battle.get('terrain') or {}).values())} "
                          f"юнитов={len(units)} "
                          f"(врагов {sum(1 for u in units.values() if not u.get('is_player'))}) "
                          f"reach={len(state.get('reach') or [])}")
                # Витрина уступает место карте: в бою нужны клетки, а не прайс-лист.
                self.hide_shop()
                self.draw_battle_map(battle)
            else:
                if self.battle_canvas is not None:
                    diag.info("карта выключена, панель спрятана")
                    self.hide_battle_map()
                # Лавка рисуется на освободившемся месте. Пустой shop снимет её сам.
                self.render_shop(state.get("shop") or {})
            self.set_story(str(state.get("story", "")), str(state.get("private") or ""))
            self.render_players(state.get("players"))
            self.render_knowledge(state.get("knowledge"))
            self.render_skills()
            self.render_inventory()
            self.render_map(state.get("map"))
            self.update_hint()
            self.refresh_character()
        elif kind == "limits":
            self.apply_limits(message)
            self.refresh_character()
        elif kind == "scene":
            self.set_story(str(message.get("story", "")), str(message.get("private") or ""))
            model = message.get("model")
            self.add_log(f"Новая сцена рассказчика ({model})" if model else "Новая сцена рассказчика")
        elif kind == "rolls":
            rolls = message.get("rolls")
            rolls = rolls if isinstance(rolls, dict) else {}
            details = message.get("details")
            parts = []
            for name, value in rolls.items():
                detail = (details or {}).get(name) if isinstance(details, dict) else None
                if isinstance(detail, dict) and detail.get("code"):
                    mod = detail.get("mod", 0)
                    sign = "+" if mod >= 0 else "-"
                    parts.append(f"{name} d20={detail.get('roll')}"
                                 f"{sign}{abs(mod)} ({detail['code']})={value}")
                else:
                    parts.append(f"{name}={value}")
            self.add_log("Броски: " + ", ".join(parts))
        elif kind == "items":
            # Сервер присылает и готовую строку, и структуру (кто, что, прибыль или убыль).
            # Строку показываем, структурой красим: прибыль зелёным, убыль оранжевым.
            # Разбирать фразу обратно на части будущей панели сумок не придётся.
            self.add_log(self.text_of(message), "gain" if message.get("add") else "loss")
        elif kind == "hp":
            # Тот же приём, что и с предметами: строка в журнал, структура для цвета.
            # Смерть и падение при смерти — отдельный тег: это событие другого веса,
            # чем «-2 HP», и терять его в общем потоке журнала нельзя.
            self.add_log(self.text_of(message), self.hp_tag(message))
        elif kind == "confirm":
            # Подтверждение опасного действия (протокол 19): сервер посчитал, что
            # площадь накроет своих, и прислал готовую команду с «!» на конце. Решает
            # ИГРОК, а не клиент: он видит имена и жмёт «Да» или «Нет».
            self.ask_confirm(message)
        elif kind == "error":
            # Префикс только при непустом тексте: иначе в журнале появлялось бы голое
            # «ОШИБКА:» без объяснения, что пугает игрока сильнее, чем молчание.
            self.add_log("ОШИБКА: " + self.text_of(message) if self.text_of(message) else "")
        else:
            self.add_log(self.text_of(message))

    def ask_confirm(self, message):
        """Спрашивает подтверждение у игрока и отправляет присланную команду.

        Команду формирует СЕРВЕР и присылает целиком: клиент не должен собирать её сам,
        иначе он знал бы формат подтверждения, то есть частичку правил. Его дело —
        показать текст и вернуть команду обратно, если игрок согласился.
        """
        text = self.text_of(message)
        command = str(message.get("command") or "").strip()
        self.add_log(text, "loss")
        if not command:
            return
        try:
            agreed = messagebox.askyesno("Подтверждение", text, parent=self.root)
        except tk.TclError:
            agreed = False
        if agreed:
            diag.info(f"подтверждено: {command}")
            self.send(command)
        else:
            diag.info(f"отменено: {command}")
            self.status.configure(text="Отменено")
            self.cancel_aim()

    @staticmethod
    def hp_tag(message):
        """Цвет строки о здоровье. Считается по СОСТОЯНИЮ, а не только по знаку дельты.

        Спасброск идёт с нулевой дельтой, и по знаку он был бы неотличим от «ничего
        не произошло», хотя это самое важное сообщение раунда.
        """
        state, was = message.get("state"), message.get("was_state")
        if state in ("dead", "dying"):
            return "mortal"
        try:
            delta = int(message.get("delta") or 0)
        except (TypeError, ValueError):
            delta = 0
        if delta > 0 or state == "alive" and was in ("dying", "dead"):
            return "gain"
        return "loss" if delta < 0 else None

    @staticmethod
    def text_of(message):
        """Поле message как строка. Явный None даёт пустоту, а не слово «None».

        get("message", "") этого не спасает: подстановка по умолчанию работает только
        когда ключа НЕТ, а сервер вправе прислать его пустым.
        """
        return str(message.get("message") or "")

    def add_log(self, text, tag=None):
        if not text:
            return
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n", tag or ())
        self.log.see("end")
        self.log.configure(state="disabled")
        # Если «Журнал игры» сейчас не открыт, копим непрочитанное и показываем
        # счётчик на кнопке подвкладки. Открытая подвкладка ничего не копит.
        if getattr(self, "journal_tab", "игра") != "игра":
            self.journal_unread["игра"] = self.journal_unread.get("игра", 0) + 1
            self.refresh_journal_buttons()


def main():
    diag.setup("client")
    diag.install_hooks("в клиенте")
    root = tk.Tk()
    DndClient(root)
    root.mainloop()
