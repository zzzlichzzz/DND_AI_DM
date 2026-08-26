import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, r"D:\vajno\Godot\DND")
import build as B  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="dnd_audit_"))
B.DIST = TMP
# Настоящий ключ Google — ASCII, 39 символов. Берём такой же по форме.
KEY = "AIzaFAKEKEYforAuditTest_0123456789abc"

client = next(t for t in B.TARGETS if t["name"] == "DND-client")
server = next(t for t in B.TARGETS if t["name"] == "DND-server")
# Позитивные маркеры берём из самого build.py, а не списком вручную: в present уже
# дважды добавлялись новые модули (justwoker_backend, diag), и записанный руками
# набор молча превращал половину пунктов в ложные провалы «проверка ослепла».
CLIENT_PRESENT = "".join(client["present"])
SERVER_PRESENT = "".join(server["present"])
# Пункт 9 подменяет B.read_key заглушкой, поэтому настоящую функцию держим отдельно:
# иначе проверки пункта 13 измеряли бы заглушку и проходили по ложной причине.
REAL_READ_KEY = B.read_key
bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


def make(name, text):
    (TMP / f"{name}.exe").write_bytes(text.encode("utf-8"))


print("\n1) честный клиент -> чисто")
make("DND-client", "мусор" * 100 + CLIENT_PRESENT + "ещё мусор")
check("проблем нет", B.audit(client, KEY) == [])

print("\n2) в клиенте появился dnd.config -> ловится")
make("DND-client", CLIENT_PRESENT + "x" * 50 + "dnd.config")
p = B.audit(client, KEY)
check("одна проблема", len(p) == 1, p)
check("сказано что именно найдено", "dnd.config" in p[0], p)

print("\n3) --add-data secrets.json -> ловится по имени в оглавлении")
make("DND-client", CLIENT_PRESENT + "secrets.json")
p = B.audit(client, KEY)
check("secrets.json найден", any("secrets.json" in x for x in p), p)

print("\n4) ключ запечён в бинарник -> ловится")
make("DND-client", CLIENT_PRESENT + KEY)
p = B.audit(client, KEY)
check("сказано про КЛЮЧ", any("КЛЮЧ" in x for x in p), p)

print("\n5) позитивный контроль: поиск ослеп -> проверка падает, а не молчит")
make("DND-client", "тут нет ни одного имени модуля")
p = B.audit(client, KEY)
check("проверка сообщила что ослепла", any("ослепла" in x for x in p), p)

print("\n6) сразу несколько проблем -> сообщаются все")
make("DND-client", "dnd.server" + "secrets.json" + KEY)
p = B.audit(client, KEY)
# Ослепших маркеров столько же, сколько позитивных: каждый ненайденный — своя строка.
expected = len(client["present"]) + 3
check("все проблемы разом: ослепшие маркеры + dnd.server + secrets.json + ключ",
      len(p) == expected, (len(p), expected, p))

print("\n7) exe не собран -> внятное сообщение, не исключение")
os.remove(TMP / "DND-client.exe")
p = B.audit(client, KEY)
check("сообщение про несобранный exe", len(p) == 1 and "не собран" in p[0], p)

print("\n8) серверу dnd.* разрешён, secrets.json нет")
make("DND-server", SERVER_PRESENT + "dnd.config" + "dnd.server")
check("сервер чист", B.audit(server, KEY) == [])
make("DND-server", SERVER_PRESENT + "secrets.json")
check("secrets.json и в сервере запрещён", B.audit(server, KEY) != [])

print("\n9) audit_all падает с SystemExit, а не просто печатает")
make("DND-client", CLIENT_PRESENT + KEY)
make("DND-server", SERVER_PRESENT)
B.read_key = lambda: KEY
try:
    B.audit_all()
    check("SystemExit брошен", False, "не брошен")
except SystemExit as e:
    check("SystemExit брошен", True, e)

print("\n10) ключ с кириллицей находится — поиск идёт в байтах, а не в latin-1")
cyrillic = "ключ-достаточной-длины-для-поиска"
make("DND-client", CLIENT_PRESENT + cyrillic)
p = B.audit(client, cyrillic)
check("неASCII-ключ найден", any("КЛЮЧ" in x for x in p), p)

print("\n11) короткий ключ не ищется, чтобы не падать на случайном совпадении")
make("DND-client", CLIENT_PRESENT + "test")
check("ключ 'test' проигнорирован", B.audit(client, "test") == [])

print("\n12) без ключа проверка имён всё равно работает")
make("DND-client", CLIENT_PRESENT + "dnd.config")
p = B.audit(client, "")
check("dnd.config ловится и без ключа", any("dnd.config" in x for x in p), p)

print("\n13) ключ ищется там же, где его берёт игра, и рядом с exe")
# Регресс: read_key смотрел только в корень проекта. В собранной установке ключ законно
# лежит в dist рядом с сервером, и главная проверка «нет ли ключа в клиенте» молча
# пропускалась при живом ключе.
saved_root, saved_dist, saved_reader = B.ROOT, B.DIST, B.read_key
B.read_key = REAL_READ_KEY
try:
    empty = Path(tempfile.mkdtemp(prefix="dnd_key_root_"))
    B.ROOT, B.DIST = empty, TMP
    os.environ.pop("GOOGLE_API_KEY", None)
    os.environ.pop("DND_SECRETS", None)
    check("без файлов ключа нет", B.read_key() == "", B.read_key())

    (TMP / "secrets.json").write_text('{"google_api_key": "' + KEY + '"}', encoding="utf-8")
    check("ключ рядом с exe найден", B.read_key() == KEY, B.read_key())

    (empty / "secrets.json").write_text('{"google_api_key": "ROOT_KEY_0123456789abc"}',
                                        encoding="utf-8")
    check("корень проекта приоритетнее dist", B.read_key() == "ROOT_KEY_0123456789abc",
          B.read_key())

    other = empty / "вне-проекта.json"
    other.write_text('{"google_api_key": "DND_SECRETS_KEY_0123456789"}', encoding="utf-8")
    os.environ["DND_SECRETS"] = str(other)
    check("DND_SECRETS приоритетнее dist", B.read_key() == "DND_SECRETS_KEY_0123456789",
          B.read_key())
    os.environ.pop("DND_SECRETS", None)

    os.environ["GOOGLE_API_KEY"] = "ENV_KEY_0123456789abcdef"
    check("переменная окружения приоритетнее всего",
          B.read_key() == "ENV_KEY_0123456789abcdef", B.read_key())
    os.environ.pop("GOOGLE_API_KEY", None)

    (TMP / "secrets.json").write_text("{битый json", encoding="utf-8")
    os.remove(empty / "secrets.json")
    check("битый файл ключа не роняет проверку", B.read_key() == "", B.read_key())
    os.remove(TMP / "secrets.json")
finally:
    B.ROOT, B.DIST, B.read_key = saved_root, saved_dist, saved_reader

print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("защита сборки работает")
