"""Проверка лабиринта по правилам соревнований micromouse.

Классический лабиринт: https://micromouse.utad.pt/pages/maze_rules.html
Половинный (до 32x32): https://ntf.or.jp/mouse/rule/kitei_micro-EN.html
Малое поле - тренировочное: те же требования, но размер и финиш любые.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .model import Cell, Maze
from .routes import MIN_STRAIGHT

CLASSIC_SIZE = 16
MAX_SIDE = {"small": 16, "classic": CLASSIC_SIZE, "half": 32}


def default_goal(rules: str, width: int, height: int) -> tuple[Cell, tuple[int, int]]:
    """Левая верхняя ячейка и размер финиша в середине поля.

    На малом поле финиш - одна ячейка; если середин несколько, берётся дальняя от
    старта: на поле 4x4 рядом с ближней не помещается кольцевой проход.
    """
    if rules == "small":
        return (width // 2, height - 1 - height // 2), (1, 1)
    return ((width - 2) // 2, (height - 2) // 2), (2, 2)


def default_routes(width: int, height: int) -> tuple[int, int, int]:
    """Число обходов, число прямых и длина прямой, близкие к соревновательным.

    У лабиринтов 16x16 из коллекции github.com/micromouseonline/mazefiles обычно около
    15 обходных путей и несколько прямых заметно длиннее половины поля.
    """
    return round(width * height * 0.06), 2, max(MIN_STRAIGHT, round(max(width, height) * 0.6))


def default_lengths(width: int, height: int) -> tuple[int, int]:
    """Диапазон длины пути, который надёжно строится при любых настройках по умолчанию."""
    return max(2, width * height // 4), max(4, width * height // 2)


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
    if maze.rules != "classic":
        most = MAX_SIDE[maze.rules]
        return [Issue(f"Поле больше {most}×{most}.")] if max(size) > most else []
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
