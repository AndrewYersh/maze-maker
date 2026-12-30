"""Проверка лабиринта по правилам соревнований micromouse.

Классический лабиринт: https://micromouse.utad.pt/pages/maze_rules.html
Половинный (до 32x32): https://ntf.or.jp/mouse/rule/kitei_micro-EN.html
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .model import Cell, Maze

CLASSIC_SIZE = 16
HALF_MAX_SIZE = 32


@dataclass
class Issue:
    """Нарушение правил или, если severe ложно, замечание."""

    text: str
    severe: bool = True
    cells: list[Cell] = field(default_factory=list)
    posts: list[Cell] = field(default_factory=list)  # узлы сетки (столбики)


def check(maze: Maze) -> list[Issue]:
    """Нарушения правил maze.rules; для обычного лабиринта список пуст."""
    if not maze.rules:
        return []
    return [*_check_size(maze), *_check_start(maze), *_check_goal(maze), *_check_posts(maze)]


def _check_size(maze: Maze) -> list[Issue]:
    size = (maze.width, maze.height)
    if maze.rules == "half":
        if max(size) > HALF_MAX_SIZE:
            return [Issue(f"Поле больше {HALF_MAX_SIZE}×{HALF_MAX_SIZE}.")]
        return []
    if size != (CLASSIC_SIZE, CLASSIC_SIZE):
        return [Issue(f"Классическое поле должно быть {CLASSIC_SIZE}×{CLASSIC_SIZE}.")]
    if maze.finish != (7, 7) or maze.finish_size != (2, 2):
        return [Issue("Финиш должен занимать 4 ячейки в центре поля.", cells=maze.goal_cells())]
    return []


def _check_start(maze: Maze) -> list[Issue]:
    right, bottom = maze.width - 1, maze.height - 1
    # Выход по часовой стрелке: из левого нижнего угла вверх, из левого верхнего
    # вправо и так далее.
    exits = {
        (0, bottom): (0, bottom - 1),
        (0, 0): (1, 0),
        (right, 0): (right, 1),
        (right, bottom): (right - 1, bottom),
    }
    if maze.start not in exits:
        return [Issue("Старт должен быть в углу поля.", cells=[maze.start])]
    actual = maze.open_neighbours(maze.start)
    if len(actual) != 1:
        return [Issue("У стартовой ячейки должно быть ровно три стены.", cells=[maze.start])]
    if actual != [exits[maze.start]]:
        text = "Выход со старта должен вести по часовой стрелке (из левого нижнего угла - вверх)."
        return [Issue(text, cells=[maze.start])]
    return []


def _check_goal(maze: Maze) -> list[Issue]:
    issues = []
    goal = maze.goal_cells()
    if any(maze.has_wall(a, b) for a, b in maze.goal_inner_walls()):
        issues.append(Issue("Внутри финиша не должно быть стен.", cells=goal))
    distances = maze.distances()
    if maze.start not in distances:
        issues.append(Issue("От старта нельзя дойти до финиша."))
        return issues
    inside = set(goal)
    entrances = [
        other for cell in goal for other in maze.open_neighbours(cell) if other not in inside
    ]
    if len(entrances) > 1:
        text = f"Входов в финиш: {len(entrances)}, обычно делают один."
        issues.append(Issue(text, severe=False, cells=entrances))
    lost = [
        (x, y)
        for y in range(maze.height)
        for x in range(maze.width)
        if (x, y) not in distances
    ]
    if lost:
        issues.append(Issue(f"Недоступных ячеек: {len(lost)}.", severe=False, cells=lost))
    return issues


def _check_posts(maze: Maze) -> list[Issue]:
    (left, top), (w, h) = maze.finish, maze.finish_size
    lonely = []
    for y in range(1, maze.height):
        for x in range(1, maze.width):
            if left < x < left + w and top < y < top + h:
                continue  # столбики внутри финиша стоят без стен
            touching = (
                maze.bottom[y - 1][x - 1],
                maze.bottom[y - 1][x],
                maze.right[y - 1][x - 1],
                maze.right[y][x - 1],
            )
            if not any(touching):
                lonely.append((x, y))
    if lonely:
        return [Issue(f"Столбиков без единой стены: {len(lonely)}.", posts=lonely)]
    return []
