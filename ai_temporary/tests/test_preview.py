"""プレビューのウィンドウ。simulate との一致、3 種の入力、描画、大きさ、音、分岐、文字の入力。"""

import ctypes
from decimal import Decimal
import json
import os
from pathlib import Path
import sys
import time

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("pytestqt")

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest

from gui_sample import FOREST, LEFT, NONE, TASKS, WAIT, Clock, Driver, Pad, Silent, press
from sample import build, button, go
from scene_flow_master.adapters import images, settings
from scene_flow_master.application import saving, simulating
from scene_flow_master.core.player import Player
from scene_flow_master.gui import gamepad
from scene_flow_master.gui.compositor import Compositor
from scene_flow_master.gui.preview import PreviewWindow

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import make_state_shop  # noqa: E402

SAMPLES = Path(__file__).resolve().parents[2] / "Samples"


@pytest.fixture
def preview(qtbot):
    clock, pad = Clock(), Pad()
    window = PreviewWindow(audio=Silent, clock=clock, pad=pad)
    qtbot.addWidget(window)
    window.driver = Driver(window, clock, pad)

    def start(root, scene=None, state=None):
        project = saving.load(root) if isinstance(root, Path) else root
        window.open(project, scene, state)
        window.timer.stop()  # 時間は、試験が進める
        QTest.qWaitForWindowActive(window)
        return window.playback.player
    window.start = start
    yield window
    window.close()


def without_time(items):
    return [{key: value for key, value in item.items() if key != "time"} for item in items]


# ---- simulate と同じ進行

@pytest.mark.parametrize("name, steps", [("ForestShop", FOREST), ("TaskBoard", TASKS)])
@pytest.mark.parametrize("device", ["mouse", "keys", "buttons"])
def test_samples_to_the_end(preview, name, steps, device):
    """見本を最後まで操作し、手順ごとのシーン、履歴、位置、動作、音が、simulate と一致する。"""
    steps, project = steps["Mouse" if device == "mouse" else "Console"], saving.load(SAMPLES / name)
    if device == "buttons":
        steps = [step | dict(device="Gamepad") if step["do"] == "Input" else step for step in steps]
    expected = simulating.run(project, json.loads(json.dumps(dict(steps=steps))))["steps"]
    preview.start(project)
    preview.driver.device = device if device != "mouse" else "keys"
    sounds = logs = 0
    for number, (step, wanted) in enumerate(zip(steps, expected)):
        preview.driver.perform(step)
        player = preview.playback.player
        if step["do"] == "Expect":
            continue
        found = simulating.state(player)
        assert found == {key: wanted[key] for key in found}, (number, step)
        assert without_time(player.log[logs:]) == without_time(wanted["actions"]), (number, step)
        assert without_time(player.sounds[sounds:]) == without_time(wanted["sounds"]), (number, step)
        sounds, logs = len(player.sounds), len(player.log)
    assert player.ended and not preview.playback.error and preview.canvas.message.startswith("終了")


# ---- 描画

def pixels(image):
    image = image.convertToFormat(QImage.Format.Format_RGBA8888)
    return np.frombuffer(image.constBits(), np.uint8).reshape(image.height(), image.width(), 4).astype(int)


@pytest.mark.parametrize("name", ["ForestShop", "TaskBoard"])
def test_same_picture_as_pillow(name):
    """Qt で重ねた画像が、CLI の画像と同じになる。Tween の途中では、縁の差だけを認める。"""
    project = saving.load(SAMPLES / name)
    painter, area = images.painter(project), project.model.project.data["resolution"]["size"]
    compositor = Compositor(painter.smooth)
    for scene, document in project.model.scenes.items():
        player = Player(project.model, area, painter.fonts, scene, None if document.kind == "Screen" else project.model.project.data["startScreen"])
        for amount in (0, 60, 60, 60, 700):
            player.advance(amount)
            items = list(player.items(painter))
            compositor.draw(tuple(area), items)
            moving = any(abs(value - wanted) > 1e-6 for item in items for value, wanted in zip(item[1][:4], (1, 0, 0, 1)))
            gap = np.abs(pixels(compositor.frame) - np.asarray(painter.image(tuple(area), items)).astype(int)).max(axis=2)
            assert (gap > (32 if moving else 3)).mean() < (0.02 if moving else 0.0001), (scene, player.now)


def test_nothing_is_drawn_again_while_still(preview):
    preview.start(SAMPLES / "ForestShop", "Shop")
    preview.driver.wait(2)
    assert not preview.playback.draw()
    preview.driver.perform(press("Down")[0])
    preview.driver.perform(press("Down")[0])
    assert not preview.playback.draw()  # tick か操作の中で、すでに描いている


def test_speed_of_drawing(preview):
    """1600×900 で、画面の全体が動く間も、1 コマを 60 分の 1 秒より短く描く。"""
    preview.start(SAMPLES / "TaskBoard")
    preview.width_box.setValue(1600)
    preview.height_box.setValue(900)
    preview.resize(1980, 1000)
    preview.driver.wait(1)
    assert preview.playback.player.area == (1600, 900)
    preview.driver.perform(dict(do="RuntimeEvent", name="Loaded"))
    spent = []
    for round_ in range(3):
        for _ in range(30):
            started = time.perf_counter()
            preview.clock.now += 1 / 60
            preview.tick()
            preview.canvas.repaint()
            spent.append(time.perf_counter() - started)
        preview.driver.perform(dict(do="Click", element="New" if round_ == 0 else "NavPreference" if round_ == 1 else "NavTasks"))
    spent.sort()
    assert spent[len(spent) // 2] < 1 / 60, spent[len(spent) // 2]


# ---- 大きさ

def test_zoom_follows_the_window(preview):
    preview.start(SAMPLES / "ForestShop")
    model = preview.zooms.model()
    preview.canvas.setFixedSize(384 * 3 + 10, 216 * 3 + 10)
    QTest.qWait(1)
    assert [model.item(i).isEnabled() for i in range(5)] == [True, True, True, True, False] and "収まりません" in preview.zooms.itemData(4, Qt.ItemDataRole.ToolTipRole)
    preview.zooms.setCurrentIndex(3)
    preview._choose_zoom()
    assert preview.canvas.zoom == 3 == settings.zoom() and preview.canvas.viewport().width() == 384 * 3
    preview.canvas.setFixedSize(384 * 2, 216 * 2)
    QTest.qWait(1)
    assert (preview.canvas.zoom, preview.zooms.currentText()) == (2, "2 倍")
    preview.canvas.setFixedSize(300, 200)
    QTest.qWait(1)
    assert (preview.canvas.zoom, preview.zooms.currentText()) == (0, "全体") and preview.canvas.viewport().width() == 300
    preview.canvas.setFixedSize(384 * 3, 216 * 3)
    QTest.qWait(1)
    assert preview.canvas.zoom == 3
    assert not preview.width_box.isVisible() and not preview.match.isVisible()


def test_variable_size(preview):
    player = preview.start(SAMPLES / "TaskBoard")
    assert preview.width_box.isVisible() and player.area == (1280, 720)
    preview.width_box.setValue(10)
    assert player.area == (960, 720)
    preview.match.setChecked(True)
    preview.canvas.setFixedSize(1300, 640)
    QTest.qWait(1)
    assert player.area == (1300, 640) == (preview.width_box.value(), preview.height_box.value()) and not preview.width_box.isEnabled()
    preview.canvas.setFixedSize(500, 640)
    QTest.qWait(1)
    assert player.area == (960, 640)
    preview.match.setChecked(False)
    assert player.area == (960, 640)
    preview.restart()
    assert preview.playback.player.area == (960, 640)


# ---- 入力

def test_mouse_places_match_pixels(preview):
    preview.start(SAMPLES / "ForestShop")
    view = preview.canvas.viewport()
    assert preview.canvas.point(view.topLeft()) == (0, 216) and preview.canvas.point(view.bottomRight()) is None
    outside = QPoint(int(view.center().x()), int(view.top()) - 5)
    preview.driver.wait(1)
    QTest.mouseClick(preview.canvas, LEFT, NONE, outside)
    assert preview.playback.player.pressed is None and preview.canvas.point(outside, True)[1] > 216


def test_touch_does_not_hover(preview):
    player = preview.start(SAMPLES / "ForestShop")
    preview.driver.wait(1)
    preview.touch.setChecked(True)
    point = preview.driver.place(preview.driver.center(dict(element="Setting")))
    QTest.mouseMove(preview.canvas, point)
    assert player.hover() is None and player.position[1] == "Start"
    QTest.mouseClick(preview.canvas, LEFT, NONE, point)
    preview.driver.wait(2)
    assert player.screen.id == "Setting" and player.mode == "Touch"


def test_keys_repeat_and_are_released(preview):
    """押し続けの繰り返しは、OS ではなく進行の側で行う。ほかへ移ったら、離したことにする。"""
    player = preview.start(SAMPLES / "ForestShop")
    preview.driver.wait(1)
    QTest.keyClick(preview.canvas, Qt.Key.Key_Down)
    QTest.keyPress(preview.canvas, Qt.Key.Key_S)
    assert player.position[1] == "Continue" and player.held
    preview.driver.wait(0.45)
    assert player.position[1] == "Setting"
    preview.starts.setFocus()
    assert player.held is None and not preview.canvas.keys


def test_modes_hide_the_mouse_cursor(preview):
    """マウスカーソルは、コンソール操作と左スティックで隠し、マウスを動かすと戻す。わずかな揺れでは戻さない。"""
    player, canvas = preview.start(SAMPLES / "ForestShop"), preview.canvas
    preview.driver.wait(1)
    shown = lambda: canvas.cursor().shape() != Qt.CursorShape.BlankCursor
    point = preview.driver.place((10, 200))
    QTest.mouseMove(canvas, point)
    preview.tick()
    assert player.mode == "MousePointer" and shown()
    QTest.keyClick(canvas, Qt.Key.Key_Down)
    assert player.mode == "KeyboardConsole" and not shown()
    preview.pad.down.add("DPadDown")
    preview.driver.wait(0.05)
    assert player.mode == "GamepadConsole" and not shown() and preview.fields["入力モード"].text() == "ゲームパッド"
    preview.pad.down.clear()
    preview.pad.sticks = (1.0, 0.0), (0.0, 0.0)
    preview.driver.wait(0.05)
    before = player.mouse
    preview.driver.wait(0.1)
    assert player.mode == "GamepadPointer" and not shown() and player.mouse[0] > before[0]
    preview.pad.sticks = (0.0, 0.0), (0.0, 0.0)
    preview.driver.wait(0.05)
    QTest.mouseMove(canvas, point + QPoint(1, 1))
    preview.tick()
    assert player.mode == "GamepadPointer"
    QTest.mouseMove(canvas, point + QPoint(20, 0))
    preview.tick()
    assert player.mode == "MousePointer" and shown()


def test_right_button_is_cancel(preview):
    player = preview.start(SAMPLES / "ForestShop")
    preview.driver.wait(1)
    preview.driver.perform(dict(do="Click", element="Setting"))
    preview.driver.wait(2)
    assert player.screen.id == "Setting"
    QTest.mouseClick(preview.canvas, Qt.MouseButton.RightButton, NONE, preview.driver.place((200, 200)))
    preview.driver.wait(2)
    assert player.screen.id == "Title" and player.mode == "MousePointer"


def test_wheel(preview):
    player = preview.start(SAMPLES / "ForestShop", "Shop", state="GoodsList")
    preview.driver.wait(1)
    point = preview.driver.center(dict(element="Goods"))
    preview._wheeled(point, 0.0, 21.6)
    assert next(iter(player.screen.scroll.values()))[1] == pytest.approx(21.6)
    preview._wheeled(point, 0.0, -100.0)
    assert next(iter(player.screen.scroll.values()))[1] == 0


class Library:
    """XInput の代わり。"""

    def __init__(self):
        self.pads, self.asked = {}, []

    def XInputGetState(self, index, pointer):
        self.asked.append(index)
        if index not in self.pads:
            return 1167
        target = ctypes.cast(pointer, ctypes.POINTER(gamepad._State)).contents.pad
        for key, value in self.pads[index].items():
            setattr(target, key, value)
        return 0


def test_gamepad_names():
    library, clock = Library(), Clock()
    pad = gamepad.Gamepad(library, clock)
    assert pad.read() == set() and not pad.connected and library.asked == [0, 1, 2, 3]
    library.pads[1] = dict(buttons=0x1000 | 0x1 | 0x100)
    assert pad.read() == set() and library.asked == [0, 1, 2, 3]  # 間を空けて調べ直す
    clock.now += 3
    assert pad.read() == {"South", "DPadUp", "LeftShoulder"} and pad.connected
    library.pads[1] = dict(left_x=-32767, right_y=16384, right_trigger=120)
    assert pad.read() == {"RightTrigger"} and pad.sticks[0] == (-1, 0) and pad.sticks[1] == (0, pytest.approx(0.5, abs=0.001))
    library.pads[1] = dict(right_trigger=80)
    assert pad.read() == {"RightTrigger"} and pad.sticks == ((0, 0), (0, 0))  # 離したとみなすのは、もっと戻したとき
    library.pads[1] = dict(right_trigger=50)
    assert pad.read() == set()
    del library.pads[1]
    assert pad.read() == set() and not pad.connected


def test_gamepad_names_are_in_the_format():
    inputs = json.loads((SAMPLES.parent / "scene_flow_master/schema/SceneFlowProject.schema.json").read_text("utf-8"))
    text = json.dumps(inputs)
    names = {*gamepad.BITS, "LeftTrigger", "RightTrigger"}
    assert all(f'"{name}"' in text for name in names)


# ---- 止める、続ける、速さ

def test_pause_and_speed(preview):
    player = preview.start(SAMPLES / "ForestShop")
    preview.driver.wait(1)
    preview.toggle()
    assert preview.audio.paused and preview.play_button.text() == "続ける" and preview.canvas.message
    before = player.now
    preview.driver.wait(1)
    preview.driver.perform(press("Down")[0])
    assert player.now == before and player.mode == "MousePointer"
    preview.toggle()
    preview.speed = 0.25
    preview.driver.wait(1)
    assert player.now - before == pytest.approx(250, abs=2) and not preview.audio.paused
    preview.clock.now += 30  # ウィンドウの移動などで、長く止まった
    preview.tick()
    assert player.now - before < 300


def test_data_error_stops(preview, tmp_path):
    """誤りのある箇所に達したら止め、理由を示す。直した内容を渡すと、最初から再生する。"""
    root = build(tmp_path / "Game", lambda files: files["Scenes/Screens/Title.json"].update(elements=[button("Start", [go("Missing")])], triggers=[]))
    preview.start(root)
    preview.driver.wait(1)
    preview.driver.perform(dict(do="Click", element="Start"))
    preview.driver.wait(1)
    assert "Missing" in preview.warning.text() and preview.play_button.text() == "再生" and preview.audio.calls[-1] == ("Stop",)
    preview.toggle()
    assert preview.playback.running and not preview.warning.isVisible()


# ---- 音

def test_sounds(preview):
    preview.start(SAMPLES / "ForestShop")
    calls = preview.audio.calls
    assert ("Bgm", "ForestTheme.wav", 0.8, 500) in calls
    preview.driver.wait(1)
    calls.clear()
    preview.driver.perform(press("Down")[0])
    preview.driver.perform(press("Down")[0])
    assert calls == [("Se", "Cursor.wav", 1.0)]
    preview.sound.setChecked(False)
    assert preview.audio.muted and not settings.sound()


# ---- 分岐と、ランタイムの処理

def test_same_branch_is_repeated(preview):
    preview.start(SAMPLES / "ForestShop")
    preview.driver.wait(1)
    preview.driver.perform(dict(do="Click", element="Continue"))
    assert [preview.question_buttons.itemAt(i).widget().text() for i in range(2)] == ["セーブデータあり", "セーブデータなし"]
    item = preview.logs.item(0)
    assert "Branch" in item.text() and "なし" not in item.text()
    located = []
    preview.located.connect(lambda *place: located.append(place))
    preview.logs.itemClicked.emit(item)
    assert located == [("Title", "Continue_Click")]
    preview.question_buttons.itemAt(1).widget().click()
    assert "セーブデータなし" in item.text() and preview.question_buttons.count() == 0
    preview.same.setChecked(True)
    preview.restart()
    preview.driver.wait(1)
    preview.driver.perform(dict(do="Click", element="Continue"))
    preview.driver.wait(0.1)
    assert preview.playback.player.question is None and [shown.action["text"] for shown in preview.playback.player.toasts] == ["セーブデータがありません"]


def test_manual_call(preview):
    player = preview.start(SAMPLES / "TaskBoard", "Main")
    preview.manual.setChecked(True)
    preview.driver.wait(1)
    preview.driver.perform(dict(do="Click", element="Exit"))
    preview.driver.wait(1)
    assert not player.ended and "SaveAll" in preview.call_text.text() and preview.call_button.isEnabled()
    preview.call_button.click()
    assert player.ended
    preview.restart()
    preview.driver.wait(1)
    preview.driver.perform(dict(do="Click", element="Exit"))
    preview.manual.setChecked(False)
    preview.tick()
    assert preview.playback.player.ended


# ---- これ以上進まないとき

def press_box(preview, text):
    next(button for button in preview.box.buttons() if button.text() == text).click()


def test_halt_at_branch(preview):
    """つづきから始めると、分岐で待つ。理由を示し、閉じても、最後の状態から続けられる。"""
    player = preview.start(SAMPLES / "ForestShop")
    preview.driver.wait(1)
    assert preview.box is None
    preview.driver.perform(dict(do="Click", element="Continue"))
    assert "分岐の行き先（セーブデータあり、セーブデータなし）" in preview.box.text() and "停止しますか" in preview.box.informativeText()
    assert [button.text() for button in preview.box.buttons()] == ["停止する", "キャンセル"]
    assert preview.box.defaultButton().text() == preview.box.escapeButton().text() == "キャンセル"
    press_box(preview, "キャンセル")
    preview.driver.wait(0.5)
    # 閉じた後は、同じ所では示さない
    assert preview.box is None and preview.isVisible() and player.question
    preview.question_buttons.itemAt(1).widget().click()
    preview.driver.wait(1)
    assert player.question is None and player.operable and preview.box is None
    # もう一度止まれば、また示す。右で選ぶと、自動で閉じる
    preview.driver.perform(dict(do="Click", element="Continue"))
    assert preview.box
    preview.question_buttons.itemAt(0).widget().click()
    assert preview.box is None
    preview.driver.wait(2)
    assert player.screen.id == "Shop" and preview.box is None


def test_halt_after_buying(preview):
    """品を買った後の、結果の選択。「停止する」で、プレビューを閉じる。"""
    player = preview.start(SAMPLES / "ForestShop", "Shop", state="GoodsList")
    preview.driver.wait(1)
    preview.driver.perform(dict(do="Click", element="Goods", item=0))
    preview.driver.wait(1)
    assert player.screen.state == "ConfirmBuy" and preview.box is None
    preview.driver.perform(dict(do="Click", element="Yes"))
    preview.driver.wait(1)
    assert "BuyGoods」の結果（Equippable、Bought、Full、Failed）" in preview.box.text()
    press_box(preview, "停止する")
    assert not preview.isVisible() and preview.box is None and preview.playback is None


def test_halt_at_call_and_event(preview):
    preview.start(SAMPLES / "TaskBoard")
    preview.driver.wait(1)
    assert "ランタイムからの知らせ" in preview.box.text()
    preview.event_button.click()
    assert preview.box is None
    preview.start(SAMPLES / "TaskBoard", "Main")
    preview.manual.setChecked(True)
    preview.driver.wait(1)
    preview.driver.perform(dict(do="Click", element="Exit"))
    preview.driver.wait(1)
    assert "SaveAll" in preview.box.text()
    preview.call_button.click()
    # Quit で終わったときは、示さない
    assert preview.playback.player.ended and preview.box is None
    preview.manual.setChecked(False)


@pytest.mark.parametrize("more, halted", [
    (dict(elements=[button("A", [])]), True),
    (dict(elements=[dict(id="C", type="CheckBox", rect={"sizeDelta": [20, 20]})]), True),
    (dict(elements=[button("A", [go("Title")]) | dict(enabled=False)]), True),
    (dict(elements=[button("A", [go("Title")])]), False),
    (dict(elements=[], triggers=[dict(id="T", event="Timer", seconds=60, actions=[go("Title")])]), False),
    (dict(elements=[], triggers=[dict(id="I", event="Input", input="Submit", actions=[go("Title")])]), False)])
def test_halt_at_dead_end(preview, tmp_path, more, halted):
    root = build(tmp_path / "Game", lambda files: files["Scenes/Screens/Title.json"].update(dict(layouts=[], triggers=[]) | more))
    preview.start(root)
    preview.driver.wait(1)
    assert bool(preview.box) == halted and (not halted or "先へ進む動作がありません" in preview.box.text())
    if halted:
        press_box(preview, "キャンセル")
        preview.driver.wait(1)
        assert preview.box is None
        preview.restart()
        assert preview.box


# ---- 文字の入力

def test_typing(preview):
    player = preview.start(SAMPLES / "TaskBoard", "EditTask")
    assert preview.behind.isVisible()
    preview.driver.wait(1)
    preview.driver.perform(dict(do="Click", element="TaskName"))
    editor = preview.canvas.editor
    assert editor and editor.hasFocus()
    editor.setText("牛乳を買う Q")
    assert player.dialogs[0].values["TaskName"]["value"] == "牛乳を買う Q" and player.top
    QTest.keyClick(editor, Qt.Key.Key_Return)
    assert preview.canvas.editor is None and preview.canvas.hasFocus() and player.top
    preview.driver.perform(dict(do="Click", element="TaskName"))
    preview.driver.perform(dict(do="Click", element="TaskLimit"))
    assert preview.canvas.editing[1] == "TaskLimit"
    preview.driver.perform(dict(do="Click", element="Cancel"))
    preview.driver.wait(1)
    assert preview.canvas.editor is None and player.top is None


def test_number_input_keeps_last_valid_value(preview, tmp_path):
    field = dict(id="Count", type="TextInput", inputType="Integer", value="1", rect={"sizeDelta": [60, 16]}, interactions=[])
    root = build(tmp_path / "Game", lambda files: files["Scenes/Screens/Title.json"].update(elements=[field], triggers=[]))
    player = preview.start(root)
    preview.driver.wait(1)
    preview.driver.perform(dict(do="Click", element="Count"))
    preview.canvas.editor.setText("-")
    assert "Count" not in player.screen.values and not preview.playback.error
    preview.canvas.editor.setText("-5")
    assert player.screen.values["Count"]["value"] == "-5"


# ---- 内容の変更

def test_changed_content_is_offered(preview, tmp_path):
    root = build(tmp_path / "Game")
    player = preview.start(root)
    preview.driver.wait(1)
    saving.apply(root, json.dumps(dict(type="Operations", formatVersion=1, operations=[
        dict(op="CreateScene", kind="Screen", id="New", values={}), dict(op="SetProject", values=dict(startScreen="New"))])).encode(), [])
    preview.offer(saving.load(root))
    assert preview.notice.isVisible() and preview.playback.player is player
    preview.refuse_newer()
    assert not preview.notice.isVisible() and preview.playback.player is player
    preview.offer(saving.load(root))
    preview.accept_newer()
    assert not preview.notice.isVisible() and preview.starts.findData("New") == 0 and preview.playback.player is not player


# ---- ステート


def test_states_in_the_preview(preview, tmp_path):
    """画面のプレビューでも、最初のステートから始まり、遷移する。描いた画像は、途中も CLI と同じになる。"""
    root = make_state_shop.make(tmp_path / "Game")
    player = preview.start(root, "Shop")
    driver, painter = preview.driver, images.painter(saving.load(root))

    def gap():
        drawn = pixels(preview.playback.compositor.frame)
        return (np.abs(drawn - np.asarray(painter.image(tuple(player.area), list(player.items(painter)))).astype(int)).max(axis=2) > 3).mean()
    driver.wait(1)
    assert player.screen.state == "TopMenu" and gap() < 0.0001
    for name, choices, state in (("Down", [], "TopMenu"), ("Submit", [], "LargeCategory"), ("Submit", [], "ItemList"), ("Submit", ["買える"], "ConfirmBuy"), ("Cancel", [], "ConfirmBuy"), ("Cancel", [], "ItemList")):
        driver.choices = list(choices)
        driver.perform(press(name)[0])
        driver.wait(1)
        assert player.screen.state == state and gap() < 0.0001, (name, state)
