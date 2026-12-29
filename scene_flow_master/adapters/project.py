"""プロジェクトの探索と、制作データの読み込み。"""

import hashlib
import os
from pathlib import Path

from ..core import structure
from ..core.ids import check_id
from ..core.model import SCENE_KINDS, Document, Model
from ..core.problem import Problem, Problems
from . import json_io

SUFFIX = ".sfm.json"
VARIABLE = "SCENEFLOWMASTER_PROJECT"
FOLDERS = {f"Scenes/{kind}s": kind for kind in SCENE_KINDS} | {"Components": "Component"}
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


class Project:
    """読み込んだ制作データ。形式の誤りがあれば、すべてをまとめて Problems とする。"""

    def __init__(self, root):
        self.root = Path(root)
        self.problems, self.unknown, self._digests, self._raw = [], [], [], {}
        schemas = {kind: json_io.schema(kind) for kind in ("SceneFlowProject", *SCENE_KINDS, "Component", *SHARED.values())}
        self.model = Model(self._read(project_file(root), "SceneFlowProject"), schemas=schemas)
        for name, kind in SHARED.items():
            document = self._read(name, kind, missing=dict(type=kind, formatVersion=1))
            setattr(self.model, dict(StyleList="styles", AssetList="assets", FlowView="view")[kind], document)
        for folder, kind in FOLDERS.items():
            self._folder(folder, kind)
        if self.problems:
            raise Problems(self.problems)
        self._unused_files()
        self.revision = hashlib.sha256("\n".join(sorted(self._digests)).encode()).hexdigest()

    def _read(self, file, kind, id=None, missing=None):
        """検査を通った文書。問題があれば記録して None を返す。"""
        try:
            raw = (self.root / file).read_bytes()
        except FileNotFoundError:
            if missing is None:
                raise
            data = missing
        except OSError as exc:
            self.problems.append(Problem("READ_FAILED", f"{file} を読み込めません。{exc.strerror}", file=file))
            return None
        else:
            self._digests.append(f"{file} {hashlib.sha256(raw).hexdigest()}")
            place = dict(scene=id) if kind in SCENE_KINDS else {}
            data = json_io.load(raw, kind, self.problems.append, file=file, **place)
            if data is None:
                return None
        self._raw[file] = json_io.canonical(kind, data)
        document = Document(kind, file, json_io.filled(kind, data), id)
        self.problems += structure.check(document)
        return document

    def _folder(self, folder, kind):
        target = self.model.components if kind == "Component" else self.model.scenes
        place = self.root / folder
        for path in sorted(place.iterdir()) if place.is_dir() else ():
            file = f"{folder}/{path.name}"
            if not path.is_file() or path.suffix != ".json":
                self.unknown.append(file + "/" * path.is_dir())
                continue
            try:
                check_id(path.stem, file=file)
            except Problem as exc:
                self.problems.append(exc)
                continue
            if path.stem.casefold() in {name.casefold() for name in target}:
                self.problems.append(Problem("DUPLICATE_ID", f"シーンの ID {path.stem} が重複しています。", file=file, value=path.stem))
                continue
            if document := self._read(file, kind, path.stem):
                target[path.stem] = document

    def _unused_files(self):
        """読まなかった JSON と、登録していない素材を探す。素材の内容も照合値に含める。"""
        used = {self.model.project.file, *SHARED}
        self.unknown += [path.name for path in sorted(self.root.glob("*.json")) if path.name not in used]
        if (scenes := self.root / "Scenes").is_dir():
            self.unknown += [f"Scenes/{path.name}" + "/" * path.is_dir() for path in sorted(scenes.iterdir())
                             if f"Scenes/{path.name}" not in FOLDERS]
        known = {item[key] for item in self.model.assets.data["assets"].values() for key in ("path", "license") if item.get(key)}
        for path in sorted((self.root / "Assets").rglob("*")):
            file = path.relative_to(self.root).as_posix()
            if path.is_file():
                if file in known:
                    self._digests.append(f"{file} {hashlib.sha256(path.read_bytes()).hexdigest()}")
                else:
                    self.unknown.append(file)

    def saved(self, document):
        """保存する形の内容。既定値と同じ項目を省く。"""
        return self._raw[document.file]
