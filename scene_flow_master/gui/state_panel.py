"""ステートグラフと、ステート編集で部品を選んでいないときの右側。"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QListWidget, QListWidgetItem, QMenu, QPushButton, QVBoxLayout, QWidget

from ..application import stating
from ..core import focusing, graph, states
from ..core.model import elements
from .fields import Caption, Check, Choice, Form, Line, Memo, head
from .flow_inspector import EVENT_TIPS, button, line
from .guide_view import inputs
from .scene_settings import SettingPanel
from .state_icons import graph_icon, state_icon
from .tips import attach
from .widgets import plain

ROLE = Qt.ItemDataRole.UserRole
FOLLOW = "シーンの設定に従う"


class StatePanel(SettingPanel):
    """ステート編集で、部品を選んでいないとき。背後に残す表示、カーソル、ガイドを決める。"""

    GUIDE_WORDS = [(False, FOLLOW), (True, "このステートで決める")], "このステートの間に、画面の隅に示す、共通のガイドの内容です"

    def __init__(self, desk):
        QWidget.__init__(self, objectName="group")
        self.desk, self.key, self.fields, self.state = desk, None, {}, None
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        self.caption, self.title = Caption(), head("")
        column.addWidget(self.caption)
        column.addWidget(self.title)
        self.room = QVBoxLayout()
        self.form = Form()
        self.room.addWidget(self.form)
        column.addLayout(self.room)
        column.addStretch(1)

    @property
    def source(self):
        return states.find(self.desk.document, self.state)

    def set(self, label, merge=None, /, **values):
        return self.desk.apply(stating.set_state(self.desk.document, self.state, **values), label, merge=merge and (self.state, merge))

    def show_state(self, state):
        self.state, document = state, self.desk.document
        self.caption.show_words(state_icon(), "ステートのプロパティ")
        self.title.setText(f"ステート　{state}")
        key = document.id, state, repr([(element["id"], element["type"]) for _, element in elements(document)]), repr(inputs(self.desk.project.model.project.data)), self.source["guides"] is None
        if key != self.key:
            self.key = key
            self.rebuild(document)
        self.load()

    def rebuild(self, document):
        old, self.form = self.form, Form()
        self.fields = {}
        self.add("keepCaller", "", Check("遷移元の表示を残す", False, lambda on: self.set("遷移元の表示を残すかを変える", keepCaller=on),
                                         "確認の画面のように、移る前の表示を、操作を止めて背後に残します。キャンバスの上の「遷移元」で、どのステートから移ったときの姿かを選べます"), lambda data: data["keepCaller"])
        self.build_focus(document)
        self.build_guides(document)
        self.room.replaceWidget(old, self.form)
        self.form.show()
        old.hide()
        old.deleteLater()
        attach(self.form)

    def build_focus(self, document):
        self.form.lines.addRow(head("カーソルとキャンセル"))

        def parts(kinds):
            return [(None, FOLLOW), *((element["id"], element["id"]) for _, element in elements(document) if element["type"] in kinds)]
        self.add("initial", "最初のカーソル", Choice(parts(focusing.OPERABLE | {"Prefab"}), None, lambda value: self.set("最初のカーソルを変える", focus=dict(initial=value)),
                                              "このステートに移ったときに、カーソルを置く部品です"), lambda data: data["focus"]["initial"])
        self.add("remember", "", Check("前の位置を覚える", True, lambda on: self.set("カーソルの設定を変える", focus=dict(remember=on)),
                                       "このステートに戻ったときに、前のカーソルの位置に戻します。「最初のカーソル」より優先します"), lambda data: data["focus"]["remember"])
        self.add("cancelElement", "キャンセルのボタン", Choice(parts({"Button", "Prefab"}), None, lambda value: self.set("キャンセルのボタンを変える", cancelElement=value),
                                                      "このステートの間に、キャンセルの入力と、マウスの右ボタンで使うボタンです"), lambda data: data["cancelElement"])


class StateCard(QWidget):
    """ステートグラフで、ステートを選んだとき。名前と、ステートの間だけ働くきっかけを決める。"""

    def __init__(self, desk):
        super().__init__(objectName="group")
        self.desk, self.state = desk, None
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        self.caption, self.title = Caption(), head("")
        column.addWidget(self.caption)
        column.addWidget(self.title)
        self.form = Form()
        self.form.add("name", "名前", Line("", lambda value: self.set("ステートの名前を変える", name=value), "一覧に示す名前です。日本語を使えます。空にすると、ID を示します"))
        self.form.add("memo", "説明", Memo("", lambda value: self.set("ステートの説明を変える", memo=value), "このステートの目的を、AI に伝えます"))
        column.addWidget(self.form)
        self.edit_button = button("このステートを編集", "ステート編集に移り、示すものと、位置、動きを決めます。ダブルクリックでも移れます", lambda: desk.open_state(self.state))
        self.edit_button.setObjectName("primary")
        column.addWidget(self.edit_button)
        self.first_button = button("最初のステートにする", "シーンに入ったときの、最初のステートにします", lambda: desk.set_first_state(self.state))
        column.addWidget(self.first_button)
        column.addWidget(line(button("ID を変える", "ID を変え、このステートへ移る動作もすべて直します", lambda: desk.rename_state(self.state)),
                              button("複製", "同じ内容の、新しいステートを作ります", lambda: desk.flow.duplicate(self.state)),
                              button("削除", "このステートを削除します。移る動作が残っていると、削除できません", lambda: desk.delete_state(self.state))))
        column.addWidget(head("このステートのきっかけ"))
        self.starts = QListWidget(toolTip="このステートの間だけ働くきっかけです。押すと、動作の並びを編集できます")
        self.starts.setFixedHeight(96)
        for signal in (self.starts.itemClicked, self.starts.itemActivated):
            signal.connect(lambda item: desk.show_start(None, *item.data(ROLE)))
        column.addWidget(self.starts)
        self.start_button = QPushButton("きっかけを追加", toolTip="このステートの間だけ働くきっかけに、動作の並びを追加します。部品の操作は、部品を選んで追加します")
        self.menu = QMenu(self)
        for event in ("Shown", "Timer", "Input", "RuntimeEvent"):
            entry = self.menu.addAction(graph.EVENTS[event])
            entry.setToolTip("このステートへの遷移が終わったときに実行します" if event == "Shown" else EVENT_TIPS[event])
            entry.triggered.connect(lambda _, event=event: desk.add_start(desk.id, None, event, self.state))
        attach(self.menu)
        self.start_button.setMenu(self.menu)
        column.addWidget(self.start_button)
        column.addStretch(1)

    def set(self, label, **values):
        return self.desk.apply(stating.set_state(self.desk.document, self.state, **values), label)

    def show_state(self, state):
        self.state, document = state, self.desk.document
        data, first = states.find(document, state), states.machine(document)["initial"] == state
        self.caption.show_words(state_icon(), "ステートのプロパティ")
        self.title.setText(f"ステート　{state}")
        self.form.load(dict(name=data["name"], memo=data["memo"]))
        self.first_button.setEnabled(not first)
        self.first_button.setText("最初のステートです" if first else "最初のステートにする")
        self.starts.clear()
        for start in data["triggers"]:
            text = graph.title(document, None, start, False)[1:-1] + ("" if start["actions"] else "　（動作なし）")
            item = QListWidgetItem(text)
            item.setData(ROLE, (start["id"], start["event"]))
            self.starts.addItem(item)


class SharedPanel(QWidget):
    """ステートグラフで何も選んでいないときと、「共通」を編集しているとき。"""

    def __init__(self, desk):
        super().__init__(objectName="group")
        self.desk = desk
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        self.caption = Caption()
        column.addWidget(self.caption)
        self.note = plain("", objectName="weak")
        column.addWidget(self.note)
        self.form = Form()
        self.initial = Choice([], None, lambda value: self.set("最初のステートを変える", initial=value), "シーンに入ったときの、最初のステートです")
        self.form.add("initial", "最初のステート", self.initial)
        self.form.add("onReturn", "戻ったとき", Choice([("Initial", "最初のステートから始める"), ("Last", "離れたときのステートに戻す")], "Initial",
                                                 lambda value: self.set("戻ったときのステートを変える", onReturn=value), "「前のスクリーンに戻る」で、このシーンに戻ったときのステートです"))
        self.edit_button = button("共通の表示を編集", "背景や所持金のように、どのステートでも示すものを決めます", lambda: desk.open_state(""))
        self.stop_button = button("ステートをやめる", "確認してから、すべてのステートを削除し、すべての部品をいつも示すシーンに戻します", desk.stop_states)
        self.inner = self.form, self.edit_button, self.stop_button
        for widget in self.inner:
            column.addWidget(widget)
        column.addStretch(1)

    def set(self, label, **values):
        return self.desk.apply(stating.set_machine(self.desk.document, **values), label)

    def show_machine(self, document, editing):
        """editing なら、「共通」を編集しているときの説明だけを示す。"""
        machine = states.machine(document)
        self.caption.show_words(graph_icon(), "共通の表示" if editing else "ステート全体のプロパティ")
        self.note.setText("左の「ヒエラルキー」で「表示」にした部品は、どのステートでも示します。" if editing else "ステートか、端子、線を選ぶと、その内容を示します。" if machine else
                          "同じ画面の中で、示すものと操作を、段階ごとに変えるときに使います。最初のステートを作ると、今ある部品は、どのステートでも示す「共通」に入ります。")
        for widget in self.inner:
            widget.setVisible(bool(machine) and not editing)
        if not machine or editing:
            return
        self.initial.blockSignals(True)
        self.initial.clear()
        for id in states.names(document):
            self.initial.addItem(stating.word(document, id), id)
        self.initial.count_known = self.initial.count()
        self.initial.blockSignals(False)
        self.form.load({name: machine[name] for name in ("initial", "onReturn")})
