"""取り込むファイルごとの、種類と ID の確認。"""

from pathlib import Path

from PySide6.QtWidgets import QAbstractItemView, QComboBox, QHeaderView, QLineEdit, QTableWidget, QTableWidgetItem

from ..application import importing, library
from ..core.problem import Problem
from .fields import Check, Choice, Form, Real
from .flow_inspector import button, line
from .qt_dialogs import FileDialog
from .scene_dialogs import Asking, id_problem
from .widgets import plain

KINDS = dict(Image="画像", Se="SE", Bgm="BGM", Font="フォント")
RENDERS = (("Smooth", "滑らかにする"), ("Bitmap", "画素の形を保つ（ビットマップ系）"))
FILTER = "素材 (*.png *.wav *.ogg *.ttf *.otf)"


class ImportDialog(Asking):
    """assets は、今の素材の一覧。決めると、groups に取り込む内容が入る。"""

    def __init__(self, parent, assets, files):
        super().__init__(parent, "素材を取り込む", "取り込む")
        self.assets, self.groups, self.license, self.rows, self.failure = assets, [], None, [], ""
        self.resize(720, 420)
        self.table = QTableWidget(len(files), 4, toolTip="取り込むファイルです。種類と ID を変えられます")
        self.table.setHorizontalHeaderLabels(["ファイル", "種類", "ID", "扱い"])
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(32)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        head = self.table.horizontalHeader()
        for column, mode in enumerate((QHeaderView.ResizeMode.Stretch, QHeaderView.ResizeMode.Fixed, QHeaderView.ResizeMode.Stretch, QHeaderView.ResizeMode.Stretch)):
            head.setSectionResizeMode(column, mode)
        self.table.setColumnWidth(1, 110)
        self.form.addRow(self.table)
        for number, file in enumerate(files):
            self.add_row(number, Path(file))
        self.provisional = Check("仮の素材として取り込む", True, lambda _: True, "本番で使うものに差し替えるまでの、仮の素材という印を付けます。後で変えられます")
        self.form.addRow(self.provisional)
        self.fonts = Form()
        self.render_box = self.fonts.add("render", "フォントの描画", Choice(RENDERS, "Smooth", self.set_render, "ドット絵のフォントでは、画素の形を保つほうを選びます"))
        self.base = self.fonts.add("baseSize", "基準の大きさ", Real(1, 1000, 12, lambda _: True, 1, "ビットマップ系のフォントが、きれいに表示される大きさです。この整数倍だけを使えます"))
        self.base.setDecimals(0)
        self.base.setEnabled(False)
        self.license_button = button("選ぶ…", "フォントのライセンスの文書を、一緒に取り込みます。省けます", self.pick_license)
        self.license_label = plain("なし", objectName="weak")
        self.fonts.add("license", "ライセンスの文書", line(self.license_button, self.license_label))
        self.form.addRow(self.fonts)
        self.close_form()

    def add_row(self, number, path):
        kinds = QComboBox(toolTip="素材の種類です。音は、効果音か、繰り返す曲かを選びます")
        for kind in library.kinds_of(path):
            kinds.addItem(KINDS[kind], kind)
        taken = [*self.assets, *(row["line"].text() for row in self.rows)]
        text = library.suggest(path, kinds.currentData(), taken) if kinds.count() else ""
        edit = QLineEdit(text, maxLength=64, toolTip="素材を見分ける名前です。既存の素材と同じにすると、差し替えます。半角英数字、_、- を使えます")
        kinds.setEnabled(kinds.count() > 1)
        name = QTableWidgetItem(path.name)
        name.setToolTip(path.name)
        self.table.setItem(number, 0, name)
        self.table.setItem(number, 3, QTableWidgetItem(""))
        self.table.setCellWidget(number, 1, kinds)
        self.table.setCellWidget(number, 2, edit)
        self.rows.append(dict(path=path, kinds=kinds, line=edit))
        kinds.activated.connect(self.check)
        edit.textChanged.connect(self.check)

    def set_render(self, render):
        self.base.setEnabled(render == "Bitmap")
        return True

    def pick_license(self):
        file, _ = FileDialog.getOpenFileName(self, "ライセンスの文書を選ぶ", "", "文書 (*.txt *.md);;すべてのファイル (*)")
        if file:
            self.license = file
            self.license_label.setText(Path(file).name)

    def state(self, row):
        """(示す文, 決められない理由)。"""
        kind, id = row["kinds"].currentData(), row["line"].text()
        if kind is None:
            return "取り込めません", f"{row['path'].name} は取り込めません。PNG、WAV、Ogg、TTF、OTF を選んでください"
        if reason := id_problem(id, (), "素材"):
            return "", reason
        if sum(other["line"].text().casefold() == id.casefold() for other in self.rows) > 1:
            return "ID が重複しています", f"{id} が重複しています。別の ID にしてください"
        same = next((name for name in self.assets if name.casefold() == id.casefold()), None)
        if same is None:
            return "加える", ""
        if same != id or self.assets[same]["kind"] != kind:
            return "ID が使われています", f"{id} は、ほかの素材（{KINDS[self.assets[same]['kind']]} {same}）が使っています"
        return "差し替える", ""

    def problem(self):
        first = ""
        for number, row in enumerate(self.rows):
            text, reason = self.state(row)
            self.table.item(number, 3).setText(text)
            first = first or reason
        fonts = any(row["kinds"].currentData() == "Font" for row in self.rows)
        self.form.setRowVisible(self.fonts, fonts)
        return first

    @property
    def replacing(self):
        return [row["line"].text() for row in self.rows if row["line"].text() in self.assets]

    def finish(self):
        """内容を読み、読めないものがあれば、閉じずに理由を示す。"""
        if self.problem():
            return
        try:
            license = importing.read(self.license) if self.license else None
            groups = []
            for row in self.rows:
                kind = row["kinds"].currentData()
                values = dict(provisional=self.provisional.isChecked())
                if kind == "Font":
                    values |= dict(render="Bitmap", baseSize=self.base.take()) if self.render_box.known == "Bitmap" else dict(render="Smooth", baseSize=None)
                groups.append((importing.load([row["path"]], kind, row["line"].text()), kind, values, license if kind == "Font" else None))
        except Problem as exc:
            self.notice.setText(exc.message)
            return
        self.groups = groups
        # 閉じると欄が消えるため、決めた ID を残す
        for row in self.rows:
            row["id"] = row["line"].text()
        self.accept()
