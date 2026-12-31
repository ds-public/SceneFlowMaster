"""フロー編集の画面。選択、線、並びの編集、保存と確認、外の変更、復旧、AI の作業の開始。"""

import json
import os
import subprocess
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("pytestqt")

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from flow_driver import Hand
from gui_sample import LEFT, NONE, Clock, Pad, Silent
from sample import build, tree
from scene_flow_master.adapters import autosaves, settings
from scene_flow_master.application import flowing, saving
from scene_flow_master.cli import execute
from scene_flow_master.gui import preview
from scene_flow_master.gui import window as window_module
from scene_flow_master.gui.flow_view import port_key
from scene_flow_master.gui.window import Window


@pytest.fixture
def window(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr(window_module, "PreviewWindow", lambda parent: preview.PreviewWindow(parent, audio=Silent, clock=Clock(), pad=Pad()))
    found = Window()
    qtbot.addWidget(found)
    found.asked, found.replies = [], []
    # 答えを決めていない確認は、最後の選択肢（やめる側）とする
    monkeypatch.setattr(found, "ask", lambda *args: found.asked.append(args) or (found.replies.pop(0) if found.replies else len(args[2]) - 1))
    found.resize(1500, 950)
    found.show()
    found.open_project(build(tmp_path / "Game"))
    yield found
    found.replies[:] = [1]
    found.close()


@pytest.fixture
def hand(window, monkeypatch):
    return Hand(window, monkeypatch)


def data(window, id):
    return window.project.model.scenes[id].data


def rename(window, id, text):
    window.select(id)
    field = window.flow.inspector.scene_panel.form.fields["name"]
    field.setText(text)
    field.editingFinished.emit()


def cli(root, *items):
    return execute(["apply", "--input", str(operations(root, items)), "--project", str(root)])


def operations(root, items):
    file = root.parent / "Operations.json"
    file.write_text(json.dumps(dict(type="Operations", formatVersion=1, operations=items)), "utf-8")
    return file


def named(id, text):
    return dict(op="SetScene", id=id, values=dict(name=text))


def begin(root, *command):
    code = "import sys; from scene_flow_master.cli import run; sys.exit(run(sys.argv[1:]))"
    return subprocess.Popen([sys.executable, "-c", code, *command, "--project", str(root), "--json"], stdout=subprocess.PIPE, env=os.environ)


def actions(window, scene, element, start, event="Click", screen=None):
    return flowing.actions(window.project, flowing.Place(scene, element, start, event, screen))


# ---- 選択と表示

def test_nodes_edges_and_selection(window, hand):
    view = window.flow.view
    assert set(view.node_items) == set(window.project.model.scenes) and view.node_items["Title"].first
    view.show_all()
    QTest.mouseClick(view.viewport(), LEFT, NONE, hand.head("Shop"))
    assert view.chosen_nodes == {"Shop"} and window.selected() == "Shop" and window.flow.inspector.scene_panel.isVisible()
    hand.press("Shop", ("Item", "Buy"))
    assert window.flow.inspector.start_panel.isVisible() and window.flow.inspector.start_panel.editor.items[0]["dialog"] == "Confirm"
    QTest.mouseClick(view.viewport(), LEFT, NONE, view.viewport().rect().bottomRight() - QPoint(3, 3))
    assert not view.chosen_nodes and window.flow.inspector.hint.isVisible()
    # スクリーンごとの上書きは、名前の付いた線で示す。Quit は線を引かない
    assert not any(edge.link.screen for edge in view.edge_items)
    window.edit([dict(op="SetScreenLayout", screen="Title", layout="Footer", overrides={"Back_Click": [dict(action="GoToScreen", screen="Shop")]})], "")
    edge, = [edge for edge in view.edge_items if edge.link.screen]
    assert (edge.link.scene, edge.link.target, edge.link.screen, edge.tag) == ("Footer", "Shop", "Title", "タイトル")


def test_zoom_and_scroll(window, hand):
    view = window.flow.view
    view.zoom_to(0.5)
    point = QPoint(200, 150)
    before = view.mapToScene(point)
    view.zoom_to(1, point)
    after = view.mapToScene(point)
    assert abs(before.x() - after.x()) < 3 and abs(before.y() - after.y()) < 3
    hand.drag(QPoint(200, 150), QPoint(260, 190), Qt.MouseButton.MiddleButton)
    moved = view.mapToScene(QPoint(260, 190))
    assert abs(moved.x() - after.x()) < 3 and abs(moved.y() - after.y()) < 3
    view.zoom_to(100)
    assert view.zoom == 2


def test_right_button_grabs_or_opens_menu(window, hand, monkeypatch):
    """右ボタンは、動かせば図の移動、動かさずに離せばメニューとする。"""
    view, right, none = window.flow.view, Qt.MouseButton.RightButton, Qt.MouseButton.NoButton
    menus = []
    view.menu_wanted.disconnect()
    view.menu_wanted.connect(lambda item, spot: menus.append(getattr(item, "id", None)))
    view.show_all()
    start, end = hand.head("Shop"), hand.head("Shop") + QPoint(60, 40)
    under = view.mapToScene(start)
    hand.mouse(QEvent.Type.MouseButtonPress, start, right, right)
    assert not menus and not view.chosen_nodes
    hand.mouse(QEvent.Type.MouseMove, end, none, right)
    assert view.viewport().cursor().shape() == Qt.CursorShape.ClosedHandCursor
    # 途中で左ボタンを押しても、続ける
    hand.mouse(QEvent.Type.MouseButtonPress, end, LEFT, LEFT | right)
    hand.mouse(QEvent.Type.MouseButtonRelease, end, LEFT, right)
    assert view.drag
    hand.mouse(QEvent.Type.MouseButtonRelease, end, right, none)
    moved = view.mapToScene(end)
    assert not menus and not view.drag and view.viewport().cursor().shape() == Qt.CursorShape.ArrowCursor
    assert abs(moved.x() - under.x()) < 3 and abs(moved.y() - under.y()) < 3 and not window.session.dirty and not view.chosen_nodes
    spot = hand.head("Shop")
    hand.mouse(QEvent.Type.MouseButtonPress, spot, right, right)
    assert not menus
    hand.mouse(QEvent.Type.MouseButtonRelease, spot, right, none)
    assert menus == ["Shop"] and view.chosen_nodes == {"Shop"}


def test_snap_to_grid(window, hand):
    view, page = window.flow.view, window.flow
    window.edit([dict(op="SetNodePosition", id="Shop", position=[407, -33]), dict(op="SetNodePosition", id="Title", position=[3, 5]),
                 dict(op="SetNotes", notes=[dict(text="注", position=[-400, 7], size=[101, 47])])], "")
    view.show_all()

    def pull(start, shift, keys=NONE):
        hand.mouse(QEvent.Type.MouseButtonPress, start)
        hand.mouse(QEvent.Type.MouseMove, start + shift, Qt.MouseButton.NoButton, LEFT, keys)
        hand.mouse(QEvent.Type.MouseButtonRelease, start + shift, LEFT, Qt.MouseButton.NoButton, keys)

    def place(id):
        return [int(value) for value in window.project.model.view.data["nodes"][id]["position"]]
    pull(hand.head("Shop"), QPoint(31, 23))
    assert place("Shop") != [407, -33] and all(value % 20 == 0 for value in place("Shop"))
    # まとめて動かすときは、つかんだものを揃え、互いの間を変えない
    window.edit([dict(op="SetNodePosition", id="Shop", position=[407, -33])], "")
    view.choose(["Shop", "Title"])
    pull(hand.head("Title"), QPoint(31, 23))
    title, shop = place("Title"), place("Shop")
    assert all(value % 20 == 0 for value in title) and [shop[0] - title[0], shop[1] - title[1]] == [404, -38]
    # 揃えた結果が同じ位置なら、変更としない
    many = len(window.session.undo_stack)
    view.zoom_to(1)
    pull(hand.head("Title"), QPoint(6, 0))
    assert len(window.session.undo_stack) == many and place("Title") == title
    pull(hand.head("Title"), QPoint(6, 0), Qt.KeyboardModifier.AltModifier)
    assert place("Title") == [title[0] + 6, title[1]]
    # 注釈は、位置も大きさも揃える
    view.centerOn(view.note_items[0])
    pull(view.mapFromScene(view.note_items[0].pos() + QPointF(20, 20)), QPoint(33, 9))
    pull(view.mapFromScene(view.note_items[0].pos() + QPointF(98, 44)), QPoint(33, 9))
    note = window.project.model.view.data["notes"][0]
    assert all(int(value) % 20 == 0 for value in (*note["position"], *note["size"])) and [int(value) for value in note["size"]] == [140, 60]
    window.edit([dict(op="ArrangeNodes")], "")
    hand.scene("Screen", "Next")
    assert all(value % 20 == 0 for value in place("Next"))
    page.snap.click()
    assert not settings.flow_snap()
    pull(hand.head("Next"), QPoint(7, 0))
    assert place("Next")[0] % 20 == 7


def test_grid_is_drawn(window):
    view = window.flow.view
    view.choose()
    for zoom, step in ((1, 20), (0.2, 100)):
        view.zoom_to(zoom)
        view.centerOn(-3000, -3000)
        image = view.viewport().grab().toImage()
        point = view.mapFromScene(QPointF(-3000, -3000 + step / 2))
        row = [image.pixelColor(point.x() + x, point.y()).name() for x in range(-3, 4)]
        assert len(set(row)) == 2 and row.count(row[0]) == 6, row


def test_folding(window):
    page = window.flow
    # 操作の説明は、最初は畳んである。選んでいるときも開ける
    assert page.guide.isVisible() and not page.guide.text.isVisible()
    page.guide.title.click()
    page.view.choose(["Shop"])
    assert page.guide.text.isVisible() and settings.flow_help()
    page.guide.title.click()
    assert not page.guide.text.isVisible() and not settings.flow_help()
    window.check_problems()
    list_, room, high = page.problems, page.middle_split.sizes()[1], page.view.height()
    list_.title.click()
    assert not list_.list.isVisible() and "エラー" in list_.title.text() and not settings.flow_problems()
    QApplication.processEvents()
    assert list_.height() < 50 and page.view.height() > high + 50
    window.edit([dict(op="SetProject", values=dict(startScreen=None))], "")
    window.check_problems()
    assert "エラー 1 件" in list_.title.text() and not list_.reason_button.isVisible()
    list_.title.click()
    QApplication.processEvents()
    assert list_.list.isVisible() and abs(list_.height() - room) < 3 and settings.flow_problems()


def test_search(window):
    QTest.keyClick(window, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
    window.flow.search.setText("タイ")
    assert window.scenes.shown() == ["Title"]
    QTest.keyClick(window.flow.search, Qt.Key.Key_Return)
    assert window.flow.view.chosen_nodes == {"Title"}
    window.flow.search.clear()


def test_pictures_are_drawn_and_kept(window, qtbot):
    page = window.flow
    qtbot.waitUntil(lambda: not page.painter.isActive(), timeout=10000)
    assert set(page.pictures) == set(window.project.model.scenes)
    window.edit([dict(op="SetNodePosition", id="Shop", position=[900, 900])], "")
    assert not page.wanted
    window.edit([dict(op="SetElement", scene="Shop", id="Item", values=dict(rect=dict(position=[50, 0])))], "")
    assert page.wanted == {"Shop"}


# ---- 移動と注釈

def test_move_is_one_step(window, hand):
    view = window.flow.view
    view.show_all()
    before = {id: item.pos() for id, item in view.node_items.items()}
    hand.drag(hand.head("Shop"), hand.head("Shop") + QPoint(40, -120))
    assert view.node_items["Shop"].pos() != before["Shop"] and all(view.node_items[id].pos() == before[id] for id in before if id != "Shop")
    assert len(window.session.undo_stack) == 1 and set(window.project.model.view.data["nodes"]) == set(before)
    window.undo()
    assert view.node_items["Shop"].pos() == before["Shop"] and not window.session.dirty


def test_escape_cancels_move(window, hand):
    view = window.flow.view
    view.show_all()
    start, before = hand.head("Shop"), view.node_items["Shop"].pos()
    hand.mouse(QEvent.Type.MouseButtonPress, start)
    hand.mouse(QEvent.Type.MouseMove, start + QPoint(80, 80))
    assert view.node_items["Shop"].pos() != before
    QTest.keyClick(view, Qt.Key.Key_Escape)
    assert view.node_items["Shop"].pos() == before
    hand.mouse(QEvent.Type.MouseButtonRelease, start + QPoint(80, 80))
    assert not window.session.dirty


def test_band_selects_and_deletes_together(window, hand):
    for id in ("Spare1", "Spare2"):
        hand.scene("Dialog", id)
    view = window.flow.view
    view.choose(["Spare1", "Spare2"])
    # 確認でやめれば、残る
    QTest.keyClick(view, Qt.Key.Key_Delete)
    assert {"Spare1", "Spare2"} <= set(window.project.model.scenes) and "2 個" in window.asked[-1][1] and "Spare2" in window.asked[-1][3]
    window.replies.append(0)
    QTest.keyClick(view, Qt.Key.Key_Delete)
    assert not {"Spare1", "Spare2"} & set(window.project.model.scenes) and len(window.asked) == 2
    view.show_all()
    corner = view.viewport().rect()
    hand.drag(QPoint(3, 3), corner.bottomRight() - QPoint(3, 3))
    assert view.chosen_nodes == set(view.node_items)


def test_notes(window, hand):
    view = window.flow.view
    hand.answers.append(lambda dialog: dialog.text.setPlainText("ここから 1 章"))
    window.flow.new_note((-600, 500))
    assert window.project.model.view.data["notes"] == [dict(text="ここから 1 章", position=[-600, 500], size=[240, 80])] and view.chosen_note == 0
    view.show_all()
    item = view.note_items[0]
    corner = view.mapFromScene(item.pos() + item.rect().bottomRight() - QPointF(5, 5))
    hand.drag(corner, corner + QPoint(40, 30))
    size = window.project.model.view.data["notes"][0]["size"]
    assert size[0] > 240 and size[1] > 80
    QTest.keyClick(view, Qt.Key.Key_Delete)
    assert not window.project.model.view.data["notes"]


# ---- 遷移

def test_replace_branch_or_give_up(window, hand):
    key = "Goods", "Close", "Close_Click"
    hand.picks.append(2)
    hand.wire("Goods", "Close_Click", (), "Shop")
    assert not window.session.dirty
    hand.picks.append(1)
    hand.wire("Goods", "Close_Click", (), "Shop")
    assert [case["name"] for case in actions(window, *key)[0]["cases"]] == ["行き先 1", "行き先 2"]
    hand.picks.append(0)
    hand.wire("Goods", "Close_Click", (), "Title")
    assert actions(window, *key) == [dict(action="GoToScreen", screen="Title")]


def test_wire_to_nothing_makes_scene(window, hand):
    def answer(dialog):
        assert not dialog.kinds.isEnabled()
        dialog.line.setText("Extra")
    hand.answers.append(answer)
    hand.picks += [1, 0]
    window.flow.view.show_all()
    start = hand.dot("Goods", hand.row("Goods", "Close_Click"))
    hand.drag(start, QPoint(5, 5))
    assert actions(window, "Goods", "Close", "Close_Click") == [dict(action="OpenLayout", layout="Extra")]
    # レイアウトを使うスクリーンの一覧にも加わり、1 回で元に戻せる
    assert flowing.used_layout(window.project, "Shop", "Extra") and len(window.session.undo_stack) == 1
    window.undo()
    assert not window.session.dirty and "Extra" not in window.flow.view.node_items


def test_delete_link(window, hand):
    view = window.flow.view
    edge = next(edge for edge in view.edge_items if (edge.link.scene, edge.link.target) == ("Shop", "Confirm"))
    view.show_all()
    # 線の途中は、ほかの線やノードと重なることがあるので、押せる点を探す
    spots = [view.mapFromScene(edge.path().pointAtPercent(step / 40)) for step in range(41)]
    QTest.mouseClick(view.viewport(), LEFT, NONE, next(spot for spot in spots if view.thing_at(spot)[0] is edge))
    assert view.chosen_link == edge.link and window.flow.inspector.start_panel.editor.path == (0,)
    QTest.keyClick(view, Qt.Key.Key_Delete)
    assert actions(window, "Shop", "Item", "Item_Buy", "Buy") == [] and "Shop" in view.node_items
    tab = next(edge for edge in view.edge_items if edge.link.spot is None)
    view.choose(link=tab.link, port=(tab.link.scene, tab.link.port))
    view.delete_wanted.emit()
    assert not any(item.get("layout") for item in data(window, "Shop")["elements"] if item["type"] == "TabButton")


def test_editor_keeps_last_action_last(window, hand):
    panel = hand.press("Title", "Wait")
    editor = panel.editor
    hand.choose(editor.menu, "SE を鳴らす")
    assert [item["action"] for item in actions(window, "Title", None, "Wait", "Timer")] == ["PlaySe", "GoToScreen"]
    editor.fill_menu()
    entries = {item.text(): item for item in editor.menu.actions()}
    assert not entries["前のスクリーンに戻る"].isEnabled() and "先に消して" in entries["前のスクリーンに戻る"].toolTip() and entries["分岐"].isEnabled()
    assert not editor.down_button.isEnabled()
    hand.choose(editor.menu, "ランタイムの処理を呼ぶ")
    QTest.mouseClick(editor.up_button, LEFT)
    assert [item["action"] for item in editor.items] == ["RuntimeCall", "PlaySe", "GoToScreen"] and editor.path == (0,)
    QTest.mouseClick(editor.delete_button, LEFT)
    assert [item["action"] for item in editor.items] == ["PlaySe", "GoToScreen"]
    assert not window.asked


def test_fade_and_text(window, hand):
    panel = hand.press("Title", "Wait")
    editor = panel.editor
    editor.tree.setCurrentItem(editor.rows[(0,)])
    hand.fill(editor.form, use__color=True)
    hand.fill(editor.form, fade__color="#FFFFFFFF")
    hand.fill(editor.form, use__out=True)
    hand.fill(editor.form, fade__out=0.4)
    fade = actions(window, "Title", None, "Wait", "Timer")[0]["fade"]
    assert fade["color"] == "#FFFFFFFF" and float(fade["out"]) == 0.4 and set(fade) == {"color", "out"}
    hand.fill(editor.form, use__color=False)
    hand.fill(editor.form, use__out=False)
    assert "fade" not in actions(window, "Title", None, "Wait", "Timer")[0]


def test_wrong_ids_are_refused(window, hand):
    panel = hand.press("Title", "Wait")
    for text in ("だめ", "Start_Click", ""):
        hand.fill(panel.form, id=text)
        assert panel.form.fields["id"].text() == "Wait" and not window.session.dirty
    assert len(window.asked) == 3
    hand.fill(panel.form, id="Demo")
    assert panel.form.fields["id"].text() == "Demo" and window.flow.view.chosen_port[1][4] == "Demo" and panel.isVisible()


def test_results_table(window, hand):
    window.select("Confirm")
    panel = window.flow.inspector.scene_panel
    panel.results.item(0, 0).setText("Sure")
    assert actions(window, "Confirm", "Yes", "Yes_Click") == [dict(action="CloseDialog", result="Sure")]
    panel.results.item(1, 0).setText("Sure")
    assert panel.results.item(1, 0).text() == "No" and "存在" in window.asked[-1][1]
    panel.results.setCurrentCell(0, 0)
    panel.remove_result()
    assert "使われている" in window.asked[-1][1] and len(data(window, "Confirm")["results"]) == 2


def test_scene_operations(window, hand):
    page = window.flow
    hand.answers.append(lambda dialog: dialog.line.setText("Market"))
    page.rename_scene("Shop")
    assert "Market" in page.view.node_items and page.view.chosen_nodes == {"Market"}
    assert actions(window, "Title", None, "Wait", "Timer")[0]["screen"] == "Market"
    hand.answers.append(lambda dialog: None)
    page.duplicate_scene("Market")
    assert "Market_2" in window.project.model.scenes, window.asked
    assert not hand.overlap()
    window.replies.append(0)
    page.delete_scene("Market")
    assert "Market" in window.project.model.scenes and "参照" in window.asked[-1][1]


def test_lock(window, hand):
    window.select("Shop")
    window.flow.inspector.scene_panel.form.fields["locked"].click()
    assert data(window, "Shop")["locked"]
    rename(window, "Shop", "変えられない")
    assert "ロック" in window.asked[-1][1] and window.flow.inspector.scene_panel.form.fields["name"].text() == ""
    window.flow.inspector.scene_panel.form.fields["locked"].click()
    assert not data(window, "Shop")["locked"]


# ---- 検証

def test_problems_are_shown_and_located(window, hand):
    hand.part("Title", "Button", "Lonely")
    window.check_problems()
    problems = window.flow.problems
    texts = [problems.list.item(row).text() for row in range(problems.list.count())]
    row = next(row for row, text in enumerate(texts) if "Lonely" in text)
    assert window.flow.view.node_items["Title"].marks[1] >= 1
    window.select("Shop")
    problems.pick(problems.list.item(row))
    assert window.flow.view.chosen_port == ("Title", port_key(window.flow.view.port(*window.flow.view.chosen_port))) and window.flow.view.chosen_port[1][0] == "Lonely"
    problems.warnings_box.setChecked(False)
    assert not problems.list.count()


# ---- 保存と確認

def test_undo_redo_save_and_title(window):
    root = window.project.root
    before = tree(root)
    rename(window, "Title", "はじめ")
    assert window.windowTitle().startswith("●") and window.save_action.isEnabled() and "表示名" in window.undo_action.text() and tree(root) == before
    QTest.keyClick(window, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert not window.windowTitle().startswith("●") and window.flow.inspector.scene_panel.form.fields["name"].text() == "タイトル"
    QTest.keyClick(window, Qt.Key.Key_Y, Qt.KeyboardModifier.ControlModifier)
    QTest.keyClick(window, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)
    assert not window.windowTitle().startswith("●") and saving.load(root).model.scenes["Title"].data["name"] == "はじめ"
    window.check_outside()
    assert not window.news.isVisible()


def test_typing_is_kept_on_save(window):
    """欄から離れずに保存しても、入力した内容を残す。"""
    window.select("Title")
    field = window.flow.inspector.scene_panel.form.fields["name"]
    window.activateWindow()
    field.setFocus()
    field.setText("入力の途中")
    assert window.focusWidget() is field
    assert window.save() and saving.load(window.project.root).model.scenes["Title"].data["name"] == "入力の途中"


def test_leaving_asks(window, tmp_path):
    root = window.project.root
    rename(window, "Title", "x")
    window.replies[:] = [2]
    window.close()
    assert window.isVisible() and window.session.dirty and "未保存" in window.asked[-1][0]
    window.replies[:] = [2]
    assert not window.open_project(build(tmp_path / "Other")) and window.project.root == root
    window.replies[:] = [0]
    assert window.open_project(tmp_path / "Other") and saving.load(root).model.scenes["Title"].data["name"] == "x"
    rename(window, "Title", "y")
    window.replies[:] = [1]
    window.close()
    assert not window.isVisible() and saving.load(tmp_path / "Other").model.scenes["Title"].data["name"] == "タイトル"
    assert cli(tmp_path / "Other", named("Title", "z"))["success"]


def outside(root, text):
    path = root / "Scenes/Screens/Title.json"
    path.write_bytes(path.read_bytes().replace("タイトル".encode(), text.encode()))


def test_conflict_on_save(window):
    root = window.project.root
    rename(window, "Title", "画面")
    outside(root, "外の名前")
    window.replies[:] = [2]
    assert not window.save() and window.session.dirty
    window.replies[:] = [0]
    assert not window.save() and not window.session.dirty and data(window, "Title")["name"] == "外の名前"
    # 読み直しても、画面の変更は復旧できる
    assert len(autosaves.listing(root)) == 1
    rename(window, "Title", "画面 2")
    path = root / "Scenes/Screens/Title.json"
    path.write_bytes(path.read_bytes().replace("外の名前".encode(), "外 2".encode()))
    window.replies[:] = [1]
    assert window.save() and saving.load(root).model.scenes["Title"].data["name"] == "画面 2" and not window.session.dirty


@pytest.mark.parametrize("choice", [0, 1, 2])
def test_recovery_is_offered(window, tmp_path, choice):
    root = window.project.root
    rename(window, "Title", "失われた名前")
    window.autosave()
    # 画面が落ちた場合と同じく、退避したデータを残したまま、別のプロジェクトを開く
    window.session.kept = None
    window.replies[:] = [1]
    window.open_project(build(tmp_path / "Other"))
    before = tree(root)
    window.replies[:] = [choice]
    window.open_project(root)
    assert "復旧" in window.asked[-1][0] and tree(root) == before
    assert data(window, "Title")["name"] == ("失われた名前" if choice == 0 else "タイトル") and window.session.dirty == (choice == 0)
    assert len(autosaves.listing(root)) == (0 if choice == 1 else 1)
    if choice == 0:
        assert window.save() and not autosaves.listing(root)


def test_preview_uses_unsaved_content(window):
    rename(window, "Title", "x")
    window.preview_start()
    assert window.preview.isVisible() and not window.preview.notice.isVisible()
    window.edit([dict(op="SetNodePosition", id="Shop", position=[5000, 0])], "")
    assert not window.preview.notice.isVisible()
    window.edit([dict(op="DeleteTrigger", scene="Title", trigger="Wait")], "")
    assert window.preview.notice.isVisible()
    window.locate("Title", "Start_Click")
    assert window.flow.view.chosen_port[1][0] == "Start" and window.flow.inspector.start_panel.isVisible()


# ---- AI の作業

@pytest.mark.parametrize("choice", [0, 1, 2])
def test_work_waits_for_unsaved_changes(window, qtbot, choice):
    root = window.project.root
    rename(window, "Title", "画面")
    window.replies[:] = [choice]
    process = begin(root, "work", "begin", "配置を直しています")
    qtbot.waitUntil(lambda: process.poll() is not None, timeout=20000)
    result = json.loads(process.communicate()[0])
    assert "配置を直しています" in window.asked[-1][3]
    assert result["success"] == (choice != 2) and window.work_lock.suspended == (choice != 2) and window.session.dirty == (choice == 2)
    assert saving.load(root).model.scenes["Title"].data["name"] == ("画面" if choice == 0 else "タイトル")
    if choice != 2:
        assert not window.edit([named("Shop", "x")], "") and cli(root, named("Shop", "AI"))["success"]
        assert execute(["work", "end", "--project", str(root)])["success"]
        qtbot.waitUntil(lambda: not window.work_lock.suspended, timeout=5000)
        assert data(window, "Shop")["name"] == "AI"


@pytest.mark.parametrize("choice", [0, 2])
def test_single_write_waits_for_unsaved_changes(window, qtbot, choice):
    root = window.project.root
    rename(window, "Title", "画面")
    window.replies[:] = [choice]
    process = begin(root, "apply", "--input", str(operations(root, [named("Shop", "AI")])))
    qtbot.waitUntil(lambda: process.poll() is not None, timeout=20000)
    result = json.loads(process.communicate()[0])
    assert result["success"] == (choice == 0), result
    names = {id: scene.data["name"] for id, scene in saving.load(root).model.scenes.items()}
    assert (names["Title"], names["Shop"]) == (("画面", "AI") if choice == 0 else ("タイトル", ""))
    if choice == 0:
        qtbot.waitUntil(lambda: data(window, "Shop")["name"] == "AI", timeout=5000)


def test_header_tips(window, hand):
    view = window.flow.view
    window.edit([dict(op="SetScene", id="Shop", values=dict(name="お店", memo="一行目\n二行目"))], "x")
    window.check_problems()
    view.show_all()
    item = view.node_items["Shop"]

    def tip(x, y, item=item):
        hand.mouse(QEvent.Type.MouseMove, view.mapFromScene(item.pos() + QPointF(x, y)), Qt.MouseButton.NoButton, Qt.MouseButton.NoButton)
        return view.viewport().toolTip()
    view.set_marks({}, {})
    assert tip(225, 14) == tip(80, 14) == "スクリーン\nID: Shop\n一行目\n二行目"
    view.set_marks({"Shop": (0, 2)}, {"Shop": ["甲", "乙"]})
    assert tip(80, 14) == "スクリーン\nID: Shop\n一行目\n二行目"
    assert tip(220, 14).startswith("検証で見つかった警告の数です\n（警告 2 件）\n・甲\n・乙")
    view.set_marks({"Shop": (1, 7)}, {"Shop": list("一二三四五六七八")})
    found = tip(220, 14)
    assert found.startswith("検証で見つかったエラーの数です\n（エラー 1 件、警告 7 件）") and "ほか 2 件" in found
    window.edit([dict(op="Lock", scene="Shop")], "x")
    view.set_marks({"Shop": (1, 0)}, {"Shop": ["甲"]})
    assert tip(194, 14).startswith("ロックしています") and tip(220, 14).startswith("検証で")
    # 折り畳んだコンテナの数値にも出す
    window.edit([dict(op="SetContainers", containers=[dict(scenes=["Shop"], closed=True)])], "x")
    view.set_marks({"Shop": (1, 0)}, {"Shop": ["甲"]})
    assert tip(220, 50, view.container_items[0]).startswith("検証で見つかったエラーの数です")
