"""選択画面、新規作成、主画面、AI の作業中の表示、外の変更、レジストリと利用者のフォルダ。"""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("pytestqt")

from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QEnterEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QPushButton

from gui_sample import LEFT, Clock, Pad, Silent
from sample import build, tree
from scene_flow_master.adapters import settings, work
from scene_flow_master.adapters.project import project_file
from scene_flow_master.application import saving, viewing
from scene_flow_master.cli import execute
from scene_flow_master.gui import preview, qt_dialogs, start, theme, tips
from scene_flow_master.gui import window as window_module
from scene_flow_master.gui.tips import Tips
from scene_flow_master.gui.window import Window
from scene_flow_master.system_folder import system_folder

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def window(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr(window_module, "PreviewWindow", lambda parent: preview.PreviewWindow(parent, audio=Silent, clock=Clock(), pad=Pad()))
    found = Window()
    qtbot.addWidget(found)
    found.asked = []
    monkeypatch.setattr(found, "ask", lambda *args: found.asked.append(args) or 0)
    found.show()
    found.open_project(build(tmp_path / "Game"))
    yield found
    found.close()


def begin(root, text="配置を直しています"):
    """別のプロセスで、AI の作業を始める。"""
    return subprocess.Popen([sys.executable, "-m", "scene_flow_master", "work", "begin", text, "--project", str(root), "--json"],
                            stdout=subprocess.PIPE, env=os.environ)


def edit(root, *operations):
    return execute(["apply", "--input", str(write(root, operations)), "--project", str(root)])


def write(root, operations):
    file = root.parent / "Operations.json"
    file.write_text(json.dumps(dict(type="Operations", formatVersion=1, operations=operations)), "utf-8")
    return file


# ---- 選択と新規作成

def test_recent_list(qtbot, tmp_path):
    good, gone = build(tmp_path / "Good"), build(tmp_path / "Gone")
    broken = build(tmp_path / "Broken")
    (broken / "Game.sfm.json").write_text("{")
    for root in (good, gone, broken):
        settings.remember(root)
    shutil.rmtree(gone)
    assert start.existing() == [str(good)] == settings.recent()
    dialog = start.Start(start.existing())
    qtbot.addWidget(dialog)
    dialog.show()
    row = dialog.rows.item(0)
    assert row.data(start.PARTS)[0] == "試験" and dialog.path == str(good) and dialog.open_button.isEnabled()
    dialog.remove(str(good))
    assert settings.recent() == [] and not dialog.open_button.isEnabled() and (good / "Game.sfm.json").exists()


@pytest.fixture
def maker(qtbot, tmp_path):
    dialog = start.NewProject(None, tmp_path)
    qtbot.addWidget(dialog)
    dialog.show()
    return dialog


def test_new_fixed_project(maker, tmp_path):
    assert not maker.accept_button.isEnabled()
    maker.name.setText("森のお店")
    maker.folder.setText("con")
    assert "使えません" in maker.notice.text()
    maker.folder.setText("Forest")
    assert maker.accept_button.isEnabled() and not maker.low_row.isVisible() and not maker.size_row.isVisible()
    maker.finish()
    project = saving.load(Path(maker.path))
    data = project.model.project.data
    assert maker.path == str(tmp_path / "Forest") and project_file(maker.path) == "Forest.sfm.json"
    assert (data["name"], data["startScreen"], data["resolution"]["mode"], data["resolution"]["size"]) == ("森のお店", "Title", "Fixed", [384, 216])
    assert "snap" not in data and list(project.model.scenes) == ["Title"]
    assert (tmp_path / "Forest/Assets/Fonts/PixelMplus12-Regular.ttf").is_file()
    assert execute(["validate", "--project", maker.path])["data"]["errorCount"] == 0


def test_new_variable_project(maker, tmp_path):
    maker.name.setText("道具")
    maker.folder.setText("Tool")
    maker.variable.setChecked(True)
    assert maker.sizes.currentText() == "1600 × 900" and maker.low_row.isVisible()
    maker.sizes.setCurrentIndex(maker.sizes.count() - 1)
    maker.check()
    assert maker.size_row.isVisible()
    maker.width_box.setValue(1000)
    maker.height_box.setValue(700)
    maker.low_width.setValue(1200)
    assert "最小の広さ" in maker.notice.text() and not maker.accept_button.isEnabled()
    maker.low_width.setValue(800)
    maker.low_height.setValue(600)
    maker.finish()
    resolution = saving.load(Path(maker.path)).model.project.data["resolution"]
    assert resolution == dict(mode="Variable", size=[1000, 700], minSize=[800, 600])
    maker.folder.setText("Tool ")
    assert not maker.accept_button.isEnabled()


def test_begin_shows_reason_and_opens_file(window, tmp_path, monkeypatch):
    notices = []
    monkeypatch.setattr(start, "choose", lambda parent=None, notice="", **more: notices.append(notice))
    assert not start.begin(window, str(tmp_path / "Nothing")) and "見つかりません" in notices[0]
    other = build(tmp_path / "Other")
    assert start.begin(window, str(other / "Game.sfm.json")) and window.project.root == other


# ---- 主画面

def test_scene_list_and_preview(window):
    rows = window.scenes.rows
    assert rows["Title"].text(0) == "タイトル" and "開始" in rows["Title"].toolTip(0) and len(rows) == 5
    assert "試験" in window.windowTitle()
    window.open_scene("Title")
    page = window.tabs.currentWidget()
    assert page.canvas.front.frame.width() == 384 and window.selected() == "Title"
    window.close_tab(5)
    assert window.tabs.count() == 5
    window.select("Confirm")
    window.preview_scene()
    assert window.preview.isVisible() and window.preview.starts.currentData() == "Confirm" and window.preview.behind.isVisible()
    window.preview_start()
    assert window.preview.starts.currentData() == "Title" and not window.preview.behind.isVisible()
    window.locate("Shop", "")
    assert window.selected() == "Shop"


def test_play_here_needs_a_scene(window):
    """シーンを選んでいないときは、「ここからプレビュー」を押せない。"""
    flow, page = window.flow, window.flow.view

    def state():
        assert window.scene_action.isEnabled() == flow.play_here_button.isEnabled()
        return flow.play_here_button.isEnabled()
    page.choose()
    assert not state() and "選ぶと" in flow.play_here_button.toolTip()
    window.select("Shop")
    assert state()
    page.choose(["Shop", "Title"])
    assert not state()
    window.scenes.setCurrentItem(window.scenes.rows["Title"])
    assert state()
    window.scenes.setCurrentItem(window.scenes.groups["Screen"])
    assert state() == bool(window.selected())
    # シーン編集のタブでは、そのシーンから再生できる
    page.choose()
    assert not state()
    window.open_scene("Title")
    assert window.scene_action.isEnabled()
    window.tabs.setCurrentIndex(0)
    assert not window.scene_action.isEnabled()


def test_theme(window):
    window.set_theme(theme.LIGHT)
    assert theme.current == theme.LIGHT == settings.theme() and "#E9EDF2" in window.styleSheet()
    window.set_theme(theme.DARK)
    assert "#141922" in window.preview.styleSheet()
    window.set_theme(None)


def entries(window):
    menu = next(action.menu() for action in window.menuBar().actions() if action.text() == "表示")
    return {action.text(): action for action in menu.actions() if action.text()}


def test_view_menu_theme(window):
    found = entries(window)
    assert list(found) == ["ライトモード", "ダークモード", "TIPS を表示"]
    # 選ぶまでは Windows に従い、今の配色に印を付ける
    assert settings.theme() is None and found["ライトモード"].isChecked() == (theme.current == theme.LIGHT)
    for name, other, wanted in (("ライトモード", "ダークモード", theme.LIGHT), ("ダークモード", "ライトモード", theme.DARK)):
        found[name].trigger()
        assert theme.current == settings.theme() == wanted and found[name].isChecked() and not found[other].isChecked()
        assert window.styleSheet() == window.preview.styleSheet() == theme.style()
    window.set_theme(None)


def test_view_menu_tips(window, qtbot):
    action, box, button = entries(window)["TIPS を表示"], window.tips_box, window.flow.findChildren(QPushButton)[0]

    def shown():
        point = QPointF(2, 2)
        QApplication.sendEvent(button, QEnterEvent(point, point, point))
        found = Tips.shared().label is not None and Tips.shared().label.isVisible()
        QApplication.sendEvent(button, QEvent(QEvent.Type.Leave))
        return found
    window.activateWindow()
    qtbot.waitUntil(tips.active)
    assert action.isChecked() and box.isChecked() and shown()
    try:
        for switch, wanted in ((action.trigger, False), (box.click, True), (box.click, False), (action.trigger, True)):
            switch()
            assert action.isChecked() == box.isChecked() == settings.tips() == shown() == wanted
    finally:
        Tips.set_enabled(True)


def test_outside_change_reads_only_changed_scenes(window):
    root, before = window.project.root, window.project.model.scenes
    window.preview_start()
    window.check_outside()
    assert not window.news.isVisible()
    window.select("Shop")
    assert edit(root, dict(op="SetScene", id="Title", values=dict(name="新しい名前")))["success"]
    window.check_outside()
    after = window.project.model.scenes
    assert after["Title"] is not before["Title"] and after["Shop"] is before["Shop"] and window.selected() == "Shop"
    assert "変わったシーン: Title" in window.news_text.text() and window.preview.notice.isVisible()
    window.select("Title")
    assert window.scenes.currentItem().text(0) == "新しい名前"


def test_broken_outside_change_keeps_content(window):
    root, before = window.project.root, window.project
    path = root / "Scenes/Screens/Title.json"
    good = path.read_bytes()
    path.write_text("{ 壊れた", "utf-8")
    window.check_outside()
    assert window.project is before and "読み直せません" in window.news_text.text()
    path.write_bytes(good)
    window.check_outside()
    assert window.project is before and not window.news.isVisible()


def test_interrupted_save_is_recovered(tmp_path):
    root = build(tmp_path / "Game")
    before, phases = tree(root), []
    saving.apply(build(tmp_path / "Other"), json.dumps(dict(type="Operations", formatVersion=1, operations=[
        dict(op="SetScene", id="Title", values=dict(name="変更後"))])).encode(), [], checkpoint=phases.append)
    names = list(dict.fromkeys(phases))
    middle = names[len(names) // 2]
    code = ("import os, sys, json; from scene_flow_master.application import saving\n"
            f"def halt(phase):\n    if phase == {middle!r}: os._exit(9)\n"
            "saving.apply(__import__('pathlib').Path(sys.argv[1]), json.dumps(dict(type='Operations', formatVersion=1, operations=["
            "dict(op='SetScene', id='Title', values=dict(name='変更後')), dict(op='SetScene', id='Shop', values=dict(name='変更後'))])).encode(), [], checkpoint=halt)")
    assert subprocess.run([sys.executable, "-c", code, str(root)]).returncode == 9
    names = {scene.data["name"] for id, scene in viewing.open_project(root).model.scenes.items() if id in ("Title", "Shop")}
    assert names == {"変更後"} or tree(root) == before


# ---- AI の作業中

def test_work_stops_and_resumes(window, qtbot):
    root, curtain = window.project.root, window.work_lock.curtain
    window.preview_start()
    process = begin(root)
    qtbot.waitUntil(lambda: curtain.isVisible(), timeout=20000)
    qtbot.waitUntil(lambda: process.poll() is not None, timeout=20000)
    assert json.loads(process.communicate()[0])["success"] and not window.preview.isVisible()
    assert curtain.text.text() == "配置を直しています" and "経過" in curtain.detail.text() and curtain.size() == window.size()
    before = window.selected()
    QTest.keyClick(window.scenes, Qt.Key.Key_Down)
    QTest.mouseClick(window.flow.play_button, LEFT)
    assert window.selected() == before and not window.preview.isVisible()
    assert edit(root, dict(op="SetScene", id="Shop", values=dict(name="AI の店")))["success"]
    window.check_outside()
    assert window.project.model.scenes["Shop"].data["name"] != "AI の店"  # 作業の途中の内容は読まない
    assert execute(["work", "end", "--project", str(root)])["success"]
    qtbot.waitUntil(lambda: not curtain.isVisible(), timeout=5000)
    assert window.project.model.scenes["Shop"].data["name"] == "AI の店"
    assert "AI の作業が終わりました" in window.news_text.text() and "変わったシーン: Shop" in window.news_text.text()


def test_forced_release(window, qtbot):
    root, curtain = window.project.root, window.work_lock.curtain
    process = begin(root)
    qtbot.waitUntil(lambda: curtain.isVisible() and process.poll() is not None, timeout=20000)
    QTest.mouseClick(curtain.ask, LEFT)
    assert "解除しますか" in curtain.detail.text()
    QTest.mouseClick(curtain.cancel, LEFT)
    assert curtain.isVisible()
    QTest.mouseClick(curtain.ask, LEFT)
    QTest.mouseClick(curtain.accept, LEFT)
    assert not curtain.isVisible() and work.read(root).state == work.RELEASED
    code = "import sys; from scene_flow_master.cli import run; sys.exit(run(sys.argv[1:]))"
    done = subprocess.run([sys.executable, "-c", code, "apply", "--input", str(write(root, [dict(op="SetScene", id="Shop", values=dict(name="x"))])),
                           "--project", str(root), "--json"], capture_output=True)
    assert json.loads(done.stdout)["errors"][0]["code"] == "SESSION_LOCKED"


def test_opened_while_working(window, tmp_path):
    root = build(tmp_path / "Busy")
    assert execute(["work", "begin", "作業", "--project", str(root)])["success"]
    window.open_project(root)
    assert window.work_lock.curtain.isVisible()
    window.close()
    assert work.status(root)["screenOpen"] is False


# ---- 残す情報

def registry():
    """このツールと Qt が書く可能性のある、レジストリの内容。"""
    return {key: qt_dialogs.read_registry(key) for key in ("Software\\QtProject", "Software\\SceneFlowMaster", "Software\\Python", "Software\\pythonw", "Software\\python")}


def test_file_dialog_leaves_nothing(qtbot, tmp_path, monkeypatch):
    before = registry()
    monkeypatch.setattr(QFileDialog, "exec", lambda self: self.selectFile(str(tmp_path)) or 1)
    assert start.FileDialog.getExistingDirectory(None, "", str(tmp_path)) and registry() == before
    assert (system_folder() / "Dialogs.ini").is_file()


def test_settings_stay_in_the_tool(window):
    before = registry()
    window.preview_start()
    window.preview.sound.setChecked(False)
    window.close()
    assert registry() == before and {path.name for path in system_folder().iterdir()} <= {"Settings.json", "working", "Dialogs.ini", "temp"}
    data = json.loads((system_folder() / "Settings.json").read_bytes())
    assert data["recentProjects"] == [str(window.project.root)] and data["previewSound"] is False and "window" in data


def test_gui_check():
    done = subprocess.run([sys.executable, "-m", "scene_flow_master.gui", "--check"], capture_output=True, cwd=ROOT)
    assert done.returncode == 0 and not done.stderr


def test_starts_and_opens_project(tmp_path):
    """入口から起動し、渡したプロジェクトを開いて、終えられる。"""
    root = build(tmp_path / "Game")
    code = ("import sys; from PySide6.QtCore import QTimer; from PySide6.QtWidgets import QApplication; from scene_flow_master import bootstrap\n"
            "run = QApplication.exec\n"
            "QApplication.exec = lambda app: (QTimer.singleShot(200, lambda: (print("
            "[w.windowTitle() for w in app.topLevelWidgets() if w.isVisible()]), app.closeAllWindows())), run())[1]\n"
            "sys.argv = ['gui', sys.argv[1]]; sys.exit(bootstrap.gui_main())")
    done = subprocess.run([sys.executable, "-c", code, str(root)], capture_output=True, timeout=60, env=os.environ | dict(PYTHONUTF8="1"))
    assert done.returncode == 0 and "試験" in done.stdout.decode(), done.stderr.decode()
    assert settings.recent() == [str(root)] and not work.status(root)["screenOpen"]
