"""フロー編集の画面。キャンバス、シーンの一覧、右側の編集、検証の一覧をつなぐ。

documents/05-GuiSpecification.md 第 2 章。編集は、すべて操作列に直して host に渡す。
"""

from PySide6.QtCore import QPointF, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QCursor, QPixmap
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem, QMenu, QPushButton, QSizePolicy, QSplitter, QVBoxLayout, QWidget

from ..adapters import settings
from ..application import flowing, library
from ..application.rendering import Scenery
from ..core import graph, scene_groups
from ..core.problem import Problem, Problems
from .compositor import converted
from .desk import show_places
from .flow_inspector import Guide, Inspector, button
from .flow_view import ContainerItem, EdgeItem, FlowView, NodeItem, NoteItem, port_key
from .problem_list import ProblemList
from .scene_dialogs import WordsDialog, NameDialog, NoteDialog, PartDialog, SceneDialog
from .scene_list import GROUP, SceneList
from .tips import attach
from .widgets import LABELS, panel, scene_label

ROLE = Qt.ItemDataRole.UserRole
NOTE_SIZE = 240, 80
# 右側を折り畳む帯の幅
SIDE = 16
SCENE_TIPS = dict(Screen="単独で存在する画面を加えます", Layout="スクリーンに重ねて表示する画面を加えます。複数のスクリーンで共有できます",
                  Dialog="ほかの操作を止めて答えを求める画面を加えます")


class FlowPage(QWidget):
    # 開くシーンと、再利用する部品
    opened = Signal(str)
    component_opened = Signal(str)
    preview_wanted = Signal(str)

    def __init__(self, host):
        super().__init__()
        self.host = host
        self.pictures, self.picture_keys = {}, {}
        # 表示の途中で、選択の変化を知らせ合わないようにする
        self.quiet = False
        self.fitted = False
        self.view = FlowView()
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 4, 0, 0)
        column.addLayout(self._build_tools())
        self.inspector, self.guide = Inspector(self), Guide()
        right = QWidget()
        side = QVBoxLayout(right)
        side.setContentsMargins(0, 0, 0, 0)
        side.setSpacing(4)
        side.addWidget(self.inspector, 1)
        side.addWidget(self.guide)
        # 帯を押すと、右側の領域を、右へ折り畳む
        self.side_box, self.side = QWidget(), right
        frame = QHBoxLayout(self.side_box)
        frame.setContentsMargins(0, 0, 0, 0)
        frame.setSpacing(2)
        self.side_button = QPushButton(objectName="side", focusPolicy=Qt.FocusPolicy.NoFocus)
        self.side_button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        self.side_button.setFixedWidth(SIDE)
        self.side_button.clicked.connect(lambda: self.open_side(not self.side.isVisibleTo(self.side_box)))
        frame.addWidget(self.side_button)
        frame.addWidget(right, 1)
        self.problems = ProblemList(self.host)
        self.problems.located.connect(self.locate_problem)
        middle = QSplitter(Qt.Orientation.Vertical, childrenCollapsible=False)
        middle.addWidget(self.view)
        middle.addWidget(self.problems)
        middle.setStretchFactor(0, 1)
        # 折り畳んだまま起動したときは、場所も空けない
        middle.setSizes([560, 130 if self.problems.title.opened else self.problems.maximumHeight()])
        # 開いたときに、折り畳む前の高さへ戻す
        self.middle_split, self.problem_room = middle, 130
        self.problems.title.switched.connect(self.show_problem_room)
        middle.splitterMoved.connect(lambda *_: self.keep_problem_room())
        whole = QSplitter(childrenCollapsible=False)
        whole.addWidget(self._build_list())
        whole.addWidget(middle)
        whole.addWidget(self.side_box)
        whole.setStretchFactor(1, 1)
        self.whole_split, self.side_room = whole, 360
        self.show_side(settings.flow_side())
        whole.setSizes([220, 700, 360 if settings.flow_side() else SIDE])
        column.addWidget(whole, 1)
        view = self.view
        for signal, action in ((view.chosen, self.show_chosen), (view.moved, self.move_nodes), (view.container_toggled, self.toggle_container), (view.container_resized, self.resize_container), (view.group_wanted, self.group), (view.linked, self.connect_to), (view.dropped, self.connect_new),
                               (view.layout_dropped, self.add_layout), (view.delete_wanted, self.delete_chosen), (view.note_moved, self.move_note),
                               (view.note_opened, self.edit_note), (view.menu_wanted, self.show_menu), (view.opened, self.opened.emit)):
            signal.connect(action)
        # 縮小した画面は、見えているものから 1 つずつ描く
        self.painter = QTimer(self, interval=0)
        self.painter.timeout.connect(self.draw_next)

    def show_side(self, on):
        self.side.setVisible(on)
        self.side_button.setText("▶" if on else "◀")
        self.side_button.setToolTip("右側を折り畳み、図を広く示します" if on else "右側の、選んだものの編集と、操作の説明を開きます")
        self.side_box.setMaximumWidth(16777215 if on else SIDE)

    def open_side(self, on):
        """右側の領域を開くか、折り畳む。開いたときは、前の幅に戻す。"""
        left, middle, right = self.whole_split.sizes()
        if not on:
            self.side_room = right
        self.show_side(on)
        room = self.side_room if on else SIDE
        self.whole_split.setSizes([left, middle + right - room, room])
        settings.save(flowSide=on)

    def keep_problem_room(self):
        if self.problems.title.opened:
            self.problem_room = self.middle_split.sizes()[1]

    def show_problem_room(self, on):
        whole = sum(self.middle_split.sizes())
        room = self.problem_room if on else self.problems.maximumHeight()
        self.middle_split.setSizes([whole - room, room])

    # ---- 組み立て

    def _build_tools(self):
        line = QHBoxLayout()
        self.add_button = QPushButton("シーンを加える", toolTip="新しいシーンを、表示の中央に加えます")
        menu = QMenu(self)
        for kind, label in LABELS.items():
            entry = menu.addAction(label)
            entry.setToolTip(SCENE_TIPS[kind])
            entry.triggered.connect(lambda _, kind=kind: self.new_scene(kind))
        attach(menu)
        self.add_button.setMenu(menu)
        line.addWidget(self.add_button)
        line.addWidget(button("注釈を加える", "フロー編集にだけ示すメモを、表示の中央に加えます", self.new_note))
        self.group_button = button("コンテナにまとめる", "選んだシーンを 1 つの枠にまとめ、一緒に動かしたり、折り畳んだりできるようにします  Ctrl+G", self.group)
        line.addWidget(self.group_button)
        line.addWidget(button("トースト…", "一定の時間で消える知らせの、場所、見た目、動きを決めます", lambda: self.host.guard(self.host.open_toast)))
        line.addWidget(button("汎用ダイアログ…", "どのシーンからも、文とボタンだけを決めて開けるダイアログの、見た目を決めます", lambda: self.host.guard(self.host.open_common_dialog)))
        line.addWidget(button("並べ直す", "すべてのノードを、開始スクリーンからの順に並べ直します。元に戻せます", self.arrange))
        self.snap = QCheckBox("グリッドに揃える", checked=settings.flow_snap(), toolTip="動かしたノードと注釈を、下地のグリッドに揃えます。Alt を押している間は揃えません")
        self.snap.toggled.connect(self.set_snap)
        self.view.snap = self.snap.isChecked()
        line.addWidget(self.snap)
        line.addStretch(1)
        self.play_button = button("最初からプレビュー", "開始スクリーンから再生します  F5", self.host.preview_start)
        self.play_here_button = button("ここからプレビュー", "選んでいるシーンから再生します  Shift+F5", self.host.preview_scene)
        line.addWidget(self.play_button)
        line.addWidget(self.play_here_button)
        line.addStretch(1)
        line.addWidget(button("全体を表示", "すべてのノードが収まるように表示します", self.view_all))
        line.addWidget(button("100%", "等倍で表示します", lambda: self.view.zoom_to(1)))
        return line

    def set_snap(self, on):
        self.view.snap = on
        settings.save(flowSnap=on)

    def _build_list(self):
        box, column = panel("シーン")
        self.search = QLineEdit(placeholderText="ID か表示名で探す", clearButtonEnabled=True, toolTip="合うシーンだけを一覧に示します。Enter で、そのノードへ移ります  Ctrl+F")
        self.search.textChanged.connect(self.filter)
        self.search.returnPressed.connect(self.next_found)
        column.addWidget(self.search)
        self.list = SceneList()
        self.list.picked.connect(self.pick_listed)
        self.list.opened.connect(self.opened.emit)
        self.list.moved.connect(lambda id, group, index: self.apply([dict(op="MoveScene", id=id, group=group, index=index)], "シーンの一覧の順を変える"))
        self.list.group_moved.connect(lambda id, parent, index: self.apply([dict(op="MoveSceneGroup", id=id, parent=parent, index=index)], "グループを動かす"))
        # 書き換える欄が閉じてから、一覧を作り直す
        self.list.removed.connect(self.remove_listed)
        self.list.renamed.connect(self.rename_listed, Qt.ConnectionType.QueuedConnection)
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self.show_list_menu)
        column.addWidget(self.list, 1)
        whole = QSplitter(Qt.Orientation.Vertical, childrenCollapsible=False)
        whole.addWidget(box)
        whole.addWidget(self._build_components())
        whole.setStretchFactor(0, 1)
        whole.setSizes([500, 170])
        return whole

    def _build_components(self):
        box, column = panel("再利用する部品")
        self.components = QListWidget(toolTip="ダブルクリックすると、部品を開きます。右クリックで、複製などができます")
        self.components.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.components.itemActivated.connect(lambda item: self.component_opened.emit(item.data(ROLE)))
        self.components.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.components.customContextMenuRequested.connect(self.show_component_menu)
        column.addWidget(self.components, 1)
        column.addWidget(button("部品を作る", "空のパネルだけの、新しい再利用する部品を作ります", self.new_component))
        return box

    # ---- 内容

    @property
    def project(self):
        return self.host.project

    def refresh(self):
        """今の内容に合わせる。選択は、残っているものだけ保つ。"""
        project = self.project
        if project is None:
            return
        self.view.stop_drag()
        self.view.show_model(project.model)
        self._fill_list()
        self.show_chosen()
        keys = {id: self.picture_key(id) for id in project.model.scenes}
        for id in self.pictures.keys() - keys.keys():
            del self.pictures[id]
        self.wanted = {id for id, key in keys.items() if self.picture_keys.get(id) != key or id not in self.pictures}
        self.picture_keys = keys
        for id, picture in self.pictures.items():
            self.view.set_picture(id, picture)
        if self.wanted:
            self.painter.start()
        if not self.fitted and self.isVisible():
            self.view_all()

    def showEvent(self, event):
        super().showEvent(event)
        if self.project and not self.fitted:
            QTimer.singleShot(0, self.view_all)

    def reset(self):
        """別のプロジェクトを開いた。"""
        self.pictures, self.picture_keys, self.fitted = {}, {}, False
        self.view.choose()
        self.search.clear()

    def view_all(self):
        self.view.show_all()
        self.fitted = True

    def picture_key(self, id):
        """画面の見た目を決める内容。"""
        project = self.project
        model = project.model
        used = [use["layout"] for use in model.scenes[id].data.get("layouts", ()) if use["initial"] and use["layout"] in model.scenes]
        return project.shared, *(project.files.get(model.scenes[name].file) for name in (id, *used))

    def draw_next(self):
        """縮小した画面を 1 つ描く。操作の途中では待つ。"""
        if self.view.drag:
            return
        self.wanted &= self.project.model.scenes.keys()
        if not self.wanted:
            self.painter.stop()
            return
        id = next((id for id in self.view.visible_nodes() if id in self.wanted), None) or next(iter(self.wanted))
        self.wanted.discard(id)
        try:
            image = converted(Scenery(self.project, id).image())
        except (Problem, Problems):
            # 素材がないなどの理由は、検証の一覧で示す
            self.pictures.pop(id, None)
            self.view.set_picture(id, None)
            return
        size = self.view.node_items[id].shape_data.picture
        # 高い解像度の画面でも、ぼやけないように 2 倍の大きさで持つ
        if image.width() > size[0] * 2:
            image = image.scaled(size[0] * 2, size[1] * 2, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        self.pictures[id] = QPixmap.fromImage(image)
        self.view.set_picture(id, self.pictures[id])

    # ---- シーンの一覧

    def _fill_list(self):
        model = self.project.model
        self.list.show_model(model, str(self.project.root))
        row = self.components.currentRow()
        self.components.clear()
        for id, document in sorted(model.components.items()):
            item = QListWidgetItem(scene_label(document))
            item.setData(ROLE, id)
            item.setToolTip(item.text())
            self.components.addItem(item)
        self.components.setCurrentRow(min(row, self.components.count() - 1))

    def recolor(self):
        """配色が変わった。"""
        if self.project:
            self._fill_list()
        self.problems.fill()
        self.view.viewport().update()

    def filter(self, text):
        if self.project:
            self.list.search(text)

    def next_found(self):
        """見つかったものを、順に示す。"""
        found, now = self.list.shown(), self.selected()
        if found:
            self.select(found[(found.index(now) + 1) % len(found) if now in found else 0])

    def selected(self):
        return self.list.current()

    def select(self, id):
        """シーンを選び、ノードを示す。"""
        if self.project is None or id not in self.project.model.scenes:
            return False
        self.pick_node(id)
        self.view.show_scene(id)
        return True

    def pick_listed(self, id):
        if not self.quiet:
            self.select(id)

    def show_list_menu(self, spot):
        """一覧の、シーンか種類の見出しのメニュー。"""
        item = self.list.itemAt(spot)
        if item is None or self.project is None:
            return
        menu = QMenu(self)

        def add(text, tip, action, on=True):
            entry = QAction(text, menu, toolTip=tip, enabled=on)
            entry.triggered.connect(lambda _: action())
            menu.addAction(entry)
        if id := item.data(0, ROLE):
            kind = self.project.model.scenes[id].kind
            add("編集", "シーンの内容を、タブで開いて編集します", lambda: self.opened.emit(id))
            add("ここからプレビュー", "このシーンから再生します", lambda: self.preview_wanted.emit(id))
            menu.addSeparator()
            if kind == "Screen":
                add("開始スクリーンに設定する", "起動したときに、最初に表示するスクリーンにします", lambda: self.set_first(id), self.project.model.project.data["startScreen"] != id)
            add("名前を変更", "表示名を、一覧の中で書き換えます  F2", lambda: self.list.rename(self.list.rows[id]))
            add("名前と説明を設定…", "一覧とノードに示す名前と、AI に伝える説明を変えます", lambda: self.describe_scene(id))
            add("ID を変える…", "参照している箇所も、すべて直します", lambda: self.rename_scene(id))
            add("複製…", "同じ内容の、新しいシーンを作ります", lambda: self.duplicate_scene(id))
            add("使っている場所…", "このシーンへ移るか、開く場所の一覧を示します", lambda: show_places(self.host, kind.lower(), id))
            menu.addSeparator()
            self._group_menu(menu, id, kind)
            menu.addSeparator()
            add("削除…", "確認してから、このシーンを消します。ほかから参照されていると、消せません  Delete", lambda: self.delete_scene(id))
        elif group := item.data(0, GROUP):
            kind = self.list.kind_of(item)
            row = lambda: self.list.folders[group]
            add(f"{LABELS[kind]}を追加…", f"新しい{LABELS[kind]}を、このグループに加えます", lambda: self.new_scene(kind, group=group))
            add("グループを追加", "このグループの中に、新しいグループを加えます", lambda: self.new_group(kind, group))
            menu.addSeparator()
            add("名前を変更", "グループの名前を、一覧の中で書き換えます  F2", lambda: self.list.rename(row()))
            add("名前と説明を設定…", "グループの名前と説明を変えます", lambda: self.describe_group(group))
            menu.addSeparator()
            add("展開", "グループの中を示します", lambda: row().setExpanded(True), not item.isExpanded())
            add("折畳", "グループの中を隠します", lambda: row().setExpanded(False), item.isExpanded())
            menu.addSeparator()
            add("グループを解く", "グループだけを消します。中のグループとシーンは、1 つ外側に出します  Delete", lambda: self.ungroup(group))
        else:
            kind = self.list.kind_of(item)
            add(f"{LABELS[kind]}を追加…", SCENE_TIPS[kind], lambda: self.new_scene(kind))
            add("グループを追加", f"{LABELS[kind]}を分けて入れる、新しいグループを加えます", lambda: self.new_group(kind))
            menu.addSeparator()
            add("展開", "この種類のシーンを、一覧に示します", lambda: self.list.groups[kind].setExpanded(True), not item.isExpanded())
            add("折畳", "この種類のシーンを、一覧で隠します", lambda: self.list.groups[kind].setExpanded(False), item.isExpanded())
            some = any(self.list.kind_of(row) == kind for row in self.list.folders.values())
            add("グループをすべて展開", "この種類の、すべてのグループの中を示します", lambda: self.list.open_groups(kind, True), some)
            add("グループをすべて折畳", "この種類の、すべてのグループの中を隠します", lambda: self.list.open_groups(kind, False), some)
        attach(menu)
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(self.list.viewport().mapToGlobal(spot))

    def _group_menu(self, menu, id, kind):
        """シーンを移す先のグループを選ぶ、入れ子のメニュー。"""
        inner, now = menu.addMenu("グループに移す"), scene_groups.of(self.project.model, id)

        def add(text, tip, items, label, on=True):
            entry = inner.addAction(text)
            entry.setToolTip(tip)
            entry.setEnabled(on)
            entry.triggered.connect(lambda _: self.apply(items, label))
        for group in scene_groups.listed(self.project.model, kind):
            name = scene_groups.path(self.project.model, group["id"]).replace("&", "&&")
            add(name, "このグループに入れます", [dict(op="MoveScene", id=id, group=group["id"])], "グループに入れる", group["id"] != now)
        inner.addSeparator()
        entry = inner.addAction("新しいグループ")
        entry.setToolTip("新しいグループを作り、このシーンを入れます")
        entry.triggered.connect(lambda _: self.new_group(kind, now, id))
        add("グループから出す", "グループの外に出します", [dict(op="MoveScene", id=id, group=None)], "グループから出す", now is not None)

    def new_group(self, kind, parent=None, scene=None):
        """グループを加え、すぐに名前を書き換えられるようにする。scene は、同時に入れるシーン。"""
        id = flowing.counted("Group", {group["id"] for group in scene_groups.listed(self.project.model)})
        items = [dict(op="CreateSceneGroup", id=id, kind=kind, parent=parent, name="グループ")]
        if scene:
            items.append(dict(op="MoveScene", id=scene, group=id))
        if self.apply(items, "グループを加える"):
            self.list.rename(self.list.folders[id])

    def describe_group(self, id):
        data = scene_groups.find(self.project.model, id)
        dialog = WordsDialog(self, "グループの名前と説明", "決定", data["name"], data["memo"], ("一覧に示す名前です。空にすると、ID を示します", "まとめた目的などのメモです。マウスを重ねると示します"))
        if self.run(dialog) and dialog.answer != dict(name=data["name"], memo=data["memo"]):
            self.apply([dict(op="SetSceneGroup", id=id, values=dialog.answer)], "グループの名前と説明を変える")

    def ungroup(self, id):
        self.apply([dict(op="DeleteSceneGroup", id=id)], "グループを解く")

    def remove_listed(self, scene, group):
        """一覧での Delete キー。シーンは確認してから削除し、グループは解く。"""
        if self.project is not None:
            self.delete_scene(scene) if scene else self.ungroup(group)

    def rename_listed(self, scene, group, name):
        """一覧の中で書き換えた名前を、反映する。"""
        if self.project is None:
            return
        if scene in self.project.model.scenes:
            self.apply([dict(op="SetScene", id=scene, values=dict(name=name))], f"{scene} の名前を変える")
        elif scene_groups.find(self.project.model, group):
            self.apply([dict(op="SetSceneGroup", id=group, values=dict(name=name))], "グループの名前を変える")

    # ---- 選択

    def pick_node(self, id):
        self.view.choose([id])

    def pick_port(self, scene, key):
        self.view.choose([scene], port=(scene, key))

    def pick_start(self, scene, start):
        """きっかけの ID で、端子を選ぶ。"""
        for port in self.view.node_items[scene].shape_data.ports:
            if port.start == start and not port.path:
                self.pick_port(scene, port_key(port))
                return True
        return False

    def show_chosen(self):
        """選択に合わせて、右側と一覧を替える。"""
        view = self.view
        self.group_button.setEnabled(bool(view.chosen_nodes))
        scene = view.chosen_port[0] if view.chosen_port else next(iter(view.chosen_nodes)) if len(view.chosen_nodes) == 1 else None
        if view.chosen_port:
            link = view.chosen_link
            port = view.port(*view.chosen_port)
            if link and link.spot is not None:
                parent = next(item for item in view.node_items[scene].shape_data.ports if item.start == port.start and not item.path)
                self.inspector.show_port(scene, parent if link.screen else port, link.screen, link.spot)
            else:
                self.inspector.show_port(scene, port, self._kept_screen(scene, port))
        elif scene:
            self.inspector.show_scene(scene)
        elif view.chosen_container is not None:
            self.inspector.show_container(view.chosen_container)
        elif view.chosen_nodes:
            self.inspector.show_nothing(f"{len(view.chosen_nodes)} 個のノードを選んでいます。ドラッグで、まとめて動かせます。")
        else:
            self.inspector.show_nothing()
        if scene:
            self.quiet = True
            self.list.show_current(scene)
            self.quiet = False

    def _kept_screen(self, scene, port):
        """同じきっかけを編集し続けている間は、上書きの選択を保つ。"""
        panel = self.inspector.start_panel
        same = panel.port is not None and (panel.scene, panel.port.start) == (scene, port.start) and port.start
        return panel.screen if same and panel.screen in flowing.using(self.project, scene) else None

    # ---- 編集の入口

    def apply(self, items, label, merge=None, confirm=False, follow=None):
        """follow は (シーン, 前のきっかけの ID, 新しい ID)。変えた後も、同じきっかけを選び続ける。"""
        chosen = self.view.chosen_port
        done = self.host.edit(items, label, merge, confirm)
        if done and follow and chosen:
            self.pick_start(follow[0], follow[2])
        return done

    def tell(self, text):
        self.host.ask("できませんでした", text, ["閉じる"])

    def pick(self, title, options):
        """マウスの位置に選択肢を示し、選んだ番号を返す。選ばなければ None。"""
        menu = QMenu(self)
        entry = menu.addAction(title)
        entry.setEnabled(False)
        menu.addSeparator()
        made = [menu.addAction(text) for text in options]
        for entry in made:
            entry.setToolTip("これを選んで、続けます")
        attach(menu)
        found = self.host.hold(lambda: menu.exec(QCursor.pos()))
        menu.deleteLater()
        return made.index(found) if found in made else None

    def run(self, dialog):
        """入力の画面を開き、決めたら True。"""
        done = self.host.hold(dialog.exec)
        dialog.deleteLater()
        return bool(done)

    # ---- ノード

    def move_nodes(self, places, change=None, shifts=None):
        """change は、コンテナの出入り。shifts は、一緒に動いた枠。"""
        project = self.project
        items = flowing.settle_places(project, places) + [flowing.move_node(id, place) for id, place in places.items()]
        if change or shifts:
            items.append(flowing.regroup(project, *(change or ((), None)), shifts=shifts))
        if not self.apply(items, "ノードを動かす"):
            self.refresh()

    def arrange(self):
        if self.project.model.scenes and self.apply([dict(op="ArrangeNodes")], "ノードを並べ直す"):
            self.view_all()

    def middle(self):
        """表示の中央。制作データの座標とする。"""
        spot = self.view.mapToScene(self.view.viewport().rect().center())
        return spot.x() - 120, -spot.y() + 60

    def settled(self, place):
        """新しく置く位置。設定に従って、グリッドに揃える。"""
        return tuple(self.view.near(value) for value in place) if self.view.snap else place

    def create(self, kind, place, more=None, inside=None):
        """新しいシーンを作る画面を開き、作った ID を返す。more は、同時に行う操作。inside は、入れるコンテナの番号。"""
        dialog = SceneDialog(self, self.project, kind, fixed=more is not None)
        if not self.run(dialog):
            return None
        kind, id, name, memo = dialog.answer
        first = [dict(op="SetProject", values=dict(startScreen=id))] if kind == "Screen" and self.project.model.project.data["startScreen"] is None else []
        items = [*flowing.settle_places(self.project), flowing.create_scene(kind, id, name, memo), flowing.move_node(id, flowing.free_place(self.project, self.settled(place), inside)), *first,
                 *(() if inside is None else [flowing.regroup(self.project, [id], inside)]), *(more(id, kind) if more else ())]
        if not self.apply(items, f"{LABELS[kind]} {id} を加える"):
            return None
        self.pick_node(id)
        return id

    def new_scene(self, kind, place=None, group=None):
        """group は、シーンの一覧で入れるグループ。"""
        if group is not None:
            return self.create(kind, self.middle(), lambda id, _: [dict(op="MoveScene", id=id, group=group)])
        return self.create(kind, place or self.middle(), inside=place and self.container_at(place))

    def set_first(self, id):
        self.apply([dict(op="SetProject", values=dict(startScreen=id))], "開始スクリーンを変える")

    def rename_scene(self, id):
        dialog = NameDialog(self, "シーンの ID を変える", "シーン", id, self.project.model.scenes.keys() - {id}, "参照している箇所も、すべて直します。")
        if self.run(dialog) and dialog.result_id != id:
            if self.apply([dict(op="RenameScene", id=id, to=dialog.result_id)], f"{id} の ID を変える"):
                self.pick_node(dialog.result_id)

    def describe_scene(self, id):
        data = self.project.model.scenes[id].data
        dialog = WordsDialog(self, f"{id} の名前と説明", "決定", data["name"], data["memo"],
                             ("一覧とノードに示す名前です。日本語を使えます。空にすると、ID を示します", "画面の目的や、条件による違いを、AI に伝えます"))
        if self.run(dialog):
            values = {name: value for name, value in dialog.answer.items() if value != data[name]}
            if values:
                self.apply([dict(op="SetScene", id=id, values=values)], f"{id} の名前と説明を変える")

    def duplicate_scene(self, id):
        dialog = NameDialog(self, "シーンを複製する", "シーン", flowing.numbered(id, {name.casefold() for name in self.project.model.scenes}), self.project.model.scenes)
        if self.run(dialog):
            item = self.view.node_items[id]
            inside = flowing.container_of(self.project, id)
            place = flowing.free_place(self.project, self.settled((item.x(), -item.y())), inside)
            items = [*flowing.settle_places(self.project), dict(op="DuplicateScene", id=id, to=dialog.result_id), flowing.move_node(dialog.result_id, place)]
            if inside is not None:
                items.append(flowing.regroup(self.project, [dialog.result_id], inside))
            if (group := scene_groups.of(self.project.model, id)) is not None:
                items.append(dict(op="MoveScene", id=dialog.result_id, group=group))
            if self.apply(items, f"{id} を複製する"):
                self.pick_node(dialog.result_id)

    def delete_scene(self, id):
        self.delete_scenes([id])

    def delete_scenes(self, ids):
        """確認してから、まとめて消す。"""
        scenes = [self.project.model.scenes[id] for id in ids]
        words = [f"{LABELS[scene.kind]}「{scene.data['name'] or scene.id}」" + (f"（{scene.id}）" if scene.data["name"] else "") for scene in scenes]
        most = 10
        text = words[0] if len(words) == 1 else f"次の {len(words)} 個のシーン"
        detail = "" if len(words) == 1 else "\n".join([*words[:most], *([f"ほか {len(words) - most} 個"] if len(words) > most else [])]) + "\n\n"
        if self.host.ask("シーンの削除", f"{text}を削除します。本当によろしいですか？", ["削除する", "キャンセル"], f"{detail}削除した後も、「元に戻す」で戻せます。") != 0:
            return
        first = self.project.model.project.data["startScreen"] in ids
        items = [dict(op="SetProject", values=dict(startScreen=None))] if first else []
        self.apply([*items, *(dict(op="DeleteScene", id=id) for id in ids)], f"{'、'.join(ids)} を削除する", confirm=True)

    # ---- コンテナ

    def container_at(self, place):
        """制作データの座標の点を含む、開いたコンテナの番号。"""
        item = self.view.container_at(QPointF(place[0], -place[1]))
        return item.index if item and not item.closed else None

    def group(self):
        """選んだシーンを、新しいコンテナにまとめる。名前と説明は、後から変える。"""
        ids = [id for id in self.project.model.scenes if id in self.view.chosen_nodes]
        if not ids:
            return
        if self.regroup(ids, None, "コンテナにまとめる", name="コンテナ"):
            self.view.choose(container=len(self.project.model.view.data["containers"]) - 1)

    def new_container(self, place):
        """空のコンテナを、place を左上の角として加える。名前と説明は、後から変える。"""
        found = flowing.containers(self.project)
        found.append(dict(name="コンテナ", position=[round(value) for value in self.settled(place)], size=list(graph.EMPTY), scenes=[]))
        if self.apply([dict(op="SetContainers", containers=found)], "コンテナを加える"):
            self.view.choose(container=len(found) - 1)

    def resize_container(self, index, place, size):
        if not self.set_container(index, dict(position=[round(value) for value in place], size=[round(value) for value in size]), "コンテナの大きさを変える"):
            self.refresh()

    def regroup(self, ids, index=None, label="コンテナの中身を変える", **new):
        return self.apply([*flowing.settle_places(self.project), flowing.regroup(self.project, ids, index, **new)], label)

    def set_container(self, index, values, label):
        found = flowing.containers(self.project)
        found[index] |= values
        return self.apply([*flowing.settle_places(self.project), dict(op="SetContainers", containers=found)], label)

    def toggle_container(self, index):
        closed = self.project.model.view.data["containers"][index]["closed"]
        self.set_container(index, dict(closed=not closed), "コンテナを開く" if closed else "コンテナを折り畳む")

    def edit_container(self, index):
        data = self.project.model.view.data["containers"][index]
        dialog = WordsDialog(self, "コンテナの名前と説明を変える", "決定", data["name"], data["memo"])
        if self.run(dialog):
            self.set_container(index, dialog.answer, "コンテナの名前と説明を変える")

    def delete_container(self, index):
        found = flowing.containers(self.project)
        del found[index]
        self.apply([dict(op="SetContainers", containers=found)], "コンテナを解く")

    # ---- 再利用する部品

    def show_component_menu(self, spot):
        item = self.components.itemAt(spot)
        if item is None:
            return
        id, menu = item.data(ROLE), QMenu(self)
        for text, tip, action in (("開く", "部品の内容を、タブで開きます", self.component_opened.emit),
                                  ("使っている場所…", "この部品を置いている場所の一覧を示します", lambda id: show_places(self.host, "component", id)),
                                  ("ID を変える…", "使っている箇所も、すべて直します", self.rename_component),
                                  ("複製…", "同じ内容の、新しい部品を作ります", self.duplicate_component), ("消す", "この部品を消します。使われていると、消せません", self.delete_component)):
            entry = menu.addAction(text)
            entry.setToolTip(tip)
            entry.triggered.connect(lambda _, action=action: action(id))
        attach(menu)
        self.host.hold(lambda: menu.exec(self.components.viewport().mapToGlobal(spot)))
        menu.deleteLater()

    def new_component(self):
        known = self.project.model.components
        dialog = NameDialog(self, "再利用する部品を作る", "再利用する部品", flowing.counted("Component", known), known)
        if self.run(dialog):
            area = self.project.model.project.data["resolution"]["size"]
            root = dict(id="Root", type="Panel", rect=dict(sizeDelta=[max(8, round(area[0] * 0.3 / 8) * 8), max(8, round(area[1] * 0.12 / 8) * 8)]))
            if self.apply([dict(op="CreateComponent", id=dialog.result_id, values=dict(root=root))], f"再利用する部品 {dialog.result_id} を作る"):
                self.component_opened.emit(dialog.result_id)

    def rename_component(self, id):
        dialog = NameDialog(self, "再利用する部品の ID を変える", "再利用する部品", id, self.project.model.components.keys() - {id}, "使っている箇所も、すべて直します。")
        if self.run(dialog) and dialog.result_id != id:
            self.apply([dict(op="RenameComponent", id=id, to=dialog.result_id)], f"{id} の ID を変える")

    def duplicate_component(self, id):
        known = self.project.model.components
        dialog = NameDialog(self, "再利用する部品を複製する", "再利用する部品", flowing.numbered(id, {name.casefold() for name in known}), known)
        if self.run(dialog):
            self.apply([dict(op="DuplicateComponent", id=id, to=dialog.result_id)], f"{id} を複製する")

    def delete_component(self, id):
        self.apply([dict(op="DeleteComponent", id=id)], f"{id} を消す", confirm=True)

    def delete_chosen(self):
        """Delete キー。線、注釈、ノードの順に、選んでいるものを消す。"""
        view = self.view
        if link := view.chosen_link:
            self.delete_link(link)
        elif view.chosen_note is not None:
            self.delete_note(view.chosen_note)
        elif view.chosen_container is not None:
            self.delete_container(view.chosen_container)
        elif view.chosen_nodes and not view.chosen_port:
            self.delete_scenes(sorted(view.chosen_nodes))

    # ---- 遷移

    def delete_link(self, link):
        if link.spot is None:
            items = flowing.set_tab(self.project, link.scene, link.port[0], None)
        else:
            port = self.view.port(link.scene, link.port)
            items = flowing.disconnect(self.project, flowing.place_of(link.scene, port, link.screen), link.spot)
        self.apply(items, f"{link.scene} から {link.target} への遷移を消す")

    def _way(self, scene, port, screen):
        """すでに移る動作があるときに、置き換えるか分岐にするかを尋ねる。(進めるか, 方法)。"""
        if port.fixed == "tab" or not flowing.crowded(self.project, flowing.place_of(scene, port, screen), port.path):
            return True, None
        found = self.pick("この端子には、移る動作がすでにあります", ["置き換える", "分岐にする", "やめる"])
        return found in (0, 1), {0: flowing.REPLACE, 1: flowing.BRANCH}.get(found)

    def _screen_for(self, scene, port):
        """上書きした動作を右で編集している間は、線もその動作に加える。"""
        return self._kept_screen(scene, port) if port.fixed is None and not port.path else None

    def connect_to(self, scene, port, target):
        kind, screen = self.project.model.scenes[target].kind, self._screen_for(scene, port)
        going, how = self._way(scene, port, screen)
        if not going:
            return False
        label = f"{scene} から {target} への遷移を加える"
        if port.fixed == "tab":
            if kind == "Layout":
                return self.apply(flowing.set_tab(self.project, scene, port.element, target), label)
            place = flowing.Place(scene, port.element, None, "Selected")
            return self.apply(flowing.connect(self.project, place, (), target), label)
        return self.apply(flowing.connect(self.project, flowing.place_of(scene, port, screen), port.path, target, how), label)

    def connect_new(self, scene, port, spot):
        """何もない所へ引いた線。種類を選び、新しいシーンを作ってつなぐ。"""
        found = self.pick("新しいシーンを作ってつなぐ", list(LABELS.values()))
        if found is None:
            return None
        screen = self._screen_for(scene, port)
        wanted = list(LABELS)[found]
        going, how = self._way(scene, port, screen)
        if not going:
            return None

        def more(id, kind):
            if port.fixed == "tab" and kind == "Layout":
                return flowing.set_tab(self.project, scene, port.element, id, True)
            place = flowing.Place(scene, port.element, None, "Selected") if port.fixed == "tab" else flowing.place_of(scene, port, screen)
            return flowing.connect(self.project, place, port.path, id, how, kind)
        return self.create(wanted, (spot.x(), -spot.y() + 22), more, self.container_at((spot.x(), -spot.y())))

    def add_layout(self, screen, layout):
        self.apply([dict(op="SetScreenLayout", screen=screen, layout=layout)], f"{screen} に {layout} を加える")

    def add_part(self, scene):
        dialog = PartDialog(self, self.project, scene)
        if self.run(dialog):
            kind, id, text, component = dialog.answer
            self.apply(flowing.add_part(self.project, scene, kind, id, text, component), f"部品 {id} を加える")

    def add_start(self, scene, element, event):
        items, place = flowing.add_start(self.project, scene, element, event)
        if self.apply(items, "きっかけを加える"):
            self.pick_start(scene, place.start)

    # ---- 注釈

    @property
    def notes(self):
        return [dict(item) for item in self.project.model.view.data["notes"]]

    def set_notes(self, notes, label):
        return self.apply([dict(op="SetNotes", notes=notes)], label)

    def new_note(self, place=None):
        dialog = NoteDialog(self)
        if self.run(dialog):
            x, y = self.settled(place or self.middle())
            if self.set_notes([*self.notes, dict(text=dialog.answer, position=[round(x), round(y)], size=list(NOTE_SIZE))], "注釈を加える"):
                self.view.choose(note=len(self.notes) - 1)

    def edit_note(self, index):
        notes = self.notes
        dialog = NoteDialog(self, notes[index]["text"])
        if self.run(dialog):
            notes[index]["text"] = dialog.answer
            self.set_notes(notes, "注釈の文を変える")

    def move_note(self, index, position, size):
        notes = self.notes
        notes[index] |= dict(position=[round(value) for value in position], size=[round(value) for value in size])
        if not self.set_notes(notes, "注釈を動かす"):
            self.refresh()

    def delete_note(self, index):
        notes = self.notes
        del notes[index]
        self.set_notes(notes, "注釈を消す")

    # ---- 右クリックのメニュー

    def show_menu(self, item, spot):
        menu = QMenu(self)
        place = spot.x(), -spot.y()

        def add(text, tip, action, on=True):
            entry = QAction(text, menu, toolTip=tip, enabled=on)
            entry.triggered.connect(lambda _: action())
            menu.addAction(entry)
        if isinstance(item, NodeItem) and not self.view.chosen_port:
            id = item.id
            kind = item.shape_data.document.kind
            add("編集", "シーンの内容を、タブで開いて編集します", lambda: self.opened.emit(id))
            add("ここからプレビュー", "このシーンから再生します", lambda: self.preview_wanted.emit(id))
            menu.addSeparator()
            if kind == "Screen":
                add("開始スクリーンに設定する", "起動したときに、最初に表示するスクリーンにします", lambda: self.set_first(id), not item.first)
            add("名前と説明を設定…", "一覧とノードに示す名前と、AI に伝える説明を変えます", lambda: self.describe_scene(id))
            add("部品を加える…", "動作の起点になる部品を、仮の位置に加えます", lambda: self.add_part(id))
            add("使っている場所…", "このシーンへ移るか、開く場所の一覧を示します", lambda: show_places(self.host, kind.lower(), id))
            add("ID を変える…", "参照している箇所も、すべて直します", lambda: self.rename_scene(id))
            add("複製…", "同じ内容の、新しいシーンを作ります", lambda: self.duplicate_scene(id))
            menu.addSeparator()
            chosen, own = [name for name in self.project.model.scenes if name in self.view.chosen_nodes], flowing.container_of(self.project, id)
            add("コンテナにまとめる", "選んでいるシーンを、新しいコンテナにまとめます", self.group)
            for index, box in enumerate(self.project.model.view.data["containers"]):
                if index != own:
                    add(f"「{box['name'] or 'コンテナ'}」に入れる", "選んでいるシーンを、このコンテナに入れます。位置は変わりません", lambda index=index: self.regroup(chosen, index))
            if own is not None:
                add("コンテナから出す", "選んでいるシーンを、コンテナから出します。位置は変わりません", lambda: self.regroup(chosen))
            menu.addSeparator()
            add("削除…", "確認してから、選んでいるシーンを消します。ほかから参照されていると、消せません", self.delete_chosen)
        elif isinstance(item, ContainerItem):
            index = item.index
            add("開く" if item.closed else "折り畳む", "中のシーンを隠して小さく示すか、元の大きさで示します", lambda: self.toggle_container(index))
            add("名前と説明を変える…", "コンテナの名前と説明を変えます", lambda: self.edit_container(index))
            add("大きさを中身に合わせる", "枠を、中のシーンがちょうど収まる大きさに戻し、シーンに合わせて変わるようにします",
                lambda: self.set_container(index, dict(size=None), "コンテナの大きさを中身に合わせる"), item.data["size"] is not None and bool(item.members))
            add("コンテナを解く", "枠だけを消します。中のシーンは残ります", lambda: self.delete_container(index))
        elif isinstance(item, EdgeItem):
            add("この遷移を消す", "線の示す動作を消します", self.delete_chosen)
        elif isinstance(item, NoteItem):
            add("文を変える…", "注釈の文を変えます", lambda: self.edit_note(item.index))
            add("消す", "注釈を消します", self.delete_chosen)
        elif item is None:
            for kind, label in LABELS.items():
                add(f"{label}を加える…", f"新しい{label}を、ここに加えます", lambda kind=kind: self.new_scene(kind, place))
            add("コンテナを加える", "シーンをまとめる空のコンテナを、ここに加えます。シーンをドラッグして入れます", lambda: self.new_container(place), self.view.container_at(spot) is None)
            menu.addSeparator()
            add("注釈を加える…", "フロー編集にだけ示すメモを、ここに加えます", lambda: self.new_note(place))
            add("並べ直す", "すべてのノードを並べ直します", self.arrange)
        else:
            return
        attach(menu)
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(QCursor.pos())

    # ---- 検証

    def show_problems(self, errors, warnings, hidden):
        marks, messages = {}, {}
        for index, items in enumerate((errors, warnings)):
            for problem in items:
                scene = problem.place.get("scene")
                if scene:
                    count = marks.setdefault(scene, [0, 0])
                    count[index] += 1
                    messages.setdefault(scene, []).append(problem.message)
        self.view.set_marks({id: tuple(count) for id, count in marks.items()}, messages)
        self.problems.show_problems(errors, warnings, library.suppressions(self.project.model, hidden))

    def locate_problem(self, problem):
        """問題のある箇所を選ぶ。部品の問題は、その部品の端子があれば選ぶ。"""
        scene, element = problem.place.get("scene"), problem.place.get("element")
        if scene is None:
            self.host.go(problem.place)
            return
        if not self.select(scene):
            return
        ports = self.view.node_items[scene].shape_data.ports
        path = problem.place.get("path", "")
        for port in ports:
            inside = path.startswith(("interactions", "triggers")) or problem.code in ("NO_ACTION", "LAYOUT_NOT_LISTED", "BACK_WITHOUT_HISTORY")
            if element and port.element == element and not port.path and inside:
                self.pick_port(scene, port_key(port))
                return

    def locate(self, scene, trigger):
        """プレビューで押した動作の、きっかけを選ぶ。"""
        if self.select(scene) and trigger:
            self.pick_start(scene, trigger)
