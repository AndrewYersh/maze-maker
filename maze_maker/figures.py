"""Картинки для руководства. Рисуются из настоящих лабиринтов при открытии вкладки."""

from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass

from PIL import Image, ImageChops, ImageDraw, ImageFont

from .export import render_image
from .generator import generate_micromouse
from .model import Cell, Maze
from .routes import straights
from .rules import check, default_goal
from .scene import MARGIN

STRAIGHT_COLOR = "#fdba74"
HAND_COLOR = "#ea580c"
CAPTION_COLOR = "#52606d"
ERROR_COLOR = "#e11d48"
NOTE_COLOR = "#f59e0b"


@dataclass
class Picture:
    image: Image.Image
    caption: str


def make(name: str, width: int) -> list[Picture]:
    """Картинки одного рисунка; все вместе занимают около width пикселей в ширину."""
    return FIGURES[name](width)


def compose(pictures: list[Picture], font: ImageFont.FreeTypeFont | None) -> Image.Image:
    """Ставит картинки в ряд с подписями под ними. Без шрифта подписи опускаются.

    Весь рисунок - одно изображение: оно прокручивается вместе с текстом плавно, в
    отличие от встроенных в текст окон.
    """
    captions = [_wrap(p.caption, font, p.image.width - 16) if font else [] for p in pictures]
    line_height = round(font.size * 1.4) if font else 0
    top = max(p.image.height for p in pictures)
    height = top + max(map(len, captions)) * line_height
    result = Image.new("RGB", (sum(p.image.width for p in pictures), height), "white")
    draw = ImageDraw.Draw(result)
    left = 0
    for picture, lines in zip(pictures, captions):
        result.paste(picture.image, (left, 0))
        for number, line in enumerate(lines):
            draw.text((left + 8, top + number * line_height), line, fill=CAPTION_COLOR, font=font)
        left += picture.image.width
    return result


def caption_font(size: int) -> ImageFont.FreeTypeFont | None:
    """Системный шрифт с кириллицей: во встроенном шрифте Pillow её нет."""
    for name in ("segoeui.ttf", "arial.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return None


def _wrap(text: str, font: ImageFont.FreeTypeFont, width: int) -> list[str]:
    lines = [""]
    for word in text.split():
        longer = f"{lines[-1]} {word}".strip()
        if lines[-1] and font.getlength(longer) > width:
            lines.append(word)
        else:
            lines[-1] = longer
    return lines


# --- рисование -----------------------------------------------------------


def _maze(side: int = 11, seed: int = 1, rules: str = "small", **options) -> Maze:
    goal = default_goal(rules, side, side)
    return generate_micromouse(side, side, *goal, rules=rules, rng=random.Random(seed), **options)


def _cell_size(maze: Maze, width: int) -> int:
    return max(8, int(width / (maze.width + 2 * MARGIN)))


def _box(cell: Cell, size: int, inset: float = 0.0) -> tuple[float, float, float, float]:
    x, y = (round(MARGIN * size) + value * size for value in cell)
    return x + inset * size, y + inset * size, x + (1 - inset) * size, y + (1 - inset) * size


def _highlight(image: Image.Image, runs: list[list[Cell]], size: int) -> Image.Image:
    """Закрашивает прямые, не закрывая стены и путь."""
    layer = Image.new("RGB", image.size, "white")
    draw = ImageDraw.Draw(layer)
    for run in runs:
        left, top, _, _ = _box(run[0], size, 0.12)
        _, _, right, bottom = _box(run[-1], size, 0.12)
        draw.rectangle((left, top, right, bottom), fill=STRAIGHT_COLOR)
    return ImageChops.multiply(image, layer)


def _long_runs(maze: Maze, length: int) -> list[list[Cell]]:
    return [run for run in straights(maze) if len(run) >= length]


# --- рисунки -------------------------------------------------------------


def _modes(width: int) -> list[Picture]:
    small, classic = _maze(loops=7), _maze(16, rules="classic", loops=15)
    each = width // 2
    return [
        Picture(
            render_image(small, cell=_cell_size(small, each)),
            "Малое поле 11×11. Зелёный круг - старт, красный ромб - финиш.",
        ),
        Picture(
            render_image(classic, cell=_cell_size(classic, each)),
            "Поле 16×16. Красный квадрат - финиш из четырёх ячеек.",
        ),
    ]


def _rules(width: int) -> list[Picture]:
    maze = _maze(8, seed=1, loops=3)
    for a, b in (((1, 1), (2, 1)), ((1, 2), (2, 2)), ((1, 1), (1, 2)), ((2, 1), (2, 2))):
        maze.set_wall(a, b, False)
    maze.set_wall(maze.start, (1, 7), False)
    size = _cell_size(maze, width // 2)
    image = render_image(maze, cell=size)
    draw = ImageDraw.Draw(image)
    line = max(2, size // 12)
    for issue in check(maze):
        color = ERROR_COLOR if issue.severe else NOTE_COLOR
        for cell in issue.cells:
            draw.rectangle(_box(cell, size, 0.12), outline=color, width=line)
        for x, y in issue.posts:
            cx, cy, _, _ = _box((x, y), size)
            r = 0.22 * size
            draw.ellipse((cx - r, cy - r, cx + r, cy + r), outline=color, width=line)
    return [
        Picture(
            image,
            "Два нарушения: у старта не хватает стены, а столбик в кружке стоит без стен.",
        )
    ]


def _lengths(width: int) -> list[Picture]:
    pictures = []
    for length in (20, 40, 60):
        maze = _maze(seed=length, length=length, loops=4)
        image = render_image(maze, show_solution=True, cell=_cell_size(maze, width // 3))
        pictures.append(Picture(image, f"Путь из {length} шагов."))
    return pictures


def _straight(width: int) -> list[Picture]:
    """Что считается прямой: проход, проход со стеной и проход с поворотом."""
    row = [(x, 1) for x in range(7)]
    turn = [(x, 0) for x in range(5)] + [(4, 1), (4, 2)]
    examples = (
        (row, None, "Одна прямая из 7 ячеек."),
        (row, ((3, 1), (4, 1)), "Стена делит проход: теперь это прямые из 4 и 3 ячеек."),
        (turn, None, "Поворот заканчивает прямую: 5 ячеек вбок и 3 вниз. Угловая входит в обе."),
    )
    pictures = []
    for path, wall, caption in examples:
        maze = Maze(7, 3)
        for a, b in zip(path, path[1:]):
            maze.set_wall(a, b, (a, b) == wall)
        size = _cell_size(maze, width // 3)
        image = render_image(maze, cell=size)
        draw = ImageDraw.Draw(image)
        for cell in (maze.start, maze.finish):  # здесь старт и финиш только мешают
            draw.rectangle(_box(cell, size, 0.15), fill="white")
        for x in range(maze.width):
            for y in range(maze.height):
                if (x, y) not in path:
                    draw.rectangle(_box((x, y), size, 0.1), fill="#e5e7eb")
        image = _highlight(image, straights(maze), size)
        draw = ImageDraw.Draw(image)
        font = ImageFont.load_default(size * 0.45)
        for run in straights(maze):
            for number, cell in enumerate(run, start=1):
                left, top, right, bottom = _box(cell, size)
                corner = path is turn and cell == (4, 0)
                if corner and run[0] == cell:
                    continue  # угол принадлежит обеим прямым, номер ставим один раз
                draw.text(
                    ((left + right) / 2, (top + bottom) / 2),
                    str(number),
                    fill="#1f2933",
                    font=font,
                    anchor="mm",
                )
        pictures.append(Picture(image, caption))
    return pictures


def _straights(width: int) -> list[Picture]:
    pictures = []
    for count, length, seed in ((1, 5, 273), (2, 7, 49), (3, 9, 24)):
        maze = _maze(seed=seed, loops=5, straights=count, straight_length=length)
        size = _cell_size(maze, width // 3)
        image = render_image(maze, show_solution=True, cell=size)
        found = _long_runs(maze, length)
        pictures.append(
            Picture(
                _highlight(image, found, size),
                f"«Прямых {count} от {length}». Выделены прямые от {length} ячеек, "
                f"получилось: {len(found)}.",
            )
        )
    return pictures


def _loops(width: int) -> list[Picture]:
    pictures = []
    for loops, caption in (
        (0, "«Обходов 0», защита выключена: к финишу ведёт один путь."),
        (4, "«Обходов 4»: появились другие маршруты."),
        (14, "«Обходов 14»: развилок намного больше, а кратчайший путь тот же."),
    ):
        maze = _maze(seed=6, length=36, loops=loops, defeat_hand=loops > 0)
        size = _cell_size(maze, width // 3)
        pictures.append(Picture(render_image(maze, show_solution=True, cell=size), caption))
    return pictures


def _hand(width: int) -> list[Picture]:
    pictures = []
    for defeat, caption in (
        (False, "Защита выключена: идя вдоль правой стены, робот приходит к финишу."),
        (True, "Защита включена: он обходит внешние стены и возвращается на старт."),
    ):
        maze = _maze(9, seed=5, defeat_hand=defeat, loops=int(defeat))
        size = _cell_size(maze, width // 2)
        image = render_image(maze, cell=size)
        track = [
            (left + 0.5 * size, top + 0.5 * size)
            for left, top, _, _ in (_box(cell, size) for cell in _wall_track(maze))
        ]
        ImageDraw.Draw(image).line(track, fill=HAND_COLOR, width=max(2, size // 9))
        pictures.append(Picture(image, caption))
    return pictures


def _wall_track(maze: Maze) -> list[Cell]:
    """Путь робота от старта вдоль правой стены до финиша или возвращения на старт."""
    directions = ((1, 0), (0, 1), (-1, 0), (0, -1))  # по часовой стрелке
    cell, heading = maze.start, 3
    goal = maze.goal_cells()
    track = [cell]
    while cell not in goal:
        exits = maze.open_neighbours(cell)
        for turn in (1, 0, 3, 2):
            dx, dy = directions[(heading + turn) % 4]
            ahead = (cell[0] + dx, cell[1] + dy)
            if ahead in exits:
                cell, heading = ahead, (heading + turn) % 4
                break
        track.append(cell)
        if cell == maze.start:  # у старта один выход, значит, круг замкнулся
            break
    return track


def _distances(width: int) -> list[Picture]:
    maze = _maze(8, seed=2, loops=3)
    size = _cell_size(maze, width // 2)
    return [
        Picture(
            render_image(maze, show_solution=True, cell=size),
            "Показано решение - кратчайший путь.",
        ),
        Picture(
            render_image(maze, True, True, size),
            "Включены и расстояния: число в ячейке - сколько шагов до финиша.",
        ),
    ]


FIGURES: dict[str, Callable[[int], list[Picture]]] = {
    "modes": _modes,
    "rules": _rules,
    "lengths": _lengths,
    "straight": _straight,
    "straights": _straights,
    "loops": _loops,
    "hand": _hand,
    "distances": _distances,
}
