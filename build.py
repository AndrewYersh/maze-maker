"""Собирает программу для Windows: архив MazeMaker.zip с папкой и один файл MazeMaker.exe.

Запуск: python build.py (нужны пакеты из requirements-dev.txt).

Один файл удобнее, но при запуске он распаковывает себя во временную папку, и
антивирусы чаще считают это подозрительным. У программы в папке такого нет.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from maze_maker import __version__

NAME = "MazeMaker"
AUTHOR = "AndrewYersh"
DESCRIPTION = "Генератор и редактор лабиринтов для micromouse"

ROOT = Path(__file__).resolve().parent
WORK = ROOT / "build"
DIST = ROOT / "dist"

# Сведения, которые Windows показывает в свойствах файла на вкладке "Подробно".
VERSION_INFO = """VSVersionInfo(
  ffi=FixedFileInfo(filevers={numbers}, prodvers={numbers}, mask=0x3F, flags=0x0,
                    OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable("041904B0", [
{strings}
    ])]),
    VarFileInfo([VarStruct("Translation", [0x0419, 1200])]),
  ],
)
"""


def version_info() -> str:
    parts = [int(part) for part in __version__.split(".")]
    strings = {
        "CompanyName": AUTHOR,
        "FileDescription": DESCRIPTION,
        "FileVersion": __version__,
        "InternalName": NAME,
        "LegalCopyright": f"© {AUTHOR}",
        "OriginalFilename": f"{NAME}.exe",
        "ProductName": "Maze Maker",
        "ProductVersion": __version__,
    }
    return VERSION_INFO.format(
        numbers=tuple([*parts, 0, 0, 0, 0][:4]),
        strings="\n".join(
            f"      StringStruct({key!r}, {value!r})," for key, value in strings.items()
        ),
    )


def start_build(kind: str, output: Path, info: Path) -> subprocess.Popen:
    """Запускает PyInstaller; kind - onedir (папка) или onefile (один файл)."""
    work = WORK / kind
    work.mkdir(parents=True, exist_ok=True)
    return subprocess.Popen(
        [
            sys.executable,
            *("-m", "PyInstaller", "--noconfirm", "--log-level", "WARN"),
            *(f"--{kind}", "--windowed", "--noupx", "--name", NAME),
            *("--version-file", str(info), "--paths", str(ROOT)),
            *("--distpath", str(output), "--workpath", str(work), "--specpath", str(work)),
            str(ROOT / "maze_maker" / "__main__.py"),
        ],
        # У каждой сборки свой кэш, чтобы они могли идти одновременно.
        env={**os.environ, "PYINSTALLER_CONFIG_DIR": str(work / "cache")},
    )


def main() -> None:
    WORK.mkdir(exist_ok=True)
    info = WORK / "version_info.txt"
    info.write_text(version_info(), encoding="utf-8")
    builds = [start_build("onedir", DIST, info), start_build("onefile", ROOT, info)]
    if any([build.wait() for build in builds]):
        sys.exit("Сборка не удалась. Если MazeMaker.exe открыт, закройте его.")
    archive = shutil.make_archive(str(ROOT / NAME), "zip", DIST, NAME)
    print(f"Папка: {DIST / NAME}\nАрхив: {archive}\nОдин файл: {ROOT / NAME}.exe")


if __name__ == "__main__":
    main()
