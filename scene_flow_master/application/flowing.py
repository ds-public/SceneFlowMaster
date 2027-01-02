"""フロー編集の操作。画面でしたことを、CLI と同じ操作列に直す。ここでは、何も書き換えない。"""

import copy
from dataclasses import dataclass

from ..core import graph
from ..core.flow import screen_transitions
from ..core.model import elements
from ..core.problem import Problem
from ..core.structure import FINAL, starts
from .editing import numbered

# 端子からシーンへ引いた線の動作と、移る先の項目
OPENING = dict(Screen=("GoToScreen", "screen"), Layout=("OpenLayout", "layout"), Dialog=("OpenDialog", "dialog"))
# 同じ並びには、ほかの移る動作と並べず、置き換えるか分岐にするもの
MOVING = {"GoToScreen", "GoBack", "OpenLayout", "CloseLayout", "OpenDialog", "OpenCommonDialog", "CloseDialog", "CloseAllDialogs", "Quit", "GoToState", "CallState", "ReturnState"}
REPLACE, BRANCH = "replace", "branch"
SCENE_EVENTS = ("Shown", "Timer", "Input", "RuntimeEvent")


@dataclass(frozen=True)
class Place:
    """きっかけの動作の並び。screen があれば、そのスクリーンで上書きした並びとする。"""

    scene: str
    element: str | None
    start: str | None
    event: str | None = None
    screen: str | None = None


def place_of(scene, port, screen=None):
    return Place(scene, port.element, port.start, port.event, screen)


def branches(item):
    """続きの動作の並び。既定値を省いた形でも使える。"""
    if item["action"] in ("OpenDialog", "OpenCommonDialog", "RuntimeCall"):
        return list((item.get("results") or {}).items())
    if item["action"] == "Branch":
        return [(index, case["actions"]) for index, case in enumerate(item["cases"]) if "actions" in case]
    return []


# ---- 読み取り


def _saved_element(project, scene, id):
    document = project.model.scenes[scene]
    for path, element in elements(document):
        if element["id"] == id:
            value = project.saved(document)
            for part in path:
                value = value[part]
            return value
    raise Problem("UNKNOWN_ID", f"部品 {id} は存在しません。", value=id)


def holders(data):
    """きっかけを持つ、シーンと、そのステート。"""
    return [data, *(data.get("stateMachine") or {}).get("states", ())]


def state_of(project, place):
    """きっかけの入っているステートの ID。シーンのきっかけでは None。"""
    return next((state["id"] for state in holders(project.model.scenes[place.scene].data)[1:] if any(item["id"] == place.start for item in state["triggers"])), None)


def start(project, place):
    """きっかけの、保存する形の内容。まだなければ None。"""
    if place.scene not in project.model.scenes:
        return None
    data = project.saved(project.model.scenes[place.scene])
    try:
        items = [item for holder in holders(data) for item in holder.get("triggers", ())] if place.element is None else \
            _saved_element(project, place.scene, place.element).get("interactions", ())
    except Problem:
        return None
    return next((copy.deepcopy(item) for item in items if item["id"] == place.start), None)


def used_layout(project, screen, layout):
    """スクリーンが使うレイアウトの設定。使っていなければ None。"""
    document = project.model.scenes.get(screen)
    items = document.data["layouts"] if document is not None and document.kind == "Screen" else ()
    return next((item for item in items if item["layout"] == layout), None)


def actions(project, place):
    """動作の並び。上書きしていなければ、もとの並びを返す。"""
    if place.screen is not None:
        entry = used_layout(project, place.screen, place.scene)
        if entry and place.start in entry["overrides"]:
            data = project.saved(project.model.scenes[place.screen])["layouts"]
            return copy.deepcopy(next(item for item in data if item["layout"] == place.scene)["overrides"][place.start])
    found = start(project, place)
    return found.get("actions", []) if found else []


def overriding(project, scene, start_id):
    """このきっかけの動作を上書きしているスクリーン。"""
    return [id for id in project.model.scenes if (entry := used_layout(project, id, scene)) and start_id in entry["overrides"]]


def using(project, layout):
    """このレイアウトを使うスクリーン。"""
    return [id for id in project.model.scenes if used_layout(project, id, layout)]


def inner(items, path):
    """並びの中の、場所が示す並び。なければ、空の並びを作る。"""
    value = items
    for index, key in enumerate(path):
        if isinstance(value, dict) and key not in value:
            value[key] = [] if index == len(path) - 1 or isinstance(path[index + 1], int) else {}
        value = value[key]
    return value


def events(project, scene, element):
    """部品か、シーンに加えられるきっかけ。すでに使っているものは除く。"""
    if element is None:
        return list(SCENE_EVENTS)
    document = project.model.scenes[scene]
    item = next(item for _, item in elements(document) if item["id"] == element)
    if "interactions" not in item:
        return []
    if item["type"] == "Prefab":
        prefab = project.model.prefabs.get(item["prefab"])
        names = [*(prefab.data["events"] if prefab else ()), "Focused"]
    else:
        names = project.model.schemas[document.kind]["$defs"][item["type"]]["properties"]["interactions"]["items"]["properties"]["event"]["enum"]
    used = {entry["event"] for entry in item["interactions"]}
    return [name for name in names if name not in used]


def new_start_id(project, scene, element, event):
    """きっかけの ID の案。"""
    document = project.model.scenes[scene]
    used = {item["id"].casefold() for _, found in elements(document) for item in found.get("interactions", ())}
    used |= {item["id"].casefold() for holder in holders(document.data) for item in holder.get("triggers", ())}
    return numbered(f"{element or scene}_{event}"[:60], used)


# ---- 書き換え


def store(project, place, items):
    """動作の並びを置き換える操作。きっかけがなければ作る。"""
    if place.screen is not None:
        return [dict(op="SetScreenLayout", screen=place.screen, layout=place.scene, overrides={place.start: items})]
    found = start(project, place) or dict(id=place.start or new_start_id(project, place.scene, place.element, place.event), event=place.event)
    return [set_start(place, found | dict(actions=items), state_of(project, place))]


def set_start(place, value, state=None):
    if place.element is None:
        return dict(op="SetTrigger", scene=place.scene, trigger=value) | (dict(state=state) if state else {})
    return dict(op="SetInteraction", scene=place.scene, element=place.element, interaction=value)


def add_start(project, scene, element, event, id=None, state=None, **values):
    """空のきっかけを加える操作と、その場所。state があれば、そのステートの間だけ働くものとする。"""
    values = dict(Timer=dict(seconds=1), RuntimeEvent=dict(name="Event"), Input=dict(input="Cancel")).get(event, {}) | values
    if element is not None:
        values = {}
    place = Place(scene, element, id or new_start_id(project, scene, element, event), event)
    return [set_start(place, dict(id=place.start, event=event) | values, state if element is None else None)], place


def delete_start(place):
    if place.element is None:
        return [dict(op="DeleteTrigger", scene=place.scene, trigger=place.start)]
    return [dict(op="DeleteInteraction", scene=place.scene, element=place.element, interaction=place.start)]


def rename_start(project, place, to):
    """きっかけの ID を変える操作。並びの順と、スクリーンごとの上書きを保つ。"""
    data, state = project.saved(project.model.scenes[place.scene]), state_of(project, place) if place.element is None else None
    holder = next(item for item in holders(data) if state is None or item.get("id") == state)
    items = holder.get("triggers", []) if place.element is None else _saved_element(project, place.scene, place.element)["interactions"]
    items = [item | dict(id=to) if item["id"] == place.start else item for item in items]
    result = [dict(op="SetState", scene=place.scene, id=state, values=dict(triggers=items)) if state else
              dict(op="SetScene", id=place.scene, values=dict(triggers=items)) if place.element is None else
              dict(op="SetElement", scene=place.scene, id=place.element, values=dict(interactions=items))]
    for screen in overriding(project, place.scene, place.start):
        kept = actions(project, Place(place.scene, place.element, place.start, place.event, screen))
        result.append(dict(op="SetScreenLayout", screen=screen, layout=place.scene, overrides={place.start: None, to: kept}))
    return result


def shown_on(model, scene, screen=None):
    """scene の動作でレイアウトを開くときに、そのレイアウトを使えるようにしておくスクリーン。"""
    if screen is not None:
        return [screen]
    if model.scenes[scene].kind == "Screen":
        return [scene]
    return [id for id, item in model.scenes.items() if item.kind == "Screen" and scene in screen_transitions(model, id)]


def list_layouts(model, scene, layout, screen=None):
    """scene から layout を開けるように、スクリーンの一覧へ加える操作。"""
    return [dict(op="SetScreenLayout", screen=id, layout=layout) for id in shown_on(model, scene, screen)
            if all(item["layout"] != layout for item in model.scenes[id].data["layouts"])]


def new_action(kind, target):
    action, key = OPENING[kind]
    return {"action": action, key: target}


def crowded(project, place, path):
    """線を加えるときに、置き換えるか分岐にするかを、選ぶ必要があるか。"""
    return any(item["action"] in MOVING or item["action"] == "Branch" for item in inner(actions(project, place), path))


def connect(project, place, path, target, how=None, kind=None):
    """端子から target へ線を引く操作。kind は、同じ操作列で新しく作るシーンの種類。"""
    model = project.model
    new = kind is not None
    kind = kind or model.scenes[target].kind
    whole = with_move(project, place, path, new_action(kind, target), how)
    listed = []
    if kind == "Layout":
        listed = [dict(op="SetScreenLayout", screen=id, layout=target) for id in shown_on(model, place.scene, place.screen)] if new \
            else list_layouts(model, place.scene, target, place.screen)
    return store(project, place, whole) + listed


def with_move(project, place, path, action, how=None):
    """場所 path の並びに、移る動作を加えた、きっかけの全体の並び。how は、すでに移る動作があるときの、置き換えるか分岐にするか。"""
    whole = actions(project, place)
    items = inner(whole, path)
    first = next((index for index, item in enumerate(items) if item["action"] in MOVING or item["action"] == "Branch"), None)
    if first is None:
        items.append(action)
    elif how == REPLACE:
        items[first:] = [action, *(item for item in items[first + 1:] if item["action"] not in MOVING | {"Branch"})]
        if action["action"] in FINAL:
            items.append(items.pop(first))
    elif how == BRANCH:
        branch = next((item for item in items if item["action"] == "Branch"), None)
        if branch is None:
            branch = dict(action="Branch", cases=[dict(name="行き先 1", actions=items[first:])])
            items[first:] = [branch]
        used = {case["name"].casefold() for case in branch["cases"]}
        number = len(branch["cases"]) + 1
        while f"行き先 {number}" in used:
            number += 1
        branch["cases"].append(dict(name=f"行き先 {number}", actions=[action]))
    else:
        raise Problem("INVALID_VALUE", "この端子には、移る動作がすでにあります。")
    return whole


def connect_state(project, place, path, action, target=None, how=None):
    """端子から、ステート target へ移る操作。action が ReturnState なら、target はない。"""
    return store(project, place, with_move(project, place, path, dict(action=action) | (dict(state=target) if target else {}), how))


def change_way(project, place, spot, action):
    """ステートへ移る動作を、GoToState か CallState に替える操作。"""
    whole = actions(project, place)
    items = inner(whole, spot[:-1])
    old = items[spot[-1]]
    # 遷移元の記録を消す設定は、CallState にはない
    items[spot[-1]] = {key: value for key, value in old.items() if key != "clearCalls"} | dict(action=action)
    return store(project, place, whole)


def set_tab(project, scene, element, layout, new=False):
    """タブに対応するレイアウトを決める操作。"""
    listed = [dict(op="SetScreenLayout", screen=id, layout=layout) for id in shown_on(project.model, scene)] if new and layout \
        else list_layouts(project.model, scene, layout) if layout else []
    return [dict(op="SetElement", scene=scene, id=element, values=dict(layout=layout)), *listed]


def store_listed(project, place, items):
    """動作の並びを置き換え、新しく開くようになったレイアウトを、スクリーンの一覧にも加える操作。"""
    def opened(values):
        for item in values:
            if item["action"] == "OpenLayout":
                yield item["layout"]
            for _, following in branches(item):
                yield from opened(following)
    known = set(opened(actions(project, place)))
    result = store(project, place, items)
    for name in dict.fromkeys(opened(items)):
        if name not in known:
            result += list_layouts(project.model, place.scene, name, place.screen)
    return result


def _rewritten(project, change):
    """すべての並びに change を当てはめ、変わったものだけを置き換える操作。change は、並びの場所と動作を受け取って書き換える。"""
    def walk(place, items):
        for item in items:
            change(place, item)
            for _, following in branches(item):
                walk(place, following)
    result = []
    for id, document in project.model.scenes.items():
        places = [Place(id, element and element["id"], item["id"], item["event"]) for element, _, item, _ in starts(document)]
        places += [Place(use["layout"], None, name, None, id) for use in document.data.get("layouts", ()) for name in use["overrides"]]
        for place in places:
            before = actions(project, place)
            after = copy.deepcopy(before)
            walk(place, after)
            if after != before:
                result += store(project, place, after)
    return result


def set_results(project, dialog, results, renamed=None, cancel=KeyError):
    """ダイアログの結果を置き換える操作。renamed は (前の ID, 新しい ID) で、参照も直す。"""
    data = project.model.scenes[dialog].data
    values = dict(results=results)
    cancel = data["cancelResult"] if cancel is KeyError else cancel
    if renamed and cancel == renamed[0]:
        cancel = renamed[1]
    names = {item["id"] for item in results}
    values["cancelResult"] = cancel if cancel in names else None
    result = []
    if renamed:
        old, new = renamed

        def change(place, item):
            if item["action"] == "OpenDialog" and item["dialog"] == dialog and old in item.get("results", {}):
                item["results"] = {new if key == old else key: value for key, value in item["results"].items()}
            if item["action"] == "CloseDialog" and item.get("result") == old and place.scene == dialog:
                item["result"] = new
        result = _rewritten(project, change)
    return [*result, dict(op="SetScene", id=dialog, values=values)]


def result_used(project, dialog, id):
    """結果を使っている場所の数。"""
    count = 0
    for name, document in project.model.scenes.items():
        lists = [following for _, _, _, following in starts(document)]
        lists += [following for use in document.data.get("layouts", ()) for following in use["overrides"].values()]
        for item in (item for following in lists for item in _flat(following)):
            count += bool(item["action"] == "OpenDialog" and item["dialog"] == dialog and item["results"].get(id)
                          or name == dialog and item["action"] == "CloseDialog" and item["result"] == id)
    return count


def _flat(items):
    for item in items:
        yield item
        for _, following in branches(item):
            yield from _flat(following)


def disconnect(project, place, spot):
    """1 つの動作を消す操作。続きの動作も消える。"""
    whole = actions(project, place)
    del inner(whole, spot[:-1])[spot[-1]]
    return store(project, place, whole)


# ---- シーンと配置


def create_scene(kind, id, name="", memo=""):
    """空のシーンを作る操作。"""
    values = {key: value for key, value in dict(name=name, memo=memo).items() if value}
    return dict(op="CreateScene", kind=kind, id=id, values=values)


def settle_places(project, moved=()):
    """まだ位置のないノードを、今の表示の位置に決める操作。1 つを動かしたときに、ほかが動かないようにする。"""
    known = project.model.view.data["nodes"]
    return [move_node(id, place) for id, place in graph.places(project.model).items() if id not in known and id not in moved]


def move_node(id, position):
    return dict(op="SetNodePosition", id=id, position=[round(value) for value in position])


def free_place(project, place, inside=None):
    """place に最も近い、ほかのノードと、番号が inside のもののほかのコンテナに、重ならない位置。"""
    shapes = graph.nodes(project.model)
    places = graph.places(project.model, shapes)
    boxes = [(x, y, *shapes[id].size) for id, (x, y) in places.items()]
    boxes += [graph.frame(item, members, shapes, places) for index, item, members in graph.containers(project.model, shapes) if index != inside]
    return free_spot(place, boxes)


def free_spot(place, boxes):
    """place に最も近い、boxes の (左, 上, 横幅, 縦幅) のどれにも重ならない位置。"""
    # 新しいノードの高さは、まだ端子がないので、低めに見る
    width, height = graph.WIDTH, graph.HEADER + graph.PICTURE
    # グリッドに揃えた位置から始めれば、ずらした先も揃う
    across, down = width + graph.GAP[0], graph.step(height)

    def free(x, y):
        return all(x + width + 20 <= left or left + wide + 20 <= x or y - height - 20 >= top or top - tall - 20 >= y for left, top, wide, tall in boxes)
    steps = range(-12, 13)
    near = sorted((((i * across) ** 2 + (j * down) ** 2, -i, j) for i in steps for j in steps))
    for _, i, j in near:
        spot = place[0] - i * across, place[1] + j * down
        if free(*spot):
            return spot
    return place


def containers(project):
    return copy.deepcopy(project.model.view.data["containers"])


def regroup(project, ids, index=None, shifts=None, **new):
    """シーンを、番号が index のコンテナに移す操作。引数は regrouped と同じとする。"""
    return dict(op="SetContainers", containers=regrouped(containers(project), graph.corners(project.model), "scenes", ids, index, shifts, new))


def regrouped(found, corners, key, ids, index, shifts, new):
    """ids のものを、番号が index のコンテナに移した、コンテナの並び。index がなければ外に出し、new があれば新しいコンテナに入れる。

    found は書き換えてよい並び、corners は今の枠の左上の角、key は中のものの ID を並べた項目とする。
    空になったものは、枠のあった場所に残す。新しいコンテナにまとめ直したときだけは、同じ場所に重なるので消す。
    shifts は、枠を動かしたコンテナの {番号: (X, Y)}。位置を持つものだけを直す。
    """
    emptied = []
    for number, item in enumerate(found):
        before = item[key]
        item[key] = [id for id in before if id not in ids] + (list(ids) if number == index else [])
        if shifts and number in shifts and (item["size"] or not before):
            item["position"] = [round(value + shift) for value, shift in zip(item["position"], shifts[number])]
        if before and not item[key]:
            if item["size"] is None:
                item["position"] = corners[number]
            emptied.append(item)
    if new:
        found = [item for item in found if item not in emptied] + [new | {key: list(ids)}]
    return found


def counted(name, used):
    """name に 1 からの番号を付けた、used と重ならない ID。"""
    used, number = {id.casefold() for id in used}, 1
    while f"{name}{number}".casefold() in used:
        number += 1
    return f"{name}{number}"


def new_scene_id(project, kind):
    return counted(kind, project.model.scenes)


# フロー編集から加えられる部品。動作を持つ種類だけとする
PARTS = ("Button", "TabButton", "CheckBox", "RadioButton", "Slider", "TextInput", "DropDown", "ListView")


def add_part(project, scene, kind, id, text="", prefab=None):
    """動作の起点になる部品を、仮の位置に加える操作。上から順にずらし、位置と見た目はシーン編集で決める。"""
    if kind == "ListView" and prefab is None:
        raise Problem("INVALID_VALUE", "リストビューには、項目に使うプレハブが必要です。")
    area = project.model.project.data["resolution"]["size"]
    count = len(project.model.scenes[scene].data["elements"])
    width, height = max(8, round(area[0] * 0.2)), max(8, round(area[1] * 0.08))
    rows = max(1, int(area[1] * 0.9 // (height * 1.25)))
    column, row = count // rows % 4, count % rows
    rect = dict(anchorMin=[0, 1], anchorMax=[0, 1], pivot=[0, 1],
                position=[round(area[0] * (0.05 + 0.23 * column)), -round(area[1] * 0.05 + row * height * 1.25)], sizeDelta=[width, height])
    element = dict(id=id, type=kind, rect=rect)
    if kind in ("TabButton", "RadioButton"):
        element["group"] = "Group1"
    if kind == "RadioButton":
        element["value"] = id
    if kind == "ListView":
        element["itemPrefab"] = prefab
    if text and kind in ("Button", "TabButton", "CheckBox", "RadioButton"):
        element["text"] = dict(value=text)
    elif text:
        element["name"] = text
    return [dict(op="AddElement", scene=scene, element=element)]
