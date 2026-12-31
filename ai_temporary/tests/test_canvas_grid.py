"""シーン編集のキャンバスの上の帯。解像度と、グリッド。"""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("pytestqt")

from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest

from scene_flow_master.adapters import settings
from scene_flow_master.core import layout
from test_scene_page import board, shop  # noqa: F401


def choose(page, size):
    """プルダウンから選ぶ。"""
    box = page.bar.grid
    box.setCurrentIndex(box.findData(size))
    box.activated.emit(box.currentIndex())


def bounds(page, id):
    node = page.canvas.node(id)
    return layout.bounds(node.matrix, node.size)


def test_resolution_is_shown(shop, board):
    page = shop.open("Title")
    assert page.bar.isVisible() and page.bar.size.text() == "解像度　384 × 216（固定）"
    # 変えると、タブに戻ったときに合わせる
    board.window.edit([dict(op="SetProject", values=dict(resolution=dict(mode="Variable", size=[1600, 900], minSize=[1000, 600])))], "x")
    page = board.open(next(iter(board.model.scenes)))
    assert page.bar.size.text() == "解像度　1600 × 900（可変、最小 1000 × 600）"


def test_choices_are_kept(shop):
    page = shop.open("Title")
    assert [page.bar.grid.itemText(index) for index in range(page.bar.grid.count())] == ["グリッドなし", "8 × 8", "16 × 16", "24 × 24", "32 × 32"]
    choose(page, 24)
    assert page.canvas.grid == 24 and settings.scene_grid() == 24 and not shop.window.session.dirty
    # ほかのタブでも同じ
    other = shop.open("Shop")
    assert other.canvas.grid == 24 and other.bar.grid.currentData() == 24
    settings.save(sceneGrid=5)
    assert settings.scene_grid() == 1


@pytest.mark.parametrize("size", settings.GRIDS)
def test_place_and_size(shop, size):
    """動かす、大きさを変える、加える、矢印キーのどれも、選んだグリッドに従う。216 は 16 と 32 で割り切れない。"""
    page = shop.open("Title")
    choose(page, size)
    shop.drop("Panel", QPointF(page.canvas.to_view((100, 100))))
    made = page.canvas.chosen[0]
    on = lambda values: all(abs(value / size - round(value / size)) < 1e-6 for value in values)
    assert on(bounds(page, made))
    page.canvas.setFocus()
    before = bounds(page, made)
    QTest.keyClick(page.canvas, Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier)
    assert bounds(page, made)[0] - before[0] == (size if size > 1 else 10)
    QTest.keyClick(page.canvas, Qt.Key.Key_Right)
    assert not on(bounds(page, made)) or size == 1
    # ほかの部品への吸い付きを除いて、グリッドだけを確かめる
    page.canvas.drag = None
    from scene_flow_master.application import composing
    lines, composing.lines = composing.lines, lambda *_: ([], [])
    try:
        shop.pull(shop.middle(made), shop.middle(made) + QPointF(11, -7) * page.canvas.scale)
        assert on(bounds(page, made)[:2])
        shop.pull(shop.grip((1, 1)), shop.grip((1, 1)) + QPointF(13, -9) * page.canvas.scale)
        assert on(bounds(page, made))
    finally:
        composing.lines = lines


def test_lines_are_drawn(shop):
    page = shop.open("Title")

    def picture(size):
        choose(page, size)
        return page.canvas.grab().toImage()
    none = picture(1)
    assert picture(8) != none and picture(32) != picture(8) and picture(1) == none
