"""保存の履歴と、退避したデータの画面。documents/05-GuiSpecification.md 第 10 章。"""

from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout

from ..adapters import autosaves
from ..application import saving
from .flow_inspector import button, line
from .tips import Dialog
from .widgets import plain

ROLE = Qt.ItemDataRole.UserRole
COMMANDS = dict(gui="画面での編集", apply="一括操作", recover="退避したデータの復旧")
COMMANDS["import"] = "素材の取り込み"
UNSAVED = "保存していない変更があります。先に、保存するか、元に戻してください"


def when(text):
    return datetime.fromisoformat(text).astimezone().strftime("%Y-%m-%d %H:%M:%S")


def table(titles, tip, wide):
    """wide は、余った幅を使う列。"""
    found = QTableWidget(0, len(titles), toolTip=tip)
    found.setHorizontalHeaderLabels(titles)
    found.verticalHeader().hide()
    found.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    found.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    found.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    head = found.horizontalHeader()
    for column in range(len(titles)):
        head.setSectionResizeMode(column, QHeaderView.ResizeMode.Stretch if column == wide else QHeaderView.ResizeMode.ResizeToContents)
    return found


class _Records(Dialog):
    def __init__(self, host, title):
        super().__init__(host)
        self.host = host
        self.setWindowTitle(title)
        self.resize(760, 460)
        self.column = QVBoxLayout(self)
        self.note = plain(objectName="warning")

    def close_with(self, *buttons):
        close = QPushButton("閉じる", autoDefault=False)
        close.clicked.connect(self.accept)
        for made in buttons:
            made.setAutoDefault(False)
        self.column.addWidget(self.note)
        self.column.addWidget(line(*buttons, close))

    def show_note(self, text):
        self.note.setText(text)
        self.note.setVisible(bool(text))


class HistoryDialog(_Records):
    """保存の履歴。戻すと、その場で host の内容も読み直す。"""

    def __init__(self, host):
        super().__init__(host, "保存の履歴")
        self.column.addWidget(plain("新しい順です。シーンや素材の削除も戻せます。戻すと、画面の「元に戻す」の履歴は捨てます。", objectName="weak"))
        self.table = table(("", "日時", "行った側", "内容", "ファイル"), "保存の一覧です。薄いものは、元に戻した保存で、やり直せます", 3)
        self.column.addWidget(self.table, 1)
        self.undo_button = button("1 つ前の保存に戻す", "最後の保存をする前の内容に戻します。やり直せます", lambda: self.step(True))
        self.redo_button = button("やり直す", "元に戻した保存を、もう一度行います", lambda: self.step(False))
        self.close_with(self.undo_button, self.redo_button)
        self.load()

    def load(self):
        book = saving.listing(self.host.session.root)
        self.table.setRowCount(len(book["generations"]))
        for row, item in enumerate(book["generations"]):
            now = item["applied"] and (row == 0 or not book["generations"][row - 1]["applied"])
            words = item["message"] or COMMANDS.get(item["command"], item["command"])
            for column, text in enumerate(("今" if now else "", when(item["createdAt"]), "画面" if item["owner"] == "GUI" else "AI（CLI）", words, str(item["fileCount"]))):
                cell = QTableWidgetItem(text)
                cell.setToolTip(words)
                if not item["applied"]:
                    cell.setForeground(self.palette().placeholderText())
                self.table.setItem(row, column, cell)
        dirty = self.host.session.dirty
        self.undo_button.setEnabled(book["undoCount"] > 0 and not dirty)
        self.redo_button.setEnabled(book["redoCount"] > 0 and not dirty)
        self.show_note(UNSAVED if dirty else "" if book["generations"] else "まだ、保存の履歴はありません。")

    def step(self, undo):
        if self.host.step_history(undo):
            self.load()


class AutosaveDialog(_Records):
    """自動で退避したデータ。この画面が、今の変更のために退避したものは除く。"""

    def __init__(self, host):
        super().__init__(host, "退避したデータ")
        self.column.addWidget(plain("保存せずに終わったときなどに残った変更です。復旧すると、保存していない変更として開きます。", objectName="weak"))
        self.table = table(("日時", "状態"), "退避したデータの一覧です。選んでから、下のボタンで復旧するか、捨てます", 1)
        self.table.itemSelectionChanged.connect(self.show_buttons)
        self.column.addWidget(self.table, 1)
        self.restore_button = button("復旧する", "選んだデータを、保存していない変更として開きます。保存するまで、ファイルは変わりません", self.restore)
        self.discard_button = button("捨てる", "選んだデータを削除します。元に戻せません", self.discard)
        self.close_with(self.restore_button, self.discard_button)
        self.load()

    def load(self):
        session = self.host.session
        items = [item for item in autosaves.listing(session.root) if item["id"] != session.kept]
        self.table.setRowCount(len(items))
        for row, item in enumerate(items):
            old = item["baseRevision"] != session.saved.revision
            for column, text in enumerate((when(item["createdAt"]), "退避した後に、保存されています。復旧すると、その変更は失われます" if old else "今の保存の続きです")):
                cell = QTableWidgetItem(text)
                cell.setToolTip(text)
                cell.setData(ROLE, item["id"])
                self.table.setItem(row, column, cell)
        if items:
            self.table.selectRow(0)
        self.show_note("" if items else "退避したデータはありません。")
        self.show_buttons()

    @property
    def token(self):
        row = self.table.currentRow()
        return self.table.item(row, 0).data(ROLE) if 0 <= row < self.table.rowCount() else None

    def show_buttons(self):
        dirty = self.host.session.dirty
        self.restore_button.setEnabled(self.token is not None and not dirty)
        self.discard_button.setEnabled(self.token is not None)
        if self.token and dirty:
            self.show_note(UNSAVED)

    def restore(self):
        if self.host.restore_autosave(self.token):
            self.accept()

    def discard(self):
        if self.host.discard_autosave(self.token):
            self.load()
