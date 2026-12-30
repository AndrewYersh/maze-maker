import random

import pytest

from maze_maker.generator import (
    LengthError,
    centers,
    generate,
    generate_central,
    generate_in_range,
    generate_with_length,
    length_bounds,
    lengths_in_range,
)
from maze_maker.model import Maze


def assert_perfect(maze: Maze) -> None:
    """Все ячейки связаны, циклов нет."""
    cells = maze.width * maze.height
    passages = sum(row.count(False) for row in maze.right + maze.bottom)
    assert passages == cells - 1
    seen, stack = {(0, 0)}, [(0, 0)]
    while stack:
        for cell in maze.open_neighbours(stack.pop()):
            if cell not in seen:
                seen.add(cell)
                stack.append(cell)
    assert len(seen) == cells


@pytest.mark.parametrize("size", [(2, 2), (2, 9), (13, 7), (40, 40)])
def test_generate(size):
    maze = generate(*size, rng=random.Random(1))
    assert (maze.width, maze.height) == size
    assert_perfect(maze)


def test_generate_is_random():
    assert generate(10, 10) != generate(10, 10)


def test_every_possible_length_between_corners():
    low, high = length_bounds(8, 7, (0, 0), (7, 6))
    for length in range(low, high + 1, 2):
        maze = generate_with_length(8, 7, length, (0, 0), (7, 6), random.Random(length))
        assert (maze.start, maze.finish) == ((0, 0), (7, 6))
        assert len(maze.solve()) - 1 == length
        assert_perfect(maze)


def test_every_possible_length_with_free_endpoints():
    for length in range(1, 6 * 5):
        maze = generate_with_length(6, 5, length, rng=random.Random(length))
        assert len(maze.solve()) - 1 == length
        assert_perfect(maze)


def test_custom_endpoints():
    maze = generate_with_length(20, 15, 131, (4, 5), (10, 6), random.Random(3))
    assert (maze.start, maze.finish) == ((4, 5), (10, 6))
    assert len(maze.solve()) - 1 == 131


def test_nearly_full_large_maze():
    maze = generate_with_length(40, 40, 1560, (0, 0), (39, 39), random.Random(1))
    assert len(maze.solve()) - 1 == 1560
    assert_perfect(maze)


@pytest.mark.parametrize(
    ("length", "message"),
    [(16, "от 18 до 98"), (100, "от 18 до 98"), (31, "чётной: например, 30 или 32")],
)
def test_impossible_length_is_explained(length, message):
    with pytest.raises(LengthError, match=message):
        generate_with_length(10, 10, length, (0, 0), (9, 9))


@pytest.mark.parametrize("length", [0, 100])
def test_impossible_length_with_free_endpoints(length):
    with pytest.raises(LengthError, match="от 1 до 99"):
        generate_with_length(10, 10, length)


def test_unreachable_length_fails_within_time_limit():
    # Из середины полосы шириной 2 нельзя обойти обе её стороны.
    with pytest.raises(LengthError, match="Не удалось"):
        generate_with_length(9, 2, 17, (4, 0), (4, 1), random.Random(1), time_limit=0.3)


def assert_central(maze: Maze) -> None:
    cells = maze.width * maze.height
    assert maze.finish in centers(maze.width, maze.height)
    assert not maze.solvable_by_wall_following()
    assert len(maze.distances()) == cells  # все ячейки доступны
    passages = sum(row.count(False) for row in maze.right + maze.bottom)
    assert passages == cells  # ровно один кольцевой проход


def test_centers():
    assert centers(5, 5) == [(2, 2)]
    assert centers(4, 5) == [(1, 2), (2, 2)]
    assert len(centers(20, 20)) == 4


@pytest.mark.parametrize("size", [(3, 4), (4, 4), (5, 5), (3, 20), (17, 10), (40, 40)])
def test_central_maze_defeats_wall_following(size):
    for seed in range(10):
        assert_central(generate_central(*size, rng=random.Random(seed)))


def test_central_maze_from_any_allowed_start():
    for x in range(7):
        for y in range(7):
            if max(abs(x - 3), abs(y - 3)) >= 2:
                maze = generate_central(7, 7, start=(x, y), rng=random.Random(x * 7 + y))
                assert maze.start == (x, y)
                assert_central(maze)


@pytest.mark.parametrize("length", [18, 19, 60, 61, 150, 200])
def test_central_maze_with_length(length):
    maze = generate_central(20, 20, length, rng=random.Random(length))
    assert len(maze.solve()) - 1 == length
    assert_central(maze)


@pytest.mark.parametrize(("size", "start"), [((3, 3), (0, 0)), ((2, 9), (0, 0)), ((9, 9), (3, 4))])
def test_central_maze_without_room_for_ring(size, start):
    with pytest.raises(ValueError, match="слишком близко"):
        generate_central(*size, start=start)


def test_central_maze_with_impossible_length():
    with pytest.raises(LengthError, match="только чётной"):
        generate_central(9, 9, 21)
    with pytest.raises(LengthError, match="Не удалось"):
        generate_central(9, 9, 78, time_limit=0.3)


def test_length_bounds_match_brute_force():
    """Верхняя граница не занижена ни для одной пары ячеек поля 3x3 и 4x3."""
    for width, height in ((3, 3), (4, 3)):
        cells = [(x, y) for x in range(width) for y in range(height)]
        longest: dict = {}

        def walk(path):
            key = (path[0], path[-1])
            longest[key] = max(longest.get(key, 0), len(path) - 1)
            x, y = path[-1]
            for cell in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if cell in cells and cell not in path:
                    walk([*path, cell])

        for cell in cells:
            walk([cell])
        for (start, finish), length in longest.items():
            if start != finish:
                low, high = length_bounds(width, height, start, finish)
                assert low <= length <= high
                assert (length - low) % 2 == (high - low) % 2 == 0


def test_lengths_in_range():
    assert lengths_in_range([(10, 60)], 15, 21) == [16, 18, 20]
    assert lengths_in_range([(10, 60), (11, 59)], 1, 13) == [10, 11, 12, 13]
    with pytest.raises(LengthError, match="длиной 21 .* чётная, от 10 до 60"):
        lengths_in_range([(10, 60)], 21, 21)
    with pytest.raises(LengthError, match="от 70 до 90"):
        lengths_in_range([(10, 60)], 70, 90)


def test_generate_in_range_tries_other_lengths():
    tried = []

    def build(length, limit):
        tried.append(length)
        if length > 12:
            raise LengthError("не вышло")
        return length

    result = generate_in_range(list(range(10, 60)), build, random.Random(1))
    assert result <= 12
    assert tried == sorted(tried, reverse=True)  # после неудачи пробуются меньшие


def test_generate_in_range_gives_up_in_time():
    def build(length, limit):
        raise LengthError("не вышло")

    with pytest.raises(LengthError, match="от 10 до 19"):
        generate_in_range(list(range(10, 20)), build, random.Random(1), time_limit=0.05)
