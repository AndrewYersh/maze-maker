"""Генерация лабиринтов, в том числе с точно заданной длиной пути.

Созданные лабиринты "идеальные": между любыми двумя ячейками есть ровно один
путь. Длина пути - число шагов (переходов между соседними ячейками).

Лабиринт заданной длины строится так: сначала прокладывается путь без
самопересечений нужной длины, затем к нему подвешиваются тупиковые ветки,
заполняющие остальные ячейки. Ветки не создают циклов, поэтому путь остаётся
единственным и его длина точно равна заданной.

Исключение - лабиринты, которые нельзя пройти по правилу руки: в них намеренно есть
один кольцевой проход.
"""

from __future__ import annotations

import random
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

from .model import Cell, Maze, rectangle
from .routes import MIN_STRAIGHT, count_straights, loop_count

# Как часто ветка продолжается от последней ячейки, а не от случайной.
# 1.0 - длинные извилистые коридоры, меньше - больше коротких тупиков.
CORRIDOR = 0.93


class LengthError(ValueError):
    """Лабиринт с такой длиной пути построить нельзя или не удалось."""


def generate(
    width: int,
    height: int,
    start: Cell | None = None,
    finish: Cell | None = None,
    rng: random.Random | None = None,
) -> Maze:
    """Случайный лабиринт. По умолчанию старт и финиш в противоположных углах."""
    rng = rng or random.Random()
    maze = Maze(width, height)
    _place_endpoints(maze, start or maze.start, finish or maze.finish)
    seed = (rng.randrange(width), rng.randrange(height))
    _grow_branches(maze, [seed], rng, corridor=1.0)
    return maze


def length_bounds(width: int, height: int, start: Cell, finish: Cell) -> tuple[int, int]:
    """Наименьшая и наибольшая длина пути между ячейками.

    Чётность подходящей длины всегда совпадает с чётностью обеих границ. Верхняя
    граница следует из шахматной раскраски: путь чередует цвета ячеек. Почти
    всегда она достижима, исключения - узкие поля и неудачные положения старта.
    """
    shortest = _distance(start, finish)
    light = (width * height + 1) // 2  # ячейки с чётной суммой координат
    dark = width * height // 2
    same, other = (light, dark) if sum(start) % 2 == 0 else (dark, light)
    return shortest, _longest(shortest, same, other)


def _longest(shortest: int, same: int, other: int) -> int:
    """Верхняя граница длины; same - число ячеек того же цвета, что и начало пути."""
    if shortest % 2:
        return 2 * min(same, other) - 1
    return 2 * min(same - 1, other)


def generate_with_length(
    width: int,
    height: int,
    length: int,
    start: Cell | None = None,
    finish: Cell | None = None,
    rng: random.Random | None = None,
    time_limit: float = 8.0,
) -> Maze:
    """Лабиринт, в котором путь от старта до финиша состоит ровно из length шагов.

    Если старт и финиш не заданы, они подбираются случайно.
    """
    rng = rng or random.Random()
    maze = Maze(width, height)
    deadline = time.monotonic() + time_limit
    if (start is None) != (finish is None):
        raise ValueError("Задайте и старт, и финиш либо ни одного из них")
    if start is not None and finish is not None:
        _place_endpoints(maze, start, finish)
        _check_length(width, height, length, start, finish)
        path = _fixed_path(width, height, length, start, finish, rng, deadline)
        if path is None:
            raise LengthError(
                f"Не удалось проложить путь из {length} шагов между этими ячейками. "
                "Уменьшите длину или разрешите подобрать старт и финиш."
            )
    else:
        longest = width * height - 1
        if not 1 <= length <= longest:
            raise LengthError(f"Для поля {width}×{height} длина может быть от 1 до {longest}.")
        path = _free_path(width, height, length, rng, deadline)

    maze.start, maze.finish = path[0], path[-1]
    for a, b in zip(path, path[1:]):
        maze.set_wall(a, b, False)
    _grow_branches(maze, path, rng, CORRIDOR)
    return maze


def centers(width: int, height: int) -> list[Cell]:
    """Центральные ячейки: одна, две или четыре в зависимости от чётности сторон."""
    return [
        (x, y)
        for y in sorted({(height - 1) // 2, height // 2})
        for x in sorted({(width - 1) // 2, width // 2})
    ]


def central_finishes(width: int, height: int, start: Cell) -> list[Cell]:
    """Центральные ячейки, вокруг которых есть место для кольца, не задевающего старт."""
    return [
        (x, y)
        for x, y in centers(width, height)
        if 0 < x < width - 1
        and 0 < y < height - 1
        and max(abs(x - start[0]), abs(y - start[1])) >= 2
    ]


def generate_central(
    width: int,
    height: int,
    length: int | None = None,
    start: Cell = (0, 0),
    rng: random.Random | None = None,
    time_limit: float = 8.0,
) -> Maze:
    """Лабиринт с финишем в центре, который не пройти по правилу руки.

    Если задана длина, кратчайший путь состоит ровно из length шагов.

    В идеальном лабиринте все стены связаны с внешней границей, поэтому, держась
    за стену, можно обойти всё. Здесь из такого лабиринта убирается одна стена, и
    от границы отделяется "остров" стен, окружающий финиш. Человек, идущий вдоль
    стены от старта, обходит только стены, связанные с границей, и к финишу не
    попадает. Вокруг острова при этом образуется кольцевой проход.
    """
    rng = rng or random.Random()
    if not Maze(width, height).contains(start):
        raise ValueError("Старт должен быть внутри лабиринта")
    options = central_finishes(width, height, start)
    if not options:
        raise ValueError(
            "Старт слишком близко к центру или поле слишком маленькое. "
            "Перенесите старт к краю или увеличьте размер."
        )
    if length is not None:
        options = _centers_for_length(width, height, length, start, options)

    deadline = time.monotonic() + time_limit
    while True:
        finish = rng.choice(options)
        maze = Maze(width, height)
        maze.start, maze.finish = start, finish
        if length is None:
            seed = start
            _grow_branches(maze, [seed], rng, 1.0, closed={finish})
            x, y = finish
            exit_cell = rng.choice([(x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)])
            maze.set_wall(finish, exit_cell, False)
        else:
            path = _fixed_path(width, height, length, start, finish, rng, deadline)
            if path is not None:
                for a, b in zip(path, path[1:]):
                    maze.set_wall(a, b, False)
                _grow_branches(maze, path[:-1], rng, CORRIDOR, closed={finish})
        if (length is None or path is not None) and _detach_island(maze, length):
            return maze
        if time.monotonic() > deadline:
            detail = "" if length is None else f" с путём из {length} шагов"
            raise LengthError(
                f"Не удалось построить такой лабиринт{detail}. "
                "Уменьшите длину, увеличьте размер или перенесите старт к краю."
            )


# --- micromouse ------------------------------------------------------------


@dataclass
class Entrance:
    """Возможный вход в финиш и границы длины пути через него."""

    outside: Cell
    inside: Cell
    low: int
    high: int

    def allows(self, length: int) -> bool:
        return self.low <= length <= self.high and (length - self.low) % 2 == 0


def micromouse_entrances(
    width: int, height: int, finish: Cell, finish_size: tuple[int, int]
) -> list[Entrance]:
    """Возможные входы в финиш для старта в левом нижнем углу с выходом вверх.

    Если по правилам такое поле построить нельзя - ValueError с объяснением.
    """
    Maze(width, height)  # проверяет размер
    start, first = (0, height - 1), (0, height - 2)
    goal = set(rectangle(finish, finish_size))
    if min(finish_size) < 1 or not all(0 <= x < width and 0 <= y < height for x, y in goal):
        raise ValueError("Финиш выходит за границы поля.")
    if start in goal or first in goal:
        raise ValueError("Финиш накрывает старт или выход из него.")
    # Кратчайшие расстояния по пустому полю в обход финиша.
    walls = goal | {start}
    steps = {first: 0}
    queue = deque([first])
    while queue:
        x, y = queue.popleft()
        for cell in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            inside = 0 <= cell[0] < width and 0 <= cell[1] < height
            if inside and cell not in steps and cell not in walls:
                steps[cell] = steps[x, y] + 1
                queue.append(cell)
    if len(steps) != width * height - len(walls):
        raise ValueError("Финиш делит поле на несвязанные части.")
    colours = [0, 0]
    for x, y in steps:
        colours[(x + y) % 2] += 1
    colour = sum(first) % 2
    result = []
    for x, y in goal:
        for cell in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if cell in steps and cell != first:
                # Ещё два шага: со старта и в сам финиш.
                low = steps[cell] + 2
                high = _longest(steps[cell], colours[colour], colours[1 - colour]) + 2
                result.append(Entrance(cell, (x, y), low, high))
    if not result:
        raise ValueError("В финиш неоткуда войти: увеличьте поле или уменьшите финиш.")
    return result


def generate_micromouse(
    width: int = 16,
    height: int = 16,
    finish: Cell = (7, 7),
    finish_size: tuple[int, int] = (2, 2),
    length: int | None = None,
    defeat_hand: bool = True,
    rules: str = "classic",
    rng: random.Random | None = None,
    time_limit: float = 8.0,
    loops: int = 0,
    straights: int = 0,
    straight_length: int = 8,
) -> Maze:
    """Лабиринт по правилам micromouse.

    Старт в левом нижнем углу, у него три стены и выход вверх. Финиш - открытая
    область с одним входом. Каждый столбик вне финиша касается хотя бы одной стены:
    стены идеального лабиринта образуют связное дерево, проходящее через все столбики.

    length - число шагов от старта до первой ячейки финиша. С defeat_hand до финиша
    нельзя дойти по правилу правой или левой руки.

    loops - число обходных путей; с defeat_hand их не меньше одного. Обходы длиннее
    основного пути. straights - сколько прямых от straight_length ячеек должно быть
    самое меньшее; хотя бы одна из них лежит на основном пути.
    """
    rng = rng or random.Random()
    entrances = micromouse_entrances(width, height, finish, finish_size)
    start, first = (0, height - 1), (0, height - 2)
    if defeat_hand:
        (x, y), (w, h) = finish, finish_size
        if x < 1 or y < 1 or x + w >= width or y + h >= height:
            raise ValueError(
                "Финиш касается внешней стены, поэтому правило руки всегда к нему приводит. "
                "Отодвиньте финиш или снимите флажок."
            )
        if start in rectangle((x - 1, y - 1), (w + 2, h + 2)):
            raise ValueError("Финиш слишком близко к старту, кольцевой проход не помещается.")
    if loops < 0 or straights < 0:
        raise ValueError("Число обходов и прямых не может быть отрицательным.")
    if straights and not MIN_STRAIGHT <= straight_length <= max(width, height):
        raise ValueError(
            f"Длина прямой должна быть от {MIN_STRAIGHT} до {max(width, height)} ячеек."
        )
    if length is not None:
        suitable = [entrance for entrance in entrances if entrance.allows(length)]
        if not suitable:
            low = min(entrance.low for entrance in entrances)
            high = max(entrance.high for entrance in entrances)
            if low <= length <= high:
                raise LengthError(f"Для этого финиша подойдёт {length - 1} или {length + 1}.")
            raise LengthError(f"Для этого поля длина может быть от {low} до {high}.")
        entrances = suitable

    closed = {start, *rectangle(finish, finish_size)}
    deadline = time.monotonic() + time_limit
    while True:
        entrance = rng.choice(entrances)
        maze = Maze(width, height)
        maze.start, maze.finish, maze.finish_size = start, finish, finish_size
        maze.rules = rules
        path: list[Cell] | None = [first]
        corridors: list[list[Cell]] = []
        if length is not None or straights:
            inner_length = None if length is None else length - 2
            path, corridors = _path_with_straights(
                maze,
                closed,
                first,
                entrance.outside,
                inner_length,
                straights,
                straight_length,
                rng,
                min(deadline, time.monotonic() + time_limit / 3),  # хватит и на другие входы
            )
        if path is not None:
            for a, b in zip(path, path[1:]):
                maze.set_wall(a, b, False)
            corridor = 1.0 if len(path) == 1 else CORRIDOR
            _grow_branches(maze, path, rng, corridor, closed, corridors)
            maze.set_wall(start, first, False)
            maze.set_wall(entrance.outside, entrance.inside, False)
            maze.open_goal()
            # Заложенный путь должен остаться кратчайшим, случайный может и сократиться.
            fixed = None if len(path) == 1 else len(path) + 1
            if (
                (not defeat_hand or _detach_island(maze, fixed))
                and _add_loops(maze, loops, rng, straights, straight_length)
                and count_straights(maze, straight_length) >= straights
            ):
                return maze
        if time.monotonic() > deadline:
            wishes = []
            if length is not None:
                wishes.append(f"путь из {length} шагов")
            if loops:
                wishes.append(f"обходов: {loops}")
            if straights:
                wishes.append(f"прямых от {straight_length} ячеек: {straights}")
            detail = f" ({', '.join(wishes)})" if wishes else ""
            raise LengthError(
                f"Не удалось построить такой лабиринт{detail}. "
                "Уменьшите одно из значений или увеличьте поле."
            )


# --- прямые и обходы -------------------------------------------------------


def _path_with_straights(
    maze: Maze,
    closed: set[Cell],
    first: Cell,
    last: Cell,
    length: int | None,
    straights: int,
    straight_length: int,
    rng: random.Random,
    deadline: float,
) -> tuple[list[Cell] | None, list[list[Cell]]]:
    """Путь от first до last с прямыми и ещё не использованные прямые вне его.

    Без length длина берётся как у случайного лабиринта. Путь None - не получилось.
    """
    width, height = maze.width, maze.height
    if not straights:
        return _fixed_path(width, height, length, first, last, rng, deadline, closed), []
    target = length
    if target is None:
        sample = Maze(width, height)
        sample.start, sample.finish = first, last
        _grow_branches(sample, [first], rng, 1.0, closed)
        target = len(sample.solve()) - 1
    # Сколько прямых пустить по пути: остальные будут в стороне.
    most = min(straights, max(1, int(target * 0.8) // (straight_length - 1)))
    on_path = rng.randint(1, most)
    route = _route_through(
        width, height, closed, first, last, on_path, straight_length, rng
    )
    if route is None:
        return None, []
    path, frozen = route
    if length is None:
        target = max(target, len(path) - 1)
    if len(path) - 1 > target:
        return None, []
    path = _stretch(width, height, path, target, rng, deadline, closed, frozen)
    if path is None:
        return None, []
    aside = []
    used = closed | set(path)
    for _ in range(straights - on_path):
        lines = _free_lines(width, height, straight_length, used)
        if not lines:
            return None, []
        aside.append(rng.choice(lines))
        used |= set(aside[-1])
    return path, aside


def _route_through(
    width: int,
    height: int,
    closed: set[Cell],
    first: Cell,
    last: Cell,
    count: int,
    straight_length: int,
    rng: random.Random,
) -> tuple[list[Cell], set[Cell]] | None:
    """Короткий путь через count случайных прямых и множество ячеек этих прямых."""
    lines: list[list[Cell]] = []
    used = closed | {last}
    for _ in range(count):
        options = _free_lines(width, height, straight_length, used)
        if not options:
            return None
        line = rng.choice(options)
        lines.append(line if rng.random() < 0.5 else line[::-1])
        used |= set(line)
    path = [first]
    for line in [*lines, [last]]:
        blocked = (used | set(path)) - {path[-1], line[0]}
        leg = _shortest_path(width, height, path[-1], line[0], rng, blocked)
        if leg is None or len(set(leg) & set(line)) > 1:
            return None
        path += leg[1:] + line[1:]
    if len(set(path)) != len(path):
        return None
    return path, {cell for line in lines for cell in line}


def _free_lines(width: int, height: int, length: int, used: set[Cell]) -> list[list[Cell]]:
    """Все отрезки из length ячеек, не задевающие used."""
    lines = []
    for y in range(height):
        for x in range(width):
            for dx, dy in ((1, 0), (0, 1)):
                if x + dx * (length - 1) < width and y + dy * (length - 1) < height:
                    line = [(x + dx * i, y + dy * i) for i in range(length)]
                    if used.isdisjoint(line):
                        lines.append(line)
    return lines


def _add_loops(
    maze: Maze, count: int, rng: random.Random, straights: int, straight_length: int
) -> bool:
    """Убирает стены, пока обходных путей не станет count. False - не получилось.

    Кратчайший путь остаётся прежним и единственным кратчайшим, а правила micromouse
    соблюдаются.
    Удаление стен не соединяет остров вокруг финиша с внешней границей, поэтому и
    защита от правила руки сохраняется.
    """
    missing = count - loop_count(maze)
    if missing <= 0:
        return True
    shortest = len(maze.solve()) - 1
    special = {maze.start, *maze.goal_cells()}
    walls = [
        (cell, other)
        for y in range(maze.height)
        for x in range(maze.width)
        for cell, other in (((x, y), (x + 1, y)), ((x, y), (x, y + 1)))
        if maze.contains(other)
        and cell not in special
        and other not in special
        and maze.has_wall(cell, other)
    ]
    rng.shuffle(walls)
    # Сначала стены между ветками, отходящими от разных мест пути: такой проход
    # даёт другой маршрут до финиша, а не кольцо внутри тупика.
    origin = _branch_origins(maze)
    walls.sort(key=lambda wall: origin[wall[0]] == origin[wall[1]])
    to_finish, from_start = maze.distances(), maze.distances(maze.start)
    for a, b in walls:
        if min(from_start[a] + to_finish[b], from_start[b] + to_finish[a]) + 1 <= shortest:
            continue
        maze.set_wall(a, b, False)
        if any(_is_lonely(maze, post) for post in _posts_beside(a, b)) or (
            straights and count_straights(maze, straight_length) < straights
        ):
            maze.set_wall(a, b, True)
            continue
        missing -= 1
        if not missing:
            return True
        to_finish, from_start = maze.distances(), maze.distances(maze.start)
    return False


def _branch_origins(maze: Maze) -> dict[Cell, Cell]:
    """Для каждой ячейки - ячейка кратчайшего пути, от которой к ней отходит ветка."""
    path = maze.solve()
    origin = {cell: cell for cell in [*path, *maze.goal_cells()]}
    queue = deque(origin)
    while queue:
        cell = queue.popleft()
        for other in maze.open_neighbours(cell):
            if other not in origin:
                origin[other] = origin[cell]
                queue.append(other)
    return origin


def _posts_beside(a: Cell, b: Cell) -> tuple[Cell, Cell]:
    """Столбики на концах стены между соседними ячейками."""
    x, y = max(a, b)
    return ((x, y), (x, y + 1)) if a[1] == b[1] else ((x, y), (x + 1, y))


def _is_lonely(maze: Maze, post: Cell) -> bool:
    """Стоит ли внутренний столбик без единой стены."""
    x, y = post
    if x in (0, maze.width) or y in (0, maze.height):
        return False
    return not (
        maze.bottom[y - 1][x - 1]
        or maze.bottom[y - 1][x]
        or maze.right[y - 1][x - 1]
        or maze.right[y][x - 1]
    )


# --- диапазон длин ---------------------------------------------------------


def lengths_in_range(bounds: list[tuple[int, int]], low: int, high: int) -> list[int]:
    """Длины от low до high, возможные хотя бы для одной пары границ.

    В каждой паре (наименьшая, наибольшая) подходят длины через одну: чётность пути
    задана положением старта и финиша.
    """
    lengths = {
        length
        for least, most in bounds
        for length in range(least, min(most, high) + 1, 2)
        if length >= low
    }
    if not lengths:
        least, most = min(a for a, _ in bounds), max(b for _, b in bounds)
        kind = ""
        if len({a % 2 for a, _ in bounds}) == 1:
            kind = "нечётная, " if least % 2 else "чётная, "
        wanted = f"{low}" if low == high else f"от {low} до {high}"
        raise LengthError(
            f"Путь длиной {wanted} построить нельзя. Возможная длина: {kind}от {least} до {most}."
        )
    return sorted(lengths)


def generate_in_range(
    lengths: list[int],
    build: Callable[[int, float], Maze],
    rng: random.Random | None = None,
    time_limit: float = 8.0,
) -> Maze:
    """Лабиринт со случайной длиной пути из lengths.

    build получает длину и время на попытку. Если длина не получилась, пробуются
    меньшие, затем снова любые: одни пожелания мешают длинным путям, другие коротким.
    """
    rng = rng or random.Random()
    if len(lengths) == 1:
        return build(lengths[0], time_limit)
    deadline = time.monotonic() + time_limit
    options = lengths
    while True:
        length = rng.choice(options)
        left = deadline - time.monotonic()
        try:
            return build(length, max(0.1, min(left, time_limit / 6)))
        except LengthError:
            if time.monotonic() > deadline:
                raise LengthError(
                    f"Не удалось построить лабиринт с путём от {lengths[0]} до {lengths[-1]} "
                    "шагов и остальными настройками. Расширьте диапазон или смягчите их."
                ) from None
            options = [n for n in options if n < length] or lengths


# --- проверки ------------------------------------------------------------


def _distance(a: Cell, b: Cell) -> int:
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def _place_endpoints(maze: Maze, start: Cell, finish: Cell) -> None:
    if not (maze.contains(start) and maze.contains(finish)):
        raise ValueError("Старт и финиш должны быть внутри лабиринта")
    if start == finish:
        raise ValueError("Старт и финиш должны быть в разных ячейках")
    maze.start, maze.finish = start, finish


def _check_length(width: int, height: int, length: int, start: Cell, finish: Cell) -> None:
    low, high = length_bounds(width, height, start, finish)
    if not low <= length <= high:
        raise LengthError(f"Для этих старта и финиша длина может быть от {low} до {high}.")
    if (length - low) % 2:
        kind = "нечётной" if low % 2 else "чётной"
        raise LengthError(
            f"Для этих старта и финиша длина может быть только {kind}: "
            f"например, {length - 1} или {length + 1}."
        )


def _centers_for_length(
    width: int, height: int, length: int, start: Cell, options: list[Cell]
) -> list[Cell]:
    """Центральные ячейки, до которых возможен путь такой длины."""
    suitable = []
    for cell in options:
        try:
            _check_length(width, height, length, start, cell)
        except LengthError as problem:
            error = problem
        else:
            suitable.append(cell)
    if not suitable:
        raise error
    return suitable


# --- остров стен вокруг финиша -------------------------------------------


def _detach_island(maze: Maze, length: int | None) -> bool:
    """Убирает стену, отделяя от границы остров, внутри которого лежит финиш.

    Лабиринт должен быть идеальным, а финиш - областью с одним входом не у границы. Тогда стены
    образуют дерево с корнем в границе, и остров - это поддерево. Возвращает False,
    если стены, сохраняющей длину пути (и оставляющей старт вне острова), нет.
    """
    width, height = maze.width, maze.height
    # Узлы дерева - углы ячеек, рёбра - стены. Обходим от границы внутрь.
    parent: dict[Cell, Cell | None] = {
        (x, y): None
        for y in range(height + 1)
        for x in range(width + 1)
        if x in (0, width) or y in (0, height)
    }
    stack = list(parent)
    while stack:
        x, y = node = stack.pop()
        for target in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            # Новые узлы лежат строго внутри поля, а все граничные уже есть в parent.
            if not (0 < target[0] < width and 0 < target[1] < height):
                continue
            if target not in parent and maze.has_wall(*_cells_beside(node, target)):
                parent[target] = node
                stack.append(target)

    def chain(node: Cell) -> list[Cell]:
        nodes = []
        while parent[node] is not None:
            nodes.append(node)
            node = parent[node]
        return nodes

    def corners(cell: Cell) -> list[Cell]:
        x, y = cell
        return [(x, y), (x + 1, y), (x, y + 1), (x + 1, y + 1)]

    outside = {node for corner in corners(maze.start) for node in chain(corner)}
    # Все столбики по краю финиша должны остаться на острове.
    x, y = maze.finish
    w, h = maze.finish_size
    rim = [
        node
        for node in rectangle(maze.finish, (w + 1, h + 1))
        if node[0] in (x, x + w) or node[1] in (y, y + h)
    ]
    first, *others = map(chain, rim)
    roots = [n for n in first if n not in outside and all(n in other for other in others)]

    to_finish = maze.distances()
    from_start = maze.distances(maze.start)
    current = to_finish[maze.start]
    best = None
    for node in roots:  # от финиша к границе: последние острова самые большие
        a, b = _cells_beside(node, parent[node])
        around = 1 + min(from_start[a] + to_finish[b], from_start[b] + to_finish[a])
        shortest = min(current, around)
        # При заданной длине обход должен быть длиннее, чтобы путь остался единственным.
        if (length is None or around > length) and (best is None or shortest >= best[0]):
            best = shortest, a, b
    if best is None:
        return False
    maze.set_wall(best[1], best[2], False)
    return True


def _cells_beside(a: Cell, b: Cell) -> tuple[Cell, Cell]:
    """Две ячейки по сторонам стены между соседними узлами a и b."""
    x, y = min(a, b)
    if a[0] == b[0]:
        return (x - 1, y), (x, y)
    return (x, y - 1), (x, y)


# --- ветки ---------------------------------------------------------------


def _grow_branches(
    maze: Maze,
    seeds: list[Cell],
    rng: random.Random,
    corridor: float,
    closed: set[Cell] | None = None,
    corridors: list[list[Cell]] | None = None,
) -> None:
    """Присоединяет к seeds все остальные ячейки, кроме closed, не создавая циклов.

    corridors - готовые проходы вне seeds: они открываются и присоединяются целиком.
    """
    whole = {cell: line for line in corridors or [] for cell in line}
    for line in corridors or []:
        for a, b in zip(line, line[1:]):
            maze.set_wall(a, b, False)
    visited = set(seeds) | (closed or set())
    active = list(seeds)
    rng.shuffle(active)
    while active:
        index = -1 if rng.random() < corridor else rng.randrange(len(active))
        x, y = cell = active[index]
        options = [
            other
            for other in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1))
            if other not in visited and maze.contains(other)
        ]
        if options:
            chosen = rng.choice(options)
            maze.set_wall(cell, chosen, False)
            added = whole.get(chosen, [chosen])
            visited.update(added)
            active.extend(added)
        else:
            active[index] = active[-1]
            active.pop()


# --- путь между заданными ячейками ---------------------------------------


def _fixed_path(
    width: int,
    height: int,
    length: int,
    start: Cell,
    finish: Cell,
    rng: random.Random,
    deadline: float,
    closed: set[Cell] | None = None,
) -> list[Cell] | None:
    """Путь ровно из length шагов в обход closed.

    None, если за отведённое время не нашёлся.
    """
    closed = closed or set()
    while True:
        path = _initial_path(width, height, length, start, finish, rng, closed)
        result = _stretch(width, height, path, length, rng, deadline, closed)
        if result is not None or time.monotonic() > deadline:
            return result


def _initial_path(
    width: int,
    height: int,
    length: int,
    start: Cell,
    finish: Cell,
    rng: random.Random,
    closed: set[Cell],
) -> list[Cell]:
    """Самый длинный из нескольких случайных путей, не превышающих length."""
    best = _shortest_path(width, height, start, finish, rng, closed)
    assert best is not None  # closed не разделяет поле, это проверено раньше
    for _ in range(8):
        maze = Maze(width, height)
        maze.start, maze.finish = start, finish
        _grow_branches(maze, [start], rng, 1.0, closed)
        path = maze.solve()
        if path is not None and len(best) < len(path) <= length + 1:
            best = path
    return best


def _shortest_path(
    width: int, height: int, start: Cell, finish: Cell, rng: random.Random, closed: set[Cell]
) -> list[Cell] | None:
    """Случайный кратчайший путь по полю без стен в обход closed, если он есть."""
    steps = {finish: 0}
    queue = deque([finish])
    while start not in steps:
        if not queue:
            return None
        x, y = queue.popleft()
        for cell in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            inside = 0 <= cell[0] < width and 0 <= cell[1] < height
            if inside and cell not in steps and cell not in closed:
                steps[cell] = steps[x, y] + 1
                queue.append(cell)
    path = [start]
    while path[-1] != finish:
        x, y = path[-1]
        around = ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1))
        path.append(rng.choice([c for c in around if steps.get(c) == steps[x, y] - 1]))
    return path


def _stretch(
    width: int,
    height: int,
    path: list[Cell],
    length: int,
    rng: random.Random,
    deadline: float,
    closed: set[Cell],
    frozen: set[Cell] | None = None,
) -> list[Cell] | None:
    """Удлиняет путь до length шагов локальными перестройками (алгоритм BFACF).

    Случайное звено пути сдвигается вбок на одну ячейку. В зависимости от соседних
    звеньев путь удлиняется на 2, меняет форму или укорачивается на 2. Последнее
    разрешено изредка, чтобы выбираться из тупиковых конфигураций.

    Когда свободных ячеек остаётся мало, случайное звено почти никогда не попадает
    рядом с ними. Поэтому дальше выбираются сами свободные ячейки: они "блуждают"
    по полю и заполняются, встретившись парой.

    Участки пути из ячеек frozen не меняются.
    """
    # Поле с рамкой: ячейка (x, y) имеет номер (y + 1) * stride + x + 1.
    stride = width + 2
    blocked, free, end = -3, -2, -1
    after = [blocked] * (stride * (height + 2))
    before = after[:]
    for y in range(height):
        for x in range(width):
            if (x, y) not in closed:
                after[(y + 1) * stride + x + 1] = free
    cells = [(y + 1) * stride + x + 1 for x, y in path]
    for a, b in zip([end] + cells, cells + [end]):
        if a != end:
            after[a] = b
        if b != end:
            before[b] = a
    holes = [cell for cell, state in enumerate(after) if state == free]
    # Место каждой ячейки в её списке: cells (путь) или holes (свободные).
    slot = {cell: i for group in (cells, holes) for i, cell in enumerate(group)}

    def move(cell: int, source: list[int], target: list[int]) -> None:
        index, last = slot[cell], source.pop()
        if last != cell:
            source[index] = last
            slot[last] = index
        slot[cell] = len(target)
        target.append(cell)

    def add(cell: int) -> None:
        move(cell, holes, cells)

    def remove(cell: int) -> None:
        after[cell] = free
        move(cell, cells, holes)

    def link(*chain: int) -> None:
        for a, b in zip(chain, chain[1:]):
            after[a] = b
            before[b] = a

    fixed = {(y + 1) * stride + x + 1 for x, y in frozen or ()}
    first = cells[0]
    few_holes = 0.3 * width * height
    sides = (1, -1, stride, -stride)
    attempts = 0
    # После стольких неудач подряд выгоднее начать с другого пути.
    patience = 400 * width * height + 20_000
    while len(cells) <= length:
        attempts += 1
        if attempts > patience or (attempts % 1024 == 0 and time.monotonic() > deadline):
            return None
        if len(holes) < few_holes and rng.random() < 0.98:
            hole = holes[int(rng.random() * len(holes))]
            side = sides[int(rng.random() * 4)]
            a = hole - side
            if after[a] in (free, blocked):
                continue
            if rng.random() < 0.5:
                a = before[a]
                if a == end:
                    continue
            b = after[a]
            if b == end or abs(b - a) == abs(side):
                continue
        else:
            a = cells[int(rng.random() * len(cells))]
            b = after[a]
            if b == end:
                continue
            side = stride if abs(b - a) == 1 else 1
            if rng.random() < 0.5:
                side = -side
        a2, b2 = a + side, b + side
        a2_free, b2_free = after[a2] == free, after[b2] == free
        if fixed and (a in fixed or b in fixed):
            # Нельзя раздвинуть звено прямой и убрать её ячейку. Раздвинуть звено,
            # которое только касается прямой, можно.
            if not (a2_free and b2_free) or (a in fixed and b in fixed):
                continue
        if a2_free and b2_free:
            link(a, a2, b2, b)
            add(a2)
            add(b2)
        elif b2_free and a != first and before[a] == a2:
            link(a2, b2, b)
            remove(a)
            add(b2)
        elif a2_free and after[b] == b2:
            link(a, a2, b2)
            remove(b)
            add(a2)
        elif a != first and before[a] == a2 and after[b] == b2 and rng.random() < 0.05:
            link(a2, b2)
            remove(a)
            remove(b)

    result = []
    cell = first
    while cell != end:
        result.append((cell % stride - 1, cell // stride - 1))
        cell = after[cell]
    return result


# --- путь со свободными концами ------------------------------------------


def _free_path(
    width: int, height: int, length: int, rng: random.Random, deadline: float
) -> list[Cell]:
    """Путь ровно из length шагов со случайными концами. Находится всегда."""
    # Почти заполненное поле перестройками собирать долго, поэтому длинный путь
    # вырезаем из обхода всех ячеек.
    if length <= 0.85 * width * height:
        cells = [(x, y) for y in range(height) for x in range(width)]
        soft_deadline = min(deadline, time.monotonic() + 2.0)
        for _ in range(5):
            start = rng.choice(cells)
            options = []
            for cell in cells:
                low, high = length_bounds(width, height, start, cell)
                if cell != start and low <= length <= high and (length - low) % 2 == 0:
                    options.append(cell)
            if not options:
                continue
            finish = rng.choice(options)
            path = _initial_path(width, height, length, start, finish, rng, set())
            result = _stretch(width, height, path, length, rng, soft_deadline, set())
            if result is not None:
                return result
    tour = _full_tour(width, height, rng, min(deadline, time.monotonic() + 2.0))
    offset = rng.randrange(len(tour) - length)
    path = tour[offset : offset + length + 1]
    return path if rng.random() < 0.5 else path[::-1]


def _full_tour(width: int, height: int, rng: random.Random, deadline: float) -> list[Cell]:
    """Случайный путь через все ячейки: "змейка", перемешанная ходами backbite."""
    tour = [
        (x, y) for y in range(height) for x in (range(width) if y % 2 == 0 else range(width)[::-1])
    ]
    count = len(tour)
    position = {cell: i for i, cell in enumerate(tour)}
    for step in range(10 * count):
        if step % 64 == 0 and time.monotonic() > deadline:
            break
        at_end = rng.random() < 0.5
        x, y = tour[-1] if at_end else tour[0]
        dx, dy = rng.choice(((1, 0), (-1, 0), (0, 1), (0, -1)))
        index = position.get((x + dx, y + dy))
        if index is None:
            continue
        # Соединяем конец с соседом и разрываем лишнее звено, разворачивая хвост.
        low, high = (index + 1, count) if at_end else (0, index)
        tour[low:high] = tour[low:high][::-1]
        for i in range(low, high):
            position[tour[i]] = i
    return tour
