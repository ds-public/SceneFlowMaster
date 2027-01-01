"""「プレハブ編集」のタブ。一覧、プレビュー、Tween の再生、編集するタブへの移動。"""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("pytestqt")

from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMenu, QPushButton

from gui_sample import Clock
from scene_flow_master.application import composing
from scene_flow_master.gui.part_icons import part_icon
from test_scene_page import hand, window  # noqa: F401

LEFT = Qt.MouseButton.LeftButton
SLIDE = [dict(property="position", offset=[20, 0], delay=0, duration=0.4, ease="Linear")]


@pytest.fixture
def page(hand):  # noqa: F811
    found = hand.window.prefabs
    assert hand.window.edit([dict(op="DuplicatePrefab", id="ShopItem", to="Another"), dict(op="SetPrefab", id="Another", values=dict(name="別の項目")),
                             composing.set_tweens(hand.model.prefabs["ShopItem"], "Root", "enter", SLIDE),
                             composing.set_element(hand.model.prefabs["ShopItem"], "Root", styleOverrides=dict(Normal=dict(background="#FF8040FF")))], "x")
    hand.window.tabs.setCurrentWidget(found)
    return found


def click(page, row, double=False):
    spot = page.list.visualItemRect(page.list.item(row)).center()
    QTest.mouseClick(page.list.viewport(), LEFT, pos=spot)
    if double:
        QTest.mouseDClick(page.list.viewport(), LEFT, pos=spot)


def rows(page):
    return [page.list.item(row).data(Qt.ItemDataRole.UserRole) for row in range(page.list.count())]


def test_click_previews_and_double_click_opens(page):
    window = page.host
    assert rows(page) == ["Another", "ShopItem"] and page.id == "Another" and page.list.item(0).text() == "別の項目"
    count = window.tabs.count()
    click(page, 1)
    assert page.id == page.canvas.document.id == "ShopItem" and window.tabs.count() == count and window.tabs.currentWidget() is page
    click(page, 1, True)
    opened = window.tabs.currentWidget()
    assert (opened.id, opened.prefab) == ("ShopItem", True) and window.tabs.count() == count + 1
    # 編集した内容は、戻ったときに反映する
    assert opened.apply([composing.set_element(opened.document, "Root", rect=dict(sizeDelta=[64, 32]))], "")
    window.tabs.setCurrentWidget(page)
    assert page.id == "ShopItem" and page.canvas.easel.area == (64, 32)


def test_view_changes_nothing(page, hand):  # noqa: F811
    click(page, 1)
    before, canvas = dict(page.project.files), page.canvas
    middle = QPointF(canvas.width() / 2, canvas.height() / 2)
    hand.canvas = canvas
    hand.pull(middle, middle + QPointF(30, 30))
    hand.tap(middle)
    for key in (Qt.Key.Key_Right, Qt.Key.Key_Delete):
        QTest.keyClick(canvas, key)
    assert canvas.chosen == [] and dict(page.project.files) == before and not canvas.acceptDrops()


def test_play_whole_tween(page):
    click(page, 0)
    # 動きのないものは、再生できない
    assert not page.player.play_button.isEnabled() and not page.player.scroll.isVisible() and not page.player.add_button.isVisible()
    click(page, 1)
    player, clock = page.player, Clock()
    player.clock = clock
    assert player.play_button.isEnabled() and player.whole == 400
    still = page.canvas.easel.image().tobytes()
    player.play()
    clock.now += 0.2 / player.speed
    player.tick()
    assert page.moment == ("enter", 200) and page.canvas.easel.image().tobytes() != still
    # ほかのプレハブへ替えると、止めて、配置した姿を示す
    click(page, 0)
    assert page.moment is None and not player.timer.isActive()
    click(page, 1)
    player.play()
    page.host.tabs.setCurrentIndex(0)
    assert page.moment is None and not player.timer.isActive()
    page.host.tabs.setCurrentWidget(page)
    player.show_phase("exit")
    assert not player.play_button.isEnabled()


def test_create_rename_duplicate_delete(page, hand):  # noqa: F811
    window = page.host
    assert not [made for made in window.flow.findChildren(QPushButton) if "プレハブ" in made.text()]
    hand.answers.append(lambda dialog: dialog.line.setText("Made"))
    hand.click(page, "プレハブを作成")
    assert (window.tabs.currentWidget().id, window.tabs.currentWidget().prefab) == ("Made", True)
    window.tabs.setCurrentWidget(page)
    assert page.id == "Made"
    hand.answers.append(lambda dialog: dialog.line.setText("Zoo"))
    page.change_id("Made")
    assert page.id == "Zoo" and rows(page) == ["Another", "ShopItem", "Zoo"]
    hand.answers.append(lambda dialog: dialog.line.setText("Zoo2"))
    page.duplicate("Zoo")
    assert page.id == "Zoo2"
    window.replies[:] = [0]
    page.delete("Zoo2")
    assert page.id == "Zoo" and rows(page) == ["Another", "ShopItem", "Zoo"]


def test_empty(page):
    page.show_prefab(None)
    assert page.stack.currentIndex() == 0
    page.refresh()
    assert page.stack.currentIndex() == 1 and page.id == "Another"


def test_motion_outside_frame_is_shown(page):
    click(page, 0)
    assert page.edge == (0, 0)
    click(page, 1)
    # 右へ 20 ピクセルずれた所から入る
    canvas, player = page.canvas, page.player
    width, height = canvas.easel.area
    assert page.edge == (20, 0) and canvas.easel.sheet == (width + 40, height)
    still = canvas.easel.image()
    assert still.getchannel("A").crop((20, 0, 20 + width, height)).getextrema() == (255, 255)
    assert still.getchannel("A").crop((20 + width, 0, width + 40, height)).getextrema() == (0, 0)
    player.show_time(0)
    first = canvas.easel.image().getchannel("A")
    assert first.crop((40, 0, width + 40, height)).getextrema() == (255, 255) and first.crop((0, 0, 40, height)).getextrema() == (0, 0)
    assert canvas.front.frame.width() == width + 40
    # 「全体」では、動く範囲のすべてが収まる。画面でも、枠の外に描く
    frame, reach = canvas.frame(), 20 * canvas.scale
    assert frame.left() - reach >= 0 and frame.right() + reach <= canvas.width()
    shot = canvas.grab().toImage()
    assert shot.pixelColor(round(frame.right() + reach / 2), round(frame.center().y())).name() == "#8040ff"
    # 拡大すると、外まで動かせる
    canvas.zoom_to(canvas.zoom * 8)
    bar = canvas.bars[0]
    bar.setValue(bar.maximum())
    assert canvas.frame().right() + 20 * canvas.scale <= canvas.width()
    bar.setValue(0)
    assert canvas.frame().left() - 20 * canvas.scale >= 0


def test_reach_is_limited(page):
    far = [dict(SLIDE[0], offset=[0, 100000])]
    assert page.apply([composing.set_tweens(page.project.model.prefabs["ShopItem"], "Root", "enter", far)], "x")
    click(page, 1)
    assert page.edge == (0, page.model.project.data["resolution"]["size"][1])


def choose(page, row, text):
    """右クリックのメニューを実際に開き、項目を選ぶ。"""
    spot = page.list.visualItemRect(page.list.item(row)).center()
    page.list.customContextMenuRequested.emit(spot)
    menu = [found for found in page.findChildren(QMenu) if found.isVisible()][-1]
    entry = next(entry for entry in menu.actions() if entry.text() == text)
    QTest.mouseClick(menu, LEFT, pos=menu.actionGeometry(entry).center())


def test_menu_opens_editor(page):
    choose(page, 1, "編集")
    opened = page.host.tabs.currentWidget()
    assert opened is not page and (opened.id, opened.prefab) == ("ShopItem", True)
    # 名前の左に、プレハブの印を示す
    tabs = page.host.tabs
    assert tabs.tabIcon(tabs.currentIndex()).pixmap(16, 16).toImage() == part_icon("Prefab").pixmap(16, 16).toImage()


def test_name_and_memo(page, hand):  # noqa: F811
    window = page.host

    def write(name, memo):
        def answer(dialog):
            dialog.name.setText(name)
            dialog.memo.setPlainText(memo)
        hand.answers.append(answer)
        choose(page, 0, "名前と説明を設定…")
    write("並べる品", "店で使う\n2 行目")
    data = hand.model.prefabs["Another"].data
    assert (data["name"], data["memo"]) == ("並べる品", "店で使う\n2 行目")
    assert page.list.item(0).text() == "並べる品" and page.list.item(0).toolTip() == "ID: Another\n店で使う\n2 行目"
    # 空なら、ID を示す
    write("", "")
    assert page.list.item(0).text() == "Another" and page.list.item(0).toolTip() == "ID: Another"
    window.undo()
    assert page.list.item(0).text() == "並べる品"
