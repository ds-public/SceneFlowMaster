"""選んだ 1 つの部品のプロパティ。documents/05-GuiSpecification.md 第 3.3 節。

欄は、部品の種類と形が変わったときだけ作り直し、ほかは値だけを替える。
"""

import copy
from decimal import Decimal, InvalidOperation

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QHeaderView, QLabel, QListWidget, QListWidgetItem, QMenu, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ..application import composing, flowing, stating, tabling
from ..core import focusing, graph, guiding
from ..core.dataset import LISTS, tabled
from ..core.looks import look
from ..core.model import elements, index_keys
from .anchor_picker import AnchorPicker
from .fields import Caption, Check, Choice, Form, Line, Memo, Real, Several, Tint
from .flow_inspector import EVENT_TIPS, OWN_EVENT, StartPanel, button, line
from .part_icons import part_icon
from .scene_tree import part_words
from .scene_names import FIELDS, LOOKS, PARTS, SIDES, STATES, TEXT, VALUES
from .schema_fields import choices, field, number, put
from .table_panel import TablePanel
from .tips import attach
from .widgets import plain, scene_name

ROLE = Qt.ItemDataRole.UserRole
# ほかの分類で扱う項目
COMMON = {"id", "type", "name", "memo", "locked", "visible", "enabled", "opacity", "rect", "style", "styleOverrides", "data", "tweens", "interactions",
          "navigation", "focusable", "children", "text", "options", "overrides", "sampleItems", "bind", "selection", "itemEnabledWhen"}
NUMBERS = {"min", "max", "value", "step"}


class Section(QWidget):
    """見出しを押すと、たためる分類。"""

    def __init__(self, title, closed):
        super().__init__(objectName="group")
        self.title, self.closed = title, closed
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 4, 0, 0)
        column.setSpacing(4)
        self.top = QPushButton(toolTip="押すと、この分類をたたむか、開きます", focusPolicy=Qt.FocusPolicy.NoFocus)
        self.top.setStyleSheet("text-align: left; font-weight: 600;")
        self.top.clicked.connect(self.switch)
        self.form = Form()
        column.addWidget(self.top)
        column.addWidget(self.form)
        self.show_state()

    def switch(self):
        self.closed ^= {self.title}
        self.show_state()

    def show_state(self):
        shut = self.title in self.closed
        self.top.setText(f"{'▶' if shut else '▼'}　{self.title}")
        self.form.setVisible(not shut)


class Table(QTableWidget):
    """文字を直接書き換える表。changed(行, 列, 文字) が False を返したら、前の値に戻す。"""

    def __init__(self, titles, changed, tip, height=120):
        super().__init__(0, len(titles), toolTip=tip)
        self.changed, self.known = changed, []
        self.setHorizontalHeaderLabels(titles)
        self.verticalHeader().hide()
        self.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setFixedHeight(height)
        self.cellChanged.connect(self._edited)

    def load(self, rows):
        row = self.currentRow()
        self.blockSignals(True)
        self.known = rows
        self.setRowCount(len(rows))
        for index, values in enumerate(rows):
            for column, value in enumerate(values):
                if isinstance(value, tuple):
                    # (選択肢, 今の値)
                    box = QComboBox(toolTip=self.toolTip())
                    for item, label in value[0]:
                        box.addItem(label, item)
                    if (at := box.findData(value[1])) < 0:
                        box.addItem(f"{value[1]}（ありません）" if value[1] else "", value[1])
                        at = box.count() - 1
                    box.setCurrentIndex(at)
                    box.activated.connect(lambda _, box=box, index=index, column=column: self._store(index, column, box.currentData()))
                    self.setCellWidget(index, column, box)
                else:
                    self.setItem(index, column, QTableWidgetItem(str(value)))
        self.blockSignals(False)
        if rows:
            self.setCurrentCell(min(max(row, 0), len(rows) - 1), 0)

    def _edited(self, row, column):
        self._store(row, column, self.item(row, column).text())

    def _store(self, row, column, value):
        if self.changed(row, column, value) is False:
            self.load(self.known)


def shift(items, row, step):
    """並びの 1 つを、隣と入れ替えたもの。動かせなければ None。"""
    if not (0 <= row < len(items) and 0 <= row + step < len(items)):
        return None
    items = list(items)
    items.insert(row + step, items.pop(row))
    return items


def typed(kind, text):
    """文字を、型に合う値にする。合わなければ ValueError。"""
    text = str(text).strip() if kind != "Text" else str(text)
    if kind == "Text" or kind == "Image":
        return text
    if kind == "Boolean":
        if text.lower() in ("true", "オン", "はい", "1"):
            return True
        if text.lower() in ("false", "オフ", "いいえ", "0", ""):
            return False
        raise ValueError
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise ValueError from None
    if not value.is_finite() or kind == "Integer" and value != int(value):
        raise ValueError
    return int(value) if value == int(value) else value


def worded(value):
    return "" if value is None else ("オン" if value else "オフ") if isinstance(value, bool) else str(value)


class ElementPanel(TablePanel, QWidget):
    """desk は、編集を受け付けるシーン編集の画面。"""

    def __init__(self, desk):
        super().__init__(objectName="group")
        self.desk, self.id, self.key, self.state = desk, None, None, "Normal"
        self.closed, self.keep, self.with_pivot, self.trigger = set(), True, False, None
        self.column = QVBoxLayout(self)
        self.column.setContentsMargins(0, 0, 0, 0)
        self.body = QWidget(objectName="group")
        self.column.addWidget(self.body)
        self.fields, self.loaders = {}, []

    # ---- 対象

    @property
    def document(self):
        return self.desk.document

    @property
    def element(self):
        """部品の内容。位置は、選んでいるステートで示しているものとする。"""
        found = next(element for _, element in elements(self.document) if element["id"] == self.id)
        return found | dict(rect=stating.rect_of(self.desk.shown, self.id))

    @property
    def model(self):
        return self.desk.project.model

    def apply(self, items, label, number=None):
        """number は、続けて変えたときに 1 つの操作にまとめる数値の項目の名前。"""
        return self.desk.apply(items, label, merge=(self.id, number) if number else None)

    def set(self, label, number=None, /, **values):
        return self.apply([composing.set_element(self.document, self.id, **values)], label, number)

    # ---- 表示

    def show_element(self, id):
        if id != self.id:
            self.trigger = None
        self.id = id
        element, model = self.element, self.model
        node = self.desk.node_of(id)
        self.arranged = bool(node and node.arranged)
        self.root = self.document.kind == "Prefab" and self.document.data["root"]["id"] == id
        self.stretch = tuple(composing.stretched(element["rect"], axis) for axis in (0, 1))
        data = element["data"]
        published = self.prefab_of(element)
        key = (self.document.kind, self.document.id, id, self.arranged, self.root, self.stretch, data and data.get("valueType"), self.state,
               repr(published and (published.data["properties"], published.data["events"])), repr(composing.names(self.document)),
               repr([sorted(model.scenes), sorted(model.prefabs), sorted(model.styles.data["styles"]), sorted(model.assets.data["assets"]), {id: item["name"] for id, item in model.project.data["inputs"].items()}]),
               repr([item["id"] for item in element.get("options", ())]), self.desk.canvas.document.kind, repr(self.targets()), repr(self.desk.state_words(id)),
               data and (repr(data.get("indexKeys")), self.table_key(element), repr([(name, [(document.id, item["id"], item["name"]) for document, item in found]) for name, found in index_keys(model).items()])))
        if key != self.key:
            self.key = key
            self.rebuild(element)
        self.load(element)

    def prefab_of(self, element):
        name = element.get("prefab") or element.get("itemPrefab")
        return self.model.prefabs.get(name)

    def rebuild(self, element):
        old, self.body = self.body, QWidget(objectName="group")
        column = QVBoxLayout(self.body)
        column.setContentsMargins(0, 0, 0, 0)
        self.fields, self.loaders = {}, []
        self.caption = Caption()
        self.caption.show_words(part_icon(element["type"]), f"{PARTS[element['type']]}のプロパティ")
        column.addWidget(self.caption)
        # ステート編集では、そのステートで変えられるものだけを示す
        for title, build in (("表示", self.build_state), ("位置", self.build_own_place), ("出現と消失の動き", self.build_own_tweens)) if self.desk.marking else (
                             ("基本", self.build_basic), ("配置", self.build_place), ("見た目", self.build_look), ("内容", self.build_content),
                             ("ランタイムで表示する情報", self.build_data), ("操作", self.build_starts), ("カーソルの移動", self.build_moves)):
            self.section = Section(title, self.closed)
            if build(element) is not False:
                column.addWidget(self.section)
        column.addStretch(1)
        self.column.replaceWidget(old, self.body)
        self.body.show()
        old.hide()
        old.deleteLater()
        attach(self.body)

    def add(self, name, label, widget, get=None):
        """欄を加える。get(部品) は、示す値を返す。"""
        self.section.form.add(name, label, widget)
        self.fields[name] = widget
        if get:
            self.loaders.append(lambda element: put(widget, get(element)))
        return widget

    def note(self, text):
        self.section.form.lines.addRow(plain(text, objectName="weak"))

    def load(self, element):
        for loader in self.loaders:
            loader(element)

    # ---- 基本

    def build_basic(self, element):
        self.add("id", "ID", Line(self.id, self.rename, "このシーンの中で、部品を見分ける名前です。変えると、参照している箇所もすべて直します", most=64), lambda element: element["id"])
        self.add("name", "名前", Line("", lambda value: self.set("名前を変える", name=value), "ヒエラルキーに示す名前です。日本語を使えます。空にすると、ID を示します"), lambda element: element["name"])
        self.add("memo", "説明", Memo("", lambda value: self.set("説明を変える", memo=value), "目的や、条件による違いを、AI に伝えます"), lambda element: element["memo"])
        self.add("visible", "", Check("最初から表示する", True, lambda on: self.set("表示を変える", visible=on), "外すと、最初は表示しません。ヒエラルキーでは、薄く示します"), lambda element: element["visible"])
        self.add("enabled", "", Check("有効にする", True, lambda on: self.set("有効かどうかを変える", enabled=on), "外すと、最初は無効とし、操作を受け付けません"), lambda element: element["enabled"])
        self.add("locked", "", Check("ロックする", False, lambda on: self.desk.lock([self.id], on), "ロックすると、画面からも AI からも、変更と削除ができなくなります  Ctrl+L"), lambda element: element["locked"])

    def rename(self, to):
        if reason := self.desk.id_problem(to, [name for name in composing.names(self.document) if name != self.id], "部品"):
            self.desk.tell(reason)
            return False
        return self.desk.rename(self.id, to)

    # ---- ステート

    def build_state(self, element):
        """編集しているステートでの表示。"""
        desk = self.desk
        self.section.form.lines.addRow(plain(part_words(element, self.model), objectName="title"))
        options = [(None, f"指定しない（{stating.SHOWS[desk.rest(self.id)]}）"), *stating.SHOWS.items()]
        self.add("show", desk.show_label, Choice(options, None, lambda value: desk.set_shows([self.id], value),
                                                 "「操作を止める」では、見た目はそのままで、操作を受け付けず、カーソルも移りません。「指定しない」では、親、「共通」、遷移元のどれかに従います"),
                 lambda element: desk.own(self.id).get("show"))
        self.build_hidden()

    def seen(self):
        """ステートで示していて、位置と動きを決められるか。"""
        return bool(self.desk.named) and self.desk.shows[self.id][0] != "Hidden"

    def build_hidden(self):
        """示していないときに、次にすることを示す。"""
        if self.desk.named and not self.seen():
            self.note("このステートでは表示しません。表示すると、位置と、出現と消失の動きを決められます。")

    def build_own_place(self, element):
        """このステートだけの位置。"""
        desk = self.desk
        if not self.seen():
            return False
        if self.arranged:
            self.note("親が自動で整列しているため、位置は変えられません。")
            return None
        own = bool(desk.own(self.id).get("place"))
        self.add("ownPlace", "", Check("このステートだけの位置", own, lambda on: desk.own_place(self.id, on),
                                       "入れると、今の位置を写し、このステートだけの位置にします。外すと、シーン編集の位置に戻ります"), lambda element: bool(desk.own(self.id).get("place")))
        if not own:
            self.note("残している遷移元のステートの位置で示しています。" if stating.borrowed(self.document, desk.named, desk.calls, self.id, "place") else
                      "シーン編集の位置で示しています。キャンバスで動かすと、このステートだけの位置になります。")
            return None
        for axis, label in enumerate(("位置 X", "位置 Y")):
            self.add(("placeX", "placeY")[axis], label, Real(-100000, 100000, 0, lambda value, axis=axis: self.set_place(axis, value), 1, "アンカーからピボットまでの距離です"),
                     lambda element, axis=axis: element["rect"]["position"][axis])
        picker = AnchorPicker()
        picker.picked.connect(lambda across, down: desk.apply_rects([composing.set_anchor(self.document, self.id, across, down, False, True)], [self.id], "アンカーを変える"))
        for names, made in picker.buttons.items():
            # 伸縮するかは、ステートごとには変えられない
            made.setEnabled(tuple(name == "Stretch" for name in names) == self.stretch)
        self.section.form.add("anchor", "アンカー", picker)
        self.fields["anchor"] = picker
        self.loaders.append(lambda element: picker.show_anchor(composing.anchor_names(element["rect"])))
        desk.build_align(self.section.form.lines, [self.id])
        return None

    def set_place(self, axis, value):
        place = list(self.element["rect"]["position"])
        place[axis] = value
        return self.set_rect("位置を変える", f"place{axis}", position=place)

    def build_own_tweens(self, element):
        """このステートで使う Tween。"""
        desk = self.desk
        if not self.seen():
            return False
        self.add("tweens", "使う Tween", Choice(desk.tween_choices(), None, lambda value: desk.use_tween(self.id, value),
                                              "このステートに移るときと離れるときに、この部品をどう動かすかです。中身は、下の「Tween」で変えます"), lambda element: desk.tween_choice(self.id))
        self.note("下の「Tween」で、動きを確かめ、変えられます。変えると、このステートだけの Tween になります。")
        return None

    def set_rect(self, label, number=None, /, **rect):
        return self.desk.set_rect(self.id, label, (self.id, number) if number else None, rect)

    # ---- 配置

    def build_replaced(self):
        """ここでの位置の変更が及ばないステートを示す。"""
        if self.desk.machine and (others := [stating.word(self.document, state) for state in stating.moving(self.document, self.id)]):
            self.note(f"ステート「{'」「'.join(others)}」では、位置を置き換えています。ここで変えても、そのステートの位置は変わりません。")

    def build_place(self, element):
        if self.root:
            self.note("根の部品です。大きさが、置いたときの元の大きさになります。")
        elif self.arranged:
            self.note("親が自動で整列しているため、位置は変えられません。順は、ヒエラルキーで変えられます。")
        else:
            self.build_replaced()
            self.build_anchor()
        for axis, (place, size, mark, low, high) in enumerate((("位置 X", "幅", "W", "左の余白", "右の余白"), ("位置 Y", "高さ", "H", "下の余白", "上の余白"))):
            if self.root or self.arranged:
                self.add(("width", "height")[axis], mark, self.real(axis, "sizeDelta", 0, f"部品の{size}です"), lambda element, axis=axis: element["rect"]["sizeDelta"][axis])
            elif self.stretch[axis]:
                field = Several((low[0], high[0]), [0, 0], lambda values, axis=axis: self.set_rect("余白を変える", f"inset{axis}", **composing.from_insets(
                    self.element["rect"], axis, *values)), tips=(f"親の端からの、{low}です", f"親の端からの、{high}です"))
                self.add(("insetX", "insetY")[axis], ("左右の余白", "上下の余白")[axis], field, lambda element, axis=axis: composing.insets(element["rect"], axis))
            else:
                field = Several(("XY"[axis], mark), [0, 0], lambda values, axis=axis: self.set_axis(axis, values), tips=(
                    f"アンカーからピボットまでの距離です（{place}）", f"部品の{size}です"))
                field.parts[1].setMinimum(0)
                self.add(("axisX", "axisY")[axis], ("横", "縦")[axis], field, lambda element, axis=axis: (element["rect"]["position"][axis], element["rect"]["sizeDelta"][axis]))
        if not self.root:
            self.add("rotation", "角度", Real(-360, 360, 0, lambda value: self.set("角度を変える", "rotation", rect=dict(rotation=value)), 1, "ピボットを中心に、左回りに回します", "°"),
                     lambda element: element["rect"]["rotation"])
            self.add("scale", "倍率", Several(("X", "Y"), [1, 1], lambda values: self.set("倍率を変える", "scale", rect=dict(scale=values)), 0, 1000, 0.1, "ピボットを中心に、拡大か縮小をします。子にも及びます"),
                     lambda element: element["rect"]["scale"])
            self.desk.build_align(self.section.form.lines, [self.id]) if not self.arranged else None

    def real(self, axis, name, low, tip):
        def store(value):
            values = list(self.element["rect"][name])
            values[axis] = value
            return self.set("大きさを変える", f"{name}{axis}", rect={name: values})
        return Real(low, 100000, 0, store, 1, tip)

    def set_axis(self, axis, values):
        rect = self.element["rect"]
        place, size = list(rect["position"]), list(rect["sizeDelta"])
        place[axis], size[axis] = values
        return self.set_rect("配置を変える", f"axis{axis}", position=place, sizeDelta=size)

    def build_anchor(self):
        picker = AnchorPicker()
        picker.picked.connect(self.pick_anchor)
        self.section.form.add("anchor", "アンカー", picker)
        self.fields["anchor"] = picker
        self.loaders.append(lambda element: picker.show_anchor(composing.anchor_names(element["rect"])))
        keep = Check("見た目の位置を保つ", self.keep, lambda on: setattr(self, "keep", on), "アンカーとピボットを変えたときに、画面の上での位置と大きさを変えません")
        both = Check("ピボットも合わせる", self.with_pivot, lambda on: setattr(self, "with_pivot", on), "アンカーを選んだときに、ピボットも同じ位置にします")
        self.fields |= dict(keep=keep, with_pivot=both)
        self.section.form.lines.addRow(line(keep, both))
        for axis, (letter, label, start, end) in enumerate((("X", "アンカー(X)", "左", "右"), ("Y", "アンカー(Y)", "下", "上"))):
            self.add(f"anchor{letter}", label, Several(("Min", "Max"), [0, 0], lambda values, axis=axis: self.set_range(axis, values), 0, 1, 0.5, tips=(
                f"アンカーの範囲の{start}端です。親の{start}端を 0、{end}端を 1 とします", f"アンカーの範囲の{end}端です。親の{start}端を 0、{end}端を 1 とします")),
                lambda element, axis=axis: (element["rect"]["anchorMin"][axis], element["rect"]["anchorMax"][axis]))
        self.add("pivot", "ピボット", Several(("X", "Y"), [0, 0], lambda values: self.set_anchor("ピボットを変える", pivot=values), -100, 100, 0.5, "部品の左下を 0、右上を 1 とする、位置と回転の中心です"),
                 lambda element: element["rect"]["pivot"])

    def pick_anchor(self, across, down):
        self.desk.apply_rects([composing.set_anchor(self.document, self.id, across, down, self.with_pivot, self.keep)], [self.id], "アンカーを変える")

    def set_range(self, axis, values):
        """1 つの軸の、アンカーの範囲。"""
        low, high = (list(self.element["rect"][name]) for name in ("anchorMin", "anchorMax"))
        first, last = values
        if first > last:
            # 追い越したら、変えていないほうを合わせる
            first = last = first if float(first) != float(low[axis]) else last
        low[axis], high[axis] = first, last
        return self.set_anchor("アンカーを変える", anchorMin=low, anchorMax=high)

    def set_anchor(self, label, **values):
        item = dict(op="SetAnchor", **composing.key_of(self.document), id=self.id, keepPosition=self.keep)
        return self.desk.apply_rects([item | values], [self.id], label)

    # ---- 見た目

    def build_look(self, element):
        self.add("opacity", "不透明度", Real(0, 1, 1, lambda value: self.set("不透明度を変える", "opacity", opacity=value), 0.05, "部品と、その子の全体の不透明度です"), lambda element: element["opacity"])
        self.add("style", "スタイル", Choice(choices(self.model, "style", "なし"), None, lambda value: self.set("スタイルを変える", style=value),
                                         "登録した、状態ごとの見た目です。下で、一部だけを変えられます"), lambda element: element["style"])
        self.add("state", "状態", Choice(list(STATES.items()), self.state, self.show_state, "この状態の見た目を編集し、キャンバスで確かめます。データの最初の状態は変わりません"), lambda element: self.state)
        specs = self.model.schemas["Screen"]["$defs"]["State"]["properties"]
        for name, (label, tip) in LOOKS.items():
            spec = specs[name]

            def store(value, name=name):
                if value is None:
                    return self.drop_image(name)
                return self.set(f"{LOOKS[name][0]}を変える", name if "type" in specs[name] and specs[name]["type"] == "number" else None,
                                styleOverrides={self.state: {name: value}})
            widget = field(self.model, name, spec, None if "x-ref" in spec else "#FFFFFFFF" if spec.get("format") else 0, store, label, tip)
            back = button("戻す", "上書きをやめ、スタイルの値に戻します", lambda name=name: self.reset_look(name))
            back.setFixedWidth(44)
            self.section.form.lines.addRow(label, line(widget, back))
            self.fields[name], self.fields[f"{name}-reset"] = widget, back
            title = self.section.form.lines.labelForField(widget.parentWidget())
            self.loaders.append(lambda element, name=name, widget=widget, back=back, title=title: self.load_look(element, name, widget, back, title))

    def load_look(self, element, name, widget, back, title):
        shown = look(self.model, element, {self.state})
        put(widget, shown[name])
        changed = name in element["styleOverrides"].get(self.state, {})
        if isinstance(widget, Tint):
            # スタイルと同じ色でも、上書きとして残せるようにする
            widget.loose = not changed
        back.setEnabled(changed)
        title.setText(f"● {LOOKS[name][0]}" if changed else LOOKS[name][0])
        title.setObjectName("title" if changed else "")
        title.style().unpolish(title)
        title.style().polish(title)

    def drop_image(self, name):
        """画像の上書きをやめる。スタイルの画像は、上書きでは外せない。"""
        if name in self.element["styleOverrides"].get(self.state, {}):
            self.reset_look(name)
        if look(self.model, self.element, {self.state})[name] is None:
            return True
        self.desk.tell("スタイルの画像は、部品の側では外せません。画像の色を透明にするか、別のスタイルを選んでください。")
        return False

    def reset_look(self, name):
        own = self.element["styleOverrides"][self.state]
        # 空になった状態は、残さない
        self.set(f"{LOOKS[name][0]}を戻す", styleOverrides={self.state: {name: None} if len(own) > 1 else None})

    def show_state(self, state):
        self.state = state
        self.desk.show_state(state)
        return True

    # ---- 内容

    def build_content(self, element):
        kind = element["type"]
        specs = self.model.schemas[self.document.kind]["$defs"][kind]["properties"]
        if kind == "Prefab":
            self.build_overrides(element)
        if "text" in element:
            for name, spec in specs["text"]["properties"].items():
                label, tip = TEXT[name]
                start = "" if name == "value" else spec.get("default")
                self.add(f"text.{name}", label if spec["type"] != "boolean" else "", field(
                    self.model, name, spec, start, lambda value, name=name, spec=spec: self.set(f"{TEXT[name][0]}を変える", self.counted(f"text.{name}", spec), text={name: value}), label, tip),
                    lambda element, name=name: element["text"][name])
        for name, spec in specs.items():
            if name in COMMON or name == "indexKey" and tabled(element) or name == "group" and composing.select_groups(self.document)[self.id][1] == "TabView":
                continue
            label, tip = FIELDS[name]
            if name in NUMBERS and kind in ("Slider", "ProgressBar"):
                widget = number(spec, element[name], lambda value, name=name: self.set_number(name, value), tip, step=0.1)
            else:
                start = spec.get("default", element[name])
                widget = field(self.model, name, spec, start, lambda value, name=name, spec=spec: self.set_content(name, value, spec), label, tip)
            if name == "selected" and kind == "DropDown":
                options = [(None, "選ばない"), *((item["id"], item["text"] or item["id"]) for item in element["options"])]
                widget = Choice(options, element["selected"], lambda value: self.set("最初の選択を変える", selected=value), "最初に選ばれている選択肢です")
                label = "最初の選択"
            if name == "button":
                parts = [(None, "合わせない"), *((item["id"], item["id"]) for _, item in elements(self.document) if item["type"] in ("Button", "Prefab"))]
                widget = Choice(parts, element["button"], lambda value: self.set("合わせるボタンを変える", button=value), tip)
            if name == "input":
                # 役割の決まった入力は、ボタンに対応させられない
                known = [item for item in choices(self.model, "input") if kind == "InputGuide" or item[0] not in guiding.FIXED]
                label, tip = ("示す入力", "この入力に割り当てたキーやボタンを示します") if kind == "InputGuide" else (label, tip)
                widget = Choice(known if kind == "InputGuide" else [(None, "なし"), *known], element["input"], lambda value: self.set(f"{FIELDS['input'][0]}を変える", input=value), tip)
            self.add(name, "" if isinstance(widget, Check) else label, widget, lambda element, name=name: element[name])
        if kind == "InputGuide":
            def fit(element):
                self.fields["source"].setEnabled(element["button"] is None)
                self.fields["input"].setEnabled(element["button"] is None and element["source"] == "Input")
            self.loaders.append(fit)
        if kind == "DropDown":
            self.build_options()
        if kind == "TabView" and element["data"] is not None:
            self.build_samples(element)
        if kind == "ListView":
            # 横に動かすリストでは使わない
            self.loaders.append(lambda element: self.fields["fitItems"].setEnabled(element["direction"] == "Vertical"))
            self.build_samples(element)
        return self.section.form.lines.rowCount() > 0

    @staticmethod
    def counted(name, spec):
        """数値の欄は、矢印で続けて変えたときに、1 つの操作にまとめる。"""
        kinds = spec["type"] if isinstance(spec["type"], list) else [spec["type"]]
        return name if {"number", "integer", "array"} & set(kinds) and "enum" not in spec else None

    def set_content(self, name, value, spec):
        label = f"{FIELDS[name][0]}を変える"
        kind = self.element["type"]
        if name == "selected":
            return self.apply(composing.select_one(self.document, self.id, value), label)
        if name == "group" and self.element.get("selected"):
            # 移る先のグループで、すでに選ばれているものがあれば、こちらを外す
            taken = any(composing.select_groups(self.document).get(item["id"]) == (kind, "group", value) and item["selected"] and item["id"] != self.id for _, item in elements(self.document))
            if taken:
                return self.set(label, group=value, selected=False)
        if name == "layout" and self.document.kind != "Prefab":
            return self.apply(flowing.set_tab(self.desk.project, self.document.id, self.id, value), label)
        if name == "itemPrefab":
            # 新しいプレハブが公開していない項目は、見本から外す
            known = self.model.prefabs[value].data["properties"]
            items = [dict(item, values={key: found for key, found in item["values"].items() if key in known and known[key] == self.prefab_of(self.element).data["properties"].get(key)})
                     for item in self.element["sampleItems"]] if self.prefab_of(self.element) else []
            gone = {key: None for key in self.element["bind"] if key not in known}
            bound = gone | ({key: column for key, column in tabling.paired(self.model, self.element | dict(itemPrefab=value), self.table).items() if key not in self.element["bind"]}
                            if tabled(self.element) and self.table else {})
            return self.set(label, itemPrefab=value, sampleItems=items, **(dict(bind=bound) if bound else {}))
        if name == "prefab":
            return self.set(label, prefab=value, overrides={key: None for key in self.element["overrides"]})
        return self.set(label, self.counted(name, spec), **{name: value})

    def set_number(self, name, value):
        """最小、最大、値の関係が崩れないように、ほかの値も合わせる。"""
        now = {key: self.element[key] for key in ("min", "max", "value")} | {name: value}
        if name == "step":
            return self.set("刻みを変える", "step", step=value)
        if now["min"] >= now["max"]:
            self.desk.tell("最小は、最大より小さくしてください。")
            return False
        if name == "value" and not now["min"] <= value <= now["max"]:
            self.desk.tell(f"値は、最小 {now['min']} から最大 {now['max']} までにしてください。")
            return False
        now["value"] = min(max(now["value"], now["min"]), now["max"])
        return self.set(f"{FIELDS[name][0]}を変える", name, **now)

    # ---- 選択肢

    def build_options(self):
        table = Table(["ID", "テキスト"], self.option_changed, "開いたときに並べる選択肢です。押して書き換えられます")
        self.fields["options"] = table
        self.section.form.lines.addRow(QLabel("選択肢"))
        self.section.form.lines.addRow(table)
        self.section.form.lines.addRow(line(button("追加", "選択肢を、最後に追加します", self.add_option), button("削除", "選んだ選択肢を削除します", self.remove_option),
                                            button("上へ", "選んだ選択肢を、1 つ前にします", lambda: self.shift_options(-1)), button("下へ", "選んだ選択肢を、1 つ後にします", lambda: self.shift_options(1))))
        self.loaders.append(lambda element: table.load([(item["id"], item["text"]) for item in element["options"]]))

    @property
    def options(self):
        return copy.deepcopy(self.element["options"])

    def set_options(self, items, label, **more):
        return self.set(label, options=items, **more)

    def option_changed(self, row, column, text):
        items = self.options
        if column == 1:
            items[row]["text"] = text
            return self.set_options(items, "選択肢の文を変える")
        if reason := self.desk.id_problem(text, [item["id"] for index, item in enumerate(items) if index != row], "選択肢"):
            self.desk.tell(reason)
            return False
        before, items[row]["id"] = items[row]["id"], text
        return self.set_options(items, "選択肢の ID を変える", **(dict(selected=text) if self.element["selected"] == before else {}))

    def add_option(self):
        items = self.options
        items.append(dict(id=flowing.counted("Option", [item["id"] for item in items]), text=f"選択肢 {len(items) + 1}"))
        self.set_options(items, "選択肢を追加する")

    def remove_option(self):
        row, items = self.fields["options"].currentRow(), self.options
        if 0 <= row < len(items):
            gone = items.pop(row)["id"]
            self.set_options(items, "選択肢を削除する", **(dict(selected=None) if self.element["selected"] == gone else {}))

    def shift_options(self, step):
        table = self.fields["options"]
        row = table.currentRow()
        if (items := shift(self.options, row, step)) and self.set_options(items, "選択肢の順を変える"):
            self.fields["options"].setCurrentCell(row + step, 0)

    # ---- リストの見本

    def build_samples(self, element):
        if tabled(element):
            return
        prefab = self.prefab_of(element)
        names = ["文"] if element["type"] == "TabView" else list(prefab.data["properties"]) if prefab else []
        table = Table([*names, "状態"], self.sample_changed, "編集画面とプレビューで示す、見本の項目です。押して書き換えられます", 160)
        self.fields["sampleItems"], self.sample_names = table, names
        self.section.form.lines.addRow(QLabel("見本の項目"))
        self.section.form.lines.addRow(table)
        self.section.form.lines.addRow(line(button("追加", "選んだ項目の内容を写して、最後に追加します", self.add_sample), button("削除", "選んだ項目を削除します", self.remove_sample),
                                            button("上へ", "選んだ項目を、1 つ前にします", lambda: self.shift_samples(-1)), button("下へ", "選んだ項目を、1 つ後にします", lambda: self.shift_samples(1))))

        def load(element):
            if element["type"] == "TabView":
                states = [(name, label) for name, label in VALUES["state"].items() if name != "Selected"]
                table.load([[item["text"], (states, item["state"])] for item in element["sampleItems"]])
                return
            kinds = prefab.data["properties"] if prefab else {}
            images = [(None, "既定"), *choices(self.model, "asset:Image")]
            switch = [(None, "既定"), (True, "オン"), (False, "オフ")]
            table.load([[*((images, item["values"].get(name)) if kinds[name]["valueType"] == "Image" else (switch, item["values"].get(name)) if kinds[name]["valueType"] == "Boolean"
                           else worded(item["values"].get(name)) for name in names), (list(VALUES["state"].items()), item["state"])] for item in element["sampleItems"]])
        self.loaders.append(load)

    @property
    def samples(self):
        return copy.deepcopy(self.element["sampleItems"])

    def set_samples(self, items, label):
        return self.set(label, sampleItems=items)

    def sample_changed(self, row, column, value):
        items = self.samples
        if column == len(self.sample_names):
            items[row]["state"] = value
            return self.set_samples(items, "見本の状態を変える")
        if self.element["type"] == "TabView":
            items[row]["text"] = value
            return self.set_samples(items, "見本の文を変える")
        name = self.sample_names[column]
        kind = self.prefab_of(self.element).data["properties"][name]["valueType"]
        if value in (None, ""):
            items[row]["values"].pop(name, None)
        else:
            try:
                items[row]["values"][name] = value if kind in ("Image", "Boolean") else typed(kind, value)
            except ValueError:
                self.desk.tell(f"{name} には、{VALUES['valueType'][kind]}を入力してください。")
                return False
        return self.set_samples(items, "見本の値を変える")

    def add_sample(self):
        items, row = self.samples, self.fields["sampleItems"].currentRow()
        items.append(copy.deepcopy(items[row]) if 0 <= row < len(items) else {})
        if self.set_samples(items, "見本の項目を追加する"):
            self.fields["sampleItems"].setCurrentCell(len(items) - 1, 0)

    def remove_sample(self):
        items, row = self.samples, self.fields["sampleItems"].currentRow()
        if 0 <= row < len(items):
            del items[row]
            self.set_samples(items, "見本の項目を削除する")

    def shift_samples(self, step):
        row = self.fields["sampleItems"].currentRow()
        if (items := shift(self.samples, row, step)) and self.set_samples(items, "見本の順を変える"):
            self.fields["sampleItems"].setCurrentCell(row + step, 0)

    # ---- プレハブの、公開された項目

    def build_overrides(self, element):
        prefab = self.prefab_of(element)
        if prefab is None:
            return
        if element["prefab"] in self.model.prefabs:
            self.section.form.lines.addRow(button("プレハブを編集する", "このプレハブを、タブで開きます。変えると、置いたすべての場所に反映します", lambda: self.desk.open_prefab(self.element["prefab"])))
        inner = {item["id"]: item for _, item in elements(prefab)}
        for name, item in prefab.data["properties"].items():
            kind, first = item["valueType"], inner.get(item["element"], {})
            for part in item["path"].split("."):
                first = first.get(part) if isinstance(first, dict) else None

            def store(value, name=name):
                return self.set(f"{name} を変える", overrides={name: value})
            tip = f"プレハブが公開した項目です（{item['element']} の {item['path']}）"
            if kind == "Image":
                widget = Choice(choices(self.model, "asset:Image"), first, store, tip)
            elif kind == "Boolean":
                widget = Check(name, first, store, tip)
            elif kind in ("Integer", "Number"):
                widget = Real(-1e9, 1e9, first if isinstance(first, (int, Decimal)) else 0, store, 1, tip)
                widget.setDecimals(0 if kind == "Integer" else 3)
            else:
                widget = Line(str(first or ""), store, tip, most=1000)
            back = button("戻す", "上書きをやめ、部品の値に戻します", lambda name=name: self.set(f"{name} を戻す", overrides={name: None}))
            back.setFixedWidth(44)
            self.section.form.lines.addRow(name, line(widget, back))
            self.fields[f"overrides.{name}"] = widget

            def load(element, name=name, widget=widget, back=back, first=first):
                changed = element["overrides"].get(name) is not None
                back.setEnabled(changed)
                value = element["overrides"][name] if changed else first
                put(widget, value if not isinstance(widget, Real) or isinstance(value, (int, Decimal)) else 0)
            self.loaders.append(load)

    # ---- ランタイムで表示する情報

    def build_data(self, element):
        data = element["data"]
        label, tip = ("タブをランタイムの情報から並べる", "タブの数と文を、ランタイムが実行中に決めます。中のタブは、ひな形の 1 つだけになり、どのタブでも同じ遷移をします。今のタブの文は、見本に移します") \
            if element["type"] == "TabView" else ("ランタイムの情報を表示する", "ランタイムが、実行中に内容を決める部品にします。編集画面では、見本の値を示します")
        self.add("data", "", Check(label, False, self.switch_data, tip), lambda element: element["data"] is not None)
        if data is None:
            return
        self.build_source(element)
        if tabled(element):
            self.build_table(element)
            return
        self.add("data.key", "名前", Line("", lambda value: self.set("情報の名前を変える", data=dict(key=value)) if value.strip() else False, "ランタイムの、どの情報かを表す名前です（例: player.money）"),
                 lambda element: element["data"]["key"])
        kinds = [(name, label) for name, label in VALUES["valueType"].items() if (name == "List") == (element["type"] in ("ListView", "TabView")) or name == data["valueType"]]
        self.add("data.valueType", "型", Choice(kinds, data["valueType"], self.set_type, "値の型です"), lambda element: element["data"]["valueType"])
        kind = data["valueType"]
        if kind != "List":
            tip = "編集画面、プレビュー、PNG で示す見本です。空にすると、内容の値を示します"

            def store(value):
                if value in (None, ""):
                    return self.set("見本の値を変える", data=dict(sample=None))
                try:
                    return self.set("見本の値を変える", data=dict(sample=value if kind in ("Image", "Boolean") else typed(kind, value)))
                except ValueError:
                    self.desk.tell(f"見本には、{VALUES['valueType'][kind]}を入力してください。")
                    return False
            if kind == "Image":
                widget = Choice([(None, "見本なし"), *choices(self.model, "asset:Image")], None, store, tip)
            elif kind == "Boolean":
                widget = Choice([(None, "見本なし"), (True, "オン"), (False, "オフ")], None, store, tip)
            else:
                widget = Line("", store, tip, most=1000)
            self.add("data.sample", "見本", widget, lambda element: element["data"]["sample"] if kind in ("Image", "Boolean") else worded(element["data"]["sample"]))
            if kind not in ("Image", "Boolean"):
                self.add("data.format", "書式", Line("", lambda value: self.set("書式を変える", data=dict(format=value)), "{value} が、値に置き換わります（例: {value} G）", most=200), lambda element: element["data"]["format"])
        self.build_index_keys(data)
        self.add("data.memo", "説明", Memo("", lambda value: self.set("情報の説明を変える", data=dict(memo=value)), "更新する時期や、条件を、AI に伝えます"), lambda element: element["data"]["memo"])

    def build_index_keys(self, data):
        """内容を決めるのに使う、選んだ番号。渡す部品のある名前を並べる。"""
        known = index_keys(self.model)
        # 自分だけが渡す番号は、自分の内容を決めるのに使えない
        known = {name: found for name, found in known.items() if any((document.id, element["id"]) != (self.document.id, self.id) for document, element in found)}
        names = [*sorted(known), *(name for name in data["indexKeys"] if name not in known)]
        if not names:
            return
        self.section.form.lines.addRow(QLabel("使う番号"))
        for name in names:
            places = "、".join(f"{scene_name(document)} の {element['name'] or element['id']}" for document, element in known.get(name, ()))
            self.add(f"data.indexKeys.{name}", "", Check(name if places else f"{name}（渡す部品がありません）", False, lambda on, name=name: self.use_index(name, on),
                                                         f"この番号で、表示する内容が決まります。番号を渡す部品: {places or 'なし'}"),
                     lambda element, name=name: name in element["data"]["indexKeys"])

    def use_index(self, name, on):
        found = [item for item in self.element["data"]["indexKeys"] if item != name]
        return self.set("使う番号を変える", data=dict(indexKeys=[*found, name] if on else found))

    def switch_data(self, on):
        kind = self.element["type"]
        if not on and tabled(self.element):
            return self.set("テーブルの表示をやめる", data=None, **(dict(bind=None, selection=None, itemEnabledWhen=None) if kind in LISTS else {}))
        if kind == "TabView":
            lost = [tab["id"] for tab in self.element["children"][1:] if tab["layout"] or tab["interactions"]] if on and self.document.kind != "Prefab" else []
            if lost and self.desk.host.ask("タブの並べ方を変える", f"{'、'.join(lost)} の遷移がなくなります。最初のタブの遷移を、どのタブでも使います。", ["変える", "キャンセル"]) != 0:
                return False
            return self.apply(composing.tabs_from_data(self.desk.project, self.document, self.id, on), "タブの並べ方を変える")
        return self.set("ランタイムの情報を追加する" if on else "ランタイムの情報をやめる", data=dict(key=self.id, valueType=self.first_type(kind)) if on else None)

    @staticmethod
    def first_type(kind):
        return dict(ListView="List", TabView="List", Image="Image", CheckBox="Boolean", Slider="Number", ProgressBar="Number").get(kind, "Text")

    def set_type(self, kind):
        return self.set("情報の型を変える", data=dict(valueType=kind, sample=None))

    # ---- 操作

    def build_starts(self, element):
        if self.document.kind == "Prefab" or "interactions" not in element:
            return False
        lines = self.section.form.lines
        self.starts = QListWidget(toolTip="部品の操作で始まる動作です。押すと、下で編集できます")
        self.starts.setFixedHeight(76)
        self.starts.itemClicked.connect(self.pick_start)
        self.starts.itemActivated.connect(self.pick_start)
        lines.addRow(self.starts)
        self.start_button = QPushButton("操作を追加", toolTip="この部品の操作に、動作の並びを追加します")
        self.start_menu = QMenu(self.start_button)
        self.start_menu.aboutToShow.connect(self.fill_starts)
        self.start_button.setMenu(self.start_menu)
        lines.addRow(self.start_button)
        self.start_panel = StartPanel(self.desk, inside=True)
        lines.addRow(self.start_panel)
        self.loaders.append(self.load_starts)

    def ports(self):
        return [port for port in graph.ports(self.model, self.document) if port.element == self.id and port.depth == 0]

    def load_starts(self, element):
        self.starts.clear()
        found = self.ports()
        shown = None
        for port in found:
            item = QListWidgetItem(graph.EVENTS.get(port.event, port.event) + ("（レイアウトを開く）" if port.fixed == "tab" else "") + ("　（動作なし）" if port.empty else ""))
            item.setData(ROLE, (port.event, port.fixed))
            self.starts.addItem(item)
            if (port.event, port.fixed) == self.trigger:
                self.starts.setCurrentItem(item)
                shown = port
        if shown is None and len(found) == 1:
            shown, self.trigger = found[0], (found[0].event, found[0].fixed)
            self.starts.setCurrentRow(0)
        self.start_panel.setVisible(shown is not None)
        if shown is not None:
            panel = self.start_panel
            screen = panel.screen if panel.port is not None and panel.port.start == shown.start and panel.screen in flowing.using(self.desk.project, self.document.id) else None
            panel.show_port(self.document.id, shown, screen)

    def pick_start(self, item):
        self.trigger = tuple(item.data(ROLE))
        self.load_starts(self.element)

    def fill_starts(self):
        self.start_menu.clear()
        for event in flowing.events(self.desk.project, self.document.id, self.id):
            entry = self.start_menu.addAction(graph.EVENTS.get(event, event))
            entry.setToolTip(EVENT_TIPS.get(event, OWN_EVENT))
            entry.triggered.connect(lambda _, event=event: self.add_start(event))
        if self.start_menu.isEmpty():
            self.start_menu.addAction("追加できる操作がありません").setEnabled(False)
        attach(self.start_menu)

    def add_start(self, event):
        items, _ = flowing.add_start(self.desk.project, self.document.id, self.id, event)
        self.trigger = event, None
        self.desk.apply(items, "操作を追加する")

    # ---- カーソルの移動

    def targets(self):
        """移動先に選べる部品。レイアウトでは、一緒に表示しているスクリーンの部品も選べる。"""
        found = [(id, id) for id in (element["id"] for _, element in elements(self.document) if element["type"] in focusing.OPERABLE | {"Prefab"}) if id != self.id]
        for scene in self.desk.linkable():
            found += [(f"{scene.id}/{element['id']}", f"{scene.id} の {element['id']}") for _, element in elements(scene) if element["type"] in focusing.OPERABLE | {"Prefab"}]
        return found

    def build_moves(self, element):
        if "navigation" not in element:
            return False
        if "focusable" in element:
            self.add("focusable", "", Check("カーソルを合わせられる", True, lambda on: self.set("カーソルを合わせられるかを変える", focusable=on), "外すと、コンソール操作のカーソルが止まりません"), lambda element: element["focusable"])
        for side, label in SIDES.items():
            options = [("Auto", "自動（近い部品）"), ("None", "移動しない"), *self.targets()]
            self.add(f"navigation.{side}", label, Choice(options, "Auto", lambda value, side=side: self.set_move(side, value), f"{label}の入力で、カーソルが移る部品です"),
                     lambda element, side=side: self.shown_move(element["navigation"][side]))

    @staticmethod
    def shown_move(value):
        return f"{value['scene']}/{value['element']}" if isinstance(value, dict) else value

    def set_move(self, side, value):
        scene, _, name = value.rpartition("/")
        return self.apply(composing.set_navigation(self.document, self.id, side, name, scene or None), f"{SIDES[side]}の移動先を変える")
