"""ステートをまとめるコンテナ。documents/05-GuiSpecification.md 第 12.2 節。操作は、フロー編集のコンテナ（test_containers.py）と揃える。"""

import json
import shutil

import pytest

pytest.importorskip("pytestqt")

from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtTest import QTest

from gui_sample import LEFT
from scene_flow_master.application import saving
from scene_flow_master.application.drawing_flow import draw_states
from scene_flow_master.cli import execute
from scene_flow_master.core import graph, state_graph
from test_containers import overlapping
from test_deploy import apply
from test_state_flow import hand, made  # noqa: F401
from test_tips import check

NOWHERE, CONTROL = Qt.MouseButton.NoButton, Qt.KeyboardModifier.ControlModifier
FAR = dict(TopMenu=[0, 0], LargeCategory=[340, 0], ItemList=[1000, 0], ConfirmBuy=[1400, 0], ConfirmEquip=[1400, -600])


def boxes(hand):
    return [(item["name"], item["states"]) for item in hand.sheet.flow.boxes]


def put(hand, *items, **places):
    hand.window.edit([dict(op="SetStatePosition", scene="Shop", id=id, position=place) for id, place in (FAR | places).items()]
                     + [dict(op="SetStateContainers", scene="Shop", containers=list(items))], "")
    hand.view.show_all()


def pull(hand, start, end):
    hand.mouse(QEvent.Type.MouseButtonPress, start)
    hand.mouse(QEvent.Type.MouseMove, end, NOWHERE)
    hand.mouse(QEvent.Type.MouseButtonRelease, end, LEFT, NOWHERE)


def spot(hand, item, x=60, y=20):
    return hand.view.mapFromScene(item.pos() + QPointF(x, y))


@pytest.fixture
def grouped(hand):  # noqa: F811
    hand.graph()
    put(hand, dict(name="入口", memo="最初の選択", states=["TopMenu", "LargeCategory"]))
    return hand


def test_group_by_key_and_edit(hand):  # noqa: F811
    flow, page = hand.graph(), hand.sheet
    view = hand.view
    view.choose()
    assert not flow.group_button.isEnabled()
    hand.tap_node("TopMenu")
    hand.tap_node("LargeCategory", CONTROL)
    assert flow.group_button.isEnabled()
    QTest.keyClick(view, Qt.Key.Key_G, CONTROL)
    assert boxes(hand) == [("コンテナ", ["TopMenu", "LargeCategory"])]
    panel = page.container_panel
    assert view.chosen_container == 0 and page.state is None and panel.isVisible() and not page.state_card.isVisible() and not page.shared_panel.isVisible()
    assert [panel.list.item(row).text() for row in range(2)] == ["TopMenu　トップメニュー", "LargeCategory　大カテゴリー"]
    panel.form.fields["name"].setText("入口")
    panel.form.fields["name"].editingFinished.emit()
    assert boxes(hand)[0][0] == "入口" and view.chosen_container == 0
    panel.list.setCurrentRow(0)
    panel.out_button.click()
    assert boxes(hand)[0][1] == ["LargeCategory"]
    panel.list.itemActivated.emit(panel.list.item(0))
    assert page.state == "LargeCategory" and page.state_card.isVisible() and view.chosen_container is None
    # Delete は、枠だけを消す
    view.choose(container=0)
    hand.key(Qt.Key.Key_Delete)
    assert not boxes(hand) and len(hand.names) == 5 and view.chosen_container is None and page.shared_panel.isVisible()
    hand.window.undo()
    assert boxes(hand) == [("入口", ["LargeCategory"])]


def test_fold(grouped):
    view = grouped.view
    box = view.container_items[0]
    wide = box.size
    QTest.mouseClick(view.viewport(), LEFT, pos=spot(grouped, box, 12, 14))
    box = view.container_items[0]
    assert box.closed and box.size[0] < wide[0] and not view.node_items["TopMenu"].isVisible() and "ステート 2 個" in box.text()
    shown = {(item.link.scene, item.link.target): item.isVisible() for item in view.edge_items}
    assert shown["TopMenu", "LargeCategory"] is False and shown["LargeCategory", "ItemList"] is True
    edge = next(item for item in view.edge_items if item.link.scene == "LargeCategory")
    assert edge.start == box.pos() + box.exit()
    assert not view.grab().isNull()
    QTest.mouseDClick(view.viewport(), LEFT, pos=spot(grouped, box))
    assert not view.container_items[0].closed and view.node_items["TopMenu"].isVisible()


def test_frame_moves_and_resizes(grouped):
    view = grouped.view
    before, box = grouped.spots(), view.container_items[0]
    start = spot(grouped, box)
    pull(grouped, start, start + QPointF(0, 60).toPoint())
    after = grouped.spots()
    moved = {id for id in before if before[id] != after[id]}
    assert moved == {"TopMenu", "LargeCategory"} and len({(after[id][0] - before[id][0], after[id][1] - before[id][1]) for id in moved}) == 1
    view.show_all()
    box = view.container_items[0]
    size = box.size
    start = view.mapFromScene(box.pos() + QPointF(size[0], size[1] / 2))
    pull(grouped, start, start + QPointF(40, 0).toPoint())
    assert view.container_items[0].size[0] > size[0] and grouped.sheet.flow.boxes[0]["size"] is not None and grouped.spots() == after
    grouped.pick(spot(grouped, view.container_items[0]), "大きさを中身に合わせる")
    assert grouped.sheet.flow.boxes[0]["size"] is None


def test_drag_in_and_out(grouped):
    view = grouped.view
    target = view.mapFromScene(view.node_items["LargeCategory"].pos() + QPointF(150, 150))
    pull(grouped, grouped.head("ItemList"), target)
    assert boxes(grouped)[0][1] == ["TopMenu", "LargeCategory", "ItemList"]
    grouped.window.undo()
    assert boxes(grouped)[0][1] == ["TopMenu", "LargeCategory"]
    pull(grouped, grouped.head("TopMenu"), grouped.view.mapFromScene(QPointF(900, 700)))
    assert boxes(grouped)[0][1] == ["LargeCategory"]


def test_new_states_enter_the_container(grouped):
    flow, view = grouped.sheet.flow, grouped.view
    put(grouped, dict(name="入口", states=["TopMenu", "LargeCategory"], position=[-40, 80], size=[1000, 1200]), ItemList=[1400, 300])
    grouped.name_state("Added", "追加")
    grouped.pick(view.mapFromScene(QPointF(200, 800)), "ステートを追加…")
    assert boxes(grouped)[0][1] == ["TopMenu", "LargeCategory", "Added"] and grouped.sheet.state == "Added"
    grouped.answers.append(lambda dialog: dialog.line.setText("Copied"))
    flow.duplicate("Added")
    assert boxes(grouped)[0][1][-1] == "Copied"
    # 一覧とボタンで加えたものは、どのコンテナにも入れない
    grouped.name_state("Outside")
    flow.create()
    assert "Outside" in grouped.names and "Outside" not in boxes(grouped)[0][1]


def test_menus(grouped):
    view = grouped.view
    grouped.pick(grouped.head("ItemList"), "「入口」に入れる")
    assert boxes(grouped)[0][1] == ["TopMenu", "LargeCategory", "ItemList"]
    grouped.pick(grouped.head("ItemList"), "コンテナから出す")
    grouped.pick(grouped.head("ItemList"), "コンテナにまとめる")
    assert boxes(grouped) == [("入口", ["TopMenu", "LargeCategory"]), ("コンテナ", ["ItemList"])]
    menu = grouped.menu(grouped.head("TopMenu"))
    assert all("シーン" not in entry.toolTip() for entry in menu.actions() if "コンテナ" in entry.text())
    grouped.pick(spot(grouped, view.container_items[1]), "コンテナを解く")
    grouped.pick(grouped.blank(), "コンテナを追加")
    assert boxes(grouped)[1] == ("コンテナ", []) and view.chosen_container == 1 and grouped.sheet.container_panel.isVisible()
    assert [entry.text() for entry in grouped.menu(spot(grouped, view.container_items[1])).actions()] == ["開く" if view.container_items[1].closed else "折り畳む", "名前と説明を変える…", "大きさを中身に合わせる", "コンテナを解く"]


def test_emptied_frame_stays(grouped):
    put(grouped, dict(name="確認", states=["ConfirmEquip"]))
    frame = grouped.view.container_items[0].pos()
    grouped.window.edit([dict(op="DeleteInteraction", scene="Shop", element="BuyPanelYes", interaction="BuyPanelYes_Click"), dict(op="DeleteState", scene="Shop", id="ConfirmEquip")], "")
    assert boxes(grouped) == [("確認", [])] and grouped.view.container_items[0].pos() == frame


# ---- データとコマンド

@pytest.fixture
def root(made, tmp_path):  # noqa: F811
    return shutil.copytree(made, tmp_path / "Shop")


def saved(root):
    return saving.load(root).model.view.data["stateContainers"]


def put_in(*items, scene="Shop"):
    return dict(op="SetStateContainers", scene=scene, containers=list(items))


def test_operation(root):
    apply(root, put_in(dict(name="入口", states=["TopMenu", "LargeCategory"])))
    assert saved(root) == dict(Shop=[dict(name="入口", memo="", closed=False, position=[0, 0], size=None, states=["TopMenu", "LargeCategory"])])
    apply(root, dict(op="RenameState", scene="Shop", id="TopMenu", to="First"), dict(op="DuplicateScene", id="Shop", to="Copy"), dict(op="RenameScene", id="Shop", to="Store"))
    assert {scene: found[0]["states"] for scene, found in saved(root).items()} == dict(Store=["First", "LargeCategory"], Copy=["First", "LargeCategory"])
    apply(root, put_in(scene="Copy"))
    assert saved(root).keys() == {"Store"}


@pytest.mark.parametrize("last", [dict(op="SetStateMachine", scene="Extra", values=None), dict(op="DeleteScene", id="Extra")])
def test_containers_leave_with_the_states(root, last, tmp_path):
    apply(root, dict(op="CreateScene", kind="Screen", id="Extra"), dict(op="CreateState", scene="Extra", id="First"), put_in(dict(states=["First"]), scene="Extra"))
    assert saved(root).keys() == {"Extra"}
    path = tmp_path / "in.json"
    path.write_text(json.dumps(dict(type="Operations", formatVersion=1, operations=[last])), "utf-8")
    assert execute(["apply", "--input", str(path), "--project", str(root), "--confirm"])["success"] and not saved(root)


@pytest.mark.parametrize("items, scene, code", [
    ([dict(states=["TopMenu", "TopMenu"])], "Shop", "INVALID_VALUE"), ([dict(name="A")], "Shop", "INVALID_VALUE"),
    ([dict(states=["TopMenu"]), dict(states=["TopMenu"])], "Shop", "INVALID_VALUE"), ([dict(states=["Nobody"])], "Shop", "UNKNOWN_ID"),
    ([dict(states=[])], "Nobody", "UNKNOWN_ID")])
def test_wrong_containers(root, items, scene, code, tmp_path):
    path = tmp_path / "in.json"
    path.write_text(json.dumps(dict(type="Operations", formatVersion=1, operations=[put_in(*items, scene=scene)])), "utf-8")
    found = execute(["apply", "--input", str(path), "--project", str(root)])
    assert found["exitCode"] == 3 and found["errors"][0]["code"] == code and not saved(root)


def test_arrange_and_picture(root):
    apply(root, put_in(dict(states=["TopMenu", "ConfirmBuy"], size=[900, 900]), dict(states=["ItemList", "ConfirmEquip"], closed=True), dict(states=[])), dict(op="ArrangeStates", scene="Shop"))
    project = saving.load(root)
    model, document = project.model, project.model.scenes["Shop"]
    shapes = state_graph.nodes(model, document)
    places, found = state_graph.places(model, document, shapes), list(state_graph.containers(model, document, shapes))
    areas = [graph.frame(item, members, shapes, places) for _, item, members in found] + [(*places["LargeCategory"], *shapes["LargeCategory"].size)]
    assert len(areas) == 4 and not any(overlapping(a, b) for index, a in enumerate(areas) for b in areas[:index])
    image = draw_states(project, "Shop")
    left, top = min(box[0] for box in areas) - 60, max(box[1] for box in areas) + 60
    if max(image.size) < 8192:
        for x, y, *_ in areas[:3]:
            assert image.getpixel((round(x - left) + 4, round(top - y) + 4)) == (0x8E, 0x63, 0xD9)


def test_tips(grouped):
    grouped.view.choose(container=0)
    check(grouped.window)
