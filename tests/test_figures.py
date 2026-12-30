import pytest

from maze_maker.figures import FIGURES, _wall_track, make
from maze_maker.generator import generate_micromouse
from maze_maker.help import GUIDE


@pytest.mark.parametrize("name", FIGURES)
def test_figure_fits_width(name):
    pictures = make(name, 640)
    assert sum(picture.image.width for picture in pictures) <= 640
    assert all(picture.caption for picture in pictures)


def test_guide_uses_every_figure_once():
    used = [p[1:] for _, paragraphs in GUIDE for p in paragraphs if p.startswith("@")]
    assert sorted(used) == sorted(FIGURES)


def test_straights_captions_match_settings():
    # Подпись называет число найденных прямых: оно не меньше заданного.
    for picture, count in zip(make("straights", 640), (1, 2, 3)):
        assert int(picture.caption.rstrip(".").rsplit(" ", 1)[1]) >= count


@pytest.mark.parametrize("defeat", [True, False])
def test_wall_track(defeat):
    maze = generate_micromouse(defeat_hand=defeat)
    assert (_wall_track(maze)[-1] in maze.goal_cells()) != defeat
