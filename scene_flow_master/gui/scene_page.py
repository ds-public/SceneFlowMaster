"""シーン編集の画面。1 つのシーンか、再利用する部品の UI デザインを編集する。

documents/05-GuiSpecification.md 第 3 章。編集は、すべて操作列に直して host に渡す。
"""

import json

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QAction, QCursor
from PySide6.QtWidgets import (
    QAbstractSpinBox, QApplication, QComboBox, QHBoxLayout, QLabel, QLineEdit, QMenu, QPlainTextEdit, QPushButton, QScrollArea, QSplitter, QVBoxLayout,
    QWidget)

from ..adapters import settings
from ..application import composing, flowing, library, rendering
from ..application.easel import Easel
from ..core import graph
from ..core.model import elements
from ..core.problem import Problem
from .canvas_bar import CanvasBar
from .element_panel import ElementPanel
from .flow_inspector import StartPanel, button
from .folding import FoldTabs, SideBox
from .guide_view import DEVICES
from .part_icons import part_icon
from .problem_list import ProblemList
from .rooms import Rooms
from .scene_canvas import SceneCanvas
from .scene_dialogs import NameDialog, id_problem
from .scene_settings import ComponentPanel, ManyPanel, SettingPanel, align_buttons
from .scene_tree import Palette, SceneTree, part_tip, part_words
from .schema_fields import choices
from .shelves import Shelves
from .tips import attach
from .tween_panel import TweenPanel
from .widgets import Number, scene_label

K, CONTROL = Qt.Key, Qt.KeyboardModifier.ControlModifier
# 写した部品の目印。独自の形式で置くと、PySide6 が終了時に落ちるため、文字として置く
CLIP = "SceneFlowMasterElements"
TYPING = QLineEdit, QPlainTextEdit, QAbstractSpinBox


class ScenePage(QWidget):
    """component なら、再利用する部品を編集する。"""

    def __init__(self, host, id, component=False):
        super().__init__()
        self.host, self.id, self.component = host, id, component
        # 背後のスクリーン、一緒に示すレイアウト、広さ。シーンのデータには残さない
        self.screen, self.layouts, self.area = None, None, None
        self.moment = self.start = self.moving = None
        self.errors, self.warnings, self.hidden = [], [], []
        self.pastes = 0
        # ヒエラルキーの目の印で、編集の間だけ隠した部品の ID。データには残さない
        self.veiled = set()
        self.canvas = SceneCanvas(self.make_easel)
        self.build()
        canvas = self.canvas
        for signal, action in ((canvas.chosen_changed, self.show_chosen), (canvas.placed, self.place), (canvas.linked, self.link), (canvas.dropped, self.drop_part),
                               (canvas.stretched, self.set_area), (canvas.menu_wanted, self.show_menu), (canvas.zoomed, self.show_zoom), (canvas.told, self.note.setText)):
            signal.connect(action)

    # ---- 組み立て

    def build(self):
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 4, 0, 0)
        column.addLayout(self._build_tools())
        self.tree, self.palette_list = SceneTree(), Palette()
        self.tree.chosen_changed.connect(self.canvas.choose)
        self.tree.moved.connect(self.move_into)
        self.tree.dropped.connect(self.drop_row)
        self.tree.menu_wanted.connect(lambda spot: self.show_menu(None, spot))
        self.tree.veil_wanted.connect(self.veil)
        self.palette_list.wanted.connect(self.add_part)
        self.shelves = left = Shelves((
            ("Parts", "UI", "追加できる UI の一覧を、開くか折り畳みます", self.palette_list, 230),
            ("Tree", "ヒエラルキー", "このシーンに置いた UI の一覧を、開くか折り畳みます", self.tree, 400)))
        left.switched.connect(lambda name, on: settings.save(**{f"scene{name}": on}))
        self.tween_panel, self.problems = TweenPanel(self), ProblemList(self.host, False)
        self.problems.located.connect(self.locate_problem)
        self.below = FoldTabs(190, "Tween と検証を、折り畳むか、開きます")
        self.below.switched.connect(lambda on: settings.save(sceneBelow=on))
        self.below.turning.connect(lambda on: self.tween_panel.lend_player(None if on else self.below.shelf.layout()))
        self.below.addTab(self.tween_panel, "Tween")
        self.below.addTab(self.problems, "検証")
        middle = QSplitter(Qt.Orientation.Vertical, childrenCollapsible=False)
        self.bar = CanvasBar()
        self.bar.chosen.connect(self.set_grid)
        stand = QWidget()
        room = QVBoxLayout(stand)
        room.setContentsMargins(0, 0, 0, 0)
        room.setSpacing(2)
        room.addWidget(self.bar)
        room.addWidget(self.canvas, 1)
        middle.addWidget(stand)
        middle.addWidget(self.below)
        middle.setStretchFactor(0, 1)
        whole = QSplitter(childrenCollapsible=False)
        self.side_box = SideBox(self._build_inspector(), 360, "右側を折り畳み、画面を広く示します", "右側の、選んだものの編集を開きます")
        self.side_box.switched.connect(lambda on: settings.save(sceneSide=on))
        for widget in (left, middle, self.side_box):
            whole.addWidget(widget)
        whole.setStretchFactor(1, 1)
        self.whole_split, self.middle_split = whole, middle
        self.rooms = [
            Rooms(whole, "sceneWhole", (210, 700, 360), 1, told=lambda sizes: setattr(self.side_box, "room", sizes[2])),
            Rooms(middle, "sceneMiddle", (520, 190), 0, told=lambda sizes: setattr(self.below, "room", sizes[1])),
            Rooms(left, "sceneLeft", left.rooms.values(), read=lambda _: list(left.rooms.values()), write=lambda sizes: left.show_rooms(dict(zip(left.rooms, sizes))))]
        self.show_folds()
        column.addWidget(whole, 1)

    def _build_tools(self):
        line = QHBoxLayout()
        self.place_mode = QPushButton("配置", checkable=True, checked=True, toolTip="部品を選び、動かします")
        self.focus_mode = QPushButton("カーソルの移動", checkable=True, toolTip="コンソール操作のカーソルの移動先を、矢印で示します。部品の辺の丸からドラッグして、移動先を指定します")
        self.place_mode.clicked.connect(lambda: self.show_moves(False))
        self.focus_mode.clicked.connect(lambda: self.show_moves(True))
        line.addWidget(self.place_mode)
        line.addWidget(self.focus_mode)
        self.behind_label, self.behind_box = QLabel("背後"), QComboBox(toolTip="背後に薄く示すスクリーンです。データは変わりません")
        self.behind_box.activated.connect(lambda _: self.set_screen(self.behind_box.currentData()))
        self.layout_button = QPushButton("レイアウト", toolTip="一緒に示すレイアウトを選びます。データは変わりません")
        self.layout_menu = QMenu(self)
        self.layout_menu.aboutToShow.connect(self.fill_layouts)
        self.layout_button.setMenu(self.layout_menu)
        self.width_box, self.height_box = Number(1, 8192, 1), Number(1, 8192, 1)
        for box, tip in ((self.width_box, "確かめる広さの幅です。データは変わりません"), (self.height_box, "確かめる広さの高さです。データは変わりません")):
            box.setToolTip(tip)
            box.valueChanged.connect(lambda _: self.set_area(self.width_box.value(), self.height_box.value()))
        self.area_label = QLabel("広さ")
        self.area_button = button("元の広さ", "初期の広さに戻します", lambda: self.set_area(*self.project.model.project.data["resolution"]["size"]))
        for widget in (self.behind_label, self.behind_box, self.layout_button, self.area_label, self.width_box, self.height_box, self.area_button):
            line.addWidget(widget)
        self.device_box = QComboBox(toolTip="入力ガイドの図柄を、どの機器で示すかです。データは変わりません")
        for name, device in DEVICES.items():
            self.device_box.addItem(name, device)
        self.device_box.activated.connect(lambda _: self.refresh())
        line.addWidget(QLabel("図柄"))
        line.addWidget(self.device_box)
        self.note = QLabel("")
        line.addWidget(self.note, 1)
        self.play_button = button("プレビュー", "このシーンから再生します  Shift+F5", self.host.preview_scene)
        line.addWidget(self.play_button)
        self.zoom_label = QLabel("")
        line.addWidget(self.zoom_label)
        line.addWidget(button("全体", "画面の全体が収まるように示します", self.canvas.fit))
        line.addWidget(button("100%", "仮想画面の 1 ピクセルを、モニターの 1 ピクセルで示します", lambda: self.canvas.zoom_to(1)))
        return line

    def _build_inspector(self):
        self.element_panel, self.many_panel = ElementPanel(self), ManyPanel(self)
        self.setting_panel = ComponentPanel(self) if self.component else SettingPanel(self)
        self.start_panel = StartPanel(self)
        self.panels = self.element_panel, self.many_panel, self.setting_panel, self.start_panel
        body = QWidget(objectName="panel")
        column = QVBoxLayout(body)
        for widget in self.panels:
            column.addWidget(widget)
        self.inspector = QScrollArea(widgetResizable=True)
        self.inspector.setProperty("tight", True)
        self.inspector.setFrameShape(QScrollArea.Shape.NoFrame)
        self.inspector.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.inspector.setMinimumWidth(342)
        self.inspector.setWidget(body)
        return self.inspector

    # ---- 内容

    @property
    def project(self):
        return self.host.project

    @property
    def table(self):
        return self.project.model.components if self.component else self.project.model.scenes

    @property
    def document(self):
        return self.table[self.id]

    @property
    def exists(self):
        return self.id in self.table

    @property
    def dragging(self):
        return self.canvas.drag is not None or self.tween_panel.timeline.drag is not None

    def make_easel(self, document):
        states = {}
        if self.element_panel.state != "Normal" and len(self.canvas.chosen) == 1:
            states = {self.canvas.chosen[0]: {self.element_panel.state}}
        return Easel(self.project, document, self.area, self.screen, self.shown_layouts(), states, self.moment, self.veiled, self.moving, DEVICES[self.device_box.currentText()])

    def refresh(self):
        """今の内容に合わせる。"""
        if not self.exists:
            return
        document, model = self.document, self.project.model
        resolution = model.project.data["resolution"]
        least = resolution.get("minSize", resolution["size"])
        if resolution["mode"] == "Fixed" or self.area and any(value < low for value, low in zip(self.area, least)):
            self.area = None
        if self.screen not in model.scenes:
            self.screen = None
        if self.layouts is None and self.screen is None and document.kind in ("Layout", "Dialog"):
            # 初めて開いたときは、表示されるスクリーンの 1 つを、背後に示す
            self.screen = next(iter(sorted(flowing.shown_on(model, self.id))), None)
            self.layouts = {}
        kinds = composing.kinds(model, document)
        if self.palette_list.count() != len(kinds):
            self.palette_list.show_kinds(kinds)
        self.moment = None
        self.tween_panel.stop()
        self.canvas.still = False
        self.veiled &= set(composing.names(document))
        self._load_tools(resolution)
        self.canvas.show_document(document)
        self.filter_problems()
        self.show_tree()
        self.show_folds()
        self.show_chosen(True)

    def show_tree(self):
        self.tree.show_document(self.document, self.canvas.chosen, self.canvas.marked, self.project.model, self.veiled)

    def veil(self, id, on):
        """編集の間だけ、部品とその子を隠す。on なら隠す。"""
        self.veiled = self.veiled | {id} if on else self.veiled - {id}
        self.tree.show_veiled(self.veiled)
        self.canvas.redraw()

    def show_folds(self):
        """ほかのタブで変えた開閉と、領域の大きさに合わせる。"""
        for name in self.shelves.folds:
            self.shelves.show_opened(name, settings.scene_shelf(name))
        self.side_box.show_opened(settings.scene_shelf("Side"))
        self.below.show_opened(settings.scene_shelf("Below"))
        for rooms in self.rooms:
            rooms.apply()

    def _load_tools(self, resolution):
        kind, model = self.document.kind, self.project.model
        below = kind in ("Layout", "Dialog")
        for widget in (self.behind_label, self.behind_box):
            widget.setVisible(below)
        if below:
            self.behind_box.clear()
            for value, text in choices(model, "screen", "なし"):
                self.behind_box.addItem(text, value)
            self.behind_box.setCurrentIndex(max(0, self.behind_box.findData(self.screen)))
        self.layout_button.setVisible(kind == "Screen" and bool(self.document.data["layouts"]) or below and self.screen is not None)
        variable = resolution["mode"] == "Variable" and not self.component
        for widget in (self.area_label, self.width_box, self.height_box, self.area_button):
            widget.setVisible(variable)
        for box, value, low in zip((self.width_box, self.height_box), self.area or resolution["size"], resolution.get("minSize", (1, 1))):
            box.blockSignals(True)
            box.setMinimum(low)
            box.setValue(value)
            box.blockSignals(False)
        self.area_button.setEnabled(self.area is not None)
        self.play_button.setVisible(not self.component)
        self.show_bar()

    def show_chosen(self, forced=False):
        """選択に合わせて、階層と右側を替える。"""
        chosen = self.canvas.chosen
        if not forced:
            self.start = None
            self.tree.choose(chosen)
            if self.element_panel.state != "Normal":
                self.element_panel.state = "Normal"
                self.canvas.redraw()
        if len(chosen) == 1:
            self.element_panel.show_element(chosen[0])
            shown = self.element_panel
        elif chosen:
            self.many_panel.show_elements(chosen)
            shown = self.many_panel
        elif self.component:
            self.setting_panel.show_component(self.document)
            shown = self.setting_panel
        else:
            port = self.start and next((port for port in graph.ports(self.project.model, self.document) if port.element is None and not port.path and
                                        (port.start, port.fixed) == self.start), None)
            if port:
                self.start_panel.show_port(self.id, port, self._kept_screen(port))
                shown = self.start_panel
            else:
                self.start = None
                self.setting_panel.show_scene(self.id)
                shown = self.setting_panel
        for widget in self.panels:
            widget.setVisible(widget is shown)
        self.tween_panel.refresh()

    def _kept_screen(self, port):
        found = self.start_panel
        same = found.port is not None and found.port.start == port.start
        return found.screen if same and found.screen in flowing.using(self.project, self.id) else None

    def showEvent(self, event):
        super().showEvent(event)
        attach(self)

    def recolor(self):
        """配色が変わった。"""
        self.element_panel.key = None
        self.palette_list.clear()
        if self.exists:
            self.refresh()
        self.problems.fill()

    # ---- 示し方

    def shown_layouts(self):
        """一緒に示すレイアウト。選んでいなければ、最初から表示するものとする。"""
        model, kind = self.project.model, self.document.kind
        base = self.id if kind == "Screen" else self.screen
        if self.component or base is None:
            return []
        group = self.document.data.get("group")
        found = []
        for use in model.scenes[base].data["layouts"]:
            id = use["layout"]
            if id not in model.scenes or id == self.id:
                continue
            # 同じグループのものは、同時に表示しない
            first = use["initial"] and not (group and model.scenes[id].data["group"] == group)
            if (self.layouts or {}).get(id, first):
                found.append(id)
        return found

    def fill_layouts(self):
        self.layout_menu.clear()
        base = self.id if self.document.kind == "Screen" else self.screen
        shown = self.shown_layouts()
        for use in self.project.model.scenes[base].data["layouts"]:
            item = self.project.model.scenes.get(use["layout"])
            if item is not None and item.id != self.id:
                entry = self.layout_menu.addAction(scene_label(item))
                entry.setToolTip("編集画面に示すかを切り替えます。データは変わりません")
                entry.setCheckable(True)
                entry.setChecked(item.id in shown)
                entry.triggered.connect(lambda on, id=item.id: self.show_layout(id, on))

    def show_layout(self, id, on):
        self.layouts = (self.layouts or {}) | {id: on}
        scenes = self.project.model.scenes
        if on and (group := scenes[id].data["group"]):
            self.layouts |= {other: False for other in self.shown_layouts() if other != id and scenes[other].data["group"] == group}
        self.refresh()

    def set_screen(self, id):
        self.screen, self.layouts = id, {}
        self.refresh()

    def set_area(self, width, height):
        """確かめる広さ。小さすぎれば、最小の広さにする。"""
        resolution = self.project.model.project.data["resolution"]
        least = resolution.get("minSize", (1, 1))
        size = [min(max(value, low), rendering.MOST) for value, low in zip((width, height), least)]
        self.area = None if size == list(resolution["size"]) else tuple(size)
        self._load_tools(resolution)
        self.canvas.redraw()

    def show_moves(self, on):
        self.place_mode.setChecked(not on)
        self.focus_mode.setChecked(on)
        self.canvas.arrows = on
        self.canvas.redraw()

    def show_bar(self):
        """解像度と、すべてのタブで共通のグリッドを示す。"""
        self.canvas.grid = settings.scene_grid()
        self.bar.show_values(self.project.model.project.data["resolution"], self.canvas.grid)
        self.canvas.update()

    def set_grid(self, size):
        settings.save(sceneGrid=size)
        self.show_bar()

    def show_zoom(self):
        self.zoom_label.setText(f"{self.canvas.zoom * 100:.0f}%")

    def show_state(self, state):
        self.canvas.redraw()
        self.element_panel.show_element(self.element_panel.id)

    def show_moment(self, moment, only=None):
        """Tween の途中の姿を示す。None なら、配置した姿に戻す。only は、動かす Tween の (部品の ID, 番号)。"""
        self.moving = only
        self.moment, self.canvas.still = moment, moment is not None
        self.canvas.redraw()

    # ---- 検証

    def show_problems(self, errors, warnings, hidden):
        """このシーンの問題だけを示す。"""
        self.errors, self.warnings, self.hidden = errors, warnings, hidden
        if self.exists and self.isVisible():
            self.filter_problems()
            self.tree.mark(self.canvas.marked)

    def filter_problems(self):
        file = self.document.file

        def own(items):
            return [item for item in items if (item.place.get("scene") == self.id if not self.component else item.place.get("file") == file)]
        errors, warnings = own(self.errors), own(self.warnings)
        self.canvas.marked = {item.place["element"]: "warning" for item in warnings if item.place.get("element")} | {
            item.place["element"]: "error" for item in errors if item.place.get("element")}
        self.canvas.update()
        entries = [] if self.component else [entry for entry in library.suppressions(self.project.model, self.hidden) if entry[0] == self.id]
        self.problems.show_problems(errors, warnings, entries)
        self.below.setTabText(1, f"検証（エラー {len(errors)}、警告 {len(warnings)}）" if errors or warnings else "検証")

    def locate_problem(self, problem):
        element = problem.place.get("element")
        self.canvas.choose([element] if element in composing.names(self.document) else [])

    def locate(self, element):
        """ほかの画面から、部品を選ぶ。"""
        if element in composing.names(self.document):
            self.canvas.choose([element])

    # ---- 編集の入口

    def apply(self, items, label, merge=None, confirm=False, follow=None):
        if follow and self.start:
            # きっかけの ID を変えた後も、同じきっかけを選び続ける
            before, self.start = self.start, (follow[2], self.start[1])
            if self.host.edit(items, label, merge, confirm):
                return True
            self.start = before
            return False
        return self.host.edit(items, label, merge and (self.component, self.id, merge), confirm)

    def tell(self, text):
        self.host.ask("できませんでした", text, ["閉じる"])

    id_problem = staticmethod(id_problem)

    def run(self, dialog):
        done = self.host.hold(dialog.exec)
        dialog.deleteLater()
        return bool(done)

    def pick(self, title, options):
        return self.host.flow.pick(title, options)

    def place(self, rects, label, keyed):
        """ドラッグか矢印キーで変えた配置。矢印キーで続けて動かしたものは、1 つの操作にまとめる。"""
        if not self.apply(composing.set_rects(self.document, rects), label, ("keys", *map(str, rects)) if keyed else None):
            self.canvas.redraw()

    # ---- 部品

    @property
    def step(self):
        """複製と貼り付けで、ずらす量。"""
        size = self.canvas.grid if self.canvas.grid > 1 else 8
        return size, -size

    def _source(self, kind):
        """画像の素材か、再利用する部品を選ぶ。(進めるか, ID)"""
        if kind not in ("Image", "ListView", "Component"):
            return True, None
        found = choices(self.project.model, "asset:Image" if kind == "Image" else "component")
        if not found:
            self.tell("画像の素材がありません。先に、素材を取り込んでください。" if kind == "Image" else "再利用する部品がありません。先に、フロー編集の一覧から作ってください。")
            return False, None
        if len(found) == 1:
            return True, found[0][0]
        index = self.pick("表示する画像" if kind == "Image" else "使う部品", [label for _, label in found])
        return (True, found[index][0]) if index is not None else (False, None)

    def drop_part(self, kind, source, point):
        """一覧からドラッグした部品を、放した位置に加える。"""
        parent = composing.holder_at(self.canvas.easel.stage, point, self.veiled)
        self._add(kind, source or None, parent, point)

    def drop_row(self, kind, source, parent, index):
        """一覧からヒエラルキーへドラッグした部品を、その行の親のピボットの位置に加える。"""
        if parent is None and self.component:
            parent, index = self.document.data["root"]["id"], None
        node = self.canvas.node(parent) if parent else None
        if node and node.element["type"] not in composing.HOLDERS:
            node = None
        self._add(kind, source or None, node, None, index)

    def add_part(self, kind):
        """一覧でダブルクリックした部品を、選んでいる部品の中か、画面の中央に加える。"""
        chosen = self.canvas.nodes()
        parent = next((node for node in chosen if node.element["type"] in composing.HOLDERS), None) if len(chosen) == 1 else None
        stage = self.canvas.easel.stage
        if parent is None and self.component:
            parent = composing.holder_at(stage, (-1, -1))
        matrix, area = parent.inner if parent else (stage.matrix, stage.area)
        self._add(kind, None, parent, composing.layout.apply(matrix, [value / 2 for value in area]))

    def _add(self, kind, source, parent, point, index=None):
        """point は、仮想画面の位置。None なら、親のピボットの位置に置く。"""
        if self.component and parent is None:
            self.tell("根の部品が、子を置ける種類ではありません。")
            return
        if source is None:
            going, source = self._source(kind)
            if not going:
                return
        try:
            element = composing.new_element(self.project, self.document, kind, source, grid=self.canvas.grid)
            if point is None:
                element = composing.at_pivot(element, parent and parent.element)
            elif parent is not None and parent.element.get("arrange", "None") == "None" or parent is None:
                element = composing.placed(self.canvas.easel.stage, element, parent, point, self.canvas.grid)
        except Problem as exc:
            self.tell(exc.message)
            return
        if self.apply([composing.add_element(self.document, element, parent and parent.key, index)], f"{element['id']} を追加する"):
            self.canvas.choose([element["id"]])
            self.canvas.setFocus()

    def rename(self, id, to):
        chosen, self.canvas.chosen = self.canvas.chosen, [to]
        self.element_panel.id = to
        veiled = self.veiled
        self.veiled = {to if name == id else name for name in veiled}
        if self.apply([dict(op="RenameElement", **composing.key_of(self.document), id=id, to=to)], f"{id} の ID を変える"):
            return True
        self.canvas.chosen, self.element_panel.id, self.veiled = chosen, id, veiled
        return False

    def lock(self, ids, on):
        # 画面からは、確認せずにロックを外せる
        items = [dict(op="Lock" if on else "Unlock", **composing.key_of(self.document), element=id) for id in ids]
        return self.apply(items, "ロック" if on else "ロックの解除", confirm=True)

    def lock_document(self, on):
        return self.apply([dict(op="Lock" if on else "Unlock", **composing.key_of(self.document))], "ロック" if on else "ロックの解除", confirm=True)

    def switch_lock(self):
        chosen = self.canvas.chosen
        if not chosen:
            return self.lock_document(not self.document.data["locked"])
        found = [element["locked"] for _, element in elements(self.document) if element["id"] in chosen]
        return self.lock(chosen, not all(found))

    def usable(self):
        """写せる部品。根の部品は除く。"""
        root = self.document.data["root"]["id"] if self.component else None
        return [id for id in self.canvas.chosen if id != root]

    def copy(self):
        ids = self.usable()
        if not ids:
            return False
        items = composing.copied(self.project, self.document, ids)
        parent = composing.place(self.document, items[0]["id"])[0]
        source = [self.project.root.name, self.document.kind, self.id, parent]
        QApplication.clipboard().setText(json.dumps(dict(type=CLIP, source=source, items=items), ensure_ascii=False, default=float))
        self.pastes = 0
        return True

    def cut(self):
        if self.copy():
            self.delete("切り取る")
            # 切り取ったものは、元の位置に戻せるようにする
            self.pastes = -1

    @staticmethod
    def clip():
        """写してある部品。ほかのものなら None。内容の誤りは、加えるときに操作列の検査で見つける。"""
        text = QApplication.clipboard().text()
        if not text.startswith("{") or CLIP not in text[:60]:
            return None
        try:
            found = json.loads(text, parse_float=composing.Decimal)
            good = found["type"] == CLIP and found["items"] and all(isinstance(item["id"], str) for item in found["items"]) and found["source"]
        except (ValueError, KeyError, TypeError):
            return None
        return found if good else None

    def paste(self):
        found = self.clip()
        if found is None:
            return
        document, chosen, index = self.document, self.canvas.chosen, None
        parent = None
        names = {item["id"] for item in found["items"]}
        if len(chosen) == 1:
            element = next(element for _, element in elements(document) if element["id"] == chosen[0])
            if element["type"] in composing.HOLDERS and element["id"] not in names:
                parent = element["id"]
        if chosen and parent is None:
            parent, index = composing.place(document, chosen[-1])
            index += 1
        if self.component and parent is None:
            parent, index = document.data["root"]["id"], None
        same = found["source"] == [self.project.root.name, document.kind, self.id, parent]
        self.pastes += 1
        shift = tuple(value * self.pastes for value in self.step) if same else (0, 0)
        try:
            items, ids = composing.pasted(self.project, document, found["items"], parent, index, shift)
        except (Problem, KeyError, TypeError, AttributeError) as exc:
            self.tell(f"貼り付けられません。{getattr(exc, 'message', '')}")
            return
        if self.apply(items, "貼り付け"):
            self.canvas.choose(ids)

    def duplicate(self):
        ids = self.usable()
        if ids:
            items, made = composing.duplicated(self.project, self.document, ids, self.step)
            if self.apply(items, "複製"):
                self.canvas.choose(made)

    def delete(self, word="削除する"):
        ids = self.usable()
        if ids:
            self.apply(composing.delete(self.document, ids), f"{'、'.join(ids)} を{word}")

    def move_into(self, ids, parent, index):
        items = composing.move_into(self.document, ids, parent, index)
        if not items or not self.apply(items, "ヒエラルキーを変える"):
            self.show_tree()

    def reorder(self, step):
        """重なりの順を変える。step は 1（手前）、-1（奥）か、大きな数（端まで）とする。"""
        document = self.document
        ids = self.usable()
        if len(ids) != 1:
            return
        parent, index = composing.place(document, ids[0])
        many = [id for id in composing.names(document) if composing.place(document, id)[0] == parent]
        to = min(max(0, index + step), len(many) - 1)
        if to != index:
            self.apply([dict(op="MoveElement", **composing.key_of(document), id=ids[0], index=to)], "重なりの順を変える")

    def align(self, mode):
        ids = [node.key for node in composing.outermost(self.canvas.nodes())]
        word = "DistributeElements" if mode in ("Horizontal", "Vertical") else "AlignElements"
        self.apply([dict(op=word, **composing.key_of(self.document), ids=ids, mode=mode)], "揃える" if word == "AlignElements" else "等しい間隔に並べる")

    def build_align(self, lines, ids):
        lines.addRow(align_buttons(self, ids))

    # ---- カーソルの移動

    def linkable(self):
        """移動先に選べる、ほかのシーン。"""
        if self.component or self.document.kind not in ("Screen", "Layout"):
            return []
        scenes = self.project.model.scenes
        found = [scenes[id] for id in self.shown_layouts() if scenes[id].data["focusable"] and not scenes[id].data["blocksInput"]]
        if self.document.data.get("blocksInput"):
            return [item for item in found if item.data["order"] >= self.document.data["order"]]
        return ([scenes[self.screen]] if self.screen and self.document.kind == "Layout" else []) + found

    def link(self, id, direction, target):
        side = direction.lower()
        if target is None:
            found = self.pick("移動先", ["移動しない", "自動に戻す"])
            if found is None:
                return
            scene, name = None, ("None", "Auto")[found]
        else:
            scene, name = target
        self.apply(composing.set_navigation(self.document, id, side, name, scene), f"{id} のカーソルの移動先を変える")

    # ---- シーンの設定から呼ばれる操作

    def set_first(self, id):
        self.host.flow.set_first(id)

    def duplicate_scene(self, id):
        self.host.flow.duplicate_scene(id)

    def delete_scene(self, id):
        self.host.flow.delete_scene(id)

    def add_layout(self, screen, layout):
        self.host.flow.add_layout(screen, layout)

    def rename_scene(self, id):
        self._rename_document(id, "RenameScene", "シーン")

    def rename_component(self, id):
        self._rename_document(id, "RenameComponent", "再利用する部品")

    def _rename_document(self, id, op, label):
        dialog = NameDialog(self, f"{label}の ID を変える", label, id, self.table.keys() - {id}, "参照している箇所も、すべて直します。")
        if self.run(dialog) and dialog.result_id != id:
            # 先に替えておき、編集の後もタブを残す
            self.id = dialog.result_id
            if not self.host.edit([dict(op=op, id=id, to=self.id)], f"{id} の ID を変える"):
                self.id = id

    def duplicate_component(self, id):
        self.host.flow.duplicate_component(id)

    def delete_component(self, id):
        self.host.flow.delete_component(id)

    def open_component(self, id):
        self.host.open_component(id)

    def add_start(self, scene, element, event):
        items, place = flowing.add_start(self.project, scene, element, event)
        if self.apply(items, "きっかけを追加する"):
            self.show_start(element, place.start, event)

    def pick_port(self, scene, key):
        element, event, _, fixed, start = key
        self.show_start(element, start, event, fixed)

    def show_start(self, element, start, event, fixed=None):
        """きっかけの内容を、右に示す。"""
        if element is not None:
            self.element_panel.id, self.element_panel.trigger = element, (event, fixed)
            self.canvas.choose([element])
            self.element_panel.show_element(element)
        else:
            self.canvas.choose([])
            self.start = start, fixed
            self.show_chosen(True)

    def pick_node(self, _):
        self.start = None
        self.canvas.choose([])
        self.show_chosen(True)

    def make_component(self):
        """選んだ部品から、再利用する部品を作る。"""
        id = self.canvas.chosen[0]
        known = self.project.model.components
        dialog = NameDialog(self, "再利用する部品を作る", "再利用する部品", composing.numbered(id, {name.casefold() for name in known}), known, "元の部品は変わりません。動作は含めません。")
        if self.run(dialog):
            name = dialog.result_id
            if self.apply([dict(op="CreateComponent", id=name, fromElement=dict(scene=self.id, element=id))], f"再利用する部品 {name} を作る"):
                self.open_component(name)

    # ---- メニューとキー

    def show_menu(self, point, spot):
        menu = QMenu(self)
        chosen = self.canvas.chosen

        def add(text, tip, action, on=True):
            entry = QAction(text, menu, toolTip=tip, enabled=on)
            entry.triggered.connect(lambda _: action())
            menu.addAction(entry)
        if point is not None:
            under = [node.element for node in self.canvas.all_at(self.canvas.to_view(point))]
            if len(under) > 1:
                inner = menu.addMenu("ここにある部品を選ぶ")
                for element in under:
                    entry = inner.addAction(part_icon(element["type"]), part_words(element, self.project.model).replace("&", "&&"))
                    entry.setToolTip(f"{part_tip(element)}\n押すと、重なっている部品のうち、これを選びます")
                    entry.triggered.connect(lambda _, id=element["id"]: self.canvas.choose([id]))
                menu.addSeparator()
        some = bool(self.usable())
        add("切り取り\tCtrl+X", "選んだ部品を、写してから削除します", self.cut, some)
        add("コピー\tCtrl+C", "選んだ部品を写します", self.copy, some)
        add("貼り付け\tCtrl+V", "写した部品を追加します", self.paste, self.clip() is not None)
        add("複製\tCtrl+D", "選んだ部品を、少しずらして複製します", self.duplicate, some)
        add("削除\tDelete", "選んだ部品を削除します", self.delete, some)
        menu.addSeparator()
        one = len(chosen) == 1 and some
        add("最も手前へ", "同じ親の中で、最も手前に描きます", lambda: self.reorder(10 ** 6), one)
        add("1 つ手前へ", "同じ親の中で、1 つ手前に描きます", lambda: self.reorder(1), one)
        add("1 つ奥へ", "同じ親の中で、1 つ奥に描きます", lambda: self.reorder(-1), one)
        add("最も奥へ", "同じ親の中で、最も奥に描きます", lambda: self.reorder(-10 ** 6), one)
        menu.addSeparator()
        add("ロックの切り替え\tCtrl+L", "ロックすると、画面からも AI からも、変更と削除ができなくなります", self.switch_lock)
        if not self.component:
            kind = one and next(element["type"] for _, element in elements(self.document) if element["id"] == chosen[0])
            add("再利用する部品を作る…", "選んだ部品と同じ内容の、再利用する部品を作ります", self.make_component, bool(one and kind != "Component"))
        attach(menu)
        self.host.hold(lambda: menu.exec(spot if isinstance(spot, QPoint) else QCursor.pos()))
        menu.deleteLater()

    def keyPressEvent(self, event):
        key, control = event.key(), bool(event.modifiers() & CONTROL)
        if isinstance(self.focusWidget(), TYPING) or self.canvas.still and key != K.Key_Escape:
            event.ignore()
            return
        actions = {K.Key_C: self.copy, K.Key_X: self.cut, K.Key_V: self.paste, K.Key_D: self.duplicate, K.Key_L: self.switch_lock, K.Key_A: self.choose_all}
        if control and key in actions:
            self.host.guard(actions[key])
        elif key == K.Key_Delete:
            self.host.guard(self.delete)
        elif key == K.Key_Escape:
            self.escape()
        else:
            event.ignore()

    def choose_all(self):
        self.canvas.choose([node.element["id"] for node in self.canvas.easel.stage.nodes if not node.element["locked"] and not composing.veiled(node, self.veiled)])

    def escape(self):
        """親の部品を選ぶ。親がなければ、選択を外す。"""
        if self.canvas.still:
            self.tween_panel.stop()
            return
        chosen = self.canvas.nodes()
        parent = chosen[0].parent if len(chosen) == 1 else None
        self.canvas.choose([parent.element["id"]] if parent else [])
