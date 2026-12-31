"""分割した画面の、境の位置。個人設定に保存し、次に起動したときに戻す。"""

from PySide6.QtCore import QEvent, QObject, Qt, QTimer

from ..adapters import settings
from .folding import FULL


class Rooms(QObject):
    """1 つの QSplitter の、領域の大きさ。

    first は、最初の大きさ。flexible は、ウィンドウの広さに合わせて伸び縮みする領域の番号で、None なら全体を同じ割合で変える。
    折り畳んだ領域（最大の大きさを決めたもの）は、その大きさのままとし、開いていたときの大きさを覚えておく。
    told は、覚えた大きさを受け取る関数。read と write は、大きさの読み方と当てはめ方を変えるときに渡す。
    """

    def __init__(self, split, name, first, flexible=None, told=None, read=None, write=None):
        super().__init__(split)
        self.split, self.name, self.first, self.flexible = split, name, list(first), flexible
        self.told, self.read, self.write = told, read or self._read, write or self._write
        self.sizes = settings.rooms(name, self.first)
        # ドラッグが落ち着いてから保存する
        self.timer = QTimer(self, singleShot=True, interval=300)
        self.timer.timeout.connect(self.save)
        split.splitterMoved.connect(self._moved)
        split.installEventFilter(self)
        self.apply()

    def apply(self):
        """保存した大きさに合わせる。ほかのタブで変えたものも、ここで揃う。"""
        if not self.timer.isActive():
            self.sizes = settings.rooms(self.name, self.first)
        if self.told:
            self.told(self.sizes)
        self.write(self.sizes)

    def save(self):
        if self.timer.isActive():
            self.timer.stop()
        settings.save_rooms(self.name, self.sizes)

    def eventFilter(self, _, event):
        if event.type() == QEvent.Type.Show:
            self.apply()
        elif event.type() == QEvent.Type.Hide and self.timer.isActive():
            # ほかのタブに替えたときと、ウィンドウを閉じたとき
            self.save()
        return False

    def _limits(self):
        """折り畳んだ領域の大きさ。開いているものは None とする。"""
        across = self.split.orientation() == Qt.Orientation.Horizontal
        found = [self.split.widget(index) for index in range(self.split.count())]
        limits = [widget.maximumWidth() if across else widget.maximumHeight() for widget in found]
        return [limit if limit < FULL else None for limit in limits]

    def _read(self, index):
        """境の両側だけを読む。ウィンドウが狭くて縮んでいるほかの領域は、覚えた大きさを保つ。"""
        now, limits = self.split.sizes(), self._limits()
        return [size if limit is None and (self.flexible is None or number in (index - 1, index)) else old
                for number, (size, limit, old) in enumerate(zip(now, limits, self.sizes))]

    def _write(self, sizes):
        whole = sum(self.split.sizes()) or sum(sizes)
        wanted = [size if limit is None else limit for size, limit in zip(sizes, self._limits())]
        if self.flexible is None:
            wanted = [round(size * whole / sum(wanted)) for size in wanted]
        else:
            wanted[self.flexible] = 0
            wanted[self.flexible] = max(0, whole - sum(wanted))
        self.split.setSizes(wanted)

    def _moved(self, _, index):
        self.sizes = self.read(index)
        if self.told:
            self.told(self.sizes)
        self.timer.start()
