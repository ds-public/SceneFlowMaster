"""シーンを、描く順に並べた部品に展開する。自動の整列、プレハブ、リストの項目を含む。

プレビューが変える内容は live で渡す。キーは部品の名前で、値は次の項目を持てる。
- states: 加える状態。values: 置き換える項目。scroll: 動かした量（右と下が正）
- was: 変わる前の状態と、変わってからの時間（ミリ秒）。スタイルの stateDuration の間、見た目を混ぜる
- tween: position、rotation、scale、opacity、color
- veiled: 場所を空けたまま、子とともに見えなくする（シーン編集で使う）
部品の名前は、シーンの部品では ID、プレハブの中では 親/ID、リストの項目では 親#番号/ID とする。
"""

from dataclasses import dataclass, field

from . import guiding, layout
from .dataset import LISTS, filled_prefab, still, tabled
from .looks import look, mixed
from .structure import fits

SELECTED = dict(TabButton="selected", RadioButton="selected", CheckBox="checked")
# スクロールバーの太さ
BAR = 4


@dataclass(eq=False)
class Node:
    key: str
    element: dict
    size: tuple
    matrix: tuple
    look: dict
    opacity: float
    enabled: bool
    # 切り抜く範囲。(行列, 大きさ) の組
    clips: tuple = ()
    parent: "Node | None" = None
    path: tuple = ()
    children: list = field(default_factory=list)
    # 親の整列で位置が決まるか、スクロールする内容の中か、シーンに直接置いたものか
    arranged: bool = False
    scrolled: bool = False
    direct: bool = True
    # タブビューのひな形から並べたタブの番号と、ひな形を写したもの（2 つ目から後）か
    number: int | None = None
    copy: bool = False
    # ステートが、見た目を変えずに操作を止めているか
    frozen: bool = False
    # 消えていく途中で、消え始めたときの内容を示しているか
    stale: bool = False
    content: tuple | None = None
    offset: tuple = (0.0, 0.0)
    # 子を置く (行列, 広さ)
    inner: tuple = ()
    colors: tuple = ()
    # 見た目に使った状態
    states: frozenset = frozenset()

    def walk(self):
        yield self
        for child in self.children:
            yield from child.walk()


def listed_tabs(element, hidden=False):
    """子の (部品, ひな形から並べた番号, 無効か)。並べるもとが中身でなければ、見本か行の数だけ、ひな形を並べる。

    見本がなければ、ひな形をそのまま示す。テーブルの行がないときは、hidden の場合だけ、ひな形を示す。
    """
    children = element["children"]
    if element["type"] != "TabView" or element["data"] is None or not children or not element["sampleItems"] and (hidden or not element.get("listed")):
        return [(item, None, False) for item in children]
    first = children[0]
    return [(first | dict(text=first["text"] | dict(value=item["text"]), data=None, selected=item.get("selected", first["selected"] and number == 0)), number, item["state"] == "Disabled")
            for number, item in enumerate(element["sampleItems"])]


def shown_values(element, given={}):
    """見本の値を、表示する項目に当てはめた部品。given は、見本より優先する、確認用データの値。"""
    data = element["data"]
    if data is None or "from" in data:
        return element
    value, kind = data["sample"], element["type"]
    if data["key"] in given and fits(data["valueType"], given[data["key"]]):
        value = given[data["key"]]
    if value is None:
        return element
    text = data["format"].replace("{value}", str(value))
    if isinstance(value, bool):
        return element | {SELECTED[kind]: value} if kind in SELECTED else element
    if "text" in element:
        return element | dict(text=element["text"] | dict(value=text))
    if kind == "Image" and data["valueType"] == "Image":
        return element | dict(image=value)
    if kind in ("Slider", "ProgressBar") and data["valueType"] in ("Integer", "Number"):
        return element | dict(value=min(max(value, element["min"]), element["max"]))
    if kind == "TextInput":
        return element | dict(value=text)
    return element


class Stage:
    """1 つの文書を、area の広さに展開したもの。nodes は、シーンの直下の部品。hidden なら、表示しない部品も含める。device は、入力ガイドアイコンに使う機器。

    source は、テーブルの値と選んだもの。省くと、この文書だけを示すときの、始めの内容とする。past は、消えていく途中の部品に使う、前の内容。
    """

    def __init__(self, model, document, area, live=None, hidden=False, device=None, source=None, past=None):
        self.source = source or still(model, [document])
        self.past = past or self.source
        self.model, self.document, self.live, self.hidden = model, document, live or {}, hidden
        self.area, self.device, self.guides = tuple(map(float, area)), device or guiding.Device(), []
        self.matrix = layout.IDENTITY
        data = document.data
        if document.kind == "Toast":
            rect = layout.numbers(data["rect"])
            size = layout.size_of(rect, self.area)
            self.matrix, self.area = layout.local(rect, size, layout.origin_of(rect, self.area)), size
        if document.kind == "Prefab":
            root = layout.numbers(data["root"]["rect"])
            self.area = tuple(max(0.0, value) for value in root["sizeDelta"])
            self.nodes = [self._node(data["root"], ("root",), None, "", self.matrix, self.area, whole=True)]
        else:
            self.nodes = [node for index, element in enumerate(data["elements"])
                          if (node := self._node(element, ("elements", index), None, "", self.matrix, self.area))]
        for node in self.guides:
            self._guide(node)

    def _guide(self, node):
        """入力ガイドアイコンの図柄を決める。ボタンを指定していれば、ボタンの入力と状態に合わせる。"""
        element, project = node.element, self.model.project.data
        item, faint = element, not node.enabled
        if element["button"] is not None:
            target = self.find(node.key.rpartition("/")[0] + "/" * ("/" in node.key) + element["button"])
            name = target and self._input_of(target)
            if name is None:
                node.element = element | dict(icon=None, faint=False)
                return
            item, faint = dict(source="Input", input=name), faint or not target.enabled
        node.element = element | dict(icon=guiding.icon(project, item, self.device), faint=faint)

    def _input_of(self, node):
        """ボタンに対応する入力。プレハブなら、中の最初のボタンで調べる。"""
        button = next((item for item in node.walk() if item.element["type"] == "Button"), None)
        while node.parent and not node.direct:
            node = node.parent
        if node.element["id"] in self.document.data.get("cancels", (self.document.data.get("cancelElement"),)):
            return "Cancel"
        return button and button.element["input"]

    def walk(self):
        for node in self.nodes:
            yield from node.walk()

    def find(self, key):
        """名前の部品。表示していなければ None。"""
        return next((node for node in self.walk() if node.key == key), None)

    def _node(self, element, path, parent, prefix, matrix, area, box=None, whole=False, states=frozenset(), direct=True, number=None):
        """部品を展開する。表示しなければ None。

        box は、整列で決まった左下の位置と大きさ。whole なら、親の全体に広げる。
        number は、ひな形から並べたタブの番号。2 つ目から後は、名前に番号を付け、動きはひな形と同じにする。
        """
        key, copied = prefix + element["id"], bool(number)
        live = self.live.get(key, {})
        if copied:
            live = {name: live[name] for name in ("tween", "veiled") if name in live} | self.live.get(f"{key}@{number}", {})
            key, direct = f"{key}@{number}", False
        if "values" in live:
            # プレビューで変えた値は、見本の値より優先する
            element = element | live["values"] | dict(data=None)
        if not element["visible"] and not self.hidden or element.get("gate") == "Hidden":
            return None
        stale = bool(element.get("stale")) or parent is not None and parent.stale
        element = self._shown(element, key, stale)
        enabled = element["enabled"] and (parent is None or parent.enabled) and "Disabled" not in states
        states = set(states) | set(live.get("states", ()))
        if not enabled:
            states.add("Disabled")
        own = states | {"Selected"} if element.get(SELECTED.get(element["type"])) else states
        shape = look(self.model, element, own)
        if "was" in live:
            length = float(self.model.styles.data["styles"].get(element["style"], {}).get("stateDuration", 0)) * 1000
            if live["was"][1] < length:
                shape = mixed(look(self.model, element, live["was"][0]), shape, live["was"][1] / length)
        rect = layout.numbers(element["rect"])
        if whole:
            size, origin = area, [p * a for p, a in zip(rect["pivot"], area)]
            rect |= dict(rotation=0.0, scale=[1.0, 1.0])
        elif box:
            size = box[1]
            origin = [b + p * s for b, p, s in zip(box[0], rect["pivot"], size)]
        else:
            size, origin = self._list_size(element, layout.size_of(rect, area)), layout.origin_of(rect, area)
        tween = live.get("tween", {})
        origin = [o + t for o, t in zip(origin, tween.get("position", (0, 0)))]
        rect["rotation"] += tween.get("rotation", 0)
        grown, middle = float(shape["scale"]), element.get("scaleFromCenter", False)
        rect["scale"] = [s * t * (1 if middle else grown) for s, t in zip(rect["scale"], tween.get("scale", (1, 1)))]
        place = layout.local(rect, size, origin)
        if middle and grown != 1:
            place = layout.multiply(place, layout.centered(size, grown))
        opacity = float(element["opacity"]) * float(shape["opacity"]) * tween.get("opacity", 1) * (parent.opacity if parent else 1) * (not live.get("veiled"))
        colors = (parent.colors if parent else ()) + ((tween["color"],) if "color" in tween else ())
        clips = parent.clips if parent else ()
        if parent is not None and parent.content is not None:
            clips += ((parent.matrix, parent.size),)
        node = Node(key, element, size, layout.multiply(matrix, place), shape, opacity, enabled, clips,
                    parent, path, states=frozenset(own), arranged=box is not None, scrolled=bool(clips), direct=direct, colors=colors, number=number, copy=copied,
                    frozen=element.get("gate") == "Frozen" or parent is not None and parent.frozen, stale=stale)
        if element["type"] == "InputGuide":
            self.guides.append(node)
        self._children(node, states, live)
        return node

    def _shown(self, element, key, stale):
        """値を当てはめた部品。"""
        if element["data"] and "from" in element["data"]:
            return (self.past if stale else self.source).shown(self.document.id, key, element)
        return shown_values(element, self.source.values)

    def _children(self, node, states, live):
        element, kind = node.element, node.element["type"]
        prefix = node.key + "/" if kind in ("Prefab", "ListView") else node.key.rpartition("/")[0]
        if prefix and not prefix.endswith("/"):
            prefix += "/"
        if kind == "Prefab":
            prefab = self.model.prefabs.get(element["prefab"])
            if prefab:
                root = filled_prefab(prefab, element["overrides"])
                child = self._node(root, node.path, node, prefix, node.matrix, node.size, whole=True, states=states, direct=False)
                node.children = [child] if child else []
        elif kind == "ListView":
            self._items(node, live, states)
        elif kind in ("Panel", "ScrollArea", "TabView"):
            matrix, area = node.matrix, node.size
            if kind == "ScrollArea":
                node.content = tuple(map(float, element["contentSize"]))
                matrix, area = self._scrolled(node, live), node.content
            node.inner = matrix, area
            # 状態は、プレハブとリストの項目の中だけで、子孫に及ぶ
            inner = frozenset(states if not node.direct else ())
            rows = listed_tabs(element, self.hidden)
            places = self._arranged(node, [item for item, *_ in rows], prefix) if element.get("arrange", "None") != "None" else {}
            for index, (item, number, off) in enumerate(rows):
                child = self._node(item, (*node.path, "children", index if number is None else 0), node, prefix, matrix, area, places.get(index),
                                   states=inner | ({"Disabled"} if off else set()), direct=node.direct, number=number)
                if child:
                    node.children.append(child)

    def _arranged(self, node, children, prefix):
        element = node.element
        # リストの大きさは、行の数で変わる
        children = [self._shown(item, prefix + item["id"], node.stale or bool(item.get("stale"))) if item["type"] in LISTS and tabled(item) else item for item in children]
        shown = [(index, self._list_size(item, tuple(max(0.0, float(value)) for value in item["rect"]["sizeDelta"])))
                 for index, item in enumerate(children) if item["visible"]]
        found = layout.arrange(element["arrange"], [size for _, size in shown], node.size, [float(v) for v in element["padding"]],
                               [float(v) for v in element["spacing"]], element.get("columns", 1), element["childAlign"])
        return {index: (at, size) for (index, size), at in zip(shown, found)}

    def _scrolled(self, node, live):
        """スクロールする内容の行列。動かしていなければ、内容の左上を部品の左上に合わせる。"""
        most = [max(0.0, content - size) for content, size in zip(node.content, node.size)]
        node.offset = tuple(min(max(0.0, float(value)), limit) for value, limit in zip(live.get("scroll", (0, 0)), most))
        move = -node.offset[0], node.size[1] - node.content[1] + node.offset[1]
        return layout.multiply(node.matrix, (1.0, 0.0, 0.0, 1.0, *move))

    def _list_content(self, element, width=None):
        """リストの (項目の大きさ, 内容の全体の大きさ)。ひな形がなければ None。

        width はリストの幅。fitItems なら、列で等分して項目の幅とする。高さには影響しない。
        """
        prefab = self.model.prefabs.get(element["itemPrefab"])
        if prefab is None:
            return None
        size = tuple(max(0.0, float(value)) for value in prefab.data["root"]["rect"]["sizeDelta"])
        left, bottom, right, top = (float(value) for value in element["padding"])
        gap, lines, count = [float(value) for value in element["spacing"]], element["columns"], len(element["sampleItems"])
        if width is not None and element["fitItems"] and element["direction"] == "Vertical":
            size = max(0.0, (width - left - right - (lines - 1) * gap[0]) / lines), size[1]
        rows = -(-count // lines)
        across, down = (min(lines, count), rows) if element["direction"] == "Vertical" else (rows, min(lines, count))
        return size, tuple(before + after + number * length + max(0, number - 1) * space for before, after, number, length, space in
                           ((left, right, across, size[0], gap[0]), (bottom, top, down, size[1], gap[1])))

    def _list_size(self, element, size):
        """項目の数に合わせて変えた、リストの大きさ。動かす向きだけを変える。"""
        if element["type"] != "ListView" or element["sizeMode"] == "Fixed" or not (found := self._list_content(element)):
            return size
        axis = 1 if element["direction"] == "Vertical" else 0
        length = found[1][axis] if element["sizeMode"] == "Grow" else min(size[axis], found[1][axis])
        return tuple(length if index == axis else value for index, value in enumerate(size))

    def _items(self, node, live, states):
        element = node.element
        node.content = node.size
        found = self._list_content(element, node.size[0])
        if not found:
            return
        prefab = self.model.prefabs[element["itemPrefab"]]
        size, node.content = found
        left, _, _, top = (float(value) for value in element["padding"])
        gap, lines, vertical = [float(value) for value in element["spacing"]], element["columns"], element["direction"] == "Vertical"
        matrix = self._scrolled(node, live)
        for index, item in enumerate(element["sampleItems"]):
            row, column = divmod(index, lines) if vertical else divmod(index, lines)[::-1]
            at = left + column * (size[0] + gap[0]), node.content[1] - top - size[1] - row * (size[1] + gap[1])
            key = f"{node.key}#{index}"
            extra = set() if item["state"] == "Normal" else {item["state"]}
            extra |= set(states & {"Disabled"}) | set(self.live.get(key, {}).get("states", ()))
            root = filled_prefab(prefab, item["values"])
            child = self._node(root, (*node.path, "sampleItems", index), node, key + "/", layout.multiply(matrix, (1.0, 0.0, 0.0, 1.0, *at)), size,
                               whole=True, states=frozenset(extra), direct=False)
            if child:
                node.children.append(child)
