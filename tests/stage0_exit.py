import os
import socket
import subprocess
import sys
import tempfile
import time

ROOT = r"D:\vajno\Godot\DND"
TMP = tempfile.mkdtemp(prefix="dnd_stage0_exit_")


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


port = free_port()
env = dict(os.environ)
env.update({"DND_PORT": str(port), "DND_SAVE": os.path.join(TMP, "save.json"),
            "DND_SECRETS": os.path.join(TMP, "no-key.json"), "PYTHONIOENCODING": "utf-8"})
server = subprocess.Popen([sys.executable, "server.py"], cwd=ROOT, env=env,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(2.5)

# Один root, подключение, затем закрытие окна как это делает пользователь.
script = f'''
import os, sys, time
os.environ["DND_CLIENT_SETTINGS"] = r"{os.path.join(TMP, 'client.json')}"
sys.path.insert(0, r"{ROOT}")
import tkinter as tk
from ui import client as C
root = tk.Tk()
app = C.DndClient(root)
app.port.delete(0, "end"); app.port.insert(0, "{port}")
app.name_entry.delete(0, "end"); app.name_entry.insert(0, "Аня")
app.connect()
root.after(2500, root.destroy)          # пользователь закрыл окно
root.mainloop()
print("окно закрыто, выходим")
'''
path = os.path.join(TMP, "run.py")
open(path, "w", encoding="utf-8").write(script)
env2 = dict(os.environ)
env2["PYTHONIOENCODING"] = "utf-8"
res = subprocess.run([sys.executable, path], capture_output=True, text=True,
                     encoding="utf-8", errors="replace", env=env2, timeout=40)

print("exit code:", res.returncode)
print("stdout:", res.stdout.strip() or "(пусто)")
print("stderr:", res.stderr.strip() or "(пусто)")
server.terminate()
try:
    server.wait(timeout=5)
except subprocess.TimeoutExpired:
    server.kill()

clean = res.returncode == 0 and "Tcl_AsyncDelete" not in res.stderr and "invalid command name" not in res.stderr
print("\nчистое закрытие окна:", "ДА" if clean else "НЕТ")
