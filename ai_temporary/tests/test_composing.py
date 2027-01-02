"""シーン編集の計算。操作列を当てはめた結果の、画面の上での位置で確かめる。"""

from pathlib import Path
import random

import pytest

from sample import build
from scene_flow_master.adapters import images
from scene_flow_master.application import composing, rendering, saving
from scene_flow_master.application.easel import Easel
from scene_flow_master.application.session import Session
from scene_flow_master.core import states
from scene_flow_master.core import layout
from scene_flow_master.core.model import elements
from scene_flow_master.core.problem import Problem
from scene_flow_master.core.stage import Stage

SAMPLES = Path(__file__).resolve().parents[2] / "Samples"


@pytest.fixture
def session(tmp_path):
    found = Session(saving.load(build(tmp_path / "Game")))
    yield found
    found.discard()


def scene(session, id="Title"):
    return session.project.model.scenes[id]


def stage(session, id="Title"):
    return Stage(session.project.model, scene(session, id), (384, 216), hidden=True)


def node(session, id, where="Title"):
    return next(item for item in stage(session, where).walk() if item.key == id)


def box(session, id, where="Title"):
    found = node(session, id, where)
    return layout.bounds(found.matrix, found.size)


def add(session, *items, where="Title", parent=None):
    session.edit([composing.add_element(scene(session, where), item, parent) for item in items], "")


def part(id, x=0, y=0, w=40, h=20, type="Panel", **more):
    rect = dict(position=[x, y], sizeDelta=[w, h]) | more.pop("rect", {})
    return dict(id=id, type=type, rect=rect, **more)


def near(a, b, gap=0.01):
    assert all(abs(x - y) <= gap for x, y in zip(a, b, strict=True)), (a, b)


def element(session, id, where="Title"):
    return next(item for _, item in elements(scene(session, where)) if item["id"] == id)


def random_tree(session, seed):
    """回転、拡大、伸縮、ずれたピボットの重なった親子。"""
    pick = random.Random(seed)

    def rect(size):
        low, high = [pick.choice([0, 0.5, 1]) for _ in "xy"], None
        high = [pick.choice([value, 1]) for value in low]
        return dict(anchorMin=low, anchorMax=high, pivot=[pick.choice([0, 0.25, 0.5, 1]) for _ in "xy"], position=[pick.randint(-20, 20) for _ in "xy"],
                    sizeDelta=[size, size / 2], rotation=pick.choice([0, 30, -75]), scale=[pick.choice([1, 1.5, 0.5]) for _ in "xy"])
    add(session, dict(id="Outer", type="Panel", rect=rect(160), children=[dict(id="Inner", type="Panel", rect=rect(80), children=[dict(id="Leaf", type="Panel", rect=rect(40))])]))


@pytest.mark.parametrize("seed", range(12))
def test_move_resize_turn_in_any_parent(session, seed):
    random_tree(session, seed)
    before = node(session, "Leaf")
    corners = layout.corners(before.matrix, before.size)
    session.edit(composing.set_rects(scene(session), composing.moved(stage(session), [before], 7, -3)), "")
    after = node(session, "Leaf")
    near(sum(layout.corners(after.matrix, after.size), ()), [value + move for spot in corners for value, move in zip(spot, (7, -3))])
    for side in ((-1, -1), (1, 1), (1, 0), (0, -1)):
        now = node(session, "Leaf")
        still = [(1 - way) / 2 * size for way, size in zip(side, now.size)]
        fixed = layout.apply(now.matrix, still)
        session.edit(composing.set_rects(scene(session), composing.resized(stage(session), now, side, 5 * (side[0] or 1), 4 * (side[1] or 1))), "")
        then = node(session, "Leaf")
        near(layout.apply(then.matrix, [(1 - way) / 2 * size for way, size in zip(side, then.size)]), fixed, 0.02)
    now = node(session, "Leaf")
    center = composing.pivot_of(now)
    start, end = (center[0] + 10, center[1]), (center[0], center[1] + 10)
    rects = composing.turned(stage(session), now, start, end)
    session.edit(composing.set_rects(scene(session), rects), "")
    near(composing.pivot_of(node(session, "Leaf")), center)
    assert (float(element(session, "Leaf")["rect"]["rotation"]) - float(now.element["rect"]["rotation"]) - 90) % 360 in (0, 360)


def test_replaced_shows_the_same_as_the_edit(session):
    random_tree(session, 3)
    rects = composing.moved(stage(session), [node(session, "Inner")], 11, 5)
    shown = Stage(session.project.model, composing.replaced(scene(session), rects), (384, 216), hidden=True)
    session.edit(composing.set_rects(scene(session), rects), "")
    for a, b in zip(shown.walk(), stage(session).walk(), strict=True):
        near(a.matrix, b.matrix)


def test_smallest_size_and_ratio(session):
    add(session, part("A", w=40, h=20))
    values = composing.resized(stage(session), node(session, "A"), (1, 1), -500, -500)["A"]
    assert values["sizeDelta"] == [1, 1]
    values = composing.resized(stage(session), node(session, "A"), (1, 1), 40, 0, True)["A"]
    assert values["sizeDelta"] == [80, 40]


def test_zero_scale_is_refused(session):
    add(session, part("A", rect=dict(scale=[0, 1]), children=[part("B")]))
    with pytest.raises(Problem):
        composing.moved(stage(session), [node(session, "B")], 1, 1)


def test_snap(session):
    add(session, part("A", x=-100, y=50), part("B", x=30, y=0), part("Hidden", x=0, y=33, visible=False))
    spots = composing.lines(stage(session), [node(session, "A")])
    now = box(session, "A")
    # B の左端に、左端が合う
    (dx, dy), hits = composing.snapped(now, (129, 0.4), spots, (8, 8), 4)
    assert now[0] + dx == box(session, "B")[0] and (0, box(session, "B")[0]) in hits
    # 近くに線がなければ、左下の端がグリッドに載る。隠した部品には合わせない
    (dx, dy), hits = composing.snapped(now, (31, -25), ([], []), (8, 8), 4)
    assert not hits and (now[0] + dx) % 8 == 0 and (now[1] + dy) % 8 == 0
    assert box(session, "Hidden")[1] not in spots[1]
    # 動かさない軸は、そのまま
    assert composing.snapped(now, (31, 5), ([], []), (8, 8), 4, ((2,), ()))[0][1] == 0


@pytest.mark.parametrize("across", composing.SPOTS)
@pytest.mark.parametrize("down", composing.SPOTS)
def test_anchor_keeps_place(session, across, down):
    add(session, part("A", x=13, y=-21))
    before = box(session, "A")
    for pivot in (False, True):
        session.edit([composing.set_anchor(scene(session), "A", across, down, pivot)], "")
        near(box(session, "A"), before)
        assert composing.anchor_names(element(session, "A")["rect"]) == (across, down)
    rect = element(session, "A")["rect"]
    for axis in (0, 1):
        if composing.stretched(rect, axis):
            low, high = composing.insets(rect, axis)
            near((low, high), (before[axis], (384, 216)[axis] - before[axis + 2]))
            session.edit([composing.set_element(scene(session), "A", rect=composing.from_insets(rect, axis, 10, 20))], "")
            near((box(session, "A")[axis], box(session, "A")[axis + 2]), (10, (384, 216)[axis] - 20))


def test_every_kind_can_be_added(session):
    project = session.project
    sources = dict(Image="Frame", ListView="ShopItem", Prefab="ShopItem")
    for where in ("Title", "Confirm"):
        for kind in composing.kinds(project.model, scene(session, where)):
            found = composing.new_element(session.project, scene(session, where), kind, sources.get(kind))
            found = composing.placed(stage(session, where), found, None, (100, 100))
            add(session, found, where=where)
            assert found["rect"]["position"][0] == int(found["rect"]["position"][0])
    assert len(composing.kinds(project.model, scene(session))) == 17
    names = composing.names(scene(session))
    assert len({name.casefold() for name in names}) == len(names)
    with pytest.raises(Problem):
        composing.new_element(project, scene(session), "Image")


def test_paste_and_duplicate(session):
    add(session, part("A", type="Button"), part("B", y=-30, type="Button", navigation=dict(up="A", down="Start"), locked=True))
    items = composing.copied(session.project, scene(session), ["B", "A"])
    assert [item["id"] for item in items] == ["A", "B"] and "locked" not in items[1]
    made, ids = composing.pasted(session.project, scene(session), items, shift=(8, -8))
    session.edit(made, "")
    assert not {"A", "B"} & set(ids) and element(session, ids[1])["navigation"] == element(session, "B")["navigation"] | dict(up=ids[0])
    assert element(session, ids[0])["rect"]["position"] == [8, -8]
    # 別のシーンへ貼ると、写した先にない移動先は自動に戻る
    made, ids = composing.pasted(session.project, scene(session, "Shop"), items)
    session.edit(made, "")
    assert ids == ["A", "B"] and element(session, "B", "Shop")["navigation"]["down"] == "Auto"
    # 親の中で、元のすぐ手前に複製する
    order = [item["id"] for item in scene(session).data["elements"]]
    made, ids = composing.duplicated(session.project, scene(session), ["Menu", "Start", "B"], (8, -8))
    session.edit(made, "")
    assert len(ids) == 2 and [item["id"] for item in scene(session).data["elements"]][:2] == ["Menu", ids[0]]
    assert len(scene(session).data["elements"]) == len(order) + 2
    actions = element(session, ids[0])["children"][0]["interactions"]
    assert actions and actions[0]["id"] != "Start_Click"


def test_paste_into_prefab_drops_actions(session):
    items = composing.copied(session.project, scene(session), ["Start"])
    prefab = session.project.model.prefabs["ShopItem"]
    made, ids = composing.pasted(session.project, prefab, items, "Root")
    session.edit(made, "")
    assert ids[0] in composing.names(session.project.model.prefabs["ShopItem"])


def test_delete_clears_references_first(session):
    add(session, part("A", type="Button"), part("B", type="Button", navigation=dict(up="A")))
    session.edit([composing.set_document(scene(session), focus=dict(initial="A"))], "")
    session.edit(composing.delete(scene(session), ["A", "Menu", "Start"]), "")
    assert composing.names(scene(session)) == ["B"] and scene(session).data["focus"]["initial"] is None
    assert element(session, "B")["navigation"]["up"] == "Auto"


def test_move_into(session):
    add(session, *(part(id) for id in "ABCDE"))

    def order(items):
        return "".join(item["id"] for item in items if len(item["id"]) == 1)
    for ids, index, wanted in ((["A", "B"], 5, "CDABE"), (["E", "C"], 1, "CEDAB"), (["C", "B"], 3, "ECBDA"), (["A"], None, "ECBDA")):
        # 先頭には Menu がある
        session.edit(composing.move_into(scene(session), ids, None, index), "")
        assert order(scene(session).data["elements"]) == wanted, (ids, index)
    before = box(session, "A")
    session.edit(composing.move_into(scene(session), ["A", "B"], "Menu", 0), "")
    assert order(element(session, "Menu")["children"]) == "BA"
    near(box(session, "A"), before)
    assert not composing.can_hold(scene(session), ["Menu"], "A") and composing.can_hold(scene(session), ["A"], None)


def test_one_selected_in_a_group(session):
    add(session, *(part(id, type="RadioButton", group="G", value=id) for id in "AB"))
    for id in "AB":
        session.edit(composing.select_one(scene(session), id, True), "")
        assert [item["id"] for item in scene(session).data["elements"] if item.get("selected")] == [id]


def test_tweens_and_presets(session):
    for id in (None, "Menu"):
        session.edit([composing.set_tweens(scene(session), id, "enter", [composing.new_tween(name) for name in composing.FIRST])], "")
        assert len(composing.tweens_of(scene(session), id)["enter"]) == 5
    session.edit([composing.register_preset(scene(session), "Menu", "Big", "大きく")], "")
    for id in (None, "Start"):
        session.edit([composing.apply_preset(session.project.model, scene(session), id, "Big")], "")
        assert composing.tweens_of(scene(session), id) == composing.tweens_of(scene(session), "Menu")


def test_rename_published(session):
    add(session, dict(id="Goods", type="ListView", rect=dict(sizeDelta=[40, 40]), itemPrefab="ShopItem", sampleItems=[dict(values=dict(name="剣"))]))
    for group, name, to in (("properties", "name", "title"), ("events", "Buy", "Got")):
        session.edit(composing.rename_published(session.project, session.project.model.prefabs["ShopItem"], group, name, to), "")
    assert element(session, "Item", "Shop")["overrides"] == {"title": "銅の剣"} and element(session, "Item", "Shop")["interactions"][0]["event"] == "Got"
    assert element(session, "Goods")["sampleItems"][0]["values"] == {"title": "剣"}


# ---- 描画

@pytest.mark.parametrize("name", ["ForestShop", "TaskBoard"])
def test_same_picture_as_render(name):
    """キャンバスの内容は、render の PNG と、すべての画素が一致する。"""
    project = saving.load(SAMPLES / name)
    images.painter(project)
    for id, document in project.model.scenes.items():
        shown = [item["layout"] for item in document.data["layouts"] if item["initial"]] if document.kind == "Screen" else []
        if states.machine(document):
            # ステートごとに、操作を止めて残す遷移元も含めて比べる
            for state in states.names(document):
                settled = states.settled(document, state, states.stack(project.model, document, state))
                assert Easel(project, settled, layouts=shown).image().tobytes() == rendering.Scenery(project, id, state=state).image().tobytes(), (id, state)
            continue
        scenery = rendering.Scenery(project, id)
        assert Easel(project, document, layouts=shown).image().tobytes() == scenery.image().tobytes(), id
        big = (1600, 900)
        if project.model.project.data["resolution"]["mode"] == "Variable":
            assert Easel(project, document, area=big, layouts=shown).image().tobytes() == rendering.Scenery(project, id, size=big).image().tobytes(), id


def test_prefab_easel_has_size_of_root():
    project = saving.load(SAMPLES / "ForestShop")
    easel = Easel(project, project.model.prefabs["ShopItem"])
    assert easel.area == (192, 24) and easel.image().size == (192, 24) and len(list(easel.stage.walk())) == 4
