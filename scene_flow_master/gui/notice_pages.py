"""トーストと汎用ダイアログの画面。documents/05-GuiSpecification.md 第 9 章。

左に設定、右に仮想画面での姿を示す。見本の文は、制作データに残らない。
"""

from time import perf_counter

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QSplitter, QVBoxLayout

from ..application import composing, rendering
from ..core import assembling
from ..core.problem import Problem, Problems
from ..core.stage import Stage
from ..core.tweening import milliseconds
from .compositor import Compositor
from .fields import Choice, Line, Maybe, Memo, Real, Tint
from .flow_inspector import button
from .preview_canvas import PreviewCanvas
from .rooms import Rooms
from .schema_fields import choices
from .setting_desk import SettingDesk
from .tips import attach
from .tween_panel import AlonePanel
from .widgets import panel, plain

ROLE = Qt.ItemDataRole.UserRole
MOST = 8192
FAR = 100000
EDGES = "左", "下", "右", "上"
ALIGNS = [("Left", "左揃え"), ("Center", "中央揃え"), ("Right", "右揃え")]


class NoticeTweens(AlonePanel):
    """トーストか汎用ダイアログの全体の、時間の軸。desk は NoticePage。"""

    def subject(self):
        return self.desk.path

    @property
    def tweens(self):
        return self.desk.values["tweens"]

    def titles(self):
        return {None: "全体"}

    def store_all(self, tweens, label, merge):
        return self.desk.set(f"{self.desk.path}.tweens", tweens, label, merge)


class NoticePage(SettingDesk):
    """path は、管理ファイルの中の、編集する設定の場所。フロー編集のボタンで開く。"""

    SAMPLE = ""

    def __init__(self, host):
        super().__init__(host)
        self.compositor = self.moment = self.moving = self.behind_key = None
        self.behind_items, self.started, self.clock = [], 0, perf_counter
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 4, 0, 0)
        whole = QSplitter(childrenCollapsible=False)
        box, room = self.build_settings(self.TITLE)
        self.build_top(room)
        whole.addWidget(box)
        right = QSplitter(Qt.Orientation.Vertical, childrenCollapsible=False)
        box, room = panel("見本")
        room.addWidget(plain("ここに入力した文は、姿を確かめるためのもので、保存しません。", objectName="weak"))
        self.build_samples(room)
        tools = QHBoxLayout()
        self.behind = Choice([(None, "なし")], None, self.set_behind, "見本の背後に示すスクリーンです。制作データには残りません")
        tools.addWidget(QLabel("背後"))
        tools.addWidget(self.behind)
        self.build_tools(tools)
        tools.addStretch(1)
        self.size_label = QLabel("")
        tools.addWidget(self.size_label)
        room.addLayout(tools)
        self.canvas = PreviewCanvas()
        self.canvas.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.canvas.setToolTip("仮想画面での姿です")
        self.canvas.resized.connect(self.fit)
        room.addWidget(self.canvas, 1)
        right.addWidget(box)
        self.tweens = NoticeTweens(self)
        right.addWidget(self.tweens)
        right.setStretchFactor(0, 1)
        # トーストと汎用ダイアログは、同じ大きさにする
        Rooms(right, "noticeRight", (680, 150), 0)
        whole.addWidget(right)
        whole.setStretchFactor(1, 1)
        Rooms(whole, "noticeWhole", (400, 860), 1)
        self.whole_split, self.right_split = whole, right
        column.addWidget(whole)
        self.timer = QTimer(self, interval=16, timerType=Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self.tick)
        # 最初は、開始スクリーンの上に示す
        self.screen = self.data["startScreen"]
        attach(self)

    def build_top(self, room):
        pass

    def build_tools(self, tools):
        pass

    # ---- 内容

    @property
    def values(self):
        found = self.data
        for part in self.path.split("."):
            found = found[part]
        return found

    def refresh(self):
        if self.project is None:
            return
        model = self.model
        self.screen = self.screen if self.screen in model.scenes else None
        styles, assets = model.styles.data["styles"], model.assets.data["assets"]
        key = self.path, repr({id: item["name"] for id, item in styles.items()}), repr({id: (item["name"], item["kind"]) for id, item in assets.items()})
        if key != self.key:
            self.key = key
            self.rebuild()
        self.load()
        self.behind.clear()
        for id, text in choices(model, "screen", "なし"):
            self.behind.addItem(text, id)
        self.behind.count_known = self.behind.count()
        self.behind.load(self.screen)
        self.tweens.refresh()
        self.draw()

    def recolor(self):
        self.canvas.update()
        self.tweens.timeline.update()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.stop()
        self.tweens.stop()

    def put(self, name, widget, label):
        """設定の中の場所で、欄を加える。"""
        return self.add(f"{self.path}.{name}", label, widget)

    def change(self, name, value, words, merge=False):
        return self.set(f"{self.path}.{name}", value, words, merge)

    def number(self, name, label, words, tip, low=0, high=MOST, step=1, suffix=""):
        return self.real(f"{self.path}.{name}", label, words, tip, low, high, step, suffix)

    def most(self, name, label, words, tip, first):
        """指定しなければ、仮想画面の広さとする上限。"""
        return self.put(name, Maybe(None, lambda value: self.change(name, value, words, True), lambda value, changed: Real(1, MOST, value, changed, 1, tip),
                                    first, tip=f"{tip}。外すと、仮想画面の広さとします"), label)

    def style(self, name, label, words, tip):
        return self.choose(f"{self.path}.{name}", label, words, tip, choices(self.model, "style", "決めていません"))

    def font(self, name, words):
        """フォントと、文字の大きさ。name は、末尾に点を付けた場所。"""
        self.choose(f"{self.path}.{name}font", "フォント", words, "指定しなければ、プロジェクトの既定のフォントを使います", choices(self.model, "asset:Font", "既定のフォント"))
        size = f"{name}size"
        self.put(size, Maybe(None, lambda value: self.change(size, value, words, True), lambda value, changed: Real(1, 1000, value, changed, 1, "文字の大きさです"),
                             self.data["font"]["size"], tip="外すと、プロジェクトの既定の大きさを使います"), "文字の大きさ")

    # ---- 見本

    def set_behind(self, id):
        self.screen = id
        self.draw()
        return True

    def fit(self):
        self.canvas.zoom = self.canvas.largest_zoom()
        self.canvas.update()

    def draw(self):
        """今の設定と見本で描く。"""
        try:
            size = rendering.area(self.model)
            made = self.make(size)
            self.behind_layers(size)
            phase, now = self.moment or ("shown", 0)
            items = rendering.composed_items(self.project, made, size, phase, now, *self.live(made, size), only=self.moving)
            painter = rendering.images.painter(self.project)
            if self.compositor is None or self.canvas.smooth != painter.smooth:
                self.compositor, self.canvas.smooth = Compositor(painter.smooth), painter.smooth
            self.compositor.draw(size, [*self.behind_items, *items])
            self.canvas.area = size
            self.fit()
            self.canvas.show_frame(self.compositor.frame)
            self.canvas.show_message("\n".join(made.over))
            self.size_label.setText(f"大きさ {made.size[0]:g}×{made.size[1]:g}")
        except (Problem, Problems) as exc:
            found = exc.items[0] if isinstance(exc, Problems) else exc
            self.canvas.show_message(f"描けません。{found.message}")
            self.size_label.setText("")

    def behind_layers(self, size):
        """背後のスクリーン。変わったときだけ求める。"""
        key = self.project, self.screen, size
        if key != self.behind_key:
            self.behind_items = list(rendering.Scenery(self.project, self.screen).items()) if self.screen else []
            self.behind_key = key

    def live(self, made, size):
        """(部品の動かした量と状態, カーソルを合わせる部品)。"""
        return None, None

    # ---- 再生

    def show_moment(self, moment, only=None):
        """Tween の途中の姿。時間の軸から呼ばれる。only は、動かす Tween。"""
        self.timer.stop()
        self.moment, self.moving = moment, only
        self.draw()

    def span(self, phase):
        return max((milliseconds(tween["delay"] + tween["duration"]) for tween in self.values["tweens"][phase]), default=0)

    def play(self):
        """出現、表示、消失を、続けて示す。"""
        self.tweens.stop()
        self.moving = None
        self.started = self.clock()
        self.timer.start()
        self.tick()

    def tick(self):
        now = round((self.clock() - self.started) * 1000)
        enter, shown = self.span("enter"), milliseconds(self.values["duration"])
        if now < enter:
            self.moment = "enter", now
        elif now < enter + shown:
            self.moment = None
        elif now < enter + shown + self.span("exit"):
            self.moment = "exit", now - enter - shown
        else:
            self.stop()
        self.draw()

    def stop(self):
        self.timer.stop()
        self.moment = None


class ToastPage(NoticePage):
    TITLE = "トースト"

    def __init__(self, host):
        self.slot = 0
        super().__init__(host)

    @property
    def path(self):
        return f"toast.slots.{self.slot}"

    def build_top(self, room):
        self.slots = QListWidget(toolTip="4 つまでの設定を使い分けます。違うスロットのトーストは、同時に表示します。押すと、下で内容を変えられます")
        self.slots.setFixedHeight(96)
        self.slots.currentRowChanged.connect(lambda row: self.show_slot(row) if row >= 0 else None)
        room.insertWidget(1, self.slots)

    def build_samples(self, room):
        self.text = Memo(assembling.SAMPLE_TOAST, lambda _: True, "姿を確かめるための文です。改行できます")
        self.text.textChanged.connect(self.draw)
        room.addWidget(self.text)

    def build_tools(self, tools):
        self.play_button = button("出現から消失まで再生", "出現、表示、消失を、続けて示します", self.play)
        tools.addWidget(self.play_button)

    def show_slot(self, slot):
        if slot != self.slot:
            self.stop()
            self.tweens.stop()
            self.slot, self.tweens.chosen = slot, None
            self.slots.setCurrentRow(slot)
            super().refresh()

    def refresh(self):
        self.slots.blockSignals(True)
        self.slots.clear()
        for id, item in self.data["toast"]["slots"].items():
            row = QListWidgetItem(f"{id}　{item['name']}" + ("" if item["enabled"] else "（使わない）"))
            self.slots.addItem(row)
        self.slots.setCurrentRow(self.slot)
        self.slots.blockSignals(False)
        super().refresh()

    def groups(self):
        return ("スロット", self.build_slot), ("場所と大きさ", self.build_place), ("文と見た目", self.build_look), ("時間と重なり", self.build_time)

    def build_slot(self):
        self.check(f"{self.path}.enabled", "このスロットを使う", "スロットを使うかを変える", "外すと、動作で指定できなくなります。設定は残ります")
        self.put("name", Line("", lambda value: self.change("name", value, "スロットの名前を変える"), "一覧に示す名前です。日本語を使えます"), "名前")

    def build_place(self):
        words = "トーストの場所を変える"
        self.several(f"{self.path}.anchor", "画面の基準", words, "トーストを置く、仮想画面の中の点です。左下を 0、右上を 1 とします", ("X", "Y"), 0, 1, 0.5)
        self.several(f"{self.path}.pivot", "トーストの中心点", words, "画面の基準に合わせる、トーストの中の点です。左下を 0、右上を 1 とします。文の長さが変わっても、この点は動きません", ("X", "Y"), -100, 100, 0.5)
        self.several(f"{self.path}.position", "ずらす量", words, "基準の点から、さらにずらす量です。右と上が正です", ("X", "Y"), -FAR, FAR)
        words = "トーストの大きさを変える"
        self.number("minWidth", "最小の横幅", words, "文が短くても、これより狭くしません")
        self.most("maxWidth", "最大の横幅", words, "文がこれを超えると、折り返します", self.data["resolution"]["size"][0])
        self.several(f"{self.path}.padding", "内側の余白", words, "左、下、右、上の順の、文の周りの余白です", EDGES, 0, MOST)

    def build_look(self):
        words = "トーストの見た目を変える"
        self.style("style", "スタイル", words, "背景、枠、文字の色に使います。「通常」の見た目だけを使います。決めていなければ、暗い地に白い文字とします")
        self.font("", words)
        self.choose(f"{self.path}.align", "行の揃え", words, "短い行を寄せる位置です", ALIGNS)
        self.number("lineSpacing", "行の間隔", words, "行の間に加える量です。改行と、自動の折り返しの両方に使います", -1000, 1000)

    def build_time(self):
        words = "トーストの扱いを変える"
        self.number("duration", "表示する時間", words, "出現と消失を含まない、表示する時間です。動作で、別の時間も指定できます", 0, 600, 0.05, " 秒")
        self.choose(f"{self.path}.overlap", "重なったとき", words, "このスロットで表示している間に、次のものを表示するときの扱いです",
                    [("Queue", "前のものが消えるまで待つ"), ("Replace", "前のものと入れ替える"), ("Stack", "並べて表示する")])
        self.choose(f"{self.path}.direction", "並べる向き", words, "並べて表示するときに、前のものを送る向きです", [("Up", "上"), ("Down", "下"), ("Left", "左"), ("Right", "右")])
        self.number("spacing", "並べる間隔", words, "並べて表示するときの間隔です", -1000, 1000)

    def make(self, size):
        return rendering.toast(self.project, self.slot, self.text.toPlainText(), size)

    def load(self):
        super().load()
        for name in ("direction", "spacing"):
            self.fields[f"{self.path}.{name}"].setEnabled(self.values["overlap"] == "Stack")

    def show_place(self, path):
        """toast.slots.番号 の場所なら、そのスロットを示す。"""
        parts = path.split(".")
        if len(parts) > 2 and parts[2] in assembling.SLOTS:
            self.show_slot(int(parts[2]))
        super().show_place(path)


class CommonDialogPage(NoticePage):
    TITLE = "汎用ダイアログ"
    path = "commonDialog"

    def __init__(self, host):
        self.scroll_places = {}
        super().__init__(host)
        self.canvas.setToolTip("仮想画面での姿です。タイトルとメッセージは、ホイールで動かせます")
        self.canvas.wheeled.connect(self.wheel)

    def build_samples(self, room):
        sample, line = assembling.SAMPLE_DIALOG, QHBoxLayout()
        self.title_text = Memo(sample["title"]["text"], lambda _: True, "姿を確かめるためのタイトルです。空なら、タイトルのない姿を示します")
        self.message_text = Memo(sample["message"]["text"], lambda _: True, "姿を確かめるためのメッセージです。改行できます")
        self.button_text = Memo("\n".join(item["text"] for item in sample["buttons"]), lambda _: True, "姿を確かめるためのボタンです。1 行に 1 つずつ、ラベルを書きます")
        for label, field, share in (("タイトル", self.title_text, 2), ("メッセージ", self.message_text, 3), ("ボタン（1 行に 1 つ）", self.button_text, 2)):
            part = QVBoxLayout()
            part.addWidget(QLabel(label))
            part.addWidget(field)
            line.addLayout(part, share)
            field.textChanged.connect(self.draw)
        room.addLayout(line)

    def build_tools(self, tools):
        self.backdrop = Tint("#80000000", self.set_backdrop, "背後を覆う色の見本です。実際の色は、開く動作ごとに決めます")
        tools.addWidget(QLabel("覆う色"))
        tools.addWidget(self.backdrop)

    def set_backdrop(self, color):
        self.backdrop.load(color)
        self.draw()
        return True

    def groups(self):
        return (("大きさ", self.build_size), ("地とタイトル", self.build_title), ("メッセージ", self.build_message), ("ボタン", self.build_buttons))

    def build_size(self):
        words = "汎用ダイアログの大きさを変える"
        wide, high = self.data["resolution"]["size"]
        self.number("minWidth", "最小の横幅", words, "文が短くても、これより狭くしません")
        self.most("maxWidth", "最大の横幅", words, "文がこれを超えると、折り返します", wide)
        self.most("maxHeight", "最大の縦幅", words, "文がこれを超えると、メッセージ、タイトルの順に、スクロールする部分を縮めます", high)
        self.several("commonDialog.padding", "外周の余白", words, "左、下、右、上の順の、内側の余白です", EDGES, 0, MOST)
        self.number("titleSpacing", "タイトルの下の間隔", words, "タイトルとメッセージの間です")
        self.number("buttonsSpacing", "ボタンの上の間隔", words, "メッセージとボタンの間です")

    def build_title(self):
        words = "汎用ダイアログの見た目を変える"
        self.style("style", "地のスタイル", words, "「通常」の見た目だけを使います。決めていなければ、暗い色で塗ります")
        self.lines("title", "タイトルの色", words)

    def build_message(self):
        self.lines("message", "メッセージの色", "汎用ダイアログの見た目を変える")

    def lines(self, part, label, words):
        self.font(f"{part}.", words)
        self.put(f"{part}.color", Tint("#FFFFFFFF", lambda value: self.change(f"{part}.color", value, words), "文字の色です"), label)
        self.number(f"{part}.lineSpacing", "行の間隔", words, "行の間に加える量です。改行と、自動の折り返しの両方に使います", -1000, 1000)

    def build_buttons(self):
        words = "汎用ダイアログのボタンを変える"
        self.style("button.style", "スタイル", words, "状態ごとの見た目を使います。決めていなければ、枠と文字だけで示します")
        self.number("button.height", "縦幅", words, "すべてのボタンの縦幅です", 1)
        self.number("button.minWidth", "最小の横幅", words, "ラベルが短くても、これより狭くしません")
        self.number("button.maxWidth", "最大の横幅", words, "ラベルが収まらなければ、末尾を … にします", 1)
        self.several("commonDialog.button.padding", "内側の余白", words, "左、下、右、上の順の、ラベルの周りの余白です", EDGES, 0, MOST)
        self.number("button.spacing", "ボタンの間隔", words, "隣のボタンとの間です")
        self.font("button.", words)

    def sample(self):
        """見本を開く動作。"""
        said = lambda field: field.toPlainText()
        buttons = [dict(text=text) for text in said(self.button_text).split("\n") if text.strip()] or [dict(text="")]
        return dict(action="OpenCommonDialog", title=dict(text=said(self.title_text)) if said(self.title_text) else None, message=dict(text=said(self.message_text)),
                    buttons=buttons, backdrop=self.backdrop.now)

    def make(self, size):
        return rendering.common_dialog(self.project, self.sample(), size)

    def live(self, made, size):
        """最初のボタンに、カーソルを合わせた姿にする。"""
        live = {"Button0": dict(states={"Focused"})} | {name: dict(scroll=offset) for name, offset in self.scroll_places.items() if name in made.lines}
        stage = Stage(self.model, made.document, size, live)
        # 文が短くなったときに、動かせる範囲に戻す
        self.scroll_places = {node.key: node.offset for node in stage.walk() if node.key in self.scroll_places}
        return live, "Button0"

    def wheel(self, point, x, y):
        size = rendering.area(self.model)
        made = self.make(size)
        for node in Stage(self.model, made.document, size).walk():
            if node.key in made.lines and composing.contains(node, point):
                left, down = self.scroll_places.get(node.key, (0, 0))
                step = made.lines[node.key]
                self.scroll_places[node.key] = left, max(0, down + (step if y > 0 else -step))
                self.draw()
                return
