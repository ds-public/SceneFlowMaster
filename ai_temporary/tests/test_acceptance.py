"""受け入れ試験（M10）。AI が CLI で作った下書きを、画面の操作だけで仕上げ、AI が CLI で続け、画面から指示書を出力する。

documents/09-Acceptance.md 第 1 章。環境変数 SFM_ACCEPTANCE にフォルダを指定すると、できた指示書をそこへ写す。Unity での確認に使う。
"""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("pytestqt")

from PySide6.QtCore import QPointF
from PySide6.QtWidgets import QMenu

from scene_driver import Artist
from samples import beside
from scene_flow_master.application import saving
from scene_flow_master.cli import execute
from test_scene_page import opened
from test_state_flow import Drawer

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def drafts(tmp_path_factory):
    """AI の下書き。CLI だけで、何もないフォルダから作る。"""
    place = tmp_path_factory.mktemp("Drafts")
    subprocess.run([sys.executable, str(ROOT / "ai_temporary/tools/make_samples.py"), str(place)], check=True, capture_output=True, timeout=300, env=os.environ | dict(PYTHONUTF8="1"))
    return place


def cli(root, *arguments, code=0):
    found = execute([*arguments, "--project", str(root)])
    assert found["exitCode"] == code, json.dumps(found, ensure_ascii=False)
    return found


def order(folder, *operations):
    file = folder / "Operations.json"
    file.write_text(json.dumps(dict(type="Operations", formatVersion=1, operations=operations), ensure_ascii=False), "utf-8")
    return "apply", "--input", str(file)


def export(hand, qtbot):
    """画面から出力し、描き比べる。"""
    def answer(dialog):
        if not dialog.verify.isChecked():
            dialog.verify.click()
        dialog.begin()
        qtbot.waitUntil(lambda: dialog.job is None, timeout=90000)
        assert "すべて一致" in dialog.notice.text(), dialog.notice.text()
        dialog.reject()
        return True
    hand.answers.append(answer)
    hand.window.deploy()
    assert not hand.answers and not hand.window.asked and not hand.window.session.dirty


def button(id, text, x, y, width, height, style):
    corner = [0, 0]
    return dict(id=id, type="Button", style=style, text=dict(value=text), rect=dict(anchorMin=corner, anchorMax=corner, pivot=corner, position=[x, y], sizeDelta=[width, height]))


def pop(property, value):
    return dict(property=property, value=value, duration=0.2, ease="OutCubic")


def finish_game(hand):
    """設定に「スタッフ」のボタンを足し、新しいスクリーンへ移って、戻れるようにする。"""
    hand.scene("Screen", "Credit", "スタッフ")
    hand.open("SettingGame")
    hand.add(button("Credit", "スタッフ", 176, 48, 80, 24, "Button"))
    hand.paint("Credit", dict(background="#FF182420", memo="関わった人の名前を示す", elements=[
        dict(id="Heading", type="Label", text=dict(value="スタッフ", align="Center"), rect=dict(position=[0, 40], sizeDelta=[200, 24])),
        dict(id="Names", type="Label", text=dict(value="企画と絵　森の仲間たち", align="Center"), rect=dict(position=[0, 0], sizeDelta=[240, 24]), tweens=dict(enter=[pop("opacity", 0)])),
        button("Back", "もどる", 152, 32, 80, 24, "Button")]))
    hand.window.tabs.setCurrentIndex(0)
    hand.wire("SettingGame", ("Credit", "Click"), (), "Credit")
    hand.build("Credit", ("Back", "Click"), (), [dict(action="GoBack")])


def only(hand, state, id):
    """シーン編集で置いた部品を、ステート編集で、そのステートだけに示す。"""
    hand.state(state)
    hand.canvas.choose([id])
    menu = QMenu()
    hand.sheet.fill_shows(menu)
    next(entry for entry in menu.actions() if entry.text() == "このステートだけに表示").trigger()


def add_state(window, monkeypatch):
    """お店に「持ち物」のボタンと、開いて閉じるステートを加える。つなぐのは、ステートグラフの線とメニューだけ。"""
    menus = []
    monkeypatch.setattr(QMenu, "popup", lambda menu, *_: menus.append(menu))
    hand = Drawer(window, monkeypatch)
    hand.menus = menus
    page = hand.open("Shop")
    hand.add(button("OpenBag", "持ち物", 16, 64, 104, 24, "Button"))
    only(hand, "Top", "OpenBag")
    hand.graph()
    # 端子から何もない所へ線を引き、新しいステートを作って呼ぶ
    hand.picks[:] = [1]
    hand.name_state("Bag", "持ち物")
    hand.drag(hand.dot("Top", hand.row("Top", ("OpenBag", "Click"))), hand.blank())
    assert ("Top", "CallState", "Bag") in hand.links() and page.state == "Bag" and not hand.picks and not hand.answers
    hand.state(None)
    hand.add(dict(id="BagPanel", type="Panel", style="Window", rect=dict(sizeDelta=[256, 104]), tweens=dict(enter=[pop("scale", [0.9, 0.9])]), children=[
        dict(id="BagText", type="Label", text=dict(value="持ち物は、まだ何もありません。", align="Center"), rect=dict(position=[0, 20], sizeDelta=[224, 32])),
        button("BagClose", "とじる", 88, 16, 80, 24, "Button")]))
    only(hand, "Bag", "BagPanel")
    hand.canvas.choose([])
    hand.fill(page.state_panel.form, keepCaller=True, initial="BagClose", cancelElement="BagClose")
    # 閉じるボタンの端子に、戻る動作を加える
    hand.state(None)
    page.add_start("Shop", "BagClose", "Click")
    hand.graph()
    node, row = hand.view.node_items["Bag"], hand.row("Bag", ("BagClose", "Click"))
    hand.pick(hand.view.mapFromScene(node.pos() + QPointF(100, node.port_point(row).y())), "「前のステートに戻る」を追加")
    machine = page.document.data["stateMachine"]
    assert [item["id"] for item in machine["states"]][-1] == "Bag" and not {"OpenBag", "BagPanel"} & machine["common"].keys()
    return hand


def finish_tool(hand):
    """設定に「この道具について」を足し、ダイアログを開いて、閉じられるようにする。"""
    hand.scene("Dialog", "About", "この道具について")
    hand.open("Preference")
    hand.add(button("About", "この道具について", 376, 384, 200, 40, "Plain"), "Body")
    hand.open("About")
    hand.paint("About", dict(backdrop="#80000000", elements=[
        dict(id="Window", type="Panel", rect=dict(sizeDelta=[480, 240]), styleOverrides=dict(Normal=dict(background="#FFFFFFFF")), tweens=dict(enter=[pop("scale", [0.9, 0.9])]), children=[
            dict(id="Words", type="Label", text=dict(value="作業ボード　第 1 版", align="Center"), styleOverrides=dict(Normal=dict(textColor="#FF203040")), rect=dict(position=[0, 40], sizeDelta=[400, 40])),
            button("Close", "閉じる", 168, 32, 144, 40, "Primary")])]))
    hand.window.tabs.setCurrentIndex(0)
    hand.results("About", [dict(id="Closed", name="閉じた")], "Closed")
    hand.wire("Preference", ("About", "Click"), (), "About")
    hand.build("About", ("Close", "Click"), (), [dict(action="CloseDialog", result="Closed")])


def tour(folder):
    """加えたステートを、コンソール操作で開いて閉じる手順。"""
    file = folder / "Tour.json"
    press = lambda *inputs: [dict(do="Input", input=name) for name in inputs]
    file.write_text(json.dumps(dict(type="SimulationScript", formatVersion=1, start="Shop", steps=[
        dict(do="Wait", until="Idle"), *press("Down", "Down", "Down"), dict(do="Expect", state="Top", focus="OpenBag"), *press("Submit"), dict(do="Wait", until="Idle"), dict(do="Expect", state="Bag", calls=["Top"], focus="BagClose"),
        *press("Cancel"), dict(do="Wait", until="Idle"), dict(do="Expect", state="Top", calls=[], focus="OpenBag")])), "utf-8")
    return file


CASES = dict(ForestShop=(finish_game, "screen", "Credit", "Names", "SettingGame"), TaskBoard=(finish_tool, "dialog", "About", "Words", "Preference"))


@pytest.mark.parametrize("name", CASES)
def test_draft_to_specification(name, drafts, qtbot, tmp_path, monkeypatch):
    finish, kind, made, words, opener = CASES[name]
    root = tmp_path / name
    # 下書きは、GUI を一度も使わずに作ったものであること
    shutil.copytree(drafts / name, root, ignore=shutil.ignore_patterns("Output"))
    beside(name, root)
    assert {item["owner"] for item in cli(root, "history")["data"]["generations"]} == {"CLI"}
    # 人間が、画面で仕上げる
    window = opened(qtbot, monkeypatch, root)
    hand = Artist(window, monkeypatch)
    finish(hand)
    if name == "ForestShop":
        hand = add_state(window, monkeypatch)
    hand.window.tabs.setCurrentIndex(0)
    window.select(made)
    window.flow.inspector.scene_panel.form.fields["locked"].click()
    window.check_problems()
    assert window.problems[0] == [], [item.message for item in window.problems[0]]
    window.save()
    assert not window.session.dirty and not window.asked
    # AI が続ける。人間が決めた画面は変えられず、ほかは変えられる
    change = dict(op="SetElement", scene=made, id=words, values=dict(text=dict(value="AI が変えた文")))
    refused = cli(root, *order(tmp_path, change), code=3)
    assert refused["errors"][0]["code"] == "ELEMENT_LOCKED"
    cli(root, *order(tmp_path, dict(op="SetScene", id=opener, values=dict(memo="設定の画面。最後のボタンは、人間が加えた"))))
    if name == "ForestShop":
        # 人間が加えたステートを、AI が CLI で調べ、変え、たどる
        found = {(item["state"], item["action"], *item["targets"]) for item in cli(root, "flow", "--states", "Shop")["data"]["transitions"]}
        assert {("Top", "CallState", "Bag"), ("Bag", "ReturnState", "Top")} <= found
        cli(root, *order(tmp_path, dict(op="SetState", scene="Shop", id="Bag", values=dict(memo="人間が加えた。持ち物の一覧は、まだない"))))
        cli(root, "simulate", "--input", str(tour(tmp_path)))
    window.check_outside()
    assert "最後のボタン" in window.project.model.scenes[opener].data["memo"]
    # 仕上げたものを出力する
    export(hand, qtbot)
    window.close()
    output = root / "Output"
    moves = [(item["scene"], item["element"], item["action"], item["target"]) for item in json.loads((output / "Flow.json").read_bytes())["transitions"]]
    assert (opener, words == "Names" and "Credit" or "About", "GoToScreen" if kind == "screen" else "OpenDialog", made) in moves
    assert (output / f"Images/{kind.capitalize()}s/{made}.png").is_file()
    if name == "ForestShop":
        assert (output / "Images/States/Shop/Bag.png").is_file()
    assert cli(root, "info")["data"]["output"]["upToDate"] is True
    assert set(saving.load(root).model.scenes) > {made, opener}
    if place := os.environ.get("SFM_ACCEPTANCE"):
        shutil.copytree(output, Path(place) / name)
