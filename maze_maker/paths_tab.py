"""Вкладка, где видно, как разные алгоритмы проходят лабиринт."""

from __future__ import annotations

import threading
import tkinter as tk
from collections.abc import Callable
from tkinter import font as tkfont
from tkinter import ttk

from .algorithms import KNOWN_MAP, ROBOT, Algorithm, Run
from .model import Cell, Maze
from .scene import (
    FINISH_COLOR,
    MIN_POST_CELL,
    POST_BORDER,
    POST_COLOR,
    START_COLOR,
    WALL_COLOR,
    build_scene,
    fit,
    wall_pixels,
)
from .view import HINT_COLOR, MazeView

VISIT_COLORS = ("#fde68a", "#fbbf24", "#f08c00")  # один проезд, два, три и больше
ROBOT_COLOR = "#7c3aed"
GROUPS = (("Робот без карты", ROBOT), ("Карта известна заранее", KNOWN_MAP))
ALGORITHMS = [algorithm for _, group in GROUPS for algorithm in group]
FIRST = "Заливка (flood fill)"
COLUMNS = (("steps", "Шагов"), ("turns", "Поворотов"), ("seen", "Осмотрено"))
TOOLS = (("Нет", ""), ("Стены", "walls"), ("Старт", "start"), ("Финиш", "finish"))
SPEEDS = {"Медленно": 4, "Средне": 15, "Быстро": 60}  # кадров в секунду
LONGEST = 900  # кадров; более длинный показ на быстрой скорости идёт через несколько


class PathsTab(MazeView):
    """Таблица алгоритмов и лабиринт с путём выбранного.

    Кадр - одна осмотренная ячейка или один шаг пути; первый кадр - старт. Всё считается,
    только когда вкладка открыта. Мышь обрабатывает App: он меняет лабиринт программы и
    сообщает об этом через set_maze.
    """

    def __init__(self, parent: tk.Misc, undo: Callable[[], None], redo: Callable[[], None]):
        super().__init__(parent)
        self.source: Maze | None = None  # лабиринт программы, его могут менять
        self.maze: Maze | None = None  # копия, для которой посчитаны пути
        self.distances: dict[Cell, int] = {}
        self.runs: dict[str, Run] = {}
        self.ready: dict[str, Run] | None = None  # результат фонового расчёта
        self.worker: threading.Thread | None = None
        self.name = FIRST
        self.frame = 0  # сколько кадров показано
        self.timer: str | None = None
        self.visits: dict[Cell, int] = {}
        self.tiles: dict[Cell, int] = {}
        self.drawn: set[frozenset] = set()  # проходы, по которым линия уже проведена
        self.line = (0, "")  # толщина и цвет пути

        self.tool = tk.StringVar(value="")
        self.show_distances = tk.BooleanVar(value=False)
        self.speed = tk.StringVar(value="Средне")
        self.about = tk.StringVar()
        self.result = tk.StringVar()
        self.progress = tk.StringVar()
        self._build_panel()
        self._build_canvas(undo, redo)
        self.bind("<Map>", lambda _: self._update())
        self.bind("<Unmap>", lambda _: self.pause())

    def set_maze(self, maze: Maze) -> None:
        """Сообщает о новом или изменённом лабиринте."""
        self.source = maze
        if self.winfo_ismapped():
            self._update()

    # --- построение ------------------------------------------------------

    def _build_panel(self) -> None:
        ratio = self.winfo_fpixels("1i") / 96
        panel = ttk.Frame(self, padding=12)
        panel.pack(side="left", fill="y")
        # Высота строк таблицы сама под размер шрифта не подстраивается.
        style = ttk.Style(self)
        line = tkfont.nametofont("TkDefaultFont").metrics("linespace")
        style.configure("Paths.Treeview", rowheight=line + round(6 * ratio))

        rows = len(ALGORITHMS) + len(GROUPS)
        table = ttk.Treeview(
            panel,
            columns=[key for key, _ in COLUMNS],
            height=rows,
            selectmode="browse",
            style="Paths.Treeview",
        )
        table.heading("#0", text="Алгоритм", anchor="w")
        table.column("#0", width=round(200 * ratio), stretch=False)
        for key, label in COLUMNS:
            table.heading(key, text=label, anchor="e")
            table.column(key, width=round(76 * ratio), anchor="e", stretch=False)
        for title, group in GROUPS:
            table.insert("", "end", iid=title, text=title, open=True)
            for algorithm in group:
                table.insert(title, "end", iid=algorithm.name, text=algorithm.name)
        table.selection_set(self.name)
        table.bind("<<TreeviewSelect>>", lambda _: self._on_select())
        table.pack(fill="x")
        self.table = table

        wrap = round(420 * ratio)
        ttk.Label(panel, textvariable=self.result, wraplength=wrap).pack(anchor="w", pady=(12, 0))
        ttk.Label(panel, textvariable=self.about, wraplength=wrap, foreground=HINT_COLOR).pack(
            anchor="w", pady=(6, 0)
        )

        self.legends = []
        for labels in (("был один раз", "два", "три и больше"), ("осмотренная ячейка",)):
            legend = ttk.Frame(panel)
            for color, label in zip(VISIT_COLORS, labels):
                side = round(14 * ratio)
                tk.Frame(legend, width=side, height=side, background=color).pack(side="left")
                ttk.Label(legend, text=label).pack(side="left", padx=(4, 12))
            self.legends.append(legend)

        self.player = ttk.LabelFrame(panel, text="Движение", padding=8)
        self.player.pack(fill="x", pady=(16, 0))
        self.slider = ttk.Scale(self.player, from_=1, to=2, command=self._on_slide)
        self.slider.pack(fill="x")
        ttk.Label(self.player, textvariable=self.progress).pack(anchor="w", pady=(4, 0))
        buttons = ttk.Frame(self.player)
        buttons.pack(fill="x", pady=(8, 0))
        ttk.Button(buttons, text="◀", width=4, command=lambda: self.step(-1)).pack(side="left")
        self.play_button = ttk.Button(buttons, command=self.toggle)
        self.play_button.pack(side="left", expand=True, fill="x", padx=6)
        ttk.Button(buttons, text="▶", width=4, command=lambda: self.step(1)).pack(side="left")
        speeds = ttk.Frame(self.player)
        speeds.pack(fill="x", pady=(8, 0))
        for label in SPEEDS:
            ttk.Radiobutton(speeds, text=label, value=label, variable=self.speed).pack(
                side="left", padx=(0, 10)
            )
        self.pause()

    def _build_canvas(self, undo: Callable[[], None], redo: Callable[[], None]) -> None:
        # Под рисунком место есть, а панель слева на невысоком экране уже заполнена.
        bar = ttk.Frame(self, padding=8)
        bar.pack(side="bottom", fill="x")
        bar.columnconfigure(0, weight=1)
        check = ttk.Checkbutton(
            bar, text="Расстояния от финиша", variable=self.show_distances, command=self.draw
        )
        info = ttk.Label(bar, textvariable=self.cell_info, foreground=HINT_COLOR)
        tools = ttk.Frame(bar)
        ttk.Label(tools, text="Правка:").pack(side="left")
        for label, value in TOOLS:
            ttk.Radiobutton(
                tools, text=label, value=value, variable=self.tool, command=self.update_cursor
            ).pack(side="left", padx=(4, 0))
        travel = ttk.Frame(bar)
        ttk.Button(travel, text="Отменить", command=undo).pack(side="left")
        ttk.Button(travel, text="Повторить", command=redo).pack(side="left", padx=(6, 0))
        self.bar_items = (check, info, tools, travel)
        bar.bind("<Configure>", lambda event: self._arrange_bar(event.width))

        self.canvas = tk.Canvas(self, background="white", highlightthickness=0)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda _: self.draw())

    def _arrange_bar(self, width: int) -> None:
        """Ставит управление в два столбца, а в узком окне - в один."""
        _, _, tools, travel = self.bar_items
        columns = 2 if width >= tools.winfo_reqwidth() + travel.winfo_reqwidth() + 40 else 1
        for index, item in enumerate(self.bar_items):
            row, column = divmod(index, columns)
            item.grid(row=row, column=column, sticky="e" if column else "w", pady=2)

    # --- расчёт ----------------------------------------------------------

    @property
    def with_distances(self) -> bool:
        return self.show_distances.get()

    @property
    def shortest(self) -> int | None:
        """Длина кратчайшего пути, если он есть."""
        return self.distances.get(self.maze.start)

    @property
    def algorithm(self) -> Algorithm:
        return next(algorithm for algorithm in ALGORITHMS if algorithm.name == self.name)

    @property
    def run(self) -> Run | None:
        return self.runs.get(self.name)

    @property
    def total(self) -> int:
        """Число кадров у выбранного алгоритма."""
        return len(self.run.explored) + len(self.run.path) if self.run else 0

    def _update(self) -> None:
        if self.source is None or self.source == self.maze:
            return
        self.pause()
        self.maze = self.source.copy()
        self.distances = self.maze.distances()
        self.runs = {}
        if self.worker is None:
            self._calculate()
        if not self.runs:  # новые стены видны сразу, а пути появятся, когда будут готовы
            self._show_run()

    def _calculate(self) -> None:
        """Считает пути в фоне. Расчёт всегда один: при рисовании стен они бы копились."""
        maze = self.maze
        self.ready = None

        def work() -> None:
            runs = {}
            for algorithm in ALGORITHMS:
                if self.maze is not maze:  # пока считали, лабиринт сменился
                    return
                runs[algorithm.name] = algorithm.run(maze)
            self.ready = runs

        # На поле 100x100 расчёт занимает секунды, а на обычном он готов сразу.
        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()
        self.worker.join(0.2)
        self._wait_for_runs(maze)

    def _wait_for_runs(self, maze: Maze) -> None:
        if self.worker.is_alive():
            self.after(30, self._wait_for_runs, maze)
            return
        self.worker = None
        if self.maze is not maze:
            self._calculate()
        elif self.ready:
            self.runs, self.ready = self.ready, None
            self._show_run()

    # --- отображение -----------------------------------------------------

    def _on_select(self) -> None:
        name = self.table.selection()[0] if self.table.selection() else ""
        if name == self.name:
            return
        if name not in {algorithm.name for algorithm in ALGORITHMS}:  # заголовок группы
            self.table.selection_set(self.name)
            return
        self.pause()
        self.name = name
        self._show_run()

    def _show_run(self) -> None:
        """Показывает таблицу и готовый путь выбранного алгоритма."""
        for algorithm in ALGORITHMS:
            run = self.runs.get(algorithm.name)
            values = ("", "", "")
            if run:
                values = (run.steps, run.turns, run.seen) if run.reached else ("—", "—", run.seen)
            self.table.item(algorithm.name, values=values)
        self.about.set(self.algorithm.text)
        self.result.set(self._describe())
        robot = self.algorithm in ROBOT
        for legend, visible in zip(self.legends, (robot, not robot)):
            if visible:
                legend.pack(anchor="w", pady=(10, 0), before=self.player)
            else:
                legend.pack_forget()
        self.slider.config(to=max(2, self.total))
        self.frame = self.total
        self.draw()

    def _describe(self) -> str:
        run = self.run
        if run is None:
            return "Считаю пути…"
        seen = f"Осмотрено ячеек: {run.seen} из {self.maze.width * self.maze.height}."
        if self.shortest is None:
            return f"Пути от старта до финиша нет. {seen}"
        if not run.reached:
            return f"Финиш не найден: робот ходит по кругу. {seen}"
        extra = run.steps - self.shortest
        compare = f"на {extra} больше кратчайшего пути" if extra else "это кратчайший путь"
        return f"Шагов: {run.steps}, {compare}. Поворотов: {run.turns}. {seen}"

    def draw(self) -> None:
        """Рисует лабиринт и показанные кадры заново."""
        canvas = self.canvas
        canvas.delete("all")
        if self.maze is None:
            return
        self.scale, self.origin = fit(self.maze, canvas.winfo_width(), canvas.winfo_height())
        self.show_cell_info(None)
        scene = build_scene(self.maze, show_distances=self.with_distances and self.readable)
        self.line = (max(1, round(scene.solution_width * self.scale)), scene.solution_color)
        (x, y), r = scene.start, scene.start_radius
        canvas.create_oval(
            *self._to_screen(x - r, y - r),
            *self._to_screen(x + r, y + r),
            fill=START_COLOR,
            outline="",
            tags="base",
        )
        points = [value for point in scene.finish for value in self._to_screen(*point)]
        canvas.create_polygon(*points, fill=FINISH_COLOR, tags="base")
        show_posts = self.scale >= MIN_POST_CELL
        half = wall_pixels(self.scale, show_posts)
        for x0, y0, x1, y1 in scene.walls:
            canvas.create_line(
                *self._to_screen(x0, y0),
                *self._to_screen(x1, y1),
                width=2 * half,
                fill=WALL_COLOR,
                capstyle="projecting",
                tags="base",
            )
        if show_posts:
            border = max(1, round(POST_BORDER * self.scale))
            # tkinter ведёт контур по середине линии; сдвиг оставляет его внутри столбика.
            near, far = half - border // 2, half - (border + 1) // 2
            for post in scene.posts:
                x, y = self._to_screen(*post)
                canvas.create_rectangle(
                    x - near,
                    y - near,
                    x + far,
                    y + far,
                    fill=POST_COLOR,
                    outline=WALL_COLOR,
                    width=border,
                    tags="base",
                )
        font = ("Arial", -round(scene.number_size * self.scale))  # минус - размер в пикселях
        for number in scene.numbers:
            canvas.create_text(
                *self._to_screen(number.x, number.y),
                text=number.text,
                fill=number.color,
                font=font,
                tags=("base", "number"),
            )
        self._restart_frames(self.frame)

    def _restart_frames(self, frame: int) -> None:
        self.canvas.delete("frame")
        self.visits, self.tiles, self.drawn = {}, {}, set()
        self.frame = 0
        self.show_frame(frame)

    def show_frame(self, frame: int) -> None:
        """Показывает первые frame кадров; вперёд дорисовывает только новое."""
        frame = max(min(1, self.total), min(frame, self.total))
        if frame < self.frame:
            self._restart_frames(frame)
            return
        run = self.run
        before = len(run.explored) if run else 0
        for index in range(self.frame, frame):
            if index < before:
                self._visit(run.explored[index])
                continue
            index -= before
            if not before:  # робот осматривает ячейки, проезжая по ним
                self._visit(run.path[index])
            if index:
                self._connect(run.path[index - 1], run.path[index])
        self.frame = frame
        self.slider.set(frame)
        self._show_position()

    def _visit(self, cell: Cell) -> None:
        self.visits[cell] = count = self.visits.get(cell, 0) + 1
        color = VISIT_COLORS[min(count, len(VISIT_COLORS)) - 1]
        if cell in self.tiles:
            self.canvas.itemconfig(self.tiles[cell], fill=color)
            return
        x, y = cell
        tile = self.canvas.create_rectangle(
            *self._to_screen(x, y),
            *self._to_screen(x + 1, y + 1),
            fill=color,
            outline="",
            tags="frame",
        )
        self.canvas.tag_lower(tile)
        self.tiles[cell] = tile

    def _connect(self, a: Cell, b: Cell) -> None:
        passage = frozenset((a, b))
        if passage in self.drawn:
            return
        self.drawn.add(passage)
        width, color = self.line
        line = self.canvas.create_line(
            *self._to_screen(a[0] + 0.5, a[1] + 0.5),
            *self._to_screen(b[0] + 0.5, b[1] + 0.5),
            width=width,
            fill=color,
            capstyle="projecting",
            tags="frame",
        )
        self.canvas.tag_lower(line, "base")

    def _show_position(self) -> None:
        """Отмечает последнюю показанную ячейку и пишет номер кадра."""
        self.canvas.delete("robot")
        run = self.run
        if run is None or not self.frame:
            self.progress.set("")
            return
        before = len(run.explored)
        if self.frame <= before:
            cell = run.explored[self.frame - 1]
            self.progress.set(f"Осмотр: ячейка {self.frame} из {before}")
        else:
            step = self.frame - before - 1
            cell = run.path[step]
            self.progress.set(f"Путь: шаг {step} из {run.steps}")
        if self.frame < self.total or not run.reached:
            x, y, r = cell[0] + 0.5, cell[1] + 0.5, 0.25
            look = {"fill": ROBOT_COLOR, "outline": "white"}
            if self.canvas.find_withtag("number"):  # кольцо, чтобы не закрыть число
                r = 0.38
                look = {"outline": ROBOT_COLOR, "width": max(2, round(0.08 * self.scale))}
            self.canvas.create_oval(
                *self._to_screen(x - r, y - r),
                *self._to_screen(x + r, y + r),
                **look,
                tags=("frame", "robot"),
            )

    # --- движение --------------------------------------------------------

    def _on_slide(self, value: str) -> None:
        frame = round(float(value))
        if self.run and frame != self.frame:  # совпадает, когда ползунок сдвинула программа
            self.pause()
            self.show_frame(frame)

    def step(self, change: int) -> None:
        self.pause()
        self.show_frame(self.frame + change)

    def toggle(self) -> None:
        if self.timer:
            self.pause()
        elif self.run:
            if self.frame >= self.total:
                self.show_frame(1)
            self.play_button.config(text="Пауза")
            self._schedule()

    def pause(self) -> None:
        if self.timer:
            self.after_cancel(self.timer)
            self.timer = None
        self.play_button.config(text="Показать по шагам")

    def _schedule(self) -> None:
        self.timer = self.after(round(1000 / SPEEDS[self.speed.get()]), self._tick)

    def _tick(self) -> None:
        jump = 1
        if self.speed.get() == "Быстро":
            jump = max(1, round(self.total / LONGEST))
        self.show_frame(self.frame + jump)
        if self.frame < self.total:
            self._schedule()
        else:
            self.pause()
