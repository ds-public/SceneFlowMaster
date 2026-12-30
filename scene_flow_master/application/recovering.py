"""自動で退避したデータの一覧、保存、破棄。退避そのものは、画面が行う。"""

from ..adapters import autosaves
from ..adapters.project import Project, asset_paths
from ..core.problem import Problem, Problems
from . import queries
from .saving import check_strict, loaded, reading, result, store, writing


def pack(project):
    """未保存の変更を含む project を、退避する形にする。"""
    documents = {document.file for document in project.model.documents()}
    kept = documents | {file for file, data in project.changes.items() if data is not None}
    # 登録していない素材は、読み込んだファイルの一覧にないので含めない
    return {file: project.bytes(file) for file in kept if file in project.files}


def put(project, base_revision):
    """project を退避し、識別子を返す。編集権を取得してから呼ぶ。"""
    return autosaves.put(project.root, autosaves.pack(pack(project), base_revision))


def listing(root, warnings):
    with reading(root):
        revision, items = Project(root).revision, autosaves.listing(root, warnings.append)
    return dict(autosaves=[dict(id=item["id"], createdAt=item["createdAt"], baseChanged=item["baseRevision"] != revision) for item in items])


def restored(project, token):
    """退避したデータを、未保存の変更として加えた project。"""
    files = autosaves.read(project.root, token)[1]
    documents = {document.file for document in project.model.documents()}
    changes = {file: data for file, data in files.items() if data != project.bytes(file)}
    return project.edited(changes | {file: None for file in documents - files.keys() if file in project.files})


def recover(root, token, warnings, message="", dry_run=False, confirm=False, strict=False, expected=None, checkpoint=lambda phase: None):
    """退避したデータを保存し、退避をすべて片付ける。保存の履歴に残るので、元に戻せる。"""
    with loaded(root, dry_run, expected, checkpoint) as project:
        record, files = autosaves.read(root, token)
        documents = {document.file for document in project.model.documents()}
        changes = {file: data for file, data in files.items() if data != project.bytes(file)}
        changes |= {file: None for file in documents - files.keys() if file in project.files}
        after = Project(root, changes, project)
        # 退避した時点で登録を外していた素材は、ファイルも消す
        gone = asset_paths(project.saved(project.model.assets)) - asset_paths(after.saved(after.model.assets))
        if gone := {file: None for file in gone if file in project.files}:
            changes |= gone
            after = Project(root, changes, project)
        if record["baseRevision"] != project.revision and not confirm:
            problem = Problem("CONFIRMATION_REQUIRED", "退避した後に保存された変更は失われます。",
                              value=dict(baseRevision=record["baseRevision"], revision=project.revision))
            if not dry_run:
                raise Problems([problem])
            warnings.append(problem)
        errors, found, counts = queries.validate(after)
        warnings += found
        if strict and errors:
            raise Problems(errors)
        check_strict(strict, warnings)
        if not dry_run:
            if changes:
                store(project, changes, after.revision, dict(command="recover", message=message), warnings, strict, checkpoint=checkpoint)
            for item in autosaves.listing(root):
                autosaves.discard(root, item["id"])
        return result(bool(changes) and not dry_run, project.files, changes, after.revision) | dict(
            errors=[item.diagnostic() for item in errors], validation=counts)


def discard(root, token, dry_run=False):
    with reading(root) if dry_run else writing(root):
        autosaves.read(root, token, False) if dry_run else autosaves.discard(root, token)
    return dict(committed=not dry_run, id=token)
