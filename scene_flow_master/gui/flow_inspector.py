"""フロー編集の右側。選んだシーンか、きっかけの内容を編集する。"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout, QHeaderView, QLabel, QListWidget, QListWidgetItem, QMenu, QPushButton, QScrollArea, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ..adapters import settings
from ..application import flowing
from ..core import graph, scene_groups
from ..core.model import elements
from .action_editor import ActionEditor
from .fields import Check, Choice, Form, Line, Memo, Real, head
from .scene_dialogs import id_problem
from .scene_list import kind_icon, start_icon
from .tips import attach
from .widgets import LABELS, Fold, ListMenu, plain, scene_label, scene_name, scene_tip

ROLE = Qt.ItemDataRole.UserRole
EVENT_TIPS = dict(Shown="シーンの出現が終わったときに実行します", Timer="出現が終わってから、指定した時間が過ぎたときに実行します",
                  Input="部品が使わなかった入力があったときに実行します", RuntimeEvent="読み込みの完了などを、ランタイムが知らせたときに実行します",
                  Click="押して離したときに実行します", LongPress="決めた時間だけ、押し続けたときに実行します", Selected="このタブに切り替わったときに実行します",
                  ValueChanged="利用者が値を変えたときに実行します", Submit="入力を決定したときに実行します", ItemFocused="カーソルが、別の項目へ移ったときに実行します",
                  ItemSubmit="項目を押したか、決定したときに実行します", Focused="カーソルが、この部品へ移ったときに実行します")
# プレハブが公開した操作
OWN_EVENT = "プレハブが公開している操作が、行われたときに実行します"
HINT = "ノードか端子を選ぶと、ここで内容を編集できます。"
HELP = ("・端子の右端の丸から、ノードへドラッグ: 遷移を追加\n・端子の右端の丸から、何もない所へドラッグ: 新しいシーンを作ってつなぐ\n"
        "・線を選んで Delete: 遷移を削除\n・レイアウトを、スクリーンに重ねて放す: 使うレイアウトに追加\n"
        "・シーンを選んで Ctrl + G: コンテナにまとめる\n・コンテナの枠の中へドラッグ: 入れる　・外へドラッグ: 出す\n"
        "・ノードをダブルクリック: シーンを開く\n・ホイール: 拡大と縮小\n・右ボタンか中ボタンのドラッグ: 図を移動\n"
        "・Alt を押しながらドラッグ: グリッドに揃えない\n・何もない所を右クリック: シーンや注釈を追加")


def button(text, tip, action):
    found = QPushButton(text, toolTip=tip)
    found.clicked.connect(lambda: action())
    return found


def line(*widgets):
    box = QWidget(objectName="group")
    layout = QHBoxLayout(box)
    layout.setContentsMargins(0, 0, 0, 0)
    for widget in widgets:
        layout.addWidget(widget)
    return box


class ScenePanel(QWidget):
    """1 つのシーンの設定。desk は、編集の操作を受け付ける画面。inside なら、シーン編集の中で使う。"""

    def __init__(self, desk, inside=False):
        super().__init__(objectName="group")
        self.desk, self.scene, self.kind, self.inside = desk, None, None, inside
        self.layout_menu = ListMenu(self, "押したレイアウトを、このスクリーンで使います")
        self.layout_menu.chosen.connect(lambda id: self.desk.add_layout(self.scene, id))
        self.layout_menu.aboutToShow.connect(self.fill_layouts)
        self.layout_box = QVBoxLayout(self)
        self.layout_box.setContentsMargins(0, 0, 0, 0)
        self.body = QWidget(objectName="group")
        self.layout_box.addWidget(self.body)

    @property
    def document(self):
        return self.desk.project.model.scenes[self.scene]

    def show_scene(self, scene):
        document = self.desk.project.model.scenes[scene]
        if (scene, document.kind) != (self.scene, self.kind):
            self.scene, self.kind = scene, document.kind
            self.rebuild()
        self.load()

    def rebuild(self):
        old, self.body = self.body, QWidget(objectName="group")
        column = QVBoxLayout(self.body)
        column.setContentsMargins(0, 0, 0, 0)
        self.form = Form()
        self.title = head("")
        column.addWidget(self.title)
        column.addWidget(self.form)
        self.form.add("name", "名前", Line("", lambda value: self.set("name", value, "名前を変える"), "一覧とノードに示す名前です。日本語を使えます"))
        self.form.add("memo", "説明", Memo("", lambda value: self.set("memo", value, "説明を変える"), "画面の目的や、条件による違いを、AI に伝えます"))
        self.form.add("locked", "", Check("ロックする", False, self.lock, "ロックすると、画面からも AI からも、変更と削除ができなくなります"))
        self.first_button = button("開始スクリーンに設定する", "起動したときに、最初に表示するスクリーンにします", lambda: self.desk.set_first(self.scene))
        self.first_button.setObjectName("primary")
        self.first_button.setIcon(start_icon())
        column.addWidget(self.first_button)
        opening = [] if self.inside else [button("編集", "シーンの内容を、タブで開いて編集します", lambda: self.desk.opened.emit(self.scene))]
        column.addWidget(line(*opening,
                              button("ID を変える", "ID を変え、参照している箇所もすべて直します", lambda: self.desk.rename_scene(self.scene)),
                              button("複製", "同じ内容の、新しいシーンを作ります", lambda: self.desk.duplicate_scene(self.scene)),
                              button("削除", "確認してから、このシーンを削除します。ほかから参照されていると、削除できません", lambda: self.desk.delete_scene(self.scene))))
        if self.kind == "Screen":
            self._build_layouts(column)
        if self.kind == "Dialog":
            self._build_results(column)
        self._build_starts(column)
        column.addStretch(1)
        self.layout_box.replaceWidget(old, self.body)
        self.body.show()
        old.hide()
        old.deleteLater()
        attach(self.body)

    def load(self):
        data = self.document.data
        self.title.setText(f"{LABELS[self.kind]}　{self.scene}")
        self.form.load(dict(name=data["name"], memo=data["memo"], locked=data["locked"]))
        first = self.desk.project.model.project.data["startScreen"] == self.scene
        self.first_button.setVisible(self.kind == "Screen")
        self.first_button.setEnabled(not first)
        self.first_button.setText("開始スクリーンです" if first else "開始スクリーンに設定する")
        if self.kind == "Screen":
            self._load_layouts(data)
        if self.kind == "Dialog":
            self._load_results(data)
        self._load_starts()

    def set(self, name, value, label):
        return self.desk.apply([dict(op="SetScene", id=self.scene, values={name: value})], label)

    def lock(self, on):
        # 画面からは、確認せずにロックを外せる
        return self.desk.apply([dict(op="Lock" if on else "Unlock", scene=self.scene)], "ロック" if on else "ロックの解除", confirm=True)

    # ---- 使うレイアウト

    def _build_layouts(self, column):
        column.addWidget(head("使うレイアウト"))
        self.layouts = QListWidget(toolTip="印を付けたものは、スクリーンと同時に表示します。付けていないものは、動作で開くまで表示しません")
        self.layouts.setFixedHeight(96)
        self.layouts.itemChanged.connect(self.initial_changed)
        column.addWidget(self.layouts)
        self.add_layout_button = QPushButton("追加", toolTip="このスクリーンで使うレイアウトを追加します")
        self.add_layout_button.setMenu(self.layout_menu)
        column.addWidget(line(self.add_layout_button, button("上へ", "一覧の中の順を、1 つ前にします", lambda: self.move_layout(-1)),
                              button("下へ", "一覧の中の順を、1 つ後にします", lambda: self.move_layout(1)),
                              button("外す", "選んだレイアウトを、このスクリーンで使わないようにします。上書きした動作も削除されます", self.remove_layout)))

    def _load_layouts(self, data):
        row = self.layouts.currentRow()
        self.layouts.blockSignals(True)
        self.layouts.clear()
        for use in data["layouts"]:
            found = self.desk.project.model.scenes.get(use["layout"])
            item = QListWidgetItem(scene_label(found) if found is not None else f"{use['layout']}（ありません）")
            item.setData(ROLE, use["layout"])
            item.setCheckState(Qt.CheckState.Checked if use["initial"] else Qt.CheckState.Unchecked)
            self.layouts.addItem(item)
        self.layouts.setCurrentRow(min(row, self.layouts.count() - 1))
        self.layouts.blockSignals(False)

    def fill_layouts(self):
        """まだ使っていないものを、シーンの一覧と同じ順に示す。"""
        used = {item["layout"] for item in self.document.data["layouts"]}
        found = [item for item in scene_groups.arranged(self.desk.project.model, "Layout") if item.id not in used]
        self.layout_menu.fill([(scene_name(item), scene_tip(item), item.id, kind_icon(item.kind)) for item in found], "追加できるレイアウトがありません")
        attach(self.layout_menu)

    def initial_changed(self, item):
        on = item.checkState() == Qt.CheckState.Checked
        if not self.desk.apply([dict(op="SetScreenLayout", screen=self.scene, layout=item.data(ROLE), initial=on)], "レイアウトの初めの表示を変える"):
            self.load()

    def move_layout(self, step):
        row = self.layouts.currentRow()
        if row >= 0 and 0 <= row + step < self.layouts.count():
            if self.desk.apply([dict(op="MoveScreenLayout", screen=self.scene, layout=self.layouts.item(row).data(ROLE), index=row + step)], "レイアウトの順を変える"):
                self.layouts.setCurrentRow(row + step)

    def remove_layout(self):
        if item := self.layouts.currentItem():
            self.desk.apply([dict(op="RemoveScreenLayout", screen=self.scene, layout=item.data(ROLE))], "使うレイアウトから外す")

    # ---- ダイアログの結果

    def _build_results(self, column):
        column.addWidget(head("結果"))
        self.results = QTableWidget(0, 2, toolTip="閉じるときに、開いた側へ伝える結果です。ID を変えると、使っている動作もすべて直します")
        self.results.setHorizontalHeaderLabels(["ID", "名前"])
        self.results.verticalHeader().hide()
        self.results.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.results.setFixedHeight(110)
        self.results.cellChanged.connect(self.result_changed)
        column.addWidget(self.results)
        column.addWidget(line(button("追加", "結果を追加します", self.add_result), button("削除", "選んだ結果を削除します。使っている動作があると、削除できません", self.remove_result)))
        self.cancel = Choice([], None, self.set_cancel, "キャンセルの入力で閉じるときの結果です")
        form = Form()
        form.add("cancel", "キャンセル", self.cancel)
        column.addWidget(form)

    def _load_results(self, data):
        self.results.blockSignals(True)
        self.results.setRowCount(len(data["results"]))
        for row, item in enumerate(data["results"]):
            for column, text in enumerate((item["id"], item["name"])):
                self.results.setItem(row, column, QTableWidgetItem(text))
        self.results.blockSignals(False)
        self.cancel.clear()
        for value, label in [(None, "閉じない"), *((item["id"], item["name"] or item["id"]) for item in data["results"])]:
            self.cancel.addItem(label, value)
        self.cancel.count_known = self.cancel.count()
        self.cancel.load(data["cancelResult"])

    def saved_results(self):
        return [{key: value for key, value in item.items() if key == "id" or value} for item in self.document.data["results"]]

    def result_changed(self, row, column):
        items, text = self.saved_results(), self.results.item(row, column).text()
        before = items[row]["id"]
        if column == 1:
            items[row] = dict(id=before) | (dict(name=text[:100]) if text else {})
            done = self.desk.apply(flowing.set_results(self.desk.project, self.scene, items), "結果の名前を変える")
        elif reason := id_problem(text, [item["id"] for index, item in enumerate(items) if index != row], "結果"):
            done = False
            self.desk.tell(reason)
        elif text == before:
            done = True
        else:
            items[row]["id"] = text
            done = self.desk.apply(flowing.set_results(self.desk.project, self.scene, items, (before, text)), "結果の ID を変える")
        if not done:
            self.load()

    def add_result(self, id=None, name=""):
        items = [*self.saved_results(), dict(id=id or flowing.counted("Result", [item["id"] for item in self.document.data["results"]])) | (dict(name=name) if name else {})]
        return self.desk.apply(flowing.set_results(self.desk.project, self.scene, items), "結果を追加する")

    def remove_result(self):
        row = self.results.currentRow()
        if row < 0:
            return
        items = self.saved_results()
        used = flowing.result_used(self.desk.project, self.scene, items[row]["id"])
        if used:
            self.desk.tell(f"結果 {items[row]['id']} は、{used} か所の動作で使われているため、削除できません。")
            return
        del items[row]
        self.desk.apply(flowing.set_results(self.desk.project, self.scene, items), "結果を削除する")

    def set_cancel(self, value):
        return self.desk.apply(flowing.set_results(self.desk.project, self.scene, self.saved_results(), cancel=value), "キャンセルの結果を変える")

    # ---- きっかけ

    def _build_starts(self, column):
        column.addWidget(head("きっかけ"))
        self.starts = QListWidget(toolTip="押すと、動作の並びを編集できます")
        self.starts.setMinimumHeight(110)
        self.starts.itemClicked.connect(self.pick_start)
        self.starts.itemActivated.connect(self.pick_start)
        column.addWidget(self.starts, 1)
        self.start_button = QPushButton("きっかけを追加", toolTip="部品の操作か、シーンの出来事に、動作の並びを追加します")
        self.start_menu = QMenu(self)
        self.start_menu.aboutToShow.connect(self.fill_starts)
        self.start_button.setMenu(self.start_menu)
        adding = [] if self.inside else [button("部品を追加", "ボタンなど、動作の起点になる部品を、仮の位置に追加します", lambda: self.desk.add_part(self.scene))]
        column.addWidget(line(self.start_button, *adding))

    def _load_starts(self):
        from .flow_view import port_key
        self.starts.clear()
        for port in graph.ports(self.desk.project.model, self.document):
            if port.depth == 0:
                item = QListWidgetItem(port.text + ("　（動作なし）" if port.empty else ""))
                item.setData(ROLE, (port_key(port),))
                self.starts.addItem(item)

    def pick_start(self, item):
        self.desk.pick_port(self.scene, item.data(ROLE)[0])

    def fill_starts(self):
        self.start_menu.clear()
        project = self.desk.project
        for event in flowing.events(project, self.scene, None):
            entry = self.start_menu.addAction(graph.EVENTS[event] + ("（シーン）"))
            entry.setToolTip(EVENT_TIPS[event])
            entry.triggered.connect(lambda _, event=event: self.desk.add_start(self.scene, None, event))
        self.start_menu.addSeparator()
        for _, element in elements(self.document):
            names = flowing.events(project, self.scene, element["id"])
            if names:
                menu = self.start_menu.addMenu(element["id"] + (f"　{element['name']}" if element["name"] else ""))
                for event in names:
                    entry = menu.addAction(graph.EVENTS.get(event, event))
                    entry.setToolTip(EVENT_TIPS.get(event, OWN_EVENT))
                    entry.triggered.connect(lambda _, id=element["id"], event=event: self.desk.add_start(self.scene, id, event))
                attach(menu)
        attach(self.start_menu)


class StartPanel(QWidget):
    """1 つのきっかけと、その動作の並び。inside なら、部品のプロパティの中で使う。"""

    def __init__(self, desk, inside=False):
        super().__init__(objectName="group")
        self.desk, self.scene, self.port, self.screen, self.key = desk, None, None, None, None
        self.back_button = None
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        self.title = head("")
        if not inside:
            self.back_button = button("シーンの設定へ", "このきっかけのあるシーンの設定に戻ります", lambda: self.desk.pick_node(self.scene))
            column.addWidget(line(self.title, self.back_button))
        self.note = plain(objectName="weak")
        column.addWidget(self.note)
        self.form = Form()
        self.room = QVBoxLayout()
        self.room.addWidget(self.form)
        column.addLayout(self.room)
        self.actions_title = head("動作")
        column.addWidget(self.actions_title)
        self.editor = ActionEditor(self.store)
        column.addWidget(self.editor, 1)
        self.delete_button = button("このきっかけを削除", "きっかけと、その動作の並びを削除します", self.delete)
        column.addWidget(self.delete_button)

    @property
    def place(self):
        return flowing.place_of(self.scene, self.port, self.screen)

    def show_port(self, scene, port, screen=None, spot=None):
        """spot は、選ぶ動作の場所。省くと、今の選択を保つ。"""
        project = self.desk.project
        same = self.port is not None and (scene, port.element, port.event, port.start) == (self.scene, self.port.element, self.port.event, self.port.start)
        self.scene, self.port, self.screen = scene, port, screen
        self.title.setText(f"{scene}　{port.text}")
        if self.back_button:
            word = "ステート" if getattr(self.desk, "named", None) else "シーン"
            self.back_button.setText(f"{word}の設定へ")
            self.back_button.setToolTip(f"{'選んでいる' if word == 'ステート' else 'このきっかけのある'}{word}の設定に戻ります")
        found = flowing.start(project, self.place) if port.start else None
        used = flowing.using(project, scene) if found and project.model.scenes[scene].kind == "Layout" else []
        changed = flowing.overriding(project, scene, port.start) if used else []
        self._show_form(found, used, changed)
        fixed = port.fixed == "cancel"
        self.note.setText("キャンセルの入力で閉じるときの動作です。結果は、ダイアログの設定で変えられます。" if fixed else
                          "タブを選ぶと、対応するレイアウトを開きます。ほかの動作は、きっかけに追加できます。" if port.fixed == "tab" else
                          f"スクリーン {screen} だけで使う動作です。" if screen else "")
        self.note.setVisible(bool(self.note.text()))
        for widget in (self.editor, self.actions_title):
            widget.setVisible(port.fixed is None)
        self.delete_button.setVisible(found is not None and screen is None)
        if port.fixed is None:
            holder = "Screen" if screen else project.model.scenes[scene].kind
            path = spot if spot is not None else None if same else self._first_spot()
            self.editor.owner, self.editor.stage = scene, screen or scene
            self.editor.at_state = flowing.state_of(project, self.place) or getattr(self.desk, "named", None)
            self.editor.show_actions(project, holder, flowing.actions(project, self.place), path)

    def _first_spot(self):
        """分岐や結果の端子を選んだときは、その行を選ぶ。"""
        path = self.port.path
        return path[:-1] if path and path[-1] == "actions" else path

    def _show_form(self, found, used, changed):
        port, project = self.port, self.desk.project
        values = {}
        if port.fixed == "tab":
            element = next(item for _, item in elements(project.model.scenes[self.scene]) if item["id"] == port.element)
            values["layout"] = element["layout"]
        elif found:
            values = dict(id=found["id"], memo=found.get("memo", ""))
            values |= {name: found.get(name, default) for name, default in
                       dict(Timer=dict(seconds=0, repeat=False), Input=dict(input=""), RuntimeEvent=dict(name="")).get(found["event"], {}).items()} \
                if port.element is None else {}
            if used:
                values = dict(screen=self.screen) | (values if self.screen is None else {})
        key = self.scene, port.element, port.event, self.screen, port.fixed, repr(used), repr(changed), tuple(values), repr(sorted(project.model.project.data["inputs"])) \
            , repr([id for id, item in project.model.scenes.items() if item.kind == "Layout"])
        if key == self.key:
            self.form.load(values)
            return
        self.key = key
        old, self.form = self.form, Form()
        self._build_form(values, used, changed)
        self.room.replaceWidget(old, self.form)
        self.form.show()
        old.hide()
        old.deleteLater()
        attach(self.form)

    def _build_form(self, values, used, changed):
        form, model = self.form, self.desk.project.model
        if "layout" in values:
            found = [(None, "なし"), *((id, scene_label(item)) for id, item in sorted(model.scenes.items()) if item.kind == "Layout")]
            form.add("layout", "開くレイアウト", Choice(found, values["layout"], self.set_layout, "このタブを選んだときに開くレイアウトです"))
            return
        if used:
            found = [(None, "共通の動作"), *((id, f"{id} だけの動作" + ("" if id in changed else "（共通と同じ）")) for id in used)]
            form.add("screen", "編集する動作", Choice(found, self.screen, self.set_screen, "レイアウトを使うスクリーンごとに、動作を変えられます。変えていないスクリーンは、共通の動作を使います"))
            if self.screen in changed:
                form.lines.addRow(button("共通の動作に戻す", f"{self.screen} だけの動作を捨て、共通の動作を使います", self.reset))
        if "id" not in values:
            return
        form.add("id", "ID", Line(values["id"], self.rename, "きっかけの ID です。スクリーンごとの上書きに使います", most=64))
        if "seconds" in values:
            form.add("seconds", "時間", Real(0, 86400, values["seconds"], lambda value: self.set("seconds", value), 0.5, "出現が終わってから、実行するまでの時間です", " 秒"))
            form.add("repeat", "", Check("繰り返す", values["repeat"], lambda value: self.set("repeat", value), "同じ間隔で、何度も実行します"))
        if "input" in values:
            found = [(id, f"{id}　{item['name']}" if item["name"] else id) for id, item in model.project.data["inputs"].items()]
            form.add("input", "入力", Choice(found, values["input"], lambda value: self.set("input", value), "この入力があったときに実行します"))
        if "name" in values:
            form.add("name", "通知の名前", Line(values["name"], lambda value: self.set("name", value) if value.strip() else False, "ランタイムが知らせる、通知の名前です"))
        form.add("memo", "説明", Memo(values["memo"], lambda value: self.set("memo", value), "起きる条件などを、AI に伝えます"))

    # ---- 書き換え

    def store(self, items, label):
        project = self.desk.project
        return self.desk.apply(flowing.store_listed(project, self.place, items), label)

    def set(self, name, value):
        project, place = self.desk.project, self.place
        return self.desk.apply([flowing.set_start(place, flowing.start(project, place) | {name: value}, flowing.state_of(project, place))], "きっかけの設定を変える")

    def rename(self, to):
        project = self.desk.project
        model = project.model.scenes[self.scene]
        used = [item["id"] for _, element in elements(model) for item in element.get("interactions", ())] + [item["id"] for item in model.data["triggers"]]
        reason = id_problem(to, [name for name in used if name != self.port.start], "きっかけ")
        if reason:
            self.desk.tell(reason)
            return False
        return self.desk.apply(flowing.rename_start(project, self.place, to), "きっかけの ID を変える", follow=(self.scene, self.port.start, to))

    def set_layout(self, value):
        return self.desk.apply(flowing.set_tab(self.desk.project, self.scene, self.port.element, value), "タブで開くレイアウトを変える")

    def set_screen(self, value):
        self.show_port(self.scene, self.port, value, ())
        return True

    def reset(self):
        self.desk.apply([dict(op="SetScreenLayout", screen=self.screen, layout=self.scene, overrides={self.port.start: None})], "上書きをやめる")

    def delete(self):
        self.desk.apply(flowing.delete_start(self.place), "きっかけを削除する")


class ContainerPanel(QWidget):
    """1 つのコンテナの設定。desk は ContainerDesk、word は中に入れるものの種類とする。"""

    def __init__(self, desk, word="シーン"):
        super().__init__(objectName="group")
        self.desk, self.index = desk, None
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.addWidget(head("コンテナ"))
        self.form = Form()
        self.form.add("name", "名前", Line("", lambda value: self.set("name", value, "コンテナの名前を変える"), "見出しに示す名前です。日本語を使えます"))
        self.form.add("memo", "説明", Memo("", lambda value: self.set("memo", value, "コンテナの説明を変える"), "まとめた目的などのメモです。マウスを重ねると示します"))
        column.addWidget(self.form)
        self.fold_button = button("", f"中の{word}を隠して小さく示すか、元の大きさで示します", lambda: self.desk.toggle_container(self.index))
        column.addWidget(line(self.fold_button, button("コンテナを解く", f"枠だけを削除します。中の{word}は残ります", lambda: self.desk.delete_container(self.index))))
        column.addWidget(head(f"中の{word}"))
        self.list = QListWidget(toolTip=f"ダブルクリックすると、その{word}を選びます")
        self.list.setFixedHeight(150)
        self.list.itemActivated.connect(lambda item: self.desk.select(item.data(ROLE)))
        self.list.currentItemChanged.connect(lambda *_: self.show_button())
        column.addWidget(self.list)
        self.out_button = button("コンテナから出す", f"選んだ{word}を、このコンテナから出します。位置は変わりません", lambda: self.desk.regroup([self.list.currentItem().data(ROLE)]))
        column.addWidget(self.out_button)
        column.addStretch(1)

    def set(self, name, value, label):
        return self.desk.set_container(self.index, {name: value}, label)

    def show_button(self):
        self.out_button.setEnabled(self.list.currentItem() is not None)

    def show_container(self, index):
        self.index = index
        data = self.desk.boxes[index]
        self.form.load(dict(name=data["name"], memo=data["memo"]))
        self.fold_button.setText("開く" if data["closed"] else "折り畳む")
        self.list.clear()
        for id in data[self.desk.box_key]:
            if id in self.desk.members:
                item = QListWidgetItem(self.desk.member_label(id))
                item.setData(ROLE, id)
                self.list.addItem(item)
        self.show_button()


class Guide(QWidget):
    """折り畳める、操作の説明。選んでいるものに関わらず、いつでも開ける。"""

    def __init__(self):
        super().__init__(objectName="panel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        column = QVBoxLayout(self)
        column.setContentsMargins(8, 4, 8, 6)
        self.title = Fold("操作の説明", settings.flow_help(), "押すと、フロー編集の操作の説明を開くか、折り畳みます")
        self.text = QLabel(HELP, wordWrap=True)
        self.title.switched.connect(self.show_opened)
        column.addWidget(self.title)
        column.addWidget(self.text)
        self.text.setVisible(self.title.opened)

    def show_opened(self, on):
        settings.save(flowHelp=on)
        self.text.setVisible(on)


class Inspector(QScrollArea):
    def __init__(self, desk):
        super().__init__(widgetResizable=True)
        self.setProperty("tight", True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setMinimumWidth(330)
        body = QWidget(objectName="panel")
        column = QVBoxLayout(body)
        self.hint = QLabel(HINT, wordWrap=True, alignment=Qt.AlignmentFlag.AlignTop)
        self.scene_panel, self.start_panel, self.container_panel = ScenePanel(desk), StartPanel(desk), ContainerPanel(desk)
        self.pages = self.hint, self.scene_panel, self.start_panel, self.container_panel
        for widget in self.pages:
            column.addWidget(widget)
        self.setWidget(body)
        self.show_nothing()

    def _only(self, shown):
        for widget in self.pages:
            widget.setVisible(widget is shown)

    def show_nothing(self, text=HINT):
        self.hint.setText(text)
        self._only(self.hint)

    def show_scene(self, id):
        self.scene_panel.show_scene(id)
        self._only(self.scene_panel)

    def show_container(self, index):
        self.container_panel.show_container(index)
        self._only(self.container_panel)

    def show_port(self, scene, port, screen=None, spot=None):
        self.start_panel.show_port(scene, port, screen, spot)
        self._only(self.start_panel)
