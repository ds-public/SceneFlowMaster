"""シーン編集の左側。加える部品の一覧と、部品の階層。"""

from PySide6.QtCore import QMimeData, QPoint, Qt, Signal
from PySide6.QtGui import QBrush, QDrag, QColor
from PySide6.QtWidgets import QAbstractItemView, QListWidget, QListWidgetItem, QTreeWidget, QTreeWidgetItem

from ..application import composing
from ..core.model import elements
from . import theme
from .scene_canvas import MIME, palette_data
from .scene_names import PART_TIPS, PARTS

ROLE = Qt.ItemDataRole.UserRole


class Palette(QListWidget):
    """部品の種類の一覧。キャンバスへドラッグして加える。"""

    # ダブルクリックか Enter で選んだ種類
    wanted = Signal(str)

    def __init__(self):
        super().__init__(toolTip="キャンバスへドラッグすると、部品を加えます。ダブルクリックでも加えられます")
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragOnly)
        self.itemActivated.connect(lambda item: self.wanted.emit(item.data(ROLE)))

    def show_kinds(self, kinds):
        self.clear()
        for kind in kinds:
            item = QListWidgetItem(PARTS[kind])
            item.setData(ROLE, kind)
            item.setToolTip(PART_TIPS[kind])
            self.addItem(item)

    def mimeTypes(self):
        return [MIME]

    def mimeData(self, items):
        found = QMimeData()
        found.setData(MIME, palette_data(items[0].data(ROLE)))
        return found

    def startDrag(self, actions):
        drag = QDrag(self)
        drag.setMimeData(self.mimeData([self.currentItem()]))
        drag.exec(Qt.DropAction.CopyAction)


class SceneTree(QTreeWidget):
    chosen_changed = Signal(object)
    # (動かす部品の ID の一覧, 新しい親か None, 兄弟の中の番号か None)
    moved = Signal(object, object, object)
    menu_wanted = Signal(object)

    def __init__(self):
        super().__init__(headerHidden=True, toolTip="部品の階層です。下にあるものほど、手前に描きます。ドラッグで、順と親を変えられます")
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(lambda spot: self.menu_wanted.emit(self.viewport().mapToGlobal(spot)))
        self.itemSelectionChanged.connect(self._picked)
        self.itemCollapsed.connect(lambda item: self.shut.add(item.data(0, ROLE)))
        self.itemExpanded.connect(lambda item: self.shut.discard(item.data(0, ROLE)))
        self.rows, self.shut, self.quiet, self.document = {}, set(), False, None

    def show_document(self, document, chosen, marked):
        self.quiet = True
        try:
            self.document = document
            place = self.verticalScrollBar().value()
            shut = set(self.shut)
            self.clear()
            self.rows = {}
            paths = {}
            for path, element in elements(document):
                parent = paths.get(path[:-2])
                row = QTreeWidgetItem(parent or self.invisibleRootItem(), [self.words(element)])
                row.setData(0, ROLE, element["id"])
                flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsDragEnabled
                if element["type"] in composing.HOLDERS:
                    flags |= Qt.ItemFlag.ItemIsDropEnabled
                row.setFlags(flags)
                paths[path] = self.rows[element["id"]] = row
            for id, row in self.rows.items():
                row.setExpanded(id not in shut)
            self.shut = shut & self.rows.keys()
            self.mark(marked)
            self.verticalScrollBar().setValue(place)
        finally:
            self.quiet = False
        self.choose(chosen)

    @staticmethod
    def words(element):
        text = element.get("text")
        name = element["name"] or (text["value"].replace("\n", " ") if isinstance(text, dict) else "")
        return f"{'🔒 ' if element['locked'] else ''}{element['id']}　{PARTS[element['type']]}{'：' + name[:30] if name else ''}"

    def mark(self, marked):
        """検証の問題がある部品と、表示しない部品の色を替える。"""
        for _, element in elements(self.document):
            row, level = self.rows[element["id"]], marked.get(element["id"])
            color = QColor("#E5484D") if level == "error" else theme.color("warning") if level else theme.color("weak") if not element["visible"] else None
            row.setForeground(0, QBrush(color) if color else QBrush())
            row.setToolTip(0, row.text(0) + ({"error": "\nエラーがあります", "warning": "\n警告があります"}.get(level, "")) + ("" if element["visible"] else "\n最初は表示しません"))

    def choose(self, ids):
        self.quiet = True
        self.clearSelection()
        for id in ids:
            if row := self.rows.get(id):
                row.setSelected(True)
        if ids and ids[-1] in self.rows:
            row = self.rows[ids[-1]]
            self.selectionModel().setCurrentIndex(self.indexFromItem(row), self.selectionModel().SelectionFlag.NoUpdate)
            self.scrollToItem(row)
        self.quiet = False

    def _picked(self):
        if not self.quiet:
            self.chosen_changed.emit([row.data(0, ROLE) for row in self.selectedItems()])

    # ---- ドラッグ

    def target(self, spot: QPoint):
        """放す位置が示す (親, 番号)。"""
        row = self.itemAt(spot)
        if row is None:
            return None, None
        id, rect = row.data(0, ROLE), self.visualItemRect(row)
        parent, index = composing.place(self.document, id)
        share = (spot.y() - rect.top()) / max(1, rect.height())
        holder = bool(row.flags() & Qt.ItemFlag.ItemIsDropEnabled)
        if holder and (0.25 < share < 0.75 or self.document.kind == "Component" and parent is None):
            return id, None
        if share >= 0.5 and holder and row.isExpanded() and row.childCount():
            return id, 0
        return parent, index + (share >= 0.5)

    def dropEvent(self, event):
        ids = [row.data(0, ROLE) for row in self.selectedItems()]
        parent, index = self.target(event.position().toPoint())
        # 並べ替えは、操作列の結果として描き直す
        event.setDropAction(Qt.DropAction.IgnoreAction)
        event.accept()
        if ids and composing.can_hold(self.document, ids, parent):
            self.moved.emit(ids, parent, index)

    def keyPressEvent(self, event):
        keys = event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier)
        if keys or event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Escape):
            # 写す、消すなどは、画面の側で受け付ける
            event.ignore()
            return
        super().keyPressEvent(event)
