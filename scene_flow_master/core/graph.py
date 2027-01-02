"""フロー編集のノード。端子、大きさ、自動の配置を求める。遷移図の PNG と、画面が使う。

座標は、等倍で表示したときのピクセルで、Y は上を正とする。ノードの位置は、左上の角とする。
"""

from dataclasses import dataclass, field
import math

from .flow import MOVES, all_transitions
from .model import elements
from .structure import starts

WIDTH, HEADER, ROW, PADDING = 240, 28, 22, 8
# 縮小した画面の、最大の高さ
PICTURE = 180
GAP = 100, 40
# フロー編集の下地のグリッド。並べ直すときも、これに揃える
GRID = 20
# コンテナの見出しの高さと、中のノードまでの間
TITLE, INSIDE = 40, GRID
# 空のコンテナの枠の大きさ
EMPTY = WIDTH + 2 * INSIDE, 200
EVENTS = dict(Click="押す", LongPress="長押し", Selected="選択", ValueChanged="値の変化", Submit="入力の決定", ItemFocused="項目へ移動",
              ItemSubmit="項目の決定", Focused="カーソル", Shown="表示の完了", Timer="時間", Input="入力", RuntimeEvent="通知", Cancel="キャンセル")
MARKS = dict(OpenCommonDialog="汎用ダイアログ", ShowToast="トースト", GoBack="戻る", CloseLayout="閉じる", CloseDialog="閉じる", CloseAllDialogs="すべて閉じる", Quit="終了",
             GoToState="ステート", CallState="ステート", ReturnState="前のステート", MoveSelection="選んだものを動かす")


@dataclass
class Port:
    """1 つの端子。depth は、分岐とダイアログの結果の深さ。"""

    text: str
    depth: int = 0
    # つながる動作の (action, 移る先) と、それぞれの動作の、きっかけの並びの中での場所
    links: list = field(default_factory=list)
    spots: list = field(default_factory=list)
    # 線を引かない動作の表示
    marks: list = field(default_factory=list)
    start: str | None = None
    # 動作のない Button
    empty: bool = False
    # 部品の ID と、操作の名前。シーンのきっかけでは、部品を None とする
    element: str | None = None
    event: str | None = None
    # 動作を加える並びの、きっかけの並びの中での場所。空なら、きっかけの並びそのもの
    path: tuple = ()
    # タブに対応するレイアウトの端子か、キャンセルの入力の端子か
    fixed: str | None = None


def _follow(model, port, actions, ports):
    """並びの動作を端子につなぎ、分岐と結果の端子を、下に加える。動作を書いていない結果も示す。"""
    for index, item in enumerate(actions):
        spot = *port.path, index
        action = item["action"]
        if action in MARKS:
            port.marks.append(MARKS[action])
        elif action in MOVES:
            port.links.append((action, item[MOVES[action]]))
            port.spots.append(spot)
        inner = ()
        if action == "Branch":
            inner = [(case["name"], case["actions"], (*spot, "cases", number, "actions")) for number, case in enumerate(item["cases"])]
        elif action == "OpenDialog":
            inner = [(_result(model, item["dialog"], name), item["results"].get(name, []), (*spot, "results", name)) for name in _results(model, item)]
        elif action == "OpenCommonDialog":
            inner = [(text, item["results"].get(name, []), (*spot, "results", name)) for name, text in common_results(item)]
        elif action == "RuntimeCall":
            inner = [(name, following, (*spot, "results", name)) for name, following in (item["results"] or {}).items()]
        for name, following, path in inner:
            ports.append(Port(name, port.depth + 1, start=port.start, element=port.element, event=port.event, path=path))
            if action in ("OpenDialog", "OpenCommonDialog") and not following:
                ports[-1].marks.append("閉じるだけ")
            _follow(model, ports[-1], following, ports)


def followed(model, port, actions):
    """port と、その並びの中の分岐と結果の端子。"""
    found = [port]
    _follow(model, port, actions, found)
    return found


def common_results(item):
    """汎用ダイアログの戻り値と、画面に示す名前。"""
    found = [(str(index), f"{index}：{button['text']}".replace("\n", " ")) for index, button in enumerate(item["buttons"])]
    return [*found, ("-1", "-1：外側")] if item["closeOnBackdrop"] else found


def _results(model, item):
    """端子に示す結果。ダイアログが返すものを順に並べ、ダイアログにない名前を後に続ける。"""
    dialog = model.scenes.get(item["dialog"])
    names = [result["id"] for result in dialog.data["results"]] if dialog is not None and dialog.kind == "Dialog" else []
    return [*names, *(name for name in item["results"] if name not in names)]


def _result(model, dialog, id):
    """ダイアログの結果の名前。なければ ID。"""
    items = model.scenes[dialog].data["results"] if dialog in model.scenes and model.scenes[dialog].kind == "Dialog" else ()
    return next((item["name"] for item in items if item["id"] == id and item["name"]), id)


def title(document, element, start, owned=True):
    """端子の見出し。owned なら、ステートのきっかけに、ステートの名前も付ける。"""
    if element is None:
        detail = dict(Timer=f" {start.get('seconds')} 秒", Input=f" {start.get('input')}", RuntimeEvent=f" {start.get('name')}")
        owner = next((state for state in (document.data.get("stateMachine") or {}).get("states", ()) if owned and any(item is start for item in state["triggers"])), None)
        return f"（{f'{owner['name'] or owner['id']}：' if owner else ''}{EVENTS[start['event']]}{detail.get(start['event'], '')}）"
    words = element.get("text")
    name = element["name"] or (words["value"].replace("\n", " ") if isinstance(words, dict) else "") or element["id"]
    return f"{name}：{EVENTS.get(start['event'], start['event'])}"


def ports(model, document, owned=True):
    """1 つのシーンの端子。部品の階層の順、シーンのきっかけの順に並べる。owned は、title に渡す。"""
    found, written = [], {}
    for element, _, start, actions in starts(document):
        written.setdefault(element and element["id"], []).append((element, start, actions))

    def add(items):
        for element, start, actions in items:
            port = Port(title(document, element, start, owned), start=start["id"], empty=not actions, element=element and element["id"], event=start["event"])
            found.append(port)
            _follow(model, port, actions, found)
    for _, element in elements(document):
        items = written.get(element["id"], ())
        add(items)
        if element["type"] == "TabButton" and (element["layout"] is not None or not items):
            opened = [("OpenLayout", element["layout"])] if element["layout"] is not None else []
            found.append(Port(title(document, element, dict(event="Selected")), links=opened, spots=[None] * len(opened),
                              marks=[] if opened else ["レイアウトなし"], element=element["id"], event="Selected", fixed="tab"))
        elif element["type"] == "Button" and not items:
            found.append(Port(title(document, element, dict(event="Click")), empty=True, element=element["id"], event="Click"))
    add(written.get(None, ()))
    if document.kind == "Dialog" and document.data["cancelResult"] is not None:
        found.append(Port("（キャンセル）", marks=[f"閉じる {_result(model, document.id, document.data['cancelResult'])}"], event="Cancel", fixed="cancel"))
    return found


@dataclass
class Node:
    document: object
    ports: list
    layouts: list
    picture: tuple
    size: tuple

    @property
    def rows(self):
        """最初の端子の、上端からの距離。"""
        return HEADER + self.picture[1] + PADDING


def node(model, document):
    area = model.project.data["resolution"]["size"]
    scale = min((WIDTH - 2) / area[0], PICTURE / area[1])
    picture = max(1, round(area[0] * scale)), max(1, round(area[1] * scale))
    found, layouts = ports(model, document), [item["layout"] for item in document.data.get("layouts", ())]
    height = HEADER + picture[1] + PADDING * 2 + ROW * len(found) + (ROW * (1 + len(layouts)) if layouts else 0)
    return Node(document, found, layouts, picture, (WIDTH, height))


def nodes(model):
    return {id: node(model, document) for id, document in model.scenes.items()}


def overridden_links(model):
    """スクリーンが置き換えた線を (スクリーン, レイアウト, きっかけ, 動作, 移る先, 並びの中での場所) で返す。"""
    for screen, document in model.scenes.items():
        for use in document.data.get("layouts", ()):
            for name, actions in use["overrides"].items():
                port, found = Port("", start=name), []
                _follow(model, port, actions, found)
                for item in (port, *found):
                    for (action, target), spot in zip(item.links, item.spots):
                        yield screen, use["layout"], name, action, target, spot


def overrides(model):
    """スクリーンごとに置き換えた遷移を (スクリーン, レイアウト, きっかけ, 動作, 移る先) で返す。"""
    return [(item.screen, item.scene, item.trigger, item.action, item.target) for item in all_transitions(model)
            if item.overridden and item.target is not None and item.action not in MARKS]


def step(height):
    """次のノードまでの縦の間隔。グリッドに揃うように、GAP 以上に広げる。"""
    return math.ceil((height + GAP[1]) / GRID) * GRID


def boxed(items, key, shapes):
    """コンテナの (番号, 内容, 中のもの)。key は、中のものの ID を並べた項目。今はないものは除く。"""
    for index, item in enumerate(items):
        yield index, item, [id for id in item[key] if id in shapes]


def containers(model, shapes):
    """フロー編集の、コンテナの (番号, 内容, 中のシーン)。"""
    return boxed(model.view.data["containers"], "scenes", shapes)


def frame(item, members, shapes, places):
    """開いたコンテナの枠の (左, 上, 横幅, 縦幅)。決めた大きさから中のノードがはみ出すときは、広げる。"""
    own = (*map(float, item["position"]), *map(float, item["size"] or EMPTY))
    if not members:
        return own
    left, top, wide, tall = fitted(members, shapes, places)
    if item["size"] is None:
        return left, top, wide, tall
    right, bottom = max(left + wide, own[0] + own[2]), min(top - tall, own[1] - own[3])
    left, top = min(left, own[0]), max(top, own[1])
    return left, top, right - left, top - bottom


def fitted(members, shapes, places):
    """中のノードが、ちょうど収まる枠。"""
    boxes = [(*places[id], *shapes[id].size) for id in members]
    left, top = min(box[0] for box in boxes) - INSIDE, max(box[1] for box in boxes) + INSIDE + TITLE
    return left, top, max(x + wide for x, _, wide, _ in boxes) + INSIDE - left, top - min(y - tall for _, y, _, tall in boxes) + INSIDE


def corners(model):
    """すべてのコンテナの、枠の左上の角。保存する形とする。"""
    shapes = nodes(model)
    spots = places(model, shapes)
    return box_corners(containers(model, shapes), shapes, spots)


def box_corners(boxes, shapes, spots):
    return [[round(value) for value in frame(item, members, shapes, spots)[:2]] for _, item, members in boxes]


def arranged(model, shapes=None):
    """すべてのノードの位置。"""
    return arrangement(model, shapes)[0]


def arrangement(model, shapes=None):
    """すべてのノードの位置と、空か、大きさを決めたコンテナの {番号: 位置}。開始スクリーンからの、遷移の回数ごとに、左から右へ並べる。コンテナは、中を並べてから、1 つのまとまりとして扱う。"""
    shapes = shapes or nodes(model)
    near = {id: [] for id in shapes}
    for id, item in shapes.items():
        near[id] += [target for port in item.ports for _, target in port.links] + item.layouts
    for _, layout, _, _, target in overrides(model):
        if layout in near:
            near[layout].append(target)
    first = model.project.data["startScreen"]
    # たどり着けないものは、スクリーン、レイアウト、ダイアログの順に、後ろへ続ける
    kinds = ("Screen", "Layout", "Dialog")
    rest = sorted(shapes, key=lambda id: (id != first, kinds.index(shapes[id].document.kind), id))
    return arranged_boxes(shapes, near, rest, first, containers(model, shapes))


def arranged_boxes(shapes, near, rest, first, boxes):
    """near のつながりに沿って、rest の順に並べた位置と、空か、大きさを決めたコンテナの {番号: 位置}。"""
    near, rest = dict(near), list(rest)
    sizes, owner, inner, blank, sized = {id: item.size for id, item in shapes.items()}, {id: id for id in shapes}, {}, {}, set()
    for index, item, members in boxes:
        if not members:
            sizes[index], near[index], owner[index] = tuple(item["size"] or EMPTY), [], index
            rest.append(index)
            continue
        spots = lay(sizes, near, [id for id in rest if id in members], first)
        inner[index] = spots
        owner |= dict.fromkeys(members, index)
        near[index] = [target for id in members for target in near[id]]
        sizes[index] = tuple(map(max, fitted(members, shapes, spots)[2:], item["size"] or (0, 0)))
        if item["size"]:
            sized.add(index)
    near = {key: [owner[target] for target in targets if target in owner] for key, targets in near.items()}
    found = {}
    for key, (x, y) in lay(sizes, near, list(dict.fromkeys(owner[id] for id in rest)), owner.get(first)).items():
        if key in shapes or key in inner:
            found |= {id: (x + INSIDE + left, y - INSIDE - TITLE + top) for id, (left, top) in inner[key].items()} if key in inner else {key: (x, y)}
        if key in sized or key not in shapes and key not in inner:
            blank[key] = x, y
    return found, blank


def lay(sizes, near, rest, first):
    """rest のものを、つながりに沿って並べた位置。左上を (0, 0) とする。"""
    known, levels, seen = set(rest), [], set()
    for start in rest:
        now = [] if start in seen else [start]
        level = 0 if start == first else len(levels)
        while now:
            seen.update(now)
            if level == len(levels):
                levels.append([])
            levels[level] += now
            now = [id for id in dict.fromkeys(target for id in now for target in near[id]) if id in known and id not in seen]
            level += 1
    # 縦に長い列は、右の列へ折り返す。全体が、横長の長方形に近くなる大きさを目安とする
    whole = sum((sizes[id][1] + GAP[1]) * (sizes[id][0] + GAP[0]) for id in rest)
    limit = max(900, (whole / 1.6) ** 0.5)
    columns = []
    for level in levels:
        columns.append([])
        y = 0
        for id in level:
            if y and y + sizes[id][1] > limit:
                columns.append([])
                y = 0
            columns[-1].append((id, y))
            y += step(sizes[id][1])
    # 横に長くなりすぎるときは、続きを下の段に並べる
    most = max(6 * (WIDTH + GAP[0]), round(limit * 1.6 / (WIDTH + GAP[0])) * (WIDTH + GAP[0]))
    places, top, left, low = {}, 0, 0, 0
    for column in columns:
        wide = max(sizes[id][0] for id, _ in column) + GAP[0]
        if left and left + wide > most:
            top, left, low = top + low + GAP[1], 0, 0
        places |= {id: (left, -top - y) for id, y in column}
        left += wide
        low = max(low, *(y + step(sizes[id][1]) for id, y in column))
    return places


def places(model, shapes=None):
    """表示する位置。決めていないノードは、自動で並べたものを、決めたノードの下に置く。"""
    shapes = shapes or nodes(model)
    known = {id: tuple(map(float, item["position"])) for id, item in model.view.data["nodes"].items() if id in shapes}
    return filled_places(shapes, known, lambda: arranged(model, shapes))


def filled_places(shapes, known, arrange):
    """known にないノードを、arrange の並びのまま、決めたノードの下に置いた位置。"""
    if len(known) == len(shapes):
        return known
    found = arrange()
    if not known:
        return found
    left = min(x for x, _ in known.values())
    bottom = min(y - shapes[id].size[1] for id, (_, y) in known.items()) - GAP[1]
    free = {id: place for id, place in found.items() if id not in known}
    corner = min(x for x, _ in free.values()), max(y for _, y in free.values())
    return known | {id: (left + x - corner[0], bottom + y - corner[1]) for id, (x, y) in free.items()}
