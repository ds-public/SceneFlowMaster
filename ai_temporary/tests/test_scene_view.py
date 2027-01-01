"""シーン編集の、見える範囲の移動と、左の「UI」「ヒエラルキー」。"""

import json
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("pytestqt")

from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, Qt
from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox

from scene_flow_master.adapters import settings
from scene_flow_master.application import composing
from scene_flow_master.gui import theme, tips
from scene_flow_master.gui.anchor_picker import SIDE
from scene_flow_master.gui.part_icons import DRAW, part_icon
from scene_flow_master.gui.scene_canvas import BAR, MARGIN, MIME, palette_data
from scene_flow_master.gui.scene_names import PARTS
from scene_flow_master.gui.scene_tree import part_tip, part_words
from scene_flow_master.gui.window import Window
from gui_sample import Clock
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
    assert tree.alternatingRowColors() and page.palette_list.basic.alternatingRowColors()
    assert all(not row.icon(0).isNull() for row in tree.rows.values()) and not page.palette_list.basic.item(0).icon().isNull()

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


# ---- 右側と下側の折り畳み

def test_side_and_below_fold(shop, qtbot):
    page = shop.open("Title")
    QApplication.processEvents()
    width, height, side, below = page.canvas.width(), page.canvas.height(), page.side_box.width(), page.below.height()
    page.side_box.button.click()
    page.below.button.click()
    QApplication.processEvents()
    assert not page.inspector.isVisible() and page.side_box.width() == 16 and page.canvas.width() > width + 250
    assert not page.tween_panel.isVisible() and page.below.height() < 50 and page.canvas.height() > height + 80
    assert not settings.scene_shelf("Side") and not settings.scene_shelf("Below")
    # 選んでも開かず、ほかのタブも同じ状態で開く
    page.canvas.choose(["Logo"])
    assert not page.inspector.isVisible()
    other = shop.open("Shop")
    QApplication.processEvents()
    assert other.side_box.width() == 16 and other.below.height() < 50 and not other.inspector.isVisible()
    # 見出しを押すと、その内容を開く
    bar = other.below.tabBar()
    QTest.mouseClick(bar, Qt.MouseButton.LeftButton, NOTHING, bar.tabRect(1).center())
    other.side_box.button.click()
    QApplication.processEvents()
    assert other.problems.isVisible() and other.problems.list.isVisible() and abs(other.below.height() - below) < 12 and other.inspector.isVisible()
    page = shop.open("Title")
    QApplication.processEvents()
    assert page.tween_panel.isVisible() and abs(page.side_box.width() - side) < 3 and abs(page.below.height() - below) < 12


def test_play_while_folded(shop):
    page = shop.open("Shop")
    panel, below = page.tween_panel, page.below
    order = [panel.tools.indexOf(widget) for widget in (panel.play_button, panel.speeds, panel.stop_button)]
    clock = panel.clock = Clock()
    assert not below.shelf.isVisible()
    below.button.click()
    QApplication.processEvents()
    # 再生と速さだけが残り、画面を広くしたまま再生できる
    assert panel.play_button.isVisible() and panel.speeds.isVisible() and not panel.add_button.isVisible() and not panel.phases["enter"].isVisible()
    assert below.height() == below.head < 40 and below.rect().contains(panel.play_button.mapTo(below, panel.play_button.rect().bottomRight()))
    assert all(widget.mapTo(below, QPoint(0, 0)).y() >= 0 for widget in (panel.play_button, panel.speeds))
    panel.play_button.click()
    clock.now += 0.1
    panel.tick()
    assert page.moment == ("enter", 100) and panel.play_button.text() == "一時停止"
    panel.stop()
    below.button.click()
    QApplication.processEvents()
    assert [panel.tools.indexOf(widget) for widget in (panel.play_button, panel.speeds, panel.stop_button)] == order
    assert panel.play_button.isVisible() and panel.isAncestorOf(panel.speeds) and not below.shelf.isVisible()


# ---- 重なった部品の選択

def test_click_goes_deeper(shop):
    page = shop.open("Shop")
    canvas = page.canvas

    def click(spot, keys=Qt.KeyboardModifier.NoModifier):
        QTest.mouseClick(canvas, Qt.MouseButton.LeftButton, keys, spot.toPoint())
        return canvas.chosen
    title, money, icon = (shop.middle(id) for id in ("Title", "Money", "DetailIcon"))
    assert [node.element["id"] for node in canvas.all_at(title)] == ["Title", "Head"]
    # 子、親、子の順に選ぶ
    assert [list(click(title)) for _ in range(4)] == [["Title"], ["Head"], ["Title"], ["Head"]]
    # 別のところを押して戻ると、手前から選ぶ。同じ親の、別の子でも同じとする
    assert click(icon) == ["DetailIcon"] and click(title) == ["Title"] and click(title) == ["Head"]
    assert click(money) == ["Money"] and click(money) == ["Head"] and click(title) == ["Title"]
    # 一覧から選んだ後の 1 回目は、手前を選ぶ
    canvas.choose([])
    page.locate("Head")
    canvas.stack = []
    assert click(title) == ["Title"]
    # 親を選んでいれば、子の上からのドラッグで親を動かす
    assert click(title) == ["Head"]
    before = shop.element("Head")["rect"]["position"], shop.element("Title")["rect"]["position"]
    shop.pull(title, title + QPointF(40, 0))
    assert shop.element("Head")["rect"]["position"] != before[0] and shop.element("Title")["rect"]["position"] == before[1] and canvas.chosen == ["Head"]
    # ドラッグの後は、手前から選ぶ
    assert click(shop.middle("Title")) == ["Title"]


# ---- 目の印

NOTHING = Qt.KeyboardModifier.NoModifier


def look_at(page, id):
    tree = page.tree
    QTest.mouseClick(tree.viewport(), Qt.MouseButton.LeftButton, NOTHING, tree.eye_rect(tree.rows[id]).center())


def test_eye_hides_while_editing(shop):
    page = shop.open("Title")
    QApplication.processEvents()
    canvas, tree = page.canvas, page.tree
    before, places = canvas.front.frame.copy(), {node.key: node.matrix for node in canvas.easel.stage.walk()}
    middle = canvas.to_view(canvas.node("Start").matrix[4:])
    inside = QPointF(middle.x() + 8, middle.y() - 8)
    assert canvas.at(inside).element["id"] == "Start"
    data = shop.window.project.model.scenes["Title"].data
    look_at(page, "Menu")
    # 選択とデータは変わらず、子も隠れ、配置は変わらない
    assert page.veiled == {"Menu"} and canvas.chosen == [] and shop.window.project.model.scenes["Title"].data is data
    assert canvas.front.frame != before and places == {node.key: node.matrix for node in canvas.easel.stage.walk()}
    assert all(node.element["id"] not in ("Menu", "Start") for node in canvas.all_at(inside))
    page.choose_all()
    assert "Menu" not in canvas.chosen and "Logo" in canvas.chosen
    # 編集しても、ID を変えても保つ
    assert page.rename("Menu", "Buttons") and page.veiled == {"Buttons"}
    # 並んだ兄弟の 1 つだけを隠しても、詰めない
    look_at(page, "Buttons")
    assert canvas.front.frame == before
    look_at(page, "Start")
    assert places["Quit"] == canvas.node("Quit").matrix and canvas.front.frame != before
    look_at(page, "Start")
    assert page.veiled == set() and canvas.front.frame == before
    # 目の印の右を押すと、選ぶ
    spot = tree.eye_rect(tree.rows["Quit"])
    QTest.mouseClick(tree.viewport(), Qt.MouseButton.LeftButton, NOTHING, spot.center() + QPoint(24, 0))
    assert canvas.chosen == ["Quit"] and not page.veiled


@pytest.mark.parametrize("id, text", [("Title", "スクリーン"), ("Footer", "レイアウト"), ("ConfirmBuy", "ダイアログ")])
def test_caption_tells_whose_settings(shop, id, text):
    """何も選んでいないときは、画面そのものの情報であることを、一番上に示す。"""
    page = shop.open(id)
    page.canvas.choose([])
    QApplication.processEvents()
    caption = page.setting_panel.caption
    assert caption.isVisible() and caption.label.text() == f"{text}のプロパティ" and not caption.mark.pixmap().isNull()
    assert caption.mapTo(page.inspector.widget(), QPoint(0, 0)).y() < page.setting_panel.form.mapTo(page.inspector.widget(), QPoint(0, 0)).y() < 80
    page.canvas.choose([composing.names(page.document)[0]])
    assert not caption.isVisible()


def test_caption_of_parts(shop):
    """部品を選ぶと、種類の印と、名前（なければ ID）を示す。"""
    page = shop.open("Title")
    page.canvas.choose(["Start"])
    QApplication.processEvents()
    panel = page.element_panel
    element = panel.element
    assert panel.caption.words == f"ボタン　{element['name'] or 'Start'}のプロパティ" == panel.caption.label.text()
    assert panel.caption.mark.pixmap().toImage() == part_icon("Button").pixmap(16, 16).toImage()
    width = page.inspector.widget().width()
    for name in ("決定のボタン", "とても長い名前" * 12, ""):
        assert panel.set("名前を変える", name=name)
        QApplication.processEvents()
        text = panel.caption.label.text()
        assert panel.caption.words == f"ボタン　{name or 'Start'}のプロパティ" and text.endswith("のプロパティ")
        assert ("…" in text) == (len(name) > 50) == bool(panel.caption.label.toolTip()) and page.inspector.widget().width() == width
    page.canvas.choose(["Start", "Setting"])
    assert page.many_panel.caption.label.text() == "2 個の部品のプロパティ" and not page.many_panel.caption.mark.isVisible()


def test_caption_of_prefab(shop):
    page = shop.window.open_prefab("ShopItem") or shop.window.tabs.currentWidget()
    page.canvas.choose([])
    assert page.setting_panel.caption.isVisible() and page.setting_panel.caption.label.text() == "プレハブのプロパティ"


def test_tight_inspector(shop):
    """右側の 1 行の欄は、ほかの場所より低い。アンカーを選ぶボタンは、形を保つ。"""
    page = shop.open("Title")
    page.canvas.choose(["Logo"])
    QApplication.processEvents()
    fields = page.element_panel.fields
    heights = {fields[name].height() for name in ("id", "name", "anchorX", "pivot", "axisX", "rotation", "scale", "opacity", "style", "background")}
    assert len(heights) == 1 and heights.pop() <= page.bar.findChild(QComboBox).height() - 3
    assert fields["pivot"].y() - fields["anchorY"].y() <= 29
    made = next(iter(fields["anchor"].buttons.values()))
    assert (made.width(), made.height()) == (SIDE + 10, SIDE + 8)


# ---- 「UI」からヒエラルキーへのドラッグ

def drop_row(page, kind, id=None, share=0.5, source=None):
    """一覧から、ヒエラルキーの行へドラッグする。id を省くと、何もない所に放す。"""
    tree, port = page.tree, page.tree.viewport()
    box = tree.visualItemRect(tree.rows[id]) if id else None
    spot = QPoint(box.left() + 60, round(box.top() + share * box.height())) if id else QPoint(60, port.height() - 3)
    before, data = set(composing.names(page.document)), QMimeData()
    data.setData(MIME, palette_data(kind, source))
    for made in (QDragEnterEvent, QDragMoveEvent):
        event = made(spot, Qt.DropAction.CopyAction, data, Qt.MouseButton.LeftButton, NOTHING)
        QApplication.sendEvent(port, event)
        assert event.isAccepted()
    QApplication.sendEvent(port, QDropEvent(QPointF(spot), Qt.DropAction.CopyAction, data, Qt.MouseButton.LeftButton, NOTHING))
    assert tree.dragDropMode() == tree.DragDropMode.InternalMove
    return next(iter(set(composing.names(page.document)) - before), None)


def test_drop_into_tree(shop):
    page = shop.open("Shop")

    def rect(id):
        found = shop.element(id)["rect"]
        return [[float(value) for value in found[name]] for name in ("anchorMin", "anchorMax", "pivot", "position")]
    # 行の中央では、子の最後。親のピボットの位置に置く
    made = drop_row(page, "Label", "Head")
    assert composing.place(page.document, made) == ("Head", 2) and page.canvas.chosen == [made]
    pivot = [float(value) for value in shop.element("Head")["rect"]["pivot"]]
    assert rect(made) == [pivot, pivot, pivot, [0, 0]]
    assert page.apply([composing.set_element(page.document, "Head", rect=dict(pivot=[1, 0]))], "")
    made = drop_row(page, "Button", "Head")
    assert rect(made) == [[1, 0], [1, 0], [1, 0], [0, 0]]
    parent, child = page.canvas.node("Head"), page.canvas.node(made)
    box, inner = (composing.layout.bounds(node.matrix, node.size) for node in (parent, child))
    assert (inner[2], inner[1]) == (box[2], box[1])
    # 行の間では、その順に入る
    made = drop_row(page, "Label", "Money", 0.1)
    assert composing.place(page.document, made) == ("Head", 1)
    # 何もない所では、シーンの中央
    made = drop_row(page, "Panel")
    parent, index = composing.place(page.document, made)
    assert parent is None and index == len(page.document.data["elements"]) - 1 and rect(made) == [[0.5, 0.5]] * 3 + [[0, 0]]
    shop.window.undo()
    assert made not in composing.names(page.document)


def test_drop_into_prefab_tree(shop):
    id = next(iter(shop.model.prefabs))
    shop.window.open_prefab(id)
    page = shop.window.tabs.currentWidget()
    made = drop_row(page, "Label")
    assert composing.place(page.document, made)[0] == page.document.data["root"]["id"]


# ---- 領域の大きさ

def test_rooms_are_kept(shop):
    page = shop.open("Title")
    QApplication.processEvents()

    def pull(split, number, way):
        handle = split.handle(number)
        spot = handle.rect().center()
        QTest.mousePress(handle, Qt.MouseButton.LeftButton, NOTHING, spot)
        QTest.mouseMove(handle, spot + way)
        QTest.mouseRelease(handle, Qt.MouseButton.LeftButton, NOTHING, spot + way)

    def sizes(page):
        QApplication.processEvents()
        return [page.whole_split.sizes()[0], page.whole_split.sizes()[2], page.middle_split.sizes()[1], page.shelves.sizes()[0]]
    first = sizes(page)
    pull(page.whole_split, 1, QPoint(60, 0))
    pull(page.whole_split, 2, QPoint(-40, 0))
    pull(page.middle_split, 1, QPoint(0, -50))
    pull(page.shelves, 1, QPoint(0, 80))
    changed = sizes(page)
    assert all(abs(new - old - more) <= 2 for new, old, more in zip(changed, first, (60, 40, 50, 80))), (first, changed)
    # ほかのタブも同じ大きさで開く
    other = shop.open("Shop")
    assert all(abs(new - old) <= 2 for new, old in zip(sizes(other), changed)), (sizes(other), changed)
    # 畳んで開いても、戻る
    other.side_box.button.click()
    other.side_box.button.click()
    other.below.button.click()
    other.below.button.click()
    assert all(abs(new - old) <= 2 for new, old in zip(sizes(other), changed)), (sizes(other), changed)
    # 保存を待つ前にウィンドウを閉じても残り、次に起動したときに戻る
    pull(other.whole_split, 1, QPoint(30, 0))
    root, size = shop.window.project.root, shop.window.size()
    shop.window.close()
    assert abs(settings.rooms("sceneWhole", [0, 0, 0])[0] - changed[0] - 30) <= 2
    again = Window()
    again.resize(size)
    again.show()
    again.open_project(root)
    found = sizes(again.open_scene("Title"))
    again.close()
    assert abs(found[0] - changed[0] - 30) <= 2 and all(abs(new - old) <= 2 for new, old in zip(found[1:], changed[1:])), (found, changed)
    # 使えない値は、最初の大きさとする
    for wrong in ("a", [1, 2], [1, -1, 2], [0, 0, 0], [1, 2.5, 3], None):
        settings.save(rooms=dict(sceneWhole=wrong))
        assert settings.rooms("sceneWhole", (210, 700, 360)) == [210, 700, 360]


def test_every_page_keeps_rooms(shop):
    window, root = shop.window, shop.window.project.root

    def show(window, name):
        """その画面を開き、(分割, 境の番号, 動かす量) を返す。"""
        across, down = QPoint(40, 0), QPoint(0, -40)
        if name == "preview":
            window.play("Title")
            QApplication.processEvents()
            return [(window.preview.split, 1, QPoint(-40, 0))]
        page = dict(flow=window.flow, assets=window.assets, styles=window.styles, prefabs=window.prefabs, common=window.common).get(name)
        if page is None:
            page = (window.open_toast if name == "toast" else window.open_common_dialog)() or window.tabs.currentWidget()
        window.tabs.setCurrentWidget(page)
        if name == "styles":
            page.select(None, "Pop")
        QApplication.processEvents()
        return dict(flow=lambda: [(page.whole_split, 1, across), (page.whole_split, 2, -across), (page.middle_split, 1, down)],
                    prefabs=lambda: [(page.whole_split, 1, across)],
                    assets=lambda: [(page.whole_split, 1, across), (page.whole_split, 2, -across)],
                    styles=lambda: [(page.whole_split, 1, across), (page.whole_split, 2, -across), (page.list_split, 1, down), (page.motion, 1, down)],
                    common=lambda: [(page.whole_split, 1, across)],
                    toast=lambda: [(page.whole_split, 1, across), (page.right_split, 1, down)], dialog=lambda: [(page.whole_split, 1, across), (page.right_split, 1, down)])[name]()
    window.edit([dict(op="SetTweenPreset", id="Pop", values=dict(tweens=dict(enter=[composing.new_tween("opacity")], exit=[])))], "")
    assert window.save() is not False and not window.session.dirty
    window.resize(1600, 1000)
    kept = {}
    for name in ("flow", "assets", "styles", "prefabs", "common", "toast", "preview"):
        places = show(window, name)
        before = [split.sizes() for split, *_ in places]
        for split, number, way in places:
            handle = split.handle(number)
            spot = handle.rect().center()
            QTest.mousePress(handle, Qt.MouseButton.LeftButton, NOTHING, spot)
            QTest.mouseMove(handle, spot + way)
            QTest.mouseRelease(handle, Qt.MouseButton.LeftButton, NOTHING, spot + way)
        QApplication.processEvents()
        kept[name] = [split.sizes() for split, *_ in places]
        assert all(old != new for old, new in zip(before, kept[name])), (name, before)
    # トーストで変えた大きさは、汎用ダイアログでも使う
    kept["dialog"] = kept["toast"]
    window.close()
    again = Window()
    again.resize(1600, 1000)
    again.show()
    again.open_project(root)
    for name, wanted in kept.items():
        found = [split.sizes() for split, *_ in show(again, name)]
        assert all(abs(a - b) <= 2 for one, two in zip(found, wanted) for a, b in zip(one, two)), (name, found, wanted)
    # ウィンドウの大きさを変えても、主な領域のほかは保つ
    again.tabs.setCurrentWidget(again.flow)
    again.resize(1300, 800)
    QApplication.processEvents()
    left, _, right = again.flow.whole_split.sizes()
    assert abs(left - kept["flow"][0][0]) <= 2 and abs(right - kept["flow"][0][2]) <= 2
    # 畳んだまま起動しても、開くと、畳む前の大きさに戻る
    again.flow.side_button.click()
    again.flow.problems.title.click()
    again.close()
    last = Window()
    last.resize(1600, 1000)
    last.show()
    last.open_project(root)
    QApplication.processEvents()
    assert last.flow.whole_split.sizes()[2] == 16 and last.flow.problems.height() < 50
    last.flow.side_button.click()
    last.flow.problems.title.click()
    QApplication.processEvents()
    assert abs(last.flow.whole_split.sizes()[2] - kept["flow"][0][2]) <= 2 and abs(last.flow.middle_split.sizes()[1] - kept["flow"][2][1]) <= 2
    last.close()


# ---- 「UI」の「基本」と「プレハブ」のタブ

def prefab_rows(page):
    found = page.palette_list.prefabs
    return [(found.item(row).text(), found.item(row).data(Qt.ItemDataRole.UserRole)[1]) for row in range(found.count())]


def test_prefab_tab(hand, monkeypatch):
    page = hand.open("Title")
    parts = page.palette_list
    assert [parts.tabText(index) for index in range(parts.count())] == ["基本", "プレハブ"] and parts.currentWidget() is parts.basic
    assert "Prefab" not in [kind for kind, _ in hand.listed()[:parts.basic.count()]]
    # 何種類あっても、選ぶ画面を出さずに、ドラッグしたものを置く
    monkeypatch.setattr(page, "pick", lambda *_: pytest.fail("尋ねない"))
    assert page.apply([dict(op="SetPrefab", id="ShopItem", values=dict(name="項目")), dict(op="DuplicatePrefab", id="ShopItem", to="Another")], "")
    assert [text for text, _ in prefab_rows(page)] == ["項目（Another）", "項目（ShopItem）"]
    assert page.apply([dict(op="SetPrefab", id="Another", values=dict(name="別の項目", memo="試し"))], "")
    assert [id for _, id in prefab_rows(page)] == ["Another", "ShopItem"] and prefab_rows(page)[0][0] == "別の項目"
    assert parts.prefabs.item(0).toolTip() == "ID: Another\n試し"
    dragged = json.loads(bytes(parts.prefabs.mimeData([parts.prefabs.item(0)]).data(MIME)))
    hand.drop(dragged[0], hand.spot_in(None), dragged[1])
    assert hand.element(page.canvas.chosen[0])["prefab"] == "Another"
    made = drop_row(page, "Prefab", "Menu", source="ShopItem")
    assert hand.element(made)["prefab"] == "ShopItem" and composing.place(page.document, made)[0] == "Menu"
    page.canvas.choose([])
    parts.prefabs.itemActivated.emit(parts.prefabs.item(0))
    assert hand.element(page.canvas.chosen[0])["prefab"] == "Another"


def test_prefab_tab_is_shared_and_absent_in_prefab(hand):
    page = hand.open("Title")
    page.palette_list.setCurrentIndex(1)
    assert settings.scene_part_tab(("Basic", "Prefab")) == "Prefab"
    assert hand.open("Shop").palette_list.currentIndex() == 1
    # プレハブは入れ子にできないので、タブをなくし、基本の UI だけを並べる
    inner = hand.open("ShopItem", True).palette_list
    assert inner.count() == 1 and not inner.tabBar().isVisible() and inner.basic.isVisible()
    assert hand.listed() and all(kind != "Prefab" for kind, _ in hand.listed())
    # シーンで選んだタブは、変わらない
    assert settings.scene_part_tab(("Basic", "Prefab")) == "Prefab"


def test_no_prefab_tells_how_to_make(shop):
    page = shop.open("Title")
    model = shop.model
    parts = page.palette_list
    assert parts.prefab_room.currentWidget() is parts.prefabs
    parts.show_parts(composing.kinds(model, page.document), type("Empty", (), dict(prefabs={}))())
    assert parts.prefab_room.currentWidget() is parts.empty and "プレハブを作成" in parts.empty.text()
