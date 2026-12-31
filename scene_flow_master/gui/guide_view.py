"""入力ガイドアイコンに使う機器の選択肢と、図柄の一覧。documents/05-GuiSpecification.md 第 9 章。"""

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import QListView, QListWidget, QListWidgetItem, QVBoxLayout

from ..application import rendering
from ..core import guiding
from ..core.problem import Problem
from .compositor import converted
from .flow_inspector import button, line
from .qt_dialogs import FileDialog
from .tips import Dialog, attach
from .widgets import plain

PADS = dict(Xbox="Xbox", DualShock4="DualShock 4", DualSense="DualSense", Switch="Switch Pro")
SOURCES = dict(Directions="上下左右", Pointer="ポインターを動かす", Scroll="スクロール")
# シーン編集で選ぶ、表示に使う機器
DEVICES = {"マウス": guiding.Device(), "キーボード": guiding.Device(guiding.KEYBOARD)} | {
    name: guiding.Device(guiding.GAMEPAD, pad) for pad, name in PADS.items()}


def inputs(project):
    """入力の (ID, 表示) の一覧。"""
    return [(id, item["name"] or id) for id, item in project["inputs"].items()]


class IconDialog(Dialog):
    """図柄の一覧。PNG に書き出して、差し替える画像のもとにできる。"""

    def __init__(self, parent, project):
        super().__init__(parent)
        self.project = project
        self.setWindowTitle("入力ガイドアイコンの一覧")
        self.resize(820, 620)
        column = QVBoxLayout(self)
        column.addWidget(plain(f"「素材管理」に、「{guiding.PREFIX}」と図柄の名前をつなげた ID の画像を取り込むと、その図柄に差し替わります。"
                               f"例えば、{guiding.PREFIX}Key_Enter とします。差し替えたものには ● を示します。"))
        self.list = QListWidget(toolTip="図柄と、その名前です")
        self.list.setViewMode(QListView.ViewMode.IconMode)
        self.list.setMovement(QListView.Movement.Static)
        self.list.setResizeMode(QListView.ResizeMode.Adjust)
        self.list.setIconSize(QSize(72, 48))
        self.list.setGridSize(QSize(152, 78))
        self.list.setStyleSheet("QListWidget { background: #46604F; color: #FFFFFF; }")
        assets = project.model.assets.data["assets"]
        for name, image in rendering.guide_icons(project):
            picture = QPixmap.fromImage(converted(image))
            if picture.height() < 48:
                times = 48 // picture.height()
                picture = picture.scaled(picture.size() * max(1, times), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.FastTransformation)
            mark = "● " if guiding.PREFIX + name in assets else ""
            self.list.addItem(QListWidgetItem(QIcon(picture), mark + name))
        column.addWidget(self.list, 1)
        self.notice = plain(objectName="weak")
        column.addWidget(self.notice)
        column.addWidget(line(button("PNG を書き出す…", "選んだフォルダに、すべての図柄を PNG で書き出します。同じ名前のファイルは置き換えます", self.export),
                              button("閉じる", "この一覧を閉じます", self.accept)))
        attach(self)

    def export(self):
        folder = FileDialog.getExistingDirectory(self, "図柄を書き出すフォルダを選ぶ")
        if not folder:
            return
        try:
            many = len(rendering.save_guide_icons(self.project, folder))
        except Problem as problem:
            self.notice.setText(problem.message)
            return
        self.notice.setText(f"{many} 個の図柄を書き出しました。")
