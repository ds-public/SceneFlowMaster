"""出現と消失の Tween の編集。documents/05-GuiSpecification.md 第 3.5 節。

部品ごとにまとめた帯を、時間の軸に示す。再生と時刻のドラッグは、選んだ範囲だけを動かす。
ドラッグの間は仮の姿を示し、放したときに 1 回の操作とする。
"""

import copy
import math
from time import perf_counter

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QMenu, QPushButton, QScrollArea, QVBoxLayout, QWidget

from ..adapters import settings
from ..application import composing
from ..core.model import elements
from ..core.tweening import milliseconds
from . import theme
from .fields import Choice, Form, Line, Real, Several, Tint
from .flow_inspector import button
from .scene_dialogs import Asking, id_problem
from .scene_names import PHASES, TWEENS, ease_name
from .tips import attach

ROW, TOP, NAMES = 22, 24, 190
WHOLE = "シーン全体"
EDGE = 6
# 部品の行の折り畳みの印と、項目の名前の左端
MARK, INDENT = 22, 34
ADDING = dict(position="配置した位置からの差で動かします", rotation="配置した角度からの差で回します", scale="大きさの倍率を変えます", opacity="不透明度を変えます",
              color="部品に掛ける色を変えます")
PLAY = "▶ 再生"
# 再生した後に、終わりの姿を見せておくミリ秒
HOLD = 500


class PresetDialog(Asking):
    """登録する Tween の、ID と名前。"""

    def __init__(self, parent, used, first):
        super().__init__(parent, "Tween を登録する", "登録")
        self.used = used
        self.line = Line(first, lambda _: True, "半角英数字、_、- の 1〜64 文字です", most=64)
        self.name = Line("", lambda _: True, "一覧に示す名前です。日本語を使えます")
        self.line.textChanged.connect(self.check)
        self.form.addRow("ID", self.line)
        self.form.addRow("名前", self.name)
        self.close_form()
        self.line.selectAll()

    def problem(self):
        return id_problem(self.line.text(), self.used, "登録した Tween")

    @property
    def answer(self):
        return self.line.text(), self.name.text()


class Timeline(QWidget):
    """帯の一覧。行は (部品の ID か None, 番号, Tween)。部品の行は、番号と Tween を None とする。"""

    # (ID, 番号)。何もない所を押したときは None
    picked = Signal(object)
    # 折り畳むか開く部品
    folded = Signal(object)
    # ((ID, 番号), 待ち時間, 長さ, 決めたか)
    changed = Signal(object, float, float, bool)
    # 見ている時刻（ミリ秒）
    scrubbed = Signal(int)

    def __init__(self):
        super().__init__(mouseTracking=True, focusPolicy=Qt.FocusPolicy.ClickFocus)
        self.rows, self.chosen, self.now, self.drag, self.length = [], None, None, None, 0
        self.titles, self.many, self.shut = {}, {}, set()
        self.setToolTip("部品の行を選ぶと項目を追加でき、左の印で折り畳めます。帯のドラッグで待ち時間、端のドラッグで長さを変えます。目盛りのドラッグで、途中の姿を確かめられます")

    def show_groups(self, groups, titles, shut):
        """groups は (ID, Tween の一覧) の並び。shut は、折り畳んだ部品。"""
        self.titles, self.shut = titles, shut
        self.many = {id: len(items) for id, items in groups}
        self.rows = []
        for id, items in groups:
            self.rows.append((id, None, None))
            if id not in shut:
                self.rows += [(id, number, tween) for number, tween in enumerate(items)]
        rows = self.rows
        # 折り畳んでも、目盛りは変えない
        self.length = max((milliseconds(tween["delay"] + tween["duration"]) for _, items in groups for tween in items), default=0)
        self.setMinimumHeight(TOP + ROW * max(1, len(rows)) + 4)
        self.update()

    @property
    def span(self):
        """示す時間の範囲（秒）。帯の長さに少し余裕を持たせる。"""
        if self.drag:
            return self.drag["span"]
        return max(0.5, math.ceil(self.length / 1000 * 1.25 * 4) / 4)

    def x(self, seconds):
        return NAMES + seconds / self.span * (self.width() - NAMES - 16)

    def seconds(self, x):
        return (x - NAMES) / max(1, self.width() - NAMES - 16) * self.span

    def bar(self, index):
        _, _, tween = self.rows[index]
        delay, duration = float(tween["delay"]), float(tween["duration"])
        if self.drag and self.drag.get("row") == index:
            delay, duration = self.drag["value"]
        left, right = self.x(delay), self.x(delay + duration)
        return QRectF(left, TOP + index * ROW + 3, max(4, right - left), ROW - 6)

    def at(self, spot):
        """(行, 端か中央か)。帯の外なら、行だけを返す。"""
        row = int((spot.y() - TOP) // ROW)
        if not 0 <= row < len(self.rows):
            return None, None
        if self.rows[row][2] is None:
            return row, None
        bar = self.bar(row)
        if bar.left() - EDGE <= spot.x() <= bar.right() + EDGE:
            inner = min(EDGE, bar.width() / 4)
            return row, "start" if spot.x() < bar.left() + inner and bar.width() > EDGE * 2 else "end" if spot.x() > bar.right() - inner else "body"
        return row, None

    def mousePressEvent(self, event):
        spot = event.position()
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if spot.y() < TOP:
            if spot.x() >= NAMES - 8:
                self.drag = dict(kind="time", span=self.span)
                self._scrub(spot)
            return
        row, part = self.at(spot)
        if row is None:
            self.picked.emit(None)
            return
        id, number, tween = self.rows[row]
        if tween is None and spot.x() < MARK and self.many[id]:
            self.folded.emit(id)
            return
        self.picked.emit((id, number))
        if part:
            self.drag = dict(kind=part, row=row, start=spot.x(), first=(float(tween["delay"]), float(tween["duration"])), span=self.span,
                             value=(float(tween["delay"]), float(tween["duration"])), key=(id, number))

    def mouseDoubleClickEvent(self, event):
        spot = event.position()
        row, _ = self.at(spot) if spot.y() >= TOP else (None, None)
        if event.button() == Qt.MouseButton.LeftButton and row is not None and self.rows[row][2] is None and self.many[self.rows[row][0]]:
            self.folded.emit(self.rows[row][0])
        else:
            self.mousePressEvent(event)

    def mouseMoveEvent(self, event):
        spot = event.position()
        if self.drag is None:
            _, part = self.at(spot) if spot.y() >= TOP else (None, None)
            self.setCursor(Qt.CursorShape.SplitHCursor if part in ("start", "end") else Qt.CursorShape.SizeHorCursor if part else Qt.CursorShape.ArrowCursor)
            return
        if self.drag["kind"] == "time":
            self._scrub(spot)
            return
        step = 0.01 if event.modifiers() & Qt.KeyboardModifier.AltModifier else 0.05
        delay, duration = self.drag["first"]
        moved = self.seconds(spot.x()) - self.seconds(self.drag["start"])

        def near(value):
            return round(max(0.0, round(value / step) * step), 3)
        kind = self.drag["kind"]
        if kind == "body":
            delay = near(delay + moved)
        elif kind == "end":
            duration = near(delay + duration + moved) - delay
        else:
            end = delay + duration
            delay = min(near(delay + moved), end)
            duration = end - delay
        self.drag["value"] = round(delay, 3), round(max(0.0, duration), 3)
        self.changed.emit(self.drag["key"], *self.drag["value"], False)
        self.update()

    def _scrub(self, spot):
        self.now = round(min(max(0.0, self.seconds(spot.x())), self.span) * 1000)
        self.scrubbed.emit(self.now)
        self.update()

    def mouseReleaseEvent(self, event):
        drag, self.drag = self.drag, None
        if drag and drag["kind"] != "time" and drag["value"] != drag["first"]:
            self.changed.emit(drag["key"], *drag["value"], True)
        self.update()

    def cancel(self):
        drag, self.drag = self.drag, None
        self.update()
        return drag is not None

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), theme.color("field"))
        text, weak = theme.color("text"), theme.color("weak")
        step = next(value for value in (0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 30, 60, 1e9) if value / self.span * (self.width() - NAMES) >= 42)
        for index in range(int(self.span / step + 1e-6) + 1):
            x = self.x(index * step)
            painter.setPen(QPen(theme.color("off_edge"), 1))
            painter.drawLine(QPointF(x, TOP - 6), QPointF(x, self.height()))
            painter.setPen(weak)
            painter.drawText(QRectF(x - 30, 1, 60, TOP - 8), Qt.AlignmentFlag.AlignCenter, f"{index * step:g}")
        painter.setPen(weak)
        painter.drawText(QRectF(6, 1, NAMES - 12, TOP - 8), Qt.AlignmentFlag.AlignVCenter, "秒")
        for row, (id, number, tween) in enumerate(self.rows):
            line, on = QRectF(0, TOP + row * ROW, NAMES - 6, ROW), (id, number) == self.chosen
            if tween is None:
                self._draw_head(painter, line, id, on)
                continue
            if on:
                painter.fillRect(QRectF(0, line.top(), self.width(), ROW), theme.color("checked"))
            painter.setPen(text)
            words = painter.fontMetrics().elidedText(TWEENS[tween["property"]], Qt.TextElideMode.ElideRight, NAMES - INDENT - 8)
            painter.drawText(line.adjusted(INDENT, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, words)
            bar = self.bar(row)
            painter.fillRect(bar, theme.color("chosen") if on else theme.color("accent"))
            words = f"{(self.drag['value'][1] if self.drag and self.drag.get('row') == row else float(tween['duration'])):g}"
            if bar.width() > 34:
                painter.setPen(QColor("#10161E" if theme.current == theme.DARK else "#FFFFFF"))
                painter.drawText(bar, Qt.AlignmentFlag.AlignCenter, words)
            else:
                # 帯に入らない長さは、右に示す
                painter.drawText(QRectF(bar.right() + 5, bar.top(), 60, bar.height()), Qt.AlignmentFlag.AlignVCenter, words)
        if not self.rows:
            painter.setPen(weak)
            painter.drawText(QRectF(0, TOP, self.width(), ROW * 2), Qt.AlignmentFlag.AlignCenter, "まだありません。部品を選んで「追加」を押すと、追加できます")
        if self.now is not None:
            x = self.x(self.now / 1000)
            painter.setPen(QPen(QColor("#E5484D"), 1.5))
            painter.drawLine(QPointF(x, 0), QPointF(x, self.height()))

    def _draw_head(self, painter, line, id, on):
        """部品の行。名前と、項目の数を示す。"""
        many = self.many[id]
        painter.fillRect(QRectF(0, line.top(), self.width(), ROW), theme.color("checked" if on else "button"))
        painter.setPen(theme.color("weak"))
        painter.drawText(QRectF(4, line.top(), MARK - 4, ROW), Qt.AlignmentFlag.AlignVCenter, ("▶" if id in self.shut else "▼") if many else "")
        painter.setPen(theme.color("text"))
        count = f" ({many})"
        room = NAMES - MARK - 8 - painter.fontMetrics().horizontalAdvance(count)
        name = painter.fontMetrics().elidedText(self.titles.get(id, id), Qt.TextElideMode.ElideRight, room)
        painter.drawText(line.adjusted(MARK, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, name + count)
        if not many:
            painter.setPen(theme.color("weak"))
            painter.drawText(QRectF(NAMES, line.top(), self.width() - NAMES, ROW), Qt.AlignmentFlag.AlignVCenter, "まだありません。「追加」で追加できます")


class TweenPanel(QWidget):
    """desk は、編集を受け付けるシーン編集の画面。"""

    def __init__(self, desk):
        super().__init__(objectName="panel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.desk, self.phase, self.chosen, self.key = desk, "enter", None, None
        # 折り畳んだ (編集の対象, 部品)、示している部品の指定、動かしている範囲
        self.shut, self.seen, self.moving = set(), None, None
        column = QVBoxLayout(self)
        column.setContentsMargins(6, 4, 6, 4)
        self.tools = tools = QHBoxLayout()
        self.phases = {}
        for phase, label in PHASES.items():
            made = QPushButton(label, checkable=True, checked=phase == "enter", toolTip=f"{label}の Tween を編集します")
            made.clicked.connect(lambda _, phase=phase: self.show_phase(phase))
            self.phases[phase] = made
            tools.addWidget(made)
        self.play_button = button(PLAY, "動きを、最初から 1 回再生します", self.play)
        self.play_button.setObjectName("primary")
        self.play_button.setMinimumWidth(96)
        self.speeds = QComboBox(toolTip="「再生」の速さです。1.0 倍より小さくすると、ゆっくり動きます")
        for value in settings.TWEEN_SPEEDS:
            self.speeds.addItem(f"{value:.1f} 倍", value)
        self.speed = 1
        self.speeds.activated.connect(lambda _: self.set_speed(self.speeds.currentData()))
        self.stop_button = button("配置に戻す", "再生と、時刻の表示をやめ、配置した姿に戻します", self.stop)
        self.time_label = QLabel("")
        self.time_label.setMinimumWidth(80)
        self.add_button = QPushButton("追加", toolTip="一覧か画面で選んだ部品に、動かす項目を追加します。何も選んでいなければ、シーン全体に追加します")
        self.add_menu = QMenu(self)
        self.add_menu.aboutToShow.connect(self.fill_add)
        self.add_button.setMenu(self.add_menu)
        self.delete_button = button("削除", "選んだ項目を削除します", self.delete)
        self.preset_button = QPushButton("登録した Tween", toolTip="登録した組み合わせを当てはめるか、今の内容を登録します")
        self.preset_menu = QMenu(self)
        self.preset_menu.aboutToShow.connect(self.fill_presets)
        self.preset_button.setMenu(self.preset_menu)
        for widget in (self.play_button, self.speeds, self.stop_button, self.time_label):
            tools.addWidget(widget)
        tools.addStretch(1)
        for widget in (self.add_button, self.delete_button, self.preset_button):
            tools.addWidget(widget)
        column.addLayout(tools)
        self.timeline = Timeline()
        self.timeline.picked.connect(self.pick)
        self.timeline.folded.connect(self.fold)
        self.timeline.changed.connect(self.drag_bar)
        self.timeline.scrubbed.connect(self.show_time)
        self.scroll = scroll = QScrollArea(widgetResizable=True)
        scroll.setWidget(self.timeline)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QHBoxLayout()
        body.addWidget(scroll, 1)
        self.side = QWidget(objectName="group")
        self.side.setFixedWidth(260)
        self.room = QVBoxLayout(self.side)
        self.room.setContentsMargins(4, 0, 0, 0)
        self.form = Form()
        self.room.addWidget(self.form)
        self.room.addStretch(1)
        body.addWidget(self.side)
        column.addLayout(body, 1)
        self.clock, self.started = perf_counter, 0
        self.timer = QTimer(self, interval=16, timerType=Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self.tick)

    # ---- 内容

    @property
    def document(self):
        return self.desk.document

    def wanted(self):
        """画面で選んでいて、Tween がなくても示す部品。空なら、Tween を持つすべてを示す。"""
        return list(self.desk.canvas.chosen)

    def groups(self):
        """示す (部品の ID か None, Tween の一覧)。"""
        wanted, found = self.wanted(), []
        if self.document.kind != "Component" and not wanted:
            found.append((None, self.document.data["tweens"][self.phase]))
        found += [(element["id"], element["tweens"][self.phase]) for _, element in elements(self.document) if not wanted or element["id"] in wanted]
        return [(id, items) for id, items in found if items or wanted]

    def titles(self):
        """「ヒエラルキー」と同じく、名前がなければ ID とする。"""
        return {None: WHOLE} | {element["id"]: element["name"] or element["id"] for _, element in elements(self.document)}

    def subject(self):
        """欄を作り直す目安にする、編集の対象。"""
        return self.document.id

    def source(self, id):
        """出現と消失の Tween。"""
        return composing.tweens_of(self.document, id)

    def target_of_add(self):
        """(追加する部品, 示す名前か、追加できない理由, 追加できるか)。"""
        targets = self.targets()
        if len(targets) > 1:
            return None, "部品を 1 つだけ選んでください", False
        id = targets[0]
        if id is None and self.document.kind == "Component":
            return None, "部品を選んでください", False
        return id, f"{self.titles()[id]} に追加", True

    def targets(self):
        """追加と当てはめの相手。一覧で選んだ部品、画面で選んだ部品、シーン全体の順とする。"""
        return [self.chosen[0]] if self.chosen else self.wanted() or [None]

    def scope(self):
        """再生で動かす (部品の ID, 番号)。何も選んでいなければ None で、すべてとする。"""
        if self.chosen and self.chosen[1] is not None:
            return frozenset([self.chosen])
        ids = [self.chosen[0]] if self.chosen else self.wanted()
        return frozenset((id, number) for id in ids for number in range(len(self.source(id)[self.phase]))) if ids else None

    @property
    def whole(self):
        """再生にかかるミリ秒。"""
        scope = self.scope()
        return max((milliseconds(tween["delay"] + tween["duration"]) for id, items in self.groups() for number, tween in enumerate(items)
                    if scope is None or (id, number) in scope), default=0)

    def refresh(self):
        titles, groups, wanted, subject = self.titles(), self.groups(), self.wanted(), self.subject()
        self.timeline.cancel()
        self.timeline.show_groups(groups, titles, {id for id, items in groups if items and (subject, id) in self.shut})
        if self.seen != (subject, wanted):
            # 画面の選択が変わったら、一覧の選択も合わせる
            self.seen = subject, wanted
            if not wanted:
                self.chosen = None
        keys = [(id, number) for id, number, _ in self.timeline.rows]
        if self.chosen not in keys:
            # 消した項目と、畳んだ項目の代わりに、その部品を選ぶ
            self.chosen = (self.chosen[0], None) if self.chosen and (self.chosen[0], None) in keys else None
        if self.chosen is None and len(wanted) == 1:
            self.chosen = wanted[0], None
        self.timeline.chosen = self.chosen
        item, scope = self.chosen is not None and self.chosen[1] is not None, self.scope()
        self.delete_button.setEnabled(item)
        usable = any(items for _, items in groups) if scope is None else bool(scope)
        phase = PHASES[self.phase]
        name = f"{titles[self.chosen[0]]} の" if self.chosen else ""
        name += TWEENS[self.tween(self.chosen)["property"]] + "だけ、" if item else ""
        self.play_button.setEnabled(usable)
        self.play_button.setToolTip(f"{name}{phase}の動きを、最初から 1 回再生します" if usable else f"{phase}の Tween が、まだありません")
        self.speed = settings.tween_speed()
        self.speeds.setCurrentIndex(self.speeds.findData(self.speed))
        if scope != self.moving:
            # 動かす範囲が変わったら、再生はやめ、時刻を示しているだけなら、その時刻の姿を示し直す
            self.moving = scope
            if self.timer.isActive():
                self.stop()
            elif self.timeline.now is not None:
                self.show_time(self.timeline.now)
        self.stop_button.setEnabled(self.timeline.now is not None)
        self.show_form()

    def tween(self, key):
        return self.source(key[0])[self.phase][key[1]]

    def show_phase(self, phase):
        self.phase, self.chosen = phase, None
        for name, made in self.phases.items():
            made.setChecked(name == phase)
        self.stop()
        self.refresh()

    def pick(self, key):
        """一覧の行を選ぶ。画面の選択は変えない。None なら、選択を外す。"""
        self.chosen = key
        self.refresh()

    def fold(self, id):
        self.shut ^= {(self.subject(), id)}
        self.refresh()

    # ---- 選んだ帯の内容

    def show_form(self):
        tween = self.tween(self.chosen) if self.chosen and self.chosen[1] is not None else None
        name = tween and tween["property"]
        key = self.subject(), self.phase, self.chosen, name
        if key != self.key:
            self.key = key
            old, self.form = self.form, Form()
            if tween:
                self.build_form(name)
            self.room.replaceWidget(old, self.form)
            self.form.show()
            old.hide()
            old.deleteLater()
            attach(self.form)
        if tween:
            self.form.load({field: tween["offset"] if field == "offset" else tween["value"] if field == "value" else tween[field] for field in self.form.fields})

    def build_form(self, name):
        form, enter = self.form, self.phase == "enter"
        side = "始める姿" if enter else "終わりの姿"
        if name == "position":
            form.add("offset", side, Several(("X", "Y"), [0, 0], lambda values: self.set("offset", values), tip="配置した位置からの差です。右と上が正です"))
        elif name == "rotation":
            form.add("offset", side, Real(-36000, 36000, 0, lambda value: self.set("offset", value), 5, "配置した角度からの差です。左回りが正です", "°"))
        elif name == "scale":
            form.add("value", side, Several(("X", "Y"), [1, 1], lambda values: self.set("value", values), 0, 1000, 0.1, "倍率です。1 で、配置した大きさになります"))
        elif name == "opacity":
            form.add("value", side, Real(0, 1, 0, lambda value: self.set("value", value), 0.1, "不透明度です。0 で見えなくなります"))
        else:
            form.add("value", side, Tint("#FFFFFFFF", lambda value: self.set("value", value), "部品に掛ける色です。白で、元の色になります"))
        form.add("delay", "待ち時間", Real(0, 600, 0, lambda value: self.set("delay", value), 0.01, "始めてから、動き出すまでの時間です", " 秒"))
        form.add("duration", "長さ", Real(0, 600, 0, lambda value: self.set("duration", value), 0.01, "動いている時間です", " 秒"))
        eases = self.desk.project.model.schemas["Screen"]["$defs"]["Tween_opacity"]["properties"]["ease"]["enum"]
        form.add("ease", "動き方", Choice([(ease, ease_name(ease)) for ease in eases], "Linear", lambda value: self.set("ease", value), "時間に対する、変わり方です"))

    def items(self, id):
        return copy.deepcopy(self.source(id)[self.phase])

    def store(self, id, items, label, merge=None):
        return self.desk.apply([composing.set_tweens(self.document, id, self.phase, items)], label, merge=merge)

    def set(self, name, value):
        id, number = self.chosen
        items = self.items(id)
        items[number][name] = value
        return self.store(id, items, "Tween を変える", ("tween", self.phase, self.chosen, name))

    def drag_bar(self, key, delay, duration, done):
        if done:
            items = self.items(key[0])
            items[key[1]] |= dict(delay=composing.time(delay), duration=composing.time(duration))
            if not self.store(key[0], items, "Tween の時間を変える"):
                self.refresh()
        else:
            self.time_label.setText(f"待ち {delay:g}　長さ {duration:g}")

    # ---- 追加、削除

    def fill_add(self):
        self.add_menu.clear()
        id, words, usable = self.target_of_add()
        if words:
            self.add_menu.addAction(words).setEnabled(False)
            self.add_menu.addSeparator()
        if not usable:
            return
        used = {tween["property"] for tween in self.source(id)[self.phase]}
        for name, label in TWEENS.items():
            entry = self.add_menu.addAction(label)
            entry.setEnabled(name not in used)
            entry.setToolTip(ADDING[name] if entry.isEnabled() else "すでに追加しています")
            entry.triggered.connect(lambda _, name=name: self.add(id, name))
        attach(self.add_menu)

    def add(self, id, name):
        items = self.items(id)
        items.append(composing.new_tween(name))
        self.chosen = id, len(items) - 1
        self.shut.discard((self.subject(), id))
        done = self.store(id, items, f"Tween を追加する（{TWEENS[name]}）")
        self.show_row(self.chosen)
        return done

    def show_row(self, key):
        """一覧が長いときに、その行が見える所まで動かす。"""
        rows = [(id, number) for id, number, _ in self.timeline.rows]
        if key in rows:
            self.timeline.resize(self.timeline.width(), max(self.timeline.height(), self.timeline.minimumHeight()))
            self.scroll.ensureVisible(0, TOP + rows.index(key) * ROW + ROW // 2, 0, ROW)

    def delete(self):
        if self.chosen and self.chosen[1] is not None:
            id, number = self.chosen
            items = self.items(id)
            del items[number]
            self.chosen = id, None
            self.store(id, items, "Tween を削除する")

    # ---- 登録した Tween

    def fill_presets(self):
        self.preset_menu.clear()
        targets = self.targets()
        id, many = targets[0], len(targets) > 1
        usable = not many and (id is not None or self.document.kind != "Component")
        title = self.titles()[id]
        for name, item in self.desk.project.model.styles.data["tweenPresets"].items():
            entry = self.preset_menu.addAction(f"{name}　{item['name']}" if item["name"] else name)
            entry.setToolTip(f"{title} の出現と消失を、この内容に置き換えます" if usable or many else "部品を選んでください")
            entry.setEnabled(bool(usable or many))
            entry.triggered.connect(lambda _, name=name: self.use_preset(name))
        self.preset_menu.addSeparator()
        entry = self.preset_menu.addAction("今の内容を登録する…")
        found = composing.tweens_of(self.document, id) if usable else None
        entry.setEnabled(bool(found and (found["enter"] or found["exit"])))
        entry.setToolTip(f"{title} の出現と消失に、名前を付けて登録します")
        entry.triggered.connect(lambda _: self.register())
        attach(self.preset_menu)

    def use_preset(self, name):
        targets = self.targets()
        self.desk.apply([composing.apply_preset(self.desk.project.model, self.document, id, name) for id in targets], f"登録した Tween {name} を当てはめる")

    def register(self):
        id = self.targets()[0]
        known = self.desk.project.model.styles.data["tweenPresets"]
        dialog = PresetDialog(self, known, composing.numbered("Tween1" if not id else f"{id[:50]}_Tween", {name.casefold() for name in known}))
        if self.desk.run(dialog):
            name, title = dialog.answer
            self.desk.apply([composing.register_preset(self.document, id, name, title)], f"Tween {name} を登録する")

    # ---- 再生

    def show_time(self, now):
        """途中の姿を示す。now は、ミリ秒。None なら、配置した姿に戻す。"""
        if self.timeline.drag and self.timeline.drag["kind"] == "time":
            self.timer.stop()
        self.timeline.now = now
        self.timeline.update()
        self.time_label.setText("" if now is None else f"{now / 1000:.2f} 秒")
        self.stop_button.setEnabled(now is not None)
        self.play_button.setText("一時停止" if self.timer.isActive() else PLAY)
        self.desk.show_moment(*(None, None) if now is None else ((self.phase, now), self.scope()))

    def play(self):
        if self.timer.isActive():
            self.timer.stop()
            self.show_time(self.timeline.now)
            return
        now = self.timeline.now or 0
        now = 0 if now >= self.whole else now
        self.started = self.clock() - now / 1000 / self.speed
        self.timer.start()
        self.show_time(now)

    def tick(self):
        passed, whole = (self.clock() - self.started) * 1000, self.whole
        if passed >= whole / self.speed + HOLD:
            self.stop()
        else:
            self.show_time(min(round(passed * self.speed), whole))

    def lend_player(self, line):
        """再生のボタンと速さを、line へ移す。None なら、元の場所に戻す。"""
        for index, widget in enumerate((self.play_button, self.speeds)):
            if line is None:
                self.tools.insertWidget(len(self.phases) + index, widget)
            else:
                line.addWidget(widget)
            widget.show()

    def set_speed(self, speed):
        """再生の途中で変えても、今の時刻から続ける。"""
        settings.save(tweenSpeed=speed)
        self.speed = speed
        self.speeds.setCurrentIndex(self.speeds.findData(speed))
        if self.timer.isActive():
            self.started = self.clock() - (self.timeline.now or 0) / 1000 / speed

    def stop(self):
        self.timer.stop()
        if self.timeline.now is not None:
            self.show_time(None)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape and self.timeline.cancel():
            self.time_label.setText("")
        elif event.key() == Qt.Key.Key_Delete:
            # 項目を選んでいないときも受け止め、画面で選んだ部品を消さない
            self.delete()
        else:
            event.ignore()


class AlonePanel(TweenPanel):
    """部品を選ばず、1 組の出現と消失だけを編集する。続くクラスは tweens、subject、titles、store_all を持つ。"""

    def __init__(self, desk):
        super().__init__(desk)
        self.preset_button.hide()
        self.add_button.setToolTip("動かす項目を追加します")

    def wanted(self):
        return [None]

    def groups(self):
        return [(None, self.tweens[self.phase])]

    def scope(self):
        # 全体を選んでいるときは、背後の暗さも含めて動かす
        return super().scope() if self.chosen and self.chosen[1] is not None else None

    def source(self, id):
        return self.tweens

    def target_of_add(self):
        return None, "", True

    def store(self, id, items, label, merge=None):
        return self.store_all({phase: copy.deepcopy(self.tweens[phase]) for phase in ("enter", "exit")} | {self.phase: items}, label, merge)
