"""Сохранение лабиринта в HTML (с возможностью открыть снова), картинку и PDF."""

from __future__ import annotations

import json
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .model import Maze
from .scene import (
    DIGIT_HEIGHT,
    DIGIT_WIDTH,
    FINISH_COLOR,
    MARGIN,
    MARK_RADIUS,
    NUMBER_COLOR,
    PALE_SOLUTION_COLOR,
    POST_BORDER,
    POST_COLOR,
    SOLUTION_COLOR,
    SOLUTION_WIDTH,
    START_COLOR,
    WALL_COLOR,
    WALL_WIDTH,
    WIDE_SOLUTION_WIDTH,
    WIDE_START_RADIUS,
    Scene,
    Segment,
    build_scene,
    wall_pixels,
)

IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg")


def export(
    maze: Maze, path: str | Path, show_solution: bool = False, show_distances: bool = False
) -> None:
    """Экспортирует в формат, определяемый расширением файла: png, jpg или pdf."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix in IMAGE_SUFFIXES:
        render_image(maze, show_solution, show_distances).save(path)
    elif suffix == ".pdf":
        path.write_bytes(render_pdf(maze, show_solution, show_distances))
    else:
        raise ValueError(f"Неизвестный формат «{suffix}». Поддерживаются PNG, JPG и PDF.")


# --- картинка ------------------------------------------------------------


def render_image(
    maze: Maze,
    show_solution: bool = False,
    show_distances: bool = False,
    cell: int = 40,
    show_posts: bool = True,
) -> Image.Image:
    """Рисует лабиринт; cell - размер ячейки в пикселях."""
    scene = build_scene(maze, show_solution, show_distances)
    margin = round(MARGIN * cell)
    size = (scene.width * cell + 2 * margin, scene.height * cell + 2 * margin)
    image = Image.new("RGB", size, "white")
    draw = ImageDraw.Draw(image)

    def point(x: float, y: float) -> tuple[float, float]:
        return margin + x * cell, margin + y * cell

    def lines(segments: list[Segment], half: int, color: str, **border) -> None:
        # Прямоугольники вместо линий: ровные края и заполненные углы.
        for x0, y0, x1, y1 in segments:
            (left, right), (top, bottom) = sorted((x0, x1)), sorted((y0, y1))
            (px0, py0), (px1, py1) = point(left, top), point(right, bottom)
            box = (px0 - half, py0 - half, px1 + half - 1, py1 + half - 1)
            draw.rectangle(box, fill=color, **border)

    half = max(1, round(scene.solution_width * cell / 2))
    lines(scene.solution, half, scene.solution_color)
    cx, cy = point(*scene.start)
    r = scene.start_radius * cell
    draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=START_COLOR)
    draw.polygon([point(*p) for p in scene.finish], fill=FINISH_COLOR)
    half = wall_pixels(cell, show_posts)
    lines(scene.walls, half, WALL_COLOR)
    if show_posts:
        posts = [(x, y, x, y) for x, y in scene.posts]
        border = max(1, round(POST_BORDER * cell))
        lines(posts, half, POST_COLOR, outline=WALL_COLOR, width=border)
    if scene.numbers:
        font = ImageFont.load_default(scene.number_size * cell)
        for number in scene.numbers:
            draw.text(
                point(number.x, number.y), number.text, fill=number.color, font=font, anchor="mm"
            )
    return image


# --- PDF -----------------------------------------------------------------

A4 = (595.28, 841.89)  # в пунктах, 1/72 дюйма
PAGE_MARGIN = 36.0
MAX_CELL = 42.0  # около 15 мм, чтобы маленький лабиринт не растягивался


def render_pdf(maze: Maze, show_solution: bool = False, show_distances: bool = False) -> bytes:
    """Векторный PDF: одна страница A4, ориентация по форме лабиринта."""
    scene = build_scene(maze, show_solution, show_distances)
    page_w, page_h = A4 if scene.height >= scene.width else A4[::-1]
    cell = min(
        MAX_CELL,
        (page_w - 2 * PAGE_MARGIN) / scene.width,
        (page_h - 2 * PAGE_MARGIN) / scene.height,
    )
    left = (page_w - scene.width * cell) / 2
    top = (page_h + scene.height * cell) / 2
    # Переходим к координатам сцены: ячейка - единица, ось y вниз.
    content = "\n".join(
        [
            f"{cell:.4f} 0 0 {-cell:.4f} {left:.4f} {top:.4f} cm",
            "2 J",
            _pdf_lines(scene.solution, scene.solution_width, scene.solution_color),
            _pdf_marks(scene),
            _pdf_lines(scene.walls, WALL_WIDTH, WALL_COLOR),
            _pdf_posts(scene),
            _pdf_numbers(scene),
        ]
    ).encode("ascii")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {page_w} {page_h}] "
        "/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>".encode("ascii"),
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(content), content),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    output = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(output))
        output += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref = len(output)
    output += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for offset in offsets:
        output += b"%010d 00000 n \n" % offset
    output += b"trailer\n<< /Size %d /Root 1 0 R >>\n" % (len(objects) + 1)
    output += b"startxref\n%d\n%%%%EOF\n" % xref
    return bytes(output)


def _pdf_color(color: str) -> str:
    return " ".join(f"{int(color[i : i + 2], 16) / 255:.3f}" for i in (1, 3, 5))


def _pdf_lines(segments: list[Segment], width: float, color: str) -> str:
    if not segments:
        return ""
    lines = [f"{x0:g} {y0:g} m {x1:g} {y1:g} l" for x0, y0, x1, y1 in segments]
    return "\n".join([f"{_pdf_color(color)} RG {width:g} w", *lines, "S"])


def _pdf_posts(scene: Scene) -> str:
    # Контур рисуется по обе стороны края, поэтому сам квадрат меньше столбика.
    width = WALL_WIDTH - POST_BORDER
    half = width / 2
    squares = [f"{x - half:g} {y - half:g} {width:g} {width:g} re" for x, y in scene.posts]
    style = f"{_pdf_color(POST_COLOR)} rg {_pdf_color(WALL_COLOR)} RG {POST_BORDER:g} w"
    return "\n".join([style, *squares, "B"])


def _pdf_marks(scene: Scene) -> str:
    # Круг складывается из четырёх кривых Безье.
    x, y = scene.start
    r = scene.start_radius
    k = r * 0.5523
    circle = [f"{x + r:.4f} {y:.4f} m"]
    for x1, y1, x2, y2, x3, y3 in (
        (x + r, y + k, x + k, y + r, x, y + r),
        (x - k, y + r, x - r, y + k, x - r, y),
        (x - r, y - k, x - k, y - r, x, y - r),
        (x + k, y - r, x + r, y - k, x + r, y),
    ):
        circle.append(f"{x1:.4f} {y1:.4f} {x2:.4f} {y2:.4f} {x3:.4f} {y3:.4f} c")
    diamond = [
        f"{px:.4f} {py:.4f} {'l' if i else 'm'}" for i, (px, py) in enumerate(scene.finish)
    ]
    return "\n".join(
        [f"{_pdf_color(START_COLOR)} rg", *circle, "f"]
        + [f"{_pdf_color(FINISH_COLOR)} rg", *diamond, "f"]
    )


def _pdf_numbers(scene: Scene) -> str:
    if not scene.numbers:
        return ""
    size = scene.number_size
    lines = ["BT", f"/F1 {size:.4f} Tf"]
    for number in scene.numbers:
        x = number.x - DIGIT_WIDTH * size * len(number.text) / 2
        y = number.y + DIGIT_HEIGHT * size / 2
        # Ось y сцены направлена вниз, поэтому текст отражаем обратно.
        lines.append(
            f"{_pdf_color(number.color)} rg 1 0 0 -1 {x:.4f} {y:.4f} Tm ({number.text}) Tj"
        )
    return "\n".join([*lines, "ET"])


# --- HTML ----------------------------------------------------------------

_HTML = """<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Лабиринт @WIDTH@×@HEIGHT@</title>
<style>
  body { margin: 0; min-height: 100vh; display: flex; flex-direction: column;
         align-items: center; justify-content: center; gap: 12px;
         font: 16px system-ui, sans-serif; background: #fff; color: @WALL@; }
  svg { width: min(96vw, calc(88vh * @VIEW_W@ / @VIEW_H@)); height: auto; }
  svg:not(.with-solution) #solution, svg:not(.with-distances) #distances { display: none; }
  .with-distances #solution { stroke: @PALE_SOLUTION@; stroke-width: @WIDE_SOLUTION_WIDTH@; }
  .with-distances #start { r: @WIDE_RADIUS@px; }
  #distances { fill: @NUMBER_COLOR@; font: @NUMBER_SIZE@px Helvetica, Arial, sans-serif; text-anchor: middle; }
  button { font: inherit; padding: 6px 16px; cursor: pointer; }
  @media print { button { display: none; } svg { width: 100%; max-height: 96vh; } }
</style>
</head>
<body>
<svg xmlns="http://www.w3.org/2000/svg" class="@CLASSES@" viewBox="@VIEW_X@ @VIEW_X@ @VIEW_W@ @VIEW_H@"
     role="img" aria-label="Лабиринт @WIDTH@ на @HEIGHT@">
<path id="solution" d="@SOLUTION_D@" fill="none" stroke="@SOLUTION@"
      stroke-width="@SOLUTION_WIDTH@" stroke-linecap="square"/>
<circle id="start" cx="@START_X@" cy="@START_Y@" r="@RADIUS@" fill="@START@"><title>Старт</title></circle>
<polygon points="@FINISH_POINTS@" fill="@FINISH@"><title>Финиш</title></polygon>
<path d="@WALLS_D@" fill="none" stroke="@WALL@" stroke-width="@WALL_WIDTH@"
      stroke-linecap="square"/>
<path id="posts" d="@POSTS_D@" fill="@POST@" stroke="@WALL@" stroke-width="@POST_BORDER@"/>
<g id="distances">@NUMBERS@</g>
</svg>
<div>@BUTTONS@</div>
<script type="application/json" id="maze-data">@DATA@</script>
</body>
</html>
"""

_BUTTON = """<button type="button" onclick="
  const on = document.querySelector('svg').classList.toggle('@CLASS@');
  this.textContent = (on ? 'Скрыть ' : 'Показать ') + '@NAME@';">@LABEL@</button>
"""


def render_html(maze: Maze, show_solution: bool = False, show_distances: bool = False) -> str:
    """Самостоятельная страница с рисунком и данными для повторного открытия.

    Решение и расстояния есть на странице всегда; параметры задают, видны ли они
    сразу после открытия.
    """
    scene = build_scene(maze, show_solution=True)
    numbers = build_scene(maze, show_distances=True).numbers
    # Сдвиг вниз ставит цифры по центру ячейки.
    shift = DIGIT_HEIGHT * scene.number_size / 2
    classes = []
    buttons = ""
    for available, visible, css_class, name in (
        (scene.solution, show_solution, "with-solution", "решение"),
        (True, show_distances, "with-distances", "расстояния от финиша"),
    ):
        if visible:
            classes.append(css_class)
        if available:
            label = ("Скрыть " if visible else "Показать ") + name
            buttons += (
                _BUTTON.replace("@CLASS@", css_class)
                .replace("@NAME@", name)
                .replace("@LABEL@", label)
            )
    post = WALL_WIDTH - POST_BORDER  # половина контура рисуется снаружи квадрата
    values = {
        "WIDTH": scene.width,
        "HEIGHT": scene.height,
        "VIEW_X": -MARGIN,
        "VIEW_W": scene.width + 2 * MARGIN,
        "VIEW_H": scene.height + 2 * MARGIN,
        "WALL": WALL_COLOR,
        "WALL_WIDTH": WALL_WIDTH,
        "WALLS_D": _svg_path(scene.walls),
        "POST": POST_COLOR,
        "POST_BORDER": POST_BORDER,
        "POSTS_D": "".join(
            f"M{x - post / 2:g} {y - post / 2:g}h{post:g}v{post:g}h-{post:g}z"
            for x, y in scene.posts
        ),
        "SOLUTION": SOLUTION_COLOR,
        "SOLUTION_WIDTH": SOLUTION_WIDTH,
        "SOLUTION_D": _svg_path(scene.solution),
        "PALE_SOLUTION": PALE_SOLUTION_COLOR,
        "WIDE_SOLUTION_WIDTH": WIDE_SOLUTION_WIDTH,
        "WIDE_RADIUS": WIDE_START_RADIUS,
        "CLASSES": " ".join(classes),
        "NUMBER_SIZE": f"{scene.number_size:.4f}",
        "NUMBER_COLOR": NUMBER_COLOR,
        "NUMBERS": "".join(
            f'<text x="{n.x:g}" y="{n.y + shift:.2f}"'
            + (f' style="fill:{n.color}"' if n.color != NUMBER_COLOR else "")
            + f">{n.text}</text>"
            for n in numbers
        ),
        "START": START_COLOR,
        "START_X": scene.start[0],
        "START_Y": scene.start[1],
        "RADIUS": MARK_RADIUS,
        "FINISH": FINISH_COLOR,
        "FINISH_POINTS": " ".join(f"{x:g},{y:g}" for x, y in scene.finish),
        "BUTTONS": buttons,
        "DATA": json.dumps(maze.to_dict()),
    }
    return re.sub(r"@([A-Z_]+)@", lambda match: str(values[match[1]]), _HTML)


def _svg_path(segments: list[Segment]) -> str:
    return "".join(f"M{x0:g} {y0:g}L{x1:g} {y1:g}" for x0, y0, x1, y1 in segments)


def save_html(
    maze: Maze, path: str | Path, show_solution: bool = False, show_distances: bool = False
) -> None:
    Path(path).write_text(render_html(maze, show_solution, show_distances), encoding="utf-8")


def load_html(path: str | Path) -> Maze:
    """Открывает лабиринт, сохранённый save_html. При чужом файле - ValueError."""
    text = Path(path).read_text(encoding="utf-8")
    match = re.search(r'<script type="application/json" id="maze-data">(.*?)</script>', text, re.S)
    if match is None:
        raise ValueError("В файле нет данных лабиринта")
    try:
        return Maze.from_dict(json.loads(match[1]))
    except RecursionError:  # намеренно испорченный файл с огромной вложенностью
        raise ValueError("Данные лабиринта повреждены") from None
