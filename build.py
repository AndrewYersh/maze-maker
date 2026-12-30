"""Собирает программу для Windows: папку dist/MazeMaker и архив MazeMaker.zip.

Запуск: python build.py (нужны пакеты из requirements-dev.txt).

Программа собирается папкой, а не одним файлом: такой .exe не распаковывает себя
во временную папку при запуске, что антивирусы часто считают подозрительным.
"""

from __future__ import annotations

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


def main() -> None:
    WORK.mkdir(exist_ok=True)
    info = WORK / "version_info.txt"
    info.write_text(version_info(), encoding="utf-8")
    subprocess.run(
        [
            sys.executable,
            *("-m", "PyInstaller", "--noconfirm", "--log-level", "WARN"),
            *("--onedir", "--windowed", "--noupx", "--name", NAME),
            *("--version-file", str(info), "--paths", str(ROOT)),
            *("--distpath", str(DIST), "--workpath", str(WORK), "--specpath", str(WORK)),
            str(ROOT / "maze_maker" / "__main__.py"),
        ],
        check=True,
    )
    archive = shutil.make_archive(str(ROOT / NAME), "zip", DIST, NAME)
    print(f"Папка: {DIST / NAME}\nАрхив: {archive}")


if __name__ == "__main__":
    main()
