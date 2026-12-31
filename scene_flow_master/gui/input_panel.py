"""入力の割り当ての編集。documents/05-GuiSpecification.md 第 9 章。"""

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView, QDialogButtonBox, QGridLayout, QHeaderView, QMenu, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from .desk import show_places
from .fields import Form, Line, head
from .flow_inspector import button, line
from .gamepad import Gamepad
from .preview_canvas import KEYS
from .scene_dialogs import NameDialog
from .tips import Dialog, attach
from .widgets import plain

BUTTONS = dict(
    South="下のボタン", East="右のボタン", West="左のボタン", North="上のボタン", LeftShoulder="左の肩ボタン", RightShoulder="右の肩ボタン",
    LeftTrigger="左のトリガー", RightTrigger="右のトリガー", Start="スタート", Select="セレクト", DPadUp="十字キーの上", DPadDown="十字キーの下",
    DPadLeft="十字キーの左", DPadRight="十字キーの右", LeftStickUp="左スティックの上", LeftStickDown="左スティックの下", LeftStickLeft="左スティックの左",
    LeftStickRight="左スティックの右")
ARROWS = dict(Up="↑", Down="↓", Left="←", Right="→")
GROUPS = (("文字", lambda key: len(key) == 1 and key.isalpha()), ("数字", lambda key: len(key) == 1 and key.isdigit()),
          ("ファンクションキー", lambda key: key[0] == "F" and key[1:].isdigit()), ("そのほか", lambda key: True))


def label_of(group, name):
    return ARROWS.get(name, name) if group == "keys" else BUTTONS[name]


class PressDialog(Dialog):
    """押したキーか、ゲームパッドのボタンを受け取る。answer は (keys か buttons, 名前)。"""

    def __init__(self, parent, pad=None):
        super().__init__(parent)
        self.setWindowTitle("押して追加")
        self.setMinimumWidth(380)
        self.answer, self.pad = None, pad or Gamepad()
        # 開いたときに押していたボタンは、離すまで数えない
        self.before = self.pad.read()
        column = QVBoxLayout(self)
        column.addWidget(plain("割り当てたいキーか、ゲームパッドのボタンを押してください。\n\nEsc や Enter も割り当てられます。やめるときは、下のボタンを押してください。"))
        self.notice = plain(objectName="warning")
        column.addWidget(self.notice)
        buttons = QDialogButtonBox()
        cancel = buttons.addButton("やめる", QDialogButtonBox.ButtonRole.RejectRole)
        # キーを、ボタンに取られないようにする
        cancel.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        cancel.setAutoDefault(False)
        buttons.rejected.connect(self.reject)
        column.addWidget(buttons)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.timer = QTimer(self, interval=30)
        self.timer.timeout.connect(self.look)
        self.timer.start()

    def event(self, event):
        # Tab は、フォーカスの移動に使われる前に受け取る
        if event.type() == QEvent.Type.KeyPress and event.key() in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
            self.keyPressEvent(event)
            return True
        return super().event(event)

    def keyPressEvent(self, event):
        if name := KEYS.get(event.key()):
            self.finish("keys", name)
        else:
            self.notice.setText("このキーは、割り当てに使えません")

    def look(self):
        now = self.pad.read()
        if new := sorted(now - self.before):
            self.finish("buttons", new[0])
        self.before = now

    def finish(self, group, name):
        if self.answer is None:
            self.timer.stop()
            self.answer = group, name
            self.accept()


class Chips(QWidget):
    """割り当てたものを並べる。押すと外す。"""

    def __init__(self, group, removed):
        super().__init__(objectName="group")
        self.group, self.removed, self.names = group, removed, None
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(4)

    def show_names(self, names):
        if names == self.names:
            return
        self.names = list(names)
        while item := self.grid.takeAt(0):
            item.widget().hide()
            item.widget().deleteLater()
        many = 4 if self.group == "keys" else 2
        for index, name in enumerate(names):
            made = button(f"{label_of(self.group, name)}　×", "押すと、この割り当てを外します", lambda name=name: self.removed(self.group, name))
            self.grid.addWidget(made, index // many, index % many)
            made.show()
        if not names:
            self.grid.addWidget(plain("割り当てていません", objectName="weak"), 0, 0)
        attach(self)


class InputPanel(QWidget):
    """desk は CommonPage。"""

    def __init__(self, desk):
        super().__init__(objectName="group")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.desk, self.id, self.pad = desk, "Submit", None
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        self.table = QTableWidget(0, 4, toolTip="押すと、下で割り当てを変えられます")
        self.table.setHorizontalHeaderLabels(["入力", "名前", "キーボード", "ゲームパッド"])
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.itemSelectionChanged.connect(self.pick)
        column.addWidget(self.table, 1)
        column.addWidget(button("入力を追加", "このプロジェクトだけの、新しい入力を追加します", self.add))
        self.title = head("")
        column.addWidget(self.title)
        self.form = Form()
        self.form.add("name", "名前", Line("", lambda value: self.set("入力の名前を変える", name=value), "一覧に示す名前です。日本語を使えます"))
        self.chips, self.menus = {}, {}
        for group, title, tip in (("keys", "キーボード", "一覧から、割り当てるキーを選びます"), ("buttons", "ゲームパッド", "一覧から、割り当てるボタンを選びます。機種によって刻印が違うため、位置で示します")):
            chips = self.chips[group] = Chips(group, self.remove)
            menu = self.menus[group] = QMenu(self)
            menu.aboutToShow.connect(lambda group=group: self.fill(group))
            choose = QPushButton("一覧から追加", toolTip=tip)
            choose.setMenu(menu)
            self.form.lines.addRow(title, chips)
            self.form.lines.addRow("", choose)
        column.addWidget(self.form)
        self.press_button = button("キーを押して追加…", "割り当てたいキーか、ゲームパッドのボタンを、実際に押して追加します", self.press)
        column.addWidget(self.press_button)
        self.notice = plain(objectName="warning")
        column.addWidget(self.notice)
        self.first_button = button("既定に戻す", "この入力の名前と割り当てを、最初の内容に戻します", self.restore)
        self.rename_button = button("ID を変える", "ID を変え、参照している箇所もすべて直します", self.rename)
        self.delete_button = button("削除", "この入力を削除します。使っていると、削除できません", self.delete)
        self.places_button = button("使っている場所…", "この入力を使っている場所の一覧を示します", lambda: show_places(desk.host, "input", self.id))
        column.addWidget(line(self.first_button, self.rename_button, self.delete_button, self.places_button))

    @property
    def inputs(self):
        return self.desk.model.project.data["inputs"]

    @property
    def fixed(self):
        """既定の入力。名前の変更と削除ができない。"""
        return self.desk.model.schemas["SceneFlowProject"]["properties"]["inputs"]["properties"]

    def refresh(self):
        inputs = self.inputs
        if self.id not in inputs:
            self.id = "Submit"
        order = [*self.fixed, *sorted(inputs.keys() - self.fixed.keys(), key=str.casefold)]
        self.table.blockSignals(True)
        self.table.setRowCount(len(order))
        for row, id in enumerate(order):
            item = inputs[id]
            for column, text in enumerate((id, item["name"], *("、".join(label_of(group, name) for name in item[group]) for group in ("keys", "buttons")))):
                cell = QTableWidgetItem(text)
                cell.setToolTip(text)
                self.table.setItem(row, column, cell)
        self.table.selectRow(order.index(self.id))
        self.table.blockSignals(False)
        self.load()

    def load(self):
        item, built_in = self.inputs[self.id], self.id in self.fixed
        self.title.setText(f"入力　{self.id}")
        self.form.load(dict(name=item["name"]))
        for group, chips in self.chips.items():
            chips.show_names(item[group])
        same = [f"{label_of(group, name)} は {other} にも割り当てています" for group in self.chips for name in item[group]
                for other, found in self.inputs.items() if other != self.id and name in found[group]]
        self.notice.setText("\n".join(same))
        self.notice.setVisible(bool(same))
        self.first_button.setVisible(built_in)
        for made in (self.rename_button, self.delete_button):
            made.setVisible(not built_in)

    def pick(self):
        if (row := self.table.currentRow()) >= 0:
            self.id = self.table.item(row, 0).text()
            self.load()

    def select(self, id):
        self.id = id
        self.refresh()

    # ---- 編集

    def set(self, label, /, **values):
        return self.desk.apply([dict(op="SetInput", id=self.id, values=values)], label)

    def fill(self, group):
        menu, item = self.menus[group], self.inputs[self.id]
        menu.clear()
        spec = self.fixed["Submit"]["properties"][group]["items"]["enum"]
        rooms = {}
        for name in spec:
            room = menu
            if group == "keys":
                title = next(title for title, fits in GROUPS if fits(name))
                room = rooms.get(title) or rooms.setdefault(title, menu.addMenu(title))
            entry = room.addAction(label_of(group, name))
            entry.setEnabled(name not in item[group])
            entry.setToolTip("この入力に追加します" if entry.isEnabled() else "すでに割り当てています")
            entry.triggered.connect(lambda _, name=name: self.give(group, name))

    def give(self, group, name):
        if name not in self.inputs[self.id][group]:
            self.set("入力の割り当てを追加する", **{group: [*self.inputs[self.id][group], name]})

    def remove(self, group, name):
        self.set("入力の割り当てを外す", **{group: [item for item in self.inputs[self.id][group] if item != name]})

    def press(self):
        dialog = PressDialog(self, self.pad)
        if self.desk.run(dialog) and dialog.answer:
            self.give(*dialog.answer)

    def restore(self):
        self.desk.apply([dict(op="SetProject", values=dict(inputs={self.id: None}))], f"入力 {self.id} を既定に戻す")

    def add(self):
        number = 1
        while f"Input{number}" in self.inputs:
            number += 1
        dialog = NameDialog(self, "入力を追加", "入力", f"Input{number}", self.inputs)
        if self.desk.run(dialog):
            id = dialog.result_id
            if self.desk.apply([dict(op="SetInput", id=id, values={})], f"入力 {id} を追加する"):
                self.select(id)

    def rename(self):
        if id := self.desk.rename("RenameInput", "入力", self.id, self.inputs):
            self.select(id)

    def delete(self):
        self.desk.apply([dict(op="DeleteInput", id=self.id)], f"入力 {self.id} を削除する")
