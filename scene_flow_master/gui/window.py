"""主画面。フロー編集と、プレビュー、保存、AI の作業中の表示をつなぐ。

手順の参考: TileMapMaster tile_map_master/gui/window.py
コミット: 9c6f68b
シーン編集は、ここにタブとして加える。今は、シーンの画像だけを示す。
"""

import traceback

from PySide6.QtCore import QByteArray, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QKeySequence, QPixmap
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QHBoxLayout, QLabel, QMainWindow, QMessageBox, QPushButton, QTabBar, QTabWidget, QVBoxLayout, QWidget)

from .. import VERSION
from ..adapters import autosaves, handover, settings
from ..application import viewing
from ..application.rendering import Scenery
from ..application.session import Session
from ..core.problem import Problem, Problems
from . import start, theme
from .compositor import converted
from .flow_page import FlowPage
from .preview import PreviewWindow
from .tips import SWITCH, Tips, attach
from .widgets import plain
from .work_lock import WorkLock

NOTE = "シーン編集は、まだできません。画像だけを示しています。"
UNSAVED = "画面に保存していない変更があるため、作業を始められません。利用者に、保存するよう伝えてください。"
# 自動で退避する間隔（ミリ秒）
AUTOSAVE = 60000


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


class ScenePage(QWidget):
    """1 つのシーンの画像。シーン編集ができるまでの、仮の画面。"""

    def __init__(self, id):
        super().__init__()
        self.id = id
        column = QVBoxLayout(self)
        self.picture, self.memo = Picture(), plain()
        column.addWidget(self.picture, 1)
        column.addWidget(self.memo)
        column.addWidget(plain(NOTE, objectName="weak"))

    def show_scene(self, project):
        document = project.model.scenes[self.id]
        self.memo.setText(document.data["memo"])
        try:
            self.picture.show_picture(converted(Scenery(project, self.id).image()))
        except (Problem, Problems) as exc:
            self.picture.show_picture(None, start.message(exc))


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.session = self.stamp = None
        # 外の変更を読み直せず、前の内容を表示しているか
        self.behind = False
        # 確認を表示している間は、AI への引き渡しと、外の変更の確認を待たせる
        self.asking = False
        # 答えを待っている AI の要求が、まだ続いているかを確かめる関数
        self.request = self.box = None
        # プレビューに渡した内容
        self.played = None
        self.checker = QTimer(self, singleShot=True, interval=250)
        self.checker.timeout.connect(self.check_problems)
        self.saver = QTimer(self, interval=AUTOSAVE)
        self.saver.timeout.connect(self.autosave)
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
        self.tabs = QTabWidget(tabsClosable=True, movable=False)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.flow = FlowPage(self)
        self.flow.opened.connect(lambda id: self.guard(lambda: self.open_scene(id)))
        self.flow.preview_wanted.connect(lambda id: self.guard(lambda: self.play(id)))
        self.scenes = self.flow.list
        self.tabs.addTab(self.flow, "フロー編集")
        for side in (QTabBar.ButtonPosition.LeftSide, QTabBar.ButtonPosition.RightSide):
            self.tabs.tabBar().setTabButton(0, side, None)
        self.tabs.currentChanged.connect(lambda _: self.show_tab())
        layout.addWidget(self.tabs, 1)
        self.place_label = QLabel()
        self.statusBar().addWidget(self.place_label, 1)
        self.tips_box = QCheckBox("TIPS", checked=Tips.enabled, focusPolicy=Qt.FocusPolicy.NoFocus, toolTip=SWITCH)
        self.tips_box.toggled.connect(self.set_tips)
        self.statusBar().addPermanentWidget(self.tips_box)
        self.build_menus()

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
        self.save_action = add(menu, "保存", self.save, "Ctrl+S", "変更したシーンと設定を、まとめて保存します")
        menu.addSeparator()
        add(menu, "終了", self.close, None, "このツールを終えます")
        menu = self.menuBar().addMenu("編集")
        self.undo_action = add(menu, "元に戻す", self.undo, "Ctrl+Z", "直前の操作を取り消します。保存した後の操作も取り消せます")
        self.redo_action = add(menu, "やり直し", self.redo, "Ctrl+Y", "取り消した操作を、もう一度行います")
        self.redo_action.setShortcuts([QKeySequence("Ctrl+Y"), QKeySequence("Ctrl+Shift+Z")])
        menu.addSeparator()
        add(menu, "シーンを探す", self.find_scene, "Ctrl+F", "シーンの一覧を、ID か表示名で絞り込みます")
        menu = self.menuBar().addMenu("プレビュー")
        self.start_action = add(menu, "最初から", self.preview_start, "F5", "最初のスクリーンから再生します")
        self.scene_action = add(menu, "選んだシーンから", self.preview_scene, "Shift+F5", "選んでいるシーンから再生します")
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
        self.flow.recolor()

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
        self.box = box
        try:
            self.hold(box.exec)
        finally:
            self.box = None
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

    @property
    def project(self):
        """編集中の内容。"""
        return self.session and self.session.project

    def open_project(self, root):
        root = start.Path(root).resolve()
        if not self.leave():
            return False
        stamp = viewing.stamp(root)
        project = viewing.open_project(root)
        self.preview.close()
        self.work_lock.leave()
        self.session, self.stamp, self.behind, self.played = Session(project), stamp, False, None
        self.inform("")
        settings.remember(root)
        while self.tabs.count() > 1:
            self.drop_tab(1)
        self.flow.reset()
        self.show_project()
        self.work_lock.join(root)
        self.watch.start()
        self.door.start()
        self.saver.start()
        if not self.work_lock.suspended:
            self.offer_autosave()
        return True

    def closeEvent(self, event):
        if self.session and not self.guard(self.leave):
            event.ignore()
            return
        self.watch.stop()
        self.door.stop()
        self.saver.stop()
        self.checker.stop()
        self.preview.close()
        self.work_lock.leave()
        settings.save(window=bytes(self.saveGeometry().toBase64()).decode())
        super().closeEvent(event)

    def leave(self):
        """閉じてよければ True。未保存の変更は、保存するか捨てるかを選ばせる。"""
        self.settle_fields()
        if not self.session or not self.session.dirty:
            return True
        choice = self.ask("未保存の変更", "保存していない変更があります。保存しますか？", ["保存する", "保存せずに閉じる", "キャンセル"])
        if choice == 0:
            return self.save()
        if choice == 1:
            self.session.discard()
            return True
        return False

    # ---- 編集と保存

    def settle_fields(self):
        """入力の途中の欄を確定する。"""
        widget = self.focusWidget()
        while widget is not None and widget is not self:
            if hasattr(widget, "commit"):
                widget.commit()
                return
            widget = widget.parentWidget()

    def edit(self, items, label, merge=None, confirm=False):
        """操作列を、元に戻せる 1 つの操作として加える。できなければ、理由を示して False を返す。"""
        if self.session is None or self.work_lock.suspended:
            return False
        try:
            self.session.edit(items, label, merge, confirm)
        except Problems as exc:
            if all(item.code == "CONFIRMATION_REQUIRED" for item in exc.items):
                if self.ask("確認", start.message(exc), ["続ける", "やめる"]) == 0:
                    return self.edit(items, label, merge, True)
                return False
            self.ask("できませんでした", start.message(exc), ["閉じる"])
            return False
        except (Problem, OSError) as exc:
            self.refused(exc)
            return False
        self.changed()
        return True

    def refused(self, exc):
        """編集を始められなかった。外で変わっていれば、読み直す。"""
        self.ask("できませんでした", start.message(exc), ["閉じる"])
        if getattr(exc, "code", "") == "EXTERNAL_MODIFICATION" and not self.session.dirty:
            self.reload("ほかのソフトウェアが、制作データを変えました")

    def changed(self):
        """編集した内容を、画面に反映する。"""
        self.flow.refresh()
        for index in range(self.tabs.count() - 1, 0, -1):
            if self.tabs.widget(index).id not in self.project.model.scenes:
                self.drop_tab(index)
        self.show_tab()
        self.show_state()
        self.checker.start()
        self.offer_preview()

    def undo(self):
        self.settle_fields()
        self.step(self.session.undo)

    def redo(self):
        self.step(self.session.redo)

    def step(self, run):
        try:
            label = run()
        except (Problem, OSError) as exc:
            self.refused(exc)
            return
        if label is not None:
            self.changed()
            self.statusBar().showMessage(f"{'元に戻しました' if run == self.session.undo else 'やり直しました'}: {label}", 4000)

    def save(self):
        """保存できたか、変更がなければ True。"""
        self.settle_fields()
        if not self.session or not self.session.dirty:
            return True
        warnings = []
        try:
            self.session.save(warnings)
        except Problem as exc:
            if exc.code != "EXTERNAL_MODIFICATION":
                raise
            if not self.resolve(exc, warnings):
                return False
        self.stamp, self.behind = viewing.stamp(self.session.root), False
        self.changed()
        self.statusBar().showMessage("保存しました", 4000)
        if warnings:
            self.ask("警告", start.message(Problems(warnings)), ["閉じる"])
        return True

    def resolve(self, exc, warnings):
        """編集している間に、排他に従わないソフトウェアが制作データを変えていた。保存できれば True。"""
        choice = self.ask("ほかのソフトウェアが変えています", exc.message, ["読み直す", "上書きして保存", "キャンセル"],
                          "「読み直す」では、保存していない変更を退避してから捨てます。次に開いたときに、復旧できます。\n"
                          "「上書きして保存」では、編集したファイルだけを今の内容で上書きします。変わる前の内容は、保存の履歴に残ります。")
        if choice == 0:
            self.session.autosave()
            self.session.kept = None
            self.session.discard()
            self.reload("ほかのソフトウェアが、制作データを変えました")
        elif choice == 1:
            self.session.save(warnings, overwrite=True)
            return True
        return False

    def show_state(self):
        """未保存の印と、使えるメニュー。"""
        session, project = self.session, self.project
        name = project and (project.model.project.data["name"] or project.root.name)
        dirty = bool(session and session.dirty)
        self.setWindowTitle(f"{'● ' if dirty else ''}{name}　SceneFlowMaster {VERSION}" if name else f"SceneFlowMaster {VERSION}")
        self.save_action.setEnabled(dirty)
        for action, stack, word in ((self.undo_action, session and session.undo_stack, "元に戻す"), (self.redo_action, session and session.redo_stack, "やり直し")):
            action.setEnabled(bool(stack))
            action.setText(f"{word}: {stack[-1][0]}" if stack else word)
        if project:
            data = project.model.project.data
            size = "{} × {}（{}）".format(*data["resolution"]["size"], "固定" if data["resolution"]["mode"] == "Fixed" else "可変")
            self.place_label.setText(f"{project.root}　解像度 {size}")
        usable = bool(project and project.model.scenes)
        self.start_action.setEnabled(usable)
        self.scene_action.setEnabled(usable)

    # ---- 検証と退避

    def check_problems(self):
        if self.session and not self.work_lock.suspended:
            errors, warnings, counts = self.session.validate()
            self.flow.show_problems(errors, warnings, counts["suppressedCount"])

    def autosave(self):
        """退避できなくても、編集は続けられる。"""
        if self.session and not self.asking and not self.flow.view.drag:
            try:
                if self.session.autosave():
                    self.statusBar().showMessage("保存していない変更を、復旧用に退避しました", 2000)
            except (Problem, OSError) as exc:
                self.statusBar().showMessage(f"復旧用の退避ができません。{start.message(exc)}", 10000)

    def offer_autosave(self):
        """前回、保存せずに終わったデータがあれば、復旧するかを尋ねる。"""
        root = self.session.root
        items = autosaves.listing(root)
        if not items:
            return
        try:
            self.session.acquire()
            self.session.release()
        except (Problem, OSError):
            return  # ほかの画面が編集している。その画面が退避したものかもしれない
        when = start.datetime.fromisoformat(items[0]["createdAt"]).astimezone().strftime("%Y-%m-%d %H:%M")
        old = "\n退避した後に、制作データが保存されています。復旧すると、その変更は失われます。" if items[0]["baseRevision"] != self.project.revision else ""
        choice = self.ask("復旧", f"保存されずに終わった変更があります（{when}）。復旧しますか？", ["復旧する", "捨てる", "後で決める"],
                          f"「復旧する」では、保存していない変更として開きます。保存するまで、ファイルは変わりません。{old}")
        if choice == 0:
            self.guard(lambda: self.session.restore(items[0]["id"]))
            self.changed()
        elif choice == 1:
            for item in items:
                autosaves.discard(root, item["id"])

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
        """AI が作業か書き込みを始めようとして待っていれば、操作を渡す。未保存の変更があれば、扱いを尋ねる。"""
        if self.session is None:
            return
        root = self.session.root
        try:
            if self.request:
                if not self.request() and self.box:
                    self.box.done(0)  # AI が待つのをやめた
                return
            if current := self.work_lock.check():
                waits, run = lambda: self.work_lock.waits(current), lambda: self.start_work(current)
            elif self.session.holding and (request := handover.waiting(root)):
                if request["state"] == handover.REQUESTED:
                    handover.answer(root, request, handover.SEEN)
                waits, run = lambda: self.still_waiting(root, request), lambda: self.hand_over(root, request)
            else:
                return
        except (OSError, Problem):
            return  # 書き換えの途中で読めなかった場合は、次の機会に確かめる
        if self.busy() or QApplication.mouseButtons() != Qt.MouseButton.NoButton:
            return
        self.request = waits
        # 同じタイマーは、処理を終えるまで次の回を知らせないので、確認の表示は切り離す
        QTimer.singleShot(0, lambda: self.answer_request(run))

    def answer_request(self, run):
        try:
            self.guard(run)
        finally:
            self.request = None

    @staticmethod
    def still_waiting(root, request):
        found = handover.waiting(root)
        return found is not None and found["token"] == request["token"]

    def hand_over(self, root, request):
        """作業を宣言しない書き込み 1 回のために、編集権を手放す。"""
        reason = UNSAVED
        try:
            reason = self.make_way(request["command"])
        finally:
            if reason:
                handover.answer(root, request, handover.REFUSED, reason)

    def start_work(self, current):
        """AI の作業が終わるまで、画面の操作を止める。"""
        reason = UNSAVED
        try:
            reason = self.make_way(current.text)
        finally:
            if reason:
                self.work_lock.refuse(current, reason)
        if reason == "":
            self.work_lock.give(current)

    def make_way(self, text):
        """未保存の変更をなくして、編集権を手放す。できなければ理由を返す。AI が待つのをやめていれば None。"""
        self.settle_fields()
        if self.session.dirty:
            choice = self.ask("AI の作業の開始", "AI が作業を始めようとしていますが、保存していない変更があります。\n保存しますか？",
                              ["保存して始める", "保存せずに始める", "始めさせない"],
                              f"AI の作業: {text}\n\n「保存せずに始める」を選ぶと、保存していない変更は画面から消え、AI は最後に保存した内容から作業します。")
            if not self.request():
                self.inform("AI が待つのをやめたため、作業は始まっていません")
                return None
            if choice == 2:
                return "画面で、作業の開始が取り消されました。利用者に確かめてから再実行してください。"
            if choice == 0:
                if not self.save():
                    return UNSAVED
            else:
                self.session.discard()
                self.changed()
        self.session.settle()
        return UNSAVED if self.session.holding else ""

    # ---- 外の変更

    def check_outside(self):
        # 編集している間は、保存するときに確かめる
        if self.session is None or self.session.dirty or self.work_lock.suspended or self.busy():
            return
        if viewing.stamp(self.project.root) != self.stamp:
            self.reload("ほかのソフトウェアが、制作データを変えました")

    def reload(self, title, work=False):
        """変わったシーンだけを読み直し、一覧を示す。読めなければ、前の内容のまま、理由を示す。"""
        stamp = viewing.stamp(self.project.root)
        try:
            found = viewing.reload(self.session.saved)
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
        project, scenes, others = found
        self.session.reset(project)
        parts = [f"変わったシーン: {'、'.join(scenes)}"] if scenes else []
        parts += [f"ほかに変わったファイル: {'、'.join(others)}"] if others else []
        self.inform(f"{title}。\n" + "\n".join(parts))
        self.changed()

    # ---- シーン

    def show_project(self):
        self.show_state()
        self.flow.refresh()
        self.checker.start()

    def selected(self):
        """選んでいるシーン。シーンのタブを開いていれば、そのシーンとする。"""
        page = self.tabs.currentWidget()
        return page.id if isinstance(page, ScenePage) else self.flow.selected()

    def select(self, id):
        self.tabs.setCurrentIndex(0)
        return self.flow.select(id)

    def find_scene(self):
        self.tabs.setCurrentIndex(0)
        self.flow.search.setFocus()
        self.flow.search.selectAll()

    def locate(self, scene, trigger):
        """プレビューで押した動作の、きっかけを選ぶ。"""
        self.tabs.setCurrentIndex(0)
        self.flow.locate(scene, trigger)
        self.activateWindow()

    def open_scene(self, id):
        """シーンのタブを開く。"""
        for index in range(1, self.tabs.count()):
            if self.tabs.widget(index).id == id:
                self.tabs.setCurrentIndex(index)
                return
        self.tabs.setCurrentIndex(self.tabs.addTab(ScenePage(id), id))

    def show_tab(self):
        page = self.tabs.currentWidget()
        if isinstance(page, ScenePage) and page.id in self.project.model.scenes:
            page.show_scene(self.project)

    def close_tab(self, index):
        if index > 0:
            self.drop_tab(index)

    def drop_tab(self, index):
        page = self.tabs.widget(index)
        self.tabs.removeTab(index)
        page.deleteLater()

    # ---- プレビュー

    def play(self, id):
        self.settle_fields()
        self.played = self.playable()
        self.preview.open(self.project, id)

    def playable(self):
        """再生に関わる内容の印。ノードの位置と注釈は含めない。"""
        project = self.project
        return project.shared, *sorted(item for item in project.files.items() if item[0].startswith("Scenes/"))

    def offer_preview(self):
        """再生に関わる内容が変わったら、再生し直すかを尋ねる。"""
        if self.preview.isVisible() and self.playable() != self.played:
            self.played = self.playable()
            self.preview.offer(self.project)

    def preview_start(self):
        if self.project and self.project.model.scenes:
            self.play(self.project.model.project.data["startScreen"] or self.selected() or next(iter(self.project.model.scenes)))

    def preview_scene(self):
        if self.selected():
            self.play(self.selected())
