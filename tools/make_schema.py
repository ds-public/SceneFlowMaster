"""JSON Schema を作り直す。documents/03-DataFormat.md の項目を変えたら、ここを直して実行する。

使い方: python tools/make_schema.py

Schema の独自の項目は次のとおり。
- x-id は、ID の規則に従う文字列。
- x-ref は、参照先の種別。asset は、asset:Image のように素材の種類を付ける。
- x-element は、UI 部品。診断で場所を示すために使う。
- x-decimals は、小数点以下の最大の桁数。
- x-discriminator は、oneOf のどれを使うかを決める項目。x-names は、oneOf の順に並べた、その値。
- x-present は、その項目があれば oneOf の 1 つ目、なければ 2 つ目を使うことを示す。3 つ目は null とする。
"""

import json
from pathlib import Path

FOLDER = Path(__file__).resolve().parents[1] / "scene_flow_master" / "schema"
END = "(?![\\s\\S])"

# --- 書き方の部品 ---


def default(schema, value):
    return dict(schema, default=value)


def optional(schema):
    """省略でき、既定値が状況で変わる項目。"""
    return dict(schema, **{"x-optional": True})


def obj(properties, extra=None):
    required = [key for key, part in properties.items() if "default" not in part and not part.get("x-optional")]
    cleaned = {key: {k: v for k, v in part.items() if k != "x-optional"} for key, part in properties.items()}
    return dict(type="object", properties=cleaned, required=required, additionalProperties=extra or False)


def table(item, names=None):
    """ID をキーとする表。"""
    return dict(type="object", propertyNames=names or ID, additionalProperties=item)


def array(item, **limits):
    return dict(type="array", items=item, **limits)


def enum(*values):
    return dict(type="string", enum=list(values))


def number(low=None, high=None, kind="number"):
    return dict(type=kind) | ({} if low is None else dict(minimum=low)) | ({} if high is None else dict(maximum=high))


def nullable(schema):
    return dict(schema, type=[schema["type"], "null"])


def union(key, names):
    return {"oneOf": [ref(name) for name in names], "x-discriminator": key, "x-names": [name.split("_")[-1] for name in names]}


def ref(name):
    return {"$ref": f"#/$defs/{name}"}


def text(limit=None, low=None):
    return dict(type="string") | ({} if limit is None else dict(maxLength=limit)) | ({} if low is None else dict(minLength=low))


ID = {"type": "string", "pattern": f"^[A-Za-z0-9_-]{{1,64}}{END}", "x-id": True}
BOOL = dict(type="boolean")
# プロジェクトからの相対パス。../ を使える。PC ごとに変わる絶対パスは書けない
FOLDER_PATH = dict(type="string", pattern=f"^(?!/)[^\\\\:]+{END}", maxLength=400)
COLOR = dict(type="string", pattern=f"^#([0-9A-Fa-f]{{6}}|[0-9A-Fa-f]{{8}}){END}", format="argb")
SECONDS = {"type": "number", "minimum": 0, "x-decimals": 3}
RATIO = number(0, 1)
NAME, MEMO = default(text(100), ""), default(text(4000), "")
KEY = text(100, 1)


def target(kind):
    return dict(ID, **{"x-ref": kind})


def vector(item=None, count=2):
    return array(item or number(), minItems=count, maxItems=count)


EDGES = vector(number(0), 4)
OFF = default(BOOL, False)
ON = default(BOOL, True)
WHITE = "#FFFFFFFF"
HEAD = dict(formatVersion=dict(type="integer", const=1))


def head(kind, field="type"):
    return {field: dict(type="string", const=kind)}


# --- Tween、文字、見た目 ---

EASES = ["Linear", "Step", *(side + curve for curve in
         ("Sine", "Quad", "Cubic", "Quart", "Quint", "Expo", "Circ", "Back", "Elastic", "Bounce")
         for side in ("In", "Out", "InOut"))]
TIMES = dict(delay=default(SECONDS, 0), duration=default(SECONDS, 0.15), ease=default(enum(*EASES), "Linear"))
TWEEN_VALUES = dict(position=("offset", vector()), rotation=("offset", number()), scale=("value", vector(number(0))),
                    opacity=("value", RATIO), color=("value", COLOR))
TWEENS = {f"Tween_{name}": obj(head(name, "property") | {field: value} | TIMES)
          for name, (field, value) in TWEEN_VALUES.items()}
TWEENS["Tweens"] = obj(dict.fromkeys(("enter", "exit"), default(array(union("property", list(TWEENS))), [])))
RECT = obj(dict(anchorMin=default(vector(RATIO), [0.5, 0.5]), anchorMax=default(vector(RATIO), [0.5, 0.5]),
                pivot=default(vector(), [0.5, 0.5]), position=default(vector(), [0, 0]), sizeDelta=vector(),
                rotation=default(number(), 0), scale=default(vector(number(0)), [1, 1])))
IMAGE = nullable(target("asset:Image"))
STATE = obj({key: optional(part) for key, part in dict(
    background=COLOR, image=IMAGE, tint=COLOR, textColor=COLOR, fillColor=COLOR, fillImage=IMAGE, markImage=IMAGE,
    borderColor=COLOR, borderWidth=number(0), cornerRadius=number(0), scale=number(0), opacity=RATIO).items()})
STATES = obj({key: optional(ref("State")) for key in ("Normal", "Selected", "Focused", "Hover", "Pressed", "Disabled")})
VALUE_TYPES = ("Text", "Integer", "Number", "Boolean", "Image")
# 出現と消失に、薄れる動きを最初から付けたもの
FADING = [dict(property="opacity", value=0, delay=0, duration=0.15, ease="Linear")]
SOFT = default(obj(dict.fromkeys(("enter", "exit"), default(array(union("property", [name for name in TWEENS if name != "Tweens"])), FADING))), {})
DATA = obj(dict(key=KEY, valueType=enum(*VALUE_TYPES, "List"),
                sample=default(dict(type=["string", "number", "boolean", "null"]), None),
                format=default(text(200), "{value}"), indexKeys=default(array(KEY), []), memo=MEMO))
# --- 実データの表示 ---

SELECTION = dict(KEY, **{"x-ref": "selection"})
# 列の名前。. で参照先の列をたどれる
COLUMN, TABLE_NAME = text(400, 1), text(200, 1)
# 値の指定。使える組み合わせは、core/structure.py で調べる
VALUE = obj(dict(const=optional(dict(type=["string", "number", "boolean"])), selection=optional(SELECTION), table=optional(TABLE_NAME),
                 column=optional(COLUMN), state=optional(target("scene"))))
COMPARISON = enum("Equal", "NotEqual", "Less", "LessOrEqual", "Greater", "GreaterOrEqual")
CONDITIONS = array(obj({"left": VALUE, "is": COMPARISON, "right": VALUE}), minItems=1)


def data(table, *more):
    """テーブルから読むか、ランタイムが渡すかを、from の有無で分ける。"""
    return default({"type": ["object", "null"], "oneOf": [obj(table), DATA, {"type": "null"}], "x-present": "from"}, None)


LIST_DATA = data({"from": obj(dict(
    table=TABLE_NAME, where=default(array(obj({"column": COLUMN, "is": COMPARISON, "value": VALUE, "whenNone": default(enum("Empty", "All"), "Empty")})), []),
    orderBy=default(array(obj(dict(column=COLUMN, descending=OFF))), [])))})
ROW_DATA = data({"from": obj(dict(table=TABLE_NAME, key=optional(VALUE))), "value": optional(COLUMN), "format": optional(text(1000))})
# 確認用データに書く値と、テーブルごとの行
SCALAR = dict(type=["string", "number", "boolean"])
CELL = dict(type=["string", "number", "boolean", "null", "array"], items=dict(type=["string", "number", "boolean", "null"]))
ROWS = default(table(array(table(CELL, COLUMN)), TABLE_NAME), {})
LISTED = dict(bind=default(table(COLUMN), {}), selection=default(nullable(SELECTION), None),
              itemEnabledWhen=default(nullable(obj({key: optional(CONDITIONS) for key in ("all", "any")})), None))
PIVOT_NAMES = [v + h for v in ("Top", "Middle", "Bottom") for h in ("Left", "Center", "Right")]


def words(align="Center"):
    return default(obj(dict(
        value=default(text(), ""), font=default(nullable(target("asset:Font")), None),
        size=default(nullable(number(1)), None), align=default(enum("Left", "Center", "Right"), align),
        verticalAlign=default(enum("Top", "Middle", "Bottom"), "Middle"), wrap=OFF,
        overflow=default(enum("Visible", "Clip", "Ellipsis"), "Visible"), lineSpacing=default(number(), 0),
        letterSpacing=default(number(), 0), padding=default(EDGES, [0, 0, 0, 0]))), {})


# --- UI 部品 ---

ALIGN = default(enum("Left", "Center", "Right"), "Center")
FONT = dict(font=default(nullable(target("asset:Font")), None), size=default(nullable(number(1)), None))
GUIDE_SOURCE = default(enum("Input", "Directions", "Pointer", "Scroll"), "Input")
DIRECTION = default(enum("Horizontal", "Vertical"), "Horizontal")
VALUE_CHANGED = ("ValueChanged",)
# 種類ごとの (固有の項目, 発生する操作)。操作が None の種類は、操作とカーソルの項目を持たない
ELEMENTS = dict(
    Panel=(dict(arrange=default(enum("None", "Horizontal", "Vertical", "Grid"), "None"),
                padding=default(EDGES, [0, 0, 0, 0]), spacing=default(vector(), [0, 0]),
                columns=default(number(1, kind="integer"), 1), childAlign=default(enum(*PIVOT_NAMES), "TopLeft")), None),
    Label=(dict(text=words("Left")), None),
    Image=(dict(image=target("asset:Image"), fit=default(enum("Stretch", "Contain", "Cover", "Slice", "Tile"), "Stretch"),
                tint=default(COLOR, WHITE)), None),
    InputGuide=(dict(source=GUIDE_SOURCE, input=default(target("input"), "Submit"), button=default(nullable(target("element")), None)), None),
    Placeholder=(dict(content=default(enum("Sprite", "Video", "Model3D", "Other"), "Sprite"), text=words()), None),
    Button=(dict(text=words(), longPress=default(SECONDS, 0.5), input=default(nullable(target("input")), None), scaleFromCenter=ON), ("Click", "LongPress")),
    TabButton=(dict(text=words(), group=default(nullable(KEY), None), selected=OFF, layout=default(nullable(target("layout")), None), scaleFromCenter=ON), ("Selected",)),
    TabView=(dict(arrange=default(enum("Horizontal", "Vertical"), "Horizontal"), padding=default(EDGES, [0, 0, 0, 0]),
                  spacing=default(vector(), [0, 0]), childAlign=default(enum(*PIVOT_NAMES), "TopLeft"), indexKey=default(nullable(KEY), None),
                  sampleItems=default(array(obj(dict(text=default(text(), ""), state=default(enum("Normal", "Disabled"), "Normal")))), []), **LISTED), None),
    CheckBox=(dict(text=words(), checked=OFF), VALUE_CHANGED),
    RadioButton=(dict(text=words(), group=KEY, value=KEY, selected=OFF), VALUE_CHANGED),
    Slider=(dict(min=default(number(), 0), max=default(number(), 1), step=default(number(0), 0.1), value=default(number(), 0),
                 direction=DIRECTION, handleSize=default(nullable(vector(number(0))), None)), VALUE_CHANGED),
    ProgressBar=(dict(min=default(number(), 0), max=default(number(), 1), value=default(number(), 0.5), direction=DIRECTION), None),
    TextInput=(dict(inputType=default(enum("Text", "Integer", "Number", "Password"), "Text"),
                    maxLength=default(number(0, kind="integer"), 0), multiline=OFF, hint=default(text(), ""),
                    value=default(text(), "")), ("ValueChanged", "Submit")),
    DropDown=(dict(options=default(array(obj(dict(id=ID, text=text()))), []), selected=default(nullable(ID), None),
                   visibleRows=default(number(1, kind="integer"), 5)), VALUE_CHANGED),
    ScrollArea=(dict(horizontal=OFF, vertical=ON, contentSize=vector(number(0)), showScrollBar=ON), None),
    ListView=(dict(itemPrefab=target("prefab"), direction=default(enum("Vertical", "Horizontal"), "Vertical"),
                   columns=default(number(1, kind="integer"), 1), spacing=default(vector(), [0, 0]),
                   padding=default(EDGES, [0, 0, 0, 0]), showScrollBar=ON,
                   sizeMode=default(enum("Fixed", "Grow", "Shrink"), "Fixed"), fitItems=OFF,
                   edge=default(enum("Exit", "Stop", "Loop"), "Exit"), indexKey=default(nullable(KEY), None),
                   sampleItems=default(array(obj(dict(
                       values=default(table(dict(type=["string", "number", "boolean", "null"])), {}),
                       state=default(enum("Normal", "Selected", "Disabled"), "Normal")))), []), **LISTED),
              ("ItemFocused", "ItemSubmit")),
    Prefab=(dict(prefab=target("prefab"), overrides=default(table(
        dict(type=["string", "number", "boolean", "null"])), {})), ()),
)
CONTAINERS = ("Panel", "ScrollArea", "TabView")
MOVE = {"oneOf": [dict(type="string", pattern=f"^(Auto|None|[A-Za-z0-9_-]{{1,64}}){END}", **{"x-ref": "move"}),
                  obj(dict(scene=target("scene"), element=ID))]}


def elements(names, interactive):
    """使える種類を限った、UI 部品の定義。"""
    found = {}
    for name in names:
        own, events = ELEMENTS[name]
        parts = dict(id=ID) | head(name) | dict(
            name=NAME, memo=MEMO, locked=OFF, visible=ON, enabled=ON, opacity=default(RATIO, 1), rect=RECT,
            style=default(nullable(target("style")), None), styleOverrides=default(STATES, {})) | own | dict(
            data=LIST_DATA if name in ("ListView", "TabView") else ROW_DATA, tweens=default(ref("Tweens"), {}))
        if events is not None:
            if interactive:
                event = ID if name == "Prefab" else enum(*events, "Focused")
                parts["interactions"] = default(array(obj(dict(id=ID, event=event, memo=MEMO, actions=default(ref("Actions"), [])))), [])
            parts["navigation"] = default(obj({key: default(MOVE, "Auto") for key in ("up", "down", "left", "right")}), {})
            parts["focusable"] = ON
        if name in CONTAINERS:
            parts["children"] = default(array(ref("Element")), [])
        found[name] = obj(parts) | {"x-element": True}
    return found | dict(Element=union("type", names), State=STATE) | TWEENS


# --- 動作 ---

FADE = dict(enabled=BOOL, color=COLOR, out=SECONDS, hold=SECONDS, overlapTween=BOOL) | {"in": SECONDS}
FADE = {key: FADE[key] for key in ("enabled", "color", "out", "hold", "in", "overlapTween")}
ACTION_FADE = optional(obj({key: optional(part) for key, part in FADE.items()}))


SLOTS = 4
# 実行時に文を決めるときの、ランタイムの情報の名前
REPLACED = default(nullable(KEY), None)
SPOKEN = obj(dict(text=text(), key=REPLACED, align=ALIGN))


def actions(kind):
    items = dict(
        GoToScreen=dict(screen=target("screen"), history=default(enum("Push", "Replace", "Clear"), "Push"), fade=ACTION_FADE),
        GoBack=dict(fade=ACTION_FADE),
        OpenLayout=dict(layout=target("layout")),
        CloseLayout=dict(layout=default(nullable(target("layout")), None) if kind == "Layout" else target("layout")),
        OpenDialog=dict(dialog=target("dialog"), results=default(table(ref("Actions")), {})),
        CloseDialog=dict(result=default(nullable(ID), None)),
        CloseAllDialogs={},
        OpenCommonDialog=dict(
            title=default(dict(SPOKEN, type=["object", "null"]), None), message=SPOKEN,
            buttons=array(obj(dict(text=text(), key=REPLACED)), minItems=1), buttonAlign=ALIGN,
            initialButton=default(number(0, kind="integer"), 0), cancelButton=default(nullable(number(0, kind="integer")), None),
            closeOnBackdrop=OFF, backdrop=default(COLOR, "#80000000"),
            results=default(table(ref("Actions"), dict(type="string", pattern=f"^(-1|0|[1-9][0-9]*){END}")), {})),
        ShowToast=dict(text=text(), key=REPLACED, slot=default(number(0, SLOTS - 1, "integer"), 0), duration=default(nullable(SECONDS), None)),
        PlaySe=dict(asset=target("asset:Se"), volume=default(RATIO, 1)),
        Branch=dict(cases=array(obj(dict(name=KEY, memo=MEMO, actions=default(ref("Actions"), []))))),
        RuntimeCall=dict(name=KEY, arguments=default(table(VALUE), {}), memo=MEMO, wait=ON, results=default(nullable(table(ref("Actions"))), None)),
        MoveSelection=dict(selection=SELECTION, by=default(number(kind="integer"), 1), loop=ON),
        GoToState=dict(state=target("state"), overlap=OFF, clearCalls=OFF), CallState=dict(state=target("state"), overlap=OFF), ReturnState=dict(overlap=OFF),
        Quit={})
    if kind != "Dialog":
        del items["CloseDialog"]
    found = {f"Action_{name}": obj(head(name, "action") | parts) for name, parts in items.items()}
    return found | dict(Actions=array(union("action", list(found))))


TRIGGERS = {f"Trigger_{name}": obj(dict(id=ID) | head(name, "event") | parts | dict(memo=MEMO, actions=default(ref("Actions"), [])))
            for name, parts in dict(Shown={}, Timer=dict(seconds=SECONDS, repeat=OFF), Input=dict(input=target("input")),
                                    RuntimeEvent=dict(name=KEY)).items()}


# --- 文書 ---

def document(kind, parts, defs=None):
    result = {"$schema": "https://json-schema.org/draft/2020-12/schema", "title": f"SceneFlowMaster {kind} v1"}
    result |= obj(head(kind) | HEAD | parts)
    if defs:
        # 使っている定義だけを入れる
        used, waiting = {}, [json.dumps(parts)]
        while waiting:
            now = waiting.pop()
            for name, part in defs.items():
                if name not in used and f'"#/$defs/{name}"' in now:
                    used[name] = part
                    waiting.append(json.dumps(part))
        result["$defs"] = {name: part for name, part in defs.items() if name in used}
    return result


SUPPRESSED = default(array(obj(dict(code=KEY, element=default(nullable(target("element")), None), reason=text(1000, 1)))), [])
COMMON = dict(name=NAME, memo=MEMO, locked=OFF)
ALL = list(ELEMENTS)


GUIDES = default(nullable(array(obj(dict(source=GUIDE_SOURCE, input=default(target("input"), "Submit"), text=default(nullable(text(100)), None))))), None)
# ステートごとの部品の指定。書かなかった項目は、共通の指定か、部品の値に従う
SHOW = ("Shown", "Frozen", "Hidden")
PLACE = obj({key: optional(part) for key, part in dict(anchorMin=vector(RATIO), anchorMax=vector(RATIO), pivot=vector(), position=vector()).items()})
STATE_TWEENS = obj({key: optional(array(union("property", [name for name in TWEENS if name != "Tweens"]))) for key in ("enter", "exit")})
STATE_PART = obj(dict(show=default(dict(type=["string", "null"], enum=[*SHOW, None]), None), place=default(nullable(PLACE), None),
                      tweens=default(nullable(STATE_TWEENS), None)))
MACHINE = obj(dict(
    initial=target("state"), onReturn=default(enum("Initial", "Last"), "Initial"), common=default(table(enum(*SHOW)), {}),
    states=array(obj(dict(
        id=ID, name=NAME, memo=MEMO, keepCaller=OFF, elements=default(table(STATE_PART), {}),
        focus=default(obj(dict(initial=default(nullable(target("element")), None), remember=ON)), {}),
        cancelElement=default(nullable(target("element")), None), guides=GUIDES,
        triggers=default(array(union("event", list(TRIGGERS))), []))), minItems=1)))


def scene(kind, own):
    parts = COMMON | own | dict(tweens=default(ref("Tweens"), {}))
    parts |= dict(
        focus=default(obj(dict(initial=default(nullable(target("element")), None), wrap=ON, remember=OFF if kind == "Dialog" else ON)), {}),
        cancelElement=default(nullable(target("element")), None),
        guides=GUIDES,
        triggers=default(array(union("event", list(TRIGGERS))), []),
        elements=default(array(ref("Element")), []), stateMachine=default(nullable(MACHINE), None), suppressedWarnings=SUPPRESSED)
    return document(kind, parts, elements(ALL, True) | actions(kind) | TRIGGERS)


BUTTONS = ["South", "East", "West", "North", "LeftShoulder", "RightShoulder", "LeftTrigger", "RightTrigger", "Start", "Select",
           *(part + side for part in ("DPad",) for side in ("Up", "Down", "Left", "Right"))]
KEYS = [*(chr(c) for c in range(65, 91)), *map(str, range(10)), *(f"F{n}" for n in range(1, 13)), "Up", "Down", "Left", "Right",
        "Enter", "Space", "Escape", "Tab", "Backspace", "Delete", "Insert", "Home", "End", "PageUp", "PageDown", "Shift",
        "Control", "Alt"]
INPUT = obj(dict(name=NAME, keys=default(array(enum(*KEYS), uniqueItems=True), []),
                 buttons=default(array(enum(*BUTTONS), uniqueItems=True), [])))


def assigned(name, keys, buttons, mouse=None):
    """mouse は、役割の決まった、変えられないマウスのボタン。"""
    if mouse is None:
        return default(INPUT, dict(name=name, keys=keys, buttons=buttons))
    fixed = default(array(enum(mouse), minItems=1, maxItems=1), [mouse])
    whole = dict(INPUT, properties=INPUT["properties"] | dict(mouse=fixed))
    return default(whole, dict(name=name, keys=keys, buttons=buttons, mouse=[mouse]))


INPUTS = dict(
    Submit=assigned("決定", ["Enter", "Space"], ["South"], "Left"), Cancel=assigned("キャンセル", ["Escape"], ["East"], "Right"),
    Up=assigned("上", ["Up", "W"], ["DPadUp"]), Down=assigned("下", ["Down", "S"], ["DPadDown"]),
    Left=assigned("左", ["Left", "A"], ["DPadLeft"]),
    Right=assigned("右", ["Right", "D"], ["DPadRight"]),
    TabPrevious=assigned("前のタブ", ["Q"], ["LeftShoulder"]), TabNext=assigned("次のタブ", ["E"], ["RightShoulder"]),
    ScrollUp=assigned("文を上へ送る", ["PageUp"], ["LeftShoulder"]), ScrollDown=assigned("文を下へ送る", ["PageDown"], ["RightShoulder"]),
    Menu=assigned("メニュー", ["Tab"], ["Start"]))
SIZE = vector(number(1, 8192, "integer"))
SE = default(nullable(target("asset:Se")), None)
WIDEST = default(nullable(number(1)), None)
LEAST = default(number(0), 0)


def slot(on, anchor, position):
    """トーストの 1 つのスロット。"""
    return default(obj(dict(
        enabled=default(BOOL, on), name=NAME, anchor=default(vector(RATIO), anchor), pivot=default(vector(), anchor),
        position=default(vector(), position), minWidth=LEAST, maxWidth=WIDEST, padding=default(EDGES, [8, 4, 8, 4]), **FONT, align=ALIGN,
        lineSpacing=default(number(), 0), style=default(nullable(target("style")), None), tweens=SOFT, duration=default(SECONDS, 2),
        overlap=default(enum("Queue", "Replace", "Stack"), "Queue"), direction=default(enum("Up", "Down", "Left", "Right"), "Down"),
        spacing=default(number(), 4))), {})


TOAST = default(obj(dict(slots=default(obj({
    "0": slot(True, [0.5, 1], [0, -8]), "1": slot(False, [0.5, 0], [0, 8]),
    "2": slot(False, [1, 1], [-8, -8]), "3": slot(False, [1, 0], [-8, 8])}), {}))), {})
LINES = default(obj(dict(**FONT, color=default(COLOR, WHITE), lineSpacing=default(number(), 0))), {})
COMMON_DIALOG = default(obj(dict(
    minWidth=LEAST, maxWidth=WIDEST, maxHeight=WIDEST, padding=default(EDGES, [16, 16, 16, 16]), titleSpacing=default(number(0), 8),
    buttonsSpacing=default(number(0), 16), style=default(nullable(target("style")), None), tweens=SOFT, title=LINES, message=LINES,
    button=default(obj(dict(
        style=default(nullable(target("style")), None), height=default(number(1), 24), minWidth=default(number(0), 64),
        maxWidth=default(number(1), 160), padding=default(EDGES, [8, 4, 8, 4]), spacing=default(number(0), 8), **FONT)), {}))), {})
ALIGNED = dict(name=NAME, memo=MEMO)


def assets():
    path = dict(type="string", pattern=f"^Assets/[^\\\\:]+{END}")
    found = dict(
        Image=dict(border=default(nullable(EDGES), None), filter=default(enum("Nearest", "Linear"), "Nearest")), Bgm={}, Se={},
        Font=dict(render=default(enum("Smooth", "Bitmap"), "Smooth"), baseSize=default(nullable(number(1, kind="integer")), None),
                  license=default(nullable(path), None)))
    return {f"Asset_{name}": obj(ALIGNED | head(name, "kind") | dict(path=path, provisional=OFF) | parts)
            for name, parts in found.items()}


ELEMENT_FIELD = dict(scene=optional(ID), prefab=optional(ID))
ANY = dict(type="object")
POSITION = dict(parent=optional(nullable(ID)), index=optional(number(0, kind="integer")))
TO = dict(id=ID, to=ID)
VALUES = dict(id=ID, values=ANY)
ONE = dict(id=ID)
# 一括操作の項目。values などの中身は、適用した後に、対象の形式で調べる
OPERATIONS = dict(
    SetProject=dict(values=ANY),
    RenameSelection=dict(id=KEY, to=KEY),
    SetTestData=VALUES, RenameTestData=TO, DeleteTestData=ONE,
    SetInput=VALUES, RenameInput=TO, DeleteInput=ONE,
    CreateScene=dict(kind=enum("Screen", "Layout", "Dialog"), id=ID, values=optional(ANY)),
    SetScene=VALUES, DuplicateScene=TO, RenameScene=TO, DeleteScene=ONE,
    SetScreenLayout=dict(screen=ID, layout=ID, initial=optional(BOOL), overrides=optional(ANY), index=POSITION["index"]),
    RemoveScreenLayout=dict(screen=ID, layout=ID),
    MoveScreenLayout=dict(screen=ID, layout=ID, index=number(0, kind="integer")),
    AddElement=ELEMENT_FIELD | POSITION | dict(element=ANY),
    SetElement=ELEMENT_FIELD | VALUES,
    DuplicateElement=ELEMENT_FIELD | TO | POSITION,
    RenameElement=ELEMENT_FIELD | TO,
    DeleteElement=ELEMENT_FIELD | ONE,
    MoveElement=ELEMENT_FIELD | ONE | POSITION | dict(toScene=optional(ID), keepPosition=optional(BOOL)),
    AlignElements=ELEMENT_FIELD | dict(ids=array(ID, minItems=1, uniqueItems=True), mode=enum(
        "Left", "Center", "Right", "Top", "Middle", "Bottom", "SameWidth", "SameHeight")),
    DistributeElements=ELEMENT_FIELD | dict(ids=array(ID, minItems=2, uniqueItems=True), mode=enum("Horizontal", "Vertical"),
                                            spacing=optional(number())),
    SetAnchor=ELEMENT_FIELD | ONE | dict(anchorMin=optional(vector(RATIO)), anchorMax=optional(vector(RATIO)),
                                         pivot=optional(vector()), keepPosition=optional(BOOL)),
    SetInteraction=dict(scene=ID, element=ID, interaction=ANY),
    DeleteInteraction=dict(scene=ID, element=ID, interaction=ID),
    SetTrigger=dict(scene=ID, trigger=ANY, state=optional(ID)),
    DeleteTrigger=dict(scene=ID, trigger=ID),
    SetStateMachine=dict(scene=ID, values=nullable(ANY)),
    CreateState=dict(scene=ID, id=ID, values=optional(ANY), index=POSITION["index"], keepShown=optional(BOOL)),
    SetState=dict(scene=ID) | VALUES, SetStateElements=dict(scene=ID, state=optional(nullable(ID)), elements=ANY),
    DuplicateState=dict(scene=ID) | TO, RenameState=dict(scene=ID) | TO, DeleteState=dict(scene=ID) | ONE,
    MoveState=dict(scene=ID, id=ID, index=number(0, kind="integer")),
    SetStatePosition=dict(scene=ID, id=ID, position=nullable(vector())), ArrangeStates=dict(scene=ID),
    SetStateContainers=dict(scene=ID, containers=array(ANY)),
    ApplyTweenPreset=ELEMENT_FIELD | dict(id=ID, preset=ID),
    CreatePrefab=dict(id=ID, values=optional(ANY), fromElement=optional(obj(dict(scene=ID, element=ID)))),
    SetPrefab=VALUES, DuplicatePrefab=TO, RenamePrefab=TO, DeletePrefab=ONE,
    SetStyle=VALUES, DuplicateStyle=TO, RenameStyle=TO, DeleteStyle=ONE,
    SetTweenPreset=VALUES, RenameTweenPreset=TO, DeleteTweenPreset=ONE,
    SetAsset=VALUES, RenameAsset=TO, DeleteAsset=ONE,
    Lock=ELEMENT_FIELD | dict(element=optional(ID)),
    Unlock=ELEMENT_FIELD | dict(element=optional(ID)),
    SetNodePosition=dict(id=ID, position=nullable(vector())),
    MoveScene=dict(id=ID, index=optional(number(0, kind="integer")), group=optional(nullable(ID))),
    CreateSceneGroup=dict(id=ID, kind=enum("Screen", "Layout", "Dialog"), name=optional(text(100)), memo=optional(text(4000))) | POSITION,
    SetSceneGroup=VALUES, MoveSceneGroup=dict(id=ID) | POSITION, DeleteSceneGroup=ONE,
    ArrangeNodes={},
    SetNotes=dict(notes=array(ANY)),
    SetContainers=dict(containers=array(ANY)))


def operations():
    defs = {f"Op_{name}": obj(head(name, "op") | parts) for name, parts in OPERATIONS.items()}
    return document("Operations", dict(operations=array(union("op", list(defs)))), defs)


STEP = dict(choose=optional(array(KEY)))
AIM = dict(element=optional(text(200, 1)), item=optional(number(0, kind="integer")), position=optional(vector()), touch=optional(BOOL))
STEPS = dict(
    Wait=dict(seconds=optional(SECONDS), until=optional(enum("Idle"))), Click=AIM | dict(button=optional(number(0, kind="integer"))), LongPress=AIM, Hover=AIM,
    Drag=AIM | dict(by=vector()), Input=dict(input=target("input"), seconds=optional(SECONDS), device=optional(enum("Keyboard", "Gamepad", "Mouse"))),
    Stick=dict(left=optional(vector(number(-1, 1))), right=optional(vector(number(-1, 1))), seconds=SECONDS),
    SetValue=dict(element=text(200, 1), value=dict(type=["string", "number", "boolean"])),
    RuntimeEvent=dict(name=KEY), Resize=dict(size=vector(number(1, 8192, "integer"))), Capture=dict(file=text(200, 1)),
    Expect=dict(screen=optional(nullable(ID)), layouts=optional(array(ID)), dialogs=optional(array(ID)), commonDialog=optional(BOOL),
                toasts=optional(array(obj(dict(slot=number(0, SLOTS - 1, "integer"), text=text())))),
                selections=optional(array(obj(dict(key=KEY, value=dict(type=["string", "number", "boolean", "null"]))))), texts=optional(array(obj(dict(key=text(200, 1), value=text())))),
                state=optional(nullable(ID)), calls=optional(array(ID)), states=optional(table(ID)), indices=optional(array(obj(dict(key=KEY, value=nullable(number(0, kind="integer")))))),
                focus=optional(nullable(text(200, 1))), bgm=optional(nullable(ID)), ended=optional(BOOL),
                mode=optional(enum("MousePointer", "KeyboardConsole", "GamepadConsole", "GamepadPointer", "Touch"))))


def script():
    defs = {f"Step_{name}": obj(head(name, "do") | parts | STEP) for name, parts in STEPS.items()}
    return document("SimulationScript", dict(start=optional(ID), state=optional(ID), caller=optional(ID), screen=optional(ID), gamepad=optional(enum("Xbox", "DualShock4", "DualSense", "Switch")), size=optional(vector(number(1, 8192, "integer"))),
                                             steps=array(union("do", list(defs)))), defs)


def build():
    yield operations()
    yield document("SceneFlowProject", dict(
        name=NAME, memo=MEMO,
        resolution=obj(dict(mode=enum("Fixed", "Variable"), size=SIZE, minSize=optional(SIZE))),
        startScreen=default(nullable(target("screen")), None),
        font=obj(dict(asset=target("asset:Font"), size=number(1))),
        fade=default(obj({key: default(FADE[key], value) for key, value in zip(
            FADE, (True, "#FF000000", 0.15, 0, 0.15, False))}), {}),
        se=default(obj(dict(focus=SE, submit=SE, cancel=SE, disabled=SE)), {}),
        toast=TOAST, commonDialog=COMMON_DIALOG,
        cursor=default(obj(dict(
            hover=default(enum("Pointer", "Focus"), "Pointer"),
            pointer=default(obj(dict(image=default(IMAGE, None), hotspot=default(vector(RATIO), [0, 1]))), {}),
            stick=default(obj(dict(image=default(IMAGE, None), speed=default(number(0.1, 10), 1), slow=default(number(0.1, 1), 0.6),
                                   scroll=default(number(0.1, 10), 1))), {}),
            focus=default(obj(dict(image=default(IMAGE, None), fit=default(enum("Point", "Frame"), "Point"),
                                   anchor=default(vector(), [0, 0.5]), pivot=default(vector(), [1, 0.5]),
                                   offset=default(vector(), [-2, 0]), padding=default(EDGES, [0, 0, 0, 0]))), {}))), {}),
        guideBar=default(obj(dict(
            enabled=OFF, anchor=default(vector(RATIO), [0, 0]), pivot=default(vector(), [0, 0]), position=default(vector(), [8, 8]),
            iconSize=default(nullable(vector(number(1))), None), gap=default(number(0), 4), spacing=default(number(0), 12),
            padding=default(EDGES, [0, 0, 0, 0]), **FONT, style=default(nullable(target("style")), None))), {}),
        gamepad=default(obj(dict(swapOnSwitch=ON)), {}),
        tables=default(nullable(obj(dict(path=FOLDER_PATH))), None),
        selections=default(table(obj(dict(table=TABLE_NAME, initial=default(enum("None", "First"), "None"), memo=MEMO)), KEY), {}),
        testData=default(nullable(target("test-data")), None), callFailed=default(text(1000, 1), "処理に失敗しました"),
        inputs=default(obj(INPUTS, INPUT) | dict(propertyNames=ID), {})), TWEENS)
    layout = obj(dict(layout=target("layout"), initial=OFF, overrides=default(table(ref("Actions")), {})))
    bgm = obj(dict(mode=default(enum("Keep", "Play", "Stop"), "Keep"), asset=default(nullable(target("asset:Bgm")), None),
                   restart=OFF, fade=default(SECONDS, 0), volume=default(RATIO, 1)))
    yield scene("Screen", dict(background=default(COLOR, "#FF000000"), bgm=default(bgm, {}), layouts=default(array(layout), [])))
    yield scene("Layout", dict(order=default(number(kind="integer"), 0), group=default(nullable(KEY), None), focusable=ON, blocksInput=OFF))
    yield scene("Dialog", dict(
        backdrop=default(COLOR, "#80000000"), results=default(array(obj(dict(id=ID, name=NAME))), []),
        cancelResult=default(nullable(ID), None), closeOnBackdrop=OFF))
    yield document("Prefab", COMMON | dict(
        root=ref("Element"),
        properties=default(table(obj(dict(element=target("element"), path=dict(
            type="string", pattern=f"^[A-Za-z]+(\\.[A-Za-z]+)*{END}"), valueType=enum(*VALUE_TYPES),
            format=default(text(200), "{value}")))), {}),
        events=default(table(obj(dict(element=target("element"), event=KEY))), {})),
        elements([name for name in ALL if name != "Prefab"], False))
    style = obj(ALIGNED | dict(states=default(STATES, {}), stateDuration=default(SECONDS, 0)))
    yield document("StyleList", dict(
        styles=default(table(style), {}), tweenPresets=default(table(obj(ALIGNED | dict(tweens=ref("Tweens")))), {})),
        TWEENS | dict(State=STATE))
    yield document("AssetList", dict(assets=default(table(union("kind", list(assets()))), {})), assets())
    def containers(members):
        return array(obj(dict(name=default(text(100), ""), memo=default(text(4000), ""), closed=default(BOOL, False),
                              position=default(vector(), [0, 0]), size=default(nullable(vector(number(1))), None)) | {members: array(ID)}))
    yield document("FlowView", dict(nodes=default(table(obj(dict(position=vector()))), {}),
                                    stateNodes=default(table(table(obj(dict(position=vector())))), {}),
                                    notes=default(array(obj(dict(text=text(4000), position=vector(), size=vector(number(1))))), []),
                                    containers=default(containers("scenes"), []),
                                    stateContainers=default(table(containers("states")), {}),
                                    sceneGroups=default(array(obj(dict(id=ID, kind=enum("Screen", "Layout", "Dialog"), name=default(text(100), ""),
                                                                       memo=default(text(4000), ""), parent=default(nullable(ID), None),
                                                                       scenes=default(array(ID), [])))), []),
                                    order=default(array(ID), [])))
    yield document("TestData", dict(
        name=NAME, memo=MEMO, tables=ROWS, values=default(table(SCALAR, KEY), {}), selections=default(table(SCALAR, KEY), {}),
        calls=default(table(obj(dict(result=default(nullable(ID), None), seconds=default(SECONDS, 0), tables=ROWS)), KEY), {})))
    blank = nullable(ID)
    yield script()
    yield document("RuntimeSceneFlow", dict(startScreen=nullable(ID), transitions=array(obj(dict(
        screen=ID, scene=ID, element=blank, trigger=blank, event=KEY,
        conditions=array(obj(dict(kind=enum("Branch", "DialogResult", "CommonDialogResult", "CallResult"), name=KEY))),
        action=enum("GoToScreen", "GoBack", "OpenLayout", "CloseLayout", "OpenDialog", "CloseDialog", "CloseAllDialogs", "OpenCommonDialog", "Quit"),
        target=blank, overridden=BOOL))), stateTransitions=array(obj(dict(
        scene=ID, state=ID, source=ID, element=blank, trigger=ID, event=KEY,
        conditions=array(obj(dict(kind=enum("Branch", "DialogResult", "CommonDialogResult", "CallResult"), name=KEY))),
        action=enum("GoToState", "CallState", "ReturnState"), targets=array(ID))))))


# --- 指示書 ---

# 指示書の文書と、元になる制作データの文書
RUNTIME = dict(RuntimeProject="SceneFlowProject", RuntimeScreen="Screen", RuntimeLayout="Layout", RuntimeDialog="Dialog",
               RuntimePrefab="Prefab", RuntimeStyleList="StyleList", RuntimeAssetList="AssetList")
# 指示書に含めない、制作用の項目
LEFT_OUT = {"locked", "suppressedWarnings", "tweenPresets", "tables", "testData"}


def runtime(kind, source):
    """制作用の項目を除き、既定値のある項目を必須にした定義。"""
    def changed(part):
        if isinstance(part, list):
            return [changed(item) for item in part]
        if not isinstance(part, dict):
            return part
        found = {}
        for key, item in part.items():
            if key == "properties":
                found[key] = {name: changed(inner) for name, inner in item.items() if name not in LEFT_OUT}
            elif key not in ("default", "required"):
                found[key] = changed(item) if key in ("items", "additionalProperties", "oneOf") else item
        if "properties" in part:
            found["required"] = [name for name, inner in part["properties"].items()
                                 if name not in LEFT_OUT and (name in part["required"] or "default" in inner)]
        return found
    result = changed({key: item for key, item in source.items() if key != "$defs"})
    result["title"] = f"SceneFlowMaster {kind} v1"
    result["properties"]["type"] = dict(type="string", const=kind)
    if "$defs" in source:
        result["$defs"] = {name: changed(part) for name, part in source["$defs"].items()
                           if kind != "RuntimeStyleList" or not name.startswith("Tween")}
    return result


def all_schemas():
    made = {schema["properties"]["type"]["const"]: schema for schema in build()}
    yield from made.values()
    for kind, source in RUNTIME.items():
        yield runtime(kind, made[source])


def files():
    """ファイル名と内容の組。"""
    for schema in all_schemas():
        kind = schema["properties"]["type"]["const"]
        yield f"{kind}.schema.json", (json.dumps(schema, ensure_ascii=False, indent="\t") + "\n").encode()


if __name__ == "__main__":
    for name, data in files():
        (FOLDER / name).write_bytes(data)
        print(name, len(data))
