"""プロジェクトの選択と作成。起動時と「プロジェクトを開く」で使う。

コピー元: TileMapMaster tile_map_master/gui/start.py
コミット: 9c6f68b
変更点: 作るときに、解像度とスナップを決める。表示名の変更と、以前の版の管理ファイルの扱いを除いた。
"""

from datetime import datetime
import json
from pathlib import Path
import re
import sys
from typing import NamedTuple

from PySide6.QtCore import QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMenu, QPushButton, QRadioButton, QStyle, QStyledItemDelegate, QStyleOptionViewItem, QVBoxLayout, QWidget)

from ..adapters import settings
from ..adapters.files import safe
from ..adapters.project import SUFFIX, project_file
from ..application.rendering import MOST
from ..application.saving import STATE
from ..application.viewing import create_project
from ..core.problem import Problem, Problems
from . import menu_icons, theme
from .qt_dialogs import FileDialog
from .tips import Dialog, Tips, attach
from .widgets import Number, plain, row

PATH, PARTS = (Qt.ItemDataRole.UserRole + i for i in range(2))
MORE, MORE_WIDTH = "⋯", 34
NAME_LENGTH, MEMO_LINES = 100, 15
FILTER = f"SceneFlowMaster のプロジェクト (*{SUFFIX})"
FIXED = ((384, 216), (640, 360), (1280, 720), (1920, 1080))
VARIABLE = ((1280, 720), (1600, 900), (1920, 1080))
OTHER = "数値で入力"


def message(exc):
    return "\n".join(item.message for item in exc.items) if isinstance(exc, Problems) else str(exc)


class Found(NamedTuple):
    """管理ファイルから読んだ内容。problem は開けない理由、broken は一覧から除くべきか。"""

    name: str = ""
    memo: str = ""
    saved: datetime | None = None
    problem: str = ""
    broken: bool = False


def examine(path):
    root = Path(path)
    try:
        if not root.is_dir():
            # 外したドライブのように、置き場所ごと見えないものは、削除されたとみなさない。
            return Found(problem="見つかりません", broken=Path(root.anchor).is_dir())
        file = project_file(root)
        if file is None:
            return Found(problem="プロジェクトの管理ファイルがありません", broken=True)
        definition = json.loads((root / file).read_bytes())
        if not isinstance(definition, dict) or definition.get("type") != "SceneFlowProject":
            return Found(problem="プロジェクトの管理ファイルではありません", broken=True)
        state = root / STATE
        saved = datetime.fromtimestamp((state if state.is_file() else root / file).stat().st_mtime)
        return Found(str(definition.get("name", "")), str(definition.get("memo", "")), saved)
    except Problem as exc:
        # 一時的に読めないだけのものは残す。
        return Found(problem=exc.message, broken=exc.code != "READ_FAILED")
    except OSError as exc:
        return Found(problem=f"読み込めません　{exc.strerror}")
    except ValueError:
        return Found(problem="プロジェクトの管理ファイルが壊れています", broken=True)


def existing():
    """削除されたものと、管理ファイルを正しく読めないものを、記録から除いた一覧。"""
    names = settings.recent()
    kept = [name for name in names if not examine(name).broken]
    if kept != names:
        settings.save(recentProjects=kept)
    return kept


def last():
    """自動で開くプロジェクト。設定がオフか、開いたことがなければ None。"""
    return next(iter(settings.recent()), None) if settings.auto_open() else None


def filer():
    """フォルダを表示する、OS のアプリの呼び名。"""
    return {"win32": "エクスプローラー", "darwin": "Finder"}.get(sys.platform, "ファイルマネージャー")


class NewProject(Dialog):
    """名前、保存先、解像度、スナップを決めて作る。"""

    def __init__(self, parent, place):
        super().__init__(parent)
        self.place, self.path = Path(place), None
        self.setWindowTitle("新規にプロジェクトを作成する")
        self.resize(600, 0)
        layout = QFormLayout(self)
        self.name = QLineEdit(maxLength=NAME_LENGTH, placeholderText="日本語も使えます", toolTip="一覧と、ウィンドウの題名に示す名前です。後で変えられます")
        self.folder = QLineEdit(maxLength=NAME_LENGTH, placeholderText="半角英数字、ハイフン、アンダースコア", toolTip="作成先に作るフォルダの名前です。ファイルの名前にも使います")
        self.target = plain()
        self.fixed, self.variable = QRadioButton("解像度固定（ゲーム向け）"), QRadioButton("解像度可変（ツール向け）")
        self.fixed.setToolTip("画面の広さは変わりません。モニターには、拡大して表示します")
        self.variable.setToolTip("ウィンドウの大きさに合わせて、画面の広さが変わります")
        self.sizes = QComboBox(toolTip="仮想画面の広さです。文字と部品の大きさの基準になります")
        self.width_box, self.height_box = Number(1, MOST, 1600), Number(1, MOST, 900)
        self.low_width, self.low_height = Number(1, MOST, 1), Number(1, MOST, 1)
        for box, tip in ((self.width_box, "仮想画面の幅です"), (self.height_box, "仮想画面の高さです"), (self.low_width, "これより狭い幅は、考えないことにします"),
                         (self.low_height, "これより低い高さは、考えないことにします")):
            box.setToolTip(tip)
        self.size_row = row(self.width_box, QLabel("×"), self.height_box)
        self.low_row = row(self.low_width, QLabel("×"), self.low_height)
        self.low_row.setToolTip("これより狭いウィンドウは、考えないことにします")
        self.pixel, self.grid = QRadioButton("1 ピクセル"), QRadioButton("グリッド")
        self.grid_width, self.grid_height = Number(1, 512, 8), Number(1, 512, 8)
        self.grid_width.setToolTip("グリッドの幅です。「グリッド」を選ぶと使えます")
        self.grid_height.setToolTip("グリッドの高さです。「グリッド」を選ぶと使えます")
        snaps = QButtonGroup(self)
        for button in (self.pixel, self.grid):
            snaps.addButton(button)
            button.setToolTip("部品を動かすときに、位置を揃える細かさです。後で変えられます")
        self.pixel.setChecked(True)
        self.notice = plain(objectName="warning")
        for label, widget in (("プロジェクト名", self.name), ("プロジェクトフォルダ名", self.folder), ("作成先", self.target),
                              ("画面の種類", row(self.fixed, self.variable)), ("解像度", self.sizes), ("幅 × 高さ", self.size_row),
                              ("最小の広さ", self.low_row),
                              ("位置を揃える単位", row(self.pixel, self.grid, self.grid_width, QLabel("×"), self.grid_height))):
            layout.addRow(label, widget)
        layout.addRow(self.notice)
        self.form = layout
        buttons = QDialogButtonBox()
        self.accept_button = buttons.addButton("プロジェクト作成", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton("キャンセル", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.finish)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)
        self.name.textChanged.connect(self.check)
        self.folder.textChanged.connect(self.check)
        self.fixed.toggled.connect(self.fill_sizes)
        self.sizes.activated.connect(lambda _: self.check())
        self.grid.toggled.connect(lambda _: self.check())
        for box in (self.width_box, self.height_box, self.low_width, self.low_height):
            # 入力の途中でも、理由を示せるようにする
            box.setKeyboardTracking(True)
            box.valueChanged.connect(lambda _: self.check())
        self.fixed.setChecked(True)

    def fill_sizes(self):
        """画面の種類に合う、よく使う解像度を並べる。"""
        self.sizes.clear()
        for size in FIXED if self.fixed.isChecked() else VARIABLE:
            self.sizes.addItem("{} × {}".format(*size), size)
        self.sizes.addItem(OTHER, None)
        self.sizes.setCurrentIndex(0 if self.fixed.isChecked() else 1)
        self.check()

    def chosen_size(self):
        return list(self.sizes.currentData() or (self.width_box.value(), self.height_box.value()))

    def problem(self):
        if not self.name.text().strip():
            return "プロジェクト名を入力してください"
        folder = self.folder.text()
        if not re.fullmatch("[A-Za-z0-9_-]+", folder):
            return "プロジェクトフォルダ名を、半角英数字、ハイフン、アンダースコアで入力してください"
        if re.fullmatch("con|prn|aux|nul|(com|lpt)[0-9]", folder, re.IGNORECASE):
            return "この名前は使えません。別の名前にしてください"
        try:
            path = safe(self.place, folder)
            if path.exists() and (not path.is_dir() or any(path.iterdir())):
                return "同じ名前のフォルダかファイルがあります。別の名前にしてください"
        except (Problem, OSError) as exc:
            return str(exc)
        if self.variable.isChecked() and any(low > size for low, size in zip((self.low_width.value(), self.low_height.value()), self.chosen_size())):
            return "最小の広さを、解像度以下にしてください"
        return ""

    def check(self):
        self.target.setText(str(self.place / self.folder.text()))
        self.form.setRowVisible(self.size_row, self.sizes.currentData() is None)
        self.form.setRowVisible(self.low_row, self.variable.isChecked())
        self.grid_width.setEnabled(self.grid.isChecked())
        self.grid_height.setEnabled(self.grid.isChecked())
        text = self.problem()
        self.notice.setText(text)
        self.accept_button.setEnabled(not text)

    def finish(self):
        path, variable = self.place / self.folder.text(), self.variable.isChecked()
        low = [self.low_width.value(), self.low_height.value()]
        try:
            create_project(path, "Variable" if variable else "Fixed", self.chosen_size(), low if variable and low != [1, 1] else None,
                           [self.grid_width.value(), self.grid_height.value()] if self.grid.isChecked() else None, self.name.text().strip())
        except (Problem, Problems, OSError) as exc:
            self.notice.setText(f"プロジェクトを作れません\n{message(exc)}")
            return
        self.path = str(path)
        self.accept()


class Row(QStyledItemDelegate):
    """名前と保存した日時を 1 行目、パスを 2 行目に描く。右端は、メニューのボタンのために空ける。"""

    def sizeHint(self, option, index):
        return QSize(0, option.fontMetrics.height() * 2 + 18)

    def paint(self, painter, option, index):
        option = QStyleOptionViewItem(option)
        self.initStyleOption(option, index)
        option.text = ""
        option.widget.style().drawControl(QStyle.ControlElement.CE_ItemViewItem, option, painter, option.widget)
        title, date, path = index.data(PARTS)
        selected = option.state & QStyle.StateFlag.State_Selected
        enabled = option.state & QStyle.StateFlag.State_Enabled
        weak = theme.color("selected_text" if selected else "weak")
        area = option.rect.adjusted(10, 7, -MORE_WIDTH - 20, -7)
        metrics, line = option.fontMetrics, option.fontMetrics.height() + 4
        top, left = Qt.AlignmentFlag.AlignTop, Qt.AlignmentFlag.AlignLeft
        painter.save()
        painter.setPen(weak)
        painter.drawText(area, Qt.AlignmentFlag.AlignRight | top, date)
        painter.drawText(area.adjusted(0, line, 0, 0), left | top,
                         metrics.elidedText(path, Qt.TextElideMode.ElideMiddle, area.width()))
        painter.setPen(theme.color("text") if enabled and not selected else weak)
        painter.drawText(area, left | top, metrics.elidedText(
            title, Qt.TextElideMode.ElideRight, area.width() - metrics.horizontalAdvance(date) - 16))
        painter.restore()


class Start(Dialog):
    """最近開いたプロジェクトから選ぶか、作るか、一覧にないものを探す。結果は path。

    opened は、開いているプロジェクトのフォルダ。
    """

    def __init__(self, names, parent=None, notice="", opened=None):
        super().__init__(parent)
        if parent is None:
            theme.restore()
            self.setStyleSheet(theme.style())
            Tips.enabled = settings.tips()
        self.setWindowTitle("SceneFlowMaster　プロジェクトを開く")
        self.resize(720, 500)
        self.path, self.opened = None, opened
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("プロジェクトを選んでください。プロジェクトは、画面と遷移をまとめるフォルダです。", wordWrap=True))
        self.rows = QListWidget(toolTip="最近開いたプロジェクトです。ダブルクリックで開きます")
        self.rows.setItemDelegate(Row(self.rows))
        self.rows.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.rows.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        layout.addWidget(self.rows, 1)
        self.notice = plain(objectName="warning")
        layout.addWidget(self.notice)
        for text, tip, action in (
                ("新規にプロジェクトを作成する", "フォルダを作る場所を選び、名前と解像度を決めます", self.create),
                ("リストに無い既存のプロジェクトフォルダを選ぶ",
                 f"プロジェクトフォルダの中の *{SUFFIX} を選びます。開いたものは、次からリストに出ます", self.browse)):
            button = QPushButton(text, autoDefault=False, toolTip=tip)
            button.clicked.connect(action)
            layout.addWidget(button)
        self.auto = QCheckBox("最後に開いたプロジェクトを自動で開く", checked=settings.auto_open())
        self.auto.setToolTip("次の起動から、この画面を出さずに開きます\nこの画面は「ファイル」の「プロジェクトを開く」でも出せます")
        self.auto.toggled.connect(lambda on: settings.save(autoOpen=on))
        layout.addWidget(self.auto)
        buttons = QDialogButtonBox()
        self.open_button = buttons.addButton("開く", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton("キャンセル", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.rows.itemActivated.connect(lambda _: self.path and self.accept())
        self.rows.currentItemChanged.connect(lambda *_: self.sync())
        self.rows.customContextMenuRequested.connect(self.context_menu)
        self.fill(names)
        self.show_notice(notice)

    def fill(self, names, selected=None):
        """一覧を作り直す。selected がなければ、開ける最初のものを選ぶ。"""
        self.rows.clear()
        for name in names:
            self.add_row(name)
        usable = [row for row in map(self.rows.item, range(self.rows.count())) if row.flags()]
        chosen = [row for row in usable if row.data(PATH) == selected] or usable
        if chosen:
            self.rows.setCurrentItem(chosen[0])
        self.sync()

    def add_row(self, name):
        found = examine(name)
        title = found.name or Path(name).name or name
        is_open = self.opened is not None and Path(name) == Path(self.opened)
        mark = f"　（{found.problem}）" if found.problem else "　（開いています）" if is_open else ""
        date = f"保存 {found.saved:%Y/%m/%d %H:%M}" if found.saved else ""
        row = QListWidgetItem("\n".join((title + mark, date, name)))
        for role, value in ((PATH, name), (PARTS, (title + mark, date, name))):
            row.setData(role, value)
        lines = found.memo.splitlines()
        if lines:
            shown = lines[:MEMO_LINES] + ["…"] * (len(lines) > MEMO_LINES)
            row.setToolTip("\n".join(shown))
        if found.problem:
            row.setFlags(Qt.ItemFlag.NoItemFlags)
        self.rows.addItem(row)
        box = QWidget(objectName="more")
        box.setStyleSheet("QWidget#more { background:transparent; }")
        side = QHBoxLayout(box)
        side.setContentsMargins(0, 0, 6, 0)
        side.addStretch()
        button = QPushButton(MORE, autoDefault=False, toolTip="このプロジェクトのメニューを開きます。右クリックでも開けます")
        button.setFixedSize(MORE_WIDTH, 28)
        button.setStyleSheet("font-size:18px; font-weight:bold; padding:0;")
        button.clicked.connect(lambda: self.open_menu(row, button.mapToGlobal(button.rect().bottomLeft())))
        side.addWidget(button)
        self.rows.setItemWidget(row, box)
        attach(box)

    def context_menu(self, point):
        row = self.rows.itemAt(point)
        if row:
            self.open_menu(row, self.rows.viewport().mapToGlobal(point))

    def open_menu(self, row, point):
        self.rows.setCurrentItem(row)
        self.menu(row).exec(point)

    def menu(self, row):
        menu = QMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        name, usable = row.data(PATH), bool(row.flags())
        for draw, text, action, enabled, tip in (
                (menu_icons.folder, f"{filer()}で表示", self.reveal, usable, "プロジェクトのフォルダを開きます"),
                (menu_icons.trash, "リストからプロジェクトを削除", self.remove, True, "この一覧から除くだけで、フォルダは消しません")):
            entry = menu.addAction(menu_icons.menu_icon(draw, theme.code("text")), text)
            entry.setEnabled(enabled)
            entry.setToolTip(tip)
            # メニューを閉じてから動かす。一覧を作り直すと、押したボタンも消えるため。
            entry.triggered.connect(lambda _, run=action: QTimer.singleShot(0, self, lambda: run(name)))
        attach(menu)
        return menu

    def reveal(self, name):
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(name)):
            self.show_notice(f"フォルダを表示できません\n{name}")

    def names(self):
        return [self.rows.item(i).data(PATH) for i in range(self.rows.count())]

    def remove(self, name):
        settings.forget(name)
        self.fill([item for item in self.names() if item != name])

    def sync(self):
        """選んだ行に合わせる。"""
        row = self.rows.currentItem()
        self.path = row.data(PATH) if row and row.flags() else None
        self.show_notice("")
        self.open_button.setEnabled(self.path is not None)

    def show_notice(self, text):
        self.notice.setText(text)
        self.notice.setVisible(bool(text))

    def create(self):
        place = FileDialog.getExistingDirectory(self, "プロジェクトフォルダを作る場所を選ぶ", self.place())
        if not place:
            return
        dialog = NewProject(self, place)
        if dialog.exec():
            self.path = dialog.path
            self.accept()

    def browse(self):
        picked, _ = FileDialog.getOpenFileName(self, "既存のプロジェクトを開く", self.place(), FILTER)
        if not picked:
            return
        path = Path(picked)
        root = path.parent
        problem = examine(root).problem
        if not problem and (root / project_file(root)) != path:
            problem = f"このフォルダでは {project_file(root)} を使います"
        if problem:
            self.show_notice(f"プロジェクトを開けません\n{path}\n{problem}")
            return
        self.path = str(root)
        self.accept()

    def place(self):
        """フォルダとファイルの選択を始める場所。並べて置くことが多いため、選択中のプロジェクトの隣とする。"""
        row = self.rows.currentItem() or self.rows.item(0)
        return str(Path(row.data(PATH)).parent) if row else ""


def choose(parent=None, **options):
    """選んだプロジェクトのフォルダ。やめたら None。"""
    dialog = Start(existing(), parent, **options)
    path = dialog.path if dialog.exec() else None
    dialog.deleteLater()
    return path


def begin(window, given=None):
    """プロジェクトを決めて、画面を表示する。やめたら False。開けなければ、理由を添えて選び直す。"""
    root, notice = given or last(), ""
    if root and str(root).endswith(SUFFIX):
        root = Path(root).parent
    while True:
        found = examine(root) if root else None
        if found is None or found.problem:
            if found:
                notice = f"プロジェクトを開けませんでした\n{root}\n{found.problem}"
            root = choose(notice=notice)
            if not root:
                return False
        window.show()
        try:
            window.open_project(root)
            return True
        except (Problem, Problems, OSError) as exc:
            notice, root = f"プロジェクトを開けませんでした\n{root}\n{message(exc)}", None
            window.hide()
