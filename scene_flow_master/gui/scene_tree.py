"""シーン編集の左側。加える UI の種類の一覧と、置いた UI のヒエラルキー。"""

import json

from PySide6.QtCore import QLineF, QMimeData, QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QDrag, QDragLeaveEvent, QPen
from PySide6.QtWidgets import QAbstractItemView, QListWidget, QListWidgetItem, QLabel, QStackedWidget, QStyle, QStyleOptionViewItem, QTabWidget, QTreeWidget, QTreeWidgetItem

from ..application import composing
from ..core.model import elements
from . import theme
from .scene_canvas import MIME, palette_data
from .part_icons import SIZE, part_icon, row_icon, row_width
from .scene_list import draw_fold
from .scene_names import PART_TIPS, PARTS, value_name
from .tips import PICTURE, Tips
from .widgets import prefab_words, scene_name

ROLE = Qt.ItemDataRole.UserRole
SHOW_TIPS = dict(Shown="表示します", Frozen="表示し、操作を止めます", Hidden="表示しません")


def digest(element, model):
    """種類ごとの、代表的な情報。なければ空とする。"""
    kind, text = element["type"], element.get("text")
    if isinstance(text, dict):
        found = text["value"]
    elif kind == "Image":
        asset = model.assets.data["assets"].get(element["image"])
        found = asset and asset["name"] or element["image"]
    elif kind in ("ListView", "Prefab"):
        id = element["itemPrefab" if kind == "ListView" else "prefab"]
        found = scene_name(model.prefabs[id]) if id in model.prefabs else id
    elif kind == "InputGuide":
        found = element["button"] or value_name("source", element["source"]) if element["button"] or element["source"] != "Input" else model.project.data["inputs"].get(
            element["input"], {}).get("name") or element["input"]
    elif kind in ("Panel", "TabView"):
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
    """追加できるものの一覧。キャンバスかヒエラルキーへドラッグして加える。"""

    # ダブルクリックか Enter で選んだ (種類, プレハブの ID か空)
    wanted = Signal(str, str)

    def __init__(self, tip):
        super().__init__(toolTip=tip)
        self.setAlternatingRowColors(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragOnly)
        self.itemActivated.connect(lambda item: self.wanted.emit(*item.data(ROLE)))

    def show_entries(self, entries):
        """entries は、(種類, プレハブの ID か空, 表示, 説明) の並び。選んでいるものは、残っていれば選び直す。"""
        chosen = self.currentItem() and self.currentItem().data(ROLE)
        self.clear()
        for kind, source, text, tip in entries:
            item = QListWidgetItem(part_icon(kind), text)
            item.setData(ROLE, (kind, source))
            item.setToolTip(tip)
            self.addItem(item)
            if chosen and tuple(chosen) == (kind, source):
                self.setCurrentItem(item)

    def mimeTypes(self):
        return [MIME]

    def mimeData(self, items):
        found = QMimeData()
        found.setData(MIME, palette_data(*items[0].data(ROLE)))
        return found

    def startDrag(self, actions):
        drag = QDrag(self)
        drag.setMimeData(self.mimeData([self.currentItem()]))
        drag.exec(Qt.DropAction.CopyAction)


class PartTabs(QTabWidget):
    """追加できる UI。「基本」に種類を、「プレハブ」に登録したプレハブを並べる。with_prefabs を切ると、「基本」の一覧だけを示す。"""

    wanted = Signal(str, str)
    # 人がタブを選んだ。値は NAMES の名前
    switched = Signal(str)
    NAMES = "Basic", "Prefab"

    def __init__(self, with_prefabs=True):
        super().__init__()
        self.basic = Palette("キャンバスかヒエラルキーへドラッグすると、部品を追加します。ダブルクリックでも追加できます")
        self.basic.wanted.connect(self.wanted)
        self.addTab(self.basic, "基本")
        self.setTabToolTip(0, "ボタンやラベルなど、UI の種類の一覧です")
        # 1 つだけなら、見出しを示さない
        self.setTabBarAutoHide(True)
        self.prefabs = self.shown = None
        if with_prefabs:
            self.prefabs = Palette("キャンバスかヒエラルキーへドラッグすると、プレハブを追加します。ダブルクリックでも追加できます")
            self.prefabs.wanted.connect(self.wanted)
            self.empty = QLabel("プレハブがありません。「プレハブ編集」の「プレハブを作成」か、置いた部品の右クリックのメニューから作れます。",
                                wordWrap=True, objectName="weak", alignment=Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft, margin=8)
            self.prefab_room = QStackedWidget()
            self.prefab_room.addWidget(self.prefabs)
            self.prefab_room.addWidget(self.empty)
            self.addTab(self.prefab_room, "プレハブ")
            self.setTabToolTip(1, "このプロジェクトで作ったプレハブの一覧です")
        self.currentChanged.connect(lambda index: self.switched.emit(self.NAMES[index]))

    def show_parts(self, kinds, model):
        """kinds は、置ける部品の種類。内容が同じなら、並べ直さない。"""
        basic = [(kind, "", PARTS[kind], PART_TIPS[kind]) for kind in kinds if kind != "Prefab"]
        prefabs = [("Prefab", *words) for words in prefab_words(model)] if self.prefabs else []
        if (basic, prefabs) == self.shown:
            return
        self.shown = basic, prefabs
        self.basic.show_entries(basic)
        if self.prefabs:
            self.prefabs.show_entries(prefabs)
            self.prefab_room.setCurrentWidget(self.prefabs if prefabs else self.empty)

    def show_tab(self, name):
        """知らせずに、タブを選ぶ。"""
        if self.prefabs:
            self.blockSignals(True)
            self.setCurrentIndex(self.NAMES.index(name))
            self.blockSignals(False)

    def forget(self):
        """次に示すときに、印も含めて並べ直す。"""
        self.shown = None


class SceneTree(QTreeWidget):
    chosen_changed = Signal(object)
    # (動かす部品の ID の一覧, 新しい親か None, 兄弟の中の番号か None)
    moved = Signal(object, object, object)
    # 「UI」の一覧から放した (種類, 素材か部品の ID か空, 親か None, 兄弟の中の番号か None)
    dropped = Signal(str, str, object, object)
    menu_wanted = Signal(object)
    # (部品の ID, 編集の間だけ隠すか)
    veil_wanted = Signal(str, bool)
    # ステートでの表示の印を押した部品の ID
    show_wanted = Signal(str)

    def __init__(self):
        super().__init__(headerHidden=True)
        self.fixed = None
        self.setAlternatingRowColors(True)
        self.setIndentation(16)
        self.setIconSize(QSize(row_width(2), SIZE))
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(lambda spot: self.menu_wanted.emit(self.viewport().mapToGlobal(spot)))
        self.itemSelectionChanged.connect(self._picked)
        self.itemCollapsed.connect(lambda item: self.shut.add(item.data(0, ROLE)))
        self.itemExpanded.connect(lambda item: self.shut.discard(item.data(0, ROLE)))
        self.rows, self.shut, self.quiet, self.document = {}, set(), False, None
        self.fix(False)
        # 隠した部品、目の印を押している途中か、マウスのある目の印の部品
        self.veiled, self.pressing, self.eye = frozenset(), False, None
        # 部品の ID をキーとする、選んだステートでの (表示, そこで指定したものか)。ステートを選んでいなければ、空とする
        self.shows, self.changed = {}, frozenset()

    def fix(self, on):
        """ステート編集では、順と親を変えられないようにする。"""
        if on != self.fixed:
            self.fixed = on
            self.setDragDropMode(QAbstractItemView.DragDropMode.NoDragDrop if on else QAbstractItemView.DragDropMode.InternalMove)
            self.setToolTip("置いた UI の親子です。左の丸い印を押すと、ここで表示するかが切り替わります。追加、削除、並べ替えは、シーン編集で行います" if on else
                            "置いた UI の親子です。下にあるものほど、手前に描きます。ドラッグで、順と親を変えられます。上の「UI」からドラッグすると、放した所に追加します")

    def show_document(self, document, chosen, marked, model, veiled=(), shows=None, changed=()):
        """shows は、選んだステートでの表示で、あれば目の印の代わりに示す。changed は、そのステートだけの位置か Tween を持つ部品の ID。"""
        self.quiet = True
        try:
            self.document, self.shows, self.changed = document, shows or {}, frozenset(changed)
            self.setIconSize(QSize(row_width(2), SIZE))
            place = self.verticalScrollBar().value()
            shut = set(self.shut)
            self.clear()
            self.rows = {}
            paths = {}
            for path, element in elements(document):
                parent = paths.get(path[:-2])
                row = QTreeWidgetItem(parent or self.invisibleRootItem(), [("◆ " if element["id"] in self.changed else "") + part_words(element, model)])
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
            self.show_veiled(veiled)
            self.mark(marked)
            self.verticalScrollBar().setValue(place)
        finally:
            self.quiet = False
        self.choose(chosen)

    def mark(self, marked):
        """検証の問題がある部品と、表示しない部品の色を替える。"""
        for _, element in elements(self.document):
            row, level = self.rows[element["id"]], marked.get(element["id"])
            hidden = not element["visible"] or self.shows.get(element["id"], ("Shown",))[0] == "Hidden"
            color = QColor("#E5484D") if level == "error" else theme.color("warning") if level else theme.color("weak") if hidden else None
            row.setForeground(0, QBrush(color) if color else QBrush())
            row.setToolTip(0, part_tip(element) + ({"error": "\nエラーがあります", "warning": "\n警告があります"}.get(level, "")) + ("" if element["visible"] else "\n最初は表示しません")
                           + ("\n◆ このステートだけの位置か Tween があります" if element["id"] in self.changed else ""))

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

    # ---- 目の印

    def show_veiled(self, veiled):
        """目の印を、隠した部品に合わせる。"""
        self.veiled, under = frozenset(veiled), set()
        for path, element in elements(self.document):
            covered = path[:-2] in under
            off = element["id"] in self.veiled
            if covered or off:
                under.add(path)
            shown = self.shows.get(element["id"])
            self.rows[element["id"]].setIcon(0, row_icon(element["type"], None, *shown) if shown else row_icon(element["type"], "off" if off else "under" if covered else "on"))

    def eye_at(self, spot):
        """押したところに目の印がある行。なければ None。"""
        row = None if self.shows else self.itemAt(spot)
        return row if row is not None and self.eye_rect(row).contains(spot) else None

    def show_at(self, spot):
        """押したところに、ステートでの表示の印がある行。なければ None。"""
        row = self.itemAt(spot) if self.shows else None
        return row if row is not None and self.eye_rect(row).contains(spot) else None

    def eye_rect(self, row):
        """目の印か、ステートでの表示の印の範囲。押しやすいように、行の高さ全体とする。"""
        index, option = self.indexFromItem(row), QStyleOptionViewItem()
        self.initViewItemOption(option)
        option.rect = self.visualItemRect(row)
        option.features |= QStyleOptionViewItem.ViewItemFeature.HasDecoration | QStyleOptionViewItem.ViewItemFeature.HasDisplay
        option.index, option.icon, option.decorationSize, option.text = index, row.icon(0), self.iconSize(), row.text(0)
        left = self.style().subElementRect(QStyle.SubElement.SE_ItemViewItemDecoration, option, self).left()
        return QRect(left - 2, option.rect.top(), SIZE + 5, option.rect.height())

    def mousePressEvent(self, event):
        spot, left = event.position().toPoint(), event.button() == Qt.MouseButton.LeftButton
        if left and (row := self.show_at(spot)):
            self.pressing = True
            self.show_wanted.emit(row.data(0, ROLE))
            return
        row = self.eye_at(spot) if left else None
        if row is None:
            super().mousePressEvent(event)
            return
        # 選択は変えず、ドラッグも始めない
        self.pressing = True
        id = row.data(0, ROLE)
        self.veil_wanted.emit(id, id not in self.veiled)
        self.tell_eye(row)

    def mouseDoubleClickEvent(self, event):
        spot = event.position().toPoint()
        if self.eye_at(spot) or self.show_at(spot):
            self.mousePressEvent(event)
        else:
            super().mouseDoubleClickEvent(event)

    def mouseReleaseEvent(self, event):
        if self.pressing:
            self.pressing = False
        else:
            super().mouseReleaseEvent(event)

    def mouseMoveEvent(self, event):
        if self.pressing:
            return
        super().mouseMoveEvent(event)
        spot = event.position().toPoint()
        row = None if event.buttons() else self.eye_at(spot)
        mark = None if row or event.buttons() else self.show_at(spot)
        found = (row or mark) and ((row or mark).data(0, ROLE), mark is not None)
        if found == self.eye:
            return
        self.eye = found
        if row:
            self.tell_eye(row)
        elif mark:
            self.tell_show(mark)
        elif row := self.itemAt(event.position().toPoint()):
            # 目の印から外れたら、行の説明に戻す
            self.entered.emit(self.indexFromItem(row))

    def leaveEvent(self, event):
        self.eye = None
        super().leaveEvent(event)

    def tell_eye(self, row):
        port, rect = self.viewport(), self.eye_rect(row)
        off = row.data(0, ROLE) in self.veiled
        text = "隠しています。押すと、編集画面に表示します" if off else "押すと、編集画面で、子とともに隠します。データとプレビューは変わりません"
        Tips.shared().show(port, text, QRect(port.mapToGlobal(rect.topLeft()), rect.size()))

    def tell_show(self, row):
        port, rect = self.viewport(), self.eye_rect(row)
        show, own = self.shows[row.data(0, ROLE)]
        text = f"{SHOW_TIPS[show]}。{'ここで決めています' if own else '親、「共通」、遷移元のどれかに従っています'}\n押すと、表示するかを切り替えます。右クリックのメニューでは、操作を止めることも選べます"
        Tips.shared().show(port, text, QRect(port.mapToGlobal(rect.topLeft()), rect.size()))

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
        if holder and (0.25 < share < 0.75 or self.document.kind == "Prefab" and parent is None):
            return id, None
        if share >= 0.5 and holder and row.isExpanded() and row.childCount():
            return id, 0
        return parent, index + (share >= 0.5)

    def mimeTypes(self):
        return [*super().mimeTypes(), MIME]

    def outside(self, on):
        """ほかの一覧からのドラッグを受け付ける間だけ、InternalMove をやめる。"""
        way = QAbstractItemView.DragDropMode.DragDrop if on else QAbstractItemView.DragDropMode.InternalMove
        if self.dragDropMode() != way:
            self.setDragDropMode(way)

    def dragEnterEvent(self, event):
        if self.fixed:
            event.ignore()
            return
        self.outside(event.mimeData().hasFormat(MIME))
        super().dragEnterEvent(event)

    def dragLeaveEvent(self, event):
        super().dragLeaveEvent(event)
        self.outside(False)

    def dropEvent(self, event):
        if event.mimeData().hasFormat(MIME):
            kind, source = json.loads(bytes(event.mimeData().data(MIME)))
            parent, index = self.target(event.position().toPoint())
            event.acceptProposedAction()
            # Qt に、ドラッグ中の線と自動スクロールを片付けさせる
            super().dragLeaveEvent(QDragLeaveEvent())
            self.outside(False)
            self.viewport().update()
            self.dropped.emit(kind, source or "", parent, index)
            return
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
