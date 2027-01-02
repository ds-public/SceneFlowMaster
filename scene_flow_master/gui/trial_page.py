"""確認用データの画面。documents/05-GuiSpecification.md 第 9.1 節。

左に一覧、右に内容を示す。テーブルの行は、実データの行を写してから書き換える。
"""

import copy

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHeaderView, QLabel, QListWidget, QListWidgetItem, QSplitter, QVBoxLayout

from ..application import editing, tabling
from ..core import testing
from ..core.dataset import LABELS, class_of
from ..core.problem import Problem
from ..core.structure import FAILED
from .element_panel import Table, typed, worded
from .fields import Check, Choice, Line, Memo, Real
from .flow_inspector import button, line
from .rooms import Rooms
from .scene_dialogs import NameDialog
from .schema_fields import choices
from .scene_names import VALUES
from .setting_desk import SettingDesk
from .tips import attach
from .widgets import panel, plain

ROLE = Qt.ItemDataRole.UserRole


class RowsEditor:
    """確認用データの中の、テーブルごとの行。path は、data の中の場所（tables か calls.*.tables）。"""

    def __init__(self, page, path, prefix, note):
        self.page, self.path, self.prefix, self.name = page, path, prefix, page.tables_at.get(prefix)
        written, tables = self.written, page.tables()
        if self.name not in tables:
            self.name = next((name for name in written if name in tables), next(iter(tables), None))
        lines = page.section.form.lines
        if self.name is None:
            page.note("テーブルを読めません。「共通設定」の「実データ」を確かめてください。")
            return
        names = [(name, f"● {tabling.label(table.definition)}" if name in written else tabling.label(table.definition)) for name, table in tables.items()]
        page.add(f"{prefix}.table", "テーブル", Choice(names, self.name, self.choose, "差し替えるテーブルを選びます。● は、差し替えているものです"), lambda data: self.name)
        page.add(f"{prefix}.replace", "", Check(note, False, self.switch, "入れると、今の行を写します。書き換えても、TableMaster のデータは変わりません"), lambda data: self.name in written)
        if self.name not in written:
            return
        columns = self.table.columns
        titles = [item.get("displayName") or name for name, item in columns.items()]
        grid = page.fields[f"{prefix}.rows"] = Table(titles, self.change, "押して書き換えられます。値なし（null）を使える列では、空にすると、値なしになります", 220)
        grid.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        for index, (name, item) in enumerate(columns.items()):
            to = item.get("reference")
            grid.horizontalHeaderItem(index).setToolTip("\n".join(filter(None, (f"{name}（{LABELS[class_of(item)]}）", item.get("description", ""), to and f"{to['table']} の {to['column']} を指します"))))
        lines.addRow(grid)
        lines.addRow(line(button("追加", "選んだ行を写して、最後に追加します", self.add), button("削除", "選んだ行を削除します", self.remove)))
        page.loaders.append(lambda data: grid.load([self.words(row) for row in self.rows]))

    @property
    def table(self):
        return tabling.found(self.page.model)[self.name]

    @property
    def written(self):
        found = self.page.values
        for part in self.path:
            found = found.get(part) or {}
        return found

    @property
    def rows(self):
        return copy.deepcopy(self.written.get(self.name, []))

    def words(self, row):
        """1 行の、表に示す値。真偽値は、一覧から選ぶ。"""
        made = []
        for name, item in self.table.columns.items():
            value = row.get(name)
            if item["type"] == "bool" and not item["length"]:
                made.append(([*([(None, "")] if item["nullable"] else []), (True, "オン"), (False, "オフ")], value))
            else:
                made.append(tabling.cell_word(value))
        return made

    def choose(self, name):
        self.page.tables_at[self.prefix] = name
        self.page.renew()

    def store(self, rows, label):
        values = {self.name: rows}
        for part in reversed(self.path):
            values = {part: values}
        return self.page.set(f"{label}（{self.name}）", **values)

    def switch(self, on):
        if not on:
            return self.store(None, "行の差し替えをやめる")
        base = self.page.shown_tables(self.prefix != "tables").get(self.name, self.table)
        return self.store(tabling.json_rows(base), "行を差し替える")

    def change(self, index, at, value):
        rows, (name, column) = self.rows, list(self.table.columns.items())[at]
        if isinstance(value, str):
            try:
                value = tabling.cell_value(column, value, typed)
            except ValueError:
                self.page.tell(f"{column.get('displayName') or name} には、{LABELS[class_of(column)]}{'を ' + str(column['length']) + ' 個、「、」で区切って' if column['length'] else 'を'}入力してください。")
                return False
        rows[index][name] = value
        return self.store(rows, "行を変える")

    def add(self):
        grid, rows = self.page.fields[f"{self.prefix}.rows"], self.rows
        if rows and not self.table.primary and self.table.definition["rowMode"] == "single":
            self.page.tell(f"{self.name} は、1 行だけのテーブルです。")
            return
        rows.append(tabling.new_row(self.table, rows, grid.currentRow()))
        if self.store(rows, "行を追加する"):
            self.page.fields[f"{self.prefix}.rows"].setCurrentCell(len(rows) - 1, 0)

    def remove(self):
        rows, at = self.rows, self.page.fields[f"{self.prefix}.rows"].currentRow()
        if 0 <= at < len(rows):
            del rows[at]
            self.store(rows, "行を削除する")


class TrialPage(SettingDesk):
    """共通設定のボタンで開く。"""

    TITLE = "確認用データ"

    def __init__(self, host):
        super().__init__(host)
        self.id, self.call, self.tables_at = None, None, {}
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 4, 0, 0)
        whole = QSplitter(childrenCollapsible=False)
        left, room = panel("確認用データ")
        room.addWidget(plain("お金が少ないときや、品がないときなど、画面を確かめるための内容です。TableMaster のデータと、ゲームの動作は変わりません。", objectName="weak"))
        self.list = QListWidget(toolTip="押すと、右で内容を変えられます")
        self.list.currentItemChanged.connect(lambda item, _: self.pick(item))
        room.addWidget(self.list, 1)
        self.add_button = button("追加…", "新しい確認用データを作ります", self.create)
        self.copy_button = button("複製…", "選んだ確認用データを写して、新しく作ります", self.duplicate)
        self.rename_button = button("ID を変える…", "ID を変えます", self.change_id)
        self.delete_button = button("削除", "選んだ確認用データを削除します。既定に使っているものは、削除できません", self.delete)
        self.first_button = button("既定にする", "編集画面、プレビュー、指示書の画像で使う確認用データにします", self.make_default)
        room.addWidget(line(self.add_button, self.copy_button))
        room.addWidget(line(self.rename_button, self.delete_button, self.first_button))
        whole.addWidget(left)
        whole.addWidget(self.build_settings("内容")[0])
        whole.setStretchFactor(1, 1)
        Rooms(whole, "testData", (320, 940), 1)
        self.whole_split = whole
        column.addWidget(whole)
        attach(self)

    # ---- 内容

    @property
    def values(self):
        return self.model.tests[self.id].data

    @property
    def data(self):
        """欄に示す値の元。"""
        return self.values if self.id else {}

    def tables(self):
        return tabling.found(self.model)

    def shown_tables(self, replaced):
        """実データか、この確認用データの行を差し替えたもの。"""
        made = testing.applied(self.model.tables, self.model.tests[self.id]) if replaced else self.model.tables
        return made.found if not isinstance(made, Problem) and made else {}

    def recolor(self):
        pass

    def reset(self):
        self.key = None

    def refresh(self):
        if self.project is None:
            return
        tests, first = self.model.tests, self.model.project.data["testData"]
        if self.id not in tests:
            self.id = first if first in tests else next(iter(sorted(tests)), None)
        self.list.blockSignals(True)
        self.list.clear()
        for id, item in sorted(tests.items()):
            row = QListWidgetItem(f"{id}　{item.data['name']}" + ("（既定）" if id == first else ""))
            row.setData(ROLE, id)
            row.setToolTip(item.data["memo"] or "説明はありません")
            self.list.addItem(row)
            if id == self.id:
                self.list.setCurrentItem(row)
        self.list.blockSignals(False)
        for made in (self.copy_button, self.rename_button, self.delete_button, self.first_button):
            made.setEnabled(self.id is not None)
        self.first_button.setEnabled(self.id is not None and self.id != first)
        self.renew()

    def renew(self):
        """欄の数か、選べるものが変わったら、作り直す。"""
        values = self.data
        key = self.id, self.call, repr(self.tables_at), id(self.model.tables) if self.tables() else None, repr(self.model.project.data["selections"]), repr(tabling.provided(self.model)), \
            repr(tabling.returned(self.model)), repr((list(values.get("tables", ())), [(name, list(item["tables"])) for name, item in values.get("calls", {}).items()], list(values.get("values", ())))), \
            repr(sorted(self.model.assets.data["assets"]))
        if key != self.key:
            self.key = key
            self.rebuild()
        self.load()

    def groups(self):
        if self.id is None:
            return (("はじめに", self.build_empty),)
        return (("基本", self.build_basic), ("テーブルの行", self.build_tables), ("始めに選んでおくもの", self.build_selections), ("プログラムが渡す値", self.build_values), ("処理の結果", self.build_calls))

    def note(self, text):
        self.section.form.lines.addRow(plain(text, objectName="weak"))

    def set(self, label, **values):
        return self.apply([dict(op="SetTestData", id=self.id, values=values)], f"確認用データ {self.id} の{label}")

    def build_empty(self):
        self.note("確認用データは、まだありません。左の「追加…」で作ります。")

    def build_basic(self):
        self.add("name", "名前", Line("", lambda value: self.set("名前を変える", name=value), "一覧に示す名前です。日本語を使えます（例: お金が少ない）"))
        self.add("memo", "説明", Memo("", lambda value: self.set("説明を変える", memo=value), "何を確かめるための内容かを書きます"))

    def build_tables(self):
        RowsEditor(self, ("tables",), "tables", "このテーブルの行を差し替える")

    def build_selections(self):
        found = self.model.project.data["selections"]
        for name, item in found.items():
            # 上の「テーブルの行」を変えると、選べるものも変わる
            self.loaders.append(lambda data, name=name: self.fields[f"selections.{name}"].replace(self.rows_to_choose(name)))
            self.section.form.lines.addRow(name, self.hold_field(f"selections.{name}", Choice(
                self.rows_to_choose(name), None, lambda key, name=name: self.set("始めに選んでおくものを変える", selections={name: tabling.json_value(key)}), item["memo"] or "始めたときに選んでおく行です"),
                lambda data, name=name: data["selections"].get(name)))
        if not found:
            self.note("選んだものの定義がありません。「共通設定」の「実データ」で追加できます。")

    def rows_to_choose(self, name):
        table = self.shown_tables(True).get(self.model.project.data["selections"][name]["table"])
        return [(None, "決めない"), *(tabling.row_choices(table) if table is not None and tabling.keyed(table) else [])]

    def hold_field(self, name, widget, get):
        """名前に . を含むため、場所の代わりに get で値を得る欄。"""
        self.fields[name] = widget
        self.loaders.append(lambda data: widget.load(get(data)))
        return widget

    def build_values(self):
        known = tabling.provided(self.model)
        for name, kind, sample in known:
            def store(value, name=name, kind=kind):
                if value in (None, ""):
                    return self.set("渡す値を変える", values={name: None})
                try:
                    return self.set("渡す値を変える", values={name: value if kind in ("Image", "Boolean") else typed(kind, value)})
                except ValueError:
                    self.tell(f"{name} には、{VALUES['valueType'][kind]}を入力してください。")
                    return False
            tip = f"空にすると、見本の値（{worded(sample) or 'なし'}）を示します"
            if kind in ("Image", "Boolean"):
                options = choices(self.model, "asset:Image") if kind == "Image" else [(True, "オン"), (False, "オフ")]
                widget = self.hold_field(f"values.{name}", Choice([(None, "見本のまま"), *options], None, store, tip), lambda data, name=name: data["values"].get(name))
            else:
                widget = self.hold_field(f"values.{name}", Line("", store, tip, f"見本: {worded(sample)}" if sample is not None else "", 1000), lambda data, name=name: worded(data["values"].get(name)))
            self.section.form.lines.addRow(name, widget)
        self.leftover("values", [name for name in self.values["values"] if name not in {item[0] for item in known}], "渡す値")
        if not known:
            self.note("プログラムが値を渡す部品はありません。")

    def leftover(self, group, names, label):
        """もう使っていないもの。消すことだけができる。"""
        for name in names:
            self.section.form.lines.addRow(f"{name}（使っていません）", button("削除", f"この{label}を削除します", lambda name=name: self.set(f"{label}を削除する", **{group: {name: None}})))

    def build_calls(self):
        known, written = tabling.returned(self.model), self.values["calls"]
        names = [*known, *(name for name in written if name not in known)]
        if not names:
            self.note("「ランタイムの処理を呼ぶ」動作はありません。")
            return
        if self.call not in names:
            self.call = names[0]
        self.add("calls.name", "処理", Choice([(name, f"● {name}" if name in written else name) for name in names], self.call, self.show_call, "結果を決める処理を選びます。● は、決めてあるものです"), lambda data: self.call)
        name = self.call
        self.add("calls.plan", "", Check("この処理の結果を決めておく", False, lambda on: self.set("処理の結果を変える", calls={name: {} if on else None}), "外すと、プレビューで、処理に達するたびに結果を選びます"),
                 lambda data: name in data["calls"])
        if name not in written:
            return
        options = [(None, "プレビューで選ぶ"), *((item, item) for item in known.get(name, ())), (FAILED, f"{FAILED}（処理の失敗）")]
        options = list(dict(options).items())
        self.add("calls.result", "返す結果", Choice(options, None, lambda value: self.set("処理の結果を変える", calls={name: dict(result=value)}), "処理が返す結果です。結果の名前は、動作の側で決めます"), lambda data: data["calls"][name]["result"])
        self.add("calls.seconds", "掛かる時間", Real(0, 86400, 0, lambda value: self.set("処理の時間を変える", calls={name: dict(seconds=value)}), 0.1, "処理を始めてから、終わるまでの時間です", " 秒"), lambda data: data["calls"][name]["seconds"])
        self.section.form.lines.addRow(QLabel("終わったときの行"))
        RowsEditor(self, ("calls", name, "tables"), "calls.tables", "処理が終わったら、このテーブルの行を差し替える")

    def show_call(self, name):
        self.call = name
        self.tables_at.pop("calls.tables", None)
        self.renew()

    # ---- 一覧

    def pick(self, item):
        if item is not None:
            self.select(item.data(ROLE))

    def select(self, id):
        if id in self.model.tests and id != self.id:
            self.id, self.call, self.tables_at = id, None, {}
        self.refresh()

    def ask_id(self, title, text):
        used = {name.casefold() for name in self.model.tests}
        dialog = NameDialog(self, title, "確認用データ", editing.numbered(text, used), self.model.tests)
        return dialog.result_id if self.run(dialog) else None

    def create(self, values=None):
        if (id := self.ask_id("確認用データを追加", "Test" if values is None else self.id)) and self.apply([dict(op="SetTestData", id=id, values=values or {})], f"確認用データ {id} を追加する"):
            self.select(id)

    def duplicate(self):
        self.create({name: copy.deepcopy(value) for name, value in self.values.items() if name not in ("type", "formatVersion")})

    def change_id(self):
        before = self.id
        if id := self.rename("RenameTestData", "確認用データ", before, self.model.tests, "既定にしているときは、その指定も直します。"):
            self.select(id)

    def delete(self):
        if self.id == self.model.project.data["testData"]:
            self.tell(f"{self.id} は、既定の確認用データのため、削除できません。先に、ほかのものを既定にしてください。")
            return
        self.apply([dict(op="DeleteTestData", id=self.id)], f"確認用データ {self.id} を削除する")

    def make_default(self):
        self.apply([dict(op="SetProject", values=dict(testData=self.id))], "既定の確認用データを変える")

    # ---- ほかの画面から

    def show_place(self, path):
        """データの場所の欄を示す。"""
        group, _, rest = path.partition(".")
        rest = rest.partition("[")[0]
        if group == "tables":
            self.tables_at["tables"] = rest
        elif group == "calls":
            self.call, _, more = rest.partition(".")
            if more.startswith("tables."):
                self.tables_at["calls.tables"] = more.partition(".")[2]
        self.renew()
        wanted = dict(tables=("tables.rows", "tables.table"), calls=("calls.tables.rows" if ".tables" in path else "calls.result", "calls.name")).get(group, (f"{group}.{rest}" if rest else group,))
        field = next((self.fields[name] for name in wanted if name in self.fields), None)
        if field is None:
            return
        for section in self.body.findChildren(type(self.section)):
            if section.isAncestorOf(field) and section.title in self.closed:
                section.switch()
        self.scroll.ensureWidgetVisible(field)
        field.setFocus(Qt.FocusReason.OtherFocusReason)
