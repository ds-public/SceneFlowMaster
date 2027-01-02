"""指示書の出力、遷移図、フロー編集のノードの配置、退避したデータの復旧。"""

import json
from pathlib import Path
import re

from PIL import Image
import pytest

from sample import build, button, go, tree
from scene_flow_master.adapters import autosaves, json_io, runtime
from scene_flow_master.adapters.project import Project
from scene_flow_master.application import deploying, queries, recovering, saving
from scene_flow_master.application.operations import OPERATIONS
from scene_flow_master.cli import execute
from scene_flow_master.cli.commands import COMMANDS
from scene_flow_master.core import graph
from scene_flow_master.core.problem import Problem, Problems

ROOT = Path(__file__).resolve().parents[2]
GUIDE = ROOT / "scene_flow_master/guide"


@pytest.fixture
def root(tmp_path):
    return build(tmp_path / "Game")


def edit(root, file, change):
    data = json.loads((root / file).read_bytes())
    change(data)
    (root / file).write_text(json.dumps(data, ensure_ascii=False), "utf-8", newline="\n")


def output(root):
    return runtime.files(root)


def apply(root, *items):
    return saving.apply(root, json.dumps(dict(type="Operations", formatVersion=1, operations=items)).encode(), [])


def code(call):
    with pytest.raises((Problem, Problems)) as caught:
        call()
    return caught.value.code if isinstance(caught.value, Problem) else caught.value.items[0].code


# ---- 出力の内容

def test_same_content_gives_same_files(tmp_path):
    found = []
    for name in ("One", "Two"):
        root = build(tmp_path / name / "Game")
        deploying.deploy(root, [], verify=True)
        found.append(output(root))
    assert found[0] == found[1] and len(found[0]) == 30


def test_every_document_follows_its_schema(root):
    """Schema は、出力の Schema/ にあるものを、独自の検査を使わずに当てはめる。"""
    from jsonschema import Draft202012Validator
    deploying.deploy(root, [])
    files = output(root)
    count = 0
    for name, raw in files.items():
        if name.endswith(".json") and not name.startswith("Schema/"):
            data = json.loads(raw)
            Draft202012Validator(json.loads(files[f"Schema/{data['type']}.schema.json"])).validate(data)
            count += 1
    assert count == 10


def test_defaults_are_written_and_editing_items_are_not(root):
    def lock(data):
        data["elements"][0] |= dict(locked=True, memo="説明")
        data |= dict(locked=True, suppressedWarnings=[dict(code="NO_EXIT", reason="試験")])
    edit(root, "Scenes/Screens/Title.json", lock)
    deploying.deploy(root, [])
    files = output(root)
    title = json.loads(files["Scenes/Screens/Title.json"])
    assert title["elements"][0]["memo"] == "説明" and title["elements"][0]["rect"]["pivot"] == [0.5, 0.5] and title["bgm"]["mode"] == "Keep"
    project = json.loads(files["Project.json"])
    assert project["inputs"]["Submit"]["keys"] == ["Enter", "Space"] and "snap" not in project
    for name, raw in files.items():
        if name.endswith(".json") and not name.startswith("Schema/"):
            assert not re.search(rb'"(locked|suppressedWarnings|tweenPresets|nodes)":', raw), name


def test_only_used_items_are_written(root):
    def styles(data):
        data["styles"]["Inner"] = dict(states=dict(Normal=dict(image="Used")))
        data["styles"]["Unused"] = dict(states=dict(Normal=dict(image="Spare")))
    edit(root, "Styles.json", styles)
    edit(root, "Prefabs/ShopItem.json", lambda data: data["root"].update(style="Inner"))

    def assets(data):
        for name in ("Used", "Spare", "Icon"):
            data["assets"][name] = dict(kind="Image", path=f"Assets/Images/{name}.png", provisional=name == "Used")
            Image.new("RGBA", (4, 4), "red").save(root / f"Assets/Images/{name}.png")
    edit(root, "Assets.json", assets)
    (root / "Prefabs/Spare.json").write_bytes((root / "Prefabs/ShopItem.json").read_bytes())
    data = deploying.deploy(root, [])
    files = output(root)
    assert list(json.loads(files["Styles.json"])["styles"]) == ["Basic", "Inner"] and data["provisionalAssets"] == ["Used"]
    assert list(json.loads(files["Assets.json"])["assets"]) == ["Decide", "Frame", "Main", "Used"]
    assert "Assets/Images/Used.png" in files and "Assets/Images/Spare.png" not in files and "Prefabs/Spare.json" not in files
    assert "仮の素材: `Used`" in files["README.md"].decode()


def test_images_show_scenes_after_entering(root):
    deploying.deploy(root, [])
    assert execute(["render", "Title", "--output", str(root.parent / "1.png"), "--project", str(root)])["success"]
    with Image.open(root.parent / "1.png") as first, Image.open(root / "Output/Images/Screens/Title.png") as second:
        assert first.convert("RGBA").tobytes() == second.convert("RGBA").tobytes()
    assert json.loads(output(root)["Flow.json"]) == json.loads(json.dumps(queries.flow(saving.load(root)), default=float))


def test_errors_stop_output(root):
    edit(root, "Scenes/Screens/Shop.json", lambda data: data["elements"].append(button("Bad", [go("Nowhere")])))
    assert code(lambda: deploying.deploy(root, [])) == "UNKNOWN_ID" and not (root / "Output").exists()


# ---- 書き込み

def test_output_is_replaced_safely(root):
    first = deploying.deploy(root, [])
    assert first["committed"] and len(first["createdFiles"]) == 30
    assert not deploying.deploy(root, [])["committed"]
    before = tree(root)
    # 制作データを変えると、古くなる。シーンを消すと、出力からも消える
    apply(root, dict(op="SetElement", scene="Shop", id="Tab", values=dict(name="一覧")))
    assert queries.info(saving.load(root))["output"] == dict(exists=True, upToDate=False)
    found = deploying.deploy(root, [])
    assert "Output/Scenes/Screens/Shop.json" in found["modifiedFiles"] and not found["createdFiles"] and tree(root) != before
    assert queries.info(saving.load(root))["output"] == dict(exists=True, upToDate=True)
    # 出力は、保存の履歴に含めない
    assert saving.listing(root)["undoCount"] == 1


def test_foreign_files_need_confirmation(root):
    deploying.deploy(root, [])
    (root / "Output/Memo.txt").write_text("手で置いた", "utf-8")
    (root / "Output/README.md").write_text("書き換えた", "utf-8")
    before = tree(root)
    result = execute(["deploy", "--project", str(root)])
    assert result["exitCode"] == 7 and result["errors"][0]["value"] == ["Output/Memo.txt", "Output/README.md"] and tree(root) == before
    warnings = []
    assert deploying.deploy(root, warnings, dry_run=True)["deletedFiles"] == ["Output/Memo.txt"] and tree(root) == before
    assert "CONFIRMATION_REQUIRED" in [item.code for item in warnings]
    assert deploying.deploy(root, [], confirm=True)["deletedFiles"] == ["Output/Memo.txt"]
    assert not (root / "Output/Memo.txt").exists() and "書き換えた" not in (root / "Output/README.md").read_text("utf-8")


def test_strict_and_expected_revision(root):
    assert code(lambda: deploying.deploy(root, [], strict=True)) == "STRICT_WARNING"
    assert code(lambda: deploying.deploy(root, [], expected="0" * 64)) == "EXTERNAL_MODIFICATION" and not (root / "Output").exists()


@pytest.mark.parametrize("phase", ["Prepared", "Applying", "Applied"])
def test_interrupted_output_is_not_half_written(root, phase):
    class Stop(Exception):
        pass

    def stop(now):
        if now == phase:
            raise Stop
    before = tree(root)
    with pytest.raises(Stop):
        deploying.deploy(root, [], checkpoint=stop)
    assert tree(root) == before
    assert deploying.deploy(root, [])["committed"]


def test_verify_finds_a_difference(root):
    project = saving.load(root)
    files = deploying.build(project)
    assert deploying.compare(project, runtime.Output(files)) == 11
    data = json.loads(files["Scenes/Screens/Title.json"])
    data["elements"][0]["rect"]["position"] = [2, 0]
    changed = files | {"Scenes/Screens/Title.json": json.dumps(data).encode()}
    assert code(lambda: deploying.compare(project, runtime.Output(changed))) == "IMAGE_DIFFERENCE"
    del data["elements"][0]["visible"]
    assert code(lambda: runtime.Output(files | {"Scenes/Screens/Title.json": json.dumps(data).encode()})) == "INVALID_VALUE"
    assert code(lambda: runtime.Output({name: raw for name, raw in files.items() if name != "Assets/Images/Frame.png"})) == "MISSING_FILE"


# ---- README

def names(schema):
    """Schema にある項目の名前と、選択肢の値。"""
    if isinstance(schema, dict):
        for key, item in schema.items():
            if key in ("properties", "$defs"):
                yield from item if key == "properties" else ()
                yield from names(list(item.values()))
                continue
            if key == "enum":
                yield from (value for value in item if value is not None)
            elif key == "const" and isinstance(item, str):
                yield item
            yield from names(item)
    elif isinstance(schema, list):
        for item in schema:
            yield from names(item)


def test_guide_explains_every_item():
    text = (GUIDE / "README.md").read_text("utf-8") + (GUIDE / "Easing.md").read_text("utf-8")
    wanted = {name for kind in json_io.kinds() if kind.startswith("Runtime") for name in names(json_io.schema(kind))}
    known = set(re.findall(r"[A-Za-z][A-Za-z0-9]*", text))
    # 向きと曲線の組み合わせ、キーとボタンの名前、文書の種類は、個別には説明しない
    left = {name for name in wanted - known if not re.fullmatch(r"(In|Out|InOut)[A-Z]\w+|[A-Z0-9]|F\d+|Runtime\w+", name)}
    left -= {"formatVersion", "LeftShoulder", "RightShoulder", "LeftTrigger", "RightTrigger", "Start", "Select", "Enter", "Escape", "Tab", "Backspace", "Delete",
             "Insert", "Home", "End", "PageUp", "PageDown", "Shift", "Control", "Alt"}
    left = {name for name in left if not re.fullmatch(r"(DPad)\w+", name)}
    assert left == set()


def test_guide_has_the_same_easing_as_specification():
    text = (GUIDE / "Easing.md").read_text("utf-8")
    source = (ROOT / "documents/06-Easing.md").read_text("utf-8")
    lines = [line for line in source.split("## 1.")[1].split("## 4.")[0].splitlines()[1:] if line and not line.startswith("#")]
    assert len(lines) > 60 and all(line.replace("**", "") in text for line in lines)


def test_guide_lists_what_the_program_does(root):
    def change(data):
        data["elements"][0]["children"][0]["interactions"][0]["actions"][1]["cases"][0]["memo"] = "1 つ | 以上"
        data["triggers"].append(dict(id="Ready", event="RuntimeEvent", name="Loaded", actions=[dict(action="RuntimeCall", name="Prepare", memo="準備\n2 行目")]))
    edit(root, "Scenes/Screens/Title.json", change)
    edit(root, "Scenes/Layouts/Goods.json", lambda data: data["elements"][0].update(data=dict(key="shop.goods", valueType="List", indexKeys=["shop.category"], memo="品"), indexKey="shop.goodsIndex"))
    deploying.deploy(root, [])
    text = output(root)["README.md"].decode()
    for line in ("| Prepare | Title / - / Ready | なし | なし | 待つ | 準備<br>2 行目 |", "| Title / Start / Start_Click | データあり | 1 つ \\| 以上 |", "| Loaded | Title |  |",
                 "| shop.goods | List | Goods / List | `shop.category` | 品 |", "| `shop.goodsIndex` | Goods / List |  |", "| `shop.category` |  | Goods / List |"):
        assert line in text
    assert "{{" not in text and all((root / "Output" / path).is_file() for path in re.findall(r"\]\((Images/[^)]+)\)", text))


# ---- 遷移図とノード

def test_ports_follow_the_order_of_elements(root):
    model = saving.load(root).model
    found = [(port.text, port.depth, [target for _, target in port.links], port.marks) for port in graph.ports(model, model.scenes["Title"])]
    assert found == [("Start：押す", 0, [], []), ("データあり", 1, ["Confirm"], []), ("Yes", 2, ["Shop"], ["トースト"]), ("No", 2, [], ["閉じるだけ"]),
                     ("データなし", 1, ["Shop"], []),
                     ("（時間 30 秒）", 0, ["Shop"], [])]
    assert graph.overrides(model) == [] and [port.marks for port in graph.ports(model, model.scenes["Confirm"])] == [["閉じる"], ["閉じる"], ["閉じる No"]]


def overlap(model):
    shapes, places = graph.nodes(model), graph.places(model)
    boxes = [(x, y - shapes[id].size[1], x + shapes[id].size[0], y) for id, (x, y) in places.items()]
    return any(a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3] for n, a in enumerate(boxes) for b in boxes[:n])


def test_arranged_nodes_do_not_overlap(root):
    model = saving.load(root).model
    places = graph.places(model)
    assert set(places) == set(model.scenes) and not overlap(model) and places["Title"] == (0, 0) and places["Shop"][0] > 0
    # 位置を決めたノードは動かさず、残りだけを並べる
    apply(root, dict(op="SetNodePosition", id="Shop", position=[-500, 300]))
    model = saving.load(root).model
    assert graph.places(model)["Shop"] == (-500, 300) and not overlap(model)
    apply(root, dict(op="ArrangeNodes"))
    model = saving.load(root).model
    assert {id: tuple(map(float, item["position"])) for id, item in model.view.data["nodes"].items()} == places


def test_many_nodes_stay_in_a_wide_rectangle(tmp_path):
    def change(files):
        for number in range(60):
            files[f"Scenes/Screens/S{number}.json"] = dict(type="Screen", formatVersion=1, elements=[button("Go", [go(f"S{(number + 1) % 60}")])])
    model = saving.load(build(tmp_path / "Game", change)).model
    places = graph.places(model)
    wide, high = max(x for x, _ in places.values()), max(-y for _, y in places.values())
    assert not overlap(model) and high < wide < high * 3


def test_render_flow(root):
    edit(root, "Scenes/Screens/Shop.json", lambda data: data["layouts"][0].update(overrides={"Back_Click": [go("Title")]}))
    apply(root, dict(op="SetNotes", notes=[dict(text="注釈\n2 行目", position=[-300, 0], size=[200, 60])]))
    out = [root.parent / name for name in ("1.png", "2.png")]
    sizes = [execute(["render-flow", "--output", str(path), "--project", str(root)])["data"]["size"] for path in out]
    assert out[0].read_bytes() == out[1].read_bytes() and sizes[0][0] > 900
    with Image.open(out[0]) as image:
        # 左の余白 60 の次に、注釈がある
        assert image.getpixel((62, 100)) == (0x3A, 0x36, 0x26) and image.getpixel((5, 5)) == (0x1B, 0x1E, 0x24)
    deploying.deploy(root, [])
    assert (root / "Output/Images/Flow.png").read_bytes() == out[0].read_bytes()


# ---- 退避したデータ

def stash(root, **values):
    """保存していない変更を、退避する。"""
    project = saving.load(root)
    data = json.loads((root / "Scenes/Screens/Shop.json").read_bytes()) | values
    assets = json.loads((root / "Assets.json").read_bytes())
    assets["assets"]["New"] = dict(kind="Image", path="Assets/Images/New.png")
    changed = Project(root, {"Scenes/Screens/Shop.json": json.dumps(data, ensure_ascii=False).encode(), "Assets.json": json.dumps(assets).encode(),
                             "Assets/Images/New.png": (root / "Assets/Images/Frame.png").read_bytes(), "Assets/Images/Loose.png": b"x",
                             "Prefabs/ShopItem.json": (root / "Prefabs/ShopItem.json").read_bytes()}, project)
    return recovering.put(changed, project.revision)


def command(root, *args):
    return execute([*args, "--project", str(root)])


def test_recover_saves_and_can_be_undone(root):
    before = tree(root)
    token = stash(root, name="退避")
    listed = command(root, "autosaves")["data"]["autosaves"]
    assert [(item["id"], item["baseChanged"]) for item in listed] == [(token, False)] and tree(root) == before
    assert command(root, "recover", "--id", token, "--dry-run")["data"]["createdFiles"] == ["Assets/Images/New.png"] and tree(root) == before
    result = command(root, "recover", "--id", token, "--message", "戻した")
    assert result["success"], result
    assert saving.load(root).model.scenes["Shop"].data["name"] == "退避" and command(root, "autosaves")["data"]["autosaves"] == []
    assert saving.listing(root)["generations"][0]["message"] == "戻した" and not (root / "Assets/Images/Loose.png").exists()
    saving.step(root, True, [])
    assert tree(root) == before


def test_recover_after_other_changes_needs_confirmation(root):
    token = stash(root, name="退避")
    apply(root, dict(op="CreateScene", kind="Screen", id="Later"))
    assert command(root, "autosaves")["data"]["autosaves"][0]["baseChanged"]
    result = command(root, "recover", "--id", token)
    assert result["exitCode"] == 7 and "Later" in saving.load(root).model.scenes
    assert command(root, "recover", "--id", token, "--confirm")["data"]["deletedFiles"] == ["Scenes/Screens/Later.json"]


def test_discard_and_limit(root):
    tokens = [stash(root, name=str(number)) for number in range(5)]
    left = [item["id"] for item in autosaves.listing(root)]
    assert len(left) == autosaves.KEEP and tokens[-1] in left
    assert command(root, "discard-autosave", "--id", left[0], "--dry-run")["success"] and len(autosaves.listing(root)) == 3
    assert command(root, "discard-autosave", "--id", left[0])["success"] and len(autosaves.listing(root)) == 2
    assert command(root, "discard-autosave", "--id", left[0])["errors"][0]["code"] == "UNKNOWN_ID"
    assert command(root, "recover", "--id", "../x")["errors"][0]["code"] == "INVALID_ARGUMENT"
    (root / autosaves.FOLDER / f"{'0' * 32}.zip").write_bytes(b"broken")
    result = command(root, "autosaves")
    assert len(result["data"]["autosaves"]) == 2 and [item["code"] for item in result["warnings"]] == ["READ_FAILED"]


# ---- 仕様との対応

def test_every_command_and_operation_is_documented_and_tested():
    text = (ROOT / "documents/04-CliSpecification.md").read_text("utf-8")
    tests = "".join(path.read_text("utf-8") for path in Path(__file__).parent.glob("test_*.py"))
    table = text.split("| 対象 | 操作 | 主な項目 |")[1].split("\n\n")[0]
    assert set(re.findall(r"`([A-Z]\w+)`", table.replace("`values`", ""))) == set(OPERATIONS)
    for name in COMMANDS:
        assert re.search(rf"[`、 ]{re.escape(name)}[` ]", text), name
        assert re.search(rf'"{re.escape(name)}"', tests), name
    for name in OPERATIONS:
        assert re.search(rf'"{name}"', tests), name


# ---- 見本

@pytest.mark.parametrize("name", ["ForestShop", "TaskBoard"])
def test_sample_output_is_up_to_date(name):
    """見本の指示書は、今のツールで作ったものと同じとする。違えば、make_samples.py で作り直す。"""
    project = saving.load(ROOT / "Samples" / name)
    errors, warnings, _ = queries.validate(project)
    assert errors == [] and {item.code for item in warnings} == {"PROVISIONAL_ASSET"}
    assert deploying.build(project) == output(project.root)
