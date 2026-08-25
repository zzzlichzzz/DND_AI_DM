"""Точная проверка фриза GUI: connect() вызывается в главном потоке Tk, как из кнопки."""
import os
import socket
import sys
import threading
import time

sys.path.insert(0, r"D:\vajno\Godot\DND")
import tkinter as tk
import ui.client as uic

srv = socket.socket()
srv.bind(("127.0.0.1", 0))
srv.listen(1)
port = srv.getsockname()[1]
held = []
threading.Thread(target=lambda: held.append(srv.accept()), daemon=True).start()

root = tk.Tk()
root.withdraw()
c = uic.DndClient(root)
c.host.delete(0, "end"); c.host.insert(0, "127.0.0.1")
c.port.delete(0, "end"); c.port.insert(0, str(port))
uic.messagebox.showerror = lambda t, m: print("   диалог ошибки:", t, m)

state = {"v": "not_started"}
returned = threading.Event()


def watchdog():
    if not returned.wait(7):
        print(f"   стадия: {state['v']}")
        print("ВЫВОД: ЗАВИСАНИЕ. connect() не вернул управление 7с -> нажатие кнопки 'Подключиться' замораживает окно навсегда")
        sys.stdout.flush()
        os._exit(3)


threading.Thread(target=watchdog, daemon=True).start()


def patched_read(self):
    state["v"] = "заблокирован в read_message() -> reader.readline()"
    line = self.reader.readline()
    state["v"] = "readline вернул данные"
    return uic.json.loads(line)


uic.DndClient.read_message = patched_read

print("нажимаем 'Подключиться' (в главном потоке Tk), сервер принимает соединение и молчит...")
t0 = time.time()
c.connect()          # ровно то, что делает кнопка
returned.set()
print(f"ВЫВОД: connect() вернулся за {time.time()-t0:.1f}s, зависания нет. стадия={state['v']}")
os._exit(0)
