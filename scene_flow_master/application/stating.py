"""シーン編集での、ステートごとの編集。画面でしたことを、CLI と同じ操作列に直す。ここでは、何も書き換えない。

state は、編集しているステートの ID。None なら、シーン編集か「共通」とする。shown は、画面に示している文書とする。
"""

import copy
import re

from ..core import graph, state_graph, states
from ..core.model import elements
from ..core.problem import Problem
from . import composing, flowing, operations
from .arranging import exact
from .editing import Edit, numbered, walk

PLACE = "anchorMin", "anchorMax", "pivot", "position"
SHOWS = dict(Shown="表示", Frozen="表示（操作を止める）", Hidden="非表示")


def word(document, state):
    """ステートの名前。なければ ID。"""
    return states.find(document, state)["name"] or state


def new_id(document):
    return numbered("State1", {name.casefold() for name in states.names(document)})


def callers(model, document, state):
    """(遷移元の候補か, ステートの ID) の一覧。候補がなければ、ほかのすべてのステートとする。"""
    found = states.candidates(document, state, states.links(model, document))
    return bool(found), found or [id for id in states.names(document) if id != state]


# ---- 表示


def _parents(document):
    """部品の ID をキーとする、親の ID。なければ None。"""
    ids = {path: element["id"] for path, element in elements(document)}
    return {id: ids.get(path[:-2]) for path, id in ids.items()}


def own(document, state, id):
    """その画面での、部品の指定。state が None なら、共通の指定とする。指定がなければ、空とする。"""
    if state is None:
        show = states.machine(document)["common"].get(id)
        return dict(show=show) if show else {}
    return {name: value for name, value in states.find(document, state)["elements"].get(id, {}).items() if value}


def _table(document, state, calls):
    return states.table(document, state, calls) if state is not None else {id: dict(show=show) for id, show in states.machine(document)["common"].items()}


def _effect(parents, table, id, found):
    """親も含めて決まる表示。"""
    if id not in found:
        parent = parents[id]
        outer, show = parent and _effect(parents, table, parent, found), table.get(id, {}).get("show")
        found[id] = (show or "Hidden") if parent is None else outer if show is None or outer == "Hidden" or outer == "Frozen" and show == "Shown" else show
    return found[id]


def shows(document, state, calls=()):
    """部品の ID をキーとする、(表示, ここで指定したものか)。"""
    parents, table, found = _parents(document), _table(document, state, calls), {}
    return {id: (_effect(parents, table, id, found), bool(own(document, state, id).get("show"))) for id in parents}


def without(document, state, calls, id):
    """ここでの指定をやめたときの表示。"""
    parents, table = _parents(document), dict(_table(document, state, calls))
    if state is None or not calls or not states.find(document, state)["keepCaller"]:
        rest = states.machine(document)["common"].get(id) if state is not None else None
    else:
        rest = {"Shown": "Frozen"}.get(show := _table(document, calls[-1], calls[:-1]).get(id, {}).get("show"), show)
    table[id] = dict(show=rest)
    return _effect(parents, table, id, {})


def set_elements(document, state, values):
    return dict(op="SetStateElements", scene=document.id, elements=values) | (dict(state=state) if state is not None else {})


def set_shows(document, state, calls, ids, show, brief=False):
    """表示を変える操作。show が None なら、指定をやめる。brief なら、指定しなくても同じ表示になるときは、書かない。"""
    def value(id):
        kept = None if brief and without(document, state, calls, id) == show else show
        if state is None:
            return kept
        # 位置か Tween の指定がなければ、部品の指定ごと取り除く
        return dict(show=kept) if kept or own(document, state, id).keys() - {"show"} else None
    return [set_elements(document, state, {id: value(id) for id in ids})]


def switched(document, state, calls, id):
    """印を押したときの、次の表示。"""
    return "Shown" if shows(document, state, calls)[id][0] == "Hidden" else "Hidden"


def only(document, state, ids):
    """このステートだけで示す操作。ほかのステートと共通の指定はやめる。親のある部品は、やめると親に従うため、隠す指定にする。"""
    parents, result = _parents(document), []
    if found := [id for id in ids if own(document, None, id)]:
        result.append(set_elements(document, None, {id: None for id in found}))
    for name in states.names(document):
        values = {}
        for id in ids:
            now = own(document, name, id)
            show = "Shown" if name == state else None if parents[id] is None else "Hidden"
            if show != now.get("show"):
                values[id] = dict(show=show) if show or now.keys() - {"show"} else None
        if values:
            result.append(set_elements(document, name, values))
    return result


# ---- 部品を加えたとき


def added(document, state, ids):
    """親のない部品を加えたときに続ける操作。加えた画面で示すようにする。"""
    return [set_elements(document, state, {id: "Shown" for id in ids})] if ids and states.machine(document) else []


def duplicated(project, document, ids, made, shift):
    """複製した部品に、元の部品と同じステートの指定を付ける操作。made は、composing.duplicated の結果。"""
    if not states.machine(document):
        return []
    pairs = {}
    for source, item in zip(composing.copied(project, document, ids), made):
        pairs |= {old["id"]: new["id"] for old, new in zip(walk(source), walk(item["element"]))}
    tops, result = {item["element"]["id"] for item in made}, []
    for state in (None, *states.names(document)):
        values = {}
        for old, new in pairs.items():
            found = copy.deepcopy(own(document, state, old))
            if "position" in found.get("place", {}) and new in tops:
                found["place"]["position"] = composing.shifted(found["place"], shift)
            if found:
                values[new] = found["show"] if state is None else found
        if values:
            result.append(set_elements(document, state, values))
    return result


def released(document, ids):
    """親の外へ出す部品に、親と同じ表示を指定する操作。指定がないと、どのステートでも示さなくなるため。"""
    if not states.machine(document):
        return []
    parents, result = _parents(document), []
    for state in (None, *states.names(document)):
        values = {}
        for id in ids:
            outer = id
            while outer is not None and not (show := own(document, state, outer).get("show")):
                outer = parents[outer]
            if outer not in (None, id):
                values[id] = show if state is None else dict(show=show)
        if values:
            result.append(set_elements(document, state, values))
    return result


# ---- 位置


def rect_of(shown, id):
    """示している配置。"""
    return next(element for _, element in elements(shown) if element["id"] == id)["rect"]


def moving(document, id):
    """この部品の位置を、置き換えているステート。"""
    return [state for state in states.names(document) if own(document, state, id).get("place")]


def borrowed(document, state, calls, id, name):
    """示している位置か Tween（name は place か tweens）が、残している遷移元のものか。"""
    return state is not None and not own(document, state, id).get(name) and bool(states.table(document, state, calls).get(id, {}).get(name))


def own_place(document, shown, state, id, on):
    """このステートだけの位置を、今の位置から始めるか、やめる操作。"""
    return [set_elements(document, state, {id: dict(place={name: rect_of(shown, id)[name] for name in PLACE} if on else None)})]


def _refuse(document, state, calls, id, name):
    if borrowed(document, state, calls, id, name):
        label = dict(place="位置", tweens="Tween")[name]
        raise Problem("INVALID_VALUE", f"{id} の{label}は、残している遷移元のステート「{word(document, calls[-1])}」だけのものです。そのステートを選んで変えるか、「このステートだけの{label}」を選んでください。")


def _span(rect):
    return [exact(high - low) for low, high in zip(rect["anchorMin"], rect["anchorMax"])]


def set_rects(document, shown, state, calls, rects):
    """配置を変える操作。state があれば、そのステートだけの位置を変える。"""
    result, base = [], {element["id"]: element["rect"] for _, element in elements(document)}
    for id, values in rects.items():
        now = rect_of(shown, id)
        values = {name: value for name, value in values.items() if value != now[name]}
        place = {name: value for name, value in values.items() if name in PLACE}
        if place:
            _refuse(document, state, calls, id, "place")
        if state is not None and (values.keys() - place.keys() or _span(now | place) != _span(now)):
            raise Problem("INVALID_VALUE", f"{id} の大きさ、角度、倍率と、親に合わせて伸縮するかは、ステートごとには変えられません。「シーン編集」で変えてください。")
        if (used := moving(document, id)) and _span(now | place) != _span(base[id]):
            raise Problem("INVALID_VALUE", f"{id} は、ステート「{'」「'.join(word(document, name) for name in used)}」で位置を置き換えているため、親に合わせて伸縮するかを変えられません。"
                          "先に、そのステートの「このステートだけの位置」を外してください。")
        if place and state is not None:
            # 書いていない項目が、後で元の部品に合わせて動かないように、すべてを書く
            result.append(set_elements(document, state, {id: dict(place={name: now[name] for name in PLACE} | place)}))
        elif values:
            result.append(composing.set_element(document, id, rect=values))
    return result


def through(project, document, shown, state, calls, items):
    """揃える操作と、アンカーを変える操作を、示している位置の上で行った結果にする操作。"""
    edit = Edit(project, fixed=True)
    target = edit.scene(document.id)
    before = {element["id"]: element["rect"] for _, element in elements(shown)}
    for _, element in elements(target):
        element["rect"] = copy.deepcopy(before[element["id"]])
    operations.apply(edit, copy.deepcopy(items))
    after = {element["id"]: element["rect"] for _, element in elements(edit.filled([target]).scenes[document.id])}
    return set_rects(document, shown, state, calls, {id: rect for id, rect in after.items() if rect != before[id]})


def replacing(document, state, calls, ids):
    """示している位置が、元の部品のものではない部品があるか。位置の操作を、through で行う目安にする。"""
    table = states.table(document, state, calls) if state is not None else {}
    return any(table.get(id, {}).get("place") or moving(document, id) for id in ids)


# ---- Tween


def own_tweens(document, shown, state, id, on):
    """このステートだけの Tween を、今の Tween から始めるか、やめる操作。"""
    found = composing.tweens_of(shown, id)
    return [set_elements(document, state, {id: dict(tweens={phase: found[phase] for phase in ("enter", "exit")} if on else None)})]


def set_tweens(document, state, calls, id, tweens):
    """出現か消失の Tween を変える操作。tweens は、変えるものだけを持つ。id が None なら、シーン全体とする。"""
    if id is not None:
        _refuse(document, state, calls, id, "tweens")
        if state is not None:
            found = {} if own(document, state, id).get("tweens") else composing.tweens_of(document, id)
            return [set_elements(document, state, {id: dict(tweens={phase: found[phase] for phase in ("enter", "exit") if phase in found} | tweens)})]
    return [composing.set_tweens(document, id, phase, items) for phase, items in tweens.items()]


def preset(model, name):
    """登録した Tween の、出現と消失。"""
    found = model.styles.data["tweenPresets"][name]["tweens"]
    return {phase: copy.deepcopy(found[phase]) for phase in ("enter", "exit")}


def use_tweens(document, state, id, tweens):
    """このステートだけの Tween を、tweens に替える操作。"""
    return [set_elements(document, state, {id: dict(tweens=tweens)})]


def apply_preset(model, document, state, calls, id, name):
    """登録した Tween を当てはめる操作。"""
    if state is not None and id is not None:
        return set_tweens(document, state, calls, id, preset(model, name))
    return [composing.apply_preset(model, document, id, name)]


# ---- ステート


def create(document, id, name="", memo=""):
    """最初のステートなら、今ある部品をすべて共通に入れ、見た目が急に変わらないようにする。"""
    values = {key: value for key, value in dict(name=name, memo=memo).items() if value}
    return [dict(op="CreateState", scene=document.id, id=id) | (dict(values=values) if values else {}) | ({} if states.machine(document) else dict(keepShown=True))]


def set_state(document, id, **values):
    return [dict(op="SetState", scene=document.id, id=id, values=values)]


def set_machine(document, **values):
    return [dict(op="SetStateMachine", scene=document.id, values=values)]


# ---- 遷移図

def put_node(document, id, place):
    return dict(op="SetStatePosition", scene=document.id, id=id, position=[round(value) for value in place])


def settle_places(model, document, moved=()):
    """まだ位置のないノードを、今の表示の位置に決める操作。1 つを動かすか加えたときに、ほかが動かないようにする。"""
    if not states.machine(document):
        return []
    known = model.view.data["stateNodes"].get(document.id, {})
    return [put_node(document, id, place) for id, place in state_graph.places(model, document).items() if id not in known and id not in moved]


def free_place(model, document, place, inside=None):
    """place に最も近い、ほかのノードと、番号が inside のもののほかのコンテナに、重ならない位置。"""
    if not states.machine(document):
        return place
    shapes = state_graph.nodes(model, document)
    places = state_graph.places(model, document, shapes)
    boxes = [(*spot, *shapes[id].size) for id, spot in places.items()]
    boxes += [graph.frame(item, members, shapes, places) for index, item, members in state_graph.containers(model, document, shapes) if index != inside]
    return flowing.free_spot(place, boxes)


def containers(model, document):
    return copy.deepcopy(model.view.data["stateContainers"].get(document.id, []))


def set_containers(document, found):
    return dict(op="SetStateContainers", scene=document.id, containers=found)


def regroup(model, document, ids, index=None, shifts=None, **new):
    """ステートを、番号が index のコンテナに移す操作。引数は flowing.regrouped と同じとする。"""
    return set_containers(document, flowing.regrouped(containers(model, document), state_graph.corners(model, document), "states", ids, index, shifts, new))


def returns(model, document, state):
    """「前のステートに戻る」動作で、戻る先になりうるステート。"""
    return states.ordered(document, states.callers(document, states.links(model, document)).get(state, set()) - {None})


def problem_state(document, problem):
    """検証の問題が示すステート。なければ None。"""
    names = states.names(document)
    found = re.match(r"stateMachine\.states\[(\d+)\]", str(problem.place.get("path", "")))
    if found and int(found[1]) < len(names):
        return names[int(found[1])]
    return problem.place.get("state") if problem.place.get("state") in names else None
