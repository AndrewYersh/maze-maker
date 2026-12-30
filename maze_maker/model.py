"""Модель лабиринта: прямоугольная сетка ячеек и стены между ними."""

from __future__ import annotations

from collections import deque

Cell = tuple[int, int]  # (столбец, строка), отсчёт с нуля от левого верхнего угла

MIN_SIZE = 2
MAX_SIZE = 100


class Maze:
    """Лабиринт width x height.

    Хранятся только внутренние стены: ``right[y][x]`` - стена справа от ячейки,
    ``bottom[y][x]`` - стена под ней. Внешняя граница всегда закрыта.
    """

    def __init__(self, width: int, height: int, walls: bool = True):
        for size in (width, height):
            if not MIN_SIZE <= size <= MAX_SIZE:
                raise ValueError(f"Размер должен быть от {MIN_SIZE} до {MAX_SIZE}")
        self.width = width
        self.height = height
        self.right = [[walls] * (width - 1) for _ in range(height)]
        self.bottom = [[walls] * width for _ in range(height - 1)]
        self.start: Cell = (0, 0)
        self.finish: Cell = (width - 1, height - 1)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Maze) and self.to_dict() == other.to_dict()

    __hash__ = None  # изменяемый объект

    def copy(self) -> Maze:
        clone = Maze(self.width, self.height)
        clone.right = [row[:] for row in self.right]
        clone.bottom = [row[:] for row in self.bottom]
        clone.start, clone.finish = self.start, self.finish
        return clone

    def contains(self, cell: Cell) -> bool:
        return 0 <= cell[0] < self.width and 0 <= cell[1] < self.height

    # --- стены -----------------------------------------------------------

    def _wall_slot(self, a: Cell, b: Cell) -> tuple[list[bool], int]:
        if not (self.contains(a) and self.contains(b)):
            raise ValueError("Внешнюю границу менять нельзя")
        (ax, ay), (bx, by) = sorted((a, b))
        if (bx - ax, by - ay) == (1, 0):
            return self.right[ay], ax
        if (bx - ax, by - ay) == (0, 1):
            return self.bottom[ay], ax
        raise ValueError(f"Ячейки {a} и {b} не соседние")

    def has_wall(self, a: Cell, b: Cell) -> bool:
        row, index = self._wall_slot(a, b)
        return row[index]

    def set_wall(self, a: Cell, b: Cell, present: bool) -> None:
        row, index = self._wall_slot(a, b)
        row[index] = present

    # --- старт и финиш ---------------------------------------------------

    def set_start(self, cell: Cell) -> None:
        """Переносит старт. Если там был финиш, они меняются местами."""
        self._check_cell(cell)
        if cell == self.finish:
            self.finish = self.start
        self.start = cell

    def set_finish(self, cell: Cell) -> None:
        """Переносит финиш. Если там был старт, они меняются местами."""
        self._check_cell(cell)
        if cell == self.start:
            self.start = self.finish
        self.finish = cell

    def _check_cell(self, cell: Cell) -> None:
        if not self.contains(cell):
            raise ValueError(f"Ячейка {cell} вне лабиринта")

    # --- проходы ---------------------------------------------------------

    def open_neighbours(self, cell: Cell) -> list[Cell]:
        """Соседние ячейки, куда можно пройти."""
        x, y = cell
        result = []
        if x > 0 and not self.right[y][x - 1]:
            result.append((x - 1, y))
        if x < self.width - 1 and not self.right[y][x]:
            result.append((x + 1, y))
        if y > 0 and not self.bottom[y - 1][x]:
            result.append((x, y - 1))
        if y < self.height - 1 and not self.bottom[y][x]:
            result.append((x, y + 1))
        return result

    def solve(self) -> list[Cell] | None:
        """Кратчайший путь от старта до финиша или None, если пути нет."""
        came_from: dict[Cell, Cell | None] = {self.start: None}
        queue = deque([self.start])
        while queue:
            cell = queue.popleft()
            if cell == self.finish:
                path = []
                step: Cell | None = cell
                while step is not None:
                    path.append(step)
                    step = came_from[step]
                return path[::-1]
            for neighbour in self.open_neighbours(cell):
                if neighbour not in came_from:
                    came_from[neighbour] = cell
                    queue.append(neighbour)
        return None

    # --- сериализация ----------------------------------------------------

    def to_dict(self) -> dict:
        def pack(rows: list[list[bool]]) -> list[str]:
            return ["".join("1" if wall else "0" for wall in row) for row in rows]

        return {
            "version": 1,
            "width": self.width,
            "height": self.height,
            "start": list(self.start),
            "finish": list(self.finish),
            "right": pack(self.right),
            "bottom": pack(self.bottom),
        }

    @classmethod
    def from_dict(cls, data: dict) -> Maze:
        """Восстанавливает лабиринт; при любых неверных данных - ValueError."""

        def unpack(rows: object, count: int, length: int) -> list[list[bool]]:
            if not isinstance(rows, list) or len(rows) != count:
                raise ValueError("Неверное число рядов стен")
            for row in rows:
                if not isinstance(row, str) or len(row) != length or set(row) - {"0", "1"}:
                    raise ValueError("Неверное описание стен")
            return [[char == "1" for char in row] for row in rows]

        def cell(value: object) -> Cell:
            if (
                not isinstance(value, list)
                or len(value) != 2
                or not all(type(v) is int for v in value)
            ):
                raise ValueError("Неверные координаты ячейки")
            return value[0], value[1]

        if not isinstance(data, dict) or data.get("version") != 1:
            raise ValueError("Неизвестный формат лабиринта")
        width, height = data.get("width"), data.get("height")
        if type(width) is not int or type(height) is not int:
            raise ValueError("Неверный размер лабиринта")
        maze = cls(width, height)
        maze.right = unpack(data.get("right"), height, width - 1)
        maze.bottom = unpack(data.get("bottom"), height - 1, width)
        start, finish = cell(data.get("start")), cell(data.get("finish"))
        maze._check_cell(start)
        maze._check_cell(finish)
        if start == finish:
            raise ValueError("Старт и финиш совпадают")
        maze.start, maze.finish = start, finish
        return maze
