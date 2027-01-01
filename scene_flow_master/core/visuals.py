"""配置と描画で分かる警告。位置は初期の広さで調べ、画面からのはみ出しだけは、最小の広さで調べる。"""

from . import assembling, focusing, layout, states
from .problem import Problem
from .stage import Stage
from .structure import placed_actions

SMALL = 0.01


def check(model, document, painter):
    data = model.project.data
    resolution = data["resolution"]
    shapes = states.variants(model, document)
    stages = [Stage(model, shape, resolution["size"]) for _, shape in shapes]
    if document.kind == "Layout":
        yield from next(filter(None, (list(_blocking(document, stage)) for stage in stages)), ())
    least, seen = resolution.get("minSize", resolution["size"]), set()
    for (state, shape), stage in zip(shapes, stages):
        for problem in _outside(document, stage if least == resolution["size"] else Stage(model, shape, least), least, state):
            if problem.place["element"] not in seen:
                seen.add(problem.place["element"])
                yield problem
    seen = set()
    # 文と大きさは、ステートで変わらない
    for node in {node.key: node for stage in stages for node in stage.walk()}.values():
        try:
            for problem in _words(document, node, painter):
                key = problem.code, problem.place["element"], problem.message
                if key not in seen:
                    seen.add(key)
                    yield problem
        except Problem:
            pass  # フォントが読めないことは、素材の検証で示す
    for place, action in placed_actions(document):
        if action["action"] in ("ShowToast", "OpenCommonDialog"):
            try:
                yield from _composed(model, action, place, painter, least)
            except Problem:
                pass


def _blocking(document, stage):
    """奥への入力を止める設定と、内容の食い違い。"""
    if document.data["blocksInput"]:
        if not document.data["focusable"] and focusing.spots([stage]):
            yield Problem("BLOCK_WITHOUT_FOCUS", "奥への入力を止めますが、カーソルを移せないため、コンソール操作では何もできません。", **document.place, path="focusable")
        return
    width, height = stage.area
    corners = [(x, y) for x in (SMALL, width - SMALL) for y in (SMALL, height - SMALL)]
    for node in stage.walk():
        if focusing.solid(node) and all(_covers(matrix, size, corners) for matrix, size in (*node.clips, (node.matrix, node.size))):
            yield Problem("COVER_WITHOUT_BLOCK", "画面の全体を覆うため、マウスとタッチだけが奥に届きません。奥の操作を止めるなら、「奥の入力をブロックする」を使ってください。",
                          **document.place, element=_owner(node))
            return


def _covers(matrix, size, points):
    back = layout.inverse(matrix)
    return back is not None and all(-SMALL <= x <= size[0] + SMALL and -SMALL <= y <= size[1] + SMALL for x, y in (layout.apply(back, point) for point in points))


def _composed(model, action, place, painter, area):
    """トーストと汎用ダイアログの文。収まるかは、最小の広さで調べる。"""
    project = model.project.data
    if action["action"] == "ShowToast":
        setting = project["toast"]["slots"][str(action["slot"])]
        words = [(setting, action["text"])]
        document = assembling.toast(model, painter.fonts, action["slot"], action["text"], area).document
        stage = Stage(model, document, area)
        if _out(stage.matrix, stage.area, area):
            yield Problem("OUT_OF_SCREEN", f"トーストが、画面（{area[0]}×{area[1]}）の外に出ています。", **place, value=action["slot"])
    else:
        setting = project["commonDialog"]
        words = [(setting["message"], action["message"]["text"]), *((setting["button"], item["text"]) for item in action["buttons"])]
        if action["title"]:
            words.insert(0, (setting["title"], action["title"]["text"]))
        for reason in assembling.dialog(model, painter.fonts, action, area).over:
            yield Problem("COMMON_DIALOG_OVERFLOW", f"汎用ダイアログの{reason}", **place)
    for part, text in words:
        name, _ = painter.fonts.named(part["font"], part["size"])
        if missing := _missing(painter, name, text):
            yield _no_glyph(name, missing, place)


def _missing(painter, name, text):
    return "".join(sorted({char for char in text if char != "\n" and ord(char) not in painter.fonts.characters(name)}))


def _no_glyph(name, missing, place):
    return Problem("MISSING_GLYPH", f"フォント {name} にない文字を使っています。{missing}", **place, value=missing)


def unreachable(model, document, stages):
    """カーソルで届かない部品。スクリーンは、使うレイアウトとともに調べる。stages は、作った配置を使い回す表。"""
    for state, shape in states.variants(model, document):
        yield from _unreachable(model, document, stages, {document.id: (state, shape)})
    # レイアウトの最初のほかのステートは、スクリーンが最初のステートのときに調べる
    for use in document.data.get("layouts", ()):
        layer = model.scenes.get(use["layout"])
        if layer is not None and states.machine(layer):
            for state, shape in states.variants(model, layer):
                if state != states.machine(layer)["initial"]:
                    yield from _unreachable(model, document, stages, {layer.id: (state, shape)}, layer.id)


def _unreachable(model, document, stages, chosen, target=None):
    """chosen は、シーンごとの (ステート, 当てはめた文書)。ほかは最初のステートとする。target は、調べるレイアウトだけを選ぶ。"""
    def spots(names):
        for name in names:
            if name not in chosen:
                scene = model.scenes[name]
                chosen[name] = states.machine(scene) and states.machine(scene)["initial"], states.first(model, scene)
            key = name, chosen[name][0]
            if key not in stages:
                stages[key] = Stage(model, chosen[name][1], model.project.data["resolution"]["size"])
        return focusing.spots([stages[name, chosen[name][0]] for name in names])

    def start(found, name):
        initial = chosen[name][1].data["focus"]["initial"]
        return initial and focusing.named(found, name, initial)

    def reach(names):
        """操作が届くシーンのうち、カーソルを移せるもの。"""
        layers = sorted(names[1:], key=lambda name: model.scenes[name].data["order"])
        front = focusing.front([names[0], *layers], model.scenes.get)
        return [name for name in front if model.scenes[name].data.get("focusable", True)]

    cases = [([document.id], None)]
    if document.kind == "Screen":
        uses = [use for use in document.data["layouts"] if use["layout"] in model.scenes and model.scenes[use["layout"]].data.get("focusable")]
        # 奥への入力を止めるものは、最初から表示する場合も、閉じた後と分けて調べる
        shown = [use["layout"] for use in uses if use["initial"] and not model.scenes[use["layout"]].data["blocksInput"]]
        cases = [([document.id, *shown], None)] if target is None or target in shown else []
        for use in uses:
            if use["layout"] not in shown and target in (None, use["layout"]):
                group = model.scenes[use["layout"]].data["group"]
                others = [name for name in shown if group is None or model.scenes[name].data["group"] != group]
                cases.append(([document.id, *others, use["layout"]], use["layout"]))
    for names, added in cases:
        names = reach(names)
        found = spots(names)
        if not found:
            continue
        wraps = {name: model.scenes[name].data["focus"]["wrap"] for name in names}
        seen = focusing.reachable(found, start(found, document.id) or focusing.first([spot for spot in found if document.id in names or spot.scene == added]) or found[0], wraps)
        if added and start(found, added) and start(found, added) not in seen:
            seen |= focusing.reachable(found, start(found, added), wraps)
        for spot in found:
            if spot not in seen and added in (None, spot.scene) and target in (None, spot.scene):
                state = chosen[spot.scene][0]
                yield Problem("UNREACHABLE_FOCUS", f"{document.id} の表示中に、カーソルで届きません。{f'（ステート {state}）' if state else ''}", **model.scenes[spot.scene].place,
                              element=focusing.holder(spot.node).element["id"])


def _owner(node):
    """シーンに直接置いた部品。"""
    while not node.direct:
        node = node.parent
    return node.element["id"]


def _out(matrix, size, area):
    left, bottom, right, top = layout.bounds(matrix, size)
    return min(left, bottom) < -SMALL or right > area[0] + SMALL or top > area[1] + SMALL


def _outside(document, stage, area, state=None):
    message = f"画面（{area[0]}×{area[1]}）の外に出ています。{f'（ステート {state}）' if state else ''}"
    found = set()
    for node in stage.walk():
        if node.parent in found:
            found.add(node)  # 親だけを示す
        elif node.direct and not node.scrolled and min(node.size) > 0 and _out(node.matrix, node.size, area):
            found.add(node)
            yield Problem("OUT_OF_SCREEN", message, **document.place, element=node.element["id"])


def _words(document, node, painter):
    found = painter.words(node.element, tuple(round(value) for value in node.size))
    if found is None:
        return
    value, box, _ = found
    name, _ = painter.fonts.named(value["font"], value["size"])
    place = document.place | dict(element=_owner(node))
    if missing := _missing(painter, name, value["value"]):
        yield _no_glyph(name, missing, place)
    if value["value"] and painter.placed(value, box)[2]:
        yield Problem("TEXT_OVERFLOW", f"文が、部品に収まりません。{value['value'][:40]}", **place)
