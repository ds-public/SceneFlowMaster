"""出力した指示書の読み込み。ランタイムと同じく、Output/ の中身だけを使う。

TileMapMaster の tile_map_master/adapters/runtime.py をもとにした。
"""

import json

from ..core.model import SCENE_KINDS, Document, Model
from ..core.problem import Problem, Problems
from . import json_io, tables
from .files import content, digest, is_link, safe
from .locking import FOLDER as MANAGED

FOLDER = "Output"
RECORD = f"{MANAGED}/Deploy.json"
# 出力の形式の版。変えると、以前の形式の出力を「古い」とみなす
VERSION = 6
SHARED = dict(project=("Project.json", "SceneFlowProject"), styles=("Styles.json", "StyleList"), assets=("Assets.json", "AssetList"))
FOLDERS = {f"Scenes/{kind}s": kind for kind in SCENE_KINDS} | {"Prefabs": "Prefab"}
FLOW = "Flow.json"
TABLES = "Tables/"


def kind_of(kind):
    """制作データの種類に対応する、指示書の type。"""
    return "RuntimeProject" if kind == "SceneFlowProject" else f"Runtime{kind}"


def files(root):
    """出力先にある全ファイルの、相対パスと内容。"""
    place, found = safe(root, FOLDER), {}
    for path in sorted(place.rglob("*")) if place.is_dir() else ():
        if path.is_file() and not is_link(path):
            file = path.relative_to(place).as_posix()
            try:
                found[file] = path.read_bytes()
            except OSError as exc:
                raise Problem("READ_FAILED", f"{FOLDER}/{file} を読み込めません。{exc.strerror}", file=f"{FOLDER}/{file}") from exc
    return found


def hashes(found):
    return {file: digest(data) for file, data in sorted(found.items())}


def record(root):
    """前回の出力の記録。ないか、読めなければ空とし、出力先のファイルを、管理していないものとして扱う。"""
    try:
        data = json.loads(content(safe(root, RECORD)) or b"{}")
        if data["type"] == "DeployRecord" and data["formatVersion"] == 1 and isinstance(data["files"], dict):
            return dict(source=data["source"], output=data["output"], files=data["files"])
    except (ValueError, KeyError, TypeError, OSError):
        pass
    return dict(source=None, output=None, files={})


def status(project):
    """指示書の有無と、制作データの今の内容から、今の形式で作られたものか。"""
    known, exists = record(project.root), (project.root / FOLDER / "Project.json").is_file()
    return dict(exists=exists, upToDate=exists and known["source"] == project.source and known["output"] == VERSION)


class Output:
    """読み込んだ指示書。描画の処理には、制作プロジェクトの代わりに渡せる。形式の誤りは Problems とする。"""

    def __init__(self, found):
        self.found, self.painter, self.problems = found, None, []
        schemas = {kind: json_io.schema(kind) for kind in ("SceneFlowProject", "StyleList", "AssetList", "Prefab", *SCENE_KINDS)}
        shared = {name: self._read(file, kind) for name, (file, kind) in SHARED.items()}
        self.flow = self._load(FLOW, "RuntimeSceneFlow")
        self.model = Model(**shared, schemas=schemas)
        for file in sorted(found):
            folder, _, name = file.rpartition("/")
            if folder in FOLDERS:
                kind, id = FOLDERS[folder], name.removesuffix(".json")
                (self.model.prefabs if kind == "Prefab" else self.model.scenes)[id] = self._read(file, kind, id)
        if self.problems:
            raise Problems(self.problems)
        self.model.tables = tables.parsed({file.removeprefix(TABLES): data for file, data in found.items() if file.startswith(TABLES)})
        for item in self.model.assets.data["assets"].values():
            for path in (item["path"], item.get("license")):
                if path and path not in found:
                    self.problems.append(Problem("MISSING_FILE", "指示書に、素材のファイルがありません。", file=f"{FOLDER}/{path}"))
        if self.problems:
            raise Problems(self.problems)

    def _load(self, file, kind):
        if file not in self.found:
            self.problems.append(Problem("MISSING_FILE", "指示書に、必要なファイルがありません。", file=f"{FOLDER}/{file}"))
            return None
        return json_io.load(self.found[file], kind, self.problems.append, file=f"{FOLDER}/{file}")

    def _read(self, file, kind, id=None):
        data = self._load(file, kind_of(kind))
        # 省いた制作用の項目だけは、描画の処理が使う形に合わせて補う
        return data and Document(kind, file, json_io.filled(kind, data | dict(type=kind)), id)

    def bytes(self, file):
        return self.found.get(file)
