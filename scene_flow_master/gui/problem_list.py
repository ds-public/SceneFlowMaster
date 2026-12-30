"""検証の問題の一覧。押すと、該当する箇所へ移る。"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

from . import theme

ROLE = Qt.ItemDataRole.UserRole


def place_text(problem):
    place = problem.place
    parts = [place.get("scene") or place.get("file"), place.get("element"), place.get("path")]
    return " / ".join(str(part) for part in parts if part)


class ProblemList(QWidget):
    # 押した問題
    located = Signal(object)

    def __init__(self):
        super().__init__(objectName="panel")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 6)
        line = QHBoxLayout()
        self.title = QLabel("検証", objectName="title")
        self.errors_box = QCheckBox("エラー", checked=True, toolTip="エラーを示します。残っていると、指示書を出力できません")
        self.warnings_box = QCheckBox("警告", checked=True, toolTip="警告を示します。残っていても、指示書を出力できます")
        line.addWidget(self.title)
        line.addStretch(1)
        for box in (self.errors_box, self.warnings_box):
            box.toggled.connect(lambda _: self.fill())
            line.addWidget(box)
        layout.addLayout(line)
        self.list = QListWidget(toolTip="押すと、問題のある箇所へ移ります")
        self.list.itemClicked.connect(self.pick)
        self.list.itemActivated.connect(self.pick)
        layout.addWidget(self.list)
        self.errors, self.warnings, self.hidden = [], [], 0

    def show_problems(self, errors, warnings, hidden):
        self.errors, self.warnings, self.hidden = errors, warnings, hidden
        self.fill()

    def fill(self):
        more = f"、抑制中 {self.hidden} 件" if self.hidden else ""
        self.title.setText(f"検証　エラー {len(self.errors)} 件、警告 {len(self.warnings)} 件{more}")
        self.list.clear()
        for on, items, label, color in ((self.errors_box, self.errors, "エラー", QColor("#E5484D")),
                                        (self.warnings_box, self.warnings, "警告", theme.color("warning"))):
            for problem in items if on.isChecked() else ():
                place = place_text(problem)
                row = QListWidgetItem(f"{label}　{problem.message}" + (f"　（{place}）" if place else ""))
                row.setForeground(color)
                row.setToolTip(f"{problem.message}\n{place}\n{problem.code}")
                row.setData(ROLE, problem)
                self.list.addItem(row)

    def pick(self, row):
        self.located.emit(row.data(ROLE))
