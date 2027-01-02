"""一括操作。documents/04-CliSpecification.md 第 4 章の操作を、Edit に適用する。

項目の一覧は tools/make_schema.py の OPERATIONS に置き、ここには動作だけを書く。
"""

import copy

from ..adapters import json_io
from ..core import dataset, graph, scene_groups, state_graph
from ..core.model import SCENE_KINDS, Document, elements, ordered
from ..core.problem import Problem, Problems
from . import arranging
from .editing import FOLDERS, Key, merge, numbered

OPERATIONS = {}
# values では変えられない項目
FIXED = {"type", "formatVersion", "id", "kind"}


def operation(function):
    """関数の名前を PascalCase にしたものを、操作の名前とする。"""
    OPERATIONS["".join(part.capitalize() for part in function.__name__.split("_"))] = function
    return function


def read(raw):
    """操作列を読み、形式を確かめる。"""
    found = []
    data = json_io.load(raw, "Operations", found.append)
    if data is None:
        raise Problems([_numbered(item) for item in found])
    return data["operations"]


def _numbered(problem):
    """operations[2].id のような場所を、操作の番号と、その中の場所に分ける。"""
    head, _, rest = problem.place.get("path", "").partition("]")
    if not head.startswith("operations["):
        return problem
    place = {key: value for key, value in problem.place.items() if key not in ("path", "element")}
    place |= dict(operation=int(head.removeprefix("operations["))) | (dict(path=rest.lstrip(".")) if rest else {})
    return Problem(problem.code, problem.message, **place)


def apply(edit, items):
    for number, item in enumerate(items):
        edit.operation = number
        OPERATIONS[item["op"]](edit, item)
    edit.operation = None


def _values(edit, values, *more):
    """values で変えてはならない項目を断る。"""
    for name in values:
        if name == "locked":
            raise edit.problem("INVALID_VALUE", "locked は、Lock と Unlock で変えてください。", path="values.locked")
        if name in FIXED or name in more:
            raise edit.problem("INVALID_VALUE", f"{name} は、values では変えられません。", path=f"values.{name}")
    return values


def _insert(items, index, value):
    items.insert(len(items) if index is None else index, value)


def _unlocked(value):
    """複製には、ロックを引き継がない。"""
    value.pop("locked", None)
    for item in value.get("elements", []) + value.get("children", []) + ([value["root"]] if "root" in value else []):
        _unlocked(item)
    return value


# ---- プロジェクトと入力


@operation
def set_project(edit, item):
    document, values = edit.model.project, _values(edit, item["values"])
    if "inputs" in values:
        _fill_inputs(document)
    mode = document.data["resolution"]["mode"]
    merge(document.data, values)
    edit.check(document)
    if document.data["resolution"]["mode"] != mode:
        edit.confirm("解像度の種類を変えます。すべてのシーンの表示が変わります。", document, path="resolution.mode")


def _fill_inputs(document):
    """既定の割り当ては、一部だけを変えられるように、すべての項目を書いた形にする。"""
    document.data["inputs"] = json_io.filled("SceneFlowProject", document.data)["inputs"]
    return document.data["inputs"]


def _entry(edit, table, id, label):
    if id not in table:
        raise edit.problem("UNKNOWN_ID", f"{label} {id} は存在しません。", value=id)
    return table[id]


def _set_entry(edit, document, group, label, item):
    """ID をキーとする表の 1 件を変える。なければ作る。"""
    table = document.data.setdefault(group, {})
    if item["id"] not in table:
        edit.new_name(item["id"], table, label)
    table[item["id"]] = merge(table.get(item["id"], {}), item["values"])
    edit.check(document, (group, item["id"]))


def _rename_entry(edit, document, group, label, item, kinds):
    table = document.data.get(group, {})
    _entry(edit, table, item["id"], label)
    edit.new_name(item["to"], table.keys() - {item["id"]}, label)
    places = edit.places(kinds, item["id"])
    edit.replace([(document, (group, Key(item["id"])))], item["id"], item["to"])
    edit.replace(places, item["id"], item["to"])


def _delete_entry(edit, document, group, label, item, kinds):
    table = document.data.get(group, {})
    _entry(edit, table, item["id"], label)
    edit.refuse_used(edit.places(kinds, item["id"]), f"{label} {item['id']} ")
    del table[item["id"]]


@operation
def rename_selection(edit, item):
    """選んだものの名前を変え、使っている部品と動作も直す。"""
    document, old, new = edit.model.project, item["id"], item["to"]
    table = document.data.get("selections", {})
    _entry(edit, table, old, "選んだもの")
    if new != old and new in table:
        raise edit.problem("DUPLICATE_ID", f"選んだもの {new} がすでに存在します。", document, value=new)
    places = edit.places({"selection"}, old)
    edit.replace([(document, ("selections", Key(old))), *places], old, new)


@operation
def set_test_data(edit, item):
    """確認用データを変える。なければ作る。"""
    tests, id = edit.model.tests, item["id"]
    if id not in tests:
        edit.new_name(id, tests, "確認用データ")
        tests[id] = Document("TestData", f"{FOLDERS['TestData']}/{id}.json", dict(type="TestData", formatVersion=1), id)
    merge(tests[id].data, _values(edit, item["values"]))
    edit.check(tests[id])


def _test(edit, id):
    return _entry(edit, edit.model.tests, id, "確認用データ")


@operation
def rename_test_data(edit, item):
    _rename_document(edit, edit.model.tests, _test(edit, item["id"]), item["to"], {"test-data"}, "確認用データ")


@operation
def delete_test_data(edit, item):
    _delete_document(edit, edit.model.tests, _test(edit, item["id"]), edit.places({"test-data"}, item["id"]), "確認用データ")


@operation
def set_input(edit, item):
    _fill_inputs(edit.model.project)
    _set_entry(edit, edit.model.project, "inputs", "入力", item)


def _custom_input(edit, id):
    if id in edit.model.schemas["SceneFlowProject"]["properties"]["inputs"]["properties"]:
        raise edit.problem("INVALID_VALUE", f"{id} は既定の入力のため、名前の変更と削除はできません。", value=id)


@operation
def rename_input(edit, item):
    _custom_input(edit, item["id"])
    _fill_inputs(edit.model.project)
    _rename_entry(edit, edit.model.project, "inputs", "入力", item, {"input"})


@operation
def delete_input(edit, item):
    _custom_input(edit, item["id"])
    _delete_entry(edit, edit.model.project, "inputs", "入力", item, {"input"})


# ---- シーンとプレハブ


def _add_document(edit, kind, id, data):
    """新しい文書を加える。"""
    table, label = (edit.model.prefabs, "プレハブ") if kind == "Prefab" else (edit.model.scenes, "シーン")
    edit.new_name(id, table, label)
    table[id] = Document(kind, f"{FOLDERS[kind]}/{id}.json", data, id)
    edit.check(table[id])
    return table[id]


@operation
def create_scene(edit, item):
    values = copy.deepcopy(item.get("values", {}))
    for name in ("type", "formatVersion"):
        if name in values:
            raise edit.problem("INVALID_VALUE", f"{name} は、values には書けません。", path=f"values.{name}")
    _add_document(edit, item["kind"], item["id"], dict(type=item["kind"], formatVersion=1) | values)


@operation
def set_scene(edit, item):
    document = edit.scene(item["id"])
    edit.guard(document)
    merge(document.data, _values(edit, item["values"], "elements"))
    edit.check(document)


def _duplicate(edit, source, id):
    document = _add_document(edit, source.kind, id, _unlocked(copy.deepcopy(source.data)))
    # 自分自身への参照は、複製を指すようにする
    if source.kind != "Prefab":
        edit.replace(edit.places({"scene", source.kind.lower()}, source.id, document), source.id, id)
        for path, element in elements(document):
            for move in element.get("navigation", {}).values():
                if isinstance(move, dict) and move["scene"] == source.id:
                    move["scene"] = id
    return document


@operation
def duplicate_scene(edit, item):
    _duplicate(edit, edit.scene(item["id"]), item["to"])
    for name in ("stateNodes", "stateContainers"):
        found = edit.model.view.data.get(name, {})
        if item["id"] in found:
            found[item["to"]] = copy.deepcopy(found[item["id"]])


def _rename_document(edit, table, document, to, kinds, label):
    edit.guard(document)
    edit.new_name(to, table.keys() - {document.id}, label)
    places = edit.places(kinds, document.id)
    renamed = Document(document.kind, f"{FOLDERS[document.kind]}/{to}.json", document.data, to)
    edit.replace(places, document.id, to)
    del table[document.id]
    table[to] = renamed


@operation
def rename_scene(edit, item):
    document = edit.scene(item["id"])
    _rename_document(edit, edit.model.scenes, document, item["to"], {"scene", document.kind.lower()}, "シーン")
    for name in ("nodes", "stateNodes", "stateContainers"):
        found = edit.model.view.data.get(name, {})
        if item["id"] in found:
            found[item["to"]] = found.pop(item["id"])
    if order := edit.model.view.data.get("order"):
        order[:] = [item["to"] if id == item["id"] else id for id in order]
    for container in (*edit.model.view.data.get("containers", ()), *edit.model.view.data.get("sceneGroups", ())):
        container["scenes"] = [item["to"] if id == item["id"] else id for id in container.get("scenes", ())]


def _delete_document(edit, table, document, places, label):
    edit.guard(document)
    for path, element in elements(document):
        edit.guard_inside(document, element)
    edit.refuse_used([place for place in places if place[0] is not document], f"{label} {document.id} ")
    edit.confirm(f"{label} {document.id} を削除します。", document, value=document.id)
    del table[document.id]


@operation
def delete_scene(edit, item):
    document = edit.scene(item["id"])
    # 空になるコンテナは、枠のあった場所に残す
    corners = graph.corners(edit.filled()) if edit.model.view.data.get("containers") else []
    _delete_document(edit, edit.model.scenes, document, edit.places({"scene", document.kind.lower()}, document.id), "シーン")
    for name in ("nodes", "stateNodes", "stateContainers"):
        edit.model.view.data.get(name, {}).pop(item["id"], None)
    if order := edit.model.view.data.get("order"):
        order[:] = [id for id in order if id != item["id"]]
    for group in edit.model.view.data.get("sceneGroups", ()):
        group["scenes"] = [id for id in group.get("scenes", ()) if id != item["id"]]
    _leave_containers(edit.model.view.data.get("containers", ()), corners, "scenes", item["id"])


def _leave_containers(containers, corners, key, id):
    """消したものを、コンテナから外す。空になるものは、枠のあった場所 corners に残す。"""
    for container, corner in zip(containers, corners):
        if id in container[key]:
            container[key].remove(id)
            if not container[key] and container.get("size") is None:
                container["position"] = corner


def _state_containers(edit, document):
    return edit.model.view.data.get("stateContainers", {}).get(document.id, [])


@operation
def create_prefab(edit, item):
    values = copy.deepcopy(item.get("values", {}))
    for name in ("type", "formatVersion"):
        if name in values:
            raise edit.problem("INVALID_VALUE", f"{name} は、values には書けません。", path=f"values.{name}")
    if "fromElement" in item:
        if "root" in values:
            raise edit.problem("INVALID_VALUE", "root と fromElement は、どちらか 1 つを指定してください。", path="values.root")
        source = edit.scene(item["fromElement"]["scene"])
        values["root"] = _unlocked(copy.deepcopy(edit.find(source, item["fromElement"]["element"])[1]))
        _without_interactions(values["root"])
    _add_document(edit, "Prefab", item["id"], dict(type="Prefab", formatVersion=1) | values)


def _without_interactions(element):
    """プレハブの中には、操作の動作を書けない。"""
    element.pop("interactions", None)
    for item in element.get("children", ()):
        _without_interactions(item)


@operation
def set_prefab(edit, item):
    document = edit.prefab(item["id"])
    edit.guard(document)
    merge(document.data, _values(edit, item["values"], "root"))
    edit.check(document)


@operation
def duplicate_prefab(edit, item):
    _duplicate(edit, edit.prefab(item["id"]), item["to"])


@operation
def rename_prefab(edit, item):
    _rename_document(edit, edit.model.prefabs, edit.prefab(item["id"]), item["to"], {"prefab"}, "プレハブ")


@operation
def delete_prefab(edit, item):
    document = edit.prefab(item["id"])
    _delete_document(edit, edit.model.prefabs, document, edit.places({"prefab"}, document.id), "プレハブ")


# ---- 使うレイアウト


def _screen(edit, id):
    document = edit.scene(id)
    if document.kind != "Screen":
        raise edit.problem("INVALID_VALUE", f"{id} は、スクリーンではありません。", document, value=id)
    edit.guard(document)
    return document


def _used_layout(edit, document, id):
    for index, entry in enumerate(document.data.get("layouts", ())):
        if entry["layout"] == id:
            return index
    raise edit.problem("UNKNOWN_ID", f"スクリーン {document.id} は、レイアウト {id} を使っていません。", document, value=id)


@operation
def set_screen_layout(edit, item):
    document = _screen(edit, item["screen"])
    layouts = document.data.setdefault("layouts", [])
    entry = next((entry for entry in layouts if entry["layout"] == item["layout"]), None)
    if entry is None:
        if edit.scene(item["layout"]).kind != "Layout":
            raise edit.problem("INVALID_VALUE", f"{item['layout']} は、レイアウトではありません。", document, value=item["layout"])
        entry = dict(layout=item["layout"])
        _insert(layouts, item.get("index"), entry)
    elif "index" in item:
        layouts.remove(entry)
        layouts.insert(item["index"], entry)
    merge(entry, {key: item[key] for key in ("initial", "overrides") if key in item})
    edit.check(document, ("layouts", layouts.index(entry)))


@operation
def remove_screen_layout(edit, item):
    document = _screen(edit, item["screen"])
    del document.data["layouts"][_used_layout(edit, document, item["layout"])]


@operation
def move_screen_layout(edit, item):
    document = _screen(edit, item["screen"])
    layouts = document.data.get("layouts", [])
    layouts.insert(item["index"], layouts.pop(_used_layout(edit, document, item["layout"])))


# ---- UI 部品


def _put(edit, document, parent, index, element):
    """部品を入れて、その場所を返す。parent が None なら、シーンの直下とする。"""
    if parent is None:
        if document.kind == "Prefab":
            raise edit.problem("INVALID_VALUE", "プレハブの根は 1 つだけです。parent を指定してください。", document)
        edit.guard(document)
        path, items = ("elements",), document.data.setdefault("elements", [])
    else:
        path, found = edit.find(document, parent)
        edit.guard(document, path)
        if found["type"] not in ("Panel", "ScrollArea", "TabView"):
            raise edit.problem("INVALID_VALUE", f"{found['type']} は、子を持てません。", document, element=parent)
        if found["type"] == "TabView" and element["type"] != "TabButton":
            raise edit.problem("INVALID_VALUE", "TabView の中には、TabButton だけを置けます。", document, element=parent)
        path, items = (*path, "children"), found.setdefault("children", [])
    _insert(items, index, element)
    # 同じ内容の部品があっても、入れたものの場所を返す
    path = (*path, next(number for number, value in enumerate(items) if value is element))
    edit.check(document, path)
    return path


def _parent(edit, document, path):
    """場所が示す部品の、親の ID。"""
    if path[-2] != "children":
        return None
    return edit.siblings(document, path[:-1])["id"]


@operation
def add_element(edit, item):
    document, element = edit.owner(item), copy.deepcopy(item["element"])
    names, triggers = edit.used_names(document)
    _put(edit, document, item.get("parent"), item.get("index"), element)
    for _, found in elements(Document("Prefab", "", dict(root=element))):
        for id, used, label in [(found["id"], names, "部品")] + [
                (start["id"], triggers, "きっかけ") for start in found.get("interactions", ())]:
            if id.casefold() in used:
                raise edit.problem("DUPLICATE_ID", f"{label} {id} がすでに存在します。", document, value=id)
            used.add(id.casefold())


@operation
def set_element(edit, item):
    document = edit.owner(item)
    path, element = edit.find(document, item["id"])
    edit.guard(document, path)
    merge(element, _values(edit, item["values"], "children"))
    edit.check(document, path)


@operation
def duplicate_element(edit, item):
    document = edit.owner(item)
    path, source = edit.find(document, item["id"])
    element = _unlocked(copy.deepcopy(source))
    edit.new_name(item["to"], [found["id"] for _, found in elements(document)], "部品")
    names = edit.rename_inside(element, document, item["to"])
    # 複製も、元の部品と同じステートで示す
    for table in _state_tables(document):
        table.update({new: copy.deepcopy(table[old]) for old, new in names.items() if old in table})
    if "parent" in item or path == ("root",):
        _put(edit, document, item.get("parent"), item.get("index"), element)
    else:
        _put(edit, document, _parent(edit, document, path), item.get("index", path[-1] + 1), element)


@operation
def rename_element(edit, item):
    document = edit.owner(item)
    path, element = edit.find(document, item["id"])
    edit.guard(document, path)
    edit.new_name(item["to"], {found["id"] for _, found in elements(document)} - {item["id"]}, "部品")
    places = edit.element_places(document, item["id"])
    element["id"] = item["to"]
    edit.replace(places, item["id"], item["to"])


@operation
def delete_element(edit, item):
    document = edit.owner(item)
    path, element = edit.find(document, item["id"])
    if path == ("root",):
        raise edit.problem("INVALID_VALUE", "プレハブの根は、削除できません。", document, element=item["id"])
    edit.guard(document, path)
    edit.guard_inside(document, element)
    gone = {found["id"] for _, found in elements(Document("Prefab", "", dict(root=element)))}
    for name in sorted(gone):
        edit.refuse_used([(other, spot) for other, spot in edit.element_places(document, name)
                          if not (other is document and (spot[:len(path)] == path or spot[0] == "suppressedWarnings" or isinstance(spot[-1], Key)))], f"部品 {name} ")
    _refuse_overridden(edit, document, {start["id"] for _, found in elements(Document("Prefab", "", dict(root=element)))
                                        for start in found.get("interactions", ())})
    _drop_marks(document, gone)
    edit.siblings(document, path).remove(element)


def _state_tables(document):
    """部品の ID をキーとする、ステートの指定の表。共通のものを先とする。"""
    machine = document.data.get("stateMachine")
    holders = [(machine, "common"), *((state, "elements") for state in machine["states"])] if machine else []
    return [holder[name] for holder, name in holders if name in holder]


def _drop_marks(document, gone):
    """なくなる部品に付けた、ステートの指定と、警告の抑制を取り除く。"""
    for table in _state_tables(document):
        for id in gone & table.keys():
            del table[id]
    if "suppressedWarnings" in document.data:
        document.data["suppressedWarnings"] = [entry for entry in document.data["suppressedWarnings"] if entry.get("element") not in gone]


def _refuse_overridden(edit, document, triggers):
    """スクリーンが動作を上書きしているきっかけは、取り除けない。"""
    for other in edit.model.scenes.values():
        for index, entry in enumerate(other.data.get("layouts", ())):
            if entry["layout"] == document.id:
                for name in sorted(triggers & entry.get("overrides", {}).keys()):
                    edit.refuse_used([(other, ("layouts", index, "overrides", name))], f"きっかけ {name} ")


@operation
def move_element(edit, item):
    document = edit.owner(item)
    path, element = edit.find(document, item["id"])
    if path == ("root",):
        raise edit.problem("INVALID_VALUE", "プレハブの根は、動かせません。", document, element=item["id"])
    edit.guard(document, path)
    target = edit.scene(item["toScene"]) if "toScene" in item else document
    parent = item.get("parent") if target is not document or "parent" in item else _parent(edit, document, path)
    keep = item.get("keepPosition", True) and (target is not document or parent != _parent(edit, document, path))
    old = arranging.node(edit, document, item["id"]) if keep else None
    if target is document:
        if parent in {found["id"] for _, found in elements(Document("Prefab", "", dict(root=element)))}:
            raise edit.problem("INVALID_VALUE", "自分の子孫の中へは、動かせません。", document, element=item["id"])
        edit.siblings(document, path).remove(element)
    else:
        edit.guard_inside(document, element)
        gone = {found["id"] for _, found in elements(Document("Prefab", "", dict(root=element)))}
        _drop_marks(document, gone)
        edit.siblings(document, path).remove(element)
        edit.rename_inside(element, target)
    path = _put(edit, target, parent, item.get("index"), element)
    if keep:
        arranging.keep(edit, target, element, old)
        edit.check(target, path)


def _movable(edit, document, ids):
    """位置を変える部品。自動で整列する部品と、親子の関係にある組は、動かせない。"""
    paths = {}
    for id in ids:
        paths[id] = path = edit.find(document, id)[0]
        edit.guard(document, path)
        if path == ("root",):
            raise edit.problem("INVALID_VALUE", "プレハブの根は、動かせません。", document, element=id)
    for id, path in paths.items():
        if any(other != path and path[:len(other)] == other for other in paths.values()):
            raise edit.problem("INVALID_VALUE", f"{id} の親も指定されています。", document, element=id)
    stage = edit.stage(document)
    nodes = [arranging.found(stage, id) for id in ids]
    for node in nodes:
        if node.arranged:
            raise edit.problem("INVALID_VALUE", f"{node.key} の位置は、親が自動で整列しています。", document, element=node.key)
    return stage, nodes


@operation
def align_elements(edit, item):
    document = edit.owner(item)
    arranging.align(edit, document, *_movable(edit, document, item["ids"]), item["mode"])


@operation
def distribute_elements(edit, item):
    document = edit.owner(item)
    if "spacing" not in item and len(item["ids"]) < 3:
        raise edit.problem("INVALID_VALUE", "spacing を省く場合は、3 つ以上を指定してください。", document)
    arranging.distribute(edit, document, *_movable(edit, document, item["ids"]), item["mode"], item.get("spacing"))


@operation
def set_anchor(edit, item):
    document = edit.owner(item)
    path, element = edit.find(document, item["id"])
    edit.guard(document, path)
    old = arranging.node(edit, document, item["id"]) if item.get("keepPosition", True) else None
    element["rect"] |= {key: item[key] for key in ("anchorMin", "anchorMax", "pivot") if key in item}
    if old and not old.arranged and path != ("root",):
        arranging.keep(edit, document, element, old)
    edit.check(document, path)


@operation
def apply_tween_preset(edit, item):
    document = edit.owner(item)
    path, element = edit.find(document, item["id"])
    edit.guard(document, path)
    preset = _entry(edit, edit.model.styles.data.get("tweenPresets", {}), item["preset"], "登録した Tween")
    element["tweens"] = copy.deepcopy(preset["tweens"])


# ---- きっかけ


def _set_start(edit, document, path, holder, group, value):
    """同じ ID のきっかけを置き換える。なければ加える。"""
    items = holder.setdefault(group, [])
    index = next((number for number, entry in enumerate(items) if entry["id"] == value.get("id")), len(items))
    items[index:index + 1] = [copy.deepcopy(value)]
    edit.check(document, path)


def _delete_start(edit, document, holder, group, id):
    items = holder.get(group, [])
    if all(entry["id"] != id for entry in items):
        raise edit.problem("UNKNOWN_ID", f"きっかけ {id} は存在しません。", document, value=id)
    _refuse_overridden(edit, document, {id})
    holder[group] = [entry for entry in items if entry["id"] != id]


@operation
def set_interaction(edit, item):
    document = edit.scene(item["scene"])
    path, element = edit.find(document, item["element"])
    edit.guard(document, path)
    _set_start(edit, document, path, element, "interactions", item["interaction"])


@operation
def delete_interaction(edit, item):
    document = edit.scene(item["scene"])
    path, element = edit.find(document, item["element"])
    edit.guard(document, path)
    _delete_start(edit, document, element, "interactions", item["interaction"])


@operation
def set_trigger(edit, item):
    document = edit.scene(item["scene"])
    edit.guard(document)
    holder = document.data if "state" not in item else _state(edit, document, item["state"])
    other = _holder(document, item["trigger"].get("id") if isinstance(item["trigger"], dict) else None)
    if other is not None and other is not holder:
        raise edit.problem("DUPLICATE_ID", f"きっかけ {item['trigger']['id']} が、シーンか、ほかのステートにあります。", document, value=item["trigger"]["id"])
    _set_start(edit, document, (), holder, "triggers", item["trigger"])


@operation
def delete_trigger(edit, item):
    document = edit.scene(item["scene"])
    edit.guard(document)
    holder = _holder(document, item["trigger"])
    _delete_start(edit, document, document.data if holder is None else holder, "triggers", item["trigger"])


# ---- ステート


def _machine(edit, document):
    machine = document.data.get("stateMachine")
    if not machine:
        raise edit.problem("INVALID_VALUE", f"{document.id} に、ステートはありません。CreateState で作ってください。", document)
    return machine


def _state(edit, document, id):
    found = next((state for state in _machine(edit, document)["states"] if state["id"] == id), None)
    if found is None:
        raise edit.problem("UNKNOWN_ID", f"ステート {id} は存在しません。", document, value=id)
    return found


def _holder(document, id):
    """きっかけの入っている、シーンかステート。なければ None。"""
    machine = document.data.get("stateMachine") or dict(states=[])
    return next((holder for holder in (document.data, *machine["states"]) if any(start["id"] == id for start in holder.get("triggers", ()))), None)


def _machine_scene(edit, item):
    document = edit.scene(item["scene"])
    edit.guard(document)
    return document


@operation
def set_state_machine(edit, item):
    """ステートの全体の設定。null なら、ステートを使わないシーンに戻す。"""
    document = _machine_scene(edit, item)
    machine = _machine(edit, document)
    if item["values"] is None:
        for state in machine["states"]:
            _refuse_state(edit, document, state, True)
        edit.confirm(f"{document.id} のステートを、すべて削除します。", document, path="stateMachine")
        del document.data["stateMachine"]
        for name in ("stateNodes", "stateContainers"):
            edit.model.view.data.get(name, {}).pop(document.id, None)
        return
    for name in item["values"]:
        if name not in ("initial", "onReturn"):
            raise edit.problem("INVALID_VALUE", f"{name} は、SetStateMachine では変えられません。", document, path=f"values.{name}")
    if "initial" in item["values"]:
        _state(edit, document, item["values"]["initial"])
    merge(machine, item["values"])
    edit.check(document, ("stateMachine",))


@operation
def create_state(edit, item):
    """最初に作ったものを、最初のステートとする。keepShown なら、最初に作るときに、今ある部品をすべて共通に入れる。"""
    document = _machine_scene(edit, item)
    machine = document.data.get("stateMachine")
    if not machine:
        common = {element["id"]: "Shown" for element in document.data.get("elements", ())} if item.get("keepShown") else {}
        machine = document.data["stateMachine"] = dict(initial=item["id"], common=common, states=[])
    edit.new_name(item["id"], [state["id"] for state in machine["states"]], "ステート")
    _insert(machine["states"], item.get("index"), merge(dict(id=item["id"]), _values(edit, item.get("values", {}))))
    edit.check(document, ("stateMachine",))


@operation
def set_state(edit, item):
    document = _machine_scene(edit, item)
    merge(_state(edit, document, item["id"]), _values(edit, item["values"], "elements"))
    edit.check(document, ("stateMachine",))


@operation
def set_state_elements(edit, item):
    """部品ごとの指定。state を省くと、共通の指定とする。表示だけなら、値を直接書ける。null は、指定を取り除く。"""
    document, shared = _machine_scene(edit, item), item.get("state") is None
    table = _machine(edit, document).setdefault("common", {}) if shared else _state(edit, document, item["state"]).setdefault("elements", {})
    for id, value in item["elements"].items():
        edit.guard(document, edit.find(document, id)[0])
        if shared and isinstance(value, dict):
            raise edit.problem("INVALID_VALUE", "共通の指定には、Shown、Frozen、Hidden のどれかを書いてください。", document, element=id)
        if not shared and isinstance(value, str):
            value = dict(show=value)
        merge(table, {id: value})
        if table.get(id) == {}:
            del table[id]
    edit.check(document, ("stateMachine",))


@operation
def duplicate_state(edit, item):
    """きっかけの ID は、重ならないように付け直す。"""
    document = _machine_scene(edit, item)
    found, items = copy.deepcopy(_state(edit, document, item["id"])), document.data["stateMachine"]["states"]
    edit.new_name(item["to"], [state["id"] for state in items], "ステート")
    used = edit.used_names(document)[1]
    for start in found.get("triggers", ()):
        old = start["id"]
        start["id"] = numbered((item["to"] + old[len(item["id"]):] if old.startswith(item["id"]) else old)[:64], used)
        edit.note(document, old, start["id"])
    found["id"] = item["to"]
    items.insert([state["id"] for state in items].index(item["id"]) + 1, found)


def _state_places(edit, document, id):
    """ステートの ID を使っている場所。スクリーンが上書きした、レイアウトの動作も含む。"""
    return edit.places({"state"}, id, document)


@operation
def rename_state(edit, item):
    document = _machine_scene(edit, item)
    found = _state(edit, document, item["id"])
    edit.new_name(item["to"], [state["id"] for state in document.data["stateMachine"]["states"] if state is not found], "ステート")
    edit.replace(_state_places(edit, document, item["id"]), item["id"], item["to"])
    found["id"] = item["to"]
    nodes = edit.model.view.data.get("stateNodes", {}).get(document.id, {})
    if item["id"] in nodes:
        nodes[item["to"]] = nodes.pop(item["id"])
    for container in _state_containers(edit, document):
        container["states"] = [item["to"] if id == item["id"] else id for id in container["states"]]


@operation
def move_state(edit, item):
    document = _machine_scene(edit, item)
    found, items = _state(edit, document, item["id"]), document.data["stateMachine"]["states"]
    items.remove(found)
    items.insert(item["index"], found)


def _refuse_state(edit, document, state, whole=False):
    """ほかから使われているステートは、取り除けない。whole なら、ステートの全体を取り除くときとする。"""
    index = document.data["stateMachine"]["states"].index(state)
    own = ("stateMachine",) if whole else ("stateMachine", "states", index)
    edit.refuse_used([(other, spot) for other, spot in _state_places(edit, document, state["id"]) if spot[:len(own)] != own], f"ステート {state['id']} ")
    _refuse_overridden(edit, document, {start["id"] for start in state.get("triggers", ())})


@operation
def delete_state(edit, item):
    document = _machine_scene(edit, item)
    found = _state(edit, document, item["id"])
    _refuse_state(edit, document, found)
    containers, corners = _state_containers(edit, document), []
    if containers:
        shown = edit.filled()
        corners = state_graph.corners(shown, shown.scenes[document.id])
    document.data["stateMachine"]["states"].remove(found)
    edit.model.view.data.get("stateNodes", {}).get(document.id, {}).pop(item["id"], None)
    _leave_containers(containers, corners, "states", item["id"])


@operation
def set_state_position(edit, item):
    document = edit.scene(item["scene"])
    _state(edit, document, item["id"])
    nodes = edit.model.view.data.setdefault("stateNodes", {}).setdefault(document.id, {})
    if item["position"] is None:
        nodes.pop(item["id"], None)
    else:
        nodes[item["id"]] = dict(position=item["position"])


@operation
def arrange_states(edit, item):
    _machine(edit, edit.scene(item["scene"]))
    shown = edit.filled()
    places, blank = state_graph.arrangement(shown, shown.scenes[item["scene"]])
    edit.model.view.data.setdefault("stateNodes", {})[item["scene"]] = {id: dict(position=list(place)) for id, place in places.items()}
    for index, place in blank.items():
        edit.model.view.data["stateContainers"][item["scene"]][index]["position"] = list(place)


@operation
def set_state_containers(edit, item):
    """1 つのシーンの、ステートのコンテナをすべて置き換える。"""
    document = edit.scene(item["scene"])
    _machine(edit, document)
    table = edit.model.view.data.setdefault("stateContainers", {})
    table[document.id] = copy.deepcopy(item["containers"])
    edit.check(edit.model.view)
    for container in item["containers"]:
        for id in container["states"]:
            _state(edit, document, id)
    if not item["containers"]:
        del table[document.id]


# ---- スタイル、登録した Tween、素材


@operation
def set_style(edit, item):
    _set_entry(edit, edit.model.styles, "styles", "スタイル", item)


@operation
def duplicate_style(edit, item):
    styles = edit.model.styles.data.get("styles", {})
    source = _entry(edit, styles, item["id"], "スタイル")
    styles[edit.new_name(item["to"], styles, "スタイル")] = copy.deepcopy(source)


@operation
def rename_style(edit, item):
    _rename_entry(edit, edit.model.styles, "styles", "スタイル", item, {"style"})


@operation
def delete_style(edit, item):
    _delete_entry(edit, edit.model.styles, "styles", "スタイル", item, {"style"})


@operation
def set_tween_preset(edit, item):
    _set_entry(edit, edit.model.styles, "tweenPresets", "登録した Tween", item)


@operation
def rename_tween_preset(edit, item):
    _rename_entry(edit, edit.model.styles, "tweenPresets", "登録した Tween", item, {"tween-preset"})


@operation
def delete_tween_preset(edit, item):
    _delete_entry(edit, edit.model.styles, "tweenPresets", "登録した Tween", item, {"tween-preset"})


@operation
def set_asset(edit, item):
    old = copy.deepcopy(edit.model.assets.data.get("assets", {}).get(item["id"]))
    _set_entry(edit, edit.model.assets, "assets", "素材", item)
    new = edit.model.assets.data["assets"][item["id"]]
    if old and (old["kind"], old["path"]) != (new["kind"], new["path"]):
        edit.confirm(f"素材 {item['id']} を差し替えます。", edit.model.assets, path=f"assets.{item['id']}", value=item["id"])


@operation
def rename_asset(edit, item):
    if found := _in_tables(edit, item["id"]):
        where = f"確認用データ {found[6].id} の行" if found[6] else "TableMaster"
        edit.confirm(f"素材 {item['id']} は、テーブル {found[4].name} でも使っています。テーブルの中の ID は変わらないため、{where}で直してください。", edit.model.assets, value=item["id"])
    _rename_entry(edit, edit.model.assets, "assets", "素材", item, {"asset"})


def _in_tables(edit, id):
    """素材を画像に使う、テーブルの行。なければ None。"""
    return next((item for item in dataset.table_images(edit.filled()) if item[0] == id), None) if edit.model.tables else None


@operation
def delete_asset(edit, item):
    if found := _in_tables(edit, item["id"]):
        _, document, element, path, table, key, test = found
        raise edit.problem("REFERENCE_IN_USE", f"素材 {item['id']} は、{f'確認用データ {test.id} の' if test else ''}テーブル {table.name} の {key} の行で使い、{document.id} {element['id']} が示しているため、削除できません。", document,
                           element=element["id"], path=path, value=item["id"])
    _delete_entry(edit, edit.model.assets, "assets", "素材", item, {"asset"})
    edit.confirm(f"素材 {item['id']} を削除します。", edit.model.assets, value=item["id"])


# ---- ロックとフロー編集


def _lockable(edit, item):
    document = edit.owner(item)
    return document, edit.find(document, item["element"])[1] if "element" in item else document.data


@operation
def lock(edit, item):
    _lockable(edit, item)[1]["locked"] = True


@operation
def unlock(edit, item):
    document, value = _lockable(edit, item)
    if value.pop("locked", False):
        edit.confirm(f"{item.get('element', document.id)} のロックを外します。人間の指示があるときだけ行ってください。", document,
                     **(dict(element=item["element"]) if "element" in item else {}))


@operation
def set_node_position(edit, item):
    edit.scene(item["id"])
    nodes = edit.model.view.data.setdefault("nodes", {})
    if item["position"] is None:
        nodes.pop(item["id"], None)
    else:
        nodes[item["id"]] = dict(position=item["position"])


def _slot(names, same, index):
    """same の index 番目に当たる、names の中の番号。same がなければ、最後とする。"""
    if index is not None and index < len(same):
        return names.index(same[index])
    return names.index(same[-1]) + 1 if same else len(names)


def _scene_group(edit, id, kind=None):
    found = scene_groups.find(edit.model, id)
    if found is None:
        raise edit.problem("UNKNOWN_ID", f"シーンのグループ {id} は存在しません。", value=id)
    if kind not in (None, found["kind"]):
        raise edit.problem("INVALID_VALUE", f"グループ {id} には、{found['kind']} だけを入れられます。", value=id)
    return found


@operation
def move_scene(edit, item):
    """一覧での順と、入れるグループを変える。順は、同じ種類の、同じグループの中で数え、ほかの順は変えない。"""
    document = edit.scene(item["id"])
    group = item["group"] if "group" in item else scene_groups.of(edit.model, document.id)
    if group is not None:
        _scene_group(edit, group, document.kind)
    for found in edit.model.view.data.get("sceneGroups", ()):
        found["scenes"] = [id for id in found.get("scenes", ()) if id != document.id] + ([document.id] if found["id"] == group else [])
    names = {kind: [found.id for found in ordered(edit.model, kind)] for kind in SCENE_KINDS}
    mine = names[document.kind]
    mine.remove(document.id)
    same = [id for id in mine if scene_groups.of(edit.model, id) == group]
    mine.insert(_slot(mine, same, item.get("index")), document.id)
    edit.model.view.data["order"] = [id for group in names.values() for id in group]


@operation
def create_scene_group(edit, item):
    groups = edit.model.view.data.setdefault("sceneGroups", [])
    edit.new_name(item["id"], [found["id"] for found in groups], "シーンのグループ")
    parent = item.get("parent")
    if parent is not None:
        _scene_group(edit, parent, item["kind"])
    made = {name: item[name] for name in ("id", "kind", "name", "memo") if name in item} | dict(parent=parent, scenes=[])
    _place_group(edit, groups, made, item.get("index"))


def _place_group(edit, groups, made, index):
    same = [found["id"] for found in groups if (found["kind"], found.get("parent")) == (made["kind"], made["parent"])]
    groups.insert(_slot([found["id"] for found in groups], same, index), made)
    edit.check(edit.model.view)


@operation
def set_scene_group(edit, item):
    found = _scene_group(edit, item["id"])
    for name, value in item["values"].items():
        if name not in ("name", "memo"):
            raise edit.problem("INVALID_VALUE", f"{name} は、SetSceneGroup では変えられません。", path=f"values.{name}")
        found[name] = value
    edit.check(edit.model.view)


@operation
def move_scene_group(edit, item):
    found, groups = _scene_group(edit, item["id"]), edit.model.view.data["sceneGroups"]
    parent = item["parent"] if "parent" in item else found.get("parent")
    if parent is not None:
        _scene_group(edit, parent, found["kind"])
        if scene_groups.under(edit.model, parent, found["id"]):
            raise edit.problem("INVALID_VALUE", "グループを、自分自身の中には移せません。", value=parent)
    groups.remove(found)
    found["parent"] = parent
    _place_group(edit, groups, found, item.get("index"))


@operation
def delete_scene_group(edit, item):
    """グループだけを消す。中のグループとシーンは、1 つ外側に出す。"""
    found, groups = _scene_group(edit, item["id"]), edit.model.view.data["sceneGroups"]
    inner = [each for each in groups if each.get("parent") == found["id"]]
    parent = found.get("parent")
    if parent is not None:
        outer = _scene_group(edit, parent)
        outer["scenes"] = [*outer.get("scenes", ()), *found.get("scenes", ())]
    for each in inner:
        each["parent"] = parent
    # 消したものの場所に、中のグループを並べる
    groups[:] = [new for each in groups if each not in inner for new in (inner if each is found else [each])]


@operation
def arrange_nodes(edit, item):
    places, blank = graph.arrangement(edit.filled())
    edit.model.view.data["nodes"] = {id: dict(position=list(place)) for id, place in places.items()}
    for index, place in blank.items():
        edit.model.view.data["containers"][index]["position"] = list(place)


@operation
def set_containers(edit, item):
    edit.model.view.data["containers"] = copy.deepcopy(item["containers"])
    edit.check(edit.model.view)
    for container in item["containers"]:
        for id in container["scenes"]:
            edit.scene(id)


@operation
def set_notes(edit, item):
    edit.model.view.data["notes"] = copy.deepcopy(item["notes"])
    edit.check(edit.model.view)
