"""アンカーを、9 つの点と、横、縦、全面の伸縮から選ぶ。"""

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QGridLayout, QPushButton, QWidget

from ..application.composing import SPOTS
from . import theme

ACROSS = dict(Low="左", Middle="中央", High="右", Stretch="横に伸ばす")
DOWN = dict(High="上", Middle="中央", Low="下", Stretch="縦に伸ばす")
SIDE = 22


def picture(across, down):
    """親の枠と、アンカーの位置を示す絵。"""
    ratio = 2
    found = QPixmap(SIDE * ratio, SIDE * ratio)
    found.setDevicePixelRatio(ratio)
    found.fill(Qt.GlobalColor.transparent)
    painter = QPainter(found)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(theme.color("weak"), 1))
    frame = QRectF(2, 2, SIDE - 4, SIDE - 4)
    painter.drawRect(frame)
    x, y = ([float(value) for value in SPOTS[name][:2]] for name in (across, down))
    left, right = (frame.left() + value * frame.width() for value in x)
    top, bottom = (frame.bottom() - value * frame.height() for value in y[::-1])
    color = QColor(theme.color("accent"))
    painter.setPen(QPen(color, 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    if (left, top) == (right, bottom):
        painter.drawPoint(QPointF(left, top))
    elif left == right or top == bottom:
        painter.drawLine(QPointF(left, top), QPointF(right, bottom))
    else:
        faint = QColor(color)
        faint.setAlpha(110)
        painter.fillRect(frame, faint)
    painter.end()
    return QIcon(found)


class AnchorPicker(QWidget):
    # (横, 縦) の選択肢の名前
    picked = Signal(str, str)

    def __init__(self):
        super().__init__(objectName="group")
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(2)
        self.buttons = {}
        for row, down in enumerate(DOWN):
            for column, across in enumerate(ACROSS):
                words = ACROSS[across] if down == across == "Middle" else f"横: {ACROSS[across]}　縦: {DOWN[down]}"
                made = QPushButton(picture(across, down), "", checkable=True, toolTip=f"親の中の基準を変えます\n{words}")
                made.setIconSize(QSize(SIDE, SIDE))
                made.setFixedSize(SIDE + 10, SIDE + 8)
                # 右側の 1 行の欄に合わせて、低くならないようにする。枠の分を除く
                made.setStyleSheet(f"padding: 0; min-height: {SIDE + 6}px;")
                made.clicked.connect(lambda _, names=(across, down): self.pick(names))
                self.buttons[across, down] = made
                grid.addWidget(made, row, column)
        grid.setColumnStretch(4, 1)
        self.now = None, None

    def pick(self, names):
        self.show_anchor(self.now)
        self.picked.emit(*names)

    def show_anchor(self, names):
        self.now = names
        for key, made in self.buttons.items():
            made.setChecked(key == names)
