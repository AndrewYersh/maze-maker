import pytest

from maze_maker.algorithms import right_hand
from maze_maker.figures import FIGURES, _wrap, caption_font, compose, make
from maze_maker.generator import generate_micromouse
from maze_maker.help import GUIDE


@pytest.mark.parametrize("name", FIGURES)
def test_figure_fits_width(name):
    pictures = make(name, 640)
    assert sum(picture.image.width for picture in pictures) <= 640
    assert all(picture.caption for picture in pictures)


def test_compose_with_and_without_font():
    pictures = make("straight", 640)
    width = sum(picture.image.width for picture in pictures)
    height = max(picture.image.height for picture in pictures)
    assert compose(pictures, None).size == (width, height)
    font = caption_font(14)
    if font is None:
        pytest.skip("Нет шрифта с кириллицей")
    image = compose(pictures, font)
    assert image.width == width and image.height > height
    for picture in pictures:
        lines = _wrap(picture.caption, font, 180)
        assert " ".join(lines) == picture.caption
        assert all(font.getlength(line) <= 180 for line in lines)


def test_guide_uses_every_figure_once():
    used = [p[1:] for _, paragraphs in GUIDE for p in paragraphs if p.startswith("@")]
    assert sorted(used) == sorted(FIGURES)


def test_straights_captions_match_settings():
    # Подпись называет число найденных прямых: оно не меньше заданного.
    for picture, count in zip(make("straights", 640), (1, 2, 3)):
        assert int(picture.caption.rstrip(".").rsplit(" ", 1)[1]) >= count


@pytest.mark.parametrize("defeat", [True, False])
def test_hand_figure_shows_what_caption_says(defeat):
    maze = generate_micromouse(defeat_hand=defeat)
    assert (right_hand(maze).reached) != defeat
