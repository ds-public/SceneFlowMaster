"""情報の取得。CLI と GUI で共有する。"""

from ..adapters import asset_files, json_io
from ..core.flow import all_transitions
from ..core.model import SCENE_KINDS, elements
from ..core.problem import Problem
from ..core.references import all_references
from ..core.validation import validate as validate_model

SCENES = {kind.lower(): kind for kind in SCENE_KINDS}
# 種別と、それを定める JSON の type
KINDS = dict(project="SceneFlowProject") | SCENES | {
    "component": "Component", "style": "StyleList", "tween-preset": "StyleList", "asset": "AssetList", "input": "SceneFlowProject"}


def items(project, kind):
    """種別ごとの、ID と内容の表。"""
    model = project.model
    if kind in SCENES:
        return {name: item.data for name, item in model.scenes.items() if item.kind == SCENES[kind]}
    return dict(component={name: item.data for name, item in model.components.items()}, style=model.styles.data["styles"],
                asset=model.assets.data["assets"], input=model.project.data["inputs"],
                project={}).get(kind, model.styles.data["tweenPresets"])


def info(project):
    data = project.model.project.data
    return dict(name=data["name"], memo=data["memo"], root=str(project.root), resolution=data["resolution"], snap=data["snap"],
                startScreen=data["startScreen"], counts={kind: len(items(project, kind)) for kind in KINDS if kind != "project"},
                revision=project.revision)


def listing(project, kind=None):
    found = []
    for name in [kind] if kind else [name for name in KINDS if name != "project"]:
        for id, item in sorted(items(project, name).items()):
            entry = dict(kind=name, id=id, name=item["name"])
            if name == "asset":
                entry |= dict(assetKind=item["kind"], provisional=item["provisional"])
            elif "locked" in item:
                entry["locked"] = item["locked"]
            found.append(entry)
    return dict(items=found)


def get(project, kind, id=None, element=None):
    """保存する形の定義。element を指定すると、その部品だけを返す。"""
    model = project.model
    if kind == "project":
        if id is not None or element is not None:
            raise Problem("INVALID_ARGUMENT", "project には、ID と --element を指定できません。")
        return project.saved(model.project)
    if id is None:
        raise Problem("INVALID_ARGUMENT", "ID を指定してください。")
    if id not in items(project, kind):
        raise Problem("UNKNOWN_ID", f"{kind} {id} は存在しません。", value=id)
    if kind not in SCENES and kind != "component":
        if element is not None:
            raise Problem("INVALID_ARGUMENT", "--element は、シーンと再利用する部品だけで使えます。")
        if kind == "input":
            return items(project, kind)[id]
        document, group = dict(style=(model.styles, "styles"), asset=(model.assets, "assets")).get(kind, (model.styles, "tweenPresets"))
        return project.saved(document)[group][id]
    document = (model.components if kind == "component" else model.scenes)[id]
    if element is None:
        return project.saved(document)
    for path, item in elements(document):
        if item["id"] == element:
            value = project.saved(document)
            for part in path:
                value = value[part]
            return value
    raise Problem("UNKNOWN_ID", f"部品 {element} は存在しません。", **document.place, value=element)


def flow(project, start=None):
    """指示書の Flow.json と同じ形。start を指定すると、そのシーンからの遷移だけにする。"""
    model = project.model
    if start is not None and start not in model.scenes:
        raise Problem("UNKNOWN_ID", f"シーン {start} は存在しません。", value=start)
    return dict(type="RuntimeSceneFlow", formatVersion=1, startScreen=model.project.data["startScreen"],
                transitions=[item.exported() for item in all_transitions(model) if start in (None, item.scene)])


def refs(project, kind, id):
    if kind == "project":
        raise Problem("INVALID_ARGUMENT", "project は、参照元を調べられません。")
    if id not in items(project, kind):
        raise Problem("UNKNOWN_ID", f"{kind} {id} は存在しません。", value=id)
    wanted = {kind} | ({"scene"} if kind in SCENES else set())
    return dict(references=[item.place for item in all_references(project.model)
                            if item.name == id and item.kind.partition(":")[0] in wanted])


def validate(project, scene=None):
    """(エラー, 警告, 件数など) を返す。"""
    if scene is not None and scene not in project.model.scenes:
        raise Problem("UNKNOWN_ID", f"シーン {scene} は存在しません。", value=scene)
    errors, warnings, suppressed = validate_model(project.model)
    errors += asset_files.check(project.root, project.model.assets)
    warnings += [Problem("UNKNOWN_FILE", "仕様にないファイルです。使いません。", file=file) for file in project.unknown]
    if scene is not None:
        errors, warnings, suppressed = ([item for item in found if item.place.get("scene") == scene]
                                        for found in (errors, warnings, suppressed))
    return errors, warnings, dict(errorCount=len(errors), warningCount=len(warnings), suppressedCount=len(suppressed))


def schema(kind):
    name = KINDS.get(kind, kind)
    if name not in json_io.kinds():
        raise Problem("INVALID_ARGUMENT", f"{kind} という種別はありません。", value=kind)
    return json_io.schema(name)
