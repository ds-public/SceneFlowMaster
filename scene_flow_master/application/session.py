"""画面での編集の状態。元に戻す、編集権、保存、自動の退避を受け持つ。

手順の参考: TileMapMaster tile_map_master/application/session.py
コミット: 9c6f68b
変更点: 編集の単位を、プロジェクトの全体とした。変えていない文書は前後で共有するので、履歴には全体をそのまま残す。
"""

from ..adapters import autosaves
from ..adapters.locking import access
from ..adapters.project import Project
from ..core.forms import encode
from ..core.problem import Problem, Problems
from . import importing, operations, queries, recovering
from .editing import Edit
from .saving import store, writing

LIMIT = 100


def differences(before, after):
    """before から after にするために、書き込む内容。"""
    return {file: after.bytes(file) if file in after.files else None for file in sorted(before.files.keys() | after.files.keys())
            if before.files.get(file) != after.files.get(file)}


class Session:
    """開いているプロジェクト。編集権は、未保存の変更がある間だけ持つ。"""

    def __init__(self, project):
        # saved は、ファイルにある内容。project は、編集中の内容
        self.saved = self.project = project
        self.undo_stack, self.redo_stack = [], []
        self._lock = self._merge = None
        # この画面が退避したデータと、退避したときの内容
        self.kept, self.kept_revision = None, None

    @property
    def root(self):
        return self.saved.root

    @property
    def dirty(self):
        return self.project.revision != self.saved.revision

    @property
    def holding(self):
        return self._lock is not None

    # ---- 編集権

    def acquire(self):
        """編集権を取る。読み込んだ後にファイルが変わっていれば EXTERNAL_MODIFICATION。"""
        if self.holding:
            return
        lock = writing(self.root, "GUI")
        lock.__enter__()
        try:
            with access(self.root):
                moved = Project(self.root, base=self.saved).revision != self.saved.revision
            if moved:
                raise Problem("EXTERNAL_MODIFICATION", "ほかのソフトウェアが、制作データを変えています。読み直してから、もう一度操作してください。")
        except BaseException:
            lock.__exit__(None, None, None)
            raise
        self._lock = lock

    def release(self):
        lock, self._lock = self._lock, None
        if lock:
            lock.__exit__(None, None, None)

    def settle(self):
        """未保存の変更がなければ、編集権を手放し、退避したデータを片付ける。"""
        if not self.dirty and self.holding:
            self._forget()
            self.release()

    # ---- 編集

    def edit(self, items, label, merge=None, confirm=False):
        """操作列を 1 つの操作として加える。変わったかどうかを返す。

        merge が直前の編集と同じなら、1 つの操作にまとめる。確認が必要な影響は、confirm がなければ Problems とする。
        """
        # CLI と同じ検査を通し、同じ結果になるようにする
        known = operations.read(encode(dict(type="Operations", formatVersion=1, operations=items)))
        return self.alter(lambda edit: operations.apply(edit, known), label, merge, confirm)

    def bring(self, groups, label, confirm=False):
        """素材を取り込む。groups は、importing.add に渡す (内容, 種類, 設定, ライセンスの文書) の一覧。保存するまで、ファイルは置かない。"""
        def run(edit):
            for group in groups:
                importing.add(edit, *group)
        return self.alter(run, label, None, confirm)

    def alter(self, action, label, merge=None, confirm=False):
        edit = Edit(self.project, fixed=True)
        action(edit)
        changes, new = edit.finish()
        if edit.confirmations and not confirm:
            raise Problems(edit.confirmations)
        if not changes:
            return False
        self.put(new, label, merge)
        return True

    def put(self, project, label, merge=None):
        """編集した内容に替え、元に戻せるようにする。"""
        self.acquire()
        if merge is None or merge != self._merge or not self.undo_stack:
            self.undo_stack.append((label, self.project))
            del self.undo_stack[:-LIMIT]
        self.project, self._merge = project, merge
        self.redo_stack.clear()
        self.settle()

    def _step(self, source, target):
        self.acquire()
        label, project = source.pop()
        target.append((label, self.project))
        self.project, self._merge = project, None
        self.settle()
        return label

    def undo(self):
        return self._step(self.undo_stack, self.redo_stack) if self.undo_stack else None

    def redo(self):
        return self._step(self.redo_stack, self.undo_stack) if self.redo_stack else None

    # ---- 保存

    def save(self, warnings, overwrite=False):
        """未保存の変更を、1 つの保存単位として保存する。外で変わっていれば EXTERNAL_MODIFICATION。

        overwrite なら、編集したファイルだけを上書きし、ほかのファイルは外で変わった内容に従う。
        """
        if not self.dirty:
            return False
        self.acquire()
        base, new = self.saved, self.project
        if overwrite:
            changes = differences(base, new)
            with access(self.root):
                base = Project(self.root)
                new = Project(self.root, changes, base)
        changes = differences(base, new)
        labels = list(dict.fromkeys(self._labels()))
        if changes:
            store(base, changes, new.revision, dict(command="gui", message="、".join(labels)[:200]), warnings, owner="GUI")
        self.saved = self.project = new
        self._merge = None
        if overwrite:
            # 前の内容には、外で変わった分が入っていない
            self.undo_stack.clear()
            self.redo_stack.clear()
        self.settle()
        return True

    def _labels(self):
        """前に保存してからの操作の名前。元に戻して、保存した内容より前にした場合は、その操作を示す。"""
        for index in range(len(self.undo_stack) - 1, -1, -1):
            if self.undo_stack[index][1].revision == self.saved.revision:
                return [label for label, _ in self.undo_stack[index:]]
        for index in range(len(self.redo_stack) - 1, -1, -1):
            if self.redo_stack[index][1].revision == self.saved.revision:
                return [f"元に戻す: {label}" for label, _ in self.redo_stack[index:]]
        return [label for label, _ in self.undo_stack]

    def discard(self):
        """未保存の変更を捨てる。"""
        self.reset(self.saved)

    def reset(self, project):
        """読み直した内容に替える。元に戻す操作で、外の変更を消さないように、履歴は捨てる。"""
        self.saved = self.project = project
        self.undo_stack.clear()
        self.redo_stack.clear()
        self._merge = None
        self.settle()

    def close(self):
        self.discard()

    # ---- 自動の退避

    def autosave(self):
        """前に退避してから変わっていれば、退避する。退避したかどうかを返す。"""
        if not self.dirty or not self.holding or self.kept_revision == self.project.revision:
            return False
        before = self.kept
        self.kept, self.kept_revision = recovering.put(self.project, self.saved.revision), self.project.revision
        self._drop(before)
        return True

    def _forget(self):
        kept, self.kept, self.kept_revision = self.kept, None, None
        self._drop(kept)

    def _drop(self, token):
        try:
            if token:
                autosaves.discard(self.root, token)
        except Problem:
            pass  # 片付けられなくても、次に開いたときに捨てられる

    def restore(self, token):
        """退避したデータを、未保存の変更として読み込む。保存するまで、ファイルは変えない。"""
        new = recovering.restored(self.saved, token)
        self.put(new, "退避したデータの復旧")
        if self.dirty:
            # 保存するか、元に戻すまで残す
            self.kept, self.kept_revision = token, new.revision
        else:
            autosaves.discard(self.root, token)

    # ---- 検証

    def validate(self):
        """(エラー, 警告, 件数)。"""
        return queries.validate(self.project)
