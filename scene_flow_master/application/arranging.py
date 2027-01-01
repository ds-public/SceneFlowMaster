"""配置の値の計算。整列、アンカーの変更、見た目の位置を保った移動に使う。"""

from decimal import Decimal
import math

from ..core import layout


def exact(value):
    """保存する数。小数は 3 桁に丸める。"""
    value = round(value, 3)
    return int(value) if value == int(value) else Decimal(str(value))


def found(stage, id):
    return next(node for node in stage.walk() if node.direct and node.element["id"] == id)


def node(edit, document, id):
    return found(edit.stage(document), id)


def space(stage, node):
    """部品の親の、子を置く行列と広さ。"""
    return node.parent.inner if node.parent else (stage.matrix, stage.area)


def keep(edit, document, element, old):
    """old と同じ位置、大きさ、角度に見えるように、配置の値を直す。"""
    stage = edit.stage(document)
    now = found(stage, element["id"])
    rect = element["rect"]
    if now.arranged:
        rect["sizeDelta"] = [exact(value) for value in old.size]
        return
    matrix, area = space(stage, now)
    back = layout.inverse(matrix)
    if back is None:
        raise edit.problem("INVALID_VALUE", "親の倍率が 0 のため、見た目の位置を保てません。", document, element=element["id"])
    full = layout.numbers(now.element["rect"])
    wanted, shape = layout.multiply(back, old.matrix), float(now.look["scale"]) or 1
    if now.element.get("scaleFromCenter"):
        # 中央を中心に掛けた倍率は、配置の計算から除く
        wanted, shape = layout.multiply(wanted, layout.centered(old.size, 1 / shape)), 1
    low, high, pivot = full["anchorMin"], full["anchorMax"], full["pivot"]
    rect["sizeDelta"] = [exact(size - p * (b - a)) for size, p, a, b in zip(old.size, area, low, high)]
    at = layout.apply(wanted, [p * s for p, s in zip(pivot, old.size)])
    rect["position"] = [exact(value - p * (a + (b - a) * c)) for value, p, a, b, c in zip(at, area, low, high, pivot)]
    # 親の角度と倍率が違うときは、差を部品に移す
    scale = math.hypot(*wanted[:2]), math.hypot(*wanted[2:4])
    if min(scale) > 0:
        angle = math.degrees(math.atan2(wanted[1], wanted[0]))
        if abs((angle - full["rotation"] + 180) % 360 - 180) > 0.001:
            rect["rotation"] = exact(angle)
        if any(abs(value / shape - before) > 0.001 for value, before in zip(scale, full["scale"])):
            rect["scale"] = [exact(value / shape) for value in scale]


def _move(edit, document, stage, node, dx, dy):
    """画面の上での量だけ動かす。"""
    back = layout.inverse(space(stage, node)[0])
    if back is None:
        raise edit.problem("INVALID_VALUE", "親の倍率が 0 のため、動かせません。", document, element=node.key)
    move = back[0] * dx + back[2] * dy, back[1] * dx + back[3] * dy
    rect = edit.find(document, node.key)[1]["rect"]
    rect["position"] = [exact(float(value) + change) for value, change in zip(node.element["rect"]["position"], move)]


def align(edit, document, stage, nodes, mode):
    """選んだものの全体の端か中央に揃える。1 つだけなら、親に揃える。大きさは、最初のものに合わせる。"""
    if mode in ("SameWidth", "SameHeight"):
        axis = 0 if mode == "SameWidth" else 1
        for node in nodes[1:]:
            rect = edit.find(document, node.key)[1]["rect"]
            values = list(rect["sizeDelta"])
            values[axis] = exact(float(values[axis]) + nodes[0].size[axis] - node.size[axis])
            rect["sizeDelta"] = values
        return
    boxes = [layout.bounds(node.matrix, node.size) for node in nodes]
    around = [layout.bounds(*space(stage, nodes[0]))] if len(nodes) == 1 else boxes
    left, bottom = min(box[0] for box in around), min(box[1] for box in around)
    right, top = max(box[2] for box in around), max(box[3] for box in around)
    for node, box in zip(nodes, boxes):
        moves = dict(Left=(left - box[0], 0), Right=(right - box[2], 0), Center=((left + right - box[0] - box[2]) / 2, 0),
                     Top=(0, top - box[3]), Bottom=(0, bottom - box[1]), Middle=(0, (bottom + top - box[1] - box[3]) / 2))
        _move(edit, document, stage, node, *moves[mode])


def distribute(edit, document, stage, nodes, mode, spacing):
    """左から右、または上から下へ、等しい間隔に並べる。間隔を省くと、両端の部品を動かさない。"""
    across = mode == "Horizontal"
    # 上から下も同じ計算にするため、縦は符号を逆にする
    items = []
    for node in nodes:
        left, bottom, right, top = layout.bounds(node.matrix, node.size)
        items.append((left, right, node) if across else (-top, -bottom, node))
    items.sort(key=lambda item: item[:2])
    if spacing is None:
        used = sum(end - start for start, end, _ in items)
        spacing = (items[-1][1] - items[0][0] - used) / (len(items) - 1)
    at = items[0][0]
    for start, end, node in items:
        move = at - start
        _move(edit, document, stage, node, *((move, 0) if across else (0, -move)))
        at += end - start + float(spacing)
