"""画面でプロジェクトを開き、外での変更に合わせる手順。"""

import os
from pathlib import Path

from ..adapters import transactions, work
from ..adapters.locking import FOLDER as MANAGED, access, editing
from ..adapters.project import Project
from ..core.forms import encode
from ..core.structure import starts
from . import saving


def open_project(root):
    """読み込む。前回の保存が途中で止まっていれば、先に復旧する。"""
    root = Path(root)
    with access(root):
        broken = transactions.pending(root)
    if broken:
        with saving.writing(root, "GUI"):
            pass
    return saving.load(root)


def create_project(path, mode, size, minimum=None, name=""):
    """新しいプロジェクトを作り、空の Title を、開始スクリーンにする。"""
    root = Path(saving.create_project(path, mode, size, minimum, name)["project"])
    items = [dict(op="CreateScene", kind="Screen", id="Title", values=dict(name="タイトル")),
             dict(op="SetProject", values=dict(startScreen="Title"))]
    saving.apply(root, encode(dict(type="Operations", formatVersion=1, operations=items)), [])
    return root


def reclaim(root, current, state):
    """画面が AI から操作を取り戻す。AI が書き込み中なら SESSION_LOCKED。state は、作業状態を変える場合の値。"""
    with editing(root, "GUI"):
        if transactions.leftover(root):
            with access(root, write=True):
                transactions.recover(root)
        if state:
            work.answer(root, current, state)


def stamp(root):
    """制作ファイルの更新の印。中身を読まずに、変わったかもしれないことを知る。"""
    found = {}
    for folder, names, files in os.walk(root):
        if Path(folder) == Path(root):
            names[:] = [name for name in names if name not in (MANAGED, "Output", ".git")]
        for name in files:
            path = os.path.join(folder, name)
            try:
                info = os.stat(path)
            except OSError:
                continue
            found[path] = info.st_mtime_ns, info.st_size
    return found


def reload(project):
    """(読み直したもの, 変わったシーンの ID, ほかに変わったファイル)。変わっていなければ None。"""
    with saving.reading(project.root):
        new = Project(project.root, base=project)
    if new.revision == project.revision:
        return None
    changed = [file for file in {**project.files, **new.files} if project.files.get(file) != new.files.get(file)]
    scenes = sorted(Path(file).stem for file in changed if file.startswith("Scenes/"))
    return new, scenes, sorted(file for file in changed if not file.startswith("Scenes/"))


def events(model):
    """RuntimeEvent の {名前: 説明}。"""
    found = {}
    for document in model.scenes.values():
        for _, _, trigger, _ in starts(document):
            if trigger["event"] == "RuntimeEvent":
                found[trigger["name"]] = found.get(trigger["name"]) or trigger["memo"]
    return dict(sorted(found.items()))


def calls(model):
    """RuntimeCall の {名前: 説明}。"""
    found = {}

    def walk(value):
        if isinstance(value, dict):
            if value.get("action") == "RuntimeCall":
                found[value["name"]] = found.get(value["name"]) or value["memo"]
            for item in value.values():
                walk(item)
        elif isinstance(value, (list, tuple)):
            for item in value:
                walk(item)
    for document in model.scenes.values():
        walk(document.data)
    return found
