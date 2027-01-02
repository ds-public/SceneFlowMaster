"""フロー編集のキャンバス。ノード、線、注釈を描き、マウスの操作を、意味のある操作に直して知らせる。

座標は、等倍で表示したときのピクセルとする。制作データの Y は上を正とするので、ここで符号を逆にする。
"""

from dataclasses import dataclass
import math

from PySide6.QtCore import QLineF, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPainterPathStroker, QPen, QPolygonF
from PySide6.QtWidgets import QGraphicsItem, QGraphicsPathItem, QGraphicsRectItem, QGraphicsScene, QGraphicsView

from ..core import graph
from . import theme
from .tips import live
from .scene_list import draw_start
from .widgets import LABELS

ZOOMS = 0.08, 2.0
# これより小さく示す間は、読めない文字を描かない
SMALL = 0.4
# 端子の丸の半径と、線を引き始められる範囲
DOT, GRIP = 5, 26
CORNER = 14
NODE, EDGE, NOTE, FRAME = 2, 1, 0, -1
# 折り畳んだコンテナの大きさと、開閉の印の範囲
CLOSED, FOLD = (240, 60), 30
# コンテナの大きさの下限と、辺と角をつかめる幅（画面の点）
LEAST, RIM, CORNER = (120, 80), 5, 14


def port_key(port):
    """編集の前後で、同じ端子を見つけるための印。"""
    return port.element, port.event, port.path, port.fixed, port.start if port.element is None else None


@dataclass(frozen=True)
class Link:
    """1 本の線。screen があれば、そのスクリーンで上書きした遷移とする。spot がなければ、タブに対応するレイアウトを示す。"""

    scene: str
    port: tuple
    spot: tuple | None
    action: str
    target: str
    screen: str | None = None
    start: str | None = None


def _font(size, bold=False):
    font = QFont()
    font.setPixelSize(size)
    font.setBold(bold)
    return font


def counted(marks, messages):
    """見出しの右の数値の説明。"""
    errors, warnings = marks
    many = "、".join(filter(None, (f"エラー {errors} 件" if errors else "", f"警告 {warnings} 件" if warnings else "")))
    more = [f"ほか {len(messages) - 6} 件"] if len(messages) > 6 else []
    return "\n".join([f"検証で見つかった{'エラー' if errors else '警告'}の数です", f"（{many}）", *(f"・{text}" for text in messages[:6]), *more,
                      "エラーがあると、指示書を出力できません" if errors else "警告は残っていても、指示書を出力できます"])


class NodeItem(QGraphicsItem):
    # 見出しの文の左端
    INSET = 34

    def __init__(self, view, id):
        super().__init__()
        self.view, self.id, self.shape_data, self.picture = view, id, None, None
        self.first = self.locked = False
        self.marks = 0, 0
        self.lines = {}
        self.setZValue(NODE)

    def show_node(self, shape, first, locked):
        if self.shape_data is None or self.shape_data.size != shape.size:
            self.prepareGeometryChange()
        self.shape_data, self.first, self.locked = shape, first, locked
        self.lines = {}
        self.update()

    @property
    def color(self):
        return theme.color(self.shape_data.document.kind.lower())

    @property
    def name(self):
        return self.shape_data.document.data["name"] or self.id

    def tip(self):
        document = self.shape_data.document
        return "\n".join(filter(None, (LABELS[document.kind], f"ID: {self.id}", document.data["memo"])))

    def port_tip(self, port):
        return port.text + ("\n右端の丸からノードへドラッグすると、線を引けます" if port.fixed != "cancel" else "")

    def port_color(self, port):
        """つながる先のある端子の色。なければ None。"""
        scenes = self.view.model.scenes
        return next((theme.color(scenes[target].kind.lower()) for _, target in port.links if target in scenes), None)

    def port_marks(self, port):
        """端子の右に示す文。"""
        return "、".join(dict.fromkeys(port.marks)) or ("動作なし" if port.empty else "")

    def reach(self):
        """マウスで触れる範囲。"""
        width, height = self.shape_data.size
        return QRectF(-4, -4, width + 8 + DOT, height + 8)

    def boundingRect(self):
        return self.reach()

    def frame(self):
        return QRectF(0, 0, *self.shape_data.size)

    def port_point(self, row):
        """端子の丸の中心。"""
        return QPointF(self.shape_data.size[0], self.shape_data.rows + graph.ROW * (row + 0.5))

    def entry(self):
        """線の入る点。"""
        return QPointF(0, graph.HEADER / 2)

    def port_at(self, point):
        """(端子の番号, 線を引き始める場所か)。端子の外なら None。"""
        row = int((point.y() - self.shape_data.rows) // graph.ROW)
        if not 0 <= row < len(self.shape_data.ports) or not 0 <= point.x() <= self.shape_data.size[0] + DOT + 3:
            return None
        return row, point.x() >= self.shape_data.size[0] - GRIP

    def badge(self):
        """検証で見つかった問題の数を示す範囲。問題がなければ None。"""
        return QRectF(self.shape_data.size[0] - 34, 6, 28, 16) if any(self.marks) else None

    def lock_mark(self):
        """錠の印の範囲。ロックしていなければ None。"""
        return QRectF(self.shape_data.size[0] - (52 if any(self.marks) else 18), 6, 12, 15) if self.locked else None

    def words(self, painter, key, text, x, middle, width, size=13, bold=False, right=False):
        """収まらない文は、省略記号を付けて縮める。縮めた結果は、内容が変わるまで使い続ける。"""
        font = self.view.fonts[size, bold]
        painter.setFont(font)
        if key not in self.lines:
            self.lines[key] = self.view.metrics[size, bold].elidedText(text, Qt.TextElideMode.ElideRight, max(0, width))
        way = Qt.AlignmentFlag.AlignRight if right else Qt.AlignmentFlag.AlignLeft
        painter.drawText(QRectF(x, middle - 11, width, 22), int(way | Qt.AlignmentFlag.AlignVCenter), self.lines[key])

    def paint(self, painter, option, widget=None):
        shape = self.shape_data
        width, height = shape.size
        scale = painter.worldTransform().m11()
        chosen = self.id in self.view.chosen_nodes
        color = self.color
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(theme.color("panel"))
        painter.drawRect(self.frame())
        painter.setBrush(color.darker(150) if theme.current == theme.DARK else color)
        painter.drawRect(QRectF(0, 0, width, graph.HEADER))
        detailed = scale >= SMALL
        errors, warnings = self.marks
        if detailed:
            painter.setPen(QColor("#FFFFFF"))
            self._icon(painter)
            left = self.INSET + (18 if self.first else 0)
            right = min(rect.left() for rect in (self.badge(), self.lock_mark(), QRectF(width, 0, 0, 0)) if rect is not None)
            self.words(painter, "name", self.name, left, 14, right - left - 6, 15, True)
            if self.first:
                painter.save()
                painter.translate(self.INSET - 2, 6)
                draw_start(painter)
                painter.restore()
                painter.setPen(QColor("#FFFFFF"))
            if self.locked:
                box = self.lock_mark()
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(QColor("#FFFFFF"), 1.6))
                painter.drawArc(QRectF(box.x() + 2.5, box.y() + 0.8, 7, 9), 0, 180 * 16)
                painter.fillRect(QRectF(box.x() + 0.5, box.y() + 6, 11, 8), QColor("#FFFFFF"))
        picture = QRectF((width - shape.picture[0]) / 2, graph.HEADER, *shape.picture)
        painter.fillRect(picture, QColor("#14161A"))
        if self.picture is not None:
            painter.drawPixmap(picture, self.picture, QRectF(self.picture.rect()))
        if errors or warnings:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#E5484D" if errors else "#E0A100"))
            badge = self.badge()
            painter.drawRoundedRect(badge, 8, 8)
            if detailed:
                painter.setPen(QColor("#FFFFFF"))
                painter.setFont(self.view.fonts[11, True])
                painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, str(errors or warnings))
        self._ports(painter, detailed)
        self._layouts(painter, detailed)
        drop = self.view.target is self
        edge = theme.color("chosen") if chosen or drop else color if self.first else theme.color("button_edge")
        painter.setPen(QPen(edge, 3 if chosen or drop else 2 if self.first else 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(self.frame())

    def _icon(self, painter):
        """種類の印。画面の中の、表示する場所を塗って示す。"""
        painter.drawRect(QRectF(9, 7, 18, 13))
        area = dict(Screen=QRectF(12, 10, 12, 7), Layout=QRectF(9, 16, 18, 4), Dialog=QRectF(13, 10.5, 10, 6))[self.shape_data.document.kind]
        painter.fillRect(area, QColor("#FFFFFF"))

    def _ports(self, painter, detailed):
        width = self.shape_data.size[0]
        words, weak = theme.color("text"), theme.color("weak")
        for row, port in enumerate(self.shape_data.ports):
            dot = self.port_point(row)
            if self.view.chosen_port == (self.id, self.view.key_of(port)):
                painter.fillRect(QRectF(1, dot.y() - graph.ROW / 2, width - 2, graph.ROW), theme.color("checked"))
            if detailed:
                marks = self.port_marks(port)
                used = 0
                if marks:
                    used = min(110, self.view.metrics[11, False].horizontalAdvance(marks) + 2) + 8
                    painter.setPen(theme.color("warning") if port.empty else weak)
                    self.words(painter, ("mark", row), marks, width - 14 - used + 6, dot.y(), used - 4, 11, right=True)
                indent = 10 + 14 * port.depth
                painter.setPen(weak if port.empty else words)
                self.words(painter, ("port", row), ("└ " if port.depth else "") + port.text, indent, dot.y(), width - indent - 16 - used)
            color = self.port_color(port)
            if port.fixed != "cancel":
                painter.setPen(QPen(words if color else weak, 1))
                painter.setBrush(color or theme.color("warning" if port.empty else "field"))
                painter.drawEllipse(dot, DOT, DOT)

    def _layouts(self, painter, detailed):
        uses = self.shape_data.document.data.get("layouts", ())
        if not uses or not detailed:
            return
        width, model = self.shape_data.size[0], self.view.model
        middle = self.shape_data.rows + graph.ROW * len(self.shape_data.ports) + graph.ROW / 2
        painter.setPen(theme.color("button_edge"))
        painter.drawLine(QLineF(8, middle - graph.ROW / 2 + 4, width - 9, middle - graph.ROW / 2 + 4))
        painter.setPen(theme.color("weak"))
        self.words(painter, "uses", "使うレイアウト", 10, middle + 4, width - 20, 11)
        painter.setPen(theme.color("layout"))
        for index, use in enumerate(uses):
            middle += graph.ROW
            found = model.scenes.get(use["layout"])
            name = found.data["name"] if found is not None else ""
            self.words(painter, ("use", index), (name or use["layout"]) + ("" if use["initial"] else "（最初は非表示）"), 24, middle, width - 34)


class EdgeItem(QGraphicsPathItem):
    def __init__(self, view, link, tag="", lift=0):
        super().__init__()
        self.view, self.link, self.tag, self.words, self.lift = view, link, tag, tag, lift
        self.area = None
        self.setZValue(EDGE)

    @property
    def color(self):
        return theme.color(self.view.model.scenes[self.link.target].kind.lower())

    @property
    def thick(self):
        return 4 if self.link.action == "GoToScreen" else 2

    def tip(self):
        return f"{self.link.scene} → {self.link.target}" + (f"\n{self.link.screen} での上書き" if self.link.screen else "") + "\nDelete で削除できます"

    def lead(self):
        """端子から、線の始まりまでの間。"""
        return QPointF(0, 0)

    def place(self):
        """両端のノードに合わせて、線を引き直す。"""
        source, target = self.view.shown_item(self.link.scene), self.view.shown_item(self.link.target)
        # 折り畳んだコンテナの中どうしの線は、示さない
        self.setVisible(source is not target or isinstance(source, NodeItem))
        inside = not isinstance(source, NodeItem)
        self.tag = "" if inside else self.words
        start = source.pos() + (source.exit() if inside else source.port_point(self.view.rows.get((self.link.scene, self.link.port), 0)))
        self.setPath(curve(start + self.lead(), target.pos() + target.entry()))
        self.start, self.area = start, None

    @property
    def chosen(self):
        return self.view.chosen_link == self.link

    def shape(self):
        if self.area is None:
            stroker = QPainterPathStroker()
            stroker.setWidth(14)
            self.area = stroker.createStroke(self.path())
        return self.area

    def boundingRect(self):
        found = self.path().boundingRect().adjusted(-10, -10, 10, 10)
        return found.united(self.label()) if self.tag else found

    def label(self):
        width = self.view.metrics[11, False].horizontalAdvance(self.tag) + 8
        return QRectF(self.start.x() + 12, self.start.y() - 9 - 18 * self.lift, width, 18)

    def paint(self, painter, option, widget=None):
        link = self.link
        color = theme.color("chosen") if self.chosen else self.color
        pen = QPen(color, self.thick + (2 if self.chosen else 0))
        if link.screen is not None:
            pen.setDashPattern([9 / pen.widthF(), 6 / pen.widthF()])
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(self.path())
        end = self.path().currentPosition()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawPolygon(QPolygonF([end + QPointF(8, 0), end + QPointF(-4, -6), end + QPointF(-4, 6)]))
        if self.tag and painter.worldTransform().m11() >= SMALL:
            box = self.label()
            painter.setBrush(theme.color("button"))
            painter.drawRect(box)
            painter.setPen(theme.color("text"))
            painter.setFont(self.view.fonts[11, False])
            painter.drawText(box, Qt.AlignmentFlag.AlignCenter, self.tag)


def curve(start, end):
    """端子から右に出て、ノードの左に入る曲線。遷移図の PNG と同じ形とする。"""
    end = end - QPointF(9, 0)
    gap = end.x() - start.x()
    pull = max(50, gap / 2) if gap >= 0 else min(260, 80 - gap / 4)
    path = QPainterPath(start)
    path.cubicTo(start + QPointF(pull, 0), end - QPointF(pull, 0), end)
    return path


class NoteItem(QGraphicsRectItem):
    def __init__(self, view, index, note):
        super().__init__(QRectF(0, 0, *map(float, note["size"])))
        self.view, self.index, self.text = view, index, note["text"]
        self.setPos(float(note["position"][0]), -float(note["position"][1]))
        self.setZValue(NOTE)

    def corner_at(self, point):
        """大きさを変えるつまみの上か。"""
        box = self.rect()
        return point.x() >= box.right() - CORNER and point.y() >= box.bottom() - CORNER

    def paint(self, painter, option, widget=None):
        dark, chosen = theme.current == theme.DARK, self.view.chosen_note == self.index
        painter.setPen(QPen(theme.color("chosen") if chosen else QColor("#6B6340" if dark else "#D9C36A"), 2 if chosen else 1))
        painter.setBrush(QColor("#3A3626" if dark else "#FFF4C2"))
        box = self.rect()
        painter.drawRect(box)
        painter.drawLine(QLineF(box.right() - CORNER, box.bottom(), box.right(), box.bottom() - CORNER))
        if painter.worldTransform().m11() >= SMALL:
            painter.setPen(QColor("#F2E6B0" if dark else "#4A3D00"))
            painter.setFont(self.view.fonts[13, False])
            painter.drawText(box.adjusted(8, 6, -8, -6), int(Qt.TextFlag.TextWordWrap), self.text)


class ContainerItem(QGraphicsItem):
    """コンテナの枠か、折り畳んだ箱。位置は、枠の左上の角とする。"""

    def __init__(self, view, index, data, members, frame):
        super().__init__()
        self.view, self.index, self.data, self.members, self.closed = view, index, data, members, data["closed"]
        self.size = CLOSED if self.closed else frame[2:]
        self.setPos(frame[0], -frame[1])
        self.setZValue(NODE if self.closed else FRAME)

    def frame(self):
        return QRectF(0, 0, *self.size)

    def boundingRect(self):
        return self.frame().adjusted(-3, -3, 3, 3)

    def entry(self):
        return QPointF(0, graph.TITLE / 2)

    def exit(self):
        return QPointF(self.size[0], graph.TITLE / 2)

    @property
    def marks(self):
        """中のものの、エラーと警告の数。"""
        return tuple(sum(self.view.node_items[id].marks[side] for id in self.members) for side in (0, 1))

    def badge(self):
        """折り畳んだ箱の、問題の数を示す範囲。なければ None。"""
        return QRectF(self.size[0] - 34, graph.TITLE + 2, 28, 16) if self.closed and any(self.marks) else None

    def grip_at(self, point):
        """つかめる所か。開いた枠では、見出しだけとする。"""
        return self.frame().contains(point) and (self.closed or point.y() < graph.TITLE)

    def rim_at(self, point):
        """大きさを変えるためにつかめる辺か角。(横, 縦) を -1、0、1 で示す。なければ None。"""
        box, scale = self.frame(), self.view.transform().m11()
        rim, corner = min(10, RIM / scale), min(20, CORNER / scale)
        if self.closed or not box.adjusted(-rim, -rim, rim, rim).contains(point) or box.adjusted(rim, rim, -rim, -rim).contains(point):
            return None
        return tuple(-1 if value <= corner_ else 1 if value >= most - corner_ else 0 for value, most, corner_ in (
            (point.x(), box.width(), corner), (point.y(), box.height(), corner)))

    def resized(self, side, start, shift, snap):
        """つかんだ辺を動かした枠。中のノードが収まる大きさより、小さくしない。"""
        inner = QRectF()
        for id in self.members:
            node = self.view.node_items[id]
            inner = inner.united(node.mapRectToScene(node.frame()))
        if self.members:
            inner.adjust(-graph.INSIDE, -graph.INSIDE - graph.TITLE, graph.INSIDE, graph.INSIDE)

        def edge(value, move):
            return self.view.near(value + move) if snap else value + move
        ends = []
        for way, low, high, move, least, first, last in ((side[0], start.left(), start.right(), shift.x(), LEAST[0], inner.left(), inner.right()),
                                                         (side[1], start.top(), start.bottom(), shift.y(), LEAST[1], inner.top(), inner.bottom())):
            if way < 0:
                low = min(edge(low, move), high - least, *([first] if self.members else []))
            elif way > 0:
                high = max(edge(high, move), low + least, *([last] if self.members else []))
            ends.append((low, high))
        return QRectF(QPointF(ends[0][0], ends[1][0]), QPointF(ends[0][1], ends[1][1]))

    def set_frame(self, box):
        self.prepareGeometryChange()
        self.setPos(box.topLeft())
        self.size = box.width(), box.height()

    def text(self):
        return "\n".join(filter(None, (f"コンテナ {self.data['name']}".rstrip(), self.data["memo"], f"{self.view.member_word} {len(self.members)} 個", "見出しのダブルクリックで、折り畳むか開きます", "" if self.closed else "辺か角のドラッグで、大きさを変えられます")))

    def paint(self, painter, option, widget=None):
        view, box, color = self.view, self.frame(), theme.color("container")
        chosen = view.chosen_container == self.index or view.joining is self or self.closed and bool(view.chosen_nodes & set(self.members))
        body = QColor(color)
        body.setAlpha(26)
        painter.setPen(Qt.PenStyle.NoPen)
        if self.closed:
            painter.setBrush(theme.color("panel"))
            painter.drawRect(box)
        painter.setBrush(body)
        painter.drawRect(box)
        painter.setBrush(color.darker(170) if theme.current == theme.DARK else color)
        painter.drawRect(QRectF(0, 0, box.width(), graph.TITLE))
        errors, warnings = self.marks
        if painter.worldTransform().m11() >= SMALL:
            painter.setPen(QColor("#FFFFFF"))
            way = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            painter.setFont(view.fonts[13, False])
            painter.drawText(QRectF(10, 0, FOLD, graph.TITLE), way, "▶" if self.closed else "▼")
            painter.setFont(view.fonts[15, True])
            room = box.width() - FOLD - 10
            painter.drawText(QRectF(FOLD, 0, room, graph.TITLE), way, view.metrics[15, True].elidedText(self.data["name"] or "コンテナ", Qt.TextElideMode.ElideRight, room))
            if self.closed:
                painter.setPen(theme.color("text"))
                painter.setFont(view.fonts[11, False])
                painter.drawText(QRectF(FOLD, graph.TITLE, 120, 20), way, f"{view.member_word} {len(self.members)} 個")
            elif not self.members:
                painter.setPen(theme.color("weak"))
                painter.setFont(view.fonts[13, False])
                painter.drawText(QRectF(0, graph.TITLE, box.width(), box.height() - graph.TITLE), Qt.AlignmentFlag.AlignCenter, f"ここに{view.member_word}を入れます")
        if self.closed and (errors or warnings):
            badge = self.badge()
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#E5484D" if errors else "#E0A100"))
            painter.drawRoundedRect(badge, 8, 8)
            painter.setPen(QColor("#FFFFFF"))
            painter.setFont(view.fonts[11, True])
            painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, str(errors or warnings))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(theme.color("chosen") if chosen else color, 3 if chosen else 2))
        painter.drawRect(box)


class FlowView(QGraphicsView):
    # コンテナと、その中に入れるもの
    box_class, member_word = ContainerItem, "シーン"
    # 選んでいるものが変わった
    chosen = Signal()
    # ノードを動かした。{ID: (X, Y)} と、コンテナの出入り ((ID の並び), コンテナの番号か None)。出入りがなければ None。最後は、一緒に動いた枠の {番号: (動いた X, Y)}
    moved = Signal(dict, object, object)
    # コンテナの大きさを変えた。番号、(X, Y)、(横幅, 縦幅)
    container_resized = Signal(int, tuple, tuple)
    # コンテナの開閉と、内容の変更
    container_toggled = Signal(int)
    group_wanted = Signal()
    # 端子からノードへ、または何もない所へ線を引いた
    linked = Signal(str, object, str)
    dropped = Signal(str, object, QPointF)
    # レイアウトのノードを、スクリーンのノードに重ねて放した
    layout_dropped = Signal(str, str)
    opened = Signal(str)
    delete_wanted = Signal()
    note_moved = Signal(int, tuple, tuple)
    note_opened = Signal(int)
    menu_wanted = Signal(object, QPointF)

    def __init__(self):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.scene().setItemIndexMethod(QGraphicsScene.ItemIndexMethod.NoIndex)
        self.setObjectName("flow")
        self.setFrameShape(QGraphicsView.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.NoAnchor)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.NoAnchor)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        self.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        live(self.viewport())
        self.fonts = {(size, bold): _font(size, bold) for size in (11, 13, 15) for bold in (False, True)}
        self.metrics = {key: QFontMetricsF(font) for key, font in self.fonts.items()}
        self.model, self.node_items, self.edge_items, self.note_items, self.container_items, self.rows = None, {}, [], [], [], {}
        # シーンの ID から、入っているコンテナ
        self.owners = {}
        self.chosen_nodes, self.chosen_port, self.chosen_link, self.chosen_note, self.chosen_container = set(), None, None, None, None
        # ノードを放すと入るコンテナ
        self.joining = None
        # 操作の途中の状態。(種類, 始めた点, ...)
        self.drag = self.target = self.wire = self.band = None
        # 操作を始めたボタン
        self.button = Qt.MouseButton.NoButton
        self.moving = False
        # グリッドに揃えるか。画面の設定に従う
        self.snap = True
        self.messages = {}

    # ---- 内容

    # 端子を見つけるための印
    key_of = staticmethod(port_key)

    def show_model(self, model, locked=()):
        """内容に合わせて、ノードと線を作り直す。残るノードは使い続ける。"""
        self.model = model
        shapes = graph.nodes(model)
        places = graph.places(model, shapes)
        for id in self.node_items.keys() - shapes.keys():
            self.scene().removeItem(self.node_items.pop(id))
        first = model.project.data["startScreen"]
        for id, shape in shapes.items():
            item = self.node_items.get(id)
            if item is None:
                item = self.node_items[id] = NodeItem(self, id)
                item.show_node(shape, id == first, shape.document.data["locked"])
                self.scene().addItem(item)
            else:
                item.show_node(shape, id == first, shape.document.data["locked"])
            item.setPos(places[id][0], -places[id][1])
        self.rows = {(id, self.key_of(port)): row for id, shape in shapes.items() for row, port in enumerate(shape.ports)}
        self._containers(graph.containers(model, shapes), shapes, places)
        self._edges(model, shapes)
        for item in self.note_items:
            self.scene().removeItem(item)
        self.note_items = [NoteItem(self, index, note) for index, note in enumerate(model.view.data["notes"])]
        for item in self.note_items:
            self.scene().addItem(item)
        self.keep_chosen()
        self.fit_scene()
        self.viewport().update()

    def _containers(self, boxes, shapes, places):
        """コンテナを作り直し、折り畳んだものの中のノードを隠す。"""
        for item in self.container_items:
            self.scene().removeItem(item)
        self.container_items = [self.box_class(self, index, data, members, graph.frame(data, members, shapes, places)) for index, data, members in boxes]
        self.owners = {id: item for item in self.container_items for id in item.members}
        for item in self.container_items:
            self.scene().addItem(item)
        for id, item in self.node_items.items():
            item.setVisible(not self.hidden(id))

    def _edges(self, model, shapes):
        for item in self.edge_items:
            self.scene().removeItem(item)
        self.edge_items = []

        def add(link, tag="", lift=0):
            if link.target in shapes:
                item = EdgeItem(self, link, tag, lift)
                item.place()
                self.edge_items.append(item)
                self.scene().addItem(item)
        for id, shape in shapes.items():
            for port in shape.ports:
                for (action, target), spot in zip(port.links, port.spots):
                    add(Link(id, port_key(port), spot, action, target, None, port.start))
        counts = {}
        for screen, layout, start, action, target, spot in graph.overridden_links(model):
            port = next((port for port in shapes[layout].ports if port.start == start and not port.path), None) if layout in shapes else None
            if port is not None:
                key = layout, start
                counts[key] = counts.get(key, -1) + 1
                add(Link(layout, port_key(port), spot, action, target, screen, start), model.scenes[screen].data["name"] or screen, counts[key])

    def hidden(self, id):
        """折り畳んだコンテナの中か。"""
        return id in self.owners and self.owners[id].closed

    def shown_item(self, id):
        """シーンを示しているもの。折り畳んでいれば、コンテナとする。"""
        return self.owners[id] if self.hidden(id) else self.node_items[id]

    def container_at(self, spot):
        """図の点を含むコンテナ。"""
        return next((item for item in self.container_items if item.frame().contains(item.mapFromScene(spot))), None)

    def keep_chosen(self):
        """なくなったものの選択を外す。"""
        if all(item.index != self.chosen_container for item in self.container_items):
            self.chosen_container = None
        self.chosen_nodes &= self.node_items.keys()
        if self.chosen_port and self.chosen_port not in self.rows:
            self.chosen_port = None
        if self.chosen_link and all(item.link != self.chosen_link for item in self.edge_items):
            self.chosen_link = None
        if self.chosen_note is not None and self.chosen_note >= len(self.note_items):
            self.chosen_note = None

    def fit_scene(self):
        """端のノードも、画面の中央まで動かせる広さにする。"""
        self.setSceneRect(self.whole().adjusted(-6000, -6000, 6000, 6000))

    def whole(self):
        box = QRectF()
        for item in (*(self.shown_item(id) for id in self.node_items), *self.container_items, *self.note_items):
            box = box.united(item.mapRectToScene(item.rect() if isinstance(item, NoteItem) else item.frame()))
        return box

    def port(self, scene, key):
        row = self.rows.get((scene, key))
        return None if row is None else self.node_items[scene].shape_data.ports[row]

    def set_picture(self, id, pixmap):
        self.node_items[id].picture = pixmap
        self.node_items[id].update()

    def set_marks(self, marks, messages):
        """シーンごとの (エラー, 警告) の数と、説明。"""
        self.messages = messages
        for id, item in self.node_items.items():
            item.marks = marks.get(id, (0, 0))
        self.viewport().update()

    def visible_nodes(self):
        area = self.mapToScene(self.viewport().rect()).boundingRect()
        return [id for id, item in self.node_items.items() if item.isVisible() and area.intersects(item.mapRectToScene(item.boundingRect()))]

    # ---- 選択

    def choose(self, nodes=(), port=None, link=None, note=None, container=None):
        before = self.chosen_nodes, self.chosen_port, self.chosen_link, self.chosen_note, self.chosen_container
        self.chosen_nodes, self.chosen_port, self.chosen_link, self.chosen_note, self.chosen_container = set(nodes), port, link, note, container
        for item in self.edge_items:
            item.setZValue(NODE + 1 if item.link == link else EDGE)
        self.viewport().update()
        if before != (self.chosen_nodes, port, link, note, container):
            self.chosen.emit()

    # ---- 表示の範囲

    @property
    def zoom(self):
        return self.transform().m11()

    def zoom_to(self, zoom, point=None):
        """point（画面の点）の下にあるものを動かさずに、倍率を変える。"""
        point = point or self.viewport().rect().center()
        before = self.mapToScene(point)
        zoom = min(max(zoom, ZOOMS[0]), ZOOMS[1])
        self.setTransform(self.transform().fromScale(zoom, zoom))
        move = self.mapFromScene(before) - point
        self.scroll_by(move.x(), move.y())

    def scroll_by(self, x, y):
        self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() + int(x))
        self.verticalScrollBar().setValue(self.verticalScrollBar().value() + int(y))

    def show_all(self):
        box = self.whole().adjusted(-40, -40, 40, 40)
        room = self.viewport().size()
        if box.isValid() and not room.isEmpty():
            zoom = min(room.width() / box.width(), room.height() / box.height(), 1)
            self.zoom_to(zoom)
            self.centerOn(box.center())

    def show_scene(self, id):
        """ノードを中央に示す。小さすぎるときは、文字の読める倍率にする。"""
        if self.zoom < 0.6:
            self.zoom_to(0.8)
        self.centerOn(self.shown_item(id).sceneBoundingRect().center())

    def reveal(self, id):
        """ノードの全体が見えるように、足りない分だけ動かす。入りきらないときは、左上を示す。"""
        box = self.mapFromScene(self.shown_item(id).sceneBoundingRect()).boundingRect()
        room, moves = self.viewport().size(), []
        for low, size, whole in ((box.left(), box.width(), room.width()), (box.top(), box.height(), room.height())):
            # 動かすときは、端に付かないように、余裕があれば少し空ける
            margin = max(0, min(24, (whole - size) // 2))
            if size > whole or low < 0:
                moves.append(low - margin)
            else:
                moves.append(low + size - whole + margin if low + size > whole else 0)
        self.scroll_by(*moves)

    # ---- マウス

    def wheelEvent(self, event):
        self.zoom_to(self.zoom * 1.2 ** (event.angleDelta().y() / 120), event.position().toPoint())
        event.accept()

    def thing_at(self, point):
        """画面の点にある、最も手前のもの。"""
        spot = self.mapToScene(point)
        for item in sorted(self.node_items.values(), key=lambda item: item.id in self.chosen_nodes, reverse=True):
            if item.isVisible() and item.reach().contains(item.mapFromScene(spot)):
                return item, item.mapFromScene(spot)
        for item in self.container_items:
            if item.rim_at(item.mapFromScene(spot)):
                return item, item.mapFromScene(spot)
        grips = [item for item in self.container_items if item.grip_at(item.mapFromScene(spot))]
        for item in grips:
            if item.closed:
                return item, item.mapFromScene(spot)
        reach = QRectF(spot.x() - 1, spot.y() - 1, 2, 2)
        found = [item for item in self.edge_items if item.isVisible() and item.boundingRect().intersects(reach) and item.shape().intersects(reach)]
        if found:
            # 重なっているときは、選んでいるものの次を選べるようにする
            names = [item.link for item in found]
            index = (names.index(self.chosen_link) + 1) % len(found) if self.chosen_link in names else 0
            return found[index], spot
        for item in self.note_items[::-1]:
            if item.rect().contains(item.mapFromScene(spot)):
                return item, item.mapFromScene(spot)
        if grips:
            return grips[0], grips[0].mapFromScene(spot)
        return None, spot

    def mousePressEvent(self, event):
        point = event.position().toPoint()
        self.setFocus()
        if self.drag and self.button != event.button() and event.buttons() & self.button:
            # 1 つの操作の途中で、ほかのボタンを押しても、続ける
            return
        self.stop_drag()
        self.button = event.button()
        if event.button() == Qt.MouseButton.MiddleButton:
            self.drag = ("pan", point)
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            return
        if event.button() == Qt.MouseButton.RightButton:
            # 動かせば図の移動、動かさずに離せばメニューとする
            self.drag = ("grab", point)
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        item, spot = self.thing_at(point)
        if isinstance(item, ContainerItem) and not item.rim_at(spot) and spot.x() < FOLD and spot.y() < graph.TITLE:
            self.container_toggled.emit(item.index)
            return
        more = bool(event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier))
        self.drag = self._press(item, spot, more) or ("band", point)
        if self.drag[0] != "band":
            self.drag = (self.drag[0], point, *self.drag[1:])

    def _press(self, item, spot, more):
        """押したものを選び、続けて動かせるものを返す。"""
        if isinstance(item, NodeItem):
            found = item.port_at(spot)
            if found:
                port = item.shape_data.ports[found[0]]
                self.choose([item.id], port=(item.id, self.key_of(port)))
                if found[1] and port.fixed != "cancel":
                    return "wire", item, found[0]
            elif more:
                self.choose(self.chosen_nodes ^ {item.id})
            elif item.id not in self.chosen_nodes or self.chosen_port or self.chosen_link:
                self.choose([item.id])
            chosen = [self.node_items[id] for id in self.chosen_nodes]
            # すべてのシーンを選んでいるコンテナは、外のものも選んでいるときだけ、枠も一緒に動かす
            whole = [box for box in self.container_items if box.members and set(box.members) <= self.chosen_nodes and self.chosen_nodes - set(box.members)]
            return "nodes", item, [(node, node.pos()) for node in (*chosen, *whole)]
        if isinstance(item, EdgeItem):
            self.choose(link=item.link, port=(item.link.scene, item.link.port))
            return ("nothing",)
        if isinstance(item, ContainerItem):
            self.choose(container=item.index)
            if side := item.rim_at(spot):
                return "frame", item, side, item.mapRectToScene(item.frame())
            return "container", item, [(node, node.pos()) for node in (item, *(self.node_items[id] for id in item.members))]
        if isinstance(item, NoteItem):
            self.choose(note=item.index)
            return "size" if item.corner_at(spot) else "note", item, item.pos(), item.rect()
        if not more:
            self.choose()
        return None

    def mouseMoveEvent(self, event):
        point = event.position().toPoint()
        if self.drag is None:
            self._hover(point)
            return
        kind, start = self.drag[:2]
        if kind == "pan":
            self.scroll_by(start.x() - point.x(), start.y() - point.y())
            self.drag = ("pan", point)
            return
        if (point - start).manhattanLength() < 5 and not self.moving:
            return
        self.moving = True
        if kind == "grab":
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            self.scroll_by(start.x() - point.x(), start.y() - point.y())
            self.drag = ("grab", point)
            return
        snap = self.snap and not event.modifiers() & Qt.KeyboardModifier.AltModifier
        shift = self.mapToScene(point) - self.mapToScene(start)
        if kind in ("nodes", "container"):
            if snap:
                # つかんだノードを揃え、ほかは同じだけ動かす
                before = next(before for node, before in self.drag[3] if node is self.drag[2])
                shift = self.near_point(before + shift) - before
            for node, before in self.drag[3]:
                node.setPos(before + shift)
            names = {node.id for node, _ in self.drag[3] if isinstance(node, NodeItem)}
            for edge in self.edge_items:
                if edge.link.scene in names or edge.link.target in names:
                    edge.place()
            self.target = self._screen_under(point) if kind == "nodes" and len(names) == 1 else None
            change = self._change_at(point) if kind == "nodes" and self.target is None else None
            self.joining = next((item for item in self.container_items if change and item.index == change[1]), None)
        elif kind == "frame":
            _, _, item, side, box = self.drag
            item.set_frame(item.resized(side, box, shift, snap))
        elif kind == "wire":
            self._draw_wire(point)
        elif kind == "note":
            self.drag[2].setPos(self.near_point(self.drag[3] + shift) if snap else self.drag[3] + shift)
        elif kind == "size":
            box = self.drag[4]
            size = QPointF(box.width() + shift.x(), box.height() + shift.y())
            if snap:
                size = self.near_point(size)
            self.drag[2].setRect(QRectF(0, 0, max(40, size.x()), max(24, size.y())))
        elif kind == "band":
            if self.band is None:
                self.band = self.scene().addRect(QRectF(), QPen(theme.color("accent"), 0), QColor(72, 217, 190, 40))
                self.band.setZValue(10)
            self.band.setRect(QRectF(self.mapToScene(start), self.mapToScene(point)).normalized())
        self.viewport().update()

    @staticmethod
    def near(value):
        return round(value / graph.GRID) * graph.GRID

    def near_point(self, point):
        """最も近い、グリッドの点。"""
        return QPointF(self.near(point.x()), self.near(point.y()))

    def _change_at(self, point):
        """動かしているノードを、ここで放したときの、コンテナの出入り。(ID の並び, 番号か None)。なければ None。"""
        item, moving = self.drag[2], [node for node, _ in self.drag[3]]
        still = [box for box in self.container_items if box not in moving]
        spot = self.mapToScene(point)
        target = next((box for box in still if box.frame().contains(box.mapFromScene(spot))), None)
        own = self.owners.get(item.id)
        if target is own or target is None and own not in still:
            return None
        ids = [node.id for node in moving if isinstance(node, NodeItem)]
        # 中身ごと動くコンテナは、保つ。ただし、つかんだシーンのものは、入れた先に移す
        kept = [id for id in ids if id in self.owners and self.owners[id] in moving and self.owners[id] is not own]
        found = [id for id in ids if id not in kept and (target is not None or self.owners.get(id) is own)]
        return found, None if target is None else target.index

    def _node_under(self, point, without=()):
        spot = self.mapToScene(point)
        return next((item for item in self.node_items.values() if item.isVisible() and item.id not in without and item.frame().contains(item.mapFromScene(spot))), None)

    def _screen_under(self, point):
        """動かしているレイアウトを、使うレイアウトに加えられるスクリーン。"""
        moving = self.drag[2]
        if moving.shape_data.document.kind != "Layout":
            return None
        under = self._node_under(point, {moving.id})
        return under if under is not None and under.shape_data.document.kind == "Screen" else None

    def _open_at(self, point):
        """線を放して、新しいものを作れる所か。"""
        box = self.container_at(self.mapToScene(point))
        return box is None or not box.closed

    def _draw_wire(self, point):
        source, row = self.drag[2:]
        self.target = self._node_under(point)
        start = source.pos() + source.port_point(row)
        end = self.target.pos() + self.target.entry() if self.target else self.mapToScene(point) + QPointF(9, 0)
        if self.wire is None:
            self.wire = self.scene().addPath(QPainterPath())
            self.wire.setZValue(10)
        self.wire.setPen(QPen(self.target.color if self.target else theme.color("accent"), 3))
        self.wire.setPath(curve(start, end))

    def mouseReleaseEvent(self, event):
        point = event.position().toPoint()
        if self.drag is None or event.button() != self.button:
            return
        drag, target = self.drag, self.target
        moved = self.moving
        band = self.band.rect() if self.band else None
        change = self._change_at(point) if drag[0] == "nodes" and moved and target is None else None
        self.stop_drag()
        kind = drag[0]
        if kind == "grab" and not moved:
            item, spot = self.thing_at(point)
            self._press(item, spot, False)
            self.menu_wanted.emit(item, self.mapToScene(point))
        if not moved:
            return
        if kind in ("nodes", "container"):
            if target is not None:
                for node, before in drag[3]:
                    node.setPos(before)
                self._place_edges()
                self.layout_dropped.emit(target.id, drag[2].id)
            elif all(node.pos() == before for node, before in drag[3]):
                pass
            else:
                self.moved.emit({node.id: (node.x(), -node.y()) for node, _ in drag[3] if isinstance(node, NodeItem)}, change,
                                {box.index: (box.x() - before.x(), before.y() - box.y()) for box, before in drag[3] if isinstance(box, ContainerItem)})
        elif kind == "frame":
            box = drag[2]
            if box.mapRectToScene(box.frame()) != drag[4]:
                self.container_resized.emit(box.index, (box.x(), -box.y()), box.size)
        elif kind == "wire":
            scene, port = drag[2].id, drag[2].shape_data.ports[drag[3]]
            if target is not None:
                self.linked.emit(scene, port, target.id)
            elif self._open_at(point):
                self.dropped.emit(scene, port, self.mapToScene(point))
        elif kind in ("note", "size"):
            item = drag[2]
            self.note_moved.emit(item.index, (item.x(), -item.y()), (item.rect().width(), item.rect().height()))
        elif kind == "band" and band is not None:
            self.choose(self.chosen_nodes | {id for id, item in self.node_items.items() if item.isVisible() and band.intersects(item.mapRectToScene(item.frame()))})

    def stop_drag(self):
        """操作の途中の表示を片付ける。"""
        self.drag = self.target = self.joining = None
        self.moving = False
        for name in ("wire", "band"):
            if item := getattr(self, name):
                self.scene().removeItem(item)
                setattr(self, name, None)
        self.viewport().unsetCursor()
        self.viewport().update()

    def cancel_drag(self):
        """Esc で、操作の前の姿に戻す。"""
        if self.drag:
            if self.drag[0] in ("nodes", "container"):
                for node, before in self.drag[3]:
                    node.setPos(before)
            elif self.drag[0] == "frame":
                self.drag[2].set_frame(self.drag[4])
            elif self.drag[0] in ("note", "size"):
                self.drag[2].setPos(self.drag[3])
                self.drag[2].setRect(self.drag[4])
            self._place_edges()
            self.stop_drag()

    def _place_edges(self):
        for edge in self.edge_items:
            edge.place()

    def mouseDoubleClickEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        item, spot = self.thing_at(event.position().toPoint())
        self.stop_drag()
        if isinstance(item, NodeItem):
            self.opened.emit(item.id)
        elif isinstance(item, NoteItem):
            self.note_opened.emit(item.index)
        elif isinstance(item, ContainerItem) and not item.rim_at(spot):
            self.container_toggled.emit(item.index)

    def _hover(self, point):
        item, spot = self.thing_at(point)
        text, shape = "", None
        if isinstance(item, NodeItem):
            found = item.port_at(spot)
            if found:
                port = item.shape_data.ports[found[0]]
                text = item.port_tip(port)
                shape = Qt.CursorShape.CrossCursor if found[1] and port.fixed != "cancel" else None
            else:
                if (badge := item.badge()) and badge.contains(spot):
                    text = counted(item.marks, self.messages.get(item.id, ()))
                elif (mark := item.lock_mark()) and mark.contains(spot):
                    text = "ロックしています。右側の「ロックする」を外すまで、変更と削除ができません"
                else:
                    text = item.tip()
        elif isinstance(item, EdgeItem):
            text = item.tip()
        elif isinstance(item, ContainerItem):
            text, side = item.text(), item.rim_at(spot)
            if (badge := item.badge()) and badge.contains(spot):
                text = counted(item.marks, [found for id in item.members for found in self.messages.get(id, ())])
            if side:
                shape = (Qt.CursorShape.SizeVerCursor if not side[0] else Qt.CursorShape.SizeHorCursor if not side[1]
                         else Qt.CursorShape.SizeFDiagCursor if side[0] == side[1] else Qt.CursorShape.SizeBDiagCursor)
        elif isinstance(item, NoteItem) and item.corner_at(spot):
            shape = Qt.CursorShape.SizeFDiagCursor
        self.viewport().setCursor(shape) if shape is not None else self.viewport().unsetCursor()
        if self.viewport().toolTip() != text:
            self.viewport().setToolTip(text)

    def keyPressEvent(self, event):
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self.cancel_drag()
        elif self.drag:
            return
        elif key == Qt.Key.Key_G and event.modifiers() == Qt.KeyboardModifier.ControlModifier:
            self.group_wanted.emit()
        elif key == Qt.Key.Key_Delete:
            self.delete_wanted.emit()
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and len(self.chosen_nodes) == 1:
            self.opened.emit(next(iter(self.chosen_nodes)))
        else:
            super().keyPressEvent(event)

    def drawBackground(self, painter, rect):
        painter.fillRect(rect, theme.color("outside"))
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        color = theme.color("text")
        wide = graph.GRID * 5
        # 縮小したときに細かい線で埋まらないよう、間が狭ければ、濃い線だけにする
        for step, alpha in ((graph.GRID, 16), (wide, 30)):
            if step * self.zoom < 8:
                continue
            color.setAlpha(alpha)
            painter.setPen(QPen(color, 0))
            lines = [QLineF(x * step, rect.top(), x * step, rect.bottom()) for x in range(math.ceil(rect.left() / step), math.floor(rect.right() / step) + 1)]
            lines += [QLineF(rect.left(), y * step, rect.right(), y * step) for y in range(math.ceil(rect.top() / step), math.floor(rect.bottom() / step) + 1)]
            painter.drawLines(lines)
        painter.restore()
