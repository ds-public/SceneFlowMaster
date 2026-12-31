"""シーン編集のキャンバスのすぐ上の帯。解像度を示し、グリッドを選ぶ。"""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QWidget

from ..adapters import settings

MODES = dict(Fixed="固定", Variable="可変")


class GridBox(QComboBox):
    """グリッドの大きさ。ホイールでは変えない。"""

    def wheelEvent(self, event):
        event.ignore()


class CanvasBar(QWidget):
    # グリッドの大きさ。グリッドなしは 1
    chosen = Signal(int)

    def __init__(self):
        super().__init__(objectName="group")
        line = QHBoxLayout(self)
        line.setContentsMargins(6, 0, 6, 2)
        self.size = QLabel("", toolTip="プロジェクトの解像度です。「共通設定」で変えられます")
        self.grid = GridBox(toolTip="部品の位置と大きさを揃える、グリッドの大きさです。「グリッドなし」では、1 ピクセル単位で決められます\n"
                                    "Alt を押している間は揃えません。縮小していて線が細かくなりすぎるときは、線だけを示しません")
        for size in settings.GRIDS:
            self.grid.addItem(f"{size} × {size}" if size > 1 else "グリッドなし", size)
        self.grid.activated.connect(lambda _: self.chosen.emit(self.grid.currentData()))
        line.addWidget(self.size)
        line.addSpacing(16)
        line.addWidget(QLabel("グリッド"))
        line.addWidget(self.grid)
        line.addStretch(1)

    def show_values(self, resolution, grid):
        low = resolution.get("minSize") if resolution["mode"] == "Variable" else None
        words = [MODES[resolution["mode"]], *(["最小 {:g} × {:g}".format(*low)] if low else [])]
        self.size.setText("解像度　{:g} × {:g}（{}）".format(*resolution["size"], "、".join(words)))
        self.grid.setCurrentIndex(self.grid.findData(grid))
