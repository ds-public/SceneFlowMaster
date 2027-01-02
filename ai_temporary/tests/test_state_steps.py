"""ステート編集のキャンバスに重ねる、前後のステートへ移るボタン。documents/05-GuiSpecification.md 第 12.3 節。"""

import pytest

pytest.importorskip("pytestqt")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from scene_flow_master.core import state_graph
from scene_flow_master.gui.scene_canvas import EDGE
from scene_flow_master.gui.state_list import SHARED
from test_state_flow import hand, made  # noqa: F401
from test_tips import check


def pick(hand, text):
    entry = next(entry for entry in hand.menus[-1].actions() if text in entry.text())
    entry.trigger()


def test_single_way_moves_at_once(hand):  # noqa: F811
    page = hand.open("Shop")
    page.open_state("TopMenu")
    steps = page.steps
    assert steps.back.isVisible() and steps.ahead.isVisible() and not steps.back.isEnabled() and steps.ahead.isEnabled() and "大カテゴリー" in steps.ahead.toolTip()
    canvas = hand.canvas

    def placed():
        """キャンバスの左下と右下に、スクロールバーを避けて置いているか。"""
        across, down = (not bar.isHidden() and bar.height() if axis == 0 else not bar.isHidden() and bar.width() for axis, bar in enumerate(canvas.bars))
        left, right = steps.back.geometry(), steps.ahead.geometry()
        return left.x() == EDGE and right.x() + right.width() == canvas.width() - down - EDGE and {box.y() + box.height() for box in (left, right)} == {canvas.height() - across - EDGE}
    assert placed() and not canvas.scrollable
    canvas.zoom_to(8)
    assert canvas.scrollable and placed()
    canvas.fit()
    canvas.choose(["Money"])
    # 押せないボタンを押しても、下の部品の選択は変わらない
    QTest.mouseClick(steps.back, Qt.MouseButton.LeftButton)
    assert canvas.chosen == ["Money"]
    steps.ahead.click()
    assert page.stage == "state" and page.state == "LargeCategory" and not hand.canvas.chosen and not hand.menus
    steps.back.click()
    assert page.state == "TopMenu" and page.state_bar.title.text().endswith("トップメニュー")
    for state in ("LargeCategory", "ItemList", "ConfirmBuy"):
        steps.ahead.click()
        assert page.state == state
    # 呼んだ先では、今までのステートを、遷移元として示す
    assert page.caller == "ItemList" and page.calls[-1] == "ItemList"
    steps.ahead.click()
    assert page.state == "ConfirmEquip" and not steps.ahead.isEnabled() and steps.back.isEnabled()
    assert not hand.window.session.dirty
    check(hand.window)


def test_many_ways_are_listed(hand):  # noqa: F811
    page = hand.open("Shop")
    wear = dict(op="SetTrigger", scene="Shop", state="ItemList", trigger=dict(id="ToTop", event="Input", input="Submit", actions=[dict(action="GoToState", state="TopMenu")]))
    again = dict(op="SetTrigger", scene="Shop", state="ConfirmBuy", trigger=dict(id="ToTop2", event="Timer", seconds=3, actions=[dict(action="GoToState", state="TopMenu")]))
    hand.window.edit([wear, again], "")
    page.open_state("ConfirmBuy")
    page.steps.ahead.click()
    found = [entry.text() for entry in hand.menus[-1].actions()]
    # 分岐の行き先まで、移る理由を示す
    assert found == ["購入する：押す › 装備できる\t→ 装備の確認", "（時間 3 秒）\t→ トップメニュー"] and page.state == "ConfirmBuy"
    pick(hand, "装備の確認")
    assert page.state == "ConfirmEquip"
    page.open_state("TopMenu")
    page.steps.back.click()
    assert [entry.text() for entry in hand.menus[-1].actions()] == ["（入力 Submit）\t← 品の選択", "（時間 3 秒）\t← 購入の確認"]
    pick(hand, "品の選択")
    assert page.state == "ItemList"


def test_same_end_is_one(hand):  # noqa: F811
    """同じステートへの線が 2 本あっても、行き先が 1 つなら、すぐに移る。自分へ移るものは数えない。"""
    page = hand.open("Shop")
    hand.window.edit([dict(op="SetTrigger", scene="Shop", state="TopMenu", trigger=dict(id=f"T{number}", event="Timer", seconds=number + 1, actions=[dict(action="GoToState", state=state)]))
                      for number, state in enumerate(("LargeCategory", "TopMenu"))], "")
    page.open_state("TopMenu")
    assert len(page.steps.ways[True]) == 2
    page.steps.ahead.click()
    assert page.state == "LargeCategory" and page.caller == "TopMenu" and not hand.menus


def test_hidden_elsewhere(hand):  # noqa: F811
    page = hand.open("Shop")
    seen = lambda page: page.steps.back.isVisible() or page.steps.ahead.isVisible()
    assert not seen(page)
    page.open_graph()
    assert not seen(page)
    page.open_state(SHARED)
    assert not seen(page)
    assert not seen(hand.open("Row", True))
    assert state_graph.arrows(hand.model, hand.model.scenes["Shop"])[0].words == ("購入する：押す",)
