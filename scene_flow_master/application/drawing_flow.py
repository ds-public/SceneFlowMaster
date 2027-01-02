"""遷移図の PNG。フロー編集と同じ、ノードと線で示す。"""

from pathlib import Path

from PIL import Image, ImageDraw

from ..core import graph, state_graph, states
from ..core.painting import CLEAR
from ..core.text import Face, shorten
from . import queries, rendering

FONT = Path(__file__).resolve().parents[1] / "fonts/MPLUS1-Regular.ttf"
COLORS = dict(Screen="#4C8DFF", Layout="#35B889", Dialog="#E79A3C")
LABELS = dict(Screen="スクリーン", Layout="レイアウト", Dialog="ダイアログ")
# ステートのノードと、移り方ごとの線
STATE, MOVES = "#7A6FE0", dict(GoToState="#4C8DFF", CallState="#F0B429")
# 端子の右に示す、移り方
WAYS = dict(GoToState="Goto", CallState="Call")
# コンテナの枠と、その地
GROUP, GROUP_BODY = "#8E63D9", "#2B2540"
BACK, BODY, EDGE, WORDS, QUIET = "#1B1E24", "#2A2F38", "#4A5160", "#E8EBF0", "#8D95A3"
MARGIN = 60
# 縮小する前の、最大の辺
MOST = 8192
# 線を滑らかにするための倍率
FINE = 2


def _curve(start, end):
    """端子から右に出て、ノードの左に入る曲線。"""
    pull = max(50, abs(end[0] - start[0]) / 2) if end[0] >= start[0] else min(260, 80 + (start[0] - end[0]) / 4)
    points = [start, (start[0] + pull, start[1]), (end[0] - pull, end[1]), end]
    found = []
    for step in range(41):
        t = step / 40
        weights = (1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3
        found.append(tuple(sum(weight * point[axis] for weight, point in zip(weights, points)) for axis in (0, 1)))
    return found


def _dashes(points, on, off):
    """曲線を、一定の長さの破線に分ける。"""
    now, left, drawing = [points[0]], on, True
    for before, after in zip(points, points[1:]):
        length = ((after[0] - before[0]) ** 2 + (after[1] - before[1]) ** 2) ** 0.5
        spent = 0
        while length - spent > left:
            spent += left
            spot = tuple(a + (b - a) * spent / length for a, b in zip(before, after))
            if drawing:
                yield [*now, spot]
            now, drawing = [spot], not drawing
            left = on if drawing else off
        left -= length - spent
        now.append(after)
    if drawing and len(now) > 1:
        yield now


class _Sheet:
    def __init__(self, size):
        self.image = Image.new("RGB", size, BACK)
        self.draw = ImageDraw.Draw(self.image)
        raw = FONT.read_bytes()
        self.faces = {name: Face(raw, name) for name in (11, 13, 15)}

    def words(self, x, y, text, color=WORDS, size=13, width=None, right=False):
        """y は、行の中央。"""
        face = self.faces[size]
        if width is not None:
            text = shorten(face, text, width)
        mask, side = face.mask(text)
        x = round(x - (face.advance(text) if right else 0)) - side
        self.image.paste(color, (x, round(y - mask.height / 2)), mask)
        return face.advance(text)


def _thumbnail(image, size):
    back = Image.new("RGBA", size, "#14161A")
    back.alpha_composite(image.resize(size, Image.Resampling.BOX if image.width > size[0] else Image.Resampling.NEAREST))
    return back.convert("RGB")


def draw(project, pictures=None):
    """pictures は、すでに描いたシーンの画像。"""
    model = project.model
    shapes = graph.nodes(model)
    places, notes = graph.places(model, shapes), model.view.data["notes"]
    boxes = [(*places[id], *item.size) for id, item in shapes.items()] + [
        (*map(float, item["position"]), *map(float, item["size"])) for item in notes]
    frames = [(item, graph.frame(item, members, shapes, places)) for _, item, members in graph.containers(model, shapes)]
    boxes += [box for _, box in frames]
    if not boxes:
        boxes = [(0, 0, 200, 40)]
    left, top = min(box[0] for box in boxes) - MARGIN, max(box[1] for box in boxes) + MARGIN
    size = [round(max(x + w for x, _, w, _ in boxes) + MARGIN - left), round(top - min(y - h for _, y, _, h in boxes) + MARGIN)]
    corner = {id: (round(x - left), round(top - y)) for id, (x, y) in places.items()}
    sheet = _Sheet(size)
    _frames(sheet, frames, left, top)
    for item in notes:
        x, y = round(float(item["position"][0]) - left), round(top - float(item["position"][1]))
        w, h = map(round, map(float, item["size"]))
        sheet.draw.rectangle((x, y, x + w, y + h), fill="#3A3626", outline="#6B6340")
        for row, line in enumerate(item["text"].split("\n")):
            sheet.words(x + 8, y + 16 + 20 * row, line, "#F2E6B0", width=w - 16)
    _lines(sheet, model, shapes, corner)
    for id, item in shapes.items():
        _node(sheet, project, item, corner[id], pictures)
    for (x, y), text in sheet.tags:
        width = sheet.faces[11].advance(text) + 8
        sheet.draw.rectangle((x, y - 8, x + width, y + 8), fill="#40464F")
        sheet.words(x + 4, y, text, size=11)
    image = sheet.image
    if max(image.size) > MOST:
        image.thumbnail((MOST, MOST), Image.Resampling.BOX)
    return image


def _frames(sheet, frames, left, top):
    """コンテナの枠。折り畳んでいても、開いた姿で描く。"""
    for item, (x, y, w, h) in frames:
        x, y, w, h = round(x - left), round(top - y), round(w), round(h)
        sheet.draw.rectangle((x, y, x + w, y + h), fill=GROUP_BODY, outline=GROUP, width=2)
        sheet.draw.rectangle((x, y, x + w, y + graph.TITLE - 1), fill=GROUP)
        sheet.words(x + 10, y + graph.TITLE / 2, item["name"] or "コンテナ", "#FFFFFF", 15, w - 20)


def _lines(sheet, model, shapes, corner):
    """線は、ノードの後ろに描く。"""
    ends, sheet.tags = [], []
    for id, item in shapes.items():
        x, y = corner[id]
        for row, port in enumerate(item.ports):
            for action, target in port.links:
                ends.append((action, (x + item.size[0], y + item.rows + graph.ROW * (row + 0.5)), target, False))
    counts = {}
    for screen, layout, trigger, action, target in graph.overrides(model):
        item, (x, y) = shapes[layout], corner[layout]
        row = next((row for row, port in enumerate(item.ports) if port.start == trigger), 0)
        spot = x + item.size[0], y + item.rows + graph.ROW * (row + 0.5)
        ends.append((action, spot, target, True))
        number = counts[spot] = counts.get(spot, -1) + 1
        sheet.tags.append(((spot[0] + 10, spot[1] - 18 * number), model.scenes[screen].data["name"] or screen))
    for action, start, target, changed in dict.fromkeys(ends):
        if target not in corner:
            continue
        width, color = 4 if action == "GoToScreen" else 2, COLORS[shapes[target].document.kind]
        end = corner[target][0] - 1, corner[target][1] + graph.HEADER / 2
        _arrow(sheet, start, end, color, width, changed)


def _arrow(sheet, start, end, color, width=2, dashed=False, both=False, straight=False):
    """start から end への矢印。both なら、両端に矢印を付け、straight なら、直線とする。"""
    points = [start, (end[0] - 8, end[1])] if straight else _curve((start[0] + 8 * both, start[1]), (end[0] - 8, end[1]))
    low = [int(min(point[axis] for point in points)) - 16 for axis in (0, 1)]
    area = [int(max(point[axis] for point in points)) + 16 - low[axis] for axis in (0, 1)]
    mask = Image.new("L", [value * FINE for value in area])
    pen = ImageDraw.Draw(mask)
    for part in _dashes(points, 9, 6) if dashed else [points]:
        pen.line([((x - low[0]) * FINE, (y - low[1]) * FINE) for x, y in part], fill=255, width=width * FINE, joint="curve")
    for spot, way in ((end, 1), *(((start, -1),) if both else ())):
        x, y = (spot[0] - low[0]) * FINE, (spot[1] - low[1]) * FINE
        pen.polygon([(x, y), (x - 11 * FINE * way, y - 6 * FINE), (x - 11 * FINE * way, y + 6 * FINE)], fill=255)
    sheet.image.paste(color, tuple(low), mask.resize(area, Image.Resampling.BOX))


def draw_states(project, scene, pictures=None):
    """1 つのシーンの、ステートの遷移図。pictures は、すでに描いたステートの画像。"""
    model, document = project.model, queries.with_states(project, scene)
    shapes = state_graph.nodes(model, document)
    places = state_graph.places(model, document, shapes)
    frames = [(item, graph.frame(item, members, shapes, places)) for _, item, members in state_graph.containers(model, document, shapes)]
    boxes = [(*places[id], *item.size) for id, item in shapes.items()] + [box for _, box in frames]
    left, top = min(box[0] for box in boxes) - MARGIN, max(box[1] for box in boxes) + MARGIN
    sheet = _Sheet((round(max(x + w for x, _, w, _ in boxes) + MARGIN - left), round(top - min(y - h for _, y, _, h in boxes) + MARGIN)))
    _frames(sheet, frames, left, top)
    corner, first = {id: (round(x - left), round(top - y)) for id, (x, y) in places.items()}, states.machine(document)["initial"]
    for id, item in shapes.items():
        x, y = corner[id]
        for index, port in enumerate(item.ports):
            for action, target in port.links:
                if target in corner:
                    end = corner[target]
                    _arrow(sheet, (x + item.size[0], y + item.rows + graph.ROW * (index + 0.5)), (end[0] - 1, end[1] + graph.HEADER / 2),
                           MOVES[action], both=action == "CallState")
    x, y = corner[first]
    _arrow(sheet, (x - MARGIN + 14, y + graph.HEADER / 2), (x - 1, y + graph.HEADER / 2), WORDS, straight=True)
    sheet.draw.ellipse((x - MARGIN + 8, y + graph.HEADER / 2 - 6, x - MARGIN + 20, y + graph.HEADER / 2 + 6), fill=WORDS)
    for id, item in shapes.items():
        (x, y), (width, height), state = corner[id], item.size, item.state
        sheet.draw.rectangle((x, y, x + width - 1, y + height - 1), fill=BODY, outline=STATE if id == first else EDGE, width=2 if id == first else 1)
        sheet.draw.rectangle((x, y, x + width - 1, y + graph.HEADER - 1), fill=STATE)
        note = "  ".join(filter(None, ("▶ 最初" if id == first else "", id if state["name"] else "")))
        used = sheet.words(x + width - 8, y + graph.HEADER / 2, note, "#FFFFFF", 11, width // 2, True) + 8 if note else 0
        sheet.words(x + 8, y + graph.HEADER / 2, state["name"] or id, "#FFFFFF", 15, width - 16 - used)
        image = pictures[id] if pictures else rendering.Scenery(project, scene, state=id).image()
        sheet.image.paste(_thumbnail(image, item.picture), (x + (width - item.picture[0]) // 2, y + graph.HEADER))
        middle = y + item.rows + graph.ROW / 2
        for port in item.ports:
            kind = port.links[0][0] if port.links else None
            marks = "、".join(dict.fromkeys([*(WAYS[action] for action, _ in port.links), *port.marks])) or ("動作なし" if port.empty else "")
            used = sheet.words(x + width - 14, middle, marks, MOVES.get(kind, QUIET), 11, 110, True) + 8 if marks else 0
            indent = 10 + 14 * port.depth
            sheet.words(x + indent, middle, ("└ " if port.depth else "") + port.text, QUIET if port.empty else WORDS, 13, width - indent - 16 - used)
            if kind or not marks or port.empty:
                sheet.draw.ellipse((x + width - 6, middle - 5, x + width + 4, middle + 5), fill=MOVES[kind] if kind else EDGE if port.empty else BODY, outline=WORDS if kind else QUIET)
            middle += graph.ROW
    image = sheet.image
    if max(image.size) > MOST:
        image.thumbnail((MOST, MOST), Image.Resampling.BOX)
    return image


def _node(sheet, project, item, place, pictures):
    document, (x, y), (width, height) = item.document, place, item.size
    pen, color, model = sheet.draw, COLORS[document.kind], project.model
    first = document.id == model.project.data["startScreen"]
    pen.rectangle((x, y, x + width - 1, y + height - 1), fill=BODY, outline=color if first else EDGE, width=2 if first else 1)
    pen.rectangle((x, y, x + width - 1, y + graph.HEADER - 1), fill=color)
    # 画像にはマウスを重ねられないので、画面と違い、ID も書く
    name = document.data["name"]
    note = "  ".join(filter(None, ("▶ 開始" if first else "", document.id if name else "")))
    used = sheet.words(x + width - 8, y + graph.HEADER / 2, note, "#FFFFFF", 11, width // 2, True) + 8 if note else 0
    sheet.words(x + 8, y + graph.HEADER / 2, name or document.id, "#FFFFFF", 15, width - 16 - used)
    sheet.image.paste(_thumbnail(pictures[document.id] if pictures else rendering.Scenery(project, document.id).image(), item.picture),
                      (x + (width - item.picture[0]) // 2, y + graph.HEADER))
    middle = y + item.rows + graph.ROW / 2
    for port in item.ports:
        marks = "、".join(dict.fromkeys(port.marks)) or ("動作なし" if port.empty else "")
        used = sheet.words(x + width - 14, middle, marks, QUIET, 11, 110, True) + 8 if marks else 0
        indent = 10 + 14 * port.depth
        sheet.words(x + indent, middle, ("└ " if port.depth else "") + port.text, QUIET if port.empty else WORDS, 13,
                    width - indent - 16 - used)
        spot = (x + width - 6, middle - 5, x + width + 4, middle + 5)
        targets = [COLORS[model.scenes[target].kind] for _, target in port.links if target in model.scenes]
        if targets or not marks or port.empty:
            pen.ellipse(spot, fill=targets[0] if targets else EDGE if port.empty else BODY, outline=WORDS if targets else QUIET)
        middle += graph.ROW
    if item.layouts:
        pen.line((x + 8, middle - graph.ROW / 2 + 4, x + width - 9, middle - graph.ROW / 2 + 4), fill=EDGE)
        sheet.words(x + 10, middle + 4, "使うレイアウト", QUIET, 11)
        for use in document.data["layouts"]:
            middle += graph.ROW
            name = model.scenes[use["layout"]].data["name"] if use["layout"] in model.scenes else ""
            sheet.words(x + 24, middle, (name or use["layout"]) + ("" if use["initial"] else "（最初は非表示）"), COLORS["Layout"], 13, width - 34)
