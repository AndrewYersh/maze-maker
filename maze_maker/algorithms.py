"""Как разные алгоритмы проходят лабиринт от старта до финиша.

Одни управляют роботом, который видит только стены своей ячейки: их путь - всё, что
робот проехал, вместе с тупиками. Другие заранее знают карту: они осматривают ячейки в
уме, а путь - найденный маршрут.
"""

from __future__ import annotations

from collections import Counter, deque
from collections.abc import Callable
from dataclasses import dataclass, field
from heapq import heappop, heappush

from .model import Cell, Maze

DIRECTIONS = ((1, 0), (0, 1), (-1, 0), (0, -1))  # по часовой стрелке
UP = 3
TURN_COST = 2  # условная цена поворота в шагах; у настоящего робота зависит от скорости


@dataclass
class Run:
    """Результат одного алгоритма."""

    path: list[Cell]  # соседние ячейки по порядку, начиная со старта
    reached: bool
    # Ячейки в порядке осмотра; у робота список пуст: он осматривает то, что проезжает.
    explored: list[Cell] = field(default_factory=list)

    @property
    def steps(self) -> int:
        return max(0, len(self.path) - 1)

    @property
    def turns(self) -> int:
        moves = [_heading(a, b) for a, b in zip(self.path, self.path[1:])]
        return sum(a != b for a, b in zip(moves, moves[1:]))

    @property
    def seen(self) -> int:
        """Сколько разных ячеек осмотрено."""
        return len(set(self.explored or self.path))


@dataclass(frozen=True)
class Algorithm:
    name: str
    run: Callable[[Maze], Run]
    text: str  # как работает


def _heading(a: Cell, b: Cell) -> int:
    return DIRECTIONS.index((b[0] - a[0], b[1] - a[1]))


def _ahead(cell: Cell, heading: int) -> Cell:
    dx, dy = DIRECTIONS[heading % 4]
    return cell[0] + dx, cell[1] + dy


def _straightest(cell: Cell, options: list[Cell], heading: int) -> Cell:
    """Из равноценных ячеек - та, к которой меньше поворачивать."""
    order = (0, 1, 3, 2)
    return min(options, key=lambda other: order.index((_heading(cell, other) - heading) % 4))


def _without_walls(maze: Maze, cell: Cell) -> int:
    """Расстояние до финиша, если бы стен не было."""
    (left, top), (w, h) = maze.finish, maze.finish_size
    x, y = cell
    return max(left - x, 0, x - left - w + 1) + max(top - y, 0, y - top - h + 1)


# --- робот видит только стены рядом ----------------------------------------


def right_hand(maze: Maze) -> Run:
    return _follow_wall(maze, 1)


def left_hand(maze: Maze) -> Run:
    return _follow_wall(maze, -1)


def _follow_wall(maze: Maze, hand: int) -> Run:
    """Из направлений, в которых можно встать на старте, берётся самое удачное."""
    runs = [_follow_wall_from(maze, hand, heading) for heading in (UP, 0, 1, 2)]
    return min(runs, key=lambda run: (not run.reached, run.steps if run.reached else 0))


def _follow_wall_from(maze: Maze, hand: int, heading: int) -> Run:
    goal = set(maze.goal_cells())
    cell = maze.start
    path = [cell]
    made = set()
    while cell not in goal:
        exits = maze.open_neighbours(cell)
        turn = next((t for t in (hand, 0, -hand, 2) if _ahead(cell, heading + t) in exits), None)
        if turn is None:  # старт замурован
            return Run(path, False)
        heading = (heading + turn) % 4
        if (cell, heading) in made:  # дальше робот повторит тот же круг
            return Run(path, False)
        made.add((cell, heading))
        cell = _ahead(cell, heading)
        path.append(cell)
    return Run(path, True)


def tremaux(maze: Maze) -> Run:
    """Каждый проход отмечается при проезде; третий раз по нему не ездят."""
    goal = set(maze.goal_cells())
    marks: Counter = Counter()
    cell, heading = maze.start, UP
    path = [cell]
    visited = {cell}
    back = False  # новый проход привёл в знакомую ячейку, надо вернуться
    while cell not in goal:
        exits = maze.open_neighbours(cell)
        if back:
            following = path[-2]
        else:
            fewest = min((marks[frozenset((cell, other))] for other in exits), default=2)
            if fewest == 2:  # всё пройдено, робот снова на старте
                return Run(path, False)
            options = [other for other in exits if marks[frozenset((cell, other))] == fewest]
            following = _straightest(cell, options, heading)
        passage = frozenset((cell, following))
        marks[passage] += 1
        heading = _heading(cell, following)
        cell = following
        path.append(cell)
        back = marks[passage] == 1 and cell in visited
        visited.add(cell)
    return Run(path, True)


def flood_fill(maze: Maze) -> Run:
    """Робот считает неизвестные стены отсутствующими и едет туда, где финиш ближе."""
    known = Maze(maze.width, maze.height, walls=False)
    known.finish, known.finish_size = maze.finish, maze.finish_size
    distances = {
        (x, y): _without_walls(maze, (x, y)) for x in range(maze.width) for y in range(maze.height)
    }
    doubtful: list[tuple[int, Cell]] = []  # куча ячеек, чьё расстояние могло вырасти
    cell, heading = maze.start, UP
    path = [cell]
    while distances[cell]:
        for turn in range(4):
            other = _ahead(cell, turn)
            if maze.contains(other) and maze.has_wall(cell, other):
                if not known.has_wall(cell, other):
                    known.set_wall(cell, other, True)
                    heappush(doubtful, (distances[cell], cell))
                    heappush(doubtful, (distances[other], other))
        _raise_distances(known, distances, doubtful, cell)
        if cell not in distances:
            return Run(path, False)
        nearer = distances[cell] - 1
        options = [n for n in known.open_neighbours(cell) if distances.get(n) == nearer]
        following = _straightest(cell, options, heading)
        heading = _heading(cell, following)
        cell = following
        path.append(cell)
    return Run(path, True)


def _raise_distances(
    maze: Maze, distances: dict[Cell, int], doubtful: list[tuple[int, Cell]], cell: Cell
) -> None:
    """Исправляет расстояния после появления стен.

    Точными становятся расстояния у cell и у всех, кто ближе к финишу; остальные ждут
    своей очереди. Ячейки, от которых до финиша не дойти, исчезают из distances.
    """
    limit = maze.width * maze.height
    changes = 0
    while doubtful and cell in distances and doubtful[0][0] <= distances[cell]:
        old, current = heappop(doubtful)
        if not old or distances.get(current) != old:
            continue  # финиш или уже исправленная ячейка
        neighbours = maze.open_neighbours(current)
        new = 1 + min((distances[n] for n in neighbours if n in distances), default=limit)
        if new == old:
            continue
        changes += 1
        if changes > limit:
            # Отрезанные от финиша ячейки росли бы так до предела, выгоднее начать заново.
            exact = maze.distances()
            distances.clear()
            distances.update(exact)
            doubtful.clear()
            return
        if new < limit:
            distances[current] = new
        else:
            del distances[current]
        for other in neighbours:
            if distances.get(other) == old + 1:  # её путь мог идти через current
                heappush(doubtful, (old + 1, other))


# --- карта известна заранее --------------------------------------------------


def breadth_first(maze: Maze) -> Run:
    return _search(maze, deque.popleft)


def depth_first(maze: Maze) -> Run:
    return _search(maze, deque.pop)


def _search(maze: Maze, take: Callable[[deque], tuple[Cell, Cell | None]]) -> Run:
    """Поиск в ширину или в глубину: зависит от того, с какого конца брать ячейки."""
    goal = set(maze.goal_cells())
    waiting: deque = deque([(maze.start, None)])
    came: dict[Cell, Cell | None] = {}
    while waiting:
        cell, previous = take(waiting)
        if cell in came:
            continue
        came[cell] = previous
        if cell in goal:
            return Run(_trace(came, cell), True, list(came))
        waiting.extend((other, cell) for other in maze.open_neighbours(cell) if other not in came)
    return Run([], False, list(came))


def a_star(maze: Maze) -> Run:
    """Первыми осматриваются ячейки, через которые путь может быть короче."""
    first = _without_walls(maze, maze.start)
    waiting = [(first, first, maze.start, None)]
    came: dict[Cell, Cell | None] = {}
    while waiting:
        total, left_to_go, cell, previous = heappop(waiting)
        if cell in came:
            continue
        came[cell] = previous
        if not left_to_go:
            return Run(_trace(came, cell), True, list(came))
        for other in maze.open_neighbours(cell):
            if other not in came:
                rest = _without_walls(maze, other)
                heappush(waiting, (total - left_to_go + 1 + rest, rest, other, cell))
    return Run([], False, list(came))


def dijkstra(maze: Maze) -> Run:
    """Самый быстрый путь, если поворот стоит TURN_COST шагов."""
    goal = set(maze.goal_cells())
    # На старте робот может стоять в любую сторону.
    waiting = [(0, maze.start, heading, None) for heading in range(4)]
    came: dict[tuple[Cell, int], tuple[Cell, int] | None] = {}
    explored: dict[Cell, None] = {}  # множество, которое помнит порядок
    while waiting:
        cost, cell, heading, previous = heappop(waiting)
        state = (cell, heading)
        if state in came:
            continue
        came[state] = previous
        explored[cell] = None
        if cell in goal:
            return Run([place for place, _ in _trace(came, state)], True, list(explored))
        for other in maze.open_neighbours(cell):
            turn = _heading(cell, other)
            if (other, turn) not in came:
                price = cost + 1 + (TURN_COST if turn != heading else 0)
                heappush(waiting, (price, other, turn, state))
    return Run([], False, list(explored))


def _trace(came: dict, last) -> list:
    """Восстанавливает путь по тому, откуда пришли в каждую точку."""
    path = [last]
    while came[path[-1]] is not None:
        path.append(came[path[-1]])
    return path[::-1]


ROBOT = [
    Algorithm(
        "Правило правой руки",
        right_hand,
        "Робот едет вдоль правой стены. Памяти не нужно, но если стены финиша не соединены с "
        "внешними, он вернётся на старт.",
    ),
    Algorithm(
        "Правило левой руки",
        left_hand,
        "То же правило, но вдоль левой стены.",
    ),
    Algorithm(
        "Алгоритм Тремо",
        tremaux,
        "Робот отмечает проходы и ни по одному не едет больше двух раз. Находит финиш всегда, "
        "когда до него можно дойти.",
    ),
    Algorithm(
        "Заливка (flood fill)",
        flood_fill,
        "Обычный алгоритм micromouse. Робот едет туда, где финиш ближе всего, считая, что "
        "неизвестных стен нет. Встретив стену, пересчитывает расстояния. Показан первый проезд.",
    ),
]
KNOWN_MAP = [
    Algorithm(
        "Поиск в ширину (BFS)",
        breadth_first,
        "Осматривает ячейки по мере удаления от старта. Находит путь с наименьшим числом шагов.",
    ),
    Algorithm(
        "A*",
        a_star,
        "Тоже находит самый короткий путь, но сначала осматривает ячейки в стороне финиша, "
        "поэтому обычно их нужно меньше.",
    ),
    Algorithm(
        "Дейкстра с поворотами",
        dijkstra,
        f"Поворот считается за {TURN_COST} лишних шага. Путь может быть длиннее кратчайшего, "
        "зато на нём меньше поворотов, на которых робот теряет время.",
    ),
    Algorithm(
        "Поиск в глубину (DFS)",
        depth_first,
        "Идёт по одному проходу до тупика, потом пробует следующий. Путь находит, но не "
        "обязательно короткий.",
    ),
]
