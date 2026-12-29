"""すべての部品と状態の見本を、2 つの解像度で作り、ai_temporary/gallery/ に PNG を出力する。人間が目で確かめるために使う。

プロジェクトの作成、素材の取り込み、描画は、すべて CLI で行う。
"""

import json
from pathlib import Path
import shutil
import sys

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scene_flow_master.cli import execute  # noqa: E402

STATES = ("Normal", "Selected", "Focused", "Hover", "Pressed", "Disabled")
PAGES = (("Label", "Image", "Panel", "Placeholder", "Button", "TabButton", "CheckBox", "RadioButton"),
         ("Slider", "ProgressBar", "TextInput", "DropDown", "ScrollArea", "ListView", "Component"))


def run(*args):
    result = execute([str(value) for value in args])
    if not result["success"]:
        raise SystemExit(json.dumps(result, ensure_ascii=False, indent=1))
    return result


def frame(path, unit):
    """9 スライスの枠。四隅が崩れると分かるように、角に印を付ける。"""
    image = Image.new("RGBA", (12, 12), "#FFFFFFFF")
    draw = ImageDraw.Draw(image)
    draw.rectangle((1, 1, 10, 10), fill="#707070FF")
    for x in (0, 11):
        for y in (0, 11):
            image.putpixel((x, y), (0, 0, 0, 0))
    for x in (2, 9):
        for y in (2, 9):
            image.putpixel((x, y), (255, 208, 64, 255))
    image.resize((12 * unit, 12 * unit), 0).save(path)


def picture(path, unit):
    """上下と左右の違いが分かる、16×12 の絵。"""
    image = Image.new("RGBA", (16, 12), "#3070C0FF")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 8, 15, 11), fill="#40A050FF")
    draw.rectangle((11, 1, 13, 3), fill="#FFE040FF")
    draw.polygon([(1, 8), (5, 3), (9, 8)], fill="#A07050FF")
    image.resize((16 * unit, 12 * unit), 0).save(path)


def hand(path, unit):
    image = Image.new("RGBA", (9, 9))
    ImageDraw.Draw(image).polygon([(0, 0), (8, 4), (0, 8)], fill="#FFE040FF", outline="#000000FF")
    image.resize((9 * unit, 9 * unit), 0).save(path)


def make(folder, size, unit, font, font_size):
    project, sources = folder / "Project", folder / "Sources"
    sources.mkdir(parents=True)
    run("create-project", project, "--mode", "fixed", "--size", "x".join(map(str, size)), "--name", "見本")
    frame(sources / "Frame.png", unit)
    picture(sources / "Picture.png", unit)
    hand(sources / "Hand.png", unit)
    fonts = ROOT / "scene_flow_master/fonts"
    base = ("--base-size", font_size) if font.startswith("Pixel") else ()
    run("import", fonts / f"{font}.ttf", "--kind", "font", "--id", "Main", "--final", *base, "--project", project)
    run("import", sources / "Frame.png", "--kind", "image", "--border", ",".join([str(4 * unit)] * 4), "--project", project)
    run("import", sources / "Picture.png", sources / "Hand.png", "--kind", "image", "--project", project)

    def rect(x, y, w, h, **more):
        """左上からの位置。"""
        return dict(anchorMin=[0, 1], anchorMax=[0, 1], pivot=[0, 1], position=[x * unit, -y * unit], sizeDelta=[w * unit, h * unit]) | more

    def label(id, x, y, w, h, value, **more):
        return dict(id=id, type="Label", rect=rect(x, y, w, h), text=dict(value=value, overflow="Clip") | more)

    def part(kind, id, x, y):
        item = dict(id=id, type=kind, rect=rect(x, y, 48, 18), style="Parts")
        words = dict(text=dict(value="文字"))
        more = dict(
            Label=words, Button=words, Placeholder=words, Image=dict(image="Picture", fit="Contain"), Panel={}, ProgressBar={},
            TabButton=words | dict(group=id, selected=False), CheckBox=words | dict(checked=False), Slider=dict(value=0.4),
            RadioButton=words | dict(group=id, value="a"), TextInput=dict(value="名前"),
            DropDown=dict(options=[dict(id="A", text="ABC")], selected="A"), Component=dict(component="Item", overrides={"name": "項目"}),
            ScrollArea=dict(contentSize=[48 * unit, 40 * unit], children=[label(f"{id}_In", 4, 3, 40, 14, "中身")]),
            ListView=dict(itemComponent="Item", sampleItems=[dict(values={"name": f"項{n}"}) for n in range(3)]))[kind]
        if kind in ("Slider", "ProgressBar"):
            item["rect"] = rect(x, y + 4, 48, 10)
        if kind in ("ListView", "Component"):
            del item["style"]  # 見た目は、中の部品が持つ
        chosen = dict(TabButton="selected", CheckBox="checked", RadioButton="selected").get(kind)
        if chosen and id.endswith("_Selected"):
            more = more | {chosen: True}
        return item | more

    operations = [
        dict(op="SetProject", values=dict(font=dict(asset="Main", size=font_size), cursor=dict(focus=dict(
            image="Hand", fit="Point", anchor=[0, 0.5], pivot=[1, 0.5], offset=[2 * unit, 0])))),
        dict(op="SetStyle", id="Parts", values=dict(states=dict(
            Normal=dict(image="Frame", tint="#FF6080B0", textColor="#FFFFFFFF", fillColor="#FF80E0FF"),
            Selected=dict(tint="#FF50C080"), Focused=dict(tint="#FFE0B040"), Hover=dict(textColor="#FFFFE040", tint="#FF90B0E8"),
            Pressed=dict(tint="#FF304060", scale=0.9), Disabled=dict(opacity=0.4, tint="#FF808080")))),
        dict(op="CreateComponent", id="Item", values=dict(
            root=dict(id="Root", type="Button", style="Parts", rect=dict(sizeDelta=[48 * unit, 18 * unit]), text=dict(value="")),
            properties={"name": dict(element="Root", path="text.value", valueType="Text")}))]
    renders = []
    for number, kinds in enumerate(PAGES, 1):
        screen = f"Parts{number}"
        operations.append(dict(op="CreateScene", kind="Screen", id=screen, values=dict(background="#FF182030")))
        items = [label(f"Head_{state}", 74 + 52 * n, 3, 50, 14, state) for n, state in enumerate(STATES)]
        states = []
        for row, kind in enumerate(kinds):
            items.append(label(f"Name_{kind}", 4, 22 + 24 * row, 68, 14, kind))
            for column, state in enumerate(STATES):
                id = f"{kind}_{state}"
                items.append(part(kind, id, 74 + 52 * column, 20 + 24 * row))
                if state != "Selected" or kind not in ("TabButton", "CheckBox", "RadioButton"):
                    states += ["--state", f"{id}={state}"]
        operations += [dict(op="AddElement", scene=screen, element=item) for item in items]
        renders.append((screen, states))

    # 画像の表示方法、9 スライス、文字の配置、回転、整列、カーソル
    operations.append(dict(op="CreateScene", kind="Screen", id="Details", values=dict(background="#FF182030")))
    items = []
    for n, fit in enumerate(("Stretch", "Contain", "Cover", "Slice", "Tile")):
        items += [label(f"Fit_{fit}", 4 + 46 * n, 2, 44, 14, fit),
                  dict(id=f"Image_{fit}", type="Image", image="Frame" if fit == "Slice" else "Picture", fit=fit, rect=rect(4 + 46 * n, 17, 40, 40))]
    for n, (w, h) in enumerate(((12, 12), (24, 12), (12, 40), (60, 30))):
        items.append(dict(id=f"Slice{n}", type="Image", image="Frame", fit="Slice", rect=rect((238, 254, 238, 282)[n], (17, 17, 32, 17)[n], w, h)))
    look = dict(Normal=dict(borderColor="#FF5080A0", borderWidth=unit))
    for n, (across, down) in enumerate(((a, d) for d in ("Top", "Middle", "Bottom") for a in ("Left", "Center", "Right"))):
        items.append(dict(id=f"Align{n}", type="Label", styleOverrides=look, rect=rect(4 + 40 * (n % 3), 64 + 22 * (n // 3), 38, 20),
                          text=dict(value="あA", align=across, verticalAlign=down)))
    for n, (way, wrap) in enumerate((("Visible", False), ("Clip", False), ("Ellipsis", False), ("Ellipsis", True))):
        items.append(dict(id=f"Over{n}", type="Label", styleOverrides=look, rect=rect(130, 64 + 17 * n, 76, 14 if n < 3 else 28),
                          text=dict(value="「銅の剣」を買いますか？ Yes / No", overflow=way, wrap=wrap)))
    items += [
        dict(id="Turn", type="Panel", style="Parts", rect=rect(300, 100, 60, 40, pivot=[0.5, 0.5], position=[332 * unit, -92 * unit], rotation=20),
             children=[dict(id="TurnIn", type="Button", style="Parts", rect=dict(sizeDelta=[40 * unit, 18 * unit], rotation=-20), text=dict(value="回転"))]),
        dict(id="Grid", type="Panel", style="Parts", arrange="Grid", columns=3, padding=[4 * unit] * 4, spacing=[2 * unit] * 2,
             rect=rect(4, 136, 120, 48), children=[
                 dict(id=f"Cell{n}", type="Button", style="Parts", rect=dict(sizeDelta=[34 * unit, 18 * unit]), text=dict(value=str(n))) for n in range(5)]),
        dict(id="Round", type="Button", rect=rect(140, 150, 70, 24), text=dict(value="角の丸み"), styleOverrides=dict(Normal=dict(
            background="#FF305080", borderColor="#FFFFFFFF", borderWidth=unit, cornerRadius=8 * unit))),
        dict(id="Start", type="Button", style="Parts", rect=rect(240, 150, 60, 20), text=dict(value="開始")),
        dict(id="Wide", type="Panel", rect=dict(anchorMin=[0, 0], anchorMax=[1, 0], pivot=[0.5, 0], position=[0, 4 * unit], sizeDelta=[-8 * unit, 20 * unit]),
             style="Parts", children=[label("WideText", 8, 3, 300, 14, "左右に伸縮する枠。左右の余白は 4")])]
    operations += [dict(op="AddElement", scene="Details", element=item) for item in items]
    renders.append(("Details", ["--focus", "Start"]))

    # ダイアログとトーストの重なり
    operations += [
        dict(op="CreateScene", kind="Dialog", id="Confirm", values=dict(backdrop="#A0000000", results=[dict(id="Yes"), dict(id="No")], cancelResult="No")),
        dict(op="AddElement", scene="Confirm", element=dict(id="Box", type="Panel", style="Parts", rect=dict(sizeDelta=[200 * unit, 90 * unit]), children=[
            dict(id="Ask", type="Label", rect=rect(10, 10, 180, 40), text=dict(value="「銅の剣」を買いますか？\n所持金は 1,200 ゴールドです。")),
            *(dict(id=id, type="Button", style="Parts", rect=rect(x, 62, 70, 20), text=dict(value=text),
                   interactions=[dict(id=f"{id}_Click", event="Click", actions=[dict(action="CloseDialog", result=id)])])
              for id, x, text in (("Yes", 25, "はい"), ("No", 105, "いいえ")))])),
        dict(op="CreateScene", kind="Toast", id="Saved", values=dict(rect=rect(280, 8, 96, 22))),
        dict(op="AddElement", scene="Saved", element=dict(id="Text", type="Label", style="Parts", text=dict(value="保存しました", align="Center"),
                                                          rect=dict(anchorMin=[0, 0], anchorMax=[1, 1], sizeDelta=[0, 0]))),
        dict(op="SetProject", values=dict(startScreen="Parts1"))]
    renders.append(("Details", ["--dialogs", "Confirm", "--toasts", "Saved", "--focus", "Yes"]))
    source = folder / "Operations.json"
    source.write_text(json.dumps(dict(type="Operations", formatVersion=1, operations=operations), ensure_ascii=False, indent=1), "utf-8")
    run("apply", "--input", source, "--project", project)
    zoom = 1 if unit > 2 else 3
    for number, (screen, options) in enumerate(renders, 1):
        run("render", screen, "--output", folder / f"{number}-{screen}.png", "--zoom", zoom, *options, "--project", project)
    return run("validate", "--project", project)


OPTIONS = {"384x216": ((384, 216), 1, "PixelMplus12-Regular", 12), "1600x900": ((1600, 900), 4, "MPLUS1-Regular", 36)}


def main():
    folder = ROOT / "ai_temporary/gallery"
    if folder.exists():
        shutil.rmtree(folder)
    for name, options in OPTIONS.items():
        result = make(folder / name, *options)
        print(name, result["data"], *(f"{item['code']} {item.get('scene')}/{item.get('element')} {item['message']}" for item in result["warnings"]), sep="\n  ")


if __name__ == "__main__":
    main()
