"""Геометрия рисунка лабиринта, общая для экрана и всех форматов экспорта.

Координаты измеряются в ячейках: левый верхний угол лабиринта - (0, 0), ось y
направлена вниз.
"""

from __future__ import annotations

from dataclasses import dataclass

from .model import Cell, Maze

Segment = tuple[float, float, float, float]  # x0, y0, x1, y1; только вдоль осей

WALL_WIDTH = 0.12
SOLUTION_WIDTH = 0.16
MARGIN = 0.5  # поле вокруг лабиринта
MARK_RADIUS = 0.27

WALL_COLOR = "#1f2933"
START_COLOR = "#2e9e5b"
FINISH_COLOR = "#d64545"
SOLUTION_COLOR = "#3b82f6"


@dataclass
class Scene:
    width: int
    height: int
    walls: list[Segment]
    solution: list[Segment]
    start: tuple[float, float]  # центр круга
    finish: list[tuple[float, float]]  # вершины ромба


def build_scene(maze: Maze, show_solution: bool = False) -> Scene:
    path = maze.solve() if show_solution else None
    x, y = maze.finish[0] + 0.5, maze.finish[1] + 0.5
    r = MARK_RADIUS * 1.2
    return Scene(
        width=maze.width,
        height=maze.height,
        walls=_wall_segments(maze),
        solution=_path_segments(path) if path else [],
        start=(maze.start[0] + 0.5, maze.start[1] + 0.5),
        finish=[(x, y - r), (x + r, y), (x, y + r), (x - r, y)],
    )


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
