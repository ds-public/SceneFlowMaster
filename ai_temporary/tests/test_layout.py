"""配置の計算。期待値は、Unity の RectTransform の計算式から手で求めた。"""

import json

import pytest

from sample import build
from scene_flow_master.application import queries, saving
from scene_flow_master.core import layout
from scene_flow_master.core.problem import Problem


def rect(low, high, pivot, position, size, **more):
    return dict(anchorMin=low, anchorMax=high, pivot=pivot, position=position, sizeDelta=size, **more)


def panel(id, area, children=(), **more):
    return dict(id=id, type="Panel", rect=area, children=list(children), **more)


def rects(tmp_path, *items, change=None, size=None):
    def edit(files):
        files["Scenes/Screens/Title.json"]["elements"] = list(items)
        if change:
            change(files)
    found = queries.rects(saving.load(build(tmp_path / "Game", edit)), "Title", size)
    return {item["id"]: (item["position"], item["size"]) for item in found["elements"]}


# 親は 384×216。(配置, 左下, 大きさ)
CASES = {
    "中央の点": (rect([0.5, 0.5], [0.5, 0.5], [0.5, 0.5], [10, -20], [40, 16]), [182, 80], [40, 16]),
    "左上の点": (rect([0, 1], [0, 1], [0, 1], [8, -8], [50, 20]), [8, 188], [50, 20]),
    "右下の点": (rect([1, 0], [1, 0], [1, 0], [-4, 6], [30, 10]), [350, 6], [30, 10]),
    "横の伸縮": (rect([0, 0], [1, 0], [0.5, 0], [0, 4], [-32, 20]), [16, 4], [352, 20]),
    "一部の範囲の伸縮": (rect([0.25, 0.5], [0.75, 1], [0, 1], [5, -6], [-10, -12]), [101, 114], [182, 96]),
    "範囲外のピボット": (rect([0, 0], [0, 0], [-0.5, 1.5], [100, 100], [40, 20]), [120, 70], [40, 20]),
    "負の大きさは 0": (rect([0, 0], [1, 0], [0.5, 0], [0, 0], [-500, 10]), [192, 0], [0, 10]),
    "左回りに 90 度": (rect([0, 0], [0, 0], [0, 0], [100, 50], [40, 20], rotation=90), [80, 50], [20, 40]),
    "30 度": (rect([0, 0], [0, 0], [0.5, 0.5], [100, 100], [40, 20], rotation=30), [77.679, 81.34], [44.641, 37.321]),
    "端のピボットで 180 度": (rect([0, 0], [0, 0], [1, 0], [100, 50], [40, 20], rotation=180), [100, 30], [40, 20]),
    "拡大": (rect([0, 0], [0, 0], [0.5, 0.5], [100, 100], [10, 20], scale=[2, 3]), [90, 70], [20, 60]),
}


@pytest.mark.parametrize("area, position, size", CASES.values(), ids=CASES)
def test_rect_transform(tmp_path, area, position, size):
    assert rects(tmp_path, panel("A", area))["A"] == (position, size)


def test_children_follow_scale_then_rotation(tmp_path):
    child = panel("B", rect([1, 1], [1, 1], [1, 1], [0, 0], [10, 20]))
    outer = panel("A", rect([0, 0], [0, 0], [0.5, 0.5], [100, 100], [40, 40], rotation=90, scale=[2, 1]), [child])
    found = rects(tmp_path, outer)
    assert found == {"A": ([80, 60], [40, 80]), "B": ([80, 120], [20, 20])}


def test_grandchildren(tmp_path):
    inner = panel("C", rect([0, 0], [1, 1], [0.5, 0.5], [0, 0], [-4, -4]))
    middle = panel("B", rect([0, 0], [0, 0], [0, 0], [10, 0], [20, 10], rotation=90), [inner])
    # B は A の中で x 0〜10、y 0〜20。C はその 2 ずつ内側。A の倍率 2 が全体に及ぶ
    found = rects(tmp_path, panel("A", rect([0, 0], [0, 0], [0, 0], [50, 50], [40, 40], scale=[2, 2]), [middle]))
    assert found["B"] == ([50, 50], [20, 40]) and found["C"] == ([54, 54], [12, 32])


SIZES = [(10, 10), (20, 6), (10, 8), (10, 10)]
ARRANGE = {
    # 余白は左 1、下 2、右 3、上 4
    "Horizontal TopLeft": (("Horizontal", [2, 0], 1, "TopLeft"), [(1, 86), (13, 90), (35, 88), (47, 86)]),
    "Vertical BottomRight": (("Vertical", [0, 5], 1, "BottomRight"), [(87, 41), (77, 30), (87, 17), (87, 2)]),
    "Grid TopLeft": (("Grid", [2, 3], 2, "TopLeft"), [(1, 86), (13, 90), (1, 75), (13, 73)]),
    "Grid MiddleCenter": (("Grid", [2, 4], 3, "MiddleCenter"), [(27, 51), (39, 53), (61, 52), (27, 37)]),
}


@pytest.mark.parametrize("options, wanted", ARRANGE.values(), ids=ARRANGE)
def test_arrange(options, wanted):
    kind, spacing, columns, align = options
    assert layout.arrange(kind, SIZES, (100, 100), (1, 2, 3, 4), spacing, columns, align) == wanted


def test_arrange_skips_hidden_and_ignores_position(tmp_path):
    items = [panel(id, dict(sizeDelta=[10, 10], position=[99, 99]), **more) for id, more in (("B", {}), ("C", dict(visible=False)), ("D", {}))]
    found = rects(tmp_path, panel("A", rect([0, 0], [0, 0], [0, 0], [0, 0], [100, 20]), items, arrange="Horizontal", spacing=[2, 0]))
    assert found["B"] == ([0, 10], [10, 10]) and found["D"] == ([12, 10], [10, 10]) and "C" not in found


def test_scroll_area_starts_at_top_left(tmp_path):
    child = panel("B", rect([0, 1], [0, 1], [0, 1], [0, 0], [10, 10]))
    area = dict(id="A", type="ScrollArea", rect=rect([0, 0], [0, 0], [0, 0], [20, 20], [50, 40]), contentSize=[50, 100], children=[child])
    assert rects(tmp_path, area)["B"] == ([20, 50], [10, 10])


def variable(files):
    files["Game.sfm.json"]["resolution"] = dict(mode="Variable", size=[384, 216], minSize=[320, 180])


def test_variable_size(tmp_path):
    items = panel("A", CASES["横の伸縮"][0]), panel("B", rect([1, 1], [1, 1], [1, 1], [0, 0], [10, 10]))
    found = rects(tmp_path, *items, change=variable, size=[640, 360])
    assert found == {"A": ([16, 4], [608, 20]), "B": ([630, 350], [10, 10])}


def test_size_is_checked(tmp_path):
    with pytest.raises(Problem, match="解像度固定"):
        rects(tmp_path / "1", size=[640, 360])
    with pytest.raises(Problem, match="最小の広さ"):
        rects(tmp_path / "2", change=variable, size=[319, 180])


TAB = dict(type="TabButton", group="G")
# 左下から 100×40。倍率 0.5
SHRINK = {
    "中央": (dict(type="Button"), 0, [50, 35], [50, 20]),
    "指定なら左上のピボット": (dict(type="Button", scaleFromCenter=False), 0, [25, 45], [50, 20]),
    "タブも中央": (TAB, 0, [50, 35], [50, 20]),
    "ほかの種類はピボット": (dict(type="CheckBox"), 0, [25, 45], [50, 20]),
    # ピボット (25, 65) の周りに 90 度回した、x 25〜65、y 65〜165 の中央
    "回していても中央": (dict(type="Button"), 90, [35, 90], [20, 50]),
}


@pytest.mark.parametrize("kind, rotation, position, size", SHRINK.values(), ids=SHRINK)
def test_state_scale_center(tmp_path, kind, rotation, position, size):
    """状態の倍率は、ボタンでは部品の中央を中心に掛ける。"""
    place = rect([0, 0], [0, 0], [0, 1], [25, 65], [100, 40], rotation=rotation)
    part = dict(id="A", rect=place, styleOverrides=dict(Normal=dict(scale=0.5))) | kind
    assert rects(tmp_path, part)["A"] == (position, size)


@pytest.mark.parametrize("middle", [True, False])
def test_arranging_keeps_scaled_button(tmp_path, middle):
    """倍率を掛けたボタンも、親を変えたときに、見た目の位置と大きさを保つ。"""
    part = dict(id="A", type="Button", scaleFromCenter=middle, rect=rect([0, 0], [0, 0], [0, 1], [25, 65], [100, 40]), styleOverrides=dict(Normal=dict(scale=0.5)))
    outer = panel("P", rect([1, 1], [1, 1], [1, 1], [-10, -10], [80, 60], scale=[2, 2]))
    root = build(tmp_path / "Game", lambda files: files["Scenes/Screens/Title.json"].update(elements=[part, outer], triggers=[]))

    def now():
        return next(item for item in queries.rects(saving.load(root), "Title")["elements"] if item["id"] == "A")
    before = now()
    raw = json.dumps(dict(type="Operations", formatVersion=1, operations=[dict(op="MoveElement", scene="Title", id="A", parent="P")]))
    saving.apply(root, raw.encode(), [])
    after = now()
    assert (after["position"], after["size"]) == (before["position"], before["size"])
