"""Этап 28, шаг 1: всё своё игра держит в папке save рядом с собой.

Заявка пользователя дословно: «давай лучше чтобы подобная информация хранилась в папке,
создадим папку "save" и там будет храниться вся информация о сохранении игроков, никаких
папок в системе или appdata про сохранения». Плюс его же выбор способа переноса —
«переносить автоматически при первом запуске», старое оставлять копией.

Что проверяется:
  A. пути по умолчанию: сейв, настройки клиента и журнал лежат в save/;
  B. перенос сейва из прежнего места копией, и все три случая, когда он не нужен;
  C. запись сейва создаёт папку сама (в свежей установке её нет);
  D. переменные окружения: DND_SAVE_DIR переносит папку целиком, точечные переменные
     старше неё;
  E. журнал больше не ходит в %LOCALAPPDATA%;
  F. структурные инварианты: единственный путь к сейву, клиент по-прежнему не знает
     про dnd, папка не попадёт в репозиторий.

Ни одного сетевого запроса и ни одного окна Tk: тут только пути и файлы.
"""
import ast
import importlib
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="dnd_stage28_")
# Набор сам расставляет пути в каждой проверке, поэтому окружение прогона убираем:
# иначе run_all.py со своим DND_SAVE подменил бы ровно то, что мы измеряем.
for name in ("DND_SAVE", "DND_SAVE_DIR", "DND_CLIENT_SETTINGS", "DND_LOG_DIR"):
    os.environ.pop(name, None)
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")

import diag  # noqa: E402
from dnd import config as C, state as S  # noqa: E402
from ui import client as UI  # noqa: E402

bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


def fresh(label):
    """Пустая папка-«установка игры»."""
    return Path(tempfile.mkdtemp(prefix=f"dnd_st28_{label}_"))


def with_root(root):
    """Ставит config так, будто игра установлена в root. Возвращает путь нового сейва."""
    C.ROOT = Path(root)
    C.SAVE_DIR = C.ROOT / "save"
    C.DEFAULT_STATE_FILE = C.SAVE_DIR / C.STATE_NAME
    C.STATE_FILE = C.DEFAULT_STATE_FILE
    C.LEGACY_STATE_FILE = C.ROOT / C.STATE_NAME
    return C.STATE_FILE


SAVED = (C.ROOT, C.SAVE_DIR, C.DEFAULT_STATE_FILE, C.STATE_FILE, C.LEGACY_STATE_FILE)


def save_of(round_number, mark="метка"):
    return json.dumps({"round": round_number, "story": mark, "players": {}, "history": []},
                      ensure_ascii=False)


print("=== A. пути по умолчанию ведут в save/ рядом с игрой")
# Модуль перечитываем без переменных окружения: важно, что папка получается сама,
# а не потому что её задали снаружи. Ключ тоже отпускаем — он проверяется здесь же.
os.environ.pop("DND_SECRETS", None)
importlib.reload(C)
check("папка называется save и лежит в корне игры",
      C.SAVE_DIR == C.ROOT / "save", C.SAVE_DIR)
check("сейв внутри неё", C.STATE_FILE == C.ROOT / "save" / "save.json", C.STATE_FILE)
check("ключ остался в корне, его никто не переносит",
      C.SECRETS_FILE == C.ROOT / "secrets.json", C.SECRETS_FILE)
check("прежнее место сейва названо отдельно",
      C.LEGACY_STATE_FILE == C.ROOT / "save.json", C.LEGACY_STATE_FILE)
check("настройки клиента в той же папке",
      UI.settings_path() == os.path.join(str(C.ROOT), "save", "client.json"),
      UI.settings_path())
check("журнал в той же папке",
      diag._default_dir() == os.path.join(str(C.ROOT), "save", "logs"),
      diag._default_dir())
# Клиент и сервер обязаны звать папку одинаково, иначе игрок увидит две.
check("имя папки у клиента совпадает с серверным",
      UI.SAVE_DIR_NAME == C.SAVE_DIR.name, (UI.SAVE_DIR_NAME, C.SAVE_DIR.name))
os.environ["DND_SECRETS"] = os.path.join(TMP, "no-key.json")


print("\n=== B. перенос сейва из прежнего места")
home = fresh("migrate")
target = with_root(home)
C.LEGACY_STATE_FILE.write_text(save_of(7, "старая партия"), encoding="utf-8")
moved = C.migrate_state_file()
check("перенос состоялся и назвал источник", moved == C.LEGACY_STATE_FILE, moved)
check("файл появился в save/", target.exists(), target)
check("содержимое то же", "старая партия" in target.read_text(encoding="utf-8"))
check("прежний файл ОСТАЛСЯ копией", C.LEGACY_STATE_FILE.exists())

# Второй запуск ничего не делает: иначе свежая партия затиралась бы старой.
target.write_text(save_of(20, "новая партия"), encoding="utf-8")
check("повторный перенос не выполняется", C.migrate_state_file() is None)
check("свежая партия не затёрта старой",
      "новая партия" in target.read_text(encoding="utf-8"),
      target.read_text(encoding="utf-8")[:60])

# Нет старого файла — переносить нечего, и это не ошибка.
home = fresh("clean")
target = with_root(home)
check("без прежнего файла перенос молчит", C.migrate_state_file() is None)
check("и пустого сейва не создаёт", not target.exists())

# Путь задан руками: хозяин знает, где его сейв.
home = fresh("explicit")
with_root(home)
C.LEGACY_STATE_FILE.write_text(save_of(3), encoding="utf-8")
C.STATE_FILE = Path(home) / "куда-скажу.json"
check("при заданном вручную пути перенос не трогает ничего",
      C.migrate_state_file() is None)
check("и файл по заданному пути не создан", not C.STATE_FILE.exists())

# Перенос идёт через load_state — единственную точку входа сейва в игру.
home = fresh("load")
target = with_root(home)
C.LEGACY_STATE_FILE.write_text(save_of(11, "партия через load_state"), encoding="utf-8")
state = S.load_state()
check("load_state перенёс и прочитал перенесённое", state["round"] == 11, state["round"])
check("после load_state файл лежит в save/", target.exists(), target)


print("\n=== C. запись сейва создаёт папку сама")
home = fresh("write")
target = with_root(home)
check("папки save ещё нет", not target.parent.exists())
S.save_state(S.default_state())
check("сейв записан", target.exists(), target)
check("временный файл не остался", not target.with_suffix(".tmp").exists())
check("записанное читается", S.load_state()["round"] == 1)
# Битый сейв откладывается рядом, в той же папке, а не в корне игры.
target.write_text("{ сломано", encoding="utf-8")
S.load_state()
check("битый сейв отложен внутри save/", (target.parent / "save.broken.json").exists())
check("и в корень игры ничего не легло",
      not (Path(home) / "save.broken.json").exists())


print("\n=== D. переменные окружения")
home = fresh("env")
custom = Path(home) / "другая-папка"
os.environ["DND_SAVE_DIR"] = str(custom)
importlib.reload(C)
check("DND_SAVE_DIR переносит папку целиком", C.SAVE_DIR == custom, C.SAVE_DIR)
check("и сейв вместе с ней", C.STATE_FILE == custom / "save.json", C.STATE_FILE)
check("настройки клиента тоже",
      UI.settings_path() == os.path.join(str(custom), "client.json"), UI.settings_path())
check("журнал тоже", diag._default_dir() == os.path.join(str(custom), "logs"),
      diag._default_dir())
# Точечные переменные старше папочной: ими пользуются все тестовые наборы.
os.environ["DND_SAVE"] = str(Path(home) / "точечный.json")
importlib.reload(C)
check("DND_SAVE старше DND_SAVE_DIR",
      C.STATE_FILE == Path(home) / "точечный.json", C.STATE_FILE)
os.environ["DND_CLIENT_SETTINGS"] = str(Path(home) / "точечный-клиент.json")
check("DND_CLIENT_SETTINGS старше DND_SAVE_DIR",
      UI.settings_path() == str(Path(home) / "точечный-клиент.json"), UI.settings_path())
os.environ["DND_LOG_DIR"] = str(Path(home) / "точечные-логи")
check("DND_LOG_DIR старше DND_SAVE_DIR",
      diag._default_dir() == str(Path(home) / "точечные-логи"), diag._default_dir())
for name in ("DND_SAVE", "DND_SAVE_DIR", "DND_CLIENT_SETTINGS", "DND_LOG_DIR"):
    os.environ.pop(name, None)
importlib.reload(C)


print("\n=== E. в системные папки игра больше не пишет")
# Прямая проверка на прежнее поведение: раньше журнал уходил в %LOCALAPPDATA%\DND\logs,
# и «я удалил сохранение» не означало «от партии ничего не осталось».
os.environ["LOCALAPPDATA"] = str(Path(TMP) / "поддельный-appdata")
folder = diag._default_dir()
check("LOCALAPPDATA больше не влияет на путь журнала",
      "поддельный-appdata" not in folder, folder)
check("журнал всё равно внутри save", folder.endswith(os.path.join("save", "logs")), folder)
# Настоящая запись: файл появляется там, где обещано, и приложение не падает.
log_home = fresh("log")
os.environ["DND_LOG_DIR"] = str(Path(log_home) / "save" / "logs")
path = diag.setup("stage28")
check("журнал открылся", bool(path), path)
diag.info("проверочная строка")
check("строка легла в файл",
      path and "проверочная строка" in Path(path).read_text(encoding="utf-8"))
check("и файл внутри save/", path and os.path.join("save", "logs") in path, path)
os.environ.pop("DND_LOG_DIR", None)
diag._state["path"] = None


print("\n=== F. структурные инварианты")
with open(os.path.join(ROOT, "dnd", "state.py"), encoding="utf-8") as handle:
    state_source = handle.read()
with open(os.path.join(ROOT, "dnd", "config.py"), encoding="utf-8") as handle:
    config_source = handle.read()
with open(os.path.join(ROOT, "ui", "client.py"), encoding="utf-8") as handle:
    client_source = handle.read()
with open(os.path.join(ROOT, "diag.py"), encoding="utf-8") as handle:
    diag_source = handle.read()

# Путь к сейву собирается в одном месте — в config. Иначе следующий переезд папки
# пришлось бы искать по всему проекту, и одно место осталось бы прежним.
check("имя файла сейва — одна строка в config",
      config_source.count('STATE_NAME = "save.json"') == 1
      and config_source.count('"save.json"') == 1
      and '"save.json"' not in state_source,
      config_source.count('"save.json"'))
check("создание папки — одна функция",
      "def ensure_save_dir" in config_source
      and state_source.count("ensure_save_dir(") == 1,
      state_source.count("ensure_save_dir("))
check("перенос — одна функция и один вызов",
      "def migrate_state_file" in config_source
      and state_source.count("migrate_state_file()") == 1,
      state_source.count("migrate_state_file()"))
# Инвариант 2: клиенту про dnd знать нельзя, поэтому имя папки у него своей строкой.
client_tree = ast.parse(client_source, filename="client.py")
check("клиент не импортирует dnd",
      not any(str(getattr(node, "module", "") or "").startswith("dnd")
              or any(alias.name.startswith("dnd") for alias in getattr(node, "names", []))
              for node in ast.walk(client_tree)
              if isinstance(node, (ast.Import, ast.ImportFrom))))
check("журнал тоже не импортирует dnd",
      "import dnd" not in diag_source and "from dnd" not in diag_source)
# Папка не должна попасть в репозиторий: в ней живёт чужая партия и ник игрока.
with open(os.path.join(ROOT, ".gitignore"), encoding="utf-8") as handle:
    ignore = handle.read().splitlines()
check("save/ в .gitignore", "save/" in [line.strip() for line in ignore], ignore)
# Прежние строки оставлены: у уже собранных установок файлы лежат рядом с exe.
for line in ("save.json", "client.json"):
    check(f"старая строка «{line}» оставлена для прежних установок",
          line in [item.strip() for item in ignore])

C.ROOT, C.SAVE_DIR, C.DEFAULT_STATE_FILE, C.STATE_FILE, C.LEGACY_STATE_FILE = SAVED
shutil.rmtree(TMP, ignore_errors=True)

print()
if bad:
    print(f"ПРОВАЛЫ ({len(bad)}):")
    for name in bad:
        print("  - " + name)
    sys.exit(1)
print("этап 28 шаг 1: все проверки прошли")
