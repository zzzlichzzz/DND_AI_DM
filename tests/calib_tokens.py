"""Калибровка: сколько символов русского текста приходится на токен Gemini."""
import json
import sys
from pathlib import Path

ROOT = Path(r"D:\vajno\Godot\DND")
sys.path.insert(0, str(ROOT))

from dnd import net
from dnd import google_backend as gb
from dnd.config import load_config

BASE = load_config()
MODEL = BASE.model


def count_tokens(text):
    path = f"/v1beta/models/{MODEL}:countTokens?key={BASE.api_key}"
    payload = {"contents": [{"parts": [{"text": text}]}]}
    status, data, raw = net.request_json(gb.HOST, path, payload, timeout=60,
                                        doh_endpoint=BASE.doh_endpoint, attempts=2)
    if status != 200:
        return None, f"{status}: {((data or {}).get('error') or {}).get('message','')[:80]}"
    return data.get("totalTokens"), None


SCENE = ("Тяжёлый, спёртый воздух подземелья давит на плечи, а единственным источником света "
         "остаётся дрожащее пламя факела. Перед вами массивная дубовая дверь склепа, окованная "
         "потемневшим от сырости железом и украшенная зловещими барельефами. Торин, ты "
         "перехватываешь топор поудобнее и чувствуешь, как холод камня пробирается под кольчугу. "
         "Лютик нервно перебирает струны, и звук отдаётся эхом в глубине коридора. ")

SAMPLES = [
    ("короткая русская фраза", "Отряд стоит перед дверью склепа."),
    ("абзац русской прозы", SCENE),
    ("пять абзацев", SCENE * 5),
    ("двадцать абзацев", SCENE * 20),
    ("JSON с русскими ключами",
     json.dumps({"Торин": {"description": "дворф-воин", "hp": 7, "max_hp": 10, "conditions": "ранен"},
                 "Лютик": {"description": "бард", "hp": 9, "max_hp": 10, "conditions": ""}},
                ensure_ascii=False)),
    ("английский текст для сравнения",
     "The heavy oak door of the crypt is bound with iron darkened by centuries of damp. " * 6),
]

print(f"модель для подсчёта: {MODEL}\n")
print(f"{'образец':32} {'символов':>9} {'токенов':>8} {'симв/токен':>11}")
ratios = []
for label, text in SAMPLES:
    tokens, error = count_tokens(text)
    if error:
        print(f"{label:32} {len(text):>9} {'ОШИБКА':>8}  {error}")
        continue
    ratio = len(text) / tokens
    print(f"{label:32} {len(text):>9} {tokens:>8} {ratio:>11.2f}")
    if "английск" not in label:
        ratios.append(ratio)

if ratios:
    worst = min(ratios)
    print(f"\nхудший (самый плотный) случай для русского: {worst:.2f} симв/токен")
    print(f"безопасная оценка для кода: делить длину на {worst:.1f} и это будет ВЕРХНЯЯ граница токенов")

print("\n=== расход квоты: countTokens отдельный от generateContent? ===")
tokens, error = count_tokens("проверка")
print(f"  ещё один countTokens: {'ok, ' + str(tokens) + ' токенов' if not error else error}")

print("\n=== сколько раундов истории влезает в разные бюджеты ===")
one_turn = len(SCENE) + 200          # сцена + действия и броски раунда
worst = min(ratios) if ratios else 2.5
for budget in (8000, 16000, 32000, 128000, 256000):
    turns = int(budget * worst / one_turn)
    print(f"  бюджет {budget:>7} токенов -> примерно {turns:>5} раундов дословной истории")
