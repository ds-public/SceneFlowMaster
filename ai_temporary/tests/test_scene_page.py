"""シーン編集の画面。選択、ドラッグ、写す、ロック、状態、カーソルの移動、Tween、AI の作業の開始。"""

import json
import os
from pathlib import Path

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("pytestqt")

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFormLayout, QLabel, QMenu

from gui_sample import LEFT, NONE, Clock, Pad, Silent
from sample import build
from samples import copied
from scene_driver import Artist
from scene_flow_master.adapters import settings
from scene_flow_master.application import composing, rendering, saving
from scene_flow_master.cli import execute
from scene_flow_master.gui import preview
from scene_flow_master.gui import window as window_module
from scene_flow_master.gui.tween_panel import ROW, TOP
from scene_flow_master.gui.window import Window
from test_flow_page import begin

SAMPLES = Path(__file__).resolve().parents[2] / "Samples"
CONTROL, SHIFT, ALT = Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.ShiftModifier, Qt.KeyboardModifier.AltModifier
K = Qt.Key


def opened(qtbot, monkeypatch, root):
    monkeypatch.setattr(window_module, "PreviewWindow", lambda parent: preview.PreviewWindow(parent, audio=Silent, clock=Clock(), pad=Pad()))
    found = Window()
    qtbot.addWidget(found)
    found.asked, found.replies = [], []
    monkeypatch.setattr(found, "ask", lambda *args: found.asked.append(args) or (found.replies.pop(0) if found.replies else len(args[2]) - 1))
    found.resize(1500, 950)
    found.show()
    found.open_project(root)
    found.flow.painter.stop()
    return found


@pytest.fixture
def window(qtbot, tmp_path, monkeypatch):
    found = opened(qtbot, monkeypatch, build(tmp_path / "Game"))
    yield found
    found.replies[:] = [1]
    found.close()


@pytest.fixture
def hand(window, monkeypatch):
    return Artist(window, monkeypatch)


def sample(name, grid=1):
    """見本を開く hand を作る。grid は、シーン編集のグリッド。"""
    @pytest.fixture
    def made(qtbot, tmp_path, monkeypatch):
        root = tmp_path / name
        copied(name, root)
        settings.save(sceneGrid=grid)
        found = opened(qtbot, monkeypatch, root)
        yield Artist(found, monkeypatch)
        found.replies[:] = [1]
        found.close()
    return made


shop, board = sample("ForestShop", 8), sample("TaskBoard")


def rect(hand, id):
    return {name: [float(value) for value in values] if isinstance(values, list) else float(values) for name, values in hand.element(id)["rect"].items()}


# ---- 選ぶ、動かす

def test_select_and_drag(shop):
    page = shop.open("Title")
    shop.tap(shop.middle("Logo"))
    assert page.canvas.chosen == ["Logo"] and page.element_panel.isVisible() and page.tree.selectedItems()[0].data(0, Qt.ItemDataRole.UserRole) == "Logo"
    before, start = rect(shop, "Logo"), shop.middle("Logo")
    # 途中はデータを変えず、放したときに 1 回の操作となる
    shop.pull(start, start + QPointF(33, 18), drop=False)
    assert rect(shop, "Logo") == before and page.canvas.drag["rects"] and page.dragging
    shop.move(QEvent.Type.MouseButtonRelease, start + QPointF(33, 18), LEFT, Qt.MouseButton.NoButton)
    after = rect(shop, "Logo")
    assert after["position"] != before["position"] and all(value % 8 == 0 for value in after["position"])
    shop.window.undo()
    assert rect(shop, "Logo") == before and not shop.window.session.dirty
    # Escape で取り消す
    shop.pull(start, start + QPointF(33, 18), drop=False)
    QTest.keyClick(page.canvas, K.Key_Escape)
    shop.move(QEvent.Type.MouseButtonRelease, start + QPointF(33, 18), LEFT, Qt.MouseButton.NoButton)
    assert rect(shop, "Logo") == before and not page.canvas.drag and page.canvas.chosen == ["Logo"]
    # Alt は、揃えずに動かす
    shop.pull(start, start + QPointF(shop.canvas.scale * 3, 0), ALT)
    assert rect(shop, "Logo")["position"][0] == before["position"][0] + 3


def test_grips(shop):
    page = shop.open("Title")
    shop.tap(shop.middle("Logo"))
    before = rect(shop, "Logo")
    end = shop.grip((1, 0)) + QPointF(16 * page.canvas.scale, 0)
    shop.pull(shop.grip((1, 0)), end)
    after = rect(shop, "Logo")
    assert after["sizeDelta"] == [before["sizeDelta"][0] + 16, before["sizeDelta"][1]] and after["position"] == before["position"]
    shop.pull(shop.grip(None), shop.middle("Logo") + QPointF(400, 3), SHIFT)
    assert rect(shop, "Logo")["rotation"] % 15 == 0 and rect(shop, "Logo")["rotation"] != 0


def test_keys(shop):
    page = shop.open("Title")
    page.canvas.choose(["Logo"])
    before = rect(shop, "Logo")["position"]
    for _ in range(3):
        QTest.keyClick(page.canvas, K.Key_Right)
    QTest.keyClick(page.canvas, K.Key_Down, SHIFT)
    assert rect(shop, "Logo")["position"] == [before[0] + 3, before[1] - 8]
    # 続けて動かしたものは、まとめて戻る
    shop.window.undo()
    assert rect(shop, "Logo")["position"] == before
    page.canvas.choose(["Start"])
    before = rect(shop, "Start")
    QTest.keyClick(page.canvas, K.Key_Right)
    assert rect(shop, "Start") == before and "整列" in page.note.text()
    QTest.keyClick(page.canvas, K.Key_Escape)
    assert page.canvas.chosen == ["Menu"]
    QTest.keyClick(page.canvas, K.Key_Escape)
    assert page.canvas.chosen == [] and page.setting_panel.isVisible()


def test_band_many_and_align(board):
    page = board.open("EditTask")
    board.window.asked.clear()
    page.canvas.choose(["NameName"])
    board.tap(board.middle("LimitName"), CONTROL)
    board.tap(board.middle("StateName"), SHIFT)
    assert page.canvas.chosen == ["NameName", "LimitName", "StateName"] and page.many_panel.isVisible()
    board.tap(board.middle("StateName"), CONTROL)
    assert page.canvas.chosen == ["NameName", "LimitName"]
    start = board.middle("NameName")
    before = [rect(board, id)["position"] for id in page.canvas.chosen]
    board.pull(start, start + QPointF(40, 0))
    moved = [rect(board, id)["position"] for id in page.canvas.chosen]
    assert moved[0][0] - before[0][0] == moved[1][0] - before[1][0] > 0
    page.canvas.choose(["NameName", "StateName"])
    board.click(page.many_panel, "左揃え")
    assert rect(board, "StateName")["position"][0] == rect(board, "NameName")["position"][0]
    page.canvas.choose(["NameName", "LimitName", "StateName"])
    board.click(page.many_panel, "上下に等間隔")
    page.many_panel.form.fields["enabled"].click()
    assert not any(board.element(id)["enabled"] for id in page.canvas.chosen) and not board.window.asked
    # 何もないところからのドラッグで囲む
    canvas = page.canvas
    corner = canvas.to_view((2, canvas.easel.area[1] - 2))
    board.pull(corner, canvas.to_view((canvas.easel.area[0] - 2, 2)))
    assert canvas.chosen == ["Window"]


def test_zoom(shop):
    page = shop.open("Title")
    canvas = page.canvas
    assert canvas.zoom == 2 and canvas.fitting
    # 収まる間は中央に置く。収まらなくなってからは、マウスの下の点を動かさない
    canvas.zoom_to(6)
    spot = QPointF(200, 210)
    point = canvas.to_scene(spot)
    for _ in range(20):
        QApplication.sendEvent(canvas, QWheelEvent(spot, canvas.mapToGlobal(spot), QPoint(), QPoint(0, 120), Qt.MouseButton.NoButton, NONE, Qt.ScrollPhase.NoScrollPhase, False))
    assert canvas.zoom == 16
    assert all(abs(a - b) < 0.5 for a, b in zip(canvas.to_scene(spot), point))
    canvas.zoom_to(0.01)
    assert canvas.zoom == 0.25
    canvas.fit()
    assert canvas.zoom == 2 and page.zoom_label.text() == "200%"


# ---- 加える、写す、階層

def test_drop_into_panel_and_double_click(hand):
    page = hand.open("Title")
    hand.drop("Label", hand.spot_in("Menu"))
    assert composing.place(page.document, page.canvas.chosen[0])[0] == "Menu"
    hand.drop("Panel", hand.spot_in(None))
    made = page.canvas.chosen[0]
    assert composing.place(page.document, made)[0] is None
    palette = page.palette_list.basic
    row = next(row for row in range(palette.count()) if palette.item(row).data(Qt.ItemDataRole.UserRole)[0] == "Image")
    palette.itemActivated.emit(palette.item(row))
    # 画像は 1 つしかないので、尋ねない。選んでいたパネルの中に入る
    assert hand.element(page.canvas.chosen[0])["image"] == "Frame" and composing.place(page.document, page.canvas.chosen[0])[0] == made


def test_copy_paste_duplicate_delete(hand):
    page = hand.open("Title")
    page.canvas.setFocus()
    page.canvas.choose(["Start"])
    before = rect(hand, "Start")["position"]
    QTest.keyClick(page.canvas, K.Key_C, CONTROL)
    for number in (1, 2):
        page.canvas.choose(["Start"])
        QTest.keyClick(page.canvas, K.Key_V, CONTROL)
        assert rect(hand, page.canvas.chosen[0])["position"] == [before[0] + 8 * number, before[1] - 8 * number]
    QTest.keyClick(page.canvas, K.Key_D, CONTROL)
    assert len(hand.element("Menu")["children"]) == 4
    QTest.keyClick(page.canvas, K.Key_Delete)
    assert len(hand.element("Menu")["children"]) == 3 and not page.canvas.chosen
    # ほかのシーンへ。位置は変えない
    other = hand.open("Confirm")
    QTest.keyClick(other.canvas, K.Key_V, CONTROL)
    assert other.canvas.chosen == ["Start"] and rect(hand, "Start")["position"] == before
    # 切り取って、同じ所へ戻す
    QTest.keyClick(other.canvas, K.Key_X, CONTROL)
    assert "Start" not in composing.names(other.document)
    QTest.keyClick(other.canvas, K.Key_V, CONTROL)
    assert rect(hand, "Start")["position"] == before and not hand.window.asked


def test_typing_keys_do_not_touch_parts(hand):
    page = hand.open("Title")
    page.canvas.choose(["Start"])
    field = page.element_panel.fields["name"]
    field.setFocus()
    QTest.keyClicks(field, "abc")
    QTest.keyClick(field, K.Key_Backspace)
    QTest.keyClick(field, K.Key_Delete)
    QTest.keyClick(field, K.Key_A, CONTROL)
    QTest.keyClick(field, K.Key_C, CONTROL)
    assert "Start" in composing.names(page.document) and field.text() == "ab" and page.canvas.chosen == ["Start"]


def test_tree_order(shop):
    page = shop.open("Title")
    tree = page.tree

    def spot(id, share):
        box = tree.visualItemRect(tree.rows[id])
        return QPoint(box.left() + 20, round(box.top() + share * box.height()))
    assert tree.target(spot("Menu", 0.5)) == ("Menu", None) and tree.target(spot("Menu", 0.1)) == (None, 2)
    assert tree.target(spot("Menu", 0.9)) == ("Menu", 0) and tree.target(spot("Continue", 0.9)) == ("Menu", 2)
    tree.moved.emit(["Quit"], *tree.target(spot("Start", 0.1)))
    assert [item["id"] for item in shop.element("Menu")["children"]] == ["Quit", "Start", "Continue", "Setting"]
    page.canvas.choose(["Quit"])
    page.reorder(10 ** 6)
    assert [item["id"] for item in shop.element("Menu")["children"]][-1] == "Quit"
    # 自分の中へは動かせない
    assert not composing.can_hold(page.document, ["Menu"], "Menu")


def test_lock(hand):
    page = hand.open("Title")
    page.canvas.choose(["Menu"])
    QTest.keyClick(page.canvas, K.Key_L, CONTROL)
    assert hand.element("Menu")["locked"] and not page.canvas.grips()
    before, start = rect(hand, "Menu"), hand.middle("Menu")
    hand.pull(start, start + QPointF(40, 40))
    QTest.keyClick(page.canvas, K.Key_Right)
    assert rect(hand, "Menu") == before
    page.canvas.choose(["Menu"])
    QTest.keyClick(page.canvas, K.Key_L, CONTROL)
    assert not hand.element("Menu")["locked"]


def test_menu_lists_parts_under_cursor(shop, monkeypatch):
    page = shop.open("Title")
    seen = []
    monkeypatch.setattr(shop.window, "hold", lambda run: seen.append([entry.text() for entry in page.findChildren(QMenu, options=Qt.FindChildOption.FindDirectChildrenOnly)[-1].actions()]))
    right = Qt.MouseButton.RightButton
    shop.move(QEvent.Type.MouseButtonPress, shop.middle("Start"), right, right)
    assert not seen and not page.canvas.chosen
    shop.move(QEvent.Type.MouseButtonRelease, shop.middle("Start"), right, Qt.MouseButton.NoButton)
    assert seen[0][0] == "ここにある部品を選ぶ" and page.canvas.chosen == ["Start"]


# ---- プロパティ

def test_anchor_numbers(shop):
    """軸ごとに、最小と最大で入力する。"""
    page = shop.open("Title")
    page.canvas.choose(["Logo"])
    panel = page.element_panel
    marks = lambda name: [label.text() for label in panel.fields[name].findChildren(QLabel)]
    assert marks("anchorX") == marks("anchorY") == ["Min", "Max"]
    # 倍率は、見た目の倍率と同じ名前のため、欄の並びから探す
    lines = panel.fields["rotation"].parentWidget().layout()
    after = lines.itemAt(lines.getWidgetPosition(panel.fields["rotation"])[0] + 1, QFormLayout.ItemRole.FieldRole).widget()
    assert [label.text() for label in after.findChildren(QLabel)] == ["X", "Y"]
    assert marks("axisX") == ["X", "W"] and marks("axisY") == ["Y", "H"]
    QTest.mouseClick(panel.fields["anchor"].buttons["Stretch", "Stretch"], LEFT)
    assert [float(value) for name in ("anchorX", "anchorY") for value in panel.fields[name].known] == [0, 1, 0, 1]
    ranges = lambda: (rect(shop, "Logo")["anchorMin"], rect(shop, "Logo")["anchorMax"])
    panel.fields["anchorX"].parts[0].setValue(0.25)
    panel.fields["anchorY"].parts[1].setValue(0.75)
    assert ranges() == ([0.25, 0], [1, 0.75])
    # 追い越したら、もう一方も合わせる
    panel.fields["anchorX"].parts[1].setValue(0.1)
    assert ranges() == ([0.1, 0], [0.1, 0.75])
    panel.fields["anchorX"].parts[0].setValue(0.5)
    assert ranges() == ([0.5, 0], [0.5, 0.75])


def test_look_override_and_reset(shop):
    page = shop.open("Title")
    page.canvas.choose(["Start"])
    panel = page.element_panel
    normal = page.canvas.front.frame.copy()
    shop.fill(panel, state="Hover")
    assert page.canvas.front.frame != normal
    shop.fill(panel, tint="#FFFF0000")
    assert shop.element("Start")["styleOverrides"] == {"Hover": {"tint": "#FFFF0000"}} and panel.fields["tint-reset"].isEnabled()
    color = page.canvas.front.frame.pixelColor(130, 100)
    assert color.red() > 0 and color.green() == color.blue() == 0
    shop.fill(panel, textColor="#FF00FF00")
    panel.fields["tint-reset"].click()
    assert shop.element("Start")["styleOverrides"] == {"Hover": {"textColor": "#FF00FF00"}}
    panel.fields["textColor-reset"].click()
    assert "styleOverrides" not in composing.saved_element(shop.window.project, page.document, "Start")
    # スタイルの画像は、外せない理由を示す
    shop.fill(panel, image="Potion")
    before = shop.element("Start")["styleOverrides"]
    assert before == {"Hover": {"image": "Potion"}}
    panel.fields["image"].setCurrentIndex(0)
    panel.fields["image"].activated.emit(0)
    assert not shop.element("Start")["styleOverrides"] and "外せません" in shop.window.asked[-1][1] and panel.fields["image"].known is not None
    # ほかを選ぶと、普段の見た目に戻る
    page.canvas.choose(["Quit"])
    assert panel.state == "Normal" and page.canvas.front.frame == normal


def test_numbers_stay_in_range(board):
    page = board.open("Preference")
    page.canvas.choose(["TextSize"])
    panel = page.element_panel
    board.fill(panel, max=16)
    assert (board.element("TextSize")["max"], board.element("TextSize")["value"]) == (16, 16) and not board.window.asked
    board.fill(panel, min=20)
    assert board.element("TextSize")["min"] == 12 and "最小" in board.window.asked[-1][1] and panel.fields["min"].known == 12


def test_list_items_fit_width(board):
    page = board.open("TaskList")
    page.canvas.choose(["Tasks"])
    check = page.element_panel.fields["fitItems"]
    assert check.text() == "項目の幅をリストに合わせる" and check.isEnabled() and check.isChecked()
    for wanted in (False, True):
        check.click()
        assert board.element("Tasks")["fitItems"] is wanted
    # 横に動かすリストでは使わない
    board.fill(page.element_panel, direction="Horizontal")
    assert not check.isEnabled()


def test_wrong_ids_and_samples_are_refused(shop):
    page = shop.open("Shop")
    shop.add(dict(id="Stock", type="ListView", itemPrefab="ShopItem", rect=dict(sizeDelta=[192, 48]), sampleItems=[dict(values=dict(name="木の剣", price=50))]))
    page.canvas.choose(["Stock"])
    for wrong in ("", "あ", "Head", "head", "Auto"):
        count = len(shop.window.asked)
        shop.fill(page.element_panel, id=wrong)
        assert len(shop.window.asked) == count + 1 and page.element_panel.fields["id"].known == "Stock", wrong
    count = len(shop.window.asked)
    column = page.element_panel.sample_names.index("price")
    shop.cell(0, column, "高い")
    assert len(shop.window.asked) == count + 1 and shop.element("Stock")["sampleItems"][0]["values"]["price"] == 50
    assert page.element_panel.fields["sampleItems"].item(0, column).text() == "50"


def test_prefab_values_and_open(hand):
    page = hand.open("Shop")
    page.canvas.choose(["Item"])
    panel = page.element_panel
    hand.fill(panel, **{"overrides.name": "鉄の剣"})
    assert hand.element("Item")["overrides"] == {"name": "鉄の剣"}
    hand.click(panel, "プレハブを編集する")
    inner = hand.window.tabs.currentWidget()
    assert (inner.id, inner.prefab) == ("ShopItem", True) and hand.window.selected() != "ShopItem"
    hand.sheet, hand.canvas = inner, inner.canvas
    # 根は、大きさだけを変えられる
    inner.canvas.choose(["Root"])
    assert len(inner.canvas.grips()) == 3 and not inner.usable()
    hand.fill(inner.element_panel, width=80)
    assert inner.canvas.easel.area == (80, 16)
    # 公開する名前を変えると、使っている側も直る
    inner.canvas.choose([])
    settings = inner.setting_panel
    settings.list.setCurrentRow(0)
    hand.fill(settings.detail, id="title")
    assert hand.model.scenes["Shop"].data["elements"][1]["overrides"] == {"title": "鉄の剣"} and not hand.window.asked


def test_prefab_from_element_and_rename_tab(hand):
    page = hand.open("Title")
    page.canvas.choose(["Menu"])
    hand.answers.append(lambda dialog: dialog.line.setText("MenuPart"))
    page.make_prefab()
    window = hand.window
    assert window.tabs.currentWidget().id == "MenuPart" and "Menu" in composing.names(page.document)
    hand.answers.append(lambda dialog: dialog.line.setText("Other"))
    window.tabs.currentWidget().rename_prefab("MenuPart")
    assert window.tabs.tabText(window.tabs.currentIndex()) == "Other" and "Other" in hand.model.prefabs
    window.undo()
    window.undo()
    assert [window.tabs.tabText(index) for index in range(window.tabs.count())] == ["フロー編集", "UIスタイル編集", "プレハブ編集", "素材管理", "共通設定", "タイトル"]


def test_actions_in_scene_page(hand):
    page = hand.open("Confirm")
    page.canvas.choose(["Yes"])
    panel = page.element_panel
    assert panel.starts.count() == 1 and panel.start_panel.isVisible()
    panel.start_menu.aboutToShow.emit()
    entry = next(item for item in panel.start_menu.actions() if item.isEnabled())
    entry.trigger()
    assert len(hand.element("Yes")["interactions"]) == 2 and panel.starts.count() == 2
    hand.fill(panel.start_panel.form, id="Second")
    assert hand.element("Yes")["interactions"][1]["id"] == "Second" and panel.start_panel.isVisible()
    # シーンのきっかけも、同じ所で編集する
    page.canvas.choose([])
    common = page.setting_panel.common
    common.start_menu.aboutToShow.emit()
    next(item for item in common.start_menu.actions() if item.isEnabled() and item.menu() is None).trigger()
    assert page.document.data["triggers"] and page.start_panel.isVisible()
    hand.fill(page.start_panel.form, id="Renamed")
    assert page.document.data["triggers"][0]["id"] == "Renamed" and page.start_panel.isVisible()


# ---- 見せ方

def test_area_is_not_saved(board):
    page = board.open("Main")
    page.width_box.setValue(1600)
    assert page.canvas.easel.area == (1600, 720) and not board.window.session.dirty and page.area_button.isEnabled()
    edge = page.canvas.edges()[0][1]
    board.pull(edge, edge + QPointF(50 * page.canvas.scale, 0))
    assert page.canvas.easel.area[0] == 1650 == page.width_box.value() and not board.window.session.dirty
    board.click(page, "元の広さ")
    assert page.canvas.easel.area == (1280, 720)


def test_layouts_and_screen_behind(shop):
    page = shop.open("Setting")
    assert page.shown_layouts() == ["Footer", "SettingSound"] or set(page.shown_layouts()) == {"Footer", "SettingSound"}
    page.fill_layouts()
    next(entry for entry in page.layout_menu.actions() if "SettingGame" in entry.text()).trigger()
    # 同じグループのものは、1 つだけを示す
    assert set(page.shown_layouts()) == {"Footer", "SettingGame"} and not shop.window.session.dirty
    page = shop.open("SettingSound")
    assert page.screen == "Setting" and page.canvas.has_back and page.shown_layouts() == ["Footer"]
    assert page.canvas.at(page.canvas.to_view((10, 10))) is None


def test_canvas_places_same_as_render(shop):
    """画面に示した絵と render の PNG は、合成の丸めのほかは同じになる。"""
    for id in ("Title", "Shop", "Setting"):
        page = shop.open(id)
        if page.machine:
            # シーン編集では、すべての部品を示す。render は最初のステートとする
            page.open_state(page.machine["initial"])
        frame = page.canvas.front.frame.convertToFormat(page.canvas.front.frame.Format.Format_RGBA8888)
        made = np.frombuffer(frame.constBits(), np.uint8).reshape(frame.height(), frame.bytesPerLine() // 4, 4)[:, :frame.width()].astype(int)
        gap = np.abs(made - np.asarray(rendering.Scenery(shop.window.project, id).image()).astype(int)).max(axis=2)
        assert (gap > 3).mean() < 0.0001, id


# ---- カーソルの移動

def test_links(shop):
    page = shop.open("Title")
    page.show_mode("focus")
    dots = {(id, side): spot for id, side, spot in page.canvas.dots()}
    shop.pull(dots["Start", "Up"], shop.middle("Setting"))
    assert shop.element("Start")["navigation"]["up"] == "Setting"
    assert any(now.node.key == "Start" and fixed for now, side, _, fixed in page.canvas.moves[1] if side == "Up")
    shop.picks.append(0)
    shop.pull(dots["Start", "Left"], page.canvas.to_view((4, 200)))
    assert shop.element("Start")["navigation"]["left"] == "None"
    shop.picks.append(1)
    shop.pull(dots["Start", "Left"], page.canvas.to_view((4, 200)))
    assert shop.element("Start")["navigation"]["left"] == "Auto"
    # 配置は変えられない
    before = rect(shop, "Logo")
    start = shop.middle("Logo")
    shop.pull(start, start + QPointF(40, 40))
    assert rect(shop, "Logo") == before
    page = shop.open("Setting")
    page.show_mode("focus")
    dots = {(id, side): spot for id, side, spot in page.canvas.dots()}
    target = next(spot for spot in page.canvas.moves[0] if spot.scene == "SettingSound")
    shop.pull(dots["TabSound", "Down"], page.canvas.to_view([(target.box[axis] + target.box[axis + 2]) / 2 for axis in (0, 1)]))
    assert shop.element("TabSound")["navigation"]["down"] == dict(scene="SettingSound", element=target.node.key)


# ---- Tween

def test_timeline(shop):
    page = shop.open("Title")
    panel, line = page.tween_panel, page.tween_panel.timeline
    app = QApplication.instance()
    app.processEvents()

    def pull(start, end, keys=NONE):
        for kind, spot, button, buttons in ((QEvent.Type.MouseButtonPress, start, LEFT, LEFT), (QEvent.Type.MouseMove, (start + end) / 2, Qt.MouseButton.NoButton, LEFT),
                                            (QEvent.Type.MouseMove, end, Qt.MouseButton.NoButton, LEFT), (QEvent.Type.MouseButtonRelease, end, LEFT, Qt.MouseButton.NoButton)):
            QApplication.sendEvent(line, QMouseEvent(kind, spot, line.mapToGlobal(spot), button, buttons, keys))

    def times():
        return [float(shop.element("Menu")["tweens"]["enter"][0][name]) for name in ("delay", "duration")]
    row = next(index for index, (id, number, _) in enumerate(line.rows) if (id, number) == ("Menu", 0))
    second = line.x(1) - line.x(0)
    assert times() == [0.15, 0.25]
    pull(line.bar(row).center(), line.bar(row).center() + QPointF(second * 0.1, 0))
    assert times() == [0.25, 0.25] and panel.chosen == ("Menu", 0) and page.canvas.chosen == []
    second, bar = line.x(1) - line.x(0), line.bar(row)
    pull(QPointF(bar.right() - 1, bar.center().y()), QPointF(bar.right() - 1 + second * 0.05, bar.center().y()))
    assert times() == [0.25, 0.3]
    second, bar = line.x(1) - line.x(0), line.bar(row)
    # 左端は、終わりの時刻を保つ
    pull(QPointF(bar.left() + 1, bar.center().y()), QPointF(bar.left() + 1 + second * 0.1, bar.center().y()))
    assert times() == [0.35, 0.2]
    # 帯は左右にだけ動く
    for x, shape in ((line.bar(row).center().x(), Qt.CursorShape.SizeHorCursor), (line.bar(row).right() - 1, Qt.CursorShape.SplitHCursor)):
        spot = QPointF(x, line.bar(row).center().y())
        QApplication.sendEvent(line, QMouseEvent(QEvent.Type.MouseMove, spot, line.mapToGlobal(spot), Qt.MouseButton.NoButton, Qt.MouseButton.NoButton, NONE))
        assert line.cursor().shape() == shape
    panel.pick(None)
    # 時刻のドラッグで、途中の姿を示す
    still = page.canvas.front.frame.copy()
    pull(QPointF(line.x(0), 5), QPointF(line.x(0.1), 5))
    assert page.moment == ("enter", 100) and page.canvas.still and page.canvas.front.frame != still and not page.canvas.grips()
    shop.click(panel, "配置に戻す")
    assert page.moment is None and page.canvas.front.frame == still


# 見本のお店で、出現の Tween を持つ部品
MOVING = {"Head", "TopMenu", "Talk", "CategoryBack", "GoodsBack", "Detail", "Wearer"}


def test_tween_groups(shop):
    page = shop.open("Shop")
    shop.state(None)
    panel, line = page.tween_panel, page.tween_panel.timeline
    QApplication.instance().processEvents()

    def rows():
        return [(id, number) for id, number, _ in line.rows]

    def click(row, x):
        QTest.mouseClick(line, LEFT, NONE, QPoint(x, TOP + row * ROW + ROW // 2))
    every = [("Head", None), ("Head", 0), ("Head", 1), ("GoodsBack", None), ("GoodsBack", 0), ("GoodsBack", 1)]
    assert [row for row in rows() if row[0] in ("Head", "GoodsBack")] == every and panel.chosen is None and panel.scope() is None
    # 部品の行を選ぶと、追加だけができる。画面の選択は変えない
    head = rows().index(("Head", None))
    click(head, 80)
    assert panel.chosen == ("Head", None) and page.canvas.chosen == [] and not panel.delete_button.isEnabled() and not panel.form.fields
    assert panel.target_of_add() == ("Head", "Head に追加", True) and panel.scope() == {("Head", 0), ("Head", 1)}
    # 項目の行を選ぶと、編集と削除ができる
    click(head + 1, 80)
    assert panel.chosen == ("Head", 0) and panel.delete_button.isEnabled() and "duration" in panel.form.fields and panel.scope() == {("Head", 0)}
    # 左の印で折り畳む。選んでいた項目の代わりに、部品を選ぶ
    span = line.span
    click(head, 8)
    assert ("Head", 0) not in rows() and ("GoodsBack", 0) in rows() and panel.chosen == ("Head", None) and line.span == span
    QTest.mouseDClick(line, LEFT, NONE, QPoint(80, TOP + head * ROW + 5))
    assert ("Head", 0) in rows()
    # 何もない所で、選択を外す
    panel.pick(("Head", 0))
    line.resize(line.width(), line.height() + 60)
    QTest.mouseClick(line, LEFT, NONE, QPoint(80, line.height() - 3))
    assert panel.chosen is None
    # 画面で選ぶと、その部品だけを示す。Tween がなくても追加できる
    page.canvas.choose(["GoodsBack"])
    assert rows() == every[3:] and panel.chosen == ("GoodsBack", None)
    panel.pick(None)
    assert panel.chosen == ("GoodsBack", None)
    plain = next(id for id in composing.names(page.document) if not any(composing.tweens_of(page.document, id).values()))
    page.canvas.choose([plain])
    assert rows() == [(plain, None)] and not panel.play_button.isEnabled()
    shop.choose(panel.add_menu, "不透明度")
    assert rows() == [(plain, None), (plain, 0)] and panel.chosen == (plain, 0)
    # 部品の行を選んで Delete を押しても、画面の部品は消えない
    panel.pick((plain, None))
    QTest.keyClick(line, Qt.Key.Key_Delete)
    assert page.canvas.chosen == [plain] and rows() == [(plain, None), (plain, 0)]
    panel.pick((plain, 0))
    QTest.keyClick(line, Qt.Key.Key_Delete)
    assert rows() == [(plain, None)] and page.canvas.chosen == [plain]
    page.canvas.choose(["Head", "GoodsBack"])
    assert rows() == every and panel.chosen is None and len(panel.scope()) == 4 and not panel.target_of_add()[2]
    page.canvas.choose([])
    assert {id for id, _ in rows()} == MOVING


def test_play_scope_and_speed(shop):
    page = shop.open("Shop")
    shop.state(None)
    panel, clock = page.tween_panel, Clock()
    panel.clock = clock

    def moved():
        """動かしている部品と項目。"""
        found = {}
        for node in page.canvas.easel.shown().walk():
            still = page.canvas.easel.stage.find(node.key)
            if node.parent is None and node.matrix != still.matrix:
                found.setdefault(node.key, set()).add("position")
            if node.parent is None and node.opacity != still.opacity:
                found.setdefault(node.key, set()).add("opacity")
        return found
    both = {"position", "opacity"}
    for key, wanted in ((None, dict.fromkeys(MOVING, both)), (("Head", None), {"Head": {"position", "opacity"}}),
                        (("Head", 1), {"Head": {"opacity"}}), (("GoodsBack", 0), {"GoodsBack": {"position"}})):
        panel.pick(key)
        panel.show_time(50)
        assert moved() == wanted
        panel.stop()
        assert moved() == {}
    # 0.1 倍では、0.2 秒の動きに 2 秒かかる
    panel.set_speed(0.1)
    assert settings.tween_speed() == 0.1 and panel.speeds.currentText() == "0.1 倍"
    panel.pick(("Head", None))
    shop.click(panel, "▶ 再生")
    clock.now += 1
    panel.tick()
    assert panel.timeline.now == 100
    # 途中で変えても、今の時刻から続ける
    panel.set_speed(0.5)
    panel.tick()
    assert panel.timeline.now == 100
    clock.now += 0.1
    panel.tick()
    assert panel.timeline.now == 150
    # 終わりの姿を示す時間は、速さによらない
    clock.now += 0.1 + 0.45
    panel.tick()
    assert panel.timer.isActive() and panel.timeline.now == 200
    clock.now += 0.1
    panel.tick()
    assert not panel.timer.isActive() and page.moment is None
    # ほかの行を選ぶと、再生をやめる
    shop.click(panel, "▶ 再生")
    panel.pick(("GoodsBack", None))
    assert not panel.timer.isActive() and page.moment is None


def test_play_and_presets(shop):
    page = shop.open("Title")
    panel = page.tween_panel
    clock = Clock()
    panel.clock = clock
    still = page.canvas.front.frame.copy()
    shop.click(panel, "▶ 再生")
    panel.tick()
    assert page.canvas.front.frame != still and panel.play_button.text() == "一時停止"
    # 終わりの姿を少し見せてから、配置した姿に戻り、編集できるようになる
    clock.now += panel.timeline.length / 1000 + 0.1
    panel.tick()
    assert panel.timer.isActive() and page.canvas.still and panel.timeline.now == panel.timeline.length
    clock.now += 5
    panel.tick()
    assert not panel.timer.isActive() and page.canvas.front.frame == still and not page.canvas.still and panel.play_button.text() == "▶ 再生"
    shop.click(panel, "▶ 再生")
    # 編集すると、配置した姿に戻る
    page.canvas.choose(["Logo"])
    shop.answers.append(lambda dialog: (dialog.line.setText("Drop"), dialog.name.setText("落ちる")))
    panel.register()
    assert shop.model.styles.data["tweenPresets"]["Drop"]["name"] == "落ちる" and not page.canvas.still
    page.canvas.choose(["Quit"])
    panel.fill_presets()
    next(entry for entry in panel.preset_menu.actions() if entry.text().startswith("Drop")).trigger()
    assert shop.element("Quit")["tweens"] == shop.element("Logo")["tweens"]


# ---- 検証、保存、AI の作業

def test_blocks_input_setting(shop):
    """レイアウトの設定欄で、奥への入力を止める。カーソルの移動先から、奥のスクリーンを除く。"""
    page = shop.open("Footer")
    page.canvas.choose([])
    check, _ = page.setting_panel.fields["blocksInput"]
    assert check.isVisible() and check.text() == "奥の入力をブロックする" and not check.isChecked()
    screens = lambda: [scene.id for scene in page.linkable() if scene.kind == "Screen"]
    before = screens()
    check.click()
    assert page.document.data["blocksInput"] is True and before and screens() == []
    assert "Screen" not in [stage.document.kind for stage in page.canvas.easel.focus_stages()]
    shop.window.undo()
    assert page.document.data["blocksInput"] is False and screens() == before


def test_cancel_button_setting(shop):
    """シーンの設定欄で選ぶ。ID を変えると一緒に変わり、部品を消すと外れる。"""
    page = shop.open("Setting")
    page.canvas.choose([])
    choice, _ = page.setting_panel.fields["cancelElement"]
    assert choice.isVisible() and choice.known is None
    page = shop.open("Footer")
    page.canvas.choose([])
    page.setting_panel.set("外す", cancelElement=None)
    assert page.document.data["cancelElement"] is None
    shop.fill(page.setting_panel.form, cancelElement="Back")
    assert page.document.data["cancelElement"] == "Back"
    page.apply([dict(op="RenameElement", scene="Footer", id="Back", to="Return")], "ID を変える")
    assert page.document.data["cancelElement"] == "Return"
    # Return は「お店」の上書きが使っていて消せないため、参照のないボタンで確かめる
    page = shop.open("Opening")
    page.canvas.choose([])
    page.apply([dict(op="SetScene", id="Opening", values=dict(cancelElement="Skip"))], "指定する")
    assert page.document.data["cancelElement"] == "Skip"
    page.canvas.choose(["Skip"])
    page.delete()
    assert "Skip" not in composing.names(page.document) and page.document.data["cancelElement"] is None


def test_problems_in_page(shop):
    page = shop.open("Title")
    shop.window.check_problems()
    assert page.canvas.marked == {"Back": "warning"} and "警告" in page.below.tabText(1)
    page.problems.located.emit(next(item for item in page.warnings if item.place.get("element") == "Back"))
    assert page.canvas.chosen == ["Back"]


@pytest.mark.parametrize("choice", [0, 1, 2])
def test_work_starts_while_editing(hand, window, qtbot, choice):
    """入力の途中と、ドラッグの途中に、AI の作業が始まる。"""
    page, root = hand.open("Title"), window.project.root
    page.canvas.choose(["Menu"])
    before = rect(hand, "Menu")["position"]
    QTest.keyClick(page.canvas, K.Key_Right)
    field = page.element_panel.fields["name"]
    field.setFocus()
    QTest.keyClicks(field, "menu")
    window.replies[:] = [choice]
    process = begin(root, "work", "begin", "配置を直しています")
    qtbot.waitUntil(lambda: process.poll() is not None, timeout=20000)
    result = json.loads(process.communicate()[0])
    assert result["success"] == (choice != 2) and window.session.dirty == (choice == 2) and window.work_lock.suspended == (choice != 2)
    saved = next(item for item in saving.load(root).model.scenes["Title"].data["elements"] if item["id"] == "Menu")
    assert (saved["rect"]["position"][0] - before[0], saved["name"]) == ((1, "menu") if choice == 0 else (0, ""))
    if choice == 2:
        # やめたときは、入力の途中の内容も残る
        assert rect(hand, "Menu")["position"][0] == before[0] + 1 and "menu" in (hand.element("Menu")["name"], field.text())
        return
    start = hand.middle("Menu")
    hand.pull(start, start + QPointF(40, 40))
    assert not window.session.dirty
    file = root.parent / "Operations.json"
    file.write_text(json.dumps(dict(type="Operations", formatVersion=1, operations=[dict(op="SetElement", scene="Title", id="Menu", values=dict(memo="AI"))])), "utf-8")
    assert execute(["apply", "--input", str(file), "--project", str(root)])["success"] and execute(["work", "end", "--project", str(root)])["success"]
    qtbot.waitUntil(lambda: not window.work_lock.suspended, timeout=5000)
    assert hand.element("Menu")["memo"] == "AI" and hand.element("Menu")["name"] == saved["name"]
    assert page.canvas.chosen == ["Menu"] and page.element_panel.fields["memo"].toPlainText() == "AI"


def test_work_waits_for_drag(hand, window, qtbot):
    page, root = hand.open("Title"), window.project.root
    page.canvas.choose(["Menu"])
    before, start = rect(hand, "Menu")["position"], hand.middle("Menu")
    hand.pull(start, start + QPointF(40, 0), drop=False)
    process = begin(root, "work", "begin", "直しています")
    qtbot.wait(1500)
    assert process.poll() is None and page.canvas.drag
    window.replies[:] = [0]
    hand.move(QEvent.Type.MouseButtonRelease, start + QPointF(40, 0), LEFT, Qt.MouseButton.NoButton)
    qtbot.waitUntil(lambda: process.poll() is not None, timeout=20000)
    saved = next(item for item in saving.load(root).model.scenes["Title"].data["elements"] if item["id"] == "Menu")
    assert json.loads(process.communicate()[0])["success"] and saved["rect"]["position"][0] > before[0]
