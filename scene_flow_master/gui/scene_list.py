"""シーンの一覧。種類ごとに分けて折り畳み、同じ種類の中だけで、ドラッグで並べ替える。"""

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QAbstractItemView, QTreeWidget, QTreeWidgetItem

from ..adapters import settings
from ..core.model import ordered
from . import theme
from .widgets import LABELS, scene_name

ROLE = Qt.ItemDataRole.UserRole
ICON = 16
# 画面の枠の中の、その種類が占める範囲。スクリーンは、枠との間を空けて、画面に見えるようにする
AREAS = dict(Screen=(3.6, 4.6, 8.8, 6.8), Layout=(1, 10.5, 14, 3.5), Dialog=(4, 5, 8, 6))


def _icon(draw):
    icon = QIcon()
    for ratio in (1, 2, 3):
        image = QPixmap(ICON * ratio, ICON * ratio)
        image.setDevicePixelRatio(ratio)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        draw(painter)
        painter.end()
        # 選んだ行でも、色を変えない
        for mode in (QIcon.Mode.Normal, QIcon.Mode.Selected):
            icon.addPixmap(image, mode)
    return icon


def kind_icon(kind):
    """種類を表す印。フロー編集のノードと同じ形にする。"""
    def draw(painter):
        color = theme.color(kind.lower())
        painter.setPen(QPen(color, 1.2))
        painter.drawRect(QRectF(1, 2, 14, 12))
        painter.fillRect(QRectF(*AREAS[kind]), color)
    return _icon(draw)


def draw_start(painter):
    """開始スクリーンの印。16 × 16 の範囲に、丸の中の再生の三角を描く。"""
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#E5484D"))
    painter.drawEllipse(QRectF(0.5, 0.5, 15, 15))
    painter.setBrush(QColor("#FFFFFF"))
    painter.drawPolygon(QPolygonF([QPointF(6, 4.2), QPointF(12.2, 8), QPointF(6, 11.8)]))


def start_icon():
    return _icon(draw_start)


def about(document, first):
    """マウスを重ねたときの説明。"""
    return "\n".join(filter(None, (f"ID: {document.id}", document.data["memo"], "開始スクリーンです" if first else "")))


class SceneList(QTreeWidget):
    # 選んだシーン、開くシーン、(動かすシーン, 同じ種類の中の番号)
    picked = Signal(str)
    opened = Signal(str)
    moved = Signal(str, int)

    def __init__(self):
        super().__init__(headerHidden=True, toolTip="押すと、そのノードへ移ります。ダブルクリックすると、シーンを開きます。ドラッグで、同じ種類の中の順を変えられます")
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setIndentation(14)
        # 行の単位で動かすと、あふれが少ないとき、つまみを大きく引くまで動かない
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.groups, self.rows, self.model_ = {}, {}, None
        self.words = []
        # 畳んだ種類。探している間に開いたものは、覚えない
        self.shut = settings.shut_groups(LABELS)
        for kind, label in LABELS.items():
            group = self.groups[kind] = QTreeWidgetItem(self, [label])
            group.setToolTip(0, f"{label}の一覧です。左の印か、ダブルクリックで折り畳めます")
            group.setFlags(Qt.ItemFlag.ItemIsEnabled)
            font = group.font(0)
            font.setBold(True)
            group.setFont(0, font)
            group.setExpanded(kind not in self.shut)
        self.currentItemChanged.connect(lambda *_: self._pick())
        self.itemClicked.connect(lambda *_: self._pick())
        self.itemActivated.connect(lambda item: (id := item.data(0, ROLE)) and self.opened.emit(id))
        self.itemCollapsed.connect(lambda item: self._fold(item, True))
        self.itemExpanded.connect(lambda item: self._fold(item, False))

    def _pick(self):
        if id := self.current():
            self.picked.emit(id)

    def _fold(self, item, shut):
        kind = next((kind for kind, group in self.groups.items() if group is item), None)
        if kind and not self.words:
            (self.shut.add if shut else self.shut.discard)(kind)
            settings.save(sceneGroupsShut=sorted(self.shut))

    # ---- 内容

    def show_model(self, model):
        before, place = self.current(), self.verticalScrollBar().value()
        first = model.project.data["startScreen"]
        blocked = self.blockSignals(True)
        self.model_, self.rows = model, {}
        for kind, group in self.groups.items():
            group.takeChildren()
            group.setIcon(0, kind_icon(kind))
            group.setForeground(0, theme.color(kind.lower()))
            for document in ordered(model, kind):
                row = self.rows[document.id] = QTreeWidgetItem(group, [scene_name(document)])
                row.setData(0, ROLE, document.id)
                row.setToolTip(0, about(document, document.id == first))
                if document.id == first:
                    row.setIcon(0, start_icon())
                row.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsDragEnabled)
        self.blockSignals(blocked)
        self.search(" ".join(self.words))
        self.show_current(before)
        self.verticalScrollBar().setValue(place)

    def current(self):
        """選んでいるシーン。"""
        item = self.currentItem()
        return item.data(0, ROLE) if item else None

    def show_current(self, id):
        """知らせずに選ぶ。畳んだ中にあっても、開かない。"""
        blocked = self.blockSignals(True)
        row = self.rows.get(id)
        self.setCurrentItem(row)
        if row is not None and row.parent().isExpanded():
            self.scrollToItem(row)
        self.blockSignals(blocked)
        # 知らせを止めている間に変わった選択を、描き直す
        self.viewport().update()

    def shown(self):
        """上から順の、探す言葉に合うシーン。"""
        return [id for id, row in self.rows.items() if not row.isHidden()]

    def search(self, text):
        """ID か表示名に、すべての言葉を含むものだけを示す。合うものがある種類は開く。"""
        self.words = text.casefold().split()
        for id, row in self.rows.items():
            data = self.model_.scenes[id].data
            row.setHidden(not all(word in f"{id} {data['name']}".casefold() for word in self.words))
        blocked = self.blockSignals(True)
        for kind, group in self.groups.items():
            found = any(not group.child(index).isHidden() for index in range(group.childCount()))
            group.setHidden(bool(self.words) and not found)
            group.setExpanded(found if self.words else kind not in self.shut)
        self.blockSignals(blocked)
        # 一部だけを示している間は、順を決められない
        self.setDragEnabled(not self.words)

    # ---- ドラッグ

    def startDrag(self, actions):
        row = self.currentItem()
        if row is None or row.parent() is None:
            return
        # 同じ種類の中にだけ、放す位置の線を示す
        for group in self.groups.values():
            group.setFlags(Qt.ItemFlag.ItemIsEnabled | (Qt.ItemFlag.ItemIsDropEnabled if group is row.parent() else Qt.ItemFlag.NoItemFlags))
        try:
            super().startDrag(actions)
        finally:
            for group in self.groups.values():
                group.setFlags(Qt.ItemFlag.ItemIsEnabled)

    def target(self, spot):
        """放す位置が示す、同じ種類の中の番号。元の場所から取り除いた後の番号とする。放せなければ None。"""
        row, over = self.currentItem(), self.itemAt(spot)
        if row is None or over is None or row.parent() is None:
            return None
        group = row.parent()
        if over is group:
            return 0
        if over.parent() is not group:
            return None
        index = group.indexOfChild(over) + (spot.y() >= self.visualItemRect(over).center().y())
        return index - (index > group.indexOfChild(row))

    def dragMoveEvent(self, event):
        super().dragMoveEvent(event)
        if event.source() is not self or self.target(event.position().toPoint()) is None:
            event.ignore()

    def dropEvent(self, event):
        index = self.target(event.position().toPoint()) if event.source() is self else None
        # 並べ替えは、操作列の結果として描き直す
        event.setDropAction(Qt.DropAction.IgnoreAction)
        event.accept()
        self.drop(index)

    def drop(self, index):
        row = self.currentItem()
        if index is not None and index != row.parent().indexOfChild(row):
            self.moved.emit(row.data(0, ROLE), index)
