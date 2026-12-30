import random
import re

import pytest
from PIL import Image

from maze_maker.export import export, load_html, render_html, render_image, render_pdf, save_html
from maze_maker.generator import generate
from maze_maker.model import Maze


@pytest.fixture
def maze() -> Maze:
    return generate(12, 8, rng=random.Random(5))


def test_html_round_trip(maze, tmp_path):
    maze.set_start((3, 4))
    maze.set_wall((0, 0), (1, 0), not maze.has_wall((0, 0), (1, 0)))
    save_html(maze, tmp_path / "лабиринт.html")
    assert load_html(tmp_path / "лабиринт.html") == maze


def test_html_is_self_contained_and_hides_solution(maze):
    html = render_html(maze)
    assert "<svg" in html
    assert not re.search(r"@[A-Z_]+@", html)
    assert "http" not in html.replace("http://www.w3.org/2000/svg", "")
    assert 'style="display:none"' in html
    assert 'style="display:none"' not in render_html(maze, show_solution=True)


def test_html_without_path_has_no_solution_button():
    assert "<button" not in render_html(Maze(3, 3))


@pytest.mark.parametrize(
    "text",
    [
        "<html></html>",
        '<script type="application/json" id="maze-data">{</script>',
        '<script type="application/json" id="maze-data">{"version": 1}</script>',
    ],
)
def test_foreign_html_is_rejected(tmp_path, text):
    path = tmp_path / "x.html"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError):
        load_html(path)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("width", 5000),
        ("width", "12"),
        ("right", ["0"]),
        ("bottom", None),
        ("start", [50, 0]),
        ("start", [11, 7]),  # совпадает с финишем
        ("version", 2),
    ],
)
def test_damaged_data_is_rejected(maze, key, value):
    with pytest.raises(ValueError):
        Maze.from_dict({**maze.to_dict(), key: value})


def test_image_shows_walls_and_passages():
    maze = Maze(2, 2, walls=False)
    maze.set_wall((0, 0), (1, 0), True)
    image = render_image(maze, cell=40)
    assert image.size == (120, 120)
    dark, white = (0x1F, 0x29, 0x33), (255, 255, 255)
    assert image.getpixel((60, 40)) == dark  # стена между верхними ячейками
    assert image.getpixel((60, 80)) == white  # проход между нижними
    assert image.getpixel((40, 40)) == (0x2E, 0x9E, 0x5B)
    assert image.getpixel((80, 80)) == (0xD6, 0x45, 0x45)


@pytest.mark.parametrize("name", ["a.png", "a.JPG"])
def test_export_image(maze, tmp_path, name):
    export(maze, tmp_path / name, show_solution=True)
    with Image.open(tmp_path / name) as image:
        image.load()
        assert image.size == (13 * 40, 9 * 40)


def test_export_pdf(maze, tmp_path):
    export(maze, tmp_path / "a.pdf")
    data = (tmp_path / "a.pdf").read_bytes()
    assert data == render_pdf(maze)
    assert b"/MediaBox [0 0 841.89 595.28]" in data  # широкий лабиринт - альбомный лист
    # Таблица ссылок указывает ровно на начала объектов.
    offsets = [int(m) for m in re.findall(rb"(\d{10}) 00000 n", data)]
    assert [data[o : o + 7] for o in offsets] == [b"%d 0 obj" % n for n in (1, 2, 3, 4)]
    xref = int(re.search(rb"startxref\n(\d+)", data)[1])
    assert data[xref : xref + 4] == b"xref"


def test_unknown_format(maze, tmp_path):
    with pytest.raises(ValueError, match="Неизвестный формат"):
        export(maze, tmp_path / "a.bmp")
