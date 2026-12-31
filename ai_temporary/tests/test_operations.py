"""一括操作。"""

import json
from pathlib import Path

import pytest

from sample import FILES, RECT, at, build, button, dialog, go, tree
from scene_flow_master.adapters import json_io
from scene_flow_master.application import saving
from scene_flow_master.application.operations import OPERATIONS
from scene_flow_master.cli import execute
from scene_flow_master.core.problem import Problem, Problems


def apply(root, *items, warnings=None, **options):
    raw = json.dumps(dict(type="Operations", formatVersion=1, operations=items), ensure_ascii=False).encode()
    return saving.apply(root, raw, [] if warnings is None else warnings, **options)


def refused(root, *items, **options):
    """断られた理由。どのファイルも変わらないことも確かめる。"""
    before = tree(root)
    with pytest.raises((Problem, Problems)) as caught:
        apply(root, *items, **options)
    assert tree(root) == before
    found = caught.value.items if isinstance(caught.value, Problems) else [caught.value]
    return found[0].diagnostic()


def saved(root, file):
    return json.loads((root / file).read_bytes())


def screen(root, name):
    return saved(root, f"Scenes/Screens/{name}.json")


def refs(root, kind, id):
    return execute(["refs", kind, id, "--project", str(root)])["data"]["references"]


@pytest.fixture
def root(tmp_path):
    return build(tmp_path / "Game")


def test_three_screens_from_nothing(tmp_path):
    root = tmp_path / "New"
    result = execute(["create-project", str(root), "--mode", "fixed", "--size", "384x216", "--name", "新規"])
    assert result["success"] and len(result["data"]["createdFiles"]) == 4
    source = tmp_path / "Operations.json"
    source.write_text(json.dumps(dict(type="Operations", formatVersion=1, operations=[
        *(dict(op="CreateScene", kind="Screen", id=id) for id in "ABC"),
        dict(op="AddElement", scene="A", element=button("Next", [go("B")])),
        dict(op="AddElement", scene="B", element=button("Next", [go("C")])),
        dict(op="AddElement", scene="C", element=button("Top", [go("A", history="Clear")])),
        dict(op="SetProject", values=dict(startScreen="A"))])), "utf-8")
    result = execute(["apply", "--input", str(source), "--project", str(root), "--strict"])
    assert result["success"] and result["data"]["errors"] == [] and result["warnings"] == []
    moves = execute(["flow", "--project", str(root)])["data"]["transitions"]
    assert [(move["screen"], move["target"]) for move in moves] == [("A", "B"), ("B", "C"), ("C", "A")]
    assert execute(["validate", "--project", str(root), "--strict"])["success"]
    assert execute(["create-project", str(root), "--mode", "fixed", "--size", "384x216"])["exitCode"] == 2


def test_old_snap_is_dropped(root):
    """以前の形式の、グリッドの設定は、読み込めて、次に保存すると消える。"""
    file = next(root.glob("*.sfm.json"))
    data = json.loads(file.read_bytes())
    file.write_text(json.dumps(data | dict(snap=dict(mode="Grid", size=[8, 8]))), "utf-8")
    result = execute(["validate", "--project", str(root)])
    assert result["errors"] == [] and "snap" not in execute(["info", "--project", str(root)])["data"]
    apply(root, dict(op="CreateScene", kind="Screen", id="Fresh"))
    assert "snap" in saved(root, file.name)
    apply(root, dict(op="SetProject", values=dict(memo="変えた")))
    assert "snap" not in saved(root, file.name)
    assert refused(root, dict(op="SetProject", values=dict(snap=dict(mode="Grid"))))["code"] == "INVALID_VALUE"


@pytest.mark.parametrize("argv, font, size", [
    (["--mode", "fixed", "--size", "640x360"], "PixelMplus12-Regular.ttf", 12),
    (["--mode", "variable", "--size", "1600x900", "--min-size", "800x600"], "MPLUS1-Regular.ttf", 24)])
def test_create_project_chooses_font(tmp_path, argv, font, size):
    root = tmp_path / "New"
    assert execute(["create-project", str(root), *argv, "--dry-run"])["success"] and not root.exists()
    assert execute(["create-project", str(root), *argv])["success"]
    assert saved(root, "New.sfm.json")["font"] == dict(asset="DefaultFont", size=size) and (root / "Assets/Fonts" / font).is_file()
    assert [item["code"] for item in execute(["validate", "--project", str(root)])["errors"]] == ["START_SCREEN_NOT_SET"]


@pytest.mark.parametrize("argv", [["--size", "0x10"], ["--size", "10"], ["--size", "100x100", "--min-size", "50x50"]])
def test_create_project_refuses(tmp_path, argv):
    assert not execute(["create-project", str(tmp_path / "New"), "--mode", "fixed", *argv])["success"]
    assert not (tmp_path / "New").exists()


def test_every_operation_has_a_schema():
    names = json_io.schema("Operations")["properties"]["operations"]["items"]["x-names"]
    assert set(names) == OPERATIONS.keys()


def test_values_are_merged(root):
    apply(root, dict(op="SetElement", scene="Title", id="Start", values=dict(text=dict(value="開始", size=16), opacity=0.5)))
    apply(root, dict(op="SetElement", scene="Title", id="Start", values=dict(text=dict(size=None), opacity=None, rect=dict(position=[1, 2]))))
    start = screen(root, "Title")["elements"][0]["children"][0]
    assert start["text"] == dict(value="開始") and "opacity" not in start and start["rect"] == dict(position=[1, 2], sizeDelta=[40, 16])
    # 既定の割り当ては、書かなかった項目を保つ
    apply(root, dict(op="SetInput", id="Submit", values=dict(keys=["Z"])), dict(op="SetProject", values=dict(inputs=dict(Up=dict(keys=["I"])))))
    inputs = execute(["get", "input", "Submit", "--project", str(root)])["data"]
    assert inputs == dict(name="決定", keys=["Z"], mouse=["Left"], buttons=["South"])
    assert set(saved(root, "Game.sfm.json")["inputs"]) == {"Submit", "Up"}


@pytest.mark.parametrize("item, code, place", [
    (dict(op="Bogus"), "INVALID_VALUE", dict(operation=0, path="op")),
    (dict(op="DeleteScene"), "INVALID_VALUE", dict(operation=0)),
    (dict(op="SetScene", id="X", values={}), "UNKNOWN_ID", dict(value="X")),
    (dict(op="CreateScene", kind="Layout", id="title"), "DUPLICATE_ID", dict(value="title")),
    (dict(op="CreateScene", kind="Layout", id="nul"), "INVALID_ID", dict(value="nul")),
    (dict(op="CreateScene", kind="Layout", id="New", values=dict(bogus=1)), "INVALID_VALUE", dict(scene="New")),
    (dict(op="SetElement", scene="Title", id="Start", values=dict(opacity=2)), "INVALID_VALUE", dict(scene="Title", element="Start", path="opacity")),
    (dict(op="SetElement", scene="Title", id="Start", values=dict(id="x")), "INVALID_VALUE", dict(path="values.id")),
    (dict(op="SetElement", scene="Title", id="Start", values=dict(locked=True)), "INVALID_VALUE", dict(path="values.locked")),
    (dict(op="SetElement", scene="Title", component="ShopItem", id="Start", values={}), "INVALID_VALUE", {}),
    (dict(op="AddElement", scene="Title", element=dict(id="start", type="Panel", rect=RECT)), "DUPLICATE_ID", dict(value="start")),
    (dict(op="AddElement", scene="Title", element=button("A", []) | dict(children=[])), "INVALID_VALUE", dict(element="A")),
    (dict(op="AddElement", scene="Title", parent="Start", element=dict(id="A", type="Panel", rect=RECT)), "INVALID_VALUE", {}),
    (dict(op="AddElement", component="ShopItem", element=dict(id="A", type="Panel", rect=RECT)), "INVALID_VALUE", {}),
    (dict(op="DeleteElement", component="ShopItem", id="Root"), "INVALID_VALUE", {}),
    (dict(op="MoveElement", scene="Title", id="Menu", parent="Menu"), "INVALID_VALUE", {}),
    (dict(op="SetScreenLayout", screen="Footer", layout="Goods"), "INVALID_VALUE", {}),
    (dict(op="SetScreenLayout", screen="Title", layout="Shop"), "INVALID_VALUE", {}),
    (dict(op="RemoveScreenLayout", screen="Title", layout="Goods"), "UNKNOWN_ID", {}),
    (dict(op="DeleteInput", id="Submit"), "INVALID_VALUE", {}),
    (dict(op="DeleteInteraction", scene="Title", element="Start", interaction="X"), "UNKNOWN_ID", dict(value="X")),
    (dict(op="DeleteInteraction", scene="Footer", element="Back", interaction="Back_Click"), "REFERENCE_IN_USE",
     dict(scene="Title", path="layouts[0].overrides.Back_Click")),
    (dict(op="DeleteElement", scene="Footer", id="Back"), "REFERENCE_IN_USE", dict(scene="Title")),
    (dict(op="DeleteElement", component="ShopItem", id="Buy"), "REFERENCE_IN_USE", dict(file="Components/ShopItem.json")),
    (dict(op="DeleteScene", id="Footer"), "REFERENCE_IN_USE", {}),
    (dict(op="DeleteScene", id="Title"), "REFERENCE_IN_USE", dict(file="Game.sfm.json", path="startScreen")),
    (dict(op="DeleteComponent", id="ShopItem"), "REFERENCE_IN_USE", {}),
    (dict(op="DeleteStyle", id="Basic"), "REFERENCE_IN_USE", dict(scene="Title", element="Start", path="style")),
    (dict(op="DeleteAsset", id="Frame"), "REFERENCE_IN_USE", dict(file="Styles.json")),
])
def test_refused(root, item, code, place):
    # --confirm を付けても変わらない
    found = refused(root, item, confirm=True)
    assert found["code"] == code and found["operation"] == 0 and place.items() <= found.items(), found


def test_failure_in_the_middle_changes_nothing(root):
    found = refused(root, dict(op="SetScene", id="Title", values=dict(name="変更")), dict(op="CreateScene", kind="Layout", id="New", values=dict(order="x")))
    assert (found["code"], found["operation"]) == ("INVALID_VALUE", 1)
    # 文書の全体で分かる誤りも、保存の前に見つける
    assert refused(root, dict(op="AddElement", scene="Title", element=dict(id="S", type="Slider", rect=RECT, value=5)))["path"] == "value"


def test_errors_and_new_warnings_are_shown(root):
    warnings = []
    data = apply(root, dict(op="AddElement", scene="Title", element=button("A", [go("Nowhere")], at(0, 40))),
                 dict(op="AddElement", scene="Title", element=button("B", [], at(0, 80))), warnings=warnings)
    assert data["committed"] and [item["code"] for item in data["errors"]] == ["UNKNOWN_ID"]
    assert [item.code for item in warnings] == ["NO_ACTION"] and data["validation"]["warningCount"] == 2
    # 前からある問題は、繰り返さない
    warnings.clear()
    data = apply(root, dict(op="SetScene", id="Shop", values=dict(name="店")), warnings=warnings)
    assert data["errors"] == [] and warnings == [] and data["validation"]["errorCount"] == 1
    assert refused(root, dict(op="AddElement", scene="Title", element=button("C", [])), strict=True)["code"] == "STRICT_WARNING"
    assert refused(root, dict(op="AddElement", scene="Title", element=button("C", [go("X")])), strict=True)["code"] == "UNKNOWN_ID"


def test_rename_scene_updates_every_reference(root):
    apply(root, dict(op="SetNodePosition", id="Shop", position=[1, 2]),
          dict(op="AddElement", scene="Footer", element=dict(id="Box", type="CheckBox", rect=RECT, navigation=dict(up=dict(scene="Shop", element="Tab")))))
    before = len(refs(root, "screen", "Shop"))
    apply(root, dict(op="RenameScene", id="Shop", to="Store"), dict(op="RenameScene", id="Confirm", to="Ask"),
          dict(op="RenameScene", id="Title", to="Top"))
    assert not (root / "Scenes/Screens/Shop.json").exists() and saved(root, "FlowView.json")["nodes"] == {"Store": dict(position=[1, 2])}
    assert len(refs(root, "screen", "Store")) == before and saved(root, "Game.sfm.json")["startScreen"] == "Top"
    result = execute(["validate", "--project", str(root)])
    assert result["success"], result["errors"]


def test_rename_element_updates_every_reference(root):
    apply(root,
          dict(op="SetScene", id="Shop", values=dict(focus=dict(initial="Tab"), suppressedWarnings=[dict(code="NO_EXIT", element="Tab", reason="x")])),
          dict(op="SetElement", scene="Shop", id="Item", values=dict(navigation=dict(up="Tab"))),
          dict(op="AddElement", scene="Footer", element=dict(id="Box", type="CheckBox", rect=RECT, navigation=dict(up=dict(scene="Shop", element="Tab")))),
          dict(op="RenameElement", scene="Shop", id="Tab", to="Page"),
          dict(op="RenameElement", component="ShopItem", id="Name", to="Label"))
    shop = screen(root, "Shop")
    assert shop["focus"]["initial"] == "Page" and shop["suppressedWarnings"][0]["element"] == "Page"
    assert shop["elements"][1]["navigation"]["up"] == "Page"
    assert saved(root, "Scenes/Layouts/Footer.json")["elements"][1]["navigation"]["up"]["element"] == "Page"
    assert saved(root, "Components/ShopItem.json")["properties"]["name"]["element"] == "Label"
    assert execute(["validate", "--project", str(root)])["success"]


def test_id_equal_to_an_item_name_is_renamed_correctly(root):
    """項目の名前と同じ ID でも、値だけを書き換える。"""
    apply(root, dict(op="RenameAsset", id="Frame", to="image"), dict(op="RenameAsset", id="image", to="Window"))
    assert saved(root, "Styles.json")["styles"]["Basic"]["states"]["Normal"]["image"] == "Window"
    assert execute(["validate", "--project", str(root)])["success"]


def test_case_only_rename_is_refused(root):
    for items in ([dict(op="RenameScene", id="Shop", to="shop")],
                  [dict(op="RenameScene", id="Shop", to="X"), dict(op="RenameScene", id="X", to="shop")]):
        assert refused(root, *items)["code"] == "INVALID_VALUE"


def test_duplicates(root):
    data = apply(root, dict(op="AddElement", scene="Title", parent="Menu", element=dict(id="Box", type="CheckBox", rect=RECT, navigation=dict(up="Start"))),
                 dict(op="DuplicateElement", scene="Title", id="Menu", to="Menu2"))
    copy = screen(root, "Title")["elements"][1]
    assert copy["id"] == "Menu2" and [item["id"] for item in copy["children"]] == ["Start_2", "Box_2"]
    assert copy["children"][1]["navigation"]["up"] == "Start_2" and copy["children"][0]["interactions"][0]["id"] == "Start_2_Click"
    assert dict(operation=1, scene="Title", **{"from": "Start", "to": "Start_2"}) in data["renamed"]
    apply(root, dict(op="DuplicateScene", id="Goods", to="Goods2"), dict(op="DuplicateComponent", id="ShopItem", to="Item2"),
          dict(op="DuplicateStyle", id="Basic", to="Other"))
    assert saved(root, "Scenes/Layouts/Goods2.json") == saved(root, "Scenes/Layouts/Goods.json")
    assert {"Basic", "Other"} == saved(root, "Styles.json")["styles"].keys()


def test_move_elements(root):
    apply(root, dict(op="MoveElement", scene="Shop", id="Item", index=0))
    assert [item["id"] for item in screen(root, "Shop")["elements"]] == ["Item", "Tab"]
    data = apply(root, dict(op="AddElement", scene="Shop", element=dict(id="Menu", type="Panel", rect=RECT)),
                 dict(op="MoveElement", scene="Title", id="Start", parent=None, index=0),
                 dict(op="MoveElement", scene="Title", id="Menu", toScene="Shop", parent="Menu"))
    assert [item["id"] for item in screen(root, "Title")["elements"]] == ["Start"]
    assert screen(root, "Shop")["elements"][2]["children"][0]["id"] == "Menu_2" == data["renamed"][0]["to"]


def test_components(root):
    apply(root, dict(op="CreateComponent", id="Entry", fromElement=dict(scene="Title", element="Menu"), values=dict(name="入口")),
          dict(op="SetComponent", id="Entry", values=dict(events=dict(Go=dict(element="Start", event="Click")))),
          dict(op="RenameComponent", id="ShopItem", to="Goods"))
    entry = saved(root, "Components/Entry.json")
    assert entry["name"] == "入口" and "interactions" not in entry["root"]["children"][0]
    assert screen(root, "Shop")["elements"][1]["component"] == "Goods"
    apply(root, dict(op="DeleteComponent", id="Entry"), confirm=True)
    assert not (root / "Components/Entry.json").exists()


def test_layouts_triggers_and_presets(root):
    apply(root, dict(op="SetScreenLayout", screen="Title", layout="Goods", index=0, overrides=dict(Close_Click=[dict(action="Quit")])),
          dict(op="SetScreenLayout", screen="Title", layout="Footer", overrides=dict(Back_Click=None)))
    assert screen(root, "Title")["layouts"] == [dict(layout="Goods", overrides=dict(Close_Click=[dict(action="Quit")])), dict(layout="Footer", initial=True)]
    apply(root, dict(op="MoveScreenLayout", screen="Title", layout="Goods", index=1), dict(op="RemoveScreenLayout", screen="Title", layout="Footer"),
          dict(op="SetTrigger", scene="Title", trigger=dict(id="Wait", event="Shown", actions=[dialog("Confirm")])),
          dict(op="SetInteraction", scene="Title", element="Start", interaction=dict(id="Start_Long", event="LongPress")),
          dict(op="DeleteInteraction", scene="Title", element="Start", interaction="Start_Click"),
          dict(op="ApplyTweenPreset", scene="Title", id="Start", preset="Fade"))
    title = screen(root, "Title")
    assert [item["layout"] for item in title["layouts"]] == ["Goods"] and title["triggers"][0]["event"] == "Shown" and len(title["triggers"]) == 1
    start = title["elements"][0]["children"][0]
    assert [item["id"] for item in start["interactions"]] == ["Start_Long"] and start["tweens"]["enter"] == [dict(property="opacity", value=0)]
    apply(root, dict(op="DeleteTrigger", scene="Title", trigger="Wait"), dict(op="SetNotes", notes=[dict(text="a", position=[0, 0], size=[9, 9])]),
          dict(op="SetNodePosition", id="Title", position=[3, 4]), dict(op="SetNodePosition", id="Title", position=None))
    assert "triggers" not in screen(root, "Title") and saved(root, "FlowView.json").keys() == {"type", "formatVersion", "notes"}


def test_shared_entries(root):
    apply(root, dict(op="SetStyle", id="New", values=dict(states=dict(Normal=dict(opacity=0.5)))), dict(op="RenameStyle", id="Basic", to="Main"),
          dict(op="SetTweenPreset", id="Slide", values=dict(tweens=dict(enter=[dict(property="position", offset=[0, 9])]))),
          dict(op="RenameTweenPreset", id="Fade", to="Fade2"), dict(op="DeleteTweenPreset", id="Slide"),
          dict(op="SetInput", id="Help", values=dict(name="助け", keys=["H"])),
          dict(op="SetTrigger", scene="Title", trigger=dict(id="Help", event="Input", input="Help")), dict(op="RenameInput", id="Help", to="Hint"),
          dict(op="DeleteStyle", id="New"))
    styles = saved(root, "Styles.json")
    assert styles["styles"].keys() == {"Main"} and styles["tweenPresets"].keys() == {"Fade2"}
    assert screen(root, "Title")["triggers"][1]["input"] == "Hint" and screen(root, "Title")["elements"][0]["children"][0]["style"] == "Main"
    assert refused(root, dict(op="DeleteInput", id="Hint"))["code"] == "REFERENCE_IN_USE"
    apply(root, dict(op="DeleteTrigger", scene="Title", trigger="Help"), dict(op="DeleteInput", id="Hint"))
    assert "inputs" not in saved(root, "Game.sfm.json")


def test_confirmations(root):
    remove = [dict(op="SetStyle", id="Basic", values=dict(states=dict(Normal=dict(image=None)))), dict(op="DeleteAsset", id="Frame")]
    found = refused(root, *remove)
    assert (found["code"], found["operation"]) == ("CONFIRMATION_REQUIRED", 1)
    warnings = []
    assert not apply(root, *remove, warnings=warnings, dry_run=True)["committed"] and warnings[0].code == "CONFIRMATION_REQUIRED"
    data = apply(root, *remove, confirm=True)
    assert data["deletedFiles"] == ["Assets/Images/Frame.png"] and not (root / "Assets/Images/Frame.png").exists()
    # 素材のファイルも、元に戻せる
    saving.step(root, True, [])
    assert (root / "Assets/Images/Frame.png").is_file()
    for item in (dict(op="SetProject", values=dict(resolution=dict(mode="Variable"))), dict(op="SetAsset", id="Frame", values=dict(path="Assets/Images/X.png"))):
        assert refused(root, item)["code"] == "CONFIRMATION_REQUIRED"
    apply(root, dict(op="SetAsset", id="Frame", values=dict(border=[1, 1, 1, 1])))
    apply(root, dict(op="CreateScene", kind="Layout", id="Lost"))
    assert refused(root, dict(op="DeleteScene", id="Lost"))["code"] == "CONFIRMATION_REQUIRED"
    assert apply(root, dict(op="DeleteScene", id="Lost"), confirm=True)["deletedFiles"] == ["Scenes/Layouts/Lost.json"]


CHANGES = [
    dict(op="SetScene", id="Title", values=dict(name="x")), dict(op="RenameScene", id="Title", to="X"),
    dict(op="SetElement", scene="Title", id="Start", values=dict(name="x")), dict(op="RenameElement", scene="Title", id="Start", to="X"),
    dict(op="DeleteElement", scene="Title", id="Start"), dict(op="DeleteElement", scene="Title", id="Menu"),
    dict(op="MoveElement", scene="Title", id="Start", parent=None), dict(op="MoveElement", scene="Title", id="Menu", toScene="Shop"),
    dict(op="SetInteraction", scene="Title", element="Start", interaction=dict(id="X", event="LongPress")),
    dict(op="DeleteInteraction", scene="Title", element="Start", interaction="Start_Click"),
    dict(op="ApplyTweenPreset", scene="Title", id="Start", preset="Fade"),
    dict(op="AddElement", scene="Title", parent="Menu", element=dict(id="X", type="Panel", rect=RECT)),
    dict(op="SetTrigger", scene="Title", trigger=dict(id="X", event="Shown")), dict(op="DeleteTrigger", scene="Title", trigger="Wait"),
    dict(op="SetScreenLayout", screen="Title", layout="Goods"), dict(op="RemoveScreenLayout", screen="Title", layout="Footer"),
    dict(op="MoveScreenLayout", screen="Title", layout="Footer", index=0)]


@pytest.mark.parametrize("item", CHANGES, ids=lambda item: f"{item['op']}-{item.get('id', '')}")
def test_locked_scene(root, item):
    """シーンのロックは、中のすべての部品に及ぶ。"""
    apply(root, dict(op="Lock", scene="Title"))
    assert refused(root, item, confirm=True)["code"] == "ELEMENT_LOCKED"
    # 同じ操作列で、ロックを外してからなら変えられる
    assert refused(root, dict(op="Unlock", scene="Title"), item)["code"] == "CONFIRMATION_REQUIRED"
    assert apply(root, dict(op="Unlock", scene="Title"), item, confirm=True)["committed"]


def test_locked_elements(root):
    apply(root, dict(op="Lock", scene="Title", element="Start"), dict(op="Lock", component="ShopItem", element="Root"))
    for item in CHANGES[2:3] + CHANGES[4:6] + CHANGES[7:11] + [dict(op="SetElement", component="ShopItem", id="Name", values=dict(name="x"))]:
        assert refused(root, item, confirm=True)["code"] == "ELEMENT_LOCKED", item
    # 親や、参照しているだけの対象は変えられる。ID の変更による参照の書き換えは、ロックした部品にも行う
    apply(root, dict(op="SetElement", scene="Title", id="Menu", values=dict(name="x")), dict(op="RenameStyle", id="Basic", to="Other"),
          dict(op="DuplicateElement", scene="Title", id="Start", to="Copy"))
    start, copy = screen(root, "Title")["elements"][0]["children"]
    assert start["style"] == "Other" and start["locked"] and "locked" not in copy
    apply(root, dict(op="CreateComponent", id="Free", values=dict(root=dict(id="R", type="Panel", rect=RECT, locked=True))))
    assert refused(root, dict(op="DeleteComponent", id="Free"), confirm=True)["code"] == "ELEMENT_LOCKED"


def test_undo_does_not_break_locks(root):
    apply(root, dict(op="SetScene", id="Title", values=dict(name="x")))
    apply(root, dict(op="Lock", scene="Title"))
    before = tree(root)
    with pytest.raises(Problems) as caught:
        saving.step(root, True, [])
    assert caught.value.items[0].code == "CONFIRMATION_REQUIRED" and tree(root) == before
    assert saving.step(root, True, [], confirm=True)["committed"] and "locked" not in screen(root, "Title")


def test_documented_example(tmp_path):
    """CLI 仕様 第 4 章の例が、そのまま動く。"""
    import re
    from pathlib import Path
    text = (Path(__file__).resolve().parents[2] / "documents/04-CliSpecification.md").read_text("utf-8")
    raw = re.search(r"## 4\. 一括操作\n\n```json\n(.*?)```", text, re.S)[1]
    root = tmp_path / "New"
    saving.create_project(root, "Fixed", [384, 216])
    assert saving.apply(root, raw.encode(), [])["errors"] == []


def test_untouched_files_are_not_rewritten(root):
    """正式な書式でないファイルも、内容を変えない限り書き直さない。"""
    assert apply(root, dict(op="SetScene", id="Title", values=dict(name="変更")))["modifiedFiles"] == ["Scenes/Screens/Title.json"]
    assert (root / "Scenes/Screens/Shop.json").read_text("utf-8") == json.dumps(FILES["Scenes/Screens/Shop.json"], ensure_ascii=False)
    assert not apply(root, dict(op="SetScene", id="Title", values=dict(name="変更")))["changed"]


def placed(root, *items):
    """rects の結果。左下と大きさ。"""
    if items:
        apply(root, *items)
    return {item["id"]: (item["position"], item["size"]) for item in execute(["rects", "Shop", "--project", str(root)])["data"]["elements"]}


def boxes(root):
    """端が 10, 50, 200 で、大きさの違う 3 つの部品。"""
    def rect(x, y, w, h):
        return dict(anchorMin=[0, 0], anchorMax=[0, 0], pivot=[0, 0], position=[x, y], sizeDelta=[w, h])
    return placed(root, *(dict(op="AddElement", scene="Shop", element=dict(id=id, type="Panel", rect=rect(*area)))
                          for id, area in (("A", (10, 10, 20, 10)), ("B", (50, 40, 40, 20)), ("C", (200, 100, 10, 30)))))


@pytest.mark.parametrize("mode, wanted", [
    ("Left", [[10, 10], [10, 40], [10, 100]]), ("Right", [[190, 10], [170, 40], [200, 100]]), ("Center", [[100, 10], [90, 40], [105, 100]]),
    ("Bottom", [[10, 10], [50, 10], [200, 10]]), ("Top", [[10, 120], [50, 110], [200, 100]]), ("Middle", [[10, 65], [50, 60], [200, 55]])])
def test_align(root, mode, wanted):
    boxes(root)
    found = placed(root, dict(op="AlignElements", scene="Shop", ids=["A", "B", "C"], mode=mode))
    assert [found[id][0] for id in "ABC"] == wanted


def test_align_one_to_parent_and_same_size(root):
    boxes(root)
    assert placed(root, dict(op="AlignElements", scene="Shop", ids=["A"], mode="Right"))["A"][0] == [364, 10]
    found = placed(root, dict(op="AlignElements", scene="Shop", ids=["B", "A", "C"], mode="SameWidth"),
                   dict(op="AlignElements", scene="Shop", ids=["B", "A", "C"], mode="SameHeight"))
    assert [found[id][1] for id in "ABC"] == [[40, 20]] * 3


def test_distribute(root):
    boxes(root)
    found = placed(root, dict(op="DistributeElements", scene="Shop", ids=["C", "A", "B"], mode="Horizontal"))
    assert [found[id][0][0] for id in "ABC"] == [10, 95, 200]
    # 上から下へ並べる
    found = placed(root, dict(op="DistributeElements", scene="Shop", ids=["A", "B", "C"], mode="Vertical", spacing=4))
    assert [found[id][0][1] for id in "ABC"] == [62, 76, 100]
    assert refused(root, dict(op="DistributeElements", scene="Shop", ids=["A", "B"], mode="Vertical"))["code"] == "INVALID_VALUE"


def test_arranging_refuses_parent_and_arranged(root):
    boxes(root)
    apply(root, dict(op="MoveElement", scene="Shop", id="B", parent="A"))
    assert refused(root, dict(op="AlignElements", scene="Shop", ids=["A", "B"], mode="Left"))["code"] == "INVALID_VALUE"
    apply(root, dict(op="SetElement", scene="Shop", id="A", values=dict(arrange="Horizontal")))
    assert refused(root, dict(op="AlignElements", scene="Shop", ids=["B"], mode="Left"))["code"] == "INVALID_VALUE"


def test_set_anchor_keeps_position(root):
    before = boxes(root)
    after = placed(root, dict(op="SetAnchor", scene="Shop", id="B", anchorMin=[0, 0.5], anchorMax=[1, 1], pivot=[1, 0.5]))
    assert before == after
    saved_rect = next(item for item in screen(root, "Shop")["elements"] if item["id"] == "B")["rect"]
    assert saved_rect["sizeDelta"] == [-344, -88] and saved_rect["position"] == [-294, -112]
    moved = placed(root, dict(op="SetAnchor", scene="Shop", id="A", anchorMin=[1, 0], anchorMax=[1, 0], keepPosition=False))
    assert moved["A"][0] == [394, 10]


def test_move_keeps_position_by_default(root):
    before = boxes(root)
    apply(root, dict(op="SetElement", scene="Shop", id="A", values=dict(rect=dict(rotation=90, scale=[2, 2]))))
    turned = placed(root)
    assert placed(root, dict(op="MoveElement", scene="Shop", id="B", parent="A"))["B"] == before["B"]
    # 元の親に戻すと、角度と倍率も戻る
    assert placed(root, dict(op="MoveElement", scene="Shop", id="B", parent=None)) == turned
    moved = placed(root, dict(op="MoveElement", scene="Shop", id="C", parent="A", keepPosition=False))
    assert moved["C"][1] == [60, 20]


def test_all_operations_were_used():
    source = "".join(path.read_text("utf-8") for path in Path(__file__).parent.glob("test_*.py"))
    assert [name for name in OPERATIONS if f'op="{name}"' not in source] == []
