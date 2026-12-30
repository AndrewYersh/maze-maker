import random

import pytest

from maze_maker.generator import (
    LengthError,
    generate,
    generate_micromouse,
    micromouse_entrances,
)
from maze_maker.rules import check, default_goal


def severe(maze):
    return [issue.text for issue in check(maze) if issue.severe]


@pytest.fixture
def maze():
    return generate_micromouse(rng=random.Random(2))


@pytest.mark.parametrize("defeat_hand", [True, False])
def test_classic_maze_follows_rules(defeat_hand):
    for seed in range(30):
        maze = generate_micromouse(defeat_hand=defeat_hand, rng=random.Random(seed))
        assert check(maze) == []
        assert maze.start == (0, 15)
        assert maze.open_neighbours(maze.start) == [(0, 14)]
        assert maze.goal_cells() == [(7, 7), (8, 7), (7, 8), (8, 8)]
        assert maze.solvable_by_wall_following() != defeat_hand
        assert len(maze.distances()) == 256


@pytest.mark.parametrize("length", [14, 15, 66, 101, 128])
def test_classic_maze_with_length(length):
    maze = generate_micromouse(length=length, rng=random.Random(length))
    assert len(maze.solve()) - 1 == length
    assert check(maze) == []


@pytest.mark.parametrize(
    ("size", "finish", "finish_size"),
    [((32, 32), (15, 15), (3, 3)), ((16, 16), (12, 1), (2, 2)), ((9, 20), (3, 4), (1, 5))],
)
def test_half_size_maze(size, finish, finish_size):
    maze = generate_micromouse(*size, finish, finish_size, rules="half", rng=random.Random(1))
    assert check(maze) == []
    assert not maze.solvable_by_wall_following()


@pytest.mark.parametrize("width", range(4, 17))
def test_small_maze_with_single_goal_cell(width):
    for height in (4, 5, 8, 16):
        goal = default_goal("small", width, height)
        assert goal[1] == (1, 1)
        maze = generate_micromouse(width, height, *goal, rules="small", rng=random.Random(width))
        assert check(maze) == []
        assert len(maze.goal_cells()) == 1
        assert not maze.solvable_by_wall_following()


def test_goal_at_outer_wall_needs_ordinary_maze():
    with pytest.raises(ValueError, match="касается внешней стены"):
        generate_micromouse(10, 10, (8, 0), (2, 2), rules="half")
    maze = generate_micromouse(10, 10, (8, 0), (2, 2), defeat_hand=False, rules="half")
    assert check(maze) == []


@pytest.mark.parametrize(
    ("finish", "finish_size", "message"),
    [
        ((9, 9), (2, 2), "за границы"),
        ((0, 8), (2, 2), "накрывает старт"),
        ((0, 4), (10, 1), "несвязанные части"),
    ],
)
def test_impossible_goal(finish, finish_size, message):
    with pytest.raises(ValueError, match=message):
        micromouse_entrances(10, 10, finish, finish_size)


def test_impossible_length():
    with pytest.raises(LengthError, match="от 14 до"):
        generate_micromouse(length=13)
    with pytest.raises(LengthError, match="подойдёт 21 или 23"):
        generate_micromouse(16, 16, (7, 7), (1, 1), 22, rules="half")


def test_ordinary_maze_is_not_checked():
    assert check(generate(5, 5)) == []


def test_walls_inside_goal(maze):
    maze.set_wall((7, 7), (8, 7), True)
    assert severe(maze) == ["Внутри финиша не должно быть стен."]


def test_lonely_post(maze):
    for a, b in (((3, 3), (4, 3)), ((3, 4), (4, 4)), ((3, 3), (3, 4)), ((4, 3), (4, 4))):
        maze.set_wall(a, b, False)
    posts = [issue.posts for issue in check(maze) if issue.posts]
    assert posts and (4, 4) in posts[0]


def test_closed_goal(maze):
    for cell in maze.goal_cells():
        for other in maze.open_neighbours(cell):
            if other not in maze.goal_cells():
                maze.set_wall(cell, other, True)
    assert "От старта нельзя дойти до финиша." in severe(maze)


def test_second_entrance_is_only_a_note(maze):
    for y in (7, 8):
        maze.set_wall((6, y), (7, y), False)
        maze.set_wall((8, y), (9, y), False)
    notes = [issue.text for issue in check(maze) if not issue.severe]
    assert any(text.startswith("Входов в финиш: ") for text in notes)


def test_start_position(maze):
    maze.set_start((5, 0))
    assert "Старт должен быть в углу поля." in severe(maze)


def test_start_direction(maze):
    maze.set_wall((0, 15), (0, 14), True)
    maze.set_wall((0, 15), (1, 15), False)
    assert any("по часовой стрелке" in text for text in severe(maze))


def test_other_corners_are_allowed_when_leaving_clockwise(maze):
    maze.set_start((15, 0))
    maze.set_wall((15, 0), (14, 0), True)
    maze.set_wall((15, 0), (15, 1), False)
    assert not any("тарт" in text for text in severe(maze) if "дойти" not in text)


def test_moved_goal_breaks_classic_rules(maze):
    maze.set_finish((3, 3))
    assert "Финиш должен занимать 4 ячейки в центре поля." in severe(maze)
