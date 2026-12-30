"""Проверка интерфейса через настоящие события tkinter."""

import time
import tkinter as tk
from types import SimpleNamespace

import pytest

from maze_maker import app as app_module
from maze_maker.app import App, wall_at
from maze_maker.export import load_html, render_pdf
from maze_maker.model import Maze


@pytest.fixture
def app():
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Нет графического экрана")
    root.geometry("1000x760")
    app = App(root)
    app.pack(fill="both", expand=True)
    root.update()
    yield app
    root.destroy()


def press(app, x, y, event="<Button-1>"):
    sx, sy = app._to_screen(x, y)
    app.canvas.event_generate(event, x=round(sx), y=round(sy))
    app.root.update()


def wait(app):
    deadline = time.monotonic() + 20
    while app.busy and time.monotonic() < deadline:
        app.root.update()
        time.sleep(0.01)
    assert not app.busy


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
    app.length_var.set("77")
    app.generate()
    wait(app)
    assert (app.maze.width, app.maze.height) == (15, 12)
    assert len(app.maze.solve()) - 1 == 77
    assert "шагов: 77\n" in app.status.get()
    assert app.status.get().endswith("приводит к финишу")


def test_generate_central_maze(app):
    app.central.set(True)
    app.use_length.set(True)
    app.length_var.set("81")
    assert "от 18 до примерно 200" in app.length_hint.get()
    assert str(app.random_check["state"]) == "disabled"
    app.generate()
    wait(app)
    assert app.maze.finish in {(9, 9), (9, 10), (10, 9), (10, 10)}
    assert "шагов: 81\nПравило руки: не работает" in app.status.get()


@pytest.mark.parametrize(("width", "length"), [("abc", "10"), ("500", "10"), ("20", "x"), ("20", "41")])
def test_bad_parameters_show_warning_and_keep_maze(app, monkeypatch, width, length):
    shown = []
    monkeypatch.setattr(app_module.messagebox, "showwarning", lambda *a, **k: shown.append(a))
    before = app.maze.copy()
    app.width_var.set(width)
    app.use_length.set(True)
    app.length_var.set(length)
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
    monkeypatch.setattr(app_module.filedialog, "asksaveasfilename", lambda **k: str(path))
    app.export()
    dialog = app.export_dialog
    assert not dialog.solution.get() and not dialog.distances.get()
    dialog.distances.set(True)
    dialog.accept()
    assert path.read_bytes() == render_pdf(app.maze, show_distances=True)

    app.show_solution.set(True)
    app.show_distances.set(True)
    app.export()  # параметры берутся с экрана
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
    app._on_hover(SimpleNamespace(x=app._to_screen(3.5, 2.5)[0], y=app._to_screen(3.5, 2.5)[1]))
    distance = app.maze.distances()[(3, 2)]
    assert app.cell_info.get() == f"Столбец 4, строка 3: до финиша {distance}"
    app.history.replace(Maze(100, 100, walls=False))
    app.refresh()
    assert "слишком мелкие" in app.cell_info.get()


def test_help_tab(app):
    app.show_help()
    app.root.update()
    assert app.tabs.tab(app.tabs.select(), "text") == "Help"
    text = app.help_tab.text.get("1.0", "end")
    assert "Быстрый старт" in text and "Расстояния от финиша" in text
    before = app.maze
    app.history.replace(Maze(5, 5))
    app.undo()  # лабиринт не виден, поэтому не меняется
    assert app.maze.width == 5
    app.tabs.select(app.maze_tab)
    app.undo()
    assert app.maze == before
