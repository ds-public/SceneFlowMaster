"""シーン編集の画面。1 つのシーンか、プレハブの UI デザインを編集する。

documents/05-GuiSpecification.md 第 3 章と第 12 章。編集は、すべて操作列に直して host に渡す。
"""

import json

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QAction, QCursor
from PySide6.QtWidgets import (
    QAbstractSpinBox, QApplication, QComboBox, QHBoxLayout, QLabel, QLineEdit, QMenu, QPlainTextEdit, QPushButton, QScrollArea, QSplitter,
    QStackedWidget, QVBoxLayout, QWidget)

from ..adapters import settings
from ..application import composing, flowing, library, rendering, stating
from ..application.easel import Easel
from ..core import graph
from ..core.model import elements
from ..core.problem import Problem
from .canvas_bar import CanvasBar
from .element_panel import ElementPanel
from .flow_inspector import ContainerPanel, StartPanel, button
from .folding import FoldTabs, SideBox
from .guide_view import DEVICES
from .part_icons import part_icon
from .problem_list import ProblemList
from .rooms import Rooms
from .scene_canvas import SceneCanvas
from .scene_dialogs import NameDialog, id_problem
from .scene_settings import PrefabPanel, ManyPanel, SettingPanel, align_buttons
from .scene_tree import PartTabs, SceneTree, part_tip, part_words
from .schema_fields import choices
from .shelves import Shelves
from .state_desk import SceneTweens, StateDesk
from .state_flow import StateFlow
from .state_icons import button_icon
from .state_list import StateBar, StateList, StateSteps
from .state_panel import SharedPanel, StateCard, StatePanel
from .tips import attach
from .widgets import Number, scene_label

K, CONTROL = Qt.Key, Qt.KeyboardModifier.ControlModifier
# 写した部品の目印。独自の形式で置くと、PySide6 が終了時に落ちるため、文字として置く
CLIP = "SceneFlowMasterElements"
TYPING = QLineEdit, QPlainTextEdit, QAbstractSpinBox


class ScenePage(StateDesk, QWidget):
    """prefab なら、プレハブを編集する。"""

    def __init__(self, host, id, prefab=False):
        super().__init__()
        self.host, self.id, self.prefab = host, id, prefab
        # 背後のスクリーン、一緒に示すレイアウト、広さ。シーンのデータには残さない
        self.screen, self.layouts, self.area = None, None, None
        self.moment = self.start = self.moving = None
        self.errors, self.warnings, self.hidden = [], [], []
        self.pastes = 0
        # ヒエラルキーの目の印で、編集の間だけ隠した部品の ID。データには残さない
        self.veiled = set()
        # キャンバスでの操作。place（配置）か focus（カーソルの移動）
        self.mode = "place"
        self.begin_states()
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
        self.tree, self.palette_list = SceneTree(), PartTabs(not self.prefab)
        self.tree.chosen_changed.connect(self.canvas.choose)
        self.tree.moved.connect(self.move_into)
        self.tree.dropped.connect(self.drop_row)
        self.tree.menu_wanted.connect(lambda spot: self.show_menu(None, spot))
        self.tree.veil_wanted.connect(self.veil)
        self.tree.show_wanted.connect(self.switch_show)
        self.palette_list.wanted.connect(self.add_part)
        self.palette_list.switched.connect(lambda name: settings.save(scenePartTab=name))
        self.shelves = left = Shelves((
            ("Parts", "UI", "追加できる UI の一覧を、開くか折り畳みます", self.palette_list, 230),
            ("Tree", "ヒエラルキー", "このシーンに置いた UI の一覧を、開くか折り畳みます", self.tree, 400)))
        left.switched.connect(lambda name, on: settings.save(**{f"scene{name}": on}))
        self.tween_panel, self.problems = SceneTweens(self), ProblemList(self.host, False)
        self.problems.located.connect(self.locate_problem)
        self.below = FoldTabs(190, "Tween と検証を、折り畳むか、開きます")
        self.below.switched.connect(lambda on: settings.save(sceneBelow=on))
        self.below.turning.connect(lambda on: self.tween_panel.lend_player(None if on else self.below.shelf.layout()))
        self.below.addTab(self.tween_panel, "Tween")
        self.below.addTab(self.problems, "検証")
        middle = QSplitter(Qt.Orientation.Vertical, childrenCollapsible=False)
        self.bar = CanvasBar()
        self.bar.chosen.connect(self.set_grid)
        self.steps = StateSteps(self.canvas)
        self.steps.wanted.connect(self.follow_arrow)
        self.state_bar = StateBar()
        self.state_bar.called.connect(self.set_caller)
        self.state_bar.faded.connect(self.set_faint)
        self.state_bar.pointed.connect(lambda on: self.show_mode("focus" if on else "place"))
        stand = QWidget()
        room = QVBoxLayout(stand)
        room.setContentsMargins(0, 0, 0, 0)
        room.setSpacing(2)
        room.addWidget(self.bar)
        room.addWidget(self.state_bar)
        room.addWidget(self.canvas, 1)
        # ステートグラフは、キャンバスと入れ替えて示す
        self.board = QStackedWidget()
        self.board.addWidget(stand)
        self.flow = None if self.prefab else StateFlow(self)
        if self.flow:
            self.board.addWidget(self.flow)
        middle.addWidget(self.board)
        middle.addWidget(self.below)
        middle.setStretchFactor(0, 1)
        whole = QSplitter(childrenCollapsible=False)
        self.side_box = SideBox(self._build_inspector(), 360, "右側を折り畳み、画面を広く示します", "右側の、選んだものの編集を開きます")
        self.side_box.switched.connect(lambda on: settings.save(sceneSide=on))
        for widget in (self._build_left(), middle, self.side_box):
            whole.addWidget(widget)
        whole.setStretchFactor(1, 1)
        self.whole_split, self.middle_split = whole, middle
        self.rooms = [
            Rooms(whole, "sceneWhole", (210, 700, 360), 1, told=lambda sizes: setattr(self.side_box, "room", sizes[2])),
            Rooms(middle, "sceneMiddle", (520, 190), 0, told=lambda sizes: setattr(self.below, "room", sizes[1])),
            Rooms(left, "sceneLeft", left.rooms.values(), read=lambda _: list(left.rooms.values()), write=lambda sizes: left.show_rooms(dict(zip(left.rooms, sizes))))]
        self.show_folds()
        column.addWidget(whole, 1)

    def _build_left(self):
        """左側。画面を切り替えるボタンを、いつも一番上に置く。"""
        if self.prefab:
            self.state_list = self.stage_button = None
            return self.shelves
        self.state_list = StateList(self)
        self.stage_button = QPushButton("", objectName="primary")
        self.stage_button.clicked.connect(lambda: dict(scene=self.open_graph, graph=self.open_scene, state=self.leave_state)[self.stage]())
        self.lists = QStackedWidget()
        for widget in (self.shelves, self.state_list):
            self.lists.addWidget(widget)
        left = QWidget()
        column = QVBoxLayout(left)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(4)
        column.addWidget(self.stage_button)
        column.addWidget(self.lists, 1)
        return left

    def _show_stage(self):
        """今の画面で使うものだけを示す。"""
        stage = self.stage
        self.canvas.rule = None if stage != "state" else "place" if self.named else "show"
        self.tree.fix(stage == "state")
        self.shelves.show_only(("Parts", "Tree") if stage == "scene" else ("Tree",))
        self.board.setCurrentIndex(int(self.graphing))
        # 「共通」では、動きを決めない
        self.below.setVisible(stage == "scene" or bool(self.editing))
        self.below.setTabVisible(1, stage == "scene")
        if self.prefab:
            return
        self.lists.setCurrentIndex(int(self.graphing))
        text, tip = dict(scene=("ステート編集", "このシーンの中で、示すものと操作を段階ごとに変える、ステートと、その間の遷移を編集します"),
                         graph=("シーン編集へ戻る", "このシーンの UI を編集する画面に戻ります"),
                         state=("ステート選択へ戻る", "ステートの一覧と、グラフに戻ります"))[stage]
        icon = button_icon(self.document.kind if self.graphing else None, stage != "scene")
        self.stage_button.setIconSize(icon.availableSizes()[0])
        self.stage_button.setIcon(icon)
        self.stage_button.setText(text)
        self.stage_button.setToolTip(tip)

    def _build_tools(self):
        line = QHBoxLayout()
        self.place_mode = QPushButton("配置", checkable=True, checked=True, toolTip="部品を選び、動かします")
        self.focus_mode = QPushButton("カーソルの移動", checkable=True, toolTip="コンソール操作のカーソルの移動先を、矢印で示します。部品の辺の丸からドラッグして、移動先を指定します")
        self.modes = dict(place=self.place_mode, focus=self.focus_mode)
        for name, widget in self.modes.items():
            widget.clicked.connect(lambda _, name=name: self.show_mode(name))
            line.addWidget(widget)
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
        self.device_label = QLabel("図柄")
        line.addWidget(self.device_label)
        line.addWidget(self.device_box)
        self.note = QLabel("")
        line.addWidget(self.note, 1)
        self.play_button = button("▶ プレビュー", "このシーンから再生します  Shift+F5", self.host.preview_scene)
        line.addWidget(self.play_button)
        self.zoom_label = QLabel("")
        line.addWidget(self.zoom_label)
        line.addWidget(button("全体", "全体が収まるように示します", lambda: self.flow.view_all() if self.graphing else self.canvas.fit()))
        line.addWidget(button("100%", "等倍で示します。キャンバスでは、仮想画面の 1 ピクセルを、モニターの 1 ピクセルで示します", lambda: (self.flow.view if self.graphing else self.canvas).zoom_to(1)))
        return line

    def _build_inspector(self):
        self.element_panel, self.many_panel = ElementPanel(self), ManyPanel(self)
        self.setting_panel = PrefabPanel(self) if self.prefab else SettingPanel(self)
        self.start_panel = StartPanel(self)
        self.state_panel, self.state_card, self.shared_panel = (None, None, None) if self.prefab else (StatePanel(self), StateCard(self), SharedPanel(self))
        self.container_panel = None if self.prefab else ContainerPanel(self.flow, "ステート")
        self.panels = [panel for panel in (self.element_panel, self.many_panel, self.setting_panel, self.start_panel, self.state_panel, self.state_card, self.shared_panel, self.container_panel) if panel]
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
        return self.project.model.prefabs if self.prefab else self.project.model.scenes

    @property
    def document(self):
        return self.table[self.id]

    @property
    def exists(self):
        return self.id in self.table

    @property
    def dragging(self):
        return self.canvas.drag is not None or self.flow is not None and bool(self.flow.view.drag) or self.tween_panel.timeline.drag is not None

    def make_easel(self, document):
        states = {}
        if self.element_panel.state != "Normal" and len(self.canvas.chosen) == 1:
            states = {self.canvas.chosen[0]: {self.element_panel.state}}
        return Easel(self.project, document, self.area, self.screen, self.shown_layouts(), states, self.moment, self.covered, self.moving, DEVICES[self.device_box.currentText()],
                     faint=self.faint and self.marking)

    @property
    def covered(self):
        """編集の間だけ隠した部品。ステート編集では、ステートのとおりに示す。"""
        return set() if self.marking else self.veiled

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
        self.palette_list.show_parts(composing.kinds(model, document), model)
        self.moment = None
        self.tween_panel.stop()
        self.canvas.still = False
        self.veiled &= set(composing.names(document))
        self.fit_state()
        self._show_stage()
        self._load_tools(resolution)
        if self.graphing:
            self.state_list.show_states(document, self.state)
            self.filter_problems()
            self.flow.refresh()
        else:
            self.canvas.replaced = self.replaced_parts()
            self.canvas.show_document(self.shown)
            self.filter_problems()
            self.show_tree()
        self.show_folds()
        self.show_chosen(True)

    def show_tree(self):
        self.tree.show_document(self.document, self.canvas.chosen, self.canvas.marked, self.project.model, self.veiled, self.shows, self.canvas.replaced)

    def veil(self, id, on):
        """編集の間だけ、部品とその子を隠す。on なら隠す。"""
        self.veiled = self.veiled | {id} if on else self.veiled - {id}
        self.tree.show_veiled(self.veiled)
        self.canvas.redraw()

    def show_folds(self):
        """ほかのタブで変えた開閉、「UI」のタブ、領域の大きさに合わせる。"""
        self.palette_list.show_tab(settings.scene_part_tab(self.palette_list.NAMES))
        for name in self.shelves.folds:
            self.shelves.show_opened(name, settings.scene_shelf(name))
        self.side_box.show_opened(settings.scene_shelf("Side"))
        self.below.show_opened(settings.scene_shelf("Below"))
        for rooms in self.rooms:
            rooms.apply()

    def _load_tools(self, resolution):
        kind, model = self.document.kind, self.project.model
        # 画面ごとに、使うものだけを示す
        plain = not self.graphing
        for widget in self.modes.values():
            widget.setVisible(self.stage == "scene")
        for widget in (self.device_label, self.device_box, self.zoom_label):
            widget.setVisible(plain)
        below = plain and kind in ("Layout", "Dialog")
        for widget in (self.behind_label, self.behind_box):
            widget.setVisible(below)
        if below:
            self.behind_box.clear()
            for value, text in choices(model, "screen", "なし"):
                self.behind_box.addItem(text, value)
            self.behind_box.setCurrentIndex(max(0, self.behind_box.findData(self.screen)))
        self.layout_button.setVisible(plain and kind == "Screen" and bool(self.document.data["layouts"]) or below and self.screen is not None)
        variable = plain and resolution["mode"] == "Variable" and not self.prefab
        for widget in (self.area_label, self.width_box, self.height_box, self.area_button):
            widget.setVisible(variable)
        for box, value, low in zip((self.width_box, self.height_box), self.area or resolution["size"], resolution.get("minSize", (1, 1))):
            box.blockSignals(True)
            box.setMinimum(low)
            box.setValue(value)
            box.blockSignals(False)
        self.area_button.setEnabled(self.area is not None)
        self.play_button.setVisible(not self.prefab)
        self.play_button.setToolTip(f"この{'ステート' if self.named else 'シーン'}から再生します  Shift+F5")
        self.state_bar.show_state(model, self.document, self.state if self.marking else None, self.calls, self.canvas.arrows)
        self.steps.show_state(self.document, self.editing, self.arrows() if self.editing else ())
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
        if self.graphing:
            self.flow.sync()
            if picked := self.flow.picked():
                self.start_panel.show_port(*picked)
                shown = self.start_panel
            elif (index := self.flow.view.chosen_container) is not None:
                self.container_panel.show_container(index)
                shown = self.container_panel
            elif self.named:
                self.state_card.show_state(self.state)
                shown = self.state_card
            else:
                self.shared_panel.show_machine(self.document, False)
                shown = self.shared_panel
        elif len(chosen) == 1:
            self.element_panel.show_element(chosen[0])
            shown = self.element_panel
        elif chosen:
            self.many_panel.show_elements(chosen)
            shown = self.many_panel
        elif self.prefab:
            self.setting_panel.show_prefab(self.document)
            shown = self.setting_panel
        elif self.named:
            self.state_panel.show_state(self.state)
            shown = self.state_panel
        elif self.marking:
            self.shared_panel.show_machine(self.document, True)
            shown = self.shared_panel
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
        self.palette_list.forget()
        if self.exists:
            self.refresh()
        if self.flow:
            self.flow.view.viewport().update()
        self.problems.fill()

    # ---- 示し方

    def shown_layouts(self):
        """一緒に示すレイアウト。選んでいなければ、最初から表示するものとする。"""
        model, kind = self.project.model, self.document.kind
        base = self.id if kind == "Screen" else self.screen
        if self.prefab or base is None:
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

    def show_mode(self, name):
        """name は、place（配置）か focus（カーソルの移動）。"""
        self.mode = name
        for key, widget in self.modes.items():
            widget.setChecked(key == name)
        self.canvas.arrows = name == "focus"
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
            return [item for item in items if (item.place.get("scene") == self.id if not self.prefab else item.place.get("file") == file)]
        errors, warnings = own(self.errors), own(self.warnings)
        self.canvas.marked = {item.place["element"]: "warning" for item in warnings if item.place.get("element")} | {
            item.place["element"]: "error" for item in errors if item.place.get("element")}
        self.canvas.update()
        entries = [] if self.prefab else [entry for entry in library.suppressions(self.project.model, self.hidden) if entry[0] == self.id]
        self.problems.show_problems(errors, warnings, entries)
        if self.flow:
            self.flow.show_problems(errors, warnings)
        self.below.setTabText(1, f"検証（エラー {len(errors)}、警告 {len(warnings)}）" if errors or warnings else "検証")

    def locate_problem(self, problem):
        element = problem.place.get("element")
        state = None if self.prefab else stating.problem_state(self.document, problem)
        known = element in composing.names(self.document)
        if state and known:
            self.open_state(state)
        elif state:
            self.open_graph(state)
        self.canvas.choose([element] if known else [])

    def locate(self, element):
        """ほかの画面から、部品を選ぶ。"""
        if element in composing.names(self.document):
            if self.stage != "scene":
                self.open_scene()
            self.canvas.choose([element])

    # ---- 編集の入口

    def apply(self, items, label, merge=None, confirm=False, follow=None):
        if follow and self.graphing and self.flow.picked():
            # きっかけの ID を変えた後も、同じ端子を選び続ける
            state, port = self.flow.view.chosen_port[0], self.flow.picked()[1]
            done = self.host.edit(items, label, merge, confirm)
            if done:
                self.flow.pick_start(state, port.element, follow[2])
            return done
        if follow and self.start:
            # きっかけの ID を変えた後も、同じきっかけを選び続ける
            before, self.start = self.start, (follow[2], self.start[1])
            if self.host.edit(items, label, merge, confirm):
                return True
            self.start = before
            return False
        return self.host.edit(items, label, merge and (self.prefab, self.id, merge), confirm)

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
        if not self.set_rects(rects, label, ("keys", *map(str, rects)) if keyed else None):
            self.canvas.redraw()

    # ---- 部品

    @property
    def step(self):
        """複製と貼り付けで、ずらす量。"""
        size = self.canvas.grid if self.canvas.grid > 1 else 8
        return size, -size

    def _source(self, kind):
        """画像の素材か、リストビューの項目に使うプレハブを選ぶ。(進めるか, ID)"""
        if kind not in ("Image", "ListView"):
            return True, None
        found = choices(self.project.model, "asset:Image" if kind == "Image" else "prefab")
        if not found:
            self.tell("画像の素材がありません。先に、素材を取り込んでください。" if kind == "Image" else "プレハブがありません。先に、「プレハブ編集」で作ってください。")
            return False, None
        if len(found) == 1:
            return True, found[0][0]
        index = self.pick("表示する画像" if kind == "Image" else "項目に使うプレハブ", [label for _, label in found])
        return (True, found[index][0]) if index is not None else (False, None)

    def drop_part(self, kind, source, point):
        """一覧からドラッグした部品を、放した位置に加える。"""
        parent = composing.holder_at(self.canvas.easel.stage, point, kind, self.veiled)
        self._add(kind, source or None, parent, point)

    def drop_row(self, kind, source, parent, index):
        """一覧からヒエラルキーへドラッグした部品を、その行の親のピボットの位置に加える。"""
        if parent is None and self.prefab:
            parent, index = self.document.data["root"]["id"], None
        node = self.node_of(parent) if parent else None
        if node and node.element["type"] == "TabView" and not composing.holds(node.element, kind):
            # タブビューに入れられないものは、その隣に加える
            parent, index = composing.place(self.document, parent)
            node, index = self.node_of(parent) if parent else None, index + 1
        if node and not composing.holds(node.element, kind):
            node = None
        self._add(kind, source or None, node, None, index)

    def add_part(self, kind, source=""):
        """一覧でダブルクリックした部品を、選んでいる部品の中か、画面の中央に加える。"""
        chosen = self.canvas.nodes()
        parent = next((node for node in chosen if composing.holds(node.element, kind)), None) if len(chosen) == 1 else None
        stage = self.canvas.easel.stage
        if parent is None and self.prefab:
            parent = composing.holder_at(stage, (-1, -1), kind)
        matrix, area = parent.inner if parent else (stage.matrix, stage.area)
        self._add(kind, source or None, parent, composing.layout.apply(matrix, [value / 2 for value in area]))

    def _add(self, kind, source, parent, point, index=None):
        """point は、仮想画面の位置。None なら、親のピボットの位置に置く。"""
        if self.prefab and parent is None:
            self.tell("根の部品が、子を置ける種類ではありません。")
            return
        if source is None:
            going, source = self._source(kind)
            if not going:
                return
        try:
            element = composing.new_element(self.project, self.document, kind, source, grid=self.canvas.grid)
            element = composing.fitted(element, parent and parent.element)
            if point is None:
                element = composing.at_pivot(element, parent and parent.element)
            elif parent is not None and parent.element.get("arrange", "None") == "None" or parent is None:
                element = composing.placed(self.canvas.easel.stage, element, parent, point, self.canvas.grid)
        except Problem as exc:
            self.tell(exc.message)
            return
        more = stating.added(self.document, None, [] if parent else [element["id"]])
        if self.apply([composing.add_element(self.document, element, parent and parent.key, index), *more], f"{element['id']} を追加する"):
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
        root = self.document.data["root"]["id"] if self.prefab else None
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
            if composing.holds(element, *(item["type"] for item in found["items"])) and element["id"] not in names:
                parent = element["id"]
        if chosen and parent is None:
            parent, index = composing.place(document, chosen[-1])
            index += 1
        if self.prefab and parent is None:
            parent, index = document.data["root"]["id"], None
        same = found["source"] == [self.project.root.name, document.kind, self.id, parent]
        self.pastes += 1
        shift = tuple(value * self.pastes for value in self.step) if same else (0, 0)
        try:
            items, ids = composing.pasted(self.project, document, found["items"], parent, index, shift)
        except (Problem, KeyError, TypeError, AttributeError) as exc:
            self.tell(f"貼り付けられません。{getattr(exc, 'message', '')}")
            return
        if self.apply(items + stating.added(document, None, [] if parent else ids), "貼り付け"):
            self.canvas.choose(ids)

    def duplicate(self):
        ids = self.usable()
        if ids:
            items, made = composing.duplicated(self.project, self.document, ids, self.step)
            if self.apply(items + stating.duplicated(self.project, self.document, ids, items, self.step), "複製"):
                self.canvas.choose(made)

    def delete(self, word="削除する"):
        ids = self.usable()
        if ids:
            self.apply(composing.delete(self.document, ids), f"{'、'.join(ids)} を{word}")

    def move_into(self, ids, parent, index):
        items = composing.move_into(self.document, ids, parent, index)
        inner = [id for id in ids if composing.place(self.document, id)[0] is not None] if parent is None else []
        if not items or not self.apply(items + stating.released(self.document, inner), "ヒエラルキーを変える"):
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
        self.apply_rects([dict(op=word, **composing.key_of(self.document), ids=ids, mode=mode)], ids, "揃える" if word == "AlignElements" else "等しい間隔に並べる")

    def build_align(self, lines, ids):
        lines.addRow(align_buttons(self, ids))

    # ---- カーソルの移動

    def linkable(self):
        """移動先に選べる、ほかのシーン。"""
        if self.prefab or self.document.kind not in ("Screen", "Layout"):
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

    def rename_prefab(self, id):
        self._rename_document(id, "RenamePrefab", "プレハブ")

    def _rename_document(self, id, op, label):
        dialog = NameDialog(self, f"{label}の ID を変える", label, id, self.table.keys() - {id}, "参照している箇所も、すべて直します。")
        if self.run(dialog) and dialog.result_id != id:
            # 先に替えておき、編集の後もタブを残す
            self.id = dialog.result_id
            if not self.host.edit([dict(op=op, id=id, to=self.id)], f"{id} の ID を変える"):
                self.id = id

    def duplicate_prefab(self, id):
        self.host.prefabs.duplicate(id)

    def delete_prefab(self, id):
        self.host.prefabs.delete(id)

    def open_prefab(self, id):
        self.host.open_prefab(id)

    def add_start(self, scene, element, event, state=None):
        """state があれば、そのステートの間だけ働くきっかけとする。"""
        items, place = flowing.add_start(self.project, scene, element, event, state=state)
        if self.apply(items, "きっかけを追加する"):
            self.show_start(element, place.start, event)

    def pick_port(self, scene, key):
        element, event, _, fixed, start = key
        self.show_start(element, start, event, fixed)

    def show_start(self, element, start, event, fixed=None):
        """きっかけの内容を、右に示す。"""
        if self.graphing:
            self.flow.pick_start(self.named, element, start, event)
            return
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
        if self.graphing:
            self.flow.pick_state(self.named)
        self.canvas.choose([])
        self.show_chosen(True)

    def make_prefab(self):
        """選んだ部品から、プレハブを作る。"""
        id = self.canvas.chosen[0]
        known = self.project.model.prefabs
        dialog = NameDialog(self, "プレハブを作成", "プレハブ", composing.numbered(id, {name.casefold() for name in known}), known, "元の部品は変わりません。動作は含めません。")
        if self.run(dialog):
            name = dialog.result_id
            if self.apply([dict(op="CreatePrefab", id=name, fromElement=dict(scene=self.id, element=id))], f"プレハブ {name} を作る"):
                self.open_prefab(name)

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
        if self.marking:
            self.fill_shows(menu)
            self._open_menu(menu, spot)
            return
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
        if not self.prefab:
            kind = one and next(element["type"] for _, element in elements(self.document) if element["id"] == chosen[0])
            add("プレハブを作成…", "選んだ部品と同じ内容の、プレハブを作ります", self.make_prefab, bool(one and kind != "Prefab"))
        self._open_menu(menu, spot)

    def _open_menu(self, menu, spot):
        attach(menu)
        self.host.hold(lambda: menu.exec(spot if isinstance(spot, QPoint) else QCursor.pos()))
        menu.deleteLater()

    def keyPressEvent(self, event):
        key, control = event.key(), bool(event.modifiers() & CONTROL)
        if isinstance(self.focusWidget(), TYPING) or self.graphing and self.flow.view.hasFocus() or self.canvas.still and key != K.Key_Escape:
            event.ignore()
            return
        actions = {K.Key_C: self.copy, K.Key_X: self.cut, K.Key_V: self.paste, K.Key_D: self.duplicate, K.Key_L: self.switch_lock, K.Key_A: self.choose_all}
        if self.marking:
            # ステート編集では、UI を増やしも減らしもしない
            actions = {K.Key_A: self.choose_all}
        if control and key in actions:
            self.host.guard(actions[key])
        elif key == K.Key_Delete and not self.marking:
            self.host.guard(self.delete)
        elif key == K.Key_Escape:
            self.escape()
        else:
            event.ignore()

    def choose_all(self):
        self.canvas.choose([node.element["id"] for node in self.canvas.easel.stage.nodes if not node.element["locked"] and not composing.veiled(node, self.covered)])

    def escape(self):
        """親の部品を選ぶ。親がなければ、選択を外す。"""
        if self.canvas.still:
            self.tween_panel.stop()
            return
        chosen = self.canvas.nodes()
        parent = chosen[0].parent if len(chosen) == 1 else None
        self.canvas.choose([parent.element["id"]] if parent else [])
