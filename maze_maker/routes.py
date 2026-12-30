"""Мерки лабиринта, важные для робота: обходные пути и длинные прямые."""

from __future__ import annotations

from .model import Cell, Maze

MIN_STRAIGHT = 3  # ячеек; два соседних прохода есть почти везде


def loop_count(maze: Maze) -> int:
    """Число независимых обходных путей (колец) в доступной части лабиринта.

    0 - между любыми ячейками один путь; каждая убранная стена добавляет единицу.
    Финиш считается одной ячейкой.
    """
    reachable = maze.distances()
    goal = set(maze.goal_cells())
    passages = sum(
        1
        for cell in reachable
        for other in maze.open_neighbours(cell)
        if cell < other and not (cell in goal and other in goal)
    )
    places = len(reachable) - len(goal) + 1
    return passages - places + 1


def straights(maze: Maze) -> list[list[Cell]]:
    """Все прямые проходы наибольшей протяжённости, от двух ячеек."""
    result = []
    for y in range(maze.height):
        result += _runs([(x, y) for x in range(maze.width)], maze)
    for x in range(maze.width):
        result += _runs([(x, y) for y in range(maze.height)], maze)
    return result


def count_straights(maze: Maze, length: int) -> int:
    """Число прямых не короче length ячеек."""
    return sum(1 for run in straights(maze) if len(run) >= length)


def _runs(line: list[Cell], maze: Maze) -> list[list[Cell]]:
    runs = [[line[0]]]
    for a, b in zip(line, line[1:]):
        if maze.has_wall(a, b):
            runs.append([b])
        else:
            runs[-1].append(b)
    return [run for run in runs if len(run) > 1]
