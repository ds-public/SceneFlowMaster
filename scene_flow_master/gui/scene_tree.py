"""シーン編集の左側。加える UI の種類の一覧と、置いた UI のヒエラルキー。"""

from PySide6.QtCore import QLineF, QMimeData, QPoint, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QDrag, QPen
from PySide6.QtWidgets import QAbstractItemView, QListWidget, QListWidgetItem, QTreeWidget, QTreeWidgetItem

from ..application import composing
from ..core.model import elements
from . import theme
from .scene_canvas import MIME, palette_data
from .part_icons import part_icon
from .scene_list import draw_fold
from .scene_names import PART_TIPS, PARTS, value_name
from .tips import PICTURE
from .widgets import scene_name

ROLE = Qt.ItemDataRole.UserRole


def digest(element, model):
    """種類ごとの、代表的な情報。なければ空とする。"""
    kind, text = element["type"], element.get("text")
    if isinstance(text, dict):
        found = text["value"]
    elif kind == "Image":
        asset = model.assets.data["assets"].get(element["image"])
        found = asset and asset["name"] or element["image"]
    elif kind in ("ListView", "Component"):
        id = element["itemComponent" if kind == "ListView" else "component"]
        found = scene_name(model.components[id]) if id in model.components else id
    elif kind == "Panel":
        found = value_name("arrange", element["arrange"]) if element["arrange"] != "None" else ""
    elif kind == "Placeholder":
        found = value_name("content", element["content"])
    elif kind in ("Slider", "ProgressBar"):
        found = f"{element['min']:g}～{element['max']:g}"
    elif kind == "TextInput":
        found = element["value"] or element["hint"]
    elif kind == "DropDown":
        options = element["options"]
        found = next((item["text"] for item in options if item["id"] == element["selected"]), options[0]["text"] if options else "")
    else:
        found = ""
    return " ".join(str(found).split())[:30]


def part_words(element, model):
    """名前。なければ ID。続けて、代表的な情報を示す。"""
    name, more = element["name"] or element["id"], digest(element, model)
    return f"{'🔒 ' if element['locked'] else ''}{name}{'：' + more if more and more != name else ''}"


def part_tip(element):
    """種類、ID、説明を、1 行ずつ示す説明。種類の前には、印を付ける。"""
    return "\n".join(filter(None, (PARTS[element["type"]], f"ID: {element['id']}", element["memo"])))


class Palette(QListWidget):
    """部品の種類の一覧。キャンバスへドラッグして加える。"""

    # ダブルクリックか Enter で選んだ種類
    wanted = Signal(str)

    def __init__(self):
        super().__init__(toolTip="キャンバスへドラッグすると、部品を加えます。ダブルクリックでも加えられます")
        self.setAlternatingRowColors(True)
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragOnly)
        self.itemActivated.connect(lambda item: self.wanted.emit(item.data(ROLE)))

    def show_kinds(self, kinds):
        self.clear()
        for kind in kinds:
            item = QListWidgetItem(part_icon(kind), PARTS[kind])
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
        super().__init__(headerHidden=True, toolTip="置いた UI の親子です。下にあるものほど、手前に描きます。ドラッグで、順と親を変えられます")
        self.setAlternatingRowColors(True)
        self.setIndentation(16)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(lambda spot: self.menu_wanted.emit(self.viewport().mapToGlobal(spot)))
        self.itemSelectionChanged.connect(self._picked)
        self.itemCollapsed.connect(lambda item: self.shut.add(item.data(0, ROLE)))
        self.itemExpanded.connect(lambda item: self.shut.discard(item.data(0, ROLE)))
        self.rows, self.shut, self.quiet, self.document = {}, set(), False, None

    def show_document(self, document, chosen, marked, model):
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
                row = QTreeWidgetItem(parent or self.invisibleRootItem(), [part_words(element, model)])
                row.setIcon(0, part_icon(element["type"]))
                row.setData(0, PICTURE, part_icon(element["type"]))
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

    def mark(self, marked):
        """検証の問題がある部品と、表示しない部品の色を替える。"""
        for _, element in elements(self.document):
            row, level = self.rows[element["id"]], marked.get(element["id"])
            color = QColor("#E5484D") if level == "error" else theme.color("warning") if level else theme.color("weak") if not element["visible"] else None
            row.setForeground(0, QBrush(color) if color else QBrush())
            row.setToolTip(0, part_tip(element) + ({"error": "\nエラーがあります", "warning": "\n警告があります"}.get(level, "")) + ("" if element["visible"] else "\n最初は表示しません"))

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

    # ---- 描画

    def drawBranches(self, painter, rect, index):
        """親子を示す線と、開閉の印。印は、線の上に重ねる。"""
        row, step, middle = self.itemFromIndex(index), self.indentation(), rect.center().y() + 0.5
        top, bottom, chosen = float(rect.top()), rect.bottom() + 1.0, row.isSelected()
        chain = [row]
        while outer := chain[0].parent():
            chain.insert(0, outer)
        painter.save()
        painter.setPen(QPen(theme.color("selected_text" if chosen else "handle"), 1))
        for level, item in enumerate(chain):
            outer = item.parent() or self.invisibleRootItem()
            x, more = rect.left() + level * step + step // 2 + 0.5, outer.indexOfChild(item) < outer.childCount() - 1
            if item is not row:
                if more:
                    painter.drawLine(QLineF(x, top, x, bottom))
                continue
            gap = 6 if row.childCount() else 0
            if item.parent() or outer.indexOfChild(item):
                painter.drawLine(QLineF(x, top, x, middle - gap))
            if more:
                painter.drawLine(QLineF(x, middle + gap, x, bottom))
            painter.drawLine(QLineF(x + gap, middle, x + step // 2, middle))
            if gap:
                draw_fold(painter, x, middle, row.isExpanded(), chosen)
        painter.restore()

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
