"""文字、部品の画像、重ね合わせ、配置と描画に頼る警告、render コマンド。"""

import json

from PIL import Image
import pytest

from sample import FONTS, build, button, go, tree
from scene_flow_master.application import queries, rendering, saving
from scene_flow_master.cli import execute
from scene_flow_master.core import painting, text
from scene_flow_master.core.looks import look

RED, GREEN, BLUE = "#FFFF0000", "#FF00FF00", "#FF0000FF"
R, G, B = (255, 0, 0, 255), (0, 255, 0, 255), (0, 0, 255, 255)


def at(x, y, w, h, **more):
    """左上からの位置。"""
    return dict(anchorMin=[0, 1], anchorMax=[0, 1], pivot=[0, 1], position=[x, -y], sizeDelta=[w, h]) | more


def part(id, area, color=None, kind="Panel", states=None, **more):
    looks = dict(Normal=dict(background=color) if color else {}) | (states or {})
    return dict(id=id, type=kind, rect=area, styleOverrides=looks, **more)


def project(tmp_path, *items, change=None):
    def edit(files):
        files["Scenes/Screens/Title.json"] |= dict(elements=list(items), background="#FF000000", triggers=[], layouts=[])
        if change:
            change(files)
    return build(tmp_path / "Game", edit)


def draw(root, scene="Title", size=None, state=(), focus=None, hover=None, **options):
    scenery = rendering.Scenery(saving.load(root), scene, size, **options)
    for name, value in state:
        scenery.add_state(name, value)
    return scenery.image(focus and scenery.add_state(focus, "Focused"), hover and scenery.add_state(hover, "Hover"))


def warnings(root, *codes):
    return [(item.code, item.place.get("scene"), item.place.get("element")) for item in queries.validate(saving.load(root))[1] if item.code in codes]


# ---- 文字

@pytest.fixture(scope="module")
def face():
    return text.Face((FONTS / "PixelMplus12-Regular.ttf").read_bytes(), 12, 12)


def test_wrap_keeps_words_and_brackets(face):
    assert text.wrap(face, "はい、「剣」です", 36) == ["はい、", "「剣」", "です"]
    assert text.wrap(face, "はい、「剣」です", 24) == ["は", "い、", "「剣", "」で", "す"]
    assert text.wrap(face, "Yes or No", 40) == ["Yes or", "No"]
    assert text.wrap(face, "ABCDEFGH", 24) == ["ABCD", "EFGH"]
    assert text.wrap(face, "", 24) == [""]
    assert text.wrap(face, "あい", 1) == ["あ", "い"]


def words(value, **more):
    return dict(value=value, wrap=False, overflow="Visible", align="Left", verticalAlign="Top", lineSpacing=0, letterSpacing=0) | more


def test_place(face):
    assert text.place(face, words("あA\nB", align="Right", verticalAlign="Bottom", lineSpacing=2), (0, 0, 40, 40)) == ([("あA", 22, 10), ("B", 34, 26)], False)
    assert text.place(face, words("あA", align="Center", verticalAlign="Middle"), (0, 0, 40, 40)) == ([("あA", 11, 13)], False)
    assert text.place(face, words("あい", letterSpacing=3), (0, 0, 26, 14))[1] and not text.place(face, words("あい", letterSpacing=2), (0, 0, 26, 14))[1]


def test_ellipsis(face):
    assert text.place(face, words("あいうえお", overflow="Ellipsis"), (0, 0, 40, 14)) == ([("あい…", 0, 0)], True)
    lines, over = text.place(face, words("あいうえおか", overflow="Ellipsis", wrap=True), (0, 0, 36, 20))
    assert [line for line, _, _ in lines] == ["あい…"] and over


def test_bitmap_text_has_no_gray_and_doubles_exactly(face):
    small, side = face.mask("鋼の剣Ag")
    assert set(small.tobytes()) == {0, 255}
    double = text.Face((FONTS / "PixelMplus12-Regular.ttf").read_bytes(), 24, 12)
    large, wide = double.mask("鋼の剣Ag")
    assert double.height == 2 * face.height and double.advance("鋼A") == 2 * face.advance("鋼A")
    grown = small.resize((small.width * 2, small.height * 2), 0)
    assert grown.crop(grown.getbbox()).tobytes() == large.crop(large.getbbox()).tobytes()


def test_supported_characters():
    for name in ("PixelMplus12-Regular", "PixelMplus10-Regular", "MPLUS1-Regular"):
        found = text.supported((FONTS / f"{name}.ttf").read_bytes())
        assert {ord(char) for char in "Aあ亜…"} <= found and ord("😀") not in found


# ---- 画像

def test_nine_slice_keeps_corners():
    source = Image.new("RGBA", (6, 6), BLUE.replace("#FF", "#"))
    for x, y in ((0, 0), (5, 0), (0, 5), (5, 5)):
        source.putpixel((x, y), R)
    result = painting.sliced(source, (40, 20), (2, 2, 2, 2), Image.Resampling.NEAREST)
    assert sorted(count for count, _ in result.getcolors()) == [4, 796]
    assert all(result.getpixel(point) == R for point in ((0, 0), (39, 0), (0, 19), (39, 19)))
    # 四隅が収まらない大きさでも、描ける
    assert painting.sliced(source, (3, 1), (2, 2, 2, 2), Image.Resampling.NEAREST).size == (3, 1)


def test_border_order_is_left_bottom_right_top():
    source = Image.new("RGBA", (4, 4), G)
    source.paste(R, (0, 3, 4, 4))
    result = painting.sliced(source, (4, 20), (0, 1, 0, 0), Image.Resampling.NEAREST)
    assert result.getpixel((0, 19)) == R and result.getpixel((0, 18)) == G


@pytest.mark.parametrize("fit, wanted", [("Stretch", "RRBB"), ("Contain", "_RB_"), ("Cover", "RRBB"), ("Tile", "RBRB")])
def test_fit(fit, wanted):
    source = Image.new("RGBA", (10, 10), R)
    source.paste(B, (5, 0, 10, 10))
    # Contain と Cover は中央に、Tile は左下から並べる
    result = painting.fitted(source, (20, 10), fit, None, Image.Resampling.NEAREST)
    assert "".join({R: "R", B: "B", (0, 0, 0, 0): "_"}[result.getpixel((x, 5))] for x in (2, 7, 12, 17)) == wanted


def test_state_priority_falls_back_per_item(tmp_path):
    root = project(tmp_path, change=lambda files: files["Styles.json"]["styles"].update(
        S=dict(states=dict(Normal=dict(background=RED, textColor=RED), Selected=dict(background=GREEN), Hover=dict(textColor=BLUE)))))
    model = saving.load(root).model
    element = dict(style="S", styleOverrides=dict(Hover=dict(borderWidth=3)))
    found = look(model, element, {"Selected", "Hover"})
    assert (found["background"], found["textColor"], found["borderWidth"]) == (GREEN, BLUE, 3)
    assert look(model, element, {"Disabled"})["background"] == RED


# ---- 重ね合わせ

def test_order_opacity_and_visibility(tmp_path):
    image = draw(project(
        tmp_path, part("A", at(0, 0, 20, 20), RED, children=[part("B", at(5, 5, 10, 10), GREEN)]), part("C", at(10, 10, 20, 20), BLUE),
        part("D", at(50, 0, 10, 10), "#FFFFFFFF", opacity=0.5, children=[part("E", at(0, 0, 5, 5), "#FFFFFFFF", opacity=0.5)]),
        part("F", at(80, 0, 10, 10), RED, visible=False, children=[part("G", at(0, 0, 5, 5), RED)])))
    assert [image.getpixel(point) for point in ((1, 1), (6, 6), (12, 12))] == [R, G, B]
    assert image.getpixel((58, 8))[0] == 128 and image.getpixel((51, 1))[0] in range(158, 162)
    assert image.getpixel((82, 2)) == (0, 0, 0, 255)


def test_disabled_reaches_children(tmp_path):
    states = dict(Disabled=dict(background=BLUE))
    image = draw(project(tmp_path, part("A", at(0, 0, 20, 20), RED, enabled=False, children=[part("B", at(5, 5, 5, 5), RED, states=states)])))
    assert image.getpixel((6, 6)) == B


def test_scroll_area_clips(tmp_path):
    inner = part("B", at(0, 0, 100, 100), GREEN)
    image = draw(project(tmp_path, part("A", at(10, 10, 20, 20), RED, "ScrollArea", contentSize=[20, 20], children=[inner])))
    assert image.getbbox() and [image.getpixel(point) for point in ((10, 10), (29, 29), (30, 20), (20, 30), (9, 9))] == [G, G, *[(0, 0, 0, 255)] * 3]


def test_rotation_turns_left(tmp_path):
    image = draw(project(tmp_path, part("A", at(100, 100, 40, 20, pivot=[0, 0], rotation=90), RED)))
    assert image.getpixel((90, 80)) == R and image.getpixel((110, 95)) == (0, 0, 0, 255)


def listing(files):
    files["Components/ShopItem.json"]["root"] = part("Root", dict(sizeDelta=[40, 10]), RED, "Button", dict(Selected=dict(background=GREEN), Disabled=dict(background=BLUE)))
    files["Components/ShopItem.json"] |= dict(properties={"name": dict(element="Root", path="text.value", valueType="Text")}, events={})
    files["Scenes/Screens/Shop.json"]["elements"].pop()


def test_list_view_items_and_states(tmp_path):
    items = [dict(state=state) for state in ("Normal", "Selected", "Disabled")]
    image = draw(project(tmp_path, dict(id="A", type="ListView", itemComponent="ShopItem", rect=at(0, 0, 40, 40), spacing=[0, 2], sampleItems=items), change=listing))
    assert [image.getpixel((1, y)) for y in (1, 11, 13, 25)] == [R, (0, 0, 0, 255), G, B]


def test_sample_value_is_shown(tmp_path):
    def label(value, **more):
        return dict(id="A", type="Label", rect=at(0, 0, 100, 20), text=dict(value=value), **more)
    data = dict(key="money", valueType="Integer", sample=1200, format="{value} G")
    images = [draw(project(tmp_path / name, item)) for name, item in (("1", label("所持金", data=data)), ("2", label("1200 G")), ("3", label("所持金")))]
    assert images[0].tobytes() == images[1].tobytes() != images[2].tobytes()


def layered(files):
    files["Game.sfm.json"]["cursor"] = dict(focus=dict(image="Frame", fit="Frame", padding=[1, 1, 1, 1]))
    for name, x, order in (("Footer", 0, 2), ("Goods", 5, 1)):
        files[f"Scenes/Layouts/{name}.json"] = dict(type="Layout", formatVersion=1, order=order, elements=[part(f"{name}_P", at(x, 0, 10, 10), RED if order == 2 else GREEN)])
    files["Scenes/Screens/Title.json"]["layouts"] = [dict(layout="Footer", initial=True), dict(layout="Goods")]
    files["Scenes/Dialogs/Confirm.json"]["backdrop"] = "#80000000"


def test_scene_order_and_backdrop(tmp_path):
    root = project(tmp_path, change=layered)
    assert draw(root).getpixel((2, 2)) == R and draw(root).getpixel((12, 2)) == (0, 0, 0, 255)
    both = draw(root, layouts=["Footer", "Goods"])
    assert both.getpixel((7, 2)) == R and both.getpixel((12, 2)) == G
    assert draw(root, layouts=[]).getpixel((2, 2)) == (0, 0, 0, 255)
    assert draw(root, dialogs=["Confirm"]).getpixel((2, 2))[0] in (127, 128)
    assert draw(root, "Confirm", screen="Title").getpixel((2, 2))[0] in (127, 128)
    assert draw(root, "Confirm").getpixel((2, 2))[3] == 128


def test_focus_look_and_cursor(tmp_path):
    root = project(tmp_path, part("A", at(20, 20, 20, 10), RED, "Button", dict(Focused=dict(background=GREEN))), change=layered)
    assert draw(root).getpixel((25, 25)) == R
    # 枠のカーソルは、部品より 1 ずつ広い、白い画像
    image = draw(root, focus="A")
    assert image.getpixel((19, 19)) == (255, 255, 255, 255) == image.getpixel((40, 30)) and image.getpixel((41, 30)) == (0, 0, 0, 255)


# ---- 警告

def test_out_of_screen(tmp_path):
    items = (part("In", at(0, 0, 384, 216)), part("Out", at(380, 0, 5, 5), children=[part("Child", at(0, 0, 5, 5))]),
             part("Zero", at(-9, 0, 0, 5)), part("Turned", at(0, 50, 20, 20, rotation=-45)))
    assert [name for _, _, name in warnings(project(tmp_path, *items), "OUT_OF_SCREEN")] == ["Out", "Turned"]


def test_out_of_screen_uses_smallest_size(tmp_path):
    def change(files):
        files["Game.sfm.json"]["resolution"] = dict(mode="Variable", size=[384, 216], minSize=[320, 180])
    root = project(tmp_path, part("Left", at(310, 0, 20, 10)), part("Right", at(-20, 0, 20, 10, anchorMin=[1, 1], anchorMax=[1, 1])), change=change)
    assert [name for _, _, name in warnings(root, "OUT_OF_SCREEN")] == ["Left"]


def test_off_grid(tmp_path):
    items = part("On", at(8, 16, 24, 8)), part("Off", at(8, 16, 25, 8)), part("Turned", at(100, 100, 20, 20, rotation=45))
    assert warnings(project(tmp_path / "1", *items), "OFF_GRID") == []
    root = project(tmp_path / "2", *items, change=lambda files: files["Game.sfm.json"].update(snap=dict(mode="Grid", size=[8, 8])))
    assert ("OFF_GRID", "Title", "Off") in (found := warnings(root, "OFF_GRID")) and not {"On", "Turned"} & {name for _, _, name in found}


def test_text_warnings(tmp_path):
    def change(files):
        listing(files)
        files["Components/ShopItem.json"]["root"]["rect"] = dict(sizeDelta=[40, 14])

    def label(id, value):
        return dict(id=id, type="Label", rect=at(0, 0, 40, 14), text=dict(value=value))
    items = [dict(values={"name": value}) for value in ("項目", "とても長い項目", "とても長い項目")]
    root = project(tmp_path, label("Fit", "ABCDEF"), label("Long", "ABCDEFG"), label("Glyph", "😀"),
                   dict(id="List", type="ListView", itemComponent="ShopItem", rect=at(0, 0, 40, 40), sampleItems=items), change=change)
    assert [item for item in warnings(root, "TEXT_OVERFLOW") if item[1] == "Title"] == [("TEXT_OVERFLOW", "Title", "Long"), ("TEXT_OVERFLOW", "Title", "List")]
    assert warnings(root, "MISSING_GLYPH") == [("MISSING_GLYPH", "Title", "Glyph")]


def test_bitmap_font_size_must_be_multiple(tmp_path):
    label = dict(id="A", type="Label", rect=at(0, 0, 80, 40), text=dict(value="文字", size=18))
    result = execute(["validate", "--project", str(project(tmp_path, label))])
    assert [(item["code"], item["element"], item["path"]) for item in result["errors"]] == [("INVALID_VALUE", "A", "text.size")]


# ---- コマンド

def render(root, *args):
    return execute(["render", "Title", "--output", str(root.parent / "out.png"), *args, "--project", str(root)])


def test_render_command(tmp_path):
    root = project(tmp_path, part("A", at(0, 0, 10, 10), RED, "Button", dict(Pressed=dict(background=GREEN), Hover=dict(background=BLUE))))
    before = tree(root)
    pixels = []
    for args in ((), ("--press", "A"), ("--state", "A=Hover"), ("--press", "Title/A", "--hover", "A"), ("--zoom", "2", "--guides")):
        assert (result := render(root, *args))["success"], result
        with Image.open(root.parent / "out.png") as image:
            pixels.append((image.size, image.getpixel((5, 5))))
    assert pixels[:4] == [((384, 216), color) for color in (R, G, B, G)] and pixels[4][0] == (768, 432)
    assert tree(root) == before
    assert not list(root.parent.glob("*.tmp"))


@pytest.mark.parametrize("args, code", [
    (("--size", "640x360"), "INVALID_ARGUMENT"), (("--layouts", "Nothing"), "UNKNOWN_ID"), (("--dialogs", "Footer"), "UNKNOWN_ID"),
    (("--focus", "Nothing"), "UNKNOWN_ID"), (("--state", "A"), "INVALID_ARGUMENT"), (("--state", "A=Strange"), "INVALID_ARGUMENT"),
    (("--screen", "Shop"), "INVALID_ARGUMENT")])
def test_render_refuses(tmp_path, args, code):
    root = project(tmp_path, part("A", at(0, 0, 10, 10), RED))
    result = render(root, *args)
    assert not result["success"] and result["errors"][0]["code"] == code
    assert not (root.parent / "out.png").exists()


def test_render_is_repeatable_across_processes(tmp_path):
    """描き直しても、別のプロセスで描いても、同じ画像になる。"""
    import subprocess
    import sys
    root = project(tmp_path, button("A", [go("Shop")], text=dict(value="鋼の剣"), style="Basic"))
    assert render(root)["success"]
    first = (tmp_path / "out.png").read_bytes()
    done = subprocess.run([sys.executable, "-m", "scene_flow_master", "render", "Title", "--output", str(tmp_path / "2.png"), "--project", str(root), "--json"],
                          capture_output=True, encoding="utf-8")
    assert json.loads(done.stdout)["success"] and (tmp_path / "2.png").read_bytes() == first
