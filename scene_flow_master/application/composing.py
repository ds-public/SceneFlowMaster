"""シーン編集の操作。画面でしたことを、CLI と同じ操作列に直す。ここでは、何も書き換えない。

配置の計算は、画面の上での量（仮想画面の座標）を受け取り、部品の rect の値に直す。
"""

import copy
from decimal import Decimal
import math

from ..core import layout
from ..core.model import Document, elements, select_groups
from ..core.problem import Problem
from .arranging import exact, space
from .editing import Edit, numbered, walk

HOLDERS = ("Panel", "ScrollArea", "TabView")
# タブビューを加えるときに、中に入れておくタブの数
TABS = 3


def holds(element, *kinds):
    """その種類の部品を、子にできるか。タブビューは、タブボタンだけを入れられる。"""
    if element["type"] == "TabView":
        # ランタイムの情報から並べるときは、ひな形の 1 つだけとする
        return all(kind == "TabButton" for kind in kinds) and (element["data"] is None or not element["children"])
    return element["type"] in HOLDERS
# アンカーの選択肢。(横, 縦) の順で、それぞれ (最小, 最大, 合わせるピボット)
HALF = Decimal("0.5")
SPOTS = dict(Low=(0, 0, 0), Middle=(HALF, HALF, HALF), High=(1, 1, 1), Stretch=(0, 1, HALF))
SMALLEST = 1.0


def key_of(document):
    """操作の対象を示す項目。"""
    return dict(prefab=document.id) if document.kind == "Prefab" else dict(scene=document.id)


def set_element(document, id, **values):
    return dict(op="SetElement", **key_of(document), id=id, values=values)


def set_document(document, **values):
    return dict(op="SetPrefab" if document.kind == "Prefab" else "SetScene", id=document.id, values=values)


def saved_element(project, document, id):
    """既定値を省いた、保存する形の部品。"""
    for path, element in elements(document):
        if element["id"] == id:
            value = project.saved(document)
            for part in path:
                value = value[part]
            return value
    raise Problem("UNKNOWN_ID", f"部品 {id} は存在しません。", value=id)


def replaced(document, rects):
    """rects の配置に替えた、仮の文書。ドラッグの間の表示に使う。変えない部品は共有する。"""
    if not rects:
        return document

    def changed(element):
        result = element
        if element["id"] in rects:
            result = result | dict(rect=element["rect"] | rects[element["id"]])
        if element.get("children"):
            children = [changed(item) for item in element["children"]]
            if any(new is not old for new, old in zip(children, element["children"])):
                result = result | dict(children=children)
        return result
    if document.kind == "Prefab":
        data = document.data | dict(root=changed(document.data["root"]))
    else:
        data = document.data | dict(elements=[changed(item) for item in document.data["elements"]])
    return Document(document.kind, document.file, data, document.id)


def set_rects(document, rects):
    """配置を変える操作。"""
    return [set_element(document, id, rect=values) for id, values in rects.items()]


# ---- 動かす、大きさ、角度


def locked(stage, node=None):
    """部品か、親か、シーンがロックされているか。"""
    if stage.document.data.get("locked"):
        return True
    while node is not None:
        if node.element["locked"]:
            return True
        node = node.parent
    return False


def is_root(stage, node):
    return stage.document.kind == "Prefab" and node.parent is None


def movable(stage, node):
    return not (node.arranged or is_root(stage, node) or locked(stage, node))


def outermost(nodes):
    """親も選ばれている部品を除く。"""
    chosen = set(nodes)

    def inside(node):
        while node := node.parent:
            if node in chosen:
                return True
        return False
    return [node for node in nodes if not inside(node)]


def _linear(matrix, x, y):
    """行列の、移動を除いた部分を当てはめる。"""
    return matrix[0] * x + matrix[2] * y, matrix[1] * x + matrix[3] * y


def _back(matrix, node):
    back = layout.inverse(matrix)
    if back is None:
        raise Problem("INVALID_VALUE", "倍率が 0 のため、動かせません。", element=node.key)
    return back


def moved(stage, nodes, dx, dy):
    """画面の上での量だけ動かした配置。"""
    found = {}
    for node in nodes:
        x, y = _linear(_back(space(stage, node)[0], node), dx, dy)
        now = node.element["rect"]["position"]
        found[node.key] = dict(position=[exact(float(now[0]) + x), exact(float(now[1]) + y)])
    return found


def resized(stage, node, side, dx, dy, keep=False):
    """side は、動かすつまみの向きで、(-1〜1, -1〜1)。反対の端の位置を保つ。keep なら、縦横の比を保つ。"""
    x, y = _linear(_back(node.matrix, node), dx, dy)
    old = node.size
    new = [max(SMALLEST, size + way * move) if way else size for size, way, move in zip(old, side, (x, y))]
    if keep and all(side) and min(old) > 0:
        share = max(new[0] / old[0], new[1] / old[1])
        new = [max(SMALLEST, size * share) for size in old]
    return sized(stage, node, new, side)


def sized(stage, node, new, side=(1, -1)):
    """大きさを new にした配置。side の反対の端の位置を保つ。"""
    rect, grown = node.element["rect"], [now - before for now, before in zip(new, node.size)]
    size = [exact(float(value) + change) for value, change in zip(rect["sizeDelta"], grown)]
    if node.arranged or is_root(stage, node):
        return {node.key: dict(sizeDelta=size)}
    # ピボットの位置が、親の中でどれだけ動くか
    shift = [(float(pivot) if way > 0 else float(pivot) - 1 if way < 0 else 0) * change for pivot, way, change in zip(rect["pivot"], side, grown)]
    inner = layout.multiply(_back(space(stage, node)[0], node), node.matrix)
    x, y = _linear(inner, *shift)
    return {node.key: dict(sizeDelta=size, position=[exact(float(rect["position"][0]) + x), exact(float(rect["position"][1]) + y)])}


def pivot_of(node):
    """画面の上での、ピボットの位置。"""
    return layout.apply(node.matrix, [float(share) * size for share, size in zip(node.element["rect"]["pivot"], node.size)])


def turned(stage, node, start, now, step=0):
    """つまみを start から now へ動かしたときの角度。step があれば、その刻みに揃える。"""
    center = pivot_of(node)
    before, after = (math.degrees(math.atan2(point[1] - center[1], point[0] - center[0])) for point in (start, now))
    # 裏返った親の中では、向きが逆になる。倍率は 0 以上なので、今は起きない
    angle = float(node.element["rect"]["rotation"]) + after - before
    angle = round(angle / step) * step if step else round(angle, 1)
    return {node.key: dict(rotation=exact((angle + 180) % 360 - 180))}


# ---- 吸い付け


def lines(stage, nodes, hidden=()):
    """吸い付ける先の線。(横の位置の一覧, 縦の位置の一覧)。動かすものの兄弟と親の、端と中央とする。"""
    moving, across, down = set(nodes), set(), set()

    def add(box):
        across.update((box[0], (box[0] + box[2]) / 2, box[2]))
        down.update((box[1], (box[1] + box[3]) / 2, box[3]))
    for node in nodes:
        siblings = node.parent.children if node.parent else stage.nodes
        matrix, area = space(stage, node)
        add(layout.bounds(matrix, area))
        for other in siblings:
            if other not in moving and other.element["visible"] and not veiled(other, hidden):
                add(layout.bounds(other.matrix, other.size))
    return sorted(across), sorted(down)


def _nearest(values, spots, reach):
    """values のどれかを、最も近い線に合わせる量と、その線。届かなければ None。"""
    best = None
    for value in values:
        for spot in spots:
            gap = spot - value
            if abs(gap) <= reach and (best is None or abs(gap) < abs(best[0]) - 1e-6):
                best = gap, spot
    return best


def snapped(box, delta, spots, grid, reach, sides=((0, 1, 2), (0, 1, 2))):
    """動かす量 delta を、線かグリッドに揃える。(揃えた量, 合った線) を返す。

    box は、動かす前の外接矩形。sides は、軸ごとに、合わせる場所（0 端、1 中央、2 反対の端）。空の軸は動かさない。
    合った線は、(軸, 位置) の一覧とする。
    """
    result, hits = [], []
    for axis in (0, 1):
        low, high, move = box[axis], box[axis + 2], delta[axis]
        if not sides[axis]:
            result.append(0.0)
            continue
        ends = [low, (low + high) / 2, high]
        found = _nearest([ends[index] + move for index in sides[axis]], spots[axis], reach)
        if found:
            result.append(move + found[0])
            hits.append((axis, found[1]))
        else:
            # 動かす側の端を、グリッドに揃える
            end = ends[sides[axis][0]]
            step = grid[axis]
            result.append(round((end + move) / step) * step - end)
    return result, hits


# ---- アンカーと余白


def stretched(rect, axis):
    return rect["anchorMin"][axis] != rect["anchorMax"][axis]


def anchor_names(rect):
    """今のアンカーに当たる選択肢の (横, 縦)。当たらない軸は None。"""
    return tuple(next((name for name, (low, high, _) in SPOTS.items() if (low, high) == (rect["anchorMin"][axis], rect["anchorMax"][axis])), None)
                 for axis in (0, 1))


def set_anchor(document, id, across, down, pivot=False, keep=True):
    """アンカーを、選択肢の値に替える操作。pivot なら、ピボットも同じ位置に合わせる。"""
    low, high, center = zip(SPOTS[across], SPOTS[down])
    return dict(op="SetAnchor", **key_of(document), id=id, anchorMin=list(low), anchorMax=list(high), keepPosition=keep) | (
        dict(pivot=list(center)) if pivot else {})


def insets(rect, axis):
    """伸縮する軸の、両側の余白。(左か下, 右か上)"""
    position, size, pivot = (float(rect[name][axis]) for name in ("position", "sizeDelta", "pivot"))
    low = position - pivot * size
    return exact(low), exact(-(low + size))


def from_insets(rect, axis, low, high):
    """余白から求めた、position と sizeDelta。もう一方の軸は変えない。"""
    size, position = list(rect["sizeDelta"]), list(rect["position"])
    size[axis] = exact(-float(low) - float(high))
    position[axis] = exact(float(low) + float(rect["pivot"][axis]) * float(size[axis]))
    return dict(sizeDelta=size, position=position)


# ---- 部品を加える、写す、消す


def kinds(model, document):
    """この文書に置ける部品の種類。"""
    return model.schemas[document.kind]["$defs"]["Element"]["x-names"]


def veiled(node, hidden):
    """部品か、その親が、編集の間だけ隠したもの（hidden の ID）か、薄く示すだけのものか。"""
    while node is not None:
        if node.direct and (node.element["id"] in hidden or node.element.get("faint")):
            return True
        node = node.parent
    return False


def holder_at(stage, point, kind, hidden=()):
    """点の上にある、最も手前の、kind の部品を子にできる部品。なければ None。hidden は、編集の間だけ隠した部品の ID。"""
    found = None
    for node in stage.walk():
        if node.direct and holds(node.element, kind) and node.element["visible"] and contains(node, point) and not locked(stage, node) and not veiled(node, hidden):
            found = node
    return found or (stage.nodes[0] if stage.document.kind == "Prefab" and holds(stage.nodes[0].element, kind) else None)


def contains(node, point):
    """切り抜きも含めて、点が部品の上にあるか。"""
    for matrix, size in ((node.matrix, node.size), *node.clips):
        back = layout.inverse(matrix)
        if back is None:
            return False
        x, y = layout.apply(back, point)
        if not (0 <= x <= size[0] and 0 <= y <= size[1]):
            return False
    return True


def names(document):
    return [element["id"] for _, element in elements(document)]


SHARES = dict(Panel=(0.4, 0.4), Label=(0.25, 0.08), Image=(0.15, 0.25), Placeholder=(0.3, 0.3), InputGuide=(0.06, 0.07), Button=(0.2, 0.08), TabButton=(0.2, 0.08),
              CheckBox=(0.2, 0.08), RadioButton=(0.2, 0.08), Slider=(0.25, 0.06), ProgressBar=(0.25, 0.04), TextInput=(0.25, 0.08),
              DropDown=(0.2, 0.08), ScrollArea=(0.4, 0.4), ListView=(0.4, 0.4), Prefab=(0.3, 0.1))
WORDS = dict(Label="文字", Button="ボタン", TabButton="タブ", CheckBox="項目", RadioButton="項目")


def new_size(model, kind, source=None, grid=1):
    """加えるときの大きさ。画像は元の大きさ、プレハブは根の部品の大きさとする。グリッドに揃える。"""
    area = model.project.data["resolution"]["size"]
    if kind == "Prefab" and source in model.prefabs:
        return [exact(float(value)) for value in model.prefabs[source].data["root"]["rect"]["sizeDelta"]]
    if kind == "TabView":
        width, height = new_size(model, "TabButton", grid=grid)
        return [width * TABS, height]
    edge = grid if grid > 1 else 4
    return [exact(float(max(edge, round(length * share / edge) * edge))) for length, share in zip(area, SHARES[kind])]


def new_element(project, document, kind, source=None, size=None, grid=1):
    """加える部品の、最初の内容。source は、画像の素材か、プレハブの ID。"""
    model = project.model
    used = {name.casefold() for name in names(document)}
    base, number = source if kind in ("Image", "Prefab") and source else kind, 1
    while f"{base[:60]}{number}".casefold() in used:
        number += 1
    id = f"{base[:60]}{number}"
    size = size or new_size(model, kind, source, grid)
    element = dict(id=id, type=kind, rect=dict(sizeDelta=size))
    if kind in WORDS:
        element["text"] = dict(value=WORDS[kind])
    if kind == "TabView":
        taken, count = used | {id.casefold()}, 0
        element["children"] = []
        for index in range(TABS):
            count += 1
            while f"tabbutton{count}" in taken:
                count += 1
            element["children"].append(dict(id=f"TabButton{count}", type="TabButton", rect=dict(sizeDelta=new_size(model, "TabButton", grid=grid)),
                                            text=dict(value=f"{WORDS['TabButton']}{index + 1}"), selected=index == 0))
    if kind in ("TabButton", "RadioButton"):
        element["group"] = "Group1"
    if kind == "RadioButton":
        element["value"] = id
    if kind == "ScrollArea":
        element["contentSize"] = [size[0], exact(float(size[1]) * 2)]
    if kind in ("Image", "ListView", "Prefab"):
        if source is None:
            raise Problem("INVALID_VALUE", "画像の素材がありません。" if kind == "Image" else "プレハブがありません。")
        element[dict(Image="image", ListView="itemPrefab", Prefab="prefab")[kind]] = source
    return element


def fitted(element, parent):
    """タブビューに加えるタブを、隣のタブの大きさとスタイルに揃える。"""
    if parent is None or parent["type"] != "TabView" or not parent["children"]:
        return element
    last = parent["children"][-1]
    return element | dict(rect=element["rect"] | dict(sizeDelta=list(last["rect"]["sizeDelta"])), style=last["style"])


def add_element(document, element, parent=None, index=None):
    return dict(op="AddElement", **key_of(document), element=element) | (dict(parent=parent) if parent else {}) | (
        dict(index=index) if index is not None else {})


def at_pivot(element, parent):
    """親のピボットの位置に置いた部品。parent は、親の部品の内容か None（シーンの直下で、中央とする）。

    ピボットも親に合わせ、親の角を基準にしても、外へはみ出さないようにする。
    """
    pivot = [exact(min(1.0, max(0.0, float(value)))) for value in (parent["rect"]["pivot"] if parent else (0.5, 0.5))]
    rect = dict(anchorMin=pivot, anchorMax=pivot, pivot=pivot, position=[0, 0], sizeDelta=element["rect"]["sizeDelta"])
    return element | dict(rect=rect)


def placed(stage, element, parent, point, grid=1):
    """中央が point に来るように置いた部品。親の左上をアンカーとする。parent は、親の部品か None。

    左下の角を、仮想画面の左下から数えたグリッドに揃える。親が回転か拡大をしていれば、親の左下から数える。
    """
    matrix, area = parent.inner if parent else (stage.matrix, stage.area)
    back = layout.inverse(matrix)
    if back is None:
        raise Problem("INVALID_VALUE", "親の倍率が 0 のため、置けません。")
    size, center = [float(value) for value in element["rect"]["sizeDelta"]], layout.apply(back, point)
    base = layout.apply(matrix, (0, 0)) if layout.plain(matrix) else (0, 0)
    left, bottom = (round((start + middle - length / 2) / grid) * grid - start for start, middle, length in zip(base, center, size))
    top = area[1] - bottom - size[1]
    rect = dict(anchorMin=[0, 1], anchorMax=[0, 1], pivot=[0, 1], position=[exact(left), exact(-top)], sizeDelta=element["rect"]["sizeDelta"])
    return element | dict(rect=rect)


def copied(project, document, ids):
    """写す部品の内容。ロックは引き継がない。並べる順は、階層の順とする。"""
    found, chosen = [], set(ids)
    for path, element in elements(document):
        if element["id"] in chosen and not any(path[:len(other)] == other for other, _ in found):
            found.append((path, copy.deepcopy(saved_element(project, document, element["id"]))))
    for _, value in found:
        for item in walk(value):
            item.pop("locked", None)
    return [value for _, value in found]


def shifted(rect, shift):
    return [exact(float(value) + move) for value, move in zip(rect.get("position", [0, 0]), shift)]


def pasted(project, document, items, parent=None, index=None, shift=(0, 0)):
    """部品を加える操作と、加えたものの ID。ID が重なれば番号を付ける。"""
    items = copy.deepcopy(items)
    # まとめて付け直し、互いの参照を保つ
    whole = dict(id="_", type="Panel", children=items)
    edit = Edit(project, fixed=True)
    target = (edit.model.prefabs if document.kind == "Prefab" else edit.model.scenes)[document.id]
    edit.rename_inside(whole, target)
    known = {name for item in items for name in [part["id"] for part in walk(item)]} | set(names(document))
    for item in walk(whole):
        if document.kind == "Prefab":
            item.pop("interactions", None)
        for side, move in list(item.get("navigation", {}).items()):
            # 写した先にない移動先は、自動に戻す
            if isinstance(move, str) and move not in known | {"Auto", "None"}:
                del item["navigation"][side]
    for item in items:
        if any(shift):
            item["rect"]["position"] = shifted(item["rect"], shift)
    result = [add_element(document, item, parent, None if index is None else index + number) for number, item in enumerate(items)]
    return result, [item["id"] for item in items]


def place(document, id):
    """部品の (親の ID, 兄弟の中の番号)。"""
    found = {path: element["id"] for path, element in elements(document)}
    path = next(path for path, name in found.items() if name == id)
    return (found[path[:-2]] if len(path) > 2 else None), (path[-1] if path != ("root",) else 0)


def duplicated(project, document, ids, shift):
    """それぞれの元の部品のすぐ手前に、複製を加える操作と、加えたものの ID。自動で整列する親の中では、ずらさない。"""
    items = copied(project, document, ids)
    places = [place(document, item["id"]) for item in items]
    # 親が違うものも、まとめて ID を付け直す
    operations, made = pasted(project, document, items)
    result, count = [], {}
    for (parent, index), operation in zip(places, operations):
        element = operation["element"]
        if parent is None or next(item for _, item in elements(document) if item["id"] == parent).get("arrange", "None") == "None":
            element["rect"]["position"] = shifted(element["rect"], shift)
        count[parent] = count.get(parent, 0) + 1
        result.append(add_element(document, element, parent, index + count[parent]))
    return result, made


def delete(document, ids):
    """部品を消す操作。最初のフォーカスと、消す部品への移動先は、先に取り除く。"""
    chosen = set(ids)
    paths = [path for path, element in elements(document) if element["id"] in chosen]
    tops = [path for path in paths if not any(other != path and path[:len(other)] == other for other in paths)]
    gone, result, order = set(), [], []
    for path, element in elements(document):
        if any(path[:len(top)] == top for top in tops):
            gone.add(element["id"])
        if path in tops:
            order.append(element["id"])
    if document.data.get("focus", {}).get("initial") in gone:
        result.append(set_document(document, focus=dict(initial=None)))
    if document.data.get("cancelElement") in gone:
        result.append(set_document(document, cancelElement=None))
    for state in (document.data.get("stateMachine") or {}).get("states", ()):
        lost = (dict(focus=dict(initial=None)) if state["focus"]["initial"] in gone else {}) | (dict(cancelElement=None) if state["cancelElement"] in gone else {})
        if lost:
            result.append(dict(op="SetState", scene=document.id, id=state["id"], values=lost))
    for _, element in elements(document):
        if element.get("button") in gone and element["id"] not in gone:
            result.append(set_element(document, element["id"], button=None))
        back = {side: None for side, move in element.get("navigation", {}).items() if isinstance(move, str) and move in gone}
        if back and element["id"] not in gone:
            result.append(set_element(document, element["id"], navigation=back))
    if document.kind == "Prefab":
        for group in ("properties", "events"):
            lost = {name: None for name, item in document.data[group].items() if item["element"] in gone}
            if lost:
                result.append(set_document(document, **{group: lost}))
    return result + [dict(op="DeleteElement", **key_of(document), id=id) for id in order]


def move_into(document, ids, parent, index):
    """階層の中で動かす操作。index は、動かす前の並びでの番号。None なら最後とする。"""
    paths = {element["id"]: path for path, element in elements(document)}
    order = [id for id in paths if id in ids]
    tops = [id for id in order if not any(other != id and paths[id][:len(paths[other])] == paths[other] for other in order)]
    result = []
    if index is not None:
        # 取り除いた後の番号にする
        index -= sum(1 for id in tops if place(document, id)[0] == parent and paths[id][-1] < index)
    for id in tops:
        item = dict(op="MoveElement", **key_of(document), id=id, parent=parent)
        if index is not None:
            item["index"] = index
        result.append(item)
        if index is not None:
            index += 1
    if index is None or len(tops) < 2:
        return result
    # 1 つずつ動かすと番号がずれるため、最初に最後へ集めてから、順に置く
    gather = [dict(op="MoveElement", **key_of(document), id=id, parent=parent) for id in tops]
    return gather + result


def can_hold(document, ids, parent):
    """自分の子孫の中へは、動かせない。"""
    paths = {element["id"]: path for path, element in elements(document)}
    if parent is None:
        return document.kind != "Prefab"
    return not any(paths[parent][:len(paths[id])] == paths[id] for id in ids)


# ---- 選択を 1 つだけにする項目


def select_one(document, id, on):
    """同じグループで選ばれているものを外してから、選ぶ。"""
    result, groups = [], select_groups(document)
    if on:
        for _, element in elements(document):
            if element["id"] != id and groups.get(element["id"]) == groups[id] and element["selected"]:
                result.append(set_element(document, element["id"], selected=False))
    return [*result, set_element(document, id, selected=on)]


# ---- 並べるもとを替えるタブビュー


def tabs_from_data(project, document, id, on):
    """タブビューを、ランタイムの情報から並べるか、1 つずつ置くかを替える操作。今のタブの文は、見本と行き来させる。"""
    view = next(element for _, element in elements(document) if element["id"] == id)
    tabs, result = view["children"], []
    if on:
        if not tabs:
            made = new_element(project, document, "TabButton") | dict(selected=True)
            return [add_element(document, made, id), set_element(document, id, data=dict(key=id, valueType="List"), sampleItems=[dict(text=made["text"]["value"])])]
        others = [tab["id"] for tab in tabs[1:]]
        result = delete(document, others) if others else []
        if any(tab["selected"] for tab in tabs[1:]):
            result.append(set_element(document, tabs[0]["id"], selected=True))
        items = [dict(text=tab["text"]["value"], state="Normal" if tab["enabled"] else "Disabled") for tab in tabs]
        return [*result, set_element(document, id, data=dict(key=id, valueType="List"), sampleItems=items)]
    result.append(set_element(document, id, data=None, sampleItems=[]))
    items = view["sampleItems"]
    if items:
        result.append(set_element(document, tabs[0]["id"], text=dict(value=items[0]["text"]), enabled=items[0]["state"] == "Normal"))
    taken, number = {name.casefold() for name in names(document)}, 0
    for item in items[1:]:
        number += 1
        while f"tabbutton{number}" in taken:
            number += 1
        made = dict(id=f"TabButton{number}", type="TabButton", rect=dict(sizeDelta=list(tabs[0]["rect"]["sizeDelta"])), style=tabs[0]["style"],
                    text=dict(value=item["text"]), enabled=item["state"] == "Normal")
        result.append(add_element(document, made, id))
    return result


# ---- プレハブ


def paths_of(model, element):
    """公開できる項目の (場所, 値の型)。"""
    found = []
    if "text" in element:
        found.append(("text.value", "Text"))
    for name, kind in (("image", "Image"), ("value", None), ("checked", "Boolean"), ("selected", "Boolean"), ("visible", "Boolean"), ("enabled", "Boolean"),
                       ("tint", "Text"), ("opacity", "Number"), ("hint", "Text")):
        if name in element and not isinstance(element[name], (dict, list)) and not (name == "selected" and element["type"] == "DropDown"):
            found.append((name, kind or ("Number" if element["type"] in ("Slider", "ProgressBar") else "Text")))
    return found


def events_of(model, element):
    """公開できる操作。"""
    return model.schemas["Screen"]["$defs"][element["type"]]["properties"].get("interactions", {}).get(
        "items", {}).get("properties", {}).get("event", {}).get("enum", [])


# ---- Tween


REST = dict(position=dict(offset=[0, 0]), rotation=dict(offset=0), scale=dict(value=[1, 1]), opacity=dict(value=1), color=dict(value="#FFFFFFFF"))
FIRST = dict(position=dict(offset=[0, -24]), rotation=dict(offset=-15), scale=dict(value=[Decimal("0.9")] * 2), opacity=dict(value=0),
             color=dict(value="#00FFFFFF"))


def tweens_of(document, id):
    """部品か、シーン全体（None）の Tween。"""
    if id is None:
        return document.data.get("tweens")
    return next(element["tweens"] for _, element in elements(document) if element["id"] == id)


def set_tweens(document, id, phase, items):
    values = dict(tweens={phase: items})
    return set_document(document, **values) if id is None else set_element(document, id, **values)


def time(value):
    """保存する時間。0.001 秒の単位とする。"""
    return exact(max(0.0, float(value)))


def new_tween(property):
    return dict(property=property, **copy.deepcopy(FIRST[property]), duration=Decimal("0.15"))


def register_preset(document, id, name, title=""):
    """今の Tween を、名前を付けて登録する操作。"""
    found = tweens_of(document, id)
    values = dict(tweens={phase: copy.deepcopy(found[phase]) for phase in ("enter", "exit")})
    return dict(op="SetTweenPreset", id=name, values=values | (dict(name=title) if title else {}))


def apply_preset(model, document, id, name):
    """登録した Tween を当てはめる操作。シーン全体には、値を直接書く。"""
    if id is not None:
        return dict(op="ApplyTweenPreset", **key_of(document), id=id, preset=name)
    return set_document(document, tweens=copy.deepcopy(model.styles.data["tweenPresets"][name]["tweens"]))


# ---- カーソルの移動


def set_navigation(document, id, side, target, scene=None):
    """side は up などの向き。target は、部品の ID、Auto（自動）、None（移動しない）を表す文字。"""
    value = dict(scene=scene, element=target) if scene not in (None, document.id) else target
    return [set_element(document, id, navigation={side: None if value == "Auto" else value})]


def rename_published(project, prefab, group, name, to):
    """公開する名前を変える操作。置いた側の値、リストの見本、受け取る操作も直す。"""
    # 並びの順を保つため、後ろのものも置き直す
    table = prefab.data[group]
    order = list(table)
    later = order[order.index(name):]
    result = [set_document(prefab, **{group: {key: None for key in later}}),
              set_document(prefab, **{group: {to if key == name else key: table[key] for key in later}})]
    for document in project.model.scenes.values():
        for _, element in elements(document):
            if prefab.id not in (element.get("prefab"), element.get("itemPrefab")):
                continue
            values = {}
            if group == "properties" and name in element.get("overrides", {}):
                values["overrides"] = {name: None, to: element["overrides"][name]}
            if group == "properties" and element["type"] == "ListView" and any(name in item["values"] for item in element.get("sampleItems", ())):
                values["sampleItems"] = [item | dict(values={to if key == name else key: value for key, value in item["values"].items()}) for item in element["sampleItems"]]
            if group == "properties" and name in element.get("bind", {}):
                values["bind"] = {name: None, to: element["bind"][name]}
            if group == "events" and element["type"] == "Prefab" and any(item["event"] == name for item in element["interactions"]):
                saved = saved_element(project, document, element["id"])["interactions"]
                values["interactions"] = [item | dict(event=to) if item["event"] == name else item for item in saved]
            if values:
                result.append(set_element(document, element["id"], **values))
    return result
