"""Команды и оркестрация здоровья персонажей."""

try:
    import diag
except ImportError:
    class _NoDiag:
        info = warn = staticmethod(lambda *a: None)
        count = staticmethod(lambda *a, **k: None)
    diag = _NoDiag()

try:
    from .. import rules
    from ..state import (DEAD, DYING, HP_DEAD, HP_NOT_DYING, HP_NO_CHANGE,
                         HP_TOO_BIG, apply_death_save, apply_hp, can_act,
                          absorb_damage, cap_peace_damage, condition_line, peace_damage_limit,
                         save_state, set_hp, stabilize, state_of)
except ImportError:
    import rules
    from state import (DEAD, DYING, HP_DEAD, HP_NOT_DYING, HP_NO_CHANGE,
                       HP_TOO_BIG, apply_death_save, apply_hp, can_act,
                        absorb_damage, cap_peace_damage, condition_line, peace_damage_limit,
                       save_state, set_hp, stabilize, state_of)


class HealthMixin:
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
        ward = absorb_damage(card, damage)
        result = apply_hp(card, -ward["remaining"], trusted=True) \
            if ward["remaining"] else {"ok": True, "delta": 0, "hp": card.get("hp"),
                                        "max_hp": effective_max_hp(card)}
        result["ward_absorbed"] = ward["absorbed"]
        result["ward"] = ward["ward"]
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
            ward = absorb_damage(player, -delta) if delta < 0 else None
            applied_delta = -ward["remaining"] if ward is not None else delta
            result = apply_hp(player, applied_delta)
            if ward is not None:
                result["ward_absorbed"] = ward["absorbed"]
                result["ward"] = ward["ward"]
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
