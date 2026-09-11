"""Единая точка запуска наборов: python tests/run_all.py [--gui] [--e2e] [--live] [имена...]

Офлайн-наборы идут всегда, GUI и e2e — по флагам, живые замеры — только с --live
(расходуют квоту модели). Изоляция окружения включена для каждого процесса:
DND_SAVE/DND_SECRETS/DND_CLIENT_SETTINGS указывают во временную папку прогона.

Наборы, исключённые из прогона осознанно (претестовые дрейфы, подтверждены на
stash-чистом дереве): test_gui2 (ждёт живую модель в финале), test_multiplayer
(гонка на Radmin-адресе), test_chain (живой Google), test_context/test_story_rot
(старый API compress_history/urllib — не переписывались после этапа 7).
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

OFFLINE = [
    "parse_test", "dedup_test", "audit_test",
    "stage0_test", "stage1_test", "stage2_test", "stage3_test", "stage4_test",
    "stage5_test", "stage6_test", "stage7_test", "stage8_test", "stage8a_test",
    "stage9_test", "stage10_test", "stage11_test", "stage12_test",
    "stage13_test", "stage14_test", "stage15_test", "stage16_test", "stage17_test",
    "stage18_test", "stage19_test", "stage20_test", "stage21_test",
    "stage22_test", "stage23_test", "stage24_test", "stage25_test", "stage25b_test",
    "stage25c_test", "stage26_test", "stage27_test", "stage28_test", "stage29_test",
    "stage30_test", "stage31_test", "stage32_test", "stage33_test", "stage34_test",
    "stage35_test", "stage36_test", "stage37_test", "stage38_test", "stage39_test",
    "stage40_test", "stage41_test", "stage42_test", "stage43_test",
    "stage44_test", "stage45_test", "stage46_test", "stage47_test",
    "stage48_test", "stage49_test", "stage50_test", "stage51_test", "stage52_test",
    "stage53_test", "stage54_test", "stage55_test", "stage56_test", "stage57_test",
    "stage58_test", "stage59_test", "stage60_test", "stage61_test", "stage62_test",
    "stage63_test", "stage64_test", "stage65_test", "stage66_test", "stage67_test",
    "stage68_test",
    "stage69_test",
    "stage70_test",
    "stage71_test",
    "stage72_test",
    "stage73_test",
    "stage74_test",
    "stage75_test",
    "stage76_test",
    "stage77_test",
    "stage78_test",
    "stage79_test",
    "stage80_test",
    "stage81_test",
    "stage82_test",
    "stage83_test",
    "stage84_test",
    "stage85_test",
    "test_compress",
]
GUI = ["stage8_gui", "stage9_gui", "stage10_gui", "stage18_gui", "stage21_gui",
       "stage22_gui", "stage29_gui", "stage30_gui", "stage32_gui", "stage34_gui",
       "test_gui"]
E2E = ["test_e2e", "test_e2e2", "stage8_e2e", "stage9_e2e", "stage10_e2e"]
LIVE = ["stage0_live", "stage1_live", "stage2_live", "stage3_live", "stage4_live",
        "stage7_live", "stage8_live", "stage8a_live", "stage8_live2",
        "stage10_live", "stage14_live", "stage23_live", "stage24_live",
        "stage25_live", "stage26_live", "stage27_live", "stage30_live",
        "stage31_live", "stage32_live"]


def run(name, env):
    proc = subprocess.run([sys.executable, "-X", "utf8", str(HERE / f"{name}.py")],
                          cwd=str(ROOT), env=env, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=900)
    return proc.returncode


def main():
    argv = sys.argv[1:]
    want_gui = "--gui" in argv
    want_e2e = "--e2e" in argv
    want_live = "--live" in argv
    only = [a for a in argv if not a.startswith("--")]

    names = list(OFFLINE)
    if want_gui:
        names += GUI
    if want_e2e:
        names += E2E
    if want_live:
        names += LIVE
    if only:
        names = [n for n in names if n in only]

    tmp = Path(tempfile.mkdtemp(prefix="dnd_tests_"))
    failed = []
    for name in names:
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        env["DND_SAVE"] = str(tmp / f"save_{name}.json")
        env["DND_SECRETS"] = str(tmp / "no-key.json")
        env["DND_CLIENT_SETTINGS"] = str(tmp / f"client_{name}.json")
        # С этапа 28 журнал лежит в папке save рядом с игрой, а не в %LOCALAPPDATA%.
        # Без этой строки прогон наборов писал бы логи внутрь рабочего дерева.
        # DND_SAVE_DIR здесь НЕ задаётся намеренно: сам сейв и настройки уже уведены
        # переменными выше, а stage0_test проверяет как раз путь по умолчанию.
        env["DND_LOG_DIR"] = str(tmp / "logs")
        code = run(name, env)
        mark = "ok  " if code == 0 else "FAIL"
        print(f"{mark} {name} (exit={code})", flush=True)
        if code != 0:
            failed.append(name)

    print(f"\nитог: {len(names) - len(failed)}/{len(names)} зелёные")
    if failed:
        print("провалены:", ", ".join(failed))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
