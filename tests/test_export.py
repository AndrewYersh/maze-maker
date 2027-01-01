import random
import re

import pytest
from PIL import Image

from maze_maker.export import export, load_html, render_html, render_image, render_pdf, save_html
from maze_maker.generator import generate, generate_micromouse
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
    assert 'class=""' in html
    assert 'class="with-solution"' in render_html(maze, show_solution=True)
    assert 'class="with-solution with-distances"' in render_html(maze, True, True)


def test_html_without_path_has_no_solution_button():
    html = render_html(Maze(3, 3))
    assert "Показать решение" not in html
    assert "Показать расстояния от финиша" in html


def test_html_has_distance_for_every_reachable_cell(maze):
    texts = re.findall(r"<text [^>]*>(\d+)</text>", render_html(maze))
    assert sorted(map(int, texts)) == sorted(maze.distances().values())
    assert len(texts) == 12 * 8


def test_pdf_distances_are_optional(maze):
    assert b" Tj" not in render_pdf(maze)
    texts = re.findall(rb"\((\d+)\) Tj", render_pdf(maze, show_distances=True))
    assert sorted(map(int, texts)) == sorted(maze.distances().values())


def test_image_distances_only_touch_reachable_cells():
    maze = Maze(3, 3, walls=False)
    maze.set_wall((0, 2), (0, 1), True)  # ячейка (0, 2) отрезана
    maze.set_wall((0, 2), (1, 2), True)

    def cell(image, x, y):
        return image.crop((x * 40 + 26, y * 40 + 26, x * 40 + 54, y * 40 + 54)).tobytes()

    plain, numbered = render_image(maze), render_image(maze, show_distances=True)
    assert cell(plain, 1, 1) != cell(numbered, 1, 1)
    assert cell(plain, 0, 2) == cell(numbered, 0, 2)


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


def test_deeply_nested_data_is_rejected(tmp_path):
    path = tmp_path / "x.html"
    data = "[" * 200_000
    path.write_text(f'<script type="application/json" id="maze-data">{data}</script>', "utf-8")
    with pytest.raises(ValueError):
        load_html(path)


def test_micromouse_round_trip_and_drawing(tmp_path):
    maze = generate_micromouse(rng=random.Random(1))
    save_html(maze, tmp_path / "m.html")
    loaded = load_html(tmp_path / "m.html")
    assert loaded == maze
    assert (loaded.rules, loaded.finish_size) == ("classic", (2, 2))
    image = render_image(maze)
    for x, y in maze.goal_cells():
        assert image.getpixel((x * 40 + 40, y * 40 + 40)) == (0xD6, 0x45, 0x45)
    texts = re.findall(rb"\((\d+)\) Tj", render_pdf(maze, show_distances=True))
    assert texts.count(b"0") == 4


def test_file_of_plain_maze_keeps_old_version(maze):
    assert maze.to_dict()["version"] == 1


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("width", 5000),
        ("width", "12"),
        ("right", ["0"]),
        ("bottom", None),
        ("start", [50, 0]),
        ("start", [11, 7]),  # совпадает с финишем
        ("version", 3),
        ("finish_size", [2, 2]),  # выходит за край
        ("finish_size", [0, 1]),
        ("rules", "unknown"),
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
    assert [data[o : o + 7] for o in offsets] == [b"%d 0 obj" % n for n in (1, 2, 3, 4, 5)]
    xref = int(re.search(rb"startxref\n(\d+)", data)[1])
    assert data[xref : xref + 4] == b"xref"


def test_unknown_format(maze, tmp_path):
    with pytest.raises(ValueError, match="Неизвестный формат"):
        export(maze, tmp_path / "a.bmp")


def test_posts_stand_in_every_corner_in_all_formats():
    maze = Maze(4, 3, walls=False)
    corners = [(x, y) for y in range(4) for x in range(5)]
    image = render_image(maze, cell=40)
    white, dark = (255, 255, 255), (0x1F, 0x29, 0x33)
    for x, y in corners:
        row = [image.getpixel((x * 40 + 20 + i, y * 40 + 20)) for i in range(-3, 3)]
        assert row == [dark, *[white] * 4, dark]
    plain = render_image(maze, cell=40, show_posts=False)
    assert plain.getpixel((20, 20)) == dark  # угол внешней стены
    assert plain.getpixel((60, 57)) == white  # столбик без стен
    # Сам квадрат 0.125, ещё 0.025 добавляет контур: вместе ширина стены.
    squares = re.findall(r"M(\S+) (\S+)h0.125v0.125h-0.125z", render_html(maze))
    assert [(float(x) + 0.0625, float(y) + 0.0625) for x, y in squares] == corners
    squares = re.findall(rb"(\S+) (\S+) 0.125 0.125 re", render_pdf(maze))
    assert [(float(x) + 0.0625, float(y) + 0.0625) for x, y in squares] == corners


@pytest.mark.parametrize("cell", [9, 16, 32, 40, 80])
def test_posts_are_as_wide_as_walls_and_white_inside(cell):
    maze = Maze(3, 3, walls=False)
    maze.set_wall((1, 0), (1, 1), True)  # от столбика (1, 1) до (2, 1)
    image = render_image(maze, cell=cell)
    margin = round(cell / 2)

    def dark_rows(x):
        column = [image.getpixel((x, y)) for y in range(margin + cell // 2, margin + cell * 3 // 2)]
        rows = [i for i, color in enumerate(column) if color != (255, 255, 255)]
        return rows[0], rows[-1]

    assert dark_rows(margin + cell) == dark_rows(margin + cell * 3 // 2)
    assert image.getpixel((margin + cell, margin + cell)) == (255, 255, 255)
