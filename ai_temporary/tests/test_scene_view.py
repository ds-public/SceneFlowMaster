"""シーン編集の、見える範囲の移動と、左の「UI」「ヒエラルキー」。"""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("pytestqt")

from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from scene_flow_master.adapters import settings
from scene_flow_master.gui import theme, tips
from scene_flow_master.gui.part_icons import DRAW, part_icon
from scene_flow_master.gui.scene_canvas import BAR, MARGIN
from scene_flow_master.gui.scene_names import PARTS
from scene_flow_master.gui.scene_tree import part_tip, part_words
from test_scene_page import board, hand, shop, window  # noqa: F401

RIGHT, NO = Qt.MouseButton.RightButton, Qt.MouseButton.NoButton


def shown(page):
    return [not bar.isHidden() for bar in page.canvas.bars]


# ---- スクロール

def test_scroll_bars_when_needed(shop):
    page = shop.open("Title")
    canvas = page.canvas
    canvas.fit()
    assert shown(page) == [False, False]
    canvas.zoom_to(6)
    across, down = canvas.bars
    assert shown(page) == [True, True] and across.maximum() > 0 and down.maximum() > 0
    # 端まで動かすと、画面の端が余白を空けて見える
    across.setValue(0)
    down.setValue(0)
    assert canvas.frame().left() == MARGIN and canvas.frame().top() == MARGIN
    across.setValue(across.maximum())
    down.setValue(down.maximum())
    assert abs(canvas.frame().right() - (canvas.width() - BAR - MARGIN)) <= 1 and abs(canvas.frame().bottom() - (canvas.height() - BAR - MARGIN)) <= 1
    # 拡大した後も、位置は範囲の中にある
    canvas.zoom_to(3, QPointF(0, 0))
    assert canvas.frame().left() <= MARGIN and canvas.frame().right() >= canvas.width() - BAR - MARGIN - 1 or not shown(page)[0]
    canvas.zoom_to(0.5)
    assert shown(page) == [False, False] and abs(canvas.frame().center().x() - canvas.width() / 2) <= 1
    # 1 つの向きだけが収まらない
    height = canvas.easel.area[1]
    zoom = next(step / 20 for step in range(10, 200) if canvas.easel.area[0] * step / 20 + MARGIN * 2 > canvas.width() + 1)
    if height * zoom + MARGIN * 2 < canvas.height() - BAR:
        canvas.zoom_to(zoom)
        assert shown(page) == [True, False]


def test_right_drag_scrolls(shop):
    page = shop.open("Title")
    canvas, menus = page.canvas, []
    canvas.menu_wanted.disconnect()
    canvas.menu_wanted.connect(lambda *_: menus.append(list(canvas.chosen)))
    canvas.zoom_to(6)
    spot, before = shop.middle("Start"), QPointF(canvas.corner)

    def drag(way):
        shop.move(QEvent.Type.MouseButtonPress, spot, RIGHT, RIGHT)
        assert canvas.cursor().shape() != Qt.CursorShape.ClosedHandCursor
        shop.move(QEvent.Type.MouseMove, spot + way, NO, RIGHT)
        shape = canvas.cursor().shape()
        shop.move(QEvent.Type.MouseButtonRelease, spot + way, RIGHT, NO)
        assert canvas.cursor().shape() != Qt.CursorShape.ClosedHandCursor
        return shape
    assert drag(QPointF(-30, 20)) == Qt.CursorShape.ClosedHandCursor
    assert canvas.corner - before == QPointF(-30, 20) and not menus and not canvas.chosen
    # 収まっていれば、つかんでも動かない
    canvas.fit()
    spot, before = shop.middle("Start"), QPointF(canvas.corner)
    assert drag(QPointF(50, 50)) == Qt.CursorShape.ClosedHandCursor and canvas.corner == before and canvas.fitting and not menus
    # 動かさなければ、離したときに選んでメニューを開く
    shop.move(QEvent.Type.MouseButtonPress, spot, RIGHT, RIGHT)
    assert not menus
    shop.move(QEvent.Type.MouseButtonRelease, spot, RIGHT, NO)
    assert menus == [["Start"]]


# ---- 左の一覧

def test_shelves(shop, qtbot):
    page = shop.open("Title")
    shelves = page.shelves
    assert [fold.text() for fold in shelves.folds.values()] == ["▼　UI", "▼　ヒエラルキー"]
    before = page.tree.height()
    shelves.folds["Parts"].click()
    qtbot.waitUntil(lambda: page.tree.height() > before + 100)
    assert not page.palette_list.isVisible() and not settings.scene_shelf("Parts") and settings.scene_shelf("Tree")
    # ほかのタブも同じ。すべて畳んでも、見出しは上に詰める
    other = shop.open("Shop")
    assert not other.palette_list.isVisible() and other.tree.isVisible()
    other.shelves.folds["Tree"].click()
    qtbot.waitUntil(lambda: other.shelves.folds["Tree"].mapTo(other.shelves, other.shelves.rect().topLeft()).y() < 80)
    assert not other.tree.isVisible()
    for name in ("Parts", "Tree"):
        other.shelves.folds[name].click()
    qtbot.waitUntil(lambda: other.tree.height() > 150 and other.palette_list.height() > 100)


def test_every_kind_has_icon(qtbot):
    pictures = {kind: part_icon(kind).pixmap(16, 16).toImage() for kind in PARTS}
    assert DRAW.keys() == PARTS.keys()
    kinds = list(pictures)
    assert all(pictures[a] != pictures[b] for index, a in enumerate(kinds) for b in kinds[index + 1:])


def test_words(hand):
    page = hand.open("Title")
    model = hand.window.project.model
    tree = page.tree
    assert tree.alternatingRowColors() and page.palette_list.alternatingRowColors()
    assert all(not row.icon(0).isNull() for row in tree.rows.values()) and not page.palette_list.item(0).icon().isNull()

    def words(**values):
        return part_words(dict(id="A", name="", memo="", locked=False) | values, model)
    text = dict(value="はじめ\nから")
    assert words(type="Button", text=text) == "A：はじめ から" and words(type="Button", text=text, name="開始") == "開始：はじめ から"
    assert words(type="Button", text=dict(value="開始"), name="開始") == "開始" and words(type="Panel", arrange="None", locked=True) == "🔒 A"
    assert words(type="Panel", arrange="Vertical") == "A：縦に並べる" and words(type="Slider", min=0, max=1.5) == "A：0～1.5"
    assert words(type="DropDown", options=[dict(id="X", text="甲"), dict(id="Y", text="乙")], selected="Y") == "A：乙" and words(type="ScrollArea") == "A"
    assert words(type="TextInput", value="", hint="名前を入力") == "A：名前を入力"
    assert part_tip(dict(id="StartButton", type="Button", memo="ゲーム開始ボタンです")) == "ボタン\nID: StartButton\nゲーム開始ボタンです"


def test_every_sample_part_has_words(shop, board):
    for artist in (shop, board):
        for id in artist.model.scenes:
            page = artist.open(id)
            assert all(row.text(0) for row in page.tree.rows.values())


def test_tip_shows_icon(hand, monkeypatch):
    page = hand.open("Title")
    tips.attach(page)
    monkeypatch.setattr(tips, "active", lambda: True)
    row = page.tree.rows["Start"]
    page.tree.entered.emit(page.tree.indexFromItem(row))
    label = tips.Tips.shared().label
    assert label.picture is not None and label.text().lstrip("\u00a0").startswith("ボタン\nID: Start") and label.text().startswith("\u00a0")
    # 印のない説明には、残さない
    tips.Tips.shared().show(page.canvas, "説明")
    assert tips.Tips.shared().label.picture is None and tips.Tips.shared().label.text() == "説明"
    tips.Tips.shared().hide()


def test_lines_are_drawn(shop):
    """一番上の部品と、その子に、枝分かれする線を引く。"""
    page = shop.open("Title")
    tree = page.tree
    image = tree.viewport().grab().toImage()
    line, ratio = theme.color("handle"), image.devicePixelRatio()
    for id, level in (("Back", 0), ("Logo", 0), ("Start", 1), ("Quit", 1)):
        box = tree.visualItemRect(tree.rows[id])
        x = level * tree.indentation() + tree.indentation() // 2
        assert any(image.pixelColor(round((x + shift) * ratio), round((box.bottom() - 3 if id == "Back" else box.top() + 3) * ratio)) == line for shift in (0, 1)), id
