"""入力ガイドアイコン。入力モードとゲームパッドの種類から、表示する図柄を決める。documents/02-Specification.md 第 5.6 節。"""

from dataclasses import dataclass

from .icons import PADS
from .model import elements

# 入力モード。ポインター操作は、マウス、ゲームパッドの左スティック、タッチ。コンソール操作は、キーボードとゲームパッド
MOUSE, KEYBOARD, GAMEPAD, STICK, TOUCH = MODES = "MousePointer", "KeyboardConsole", "GamepadConsole", "GamepadPointer", "Touch"
WAYS = ("Up", "Down", "Left", "Right")
# 部品の input には使えない、役割の決まった入力
FIXED = {"Submit", "Cancel", *WAYS}
# 図柄を差し替える素材の、ID の頭に付ける名前
PREFIX = "Guide_"
# 使われない間の濃さ
FAINT = 0.4


@dataclass(frozen=True)
class Device:
    """表示に使う機器。"""

    mode: str = MOUSE
    pad: str = PADS[0]


def buttons(project, name, pad):
    """入力に割り当てたゲームパッドのボタン。Switch では、決定と取消を入れ替えられる。"""
    if pad == "Switch" and project["gamepad"]["swapOnSwitch"]:
        name = dict(Submit="Cancel", Cancel="Submit").get(name, name)
    return project["inputs"].get(name, {}).get("buttons", ())


def icon(project, item, device):
    """図柄の名前。今の機器で使えない操作なら None。item は、source と input を持つ。"""
    source, mode = item["source"], device.mode
    padded = mode in (GAMEPAD, STICK)
    if mode == TOUCH:
        return None
    if source in ("Pointer", "Scroll"):
        if mode == KEYBOARD:
            return None
        return f"{device.pad}_{dict(Pointer='LeftStick', Scroll='RightStick')[source]}" if padded else dict(Pointer="Mouse_Move", Scroll="Mouse_Wheel")[source]
    inputs = project["inputs"]
    if source == "Directions":
        if padded:
            first = [next(iter(buttons(project, way, device.pad)), None) for way in WAYS]
            name = "DPad" if first == [f"DPad{way}" for way in WAYS] else first[0]
            return name and f"{device.pad}_{name}"
        first = [next(iter(inputs[way]["keys"]), None) for way in WAYS]
        name = "Arrows" if first == list(WAYS) else "WASD" if first == list("WSAD") else first[0]
        return name and f"Key_{name}"
    if item["input"] not in inputs:
        return None
    if padded:
        found = buttons(project, item["input"], device.pad)
        return f"{device.pad}_{found[0]}" if found else None
    assigned = inputs[item["input"]]
    if mode == MOUSE and assigned.get("mouse"):
        return f"Mouse_{assigned['mouse'][0]}"
    return f"Key_{assigned['keys'][0]}" if assigned["keys"] else None


def cancels(document):
    """キャンセルの入力に反応するシーンか。"""
    data = document.data
    return bool(data.get("cancelElement") or data.get("cancelResult")) or any(
        item["event"] == "Input" and item["input"] == "Cancel" for item in data.get("triggers", ()))


def listed(documents):
    """共通のガイドに示す項目。documents は、操作を受け付けるシーンを、手前から並べたもの。"""
    for document in documents:
        if document.data.get("guides") is not None:
            return document.data["guides"]
    names = ["Submit"] + (["Cancel"] if any(map(cancels, documents)) else [])
    return [dict(source="Input", input=name, text=None) for name in names]


def used(model):
    """入力ガイドアイコンを使うプロジェクトか。"""
    return model.project.data["guideBar"]["enabled"] or any(
        element["type"] == "InputGuide" for document in (*model.scenes.values(), *model.components.values()) for _, element in elements(document))
