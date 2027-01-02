"""説明（TIPS）のない部品とメニューがないことを、すべての画面で確かめる。"""

import os
import shutil

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("pytestqt")

from PySide6.QtCore import QPoint, QPointF
from PySide6.QtWidgets import (
    QAbstractButton, QAbstractItemView, QAbstractSlider, QAbstractSpinBox, QApplication, QComboBox, QLineEdit, QMenu, QMenuBar, QPlainTextEdit, QPushButton, QTabBar, QToolButton, QWidgetAction, QWidget)

from gui_sample import Silent
from scene_driver import Artist
from scene_flow_master.application import composing, library
from scene_flow_master.gui import desk, flow_page, prefab_page, problem_list, scene_page, start, tips
from scene_flow_master.gui.data_fields import ConstDialog
from scene_flow_master.gui.data_settings import RenameDialog, SelectionDialog
from scene_flow_master.gui.deploy_dialog import DeployDialog
from scene_flow_master.gui.guide_view import IconDialog
from scene_flow_master.gui.help import AboutDialog
from scene_flow_master.gui.import_dialog import ImportDialog
from scene_flow_master.gui.input_panel import PressDialog
from scene_flow_master.gui.record_dialogs import AutosaveDialog, HistoryDialog
from scene_flow_master.gui.scene_dialogs import WordsDialog, NameDialog, NoteDialog, PartDialog, SceneDialog, StateDialog, SuppressDialog
from scene_flow_master.gui.start import NewProject, Start
from scene_flow_master.gui.tween_panel import PresetDialog
from test_scene_page import SAMPLES, opened, sample

ACTIVE = QAbstractButton, QAbstractSpinBox, QLineEdit, QComboBox, QPlainTextEdit, QAbstractItemView
shop = sample("ForestShop")


@pytest.fixture(autouse=True)
def silent(monkeypatch):
    monkeypatch.setattr(desk.Audition, "make", Silent)


def inside(widget):
    """Qt が部品の内側に作るもの。"""
    parent = widget.parentWidget()
    return (widget.objectName().startswith("qt_") or isinstance(parent, (QAbstractSpinBox, QTabBar)) or isinstance(widget, QToolButton)
            or type(widget).__name__ in ("QTableCornerButton", "QHeaderView") or parent is not None and isinstance(parent.parentWidget(), QComboBox) and isinstance(widget, QAbstractItemView)
            or type(widget) is QAbstractButton)


def silent_parts(root):
    """説明のない部品。"""
    tips.attach(root)
    found = []
    for widget in (root, *root.findChildren(QWidget)):
        if isinstance(widget, ACTIVE) and not isinstance(widget, QMenu) and not inside(widget) and not tips.message(widget):
            text = widget.text() if isinstance(widget, (QAbstractButton, QLineEdit)) else ""
            found.append(f"{type(root).__name__}: {type(widget).__name__} {widget.objectName()} {text}")
    return found


def silent_entries(menu, path=""):
    """説明のないメニューの項目。入れ子の見出しと、選べない見出しは除く。"""
    menu.aboutToShow.emit()
    found = []
    for entry in menu.actions():
        name = f"{path}/{entry.text()}"
        if isinstance(entry, QWidgetAction):
            continue
        if entry.menu():
            found += silent_entries(entry.menu(), name)
        elif not entry.isSeparator() and entry.isEnabled() and not tips.action_message(entry):
            found.append(name)
    return found


def check(root):
    missing = silent_parts(root)
    # 使えないボタンのメニューは、開けないので除く
    menus = [button.menu() for button in root.findChildren(QPushButton) if button.menu() and button.isVisibleTo(root) and button.isEnabled()]
    menus += [action.menu() for bar in root.findChildren(QMenuBar) for action in bar.actions()]
    for menu in menus:
        missing += silent_entries(menu, type(root).__name__)
    return sorted(set(missing))


def test_flow_and_scene_pages(shop):
    window = shop.window
    missing = check(window)
    for id in shop.model.scenes:
        window.select(id)
        missing += check(window.flow)
    for item in window.flow.view.node_items.values():
        for row, port in enumerate(item.shape_data.ports):
            shop.press(item.id if hasattr(item, "id") else item.shape_data.id, (port.element, port.event), port.path)
            break
        missing += check(window.flow)
    for id in ("Title", "Setting", "Shop"):
        page = shop.open(id)
        missing += check(page)
        for element in composing.names(page.document):
            page.canvas.choose([element])
            missing += check(page)
    page = shop.open("ShopItem", True)
    missing += check(page)
    assert not missing, "\n".join(sorted(set(missing)))


def test_desks(shop):
    window = shop.window
    missing = []
    for id, item in shop.model.assets.data["assets"].items():
        window.assets.select(id)
        missing += check(window.assets)
    window.assets.select(*list(shop.model.assets.data["assets"])[:2])
    missing += check(window.assets)
    window.edit([dict(op="SetTweenPreset", id="Pop", values=dict(tweens={phase: [composing.new_tween(name) for name in ("position", "rotation", "scale", "opacity", "color")] for phase in ("enter", "exit")}))], "x")
    page = window.styles
    for id in page.styles:
        page.select(id)
        missing += check(page)
    page.select(None, "Pop")
    for index in range(5):
        page.preset_panel.pick((None, index))
        missing += check(page)
    window.tabs.setCurrentWidget(window.prefabs)
    missing += check(window.prefabs)
    window.edit([dict(op="SetInput", id="Map", values={})], "x")
    window.tabs.setCurrentWidget(window.common)
    for id in ("Submit", "Map"):
        window.common.inputs.select(id)
        missing += check(window.common)
    page = window.open_tests()
    for id in shop.model.tests:
        page.select(id)
        missing += check(page)
    window.play("Title")
    missing += check(window.preview)
    assert not missing, "\n".join(sorted(set(missing)))
    assert all(window.tabs.tabToolTip(index) for index in range(window.tabs.count()))


def test_dialogs(shop, tmp_path):
    window, project = shop.window, shop.window.project
    files = [str(path) for path in sorted((SAMPLES / "ForestShop/Assets").rglob("*")) if path.suffix in (".png", ".wav", ".ttf")]
    window.check_problems()
    made = [
        AboutDialog(window), IconDialog(window, project), DeployDialog(window), HistoryDialog(window), AutosaveDialog(window), ImportDialog(window, {}, files), PressDialog(window), desk.PlaceDialog(window, "x", [dict(scene="Title")]),
        WordsDialog(window, "x", "決定"), NameDialog(window, "x", "x", "A", []), StateDialog(window, "A", []), NoteDialog(window), PartDialog(window, project, "Title"), SceneDialog(window, project, "Screen"), SuppressDialog(window, "x", "Start"),
        SuppressDialog(window, "x", None, "y"), PresetDialog(window, [], "A"), NewProject(window, tmp_path), Start([str(project.root)], window),
        SelectionDialog(window, project.model), RenameDialog(window, "shop.goods", ["shop.goods"]), ConstDialog(window, 1, {"Integer", "Text"})]
    missing = []
    for dialog in made:
        dialog.show()
        QApplication.processEvents()
        missing += check(dialog)
        dialog.hide()
    known = {type(dialog) for dialog in made}
    everyone = set()
    waiting = [tips.Dialog]
    while waiting:
        for kind in waiting.pop().__subclasses__():
            waiting.append(kind)
            everyone.add(kind)
    # 中身のない親だけを除き、作り忘れた画面がないことを確かめる
    assert {kind.__name__ for kind in everyone - known} == {"Asking", "_Records"}
    assert not missing, "\n".join(sorted(set(missing)))


def test_context_menus(shop, monkeypatch):
    window, seen = shop.window, []

    def look(menu, *_):
        assert menu.actions()
        seen.append(len(menu.actions()))
        missing.extend(silent_entries(menu, menu.actions()[0].text()))
    missing = []
    # 実際には開かず、項目だけを確かめる
    quiet = type("Quiet", (QMenu,), dict(exec=look, popup=look))
    for module in (flow_page, prefab_page, scene_page, problem_list, start):
        monkeypatch.setattr(module, "QMenu", quiet)
    monkeypatch.setattr(window, "hold", lambda run: run())
    flow = window.flow
    window.edit([dict(op="SetFlowView", values=dict(notes=[dict(text="メモ", position=[0, 0], size=[200, 80])]))], "x")
    for item in [None, *flow.view.scene().items()]:
        if item is None or type(item).__name__ in ("NodeItem", "EdgeItem", "NoteItem", "ContainerItem"):
            flow.show_menu(item, QPointF(0, 0))
    window.edit([dict(op="CreateSceneGroup", id="Early", kind="Screen")], "x")
    for item in (*flow.list.groups.values(), flow.list.folders["Early"], flow.list.rows["Title"]):
        flow.show_list_menu(flow.list.visualItemRect(item).center())
    window.tabs.setCurrentWidget(window.prefabs)
    window.prefabs.show_menu(window.prefabs.list.visualItemRect(window.prefabs.list.item(0)).center())
    type(flow).pick(flow, "見出し", ["一", "二"])
    window.check_problems()
    flow.problems.list.setCurrentRow(0)
    flow.problems.show_menu(flow.problems.list.visualItemRect(flow.problems.list.item(0)).center())
    page = shop.open("Title")
    page.canvas.choose(["Start"])
    page.show_menu(page.canvas.to_scene(shop.middle("Start")), QPoint(0, 0))
    page.show_menu(None, QPoint(0, 0))
    chooser = Start([str(window.project.root)], window)
    missing += silent_entries(chooser.menu(chooser.rows.item(0)), "Start")
    assert len(seen) > 10 and not missing, "\n".join(sorted(set(missing)))
