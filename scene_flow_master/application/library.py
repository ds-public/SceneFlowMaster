"""素材、スタイル、共通設定の画面で使う、一覧の調べ方と、操作列の生成。"""

import math
from pathlib import Path
import re

from ..adapters import json_io
from ..core.dataset import table_images
from ..core.ids import RESERVED
from ..core.model import Document
from ..core.references import all_references
from . import composing
from .easel import Easel
from .importing import SUFFIXES

# スタイルの見本にする部品。部品の側のほかの設定がなくても、見た目を確かめられるもの
SAMPLES = ("Button", "TabButton", "CheckBox", "RadioButton", "Slider", "ProgressBar", "TextInput", "DropDown", "Panel", "Label")
SAMPLE = "Sample"


def used(model):
    """参照されている (種別, ID)。種別は、asset、style、input など。"""
    return {(item.kind.partition(":")[0], item.name) for item in all_references(model)} | {("asset", item[0]) for item in table_images(model)}


# ---- 素材


def kinds_of(path):
    """拡張子から決まる、取り込める種類。"""
    suffix = Path(path).suffix.lower()
    return [kind for kind in ("Image", "Se", "Bgm", "Font") if suffix in SUFFIXES[kind]]


def suggest(path, kind, names):
    """ファイル名から作る ID。使えない名前なら、種類の名前に番号を付ける。names は、すでに使っている名前。"""
    stem = Path(path).stem
    if re.fullmatch("[A-Za-z0-9_-]{1,64}", stem) and stem.upper() not in RESERVED:
        return stem
    known, number = {name.casefold() for name in names}, 1
    while f"{kind}{number}".casefold() in known:
        number += 1
    return f"{kind}{number}"


def nearest(size, base):
    """基準の大きさの整数倍のうち、最も近いもの。"""
    return max(1, math.floor(float(size) / base + 0.5)) * base


def set_font(model, asset):
    """既定のフォントを変える操作。ビットマップ系なら、文字の大きさも使えるものに直す。"""
    values, item = dict(asset=asset), model.assets.data["assets"][asset]
    size = model.project.data["font"]["size"]
    if item["render"] == "Bitmap" and size % item["baseSize"]:
        values["size"] = nearest(size, item["baseSize"])
    return dict(op="SetProject", values=dict(font=values))


# ---- 警告の抑制


def entries(document):
    """シーンの、警告の抑制の一覧。"""
    return [{key: value for key, value in item.items() if value is not None} for item in document.data["suppressedWarnings"]]


def matches(entry, problem):
    return entry["code"] == problem.code and entry.get("element") in (None, problem.place.get("element"))


def suppress(model, problem, reason, whole=False):
    """警告を抑制する操作。whole なら、シーン全体とし、部品ごとの同じ抑制はまとめる。"""
    scene, element = problem.place["scene"], None if whole else problem.place.get("element")
    kept = [item for item in entries(model.scenes[scene])
            if not (item["code"] == problem.code and (element is None or item.get("element") == element))]
    new = dict(code=problem.code, reason=reason) | (dict(element=element) if element else {})
    return dict(op="SetScene", id=scene, values=dict(suppressedWarnings=[*kept, new]))


def change_suppression(model, scene, index, reason=None):
    """抑制の理由を変えるか、reason がなければ取り消す操作。"""
    items = entries(model.scenes[scene])
    items[index:index + 1] = [items[index] | dict(reason=reason)] if reason else []
    return dict(op="SetScene", id=scene, values=dict(suppressedWarnings=items))


def suppressions(model, hidden):
    """(シーンの ID, 番号, 抑制, 抑制している警告) の一覧。警告が空のものは、今は出ていない。"""
    return [(id, index, entry, [item for item in hidden if item.place.get("scene") == id and matches(entry, item)])
            for id, document in sorted(model.scenes.items()) for index, entry in enumerate(entries(document))]


# ---- スタイルと Tween の見本


def sample_size(model):
    """見本の部品の幅と高さ。既定の文字の大きさに合わせる。"""
    size = float(model.project.data["font"]["size"])
    return math.ceil(size * 8), math.ceil(size * 2)


def sample(project, kind, style, state="Normal", tweens=None, moment=None, background="#00000000"):
    """部品を 1 つだけ置いた画面の Easel。制作データには加えない。"""
    model = project.model
    size = sample_size(model)
    blank = Document("Screen", "", json_io.filled("Screen", dict(type="Screen", formatVersion=1)), SAMPLE)
    element = composing.new_element(project, blank, kind, size=list(size))
    element["style"] = style
    if kind in ("Slider", "ProgressBar"):
        element["value"] = element.get("max", 1) / 2
    if kind == "TextInput":
        element["value"] = "文字"
    if kind == "DropDown":
        element |= dict(options=[dict(id="A", text="項目")], selected="A")
    if kind in ("CheckBox", "RadioButton"):
        element["checked" if kind == "CheckBox" else "selected"] = state == "Selected"
    if tweens:
        element["tweens"] = tweens
    data = dict(type="Screen", formatVersion=1, background=background, elements=[element])
    # 状態の倍率と、Tween の動きが見えるように、周りを空ける
    area = (size[0] * 2, size[1] * 4) if tweens is not None else (size[0] * 5 // 4, size[1] * 2)
    states = {element["id"]: {state}} if state != "Normal" else {}
    return Easel(project, Document("Screen", "", json_io.filled("Screen", data), SAMPLE), area, states=states, moment=moment)


def cursor_sample(project):
    """見本のボタンに、コンソール操作のカーソルを合わせた画像。"""
    styles = project.model.styles.data["styles"]
    easel = sample(project, "Button", "Button" if "Button" in styles else min(styles, key=str.casefold, default=None), "Focused", tweens={})
    node = easel.shown().find(easel.document.data["elements"][0]["id"])
    return easel.painter.image(easel.area, [*easel.items(), *easel.painter.cursor(node)])
