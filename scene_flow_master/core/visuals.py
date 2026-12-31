"""配置と描画で分かる警告。位置は初期の広さで調べ、画面からのはみ出しだけは、最小の広さで調べる。"""

from . import assembling, focusing, layout
from .problem import Problem
from .stage import Stage
from .structure import placed_actions

SMALL = 0.01


def check(model, document, painter):
    data = model.project.data
    resolution, snap = data["resolution"], data["snap"]
    stage = Stage(model, document, resolution["size"])
    least = resolution.get("minSize", resolution["size"])
    yield from _outside(document, stage if least == resolution["size"] else Stage(model, document, least), least)
    if snap["mode"] == "Grid":
        yield from _off_grid(document, stage, snap["size"])
    seen = set()
    for node in stage.walk():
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
    def spots(names):
        for name in names:
            if name not in stages:
                stages[name] = Stage(model, model.scenes[name], model.project.data["resolution"]["size"])
        return focusing.spots([stages[name] for name in names])

    def start(found, name):
        initial = model.scenes[name].data["focus"]["initial"]
        return initial and focusing.named(found, name, initial)

    cases = [([document.id], None)]
    if document.kind == "Screen":
        uses = [use for use in document.data["layouts"] if use["layout"] in model.scenes and model.scenes[use["layout"]].data.get("focusable")]
        shown = [use["layout"] for use in uses if use["initial"]]
        cases = [([document.id, *shown], None)]
        for use in uses:
            if not use["initial"]:
                group = model.scenes[use["layout"]].data["group"]
                others = [name for name in shown if group is None or model.scenes[name].data["group"] != group]
                cases.append(([document.id, *others, use["layout"]], use["layout"]))
    for names, added in cases:
        found = spots(names)
        if not found:
            continue
        wraps = {name: model.scenes[name].data["focus"]["wrap"] for name in names}
        seen = focusing.reachable(found, start(found, document.id) or focusing.first(found), wraps)
        if added and start(found, added) and start(found, added) not in seen:
            seen |= focusing.reachable(found, start(found, added), wraps)
        for spot in found:
            if spot not in seen and added in (None, spot.scene):
                yield Problem("UNREACHABLE_FOCUS", f"{document.id} の表示中に、カーソルで届きません。", **model.scenes[spot.scene].place,
                              element=focusing.holder(spot.node).element["id"])


def _owner(node):
    """シーンに直接置いた部品。"""
    while not node.direct:
        node = node.parent
    return node.element["id"]


def _out(matrix, size, area):
    left, bottom, right, top = layout.bounds(matrix, size)
    return min(left, bottom) < -SMALL or right > area[0] + SMALL or top > area[1] + SMALL


def _outside(document, stage, area):
    message = f"画面（{area[0]}×{area[1]}）の外に出ています。"
    found = set()
    for node in stage.walk():
        if node.parent in found:
            found.add(node)  # 親だけを示す
        elif node.direct and not node.scrolled and min(node.size) > 0 and _out(node.matrix, node.size, area):
            found.add(node)
            yield Problem("OUT_OF_SCREEN", message, **document.place, element=node.element["id"])


def _off_grid(document, stage, grid):
    def off(matrix, size):
        return layout.plain(matrix) and any(
            abs(value - round(value / step) * step) > SMALL for value, step in zip(layout.bounds(matrix, size), (*grid, *grid)))
    message = f"端が、グリッド（{grid[0]}×{grid[1]}）から外れています。"
    for node in stage.walk():
        if node.direct and not node.arranged and not node.scrolled and off(node.matrix, node.size):
            yield Problem("OFF_GRID", message, **document.place, element=node.element["id"])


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
