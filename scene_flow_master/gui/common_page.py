"""共通設定の画面。documents/05-GuiSpecification.md 第 9 章。"""

from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QScrollArea, QSplitter, QVBoxLayout, QWidget

from ..application import library
from ..core.problem import Problem
from . import theme
from .compositor import converted
from .data_settings import DataSettings
from .fields import Choice, Line, Maybe, Memo, Real, Several, Tint
from .flow_inspector import button, line
from .guide_view import IconDialog
from .input_panel import InputPanel
from .rooms import Rooms
from .schema_fields import choices
from .setting_desk import SettingDesk
from .style_page import draw_sample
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


class CommonPage(DataSettings, SettingDesk):
    def __init__(self, host):
        super().__init__(host)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 4, 0, 0)
        whole = QSplitter(childrenCollapsible=False)
        whole.addWidget(self.build_settings("共通設定")[0])
        right, room = panel("入力の割り当て")
        self.inputs = InputPanel(self)
        scroll = QScrollArea(widgetResizable=True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidget(self.inputs)
        room.addWidget(scroll, 1)
        whole.addWidget(right)
        Rooms(whole, "common", (620, 620))
        self.whole_split = whole
        column.addWidget(whole)

    # ---- 内容

    def refresh(self):
        if self.project is None:
            return
        model = self.model
        key = (repr({id: (item["name"], item["kind"]) for id, item in model.assets.data["assets"].items()}),
               repr({id: item.data["name"] for id, item in model.scenes.items() if item.kind == "Screen"}),
               repr({id: item["name"] for id, item in model.styles.data["styles"].items()}), *self.data_key())
        if key != self.key:
            self.key = key
            self.rebuild()
        self.load()
        variable = self.data["resolution"]["mode"] == "Variable"
        self.fields["resolution.minSize"].setEnabled(variable)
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

    def groups(self):
        return (("プロジェクト", self.build_project), ("解像度", self.build_resolution), ("既定のフォント", self.build_font), ("画面の切り替え", self.build_fade),
                ("共通の SE", self.build_se), ("カーソル", self.build_cursor), ("入力ガイド", self.build_guide), ("実データ", self.build_data))

    def build_project(self):
        self.add("name", "名前", Line("", lambda value: self.set("name", value, "プロジェクトの名前を変える"), "プロジェクトの選択と、ウィンドウの題名に示します。日本語を使えます"))
        self.add("memo", "説明", Memo("", lambda value: self.set("memo", value, "プロジェクトの説明を変える"), "目的や、想定する利用者と操作を、AI に伝えます"))
        self.choose("startScreen", "開始スクリーン", "開始スクリーンを変える", "起動したときに、最初に表示するスクリーンです", choices(self.model, "screen", "決めていません"))

    def build_resolution(self):
        self.add("resolution.mode", "画面の種類", Choice(MODES, "Fixed", self.set_mode, "固定では、同じ広さの画面を拡大して示します。可変では、ウィンドウに合わせて広さが変わります"))
        self.add("resolution.size", "広さ", self.pair(self.set_size, "仮想画面の幅です。文字と部品の大きさの基準になります", "仮想画面の高さです。文字と部品の大きさの基準になります"))
        self.add("resolution.minSize", "最小の広さ", Maybe(None, self.set_low, lambda value, changed: self.pair(changed, "これより狭い幅は、考えないことにします", "これより低い高さは、考えないことにします", value),
                                                      [1, 1], tip="解像度可変で、これより狭いウィンドウを考えないようにします。検証にも使います"), lambda data: data["resolution"].get("minSize"))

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
        self.add("font.asset", "フォント", Choice(fonts, None, self.set_font, "フォントを指定していない、すべての文に使います。「素材」で追加できます"))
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
        self.check("fade.overlapTween", "出現と消失の Tween を重ねる", "フェードを変える", "フェードと同時に、出現と消失の Tween を動かします。外すと、順に行います")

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

    def build_cursor(self):
        images = choices(self.model, "asset:Image", "なし")
        self.choose("cursor.hover", "マウスを重ねたとき", "カーソルの設定を変える", "マウスを部品に重ねたときに、コンソール操作のカーソルも移すかどうかです",
                    [("Pointer", "マウスだけを動かす"), ("Focus", "コンソール操作のカーソルも移す")])
        self.choose("cursor.pointer.image", "マウスの画像", "カーソルの設定を変える", "マウスのカーソルの代わりに表示する画像です。なしでは、OS のものを使います", images)
        self.several("cursor.pointer.hotspot", "先端の位置", "カーソルの設定を変える", "マウスの画像の中で、指す点です。左下を 0、右上を 1 とします", ("X", "Y"), 0, 1, 0.1)
        self.choose("cursor.stick.image", "左スティックの画像", "カーソルの設定を変える", "ゲームパッドの左スティックで動かすポインターの画像です。なしでは、矢印を示します", images)
        for name, label, tip, low, high in (("speed", "動く速さ", "左スティックを最大に倒したときに、1 秒に動く量です。1 で、画面の高さの分だけ動きます", 0.1, 10),
                                            ("slow", "部品の上での速さ", "押せる部品に重ねている間に、速さに掛ける値です。小さいほど、狙いやすくなります", 0.1, 1),
                                            ("scroll", "右スティックの速さ", "右スティックで、一覧などを動かす速さです。1 で、1 秒に画面の高さの分だけ動きます", 0.1, 10)):
            self.real(f"cursor.stick.{name}", label, "カーソルの設定を変える", tip, low, high, 0.1, "")
        self.choose("cursor.focus.image", "コンソール操作の画像", "カーソルの設定を変える", "キーボードとゲームパッドで選んでいる部品に示す画像です。なしでは、スタイルだけで示します", images)
        self.choose("cursor.focus.fit", "置き方", "カーソルの設定を変える", "指のような画像は「1 点に置く」、枠の画像は「部品を囲む」を選びます", [("Point", "1 点に置く"), ("Frame", "部品を囲む")])
        self.several("cursor.focus.anchor", "部品の側の基準", "カーソルの設定を変える", "カーソルを置く、部品の中の点です。左下を 0、右上を 1 とします", ("X", "Y"), -100, 100, 0.5)
        self.several("cursor.focus.pivot", "画像の側の基準", "カーソルの設定を変える", "部品の側の基準に合わせる、画像の中の点です。左下を 0、右上を 1 とします", ("X", "Y"), -100, 100, 0.5)
        self.several("cursor.focus.offset", "ずらす量", "カーソルの設定を変える", "基準の点から、さらにずらす量です。右と上が正です", ("X", "Y"), -MOST, MOST)
        self.several("cursor.focus.padding", "囲む余白", "カーソルの設定を変える", "部品の外側へ広げる量です", ("左", "下", "右", "上"), 0, MOST)
        self.cursor_view = CursorView()
        self.section.form.lines.addRow(self.cursor_view)

    def build_guide(self):
        words = "入力ガイドの設定を変える"
        self.check("guideBar.enabled", "共通のガイドを表示する", words, "画面の隅に、決定やキャンセルなど、今使える操作を示します。内容は、シーンごとに変えられます")
        self.several("guideBar.anchor", "画面の側の基準", words, "ガイドを置く、画面の中の点です。左下を 0、右上を 1 とします", ("X", "Y"), 0, 1, 0.5)
        self.several("guideBar.pivot", "ガイドの側の基準", words, "画面の側の基準に合わせる、ガイドの中の点です。左下を 0、右上を 1 とします", ("X", "Y"), -100, 100, 0.5)
        self.several("guideBar.position", "基準からの位置", words, "基準の点からずらす量です。右と上が正です", ("X", "Y"), -MOST, MOST)
        self.add("guideBar.iconSize", "図柄の大きさ", Maybe(None, lambda value: self.set("guideBar.iconSize", value, words, True), lambda value, changed: self.pair(
            changed, "図柄を収める枠の幅です。どの機器でも、同じ枠に収めます", "図柄を収める枠の高さです。どの機器でも、同じ枠に収めます", value), [24, 16],
            tip="外すと、文字の大きさに合わせます"))
        self.real("guideBar.gap", "図柄と文の間隔", words, "図柄と、その横の文の間隔です", 0, MOST, 1, "")
        self.real("guideBar.spacing", "操作の間隔", words, "隣の操作との間隔です", 0, MOST, 1, "")
        self.several("guideBar.padding", "内側の余白", words, "ガイドの土台の、内側の余白です", ("左", "下", "右", "上"), 0, MOST)
        self.choose("guideBar.font", "フォント", words, "ガイドの文のフォントです", choices(self.model, "asset:Font", "既定のフォント"))
        self.add("guideBar.size", "文字の大きさ", Maybe(None, lambda value: self.set("guideBar.size", value, words, True), lambda value, changed: Real(1, 1000, value, changed, 1, "文字の大きさです"),
                 12, tip="外すと、プロジェクトの既定の大きさを使います"))
        self.choose("guideBar.style", "スタイル", words, "土台の背景と、文字の色です", choices(self.model, "style", "なし"))
        self.check("gamepad.swapOnSwitch", "Switch では、決定とキャンセルのボタンを入れ替える", words, "Switch の慣習に合わせ、右のボタンを決定にします。操作と図柄の両方に働きます")
        self.section.form.lines.addRow(line(button("図柄の一覧…", "すべての図柄を示します。差し替える方法の説明と、PNG の書き出しもあります", self.show_icons)))

    def show_icons(self):
        self.host.guard(lambda: IconDialog(self, self.project).exec())

    # ---- ほかの画面から

    def show_place(self, path):
        """データの場所の欄を示す。"""
        if path.startswith("inputs."):
            self.inputs.select(path.split(".")[1])
        else:
            super().show_place(path)
