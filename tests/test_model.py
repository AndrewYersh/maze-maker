import pytest

from maze_maker.generator import generate
from maze_maker.history import History
from maze_maker.model import Maze


def test_new_maze_is_closed_and_has_no_path():
    assert Maze(3, 3).solve() is None


def test_solve_finds_shortest_path():
    maze = Maze(3, 3, walls=False)
    path = maze.solve()
    assert path[0] == (0, 0) and path[-1] == (2, 2)
    assert len(path) == 5


def test_distances_from_finish():
    maze = Maze(3, 2, walls=False)
    maze.set_wall((2, 0), (2, 1), True)  # финиш (2, 1) доступен только слева
    maze.set_wall((0, 0), (1, 0), True)
    maze.set_wall((0, 0), (0, 1), True)  # угол отрезан
    assert maze.distances() == {(2, 1): 0, (1, 1): 1, (0, 1): 2, (1, 0): 2, (2, 0): 3}
    assert maze.solve() is None
    maze.set_start((2, 0))
    assert maze.solve() == [(2, 0), (1, 0), (1, 1), (2, 1)]


def test_wall_following():
    assert generate(12, 12).solvable_by_wall_following()
    # Одинокая ячейка в середине открытого поля: вдоль границы до неё не дойти.
    maze = Maze(5, 5, walls=False)
    maze.set_finish((2, 2))
    maze.set_wall((2, 2), (1, 2), True)
    assert not maze.solvable_by_wall_following()
    # Стена до самой границы приводит руку к финишу.
    maze.set_wall((1, 1), (2, 1), True)
    maze.set_wall((1, 0), (2, 0), True)
    assert maze.solvable_by_wall_following()
    assert not Maze(3, 3).solvable_by_wall_following()


def test_walls_are_symmetric_and_block_passage():
    maze = Maze(2, 2, walls=False)
    maze.set_wall((1, 0), (0, 0), True)
    assert maze.has_wall((0, 0), (1, 0))
    assert maze.open_neighbours((0, 0)) == [(0, 1)]


@pytest.mark.parametrize("pair", [((0, 0), (-1, 0)), ((0, 0), (1, 1)), ((0, 0), (0, 0))])
def test_only_inner_walls_between_neighbours_can_change(pair):
    with pytest.raises(ValueError):
        Maze(2, 2).set_wall(*pair, False)


@pytest.mark.parametrize("size", [(1, 5), (5, 101)])
def test_size_limits(size):
    with pytest.raises(ValueError):
        Maze(*size)


def test_start_and_finish_swap_instead_of_overlapping():
    maze = Maze(3, 3)
    maze.set_start((2, 2))
    assert (maze.start, maze.finish) == ((2, 2), (0, 0))
    maze.set_finish((2, 2))
    assert (maze.start, maze.finish) == ((0, 0), (2, 2))


def test_goal_area():
    maze = Maze(6, 6)
    maze.finish, maze.finish_size = (2, 2), (2, 2)
    maze.set_finish((5, 5))  # не выходит за поле и открывается внутри
    assert maze.goal_cells() == [(4, 4), (5, 4), (4, 5), (5, 5)]
    assert not any(maze.has_wall(a, b) for a, b in maze.goal_inner_walls())
    with pytest.raises(ValueError):
        maze.set_start((5, 5))
    with pytest.raises(ValueError):
        maze.set_finish((0, 0))
    assert (maze.start, maze.finish) == ((0, 0), (4, 4))
    maze = Maze(6, 6, walls=False)
    maze.finish, maze.finish_size = (2, 2), (2, 2)
    assert maze.distances()[(3, 3)] == 0
    assert len(maze.solve()) - 1 == 4  # до ближайшей ячейки финиша


def test_reset_forgets_history():
    history = History(Maze(3, 3))
    history.replace(Maze(4, 4))
    history.reset(Maze(5, 5))
    assert not history.modified
    assert not history.undo() and not history.redo()


def test_undo_and_redo():
    history = History(Maze(3, 3))
    history.checkpoint()
    history.maze.set_wall((0, 0), (1, 0), False)
    assert history.modified
    assert history.undo()
    assert history.maze.has_wall((0, 0), (1, 0))
    assert not history.modified
    assert history.redo()
    assert not history.maze.has_wall((0, 0), (1, 0))
    assert not history.redo()


def test_new_change_clears_redo():
    history = History(Maze(3, 3))
    history.replace(Maze(4, 4))
    history.undo()
    history.replace(Maze(5, 5))
    assert not history.redo()
    assert history.maze.width == 5


def test_wall_counts():
    maze = Maze(4, 3)
    assert (maze.inner_walls, maze.outer_walls) == (3 * 3 + 4 * 2, 14)
    maze.set_wall((0, 0), (1, 0), False)
    maze.set_wall((2, 1), (2, 2), False)
    assert (maze.inner_walls, maze.outer_walls) == (15, 14)
