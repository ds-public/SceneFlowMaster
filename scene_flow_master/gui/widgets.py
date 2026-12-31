"""いくつかの画面で使う部品。"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSpinBox, QVBoxLayout, QWidget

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
    """表示名。なければ ID。"""
    return document.data.get("name") or document.id


def scene_label(document):
    """一覧で示すシーンの名前。"""
    name = document.data.get("name")
    return f"{document.id}　{name}" if name else document.id
