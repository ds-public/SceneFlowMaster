"""トーストと汎用ダイアログの組み立て。共通設定と文から、シーンと同じ形の文書を作る。documents/02-Specification.md 第 3.4、3.5 節。

大きさは文に合わせて決まる。描画と進行は、ほかのシーンと同じ処理で行う。
"""

from dataclasses import dataclass, field
import math

from . import focusing, forms, guiding, icons, showing
from .model import Document
from .stage import BAR, Stage
from .text import shorten, wrap

# シーンの ID には使えない文字を付け、重ならないようにする
COMMON = "@CommonDialog"
TOAST = "@Toast"
GUIDES = "@GuideBar"
SLOTS = ("0", "1", "2", "3")
WHITE = "#FFFFFFFF"
# スタイルを決めていないときの見た目
TOAST_LOOK = dict(Normal=dict(background="#E0202020"))
DIALOG_LOOK = dict(Normal=dict(background="#F0202020"))
BUTTON_LOOK = dict(Normal=dict(borderColor="#80FFFFFF", borderWidth=1), Hover=dict(background="#30FFFFFF"),
                   Focused=dict(background="#40FFFFFF", borderColor=WHITE), Pressed=dict(background="#70FFFFFF"))
SAMPLE_TOAST = "トーストの見本です"
SAMPLE_DIALOG = dict(action="OpenCommonDialog", title=dict(text="タイトル"), message=dict(text="メッセージの見本です。"),
                     buttons=[dict(text="決定"), dict(text="キャンセル")], cancelButton=1)


@dataclass
class Composed:
    """組み立てた結果。lines は、上下に送る部品の、1 行の量。over は、収まらなかった理由。"""

    document: Document
    size: tuple
    lines: dict = field(default_factory=dict)
    over: list = field(default_factory=list)


def filled_action(model, action):
    """省いた項目に、既定値を補った動作。"""
    schema = model.schemas["Screen"]
    return forms.filled_part(schema, schema["$defs"][f"Action_{action['action']}"], action)


def failure(model):
    """処理の失敗を扱う動作がないときに開く、汎用ダイアログの動作。"""
    return filled_action(model, dict(action="OpenCommonDialog", message=dict(text=model.project.data["callFailed"]), buttons=[dict(text="閉じる")], cancelButton=0))


def _rect(x, y, width, height):
    return dict(anchorMin=[0, 0], anchorMax=[0, 0], pivot=[0, 0], position=[x, y], sizeDelta=[width, height])


def _document(model, kind, id, elements, **data):
    """既定値を補った文書。elements には、動きを持たない部品だけを使う。"""
    schema = model.schemas["Dialog"]
    whole = forms.filled(schema, dict(type="Dialog", formatVersion=1, elements=elements))
    return Document(kind, model.project.file, whole | data, id)


def _limits(low, high, most):
    """最小と最大。どちらも、仮想画面の広さを超えない。"""
    high = min(float(high), most) if high is not None else float(most)
    return min(float(low), high), high


class _Lines:
    """折り返した文と、その大きさ。"""

    def __init__(self, fonts, setting, text, width):
        self.face = fonts.face(*fonts.named(setting["font"], setting["size"]))
        self.gap = float(setting["lineSpacing"])
        self.step = max(1.0, self.face.height + self.gap)
        self.lines = [part for line in text.split("\n") for part in wrap(self.face, line, max(1.0, width))]
        self.width = math.ceil(max(self.face.advance(line) for line in self.lines))
        self.setting = setting

    def height(self, count=None):
        return self.face.height + self.step * ((count or len(self.lines)) - 1)

    def text(self, align):
        return dict(value="\n".join(self.lines), font=self.setting["font"], size=self.setting["size"], align=align, verticalAlign="Top",
                    lineSpacing=self.step - self.face.height)


def toast(model, fonts, slot, text, area):
    """1 つのトースト。slot は番号。"""
    data = model.project.data["toast"]["slots"][str(slot)]
    left, bottom, right, top = map(float, data["padding"])
    low, high = _limits(data["minWidth"], data["maxWidth"], area[0])
    lines = _Lines(fonts, data, text, high - left - right)
    width, height = round(min(max(lines.width + left + right, low), high)), round(lines.height() + bottom + top)
    label = dict(id="Text", type="Label", rect=_rect(0, 0, width, height), style=data["style"],
                 styleOverrides={} if data["style"] else TOAST_LOOK, text=lines.text(data["align"]) | dict(padding=data["padding"]))
    rect = dict(anchorMin=data["anchor"], anchorMax=data["anchor"], pivot=data["pivot"], position=_aligned(data, (width, height), area), sizeDelta=[width, height],
                rotation=0, scale=[1, 1])
    document = _document(model, "Toast", f"{TOAST}{slot}", [label], rect=rect, tweens=data["tweens"], duration=data["duration"], backdrop=None)
    return Composed(document, (width, height))


def guide_bar(model, fonts, documents, area, device):
    """共通のガイド。documents は、操作を受け付けるシーンを、手前から並べたもの。示すものがなければ None。"""
    data = model.project.data["guideBar"]
    if not data["enabled"] or not documents or device.mode == guiding.TOUCH:
        return None
    face = fonts.face(*fonts.named(data["font"], data["size"]))
    assets, font = model.assets.data["assets"], model.project.data["font"]
    # 図柄の枠の大きさは、入力モードによらず同じにする
    if data["iconSize"]:
        wide, high = map(float, data["iconSize"])
    else:
        pixel = assets.get(font["asset"], {}).get("render") == "Bitmap"
        high = icons.LOW * max(1, round(face.height / 12)) if pixel else round(face.height * 1.5)
        wide = high * 3 // 2
    left, bottom, right, top = map(float, data["padding"])
    height, x, children = max(high, face.height), left, []
    for item in guiding.listed(documents):
        if guiding.icon(model.project.data, item, device) is None:
            continue
        words = model.project.data["inputs"][item["input"]]["name"] if item["text"] is None and item["source"] == "Input" else item["text"] or ""
        x += float(data["spacing"]) if children else 0
        number = len(children)
        children.append(dict(id=f"Icon{number}", type="InputGuide", rect=_rect(x, bottom + (height - high) // 2, wide, high), source=item["source"], input=item["input"]))
        x += wide
        if words:
            size = math.ceil(face.advance(words))
            children.append(dict(id=f"Text{number}", type="Label", rect=_rect(x + float(data["gap"]), bottom, size, height), style=data["style"],
                                 styleOverrides=dict(Normal=dict(background="#00000000", image=None, borderWidth=0)),
                                 text=dict(value=words, font=data["font"], size=data["size"])))
            x += float(data["gap"]) + size
    if not children:
        return None
    width, height = round(x + right), round(height + bottom + top)
    panel = dict(id="Bar", type="Panel", rect=_rect(0, 0, width, height), style=data["style"], children=children)
    rect = dict(anchorMin=data["anchor"], anchorMax=data["anchor"], pivot=data["pivot"], position=_aligned(data, (width, height), area),
                sizeDelta=[width, height], rotation=0, scale=[1, 1])
    return Composed(_document(model, "Toast", GUIDES, [panel], rect=rect, backdrop=None), (width, height))


def front_of(documents):
    """奥から順に並べたシーンのうち、操作を受け付けるものを、手前から並べる。"""
    if documents and documents[-1].kind == "Dialog":
        return [documents[-1]]
    return focusing.front(documents, lambda document: document)[::-1]


def guide_views(model, fonts, documents, area, device=None):
    """シーンに重ねる、共通のガイドの見せ方。documents は、奥から手前の順。"""
    device = device or guiding.Device()
    bar = guide_bar(model, fonts, front_of(documents), area, device)
    return [showing.View(Stage(model, bar.document, area, device=device))] if bar else []


def _aligned(data, size, area):
    """文字の点が崩れないように、左下を、ピクセルの境に合わせた位置。"""
    position = []
    for anchor, pivot, move, length, whole in zip(data["anchor"], data["pivot"], data["position"], size, area):
        corner = float(anchor) * whole + float(move) - float(pivot) * length
        position.append(float(move) + math.floor(corner + 0.5) - corner)
    return position


def _row(fonts, setting, buttons):
    """ボタンの (ラベル, 横幅) の並び。"""
    face = fonts.face(*fonts.named(setting["font"], setting["size"]))
    left, _, right, _ = map(float, setting["padding"])
    low, high = float(setting["minWidth"]), float(setting["maxWidth"])
    found = []
    for item in buttons:
        label = item["text"].replace("\n", " ")
        width = round(min(max(math.ceil(face.advance(label)) + left + right, low), high))
        found.append((shorten(face, label, max(1.0, width - left - right)), width))
    return found


def dialog(model, fonts, action, area):
    """汎用ダイアログ。action は、既定値を補った OpenCommonDialog。"""
    data = model.project.data["commonDialog"]
    left, bottom, right, top = map(float, data["padding"])
    low, high = _limits(data["minWidth"], data["maxWidth"], area[0])
    tallest = _limits(0, data["maxHeight"], area[1])[1]
    room = high - left - right
    title = action["title"] and _Lines(fonts, data["title"], action["title"]["text"], room)
    message = _Lines(fonts, data["message"], action["message"]["text"], room)
    button = data["button"]
    row, gap = _row(fonts, button, action["buttons"]), float(button["spacing"])
    wide = sum(width for _, width in row) + gap * (len(row) - 1)
    over = [] if wide <= room + 0.01 else [f"ボタンの列（{wide:g}）が、内側の横幅（{max(0.0, room):g}）に収まりません。"]
    width = round(min(max(message.width, title.width if title else 0, wide) + left + right, high))
    width = max(width, round(low))
    # 縦に収まらないときは、先にメッセージを、次にタイトルを、行の単位で縮める
    fixed = bottom + top + float(data["buttonsSpacing"]) + float(button["height"]) + (float(data["titleSpacing"]) if title else 0)
    rows = [len(title.lines) if title else 0, len(message.lines)]

    def high_of():
        return fixed + (title.height(rows[0]) if title else 0) + message.height(rows[1])
    for index in (1, 0):
        while rows[index] > 1 and high_of() > tallest + 0.01:
            rows[index] -= 1
    if high_of() > tallest + 0.01:
        over.append(f"文を 1 行ずつにしても、縦幅（{tallest:g}）に収まりません。")
    height = round(high_of())
    inside, y = width - left - right, height - top
    children, steps = [], {}
    for name, lines, count, words, setting in (("Title", title, rows[0], action["title"], data["title"]),
                                               ("Message", message, rows[1], action["message"], data["message"])):
        if not lines:
            continue
        tall = lines.height(count)
        # 棒は、右の余白の中に示す
        size = inside + min(right, BAR + 2), tall
        label = dict(id=f"{name}Text", type="Label", rect=_rect(0, 0, inside, lines.height()), text=lines.text(words["align"]),
                     styleOverrides=dict(Normal=dict(textColor=setting["color"])))
        children.append(dict(id=name, type="ScrollArea", rect=_rect(left, y - tall, *size), contentSize=[size[0], lines.height()], children=[label],
                             styleOverrides=dict(Normal=dict(fillColor=setting["color"]))))
        steps[name] = lines.step
        y -= tall + float(data["titleSpacing"] if name == "Title" else data["buttonsSpacing"])
    x = left + (inside - wide) * dict(Left=0, Center=0.5, Right=1)[action["buttonAlign"]]
    for index, (label, size) in enumerate(row):
        click = dict(id=f"Button{index}", event="Click", actions=[dict(action="CloseDialog", result=str(index))])
        children.append(dict(id=f"Button{index}", type="Button", rect=_rect(math.floor(x), bottom, size, float(button["height"])),
                             text=dict(value=label, font=button["font"], size=button["size"], padding=button["padding"]),
                             style=button["style"], styleOverrides={} if button["style"] else BUTTON_LOOK, interactions=[click]))
        x += size + gap
    window = dict(id="Window", type="Panel", rect=_rect(*(math.floor((whole - size) / 2) for whole, size in zip(area, (width, height))), width, height),
                  style=data["style"], styleOverrides={} if data["style"] else DIALOG_LOOK, children=children)
    results = [str(index) for index in range(len(row))] + ["-1"]
    guides = [dict(source="Input", input=name, text=None) for name in ("Submit", "Cancel") if name == "Submit" or action["cancelButton"] is not None]
    whole = _document(model, "Dialog", COMMON, [window], guides=guides, backdrop=action["backdrop"], tweens=data["tweens"], closeOnBackdrop=action["closeOnBackdrop"],
                      cancelResult="-1", results=[dict(id=name, name="") for name in results],
                      focus=dict(initial=f"Button{action['initialButton']}", wrap=True, remember=False))
    return Composed(whole, (width, height), steps, over)
