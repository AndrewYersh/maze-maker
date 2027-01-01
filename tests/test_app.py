"""Проверка интерфейса через настоящие события tkinter."""

import threading
import time
import tkinter as tk
from types import SimpleNamespace

import pytest

from maze_maker import app as app_module
from maze_maker import paths_tab
from maze_maker.algorithms import Algorithm, breadth_first
from maze_maker.app import App, wall_at
from maze_maker.help import ROUTES_SECTION
from maze_maker.export import load_html, render_pdf, save_html
from maze_maker.generator import generate
from maze_maker.model import Maze
from maze_maker.routes import count_straights, loop_count
from maze_maker.scene import MIN_POST_CELL, POST_COLOR


@pytest.fixture
def app(monkeypatch):
    # Настоящие окна сообщений остановили бы проверку и помешали бы тому, кто сидит за
    # компьютером. Тест, который их ждёт, подменяет их сам, остальные должны упасть.
    unexpected = []
    for name in ("showwarning", "showerror", "askyesno", "askyesnocancel"):
        monkeypatch.setattr(
            app_module.messagebox, name, lambda *args, **kwargs: unexpected.append(args)
        )
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Нет графического экрана")
    root.geometry("1000x760")
    app = App(root)
    app.pack(fill="both", expand=True)
    root.update()
    # Большинству проверок удобнее обычный лабиринт 20x20.
    choose_mode(app, "")
    app.history.reset(generate(20, 20))
    app._show_settings()
    app.refresh()
    root.update()
    yield app
    root.destroy()
    assert not unexpected


def press(app, x, y, event="<Button-1>", view=None):
    view = view or app
    sx, sy = view._to_screen(x, y)
    view.canvas.event_generate(event, x=round(sx), y=round(sy))
    app.root.update()


def set_lengths(app, low, high):
    app.length_vars["low"].set(low)
    app.length_vars["high"].set(high)


def choose_mode(app, rules):
    app.mode.set(app_module.MODES[rules])
    app._on_mode_change()
    app.root.update()


def wait(app):
    deadline = time.monotonic() + 20
    while app.busy and time.monotonic() < deadline:
        app.root.update()
        time.sleep(0.01)
    assert not app.busy


def test_starts_with_small_micromouse_maze():
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Нет графического экрана")
    try:
        app = App(root)
        app.pack()
        root.update()
        assert app.rules == app.maze.rules == "small"
        assert (app.maze.width, app.maze.height) == (11, 11)
        assert app.width_var.get() == "11"
        assert "соблюдены" in app.rules_label["text"]
        assert app.stats.get().startswith("Обходных путей: 7. Прямых от 7 ячеек: ")
        assert not app.history.modified
        assert not app.stale_bar.winfo_manager()
    finally:
        root.destroy()


def test_stale_bar_follows_settings(app):
    def stale():
        return bool(app.stale_bar.winfo_manager())

    assert not stale()
    choose_mode(app, "classic")
    assert stale()
    assert app.maze.rules == ""  # сам лабиринт не подменяется
    choose_mode(app, "")
    assert not stale()  # настройки вернулись к прежним

    choose_mode(app, "small")
    app.generate()
    wait(app)
    assert not stale()
    for var, value in (
        (app.width_var, "10"),
        (app.goal_vars["x"], "3"),
        (app.route_vars["loops"], "4"),
        (app.central, False),
        (app.use_length, True),
    ):
        var.set(value)
        assert stale()
        app.generate()
        wait(app)
        assert not stale()
    set_lengths(app, "20", "30")
    assert stale()
    app.undo()
    assert stale()  # лабиринт того же размера, а новый диапазон не применён
    while app.maze.width != 11:
        app.undo()
    assert app.width_var.get() == "11"
    assert not stale()  # панель показывает настройки вернувшегося лабиринта


def test_wall_edit_does_not_touch_settings(app):
    choose_mode(app, "classic")
    press(app, 5, 4.5)
    press(app, 5, 4.5, "<ButtonRelease-1>")
    app.undo()
    assert app.rules == "classic"  # выбранный режим не сбросился
    assert app.stale_bar.winfo_manager()


def test_moving_goal_by_mouse_keeps_maze_fresh(app):
    choose_mode(app, "small")
    app.generate()
    wait(app)
    app.tool.set("finish")
    press(app, 7.5, 2.5)
    assert app.goal_vars["x"].get() == "7"
    assert not app.stale_bar.winfo_manager()


@pytest.mark.parametrize("rules", ["", "small"])
def test_length_range(app, rules):
    choose_mode(app, rules)
    app.use_length.set(True)
    low, high = (60, 70) if rules == "" else (24, 34)
    set_lengths(app, str(low), str(high))
    found = set()
    for _ in range(6):
        app.generate()
        wait(app)
        found.add(len(app.maze.solve()) - 1)
    assert all(low <= length <= high for length in found)
    assert len(found) > 1  # длина выбирается случайно, а не одна и та же


def test_open_ended_length_range(app):
    choose_mode(app, "small")
    app.use_length.set(True)
    set_lengths(app, "50", "")
    app.generate()
    wait(app)
    assert 50 <= len(app.maze.solve()) - 1 <= 60
    app.route_vars["straights"].set("0")  # на таком коротком пути им почти нет места
    set_lengths(app, "", "12")
    app.generate()
    wait(app)
    assert 10 <= len(app.maze.solve()) - 1 <= 12


@pytest.mark.parametrize(
    ("low", "high", "message"),
    [("40", "30", "больше его конца"), ("x", "30", "целым"), ("21", "21", "чётная, от 10")],
)
def test_bad_length_range(app, monkeypatch, low, high, message):
    shown = []
    monkeypatch.setattr(app_module.messagebox, "showwarning", lambda *a, **k: shown.append(a[1]))
    choose_mode(app, "small")
    app.use_length.set(True)
    set_lengths(app, low, high)
    app.generate()
    wait(app)
    assert len(shown) == 1 and message in shown[0]


def test_wall_at():
    maze = Maze(3, 3)
    assert wall_at(maze, 1.05, 0.5) == ((0, 0), (1, 0))
    assert wall_at(maze, 0.5, 1.9) == ((0, 1), (0, 2))
    assert wall_at(maze, 0.5, 0.5) is None  # середина ячейки
    assert wall_at(maze, 1.05, 1.05) is None  # перекрёсток
    assert wall_at(maze, 0.02, 0.5) is None  # внешняя граница
    assert wall_at(maze, 1.0, -0.5) is None


def test_click_toggles_wall_and_undo_restores_it(app):
    before = app.maze.has_wall((4, 4), (5, 4))
    press(app, 5, 4.5)
    press(app, 5, 4.5, "<ButtonRelease-1>")
    assert app.maze.has_wall((4, 4), (5, 4)) != before
    app.undo()
    assert app.maze.has_wall((4, 4), (5, 4)) == before


def test_fast_drag_draws_whole_line_as_one_change(app):
    app.history.replace(Maze(20, 20, walls=False))
    press(app, 2.5, 7)
    press(app, 9.5, 7, "<B1-Motion>")
    press(app, 9.5, 7, "<ButtonRelease-1>")
    assert all(app.maze.bottom[6][2:10])
    assert sum(map(sum, app.maze.bottom)) == 8
    assert sum(map(sum, app.maze.right)) == 0
    app.undo()
    assert app.maze == Maze(20, 20, walls=False)


def test_choose_start_and_finish(app):
    app.tool.set("start")
    press(app, 3.5, 2.5)
    app.tool.set("finish")
    press(app, 8.5, 9.5)
    assert (app.maze.start, app.maze.finish) == ((3, 2), (8, 9))


def test_generate_with_size_and_length(app):
    app.width_var.set("15")
    app.height_var.set("12")
    app.use_length.set(True)
    set_lengths(app, "77", "77")
    app.generate()
    wait(app)
    assert (app.maze.width, app.maze.height) == (15, 12)
    assert len(app.maze.solve()) - 1 == 77
    assert "путь: 77." in app.status.get()
    assert app.status.get().endswith("приводит к финишу")


@pytest.mark.parametrize("rules", ["small", "classic", "half"])
def test_micromouse_mode(app, rules):
    choose_mode(app, rules)
    size = {"small": 11, "classic": 16, "half": 32}[rules]
    assert app.goal_frame.winfo_manager() == ("" if rules == "classic" else "pack")
    app.generate()
    wait(app)
    maze = app.maze
    assert (maze.width, maze.height, maze.rules) == (size, size, rules)
    if rules == "small":
        assert (maze.finish, maze.finish_size) == ((5, 5), (1, 1))
    else:
        assert (maze.finish, maze.finish_size) == ((size // 2 - 1, size // 2 - 1), (2, 2))
    assert "соблюдены" in app.rules_label["text"]
    assert "не работает" in app.status.get()

    # Лишний выход со старта сразу виден как нарушение, отмена его убирает.
    press(app, 1, size - 0.5)
    press(app, 1, size - 0.5, "<ButtonRelease-1>")
    assert "нарушены" in app.rules_label["text"] and "три стены" in app.rules_label["text"]
    app.undo()
    assert "соблюдены" in app.rules_label["text"]
    app.undo()  # к обычному лабиринту: режим и размер на панели возвращаются
    assert app.rules == "" and app.width_var.get() == "20"
    assert app.rules_label.winfo_manager() == ""


def test_loops_and_straights_settings(app):
    choose_mode(app, "small")
    routes = app.route_vars
    assert [var.get() for var in routes.values()] == ["7", "2", "7"]
    app.width_var.set("16")
    app.height_var.set("16")
    assert [var.get() for var in routes.values()] == ["15", "2", "10"]
    for name, value in (("loops", "9"), ("straights", "3"), ("length", "12")):
        routes[name].set(value)
    app.height_var.set("14")  # свои значения размер уже не меняет
    assert routes["loops"].get() == "9"
    app.generate()
    wait(app)
    assert loop_count(app.maze) == 9
    assert count_straights(app.maze, 12) >= 3
    assert app.stats.get().startswith("Обходных путей: 9. Прямых от 12 ячеек: ")
    # Правка стены сразу меняет сводку.
    wall = next(
        ((x, y), (x + 1, y))
        for y in range(14)
        for x in range(15)
        if app.maze.has_wall((x, y), (x + 1, y))
    )
    app.maze.set_wall(*wall, False)
    app.refresh()
    assert app.stats.get().startswith("Обходных путей: 10.")


@pytest.mark.parametrize("name", ["loops", "straights", "length"])
def test_bad_routes_show_warning(app, monkeypatch, name):
    shown = []
    monkeypatch.setattr(app_module.messagebox, "showwarning", lambda *a, **k: shown.append(a))
    choose_mode(app, "small")
    for value in ("", "-1"):
        app.route_vars[name].set(value)
        app.generate()
        wait(app)
    assert len(shown) == 2
    assert app.maze.rules == ""


def test_small_mode_survives_save_and_open(app, monkeypatch, tmp_path):
    choose_mode(app, "small")
    app.width_var.set("6")
    app.height_var.set("7")
    app.goal_vars["x"].set("4")
    app.goal_vars["y"].set("5")
    app.generate()
    wait(app)
    assert app.maze.goal_cells() == [(4, 1)]
    monkeypatch.setattr(
        app_module.filedialog, "asksaveasfilename", lambda **k: str(tmp_path / "s.html")
    )
    app.save()
    choose_mode(app, "")
    monkeypatch.setattr(
        app_module.filedialog, "askopenfilename", lambda **k: str(tmp_path / "s.html")
    )
    app.open()
    assert app.rules == "small"
    assert [var.get() for var in app.goal_vars.values()] == ["4", "5", "1", "1"]
    assert "соблюдены" in app.rules_label["text"]


def test_half_mode_goal_fields(app):
    choose_mode(app, "half")
    app.width_var.set("16")
    app.height_var.set("12")
    values = [var.get() for var in app.goal_vars.values()]
    assert values == ["7", "5", "2", "2"]  # финиш остаётся в середине
    for name, value in (("x", "10"), ("y", "1"), ("width", "3"), ("height", "4")):
        app.goal_vars[name].set(value)
    app.use_length.set(True)
    set_lengths(app, "40", "40")
    app.generate()
    wait(app)
    assert app.maze.finish == (10, 12 - 1 - 4)
    assert app.maze.finish_size == (3, 4)
    assert len(app.maze.solve()) - 1 == 40
    app.goal_vars["x"].set("15")
    assert "границы" in app.length_hint.get()


def test_undo_after_open_does_not_bring_other_maze(app, monkeypatch, tmp_path):
    save_html(Maze(6, 6), tmp_path / "six.html")
    app.history.replace(Maze(8, 8))
    app.history.mark_saved()
    monkeypatch.setattr(
        app_module.filedialog, "askopenfilename", lambda **k: str(tmp_path / "six.html")
    )
    app.open()
    app.undo()
    app.save()
    assert app.maze.width == 6
    assert load_html(tmp_path / "six.html").width == 6


@pytest.mark.parametrize("answer", [True, False])
def test_save_as_adds_html_suffix(app, monkeypatch, tmp_path, answer):
    monkeypatch.setattr(
        app_module.filedialog, "asksaveasfilename", lambda **k: str(tmp_path / "x.png")
    )
    monkeypatch.setattr(app_module.messagebox, "askyesno", lambda *a, **k: answer)
    assert app.save_as()  # файла ещё нет, вопрос не нужен
    assert [p.name for p in tmp_path.iterdir()] == ["x.png.html"]
    app.history.replace(Maze(4, 4))
    assert app.save_as() == answer  # файл уже есть, нужно согласие
    assert (load_html(tmp_path / "x.png.html").width == 4) == answer


def test_export_format_defines_suffix(app, monkeypatch, tmp_path):
    options = {}

    def ask(**kwargs):
        options.update(kwargs)
        return str(tmp_path / "maze")  # окно могло не дописать расширение

    monkeypatch.setattr(app_module.filedialog, "asksaveasfilename", ask)
    app.export()
    app.export_dialog.format.set("PDF")
    app.export_dialog.accept()
    assert (tmp_path / "maze.pdf").read_bytes().startswith(b"%PDF")
    assert options["defaultextension"] == ".pdf"


def test_shortcuts_do_nothing_while_export_dialog_is_open(app):
    app.history.replace(Maze(7, 7))
    app.export()
    key = SimpleNamespace(keycode=ord("Z"), keysym="z")
    app._on_shortcut(key)
    assert app.maze.width == 7
    app.export_dialog.destroy()
    app._on_shortcut(key)
    assert app.maze.width == 20


def test_internal_error_is_shown_once(app, monkeypatch):
    shown = []

    def show(title, text, **kwargs):
        shown.append(text)
        app.show_error(ValueError, ValueError("ещё одна"), None)  # пока окно открыто

    monkeypatch.setattr(app_module.messagebox, "showerror", show)
    app.root.report_callback_exception = app.show_error
    app.root.after(1, lambda: 1 / 0)
    deadline = time.monotonic() + 2
    while not shown and time.monotonic() < deadline:
        app.root.update()
    assert len(shown) == 1 and "ZeroDivisionError" in shown[0]


def test_generate_central_maze(app):
    app.central.set(True)
    app.use_length.set(True)
    set_lengths(app, "81", "81")
    assert "от 18 до примерно 200" in app.length_hint.get()
    assert str(app.random_check["state"]) == "disabled"
    app.generate()
    wait(app)
    assert app.maze.finish in {(9, 9), (9, 10), (10, 9), (10, 10)}
    assert "путь: 81. Правило руки: не работает" in app.status.get()


@pytest.mark.parametrize(("width", "length"), [("abc", "10"), ("500", "10"), ("20", "x"), ("20", "41")])
def test_bad_parameters_show_warning_and_keep_maze(app, monkeypatch, width, length):
    shown = []
    monkeypatch.setattr(app_module.messagebox, "showwarning", lambda *a, **k: shown.append(a))
    before = app.maze.copy()
    app.width_var.set(width)
    app.use_length.set(True)
    set_lengths(app, length, length)
    app.generate()
    wait(app)
    assert len(shown) == 1
    assert app.maze == before


def test_save_open_and_export(app, monkeypatch, tmp_path):
    dialogs = app_module.filedialog
    monkeypatch.setattr(dialogs, "asksaveasfilename", lambda **k: str(tmp_path / "m.html"))
    press(app, 5, 4.5)
    press(app, 5, 4.5, "<ButtonRelease-1>")
    assert app.root.title().startswith("*")
    assert app.save()
    assert not app.root.title().startswith("*")
    saved = app.maze.copy()
    assert load_html(tmp_path / "m.html") == saved

    app.history.replace(Maze(5, 5))
    app.history.mark_saved()
    monkeypatch.setattr(dialogs, "askopenfilename", lambda **k: str(tmp_path / "m.html"))
    app.open()
    assert app.maze == saved
    assert app.width_var.get() == "20"


def test_export_dialog_options(app, monkeypatch, tmp_path):
    path = tmp_path / "m.pdf"
    monkeypatch.setattr(app_module.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(app_module.filedialog, "asksaveasfilename", lambda **k: str(path))
    app.export()
    dialog = app.export_dialog
    assert not dialog.solution.get() and not dialog.distances.get()
    dialog.distances.set(True)
    dialog.format.set("PDF")
    dialog.accept()
    assert path.read_bytes() == render_pdf(app.maze, show_distances=True)

    app.show_solution.set(True)
    app.show_distances.set(True)
    app.export()  # параметры берутся с экрана
    app.export_dialog.format.set("PDF")
    app.export_dialog.accept()
    assert path.read_bytes() == render_pdf(app.maze, True, True)

    path.unlink()
    app.export()
    app.export_dialog.destroy()
    assert not path.exists()


def test_distances_are_available_only_with_solution(app):
    assert str(app.distances_check["state"]) == "disabled"
    app.show_distances.set(True)
    assert not app.with_distances
    app.show_solution.set(True)
    app.refresh()
    assert str(app.distances_check["state"]) == "normal"
    assert app.with_distances


def test_hover_shows_distance(app):
    app.show_solution.set(True)
    app.show_distances.set(True)
    app.refresh()
    app._on_hover(app, SimpleNamespace(x=app._to_screen(3.5, 2.5)[0], y=app._to_screen(3.5, 2.5)[1]))
    distance = app.maze.distances()[(3, 2)]
    assert app.cell_info.get() == f"Столбец 4, строка 3: до финиша {distance}"
    app.history.replace(Maze(100, 100, walls=False))
    app.refresh()
    assert "не помещаются" in app.cell_info.get()


def test_wheel_scrolls_help_evenly(app):
    """Над картинками страница сдвигается так же, как над текстом, без прыжков."""
    app.show_help()
    app.root.update()
    text = app.help_window.text
    text.tk.call(text, "sync")  # высоты всех строк посчитаны

    def position():
        above = text.count("1.0", "@0,0", "ypixels")
        above = above[0] if isinstance(above, tuple) else above or 0
        return above - text.dlineinfo("@0,0")[1]

    steps = set()
    while text.yview()[1] < 1:
        x, y = text.winfo_rootx() + 200, text.winfo_rooty() + 300
        target = app.root.winfo_containing(x, y) or text
        before = position()
        target.event_generate("<MouseWheel>", delta=-120, x=5, y=5)
        app.root.update()
        steps.add(position() - before)
        assert len(steps) <= 2, steps  # обычный шаг и, может быть, последний неполный
    assert max(steps) <= 60


def test_help_window(app):
    assert [app.tabs.tab(tab, "text") for tab in app.tabs.tabs()] == ["Лабиринт", "Просмотр путей"]
    app.show_help()
    app.root.update()
    window = app.help_window
    assert window.winfo_viewable()
    text = window.text.get("1.0", "end")
    assert len(window.images) == 9
    app.show_help(ROUTES_SECTION)
    app.root.update()
    assert app.help_window is window  # второе окно не открывается
    top = window.text.index("@0,30")
    assert window.text.get(f"{top} linestart", f"{top} lineend") == ROUTES_SECTION
    assert "Быстрый старт" in text and "Расстояния от финиша" in text
    window.event_generate("<Escape>")
    app.root.update()
    assert not window.winfo_viewable()
    app.show_help()  # закрытое окно открывается снова
    app.root.update()
    assert window.winfo_viewable()


def test_shortcuts_in_help_do_not_change_maze(app):
    app.history.replace(Maze(5, 5))
    app.show_help()
    app.root.update()
    keys = {"keycode": ord("Z")} if app_module.sys.platform == "win32" else {}
    app.help_window.text.event_generate("<Control-KeyPress-z>", **keys)
    app.root.update()
    assert app.maze.width == 5
    app.canvas.focus_force()  # Tk отдаёт клавиши окну с фокусом
    app.root.update()
    app.canvas.event_generate("<Control-KeyPress-z>", **keys)
    app.root.update()
    assert app.maze.width == 20


def test_undo_works_on_both_tabs(app):
    before = app.maze
    app.history.replace(Maze(5, 5))
    app.refresh()
    tab = open_paths(app)
    app.undo()
    wait_for_runs(app)
    assert app.maze == tab.maze == before
    app.tabs.select(app.maze_tab)
    app.redo()
    assert app.maze.width == 5


def open_paths(app):
    app.tabs.select(app.paths_tab)
    wait_for_runs(app)
    return app.paths_tab


def wait_for_runs(app):
    app.root.update()
    deadline = time.monotonic() + 20
    while not app.paths_tab.runs and time.monotonic() < deadline:
        app.root.update()
        time.sleep(0.01)
    assert app.paths_tab.runs


def select_algorithm(app, name):
    app.paths_tab.table.selection_set(name)
    app.root.update()


def test_paths_tab_shows_every_algorithm(app):
    choose_mode(app, "small")
    app.generate()
    wait(app)
    assert not app.paths_tab.runs  # закрытая вкладка ничего не считает
    tab = open_paths(app)
    shortest = len(app.maze.solve()) - 1
    assert tab.table.set("Поиск в ширину (BFS)", "steps") == str(shortest)
    assert tab.table.set("Правило правой руки", "steps") == "—"  # защита от правила руки
    for algorithm in paths_tab.ALGORITHMS:
        select_algorithm(app, algorithm.name)
        run = tab.run
        assert tab.frame == tab.total == len(run.explored) + len(run.path)
        assert set(tab.tiles) == set(run.explored or run.path)
        assert tab.drawn == {frozenset(pair) for pair in zip(run.path, run.path[1:])}
        assert ("Финиш не найден" in tab.result.get()) == (not run.reached)
    select_algorithm(app, "Робот без карты")  # заголовок группы выбрать нельзя
    assert tab.table.selection() == (tab.name,)


@pytest.mark.parametrize("name", ["Алгоритм Тремо", "A*"])
def test_paths_tab_frames(app, name):
    tab = open_paths(app)
    select_algorithm(app, name)
    total = tab.total

    def state():
        return tab.frame, tab.visits.copy(), tab.drawn.copy()

    tab.show_frame(total // 2)
    middle = state()
    tab.step(1)
    assert tab.frame == total // 2 + 1
    tab.step(-1)
    assert state() == middle  # назад перерисовывается то же, что было
    tab.slider.set(1)
    app.root.update()
    assert tab.frame == 1 and list(tab.visits) == [app.maze.start] and not tab.drawn
    tab.step(-1)
    assert tab.frame == 1
    tab.show_frame(total)
    tab.step(1)
    assert tab.frame == total


def test_paths_tab_plays_to_the_end(app, monkeypatch):
    monkeypatch.setitem(paths_tab.SPEEDS, "Средне", 1000)
    app.history.replace(generate(5, 5))
    app.refresh()
    tab = open_paths(app)
    tab.toggle()
    assert tab.frame == 1 and tab.timer
    tab.toggle()  # пауза
    assert tab.timer is None
    tab.toggle()
    deadline = time.monotonic() + 10
    while tab.timer and time.monotonic() < deadline:
        app.root.update()
        time.sleep(0.001)
    assert tab.timer is None and tab.frame == tab.total
    tab.toggle()
    app.tabs.select(app.maze_tab)
    app.root.update()
    assert tab.timer is None  # на закрытой вкладке показ останавливается


def test_paths_tab_follows_maze_changes(app):
    tab = open_paths(app)
    before = tab.runs
    app.tabs.select(app.maze_tab)
    app.root.update()
    app.tabs.select(app.paths_tab)
    app.root.update()
    assert tab.runs is before  # лабиринт прежний, считать заново незачем
    app.tabs.select(app.maze_tab)
    app.root.update()
    app.history.replace(Maze(6, 4))  # все стены на месте, до финиша не дойти
    app.refresh()
    tab = open_paths(app)
    assert "Пути от старта до финиша нет" in tab.result.get()
    for algorithm in paths_tab.ALGORITHMS:
        select_algorithm(app, algorithm.name)
        assert not tab.run.reached and set(tab.tiles) == {(0, 0)}
    app.generate()  # новый лабиринт готов, когда вкладка уже открыта
    wait(app)
    wait_for_runs(app)
    assert tab.maze == app.maze and tab.run.reached


def test_paths_tab_edits_maze(app):
    app.history.reset(Maze(6, 4, walls=False))
    app.refresh()
    tab = open_paths(app)
    assert tab.table.set("Поиск в ширину (BFS)", "steps") == "8"
    press(app, 3, 0.5, view=tab)
    assert not app.history.modified  # пока правка выключена, щелчки ничего не меняют

    tab.tool.set("walls")
    press(app, 3, 0.5, "<Motion>", view=tab)
    assert tab.canvas.find_withtag("hover") and not app.canvas.find_withtag("hover")
    press(app, 3, 0.5, view=tab)
    press(app, 3, 2.5, "<B1-Motion>", view=tab)  # пути меняются, не дожидаясь отпускания
    wait_for_runs(app)
    assert all(app.maze.has_wall((2, y), (3, y)) for y in range(3))
    assert tab.maze == app.maze
    press(app, 3, 3.5, "<B1-Motion>", view=tab)
    press(app, 3, 3.5, "<ButtonRelease-1>", view=tab)
    wait_for_runs(app)
    assert "Пути от старта до финиша нет" in tab.result.get()
    app.undo()
    wait_for_runs(app)
    assert tab.table.set("Поиск в ширину (BFS)", "steps") == "8"

    tab.tool.set("finish")
    press(app, 2.5, 0.5, view=tab)
    wait_for_runs(app)
    assert app.maze.finish == (2, 0)
    assert tab.table.set("Поиск в ширину (BFS)", "steps") == "2"
    assert app.tool.get() == "walls"  # у каждой вкладки свой инструмент


def test_paths_tab_catches_up_after_quick_edits(app, monkeypatch):
    slow = threading.Event()
    counts = []

    def run(maze):
        counts.append(threading.active_count())
        slow.wait(10)
        return breadth_first(maze)

    monkeypatch.setattr(paths_tab, "ALGORITHMS", [Algorithm(paths_tab.FIRST, run, "")])
    app.tabs.select(app.paths_tab)
    app.root.update()
    tab = app.paths_tab
    for side in (5, 6, 7):
        app.history.replace(Maze(side, side, walls=False))
        app.refresh()
        app.root.update()
        assert tab.maze.width == side and not tab.runs  # новый лабиринт виден до расчёта
        assert tab.result.get() == "Считаю пути…"
    assert len(counts) == 1  # расчёты не копятся
    slow.set()
    wait_for_runs(app)
    assert tab.run.steps == 12 and len(counts) == 2  # промежуточный лабиринт пропущен


def test_paths_tab_distances(app):
    maze = Maze(4, 3, walls=False)
    for other in ((2, 0), (3, 1)):  # в правый верхний угол не попасть
        maze.set_wall((3, 0), other, True)
    app.history.reset(maze)
    app.refresh()
    tab = open_paths(app)
    canvas = tab.canvas

    def numbers():
        return [canvas.itemcget(item, "text") for item in canvas.find_withtag("number")]

    assert not numbers()
    tab.show_frame(3)
    tab.show_distances.set(True)
    tab.draw()
    assert numbers() == [str(number) for number in maze.distances().values()]
    assert tab.frame == 3  # показ не сбивается
    assert canvas.itemcget("robot", "fill") == ""  # кольцо не закрывает число
    press(app, 0.5, 0.5, "<Motion>", view=tab)
    assert tab.cell_info.get() == "Столбец 1, строка 1: до финиша 5"
    press(app, 3.5, 0.5, "<Motion>", view=tab)
    assert "до финиша не дойти" in tab.cell_info.get()
    app.history.replace(Maze(100, 100, walls=False))
    app.refresh()
    assert not numbers() and "не помещаются" in tab.cell_info.get()


def test_paths_tab_controls_fit_narrow_window(app):
    tab = open_paths(app)
    for size in ("1200x800", "760x680"):
        app.root.geometry(size)
        app.root.update()
        for item in tab.bar_items:
            assert item.winfo_width() >= item.winfo_reqwidth()
            assert item.winfo_rootx() + item.winfo_width() <= tab.winfo_rootx() + tab.winfo_width()


def test_maze_grows_with_the_window(app):
    app.history.reset(generate(5, 5))
    app.refresh()
    for tab in (app, app.paths_tab):
        app.tabs.select(app.maze_tab if tab is app else tab)
        scales = []
        for size in ("800x600", "1200x900"):
            app.root.geometry(size)
            app.root.update()
            room = min(tab.canvas.winfo_width(), tab.canvas.winfo_height())
            assert 0 <= room - 6 * tab.scale < 6
            scales.append(tab.scale)
        assert scales[1] > scales[0]


def test_wall_counter_follows_edits(app):
    app.history.replace(Maze(4, 3, walls=False))
    app.refresh()
    assert app.wall_stats.get() == "Стенок: 14 (внутри 0, по краю 14). Столбиков: 20."
    press(app, 2, 1.5)
    press(app, 2, 1.5, "<ButtonRelease-1>")
    assert app.wall_stats.get() == "Стенок: 15 (внутри 1, по краю 14). Столбиков: 20."
    app.undo()
    assert app.wall_stats.get().startswith("Стенок: 14 ")


def test_posts_on_both_tabs_unless_cells_are_tiny(app):
    def posts():
        corner = app.picture._PhotoImage__photo.get(app.scale // 2, app.scale // 2)
        items = [
            item
            for item in app.paths_tab.canvas.find_withtag("base")
            if app.paths_tab.canvas.itemcget(item, "fill") == POST_COLOR
        ]
        return "#%02x%02x%02x" % tuple(corner[:3]) == POST_COLOR, len(items)

    app.history.replace(Maze(7, 5, walls=False))
    app.refresh()
    open_paths(app)
    assert posts() == (True, 8 * 6)
    canvas = app.paths_tab.canvas
    post = next(
        item for item in canvas.find_withtag("base") if canvas.itemcget(item, "fill") == POST_COLOR
    )
    wall = next(item for item in canvas.find_withtag("base") if canvas.type(item) == "line")
    left, _, right, _ = canvas.coords(post)
    border = float(canvas.itemcget(post, "width"))
    assert right - left + border == float(canvas.itemcget(wall, "width"))
    app.history.replace(Maze(100, 100, walls=False))
    app.refresh()
    app.root.update()
    wait_for_runs(app)
    assert app.scale < MIN_POST_CELL and app.paths_tab.scale < MIN_POST_CELL
    assert posts() == (False, 0)
