"""共通設定の「実データ」。テーブルのフォルダ、選んだもの、確認用データの既定、失敗を知らせる文。documents/05-GuiSpecification.md 第 9 章。"""

import os
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QLabel, QLineEdit, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget

from ..application import tabling
from ..core.problem import Problem
from ..core.references import all_references
from .desk import PlaceDialog
from .fields import Choice, Form, Line, Memo
from .flow_inspector import button, line
from .qt_dialogs import FileDialog
from .scene_dialogs import Asking
from .widgets import plain

INITIAL = [("None", "何も選ばない"), ("First", "先頭の行を選ぶ")]


def name_problem(text, used):
    if not text.strip() or text != text.strip():
        return "名前を入力してください。前後に空白は付けられません。"
    return f"選んだもの {text} がすでに存在します。" if text in used else ""


class SelectionDialog(Asking):
    """選んだものの、名前とテーブル。table があれば、そのテーブルに決める。"""

    def __init__(self, parent, model, table=None):
        super().__init__(parent, "選んだものを追加", "追加")
        self.used = model.project.data["selections"]
        self.line = QLineEdit(maxLength=100, placeholderText="例: shop.goods", toolTip="どの画面の、何を選んだものかが分かる名前です。プロジェクト全体で共通です")
        self.line.textChanged.connect(self.check)
        self.form.addRow("名前", self.line)
        tables = tabling.table_choices(model, tabling.keyed)
        self.table = Choice(tables, table or (tables[0][0] if tables else None), lambda value: self.check(), "行を選ぶテーブルです。1 列のキーを持つものから選びます")
        self.table.setEnabled(table is None)
        self.form.addRow("テーブル", self.table)
        self.close_form()
        self.line.setFocus()

    def problem(self):
        return name_problem(self.line.text(), self.used) or ("" if self.table.currentData() else "行を選べるテーブルがありません。先に、テーブルのフォルダを決めてください。")

    @property
    def result_name(self):
        return self.line.text()


class RenameDialog(Asking):
    def __init__(self, parent, name, used):
        super().__init__(parent, "選んだものの名前を変える", "決定")
        self.used = set(used) - {name}
        self.line = QLineEdit(name, maxLength=100, toolTip="プロジェクト全体で共通の名前です")
        self.line.textChanged.connect(self.check)
        self.form.addRow("名前", self.line)
        self.form.addRow(plain("使っている部品と動作も、すべて直します。", objectName="weak"))
        self.close_form()
        self.line.selectAll()

    def problem(self):
        return name_problem(self.line.text(), self.used)


class SelectionBox(QWidget):
    """選んだものの一覧。desk は CommonPage。"""

    def __init__(self, desk):
        super().__init__(objectName="group")
        self.desk, self.name = desk, None
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        self.list = QTableWidget(0, 3, toolTip="押すと、下で内容を変えられます")
        self.list.setHorizontalHeaderLabels(["名前", "テーブル", "始めの値"])
        self.list.verticalHeader().hide()
        self.list.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.list.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.list.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.list.setFixedHeight(150)
        self.list.itemSelectionChanged.connect(self.pick)
        column.addWidget(self.list)
        self.add_button = button("選んだものを追加…", "どの行を選んでいるかを覚える名前を、追加します", self.add)
        column.addWidget(self.add_button)
        self.form = Form()
        self.form.add("table", "テーブル", Choice(tabling.table_choices(desk.model, tabling.keyed), None, lambda value: self.set("テーブルを変える", table=value), "行を選ぶテーブルです。1 列のキーを持つものから選びます"))
        self.form.add("initial", "始めの値", Choice(INITIAL, "None", lambda value: self.set("始めの値を変える", initial=value), "始めたときに選んでおく行です。一覧に使うものは、一覧を示したときに決まります"))
        self.form.add("memo", "説明", Memo("", lambda value: self.set("説明を変える", memo=value), "何を選んだものかを、AI に伝えます"))
        column.addWidget(self.form)
        self.tools = line(button("名前を変える…", "名前を変え、使っている部品と動作も直します", self.rename), button("削除", "この名前を削除します。使っていると、削除できません", self.delete),
                          button("使っている場所…", "この名前を使っている部品と動作の一覧を示します", self.places))
        column.addWidget(self.tools)

    @property
    def table(self):
        return self.desk.data["selections"]

    def refresh(self):
        table = self.table
        if self.name not in table:
            self.name = next(iter(table), None)
        self.list.blockSignals(True)
        self.list.setRowCount(len(table))
        for row, (name, item) in enumerate(table.items()):
            for column, text in enumerate((name, item["table"], dict(INITIAL)[item["initial"]])):
                cell = QTableWidgetItem(text)
                cell.setToolTip("\n".join(filter(None, (text, item["memo"]))))
                self.list.setItem(row, column, cell)
        if self.name:
            self.list.selectRow(list(table).index(self.name))
        self.list.blockSignals(False)
        for widget in (self.form, self.tools):
            widget.setVisible(self.name is not None)
        if self.name:
            self.form.load({name: table[self.name][name] for name in ("table", "initial", "memo")})

    def pick(self):
        if (row := self.list.currentRow()) >= 0:
            self.name = self.list.item(row, 0).text()
            self.refresh()

    def set(self, label, **values):
        return self.desk.apply([dict(op="SetProject", values=dict(selections={self.name: values}))], f"選んだもの {self.name} の{label}")

    def add(self):
        dialog = SelectionDialog(self, self.desk.model)
        if self.desk.run(dialog):
            name = dialog.result_name
            if self.desk.apply([dict(op="SetProject", values=dict(selections={name: dict(table=dialog.table.currentData())}))], f"選んだもの {name} を追加する"):
                self.name = name
                self.refresh()

    def rename(self):
        dialog = RenameDialog(self, self.name, self.table)
        if self.desk.run(dialog) and dialog.line.text() != self.name:
            name, self.name = self.name, dialog.line.text()
            if not self.desk.apply([dict(op="RenameSelection", id=name, to=self.name)], f"選んだもの {name} の名前を変える"):
                self.name = name
            self.refresh()

    def found(self):
        return [item.place for item in all_references(self.desk.model) if item.kind == "selection" and item.name == self.name]

    def delete(self):
        if places := self.found():
            self.desk.tell(f"選んだもの {self.name} は、{len(places)} か所で使っているため、削除できません。「使っている場所…」で確かめてください。")
            return
        self.desk.apply([dict(op="SetProject", values=dict(selections={self.name: None}))], f"選んだもの {self.name} を削除する")

    def places(self):
        dialog = PlaceDialog(self, f"選んだもの {self.name} を使っている場所", self.found())
        self.desk.host.hold(dialog.exec)
        place = dialog.picked
        dialog.deleteLater()
        if place:
            self.desk.host.go(place)


class DataSettings:
    """CommonPage の「実データ」。add、set、apply、tell は、CommonPage のものを使う。"""

    def data_key(self):
        """選べるものが変わったかを調べる印。"""
        return id(self.model.tables) if tabling.found(self.model) else None, repr({id: item.data["name"] for id, item in self.model.tests.items()})

    def build_data(self):
        lines = self.section.form.lines
        path = Line("", self.set_tables, "TableMaster が出力したフォルダの、プロジェクトからの相対パスです。Schema.json と .tmb のあるフォルダにします", "使わない", 400)
        pick = button("選ぶ…", "TableMaster が出力したフォルダを選びます", self.pick_tables)
        pick.setFixedWidth(64)
        lines.addRow("テーブルのフォルダ", line(path, pick))
        self.fields["tables.path"] = path
        self.loaders.append(lambda data: path.load(data["tables"]["path"] if data["tables"] else ""))
        self.tables_note = plain(objectName="weak")
        lines.addRow(self.tables_note)
        self.loaders.append(lambda data: self.tables_note.setText(self.tables_word()))
        lines.addRow(QLabel("選んだもの"))
        self.selections = self.fields["selections"] = SelectionBox(self)
        lines.addRow(self.selections)
        self.loaders.append(lambda data: self.selections.refresh())
        tests = [(None, "使わない"), *((id, f"{id}　{item.data['name']}" if item.data["name"] else id) for id, item in sorted(self.model.tests.items()))]
        self.choose("testData", "確認用データ", "既定の確認用データを変える", "編集画面、プレビュー、指示書の画像で、テーブルの代わりに示す内容です", tests)
        lines.addRow("", button("確認用データを編集…", "お金が少ないときや、品がないときなどの、確かめるための内容を作ります", lambda: self.host.open_tests(self.data["testData"])))
        self.add("callFailed", "失敗を知らせる文", Memo("", lambda value: self.set("callFailed", value, "失敗を知らせる文を変える") if value.strip() else False,
                                                 "ランタイムの処理が失敗し、続きの動作も決めていないときに、汎用ダイアログに示す文です"))

    def tables_word(self):
        tables = self.model.tables
        if isinstance(tables, Problem):
            return tables.message
        return f"{tables.project}（{tables.target}）の {len(tables.found)} 個のテーブルを読んでいます。" if tables else "実データを使っていません。"

    def set_tables(self, path):
        path = path.strip().replace("\\", "/").rstrip("/")
        if path.startswith("/") or ":" in path:
            self.tell("プロジェクトのフォルダからの、相対パスにしてください。「選ぶ…」で選ぶと、相対パスになります。")
            return False
        return self.apply([dict(op="SetProject", values=dict(tables=dict(path=path) if path else None))], "テーブルのフォルダを変える")

    def pick_tables(self):
        root = Path(self.project.root)
        now = self.data["tables"]
        start = root / now["path"] if now else root.parent
        found = FileDialog.getExistingDirectory(self, "TableMaster が出力したフォルダ", str(start if start.is_dir() else root.parent))
        if not found:
            return
        try:
            path = os.path.relpath(found, root)
        except ValueError:
            self.tell("プロジェクトと同じドライブのフォルダを選んでください。")
            return
        if not (Path(found) / "Schema.json").is_file():
            self.tell("Schema.json がありません。TableMaster が出力したフォルダを選んでください。")
            return
        self.set_tables(path)
