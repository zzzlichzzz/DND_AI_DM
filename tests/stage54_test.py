"""Этап 54: кошелёк карточки вынесен из state.py в dnd/wallet.py."""

import ast
import os
import subprocess
import sys

ROOT = r"D:\vajno\Godot\DND"
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from dnd import state as S, wallet  # noqa: E402
from _sources import SRC  # noqa: E402

bad = []


def check(name, cond, extra=""):
    print(("  OK  " if cond else "  FAIL ") + name + ("   " + str(extra) if extra else ""))
    if not cond:
        bad.append(name)


def top_names(path):
    names = []
    for node in SRC.tree(path).body:
        if isinstance(node, ast.FunctionDef):
            names.append(node.name)
        elif isinstance(node, ast.Assign):
            names.extend(t.id for t in node.targets if isinstance(t, ast.Name))
    return names


def imports(path):
    out = set()
    for node in ast.walk(SRC.tree(path)):
        if isinstance(node, ast.Import):
            out.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            out.add("." * node.level + (node.module or ""))
    return out


ROSTER = ["split_gold", "grant_gold", "spend_gold"]

print("=== A. состав, дом и фасад")
check("wallet.py содержит ровно три функции", top_names("dnd/wallet.py") == ROSTER,
      top_names("dnd/wallet.py"))
check("фасад сохраняет тождество", all(getattr(S, n) is getattr(wallet, n) for n in ROSTER))
check("каждая функция объявлена один раз", all(SRC.defs(n) == 1 for n in ROSTER))
check("дом трёх функций — wallet.py",
      all(SRC.module_of(n) == "dnd/wallet.py" for n in ROSTER))
check("state не повторяет объявления", not {n.name for n in SRC.tree("dnd/state.py").body
      if isinstance(n, ast.FunctionDef)} & set(ROSTER))
facade = {n.targets[0].id for n in SRC.tree("dnd/state.py").body
          if isinstance(n, ast.Assign) and len(n.targets) == 1
          and isinstance(n.targets[0], ast.Name) and isinstance(n.value, ast.Attribute)
          and getattr(n.value.value, "id", "") == "wallet"
          and n.value.attr == n.targets[0].id}
check("фасад присваиванием ровно для трёх имён", facade == set(ROSTER), facade)

print("\n=== B. зависимости и граница")
check("wallet зависит ровно от money обеими ветками",
      imports("dnd/wallet.py") == {".money", "money"}, sorted(imports("dnd/wallet.py")))
check("нет зависимости вверх", not ({".state", "state", ".server", "server"}
      & imports("dnd/wallet.py")))
check("все операции считают через clean_money",
      all("clean_money" in SRC.calls_in(n) for n in ROSTER))
check("gold пишут только выдача, списание и нормализация",
      SRC.writers_of("gold") == {"grant_gold", "spend_gold", "normalize"},
      sorted(SRC.writers_of("gold")))
check("clean_count и normalize остались в state",
      SRC.module_of("clean_count") == SRC.module_of("normalize") == "dnd/state.py")

print("\n=== C. пакетный и плоский запуск")
code = "import state, wallet; print(state.grant_gold is wallet.grant_gold, state.split_gold(7, ['A','B']))"
p = subprocess.run([sys.executable, "-X", "utf8", "-c", code],
                   cwd=os.path.join(ROOT, "dnd"), capture_output=True, text=True,
                   encoding="utf-8", errors="replace")
check("плоский фасад работает", p.returncode == 0 and p.stdout.strip() == "True {'A': 4, 'B': 3}",
      (p.returncode, p.stdout.strip(), p.stderr[-200:]))

print("\n=== D. поведение")
check("деление сохраняет остаток", S.split_gold(7, ["A", "B"]) == {"A": 4, "B": 3})
player = {"gold": 90}
check("пополнение возвращает фактическую прибавку", S.grant_gold(player, 10) == 10
      and player["gold"] == 100)
before = dict(player)
check("нехватка списывает ничего", S.spend_gold(player, 101) ==
      {"ok": False, "paid": 0, "left": 100, "short": 1} and player == before)
check("успешное списание атомарно", S.spend_gold(player, 40) ==
      {"ok": True, "paid": 40, "left": 60, "short": 0} and player["gold"] == 60)
check("битые оболочки безопасны", S.split_gold(-1, None) == {}
      and S.grant_gold(None, 10) == 0 and not S.spend_gold(None, 10)["ok"])

print("\nэтап 54: провалено: %d%s" % (len(bad), "" if bad else " — все проверки прошли"))
sys.exit(1 if bad else 0)
