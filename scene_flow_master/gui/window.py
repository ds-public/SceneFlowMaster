"""主画面。シーンの一覧と、プレビュー、AI の作業中の表示をつなぐ。

手順の参考: TileMapMaster tile_map_master/gui/window.py
コミット: 9c6f68b
編集は、まだできない。フロー編集とシーン編集は、ここにタブとして加える。
"""

import traceback

from PySide6.QtCore import QByteArray, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QKeySequence, QPixmap
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPushButton, QSplitter,
    QTabWidget, QVBoxLayout, QWidget)

from .. import VERSION
from ..adapters import settings
from ..application import viewing
from ..application.rendering import Scenery
from ..core.problem import Problem, Problems
from . import start, theme
from .compositor import converted
from .preview import PreviewWindow
from .tips import SWITCH, Tips, attach
from .widgets import LABELS, panel, plain, scene_label
from .work_lock import WorkLock

ROLE = Qt.ItemDataRole.UserRole
NOTE = "編集の画面は、まだありません。シーンを選んで、プレビューで動きを確かめられます。"


class Picture(QLabel):
    """枠に収まる大きさで、絵を示す。"""

    def __init__(self):
        super().__init__(alignment=Qt.AlignmentFlag.AlignCenter, wordWrap=True, textFormat=Qt.TextFormat.PlainText)
        self.setMinimumSize(200, 120)
        self.picture = None

    def show_picture(self, picture, text=""):
        self.picture = picture
        self.setText(text)
        self.fit()

    def fit(self):
        if self.picture is None:
            return
        ratio, room = self.devicePixelRatioF(), self.contentsRect().size()
        wide, high = self.picture.width(), self.picture.height()
        scale = min(room.width() * ratio / wide, room.height() * ratio / high)
        # 小さい画面は、画素がそのまま見えるように整数倍で広げる
        scale = max(1, int(scale)) if scale >= 1 else scale
        way = Qt.TransformationMode.FastTransformation if scale >= 1 else Qt.TransformationMode.SmoothTransformation
        found = self.picture.scaled(max(1, round(wide * scale)), max(1, round(high * scale)), mode=way)
        found.setDevicePixelRatio(ratio)
        self.setPixmap(QPixmap.fromImage(found))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.project = self.stamp = None
        # 外の変更を読み直せず、前の内容を表示しているか
        self.behind = False
        # 確認を表示している間は、AI への引き渡しと、外の変更の確認を待たせる
        self.asking = False
        self.build()
        self.preview = PreviewWindow(self)
        self.preview.located.connect(self.locate)
        self.work_lock = WorkLock(self)
        self.watch = QTimer(self, interval=1000)
        self.watch.timeout.connect(self.check_outside)
        self.door = QTimer(self, interval=300)
        self.door.timeout.connect(self.check_request)
        self.show_project()

    # ---- 組み立て

    def build(self):
        area = self.screen().availableGeometry().size()
        self.resize(QSize(1280, 800).boundedTo(area))
        placed = settings.load().get("window")
        if isinstance(placed, str):
            self.restoreGeometry(QByteArray.fromBase64(placed.encode()))
        # 既定の Windows 11 の部品は余白が広く、狭い欄の数字が隠れる
        if QApplication.style().name() != "fusion":
            QApplication.setStyle("Fusion")
        theme.restore()
        self.setStyleSheet(theme.style())
        Tips.set_enabled(settings.tips())
        # Windows の設定に従っている間は、その変更にも合わせる
        QApplication.styleHints().colorSchemeChanged.connect(self.show_theme, Qt.ConnectionType.QueuedConnection)
        body = QWidget()
        self.setCentralWidget(body)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(8, 4, 8, 4)
        self.news = QWidget(objectName="bar")
        line = QHBoxLayout(self.news)
        line.setContentsMargins(4, 0, 4, 0)
        self.news_text = plain(objectName="warning")
        close = QPushButton("閉じる", toolTip="この知らせを消します")
        close.clicked.connect(self.news.hide)
        line.addWidget(self.news_text, 1)
        line.addWidget(close)
        self.news.hide()
        layout.addWidget(self.news)
        self.tabs = QTabWidget()
        self.tabs.addTab(self.build_scenes(), "シーン一覧")
        layout.addWidget(self.tabs, 1)
        self.place_label = QLabel()
        self.statusBar().addWidget(self.place_label, 1)
        self.tips_box = QCheckBox("TIPS", checked=Tips.enabled, focusPolicy=Qt.FocusPolicy.NoFocus, toolTip=SWITCH)
        self.tips_box.toggled.connect(self.set_tips)
        self.statusBar().addPermanentWidget(self.tips_box)
        self.build_menus()

    def build_scenes(self):
        page = QSplitter(childrenCollapsible=False)
        box, column = panel("シーン")
        self.scenes = QListWidget(toolTip="ダブルクリックすると、このシーンからプレビューを始めます")
        self.scenes.currentItemChanged.connect(lambda *_: self.show_scene())
        self.scenes.itemActivated.connect(lambda _: self.guard(self.preview_scene))
        column.addWidget(self.scenes, 1)
        self.start_button = QPushButton("最初からプレビュー", toolTip="最初のスクリーンから再生します  F5")
        self.start_button.clicked.connect(lambda: self.guard(self.preview_start))
        self.scene_button = QPushButton("このシーンからプレビュー", toolTip="選んだシーンから再生します  Shift+F5")
        self.scene_button.clicked.connect(lambda: self.guard(self.preview_scene))
        column.addWidget(self.start_button)
        column.addWidget(self.scene_button)
        page.addWidget(box)
        box, column = panel("画面")
        self.picture = Picture()
        self.memo = plain()
        column.addWidget(self.picture, 1)
        column.addWidget(self.memo)
        column.addWidget(plain(NOTE, objectName="weak"))
        page.addWidget(box)
        page.setStretchFactor(1, 1)
        page.setSizes([320, 940])
        return page

    def build_menus(self):
        def add(menu, text, action, key=None, tip=""):
            entry = QAction(text, self, toolTip=tip)
            if key:
                entry.setShortcut(QKeySequence(key))
            entry.triggered.connect(lambda _: self.guard(action))
            menu.addAction(entry)
            return entry
        menu = self.menuBar().addMenu("ファイル")
        add(menu, "プロジェクトを開く…", self.choose_project, "Ctrl+O", "プロジェクトを選ぶ画面を開きます。新しく作ることもできます")
        menu.addSeparator()
        add(menu, "終了", self.close, None, "このツールを終えます")
        menu = self.menuBar().addMenu("プレビュー")
        self.start_action = add(menu, "最初から", self.preview_start, "F5", "最初のスクリーンから再生します")
        self.scene_action = add(menu, "選んだシーンから", self.preview_scene, "Shift+F5", "一覧で選んだシーンから再生します")
        menu = self.menuBar().addMenu("表示")
        group = QActionGroup(self)
        for text, name in (("Windows の設定に合わせる", None), ("明るい配色", theme.LIGHT), ("暗い配色", theme.DARK)):
            entry = add(menu, text, lambda name=name: self.set_theme(name))
            entry.setCheckable(True)
            entry.setChecked(settings.theme() == name)
            group.addAction(entry)
        for action in self.menuBar().actions():
            attach(action.menu())

    def showEvent(self, event):
        super().showEvent(event)
        attach(self)

    def set_theme(self, name):
        settings.save(theme=name)
        self.show_theme()

    def show_theme(self, *_):
        theme.restore()
        self.setStyleSheet(theme.style())
        self.preview.setStyleSheet(theme.style())
        self.color_scenes()

    def set_tips(self, on):
        settings.save(tips=on)
        Tips.set_enabled(on)

    # ---- 確認と通知

    def ask(self, title, text, buttons, detail=""):
        """選んだボタンの番号を返す。最後のボタンは取り消しで、Esc と閉じるボタンもこれに当たる。"""
        box = QMessageBox(self)
        box.setWindowTitle(title)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(text)
        box.setInformativeText(detail)
        made = [box.addButton(label, QMessageBox.ButtonRole.ActionRole) for label in buttons]
        box.setEscapeButton(made[-1])
        self.hold(box.exec)
        box.deleteLater()
        return made.index(box.clickedButton()) if box.clickedButton() in made else len(made) - 1

    def hold(self, run):
        before, self.asking = self.asking, True
        try:
            return run()
        finally:
            self.asking = before

    def guard(self, run):
        """画面からの操作の入口。失敗は画面に示す。"""
        if self.asking:
            return None
        try:
            return run()
        except (Problem, Problems, OSError) as exc:
            self.ask("できませんでした", start.message(exc), ["閉じる"])
            return None

    def unexpected(self, kind, exc, trace):
        """想定していない例外。画面に出し、続けられるようにする。"""
        traceback.print_exception(kind, exc, trace)
        # 同じ誤りを、時間を進めるたびに出し続けないようにする
        self.preview.timer.stop()
        if not self.asking:
            self.ask("想定外のエラー", f"処理を完了できませんでした。\n{kind.__name__}: {exc}", ["閉じる"])

    def inform(self, text):
        """見落とさないよう、閉じるまで示す。"""
        self.news_text.setText(text)
        self.news.setVisible(bool(text))

    # ---- プロジェクト

    def choose_project(self):
        root = self.hold(lambda: start.choose(self, opened=self.project and self.project.root))
        if root:
            self.open_project(root)

    def open_project(self, root):
        root = start.Path(root).resolve()
        stamp = viewing.stamp(root)
        project = viewing.open_project(root)
        self.preview.close()
        self.work_lock.leave()
        self.project, self.stamp, self.behind = project, stamp, False
        self.inform("")
        settings.remember(root)
        self.show_project()
        self.work_lock.join(root)
        self.watch.start()
        self.door.start()

    def closeEvent(self, event):
        self.watch.stop()
        self.door.stop()
        self.preview.close()
        self.work_lock.leave()
        settings.save(window=bytes(self.saveGeometry().toBase64()).decode())
        super().closeEvent(event)

    # ---- AI の作業

    def paused(self):
        """AI の作業が始まり、操作を止める。"""
        self.preview.close()

    def resumed(self, title):
        """AI の作業が終わり、操作できるようになった。変わったシーンだけを読み直す。"""
        self.reload(title, True)

    def busy(self):
        return self.asking or QApplication.activeModalWidget() is not None or QApplication.activePopupWidget() is not None

    def check_request(self):
        """AI が作業を始めようとして待っていれば、操作を渡す。編集がまだできないため、未保存の変更はない。"""
        if self.project is None:
            return
        try:
            current = self.work_lock.check()
            if current and not self.busy():
                self.work_lock.give(current)
        except (OSError, Problem):
            pass  # 書き換えの途中で読めなかった場合は、次の機会に確かめる

    # ---- 外の変更

    def check_outside(self):
        if self.project is None or self.work_lock.suspended or self.busy():
            return
        if viewing.stamp(self.project.root) != self.stamp:
            self.reload("ほかのソフトウェアが、制作データを変えました")

    def reload(self, title, work=False):
        """変わったシーンだけを読み直し、一覧を示す。読めなければ、前の内容のまま、理由を示す。"""
        stamp = viewing.stamp(self.project.root)
        try:
            found = viewing.reload(self.project)
        except (Problem, Problems, OSError) as exc:
            if getattr(exc, "code", "") == "SESSION_BUSY":
                return  # 保存の途中。次の機会に確かめる
            self.stamp, self.behind = stamp, True
            self.inform(f"{title}が、読み直せません。前の内容を表示しています。\n{start.message(exc)}")
            return
        (self.stamp, self.behind), behind = (stamp, False), self.behind
        if found is None:
            if work:
                self.inform(f"{title}。内容は変わっていません")
            elif behind:
                self.inform("")
            return
        self.project, scenes, others = found
        parts = [f"変わったシーン: {'、'.join(scenes)}"] if scenes else []
        parts += [f"ほかに変わったファイル: {'、'.join(others)}"] if others else []
        self.inform(f"{title}。\n" + "\n".join(parts))
        self.show_project()
        if self.preview.isVisible():
            self.preview.offer(self.project)

    # ---- シーンの一覧

    def show_project(self):
        project = self.project
        name = project and (project.model.project.data["name"] or project.root.name)
        self.setWindowTitle(f"{name}　SceneFlowMaster {VERSION}" if name else f"SceneFlowMaster {VERSION}")
        before = self.selected()
        self.scenes.blockSignals(True)
        self.scenes.clear()
        if project:
            data = project.model.project.data
            size = "{} × {}（{}）".format(*data["resolution"]["size"], "固定" if data["resolution"]["mode"] == "Fixed" else "可変")
            self.place_label.setText(f"{project.root}　解像度 {size}")
            order = sorted(project.model.scenes.values(), key=lambda item: (list(LABELS).index(item.kind), item.id != data["startScreen"], item.id))
            for document in order:
                first = "　★ 最初のスクリーン" if document.id == data["startScreen"] else ""
                item = QListWidgetItem(f"{LABELS[document.kind]}: {scene_label(document)}{first}")
                item.setData(ROLE, document.id)
                self.scenes.addItem(item)
        self.scenes.blockSignals(False)
        self.color_scenes()
        self.select(before) or self.scenes.setCurrentRow(0)
        self.show_scene()

    def color_scenes(self):
        for index in range(self.scenes.count()):
            item = self.scenes.item(index)
            item.setForeground(theme.color(self.project.model.scenes[item.data(ROLE)].kind.lower()))

    def selected(self):
        item = self.scenes.currentItem()
        return item.data(ROLE) if item else None

    def select(self, name):
        for index in range(self.scenes.count()):
            if self.scenes.item(index).data(ROLE) == name:
                self.scenes.setCurrentRow(index)
                return True
        return False

    def locate(self, scene, trigger):
        """プレビューで押した動作の、シーンを選ぶ。"""
        self.select(scene)

    def show_scene(self):
        name = self.selected()
        for item in (self.start_button, self.start_action):
            item.setEnabled(bool(self.project and self.project.model.scenes))
        for item in (self.scene_button, self.scene_action):
            item.setEnabled(name is not None)
        if name is None:
            self.picture.show_picture(None, "シーンがありません" if self.project else "プロジェクトを開いてください")
            self.memo.setText("")
            return
        self.memo.setText(self.project.model.scenes[name].data["memo"])
        try:
            self.picture.show_picture(converted(Scenery(self.project, name).image()))
        except (Problem, Problems) as exc:
            self.picture.show_picture(None, start.message(exc))

    # ---- プレビュー

    def preview_start(self):
        first = self.project.model.project.data["startScreen"]
        self.preview.open(self.project, first or self.selected())

    def preview_scene(self):
        self.preview.open(self.project, self.selected())
