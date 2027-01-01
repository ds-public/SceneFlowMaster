"""プレハブの一覧と、選んだプレハブのプレビュー。documents/05-GuiSpecification.md 第 3.6 節。

内容の編集は、シーン編集と同じ画面（ScenePage）を、別のタブで開いて行う。
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMenu, QSizePolicy, QSplitter, QStackedWidget, QVBoxLayout, QWidget

from ..application import flowing
from ..application.easel import Easel
from ..core.problem import Problem, Problems
from .desk import Desk, show_places
from .flow_inspector import button
from .guide_view import DEVICES
from .part_icons import part_icon
from .rooms import Rooms
from .scene_canvas import SceneCanvas
from .scene_dialogs import NameDialog, WordsDialog
from .scene_names import PHASES
from .tips import attach
from .tween_panel import TweenPanel
from .widgets import panel, prefab_words

ROLE = Qt.ItemDataRole.UserRole
HINT = "プレハブがありません。「プレハブを作成」を押すと、作れます。"


class PrefabView(SceneCanvas):
    """見るだけのキャンバス。拡大と、右ボタンか中ボタンのドラッグでの移動だけができる。"""

    def __init__(self, make):
        super().__init__(make)
        self.setAcceptDrops(False)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.setFocus()
        else:
            super().mousePressEvent(event)

    def _open_menu(self, event):
        """選ぶものがないため、メニューは開かない。"""


class PlayPanel(TweenPanel):
    """Tween の再生だけを行う。すべての部品を、まとめて動かす。"""

    def __init__(self, desk):
        super().__init__(desk)
        for widget in (self.add_button, self.delete_button, self.preset_button, self.scroll, self.side):
            widget.hide()
        for phase, made in self.phases.items():
            made.setToolTip(f"{PHASES[phase]}の動きを確かめます")
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)

    def wanted(self):
        return []


class PrefabPage(Desk):
    def __init__(self, host):
        super().__init__(host)
        # 示しているプレハブの ID、Tween の途中の時点、プレハブの枠の外に描く幅
        self.id = self.moment = None
        self.edge = 0, 0
        whole = QSplitter(childrenCollapsible=False)
        whole.addWidget(self._build_list())
        whole.addWidget(self._build_view())
        whole.setStretchFactor(1, 1)
        self.whole_split = whole
        Rooms(whole, "prefabWhole", (230, 1050), 1)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 4, 0, 0)
        column.addWidget(whole)

    # ---- 組み立て

    def _build_list(self):
        box, column = panel("プレハブ一覧")
        self.list = QListWidget(toolTip="押すと、右に表示します。ダブルクリックすると、編集するタブを開きます。右クリックで、複製などができます")
        self.list.setAlternatingRowColors(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.currentItemChanged.connect(lambda item, _: self.show_prefab(item and item.data(ROLE)))
        self.list.itemActivated.connect(lambda item: self.open(item.data(ROLE)))
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self.show_menu)
        column.addWidget(self.list, 1)
        column.addWidget(button("プレハブを作成", "空のパネルだけの、新しいプレハブを作り、編集するタブを開きます", self.create))
        return box

    def _build_view(self):
        self.canvas = PrefabView(self.make_easel)
        self.canvas.zoomed.connect(lambda: self.zoom_label.setText(f"{self.canvas.zoom * 100:.0f}%"))
        self.player, self.zoom_label = PlayPanel(self), QLabel("")
        line = QHBoxLayout()
        line.addWidget(self.player, 1)
        line.addWidget(self.zoom_label)
        line.addWidget(button("全体", "プレハブの全体が収まるように示します", self.canvas.fit))
        line.addWidget(button("100%", "仮想画面の 1 ピクセルを、モニターの 1 ピクセルで示します", lambda: self.canvas.zoom_to(1)))
        shown = QWidget()
        column = QVBoxLayout(shown)
        column.setContentsMargins(0, 0, 0, 0)
        column.addLayout(line)
        column.addWidget(self.canvas, 1)
        self.stack = QStackedWidget()
        self.stack.addWidget(QLabel(HINT, objectName="weak", alignment=Qt.AlignmentFlag.AlignCenter))
        self.stack.addWidget(shown)
        return self.stack

    # ---- 内容

    @property
    def document(self):
        return self.model.prefabs.get(self.id) if self.project else None

    def make_easel(self, document):
        return Easel(self.project, document, moment=self.moment, device=next(iter(DEVICES.values())), edge=self.edge)

    def find_edge(self):
        """枠の外にはみ出すものと、外から入る動きも見えるようにする。"""
        self.edge = 0, 0
        try:
            self.edge = self.make_easel(self.document).reach()
        except (Problem, Problems):
            pass  # 素材がないなど。理由は、キャンバスに示す

    def refresh(self):
        """今の内容に合わせる。示していたものがなくなれば、同じ行のものに替える。"""
        if not self.project:
            return
        row = self.list.currentRow()
        self.list.blockSignals(True)
        self.list.clear()
        for id, text, tip in prefab_words(self.model):
            item = QListWidgetItem(part_icon("Prefab"), text)
            item.setData(ROLE, id)
            item.setToolTip(tip)
            self.list.addItem(item)
        ids = [self.list.item(index).data(ROLE) for index in range(self.list.count())]
        self.list.setCurrentRow(ids.index(self.id) if self.id in ids else min(max(row, 0), len(ids) - 1))
        self.list.blockSignals(False)
        self.show_prefab(ids[self.list.currentRow()] if ids else None)

    def show_prefab(self, id):
        """プレビューするものを替える。ほかのものに替えたときは、全体を示す。"""
        if id != self.id:
            self.canvas.fitting = True
        self.id, self.moment = id, None
        self.stack.setCurrentIndex(0 if id is None else 1)
        if id is not None:
            self.player.stop()
            self.find_edge()
            self.canvas.show_document(self.document)
            self.player.refresh()

    def show_moment(self, moment, only=None):
        """Tween の途中の姿を示す。None なら、配置した姿に戻す。"""
        self.moment = moment
        # 閉じたか、読み直したプロジェクトの内容は、描き直さない
        if self.document is not None and self.document is self.canvas.document:
            self.canvas.redraw()

    def reset(self):
        """ほかのプロジェクトを開いた。"""
        self.player.timer.stop()
        self.id = None
        self.list.blockSignals(True)
        self.list.clear()
        self.list.blockSignals(False)

    def recolor(self):
        if self.isVisible():
            self.refresh()

    def showEvent(self, event):
        super().showEvent(event)
        attach(self)

    def hideEvent(self, event):
        self.player.stop()
        super().hideEvent(event)

    # ---- 操作

    def open(self, id):
        self.host.guard(lambda: self.host.open_prefab(id))

    def show_menu(self, spot):
        item = self.list.itemAt(spot)
        if item is None:
            return
        id, menu = item.data(ROLE), QMenu(self)
        for text, tip, action in (("編集", "プレハブを編集するタブを開きます", self.open),
                                  ("名前と説明を設定…", "一覧に示す名前と、AI に伝える説明を変えます", self.describe),
                                  ("使っている場所…", "このプレハブを置いている場所の一覧を示します", lambda id: show_places(self.host, "prefab", id)),
                                  ("ID を変える…", "使っている箇所も、すべて直します", self.change_id),
                                  ("複製…", "同じ内容の、新しいプレハブを作ります", self.duplicate), ("削除", "このプレハブを削除します。使われていると、削除できません", self.delete)):
            entry = menu.addAction(text)
            entry.setToolTip(tip)
            entry.triggered.connect(lambda _, action=action: action(id))
        attach(menu)
        # 開いている間を「確認の表示中」とすると、タブを開けないため、hold は使わない
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(self.list.viewport().mapToGlobal(spot))

    def create(self):
        known = self.model.prefabs
        dialog = NameDialog(self, "プレハブを作成", "プレハブ", flowing.counted("Prefab", known), known)
        if self.run(dialog):
            area = self.model.project.data["resolution"]["size"]
            root = dict(id="Root", type="Panel", rect=dict(sizeDelta=[max(8, round(area[0] * 0.3 / 8) * 8), max(8, round(area[1] * 0.12 / 8) * 8)]))
            if self._follow(dialog.result_id, dict(op="CreatePrefab", id=dialog.result_id, values=dict(root=root)), f"プレハブ {dialog.result_id} を作る"):
                self.open(dialog.result_id)

    def describe(self, id):
        data = self.model.prefabs[id].data
        dialog = WordsDialog(self, f"{id} の名前と説明", "決定", data["name"], data["memo"],
                             ("一覧に示す名前です。日本語を使えます。空にすると、ID を示します", "使う目的を、AI に伝えます。一覧にマウスを重ねると示します"))
        if self.run(dialog):
            values = {name: value for name, value in dialog.answer.items() if value != data[name]}
            if values:
                self.apply([dict(op="SetPrefab", id=id, values=values)], f"{id} の名前と説明を変える")

    def change_id(self, id):
        dialog = NameDialog(self, "プレハブの ID を変える", "プレハブ", id, self.model.prefabs.keys() - {id}, "使っている箇所も、すべて直します。")
        if self.run(dialog) and dialog.result_id != id:
            self._follow(dialog.result_id, dict(op="RenamePrefab", id=id, to=dialog.result_id), f"{id} の ID を変える")

    def duplicate(self, id):
        known = self.model.prefabs
        dialog = NameDialog(self, "プレハブを複製する", "プレハブ", flowing.numbered(id, {name.casefold() for name in known}), known)
        if self.run(dialog):
            self._follow(dialog.result_id, dict(op="DuplicatePrefab", id=id, to=dialog.result_id), f"{id} を複製する")

    def delete(self, id):
        self.apply([dict(op="DeletePrefab", id=id)], f"{id} を削除する", confirm=True)

    def _follow(self, id, item, label):
        """編集した後に、id のプレハブを示す。できなければ、元のままとする。"""
        before, self.id = self.id, id
        if self.apply([item], label):
            return True
        self.id = before
        return False
