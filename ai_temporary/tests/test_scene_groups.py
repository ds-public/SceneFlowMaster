"""シーンの一覧のグループ。入れ子、操作列、一覧での出し入れ、開閉、名前の書き換え。"""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("pytestqt")

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLineEdit

from scene_flow_master.adapters import settings
from scene_flow_master.application import queries, saving
from scene_flow_master.core import scene_groups
from scene_flow_master.core.problem import Problem, Problems
from scene_flow_master.gui.scene_list import GROUP, ROLE
from test_scene_list import menu, middle, window  # noqa: F401


def look(window, kind="Screen"):
    """一覧の、開閉によらない木の形。グループは (ID, 中身) とする。"""
    def read(item):
        return [(child.data(0, GROUP), read(child)) if child.data(0, GROUP) else child.data(0, ROLE) for child in map(item.child, range(item.childCount()))]
    return read(window.scenes.groups[kind])


@pytest.fixture
def grouped(window):  # noqa: F811
    """Early の中に Inner があり、Early に Alpha、Inner に Beta が入っている。"""
    window.edit([dict(op="CreateSceneGroup", id="Early", kind="Screen", name="序盤", memo="はじめの画面"),
                 dict(op="CreateSceneGroup", id="Inner", kind="Screen", parent="Early"),
                 dict(op="CreateSceneGroup", id="Late", kind="Screen"),
                 dict(op="MoveScene", id="Alpha", group="Early"), dict(op="MoveScene", id="Beta", group="Inner")], "x")
    return window


def test_nested_groups(grouped):
    shape = look(grouped)
    assert shape[:2] == [("Early", [("Inner", ["Beta"]), "Alpha"]), ("Late", [])] and "Title" in shape[2:]
    row = grouped.scenes.folders["Early"]
    # 数には、中のグループのシーンも含める
    assert row.text(0) == "序盤 (2)" and row.toolTip(0) == "グループ\nID: Early\nはじめの画面" and grouped.scenes.folders["Late"].text(0) == "Late (0)"
    assert grouped.save()
    saved = saving.load(grouped.project.root)
    items = queries.listing(saved, "screen")["items"]
    assert [item["id"] for item in items[:2]] == ["Beta", "Alpha"] and items[0]["group"] == "Inner" and "group" not in items[2]
    # 既定値と同じ項目は、書かない
    text = (grouped.project.root / "FlowView.json").read_text(encoding="utf-8")
    assert "sceneGroups" in text and text.count('"parent"') == 1 and text.count('"memo"') == 1


def test_group_operations(grouped):
    grouped.edit([dict(op="MoveSceneGroup", id="Late", index=0)], "x")
    assert [item[0] for item in look(grouped)[:2]] == ["Late", "Early"]
    grouped.edit([dict(op="MoveSceneGroup", id="Inner", parent="Late")], "x")
    assert look(grouped)[:2] == [("Late", [("Inner", ["Beta"])]), ("Early", ["Alpha"])]
    grouped.edit([dict(op="SetSceneGroup", id="Inner", values=dict(name="奥", memo="メモ"))], "x")
    assert scene_groups.path(grouped.project.model, "Inner") == "Late / 奥"
    # シーンの ID の変更、削除に従う
    grouped.edit([dict(op="RenameScene", id="Beta", to="Gamma")], "x")
    assert look(grouped)[0] == ("Late", [("Inner", ["Gamma"])])
    grouped.edit([dict(op="DeleteScene", id="Gamma")], "x", confirm=True)
    assert look(grouped)[0] == ("Late", [("Inner", [])])
    # グループを消すと、中のものは 1 つ外側に出る
    grouped.edit([dict(op="MoveSceneGroup", id="Early", parent="Inner"), dict(op="DeleteSceneGroup", id="Inner")], "x")
    assert look(grouped)[0] == ("Late", [("Early", ["Alpha"])])
    grouped.edit([dict(op="DeleteSceneGroup", id="Early")], "x")
    assert look(grouped)[0] == ("Late", ["Alpha"])
    grouped.edit([dict(op="DeleteSceneGroup", id="Late")], "x")
    assert "Alpha" in look(grouped)
    for _ in range(4):
        grouped.undo()
    assert look(grouped)[0] == ("Late", [("Inner", ["Gamma"])])


@pytest.mark.parametrize("operation", [
    dict(op="MoveSceneGroup", id="Early", parent="Inner"), dict(op="MoveSceneGroup", id="Early", parent="Early"),
    dict(op="CreateSceneGroup", id="early", kind="Screen"), dict(op="CreateSceneGroup", id="Other", kind="Dialog", parent="Early"),
    dict(op="MoveScene", id="Confirm", group="Early"), dict(op="MoveScene", id="Alpha", group="None"),
    dict(op="SetSceneGroup", id="Early", values=dict(parent="Late")), dict(op="DeleteSceneGroup", id="None")])
def test_wrong_operations(grouped, operation):
    before = look(grouped)
    with pytest.raises((Problem, Problems)):
        grouped.session.edit([operation], "x")
    assert look(grouped) == before


@pytest.mark.parametrize("groups", [
    [dict(id="A", kind="Screen", parent="B"), dict(id="B", kind="Screen", parent="A")],
    [dict(id="A", kind="Screen", parent="A")], [dict(id="A", kind="Screen", parent="B")],
    [dict(id="A", kind="Screen"), dict(id="a", kind="Screen")],
    [dict(id="A", kind="Screen", scenes=["Title"]), dict(id="B", kind="Screen", scenes=["Title"])],
    [dict(id="A", kind="Layout"), dict(id="B", kind="Screen", parent="A")]])
def test_wrong_files(window, groups):  # noqa: F811
    with pytest.raises((Problem, Problems)):
        window.session.edit([dict(op="SetFlowView", values=dict(sceneGroups=groups))], "x")


def drag(scenes, item, spot):
    # 押したときと同じく、シーンなら、ノードも選ぶ
    scenes._point(item)
    scenes._pick()
    place = scenes.target(spot)
    scenes.drop(place)
    return place


def test_drag_scenes(grouped):
    scenes = grouped.scenes
    center = lambda item: scenes.visualItemRect(item).center()
    drag(scenes, scenes.rows["Title"], center(scenes.folders["Late"]))
    assert ("Late", ["Title"]) in look(grouped) and grouped.selected() == "Title"
    # 行の間に放すと、その行のあるグループに入る
    drag(scenes, scenes.rows["Title"], middle(grouped, scenes.rows["Beta"], False))
    assert look(grouped)[0] == ("Early", [("Inner", ["Title", "Beta"]), "Alpha"])
    # 種類の見出しと、何もない所は、グループの外とする
    drag(scenes, scenes.rows["Title"], center(scenes.groups["Screen"]))
    assert look(grouped)[2] == "Title"
    drag(scenes, scenes.rows["Beta"], QPoint(20, scenes.viewport().height() - 2))
    assert look(grouped)[-1] == "Beta" and look(grouped)[0] == ("Early", [("Inner", []), "Alpha"])
    assert drag(scenes, scenes.rows["Alpha"], center(scenes.groups["Dialog"])) is None


def test_drag_groups(grouped):
    scenes = grouped.scenes
    box = lambda id: scenes.visualItemRect(scenes.folders[id])
    drag(scenes, scenes.folders["Late"], box("Early").topLeft() + QPoint(20, 1))
    assert [item[0] for item in look(grouped)[:2]] == ["Late", "Early"]
    drag(scenes, scenes.folders["Late"], box("Early").center())
    assert look(grouped)[0] == ("Early", [("Inner", ["Beta"]), ("Late", []), "Alpha"])
    assert scenes.currentItem() is scenes.folders["Late"]
    # 自分と、自分の中には入れられない
    count = len(grouped.session.undo_stack)
    for id in ("Early", "Inner", "Late"):
        assert drag(scenes, scenes.folders["Early"], box(id).center()) is None
    assert len(grouped.session.undo_stack) == count
    # 開いているグループの下端は、中の最初とする
    drag(scenes, scenes.folders["Late"], box("Early").bottomLeft() + QPoint(20, 0))
    assert [item[0] for item in look(grouped)[0][1][:2]] == ["Late", "Inner"]
    drag(scenes, scenes.folders["Late"], box("Inner").bottomLeft() + QPoint(20, 0))
    assert [item[0] for item in look(grouped)[0][1][:2]] == ["Inner", "Late"]
    drag(scenes, scenes.folders["Inner"], scenes.visualItemRect(scenes.groups["Screen"]).center())
    assert look(grouped)[0] == ("Inner", ["Beta"])


def test_fold_and_search(grouped):
    scenes = grouped.scenes
    root = str(grouped.project.root)
    scenes.folders["Early"].setExpanded(False)
    assert settings.folded_groups(root) == {"Early"}
    # 作り直しても、選んでも、開かない
    grouped.edit([dict(op="SetScene", id="Beta", values=dict(name="乙"))], "x")
    grouped.select("Beta")
    assert not scenes.folders["Early"].isExpanded() and scenes.current() == "Beta"
    grouped.flow.search.setText("乙")
    assert scenes.shown() == ["Beta"] and scenes.folders["Early"].isExpanded() and scenes.folders["Late"].isHidden()
    grouped.flow.search.clear()
    assert not scenes.folders["Early"].isExpanded() and not scenes.folders["Late"].isHidden() and settings.folded_groups(root) == {"Early"}
    # ほかの制作プロジェクトの状態とは、分けて覚える
    assert settings.folded_groups("other") == set()
    scenes.open_groups("Screen", True)
    assert scenes.folders["Early"].isExpanded() and settings.folded_groups(root) == set()


def test_rename_in_place(grouped, qtbot):
    scenes = grouped.scenes

    def write(item, text):
        scenes.setCurrentItem(item)
        QTest.keyClick(scenes, Qt.Key.Key_F2)
        editor = scenes.viewport().findChild(QLineEdit)
        editor.setText(text)
        QTest.keyClick(editor, Qt.Key.Key_Return)
        # 前の入力欄が残っていると、次にそちらへ書いてしまう
        qtbot.waitUntil(lambda: scenes.viewport().findChild(QLineEdit) is None)
    write(scenes.folders["Inner"], "奥")
    assert scenes.folders["Inner"].text(0) == "奥 (1)"
    write(scenes.rows["Alpha"], "甲")
    assert grouped.project.model.scenes["Alpha"].data["name"] == "甲" and scenes.rows["Alpha"].text(0) == "甲"
    write(scenes.rows["Alpha"], "")
    assert scenes.rows["Alpha"].text(0) == "Alpha"


def test_group_menus(grouped, menu, monkeypatch):  # noqa: F811
    page, scenes = grouped.flow, grouped.scenes
    found = menu(scenes.folders["Inner"])
    assert list(found) == ["スクリーンを追加…", "グループを追加", "名前を変更", "名前と説明を設定…", "展開", "折畳", "グループを解く"]
    monkeypatch.setattr(page, "run", lambda dialog: dialog.line.setText("Fresh") or True)
    found["スクリーンを追加…"].trigger()
    assert look(grouped)[0][1][0] == ("Inner", ["Beta", "Fresh"])
    menu(scenes.folders["Inner"])["グループを追加"].trigger()
    assert look(grouped)[0][1][0] == ("Inner", [("Group1", []), "Beta", "Fresh"]) and scenes.folders["Group1"].text(0) == "グループ (0)"
    menu(scenes.folders["Inner"])["グループを解く"].trigger()
    assert look(grouped)[0] == ("Early", [("Group1", []), "Alpha", "Beta", "Fresh"])
    inner = {item.text(): item for item in menu(scenes.rows["Title"])["グループに移す"].menu().actions()}
    assert "序盤 / グループ" in inner and not inner["グループから出す"].isEnabled()
    inner["序盤 / グループ"].trigger()
    assert look(grouped)[0][1][0] == ("Group1", ["Title"])
    # 複製したものは、同じグループに入れる
    monkeypatch.setattr(page, "run", lambda dialog: dialog.line.setText("Copy") or True)
    menu(scenes.rows["Title"])["複製…"].trigger()
    assert look(grouped)[0][1][0] == ("Group1", ["Title", "Copy"])
    inner = {item.text(): item for item in menu(scenes.rows["Title"])["グループに移す"].menu().actions()}
    inner["グループから出す"].trigger()
    assert "Title" in look(grouped)
    menu(scenes.groups["Dialog"])["グループを追加"].trigger()
    assert look(grouped, "Dialog")[0] == ("Group2", [])
