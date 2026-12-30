"""共通設定の画面。documents/05-GuiSpecification.md 第 9 章。"""

from PySide6.QtCore import Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QScrollArea, QSplitter, QVBoxLayout, QWidget

from ..application import library
from ..core.problem import Problem
from . import theme
from .compositor import converted
from .desk import Desk
from .element_panel import Section
from .fields import Check, Choice, Line, Maybe, Memo, Real, Several, Tint
from .flow_inspector import button, line
from .input_panel import InputPanel
from .schema_fields import choices, put
from .style_page import draw_sample
from .tips import attach
from .widgets import panel

MODES = (("Fixed", "解像度固定（ゲーム向け）"), ("Variable", "解像度可変（ツール向け）"))
SOUNDS = (("focus", "カーソルの移動", "コンソール操作で、カーソルが移ったときに鳴らします"), ("submit", "決定", "ボタンなどを押したときに鳴らします"),
          ("cancel", "キャンセル", "キャンセルの入力で、閉じるか戻るときに鳴らします"), ("disabled", "無効な操作", "無効な部品を押したときに鳴らします"))
MOST = 8192


class CursorView(QWidget):
    """コンソール操作のカーソルを、見本のボタンに合わせた姿。"""

    def __init__(self):
        super().__init__(toolTip="見本のボタンに、コンソール操作のカーソルを合わせた姿です")
        self.image = None
        self.setFixedHeight(120)

    def show_image(self, image):
        self.image = image
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), theme.color("outside"))
        draw_sample(painter, self.rect().toRectF().adjusted(6, 6, -6, -6), self.image, "#FF2A3038")


class CommonPage(Desk):
    def __init__(self, host):
        super().__init__(host)
        self.closed, self.key, self.fields, self.loaders = set(), None, {}, []
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 4, 0, 0)
        whole = QSplitter(childrenCollapsible=False)
        left, room = panel("共通設定")
        self.scroll = QScrollArea(widgetResizable=True)
        self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        inner = QWidget(objectName="group")
        self.room = QVBoxLayout(inner)
        self.room.setContentsMargins(0, 0, 8, 0)
        self.body = QWidget(objectName="group")
        self.room.addWidget(self.body)
        self.room.addStretch(1)
        self.scroll.setWidget(inner)
        room.addWidget(self.scroll, 1)
        whole.addWidget(left)
        right, room = panel("入力の割り当て")
        self.inputs = InputPanel(self)
        scroll = QScrollArea(widgetResizable=True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidget(self.inputs)
        room.addWidget(scroll, 1)
        whole.addWidget(right)
        whole.setSizes([620, 620])
        column.addWidget(whole)

    @property
    def data(self):
        return self.model.project.data

    # ---- 内容

    def refresh(self):
        if self.project is None:
            return
        model = self.model
        key = (repr({id: (item["name"], item["kind"]) for id, item in model.assets.data["assets"].items()}),
               repr({id: item.data["name"] for id, item in model.scenes.items() if item.kind == "Screen"}))
        if key != self.key:
            self.key = key
            self.rebuild()
        for loader in self.loaders:
            loader(self.data)
        variable = self.data["resolution"]["mode"] == "Variable"
        self.fields["resolution.minSize"].setEnabled(variable)
        self.fields["snap.size"].setEnabled(self.data["snap"]["mode"] == "Grid")
        self.fields["snap.size"].setToolTip("" if self.data["snap"]["mode"] == "Grid" else "「グリッド」を選ぶと使えます")
        for name in ("color", "out", "hold", "in", "overlapTween"):
            self.fields[f"fade.{name}"].setEnabled(self.data["fade"]["enabled"])
        frame = self.data["cursor"]["focus"]["fit"] == "Frame"
        for name in ("anchor", "pivot", "offset"):
            self.fields[f"cursor.focus.{name}"].setEnabled(not frame)
        self.fields["cursor.focus.padding"].setEnabled(frame)
        self.draw_cursor()
        self.inputs.refresh()

    def reset(self):
        self.key = None

    def recolor(self):
        self.cursor_view.update() if self.fields else None

    def hideEvent(self, event):
        super().hideEvent(event)
        self.host.audition.stop()

    def draw_cursor(self):
        try:
            self.cursor_view.show_image(converted(library.cursor_sample(self.project)))
        except Problem:
            self.cursor_view.show_image(None)

    def add(self, name, label, widget, get=None):
        """name は、データの場所。get がなければ、その場所の値を示す。"""
        def found(data):
            for part in name.split("."):
                data = data.get(part)
            return data
        self.section.form.add(name, label, widget)
        self.fields[name] = widget
        self.loaders.append(lambda data: put(widget, (get or found)(data)))
        return widget

    def set(self, name, value, label, merge=False):
        """name の場所の値を変える。merge なら、続けて変えたときに 1 つの操作にまとめる。"""
        for part in reversed(name.split(".")):
            value = {part: value}
        return self.apply([dict(op="SetProject", values=value)], label, name if merge else None)

    def real(self, name, label, words, tip, low=0, high=600, step=0.05, suffix=" 秒"):
        return self.add(name, label, Real(low, high, 0, lambda value: self.set(name, value, words, True), step, tip, suffix))

    def several(self, name, label, words, tip, marks, low, high, step=1):
        return self.add(name, label, Several(marks, [0] * len(marks), lambda values: self.set(name, values, words, True), low, high, step, tip))

    def check(self, name, text, words, tip):
        return self.add(name, "", Check(text, False, lambda on: self.set(name, on, words), tip))

    def choose(self, name, label, words, tip, options):
        return self.add(name, label, Choice(options, options[0][0], lambda value: self.set(name, value, words), tip))

    def rebuild(self):
        old, self.body = self.body, QWidget(objectName="group")
        column = QVBoxLayout(self.body)
        column.setContentsMargins(0, 0, 0, 0)
        self.fields, self.loaders = {}, []
        for title, build in (("プロジェクト", self.build_project), ("解像度とスナップ", self.build_resolution), ("既定のフォント", self.build_font), ("画面の切り替え", self.build_fade),
                             ("共通の SE", self.build_se), ("トースト", self.build_toast), ("カーソル", self.build_cursor)):
            self.section = Section(title, self.closed)
            build()
            column.addWidget(self.section)
        self.room.replaceWidget(old, self.body)
        self.body.show()
        old.hide()
        old.deleteLater()
        attach(self.body)

    def build_project(self):
        self.add("name", "表示名", Line("", lambda value: self.set("name", value, "プロジェクトの表示名を変える"), "プロジェクトの選択と、ウィンドウの題名に示します。日本語を使えます"))
        self.add("memo", "説明", Memo("", lambda value: self.set("memo", value, "プロジェクトの説明を変える"), "目的や、想定する利用者と操作を、AI に伝えます"))
        self.choose("startScreen", "最初のスクリーン", "最初のスクリーンを変える", "起動したときに、最初に表示するスクリーンです", choices(self.model, "screen", "決めていません"))

    def build_resolution(self):
        self.add("resolution.mode", "画面の種類", Choice(MODES, "Fixed", self.set_mode, "固定では、同じ広さの画面を拡大して示します。可変では、ウィンドウに合わせて広さが変わります"))
        self.add("resolution.size", "広さ", self.pair(self.set_size, "仮想画面の幅です。文字と部品の大きさの基準になります", "仮想画面の高さです。文字と部品の大きさの基準になります"))
        self.add("resolution.minSize", "最小の広さ", Maybe(None, self.set_low, lambda value, changed: self.pair(changed, "これより狭い幅は、考えないことにします", "これより低い高さは、考えないことにします", value),
                                                      [1, 1], tip="解像度可変で、これより狭いウィンドウを考えないようにします。検証にも使います"), lambda data: data["resolution"].get("minSize"))
        self.choose("snap.mode", "位置を揃える単位", "スナップを変える", "シーン編集で、部品を動かすときの細かさです。指示書には出力しません", [("Pixel", "1 ピクセル"), ("Grid", "グリッド")])
        self.add("snap.size", "グリッドの大きさ", self.pair(lambda values: self.set("snap.size", values, "グリッドの大きさを変える", True), "グリッドの幅です", "グリッドの高さです"))

    @staticmethod
    def pair(changed, wide, high, value=(1, 1)):
        return Several(("幅", "高さ"), value, changed, 1, MOST, 1, tips=(wide, high), digits=0)

    def set_mode(self, mode):
        values = dict(mode=mode) | (dict(minSize=None) if mode == "Fixed" else {})
        return self.apply([dict(op="SetProject", values=dict(resolution=values))], "解像度の種類を変える")

    def set_size(self, size):
        """広さより大きい最小の広さは、使えないため、合わせて直す。"""
        values, low = dict(size=size), self.data["resolution"].get("minSize")
        if low and any(a > b for a, b in zip(low, size)):
            values["minSize"] = [min(a, b) for a, b in zip(low, size)]
        return self.apply([dict(op="SetProject", values=dict(resolution=values))], "解像度を変える", "size")

    def set_low(self, low):
        if low and any(a > b for a, b in zip(low, self.data["resolution"]["size"])):
            self.tell("最小の広さは、画面の広さ以下にしてください。")
            return False
        return self.set("resolution.minSize", low, "最小の広さを変える", True)

    def build_font(self):
        fonts = choices(self.model, "asset:Font")
        self.add("font.asset", "フォント", Choice(fonts, None, self.set_font, "フォントを指定していない、すべての文に使います。「素材」で加えられます"))
        self.add("font.size", "文字の大きさ", Real(1, 1000, 12, self.set_font_size, 1, "大きさを指定していない、すべての文に使います。ビットマップ系では、基準の整数倍にします"))

    def set_font(self, asset):
        return self.apply([library.set_font(self.model, asset)], "既定のフォントを変える")

    def set_font_size(self, size):
        item = self.model.assets.data["assets"].get(self.data["font"]["asset"])
        if item and item["render"] == "Bitmap" and size % item["baseSize"]:
            # 矢印で 1 ずつ変えたときも、次の整数倍へ進める
            now, base = self.data["font"]["size"], item["baseSize"]
            size = now + base if now < size < now + base else max(base, now - base) if now - base < size < now else library.nearest(size, base)
            self.fields["font.size"].load(size)
        return self.set("font.size", size, "既定の文字の大きさを変える", True)

    def build_fade(self):
        self.check("fade.enabled", "フェードを使う", "フェードを変える", "スクリーンを切り替えるときに、いったん色で覆います")
        self.add("fade.color", "色", Tint("#FF000000", lambda value: self.set("fade.color", value, "フェードの色を変える"), "画面を覆う色です"))
        self.real("fade.out", "消える時間", "フェードの時間を変える", "前の画面が、色で覆われるまでの時間です")
        self.real("fade.hold", "保つ時間", "フェードの時間を変える", "色で覆ったままにする時間です")
        self.real("fade.in", "現れる時間", "フェードの時間を変える", "次の画面が、見えるようになるまでの時間です")
        self.check("fade.overlapTween", "登場と退場の Tween を重ねる", "フェードを変える", "フェードと同時に、登場と退場の Tween を動かします。外すと、順に行います")

    def build_se(self):
        options = choices(self.model, "asset:Se", "鳴らさない")
        for name, label, tip in SOUNDS:
            box = Choice(options, None, lambda value, name=name: self.set(f"se.{name}", value, "共通の SE を変える"), f"{tip}。部品の動作で SE を指定すると、そちらを使います" if name == "submit" else tip)
            play = button("▶", "この音を試聴します", lambda name=name: self.play(name))
            play.setFixedWidth(34)
            self.section.form.lines.addRow(label, line(box, play))
            self.fields[f"se.{name}"], self.fields[f"se.{name}-play"] = box, play

            def load(data, name=name, box=box, play=play):
                box.load(data["se"][name])
                play.setEnabled(data["se"][name] in self.model.assets.data["assets"])
            self.loaders.append(load)

    def play(self, name):
        self.host.guard(lambda: self.host.audition.play(self.data["se"][name]))

    def build_toast(self):
        self.choose("toast.overlap", "重なったとき", "トーストの扱いを変える", "表示している間に、次のトーストを表示するときの扱いです",
                    [("Queue", "前のものが消えるまで待つ"), ("Replace", "前のものと入れ替える"), ("Stack", "並べて表示する")])
        self.choose("toast.direction", "並べる向き", "トーストの扱いを変える", "並べて表示するときに、前のものを送る向きです", [("Up", "上"), ("Down", "下"), ("Left", "左"), ("Right", "右")])
        self.real("toast.spacing", "間隔", "トーストの扱いを変える", "並べて表示するときの間隔です", -1000, 1000, 1, "")

    def build_cursor(self):
        images = choices(self.model, "asset:Image", "なし")
        self.choose("cursor.hover", "マウスを重ねたとき", "カーソルの設定を変える", "マウスを部品に重ねたときに、コンソール操作のカーソルも移すかどうかです",
                    [("Pointer", "マウスだけを動かす"), ("Focus", "コンソール操作のカーソルも移す")])
        self.choose("cursor.pointer.image", "マウスの画像", "カーソルの設定を変える", "マウスのカーソルの代わりに表示する画像です。なしでは、OS のものを使います", images)
        self.several("cursor.pointer.hotspot", "先端の位置", "カーソルの設定を変える", "マウスの画像の中で、指す点です。左下を 0、右上を 1 とします", ("X", "Y"), 0, 1, 0.1)
        self.choose("cursor.focus.image", "コンソール操作の画像", "カーソルの設定を変える", "キーボードとゲームパッドで選んでいる部品に示す画像です。なしでは、スタイルだけで示します", images)
        self.choose("cursor.focus.fit", "置き方", "カーソルの設定を変える", "指のような画像は「1 点に置く」、枠の画像は「部品を囲む」を選びます", [("Point", "1 点に置く"), ("Frame", "部品を囲む")])
        self.several("cursor.focus.anchor", "部品の側の基準", "カーソルの設定を変える", "カーソルを置く、部品の中の点です。左下を 0、右上を 1 とします", ("X", "Y"), -100, 100, 0.5)
        self.several("cursor.focus.pivot", "画像の側の基準", "カーソルの設定を変える", "部品の側の基準に合わせる、画像の中の点です。左下を 0、右上を 1 とします", ("X", "Y"), -100, 100, 0.5)
        self.several("cursor.focus.offset", "ずらす量", "カーソルの設定を変える", "基準の点から、さらにずらす量です。右と上が正です", ("X", "Y"), -MOST, MOST)
        self.several("cursor.focus.padding", "囲む余白", "カーソルの設定を変える", "部品の外側へ広げる量です", ("左", "下", "右", "上"), 0, MOST)
        self.cursor_view = CursorView()
        self.section.form.lines.addRow(self.cursor_view)

    # ---- ほかの画面から

    def show_place(self, path):
        """データの場所の欄を示す。"""
        if path.startswith("inputs."):
            self.inputs.select(path.split(".")[1])
            return
        parts = path.partition("[")[0].split(".")
        for size in range(len(parts), 0, -1):
            field = self.fields.get(".".join(parts[:size]))
            if field is None:
                field = next((self.fields[name] for name in self.fields if name.startswith(".".join(parts[:size]) + ".")), None)
            if field is not None:
                for section in self.body.findChildren(Section):
                    if section.isAncestorOf(field) and section.title in self.closed:
                        section.switch()
                self.scroll.ensureWidgetVisible(field)
                field.setFocus(Qt.FocusReason.OtherFocusReason)
                return
