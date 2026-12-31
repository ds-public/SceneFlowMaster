"""プロジェクトの読み込み、検証、情報の取得。"""

import json

import pytest

from sample import RECT, build, button, dialog, go, tree
from scene_flow_master.cli import execute

TITLE, SHOP = "Scenes/Screens/Title.json", "Scenes/Screens/Shop.json"
FOOTER, GOODS, CONFIRM = "Scenes/Layouts/Footer.json", "Scenes/Layouts/Goods.json", "Scenes/Dialogs/Confirm.json"
ITEM, GAME = "Components/ShopItem.json", "Game.sfm.json"


def run(root, *argv):
    return execute([*argv, "--project", str(root)])


def found(root, *argv):
    """validate の (コード, 場所の一部) の一覧。"""
    result = run(root, "validate", *argv)
    keep = ("code", "file", "scene", "element", "path")
    return [[{key: item[key] for key in keep if key in item} for item in result[name]] for name in ("errors", "warnings")]


def test_sample_is_valid(tmp_path):
    result = run(build(tmp_path), "validate")
    assert result["errors"] == [] and result["exitCode"] == 0
    # 最初のスクリーンからは、GoBack が上書きで消えている。Replace で移った Shop では、履歴が空のことがある
    assert [(item["code"], item["scene"], item["element"]) for item in result["warnings"]] == [("BACK_WITHOUT_HISTORY", "Footer", "Back")]
    assert run(tmp_path, "validate", "--strict")["exitCode"] == 3


def test_flow_matches_expected(tmp_path):
    data = run(build(tmp_path), "flow")["data"]
    have, none = ("Branch", "データあり"), ("Branch", "データなし")
    yes = ("DialogResult", "Yes")
    expected = [
        ("Shop", "Confirm", "Yes", "Yes_Click", "Click", [], "CloseDialog", None, False),
        ("Shop", "Confirm", "No", "No_Click", "Click", [], "CloseDialog", None, False),
        ("Shop", "Confirm", None, None, "Cancel", [], "CloseDialog", None, False),
        ("Shop", "Footer", "Back", "Back_Click", "Click", [], "GoBack", None, False),
        ("Shop", "Goods", "Close", "Close_Click", "Click", [], "CloseLayout", "Goods", False),
        ("Shop", "Shop", "Tab", None, "Selected", [], "OpenLayout", "Goods", False),
        ("Shop", "Shop", "Item", "Item_Buy", "Buy", [], "OpenDialog", "Confirm", False),
        ("Title", "Confirm", "Yes", "Yes_Click", "Click", [], "CloseDialog", None, False),
        ("Title", "Confirm", "No", "No_Click", "Click", [], "CloseDialog", None, False),
        ("Title", "Confirm", None, None, "Cancel", [], "CloseDialog", None, False),
        ("Title", "Footer", "Back", "Back_Click", "Click", [], "Quit", None, True),
        ("Title", "Title", "Start", "Start_Click", "Click", [have], "OpenDialog", "Confirm", False),
        ("Title", "Title", "Start", "Start_Click", "Click", [have, yes], "GoToScreen", "Shop", False),
        ("Title", "Title", "Start", "Start_Click", "Click", [none], "GoToScreen", "Shop", False),
        ("Title", "Title", None, "Wait", "Timer", [], "GoToScreen", "Shop", False),
    ]
    names = ("screen", "scene", "element", "trigger", "event", "conditions", "action", "target", "overridden")
    assert data["startScreen"] == "Title"
    assert data["transitions"] == [dict(zip(names, row)) | dict(conditions=[dict(kind=k, name=n) for k, n in row[5]]) for row in expected]
    only = run(tmp_path, "flow", "--from", "Confirm")["data"]["transitions"]
    assert only == [item for item in data["transitions"] if item["scene"] == "Confirm"]


def test_flow_follows_its_schema(tmp_path):
    from scene_flow_master.adapters import json_io
    problems = []
    json_io.check("RuntimeSceneFlow", run(build(tmp_path), "flow")["data"], problems.append)
    assert problems == []


def edit(file, function):
    return lambda files: function(files[file])


def add(file, **element):
    return edit(file, lambda data: data["elements"].append(dict(rect=RECT, **element)))


def actions(file, *items):
    return add(file, **{key: value for key, value in button("New", list(items)).items() if key != "rect"})


def common(**values):
    return dict(action="OpenCommonDialog", message=dict(text="文"), buttons=[dict(text="はい"), dict(text="いいえ")]) | values


def rect(**values):
    return add(TITLE, id="A", type="Panel") if not values else edit(TITLE, lambda d: d["elements"][0].update(rect=RECT | values))


ERRORS = {
    # 1 つの文書の形式
    "知らない項目": (edit(TITLE, lambda d: d.update(colour="red")), "INVALID_VALUE", dict(scene="Title")),
    "ID の書き方": (add(TITLE, id="a b", type="Panel"), "INVALID_ID", dict(scene="Title", element="a b", path="id")),
    "予約名": (add(TITLE, id="nul", type="Panel"), "INVALID_ID", dict(scene="Title")),
    "移動先と紛れる ID": (add(TITLE, id="auto", type="Panel"), "INVALID_ID", dict(scene="Title")),
    "部品の重複": (add(TITLE, id="start", type="Panel"), "DUPLICATE_ID", dict(scene="Title")),
    "きっかけの重複": (edit(TITLE, lambda d: d["triggers"].append(dict(id="START_CLICK", event="Shown"))), "DUPLICATE_ID", dict(scene="Title")),
    "スタイルの重複": (edit("Styles.json", lambda d: d["styles"].update(basic={})), "DUPLICATE_ID", dict(file="Styles.json", path="styles")),
    "シーンの重複": (lambda files: files.update({"Scenes/Layouts/title.json": dict(type="Layout", formatVersion=1)}),
                 "DUPLICATE_ID", dict(file="Scenes/Layouts/title.json")),
    "同じ操作が 2 つ": (add(TITLE, id="A", type="CheckBox", interactions=[dict(id="A1", event="ValueChanged"), dict(id="A2", event="ValueChanged")]),
                  "INVALID_VALUE", dict(element="A", path="interactions")),
    "同じ Tween が 2 つ": (add(TITLE, id="A", type="Panel", tweens=dict(exit=[dict(property="opacity", value=0)] * 2)),
                     "INVALID_VALUE", dict(element="A", path="tweens.exit")),
    "移動の後の動作": (actions(TITLE, go("Shop"), dict(action="Quit")), "INVALID_VALUE", dict(element="New", path="interactions[0].actions[0]")),
    "分岐の名前の重複": (actions(TITLE, dict(action="Branch", cases=[dict(name="x"), dict(name="x")])), "DUPLICATE_ID",
                 dict(element="New", path="interactions[0].actions[0].cases")),
    "ないスロット": (actions(TITLE, dict(action="ShowToast", text="文", slot=4)), "INVALID_VALUE", dict(element="New", path="interactions[0].actions[0].slot")),
    "最小が最大より大きい": (edit(GAME, lambda d: d.update(toast=dict(slots={"1": dict(minWidth=90, maxWidth=80)}))), "INVALID_VALUE",
                    dict(file=GAME, path="toast.slots.1.minWidth")),
    "ないボタンから始める": (actions(TITLE, common(initialButton=2)), "INVALID_VALUE", dict(element="New", path="interactions[0].actions[0].initialButton")),
    "ないボタンの結果": (actions(TITLE, common(results={"2": []})), "INVALID_VALUE", dict(element="New", path="interactions[0].actions[0].results")),
    "閉じない外側の結果": (actions(TITLE, common(results={"-1": []})), "INVALID_VALUE", dict(element="New", path="interactions[0].actions[0].results")),
    "ボタンのない汎用ダイアログ": (actions(TITLE, common(buttons=[])), "INVALID_VALUE", dict(element="New", path="interactions[0].actions[0].buttons")),
    "ダイアログ以外で閉じる": (actions(TITLE, dict(action="CloseDialog")), "INVALID_VALUE",
                    dict(element="New", path="interactions[0].actions[0].action")),
    "スクリーンで省いた相手": (actions(TITLE, dict(action="CloseLayout")), "INVALID_VALUE", dict(element="New", path="interactions[0].actions[0]")),
    "子を持てない部品": (add(TITLE, id="A", type="Label", children=[]), "INVALID_VALUE", dict(element="A")),
    "部品の中の動作": (edit(ITEM, lambda d: d["root"]["children"][1].update(interactions=[])), "INVALID_VALUE", dict(file=ITEM, element="Buy")),
    "部品の入れ子": (edit(ITEM, lambda d: d.update(root=dict(id="R", type="Component", component="X", rect=RECT))),
               "INVALID_VALUE", dict(file=ITEM, element="R", path="type")),
    "アンカーの逆転": (rect(anchorMin=[1, 0], anchorMax=[0, 1]), "INVALID_VALUE", dict(element="Menu", path="rect")),
    "固定での最小": (edit(GAME, lambda d: d["resolution"].update(minSize=[10, 10])), "INVALID_VALUE", dict(file=GAME, path="resolution.minSize")),
    "初期より大きい最小": (edit(GAME, lambda d: d.update(resolution=dict(mode="Variable", size=[100, 100], minSize=[200, 50]))),
                  "INVALID_VALUE", dict(file=GAME, path="resolution.minSize")),
    "Assets の外": (edit("Assets.json", lambda d: d["assets"]["Frame"].update(path="Assets/../x.png")), "INVALID_VALUE",
                 dict(file="Assets.json", path="assets.Frame.path")),
    "基準のないビットマップ": (edit("Assets.json", lambda d: d["assets"]["Main"].pop("baseSize")), "INVALID_VALUE", dict(path="assets.Main.baseSize")),
    "範囲外の値": (add(TITLE, id="A", type="Slider", value=2), "INVALID_VALUE", dict(element="A", path="value")),
    "選択中が 2 つ": (edit(SHOP, lambda d: d["elements"].extend(
        dict(id=i, type="RadioButton", rect=RECT, group="g", value=i, selected=True) for i in "AB")), "INVALID_VALUE", dict(element="B", path="selected")),
    "型の違う見本": (add(TITLE, id="A", type="Label", data=dict(key="k", valueType="Integer", sample="x")), "INVALID_VALUE",
               dict(element="A", path="data.sample")),
    "ない選択肢": (add(TITLE, id="A", type="DropDown", selected="x"), "UNKNOWN_ID", dict(element="A", path="selected")),
    "ない取り消しの結果": (edit(CONFIRM, lambda d: d.update(cancelResult="x")), "UNKNOWN_ID", dict(scene="Confirm", path="cancelResult")),
    "曲のない再生": (edit(TITLE, lambda d: d.update(bgm=dict(mode="Play"))), "INVALID_VALUE", dict(scene="Title", path="bgm.asset")),
    "公開できない項目": (edit(ITEM, lambda d: d["properties"]["name"].update(path="text.x")), "INVALID_VALUE", dict(file=ITEM, path="properties.name.path")),
    "壊れた JSON": (lambda files: files.update({TITLE: "{"}), "INVALID_JSON", dict(file=TITLE, scene="Title")),
    # 文書をまたぐもの
    "ないスクリーン": (actions(TITLE, go("Nowhere")), "UNKNOWN_ID", dict(scene="Title", element="New", path="interactions[0].actions[0].screen")),
    "種類の違うシーン": (actions(TITLE, go("Footer")), "UNKNOWN_ID", dict(element="New", path="interactions[0].actions[0].screen")),
    "ないスタイル": (add(TITLE, id="A", type="Panel", style="X"), "UNKNOWN_ID", dict(element="A", path="style")),
    "ない移動先": (add(TITLE, id="A", type="CheckBox", navigation=dict(up="X")), "UNKNOWN_ID", dict(element="A", path="navigation.up")),
    "ほかのシーンのない移動先": (add(FOOTER, id="A", type="CheckBox", navigation=dict(up=dict(scene="Title", element="X"))),
                     "UNKNOWN_ID", dict(scene="Footer", element="A", path="navigation.up.element")),
    "ない素材": (edit(GAME, lambda d: d.update(font=dict(asset="Frame", size=12))), "UNKNOWN_ID", dict(file=GAME, path="font.asset")),
    "見本のない画像": (add(TITLE, id="A", type="Label", data=dict(key="k", valueType="Image", sample="X")), "UNKNOWN_ID",
                dict(element="A", path="data.sample")),
    "ない上書き": (edit(TITLE, lambda d: d["layouts"][0]["overrides"].update(X=[])), "UNKNOWN_ID", dict(scene="Title", path="layouts[0].overrides.X")),
    "ない結果": (actions(TITLE, dict(dialog("Confirm"), results={"X": []})), "UNKNOWN_ID", dict(element="New", path="interactions[0].actions[0]")),
    "ない結果で閉じる": (actions(CONFIRM, dict(action="CloseDialog", result="X")), "UNKNOWN_ID", dict(scene="Confirm", element="New")),
    "使わないスロット": (actions(TITLE, dict(action="ShowToast", text="文", slot=1)), "TOAST_SLOT_DISABLED", dict(element="New", path="interactions[0].actions[0]")),
    "収まらないボタンの列": (actions(TITLE, common(buttons=[dict(text="ボタン")] * 6)), "COMMON_DIALOG_OVERFLOW",
                    dict(element="New", path="interactions[0].actions[0]")),
    "公開していない項目": (edit(SHOP, lambda d: d["elements"][1].update(overrides={"x": "y"})), "UNKNOWN_ID", dict(element="Item", path="overrides.x")),
    "公開した項目と違う型": (edit(GOODS, lambda d: d["elements"][0]["sampleItems"][0].update(values={"name": 1})), "INVALID_VALUE",
                   dict(element="List", path="sampleItems[0].values.name")),
    "公開していない操作": (edit(SHOP, lambda d: d["elements"][1]["interactions"][0].update(event="X")), "UNKNOWN_ID",
                  dict(element="Item", path="interactions[0].event")),
    "ない操作の公開": (edit(ITEM, lambda d: d["events"]["Buy"].update(event="X")), "UNKNOWN_ID", dict(file=ITEM, path="events.Buy.event")),
    "シーンだったトースト": (lambda files: files.update({"Scenes/Toasts/Old.json": "{}"}), "UNSUPPORTED_VERSION", dict(file="Scenes/Toasts")),
    "最初がない": (edit(GAME, lambda d: d.pop("startScreen")), "START_SCREEN_NOT_SET", dict(file=GAME)),
    "一覧にないレイアウト": (edit(SHOP, lambda d: d["layouts"].pop()), "LAYOUT_NOT_LISTED", dict(scene="Shop", element="Tab")),
    "行き先が 1 つ": (actions(TITLE, dict(action="Branch", cases=[dict(name="x")])), "EMPTY_BRANCH", dict(element="New", path="interactions[0].actions[0]")),
    "閉じられない": (lambda files: files[CONFIRM].update(elements=[], cancelResult=None), "DIALOG_CANNOT_CLOSE", dict(scene="Confirm")),
}


@pytest.mark.parametrize("change, code, place", ERRORS.values(), ids=ERRORS)
def test_errors(tmp_path, change, code, place):
    errors, _ = found(build(tmp_path, change))
    assert len(errors) == 1, errors
    assert errors[0]["code"] == code and place.items() <= errors[0].items(), errors


def test_assets_are_checked(tmp_path):
    build(tmp_path)
    (tmp_path / "Assets/Images/Frame.png").write_bytes(b"x")
    (tmp_path / "Assets/Se/Decide.wav").unlink()
    errors, _ = found(tmp_path)
    assert [(item["code"], item["path"]) for item in errors] == [
        ("INVALID_ASSET", "assets.Frame.path"), ("MISSING_FILE", "assets.Decide.path")]


WARNINGS = {
    "NO_ACTION": (add(TITLE, id="A", type="Button"), dict(scene="Title", element="A")),
    "UNREACHABLE_SCENE": (lambda files: files.update({"Scenes/Layouts/Lost.json": dict(type="Layout", formatVersion=1)}), dict(scene="Lost")),
    "NO_EXIT": (edit(SHOP, lambda d: d["layouts"].pop(0)), dict(scene="Shop")),
    "PROVISIONAL_ASSET": (edit("Assets.json", lambda d: d["assets"]["Decide"].update(provisional=True)), dict(scene="Title", element="Start")),
    "OUT_OF_SCREEN": (lambda files: (files[GAME].update(toast=dict(slots={"0": dict(position=[0, 8])})), actions(TITLE, dict(action="ShowToast", text="文"))(files)),
                      dict(scene="Title", element="New", path="interactions[0].actions[0]")),
    "MISSING_GLYPH": (actions(TITLE, common(title=dict(text="\U0001F600"))), dict(scene="Title", element="New", path="interactions[0].actions[0]")),
    "UNKNOWN_FILE": (lambda files: files.update({"Style.json": "{}"}), dict(file="Style.json")),
}


@pytest.mark.parametrize("code", WARNINGS)
def test_warnings(tmp_path, code):
    change, place = WARNINGS[code]
    errors, warnings = found(build(tmp_path, change))
    assert errors == []
    assert any(item["code"] == code and place.items() <= item.items() for item in warnings), warnings


def test_warnings_can_be_suppressed(tmp_path):
    def change(files):
        files[FOOTER]["suppressedWarnings"] = [dict(code="BACK_WITHOUT_HISTORY", element="Back", reason="意図したもの")]
    build(tmp_path, change)
    assert run(tmp_path, "validate")["data"] == dict(errorCount=0, warningCount=0, suppressedCount=1)
    assert run(tmp_path, "validate", "Title")["data"]["suppressedCount"] == 0


def test_dialog_closed_from_the_next_dialog(tmp_path):
    """上に開いたダイアログがまとめて閉じるなら、閉じられるものとする。"""
    def change(files):
        files[CONFIRM].update(elements=[button("Next", [dialog("Last")])], cancelResult=None)
        files["Scenes/Dialogs/Last.json"] = dict(type="Dialog", formatVersion=1, elements=[button("All", [dict(action="CloseAllDialogs")])])
    assert found(build(tmp_path, change))[0] == []


def test_queries(tmp_path):
    build(tmp_path)
    info = run(tmp_path, "info")["data"]
    assert info["name"] == "試験" and info["startScreen"] == "Title"
    assert info["counts"] == dict(screen=2, layout=2, dialog=1, component=1, style=1, asset=3, input=11) | {"tween-preset": 1}
    assert [item["id"] for item in run(tmp_path, "list", "--kind", "screen")["data"]["items"]] == ["Title", "Shop"]
    assert len(run(tmp_path, "list")["data"]["items"]) == sum(info["counts"].values())
    title = run(tmp_path, "get", "screen", "Title")["data"]
    assert title["elements"][0]["children"][0] == run(tmp_path, "get", "screen", "Title", "--element", "Start")["data"]
    assert run(tmp_path, "get", "project")["data"]["name"] == "試験"
    for kind, id in (("style", "Basic"), ("asset", "Frame"), ("tween-preset", "Fade"), ("input", "Submit"), ("component", "ShopItem")):
        assert run(tmp_path, "get", kind, id)["exitCode"] == 0
    for argv, code in ((("get", "screen"), 2), (("get", "layout", "Title"), 3), (("get", "screen", "Title", "--element", "X"), 3),
                       (("get", "bogus", "X"), 2), (("flow", "--from", "X"), 3), (("refs", "style", "X"), 3), (("validate", "X"), 3)):
        assert run(tmp_path, *argv)["exitCode"] == code, argv
    # 応答は、そのまま JSON にできる
    json.dumps(run(tmp_path, "get", "project"), default=float)


def test_refs(tmp_path):
    build(tmp_path)

    def places(kind, id):
        return [(item.get("scene", item["file"]), item.get("element"), item["path"]) for item in run(tmp_path, "refs", kind, id)["data"]["references"]]
    assert places("layout", "Footer") == [("Shop", None, "layouts[0].layout"), ("Title", None, "layouts[0].layout")]
    assert places("asset", "Frame") == [("Styles.json", None, "styles.Basic.states.Normal.image")]
    assert places("asset", "Decide") == [(GAME, None, "se.submit"), ("Title", "Start", "interactions[0].actions[0].asset")]
    assert places("component", "ShopItem") == [("Shop", "Item", "component"), ("Goods", "List", "itemComponent")]
    assert places("screen", "Title") == [(GAME, None, "startScreen")]


def test_revision_follows_content(tmp_path):
    build(tmp_path)
    before = run(tmp_path, "info")["data"]["revision"]
    assert run(tmp_path, "info")["data"]["revision"] == before
    with (tmp_path / "Assets/Images/Frame.png").open("ab") as file:
        file.write(b"x")
    assert run(tmp_path, "info")["data"]["revision"] != before


def test_project_is_searched(tmp_path, monkeypatch):
    root = build(tmp_path / "Game")
    monkeypatch.delenv("SCENEFLOWMASTER_PROJECT", raising=False)
    monkeypatch.chdir(tmp_path)
    assert execute(["info"])["errors"][0]["code"] == "INVALID_ARGUMENT"
    monkeypatch.chdir(root / "Scenes/Screens")
    assert execute(["info"])["data"]["root"] == str(root)
    # 環境変数は、上への探索より先に使う
    monkeypatch.setenv("SCENEFLOWMASTER_PROJECT", str(tmp_path / "Nothing"))
    assert execute(["info"])["exitCode"] == 2
    assert run(root, "info")["exitCode"] == 0


def test_schema_command():
    assert execute(["schema", "screen"])["data"]["properties"]["type"]["const"] == "Screen"
    assert execute(["schema", "FlowView"])["exitCode"] == 0 and execute(["schema", "bogus"])["exitCode"] == 2


def test_reading_changes_nothing(tmp_path):
    build(tmp_path)
    before = tree(tmp_path)
    for argv in (["info"], ["list"], ["flow"], ["validate"]):
        run(tmp_path, *argv)
    assert tree(tmp_path) == before
