"""JSON Schema の 1 つの項目から、入力欄を作る。型に合わない値は、入力できない。"""

from .fields import Check, Choice, Line, Maybe, Memo, Real, Several, Tint
from .scene_names import value_name

MOST = 100000
# 欄ごとの見出し
AXES, AROUND = ("X", "Y"), ("左", "下", "右", "上")
SIZES = {"contentSize", "handleSize"}


def choices(model, ref, none=None):
    """x-ref の示すものの (ID, 表示) の一覧。none があれば、指定しないときの表示とする。"""
    kind, _, detail = ref.partition(":")
    if kind == "asset":
        table = {id: item["name"] for id, item in model.assets.data["assets"].items() if item["kind"] == detail}
    elif kind == "style":
        table = {id: item["name"] for id, item in model.styles.data["styles"].items()}
    elif kind == "component":
        table = {id: item.data["name"] for id, item in model.components.items()}
    elif kind == "input":
        table = {id: item["name"] for id, item in model.project.data["inputs"].items()}
    else:
        table = {id: item.data["name"] for id, item in model.scenes.items() if item.kind.lower() == kind}
    found = [(id, f"{id}　{name}" if name else id) for id, name in sorted(table.items())]
    return ([(None, none)] if none else []) + found


def number(spec, value, changed, tip="", suffix="", step=None, low=None, high=None):
    whole = spec.get("type") == "integer"
    field = Real(low if low is not None else spec.get("minimum", -MOST), high if high is not None else spec.get("maximum", MOST), value, changed,
                 step or (1 if whole or "maximum" not in spec else 0.05), tip, suffix)
    if whole:
        field.setDecimals(0)
    return field


def field(model, name, spec, value, changed, label="", tip=""):
    """項目に合う欄。changed(値) が False を返すと、前の値に戻す。"""
    kinds = spec["type"] if isinstance(spec["type"], list) else [spec["type"]]
    if "enum" in spec:
        return Choice([(item, value_name(name, item)) for item in spec["enum"]], value, changed, tip)
    if "x-ref" in spec:
        none = "なし" if "null" in kinds else None
        if name == "font":
            none = "既定のフォント"
        return Choice(choices(model, spec["x-ref"], none), value, changed, tip)
    if "boolean" in kinds:
        return Check(label, value, changed, tip)
    if spec.get("format") == "argb":
        return Tint(value, changed, tip)
    if "array" in kinds:
        many = spec["minItems"]
        marks = AROUND if many == 4 else ("幅", "高さ") if name in SIZES else ("横", "縦") if name == "spacing" else AXES

        def several(value, changed):
            return Several(marks, value, changed, spec["items"].get("minimum", -MOST), MOST, 1, tip)
        return Maybe(value, changed, several, [8, 8], tip=tip) if "null" in kinds else several(value, changed)
    if kinds[0] in ("number", "integer"):
        seconds = "x-decimals" in spec
        if "null" in kinds:
            return Maybe(value, changed, lambda value, changed: number(spec, value, changed, tip), 12, tip=tip)
        return number(spec, value, changed, tip, " 秒" if seconds else "", 0.05 if seconds else None)
    if "null" in kinds:
        # 空にすると、指定しないものとする
        return Line(value or "", lambda text: changed(text or None), tip, most=spec.get("maxLength", 1000))
    if name in ("value", "memo") and spec.get("maxLength", 4000) > 200:
        return Memo(value, changed, tip)
    need = spec.get("minLength", 0)
    return Line(value, lambda text: changed(text) if len(text.strip()) >= need else False, tip, most=spec.get("maxLength", 1000))


def put(widget, value):
    """欄に、制作データの値を示す。"""
    widget.load("" if value is None and isinstance(widget, Line) else value)
