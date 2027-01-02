"""情報の取得。CLI と GUI で共有する。"""

import copy

from ..adapters import asset_files, images, json_io, runtime, tables
from ..core import dataset, layout, scene_groups, states, testing, visuals
from ..core.flow import all_transitions
from ..core.model import SCENE_KINDS, elements
from ..core.problem import Problem
from ..core.references import all_references
from ..core.stage import Stage
from ..core.validation import validate as validate_model
from . import rendering

SCENES = {kind.lower(): kind for kind in SCENE_KINDS}
# 種別と、それを定める JSON の type
KINDS = dict(project="SceneFlowProject") | SCENES | {
    "prefab": "Prefab", "style": "StyleList", "tween-preset": "StyleList", "asset": "AssetList", "input": "SceneFlowProject", "test-data": "TestData"}


def items(project, kind):
    """種別ごとの、ID と内容の表。"""
    model = project.model
    if kind in SCENES:
        return {name: item.data for name, item in model.scenes.items() if item.kind == SCENES[kind]}
    if kind == "test-data":
        return {name: item.data for name, item in model.tests.items()}
    return dict(prefab={name: item.data for name, item in model.prefabs.items()}, style=model.styles.data["styles"],
                asset=model.assets.data["assets"], input=model.project.data["inputs"],
                project={}).get(kind, model.styles.data["tweenPresets"])


def info(project):
    data = project.model.project.data
    return dict(name=data["name"], memo=data["memo"], root=str(project.root), resolution=data["resolution"],
                startScreen=data["startScreen"], counts={kind: len(items(project, kind)) for kind in KINDS if kind != "project"},
                revision=project.revision, output=runtime.status(project))


def listing(project, kind=None):
    found = []
    for name in [kind] if kind else [name for name in KINDS if name != "project"]:
        found_items = sorted(items(project, name).items())
        if name in SCENES:
            # 一覧に示す順とする
            places = {item.id: index for index, item in enumerate(scene_groups.arranged(project.model, SCENES[name]))}
            found_items.sort(key=lambda pair: places[pair[0]])
        for id, item in found_items:
            entry = dict(kind=name, id=id, name=item["name"])
            if name == "asset":
                entry |= dict(assetKind=item["kind"], provisional=item["provisional"])
            elif "locked" in item:
                entry["locked"] = item["locked"]
            if name in SCENES and (group := scene_groups.of(project.model, id)) is not None:
                entry["group"] = group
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
    if kind not in SCENES and kind != "prefab":
        if element is not None:
            raise Problem("INVALID_ARGUMENT", "--element は、シーンとプレハブだけで使えます。")
        if kind == "input":
            return items(project, kind)[id]
        if kind == "test-data":
            return project.saved(model.tests[id])
        document, group = dict(style=(model.styles, "styles"), asset=(model.assets, "assets")).get(kind, (model.styles, "tweenPresets"))
        return project.saved(document)[group][id]
    document = (model.prefabs if kind == "prefab" else model.scenes)[id]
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
                transitions=[item.exported() for item in all_transitions(model) if start in (None, item.scene)],
                stateTransitions=[item for id, document in sorted(model.scenes.items()) if start in (None, id) for item in states.transitions(model, document)])


def state_flow(project, scene):
    """1 つのシーンの、ステートと遷移の一覧。"""
    document = with_states(project, scene)
    machine = states.machine(document)
    return dict(scene=scene, initial=machine["initial"], onReturn=machine["onReturn"], states=[dict(id=item["id"], name=item["name"]) for item in machine["states"]],
                transitions=[{key: value for key, value in item.items() if key != "scene"} for item in states.transitions(project.model, document)])


def with_states(project, scene):
    """ステートを使うシーン。"""
    document = project.model.scenes.get(scene)
    if document is None:
        raise Problem("UNKNOWN_ID", f"シーン {scene} は存在しません。", value=scene)
    if not states.machine(document):
        raise Problem("INVALID_ARGUMENT", f"シーン {scene} に、ステートはありません。", value=scene)
    return document


def refs(project, kind, id):
    if kind == "project":
        raise Problem("INVALID_ARGUMENT", "project は、参照元を調べられません。")
    if id not in (project.model.project.data["selections"] if kind == "selection" else items(project, kind)):
        raise Problem("UNKNOWN_ID", f"{kind} {id} は存在しません。", value=id)
    wanted = {kind} | ({"scene"} if kind in SCENES else set())
    found = [item.place for item in all_references(project.model) if item.name == id and item.kind.partition(":")[0] in wanted]
    if kind == "asset":
        # テーブルの列の値として使うもの
        for name, document, element, path, *_ in dataset.table_images(project.model):
            if name == id and (place := document.place | dict(element=element["id"], path=path)) not in found:
                found.append(place)
    return dict(references=found)


def using(project, id):
    """既定の代わりに、id の確認用データを使うもの。None なら、そのままとする。"""
    if id is None:
        return project
    made = copy.copy(project)
    made.model = testing.using(project.model, id)
    return made


def visual(project):
    """配置と描画で分かる警告。内容が同じシーンは、調べ直さない。"""
    found = []
    for document in project.model.scenes.values():
        uses = [use["layout"] for use in document.data.get("layouts", ()) if use["layout"] in project.model.scenes] if states.machine(document) else []
        key = document.file, project.model.tables, *(project.files[file] for file in (document.file, *(project.model.scenes[id].file for id in uses)))
        if key not in project.looked:
            project.looked[key] = list(visuals.check(project.model, document, images.painter(project)))
        found += project.looked[key]
    # カーソルの移動は、使うレイアウトにも左右される
    model, stages, seen = project.model, {}, set()
    for document in model.scenes.values():
        if document.kind in ("Screen", "Dialog"):
            used = [model.scenes[use["layout"]].file for use in document.data.get("layouts", ()) if use["layout"] in model.scenes]
            key = "focus", project.model.tables, *(project.files[file] for file in (document.file, *used)), document.id
            if key not in project.looked:
                project.looked[key] = list(visuals.unreachable(model, document, stages))
            for problem in project.looked[key]:
                place = problem.place["scene"], problem.place["element"]
                if place not in seen:
                    seen.add(place)
                    found.append(problem)
    return found


def rects(project, scene, size=None, state=None):
    """部品ごとの、画面の上での位置と大きさ。state を省くと、ステートに関わらず、すべての部品を示す。"""
    model = project.model
    if scene not in model.scenes:
        raise Problem("UNKNOWN_ID", f"シーン {scene} は存在しません。", value=scene)
    area = rendering.area(model, size)
    found = []
    document = model.scenes[scene] if state is None else rendering.settled(model, model.scenes[scene], state)
    for node in Stage(model, document, area).walk():
        if node.direct or node.copy and node.parent.direct:
            left, bottom, right, top = layout.bounds(node.matrix, node.size)
            found.append(dict(id=node.element["id"], **({} if node.number is None else dict(item=node.number)), type=node.element["type"], parent=node.parent and node.parent.key,
                              position=[_short(left), _short(bottom)], size=[_short(right - left), _short(top - bottom)],
                              rectSize=[_short(value) for value in node.size]))
    return dict(size=list(area), elements=found)


def read_tables(project):
    """TableMaster の出力。使わないプロジェクトでは None。読めなければ、Problem とする。出力し直されていれば、読み直す。"""
    found = project.model.tables = tables.read(project.root, project.model.project)
    if isinstance(found, Problem):
        raise found
    return found


def table_list(project):
    """テーブルと列の一覧。"""
    found = read_tables(project)
    if found is None:
        return dict(path=None, tables=[])
    return dict(path=project.model.project.data["tables"]["path"], project=found.project, target=found.target, tables=found.listed())


def rows(project, scene, element, size=None, screen=None, state=None, caller=None):
    """一覧に並べる行。絞り込みと並べ替えを終えた順で、項目が有効かも示す。"""
    scenery = rendering.Scenery(project, scene, size, screen=screen, state=state, caller=caller)
    source, (owner, _, rest) = scenery.source, element.partition("/")
    tries = [(document, rest) for document in scenery.documents if document.id == owner and rest] + [(scenery.target, element)]
    for document, name in tries:
        for key, item in source.lists(document):
            if key == name:
                found = source.rows(item)
                table, at = found.table, source.place(document.id, key, item)
                return dict(table=table.name, selection=item["selection"], chosen=None if at is None else table.key(found.indexes[at]),
                            rows=[dict(key=table.key(index), enabled=on, values=table.rows[index]) for index, on in zip(found.indexes, source.enabled(item))])
    known = any(item["id"] == element.rpartition("/")[2] for _, item in elements(scenery.target))
    raise Problem("INVALID_ARGUMENT" if known else "UNKNOWN_ID", f"シーン {scene} の部品 {element} は、{'このステートで示す、テーブルから読む一覧ではありません' if known else '存在しません'}。", value=element)


def _short(value):
    value = round(value, 3)
    return int(value) if value == int(value) else value


def diagnose(project):
    """(エラー, 警告, 抑制した警告) を返す。"""
    try:
        # 出力し直されていれば、新しい内容で調べる
        read_tables(project)
        broken = []
    except Problem as exc:
        broken = [exc]
    errors, warnings, suppressed = validate_model(project.model, visual(project))
    errors += [item for item in warnings if item.code == "COMMON_DIALOG_OVERFLOW"]
    warnings = [item for item in warnings if item.code != "COMMON_DIALOG_OVERFLOW"]
    errors += [*asset_files.check(project), *broken]
    warnings += [Problem("UNKNOWN_FILE", "仕様にないファイルです。使いません。", file=file) for file in project.unknown]
    return errors, warnings, suppressed


def validate(project, scene=None):
    """(エラー, 警告, 件数など) を返す。"""
    if scene is not None and scene not in project.model.scenes:
        raise Problem("UNKNOWN_ID", f"シーン {scene} は存在しません。", value=scene)
    errors, warnings, suppressed = diagnose(project)
    if scene is not None:
        errors, warnings, suppressed = ([item for item in found if item.place.get("scene") == scene]
                                        for found in (errors, warnings, suppressed))
    return errors, warnings, dict(errorCount=len(errors), warningCount=len(warnings), suppressedCount=len(suppressed))


def schema(kind):
    name = KINDS.get(kind, kind)
    if name not in json_io.kinds():
        raise Problem("INVALID_ARGUMENT", f"{kind} という種別はありません。", value=kind)
    return json_io.schema(name)
