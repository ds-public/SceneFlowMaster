"""1 つの文書の中だけで分かる、形式の誤り。Schema では表せないものを調べる。"""

from .dataset import LISTS, pieces, tabled
from .forms import joined
from .ids import RESERVED, repeated
from .model import elements, select_groups
from .problem import Problem

# 待つもののない動作。並びの最後にだけ書ける
FINAL = {"GoToScreen", "GoBack", "CloseDialog", "CloseAllDialogs", "Quit"}
# 処理が失敗したときの結果の名前。results になくても返せる
FAILED = "Failed"
SAMPLES = dict(Text=str, Image=str, Boolean=bool, Integer=int)


def fits(kind, value):
    """見本の値が、型に合うか。"""
    if kind == "List":
        return False
    if kind in ("Integer", "Number") and isinstance(value, bool):
        return False
    return isinstance(value, SAMPLES[kind]) if kind in SAMPLES else not isinstance(value, str)


def action_lists(actions, path):
    """動作の並びを、入れ子も含めて (場所, 並び) で返す。"""
    yield path, actions
    for index, item in enumerate(actions):
        for spot, inner in branches(item):
            yield from action_lists(inner, (*path, index, *spot))


def branches(action):
    """1 つの動作の中にある、続きの動作の並び。"""
    if action["action"] in ("OpenDialog", "OpenCommonDialog", "RuntimeCall"):
        return [(("results", name), inner) for name, inner in (action["results"] or {}).items()]
    if action["action"] == "Branch":
        return [(("cases", index, "actions"), case["actions"]) for index, case in enumerate(action["cases"])]
    return []


def all_actions(document):
    """文書のすべての動作を (部品, 場所, 並び) で返す。レイアウトの上書きも含む。"""
    for element, path, _, actions in starts(document):
        inside = path[path.index("interactions"):] if element else path
        yield element, (*inside, "actions"), actions
    for index, item in enumerate(document.data.get("layouts", ())):
        for name, actions in item["overrides"].items():
            yield None, ("layouts", index, "overrides", name), actions


def placed_actions(document):
    """文書のすべての動作を、入れ子も含めて (診断の場所, 動作) で返す。"""
    for element, path, actions in all_actions(document):
        for spot, items in action_lists(actions, path):
            for index, item in enumerate(items):
                yield document.place | ({} if element is None else dict(element=element["id"])) | dict(path=joined((*spot, index))), item


def starts(document):
    """動作の並びの起点を (部品, 場所, きっかけ, 並び) で返す。スクリーンの上書きは含まない。"""
    for path, element in elements(document):
        for index, item in enumerate(element.get("interactions", ())):
            yield element, (*path, "interactions", index), item, item["actions"]
    for index, item in enumerate(document.data.get("triggers", ())):
        yield None, ("triggers", index), item, item["actions"]
    for number, state in enumerate((document.data.get("stateMachine") or {}).get("states", ())):
        for index, item in enumerate(state.get("triggers", ())):
            yield None, ("stateMachine", "states", number, "triggers", index), item, item["actions"]


def check(document):
    """問題を順に返す。内容は、既定値を補ったものとする。"""
    data = document.data

    def problem(code, message, path=(), element=None, **more):
        spot = dict(path=joined(path)) if path else {}
        return Problem(code, message, **document.place, **({} if element is None else dict(element=element["id"])), **spot, **more)

    if document.kind == "SceneFlowProject":
        yield from _project(data, problem)
    elif document.kind == "AssetList":
        yield from _assets(data, problem)
    elif document.kind == "StyleList":
        for group in ("styles", "tweenPresets"):
            yield from _keys(data[group], (group,), problem)
        for name, preset in data["tweenPresets"].items():
            yield from _tweens(preset["tweens"], ("tweenPresets", name), None, problem)
    elif document.kind == "FlowView":
        seen = set()
        for index, item in enumerate(data["containers"]):
            for id in item["scenes"]:
                if id in seen:
                    yield problem("INVALID_VALUE", f"シーン {id} を、コンテナに 2 回入れています。", ("containers", index, "scenes"), value=id)
                seen.add(id)
        for scene, containers in data["stateContainers"].items():
            seen = set()
            for index, item in enumerate(containers):
                for id in item["states"]:
                    if id in seen:
                        yield problem("INVALID_VALUE", f"{scene} のステート {id} を、コンテナに 2 回入れています。", ("stateContainers", scene, index, "states"), value=id)
                    seen.add(id)
        yield from _scene_groups(data["sceneGroups"], problem)
    else:
        yield from _scene(document, problem)


def _scene_groups(groups, problem):
    known, seen = {item["id"]: item for item in groups}, set()
    for name in repeated([item["id"] for item in groups]):
        yield problem("DUPLICATE_ID", f"グループ {name} は、大文字と小文字の違いを除いて重複しています。", ("sceneGroups",), value=name)
    for index, item in enumerate(groups):
        spot = "sceneGroups", index
        for id in item["scenes"]:
            if id in seen:
                yield problem("INVALID_VALUE", f"シーン {id} を、グループに 2 回入れています。", (*spot, "scenes"), value=id)
            seen.add(id)
        outer, passed = item["parent"], {item["id"]}
        while outer is not None:
            if outer not in known or known[outer]["kind"] != item["kind"] or outer in passed:
                yield problem("INVALID_VALUE", f"グループ {item['id']} の外側に、{outer} を指定できません。同じ種類の、中に自分を含まないグループを指定してください。",
                              (*spot, "parent"), value=outer)
                break
            passed.add(outer)
            outer = known[outer]["parent"]


def _keys(table, path, problem):
    for name in repeated(table):
        yield problem("DUPLICATE_ID", f"{name} は、大文字と小文字の違いを除いて重複しています。", path, value=name)
    for name in table:
        if name.upper() in RESERVED:
            yield problem("INVALID_ID", f"{name} は予約されているため使えません。", path, value=name)


def _project(data, problem):
    resolution = data["resolution"]
    if "minSize" in resolution:
        if resolution["mode"] == "Fixed":
            yield problem("INVALID_VALUE", "minSize は、解像度可変だけで使えます。", ("resolution", "minSize"))
        elif any(low > size for low, size in zip(resolution["minSize"], resolution["size"])):
            yield problem("INVALID_VALUE", "minSize は、size 以下にしてください。", ("resolution", "minSize"))
    yield from _keys(data["inputs"], ("inputs",), problem)
    limits = [(("toast", "slots", name), item) for name, item in data["toast"]["slots"].items()]
    limits += [(("commonDialog",), data["commonDialog"]), (("commonDialog", "button"), data["commonDialog"]["button"])]
    for path, item in limits:
        if item["maxWidth"] is not None and item["minWidth"] > item["maxWidth"]:
            yield problem("INVALID_VALUE", "minWidth は、maxWidth 以下にしてください。", (*path, "minWidth"))
    for path, item in limits[:-1]:
        yield from _tweens(item["tweens"], path, None, problem)


def _assets(data, problem):
    yield from _keys(data["assets"], ("assets",), problem)
    for name, item in data["assets"].items():
        for key in ("path", "license"):
            if item.get(key) and any(part in ("", ".", "..") for part in item[key].split("/")):
                yield problem("INVALID_VALUE", "Assets/ の中のファイルを指定してください。", ("assets", name, key), value=item[key])
        if item["kind"] == "Font" and item["render"] == "Bitmap" and item["baseSize"] is None:
            yield problem("INVALID_VALUE", "render が Bitmap のときは、baseSize が必要です。", ("assets", name, "baseSize"))


def _tweens(tweens, path, element, problem):
    for phase, items in tweens.items():
        names = [item["property"] for item in items]
        for name in sorted({name for name in names if names.count(name) > 1}):
            yield problem("INVALID_VALUE", f"{name} の Tween が重複しています。", (*path, "tweens", phase), element)


def _rect(rect, path, element, problem):
    if any(low > high for low, high in zip(rect["anchorMin"], rect["anchorMax"])):
        yield problem("INVALID_VALUE", "anchorMin は、anchorMax 以下にしてください。", (*path, "rect"), element)


def _actions(actions, path, element, problem):
    for spot, items in action_lists(actions, path):
        for index, item in enumerate(items):
            if item["action"] in FINAL and index < len(items) - 1:
                yield problem("INVALID_VALUE", f"{item['action']} は、並びの最後にだけ書けます。", (*spot, index), element)
            if item["action"] == "MoveSelection" and not item["by"]:
                yield problem("INVALID_VALUE", "by には、0 のほかの数を指定してください。", (*spot, index, "by"), element, value=0)
            if item["action"] == "RuntimeCall":
                if item["results"] is not None and not item["wait"]:
                    yield problem("INVALID_VALUE", "results を書いた RuntimeCall は、必ず完了を待つため、wait を false にできません。", (*spot, index, "wait"), element, value=False)
                for name, value in item["arguments"].items():
                    yield from _value(value, (*spot, index, "arguments", name), element, False, problem)
            if item["action"] == "OpenCommonDialog":
                yield from common_dialog(item, (*spot, index), element, problem)
            if item["action"] == "Branch":
                names = [case["name"] for case in item["cases"]]
                for name in sorted({name for name in names if names.count(name) > 1}):
                    yield problem("DUPLICATE_ID", f"分岐の行き先 {name} が重複しています。", (*spot, index, "cases"), element, value=name)


def common_dialog(item, path, element, problem):
    """ボタンの番号と、結果の番号が、開く動作に合うか。"""
    many = len(item["buttons"])
    for key in ("initialButton", "cancelButton"):
        if item[key] is not None and item[key] >= many:
            yield problem("INVALID_VALUE", f"{key} は、{many - 1} 以下にしてください。ボタンは {many} 個です。", (*path, key), element, value=item[key])
    for name in item["results"]:
        if name == "-1" and not item["closeOnBackdrop"]:
            yield problem("INVALID_VALUE", "-1 は、closeOnBackdrop が true のときだけ書けます。", (*path, "results"), element, value=name)
        elif int(name) >= many:
            yield problem("INVALID_VALUE", f"ボタン {name} はありません。ボタンは {many} 個です。", (*path, "results"), element, value=name)


def _scene(document, problem):
    data = document.data
    found = list(elements(document))
    names = [element["id"] for _, element in found]
    for name in repeated(names):
        yield problem("DUPLICATE_ID", f"部品の ID {name} が重複しています。", value=name)
    triggers = [item["id"] for _, element in found for item in element.get("interactions", ())]
    states = data["stateMachine"]["states"] if data.get("stateMachine") else []
    triggers += [item["id"] for holder in (data, *states) for item in holder.get("triggers", ())]
    for name in repeated(triggers):
        yield problem("DUPLICATE_ID", f"きっかけの ID {name} が重複しています。", value=name)
    for name in repeated([item["id"] for item in states]):
        yield problem("DUPLICATE_ID", f"ステートの ID {name} が重複しています。", ("stateMachine",), value=name)
    for name in {*names, *triggers, *(item["id"] for item in states)}:
        if name.upper() in RESERVED | {"AUTO", "NONE"}:
            yield problem("INVALID_ID", f"{name} は予約されているため使えません。", value=name)
    yield from _tweens(data.get("tweens", {}), (), None, problem)
    if "rect" in data:
        yield from _rect(data["rect"], (), None, problem)
    selected, groups = set(), select_groups(document)
    for _, element in found:
        yield from _rect(element["rect"], (), element, problem)
        yield from _tweens(element["tweens"], (), element, problem)
        yield from _element(element, selected, groups, problem)
    for index, item in enumerate(data.get("triggers", ())):
        yield from _actions(item["actions"], ("triggers", index, "actions"), None, problem)
    if states:
        yield from _states(data["stateMachine"], found, problem)
    if document.kind == "Screen":
        if data["bgm"]["mode"] == "Play" and data["bgm"]["asset"] is None:
            yield problem("INVALID_VALUE", "mode が Play のときは、asset が必要です。", ("bgm", "asset"))
        used = [item["layout"] for item in data["layouts"]]
        for name in repeated(used):
            yield problem("DUPLICATE_ID", f"レイアウト {name} が重複しています。", ("layouts",), value=name)
        for index, item in enumerate(data["layouts"]):
            for name, actions in item["overrides"].items():
                yield from _actions(actions, ("layouts", index, "overrides", name), None, problem)
    elif document.kind == "Dialog":
        names = [item["id"] for item in data["results"]]
        for name in repeated(names):
            yield problem("DUPLICATE_ID", f"結果 {name} が重複しています。", ("results",), value=name)
        if data["cancelResult"] is not None and data["cancelResult"] not in names:
            yield problem("UNKNOWN_ID", f"結果 {data['cancelResult']} は存在しません。", ("cancelResult",), value=data["cancelResult"])
    elif document.kind == "Prefab":
        yield from _published(data, {element["id"]: element for _, element in found}, problem)


def _states(machine, found, problem):
    if all(item["id"] != machine["initial"] for item in machine["states"]):
        yield problem("UNKNOWN_ID", f"ステート {machine['initial']} は存在しません。", ("stateMachine", "initial"), value=machine["initial"])
    known = {element["id"]: element for _, element in found}
    arranged = {child["id"] for element in known.values() if element.get("arrange", "None") != "None" for child in element["children"]}
    for number, state in enumerate(machine["states"]):
        path = "stateMachine", "states", number
        for index, item in enumerate(state["triggers"]):
            yield from _actions(item["actions"], (*path, "triggers", index, "actions"), None, problem)
        for id, item in state["elements"].items():
            spot, element = (*path, "elements", id), known.get(id)
            yield from _tweens(item["tweens"] or {}, spot, None, problem)
            if not item["place"] or element is None:
                continue
            if id in arranged:
                yield problem("INVALID_VALUE", f"{id} の位置は、親が自動で整列しているため、ステートで変えられません。", (*spot, "place"), value=id)
            rect = element["rect"] | item["place"]
            yield from _rect(rect, (*spot, "place"), None, problem)
            if any(round(float(rect["anchorMax"][axis] - rect["anchorMin"][axis] - element["rect"]["anchorMax"][axis] + element["rect"]["anchorMin"][axis]), 6) for axis in (0, 1)):
                yield problem("INVALID_VALUE", "ステートで変えられるのは位置だけです。anchorMin と anchorMax の差は、部品と同じにしてください。", (*spot, "place"), value=id)


def _element(element, selected, groups, problem):
    kind = element["type"]
    if kind == "TabView":
        for child in element["children"]:
            if child["type"] != "TabButton":
                yield problem("INVALID_VALUE", f"{child['id']} は、TabButton ではないため、TabView の中に置けません。", ("children",), element, value=child["id"])
        if element["data"] is not None:
            if not tabled(element) and element["data"]["valueType"] != "List":
                yield problem("INVALID_VALUE", "TabView の data の valueType は、List にしてください。", ("data", "valueType"), element, value=element["data"]["valueType"])
            if len(element["children"]) != 1:
                yield problem("INVALID_VALUE", "data のある TabView には、ひな形の TabButton を 1 つだけ置いてください。", ("children",), element)
    events = [item["event"] for item in element.get("interactions", ())]
    for name in sorted({name for name in events if events.count(name) > 1}):
        yield problem("INVALID_VALUE", f"{name} のきっかけが重複しています。", ("interactions",), element)
    for index, item in enumerate(element.get("interactions", ())):
        yield from _actions(item["actions"], ("interactions", index, "actions"), element, problem)
    if kind in ("TabButton", "RadioButton") and element["selected"]:
        group = groups[element["id"]]
        if group in selected:
            yield problem("INVALID_VALUE", f"{'タブビュー' if group[1] == 'TabView' else 'グループ'} {group[2] or '（指定なし）'} で、2 つ以上が選択されています。", ("selected",), element)
        selected.add(group)
    if kind in ("Slider", "ProgressBar"):
        if element["min"] >= element["max"]:
            yield problem("INVALID_VALUE", "min は、max より小さくしてください。", ("min",), element)
        elif not element["min"] <= element["value"] <= element["max"]:
            yield problem("INVALID_VALUE", "value は、min から max までにしてください。", ("value",), element)
    if kind == "DropDown":
        names = [item["id"] for item in element["options"]]
        for name in repeated(names):
            yield problem("DUPLICATE_ID", f"選択肢 {name} が重複しています。", ("options",), element, value=name)
        if element["selected"] is not None and element["selected"] not in names:
            yield problem("UNKNOWN_ID", f"選択肢 {element['selected']} は存在しません。", ("selected",), element, value=element["selected"])
    shown = element["data"]
    if shown is not None and "from" in shown:
        yield from _tabled(element, problem)
        return
    if kind in LISTS:
        for name in ("bind", "selection", "itemEnabledWhen"):
            if element[name]:
                yield problem("INVALID_VALUE", f"{name} は、data.from を書いた部品だけで使えます。", (name,), element)
    if shown is not None and shown["sample"] is not None and not fits(shown["valueType"], shown["sample"]):
        yield problem("INVALID_VALUE", f"sample が、valueType の {shown['valueType']} に合いません。", ("data", "sample"), element)


def _tabled(element, problem):
    """テーブルから読む部品の、書き方。テーブルと列があるかは、検証で調べる。"""
    data, listed = element["data"], element["type"] in LISTS
    for name in ("indexKey", "sampleItems"):
        if element.get(name):
            yield problem("INVALID_VALUE", f"data.from を書いた部品では、{name} を使えません。", (name,), element)
    if element["type"] == "TabView" and (extra := sorted(element["bind"].keys() - {"text"})):
        yield problem("INVALID_VALUE", "TabView の bind には、text だけを書いてください。", ("bind", extra[0]), element)
    if not listed:
        if ("value" in data) == ("format" in data):
            yield problem("INVALID_VALUE", "value か format の、どちらか 1 つを指定してください。", ("data",), element)
        try:
            pieces(data.get("format", ""))
        except ValueError:
            yield problem("INVALID_VALUE", "format の { と } が対応していません。{ と } そのものは、{{ と }} と書いてください。", ("data", "format"), element, value=data["format"])
        if "key" in data["from"]:
            yield from _value(data["from"]["key"], ("data", "from", "key"), element, False, problem)
        return
    for index, item in enumerate(data["from"]["where"]):
        yield from _value(item["value"], ("data", "from", "where", index, "value"), element, False, problem)
    when = element["itemEnabledWhen"]
    if when is None:
        return
    if len(when) != 1:
        yield problem("INVALID_VALUE", "all か any の、どちらか 1 つを指定してください。", ("itemEnabledWhen",), element)
    for group, items in when.items():
        for index, item in enumerate(items):
            for side in ("left", "right"):
                yield from _value(item[side], ("itemEnabledWhen", group, index, side), element, True, problem)


# 値の指定に使える、項目の組み合わせ
SPECS = ({"const"}, {"state"}, {"selection"}, {"selection", "column"}, {"table", "column"}, {"column"})


def _value(spec, path, element, rows, problem):
    """値の指定の書き方。rows なら、調べている行の列を使える。"""
    if spec.keys() not in SPECS:
        yield problem("INVALID_VALUE", "値は、const、state、selection、selection と column、table と column、column のどれかで指定してください。", path, element)
    elif spec.keys() == {"column"} and not rows:
        yield problem("INVALID_VALUE", "列だけの指定は、itemEnabledWhen で使えます。", path, element)


def _published(data, found, problem):
    """公開する項目と操作の、対象があるか。"""
    for group in ("properties", "events"):
        yield from _keys(data[group], (group,), problem)
    for name, item in data["properties"].items():
        value = found.get(item["element"])
        if value is None:
            continue
        for part in item["path"].split("."):
            value = value.get(part, KeyError) if isinstance(value, dict) else KeyError
        if value is KeyError or isinstance(value, (dict, list)):
            yield problem("INVALID_VALUE", f"{item['path']} は、公開できる項目ではありません。", ("properties", name, "path"), value=item["path"])
