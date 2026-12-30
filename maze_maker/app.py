"""Графический интерфейс на tkinter."""

from __future__ import annotations

import queue
import sys
import threading
import tkinter as tk
import traceback
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from PIL import ImageTk

from .export import export, load_html, render_image, save_html
from .generator import (
    central_finishes,
    generate,
    generate_central,
    generate_micromouse,
    generate_with_length,
    length_bounds,
    micromouse_entrances,
)
from .help import HelpTab
from .history import History
from .model import MAX_SIZE, MIN_SIZE, Cell, Maze
from .routes import loop_count, straights
from .rules import MAX_SIDE, Issue, check, default_goal, default_routes
from .scene import MARGIN, WALL_WIDTH, number_size

HOVER_COLOR = "#f59e0b"
ISSUE_COLOR = "#e11d48"
HINT_COLOR = "#52606d"
MIN_FONT = 7  # мельче числа на экране не прочитать
HINTS = {
    "walls": "Щёлкните между ячейками: стена появится или исчезнет.",
    "start": "Щёлкните ячейку, которая станет стартом (зелёный круг).",
    "finish": "Щёлкните ячейку, которая станет финишем (красный ромб).",
}

MODES = {
    "": "Обычный лабиринт",
    "small": "Micromouse, малое поле",
    "classic": "Micromouse 16×16",
    "half": "Micromouse до 32×32",
}
DEFAULT_SIDE = {"": 20, "small": 11, "classic": 16, "half": 32}
FORMATS = {"PNG": "Картинка PNG", "PDF": "Документ PDF", "JPG": "Картинка JPG"}

Wall = tuple[Cell, Cell]


def wall_at(maze: Maze, x: float, y: float) -> Wall | None:
    """Внутренняя стена рядом с точкой (координаты в ячейках) или None."""
    line_x, line_y = round(x), round(y)
    dx, dy = abs(x - line_x), abs(y - line_y)
    # У середины ячейки и у перекрёстка линий неясно, какая стена имеется в виду.
    if min(dx, dy) > 0.35 or max(dx, dy) < 0.15:
        return None
    if dx < dy:
        a, b = (line_x - 1, int(y // 1)), (line_x, int(y // 1))
    else:
        a, b = (int(x // 1), line_y - 1), (int(x // 1), line_y)
    return (a, b) if maze.contains(a) and maze.contains(b) else None


class App(ttk.Frame):
    def __init__(self, root: tk.Tk):
        super().__init__(root)
        self.root = root
        self.history = History(generate(20, 20))
        self.file: Path | None = None
        self.scale = 1  # пикселей в ячейке
        self.origin = (0, 0)  # левый верхний угол лабиринта на холсте
        self.drag_state: bool | None = None  # ставим (True) или убираем (False) стены
        self.drag_point = (0.0, 0.0)
        self.busy = False
        self.showing_error = False
        self.results: queue.Queue = queue.Queue()

        self.mode = tk.StringVar(value=MODES[""])
        self.goal_vars = {name: tk.StringVar() for name in ("x", "y", "width", "height")}
        self.goal_centered = True  # финиш сам держится середины поля, пока его не задали
        # То же для обходов и прямых: пока их не изменили, они зависят от размера поля.
        self.route_vars = {name: tk.StringVar() for name in ("loops", "straights", "length")}
        self.routes_default = True
        self.updating = False
        self.stats = tk.StringVar()
        self.issues: list[Issue] = []
        self.width_var = tk.StringVar(value="20")
        self.height_var = tk.StringVar(value="20")
        self.use_length = tk.BooleanVar(value=False)
        self.length_var = tk.StringVar(value="100")
        self.random_ends = tk.BooleanVar(value=False)
        self.central = tk.BooleanVar(value=False)
        self.tool = tk.StringVar(value="walls")
        self.show_solution = tk.BooleanVar(value=False)
        self.show_distances = tk.BooleanVar(value=False)
        self.distances: dict[Cell, int] = {}
        self.cell_info = tk.StringVar()
        self.export_dialog: ExportDialog | None = None
        self.length_hint = tk.StringVar()
        self.tool_hint = tk.StringVar()
        self.status = tk.StringVar()

        self._build_menu()
        self.tabs = ttk.Notebook(self)
        self.tabs.pack(fill="both", expand=True)
        self.maze_tab = ttk.Frame(self.tabs)
        self.help_tab = HelpTab(self.tabs)
        self.tabs.add(self.maze_tab, text="Лабиринт")
        self.tabs.add(self.help_tab, text="Help")
        self._build_panel()
        self._build_canvas()
        root.protocol("WM_DELETE_WINDOW", self.close)
        options = (self.use_length, self.random_ends, self.central)
        for var in (self.width_var, self.height_var):
            var.trace_add("write", lambda *_: self._on_size_change())
        for var in self.goal_vars.values():
            var.trace_add("write", lambda *_: self._on_goal_change())
        for var in self.route_vars.values():
            var.trace_add("write", lambda *_: self._on_routes_change())
        for var in options:
            var.trace_add("write", lambda *_: self._update_length_hint())
        self._show_mode()
        self.refresh()
        self._update_tool()

    @property
    def maze(self) -> Maze:
        return self.history.maze

    # --- построение окна -------------------------------------------------

    def _build_menu(self) -> None:
        menu = tk.Menu(self.root)
        file_menu = tk.Menu(menu, tearoff=False)
        file_menu.add_command(label="Открыть…", accelerator="Ctrl+O", command=self.open)
        file_menu.add_command(label="Сохранить", accelerator="Ctrl+S", command=self.save)
        file_menu.add_command(label="Сохранить как…", command=self.save_as)
        file_menu.add_separator()
        file_menu.add_command(label="Экспорт в картинку или PDF…", command=self.export)
        file_menu.add_separator()
        file_menu.add_command(label="Выход", command=self.close)
        edit_menu = tk.Menu(menu, tearoff=False)
        edit_menu.add_command(label="Отменить", accelerator="Ctrl+Z", command=self.undo)
        edit_menu.add_command(label="Повторить", accelerator="Ctrl+Y", command=self.redo)
        menu.add_cascade(label="Файл", menu=file_menu)
        menu.add_cascade(label="Правка", menu=edit_menu)
        menu.add_command(label="Help", command=self.show_help)
        self.root.config(menu=menu)
        self.root.bind_all("<Control-KeyPress>", self._on_shortcut)
        self.root.bind_all("<F1>", lambda _: self.show_help())

    def show_help(self) -> None:
        self.tabs.select(self.help_tab)

    @property
    def with_distances(self) -> bool:
        """Расстояния на экране - дополнение к решению."""
        return self.show_solution.get() and self.show_distances.get()

    def _on_shortcut(self, event: tk.Event) -> None:
        # В Windows keycode - код клавиши, не зависящий от раскладки: сочетания
        # должны работать и в русской, где keysym был бы кириллическим.
        actions = {"z": self.undo, "y": self.redo, "s": self.save, "o": self.open}
        key = chr(event.keycode) if sys.platform == "win32" else event.keysym
        action = actions.get(key.lower())
        if action and not self.locked:
            action()

    @property
    def locked(self) -> bool:
        """Идёт действие, во время которого лабиринт нельзя менять или подменять."""
        dialog = self.export_dialog is not None and self.export_dialog.winfo_exists()
        return self.busy or self.drag_state is not None or bool(dialog)

    def show_error(self, kind, error, trace) -> None:
        """Сообщает о внутренней ошибке: у .exe нет консоли, где её было бы видно."""
        if self.showing_error:  # ошибка может повторяться при каждой перерисовке
            return
        self.showing_error = True
        details = "".join(traceback.format_exception(kind, error, trace)[-3:])
        messagebox.showerror(
            "Внутренняя ошибка",
            "В программе произошла ошибка. Сохраните лабиринт и перезапустите программу.\n\n"
            + details,
            parent=self.root,
        )
        self.showing_error = False

    def _build_panel(self) -> None:
        panel = ttk.Frame(self.maze_tab, padding=12)
        panel.pack(side="left", fill="y")

        choice = ttk.Combobox(
            panel, textvariable=self.mode, values=list(MODES.values()), state="readonly"
        )
        choice.pack(fill="x", pady=(0, 10))
        choice.bind("<<ComboboxSelected>>", lambda _: self._on_mode_change())

        size = ttk.LabelFrame(panel, text="Размер, ячеек", padding=8)
        size.pack(fill="x")
        self.size_boxes = self._number_row(
            size, (("Ширина", self.width_var), ("Высота", self.height_var)), MIN_SIZE, MAX_SIZE
        )

        # Показывается только в режиме, где финиш можно выбрать.
        self.goal_frame = ttk.LabelFrame(
            panel, text="Финиш (от левого нижнего угла)", padding=8
        )
        goal = self.goal_vars
        fields = (("x", "x"), ("y", "y"), ("Шир.", "width"), ("Выс.", "height"))
        self._entry_row(self.goal_frame, [(label, goal[name]) for label, name in fields])

        length = ttk.LabelFrame(panel, text="Длина пути", padding=8)
        length.pack(fill="x", pady=(10, 0))
        self.length_frame = length
        ttk.Checkbutton(length, text="Задать длину, шагов:", variable=self.use_length).grid(
            row=0, column=0, sticky="w"
        )
        self.length_box = ttk.Spinbox(
            length, from_=1, to=MAX_SIZE**2, width=7, textvariable=self.length_var
        )
        self.length_box.grid(row=0, column=1, sticky="e", padx=(8, 0))
        self.random_check = ttk.Checkbutton(
            length, text="Подобрать старт и финиш", variable=self.random_ends
        )
        self.random_check.grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 0))
        ttk.Label(length, textvariable=self.length_hint, wraplength=230, foreground=HINT_COLOR).grid(
            row=2, column=0, columnspan=2, sticky="w", pady=(4, 0)
        )

        self.routes_frame = ttk.LabelFrame(panel, text="Обходные пути и прямые", padding=8)
        routes = self.route_vars
        self._entry_row(
            self.routes_frame,
            (
                ("Обходов", routes["loops"]),
                ("Прямых", routes["straights"]),
                ("от", routes["length"]),
            ),
        )

        self.central_check = ttk.Checkbutton(panel, variable=self.central)
        self.central_check.pack(anchor="w", pady=(10, 0))

        self.generate_button = ttk.Button(panel, text="Сгенерировать", command=self.generate)
        self.generate_button.pack(fill="x", pady=(10, 0), ipady=4)

        tools = ttk.LabelFrame(panel, text="Редактирование", padding=8)
        tools.pack(fill="x", pady=(16, 0))
        modes = ttk.Frame(tools)
        modes.pack(fill="x")
        for label, value in (("Стены", "walls"), ("Старт", "start"), ("Финиш", "finish")):
            ttk.Radiobutton(
                modes, text=label, value=value, variable=self.tool, command=self._update_tool
            ).pack(side="left", padx=(0, 10))
        ttk.Label(tools, textvariable=self.tool_hint, wraplength=230, foreground=HINT_COLOR).pack(
            anchor="w", pady=(4, 0)
        )
        buttons = ttk.Frame(tools)
        buttons.pack(fill="x", pady=(8, 0))
        ttk.Button(buttons, text="Отменить", command=self.undo).pack(
            side="left", expand=True, fill="x"
        )
        ttk.Button(buttons, text="Повторить", command=self.redo).pack(
            side="left", expand=True, fill="x", padx=(6, 0)
        )

        ttk.Checkbutton(
            panel, text="Показать решение", variable=self.show_solution, command=self.refresh
        ).pack(anchor="w", pady=(16, 0))
        self.distances_check = ttk.Checkbutton(
            panel, text="Расстояния от финиша", variable=self.show_distances, command=self.refresh
        )
        self.distances_check.pack(anchor="w", padx=(20, 0), pady=(4, 0))

        files = ttk.Frame(panel)
        # Место под эти кнопки отводится первым: они видны и в невысоком окне.
        files.pack(side="bottom", fill="x", before=choice)
        for row, (label, command) in enumerate(
            (
                ("Открыть…", self.open),
                ("Сохранить в HTML", self.save),
                ("Экспорт в PNG / PDF…", self.export),
            )
        ):
            ttk.Button(files, text=label, command=command).grid(
                row=row // 2, column=row % 2, columnspan=1 + row // 2, sticky="ew", pady=(6, 0)
            )
        files.columnconfigure(1, weight=1)

    @staticmethod
    def _entry_row(parent: ttk.LabelFrame, fields) -> None:
        """Добавляет в одну строку несколько узких полей с подписями."""
        for label, var in fields:
            ttk.Label(parent, text=label).pack(side="left")
            ttk.Entry(parent, width=3, textvariable=var).pack(side="left", padx=(3, 8))

    @staticmethod
    def _number_row(parent: ttk.LabelFrame, fields, low: int, high: int) -> list[ttk.Spinbox]:
        """Добавляет строку из подписанных числовых полей."""
        boxes = []
        row = parent.grid_size()[1]
        for i, (label, var) in enumerate(fields):
            ttk.Label(parent, text=label).grid(row=row, column=2 * i, sticky="w", pady=2)
            box = ttk.Spinbox(parent, from_=low, to=high, width=4, textvariable=var)
            box.grid(row=row, column=2 * i + 1, padx=(6, 12), pady=2, sticky="w")
            boxes.append(box)
        return boxes

    def _build_canvas(self) -> None:
        # Сведения о лабиринте под рисунком: на панели для них мало места.
        bar = ttk.Frame(self.maze_tab, padding=(12, 8))
        bar.pack(side="bottom", fill="x")
        line = ttk.Frame(bar)
        line.pack(fill="x")
        ttk.Label(line, textvariable=self.status).pack(side="left")
        ttk.Label(line, textvariable=self.cell_info, foreground=HINT_COLOR).pack(side="right")
        self.stats_label = ttk.Label(bar, textvariable=self.stats)
        self.rules_label = ttk.Label(bar, justify="left")
        self.rules_label.bind(
            "<Configure>", lambda e: self.rules_label.config(wraplength=max(200, e.width))
        )
        self.canvas = tk.Canvas(self.maze_tab, background="white", highlightthickness=0)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda _: self.draw())
        self.canvas.bind("<Button-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.bind("<Motion>", self._on_hover)
        self.canvas.bind("<Leave>", self._on_leave)

    # --- отображение -----------------------------------------------------

    def refresh(self) -> None:
        """Обновляет всё, что зависит от лабиринта."""
        self._check_rules()
        self.distances = self.maze.distances()
        length = self.distances.get(self.maze.start)
        if length is not None:
            status = f"Кратчайший путь: {length}"
            if self.drag_state is None:  # проверка заметно замедлила бы рисование
                works = self.maze.solvable_by_wall_following()
                status += ". Правило руки: " + ("приводит к финишу" if works else "не работает")
            self.status.set(status)
        else:
            self.status.set("Пути от старта до финиша нет")
        name = self.file.name if self.file else "Новый лабиринт"
        self.root.title(f"{'*' if self.history.modified else ''}{name} - Maze Maker")
        self._update_length_hint()
        self.distances_check.config(state="normal" if self.show_solution.get() else "disabled")
        self.draw()

    def draw(self) -> None:
        canvas = self.canvas
        canvas.delete("all")
        maze = self.maze
        view_w, view_h = canvas.winfo_width(), canvas.winfo_height()
        fit = min(view_w / (maze.width + 2 * MARGIN), view_h / (maze.height + 2 * MARGIN))
        self.scale = max(3, min(int(fit), 60))
        self.origin = (
            (view_w - maze.width * self.scale) // 2,
            (view_h - maze.height * self.scale) // 2,
        )
        readable = number_size(maze) * self.scale >= MIN_FONT
        self._show_cell_info(None)
        image = render_image(
            maze, self.show_solution.get(), self.with_distances and readable, self.scale
        )
        self.picture = ImageTk.PhotoImage(image)  # tkinter сам ссылку не хранит
        canvas.create_image(
            self.origin[0] - round(MARGIN * self.scale),
            self.origin[1] - round(MARGIN * self.scale),
            image=self.picture,
            anchor="nw",
        )
        self._draw_issues()

    def _check_rules(self) -> None:
        """Проверяет лабиринт по его правилам и пишет итог под рисунком."""
        self.issues = check(self.maze)
        if not self.maze.rules:
            self.stats_label.pack_forget()
            self.rules_label.pack_forget()
            return
        self.stats_label.pack(fill="x", pady=(4, 0))
        self.rules_label.pack(fill="x", pady=(4, 0))
        self._update_stats()
        broken = [issue.text for issue in self.issues if issue.severe]
        notes = [issue.text for issue in self.issues if not issue.severe]
        text = "Правила micromouse " + ("нарушены: " + " ".join(broken) if broken else "соблюдены.")
        if notes:
            text += " Замечания: " + " ".join(notes)
        self.rules_label.config(text=text, foreground=ISSUE_COLOR if broken else "#237a46")

    def _update_stats(self) -> None:
        """Пишет, сколько в лабиринте обходных путей и длинных прямых."""
        if not self.maze.rules:
            return
        lengths = [len(run) for run in straights(self.maze)]
        text = f"Обходных путей: {loop_count(self.maze)}."
        try:
            least = int(self.route_vars["length"].get())
        except ValueError:
            pass
        else:
            text += f" Прямых от {least} ячеек: {sum(n >= least for n in lengths)}."
        self.stats.set(f"{text} Самая длинная: {max(lengths, default=0)}.")

    def _draw_issues(self) -> None:
        """Обводит на экране ячейки и столбики, нарушающие правила."""
        width = max(2, round(0.08 * self.scale))
        for issue in self.issues:
            color = ISSUE_COLOR if issue.severe else HOVER_COLOR
            for x, y in issue.cells:
                left, top = self._to_screen(x + 0.12, y + 0.12)
                right, bottom = self._to_screen(x + 0.88, y + 0.88)
                self.canvas.create_rectangle(left, top, right, bottom, outline=color, width=width)
            for x, y in issue.posts:
                cx, cy = self._to_screen(x, y)
                r = max(4, 0.22 * self.scale)
                self.canvas.create_oval(cx - r, cy - r, cx + r, cy + r, outline=color, width=width)

    def _show_cell_info(self, cell: Cell | None) -> None:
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
        elif self.with_distances:
            if number_size(self.maze) * self.scale < MIN_FONT:
                info = "Числа не помещаются, наведите мышь."
        self.cell_info.set(info)

    def _to_screen(self, x: float, y: float) -> tuple[float, float]:
        return self.origin[0] + x * self.scale, self.origin[1] + y * self.scale

    def _to_maze(self, event: tk.Event) -> tuple[float, float]:
        return (
            (event.x - self.origin[0]) / self.scale,
            (event.y - self.origin[1]) / self.scale,
        )

    def _update_tool(self) -> None:
        self.tool_hint.set(HINTS[self.tool.get()])
        self.canvas.config(cursor="pencil" if self.tool.get() == "walls" else "hand2")
        self.canvas.delete("hover")

    def _update_length_hint(self) -> None:
        enabled = self.use_length.get()
        state = "normal" if enabled else "disabled"
        self.length_box.config(state=state)
        central = self.central.get()
        rules = self.rules
        free_ends = enabled and not central and not rules
        self.random_check.config(state="normal" if free_ends else "disabled")
        if rules:  # старт и финиш заданы правилами
            self.random_check.grid_remove()
        else:
            self.random_check.grid()
        hint = ""
        if enabled:
            try:
                width, height = self._read_size()
            except ValueError:
                pass
            else:
                if rules:
                    hint = self._micromouse_hint(width, height)
                elif central:
                    hint = self._central_hint(width, height)
                elif self.random_ends.get():
                    hint = f"Возможная длина: от 1 до {width * height - 1}."
                else:
                    low, high = length_bounds(width, height, *self._endpoints(width, height))
                    kind = "нечётная" if low % 2 else "чётная"
                    hint = f"Для этих старта и финиша: {kind}, от {low} до {high}."
        self.length_hint.set(hint)

    def _central_hint(self, width: int, height: int) -> str:
        start = self._endpoints(width, height)[0]
        lows = [
            length_bounds(width, height, start, cell)[0]
            for cell in central_finishes(width, height, start)
        ]
        if not lows:
            return "Старт слишком близко к центру или поле слишком маленькое."
        kind = ""
        if len({low % 2 for low in lows}) == 1:
            kind = "нечётная, " if lows[0] % 2 else "чётная, "
        # Верхняя граница - опытная: дальше построение часто не удаётся.
        high = max(max(lows), width * height // 2)
        return f"Для финиша в центре: {kind}от {min(lows)} до примерно {high}."

    def _micromouse_hint(self, width: int, height: int) -> str:
        try:
            entrances = micromouse_entrances(width, height, *self._read_goal(width, height))
        except ValueError as error:
            return str(error)
        low = min(entrance.low for entrance in entrances)
        high = max(entrance.high for entrance in entrances)
        if self.central.get() and high > width * height // 2:
            high = max(low, width * height // 2)
        kind = ""
        if len({entrance.low % 2 for entrance in entrances}) == 1:
            kind = "нечётная, " if low % 2 else "чётная, "
        return f"До первой ячейки финиша: {kind}от {low} до примерно {high}."

    # --- режимы ----------------------------------------------------------

    @property
    def rules(self) -> str:
        """Правила, выбранные для следующей генерации."""
        return next(rules for rules, label in MODES.items() if label == self.mode.get())

    def _on_mode_change(self) -> None:
        size = DEFAULT_SIDE[self.rules]
        self.goal_centered = True
        self.routes_default = True
        self.central.set(bool(self.rules))
        self.width_var.set(str(size))
        self.height_var.set(str(size))
        self._show_mode()

    def _show_mode(self) -> None:
        """Приводит панель в соответствие с выбранным режимом."""
        rules = self.rules
        for box in self.size_boxes:
            box.config(
                state="disabled" if rules == "classic" else "normal",
                to=MAX_SIDE.get(rules, MAX_SIZE),
            )
        if rules in ("small", "half"):
            self.goal_frame.pack(fill="x", pady=(10, 0), before=self.length_frame)
        else:
            self.goal_frame.pack_forget()
        if rules:
            self.routes_frame.pack(fill="x", pady=(10, 0), before=self.central_check)
        else:
            self.routes_frame.pack_forget()
        self.central_check.config(
            text="Защита от правила руки"
            if rules
            else "Финиш в центре, не проходится\nпо правилу правой/левой руки"
        )
        self._on_size_change()

    def _on_size_change(self) -> None:
        try:
            width, height = self._read_size()
        except ValueError:
            pass
        else:
            if self.goal_centered:
                self._set_goal(*default_goal(self.rules, width, height), height)
            if self.routes_default:
                self._fill(self.route_vars, default_routes(width, height))
        self._update_length_hint()

    def _on_goal_change(self) -> None:
        if not self.updating:
            self.goal_centered = False
            self._update_length_hint()

    def _on_routes_change(self) -> None:
        if not self.updating:
            self.routes_default = False
        self._update_stats()

    def _fill(self, variables: dict[str, tk.StringVar], values) -> None:
        """Заполняет поля от имени программы, а не пользователя."""
        self.updating = True
        for var, value in zip(variables.values(), values):
            var.set(str(value))
        self.updating = False

    def _set_goal(self, corner: Cell, size: tuple[int, int], height: int) -> None:
        """Записывает финиш в поля; на экране y отсчитывается снизу."""
        self._fill(self.goal_vars, (corner[0], height - corner[1] - size[1], *size))

    def _read_goal(self, width: int, height: int) -> tuple[Cell, tuple[int, int]]:
        """Левая верхняя ячейка и размер финиша для выбранного режима."""
        if self.rules == "classic":
            return default_goal(self.rules, width, height)
        try:
            x, y, w, h = (int(var.get()) for var in self.goal_vars.values())
        except ValueError:
            raise ValueError("Координаты и размер финиша должны быть целыми числами.") from None
        if w < 1 or h < 1 or x < 0 or y < 0 or x + w > width or y + h > height:
            raise ValueError("Финиш выходит за границы поля.")
        return (x, height - y - h), (w, h)

    def _read_routes(self) -> dict[str, int]:
        """Настройки обходов и прямых в виде параметров generate_micromouse."""
        try:
            loops, count, length = (int(var.get()) for var in self.route_vars.values())
        except ValueError:
            raise ValueError("Число обходов, прямых и их длина должны быть целыми.") from None
        return {"loops": loops, "straights": count, "straight_length": length}

    # --- генерация -------------------------------------------------------

    def _read_size(self) -> tuple[int, int]:
        try:
            size = int(self.width_var.get()), int(self.height_var.get())
        except ValueError:
            raise ValueError("Ширина и высота должны быть целыми числами.") from None
        most = MAX_SIDE.get(self.rules, MAX_SIZE)
        if not all(MIN_SIZE <= value <= most for value in size):
            raise ValueError(f"Ширина и высота должны быть от {MIN_SIZE} до {most}.")
        return size

    def _endpoints(self, width: int, height: int) -> tuple[Cell, Cell]:
        """Выбранные старт и финиш; при смене размера - противоположные углы."""
        if (width, height) == (self.maze.width, self.maze.height):
            return self.maze.start, self.maze.finish
        return (0, 0), (width - 1, height - 1)

    def generate(self) -> None:
        if self.locked:
            return
        rules = self.rules
        goal, routes = None, {}
        try:
            width, height = self._read_size()
            if rules:
                goal = self._read_goal(width, height)
                routes = self._read_routes()
            length = None
            if self.use_length.get():
                try:
                    length = int(self.length_var.get())
                except ValueError:
                    raise ValueError("Длина пути должна быть целым числом.") from None
        except ValueError as error:
            messagebox.showwarning("Проверьте параметры", str(error), parent=self.root)
            return
        ends = self._endpoints(width, height)
        random_ends = self.random_ends.get()
        central = self.central.get()

        def work() -> None:
            try:
                if goal:
                    result = generate_micromouse(
                        width, height, *goal, length, central, rules, **routes
                    )
                elif central:
                    result = generate_central(width, height, length, ends[0])
                elif length is None:
                    result = generate(width, height, *ends)
                elif random_ends:
                    result = generate_with_length(width, height, length)
                else:
                    result = generate_with_length(width, height, length, *ends)
            except Exception as error:  # показываем в главном потоке
                result = error
            self.results.put(result)

        self.busy = True
        self.generate_button.config(text="Генерация…", state="disabled")
        # Большие лабиринты строятся секунды, окно не должно зависать.
        threading.Thread(target=work, daemon=True).start()
        self._wait_for_result()

    def _wait_for_result(self) -> None:
        try:
            result = self.results.get_nowait()
        except queue.Empty:
            self.after(30, self._wait_for_result)
            return
        self.busy = False
        self.generate_button.config(text="Сгенерировать", state="normal")
        if isinstance(result, Maze):
            self.history.replace(result)
            self.refresh()
        elif isinstance(result, ValueError):
            messagebox.showwarning("Лабиринт не построен", str(result), parent=self.root)
        else:
            messagebox.showerror("Ошибка генерации", repr(result), parent=self.root)

    # --- редактирование --------------------------------------------------

    def _on_press(self, event: tk.Event) -> None:
        if self.locked:
            return
        x, y = self._to_maze(event)
        if self.tool.get() == "walls":
            wall = wall_at(self.maze, x, y)
            if wall:
                self.history.checkpoint()
                self.drag_state = not self.maze.has_wall(*wall)
                self.drag_point = (x, y)
                self.maze.set_wall(*wall, self.drag_state)
                self.refresh()
            return
        cell = (int(x // 1), int(y // 1))
        if self.maze.contains(cell):
            self.history.checkpoint()
            try:
                if self.tool.get() == "start":
                    self.maze.set_start(cell)
                else:
                    self.maze.set_finish(cell)
            except ValueError as error:
                messagebox.showwarning("Так поставить нельзя", str(error), parent=self.root)
                return
            if self.maze.rules and self.maze.rules == self.rules:
                self.goal_centered = False
                self._set_goal(self.maze.finish, self.maze.finish_size, self.maze.height)
            self.refresh()

    def _on_drag(self, event: tk.Event) -> None:
        if self.drag_state is None:
            return
        # Быстрая мышь перескакивает через ячейки, поэтому проходим весь отрезок.
        x0, y0 = self.drag_point
        x1, y1 = self.drag_point = self._to_maze(event)
        steps = max(1, round(max(abs(x1 - x0), abs(y1 - y0)) * 5))
        changed = False
        for i in range(1, steps + 1):
            wall = wall_at(self.maze, x0 + (x1 - x0) * i / steps, y0 + (y1 - y0) * i / steps)
            if wall and self.maze.has_wall(*wall) != self.drag_state:
                self.maze.set_wall(*wall, self.drag_state)
                changed = True
        if changed:
            self.refresh()

    def _on_release(self, _event: tk.Event) -> None:
        if self.drag_state is not None:
            self.drag_state = None
            self.refresh()

    def _on_leave(self, _event: tk.Event) -> None:
        self.canvas.delete("hover")
        self._show_cell_info(None)

    def _on_hover(self, event: tk.Event) -> None:
        """Подсвечивает стену, которую изменит щелчок, и сообщает расстояние."""
        self.canvas.delete("hover")
        x, y = self._to_maze(event)
        self._show_cell_info((int(x // 1), int(y // 1)))
        if self.tool.get() != "walls" or self.busy:
            return
        wall = wall_at(self.maze, x, y)
        if wall:
            (ax, ay), (bx, by) = wall
            end = (bx, by + 1) if ay == by else (bx + 1, by)
            self.canvas.create_line(
                *self._to_screen(bx, by),
                *self._to_screen(*end),
                width=max(2, round(WALL_WIDTH * 1.3 * self.scale)),
                fill=HOVER_COLOR,
                tags="hover",
            )

    def undo(self) -> None:
        self._travel(self.history.undo)

    def redo(self) -> None:
        self._travel(self.history.redo)

    def _travel(self, move) -> None:
        # На вкладке Help правки были бы не видны.
        visible = self.tabs.select() == str(self.maze_tab)
        if visible and not self.locked and move():
            self._show_settings()
            self.refresh()

    def _show_settings(self) -> None:
        """Показывает на панели режим, размер и финиш текущего лабиринта."""
        maze = self.maze
        if self.rules != maze.rules:
            self.mode.set(MODES[maze.rules])
            self.central.set(bool(maze.rules))
            self.routes_default = True
        center = default_goal(maze.rules, maze.width, maze.height)
        self.goal_centered = not maze.rules or (maze.finish, maze.finish_size) == center
        self.width_var.set(str(maze.width))
        self.height_var.set(str(maze.height))
        if maze.rules:
            self._set_goal(maze.finish, maze.finish_size, maze.height)
        self._show_mode()

    # --- файлы -----------------------------------------------------------

    def open(self) -> None:
        if self.locked or not self._confirm_discard():
            return
        name = filedialog.askopenfilename(
            parent=self.root, title="Открыть лабиринт", filetypes=[("Лабиринт HTML", "*.html")]
        )
        if not name:
            return
        try:
            maze = load_html(name)
        except (OSError, ValueError) as error:
            messagebox.showerror("Не удалось открыть файл", str(error), parent=self.root)
            return
        self.history.reset(maze)
        self.file = Path(name)
        self._show_settings()
        self.refresh()

    def save(self) -> bool:
        return self._write(self.file) if self.file else self.save_as()

    def save_as(self) -> bool:
        name = filedialog.asksaveasfilename(
            parent=self.root,
            title="Сохранить лабиринт",
            defaultextension=".html",
            initialfile=self.file.name if self.file else "maze.html",
            filetypes=[("Лабиринт HTML", "*.html")],
        )
        path = self._with_suffix(name, (".html", ".htm")) if name else None
        return self._write(path) if path else False

    def _with_suffix(self, name: str, allowed: tuple[str, ...]) -> Path | None:
        """Дописывает расширение, если его нет в allowed. None - пользователь отказался."""
        path = Path(name)
        if path.suffix.lower() in allowed:
            return path
        path = path.with_name(path.name + allowed[0])
        # Об этом файле системное окно не спрашивало: имя изменилось после него.
        if path.exists() and not messagebox.askyesno(
            "Файл уже есть", f"Заменить файл «{path.name}»?", parent=self.root
        ):
            return None
        return path

    def _write(self, path: Path) -> bool:
        try:
            save_html(self.maze, path, self.show_solution.get(), self.with_distances)
        except OSError as error:
            messagebox.showerror("Не удалось сохранить файл", str(error), parent=self.root)
            return False
        self.file = path
        self.history.mark_saved()
        self.refresh()
        return True

    def export(self) -> None:
        """Спрашивает, что добавить на рисунок, затем имя файла."""
        if self.locked:
            return
        self.export_dialog = ExportDialog(self)

    def export_file(self, kind: str, show_solution: bool, show_distances: bool) -> None:
        """Сохраняет рисунок в формате kind (ключ FORMATS)."""
        suffix = f".{kind.lower()}"
        name = filedialog.asksaveasfilename(
            parent=self.root,
            title="Экспорт лабиринта",
            defaultextension=suffix,
            initialfile=self.file.stem if self.file else "maze",
            filetypes=[(FORMATS[kind], f"*{suffix}")],
        )
        allowed = (suffix, ".jpeg") if kind == "JPG" else (suffix,)
        path = self._with_suffix(name, allowed) if name else None
        if path is None:
            return
        try:
            export(self.maze, path, show_solution, show_distances)
        except (OSError, ValueError) as error:
            messagebox.showerror("Не удалось экспортировать", str(error), parent=self.root)

    def _confirm_discard(self) -> bool:
        """Предлагает сохранить изменения. False - пользователь передумал."""
        if not self.history.modified:
            return True
        answer = messagebox.askyesnocancel(
            "Maze Maker", "Сохранить изменения в лабиринте?", parent=self.root
        )
        return answer is False or (answer is True and self.save())

    def close(self) -> None:
        if self._confirm_discard():
            self.root.destroy()


class ExportDialog(tk.Toplevel):
    """Параметры экспорта. Вначале совпадают с тем, что видно на экране."""

    def __init__(self, app: App):
        super().__init__(app.root)
        self.app = app
        self.title("Экспорт")
        self.resizable(False, False)
        self.transient(app.root)
        self.solution = tk.BooleanVar(self, value=app.show_solution.get())
        self.distances = tk.BooleanVar(self, value=app.with_distances)
        self.format = tk.StringVar(self, value="PNG")

        body = ttk.Frame(self, padding=16)
        body.pack()
        ttk.Label(body, text="Формат:").pack(anchor="w")
        formats = ttk.Frame(body)
        formats.pack(anchor="w", pady=(8, 12))
        for kind in FORMATS:
            ttk.Radiobutton(formats, text=kind, value=kind, variable=self.format).pack(
                side="left", padx=(0, 12)
            )
        ttk.Label(body, text="Добавить на рисунок:").pack(anchor="w")
        ttk.Checkbutton(body, text="Решение", variable=self.solution).pack(anchor="w", pady=(8, 0))
        ttk.Checkbutton(
            body, text="Расстояния от финиша до всех ячеек", variable=self.distances
        ).pack(anchor="w", pady=(4, 0))
        buttons = ttk.Frame(body)
        buttons.pack(anchor="e", pady=(16, 0))
        proceed = ttk.Button(buttons, text="Выбрать файл…", command=self.accept)
        proceed.pack(side="left")
        ttk.Button(buttons, text="Отмена", command=self.destroy).pack(side="left", padx=(8, 0))
        self.bind("<Return>", lambda _: self.accept())
        self.bind("<Escape>", lambda _: self.destroy())
        self.geometry(f"+{app.root.winfo_rootx() + 80}+{app.root.winfo_rooty() + 80}")
        self.wait_visibility()
        self.grab_set()
        proceed.focus_set()

    def accept(self) -> None:
        options = self.format.get(), self.solution.get(), self.distances.get()
        self.destroy()
        self.app.export_file(*options)


def main() -> None:
    if sys.platform == "win32":
        import ctypes

        # Без этого на экранах с масштабом больше 100% окно размыто.
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    root = tk.Tk()
    # Отступы и размеры заданы для 96 точек на дюйм.
    ratio = root.winfo_fpixels("1i") / 96
    app = App(root)
    root.report_callback_exception = app.show_error
    app.pack(fill="both", expand=True)
    root.update_idletasks()
    # Запас - на поля и подсказки, которые появляются в режимах micromouse.
    least = app.maze_tab.winfo_reqheight() + round(130 * ratio)
    # Заголовок, меню и панель задач тоже занимают место, поэтому окно ставим сами:
    # система может открыть его так, что низ уйдёт за край экрана.
    height = min(max(least, round(800 * ratio)), root.winfo_screenheight() - round(130 * ratio))
    width = round(1080 * ratio)
    left = max(0, (root.winfo_screenwidth() - width) // 2)
    root.geometry(f"{width}x{height}+{left}+{round(8 * ratio)}")
    root.minsize(round(760 * ratio), min(least, height))
    root.mainloop()
