"""ステートの遷移図のノード。端子、大きさ、自動の配置を求める。遷移図の PNG と、画面が使う。

座標は、フロー編集と同じとする。端子も、フロー編集と同じものを使い、つながる先だけを、ステートに替える。
"""

from dataclasses import dataclass, replace

from . import graph, states
from .flow import MOVES
from .structure import starts

ARROWS = "GoToState", "CallState"


@dataclass
class Port(graph.Port):
    """ステートの端子。links は (動作, 移る先のステート) とする。

    scene は、きっかけのあるシーン。スクリーンが上書きした、レイアウトの動作では、screen を、そのスクリーンとする。
    """

    scene: str = ""
    screen: str | None = None
    # 「前のステートに戻る」動作があるか
    back: bool = False


@dataclass
class Node:
    state: dict
    ports: list
    picture: tuple
    size: tuple

    @property
    def rows(self):
        """最初の端子の、上端からの距離。"""
        return graph.HEADER + self.picture[1] + graph.PADDING


def actions_at(actions, path):
    """きっかけの並びの中の、場所が示す並び。書いていなければ、空とする。"""
    for key in path:
        if isinstance(actions, dict) and key not in actions:
            return []
        actions = actions[key]
    return actions


def _port(model, scene, screen, port, actions):
    """線は、ステートへ移る動作だけとし、シーンへ移る動作は、出口の名前で示す。"""
    links, spots, marks, back = [], [], [], False
    for index, item in enumerate(actions_at(actions, port.path)):
        kind = item["action"]
        if kind in ARROWS:
            links.append((kind, item["state"]))
            spots.append((*port.path, index))
        elif kind == "ReturnState":
            marks.append("戻る")
            back = True
        elif kind in graph.MARKS:
            marks.append({"GoBack": "▶ 前のスクリーン"}.get(kind, graph.MARKS[kind]))
        elif kind in MOVES:
            target = item[MOVES[kind]]
            marks.append(f"▶ {model.scenes[target].data['name'] or target}" if target in model.scenes else str(target))
    # 結果に動作がないときの表示は、そのまま使う
    marks = marks or [text for text in port.marks if text in ("閉じるだけ", "レイアウトなし")]
    if port.fixed == "tab" and port.links:
        target = port.links[0][1]
        marks = [f"▶ {model.scenes[target].data['name'] or target}" if target in model.scenes else str(target)]
    names = {name: getattr(port, name) for name in ("text", "depth", "start", "empty", "element", "event", "path", "fixed")}
    return Port(**names, links=links, spots=spots, marks=marks, scene=scene, screen=screen, back=back)


def _outer(model, document):
    """スクリーンが上書きした、レイアウトの動作の端子。どのステートでも使える。"""
    result = []
    for use in document.data.get("layouts", ()):
        layout = model.scenes.get(use["layout"])
        if layout is None or layout.kind != "Layout" or not use["overrides"]:
            continue
        for element, _, start, _ in starts(layout):
            if start["id"] in use["overrides"]:
                actions = use["overrides"][start["id"]]
                found = graph.followed(model, graph.Port(graph.title(layout, element, start), start=start["id"], empty=not actions, element=element and element["id"], event=start["event"]), actions)
                result += [_port(model, layout.id, document.id, port, actions) for port in found]
    return result


def nodes(model, document):
    area = model.project.data["resolution"]["size"]
    scale = min((graph.WIDTH - 2) / area[0], graph.PICTURE / area[1])
    picture = tuple(max(1, round(value * scale)) for value in area)
    written = {start["id"]: actions for _, _, start, actions in starts(document)}
    every = [_port(model, document.id, None, port, written.get(port.start, [])) for port in graph.ports(model, document, False) if port.fixed != "cancel"]
    outer, result = _outer(model, document), {}
    for state in states.machine(document)["states"]:
        shape = states.settled(document, state["id"], alone=True)
        shown, own = {element["id"] for element in states.shown_elements(shape, False)}, {start["id"] for start in shape.data["triggers"]}
        found = [replace(port) for port in every if (port.element in shown if port.element is not None else port.start in own)] + [replace(port) for port in outer]
        result[state["id"]] = Node(state, found, picture, (graph.WIDTH, graph.HEADER + picture[1] + graph.PADDING * 2 + graph.ROW * len(found)))
    return result


@dataclass
class Arrow:
    """ステートから、ほかのステートへの 1 本の線。words は、移る理由とする（操作、分岐の行き先、ダイアログの結果の順）。"""

    source: str
    target: str
    action: str
    words: tuple


def arrows(model, document):
    """今あるステートの間の線を、ステートと端子の順に返す。自分へ移るものは除く。"""
    shapes, found = nodes(model, document) if states.machine(document) else {}, []
    for id, item in shapes.items():
        words = ()
        for port in item.ports:
            words = *words[:port.depth], port.text
            found += [Arrow(id, target, action, words) for action, target in port.links if target in shapes and target != id]
    return found


def containers(model, document, shapes):
    """このシーンの、コンテナの (番号, 内容, 中のステート)。"""
    return graph.boxed(model.view.data["stateContainers"].get(document.id, ()), "states", shapes)


def corners(model, document):
    """すべてのコンテナの、枠の左上の角。保存する形とする。"""
    shapes = nodes(model, document)
    return graph.box_corners(containers(model, document, shapes), shapes, places(model, document, shapes))


def arranged(model, document, shapes=None):
    """すべてのノードの位置。"""
    return arrangement(model, document, shapes)[0]


def arrangement(model, document, shapes=None):
    """最初のステートからの、遷移の回数ごとに、左から右へ並べた位置と、空か、大きさを決めたコンテナの {番号: 位置}。"""
    shapes = shapes or nodes(model, document)
    first = states.machine(document)["initial"]
    near = {id: [target for port in item.ports for _, target in port.links if target in shapes] for id, item in shapes.items()}
    return graph.arranged_boxes(shapes, near, sorted(shapes, key=lambda id: id != first), first, containers(model, document, shapes))


def places(model, document, shapes=None):
    """表示する位置。決めていないノードは、自動で並べたものを、決めたノードの下に置く。"""
    shapes = shapes or nodes(model, document)
    known = {id: tuple(map(float, item["position"])) for id, item in model.view.data["stateNodes"].get(document.id, {}).items() if id in shapes}
    return graph.filled_places(shapes, known, lambda: arranged(model, document, shapes))
