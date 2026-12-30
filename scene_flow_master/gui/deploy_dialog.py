"""指示書の出力。documents/05-GuiSpecification.md 第 10 章。"""

import threading
from time import monotonic

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QProgressBar, QPushButton, QVBoxLayout

from ..adapters import runtime
from ..application import deploying, library
from ..core import progress
from ..core.problem import Problem, Problems
from .fields import Check
from .flow_inspector import button, line
from .start import filer, message
from .tips import Dialog
from .widgets import plain


class Job:
    """画面を止めずに、別のスレッドで行う処理。"""

    def __init__(self, run):
        self.task, self.result, self.problem = progress.Task(), None, None

        def body():
            try:
                with progress.running(self.task):
                    self.result = run()
            except Exception as exc:
                self.problem = exc
        self.thread = threading.Thread(target=body, daemon=True)
        self.thread.start()

    @property
    def done(self):
        return not self.thread.is_alive()


class DeployDialog(Dialog):
    def __init__(self, host):
        super().__init__(host)
        self.host, self.job, self.started = host, None, 0
        self.setWindowTitle("指示書を出力")
        self.setMinimumWidth(560)
        column = QVBoxLayout(self)
        self.state = plain()
        column.addWidget(self.state)
        self.verify = Check("画像を描き比べて確かめる", False, lambda _: True, "出力した指示書だけから描いた画像が、制作データから描いた画像と一致するかを確かめます。時間は長くなります")
        column.addWidget(self.verify)
        self.bar = QProgressBar(maximum=0, textVisible=False, toolTip="出力の途中です")
        self.bar.hide()
        column.addWidget(self.bar)
        self.notice = plain()
        column.addWidget(self.notice)
        self.run_button = button("出力する", "指示書を Output フォルダに書き出します。前の指示書は置き換えます", self.begin)
        self.cancel_button = button("中止", "出力をやめます。前の指示書は変わりません", self.cancel)
        self.cancel_button.hide()
        self.folder_button = button("フォルダを開く", f"出力した指示書のフォルダを、{filer()}で開きます", self.reveal)
        self.close_button = QPushButton("閉じる")
        self.close_button.clicked.connect(self.reject)
        for made in (self.run_button, self.cancel_button, self.folder_button, self.close_button):
            made.setAutoDefault(False)
        column.addWidget(line(self.run_button, self.cancel_button, self.folder_button, self.close_button))
        self.timer = QTimer(self, interval=50)
        self.timer.timeout.connect(self.look)
        self.show_state()

    @property
    def root(self):
        return self.host.session.root

    def show_state(self):
        """今の指示書と、制作データの状態。"""
        session, model = self.host.session, self.host.project.model
        errors, warnings, _ = self.host.diagnose()
        found = runtime.status(session.project)
        used = library.used(model)
        waiting = [id for id, item in sorted(model.assets.data["assets"].items()) if item["provisional"] and ("asset", id) in used]
        lines = [f"出力先: {self.root / runtime.FOLDER}",
                 "今の指示書: " + ("まだありません" if not found["exists"] else "最新です" if found["upToDate"] else "制作データより古い内容です"),
                 f"検証: エラー {len(errors)} 件、警告 {len(warnings)} 件", f"使っている仮の素材: {'、'.join(waiting) if waiting else 'なし'}"]
        if session.dirty:
            lines.append("保存していない変更があります。保存してから出力します。")
        self.state.setText("\n".join(lines))
        self.run_button.setText("保存して出力する" if session.dirty else "出力する")
        self.run_button.setEnabled(not errors)
        self.folder_button.setEnabled(found["exists"])
        if errors:
            self.notice.setText("エラーが残っているため、出力できません。画面の下の「検証」で確かめてください。\n" + "\n".join(f"・{item.message}" for item in errors[:5]))

    def begin(self):
        try:
            if not self.host.save():
                return
        except (Problem, Problems, OSError) as exc:
            self.notice.setText(f"保存できませんでした。\n{message(exc)}")
            return
        self.start(False)

    def start(self, confirm):
        root, verify, self.warnings = self.root, self.verify.isChecked(), []
        self.job, self.started = Job(lambda: deploying.deploy(root, self.warnings, verify, confirm=confirm)), monotonic()
        self.show_running(True)
        self.look()
        self.timer.start()

    def show_running(self, on):
        self.bar.setVisible(on)
        self.cancel_button.setVisible(on)
        self.cancel_button.setEnabled(on)
        for widget in (self.run_button, self.close_button, self.folder_button, self.verify):
            widget.setEnabled(not on)

    def look(self):
        if not self.job.done:
            self.notice.setText(f"出力しています… {monotonic() - self.started:.0f} 秒")
            return
        self.timer.stop()
        job, self.job = self.job, None
        self.show_running(False)
        self.host.settle_stamp()
        self.show_state()
        if job.problem is None:
            self.show_result(job.result)
        elif isinstance(job.problem, (Problem, Problems, OSError)):
            self.failed(job.problem)
        else:
            self.notice.setText(f"出力できませんでした。\n{type(job.problem).__name__}: {job.problem}")

    def failed(self, exc):
        if getattr(exc, "code", "") == "CONFIRMATION_REQUIRED":
            files = exc.place["value"]
            shown = "\n".join(files[:12]) + (f"\nほか {len(files) - 12} 件" if len(files) > 12 else "")
            if self.host.ask("置き換えの確認", f"出力先に、前回の出力にないファイルか、変えられたファイルが {len(files)} 件あります。\n置き換えるか、削除してもよいですか？",
                             ["置き換える", "やめる"], shown) == 0:
                self.start(True)
            else:
                self.notice.setText("出力をやめました。前の指示書は変わっていません。")
            return
        self.notice.setText("中止しました。前の指示書は変わっていません。" if getattr(exc, "code", "") == "CANCELLED" else f"出力できませんでした。\n{message(exc)}")

    def show_result(self, found):
        changed = sum(len(found[key]) for key in ("createdFiles", "modifiedFiles", "deletedFiles"))
        words = [f"出力しました。{found['fileCount']} ファイルのうち、変わったのは {changed} 件です。" if changed else f"前回と同じ内容でした（{found['fileCount']} ファイル）。"]
        if "comparedImages" in found:
            words.append(f"{found['comparedImages']} 枚の画像を描き比べ、すべて一致しました。")
        self.notice.setText("\n".join(words))

    def cancel(self):
        if self.job:
            self.job.task.cancel()
            self.cancel_button.setEnabled(False)

    def reveal(self):
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.root / runtime.FOLDER))):
            self.notice.setText("フォルダを開けません。")

    def reject(self):
        """出力の途中では閉じない。"""
        if self.job is None:
            super().reject()
