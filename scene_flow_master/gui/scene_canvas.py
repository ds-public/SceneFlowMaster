"""シーン編集のキャンバス。部品を示し、選ぶ、動かす、大きさと角度を変える操作を受け付ける。

documents/05-GuiSpecification.md 第 3.2、3.4 節。点は、仮想画面の左下を原点とする。
ドラッグの間は仮の姿だけを示し、放したときに一度だけ知らせる。データは、ここでは変えない。
"""

import json
import math

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QScrollBar, QWidget

from ..application import composing
from ..application.easel import edge_point
from ..core import layout
from ..core.problem import Problem, Problems
from . import theme
from .compositor import Compositor

K, M = Qt.Key, Qt.KeyboardModifier
LOW, HIGH = 0.25, 16.0
SIDES = ((-1, -1), (0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0))
# 大きさだけを変えられる部品のつまみ
GROWING = ((1, 0), (0, -1), (1, -1))
# 画面の上での、つまみの半径と、角度のつまみまでの距離
# 仮想画面の周りの余白と、スクロールバーの太さ
MARGIN, BAR = 32, 12
GRIP, STEM = 5, 24
# 吸い付ける距離と、ドラッグとみなす距離
REACH, START = 6, 4
MIME = "application/x-sceneflowmaster-part"
ARROWS = {K.Key_Left: (-1, 0), K.Key_Right: (1, 0), K.Key_Up: (0, 1), K.Key_Down: (0, -1)}
FAINT = 0.35


def distance(a, b):
    return math.hypot(a.x() - b.x(), a.y() - b.y())


# 左下と右下に重ねるものと、端との間
EDGE = 12


class SceneCanvas(QWidget):
    # 選んだ部品の ID の一覧
    chosen_changed = Signal()
    # (部品の ID をキーとする配置, 説明, 矢印キーか)
    placed = Signal(object, str, bool)
    # (部品の ID, 向き, 移動先の (シーン, 部品) か None)
    linked = Signal(str, str, object)
    # (種類, 素材か部品の ID, 点)
    dropped = Signal(str, str, object)
    # 仮想画面の広さ
    stretched = Signal(int, int)
    menu_wanted = Signal(object, object)
    zoomed = Signal()
    told = Signal(str)

    def __init__(self, make):
        """make(文書) は、Easel を作る。文書を省くと、今の内容とする。"""
        super().__init__()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.setMinimumSize(240, 160)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.make = make
        self.easel = self.document = None
        self.front = self.back = None
        self.has_back = False
        self.zoom, self.corner, self.fitting = 1.0, QPointF(0, 0), True
        self.chosen = []
        self.drag, self.hits, self.over = None, [], None
        self.arrows, self.still = False, False
        # 変えられる範囲。None ならすべて、place なら位置だけとし、show なら何も変えられない
        self.rule = None
        # 前に押したところに重なっていた部品の ID。手前から順に並べる
        self.stack = []
        # グリッドの大きさ。1 なら、線を示さず、1 ピクセル単位とする
        self.grid = 1
        self.marked, self.message = {}, ""
        # 選んだステートだけの位置か Tween を持つ部品の ID
        self.replaced = set()
        self.moves = [], []
        # 左下と右下に重ねて示すもの
        self.corners = ()
        # 広さを変えないように、キャンバスの上に重ねる
        self.bars = [QScrollBar(way, self) for way in (Qt.Orientation.Horizontal, Qt.Orientation.Vertical)]
        for axis, bar in enumerate(self.bars):
            bar.setCursor(Qt.CursorShape.ArrowCursor)
            bar.setContextMenuPolicy(Qt.ContextMenuPolicy.PreventContextMenu)
            bar.setSingleStep(40)
            bar.hide()
            bar.valueChanged.connect(lambda value, axis=axis: self._scrolled(axis, value))

    # ---- 内容

    def show_document(self, document):
        """今の内容に替える。残っている部品だけ、選択を保つ。"""
        self.cancel()
        self.document = document
        known = set(composing.names(document))
        self.chosen = [id for id in self.chosen if id in known]
        self.redraw()

    def redraw(self, document=None):
        """描き直す。document は、ドラッグの間の仮の内容。"""
        try:
            easel = self.make(document or self.document)
            if self.easel is None or easel.painter is not self.easel.painter:
                self.front, self.back = Compositor(easel.painter.smooth), Compositor(easel.painter.smooth)
            self.front.draw(easel.sheet, easel.items())
            self.has_back = bool(easel.behind)
            if self.has_back:
                self.back.draw(easel.area, easel.behind_items())
            self.easel, self.message = easel, ""
            self.moves = easel.moves() if self.arrows else ([], [])
        except (Problem, Problems) as exc:
            # 素材がないなど。配置だけは示す
            found = exc.items[0] if isinstance(exc, Problems) else exc
            self.message = f"描けません。{found.message}"
        # ドラッグの途中で倍率が変わると、動かした量が分からなくなる
        if not self.drag:
            self.fit() if self.fitting else self.settle()
        self.update()

    def node(self, id):
        """部品の配置。"""
        if self.easel is None:
            return None
        return next((node for node in self.easel.stage.walk() if node.direct and node.element["id"] == id), None)

    def nodes(self):
        return [node for id in self.chosen if (node := self.node(id))]

    def targets(self):
        """つまみと矢印キーで変えるもの。"""
        return self.nodes()

    def choose(self, ids):
        ids = list(dict.fromkeys(ids))
        if ids != self.chosen:
            self.chosen = ids
            self.chosen_changed.emit()
        self.update()

    # ---- 倍率と位置

    @property
    def scale(self):
        """仮想画面の 1 ピクセルの、部品の上での大きさ。"""
        return self.zoom / self.devicePixelRatioF()

    def fit(self):
        """全体が収まる倍率にする。"""
        if self.easel is None:
            return
        self.fitting = True
        width, height = self.easel.sheet
        ratio, margin = self.devicePixelRatioF(), MARGIN
        zoom = min((self.width() - margin * 2) * ratio / width, (self.height() - margin * 2) * ratio / height)
        # 1 倍より大きいときは、画素がそのまま見える整数倍にする
        self.zoom = min(HIGH, max(LOW, math.floor(zoom) if zoom >= 1 else zoom))
        self.center()
        self.zoomed.emit()

    def center(self):
        width, height = (value * self.scale for value in self.easel.area)
        ratio = self.devicePixelRatioF()
        self.corner = QPointF(round((self.width() - width) / 2 * ratio) / ratio, round((self.height() - height) / 2 * ratio) / ratio)
        self.settle()

    def settle(self):
        """収まらない向きだけスクロールバーを示し、余白より外へは動かないようにする。収まる向きは、中央に置く。"""
        if self.easel is None:
            return
        whole, ratio = (self.width(), self.height()), self.devicePixelRatioF()
        needs = [value * self.scale + MARGIN * 2 for value in self.easel.sheet]
        # 仮想画面の外にも描くときは、その分も含む範囲の左上で決める
        edges = [value * self.scale for value in self.easel.edge]
        across = needs[0] > whole[0] + 1
        down = needs[1] > whole[1] - BAR * across + 1
        across = needs[0] > whole[0] - BAR * down + 1
        down = needs[1] > whole[1] - BAR * across + 1
        rooms = whole[0] - BAR * down, whole[1] - BAR * across
        found = []
        for bar, shown, room, need, edge, now in zip(self.bars, (across, down), rooms, needs, edges, (self.corner.x(), self.corner.y())):
            now = min(MARGIN, max(room - need + MARGIN, now - edge)) if shown else (room - need) / 2 + MARGIN
            found.append(round((now + edge) * ratio) / ratio)
            bar.blockSignals(True)
            bar.setRange(0, math.ceil(need - room) if shown else 0)
            bar.setPageStep(room)
            bar.setValue(round(MARGIN - now))
            bar.blockSignals(False)
            bar.setVisible(shown)
        self.bars[0].setGeometry(0, whole[1] - BAR, rooms[0], BAR)
        self.bars[1].setGeometry(whole[0] - BAR, 0, BAR, rooms[1])
        self.corner = QPointF(*found)
        for right, widget in enumerate(self.corners):
            widget.adjustSize()
            widget.move(round(rooms[0]) - EDGE - widget.width() if right else EDGE, round(rooms[1]) - EDGE - widget.height())
        self.update()

    @property
    def scrollable(self):
        return any(not bar.isHidden() for bar in self.bars)

    def _scrolled(self, axis, value):
        """スクロールバーで動かした。"""
        place = [self.corner.x(), self.corner.y()]
        place[axis] = MARGIN - value + self.easel.edge[axis] * self.scale
        self._go(QPointF(*place))

    def _go(self, corner):
        """見える範囲を動かす。動かせなければ、何もしない。"""
        if self.scrollable:
            self.corner, self.fitting = corner, False
            self.settle()

    def zoom_to(self, zoom, spot=None):
        """spot の下の点を動かさずに、倍率を変える。"""
        if self.easel is None:
            return
        spot = spot or QPointF(self.width() / 2, self.height() / 2)
        before = self.scale
        self.zoom, self.fitting = min(HIGH, max(LOW, zoom)), False
        share, ratio = self.scale / before, self.devicePixelRatioF()
        moved = spot - (spot - self.corner) * share
        self.corner = QPointF(round(moved.x() * ratio) / ratio, round(moved.y() * ratio) / ratio)
        self.settle()
        self.zoomed.emit()

    def to_view(self, point):
        return QPointF(self.corner.x() + point[0] * self.scale, self.corner.y() + (self.easel.area[1] - point[1]) * self.scale)

    def to_scene(self, spot):
        return (spot.x() - self.corner.x()) / self.scale, self.easel.area[1] - (spot.y() - self.corner.y()) / self.scale

    def frame(self):
        width, height = self.easel.area
        return QRectF(self.corner.x(), self.corner.y(), width * self.scale, height * self.scale)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit() if self.fitting else self.settle()

    # ---- 当たり判定

    def at(self, spot):
        """押したところの、最も手前の部品。"""
        return next(iter(self.all_at(spot)), None)

    def all_at(self, spot):
        """押したところにある部品。手前から順に並べる。"""
        if self.easel is None:
            return []
        point = self.to_scene(spot)
        shown = [node for node in self.easel.stage.walk() if node.direct and self.visible(node) and composing.contains(node, point)]
        return shown[::-1]

    def next_pick(self, stack):
        """押したところで選ぶ部品。同じ重なりを続けて押すと 1 つずつ奥へ進み、最も奥の次は、手前に戻る。"""
        if stack and stack == self.stack and len(self.chosen) == 1 and self.chosen[0] in stack:
            return stack[(stack.index(self.chosen[0]) + 1) % len(stack)]
        return stack[0] if stack else None

    def visible(self, node):
        if composing.veiled(node, self.easel.veiled):
            return False
        while node is not None:
            if not node.element["visible"]:
                return False
            node = node.parent
        return True

    def grips(self):
        """選んだ 1 つの部品のつまみ。(種類, 向き, 位置) の一覧とする。"""
        targets = self.targets()
        if len(targets) != 1 or self.still or self.arrows or self.rule:
            return []
        node = targets[0]
        if composing.locked(self.easel.stage, node):
            return []
        growing = node.arranged or composing.is_root(self.easel.stage, node)
        found = [("size", side, self.to_view(layout.apply(node.matrix, [(way + 1) / 2 * size for way, size in zip(side, node.size)])))
                 for side in (GROWING if growing else SIDES)]
        if not growing:
            top = next(spot for _, side, spot in found if side == (0, 1))
            bottom = next(spot for _, side, spot in found if side == (0, -1))
            length = distance(top, bottom)
            way = QPointF(0, -1) if length < 1 else (top - bottom) / length
            found.insert(0, ("turn", None, top + way * STEM))
        return found

    def grip_at(self, spot):
        return next((grip for grip in self.grips() if distance(grip[2], spot) <= GRIP + 3), None)

    def edges(self):
        """広さを変えられるときの、仮想画面の端のつまみ。"""
        if self.document is None or self.document.kind == "Prefab" or self.easel.model.project.data["resolution"]["mode"] != "Variable":
            return []
        frame = self.frame()
        return [((1, 0), QPointF(frame.right() + 10, frame.center().y())), ((0, 1), QPointF(frame.center().x(), frame.bottom() + 10)),
                ((1, 1), QPointF(frame.right() + 10, frame.bottom() + 10))]

    def edge_at(self, spot):
        return next((edge for edge in self.edges() if distance(edge[1], spot) <= GRIP + 4), None)

    def dots(self):
        """移動先を指定するための、部品の辺の丸。(部品の ID, 向き, 位置)"""
        if self.rule:
            return []
        found = {}
        for now in self.moves[0]:
            id = self._holder(now)
            if now.scene == self.document.id and id not in found:
                node = self.node(id)
                found[id] = layout.bounds(node.matrix, node.size) if node else now.box
        return [(id, direction, self.to_view(edge_point(box, direction))) for id, box in found.items() for direction in ("Up", "Down", "Left", "Right")]

    @staticmethod
    def _holder(spot):
        node = spot.node
        while not node.direct:
            node = node.parent
        return node.element["id"]

    def spot_at(self, place):
        """カーソルを合わせられる部品のうち、押したところにあるもの。"""
        point = self.to_scene(place)
        return next((spot for spot in self.moves[0][::-1] if spot.box[0] <= point[0] <= spot.box[2] and spot.box[1] <= point[1] <= spot.box[3]), None)

    # ---- マウス

    def mousePressEvent(self, event):
        self.setFocus()
        spot = event.position()
        if self.easel is None or self.drag:
            return
        if event.button() == Qt.MouseButton.MiddleButton:
            self.drag = dict(kind="pan", start=spot, corner=self.corner)
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            return
        if event.button() == Qt.MouseButton.RightButton:
            # 動かせばスクロール、動かさずに離せばメニューとする
            self.drag = dict(kind="grab", start=spot, corner=self.corner, began=False)
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        drag = dict(start=spot, began=False, kind=None)
        if edge := self.edge_at(spot):
            self.drag = drag | dict(kind="edge", side=edge[0], area=self.easel.area, began=True)
            return
        if self.arrows:
            dot = next((dot for dot in self.dots() if distance(dot[2], spot) <= GRIP + 3), None)
            if dot:
                self.choose([dot[0]])
                self.drag = drag | dict(kind="link", id=dot[0], side=dot[1], now=spot)
                return
        if grip := self.grip_at(spot):
            self.drag = drag | dict(kind=grip[0], side=grip[1], node=self.targets()[0], began=True)
            return
        self._press_part(spot, event.modifiers(), drag)

    def _press_part(self, spot, keys, drag):
        """部品か、何もないところを押した。"""
        found, point = self.all_at(spot), self.to_scene(spot)
        node, stack = next(iter(found), None), [item.element["id"] for item in found]
        if keys & (M.ShiftModifier | M.ControlModifier):
            self.stack = []
            if node:
                id = node.element["id"]
                self.choose([item for item in self.chosen if item != id] if id in self.chosen else [*self.chosen, id])
            self.drag = drag | dict(kind="band", more=list(self.chosen), now=spot) if node is None else None
            return
        pick = self.next_pick(stack)
        inside = [found for found in self.nodes() if composing.contains(found, point)]
        if node and not inside:
            self.choose([node.element["id"]])
        elif node is None:
            self.choose([])
        nodes = composing.outermost(self.nodes())
        if node and nodes and not self.still and not self.arrows and self.rule != "show" and all(composing.movable(self.easel.stage, found) for found in nodes):
            # 動かさずに放したら、押したところに重なる部品を選び直す
            boxes = [layout.bounds(found.matrix, found.size) for found in nodes]
            box = min(box[0] for box in boxes), min(box[1] for box in boxes), max(box[2] for box in boxes), max(box[3] for box in boxes)
            self.drag = drag | dict(kind="move", nodes=nodes, box=box, lines=composing.lines(self.easel.stage, nodes, self.easel.veiled), pick=pick, stack=stack)
        else:
            self.drag = drag | dict(kind="band", more=[], now=spot, pick=pick, stack=stack)

    def mouseMoveEvent(self, event):
        spot = event.position()
        if self.easel is None:
            return
        if self.drag is None:
            self._hover(spot)
            return
        drag = self.drag
        if drag["kind"] == "pan":
            self._go(drag["corner"] + spot - drag["start"])
            return
        if drag["kind"] == "grab":
            if drag["began"] or distance(spot, drag["start"]) >= START:
                drag["began"] = True
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
                self._go(drag["corner"] + spot - drag["start"])
            return
        if not drag["began"]:
            if distance(spot, drag["start"]) < START:
                return
            drag["began"] = True
            if drag["kind"] == "band":
                drag["pick"] = None
        drag["now"] = spot
        self._drag(spot, event.modifiers())

    def _hover(self, spot):
        edge, grip = self.edge_at(spot), self.grip_at(spot)
        side = edge[0] if edge else grip[1] if grip else None
        shape = Qt.CursorShape.ArrowCursor
        if edge:
            shape = {(1, 0): Qt.CursorShape.SizeHorCursor, (0, 1): Qt.CursorShape.SizeVerCursor}.get(side, Qt.CursorShape.SizeFDiagCursor)
        elif grip and side is None:
            shape = Qt.CursorShape.CrossCursor if grip[0] == "turn" else Qt.CursorShape.SizeAllCursor
        elif grip:
            shape = Qt.CursorShape.SizeHorCursor if side[1] == 0 else Qt.CursorShape.SizeVerCursor if side[0] == 0 else \
                Qt.CursorShape.SizeBDiagCursor if side[0] == side[1] else Qt.CursorShape.SizeFDiagCursor
        elif self.arrows and any(distance(dot[2], spot) <= GRIP + 3 for dot in self.dots()):
            shape = Qt.CursorShape.CrossCursor
        self.setCursor(shape)

    def _drag(self, spot, keys):
        """ドラッグの途中の姿を示す。"""
        drag, stage = self.drag, self.easel.stage
        free, keep = bool(keys & M.AltModifier), bool(keys & M.ShiftModifier)
        dx, dy = (spot.x() - drag["start"].x()) / self.scale, -(spot.y() - drag["start"].y()) / self.scale
        reach, grid = 0 if free else REACH / self.scale, (1, 1) if free else (self.grid, self.grid)
        kind, self.hits = drag["kind"], []
        if kind in ("band", "link"):
            self.update()
            return
        if kind == "edge":
            self.stretched.emit(*(round(size + way * move) for size, way, move in zip(drag["area"], drag["side"], (dx, -dy))))
            return
        try:
            if kind == "move":
                (dx, dy), self.hits = composing.snapped(drag["box"], (dx, dy), ([], []) if free else drag["lines"], grid, reach)
                rects = composing.moved(stage, drag["nodes"], dx, dy)
                text = f"X {dx:+g}　Y {dy:+g}"
            elif kind == "size":
                rects, text = self._sizing(drag, dx, dy, free, keep, grid, reach)
            else:
                rects = composing.turned(stage, drag["node"], self.to_scene(drag["start"]), self.to_scene(spot), 15 if keep else 0)
                text = f"{rects[drag['node'].key]['rotation']}°"
        except Problem as exc:
            self.told.emit(exc.message)
            return
        drag["rects"] = rects
        self.redraw_with(rects)
        self.told.emit(text)

    def _sizing(self, drag, dx, dy, free, keep, grid, reach):
        """大きさを変える途中。回転も拡大もしていなければ、動かす端を線とグリッドに揃える。"""
        node, side = drag["node"], drag["side"]
        stage = self.easel.stage
        if layout.plain(node.matrix) and not (keep and all(side)):
            spots = drag.setdefault("lines", ([], []) if node.arranged else composing.lines(stage, [node], self.easel.veiled))
            ends = [() if way == 0 else (2,) if way > 0 else (0,) for way in side]
            (dx, dy), self.hits = composing.snapped(layout.bounds(node.matrix, node.size), (dx, dy), ([], []) if free else spots, grid, reach, ends)
        rects = composing.resized(stage, node, side, dx, dy, keep)
        size = [float(new) - float(old) + now for new, old, now in zip(rects[node.key]["sizeDelta"], node.element["rect"]["sizeDelta"], node.size)]
        return rects, f"{size[0]:g} × {size[1]:g}"

    def redraw_with(self, rects):
        """仮の配置で示す。元の配置は、ドラッグの計算に使い続ける。"""
        kept = self.easel
        self.redraw(composing.replaced(self.document, rects))
        self.preview, self.easel = self.easel, kept
        if self.document.kind == "Prefab":
            # 根の大きさが変わると、広さも変わる
            self.easel.area = self.preview.area

    def shown_node(self, node):
        """ドラッグの途中なら、仮の配置の部品。"""
        if self.drag and self.drag.get("rects"):
            return next((found for found in self.preview.stage.walk() if found.key == node.key), node)
        return node

    def mouseReleaseEvent(self, event):
        drag = self.drag
        if drag is None or event.button() != dict(pan=Qt.MouseButton.MiddleButton, grab=Qt.MouseButton.RightButton).get(drag["kind"], Qt.MouseButton.LeftButton):
            return
        self.drag, self.hits = None, []
        kind = drag["kind"]
        if kind not in ("pan", "grab"):
            self.stack = [] if drag["began"] else drag.get("stack", [])
        self.unsetCursor()
        if kind == "pan":
            return
        if kind == "grab":
            if not drag["began"]:
                self._open_menu(event)
            return
        if kind == "band":
            self._finish_band(drag)
        elif kind == "link":
            if drag["began"]:
                spot = self.spot_at(event.position())
                target = spot and (spot.scene, self._holder(spot))
                if target != (self.document.id, drag["id"]):
                    self.linked.emit(drag["id"], drag["side"], target)
        elif not drag["began"]:
            if drag.get("pick"):
                self.choose([drag["pick"]])
        elif drag.get("rects"):
            word = dict(move="動かす", size="大きさを変える", turn="角度を変える")[kind]
            names = "、".join(str(id) for id in drag["rects"])
            self.placed.emit(drag["rects"], f"{names} を{word}" if kind == "move" else f"{names} の{word}", False)
        elif kind == "edge" and self.fitting:
            self.fit()
        self.told.emit("")
        # ドラッグの間に、広さが変わったことがある
        self.settle()

    def _open_menu(self, event):
        """右クリック。押した部品を選んでから、メニューを求める。"""
        node = self.at(event.position())
        if node and node.element["id"] not in self.chosen:
            self.choose([node.element["id"]])
        self.menu_wanted.emit(self.to_scene(event.position()), event.globalPosition().toPoint())

    def _finish_band(self, drag):
        if not drag["began"]:
            if drag.get("pick"):
                self.choose([drag["pick"]])
            return
        a, b = self.to_scene(drag["start"]), self.to_scene(drag["now"])
        left, right, bottom, top = min(a[0], b[0]), max(a[0], b[0]), min(a[1], b[1]), max(a[1], b[1])
        found = []
        for node in self.easel.stage.walk():
            if node.direct and self.visible(node) and node.parent not in found and not node.element["locked"]:
                box = layout.bounds(node.matrix, node.size)
                if left <= box[0] and box[2] <= right and bottom <= box[1] and box[3] <= top:
                    found.append(node)
        self.choose([*drag["more"], *(node.element["id"] for node in found)])

    def cancel(self):
        """ドラッグをやめ、元の姿に戻す。やめたら True。"""
        drag, self.drag, self.hits = self.drag, None, []
        if drag is None:
            return False
        self.unsetCursor()
        if drag["kind"] == "edge":
            self.stretched.emit(*drag["area"])
        elif drag.get("rects"):
            self.redraw()
        self.told.emit("")
        self.update()
        return True

    def wheelEvent(self, event):
        steps = event.angleDelta().y() / 120
        if steps and self.easel:
            zoom = self.zoom * 1.25 ** steps
            # 等倍と整数倍を通り過ぎない
            for stop in (1, 2, 3, 4, 6, 8, 12, 16):
                if min(self.zoom, zoom) < stop - 1e-6 and stop + 1e-6 < max(self.zoom, zoom):
                    zoom = stop
                    break
            self.zoom_to(zoom, event.position())
        event.accept()

    # ---- キー

    def keyPressEvent(self, event):
        if event.key() == K.Key_Escape and self.cancel():
            return
        if event.key() in ARROWS and self.easel and not self.drag:
            self.nudge(ARROWS[event.key()], bool(event.modifiers() & M.ShiftModifier))
            return
        # ほかのキーは、画面の側で受け付ける
        event.ignore()

    def nudge(self, way, far):
        """矢印キー。1 ピクセルか、グリッド 1 つ分だけ動かす。"""
        nodes = composing.outermost(self.targets())
        if not nodes or self.still or self.rule == "show":
            return
        stuck = next((node for node in nodes if not composing.movable(self.easel.stage, node)), None)
        if stuck:
            self.told.emit(self.why(stuck))
            return
        step = (self.grid if self.grid > 1 else 10) if far else 1
        try:
            rects = composing.moved(self.easel.stage, nodes, way[0] * step, way[1] * step)
        except Problem as exc:
            self.told.emit(exc.message)
            return
        self.placed.emit(rects, f"{'、'.join(str(node.key or 'トーストの範囲') for node in nodes)} を動かす", True)

    def why(self, node):
        """動かせない理由。"""
        if composing.locked(self.easel.stage, node):
            return f"{node.key} は、ロックしているため動かせません"
        return f"{node.key} の位置は、親が自動で整列しています" if node.arranged else "プレハブの根は、動かせません"

    # ---- 一覧からのドラッグ

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat(MIME) and self.easel and not self.still and not self.rule:
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        kind, _ = json.loads(bytes(event.mimeData().data(MIME)))
        self.over = composing.holder_at(self.easel.stage, self.to_scene(event.position()), kind, self.easel.veiled)
        event.acceptProposedAction()
        self.update()

    def dragLeaveEvent(self, event):
        self.over = None
        self.update()

    def dropEvent(self, event):
        self.over = None
        kind, source = json.loads(bytes(event.mimeData().data(MIME)))
        event.acceptProposedAction()
        self.update()
        self.setFocus()
        self.dropped.emit(kind, source or "", self.to_scene(event.position()))

    # ---- 描く

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), theme.color("outside"))
        if self.easel is None:
            painter.setPen(theme.color("message"))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.message)
            return
        frame = self.frame()
        if self.document.kind != "Screen":
            self._checks(painter, frame)
        rough = abs(self.zoom - round(self.zoom)) < 1e-6 or self.zoom > 1 and not self.easel.painter.smooth
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, not rough)
        if self.has_back and self.back.frame:
            painter.setOpacity(FAINT)
            painter.drawImage(frame, self.back.frame)
            painter.setOpacity(1)
        if self.front.frame:
            across, down = (value * self.scale for value in self.easel.edge)
            painter.drawImage(frame.adjusted(-across, -down, across, down), self.front.frame)
        if self.grid > 1:
            self._grid(painter, frame)
        painter.setPen(QPen(theme.color("splitter"), 1))
        painter.drawRect(frame)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._overlay(painter)
        if not any(bar.isHidden() for bar in self.bars):
            # スクロールバーの間の角
            painter.fillRect(self.width() - BAR, self.height() - BAR, BAR, BAR, theme.color("track"))
        if self.message:
            box = QRectF(0, 0, self.width(), 26)
            painter.fillRect(box, QColor(0, 0, 0, 190))
            painter.setPen(QColor("white"))
            painter.drawText(box, Qt.AlignmentFlag.AlignCenter, self.message)

    @staticmethod
    def _checks(painter, frame):
        """透けるところを示す市松模様。"""
        painter.fillRect(frame, QColor("#6A6F76"))
        painter.save()
        painter.setBrushOrigin(frame.topLeft())
        painter.fillRect(frame, Qt.BrushStyle.Dense6Pattern)
        painter.restore()

    def _grid(self, painter, frame):
        step = self.grid * self.scale
        if step < 4:
            return
        painter.setPen(QPen(QColor(128, 128, 128, 70), 0))
        for index in range(1, math.ceil(frame.width() / step)):
            x = frame.left() + index * step
            painter.drawLine(QPointF(x, frame.top()), QPointF(x, frame.bottom()))
        for index in range(1, math.ceil(frame.height() / step)):
            y = frame.bottom() - index * step
            painter.drawLine(QPointF(frame.left(), y), QPointF(frame.right(), y))

    def outline(self, node):
        return QPolygonF([self.to_view(point) for point in layout.corners(node.matrix, node.size)])

    def _overlay(self, painter):
        accent, chosen = theme.color("accent"), theme.color("chosen")
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for hidden in self.marked:
            node = self.node(hidden)
            if node and self.visible(node):
                self._mark(painter, self.to_view(layout.corners(node.matrix, node.size)[3]), self.marked[hidden])
        for id in self.replaced:
            node = self.node(id)
            if node and self.visible(node):
                self._diamond(painter, self.to_view(layout.corners(self.shown_node(node).matrix, node.size)[2]))
        if self.arrows:
            self._arrows(painter)
        if self.over:
            painter.setPen(QPen(accent, 2))
            painter.drawPolygon(self.outline(self.over))
        targets = self.targets()
        for node in targets:
            shown = self.shown_node(node)
            style = Qt.PenStyle.SolidLine if self.visible(node) else Qt.PenStyle.DashLine
            painter.setPen(QPen(theme.color("weak") if composing.locked(self.easel.stage, node) else chosen, 2, style))
            painter.drawPolygon(self.outline(shown))
        if len(targets) == 1 and not self.still and not self.arrows:
            self._anchors(painter, self.shown_node(targets[0]))
        if not self.drag:
            self._handles(painter)
        for axis, value in self.hits:
            painter.setPen(QPen(QColor("#FF4FA0"), 1))
            frame = self.frame()
            if axis == 0:
                x = self.to_view((value, 0)).x()
                painter.drawLine(QPointF(x, frame.top() - 12), QPointF(x, frame.bottom() + 12))
            else:
                y = self.to_view((0, value)).y()
                painter.drawLine(QPointF(frame.left() - 12, y), QPointF(frame.right() + 12, y))
        if self.drag and self.drag["kind"] == "band" and self.drag["began"]:
            painter.setPen(QPen(accent, 1, Qt.PenStyle.DashLine))
            painter.drawRect(QRectF(self.drag["start"], self.drag["now"]).normalized())

    @staticmethod
    def _mark(painter, spot, level):
        """検証の問題がある部品の印。"""
        path = QPainterPath()
        path.addPolygon(QPolygonF([spot + QPointF(1, 1), spot + QPointF(13, 1), spot + QPointF(1, 13)]))
        painter.fillPath(path, QColor("#E5484D") if level == "error" else QColor("#FFB454"))

    @staticmethod
    def _diamond(painter, spot):
        """選んだステートだけの位置か Tween を持つ部品の印。"""
        painter.setPen(QPen(QColor("#20262E"), 1))
        painter.setBrush(theme.color("accent"))
        painter.drawPolygon(QPolygonF([spot + QPointF(*way) for way in ((-7, -6), (-1, 0), (-7, 6), (-13, 0))]))
        painter.setBrush(Qt.BrushStyle.NoBrush)

    def _handles(self, painter):
        chosen = theme.color("chosen")
        grips = self.grips()
        for kind, side, spot in grips:
            painter.setPen(QPen(chosen, 1))
            painter.setBrush(QColor("#20262E"))
            if kind == "size":
                painter.drawRect(QRectF(spot.x() - GRIP + 1, spot.y() - GRIP + 1, GRIP * 2 - 2, GRIP * 2 - 2))
            else:
                top = next(item[2] for item in grips if item[1] == (0, 1))
                painter.drawLine(top, spot)
                painter.drawEllipse(spot, GRIP, GRIP)
        painter.setPen(QPen(theme.color("accent"), 1))
        painter.setBrush(theme.color("button"))
        for _, spot in self.edges():
            painter.drawRect(QRectF(spot.x() - GRIP, spot.y() - GRIP, GRIP * 2, GRIP * 2))
        painter.setBrush(Qt.BrushStyle.NoBrush)

    def _anchors(self, painter, node):
        """アンカーの範囲の四隅と、ピボット。"""
        rect = node.element["rect"]
        painter.setPen(QPen(QColor("#20262E"), 1))
        if not node.arranged and not composing.is_root(self.easel.stage, node):
            matrix, area = node.parent.inner if node.parent else (self.easel.stage.matrix, self.easel.stage.area)
            low, high = ([float(share) * size for share, size in zip(rect[name], area)] for name in ("anchorMin", "anchorMax"))
            painter.setBrush(QColor("#5AB4FF"))
            for x, y, across, down in ((low[0], low[1], -1, 1), (high[0], low[1], 1, 1), (high[0], high[1], 1, -1), (low[0], high[1], -1, -1)):
                spot = self.to_view(layout.apply(matrix, (x, y)))
                painter.drawPolygon(QPolygonF([spot, spot + QPointF(across * 10, down * 4), spot + QPointF(across * 4, down * 10)]))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        center = self.to_view(composing.pivot_of(node))
        for color, width in ((QColor("#20262E"), 4), (QColor("#5AB4FF"), 2)):
            painter.setPen(QPen(color, width))
            painter.drawEllipse(center, 4, 4)

    def _arrows(self, painter):
        """カーソルの移動先。指定したものは濃く、自動で決まるものは薄く示す。"""
        accent = theme.color("chosen")
        chosen = set(self.chosen)
        for now, direction, target, fixed in sorted(self.moves[1], key=lambda item: item[3]):
            color = QColor(accent)
            if not fixed:
                color.setAlpha(170 if self._holder(now) in chosen else 70)
            start = self.to_view(edge_point(now.box, direction))
            painter.setPen(QPen(color, 2.5 if fixed else 1.5))
            if target is None:
                way = dict(Right=(8, 0), Left=(-8, 0), Up=(0, -8), Down=(0, 8))[direction]
                spot = start + QPointF(*way)
                painter.drawLine(spot - QPointF(5, 5), spot + QPointF(5, 5))
                painter.drawLine(spot - QPointF(5, -5), spot + QPointF(5, -5))
                continue
            opposite = dict(Right="Left", Left="Right", Up="Down", Down="Up")[direction]
            self._arrow(painter, start, self.to_view(edge_point(target.box, opposite)), direction, opposite, color)
        painter.setPen(QPen(QColor("#20262E"), 1))
        painter.setBrush(accent)
        for id, _, spot in self.dots():
            painter.drawEllipse(spot, GRIP - 1, GRIP - 1)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if self.drag and self.drag["kind"] == "link" and self.drag["began"]:
            painter.setPen(QPen(theme.color("accent"), 2.5))
            painter.drawLine(self.drag["start"], self.drag["now"])
            if spot := self.spot_at(self.drag["now"]):
                left, bottom, right, top = spot.box
                painter.drawRect(QRectF(self.to_view((left, top)), self.to_view((right, bottom))))

    @staticmethod
    def _arrow(painter, start, end, out, into, color):
        ways = dict(Right=QPointF(1, 0), Left=QPointF(-1, 0), Up=QPointF(0, -1), Down=QPointF(0, 1))
        bend = min(60.0, max(12.0, distance(start, end) / 2))
        path = QPainterPath(start)
        path.cubicTo(start + ways[out] * bend, end + ways[into] * bend, end)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)
        back, side = ways[into] * 8, QPointF(ways[into].y(), ways[into].x()) * 4
        painter.setBrush(color)
        painter.drawPolygon(QPolygonF([end, end + back + side, end + back - side]))
        painter.setBrush(Qt.BrushStyle.NoBrush)


def palette_data(kind, source=None):
    return json.dumps([kind, source]).encode()
