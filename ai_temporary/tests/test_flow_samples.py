"""M7 の完了条件。シーンのない状態から、画面の操作だけで見本と同じ遷移を作り、CLI の操作列の結果と比べる。"""

import json
import os
from pathlib import Path
import shutil

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("pytestqt")

from flow_driver import Hand
from gui_sample import Clock, Pad, Silent
from scene_flow_master.application import saving
from scene_flow_master.cli import execute
from scene_flow_master.gui import preview
from scene_flow_master.gui import window as window_module
from scene_flow_master.gui.window import Window

SAMPLES = Path(__file__).resolve().parents[2] / "Samples"
FLOW = ("results", "cancelResult", "triggers", "layouts")


def empty(name, root):
    """見本から、シーンとノードの位置を除いたもの。素材、部品、スタイルは残す。"""
    shutil.copytree(SAMPLES / name, root, ignore=shutil.ignore_patterns(".SceneFlowMaster", "Output", "Scenes", "FlowView.json"))
    file = root / f"{name}.sfm.json"
    data = json.loads(file.read_bytes())
    data.pop("startScreen")
    file.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", "utf-8", newline="\n")
    return root


def scenes(root):
    return {path.relative_to(root).as_posix(): json.loads(path.read_bytes()) for path in sorted((root / "Scenes").rglob("*.json"))}


def parts(items):
    """動作を持つ部品だけを、階層をほどいて並べる。"""
    for item in items:
        if item.get("interactions") or item.get("layout"):
            yield item
        yield from parts(item.get("children", ()))


def flow(data):
    """遷移に関わる内容だけを取り出す。"""
    found = {name: data[name] for name in FLOW if name in data}
    if "stateMachine" in data:
        found["states"] = [(state["id"], state.get("triggers", [])) for state in data["stateMachine"]["states"]]
    return found | {item["id"]: [item.get("interactions"), item.get("layout")] for item in parts(data.get("elements", ()))}


def make(hand, wanted, create=True):
    for data in wanted.values() if create else ():
        hand.scene(data["type"], data["id"], data.get("name", ""))
    for data in wanted.values():
        if data.get("results"):
            hand.results(data["id"], data["results"], data["cancelResult"])
        for item in parts(data.get("elements", ())):
            hand.part(data["id"], item["type"], item["id"], item.get("itemPrefab"))
        if data.get("layouts"):
            hand.layouts(data["id"], data["layouts"])
        if data.get("stateMachine"):
            hand.add_states(data["id"], data["stateMachine"])
    hand.click(hand.page, "並べ直す")
    for data in wanted.values():
        for item in parts(data.get("elements", ())):
            if item.get("layout"):
                hand.wire(data["id"], (item["id"], "Selected"), (), item["layout"])
            for start in item.get("interactions", ()):
                hand.start(data["id"], item["id"], start)
        for start in data.get("triggers", ()):
            hand.start(data["id"], None, start)
    hand.click(hand.page, "並べ直す")
    for data in wanted.values():
        for use in data.get("layouts", ()):
            for start, actions in use.get("overrides", {}).items():
                hand.override(data["id"], use["layout"], start, actions)


@pytest.mark.parametrize("name", ["ForestShop", "TaskBoard"])
def test_same_flow_as_sample(name, qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr(window_module, "PreviewWindow", lambda parent: preview.PreviewWindow(parent, audio=Silent, clock=Clock(), pad=Pad()))
    wanted = {path: data | dict(id=Path(path).stem) for path, data in scenes(SAMPLES / name).items()}
    root = empty(name, tmp_path / "Gui")
    window = Window()
    qtbot.addWidget(window)
    monkeypatch.setattr(window, "ask", lambda *args: pytest.fail(str(args)))
    window.resize(1600, 1000)
    window.show()
    window.open_project(root)
    window.flow.painter.stop()
    hand = Hand(window, monkeypatch)
    first = json.loads((SAMPLES / name / f"{name}.sfm.json").read_bytes())["startScreen"]
    make(hand, wanted)
    window.flow.select(first)
    if window.flow.inspector.scene_panel.first_button.isEnabled():
        hand.click(window.flow.inspector.scene_panel, "開始スクリーンに設定する")
    assert window.save()
    made = scenes(root)
    assert {path: flow(data) for path, data in made.items()} == {path: flow(data) for path, data in wanted.items()}
    assert saving.load(root).model.project.data["startScreen"] == first

    # 同じ部品を置いた所から、CLI の操作列だけで同じ遷移を作る
    other, operations = empty(name, tmp_path / "Cli"), []
    for path, data in made.items():
        values = {key: value for key, value in data.items() if key not in ("type", "formatVersion", *FLOW)}
        values["elements"] = [{key: value for key, value in item.items() if key not in ("interactions", "layout")} for item in data.get("elements", ())]
        operations.append(dict(op="CreateScene", kind=data["type"], id=Path(path).stem, values=values))
    for path, data in wanted.items():
        id = data["id"]
        for item in parts(data.get("elements", ())):
            if item.get("layout"):
                operations.append(dict(op="SetElement", scene=id, id=item["id"], values=dict(layout=item["layout"])))
            operations += [dict(op="SetInteraction", scene=id, element=item["id"], interaction=start) for start in item.get("interactions", ())]
        operations += [dict(op="SetTrigger", scene=id, trigger=start) for start in data.get("triggers", ())]
        operations += [dict(op="SetScreenLayout", screen=id, **use) for use in data.get("layouts", ())]
        if data.get("results"):
            operations.append(dict(op="SetScene", id=id, values=dict(results=data["results"], cancelResult=data["cancelResult"])))
    operations.append(dict(op="SetProject", values=dict(startScreen=first)))
    file = tmp_path / "Operations.json"
    file.write_text(json.dumps(dict(type="Operations", formatVersion=1, operations=operations), ensure_ascii=False), "utf-8")
    result = execute(["apply", "--input", str(file), "--project", str(other)])
    assert result["success"], result["errors"]
    for path in [*made, f"{name}.sfm.json"]:
        assert (root / path).read_bytes() == (other / path).read_bytes(), path
