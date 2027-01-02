"""シーンを重ねて、1 枚の画像にする。"""

from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw

from ..adapters import images
from ..adapters.files import replace
from ..core import assembling, dataset, guiding, icons, layout, showing, states, tweening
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


def save(image, output):
    """PNG を書く。"""
    path, buffer = Path(output).resolve(), BytesIO()
    if path.suffix.lower() != ".png":
        raise Problem("INVALID_ARGUMENT", "出力には、PNG のファイルを指定してください。", value=str(output))
    image.save(buffer, "PNG")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        replace(path, buffer.getvalue())
    except OSError as exc:
        raise Problem("WRITE_FAILED", f"{path} を書き込めません。{exc.strerror}", value=str(path)) from exc
    return path


def composed_items(project, made, size, phase="shown", time=0, live=None, focus=None, only=None):
    """トーストか汎用ダイアログだけの、描く順の一覧。time はミリ秒。focus は、カーソルを合わせる部品の ID。

    only は、動かす Tween の (名前, 番号)。None なら、すべてを動かす。
    """
    stage = Stage(project.model, made.document, size, live)
    pose, share = {}, 1.0
    if phase != "shown":
        parts = tweening.only(tweening.parts(stage), phase, only)
        pose, whole = tweening.pose(parts, phase, time), tweening.length(parts, phase)
        share = min(1.0, time / whole) if whole else 1.0
        share = 1 - share if phase == "exit" else share
        share = share if only is None else 1.0
    return showing.items(images.painter(project), size, [showing.View(stage, pose, share)], focus and stage.find(focus))


def composed(project, made, size, phase="shown", time=0):
    """トーストか汎用ダイアログだけの画像。"""
    return images.painter(project).image(size, composed_items(project, made, size, phase, time))


def toast(project, slot, text, size=None):
    """トーストの組み立てた結果。使わない設定のスロットでも、見え方を確かめられる。"""
    return assembling.toast(project.model, images.painter(project).fonts, slot, text, area(project.model, size))


def common_dialog(project, action, size=None):
    """汎用ダイアログの組み立てた結果。action は、OpenCommonDialog の内容。既定値は省ける。"""
    return assembling.dialog(project.model, images.painter(project).fonts, assembling.filled_action(project.model, action), area(project.model, size))


def samples(project):
    """使うスロットと、汎用ダイアログの見本を (名前, 組み立てた結果) で返す。"""
    for slot, item in project.model.project.data["toast"]["slots"].items():
        if item["enabled"]:
            yield f"Toasts/{slot}", toast(project, int(slot), assembling.SAMPLE_TOAST)
    yield "CommonDialog", common_dialog(project, assembling.SAMPLE_DIALOG)


def guide_icons(project):
    """入力ガイドアイコンの、すべての図柄を (名前, 画像) で返す。"""
    painter = images.painter(project)
    for name in icons.NAMES:
        yield name, painter.guide(name, icons.HIGH if painter.smooth else icons.LOW)


def save_guide_icons(project, folder):
    """すべての図柄を、名前を付けた PNG で書き出す。書いたファイルのパスを返す。"""
    return [save(image, Path(folder) / f"{name}.png") for name, image in guide_icons(project)]


def settled(model, document, state=None, caller=None):
    """ステートを当てはめた文書。state を省くと、最初のステートとする。"""
    if state is None and caller is None:
        return states.first(model, document)
    known = states.names(document)
    if not known:
        raise Problem("INVALID_ARGUMENT", f"シーン {document.id} に、ステートはありません。", value=state or caller)
    state = state or states.machine(document)["initial"]
    for name in (state, caller):
        if name is not None and name not in known:
            raise Problem("UNKNOWN_ID", f"シーン {document.id} に、ステート {name} は存在しません。", value=name)
    return states.settled(document, state, states.stack(model, document, state, caller))


class Scenery:
    """重ねて表示するシーン。奥から手前の順に並べる。"""

    def __init__(self, project, scene, size=None, layouts=None, dialogs=(), screen=None, phase="shown", time=0, device=None, state=None, caller=None):
        self.moment, self.device = (phase, tweening.milliseconds(time)), device or guiding.Device()
        self.model, self.painter = project.model, images.painter(project)
        self.area = area(self.model, size)
        # ステートを当てはめた文書。指定がなければ、最初のステートとする
        self.shapes = {scene: settled(self.model, self._scene(scene, raw=True), state, caller)}
        target = self._scene(scene)
        if target.kind == "Screen" and screen is not None:
            raise Problem("INVALID_ARGUMENT", "--screen は、スクリーンのほかを描くときだけ指定できます。")
        shown = dict(Screen=[], Layout=list(layouts or ()), Dialog=list(dialogs or ()))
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
        self.source = dataset.still(self.model, self.documents, strict=True)

    def _scene(self, id, kind=None, raw=False):
        document = self.model.scenes.get(id)
        if document is None or kind not in (None, document.kind):
            raise Problem("UNKNOWN_ID", f"{kind or 'シーン'} {id} は存在しません。", value=id)
        if raw:
            return document
        if id not in self.shapes:
            self.shapes[id] = states.first(self.model, document)
        return self.shapes[id]

    def stage(self, document):
        return Stage(self.model, document, self.area, self.live[document.id], device=self.device, source=self.source)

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

    def _view(self, document):
        """1 つのシーンの見せ方。Tween の途中は、描く対象と、同時に出現するレイアウトだけに当てはめる。"""
        phase, time = self.moment
        if phase == "shown" or not (document is self.target or self.target.kind == "Screen" and document.kind == "Layout"):
            return showing.View(self.stage(document))
        parts = tweening.parts(self.stage(document))
        pose, whole = tweening.pose(parts, phase, time), tweening.length(parts, phase)
        for key, values in pose.items():
            if key is not None:
                self.live[document.id].setdefault(key, {})["tween"] = values
        share = min(1.0, time / whole) if whole else 1.0
        if document.kind != "Dialog":
            share = 1.0
        elif phase == "exit":
            share = 1 - share
        return showing.View(self.stage(document), pose, share)

    def _views(self):
        """奥から手前の順の見せ方。共通のガイドは、最も手前に重ねる。"""
        views = [self._view(document) for document in self.documents]
        return views + assembling.guide_views(self.model, self.painter.fonts, self.documents, self.area, self.device)

    def items(self):
        """描く順の一覧。カーソルは含めない。"""
        return showing.items(self.painter, self.area, self._views())

    def image(self, focus=None, hover=None, guides=False):
        """1 枚に重ねる。focus と hover は、find の結果。"""
        views = self._views()
        if hover and self.model.project.data["cursor"]["hover"] == "Focus":
            focus, hover = hover, None
        node = hover and self.node(*hover)
        point = node and layout.apply(node.matrix, [value / 2 for value in node.size])
        canvas = self.painter.image(self.area, showing.items(self.painter, self.area, views, focus and self.node(*focus), point))
        if guides:
            self._guides(canvas, [view.stage for view in views if view.stage.document.id != assembling.GUIDES])
        return canvas

    def _guides(self, canvas, stages):
        """部品の枠と ID。"""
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
