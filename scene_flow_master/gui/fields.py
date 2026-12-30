"""値を 1 つずつ編集する欄。

変え終えたときに一度だけ知らせ、断られたら前の値に戻す。commit は、入力の途中の値を確定する。
"""

from decimal import Decimal

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox, QColorDialog, QComboBox, QDoubleSpinBox, QFormLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QWidget)

from .qt_dialogs import untouched


class _Field:
    """changed(値) が False を返したら、前の値に戻す。"""

    def begin(self, value, changed):
        self.known, self.changed, self.busy = value, changed, False
        self.load(value)

    def load(self, value):
        """知らせずに、値を示す。"""
        self.known = value
        self.busy = True
        try:
            self.put(value)
        finally:
            self.busy = False

    def commit(self):
        if self.busy:
            return
        value = self.take()
        if value == self.known:
            return
        before, self.known = self.known, value
        if self.changed(value) is False:
            self.load(before)


class Line(_Field, QLineEdit):
    def __init__(self, value, changed, tip="", hint="", most=100):
        super().__init__(toolTip=tip, placeholderText=hint, maxLength=most)
        self.begin(value, changed)
        self.editingFinished.connect(self.commit)

    def put(self, value):
        self.setText(value)

    def take(self):
        return self.text()


class Memo(_Field, QPlainTextEdit):
    def __init__(self, value, changed, tip="", hint=""):
        super().__init__(toolTip=tip, placeholderText=hint, tabChangesFocus=True)
        self.setFixedHeight(58)
        self.begin(value, changed)

    def put(self, value):
        self.setPlainText(value)

    def take(self):
        return self.toPlainText()[:4000]

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        if event.reason() != Qt.FocusReason.PopupFocusReason:
            self.commit()


class Choice(_Field, QComboBox):
    """options は (値, 表示) の並び。一覧にない値は、そのまま加えて示す。"""

    def __init__(self, options, value, changed, tip=""):
        super().__init__(toolTip=tip)
        self.setMinimumContentsLength(8)
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        for item, label in options:
            self.addItem(label, item)
        self.count_known = self.count()
        self.begin(value, changed)
        self.activated.connect(lambda _: self.commit())

    def index_of(self, value):
        return next((index for index in range(self.count()) if self.itemData(index) == value), -1)

    def put(self, value):
        while self.count() > self.count_known:
            self.removeItem(self.count() - 1)
        if self.index_of(value) < 0:
            self.addItem(f"{value}（ありません）" if value else "（選んでください）", value)
        self.setCurrentIndex(self.index_of(value))

    def take(self):
        return self.currentData()

    def wheelEvent(self, event):
        event.ignore()


class Check(_Field, QCheckBox):
    def __init__(self, text, value, changed, tip=""):
        super().__init__(text, toolTip=tip)
        self.begin(value, changed)
        self.toggled.connect(lambda _: self.commit())

    def put(self, value):
        self.setChecked(bool(value))

    def take(self):
        return self.isChecked()


class Real(_Field, QDoubleSpinBox):
    """小数点以下 3 桁までの数値。"""

    def __init__(self, low, high, value, changed, step=0.05, tip="", suffix=""):
        super().__init__(toolTip=tip, suffix=suffix)
        self.setDecimals(3)
        self.setRange(low, high)
        self.setSingleStep(step)
        self.setKeyboardTracking(False)
        self.begin(value, changed)
        self.valueChanged.connect(lambda _: self.commit())

    def put(self, value):
        self.setValue(float(value))

    def take(self):
        value = Decimal(str(round(self.value(), 3)))
        return int(value) if value == int(value) else value

    def textFromValue(self, value):
        return f"{value:.3f}".rstrip("0").rstrip(".")

    def wheelEvent(self, event):
        event.ignore()


class Tint(_Field, QPushButton):
    """#AARRGGBB の色。押すと、色を選ぶ画面を開く。"""

    def __init__(self, value, changed, tip="", choose=None):
        super().__init__(toolTip=tip)
        self.choose, self.now = choose or self.ask, value
        self.begin(value, changed)
        self.clicked.connect(self.pick)

    def put(self, value):
        self.now = value
        shown = QColor(value)
        words = "#000000" if shown.lightness() > 140 or shown.alpha() < 100 else "#FFFFFF"
        self.setText(value)
        self.setStyleSheet(f"background: {shown.name()}; color: {words};")

    def take(self):
        return self.now

    def ask(self):
        """Qt の画面は、作った色をレジストリに書くので、書く前の状態に戻す。"""
        way = QColorDialog.ColorDialogOption
        with untouched():
            found = QColorDialog.getColor(QColor(self.now), self, "色を選ぶ", way.ShowAlphaChannel | way.DontUseNativeDialog)
        return found.name(QColor.NameFormat.HexArgb).upper() if found.isValid() else None

    def pick(self):
        if found := self.choose():
            self.now = found
            self.commit()
            self.put(self.known)


class Form(QWidget):
    """見出しと欄を並べる。作り直さずに値だけを替えられるように、欄を名前で持つ。"""

    def __init__(self):
        super().__init__(objectName="group")
        self.lines = QFormLayout(self)
        self.lines.setContentsMargins(0, 0, 0, 0)
        self.lines.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.fields = {}

    def add(self, name, label, widget):
        self.fields[name] = widget
        widget.setObjectName(name)
        self.lines.addRow(label, widget) if label else self.lines.addRow(widget)
        return widget

    def load(self, values):
        for name, value in values.items():
            self.fields[name].load(value)


def head(text):
    return QLabel(text, objectName="title")
