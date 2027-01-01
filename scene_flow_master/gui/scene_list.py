"""シーンの一覧。種類とグループを木の形で示し、同じ種類の中だけで、ドラッグで並べ替え、グループに出し入れする。"""

from PySide6.QtCore import QLineF, QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QAbstractItemView, QLineEdit, QStyledItemDelegate, QTreeWidget, QTreeWidgetItem

from ..adapters import settings
from ..core import scene_groups
from . import theme
from .widgets import LABELS, scene_name

# 項目が示すシーンの ID と、グループの ID。もう一方は None とする。TITLE は、設定された名前
ROLE, GROUP, TITLE = (Qt.ItemDataRole.UserRole + number for number in range(3))
ICON = 16
# 画面の枠の中の、その種類が占める範囲。スクリーンは、枠との間を空けて、画面に見えるようにする
AREAS = dict(Screen=(3.6, 4.6, 8.8, 6.8), Layout=(1, 10.5, 14, 3.5), Dialog=(4, 5, 8, 6))


def paint_icon(draw, width=ICON, chosen=None):
    """chosen は、選んだ行での描き方。なければ、選んだ行でも色を変えない。"""
    icon = QIcon()
    for ratio in (1, 2, 3):
        image = QPixmap(width * ratio, ICON * ratio)
        image.setDevicePixelRatio(ratio)
        for mode, paint in ((QIcon.Mode.Normal, draw), (QIcon.Mode.Selected, chosen or draw)):
            image.fill(Qt.GlobalColor.transparent)
            painter = QPainter(image)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            paint(painter)
            painter.end()
            icon.addPixmap(image, mode)
    return icon


def draw_kind(painter, kind, color):
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(color, 1.2))
    painter.drawRect(QRectF(1, 2, 14, 12))
    painter.fillRect(QRectF(*AREAS[kind]), color)


def kind_icon(kind):
    """種類を表す印。フロー編集のノードと同じ形にする。"""
    return paint_icon(lambda painter: draw_kind(painter, kind, theme.color(kind.lower())))


def draw_start(painter):
    """開始スクリーンの印。16 × 16 の範囲に、丸の中の再生の三角を描く。"""
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#E5484D"))
    painter.drawEllipse(QRectF(0.5, 0.5, 15, 15))
    painter.setBrush(QColor("#FFFFFF"))
    painter.drawPolygon(QPolygonF([QPointF(6, 4.2), QPointF(12.2, 8), QPointF(6, 11.8)]))


def start_icon():
    icon = paint_icon(draw_start)
    # 使えないボタンでも、印の色は変えない
    icon.addPixmap(icon.pixmap(ICON, ICON), QIcon.Mode.Disabled)
    return icon


def draw_fold(painter, x, y, opened, chosen):
    """木の形の一覧の、開閉の印。"""
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(theme.color("selected_text" if chosen else "weak"))
    painter.drawPolygon(QPolygonF([QPointF(x - 4, y - 2), QPointF(x + 4, y - 2), QPointF(x, y + 3)] if opened
                                  else [QPointF(x - 2, y - 4), QPointF(x + 3, y), QPointF(x - 2, y + 4)]))


def folder_icon():
    """グループの印。フォルダの形にする。"""
    def draw(painter):
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(theme.color("folder"))
        painter.drawPolygon(QPolygonF([QPointF(*point) for point in ((1, 13), (1, 3.5), (2, 2.5), (6, 2.5), (7.5, 4.5), (14, 4.5), (15, 5.5), (15, 13))]))
        painter.drawRoundedRect(QRectF(1, 6, 14, 8), 1.2, 1.2)
        # 手前の面との境目
        painter.setPen(QPen(theme.color("field"), 1))
        painter.drawLine(QLineF(1.5, 6.5, 14.5, 6.5))
    return paint_icon(draw)


def about(document, first):
    """マウスを重ねたときの説明。"""
    return "\n".join(filter(None, (f"ID: {document.id}", document.data["memo"], "開始スクリーンです" if first else "")))


class Rename(QStyledItemDelegate):
    """名前を、一覧の中で書き換える欄。項目は変えず、操作を行ってから一覧を作り直す。"""

    def createEditor(self, parent, option, index):
        # 行の高さに収まるように、余白を減らす
        return QLineEdit(parent, styleSheet="padding:0 2px; border-radius:0;", maxLength=100, placeholderText=index.data(ROLE) or index.data(GROUP),
                         toolTip="名前。空にすると、ID を示します。Esc で取り消します")

    def setEditorData(self, editor, index):
        editor.setText(index.data(TITLE) or "")
        editor.selectAll()

    def setModelData(self, editor, model, index):
        if editor.text() != (index.data(TITLE) or ""):
            self.parent().renamed.emit(index.data(ROLE), index.data(GROUP), editor.text())


class SceneList(QTreeWidget):
    # 選んだシーン、開くシーン
    picked = Signal(str)
    opened = Signal(str)
    # (動かすシーンかグループ, 入れるグループか None, 同じ場所の中の番号)
    moved = Signal(str, object, int)
    group_moved = Signal(str, object, int)
    # (シーンの ID か None, グループの ID か None, 新しい名前)
    renamed = Signal(object, object, str)
    # (削除するシーンの ID か None, 解くグループの ID か None)
    removed = Signal(object, object)

    def __init__(self):
        super().__init__(headerHidden=True, toolTip="押すと、そのノードへ移ります。ダブルクリックすると、シーンを開きます。ドラッグで、同じ種類の中の順を変え、グループに出し入れできます。Delete で、シーンの削除か、グループを解くことができます")
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        # 放す場所の印は、置ける場所だけに出すため、自前で描く
        self.setDropIndicatorShown(False)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setItemDelegate(Rename(self))
        self.setAlternatingRowColors(True)
        self.setIndentation(16)
        # 行の単位で動かすと、あふれが少ないとき、つまみを大きく引くまで動かない
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        # 種類の見出し、シーンの行、グループの行
        self.groups, self.rows, self.folders, self.model_ = {}, {}, {}, None
        self.words, self.root, self.place = [], "", None
        # 畳んだ種類とグループ。探している間に開いたものは、覚えない
        self.shut, self.folded = settings.shut_groups(LABELS), set()
        for kind, label in LABELS.items():
            group = self.groups[kind] = QTreeWidgetItem(self, [label])
            group.setToolTip(0, f"{label}の一覧です。左の印か、ダブルクリックで折り畳めます")
            group.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsDropEnabled)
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
        if self.words:
            return
        kind = next((kind for kind, group in self.groups.items() if group is item), None)
        if kind:
            (self.shut.add if shut else self.shut.discard)(kind)
            settings.save(sceneGroupsShut=sorted(self.shut))
        elif group := item.data(0, GROUP):
            (self.folded.add if shut else self.folded.discard)(group)
            settings.fold_groups(self.root, self.folded & self.folders.keys())

    # ---- 内容

    def show_model(self, model, root=""):
        """root は、制作プロジェクトの場所。折り畳んだグループを、これごとに覚える。"""
        if root != self.root:
            self.root, self.folded = root, settings.folded_groups(root)
        now, place = self.currentItem(), self.verticalScrollBar().value()
        before = now and (now.data(0, ROLE), now.data(0, GROUP))
        first = model.project.data["startScreen"]
        blocked = self.blockSignals(True)
        self.model_, self.rows, self.folders, self.place = model, {}, {}, None
        flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsDragEnabled | Qt.ItemFlag.ItemIsDropEnabled | Qt.ItemFlag.ItemIsEditable
        folder = folder_icon()

        def fill(parent, id, inner, members):
            """中のものを加え、中のグループも含めたシーンの数を返す。"""
            count = 0
            for group in inner.get(id, ()):
                row = self.folders[group["id"]] = QTreeWidgetItem(parent)
                row.setData(0, GROUP, group["id"])
                row.setData(0, TITLE, group["name"])
                row.setIcon(0, folder)
                row.setFlags(flags)
                many = fill(row, group["id"], inner, members)
                row.setText(0, f"{group['name'] or group['id']} ({many})")
                row.setToolTip(0, "\n".join(filter(None, ("グループ", f"ID: {group['id']}", group["memo"]))))
                count += many
            for document in members.get(id, ()):
                row = self.rows[document.id] = QTreeWidgetItem(parent, [scene_name(document)])
                row.setData(0, ROLE, document.id)
                row.setData(0, TITLE, document.data["name"])
                row.setToolTip(0, about(document, document.id == first))
                if document.id == first:
                    row.setIcon(0, start_icon())
                row.setFlags(flags)
                count += 1
            return count
        for kind, group in self.groups.items():
            group.takeChildren()
            group.setIcon(0, kind_icon(kind))
            group.setForeground(0, theme.color(kind.lower()))
            fill(group, None, *scene_groups.tree(model, kind))
        self.blockSignals(blocked)
        self.search(" ".join(self.words))
        self._point(before and (self.rows.get(before[0]) or self.folders.get(before[1])))
        self.verticalScrollBar().setValue(place)

    def current(self):
        """選んでいるシーン。"""
        item = self.currentItem()
        return item.data(0, ROLE) if item else None

    def show_current(self, id):
        """知らせずに選ぶ。畳んだ中にあっても、開かない。"""
        row = self.rows.get(id)
        self._point(row)
        if row is not None and self.reachable(row):
            self.scrollToItem(row)

    def _point(self, row):
        blocked = self.blockSignals(True)
        self.setCurrentItem(row)
        # 選ぶと、Qt が外側を開くことがあるため、畳み直す
        self._open_all()
        self.blockSignals(blocked)
        # 知らせを止めている間に変わった選択を、描き直す
        self.viewport().update()

    def _open_all(self):
        """覚えている開閉に合わせる。探している間は、合うもののある所を開く。"""
        for shut, items in ((self.shut, self.groups), (self.folded, self.folders)):
            for id, item in items.items():
                on = not item.isHidden() if self.words else id not in shut
                if item.isExpanded() != on:
                    item.setExpanded(on)

    @staticmethod
    def reachable(item):
        """外側が、すべて開いているか。"""
        while item := item.parent():
            if not item.isExpanded():
                return False
        return True

    def shown(self):
        """上から順の、探す言葉に合うシーン。"""
        return [id for id, row in self.rows.items() if not row.isHidden()]

    def search(self, text):
        """ID か名前に、すべての言葉を含むものだけを示す。合うものがある種類とグループは開く。"""
        self.words = text.casefold().split()
        found = set()
        for id, row in self.rows.items():
            data = self.model_.scenes[id].data
            hit = all(word in f"{id} {data['name']}".casefold() for word in self.words)
            row.setHidden(not hit)
            while hit and (row := row.parent()):
                found.add(id_of(row))
        blocked = self.blockSignals(True)
        for item in (*self.groups.values(), *self.folders.values()):
            item.setHidden(bool(self.words) and id_of(item) not in found)
        self._open_all()
        self.blockSignals(blocked)
        # 一部だけを示している間は、順を決められない
        self.setDragEnabled(not self.words)

    def kind_of(self, item):
        """項目の属する種類。"""
        while item.parent():
            item = item.parent()
        return next(kind for kind, group in self.groups.items() if group is item)

    def open_groups(self, kind, on):
        """1 つの種類の、すべてのグループを、開くか畳む。"""
        for item in self.folders.values():
            if self.kind_of(item) == kind:
                item.setExpanded(on)

    # ---- 名前の変更

    def rename(self, item):
        """名前を、その場で書き換える。"""
        if item is not None and item.flags() & Qt.ItemFlag.ItemIsEditable:
            outer = item
            while outer := outer.parent():
                outer.setExpanded(True)
            self.setCurrentItem(item)
            self.scrollToItem(item)
            self.editItem(item)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_F2 and event.modifiers() == Qt.KeyboardModifier.NoModifier:
            self.rename(self.currentItem())
        elif event.key() == Qt.Key.Key_Delete and event.modifiers() == Qt.KeyboardModifier.NoModifier:
            item = self.currentItem()
            # 押し続けても、続けては消さない
            if item is not None and item.parent() is not None and not event.isAutoRepeat():
                self.removed.emit(item.data(0, ROLE), item.data(0, GROUP))
        else:
            super().keyPressEvent(event)

    # ---- 描画

    def drawBranches(self, painter, rect, index):
        """外側の項目から枝分かれする線と、開閉の印。"""
        chain = [self.itemFromIndex(index)]
        while outer := chain[0].parent():
            chain.insert(0, outer)
        depth, step, middle = len(chain) - 1, self.indentation(), rect.center().y() + 0.5
        top, bottom = float(rect.top()), rect.bottom() + 1.0
        parts = [item for item in map(chain[-1].child, range(chain[-1].childCount())) if not item.isHidden()]
        chosen = chain[-1].isSelected()
        painter.save()
        painter.setPen(QPen(theme.color("selected_text" if chosen else "handle"), 1))
        for level in range(1, depth + 1):
            x = rect.left() + (level - 1) * step + step // 2 + 0.5
            outer, item = chain[level - 1], chain[level]
            more = any(not outer.child(number).isHidden() for number in range(outer.indexOfChild(item) + 1, outer.childCount()))
            if level < depth:
                if more:
                    painter.drawLine(QLineF(x, top, x, bottom))
            else:
                painter.drawLine(QLineF(x, top, x, bottom if more else middle))
                painter.drawLine(QLineF(x, middle, rect.left() + depth * step + (3 if parts else step - 2), middle))
        if parts:
            draw_fold(painter, rect.left() + depth * step + step / 2, middle, chain[-1].isExpanded(), chosen)
        painter.restore()

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.place:
            painter, box = QPainter(self.viewport()), self.place[2]
            painter.setPen(QPen(theme.color("accent"), 2))
            if box.height() > 1:
                painter.drawRect(box.adjusted(1, 1, -1, -1))
            else:
                painter.drawLine(box.topLeft(), box.topRight())

    # ---- ドラッグ

    def _beside(self, outer, folder):
        """outer のすぐ中の、グループかシーンの項目。"""
        return [item for item in map(outer.child, range(outer.childCount())) if (item.data(0, GROUP) is not None) == folder]

    def _spot(self, outer, folder, item=None, after=False):
        """outer の中の、item の前か後ろの番号。動かす項目を取り除いた後で数える。item がなければ最後とする。"""
        moving, items = self.currentItem(), self._beside(outer, folder)
        index = len(items) if item is None else items.index(item) + after
        return index - (moving in items[:index])

    def target(self, spot):
        """放す位置が示す、(入れるグループか None, 同じ場所の中の番号, 印の範囲)。放せなければ None。"""
        moving, over = self.currentItem(), self.itemAt(spot)
        if moving is None or moving.parent() is None:
            return None
        top = self.groups[self.kind_of(moving)]
        if over is None:
            # 何もない所は、グループの外の最後とする
            last = top
            while last.isExpanded() and last.childCount():
                last = last.child(last.childCount() - 1)
            box = self.visualItemRect(last)
            return None, self._spot(top, moving.data(0, GROUP) is not None), QRect(0, box.bottom(), self.viewport().width(), 1)
        if self.groups[self.kind_of(over)] is not top:
            return None
        return (self._scene_target if moving.data(0, GROUP) is None else self._group_target)(moving, over, spot, top)

    def _scene_target(self, moving, over, spot, top):
        """シーンの間か、グループの中の最後。種類の見出しの上は、グループの外の最初とする。"""
        box = self.visualItemRect(over)
        if over is top:
            return None, 0, box
        if over.data(0, GROUP) is not None:
            return over.data(0, GROUP), self._spot(over, False), box
        after = spot.y() >= box.center().y()
        return over.parent().data(0, GROUP), self._spot(over.parent(), False, over, after), QRect(box.left(), box.bottom() if after else box.top(), box.width(), 1)

    def _group_target(self, moving, over, spot, top):
        """グループの上端はその前、下端はその後ろ、中ほどはその中の最後。シーンの上は、そのシーンのある場所の最後とする。"""
        box, outer = self.visualItemRect(over), over
        edge = max(3, box.height() // 4)
        if over is top:
            outer, index = top, 0
        elif over.data(0, GROUP) is None:
            outer = over.parent()
            index, box = self._spot(outer, True), self.visualItemRect(outer)
        elif spot.y() < box.top() + edge:
            outer, index, box = over.parent(), self._spot(over.parent(), True, over), QRect(box.left(), box.top(), box.width(), 1)
        elif spot.y() > box.bottom() - edge:
            line = QRect(box.left(), box.bottom(), box.width(), 1)
            if over.isExpanded() and self._beside(over, True):
                # 開いているときは、中の最初のグループの前に見える
                index, box = 0, line.adjusted(self.indentation(), 0, 0, 0)
            else:
                outer, index, box = over.parent(), self._spot(over.parent(), True, over, True), line
        else:
            index = self._spot(over, True)
        each = outer
        while each is not None:
            if each is moving:
                return None
            each = each.parent()
        return outer.data(0, GROUP), index, box

    def show_place(self, place):
        if place != self.place:
            self.place = place
            self.viewport().update()

    def startDrag(self, actions):
        if self.currentItem() is None or self.currentItem().parent() is None:
            return
        try:
            super().startDrag(actions)
        finally:
            self.show_place(None)

    def dragMoveEvent(self, event):
        # 端での自動スクロールは、Qt に任せる
        super().dragMoveEvent(event)
        place = self.target(event.position().toPoint()) if event.source() is self else None
        event.setAccepted(place is not None)
        self.show_place(place)

    def dragLeaveEvent(self, event):
        super().dragLeaveEvent(event)
        self.show_place(None)

    def dropEvent(self, event):
        place = self.target(event.position().toPoint()) if event.source() is self else None
        # 並べ替えは、操作列の結果として描き直す
        event.setDropAction(Qt.DropAction.IgnoreAction)
        event.accept()
        self.show_place(None)
        self.drop(place)

    def drop(self, place):
        item = self.currentItem()
        if place is None or item is None:
            return
        id, folder, outer = item.data(0, ROLE), item.data(0, GROUP), item.parent()
        if place[:2] != (outer.data(0, GROUP), self._beside(outer, folder is not None).index(item)):
            (self.moved if folder is None else self.group_moved).emit(id or folder, *place[:2])


def id_of(item):
    """グループか種類の見出しを、見分けるための値。"""
    return item.data(0, GROUP) or item.text(0)
