"""縦に並べた、見出しを押すと折り畳める領域。"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QSizePolicy, QSplitter, QVBoxLayout, QWidget

from .widgets import Fold


class Shelves(QSplitter):
    # (名前, 開いたか)
    switched = Signal(str, bool)

    def __init__(self, entries):
        """entries は、(名前, 見出し, 見出しの説明, 中身, 高さ) の並び。"""
        super().__init__(Qt.Orientation.Vertical, childrenCollapsible=False)
        self.boxes, self.folds, self.bodies, self.rooms = {}, {}, {}, {}
        # 今の画面では示さないもの
        self.absent = set()
        for name, title, tip, body, room in entries:
            box = QWidget(objectName="panel")
            column = QVBoxLayout(box)
            column.setContentsMargins(8, 6, 8, 6)
            fold = Fold(title, True, tip)
            column.addWidget(fold)
            column.addWidget(body, 1)
            fold.switched.connect(lambda on, name=name: self._switch(name, on))
            self.boxes[name], self.folds[name], self.bodies[name], self.rooms[name] = box, fold, body, room
            self.addWidget(box)
        # すべて畳んだときだけ、下の余りを埋める
        self.rest = QWidget()
        self.addWidget(self.rest)
        self.rest.hide()
        self.setSizes([*self.rooms.values(), 0])
        self.splitterMoved.connect(lambda *_: self._keep())

    def opened(self, name):
        return self.folds[name].opened

    def _free(self, name):
        """高さを変えられるか。"""
        return self.opened(name) and name not in self.absent

    def show_only(self, names):
        """並べるものを変える。"""
        absent = self.boxes.keys() - set(names)
        if absent != self.absent:
            self.absent = absent
            for name, box in self.boxes.items():
                box.setVisible(name not in absent)
            self._share()

    def _keep(self):
        """開いているものの高さを、畳んだ後に戻せるように覚える。"""
        for name, size in zip(self.boxes, self.sizes()):
            if self._free(name) and size:
                self.rooms[name] = size

    def show_rooms(self, rooms):
        """高さの割合を変える。"""
        if rooms != self.rooms:
            self.rooms = dict(rooms)
            self._share()

    def _switch(self, name, on):
        self._show(name, on)
        self.switched.emit(name, on)

    def show_opened(self, name, on):
        """知らせずに、開くか畳む。"""
        if on != self.opened(name):
            fold = self.folds[name]
            fold.opened = on
            fold.show_words(fold.words)
            self._show(name, on)

    def _show(self, name, on):
        self.bodies[name].setVisible(on)
        # 畳んだものは、見出しの高さだけとする
        self.boxes[name].setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred if on else QSizePolicy.Policy.Fixed)
        self.boxes[name].layout().activate()
        self._share()

    def _share(self):
        self.rest.setVisible(not any(self._free(name) for name in self.folds))
        heads = [0 if name in self.absent else box.minimumSizeHint().height() for name, box in self.boxes.items()]
        left = max(0, self.height() - sum(head for name, head in zip(self.boxes, heads) if not self._free(name)))
        whole = sum(room for name, room in self.rooms.items() if self._free(name)) or 1
        self.setSizes([*(round(left * self.rooms[name] / whole) if self._free(name) else head for name, head in zip(self.boxes, heads)), left if whole == 1 else 0])
