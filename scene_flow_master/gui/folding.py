"""分割した画面の、右と下の領域の折り畳み。"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QSizePolicy, QStackedWidget, QTabWidget, QWidget

FULL = 16777215
SIDE = 16


class SideBox(QWidget):
    """左端の帯を押すと、右へ折り畳める領域。横に分ける QSplitter の、最後に置く。"""

    # 帯を押して、開いたか
    switched = Signal(bool)

    def __init__(self, body, room, shut_tip, open_tip):
        """room は、開いたときの幅。shut_tip と open_tip は、開いている間と、畳んでいる間の帯の説明。"""
        super().__init__()
        self.body, self.room, self.tips = body, room, (open_tip, shut_tip)
        frame = QHBoxLayout(self)
        frame.setContentsMargins(0, 0, 0, 0)
        frame.setSpacing(2)
        self.button = QPushButton(objectName="side", focusPolicy=Qt.FocusPolicy.NoFocus)
        self.button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        self.button.setFixedWidth(SIDE)
        self.button.clicked.connect(lambda: self.open(not self.opened))
        frame.addWidget(self.button)
        frame.addWidget(body, 1)
        self.opened = True
        self._mark(True)

    def _mark(self, on):
        self.opened = on
        self.body.setVisible(on)
        self.button.setText("▶" if on else "◀")
        self.button.setToolTip(self.tips[on])
        self.setMaximumWidth(FULL if on else SIDE)

    def show_opened(self, on):
        """知らせずに、開くか畳む。開いたときは、前の幅に戻す。"""
        if on == self.opened:
            return
        *others, middle, side = self.splitter.sizes()
        if not on and side > SIDE:
            self.room = side
        self._mark(on)
        room = self.room if on else SIDE
        self.splitter.setSizes([*others, max(0, middle + side - room), room])

    def open(self, on):
        self.show_opened(on)
        self.switched.emit(on)

    @property
    def splitter(self):
        return self.parentWidget()


class FoldTabs(QTabWidget):
    """見出しの左の印を押すと、見出しだけを残して畳めるタブ。縦に分ける QSplitter の、最後に置く。"""

    switched = Signal(bool)
    # 開閉の表示が変わる直前。畳むときに、shelf へ残すものを移す
    turning = Signal(bool)

    def __init__(self, room, tip):
        super().__init__()
        self.room, self.opened = room, True
        self.button = QPushButton("▼", objectName="side", focusPolicy=Qt.FocusPolicy.NoFocus, toolTip=tip)
        self.button.setFixedSize(26, 24)
        self.button.clicked.connect(lambda: self.open(not self.opened))
        # Qt は、隅に置いたものの sizeHint で場所を空けるため、余白を含む箱に入れる
        corner = QWidget()
        room = QHBoxLayout(corner)
        room.setContentsMargins(0, 0, 4, 2)
        room.addWidget(self.button)
        self.setCornerWidget(corner, Qt.Corner.TopLeftCorner)
        # 畳んでいる間だけ、見出しの右に示すもの
        self.shelf = QWidget()
        # 見出しの高さに収める
        self.shelf.setProperty("tight", True)
        line = QHBoxLayout(self.shelf)
        # Qt は隅に置いたものを 1 ピクセル上にずらすため、その分を空ける
        line.setContentsMargins(4, 1, 4, 0)
        self.setCornerWidget(self.shelf, Qt.Corner.TopRightCorner)
        self.shelf.hide()
        # 畳んだまま見出しを押したら、その内容を開く
        self.tabBarClicked.connect(lambda index: self.open(True) if index >= 0 and not self.opened else None)

    @property
    def head(self):
        """見出しだけの高さ。"""
        shelf = 0 if self.opened else self.shelf.sizeHint().height()
        return max(self.tabBar().sizeHint().height(), self.button.height() + 2, shelf) + 2

    def show_opened(self, on):
        """知らせずに、開くか畳む。開いたときは、前の高さに戻す。"""
        if on == self.opened:
            return
        split = self.parentWidget()
        above, below = split.sizes()
        if not on and below > self.head:
            self.room = below
        self.opened = on
        self.turning.emit(on)
        self.shelf.setVisible(not on)
        self.button.setText("▼" if on else "▶")
        self.findChild(QStackedWidget).setVisible(on)
        self.setMaximumHeight(FULL if on else self.head)
        room = self.room if on else self.head
        split.setSizes([max(0, above + below - room), room])

    def open(self, on):
        self.show_opened(on)
        self.switched.emit(on)
