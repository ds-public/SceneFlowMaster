"""値を 1 つずつ編集する欄。

変え終えたときに一度だけ知らせ、断られたら前の値に戻す。commit は、入力の途中の値を確定する。
"""

from decimal import Decimal

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox, QColorDialog, QComboBox, QDoubleSpinBox, QFormLayout, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QSizePolicy, QWidget)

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


class Several(QWidget):
    """横に並べた、いくつかの数値。changed には、すべての値の一覧を渡す。marks は、欄ごとの短い見出し。"""

    def __init__(self, marks, values, changed, low=-100000, high=100000, step=1, tip="", tips=(), digits=3):
        super().__init__(objectName="group")
        self.changed = changed
        # 4 つなら、2 つずつ 2 段に並べる
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(3)
        self.parts = []
        for index, (mark, value) in enumerate(zip(marks, values)):
            row, column = divmod(index, 2 if len(marks) == 4 else len(marks))
            if mark:
                grid.addWidget(QLabel(mark), row, column * 2)
            part = Real(low, high, value, lambda value, index=index: self.store(index, value), step, tips[index] if tips else tip)
            part.setDecimals(digits)
            part.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
            part.setMinimumWidth(40)
            self.parts.append(part)
            grid.addWidget(part, row, column * 2 + 1)
            grid.setColumnStretch(column * 2 + 1, 1)

    @property
    def known(self):
        return [part.known for part in self.parts]

    def store(self, index, value):
        return self.changed([value if number == index else part.known for number, part in enumerate(self.parts)])

    def load(self, values):
        for part, value in zip(self.parts, values):
            part.load(value)

    def commit(self):
        for part in self.parts:
            part.commit()


class Maybe(QWidget):
    """指定しなければ既定を使う値。印を付けると、make(値, changed) で作った欄で入力する。"""

    def __init__(self, value, changed, make, first, text="指定する", tip=""):
        super().__init__(objectName="group")
        self.changed, self.first = changed, first
        line = QHBoxLayout(self)
        line.setContentsMargins(0, 0, 0, 0)
        self.box = Check(text, value is not None, self.switch, tip or "外すと、既定の値を使います")
        self.inner = make(first if value is None else value, changed)
        line.addWidget(self.box)
        line.addWidget(self.inner, 1)
        self.load(value)

    @property
    def known(self):
        return self.inner.known if self.box.isChecked() else None

    def switch(self, on):
        return self.changed(self.inner.known if on else None)

    def load(self, value):
        self.box.load(value is not None)
        self.inner.setEnabled(value is not None)
        self.inner.load(self.first if value is None else value)

    def commit(self):
        self.inner.commit()


class Tint(_Field, QPushButton):
    """#AARRGGBB の色。押すと、色を選ぶ画面を開く。"""

    def __init__(self, value, changed, tip="", choose=None):
        super().__init__(toolTip=tip)
        # loose なら、今と同じ色を選んだときも知らせる
        self.choose, self.now, self.loose = choose or self.ask, value, False
        self.begin(value, changed)
        self.clicked.connect(self.pick)

    def put(self, value):
        self.now = value
        shown = QColor(value)
        words = "#000000" if shown.lightness() > 140 else "#FFFFFF"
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
            before = self.known
            if found != before or self.loose:
                self.known = found
                if self.changed(found) is False:
                    self.known = before
            self.put(self.known)


# 編集画面の右側（tight を付けた領域）の、行の間
TIGHT = 5


class Form(QWidget):
    """見出しと欄を並べる。作り直さずに値だけを替えられるように、欄を名前で持つ。"""

    def __init__(self):
        super().__init__(objectName="group")
        self.lines = QFormLayout(self)
        self.lines.setContentsMargins(0, 0, 0, 0)
        self.lines.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.fields = {}

    def showEvent(self, event):
        super().showEvent(event)
        # 編集画面の右側では、行の間も詰める
        parent = self.parentWidget()
        while parent is not None and not parent.property("tight"):
            parent = parent.parentWidget()
        if parent is not None:
            self.lines.setVerticalSpacing(TIGHT)

    def add(self, name, label, widget):
        self.fields[name] = widget
        widget.setObjectName(name)
        self.lines.addRow(label, widget) if label else self.lines.addRow(widget)
        return widget

    def load(self, values):
        for name, value in values.items():
            self.fields[name].load(value)


class Caption(QWidget):
    """右側の一番上に置く、何の情報かを示す見出し。"""

    def __init__(self):
        super().__init__(objectName="caption")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        line = QHBoxLayout(self)
        line.setContentsMargins(8, 5, 8, 5)
        line.setSpacing(6)
        self.mark, self.label, self.words = QLabel(), QLabel(textFormat=Qt.TextFormat.PlainText), ""
        # 長い名前でも、右側の幅を広げない
        self.label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        line.addWidget(self.mark)
        line.addWidget(self.label, 1)

    def show_words(self, icon, text):
        """icon がなければ、文だけを示す。"""
        self.mark.setVisible(icon is not None)
        if icon:
            self.mark.setPixmap(icon.pixmap(QSize(16, 16), self.devicePixelRatioF()))
        self.words = text
        self._fit()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def _fit(self):
        """収まらない文は、終わりの「のプロパティ」を残して、途中を省く。全体は TIPS で示す。"""
        self.label.ensurePolished()
        room, metrics = self.label.contentsRect().width() - 4, self.label.fontMetrics()
        shown, end = self.words, "のプロパティ"
        if metrics.horizontalAdvance(shown) > room:
            shown = metrics.elidedText(shown.removesuffix(end), Qt.TextElideMode.ElideRight, max(0, room - metrics.horizontalAdvance(end))) + end
        self.label.setText(shown)
        self.label.setToolTip(self.words if shown != self.words else "")


def head(text):
    return QLabel(text, objectName="title")
