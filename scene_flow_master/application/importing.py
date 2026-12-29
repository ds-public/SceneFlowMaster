"""素材の取り込み。元のファイルを Assets/ に複製する。元の場所は記録しない。"""

from pathlib import Path

from ..adapters import asset_files
from ..core.ids import check_id
from ..core.problem import Problem

KINDS = dict(image="Image", bgm="Bgm", se="Se", font="Font")
FOLDERS = dict(Image="Images", Bgm="Bgm", Se="Se", Font="Fonts")
SUFFIXES = dict(Image=(".png",), Bgm=(".wav", ".ogg"), Se=(".wav", ".ogg"), Font=(".ttf", ".otf"))


def read(path):
    try:
        return Path(path).read_bytes()
    except OSError as exc:
        raise Problem("READ_FAILED", f"{path} を読み込めません。{exc.strerror}", value=str(path)) from exc


def load(files, kind, id=None):
    """(ID, 拡張子, 内容) の一覧。すべてを調べてから、変更を始める。"""
    if id is not None and len(files) > 1:
        raise Problem("INVALID_ARGUMENT", "--id は、1 つのファイルを取り込むときだけ指定できます。")
    found = []
    for file in map(Path, files):
        suffix = file.suffix.lower()
        if suffix not in SUFFIXES[kind]:
            raise Problem("INVALID_ASSET", f"{file.name} は取り込めません。{'、'.join(SUFFIXES[kind])} にしてください。", value=file.name)
        name = id or file.stem
        try:
            check_id(name)
        except Problem as exc:
            raise Problem(exc.code, f"{exc.message} --id で ID を指定してください。", value=name) from exc
        raw = read(file)
        try:
            asset_files.readable(kind, raw)
        except Exception as exc:
            raise Problem("INVALID_ASSET", f"{file.name} を読み込めません。{exc}", value=file.name) from exc
        found.append((name, suffix, raw))
    names = [name.casefold() for name, _, _ in found]
    if len(set(names)) < len(names):
        raise Problem("DUPLICATE_ID", "同じ ID になるファイルがあります。1 つずつ --id を指定してください。")
    return found


def _free(edit, wanted):
    """ほかの素材も、登録していないファイルも使っていない場所。"""
    data = edit.model.assets.data.get("assets", {})
    used = {item[key].casefold() for item in data.values() for key in ("path", "license") if item.get(key)} | {
        file.casefold() for file in edit.assets}
    stem, dot, suffix = wanted.partition(".")
    number, file = 2, wanted
    while file.casefold() in used or (edit.project.root / file).exists():
        file = f"{stem}_{number}{dot}{suffix}"
        number += 1
    return file


def add(edit, items, kind, values, license=None):
    """取り込んだ内容を加える。同じ ID があれば、参照と、指定していない項目を保って差し替える。"""
    table, document = edit.model.assets.data.setdefault("assets", {}), edit.model.assets
    for name, suffix, raw in items:
        old = table.get(name)
        if old is None:
            edit.new_name(name, table, "素材")
        elif old["kind"] != kind:
            raise edit.problem("INVALID_VALUE", f"素材 {name} の種類は {old['kind']} です。同じ種類のファイルだけを差し替えられます。", document, value=name)
        else:
            edit.confirm(f"素材 {name} を差し替えます。", document, value=name)
        folder = f"Assets/{FOLDERS[kind]}"
        path = old["path"] if old and old["path"].lower().endswith(suffix) else _free(edit, f"{folder}/{name}{suffix}")
        item = dict(old or {}, kind=kind, path=path, **values)
        edit.assets[path] = raw
        if license is not None:
            item["license"] = _free(edit, f"{folder}/{name}.LICENSE.txt")
            edit.assets[item["license"]] = license
        table[name] = item
        edit.check(document, ("assets", name))
