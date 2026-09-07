"""Сборка exe через PyInstaller: python build.py

Получается два файла в каталоге dist:
  DND-client.exe — оконный клиент игрока. Ничего не знает про API-ключ.
  DND-server.exe — сервер хоста. Требует secrets.json РЯДОМ с собой.

Другу достаточно одного DND-client.exe.

Проверить уже собранные exe без пересборки: python build.py --audit
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"
WORK = ROOT / "build"

COMMON = [
    "--onefile",
    "--distpath", str(DIST),
    "--workpath", str(WORK),
    "--specpath", str(WORK),
    "--noconfirm",
    "--clean",
]

TARGETS = [
    # Клиенту не нужен ни dnd, ни ssl, ни http — только tkinter и сокеты.
    dict(name="DND-client", script="client.py", console=False,
         excludes=["dnd", "unittest", "pydoc", "doctest", "email", "http", "xml",
                   "pdb", "difflib", "lib2to3", "distutils", "setuptools", "pip"],
         # Позитивный контроль: если этого нет, значит поиск по бинарнику перестал
         # работать и все проверки ниже проходят вслепую.
         # diag обязателен: у клиента нет консоли, и без журнала всякая ошибка
         # отрисовки исчезает бесследно — именно так NameError в анимации карты
         # прожил незамеченным целую сессию.
         present=["ui.client", "diag"],
           # dnd.world и dnd.content в списке с этапов 35-36: исключение "dnd" убирает и
           # вложенные пакеты, но проверка перечисляет имена, а не пакеты, — новый подпакет
           # механик мог бы просочиться мимо старого списка и остаться незамеченным. То же
             # и с модулями механик верхнего уровня: dnd.money (этап 39), dnd.trade (этап 40),
             # dnd.journal (этап 41), dnd.effects (этап 42), dnd.vitals (этап 43),
# dnd.battle (этап 44), dnd.gear (этап 46). Внутри dnd.battle — слой чисел
               # юнита dnd.battle.stats (этап 47), слой атаки dnd.battle.calcs (этап 48)
               # и слой инициативы dnd.battle.rounds (этап 49):
               # их уносит то же исключение пакета.
             absent=["dnd.config", "dnd.server", "dnd.google_backend", "dnd.world",
                     "dnd.content", "dnd.money", "dnd.trade", "dnd.journal", "dnd.effects",
                     "dnd.vitals", "dnd.battle", "dnd.gear", "secrets.json"]),
    # Серверу не нужен tkinter, зато нужны ssl и http.client для Google API.
    dict(name="DND-server", script="server.py", console=True,
         excludes=["tkinter", "unittest", "pydoc", "doctest", "pdb",
                   "lib2to3", "distutils", "setuptools", "pip"],
             # dnd.world.places, dnd.content.items, dnd.content.bestiary, dnd.content.spells.book,
              # dnd.money, dnd.trade, dnd.journal, dnd.effects, dnd.vitals, dnd.battle
              # и dnd.gear — позитивный контроль подпакетов и модулей механик (этапы 35-49):
              # импорты PyInstaller ищет сам, и если он однажды не увидит вложенный пакет, сервер
              # соберётся молча, а упадёт уже у хоста — на первом визите места, предмете,
              # враге, заклинании, первой сумме в кошельке, первой лавке, первой записи
              # в журнале отряда, первом наложенном эффекте, первом спасброске смерти,
              # первом построении поля боя, первом намерении врага, первом надевании щита,
              # первом прочтении числа юнита, первом ударе в бою или первом броске инициативы.
              present=["dnd.google_backend", "dnd.world.places", "dnd.content.items",
                       "dnd.content.bestiary", "dnd.content.spells.book", "dnd.money",
                       "dnd.trade", "dnd.journal", "dnd.effects", "dnd.vitals",
                       "dnd.battle", "dnd.battle.calcs", "dnd.battle.rounds",
                       "dnd.gear", "diag"],
         absent=["secrets.json"]),
]


def build(target):
    args = [sys.executable, "-m", "PyInstaller", *COMMON,
            "--name", target["name"],
            "--console" if target["console"] else "--windowed"]
    for module in target["excludes"]:
        args += ["--exclude-module", module]
    args.append(str(ROOT / target["script"]))
    print(f"\n=== собираю {target['name']}.exe из {target['script']}")
    result = subprocess.run(args, cwd=str(ROOT))
    if result.returncode != 0:
        raise SystemExit(f"сборка {target['name']} провалилась")


def read_key():
    """Ключ для проверки. Нет ключа — проверим только имена модулей и файлов данных.

    Ищем там же, где его ищет сама игра, плюс рядом с собранным exe. Раньше смотрели
    только в корень проекта, а у собранной установки ключ законно лежит в dist рядом
    с сервером — и проверка «нет ли ключа в клиенте» молча пропускалась, хотя ключ
    существовал. Пропуск печатается, но главная проверка от этого не выполнялась.
    """
    key = os.getenv("GOOGLE_API_KEY", "").strip()
    if key:
        return key
    candidates = [os.getenv("DND_SECRETS", "").strip(), ROOT / "secrets.json",
                  DIST / "secrets.json"]
    for path in candidates:
        if not path:
            continue
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except (ValueError, OSError):
            continue
        key = str(data.get("google_api_key") or "").strip() if isinstance(data, dict) else ""
        if key:
            return key
    return ""


# Короткую строку вида "test" бинарник содержит просто по случайности, и сборка
# падала бы на ровном месте. Настоящий ключ Google — 39 символов.
MIN_KEY_LENGTH = 16


def audit(target, key):
    """Ищет в готовом exe то, чего там быть не должно.

    Работает потому, что PyInstaller сжимает только код модулей, а ИМЕНА модулей и
    вложенных файлов данных лежат в оглавлении архива открытым текстом. Поэтому
    случайный `--add-data secrets.json` или вернувшийся импорт dnd видны сразу.
    Внутрь .pyc проверка не заглядывает — для этого и нужен позитивный контроль.

    Сравнение идёт в байтах, а не в декодированной строке: иначе ключ с любым
    неASCII-символом просто не находился бы, и проверка врала бы про чистоту.
    """
    exe = DIST / f"{target['name']}.exe"
    if not exe.exists():
        return [f"{exe.name} не собран, проверить нечего"]
    blob = exe.read_bytes()
    problems = []
    for needle in target["present"]:
        if needle.encode("utf-8") not in blob:
            problems.append(f"{exe.name}: не найдено {needle!r} — проверка ослепла, "
                            f"имена модулей в архиве больше не читаются открытым текстом")
    for needle in target["absent"]:
        if needle.encode("utf-8") in blob:
            problems.append(f"{exe.name}: найдено {needle!r}, чего быть не должно")
    if len(key) >= MIN_KEY_LENGTH and key.encode("utf-8") in blob:
        problems.append(f"{exe.name}: НАЙДЕН API-КЛЮЧ")
    print(f"  {exe.name:18} {exe.stat().st_size / 1048576:5.1f} МБ  "
          + ("ПРОБЛЕМЫ" if problems else "чисто"))
    return problems


def audit_all():
    key = read_key()
    print("\n=== проверка собранных exe")
    if len(key) < MIN_KEY_LENGTH:
        print(f"  ключ не найден или короче {MIN_KEY_LENGTH} символов, "
              f"поиск ключа по бинарнику пропущен")
    problems = [problem for target in TARGETS for problem in audit(target, key)]
    if problems:
        print()
        for problem in problems:
            print("  !", problem)
        raise SystemExit("проверка не пройдена, эти exe раздавать нельзя")


def main():
    if "--audit" in sys.argv:
        audit_all()
        print("\nПроверка пройдена.")
        return
    for target in TARGETS:
        build(target)
    if WORK.exists():
        shutil.rmtree(WORK, ignore_errors=True)
    audit_all()
    print("\nГотово. Файлы в", DIST)
    print("\nДругу отдай только DND-client.exe.")
    print("Рядом с DND-server.exe должен лежать secrets.json с ключом.")


if __name__ == "__main__":
    main()
