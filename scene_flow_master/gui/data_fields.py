"""テーブルの列と、値の指定を選ぶ欄。documents/05-GuiSpecification.md 第 3.3 節。

どちらも一覧から選ぶ。名前は手で打たせない。型の合わないものは暗くし、理由を示す。
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QMenu, QPushButton, QSizePolicy, QWidget

from ..application import tabling
from ..core.dataset import LABELS, alike, class_of
from .fields import Choice, _Field
from .scene_dialogs import Asking
from .tips import attach

APART = "型が合わないため、選べません"
LIST = "配列の列は、使えません"
# 一度に並べる行の数
ROWS = 100


def typed(kind, text):
    from .element_panel import typed as read
    return read(kind, text)


def column_menu(menu, model, table, fits, picked, prefix="", spec=lambda name: name):
    """列の一覧を menu に並べる。参照の列は、開くと先の列を選べる。picked には、. でつないだ名前を spec に通したものを渡す。"""
    for name, item in table.columns.items():
        kind, whole = class_of(item), prefix + name
        text, to = f"{tabling.label(item)}（{LABELS[kind]}）", item.get("reference")
        reason = LIST if item["length"] else "" if fits(kind) else APART
        other = tabling.found(model).get(to["table"]) if to and not item["length"] else None
        if other is None:
            _entry(menu, text, spec(whole), reason, item.get("description", ""), picked)
            continue
        inner = menu.addMenu(text)

        def fill(inner=inner, other=other, whole=whole, reason=reason, item=item, kind=kind):
            inner.clear()
            _entry(inner, f"この列の値（{LABELS[kind]}）", spec(whole), reason, item.get("description", ""), picked)
            inner.addSection(f"参照先 {tabling.label(other.definition)}")
            column_menu(inner, model, other, fits, picked, whole + ".", spec)
            attach(inner)
        inner.aboutToShow.connect(fill)


def _entry(menu, text, value, reason, tip, picked):
    entry = menu.addAction(text)
    entry.setData(value)
    entry.setEnabled(not reason)
    entry.setToolTip(reason or tip or "これを使います")
    entry.triggered.connect(lambda _: picked(value))
    return entry


class PickField(_Field, QPushButton):
    """押すと一覧を開き、1 つを選ぶ欄。狭ければ、文を省いて示す。"""

    def __init__(self, value, changed, tip=""):
        super().__init__()
        self.tip, self.now, self.words = tip, value, ""
        self.setStyleSheet("text-align: left;")
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setMinimumWidth(48)
        self.choices = QMenu(self)
        self.choices.aboutToShow.connect(self.open_choices)
        self.setMenu(self.choices)
        self.begin(value, changed)

    def open_choices(self):
        self.choices.clear()
        self.fill_choices(self.choices)
        if self.choices.isEmpty():
            self.choices.addAction("選べるものがありません").setEnabled(False)
        attach(self.choices)

    def put(self, value):
        self.now, self.words = value, self.word(value)
        self.setToolTip(f"{self.words}\n{self.tip}" if self.tip else self.words)
        self.elide()

    def take(self):
        return self.now

    def pick(self, value):
        self.now = value
        self.commit()
        self.put(self.known)

    def elide(self):
        self.setText(self.fontMetrics().elidedText(self.words, Qt.TextElideMode.ElideRight, max(20, self.width() - 26)).replace("&", "&&"))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.elide()


class ColumnField(PickField):
    """table の列。none があれば、選ばないときの表示とする。"""

    def __init__(self, model, table, value, changed, tip="", fits=lambda kind: True, none=None):
        self.model, self.table, self.fits, self.none = model, table, fits, none
        super().__init__(value, changed, tip)

    def word(self, value):
        if value is None:
            return self.none or "（選んでください）"
        if tabling.kind_of(self.model, self.table, value) is None:
            return f"{value}（ありません）"
        name = self.table.columns[value].get("displayName") if value in self.table.columns else ""
        return f"{value}　{name}" if name else value

    def fill_choices(self, menu):
        if self.none:
            _entry(menu, self.none, None, "", "", self.pick)
            menu.addSeparator()
        column_menu(menu, self.model, self.table, self.fits, self.pick)


class ConstDialog(Asking):
    """決まった値を 1 つ入力する。kinds は、使える型。"""

    def __init__(self, parent, value, kinds):
        super().__init__(parent, "決まった値", "決定")
        now = "Boolean" if isinstance(value, bool) else "Text" if isinstance(value, str) else "Integer" if isinstance(value, int) else "Number" if value is not None else None
        first = now if now in kinds else "Integer" if "Integer" in kinds else next(kind for kind in LABELS if kind in kinds)
        self.kind = Choice([(kind, text) for kind, text in LABELS.items() if kind in kinds], first, lambda value: self.check(), "値の型です")
        self.line = QLineEdit("" if value is None or now not in kinds else tabling.cell_word(value), toolTip="比べるか、渡す値です。真偽値は、オンかオフと書きます")
        self.line.textChanged.connect(self.check)
        self.form.addRow("型", self.kind)
        self.form.addRow("値", self.line)
        self.close_form()
        self.line.selectAll()
        self.line.setFocus()

    def problem(self):
        kind = self.kind.currentData()
        if kind == "Boolean" and not self.line.text().strip():
            return "オンかオフを入力してください。"
        try:
            self.value = typed(kind, self.line.text())
        except ValueError:
            return f"{LABELS[kind]}を入力してください。"
        return ""


class ValueField(PickField):
    """値の指定。kind は合わせる型で、None なら何でもよい。

    row は、調べている行のテーブル。rows は、決まった値を行から選ぶときのテーブル。key なら、rows の行を指す値とする。
    """

    def __init__(self, model, value, changed, tip="", kind=None, row=None, rows=None, key=False):
        self.model, self.kind, self.row, self.rows, self.key = model, kind, row, rows, key
        super().__init__(value, changed, tip)

    def fits(self, kind):
        return self.kind is None or alike(self.kind, kind)

    def word(self, value):
        if value is None:
            return "（選んでください）"
        if self.rows is not None and "const" in value and self.rows.place(value["const"]) is not None:
            return tabling.row_word(self.rows, value["const"])
        return tabling.value_word(self.model, value)

    def fill_choices(self, menu):
        model, tables = self.model, tabling.found(self.model)
        if self.row is not None:
            column_menu(menu.addMenu("この行の列"), model, self.row, self.fits, self.pick, spec=lambda name: dict(column=name))
        chosen = menu.addMenu("選んだもの")
        for name, item in model.project.data["selections"].items():
            other = tables.get(item["table"])
            if other is None or not tabling.keyed(other):
                continue
            inner = chosen.addMenu(f"{name}　{other.definition.get('displayName', '') or other.name}")
            kind = class_of(other.columns[other.primary[0]])
            reason = f"{self.rows.name} の行ではないため、選べません" if self.key and other.name != self.rows.name else "" if self.fits(kind) else APART
            _entry(inner, f"選んだ行のキー（{LABELS[kind]}）", dict(selection=name), reason, item["memo"], self.pick)
            inner.addSection("選んだ行の列")
            column_menu(inner, model, other, self.fits, self.pick, spec=lambda column, name=name: dict(selection=name, column=column))
            attach(inner)
        chosen.setEnabled(not chosen.isEmpty())
        singles = [table for table in tables.values() if not table.primary]
        alone = menu.addMenu("1 行だけのテーブル")
        alone.setEnabled(bool(singles))
        for table in singles:
            inner = alone.addMenu(tabling.label(table.definition))
            column_menu(inner, model, table, self.fits, self.pick, spec=lambda column, name=table.name: dict(table=name, column=column))
            attach(inner)
        stages = menu.addMenu("今のステート")
        stages.setEnabled(self.fits("Text") and bool(tabling.staged(model)))
        for document in tabling.staged(model) if stages.isEnabled() else ():
            _entry(stages, f"{document.id}　{document.data['name']}", dict(state=document.id), "", "このシーンの、今のステートの ID です", self.pick)
        menu.addSeparator()
        if self.rows is not None and self.rows.rows:
            inner = menu.addMenu("決まった行")
            for key, text in tabling.row_choices(self.rows, ROWS):
                _entry(inner, text, dict(const=key), "", "この行を使います", self.pick)
        entry = menu.addAction("決まった値…")
        entry.setToolTip("値を入力します")
        entry.triggered.connect(lambda _: self.type_value())

    def type_value(self):
        kinds = {kind for kind in LABELS if self.fits(kind)}
        now = self.known.get("const") if self.known else None
        dialog = ConstDialog(self, now, kinds)
        hold = getattr(self.window(), "hold", lambda run: run())
        if hold(dialog.exec):
            self.pick(dict(const=dialog.value))
        dialog.deleteLater()


def referred(model, table, name):
    """列の値が指す行のテーブル。参照でも、キーでもなければ None。"""
    *steps, last = name.split(".")
    for step in steps:
        to = table.columns.get(step, {}).get("reference")
        table = tabling.found(model).get(to["table"]) if to else None
        if table is None:
            return None
    if (last,) == table.primary:
        return table
    to = table.columns.get(last, {}).get("reference")
    other = tabling.found(model).get(to["table"]) if to else None
    return other if other is not None and other.primary == (to["column"],) else None


def small(text, tip, action, on=True):
    made = QPushButton(text, toolTip=tip, enabled=on)
    made.setFixedWidth(26)
    made.setStyleSheet("padding-left: 0; padding-right: 0;")
    made.clicked.connect(lambda: action())
    return made


def spread(*pairs):
    """(欄, 幅の割合) を、横に並べる。"""
    box = QWidget(objectName="group")
    line = QHBoxLayout(box)
    line.setContentsMargins(0, 0, 0, 0)
    line.setSpacing(3)
    for widget, share in pairs:
        line.addWidget(widget, share)
    return box


def compare(value, changed, kind):
    """比べ方。真偽値では、等しいかどうかだけを選べる。"""
    names = [item for item in tabling.IS.items() if kind != "Boolean" or item[0] in ("Equal", "NotEqual")]
    made = Choice(names, value, changed, "＝ 等しい　≠ 等しくない　＜ 小さい　≦ 以下　＞ 大きい　≧ 以上")
    made.setMinimumContentsLength(1)
    made.setFixedWidth(52)
    return made
