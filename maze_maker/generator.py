"""Генерация лабиринтов, в том числе с точно заданной длиной пути.

Созданные лабиринты "идеальные": между любыми двумя ячейками есть ровно один
путь. Длина пути - число шагов (переходов между соседними ячейками).

Лабиринт заданной длины строится так: сначала прокладывается путь без
самопересечений нужной длины, затем к нему подвешиваются тупиковые ветки,
заполняющие остальные ячейки. Ветки не создают циклов, поэтому путь остаётся
единственным и его длина точно равна заданной.

Исключение - generate_central: там намеренно есть один кольцевой проход.
"""

from __future__ import annotations

import random
import time

from .model import Cell, Maze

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
    if shortest % 2:
        return shortest, 2 * min(light, dark) - 1
    same, other = (light, dark) if sum(start) % 2 == 0 else (dark, light)
    return shortest, 2 * min(same - 1, other)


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

    Лабиринт должен быть идеальным, а финиш - тупиком не у границы. Тогда стены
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
    first, *others = (chain(corner) for corner in corners(maze.finish))
    roots = [n for n in first if n not in outside and all(n in other for other in others)]

    to_finish = maze.distances()
    from_start = maze.distances(maze.start)
    current = to_finish[maze.start]
    best = None
    for node in roots:  # от финиша к границе: последние острова самые большие
        a, b = _cells_beside(node, parent[node])
        shortest = min(
            current, from_start[a] + 1 + to_finish[b], from_start[b] + 1 + to_finish[a]
        )
        if (length is None or shortest == length) and (best is None or shortest >= best[0]):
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
) -> None:
    """Присоединяет к seeds все остальные ячейки, кроме closed, не создавая циклов."""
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
            visited.add(chosen)
            active.append(chosen)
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
) -> list[Cell] | None:
    """Путь ровно из length шагов или None, если за отведённое время не нашёлся."""
    while True:
        path = _initial_path(width, height, length, start, finish, rng)
        result = _stretch(width, height, path, length, rng, deadline)
        if result is not None or time.monotonic() > deadline:
            return result


def _initial_path(
    width: int, height: int, length: int, start: Cell, finish: Cell, rng: random.Random
) -> list[Cell]:
    """Самый длинный из нескольких случайных путей, не превышающих length."""
    dx, dy = finish[0] - start[0], finish[1] - start[1]
    steps = [(1 if dx > 0 else -1, 0)] * abs(dx) + [(0, 1 if dy > 0 else -1)] * abs(dy)
    rng.shuffle(steps)
    best = [start]
    for sx, sy in steps:
        best.append((best[-1][0] + sx, best[-1][1] + sy))
    for _ in range(8):
        path = generate(width, height, start, finish, rng).solve()
        if path is not None and len(best) < len(path) <= length + 1:
            best = path
    return best


def _stretch(
    width: int,
    height: int,
    path: list[Cell],
    length: int,
    rng: random.Random,
    deadline: float,
) -> list[Cell] | None:
    """Удлиняет путь до length шагов локальными перестройками (алгоритм BFACF).

    Случайное звено пути сдвигается вбок на одну ячейку. В зависимости от соседних
    звеньев путь удлиняется на 2, меняет форму или укорачивается на 2. Последнее
    разрешено изредка, чтобы выбираться из тупиковых конфигураций.

    Когда свободных ячеек остаётся мало, случайное звено почти никогда не попадает
    рядом с ними. Поэтому дальше выбираются сами свободные ячейки: они "блуждают"
    по полю и заполняются, встретившись парой.
    """
    # Поле с рамкой: ячейка (x, y) имеет номер (y + 1) * stride + x + 1.
    stride = width + 2
    blocked, free, end = -3, -2, -1
    after = [blocked] * (stride * (height + 2))
    before = after[:]
    for y in range(height):
        for x in range(width):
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
            path = _initial_path(width, height, length, start, finish, rng)
            result = _stretch(width, height, path, length, rng, soft_deadline)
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
