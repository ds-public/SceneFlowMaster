"""音を鳴らすときに渡すファイル。まだ保存していない素材は、作業用のフォルダに書き出す。"""

from contextlib import suppress

from ..core.problem import Problem
from .files import digest, safe
from .locking import FOLDER as MANAGED

FOLDER = f"{MANAGED}/Sounds"


def place(project, path):
    """素材のファイルの、実際の場所。path は Assets/ からの相対パス。書き出せなければ、元の場所とする。"""
    raw = project.changes.get(path)
    if raw is None:
        return str(project.root / path)
    try:
        folder = safe(project.root, FOLDER)
        file = folder / f"{digest(raw)[:24]}{path[path.rindex('.'):].lower()}"
        if not file.is_file():
            folder.mkdir(parents=True, exist_ok=True)
            file.write_bytes(raw)
        return str(file)
    except (OSError, Problem):
        return str(project.root / path)


def clean(root):
    """書き出したファイルを消す。鳴らしている間で消せないものは、次の機会に消す。"""
    with suppress(OSError, Problem):
        folder = safe(root, FOLDER)
        for file in folder.iterdir() if folder.is_dir() else ():
            with suppress(OSError):
                file.unlink()
        folder.rmdir() if folder.is_dir() and not any(folder.iterdir()) else None
