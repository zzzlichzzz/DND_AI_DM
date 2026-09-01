import json
import os
import sys
import tempfile

sys.path.insert(0, r"D:\vajno\Godot\DND")

TMP = tempfile.mkdtemp(prefix="dnd_stage0_")
SET = os.path.join(TMP, "client.json")
os.environ["DND_CLIENT_SETTINGS"] = SET

from ui import client as C  # noqa: E402

ok = []
bad = []


def check(name, cond, extra=""):
    (ok if cond else bad).append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


def write_raw(text):
    with open(SET, "w", encoding="utf-8") as h:
        h.write(text)


print("\n1) файла нет -> значения по умолчанию")
if os.path.exists(SET):
    os.remove(SET)
s = C.load_settings()
check("host = 127.0.0.1", s["host"] == "127.0.0.1", s)
check("port = 8765", s["port"] == "8765")
check("name пустой", s["name"] == "")

print("\n2) нормальный файл -> значения читаются")
write_raw(json.dumps({"name": "Аня", "host": "26.11.22.33", "port": "9000"}, ensure_ascii=False))
s = C.load_settings()
check("name = Аня", s["name"] == "Аня", s)
check("host = 26.11.22.33", s["host"] == "26.11.22.33")
check("port = 9000", s["port"] == "9000")

print("\n3) битый JSON -> дефолты, без исключения")
write_raw('{"name": "Аня", "host": ')
s = C.load_settings()
check("не упало и дало дефолты", s == {"name": "", "host": "127.0.0.1", "port": "8765"}, s)

print("\n4) JSON не объект (список) -> дефолты")
write_raw("[1, 2, 3]")
s = C.load_settings()
check("список отброшен", s["host"] == "127.0.0.1", s)

print("\n5) мусорные значения -> санитизация")
write_raw(json.dumps({"name": "Я" * 500, "host": "  x  ", "port": "abc"}, ensure_ascii=False))
s = C.load_settings()
check("name обрезан до 32", len(s["name"]) == 32, len(s["name"]))
check("host обрезан по краям", s["host"] == "x", repr(s["host"]))
check("нецифровой порт -> 8765", s["port"] == "8765", s["port"])

write_raw(json.dumps({"name": None, "host": ["a"], "port": {"b": 1}}))
s = C.load_settings()
check("null/list/dict -> дефолты", s == {"name": "", "host": "127.0.0.1", "port": "8765"}, s)

write_raw(json.dumps({"name": True, "port": 9100}))
s = C.load_settings()
check("bool не превращается в 'True'", s["name"] == "", repr(s["name"]))
check("числовой порт принимается", s["port"] == "9100", s["port"])

print("\n6) save -> load, круговорот")
C.save_settings({"name": "Борис", "host": "10.0.0.5", "port": "8765"})
s = C.load_settings()
check("сохранённое читается", s == {"name": "Борис", "host": "10.0.0.5", "port": "8765"}, s)
check("файл в UTF-8 без escape", "Борис" in open(SET, encoding="utf-8").read())

print("\n7) недоступный путь -> save молчит")
# Папку под настройки клиент теперь создаёт сам (этап 28: файл лежит в save/, а у
# игрока её может не быть вовсе). Поэтому «недоступный» — это путь, который создать
# НЕЛЬЗЯ: родителем стоит файл, а не каталог.
blocker = os.path.join(TMP, "это-файл")
with open(blocker, "w", encoding="utf-8") as h:
    h.write("не каталог")
os.environ["DND_CLIENT_SETTINGS"] = os.path.join(blocker, "client.json")
try:
    C.save_settings({"name": "X"})
    check("save не бросил исключение", True)
except Exception as e:
    check("save не бросил исключение", False, e)
s = C.load_settings()
check("load с недоступного пути -> дефолты", s["host"] == "127.0.0.1", s)
os.environ["DND_CLIENT_SETTINGS"] = SET

print("\n7b) папку под настройки клиент создаёт сам")
fresh = os.path.join(TMP, "свежая-установка", "save", "client.json")
os.environ["DND_CLIENT_SETTINGS"] = fresh
C.save_settings({"name": "Аня", "host": "10.0.0.9", "port": "8765"})
check("файл создан вместе с папкой", os.path.exists(fresh), fresh)
check("и читается", C.load_settings()["host"] == "10.0.0.9")
os.environ["DND_CLIENT_SETTINGS"] = SET

print("\n8) путь без env: dev, frozen и папка save")
del os.environ["DND_CLIENT_SETTINGS"]
dev = C.settings_path()
check("dev: в папке save корня проекта, не в ui/ и не в корне",
      dev == os.path.join(r"D:\vajno\Godot\DND", "save", "client.json"), dev)
check("прежнее место названо отдельно",
      C.legacy_settings_path() == os.path.join(r"D:\vajno\Godot\DND", "client.json"),
      C.legacy_settings_path())
sys.frozen = True
real_exe = sys.executable
sys.executable = r"C:\Games\DND\DND-client.exe"
frozen = C.settings_path()
check("frozen: save рядом с exe",
      frozen == os.path.join(r"C:\Games\DND", "save", "client.json"), frozen)
sys.executable = real_exe
del sys.frozen
os.environ["DND_SAVE_DIR"] = os.path.join(TMP, "своя-папка")
check("DND_SAVE_DIR переносит папку целиком",
      C.settings_path() == os.path.join(TMP, "своя-папка", "client.json"), C.settings_path())
del os.environ["DND_SAVE_DIR"]
os.environ["DND_CLIENT_SETTINGS"] = SET
check("DND_CLIENT_SETTINGS старше DND_SAVE_DIR", C.settings_path() == SET, C.settings_path())

print("\n8b) старый client.json рядом с exe ещё читается, а пишется уже в save/")
legacy_root = tempfile.mkdtemp(prefix="dnd_stage0_legacy_")
del os.environ["DND_CLIENT_SETTINGS"]
os.environ["DND_SAVE_DIR"] = os.path.join(legacy_root, "save")
with open(os.path.join(legacy_root, "client.json"), "w", encoding="utf-8") as h:
    json.dump({"name": "Старый", "host": "10.1.1.1", "port": "9001"}, h, ensure_ascii=False)
saved_legacy = C.legacy_settings_path
C.legacy_settings_path = lambda: os.path.join(legacy_root, "client.json")
s = C.load_settings()
check("прежние настройки прочитаны", s["name"] == "Старый" and s["host"] == "10.1.1.1", s)
C.save_settings({"name": "Новый", "host": "10.1.1.2", "port": "9002"})
check("запись ушла в save/", os.path.exists(os.path.join(legacy_root, "save", "client.json")))
s = C.load_settings()
check("новый файл старше прежнего", s["name"] == "Новый", s)
check("прежний файл не тронут",
      "Старый" in open(os.path.join(legacy_root, "client.json"), encoding="utf-8").read())
C.legacy_settings_path = saved_legacy
del os.environ["DND_SAVE_DIR"]
os.environ["DND_CLIENT_SETTINGS"] = SET

print("\n9) GUI: поля предзаполнены запомненным")
C.save_settings({"name": "Аня", "host": "26.11.22.33", "port": "9000"})
import tkinter as tk  # noqa: E402

root = tk.Tk()
app = C.DndClient(root)
root.update()
check("поле Имя = Аня", app.name_entry.get() == "Аня", repr(app.name_entry.get()))
check("поле Сервер = 26.11.22.33", app.host.get() == "26.11.22.33", repr(app.host.get()))
check("поле Порт = 9000", app.port.get() == "9000", repr(app.port.get()))
check("поле Имя шире 8 символов", int(app.name_entry.cget("width")) >= 20, app.name_entry.cget("width"))

print("\n10) remember() пишет то, что в полях, с обрезкой ника")
app.name_entry.delete(0, "end")
app.name_entry.insert(0, "Б" * 40)
app.host.delete(0, "end")
app.host.insert(0, "192.168.1.7")
app.name = app.name_entry.get().strip()[:C.NAME_LIMIT] or "Игрок"
app.remember()
s = C.load_settings()
check("ник обрезан до 32 при записи", len(s["name"]) == 32, len(s["name"]))
check("host записан", s["host"] == "192.168.1.7", s)
root.destroy()

print("\n11) пустые поля при remember -> дефолты, не пустая строка")
root = tk.Tk()
app = C.DndClient(root)
app.host.delete(0, "end")
app.port.delete(0, "end")
app.name = "Игрок"
app.remember()
s = C.load_settings()
check("пустой host -> 127.0.0.1", s["host"] == "127.0.0.1", s)
check("пустой port -> 8765", s["port"] == "8765", s)
root.destroy()

print(f"\n=== пройдено {len(ok)}, провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
