"""シーン編集とプレビューの、ステート。documents/05-GuiSpecification.md 第 12 章。"""

from pathlib import Path
import shutil
import sys

import pytest

pytest.importorskip("pytestqt")

from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel

from flow_driver import Hand
from gui_sample import LEFT, NONE
from scene_driver import Artist
from scene_flow_master.adapters import settings
from scene_flow_master.application import queries, stating
from scene_flow_master.core import states
from scene_flow_master.core.problem import Problem
from scene_flow_master.gui.scene_list import start_icon
from scene_flow_master.gui.state_icons import WIDE, button_icon, graph_icon, state_icon
from scene_flow_master.gui.state_list import ROLE, SHARED
from test_scene_page import opened
from test_tips import check

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import make_state_shop  # noqa: E402


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    return make_state_shop.make(tmp_path_factory.mktemp("states") / "Shop")


class Player(Artist):
    """ステートごとの内容を調べる。"""

    def saved(self, state, id):
        """ステートの、部品の指定。state が None なら共通とする。"""
        return stating.own(self.sheet.document, state, id)

    def shown(self):
        """キャンバスで選べる、最も外側の部品。"""
        canvas = self.canvas
        return {node.key for node in canvas.easel.stage.nodes if canvas.visible(node)}

    def rect_in(self, state, id):
        document, model = self.sheet.document, self.model
        return stating.rect_of(states.settled(document, state, states.stack(model, document, state)), id)


@pytest.fixture
def hand(qtbot, made, tmp_path, monkeypatch):
    root = tmp_path / "Shop"
    shutil.copytree(made, root)
    settings.save(sceneGrid=1)
    window = opened(qtbot, monkeypatch, root)
    found = Player(window, monkeypatch)
    found.open("Shop")
    yield found
    window.replies[:] = [1]
    window.close()


def errors(hand):
    return [item.message for item in queries.validate(hand.window.project)[0]]


# ---- 画面の切り替え


def test_three_screens(hand):
    """シーン編集、ステートグラフ、ステート編集に、それぞれで使うものだけを示す。"""
    page = hand.sheet

    def seen():
        return {name for name, widget in dict(parts=page.palette_list, tree=page.tree, list=page.state_list, canvas=page.canvas, graph=page.flow, tween=page.tween_panel, bar=page.state_bar,
                                              place=page.place_mode, focus=page.focus_mode).items() if widget.isVisible()}
    # 開いたときはシーン編集とし、すべての部品を示す
    everything = {"Money", "TopPanel", "Large", "ListPanel", "Wearer", "BuyPanel", "EquipPanel"}
    assert page.stage == "scene" and seen() == {"parts", "tree", "canvas", "tween", "place", "focus"} and hand.shown() == everything
    assert page.stage_button.text() == "ステート編集" and page.setting_panel.isVisible() and not page.tree.shows
    hand.canvas.choose(["Large"])
    assert not {"show", "ownPlace", "tweens"} & hand.panel.fields.keys() and {"id", "axisX", "style"} <= hand.panel.fields.keys()
    page.stage_button.click()
    assert page.stage == "graph" and seen() == {"list", "graph"} and page.shared_panel.isVisible() and page.state is None
    QTest.mouseClick(page.state_list.list.viewport(), LEFT, NONE, hand._state_row("ItemList"))
    assert page.stage == "graph" and page.state == "ItemList" and page.state_card.isVisible() and hand.sheet.flow.view.chosen_nodes == {"ItemList"}
    hand.click(page.state_card, "このステートを編集")
    assert page.stage == "state" and seen() == {"tree", "canvas", "tween", "bar"} and hand.shown() == {"Money", "ListPanel", "Wearer"}
    assert page.state_panel.isVisible() and page.state_panel.title.text() == "ステート　ItemList" and not page.below.isTabVisible(1)
    hand.canvas.choose(["Wearer"])
    assert hand.panel.fields.keys() == {"show", "ownPlace", "placeX", "placeY", "anchor", "tweens"}
    # 戻ると、編集していたステートを選んである
    assert page.stage_button.text().endswith("ステート選択へ戻る")
    page.stage_button.click()
    assert page.stage == "graph" and page.state == "ItemList" and page.stage_button.text().endswith("シーン編集へ戻る")
    page.stage_button.click()
    assert page.stage == "scene" and hand.canvas.chosen == [] and hand.shown() == everything and not hand.window.session.dirty
    # プレハブの編集には置かない
    sheet = hand.open("Row", True)
    assert sheet.stage_button is None and sheet.flow is None and sheet.palette_list.isVisible() and sheet.tree.isVisible()


def test_icons(hand):
    """ボタン、一覧、見出しに、シーン、ステート、ステートグラフの印を付ける。"""
    page = hand.sheet
    picture = lambda icon, width=16: icon.pixmap(width, 16).toImage()
    caption = lambda panel: (panel.caption.label.text(), panel.caption.mark.pixmap().toImage())
    assert picture(page.stage_button.icon()) == picture(button_icon()) and page.stage_button.text() == "ステート編集"
    hand.graph()
    # 戻る先のシーンの種類に合わせる
    size = page.stage_button.iconSize().width()
    backs = [picture(button_icon(kind, True), size) for kind in ("Screen", "Layout", "Dialog")]
    assert picture(page.stage_button.icon(), size) == backs[0] and backs[1] not in (backs[0], backs[2]) and backs[0] != backs[2]
    assert caption(page.shared_panel) == ("ステート全体のプロパティ", picture(graph_icon()))
    # 開始の印は、開始スクリーンと同じものを、最初のステートにだけ付ける
    rows = {item.data(ROLE): item for item in map(page.state_list.list.item, range(page.state_list.list.count()))}
    assert rows["TopMenu"].text() == "トップメニュー"
    for id, row in rows.items():
        whole = picture(row.icon(), WIDE)
        left = whole.copy(0, 0, 16, 16)
        assert (left == picture(start_icon())) == (id == "TopMenu") and whole.copy(WIDE - 16, 0, 16, 16) == picture(state_icon())
    hand.graph("ItemList")
    assert caption(page.state_card) == ("ステートのプロパティ", picture(state_icon()))
    hand.state("ItemList")
    assert caption(page.state_panel) == ("ステートのプロパティ", picture(state_icon()))


def test_nothing_is_added_or_removed(hand, monkeypatch):
    """ステート編集では、UI を増やしも減らしもしない。"""
    page, canvas = hand.sheet, hand.canvas
    canvas.choose(["Large"])
    page.copy()
    hand.state("LargeCategory")
    before = page.document
    canvas.choose(["Large"])
    canvas.setFocus()
    for key in (Qt.Key.Key_C, Qt.Key.Key_X, Qt.Key.Key_V, Qt.Key.Key_D, Qt.Key.Key_L):
        QTest.keyClick(canvas, key, Qt.KeyboardModifier.ControlModifier)
    QTest.keyClick(canvas, Qt.Key.Key_Delete)
    hand.drop("Label", QPointF(canvas.width() / 2, canvas.height() / 2))
    assert page.document is before and not canvas.grips() and not hand.window.asked
    assert page.tree.dragDropMode() == page.tree.DragDropMode.NoDragDrop
    menus = []
    monkeypatch.setattr(type(hand.window), "hold", lambda *_: None)
    monkeypatch.setattr(page, "_open_menu", lambda menu, _: menus.append([entry.text() for entry in menu.actions()]))
    page.show_menu(None, None)
    assert menus == [["このステートでの表示", "このステートだけに表示"]]
    QTest.keyClick(canvas, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    assert set(canvas.chosen) == {"Money", "TopPanel", "Large"}


def test_lost_state_returns_to_graph(hand):
    """編集しているステートがなくなったら、グラフに戻る。"""
    page = hand.sheet
    hand.window.edit([dict(op="CreateState", scene="Shop", id="Extra")], "x")
    hand.state("Extra")
    hand.window.undo()
    assert page.stage == "graph" and page.state is None and page.flow.isVisible()
    # 「共通」を編集しているときに、ステートがすべてなくなった場合も同じ
    page = hand.open("Town")
    hand.window.edit([dict(op="CreateState", scene="Town", id="Extra")], "x")
    hand.state(SHARED)
    hand.window.undo()
    assert page.machine is None and page.stage == "graph" and page.shared_panel.isVisible() and not page.shared_panel.stop_button.isVisible()


# ---- 示す内容


def test_each_state_is_shown(hand):
    page, canvas = hand.sheet, hand.canvas
    hand.state("TopMenu")
    assert hand.shown() == {"Money", "TopPanel"}
    hand.state(SHARED)
    assert hand.shown() == {"Money"} and page.shared_panel.isVisible() and not page.shared_panel.form.isVisible() and not page.below.isVisible()
    canvas.choose(["Money"])
    assert hand.panel.fields.keys() == {"show"}
    QTest.keyClick(canvas, Qt.Key.Key_Right)
    assert not hand.window.session.dirty
    hand.state("ItemList")
    assert hand.shown() == {"Money", "ListPanel", "Wearer"}
    # 非表示の部品は、キャンバスでは選べず、ヒエラルキーからは選べる。位置と動きは示さない
    spot = hand.middle("ListPanel")
    assert not {"TopPanel", "Large", "BuyPanel"} & {node.element["id"] for node in canvas.all_at(spot)}
    page.tree.rows["BuyPanel"].setSelected(True)
    assert canvas.chosen == ["BuyPanel"] and not canvas.nodes() and page.element_panel.isVisible() and hand.panel.fields.keys() == {"show"}
    assert not page.tween_panel.target_of_add()[2]
    canvas.grab()
    # シーン編集の目の印で隠したものも、ステートのとおりに示す
    hand.state(None)
    page.veil("ListPanel", True)
    hand.state("ItemList")
    assert "ListPanel" in hand.shown()
    hand.state(None)
    assert "ListPanel" in page.veiled and not hand.window.session.dirty


def test_caller_and_faint(hand):
    page = hand.sheet
    hand.state("ConfirmEquip")
    bar = page.state_bar
    assert bar.callers.isVisible() and page.calls[-1] == bar.callers.currentData() == "ItemList"
    assert {"ListPanel", "EquipPanel"} <= hand.shown() and "BuyPanel" not in hand.shown()
    assert page.shows["ListPanel"] == ("Frozen", False) and page.shows["EquipPanel"] == ("Shown", True)
    hand.state("ItemList")
    assert not bar.callers.isVisible()
    # 薄く示しても選べず、置き場所にもならない
    plain = hand.canvas.front.frame.copy()
    bar.faint.click()
    assert hand.canvas.front.frame != plain and hand.shown() == {"Money", "ListPanel", "Wearer"}
    hand.canvas.choose([])
    page.choose_all()
    assert set(hand.canvas.chosen) == {"Money", "ListPanel", "Wearer"}
    bar.faint.click()
    assert hand.canvas.front.frame == plain


def test_arrows_follow_state(hand):
    """カーソルの移動先は、示すだけとする。指定はシーン編集で変える。"""
    page = hand.sheet
    hand.state("TopMenu")
    page.state_bar.arrows.click()
    assert {hand.canvas._holder(spot) for spot in hand.canvas.moves[0]} == {"Buy", "Leave"} and not hand.canvas.dots()
    hand.state("ItemList")
    assert not page.state_bar.arrows.isChecked()
    page.state_bar.arrows.click()
    assert {hand.canvas._holder(spot) for spot in hand.canvas.moves[0]} == {"Small0", "Small1", "Small2", "Goods"}
    hand.state(None)
    page.focus_mode.click()
    assert hand.canvas.dots()


# ---- 表示


def test_marks(hand):
    page = hand.sheet
    hand.state("TopMenu")
    assert page.shows["Money"] == ("Shown", False) and page.shows["TopPanel"] == ("Shown", True) and page.shows["Buy"] == ("Shown", False)
    hand.mark("Large")
    assert hand.saved("TopMenu", "Large") == dict(show="Shown") and "Large" in hand.shown() and not page.veiled
    # 戻すと、指定も残らない
    hand.mark("Large")
    assert hand.saved("TopMenu", "Large") == {}
    hand.mark("Money")
    assert hand.saved("TopMenu", "Money") == dict(show="Hidden") and hand.saved(None, "Money") == dict(show="Shown")
    hand.mark("Money")
    assert hand.saved("TopMenu", "Money") == {}
    hand.canvas.choose(["Leave"])
    hand.fill(hand.panel, show="Frozen")
    assert hand.saved("TopMenu", "Leave") == dict(show="Frozen") and page.shows["Leave"] == ("Frozen", True)
    assert hand.panel.fields["show"].itemText(0) == "指定しない（表示）"
    Hand.fill(hand, hand.panel, show=None)
    assert hand.saved("TopMenu", "Leave") == {}
    hand.state(SHARED)
    hand.mark("TopPanel")
    assert hand.saved(None, "TopPanel") == dict(show="Shown")
    hand.canvas.choose(["TopPanel", "Money"])
    assert page.many_panel.form.fields.keys() == {"show"}
    hand.fill(page.many_panel.form, show="Hidden")
    assert hand.saved(None, "TopPanel") == hand.saved(None, "Money") == dict(show="Hidden")
    hand.state(None)
    hand.canvas.choose(["TopPanel", "Money"])
    assert not page.tree.shows and "show" not in page.many_panel.form.fields and "style" in page.many_panel.form.fields
    assert not errors(hand)


def test_only_in_this_state(hand):
    """新しく置いた部品を、1 回の操作で、このステートだけに示す。"""
    page = hand.sheet
    page.add_part("Label")
    made = hand.canvas.chosen[0]
    assert hand.saved(None, made) == dict(show="Shown")
    hand.state("LargeCategory")
    page.apply(stating.only(page.document, "LargeCategory", [made, "Buy"]), "x")
    shown = {state for state in states.names(page.document) if stating.shows(page.document, state)[made][0] == "Shown"}
    assert shown == {"LargeCategory"} and hand.saved(None, made) == {}
    # 親のある部品は、親を示すほかのステートでは隠す
    assert hand.saved("TopMenu", "Buy") == dict(show="Hidden") and hand.saved("LargeCategory", "Buy")["show"] == "Shown"
    assert not errors(hand)


def test_adding_parts(hand):
    """UI は、シーン編集で加える。どのステートでも示す。"""
    page = hand.sheet
    page.add_part("Label")
    made = hand.canvas.chosen[0]
    page.copy()
    hand.canvas.choose([])
    page.paste()
    pasted = hand.canvas.chosen[0]
    assert pasted != made and hand.saved(None, made) == hand.saved(None, pasted) == dict(show="Shown")
    # 複製は、元と同じステートで示す
    hand.canvas.choose(["Wearer"])
    page.duplicate()
    twin = hand.canvas.chosen[0]
    old, new = hand.saved("ItemList", "Wearer"), hand.saved("ItemList", twin)
    assert new["show"] == "Shown" and new["tweens"] == old["tweens"] and [float(b) - float(a) for a, b in zip(old["place"]["position"], new["place"]["position"])] == [8, -8]
    # 親の外へ出しても、親と同じステートで示す
    page.move_into(["Buy"], None, None)
    assert hand.saved("TopMenu", "Buy") == dict(show="Shown") and hand.saved("LargeCategory", "Buy") == dict(show="Frozen")
    page.drop_row("Label", "", "BuyPanel", 0)
    inner = page.document.data["elements"]
    assert next(item for item in inner if item["id"] == "BuyPanel")["children"][0]["type"] == "Label"
    assert not errors(hand)


# ---- 位置と Tween


def test_place_of_state(hand):
    page, canvas = hand.sheet, hand.canvas
    hand.state("LargeCategory")
    canvas.choose(["Large"])
    start, size = ([float(value) for value in hand.element("Large")["rect"][name]] for name in ("position", "sizeDelta"))
    # 動かすだけで、このステートだけの位置になる
    spot = hand.middle("Large")
    hand.pull(spot, spot + QPointF(40, 0) * canvas.scale)
    assert set(hand.saved("LargeCategory", "Large")["place"]) == set(stating.PLACE) and "Large" in canvas.replaced and page.tree.rows["Large"].text(0).startswith("◆")
    assert [float(value) for value in hand.element("Large")["rect"]["position"]] == start and hand.panel.fields["ownPlace"].isChecked()
    assert float(hand.rect_in("LargeCategory", "Large")["position"][0]) == start[0] + 40
    # 欄、アンカー、整列、矢印キー
    hand.fill(hand.panel, placeX=100)
    assert hand.rect_in("LargeCategory", "Large")["position"][0] == 100
    before = canvas.node("Large").matrix
    QTest.mouseClick(hand.panel.fields["anchor"].buttons["High", "Low"], LEFT)
    now = hand.rect_in("LargeCategory", "Large")
    assert list(now["anchorMin"]) == [1, 0] and canvas.node("Large").matrix == pytest.approx(before) and list(hand.element("Large")["rect"]["anchorMin"]) != [1, 0]
    # 伸縮の有無は、ステートごとには変えられない
    assert not hand.panel.fields["anchor"].buttons["Stretch", "Low"].isEnabled()
    page.set_rects({"Large": dict(sizeDelta=[10, 10])}, "x")
    assert "シーン編集" in hand.window.asked[-1][1]
    page.align("Left")
    assert canvas.node("Large").matrix[4] == pytest.approx(0)
    canvas.setFocus()
    QTest.keyClick(canvas, Qt.Key.Key_Right)
    assert canvas.node("Large").matrix[4] == pytest.approx(1)
    rect = hand.element("Large")["rect"]
    assert [float(value) for value in rect["position"]] == start and [float(value) for value in rect["sizeDelta"]] == size
    # シーン編集では、元の位置を変える。置き換えているステートには及ばず、そのことを示す
    moved = hand.rect_in("LargeCategory", "Large")
    hand.state(None)
    canvas.choose(["Large"])
    hand.fill(hand.panel, axisX=(50, size[0]))
    assert hand.element("Large")["rect"]["position"][0] == 50 and hand.rect_in("LargeCategory", "Large") == moved
    assert any("大カテゴリー" in label.text() for label in hand.panel.findChildren(QLabel))
    QTest.mouseClick(hand.panel.fields["anchor"].buttons["Stretch", "Low"], LEFT)
    assert "伸縮" in hand.window.asked[-1][1]
    hand.state("LargeCategory")
    canvas.choose(["Large"])
    hand.fill(hand.panel, ownPlace=False)
    assert hand.saved("LargeCategory", "Large") == dict(show="Shown") and hand.rect_in("LargeCategory", "Large")["position"][0] == 50
    hand.fill(hand.panel, ownPlace=True)
    assert hand.saved("LargeCategory", "Large")["place"] and not errors(hand)


def test_borrowed_place(hand):
    """遷移元の位置で示している部品は、遷移元か、自分だけの位置で変える。"""
    hand.state("ConfirmBuy")
    hand.canvas.choose(["Wearer"])
    QTest.keyClick(hand.canvas, Qt.Key.Key_Right)
    assert "遷移元のステート「品の選択」" in hand.window.asked[-1][1] and not hand.window.session.dirty
    x = hand.rect_in("ConfirmBuy", "Wearer")["position"][0]
    hand.fill(hand.panel, ownPlace=True)
    QTest.keyClick(hand.canvas, Qt.Key.Key_Right)
    assert hand.rect_in("ConfirmBuy", "Wearer")["position"][0] == x + 1 and hand.rect_in("ItemList", "Wearer")["position"][0] == x


def test_tweens_of_state(hand):
    page = hand.sheet
    panel = page.tween_panel
    hand.window.edit([dict(op="SetTweenPreset", id="Fade", values=dict(name="ふわっと", tweens=dict(enter=[dict(property="opacity", value=0, duration=0.3)], exit=[])))], "x")
    assert "Fade" in hand.model.styles.data["tweenPresets"]
    hand.state("ConfirmBuy")
    # 残しているものと、シーン全体の Tween は動かさない
    assert {id for id, items in panel.groups() if items} == {"BuyPanel"} and {id for id, _ in panel.scope()} == {"BuyPanel"}
    assert not panel.target_of_add()[2]
    hand.state("LargeCategory")
    hand.canvas.choose(["Large"])
    before, field = hand.element("Large")["tweens"], lambda: hand.panel.fields["tweens"].currentData()
    assert field() is None
    # 下で変えると、このステートだけの Tween になる
    panel.pick(("Large", 0))
    hand.fill(panel.form, offset=(30, 0))
    found = hand.saved("LargeCategory", "Large")["tweens"]
    assert found["enter"][0]["offset"] == [30, 0] and found["exit"] == before["exit"] and hand.element("Large")["tweens"] == before and field() == "own"
    panel.play()
    hand.canvas.grab()
    panel.stop()
    hand.fill(hand.panel, tweens="preset:Fade")
    assert hand.saved("LargeCategory", "Large")["tweens"]["enter"][0]["property"] == "opacity" and field() == "preset:Fade" and [items for _, items in panel.groups()][0][0]["property"] == "opacity"
    hand.fill(hand.panel, tweens="none")
    assert field() == "none" and not [item for _, items in panel.groups() for item in items]
    Hand.fill(hand, hand.panel, tweens=None)
    assert hand.saved("LargeCategory", "Large") == dict(show="Shown") and field() is None
    hand.fill(hand.panel, tweens="own")
    assert hand.saved("LargeCategory", "Large")["tweens"] == {phase: before[phase] for phase in ("enter", "exit")}
    Hand.fill(hand, hand.panel, tweens=None)
    # シーン編集では、元の Tween を変える
    hand.state(None)
    hand.canvas.choose(["Large"])
    panel.pick(("Large", 0))
    hand.fill(panel.form, offset=(12, 0))
    assert hand.element("Large")["tweens"]["enter"][0]["offset"] == [12, 0] and not errors(hand)


# ---- ステート


def test_making_states(hand, qtbot):
    hand.open("Town")
    page = hand.sheet
    hand.graph()
    assert page.state is None and page.shared_panel.isVisible() and not page.shared_panel.form.isVisible()

    def answer(id, name=""):
        def fill(dialog):
            dialog.line.setText(id)
            if name:
                dialog.name.setText(name)
        hand.answers.append(fill)
    answer("Start", "始まり")
    hand.click(page.state_list, "追加")
    assert page.state == "Start" and page.stage == "graph" and hand.saved(None, "Back") == dict(show="Shown")
    answer("Next")
    hand.click(page.state_list, "追加")
    assert states.names(page.document) == ["Start", "Next"] and page.state == "Next"
    hand.click(page.state_list, "上へ")
    assert states.names(page.document) == ["Next", "Start"] and page.state == "Next"
    answer("Later")
    hand.click(page.state_card, "ID を変える")
    assert page.state == "Later" and page.state_card.title.text() == "ステート　Later"
    hand.state("Later")
    assert hand.shown() == {"Back"}
    hand.mark("Back")
    hand.graph("Later")
    answer("Copy")
    hand.click(page.state_card, "複製")
    assert page.state == "Copy" and hand.saved("Copy", "Back") == dict(show="Hidden")
    hand.click(page.state_card, "最初のステートにする")
    assert page.machine["initial"] == "Copy"
    # 最初のステートは、別のものを最初にするまで削除できない
    hand.click(page.state_card, "削除")
    assert hand.window.asked and "Copy" in states.names(page.document)
    page.set_first_state("Start")
    hand.click(page.state_card, "削除")
    assert states.names(page.document) == ["Later", "Start"] and page.state is None
    hand.fill(page.shared_panel.form, initial="Later", onReturn="Last")
    assert page.machine["initial"] == "Later" and page.machine["onReturn"] == "Last"
    hand.window.replies.append(0)
    hand.click(page.shared_panel, "ステートをやめる")
    assert page.machine is None and page.state is None and page.stage == "graph"
    hand.window.undo()
    assert states.names(page.document) == ["Later", "Start"]


def test_properties(hand):
    page = hand.sheet
    hand.graph("LargeCategory")
    hand.fill(page.state_card.form, name="大きな分類", memo="最初の選択")
    hand.state("LargeCategory")
    form = lambda: page.state_panel.form
    assert not {"name", "memo"} & form().fields.keys()
    hand.fill(form(), keepCaller=True, initial="Buy", remember=False, cancelElement="Leave")
    found = states.find(page.document, "LargeCategory")
    assert (found["name"], found["memo"], found["keepCaller"], found["focus"], found["cancelElement"]) == ("大きな分類", "最初の選択", True, dict(initial="Buy", remember=False), "Leave")
    hand.fill(form(), guides=True)
    assert states.find(page.document, "LargeCategory")["guides"] and page.document.data["guides"] is None
    hand.click(page.state_panel, "追加")
    assert len(states.find(page.document, "LargeCategory")["guides"]) == page.state_panel.guide_table.rowCount()
    hand.fill(form(), guides=False)
    # きっかけと、ステートの動作は、グラフで決める
    hand.graph("LargeCategory")
    hand.choose(page.state_card.menu, "時間")
    timer = next(item for item in states.find(page.document, "LargeCategory")["triggers"] if item["event"] == "Timer")
    assert page.start_panel.isVisible() and not any(item["id"] == timer["id"] for item in page.document.data["triggers"])
    hand.fill(page.start_panel.form, seconds=2)
    editor = page.start_panel.editor
    hand.choose(editor.menu, "ステートへ移る")
    assert editor.form.fields["state"].currentData() == "TopMenu"
    hand.fill(editor.form, state="ItemList", overlap=True, clearCalls=True)
    hand.choose(editor.menu, "ステートを呼ぶ")
    hand.choose(editor.menu, "前のステートに戻る")
    # 動作は、移る先の名前で示す。名前がなければ ID とする
    rows = lambda: [row.text(0) for row in editor.rows.values()]
    assert rows() == ["ステートへ移る: 品の選択（遷移元の記録を消す）", "ステートを呼ぶ: トップメニュー", "前のステートに戻る"]
    page.apply(stating.set_state(page.document, "TopMenu", name=""), "x")
    assert rows()[1] == "ステートを呼ぶ: TopMenu"
    hand.window.undo()
    assert rows()[1] == "ステートを呼ぶ: トップメニュー"
    timer = next(item for item in states.find(page.document, "LargeCategory")["triggers"] if item["id"] == timer["id"])
    assert timer["seconds"] == 2 and [dict(item) for item in flat(timer["actions"])] == [
        dict(action="GoToState", state="ItemList", overlap=True, clearCalls=True), dict(action="CallState", state="TopMenu", overlap=False), dict(action="ReturnState", overlap=False)]
    hand.click(page.start_panel, "ステートの設定へ")
    assert page.state_card.isVisible() and page.state_card.starts.count() == 2
    page.state_card.starts.itemClicked.emit(page.state_card.starts.item(1))
    hand.click(page.start_panel, "このきっかけを削除")
    assert page.state_card.starts.count() == 1 and not errors(hand)
    # ステートのないシーンでは、ステートの動作を選べない
    hand.open("Town")
    hand.canvas.choose(["Back"])
    page = hand.sheet
    page.pick_port("Town", ("Back", "Click", (), None, "Back_Click"))
    menu = page.element_panel.start_panel.editor.menu
    menu.aboutToShow.emit()
    assert not [entry for entry in menu.actions() if "ステート" in entry.text()]


def flat(items):
    return [{key: value for key, value in item.items()} for item in items]


def test_problem_shows_its_state(hand):
    page = hand.sheet
    hand.graph()
    # ほかの画面から部品を示すときは、シーン編集に戻す
    page.locate("BuyPanelYes")
    assert page.stage == "scene" and hand.canvas.chosen == ["BuyPanelYes"]
    hand.window.edit([dict(op="CreateState", scene="Shop", id="Alone")], "x")
    hand.window.check_problems()
    page.locate_problem(next(item for item in page.warnings if item.code == "UNREACHABLE_STATE"))
    assert page.stage == "graph" and page.state == "Alone"
    page.locate_problem(Problem("INVALID_VALUE", "x", scene="Shop", element="Wearer", path="stateMachine.states[2].elements.Wearer"))
    assert page.stage == "state" and page.state == "ItemList" and hand.canvas.chosen == ["Wearer"]


def test_everything_has_tips(hand):
    page, missing = hand.sheet, []
    for state in (None, SHARED, *states.names(page.document)):
        hand.state(state)
        missing += check(page)
        for id in ("Wearer", "Buy", "Goods"):
            hand.canvas.choose([id])
            missing += check(page)
        hand.canvas.choose(["Wearer", "Money"])
        missing += check(page)
        hand.canvas.choose([])
    hand.graph()
    missing += check(page)
    page.play_state("ConfirmBuy")
    missing += check(hand.window.preview)
    assert not missing, "\n".join(sorted(set(missing)))


# ---- プレビュー


def test_preview_from_state(hand):
    window = hand.window
    shown = window.preview
    hand.graph("ItemList")
    hand.sheet.play_button.click()
    player = shown.playback.player
    assert player.screen.state == "ItemList" and player.screen.callers == () and shown.from_state.currentData() == "ItemList"
    assert shown.fields["ステート"].text() == "品の選択" and shown.fields["遷移元"].text() == "なし"
    # 遷移元を選ぶと、戻れる
    index = shown.from_caller.findData("LargeCategory")
    shown.from_caller.setCurrentIndex(index)
    shown.from_caller.activated.emit(index)
    assert shown.fields["遷移元"].text() == "大カテゴリー"

    def pass_time(seconds):
        for _ in range(round(seconds / 0.05)):
            shown.clock.now += 0.05
            shown.tick()
    pass_time(1)
    shown._device("keys", "Escape", True)
    shown._device("keys", "Escape", False)
    pass_time(1)
    assert shown.fields["ステート"].text() == "大カテゴリー" and "ReturnState → LargeCategory" in shown.logs.item(0).text()
    # 表示を残すステートでは、遷移元を必ず選ぶ
    index = shown.from_state.findData("ConfirmBuy")
    shown.from_state.setCurrentIndex(index)
    shown.from_state.activated.emit(index)
    assert shown.fields["遷移元"].text() == "品の選択" and shown.from_caller.findData(None) < 0
    # 内容が変わって再生し直しても、同じステートから始める
    shown.restart()
    assert shown.playback.player.screen.state == "ConfirmBuy"
    # ステートのないシーンでは、欄を示さない
    window.play("Town")
    assert not shown.from_state.isVisible() and not shown.from_caller.isVisible() and shown.fields["ステート"].text() == "なし"
    hand.state(None)
    hand.sheet.play_button.click()
    assert shown.playback.player.screen.state == "TopMenu"
