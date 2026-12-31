import pytest

from maze_maker.generator import generate
from maze_maker.scene import MARGIN, fit


@pytest.mark.parametrize("side", [2, 11, 16, 32, 100])
@pytest.mark.parametrize("size", [(700, 600), (1900, 950), (3000, 1900), (900, 1900)])
def test_maze_fills_the_window(side, size):
    scale, (left, top) = fit(generate(side, side), *size)
    full = side + 2 * MARGIN
    # Помещается вместе с полями, но ячейка на пиксель больше уже не поместилась бы.
    assert full * scale <= min(size) < full * (scale + 1)
    assert abs(2 * left + side * scale - size[0]) <= 1
    assert abs(2 * top + side * scale - size[1]) <= 1
