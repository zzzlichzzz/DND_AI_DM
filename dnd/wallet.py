"""Кошелёк карточки: деление, пополнение и списание денег.

money.py определяет сумму и номиналы, а этот модуль отвечает на вопрос, у кого
сколько денег. Он правит только поле gold переданной карточки и не знает о сейве.
"""

try:
    from .money import clean_money
except ImportError:
    from money import clean_money


def split_gold(amount, names):
    """Делит монеты поровну, остаток первому. Возвращает {имя: медяки}.

    Остаток первому, а не в воздух: семь монет на двоих — это четыре и три, а не три
    и три с двумя потерянными. Порядок имён задаёт вызывающий, и он же несёт смысл
    «первый» — у нас это порядок фигурок на карте.

    Делятся МЕДЯКИ, то есть делёж всегда точен: в золотых «1 золотой на двоих» пришлось
    бы либо округлять, либо терять — а в медяках это ровно 50 и 50.
    """
    names = [name for name in (names if isinstance(names, list) else []) if name]
    amount = clean_money(amount)
    if not names or not amount:
        return {}
    each, extra = divmod(amount, len(names))
    share = {name: each for name in names}
    if extra:
        share[names[0]] += extra
    return {name: value for name, value in share.items() if value}


def grant_gold(player, amount):
    """ЕДИНСТВЕННЫЙ путь ПОПОЛНЕНИЯ кошелька. Возвращает, сколько медяков легло.

    Отдельной функцией по той же причине, по которой apply_items — единственный путь
    в сумку: покупка, продажа и добыча ходят сюда, и три места, прибавляющих деньги,
    разъехались бы в потолке (clean_money режет по MONEY_MAX).

    Отрицательная сумма НИЧЕГО не отнимает: это путь пополнения, и списание живёт
    отдельно (spend_gold). Одна функция «прибавить или отнять» позволила бы уйти в минус
    через знак и обошла бы проверку «хватает ли денег».
    """
    if not isinstance(player, dict):
        return 0
    was = clean_money(player.get("gold"))
    player["gold"] = clean_money(was + clean_money(amount))
    return player["gold"] - was


def spend_gold(player, amount):
    """ЕДИНСТВЕННЫЙ путь списания. Возвращает {"ok", "paid", "left", "short"}.

    Списывает ВСЁ ИЛИ НИЧЕГО: частичная оплата означала бы, что игрок отдал деньги и не
    получил товар. Не хватило — ok=False и short показывает, сколько недостаёт; фразу
    отказа собирает сервер, как во всех остальных отказах.

    Отдельно от grant_gold, а не одной функцией со знаком: проверка «хватает ли» есть
    только здесь, и объединение позволило бы обойти её отрицательным начислением.
    """
    if not isinstance(player, dict):
        return {"ok": False, "paid": 0, "left": 0, "short": clean_money(amount)}
    have = clean_money(player.get("gold"))
    need = clean_money(amount)
    if not need:
        return {"ok": False, "paid": 0, "left": have, "short": 0}
    if have < need:
        return {"ok": False, "paid": 0, "left": have, "short": need - have}
    player["gold"] = have - need
    return {"ok": True, "paid": need, "left": player["gold"], "short": 0}
