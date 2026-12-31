"""入力ガイドアイコン。図柄の決まり方、共通のガイド、ボタンに対応する入力、差し替え、出力、画面。"""

import json
import os

from PIL import Image
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("pytestqt")

from sample import RECT, at, button, dialog, go
from scene_flow_master.adapters import images
from scene_flow_master.application import deploying, queries, rendering, saving
from scene_flow_master.cli import execute
from scene_flow_master.core import guiding, icons
from scene_flow_master.core.guiding import Device
from scene_flow_master.gui import guide_view
from test_deploy import output
from test_player import IDLE, NO_FADE, RIGHT, START, close, hover, key, pad, play, project, scene, screen
from test_preview import preview  # noqa: F401
from test_scene_page import hand, opened, window  # noqa: F401

BAR = dict(enabled=True)


def guide(id="Icon", **more):
    return dict(id=id, type="InputGuide", rect=dict(sizeDelta=[24, 16]), **more)


def shown(found):
    return [(item["icon"], item["text"]) for item in found["guides"]]


def codes(root):
    errors, warnings = queries.validate(saving.load(root))[:2]
    return [(item.code, item.place.get("element")) for item in (*errors, *warnings) if item.code in ("INVALID_VALUE", "NO_INPUT", "NO_GUIDE")]


# ---- 図柄

@pytest.mark.parametrize("pixel", [True, False])
def test_every_icon_is_drawn(tmp_path, pixel):
    """すべての図柄を、違う絵で、決めた大きさに描く。"""
    letters = images.painter(saving.load(project(tmp_path, dict(A=screen())))).letters
    height, seen = icons.LOW if pixel else icons.HIGH, {}
    for name in icons.NAMES:
        image = icons.draw(name, height, pixel, letters)
        wide, high = icons.size_of(name, pixel)
        assert image.mode == "RGBA" and image.height == height and image.width == round(wide * height / high), name
        assert image.getbbox() and image.getchannel("A").getextrema()[0] < 255, name
        seen.setdefault(image.tobytes(), []).append(name)
    # 刻印が同じものだけが、同じ絵になる
    for names in seen.values():
        assert len({name.partition("_")[2] for name in names}) == 1, names


def test_every_assignable_key_has_an_icon(tmp_path):
    model = saving.load(project(tmp_path, dict(A=screen()))).model
    entry = model.schemas["SceneFlowProject"]["properties"]["inputs"]["additionalProperties"]["properties"]
    assert {f"Key_{name}" for name in entry["keys"]["items"]["enum"]} <= set(icons.NAMES)
    assert {f"{pad}_{name}" for pad in icons.PADS for name in entry["buttons"]["items"]["enum"]} <= set(icons.NAMES)


def test_icon_follows_the_device(tmp_path):
    data = saving.load(project(tmp_path, dict(A=screen()))).model.project.data
    names = lambda source, input="Submit", pad="DualSense": [guiding.icon(data, dict(source=source, input=input), Device(mode, pad)) for mode in guiding.MODES]
    assert names("Input") == ["Mouse_Left", "Key_Enter", "DualSense_South", "DualSense_South", None]
    assert names("Input", "Cancel") == ["Mouse_Right", "Key_Escape", "DualSense_East", "DualSense_East", None]
    assert names("Input", "TabNext") == ["Key_E", "Key_E", "DualSense_RightShoulder", "DualSense_RightShoulder", None]
    assert names("Directions") == ["Key_Arrows", "Key_Arrows", "DualSense_DPad", "DualSense_DPad", None]
    assert names("Pointer") == ["Mouse_Move", None, "DualSense_LeftStick", "DualSense_LeftStick", None]
    assert names("Scroll") == ["Mouse_Wheel", None, "DualSense_RightStick", "DualSense_RightStick", None]
    assert names("Input", pad="Switch")[2] == "Switch_East" and names("Input", "Cancel", "Switch")[2] == "Switch_South"
    # 割り当てを変えると、図柄も変わる
    data["gamepad"]["swapOnSwitch"] = False
    assert names("Input", pad="Switch")[2] == "Switch_South"
    for way, letter in zip(guiding.WAYS, "WSAD"):
        data["inputs"][way] |= dict(keys=[letter], buttons=["North"])
    data["inputs"]["Menu"] |= dict(keys=[], buttons=[])
    assert names("Directions")[:3] == ["Key_WASD", "Key_WASD", "DualSense_North"] and names("Input", "Menu") == [None] * 5
    data["inputs"]["Up"]["keys"] = ["I"]
    assert names("Directions")[1] == "Key_I"


def test_mouse_buttons_are_fixed(tmp_path):
    root = project(tmp_path, dict(A=screen()))
    change = dict(type="Operations", formatVersion=1, operations=[dict(op="SetInput", id="Submit", values=dict(mouse=["Right"]))])
    (tmp_path / "x.json").write_text(json.dumps(change), "utf-8")
    assert execute(["apply", "--input", str(tmp_path / "x.json"), "--project", str(root)])["exitCode"] != 0


# ---- 共通のガイド

def test_bar_follows_modes(tmp_path):
    root = project(tmp_path, dict(A=screen(button("Next", [go("B")]), button("Low", [go("B")], at(0, -40))), B=screen()), guideBar=BAR)
    wanted = dict(MousePointer="Mouse_Left", KeyboardConsole="Key_Enter", GamepadConsole="Xbox_South", GamepadPointer="Xbox_South")
    wanted_pad = {mode: name.replace("Xbox", "DualShock4") for mode, name in wanted.items()}
    # START は、「Mid」のある画面で使う手順なので、部品の名前だけを替える
    starts = START | dict(MousePointer=[hover("Next")])
    for mode, steps in starts.items():
        assert shown(play(root, *steps)) == ([(wanted[mode], "決定")] if mode in wanted else []), mode
        assert shown(play(root, *steps, gamepad="DualShock4")) == ([(wanted_pad[mode], "決定")] if mode in wanted else []), mode


def test_bar_contents(tmp_path):
    """指定なしでは自動。ダイアログを開くと、その内容に替わる。"""
    scenes = dict(
        A=screen(button("Open", [dialog("D")]), layouts=[dict(layout="L", initial=True)], guides=[dict(input="Submit", text="ひらく"), dict(source="Pointer", text="うごかす")]),
        L=scene("Layout"),
        D=scene("Dialog", button("No", [close("No")]), results=[dict(id="No")], cancelResult="No"))
    root = project(tmp_path / "1", scenes, guideBar=BAR)
    assert shown(play(root, hover("Open"))) == [("Mouse_Left", "ひらく"), ("Mouse_Move", "うごかす")]
    # キーボードで使わない項目は、文も省く
    assert shown(play(root, key("Down"))) == [("Key_Enter", "ひらく")]
    opened = [key("Down"), key("Submit"), IDLE]
    assert shown(play(root, *opened)) == [("Key_Enter", "決定"), ("Key_Escape", "キャンセル")]
    assert shown(play(root, *opened, key("Cancel"), IDLE)) == [("Key_Enter", "ひらく")]
    # 手前のシーンの指定を使う。[] なら、奥の指定も使わない
    scenes["L"]["guides"] = []
    scenes["D"]["guides"] = [dict(input="Cancel", text="とじる")]
    root = project(tmp_path / "2", scenes, guideBar=BAR)
    assert shown(play(root, hover("Open"))) == [] and shown(play(root, *opened)) == [("Key_Escape", "とじる")]
    assert shown(play(project(tmp_path / "3", scenes), hover("Open"))) == []


def test_bar_with_common_dialog(tmp_path):
    ask = lambda **more: dict(action="OpenCommonDialog", message=dict(text="?"), buttons=[dict(text="A"), dict(text="B")], **more)
    for number, (more, wanted) in enumerate(((dict(cancelButton=1), ["Key_Enter", "Key_Escape"]), ({}, ["Key_Enter"]))):
        root = project(tmp_path / str(number), dict(A=screen(button("Open", [ask(**more)]), guides=[])), guideBar=BAR)
        assert [icon for icon, _ in shown(play(root, key("Down"), key("Submit"), IDLE))] == wanted


def test_bar_is_drawn_in_the_corner(tmp_path):
    loaded = saving.load(project(tmp_path, dict(A=screen(guides=[dict(source="Input", input="Submit", text="えらぶ")])), guideBar=BAR))
    boxes = [rendering.Scenery(loaded, "A", device=Device(mode, "Xbox")).image().convert("RGB").getbbox() for mode in guiding.MODES]
    plain = rendering.Scenery(loaded, "A", device=Device("Touch")).image()
    assert plain.convert("RGB").getbbox() is None and all(boxes[:4])
    # 図柄の幅が違っても、文の位置は変わらない
    assert len({box[2] for box in boxes[:4]}) == 1
    assert all(box[0] >= 8 and box[2] < 120 and box[1] > 216 - 8 - 24 and box[3] <= 216 - 8 for box in boxes[:4])


# ---- 部品

def test_guide_follows_its_button(tmp_path):
    def picture(number, mode="KeyboardConsole", icon=None, more=(), **button_values):
        made = screen(button("Buy", [go("A")], at(100, 0), **dict(input="Menu") | button_values), guide(**icon or dict(button="Buy")), *more)
        found = rendering.Scenery(saving.load(project(tmp_path / str(number), dict(A=made))), "A", device=Device(mode)).image()
        return found.crop((180, 100, 204, 116)).convert("RGB")
    whole = picture(1)
    assert whole.getbbox() and picture(2, icon=dict(input="Menu")).tobytes() == whole.tobytes() != picture(3, icon=dict(input="Submit")).tobytes()
    faint = picture(4, enabled=False)
    assert faint.getbbox() and max(high for _, high in faint.getextrema()) < max(high for _, high in whole.getextrema()) * 0.5
    assert picture(5, visible=False).getbbox() is None and picture(6, input=None).getbbox() is None and picture(7, mode="Touch").getbbox() is None


def test_cancel_button_shows_cancel(tmp_path):
    root = project(tmp_path, dict(A=screen(button("Back", [go("A")], at(100, 0)), guide(button="Back"), cancelElement="Back"), B=screen(guide(input="Cancel"))))
    loaded = saving.load(root)
    cut = lambda id: rendering.Scenery(loaded, id).image().crop((180, 100, 204, 116)).tobytes()
    assert cut("A") == cut("B")


def test_replaced_icon(tmp_path):
    """Guide_{図柄の名前} の画像を登録すると、その図柄だけが替わる。使っている素材として出力する。"""
    root = project(tmp_path, dict(A=screen(guide()), B=screen(guide(input="Cancel"))))
    before = {id: rendering.Scenery(saving.load(root), id).image().tobytes() for id in "AB"}
    Image.new("RGBA", (24, 16), "#FF0000").save(tmp_path / "Own.png")
    assert execute(["import-image", str(tmp_path / "Own.png"), "--id", "Guide_Mouse_Left", "--project", str(root), "--final", "--license", "自作"])["exitCode"] in (0, 2)
    path = root / "Assets.json"
    data = json.loads(path.read_bytes())
    if "Guide_Mouse_Left" not in data["assets"]:
        (tmp_path / "Own.png").replace(root / "Assets/Images/Own.png")
        data["assets"]["Guide_Mouse_Left"] = data["assets"]["Frame"] | dict(path="Assets/Images/Own.png")
        data["assets"]["Guide_Mouse_Left"].pop("border", None)
        path.write_text(json.dumps(data), "utf-8")
    image = rendering.Scenery(saving.load(root), "A").image()
    assert image.getpixel((192, 108))[:3] == (255, 0, 0)
    assert rendering.Scenery(saving.load(root), "B").image().tobytes() == before["B"]
    deploying.deploy(root, [])
    files = output(root)
    assert "Guide_Mouse_Left" in json.loads(files["Assets.json"])["assets"]
    with Image.open(root / "Output/InputGuides/Mouse_Left.png") as made:
        assert made.convert("RGBA").getpixel((5, 5)) == (255, 0, 0, 255)


# ---- ボタンに対応する入力

def test_button_input(tmp_path):
    """カーソルを合わせずに押せる。きっかけより先に使い、無効ならほかを調べない。"""
    trigger = dict(id="T", event="Input", input="Menu", actions=[go("C")])
    for number, (values, send, wanted) in enumerate((
            ({}, key("Menu"), ("Accepted", "B")), ({}, pad("Menu"), ("Accepted", "B")),
            (dict(focusable=False), key("Menu"), ("Accepted", "B")), (dict(enabled=False), key("Menu"), ("Disabled", "A")), (dict(visible=False), key("Menu"), ("Accepted", "C")))):
        root = project(tmp_path / str(number), dict(A=screen(button("Top", [go("C")]), button("Next", [go("B")], at(0, -40), input="Menu", **values), triggers=[trigger]), B=screen(), C=screen()))
        found = play(root, hover("Top"), send)
        assert found["result"] == wanted[0], number
        assert play(root, hover("Top"), send, IDLE)["screen"] == wanted[1], number


def test_button_input_keeps_the_cursor(tmp_path):
    root = project(tmp_path, dict(A=screen(button("Top", []), button("Mark", [dict(action="PlaySe", asset="Decide")], at(0, -40), input="Menu"))))
    for send in (key, pad):
        found = play(root, send("Down"), send("Menu"))
        assert found["focus"] == "A/Top" and [item["asset"] for item in found["sounds"]] == ["Decide"]


def test_button_input_stops_behind_a_dialog(tmp_path):
    root = project(tmp_path, dict(A=screen(button("Open", [dialog("D")]), button("Next", [go("B")], at(0, -40), input="Menu")), B=screen(), D=scene("Dialog", button("No", [close()]))))
    assert play(root, key("Down"), key("Submit"), IDLE, key("Menu"))["result"] == "Unused"


def test_tabs_come_before_button_input(tmp_path):
    tab = lambda id, y, **more: dict(id=id, type="TabButton", group="G", rect=at(0, y), interactions=[], **more)
    turn = button("Turn", [go("B")], at(0, 80), input="TabNext")
    root = project(tmp_path / "1", dict(A=screen(tab("X", 0, selected=True), tab("Y", 40), turn), B=screen()))
    assert play(root, key("TabNext"), IDLE)["screen"] == "A"
    assert play(project(tmp_path / "2", dict(A=screen(turn), B=screen())), key("TabNext"), IDLE)["screen"] == "B"


def test_problems(tmp_path):
    count = iter(range(99))
    found = lambda *items, bar=False, **more: codes(project(tmp_path / str(next(count)), dict(A=screen(*items, **more)), guideBar=dict(enabled=bar)))
    act = lambda id="Go", **more: button(id, [dict(action="Quit")], at(0, 40), **more)
    for name in ("Submit", "Cancel", "Up"):
        assert ("INVALID_VALUE", "Go") in found(act(input=name))
    assert found(guide(button="Text"), dict(id="Text", type="Label", rect=RECT)) == [("INVALID_VALUE", "Icon")]
    assert found(act()) == [] and found(act(focusable=False)) == [("NO_INPUT", "Go")] and found(act(), guide(button="Go")) == [("NO_INPUT", "Icon")]
    assert found(act(input="Menu")) == [("NO_GUIDE", "Go")]
    assert found(act(input="Menu"), guide(button="Go")) == found(act(input="Menu"), guide(input="Menu")) == []
    assert found(act(input="Menu"), bar=True, guides=[dict(input="Menu")]) == [] and found(act(input="Menu"), guides=[dict(input="Menu")]) == [("NO_GUIDE", "Go")]
    assert found(act(), cancelElement="Go") == [("NO_GUIDE", "Go")] and found(act(), bar=True, cancelElement="Go") == [] == found(act(), guide(input="Cancel"), cancelElement="Go")
    assert found(act(), bar=True, cancelElement="Go", guides=[]) == [("NO_GUIDE", "Go")]
    assert found(act(input="Menu"), suppressedWarnings=[dict(code="NO_GUIDE", element="Go", reason="説明書に書く")]) == []


# ---- コマンドと出力

def test_commands(tmp_path):
    root = project(tmp_path, dict(A=screen(guide(input="Submit"))))
    run = lambda *argv: execute([*argv, "--project", str(root)])
    raw = set()
    for index, more in enumerate(([], ["--mode", "KeyboardConsole"], ["--mode", "GamepadConsole"], ["--mode", "GamepadConsole", "--gamepad", "DualSense"], ["--mode", "Touch"])):
        assert run("render", "A", "--output", str(tmp_path / f"{index}.png"), *more)["exitCode"] == 0
        raw.add((tmp_path / f"{index}.png").read_bytes())
    assert len(raw) == 5 and run("render", "A", "--output", str(tmp_path / "x.png"), "--gamepad", "Bogus")["exitCode"] == 2
    found = run("render-input-guides", "--output-dir", str(tmp_path / "Icons"))
    assert found["exitCode"] == 0 and sorted(found["data"]["icons"]) == sorted(icons.NAMES) == sorted(path.stem for path in (tmp_path / "Icons").iterdir())


def test_output_has_icons_only_when_used(tmp_path):
    for number, (scenes, bar, wanted) in enumerate(((dict(A=screen()), False, 0), (dict(A=screen(guide())), False, len(icons.NAMES)), (dict(A=screen()), True, len(icons.NAMES)))):
        root = project(tmp_path / str(number), scenes, guideBar=dict(enabled=bar))
        deploying.deploy(root, [])
        assert sum(name.startswith("InputGuides/") for name in output(root)) == wanted
        assert execute(["deploy", "--verify", "--project", str(root)])["exitCode"] == 0


# ---- 画面

def test_switch_swaps_submit_and_cancel(preview, tmp_path):
    """Switch では、右のボタンが決定、下のボタンがキャンセルになる。"""
    scenes = dict(A=screen(button("Next", [go("B")]), button("Back", [go("C")], at(0, -40)), cancelElement="Back"), B=screen(), C=screen())
    root = project(tmp_path, scenes, fade=NO_FADE)
    for kind, first, wanted in (("Xbox", "South", "B"), ("Switch", "East", "B"), ("Switch", "South", "C")):
        preview.pads.setCurrentIndex(preview.pads.findData(kind))
        preview.pads.activated.emit(preview.pads.currentIndex())
        player = preview.start(root)
        assert player.pad == kind
        for name in ("DPadDown", first, first, first):
            for down in (True, False):
                preview._device("buttons", name, down)
                preview.driver.wait(0.05)
            if player.screen.id != "A":
                break
        assert player.screen.id == wanted, (kind, first)


def test_preview_remembers_the_gamepad(preview, tmp_path, qtbot):
    from scene_flow_master.adapters import settings
    player = preview.start(project(tmp_path, dict(A=screen(guide()))))
    assert player.pad == "Xbox" and preview.pads.currentText() == "自動"
    preview.pads.setCurrentIndex(preview.pads.findData("DualSense"))
    preview.pads.activated.emit(preview.pads.currentIndex())
    assert player.pad == "DualSense" and settings.gamepad(guide_view.PADS) == "DualSense" and preview.playback.player is player


def test_part_settings(hand):
    """部品の欄。ボタンを選ぶと、使わない欄を暗くする。ボタンを削除すると、指定が外れる。"""
    page = hand.open("Title")
    hand.canvas.choose(["Start"])
    assert {hand.panel.fields["input"].itemData(index) for index in range(hand.panel.fields["input"].count())}.isdisjoint(guiding.FIXED)
    hand.fill(hand.panel, input="Menu")
    assert hand.element("Start")["input"] == "Menu"
    page.apply([dict(op="AddElement", scene="Title", element=guide())], "追加")
    hand.canvas.choose(["Icon"])
    fields = lambda: hand.panel.fields
    assert fields()["source"].isEnabled() and fields()["input"].isEnabled()
    hand.fill(hand.panel, source="Scroll")
    assert hand.element("Icon")["source"] == "Scroll" and not fields()["input"].isEnabled()
    hand.fill(hand.panel, button="Start")
    assert hand.element("Icon")["button"] == "Start" and not fields()["source"].isEnabled()
    page.apply([dict(op="RenameElement", scene="Title", id="Start", to="Begin")], "ID を変える")
    assert hand.element("Icon")["button"] == "Begin"
    hand.canvas.choose(["Begin"])
    page.delete()
    assert hand.element("Icon")["button"] is None


def test_canvas_device(hand):
    page = hand.open("Title")
    page.apply([dict(op="AddElement", scene="Title", element=guide())], "追加")
    seen = {}
    for index, name in enumerate(guide_view.DEVICES):
        page.device_box.setCurrentIndex(index)
        page.device_box.activated.emit(index)
        assert page.make_easel(page.document).device == guide_view.DEVICES[name]
        seen[name] = page.make_easel(page.document).device
    assert len(set(seen.values())) == 6


def test_scene_guides(hand):
    page = hand.open("Title")
    page.canvas.choose([])
    panel, data = page.setting_panel, lambda: page.document.data["guides"]
    fields = lambda: dict(fields={name: widget for name, (widget, _) in panel.fields.items()})
    from types import SimpleNamespace
    fill = lambda **values: hand.fill(SimpleNamespace(**fields()), **values)
    assert data() is None and "guideTable" not in panel.fields
    fill(guides=True)
    assert [item["input"] for item in data()] == ["Submit"]
    hand.click(panel.form, "追加")
    assert len(data()) == 2 and data()[1]["input"] == "Cancel"
    panel.guide_table.item(1, 1).setText("やめる")
    assert data()[1]["text"] == "やめる"
    box = panel.guide_table.cellWidget(0, 0)
    box.setCurrentIndex(box.findData("Scroll"))
    box.activated.emit(box.currentIndex())
    assert data()[0]["source"] == "Scroll"
    panel.guide_table.setCurrentCell(1, 0)
    hand.click(panel.form, "上へ")
    assert [item["source"] for item in data()] == ["Input", "Scroll"] and panel.guide_table.currentRow() == 0
    hand.click(panel.form, "削除")
    hand.click(panel.form, "削除")
    assert data() == [] and panel.fields["guides"][0].known is True
    fill(guides=False)
    assert data() is None


def test_icon_list(hand, tmp_path, monkeypatch):
    dialog = guide_view.IconDialog(hand.window, hand.window.project)
    assert dialog.list.count() == len(icons.NAMES) and dialog.list.item(0).text() == icons.NAMES[0] and not dialog.list.item(0).icon().isNull()
    monkeypatch.setattr(guide_view.FileDialog, "getExistingDirectory", staticmethod(lambda *args, **more: str(tmp_path / "Icons")))
    dialog.export()
    assert len(list((tmp_path / "Icons").iterdir())) == len(icons.NAMES) and str(len(icons.NAMES)) in dialog.notice.text()
