"""登場と退場の Tween の編集。documents/05-GuiSpecification.md 第 3.5 節。

部品と項目ごとの帯を、時間の軸に示す。ドラッグの間は仮の姿を示し、放したときに 1 回の操作とする。
"""

import copy
import math
from time import perf_counter

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMenu, QPushButton, QScrollArea, QVBoxLayout, QWidget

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
    """帯の一覧。行は (部品の ID か None, 番号, Tween)。"""

    picked = Signal(object)
    # ((ID, 番号), 待ち時間, 長さ, 決めたか)
    changed = Signal(object, float, float, bool)
    # 見ている時刻（ミリ秒）
    scrubbed = Signal(int)

    def __init__(self):
        super().__init__(mouseTracking=True, focusPolicy=Qt.FocusPolicy.ClickFocus)
        self.rows, self.chosen, self.now, self.drag, self.length = [], None, None, None, 0
        self.titles = {}
        self.setToolTip("帯のドラッグで待ち時間、端のドラッグで長さを変えます。目盛りのドラッグで、途中の姿を確かめられます")

    def show_rows(self, rows, titles):
        self.rows, self.titles = rows, titles
        self.length = max((milliseconds(tween["delay"] + tween["duration"]) for _, _, tween in rows), default=0)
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
            return
        id, number, tween = self.rows[row]
        self.picked.emit((id, number))
        if part:
            self.drag = dict(kind=part, row=row, start=spot.x(), first=(float(tween["delay"]), float(tween["duration"])), span=self.span,
                             value=(float(tween["delay"]), float(tween["duration"])), key=(id, number))

    def mouseMoveEvent(self, event):
        spot = event.position()
        if self.drag is None:
            _, part = self.at(spot) if spot.y() >= TOP else (None, None)
            self.setCursor(Qt.CursorShape.SizeHorCursor if part in ("start", "end") else Qt.CursorShape.SizeAllCursor if part else Qt.CursorShape.ArrowCursor)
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
            if on:
                painter.fillRect(QRectF(0, line.top(), self.width(), ROW), theme.color("checked"))
            painter.setPen(text)
            words = painter.fontMetrics().elidedText(f"{self.titles.get(id, id)}：{TWEENS[tween['property']]}", Qt.TextElideMode.ElideRight, NAMES - 14)
            painter.drawText(line.adjusted(6, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, words)
            bar = self.bar(row)
            painter.fillRect(bar, theme.color("chosen") if on else theme.color("accent"))
            painter.setPen(QColor("#10161E" if theme.current == theme.DARK else "#FFFFFF"))
            painter.drawText(bar, Qt.AlignmentFlag.AlignCenter, f"{(self.drag['value'][1] if self.drag and self.drag.get('row') == row else float(tween['duration'])):g}" if bar.width() > 34 else "")
        if not self.rows:
            painter.setPen(weak)
            painter.drawText(QRectF(0, TOP, self.width(), ROW * 2), Qt.AlignmentFlag.AlignCenter, "まだありません。「追加」で、選んだ部品かシーン全体に追加できます")
        if self.now is not None:
            x = self.x(self.now / 1000)
            painter.setPen(QPen(QColor("#E5484D"), 1.5))
            painter.drawLine(QPointF(x, 0), QPointF(x, self.height()))


class TweenPanel(QWidget):
    """desk は、編集を受け付けるシーン編集の画面。"""

    def __init__(self, desk):
        super().__init__(objectName="panel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.desk, self.phase, self.chosen, self.key = desk, "enter", None, None
        column = QVBoxLayout(self)
        column.setContentsMargins(6, 4, 6, 4)
        tools = QHBoxLayout()
        self.phases = {}
        for phase, label in PHASES.items():
            made = QPushButton(label, checkable=True, checked=phase == "enter", toolTip=f"{label}の Tween を編集します")
            made.clicked.connect(lambda _, phase=phase: self.show_phase(phase))
            self.phases[phase] = made
            tools.addWidget(made)
        self.play_button = button(PLAY, "動きを、最初から 1 回再生します", self.play)
        self.play_button.setObjectName("primary")
        self.play_button.setMinimumWidth(96)
        self.stop_button = button("配置に戻す", "再生と、時刻の表示をやめ、配置した姿に戻します", self.stop)
        self.time_label = QLabel("")
        self.time_label.setMinimumWidth(80)
        self.add_button = QPushButton("追加", toolTip="選んだ部品に、動かす項目を追加します。何も選んでいなければ、シーン全体に追加します")
        self.add_menu = QMenu(self)
        self.add_menu.aboutToShow.connect(self.fill_add)
        self.add_button.setMenu(self.add_menu)
        self.delete_button = button("削除", "選んだ帯を削除します", self.delete)
        self.preset_button = QPushButton("登録した Tween", toolTip="登録した組み合わせを当てはめるか、今の内容を登録します")
        self.preset_menu = QMenu(self)
        self.preset_menu.aboutToShow.connect(self.fill_presets)
        self.preset_button.setMenu(self.preset_menu)
        for widget in (self.play_button, self.stop_button, self.time_label):
            tools.addWidget(widget)
        tools.addStretch(1)
        for widget in (self.add_button, self.delete_button, self.preset_button):
            tools.addWidget(widget)
        column.addLayout(tools)
        self.timeline = Timeline()
        self.timeline.picked.connect(self.pick)
        self.timeline.changed.connect(self.drag_bar)
        self.timeline.scrubbed.connect(self.show_time)
        scroll = QScrollArea(widgetResizable=True)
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

    def rows(self):
        found = []
        if self.document.kind != "Component":
            found += [(None, index, tween) for index, tween in enumerate(self.document.data["tweens"][self.phase])]
        for _, element in elements(self.document):
            found += [(element["id"], index, tween) for index, tween in enumerate(element["tweens"][self.phase])]
        return found

    def titles(self):
        return {None: WHOLE} | {element["id"]: element["id"] for _, element in elements(self.document)}

    def subject(self):
        """欄を作り直す目安にする、編集の対象。"""
        return self.document.id

    def source(self, id):
        """登場と退場の Tween。"""
        return composing.tweens_of(self.document, id)

    def focus_on(self, id):
        """帯を選んだときに、その部品も選ぶ。"""
        self.desk.canvas.choose([] if id is None else [id])

    def target_of_add(self):
        """(追加する部品, 示す名前か、追加できない理由, 追加できるか)。"""
        chosen = self.desk.canvas.chosen
        if len(chosen) > 1:
            return None, "部品を 1 つだけ選んでください", False
        id = chosen[0] if chosen else None
        if id is None and self.document.kind == "Component":
            return None, "部品を選んでください", False
        return id, f"{id or WHOLE} に追加", True

    def refresh(self):
        titles, rows = self.titles(), self.rows()
        self.timeline.cancel()
        self.timeline.show_rows(rows, titles)
        if self.chosen not in [(id, number) for id, number, _ in rows]:
            self.chosen = None
        self.timeline.chosen = self.chosen
        self.delete_button.setEnabled(self.chosen is not None)
        self.play_button.setEnabled(bool(rows))
        self.play_button.setToolTip(f"{PHASES[self.phase]}の動きを、最初から 1 回再生します" if rows else f"{PHASES[self.phase]}の Tween が、まだありません")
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
        self.chosen = self.timeline.chosen = key
        self.focus_on(key[0])
        self.delete_button.setEnabled(True)
        self.show_form()
        self.timeline.update()

    # ---- 選んだ帯の内容

    def show_form(self):
        tween = self.chosen and self.tween(self.chosen)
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
        return self.store(id, items, f"Tween を追加する（{TWEENS[name]}）")

    def delete(self):
        if self.chosen:
            id, number = self.chosen
            items = self.items(id)
            del items[number]
            self.chosen = None
            self.store(id, items, "Tween を削除する")

    # ---- 登録した Tween

    def target(self):
        """当てはめる部品。何も選んでいなければ、シーン全体とする。"""
        chosen = self.desk.canvas.chosen
        return chosen[0] if chosen else None

    def fill_presets(self):
        self.preset_menu.clear()
        id, many = self.target(), self.desk.canvas.chosen
        usable = len(many) == 1 or not many and self.document.kind != "Component"
        for name, item in self.desk.project.model.styles.data["tweenPresets"].items():
            entry = self.preset_menu.addAction(f"{name}　{item['name']}" if item["name"] else name)
            entry.setToolTip(f"{id or WHOLE} の登場と退場を、この内容に置き換えます" if usable or many else "部品を選んでください")
            entry.setEnabled(bool(usable or many))
            entry.triggered.connect(lambda _, name=name: self.use_preset(name))
        self.preset_menu.addSeparator()
        entry = self.preset_menu.addAction("今の内容を登録する…")
        found = composing.tweens_of(self.document, id) if usable else None
        entry.setEnabled(bool(found and (found["enter"] or found["exit"])))
        entry.setToolTip(f"{id or WHOLE} の登場と退場に、名前を付けて登録します")
        entry.triggered.connect(lambda _: self.register())
        attach(self.preset_menu)

    def use_preset(self, name):
        targets = self.desk.canvas.chosen or [None]
        self.desk.apply([composing.apply_preset(self.desk.project.model, self.document, id, name) for id in targets], f"登録した Tween {name} を当てはめる")

    def register(self):
        id = self.target()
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
        self.desk.show_moment(None if now is None else (self.phase, now))

    def play(self):
        if self.timer.isActive():
            self.timer.stop()
            self.show_time(self.timeline.now)
            return
        whole = self.timeline.length
        now = self.timeline.now or 0
        now = 0 if now >= whole else now
        self.started = self.clock() - now / 1000
        self.timer.start()
        self.show_time(now)

    def tick(self):
        now = round((self.clock() - self.started) * 1000)
        if now >= self.timeline.length + HOLD:
            self.stop()
        else:
            self.show_time(min(now, self.timeline.length))

    def stop(self):
        self.timer.stop()
        if self.timeline.now is not None:
            self.show_time(None)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape and self.timeline.cancel():
            self.time_label.setText("")
        elif event.key() == Qt.Key.Key_Delete and self.chosen:
            self.delete()
        else:
            event.ignore()


class AlonePanel(TweenPanel):
    """部品を選ばず、1 組の登場と退場だけを編集する。続くクラスは tweens、subject、titles、store_all を持つ。"""

    def __init__(self, desk):
        super().__init__(desk)
        self.preset_button.hide()
        self.add_button.setToolTip("動かす項目を追加します")

    def rows(self):
        return [(None, index, tween) for index, tween in enumerate(self.tweens[self.phase])]

    def source(self, id):
        return self.tweens

    def focus_on(self, id):
        pass

    def target_of_add(self):
        return None, "", True

    def store(self, id, items, label, merge=None):
        return self.store_all({phase: copy.deepcopy(self.tweens[phase]) for phase in ("enter", "exit")} | {self.phase: items}, label, merge)
