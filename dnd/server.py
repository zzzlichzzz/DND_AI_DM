import argparse
import asyncio
import json
import os
import random
import socket
import sys
import time

try:
    import diag
except ImportError:
    class _NoDiag:
        setup = staticmethod(lambda *a, **k: None)
        path = staticmethod(lambda: None)
        info = warn = error = debug = staticmethod(lambda *a: None)
        exception = staticmethod(lambda *a: None)
        install_hooks = staticmethod(lambda *a: None)
        # Всё, что добавил этап 33: без журнала вызовы должны молча проходить,
        # иначе отсутствие необязательного модуля роняло бы раунд на AttributeError.
        mark = staticmethod(lambda *a: "")
        block = staticmethod(lambda *a, **k: None)
        count = staticmethod(lambda *a, **k: None)
        summary = staticmethod(lambda *a, **k: None)
        secret = staticmethod(lambda *a: 0)
        report = staticmethod(lambda *a, **k: None)
        session = staticmethod(lambda: "")
        set_level = staticmethod(lambda *a: "INFO")
        prompts = staticmethod(lambda: False)
    diag = _NoDiag()

try:
    from . import net
    from . import prompt as prompt_builder
    from . import rules
    from . import config as config_module
    from .google_backend import (HOST, SceneError, fold_event, generate_scene, list_models,
                                 model_chain, next_model, pending_compression, request_text)
    from .config import load_config
    from .parse import match_name
    from .state import (_stat_code, CONDITION_CHARS, CONDITION_DEFAULT_ROUNDS,
                        CONDITION_ROUNDS_MAX, CONDITIONS_LIMIT, DEAD, DYING,
                        HP_DEAD,
                        HP_NOT_DYING, HP_NO_CHANGE,
                        HP_TOO_BIG, ITEM_AMBIGUOUS, ITEM_CHARS, ITEM_DUPLICATE, ITEM_FULL,
                        ITEM_MISSING, ITEM_TOO_MANY, ITEM_NEEDS_TARGET,
                        ITEM_NEEDS_EQUIP, ITEM_NOT_USABLE,
                        ITEM_THROW, ITEM_HEAL, ITEM_CURE, ITEM_LIGHT, ITEM_TOOL,
                        ITEM_WEAPON, ITEM_ARMOR, ITEM_SHIELD, ITEM_AMMO, ITEM_VALUABLE,
                        ITEM_CATALOG, ITEM_USES_MAX, item_uses_max, match_item,
                        AMMO_USES_MAX, HEAVY_ARMOR_SPEED_PENALTY,
                        EQUIP_SLOTS, SLOT_WEAPON, SLOT_ARMOR, SLOT_SHIELD,
                        EQUIP_MISSING, EQUIP_NOT_WEARABLE, EQUIP_ALREADY,
                        EQUIP_TWO_HANDED, EQUIP_NOT_WORN, EQUIP_WRONG_SIZE,
                        SIZES, DEFAULT_SIZE, clean_size, player_size, item_size, set_size,
                        equip_item, unequip_item, item_slot, worn_line, worn_items,
                        worn_name, worn_info, weapon_ammo, player_speed,
                        sync_unit_speeds, unit_damage_formula,
                        PLAYER_TEXT_LIMITS, EVENT_TITLE_CHARS,
                        INVENTORY_LIMIT, KNOWLEDGE_LIMIT, STATS_BAD_CODE,
                        STATS_BAD_SET, STATS_BAD_VALUE, STATS_LOCKED, STATS_NO_OFFER,
                        STATS_NOT_SAVED, add_condition, apply_death_save, apply_hp,
                        apply_items, cap_peace_damage, peace_damage_limit,
                       apply_main_stats, apply_stats, armor_class, can_act, clean_conditions, clean_place,
                       town_size, town_stock_limit,
                        BATTLE_DEFAULT_SPEED, MOVE_CELL_TAKEN, roll_initiative,
                        SIDE_ENEMIES, SIDE_PLAYERS,
                        clean_mechanics, cast_spell, clean_private, class_profile,
                        ability_mod, apply_move, condition_line, conditions_line,
                        correct_scene_type, regen_mana, MANA_REGEN_PER_ROUND,
                        effective_max_hp, clean_inventory, inventory_line,
                        inventory_names, item_info, item_kind, item_range,
                        item_target, item_template, match_inventory, spend_item,
                        use_inventory, unit_undead, roll_damage,
                        apply_map_block, MAP_BUILD_ATTEMPTS, player_start_cells,
                        apply_unit_hp, enemy_stats, party_level, resolve_attack,
                        clean_fallen, roll_loot, split_loot, split_gold, grant_gold,
                        spend_gold, money_line, parse_money, clean_money, clean_stock, clean_traders, clean_trader,
                        find_trader, traders_in, trader_key, trader_price, stock_line,
                        take_stock, add_stock, sell_price, restock_trader, place_city, place_spot,
                       visit_place, describe_place, remember_place_event, find_place,
                       turns_place, clean_kind, kind_by_desc, clean_cell,
                       stock_trade, trader_trade, trade_named, TRADES, DEFAULT_TRADE,
                       TOWNS, DEFAULT_TOWN,
                        TRADERS_LIMIT, TRADERS_IN_PROMPT, TRADER_COUNT_MAX, GOLD,
                        TRADE_NO_TRADER, TRADE_NO_ITEM, TRADE_OUT_OF_STOCK,
                        TRADE_NO_MONEY, TRADE_BAG_FULL, TRADE_NOT_BUYING,
                        can_attack, attack_reach, cell_distance, is_enemy_unit,
                        can_reach_cell, area_cells, units_in_area, match_spell,
                        spell_save_dc, unit_save_bonus, can_cast,
                        spell_target, spell_range, spell_radius,
                        spell_friendly_fire,
                        TARGET_NONE, TARGET_SELF, TARGET_UNIT, TARGET_CELL,
                        player_ranged, log_battle_line, unit_wound_word,
                        enemy_intent, enemy_mood, verify_intent, AWAY_INTENTS,
                        battle_over, enemy_units,
                        reachable_cells, same_place, suggest_grid,

                        knowledge_for, load_state,
                        merge_knowledge, new_player, offer_stats, rounds_word, save_state,                         mana_max_for_level, SCENE_TYPES, clean_battle, default_battle,
                        set_hp, spellbook_view, action_budget, attacks_view,
                        set_stat, stabilize, state_of, stats_line, tick_conditions,
                        trim_events,
                        validate_move, move_cost)
except ImportError:
    # Поддержка прямого запуска файла из каталога dnd.
    import net
    import prompt as prompt_builder
    import rules
    import config as config_module
    from google_backend import (HOST, SceneError, fold_event, generate_scene, list_models,
                                model_chain, next_model, pending_compression, request_text)
    from config import load_config
    from parse import match_name
    from state import (_stat_code, CONDITION_CHARS, CONDITION_DEFAULT_ROUNDS,
                       CONDITION_ROUNDS_MAX, CONDITIONS_LIMIT, DEAD, DYING,
                       HP_DEAD,
                       HP_NOT_DYING, HP_NO_CHANGE,
                       HP_TOO_BIG, ITEM_AMBIGUOUS, ITEM_CHARS, ITEM_DUPLICATE, ITEM_FULL,
                       ITEM_MISSING, ITEM_TOO_MANY, ITEM_NEEDS_TARGET,
                       ITEM_NEEDS_EQUIP, ITEM_NOT_USABLE,
                       ITEM_THROW, ITEM_HEAL, ITEM_CURE, ITEM_LIGHT, ITEM_TOOL,
                       ITEM_WEAPON, ITEM_ARMOR, ITEM_SHIELD, ITEM_AMMO, ITEM_VALUABLE,
                       ITEM_CATALOG, ITEM_USES_MAX, item_uses_max, match_item,
                       AMMO_USES_MAX, HEAVY_ARMOR_SPEED_PENALTY,
                       EQUIP_SLOTS, SLOT_WEAPON, SLOT_ARMOR, SLOT_SHIELD,
                       EQUIP_MISSING, EQUIP_NOT_WEARABLE, EQUIP_ALREADY,
                       EQUIP_TWO_HANDED, EQUIP_NOT_WORN, EQUIP_WRONG_SIZE,
                       SIZES, DEFAULT_SIZE, clean_size, player_size, item_size, set_size,
                       equip_item, unequip_item, item_slot, worn_line, worn_items,
                       worn_name, worn_info, weapon_ammo, player_speed,
                       sync_unit_speeds, unit_damage_formula,
                       PLAYER_TEXT_LIMITS, EVENT_TITLE_CHARS,
                       INVENTORY_LIMIT, KNOWLEDGE_LIMIT, STATS_BAD_CODE,
                       STATS_BAD_SET, STATS_BAD_VALUE, STATS_LOCKED, STATS_NO_OFFER,
                       STATS_NOT_SAVED, add_condition, apply_death_save, apply_hp,
                       apply_items, cap_peace_damage, peace_damage_limit,
                       apply_main_stats, apply_stats, armor_class, can_act, clean_conditions, clean_place,
                       town_size, town_stock_limit,
                       apply_move, BATTLE_DEFAULT_SPEED, default_battle,
                       MOVE_CELL_TAKEN, roll_initiative,
                       SIDE_ENEMIES, SIDE_PLAYERS,
                       clean_mechanics, cast_spell, clean_private, class_profile,
                       ability_mod, clean_battle, mana_max_for_level,
                       regen_mana, MANA_REGEN_PER_ROUND,
                       condition_line, conditions_line,
                       correct_scene_type,
                       effective_max_hp, clean_inventory, inventory_line,
                       inventory_names, item_info, item_kind, item_range,
                       item_target, item_template, match_inventory, spend_item,
                       use_inventory, unit_undead, roll_damage,
                       apply_map_block, MAP_BUILD_ATTEMPTS, player_start_cells,
                       apply_unit_hp, enemy_stats, party_level, resolve_attack,
                       clean_fallen, roll_loot, split_loot, split_gold, grant_gold,
                       spend_gold, money_line, parse_money, clean_money, clean_stock, clean_traders, clean_trader,
                       find_trader, traders_in, trader_key, trader_price, stock_line,
                       take_stock, add_stock, sell_price, restock_trader, place_city, place_spot,
                       visit_place, describe_place, remember_place_event, find_place,
                       turns_place, clean_kind, kind_by_desc, clean_cell,
                       stock_trade, trader_trade, trade_named, TRADES, DEFAULT_TRADE,
                       TOWNS, DEFAULT_TOWN,
                       TRADERS_LIMIT, TRADERS_IN_PROMPT, TRADER_COUNT_MAX, GOLD,
                       TRADE_NO_TRADER, TRADE_NO_ITEM, TRADE_OUT_OF_STOCK,
                       TRADE_NO_MONEY, TRADE_BAG_FULL, TRADE_NOT_BUYING,
                       can_attack, attack_reach, cell_distance, is_enemy_unit,
                       can_reach_cell, area_cells, units_in_area, match_spell,
                       spell_save_dc, unit_save_bonus, can_cast,
                       spell_target, spell_range, spell_radius,
                       spell_friendly_fire,
                       TARGET_NONE, TARGET_SELF, TARGET_UNIT, TARGET_CELL,
                       player_ranged, log_battle_line, unit_wound_word,
                       enemy_intent, enemy_mood, verify_intent, AWAY_INTENTS,
                       battle_over, enemy_units,
                       reachable_cells, same_place, suggest_grid,
                       knowledge_for, load_state,
                       merge_knowledge, new_player, offer_stats, rounds_word, save_state, SCENE_TYPES,
                       set_hp, spellbook_view, action_budget, attacks_view,
                       set_stat, stabilize, state_of, stats_line, tick_conditions,
                       trim_events,
                       validate_move, move_cost)

LISTEN_HOST = "0.0.0.0"
PORT = int(os.getenv("DND_PORT", "8765"))
HELP_TEXT = ("/go начать раунд, не дожидаясь остальных (обычно он начинается сам, когда "
             "заявились все), /roll бросить d20, /secret ДЕЙСТВИЕ действие с тайным итогом, "
             "/use ПРЕДМЕТ [ЦЕЛЬ] использовать предмет (в бою тратит действие; "
             "склянку нужно в кого-то бросить), "
             "/desc ТЕКСТ описание персонажа, /traits ТЕКСТ характер, /skills ТЕКСТ умения, "
             "/mood ТЕКСТ настроение, /class ТЕКСТ класс персонажа, "
             "/cond ТЕКСТ навесить эффект себе, /cond нет снять все эффекты, "
             "/statroll кинуть характеристики заново, /stats СИЛ=12 ... сохранить раскладку, "
             "/main КОД [КОД] основные характеристики класса, "
             "/sheet своя карточка, /hp ИМЯ ЧИСЛО, "
             "/setstat ИМЯ КОД ЧИСЛО и /setmain ИМЯ КОД [КОД] — правка хоста после сохранения, "
             "/players, "
             "/aid ИМЯ помочь умирающему товарищу, "
             "/give ИМЯ ПРЕДМЕТ [N] выдать предмет (хост), /pass ИМЯ ПРЕДМЕТ передать свой, "
             "/drop ПРЕДМЕТ выбросить свой, /inv своя сумка, "
             "/equip ПРЕДМЕТ надеть оружие или доспех, /unequip ПРЕДМЕТ|СЛОТ снять, "
             "/gear что надето, /size СЛОВО мерка тела для доспехов, "
             "/shop витрина торговца здесь, /buy [ИМЯ] ПРЕДМЕТ купить, "
             "/sell [ИМЯ] ПРЕДМЕТ продать своё, /trader ИМЯ РЕМЕСЛО открыть лавку (хост), "
             "/traders знакомые торговцы, "
             "/difficulty НИЗКАЯ|СРЕДНЯЯ|ВЫСОКАЯ порог успеха d20 для всех проверок, "
             "/cast ЗАКЛИНАНИЕ применить заклинание, /xp ЧИСЛО [ИМЯ] дать опыт, "
             "/think ЧИСЛО уровень рассуждений модели (0=выкл, 512=средне), "
              "/battle start|end|move ИМЯ X Y — тактическая карта, "
              "/enemy ИМЯ X Y [скорость] — враг на карту (хост), "
              "/attack ЦЕЛЬ — ударить врага на карте (основное действие, одно за раунд), "
              "/punch ЦЕЛЬ — ударить кулаком, даже если оружие в руках, "
              "/disengage — отход: движение без ответных атак (тратит действие), "
             "/тип (/type) БОЙ|ТОРГОВЛЯ|ПОКОЙ тип сцены вручную (обычно её ставит рассказчик), "
             "/поселение (/town) ДЕРЕВНЯ|ГОРОДОК|ГОРОД размер поселения: от него зависит, "
             "сколько товара держат новые лавки (обычно размер ставит рассказчик), "
             "/know ТЕКСТ записать в свой журнал, /knowledge что записано, /forget НОМЕР, "
             "/event НАЗВАНИЕ свернуть законченную арку, /events что уже свёрнуто, "
             "/debug список дебаг-сценариев (хост), "
             "/premise ТЕКСТ задать завязку, /context показать контекст, /help, /quit")
# Команды, которыми игрок правит собственную карточку. Чужую править нельзя: имя берётся
# из соединения, а не из аргумента, поэтому подставить чужого персонажа невозможно.
# mood задаёт только игрок: ROLE запрещает рассказчику решать, что персонаж чувствует.
# class_name — обычное текстовое поле карточки: слова ничего не решают, поэтому правится
# всегда, в отличие от main_stats, которые запираются вместе с характеристиками.
#
# /cond здесь БОЛЬШЕ НЕТ: conditions стало списком эффектов со сроками, и общая правка
# «заменить поле текстом» для него не годится. У команды свой обработчик condition_cmd.
SHEET_COMMANDS = {"/desc": ("description", "Описание"),
                  "/traits": ("traits", "Характер"),
                  "/skills": ("skills", "Умения"),
                  "/mood": ("mood", "Настроение"),
                  "/class": ("class_name", "Класс")}
# Что разрешено персонажу без сознания. Правка карточки — метаданные о персонаже,
# а не его поступок: описание и характер игрок вправе дописывать всегда. /roll ничего
# не меняет и остаётся настольным инструментом. /go разрешён ВСЕМ намеренно: иначе
# одинокий умирающий игрок не смог бы прокрутить собственные спасброски, и игра встала бы
# насмерть — механика оказалась бы сильнее людей за столом. Автозапуск раунда этого случая
# не покрывает: заявок у лежащего нет по правилам, значит и «все заявились» не наступит.
#
# Запрещены: свободный текст (заявка действия), /secret, /aid, /drop и /pass. Первые три —
# поступки персонажа, а /drop и /pass потому, что достать вещь из сумки без сознания
# нельзя — и вложить её в руку лежащему тоже (это проверяет pass_item отдельно).
# Хостовые команды (/hp, /give, /know, /premise, /event) остаются: они про стол, а не
# про персонажа, и отбивать их значило бы наказывать человека за состояние его героя.
# /use в этом списке НАМЕРЕННО НЕТ. Использовать предмет — поступок: без сознания
# зелье не выпить, верёвку не удержать. Отказ придёт от allowed() с объяснением состояния.
# SHEET_COMMANDS входят через COMMAND_META (все карточные поля разрешены лежащему).
# Версия протокола сервер→клиент. Растёт при изменениях схемы state/сообщений; клиент,
# увидев чужой номер, предупредит в журнале, что сборки разъехались — вместо тихих
# «у друга всё видно, а у меня пусто».
#
# 18: у врагов на карте появились боевые поля (hp/max_hp/ac/attack_bonus/damage/ranged).
# Клиент рисует по ним полоску здоровья, и старая сборка её просто не покажет — то есть
# игрок не увидит, кого добивать. Номер поднят именно поэтому: схема юнита изменилась.
#
# 19: заклинания стали наводимыми. В spellbook приехало прицеливание (target, range,
# radius, friendly_fire), в action_budget — потраченное за раунд (used, what,
# reaction_used, move_left, disengaged), и появился новый тип сообщения «confirm»
# (подтверждение дружественного огня перед применением площади). Старый клиент не
# сумеет ни навести Огненный шар, ни показать, что действие израсходовано.
#
# 20: сумка стала приватной и структурной. Поле players[*]["inventory"] в снимке теперь
# ВСЕГДА пусто, а своя сумка приезжает отдельным полем inventory разложенными записями
# ({name, uses, kind, description, target, range, throwable}) — вместе с признаком passed
# (передавал ли уже предмет в этом раунде). Поля gear_used больше нет: правило «один
# предмет за раунд» заменила экономика действий. Старая сборка показала бы пустую сумку
# у всех и не смогла бы ни применить предмет, ни передать его.
#
# 21: деньги и торговцы. Кошелёк хранится в МЕДЯКАХ, поэтому число players[*]["gold"]
# старый клиент прочитал бы как золотые и завысил бы сумму в сто раз — рядом приезжает
# готовая строка purse («12 зм 5 см»), и рисовать надо её. Витрина торговца в текущем
# месте приезжает полем shop ({trader, city, place, persona, purse, goods, sell}) с
# готовыми ценами и признаком «хватает ли денег»: цены и наличие знает только сервер.
#
# 22: оружие и доспехи предметами. В карточке игрока приехало поле worn (надетое строкой),
# а ac теперь считается от доспеха, а не от одной Ловкости. В записях сумки появились
# slot, equipped и готовые подписи damage_text/ac_text. Старая сборка показала бы КД
# от доспеха, но не дала бы его надеть и снять: пунктов меню у неё нет, а подпись
# «выпить» для меча читалась бы как поломка.
#
# 23: мерка, трофеи и ремесло лавки (этап 25, шаг 3). В записях сумки появились damaged
# («снято с тела») и size_text (готовая фраза «впору только большой — тебе не по мерке»),
# в карточке — size, в витрине — trade (ремесло) и damaged у предложений продажи.
# Номер поднят потому, что старая сборка показала бы трофейный доспех неотличимым от
# купленного: цена выкупа у него четверть книжной, а причины на экране не видно — игрок
# читал бы это как ошибку счёта. И отказ «не по мерке» выглядел бы у неё сбоем надевания.
#
# 24: атаки от оружия и кулаки (этап 29). Приехало поле attacks — чем игрок бьёт прямо
# сейчас, разложенное записями ({name, kind, damage, damage_kind, hit, reach, ranged,
# target, command, nameless, ready, note, grip, description}), и появилась команда
# /punch ЦЕЛЬ (удар кулаком, даже когда оружие в руках). Старая сборка раздела «Атаки»
# не покажет: игрок по-прежнему не увидит ни формулы своего удара, ни того, что рукой
# можно ударить, когда стрелы кончились.
PROTO_VERSION = 24
# Пределы, которые клиент должен знать до ввода, одним сообщением с числами. Схему полей
# сервер НЕ присылает — но без чисел клиент разрешит 400 символов, сервер молча обрежет
# до 120, и игрок потеряет хвост, не поняв почему.
LIMITS_MESSAGE = {"type": "limits",
                  "proto": PROTO_VERSION,
                  "limits": dict(PLAYER_TEXT_LIMITS),
                  "name_limit": 32,
                  "stat_min": rules.STAT_MIN,
                  "stat_max": rules.STAT_MAX,
                  "stat_sets": rules.STAT_SETS,
                  "main_max": rules.MAIN_STATS_MAX,
                  "proficiency": rules.PROFICIENCY_BONUS,
                  "condition_chars": CONDITION_CHARS,
                  "conditions_max": CONDITIONS_LIMIT,
                  "codes": list(rules.STAT_CODES)}
# Чем игрок обозначает «снять всё»: /cond нет. Рассказчику это больше не нужно — эффекты
# он только навешивает, снимает их код по истечении срока.
CONDITION_CLEARED = {"нет", "ничего", "нету", "здоров", "здорова", "норма", "нормально", "-", "—"}
# Потолок размышлений в бою. Замер (MEASUREMENTS) показал, что бюджет — это потолок,
# а не заказ: при 512 модель израсходовала 123 токена мыслей, то есть бой шёл почти
# без размышлений. 1024 дал 937 токенов — настоящую работу за тот же лимит вывода.
BATTLE_THINKING_BUDGET = 1024
# Потолок вне боя (решение пользователя). Раньше здесь стоял ноль ради экономии, но замер
# показал, что 512 — это ~123 токена мыслей, то есть цена связности мизерная: лимит вывода
# от такого бюджета даже не поднимается (`output_limit` берёт максимум с настройкой хоста,
# а 900 + 512 меньше 3500). Мысли в контекст не входят и в историю не пишутся, так что
# накопления тоже нет.
#
# Чего этот бюджет НЕ обещает: связность вне боя замером не проверена. Известно только,
# что расход мал и лимит вывода не страдает; выигрыш в качестве прозы — предположение.
PEACE_THINKING_BUDGET = 512
# Потолок размышлений для ПОСТРОЕНИЯ поля боя (решение пользователя: «около 3к токенов
# на подумать»). Построение отличается от ведения боя не степенью, а видом задачи: там
# нужно выбрать клетку для трёх фигурок, здесь — спроектировать место целиком, увязав
# форму пещеры с прозой сцены и расстановку врагов с формой. Живая игра показала, что
# на боевом бюджете 1024 получается одно и то же открытое поле с парой стенок.
MAP_THINKING_BUDGET = 3072
# Потолок размышлений комментатора (решение пользователя: «до 256 токенов пусть
# занимается комментированием более осознано»). Ему не нужно решать тактику — исход
# боя уже посчитан кодом и лежит в логе; думать надо ровно о том, как это описать.
NARRATOR_THINKING_BUDGET = 256
# Факт о ПУСТОЙ добыче (этап 34). Отдельной константой, потому что возвращается из трёх
# ветвей award_loot и разойтись формулировками им нельзя: рассказчик должен читать один
# и тот же запрет, кончился ли бой пустыми карманами зверя или полной сумкой всех героев.
#
# Формулировка запрещающая, а не описательная: молчание кода модель заполняет находками
# из воздуха (живая партия — кинжал, серебро, амулет, кристалл, ни одного в сумках).
EMPTY_LOOT_FACT = ("На павших не нашлось НИЧЕГО: ни вещей, ни монет. Так и опиши — "
                   "пустые карманы, ободранное снаряжение, ничего ценного. Не выдумывай "
                   "находок: чего нет в этом факте, того в сумках не появится.")
# Клиенту нужны только эти поля. История и конспект — серверный контекст для модели;
# рассылать их значит гонять сотни килобайт каждому игроку каждый раунд.
# options убраны вместе с блоком ДЕЙСТВИЯ: варианты «что попробовать» модель больше
# не пишет, а старое поле в сейве отбрасывается при нормализации.
CLIENT_FIELDS = ("round", "story", "players", "premise", "scene_type", "battle")


# ЕДИНАЯ ТАБЛИЦА КОМАНД: ключевое слово -> разрешено ли лежачему.
# Единственный источник для трёх мест сразу: подсказчика опечаток (KNOWN_COMMANDS),
# списка разрешённого без сознания (UNCONSCIOUS_ALLOWED) и проверки покрытия справки
# в stage15_test (диспетчер handle обязан знать каждую команду отсюда, а справка —
# упоминать каждую). До таблицы эти места вели вручную и уже разъезжались: /тип был
# в диспетчере, но подсказчик о нём не знал.
COMMAND_META = {
    "/go": True, "/roll": True, "/secret": False, "/use": False,
    "/give": True, "/pass": False, "/drop": False, "/inv": True,
    # Надеть и снять — поступок персонажа: доспех без сознания не застёгивают. /gear
    # только смотрит и потому разрешён лежачему, как /inv.
    "/equip": False, "/unequip": False, "/gear": True,
    # /size правит КАРТОЧКУ, а не тело в сцене: мерка — метаданные о персонаже, как
    # описание и характер, и лежачему она разрешена по тому же правилу.
    "/size": True,
    "/buy": False, "/sell": False, "/shop": True, "/trader": True, "/traders": True,
    "/debug": True,
    "/desc": True, "/traits": True, "/skills": True, "/mood": True,
    "/class": True, "/cond": True,
    "/statroll": True, "/stats": True, "/main": True,
    "/setstat": True, "/setmain": True, "/sheet": True,
    "/hp": True, "/aid": False, "/players": True,
    "/know": True, "/knowledge": True, "/forget": True,
    "/event": True, "/events": True,
    "/premise": True, "/context": True, "/difficulty": True,
    "/тип": True, "/type": True,
    # Размер поселения: метаданные о мире, как /тип. Лежачему разрешён по тому же правилу —
    # это про стол, а не про поступок персонажа.
    "/поселение": True, "/town": True,
    "/cast Заклинание": False, "/xp ЧИСЛО [ИМЯ]": True,
    "/think ЧИСЛО": True,
    "/battle start|end|move ИМЯ X Y": True,
    "/enemy ИМЯ X Y [скорость]": True,
    "/attack ЦЕЛЬ": False,
    "/punch ЦЕЛЬ": False,
    "/disengage": False,
    "/help": True, "/quit": True,
}
KNOWN_COMMANDS = tuple(COMMAND_META)
# Что разрешено персонажу без сознания. Правка карточки — метаданные о персонаже,
# а не его поступок; /roll ничего не меняет; /go разрешён ВСЕМ намеренно: иначе
# одинокий умирающий не прокрутит свои спасброски (автозапуск этого случая не
# покрывает: заявок у лежащего нет по правилам). /use здесь НАМЕРЕННО НЕТ: выпить
# зелье — поступок. Хостовые команды остаются: они про стол, а не про персонажа.
UNCONSCIOUS_ALLOWED = {keyword for keyword, allowed in COMMAND_META.items() if allowed}


def _distance(first, second):
    """Расстояние Левенштейна для подсказки ближайшей команды. Локальная копия: зависеть
    от приватной функции парсера ради десяти строк — плохой обмен."""
    if first == second:
        return 0
    previous = list(range(len(second) + 1))
    for index, left in enumerate(first, 1):
        current = [index]
        for position, right in enumerate(second, 1):
            current.append(min(previous[position] + 1, current[position - 1] + 1,
                               previous[position - 1] + (left != right)))
        previous = current
    return previous[-1]


def nearest_commands(raw):
    """До трёх известных команд, похожих на опечатку. Без совпадений — пусто."""
    word = raw.strip().lower().replace("ё", "е")
    if not word:
        return []
    scored = []
    for known in KNOWN_COMMANDS:
        candidate = known.lower().replace("ё", "е")
        distance = _distance(word.lstrip("/"), candidate.lstrip("/"))
        if distance <= 2:
            scored.append((distance, known))
    scored.sort()
    return [name for _score, name in scored[:3]]


def _squash(name):
    """Имя без пробелов и регистра: «Прислужник2» и «Прислужник 2» — одно и то же.

    Нужно ходам врагов. Обычная лестница match_name здесь ошибается ПРЕДСКАЗУЕМО:
    у «Прислужник2» единственное совпадение по подстроке — «Прислужник» (его имя
    целиком входит в написанное), то есть ход второго прислужника молча уезжал первому.
    Номер в имени противника несёт смысл, и терять его нельзя, поэтому сначала
    сравниваем без пробелов, а к лестнице сходства идём только потом.
    """
    return "".join(str(name or "").split()).casefold()


def enemy_unit_name(units, raw_name, taken=()):
    """Имя юнита на карте по тому, как его написала модель. None — не нашлось.

    Ступени: точное имя, затем имя без пробелов, затем обычная лестница match_name.
    Сопоставляется ТОЛЬКО с неигроками: опечатка в имени врага не имеет права указать
    на фигуру игрока — её двигают лишь сами игроки.

    taken — имена, уже занятые в этом разборе. Нужны ТЁЗКАМ (этап 26). Модель называет
    трёх противников одним словом («Гоблин: 5,5 / Гоблин: 6,7 / Гоблин: 7,8»), потому что
    в её собственной прозе они «три гоблина», — а на карте apply_map_block развёл их в
    «Гоблин», «Гоблин 2», «Гоблин 3». Раньше вторая и третья строки указывали на того же
    первого юнита и терялись, и живая партия видела ровно это: «в первом раунде сходил
    только 1 гоблин из троих». Занятое имя исключается из кандидатов, поэтому повтор
    достаётся следующему тёзке по порядку карты. Второй ход ОДНОМУ юниту так по-прежнему
    невозможен: когда свободных тёзок не осталось, имя не находится вовсе.
    """
    taken = set(taken or ())
    foes = [name for name, unit in (units or {}).items()
            if isinstance(unit, dict) and not unit.get("is_player")
            and name not in taken]
    if raw_name in foes:
        return raw_name
    squashed = _squash(raw_name)
    exact = [name for name in foes if _squash(name) == squashed]
    if len(exact) == 1:
        return exact[0]
    # Тёзки: «Гоблин» на карте разведён в «Гоблин 2», «Гоблин 3». Свободного точного имени
    # уже нет (иначе вернулись бы выше), поэтому берём ПЕРВОГО по порядку карты, чьё имя
    # начинается с названного. Порядок карты — порядок расстановки, то есть осмысленный:
    # «второй гоблин» получит второй ход, а не случайный.
    if exact:
        return exact[0]
    kin = [name for name in foes if _squash(name).startswith(squashed)] if squashed else []
    if kin:
        return kin[0]
    return match_name(str(raw_name or ""), foes)


class GameServer:
    def __init__(self, model, settings=None):
        self.clients = {}
        self.actions = {}
        # Игроки, чью заявку рассказчик должен отыграть в личном блоке (/secret).
        self.secret = set()
        # Соединения, вытесненные переподключением под тем же именем. Нужны, чтобы их
        # завершение не объявляло «отключился» про игрока, который только что вошёл.
        self.displaced = set()
        self.lock = asyncio.Lock()
        self.state = load_state()
        self.model = model
        self.settings = settings or load_config()
        self.resolving = False
        self.compressing = False
        # Кто в этом раунде уже передавал предмет: {имя игрока: имя предмета}.
        # В 5e передача вещи — бесплатное взаимодействие с предметом, и его одно за ход
        # (решение пользователя: «берем книжный вариант»). Живёт в памяти, как и заявки:
        # раунд перезапуска сервера не переживает, и это нормально.
        #
        # Прежнего self.gear_used здесь БОЛЬШЕ НЕТ: правило «один предмет за раунд»
        # отменено (решение пользователя: «снять ограничение»), его заменила настоящая
        # экономика действий — использование тратит действие, и считает его
        # acted_this_round вместе с ударом и кастом.
        self.passed_this_round = {}
        # Юниты, переместившиеся в текущем раунде: {имя: [x, y]}.
        # Один ход перемещения за раунд, без исключений. Сбрасывается началом раунда.
        self.moved_this_round = {}
        # Позиция каждого юнита на начало ОТРЕЗКА движения: бюджет хода считается от неё,
        # сколько бы раз игрок ни переставлял маркер до отправки заявки. После траты
        # действия якорь переносится в текущую клетку (см. spend_action) — движение в 5e
        # можно разрывать вокруг действия, и вторая половина шагов считается уже оттуда.
        self.move_anchor = {}
        # Сколько клеток движения ОСТАЛОСЬ от якоря: {имя: число}. Отсутствие записи
        # значит «полная скорость».
        #
        # Требование пользователя: «если игрок из 6 дальности потратил 3, а после
        # активировал что-то, то его дальность из той точки где он активировал будет уже
        # на 3 меньше». То есть действие не обнуляет движение и не восстанавливает его —
        # остаток переносится ЧЕРЕЗ действие вместе с новым якорём.
        self.move_left = {}
        # Позиция на САМОЕ начало раунда: {имя: [x, y]}. Отдельно от якоря, потому что
        # якорь переезжает после действия, а провоцированную атаку надо считать по паре
        # «где стоял в начале раунда → где стоит в конце». Путь между ними не разбирается
        # (осознанное упрощение: примерка клеток бесплатна и повторяема).
        self.round_origin = {}
        # Кто уже потратил ДЕЙСТВИЕ в этом раунде: {имя: чем именно}. Действие за раунд
        # одно (правило 5e), и тратят его /attack, /cast и /disengage — с этапа 21 строка
        # «действие[1\1]» в клиенте перестала быть витриной.
        # Сбрасывается началом раунда рядом с passed_this_round и moved_this_round:
        # «действия восстанавливаются на следующий ход» — требование пользователя, и все
        # ограничители снимаются в одном месте, чтобы одно из них не забылось.
        self.acted_this_round = {}
        # Кто потратил РЕАКЦИЮ в этом раунде: {имя: на кого}. Одна на раунд у каждого,
        # включая врагов. Провоцированная атака — реакция, и тот же счётчик потом обслужит
        # Щит: в 5e это одна и та же ячейка, и разводить их значило бы позволить магу
        # и ударить уходящего, и закрыться в один раунд.
        self.reaction_used = {}
        # Кто в этом раунде объявил Отход (Disengage): его движение не провоцирует атак.
        # Множество, а не словарь: кроме факта, знать нечего.
        self.disengaged = set()
        # Позиции врагов ДО их хода в этом раунде: {имя: [x, y]}. Заполняется
        # apply_enemy_moves, читается провоцированными атаками игроков — иначе «ушёл
        # из-под меча» не отличить от «стоял на месте».
        self.enemy_before = {}
        # Намерение и настроение каждого врага за этот раунд: {имя: (намерение, настроение)}.
        # Заполняется apply_enemy_moves при разборе блока ХОД, уже сверенное с фактическим
        # шагом. Живёт в памяти, как заявки: это факт одного раунда, а не состояние мира.
        self.enemy_intents = {}
        # Были ли в этом бою противники на поле. Нужно концу боя по факту (шаг 4):
        # «живых врагов нет» заканчивает бой только тогда, когда они там были. Иначе бой,
        # начавшийся с пустого поля (модель трижды не расставила врагов, и хост собирался
        # добить расстановку через /enemy), закрывался бы сам, не начавшись.
        #
        # Живёт в памяти, а не в сейве: признак возвращается первым же взглядом на поле
        # с живым врагом, а пустое поле — ровно тот случай, который должен ждать хоста.
        self.battle_had_foes = False
        # Сколько раз подряд просили у модели карту и не получили годной. Живёт
        # в памяти сервера, а не в сейве: это счётчик текущего боя.
        self.map_attempts = 0

    async def send(self, writer, message):
        line = (json.dumps(message, ensure_ascii=False) + "\n").encode()
        # Тип и размер, а не содержимое: снимок состояния уезжает каждому игроку
        # каждый раунд и весит килобайты, а восстановить его можно из сейва. На DEBUG
        # этих строк хватает, чтобы увидеть, ЧТО и КОМУ ушло, когда «у друга пусто».
        diag.debug(f"→ {self.clients.get(writer) or '?'}: "
                   f"{message.get('type') if isinstance(message, dict) else '?'}, "
                   f"{len(line)} байт")
        writer.write(line)
        await writer.drain()

    async def broadcast(self, message):
        for writer in list(self.clients):
            try:
                await self.send(writer, message)
            except Exception:
                self.clients.pop(writer, None)

    async def system(self, text):
        await self.broadcast({"type": "system", "message": text})

    def state_for(self, name):
        """Состояние для одного игрока: общая сцена плюс только его личный текст.

        Фильтрация делается здесь, а не в клиенте. Не ради стойкости — транспорт всё равно
        без TLS, — а потому что так проще: клиент, который не получил чужого текста,
        не может его случайно показать.
        """
        view = {key: self.state.get(key) for key in CLIENT_FIELDS}
        view["history_rounds"] = len(self.state.get("history", []))
        # Только счётчик. Текст событий игрокам не уходит: сжатие сохраняет атрибуцию тайн
        # («только Аня знает»), то есть шкала событий — это текст мастера, а не отряда.
        view["events_count"] = len(self.state.get("events") or [])
        # Своя сумка ТОЛЬКО адресату (этап 22). Каталог предметов, их описания и правила
        # применения знает лишь сервер (клиент не импортирует dnd), поэтому витрина
        # инвентаря собирается здесь и уходит одному человеку. Чужие сумки не шлём
        # вовсе — в этом и состоит приватность: клиент, который чужого списка не получил,
        # не может его показать. Это тот же приём, что у spellbook и private.
        view["inventory"] = self.inventory_view(name)
        # Передавал ли уже предмет в этом раунде: клиент гасит пункт «Передать».
        view["passed"] = self.passed_this_round.get(name, "")
        # Достижимые клетки считает СЕРВЕР и присылает готовым списком. Клиент не
        # импортирует dnd (инвариант), а дублировать геометрию диагоналей и местности
        # в двух реализациях — верный способ показать игроку клетку, по которой
        # придёт отказ. Один источник правил, клиент только рисует.
        battle_now = self.state.get("battle") or {}
        if battle_now.get("active") and name in (battle_now.get("units") or {}) \
                and name not in self.actions:
            # От якоря, а не от текущей позиции: подсветка обязана оставаться той же,
            # пока игрок примеряет разные клетки, — иначе радиус «ехал» бы за маркером
            # и следующий клик уводил дальше разрешённого.
            #
            # Остаток шагов (этап 21) тоже от сервера: после действия якорь переезжает
            # в текущую клетку, а бюджет уменьшается на пройденное — подсветка обязана
            # показывать именно то, что осталось, иначе игрок увидит шесть клеток и
            # получит отказ по четвёртой.
            anchor = self.move_anchor.get(name)
            view["reach"] = [[x, y] for (x, y) in
                             reachable_cells(battle_now, name, origin=anchor,
                                             budget=self.movement_left(name))]
        else:
            view["reach"] = []
        view["private"] = (self.state.get("private") or {}).get(name, "")
        # Идёт ли прямо сейчас разрешение раунда (этап 34). Поле не из сейва, а из живого
        # состояния сервера, поэтому стоит здесь, а не в CLIENT_FIELDS.
        #
        # Правка по живой партии, жалоба дословно: «не хватает информации о том что идет
        # загрузка». Раунд занимал от 3 до 22 секунд (замерено по журналу той же партии),
        # и всё это время экран не менялся ничем: игрок не знал, ушла ли заявка, ждать
        # ему или нажимать снова. Отдельного типа сообщения не заводим — лишний тип
        # означал бы, что клиент собирает картину мира из двух источников; снимок
        # состояния уже рассылается всем и в нужные моменты.
        view["resolving"] = bool(self.resolving)
        # Факты тоже фильтруются по адресату: иначе список закреплённых тайн выдал бы,
        # что известно соседу.
        view["knowledge"] = knowledge_for(self.state.get("knowledge"), name)
        # Производные статы считает сервер и рассылает готовыми: у клиента нет доступа
        # к правилам, и дублировать формулы в двух местах — верный способ разъехаться.
        players_view = {}
        for pname, player in (view.get("players") or {}).items():
            if isinstance(player, dict):
                enriched = dict(player)
                enriched["eff_max_hp"] = effective_max_hp(player)
                enriched["ac"] = armor_class(player)
                # Сумка ВЫРЕЗАЕТСЯ из публичных карточек (этап 22): свою игрок получает
                # отдельным полем view["inventory"], а чужая не его дело. Пустой список,
                # а не удаление ключа: клиент рисует карточку по схеме, и отсутствие поля
                # ему пришлось бы разбирать особым случаем.
                enriched["inventory"] = []
                # Кошелёк СЛОВАМИ («12 зм 5 см»): с этапа 24 он хранится в медяках, и
                # число «1250» в карточке игрок прочитал бы как 1250 золотых. Формат
                # собирает сервер по той же причине, по которой он считает КД и reach:
                # правила единиц знает только он, клиент dnd не импортирует.
                enriched["purse"] = money_line(player.get("gold"))
                # Надетое СТРОКОЙ («длинный меч, кольчуга, щит»): клиент печатает его
                # в карточке рядом с КД, потому что КД теперь объясняется доспехом, а не
                # одной Ловкостью, и число без причины выглядело бы взявшимся из воздуха.
                # Собирает сервер по тем же слотам, по которым считает КД, — иначе
                # карточка показывала бы одно, а бросок считался бы от другого.
                enriched["worn"] = worn_line(player)
                players_view[pname] = enriched
            else:
                players_view[pname] = player
        view["players"] = players_view
        # Разложенный spellbook ТОЛЬКО адресата: каталог заклинаний, стоимости кругов
        # и уровни открытия знает лишь сервер (клиент не импортирует dnd). Клиент рисует
        # витрину «Скиллы» из этого списка, доступность по манне считает сам. Чужие
        # книги не шлём — вкладка показывает только свои способности.
        me = (self.state.get("players") or {}).get(name)
        view["spellbook"] = spellbook_view(me) if isinstance(me, dict) else []
        # Витрина АТАК того же адресата (этап 29): чем он бьёт прямо сейчас и что даёт
        # каждый вариант. Собирает сервер по той же причине, что spellbook: каталог
        # оружия, правило хвата, бонус попадания и досягаемость знает только он. До этого
        # этапа игрок не видел ни формулы удара, ни того, что у него есть кулаки, —
        # оружие «не давало атак», хотя механика уже читала слот при каждом ударе.
        view["attacks"] = attacks_view(me) if isinstance(me, dict) else []
        # Бюджет действий за раунд (протокол 19) — готовыми числами: сколько действий и
        # доп.действий даёт класс с уровнем, считает сервер. Клиент печатает это строкой
        # над витриной способностей.
        #
        # С этапа 21 это НЕ витрина: рядом едут потраченные (used/reaction_used) и остаток
        # движения, потому что теперь действие действительно тратится (/attack, /cast,
        # /disengage), и строка «действие[1\1]» обязана перестать врать. Считает сервер по
        # той же причине, по которой он считает reach: правила знает только он.
        budget = action_budget(me) if isinstance(me, dict) else {"actions": 1, "bonus": 1}
        spent = 1 if name in self.acted_this_round else 0
        battle_units = battle_now.get("units") or {}
        my_unit = battle_units.get(name) if isinstance(battle_units, dict) else None
        left = self.movement_left(name)
        if left is None and isinstance(my_unit, dict):
            left = my_unit.get("speed") or BATTLE_DEFAULT_SPEED
        view["action_budget"] = {
            **budget,
            "used": min(spent, int(budget.get("actions") or 1)),
            "what": self.acted_this_round.get(name, ""),
            "reaction_used": 1 if name in self.reaction_used else 0,
            "move_left": left if isinstance(left, int) else None,
            "disengaged": name in self.disengaged,
        }
        # Витрина торговца в ЭТОМ месте (протокол 21). Собирается сервером ровно по той
        # же причине, что сумка и spellbook: каталог, цены и наличие знает только он.
        # Пустой словарь означает «торговца здесь нет» — клиент по нему гасит вкладку.
        view["shop"] = self.shop_view(name)
        # Карта края (этап 32): места, размещённые на гексагональной сетке. Собирается
        # здесь по той же причине, что витрина, — и по ещё одной, важнее: из записи места
        # НЕЛЬЗЯ отдавать архив событий. Он хранит атрибуцию тайн («только Мира знает»),
        # ровно как шкала событий, и по той же причине уходит игрокам одним счётчиком.
        view["map"] = self.map_view()
        return view

    def map_view(self):
        """Карта края для клиента: список размещённых мест и текущее место отряда.

        Что уходит: название, клетка, описание, вид, размер поселения, раунды визитов,
        соседи с временем пути. Что НЕ уходит: архив событий места (тайны) и ключи реестра
        (внутреннее устройство, по которому клиенту нечего решать).

        Места без клетки пропускаются: рисовать их негде, а выдумать координату нельзя —
        сторону, с которой отряд туда пришёл, игра не знает.
        """
        places = self.state.get("places") or {}
        here_key = ""
        current = find_place(places, self.state.get("place"))
        for key, record in places.items():
            if record is current:
                here_key = key
                break
        spots = []
        for key, record in places.items():
            if not isinstance(record, dict):
                continue
            cell = clean_cell(record.get("cell"))
            if cell is None:
                continue
            spots.append({
                "name": record.get("name") or "",
                "cell": cell,
                "desc": record.get("desc") or "",
                "kind": record.get("kind") or "",
                "first": record.get("first") or 0,
                "last": record.get("last") or 0,
                # Время пути до соседей — в РАУНДАХ и по названиям, а не по ключам: клиент
                # печатает это в подсказке, и ключи реестра ему не нужны.
                "roads": {(places.get(target) or {}).get("name") or "": steps
                          for target, steps in (record.get("paths") or {}).items()
                          if target in places},
                "here": key == here_key,
            })
        # Порядок задан явно — по клетке: словарь мест обходится в порядке появления, и
        # без сортировки перерисовка меняла бы порядок наложения тайлов друг на друга.
        spots.sort(key=lambda item: (item["cell"][1], item["cell"][0]))
        return {"places": spots, "place": self.state.get("place") or ""}

    def shop_view(self, name):
        """Витрина для клиента: {"trader", "place", "persona", "purse", "goods": [...]}.

        Пустой словарь, а не None: клиент рисует вкладку по схеме, и отсутствие ключа
        ему пришлось бы разбирать особым случаем — тем же решением, что у пустой сумки
        в публичной карточке.

        В каждой записи товара есть ВСЁ для кнопки и тултипа, включая готовую строку цены
        и признак «хватает ли денег»: клиент не знает ни единиц хранения, ни кошелька
        в медяках, и считать доступность сам не должен. Тот же принцип, что у reach:
        сервер решает, клиент рисует.

        Своя цена продажи (sell) уезжает рядом с ценой покупки, потому что игрок решает
        «купить или сначала продать лишнее» одним взглядом.

        Ремесло лавки (этап 25, шаг 3) едет в витрину, чтобы игрок читал полку как
        осмысленную: «кузнец» объясняет, почему здесь мечи и нет зелий, а заодно говорит,
        стоит ли идти сюда за доспехом.
        """
        record, _rest = self.trader_here()
        if record is None:
            return {}
        player = (self.state.get("players") or {}).get(name) or {}
        purse = clean_money(player.get("gold"))
        goods = []
        for line in clean_stock(record.get("stock")):
            price = trader_price(record, line["name"]) or 0
            info = item_info(line["name"]) or {}
            goods.append({
                "name": line["name"],
                "count": line["count"],
                "price": price,
                "price_text": money_line(price),
                "affordable": bool(line["count"]) and purse >= price,
                "kind": item_kind(info) if info else ITEM_TOOL,
                "description": info.get("description") or "",
            })
        # Что игрок может продать здесь и за сколько: список собирается из ЕГО сумки,
        # потому что продавать он может только своё. Вещи без книжной цены сюда не
        # попадают — их никто не выкупит, и показывать по ним кнопку значило бы обещать
        # сделку, которая отказом закончится.
        #
        # Цена считается С УЧЁТОМ ПОРЧИ (этап 25, шаг 3): трофейный доспех стоит вчетверо
        # меньше книжного, и витрина, обещавшая половину, соврала бы игроку до сделки.
        offers = []
        for item in clean_inventory(player.get("inventory")):
            payout = sell_price(item["name"], item["damaged"])
            if not payout:
                continue
            offers.append({"name": item["name"], "price": payout,
                           "price_text": money_line(payout),
                           "damaged": item["damaged"]})
        return {"trader": record["name"], "city": record.get("city") or "",
                "place": record.get("place") or "",
                "persona": record.get("persona") or "",
                "trade": record.get("trade") or DEFAULT_TRADE,
                "purse": money_line(purse), "goods": goods, "sell": offers}

    def inventory_view(self, name):
        """Разложенная сумка адресата для клиента (протокол 22).

        Клиент не импортирует dnd (инвариант 2), поэтому каталог предметов, их описания,
        дальность броска и правила применения знает ТОЛЬКО сервер и присылает готовый
        список — как reach, spellbook и action_budget.

        Каждая запись самодостаточна для отрисовки квадрата и тултипа:
        {name, uses, kind, description, target, range, throwable, slot, equipped,
        damage_text, ac_text, damaged, size_text}. kind клиенту нужен не для правил,
        а для подписи: «выпить», «зажечь», «метнуть», «надеть» — игрок должен видеть,
        что делает пункт меню, до того как ткнёт. Правила при этом остаются на сервере:
        клиент не решает, законна ли цель, он только рисует и спрашивает.

        Боевые числа приезжают ГОТОВЫМИ СТРОКАМИ (damage_text «1d8 рубящий», ac_text
        «КД 16, Ловкость не считается»), а не полями: собрать из dex_max и strength
        читаемую подпись значило бы держать половину правил доспеха в клиенте.

        damaged и size_text — по той же причине (этап 25, шаг 3). Признак порчи клиент
        печатает пометкой, а НЕ считает по нему цену: выкуп знает sell_price на сервере.
        Мерка приезжает готовой фразой («впору только великану») вместе с признаком, чтобы
        клиент не сравнивал размер вещи с размером игрока сам — это правило, и повторённое
        в клиенте оно однажды разошлось бы с equip_item.
        """
        player = (self.state.get("players") or {}).get(name)
        if not isinstance(player, dict):
            return []
        worn = {slot: worn_name(player, slot) for slot in EQUIP_SLOTS}
        mine = player_size(player)
        view = []
        for item in clean_inventory(player.get("inventory")):
            info = item_info(item["name"])
            kind = item_kind(info) if info else ITEM_TOOL
            slot = item_slot(info) if info else ""
            mark = item_size(info) if info else ""
            view.append({
                "name": item["name"],
                "uses": item["uses"],
                "kind": kind,
                "description": (info or {}).get("description") or "",
                "target": item_target(info) if info else TARGET_SELF,
                "range": item_range(info) if info else 0,
                "throwable": kind == ITEM_THROW,
                "slot": slot,
                "equipped": bool(slot and worn.get(slot) == item["name"]),
                "damage_text": self.weapon_damage_text(info),
                "ac_text": self.armor_ac_text(info),
                "damaged": item["damaged"],
                # Пустая строка у вещи без мерки И у вещи, которая игроку впору: подпись
                # нужна ровно там, где она объясняет отказ, а «впору тебе» на каждом
                # доспехе была бы шумом.
                "size_text": (f"впору только {mark} — тебе ({mine}) не по мерке"
                              if mark and mark != mine else ""),
            })
        return view

    @staticmethod
    def weapon_damage_text(info):
        """«1d8 рубящий (двумя руками 1d10)» или пустая строка. Подпись оружия.

        Строку собирает сервер, потому что правило универсального хвата (двуручная
        формула действует, пока в другой руке нет щита) — правило, а не форматирование,
        и клиент, пересказавший его своими словами, однажды пересказал бы неверно.
        """
        if not isinstance(info, dict) or item_kind(info) != ITEM_WEAPON:
            return ""
        text = " ".join(part for part in (str(info.get("damage") or ""),
                                          str(info.get("damage_kind") or "")) if part)
        if info.get("versatile"):
            text += f" (двумя руками {info['versatile']})"
        if info.get("ranged"):
            text += f", бьёт на {rules.RANGED_REACH} клеток"
        if info.get("ammo"):
            text += f", нужны {info['ammo']}"
        if info.get("two_handed"):
            text += ", двуручное"
        if info.get("finesse"):
            text += ", фехтовальное"
        return text

    @staticmethod
    def armor_ac_text(info):
        """«КД 16, Ловкость не считается, нужна Сила 13» или пустая строка."""
        if not isinstance(info, dict):
            return ""
        kind = item_kind(info)
        if kind == ITEM_SHIELD:
            bonus = info.get("ac_bonus")
            good = isinstance(bonus, int) and not isinstance(bonus, bool)
            return f"+{bonus if good else 2} к КД, занимает руку"
        if kind != ITEM_ARMOR:
            return ""
        parts = [f"КД {info.get('ac')}"]
        limit = info.get("dex_max")
        if limit is None:
            parts.append("плюс вся Ловкость")
        elif limit:
            parts.append(f"плюс Ловкость не больше +{limit}")
        else:
            parts.append("Ловкость не считается")
        need = info.get("strength")
        if isinstance(need, int) and not isinstance(need, bool):
            parts.append(f"нужна Сила {need}, иначе "
                         f"−{HEAVY_ARMOR_SPEED_PENALTY} клетки скорости")
        return ", ".join(parts)

    async def send_state(self, writer=None):
        """Состояние собирается под каждого получателя, поэтому broadcast здесь не годится."""
        # Рассылка идёт после каждого изменения поля, поэтому здесь же и запоминаем, что
        # противники на нём стояли: концу боя по факту нужен именно этот признак, а
        # проверять его в момент гибели последнего врага уже поздно — он снят с карты.
        self.note_battle_foes()
        for target in ([writer] if writer is not None else list(self.clients)):
            message = {"type": "state", "state": self.state_for(self.clients.get(target, ""))}
            try:
                await self.send(target, message)
            except Exception:
                self.clients.pop(target, None)

    async def send_scene(self, public, private, model):
        """Общий блок всем, личный — только адресату."""
        for target in list(self.clients):
            message = {"type": "scene", "story": public, "model": model,
                       "private": private.get(self.clients[target], "")}
            try:
                await self.send(target, message)
            except Exception:
                self.clients.pop(target, None)

    @staticmethod
    async def close_writer(writer):
        # Разрыв на стороне клиента не должен превращаться в traceback сервера.
        try:
            writer.close()
            await writer.wait_closed()
        except Exception:
            pass

    async def add_client(self, reader, writer):
        name = None
        # Адрес нужен в журнале: при игре по Radmin друзья приходят с виртуальных
        # 26.x.x.x, и «кто из двоих отвалился» иначе видно только по имени, которое
        # игрок может сменить между попытками входа.
        try:
            peer = writer.get_extra_info("peername")
            address = f"{peer[0]}:{peer[1]}" if peer else "?"
        except Exception:
            address = "?"
        try:
            await self.send(writer, {"type": "hello", "message": "Введите имя персонажа:"})
            line = await reader.readline()
            if not line:
                diag.debug(f"{address} отключился до рукопожатия")
                return
            greeting = json.loads(line)
            raw_name = greeting.get("name") if isinstance(greeting, dict) else None
            name = (str(raw_name)[:32].strip() if raw_name else "") or "Игрок"
            diag.info(f"вошёл {name} с {address}, протокол сервера {PROTO_VERSION}")
            diag.count("подключений")
            async with self.lock:
                # Одно имя — одно соединение. Иначе self.actions[name] у двух тёзок
                # затирается: игрок видит «записал действие», а в раунд уходит текст соседа.
                # Вытесняем старое соединение, а не отбиваем новое: при обрыве связи сервер
                # узнаёт о смерти сокета не сразу, и отбивка не пускала бы игрока обратно.
                stale = [old for old, existing in self.clients.items() if existing == name]
                for old in stale:
                    self.clients.pop(old, None)
                    self.displaced.add(old)
                self.clients[writer] = name
                player = self.state["players"].setdefault(name, new_player())
                # ХОСТ: первый вошедший, если его ещё нет. Поле state["host"] читали две
                # команды (/enemy и /trader), а записывать его было НЕКОМУ — в сейве ключа
                # не было вовсе, и обе команды всегда отвечали «может только хост». То
                # есть /enemy был мёртв с самого появления, а торговцев не мог завести
                # никто. Найдено при подготовке дебаг-режима.
                #
                # Первый вошедший, а не «тот, кто на машине сервера»: адрес соединения
                # для этого не годится (при игре по Radmin хост тоже приходит извне),
                # а спрашивать пароль ради настольной игры друзей — лишняя сложность.
                #
                # Запись переживает перезапуск: сейв помнит, кто хост, и порядок входа
                # в следующий раз ничего не меняет. Если хост из сейва больше не в списке
                # игроков (карточку удалили руками), роль переходит вошедшему — иначе
                # хостовые команды остались бы недоступны навсегда.
                current_host = self.state.get("host")
                if not isinstance(current_host, str) or not current_host.strip() \
                        or current_host not in self.state["players"]:
                    self.state["host"] = name
                # Набор на раскладку кидается при входе, если персонаж ещё не сохранял
                # характеристики: окно открывается с готовыми числами, без лишнего круга
                # по сети. Переброс до сохранения — кнопкой окна (/statroll).
                if not player.get("stats") and not player.get("stat_offer"):
                    offer_stats(player)
                save_state(self.state)
            for old in stale:
                # Ввод-вывод вне блокировки: закрытие сокета не должно держать остальных.
                try:
                    await self.send(old, {"type": "error",
                                          "message": f"Твоё подключение под именем «{name}» вытеснено "
                                                     f"новым. Если это не переподключение, "
                                                     f"договоритесь о разных именах."})
                except Exception:
                    pass
                await self.close_writer(old)
            await self.send_state(writer)
            await self.system(f"{name} подключился.")
            # Пределы длины и границы характеристик едут ПОСЛЕ объявления: у рукопожатия
            # есть контракт «состояние, затем system», на который завязаны наборы проверок.
            # Клиент принимает limits в любой момент и пересчитывает окно сам.
            await self.send(writer, LIMITS_MESSAGE)
            while line := await reader.readline():
                try:
                    message = json.loads(line)
                except ValueError:
                    await self.send(writer, {"type": "error", "message": "Не разобрал сообщение."})
                    continue
                if isinstance(message, dict):
                    try:
                        await self.handle(writer, name, message)
                    except (ConnectionError, OSError):
                        raise
                    except Exception as error:
                        # Баг в обработчике не должен выкидывать игрока из игры.
                        print(f"ошибка обработки команды от {name}: {type(error).__name__}: {error}")
                        # С трассировкой в файл: до этапа 33 здесь был только print, и
                        # у собранного сервера он уходил в консоль, которая закрывается
                        # вместе с окном. Строка «Внутренняя ошибка сервера» у игрока
                        # оставалась единственным следом, а по ней не найти ничего.
                        diag.exception(f"обработке команды «{message.get('command')}» от {name}")
                        diag.count("ошибок обработки команд")
                        await self.send(writer, {"type": "error",
                                                 "message": "Внутренняя ошибка сервера, команда не выполнена."})
        except (ConnectionError, OSError):
            pass
        except Exception as error:
            print(f"ошибка в соединении {name or '?'}: {type(error).__name__}: {error}")
            diag.exception(f"соединении {name or '?'}")
            diag.count("ошибок соединения")
        finally:
            self.clients.pop(writer, None)
            # Вытесненное соединение молчит: игрок под этим именем уже в игре,
            # объявлять его отключение значит врать остальным.
            displaced = writer in self.displaced
            diag.info(f"вышел {name or '?'} ({address})"
                      + (", вытеснен новым подключением" if displaced else ""))
            if name and not displaced:
                await self.system(f"{name} отключился.")
            self.displaced.discard(writer)
            await self.close_writer(writer)
            # Уход игрока может оказаться последним, чего ждал стол: раунд без кнопки
            # «Завершить» иначе повис бы до чьей-нибудь новой заявки или ручного /go.
            # Вытеснение сюда не считается: игрок под этим именем остался за столом.
            if not displaced:
                await self.maybe_resolve()

    def pending_names(self):
        """Кто ещё не заявил действие в этом раунде.

        Считаются только ПОДКЛЮЧЁННЫЕ игроки, которые МОГУТ действовать. Оба условия
        обязательны, иначе раунд повис бы навсегда: отключившийся не заявит ничего,
        а лежащему без сознания заявка запрещена правилами.

        Имя берётся из self.clients, а не из state["players"]: в состоянии остаются все,
        кто когда-либо входил, и ушедший месяц назад игрок блокировал бы стол.
        """
        waiting = []
        for name in dict.fromkeys(self.clients.values()):
            if not name or name in self.actions:
                continue
            if can_act(self.state["players"].get(name, {})):
                waiting.append(name)
        return waiting

    async def maybe_resolve(self):
        """Запускает раунд, когда все, кто мог заявиться, заявились.

        Это замена кнопке «Завершить раунд». Раньше раунд начинался только по /go, и это
        был лишний шаг: игроки всё равно жали её сразу, как только отправлял последний.

        Условие ровно одно — пустой список ожидающих при непустых заявках. Кубики,
        спасброски и порядок рассылки не меняются вовсе: вся работа по-прежнему в
        resolve_round, а здесь только решение «пора».

        Молча ничего не делает, если не пора: это фоновая проверка после каждой заявки,
        и объявлять «ещё не все» на весь стол значило бы спамить чат.
        """
        if self.resolving or not self.actions or self.pending_names():
            return
        await self.resolve_round(auto=True)

    async def handle(self, writer, name, message):
        command = str(message.get("command", "")).strip()
        if not command:
            return
        # Каждая команда игрока — в журнал. Это половина разбора живой партии: заявка,
        # на которой раунд повёл себя не так, восстанавливается только отсюда (в сейв
        # уходит текст заявки, но не отбитые команды и не их порядок). Обрезка на 300
        # символов: клиент пределы соблюдает, но верить чужому вводу на слово незачем.
        diag.info(f"← {name}: {command[:300]}")
        if not await self.allowed(writer, name, command):
            return
        if command == "/go":
            await self.resolve_round()
        elif command == "/roll":
            await self.broadcast({"type": "chat", "message": f"{name} бросает d20: {random.randint(1, 20)}"})
        elif command.startswith("/hp "):
            await self.set_health(writer, name, command)
        elif command.partition(" ")[0] == "/aid":
            await self.aid(writer, name, command.partition(" ")[2])
        elif command == "/players":
            await self.send_state(writer)
        elif command.partition(" ")[0] in SHEET_COMMANDS:
            await self.edit_sheet(writer, name, command)
        elif command.partition(" ")[0] == "/cond":
            await self.condition_cmd(writer, name, command.partition(" ")[2])
        elif command == "/sheet":
            await self.send(writer, {"type": "system", "message": self.sheet_report(name)})
        elif command == "/statroll":
            await self.stat_roll(writer, name)
        elif command.partition(" ")[0] == "/stats":
            await self.stats_save(writer, name, command.partition(" ")[2])
        elif command.partition(" ")[0] == "/main":
            await self.main_stats_cmd(writer, name, command.partition(" ")[2])
        elif command.partition(" ")[0] == "/setstat":
            await self.set_stat_cmd(writer, name, command.partition(" ")[2])
        elif command.partition(" ")[0] == "/setmain":
            await self.set_main_cmd(writer, name, command.partition(" ")[2])
        elif command.partition(" ")[0] == "/give":
            await self.give_item(writer, name, command.partition(" ")[2])
        elif command.partition(" ")[0] == "/use":
            await self.use_item(writer, name, command.partition(" ")[2])
        elif command.partition(" ")[0] == "/pass":
            await self.pass_item(writer, name, command.partition(" ")[2])
        elif command.partition(" ")[0] == "/drop":
            await self.drop_item(writer, name, command.partition(" ")[2])
        elif command.partition(" ")[0] == "/buy":
            await self.buy_item(writer, name, command.partition(" ")[2])
        elif command.partition(" ")[0] == "/sell":
            await self.sell_item(writer, name, command.partition(" ")[2])
        elif command == "/shop":
            await self.send(writer, {"type": "system", "message": self.shop_report(name)})
        elif command.partition(" ")[0] == "/trader":
            await self.trader_cmd(writer, name, command.partition(" ")[2])
        elif command == "/traders":
            await self.send(writer, {"type": "system", "message": self.traders_report()})
        elif command.partition(" ")[0] == "/debug":
            await self.debug_cmd(writer, name, command.partition(" ")[2])
        elif command == "/inv":
            await self.send(writer, {"type": "system", "message": self.inventory_report(name)})
        elif command.partition(" ")[0] == "/equip":
            await self.equip_cmd(writer, name, command.partition(" ")[2])
        elif command.partition(" ")[0] == "/unequip":
            await self.unequip_cmd(writer, name, command.partition(" ")[2])
        elif command == "/gear":
            await self.send(writer, {"type": "system", "message": self.gear_report(name)})
        elif command.partition(" ")[0] == "/size":
            await self.size_cmd(writer, name, command.partition(" ")[2])
        elif command.partition(" ")[0] == "/secret":
            text = command.partition(" ")[2].strip()
            if not text:
                await self.send(writer, {"type": "error",
                                         "message": "Формат: /secret ДЕЙСТВИЕ. Итог такого "
                                                    "действия рассказчик сообщит только тебе."})
                return
            self.actions[name] = text
            self.secret.add(name)
            # Наружу, как и для обычной заявки, уходит только факт: сам текст никто не видит.
            await self.system(f"{name} записал тайное действие. {self.waiting_line()}")
            await self.maybe_resolve()
        elif command.partition(" ")[0] == "/know":
            await self.add_fact(writer, name, command.partition(" ")[2])
        elif command == "/knowledge":
            await self.send(writer, {"type": "system", "message": self.knowledge_report(name)})
        elif command.partition(" ")[0] == "/forget":
            await self.forget_fact(writer, name, command.partition(" ")[2])
        elif command.partition(" ")[0] == "/event":
            await self.close_event(writer, name, command.partition(" ")[2])
        elif command == "/events":
            await self.send(writer, {"type": "system", "message": self.events_report()})
        elif command.startswith("/premise"):
            text = command[len("/premise"):].strip()[:600]
            if not text:
                await self.send(writer, {"type": "system",
                                         "message": f"Завязка сейчас: {self.state.get('premise') or 'не задана'}"})
                return
            self.state["premise"] = text
            save_state(self.state)
            await self.system(f"{name} задал завязку приключения.")
            await self.send_state()
        elif command.partition(" ")[0] == "/context":
            await self.send(writer, {"type": "system", "message": self.context_report()})
        elif command.partition(" ")[0] == "/think":
            await self.set_thinking(writer, name, command.partition(" ")[2])
        elif command.partition(" ")[0] == "/difficulty":
            await self.set_difficulty(writer, name, command.partition(" ")[2])
        elif command.partition(" ")[0] in ("/тип", "/type"):
            await self.set_scene_type(writer, name, command.partition(" ")[2])
        elif command.partition(" ")[0] in ("/поселение", "/town"):
            await self.set_town_size(writer, name, command.partition(" ")[2])
        elif command.partition(" ")[0] == "/battle":
            await self.battle_cmd(writer, name, command.partition(" ")[2])
        elif command.partition(" ")[0] == "/enemy":
            await self.enemy_cmd(writer, name, command.partition(" ")[2])
        elif command.partition(" ")[0] == "/attack":
            await self.attack_cmd(writer, name, command.partition(" ")[2])
        elif command.partition(" ")[0] == "/punch":
            await self.punch_cmd(writer, name, command.partition(" ")[2])
        elif command.partition(" ")[0] == "/disengage":
            await self.disengage_cmd(writer, name, command.partition(" ")[2])
        elif command.partition(" ")[0] == "/cast":
            await self.cast_spell_cmd(writer, name, command.partition(" ")[2])
        elif command.partition(" ")[0] == "/xp":
            await self.grant_xp(writer, name, command.partition(" ")[2])
        elif command == "/help":
            await self.send(writer, {"type": "system", "message": HELP_TEXT})
        elif command == "/quit":
            await self.close_writer(writer)
        elif command.startswith("/"):
            # Живой сейв: «/gevigear» вместо «/give» ушёл рассказчику как действие,
            # и он «сломал» зелье, которого механически не было. Слеш — это явное намерение
            # отдать команду; несостоявшаяся команда обязана вернуться ошибкой с подсказкой,
            # а не превращаться в художественное действие с чужими последствиями.
            hint = nearest_commands(command.partition(" ")[0])
            extra = f" Похожие команды: {', '.join(hint)}." if hint else ""
            await self.send(writer, {"type": "error",
                                     "message": f"Не знаю команду «{command.partition(' ')[0]}»."
                                                f"{extra} Весь список: /help."})
            return
        else:
            self.actions[name] = command
            await self.system(f"{name} записал действие. {self.waiting_line()}")
            # Раунд запускается САМ, когда заявились все, кто мог. Проверка идёт после
            # объявления: игрок должен увидеть, что его заявка принята, даже если сцена
            # начнёт генерироваться в ту же секунду.
            await self.maybe_resolve()

    def waiting_line(self):
        """«Ждём: Борис» или «Раунд пошёл.» — хвост объявления о принятой заявке.

        Нужен, потому что без кнопки «Завершить раунд» игрок иначе не понимает, чего ждёт
        стол: раньше ответом было «жми /go», теперь — «ждём вот этих людей».

        Пока идёт разрешение (resolving), ответ ДРУГОЙ, и это исправление этапа 27. Живая
        партия написала три сообщения в замерший раунд и на каждое получила «Раунд пошёл» —
        то есть игра уверяла, что всё в порядке, ровно когда всё стояло. Формально фраза
        была верна (ожидающих нет), но отвечала она не на тот вопрос: заявка уехала в
        СЛЕДУЮЩИЙ раунд, а текущий ещё пишется.
        """
        if self.resolving:
            return "Рассказчик ещё описывает предыдущий раунд, заявка пойдёт в следующий."
        waiting = self.pending_names()
        if not waiting:
            return "Раунд пошёл."
        return "Ждём: " + ", ".join(waiting) + ". Раунд начнётся сам или по /go."

    def _difficulty_dc(self):
        """Порог успеха d20 по текущей сложности. Один метод на все проверки: спасброски,
        помощь и будущие виды обязаны читать порог ОТСЮДА, иначе уровни разъедутся —
        и на «высокой» кто-то продолжит проходить с десяткой."""
        word = str(self.state.get("difficulty") or "").strip().lower().replace("ё", "е")
        return int(rules.DIFFICULTIES.get(word, rules.DEATH_SAVE_DC))

    async def set_thinking(self, writer, name, argument):
        """/think ЧИСЛО — установить thinking-бюджет модели.

        Больше размышлений = точнее тактика и геометрия на карте, но дороже по токенам.
        Ноль означает не «выключить», а «решай по задаче»: в бою тогда действует
        BATTLE_THINKING_BUDGET, вне боя — PEACE_THINKING_BUDGET, при построении поля —
        MAP_THINKING_BUDGET (там задача другого рода: спроектировать место целиком).
        Отдельного «выключить насовсем» нет намеренно: на карте без размышлений модель
        считает дистанции хуже, а вне боя размышления почти ничего не стоят.

        Число — потолок, а не заказ: по замеру при 512 модель тратила ~120 токенов мыслей,
        при 1024 — ~940. Ставить меньше 512 смысла нет, это почти ноль.

        Ручной потолок НЕ распространяется на построение поля: хост задаёт его для прозы,
        а урезать проектирование карты до 512 значило бы вернуть пустые поля, из-за которых
        MAP_THINKING_BUDGET и появился.
        """
        word = argument.strip()
        if not word.lstrip("-").isdigit():
            await self.send(writer, {"type": "error",
                                     "message": "Формат: /think ЧИСЛО "
                                                "(0 = по типу сцены, 512, 1024, 2048)."})
            return
        budget = max(0, int(word))
        self.state["thinking_budget"] = budget
        save_state(self.state)
        label = (f"по типу сцены (в бою {BATTLE_THINKING_BUDGET}, "
                 f"вне боя {PEACE_THINKING_BUDGET})" if budget == 0
                 else f"потолок {budget}")
        await self.system(f"{name} установил рассуждения: {label}. "
                          f"Построение поля боя думает {MAP_THINKING_BUDGET} независимо.")
        await self.send_state()

    async def set_difficulty(self, writer, name, argument):
        """/difficulty НИЗКАЯ|СРЕДНЯЯ|ВЫСОКАЯ — порог успеха d20 для всей партии.

        Меняется одним игроком намеренно: проект доверяет столу (/hp тоже доступен всем),
        а делить игроков на хоста и подчинённых в интерфейсе нечем. Сложность живёт
        в состоянии, то есть переживает перезапуск и действует на все проверки кода:
        спасброски от смерти, /aid, будущие виды.
        """
        word = " ".join(argument.split()).lower().replace("ё", "е")
        if not word:
            current = self.state.get("difficulty")
            await self.send(writer, {"type": "system",
                                     "message": f"Сложность сейчас: {current} "
                                                f"(проверки с {self._difficulty_dc()}+). "
                                                f"Варианты: низкая, средняя, высокая."})
            return
        if word not in rules.DIFFICULTIES:
            await self.send(writer, {"type": "error",
                                     "message": f"Не знаю сложность «{argument}». "
                                                f"Варианты: низкая (7+), средняя (10+), "
                                                f"высокая (14+)."})
            return
        if word == self.state.get("difficulty"):
            await self.send(writer, {"type": "system",
                                     "message": f"Сложность уже {word}."})
            return
        self.state["difficulty"] = word
        save_state(self.state)
        await self.system(f"{name} установил сложность «{word}»: "
                          f"проверки d20 проходят с {rules.DIFFICULTIES[word]}+. "
                          f"Спасброски от смерти тоже.")
        await self.send_state()

    async def set_scene_type(self, writer, name, argument):
        """/тип ТИП — ручное переопределение типа события. Аварийный люк.

        Штатно тип помечает сама модель маркером ### ТИП:, и сервер его признаёт. Команда
        нужна на случай, когда модель застряла в чужом типе (пишет боевые сцены после
        конца боя) — тогда хост перекручивает вручную, не дожидаясь следующей разметки.
        """
        word = " ".join(argument.split())
        canonical = correct_scene_type(word) if word else None
        if not word:
            current = self.state.get("scene_type")
            await self.send(writer, {"type": "system",
                                     "message": f"Тип сцены сейчас: {current}. "
                                                f"Варианты: {', '.join(SCENE_TYPES)}. "
                                                f"Модель обычно ставит его сама."})
            return
        if canonical is None:
            await self.send(writer, {"type": "error",
                                     "message": f"Не знаю тип «{word}». "
                                                f"Варианты: {', '.join(SCENE_TYPES)}."})
            return
        if canonical == self.state.get("scene_type"):
            await self.send(writer, {"type": "system",
                                     "message": f"Тип сцены уже «{canonical}»."})
            return
        self.state["scene_type"] = canonical
        save_state(self.state)
        await self.system(f"{name} установил тип сцены: {canonical}.")
        await self.send_state()

    async def set_town_size(self, writer, name, argument):
        """/поселение СЛОВО — размер поселения вручную. Аварийный люк, как /тип.

        Штатно размер называет модель меткой РАЗМЕР, и сервер его признаёт. Команда нужна
        затем же, зачем /тип: метка появилась позже игры, и в уже начатой партии рассказчик
        может её не написать ни разу, а от размера зависит богатство полок лавок. Хост
        поэтому вправе сказать прямо: «это деревня».

        Уже открытые лавки НЕ перекладываются, и это не лень. Полка раскладывается один раз,
        при создании лавки (stock_trade), а дальше склад — ПАМЯТЬ: в нём лежат следы покупок
        игрока и завозов по времени. Пересборка полки по новому размеру стёрла бы эту память
        и вернула бы проданный меч. Размер действует на лавки, открытые ПОСЛЕ него.
        """
        word = " ".join(argument.split())
        if not word:
            current = self.state.get("town")
            known = f"«{current}»" if current else "не назван (считается городком)"
            await self.send(writer, {"type": "system",
                                     "message": f"Размер поселения: {known}. "
                                                f"Варианты: {', '.join(TOWNS)}. "
                                                f"На полке лавки до "
                                                f"{town_stock_limit(current)} позиций. "
                                                f"Обычно размер ставит рассказчик."})
            return
        canonical = town_size(word)
        self.state["town"] = canonical
        save_state(self.state)
        await self.system(f"{name} назвал поселение: {canonical}. Новые лавки держат "
                          f"до {town_stock_limit(canonical)} позиций; уже открытые "
                          f"остаются как есть.")
        await self.send_state()

    def player_spots(self, battle=None):
        """Клетки игроков на поле. Нужны, чтобы судить «ближе» и «дальше» от отряда."""
        battle = battle if battle is not None else (self.state.get("battle") or {})
        return [list(unit["pos"]) for unit in (battle.get("units") or {}).values()
                if unit.get("is_player") and isinstance(unit.get("pos"), (list, tuple))
                and len(unit["pos"]) >= 2]

    def apply_enemy_moves(self, moves):
        """Применяет перемещения врагов из блока ХОД. Возвращает (применённые, отбитые).

        Двигать можно ТОЛЬКО неигрока: право переставлять фигуры игроков остаётся за
        самими игроками (/battle move). Это тот же инвариант, что для здоровья и кубов:
        модель ПРЕДЛАГАЕТ ход, а КОД решает, законен ли он. Проверка дистанции и стен —
        через validate_move, тем же аппаратом, что и ход игрока: один источник геометрии.

        Применяется только на ГОТОВОМ поле (battle.ready): на недостроенном юнитов ещё
        нет, а координаты в блоке ХОД относились бы к несуществующей сетке.

        Ход врага считается ОТ его текущей позиции (origin не передаём): у врага нет
        якоря начала раунда, как у игрока, примеряющего клетки, — он ходит один раз.

        ХОДЫ ПРИМЕНЯЮТСЯ ПРОХОДАМИ, а не одним списком сверху вниз. Причина — жалоба
        живой партии: за запрос сдвигался один враг. Отряд врагов стоит колонной
        (`Прислужник` [6,4], `Прислужник 2` [6,5], `Прислужник 3` [6,9]), и модель
        честно двигает их строем: первый идёт в клетку, второй — в ту, которую первый
        только что освободил. При проходе сверху вниз это работает лишь тогда, когда
        модель угадала порядок строк; в обратном порядке второй получал «клетка занята»
        и оставался стоять. Поэтому отказ ИМЕННО по занятости откладывается и пробуется
        снова, пока очередной проход хоть что-то двигает. Остальные отказы (стена, далеко,
        игрок, нет юнита) окончательны — повтор их не изменит.

        Имя сопоставляется через enemy_unit_name: модель пишет «Прислужник2» там, где на
        карте стоит «Прислужник 2», и терять из-за пробела целый ход противника незачем.
        Сопоставление идёт только с НЕигроками, иначе опечатка в имени врага могла бы
        указать на фигуру игрока.

        ТЁЗКИ (этап 26): каждое опознанное имя ЗАНИМАЕТСЯ и больше не предлагается. Модель
        зовёт всех трёх «Гоблин», потому что в прозе они и есть три гоблина, а на карте
        код развёл их номерами. Раньше вторая и третья строки указывали на того же первого
        юнита, и отбрасывались как повтор — жалоба живой партии «сходил только один гоблин
        из троих». Теперь повтор достаётся следующему свободному тёзке; когда свободных
        не осталось, ход отбивается честной причиной, а не молча.

        НАМЕРЕНИЯ (этап 20) складываются в self.enemy_intents: {имя: (намерение, настроение)}.
        Они не возвращаются вместе с ходами намеренно — форма (имя, клетка) сверяется
        золотыми наборами этапа 19в, а намерение нужно другому месту (логу и прозе).
        Каждое сверяется с фактическим шагом через state.verify_intent: слово от модели
        против координат от кода, и при расхождении правится слово.
        """
        battle = self.state.get("battle") or {}
        self.enemy_intents = {}
        # Позиции врагов ДО хода нужны провоцированным атакам (этап 21): без них
        # «ушёл из-под меча» не отличить от «стоял на месте». Пишется здесь, потому что
        # это единственное место, где враги двигаются.
        self.enemy_before = {}
        if not (battle.get("active") and battle.get("ready")):
            return [], []
        units = battle.get("units") or {}
        for unit_name, unit in units.items():
            if isinstance(unit, dict) and not unit.get("is_player"):
                self.enemy_before[unit_name] = list((unit.get("pos") or [])[:2])
        applied, rejected = [], []
        pending = []
        # Намерения и позиции ДО хода: слово сверяется с шагом, а шаг виден только
        # по сравнению «откуда» и «куда».
        wanted = {}
        before = {}
        targets = self.player_spots(battle)
        # Кому ход уже назначен: тёзка, названный второй раз, достаётся следующей фигурке.
        claimed = set()
        for move in moves or []:
            raw_name = move.get("name")
            pos = move.get("pos")
            if not isinstance(pos, (list, tuple)) or len(pos) < 2:
                rejected.append((raw_name, "нет клетки"))
                continue
            name = enemy_unit_name(units, raw_name, claimed)
            unit = units.get(name) if name else None
            if not isinstance(unit, dict):
                # Юнита нет вовсе, либо написанное имя указало на игрока — фигуры
                # игроков модель не двигает, их переставляют сами игроки. Либо все тёзки
                # с таким именем уже сходили: четвёртая строка «Гоблин» при трёх гоблинах
                # на карте — это лишний ход, а не четвёртый противник.
                rejected.append((raw_name, "нет такого врага на карте"
                                 if not claimed else
                                 "нет такого врага на карте или все тёзки уже сходили"))
                continue
            claimed.add(name)
            traits = move.get("traits")
            wanted[name] = (enemy_intent(traits), enemy_mood(traits))
            before[name] = list(unit.get("pos") or [])
            target = [int(pos[0]), int(pos[1])]
            if target == list(unit.get("pos") or []):
                # Остался на месте — законно, но применять нечего. Промпт просит строку
                # на каждого врага, поэтому «стоит где стоял» — обычный ответ, не ошибка.
                continue
            pending.append((name, target))
        # Проходы: каждый повторяет только те ходы, что упёрлись в занятую клетку.
        # Цикл конечен по построению — проход без единого применения прекращает его.
        while pending:
            blocked = []
            moved_this_pass = False
            for name, target in pending:
                ok, reason = validate_move(battle, name, target)
                if ok:
                    apply_move(battle, name, target)
                    applied.append((name, target))
                    moved_this_pass = True
                elif reason == MOVE_CELL_TAKEN:
                    blocked.append((name, target))
                else:
                    rejected.append((name, reason))
            if not moved_this_pass:
                # Ни один из оставшихся не сдвинулся: дальше повторять нечего.
                rejected.extend((name, MOVE_CELL_TAKEN) for name, _cell in blocked)
                break
            pending = blocked
        # Сверка намерения с фактом. Делается ПОСЛЕ всех проходов: до них неизвестно,
        # сдвинулся ли враг вообще — отбитый ход означает, что слово «сближается»
        # относится к шагу, которого не было.
        for name, (intent, mood) in wanted.items():
            unit = units.get(name) or {}
            after = list(unit.get("pos") or [])
            self.enemy_intents[name] = (
                verify_intent(intent, before.get(name), after, targets), mood)
        return applied, rejected

    def roll_battle_initiative(self, battle):
        """Кидает групповую инициативу для этого боя. Возвращает разложенный отчёт.

        Сторона игроков — те, кто РЕАЛЬНО встал на карту: имена берутся из units, а не
        из всех карточек. Иначе игрок, вошедший в лобби и не участвующий в бою, менял бы
        среднюю Ловкость отряда — и, значит, порядок ходов в схватке, где его нет.

        Арифметика и хранение — в state.roll_initiative, кубик — в rules: здесь только
        выбор стороны, потому что о том, кто стоит на поле, знает сервер.
        """
        party = [name for name, unit in (battle.get("units") or {}).items()
                 if unit.get("is_player")]
        return roll_initiative(battle, self.state.get("players") or {}, party)

    @staticmethod
    def initiative_phrase(report):
        """Одна фраза про бросок инициативы: числа и кто первый.

        Числа показываются игрокам намеренно, как у спасбросков: порядок ходов — решение
        кода, и оно должно быть проверяемым, а не «игра сказала». Формулировка одна на
        объявление и журнал, поэтому она собирается здесь, а не на местах.
        """
        party = report[SIDE_PLAYERS]
        foes = report[SIDE_ENEMIES]
        who = "Отряд" if report["first"] == SIDE_PLAYERS else "Противники"
        return (f"Инициатива: отряд d20={party['roll']}{party['mod']:+d} "
                f"= {party['total']}, противники d20={foes['roll']}{foes['mod']:+d} "
                f"= {foes['total']}. {who} действует первым.")

    def intent_mark(self, unit_name):
        """« (отступает, спокоен)» для лога, или пустая строка.

        Намерение уже сверено с фактическим шагом в apply_enemy_moves, поэтому здесь
        только печать. Идёт в лог рядом с клеткой, а не отдельным каналом: тот, кто
        пишет прозу, должен прочитать манёвр и его смысл в одном месте, иначе снова
        начнёт домысливать — «отступил» превратится в «убежал в панике».
        """
        pair = self.enemy_intents.get(unit_name)
        return f" ({pair[0]}, {pair[1]})" if pair else ""

    def wound_mark(self, unit_name):
        """«, тяжело ранен» для лога, или пустая строка. Состояние врага СЛОВОМ.

        Чисел здоровья врага в логе нет намеренно: лог читают обе модели, а hp и КД
        противника им не показывают с шага 2 боевой базы — эти числа ведёт код, и
        ссылаться на них модели незачем. Слово при этом нужно: без него рассказчик пишет
        «гоблин бодро налетает» про того, в ком осталась единица.
        """
        unit = ((self.state.get("battle") or {}).get("units") or {}).get(unit_name)
        word = unit_wound_word(unit) if isinstance(unit, dict) else ""
        return f", {unit_name} {word}" if word else ""

    def battle_model(self):
        """Имя модели для боевых запросов: тактик и построение поля.

        Настройка `battle_model` (secrets.json / DND_BATTLE_MODEL) по умолчанию ставит
        3.5 flash lite — решение пользователя по внешнему замеру (100/100 против 97/100
        у основной). Пустая настройка означает «та же, что основная», поэтому здесь
        просто возврат к self.model, а не отдельная ветка на вызовах.
        """
        return getattr(self.settings, "battle_model", "") or self.model

    def log_battle(self, text, replace_prefix=None):
        """Кладёт строку в лог боя текущего раунда. Пишется ТОЛЬКО во время боя.

        Отдельно от remember_mechanics, потому что у двух списков разный срок жизни:
        mechanics стирается в конце раунда (иначе рассказчику пересказывались бы одни и
        те же броски), а лог живёт всю схватку и служит памятью о ней. Часто одно и то же
        событие идёт в оба: как факт «этого раунда» и как строка истории боя.

        Проверка активности здесь, а не на местах: вызовов много, и забыть её в одном
        из них означало бы лог, который растёт в мирной сцене.
        """
        if not (self.state.get("battle") or {}).get("active"):
            return
        log_battle_line(self.state, self.state.get("round"), text,
                        replace_prefix=replace_prefix)

    def remember_mechanics(self, text):
        """Кладёт факт для промпта следующей генерации, с предохранителем по числу строк.

        Живёт в состоянии, а не в памяти сервера: перезапуск не должен терять броски,
        которые игроки уже увидели, иначе сцена после перезапуска разошлась бы с чатом.
        Обрезка и вытеснение старого — в state.clean_mechanics, чтобы предел был один.

        Сохраняет сразу. Иначе пришлось бы помнить про сейв в четырёх местах, откуда
        объявляется здоровье, и одно из них наверняка забылось бы: объявление уходит
        игрокам ПОСЛЕ save_state, потому что рассылка идёт вне блокировки.
        """
        self.state["mechanics"] = clean_mechanics(list(self.state.get("mechanics") or []) + [text])
        save_state(self.state)

    async def allowed(self, writer, name, command):
        """Может ли этот игрок сейчас отдать эту команду. Отказ уже отправлен.

        Единственный отказ игроку во всём проекте, который является ЧАСТЬЮ ПРАВИЛ,
        а не сбоем механики: персонаж без сознания не действует. Поэтому он идёт игроку
        в чат с объяснением, а не хосту в консоль, как отказы по предметам, — игрок
        должен понимать, что происходит и чего ждать.
        """
        player = self.state["players"].get(name)
        if player is None or can_act(player):
            return True
        keyword = command.partition(" ")[0]
        if keyword in UNCONSCIOUS_ALLOWED:
            return True
        await self.send(writer, {"type": "error", "message": self.unconscious_refusal(name, player)})
        return False

    @staticmethod
    def unconscious_refusal(name, player):
        """Почему заявка не принята и что теперь будет. Второе важнее первого."""
        state = state_of(player)
        if state == DEAD:
            return (f"{name} мёртв и больше не действует. Поднять персонажа может только "
                    f"хост командой /hp ИМЯ ЧИСЛО.")
        return (f"{name} при смерти и без сознания — действовать нельзя. Каждый раунд "
                f"идёт спасброск от смерти: три успеха поднимают на ноги, три провала "
                f"убивают. Товарищ может помочь командой /aid {name}.")

    async def set_health(self, writer, name, command):
        """/hp ИМЯ ЧИСЛО — право хоста, работает ВСЕГДА и перекрывает любое состояние.

        Включая смерть: человек за столом должен иметь возможность поднять персонажа
        руками, иначе механика оказывается сильнее людей. Поэтому trusted=True снимает
        и запрет менять мёртвого, и предел на размер дельты.

        Абсолютное значение уходит в state.set_hp, который пересчитывает его в дельту
        и зовёт apply_hp. Прямая запись в player["hp"] запрещена структурно (тест разбирает
        исходники через ast): иначе одна команда обходила бы всю машину состояний.
        """
        parts = command.split()
        if len(parts) != 3 or not parts[2].lstrip("-+").isdigit():
            await self.send(writer, {"type": "error",
                                     "message": "Формат: /hp ИМЯ ЧИСЛО, например /hp Аня 7. "
                                                "Работает всегда, даже для мёртвого."})
            return
        target = parts[1]
        player = self.state["players"].get(target)
        if player is None:
            known = ", ".join(self.state["players"]) or "никого"
            await self.send(writer, {"type": "error",
                                     "message": f"Игрока «{target}» нет в списке. Есть: {known}."})
            return
        result = set_hp(player, int(parts[2]))
        if not result["ok"]:
            await self.send(writer, {"type": "error",
                                     "message": self.hp_refusal(target, result)})
            return
        save_state(self.state)
        await self.announce_hp(target, result, source="host", actor=name)
        await self.send_state()
        # /hp меняет СПИСОК ожидающих: уложенный больше не заявится, и если он был
        # последним, кого ждал стол, раунд должен пойти сам. Обратный случай безопасен —
        # поднятый добавляется в ожидающих, и maybe_resolve просто ничего не сделает.
        await self.maybe_resolve()

    async def aid(self, writer, name, argument):
        """/aid ИМЯ — попытка стабилизировать умирающего товарища.

        Команда, а не свободный текст, потому что бросок делает КОД. Свободная заявка
        «пытаюсь помочь Ане» ушла бы рассказчику, и он описал бы исход сам — то есть решил
        бы за игру, выжил персонаж или нет.

        Бросок идёт через rules.aid_check — тот же check, где живёт modifier. С этапа 10
        она читает карточку помогающего: Мудрость плюс бонус мастерства за основную
        характеристику класса (у жреца это МДР — он помогает лучше). Карточка передаётся
        вместо имени именно поэтому: из строки характеристику не достать, а rules про
        список игроков знать не должен.


        Провал попытку не сжигает: в следующем раунде можно попробовать снова. Это честнее,
        чем в правилах (там действие тратится), и осознанно: раундов до смерти всего три,
        и отбирать у отряда попытку из-за одного кубика значит превращать помощь в лотерею.
        """
        argument = " ".join(argument.split())
        if not argument:
            dying = [who for who, player in self.state["players"].items()
                     if state_of(player) == DYING]
            hint = ", ".join(dying) if dying else "сейчас никто не при смерти"
            await self.send(writer, {"type": "error",
                                     "message": f"Формат: /aid ИМЯ. При смерти: {hint}."})
            return
        target = argument if argument in self.state["players"] else None
        if target is None:
            known = ", ".join(self.state["players"]) or "никого"
            await self.send(writer, {"type": "error",
                                     "message": f"Игрока «{argument}» нет в списке. Есть: {known}."})
            return
        player = self.state["players"][target]
        if state_of(player) != DYING:
            await self.send(writer, {"type": "error",
                                     "message": f"{target} не при смерти, помогать нечему "
                                                f"({condition_line(player) or 'жив и в сознании'})."})
            return
        if not can_act(self.state["players"].get(name, {})):
            # Лежащий не помогает лежащему. Проверка здесь, а не в allowed: /aid должен
            # остаться в списке разрешённого для живых, а этот отказ объясняет причину.
            await self.send(writer, {"type": "error",
                                     "message": f"{name} сам без сознания и помочь не может."})
            return
        check = rules.aid_check(self.state["players"][name], dc=self._difficulty_dc())
        if check["ok"]:
            result = stabilize(player)
            save_state(self.state)
            await self.announce_hp(target, result, source="aid", actor=name, check=check)
        else:
            # Провал тоже объявляется: отряд должен видеть, что попытка была и что она
            # не удалась, иначе следующий раунд начнётся с вопроса «а ты помог или нет».
            await self.broadcast({"type": "hp", "name": target, "delta": 0,
                                  "hp": player.get("hp", 0), "max_hp": player.get("max_hp", 1),
                                  "state": state_of(player), "was_state": state_of(player),
                                  "successes": player.get("death_successes", 0),
                                  "failures": player.get("death_failures", 0),
                                  "source": "aid", "actor": name, "roll": check["roll"],
                                  "message": f"Помощь, {target}: {name} бросает "
                                             f"{self.roll_text(check)} против {check['dc']} — "
                                             f"не удалось, можно попробовать снова."})
            self.remember_mechanics(f"{name} пытался стабилизировать {target} и не смог "
                                    f"(бросок {self.roll_text(check)} против {check['dc']}).")
        await self.send_state()

    def hp_refusal(self, target, result):
        """Фраза отказа по коду причины. Коды приходят из state, формулировки живут здесь."""
        reason = result.get("reason")
        if reason == HP_DEAD:
            return f"{target} мёртв, изменить его здоровье может только хост через /hp."
        if reason == HP_TOO_BIG:
            return (f"дельта {result.get('delta'):+d} больше максимума здоровья "
                    f"{result.get('max_hp')} — это не урон, а сбой, применять нельзя.")
        if reason == HP_NO_CHANGE:
            return f"здоровье {target} не изменилось."
        if reason == HP_NOT_DYING:
            return f"{target} не при смерти, спасброски ему не нужны."
        # Новый код причины не должен превращаться в тихое «ничего не произошло».
        return f"изменить здоровье {target} не получилось ({reason})."

    @staticmethod
    def roll_text(check):
        """«d20=7» или «d20=7+3=10», когда модификатор ненулевой.

        Игрок должен видеть, откуда взялся итог: молчаливый скачок броска выглядел бы
        как ошибка. Пока у всех персонажей бонуса нет, строка остаётся прежней, поэтому
        старые проверки на подстроку «d20=» не ломаются.
        """
        roll = (check or {}).get("roll")
        bonus = (check or {}).get("modifier") or 0
        return f"d20={roll}" if not bonus else f"d20={roll}+{bonus}={(check or {}).get('total')}"

    @staticmethod
    def hp_line(name, result, source="scene", actor="", check=None):
        """Готовая фраза об изменении здоровья. Одна на все источники.

        Строка собирается здесь, а не в клиенте, ровно по той же причине, что и у предметов:
        в интерфейс уйдёт структура, а разбирать фразу обратно на части не придётся.

        Имя всегда стоит в ИМЕНИТЕЛЬНОМ падеже, поэтому фразы построены через двоеточие,
        а не «Борис стабилизирует Аню». Склонять ники нечем: их придумывают игроки, и
        «Борис стабилизирует Аня» читалось бы как сбой программы. Двоеточие некрасивее,
        но верно для любого имени, включая нерусские.
        """
        delta, hp, max_hp = result["delta"], result["hp"], result["max_hp"]
        state, was_state = result["state"], result["was_state"]
        if source == "save":
            mark = {rules.CRIT_SUCCESS: " — натуральная 20!",
                    rules.CRIT_FAIL: " — натуральная 1, это два провала!"}
            head = (f"Спасброск от смерти, {name}: d20={result.get('roll')} "
                    f"против {result.get('dc') or rules.DEATH_SAVE_DC}"
                    f"{mark.get(result.get('roll'), '')}")
        elif source == "aid":
            head = f"Помощь, {name}: {actor} бросает {GameServer.roll_text(check)} " \
                   f"против {(check or {}).get('dc')} — успех"
        elif source == "host":
            head = f"{actor} задаёт здоровье, {name}: {hp}/{max_hp}"
        elif source == "attack" and delta < 0:
            # Имя нападавшего в строке обязательно: эта же фраза уходит в промпт, и без
            # неё рассказчик знает, что кого-то ранили, но не знает кто — и додумывает.
            head = f"{actor} попал по {name}: {abs(delta)} урона"
        elif delta < 0:
            # «Урон», а не «получает N HP»: второе читается как прибавка здоровья.
            head = f"{name} получает {abs(delta)} урона"
        elif delta > 0:
            head = f"{name} восстанавливает {delta} HP"
        else:
            head = name
        parts = [head]
        if source != "host":
            parts.append(f"{hp}/{max_hp} HP")
        # Переход состояния — главное в сообщении, поэтому он в конце, где взгляд
        # останавливается, и словами, а не кодом.
        if state != was_state:
            parts.append({DYING: "падает при смерти, без сознания",
                          DEAD: "МЁРТВ",
                          "alive": "снова в сознании"}.get(state, state))
        elif state == DYING:
            parts.append(f"успехов {result['successes']} из {rules.DEATH_SAVES_NEEDED}, "
                         f"провалов {result['failures']} из {rules.DEATH_FAILS_NEEDED}")
        if result.get("auto_fail"):
            # Удар по лежащему — автоматический провал, отдельного броска не будет.
            # Без этой строки игрок не поймёт, почему счётчик провалов вырос без кубика.
            parts.append("удар по лежащему — автоматический провал спасброска")
        return ", ".join(parts) + "."

    async def announce_hp(self, name, result, source="scene", actor="", check=None,
                          mechanics_text=None):
        """Рассылает изменение здоровья отдельным типом сообщения, как items на этапе 8.

        И готовая строка в message, и структура: имя, дельта, текущие ХП, состояние, бросок.
        Объявляется КАЖДОЕ изменение и КАЖДЫЙ переход состояния — иначе код тихо применяет
        чужое решение, и это должно быть видно, иначе бред заметят через час. Для здоровья
        это критичнее, чем для сумки: лишний факел не убивает.

        mechanics_text — замена строки, которая уходит в промпт. Нужна для источников,
        где дословная фраза провоцирует модель на повтор (зелье: «восстанавливает 3 HP»
        читалось как просьба добавить те же 3 HP блоком ХП).
        """
        message = {"type": "hp", "name": name, "delta": result["delta"],
                   "hp": result["hp"], "max_hp": result["max_hp"],
                   "state": result["state"], "was_state": result["was_state"],
                   "successes": result["successes"], "failures": result["failures"],
                   "auto_fail": bool(result.get("auto_fail")),
                   "roll": result.get("roll") if source != "aid" else (check or {}).get("roll"),
                   "source": source, "actor": actor,
                   "message": self.hp_line(name, result, source, actor, check)}
        await self.broadcast(message)
        # Та же фраза уходит в промпт следующей генерации: одна формулировка на игрока
        # и на рассказчика, поэтому сцена не может разойтись с числами.
        #
        # Но НЕ всякая: урон от самого рассказчика он уже описал словами в этой же сцене,
        # и пересказывать ему «Аня получает 3 HP» на следующем раунде значило бы положить
        # рядом текст, который просит скопировать, — ровно та болезнь, которую этап 7
        # вылечил удалением опоры из промпта сжатия. Из сцены запоминаем только ПЕРЕХОД
        # состояния: то, что персонаж упал при смерти, модель сама не решала и знать
        # об этом обязана.
        if source != "scene" or result["state"] != result["was_state"]:
            self.remember_mechanics(mechanics_text or message["message"])
        # В лог боя идёт то, что случилось С ИГРОКОМ по чужой воле: удар врага и любой
        # переход состояния (упал при смерти, поднялся, умер). Лечение зельем и правка
        # хоста — не события схватки, и рассказывать о них как о ходе боя незачем.
        #
        # Строка та же, что уехала игрокам: удар врага записывается ОДИН раз и здесь,
        # а не в enemy_attacks, иначе в логе появились бы два описания одного удара.
        if source == "attack" or result["state"] != result["was_state"]:
            self.log_battle(message["message"])

    async def edit_sheet(self, writer, name, command):
        """Правка своей карточки: /desc, /traits, /skills. Без аргумента показывает текущее."""
        keyword, _, text = command.partition(" ")
        field, label = SHEET_COMMANDS[keyword]
        player = self.state["players"].get(name)
        if player is None:
            await self.send(writer, {"type": "error", "message": "Тебя нет в списке игроков."})
            return
        text = " ".join(text.split())[:PLAYER_TEXT_LIMITS[field]]
        if not text:
            await self.send(writer, {"type": "system",
                                     "message": f"{label} сейчас: {player.get(field) or 'не задано'}"})
            return
        player[field] = text
        # При смене класса выдаём стартовые заклинания профиля, если их ещё нет:
        # волшебник получает Свет/Снаряд/Щит, воин — ничего (приёмы позже).
        if field == "class_name":
            profile = class_profile(text)
            if profile.get("spells") and not player.get("spells"):
                player["spells"] = list(profile["spells"])
        save_state(self.state)
        await self.send(writer, {"type": "system", "message": f"{label} обновлено."})
        # Карточки публичны и лежат в state, поэтому рассылки состояния достаточно.
        # Отдельного объявления не делаем: на старте игры это девять сообщений подряд.
        await self.send_state()

    def sheet_report(self, name):
        player = self.state["players"].get(name)
        if not player:
            return "Тебя нет в списке игроков."
        health = f"{name}: {player.get('hp')}/{player.get('max_hp')} HP"
        dying = condition_line(player)
        lines = [f"{health} — {dying}" if dying else health]
        for keyword, (field, label) in SHEET_COMMANDS.items():
            lines.append(f"{label}: {player.get(field) or f'не задано, задай через {keyword} ТЕКСТ'}")
        lines.append(f"Состояние: {conditions_line(player) or 'ничего не висит'}")
        stats = stats_line(player)
        if stats:
            lines.append(f"Характеристики: {stats}")
            mains = ", ".join(rules.STAT_TITLES.get(code, code)
                              for code in player.get("main_stats") or [])
            if mains:
                lines.append(f"Основные характеристики: {mains} — к ним идёт бонус "
                             f"мастерства +{rules.PROFICIENCY_BONUS}")
        elif player.get("stat_offer"):
            offer = ", ".join(str(value) for value in sorted(player["stat_offer"], reverse=True))
            lines.append(f"Характеристики не разложены. Предложено: {offer}. "
                         f"Окно персонажа или /stats СИЛ=12 ЛОВ=16 …")
        else:
            lines.append("Характеристики ещё не брошены: перезаход или /statroll.")
        lines.append(f"При себе: {inventory_line(player) or 'пусто'}")
        return "\n".join(lines)

    async def stat_roll(self, writer, name):
        """Переброс набора на раскладку. Разрешён только до сохранения характеристик.

        Кнопку окна обслуживает та же команда: кнопки всегда остаются транспортом,
        игрок их не набирает. Счётчика попыток нет по решению пользователя — пока набор
        не заперт, переброс бесплатен; после сохранения числа правит только хост.
        """
        player = self.state["players"].get(name)
        if player is None:
            await self.send(writer, {"type": "error", "message": "Тебя нет в списке игроков."})
            return
        if stats_line(player):
            await self.send(writer, {"type": "error",
                                     "message": "Характеристики уже сохранены. Меняет их только "
                                                f"хост: /setstat ИМЯ КОД ЧИСЛО."})
            return
        offer = offer_stats(player)
        save_state(self.state)
        shown = ", ".join(str(value) for value in sorted(offer, reverse=True))
        await self.send(writer, {"type": "system",
                                 "message": f"Новый набор: {shown}. Разложи значения по шести "
                                            f"характеристикам и сохрани."})
        await self.send_state()

    @staticmethod
    def parse_layout(argument):
        """«СИЛ=12 ЛОВ=16 …» -> ({код: число}, непонятные куски).

        Регистр и полные названия («Харизма=14») понимаются: команда набирается руками
        редко, но и редкий набор не должен угадываться молча.
        """
        layout, bad = {}, []
        for token in argument.split():
            raw_code, sep, raw_value = token.partition("=")
            code = _stat_code(raw_code) if sep else None
            value = None
            if sep and raw_value.lstrip("-+").isdigit():
                try:
                    value = int(raw_value)
                except ValueError:
                    value = None
            if code is None or value is None:
                bad.append(token)
            else:
                layout[code] = value
        return layout, bad

    def stats_refusal(self, result):
        """Фраза отказа по коду причины. Коды приходят из state, формулировки живут здесь."""
        reason = result.get("reason")
        if reason == STATS_LOCKED:
            return ("Характеристики уже сохранены и меняются только хостом: "
                    "/setstat ИМЯ КОД ЧИСЛО.")
        if reason == STATS_NO_OFFER:
            return ("Сервер не предлагал набор: он кидается при входе или командой /statroll, "
                    "пока характеристики не сохранены.")
        if reason == STATS_BAD_SET:
            offer = ", ".join(str(value) for value in result.get("offer", []))
            got = ", ".join(str(value) for value in result.get("got", []))
            return (f"Раскладка обязана быть перестановкой выданного набора. "
                    f"Выдано: {offer}. Получено: {got}.")
        if reason == STATS_BAD_CODE:
            return f"Не понял название характеристики. Коды: {', '.join(rules.STAT_CODES)}."
        return f"Сохранить раскладку не получилось ({reason})."

    async def stats_save(self, writer, name, argument):
        """/stats СИЛ=12 ЛОВ=16 … — сохранить раскладку предложенного набора. Один раз.

        Без аргумента показывает текущее, как остальные команды карточки. Отсутствие
        какой-то из шести характеристик — отказ с перечислением недостающего, а не догадка:
        молчаливая дописка нулями превратила бы опечатку в персонажа с ХАР=0.
        """
        player = self.state["players"].get(name)
        if player is None:
            await self.send(writer, {"type": "error", "message": "Тебя нет в списке игроков."})
            return
        if not argument.strip():
            saved = stats_line(player)
            if saved:
                await self.send(writer, {"type": "system",
                                         "message": f"Сохранено: {saved}."})
            else:
                offer = sorted(player.get("stat_offer") or [], reverse=True)
                hint = ", ".join(str(value) for value in offer) or "набор ещё не брошен"
                await self.send(writer, {"type": "system",
                                         "message": f"Формат: /stats СИЛ=12 ЛОВ=16 … "
                                                    f"На раскладку предложено: {hint}."})
            return
        layout, bad = self.parse_layout(argument)
        if bad:
            await self.send(writer, {"type": "error",
                                     "message": f"Не понял {', '.join(bad)}. Формат пары: "
                                                f"КОД=ЧИСЛО, например СИЛ=14."})
            return
        missing = [code for code in rules.STAT_CODES if code not in layout]
        if missing:
            await self.send(writer, {"type": "error",
                                     "message": f"Не хватает: {', '.join(missing)}. "
                                                f"Все шесть: {', '.join(rules.STAT_CODES)}."})
            return
        result = apply_stats(player, layout)
        if not result["ok"]:
            await self.send(writer, {"type": "error", "message": self.stats_refusal(result)})
            return
        save_state(self.state)
        await self.send(writer, {"type": "system",
                                 "message": f"Характеристики сохранены: {stats_line(player)}. "
                                            f"Теперь их меняет только хост."})
        await self.send_state()

    async def main_stats_cmd(self, writer, name, argument):
        """/main ХАР [ИНТ] — основные характеристики класса.

        Запираются вместе со stats: от основной идёт бонус мастерства к проверкам, и
        переставлять её перед каждой проверкой — та же болезнь, что переставлять числа.
        Поэтому окно отправляет /main ДО /stats, а опоздавшему вручную отказ показывает
        хостовую /setmain — человек за столом сильнее механики.
        """
        player = self.state["players"].get(name)
        if player is None:
            await self.send(writer, {"type": "error", "message": "Тебя нет в списке игроков."})
            return
        codes = argument.split()
        if not codes:
            current = ", ".join(rules.STAT_TITLES.get(code, code)
                                for code in player.get("main_stats") or []) or "не выбраны"
            await self.send(writer, {"type": "system",
                                     "message": f"Основные характеристики сейчас: {current}. "
                                                f"Формат: /main КОД [КОД], например /main ХАР."})
            return
        result = apply_main_stats(player, codes)
        if not result["ok"]:
            if result["reason"] == STATS_LOCKED:
                phrase = ("Характеристики уже сохранены, основная меняется только хостом: "
                          "/setmain ИМЯ КОД [КОД].")
            elif result["reason"] == STATS_BAD_CODE:
                phrase = (f"Не понял «{argument}». Названия: {', '.join(rules.STAT_CODES)} "
                          f"или полностью («Харизма»). Не больше двух, без повторов.")
            else:
                phrase = f"Не получилось ({result['reason']})."
            await self.send(writer, {"type": "error", "message": phrase})
            return
        save_state(self.state)
        mains = ", ".join(rules.STAT_TITLES[code] for code in result["main_stats"])
        await self.send(writer, {"type": "system",
                                 "message": f"Основные характеристики: {mains}. К проверкам "
                                            f"по ним идёт бонус мастерства "
                                            f"+{rules.PROFICIENCY_BONUS}."})

    async def set_stat_cmd(self, writer, name, argument):
        """/setstat ИМЯ КОД ЧИСЛО — точечная правка хоста после сохранения набора.

        Работает только по СОХРАНЁННОМУ набору: правка до сохранения сделала бы словарь
        частичным, а частичный отбрасывается целиком при следующей загрузке — хост молча
        потерял бы всё. До сохранения существует ровно один путь: /statroll и раскладка.
        """
        parts = argument.split()
        if len(parts) != 3:
            await self.send(writer, {"type": "error",
                                     "message": "Формат: /setstat ИМЯ КОД ЧИСЛО, например "
                                                "/setstat Аня ХАР 16. После сохранения набора."})
            return
        target = parts[0]
        player = self.state["players"].get(target)
        if player is None:
            known = ", ".join(self.state["players"]) or "никого"
            await self.send(writer, {"type": "error",
                                     "message": f"Игрока «{target}» нет в списке. Есть: {known}."})
            return
        value = int(parts[2]) if parts[2].lstrip("-+").isdigit() else None
        result = set_stat(player, parts[1], value)
        if not result["ok"]:
            reason = result["reason"]
            if reason == STATS_NOT_SAVED:
                phrase = (f"у {target} характеристики ещё не сохранены: сначала /statroll "
                          f"и раскладка.")
            elif reason == STATS_BAD_CODE:
                phrase = f"Не понял код. Коды: {', '.join(rules.STAT_CODES)}."
            elif reason == STATS_BAD_VALUE:
                phrase = (f"Число должно быть целым от {rules.STAT_MIN} до {rules.STAT_MAX}, "
                          f"а не «{parts[2]}».")
            else:
                phrase = f"Не получилось ({reason})."
            await self.send(writer, {"type": "error", "message": phrase})
            return
        save_state(self.state)
        await self.system(f"{name} правит характеристики, {target}: {stats_line(player)}.")
        await self.send_state()

    async def set_main_cmd(self, writer, name, argument):
        """/setmain ИМЯ КОД [КОД] — правка хостом основных характеристик после запирания.

        Через apply_main_stats с trusted=True: обход запрета для хоста осознанный, тот же
        приём, что trusted у /hp. Механика не должна оказываться сильнее людей за столом.
        """
        parts = argument.split()
        if len(parts) < 2:
            await self.send(writer, {"type": "error",
                                     "message": "Формат: /setmain ИМЯ КОД [КОД], например "
                                                "/setmain Аня ХАР ИНТ."})
            return
        target, codes = parts[0], parts[1:]
        player = self.state["players"].get(target)
        if player is None:
            known = ", ".join(self.state["players"]) or "никого"
            await self.send(writer, {"type": "error",
                                     "message": f"Игрока «{target}» нет в списке. Есть: {known}."})
            return
        result = apply_main_stats(player, codes, trusted=True)
        if not result["ok"]:
            if result["reason"] == STATS_BAD_CODE:
                phrase = (f"Не понял названия. Коды: {', '.join(rules.STAT_CODES)} или "
                          f"полностью («Харизма»). Не больше двух, без повторов.")
            else:
                phrase = f"Не получилось ({result['reason']})."
            await self.send(writer, {"type": "error", "message": phrase})
            return
        save_state(self.state)
        mains = ", ".join(rules.STAT_TITLES[code] for code in result["main_stats"])
        await self.system(f"{name} задаёт основные характеристики {target}: {mains}.")
        await self.send_state()

    async def give_item(self, writer, name, argument):
        """/give ИМЯ ПРЕДМЕТ [N] — выдать предмет. Право хоста, а не владельца.

        Положить себе предмет — это заявление о мире («я нашёл легендарный меч»), поэтому
        команда адресная: имя получателя обязательно, даже когда выдаёшь самому себе.
        Выдача объявляется всем — иначе подложить себе что угодно было бы бесплатно и тихо.

        Имя получателя нужно точное, как в /hp: угадывать, кому отдать вещь, опаснее,
        чем попросить набрать имя правильно. В отказе перечислены доступные имена.

        N — сколько экземпляров, то есть сколько ЗАРЯДОВ (этап 22): «/give Аня зелье
        лечения 3» даёт одно зелье с тремя глотками, а не три слота из двадцати. Команда
        /givegear, которая раньше выдавала снаряжение отдельным хранилищем, исчезла
        вместе с самим хранилищем: одна сущность — одна команда.

        Название вне каталога принимается (item_template отдаёт вещь без поведения):
        хост вправе выдать сюжетный предмет, и терять его из-за отсутствия записи хуже,
        чем принять как вещь, которую можно только показать и передать.
        """
        parts = argument.split()
        if len(parts) < 2:
            await self.send(writer, {"type": "error",
                                     "message": f"Формат: /give ИМЯ ПРЕДМЕТ [N], например "
                                                f"/give Аня зелье лечения 2. "
                                                f"В каталоге: {self.catalog_line()}."})
            return
        target = parts[0]
        times = int(parts[-1]) if len(parts) > 2 and parts[-1].isdigit() else 1
        times = max(1, min(times, ITEM_USES_MAX))
        item = " ".join(parts[1:-1]) if len(parts) > 2 and parts[-1].isdigit() \
            else " ".join(parts[1:])
        item = " ".join(item.split())[:ITEM_CHARS]
        if not item:
            await self.send(writer, {"type": "error",
                                     "message": "Формат: /give ИМЯ ПРЕДМЕТ [N]."})
            return
        player = self.state["players"].get(target)
        if player is None:
            known = ", ".join(self.state["players"]) or "никого"
            await self.send(writer, {"type": "error",
                                     "message": f"Игрока «{target}» нет в списке. Есть: {known}."})
            return
        # Через apply_items, а не прямым append: пределы и правила проверяются в одном месте.
        # Повторы одного предмета складываются в заряды, поэтому N дельт, а не N слотов.
        player["inventory"], changes = apply_items(
            player["inventory"], [{"add": True, "item": item}] * times)
        done = [change for change in changes if change["ok"]]
        failed = [change for change in changes if not change["ok"]]
        if not done:
            await self.send(writer, {"type": "error",
                                     "message": self.item_refusal(target, failed[0])})
            return
        if failed:
            # Часть зарядов легла, часть нет: молчать нельзя — хост должен знать, что
            # выдал меньше, чем просил.
            await self.send(writer, {"type": "system",
                                     "message": f"Выдано {len(done)} из {times}: "
                                                f"{self.item_refusal(target, failed[0])}"})
        shown = done[-1]["item"] + (f" ×{done[-1]['uses']}"
                                    if isinstance(done[-1].get("uses"), int)
                                    and done[-1]["uses"] > 1 else "")
        save_state(self.state)
        await self.announce_items([{"name": target, "add": True, "items": [shown],
                                    "actor": name, "source": "give"}])
        await self.send_state()

    @staticmethod
    def catalog_line():
        """Названия каталога предметов одной строкой. Для подсказок в отказах."""
        return ", ".join(ITEM_CATALOG)

    def item_refusal(self, target, change):
        """Фраза отказа по коду причины. Коды приходят из state, формулировки живут здесь."""
        item = change["item"]
        if change["reason"] == ITEM_FULL:
            return (f"У {target} сумка полна: {INVENTORY_LIMIT} предметов. "
                    f"Сначала /drop лишнее.")
        if change["reason"] == ITEM_TOO_MANY:
            return (f"У {target} «{item}» уже {ITEM_USES_MAX} — больше зарядов "
                    f"в один слот не влезает.")
        if change["reason"] == ITEM_DUPLICATE:
            # Безлимитная вещь: вторая верёвка это та же верёвка. Отказ адресован
            # человеку, который её выдаёт, поэтому объясняем причину, а не код.
            return f"«{item}» у {target} уже есть, а зарядов у этой вещи нет — второй не нужен."
        if change["reason"] == ITEM_AMBIGUOUS:
            return (f"«{item}» подходит сразу к нескольким предметам. "
                    f"Назови точнее, что при себе — покажет /inv.")
        if change["reason"] == ITEM_MISSING:
            return f"«{item}» у {target} нет. Смотри /inv."
        # Новый код причины не должен превращаться в тихое «ничего не произошло».
        return f"«{item}» не получилось ({change['reason']}). Смотри /inv."

    @staticmethod
    def item_line(change):
        """Готовая фраза об изменении сумки. Одна на все источники изменений."""
        goods = ", ".join(str(item) for item in change["items"])
        name, actor = change["name"], change.get("actor") or ""
        if change.get("source") == "give":
            return f"{actor} выдал {name}: {goods}"
        if change.get("source") == "drop":
            return f"{name} избавился от предмета: {goods}"
        if change.get("source") == "loot":
            # Добыча без «кто выдал»: её выдала игра, а не человек за столом, и подставлять
            # сюда имя хоста значило бы врать о происхождении вещи.
            return f"{name} обыскал павших: {goods}"
        if change.get("source") == "buy":
            return f"{name} купил у {actor}: {goods}"
        if change.get("source") == "sell":
            return f"{name} продал {actor}: {goods}"
        if change.get("source") == "pass":
            # Передача — единственный источник, где важны ОБА участника: игрок должен
            # видеть, к кому вещь ушла, иначе «Аня теряет зелье» читается как потеря.
            return (f"{actor} передал {name}: {goods}" if change["add"]
                    else f"{name} отдал предмет: {goods}")
        return f"{name} {'получает' if change['add'] else 'теряет'}: {goods}"

    async def announce_items(self, changes):
        """Рассылает изменения сумок отдельным типом сообщения, а не только текстом в чат.

        Тип items несёт и структуру (кто, что, плюс или минус, откуда), и готовую строку
        в поле message. Клиент, который про этот тип не знает, покажет строку — так работает
        текущий tkinter-клиент через общую ветку add_log. Клиент, который знает, может
        подсветить прибыль и убыль или анимировать сумку, не разбирая текст обратно.
        Это и есть подготовка к переносу в интерфейс: чтобы туда не пришлось тащить парсинг
        фразы «Аня получает: факел x2».
        """
        for change in changes:
            if not change.get("items"):
                continue
            await self.broadcast({"type": "items", "name": change["name"],
                                  "add": bool(change["add"]),
                                  "items": list(change["items"]),
                                  "source": change.get("source") or "scene",
                                  "actor": change.get("actor") or "",
                                  "message": self.item_line(change)})

    async def drop_item(self, writer, name, argument):
        """Выбросить или потратить свой предмет. Право игрока: избавиться от своего —
        заявление о себе, и обмануть им никого нельзя."""
        player = self.state["players"].get(name)
        if player is None:
            await self.send(writer, {"type": "error", "message": "Тебя нет в списке игроков."})
            return
        argument = " ".join(argument.split())
        if not argument:
            await self.send(writer, {"type": "error",
                                     "message": "Формат: /drop ПРЕДМЕТ. Что при себе — покажет /inv."})
            return
        player["inventory"], changes = apply_items(player["inventory"],
                                                   [{"add": False, "item": argument}])
        failed = [change for change in changes if not change["ok"]]
        if failed:
            await self.send(writer, {"type": "error",
                                     "message": self.item_refusal("тебя", failed[0])})
            return
        # Название берём из результата, а не из ввода: игрок написал «верёвкой»,
        # а снялась «верёвка», и объявлять надо то, что лежало в сумке.
        item = changes[0]["item"]
        save_state(self.state)
        await self.announce_items([{"name": name, "add": False, "items": [item],
                                    "actor": name, "source": "drop"}])
        await self.send_state()

    async def pass_item(self, writer, name, argument):
        """/pass ИМЯ ПРЕДМЕТ — передать предмет другому игроку.

        В 5e передача вещи — БЕСПЛАТНОЕ взаимодействие с предметом, а не действие
        (решение пользователя: «берем книжный вариант»). Поэтому действие раунда она не
        тратит, но одна за раунд: книжное «одно бесплатное взаимодействие в ход» — это
        ровно тот предел, который отличает передачу от раздачи всего рюкзака за миг.

        Передача идёт ОДНОЙ парой дельт через apply_items, и снятие проверяется ПЕРВЫМ:
        иначе полная сумка получателя оставила бы предмет снятым у дающего и не выданным
        никому — вещь исчезла бы из игры.

        Расстояние не проверяется, и это осознанно: отряд считается стоящим рядом, пока
        не появится правило «на расстоянии вытянутой руки». На поле боя это уже неверно,
        и когда дойдёт очередь до дальности передачи, проверять её будет can_reach_cell —
        тот же аппарат, что у удара и заклинания.
        """
        player = self.state["players"].get(name)
        if player is None:
            await self.send(writer, {"type": "error", "message": "Тебя нет в списке игроков."})
            return
        parts = argument.split()
        if len(parts) < 2:
            await self.send(writer, {"type": "error",
                                     "message": f"Формат: /pass ИМЯ ПРЕДМЕТ. У тебя: "
                                                f"{inventory_line(player) or 'пусто'}."})
            return
        target, item_text = parts[0], " ".join(parts[1:])
        if target == name:
            await self.send(writer, {"type": "error",
                                     "message": "Себе передавать нечего — предмет и так твой."})
            return
        receiver = self.state["players"].get(target)
        if receiver is None:
            known = ", ".join(n for n in self.state["players"] if n != name) or "никого"
            await self.send(writer, {"type": "error",
                                     "message": f"Игрока «{target}» нет в списке. Есть: {known}."})
            return
        if not can_act(receiver):
            # Лежащему без сознания вещь в руку не вложить: он её не возьмёт и не
            # применит. Это то же правило, по которому /use запрещён без сознания.
            await self.send(writer, {"type": "error",
                                     "message": f"{target} {condition_line(receiver)} — "
                                                f"принять предмет не может."})
            return
        passed = self.passed_this_round.get(name)
        if passed:
            await self.send(writer, {"type": "error",
                                     "message": f"В этом раунде ты уже передавал предмет "
                                                f"(«{passed}»). Свободное взаимодействие "
                                                f"с предметом одно за ход."})
            return
        index = match_inventory(player, item_text)
        if index is None:
            await self.send(writer, {"type": "error",
                                     "message": f"«{item_text}» у тебя нет или непонятно, "
                                                f"который. При себе: "
                                                f"{inventory_line(player) or 'пусто'}."})
            return
        item_name = inventory_names(player.get("inventory"))[index]
        # Сначала пробуем ПОЛОЖИТЬ получателю, и только при успехе снимаем у дающего:
        # обратный порядок терял бы предмет, когда сумка получателя полна.
        receiver["inventory"], got = apply_items(receiver["inventory"],
                                                 [{"add": True, "item": item_name}])
        failed = [change for change in got if not change["ok"]]
        if failed:
            await self.send(writer, {"type": "error",
                                     "message": self.item_refusal(target, failed[0])})
            return
        player["inventory"], gone = apply_items(player["inventory"],
                                                [{"add": False, "item": item_name}])
        if not all(change["ok"] for change in gone):
            # Снять не удалось, хотя match_inventory предмет нашёл: единственный путь
            # сюда — рассинхрон схемы. Откатываем выдачу, иначе предмет размножится.
            receiver["inventory"], _back = apply_items(
                receiver["inventory"], [{"add": False, "item": item_name}])
            await self.send(writer, {"type": "error",
                                     "message": f"«{item_name}» передать не удалось."})
            return
        self.passed_this_round[name] = item_name
        save_state(self.state)
        await self.announce_items([{"name": target, "add": True, "items": [item_name],
                                    "actor": name, "source": "pass"}])
        # Рассказчику — факт передачи, но БЕЗ описания предмета: он и не должен знать,
        # что это за вещь. Передача из рук в руки видна со стороны, и её стоит описать.
        self.remember_mechanics(f"{name} передал {target} предмет ({item_name}).")
        await self.send_state()

    async def use_item(self, writer, name, argument):
        """/use ПРЕДМЕТ [ЦЕЛЬ] — использовать предмет из сумки. Логика на сервере.

        Разделение труда: код решает ИСХОД (зелье лечит по формуле каталога и тратится,
        верёвка не кончается, склянка летит по правилам броска), рассказчик получает
        готовый факт механикой раунда и описывает его словами. Так предмет нельзя
        «перепить» хитрой формулировкой заявки: сколько бы игрок ни написал прозы про
        глоток, списывает код.

        Использование ТРАТИТ ДЕЙСТВИЕ раунда (5e, решение пользователя: «берем книжный
        вариант»). Но только В БОЮ — ровно как у заклинаний: раунд мирной сцены это
        единица рассказа произвольной длины, и мерить разговор шестью секундами схватки
        значило бы запрещать второй глоток за полчаса пути. Вне боя ограничения нет
        вовсе (решение пользователя: «снять ограничение»), прежнее «один предмет за
        раунд» отменено — его заменила настоящая экономика действий.

        Метательный предмет (алхимический огонь, святая вода) наводится и считается
        ЗДЕСЬ, потому что дальность и видимость — свойства поля: use_inventory возвращает
        отказ ITEM_NEEDS_TARGET, и дальше работает throw_item тем же аппаратом, что удар.

        Без сознания команда недоступна через allowed(): выпить зелье — поступок.
        """
        player = self.state["players"].get(name)
        if player is None:
            await self.send(writer, {"type": "error", "message": "Тебя нет в списке игроков."})
            return
        argument = " ".join(argument.split())
        if not argument:
            await self.send(writer, {"type": "error",
                                     "message": f"Формат: /use ПРЕДМЕТ. У тебя: "
                                                f"{inventory_line(player) or 'ничего'}."})
            return
        # Действие считается только на поле: битва мерит время раундами, мирная сцена нет.
        _battle, _units, _me, stand_refusal = self.battle_stand(name)
        on_field = not stand_refusal
        if on_field and name in self.acted_this_round:
            await self.send(writer, {"type": "error", "message": self.action_refusal(name)})
            return
        # Метательный предмет отделяется ДО применения: у него в аргументе ещё и цель,
        # и опознавать предмет надо по началу строки, а не по всей.
        thrown = self.match_throw(player, argument)
        if thrown is not None:
            await self.throw_item(writer, name, thrown, on_field)
            return
        result = use_inventory(player, argument)
        if not result["ok"]:
            if result["reason"] == ITEM_NEEDS_TARGET:
                await self.send(writer, {"type": "error",
                                         "message": f"«{result['item']}» надо в кого-то "
                                                    f"бросить: /use {result['item']} ЦЕЛЬ."})
                return
            if result["reason"] == ITEM_NEEDS_EQUIP:
                # Снаряжение НАДЕВАЮТ. Отказ с точной командой, а не молчаливое
                # «использовал меч» без следствий: команда другая, и игрок должен её
                # увидеть, а не догадываться, почему ничего не изменилось.
                await self.send(writer, {"type": "error",
                                         "message": f"«{result['item']}» надевают, а не "
                                                    f"применяют: /equip {result['item']}."})
                return
            if result["reason"] == ITEM_NOT_USABLE:
                # Один код отказа, две причины. Различает их ВИД из ответа: у стрел
                # применения нет потому, что их тратит выстрел, у шкуры — потому что
                # она вообще ни на что не годна, кроме продажи. Сказать про клык «его
                # тратит выстрел» было бы неправдой, а общая фраза не подсказала бы
                # игроку, что делать дальше.
                if result.get("kind") == ITEM_VALUABLE:
                    await self.send(writer, {"type": "error",
                                             "message": f"«{result['item']}» ни на что не "
                                                        f"годится, кроме продажи: /sell "
                                                        f"{result['item']} у торговца."})
                    return
                await self.send(writer, {"type": "error",
                                         "message": f"«{result['item']}» сам по себе не "
                                                    f"применяется — его тратит выстрел."})
                return
            if result["reason"] == ITEM_AMBIGUOUS:
                await self.send(writer, {"type": "error",
                                         "message": f"«{argument}» подходит сразу к нескольким "
                                                    f"предметам. Назови точнее: "
                                                    f"{inventory_line(player)}."})
                return
            if result["reason"] == HP_DEAD:
                await self.send(writer, {"type": "error",
                                         "message": "Мёртвому зелье не поможет."})
                return
            await self.send(writer, {"type": "error",
                                     "message": f"«{argument}» у тебя нет. При себе: "
                                                f"{inventory_line(player) or 'пусто'}."})
            return
        if on_field:
            self.spend_action(name, f"использовал {result['item']}")
        save_state(self.state)
        if result["effect"] == ITEM_HEAL:
            # Объявление здоровья несёт и структуру, и фразу, и идёт игрокам; а вот в
            # механику для рассказчика уходит ОСОБАЯ строка с явным «уже применено».
            # Иначе модель читала бы «Аня восстанавливает 3 HP» как происходящее и
            # добавляла те же 3 HP блоком ХП — двойное лечение из чистого пересказа.
            note = (f"{name} выпил зелье: +{result['heal']} HP уже применено игрой, "
                    f"теперь {result['hp']['hp']}/{result['hp']['max_hp']} HP. "
                    f"Лечение не дублируй и блок ХП для этого не нужен.")
            await self.announce_hp(name, result["hp"], source="item", actor=name,
                                   mechanics_text=note)
        elif result["effect"] == ITEM_CURE:
            if result["cured"]:
                await self.system(f"{name} использует {result['item']}: снято — "
                                  f"{', '.join(result['cured'])}.")
                self.remember_mechanics(f"{name} применил {result['item']} и избавился "
                                        f"от состояния: {', '.join(result['cured'])}. "
                                        f"Игра эффект уже сняла.")
            else:
                # Ничего не сняло — предмет всё равно потрачен: выпить противоядие
                # наудачу это выбор игрока, и отменять его код не вправе.
                await self.system(f"{name} использует {result['item']}, но снимать "
                                  f"было нечего.")
                self.remember_mechanics(f"{name} применил {result['item']} впустую: "
                                        f"снимать было нечего.")
        elif result["effect"] == ITEM_LIGHT:
            await self.system(f"{name} использует {result['item']}: "
                              f"{result['description']} "
                              f"({rounds_word(result['rounds'])}).")
            self.remember_mechanics(f"{name} зажёг {result['item']}: "
                                    f"{result['description']} Состояние "
                                    f"«{result['condition']}» игра уже навесила на "
                                    f"{rounds_word(result['rounds'])}.")
        else:
            await self.system(f"{name} использует {result['item']}: {result['description']}")
            # Факт для рассказчика: он не видел ни предмета, ни описания в карточке
            # (сервер — источник правды), поэтому описание едет вместе с использованием.
            self.remember_mechanics(f"{name} использовал предмет {result['item']} "
                                    f"({result['description']}).")
        if result["spent"]:
            await self.system(f"{name} израсходовал «{result['item']}».")
        elif result["left"]:
            await self.system(f"У «{result['item']}» осталось зарядов: {result['left']}.")
        await self.send_state()

    @staticmethod
    def match_throw(player, argument):
        """Метательный предмет по началу строки: (индекс, имя, запись, остаток) или None.

        Отдельно от match_inventory, потому что у метательного в аргументе есть ХВОСТ —
        цель: «/use алхимический огонь Гоблин». Опознать предмет можно только по началу
        строки, и по той же причине, по которой это делает match_spell для заклинаний:
        названия многословны, и отделить имя от цели можно лишь зная каталог.
        """
        if not isinstance(player, dict):
            return None
        raw = " ".join(str(argument or "").split())
        names = inventory_names(player.get("inventory"))
        best = None
        for index, item_name in enumerate(names):
            info = item_info(item_name)
            if info is None or item_kind(info) != ITEM_THROW:
                continue
            folded = item_name.casefold().replace("ё", "е")
            head = raw.casefold().replace("ё", "е")
            if head == folded or head.startswith(folded + " "):
                if best is None or len(folded) > len(best[1].casefold()):
                    best = (index, item_name, info, raw[len(item_name):].strip())
        return best

    async def throw_item(self, writer, name, thrown, on_field):
        """Бросок метательного предмета: попадание, урон, расход. Тем же аппаратом, что удар.

        Здесь сходится всё то же, что в /attack: дальность и прямая видимость поля
        (can_reach_cell), бросок попадания против КД (rules.attack_check внутри
        resolve_attack), урон кубиком сервера и снятие фигурки при нуле здоровья
        (apply_unit_hp). Модель не участвует ни в чём — получает готовый факт.

        Святая вода по живому существу НЕ тратится и урона не наносит (5e: только по
        нежити и исчадиям). Признак нежити стоит в бестиарии, а не угадывается по имени;
        промах игрока это его выбор, а вот отобрать склянку за неверную цель значило бы
        наказать за незнание бестиария, которого он не видит.
        """
        index, item_name, info, rest = thrown
        player = self.state["players"].get(name)
        if not on_field:
            await self.send(writer, {"type": "error",
                                     "message": f"«{item_name}» бросают в бою: цель нужна "
                                                f"на карте."})
            return
        battle, units, me, refusal = self.battle_stand(name)
        if refusal:
            await self.send(writer, {"type": "error", "message": refusal})
            return
        victim = enemy_unit_name(units, rest) or ""
        foe = units.get(victim) if victim else None
        if not isinstance(foe, dict):
            foes = ", ".join(unit_name for unit_name, unit in units.items()
                             if not unit.get("is_player")) or "никого"
            await self.send(writer, {"type": "error",
                                     "message": f"Кого целим? Формат: /use {item_name} ЦЕЛЬ. "
                                                f"На поле: {foes}."})
            return
        reach = item_range(info)
        ok, why = can_reach_cell(battle, me.get("pos"), foe.get("pos"), reach)
        if not ok:
            await self.send(writer, {"type": "error",
                                     "message": f"Бросок не выйдет: {why} "
                                                f"(дальность {reach})."})
            return
        if info.get("undead_only") and not unit_undead(foe, victim):
            await self.send(writer, {"type": "error",
                                     "message": f"{victim} — не нежить, святая вода ему "
                                                f"безвредна. Склянка осталась при тебе."})
            return
        # Порядок как у /attack: сначала тратим действие и заряд, потом считаем исход.
        # Иначе промах оставлял бы склянку в сумке, и бросать можно было бы до попадания.
        self.spend_action(name, f"бросил {item_name}")
        spent = spend_item(player, index)
        hit = resolve_attack(player, foe, ranged=True)
        kind = info.get("damage_kind") or ""
        if not hit["ok"]:
            # Ключ разложенного броска — modifier, а НЕ bonus (rules.attack_check): под
            # прежним именем строка падала KeyError ровно на промахе, то есть путь
            # «метнул и не попал» не работал вовсе. Модификатор печатается со знаком:
            # у метательного он бывает отрицательным, и «+-1» выглядело бы опечаткой.
            fact = (f"{name} бросил {item_name} в {victim} и промахнулся "
                    f"(бросок {hit['attack']['roll']}{hit['attack']['modifier']:+d} против "
                    f"КД {hit['attack']['dc']}). Склянка разбилась впустую.")
            self.remember_mechanics(fact)
            self.log_battle(f"{name}: {item_name} в {victim} — промах.")
            await self.system(f"{name} метнул {item_name} в {victim} и промахнулся.")
        else:
            total, dice = roll_damage(str(info.get("damage") or "1d4"))
            result = apply_unit_hp(battle, victim, -max(1, total))
            hp_left = result.get("hp", 0) if result.get("ok") else 0
            dead = bool(result.get("ok") and result.get("dead"))
            fact = (f"{name} попал в {victim} броском {item_name}: "
                    f"{max(1, total)} {kind} урона"
                    + (f", {victim} убит." if dead
                       else f", у {victim} осталось {hp_left} HP."))
            self.remember_mechanics(fact)
            self.log_battle(f"{name}: {item_name} в {victim} — "
                            f"{max(1, total)} урона{', убит' if dead else ''}.")
            await self.system(f"{name} метнул {item_name} в {victim}: "
                              f"{max(1, total)} урона (кубики {dice})."
                              + (f" {victim} падает." if dead else ""))
        if spent["spent"]:
            await self.system(f"{name} израсходовал «{item_name}».")
        save_state(self.state)
        await self.close_if_won(self.state["round"])
        await self.send_state()

    async def grant_xp(self, writer, name, argument):
        """/xp ЧИСЛО [ИМЯ] — начислить опыт. Хосту и любому игроку: стол один.

        Пороги уровней классические DnD. При достижении порога уровень растёт
        автоматически: пересчитываются пул манны, открываются круги, добавляется
        максимум HP (база класса + ТЕЛ).
        """
        parts = argument.split()
        if not parts or not parts[0].lstrip("-+").isdigit():
            await self.send(writer, {"type": "error",
                                     "message": "Формат: /xp ЧИСЛО [ИМЯ]. "
                                                "Без имени опыт получает говорящий."})
            return
        amount = int(parts[0])
        target = parts[1] if len(parts) > 1 else name
        player = self.state["players"].get(target)
        if player is None:
            known = ", ".join(self.state["players"]) or "никого"
            await self.send(writer, {"type": "error",
                                     "message": f"Игрока «{target}» нет в списке. Есть: {known}."})
            return
        old_level = int(player.get("level") or 1)
        player["xp"] = max(0, int(player.get("xp") or 0) + amount)
        new_level = 1
        for threshold in (300, 900, 2700, 6500, 14000, 23000, 34000):
            if player["xp"] >= threshold:
                new_level += 1
        if new_level > old_level:
            profile = class_profile(player.get("class_name"))
            con_mod = ability_mod(player, "ТЕЛ")
            hp_gain = profile["hp_per_level"] + con_mod
            for level in range(old_level, new_level):
                # Через set_hp: единственный путь в поле hp. База max_hp растёт
                # отдельно (это не здоровье, а константа уровня), но текущее hp
                # прибавляется через машину состояний.
                player["max_hp"] = int(player.get("max_hp") or 1) + max(1, hp_gain)
                result = set_hp(player, min(int(player.get("max_hp") or 1),
                                              int(player.get("hp") or 0) + max(1, hp_gain)))
            player["level"] = new_level
            save_state(self.state)
            await self.system(f"{target} достигает {new_level}-го уровня! "
                              f"Максимум HP +{max(1, hp_gain)}, пул манны теперь "
                              f"{mana_max_for_level(new_level)}.")
        else:
            save_state(self.state)
            await self.system(f"{name} даёт {target} {amount} опыта.")
        await self.send_state()

    async def battle_cmd(self, writer, name, argument):
        """/battle start|end|move ИМЯ X Y — управление тактической картой.

        start: активирует карту (модель получает снимок в промпте).
        end: деактивирует.
        move: /battle move ИМЯ X Y — валидирует и перемещает юнита.
        """
        parts = argument.split()
        sub = parts[0] if parts else ""
        if sub == "start":
            srv_battle = self.state.setdefault("battle", default_battle())
            srv_battle["active"] = True
            # Поле помечается НЕготовым: промпт следующего раунда попросит модель его
            # построить. Ручной старт ничем не отличается от автоматического — иначе
            # хост получал бы пустую сетку без стен и врагов.
            srv_battle["ready"] = False
            srv_battle["walls"] = []
            srv_battle["terrain"] = {}
            self.map_attempts = 0
            # Противников на новом поле ещё нет: до их расстановки бой не заканчивается
            # сам по себе. См. battle_finished — без этого сброса ручной старт закрывался
            # бы первым же раундом, если прошлая схватка успела оставить признак.
            self.battle_had_foes = False
            # Павшие прошлой схватки в новую не переносятся: добыча за них уже выдана.
            srv_battle["fallen"] = []
            srv_battle["units"] = {n: u for n, u in (srv_battle.get("units") or {}).items()
                                   if u.get("is_player")}
            # Лог прошлой схватки в новую не переносится: он память ОБ ЭТОМ бое, и
            # «Гоблин убит» из позавчерашней стычки только запутал бы обе модели.
            self.state["battle_log"] = []
            # Игроки без позиции встают на карту: столбцом у левого края по центру
            # высоты. Врагов расставит модель блоком КАРТА, хост может добавить /enemy.
            newcomers = [pname for pname, pdata in self.state["players"].items()
                         if pname not in srv_battle["units"]
                         and isinstance(pdata, dict) and state_of(pdata) != DEAD]
            # Размер сетки — решение сервера, то же что при автоматическом старте.
            srv_battle["width"], srv_battle["height"] = suggest_grid(
                len(newcomers) + len(srv_battle["units"]))
            for pname, cell in zip(newcomers, player_start_cells(srv_battle,
                                                                 len(newcomers))):
                srv_battle["units"][pname] = {
                    "pos": cell, "is_player": True, "speed": BATTLE_DEFAULT_SPEED}
            placed = len(newcomers)
            # Инициатива кидается и здесь: ручной старт ничем не отличается от
            # автоматического, иначе бой от /battle start шёл бы вообще без порядка ходов.
            initiative = self.roll_battle_initiative(srv_battle)
            save_state(self.state)
            tail = f", игроков на карте: {placed}" if placed else ""
            await self.system(f"{name} начал бой на карте "
                              f"{srv_battle['width']}×{srv_battle['height']}{tail}. "
                              f"Поле построит рассказчик в следующем раунде.")
            await self.system(self.initiative_phrase(initiative))
        elif sub == "end":
            # Ручное завершение идёт тем же путём, что автоматическое: карта, инициатива,
            # счётчики и тип сцены снимаются в close_battle. Хост вправе закончить бой
            # при живых противниках — это его стол, и код ему не судья; в отличие от
            # модели, которой мирный тип при живых врагах не принимается.
            #
            # Добыча тут НЕ выдаётся, и это правило, а не пропуск: /battle end при живых
            # врагах — это отряд ушёл, а обыскивать тела под носом у живых противников
            # нельзя. Победа же по факту (все враги пали) идёт другим путём, через
            # close_if_won, и там добыча выдаётся до close_battle.
            calmed = self.close_battle()
            save_state(self.state)
            await self.system(f"{name} завершил бой на карте."
                              + (f" Тип сцены: {calmed}." if calmed else ""))
        elif sub == "move" and len(parts) >= 4:
            unit_name = parts[1]
            try:
                tx, ty = int(parts[2]), int(parts[3])
            except ValueError:
                await self.send(writer, {"type": "error",
                                         "message": "Формат: /battle move ИМЯ X Y"})
                return
            battle = self.state.get("battle", {})
            # Переставлять маркер можно СКОЛЬКО УГОДНО РАЗ, пока заявка не отправлена
            # (решение пользователя): позиция — часть заявки, а не отдельный поступок.
            # После заявки ход закрыт: иначе игрок правил бы расстановку, уже зная,
            # что заявили остальные.
            if unit_name in self.actions:
                await self.send(writer, {"type": "error",
                                         "message": f"{unit_name} уже заявил действие — "
                                                    f"позиция закрыта до конца раунда."})
                return
            # Якорь: позиция на начало ОТРЕЗКА движения. До действия это позиция начала
            # раунда, после действия — клетка, в которой действие случилось (см.
            # spend_action). Бюджет всегда считается от якоря и от ОСТАТКА клеток, иначе
            # повторные клики складывались бы в марш через всю карту, а удар в середине
            # хода возвращал бы полную скорость.
            unit = (battle.get("units") or {}).get(unit_name)
            if unit is None:
                await self.send(writer, {"type": "error",
                                         "message": f"{unit_name} не на карте."})
                return
            anchor = self.move_anchor.setdefault(unit_name, list(unit.get("pos") or [0, 0]))
            # Позиция на начало раунда запоминается ОТДЕЛЬНО от якоря и только раз:
            # по ней считается провоцированная атака («ушёл из-под меча»), а якорь
            # к концу раунда может уже переехать.
            self.round_origin.setdefault(unit_name, list(unit.get("pos") or [0, 0]))
            dash = "dash" in argument.lower()
            ok, reason = validate_move(battle, unit_name, [tx, ty], dash=dash,
                                       origin=anchor,
                                       budget=self.movement_left(unit_name))
            if not ok:
                await self.send(writer, {"type": "error",
                                         "message": f"Ход отклонён: {reason}."})
                return
            apply_move(battle, unit_name, [tx, ty])
            self.moved_this_round[unit_name] = [tx, ty]
            # Перемещение — событие боя, и в лог оно идёт СРАЗУ, а не в конце раунда:
            # позиция могла бы понадобиться тактику уже сейчас (второй игрок ещё думает).
            # Строка ЗАМЕНЯЕТСЯ по префиксу с именем: игрок примеряет клетки сколько
            # угодно раз, и десять кликов не должны стать десятью строками об одном шаге.
            # Показывается путь «откуда → куда» от начала РАУНДА, а не от якоря: после
            # удара якорь переезжает, и путь от него выглядел бы как топтание на месте,
            # тогда как тактику нужно видеть именно сближение или отход.
            origin = self.round_origin.get(unit_name) or anchor
            dash_mark = " бегом" if dash else ""
            self.log_battle(f"{unit_name}: перешёл [{origin[0]},{origin[1]}] → "
                            f"[{tx},{ty}]{dash_mark}.",
                            replace_prefix=f"{unit_name}: перешёл ")
            save_state(self.state)
            # Рассылка без объявления в чат: примерка позиции — не событие, а
            # координация. Иначе десять кликов дали бы десять строк системных сообщений.
            await self.send_state()
        else:
            await self.send(writer, {"type": "error",
                                     "message": "Формат: /battle start|end|"
                                                "move ИМЯ X Y [dash]"})

    def battle_level(self, battle=None):
        """Уровень отряда для масштаба врагов: по тем, кто РЕАЛЬНО на поле.

        По участникам боя, а не по всем карточкам: игрок, вошедший в лобби и не
        вставший на карту, не должен делать противников злее. Ровно тот же принцип,
        по которому считается средний модификатор инициативы (side_average_mod).
        """
        battle = battle if isinstance(battle, dict) else (self.state.get("battle") or {})
        names = [name for name, unit in (battle.get("units") or {}).items()
                 if isinstance(unit, dict) and unit.get("is_player")]
        return party_level(self.state.get("players") or {}, names or None)

    async def enemy_cmd(self, writer, name, argument):
        """/enemy ИМЯ X Y [скорость] — поставить врага на карту (только хост).

        Враги живут только на карте: карточки в state["players"] у них нет. Но боевые
        числа с шага 3 у них есть, и берутся они из ТОГО ЖЕ источника, что при постройке
        поля (enemy_stats: бестиарий по имени, иначе таблица тиров). Иначе враг, которого
        хост поставил руками, был бы неуязвим — по нему нельзя было бы попасть, потому
        что бить некого.
        """
        if name != self.state.get("host"):
            await self.send(writer, {"type": "error",
                                     "message": "Ставить врагов может только хост."})
            return
        parts = argument.split()
        if len(parts) < 3:
            await self.send(writer, {"type": "error",
                                     "message": "Формат: /enemy ИМЯ X Y [скорость]"})
            return
        enemy_name = parts[0]
        try:
            tx, ty = int(parts[1]), int(parts[2])
        except ValueError:
            await self.send(writer, {"type": "error",
                                     "message": "Координаты — целые числа."})
            return
        speed = BATTLE_DEFAULT_SPEED
        if len(parts) >= 4:
            try:
                speed = max(1, int(parts[3]))
            except ValueError:
                pass
        battle = self.state.setdefault("battle", default_battle())
        if not battle.get("active"):
            await self.send(writer, {"type": "error",
                                     "message": "Бой не активен: сначала /battle start."})
            return
        width, height = battle.get("width", 20), battle.get("height", 20)
        if not (0 <= tx < width and 0 <= ty < height):
            await self.send(writer, {"type": "error",
                                     "message": f"Клетка вне карты {width}×{height}."})
            return
        stats = enemy_stats(enemy_name, level=self.battle_level(battle))
        # source остаётся в юните: добыча читает его, чтобы узнать пул врага, которого
        # нет в бестиарии (этап 23). Хост ставит врагов руками, и его противники не
        # должны быть беднее расставленных моделью.
        #
        # Природу (разумный/зверь) хост не называет, и незнакомое существо становится
        # ЗВЕРЕМ — то есть без снаряжения. Это то же умолчание, что при забытом третьем
        # слове модели, и по той же причине: не дать добычу лучше, чем дать неуместную.
        # Книжное существо природу знает само, поэтому «/enemy Гоблин» меч не теряет.
        battle["units"][enemy_name] = {"pos": [tx, ty], "is_player": False,
                                       "speed": speed, **stats}
        save_state(self.state)
        await self.system(f"{name} ставит {enemy_name} на [{tx}, {ty}] "
                          f"({stats['hp']} хп, КД {stats['ac']}).")
        await self.send_state()

    def attack_refusal(self, reason, target, reach, what="атака"):
        """Фраза отказа по коду причины. Коды живут в state.can_reach_cell, слова здесь.

        Так же, как hp_refusal: один код — одна формулировка, и тесты сверяют код,
        а не текст.

        what — чем именно не достали («атака», «заклинание»). Один набор слов на удар и
        на заклинание, потому что причина у них ОДНА И ТА ЖЕ (геометрию считает
        can_reach_cell для обоих), и две формулировки про стену разъехались бы.
        """
        if reason == "далеко":
            return (f"{target} слишком далеко: твоя {what} достаёт на {reach} "
                    f"{'клетку' if reach == 1 else 'клеток'}.")
        if reason == "стена":
            return f"между тобой и {target} стена — ни ударить, ни выстрелить."
        if reason == "сам себя":
            return "себя бить не надо."
        return f"ударить {target} не получилось ({reason})."

    def action_refusal(self, name):
        """Отказ «действие на этот раунд уже потрачено» с указанием, на что именно.

        Одна формулировка на все траты действия (/attack, /cast, /disengage): игрок
        должен видеть не «нельзя», а ЧЕМ он занят, — иначе выбор между ударом и
        заклинанием выглядит случайным запретом.
        """
        return (f"Действие на этот раунд уже потрачено "
                f"({self.acted_this_round.get(name, 'действие')}). "
                f"Оно восстановится в следующем раунде.")

    def movement_left(self, name):
        """Сколько клеток движения осталось у юнита от текущего якоря. None — полная скорость.

        None, а не число скорости: reachable_cells сама знает скорость юнита, и дублировать
        её здесь значило бы завести второе место, где написано, кто как быстро ходит.
        """
        value = self.move_left.get(name)
        return value if isinstance(value, int) and not isinstance(value, bool) else None

    def spend_action(self, name, what):
        """Тратит действие раунда и ЗАКРЕПЛЯЕТ пройденное движение.

        Второе здесь не побочный эффект, а суть требования пользователя: «если игрок из 6
        дальности потратил 3, а после активировал что-то, то его дальность из той точки где
        он активировал будет уже на 3 меньше». Поэтому в момент действия считается цена
        уже сделанного шага (move_cost тем же аппаратом, что подсветка и валидация), она
        вычитается из остатка, а якорь переезжает в текущую клетку. Движение в 5e можно
        разрывать вокруг действия — и вторая половина шагов пойдёт уже отсюда.

        Одна функция на все траты (/attack, /cast, /disengage): если бы каждая команда
        двигала якорь сама, одна из них однажды забыла бы это сделать, и игрок получил бы
        полную скорость после удара.
        """
        self.acted_this_round[name] = what
        battle = self.state.get("battle") or {}
        unit = ((battle.get("units") or {}).get(name))
        if not isinstance(unit, dict):
            return
        here = list(unit.get("pos") or [0, 0])
        anchor = self.move_anchor.get(name)
        if anchor is None:
            # Игрок не двигался: якорь ставится сейчас, остаток — полная скорость.
            self.move_anchor[name] = here
            return
        spent = move_cost(battle, name, here, origin=anchor,
                          budget=self.movement_left(name))
        if spent is None:
            # Клетка недостижима от якоря (перестройка поля, правка сейва). Считаем
            # движение израсходованным целиком: выдумать цену пути честнее нельзя,
            # а «бесплатно» подарило бы игроку полный ход.
            spent = self.movement_left(name)
            spent = spent if spent is not None else \
                (unit.get("speed") or BATTLE_DEFAULT_SPEED)
        left = self.movement_left(name)
        if left is None:
            left = unit.get("speed") or BATTLE_DEFAULT_SPEED
        self.move_left[name] = max(0, left - int(spent))
        self.move_anchor[name] = here

    def battle_stand(self, name):
        """Где игрок стоит в идущем бою. Возвращает (battle, units, me, отказ словами).

        Одна проверка на все боевые команды (/attack, /cast, /disengage): «бой идёт»,
        «поле готово», «я на карте». Три команды с тремя копиями этих проверок разошлись
        бы формулировками, а игрок обязан получать один и тот же ответ на один и тот же
        вопрос.

        Отказ возвращается ТЕКСТОМ, а не отправляется: команда сама решает, слать его
        ошибкой или проглотить (заклинание на себя вне боя законно).
        """
        battle = self.state.get("battle") or {}
        units = battle.get("units") or {}
        if not (battle.get("active") and battle.get("ready")):
            return battle, units, None, "Бой не идёт."
        me = units.get(name)
        if not isinstance(me, dict):
            return battle, units, None, "Тебя нет на поле боя."
        return battle, units, me, ""

    async def attack_cmd(self, writer, name, argument, unarmed=False):
        """/attack ЦЕЛЬ — ударить врага на карте. Основное действие, одно за раунд.

        Здесь сходится всё, что делает бой боем: дальность и прямая видимость (поле),
        бросок попадания против КД (правила), урон (кубик сервера) и снятие фигурки
        с поля при нуле здоровья (состояние). Модель не участвует НИ В ЧЁМ из этого —
        она получает готовый факт через remember_mechanics и описывает его словами.

        Порядок проверок — от самой дешёвой к самой дорогой и от самой понятной игроку
        к самой технической: бой идёт, я на карте, цель существует, действие ещё есть,
        достаю ли я до неё. Иначе игрок получал бы «слишком далеко» в ответ на удар
        вне боя.

        Факт кладётся в механику ДО генерации прозы (это и есть ответ на «нейросеть
        должна понимать когда попала, а когда нет ещё до события сервера»): иначе
        рассказчик напишет «гоблин взмахом поранил Аню» там, где код посчитал промах.

        unarmed=True — это /punch, удар кулаком (этап 29). Одна команда на оба случая
        намеренно: право на удар, поиск цели, трата действия и объявление факта у них
        совпадают полностью, а различаются только формула, характеристика и досягаемость,
        и всё это решает признак, идущий сквозь resolve_attack. Вторая реализация удара
        разошлась бы с первой на первой же правке — ровно так уже случилось с реакцией
        (см. MEASUREMENTS, этап 26).
        """
        player = self.state["players"].get(name)
        if player is None:
            await self.send(writer, {"type": "error", "message": "Тебя нет в списке игроков."})
            return
        battle, units, me, refusal = self.battle_stand(name)
        if refusal:
            await self.send(writer, {"type": "error",
                                     "message": refusal.replace("Бой не идёт.",
                                                                "Бой не идёт — бить некого.")})
            return
        argument = " ".join(argument.split())
        keyword = "/punch" if unarmed else "/attack"
        if not argument:
            foes = ", ".join(unit_name for unit_name, unit in units.items()
                             if not unit.get("is_player")) or "никого"
            await self.send(writer, {"type": "error",
                                     "message": f"Формат: {keyword} ЦЕЛЬ. На поле: {foes}."})
            return
        # Потраченное действие проверяется РАНЬШЕ поиска цели. Иначе игрок, уже ударивший
        # и добивший противника, получал бы на вторую попытку «такого врага нет» — ответ
        # формально верный и полностью бесполезный: причина не в имени, а в том, что бить
        # уже нечем. Право на удар важнее того, по кому именно бьют.
        if name in self.acted_this_round:
            await self.send(writer, {"type": "error", "message": self.action_refusal(name)})
            return
        target = enemy_unit_name(units, argument)
        foe = units.get(target) if target else None
        if not isinstance(foe, dict):
            foes = ", ".join(unit_name for unit_name, unit in units.items()
                             if not unit.get("is_player")) or "никого"
            await self.send(writer, {"type": "error",
                                     "message": f"«{argument}» нет на поле. Есть: {foes}."})
            return
        # Кулаком бьют вплотную всегда, чем бы ни был занят слот оружия: лучник,
        # ударивший рукой, не стреляет — и досягаемость у него не лучная.
        ranged = False if unarmed else player_ranged(player)
        # Боеприпас проверяется ДО броска и до траты действия: «выстрелил из лука без
        # стрел» — ровно тот лудонарративный диссонанс, против которого работает весь
        # этот этап. Отказ идёт раньше spend_action, потому что действие не потрачено:
        # игрок ничего не сделал, и наказывать его раундом за отсутствие стрел незачем —
        # пусть ударит тем же действием в ближнем бою.
        ammo = weapon_ammo(player) if ranged else {"needs": "", "have": 0}
        if ammo["needs"] and not ammo["have"]:
            await self.send(writer, {"type": "error",
                                     "message": f"Стрелять нечем: нужны {ammo['needs']}. "
                                                f"Купи их у торговца, ударь кулаком "
                                                f"(/punch ЦЕЛЬ) или бей в ближнем бою."})
            return
        ok, reason = can_attack(battle, me.get("pos"), foe.get("pos"), player, ranged)
        if not ok:
            await self.send(writer, {"type": "error",
                                     "message": "Атака не вышла: "
                                                + self.attack_refusal(reason, target,
                                                                      attack_reach(player, ranged))})
            return
        self.spend_action(name, f"удар кулаком по {target}" if unarmed
                          else f"удар по {target}")
        # Боеприпас тратится на ВЫСТРЕЛ, а не на попадание: промах уносит стрелу так же,
        # как попадание. Расход идёт единственным путём (spend_item), тем же, которым
        # тратятся заряды зелья, — своей арифметики у боеприпаса быть не должно.
        if ammo["needs"]:
            index = match_inventory(player, ammo["needs"])
            if index is not None:
                spend_item(player, index)
        await self.deal_attack(player, name, target, foe, ranged, unarmed=unarmed)
        save_state(self.state)
        await self.send_state()

    async def punch_cmd(self, writer, name, argument):
        """/punch ЦЕЛЬ — ударить кулаком, даже если оружие в руках.

        Отдельная команда, а не флаг у /attack, потому что для игрока это отдельная
        кнопка в витрине атак, и клиент шлёт её тем же аппаратом прицеливания, что
        заклинания. Вся работа — в attack_cmd: здесь только имя.
        """
        await self.attack_cmd(writer, name, argument, unarmed=True)

    async def deal_attack(self, attacker, attacker_name, target, defender, ranged,
                          unarmed=False):
        """Один удар игрока по врагу: бросок, урон, снятие с поля. Объявляет и запоминает.

        Отдельно от команды, потому что тем же путём пойдут заклинания с атакой: команда
        занимается правом на удар, а этот метод — самим ударом.
        """
        result = resolve_attack(attacker, defender, ranged=ranged, unarmed=unarmed)
        attack = result["attack"]
        weapon = "удар кулаком" if unarmed else ("выстрел" if ranged else "удар")
        head = (f"{attacker_name}, {weapon} по {target}: "
                f"d20={attack['roll']}{attack['modifier']:+d} = {attack['total']} "
                f"против КД {attack['dc']}")
        if not result["ok"]:
            tail = " — натуральная 1, промах" if attack["crit_fail"] else " — промах"
            await self.system(head + tail + ".")
            # Промах ТОЖЕ уходит в промпт, и это главное в шаге 3: без него рассказчик
            # опишет ранение там, где его не было.
            self.remember_mechanics(f"{attacker_name} промахнулся по {target} "
                                    f"({weapon} не достиг цели) — опиши промах, "
                                    f"раны у {target} нет.")
            self.log_battle(f"{attacker_name}: {weapon} по {target} — промах.")
            return result
        crit = " — КРИТ!" if attack["crit_success"] else ""
        dice = "+".join(str(d) for d in result["damage_dice"])
        bonus = f"{result['damage_bonus']:+d}" if result["damage_bonus"] else ""
        hurt = apply_unit_hp(self.state.get("battle") or {}, target, -result["damage"])
        await self.system(f"{head}{crit} — попадание. Урон {result['formula']} "
                          f"({dice}){bonus} = {result['damage']}.")
        if hurt.get("dead"):
            await self.system(f"{target} падает и больше не встаёт.")
            self.remember_mechanics(f"{attacker_name} убил {target}: {result['damage']} "
                                    f"урона, {target} мёртв и снят с поля. НЕ описывай "
                                    f"его дальнейших действий.")
            self.log_battle(f"{attacker_name}: {weapon} по {target} — {result['damage']} "
                            f"урона, {target} убит.")
        elif hurt.get("ok"):
            self.remember_mechanics(f"{attacker_name} попал по {target}: "
                                    f"{result['damage']} урона, {target} ещё жив. "
                                    f"Опиши попадание, но НЕ меняй это число.")
            # В логе состояние цели СЛОВОМ, а не числами: лог читают обе модели, а hp
            # врага им не показывают — этот запрет держится с шага 2 боевой базы.
            wound = self.wound_mark(target)
            self.log_battle(f"{attacker_name}: {weapon} по {target} — {result['damage']} "
                            f"урона{wound}.")
        else:
            # У врага нет чисел здоровья (старый сейв или /enemy до шага 3). Факт всё
            # равно нужен: попадание случилось, и рассказчик о нём знать обязан.
            self.remember_mechanics(f"{attacker_name} попал по {target}: "
                                    f"{result['damage']} урона.")
            self.log_battle(f"{attacker_name}: {weapon} по {target} — "
                            f"{result['damage']} урона.")
        return result

    async def disengage_cmd(self, writer, name, argument=""):
        """/disengage — Отход. Действие раунда: движение больше не провоцирует атак.

        Это ответ на кайтинг ПО ПРАВИЛАМ, а не запретом (в 5e движение законно разрывать
        вокруг действия, и запрещать это неверно). Хочешь уйти от врага безнаказанно —
        трать на это действие и не бей в этом раунде. Хочешь ударить и убежать — получишь
        провоцированную атаку в спину.

        Отход не даёт ни лишних шагов, ни скорости: он снимает ровно реакции противников.
        """
        player = self.state["players"].get(name)
        if player is None:
            await self.send(writer, {"type": "error", "message": "Тебя нет в списке игроков."})
            return
        _battle, _units, me, refusal = self.battle_stand(name)
        if refusal:
            await self.send(writer, {"type": "error",
                                     "message": refusal.replace(
                                         "Бой не идёт.",
                                         "Бой не идёт — отходить не от кого.")})
            return
        if name in self.acted_this_round:
            await self.send(writer, {"type": "error", "message": self.action_refusal(name)})
            return
        self.spend_action(name, "отход")
        self.disengaged.add(name)
        left = self.movement_left(name)
        speed = (me.get("speed") or BATTLE_DEFAULT_SPEED)
        left = speed if left is None else left
        await self.system(f"{name} отходит: до конца раунда его перемещение не вызывает "
                          f"ответных атак (осталось шагов: {left}).")
        self.remember_mechanics(f"{name} совершил Отход: он разрывает дистанцию "
                                f"осторожно, не подставляясь, и ответных ударов по нему "
                                f"не будет. Опиши осторожный отход, а не бегство.")
        self.log_battle(f"{name}: отход (движение без ответных атак).")
        save_state(self.state)
        await self.send_state()

    def provoked_attacks(self, origins=None, disengaged=None, used=None):
        """Кто у кого спровоцировал атаку своим движением. Возвращает список пар.

        Правило (5e, Opportunity Attack, упрощённое до пары «где стоял → где стоит»):
        если существо ПОКИНУЛО зону досягаемости ближнего боя противника, тот вправе
        ударить в ответ. Один раз за раунд на каждого — это реакция, и она общая с Щитом.

        origins / disengaged / used — данные ЗАКАНЧИВАЮЩЕГОСЯ раунда. По умолчанию берутся
        текущие счётчики сервера, и так их читают команды и тесты. Но `resolve_round`
        передаёт СНИМОК, и это не украшение, а исправление дыры (этап 26): счётчики раунда
        обнуляются в начале разрешения, чтобы игроки могли заявляться на новый раунд, пока
        генерируется проза, — то есть к моменту расчёта реакций `round_origin` был уже
        пуст. Провокация за уход игрока не срабатывала ВООБЩЕ НИКОГДА, и живая партия
        увидела ровно это: «когда я отбегал от них, я должен был получить атаку по реакции,
        но я смог убежать».

        Путь между двумя клетками НЕ разбирается, и это осознанное упрощение. Разбирать
        его нельзя по устройству игры: игрок примеряет клетки сколько угодно раз
        (move_anchor), то есть «путь» — это не то, что он прошёл, а то, что он щёлкал.
        Пара «клетка начала раунда → клетка конца» проверяема и объяснима: был рядом,
        стал далеко — получил в спину.

        Провокация СИММЕТРИЧНА: игрок бьёт врага, которого тактик уводит из-под меча,
        точно так же, как враг бьёт уходящего игрока. Иначе умный противник получил бы
        право безнаказанно кайтить отряд — тот самый дефект, только с другой стороны.

        Дальнобойные не провоцируют: в 5e ответный удар — это удар ближнего боя. Стрелок,
        стоящий в десяти клетках, не «достаёт» уходящего.

        ПОЗИЦИЯ НАБЛЮДАТЕЛЯ берётся на МОМЕНТ ЧУЖОГО ШАГА, а не на конец раунда (этап 26).
        Внутри раунда игроки двигаются раньше врагов, поэтому:
          — игрок уходит → враг ещё стоит там, где стоял в начале раунда (enemy_before);
          — враг уходит → игрок уже стоит там, где закончил своё перемещение (текущая клетка).
        Иначе погоня отменяла бы удар, который враг заработал в тот миг, когда цель
        открылась: тактик ведёт врага следом, `now_close` снова становится истинным, и
        провокация исчезает.
        """
        battle = self.state.get("battle") or {}
        if not (battle.get("active") and battle.get("ready")):
            return []
        origins = self.round_origin if origins is None else origins
        disengaged = self.disengaged if disengaged is None else disengaged
        used = self.reaction_used if used is None else used
        units = battle.get("units") or {}
        players = self.state.get("players") or {}
        pairs = []
        # Кто откуда ушёл: игроки — от позиции начала раунда, враги — от позиции до
        # своего хода. Оба источника пишутся там, где движение применяется.
        movers = {}
        for mover, origin in origins.items():
            if mover in units and isinstance(origin, list):
                movers[mover] = origin
        for mover, origin in self.enemy_before.items():
            if mover in units and isinstance(origin, list):
                movers[mover] = origin
        for mover, origin in movers.items():
            unit = units.get(mover)
            if not isinstance(unit, dict):
                continue
            here = list((unit.get("pos") or [])[:2])
            if not here or here == list(origin[:2]):
                continue  # не двигался — провоцировать нечем
            if mover in disengaged:
                continue  # Отход: движение не вызывает ответных атак
            mover_is_player = bool(unit.get("is_player"))
            for watcher_name, watcher in units.items():
                if watcher_name == mover:
                    continue
                if bool(watcher.get("is_player")) == mover_is_player:
                    continue  # свои друг друга не провоцируют
                if watcher.get("is_player"):
                    card = players.get(watcher_name)
                    if not isinstance(card, dict) or not can_act(card):
                        continue  # лежащий не бьёт в ответ
                elif not is_enemy_unit(watcher):
                    continue  # у врага нет боевых чисел — бить ему нечем
                if watcher_name in used:
                    continue  # реакция за раунд одна, и она общая с Щитом
                # Где стоял наблюдатель, когда мимо него проходили. Для врага это клетка
                # ДО его собственного хода: игрок ушёл раньше, чем тактик повёл погоню,
                # и удар в спину заработан именно тогда. Для игрока — текущая клетка: он
                # своё перемещение уже сделал, враг двигается после него.
                if mover_is_player:
                    watch_pos = self.enemy_before.get(watcher_name) \
                        or watcher.get("pos")
                else:
                    watch_pos = watcher.get("pos")
                # Был в зоне ближнего боя и вышел из неё. Обе проверки по МЕЛЬКОМУ
                # радиусу: провоцирует уход из-под меча, а не выход из зоны обстрела.
                was_close, _r1 = can_reach_cell(battle, watch_pos, origin,
                                                rules.MELEE_REACH)
                now_close, _r2 = can_reach_cell(battle, watch_pos, here,
                                                rules.MELEE_REACH)
                if was_close and not now_close:
                    pairs.append((watcher_name, mover))
                    used[watcher_name] = mover
        return pairs

    async def resolve_reactions(self, origins=None, disengaged=None, used=None):
        """Проводит провоцированные атаки за обе стороны. Возвращает список исходов.

        Вызывается ОДИН раз за раунд, в разрешении, после ходов врагов: только к этому
        моменту известны конечные позиции всех, а значит и то, кто откуда ушёл.

        Считать реакцию на клик нельзя: примерка клеток бесплатна и повторяема, и
        ответный удар прилетал бы за каждое нажатие мыши.

        origins / disengaged / used — снимок счётчиков заканчивающегося раунда; см.
        provoked_attacks. Обнулённые счётчики нового раунда сюда передавать нельзя:
        провокация тогда не находится вовсе.
        """
        pairs = self.provoked_attacks(origins, disengaged, used)
        if not pairs:
            return []
        battle = self.state.get("battle") or {}
        units = battle.get("units") or {}
        players = self.state.get("players") or {}
        done = []
        for watcher_name, mover in pairs:
            watcher = units.get(watcher_name)
            target = units.get(mover)
            if not isinstance(watcher, dict) or not isinstance(target, dict):
                continue
            await self.system(f"{mover} выходит из-под удара {watcher_name} — "
                              f"провоцированная атака (реакция).")
            # Сам ПОВОД уходит в промпт и в журнал отдельной строкой, а не только исход.
            # Иначе рассказчик видит «Гоблин попал по Аня» и описывает это как обычный
            # замах, тогда как случилось другое: она открылась, разрывая дистанцию.
            # Причина удара — половина его смысла в тексте.
            self.remember_mechanics(f"{mover} разорвал дистанцию и открылся: "
                                    f"{watcher_name} бьёт вслед уходящему "
                                    f"(провоцированная атака, реакция).")
            self.log_battle(f"{watcher_name}: удар вслед уходящему {mover}.")
            if watcher.get("is_player"):
                card = players.get(watcher_name)
                if not isinstance(card, dict):
                    continue
                # Игрок бьёт уходящего врага тем же путём, что и по своей заявке:
                # deal_attack объявляет, применяет урон и кладёт факт в промпт.
                await self.deal_attack(card, watcher_name, mover, target, False)
                done.append((watcher_name, mover))
                continue
            card = players.get(mover)
            if not isinstance(card, dict):
                continue
            result = resolve_attack(watcher, card, ranged=False)
            attack = result["attack"]
            head = (f"{watcher_name}, удар в спину по {mover}: "
                    f"d20={attack['roll']}{attack['modifier']:+d} = {attack['total']} "
                    f"против КД {attack['dc']}")
            if not result["ok"]:
                await self.system(head + " — промах.")
                self.remember_mechanics(f"{watcher_name} ударил вслед уходящему {mover} "
                                        f"и промахнулся — опиши промах, раны у {mover} нет.")
                self.log_battle(f"{watcher_name}: удар вслед по {mover} — промах.")
                done.append((watcher_name, mover))
                continue
            crit = " — КРИТ!" if attack["crit_success"] else ""
            await self.system(f"{head}{crit} — попадание.")
            await self.hurt_player(mover, result["damage"], watcher_name)
            self.log_battle(f"{watcher_name}: удар вслед по {mover} — "
                            f"{result['damage']} урона.")
            done.append((watcher_name, mover))
        if done:
            save_state(self.state)
        return done

    async def hurt_player(self, name, damage, actor):
        """Применяет к игроку урон, ПОСЧИТАННЫЙ КОДОМ. Возвращает результат apply_hp.

        Отдельный путь нужен из-за одного предохранителя: apply_hp с trusted=False
        отклоняет дельту больше максимума здоровья. Он стоит там против ВЫДУМАННЫХ чисел
        рассказчика («-40 за царапину») и для них верен, но урон, брошенный сервером,
        законно бывает больше запаса персонажа: Огненный шар это 8d6, то есть до 48, а у
        волшебника пятого уровня около двадцати. Огр с 2d8+4 так же перебивал максимум
        персонажа первого уровня. В обоих случаях игрок видел «урон не применён» и не
        получал ничего — механика молча щадила его вместо того, чтобы убить.

        Поэтому здесь trusted=True, но смерть по-прежнему уважается: мёртвого добивать
        нечем, и этот случай отсекается ДО вызова, а не снятием второго предохранителя.
        Кубик кинул код — его результат не подлежит проверке на правдоподобие; чего
        нельзя, так это трогать того, кто уже вне игры.
        """
        card = (self.state.get("players") or {}).get(name)
        if not isinstance(card, dict):
            return {"ok": False, "reason": "нет карточки"}
        if state_of(card) == DEAD:
            return {"ok": False, "reason": HP_DEAD}
        result = apply_hp(card, -int(damage), trusted=True)
        if result["ok"]:
            # В журнал (этап 34): урон, посчитанный кодом, не оставлял в файле ни строки,
            # и в разборе живой партии единственный НАСТОЯЩИЙ урон по игроку пришлось
            # восстанавливать обратным счётом от хитов в сейве. Броски и попадания уходили
            # только в чат игроку и в battle_log внутри сейва.
            diag.info(f"урон: {actor} → {name}, {int(damage)} (бросок кода), "
                      f"стало {result.get('hp')}/{result.get('max_hp')}")
            diag.count("попаданий по игрокам")
            # Одна формулировка на игрока и на промпт, как у урона рассказчика и /hp:
            # так сцена не разойдётся с числами.
            await self.announce_hp(name, result, source="attack", actor=actor)
        else:
            diag.warn(f"урон по {name} от {actor} не применён ({result.get('reason')})")
            await self.system(f"Урон по {name} не применён "
                              f"({self.hp_refusal(name, result)}).")
        return result

    async def enemy_attacks(self):
        """Враги бьют игроков. Возвращает список объявлений, уже разосланных.

        Вызывается в разрешении раунда ПОСЛЕ ходов противников и ДО генерации прозы.
        «До прозы» — требование связности, то же, из-за которого спасброски уходят
        в промпт заранее: модель обязана знать, попал ли гоблин, ПРЕЖДЕ чем описывать
        его замах, иначе получается «гоблин взмахом поранил Аню» при механическом промахе.

        «После ходов» — исправление этапа 26. Раньше удары стояли первыми, и враг бил
        с клетки, в которую пришёл в ПРОШЛОМ раунде: подошёл — бьёт в следующем. Живая
        партия прочитала это как поломку, и справедливо: «когда они дошли до меня, они
        должны были ударить сразу, но этого не случилось». В 5e ход существа — это
        перемещение И действие, а не два раунда, поэтому подошедший враг бьёт тем же
        раундом, с той клетки, куда шагнул.

        Цель выбирает КОД, а не модель: ближайший достижимый игрок в сознании. Лежащих
        не добивают — в 5e это возможно, но в живой игре означает мгновенную смерть без
        шанса на помощь, а три раунда агонии существуют ровно для того, чтобы отряд успел.
        """
        battle = self.state.get("battle") or {}
        if not (battle.get("active") and battle.get("ready")):
            return []
        units = battle.get("units") or {}
        players = self.state.get("players") or {}
        done = []
        for foe_name, foe in list(units.items()):
            if foe.get("is_player") or not is_enemy_unit(foe):
                continue
            ranged = bool(foe.get("ranged"))
            # Намерение ЭТОГО раунда: с этапа 26 ходы применяются раньше ударов, поэтому
            # слово и шаг относятся к одному ходу — враг, который только что ушёл в укрытие
            # или разорвал дистанцию, в рукопашную не бросается. Это единственное место,
            # где слово от модели ВЛИЯЕТ на механику, и влияние узкое: ближний боец
            # с намерением отхода не атакует. Дальнобойный стреляет из укрытия — для него
            # «держит дистанцию» и есть его работа.
            #
            # Соврать этим словом больше нельзя: verify_intent сверил его с фактическим
            # шагом, и «держит дистанцию» вплотную к герою уже превратилось в «атакует».
            # До той сверки враг получал право не бить, стоя в рукопашной, — ровно то,
            # на что пожаловалась живая партия.
            intent = (self.enemy_intents.get(foe_name) or (None, None))[0]
            if not ranged and intent in AWAY_INTENTS:
                continue
            reachable = []
            for target_name, unit in units.items():
                if not unit.get("is_player"):
                    continue
                target = players.get(target_name)
                if not isinstance(target, dict) or not can_act(target):
                    continue
                ok, _reason = can_attack(battle, foe.get("pos"), unit.get("pos"),
                                         foe, ranged)
                if ok:
                    reachable.append((cell_distance(foe.get("pos"), unit.get("pos")),
                                      target_name))
            if not reachable:
                # В журнал (этап 34), потому что это самое частое «а почему враг ничего
                # не сделал». В живой партии голем два раунда подряд получал от тактика
                # «сближается», но становился в трёх-пяти клетках от отряда, а рукопашная
                # достаёт на одну: молчаливый continue выглядел как сломанная механика,
                # хотя механика как раз работала. Уровень DEBUG: в бою таких строк по
                # одной на врага за раунд, и в обычном журнале они бы шумели.
                diag.debug(f"{foe_name}: бить некого — досягаемых целей нет "
                           f"({'дальний' if ranged else 'ближний'}, клетка {foe.get('pos')})")
                continue
            # Ближайший, при равенстве — первый по порядку юнитов. Детерминированно:
            # иначе один и тот же расклад давал бы разные цели в двух прогонах.
            reachable.sort(key=lambda pair: pair[0])
            target_name = reachable[0][1]
            target = players[target_name]
            result = resolve_attack(foe, target, ranged=ranged)
            attack = result["attack"]
            weapon = "выстрел" if ranged else "удар"
            head = (f"{foe_name}, {weapon} по {target_name}: "
                    f"d20={attack['roll']}{attack['modifier']:+d} = {attack['total']} "
                    f"против КД {attack['dc']}")
            if not result["ok"]:
                tail = " — натуральная 1, промах" if attack["crit_fail"] else " — промах"
                await self.system(head + tail + ".")
                diag.info(head + tail)
                diag.count("промахов врагов")
                self.remember_mechanics(f"{foe_name} атаковал {target_name} и промахнулся "
                                        f"— опиши промах, раны у {target_name} нет.")
                self.log_battle(f"{foe_name}: {weapon} по {target_name} — промах.")
                done.append((foe_name, target_name, False))
                continue
            crit = " — КРИТ!" if attack["crit_success"] else ""
            await self.system(f"{head}{crit} — попадание.")
            diag.info(f"{head}{crit} — попадание")
            await self.hurt_player(target_name, result["damage"], foe_name)
            done.append((foe_name, target_name, True))
        if done:
            save_state(self.state)
        return done

    def spell_cell(self, units, rest, name):
        """Разбирает цель заклинания-по-клетке: «X Y» или имя врага. (клетка, отказ).

        Имя врага принимается наравне с координатами намеренно: «/cast Огненный шар
        Гоблин» — самая естественная запись у стола, а взрыв всё равно ложится в клетку,
        где этот гоблин стоит. Игроков по имени наводить НЕЛЬЗЯ: своих задевает только
        площадь, и делать союзника точкой прицела значило бы приглашать к опечатке,
        которая сожжёт отряд.
        """
        parts = rest.split()
        if len(parts) >= 2:
            try:
                return [int(parts[0]), int(parts[1])], ""
            except ValueError:
                pass
        target = enemy_unit_name(units, rest)
        foe = units.get(target) if target else None
        if isinstance(foe, dict) and isinstance(foe.get("pos"), list):
            return list(foe["pos"][:2]), ""
        return None, (f"Куда наводим? Формат: /cast {name} X Y "
                      f"или /cast {name} ИМЯ_ВРАГА.")

    async def cast_spell_cmd(self, writer, name, argument):
        """/cast Заклинание [ЦЕЛЬ | X Y] [!] — применить заклинание. Кнопка витрины шлёт её же.

        Порядок здесь важнее, чем в любой другой команде, потому что заклинание СТОИТ
        манны, и списывать её раньше проверок значило бы брать плату за то, чего не было:

        1. заклинание есть в книге (match_spell — имя многословно, отделить его от цели
           можно только зная каталог);
        2. круг открыт уровнем и манны хватает (can_cast, БЕЗ списания);
        3. действие раунда ещё не потрачено (или реакция — для заклинаний-реакций);
        4. цель законна: существо, клетка, дальность, прямая видимость;
        5. предупреждение о своих в площади и подтверждение;
        6. и только теперь cast_spell — списание манны и бросок урона.

        Мгновенно, а не в конце раунда (решение пользователя): симметрично /attack.
        Движение при этом делится действием — см. spend_action.

        Факт уходит в промпт ДО генерации прозы, как и у удара: рассказчик обязан знать,
        кто сгорел, прежде чем описывать вспышку.
        """
        player = self.state["players"].get(name)
        if player is None:
            await self.send(writer, {"type": "error", "message": "Тебя нет в списке игроков."})
            return
        argument = " ".join(argument.split())
        if not argument:
            known = ", ".join(player.get("spells") or []) or "ничего"
            await self.send(writer, {"type": "error",
                                     "message": f"Формат: /cast Заклинание [ЦЕЛЬ|X Y]. "
                                                f"Изучено: {known}."})
            return
        # Подтверждение дружественного огня приезжает тем же текстом с «!» на конце:
        # клиент пересылает команду целиком, и второй формат сообщения не нужен.
        confirmed = argument.endswith("!")
        if confirmed:
            argument = argument[:-1].strip()
        info, rest = match_spell(player, argument)
        if info is None:
            known = ", ".join(player.get("spells") or []) or "ничего"
            await self.send(writer, {"type": "error",
                                     "message": f"«{argument}» не в твоих изученных "
                                                f"заклинаниях. Изучено: {known}."})
            return
        _info, refusal = can_cast(player, info["name"])
        if refusal is not None:
            if refusal.get("reason") == "circle_locked":
                await self.send(writer, {"type": "error",
                                         "message": f"Круг {refusal['circle']} тебе ещё "
                                                    f"не доступен на {player.get('level', 1)}-м "
                                                    f"уровне."})
            elif refusal.get("reason") == "no_mana":
                await self.send(writer, {"type": "error",
                                         "message": f"Манны не хватает: нужно "
                                                    f"{refusal.get('cost', '?')}, у тебя "
                                                    f"{player.get('mana', 0)}."})
            else:
                await self.send(writer, {"type": "error",
                                         "message": f"«{argument}» не в твоих изученных "
                                                    f"заклинаниях."})
            return
        # Экономика действий (этап 21, пункт 6). Заговор круга 0 тратит действие тоже:
        # «включая заговоры круга 0» — решение пользователя. Заклинание-реакция (Щит)
        # тратит РЕАКЦИЮ: в 5e это другая ячейка, и позволить магу за раунд и ударить
        # уходящего, и закрыться значило бы отдать ему два хода.
        #
        # ВНЕ БОЯ действия не считаются, и это не поблажка. Раунд мирной сцены — единица
        # рассказа произвольной длины («идём по коридору полчаса»), а не шесть секунд
        # схватки; запрещать в нём второе заклинание значило бы мерить разговор боевыми
        # шестью секундами. Экономика действий включается вместе с полем — там, где
        # у неё есть смысл.
        battle, units, me, stand_refusal = self.battle_stand(name)
        on_field = not stand_refusal
        reaction = str(info.get("type") or "action") == "reaction"
        if on_field and reaction:
            if name in self.reaction_used:
                await self.send(writer, {"type": "error",
                                         "message": f"Реакция на этот раунд уже "
                                                    f"израсходована "
                                                    f"({self.reaction_used[name]})."})
                return
        elif on_field and name in self.acted_this_round:
            await self.send(writer, {"type": "error", "message": self.action_refusal(name)})
            return
        kind = spell_target(info)
        radius = spell_radius(info)
        center = None
        victim = ""
        # Наводить есть куда только на поле. Без карты заклинание остаётся ФАКТОМ для
        # рассказчика: цель описана прозой, и код не должен выдумывать координаты того,
        # чего нет на сетке. Так /cast работал до этапа 21, и мирные сцены этим живут.
        if on_field and kind in (TARGET_UNIT, TARGET_CELL):
            reach = spell_range(info)
            if kind == TARGET_UNIT:
                victim = enemy_unit_name(units, rest) or ""
                foe = units.get(victim) if victim else None
                if not isinstance(foe, dict):
                    foes = ", ".join(unit_name for unit_name, unit in units.items()
                                     if not unit.get("is_player")) or "никого"
                    await self.send(writer, {"type": "error",
                                             "message": f"Кого целим? Формат: /cast "
                                                        f"{info['name']} ЦЕЛЬ. На поле: "
                                                        f"{foes}."})
                    return
                center = list((foe.get("pos") or [])[:2])
            else:
                center, cell_refusal = self.spell_cell(units, rest, info["name"])
                if center is None:
                    await self.send(writer, {"type": "error", "message": cell_refusal})
                    return
            # Геометрия — та же функция, что у удара (can_reach_cell): дальность и стена
            # для заклинания значат ровно то же, что для стрелы.
            #
            # allow_self разрешён площади: шар себе под ноги — законная и очень плохая
            # идея, а «Мистический снаряд» в себя — опечатка.
            ok, reason = can_reach_cell(battle, me.get("pos"), center, reach,
                                        allow_self=bool(radius))
            if not ok:
                where = victim or f"[{center[0]},{center[1]}]"
                await self.send(writer, {"type": "error",
                                         "message": "Заклинание не легло: "
                                                    + self.attack_refusal(
                                                        reason, where, reach,
                                                        what="магия")})
                return
        # Предупреждение о своих (решение пользователя: «да, задевает, можно предупреждать
        # перед применением»). Считает СЕРВЕР и присылает список имён: геометрию знает
        # только он, а клиент не должен угадывать, кого накроет.
        if radius and center is not None and spell_friendly_fire(info) and not confirmed:
            cells = area_cells(battle, center, radius)
            friends = [unit_name for unit_name in units_in_area(battle, cells)
                       if (units.get(unit_name) or {}).get("is_player")]
            if friends:
                listed = ", ".join(friends)
                await self.send(writer, {
                    "type": "confirm",
                    "command": f"/cast {info['name']} {rest} !".replace("  ", " "),
                    "message": f"{info['name']} накроет своих: {listed}. "
                               f"Применять?"})
                return
        result = cast_spell(player, info["name"])
        if not result.get("ok"):
            # Сюда попасть можно только гонкой (манну потратили между can_cast и cast_spell),
            # и молчать об этом нельзя: игрок ждёт заклинания.
            await self.send(writer, {"type": "error",
                                     "message": f"{info['name']} не сработало "
                                                f"({result.get('reason')})."})
            return
        if reaction and on_field:
            self.reaction_used[name] = info["name"]
        elif on_field:
            self.spend_action(name, f"заклинание {info['name']}")
        cost_part = f", {result['cost']} манна" if result["cost"] else " (заговор)"
        damage = result.get("damage")
        dice = "+".join(str(d) for d in result.get("damage_dice") or [])
        head = f"{name} колдует {result['spell']}{cost_part}: {result['description']}"
        if damage and radius and center is not None:
            await self.system(f"{head}. Взрыв в [{center[0]},{center[1]}], урон "
                              f"{result['damage_formula']} ({dice}) = {damage}.")
            await self.deal_area(player, name, result, center)
        elif damage and kind == TARGET_UNIT and victim:
            await self.system(f"{head}. Урон {result['damage_formula']} ({dice}) "
                              f"= {damage}.")
            await self.deal_spell_hit(name, result, victim)
        elif damage:
            # Урон есть, а цели нет (запись каталога без target). Факт всё равно нужен:
            # игроки видели число, и рассказчику молчать о нём нельзя.
            await self.system(f"{head}. Урон {result['damage_formula']} ({dice}) "
                              f"= {damage}.")
            self.remember_mechanics(f"{name} колдует {result['spell']}: "
                                    f"{result['description']}. Нанесено {damage} "
                                    f"{result.get('damage_kind') or ''} урона — "
                                    f"опиши попадание, но НЕ меняй это число.")
        else:
            await self.system(f"{head}.")
            self.remember_mechanics(f"{name} колдует {result['spell']} "
                                    f"({result['description']}).")
            self.log_battle(f"{name}: колдует {result['spell']}.")
        save_state(self.state)
        await self.send_state()

    async def deal_spell_hit(self, caster_name, result, target):
        """Точечное заклинание в одного врага: урон без броска попадания.

        Броска нет намеренно: «Мистический снаряд… не зная промаха» — это его книжное
        свойство, а не упрощение. Когда появится заклинание с атакой, оно пойдёт через
        deal_attack — тот путь уже есть и ждёт именно этого.
        """
        damage = int(result.get("damage") or 0)
        kind = result.get("damage_kind") or ""
        hurt = apply_unit_hp(self.state.get("battle") or {}, target, -damage)
        if hurt.get("dead"):
            await self.system(f"{target} падает и больше не встаёт.")
            self.remember_mechanics(f"{caster_name} убил {target} заклинанием "
                                    f"{result['spell']}: {damage} {kind} урона, "
                                    f"{target} мёртв и снят с поля. НЕ описывай "
                                    f"его дальнейших действий.")
            self.log_battle(f"{caster_name}: {result['spell']} по {target} — "
                            f"{damage} урона, {target} убит.")
            return
        if hurt.get("ok"):
            self.remember_mechanics(f"{caster_name} попал по {target} заклинанием "
                                    f"{result['spell']}: {damage} {kind} урона, "
                                    f"{target} ещё жив. Опиши попадание, но НЕ меняй "
                                    f"это число.")
            self.log_battle(f"{caster_name}: {result['spell']} по {target} — "
                            f"{damage} урона{self.wound_mark(target)}.")
            return
        # У врага нет чисел здоровья (старый сейв). Факт всё равно нужен.
        self.remember_mechanics(f"{caster_name} попал по {target} заклинанием "
                                f"{result['spell']}: {damage} {kind} урона.")
        self.log_battle(f"{caster_name}: {result['spell']} по {target} — {damage} урона.")

    async def deal_area(self, caster, caster_name, result, center):
        """Площадной эффект: спасброски и урон по всем накрытым. Возвращает список исходов.

        Один бросок урона на всю площадь (он уже сделан в cast_spell) — как в 5e: 8d6
        кидаются один раз, а спасбросок каждый бросает свой. Иначе Огненный шар стал бы
        лотереей, в которой один гоблин получает 8, а стоящий рядом 45.

        Спасбросок — вариант Б (решение пользователя): успех делит урон пополам, а не
        отменяет его. Порог считает spell_save_dc от карточки заклинателя, модификатор
        врага приходит одним числом из бестиария или тира (unit_save_bonus).

        Дружественный огонь применяется здесь же: своих ищут тем же units_in_area, и
        разницы между союзником и врагом в геометрии нет — она только в том, каким путём
        едет урон (apply_unit_hp врагу, apply_hp игроку).
        """
        battle = self.state.get("battle") or {}
        damage = int(result.get("damage") or 0)
        kind = result.get("damage_kind") or ""
        radius = int(result.get("radius") or 0)
        cells = area_cells(battle, center, radius)
        friendly = bool(result.get("friendly_fire"))
        dc = spell_save_dc(caster)
        save_stat = result.get("save_stat") or ""
        units = battle.get("units") or {}
        players = self.state.get("players") or {}
        # Список фиксируется ДО применения урона: убитый первым же ударом исчезает из
        # units, и обход по живому словарю потерял бы половину площади.
        caught = [unit_name for unit_name in units_in_area(battle, cells)
                  if friendly or not (units.get(unit_name) or {}).get("is_player")]
        if not caught:
            self.remember_mechanics(f"{caster_name}: {result['spell']} в "
                                    f"[{center[0]},{center[1]}] — в область НИКТО "
                                    f"не попал. Опиши взрыв, который никого не задел.")
            self.log_battle(f"{caster_name}: {result['spell']} в [{center[0]},{center[1]}] "
                            f"— никого не задело.")
            await self.system("В область не попал никто.")
            return []
        done = []
        for unit_name in caught:
            unit = units.get(unit_name)
            if not isinstance(unit, dict):
                continue
            is_player = bool(unit.get("is_player"))
            target_card = players.get(unit_name) if is_player else unit
            saved = False
            if save_stat:
                bonus = None if is_player else unit_save_bonus(unit)
                if not is_player and bonus is None:
                    # У врага нет числа спасброска (старый сейв): считаем провал.
                    # Выдумать ему модификатор код не имеет права — так же, как он не
                    # выдумывает бонус атаки врагу без чисел.
                    bonus = 0
                check = rules.save_check(target_card if is_player else None, dc,
                                         bonus=bonus)
                saved = bool(check["ok"])
                await self.system(f"{unit_name}, спасбросок {save_stat}: "
                                  f"d20={check['roll']}{check['modifier']:+d} = "
                                  f"{check['total']} против {dc} — "
                                  f"{'успех, половина урона' if saved else 'провал'}.")
            hit = max(1, damage // rules.SAVE_HALVES) if saved else damage
            if is_player:
                # Урон площадью законно бывает больше запаса здоровья (8d6 против
                # двадцати хп волшебника), поэтому идёт через hurt_player: обычный
                # предохранитель apply_hp против выдуманных чисел здесь щадил бы игрока.
                await self.hurt_player(unit_name, hit, caster_name)
                done.append((unit_name, hit, saved, False))
                continue
            hurt = apply_unit_hp(battle, unit_name, -hit)
            dead = bool(hurt.get("dead"))
            if dead:
                await self.system(f"{unit_name} падает и больше не встаёт.")
            done.append((unit_name, hit, saved, dead))
        # Факт для рассказчика — ОДНОЙ строкой на всю площадь: кого накрыло и насколько.
        # Иначе он опишет взрыв, задевший «всех вокруг», тогда как код накрыл двоих из
        # пяти, — тот самый лудонарративный разрыв.
        #
        # Строка собрана ПЛОТНО, и каждое сокращение здесь оплачено живым прогоном:
        # `clean_mechanics` режет по MECHANICS_CHARS, а пять накрытых утопленников с
        # именами по четырнадцать символов в предел не влезали — отваливался хвост
        # со списком, то есть самое ценное. Поэтому:
        #
        # - исходы СГРУППИРОВАНЫ, а не перечислены по одному: чисел ровно два (полный
        #   урон и половина у тех, кто увернулся), значит имена можно собрать в группы;
        # - координат взрыва тут НЕТ. Комментатору они запрещены самим промптом («клетки
        #   и числа в прозе не нужны»), а тактику клетка доезжает журналом боя;
        # - запрет стоит ПЕРЕД именами: обрезка рубит конец, и терять она должна имя,
        #   а не правило.
        full = int(damage)
        half = max(1, full // rules.SAVE_HALVES)
        killed = [n for n, _h, _s, dead in done if dead]
        dodged = [n for n, _h, saved, dead in done if saved and not dead]
        struck = [n for n, _h, saved, dead in done if not saved and not dead]
        groups = []
        if killed:
            groups.append(f"убиты: {', '.join(killed)}")
        if struck:
            groups.append(f"{full} урона: {', '.join(struck)}")
        if dodged:
            groups.append(f"увернулись ({half} урона): {', '.join(dodged)}")
        listed = "; ".join(groups)
        self.remember_mechanics(f"{caster_name}: {result['spell']}, урон {kind}. "
                                f"Задело ТОЛЬКО этих, других не добавляй и числа "
                                f"не меняй. {listed}.")
        self.log_battle(f"{caster_name}: {result['spell']} в [{center[0]},{center[1]}] "
                        f"— {listed}.")
        return done

    def inventory_report(self, name):
        """Своя сумка словами. Одна на все предметы: хранилище теперь одно (этап 22)."""
        player = self.state["players"].get(name)
        if not player:
            return "Тебя нет в списке игроков."
        bag = clean_inventory(player.get("inventory"))
        purse = money_line(player.get("gold"))
        if not bag:
            return (f"При себе пусто, в кошеле {purse}. Предметы выдаёт хост командой "
                    f"/give ИМЯ ПРЕДМЕТ, а находки приносит игра.")
        lines = [f"При себе ({len(bag)} из {INVENTORY_LIMIT}), в кошеле {purse}:"]
        for item in bag:
            info = item_info(item["name"]) or {}
            charges = ("не расходуется" if item["uses"] is None
                       else f"осталось {item['uses']}")
            about = info.get("description") or "предмет без описания"
            slot = item_slot(info) if info else ""
            # Порча и мерка называются В СПИСКЕ (этап 25, шаг 3): по этим двум признакам
            # игрок решает, что нести на продажу, и узнавать их из отказа команды было бы
            # поздно. Пометка короткая — подробности печатает клиент в тултипе.
            marks = " [повреждено]" if item["damaged"] else ""
            mark = item_size(info) if info else ""
            if mark and mark != player_size(player):
                marks += f" [не по мерке: {mark}]"
            # Надетое помечается прямо в списке: иначе игрок не отличит меч в руке от
            # меча в мешке, а от этого зависят и урон, и КД. Подсказка команды тоже
            # разная — надетое снимают, ненадетое надевают.
            if slot and worn_name(player, slot) == item["name"]:
                lines.append(f"  {item['name']}{marks} [надето] — {about} ({charges}). "
                             f"/unequip {item['name']}")
            elif slot:
                lines.append(f"  {item['name']}{marks} — {about} ({charges}). "
                             f"/equip {item['name']}")
            elif item_kind(info) == ITEM_VALUABLE:
                # У ценности нет применения вовсе, и подсказывать /use значило бы вести
                # игрока к отказу. Единственное, что с ней делают, — продают.
                lines.append(f"  {item['name']}{marks} — {about}. "
                             f"/sell {item['name']} у торговца")
            else:
                lines.append(f"  {item['name']}{marks} — {about} ({charges}). "
                             f"/use {item['name']} или /pass ИМЯ {item['name']}")
        return "\n".join(lines)

    # ------------------------------------------------------------------
    # СНАРЯЖЕНИЕ (этап 25). Слот заполняется ТОЛЬКО через equip_item/unequip_item —
    # так же, как сумка меняется только через apply_items. Причина та же: КД, урон,
    # дальность и скорость читают слот, и второй путь записи развёл бы их молча.
    # ------------------------------------------------------------------

    EQUIP_REFUSALS = {
        EQUIP_MISSING: "такого предмета у тебя нет.",
        EQUIP_NOT_WEARABLE: "это не надевается — только оружие, доспех и щит.",
        EQUIP_ALREADY: "это уже надето.",
        EQUIP_TWO_HANDED: "щит не взять: в руках двуручное оружие.",
        EQUIP_NOT_WORN: "нечего снимать. Слоты: оружие, доспех, щит.",
        # Мерка (этап 25, шаг 3). Фраза говорит, что вещь ОСТАЁТСЯ у игрока: доспех не
        # по размеру продают или отдают товарищу, и отказ не должен читаться как «выброси».
        # Книжное правило 5e названо прямо, чтобы отказ не выглядел прихотью кода.
        EQUIP_WRONG_SIZE: "не по мерке: доспех шьют под размер тела. Продай его или "
                          "отдай тому, кому он впору.",
    }

    def gear_report(self, name):
        """Что надето и что это даёт. Числа считает сервер и печатает готовыми."""
        player = self.state["players"].get(name)
        if not player:
            return "Тебя нет в списке игроков."
        lines = []
        for slot in EQUIP_SLOTS:
            item = worn_name(player, slot)
            lines.append(f"  {slot}: {item}" if item else f"  {slot}: пусто")
        ammo = weapon_ammo(player)
        tail = ""
        if ammo["needs"]:
            tail = (f" Боеприпас: {ammo['needs']}, осталось {ammo['have']}."
                    if ammo["have"] else
                    f" Боеприпаса нет: нужны {ammo['needs']}, стрелять нечем.")
        return ("Надето:\n" + "\n".join(lines)
                + f"\nКД {armor_class(player)}, урон {unit_damage_formula(player)}, "
                + f"скорость {player_speed(player)}." + tail
                + f"\nМерка: {player_size(player)}"
                + ("" if player.get("size") else " (по умолчанию)")
                + " — /size СЛОВО меняет."
                + "\n/equip ПРЕДМЕТ надеть, /unequip ПРЕДМЕТ|СЛОТ снять.")

    async def equip_cmd(self, writer, name, argument):
        """/equip ПРЕДМЕТ — надеть оружие, доспех или щит.

        Действия НЕ тратит, и это книжно: в 5e взять оружие в руки — бесплатное
        действие, а надеть доспех — минуты вне боя. Мерить это раундами значило бы
        завести таймер, за которым игрок не следит, а злоупотребить нечем: КД от смены
        доспеха посреди боя не вырастет само, доспех сперва надо купить или найти.
        """
        player = self.state["players"].get(name)
        if player is None:
            await self.send(writer, {"type": "error",
                                     "message": "Тебя нет в списке игроков."})
            return
        argument = " ".join(argument.split())
        if not argument:
            wearable = [item["name"] for item in clean_inventory(player.get("inventory"))
                        if item_slot(item["name"])]
            await self.send(writer, {"type": "error",
                                     "message": "Формат: /equip ПРЕДМЕТ. Надеть можно: "
                                                + (", ".join(wearable) or "нечего")})
            return
        result = equip_item(player, argument)
        if not result["ok"]:
            await self.send(writer, {"type": "error",
                                     "message": "Не вышло: " + self.EQUIP_REFUSALS.get(
                                         result["reason"], "не получилось.")})
            return
        # Скорость юнита на карте обязана догнать доспех в тот же миг: подсветка хода
        # рисуется по unit["speed"], и игрок увидел бы шесть клеток, а получил четыре.
        sync_unit_speeds(self.state)
        save_state(self.state)
        tail = ""
        if result["replaced"]:
            tail += f" Снято: {result['replaced']}."
        if result["dropped"]:
            tail += f" Щит убран: {result['dropped']} с двуручным не держат."
        # Объявление ОБЩЕЕ, а не личное: надетое видно со стороны, и отряд вправе знать,
        # кто во что оделся, — той же логикой, по которой это видит рассказчик.
        await self.system(f"{name} берёт: {result['item']} ({result['slot']}).{tail} "
                          f"КД {armor_class(player)}, урон {unit_damage_formula(player)}.")
        await self.send_state()

    async def unequip_cmd(self, writer, name, argument):
        """/unequip ПРЕДМЕТ|СЛОТ — снять надетое. Вещь остаётся в сумке."""
        player = self.state["players"].get(name)
        if player is None:
            await self.send(writer, {"type": "error",
                                     "message": "Тебя нет в списке игроков."})
            return
        argument = " ".join(argument.split())
        if not argument:
            await self.send(writer, {"type": "error",
                                     "message": "Формат: /unequip ПРЕДМЕТ или /unequip "
                                                + "|".join(EQUIP_SLOTS)})
            return
        result = unequip_item(player, argument)
        if not result["ok"]:
            await self.send(writer, {"type": "error",
                                     "message": "Не вышло: " + self.EQUIP_REFUSALS.get(
                                         result["reason"], "не получилось.")})
            return
        sync_unit_speeds(self.state)
        save_state(self.state)
        await self.system(f"{name} убирает {result['item']} ({result['slot']}). "
                          f"КД {armor_class(player)}, урон {unit_damage_formula(player)}.")
        await self.send_state()

    async def size_cmd(self, writer, name, argument):
        """/size СЛОВО — мерка тела для доспехов (этап 25, шаг 3).

        Своя команда, а не поле в /desc, потому что размер РЕШАЕТ механику: по нему
        отказывает надевание, и слово, спрятанное в свободном описании, пришлось бы
        угадывать поиском по тексту — ровно та эвристика, из-за которой у модели отобрали
        блок ДЕЙСТВИЯ.

        Слово свободное: игрок пишет «гном» или «великан», а хранится «маленький» или
        «большой» (clean_size). Незнакомое слово даёт СРЕДНИЙ размер, а не отказ, — это
        человеческая мерка, то есть поведение игры до появления поля.

        Правит только СВОЮ карточку: имя берётся из соединения. Мерка — часть персонажа,
        и менять её другому игроку незачем даже хосту.
        """
        player = self.state["players"].get(name)
        if player is None:
            await self.send(writer, {"type": "error",
                                     "message": "Тебя нет в списке игроков."})
            return
        argument = " ".join(argument.split())
        if not argument:
            await self.send(writer, {"type": "system",
                                     "message": f"Твоя мерка: {player_size(player)}"
                                                + ("" if player.get("size")
                                                   else " (по умолчанию, поле не задано)")
                                                + f". Формат: /size {'|'.join(SIZES)} "
                                                  f"или словом расы («гном», «великан»). "
                                                  f"По мерке шьют доспехи: чужой не надеть."})
            return
        # Через set_size, а не записью в поле: мерка чинит слоты (доспех не по мерке
        # слетает с тела), и правка equipped обязана идти единственным путём — иначе
        # КД считался бы от вещи, которую игрок уже не носит.
        result = set_size(player, argument)
        sync_unit_speeds(self.state)
        save_state(self.state)
        tail = ""
        if result["dropped"]:
            tail = (f" Слетело как не по мерке: {', '.join(result['dropped'])} — "
                    f"вещь осталась в сумке.")
        await self.send(writer, {"type": "system",
                                 "message": f"Мерка: {result['size']}. "
                                            f"КД {armor_class(player)}, надето: "
                                            f"{worn_line(player) or 'ничего'}.{tail}"})
        await self.send_state()
    # ------------------------------------------------------------------
    # ТОРГОВЛЯ (этап 24). Модель отыгрывает торговца прозой, деньги и предметы двигает
    # код: /buy и /sell — единственные пути, как /give и /pass для предметов.
    # ------------------------------------------------------------------

    def trader_here(self, argument=""):
        """Торговец в текущем месте. Возвращает (запись, остаток аргумента).

        Имя торговца ищется в НАЧАЛЕ аргумента, и только если в месте их несколько:
        в лавке с одним торговцем игрок пишет «/buy зелье», и требовать имя там, где
        выбора нет, значило бы наказывать за очевидное. Разбор идёт «самое длинное
        совпадение имени», как у заклинаний в match_spell, — иначе «Борис Кузнец»
        распался бы на имя «Борис» и товар «Кузнец».

        Когда лавок в месте несколько, а имя не названо, спор решает state["trader_now"] —
        лавка из блока ТОРГОВЕЦ этой сцены (этап 34). Единственная точка, через которую
        она попадает в поиск: и витрина, и /shop, и обе сделки ходят сюда.
        """
        traders = self.state.get("traders") or {}
        place = self.state.get("place") or ""
        current = self.state.get("trader_now") or ""
        words = argument.split()
        # Пробуем откусить имя: сначала два слова, потом одно. Больше двух слов в имени
        # торговца не бывает по пределу TRADER_NAME_CHARS и по здравому смыслу.
        for size in (2, 1):
            if len(words) <= size:
                continue
            found = find_trader(traders, place, " ".join(words[:size]))
            if found is not None:
                return found, " ".join(words[size:])
        return find_trader(traders, place, current=current), argument

    def trade_refusal(self, code, **fields):
        """Фраза отказа сделки по коду. Коды живут в state, формулировки здесь — как
        у предметов и здоровья."""
        if code == TRADE_NO_TRADER:
            here = traders_in(self.state.get("traders") or {},
                              place_city(self.state.get("place")))
            if not here:
                # Формулировка честная (этап 26). Раньше здесь стояло «приведите отряд
                # к торговцу в сцене, и он запомнится сам» — и это было неправдой: сам
                # он не запоминался, лавку заводил только хост командой. Теперь путь
                # действительно есть, но зависит он от рассказчика: лавка появляется,
                # когда тот объявит её блоком ТОРГОВЕЦ. Игроку поэтому называются оба
                # пути, а не тот, которого он не контролирует.
                return ("Торговца здесь нет. Скажите рассказчику, что идёте в лавку: "
                        "как он приведёт вас к торговцу, витрина откроется сама. "
                        "Хост может открыть её сразу: /trader ИМЯ РЕМЕСЛО.")
            names = ", ".join(f"{record['name']}"
                              + (f" ({record['place']})" if record.get("place") else "")
                              for record in here)
            return f"Кто именно? Здесь торгуют: {names}. Назови имя: /buy ИМЯ ПРЕДМЕТ."
        if code == TRADE_NO_ITEM:
            return (f"«{fields.get('item')}» у {fields.get('trader')} не найти. "
                    f"Что на витрине — покажет /shop.")
        if code == TRADE_OUT_OF_STOCK:
            return f"«{fields.get('item')}» у {fields.get('trader')} кончился."
        if code == TRADE_NO_MONEY:
            return (f"Не хватает {money_line(fields.get('short') or 0)}: "
                    f"«{fields.get('item')}» стоит {money_line(fields.get('price') or 0)}, "
                    f"а при тебе {money_line(fields.get('have') or 0)}.")
        if code == TRADE_BAG_FULL:
            return (f"Сумка полна: {INVENTORY_LIMIT} предметов. Деньги не тронуты — "
                    f"сначала /drop лишнее.")
        if code == TRADE_NOT_BUYING:
            return (f"«{fields.get('item')}» никто не выкупит: у этой вещи нет книжной "
                    f"цены. Такое можно только /drop.")
        return f"Сделка не вышла ({code})."

    def shop_report(self, name):
        """Витрина словами. Одна на /shop и на подсказки в отказах."""
        player = self.state["players"].get(name)
        purse = money_line((player or {}).get("gold"))
        record, _rest = self.trader_here()
        if record is None:
            return self.trade_refusal(TRADE_NO_TRADER)
        stock = clean_stock(record.get("stock"))
        where = f", {record['place']}" if record.get("place") else ""
        head = f"{record['name']} ({record['city']}{where}). При тебе {purse}."
        if record.get("persona"):
            head += f" {record['persona']}."
        if not stock:
            return head + "\nПолки пусты — сегодня торговать нечем."
        lines = [head, "На витрине:"]
        for line in stock:
            price = trader_price(record, line["name"])
            info = item_info(line["name"]) or {}
            left = "кончился" if not line["count"] else f"{line['count']} шт"
            lines.append(f"  {line['name']} — {money_line(price or 0)}, {left}. "
                         f"{info.get('description') or ''}".rstrip())
        lines.append("Купить: /buy ПРЕДМЕТ. Продать своё: /sell ПРЕДМЕТ "
                     f"(выкуп — половина книжной цены).")
        return "\n".join(lines)

    async def visit_trader(self, record):
        """Отмечает визит и завозит товар, если лавка достаточно долго ждала.

        Зовётся из обеих сделок, а не из показа витрины: «визит» — это сделка (решение
        пользователя), и разглядывание полок ничего не меняет. Иначе игрок открывал бы
        /shop раз в пять раундов и получал завоз бесплатно.

        Завоз объявляется вслух, потому что это ИЗМЕНЕНИЕ МИРА между посещениями: без
        строки в журнале «зелье снова появилось» выглядело бы как сбой памяти лавки.
        """
        brought = restock_trader(record, self.state.get("round") or 0)
        if brought:
            await self.system(f"{record['name']} успел пополнить запасы: "
                              f"{', '.join(brought)}.")
        return brought

    # ------------------------------------------------------------------
    # ДЕБАГ-РЕЖИМ (этап 24). Одна команда /debug со списком сценариев, каждый из которых
    # ставит игру в состояние, до которого иначе пришлось бы играть десять раундов.
    #
    # Почему командами, а не отдельным клиентом (решение пользователя: «в целом меня
    # устраивают команды, с ними я могу из собранного проекта заходить сразу в магазин»):
    # сценарий, поднимающий свой сервер и своё окно, — это ВТОРАЯ реализация игры, и
    # расходиться с первой она начнёт на второй правке. Команда работает внутри той самой
    # сборки, которой играют, и по определению показывает то же, что игра.
    #
    # Сценарии МЕНЯЮТ МИР (место, лавки, кошелёк), поэтому доступны только хосту, как
    # /enemy и /trader. Список сценариев видят все: знать, что такая возможность есть,
    # не опасно.
    # ------------------------------------------------------------------

    # Витрина дебаг-лавки: восемь позиций разного порядка цен (решение пользователя).
    # От факела за медяк до зелья за 50 зм — так на полке сразу видны все три состояния
    # квадрата: по карману, не по карману и кончилось. Последняя позиция намеренно
    # с нулём: пустую полку иначе пришлось бы получать покупкой.
    DEBUG_SHOP_STOCK = (("факел", 3), ("шест", 2), ("фляга масла", 4), ("мех для воды", 2),
                        ("лом", 1), ("зеркальце", 1), ("зелье лечения", 2),
                        ("крюк-кошка", 0))
    # Сколько денег выдать. 50 зм = 5000 медяков: хватит на всё дешёвое и ровно на одно
    # зелье, то есть после покупки зелья остальное станет серым — видно оба состояния.
    DEBUG_PURSE = 50 * GOLD
    # Что положить в сумку для проверки продажи: одна дорогая вещь и одна дешёвая.
    DEBUG_BAG = ("воровские инструменты", "верёвка")
    DEBUG_PLACE = "Эль, рыночная площадь"
    # Имя торговца НЕ «Борис»: так зовут одного из игроков в примерах, и строка «Борис
    # купил у Борис» в журнале читается как ошибка. Дебаг должен быть однозначным.
    DEBUG_TRADER = "Гарен"

    def debug_report(self):
        """Список дебаг-сценариев, по одному на строку.

        Собирается ИЗ ТАБЛИЦЫ DEBUG_SCENARIOS, а не пишется рядом руками: иначе список
        и обработчик разъехались бы ровно так же, как разъезжались справка и диспетчер
        до COMMAND_META (этап 15).
        """
        lines = ["Дебаг-сценарии (только хост, мир меняется сразу):"]
        for keyword, (_handler, about) in sorted(self.DEBUG_SCENARIOS.items()):
            lines.append(f"  /debug {keyword} — {about}")
        lines.append("Всё остальное живёт обычными командами: /shop витрина, "
                     "/buy и /sell сделки, /traders знакомые лавки, /inv сумка.")
        return "\n".join(lines)

    async def debug_cmd(self, writer, name, argument):
        """/debug [СЦЕНАРИЙ] — список дебаг-сценариев или запуск одного из них."""
        keyword = " ".join(argument.split()).lower()
        if not keyword:
            await self.send(writer, {"type": "system", "message": self.debug_report()})
            return
        entry = self.DEBUG_SCENARIOS.get(keyword)
        if entry is None:
            known = ", ".join(sorted(self.DEBUG_SCENARIOS))
            await self.send(writer, {"type": "error",
                                     "message": f"Не знаю сценарий «{keyword}». "
                                                f"Есть: {known}. Список: /debug."})
            return
        if name != self.state.get("host"):
            await self.send(writer, {"type": "error",
                                     "message": "Дебаг-сценарии меняют мир, поэтому "
                                                "доступны только хосту. Список — /debug."})
            return
        await entry[0](self, writer, name)

    async def debug_shop(self, writer, name):
        """Ставит отряд к торговцу: место, лавка с товаром, деньги и вещи на продажу.

        Ставится ЧЕРЕЗ ТЕ ЖЕ единственные пути, что в игре (add_stock, grant_gold,
        apply_items), а не записью в состояние. Иначе дебаг показывал бы состояние,
        которого игра создать не может, — и проверял бы не игру, а сам себя.
        """
        self.state["place"] = clean_place(self.DEBUG_PLACE)
        # Лавка заводится ТЕМ ЖЕ путём, что в игре (open_trader → add_stock), а не записью
        # в состояние. Иначе дебаг показывал бы состояние, которого игра создать не может,
        # то есть проверял бы не игру, а сам себя.
        #
        # Ремесло не называется намеренно: витрина дебага перечислена руками (восемь
        # позиций разного порядка цен), и полка лавочника поверх неё сделала бы картинку
        # случайной. Персона задана — по ней видно, что характер лавки доезжает до промпта.
        record, _laid, _created, _added, _skipped = self.open_trader(
            self.DEBUG_TRADER, goods=[f"{goods} {count}" for goods, count
                                      in self.DEBUG_SHOP_STOCK if count],
            persona="щурится и считает медяки")
        for goods, count in self.DEBUG_SHOP_STOCK:
            if not count:
                # Позиция «кончилось»: положить и снять, а не записать нулём руками.
                # Полка с нулём — это след торговли (см. take_stock), и получаться она
                # должна тем же способом, что в игре.
                add_stock(record, goods, 1)
                take_stock(record, goods, 1)
        # Деньги и вещи получают ВСЕ игроки, а не только хост. Игра многопользовательская,
        # и главное, что нужно проверять в лавке руками, — это как покупка одного видна
        # остальным: купил последнее зелье — у соседа полка опустела в тот же миг. С одним
        # платёжеспособным игроком такую проверку не сделать вовсе.
        for player in self.state["players"].values():
            if not isinstance(player, dict):
                continue
            grant_gold(player, max(0, self.DEBUG_PURSE - clean_money(player.get("gold"))))
            player["inventory"], _changes = apply_items(
                player["inventory"], [{"add": True, "item": goods}
                                      for goods in self.DEBUG_BAG])
        # Тип сцены — торговля: надстройка промпта и без модели ставится честно, а игрок
        # видит бейдж «раунд N · торговля», то есть ровно ту сцену, что в игре.
        self.state["scene_type"] = "торговля"
        save_state(self.state)
        await self.system(f"[дебаг] {name} открыл лавку {self.DEBUG_TRADER}а "
                          f"в «{self.state['place']}»: "
                          f"{len(self.DEBUG_SHOP_STOCK)} позиций на полках, "
                          f"у каждого игрока в кошеле {money_line(self.DEBUG_PURSE)}. "
                          f"Витрина — на сцене, продажа — из инвентаря.")
        await self.send_state()

    # Таблица сценариев: слово → (обработчик, описание для /debug). Единственный
    # источник и для списка, и для запуска — как COMMAND_META для команд.
    DEBUG_SCENARIOS = {
        "shop": (debug_shop, "попасть сразу к торговцу: лавка с товаром, деньги и "
                             "вещи на продажу"),
    }

    async def buy_item(self, writer, name, argument):
        """/buy [ИМЯ] ПРЕДМЕТ — купить у торговца в этом месте.

        Порядок операций здесь ЕДИНСТВЕННО правильный и обратному не подлежит: сначала
        проверяется место в сумке, потом списываются деньги, потом снимается товар.
        Иначе игрок остался бы без денег и без предмета — та же ошибка, от которой
        pass_item проверяет полную сумку получателя ДО снятия у дающего.
        """
        player = self.state["players"].get(name)
        if player is None:
            await self.send(writer, {"type": "error",
                                     "message": "Тебя нет в списке игроков."})
            return
        record, rest = self.trader_here(" ".join(argument.split()))
        if record is None:
            await self.send(writer, {"type": "error",
                                     "message": self.trade_refusal(TRADE_NO_TRADER)})
            return
        item = " ".join(rest.split())
        if not item:
            await self.send(writer, {"type": "system", "message": self.shop_report(name)})
            return
        # Завоз ДО сделки: игрок должен покупать из того склада, который видит после
        # прихода, а не из вчерашнего. Если лавка ждала пять раундов, зелье появится
        # именно сейчас — и купить его можно тем же ходом.
        await self.visit_trader(record)
        line = stock_line(record, item)
        if line is None:
            await self.send(writer, {"type": "error",
                                     "message": self.trade_refusal(
                                         TRADE_NO_ITEM, item=item,
                                         trader=record["name"])})
            return
        if not line["count"]:
            await self.send(writer, {"type": "error",
                                     "message": self.trade_refusal(
                                         TRADE_OUT_OF_STOCK, item=line["name"],
                                         trader=record["name"])})
            return
        price = trader_price(record, line["name"]) or 0
        # Место в сумке проверяется ПОКУПКОЙ ВПУСТУЮ на копии: apply_items — единственный,
        # кто знает про заряды, пределы и дубликаты, и повторять его правила здесь значило
        # бы завести вторую реализацию, которая однажды разойдётся с первой.
        #
        # Копия, а не «применить и откатить»: откат означал бы, что сумка на миг менялась,
        # и любая ошибка между изменением и откатом оставила бы игрока с чужим предметом.
        _probe, changes = apply_items(list(player["inventory"]),
                                      [{"add": True, "item": line["name"]}])
        failed = [change for change in changes if not change["ok"]]
        if failed:
            code = TRADE_BAG_FULL if failed[0]["reason"] in (ITEM_FULL, ITEM_TOO_MANY,
                                                            ITEM_DUPLICATE) else TRADE_NO_ITEM
            await self.send(writer, {"type": "error",
                                     "message": self.item_refusal("тебя", failed[0])
                                     if code == TRADE_NO_ITEM
                                     else self.trade_refusal(TRADE_BAG_FULL)})
            return
        paid = spend_gold(player, price)
        if not paid["ok"]:
            await self.send(writer, {"type": "error",
                                     "message": self.trade_refusal(
                                         TRADE_NO_MONEY, item=line["name"], price=price,
                                         have=paid["left"], short=paid["short"])})
            return
        # Настоящее зачисление — тем же единственным путём, а не записью результата
        # проверки: структурный сторож (stage12) требует, чтобы сумка менялась только
        # вызовом apply_items, и обходить его присваиванием копии было бы ровно тем
        # сортом исключения, из-за которого правило перестаёт быть правилом.
        player["inventory"], _done = apply_items(
            player["inventory"], [{"add": True, "item": line["name"]}])
        take_stock(record, line["name"], 1)
        record["visited"] = self.state.get("round") or 0
        save_state(self.state)
        await self.announce_items([{"name": name, "add": True, "items": [line["name"]],
                                    "actor": record["name"], "source": "buy"}])
        await self.system(f"{name} купил «{line['name']}» у {record['name']} за "
                          f"{money_line(price)}. В кошеле осталось "
                          f"{money_line(paid['left'])}.")
        # Рассказчику — факт сделки БЕЗ описания предмета: сумку он не видит (этап 22),
        # и знать, что именно куплено, ему незачем. Но саму сделку он описать обязан,
        # иначе торговец в прозе продолжит расхваливать товар, который уже продан.
        self.remember_mechanics(f"{name} купил у {record['name']} «{line['name']}» "
                                f"за {money_line(price)} — сделка уже совершена игрой. "
                                f"Опиши её, но НЕ предлагай передать вещь или деньги.")
        await self.send_state()

    async def sell_item(self, writer, name, argument):
        """/sell [ИМЯ] ПРЕДМЕТ — продать свою вещь торговцу за половину книжной цены.

        Торговец денег при себе НЕ хранит (решение пользователя): выкуп не ограничен его
        кошельком, потому что кошелька у него нет вовсе. Ограничение одно — вещь должна
        иметь книжную цену, иначе выкупать нечего.
        """
        player = self.state["players"].get(name)
        if player is None:
            await self.send(writer, {"type": "error",
                                     "message": "Тебя нет в списке игроков."})
            return
        record, rest = self.trader_here(" ".join(argument.split()))
        if record is None:
            await self.send(writer, {"type": "error",
                                     "message": self.trade_refusal(TRADE_NO_TRADER)})
            return
        item = " ".join(rest.split())
        if not item:
            await self.send(writer, {"type": "error",
                                     "message": "Формат: /sell ПРЕДМЕТ. Что при себе — "
                                                "покажет /inv."})
            return
        index = match_inventory(player, item)
        if index is None:
            await self.send(writer, {"type": "error",
                                     "message": self.item_refusal("тебя",
                                                                  {"item": item,
                                                                   "reason": ITEM_MISSING})})
            return
        entry = clean_inventory(player["inventory"])[index]
        goods = entry["name"]
        # Порча снижает выкуп (этап 25, шаг 3): трофей стоит четверть книжной цены, а не
        # половину. Признак берётся у ЭКЗЕМПЛЯРА из сумки, а не у названия: купленный меч
        # и снятый с тела меч зовутся одинаково.
        payout = sell_price(goods, entry["damaged"])
        if not payout:
            await self.send(writer, {"type": "error",
                                     "message": self.trade_refusal(TRADE_NOT_BUYING,
                                                                   item=goods)})
            return
        # Завоз считается и на продаже: визит — это любая сделка, и приходить продавать
        # не должно быть способом заморозить склад лавки.
        await self.visit_trader(record)
        # Снятие через apply_items, как /drop: заряды тратятся по одному, и продать
        # «зелье ×3» значит продать одно зелье.
        player["inventory"], changes = apply_items(player["inventory"],
                                                   [{"add": False, "item": goods}])
        failed = [change for change in changes if not change["ok"]]
        if failed:
            await self.send(writer, {"type": "error",
                                     "message": self.item_refusal("тебя", failed[0])})
            return
        grant_gold(player, payout)
        # На полку товар ложится ЦЕЛЫМ: у витрины признака порчи нет, и заводить его там
        # значило бы держать вторую копию правила цены. Смысл при этом не теряется —
        # торговец вещь починил и перепродаёт как обычную, за книжную цену.
        add_stock(record, goods, 1)
        record["visited"] = self.state.get("round") or 0
        save_state(self.state)
        await self.announce_items([{"name": name, "add": False, "items": [goods],
                                    "actor": record["name"], "source": "sell"}])
        # Порча называется В ОБЪЯВЛЕНИИ: игрок, получивший вчетверо меньше книжной цены,
        # обязан узнать причину — иначе выкуп читается как ошибка счёта.
        spoiled = " (снято с тела, потому дешевле)" if entry["damaged"] else ""
        await self.system(f"{name} продал «{goods}»{spoiled} {record['name']} за "
                          f"{money_line(payout)}. В кошеле "
                          f"{money_line(player.get('gold'))}.")
        self.remember_mechanics(f"{name} продал {record['name']} «{goods}» за "
                                f"{money_line(payout)} — сделка уже совершена игрой. "
                                f"Опиши её, но НЕ предлагай передать вещь или деньги.")
        await self.send_state()

    def open_trader(self, trader_name, trade="", goods=(), persona=""):
        """Заводит или пополняет лавку в ТЕКУЩЕМ месте. Возвращает (запись, полка, новая?).

        Запись None — имя не годится или место сцены неизвестно. ЕДИНСТВЕННЫЙ путь в
        state["traders"]: им ходят все три способа открыть лавку — хостовая команда
        /trader, блок ТОРГОВЕЦ от рассказчика (этап 26) и дебаг-сценарий. Второй путь
        означал бы, что полка раскладывается по двум разным законам, а расходиться им
        негде — TRADE_STOCK один.

        Город и место берутся из state["place"], а не из аргумента: место ставит
        рассказчик маркером МЕСТО, и второй источник правды о том, где отряд, не нужен.

        Полка ремесла раскладывается ОДИН РАЗ, при создании лавки, и через stock_trade
        (то есть через add_stock), а не записью склада напрямую: иначе второй путь
        пополнения разошёлся бы с первым в потолках. Уже лежащее stock_trade не трогает,
        поэтому повторный вызов полку не удваивает.

        Полка НЕ раскладывается, когда товар перечислен явно, а ремесло не названо: тот,
        кто перечислил, уже сказал, чем торгует лавка, и досыпать ему восемь позиций
        «всякой всячины» значило бы переспорить прямое указание.
        """
        city = place_city(self.state.get("place"))
        if not city:
            return None, [], False, [], []
        traders = self.state.setdefault("traders", {})
        spot = place_spot(self.state.get("place"))
        key = trader_key(trader_name, city, spot)
        known_before = key in traders
        record = traders.get(key) or clean_trader({"name": trader_name, "city": city,
                                                   "place": spot, "trade": trade,
                                                   "persona": persona})
        if record is None:
            return None, [], False, [], []
        # Ремесло названо — переписываем: и хост вправе поправить «/trader Гарен бронник»,
        # и рассказчик вправе уточнить ремесло у лавки, которую сам же завёл прошлой сценой.
        # Не названо — остаётся прежнее, а не откатывается к лавочнику: молча стереть
        # ремесло значило бы менять состав будущего завоза.
        if trade:
            record["trade"] = trade
        goods = [good for good in goods if good]
        # Размер поселения (этап 30) берётся из СОСТОЯНИЯ, а не из аргумента, и по той же
        # причине, что город с местом: слово ставит рассказчик меткой РАЗМЕР, и второй
        # источник правды о том, деревня перед отрядом или столица, разошёлся бы с первым.
        laid = stock_trade(record, size=self.state.get("town")) \
            if not known_before and (trade or not goods) else []
        added, skipped = [], []
        for good in goods:
            words = good.split()
            count = 1
            if len(words) > 1 and words[-1].isdigit():
                count = max(1, min(int(words[-1]), TRADER_COUNT_MAX))
                good = " ".join(words[:-1])
            if add_stock(record, good, count):
                added.append(f"{good} ×{count}" if count > 1 else good)
            else:
                skipped.append(good)
        traders[key] = record
        if len(traders) > TRADERS_LIMIT:
            self.state["traders"] = clean_traders(traders)
        # Лавка, к которой отряд подошёл ПРЯМО СЕЙЧАС (этап 34). Ставится здесь, потому
        # что это единственный путь в state["traders"] — и все три способа открыть лавку
        # (блок ТОРГОВЕЦ, /trader хоста, дебаг-сценарий) означают одно и то же: отряд
        # стоит у ЭТОГО прилавка. Без такой памяти вторая лавка в месте гасила витрину
        # обеим (см. find_trader).
        self.state["trader_now"] = record["name"]
        # Запись в журнал ИГРОКА при первой встрече (решение пользователя: «игрок физически
        # не может потерять торговца»). Структурная строка, а не проза: журнал ищется
        # по подстроке, и слово «торговец» в начале даёт готовый фильтр «вбил торговец —
        # увидел всех своих».
        #
        # Известна ВСЕМ (knows=[]), потому что лавка в городе — не тайна: её видит весь
        # отряд, который в эту лавку пришёл.
        if not known_before:
            note = (f"торговец {record['name']}, город {record['city']}"
                    + (f", место {record['place']}" if record.get("place") else ""))
            knowledge, dropped = merge_knowledge(
                self.state["knowledge"],
                [{"text": note, "knows": [], "round": self.state.get("round") or 0}])
            self.state["knowledge"] = knowledge
            if dropped:
                print(f"вытеснено записей журнала по лимиту: {dropped}")
        return record, laid, not known_before, added, skipped

    def apply_scene_traders(self, entries):
        """Лавки из блока ТОРГОВЕЦ рассказчика. Возвращает список объявлений для чата.

        Тот самый шаг, которого не хватало живой партии: игрок отыграл «зашёл в магазин
        закупиться перед приключением» и получил одну прозу, потому что завести торговца
        мог только хост командой. Теперь рассказчик, приведший отряд к лавке, объявляет её
        структурно — и витрина открывается тем же раундом.

        Инвариант «модель предлагает, код решает» тут не нарушен, а применён в полную силу:
        модель называет ровно два слова (имя и ремесло), а всё, чем можно злоупотребить, —
        товар, цены, количество, кошелёк — остаётся за кодом. Полку раскладывает TRADE_STOCK
        по тому же ремеслу, что у хостовой команды. Выдать себе меч этим блоком нельзя:
        меч придётся купить за деньги, которых модель не видит.

        Место обязано быть известно: город берётся из МЕСТО той же сцены. Порядок вызова
        поэтому строгий — после разбора места, до отправки состояния.
        """
        if not entries:
            return []
        if not place_city(self.state.get("place")):
            diag.warn("ТОРГОВЕЦ: место сцены неизвестно, лавку некуда привязать")
            return []
        # Только в торговой сцене (и в мирной): открывать лавку посреди схватки нельзя.
        # Не запрет ради запрета — в бою модель водит противников, и «ТОРГОВЕЦ» там
        # почти наверняка обрывок прошлой сцены, а не лавка на арене.
        if (self.state.get("battle") or {}).get("active"):
            diag.warn("ТОРГОВЕЦ: блок пришёл во время боя — отброшен")
            return []
        news = []
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            trader_name = " ".join(str(entry.get("name") or "").split())
            if not trader_name:
                continue
            # Ремесло через trade_named, а не trader_trade: неопознанное слово должно
            # остаться пустым, чтобы не переписать ремесло уже известной лавки мусором.
            # Новая лавка без опознанного ремесла станет лавочником — это сделает
            # clean_trader, у которого умолчание ровно такое.
            trade = trade_named(entry.get("trade"))
            record, laid, created, _added, _skipped = self.open_trader(trader_name, trade)
            if record is None:
                diag.warn(f"ТОРГОВЕЦ: «{trader_name}» не годится в имя торговца")
                continue
            where = record["city"] + (f", {record['place']}" if record.get("place") else "")
            if created:
                diag.info(f"ТОРГОВЕЦ: лавка {record['name']}, {record['trade']} ({where})"
                          + (f", полка: {', '.join(laid)}" if laid else ""))
                news.append(f"Лавка открыта: {record['name']}, {record['trade']} ({where}). "
                            f"Товар смотри в витрине или командой /shop.")
            else:
                diag.info(f"ТОРГОВЕЦ: лавка {record['name']} уже знакома ({where})")
        if news:
            save_state(self.state)
        return news

    async def trader_cmd(self, writer, name, argument):
        """/trader ИМЯ [РЕМЕСЛО | ТОВАР, ТОВАР...] — завести или пополнить лавку (хост).

        Город и место берутся из ТЕКУЩЕГО места сцены, а не из аргумента: место ставит
        рассказчик маркером МЕСТО, и просить хоста повторить его руками значило бы
        заводить второй источник правды о том, где отряд находится.

        РЕМЕСЛО одним словом («/trader Гарен кузнец») — главный способ (этап 25, шаг 3):
        код сам раскладывает полку из TRADE_STOCK. Причина в замере: модель заводит в прозе
        «лавку старого интенданта» в городе, где лавок нет (MEASUREMENTS, «Торговцы: перекос
        и выдуманные лавки»), и хост должен успеть завести её командой, пока сцена идёт.
        Перечислять пятнадцать позиций руками он не станет — заведёт лавку с пустыми полками,
        что игроку хуже выдуманной.

        Ремеслом считается ТОЛЬКО первое слово после имени и только если оно в таблице
        синонимов (trade_named): иначе «/trader Борис зелье лечения» опознал бы «зелье»
        как травницу и выложил бы её полку вместо названного товара. Остальные слова —
        товар, как было раньше; оба способа работают в одной команде.

        Без товаров и без ремесла — лавка лавочника: полка «всякой всячины» лучше пустой.
        Повторный вызов НЕ удваивает полку (stock_trade не трогает уже лежащее), а товар
        добавляет к тому, что есть.

        Сама запись делается общим open_trader — тем же, которым лавку открывает блок
        ТОРГОВЕЦ рассказчика (этап 26). Команда отвечает только за разбор аргумента и за
        объявления: два пути в state["traders"] раскладывали бы полку по двум законам.
        """
        if name != self.state.get("host"):
            await self.send(writer, {"type": "error",
                                     "message": "Заводить торговцев может только хост."})
            return
        parts = [chunk.strip() for chunk in " ".join(argument.split()).split(",")]
        head = parts[0].split() if parts else []
        if not head:
            await self.send(writer, {"type": "error",
                                     "message": "Формат: /trader ИМЯ РЕМЕСЛО или "
                                                "/trader ИМЯ ТОВАР, ТОВАР. Ремесло: "
                                                + ", ".join(TRADES)
                                                + ". Город и место берутся из сцены."})
            return
        if not place_city(self.state.get("place")):
            await self.send(writer, {"type": "error",
                                     "message": "Место сцены неизвестно, торговца некуда "
                                                "привязать. Дождись маркера МЕСТО "
                                                "от рассказчика."})
            return
        trader_name = head[0]
        # Ремесло — только ПЕРВОЕ слово после имени и только если оно опознано таблицей
        # (trade_named, а не trader_trade): у второго неизвестное слово превращается
        # в лавочника, и «/trader Борис зелье лечения» выложил бы полку вместо товара.
        trade = trade_named(head[1]) if len(head) > 1 else ""
        # Первый товар может стоять в той же части, что имя: «/trader Борис зелье лечения».
        # Слово ремесла из этой части вычёркивается — иначе оно поехало бы ещё и в товар.
        rest = head[2:] if trade else head[1:]
        goods = [" ".join(rest)] if rest else []
        goods += [chunk for chunk in parts[1:] if chunk]
        record, laid, _created, added, skipped = self.open_trader(trader_name, trade, goods)
        if record is None:
            await self.send(writer, {"type": "error",
                                     "message": f"«{trader_name}» не годится в имя торговца."})
            return
        save_state(self.state)
        where = record["city"] + (f", {record['place']}" if record.get("place") else "")
        tail = f" Товар: {', '.join(added)}." if added else ""
        # Ремесло называется в объявлении: игрок должен понимать, ЧЕМ эта лавка торгует,
        # до того как откроет витрину, — иначе список полок он читает как случайный.
        await self.system(f"{name} открыл лавку: {record['name']}, "
                          f"{record['trade']} ({where}).{tail}")
        if laid:
            await self.send(writer, {"type": "system",
                                     "message": f"Полка {record['trade']}: "
                                                f"{', '.join(laid)}."})
        if skipped:
            await self.send(writer, {"type": "error",
                                     "message": f"Не в каталоге и на полку не легло: "
                                                f"{', '.join(skipped)}. Витрина состоит "
                                                f"только из вещей с поведением."})
        await self.send_state()

    def traders_report(self):
        """Все знакомые торговцы по городам. Для хоста и для игрока: список общий."""
        traders = self.state.get("traders") or {}
        if not traders:
            return "Торговцев пока нет ни одного."
        cities = {}
        for record in traders.values():
            cities.setdefault(record["city"], []).append(record)
        lines = [f"Знакомые торговцы ({len(traders)}):"]
        for city in sorted(cities):
            people = sorted(cities[city], key=lambda item: item["name"])
            for record in people:
                where = f", {record['place']}" if record.get("place") else ""
                stock = clean_stock(record.get("stock"))
                goods = sum(line["count"] for line in stock)
                lines.append(f"  {record['name']} — {city}{where}, товара {goods}")
        return "\n".join(lines)

    async def add_fact(self, writer, name, text):
        """Пишет запись в журнал, известную всем. Личные записи приходят из личных блоков сцены."""
        text = " ".join(text.split())
        if not text:
            await self.send(writer, {"type": "error",
                                     "message": "Формат: /know ТЕКСТ. Запись остаётся "
                                                "в журнале и не попадает под сжатие."})
            return
        knowledge, dropped = merge_knowledge(self.state["knowledge"],
                                             [{"text": text, "knows": [],
                                               "round": self.state.get("round") or 0}])
        self.state["knowledge"] = knowledge
        save_state(self.state)
        # Запись объявляем всем: так тихо подложить себе «я нашёл легендарный меч»
        # не получится, а хост всегда может убрать её через /forget.
        await self.system(f"{name} записал в журнал: {text}")
        if dropped:
            print(f"вытеснено записей журнала по лимиту: {dropped}")
        await self.send_state()

    def knowledge_report(self, name):
        facts = knowledge_for(self.state["knowledge"], name)
        if not facts:
            return "В журнале пока ничего нет."
        numbered = "\n".join(
            f"{number}. " + (f"[раунд {entry['round']}] " if entry["round"] else "")
            + entry["text"] + (" — знаешь только ты" if entry["secret"] else "")
            for number, entry in enumerate(facts, 1))
        return f"Твой журнал ({len(facts)}):\n{numbered}"

    async def forget_fact(self, writer, name, argument):
        """Номер берётся из СВОЕГО списка /knowledge: чужие тайны нумеровать нечем."""
        facts = knowledge_for(self.state["knowledge"], name)
        argument = argument.strip()
        if not argument.isdigit() or not 1 <= int(argument) <= len(facts):
            await self.send(writer, {"type": "error",
                                     "message": f"Формат: /forget НОМЕР из /knowledge "
                                                f"(доступно 1..{len(facts)})."})
            return
        target = facts[int(argument) - 1]["text"]
        self.state["knowledge"] = [entry for entry in self.state["knowledge"]
                                   if entry["text"] != target]
        save_state(self.state)
        await self.system(f"{name} убрал из журнала запись: {target}")
        await self.send_state()

    def apply_conditions(self, conditions):
        """Навязанные эффекты от рассказчика. Вызывается под блокировкой из resolve_round.

        Возвращает [(имя, текст, срок)] по навешенным — сервер объявляет их игрокам.
        Объявляем намеренно: эффект теперь имеет срок и исчезнет сам, и если про его
        появление не сказать, игрок увидит только исчезновение и решит, что это сбой.

        Инвариант 1 не нарушен: текст эффекта свободный, из него ничего не считается.
        Единственное, что код берёт у модели, — СРОК, и он зажат в 1..CONDITION_ROUNDS_MAX
        (state.clean_conditions). ХП по-прежнему меняет только человек.
        """
        applied = []
        for name, entry in (conditions or {}).items():
            player = self.state["players"].get(name)
            if player is None:
                continue
            text, rounds = entry if isinstance(entry, tuple) else (entry, None)
            text = " ".join(str(text).split())
            if not text or text.casefold() in CONDITION_CLEARED:
                # Снимать эффекты рассказчик больше не умеет: это делает код по сроку.
                # Хосту говорим, потому что «нет» в блоке значит, что модель ещё живёт
                # прежним форматом, и это видно только в консоли.
                print(f"состояние {name}: «{text}» — снимать эффекты рассказчику нельзя, "
                      f"срок отслеживает игра")
                continue
            rounds = rounds if rounds is not None else CONDITION_DEFAULT_ROUNDS
            add_condition(player, text[:CONDITION_CHARS], rounds)
            # Обратно читаем из состояния: clean_conditions мог зажать срок по потолку
            # или обновить уже висящий эффект, и объявлять надо то, что получилось.
            final = next((item for item in player["conditions"]
                          if item["text"].casefold() == text[:CONDITION_CHARS].casefold()), None)
            applied.append((name, final["text"], final["rounds"]) if final
                           else (name, text[:CONDITION_CHARS], rounds))
        return applied

    def expire_conditions(self):
        """Снимает эффекты, у которых кончился срок. Вызывается под блокировкой раз в раунд.

        Возвращает [(имя, текст)] по снятым. Снимает КОД, а не модель, и это второе
        исправление того же бага: на живой партии модель навесила «Ранен (стабилизирован)»
        и больше про эффект не вспомнила — он остался в карточке до конца сессии.
        """
        gone = []
        for name, player in self.state["players"].items():
            for text in tick_conditions(player):
                gone.append((name, text))
        return gone

    async def condition_cmd(self, writer, name, argument):
        """/cond ТЕКСТ — навесить себе эффект БЕЗ срока. /cond нет — снять все свои.

        Бессрочный, в отличие от эффектов рассказчика: игрок ставит его себе сам и сам
        же снимает, поэтому залипнуть у него он может только по своей воле. Без аргумента
        показывает текущие — как остальные команды карточки.
        """
        player = self.state["players"].get(name)
        if player is None:
            await self.send(writer, {"type": "error", "message": "Тебя нет в списке игроков."})
            return
        argument = " ".join(argument.split())
        if not argument:
            current = conditions_line(player)
            await self.send(writer, {"type": "system",
                                     "message": f"Состояние сейчас: {current or 'ничего не висит'}. "
                                                f"/cond ТЕКСТ навесить, /cond нет снять всё."})
            return
        if argument.casefold() in CONDITION_CLEARED:
            player["conditions"] = []
            save_state(self.state)
            await self.send(writer, {"type": "system", "message": "Все эффекты сняты."})
            await self.send_state()
            return
        add_condition(player, argument[:CONDITION_CHARS], rounds=None)
        save_state(self.state)
        await self.send(writer, {"type": "system",
                                 "message": f"Состояние: {conditions_line(player)}"})
        await self.send_state()

    def roll_death_saves(self):
        """Спасброски всех умирающих. Вызывается под блокировкой ДО сборки промпта.

        Возвращает [(имя, результат)]. Кубик кидает rules, состояние меняет state,
        а решение «сейчас пора кидать» принимается здесь: только этот модуль знает,
        что начался раунд.

        Почему до генерации, а не после: результат уходит в промпт фактом. Если кинуть
        кубик после, модель напишет «Аня приходит в себя», а счётчик скажет «третий
        провал», и игрок увидит противоречие внутри одного сообщения. Броски за действия
        так работают с самого начала проекта — здесь то же правило, а не оптимизация.
        """
        results = []
        for name, player in self.state["players"].items():
            if state_of(player) != DYING:
                continue
            # Карточка, а не имя: modifier читает характеристики из неё. Спасброску
            # от смерти бонус не положен по правилам, и DEATH_SAVE отсутствует в таблице
            # видов проверок — так что содержимое карточки здесь ни на что не влияет,
            # но шов остаётся единым: actor всегда карточка.
            check = rules.death_save(player, dc=self._difficulty_dc())
            result = apply_death_save(player, check["roll"], dc=check["dc"])
            if result["ok"]:
                results.append((name, result))
        return results

    def apply_scene_hp(self, deltas, during_battle=False):
        """Дельты здоровья от рассказчика. Вызывается под блокировкой из resolve_round.

        Возвращает [(имя, результат)] по применённым. Отказы печатаются хосту, как и
        по предметам: игроку сообщение «рассказчик предложил -50» рассказывает про сбой
        механики, а не про игру.

        trusted не передаётся, то есть False: у рассказчика меньше прав, чем у хоста —
        он не может ни превысить максимум здоровья дельтой, ни тронуть мёртвого.

        ВНЕ БОЯ урон ещё и обрезается по трети запаса (этап 27, cap_peace_damage). Причина
        из живой партии: «попал на бродячих собак и получил урон вне боя до того, как
        начался бой с ними». Сам мирный урон нужен — ловушка, лава, пропасть, — но он
        обязан быть событием, а не заменой бою: предел apply_hp разрешал снять весь запас
        одной строкой прозы.

        Обрезка, а не отказ: отброшенная дельта означала бы прозу про рану без раны, то
        есть тот же диссонанс с другой стороны. Модель об этом пределе ЗНАЕТ — он назван
        в FMT_HP, — поэтому смертельную прозу она писать не должна вовсе.

        during_battle приходит аргументом, а не читается из состояния: к моменту вызова тип
        сцены уже мог смениться этим же раундом (модель объявила бой), и «идёт ли схватка»
        надо решать по полю боя, а не по её слову.
        """
        results = []
        for name, delta in (deltas or {}).items():
            player = self.state["players"].get(name)
            if player is None:
                continue
            if not during_battle:
                delta, capped = cap_peace_damage(player, delta)
                if capped:
                    # Хосту, а не игрокам: игрок должен читать сцену, а не разбор
                    # промахов модели. Но знать об обрезке хост обязан — это сигнал,
                    # что рассказчик пытается решать бой прозой.
                    diag.warn(f"ХП {name}: урон вне боя срезан до {delta:+d} "
                              f"(предел {peace_damage_limit(player)} — треть запаса)")
                    print(f"ХП {name}: урон вне боя срезан до {delta:+d}")
            result = apply_hp(player, delta)
            if not result["ok"]:
                diag.warn(f"ХП {name}: дельта {delta:+d} не применена "
                          f"({result['reason']})")
                print(f"ХП {name}: дельта {delta:+d} не применена ({result['reason']})")
                continue
            # Успешное списание тоже в журнал (этап 34). До этого записывались ТОЛЬКО
            # отказы и обрезки, и разбор жалобы «постоянно получаю неоправданный урон»
            # пришлось вести обратным счётом от хитов в сейве: настоящий урон боя
            # не оставлял в журнале ни строки, а выдуманный — оставлял. Читать журнал
            # надо было наоборот.
            diag.info(f"ХП {name}: {delta:+d} → {result.get('hp')}/"
                      f"{result.get('max_hp')} (проза рассказчика)")
            results.append((name, result))
        return results

    def log_enemy_moves(self, moved_enemies, rejected_moves):
        """Записывает ходы противников в журнал боя и в диагностику хоста.

        Отдельным методом, потому что путей стало два: обычный раунд (ходы приехали в
        общей сцене) и разделённый бой (ходы приехали от тактика первым запросом).
        Формулировка обязана быть одна на оба — журнал читает комментатор, и «перешёл →»
        в одном случае против «сходил в» в другом означало бы, что проза зависит от того,
        каким путём шёл раунд.
        """
        for enemy_name, target in moved_enemies:
            diag.info(f"ХОД: {enemy_name} → {target}")
            # Ход врага в лог боя: без него следующий раунд не знает, что
            # противник только что обошёл отряд с фланга, и «внезапный» удар
            # из-за спины выглядел бы для рассказчика необъяснимым.
            #
            # Намерение и настроение идут В ЛОГЕ рядом с клеткой, а не отдельным
            # каналом. Это и есть ответ на «враг тактически отступил, а нейросеть
            # такая: враг в панике убегает»: тот, кто пишет прозу, читает
            # «отступает, спокоен» — уже сверенное кодом с фактическим шагом.
            self.log_battle(f"{enemy_name}: перешёл → [{target[0]},{target[1]}]"
                            f"{self.intent_mark(enemy_name)}.")
        # Враг, который остался на месте, но намерение назвал: «держит дистанцию»
        # с текущей клетки — законный ход, и рассказчику о нём знать надо.
        standing = set(self.enemy_intents) - {name for name, _ in moved_enemies}
        for enemy_name in sorted(standing):
            intent, mood = self.enemy_intents[enemy_name]
            self.log_battle(f"{enemy_name}: не сходил с места ({intent}, {mood}).")
        for enemy_name, reason in rejected_moves:
            diag.warn(f"ХОД отбит: {enemy_name} — {reason}")
        # Сколько врагов модель не упомянула вовсе. Это главный след жалобы
        # «за запрос двигался один враг»: промпт просит строку на каждого, и
        # расхождение видно хосту числом, а не по ощущению от картинки.
        battle_after = self.state.get("battle") or {}
        if battle_after.get("active") and battle_after.get("ready"):
            foes = [unit_name for unit_name, unit
                    in (battle_after.get("units") or {}).items()
                    if not unit.get("is_player")]
            named = {name for name, _ in moved_enemies} | \
                    {name for name, _ in rejected_moves}
            silent = [unit_name for unit_name in foes if unit_name not in named]
            if silent:
                diag.warn(f"ХОД: модель не назвала {len(silent)} из {len(foes)} "
                          f"врагов — {', '.join(silent)}")

    def battle_led(self):
        """Идёт ли бой на ГОТОВОМ поле: тогда раунд ведут двое — тактик и комментатор.

        Разделение включается только здесь и только в этом случае. Вне боя делить нечего,
        а в раунде, где бой ТОЛЬКО объявлен, поля ещё нет: сцену пишет обычный рассказчик,
        а поле достраивает build_battle_field отдельным запросом тактика.
        """
        battle = self.state.get("battle") or {}
        return bool(self.state.get("scene_type") == "бой" and battle.get("active")
                    and battle.get("ready"))

    def note_battle_foes(self):
        """Запоминает, что на поле стояли противники. Возвращает признак.

        Нужно концу боя по факту: «врагов не осталось» кончает бой только тогда, когда
        они там были. Признак ставится по ходу игры, а не выводится в момент проверки, —
        к этому моменту последний противник уже снят с поля, и отличить «всех перебили»
        от «не расставили ни одного» было бы нечем.

        Зовётся из send_state, потому что рассылка идёт после КАЖДОГО изменения поля
        (постройка карты, /enemy, /battle start): один вызов в общем месте надёжнее
        пяти на местах, из которых одно однажды забудется.
        """
        if enemy_units(self.state.get("battle") or {}):
            self.battle_had_foes = True
        return self.battle_had_foes

    def battle_finished(self):
        """Кончился ли бой по факту: поле построено, живых врагов нет, а они были.

        Решение о конце боя переезжает сюда из метки ТИП рассказчика (этап 20, шаг 4).
        Раньше бой заканчивала МОДЕЛЬ, и это ломалось в обе стороны: она писала
        «ТИП: покой» при трёх живых гоблинах — бой обрывался посреди схватки; или не
        писала его после гибели последнего врага — игроки оставались на боевой карте
        и платили за боевой промпт, пока хост не вмешается через /battle end.

        Факт же проверяется однозначно: убитый враг снимается с поля тем же вызовом,
        который свёл его здоровье к нулю (apply_unit_hp), поэтому пустое от врагов
        готовое поле И ЕСТЬ конец боя.
        """
        return bool(self.battle_had_foes and battle_over(self.state.get("battle") or {}))

    async def close_if_won(self, round_number):
        """Закрывает бой, если живых противников не осталось. Возвращает, закрылся ли.

        Отдельным методом, потому что зовётся из разрешения раунда ДВА раза: после ударов
        противников и после провоцированных атак. Последний враг может пасть в любой из
        этих моментов, и проверять надо оба — иначе комментатор напишет боевую сцену без
        боя, а промпт продолжит стоить как боевой. Второй вызов ничего не делает, если
        первый уже закрыл бой (battle_had_foes сброшен).
        """
        if not self.battle_finished():
            return False
        # Добыча считается ДО close_battle: он стирает список павших вместе с остальным
        # состоянием одного боя. И до объявления победы — рассказчик должен получить оба
        # факта разом, иначе он опишет победу в одном раунде, а находку в следующем.
        loot = await self.award_loot()
        calmed = self.close_battle()
        save_state(self.state)
        diag.info(f"бой окончен по факту в раунде {round_number}: "
                  f"живых противников на поле нет")
        # Факт уходит в промпт: рассказчик обязан описать победу, а не продолжать
        # схватку по инерции. Без этой строки он видел бы только последний удар.
        self.remember_mechanics("Противников на поле больше нет — бой закончен. "
                                "Опиши, чем кончилась схватка и что видят герои "
                                "теперь, и не вводи новых врагов.")
        # Добыча — ОТДЕЛЬНАЯ строка, а не хвост победной. clean_mechanics режет каждую
        # запись по MECHANICS_CHARS, и склеенная строка теряла бы конец: у четверых
        # игроков перечень находок в один предел не влезает, а обрезка съела бы именно
        # его. Обе строки едут в ОДНОМ промпте, так что рассказчик видит их разом.
        if loot:
            self.remember_mechanics(loot)
        await self.system("Противников на поле не осталось: бой окончен."
                          + (f" Тип сцены: {calmed}." if calmed else ""))
        return True

    async def award_loot(self):
        """Добыча с павших этого боя. Возвращает готовый факт для рассказчика или "".

        Порядок «модель предлагает — код решает» здесь вырожден: модель не предлагает
        вовсе, она ОПИСЫВАЕТ посчитанное. Ровно как с уроном, и по той же причине —
        иначе находка случалась бы там, где интереснее сюжету.

        Предметы идут ЕДИНСТВЕННЫМ путём (apply_items), монеты — единственным путём
        (grant_gold). Делятся по одному предмету на игрока В СОЗНАНИИ: лежачий не шарит
        по карманам, и мешка отряда в схеме нет (этап 22 свёл предметы в одно хранилище,
        и заводить второе ради добычи значило бы отменять то решение).

        Отказ по сумке не выбрасывает вещь сразу: она предлагается остальным. Полная
        сумка одного рядом с пустой сумкой другого — не причина терять находку, а
        причина отдать её тому, кому есть куда положить. Что не взял НИКТО, остаётся
        на телах и называется в факте: молча переполнять предел нельзя, а молча терять
        вещь — тем более.
        """
        battle = self.state.get("battle") or {}
        fallen = clean_fallen(battle.get("fallen"))
        if not fallen:
            return ""
        haul = roll_loot(fallen)
        # Получатели — те, кто стоял на карте и в сознании. Порядок фигурок, а не порядок
        # словаря игроков: «первый» в делении золота должен значить что-то игровое.
        takers = [unit_name for unit_name, unit in (battle.get("units") or {}).items()
                  if isinstance(unit, dict) and unit.get("is_player")
                  and can_act(self.state["players"].get(unit_name) or {})]
        if not takers:
            # Все лежат: добыча не пропадает, но и не появляется в сумках сама. Это
            # честнее, чем вложить меч в руку человеку без сознания.
            if haul["items"] or haul["gold"]:
                return ("На телах есть чем поживиться, но все герои без сознания — "
                        "добыча осталась лежать.")
            return EMPTY_LOOT_FACT
        got = {}
        left = []
        # Снятое с тела помечается порченым (этап 25, шаг 3): такая вещь стоит вчетверо
        # меньше книжной цены. Список названий из roll_loot расходуется по одному —
        # если тот же факел пришёл и из кармана, и с пояса, порченым ляжет ровно один.
        # Счётчиком, а не признаком у каждой вещи: делению добычи (split_loot) про порчу
        # знать незачем, оно делит названия.
        spoiled = list(haul.get("damaged") or [])

        def hand(taker, item, damaged):
            """Пробует отдать вещь одному игроку. Возвращает название, если легла."""
            player = self.state["players"].get(taker)
            if not isinstance(player, dict):
                return ""
            player["inventory"], changes = apply_items(
                player["inventory"], [{"add": True, "item": item, "damaged": damaged}])
            done = [change for change in changes if change["ok"]]
            return done[0]["item"] if done else ""

        for taker, items in split_loot(haul["items"], takers).items():
            for item in items:
                # Свой ход первым, остальные — по кругу от него: правило деления
                # остаётся «по одному каждому», а отказ не превращается в потерю.
                order = [taker] + [other for other in takers if other != taker]
                damaged = item in spoiled
                for candidate in order:
                    placed = hand(candidate, item, damaged)
                    if placed:
                        got.setdefault(candidate, []).append(placed)
                        # Порча списывается только когда вещь ЛЕГЛА: иначе трофей, не
                        # влезший ни в одну сумку, съел бы пометку у следующего такого же.
                        if damaged:
                            spoiled.remove(item)
                        break
                else:
                    left.append(item)
        coins = split_gold(haul["gold"], takers)
        for taker, amount in coins.items():
            grant_gold(self.state["players"].get(taker) or {}, amount)
        if not got and not coins and not left:
            # ПУСТАЯ ДОБЫЧА — ТОЖЕ ФАКТ (этап 34). Раньше здесь стояло `return ""`, то
            # есть рассказчик не получал о добыче ничего, и пустоту он заполнял сам.
            # Живая партия, жалоба дословно: «игрокам так и хочется чтото найти, а
            # нейросеть подыгрывает, по итогу игрок ничего не получает и игроку не
            # приятно». В журнале это видно построчно: проза выдала железный кинжал,
            # горсть серебра, костяной амулет и силовой кристалл — в сумках не появилось
            # НИ ОДНОЙ из этих вещей, потому что зверь и конструкт не дают ничего, а
            # роняет добычу только код.
            #
            # Молчание кода тут хуже отказа: модель не различает «нечего» и «мне не
            # сказали», а придумать находку ей проще, чем описать пустые карманы.
            diag.info(f"добыча: павших {len(fallen)}, не выпало ничего")
            return EMPTY_LOOT_FACT
        save_state(self.state)
        await self.announce_items([{"name": taker, "add": True, "items": items,
                                    "actor": "", "source": "loot"}
                                   for taker, items in got.items()])
        if coins:
            # Названо money_line, а не числом медяков: медь — деталь хранения, и «+50»
            # в объявлении читалось бы как пятьдесят монет вместо пяти серебряных
            # (этап 25, шаг 2 — поймано живым замером). Кошелёк в карточке печатается
            # тем же money_line, и расхождение бросалось бы в глаза сразу.
            await self.system("Монеты с павших: "
                              + ", ".join(f"{taker} +{money_line(amount)}"
                                          for taker, amount in coins.items()) + ".")
        await self.send_state()
        # Факт рассказчику: перечислением, чтобы он описал ИМЕННО это. Запрет стоит
        # первым, до имён: clean_mechanics режет хвост, и терять он должен название
        # предмета, а не правило (тот же порядок, что в факте о площади).
        parts = []
        if got:
            parts.append("; ".join(f"{taker}: {', '.join(items)}"
                                   for taker, items in got.items()))
        if coins:
            # Тоже словами игрока, а не медяками: рассказчик перепишет число в прозу как
            # есть, и «нашли пятьдесят монет» вместо «пять серебряных» — это тот же
            # лудонарративный разрыв, что лечился в уроне, только в кошельке.
            parts.append(f"монеты: {money_line(sum(coins.values()))}")
        if left:
            parts.append(f"осталось лежать на телах: {', '.join(left)}")
        if not parts:
            return EMPTY_LOOT_FACT
        diag.info("добыча: " + "; ".join(parts))
        return ("На телах нашли ровно это, НЕ добавляй других находок: "
                + ". ".join(parts) + ".")

    def close_battle(self):
        """Снимает бой: карта уходит с экрана, инициатива стирается, сцена мирная.

        Возвращает новый тип сцены, если он сменился, иначе пустую строку — объявление
        делает вызывающий, потому что объявления уходят игрокам вне блокировки.

        Тип сцены сбрасывается в «покой» ЗДЕСЬ, а не отдельной строкой на каждом вызове:
        иначе оставался бы тип «бой» при неактивной карте, и промпт следующего раунда
        просил бы построить поле для боя, которого нет (addon_for смотрит на battle.ready).

        Счётчики боя обнуляются тем же движением, что и в начале схватки: карта, попытки
        построения и намерения противников — состояние ОДНОГО боя.
        """
        battle = self.state.setdefault("battle", default_battle())
        battle["active"] = False
        battle["ready"] = False
        # Инициатива живёт ровно один бой: следующая схватка кидает свою. Иначе прошлый
        # бросок молча решал бы порядок в новом бою.
        battle["initiative"] = {}
        # Павшие — память ОБ ЭТОМ бое, как и журнал: добыча за них уже выдана (award_loot
        # зовётся до close_battle), и уносить список в следующую схватку значило бы
        # выдать её второй раз.
        battle["fallen"] = []
        self.battle_had_foes = False
        self.map_attempts = 0
        self.enemy_intents.clear()
        # Счётчики раунда, привязанные к полю: реакции, отходы и позиции для
        # провоцированных атак. Без боя они бессмысленны, и оставлять их значило бы
        # унести в следующую схватку израсходованную реакцию.
        self.reaction_used.clear()
        self.disengaged.clear()
        self.enemy_before.clear()
        self.round_origin.clear()
        self.move_left.clear()
        if self.state.get("scene_type") == "бой":
            self.state["scene_type"] = "покой"
            return "покой"
        return ""

    @staticmethod
    def scene_is_empty(scene):
        """Ответ без прозы. Это отказ, а не сцена: рассказывать игрокам нечего."""
        return not scene or not (scene.get("public") or scene.get("private"))

    async def ask_scene(self, role, thinking, model_name, actions, rolls, secret,
                        roll_details, round_number, retry_empty=False):
        """Один запрос к модели. Возвращает (сцена, текст ошибки, имя модели).

        Исключений не бросает: иначе resolving остался бы True и сервер навсегда
        перестал бы вести раунды.

        retry_empty=True — пустой ответ или ошибка пробуются ВТОРОЙ моделью цепочки
        (требование пользователя: «разве нет возможности переключить на другую модель?
        например на 3.5 flash lite»). Почему это нужно снаружи, хотя цепочка есть внутри
        request_text: там переключение случается только на ПОВТОРЯЕМЫХ ошибках сети
        (429/503/404). Отказ бывает другого рода — модель ответила успешно, а прозы в
        ответе нет; сеть тут довольна, и второй вызов приходится делать явно.
        """
        try:
            scene, error, model = await generate_scene(
                self.state, actions, rolls, model_name, secret,
                roll_details=roll_details, thinking_budget=thinking, role=role)
        except Exception as failure:
            diag.exception(f"генерации ({role or 'рассказчик'}) раунда {round_number}")
            scene, error, model = None, \
                f"неожиданная ошибка ({type(failure).__name__}): {failure}", None
        if not retry_empty or (not error and not self.scene_is_empty(scene)):
            return scene, error, model
        spare = next_model(self.settings, model or model_name or self.settings.model)
        if not spare:
            return scene, error or "пустой ответ", model
        reason = error or "пустой ответ"
        diag.warn(f"{role or 'рассказчик'} раунда {round_number}: {reason}; "
                  f"повтор на модели {spare}")
        try:
            spare_scene, spare_error, spare_model = await generate_scene(
                self.state, actions, rolls, spare, secret,
                roll_details=roll_details, thinking_budget=thinking, role=role)
        except Exception:
            diag.exception(f"повтора генерации раунда {round_number}")
            return scene, reason, model
        if not spare_error and not self.scene_is_empty(spare_scene):
            return spare_scene, None, spare_model
        return (spare_scene or scene, spare_error or reason, spare_model or model)

    async def run_tactician(self, actions, rolls, secret, roll_details, round_number):
        """Первый запрос боевого раунда: ходы противников. Возвращает, применял ли ходы.

        Идёт ДО комментатора и сразу пишет в журнал боя: комментатор рассказывает именно
        по журналу, поэтому шаг противника обязан быть записан раньше, чем собран его
        промпт. Иначе разделение бессмысленно — второй вызов не узнал бы, что случилось.

        Отказ тактика раунд не рушит: противники остаются на месте, бой продолжается.
        Второй моделью здесь НЕ добиваем (в отличие от комментатора): стоящий враг —
        понятный и почти безобидный исход, а лишний запрос стоит квоты.
        """
        thinking = BATTLE_THINKING_BUDGET
        scene, error, model = await self.ask_scene(
            prompt_builder.TACTICIAN, thinking, self.battle_model(), actions, rolls,
            secret, roll_details, round_number)
        if error or not scene:
            diag.warn(f"тактик раунда {round_number} не ответил: {error or 'пусто'}")
            await self.system("Тактик боя не ответил: противники остались на месте.")
            return False
        for warning in scene.get("warnings") or []:
            diag.warn(f"разметка тактика раунда {round_number}: {warning}")
        if scene.get("public"):
            # Тактика просили ответить одним блоком. Прозу из его ответа игрокам НЕ
            # показываем: рассказывает комментатор, и два рассказа об одном раунде —
            # это ровно тот разнобой, от которого уходили.
            diag.info(f"тактик раунда {round_number} написал прозу вне блока "
                      f"({len(scene['public'])} симв.) — отброшена")
        async with self.lock:
            moved, rejected = self.apply_enemy_moves(scene.get("moves") or [])
            self.log_enemy_moves(moved, rejected)
            save_state(self.state)
        if model and model != self.battle_model():
            diag.info(f"ходы противников написала резервная модель {model}")
        return True

    async def resolve_round(self, auto=False):
        """Разрешает раунд под предохранителем: флаг resolving снимается ВСЕГДА.

        Обёртка появилась в этапе 27 по прямому дефекту живой партии: «я сходил, но игра
        решила остановиться, уже около минуты ничего не происходит, хотя я отправил уже
        3 сообщения». Флаг `resolving` ставится под блокировкой в начале разрешения и
        снимается в самом конце, а между ними — сетевые вызовы, сохранение, разбор сцены и
        десяток применений к состоянию. Любое исключение на этом пути (а `handle` их
        глотает, чтобы не выкидывать игрока) оставляло флаг поднятым НАВСЕГДА: дальше
        `maybe_resolve` молча отбивался, `/go` отвечал «раунд уже обрабатывается», и сервер
        переставал вести раунды до перезапуска. Комментарий про эту опасность в коде стоял
        с этапа 20 («иначе resolving остался бы True и сервер навсегда...»), но защищал
        только генерацию — остальной путь был открыт.

        Признак владения передаётся списком `acquired`, а не чтением флага до вызова:
        читать его снаружи нельзя, потому что между чтением и захватом блокировки успевает
        отработать другой раунд, и тогда аварийное снятие освободило бы ЧУЖОЙ, ещё живой.
        Список заполняется под той же блокировкой, под которой флаг и поднимается.
        """
        acquired = []
        started = time.monotonic()
        try:
            await self._resolve_round(auto=auto, acquired=acquired)
        except Exception:
            # Логируем здесь, а не только в handle: там сообщение обезличено («внутренняя
            # ошибка»), а трассировка нужна именно с привязкой к раунду.
            diag.exception(f"разрешения раунда {self.state.get('round')}")
            raise
        finally:
            if acquired:
                # Длительность раунда — главный признак «игра встала»: у зависшей партии
                # в журнале остаётся начало раунда без конца, и по последней записи видно,
                # на какой фазе она замерла. Считается только для раундов, которые
                # действительно шли: отбитый вызов («раунд уже обрабатывается») времени
                # не занимает и в статистике был бы шумом.
                spent = time.monotonic() - started
                diag.info(f"раунд отработан за {spent:.1f} с")
                diag.count("раундов")
                limit = getattr(self.settings, "round_timeout", None) or 75
                if spent > limit:
                    diag.warn(f"раунд шёл дольше срока одного запроса ({spent:.1f} с "
                              f"против {limit} с): игроки видели это как задержку")
                    diag.count("затянувшихся раундов")
                diag.mark("")
            if acquired and self.resolving:
                self.resolving = False
                diag.error("раунд оборван, блокировка снята принудительно — "
                           "иначе сервер перестал бы вести раунды")
                # Игрокам сказать обязательно: молчащий сервер выглядит как зависание,
                # и живая партия именно так его и прочитала.
                await self.system("Раунд оборвался внутренней ошибкой. Заявляйте заново — "
                                  "сервер снова принимает раунды.")

    async def _resolve_round(self, auto=False, acquired=None):
        """Разрешает раунд. auto=True — запуск не по команде, а «все заявились».

        Разница только в молчании: у автозапуска два безобидных повода ничего не сделать
        (раунд уже идёт, заявок не осталось), и объявлять их на весь стол значило бы
        спамить чат после каждой заявки. Проверки при этом остаются те же и под той же
        блокировкой — состояние между быстрой проверкой в maybe_resolve и захватом
        блокировки могло измениться.

        acquired — список-признак владения для обёртки resolve_round; см. её докстринг.
        """
        async with self.lock:
            if self.resolving:
                if not auto:
                    await self.system("Раунд уже обрабатывается, подожди рассказчика.")
                return
            # Заявка могла быть подана до того, как персонаж упал: /hp или урон
            # рассказчика меняют состояние между заявкой и запуском раунда. Проверяем ещё
            # раз здесь, потому что состояние на момент РАЗРЕШЕНИЯ важнее, чем на момент ввода.
            refused = [name for name in self.actions
                       if not can_act(self.state["players"].get(name, {}))]
            for name in refused:
                self.actions.pop(name, None)
                self.secret.discard(name)
            dying = [name for name, player in self.state["players"].items()
                     if state_of(player) == DYING]
            if not self.actions and not dying:
                if not auto:
                    await self.system("Нет действий для обработки.")
                return
            # Раунд с одними спасбросками — законный раунд, а не пустой: умирающий имеет
            # право прокрутить свои три броска, даже если он в отряде один и заявлять
            # действия ему нечем.
            actions = dict(self.actions)
            secret = set(self.secret)
            self.actions.clear()
            self.secret.clear()
            # Новый ход — новые возможности: передача предмета, действие, перемещение,
            # остаток шагов, реакция и отход восстанавливаются тем же движением, здесь же
            # под блокировкой, чтобы между снятием и стартом генерации никто не успел
            # сделать второй ход «в старом» раунде. Все ограничители живут в одном месте,
            # иначе один из них однажды забудется.
            self.passed_this_round.clear()
            self.moved_this_round.clear()
            self.move_anchor.clear()
            self.move_left.clear()
            # СНИМОК того, что нужно расчёту реакций, — до обнуления. Реакция считается
            # ниже, уже после ходов врагов, а счётчики к тому моменту принадлежат НОВОМУ
            # раунду: снимать их надо здесь (иначе игрок заявится в новый раунд, пока
            # идёт генерация), а читать — прежние. Пока снимка не было, провокация за уход
            # игрока не срабатывала ВООБЩЕ: round_origin к моменту расчёта был пуст.
            round_origin = dict(self.round_origin)
            round_disengaged = set(self.disengaged)
            round_reactions = dict(self.reaction_used)
            self.round_origin.clear()
            self.acted_this_round.clear()
            self.reaction_used.clear()
            self.disengaged.clear()
            self.enemy_before.clear()
            # enemy_intents здесь НЕ чистятся, и это не забывчивость. Намерения — единственный
            # ограничитель, который живёт МЕЖДУ раундами: враг ушёл в укрытие в конце
            # прошлого раунда, и решение «он не бросается в рукопашную» принимается в начале
            # этого, до генерации. Обнулять их здесь значило бы стирать намерение раньше,
            # чем оно применилось. Список сбрасывает сам apply_enemy_moves при разборе
            # нового блока ХОД, поэтому накопления нет.
            self.resolving = True
            if acquired is not None:
                # Отметка «флаг поднят ИМЕННО этим вызовом»: обёртка снимет его при аварии
                # только по ней. Ставится под той же блокировкой, что и сам флаг.
                acquired.append(True)
            round_number = self.state["round"]
            # Метка раунда приписывается КАЖДОЙ следующей строке журнала, включая записи
            # сетевого слоя и разбора ответа: они про раунды не знают и знать не должны,
            # а «в каком раунде это случилось» — первый вопрос при разборе партии.
            diag.mark(f"р{round_number}")
            diag.info("раунд начат: "
                      + ("; ".join(f"{who} — {text}" + (" (тайно)" if who in secret else "")
                                   for who, text in actions.items())
                         or "заявок нет, только спасброски"))
            saves = self.roll_death_saves()
            # Манна за раунд (этап 26). Здесь, вместе со снятием ограничителей: «новый ход —
            # новые возможности» касается и ресурса. Один раз за раунд по построению —
            # resolve_round и есть граница раунда, второго счётчика заводить не нужно.
            #
            # В чат не объявляется и в промпт не уходит: это не событие, а тик, и строка
            # «Аня +1 манны» каждый раунд у каждого была бы шумом, который вытеснил бы из
            # логов настоящие броски. Игрок видит новое число в строке ресурсов, потому что
            # снимок состояния уезжает ниже тем же раундом.
            regained = {name: regen_mana(player)
                        for name, player in self.state["players"].items()}
            regained = {name: gain for name, gain in regained.items() if gain}
            if regained:
                # Хосту в диагностику, а не игрокам в чат: ему полезно видеть, что тик
                # вообще идёт (девять этапов регенерации не было вовсе именно потому,
                # что её отсутствие ничем не проявлялось).
                diag.info("манна за раунд: "
                          + ", ".join(f"{name} +{gain}"
                                      for name, gain in regained.items()))
            if saves or regained:
                save_state(self.state)

        for name in refused:
            await self.system(f"Заявка {name} не отыгрывается: "
                              f"{condition_line(self.state['players'].get(name, {}))}.")
        # «Раунд пошёл» показывается интерфейсом (этап 34): снимок с resolving=True
        # рассылается ЗДЕСЬ, сразу после освобождения блокировки и до первого сетевого
        # вызова. Раньше игрок 3-22 секунды смотрел на неизменившийся экран и не знал,
        # ушла ли заявка («не хватает информации о том что идет загрузка»).
        #
        # Своего типа сообщения не заводим и текст «Раунд пошёл.» не разбираем: клиент
        # и так получает снимок состояния, и лишний источник правды о фазе раунда
        # разошёлся бы с ним при первой же ошибке генерации.
        await self.send_state()
        for name, result in saves:
            await self.announce_hp(name, result, source="save")
        # Бросок за действие: d20 + модификатор характеристики, которую задевает заявка
        # (этап 16, ключевые слова). Детали едут и игрокам (прозрачно, откуда итог),
        # и в промпт.
        #
        # В БОЮ ЭТОГО БРОСКА НЕТ (этап 26, решение пользователя). Причина — не экономия
        # и не вкус: в бою исход уже посчитан кодом. Удар прошёл через attack_check, урон
        # через roll_damage, заклинание через спасброски — всё это уезжает рассказчику
        # готовыми фактами. Второй кубик рядом с ними ничего не решал, зато его ВИДЕЛА
        # модель и честно отыгрывала как исход: живая партия попала заклинанием и получила
        # в прозе неудачу, потому что «в конце хода выпало 3 из 20». То есть бросок не
        # добавлял случайности, он ПЕРЕПИСЫВАЛ уже случившееся.
        #
        # Вне боя бросок остаётся: там заявка («лезу на стену», «уговариваю стражника») —
        # это и есть проверка, и решать её больше нечем. Ровно по этой границе он и снят.
        # Броски добычи тоже остаются, они не d20 и модели не видны.
        rolls = {}
        roll_details = {}
        battle_now = self.state.get("battle") or {}
        in_battle = bool(battle_now.get("active"))
        if not in_battle:
            for name in actions:
                breakdown = rules.action_roll(self.state["players"].get(name, {}),
                                              actions[name])
                rolls[name] = breakdown["total"]
                roll_details[name] = breakdown
        if rolls:
            await self.broadcast({"type": "rolls", "rolls": rolls,
                                  "details": roll_details})
        # Заявки в лог боя — самая ценная его часть для умного противника: по ней видно,
        # что игрок делал раньше («третий раунд подряд лечит товарища», «прячется за
        # колонной»), а снимок карты показывает только позиции. Тайные заявки в лог НЕ
        # идут: лог уходит в промпт целиком, и тайна, попавшая туда, перестала бы быть
        # тайной ровно так же, как в общей прозе.
        for name, text in actions.items():
            if name in secret:
                continue
            self.log_battle(f"{name} заявил: {text}")
        # Конец боя решает ФАКТ, а не слово модели (этап 20, шаг 4). Последний противник
        # мог пасть в этом раунде от /attack любого игрока, и проверять это надо ЗДЕСЬ,
        # до генерации: иначе тактику нечего водить, комментатор пишет боевую сцену без
        # боя, а промпт продолжает стоить как боевой.
        #
        # Победный раунд достаётся единому рассказчику намеренно: у комментатора отобран
        # блок ПРЕДМЕТЫ, а добыча с павших противников и смена места — ровно то, чем
        # кончается схватка. Разделение выключается само: battle_led смотрит на active.
        battle_just_ended = await self.close_if_won(round_number)
        # Разделение обязанностей боя (этап 20, шаг 3). Считается ДО генерации и один раз:
        # внутри раунда бой не должен то делиться, то нет.
        split = self.battle_led()
        # ПОРЯДОК ФАЗ: ходы → реакции → удары → проза. До этапа 26 удары стояли ПЕРВЫМИ,
        # то есть враг бил с той клетки, куда пришёл в прошлом раунде, а «подошёл» и
        # «ударил» разносились по раундам. В живой партии это выглядело поломкой, и
        # претензия пользователя была прямая: «когда они дошли до меня, по сути они должны
        # были ударить сразу, но этого не случилось». В 5e ход существа — это перемещение
        # И действие в одном ходу, а не в двух, поэтому правильный порядок — сперва шаг,
        # потом удар с новой клетки.
        #
        # Всё это по-прежнему ДО генерации прозы, и это главное требование связности:
        # рассказчик обязан знать, попал ли гоблин, прежде чем описывать его замах.
        if split:
            await self.run_tactician(actions, rolls, secret, roll_details, round_number)
        # Провоцированные атаки — ПОСЛЕ ходов противников (этап 21). Раньше нельзя:
        # только теперь известны конечные позиции обеих сторон, а значит и то, кто вышел
        # из-под чужого меча. Реакцию на клик считать тоже нельзя — примерка клеток
        # бесплатна и повторяема, и ответный удар прилетал бы за каждое нажатие мыши.
        #
        # Это и есть ответ на кайтинг по правилам, а не запретом: ударить и отбежать
        # можно, но в спину прилетит. Уйти безнаказанно — через Отход (/disengage),
        # который стоит действия.
        #
        # ДО ударов, а не после: враг, павший от реакции игрока, бить уже не должен.
        # Счётчики передаются СНИМКОМ заканчивающегося раунда: текущие уже обнулены под
        # новый ход, и по ним провокация не нашлась бы вовсе.
        await self.resolve_reactions(round_origin, round_disengaged, round_reactions)
        # Удары врагов — с ТЕХ клеток, куда они шагнули только что. Отсюда же берётся
        # ответ на вторую половину жалобы («даже не попытались атаковать»): подошедший
        # враг попадает в свою же фазу удара тем же раундом.
        await self.enemy_attacks()
        # Второй раз про конец боя: последний противник мог пасть от реакции в спину.
        # Проверка идемпотентна (battle_had_foes уже сброшен, если бой закрылся выше),
        # поэтому дешевле повторить её, чем однажды не заметить победу.
        battle_just_ended = await self.close_if_won(round_number) or battle_just_ended
        # Снимок того, что уйдёт в промпт: при ошибке генерации эти факты должны остаться
        # в состоянии и уйти в промпт следующей попытки — игроки их уже увидели.
        mechanics = list(self.state.get("mechanics") or [])
        # Запрос к модели идёт без удержания блокировки: иначе новые игроки не смогут войти.
        # Thinking-бюджет: из состояния (хост может переопределить через настройки).
        # В бою больше (тактика на сетке), вне боя меньше, но НЕ ноль.
        # Числа подогнаны замером (MEASUREMENTS, «Бюджет размышлений»): бюджет — это
        # ПОТОЛОК, а не заказ. При потолке 512 модель тратила 123 токена, при 1024 —
        # 937. Динамический −1 не берём: он дал 2073 токена и непредсказуем.
        #
        # Вне боя стоит 512, а не ноль (решение пользователя): 123 токена мыслей
        # не поднимают лимит вывода вовсе (900 + 512 < 3500 в secrets.json) и не входят
        # в контекст, то есть связность покупается почти бесплатно.
        #
        # У комментатора бюджет свой и маленький (решение пользователя: «комментатор
        # с минимальными размышлениями до 256 токенов»): тактику он не решает — исход
        # уже посчитан кодом и лежит в журнале боя.
        scene_type_now = self.state.get("scene_type") or "покой"
        host_override = self.state.get("thinking_budget")
        if isinstance(host_override, int) and host_override > 0:
            thinking = int(host_override)
        elif split:
            thinking = NARRATOR_THINKING_BUDGET
        elif scene_type_now == "бой":
            thinking = BATTLE_THINKING_BUDGET
        else:
            thinking = PEACE_THINKING_BUDGET
        # Отказ комментатора добивается второй моделью цепочки, и только он: раунд без
        # прозы — это раунд, о котором игрокам не рассказали, самый дорогой из отказов.
        scene, error, model = await self.ask_scene(
            prompt_builder.NARRATOR if split else None, thinking, self.model,
            actions, rolls, secret, roll_details, round_number, retry_empty=split)

        if scene:
            # Предупреждения парсера видит только хост в консоли сервера: игрокам знать,
            # что модель ошиблась именем, незачем, а хосту это единственный след.
            for warning in scene.get("warnings") or []:
                print(f"разметка раунда {round_number}: {warning}")
                diag.warn(f"разметка раунда {round_number}: {warning}")
                diag.count("предупреждений разметки")
            # Отброшенные блоки прежнего формата — отдельно от предупреждений: они не
            # ошибка разбора, а признак того, что модель пишет по старой инструкции.
            # До этапа 33 этот список парсер собирал, а не читал никто.
            dropped = scene.get("dropped") or []
            if dropped:
                diag.warn(f"модель прислала блоки прежнего формата, отброшены: "
                          f"{', '.join(str(item) for item in dropped)}")
                diag.count("блоков прежнего формата")
            # Обращение через get, а не по индексу: KeyError здесь лежит вне try выше
            # и оставил бы resolving=True навсегда, то есть сервер перестал бы вести раунды.
            public = scene.get("public") or ""
            private = clean_private(scene.get("private"))
            conditions = scene.get("conditions") or {}
            items = scene.get("items") or {}
            health = scene.get("hp") or {}
            if not public and not private:
                # Пустой ответ модели — это отказ, а не сцена. Обращаемся с ним как с ошибкой,
                # чтобы заявки вернулись в очередь и раунд не сгорел.
                error = "рассказчик вернул пустой ответ"
        if error:
            public, private, conditions, items, health = "", {}, {}, {}, {}

        async with self.lock:
            self.resolving = False
            hurt = []
            effects = []
            expired = []
            type_changed = None
            place_changed = None
            map_report = None
            # Разложенный бросок групповой инициативы, если бой начался этим раундом.
            # Объявляется ПОСЛЕ рассылки блокировки, как и всё остальное.
            initiative = None
            # Бой активировался ИМЕННО в этом раунде: поле надо достроить тем же ходом,
            # не дожидаясь следующего запроса. Флаг ставит блок активации ниже.
            battle_activated = False
            # Комментатор отказал, а раунд уже состоялся: враги сходили, удары посчитаны,
            # журнал боя пополнен. Возвращать заявки здесь НЕЛЬЗЯ — на повторном /go
            # противники сходили бы второй раз за один раунд. Решение пользователя
            # (вариант 1): «раунд состоялся, прозы нет». Путь аварийный: обычно оба
            # запроса проходят, а перед сдачей ask_scene ещё пробует вторую модель.
            prose_lost = ""
            # Лавки, открытые блоком ТОРГОВЕЦ этой сцены: объявляются игрокам после
            # рассылки, поэтому список живёт до конца метода и пуст на аварийных путях.
            trade_news = []
            if error and split:
                prose_lost = error
                print("бой без прозы:", error)
                diag.warn(f"раунд {round_number} состоялся без прозы: {error}")
                # Дальше — тот же хвост раунда, что и при успехе, но без сцены: тип,
                # место, предметы и здоровье решаются ТОЛЬКО прозой, а её нет.
                expired = self.expire_conditions()
                self.state["history"].append({"round": round_number, "actions": actions,
                                              "rolls": rolls, "public": "", "private": {},
                                              "place": self.state.get("place") or ""})
                self.state["round"] = round_number + 1
                # Механику этого раунда НЕ вычитаем, в отличие от удачного пути: её никто
                # не описал, и следующая сцена должна договорить за пропавшую. Предел
                # длины держит clean_mechanics, так что накопления не будет.
                save_state(self.state)
                message = None
            elif error:
                # Действия возвращаем, чтобы раунд не сгорел. Сцену не портим текстом ошибки.
                for player_name, action in actions.items():
                    self.actions.setdefault(player_name, action)
                self.secret |= secret
                message = f"Рассказчик недоступен: {error}. Действия сохранены, попробуй /go ещё раз."
                print("ошибка генерации:", error)
                # В файл тоже: до этапа 33 у самого частого отказа партии не было ни
                # одной записи в журнале, только строка в консоли и фраза игрокам.
                diag.error(f"раунд {round_number} не состоялся: {error}")
                diag.count("раундов без сцены")
            else:
                self.state["story"] = public
                self.state["private"] = private
                # Тип сцены: сырое слово от модели признаёт state.correct_scene_type.
                # Распознал — тип сменился и объявляется; мусор — прежний тип живёт,
                # хосту предупреждение (это сигнал, что модель пишет странное).
                previous_type = self.state.get("scene_type")
                raw_type = scene.get("scene_type")
                if raw_type:
                    canonical = correct_scene_type(raw_type)
                    # Мирный тип при живых противниках на готовом поле НЕ принимается
                    # (этап 20, шаг 4). Раньше именно так бой и обрывался посреди схватки:
                    # рассказчик писал «ТИП: покой» после удачного удара, карта уходила
                    # с экрана, а три гоблина оставались стоять в состоянии. Конец боя —
                    # это факт, и решает его код; слово модели тут ничего не значит.
                    battle_now_type = self.state.get("battle") or {}
                    if canonical in ("покой", "торговля") \
                            and battle_now_type.get("active") \
                            and battle_now_type.get("ready") \
                            and enemy_units(battle_now_type):
                        alive = ", ".join(sorted(enemy_units(battle_now_type)))
                        diag.warn(f"ТИП «{canonical}» отклонён: бой не кончился, "
                                  f"на поле ещё {alive}")
                        canonical = previous_type
                    if canonical is None:
                        print(f"тип сцены: слово «{raw_type}» не распознано, "
                              f"остаётся «{previous_type}»")
                    elif canonical != previous_type:
                        self.state["scene_type"] = canonical
                        type_changed = canonical
                    # Бой автоматически активирует тактическую карту. Поле помечается
                    # НЕготовым: следующий промпт попросит модель его построить, и она
                    # построит под ту сцену, которую только что описала. Игроки встают
                    # столбцом слева и по одному на клетку — двое в одной клетке
                    # сломали бы валидацию хода («клетка занята») на первом же шаге.
                    #
                    # Раунд, в котором бой ТОЛЬКО ЧТО кончился по факту, новый бой начать
                    # не может: рассказчика попросили описать победу, и «ТИП: бой» в его
                    # ответе — это инерция от предыдущей сцены, а не новая схватка. Приняв
                    # его, игра тут же строила бы поле заново и добивала бы победивший
                    # отряд свежими противниками, ни разу не дав ему выдохнуть.
                    if canonical == "бой" and battle_just_ended:
                        diag.warn("ТИП «бой» отклонён: этим же раундом бой закончился, "
                                  "новая схватка начнётся не раньше следующего")
                    elif canonical == "бой" \
                            and not self.state.get("battle", {}).get("active"):
                        battle = self.state["battle"]
                        battle["active"] = True
                        battle["ready"] = False
                        self.map_attempts = 0
                        # Новый бой — новый счёт противникам: признак «враги на поле были»
                        # относится к ОДНОЙ схватке, иначе следующий бой закрылся бы сам
                        # ещё до того, как модель успела расставить врагов.
                        self.battle_had_foes = False
                        # Павшие прошлой схватки в новую не переносятся — по той же
                        # причине, по которой стирается её журнал: добыча за них выдана.
                        battle["fallen"] = []
                        battle["walls"] = []
                        battle["terrain"] = {}
                        # Враги прошлого боя уходят с поля: их убили или от них ушли.
                        battle["units"] = {name: unit for name, unit
                                           in (battle.get("units") or {}).items()
                                           if unit.get("is_player")}
                        # Лог — память ОБ ЭТОМ бое: новая схватка начинает его с нуля,
                        # как и инициативу. Иначе противники «помнили» бы прошлый бой.
                        self.state["battle_log"] = []
                        newcomers = [pname for pname, pdata
                                     in self.state["players"].items()
                                     if pname not in battle["units"]
                                     and state_of(pdata) != DEAD]
                        # Размер сетки выбирает СЕРВЕР, а не модель (см. suggest_grid):
                        # на просьбу «выбери размер под сцену» замер дал 20×20 во всех
                        # шести ответах — ровно то число, которое стояло у неё в снимке.
                        # Сервер же знает и размер отряда, и скорость.
                        alive = len(newcomers) + len(battle["units"])
                        battle["width"], battle["height"] = suggest_grid(alive)
                        cells = player_start_cells(battle, len(newcomers))
                        for pname, cell in zip(newcomers, cells):
                            battle["units"][pname] = {
                                "pos": cell, "speed": BATTLE_DEFAULT_SPEED,
                                "is_player": True}
                        # Групповая инициатива (этап 19г): один бросок на сторону,
                        # средний модификатор ЛОВ по тем, кто РЕАЛЬНО встал на поле.
                        # Кидается ровно один раз за бой — здесь, при активации: заново
                        # каждый раунд означало бы, что «первые» меняются без причины
                        # посреди схватки, а этого нет ни в 5e, ни в замысле.
                        initiative = self.roll_battle_initiative(battle)
                        # Бой начался этим раундом. Поле достроим тем же ходом
                        # дополнительным запросом, а не следующим раундом, — иначе
                        # игрок увидел бы пустую сетку и не понял, что делать.
                        battle_activated = True
                    # Бой кончился — карта уходит с экрана, чтобы не мешать покою.
                    # Сюда доходят только законные случаи: живых врагов на поле нет
                    # (проверка выше), либо поле ещё не построено и бой отменяется до
                    # начала. Всё снятие — в close_battle, чтобы у конца боя было одно
                    # место на оба пути: и по слову модели, и по факту ниже.
                    elif canonical in ("покой", "торговля") \
                            and self.state.get("battle", {}).get("active"):
                        self.close_battle()
                        # Тип уже поставлен выше и объявлен через type_changed: возврат
                        # close_battle здесь не нужен, «покой» и так стал текущим типом.
                # Место: чистит clean_place; смена объявляется один раз. Это фундамент
                # торговцев (привязка к городу) и памяти мест.
                new_place = clean_place(scene.get("place"))
                if scene.get("place") and not new_place:
                    raw_place = " ".join(str(scene.get("place")).split())
                    print(f"МЕСТО: «{raw_place}» не распознано как место — "
                          f"остаётся «{self.state.get('place') or 'неизвестно'}»")
                    # В журнал тоже: с этапа 27 сюда попадает не только шум, но и
                    # подставленная схема («Город, рыночный квартал»), а это уже сигнал
                    # хосту, что модель читает инструкцию как значение.
                    diag.warn(f"МЕСТО «{raw_place}» отклонено: "
                              f"не название, а описание формата или мусор")
                # «Сменилось» — это ДРУГАЯ локация, а не та же, сказанная чуть иначе:
                # модель иногда передёргивает слова, и объявлять «Локация: …» на каждом
                # таком передёргивании значило бы спамить чат каждый раунд.
                #
                # Реестр мест (этап 31) отмечается ДО записи нового места: visit_place
                # читает прежнее место как «откуда пришли» и по нему измеряет дорогу.
                # Молчание модели визит НЕ теряет: тогда отмечается текущее место, иначе
                # отряд, стоящий в городе третий раунд, выглядел бы ушедшим.
                #
                # Сторона (этап 32) уезжает туда же: по ней visit_place кладёт клетку карты.
                # Молчание модели про сторону визит не ломает — место просто останется без
                # клетки и получит её, когда сторона придёт (просьба висит, пока клетки нет).
                visited = visit_place(self.state, new_place or self.state.get("place"),
                                      round_number, scene.get("side") or "")
                if new_place and not same_place(self.state.get("place"), new_place):
                    self.state["place"] = new_place
                    place_changed = new_place
                    # Отряд ушёл — память о прилавке, у которого он стоял, устарела
                    # (этап 34). Само по себе устаревшее имя витрину не сломает
                    # (find_trader ищет только среди лавок ЭТОГО места), но пустая
                    # строка честнее: тёзка лавочника в новом городе иначе получил бы
                    # предпочтение, которого ему никто не давал.
                    self.state["trader_now"] = ""
                elif new_place:
                    # Та же локация другими словами: молча обновим формулировку,
                    # чтобы следующее сравнение шло от свежего текста.
                    self.state["place"] = new_place
                # Описание места (метка ОПИСАНИЕ). Просят его только у мест без описания,
                # но принимаем всегда: место могло измениться до неузнаваемости, и модель
                # вправе переписать скелет. Пишется ПОСЛЕ visit_place — до него записи
                # места ещё не существует.
                if scene.get("desc") and visited is not None:
                    fresh_desc = describe_place(self.state, self.state.get("place")
                                                or new_place, scene["desc"])
                    if fresh_desc:
                        diag.info(f"ОПИСАНИЕ места «{visited.get('name')}»: "
                                  f"{visited.get('desc')}")
                # Вид места (метка ВИД, этап 32): чем красить клетку карты и что рисовать на
                # тайле, когда появятся картинки. Метка принимается ВСЕГДА и перезаписывает
                # прежний вид — решение пользователя «лучше каждый раз, чтобы всегда иметь
                # актуальную картинку»: место могло выгореть, и вид меняется с описанием.
                #
                # Запас по описанию (kind_by_desc) заполняет только ПУСТОТУ и ни разу не
                # спорит с моделью. Живой замер этапа 32 поймал обратный порядок: модель
                # сказала «горы», а на следующем раунде без метки словарь примет пересчитал
                # то же описание в «холмы» и молча затёр её слово. Слово модели весомее
                # догадки по прозе — словарь берётся только там, где вида нет вовсе.
                if visited is not None:
                    fresh_kind = clean_kind(scene.get("kind"))
                    if not fresh_kind and not visited.get("kind"):
                        fresh_kind = kind_by_desc(visited.get("desc"))
                    if fresh_kind and fresh_kind != visited.get("kind"):
                        visited["kind"] = fresh_kind
                        diag.info(f"ВИД места «{visited.get('name')}»: {fresh_kind}")
                    if visited.get("cell"):
                        diag.info(f"КАРТА: «{visited.get('name')}» на клетке "
                                  f"{visited['cell']}")
                # Размер поселения (этап 30). Слово решает, насколько богаты полки лавок,
                # и применяется ДО apply_scene_traders ниже: лавка, открытая этой же сценой,
                # обязана разложиться по размеру ЭТОГО поселения, а не прошлого.
                #
                # Молчание модели прежнее слово НЕ стирает: метка появилась позже самой
                # игры, и партия, где рассказчик её иногда забывает, не должна терять
                # размер города, в котором отряд стоит третий раунд.
                raw_town = scene.get("size")
                if raw_town:
                    new_town = town_size(raw_town)
                    if new_town != self.state.get("town"):
                        diag.info(f"РАЗМЕР: поселение «{new_town}» "
                                  f"(слово модели: «{raw_town}»), "
                                  f"полка лавки до {town_stock_limit(new_town)} позиций")
                    self.state["town"] = new_town
                # Личный блок ложится в журнал игрока. Это замена блока ЗНАНИЕ: раньше
                # модель отбирала «что запомнить» отдельной строкой, и отбирала плохо —
                # пересказывала уже записанное и путала, кому что известно. Личный блок
                # для этого годится лучше по построению: он и есть «то, что узнал только
                # он», адресат в нём уже указан маркером, а повторы снимает merge_knowledge.
                journal = [{"text": text, "knows": [player_name], "round": round_number}
                           for player_name, text in private.items()]
                knowledge, dropped = merge_knowledge(self.state["knowledge"], journal)
                self.state["knowledge"] = knowledge
                if dropped:
                    print(f"вытеснено записей журнала по лимиту: {dropped}")
                effects = self.apply_conditions(conditions)
                # Лавки из блока ТОРГОВЕЦ (этап 26). Строго ПОСЛЕ разбора места: город
                # торговца берётся из МЕСТО этой же сцены, и до его применения привязывать
                # лавку было бы некуда — она уехала бы в прошлый город.
                trade_news = self.apply_scene_traders(scene.get("traders") or [])
                # Блок КАРТА строит поле боя. Принимается только когда бой активен и
                # поля ещё нет: иначе модель, повторившая маркер по инерции, перерисовала
                # бы арену посреди схватки и стёрла расстановку.
                battle_now = self.state.get("battle") or {}
                if scene.get("map") and battle_now.get("active") \
                        and not battle_now.get("ready"):
                    map_report = apply_map_block(battle_now, scene["map"],
                                                level=self.battle_level(battle_now))
                    diag.info(f"КАРТА построена: {map_report}")
                    if map_report.get("stats"):
                        # Откуда взялись числа каждого врага: «bestiary» или тир словом.
                        # Хосту это единственный способ понять, почему бой оказался
                        # слишком лёгким или слишком злым.
                        diag.info("КАРТА: параметры врагов — "
                                  + ", ".join(f"{name}: {src}"
                                              for name, src in map_report["stats"].items()))
                    # Размер сетки задаёт сервер, поэтому «модель прислала свой» — это
                    # норма, а не ошибка; в журнал идёт для того, чтобы было видно,
                    # насколько инструкция про «размер не пиши» соблюдается.
                    if map_report.get("size_ignored"):
                        diag.info(f"КАРТА: размер модели {map_report['size_ignored']} "
                                  f"проигнорирован, поле "
                                  f"{battle_now['width']}×{battle_now['height']}")
                    if map_report.get("clamped"):
                        diag.info(f"КАРТА: врагов подтянуто внутрь сетки — "
                                  f"{map_report['clamped']}")
                    if not battle_now.get("ready"):
                        # Блок пришёл, но врагов в нём не было. Считаем попытки:
                        # просить построение вечно значит вечно платить ~190 токенов
                        # за инструкцию, которую модель не выполняет.
                        self.map_attempts += 1
                        diag.warn(f"КАРТА без противников, попытка "
                                  f"{self.map_attempts} из {MAP_BUILD_ATTEMPTS}")
                        if self.map_attempts >= MAP_BUILD_ATTEMPTS:
                            battle_now["ready"] = True
                            diag.warn("сдаюсь: бой пойдёт на пустом поле, "
                                      "врагов расставит хост через /enemy")
                            await self.system("Рассказчик не расставил противников на "
                                              "карте. Хост может добавить их командой "
                                              "/enemy ИМЯ X Y.")
                elif scene.get("map"):
                    print("КАРТА: блок пришёл, но поле уже построено или боя нет — отброшен")
                    diag.warn("КАРТА отброшена: поле уже построено или боя нет")
                elif battle_now.get("active") and not battle_now.get("ready") \
                        and not battle_activated:
                    # Бой идёт, поля нет, и модель блок не прислала. Хосту это надо
                    # видеть: иначе игроки стоят на пустой сетке и не понимают, почему.
                    # На раунде АКТИВАЦИИ боя молчим: поле сейчас достроится отдельным
                    # запросом (build_battle_field), пустое поле здесь — норма.
                    self.map_attempts += 1
                    print("КАРТА: бой активен, но модель не прислала блок — поле пустое")
                    diag.warn(f"блок КАРТА не пришёл, попытка {self.map_attempts} "
                              f"из {MAP_BUILD_ATTEMPTS}")
                    if self.map_attempts >= MAP_BUILD_ATTEMPTS:
                        battle_now["ready"] = True
                        diag.warn("сдаюсь: инструкция построения уходит из промпта")
                # Блок ПРЕДМЕТЫ у модели отобран целиком (этап 22): сумки приватны, и
                # рассказчик не источник вещей. Разбор маркер по-прежнему узнаёт
                # (parse.DROPPED), поэтому «+ верёвка» не выльется игрокам в прозу; сюда
                # словарь items приходит уже пустым. Проверка оставлена сторожем: если
                # блок однажды вернут в формат, отсутствие обработчика будет видно хосту,
                # а не проявится молчаливым исчезновением дельт.
                if items:
                    print(f"ПРЕДМЕТЫ: блок рассказчика отброшен "
                          f"(адресатов {len(items)}) — сумками распоряжается игра")
                    diag.warn(f"блок ПРЕДМЕТЫ отброшен: {len(items)} адресатов")
                # ХП у торговли отобраны самим форматом; если модель всё же их написала,
                # код молча не применяет — иначе лавка стала бы вторым источником урона.
                #
                # РАУНД ЗАВЯЗКИ БОЯ (этап 27) — второй такой случай, и он из живой партии:
                # «попал на бродячих собак и получил урон вне боя до того, как начался бой
                # с ними». В раунде, где модель ОБЪЯВИЛА бой (battle_activated), проза
                # описывает первую стычку — и урон из блока ХП там подменяет собой бросок
                # попадания, инициативу и дистанцию, то есть весь бой, который начнётся
                # следующей строкой. Засада в 5e даёт преимущество на первый удар, а не
                # свободное ранение до инициативы.
                #
                # Ловушки и лава не страдают: они бывают в мирной сцене, а мирная сцена
                # боя не объявляет.
                #
                # РАУНД КОНЦА БОЯ (этап 34) — третий случай, и он симметричен завязке.
                # Живая партия: «я почему то постоянно получаю неоправданный урон». В
                # раундах 19 и 26 бой закончился ПО ФАКТУ (последний враг пал), проза
                # пересказывала схватку — и в обоих модель дописала «ХП: Lich -4» за урон,
                # который код уже списал броском в раунде 17. Во втором случае она даже
                # объяснилась в самом блоке: «(вы получили урон в 17 раунде, который не был
                # списан в блоке, учитываю его сейчас)». Итог: 4 честных хита от врага
                # превратились в 10 из 10 запаса, и половину игрок получил в тишине, когда
                # бить его было уже некому.
                #
                # Причина глубже забывчивости модели: в бою у неё блок ХП отобран, и раунд
                # победы — первый, где он снова разрешён. Она видит в промпте старую прозу
                # с раной, не находит своей записи о ней и «доначисляет». Поэтому отказ,
                # а не обрезка: этим раундом бой ещё шёл, и весь его урон уже посчитан
                # броском. Пропустить настоящую мирную рану в раунде победы дешевле, чем
                # списать выдуманную, — рану модель опишет и в следующем раунде.
                if self.state.get("scene_type") == "торговля":
                    if health:
                        print(f"торговля: отброшены блоки ХП рассказчика ({len(health)})")
                elif battle_activated and health:
                    diag.warn(f"ХП: {len(health)} блоков отброшены — этим раундом объявлен "
                              f"бой, и урон должен прийти броском, а не прозой")
                    print(f"завязка боя: отброшены блоки ХП рассказчика ({len(health)})")
                elif battle_just_ended and health:
                    diag.warn(f"ХП: {len(health)} блоков отброшены — этим раундом бой "
                              f"закончился, и весь его урон уже списан броском")
                    diag.count("отброшенных блоков ХП на конце боя", len(health))
                    print(f"конец боя: отброшены блоки ХП рассказчика ({len(health)})")
                else:
                    # «Идёт ли схватка» решается ПО ФАКТУ поля, а не по типу сцены: тип
                    # модель только что могла сменить, а обрезка мирного урона должна
                    # смотреть на то, есть ли настоящий бой с бросками.
                    battle_hp = self.state.get("battle") or {}
                    hurt = self.apply_scene_hp(
                        health, during_battle=bool(battle_hp.get("active")
                                                   and battle_hp.get("ready")))
                # Перемещения врагов из блока ХОД (этап 19в). Применяются только на
                # готовом поле и только к неигрокам; проверку дистанции и стен делает
                # validate_move — тот же аппарат, что и для хода игрока. Модель
                # ПРЕДЛАГАЕТ ход, код РЕШАЕТ, законен ли он.
                #
                # В разделённом бою ходы уже применены тактиком выше, и повторно их
                # брать НЕЛЬЗЯ: у комментатора блок ХОД отобран, но модель может написать
                # его по привычке — и тогда фигурки сдвинулись бы дважды за раунд.
                if split:
                    if scene.get("moves"):
                        diag.warn(f"комментатор раунда {round_number} прислал блок ХОД "
                                  f"({len(scene['moves'])} строк) — отброшен: "
                                  f"противников водит тактик")
                else:
                    moved_enemies, rejected_moves = \
                        self.apply_enemy_moves(scene.get("moves") or [])
                    self.log_enemy_moves(moved_enemies, rejected_moves)
                # Сроки эффектов тикают ПОСЛЕ навешивания новых: иначе эффект, выданный
                # в этой же сцене на один раунд, исчез бы, не дожив до следующей.
                expired = self.expire_conditions()
                # Ход помечается местом (этап 31), чтобы свёрнутое событие знало, ГДЕ оно
                # произошло. В промпт штамп НЕ печатается: место сцены и так стоит строкой,
                # а сорок ходов по два токена стоили бы дороже, чем весь блок знакомых мест.
                self.state["history"].append({"round": round_number, "actions": actions,
                                              "rolls": rolls, "public": public,
                                              "private": private,
                                              "place": self.state.get("place") or ""})
                self.state["round"] = round_number + 1
                # Механика этого раунда уже уехала в промпт и в чат: держать её дальше
                # значит пересказывать рассказчику одни и те же спасброски каждый раунд.
                # Ровно та болезнь, которую этап 7 вылечил удалением опоры из промпта сжатия.
                # Сравниваем со СНИМКОМ, а не чистим целиком: пока шёл запрос, могла
                # добавиться свежая строка (второй игрок успел позвать /aid), и её
                # рассказчик ещё не видел.
                self.state["mechanics"] = [text for text in (self.state.get("mechanics") or [])
                                           if text not in mechanics]
                save_state(self.state)
                message = None

        if message:
            await self.broadcast({"type": "error", "message": message})
            return
        if prose_lost:
            # Раунд состоялся, а рассказать о нём некому. Игроки должны узнать об этом
            # прямо: механика уже уехала им в чат, и молчание выглядело бы как зависший
            # сервер. Заявки НЕ возвращаются — повтор сдвинул бы противников дважды.
            await self.system(f"Рассказчик не описал раунд ({prose_lost}). "
                              f"Бой продолжается: ходы и удары этого раунда в силе, "
                              f"заявляйте следующий.")
            for name, text in expired:
                await self.system(f"{name} больше не «{text}»: срок эффекта вышел.")
            await self.send_state()
            asyncio.create_task(self.maybe_resolve())
            return
        if model and model != self.model:
            # Полезно знать: основная модель кончилась, работаем на резервной.
            await self.system(f"Сцену написала резервная модель {model}.")
        if type_changed:
            await self.system(f"Тип сцены: {type_changed}.")
        if initiative:
            # Числа объявляются игрокам, как у спасбросков: порядок ходов решил код,
            # и решение должно быть проверяемым.
            await self.system(self.initiative_phrase(initiative))
        if place_changed:
            await self.system(f"Локация: {place_changed}.")
        # Лавка объявляется ПОСЛЕ локации и ДО прозы: сперва игрок узнаёт, где он, потом
        # что здесь торгуют, потом читает сцену — витрина к этому моменту уже на экране.
        for line in trade_news:
            await self.system(line)
        await self.send_scene(public, private, model)
        # Эффекты объявляются по той же причине, и особенно их СНЯТИЕ: снимает их код по
        # сроку, и без объявления игрок увидел бы, что «отравлен» пропал из карточки сам,
        # то есть решил бы, что это сбой.
        for name, text, rounds in effects:
            await self.system(f"{name} получает состояние: {text}"
                              + (f", {rounds_word(rounds)}." if rounds else "."))
        for name, text in expired:
            await self.system(f"{name} больше не «{text}»: срок эффекта вышел.")
        # Здоровье — после сцены и по той же причине, только цена выше: смерть персонажа
        # не должна быть выводом из прозы, её объявляет игра.
        for name, result in hurt:
            await self.announce_hp(name, result, source="scene")
        # Бой активировался этим раундом, а поле ещё пустое: достраиваем его тем же ходом
        # отдельным запросом, чтобы игрок не увидел голую сетку. Делается ПОСЛЕ рассылки
        # прозы (игрок уже читает завязку боя, пока строится карта) и вне блокировки — это
        # сетевой вызов. Ошибка построения не рушит раунд: поле останется пустым, и хост
        # добьёт его через /enemy, ровно как в старой двухфазной схеме.
        if battle_activated:
            await self.build_battle_field(round_number)
        await self.send_state()
        # Сжатие запускаем после рассылки сцены, чтобы игроки не ждали лишний запрос.
        asyncio.create_task(self.maybe_compress())
        # Пока шла генерация, игроки могли заявить действия на следующий раунд: их вызовы
        # maybe_resolve отбились по resolving=True, и без этой строки очередь висела бы
        # до чьей-нибудь новой заявки. Отдельной задачей, а не вызовом: иначе цепочка
        # заготовленных раундов росла бы стеком вызовов.
        #
        # Важно, что это ПОСЛЕ ветки ошибки с её return: при недоступной модели заявки
        # возвращаются в очередь, ожидающих не остаётся, и автоперезапуск здесь молотил бы
        # по API в цикле.
        asyncio.create_task(self.maybe_resolve())

    async def build_battle_field(self, round_number):
        """Достраивает поле боя тем же ходом, когда бой только что начался.

        Раньше карта строилась ТОЛЬКО следующим раундом: сцена объявляла бой, поле
        помечалось неготовым, и до следующей заявки игрока экран показывал пустую сетку
        с одной его фигурой. Решение пользователя — строить сразу: отдельный запрос к
        модели ровно за блоком КАРТА, применение через тот же apply_map_block, что и в
        обычном раунде.

        Отдельный запрос, а не разбор уже полученной сцены: сцена активации боя ещё не
        просила карту (в тот момент scene_type только менялся на «бой»), поэтому блока
        КАРТА в ней нет. Зато теперь battle.active=True и ready=False, значит промпт
        построения соберётся сам.

        Спрашивает ТАКТИК на боевой модели (этап 20): прозы здесь не нужно вовсе, нужен
        один блок КАРТА, а форма места — работа того же, кто потом водит по нему фигуры.
        Бюджет размышлений свой и большой (MAP_THINKING_BUDGET): построить место сложнее,
        чем выбрать клетку.

        Ошибка запроса поле не рушит: остаётся пустым, хост добьёт /enemy. Именно так
        вела себя старая двухфазная схема при недоступной модели.
        """
        battle_now = self.state.get("battle") or {}
        if not (battle_now.get("active") and not battle_now.get("ready")):
            return
        scene, error, _model = await generate_scene(
            self.state, {}, {}, self.battle_model(),
            thinking_budget=MAP_THINKING_BUDGET, role=prompt_builder.TACTICIAN)
        async with self.lock:
            battle_now = self.state.get("battle") or {}
            # Пока шёл запрос, бой мог кончиться или поле — построиться (второй игрок
            # успел прокрутить раунд). Тогда достраивать нечего.
            if not (battle_now.get("active") and not battle_now.get("ready")):
                return
            if error or not scene or not scene.get("map"):
                self.map_attempts += 1
                diag.warn(f"достройка поля: карта не пришла ({error or 'нет блока'}), "
                          f"попытка {self.map_attempts} из {MAP_BUILD_ATTEMPTS}")
                if self.map_attempts >= MAP_BUILD_ATTEMPTS:
                    battle_now["ready"] = True
                    diag.warn("сдаюсь: бой пойдёт на пустом поле, врагов добавит /enemy")
                    save_state(self.state)
                    await self.system("Рассказчик не построил поле боя. Можно ходить и "
                                      "начинать бой; хост добавит противников через "
                                      "/enemy ИМЯ X Y.")
                    return
                save_state(self.state)
                await self.system("Поле боя ещё не построено — заяви действие, "
                                  "рассказчик достроит его следующим ходом.")
                return
            map_report = apply_map_block(battle_now, scene["map"],
                                        level=self.battle_level(battle_now))
            diag.info(f"достройка поля: {map_report}")
            if map_report.get("stats"):
                diag.info("достройка: параметры врагов — "
                          + ", ".join(f"{name}: {src}"
                                      for name, src in map_report["stats"].items()))
            if map_report.get("size_ignored"):
                diag.info(f"достройка: размер модели {map_report['size_ignored']} "
                          f"проигнорирован, поле "
                          f"{battle_now['width']}×{battle_now['height']}")
            if map_report.get("clamped"):
                diag.info(f"достройка: врагов подтянуто внутрь сетки — "
                          f"{map_report['clamped']}")
            if not battle_now.get("ready"):
                self.map_attempts += 1
                diag.warn(f"достройка: карта без противников, попытка "
                          f"{self.map_attempts} из {MAP_BUILD_ATTEMPTS}")
                if self.map_attempts >= MAP_BUILD_ATTEMPTS:
                    battle_now["ready"] = True
                    diag.warn("сдаюсь: бой пойдёт на пустом поле, врагов добавит /enemy")
                    await self.system("Рассказчик не расставил противников. Хост может "
                                      "добавить их командой /enemy ИМЯ X Y.")
            save_state(self.state)
        await self.send_state()

    def context_report(self):
        """Что уйдёт в модель на следующем раунде."""
        text, overflow = prompt_builder.build(self.state, {}, {},
                                             budget=self.settings.context_budget_tokens,
                                             max_turns=self.settings.history_turns)
        used = prompt_builder.estimate_tokens(text)
        knowledge = self.state.get("knowledge") or []
        secret_facts = sum(1 for entry in knowledge if entry.get("knows"))
        # Сколько журнал СТОИЛ БЫ, если вернуть его модели. Сам он в промпт больше не идёт,
        # но это то число, которое понадобится, когда речь снова зайдёт о памяти рассказчика.
        pinned = prompt_builder.knowledge_block(knowledge)
        timeline = prompt_builder.events_block(self.state.get("events"))
        # Блок знакомых мест (этап 31) считается отдельно: он единственный, кто уезжает
        # в промпт КАЖДЫЙ раунд и растёт вместе с миром, — хосту нужно видеть его цену.
        neighbours = prompt_builder.places_block(self.state.get("places"),
                                                 self.state.get("place"),
                                                 self.state.get("round"))
        return (f"Контекст: ~{used} из {self.settings.context_budget_tokens} токенов. "
                f"Дословно {text.count('[Раунд ')} ходов, всего в логе {len(self.state['history'])}. "
                f"Свёрнуто событий {len(self.state.get('events') or [])}, "
                f"{len(timeline)} из {self.settings.digest_max_chars} симв шкалы, "
                f"~{prompt_builder.estimate_tokens(timeline)} токенов. "
                f"Мест в памяти {len(self.state.get('places') or {})}, "
                f"на карте {sum(1 for record in (self.state.get('places') or {}).values() if isinstance(record, dict) and clean_cell(record.get('cell')) is not None)}, "
                f"блок соседей ~{prompt_builder.estimate_tokens(neighbours)} токенов. "
                f"В журнале записей {len(knowledge)} из {KNOWLEDGE_LIMIT}, из них личных "
                f"{secret_facts}; в промпт журнал НЕ идёт "
                f"(стоил бы ~{prompt_builder.estimate_tokens(pinned)} токенов). "
                f"Личных блоков в сцене {len(self.state.get('private') or {})}. "
                f"Ждут сжатия {len(overflow)} ходов.")

    def events_report(self):
        """Названия и границы раундов, но НЕ итоги.

        Итог события хранит атрибуцию тайн, поэтому показывать его в общем чате нельзя.
        Хост читает полный текст в консоли сервера — там он печатается при сворачивании.
        """
        events = self.state.get("events") or []
        if not events:
            return "Свёрнутых событий пока нет, вся история дословная."
        numbered = "\n".join(
            f"{number}. " + ". ".join(part for part in (prompt_builder.round_span(entry),
                                                        entry.get("title") or "без названия")
                                      if part)
            for number, entry in enumerate(events, 1))
        return f"Свёрнуто событий ({len(events)}):\n{numbered}"

    async def close_event(self, writer, name, title):
        """Закрывает арку по команде человека: всё дословное прошлое станет одним событием.

        Границу ставит человек, а не модель. Маркера для этого в промпте намеренно нет:
        шестой вид блока ухудшил бы соблюдение остальных пяти, а взамен дал бы только
        подсказку — решение всё равно за хостом. Предохранитель по бюджету на месте,
        поэтому забытая команда ничего не теряет: сжатие просто случится позже и в
        произвольном месте, то есть ровно как до этого этапа.

        Свежий раунд не щадим: он и так уходит в промпт отдельно, как «Текущая сцена».
        """
        title = " ".join(title.split())[:EVENT_TITLE_CHARS]
        async with self.lock:
            if self.compressing:
                await self.send(writer, {"type": "error",
                                         "message": "Сжатие уже идёт, подожди."})
                return
            turns = list(self.state.get("history") or [])
            if not turns:
                await self.send(writer, {"type": "error",
                                         "message": "Сворачивать нечего: дословной истории нет."})
                return
            self.compressing = True
            # Копия ходов, а не всего состояния: запрос идёт без блокировки, и меняться
            # под руками у него ничего не должно.
            snapshot = json.loads(json.dumps(turns, ensure_ascii=False))
        await self.system(f"{name} закрывает событие «{title or 'без названия'}», "
                          f"рассказчик сворачивает {len(turns)} раундов.")
        error = await self.fold(snapshot, title)
        if error:
            await self.send(writer, {"type": "error",
                                     "message": f"Свернуть не удалось: {error}. "
                                                f"История цела, попробуй ещё раз."})

    async def fold(self, turns, title):
        """Общий путь сворачивания для команды и для предохранителя по бюджету.

        Возвращает текст ошибки или None. Вход: compressing уже выставлен под блокировкой.
        """
        try:
            event, folded, error = await fold_event(self.settings, turns, title)
        except Exception as failure:
            event, folded, error = None, 0, f"{type(failure).__name__}: {failure}"

        async with self.lock:
            self.compressing = False
            if error or not event or not folded:
                if error:
                    print("сжатие контекста не удалось:", error)
                    diag.warn(f"сжатие контекста не удалось: {error}")
                return error or "сжатие не дало результата"
            events, dropped = trim_events((self.state.get("events") or []) + [event],
                                          self.settings.digest_max_chars)
            self.state["events"] = events
            # Архив места (этап 31). Событие уезжает в память ТОГО места, где прошло
            # большинство его ходов, — по штампу, который каждый ход получил при разрешении.
            # Шкала при этом не трогается: событие живёт в обоих списках, а от двойного
            # показа спасает ПЕЧАТЬ (place_memory_block молчит, пока прошлый визит виден
            # в промпте). Хранить в одном месте не получилось бы: шкала вытесняет старое
            # по бюджету, а место должно помнить дольше.
            where = turns_place(turns[:folded], self.state.get("places"))
            spot = place_spot(where)
            if where and remember_place_event(self.state, where, event, spot=spot):
                diag.info(f"память места «{place_city(where)}»: событие "
                          f"«{event['title'] or 'без названия'}» (раунд {event.get('to')})")
            elif not where:
                # Ходы без штампа — это партия, начатая до этапа 31, либо раунды, в которых
                # модель ни разу не назвала место. Терять событие нельзя, но и приписать
                # его наугад некуда: в шкале оно уже лежит.
                diag.info(f"память места: событие «{event['title'] or 'без названия'}» "
                          f"не привязано — у его ходов нет места")
            # Свежие ходы могли добавиться, пока шло сжатие — режем только сжатый хвост.
            self.state["history"] = self.state["history"][folded:]
            save_state(self.state)
        # Полный текст события — хосту в консоль. В чат уходит только название: итог
        # хранит чужие тайны.
        print(f"событие «{event['title']}» из {folded} раундов: {event['outcome']}")
        if dropped:
            print(f"вытеснено событий по бюджету шкалы: {dropped}")
        await self.system(f"Свёрнуто {folded} раундов в событие "
                          f"«{event['title'] or 'без названия'}».")
        await self.send_state()
        return None

    async def maybe_compress(self):
        """Предохранитель: сворачивает не влезшие в бюджет ходы, если человек не успел.

        Границу здесь ставит переполнение бюджета, то есть она попадает в произвольное
        место и может разрезать арку пополам. Это хуже, чем /event, но лучше, чем молча
        выкидывать старые ходы из промпта.
        """
        async with self.lock:
            if self.compressing:
                return
            turns = pending_compression(self.state, self.settings)
            if not turns:
                return
            self.compressing = True
            snapshot = json.loads(json.dumps(turns, ensure_ascii=False))
        await self.fold(snapshot, "")


def run_check(settings):
    chain = model_chain(settings)
    print(f"основная модель   : {settings.model}")
    print(f"резервные         : {', '.join(chain[1:]) or 'нет'}")
    print(f"модель боя        : {getattr(settings, 'battle_model', '') or 'та же, что основная'}")
    print(f"ключ API          : {'задан' if settings.api_key else 'НЕ ЗАДАН — сервер пойдёт в локальный режим'}")
    print(f"DoH-эндпоинт      : {settings.doh_endpoint or 'выключен, только системный DNS'}")
    print(f"лимит токенов     : {settings.max_output_tokens}")
    print(f"сохранение        : {config_module.STATE_FILE}"
          f"{'' if config_module.STATE_FILE.exists() else ' (пока нет — создастся первым раундом)'}")
    print(f"бюджет контекста  : {settings.context_budget_tokens} токенов "
          f"(до {settings.history_turns} ходов дословно, шкала событий "
          f"до {settings.digest_max_chars} симв.)")
    # Лимиты бесплатного тира на gemini-3.1-flash-lite: 500 запросов в сутки, 15 в минуту,
    # 250 000 входных токенов в минуту. Считаются отдельно для каждой модели.
    print(f"лимиты тира       : 500 запросов в сутки на модель, 15 в минуту — "
          f"для пошаговой игры не ограничение")

    try:
        print(f"системный DNS     : {HOST} -> {socket.gethostbyname(HOST)}")
    except OSError as error:
        print(f"системный DNS     : не резолвит ({error.strerror or error}) — DoH обязателен")

    try:
        addresses = net.resolve(HOST, settings.doh_endpoint)
        print(f"адрес для запроса : {', '.join(addresses)}")
    except net.NetError as error:
        print(f"адрес для запроса : ПРОВАЛ — {error}")
        return 1

    if not settings.api_key:
        print("\nБез ключа проверять API нечего. Впиши ключ Google в secrets.json.")
        return 1

    try:
        models = list_models(settings)
    except (SceneError, net.NetError) as error:
        print(f"список моделей    : ПРОВАЛ — {error}")
        return 1
    print(f"список моделей    : доступно {len(models)}")

    missing = [name for name in chain if name not in models]
    for name in chain:
        print(f"  {name:32} {'НЕ НАЙДЕНА' if name in missing else 'есть'}")
    # Боевая модель проверяется отдельно: в цепочку резервных она не входит (её берёт
    # battle_model на сервере), и без этой строки опечатка в secrets.json всплывала бы
    # только первым боем, когда тактику уже пора водить противников.
    battle_name = getattr(settings, "battle_model", "")
    if battle_name:
        print(f"  {battle_name:32} "
              f"{'НЕ НАЙДЕНА (бой)' if battle_name not in models else 'есть (бой)'}")
    if settings.model in missing:
        # Подсказка не фильтруется по имени семейства намеренно: раньше здесь стоял
        # префикс «gemini», и стоило сменить поколение моделей — список выходил пустым.
        # Имена моделей — настройка, а не константа кода, поэтому показываем то,
        # что реально отдал API.
        suggestions = ", ".join(models)
        print(f"\nОсновная модель недоступна. Доступные: {suggestions[:200]}")
        return 1

    try:
        text, used = request_text(settings, "Ответь одним словом по-русски: работает")
    except (SceneError, net.NetError) as error:
        print(f"пробная генерация : ПРОВАЛ — {error}")
        return 1
    print(f"пробная генерация : ok на модели {used}, ответ: {text[:60]!r}")
    if used != settings.model:
        print("  ВНИМАНИЕ: основная модель не ответила, сработала резервная. "
              "Возможно, суточная квота основной уже израсходована.")
    print("\nВсё в порядке, можно запускать сервер.")
    return 0


def save_summary():
    """Короткая выжимка из сейва для отчёта: чем партия кончилась.

    Собирается здесь, а не в diag: журналу запрещено импортировать dnd, а при разборе
    присланного отчёта первый вопрос — на каком раунде, в каком месте и с каким
    здоровьем всё остановилось. Читаем копию сейва и ничего не меняем.
    """
    try:
        state = load_state()
    except Exception as error:
        return f"сейв не прочитан: {type(error).__name__}: {error}"
    players = state.get("players") or {}
    battle = state.get("battle") or {}
    place = state.get("place")
    return "\n".join([
        f"файл: {config_module.STATE_FILE}",
        f"раунд: {state.get('round')}, тип сцены: {state.get('scene_type')}",
        f"место: {place if isinstance(place, str) and place else '—'}",
        f"хост: {state.get('host') or '—'}",
        "игроки: " + (", ".join(f"{name} {player.get('hp')}/{player.get('max_hp')} хп"
                                for name, player in players.items()) or "нет"),
        f"бой: активен={bool(battle.get('active'))}, поле готово={bool(battle.get('ready'))}, "
        f"противников {len(enemy_units(battle))}",
        f"ходов в истории: {len(state.get('history') or [])}, "
        f"событий: {len(state.get('events') or [])}, "
        f"мест в реестре: {len(state.get('places') or {})}",
    ])


def main():
    # В собранном exe вывод при перенаправлении буферизуется блоками, и лог кажется пустым,
    # а кодировка берётся не консольная. В терминале оставляем как есть, в файл пишем UTF-8.
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream.isatty():
                stream.reconfigure(line_buffering=True)
            else:
                stream.reconfigure(encoding="utf-8", line_buffering=True)
        except (AttributeError, OSError, ValueError):
            pass
    parser = argparse.ArgumentParser(description="DND AI DM server")
    parser.add_argument("--model", help="имя модели Google")
    parser.add_argument("--list-models", action="store_true", help="показать доступные модели")
    parser.add_argument("--check", action="store_true", help="проверить сеть, ключ и модель")
    parser.add_argument("--report", action="store_true",
                        help="собрать один файл журналов для разбора и выйти")
    args = parser.parse_args()

    # Журнал в файл вдобавок к консоли: у сервера консоль есть, но она закрывается
    # вместе с окном, и разбираться в упавшей сессии постфактум было нечем.
    log_path = diag.setup("server")
    diag.install_hooks("на сервере")
    if log_path:
        print(f"журнал: {log_path}")

    settings = load_config()
    if args.model:
        settings = settings._replace(model=args.model)
    # Ключ — в список запрещённых строк ДО первого запроса: он едет в строке запроса к
    # Gemini, то есть попадает в любое сообщение об ошибке, где эта строка упомянута.
    # Журнал теперь собирают и отправляют на разбор, и утечка здесь стоит дорого.
    diag.secret(settings.api_key)

    if args.report:
        # Сборка отчёта — отдельный запуск, а не действие внутри партии: собирать его
        # надо ПОСЛЕ игры, когда сервер уже закрыт, и вручную ничего искать не придётся.
        target = diag.report(extra=[("состояние партии", save_summary())])
        if not target:
            print("отчёт собрать не удалось: папка журналов недоступна для записи.")
            raise SystemExit(1)
        print(f"отчёт собран: {target}")
        print(f"размер: {os.path.getsize(target)} байт. Ключ Google в файл не попадает — "
              f"его можно отправлять на разбор.")
        return

    if args.check:
        raise SystemExit(run_check(settings))

    if args.list_models:
        if not settings.api_key:
            print("API key не найден: создай secrets.json или задай GOOGLE_API_KEY.")
            return
        try:
            print("\n".join(list_models(settings)))
        except (SceneError, net.NetError) as error:
            print(f"Не удалось получить список моделей: {error}")
        return

    print(f"DND server: {LISTEN_HOST}:{PORT}, model={settings.model}, "
          f"battle={settings.battle_model or settings.model}, "
          f"fallback={','.join(model_chain(settings)[1:]) or '-'}, "
          f"API={'on' if settings.api_key else 'off'}, "
          f"DoH={settings.doh_endpoint or 'off'}")
    # То же самое — в журнал. При разборе присланного отчёта это первые строки, по
    # которым видно, чем игра вообще располагала: есть ли ключ, какая модель основной,
    # какие сроки ожидания. Половина «нейросеть отвечает не так» объясняется здесь.
    diag.info(f"настройки: порт {PORT}, модель {settings.model}, "
              f"боевая {settings.battle_model or settings.model}, "
              f"резерв {','.join(model_chain(settings)[1:]) or 'нет'}, "
              f"ключ {'есть' if settings.api_key else 'НЕТ (локальный режим)'}, "
              f"DoH {settings.doh_endpoint or 'выключен'}, "
              f"бюджет контекста {settings.context_budget_tokens}, "
              f"лимит вывода {settings.max_output_tokens}, "
              f"срок запроса {settings.request_timeout} с, раунда {settings.round_timeout} с, "
              f"протокол {PROTO_VERSION}")
    diag.info(f"сейв: {config_module.STATE_FILE}")
    # Где лежит партия — печатаем всегда (этап 28). Раньше путь не назывался нигде, и
    # «я удалил сохранение» у игрока означало не то же самое, что у игры: сейв лежал
    # рядом с exe, а журналы в %LOCALAPPDATA%. Теперь оба в save/, и путь виден сразу.
    print(f"сохранение: {config_module.STATE_FILE}")

    async def run():
        server = await asyncio.start_server(GameServer(settings.model, settings).add_client,
                                           LISTEN_HOST, PORT)
        async with server:
            await server.serve_forever()

    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        print("\nСервер остановлен.")
    finally:
        # Сводка счётчиков последней строкой журнала. Первые вопросы по присланному
        # отчёту короткие — сколько было раундов, сколько запросов сорвалось, сколько
        # раз разметка приехала битой, — и отвечать на них чтением всего файла глупо.
        diag.summary()
        diag.info("сервер остановлен")


if __name__ == "__main__":
    main()
