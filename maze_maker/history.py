"""Отмена и повтор изменений лабиринта."""

from __future__ import annotations

from .model import Maze

LIMIT = 100


class History:
    """Текущий лабиринт и его прошлые состояния.

    Перед изменением вызывается ``checkpoint``; пустые правки не запоминаются.
    """

    def __init__(self, maze: Maze):
        self.maze = maze
        self._saved = maze.copy()
        self._undo: list[Maze] = []
        self._redo: list[Maze] = []

    @property
    def modified(self) -> bool:
        """Есть ли изменения с последнего сохранения."""
        return self.maze != self._saved

    def mark_saved(self) -> None:
        self._saved = self.maze.copy()

    def checkpoint(self) -> None:
        if not self._undo or self._undo[-1] != self.maze:
            self._undo.append(self.maze.copy())
            del self._undo[:-LIMIT]
        self._redo.clear()

    def replace(self, maze: Maze) -> None:
        self.checkpoint()
        self.maze = maze

    def reset(self, maze: Maze) -> None:
        """Начинает с нового сохранённого лабиринта, например открытого из файла.

        Прежняя история забывается: иначе отмена вернула бы другой лабиринт, и
        сохранение записало бы его в открытый файл.
        """
        self.maze = maze
        self._undo.clear()
        self._redo.clear()
        self.mark_saved()

    def undo(self) -> bool:
        return self._step(self._undo, self._redo)

    def redo(self) -> bool:
        return self._step(self._redo, self._undo)

    def _step(self, source: list[Maze], target: list[Maze]) -> bool:
        while source:
            maze = source.pop()
            if maze != self.maze:
                target.append(self.maze)
                self.maze = maze
                return True
        return False
