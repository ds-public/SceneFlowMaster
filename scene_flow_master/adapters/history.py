"""保存の履歴。保存ごとの変更前と変更後の内容を、プロジェクト全体で 1 列に残す。

- Index.json  世代の一覧と、現在の位置。保存と同じ保存単位で更新する。
- {識別子}/   反映を終えた復旧記録のフォルダ。形式は transactions.py と同じ。

Index.json にない世代のフォルダは不要なもので、次の保存で片付ける。
TileMapMaster の tile_map_master/adapters/history.py をもとに、マップごとの履歴を 1 つにまとめた。
"""

import json
import shutil

from ..core.forms import encode
from ..core.problem import Problem
from . import transactions
from .files import content, digest, safe
from .locking import FOLDER as MANAGED

FOLDER = f"{MANAGED}/History"
INDEX = f"{FOLDER}/Index.json"
GENERATIONS = 100
CAPACITY = 512 << 20
FIELDS = dict(id=str, createdAt=str, owner=str, command=str, message=str, before=str, after=str, size=int, fileCount=int)


def read(root):
    """世代の一覧（古い順）と、適用済みの世代数。読めない場合は、履歴がないものとみなす。"""
    try:
        data = json.loads(content(safe(root, INDEX)) or b"{}")
        items, position = data["generations"], data["position"]
        if data["type"] == "History" and data["formatVersion"] == 1 and type(position) is int \
                and 0 <= position <= len(items) \
                and all(item.keys() == FIELDS.keys() and all(type(item[k]) is t for k, t in FIELDS.items()) for item in items):
            return dict(generations=items, position=position)
    except (ValueError, KeyError, TypeError, AttributeError, OSError):
        pass
    return dict(generations=[], position=0)


def write(book):
    return encode(dict(type="History", formatVersion=1, position=book["position"], generations=book["generations"]))


def add(root, item):
    """新しい世代を加えた一覧の内容と、その世代を残せるか。"""
    book = read(root)
    kept = item["size"] <= CAPACITY
    # 間の世代が抜けると以前の世代へ戻せないので、残せないときは全部除く
    items = book["generations"][:book["position"]] + [item] if kept else []
    while len(items) > GENERATIONS or sum(entry["size"] for entry in items) > CAPACITY:
        del items[0]
    return write(dict(generations=items, position=len(items))), kept


def clean(root):
    """一覧にない世代のフォルダを削除する。編集権を取得してから呼ぶ。"""
    parent = safe(root, FOLDER)
    used = {item["id"] for item in read(root)["generations"]}
    for folder in parent.iterdir() if parent.is_dir() else ():
        if folder.is_dir() and folder.name not in used:
            shutil.rmtree(folder, ignore_errors=True)


def contents(root, token, part):
    """世代に含まれる制作ファイルの、パスと内容。part は Original か Modified。"""
    folder = safe(root, f"{FOLDER}/{token}")
    result = {}
    for number, item in enumerate(transactions.read_record(folder)["files"]):
        if not item["path"].startswith(MANAGED + "/"):
            data = content(folder / part / str(number))
            if (None if data is None else digest(data)) != item["before" if part == "Original" else "after"]:
                raise Problem("READ_FAILED", f"保存の履歴にある {item['path']} の内容が壊れています。", file=item["path"])
            result[item["path"]] = data
    return result
