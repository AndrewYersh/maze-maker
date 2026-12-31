import random

import pytest

from maze_maker import algorithms
from maze_maker.algorithms import KNOWN_MAP, ROBOT, TURN_COST
from maze_maker.generator import generate_micromouse
from maze_maker.model import Maze

ALL = ROBOT + KNOWN_MAP


def random_maze(seed):
    """Случайные стены: бывают и острова, и открытые площадки, и недоступный финиш."""
    rng = random.Random(seed)
    maze = Maze(rng.randint(2, 9), rng.randint(2, 9))
    density = rng.random() * 0.7
    for rows in (maze.right, maze.bottom):
        for row in rows:
            row[:] = [rng.random() < density for _ in row]
    cells = [(x, y) for x in range(maze.width) for y in range(maze.height)]
    maze.start, maze.finish = rng.sample(cells, 2)
    if maze.finish[0] < maze.width - 1 and maze.finish[1] < maze.height - 1 and rng.random() < 0.4:
        maze.finish_size = (2, 2)
        if maze.start in maze.goal_cells():
            maze.finish_size = (1, 1)
    return maze


MAZES = [random_maze(seed) for seed in range(300)]


def cost(path):
    moves = [(b[0] - a[0], b[1] - a[1]) for a, b in zip(path, path[1:])]
    return len(moves) + TURN_COST * sum(a != b for a, b in zip(moves, moves[1:]))


@pytest.mark.parametrize("algorithm", ALL, ids=lambda algorithm: algorithm.name)
def test_path_is_passable_and_ends_at_finish(algorithm):
    for maze in MAZES:
        before = maze.copy()
        run = algorithm.run(maze)
        assert maze == before
        goal = maze.goal_cells()
        for a, b in zip(run.path, run.path[1:]):
            assert b in maze.open_neighbours(a)
        if run.path:
            assert run.path[0] == maze.start
            assert (run.path[-1] in goal) == run.reached
            assert not set(run.path[:-1]) & set(goal)  # на финише останавливаются
        assert len(run.explored) == len(set(run.explored))
        if algorithm in KNOWN_MAP:
            assert set(run.path) <= set(run.explored)


@pytest.mark.parametrize("algorithm", ALL[2:], ids=lambda algorithm: algorithm.name)
def test_finish_is_found_whenever_possible(algorithm):
    results = {maze.solve() is not None for maze in MAZES}
    assert results == {True, False}  # проверяются оба случая
    for maze in MAZES:
        assert algorithm.run(maze).reached == (maze.solve() is not None)


def test_hand_rule_agrees_with_status_line():
    for maze in MAZES:
        reached = algorithms.right_hand(maze).reached or algorithms.left_hand(maze).reached
        assert reached == maze.solvable_by_wall_following()


def test_hand_rule_returns_to_start_in_protected_maze():
    maze = generate_micromouse(rng=random.Random(1))
    run = algorithms.right_hand(maze)
    assert not run.reached
    assert run.path[-1] == maze.start and run.path.count(maze.start) == 2


def test_shortest_and_fastest_paths():
    for maze in MAZES:
        path = maze.solve()
        if path is None:
            continue
        assert algorithms.breadth_first(maze).steps == len(path) - 1
        assert algorithms.a_star(maze).steps == len(path) - 1
        fastest = cost(algorithms.dijkstra(maze).path)
        assert all(fastest <= cost(a.run(maze).path) for a in ALL if a.run(maze).reached)


def test_dijkstra_prefers_fewer_turns():
    # Лесенка в 8 шагов с 7 поворотами или объезд на 2 шага длиннее, но с двумя.
    maze = Maze(6, 6)
    stairs = [(0, 1), (1, 1), (1, 2), (2, 2), (2, 3), (3, 3), (3, 4), (4, 4), (4, 5)]
    detour = [(0, 1), (0, 0), *((x, 0) for x in range(1, 6)), *((5, y) for y in range(1, 6)), (4, 5)]
    for path in (stairs, detour):
        for a, b in zip(path, path[1:]):
            maze.set_wall(a, b, False)
    maze.start, maze.finish = stairs[0], stairs[-1]
    assert algorithms.breadth_first(maze).path == stairs
    assert algorithms.dijkstra(maze).path == detour


def test_tremaux_uses_passage_at_most_twice():
    for maze in MAZES:
        path = algorithms.tremaux(maze).path
        passages = [frozenset(pair) for pair in zip(path, path[1:])]
        assert all(passages.count(passage) <= 2 for passage in set(passages))


def test_flood_fill_always_goes_where_finish_seems_nearest():
    """Сверка с простым расчётом, где расстояния каждый раз считаются заново."""
    for maze in MAZES:
        known = Maze(maze.width, maze.height, walls=False)
        known.finish, known.finish_size = maze.finish, maze.finish_size
        path = algorithms.flood_fill(maze).path
        for cell, following in zip(path, path[1:]):
            x, y = cell
            for other in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                if maze.contains(other) and maze.has_wall(cell, other):
                    known.set_wall(cell, other, True)
            distances = known.distances()
            assert distances[following] == distances[cell] - 1


def test_run_counts():
    run = algorithms.Run([(0, 0), (1, 0), (2, 0), (2, 1), (2, 0)], False)
    assert (run.steps, run.turns, run.seen) == (4, 2, 4)
