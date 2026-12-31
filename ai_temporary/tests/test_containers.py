"""シーンをまとめるコンテナと、右側の折り畳み。"""

import json
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("pytestqt")

from PIL import Image
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu

from gui_sample import LEFT, NONE
from sample import build
from scene_flow_master.adapters import settings
from scene_flow_master.application import saving
from scene_flow_master.cli import execute
from scene_flow_master.core import graph
from test_deploy import apply
from test_flow_page import hand, window  # noqa: F401

NOWHERE = Qt.MouseButton.NoButton


def boxes(window):
    return [(item["name"], item["scenes"]) for item in window.project.model.view.data["containers"]]


def put(window, *items, **places):
    window.edit([dict(op="SetNodePosition", id=id, position=place) for id, place in places.items()]
                + [dict(op="SetContainers", containers=list(items))], "")


def pull(hand, start, end):
    hand.mouse(QEvent.Type.MouseButtonPress, start)
    hand.mouse(QEvent.Type.MouseMove, end, NOWHERE)
    hand.mouse(QEvent.Type.MouseButtonRelease, end, LEFT, NOWHERE)


def spot(window, item, x=60, y=20):
    return window.flow.view.mapFromScene(item.pos() + QPointF(x, y))


@pytest.fixture
def grouped(window, hand):
    """Title と Shop を入れたコンテナと、外にある Confirm、Footer、Goods。"""
    others = {id: [2000, -600 * index] for index, id in enumerate(id for id in window.project.model.scenes if id not in ("Title", "Shop", "Confirm"))}
    put(window, dict(name="序盤", memo="始まり", scenes=["Title", "Shop"]), Title=[0, 0], Shop=[340, 0], Confirm=[1000, 0], **others)
    window.flow.view.show_all()
    return window


# ---- 画面

def test_group_by_key_and_edit(window, hand):
    page, view = window.flow, window.flow.view
    view.choose()
    assert not page.group_button.isEnabled()
    view.choose(["Title", "Shop"])
    assert page.group_button.isEnabled()

    def answer(dialog):
        dialog.name.setText("序盤")
        dialog.memo.setPlainText("始まり")
    hand.answers.append(answer)
    QTest.keyClick(view, Qt.Key.Key_G, Qt.KeyboardModifier.ControlModifier)
    assert boxes(window) == [("序盤", ["Shop", "Title"])] or boxes(window) == [("序盤", ["Title", "Shop"])]
    panel = page.inspector.container_panel
    assert view.chosen_container == 0 and panel.isVisible() and panel.list.count() == 2 and panel.form.fields["memo"].toPlainText() == "始まり"
    hand.fill(panel.form, name="第 1 章", memo="")
    assert boxes(window)[0][0] == "第 1 章"
    panel.list.setCurrentRow(0)
    id = panel.list.currentItem().data(Qt.ItemDataRole.UserRole)
    panel.out_button.click()
    assert id not in boxes(window)[0][1] and len(boxes(window)[0][1]) == 1
    # Delete は、枠だけを消す
    many = len(window.project.model.scenes)
    view.choose(container=0)
    QTest.keyClick(view, Qt.Key.Key_Delete)
    assert not boxes(window) and len(window.project.model.scenes) == many and view.chosen_container is None
    window.undo()
    assert len(boxes(window)) == 1


def test_move_with_container(grouped, hand):
    window, view = grouped, grouped.flow.view
    before = graph.places(window.project.model)
    many = len(window.session.undo_stack)
    pull(hand, spot(window, view.container_items[0]), spot(window, view.container_items[0]) + QPoint(50, 90))
    after = graph.places(window.project.model)
    moved = {id: (after[id][0] - before[id][0], after[id][1] - before[id][1]) for id in before}
    assert moved["Title"] == moved["Shop"] != (0, 0) and all(value % 20 == 0 for value in moved["Title"])
    assert all(shift == (0, 0) for id, shift in moved.items() if id not in ("Title", "Shop")) and len(window.session.undo_stack) == many + 1
    # Esc で戻す
    start, place = spot(window, view.container_items[0]), view.container_items[0].pos()
    hand.mouse(QEvent.Type.MouseButtonPress, start)
    hand.mouse(QEvent.Type.MouseMove, start + QPoint(80, 80), NOWHERE)
    assert view.container_items[0].pos() != place
    QTest.keyClick(view, Qt.Key.Key_Escape)
    assert view.container_items[0].pos() == place and graph.places(window.project.model) == after


def test_fold(grouped, hand):
    window, view = grouped, grouped.flow.view
    box = view.container_items[0]
    wide = box.size
    QTest.mouseClick(view.viewport(), LEFT, NONE, spot(window, box, 12, 20))
    box = view.container_items[0]
    assert box.closed and box.size[0] < wide[0] and window.project.model.view.data["containers"][0]["closed"] is True
    assert not view.node_items["Title"].isVisible() and view.node_items["Confirm"].isVisible()
    # 中どうしの線は隠し、外との線は箱につなぐ
    for edge in view.edge_items:
        ends = {edge.link.scene, edge.link.target}
        assert edge.isVisible() != (ends <= {"Title", "Shop"})
        if edge.isVisible() and edge.link.scene == "Shop":
            assert edge.start == box.pos() + box.exit()
    assert any(edge.isVisible() and edge.link.scene == "Shop" for edge in view.edge_items)
    # 中のシーンは、一覧から選べる。隠れたノードは、押しても選ばれない
    assert window.flow.select("Title") and window.flow.inspector.scene_panel.isVisible() and not view.node_items["Title"].isVisible()
    view.choose()
    view.show_all()
    pull(hand, QPoint(2, 2), view.viewport().rect().bottomRight() - QPoint(2, 2))
    assert view.chosen_nodes == set(view.node_items) - {"Title", "Shop"}
    # 畳んだまま動かし、開いても、間は変わらない
    pull(hand, spot(window, box, 100, 50), spot(window, box, 100, 50) + QPoint(0, 60))
    places = graph.places(window.project.model)
    assert places["Shop"][0] - places["Title"][0] == 340 and places["Title"][1] < 0
    QTest.mouseDClick(view.viewport(), LEFT, NONE, spot(window, view.container_items[0], 100, 20))
    assert not view.container_items[0].closed and view.node_items["Title"].isVisible() and view.container_items[0].size == wide


def test_drag_in_and_out(grouped, hand):
    window, view = grouped, grouped.flow.view
    pull(hand, hand.head("Confirm"), spot(window, view.container_items[0], 300, 150))
    assert boxes(window) == [("序盤", ["Title", "Shop", "Confirm"])]
    view.show_all()
    pull(hand, hand.head("Confirm"), spot(window, view.container_items[0], 300, -200))
    assert boxes(window) == [("序盤", ["Title", "Shop"])]
    # 枠の中で動かしても、入ったままになる
    view.show_all()
    pull(hand, hand.head("Shop"), hand.head("Shop") + QPoint(0, 40))
    assert boxes(window) == [("序盤", ["Title", "Shop"])]
    # 畳んだ箱の上へも入れられる
    window.flow.toggle_container(0)
    view.show_all()
    pull(hand, hand.head("Confirm"), spot(window, view.container_items[0], 100, 30))
    assert boxes(window) == [("序盤", ["Title", "Shop", "Confirm"])] and not view.node_items["Confirm"].isVisible()


def test_moving_everything_keeps_containers(grouped, hand):
    window, view = grouped, grouped.flow.view
    second = next(id for id in view.node_items if id not in ("Title", "Shop", "Confirm"))
    put(window, dict(name="A", scenes=["Title", "Shop"]), dict(name="B", scenes=[second]))
    view.choose(view.node_items)
    pull(hand, hand.head("Confirm"), hand.head("Confirm") + QPoint(30, 30))
    assert boxes(window) == [("A", ["Title", "Shop"]), ("B", [second])]


def test_new_scene_and_copy_join(grouped, hand):
    window, page = grouped, grouped.flow

    def answer(id):
        return lambda dialog: dialog.line.setText(id)
    hand.answers.append(answer("Inner"))
    page.new_scene("Screen", (300, 40))
    hand.answers.append(answer("Outer"))
    page.new_scene("Screen", (-900, 40))
    hand.answers.append(answer("Copy"))
    page.duplicate_scene("Title")
    assert boxes(window) == [("序盤", ["Title", "Shop", "Inner", "Copy"])]


def test_menus(grouped, hand, monkeypatch):
    window, page, view = grouped, grouped.flow, grouped.flow.view
    shown = []
    monkeypatch.setattr(QMenu, "popup", lambda menu, *_: shown.append(menu))

    def entry(text):
        return next(item for item in shown[-1].actions() if item.text() == text)
    QTest.mouseClick(view.viewport(), Qt.MouseButton.RightButton, NONE, hand.head("Confirm"))
    # シーンの一覧のメニューにあるものは、一覧の中だけの操作を除いて、図にもある
    row = window.scenes.visualItemRect(window.scenes.rows["Confirm"]).center()
    here = {item.text() for item in shown[-1].actions()}
    page.show_list_menu(row)
    assert {item.text() for item in shown.pop().actions()} - {"名前を変更", "グループに移す"} <= here
    entry("「序盤」に入れる").trigger()
    assert "Confirm" in boxes(window)[0][1]
    QTest.mouseClick(view.viewport(), Qt.MouseButton.RightButton, NONE, hand.head("Confirm"))
    entry("コンテナから出す").trigger()
    assert "Confirm" not in boxes(window)[0][1]
    QTest.mouseClick(view.viewport(), Qt.MouseButton.RightButton, NONE, spot(window, view.container_items[0]))
    hand.answers.append(lambda dialog: dialog.name.setText("改名"))
    entry("名前と説明を変える…").trigger()
    assert boxes(window)[0][0] == "改名" and window.project.model.view.data["containers"][0]["memo"] == "始まり"
    entry("折り畳む").trigger()
    assert view.container_items[0].closed
    entry("コンテナを解く").trigger()
    assert not boxes(window) and view.node_items["Title"].isVisible()


def outline(window, index=0):
    box = window.flow.view.container_items[index]
    return box.x(), box.y(), *box.size


def test_resize_by_edges(grouped, hand):
    window, view = grouped, grouped.flow.view
    x, y, wide, tall = outline(window)

    def grab(across, down, shift):
        point = spot(window, view.container_items[0], across, down)
        pull(hand, point, point + shift)
    grab(wide, tall / 2, QPoint(60, 0))
    _, _, wider, same = outline(window)
    assert wider > wide and wider % 20 == 0 and same == tall and view.chosen_container == 0
    grab(wider, tall, QPoint(30, 30))
    assert outline(window)[2] > wider and outline(window)[3] > tall
    grab(0, tall / 2, QPoint(-40, 0))
    grab(200, 0, QPoint(0, -40))
    left, top, *size = outline(window)
    assert left < x and top < y and graph.places(window.project.model)["Title"] == (0, 0)
    saved = window.project.model.view.data["containers"][0]
    assert saved["position"] == [left, -top] and saved["size"] == size
    # 枠を動かすと、大きさを保って、中のシーンも動く
    pull(hand, spot(window, view.container_items[0]), spot(window, view.container_items[0]) + QPoint(0, 60))
    moved = outline(window)
    assert list(moved[2:]) == size and moved[1] - top == -graph.places(window.project.model)["Title"][1] > 0
    # 中身より小さくはできない。小さくしても、シーンは出ない
    grab(moved[2], moved[3] / 2, QPoint(-2000, 0))
    assert outline(window)[0] + outline(window)[2] == x + wide and boxes(window)[0][1] == ["Title", "Shop"]
    # Esc で戻す
    before = outline(window)
    point = spot(window, view.container_items[0], before[2], before[3] / 2)
    hand.mouse(QEvent.Type.MouseButtonPress, point)
    hand.mouse(QEvent.Type.MouseMove, point + QPoint(50, 0), NOWHERE)
    assert outline(window) != before
    QTest.keyClick(view, Qt.Key.Key_Escape)
    assert outline(window) == before
    # シーンを出しても、決めた大きさは変わらない
    view.show_all()
    pull(hand, hand.head("Shop"), spot(window, view.container_items[0], 300, -200))
    assert boxes(window)[0][1] == ["Title"] and outline(window) == before


def test_folds_survive_restart(window, qtbot, monkeypatch):
    from scene_flow_master.gui.window import Window
    page = window.flow
    page.side_button.click()
    page.problems.title.click()
    again = Window()
    qtbot.addWidget(again)
    monkeypatch.setattr(again, "ask", lambda *args: 1)
    again.show()
    for size in ((1300, 800), (1500, 950)):
        again.resize(*size)
        QApplication.processEvents()
        page = again.flow
        # 中身だけでなく、場所も空けない
        assert not page.side.isVisible() and page.whole_split.sizes()[2] == 16 and page.side_button.text() == "◀"
        assert not page.problems.list.isVisible() and page.middle_split.sizes()[1] == page.problems.height() < 50
    page.side_button.click()
    page.problems.title.click()
    QApplication.processEvents()
    assert page.side.isVisible() and page.whole_split.sizes()[2] > 330 and page.problems.list.isVisible() and page.problems.height() > 100


def test_side_folds_to_the_right(window):
    page = window.flow
    width, side = page.view.width(), page.side_box.width()
    page.side_button.click()
    QApplication.processEvents()
    assert not page.inspector.isVisible() and page.side_box.width() == 16 and page.view.width() > width + 250 and not settings.flow_side()
    page.view.choose(["Shop"])
    assert not page.inspector.isVisible() and page.side_button.isVisible()
    page.side_button.click()
    QApplication.processEvents()
    assert page.inspector.isVisible() and page.inspector.scene_panel.isVisible() and abs(page.side_box.width() - side) < 3 and settings.flow_side()


def test_add_empty_by_menu(grouped, hand, monkeypatch):
    window, view = grouped, grouped.flow.view
    shown = []
    monkeypatch.setattr(QMenu, "popup", lambda menu, *_: shown.append(menu))

    def entries():
        return [item.text() for item in shown[-1].actions()]
    point = view.mapFromScene(QPointF(-600, 600))
    place = view.mapToScene(point)
    QTest.mouseClick(view.viewport(), Qt.MouseButton.RightButton, NONE, point)
    assert entries().index("コンテナを加える") == entries().index("ダイアログを加える…") + 1
    next(item for item in shown[-1].actions() if item.text() == "コンテナを加える").trigger()
    assert boxes(window)[1] == ("コンテナ", []) and view.chosen_container == 1
    x, y = window.project.model.view.data["containers"][1]["position"]
    assert abs(x - place.x()) <= 10 and abs(-y - place.y()) <= 10 and x % 20 == y % 20 == 0
    # 空のまま動かし、開閉する
    pull(hand, spot(window, view.container_items[1]), spot(window, view.container_items[1]) + QPoint(0, 40))
    moved = window.project.model.view.data["containers"][1]["position"]
    assert moved[0] == x and moved[1] < y
    window.flow.toggle_container(1)
    assert view.container_items[1].closed
    window.flow.toggle_container(1)
    # シーンを入れると、枠がシーンに合う
    pull(hand, hand.head("Confirm"), spot(window, view.container_items[1], 100, 120))
    assert boxes(window)[1] == ("コンテナ", ["Confirm"]) and view.container_items[1].size[0] >= 280
    # 開いたコンテナの中では、加えられない
    QTest.mouseClick(view.viewport(), Qt.MouseButton.RightButton, NONE, spot(window, view.container_items[0], 270, 100))
    assert not next(item for item in shown[-1].actions() if item.text() == "コンテナを加える").isEnabled()


def test_dragging_scenes_only_takes_them_out(grouped, hand):
    window, view = grouped, grouped.flow.view
    put(window, dict(name="1 つ", scenes=["Confirm"]))
    view.show_all()
    corner = view.container_items[0].pos()
    start = hand.head("Confirm")
    hand.mouse(QEvent.Type.MouseButtonPress, start)
    hand.mouse(QEvent.Type.MouseMove, start + QPoint(0, -60), NOWHERE)
    # シーンだけが動き、枠は残る
    assert view.container_items[0].pos() == corner
    hand.mouse(QEvent.Type.MouseButtonRelease, start + QPoint(0, -60), LEFT, NOWHERE)
    assert boxes(window) == [("1 つ", [])] and view.container_items[0].pos() == corner
    window.undo()
    assert boxes(window) == [("1 つ", ["Confirm"])]
    # すべてを選んで引き出しても、同じになる
    put(window, dict(name="2 つ", scenes=["Title", "Shop"]))
    view.choose(["Title", "Shop"])
    view.show_all()
    pull(hand, hand.head("Title"), hand.head("Title") + QPoint(0, -80))
    assert boxes(window) == [("2 つ", [])]


# ---- データとコマンド

@pytest.fixture
def root(tmp_path):
    return build(tmp_path / "Game")


def saved(root):
    return saving.load(root).model.view.data["containers"]


def test_operation(root):
    apply(root, dict(op="SetContainers", containers=[dict(name="序盤", scenes=["Title", "Shop"]), dict(scenes=["Confirm"], closed=True)]))
    assert saved(root) == [dict(name="序盤", memo="", closed=False, position=[0, 0], size=None, scenes=["Title", "Shop"]), dict(name="", memo="", closed=True, position=[0, 0], size=None, scenes=["Confirm"])]
    apply(root, dict(op="RenameScene", id="Shop", to="Store"))
    assert saved(root)[0]["scenes"] == ["Title", "Store"]
    apply(root, dict(op="CreateScene", kind="Screen", id="Extra"), dict(op="SetContainers", containers=[dict(scenes=["Extra"]), dict(scenes=["Title"])]))
    path = root.parent / "in.json"
    path.write_text(json.dumps(dict(type="Operations", formatVersion=1, operations=[dict(op="DeleteScene", id="Extra")])), "utf-8")
    assert execute(["apply", "--input", str(path), "--project", str(root), "--confirm"])["success"]
    # 空になったコンテナは、枠のあった場所に残る
    assert [item["scenes"] for item in saved(root)] == [[], ["Title"]] and saved(root)[0]["position"] != [0, 0]


@pytest.mark.parametrize("items, code", [
    ([dict(scenes=["Title", "Title"])], "INVALID_VALUE"), ([dict(name="A")], "INVALID_VALUE"),
    ([dict(scenes=["Title"]), dict(scenes=["Title"])], "INVALID_VALUE"), ([dict(scenes=["Nobody"])], "UNKNOWN_ID")])
def test_wrong_containers(root, items, code, tmp_path):
    path = tmp_path / "in.json"
    path.write_text(json.dumps(dict(type="Operations", formatVersion=1, operations=[dict(op="SetContainers", containers=items)])), "utf-8")
    found = execute(["apply", "--input", str(path), "--project", str(root)])
    assert found["exitCode"] == 3 and found["errors"][0]["code"] == code and not saved(root)


def overlapping(a, b):
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] > b[1] - b[3] and b[1] > a[1] - a[3]


def test_arrange_keeps_containers_apart(root):
    names = sorted(saving.load(root).model.scenes)
    apply(root, dict(op="SetContainers", containers=[dict(scenes=names[:2], size=[900, 700]), dict(scenes=[names[3], names[-1]]), dict(scenes=[])]), dict(op="ArrangeNodes"))
    model = saving.load(root).model
    shapes = graph.nodes(model)
    places = graph.places(model, shapes)
    inside = {id for item in saved(root) for id in item["scenes"]}
    areas = [graph.frame(item, members, shapes, places) for _, item, members in graph.containers(model, shapes)] + [(*places[id], *shapes[id].size) for id in names if id not in inside]
    assert not any(overlapping(a, b) for index, a in enumerate(areas) for b in areas[:index])
    assert all(value % 20 == 0 for place in places.values() for value in place)


def test_drawn_open_in_picture(root, tmp_path):
    apply(root, dict(op="ArrangeNodes"))
    out = [tmp_path / "1.png", tmp_path / "2.png"]
    for path, closed in zip(out, (False, True)):
        apply(root, dict(op="SetContainers", containers=[dict(name="枠", closed=closed, scenes=["Title"])]))
        assert execute(["render-flow", "--output", str(path), "--project", str(root)])["success"]
    assert out[0].read_bytes() == out[1].read_bytes()
    with Image.open(out[0]) as image:
        assert (0x8E, 0x63, 0xD9) in {color for _, color in image.convert("RGB").getcolors(1 << 24)}
