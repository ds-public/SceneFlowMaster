"""シーンの一覧。種類ごとの折り畳み、並べ替え、説明、作るときの説明の入力。"""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("pytestqt")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from sample import build
from scene_flow_master.adapters import settings
from scene_flow_master.application import queries, saving
from scene_flow_master.core.model import ordered
from scene_flow_master.gui import flow_page
from scene_flow_master.gui.scene_dialogs import SceneDialog
from scene_flow_master.gui.scene_list import SceneList
from test_scene_page import opened


@pytest.fixture
def window(qtbot, tmp_path, monkeypatch):
    found = opened(qtbot, monkeypatch, build(tmp_path / "Game"))
    found.edit([dict(op="CreateScene", kind="Screen", id=id, values={}) for id in ("Alpha", "Beta")], "x")
    yield found
    found.replies[:] = [1]
    found.close()


def order(window, kind="Screen"):
    group = window.scenes.groups[kind]
    return [group.child(index).data(0, Qt.ItemDataRole.UserRole) for index in range(group.childCount())]


def middle(window, item, down):
    """行の上半分か、下半分の点。"""
    rect = window.scenes.visualItemRect(item)
    point = rect.center()
    point.setY(rect.bottom() - 1 if down else rect.top() + 1)
    return point


def test_groups_and_words(window):
    scenes = window.scenes
    assert [scenes.topLevelItem(index).text(0) for index in range(scenes.topLevelItemCount())] == ["スクリーン", "レイアウト", "ダイアログ"]
    assert all(not group.icon(0).isNull() for group in scenes.groups.values())
    window.edit([dict(op="SetScene", id="Title", values=dict(name="表紙", memo="一行目\n二行目"))], "x")
    title = scenes.rows["Title"]
    assert title.text(0) == "表紙" and title.toolTip(0).startswith("ID: Title\n一行目\n二行目")
    # 表示名がなければ、ID を示す
    assert scenes.rows["Alpha"].text(0) == "Alpha" and scenes.rows["Alpha"].toolTip(0) == "ID: Alpha"
    # 最初のスクリーンだけに、印を付ける
    marked = lambda: [id for id, row in scenes.rows.items() if not row.icon(0).isNull()]
    assert marked() == ["Title"]
    window.flow.set_first("Beta")
    assert marked() == ["Beta"]


def test_fold_is_kept(window, qtbot):
    scenes = window.scenes
    scenes.groups["Dialog"].setExpanded(False)
    window.edit([dict(op="SetScene", id="Title", values=dict(name="表紙"))], "x")
    assert not scenes.groups["Dialog"].isExpanded() and settings.shut_groups(["Dialog"]) == {"Dialog"}
    # 探している間は開き、やめると、畳んだ状態に戻す
    window.flow.search.setText("Confirm")
    assert scenes.shown() == ["Confirm"] and scenes.groups["Dialog"].isExpanded() and scenes.groups["Screen"].isHidden() and not scenes.dragEnabled()
    window.flow.search.clear()
    assert not scenes.groups["Dialog"].isExpanded() and not scenes.groups["Screen"].isHidden() and scenes.dragEnabled()
    again = SceneList()
    qtbot.addWidget(again)
    assert again.groups["Screen"].isExpanded() and not again.groups["Dialog"].isExpanded()


def test_drag_inside_group_only(window):
    scenes, before = window.scenes, order(window)
    assert before[0] == "Title" and len(before) >= 3
    window.select("Title")
    last = scenes.rows[before[-1]]
    scenes.drop(scenes.target(middle(window, last, True)))
    assert order(window) == [*before[1:], "Title"] and window.selected() == "Title"
    scenes.drop(scenes.target(middle(window, scenes.rows[before[1]], False)))
    assert order(window) == before
    # ほかの種類の上と、何もない所には放せない
    assert scenes.target(middle(window, scenes.rows["Confirm"], True)) is None and scenes.target(middle(window, scenes.groups["Dialog"], True)) is None
    count = len(window.session.undo_stack)
    scenes.drop(scenes.target(middle(window, scenes.rows["Title"], True)))
    assert len(window.session.undo_stack) == count
    scenes.drop(1)
    window.undo()
    assert order(window) == before
    window.redo()
    assert window.save()
    saved = saving.load(window.project.root)
    assert [item.id for item in ordered(saved.model, "Screen")] == order(window) == [item["id"] for item in queries.listing(saved, "screen")["items"]]


def test_order_follows_rename_and_delete(window):
    window.edit([dict(op="MoveScene", id="Beta", index=0)], "x")
    window.edit([dict(op="RenameScene", id="Beta", to="Gamma"), dict(op="CreateScene", kind="Screen", id="Aaa", values={})], "x")
    # 新しいものは最後に置く
    assert order(window)[0] == "Gamma" and order(window)[-1] == "Aaa"
    window.edit([dict(op="DeleteScene", id="Gamma")], "x", confirm=True)
    assert "Gamma" not in window.project.model.view.data["order"] and "Gamma" not in order(window)


def test_keys_skip_headings(window):
    window.select("Title")
    for _ in range(len(window.scenes.rows) + 6):
        QTest.keyClick(window.scenes, Qt.Key.Key_Down)
    assert window.selected() == order(window, "Dialog")[-1] or window.selected() is None


def test_new_scene_has_memo(window, monkeypatch):
    def fill(dialog):
        assert isinstance(dialog, SceneDialog)
        dialog.line.setText("Extra")
        dialog.name.setText("おまけ")
        dialog.memo.setPlainText("あ" * 4001)
        assert not dialog.accept_button.isEnabled()
        dialog.memo.setPlainText("クリアすると開く")
        return dialog.accept_button.isEnabled()
    monkeypatch.setattr(flow_page.FlowPage, "run", lambda page, dialog: fill(dialog))
    assert window.flow.new_scene("Screen") == "Extra"
    data = window.project.model.scenes["Extra"].data
    assert (data["name"], data["memo"]) == ("おまけ", "クリアすると開く") and window.scenes.rows["Extra"].toolTip(0) == "ID: Extra\nクリアすると開く"


def test_menus(window):
    assert [action.text() for action in window.menuBar().actions()] == ["ファイル", "編集", "表示", "プレビュー", "ヘルプ"]
    assert window.save_action.text() == "プロジェクトを保存"
