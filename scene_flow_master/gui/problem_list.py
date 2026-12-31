"""検証の問題の一覧。押すと、該当する箇所へ移る。警告の抑制と、その取り消しも受け付ける。"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QListWidget, QListWidgetItem, QMenu, QPushButton, QVBoxLayout, QWidget

from ..adapters import settings
from ..core.problem import Problem
from . import theme
from .tips import attach
from .widgets import Fold

# Qt の、大きさを制限しない値
QWIDGETSIZE_MAX = 16777215
ROLE = Qt.ItemDataRole.UserRole
OUTSIDE = "シーンに属さない警告は、抑制できません"


def place_text(place):
    parts = [place.get("scene") or place.get("file"), place.get("element"), place.get("path")]
    return " / ".join(str(part) for part in parts if part)


class ProblemList(QWidget):
    """host は主画面。entries は library.suppressions の結果。"""

    # 押した問題
    located = Signal(object)

    def __init__(self, host, foldable=True):
        super().__init__(objectName="panel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        # foldable でなければ、見出しを示さず、常に開いておく
        self.host, self.foldable = host, foldable
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 6)
        line = QHBoxLayout()
        self.title = Fold("検証", settings.flow_problems() or not foldable, "押すと、検証の一覧を折り畳むか、開きます")
        self.title.switched.connect(self.show_opened)
        self.title.setVisible(foldable)
        self.errors_box = QCheckBox("エラー", checked=True, toolTip="エラーを示します。残っていると、指示書を出力できません")
        self.warnings_box = QCheckBox("警告", checked=True, toolTip="警告を示します。残っていても、指示書を出力できます")
        self.hidden_box = QCheckBox("抑制中", checked=False, toolTip="理由を書いて抑制した警告を示します")
        self.suppress_button = QPushButton("抑制…", toolTip="")
        self.suppress_button.clicked.connect(self.suppress)
        self.reason_button = QPushButton("理由を変える…", toolTip="選んだ抑制の、理由を変えます")
        self.reason_button.clicked.connect(self.change_reason)
        line.addWidget(self.title)
        line.addStretch(1)
        for box in (self.errors_box, self.warnings_box, self.hidden_box):
            box.toggled.connect(lambda _: self.fill())
            line.addWidget(box)
        line.addWidget(self.suppress_button)
        line.addWidget(self.reason_button)
        layout.addLayout(line)
        self.list = QListWidget(toolTip="押すと、問題のある箇所へ移ります。警告は、右クリックで抑制できます")
        self.list.itemClicked.connect(self.pick)
        self.list.itemActivated.connect(self.pick)
        self.list.currentItemChanged.connect(lambda *_: self.show_buttons())
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self.show_menu)
        layout.addWidget(self.list)
        self.errors, self.warnings, self.entries, self.rows = [], [], [], []
        self.show_buttons()
        self.show_opened(self.title.opened)

    def show_opened(self, on):
        """折り畳んだら、件数を示す見出しだけを残す。"""
        if self.foldable and on != settings.flow_problems():
            settings.save(flowProblems=on)
        for widget in (self.errors_box, self.warnings_box, self.hidden_box, self.suppress_button, self.list):
            widget.setVisible(on)
        self.show_buttons()
        self.setMaximumHeight(QWIDGETSIZE_MAX if on else self.minimumSizeHint().height())

    def show_problems(self, errors, warnings, entries):
        self.errors, self.warnings, self.entries = errors, warnings, entries
        self.fill()

    def fill(self):
        many = len({id(problem) for *_, problems in self.entries for problem in problems})
        more = f"、抑制中 {many} 件" if many else ""
        self.title.show_words(f"検証　エラー {len(self.errors)} 件、警告 {len(self.warnings)} 件{more}")
        self.hidden_box.setText(f"抑制中（{len(self.entries)}）" if self.entries else "抑制中")
        self.list.clear()
        self.rows = []
        for on, items, label, color in ((self.errors_box, self.errors, "エラー", QColor("#E5484D")),
                                        (self.warnings_box, self.warnings, "警告", theme.color("warning"))):
            for problem in items if on.isChecked() else ():
                self.add(f"{label}　{problem.message}", problem, color, None)
        for entry in self.entries if self.hidden_box.isChecked() else ():
            scene, _, item, problems = entry
            reason = f"理由: {item['reason']}"
            for problem in problems:
                self.add(f"抑制中　{problem.message}　{reason}", problem, theme.color("weak"), entry)
            if not problems:
                # 原因がなくなったものも、取り消せるように示す
                place = dict(scene=scene) | ({"element": item["element"]} if "element" in item else {})
                self.add(f"抑制中　{item['code']}（今は出ていない）　{reason}", Problem(item["code"], item["code"], **place), theme.color("weak"), entry)
        self.show_buttons()

    def add(self, text, problem, color, entry):
        place = place_text(problem.place)
        row = QListWidgetItem(text + (f"　（{place}）" if place else ""))
        row.setForeground(color)
        row.setToolTip("\n".join(filter(None, (problem.message, place, problem.code, entry and f"抑制の理由: {entry[2]['reason']}"))))
        row.setData(ROLE, len(self.rows))
        self.rows.append((problem, entry))
        self.list.addItem(row)

    @property
    def current(self):
        """選んでいる (問題, 抑制)。"""
        row = self.list.currentItem()
        return self.rows[row.data(ROLE)] if row else (None, None)

    def pick(self, row):
        self.located.emit(self.rows[row.data(ROLE)][0])

    # ---- 抑制

    def refusal(self):
        """抑制できない理由。できれば空とする。"""
        problem, _ = self.current
        if problem is None:
            return "一覧から、警告を選んでください"
        if any(problem is item for item in self.errors):
            return "エラーは、抑制できません。直してください"
        return "" if problem.place.get("scene") else OUTSIDE

    def show_buttons(self):
        _, entry = self.current
        self.reason_button.setVisible(entry is not None and self.title.opened)
        self.suppress_button.setText("抑制をやめる" if entry else "抑制…")
        reason = "" if entry else self.refusal()
        self.suppress_button.setEnabled(not reason)
        self.suppress_button.setToolTip(reason or ("選んだ抑制を取り消し、ふたたび警告として示します" if entry else "選んだ警告が意図したものなら、理由を書いて、示さないようにします"))

    def suppress(self):
        problem, entry = self.current
        self.host.guard(lambda: self.host.drop_suppression(*entry[:2]) if entry else self.host.suppress(problem))

    def change_reason(self):
        _, entry = self.current
        self.host.guard(lambda: self.host.change_reason(*entry[:3]))

    def show_menu(self, spot):
        row = self.list.itemAt(spot)
        if row is None:
            return
        self.list.setCurrentItem(row)
        problem, entry = self.current
        menu = QMenu(self)
        menu.addAction("ここへ移る").triggered.connect(lambda _: self.located.emit(problem))
        menu.actions()[-1].setToolTip("問題のある箇所を選びます")
        action = menu.addAction(self.suppress_button.text())
        action.setEnabled(self.suppress_button.isEnabled())
        action.setToolTip(self.suppress_button.toolTip())
        action.triggered.connect(lambda _: self.suppress())
        if entry:
            action = menu.addAction("理由を変える…")
            action.setToolTip(self.reason_button.toolTip())
            action.triggered.connect(lambda _: self.change_reason())
        attach(menu)
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(self.list.viewport().mapToGlobal(spot))
