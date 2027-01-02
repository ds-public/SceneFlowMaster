"""タブビューと、選んだ番号の受け渡し。documents/02-Specification.md 第 4.1 節と第 4.5 節。"""

import pytest

pytest.importorskip("pytestqt")

from PySide6.QtCore import QPointF

from scene_flow_master.application import composing, guide, queries
from scene_flow_master.core.model import select_groups
from scene_flow_master.core.problem import Problem, Problems
from test_composing import add, box, element, node, scene, session  # noqa: F401
from test_player import IDLE, click, key, play, project, screen
from test_player import scene as made
from test_scene_page import hand, window  # noqa: F401
from test_tips import check

WIDE = dict(sizeDelta=[40, 20])


def tab(id, **more):
    return dict(id=id, type="TabButton", rect=WIDE, text=dict(value=id), **more)


def view(id, *tabs, y=0, **more):
    return dict(id=id, type="TabView", rect=dict(position=[0, y], sizeDelta=[200, 20]), children=list(tabs), **more)


def test_tabs_line_up(session):  # noqa: F811
    add(session, view("Tabs", tab("A"), tab("B"), tab("C"), spacing=[4, 2]))
    left = [box(session, id)[0] for id in "ABC"]
    assert [round(value - left[0], 3) for value in left] == [0, 44, 88] and len({box(session, id)[1] for id in "ABC"}) == 1
    session.edit([composing.set_element(scene(session), "Tabs", arrange="Vertical")], "")
    top = [box(session, id)[3] for id in "ABC"]
    assert [round(top[0] - value, 3) for value in top] == [0, 22, 44] and len({box(session, id)[0] for id in "ABC"}) == 1


def test_group_is_the_view(session):  # noqa: F811
    """同じ group を書いていても、タブビューごとに 1 つを選ぶ。"""
    add(session, view("One", tab("A", selected=True, group="G"), tab("B", group="H")), view("Two", tab("C", selected=True, group="G"), y=40), tab("D", selected=True))
    groups = select_groups(scene(session))
    assert groups["A"] == groups["B"] != groups["C"] and groups["D"] == ("TabButton", "group", None)
    session.edit(composing.select_one(scene(session), "B", True), "")
    assert [element(session, id)["selected"] for id in "ABCD"] == [False, True, True, True]
    with pytest.raises(Problems) as caught:
        session.edit([composing.set_element(scene(session), "A", selected=True)], "")
    assert [item.code for item in caught.value.items] == ["INVALID_VALUE"] and "One" in caught.value.items[0].message


def test_only_tabs(session):  # noqa: F811
    add(session, view("Tabs", tab("A")))
    for item in (dict(id="X", type="Label", rect=WIDE), view("X")):
        with pytest.raises(Problem) as caught:
            add(session, item, parent="Tabs")
        assert caught.value.code == "INVALID_VALUE"
    with pytest.raises(Problems):
        add(session, view("Other", dict(id="X", type="Label", rect=WIDE)))


def test_play(tmp_path):
    """前後のタブへ移る入力は、タブビューの中を回る。"""
    opened = lambda id, **more: tab(id, interactions=[dict(id=f"{id}_On", event="Selected", actions=[dict(action="OpenLayout", layout=id)])], **more)
    layer = dict(group="Body")
    root = project(tmp_path, dict(Main=screen(view("Tabs", opened("L1", selected=True), opened("L2"), opened("L3")), layouts=[dict(layout="L1", initial=True), dict(layout="L2"), dict(layout="L3")]),
                                  **{id: made("Layout", **layer) for id in ("L1", "L2", "L3")}))
    assert play(root, IDLE, click("L3"), IDLE)["layouts"] == ["L3"]
    assert play(root, IDLE, key("TabNext"), IDLE)["layouts"] == ["L2"] and play(root, IDLE, key("TabPrevious"), IDLE)["layouts"] == ["L3"]
    # 別のタブを選んだ後は、元のタブをもう一度選べる
    assert play(root, IDLE, click("L2"), IDLE, click("L1"), IDLE)["layouts"] == ["L1"]


def test_add_in_the_page(hand):  # noqa: F811
    page = hand.open("Title")
    hand.drop("TabView", hand.spot_in(None, "TabView"))
    made = page.canvas.chosen[0]
    tabs = hand.element(made)["children"]
    assert [item["text"]["value"] for item in tabs] == ["タブ1", "タブ2", "タブ3"] and [item["selected"] for item in tabs] == [True, False, False]
    assert hand.element(made)["rect"]["sizeDelta"][0] == sum(item["rect"]["sizeDelta"][0] for item in tabs)
    assert {"arrange", "spacing", "padding", "childAlign"} <= hand.panel.fields.keys() and not check(page)
    # 加えたタブは、隣のタブの大きさに揃う
    page.canvas.choose([tabs[2]["id"]])
    assert "group" not in hand.panel.fields and "layout" in hand.panel.fields
    hand.sheet.apply([composing.set_element(page.document, tabs[2]["id"], rect=dict(sizeDelta=[30, 18]))], "")
    page.canvas.choose([made])
    page.add_part("TabButton")
    fourth = page.canvas.chosen[0]
    assert composing.place(page.document, fourth) == (made, 3) and hand.element(fourth)["rect"]["sizeDelta"] == [30, 18]
    # タブでないものは、後ろの土台か、隣に加える
    point = page.canvas.to_view(page.canvas.to_scene(QPointF(page.canvas.rect().center())))
    page.canvas.choose([made])
    page.add_part("Label")
    assert composing.place(page.document, page.canvas.chosen[0])[0] is None
    page.drop_row("Label", "", made, 1)
    assert composing.place(page.document, page.canvas.chosen[0]) == (None, composing.place(page.document, made)[1] + 1)
    hand.drop("Label", point)
    assert composing.place(page.document, page.canvas.chosen[0])[0] != made


# ---- ランタイムの情報から並べるタブと、選んだ番号

def listed(id, *items, **more):
    """データから並べるタブビュー。"""
    first = tab(f"{id}_Tab", selected=True, **more)
    return view(id, first, data=dict(key=id, valueType="List"), indexKey=f"{id}.index", sampleItems=list(items))


def test_template_is_repeated(session):  # noqa: F811
    add(session, listed("Tabs", dict(text="剣"), dict(text="斧"), dict(text="弓", state="Disabled")))
    tabs = node(session, "Tabs").children
    assert [item.element["text"]["value"] for item in tabs] == ["剣", "斧", "弓"] and [item.number for item in tabs] == [0, 1, 2]
    assert [item.element["selected"] for item in tabs] == [True, False, False] and [item.enabled for item in tabs] == [True, True, False]
    assert tabs[0].direct and not tabs[1].direct
    found = [item for item in queries.rects(session.project, "Title")["elements"] if item["id"] == "Tabs_Tab"]
    assert [item["item"] for item in found] == [0, 1, 2] and found[1]["position"][0] - found[0]["position"][0] == 40
    # 見本がなければ、ひな形だけを示す
    session.edit([composing.set_element(scene(session), "Tabs", sampleItems=[])], "")
    assert [item.key for item in node(session, "Tabs").children] == ["Tabs_Tab"]
    with pytest.raises(Problems):
        add(session, tab("Second"), parent="Tabs")
    with pytest.raises(Problems):
        session.edit([composing.set_element(scene(session), "Tabs", data=dict(valueType="Text"))], "")


def numbered(tmp_path):
    opened = [dict(action="GoToScreen", screen="Next")]
    goods = dict(id="Goods", type="ListView", itemPrefab="ShopItem", rect=dict(position=[0, -50], sizeDelta=[120, 60]), indexKey="goods.index",
                 sampleItems=[{}, {}, dict(state="Disabled")], interactions=[dict(id="Goods_On", event="ItemSubmit", actions=opened)])
    shown = dict(id="Name", type="Label", rect=WIDE, data=dict(key="goods.name", valueType="Text", indexKeys=["Tabs.index", "goods.index"]))
    tabs = listed("Tabs", dict(text="剣"), dict(text="斧"), dict(text="弓"), interactions=[dict(id="On", event="Selected", actions=[dict(action="RuntimeCall", name="Show")])])
    return project(tmp_path, dict(Main=screen(tabs, goods), Next=screen(shown)))


def test_index_is_kept(tmp_path):
    """選んだ番号は、別のシーンに移っても残る。"""
    root = numbered(tmp_path)
    assert play(root, IDLE)["indices"] == {"Tabs.index": 0}
    found = play(root, IDLE, click("Tabs", item=2), IDLE)
    assert found["indices"] == {"Tabs.index": 2}
    assert play(root, IDLE, key("TabPrevious"), IDLE)["indices"] == {"Tabs.index": 2} and play(root, IDLE, key("TabNext"), IDLE)["indices"] == {"Tabs.index": 1}
    # 無効の項目は決められないので、番号も変わらない
    assert play(root, IDLE, click("Goods", item=2))["result"] == "Disabled" and play(root, IDLE, click("Goods", item=2), IDLE)["indices"] == {"Tabs.index": 0}
    with pytest.raises(Problems):
        play(root, IDLE, dict(do="Expect", indices=[dict(key="Tabs.index", value=1)]))
    found = play(root, IDLE, click("Tabs", item=1), IDLE, click("Goods", item=1), IDLE, dict(do="Expect", indices=[dict(key="goods.index", value=1)]))
    assert found["screen"] == "Next" and found["indices"] == {"Tabs.index": 1, "goods.index": 1}


def test_every_tab_runs_the_same_actions(tmp_path):
    root = numbered(tmp_path)
    for number in (1, 2):
        assert [item["name"] for item in play(root, IDLE, click("Tabs", item=number))["actions"]] == ["Show"]


def test_unknown_index_and_guide(session):  # noqa: F811
    add(session, dict(id="Name", type="Label", rect=WIDE, data=dict(key="name", valueType="Text", indexKeys=["Tabs.index"])))
    codes = lambda: [item.code for item in queries.diagnose(session.project)[1]]
    assert "INDEX_KEY_NOT_FOUND" in codes()
    add(session, listed("Tabs", dict(text="剣")))
    assert "INDEX_KEY_NOT_FOUND" not in codes()
    text = guide._points(session.project.model)
    assert "| `Tabs.index` | Title / Tabs | Title / Name |" in text


def test_switch_in_the_page(hand):  # noqa: F811
    page = hand.open("Title")
    page.drop_part("TabView", None, (190, 40))
    made = page.canvas.chosen[0]
    first, second, third = (item["id"] for item in hand.element(made)["children"])
    hand.sheet.apply([composing.set_element(page.document, second, interactions=[dict(id="On2", event="Selected", actions=[dict(action="Quit")])])], "")
    page.canvas.choose([made])
    # 遷移を失うときは、先に尋ねる
    hand.window.replies[:] = [1]
    hand.panel.fields["data"].click()
    assert second in hand.window.asked[-1][1] and len(hand.element(made)["children"]) == 3 and not hand.panel.fields["data"].isChecked()
    hand.window.replies[:] = [0]
    hand.panel.fields["data"].click()
    assert [item["id"] for item in hand.element(made)["children"]] == [first] and [item["text"] for item in hand.element(made)["sampleItems"]] == ["タブ1", "タブ2", "タブ3"]
    assert {"sampleItems", "indexKey", "data.key"} <= hand.panel.fields.keys() and not check(page)
    hand.panel.sample_changed(1, 0, "斧")
    hand.panel.sample_changed(2, 1, "Disabled")
    assert hand.element(made)["sampleItems"][1:] == [dict(text="斧", state="Normal"), dict(text="タブ3", state="Disabled")]
    hand.sheet.apply([composing.set_element(page.document, made, indexKey="category")], "")
    assert "data.indexKeys.category" not in hand.panel.fields
    # 受け取る側では、渡す部品のある番号から選ぶ
    page.drop_part("Label", None, (190, 150))
    label = page.canvas.chosen[0]
    hand.panel.fields["data"].click()
    hand.panel.fields["data.indexKeys.category"].click()
    assert hand.element(label)["data"]["indexKeys"] == ["category"] and not check(page)
    hand.panel.fields["data.indexKeys.category"].click()
    assert hand.element(label)["data"]["indexKeys"] == []
    # 2 つ目のタブを押すと、タブビューを選ぶ
    point = composing.layout.apply(page.canvas.node(made).children[1].matrix, (5, 5))
    assert [node.element["id"] for node in page.canvas.all_at(page.canvas.to_view(point))][0] == made
    # 1 つずつ置く形に戻すと、見本の文のタブになる
    page.canvas.choose([made])
    hand.panel.fields["data"].click()
    tabs = hand.element(made)["children"]
    assert hand.element(made)["data"] is None and [item["text"]["value"] for item in tabs] == ["タブ1", "斧", "タブ3"] and [item["enabled"] for item in tabs] == [True, True, False]
