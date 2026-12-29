"""配置と描画で分かる警告。位置は初期の広さで調べ、画面からのはみ出しだけは、最小の広さで調べる。"""

from . import layout
from .problem import Problem
from .stage import Stage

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


def _owner(node):
    """シーンに直接置いた部品。"""
    while not node.direct:
        node = node.parent
    return node.element["id"]


def _outside(document, stage, area):
    def out(matrix, size):
        left, bottom, right, top = layout.bounds(matrix, size)
        return min(left, bottom) < -SMALL or right > area[0] + SMALL or top > area[1] + SMALL
    message = f"画面（{area[0]}×{area[1]}）の外に出ています。"
    if document.kind == "Toast" and out(stage.matrix, stage.area):
        yield Problem("OUT_OF_SCREEN", message, **document.place, path="rect")
        return
    found = set()
    for node in stage.walk():
        if node.parent in found:
            found.add(node)  # 親だけを示す
        elif node.direct and not node.scrolled and min(node.size) > 0 and out(node.matrix, node.size):
            found.add(node)
            yield Problem("OUT_OF_SCREEN", message, **document.place, element=node.element["id"])


def _off_grid(document, stage, grid):
    def off(matrix, size):
        return layout.plain(matrix) and any(
            abs(value - round(value / step) * step) > SMALL for value, step in zip(layout.bounds(matrix, size), (*grid, *grid)))
    message = f"端が、グリッド（{grid[0]}×{grid[1]}）から外れています。"
    if document.kind == "Toast" and off(stage.matrix, stage.area):
        yield Problem("OFF_GRID", message, **document.place, path="rect")
    for node in stage.walk():
        if node.direct and not node.arranged and not node.scrolled and off(node.matrix, node.size):
            yield Problem("OFF_GRID", message, **document.place, element=node.element["id"])


def _words(document, node, painter):
    found = painter.words(node.element, tuple(round(value) for value in node.size))
    if found is None:
        return
    value, box, _ = found
    name, _ = painter.fonts.named(value["font"], value["size"])
    missing = sorted({char for char in value["value"] if char != "\n" and ord(char) not in painter.fonts.characters(name)})
    place = document.place | dict(element=_owner(node))
    if missing:
        yield Problem("MISSING_GLYPH", f"フォント {name} にない文字を使っています。{''.join(missing)}", **place, value="".join(missing))
    if value["value"] and painter.placed(value, box)[2]:
        yield Problem("TEXT_OVERFLOW", f"文が、部品に収まりません。{value['value'][:40]}", **place)
