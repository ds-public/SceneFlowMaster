"""コンソール操作の、カーソルの移動先。documents/02-Specification.md 第 5.4 節。"""

from dataclasses import dataclass

from . import layout

# 操作を持つ種類
OPERABLE = {"Button", "TabButton", "CheckBox", "RadioButton", "Slider", "TextInput", "DropDown", "ListView"}
DIRECTIONS = ("Up", "Down", "Left", "Right")


@dataclass(eq=False)
class Spot:
    """カーソルを合わせられる部品。リストは、全体で 1 つとする。"""

    scene: str
    node: object
    # (左, 下, 右, 上)
    box: tuple
    order: int

    @property
    def key(self):
        return self.node.key


def holder(node):
    """プレハブの中の部品を、シーンに置いたもの。直接置いた部品か、ひな形から並べたタブなら、それ自身。"""
    while not (node.direct or node.copy and node.parent.direct):
        node = node.parent
    return node


def front(scenes, document=lambda shown: shown):
    """奥から並べたスクリーンとレイアウトのうち、操作が届くもの。奥への入力を止めるレイアウトから手前とする。"""
    blocks = [index for index, shown in enumerate(scenes) if document(shown).data.get("blocksInput")]
    return scenes[blocks[-1]:] if blocks else scenes


def solid(node):
    """部品に当たらなくても、後ろへのポインター操作を止める、塗った土台か。"""
    return node.element["type"] in ("Panel", "ScrollArea", "TabView") and bool(node.look["image"] or not node.look["background"].startswith("#00"))


def group_of(node):
    """タブとラジオボタンの、1 つだけを選ぶグループ。タブビューの中では、そのタブビューとする。"""
    parent = node.parent
    return ("TabView", parent.key) if parent is not None and parent.element["type"] == "TabView" else ("group", node.element["group"])


def in_list(node):
    while node := node.parent:
        if node.element["type"] == "ListView":
            return True
    return False


def spots(stages):
    """カーソルを合わせられる部品を、階層の順に返す。"""
    found = []
    for stage in stages:
        for node in stage.walk():
            element = node.element
            if element["type"] in OPERABLE and node.enabled and not node.frozen and element["focusable"] and holder(node).element["focusable"] \
                    and not in_list(node) and (element["type"] != "ListView" or node.children):
                box = tuple(round(value, 3) for value in layout.bounds(node.matrix, node.size))
                found.append(Spot(stage.document.id, node, box, len(found)))
    return found


def first(found):
    """最も上、同じ高さなら左の部品。"""
    return min(found, key=lambda spot: (-spot.box[3], spot.box[0], spot.order), default=None)


def named(found, scene, name):
    """部品の ID で指定した場所。プレハブなら、その中の最初のもの。"""
    return next((spot for spot in found if spot.scene == scene and (spot.key == name or spot.key.startswith(f"{name}/"))), None)


def _along(box, direction):
    """進む向きを正とする (手前, 奥, 横の始まり, 横の終わり)。"""
    left, bottom, right, top = box
    return dict(Right=(left, right, bottom, top), Left=(-right, -left, bottom, top),
                Up=(bottom, top, left, right), Down=(-top, -bottom, left, right))[direction]


def auto(found, now, direction, wrap=False):
    """最も近い部品。"""
    near, far, low, high = _along(now.box, direction)
    center, middle = near + far, low + high
    best = wrapped = None
    for spot in found:
        if spot is now:
            continue
        start, end, bottom, top = _along(spot.box, direction)
        side = max(0, bottom - high, low - top)
        if start + end > center:
            key = max(0, start - far) + side * 3, abs(bottom + top - middle), spot.order
            if best is None or key < best[0]:
                best = key, spot
        elif wrap and best is None and end <= near:
            # 横に並んだだけの部品へは移らない。完全に反対側にあるものだけを候補とする
            key = side, start + end, spot.order
            if wrapped is None or key < wrapped[0]:
                wrapped = key, spot
    found = best or wrapped
    return found and found[1]


def move(found, now, direction, wrap=False):
    """移動先。なければ None。"""
    way, outer = now.node.element["navigation"][direction.lower()], holder(now.node)
    prefix = now.key.rpartition("/")[0]
    if way == "Auto" and outer is not now.node:
        # プレハブの中に移動先があれば、それを使う。端では、置いた側の指定に従う
        inside = auto([spot for spot in found if spot.scene == now.scene and spot.key.startswith(prefix + "/")], now, direction)
        if inside:
            return inside
        way, prefix = outer.element["navigation"][direction.lower()], ""
    if way == "None":
        return None
    if way != "Auto":
        target = named(found, way["scene"], way["element"]) if isinstance(way, dict) else \
            named(found, now.scene, f"{prefix}/{way}" if prefix else way)
        if target:
            return target
    return auto(found, now, direction, wrap)


def slides(node):
    """方向の入力を、部品が自分で使う向き。"""
    if node.element["type"] != "Slider":
        return ()
    return ("Left", "Right") if node.element["direction"] == "Horizontal" else ("Down", "Up")


def closed(node):
    """リストの外へ移れない向き。端で止まるか、繰り返すリストでは、動かす向きとする。"""
    element = node.element
    if element["type"] != "ListView" or element["edge"] == "Exit":
        return ()
    return ("Up", "Down") if element["direction"] == "Vertical" else ("Left", "Right")


def reachable(found, start, wraps):
    """start から、方向の入力だけで届く部品。"""
    seen, waiting = {start}, [start]
    while waiting:
        now = waiting.pop()
        for direction in DIRECTIONS:
            if direction not in slides(now.node) + closed(now.node):
                spot = move(found, now, direction, wraps[now.scene])
                if spot and spot not in seen:
                    seen.add(spot)
                    waiting.append(spot)
        if len(seen) == len(found):
            break
    return seen
