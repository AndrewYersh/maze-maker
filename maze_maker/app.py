"""Графический интерфейс на tkinter."""

from __future__ import annotations

import queue
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from PIL import ImageTk

from .export import export, load_html, render_image, save_html
from .generator import generate, generate_with_length, length_bounds
from .history import History
from .model import MAX_SIZE, MIN_SIZE, Cell, Maze
from .scene import MARGIN, WALL_WIDTH

HOVER_COLOR = "#f59e0b"
HINTS = {
    "walls": "Щёлкните между ячейками, чтобы поставить или убрать стену. "
    "Можно вести мышь с нажатой кнопкой.",
    "start": "Щёлкните ячейку, которая станет стартом (зелёный круг).",
    "finish": "Щёлкните ячейку, которая станет финишем (красный ромб).",
}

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
        self.results: queue.Queue = queue.Queue()

        self.width_var = tk.StringVar(value="20")
        self.height_var = tk.StringVar(value="20")
        self.use_length = tk.BooleanVar(value=False)
        self.length_var = tk.StringVar(value="100")
        self.random_ends = tk.BooleanVar(value=False)
        self.tool = tk.StringVar(value="walls")
        self.show_solution = tk.BooleanVar(value=False)
        self.length_hint = tk.StringVar()
        self.tool_hint = tk.StringVar()
        self.status = tk.StringVar()

        self._build_menu()
        self._build_panel()
        self._build_canvas()
        root.protocol("WM_DELETE_WINDOW", self.close)
        for var in (self.width_var, self.height_var, self.use_length, self.random_ends):
            var.trace_add("write", lambda *_: self._update_length_hint())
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
        self.root.config(menu=menu)
        self.root.bind_all("<Control-KeyPress>", self._on_shortcut)

    def _on_shortcut(self, event: tk.Event) -> None:
        # В Windows keycode - код клавиши, не зависящий от раскладки: сочетания
        # должны работать и в русской, где keysym был бы кириллическим.
        actions = {"z": self.undo, "y": self.redo, "s": self.save, "o": self.open}
        key = chr(event.keycode) if sys.platform == "win32" else event.keysym
        action = actions.get(key.lower())
        if action:
            action()

    def _build_panel(self) -> None:
        panel = ttk.Frame(self, padding=12)
        panel.pack(side="left", fill="y")

        size = ttk.LabelFrame(panel, text="Размер, ячеек", padding=8)
        size.pack(fill="x")
        for row, (label, var) in enumerate(
            (("Ширина", self.width_var), ("Высота", self.height_var))
        ):
            ttk.Label(size, text=label).grid(row=row, column=0, sticky="w", pady=2)
            ttk.Spinbox(size, from_=MIN_SIZE, to=MAX_SIZE, width=7, textvariable=var).grid(
                row=row, column=1, sticky="e", padx=(12, 0), pady=2
            )
        size.columnconfigure(1, weight=1)

        length = ttk.LabelFrame(panel, text="Длина пути", padding=8)
        length.pack(fill="x", pady=(10, 0))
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
        ttk.Label(length, textvariable=self.length_hint, wraplength=230, foreground="#52606d").grid(
            row=2, column=0, columnspan=2, sticky="w", pady=(4, 0)
        )

        self.generate_button = ttk.Button(panel, text="Сгенерировать", command=self.generate)
        self.generate_button.pack(fill="x", pady=(10, 0), ipady=4)

        tools = ttk.LabelFrame(panel, text="Редактирование", padding=8)
        tools.pack(fill="x", pady=(16, 0))
        for label, value in (("Стены", "walls"), ("Старт", "start"), ("Финиш", "finish")):
            ttk.Radiobutton(
                tools, text=label, value=value, variable=self.tool, command=self._update_tool
            ).pack(anchor="w")
        ttk.Label(tools, textvariable=self.tool_hint, wraplength=230, foreground="#52606d").pack(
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
        ttk.Label(panel, textvariable=self.status, wraplength=250).pack(anchor="w", pady=(6, 0))

        files = ttk.Frame(panel)
        files.pack(side="bottom", fill="x")
        for label, command in (
            ("Открыть…", self.open),
            ("Сохранить в HTML", self.save),
            ("Экспорт в PNG / PDF…", self.export),
        ):
            ttk.Button(files, text=label, command=command).pack(fill="x", pady=(6, 0))

    def _build_canvas(self) -> None:
        self.canvas = tk.Canvas(self, background="white", highlightthickness=0)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda _: self.draw())
        self.canvas.bind("<Button-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.bind("<Motion>", self._on_hover)
        self.canvas.bind("<Leave>", lambda _: self.canvas.delete("hover"))

    # --- отображение -----------------------------------------------------

    def refresh(self) -> None:
        """Обновляет всё, что зависит от лабиринта."""
        path = self.maze.solve()
        if path:
            self.status.set(f"Длина кратчайшего пути, шагов: {len(path) - 1}")
        else:
            self.status.set("Пути от старта до финиша нет")
        name = self.file.name if self.file else "Новый лабиринт"
        self.root.title(f"{'*' if self.history.modified else ''}{name} - Maze Maker")
        self._update_length_hint()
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
        image = render_image(maze, self.show_solution.get(), self.scale)
        self.picture = ImageTk.PhotoImage(image)  # tkinter сам ссылку не хранит
        canvas.create_image(
            self.origin[0] - round(MARGIN * self.scale),
            self.origin[1] - round(MARGIN * self.scale),
            image=self.picture,
            anchor="nw",
        )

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
        self.random_check.config(state=state)
        hint = ""
        if enabled:
            try:
                width, height = self._read_size()
            except ValueError:
                pass
            else:
                if self.random_ends.get():
                    hint = f"Возможная длина: от 1 до {width * height - 1}."
                else:
                    low, high = length_bounds(width, height, *self._endpoints(width, height))
                    kind = "нечётная" if low % 2 else "чётная"
                    hint = f"Для этих старта и финиша: {kind}, от {low} до {high}."
        self.length_hint.set(hint)

    # --- генерация -------------------------------------------------------

    def _read_size(self) -> tuple[int, int]:
        try:
            size = int(self.width_var.get()), int(self.height_var.get())
        except ValueError:
            raise ValueError("Ширина и высота должны быть целыми числами.") from None
        if not all(MIN_SIZE <= value <= MAX_SIZE for value in size):
            raise ValueError(f"Ширина и высота должны быть от {MIN_SIZE} до {MAX_SIZE}.")
        return size

    def _endpoints(self, width: int, height: int) -> tuple[Cell, Cell]:
        """Выбранные старт и финиш; при смене размера - противоположные углы."""
        if (width, height) == (self.maze.width, self.maze.height):
            return self.maze.start, self.maze.finish
        return (0, 0), (width - 1, height - 1)

    def generate(self) -> None:
        if self.busy:
            return
        try:
            width, height = self._read_size()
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

        def work() -> None:
            try:
                if length is None:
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
        if self.busy:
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
            if self.tool.get() == "start":
                self.maze.set_start(cell)
            else:
                self.maze.set_finish(cell)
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
        self.drag_state = None

    def _on_hover(self, event: tk.Event) -> None:
        """Подсвечивает стену, которую изменит щелчок."""
        self.canvas.delete("hover")
        if self.tool.get() != "walls" or self.busy:
            return
        wall = wall_at(self.maze, *self._to_maze(event))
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
        if not self.busy and self.drag_state is None and move():
            self._show_size()
            self.refresh()

    def _show_size(self) -> None:
        self.width_var.set(str(self.maze.width))
        self.height_var.set(str(self.maze.height))

    # --- файлы -----------------------------------------------------------

    def open(self) -> None:
        if self.busy or not self._confirm_discard():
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
        self.history.replace(maze)
        self.history.mark_saved()
        self.file = Path(name)
        self._show_size()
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
        return self._write(Path(name)) if name else False

    def _write(self, path: Path) -> bool:
        try:
            save_html(self.maze, path, self.show_solution.get())
        except OSError as error:
            messagebox.showerror("Не удалось сохранить файл", str(error), parent=self.root)
            return False
        self.file = path
        self.history.mark_saved()
        self.refresh()
        return True

    def export(self) -> None:
        name = filedialog.asksaveasfilename(
            parent=self.root,
            title="Экспорт лабиринта",
            defaultextension=".png",
            initialfile=self.file.stem if self.file else "maze",
            filetypes=[("Картинка PNG", "*.png"), ("Документ PDF", "*.pdf"), ("Картинка JPG", "*.jpg")],
        )
        if not name:
            return
        try:
            export(self.maze, name, self.show_solution.get())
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


def main() -> None:
    if sys.platform == "win32":
        import ctypes

        # Без этого на экранах с масштабом больше 100% окно размыто.
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    root = tk.Tk()
    # Отступы и размеры заданы для 96 точек на дюйм.
    ratio = root.winfo_fpixels("1i") / 96
    root.geometry(f"{round(1080 * ratio)}x{round(760 * ratio)}")
    root.minsize(round(760 * ratio), round(640 * ratio))
    App(root).pack(fill="both", expand=True)
    root.mainloop()
