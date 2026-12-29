"""試験用の制作プロジェクト。検証のエラーがなく、分岐、結果、上書き、タブを含む。"""

import copy
import json
from pathlib import Path
import shutil
import wave

from PIL import Image

FONTS = Path(__file__).resolve().parents[2] / "scene_flow_master/fonts"
RECT = {"sizeDelta": [40, 16]}


def at(x, y):
    """中央からの位置。"""
    return dict(RECT, position=[x, y])


def button(id, actions, rect=RECT, **more):
    return dict(id=id, type="Button", rect=rect, interactions=[dict(id=f"{id}_Click", event="Click", actions=actions)], **more)


def go(screen, **more):
    return dict(action="GoToScreen", screen=screen, **more)


def dialog(name):
    return dict(action="OpenDialog", dialog=name)


FILES = {
    "Game.sfm.json": dict(
        type="SceneFlowProject", formatVersion=1, name="試験", resolution=dict(mode="Fixed", size=[384, 216]),
        startScreen="Title", font=dict(asset="Main", size=12), se=dict(submit="Decide")),
    "Styles.json": dict(
        type="StyleList", formatVersion=1,
        styles={"Basic": dict(name="基本", states=dict(Normal=dict(image="Frame", textColor="#ffffff")))},
        tweenPresets={"Fade": dict(tweens=dict(enter=[dict(property="opacity", value=0)]))}),
    "Assets.json": dict(type="AssetList", formatVersion=1, assets={
        "Main": dict(kind="Font", path="Assets/Fonts/Main.ttf", render="Bitmap", baseSize=12),
        "Frame": dict(kind="Image", path="Assets/Images/Frame.png", border=[2, 2, 2, 2]),
        "Decide": dict(kind="Se", path="Assets/Se/Decide.wav")}),
    "Components/ShopItem.json": dict(
        type="Component", formatVersion=1,
        root=dict(id="Root", type="Panel", rect=RECT, children=[
            dict(id="Name", type="Label", rect=RECT), dict(id="Buy", type="Button", rect=RECT)]),
        properties={"name": dict(element="Name", path="text.value", valueType="Text")},
        events={"Buy": dict(element="Buy", event="Click")}),
    "Scenes/Screens/Title.json": dict(
        type="Screen", formatVersion=1, name="タイトル",
        layouts=[dict(layout="Footer", initial=True, overrides={"Back_Click": [dict(action="Quit")]})],
        triggers=[dict(id="Wait", event="Timer", seconds=30, actions=[go("Shop", history="Replace")])],
        elements=[dict(id="Menu", type="Panel", rect=RECT, children=[
            button("Start", [dict(action="PlaySe", asset="Decide"), dict(action="Branch", cases=[
                dict(name="データあり", actions=[dict(dialog("Confirm"), results={
                    "Yes": [dict(action="ShowToast", toast="Saved", text={"Text": "読み込みました"}), go("Shop")]})]),
                dict(name="データなし", actions=[go("Shop")])])], style="Basic")])]),
    "Scenes/Screens/Shop.json": dict(
        type="Screen", formatVersion=1, layouts=[dict(layout="Footer", initial=True), dict(layout="Goods")],
        elements=[
            dict(id="Tab", type="TabButton", rect=at(-60, 0), group="Tabs", layout="Goods"),
            dict(id="Item", type="Component", component="ShopItem", rect=RECT, overrides={"name": "銅の剣"},
                 interactions=[dict(id="Item_Buy", event="Buy", actions=[dialog("Confirm")])])]),
    "Scenes/Layouts/Footer.json": dict(
        type="Layout", formatVersion=1, elements=[button("Back", [dict(action="GoBack")], at(0, -60))]),
    "Scenes/Layouts/Goods.json": dict(
        type="Layout", formatVersion=1, elements=[
            dict(id="List", type="ListView", itemComponent="ShopItem", rect=at(0, 60), sampleItems=[dict(values={"name": "鋼の剣"})]),
            button("Close", [dict(action="CloseLayout")], at(60, 60))]),
    "Scenes/Dialogs/Confirm.json": dict(
        type="Dialog", formatVersion=1, results=[dict(id="Yes"), dict(id="No")], cancelResult="No",
        elements=[button("Yes", [dict(action="CloseDialog", result="Yes")], at(-30, 0)),
                  button("No", [dict(action="CloseDialog", result="No")], at(30, 0))]),
    "Scenes/Toasts/Saved.json": dict(
        type="Toast", formatVersion=1, rect=RECT, elements=[dict(id="Text", type="Label", rect=RECT)]),
}


def build(root, change=None):
    """root に作る。change は、書き出す前の内容（ファイル名と JSON の表）を変える関数。"""
    files = copy.deepcopy(FILES)
    if change:
        change(files)
    for name in ("Fonts", "Images", "Se"):
        (root / "Assets" / name).mkdir(parents=True)
    shutil.copyfile(FONTS / "PixelMplus12-Regular.ttf", root / "Assets/Fonts/Main.ttf")
    Image.new("RGBA", (8, 8), "white").save(root / "Assets/Images/Frame.png")
    with wave.open(str(root / "Assets/Se/Decide.wav"), "wb") as sound:
        sound.setparams((1, 2, 8000, 0, "NONE", ""))
        sound.writeframes(bytes(200))
    for name, data in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False), "utf-8", newline="\n")
    return root


def tree(root):
    """制作ファイルの内容。管理用のフォルダは除く。"""
    return {path.relative_to(root).as_posix(): path.read_bytes() for path in sorted(root.rglob("*"))
            if path.is_file() and ".SceneFlowMaster" not in path.parts}
