"""Общее для холстов обеих вкладок: координаты, подсветка стены, сведения о ячейке."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from .model import Cell, Maze
from .scene import MIN_FONT, WALL_WIDTH, number_size

HOVER_COLOR = "#f59e0b"
HINT_COLOR = "#52606d"
CURSORS = {"": "", "walls": "pencil"}  # для остальных инструментов - рука

Wall = tuple[Cell, Cell]


class MazeView(ttk.Frame):
    """Виджет с лабиринтом на холсте canvas."""

    canvas: tk.Canvas
    maze: Maze
    distances: dict[Cell, int]  # от финиша
    with_distances: bool  # нужны ли числа в ячейках
    tool: tk.StringVar  # что меняет мышь: walls, start, finish; пусто - ничего

    def __init__(self, parent: tk.Misc):
        super().__init__(parent)
        self.scale = 1  # пикселей в ячейке
        self.origin = (0, 0)  # левый верхний угол лабиринта на холсте
        self.cell_info = tk.StringVar()

    @property
    def readable(self) -> bool:
        """Помещаются ли в ячейки числа, которые можно прочитать."""
        return number_size(self.maze) * self.scale >= MIN_FONT

    def _to_screen(self, x: float, y: float) -> tuple[float, float]:
        return self.origin[0] + x * self.scale, self.origin[1] + y * self.scale

    def to_maze(self, event: tk.Event) -> tuple[float, float]:
        return (
            (event.x - self.origin[0]) / self.scale,
            (event.y - self.origin[1]) / self.scale,
        )

    def update_cursor(self) -> None:
        self.canvas.config(cursor=CURSORS.get(self.tool.get(), "hand2"))
        self.canvas.delete("hover")

    def highlight(self, wall: Wall) -> None:
        """Подсвечивает стену, которую изменит щелчок."""
        (ax, ay), (bx, by) = wall
        end = (bx, by + 1) if ay == by else (bx + 1, by)
        self.canvas.create_line(
            *self._to_screen(bx, by),
            *self._to_screen(*end),
            width=max(2, round(WALL_WIDTH * 1.3 * self.scale)),
            fill=HOVER_COLOR,
            tags="hover",
        )

    def show_cell_info(self, cell: Cell | None) -> None:
        """Сведения о ячейке под мышью или подсказка, если расстояний не видно."""
        info = ""
        if cell is not None and self.maze.contains(cell):
            x, y = cell
            if self.maze.rules:  # на соревнованиях ячейки считают от левого нижнего угла
                info = f"Ячейка x = {x}, y = {self.maze.height - 1 - y}"
            elif self.with_distances:
                info = f"Столбец {x + 1}, строка {y + 1}"
            if self.with_distances:
                distance = self.distances.get(cell)
                info += ": " + (
                    "до финиша не дойти" if distance is None else f"до финиша {distance}"
                )
        elif self.with_distances and not self.readable:
            info = "Числа не помещаются, наведите мышь."
        self.cell_info.set(info)
