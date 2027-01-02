"""M8 の完了条件。素材とスタイルだけがある状態から、画面の操作だけで見本を作り直し、元のデータと比べる。"""

import json
import os
from pathlib import Path
import shutil

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("pytestqt")

import test_flow_samples as flow_samples
from gui_sample import Clock, Pad, Silent
from scene_driver import Artist
from scene_flow_master.gui import preview
from scene_flow_master.gui import window as window_module
from scene_flow_master.gui.window import Window

SAMPLES = Path(__file__).resolve().parents[2] / "Samples"


def differences(made, wanted, place):
    """違う項目の場所と、両方の値。"""
    if isinstance(made, dict) and isinstance(wanted, dict):
        for key in {**made, **wanted}:
            yield from differences(made.get(key), wanted.get(key), f"{place}/{key}")
    elif isinstance(made, list) and isinstance(wanted, list) and len(made) == len(wanted):
        for index, (a, b) in enumerate(zip(made, wanted)):
            yield from differences(a, b, f"{place}/{index}")
    elif made != wanted:
        yield f"{place}: {made} / {wanted}"


def settled(data):
    """画面では、ステートだけの位置と Tween の、すべての項目を保存する。書いていない項目は、部品の値で補って比べる。"""
    def walk(items):
        for item in items:
            yield item["id"], item
            yield from walk(item.get("children", ()))
    found = dict(walk(data.get("elements", ())))
    for state in data.get("stateMachine", {}).get("states", ()):
        for id, item in state["elements"].items():
            if "place" in item:
                item["place"] = {name: found[id]["rect"].get(name, [0.5, 0.5]) for name in ("anchorMin", "anchorMax", "pivot")} | item["place"]
            if "tweens" in item:
                item["tweens"] = {phase: found[id].get("tweens", {}).get(phase, []) for phase in ("enter", "exit")} | item["tweens"]
    return data


def plain(data, arranged=False):
    """自動で整列する親の子は、アンカー、ピボット、位置を使わないため、比べない。タブビューの中のタブでは、グループも使わない。"""
    for item in data.get("elements") or data.get("children") or [data["root"]] if "root" in data or "elements" in data or "children" in data else ():
        if arranged:
            item["rect"] = {name: value for name, value in item["rect"].items() if name == "sizeDelta"}
        if item["type"] == "TabView":
            for tab in item["children"]:
                tab.pop("group", None)
        plain(item, item.get("arrange", "None") != "None" or item["type"] == "TabView")
    return data


@pytest.mark.parametrize("name", ["ForestShop", "TaskBoard"])
def test_same_sample(name, qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr(window_module, "PreviewWindow", lambda parent: preview.PreviewWindow(parent, audio=Silent, clock=Clock(), pad=Pad()))
    root = flow_samples.empty(name, tmp_path / name)
    prefabs = {path.stem: json.loads(path.read_bytes()) for path in sorted((SAMPLES / name / "Prefabs").glob("*.json"))}
    shutil.rmtree(root / "Prefabs")
    wanted = {path: data | dict(id=Path(path).stem) for path, data in flow_samples.scenes(SAMPLES / name).items()}
    window = Window()
    qtbot.addWidget(window)
    monkeypatch.setattr(window, "ask", lambda *args: pytest.fail(str(args)))
    window.resize(1600, 1000)
    window.show()
    window.open_project(root)
    window.flow.painter.stop()
    hand = Artist(window, monkeypatch)
    for id, data in prefabs.items():
        hand.prefab(id, data)
    window.tabs.setCurrentIndex(0)
    for data in wanted.values():
        hand.scene(data["type"], data["id"], data.get("name", ""))
    for data in wanted.values():
        hand.paint(data["id"], data)
    window.tabs.setCurrentIndex(0)
    # 部品はすでにあるので、動作の組み立てだけを行う
    monkeypatch.setattr(hand, "part", lambda *args: None)
    flow_samples.make(hand, wanted, False)
    for data in wanted.values():
        if data.get("stateMachine"):
            hand.dress_states(data["id"], data["stateMachine"])
    window.tabs.setCurrentIndex(0)
    first = json.loads((SAMPLES / name / f"{name}.sfm.json").read_bytes())["startScreen"]
    window.flow.select(first)
    if window.flow.inspector.scene_panel.first_button.isEnabled():
        hand.click(window.flow.inspector.scene_panel, "開始スクリーンに設定する")
    assert window.save()
    paths = [*wanted, *(f"Prefabs/{id}.json" for id in prefabs), f"{name}.sfm.json"]

    def wanted_of(path):
        data = json.loads((SAMPLES / name / path).read_bytes())
        data.pop("testData", None)
        return data
    gaps = [gap for path in paths for gap in differences(settled(plain(json.loads((root / path).read_bytes()))), settled(plain(wanted_of(path))), path)]
    assert not gaps, "\n".join(gaps)
