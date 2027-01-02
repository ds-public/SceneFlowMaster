"""指示書の出力。制作データから作り、読み直して確かめてから、1 つの保存単位として書き込む。"""

from io import BytesIO

from PIL import ImageChops

from ..adapters import json_io, runtime
from ..adapters.files import digest
from ..adapters.locking import access
from ..core import dataset, guiding, progress, states, tweening
from ..core.forms import encode
from ..core.problem import Problem, Problems
from ..core.references import references
from . import drawing_flow, guide, queries, rendering
from .saving import check_strict, commit, loaded

PREFIX = runtime.FOLDER + "/"


def used(model):
    """シーンと共通設定から参照される、プレハブ、スタイル、素材の ID。"""
    found = dict(prefab=set(), style=set(), asset=set())
    waiting = [model.project, *model.scenes.values(), *([model.test] if model.test else [])]
    while waiting:
        document = waiting.pop()
        for item in references(model, document):
            # スタイルと素材の一覧の中の参照は、使うスタイルのものだけを数える
            if document is model.styles and (item.path[0] != "styles" or item.path[1] not in found["style"]):
                continue
            kind = item.kind.partition(":")[0]
            if kind in found and item.name not in found[kind]:
                found[kind].add(item.name)
                if kind == "prefab":
                    waiting.append(model.prefabs[item.name])
                elif kind == "style" and model.styles not in waiting:
                    waiting.append(model.styles)
    found["asset"] |= {name for name, document, *_, test in dataset.table_images(model)
                       if (document.kind != "Prefab" or document.id in found["prefab"]) and test in (None, model.test)}
    return found


def _runtime(document, **replaced):
    """制作用の項目を除いた、指示書の文書。"""
    left_out = {"locked", "suppressedWarnings", "tweenPresets", "tables", "testData"}
    data = {key: value for key, value in (document.data | replaced).items() if key not in left_out}
    data["type"] = runtime.kind_of(document.kind)

    def cleaned(element):
        element = {key: value for key, value in element.items() if key != "locked"}
        if "children" in element:
            element["children"] = [cleaned(item) for item in element["children"]]
        return element
    if "root" in data:
        data["root"] = cleaned(data["root"])
    if "elements" in data:
        data["elements"] = [cleaned(item) for item in data["elements"]]
    return encode(data)


def png(image):
    buffer = BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


def image_file(document):
    return f"Images/{document.kind}s/{document.id}.png"


def state_file(document, state):
    return f"Images/States/{document.id}/{state}.png"


def build(project):
    """指示書のファイルの、相対パスと内容。"""
    model, chosen = project.model, used(project.model)
    files = {"Project.json": _runtime(model.project), runtime.FLOW: encode(queries.flow(project))}
    for document in model.scenes.values():
        files[document.file] = _runtime(document)
    for name in sorted(chosen["prefab"]):
        files[model.prefabs[name].file] = _runtime(model.prefabs[name])
    styles = {name: item for name, item in sorted(model.styles.data["styles"].items()) if name in chosen["style"]}
    if guiding.used(model):
        for name, image in rendering.guide_icons(project):
            files[f"InputGuides/{name}.png"] = png(image)
            if guiding.PREFIX + name in model.assets.data["assets"]:
                chosen["asset"].add(guiding.PREFIX + name)
    assets = {name: item for name, item in sorted(model.assets.data["assets"].items()) if name in chosen["asset"]}
    files |= {runtime.TABLES + name: raw for name, raw in getattr(model.tables, "files", {}).items()}
    files["Styles.json"] = _runtime(model.styles, styles=styles)
    files["Assets.json"] = _runtime(model.assets, assets=assets)
    for item in assets.values():
        for path in (item["path"], item.get("license")):
            if path:
                files[path] = project.bytes(path)
    for kind in (kind for kind in json_io.kinds() if kind.startswith("Runtime")):
        files[f"Schema/{kind}.schema.json"] = (json_io.FOLDER / f"{kind}.schema.json").read_bytes()
    pictures = {}
    for id, document in model.scenes.items():
        progress.check()
        pictures[id] = rendering.Scenery(project, id).image()
        files[image_file(document)] = png(pictures[id])
        if known := states.names(document):
            shapes = {}
            for state in known:
                progress.check()
                shapes[state] = rendering.Scenery(project, id, state=state).image()
                files[state_file(document, state)] = png(shapes[state])
            files[f"Images/States/{id}.png"] = png(drawing_flow.draw_states(project, id, shapes))
    for name, made in rendering.samples(project):
        files[f"Images/{name}.png"] = png(rendering.composed(project, made, rendering.area(model)))
    files["Images/Flow.png"] = png(drawing_flow.draw(project, pictures))
    files["README.md"] = guide.write(model, assets)
    return dict(sorted(files.items()))


def _moments(project, id, state):
    """描き比べる、出現、表示中、消失の時点。"""
    yield "shown", 0
    scenery = rendering.Scenery(project, id, state=state)
    parts = tweening.parts(scenery.stage(scenery.target))
    for phase in ("enter", "exit"):
        if whole := tweening.length(parts, phase):
            yield phase, (whole // 2) / 1000


def compare(project, output):
    """指示書だけから描いた画像と、制作データから描いた画像を比べる。比べた枚数を返す。"""
    count = 0
    for id, document in project.model.scenes.items():
        # ステートを使わないシーンでは、None だけとする
        for state in states.names(document) or [None]:
            for phase, time in _moments(project, id, state):
                progress.check()
                first, second = (rendering.Scenery(source, id, phase=phase, time=time, state=state).image() for source in (project, output))
                count += 1
                same = png(second) == output.found[state_file(document, state) if state else image_file(document)] if phase == "shown" else True
                if not same or first.size != second.size or ImageChops.difference(first, second).getbbox(alpha_only=False):
                    raise Problem("IMAGE_DIFFERENCE", f"{id} の、制作データと指示書の描画の結果が一致しません。", scene=id,
                                  value=dict(phase=phase, time=time) | (dict(state=state) if state else {}))
    area = rendering.area(project.model)
    for (name, first), (_, second) in zip(rendering.samples(project), rendering.samples(output), strict=True):
        for phase, time in (("shown", 0), ("enter", 75), ("exit", 75)):
            count += 1
            one, two = (rendering.composed(source, made, area, phase, time) for source, made in ((project, first), (output, second)))
            if one.tobytes() != two.tobytes() or phase == "shown" and png(two) != output.found[f"Images/{name}.png"]:
                raise Problem("IMAGE_DIFFERENCE", f"{name} の、制作データと指示書の描画の結果が一致しません。", value=dict(phase=phase, time=time / 1000))
    return count


def deploy(root, warnings, verify=False, dry_run=False, confirm=False, strict=False, expected=None, checkpoint=lambda phase: None):
    with loaded(root, dry_run, expected, checkpoint) as project:
        errors, found, _ = queries.validate(project)
        if errors:
            raise Problems(errors)
        warnings += found
        files = build(project)
        output = runtime.Output(files)
        # 画像は、既定の確認用データで描く。確認用データは指示書に含めないため、ここだけで渡す
        output.model.tests, output.model.using = project.model.tests, project.model.project.data["testData"]
        if output.flow != json_io.parse(encode(queries.flow(output))):
            raise Problem("INTERNAL_ERROR", "指示書の遷移の一覧が、シーンの内容と一致しません。")
        compared = compare(project, output) if verify else None
        with access(root):
            known, current = runtime.record(root), runtime.hashes(runtime.files(root))
        hashes = runtime.hashes(files)
        # 前回の出力とも今回の出力とも違うファイルは、利用者が置いたか、書き換えたもの
        foreign = sorted(file for file, value in current.items() if value not in (known["files"].get(file), hashes.get(file)))
        if foreign and not confirm:
            problem = Problem("CONFIRMATION_REQUIRED", f"{PREFIX} に、前回の出力にないファイルか、変更されたファイルが {len(foreign)} 件あります。"
                              "--confirm を付けると、置き換えるか削除します。", file=PREFIX + foreign[0],
                              value=[PREFIX + file for file in foreign])
            if not dry_run:
                raise problem
            warnings.append(problem)
        check_strict(strict, warnings)
        changes = {file: data for file, data in files.items() if hashes[file] != current.get(file)}
        removed = current.keys() - files.keys()
        record = dict(source=project.source, output=runtime.VERSION, files=hashes)
        changed = bool(changes or removed)
        if (changed or record != known) and not dry_run:
            before = project.files | {PREFIX + file: value for file, value in current.items()}
            commit(root, before, {PREFIX + file: data for file, data in changes.items()} | {PREFIX + file: None for file in removed},
                   {runtime.RECORD: encode(dict(type="DeployRecord", formatVersion=1) | record)}, checkpoint, keep=1)
        return dict(
            committed=changed and not dry_run, changed=changed, revision=project.revision,
            createdFiles=sorted(PREFIX + file for file in files.keys() - current.keys()),
            modifiedFiles=sorted(PREFIX + file for file in changes.keys() & current.keys()),
            deletedFiles=sorted(PREFIX + file for file in removed), output=str(root / runtime.FOLDER), fileCount=len(files),
            provisionalAssets=[name for name, item in output.model.assets.data["assets"].items() if item["provisional"]],
        ) | (dict(comparedImages=compared) if verify else {})
