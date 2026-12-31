"""シーンの一覧。種類ごとの折り畳み、並べ替え、説明、作るときの説明の入力。"""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("pytestqt")

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu, QStyle, QStyleOptionSlider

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
    # 開始スクリーンだけに、印を付ける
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
    scenes.drop((None, 1))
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


@pytest.fixture
def menu(window, monkeypatch):
    """項目を右クリックして、出たメニューの {文: 項目} を返す。"""
    shown = []
    monkeypatch.setattr(QMenu, "popup", lambda menu, *_: shown.append(menu))

    def press(item):
        shown.clear()
        point = window.scenes.visualItemRect(item).center()
        QTest.mouseClick(window.scenes.viewport(), Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, point)
        window.scenes.customContextMenuRequested.emit(point)
        return {entry.text(): entry for entry in shown[-1].actions() if not entry.isSeparator()}
    return press


def test_scene_menu(window, menu, monkeypatch):
    page, scenes = window.flow, window.scenes
    first = menu(scenes.rows["Title"])
    assert not first["開始スクリーンに設定する"].isEnabled()
    found = menu(scenes.rows["Alpha"])
    assert window.flow.view.chosen_nodes == {"Alpha"}
    assert list(found) == ["開く", "ここからプレビュー", "開始スクリーンに設定する", "名前を変更", "名前と説明を設定…", "ID を変える…", "複製…", "使っている場所…", "グループに移す", "削除…"]
    found["開始スクリーンに設定する"].trigger()
    assert window.project.model.project.data["startScreen"] == "Alpha"
    assert "開始スクリーンに設定する" not in menu(scenes.rows["Confirm"])

    def answer(dialog):
        dialog.name.setText("甲")
        dialog.memo.setPlainText("説明文")
        return True
    monkeypatch.setattr(page, "run", answer)
    many = len(window.session.undo_stack)
    menu(scenes.rows["Alpha"])["名前と説明を設定…"].trigger()
    data = window.project.model.scenes["Alpha"].data
    assert (data["name"], data["memo"]) == ("甲", "説明文") and scenes.rows["Alpha"].text(0) == "甲" and len(window.session.undo_stack) == many + 1
    # 変えなければ、履歴を増やさない
    menu(scenes.rows["Alpha"])["名前と説明を設定…"].trigger()
    assert len(window.session.undo_stack) == many + 1
    monkeypatch.setattr(page, "run", lambda dialog: dialog.line.setText("Copy") or True)
    menu(scenes.rows["Alpha"])["複製…"].trigger()
    assert "Copy" in scenes.rows


def test_delete_asks_first(window, menu):
    scenes = window.scenes
    window.asked.clear()
    window.replies[:] = [1]
    menu(scenes.rows["Beta"])["削除…"].trigger()
    assert "Beta" in scenes.rows and window.asked[0][2] == ["削除する", "キャンセル"] and "Beta" in window.asked[0][1]
    window.replies[:] = [0]
    menu(scenes.rows["Beta"])["削除…"].trigger()
    assert "Beta" not in scenes.rows
    window.undo()
    assert "Beta" in scenes.rows
    # 参照されているものは、消さずに理由を示す
    window.asked.clear()
    window.replies[:] = [0]
    menu(scenes.rows["Shop"])["削除…"].trigger()
    assert "Shop" in scenes.rows and len(window.asked) == 2 and window.asked[1][0] == "できませんでした"


@pytest.mark.parametrize("kind, label", [("Screen", "スクリーン"), ("Layout", "レイアウト"), ("Dialog", "ダイアログ")])
def test_group_menu(window, menu, monkeypatch, kind, label):
    group = window.scenes.groups[kind]
    found = menu(group)
    assert list(found) == [f"{label}を追加…", "グループを追加", "展開", "折畳", "グループをすべて展開", "グループをすべて折畳"] and not found["展開"].isEnabled()
    found["折畳"].trigger()
    assert not group.isExpanded() and settings.shut_groups([kind]) == {kind}
    found = menu(group)
    assert not found["折畳"].isEnabled()
    found["展開"].trigger()
    assert group.isExpanded() and not settings.shut_groups([kind])
    monkeypatch.setattr(window.flow, "run", lambda dialog: dialog.line.setText("Fresh") or True)
    menu(group)[f"{label}を追加…"].trigger()
    assert window.project.model.scenes["Fresh"].kind == kind


@pytest.mark.parametrize("more", [1, 3, 40])
def test_scroll_bar_follows_drag(window, qtbot, more):
    """少しだけあふれているときも、つまみをドラッグすると、端まで動く。"""
    scenes, bar = window.scenes, window.scenes.verticalScrollBar()
    window.resize(1300, 800)
    window.show()
    window.tabs.setCurrentIndex(0)
    QTest.qWait(50)

    def add(names):
        window.edit([dict(op="CreateScene", kind="Screen", id=name, values={}) for name in names], "x")
        QTest.qWait(10)
    count = 0
    while bar.maximum() == 0 and count < 60:
        add([f"S{count}"])
        count += 1
    if more > 1:
        add([f"M{index}" for index in range(more - 1)])
    # つまみは、並べ直しが済んでから現れる
    qtbot.waitUntil(lambda: bar.isVisible() and bar.maximum() > 0)
    bar.setValue(0)
    option = QStyleOptionSlider()
    bar.initStyleOption(option)
    thumb = bar.style().subControlRect(QStyle.ComplexControl.CC_ScrollBar, option, QStyle.SubControl.SC_ScrollBarSlider, bar)
    QTest.mousePress(bar, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, thumb.center())
    left = bar.height() - thumb.height()
    QTest.mouseMove(bar, thumb.center() + QPoint(0, left // 2))
    assert 0 < bar.value() < bar.maximum()
    QTest.mouseMove(bar, thumb.center() + QPoint(0, left))
    assert bar.value() == bar.maximum()
    QTest.mouseMove(bar, thumb.center())
    assert bar.value() == 0
    QTest.mouseRelease(bar, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, thumb.center())
