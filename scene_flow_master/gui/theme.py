"""明るい配色と暗い配色。画面の色はここに置き、使う側は用途の名前で指定する。

コピー元: TileMapMaster tile_map_master/gui/theme.py、check.png、down_dark.png、down_light.png
コミット: 9c6f68b
変更点: 使わない色を除き、シーンの種類の色を加えた。

仮想画面の中の色は、配色で変えないため対象にしない。
"""

from pathlib import Path
from string import Template

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication

from ..adapters import settings

LIGHT, DARK = "light", "dark"
SCHEMES = {LIGHT: Qt.ColorScheme.Light, DARK: Qt.ColorScheme.Dark}

# 用途: (暗い配色, 明るい配色)
COLORS = dict(
    # 部品
    window=("#141922", "#E9EDF2"), panel=("#1E2733", "#F6F8FA"), field=("#101722", "#FFFFFF"),
    text=("#E4EAF2", "#1E2733"), weak=("#8997A9", "#5D6B7A"), title=("#66DFCC", "#0B6E66"),
    warning=("#FFB454", "#A04E00"), accent=("#48D9BE", "#0A7F74"),
    button=("#283548", "#DDE4EC"), button_edge=("#425268", "#A9B6C5"), hover=("#355263", "#BFDCE0"),
    off=("#1B2330", "#E6EAEF"), off_edge=("#2C3848", "#C9D1DA"), off_text=("#6F7D90", "#7A8694"),
    checked=("#145B59", "#BFE6E0"), selected=("#176A66", "#1B7F78"), selected_text=("#FFFFFF", "#FFFFFF"),
    check_edge=("#F2F7FC", "#5D6B7A"),
    splitter=("#3B485B", "#BCC7D3"), track=("#101722", "#DCE3EA"), handle=("#52657D", "#9AA9BA"),
    tip=("#283548", "#FFFFFF"), notice=("#FFCE65", "#6B4A00"),
    # いちばん押してほしいボタン
    primary=("#17857B", "#0A7F74"), primary_hover=("#1C9C90", "#086A61"), primary_text=("#FFFFFF", "#FFFFFF"),
    swatch_edge=("#66798F", "#5D6B7A"), chosen=("#FFCE65", "#D45500"),
    # 仮想画面の外側と、そこに示す文
    outside=("#13181F", "#D6DCE4"), message=("#A8B6C5", "#3D4A58"),
    # UI の種類の印
    part=("#9CC4F2", "#2C5F94"),
    # シーンの種類
    screen=("#66B8FF", "#0B5FA5"), layout=("#68E6CF", "#0A7F74"), dialog=("#FFB454", "#A04E00"),
    # 一覧の 1 行ごとの下地と、グループの印
    stripe=("#18293B", "#EDF5FC"), folder=("#D8B45C", "#D6A233"),
    # シーンをまとめるコンテナ。シーンのどの種類とも違う色とする
    container=("#A98BFF", "#7443C4"),
    # ステートと、移り方ごとの線
    state=("#9C8CFF", "#5B4BC4"), goto=("#66B8FF", "#0B5FA5"), call=("#FFC24D", "#A86200"),
)

STYLE = Template("""
QWidget { font-size:13px; color:$text; background:$window; selection-background-color:$selected; selection-color:$selected_text; }
QSplitter::handle { background:$splitter; }
QScrollBar { background:$track; margin:0; padding:0; border:none; }
QScrollBar:vertical { width:12px; }
QScrollBar:horizontal { height:12px; }
QScrollBar::handle { background:$handle; border-radius:4px; min-height:18px; min-width:18px; }
QScrollBar::handle:hover { background:$accent; }
QScrollBar::add-line, QScrollBar::sub-line { width:0; height:0; }
QScrollBar::add-page, QScrollBar::sub-page { background:transparent; }
QWidget:disabled { color:$weak; }
QWidget#panel, QWidget#bar, QWidget#row, QWidget#group, QWidget#panel QLabel, QWidget#panel QCheckBox { background:$panel; }
QWidget#panel QStackedWidget { background:$panel; }
QWidget#panel { border-radius:6px; }
QLabel { padding:2px; }
QLabel#title { color:$title; font-weight:600; }
QWidget#panel QWidget#caption { background:$checked; border-left:4px solid $accent; border-radius:4px; }
QWidget#panel QWidget#caption QLabel { background:transparent; font-size:15px; font-weight:700; }
QPushButton#side { padding:0; border-radius:3px; color:$title; }
QPushButton#fold { color:$title; font-weight:600; text-align:left; }
QPushButton#primary:enabled { background:$primary; color:$primary_text; border-color:$accent; font-weight:600; }
QPushButton#primary:enabled:hover { background:$primary_hover; }
QLabel#warning { color:$warning; }
QLabel#weak { color:$weak; }
QPushButton, QLineEdit, QPlainTextEdit, QTabBar::tab, QSpinBox, QDoubleSpinBox, QComboBox {
    background:$button; border:1px solid $button_edge; border-radius:4px; padding:4px 6px; }
QComboBox::drop-down { border:0; width:18px; }
QComboBox::down-arrow { image:url("$down"); width:12px; height:12px; }
QCheckBox::indicator { width:13px; height:13px; border:1px solid $check_edge; border-radius:2px; background:$field; }
QCheckBox::indicator:hover, QCheckBox::indicator:focus { border-color:$accent; }
QCheckBox::indicator:checked { background:$selected; image:url("$check"); }
QCheckBox::indicator:disabled { border-color:$off_text; }
QRadioButton::indicator { width:11px; height:11px; border:1px solid $check_edge; border-radius:6px; background:$field; }
QRadioButton::indicator:checked { background:$accent; }
QRadioButton::indicator:disabled { border-color:$off_text; }
QPushButton:hover, QMenu::item:selected, QMenuBar::item:selected { background:$hover; }
QPushButton:checked, QTabBar::tab:selected { background:$checked; border-color:$accent; }
QPushButton:focus, QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus { border-color:$accent; }
QPushButton:disabled, QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {
    color:$off_text; background:$off; border-color:$off_edge; }
/* 編集画面の右側は、一度に多くの項目が見えるように、1 行の欄を低くする */
*[tight="true"] QLineEdit, *[tight="true"] QSpinBox, *[tight="true"] QDoubleSpinBox, *[tight="true"] QComboBox, *[tight="true"] QPushButton {
    padding:0 6px; min-height:21px; }
/* 画面に収まらないメニューは、列を分けずに、上下に動かせるようにする */
QMenu { menu-scrollable:1; }
QListView, QListWidget, QTreeWidget, QTableWidget { background:$field; border:1px solid $off_edge; }
QListView::indicator { width:13px; height:13px; border:1px solid $check_edge; border-radius:2px; background:$field; }
QListView::indicator:checked { background:$selected; image:url("$check"); }
QTreeWidget, QListWidget { alternate-background-color:$stripe; }
QTreeWidget::item { padding:2px; }
QTreeWidget::item:selected, QTableWidget::item:selected { background:$selected; color:$selected_text; }
QHeaderView::section { background:$button; border:1px solid $button_edge; padding:2px; }
QListView::item { padding:3px; }
QListView::item:selected { background:$selected; color:$selected_text; }
QMenu QListView::item:hover:!selected { background:$hover; }
QToolTip { background:$tip; color:$notice; border:1px solid $button_edge; }
QLabel#tips { background:$tip; color:$text; border:1px solid $accent; padding:5px 8px; font-size:12px; font-weight:normal; }
""")

current = DARK


def code(name):
    """用途の名前から、今の配色の色を #RRGGBB で返す。"""
    return COLORS[name][current == LIGHT]


def color(name):
    return QColor(code(name))


def style():
    """主画面と、主画面を持たないダイアログに設定するスタイル。"""
    images = {name: Path(__file__).with_name(file).as_posix() for name, file in (("check", "check.png"), ("down", f"down_{current}.png"))}
    return STYLE.substitute({name: code(name) for name in COLORS}, **images)


def restore():
    """選んである配色にする。選んでいなければ、Windows の設定に従う。どちらかわからなければ、暗くする。

    窓の枠や、スタイルを指定していない部品は Qt の配色に従うため、そちらも揃える。
    """
    global current
    hints, name = QApplication.styleHints(), settings.theme()
    if name:
        hints.setColorScheme(SCHEMES[name])
        current = name
    else:
        hints.unsetColorScheme()
        current = LIGHT if hints.colorScheme() == Qt.ColorScheme.Light else DARK
