"""いくつかの画面で使う部品。"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMenu, QPushButton, QSpinBox, QVBoxLayout, QWidget, QWidgetAction

LABELS = dict(Screen="スクリーン", Layout="レイアウト", Dialog="ダイアログ")


def panel(title):
    """見出しの付いた枠と、中身を入れるレイアウト。"""
    box = QWidget(objectName="panel")
    layout = QVBoxLayout(box)
    layout.setContentsMargins(8, 6, 8, 8)
    layout.addWidget(QLabel(title, objectName="title"))
    return box, layout


class Fold(QPushButton):
    """押すと、下の内容を折り畳むか、開く見出し。switched は、開いたかを知らせる。"""

    switched = Signal(bool)

    def __init__(self, text, opened, tip):
        super().__init__(objectName="fold", toolTip=tip)
        self.words, self.opened = text, opened
        self.clicked.connect(lambda: self.open(not self.opened))
        self.show_words(text)

    def show_words(self, text):
        self.words = text
        self.setText(f"{'▼' if self.opened else '▶'}　{text}")

    def open(self, on):
        self.opened = on
        self.show_words(self.words)
        self.switched.emit(on)


class ListMenu(QMenu):
    """数が多くても、スクロールバーですべてを選べるプルダウン。chosen は、選んだものの値を知らせる。"""

    chosen = Signal(object)
    ROWS, NARROW, WIDE = 12, 140, 420

    def __init__(self, parent, tip):
        super().__init__(parent)
        self.list = QListWidget(self, toolTip=tip)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.list.itemClicked.connect(self._choose)
        self.list.itemActivated.connect(self._choose)
        self.box = QWidgetAction(self, toolTip=tip)
        self.box.setDefaultWidget(self.list)
        self.addAction(self.box)
        self.empty = self.addAction("")
        self.empty.setEnabled(False)

    def fill(self, entries, empty):
        """entries は (文, 説明, 値, 印) の並び。1 つもなければ、empty の文だけを示す。"""
        self.list.clear()
        for text, tip, value, icon in entries:
            item = QListWidgetItem(icon, text, self.list)
            item.setToolTip(tip)
            item.setData(Qt.ItemDataRole.UserRole, value)
        self.empty.setText(empty)
        self.empty.setVisible(not entries)
        # 大きさを測り直させるため、一度隠す
        self.box.setVisible(False)
        if entries:
            self.list.ensurePolished()
            width = self.list.sizeHintForColumn(0) + self.list.verticalScrollBar().sizeHint().width() + 8
            self.list.setFixedSize(max(self.NARROW, min(width, self.WIDE)), self.list.sizeHintForRow(0) * min(len(entries), self.ROWS) + 4)
            self.list.setCurrentRow(0)
            self.list.scrollToTop()
            self.box.setVisible(True)

    def _choose(self, item):
        # 1 回の操作で、押したことと決めたことの両方が知らされても、1 回だけ伝える
        if self.isVisible():
            self.close()
            self.chosen.emit(item.data(Qt.ItemDataRole.UserRole))

    def showEvent(self, event):
        super().showEvent(event)
        self.list.setFocus()


def row(*widgets):
    """横に並べる。"""
    box = QWidget()
    layout = QHBoxLayout(box)
    layout.setContentsMargins(0, 0, 0, 0)
    for widget in widgets:
        layout.addWidget(widget)
    layout.addStretch(1)
    return box


def plain(text="", **options):
    """制作データや AI が書いた文を、書式として解釈させずに示す。"""
    return QLabel(text, textFormat=Qt.TextFormat.PlainText, wordWrap=True, **options)


class Number(QSpinBox):
    """入力の途中では知らせない整数の欄。"""

    def __init__(self, low, high, value):
        super().__init__()
        self.setRange(low, high)
        self.setValue(value)
        self.setKeyboardTracking(False)
        self.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.setMinimumWidth(64)

    def wheelEvent(self, event):
        """画面を送るつもりのホイールで、値を変えない。"""
        event.ignore()


def scene_name(document):
    """名前。なければ ID。"""
    return document.data.get("name") or document.id


def prefab_words(model):
    """プレハブの一覧に示す (ID, 表示, 説明)。ID の順とし、同じ名前が並ぶときは、ID を添えて見分けられるようにする。"""
    names = [scene_name(document) for document in model.prefabs.values()]
    return [(id, f"{name}（{id}）" if names.count(name := scene_name(document)) > 1 else name, "\n".join(filter(None, (f"ID: {id}", document.data["memo"]))))
            for id, document in sorted(model.prefabs.items())]


def scene_tip(document):
    """種類、ID、説明を、1 行ずつ示す説明。"""
    return "\n".join(filter(None, (LABELS[document.kind], f"ID: {document.id}", document.data["memo"])))


def scene_label(document):
    """一覧で示すシーンの名前。"""
    name = document.data.get("name")
    return f"{document.id}　{name}" if name else document.id
