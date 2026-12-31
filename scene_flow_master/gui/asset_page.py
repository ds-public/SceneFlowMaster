"""素材の画面。documents/05-GuiSpecification.md 第 7 章。"""

from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import QAbstractItemView, QListWidget, QListWidgetItem, QScrollArea, QSplitter, QStackedWidget, QVBoxLayout, QWidget

from ..application import importing, library
from ..core.problem import Problem
from . import theme
from .asset_views import FontView, ImageView, SoundView
from .desk import Desk, show_places
from .fields import Check, Choice, Form, Line, Memo, Real, Several, Maybe, head
from .flow_inspector import button, line
from .import_dialog import FILTER, KINDS, RENDERS, ImportDialog
from .qt_dialogs import FileDialog
from .rooms import Rooms
from .tips import attach
from .widgets import panel, plain

ROLE = Qt.ItemDataRole.UserRole
FILTERS = (("Nearest", "画素の形を保つ"), ("Linear", "滑らかにする"))
HINT = ("素材を選ぶと、ここで確かめられます。\n\n・「取り込む」か、ファイルのドラッグで追加します\n"
        "・画像は PNG、音は WAV か Ogg、フォントは TTF か OTF を使えます\n・取り込んだ素材は、保存するまで、プロジェクトのフォルダには置きません")


class AssetPage(Desk):
    def __init__(self, host):
        super().__init__(host)
        self.setAcceptDrops(True)
        self.key, self.icons, self.unused = None, {}, set()
        self.view_key = None
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 4, 0, 0)
        whole = QSplitter(childrenCollapsible=False)
        whole.addWidget(self._build_list())
        middle, room = panel("表示")
        self.views = QStackedWidget()
        self.blank = plain(HINT, objectName="weak")
        self.blank.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.image_view, self.font_view, self.sound_view = ImageView(), FontView(), SoundView(host.audition)
        self.image_view.changed.connect(lambda border: self.set("9 スライスの線を動かす", border=border))
        for view in (self.blank, self.image_view, self.font_view, self.sound_view):
            self.views.addWidget(view)
        room.addWidget(self.views, 1)
        whole.addWidget(middle)
        whole.addWidget(self._build_side())
        whole.setStretchFactor(1, 1)
        Rooms(whole, "assets", (330, 600, 340), 1)
        self.whole_split = whole
        column.addWidget(whole)

    # ---- 組み立て

    def _build_list(self):
        box, column = panel("素材")
        column.addWidget(button("取り込む…", "画像、音、フォントのファイルを選んで追加します。ファイルのドラッグでも追加できます", self.import_files))
        self.kind_box = Choice([(None, "すべての種類"), *KINDS.items()], None, self.set_filter, "この種類の素材だけを示します")
        self.search = Line("", lambda _: True, "ID か名前で絞り込みます", "ID か名前で探す")
        self.search.textChanged.connect(lambda _: self.filter())
        self.only_provisional = Check("仮だけ", False, self.set_filter, "仮の素材だけを示します。本番の素材に差し替えるものを、確かめられます")
        self.only_unused = Check("使っていないものだけ", False, self.set_filter, "どこからも使っていない素材だけを示します")
        column.addWidget(self.kind_box)
        column.addWidget(self.search)
        column.addWidget(line(self.only_provisional, self.only_unused))
        self.list = QListWidget(toolTip="押すと、内容を示します。Ctrl か Shift を押しながら、複数を選べます")
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list.setIconSize(QSize(28, 28))
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.itemSelectionChanged.connect(self.show_chosen)
        column.addWidget(self.list, 1)
        self.count = plain(objectName="weak")
        column.addWidget(self.count)
        return box

    def _build_side(self):
        box, column = panel("設定")
        scroll = QScrollArea(widgetResizable=True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        inner = QWidget(objectName="group")
        self.room = QVBoxLayout(inner)
        self.room.setContentsMargins(0, 0, 4, 0)
        self.form = Form()
        self.room.addWidget(self.form)
        self.room.addStretch(1)
        scroll.setWidget(inner)
        column.addWidget(scroll, 1)
        return box

    # ---- 内容

    @property
    def assets(self):
        return self.model.assets.data["assets"]

    @property
    def chosen(self):
        return [item.data(ROLE) for item in self.list.selectedItems() if not item.isHidden()]

    def refresh(self):
        if self.project is None:
            return
        known = library.used(self.model)
        self.unused = {id for id in self.assets if ("asset", id) not in known}
        before = set(self.chosen)
        self.list.blockSignals(True)
        self.list.clear()
        order = list(KINDS)
        for id, item in sorted(self.assets.items(), key=lambda pair: (order.index(pair[1]["kind"]), pair[0].casefold())):
            marks = "".join(f"　{word}" for word, on in (("● 仮", item["provisional"]), ("使っていない", id in self.unused)) if on)
            row = QListWidgetItem(f"{KINDS[item['kind']]}　{id}{'　' + item['name'] if item['name'] else ''}{marks}")
            row.setData(ROLE, id)
            row.setToolTip(f"{row.text()}\n{item['path']}" + (f"\n{item['memo']}" if item["memo"] else ""))
            if item["provisional"]:
                row.setForeground(theme.color("warning"))
            row.setIcon(self.icon(item))
            self.list.addItem(row)
            row.setSelected(id in before)
        self.list.blockSignals(False)
        self.filter()

    def icon(self, item):
        """画像の縮小した姿。内容が同じなら、作り直さない。"""
        if item["kind"] != "Image":
            return QIcon()
        key = self.project.files.get(item["path"])
        if key not in self.icons:
            image = QImage.fromData(self.project.bytes(item["path"]) or b"")
            self.icons[key] = QIcon() if image.isNull() else QIcon(QPixmap.fromImage(
                image.scaled(56, 56, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)))
        return self.icons[key]

    def reset(self):
        self.icons, self.key, self.view_key = {}, None, None
        self.list.clear()
        self.search.setText("")

    def recolor(self):
        self.font_view.recolor()
        self.refresh()

    def set_filter(self, _):
        self.filter()
        return True

    def filter(self):
        words, kind, shown = self.search.text().casefold().split(), self.kind_box.currentData(), 0
        for row in range(self.list.count()):
            item = self.list.item(row)
            id = item.data(ROLE)
            asset = self.assets[id]
            on = (kind in (None, asset["kind"]) and (asset["provisional"] or not self.only_provisional.isChecked())
                  and (id in self.unused or not self.only_unused.isChecked()) and all(word in f"{id} {asset['name']}".casefold() for word in words))
            item.setHidden(not on)
            shown += on
        many = sum(item["provisional"] for item in self.assets.values())
        self.count.setText(f"{shown} 件を表示（全 {len(self.assets)} 件、仮 {many} 件）")
        self.show_chosen()

    def select(self, *ids):
        """絞り込みで隠れていれば、絞り込みをやめて選ぶ。"""
        for row in range(self.list.count()):
            if self.list.item(row).data(ROLE) in ids and self.list.item(row).isHidden():
                self.kind_box.load(None)
                self.only_provisional.load(False)
                self.only_unused.load(False)
                self.search.setText("")
                self.filter()
                break
        self.list.blockSignals(True)
        for row in range(self.list.count()):
            item = self.list.item(row)
            item.setSelected(item.data(ROLE) in ids)
            if item.isSelected():
                self.list.setCurrentItem(item, self.list.selectionModel().SelectionFlag.NoUpdate)
                self.list.scrollToItem(item)
        self.list.blockSignals(False)
        self.show_chosen()

    def show_chosen(self):
        ids = self.chosen
        self.show_view(ids)
        key = (len(ids), self.assets[ids[0]]["kind"]) if ids else None
        if key != self.key or len(ids) != 1:
            self.key = key
            self.rebuild(ids)
        if len(ids) == 1:
            self.load(ids[0])

    # ---- 表示

    def show_view(self, ids):
        id = ids[0] if len(ids) == 1 else None
        item = id and self.assets[id]
        key = id and (id, repr(item), self.project.files.get(item["path"]))
        if key == self.view_key:
            return
        self.view_key = key
        self.host.audition.stop()
        self.views.setCurrentWidget(self.blank)
        if not id:
            self.blank.setText(f"{len(ids)} 個の素材を選んでいます。右で、仮の印をまとめて変えられます。" if ids else HINT)
            return
        try:
            raw = self.project.bytes(item["path"])
            if raw is None:
                raise Problem("MISSING_FILE", "素材のファイルがありません。「差し替え」で、ファイルを選び直せます。")
            if item["kind"] == "Image":
                view = self.image_view
                view.show_asset(self.project, item, raw)
            elif item["kind"] == "Font":
                view = self.font_view
                view.show_asset(self.project, id, item)
            else:
                view = self.sound_view
                view.show_asset(id, item, raw)
            self.views.setCurrentWidget(view)
        except (OSError, ValueError, Problem) as exc:
            self.blank.setText(f"表示できません。{getattr(exc, 'message', exc)}")

    def hideEvent(self, event):
        super().hideEvent(event)
        self.host.audition.stop()

    # ---- 設定

    def rebuild(self, ids):
        old, self.form = self.form, Form()
        if len(ids) == 1:
            self._build_one(self.assets[ids[0]]["kind"])
        elif ids:
            self.form.lines.addRow(head(f"{len(ids)} 個の素材"))
            self.form.lines.addRow(line(button("仮の印を付ける", "選んだすべての素材を、仮の素材とします", lambda: self.mark(True)),
                                        button("仮の印を外す", "選んだすべての素材を、本番で使うものとします", lambda: self.mark(False))))
            self.form.lines.addRow(button("削除", "選んだ素材を削除します。使っているものがあると、削除できません", self.delete))
        self.room.replaceWidget(old, self.form)
        self.form.show()
        old.hide()
        old.deleteLater()
        attach(self.form)

    def _build_one(self, kind):
        form = self.form
        self.title = head("")
        form.lines.addRow(self.title)
        form.add("id", "ID", Line("", self.rename_one, "素材を見分ける名前です。変えると、参照している箇所もすべて直します", most=64))
        form.add("name", "名前", Line("", lambda value: self.set("名前を変える", name=value), "一覧に示す名前です。日本語を使えます"))
        form.add("memo", "説明", Memo("", lambda value: self.set("説明を変える", memo=value), "使う目的や、本番の素材への希望を、AI に伝えます"))
        form.add("provisional", "", Check("仮の素材", False, lambda on: self.set("仮の印を変える", provisional=on), "本番の素材に差し替える予定のものに付けます。指示書にも印を付けます"))
        if kind == "Image":
            form.add("filter", "拡大のしかた", Choice(FILTERS, "Nearest", lambda value: self.set("拡大のしかたを変える", filter=value), "大きさを変えて表示するときの描き方です。ドット絵では、画素の形を保ちます"))
            form.add("border", "9 スライス", Maybe(None, lambda value: self.set("9 スライスを変える", "border", border=value), lambda value, changed: Several(
                ("左", "下", "右", "上"), value, changed, 0, 8192, 1, "角として、引き伸ばさない幅です。画像の線のドラッグでも変えられます"), [4, 4, 4, 4], tip="角の形を保って引き伸ばすための、四辺の幅を指定します"))
        if kind == "Font":
            form.add("render", "描画", Choice(RENDERS, "Smooth", self.set_render, "ドット絵のフォントでは、画素の形を保つほうを選びます"))
            base = form.add("baseSize", "基準の大きさ", Real(1, 1000, 12, lambda value: self.set("基準の大きさを変える", baseSize=value), 1, "ビットマップ系のフォントが、きれいに表示される大きさです。この整数倍だけを使えます"))
            base.setDecimals(0)
            self.license = plain(objectName="weak")
            form.lines.addRow("ライセンス", self.license)
        self.path = plain(objectName="weak")
        form.lines.addRow("ファイル", self.path)
        form.lines.addRow(line(button("差し替え…", "ファイルだけを替えます。ID、設定、使っている場所は変わりません", self.replace),
                               button("使っている場所…", "この素材を使っている場所の一覧を示します", lambda: show_places(self.host, "asset", self.chosen[0]))))
        form.lines.addRow(button("削除", "この素材を削除します。使っていると、削除できません", self.delete))

    def load(self, id):
        item, form = self.assets[id], self.form
        self.title.setText(f"{KINDS[item['kind']]}　{id}")
        values = dict(id=id, name=item["name"], memo=item["memo"], provisional=item["provisional"])
        if item["kind"] == "Image":
            values |= dict(filter=item["filter"], border=item["border"])
        if item["kind"] == "Font":
            values |= dict(render=item["render"], baseSize=item["baseSize"] or 12)
            form.fields["baseSize"].setEnabled(item["render"] == "Bitmap")
            self.license.setText(item["license"] or "なし")
        form.load(values)
        raw = self.project.bytes(item["path"])
        self.path.setText(f"{item['path']}\n" + (f"{len(raw):,} バイト" if raw is not None else "ファイルがありません"))

    # ---- 編集

    def set(self, label, merge=None, /, **values):
        id = self.chosen[0]
        return self.apply([dict(op="SetAsset", id=id, values=values)], label, merge and (id, merge))

    def set_render(self, render):
        base = self.form.fields["baseSize"].take()
        return self.set("フォントの描画を変える", render=render, baseSize=base if render == "Bitmap" else None)

    def mark(self, on):
        self.apply([dict(op="SetAsset", id=id, values=dict(provisional=on)) for id in self.chosen], "仮の印を変える")

    def rename_one(self, to):
        id = self.chosen[0]
        done = self.rename_to("RenameAsset", "素材", id, to, self.assets)
        if done:
            self.select(to)
        return done

    def delete(self):
        ids = self.chosen
        self.apply([dict(op="DeleteAsset", id=id) for id in ids], f"素材 {'、'.join(ids)} を削除する")

    def replace(self):
        id = self.chosen[0]
        kind = self.assets[id]["kind"]
        words = " ".join(f"*{suffix}" for suffix in importing.SUFFIXES[kind])
        file, _ = FileDialog.getOpenFileName(self, f"{id} に使うファイルを選ぶ", "", f"{KINDS[kind]} ({words})")
        if file:
            self.host.guard(lambda: self.bring([(importing.load([file], kind, id), kind, {})], f"素材 {id} を差し替える"))

    def bring(self, groups, label):
        """差し替えになることは、選ぶときに示しているので、重ねて確認しない。"""
        return self.host.attempt(lambda: self.host.session.bring(groups, label, True))

    def import_files(self):
        files, _ = FileDialog.getOpenFileNames(self, "取り込む素材を選ぶ", "", FILTER)
        if files:
            self.take(files)

    def take(self, files):
        dialog = ImportDialog(self, self.assets, files)
        if self.run(dialog) and self.bring(dialog.groups, f"素材を {len(files)} 件取り込む" if len(files) > 1 else f"素材 {dialog.rows[0]['id']} を取り込む"):
            self.select(*(row["id"] for row in dialog.rows))

    # ---- ファイルのドラッグ

    def files_of(self, event):
        paths = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        return [path for path in paths if Path(path).is_file()]

    def dragEnterEvent(self, event):
        if self.project and self.files_of(event):
            event.acceptProposedAction()

    def dropEvent(self, event):
        files = self.files_of(event)
        event.acceptProposedAction()
        self.host.later(lambda: self.take(files))
