"""個人設定。制作データや描画の結果に影響するものは含めない。

コピー元: TileMapMaster tile_map_master/adapters/settings.py
コミット: 9c6f68b
変更点: 項目を、このツールで使うものにした。以前の保存先はないため、移す処理を除いた。
"""

import json
import re

from ..system_folder import system_folder
from .files import replace

RECENT = 10
ZOOMS = (0, 1, 2, 3, 4)
# シーン編集のグリッドの大きさ。1 は、グリッドなし
GRIDS = (1, 8, 16, 24, 32)
SPEEDS = (0.1, 0.25, 0.5, 1, 2, 4)
# Tween の再生の速さ
TWEEN_SPEEDS = (0.1, 0.2, 0.3, 0.5, 0.7, 1, 1.5, 2, 3, 5, 10)
# 折り畳んだグループを覚える、制作プロジェクトの数
FOLDED = 20


def path():
    return system_folder() / "Settings.json"


def load():
    """読めない、または壊れている場合は、既定の設定として扱う。"""
    try:
        data = json.loads(path().read_bytes())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save(**items):
    """保存できなくても編集は続けられるので、失敗は無視する。"""
    try:
        path().parent.mkdir(parents=True, exist_ok=True)
        data = dict(type="Settings", formatVersion=1) | load() | items
        replace(path(), json.dumps(data, ensure_ascii=False, indent="\t").encode() + b"\n")
    except OSError:
        pass


def theme():
    """選んである配色の名前。選んでいなければ None。"""
    name = load().get("theme")
    return name if name in ("light", "dark") else None


def tips():
    """部品の説明を表示するか。"""
    return load().get("tips") is not False


def zoom():
    """プレビューの表示の大きさ。0 は「全体」。"""
    found = load().get("previewZoom")
    return found if type(found) is int and found in ZOOMS else 0


def speed():
    """プレビューの速さ。"""
    found = load().get("previewSpeed")
    return found if type(found) in (int, float) and found in SPEEDS else 1


def tween_speed():
    """Tween の再生の速さ。"""
    found = load().get("tweenSpeed")
    return found if type(found) in (int, float) and found in TWEEN_SPEEDS else 1


def gamepad(known):
    """プレビューで、図柄と操作を合わせるゲームパッドの種類。"""
    found = load().get("previewGamepad")
    return found if found in known else None


def sound():
    """プレビューで音を鳴らすか。"""
    return load().get("previewSound") is not False


def same_branch():
    """同じ分岐で、前と同じ行き先を自動で選ぶか。"""
    return load().get("previewSameBranch") is True


def manual_calls():
    """RuntimeCall を、手動で完了させるか。"""
    return load().get("previewManualCalls") is True


def style_part(known):
    """スタイルの見本にする部品の種類。"""
    found = load().get("stylePart")
    return found if found in known else known[0]


def style_back():
    """スタイルの見本の、背景の色。透明なら、市松模様とする。"""
    found = load().get("styleBackground")
    return found if isinstance(found, str) and re.fullmatch("#[0-9A-F]{8}", found) else "#FF2A3038"


def shut_groups(known):
    """シーンの一覧で、折り畳んだ種類。"""
    found = load().get("sceneGroupsShut")
    return {name for name in found if name in known} if isinstance(found, list) else set()


def folded_groups(root):
    """制作プロジェクトの、シーンの一覧で折り畳んだグループの ID。"""
    found = load().get("sceneFoldersShut")
    names = found.get(root) if isinstance(found, dict) else None
    return {name for name in names if isinstance(name, str)} if isinstance(names, list) else set()


def fold_groups(root, names):
    """最近使ったものから、決めた数の制作プロジェクトだけを覚える。"""
    found = load().get("sceneFoldersShut")
    others = {key: value for key, value in found.items() if key != root} if isinstance(found, dict) else {}
    kept = list(others.items())[-(FOLDED - 1):]
    save(sceneFoldersShut=dict([*kept, *([(root, sorted(names))] if names else [])]))


def flow_snap():
    """フロー編集で、動かしたものをグリッドに揃えるか。"""
    return load().get("flowSnap") is not False


def flow_help():
    """フロー編集の「操作の説明」を開いておくか。"""
    return load().get("flowHelp") is True


def flow_side():
    """フロー編集の、右側の領域を開いておくか。"""
    return load().get("flowSide") is not False


def flow_problems():
    """フロー編集の検証の一覧を開いておくか。"""
    return load().get("flowProblems") is not False


def scene_shelf(name):
    """シーン編集の、「UI」（Parts）、「ヒエラルキー」（Tree）、右側（Side）、下側（Below）を開いておくか。"""
    return load().get(f"scene{name}") is not False


def scene_part_tab(known):
    """シーン編集の「UI」で選んだタブ。"""
    found = load().get("scenePartTab")
    return found if found in known else known[0]


def rooms(name, first):
    """分割した画面の、領域の大きさ。使えない値なら first とする。"""
    found = load().get("rooms")
    sizes = found.get(name) if isinstance(found, dict) else None
    good = isinstance(sizes, list) and len(sizes) == len(first) and all(type(size) is int and 0 <= size <= 20000 for size in sizes) and any(sizes)
    return list(sizes if good else first)


def save_rooms(name, sizes):
    found = load().get("rooms")
    save(rooms=(found if isinstance(found, dict) else {}) | {name: list(sizes)})


def scene_grid():
    """シーン編集で、部品を揃えるグリッドの大きさ。"""
    found = load().get("sceneGrid")
    return found if type(found) is int and found in GRIDS else 1


def recent():
    found = load().get("recentProjects", [])
    return [item for item in found if isinstance(item, str)] if isinstance(found, list) else []


def forget(root):
    """最近開いたプロジェクトの一覧から除く。"""
    save(recentProjects=[item for item in recent() if item.casefold() != str(root).casefold()])


def remember(root):
    root = str(root)
    save(recentProjects=[root, *(item for item in recent() if item.casefold() != root.casefold())][:RECENT])


def auto_open():
    """最後に開いたプロジェクトを、起動したときに自動で開くか。"""
    return load().get("autoOpen") is True
