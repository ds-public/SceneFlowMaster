"""配置の計算。documents/02-Specification.md 第 2 章。原点は親の左下、Y は上を正とする。

行列は (a, b, c, d, e, f) とし、x' = a x + c y + e、y' = b x + d y + f を表す。
"""

import math

IDENTITY = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
HORIZONTAL = dict(Left=0.0, Center=0.5, Right=1.0)
VERTICAL = dict(Bottom=0.0, Middle=0.5, Top=1.0)


def multiply(outer, inner):
    """inner を行ってから outer を行う行列。"""
    a, b, c, d, e, f = outer
    p, q, r, s, t, u = inner
    return a * p + c * q, b * p + d * q, a * r + c * s, b * r + d * s, a * t + c * u + e, b * t + d * u + f


def apply(matrix, point):
    a, b, c, d, e, f = matrix
    x, y = point
    return a * x + c * y + e, b * x + d * y + f


def inverse(matrix):
    """逆行列。つぶれていれば None。"""
    a, b, c, d, e, f = matrix
    determinant = a * d - b * c
    if abs(determinant) < 1e-9:
        return None
    a, b, c, d = d / determinant, -b / determinant, -c / determinant, a / determinant
    return a, b, c, d, -(a * e + c * f), -(b * e + d * f)


def turned(origin, pivot, rotation, scale):
    """pivot（部品の中の点）を origin に置き、そこを中心に拡大、回転する行列。"""
    angle = math.radians(rotation)
    # 90 度ごとの角度では、誤差を残さない
    cos, sin = (round(math.cos(angle)), round(math.sin(angle))) if rotation % 90 == 0 else (math.cos(angle), math.sin(angle))
    a, b, c, d = cos * scale[0], sin * scale[0], -sin * scale[1], cos * scale[1]
    return a, b, c, d, origin[0] - a * pivot[0] - c * pivot[1], origin[1] - b * pivot[0] - d * pivot[1]


def numbers(rect):
    """rect の項目を、計算用の数にする。"""
    return {key: [float(item) for item in value] if isinstance(value, list) else float(value) for key, value in rect.items()}


def size_of(rect, parent):
    return tuple(max(0.0, p * (high - low) + delta) for p, low, high, delta in
                 zip(parent, rect["anchorMin"], rect["anchorMax"], rect["sizeDelta"]))


def origin_of(rect, parent):
    """親の左下から見た、ピボットの位置。"""
    return tuple(p * (low + (high - low) * pivot) + position for p, low, high, pivot, position in
                 zip(parent, rect["anchorMin"], rect["anchorMax"], rect["pivot"], rect["position"]))


def local(rect, size, origin):
    """部品の座標を、親の座標に直す行列。"""
    return turned(origin, [p * s for p, s in zip(rect["pivot"], size)], rect["rotation"], rect["scale"])


def centered(size, scale):
    """部品の中央を中心に、拡大する行列。"""
    middle = [value / 2 for value in size]
    return turned(middle, middle, 0.0, (scale, scale))


def anchor_point(name):
    """TopLeft などを、左下を (0, 0) とする割合にする。"""
    side = next(key for key in VERTICAL if name.startswith(key))
    return HORIZONTAL[name.removeprefix(side)], VERTICAL[side]


def arrange(kind, sizes, area, padding, spacing, columns, align):
    """自動で整列した、子の左下の位置。並べる順は、左から右、上から下とする。

    全体を、余白の内側に align で寄せる。揃えない方向の大きさが違う子も、align で寄せる。
    """
    left, bottom, right, top = padding
    inner = area[0] - left - right, area[1] - bottom - top
    if kind == "Horizontal":
        columns = max(1, len(sizes))
    elif kind == "Vertical":
        columns = 1
    rows = [range(start, min(start + columns, len(sizes))) for start in range(0, len(sizes), columns)]
    widths = [max(sizes[row[column]][0] for row in rows if column < len(row)) for column in range(min(columns, len(sizes)))]
    heights = [max(sizes[index][1] for index in row) for row in rows]
    total = sum(widths) + spacing[0] * (len(widths) - 1), sum(heights) + spacing[1] * (len(heights) - 1)
    at = anchor_point(align)
    start = left + (inner[0] - total[0]) * at[0]
    y = bottom + (inner[1] - total[1]) * at[1] + total[1]
    found = []
    for row, height in zip(rows, heights):
        x = start
        for index, width in zip(row, widths):
            size = sizes[index]
            found.append((x + (width - size[0]) * at[0], y - height + (height - size[1]) * at[1]))
            x += width + spacing[0]
        y -= height + spacing[1]
    return found


def corners(matrix, size):
    """部品の四隅。左下、右下、右上、左上の順。"""
    return [apply(matrix, point) for point in ((0, 0), (size[0], 0), size, (0, size[1]))]


def bounds(matrix, size):
    """回転と拡大の後の、外接矩形。(左, 下, 右, 上)"""
    points = corners(matrix, size)
    return (min(x for x, _ in points), min(y for _, y in points), max(x for x, _ in points), max(y for _, y in points))


def plain(matrix):
    """回転も拡大もしていないか。"""
    return all(abs(value - wanted) < 1e-6 for value, wanted in zip(matrix[:4], IDENTITY))
