import random

import pytest

from maze_maker.generator import LengthError, generate, generate_with_length, length_bounds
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
