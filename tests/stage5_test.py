import json
import os
import socket
import subprocess
import sys
import tempfile
import time

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="dnd_stage5_")
bad = []


def check(name, cond, extra=""):
    if not cond:
        bad.append(name)
    print(("  OK   " if cond else "  FAIL ") + name + ("  " + str(extra) if extra else ""))


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


print("\n=== A. рендер журнала и тегов без сети")
os.environ["DND_CLIENT_SETTINGS"] = os.path.join(TMP, "client.json")
import tkinter as tk  # noqa: E402
from ui import client as C  # noqa: E402

root = tk.Tk()
app = C.DndClient(root)
root.update()

check("панель журнала пуста при старте",
      "пока ничего не записано" in app.knowledge.get("1.0", "end"),
      app.knowledge.get("1.0", "end").strip())

app.render_knowledge([{"text": "мост обрушен", "secret": False, "round": 2},
                      {"text": "амулет проклят", "secret": True, "round": 5}])
root.update()
body = app.knowledge.get("1.0", "end")
check("обе записи показаны", "мост обрушен" in body and "амулет проклят" in body, body)
check("заглушка исчезла", "пока ничего" not in body)
check("номер раунда стоит перед текстом", "[2] мост обрушен" in body, body)


def tags_of(widget, needle):
    """Какими тегами размечен фрагмент с этим текстом."""
    start = widget.search(needle, "1.0", "end")
    return set(widget.tag_names(start)) if start else set()


check("тайная запись помечена тегом secret", "secret" in tags_of(app.knowledge, "амулет"),
      tags_of(app.knowledge, "амулет"))
check("общая запись помечена тегом common", "common" in tags_of(app.knowledge, "мост"),
      tags_of(app.knowledge, "мост"))
check("тайное и общее различаются цветом",
      app.knowledge.tag_cget("secret", "foreground") != app.knowledge.tag_cget("common", "foreground"))

app.render_knowledge([])
root.update()
check("пустой список возвращает заглушку", "пока ничего" in app.knowledge.get("1.0", "end"))
for junk in [None, "строка", 42, [None, 5, {}, {"text": ""}, {"secret": True}],
             [{"text": "без раунда"}, {"text": "битый раунд", "round": "х"}]]:
    app.render_knowledge(junk)
    root.update()
    body = app.knowledge.get("1.0", "end")
    # Мусор без текста даёт заглушку, а запись без номера раунда печатается без номера:
    # терять её из-за отсутствия времени нельзя.
    ok = "пока ничего" in body or ("без раунда" in body and "[" not in body)
    check(f"мусор {junk!r:22.22} не роняет панель", ok, body.strip()[:80])

print("\n=== B. личный блок: теги и дублирование в журнал")
app.set_story("Общая сцена.", "Ты заметила следы.")
root.update()
check("общий текст в сцене", "Общая сцена." in app.story.get("1.0", "end"))
check("личный текст в сцене", "Ты заметила следы." in app.story.get("1.0", "end"))
check("заголовок личного блока", C.PRIVATE_HEADER in app.story.get("1.0", "end"))
check("личный текст размечен тегом private", "private" in tags_of(app.story, "заметила"),
      tags_of(app.story, "заметила"))
check("заголовок размечен своим тегом",
      "private_header" in tags_of(app.story, C.PRIVATE_HEADER),
      tags_of(app.story, C.PRIVATE_HEADER))
check("общий текст без тега private", "private" not in tags_of(app.story, "Общая"),
      tags_of(app.story, "Общая"))
check("личный курсивом", "italic" in str(app.story.tag_cget("private", "font")),
      app.story.tag_cget("private", "font"))

log = app.log.get("1.0", "end")
check("личный текст продублирован в журнал", "Ты заметила следы." in log, log)

app.set_story("Общая сцена.", "Ты заметила следы.")
root.update()
check("повтор того же текста не двоит журнал",
      app.log.get("1.0", "end").count("Ты заметила следы.") == 1,
      app.log.get("1.0", "end").count("Ты заметила следы."))

app.set_story("Новая сцена.", "")
root.update()
check("сцена без личного блока не оставляет заголовок",
      C.PRIVATE_HEADER not in app.story.get("1.0", "end"), app.story.get("1.0", "end"))
check("старый личный текст остался в журнале", "Ты заметила следы." in app.log.get("1.0", "end"))

app.set_story("Третья сцена.", "Второй секрет.")
root.update()
check("новый личный текст тоже попал в журнал", "Второй секрет." in app.log.get("1.0", "end"))
check("оба секрета в журнале",
      all(s in app.log.get("1.0", "end") for s in ("Ты заметила следы.", "Второй секрет.")))
check("сцена показывает только свежий секрет",
      "Ты заметила следы." not in app.story.get("1.0", "end"))
root.destroy()

print("\n=== C. живьём: тайное золотом, чужого нет")
PORT = free_port()
SAVE = os.path.join(TMP, "save.json")
state = {"round": 1, "story": "Зал залит зелёным светом.", "players": {},
         "history": [], "digest": "", "premise": "",
         "private": {"Аня": "СЕКРЕТ-АНИ следы у порога"},
         "knowledge": [{"text": "ОБЩЕЕ мост обрушен", "knows": [], "round": 1},
                       {"text": "ТАЙНА-АНИ амулет проклят", "knows": ["Аня"], "round": 2},
                       {"text": "ТАЙНА-БОРИСА шёпот в стене", "knows": ["Борис"], "round": 3}]}
json.dump(state, open(SAVE, "w", encoding="utf-8"), ensure_ascii=False, indent=2)

env = dict(os.environ)
env.update({"DND_PORT": str(PORT), "DND_SAVE": SAVE,
            "DND_SECRETS": os.path.join(TMP, "no-key.json"), "PYTHONIOENCODING": "utf-8"})
server = subprocess.Popen([sys.executable, "server.py"], cwd=ROOT, env=env,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(2.5)

gui = f'''
import os, sys, time, json
os.environ["DND_CLIENT_SETTINGS"] = r"{os.path.join(TMP, 'cg.json')}"
sys.path.insert(0, r"{ROOT}")
import tkinter as tk
from ui import client as C
root = tk.Tk()
app = C.DndClient(root)
app.port.delete(0, "end"); app.port.insert(0, "{PORT}")
app.name_entry.delete(0, "end"); app.name_entry.insert(0, "Аня")
app.connect()
end = time.time() + 3
while time.time() < end:
    root.update(); time.sleep(0.05)
know = app.knowledge.get("1.0", "end")
print("KNOW>>>" + know.strip().replace(chr(10), " | ") + "<<<")
def tag(widget, needle):
    pos = widget.search(needle, "1.0", "end")
    return sorted(widget.tag_names(pos)) if pos else []
print("TAG_SECRET:", tag(app.knowledge, "ТАЙНА-АНИ"))
print("TAG_COMMON:", tag(app.knowledge, "ОБЩЕЕ"))
print("STORY>>>" + app.story.get("1.0", "end").strip().replace(chr(10), " | ") + "<<<")
print("TAG_PRIVATE:", tag(app.story, "СЕКРЕТ-АНИ"))
print("LOG>>>" + app.log.get("1.0", "end").strip().replace(chr(10), " | ") + "<<<")
print("RAW_STATE_HAS_BORIS:", "ТАЙНА-БОРИСА" in json.dumps(app.state, ensure_ascii=False))
root.destroy()
print("EXIT OK")
'''
path = os.path.join(TMP, "gui.py")
open(path, "w", encoding="utf-8").write(gui)
env2 = dict(os.environ)
env2["PYTHONIOENCODING"] = "utf-8"
res = subprocess.run([sys.executable, path], capture_output=True, text=True,
                     encoding="utf-8", errors="replace", env=env2, timeout=90)
print("  " + res.stdout.strip().replace("\n", "\n  "))
if res.stderr.strip():
    print("   stderr:", res.stderr.strip()[:500])
out = res.stdout

check("общая запись в панели", "ОБЩЕЕ мост обрушен" in out)
check("своя личная запись в панели", "ТАЙНА-АНИ амулет проклят" in out)
check("чужой личной записи в панели нет", "ТАЙНА-БОРИСА" not in out.split("RAW_STATE")[0])
check("ГЛАВНОЕ: чужой записи нет и в состоянии клиента", "RAW_STATE_HAS_BORIS: False" in out)
check("личная запись помечена secret", "TAG_SECRET: ['secret'" in out, )
check("общая помечена common", "TAG_COMMON: ['common'" in out)
check("личный блок сцены размечен private", "TAG_PRIVATE: ['private'" in out)
check("личный текст сцены продублирован в журнал", "СЕКРЕТ-АНИ следы у порога" in
      out.split("LOG>>>")[1].split("<<<")[0], out.split("LOG>>>")[1].split("<<<")[0])
check("окно закрылось чисто", "EXIT OK" in out and res.returncode == 0, res.returncode)

print("\n=== D. /knowledge помечает личные записи")
import socket as sk  # noqa: E402
conn = sk.create_connection(("127.0.0.1", PORT), timeout=5)
reader = conn.makefile("r", encoding="utf-8")
reader.readline()
conn.sendall((json.dumps({"name": "Аня"}, ensure_ascii=False) + "\n").encode())
conn.sendall((json.dumps({"command": "/knowledge"}, ensure_ascii=False) + "\n").encode())
report = None
end = time.time() + 4
conn.settimeout(1.0)
lines = []
while time.time() < end:
    try:
        line = reader.readline()
    except (OSError, sk.timeout):
        break
    if not line:
        break
    lines.append(line)
    got = json.loads(line)
    if got.get("type") == "system" and "журнал" in got.get("message", "").casefold():
        report = got["message"]
        break
conn.close()
print("  " + (report or "нет ответа").replace("\n", "\n  "))
check("личная запись подписана", report and "знаешь только ты" in report, report)
check("общая запись без подписи",
      report and "ОБЩЕЕ мост обрушен" in report
      and "ОБЩЕЕ мост обрушен — знаешь" not in report, report)
check("номер раунда в отчёте", report and "[раунд 1]" in report, report)
check("чужой записи в отчёте нет", report and "ТАЙНА-БОРИСА" not in report)

server.terminate()
try:
    server.wait(timeout=5)
except subprocess.TimeoutExpired:
    server.kill()

print(f"\n=== провалено {len(bad)}")
if bad:
    for name in bad:
        print("   провал:", name)
    sys.exit(1)
print("этап 5 в порядке")
