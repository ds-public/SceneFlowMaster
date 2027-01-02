"""プロジェクトの探索と、制作データの読み込み。"""

import hashlib
import os
from pathlib import Path

from ..core import structure
from ..core.ids import check_id
from ..core.model import SCENE_KINDS, Document, Model
from ..core.problem import Problem, Problems
from . import json_io, tables
from .files import content, digest

SUFFIX = ".sfm.json"
VARIABLE = "SCENEFLOWMASTER_PROJECT"
FOLDERS = {f"Scenes/{kind}s": kind for kind in SCENE_KINDS} | {"Prefabs": "Prefab", "TestData": "TestData"}
# トーストがシーンだったときのフォルダ
OLD_TOASTS = "Scenes/Toasts"
# なければ、空のものとして扱う文書
SHARED = {"Styles.json": "StyleList", "Assets.json": "AssetList", "FlowView.json": "FlowView"}


def project_file(root):
    """管理ファイルの名前。フォルダの名前を変えても、1 つだけなら使う。なければ None。"""
    root = Path(root)
    found = sorted(path.name for path in root.glob("*" + SUFFIX) if path.is_file())
    same = [name for name in found if name.casefold() == (root.name + SUFFIX).casefold()]
    if same or len(found) == 1:
        return (same or found)[0]
    if found:
        raise Problem("INVALID_ARGUMENT", f"管理ファイルが複数あります。{root.name + SUFFIX} だけを残してください。", value=found)
    return None


def find_project(explicit=None):
    """明示した場所、環境変数、現在のフォルダから上への順で探す。"""
    if named := explicit or os.environ.get(VARIABLE):
        root = Path(named).resolve()
        if root.is_file() and root.name.endswith(SUFFIX):
            root = root.parent
        if not project_file(root):
            raise Problem("INVALID_ARGUMENT", f"{named} は、プロジェクトではありません。", value=str(named))
        return root
    here = Path.cwd()
    for folder in (here, *here.parents):
        if project_file(folder):
            return folder
    raise Problem("INVALID_ARGUMENT", "プロジェクトが見つかりません。--project で指定してください。")


def revision(files):
    """照合値。files は、制作ファイルのパスと、内容のハッシュの表。"""
    return hashlib.sha256("\n".join(sorted(f"{file} {value}" for file, value in files.items())).encode()).hexdigest()


class Project:
    """読み込んだ制作データ。形式の誤りがあれば、すべてをまとめて Problems とする。

    changes は、まだ書き込んでいない変更（パスと内容。削除は None）で、ファイルより優先する。
    base は、変更前に読み込んだもの。内容が同じ文書は、検査し直さずに使う。
    fixed なら、変更していないファイルを読まずに、base の内容をそのまま使う。画面での編集中に、ほかのソフトウェアが
    変えた内容が混ざらないようにする。
    """

    def __init__(self, root, changes=None, base=None, fixed=False):
        self.root = Path(root)
        self.changes, self.base, self.fixed = changes or {}, base, fixed
        self.problems, self.unknown, self.files, self._raw, self._documents, self._text = [], [], {}, {}, {}, {}
        schemas = {kind: json_io.schema(kind) for kind in ("SceneFlowProject", *SCENE_KINDS, "Prefab", "TestData", *SHARED.values())}
        self.model = Model(self._read(project_file(root), "SceneFlowProject"), schemas=schemas)
        for name, kind in SHARED.items():
            document = self._read(name, kind, missing=dict(type=kind, formatVersion=1))
            setattr(self.model, dict(StyleList="styles", AssetList="assets", FlowView="view")[kind], document)
        for folder, kind in FOLDERS.items():
            self._folder(folder, kind)
        if not fixed and any((self.root / OLD_TOASTS).glob("*.json")):
            self.problems.append(Problem("UNSUPPORTED_VERSION", f"{OLD_TOASTS} は使えなくなりました。トーストは、共通設定の toast のスロットと、ShowToast の文で"
                                         "作り直してから、このフォルダを削除してください。", file=OLD_TOASTS))
        if self.problems:
            raise Problems(self.problems)
        self.model.tables = tables.read(self.root, self.model.project)
        self._unused_files()
        self.revision = revision(self.files)
        # シーンのほかがすべて同じなら、変更前に作った素材と、シーンごとの結果を引き継ぐ。フロー編集の配置は、見た目に関わらない
        self.shared = revision({file: value for file, value in self.files.items() if not file.startswith("Scenes/") and file != "FlowView.json"})
        same = base is not None and base.shared == self.shared
        self.painter, self.looked = (base.painter, base.looked) if same else (None, {})
        self.base = None

    def bytes(self, file):
        """変更を反映した内容。なければ None。"""
        if file in self.changes:
            return self.changes[file]
        return self._text[file] if file in self._text else content(self.root / file)

    def _kept(self, file):
        """読み直さずに、base の内容を使うか。"""
        return self.fixed and self.changes.get(file, KeyError) is self.base.changes.get(file, KeyError)

    def _names(self, folder):
        """フォルダの直下の (名前, ファイルかどうか) を、名前の順に返す。"""
        if self.fixed:
            found = {name: True for file in self.base._documents if file.rpartition("/")[0] == folder and (name := file.rpartition("/")[2])}
        else:
            place = self.root / folder
            found = {path.name: path.is_file() for path in place.iterdir()} if place.is_dir() else {}
        for file, data in self.changes.items():
            parent, _, name = file.rpartition("/")
            if parent == folder:
                found.pop(name, None)
                if data is not None:
                    found[name] = True
        return sorted(found.items())

    def _read(self, file, kind, id=None, missing=None):
        """検査を通った文書。問題があれば記録して None を返す。"""
        if self._kept(file) and file in self.base._documents:
            for table, old in ((self._raw, self.base._raw), (self._documents, self.base._documents), (self._text, self.base._text),
                               (self.files, self.base.files)):
                if file in old:
                    table[file] = old[file]
            return self._documents[file]
        try:
            raw = self.bytes(file)
        except OSError as exc:
            self.problems.append(Problem("READ_FAILED", f"{file} を読み込めません。{exc.strerror}", file=file))
            return None
        if raw is None:
            data = missing
        else:
            self.files[file], self._text[file] = digest(raw), raw
            if self.base and self.base.files.get(file) == self.files[file]:
                self._raw[file], self._documents[file] = self.base._raw[file], self.base._documents[file]
                return self._documents[file]
            place = dict(scene=id) if kind in SCENE_KINDS else {}
            data = json_io.load(raw, kind, self.problems.append, file=file, **place)
            if data is None:
                return None
        self._raw[file] = json_io.canonical(kind, data)
        self._documents[file] = document = Document(kind, file, json_io.filled(kind, data), id)
        self.problems += structure.check(document)
        return document

    def _folder(self, folder, kind):
        target = dict(Prefab=self.model.prefabs, TestData=self.model.tests).get(kind, self.model.scenes)
        for name, is_file in self._names(folder):
            file, stem = f"{folder}/{name}", name.removesuffix(".json")
            if not is_file or stem == name:
                self.unknown.append(file + "/" * (not is_file))
                continue
            try:
                check_id(stem, file=file)
            except Problem as exc:
                self.problems.append(exc)
                continue
            if stem.casefold() in {name.casefold() for name in target}:
                self.problems.append(Problem("DUPLICATE_ID", f"{folder}/ の ID {stem} が重複しています。", file=file, value=stem))
                continue
            if document := self._read(file, kind, stem):
                target[stem] = document

    def _unused_files(self):
        """読まなかった JSON と、登録していない素材を探す。素材の内容も照合値に含める。"""
        used = {self.model.project.file, *SHARED}
        if self.fixed:
            self._fixed_files()
            return
        self.unknown += [path.name for path in sorted(self.root.glob("*.json")) if path.name not in used]
        if (scenes := self.root / "Scenes").is_dir():
            self.unknown += [f"Scenes/{path.name}" + "/" * path.is_dir() for path in sorted(scenes.iterdir())
                             if f"Scenes/{path.name}" not in FOLDERS]
        known = asset_paths(self.model.assets.data)
        for file in sorted(known):
            try:
                raw = self.bytes(file)
            except OSError:
                continue  # 読めないことは、素材の検証で示す
            if raw is not None:
                self.files[file] = digest(raw)
        for path in sorted((self.root / "Assets").rglob("*")):
            file = path.relative_to(self.root).as_posix()
            if path.is_file() and file not in known and self.changes.get(file, b"") is not None:
                self.unknown.append(file)

    def _fixed_files(self):
        """編集中の、素材の照合値と、使わないファイルの一覧。"""
        known, before = asset_paths(self.model.assets.data), asset_paths(self.base.model.assets.data)
        for file in sorted(known):
            if self._kept(file) and file in before:
                if file in self.base.files:
                    self.files[file] = self.base.files[file]
            elif (raw := self.bytes(file)) is not None:
                self.files[file] = digest(raw)
        self.unknown = sorted({*self.base.unknown, *(before & self.base.files.keys())} - known)

    @property
    def source(self):
        """指示書の新旧を調べる照合値。プロジェクトの外にあるテーブルの内容も含める。"""
        found = getattr(self.model.tables, "files", {})
        return revision({"": self.revision} | {name: digest(raw) for name, raw in found.items()}) if found else self.revision

    def edited(self, changes):
        """この内容に、さらに変更を加えたもの。ファイルは読まない。"""
        return Project(self.root, self.changes | changes, self, True)

    def saved(self, document):
        """保存する形の内容。既定値と同じ項目を省く。"""
        return self._raw[document.file]


def asset_paths(data):
    """素材の一覧が使うファイル。"""
    return {item[key] for item in data.get("assets", {}).values() for key in ("path", "license") if item.get(key)}
