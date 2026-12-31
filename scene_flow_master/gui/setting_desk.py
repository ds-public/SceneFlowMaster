"""管理ファイルの設定を、たためる分類に分けて編集する画面の土台。共通設定、トースト、汎用ダイアログで使う。"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QScrollArea, QVBoxLayout, QWidget

from .desk import Desk
from .element_panel import Section
from .fields import Check, Choice, Real, Several
from .schema_fields import put
from .tips import attach
from .widgets import panel


class SettingDesk(Desk):
    """groups() で、(分類の名前, 欄を並べる関数) を返す。"""

    def __init__(self, host):
        super().__init__(host)
        self.closed, self.key, self.fields, self.loaders = set(), None, {}, []

    @property
    def data(self):
        return self.model.project.data

    def build_settings(self, title):
        """設定の欄を並べる枠と、その中のレイアウト。"""
        box, column = panel(title)
        self.scroll = QScrollArea(widgetResizable=True)
        self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        inner = QWidget(objectName="group")
        self.room = QVBoxLayout(inner)
        self.room.setContentsMargins(0, 0, 8, 0)
        self.body = QWidget(objectName="group")
        self.room.addWidget(self.body)
        self.room.addStretch(1)
        self.scroll.setWidget(inner)
        column.addWidget(self.scroll, 1)
        return box, column

    def rebuild(self):
        old, self.body = self.body, QWidget(objectName="group")
        column = QVBoxLayout(self.body)
        column.setContentsMargins(0, 0, 0, 0)
        self.fields, self.loaders = {}, []
        for title, build in self.groups():
            self.section = Section(title, self.closed)
            build()
            column.addWidget(self.section)
        self.room.replaceWidget(old, self.body)
        self.body.show()
        old.hide()
        old.deleteLater()
        attach(self.body)

    def load(self):
        for loader in self.loaders:
            loader(self.data)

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
        return self.apply([dict(op="SetProject", values=value)], label, (name, merge) if merge else None)

    def real(self, name, label, words, tip, low=0, high=600, step=0.05, suffix=" 秒"):
        return self.add(name, label, Real(low, high, 0, lambda value: self.set(name, value, words, True), step, tip, suffix))

    def several(self, name, label, words, tip, marks, low, high, step=1):
        return self.add(name, label, Several(marks, [0] * len(marks), lambda values: self.set(name, values, words, True), low, high, step, tip))

    def check(self, name, text, words, tip):
        return self.add(name, "", Check(text, False, lambda on: self.set(name, on, words), tip))

    def choose(self, name, label, words, tip, options):
        return self.add(name, label, Choice(options, options[0][0], lambda value: self.set(name, value, words), tip))

    def show_place(self, path):
        """データの場所の欄を示す。"""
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
