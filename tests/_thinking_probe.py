"""Замер: сколько токенов РЕАЛЬНО уходит в размышления при разных thinkingBudget.

Задаёт один и тот же боевой промпт с разными бюджетами и читает usageMetadata
ответа: thoughtsTokenCount — это факт, а не догадка. Расходует квоту (по запросу
на каждый бюджет на каждую модель).

Запуск: python tests/_thinking_probe.py [модель ...]
"""
import json
import os
import sys
import tempfile
import time
from urllib.parse import quote

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="dnd_think_")
os.environ["DND_SAVE"] = os.path.join(TMP, "save.json")
os.environ.setdefault("DND_SECRETS", os.path.join(ROOT, "dist", "secrets.json"))

from dnd import net, prompt as P, state as S  # noqa: E402
from dnd.config import load_config  # noqa: E402
from dnd.google_backend import HOST  # noqa: E402

BUDGETS = [0, 512, 1024, 2048, 4096, -1]
MODELS = sys.argv[1:] or ["gemini-3.1-flash-lite", "gemini-3.5-flash-lite"]
# Лимит вывода в замере НАМЕРЕННО выше боевого (3500): мы измеряем, сколько модель
# ХОЧЕТ потратить на размышления, а не сколько ей позволяет текущий конфиг. С боевым
# лимитом бюджет 4096 упёрся бы в MAX_TOKENS и цифру размышлений мы бы не увидели —
# прибор мерил бы собственную настройку. Из этих чисел лимит и подбирается.
MAX_OUT = 8192
# Лимит тира 15 запросов в минуту.
PAUSE = 4.5


def battle_prompt():
    person = dict(S.new_player(), class_name="волшебник",
                  description="эльф в мокрой мантии",
                  stat_offer=[15, 14, 13, 12, 11, 10])
    S.apply_stats(person, {"СИЛ": 10, "ЛОВ": 14, "ТЕЛ": 13,
                           "ИНТ": 15, "МДР": 12, "ХАР": 11})
    st = S.default_state()
    st["players"] = {"Лич": person}
    st["scene_type"] = "бой"
    battle = S.default_battle()
    battle["active"] = True
    battle["ready"] = False
    battle["units"]["Лич"] = {"pos": [1, 10], "is_player": True, "speed": 6}
    st["battle"] = battle
    st["story"] = ("Лич спускается по залитой водой лестнице склепа. Навстречу из "
                   "темноты поднимаются три утопленника с раздутыми лицами.")
    text, _ = P.build(st, {"Лич": "бью ближайшего посохом"}, {})
    return text


def ask(settings, model, prompt, budget):
    """Один запрос. Возвращает (usage, finishReason, длина текста, ошибка)."""
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": settings.temperature,
            "maxOutputTokens": MAX_OUT,
        },
    }
    if budget is not None:
        payload["generationConfig"]["thinkingConfig"] = {"thinkingBudget": int(budget)}
    path = (f"/v1beta/models/{quote(model, safe='')}:generateContent"
            f"?key={quote(settings.api_key, safe='')}")
    status, data, raw = net.request_json(HOST, path, payload,
                                         doh_endpoint=settings.doh_endpoint)
    if status != 200:
        message = ((data or {}).get("error") or {}).get("message") or (raw or "")[:120]
        return None, None, 0, f"HTTP {status}: {message[:110]}"
    usage = (data or {}).get("usageMetadata") or {}
    candidates = (data or {}).get("candidates") or []
    finish = candidates[0].get("finishReason") if candidates else None
    parts = ((candidates[0].get("content") or {}).get("parts") or []) if candidates else []
    text = "".join(p.get("text", "") for p in parts)
    return usage, finish, text, None


def quality(text):
    """Полезность ответа для БОЯ, а не общее качество прозы.

    Замер должен отвечать на вопрос «стоит ли бюджет своих токенов», а для этого
    нужен признак, ради которого размышления вообще включены: построила ли модель поле
    и поставила ли врагов. Число строк ВРАГ — тот самый признак, из-за отсутствия
    которого в живом прогоне B тикал счётчик попыток.
    """
    upper = text.upper()
    return {"карта": "КАРТА" in upper,
            "врагов": sum(1 for line in text.splitlines()
                          if line.strip().upper().startswith("ВРАГ")),
            "стен": sum(1 for line in text.splitlines()
                        if line.strip().upper().startswith("СТЕНЫ")),
            "тип_бой": "ТИП" in upper and "БОЙ" in upper}


def main():
    settings = load_config()
    prompt = battle_prompt()
    print(f"промпт боя: ~{P.estimate_tokens(prompt)} токенов нашей оценкой, "
          f"{len(prompt)} символов")
    print(f"боевой maxOutputTokens: {settings.max_output_tokens}, в замере: {MAX_OUT}")
    rows = []
    for model in MODELS:
        print(f"\n=== {model}")
        print(f"{'бюджет':>7} {'мысли':>7} {'ответ':>7} {'вход':>6} {'всего':>7} "
              f"{'finish':>12} {'карта':>6} {'врагов':>7} {'стен':>5}")
        for budget in BUDGETS:
            usage, finish, text, error = ask(settings, model, prompt, budget)
            if error:
                print(f"{budget:>7} {'ошибка':>7}  {error}")
                sys.stdout.flush()
                time.sleep(PAUSE)
                continue
            thoughts = usage.get("thoughtsTokenCount", 0)
            out = usage.get("candidatesTokenCount", 0)
            inp = usage.get("promptTokenCount", 0)
            total = usage.get("totalTokenCount", 0)
            marks = quality(text)
            print(f"{budget:>7} {thoughts:>7} {out:>7} {inp:>6} {total:>7} "
                  f"{str(finish):>12} {'да' if marks['карта'] else 'нет':>6} "
                  f"{marks['врагов']:>7} {marks['стен']:>5}")
            sys.stdout.flush()
            rows.append({"model": model, "budget": budget, "thoughts": thoughts,
                         "output": out, "input": inp, "total": total,
                         "finish": str(finish), "chars": len(text), **marks,
                         "text": text})
            time.sleep(PAUSE)
    out_path = os.path.join(ROOT, "thinking_probe.json")
    with open(out_path, "w", encoding="utf-8") as handle:
        json.dump(rows, handle, ensure_ascii=False, indent=2)
    print(f"\nсырые числа и ответы целиком: {out_path}")
    if rows:
        real = rows[0]["input"]
        mine = P.estimate_tokens(prompt)
        print(f"калибровка входа: наша оценка {mine} против настоящих {real} "
              f"({mine / real:.2f}x)")


if __name__ == "__main__":
    main()
