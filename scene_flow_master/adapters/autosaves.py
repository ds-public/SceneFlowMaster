"""自動で退避したデータ。1 世代を 1 個の ZIP にまとめ、Autosave/{識別子}.zip に置く。

ZIP には、退避した時点の JSON のすべてと、まだ保存していない素材を Files/ に、退避日時と元の照合値を Autosave.json に入れる。
保存済みの素材は大きいので複製せず、復旧するときに、制作プロジェクトにあるものを使う。
TileMapMaster の tile_map_master/adapters/autosaves.py をもとに、マップごとの退避を 1 つにまとめた。
"""

from datetime import datetime, timezone
from io import BytesIO
import json
import re
import uuid
import zipfile

from ..core.forms import encode
from ..core.problem import Problem
from .files import replace, retry, safe
from .locking import FOLDER as MANAGED

FOLDER = f"{MANAGED}/Autosave"
RECORD = "Autosave.json"
KEEP = 3


def _open(root, token):
    if not re.fullmatch("[0-9a-f]{32}", token):
        raise Problem("INVALID_ARGUMENT", f"--id には、autosaves で示される ID を指定してください。{token}", value=token)
    path = safe(root, f"{FOLDER}/{token}.zip")
    if not path.is_file():
        raise Problem("UNKNOWN_ID", f"退避したデータ {token} はありません。", value=token)
    return path


def read(root, token, contents=True):
    """退避の記録と、ファイルの内容。"""
    path = _open(root, token)
    try:
        with zipfile.ZipFile(path) as archive:
            record = json.loads(archive.read(RECORD))
            if record["type"] != "Autosave" or record["formatVersion"] != 1:
                raise ValueError("対応していない形式です")
            result = dict(id=token, createdAt=str(record["createdAt"]), baseRevision=str(record["baseRevision"]))
            files = {item.removeprefix("Files/"): archive.read(item) for item in archive.namelist()
                     if item.startswith("Files/")} if contents else None
            return result, files
    except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile) as exc:
        raise Problem("READ_FAILED", f"退避したデータ {token} を読み込めません。{exc}", file=f"{FOLDER}/{token}.zip") from exc


def listing(root, warn=lambda problem: None):
    """記録を新しい順に返す。読めないものは warn に渡す。"""
    parent, result = safe(root, FOLDER), []
    for path in sorted(parent.glob("*.zip")) if parent.is_dir() else ():
        try:
            result.append(read(root, path.stem, False)[0])
        except Problem as exc:
            warn(exc)
    return sorted(result, key=lambda item: item["createdAt"], reverse=True)


def pack(files, base_revision):
    """1 世代分の ZIP の内容。"""
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as archive:
        archive.writestr(RECORD, encode(dict(type="Autosave", formatVersion=1, createdAt=datetime.now(timezone.utc).isoformat(),
                                             baseRevision=base_revision)))
        for file, data in sorted(files.items()):
            archive.writestr(f"Files/{file}", data)
    return buffer.getvalue()


def put(root, raw):
    """新しい世代を加え、古い世代を除く。編集権を取得してから呼ぶ。"""
    token = uuid.uuid4().hex
    path = safe(root, f"{FOLDER}/{token}.zip")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        # 強制終了で残った一時ファイルを片付ける
        for old in path.parent.glob(".*.tmp"):
            old.unlink(missing_ok=True)
        replace(path, raw)
        for item in listing(root)[KEEP:]:
            discard(root, item["id"])
    except OSError as exc:
        raise Problem("WRITE_FAILED", f"退避したデータを書き込めません。{exc.strerror}") from exc
    return token


def discard(root, token):
    path = _open(root, token)
    try:
        retry(lambda: path.unlink(missing_ok=True))
    except OSError as exc:
        raise Problem("WRITE_FAILED", f"退避したデータ {token} を削除できません。{exc.strerror}") from exc
