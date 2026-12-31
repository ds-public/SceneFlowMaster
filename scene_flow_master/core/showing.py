"""表示中のシーンを、奥から手前へ重ねる。CLI は Pillow で、GUI は Qt で、同じ一覧を重ねる。"""

from dataclasses import dataclass, field

from . import layout, tweening
from .stage import Stage


@dataclass
class View:
    """1 つのシーンの見せ方。pose は Tween の姿、share は、ダイアログの背後を覆う濃さの割合。"""

    stage: Stage
    pose: dict = field(default_factory=dict)
    share: float = 1.0
    shift: tuple = (0.0, 0.0)
    # 開いているプルダウンの (名前, 選んでいる番号)
    popup: tuple | None = None


def items(painter, area, views, focus=None, pointer=None, fade=None, beat=1.0, plain=None):
    """描く順の一覧。Painter.items と同じ形。

    focus はカーソルを合わせる部品、pointer は専用のカーソルを置く点、fade は (色, 濃さ)、beat はカーソルの濃さ、plain はソフトウェアポインターを置く点。
    """
    for view in views:
        data = view.stage.document.data
        fill = data.get("background" if view.stage.document.kind == "Screen" else "backdrop")
        # 完全に透明な色は、描く処理をしない
        if fill and not fill.startswith("#00") and view.share > 0:
            yield painter.fill(area, fill, view.share)
        whole = view.pose.get(None, {})
        matrix = tweening.scene_matrix(view.stage.document, area, whole, view.shift)
        colors = (whole["color"],) if "color" in whole else ()
        yield from painter.items(view.stage, matrix, whole.get("opacity", 1.0), colors)
        if view.popup:
            node = view.stage.find(view.popup[0])
            if node:
                yield from painter.popup(node, view.popup[1], area)
    if fade and fade[1] > 0:
        yield painter.fill(area, *fade)
    for image, matrix, opacity, *rest in (*(painter.cursor(focus) if focus else ()), *(painter.pointer(pointer) if pointer else ())):
        yield image, matrix, opacity * beat, *rest
    if plain:
        yield from painter.plain_pointer(plain, area)


def popup_box(node, area):
    """プルダウンの一覧の、部品の中での (下端, 1 行の高さ, 行の数)。下に収まらず、上のほうが広ければ、上に開く。"""
    rows = min(len(node.element["options"]), node.element["visibleRows"])
    row = node.size[1]
    _, bottom, _, top = layout.bounds(node.matrix, node.size)
    down = bottom >= rows * (top - bottom) or bottom >= area[1] - top
    return (-rows * row if down else row), row, rows


def first_row(index, rows, count):
    """選んでいる行が見えるように送った、一番上の行。"""
    return min(max(0, index - rows + 1), max(0, count - rows))
