"""プレビューのウィンドウ。documents/05-GuiSpecification.md 第 4 章。"""

from time import monotonic

from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMessageBox, QPushButton, QScrollArea, QSplitter, QVBoxLayout, QWidget)

from ..adapters import settings, sounds
from ..application import queries, rendering, simulating, stating, tabling, viewing
from ..core import guiding, states
from ..core.player import MOUSE, SCROLLS, TOUCH
from ..core.problem import Problem
from ..core.structure import FAILED
from . import theme
from .gamepad import Gamepad
from .guide_view import PADS
from .playing import Playback
from .preview_audio import QtAudio
from .preview_canvas import PreviewCanvas
from .rooms import Rooms
from .tips import attach
from .widgets import LABELS, Number, panel, plain, scene_label

ROLE = Qt.ItemDataRole.UserRole
ZOOMS = {0: "全体", 1: "1 倍", 2: "2 倍", 3: "3 倍", 4: "4 倍"}
MODE_NAMES = dict(MousePointer="マウス", KeyboardConsole="キーボード", GamepadConsole="ゲームパッド", GamepadPointer="ゲームパッド（ポインター）", Touch="タッチ")
NARROW = "表示領域に収まりません。ウィンドウを広げると選べます"
# 1 回に進める時間の上限（秒）。ウィンドウの移動などで止まった間の分を、まとめて進めない
LEAP = 0.1
LOGS = 500
SHOWN = ("screen", "layout", "dialog", "result", "slot", "text", "asset", "name", "state", "selection")


class PreviewWindow(QWidget):
    """渡されたプロジェクトの内容を再生する。clock と pad は、試験で差し替える。"""

    # 編集画面で選んでほしい場所（シーンの ID、きっかけの ID）
    located = Signal(str, str)

    def __init__(self, parent=None, *, audio=QtAudio, clock=monotonic, pad=None):
        super().__init__(parent, Qt.WindowType.Window)
        self.clock, self.pad = clock, pad or Gamepad()
        self.audio = audio(self)
        self.audio.failed.connect(self._audio_failed)
        self.project = self.playback = self.newer = None
        # 選んだ確認用データの ID。None なら既定のもの、空文字なら使わない
        self.trial = None
        self.answers, self.buttons, self.memos = {}, set(), {}
        self.paused, self.last, self.rest, self.size_wanted = False, 0.0, 0.0, None
        self.logged, self.waiting, self.state, self.problem = 0, [], None, ""
        # 進まなくなったことを示すダイアログ、示した理由、調べたときの状態
        self.box = self.halt = self.seen = None
        self.setWindowTitle("プレビュー　SceneFlowMaster")
        self.resize(1280, 800)
        self.canvas = PreviewCanvas()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 8)
        layout.addLayout(self._build_starts())
        layout.addLayout(self._build_controls())
        self.notice = QWidget(objectName="bar")
        line = QHBoxLayout(self.notice)
        line.setContentsMargins(4, 0, 4, 0)
        line.addWidget(QLabel("制作データが変わりました。最初から再生し直しますか？", objectName="warning"), 1)
        for text, tip, action in (("再生し直す", "新しい内容で、最初から再生します", self.accept_newer),
                                  ("このまま続ける", "変わる前の内容のまま、再生を続けます", self.refuse_newer)):
            line.addWidget(self._button(text, tip, action))
        self.notice.hide()
        layout.addWidget(self.notice)
        self.split = QSplitter(childrenCollapsible=False)
        self.split.addWidget(self.canvas)
        self.split.addWidget(self._build_side())
        self.split.setStretchFactor(0, 1)
        Rooms(self.split, "preview", (930, 330), 0)
        layout.addWidget(self.split, 1)
        self.warning = plain(objectName="warning")
        self.warning.hide()
        layout.addWidget(self.warning)
        canvas = self.canvas
        for signal, action in ((canvas.moved, self._moved), (canvas.pressed, self._pressed), (canvas.released, self._released), (canvas.canceled, self._canceled),
                               (canvas.wheeled, self._wheeled), (canvas.key_pressed, lambda name: self._device("keys", name, True)),
                               (canvas.key_released, lambda name: self._device("keys", name, False)), (canvas.resized, self._fit),
                               (canvas.typed, self._typed), (canvas.decided, self._decided)):
            signal.connect(action)
        self.timer = QTimer(self, interval=15)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self.tick)
        attach(self)

    # ---- 組み立て

    @staticmethod
    def _button(text, tip, action):
        # 押しても、キーボードの操作の対象を仮想画面から移さない
        button = QPushButton(text, toolTip=tip, focusPolicy=Qt.FocusPolicy.NoFocus)
        button.clicked.connect(lambda: action())
        return button

    @staticmethod
    def _check(text, tip, on, action):
        box = QCheckBox(text, toolTip=tip, checked=on, focusPolicy=Qt.FocusPolicy.NoFocus)
        box.toggled.connect(action)
        return box

    def _combo(self, tip, action):
        box = QComboBox(toolTip=tip, focusPolicy=Qt.FocusPolicy.ClickFocus)

        def chosen(_):
            action()
            self.canvas.setFocus()
        box.activated.connect(chosen)
        return box

    def _build_starts(self):
        line = QHBoxLayout()
        self.starts = self._combo("このシーンから再生を始めます", self._scene_chosen)
        self.from_state = self._combo("このステートから再生を始めます", self._state_chosen)
        self.from_caller = self._combo("「前のステートに戻る」で戻る先です。遷移元の表示を残すステートでは、その表示を背後に残します", self.restart)
        self.from_state_label, self.from_caller_label = QLabel("ステート"), QLabel("遷移元")
        self.behind = self._combo("レイアウト、ダイアログ、トーストから始めるときに、背後に表示するスクリーンです", self.restart)
        self.behind_label = QLabel("背後のスクリーン")
        for widget in (QLabel("始めるシーン"), self.starts, self.from_state_label, self.from_state, self.from_caller_label, self.from_caller, self.behind_label, self.behind):
            line.addWidget(widget)
        line.addStretch(1)
        self.room_label = QLabel("画面の広さ")
        self.width_box, self.height_box = Number(1, rendering.MOST, 1), Number(1, rendering.MOST, 1)
        for box, side in ((self.width_box, "幅"), (self.height_box, "高さ")):
            box.setToolTip(f"仮想画面の{side}です。制作データは変わりません")
            box.valueChanged.connect(self._size_changed)
            box.editingFinished.connect(self.canvas.setFocus)
        self.match = self._check("ウィンドウに合わせる", "仮想画面の広さを、このウィンドウの大きさに合わせて変えます", False, self._match_changed)
        self.room = (self.room_label, self.width_box, QLabel("×"), self.height_box, self.match)
        for widget in self.room:
            line.addWidget(widget)
        return line

    def _build_controls(self):
        line = QHBoxLayout()
        self.trials = self._combo("確認用データです。お金が少ないときや、品がないときなどの内容で、最初から再生します", self._trial_chosen)
        self.trials_label = QLabel("確認用データ")
        self.play_button = self._button("一時停止", "再生を止めるか、続けます。止めている間は、動きの途中を確かめられます", self.toggle)
        line.addWidget(self.play_button)
        line.addWidget(self._button("最初から", "始めるシーンから、再生し直します", self.restart))
        line.addSpacing(12)
        line.addWidget(self.trials_label)
        line.addWidget(self.trials)
        line.addSpacing(12)
        line.addWidget(QLabel("表示"))
        self.zooms = self._combo("仮想画面の大きさです。「全体」は、縦横比を保って、できるだけ大きく示します", self._choose_zoom)
        for value, label in ZOOMS.items():
            self.zooms.addItem(label, value)
        self.zoom = settings.zoom()
        line.addWidget(self.zooms)
        line.addWidget(QLabel("速さ"))
        self.speeds = self._combo("時間の進む速さです。音の高さは変わりません", self._choose_speed)
        for value in settings.SPEEDS:
            self.speeds.addItem(f"{value} 倍", value)
        self.speed = settings.speed()
        self.speeds.setCurrentIndex(self.speeds.findData(self.speed))
        line.addWidget(self.speeds)
        line.addSpacing(12)
        self.sound = self._check("音", "BGM と SE を鳴らします", settings.sound(), self._sound_changed)
        self.touch = self._check("タッチで操作", "マウスを、タッチの代わりにします。押していない間は、部品に重ねても反応しません", False, self._touch_changed)
        line.addWidget(self.sound)
        line.addWidget(self.touch)
        line.addStretch(1)
        line.addWidget(QLabel("図柄"))
        self.pads = self._combo("ゲームパッドの種類です。入力ガイドの図柄と、Switch での決定とキャンセルの入れ替えに使います。「自動」は、種類が分からないため、Xbox とします", self._choose_pad)
        for value, label in ((None, "自動"), *PADS.items()):
            self.pads.addItem(label, value)
        self.pads.setCurrentIndex(max(0, self.pads.findData(settings.gamepad(PADS))))
        line.addWidget(self.pads)
        self.pad_label = QLabel()
        line.addWidget(self.pad_label)
        return line

    def _build_side(self):
        side = QWidget()
        column = QVBoxLayout(side)
        column.setContentsMargins(0, 0, 4, 0)
        self.question_box, box = panel("分岐の選択")
        self.question_text = plain()
        box.addWidget(self.question_text)
        self.question_buttons = QVBoxLayout()
        box.addLayout(self.question_buttons)
        self.same = self._check("同じ分岐では、前と同じ行き先を選ぶ", "一度選んだ分岐で、次から自動で同じ行き先へ進みます。ランタイムの処理の結果も、同じように選びます", settings.same_branch(), self._same_changed)
        box.addWidget(self.same)
        column.addWidget(self.question_box)
        self.runtime_box, box = panel("ランタイムの処理")
        self.call_text = plain()
        box.addWidget(self.call_text)
        self.call_button = self._button("完了したことにする", "待っている処理を完了し、続きの動作へ進みます", self._finish_call)
        box.addWidget(self.call_button)
        self.manual = self._check("処理の完了を、手動で知らせる", "切ると、処理はすぐに終わったものとして進みます", settings.manual_calls(), self._manual_changed)
        box.addWidget(self.manual)
        line = QHBoxLayout()
        self.events = self._combo("ランタイムから知らせる出来事です", lambda: None)
        self.event_button = self._button("発生させる", "選んだ出来事を、表示中のシーンに知らせます", self._happen)
        line.addWidget(self.events, 1)
        line.addWidget(self.event_button)
        box.addLayout(line)
        column.addWidget(self.runtime_box)
        shown, box = panel("今の状態")
        self.fields = {}
        for name in ("スクリーン", "レイアウト", "ダイアログ", "ステート", "遷移元", "選んだ番号", "選んだもの", "トースト", "履歴", "カーソル", "入力モード", "BGM", "時間"):
            line = QHBoxLayout()
            title, value = QLabel(name, objectName="weak"), plain()
            title.setFixedWidth(76)
            title.setAlignment(Qt.AlignmentFlag.AlignTop)
            line.addWidget(title)
            line.addWidget(value, 1)
            box.addLayout(line)
            self.fields[name] = value
        column.addWidget(shown)
        logs, box = panel("実行した動作（新しい順）")
        self.logs = QListWidget(focusPolicy=Qt.FocusPolicy.NoFocus, toolTip="押すと、その動作のあるシーンを、主画面で選びます")
        self.logs.setMinimumHeight(140)
        self.logs.itemClicked.connect(lambda item: self.located.emit(*item.data(ROLE)))
        box.addWidget(self.logs)
        column.addWidget(logs, 1)
        area = QScrollArea(widgetResizable=True, frameShape=QScrollArea.Shape.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        area.setWidget(side)
        area.setMinimumWidth(300)
        return area

    # ---- 内容

    def load(self, project, scene=None, state=None, caller=None):
        """project の内容を、最初から再生する。scene を省くと、選んであるシーンとステートか、開始スクリーンから始める。"""
        self.newer = None
        self.notice.hide()
        if scene is None:
            state, caller = self.from_state.currentData(), self.from_caller.currentData()
        scene = scene or self.starts.currentData()
        if self.project is None or project.root != self.project.root:
            self.answers, self.size_wanted, self.trial = {}, None, None
            self.touch.setChecked(False)
        behind = self.behind.currentData()
        self.project, model = project, project.model
        self.canvas.families = {}
        first = model.project.data["startScreen"]
        documents = sorted(model.scenes.values(), key=lambda item: (item.id != first, list(LABELS).index(item.kind), item.id))
        self.starts.clear()
        self.behind.clear()
        for document in documents:
            self.starts.addItem(f"{LABELS[document.kind]}: {scene_label(document)}", document.id)
            if document.kind == "Screen":
                self.behind.addItem(scene_label(document), document.id)
        self.starts.setCurrentIndex(max(0, self.starts.findData(scene)))
        self.behind.setCurrentIndex(max(0, self.behind.findData(behind)))
        self.fill_states(state, caller)
        self.fill_trials()
        names = viewing.events(model)
        self.events.clear()
        for name, memo in names.items():
            self.events.addItem(name, name)
            self.events.setItemData(self.events.count() - 1, memo or None, Qt.ItemDataRole.ToolTipRole)
        self.events.setEnabled(bool(names))
        self.event_button.setEnabled(bool(names))
        self.event_button.setToolTip("選んだ出来事を、表示中のシーンに知らせます" if names else "RuntimeEvent を使うシーンがありません")
        self.memos = viewing.calls(model)
        resolution = model.project.data["resolution"]
        variable = resolution["mode"] == "Variable"
        for widget in self.room:
            widget.setVisible(variable)
        if not variable:
            self.match.setChecked(False)
        low = resolution.get("minSize", (1, 1))
        for box, least, value in zip((self.width_box, self.height_box), low, self.size_wanted or resolution["size"]):
            box.blockSignals(True)
            box.setMinimum(least)
            box.setValue(value)
            box.blockSignals(False)
        assets = model.assets.data["assets"].values()
        self.audio.load([sounds.place(project, item["path"]) for item in assets if item["kind"] == "Se"])
        self.restart()

    def fill_trials(self):
        """確認用データを並べる。選んだものがなければ、既定のものとする。"""
        tests, first = self.project.model.tests, self.project.model.project.data["testData"]
        if self.trial and self.trial not in tests:
            self.trial = None
        self.trials.clear()
        for id, text in (("", "使わない"), *((id, f"{id}　{item.data['name']}" if item.data["name"] else id) for id, item in sorted(tests.items()))):
            self.trials.addItem(text + ("（既定）" if id == (first or "") else ""), id)
        self.trials.setCurrentIndex(max(0, self.trials.findData((first or "") if self.trial is None else self.trial)))
        for widget in (self.trials_label, self.trials):
            widget.setVisible(bool(tests))

    def _trial_chosen(self):
        self.trial = self.trials.currentData()
        self.restart()

    def fill_states(self, state=None, caller=None):
        """始めるシーンのステートを並べる。state を省くと、最初のステートを選ぶ。"""
        document = self.project.model.scenes.get(self.starts.currentData())
        names = states.names(document) if document is not None else []
        self.from_state.clear()
        for id in names:
            self.from_state.addItem(stating.word(document, id), id)
        for widget in (self.from_state_label, self.from_state):
            widget.setVisible(bool(names))
        if names:
            self.from_state.setCurrentIndex(max(0, self.from_state.findData(state if state in names else states.machine(document)["initial"])))
        self.fill_callers(caller)

    def fill_callers(self, caller=None):
        """選んだステートの遷移元を並べる。表示を残すステートでは、初めから 1 つを選ぶ。"""
        model, state = self.project.model, self.from_state.currentData()
        self.from_caller.clear()
        if state:
            document = model.scenes[self.starts.currentData()]
            keeping = states.find(document, state)["keepCaller"]
            known, found = stating.callers(model, document, state)
            if known or keeping:
                for id in ([] if known and keeping else [None]) + found:
                    self.from_caller.addItem(stating.word(document, id) if id else "なし", id)
                self.from_caller.setCurrentIndex(max(0, self.from_caller.findData(caller)))
        for widget in (self.from_caller_label, self.from_caller):
            widget.setVisible(self.from_caller.count() > 0)

    def _scene_chosen(self):
        if self.project:
            self.fill_states()
        self.restart()

    def _state_chosen(self):
        if self.project:
            self.fill_callers()
        self.restart()

    def offer(self, project):
        """制作データが変わった。最初から再生し直すかを尋ねる。"""
        if self.playback is None or self.playback.error or not project.model.scenes:
            self.load(project)
            return
        self.newer = project
        self.notice.show()

    def accept_newer(self):
        self.load(self.newer)

    def refuse_newer(self):
        self.newer = None
        self.notice.hide()

    def restart(self):
        """始めるシーンから再生する。"""
        if self.newer:
            self.load(self.newer)
            return
        if self.project is None:
            return
        self._close_box()
        self.halt = self.seen = None
        self.audio.stop()
        self.canvas.edit(None)
        self.logs.clear()
        self.logged, self.waiting, self.state, self.buttons, self.problem = 0, [], None, set(), ""
        scene = self.starts.currentData()
        document = self.project.model.scenes.get(scene)
        alone = document is None or document.kind == "Screen"
        self.behind.setVisible(not alone)
        self.behind_label.setVisible(not alone)
        self.canvas.area = self._area()
        self.playback = Playback(queries.using(self.project, self.trials.currentData()), self.canvas.area, self.audio, scene, None if alone else self.behind.currentData(),
                                 same_branch=self.same.isChecked(), manual_calls=self.manual.isChecked(), answers=self.answers,
                                 state=self.from_state.currentData(), caller=self.from_caller.currentData())
        self.playback.player.pad = self.pads.currentData() or "Xbox"
        self.canvas.smooth = self.playback.painter.smooth
        self.paused, self.last, self.rest = False, self.clock(), 0.0
        self._fit()
        self.canvas.setFocus()
        self.timer.start()
        self.show_now(True)

    # ---- 時間

    def tick(self):
        """実際に過ぎた時間だけ進め、変わっていれば描く。"""
        now = self.clock()
        passed, self.last = min(LEAP, max(0.0, now - self.last)), now
        if self.playback is None or not self.playback.running:
            self.show_now()
            return
        self._read_pad()
        if not self.paused:
            self.rest += passed * self.speed * 1000
            amount = int(self.rest)
            self.rest -= amount
            self.playback.advance(amount)
        self.show_now()

    def toggle(self):
        """一時停止するか、続ける。終わっていれば、最初から再生する。"""
        if self.playback is None or not self.playback.running:
            self.restart()
            return
        self.paused = not self.paused
        self.audio.set_paused(self.paused)
        # 止めている間に離したことは伝わらないため、押しているものをすべてやめる
        self.canvas.keys.clear()
        self.playback.player.held = self.playback.player.pressed = None
        self.last = self.clock()
        self.show_now(True)

    def _choose_pad(self):
        settings.save(previewGamepad=self.pads.currentData())
        if self.playback:
            # 押しているボタンの割り当てが変わるため、押し直してもらう
            player = self.playback.player
            player.pad, player.held = self.pads.currentData() or "Xbox", None
            self.show_now(True)

    # ---- 操作

    @property
    def usable(self):
        return self.playback is not None and self.playback.running and not self.paused

    def _run(self, action, *args):
        if self.usable:
            self.playback.run(action, *args)
            self.show_now()

    def _moved(self, point):
        if self.usable and (not self.touch.isChecked() or self.playback.player.pressed):
            self.playback.run(self.playback.player.pointer_move, point)

    def _pressed(self, point):
        if self.usable:
            if not self.touch.isChecked():
                self.playback.run(self.playback.player.pointer_move, point)
            self._run(self.playback.player.pointer_down, point, self.touch.isChecked())

    def _released(self, point):
        if self.usable:
            self._run(self.playback.player.pointer_up, point)

    def _canceled(self):
        """マウスの右ボタン。"""
        if not self.touch.isChecked():
            self._run(self.playback.player.press, "Cancel", "Mouse") if self.usable else None
            self._run(self.playback.player.release, "Cancel") if self.usable else None

    def _wheeled(self, point, x, y):
        if self.usable and self.playback.run(self.playback.player.wheel, point, x, y) == "Unused" and y and not x:
            # 横にだけ動く部品は、縦のホイールで動かす
            self.playback.run(self.playback.player.wheel, point, y, 0.0)

    def _device(self, kind, name, down):
        """キーかボタンを、割り当てた論理的な入力として伝える。"""
        if not self.usable:
            return
        player = self.playback.player
        names = [input for input, item in player.project["inputs"].items()
                 if name in (item["keys"] if kind == "keys" else guiding.buttons(player.project, input, player.pad))]
        if down and len(names) > 1:
            # 肩ボタンは、汎用ダイアログの文を送る入力と、タブを替える入力の両方に割り当たっている
            asking = bool(player.top and player.top.common)
            names = [input for input in names if (input in SCROLLS) == asking] or names
        for input in names:
            if down:
                self._run(player.press, input, "Keyboard" if kind == "keys" else "Gamepad")
            else:
                self._run(player.release, input)

    def _read_pad(self):
        """操作の対象のウィンドウである間だけ、ゲームパッドを読む。"""
        now = self.pad.read() if self.isActiveWindow() else set()
        before, self.buttons = self.buttons, now
        for name in sorted(before - now):
            self._device("buttons", name, False)
        for name in sorted(now - before):
            self._device("buttons", name, True)
        sticks = self.pad.sticks if self.isActiveWindow() else ((0.0, 0.0), (0.0, 0.0))
        if self.usable and sticks != self.playback.player.sticks:
            self._run(self.playback.player.tilt, *sticks)

    def _typed(self, text):
        if self.usable and self.playback.player.editing:
            player = self.playback.player
            shown, key = player.editing
            try:
                player.set_value(shown.id, key, text)
            except Problem:
                pass  # 「-」だけのような、数値になる前の途中の内容。値は変えない
            self.playback.run(lambda: None)

    def _decided(self, name):
        if self.usable:
            self._run(self.playback.player.press, name)
            self._run(self.playback.player.release, name)

    # ---- 分岐と、ランタイムの処理

    def _choose(self, name):
        if self.usable:
            self.playback.choose(name)
            self.show_now()

    def _finish_call(self):
        if self.usable:
            self._run(self.playback.player.finish_call)

    def _happen(self):
        if self.usable:
            self._run(self.playback.player.runtime_event, self.events.currentData())

    def _same_changed(self, on):
        settings.save(previewSameBranch=on)
        if self.playback:
            self.playback.set_same_branch(on)

    def _manual_changed(self, on):
        settings.save(previewManualCalls=on)
        if self.playback and self.playback.player:
            self.playback.set_manual_calls(on)

    # ---- 設定

    def _choose_speed(self):
        self.speed = self.speeds.currentData()
        settings.save(previewSpeed=self.speed)

    def _sound_changed(self, on):
        settings.save(previewSound=on)
        self.audio.set_muted(not on)

    def _touch_changed(self, on):
        if self.usable:
            self.playback.run(self.playback.player.pointer_move, None)

    def _audio_failed(self, text):
        self.problem = f"音を鳴らせません。{text}"

    # ---- 大きさ

    def _area(self):
        """仮想画面の広さ。「ウィンドウに合わせる」なら、表示領域から決める。"""
        resolution = self.project.model.project.data["resolution"]
        if resolution["mode"] == "Fixed":
            return tuple(resolution["size"])
        if not self.match.isChecked():
            return self.width_box.value(), self.height_box.value()
        scale = max(1, min(self.zoom, self.canvas.largest_zoom(self._least())))
        return tuple(min(rendering.MOST, max(least, room // scale)) for room, least in zip(self.canvas.room(), self._least()))

    def _least(self):
        return tuple(self.project.model.project.data["resolution"].get("minSize", (1, 1)))

    def _size_changed(self):
        self.size_wanted = [self.width_box.value(), self.height_box.value()]
        self._fit()

    def _match_changed(self, on):
        self.width_box.setEnabled(not on)
        self.height_box.setEnabled(not on)
        if self.project:
            self._fit()

    def _choose_zoom(self):
        self.zoom = self.zooms.currentData()
        settings.save(previewZoom=self.zoom)
        self._fit()

    def _fit(self):
        """広さと倍率を、表示領域に合わせる。選んだ倍率が収まらない間は、収まる最大の倍率で示す。"""
        if self.project is None:
            return
        area = self._area()
        if area != self.canvas.area or self.playback and self.playback.player and self.playback.player.area != area:
            self.canvas.area = area
            if self.playback and self.playback.player:
                self.playback.player.area = area
        if self.match.isChecked():
            for box, value in zip((self.width_box, self.height_box), area):
                box.blockSignals(True)
                box.setValue(value)
                box.blockSignals(False)
        largest = self.canvas.largest_zoom(self._least() if self.match.isChecked() else None)
        for index, value in enumerate(ZOOMS):
            self.zooms.model().item(index).setEnabled(value <= largest)
            self.zooms.setItemData(index, None if value <= largest else NARROW, Qt.ItemDataRole.ToolTipRole)
        self.canvas.zoom = min(self.zoom, largest)
        self.zooms.setCurrentIndex(self.zooms.findData(self.canvas.zoom))
        self.show_now(True)
        self.canvas.update()

    # ---- 表示

    def show_now(self, force=False):
        """画面と、右の表示を、今の状態にする。"""
        playback = self.playback
        if playback is None:
            return
        if playback.draw() or force:
            self.canvas.show_frame(playback.compositor.frame)
        player = playback.player
        self.canvas.show_message("再生を止めました" if playback.error else "終了しました（Quit）" if player and player.ended
                                 else "一時停止中" if self.paused else "")
        self._show_editor()
        self._show_state(force)
        self._show_halt()

    def _show_halt(self):
        """これ以上進まなくなったら、理由を示し、停止するかを尋ねる。同じ所では、1 回だけ示す。"""
        player, error = self.playback.player, self.playback.error
        if error:
            found = "Error", error
        elif self.paused or player is None:
            return
        else:
            # 部品をすべて調べるため、状態が変わったときだけ行う
            seen = player.idle, player.operable, len(player.log), self.state
            if seen == self.seen:
                return
            self.seen, found = seen, player.halted()
        if found == self.halt:
            return
        self._close_box()
        self.halt = found
        if found:
            self._open_box(*self._reason(*found))

    def _reason(self, kind, mark):
        """(進めない理由, 続ける方法)。"""
        match kind:
            case "Branch":
                return f"分岐の行き先（{'、'.join(mark.names)}）が選ばれるのを待っています。実際のゲームでは、プログラムが決めます。", \
                    "続けるには、右の「分岐の選択」で、行き先を選んでください。"
            case "Result":
                return f"ランタイムの処理「{mark.call}」の結果（{'、'.join(mark.names)}）が選ばれるのを待っています。実際のゲームでは、プログラムが決めます。", \
                    "続けるには、右の「分岐の選択」で、結果を選んでください。"
            case "RuntimeCall":
                return f"ランタイムの処理「{mark[0]}」が終わるのを待っています。", "続けるには、右の「ランタイムの処理」で、「完了したことにする」を押してください。"
            case "RuntimeEvent":
                return "ランタイムからの知らせを待っています。画面の操作では進みません。", "続けるには、右の「ランタイムの処理」で、出来事を選んで発生させてください。"
            case "Error":
                return f"制作データに誤りがあるため、再生を止めました。\n{mark}", ""
        return "この画面には、先へ進む動作がありません。ボタンなどの動作が、まだ決まっていない可能性があります。", ""

    def _open_box(self, reason, way):
        """右の欄を操作できるように、ほかの操作を止めずに示す。"""
        box = self.box = QMessageBox(self)
        box.setWindowTitle("これ以上進めません")
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(f"これ以上進めません。\n{reason}")
        box.setInformativeText("\n\n".join(filter(None, (way, "プレビューを停止しますか？"))))
        stop = box.addButton("停止する", QMessageBox.ButtonRole.AcceptRole)
        stop.setToolTip("プレビューを終え、ウィンドウを閉じます")
        keep = box.addButton("キャンセル", QMessageBox.ButtonRole.RejectRole)
        keep.setToolTip("このダイアログを閉じ、今の画面を残します")
        box.setDefaultButton(keep)
        box.setEscapeButton(keep)
        box.setModal(False)
        attach(box)

        def decided(_):
            stopped = box.clickedButton() is stop
            self._close_box()
            if stopped:
                self.close()
        box.finished.connect(decided)
        box.show()

    def _close_box(self):
        if self.box:
            box, self.box = self.box, None
            active = box.isActiveWindow()
            box.blockSignals(True)
            box.close()
            box.deleteLater()
            if active:
                # 閉じたら、すぐにキーボードとゲームパッドで続けられるようにする
                self.activateWindow()
            self.canvas.setFocus()

    def _show_editor(self):
        player = self.playback.player
        if player and player.editing and self.usable:
            shown, key = player.editing
            node = player.stage(shown).find(key)
            fonts = self.playback.painter.fonts
            name, size = fonts.named(None, None)
            self.canvas.edit((shown.serial, key), node, (name, fonts.read, size))
        else:
            self.canvas.edit(None)
        # 専用のカーソルの画像を示す間は、OS のカーソルを隠す
        cursor = player and player.project["cursor"]
        hidden = bool(cursor and cursor["hover"] == "Pointer" and cursor["pointer"]["image"] and self.usable and player.hover())
        # コンソール操作とゲームパッドのポインターでは、マウスカーソルを示さない
        self.canvas.still = bool(player and self.usable and player.mode not in (MOUSE, TOUCH))
        hidden = hidden or self.canvas.still
        shape = Qt.CursorShape.BlankCursor if hidden else Qt.CursorShape.ArrowCursor
        if self.canvas.cursor().shape() != shape:
            self.canvas.setCursor(shape)

    def _show_state(self, force):
        player, error = self.playback.player, self.playback.error
        warning = f"再生を止めました。{error}" if error else self.problem
        if warning != self.warning.text():
            self.warning.setText(warning)
        self.warning.setVisible(bool(warning))
        text = "ゲームパッド: 接続中" if self.pad.connected else "ゲームパッド: なし"
        if text != self.pad_label.text():
            self.pad_label.setText(text)
        if player is None:
            return
        self._show_logs(player)
        time = f"{player.now // 100 / 10:.1f} 秒"
        if self.fields["時間"].text() != time:
            self.fields["時間"].setText(time)
        now = simulating.state(player)
        # レイアウトとダイアログの遷移元の記録は、now に含まれない
        state = now, [shown.callers for shown in player.base() + player.dialogs], id(player.question), [item[0] for item in player.calls], self.paused, self.playback.running
        if state == self.state and not force:
            return
        self.state = state
        self.play_button.setText("一時停止" if self.usable else "続ける" if self.playback.running else "再生")
        self.play_button.setToolTip("動きと音を、その場で止めます" if self.usable else "止めたところから続けます" if self.playback.running
                                    else "最初から再生します")
        for name, value in dict(スクリーン=now["screen"], レイアウト="、".join(now["layouts"]), ダイアログ=" → ".join([*now["dialogs"], *(["汎用ダイアログ"] if now["commonDialog"] else [])]),
                                トースト="、".join(f"{item['slot']}「{item['text']}」".replace("\n", " ") for item in now["toasts"]), 履歴=" → ".join(now["history"]),
                                ステート="、".join(self._state_word(id, state, len(now["states"]) > 1) for id, state in now["states"].items()),
                                遷移元=" → ".join(self._caller_words(player)),
                                選んだ番号="、".join(f"{name} = {value}" for name, value in now["indices"].items()),
                                選んだもの="\n".join(f"{name} = {self._row_word(player, name, value)}" for name, value in now["selections"].items()),
                                カーソル=now["focus"] and now["focus"] + ("" if now["cursor"] else "（非表示）"), 入力モード=MODE_NAMES[now["mode"]], BGM=now["bgm"]).items():
            self.fields[name].setText(value or "なし")
        self._show_question(player)
        waiting = [item[0] for item in player.calls]
        lines = [f"{name}: {self.memos.get(name) or '説明なし'}" for name in waiting]
        self.call_text.setText("完了を待っています\n" + "\n".join(lines) if lines else "待っている処理はありません")
        self.call_button.setEnabled(bool(lines))

    def _state_word(self, scene, state, many=False):
        """ステートの名前。many なら、シーンの名前も付ける。"""
        document = self.project.model.scenes[scene]
        return (f"{scene_label(document)}: " if many else "") + stating.word(document, state)

    @staticmethod
    def _row_word(player, name, value):
        """選んだ行のキーと、その名前。"""
        if value is None:
            return "なし"
        table = getattr(player.source.tables, "found", {}).get(player.source.selections[name]["table"])
        return str(value) if table is None else tabling.row_word(table, value)

    def _caller_words(self, player):
        """手前のシーンの、遷移元の記録。古い順に並べる。"""
        main = next((shown for shown in (player.base() + player.dialogs)[::-1] if shown.state and shown.callers), None)
        return [self._state_word(main.id, state) for state in main.callers] if main else []

    def _show_question(self, player):
        while self.question_buttons.count():
            widget = self.question_buttons.takeAt(0).widget()
            widget.hide()
            widget.deleteLater()
        question = player.question
        call = question and question.call
        text = f"処理「{call}」の結果を選んでください\n{self.memos.get(call) or '説明なし'}" if call else "行き先を選んでください" if question else "待っている分岐はありません"
        self.question_text.setText(text)
        for name in question.names if question else ():
            tip = "この行き先へ進みます" if not call else "処理が失敗したものとして、続きへ進みます" if name == FAILED else "この結果で、続きへ進みます"
            self.question_buttons.addWidget(self._button(name, tip, lambda name=name: self._choose(name)))
        attach(self.question_box)

    def _describe(self, entry):
        target = "、".join(str(entry[key]) for key in SHOWN if key in entry)
        memo = self.memos.get(entry.get("name")) if entry["action"] == "RuntimeCall" else ""
        given = "、".join(f"{name} = {'なし' if value is None else value}" for name, value in entry.get("arguments", {}).items())
        return f"{entry['time'] / 1000:.2f}  {entry['action']}" + (f" → {target}" if target else "") + (f"（{memo}）" if memo else "") + (f"\n        {given}" if given else "") \
            + f"\n        {entry['scene']} / {entry['trigger'] or '-'}"

    def _show_logs(self, player):
        for item, entry in list(self.waiting):
            if ("name" if entry["action"] == "Branch" else "result") in entry:
                item.setText(self._describe(entry))
                self.waiting.remove((item, entry))
        for entry in player.log[self.logged:]:
            item = QListWidgetItem(self._describe(entry))
            item.setData(ROLE, (entry["scene"], entry["trigger"] or ""))
            self.logs.insertItem(0, item)
            if entry["action"] == "Branch" and "name" not in entry or entry["action"] == "RuntimeCall" and "result" not in entry:
                self.waiting.append((item, entry))
        self.logged = len(player.log)
        while self.logs.count() > LOGS:
            old = self.logs.takeItem(self.logs.count() - 1)
            self.waiting = [pair for pair in self.waiting if pair[0] is not old]

    # ---- 開閉

    def open(self, project, scene=None, state=None, caller=None):
        """手前に出す。"""
        self.setStyleSheet(theme.style())
        self.show()
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.raise_()
        self.activateWindow()
        self.audio.set_muted(not self.sound.isChecked())
        self.load(project, scene, state, caller)

    def changeEvent(self, event):
        if event.type() == QEvent.Type.ActivationChange and not self.isActiveWindow() and hasattr(self, "canvas"):
            self.canvas.release_keys()
        super().changeEvent(event)

    def closeEvent(self, event):
        self.timer.stop()
        self._close_box()
        self.audio.stop()
        self.canvas.edit(None)
        self.playback = self.newer = None
        self.notice.hide()
        super().closeEvent(event)
