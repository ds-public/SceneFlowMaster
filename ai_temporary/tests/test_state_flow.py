"""ステートグラフ。documents/05-GuiSpecification.md 第 12.2 節。図のマウスの操作だけで、ステートと遷移を編集する。"""

import shutil

import pytest

pytest.importorskip("pytestqt")

from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu

from gui_sample import LEFT, NONE
from scene_flow_master.adapters import settings
from scene_flow_master.application import queries
from scene_flow_master.core import state_graph, states
from test_scene_page import opened
from test_state_page import Player, made  # noqa: F401
from test_tips import check

RIGHT, NO = Qt.MouseButton.RightButton, Qt.MouseButton.NoButton


class Drawer(Player):
    def graph(self, id=None, scene="Shop"):
        self.open(scene)
        super().graph(id)
        self.view = self.sheet.flow.view
        self.view.show_all()
        QApplication.processEvents()
        return self.sheet.flow

    def press(self, id, start, path=()):
        self.view.show_all()
        item, row = self.view.node_items[id], self.row(id, start, path)
        QTest.mouseClick(self.view.viewport(), LEFT, NONE, self.view.mapFromScene(item.pos() + QPointF(100, item.port_point(row).y())))
        return self.sheet.start_panel

    def tap_node(self, id, keys=NONE):
        QTest.mouseClick(self.view.viewport(), LEFT, keys, self.head(id))

    def on_edge(self, source, target, action=None):
        """線の上の、ノードに隠れていない点。"""
        self.view.show_all()
        edge = next(item for item in self.view.edge_items if (item.link.scene, item.link.target) == (source, target) and action in (None, item.link.action))
        for step in range(1, 40):
            point = self.view.mapFromScene(edge.path().pointAtPercent(step / 40))
            if self.view.thing_at(point)[0] is edge:
                return point
        raise AssertionError((source, target))

    def menu(self, point):
        """右クリックで出るメニュー。"""
        self.menus.clear()
        self.mouse(QEvent.Type.MouseButtonPress, point, RIGHT, RIGHT)
        self.mouse(QEvent.Type.MouseButtonRelease, point, RIGHT, NO)
        return self.menus[-1]

    def pick(self, point, text):
        entry = next(entry for entry in self.menu(point).actions() if entry.text() == text)
        assert entry.isEnabled(), text
        entry.trigger()

    def key(self, key):
        self.view.setFocus()
        QTest.keyClick(self.view, key)

    def name_state(self, id, name=""):
        def answer(dialog):
            dialog.line.setText(id)
            dialog.name.setText(name)
        self.answers.append(answer)

    def blank(self):
        """図の、何もない所。"""
        size = self.view.viewport().size()
        for x in range(20, size.width(), 30):
            for y in range(size.height() - 20, 20, -30):
                point = self.view.viewport().rect().topLeft() + QPointF(x, y).toPoint()
                if self.view.thing_at(point)[0] is None:
                    return point
        raise AssertionError

    @property
    def names(self):
        return states.names(self.sheet.document)

    def links(self):
        return {(item.link.scene, item.link.action, item.link.target) for item in self.view.edge_items}

    def spots(self):
        return {id: (item.x(), item.y()) for id, item in self.view.node_items.items()}


@pytest.fixture
def hand(qtbot, made, tmp_path, monkeypatch):  # noqa: F811
    root = tmp_path / "Shop"
    shutil.copytree(made, root)
    settings.save(sceneGrid=1)
    window = opened(qtbot, monkeypatch, root)
    found = Drawer(window, monkeypatch)
    found.menus = []
    monkeypatch.setattr(QMenu, "popup", lambda menu, *_: found.menus.append(menu))
    yield found
    window.replies[:] = [1]
    window.close()


def errors(hand):
    return [item.message for item in queries.validate(hand.window.project)[0]]


def test_graph_shows_every_transition(hand, qtbot):
    flow = hand.graph()
    assert hand.links() == {("TopMenu", "CallState", "LargeCategory"), ("LargeCategory", "CallState", "ItemList"), ("ItemList", "CallState", "ConfirmBuy"), ("ConfirmBuy", "GoToState", "ConfirmEquip")}
    assert [id for id, item in hand.view.node_items.items() if item.first] == ["TopMenu"]
    top = hand.view.node_items["TopMenu"]
    assert [top.port_marks(port) for port in top.shape_data.ports] == ["Call", "▶ 町"]
    # 動作を止めた部品の端子は、そのステートには示さない
    assert [port.element for port in hand.view.node_items["ConfirmBuy"].shape_data.ports] == ["BuyPanelYes"] * 3 + ["BuyPanelNo"]
    qtbot.waitUntil(lambda: all(item.picture is not None for item in hand.view.node_items.values()))
    # 一覧、PNG、CLI の一覧と同じ遷移を示す
    listed = states.transitions(hand.model, hand.sheet.document)
    assert {(item["state"], item["action"], *item["targets"]) for item in listed if item["action"] != "ReturnState"} == hand.links()
    assert {(id, port.element or port.start) for id, item in hand.view.node_items.items() for port in item.shape_data.ports if port.back} == \
        {(item["state"], item["element"] or item["trigger"]) for item in listed if item["action"] == "ReturnState"}
    assert not hand.window.session.dirty and flow.fitted


def test_selection_follows_both_ways(hand):
    flow, page = hand.graph(), hand.sheet
    hand.tap_node("ItemList")
    assert page.state == "ItemList" and page.state_card.isVisible() and page.state_list.list.currentItem().text().endswith("品の選択")
    hand.graph("ConfirmEquip")
    assert hand.view.chosen_nodes == {"ConfirmEquip"}
    # 戻る先を強調する
    assert hand.view.backs == {"ItemList"}
    panel = hand.press("ConfirmBuy", ("BuyPanelYes", "Click"), (1, "cases", 1, "actions"))
    assert panel.isVisible() and page.state == "ConfirmBuy" and hand.view.backs == {"ItemList"}
    hand.press("ConfirmBuy", ("BuyPanelYes", "Click"), (1, "cases", 0, "actions"))
    assert hand.view.backs == set()
    # 一覧で選び直すと、端子の選択を外す
    hand.graph("ConfirmBuy")
    assert page.state_card.isVisible() and hand.view.chosen_port is None and hand.view.chosen_nodes == {"ConfirmBuy"}
    hand.press("TopMenu", ("Buy", "Click"))
    assert page.start_panel.isVisible() and hand.canvas.chosen == []
    hand.click(page.start_panel, "ステートの設定へ")
    assert page.state_card.isVisible() and hand.view.chosen_nodes == {"TopMenu"} and hand.view.chosen_port is None
    QTest.mouseClick(hand.view.viewport(), LEFT, NONE, hand.blank())
    assert page.state is None and page.shared_panel.isVisible() and hand.view.chosen_nodes == set()
    # まとめて選べる
    hand.tap_node("TopMenu")
    hand.tap_node("ItemList", Qt.KeyboardModifier.ControlModifier)
    assert hand.view.chosen_nodes == {"TopMenu", "ItemList"} and page.state == "TopMenu"
    # ダブルクリックで、ステート編集へ移る
    QTest.mouseDClick(hand.view.viewport(), LEFT, NONE, hand.head("ConfirmBuy"))
    assert page.stage == "state" and page.canvas.isVisible() and page.below.isVisible() and page.state == "ConfirmBuy" and not flow.isVisible()


def test_list_reveals_state(hand):
    """左の一覧で選んだステートが図の外にあれば、全体が見えるまで動かす。見えていれば動かさない。"""
    hand.graph()
    view, page = hand.view, hand.sheet
    bars = lambda: (view.horizontalScrollBar().value(), view.verticalScrollBar().value())

    def click(id):
        QTest.mouseClick(page.state_list.list.viewport(), LEFT, NONE, hand._state_row(id))
        assert page.state == id
        return view.mapFromScene(view.node_items[id].sceneBoundingRect()).boundingRect()
    still = bars()
    for id in ("TopMenu", "ConfirmEquip"):
        click(id)
    assert bars() == still
    view.zoom_to(0.8)
    zoom = view.zoom
    for away in ((-3000, -3000), (3000, 3000), (-3000, 3000), (0, 3000)):
        for id in ("TopMenu", "ConfirmEquip"):
            view.scroll_by(*away)
            assert view.viewport().rect().contains(click(id)), (away, id)
            # 同じものを選び直しても、見えていれば動かさない
            still = bars()
            click(id)
            assert bars() == still and view.zoom == zoom
    # 入りきらない倍率では、左上の見出しから示す
    view.zoom_to(3)
    view.scroll_by(5000, 5000)
    box = click("ItemList")
    assert abs(box.top()) <= 1 and box.height() > view.viewport().height()


def test_moving_nodes(hand):
    hand.graph()
    before = hand.spots()
    hand.drag(hand.head("ItemList"), hand.head("ItemList") + QPointF(0, 60).toPoint())
    after = hand.spots()
    assert after["ItemList"][1] > before["ItemList"][1] and after["ItemList"][1] % 20 == 0 and {id for id in before if before[id] != after[id]} == {"ItemList"}
    saved = hand.model.view.data["stateNodes"]["Shop"]
    assert set(saved) == set(before) and float(saved["ItemList"]["position"][1]) == -after["ItemList"][1]
    hand.window.undo()
    assert hand.spots() == before
    hand.window.redo()
    hand.click(hand.sheet.flow, "並べ直す")
    assert hand.spots() == before and hand.sheet.state is not None


def test_build_from_nothing(hand):
    """ステートのないシーンから、図だけで、ステートと遷移を作る。"""
    flow = hand.graph(scene="Town")
    page = hand.sheet
    assert not hand.view.node_items and hand.view.grab().width()
    hand.name_state("Start", "始まり")
    hand.click(flow, "ステートを追加")
    assert hand.names == ["Start"] and page.state == "Start" and hand.saved(None, "Back") == dict(show="Shown")
    assert hand.view.chosen_nodes == {"Start"}
    hand.view.show_all()
    # 端子から、何もない所へ。新しいステートを作ってつなぐ。すでに移る動作があるため、置き換えるかを尋ねる
    hand.picks[:] = [0, 1]
    hand.name_state("Menu", "メニュー")
    start = hand.dot("Start", hand.row("Start", ("Back", "Click")))
    hand.drag(start, hand.blank())
    assert hand.names == ["Start", "Menu"] and not hand.picks
    item = hand.element("Back")["interactions"][0]
    assert [dict(action) for action in item["actions"]] == [dict(action="CallState", state="Menu", overlap=False)]
    # 「共通」の部品なので、どちらのステートにも端子がある。自分へ移る線は、Menu から自分への輪になる
    assert hand.links() == {("Start", "CallState", "Menu"), ("Menu", "CallState", "Menu")}
    assert set(hand.model.view.data["stateNodes"]["Town"]) == {"Start", "Menu"}
    boxes = [item.mapRectToScene(item.frame()) for item in hand.view.node_items.values()]
    assert not boxes[0].intersects(boxes[1])
    # 右クリックで、もう 1 つ
    hand.name_state("Last")
    hand.view.show_all()
    hand.pick(hand.blank(), "ステートを追加…")
    assert hand.names[-1] == "Last" and page.state == "Last"
    # 1 回の「元に戻す」で、ステートと位置が戻る
    hand.window.undo()
    assert hand.names == ["Start", "Menu"] and not errors(hand)


def test_connect_change_and_delete(hand):
    hand.graph()
    page = hand.sheet
    # 動作のない端子へ、線を引く
    hand.graph("LargeCategory")
    page.add_start("Shop", None, "Timer", "LargeCategory")
    timer = states.find(page.document, "LargeCategory")["triggers"][-1]["id"]
    assert page.start_panel.isVisible() and hand.view.chosen_port[0] == "LargeCategory"
    hand.picks[:] = [0]
    hand.wire("LargeCategory", timer, (), "TopMenu")
    assert ("LargeCategory", "GoToState", "TopMenu") in hand.links()
    # 引いた線を選び、右で内容を変えられる
    assert hand.view.chosen_link.target == "TopMenu" and page.start_panel.editor.form.fields["state"].currentData() == "TopMenu"
    hand.fill(page.start_panel.editor.form, state="ItemList", clearCalls=True)
    assert ("LargeCategory", "GoToState", "ItemList") in hand.links() and ("LargeCategory", "GoToState", "TopMenu") not in hand.links()
    # ID を変えても、同じ端子を選び続ける
    hand.fill(page.start_panel.form, id="Idle")
    assert hand.view.port(*hand.view.chosen_port).start == "Idle" and page.start_panel.isVisible()
    hand.window.undo()
    QTest.mouseClick(hand.view.viewport(), LEFT, NONE, hand.on_edge("LargeCategory", "ItemList", "GoToState"))
    hand.fill(page.start_panel.editor.form, state="TopMenu")
    # 移り方を、線の右クリックで変える。Call には、記録を消す設定がない
    hand.pick(hand.on_edge("LargeCategory", "TopMenu"), "「ステートを呼ぶ」にする")
    assert ("LargeCategory", "CallState", "TopMenu") in hand.links() and hand.view.chosen_link.action == "CallState"
    hand.pick(hand.on_edge("LargeCategory", "TopMenu"), "「ステートへ移る」にする")
    assert dict(next(item for item in states.find(page.document, "LargeCategory")["triggers"] if item["id"] == timer)["actions"][0]) == dict(action="GoToState", state="TopMenu", overlap=False, clearCalls=False)
    assert not errors(hand)
    # 線を選んで Delete
    QTest.mouseClick(hand.view.viewport(), LEFT, NONE, hand.on_edge("LargeCategory", "TopMenu"))
    hand.key(Qt.Key.Key_Delete)
    assert ("LargeCategory", "GoToState", "TopMenu") not in hand.links() and "LargeCategory" in hand.names
    hand.window.undo()
    hand.pick(hand.on_edge("LargeCategory", "TopMenu"), "この遷移を削除")
    assert ("LargeCategory", "GoToState", "TopMenu") not in hand.links()


def test_branches_and_returns(hand):
    hand.graph()
    page = hand.sheet
    # 分岐の中の端子からも引ける。移る動作があれば、尋ねる。やめると変わらない
    spot = (1, "cases", 0, "actions")
    hand.picks[:] = [2]
    hand.wire("ConfirmBuy", ("BuyPanelYes", "Click"), spot, "TopMenu")
    assert not hand.window.session.dirty and not hand.picks
    hand.picks[:] = [0, 0]
    hand.wire("ConfirmBuy", ("BuyPanelYes", "Click"), spot, "TopMenu")
    assert ("ConfirmBuy", "GoToState", "TopMenu") in hand.links() and ("ConfirmBuy", "GoToState", "ConfirmEquip") not in hand.links()
    # 自分のステートへは引けず、新しいものも作らない
    dirty = len(hand.links())
    hand.wire("ConfirmBuy", ("BuyPanelNo", "Click"), (), "ConfirmBuy")
    assert len(hand.links()) == dirty and not hand.answers
    hand.picks[:] = [1, 0]
    hand.wire("TopMenu", ("Buy", "Click"), (), "ItemList")
    assert [case["name"] for case in next(iter(hand.element("Buy")["interactions"]))["actions"][0]["cases"]] == ["行き先 1", "行き先 2"]
    assert {("TopMenu", "GoToState", "ItemList"), ("TopMenu", "CallState", "LargeCategory")} <= hand.links()
    # 戻る動作
    item = hand.view.node_items["ConfirmBuy"]
    hand.view.show_all()
    row = hand.row("ConfirmBuy", ("BuyPanelNo", "Click"))
    point = lambda row: hand.view.mapFromScene(hand.view.node_items["ConfirmBuy"].pos() + QPointF(100, item.port_point(row).y()))
    hand.pick(point(row), "「前のステートに戻る」を削除")
    assert hand.element("BuyPanelNo")["interactions"][0]["actions"] == []
    hand.pick(point(row), "「前のステートに戻る」を追加")
    assert [dict(found) for found in hand.element("BuyPanelNo")["interactions"][0]["actions"]] == [dict(action="ReturnState", overlap=False)]
    assert page.start_panel.isVisible() and not errors(hand)


def test_state_menu(hand):
    hand.graph()
    page = hand.sheet
    # 使われているステートは、理由を示して消さない
    hand.tap_node("ItemList")
    hand.key(Qt.Key.Key_Delete)
    assert "ItemList" in hand.names and hand.window.asked
    hand.answers.append(lambda dialog: dialog.line.setText("Copy"))
    hand.pick(hand.head("ConfirmEquip"), "複製…")
    assert hand.names[-1] == "Copy" and page.state == "Copy" and hand.view.chosen_nodes == {"Copy"}
    assert not any(hand.view.node_items["Copy"].mapRectToScene(hand.view.node_items["Copy"].frame()).intersects(other.mapRectToScene(other.frame()))
                   for id, other in hand.view.node_items.items() if id != "Copy")
    hand.view.show_all()
    hand.answers.append(lambda dialog: dialog.line.setText("Extra"))
    hand.pick(hand.head("Copy"), "ID を変える…")
    assert hand.names[-1] == "Extra" and page.state == "Extra" and hand.view.chosen_nodes == {"Extra"} and "Extra" in hand.model.view.data["stateNodes"]["Shop"]

    def words(dialog):
        dialog.name.setText("余り")
        dialog.memo.setPlainText("確かめる")
    hand.answers.append(words)
    hand.pick(hand.head("Extra"), "名前と説明を設定…")
    assert hand.view.node_items["Extra"].name == "余り" and "確かめる" in hand.view.node_items["Extra"].tip()
    hand.pick(hand.head("Extra"), "最初のステートにする")
    assert page.machine["initial"] == "Extra" and hand.view.node_items["Extra"].first and not hand.view.node_items["TopMenu"].first
    hand.pick(hand.head("TopMenu"), "最初のステートにする")
    hand.tap_node("Extra")
    hand.key(Qt.Key.Key_Delete)
    assert "Extra" not in hand.names and not errors(hand)
    hand.pick(hand.head("ItemList"), "ここからプレビュー")
    assert hand.window.preview.playback.player.screen.state == "ItemList"
    hand.pick(hand.head("ItemList"), "編集")
    assert page.stage == "state" and page.state == "ItemList"


def test_overridden_layout_action(hand):
    """スクリーンが上書きした、レイアウトの動作も、図で変えられる。"""
    button = dict(id="Home", type="Button", rect=dict(sizeDelta=[40, 20]), interactions=[dict(id="Home_Click", event="Click", actions=[])])
    hand.window.edit([dict(op="CreateScene", kind="Layout", id="Bar"), dict(op="AddElement", scene="Bar", element=button),
                      dict(op="SetScreenLayout", screen="Shop", layout="Bar", initial=True, overrides=dict(Home_Click=[dict(action="GoToState", state="TopMenu")]))], "x")
    hand.graph()
    assert ("ItemList", "GoToState", "TopMenu") in hand.links()
    hand.pick(hand.on_edge("LargeCategory", "TopMenu"), "「ステートを呼ぶ」にする")
    use = hand.sheet.document.data["layouts"][0]
    assert use["overrides"]["Home_Click"][0]["action"] == "CallState" and hand.model.scenes["Bar"].data["elements"][0]["interactions"][0]["actions"] == []
    assert hand.sheet.start_panel.isVisible() and hand.sheet.start_panel.screen == "Shop"
    assert "上書き" in hand.view.node_items["ItemList"].port_tip(hand.view.node_items["ItemList"].shape_data.ports[-1])


def test_problems_and_tips(hand):
    hand.graph()
    page, missing = hand.sheet, []
    hand.window.edit([dict(op="CreateState", scene="Shop", id="Alone")], "x")
    hand.window.check_problems()
    assert hand.view.node_items["Alone"].marks[1] and hand.view.messages["Alone"] and not any(hand.view.node_items["TopMenu"].marks)
    missing += check(page)
    hand.press("TopMenu", ("Buy", "Click"))
    missing += check(page)
    hand.view.show_all()
    for point in (hand.head("Alone"), hand.blank(), hand.on_edge("TopMenu", "LargeCategory")):
        missing += [entry.text() for entry in hand.menu(point).actions() if not entry.isSeparator() and not entry.toolTip()]
    assert not missing, sorted(set(missing))


def test_reopened_graph_follows_edits(hand):
    """シーン編集で変えた内容と、ほかのシーンの名前を、グラフを開いたときに反映する。"""
    flow = hand.graph()
    hand.state(None)
    hand.sheet.add_part("Button")
    hand.window.edit([dict(op="SetScene", id="Town", values=dict(name="村"))], "x")
    hand.graph()
    assert hand.view.chosen_port is None
    top = hand.view.node_items["TopMenu"]
    assert len(top.shape_data.ports) == 3 and any(top.port_marks(port) == "▶ 村" for port in top.shape_data.ports)
    assert state_graph.nodes(hand.model, hand.sheet.document)["TopMenu"].size == top.shape_data.size and flow.isVisible()
