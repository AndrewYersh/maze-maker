"""Геометрия рисунка лабиринта, общая для экрана и всех форматов экспорта.

Координаты измеряются в ячейках: левый верхний угол лабиринта - (0, 0), ось y
направлена вниз.
"""

from __future__ import annotations

from dataclasses import dataclass

from .model import Cell, Maze

Segment = tuple[float, float, float, float]  # x0, y0, x1, y1; только вдоль осей

WALL_WIDTH = 0.15  # и стен, и столбиков
POST_BORDER = 0.025  # тёмный контур столбика, входит в его ширину
SOLUTION_WIDTH = 0.16
MARGIN = 0.5  # поле вокруг лабиринта
MARK_RADIUS = 0.27
MIN_FONT = 7  # пикселей; мельче числа на экране не прочитать
MIN_POST_CELL = 9  # пикселей; в ячейках мельче столбики на экране закрыли бы проходы

# С числами в ячейках путь рисуется широкой бледной полосой, а старт - крупным
# кругом, чтобы числа на них читались.
WIDE_SOLUTION_WIDTH = 0.6
WIDE_START_RADIUS = 0.42

WALL_COLOR = "#1f2933"
POST_COLOR = "#ffffff"  # внутри контура цвета стен
START_COLOR = "#2e9e5b"
FINISH_COLOR = "#d64545"
SOLUTION_COLOR = "#3b82f6"
PALE_SOLUTION_COLOR = "#bfdbfe"
NUMBER_COLOR = "#1f2933"
MARK_NUMBER_COLOR = "#ffffff"

DIGIT_WIDTH = 0.556  # ширина цифры Helvetica в долях размера шрифта
DIGIT_HEIGHT = 0.72


@dataclass
class Number:
    """Расстояние от финиша, написанное по центру ячейки."""

    x: float
    y: float
    text: str
    color: str


@dataclass
class Scene:
    width: int
    height: int
    walls: list[Segment]
    posts: list[tuple[int, int]]  # узлы сетки, где стоят столбики
    solution: list[Segment]
    solution_width: float
    solution_color: str
    start: tuple[float, float]  # центр круга
    start_radius: float
    finish: list[tuple[float, float]]  # вершины ромба или прямоугольной области
    numbers: list[Number]
    number_size: float  # размер шрифта


def build_scene(
    maze: Maze, show_solution: bool = False, show_distances: bool = False
) -> Scene:
    path = maze.solve() if show_solution else None
    return Scene(
        width=maze.width,
        height=maze.height,
        walls=_wall_segments(maze),
        posts=[(x, y) for y in range(maze.height + 1) for x in range(maze.width + 1)],
        solution=_path_segments(path) if path else [],
        solution_width=WIDE_SOLUTION_WIDTH if show_distances else SOLUTION_WIDTH,
        solution_color=PALE_SOLUTION_COLOR if show_distances else SOLUTION_COLOR,
        start=(maze.start[0] + 0.5, maze.start[1] + 0.5),
        start_radius=WIDE_START_RADIUS if show_distances else MARK_RADIUS,
        finish=_finish_shape(maze),
        numbers=_numbers(maze) if show_distances else [],
        number_size=number_size(maze),
    )


def fit(maze: Maze, width: int, height: int) -> tuple[int, Cell]:
    """Размер ячейки и место левого верхнего угла, чтобы лабиринт был посередине экрана."""
    least = min(width / (maze.width + 2 * MARGIN), height / (maze.height + 2 * MARGIN))
    scale = max(3, int(least))
    return scale, ((width - maze.width * scale) // 2, (height - maze.height * scale) // 2)


def wall_pixels(scale: int, posts: bool) -> int:
    """Половина толщины стен и столбиков в пикселях при ячейке размером scale."""
    # В столбике тоньше 4 пикселей контур не оставил бы места белому.
    return max(2 if posts else 1, round(WALL_WIDTH * scale / 2))


def _finish_shape(maze: Maze) -> list[tuple[float, float]]:
    (x, y), (w, h) = maze.finish, maze.finish_size
    if (w, h) != (1, 1):
        return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
    x, y, r = x + 0.5, y + 0.5, MARK_RADIUS * 1.2
    return [(x, y - r), (x + r, y), (x, y + r), (x - r, y)]


def number_size(maze: Maze) -> float:
    """Размер шрифта, при котором в ячейку поместится любое расстояние."""
    digits = len(str(maze.width * maze.height - 1))
    return min(0.42, 0.76 / (DIGIT_WIDTH * digits))


def _numbers(maze: Maze) -> list[Number]:
    marks = {maze.start, *maze.goal_cells()}
    return [
        Number(x + 0.5, y + 0.5, str(d), MARK_NUMBER_COLOR if (x, y) in marks else NUMBER_COLOR)
        for (x, y), d in maze.distances().items()
    ]


def _wall_segments(maze: Maze) -> list[Segment]:
    """Стены; соседние на одной прямой объединены в один отрезок."""
    w, h = maze.width, maze.height
    segments: list[Segment] = [(0, 0, w, 0), (0, h, w, h), (0, 0, 0, h), (w, 0, w, h)]
    for y, row in enumerate(maze.bottom, start=1):
        segments += [(a, y, b, y) for a, b in _runs(row)]
    for x in range(1, w):
        column = [row[x - 1] for row in maze.right]
        segments += [(x, a, x, b) for a, b in _runs(column)]
    return segments


def _runs(flags: list[bool]) -> list[tuple[int, int]]:
    """Границы [a, b) непрерывных групп истинных значений."""
    runs = []
    begin = None
    for i, flag in enumerate([*flags, False]):
        if flag and begin is None:
            begin = i
        elif not flag and begin is not None:
            runs.append((begin, i))
            begin = None
    return runs


def _path_segments(path: list[Cell]) -> list[Segment]:
    """Прямые участки пути через центры ячеек."""
    corners = [
        cell
        for i, cell in enumerate(path)
        if i in (0, len(path) - 1)
        or not (path[i - 1][0] == path[i + 1][0] or path[i - 1][1] == path[i + 1][1])
    ]
    return [
        (a[0] + 0.5, a[1] + 0.5, b[0] + 0.5, b[1] + 0.5) for a, b in zip(corners, corners[1:])
    ]
