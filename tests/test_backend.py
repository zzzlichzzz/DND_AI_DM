"""Аварийные ответы Gemini: раньше три из них роняли соединение игрока."""
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(r"D:\vajno\Godot\DND")
sys.path.insert(0, str(ROOT))

import dnd.config as config
import dnd.google_backend as gb
import dnd.net as net

FAILS, OKS = [], []


def check(n, c, e=""):
    (OKS if c else FAILS).append(n)
    print(("  ok   " if c else "  FAIL ") + n + (f" -> {e}" if e else ""))


STATE = {"round": 3, "story": "Вы в таверне.", "players": {"Аня": {"hp": 7, "max_hp": 10}}, "history": []}
ACTIONS = {"Аня": "Атакую орка"}
ROLLS = {"Аня": 17}

LAST = {}


def fake(status, data, raw=None):
    def inner(host, path, payload=None, timeout=90, doh_endpoint=None, attempts=3, **kw):
        LAST["path"] = path
        LAST["payload"] = payload
        LAST["doh"] = doh_endpoint
        return status, data, raw if raw is not None else json.dumps(data or {})
    return inner


def boom(exc):
    def inner(*a, **kw):
        raise exc
    return inner


print("== формирование запроса ==")
gb.net.request_json = fake(200, {"candidates": [{"content": {"parts": [{"text": " Орк падает. "}]}}]})
story, error, used = asyncio.run(gb.generate_scene(STATE, ACTIONS, ROLLS, "my-model"))
check("сцена извлечена и обрезана", story == "Орк падает." and error is None, (story, error))
check("путь с моделью и ключом", "/v1beta/models/my-model:generateContent?key=" in LAST["path"], LAST["path"])
cfg = LAST["payload"]["generationConfig"]
check("maxOutputTokens = 2500 (было 700)", cfg["maxOutputTokens"] == 2500, cfg)
check("thinkingBudget = 0", cfg.get("thinkingConfig") == {"thinkingBudget": 0}, cfg)
check("DoH передан в сетевой слой", LAST["doh"] == "https://xbox-dns.ru/dns-query", LAST["doh"])
prompt = LAST["payload"]["contents"][0]["parts"][0]["text"]
check("промпт: сцена, игроки, действия, броски",
      all(x in prompt for x in ("Вы в таверне.", '"hp": 7', "Атакую орка", "17")), prompt[:80])
check("промпт по-русски без escape", "\\u" not in prompt)

print("== ответы, которые РАНЬШЕ роняли сервер ==")
killers = [
    ("candidates = []", fake(200, {"candidates": []})),
    ("parts = []", fake(200, {"candidates": [{"content": {"parts": []}}]})),
    ("нет ключа parts", fake(200, {"candidates": [{"content": {"role": "model"}, "finishReason": "SAFETY"}]})),
    ("не JSON от прокси", fake(200, None, "<html>502 Bad Gateway</html>")),
    ("parts[0] без text", fake(200, {"candidates": [{"content": {"parts": [{"functionCall": {}}]}}]})),
    ("MAX_TOKENS без текста", fake(200, {"candidates": [{"content": {"parts": []}, "finishReason": "MAX_TOKENS"}]})),
    ("блокировка промпта", fake(200, {"promptFeedback": {"blockReason": "SAFETY"}})),
]
for label, stub in killers:
    gb.net.request_json = stub
    try:
        story, error, used = asyncio.run(gb.generate_scene(STATE, ACTIONS, ROLLS, "m"))
        check(f"{label}: ошибка вернулась, исключения нет", story is None and bool(error), error)
    except Exception as e:
        check(f"{label}: ошибка вернулась, исключения нет", False, f"НЕПЕРЕХВАЧЕНО {type(e).__name__}: {e}")

print("== HTTP-ошибки переводятся в понятный текст ==")
http_cases = [
    ("гео-блок", 400, {"error": {"code": 400, "status": "FAILED_PRECONDITION",
                                 "message": "User location is not supported for the API use."}}, "регион"),
    ("плохой ключ", 403, {"error": {"code": 403, "message": "API key not valid"}}, "ключ отклонён"),
    ("нет модели", 404, {"error": {"code": 404, "message": "models/x is no longer available"}}, "модель не найдена"),
    ("квота", 429, {"error": {"code": 429, "message": "Quota exceeded"}}, "квота"),
    ("перегрузка", 503, {"error": {"code": 503, "message": "high demand"}}, "перегружен"),
]
for label, status, data, expect in http_cases:
    gb.net.request_json = fake(status, data)
    story, error, used = asyncio.run(gb.generate_scene(STATE, ACTIONS, ROLLS, "m"))
    check(f"{label} -> внятный текст", story is None and expect in error, error)

print("== модель без поддержки thinkingConfig: авто-повтор без него ==")
calls = []


def adaptive(host, path, payload=None, **kw):
    calls.append(payload["generationConfig"].get("thinkingConfig"))
    if "thinkingConfig" in payload["generationConfig"]:
        return 400, {"error": {"message": "Thinking budget is not supported for this model."}}, ""
    return 200, {"candidates": [{"content": {"parts": [{"text": "сцена без thinking"}]}}]}, ""


gb.net.request_json = adaptive
story, error, used = asyncio.run(gb.generate_scene(STATE, ACTIONS, ROLLS, "gemma-4-26b-a4b-it"))
check("повторил запрос без thinkingConfig и получил сцену", story == "сцена без thinking" and error is None, (story, error))
check("попыток ровно две: с thinking и без", calls == [{"thinkingBudget": 0}, None], calls)

print("== сетевые сбои ==")
gb.net.request_json = boom(net.NetError("не удалось определить адрес"))
story, error, used = asyncio.run(gb.generate_scene(STATE, ACTIONS, ROLLS, "m"))
check("NetError -> ошибка, не исключение", story is None and "адрес" in error, error)
gb.net.request_json = boom(RuntimeError("что-то совсем неожиданное"))
story, error, used = asyncio.run(gb.generate_scene(STATE, ACTIONS, ROLLS, "m"))
check("любое исключение -> ошибка, не исключение", story is None and "неожиданная" in error, error)

print("== локальный режим без ключа ==")
saved = config.SECRETS_FILE
config.SECRETS_FILE = ROOT / "__нет_такого__.json"
import os
key_backup = os.environ.pop("GOOGLE_API_KEY", None)
story, error, used = asyncio.run(gb.generate_scene(STATE, ACTIONS, ROLLS, "m"))
check("без ключа: сцена из действий, ошибки нет",
      error is None and "Локальный режим" in story and "Атакую орка" in story and "d20=17" in story, (story, error))
if key_backup:
    os.environ["GOOGLE_API_KEY"] = key_backup
config.SECRETS_FILE = saved

print()
print(f"РЕЗУЛЬТАТ: ok={len(OKS)} fail={len(FAILS)}")
for f in FAILS:
    print("  FAILED:", f)
sys.exit(1 if FAILS else 0)
