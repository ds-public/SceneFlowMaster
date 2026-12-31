"""トーストと汎用ダイアログの組み立て、汎用ダイアログの操作、画像と指示書。"""

import json

from PIL import Image
import pytest

from sample import at, button, go
from scene_flow_master.adapters import images, runtime
from scene_flow_master.application import deploying, rendering, saving
from scene_flow_master.cli import execute
from scene_flow_master.core.problem import Problem
from test_player import IDLE, STILL, click, expect, failing, hover, key, play, player_of, project, scene, screen

LONG = "一行目の文です。\n二行目の文です。\n三行目の文です。\n四行目の文です。\n五行目の文です。"
SOUNDS = dict(focus="Move", submit="Decide", cancel="Back")


def ask(*labels, **more):
    return dict(action="OpenCommonDialog", message=dict(text="文"), buttons=[dict(text=label) for label in labels or ("はい", "いいえ", "後で")]) | more


def asking(tmp_path, action, common=None, **more):
    """決定で汎用ダイアログを開くスクリーン。音の素材は、同じファイルを使う。"""
    root = project(tmp_path, dict(A=screen(button("Open", [action], at(0, 100))), B=screen()), se=SOUNDS, commonDialog=dict(tweens=STILL) | (common or {}), **more)
    data = json.loads((root / "Assets.json").read_bytes())
    data["assets"] |= {name: data["assets"]["Decide"] for name in ("Move", "Back")}
    (root / "Assets.json").write_text(json.dumps(data), "utf-8")
    return root


OPEN = IDLE, click("Open"), IDLE


def heard(found):
    return [item["asset"] for item in found["sounds"]]


# ---- 大きさ

def test_toast_size(tmp_path):
    """文の長さに合わせて広がり、最大の横幅で折り返す。中心点は動かない。"""
    loaded = saving.load(asking(tmp_path, ask(), toast=dict(slots={"0": dict(padding=[4, 1, 6, 2], minWidth=40, maxWidth=82, lineSpacing=3)})))
    size = lambda text: rendering.toast(loaded, 0, text).size
    # 12 ピクセルの文字が、横に 6 文字まで入る。1 行の高さは 14
    assert size("あ") == (40, 17) and size("あいうえ") == (58, 17) and size("あいうえおか") == (82, 17)
    assert size("あいうえおかき") == (82, 34) and size("あ\nい\nう") == (40, 51)
    made = rendering.toast(loaded, 0, "あいうえおかき")
    assert made.document.data["elements"][0]["text"]["value"] == "あいうえおか\nき"
    left, bottom, right, top = rendering.composed(loaded, made, (384, 216)).getbbox()
    assert (left, bottom, right, top) == (151, 8, 233, 42)


def test_dialog_size(tmp_path):
    common = dict(padding=[10, 20, 30, 40], titleSpacing=5, buttonsSpacing=7, button=dict(height=20, minWidth=30, maxWidth=60, padding=[6, 0, 6, 0], spacing=4))
    loaded = saving.load(asking(tmp_path, ask(), common))
    made = lambda **more: rendering.common_dialog(loaded, ask("あ", "あいう", "あいうえおか", **more))
    whole = made()
    window = whole.document.data["elements"][0]
    buttons = [(item["rect"]["position"][0], item["rect"]["sizeDelta"][0], item["text"]["value"]) for item in window["children"] if item["type"] == "Button"]
    # 横幅は、30、48、上限の 60。間が 4 ずつ
    assert buttons == [(10, 30, "あ"), (44, 48, "あいう"), (96, 60, "あいう…")] and whole.size == (186, 101)
    assert made(title=dict(text="題")).size == (186, 120) and not whole.over


def test_dialog_shrinks_message_first(tmp_path):
    loaded = saving.load(asking(tmp_path, ask(), dict(maxHeight=120)))
    parts = lambda **more: {item["id"]: float(item["rect"]["sizeDelta"][1]) for item in rendering.common_dialog(loaded, ask(**more)).document.data["elements"][0]["children"]}
    # 余白 32、間 16 と 8、ボタン 24 を除くと、文の高さは 40（14 ピクセルの行が 2 つ）
    short = parts(title=dict(text="題"), message=dict(text=LONG))
    assert (short["Title"], short["Message"]) == (14, 14)
    assert parts(message=dict(text=LONG))["Message"] == 42
    tall = parts(title=dict(text=LONG), message=dict(text=LONG))
    assert (tall["Title"], tall["Message"]) == (14, 14)
    tight = saving.load(asking(tmp_path / "2", ask(), dict(maxHeight=100)))
    assert rendering.common_dialog(tight, ask(title=dict(text="題"))).over and not rendering.common_dialog(tight, ask()).over


# ---- 操作

def test_buttons_loop_and_results(tmp_path):
    root = asking(tmp_path, ask(results={"1": [go("B")]}, initialButton=1))
    into = *OPEN, key("Left")
    found = play(root, *into)
    # 最初の入力は、カーソルを出すだけ
    assert found["commonDialog"] and found["dialogs"] == [] and found["focus"] == "@CommonDialog/Button1" and not found["sounds"]
    spots = [play(root, *into, *[key("Right")] * count)["focus"][-1] for count in range(1, 4)] + [play(root, *into, *[key("Left")] * count)["focus"][-1] for count in range(1, 3)]
    assert spots == ["2", "0", "1", "0", "2"]
    found = play(root, *into, key("Submit"), IDLE)
    assert (found["screen"], found["commonDialog"]) == ("B", False)
    assert play(root, *into, key("Right"), key("Submit"), IDLE)["screen"] == "A"


def test_cancel_moves_then_presses(tmp_path):
    root = asking(tmp_path, ask(cancelButton=1, results={"1": [go("B")]}))
    found = play(root, *OPEN, key("Left"), key("Cancel"))
    assert found["focus"] == "@CommonDialog/Button1" and heard(found) == ["Back"]
    found = play(root, *OPEN, key("Left"), key("Cancel"), key("Cancel"))
    assert heard(found) == ["Back"] and play(root, *OPEN, key("Left"), key("Cancel"), key("Cancel"), IDLE)["screen"] == "B"
    # マウスでは直接押す。コンソール操作へ切り替えた 1 回目は、同じ位置でも押さない
    root = asking(tmp_path / "2", ask(cancelButton=1, initialButton=1))
    pad = key("Cancel", device="Gamepad")
    assert not play(root, *OPEN, key("Cancel"), IDLE)["commonDialog"] and not play(root, *OPEN, key("Cancel", device="Mouse"), IDLE)["commonDialog"]
    assert play(root, *OPEN, pad, IDLE)["commonDialog"] and not play(root, *OPEN, pad, pad, IDLE)["commonDialog"]
    assert play(asking(tmp_path / "3", ask()), *OPEN, key("Left"), key("Cancel"))["result"] == "Unused"


def test_pointer_and_sounds(tmp_path):
    root = asking(tmp_path, ask(cancelButton=1, results={"2": [dict(action="PlaySe", asset="Move")]}))
    press = lambda number: play(root, *OPEN, dict(do="Click", button=number))
    assert heard(press(0))[-1] == "Decide" and heard(press(1))[-1] == "Back"
    found = play(root, *OPEN, dict(do="Click", button=2))
    # 位置が移った音と、動作の PlaySe だけで、決定の音は鳴らない
    assert heard(found) == ["Move", "Move"] and not found["commonDialog"]
    assert heard(play(root, *OPEN, hover("@CommonDialog/Button2"))) == ["Move"]
    assert failing(root, IDLE, dict(do="Click", button=0)) == [("UNKNOWN_ID", 1)]


def test_backdrop(tmp_path):
    outside, inside = dict(do="Click", position=[2, 2]), dict(do="Click", position=[192, 140])
    root = asking(tmp_path, ask(closeOnBackdrop=True, results={"-1": [go("B")]}))
    assert play(root, *OPEN, outside, IDLE)["screen"] == "B" and heard(play(root, *OPEN, outside)) == ["Back"]
    assert play(root, *OPEN, inside, IDLE)["commonDialog"]
    # 完全に透明なら描かないが、背後は操作できない
    root = asking(tmp_path / "2", ask(backdrop="#00FFFFFF"))
    assert play(root, *OPEN, outside, IDLE)["commonDialog"] and play(root, *OPEN, click("Open"))["result"] == "Hidden"
    data = saving.load(root)
    player = player_of(data)
    before = len(list(player.items(images.painter(data))))
    player.pointer_down((192, 208)), player.pointer_up((192, 208)), player.settle()
    # 加わるのは、地、文の枠と文、3 つのボタン
    assert player.top.common and len(list(player.items(images.painter(data)))) == before + 6


def test_scroll_by_line(tmp_path):
    """上下でメッセージ、肩ボタンでタイトルを、1 行ずつ送る。端では動かず、音も鳴らない。"""
    root = asking(tmp_path, ask(title=dict(text=LONG), message=dict(text=LONG)), dict(maxHeight=140))
    player = player_of(saving.load(root))
    player.pointer_down((192, 208)), player.pointer_up((192, 208)), player.settle()

    def shift(part, name):
        player.press(name), player.release(name)
        return player.top.scroll.get(part, (0, 0))[1]
    shift("Message", "Left")
    assert [shift("Message", "Down") for _ in range(5)] == [14, 28, 42, 56, 56] and shift("Message", "Up") == 42
    count = len(player.sounds)
    assert [shift("Title", "ScrollDown") for _ in range(3)] == [14, 28, 28] and shift("Title", "ScrollUp") == 14 and len(player.sounds) == count + 3
    # 押し続けると繰り返す
    player.press("Up"), player.advance(1000), player.release("Up")
    assert player.top.scroll["Message"][1] == 0
    # 広さを変えると、折り返しと位置を求め直す
    before = player.top.document.data["elements"][0]["rect"]["position"]
    player.area = (640, 360)
    assert player.top.document.data["elements"][0]["rect"]["position"] != before


def test_over_a_dialog_and_leaving(tmp_path):
    def build(tmp_path, *after):
        inner = scene("Dialog", button("Ask", [ask(results={"0": list(after)})]), button("Shut", [dict(action="CloseDialog")], at(0, 40)))
        return project(tmp_path, dict(A=screen(button("Open", [dict(action="OpenDialog", dialog="D")], at(0, 100))), D=inner), commonDialog=dict(tweens=STILL))
    into = *OPEN, click("Ask"), IDLE
    found = play(build(tmp_path), *into)
    assert (found["dialogs"], found["commonDialog"]) == (["D"], True)
    found = play(build(tmp_path / "2"), *into, dict(do="Click", button=0), IDLE)
    assert (found["dialogs"], found["commonDialog"], found["focus"]) == (["D"], False, "D/Ask")
    assert play(build(tmp_path / "3", dict(action="CloseAllDialogs")), *into, dict(do="Click", button=0), IDLE)["dialogs"] == []


def test_expect(tmp_path):
    root = asking(tmp_path, ask())
    play(root, *OPEN, expect(commonDialog=True, dialogs=[], toasts=[], focus="Button0"))
    assert failing(root, *OPEN, expect(commonDialog=False)) == [("EXPECTATION_FAILED", 3)]
    assert failing(root, IDLE, expect(toasts=[dict(slot=0, text="文")])) == [("EXPECTATION_FAILED", 1)]


# ---- CLI と指示書

def test_render_commands(tmp_path):
    root, target = asking(tmp_path, ask()), tmp_path / "1.png"
    run = lambda *argv: execute([*argv, "--output", str(target), "--project", str(root)])
    found = run("render-toast", "--slot", "2", "--text", "文", "--zoom", "2")
    assert found["success"] and Image.open(target).size == (768, 432) and found["data"]["toastSize"] == [28, 22]
    source = tmp_path / "ask.json"
    source.write_text(json.dumps(ask(title=dict(text="題"))), "utf-8")
    assert run("render-common-dialog", "--input", str(source))["success"] and Image.open(target).getbbox() == (0, 0, 384, 216)
    for wrong, code in ((ask(buttons=[]), "INVALID_VALUE"), (go("B"), "INVALID_VALUE"), (ask(*["ボタン"] * 8), "COMMON_DIALOG_OVERFLOW"), (ask(initialButton=3), "INVALID_VALUE")):
        source.write_text(json.dumps(wrong), "utf-8")
        assert run("render-common-dialog", "--input", str(source))["errors"][0]["code"] == code


def test_settings_follow_names(tmp_path):
    """共通設定が使うスタイルは、名前の変更に従い、使っている間は消せない。"""
    root = asking(tmp_path, ask(), dict(style="Basic"), toast=dict(slots={"0": dict(style="Basic")}))
    saving.apply(root, json.dumps(dict(type="Operations", formatVersion=1, operations=[dict(op="RenameStyle", id="Basic", to="Window")])).encode(), [])
    data = json.loads((root / "Game.sfm.json").read_bytes())
    assert data["commonDialog"]["style"] == data["toast"]["slots"]["0"]["style"] == "Window"
    with pytest.raises(Problem) as found:
        saving.apply(root, json.dumps(dict(type="Operations", formatVersion=1, operations=[dict(op="DeleteStyle", id="Window")])).encode(), [], confirm=True)
    assert found.value.code == "REFERENCE_IN_USE"


def test_output(tmp_path):
    root = asking(tmp_path, ask(message=dict(text="文", key="shop.ask"), results={"0": [dict(action="ShowToast", text="済", slot=2, key="done")]}),
                  toast=dict(slots={"2": dict(enabled=True, name="右上", style="Basic")}))
    found = deploying.deploy(root, [], verify=True)
    assert found["comparedImages"] >= 2 + 3 * 3
    files = runtime.files(root)
    assert {"Images/Toasts/0.png", "Images/Toasts/2.png", "Images/CommonDialog.png"} <= files.keys() and "Images/Toasts/1.png" not in files
    data = json.loads(files["Project.json"])
    assert data["toast"]["slots"]["2"]["name"] == "右上" and data["commonDialog"]["button"]["maxWidth"] == 160 and "Basic" in json.loads(files["Styles.json"])["styles"]
    move = json.loads(files["Flow.json"])["transitions"][0]
    assert (move["action"], move["target"]) == ("OpenCommonDialog", None)
    guide = files["README.md"].decode()
    assert "shop.ask" in guide and "| done |" in guide and "Images/Toasts/2.png" in guide
