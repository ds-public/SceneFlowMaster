"""シーンを重ねて、1 枚の画像にする。"""

from pathlib import Path

from PIL import Image, ImageDraw

from ..adapters import images
from ..core import layout
from ..core.looks import rgba
from ..core.painting import CLEAR
from ..core.problem import Problem
from ..core.stage import Stage
from ..core.text import Face

GUIDE = Path(__file__).resolve().parents[1] / "fonts/PixelMplus10-Regular.ttf"
MOST = 8192


def area(model, size=None):
    """仮想画面の広さ。"""
    resolution = model.project.data["resolution"]
    initial = resolution["size"]
    if size is None or list(size) == initial:
        return tuple(initial)
    if resolution["mode"] == "Fixed":
        raise Problem("INVALID_ARGUMENT", "解像度固定のプロジェクトでは、広さを変えられません。", value=list(size))
    if any(value < low or value > MOST for value, low in zip(size, resolution.get("minSize", (1, 1)))):
        raise Problem("INVALID_ARGUMENT", f"広さは、最小の広さから {MOST} までにしてください。", value=list(size))
    return tuple(size)


class Scenery:
    """重ねて表示するシーン。奥から手前の順に並べる。"""

    def __init__(self, project, scene, size=None, layouts=None, dialogs=(), toasts=(), screen=None):
        self.model, self.painter = project.model, images.painter(project)
        self.area = area(self.model, size)
        target = self._scene(scene)
        if target.kind == "Screen" and screen is not None:
            raise Problem("INVALID_ARGUMENT", "--screen は、スクリーンのほかを描くときだけ指定できます。")
        shown = dict(Screen=[], Layout=list(layouts or ()), Dialog=list(dialogs or ()), Toast=list(toasts or ()))
        base = scene if target.kind == "Screen" else screen
        if base:
            shown["Screen"] = [base]
            if layouts is None:
                shown["Layout"] = [item["layout"] for item in self._scene(base, "Screen").data["layouts"] if item["initial"]]
        if scene not in shown[target.kind]:
            shown[target.kind].append(scene)
        documents = {kind: [self._scene(id, kind) for id in dict.fromkeys(ids)] for kind, ids in shown.items()}
        documents["Layout"].sort(key=lambda document: document.data["order"])
        self.documents = [document for group in documents.values() for document in group]
        self.target, self.live = target, {document.id: {} for document in self.documents}

    def _scene(self, id, kind=None):
        document = self.model.scenes.get(id)
        if document is None or kind not in (None, document.kind):
            raise Problem("UNKNOWN_ID", f"{kind or 'シーン'} {id} は存在しません。", value=id)
        return document

    def stage(self, document):
        return Stage(self.model, document, self.area, self.live[document.id])

    def find(self, name):
        """部品の指定から、シーンと部品の名前を求める。描く対象、手前のシーンの順に探す。

        シーンの ID/部品 と書けば、シーンを決められる。リストは、部品#番号 で項目を示し、省くと最初の項目とする。
        """
        scene, _, rest = name.partition("/")
        order = [self.target, *(item for item in self.documents[::-1] if item is not self.target)]
        tries = [(document, rest) for document in order if document.id == scene and rest] + [(document, name) for document in order]
        for document, key in tries:
            for node in self.stage(document).walk():
                if node.key == key:
                    if node.element["type"] == "ListView" and node.children:
                        return document, f"{key}#0"
                    return document, key
                if node.parent and node.parent.element["type"] == "ListView" and node.key.rpartition("/")[0] == key:
                    return document, key
        raise Problem("UNKNOWN_ID", f"表示しているシーンに、部品 {name} はありません。", value=name)

    def add_state(self, name, state):
        document, key = self.find(name)
        self.live[document.id].setdefault(key, {}).setdefault("states", set()).add(state)
        return document, key

    def node(self, document, key):
        for node in self.stage(document).walk():
            if node.key == key or (node.parent and node.parent.element["type"] == "ListView" and node.key.rpartition("/")[0] == key):
                return node
        return None

    def image(self, focus=None, hover=None, guides=False):
        """1 枚に重ねる。focus と hover は、find の結果。"""
        canvas = Image.new("RGBA", self.area, CLEAR)
        stages = []
        for document in self.documents:
            fill = document.data.get("background" if document.kind == "Screen" else "backdrop")
            if fill:
                canvas.alpha_composite(Image.new("RGBA", self.area, rgba(fill)))
            stages.append(self.stage(document))
            for item in self.painter.items(stages[-1]):
                self.painter.draw(canvas, item)
        if hover and self.model.project.data["cursor"]["hover"] == "Focus":
            focus, hover = hover, None
        if focus and (node := self.node(*focus)):
            for item in self.painter.cursor(node):
                self.painter.draw(canvas, item)
        if hover and (node := self.node(*hover)):
            for item in self.painter.pointer(layout.apply(node.matrix, [value / 2 for value in node.size])):
                self.painter.draw(canvas, item)
        if guides:
            self._guides(canvas, stages)
        return canvas

    def _guides(self, canvas, stages):
        """グリッドと、部品の枠と ID。"""
        snap = self.model.project.data["snap"]
        lines = Image.new("RGBA", canvas.size, CLEAR)
        draw = ImageDraw.Draw(lines)
        if snap["mode"] == "Grid":
            for x in range(0, canvas.width, snap["size"][0]):
                draw.line((x, 0, x, canvas.height), fill=(255, 255, 255, 40))
            for y in range(canvas.height - 1, -1, -snap["size"][1]):
                draw.line((0, y, canvas.width, y), fill=(255, 255, 255, 40))
        canvas.alpha_composite(lines)
        draw, face = ImageDraw.Draw(canvas), Face(GUIDE.read_bytes(), 10, 10)
        for stage in stages:
            for node in stage.walk():
                if node.direct:
                    points = [(round(x), canvas.height - 1 - round(y)) for x, y in layout.corners(node.matrix, node.size)]
                    draw.polygon(points, outline=(255, 64, 160, 255))
                    mask, side = face.mask(node.element["id"])
                    name = mask.crop((side, 0, max(side + 1, mask.width - side), mask.height))
                    x, y = points[3]
                    draw.rectangle((x, y, x + name.width, y + name.height), fill=(0, 0, 0, 160))
                    canvas.paste((255, 160, 208, 255), (x + 1, y), name)
