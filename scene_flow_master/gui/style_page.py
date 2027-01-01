"""スタイルと、登録した Tween の画面。documents/05-GuiSpecification.md 第 8 章。"""

import copy
import math

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QScrollArea, QSplitter, QStackedWidget, QVBoxLayout, QWidget

from ..adapters import settings
from ..application import composing, library
from ..core.looks import look
from ..core.problem import Problem
from . import theme
from .asset_views import checker
from .compositor import converted
from .desk import Desk, show_places
from .fields import Choice, Form, Line, Memo, Real, Tint, head
from .flow_inspector import button, line
from .rooms import Rooms
from .scene_dialogs import NameDialog
from .scene_names import LOOKS, PARTS, STATES
from .schema_fields import field, put
from .tips import attach
from .tween_panel import AlonePanel
from .widgets import panel, plain

ROLE = Qt.ItemDataRole.UserRole
FIRST = dict(states=dict(Normal=dict(background="#FF3C4A5C", textColor="#FFFFFFFF")))
HINT = "スタイルか、登録した Tween を選ぶと、ここで内容を確かめられます。"


class StateView(QWidget):
    """見本の部品を、状態ごとに並べる。押した状態を知らせる。"""

    picked = Signal(str)

    def __init__(self):
        super().__init__(toolTip="見本の部品です。押すと、その状態を右で編集します")
        self.images, self.state, self.back, self.error = {}, "Normal", None, ""
        self.setMinimumSize(300, 240)

    def show_images(self, images, state, back, error=""):
        self.images, self.state, self.back, self.error = images, state, back, error
        self.update()

    def cells(self):
        """状態ごとの範囲。広さに合わせて、列の数を変える。"""
        many = 3 if self.width() > self.height() * 0.8 else 2
        rows = -(-len(STATES) // many)
        wide, high = self.width() / many, self.height() / rows
        return {state: QRectF(index % many * wide, index // many * high, wide, high) for index, state in enumerate(STATES)}

    def mousePressEvent(self, event):
        for state, cell in self.cells().items():
            if cell.contains(event.position()):
                self.picked.emit(state)
                return

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), theme.color("outside"))
        for state, cell in self.cells().items():
            inner = cell.adjusted(5, 5, -5, -5)
            painter.setPen(QPen(theme.color("chosen") if state == self.state else theme.color("off_edge"), 2 if state == self.state else 1))
            painter.drawRect(inner)
            painter.setPen(theme.color("message"))
            painter.drawText(inner.adjusted(6, 3, -6, 0), Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter, STATES[state])
            draw_sample(painter, inner.adjusted(4, 24, -4, -4), self.images.get(state), self.back)
        if self.error:
            painter.drawText(QRectF(self.rect()), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, self.error)


def draw_sample(painter, room, image, back):
    """見本を、収まる最大の整数倍で、中央に描く。"""
    if image is None:
        return
    scale = min(room.width() / image.width(), room.height() / image.height())
    scale = min(6, math.floor(scale)) if scale >= 1 else scale
    wide, high = image.width() * scale, image.height() * scale
    rect = QRectF(round(room.center().x() - wide / 2), round(room.center().y() - high / 2), wide, high)
    painter.fillRect(rect, QColor(back)) if back else checker(painter, rect)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, scale < 1)
    painter.drawImage(rect, image)


class MotionView(QWidget):
    """登録した Tween で動く、見本の部品。"""

    def __init__(self):
        super().__init__(toolTip="見本の部品です。下の「再生」か、目盛りのドラッグで動かせます")
        self.image = self.back = None
        self.setMinimumSize(200, 120)

    def show_image(self, image, back):
        self.image, self.back = image, back
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), theme.color("outside"))
        draw_sample(painter, QRectF(self.rect()).adjusted(8, 8, -8, -8), self.image, self.back)


class PresetPanel(AlonePanel):
    """登録した Tween の、時間の軸。desk は StylePage。"""

    @property
    def tweens(self):
        return self.desk.presets[self.desk.preset]["tweens"]

    def subject(self):
        return self.desk.preset

    def titles(self):
        return {None: "見本"}

    def store_all(self, tweens, label, merge):
        id = self.subject()
        return self.desk.apply([dict(op="SetTweenPreset", id=id, values=dict(tweens=tweens))], label, merge and (id, merge))


class StylePage(Desk):
    def __init__(self, host):
        super().__init__(host)
        self.style = self.preset = None
        self.moving = None
        self.state, self.moment, self.key, self.sample_key = "Normal", None, None, None
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 4, 0, 0)
        whole = QSplitter(childrenCollapsible=False)
        lists = QSplitter(Qt.Orientation.Vertical, childrenCollapsible=False)
        self.style_list = self._build_list(lists, "スタイル", "状態ごとの見た目です。押すと、内容を示します", self.pick_style, self.add_style, self.duplicate_style, self.rename_style, self.delete_style)
        self.preset_list = self._build_list(lists, "登録した Tween", "シーンや部品に当てはめる、出現と消失の動きです。押すと、内容を示します", self.pick_preset, self.add_preset,
                                            self.duplicate_preset, self.rename_preset, self.delete_preset)
        whole.addWidget(lists)
        middle, room = panel("見本")
        self.part = Choice([(kind, PARTS[kind]) for kind in library.SAMPLES], settings.style_part(library.SAMPLES), self.set_part, "見本として示す部品の種類です。制作データには残りません")
        self.back = Tint(settings.style_back(), self.set_back, "見本の背景の色です。制作データには残りません")
        self.clear = button("市松模様", "見本の背景を、透明な所が分かる市松模様にします", lambda: self.set_back("#00000000"))
        top = QHBoxLayout()
        for widget in (QLabel("部品"), self.part, QLabel("背景"), self.back, self.clear):
            top.addWidget(widget)
        top.addStretch(1)
        room.addLayout(top)
        self.views = QStackedWidget()
        self.blank = plain(HINT, objectName="weak")
        self.states_view = StateView()
        self.states_view.picked.connect(self.show_state)
        self.motion = QSplitter(Qt.Orientation.Vertical, childrenCollapsible=False)
        self.motion_view = MotionView()
        self.preset_panel = PresetPanel(self)
        self.motion.addWidget(self.motion_view)
        self.motion.addWidget(self.preset_panel)
        Rooms(self.motion, "styleMotion", (320, 260))
        for view in (self.blank, self.states_view, self.motion):
            self.views.addWidget(view)
        room.addWidget(self.views, 1)
        whole.addWidget(middle)
        side, column_side = panel("設定")
        scroll = QScrollArea(widgetResizable=True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        inner = QWidget(objectName="group")
        self.room = QVBoxLayout(inner)
        self.room.setContentsMargins(0, 0, 4, 0)
        self.form = Form()
        self.room.addWidget(self.form)
        self.room.addStretch(1)
        scroll.setWidget(inner)
        column_side.addWidget(scroll, 1)
        whole.addWidget(side)
        whole.setStretchFactor(1, 1)
        Rooms(whole, "styleWhole", (260, 660, 360), 1)
        Rooms(lists, "styleLists", (1, 1))
        self.whole_split, self.list_split = whole, lists
        column.addWidget(whole)

    def _build_list(self, parent, title, tip, pick, add, duplicate, rename, delete):
        box, column = panel(title)
        found = QListWidget(toolTip=tip)
        found.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        found.currentItemChanged.connect(lambda *_: pick())
        found.itemClicked.connect(lambda *_: pick())
        column.addWidget(found, 1)
        column.addWidget(line(button("追加", f"新しい{title}を作ります", add), button("複製", f"選んだ{title}と同じ内容の、新しいものを作ります", duplicate)))
        column.addWidget(line(button("ID を変える", "ID を変え、参照している箇所もすべて直します", rename),
                              button("削除", f"選んだ{title}を削除します。使っていると、削除できません" if title == "スタイル" else f"選んだ{title}を削除します。当てはめたシーンは変わりません", delete)))
        parent.addWidget(box)
        return found

    # ---- 内容

    @property
    def styles(self):
        return self.model.styles.data["styles"]

    @property
    def presets(self):
        return self.model.styles.data["tweenPresets"]

    def refresh(self):
        if self.project is None:
            return
        self.style = self.style if self.style in self.styles else None
        self.preset = self.preset if self.preset in self.presets else None
        if not self.style and not self.preset:
            self.style = min(self.styles, key=str.casefold, default=None)
        known = library.used(self.model)
        for found, table, chosen, kind in ((self.style_list, self.styles, self.style, "style"), (self.preset_list, self.presets, self.preset, None)):
            found.blockSignals(True)
            found.clear()
            found.setCurrentRow(-1)
            for id, item in sorted(table.items(), key=lambda pair: pair[0].casefold()):
                row = QListWidgetItem(f"{id}　{item['name']}" if item["name"] else id)
                row.setData(ROLE, id)
                row.setToolTip(row.text() + (f"\n{item['memo']}" if item["memo"] else "") + ("\nどこからも使っていません" if kind and (kind, id) not in known else ""))
                found.addItem(row)
                if id == chosen:
                    found.setCurrentItem(row)
            found.blockSignals(False)
        self.show_chosen()

    def reset(self):
        self.style = self.preset = self.key = self.sample_key = None
        self.state, self.moment = "Normal", None
        self.preset_panel.timer.stop()
        # 消す途中で、隣の行を選んだと知らせないようにする
        for found in (self.style_list, self.preset_list):
            found.blockSignals(True)
            found.clear()
            found.blockSignals(False)

    def recolor(self):
        self.states_view.update()
        self.motion_view.update()
        self.preset_panel.timeline.update()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.preset_panel.stop()

    @staticmethod
    def _current(found):
        return found.currentItem().data(ROLE) if found.currentItem() else None

    def pick_style(self):
        if id := self._current(self.style_list):
            self.select(id)

    def pick_preset(self):
        if id := self._current(self.preset_list):
            self.select(None, id)

    def select(self, style=None, preset=None):
        if (style, preset) != (self.style, self.preset):
            self.preset_panel.stop()
            self.preset_panel.chosen = None
        self.style, self.preset = style, preset
        for found, id in ((self.style_list, style), (self.preset_list, preset)):
            found.blockSignals(True)
            rows = [row for row in range(found.count()) if found.item(row).data(ROLE) == id]
            found.setCurrentRow(rows[0] if rows else -1)
            if not rows:
                found.clearSelection()
            found.blockSignals(False)
        self.show_chosen()

    def show_chosen(self):
        kind = "style" if self.style else "preset" if self.preset else None
        key = kind, repr(sorted(self.model.assets.data["assets"]))
        if key != self.key:
            self.key = key
            self.rebuild(kind)
        self.views.setCurrentWidget(dict(style=self.states_view, preset=self.motion).get(kind, self.blank))
        if self.style:
            self.load_style()
        elif self.preset:
            item = self.presets[self.preset]
            self.title.setText(f"登録した Tween　{self.preset}")
            self.form.load(dict(name=item["name"], memo=item["memo"]))
            self.preset_panel.refresh()
        self.draw()

    # ---- 見本

    def set_part(self, part):
        settings.save(stylePart=part)
        self.draw()
        return True

    def set_back(self, color):
        settings.save(styleBackground=color)
        self.back.load(color)
        self.draw()
        return True

    @property
    def back_color(self):
        return None if self.back.known.startswith("#00") else self.back.known

    def draw(self):
        part = self.part.currentData()
        try:
            if self.style:
                key = self.project.shared, self.style, part
                if key != self.sample_key:
                    self.sample_key = key
                    self.images = {state: converted(library.sample(self.project, part, self.style, state).image()) for state in STATES}
                self.states_view.show_images(self.images, self.state, self.back_color)
            elif self.preset:
                self.draw_motion()
        except Problem as exc:
            self.sample_key = None
            self.states_view.show_images({}, self.state, self.back_color, exc.message)
            self.motion_view.show_image(None, None)

    def draw_motion(self):
        style = min(self.styles, key=str.casefold, default=None)
        tweens = self.presets[self.preset]["tweens"]
        if self.moment and self.moving is not None:
            phase = self.moment[0]
            tweens = tweens | {phase: [tween for number, tween in enumerate(tweens[phase]) if (None, number) in self.moving]}
        found = library.sample(self.project, self.part.currentData(), style, tweens=tweens, moment=self.moment)
        self.motion_view.show_image(converted(found.image()), self.back_color)

    def show_moment(self, moment, only=None):
        """Tween の途中の姿。TweenPanel から呼ばれる。only は、動かす Tween。"""
        self.moment, self.moving = moment, only
        if self.preset:
            self.draw()

    # ---- スタイルの設定

    def rebuild(self, kind):
        old, self.form = self.form, Form()
        if kind:
            self._build_common(kind)
        if kind == "style":
            self._build_style()
        self.room.replaceWidget(old, self.form)
        self.form.show()
        old.hide()
        old.deleteLater()
        attach(self.form)

    def _build_common(self, kind):
        self.title = head("")
        self.form.lines.addRow(self.title)
        self.form.add("name", "名前", Line("", lambda value: self.set("名前を変える", name=value), "一覧に示す名前です。日本語を使えます"))
        self.form.add("memo", "説明", Memo("", lambda value: self.set("説明を変える", memo=value), "使う目的を、AI に伝えます" if kind == "style" else "使う目的を書き残せます。指示書には出力しません"))

    def _build_style(self):
        form = self.form
        form.add("stateDuration", "変わる時間", Real(0, 60, 0, lambda value: self.set("状態が変わる時間を変える", "duration", stateDuration=value), 0.05,
                                             "状態が変わるときに、色、倍率、不透明度を少しずつ変える時間です。0 で、すぐに変えます", " 秒"))
        form.lines.addRow(button("使っている場所…", "このスタイルを使っている場所の一覧を示します", lambda: show_places(self.host, "style", self.style)))
        form.lines.addRow(head("状態ごとの見た目"))
        form.lines.addRow(plain("● は、この状態で指定した項目です。ほかは、「通常」などから引き継ぎます。", objectName="weak"))
        form.add("state", "状態", Choice(list(STATES.items()), self.state, self.show_state, "編集する状態です。見本を押しても選べます"))
        specs = self.model.schemas["StyleList"]["$defs"]["State"]["properties"]
        self.titles = {}
        for name, (label, tip) in LOOKS.items():
            spec = specs[name]
            if name == "image":
                tip = "背景に敷く画像です"
            widget = field(self.model, name, spec, None if "x-ref" in spec else "#FFFFFFFF" if spec.get("format") else 0,
                           lambda value, name=name: self.set_look(name, value), label, tip)
            back = button("戻す", "指定をやめ、引き継いだ値に戻します", lambda name=name: self.reset_look(name))
            back.setFixedWidth(44)
            title = QLabel(label)
            form.lines.addRow(title, line(widget, back))
            form.fields[name], self.titles[name] = widget, (title, back)

    def load_style(self):
        item, fields = self.styles[self.style], self.form.fields
        self.title.setText(f"スタイル　{self.style}")
        self.form.load(dict(name=item["name"], memo=item["memo"], stateDuration=item["stateDuration"], state=self.state))
        shown, own = look(self.model, dict(style=self.style, styleOverrides={}), {self.state}), item["states"].get(self.state, {})
        for name in LOOKS:
            put(fields[name], shown[name])
            title, back = self.titles[name]
            if isinstance(fields[name], Tint):
                # 引き継いだ色と同じ色でも、指定として残せるようにする
                fields[name].loose = name not in own
            back.setEnabled(name in own)
            title.setText(f"● {LOOKS[name][0]}" if name in own else LOOKS[name][0])
            title.setObjectName("title" if name in own else "")
            title.style().unpolish(title)
            title.style().polish(title)

    def show_state(self, state):
        self.state = state
        self.show_chosen()
        return True

    def set(self, label, merge=None, /, **values):
        op, id = ("SetStyle", self.style) if self.style else ("SetTweenPreset", self.preset)
        return self.apply([dict(op=op, id=id, values=values)], label, merge and (id, merge))

    def set_look(self, name, value):
        if value is None:
            # 画像だけが「なし」を選べる。指定をやめることで表す
            if name in self.styles[self.style]["states"].get(self.state, {}):
                self.reset_look(name)
            if look(self.model, dict(style=self.style, styleOverrides={}), {self.state})[name] is None:
                return True
            self.tell("「通常」で指定した画像は、ほかの状態だけで外せません。画像の色を透明にしてください。")
            return False
        number = isinstance(self.form.fields[name], Real)
        return self.set(f"{LOOKS[name][0]}を変える", (self.state, name) if number else None, states={self.state: {name: value}})

    def reset_look(self, name):
        own = self.styles[self.style]["states"][self.state]
        # 空になった状態は、残さない
        self.set(f"{LOOKS[name][0]}を戻す", states={self.state: {name: None} if len(own) > 1 else None})

    # ---- 加える、複製、ID の変更、削除

    def ask_id(self, title, label, first, table):
        dialog = NameDialog(self, title, label, composing.numbered(first, {name.casefold() for name in table}), table)
        return dialog.result_id if self.run(dialog) else None

    def add_style(self):
        if id := self.ask_id("スタイルを追加", "スタイル", "Style", self.styles):
            if self.apply([dict(op="SetStyle", id=id, values=FIRST)], f"スタイル {id} を追加する"):
                self.select(id)

    def duplicate_style(self):
        if self.style and (id := self.ask_id("スタイルを複製する", "スタイル", self.style, self.styles)):
            if self.apply([dict(op="DuplicateStyle", id=self.style, to=id)], f"スタイル {self.style} を複製する"):
                self.select(id)

    def rename_style(self):
        if self.style and (id := self.rename("RenameStyle", "スタイル", self.style, self.styles)):
            self.select(id)

    def delete_style(self):
        if self.style:
            self.apply([dict(op="DeleteStyle", id=self.style)], f"スタイル {self.style} を削除する")

    def add_preset(self):
        if id := self.ask_id("Tween を登録する", "登録した Tween", "Tween", self.presets):
            values = dict(tweens=dict(enter=[composing.new_tween("opacity")], exit=[composing.new_tween("opacity")]))
            if self.apply([dict(op="SetTweenPreset", id=id, values=values)], f"Tween {id} を登録する"):
                self.select(None, id)

    def duplicate_preset(self):
        if self.preset and (id := self.ask_id("登録した Tween を複製する", "登録した Tween", self.preset, self.presets)):
            source = self.project.saved(self.model.styles)["tweenPresets"][self.preset]
            if self.apply([dict(op="SetTweenPreset", id=id, values=copy.deepcopy(source))], f"Tween {self.preset} を複製する"):
                self.select(None, id)

    def rename_preset(self):
        if self.preset and (id := self.rename("RenameTweenPreset", "登録した Tween", self.preset, self.presets, "すでに当てはめたシーンは変わりません。")):
            self.select(None, id)

    def delete_preset(self):
        if self.preset:
            self.apply([dict(op="DeleteTweenPreset", id=self.preset)], f"Tween {self.preset} を削除する")
