"""主画面。フロー編集と、プレビュー、保存、AI の作業中の表示をつなぐ。

手順の参考: TileMapMaster tile_map_master/gui/window.py
コミット: 9c6f68b
最初の 5 つのタブは、常に示す。シーン編集のタブは、その右に加える。
"""

import traceback

from PySide6.QtCore import QByteArray, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QKeySequence
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QHBoxLayout, QLabel, QMainWindow, QMessageBox, QPushButton, QTabBar, QTabWidget, QVBoxLayout, QWidget)

from .. import VERSION
from ..adapters import autosaves, handover, settings, sounds, tables
from ..application import library, queries, saving, viewing
from ..application.session import Session
from ..core.problem import Problem, Problems
from . import start, theme
from .asset_page import AssetPage
from .common_page import CommonPage
from .deploy_dialog import DeployDialog
from .desk import Audition
from .flow_page import FlowPage
from .help import MANUAL, NOTES, AboutDialog, open_page
from .notice_pages import CommonDialogPage, NoticePage, ToastPage
from .part_icons import part_icon
from .prefab_page import PrefabPage
from .preview import PreviewWindow
from .record_dialogs import AutosaveDialog, HistoryDialog
from .scene_dialogs import SuppressDialog
from .scene_list import kind_icon
from .scene_page import ScenePage
from .style_page import StylePage
from .tips import SWITCH, Tips, attach
from .trial_page import TrialPage
from .widgets import plain, scene_name, scene_tip
from .work_lock import WorkLock

UNSAVED = "画面に保存していない変更があるため、作業を始められません。利用者に、保存するよう伝えてください。"
# 自動で退避する間隔（ミリ秒）
AUTOSAVE = 60000


def word_of(tables):
    """テーブルの内容が変わったかを調べる印。読めないときは、その理由とする。"""
    return tables.message if isinstance(tables, Problem) else tables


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
        # 最後に調べた、エラー、警告、抑制した警告
        self.problems = [], [], []
        self.audition = Audition(self)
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
        self.flow.choice_changed.connect(self.show_playable)
        self.flow.preview_wanted.connect(lambda id: self.guard(lambda: self.play(id)))
        self.scenes = self.flow.list
        self.tabs.addTab(self.flow, "フロー編集")
        self.assets, self.styles, self.prefabs, self.common = AssetPage(self), StylePage(self), PrefabPage(self), CommonPage(self)
        for page, name, tip in ((self.styles, "UIスタイル編集", "状態ごとの見た目と、登録した Tween の編集"),
                                (self.prefabs, "プレハブ編集", "プレハブの一覧と、動きの確認"), (self.assets, "素材管理", "画像、音、フォントの取り込みと、確認"),
                                (self.common, "共通設定", "解像度、フェード、共通の SE、カーソル、入力の割り当てなどの設定")):
            self.tabs.setTabToolTip(self.tabs.addTab(page, name), tip)
        self.tabs.setTabToolTip(0, "シーンのノードと、遷移の編集")
        for index in range(self.tabs.count()):
            for side in (QTabBar.ButtonPosition.LeftSide, QTabBar.ButtonPosition.RightSide):
                self.tabs.tabBar().setTabButton(index, side, None)
        self.tabs.currentChanged.connect(lambda _: self.show_tab())
        layout.addWidget(self.tabs, 1)
        self.place_label = QLabel()
        self.statusBar().addWidget(self.place_label, 1)
        self.tips_box = QCheckBox("TIPS", checked=Tips.enabled, focusPolicy=Qt.FocusPolicy.NoFocus, toolTip=SWITCH)
        self.tips_box.clicked.connect(self.set_tips)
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
        self.save_action = add(menu, "プロジェクトを保存", self.save, "Ctrl+S", "変更したシーンと設定を、まとめて保存します")
        menu.addSeparator()
        self.deploy_action = add(menu, "指示書を出力…", self.deploy, "Ctrl+E", "ランタイムの画面の実装を指示するデータを、Output フォルダに書き出します")
        self.autosave_action = add(menu, "退避したデータ…", self.show_autosaves, None, "保存せずに終わった変更を、復旧するか、捨てます")
        menu.addSeparator()
        add(menu, "終了", self.close, None, "このツールを終えます")
        menu = self.menuBar().addMenu("編集")
        self.undo_action = add(menu, "元に戻す", self.undo, "Ctrl+Z", "直前の操作を取り消します。保存した後の操作も取り消せます")
        self.redo_action = add(menu, "やり直し", self.redo, "Ctrl+Y", "取り消した操作を、もう一度行います")
        self.redo_action.setShortcuts([QKeySequence("Ctrl+Y"), QKeySequence("Ctrl+Shift+Z")])
        self.history_action = add(menu, "保存の履歴…", self.show_history, None, "保存した一覧を示し、前の保存に戻せます。シーンや素材の削除も戻せます")
        menu.addSeparator()
        add(menu, "シーンを探す", self.find_scene, "Ctrl+F", "シーンの一覧を、ID か名前で絞り込みます")
        menu = self.menuBar().addMenu("表示")
        self.themes, group = {}, QActionGroup(self)
        for text, name, tip in (("ライトモード", theme.LIGHT, "明るい配色にします"), ("ダークモード", theme.DARK, "暗い配色にします")):
            entry = self.themes[name] = add(menu, text, lambda name=name: self.set_theme(name), None, tip)
            entry.setCheckable(True)
            group.addAction(entry)
        self.themes[theme.current].setChecked(True)
        menu.addSeparator()
        self.tips_action = QAction("TIPS を表示", self, checkable=True, checked=Tips.enabled, toolTip=SWITCH)
        self.tips_action.triggered.connect(self.set_tips)
        menu.addAction(self.tips_action)
        menu = self.menuBar().addMenu("プレビュー")
        self.start_action = add(menu, "最初から", self.preview_start, "F5", "開始スクリーンから再生します")
        self.scene_action = add(menu, "選んだシーンから", self.preview_scene, "Shift+F5", "選んでいるシーンから再生します")
        menu = self.menuBar().addMenu("ヘルプ")
        add(menu, "マニュアル", lambda: open_page(MANUAL), "F1", "使い方の説明を、ブラウザで開きます")
        add(menu, "リリースノート", lambda: open_page(NOTES), None, "更新の履歴を、ブラウザで開きます")
        menu.addSeparator()
        add(menu, "このソフトウェアについて…", lambda: self.hold(AboutDialog(self).exec), None, "版と、ライセンスの文書を示します")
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
        self.themes[theme.current].setChecked(True)
        self.setStyleSheet(theme.style())
        self.preview.setStyleSheet(theme.style())
        for page in self.pages():
            self.name_tab(self.tabs.indexOf(page))
        for page in (self.flow, self.assets, self.styles, self.prefabs, self.common, *self.notices(), *self.pages()):
            page.recolor()

    def set_tips(self, on):
        """メニューと、右下のチェックボックスのどちらからも切り替える。"""
        settings.save(tips=on)
        Tips.set_enabled(on)
        self.tips_box.setChecked(on)
        self.tips_action.setChecked(on)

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
        for page in (*self.notices(), *self.pages()):
            self.drop_tab(self.tabs.indexOf(page))
        self.tabs.setCurrentIndex(0)
        for page in (self.flow, self.assets, self.styles, self.prefabs, self.common):
            page.reset()
        sounds.clean(root)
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
        self.audition.stop()
        self.work_lock.leave()
        if self.session:
            sounds.clean(self.session.root)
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
        def run(confirm=confirm):
            return self.session.edit(items, label, merge, confirm)
        return self.attempt(run, lambda: run(True))

    def attempt(self, run, confirmed=None):
        """編集を行う。confirmed は、確認が必要な影響を、人間が認めたときに行う処理。"""
        if self.session is None or self.work_lock.suspended:
            return False
        try:
            run()
        except Problems as exc:
            if confirmed and all(item.code == "CONFIRMATION_REQUIRED" for item in exc.items):
                return self.ask("確認", start.message(exc), ["続ける", "やめる"]) == 0 and self.attempt(confirmed)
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
        self.read_tables()
        self.flow.refresh()
        for page in self.pages():
            index = self.tabs.indexOf(page)
            if not page.exists:
                self.drop_tab(index)
            else:
                self.name_tab(index)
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
        for action in (self.deploy_action, self.autosave_action, self.history_action):
            action.setEnabled(project is not None)
        self.start_action.setEnabled(usable)
        self.show_playable()

    # ---- 検証と退避

    def check_problems(self):
        if self.session and not self.work_lock.suspended:
            self.problems = self.diagnose()
            self.flow.show_problems(*self.problems)
            for page in self.pages():
                page.show_problems(*self.problems)

    def diagnose(self):
        """(エラー, 警告, 抑制した警告)。"""
        return queries.diagnose(self.project)

    def suppress(self, problem):
        """警告を、理由を書いて抑制する。"""
        dialog = SuppressDialog(self, problem.message, problem.place.get("element"))
        if self.hold(dialog.exec):
            whole, reason = dialog.answer
            self.edit([library.suppress(self.project.model, problem, reason, whole)], "警告を抑制する")
        dialog.deleteLater()

    def drop_suppression(self, scene, index):
        self.edit([library.change_suppression(self.project.model, scene, index)], "警告の抑制をやめる")

    def change_reason(self, scene, index, entry):
        dialog = SuppressDialog(self, entry["code"], entry.get("element"), entry["reason"])
        if self.hold(dialog.exec):
            self.edit([library.change_suppression(self.project.model, scene, index, dialog.answer[1])], "抑制の理由を変える")
        dialog.deleteLater()

    def autosave(self):
        """退避できなくても、編集は続けられる。"""
        if self.session and not self.asking and not self.dragging():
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

    # ---- 履歴、復旧、指示書

    def show_dialog(self, make):
        self.settle_fields()
        self.audition.stop()
        dialog = make(self)
        self.hold(dialog.exec)
        dialog.deleteLater()

    def show_history(self):
        self.show_dialog(HistoryDialog)

    def show_autosaves(self):
        self.show_dialog(AutosaveDialog)

    def deploy(self):
        self.show_dialog(DeployDialog)

    def step_history(self, undo, confirm=False):
        """保存の履歴を 1 つ戻すか、やり直し、画面の内容も合わせる。"""
        warnings = []
        try:
            saving.step(self.session.root, undo, warnings, confirm=confirm)
        except (Problem, Problems, OSError) as exc:
            if not confirm and all(getattr(item, "code", "") == "CONFIRMATION_REQUIRED" for item in getattr(exc, "items", [exc])):
                return self.ask("確認", start.message(exc), ["続ける", "やめる"]) == 0 and self.step_history(undo, True)
            self.ask("できませんでした", start.message(exc), ["閉じる"])
            return False
        self.reload("前の保存に戻しました" if undo else "保存をやり直しました")
        return True

    def restore_autosave(self, token):
        """退避したデータを、保存していない変更として開く。"""
        done = self.attempt(lambda: self.session.restore(token))
        if done:
            self.inform("")
        return done

    def discard_autosave(self, token):
        if self.ask("確認", "選んだ退避を捨てます。元に戻せません。", ["捨てる", "やめる"]) != 0:
            return False
        autosaves.discard(self.session.root, token)
        return True

    def settle_stamp(self):
        """この画面が書き込んだ後に、外の変更とみなさないようにする。"""
        if not self.session.dirty and viewing.stamp(self.session.root) != self.stamp:
            self.check_outside()

    # ---- AI の作業

    def paused(self):
        """AI の作業が始まり、操作を止める。"""
        self.preview.close()
        self.audition.stop()

    def resumed(self, title):
        """AI の作業が終わり、操作できるようになった。変わったシーンだけを読み直す。"""
        self.reload(title, True)

    def dragging(self):
        """キャンバスでのドラッグの途中か。"""
        return bool(self.flow.view.drag) or any(page.dragging for page in self.pages())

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
        if self.busy() or self.dragging() or QApplication.mouseButtons() != Qt.MouseButton.NoButton:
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

    def read_tables(self):
        """テーブルを読み直す。内容が変わっていれば True。同じファイルは、読み直さない。"""
        model = self.project.model
        before, model.tables = model.tables, tables.read(self.project.root, model.project)
        return word_of(before) != word_of(model.tables)

    def check_outside(self):
        if self.session is not None and not self.work_lock.suspended and not self.busy() and self.read_tables():
            self.inform("TableMaster のデータが変わりました。新しい内容を表示しています" if not isinstance(self.project.model.tables, Problem) else f"TableMaster のデータを読めません。\n{self.project.model.tables.message}")
            self.changed()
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

    def pages(self):
        """開いている、シーンとプレハブのタブ。"""
        return [page for index in range(self.tabs.count()) if isinstance(page := self.tabs.widget(index), ScenePage)]

    def notices(self):
        """開いている、トースト、汎用ダイアログ、確認用データのタブ。"""
        return [page for index in range(self.tabs.count()) if isinstance(page := self.tabs.widget(index), (NoticePage, TrialPage))]

    def selected(self):
        """選んでいるシーン。シーンのタブを開いていれば、そのシーンとする。"""
        page = self.tabs.currentWidget()
        return page.id if isinstance(page, ScenePage) and not page.prefab else self.flow.selected()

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
        return self._open(id, False)

    def open_prefab(self, id):
        """プレハブのタブを開く。"""
        return self._open(id, True)

    def open_toast(self):
        """トーストのタブを開く。"""
        return self._open_notice(ToastPage, "4 つのスロットの、場所、見た目、動きの編集")

    def open_common_dialog(self):
        """汎用ダイアログのタブを開く。"""
        return self._open_notice(CommonDialogPage, "どのシーンからも開けるダイアログの、見た目の編集")

    def open_tests(self, id=None):
        """確認用データのタブを開く。id があれば、それを選ぶ。"""
        page = self._open_notice(TrialPage, "画面を確かめるための、テーブルの行や、処理の結果の編集")
        if id:
            page.select(id)
        return page

    def _open_notice(self, kind, tip):
        self.settle_fields()
        page = next((page for page in self.notices() if type(page) is kind), None)
        if page is None:
            page = kind(self)
            self.tabs.setTabToolTip(self.tabs.addTab(page, kind.TITLE), tip)
        self.tabs.setCurrentWidget(page)
        return page

    def _open(self, id, prefab):
        self.settle_fields()
        for page in self.pages():
            if (page.id, page.prefab) == (id, prefab):
                self.tabs.setCurrentWidget(page)
                return page
        page = ScenePage(self, id, prefab)
        index = self.tabs.addTab(page, "")
        self.name_tab(index)
        page.show_problems(*self.problems)
        self.tabs.setCurrentIndex(index)
        return page

    def name_tab(self, index):
        """シーンかプレハブのタブに、種類の印と名前を示す。ID と説明は、マウスを重ねると示す。"""
        document = self.tabs.widget(index).document
        if self.tabs.widget(index).prefab:
            tip = "\n".join(filter(None, ("プレハブ", f"ID: {document.id}", document.data["memo"])))
            self.tabs.setTabIcon(index, part_icon("Prefab"))
        else:
            tip = scene_tip(document)
            self.tabs.setTabIcon(index, kind_icon(document.kind))
        # & は、キーの指定と解釈される
        self.tabs.setTabText(index, scene_name(document).replace("&", "&&"))
        self.tabs.setTabToolTip(index, tip)

    def show_playable(self):
        """選んでいるシーンがあるときだけ、メニューから再生できる。"""
        self.scene_action.setEnabled(bool(self.project and self.selected()))

    def show_tab(self):
        """開いているタブだけを、今の内容に合わせる。"""
        page = self.tabs.currentWidget()
        if page is not self.flow and getattr(page, "exists", True):
            page.refresh()
        self.show_playable()

    def go(self, place):
        """データの場所を、編集画面で示す。"""
        file, path = place.get("file", ""), place.get("path", "")
        group, _, rest = path.partition(".")
        id = rest.partition(".")[0].partition("[")[0]
        if scene := place.get("scene"):
            if place.get("element"):
                self.open_scene(scene).locate(place["element"])
            else:
                self.select(scene)
        elif file.startswith("Prefabs/"):
            page = self.open_prefab(file.removeprefix("Prefabs/").removesuffix(".json"))
            if place.get("element"):
                page.locate(place["element"])
        elif file == "Assets.json":
            self.tabs.setCurrentWidget(self.assets)
            self.assets.select(id)
        elif file == "Styles.json":
            self.tabs.setCurrentWidget(self.styles)
            self.styles.select(*((None, id) if group == "tweenPresets" else (id,)))
        elif file.startswith("TestData/"):
            self.open_tests(file.removeprefix("TestData/").removesuffix(".json")).show_place(path)
        elif file == self.project.model.project.file:
            page = self.open_toast() if group == "toast" else self.open_common_dialog() if group == "commonDialog" else self.common
            self.tabs.setCurrentWidget(page)
            page.show_place(path)

    def later(self, run):
        """ドラッグの処理を終えてから行う。"""
        QTimer.singleShot(0, self, lambda: self.guard(run))

    def close_tab(self, index):
        if isinstance(self.tabs.widget(index), (ScenePage, NoticePage, TrialPage)):
            self.drop_tab(index)

    def drop_tab(self, index):
        page = self.tabs.widget(index)
        self.tabs.removeTab(index)
        page.deleteLater()

    # ---- プレビュー

    def play(self, id, state=None, caller=None):
        """state と caller は、始めるステートと、その遷移元。省くと、最初のステートから始める。"""
        self.settle_fields()
        self.played = self.playable()
        self.preview.open(self.project, id, state, caller)

    def playable(self):
        """再生に関わる内容の印。ノードの位置と注釈は含めない。"""
        project = self.project
        return project.shared, word_of(project.model.tables), *sorted(item for item in project.files.items() if item[0].startswith(("Scenes/", "TestData/")))

    def offer_preview(self):
        """再生に関わる内容が変わったら、再生し直すかを尋ねる。"""
        if self.preview.isVisible() and self.playable() != self.played:
            self.played = self.playable()
            self.preview.offer(self.project)

    def preview_start(self):
        if self.project and self.project.model.scenes:
            self.play(self.project.model.project.data["startScreen"] or self.selected() or next(iter(self.project.model.scenes)))

    def preview_scene(self):
        """シーン編集でステートを選んでいれば、そのステートから始める。"""
        if self.selected():
            page = self.tabs.currentWidget()
            self.play(self.selected(), *((page.named, page.caller) if isinstance(page, ScenePage) else ()))
