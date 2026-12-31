"""Модель лабиринта: прямоугольная сетка ячеек и стены между ними."""

from __future__ import annotations

from collections import deque

Cell = tuple[int, int]  # (столбец, строка), отсчёт с нуля от левого верхнего угла

MIN_SIZE = 2
MAX_SIZE = 100
RULES = ("", "small", "classic", "half")


def rectangle(corner: Cell, size: tuple[int, int]) -> list[Cell]:
    """Ячейки прямоугольника с левой верхней ячейкой corner."""
    return [
        (x, y)
        for y in range(corner[1], corner[1] + size[1])
        for x in range(corner[0], corner[0] + size[0])
    ]


class Maze:
    """Лабиринт width x height.

    Хранятся только внутренние стены: ``right[y][x]`` - стена справа от ячейки,
    ``bottom[y][x]`` - стена под ней. Внешняя граница всегда закрыта.

    Финиш - прямоугольник ``finish_size`` (ширина, высота) с левой верхней ячейкой
    ``finish``; обычно это одна ячейка. ``rules`` - правила, по которым лабиринт
    создан и проверяется (см. rules.py), пустая строка - без правил.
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
        self.finish_size = (1, 1)
        self.rules = ""

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Maze) and self.to_dict() == other.to_dict()

    __hash__ = None  # изменяемый объект

    def copy(self) -> Maze:
        clone = Maze(self.width, self.height)
        clone.right = [row[:] for row in self.right]
        clone.bottom = [row[:] for row in self.bottom]
        clone.start, clone.finish = self.start, self.finish
        clone.finish_size, clone.rules = self.finish_size, self.rules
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

    @property
    def inner_walls(self) -> int:
        """Число стенок между ячейками; каждая длиной в одну ячейку."""
        return sum(map(sum, self.right)) + sum(map(sum, self.bottom))

    @property
    def outer_walls(self) -> int:
        """Число стенок по краю поля."""
        return 2 * (self.width + self.height)

    # --- старт и финиш ---------------------------------------------------

    def set_start(self, cell: Cell) -> None:
        """Переносит старт. Если там был финиш из одной ячейки, они меняются местами."""
        self._check_cell(cell)
        if cell in self.goal_cells():
            if self.finish_size != (1, 1):
                raise ValueError("Старт не может быть внутри финиша.")
            self.finish = self.start
        self.start = cell

    def set_finish(self, cell: Cell) -> None:
        """Переносит финиш. Если там был старт, они меняются местами.

        Область из нескольких ячеек ставится так, чтобы cell была у её середины, не
        выходит за поле, а стены внутри неё убираются.
        """
        self._check_cell(cell)
        if self.finish_size == (1, 1):
            if cell == self.start:
                self.start = self.finish
            self.finish = cell
            return
        (x, y), (w, h) = cell, self.finish_size
        corner = (
            min(max(x - (w - 1) // 2, 0), self.width - w),
            min(max(y - (h - 1) // 2, 0), self.height - h),
        )
        if self.start in rectangle(corner, self.finish_size):
            raise ValueError("Финиш не может накрывать старт.")
        self.finish = corner
        self.open_goal()

    def goal_cells(self) -> list[Cell]:
        return rectangle(self.finish, self.finish_size)

    def open_goal(self) -> None:
        """Убирает все стены внутри финиша."""
        for a, b in self.goal_inner_walls():
            self.set_wall(a, b, False)

    def goal_inner_walls(self) -> list[tuple[Cell, Cell]]:
        """Места стен между ячейками финиша."""
        cells = self.goal_cells()
        inside = set(cells)
        return [
            ((x, y), other)
            for x, y in cells
            for other in ((x + 1, y), (x, y + 1))
            if other in inside
        ]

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

    def distances(self, origin: Cell | None = None) -> dict[Cell, int]:
        """Число шагов от origin (по умолчанию от финиша) до каждой доступной ячейки."""
        origins = [origin] if origin else self.goal_cells()
        found = dict.fromkeys(origins, 0)
        queue = deque(origins)
        while queue:
            cell = queue.popleft()
            for neighbour in self.open_neighbours(cell):
                if neighbour not in found:
                    found[neighbour] = found[cell] + 1
                    queue.append(neighbour)
        return found

    def solve(self) -> list[Cell] | None:
        """Кратчайший путь от старта до первой ячейки финиша или None, если пути нет."""
        distances = self.distances()
        if self.start not in distances:
            return None
        path = [self.start]
        while distances[path[-1]]:
            path.append(min(self.open_neighbours(path[-1]), key=distances.__getitem__))
        return path

    def solvable_by_wall_following(self) -> bool:
        """Приводит ли к финишу правило правой или левой руки.

        Проверяются обе руки и все направления, в которых можно встать на старте.
        """
        directions = ((1, 0), (0, 1), (-1, 0), (0, -1))  # по часовой стрелке
        goal = set(self.goal_cells())
        for hand in (1, -1):  # правая, левая
            seen = set()
            for heading in range(4):
                cell = self.start
                # Движение обратимо, поэтому повтор состояния означает хождение по кругу.
                while (cell, heading) not in seen:
                    if cell in goal:
                        return True
                    seen.add((cell, heading))
                    exits = self.open_neighbours(cell)
                    if not exits:
                        break
                    for turn in (hand, 0, -hand, 2):
                        dx, dy = directions[(heading + turn) % 4]
                        ahead = (cell[0] + dx, cell[1] + dy)
                        if ahead in exits:
                            cell, heading = ahead, (heading + turn) % 4
                            break
        return False

    # --- сериализация ----------------------------------------------------

    def to_dict(self) -> dict:
        def pack(rows: list[list[bool]]) -> list[str]:
            return ["".join("1" if wall else "0" for wall in row) for row in rows]

        data = {
            "version": 1,
            "width": self.width,
            "height": self.height,
            "start": list(self.start),
            "finish": list(self.finish),
            "right": pack(self.right),
            "bottom": pack(self.bottom),
        }
        if self.finish_size != (1, 1) or self.rules:
            # Прежние версии программы не поймут такой файл, поэтому номер другой.
            data |= {"version": 2, "finish_size": list(self.finish_size), "rules": self.rules}
        return data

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

        def pair(value: object) -> tuple[int, int]:
            if (
                not isinstance(value, list)
                or len(value) != 2
                or not all(type(v) is int for v in value)
            ):
                raise ValueError("Неверные координаты ячейки")
            return value[0], value[1]

        if not isinstance(data, dict) or data.get("version") not in (1, 2):
            raise ValueError("Неизвестный формат лабиринта")
        width, height = data.get("width"), data.get("height")
        if type(width) is not int or type(height) is not int:
            raise ValueError("Неверный размер лабиринта")
        maze = cls(width, height)
        maze.right = unpack(data.get("right"), height, width - 1)
        maze.bottom = unpack(data.get("bottom"), height - 1, width)
        maze.start, maze.finish = pair(data.get("start")), pair(data.get("finish"))
        maze.finish_size = pair(data.get("finish_size", [1, 1]))
        maze.rules = data.get("rules", "")
        if maze.rules not in RULES:
            raise ValueError("Неизвестные правила лабиринта")
        (x, y), (w, h) = maze.finish, maze.finish_size
        if w < 1 or h < 1:
            raise ValueError("Неверный размер финиша")
        maze._check_cell(maze.start)
        maze._check_cell(maze.finish)
        maze._check_cell((x + w - 1, y + h - 1))
        if maze.start in maze.goal_cells():
            raise ValueError("Старт и финиш совпадают")
        return maze
