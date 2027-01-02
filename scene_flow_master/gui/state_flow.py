"""ステートグラフ。documents/05-GuiSpecification.md 第 12.2 節。

図の描画とマウスの操作は、フロー編集のもの（flow_view.py）を使い、ノードと線の内容だけを、ステートに替える。
選んでいるステートは desk（シーン編集の画面）が覚え、端子と線は、ここの図が覚える。
"""

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QAction, QCursor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QMenu, QVBoxLayout, QWidget

from ..adapters import settings
from ..application import flowing, stating
from ..application.drawing_flow import WAYS
from ..application.rendering import Scenery
from ..core import graph, state_graph, states
from ..core.problem import Problem, Problems
from . import theme
from .compositor import converted
from .container_desk import ContainerDesk
from .flow_inspector import button
from .flow_view import DOT, EDGE, NODE, ContainerItem, EdgeItem, FlowView, Link, NodeItem, port_key
from .tips import attach

COLORS = dict(GoToState="goto", CallState="call")
TIPS = dict(GoToState="ステートへ移る", CallState="ステートを呼ぶ")
# 入口の丸から、最初のステートまでの長さ
ENTRY = 46
# 両端に矢印のある線の、始まりの矢印の長さ
LEAD = 13


class StateItem(NodeItem):
    INSET = 10

    def __init__(self, view, id):
        super().__init__(view, id)
        # ほかのステートにもある端子
        self.common = set()

    @property
    def color(self):
        return theme.color("state")

    @property
    def name(self):
        return self.shape_data.state["name"] or self.id

    def tip(self):
        state = self.shape_data.state
        return "\n".join(filter(None, ("ステート", f"ID: {self.id}", "最初のステートです" if self.first else "", "遷移元の表示を残します" if state["keepCaller"] else "", state["memo"])))

    def port_tip(self, port):
        where = f"{port.screen} で上書きした、レイアウト {port.scene} の動作です" if port.screen else "ほかのステートでも使う動作です。変えると、すべてに及びます" if self.view.key_of(port) in self.common else ""
        return "\n".join(filter(None, (port.text, where, "右端の丸から、移る先のステートへドラッグすると、線を引けます")))

    def port_color(self, port):
        return theme.color(COLORS[port.links[0][0]]) if port.links else None

    def port_marks(self, port):
        return "、".join(dict.fromkeys([*(WAYS[action] for action, _ in port.links), *port.marks])) or ("動作なし" if port.empty else "")

    def boundingRect(self):
        # 入口の矢印と、「戻る先」の札を含める
        return self.reach().adjusted(-ENTRY - 10, -24, 0, 0)

    def _icon(self, painter):
        """ステートには種類がないので、印を描かない。"""

    def _layouts(self, painter, detailed):
        pass

    def paint(self, painter, option, widget=None):
        super().paint(painter, option, widget)
        if self.first:
            draw_entry(painter, graph.HEADER / 2)
        if self.id in self.view.backs:
            draw_back(painter, self.frame(), self.view)


def draw_entry(painter, middle):
    """入口から、最初のステートの左端への矢印。"""
    color = theme.color("text")
    painter.setPen(QPen(color, 2))
    painter.drawLine(QPointF(-ENTRY, middle), QPointF(-10, middle))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)
    painter.drawEllipse(QPointF(-ENTRY, middle), 6, 6)
    painter.drawPolygon([QPointF(-1, middle), QPointF(-12, middle - 6), QPointF(-12, middle + 6)])


def draw_back(painter, frame, view):
    """戻る先の強調。"""
    pen = QPen(theme.color("chosen"), 3)
    pen.setDashPattern([3, 2])
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRect(frame)
    painter.setFont(view.fonts[13, True])
    painter.drawText(QRectF(0, -23, 200, 20), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), "戻る先")


class StateBox(ContainerItem):
    """ステートのコンテナ。折り畳んだ箱には、中のステートの、入口の矢印と「戻る先」を示す。"""

    def boundingRect(self):
        return super().boundingRect().adjusted(-ENTRY - 10, -24, 0, 0)

    def paint(self, painter, option, widget=None):
        super().paint(painter, option, widget)
        if self.closed:
            if any(self.view.node_items[id].first for id in self.members):
                draw_entry(painter, graph.TITLE / 2)
            if self.view.backs & set(self.members):
                draw_back(painter, self.frame(), self.view)


class StateEdge(EdgeItem):
    """移り方ごとに色を分ける。呼ぶものは、戻ってくるため、両端に矢印を付ける。"""

    @property
    def color(self):
        return theme.color(COLORS[self.link.action])

    @property
    def both(self):
        return self.link.action == "CallState"

    def tip(self):
        view, link = self.view, self.link
        return f"{view.node_items[link.scene].name} → {view.node_items[link.target].name}\n{TIPS[link.action]}（{WAYS[link.action]}）\n右クリックで、移り方を変えられます。Delete で削除できます"

    def lead(self):
        return QPointF(LEAD if self.both else 0, 0)

    def paint(self, painter, option, widget=None):
        super().paint(painter, option, widget)
        if self.both:
            spot = QPointF(self.path().elementAt(0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(theme.color("chosen") if self.chosen else self.color)
            painter.drawPolygon([spot - QPointF(LEAD - DOT, 0), spot + QPointF(4, -6), spot + QPointF(4, 6)])


class StateView(FlowView):
    box_class, member_word = StateBox, "ステート"

    def __init__(self):
        super().__init__()
        self.document = None
        # 強調する、戻る先のステート
        self.backs = set()

    @staticmethod
    def key_of(port):
        return *port_key(port), port.scene

    def show_states(self, model, document):
        """ステートのないシーンでは、何も示さない。"""
        self.model, self.document = model, document
        machine = states.machine(document)
        shapes = state_graph.nodes(model, document) if machine else {}
        places = state_graph.places(model, document, shapes) if machine else {}
        for id in self.node_items.keys() - shapes.keys():
            self.scene().removeItem(self.node_items.pop(id))
        keys = [self.key_of(port) for shape in shapes.values() for port in shape.ports]
        common = {key for key in keys if keys.count(key) > 1}
        for id, shape in shapes.items():
            item = self.node_items.get(id)
            if item is None:
                item = self.node_items[id] = StateItem(self, id)
                item.show_node(shape, id == machine["initial"], False)
                self.scene().addItem(item)
            else:
                item.show_node(shape, id == machine["initial"], False)
            item.common = common
            item.setPos(places[id][0], -places[id][1])
        self.rows = {(id, self.key_of(port)): row for id, shape in shapes.items() for row, port in enumerate(shape.ports)}
        self._containers(state_graph.containers(model, document, shapes), shapes, places)
        for item in self.edge_items:
            self.scene().removeItem(item)
        self.edge_items = []
        for id, shape in shapes.items():
            for port in shape.ports:
                for (action, target), spot in zip(port.links, port.spots):
                    if target in shapes:
                        item = StateEdge(self, Link(id, self.key_of(port), spot, action, target))
                        item.setZValue(NODE + 1 if item.link == self.chosen_link else EDGE)
                        item.place()
                        self.edge_items.append(item)
                        self.scene().addItem(item)
        self.keep_chosen()
        self.fit_scene()
        self.viewport().update()

    def whole(self):
        box = super().whole()
        # 入口の矢印が切れないようにする
        return box.adjusted(-ENTRY, 0, 0, 0) if box.isValid() else box

    def _screen_under(self, point):
        return None

    def _node_under(self, point, without=()):
        """自分のステートへは移らないため、線を引いた元を除く。"""
        own = {self.drag[2].id} if self.drag and self.drag[0] == "wire" else set()
        return super()._node_under(point, {*without, *own})

    def _open_at(self, point):
        return super()._node_under(point) is None and super()._open_at(point)

    def drawForeground(self, painter, rect):
        if self.node_items or self.document is None:
            return
        painter.save()
        painter.resetTransform()
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        painter.setPen(theme.color("message"))
        painter.setFont(self.fonts[15, False])
        painter.drawText(QRectF(self.viewport().rect()), int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap), "まだステートがありません。\n上の「ステートを追加」か、右クリックで追加できます。")
        painter.restore()


class StateFlow(ContainerDesk, QWidget):
    """図と、その上の操作のボタン。"""
    box_key = "states"

    def __init__(self, desk):
        super().__init__()
        self.desk, self.view, self.fitted = desk, StateView(), False
        self.made = self.shared = None
        self.pictures, self.wanted = {}, set()
        # 図と desk の選択を合わせる間は、知らせ合わない
        self.quiet = False
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(2)
        row = QHBoxLayout()
        row.setContentsMargins(6, 2, 6, 2)
        row.addWidget(button("ステートを追加", "新しいステートを、表示の中央に追加します", lambda: self.create()))
        self.group_button = button("コンテナにまとめる", "選んだステートを 1 つの枠にまとめ、一緒に動かしたり、折り畳んだりできるようにします  Ctrl+G", self.group)
        row.addWidget(self.group_button)
        row.addWidget(button("並べ直す", "すべてのステートを、最初のステートからの順に並べ直します。元に戻せます", self.arrange))
        self.snap = QCheckBox("グリッドに揃える", toolTip="動かしたステートを、下地のグリッドに揃えます。Alt を押している間は揃えません。フロー編集と共通の設定です")
        self.snap.toggled.connect(self.set_snap)
        row.addWidget(self.snap)
        row.addStretch(1)
        column.addLayout(row)
        column.addWidget(self.view, 1)
        view = self.view
        for signal, action in ((view.chosen, self.told), (view.moved, self.move), (view.container_toggled, self.toggle_container),
                               (view.container_resized, self.resize_container), (view.group_wanted, self.group), (view.linked, self.connect_to), (view.dropped, self.connect_new),
                               (view.delete_wanted, self.delete_chosen), (view.opened, self.open), (view.menu_wanted, self.show_menu)):
            signal.connect(action)
        self.painter = QTimer(self, interval=0)
        self.painter.timeout.connect(self.draw_next)

    @property
    def project(self):
        return self.desk.project

    @property
    def document(self):
        return self.desk.document

    # ---- 内容

    def refresh(self):
        """今の内容に合わせる。同じ内容なら、作り直さない。"""
        model, document = self.project.model, self.document
        self.snap.blockSignals(True)
        self.snap.setChecked(settings.flow_snap())
        self.snap.blockSignals(False)
        self.view.snap = self.snap.isChecked()
        if self.made is None or self.made[0] is not model or self.made[1] is not document:
            self.made = model, document
            self.view.stop_drag()
            self.view.show_states(model, document)
            self._want_pictures()
        self.sync()
        if not self.fitted and self.isVisible():
            QTimer.singleShot(0, self.view_all)

    def _want_pictures(self):
        """見た目の変わったステートだけを描き直す。"""
        project, document = self.project, self.document
        used = [use["layout"] for use in document.data.get("layouts", ()) if use["initial"] and use["layout"] in project.model.scenes]
        shared = project.shared, *(project.files.get(project.model.scenes[name].file) for name in (document.id, *used))
        names = self.view.node_items.keys()
        self.pictures = {id: found for id, found in self.pictures.items() if id in names}
        if shared != self.shared:
            self.shared, self.wanted = shared, set(names)
        self.wanted |= names - self.pictures.keys()
        for id, picture in self.pictures.items():
            self.view.set_picture(id, picture)
        if self.wanted:
            self.painter.start()

    def draw_next(self):
        """縮小した画面を 1 つ描く。見えていない間と、操作の途中では待つ。"""
        if self.view.drag:
            return
        self.wanted &= self.view.node_items.keys()
        if not self.wanted or not self.isVisible() or not self.desk.exists:
            self.painter.stop()
            return
        id = next((id for id in self.view.visible_nodes() if id in self.wanted), None) or next(iter(self.wanted))
        self.wanted.discard(id)
        try:
            image = converted(Scenery(self.project, self.document.id, state=id).image())
        except (Problem, Problems):
            # 理由は、検証の一覧で示す
            self.pictures.pop(id, None)
            self.view.set_picture(id, None)
            return
        size = self.view.node_items[id].shape_data.picture
        if image.width() > size[0] * 2:
            image = image.scaled(size[0] * 2, size[1] * 2, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        self.pictures[id] = QPixmap.fromImage(image)
        self.view.set_picture(id, self.pictures[id])

    def showEvent(self, event):
        super().showEvent(event)
        if self.wanted:
            self.painter.start()
        if not self.fitted:
            QTimer.singleShot(0, self.view_all)

    def view_all(self):
        self.view.show_all()
        self.fitted = bool(self.view.node_items)

    def show_problems(self, errors, warnings):
        """ステートごとの、問題の数と内容を示す。"""
        marks, messages = {}, {}
        for side, items in enumerate((errors, warnings)):
            for item in items:
                if state := stating.problem_state(self.document, item):
                    marks.setdefault(state, [0, 0])[side] += 1
                    messages.setdefault(state, []).append(item.message)
        self.view.set_marks({id: tuple(found) for id, found in marks.items()}, messages)

    def set_snap(self, on):
        self.view.snap = on
        settings.save(flowSnap=on)

    # ---- 選択

    def _choose(self, *args, **values):
        self.quiet = True
        self.view.choose(*args, **values)
        self.quiet = False

    def _state(self):
        """図で選んでいるステート。1 つに決まらなければ None。"""
        view = self.view
        return view.chosen_port[0] if view.chosen_port else next(iter(view.chosen_nodes)) if len(view.chosen_nodes) == 1 else None

    def sync(self):
        """desk の選択に、図を合わせる。"""
        view, named, now = self.view, self.desk.named, self._state()
        if named != now and not (named and named in view.chosen_nodes):
            self._choose([named] if named else ())
        self._show_backs()
        self.group_button.setEnabled(bool(view.chosen_nodes))

    def pick_state(self, state):
        """ステートを選び、端子と線の選択を外す。"""
        self._choose([state] if state in self.view.node_items else ())

    def reveal(self, state):
        """ステートが図の外にあれば、見える所まで動かす。"""
        if self.isVisible() and state in self.view.node_items:
            self.view.reveal(state)

    def _show_backs(self):
        """戻る動作のある端子か、それを持つステートを選ぶと、戻る先を強調する。"""
        view, state = self.view, self._state()
        port = view.port(*view.chosen_port) if view.chosen_port else None
        back = port.back if port else state is not None and any(port.back for port in view.node_items[state].shape_data.ports)
        view.backs = set(stating.returns(self.project.model, self.document, state)) if back else set()
        view.viewport().update()

    def told(self):
        """図で選んだものに、desk を合わせる。"""
        if self.quiet:
            return
        chosen = self.view.chosen_nodes
        # まとめて選んだときは、そのうちの 1 つの内容を右に示す
        state = self._state() if len(chosen) < 2 else self.desk.state if self.desk.state in chosen else min(chosen)
        self.desk.follow_graph(state)

    def picked(self):
        """右で編集する端子。(シーン, 端子, 上書きするスクリーン, 動作の場所)。なければ None。"""
        view = self.view
        if not view.chosen_port:
            return None
        port = view.port(*view.chosen_port)
        return port.scene, port, port.screen, view.chosen_link.spot if view.chosen_link else None

    def pick_start(self, state, element, start, event=None):
        """きっかけの端子を選ぶ。図になければ False。"""
        for id in ([state] if state else self.view.node_items):
            for port in self.view.node_items[id].shape_data.ports:
                if not port.path and port.element == element and (port.start == start if start else port.event == event) and port.screen is None:
                    self.view.choose([id], port=(id, self.view.key_of(port)))
                    return True
        return False

    def open(self, id):
        self.desk.open_state(id)

    # ---- ステート

    def middle(self):
        spot = self.view.mapToScene(self.view.viewport().rect().center())
        return spot.x() - graph.WIDTH / 2, -spot.y() + 100

    def free_place(self, place, inside):
        return stating.free_place(self.project.model, self.document, self.settled(place), inside)

    def _inside(self, inside, more=None):
        """作るステートの ID から、コンテナに入れる操作と、続けて行う操作を返す関数。"""
        return lambda id: [*(() if inside is None else [self.box_moves([id], inside)]), *(more(id) if more else ())]

    def create(self, place=None, more=None):
        """more は、作るステートの ID から、続けて行う操作を返す関数。作った ID を返す。place がコンテナの中なら、そこに入れる。"""
        inside = place and self.container_at(place)
        return self.desk.create_state(self.free_place(place or self.middle(), inside), self._inside(inside, more))

    def duplicate(self, id):
        """複製は、元と同じコンテナに入れる。"""
        item, inside = self.view.node_items[id], self.container_of(id)
        self.desk.duplicate_state(id, self.free_place((item.x() + graph.WIDTH + graph.GAP[0], -item.y()), inside), self._inside(inside))

    def move(self, places, change=None, shifts=None):
        """change は、コンテナの出入り。shifts は、一緒に動いた枠。"""
        model, document = self.project.model, self.document
        items = [*stating.settle_places(model, document, places), *(stating.put_node(document, id, place) for id, place in places.items())]
        if change or shifts:
            items.append(self.box_moves(*(change or ((), None)), shifts=shifts))
        if not self.apply(items, "ステートのノードを動かす"):
            self.made = None
            self.refresh()

    def arrange(self):
        if self.desk.machine and self.desk.apply([dict(op="ArrangeStates", scene=self.document.id)], "ステートのノードを並べ直す"):
            self.view_all()

    # ---- コンテナ

    @property
    def boxes(self):
        return self.project.model.view.data["stateContainers"].get(self.document.id, [])

    @property
    def members(self):
        return states.names(self.document)

    def member_label(self, id):
        name = states.find(self.document, id)["name"]
        return f"{id}　{name}" if name else id

    def settle_items(self):
        return stating.settle_places(self.project.model, self.document)

    def box_items(self, found):
        return stating.set_containers(self.document, found)

    def box_moves(self, ids, index=None, **more):
        return stating.regroup(self.project.model, self.document, ids, index, **more)

    def apply(self, items, label):
        return self.desk.apply(items, label)

    def run(self, dialog):
        return self.desk.run(dialog)

    def select(self, id):
        self.desk.choose_state(id)

    # ---- 遷移

    def place(self, port):
        if port.fixed == "tab":
            return flowing.Place(port.scene, port.element, None, "Selected", port.screen)
        return flowing.place_of(port.scene, port, port.screen)

    def _ask(self, port, moving=True):
        """(進めるか, 置き換えるか分岐か, 動作)。"""
        how = None
        if port.fixed != "tab" and flowing.crowded(self.project, self.place(port), port.path):
            found = self.desk.pick("この端子には、移る動作がすでにあります", ["置き換える", "分岐にする", "やめる"])
            if found not in (0, 1):
                return False, None, None
            how = (flowing.REPLACE, flowing.BRANCH)[found]
        if not moving:
            return True, how, "ReturnState"
        found = self.desk.pick("移り方", ["ステートへ移る（Goto）", "ステートを呼ぶ（Call）。後で戻れる"])
        return found is not None, how, None if found is None else state_graph.ARROWS[found]

    def _connected(self, state, port, target, items, label):
        """線を加えて、それを選ぶ。"""
        if not self.desk.apply(items, label):
            return False
        def same(link):
            # 動作のなかった部品では、きっかけが新しくできる
            return link.port[:2] == (port.element, port.event) and link.port[-1] == port.scene and (not port.start or self.view.port(state, link.port).start == port.start)
        found = [item.link for item in self.view.edge_items if (item.link.scene, item.link.target) == (state, target) and same(item.link)]
        if found:
            self.view.choose(link=found[-1], port=(state, found[-1].port))
        return True

    def connect_to(self, state, port, target):
        going, how, action = self._ask(port)
        return going and self._connected(state, port, target, flowing.connect_state(self.project, self.place(port), port.path, action, target, how), f"{state} から {target} への遷移を追加する")

    def connect_new(self, state, port, spot):
        """何もない所へ引いた線。新しいステートを作ってつなぐ。"""
        going, how, action = self._ask(port)
        if going:
            self.create((spot.x(), -spot.y() + graph.HEADER / 2), lambda id: flowing.connect_state(self.project, self.place(port), port.path, action, id, how))

    def add_return(self, state, port):
        going, how, action = self._ask(port, False)
        if going:
            self.desk.apply(flowing.connect_state(self.project, self.place(port), port.path, action, None, how), "前のステートに戻る動作を追加する")

    def remove_return(self, port):
        place = self.place(port)
        found = flowing.inner(flowing.actions(self.project, place), port.path)
        index = next(index for index, item in enumerate(found) if item["action"] == "ReturnState")
        self.desk.apply(flowing.disconnect(self.project, place, (*port.path, index)), "前のステートに戻る動作を削除する")

    def change_way(self, link, action):
        port = self.view.port(link.scene, link.port)
        if self.desk.apply(flowing.change_way(self.project, self.place(port), link.spot, action), "ステートの移り方を変える"):
            self.view.choose(link=Link(link.scene, link.port, link.spot, action, link.target), port=(link.scene, link.port))

    def delete_link(self, link):
        port = self.view.port(link.scene, link.port)
        self.desk.apply(flowing.disconnect(self.project, self.place(port), link.spot), f"{link.scene} から {link.target} への遷移を削除する")

    def delete_chosen(self):
        """Delete キー。線か、コンテナの枠か、ステートを消す。"""
        view = self.view
        if view.chosen_link:
            self.delete_link(view.chosen_link)
        elif view.chosen_container is not None:
            self.delete_container(view.chosen_container)
        elif view.chosen_nodes and not view.chosen_port:
            self.desk.delete_states([id for id in states.names(self.document) if id in view.chosen_nodes])

    # ---- 右クリックのメニュー

    def show_menu(self, item, spot):
        menu, view, desk = QMenu(self), self.view, self.desk

        def add(text, tip, action, on=True):
            entry = QAction(text, menu, toolTip=tip, enabled=on)
            entry.triggered.connect(lambda _: action())
            menu.addAction(entry)
        if isinstance(item, StateEdge):
            link = item.link
            for action, text in TIPS.items():
                add(f"「{text}」にする", "移った先から戻れるようにします" if action == "CallState" else "移った先から、ここへは戻りません", lambda action=action: self.change_way(link, action), action != link.action)
            menu.addSeparator()
            add("この遷移を削除", "線の示す動作を削除します", self.delete_chosen)
        elif isinstance(item, StateItem) and view.chosen_port:
            state, port = view.chosen_port[0], view.port(*view.chosen_port)
            if port.back:
                add("「前のステートに戻る」を削除", "この端子の、呼んだステートに戻る動作を削除します", lambda: self.remove_return(port))
            else:
                add("「前のステートに戻る」を追加", "呼んだステートに戻る動作を、この端子に追加します", lambda: self.add_return(state, port))
        elif isinstance(item, StateItem):
            desk.fill_state_menu(menu, item.id, lambda: self.member_entries(add, item.id))
        elif isinstance(item, ContainerItem):
            self.container_entries(add, item)
        else:
            add("ステートを追加…", "新しいステートを、ここに追加します", lambda: self.create((spot.x(), -spot.y())))
            self.add_container_entry(add, (spot.x(), -spot.y()))
            menu.addSeparator()
            add("並べ直す", "すべてのステートを並べ直します", self.arrange, bool(desk.machine))
        attach(menu)
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(QCursor.pos())
