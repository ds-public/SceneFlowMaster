"""ステートグラフの左の一覧と、ステート編集のキャンバスの上の帯。"""

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QCheckBox, QComboBox, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMenu, QVBoxLayout, QWidget

from ..application import stating
from ..core import states
from . import theme
from .fields import head
from .flow_inspector import button, line
from .scene_list import ICON
from .state_icons import WIDE, row_icon
from .tips import attach

ROLE = Qt.ItemDataRole.UserRole
# 「共通」を表す値
SHARED = ""


class StateList(QWidget):
    """ステートグラフの左の一覧。desk は、シーン編集の画面。"""

    def __init__(self, desk):
        super().__init__(objectName="panel")
        self.desk, self.rows = desk, None
        self.list = QListWidget(toolTip="押すと、ステートを選びます。ダブルクリックで、そのステートを編集します\n右クリックで、名前の変更や複製などができます")
        self.list.setAlternatingRowColors(True)
        self.list.setIconSize(QSize(WIDE, ICON))
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        # 押し続けても、並びの途中のものを選ばないようにする
        self.list.itemClicked.connect(lambda item: desk.choose_state(item.data(ROLE)))
        self.list.itemActivated.connect(lambda item: desk.open_state(item.data(ROLE)))
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self.show_menu)
        self.up, self.down = button("上へ", "選んだステートを、一覧の 1 つ上へ動かします", lambda: desk.move_state(-1)), button("下へ", "選んだステートを、一覧の 1 つ下へ動かします", lambda: desk.move_state(1))
        column = QVBoxLayout(self)
        column.setContentsMargins(8, 6, 8, 6)
        column.addWidget(head("ステート"))
        column.addWidget(self.list, 1)
        column.addWidget(line(button("追加", "ステートを追加します", desk.add_state), self.up, self.down))

    def show_states(self, document, chosen):
        machine, rows = states.machine(document), []
        for state in machine["states"] if machine else ():
            first = state["id"] == machine["initial"]
            rows.append((state["id"], state["name"] or state["id"], "\n".join(filter(None, (
                f"ID: {state['id']}", "最初のステートです" if first else "", "遷移元の表示を残します" if state["keepCaller"] else "", state["memo"]))), first, theme.current))
        self.list.blockSignals(True)
        # 同じ内容なら、作り直さない。作り直すと、ダブルクリックの 2 回目が届かない
        if rows != self.rows:
            self.rows, place = rows, self.list.verticalScrollBar().value()
            self.list.clear()
            for id, text, tip, first, _ in rows:
                item = QListWidgetItem(row_icon(first), text)
                item.setData(ROLE, id)
                item.setToolTip(tip)
                self.list.addItem(item)
            self.list.verticalScrollBar().setValue(place)
        names = [id for id, *_ in rows]
        self.list.setCurrentRow(names.index(chosen) if chosen in names else -1)
        self.list.blockSignals(False)
        if self.list.currentItem():
            self.list.scrollToItem(self.list.currentItem())
        self.up.setEnabled(chosen in names and names[0] != chosen)
        self.down.setEnabled(chosen in names and names[-1] != chosen)

    def show_menu(self, spot):
        item = self.list.itemAt(spot)
        menu, desk = QMenu(self), self.desk
        if item:
            desk.fill_state_menu(menu, item.data(ROLE))
            menu.addSeparator()
        entry = menu.addAction("ステートを追加…")
        entry.setToolTip("ステートを、一覧の最後に追加します")
        entry.triggered.connect(lambda _: desk.add_state())
        attach(menu)
        desk.host.hold(lambda: menu.exec(self.list.viewport().mapToGlobal(spot)))
        menu.deleteLater()


class StateBar(QWidget):
    """編集しているステートの名前、遷移元、示さない部品と、カーソルの移動先の示し方。"""

    # 遷移元のステートの ID か None
    called = Signal(object)
    faded = Signal(bool)
    pointed = Signal(bool)

    def __init__(self):
        super().__init__(objectName="group")
        row = QHBoxLayout(self)
        row.setContentsMargins(6, 0, 6, 2)
        self.title = QLabel("", objectName="title")
        self.label, self.callers = QLabel("遷移元"), QComboBox(toolTip="背後に残す表示を、どのステートから移ったときのものにするかです。データは変わりません")
        self.callers.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.callers.activated.connect(lambda _: self.called.emit(self.callers.currentData()))
        self.faint = QCheckBox("非表示を薄く示す", toolTip="このステートで示さない部品も、薄く示します。重なりを確かめるために使います。データは変わりません")
        self.faint.toggled.connect(self.faded)
        row.addWidget(self.title)
        self.arrows = QCheckBox("カーソルの移動先を示す", toolTip="このステートでの、コンソール操作のカーソルの移動先を、矢印で示します。移動先の指定は、シーン編集の「カーソルの移動」で変えます")
        self.arrows.toggled.connect(self.pointed)
        for widget in (self.label, self.callers, self.faint, self.arrows):
            row.addSpacing(8)
            row.addWidget(widget)
        row.addStretch(1)

    def show_state(self, model, document, state, calls, arrows):
        """state が None なら、何も示さない。"""
        self.setVisible(state is not None)
        if state is None:
            return
        self.arrows.blockSignals(True)
        self.arrows.setChecked(arrows)
        self.arrows.blockSignals(False)
        self.title.setText("共通（どのステートでも示すもの）" if state == SHARED else f"ステート: {stating.word(document, state)}")
        keeping = bool(state) and states.find(document, state)["keepCaller"]
        for widget in (self.label, self.callers):
            widget.setVisible(keeping)
        if keeping:
            known, found = stating.callers(model, document, state)
            self.callers.clear()
            for id in [*([] if known else [None]), *found]:
                self.callers.addItem(stating.word(document, id) if id else "なし", id)
            self.callers.setCurrentIndex(max(0, self.callers.findData(calls[-1] if calls else None)))
