import random

import pytest

from maze_maker.generator import LengthError, generate, generate_micromouse
from maze_maker.model import Maze
from maze_maker.routes import count_straights, loop_count, straights
from maze_maker.rules import check, default_goal, default_routes


def test_loop_count():
    assert loop_count(generate(9, 7)) == 0
    assert loop_count(Maze(2, 2, walls=False)) == 1
    assert loop_count(Maze(4, 3, walls=False)) == 6  # по одному на каждый столбик
    maze = Maze(4, 4, walls=False)
    maze.finish, maze.finish_size = (2, 2), (2, 2)
    assert loop_count(maze) == 8  # кольцо внутри финиша не считается


def test_straights():
    maze = Maze(5, 3)
    for x in range(4):
        maze.set_wall((x, 1), (x + 1, 1), False)
    maze.set_wall((0, 0), (0, 1), False)
    assert sorted(map(len, straights(maze))) == [2, 5]
    assert count_straights(maze, 3) == 1
    maze.set_wall((1, 1), (2, 1), True)
    assert sorted(map(len, straights(maze))) == [2, 2, 3]


def make(size, seed, **options):
    rules = "small" if size <= 16 else "half"
    goal = default_goal(rules, size, size)
    return generate_micromouse(size, size, *goal, rules=rules, rng=random.Random(seed), **options)


@pytest.mark.parametrize("size", [6, 11, 16, 32])
@pytest.mark.parametrize("length", [None, "quarter"])
@pytest.mark.parametrize("defeat_hand", [True, False])
def test_requested_loops_and_straights(size, length, defeat_hand):
    if length:
        length = size * size // 4 // 2 * 2  # на этих полях подходят чётные длины
    loops, count, least = default_routes(size, size)
    for seed in range(5):
        maze = make(
            size,
            seed,
            length=length,
            defeat_hand=defeat_hand,
            loops=loops,
            straights=count,
            straight_length=least,
        )
        assert check(maze) == []
        assert loop_count(maze) == loops
        assert count_straights(maze, least) >= count
        path = maze.solve()
        assert length in (None, len(path) - 1)
        assert any(len(set(run) & set(path)) >= least for run in straights(maze))
        if defeat_hand:
            assert not maze.solvable_by_wall_following()


def test_shortest_path_stays_unique():
    """Число кратчайших путей считается заново, без доверия генератору."""
    for seed in range(10):
        maze = make(11, seed, length=40, loops=12, straights=2, straight_length=6)
        distances = maze.distances()
        ways = {cell: 1 for cell in maze.goal_cells()}
        for cell in sorted(distances, key=distances.get):
            if cell not in ways:
                ways[cell] = sum(
                    ways[other]
                    for other in maze.open_neighbours(cell)
                    if distances[other] == distances[cell] - 1
                )
        assert ways[maze.start] == 1


def test_protection_needs_at_least_one_loop():
    assert loop_count(make(11, 1, loops=0)) == 1
    assert loop_count(make(11, 1, loops=0, defeat_hand=False)) == 0


@pytest.mark.parametrize(
    "options",
    [
        {"loops": -1},
        {"straights": -1},
        {"straights": 1, "straight_length": 12},
        {"straights": 1, "straight_length": 2},
    ],
)
def test_wrong_settings(options):
    with pytest.raises(ValueError):
        make(11, 1, **options)


def test_impossible_wishes_are_explained():
    with pytest.raises(LengthError, match="обходов: 100"):
        make(11, 1, loops=100, time_limit=0.3)
    with pytest.raises(LengthError, match="прямых от 11 ячеек: 9"):
        make(11, 1, straights=9, straight_length=11, time_limit=0.3)
