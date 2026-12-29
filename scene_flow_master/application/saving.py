"""排他制御を含む、読み取りと保存の手順。TileMapMaster の application/saving.py をもとにした。"""

from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import uuid

from ..adapters import handover, history, json_io, transactions, work
from ..adapters.files import content, digest, replace, safe, write_synced
from ..adapters.locking import FOLDER as MANAGED, access, editing, prepare
from ..adapters.project import SUFFIX, Project, revision
from ..core.forms import encode
from ..core.model import elements
from ..core.problem import Problem, Problems
from . import operations, queries
from .editing import Edit

STATE = f"{MANAGED}/State.json"
FONTS = Path(__file__).resolve().parents[1] / "fonts"
# この高さ未満の解像度では、ビットマップ系のフォントを使う
SMALL = 540


def _ignore(phase):
    """試験で中断させる位置を示すための呼び出し先。通常は何もしない。"""


@contextmanager
def reading(root):
    """制作データを読む間、保存の反映を待たせる。"""
    with access(root):
        if transactions.pending(root):
            raise Problem("RECOVERY_REQUIRED", "前回の保存が途中で止まっています。書き込むコマンドを実行するか、GUI で開くと復旧します。")
        yield


@contextmanager
def writing(root, owner="CLI", checkpoint=_ignore):
    """編集権を取得し、中断された保存があれば先に復旧する。CLI は、画面に未保存の変更があれば答えを待つ。"""
    by_command = handover.command is not None
    work.check(root, by_command)
    handover.wait(root)
    with editing(root, owner):
        # 待っている間に、作業の開始か強制解除があったかもしれない
        work.check(root, by_command)
        if transactions.leftover(root):
            with access(root, write=True):
                transactions.recover(root, checkpoint)
        yield


def load(root):
    """保存済みの内容を読む。"""
    with reading(root):
        return Project(root)


@contextmanager
def loaded(root, dry_run, expected, checkpoint):
    """読み込み、書き込む場合は、終わるまで編集権を保つ。"""
    with (reading(root) if dry_run else writing(root, checkpoint=checkpoint)):
        with access(root):
            project = Project(root)
        if expected is not None and expected != project.revision:
            raise Problem("EXTERNAL_MODIFICATION", "照合値が一致しません。最新の内容を取得してからやり直してください。",
                          value=dict(expected=expected, actual=project.revision))
        yield project


def _next_state(root):
    """1 つ進めた通し番号。画面が、保存されたことに気付くために使う。"""
    try:
        value = json.loads(content(root / STATE) or b"{}").get("serial", 0)
    except (ValueError, AttributeError):
        value = 0
    return {STATE: encode(dict(type="ProjectState", formatVersion=1, serial=(value if type(value) is int else 0) + 1))}


def commit(root, files, changes, extra, checkpoint=_ignore, **options):
    """変更と、管理用のファイル extra を、1 つの保存単位として書き込む。files は、読み込んだときの照合値。"""
    def verify():
        for file in files.keys() | changes.keys():
            data = content(safe(root, file))
            if (None if data is None else digest(data)) != files.get(file):
                raise Problem("EXTERNAL_MODIFICATION", f"{file} が読み込み後に変更されたため、保存を中止しました。", file=file)

    with access(root, write=True):
        transactions.save(root, changes | extra | _next_state(root), verify, checkpoint, **options)
    history.clean(root)


def result(committed, files, changes, after):
    """変更コマンドに共通の結果。files は、変更前の照合値。"""
    removed = {file for file, data in changes.items() if data is None}
    written = changes.keys() - removed
    return dict(committed=committed, changed=bool(changes), revision=after, createdFiles=sorted(written - files.keys()),
                modifiedFiles=sorted(written & files.keys()), deletedFiles=sorted(removed))


def store(project, changes, after, record, warnings, strict=False, owner="CLI", checkpoint=_ignore):
    """変更を保存し、履歴に残す。編集権を取得してから呼ぶ。record は、コマンド名と説明。"""
    root, token = project.root, uuid.uuid4().hex
    size = sum(len(data) for data in changes.values() if data is not None)
    for file in changes:
        path = safe(root, file)
        size += path.stat().st_size if path.is_file() else 0
    index, kept = history.add(root, dict(
        id=token, createdAt=datetime.now(timezone.utc).isoformat(timespec="milliseconds"), owner=owner,
        command=record["command"], message=record["message"], before=project.revision, after=after, size=size,
        fileCount=len(changes)))
    if not kept:
        warnings.append(Problem("HISTORY_NOT_KEPT", "変更量が保存の履歴の容量を超えるため、この保存は元に戻せません。以前の履歴も捨てます。",
                                value=dict(size=size, limit=history.CAPACITY)))
        check_strict(strict, warnings)
    commit(root, project.files, changes, {history.INDEX: index}, checkpoint,
           **(dict(token=token, archive=f"{history.FOLDER}/{token}") if kept else {}))


def check_strict(strict, warnings):
    if strict and warnings:
        raise Problem("STRICT_WARNING", "警告があるため中止しました。")


def change(root, action, warnings, command, message="", dry_run=False, confirm=False, strict=False, expected=None,
           checkpoint=_ignore):
    """action で編集した結果を検証し、1 つの保存単位として保存する。"""
    with loaded(root, dry_run, expected, checkpoint) as project:
        edit = Edit(project)
        action(edit)
        changes, new = edit.finish()
        if edit.confirmations and not confirm:
            if not dry_run:
                raise Problems(edit.confirmations)
            warnings += edit.confirmations
        errors, found, counts = queries.validate(new)
        old_errors, old_found, _ = queries.validate(project)
        # 前からある問題は、件数だけで示す
        errors, found = _new(errors, old_errors), _new(found, old_found)
        warnings += found
        if strict and errors:
            raise Problems(errors)
        check_strict(strict, warnings)
        if changes and not dry_run:
            store(project, changes, new.revision, dict(command=command, message=message), warnings, strict, checkpoint=checkpoint)
        return result(bool(changes) and not dry_run, project.files, changes, new.revision) | dict(
            renamed=edit.renamed, errors=[item.diagnostic() for item in errors], validation=counts)


def _new(after, before):
    known = [item.diagnostic() for item in before]
    return [item for item in after if item.diagnostic() not in known]


def apply(root, raw, warnings, **options):
    """操作列を適用し、全体を 1 つの保存単位として保存する。"""
    items = operations.read(raw)
    return change(root, lambda edit: operations.apply(edit, items), warnings, "apply", **options)


# ---- 履歴


def _locked(project):
    """ロックした対象と、その内容。"""
    found = {}
    for document in (*project.model.scenes.values(), *project.model.components.values()):
        data = project.saved(document)
        if data.get("locked"):
            found[document.file, None] = document, data
        for path, element in elements(document):
            if element["locked"]:
                value = data
                for key in path:
                    value = value[key]
                found[document.file, element["id"]] = document, value
    return found


def step(root, undo, warnings, dry_run=False, confirm=False, strict=False, expected=None, checkpoint=_ignore):
    """保存の履歴を 1 つだけ戻す、またはやり直す。"""
    with loaded(root, dry_run, expected, checkpoint) as project:
        book = history.read(root)
        number = book["position"] - 1 if undo else book["position"]
        if not 0 <= number < len(book["generations"]):
            raise Problem("INVALID_VALUE", "元に戻せる保存がありません。" if undo else "やり直せる保存がありません。")
        item = book["generations"][number]
        if project.revision != item["after" if undo else "before"]:
            raise Problem("EXTERNAL_MODIFICATION", "保存の履歴と、現在のファイルが一致しないため、中止しました。履歴に残らない方法で"
                          "変更された可能性があります。", value=dict(expected=item["after" if undo else "before"], actual=project.revision))
        new = history.contents(root, item["id"], "Original" if undo else "Modified")
        after = Project(root, new, project)
        # 履歴を戻すことで、ロックを外したり、ロックした内容を変えたりしないようにする
        kept = _locked(after)
        needed = [Problem("CONFIRMATION_REQUIRED", f"ロックした {element or document.id} が変わります。人間の指示があるときだけ行ってください。",
                          **document.place, **({} if element is None else dict(element=element)))
                  for (file, element), (document, value) in _locked(project).items()
                  if (file, element) not in kept or kept[file, element][1] != value]
        if needed and not confirm:
            if not dry_run:
                raise Problems(needed)
            warnings += needed
        check_strict(strict, warnings)
        if not dry_run:
            book["position"] = number if undo else number + 1
            commit(root, project.files, new, {history.INDEX: history.write(book)}, checkpoint)
        return result(not dry_run, project.files, new, item["before" if undo else "after"]) | dict(
            generation={key: item[key] for key in ("id", "createdAt", "command", "message")},
            undoCount=number if undo else number + 1, redoCount=len(book["generations"]) - number - (not undo))


def listing(root):
    """保存の履歴。新しい順とし、applied が false のものは、やり直せる。"""
    with reading(root):
        book = history.read(root)
    items = [dict(item, applied=number < book["position"]) for number, item in enumerate(book["generations"])]
    return dict(undoCount=book["position"], redoCount=len(items) - book["position"], generations=items[::-1])


# ---- 新しいプロジェクト


def create_project(path, mode, size, minimum=None, grid=None, name="", dry_run=False):
    root = Path(path).resolve()
    if root.exists() and (not root.is_dir() or any(root.iterdir())):
        raise Problem("INVALID_ARGUMENT", f"{path} は、空のフォルダではありません。", value=str(path))
    small = size[1] < SMALL
    font, license = ("PixelMplus12-Regular.ttf", "PixelMplus.LICENSE.txt") if small else ("MPLUS1-Regular.ttf", "MPLUS1.LICENSE.txt")
    asset = dict(kind="Font", name=font.removesuffix(".ttf"), path=f"Assets/Fonts/{font}", license=f"Assets/Fonts/{license}")
    if small:
        asset |= dict(render="Bitmap", baseSize=12)
    definition = dict(type="SceneFlowProject", formatVersion=1, name=name, resolution=dict(mode=mode, size=size),
                      font=dict(asset="DefaultFont", size=12 if small else 24))
    if minimum:
        definition["resolution"]["minSize"] = minimum
    if grid:
        definition["snap"] = dict(mode="Grid", size=grid)
    file = root.name + SUFFIX
    documents = {file: definition, "Assets.json": dict(type="AssetList", formatVersion=1, assets=dict(DefaultFont=asset))}
    changes = {asset["path"]: (FONTS / font).read_bytes(), asset["license"]: (FONTS / license).read_bytes()}
    found = []
    for target, data in documents.items():
        if json_io.check(data["type"], data, found.append, file=target):
            changes[target] = encode(json_io.canonical(data["type"], data))
    if minimum and mode == "Fixed":
        found.append(Problem("INVALID_ARGUMENT", "--min-size は、--mode variable のときだけ指定できます。"))
    elif minimum and any(low > high for low, high in zip(minimum, size)):
        found.append(Problem("INVALID_ARGUMENT", "--min-size は、--size 以下にしてください。"))
    if found:
        raise Problems(found)
    if not dry_run:
        try:
            root.mkdir(parents=True, exist_ok=True)
            prepare(root)
            for target, data in changes.items():
                if target != file:
                    (root / target).parent.mkdir(parents=True, exist_ok=True)
                    write_synced(root / target, data)
            # 管理ファイルのあるフォルダをプロジェクトとみなすので、最後に書く
            replace(root / file, changes[file])
        except OSError as exc:
            raise Problem("WRITE_FAILED", f"{path} にプロジェクトを作れません。{exc.strerror}") from exc
    return dict(project=str(root)) | result(not dry_run, {}, changes, revision({name: digest(data) for name, data in changes.items()}))
