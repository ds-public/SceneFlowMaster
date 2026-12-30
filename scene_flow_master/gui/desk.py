"""素材、スタイル、共通設定の画面に共通の、編集の入口と、参照元の一覧。"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialogButtonBox, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

from ..adapters import sounds
from ..application import queries
from .preview_audio import QtAudio
from .problem_list import place_text
from .scene_dialogs import NameDialog, id_problem
from .tips import Dialog
from .widgets import plain

ROLE = Qt.ItemDataRole.UserRole
LABELS = dict(screen="スクリーン", layout="レイアウト", dialog="ダイアログ", toast="トースト", component="再利用する部品", style="スタイル",
              asset="素材", input="入力")
LABELS["tween-preset"] = "登録した Tween"


class PlaceDialog(Dialog):
    """参照元の一覧。選んだ場所を picked に残す。"""

    def __init__(self, parent, title, places):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(560, 380)
        self.picked = None
        column = QVBoxLayout(self)
        column.addWidget(plain(f"{len(places)} か所で使っています。" if places else "どこからも使っていません。"))
        self.list = QListWidget(toolTip="ダブルクリックすると、その場所へ移ります")
        for place in places:
            row = QListWidgetItem(place_text(place))
            row.setData(ROLE, place)
            self.list.addItem(row)
        self.list.itemActivated.connect(lambda _: self.finish())
        self.list.currentItemChanged.connect(lambda *_: self.accept_button.setEnabled(self.list.currentItem() is not None))
        column.addWidget(self.list, 1)
        buttons = QDialogButtonBox()
        self.accept_button = buttons.addButton("移る", QDialogButtonBox.ButtonRole.AcceptRole)
        self.accept_button.setToolTip("選んだ場所を、編集画面で示します")
        self.accept_button.setEnabled(False)
        buttons.addButton("閉じる", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.finish)
        buttons.rejected.connect(self.reject)
        column.addWidget(buttons)

    def finish(self):
        if row := self.list.currentItem():
            self.picked = row.data(ROLE)
            self.accept()


def show_places(host, kind, id):
    """参照元の一覧を示し、選んだ場所へ移る。"""
    dialog = PlaceDialog(host, f"{LABELS[kind]} {id} を使っている場所", queries.refs(host.project, kind, id)["references"])
    host.hold(dialog.exec)
    place = dialog.picked
    dialog.deleteLater()
    if place:
        host.go(place)


class Audition:
    """素材の試聴。音の出力は、最初に鳴らすときに用意する。"""

    make = QtAudio

    def __init__(self, host):
        self.host, self.audio, self.volume = host, None, 1.0

    def play(self, id):
        project = self.host.project
        item = project.model.assets.data["assets"][id]
        if self.audio is None:
            self.audio = type(self).make(self.host)
            self.audio.failed.connect(lambda text: self.host.statusBar().showMessage(f"音を鳴らせません。{text}", 8000))
        self.stop()
        path = sounds.place(project, item["path"])
        if item["kind"] == "Bgm":
            self.audio.play_bgm(path, self.volume)
        else:
            self.audio.play_se(path, self.volume)

    def stop(self):
        if self.audio:
            self.audio.stop()


class Desk(QWidget):
    """host は主画面。"""

    def __init__(self, host):
        super().__init__()
        self.host = host

    @property
    def project(self):
        return self.host.project

    @property
    def model(self):
        return self.project.model

    def apply(self, items, label, merge=None, confirm=False):
        return self.host.edit(items, label, merge and (type(self).__name__, merge), confirm)

    def tell(self, text):
        self.host.ask("できませんでした", text, ["閉じる"])

    def run(self, dialog):
        done = self.host.hold(dialog.exec)
        dialog.deleteLater()
        return bool(done)

    def rename(self, op, label, id, names, note="参照している箇所も、すべて直します。"):
        """ID を入力させて変える。変えた後の ID を返す。"""
        dialog = NameDialog(self, f"{label}の ID を変える", label, id, set(names) - {id}, note)
        return dialog.result_id if self.run(dialog) and self.rename_to(op, label, id, dialog.result_id, names) else None

    def rename_to(self, op, label, id, to, names):
        if to == id:
            return False
        if reason := id_problem(to, set(names) - {id}, label):
            self.tell(reason)
            return False
        return self.apply([dict(op=op, id=id, to=to)], f"{id} の ID を変える")
