"""文書をまたぐ検証。documents/02-Specification.md 第 12 章のうち、配置の計算に頼らないもの。"""

from .flow import scene_transitions, screen_transitions
from .forms import joined
from .model import elements
from .problem import Problem
from .references import published_values, references
from .structure import action_lists, fits, starts

LABELS = dict(screen="スクリーン", layout="レイアウト", dialog="ダイアログ", toast="トースト", component="再利用する部品",
              style="スタイル", input="入力", scene="シーン", element="部品", asset="素材")
KINDS = dict(Image="画像", Bgm="BGM", Se="SE", Font="フォント")
CONTROLS = {"Button", "TabButton", "CheckBox", "RadioButton", "Slider", "TextInput", "DropDown", "ScrollArea", "ListView"}
LEAVES = {"GoToScreen", "GoBack", "Quit"}


def validate(model, more=()):
    """(エラー, 警告, 抑制した警告) を返す。more は、配置と描画で見つけた警告。"""
    errors, warnings = [], list(more)
    for document in model.documents():
        errors += _references(model, document)
        if document.id is not None:
            errors += _names(model, document)
            errors += _actions(model, document)
    start = model.project.data["startScreen"]
    if start is None:
        errors.append(Problem("START_SCREEN_NOT_SET", "最初のスクリーンが決まっていません。", **model.project.place, path="startScreen"))
    flows = {name: screen_transitions(model, name) for name, item in model.scenes.items() if item.kind == "Screen"}
    errors += _dialogs(model)
    errors += _font_sizes(model)
    warnings += _buttons(model)
    warnings += _movement(model, start, flows)
    warnings += _provisional(model)
    hidden = [item for item in warnings if _suppressed(model, item)]
    return errors, [item for item in warnings if item not in hidden], hidden


def _suppressed(model, problem):
    document = model.scenes.get(problem.place.get("scene"))
    return document is not None and any(
        item["code"] == problem.code and item["element"] in (None, problem.place.get("element"))
        for item in document.data["suppressedWarnings"])


def _unknown(kind, name, place):
    kind, _, detail = kind.partition(":")
    label = KINDS[detail] if detail else LABELS[kind]
    return Problem("UNKNOWN_ID", f"{label} {name} は存在しません。", **place, value=name)


def _references(model, document):
    own = {element["id"] for _, element in elements(document)}
    for item in references(model, document):
        if not (item.name in own if item.kind == "element" else model.exists(item.kind, item.name)):
            yield _unknown(item.kind, item.name, item.place)


def _names(model, document):
    """相手の文書が定める名前への参照。相手がない場合は、_references で示す。"""
    for path, element in elements(document):
        def problem(message, name, where, code="UNKNOWN_ID"):
            return Problem(code, message, **document.place, element=element["id"], path=where, value=name)

        for side, move in element.get("navigation", {}).items():
            if isinstance(move, dict) and (scene := model.scenes.get(move["scene"])):
                if all(item["id"] != move["element"] for _, item in elements(scene)):
                    yield problem(f"シーン {move['scene']} に、部品 {move['element']} は存在しません。", move["element"], f"navigation.{side}.element")
        component = model.components.get(element.get("component") or element.get("itemComponent"))
        if component is None:
            continue
        properties, events = component.data["properties"], component.data["events"]
        for spot, name, value in published_values(element):
            where = joined(spot)
            if name not in properties:
                yield problem(f"再利用する部品 {component.id} は、項目 {name} を公開していません。", name, where)
            elif value is not None and not fits(properties[name]["valueType"], value):
                yield problem(f"{properties[name]['valueType']} の値にしてください。", value, where, "INVALID_VALUE")
        if element["type"] == "Component":
            for index, item in enumerate(element.get("interactions", ())):
                if item["event"] not in {*events, "Focused"}:
                    yield problem(f"再利用する部品 {component.id} は、操作 {item['event']} を公開していません。", item["event"], f"interactions[{index}].event")
            if document.kind == "Toast" and any(item["type"] in CONTROLS for _, item in elements(component)):
                yield problem("トーストに、操作を持つ部品は置けません。", component.id, "component", "INVALID_VALUE")
    if document.kind == "Component":
        found = {element["id"]: element for _, element in elements(document)}
        for name, item in document.data["events"].items():
            element = found.get(item["element"])
            if element is not None and item["event"] not in _events(model, element["type"]):
                yield Problem("UNKNOWN_ID", f"{element['type']} に、操作 {item['event']} はありません。", **document.place,
                              path=f"events.{name}.event", value=item["event"])


def _events(model, kind):
    """部品の種類が発生させる操作。Screen の Schema から読む。"""
    parts = model.schemas["Screen"]["$defs"][kind]["properties"]
    return parts["interactions"]["items"]["properties"]["event"]["enum"] if "interactions" in parts else ()


def _all_actions(document):
    """文書のすべての動作を (部品, 場所, 並び) で返す。レイアウトの上書きも含む。"""
    for element, path, _, actions in starts(document):
        inside = path[path.index("interactions"):] if element else path
        yield element, (*inside, "actions"), actions
    for index, item in enumerate(document.data.get("layouts", ())):
        for name, actions in item["overrides"].items():
            yield None, ("layouts", index, "overrides", name), actions


def _actions(model, document):
    if document.kind == "Screen":
        for index, item in enumerate(document.data["layouts"]):
            layout = model.scenes.get(item["layout"])
            if layout is None or layout.kind != "Layout":
                continue
            known = {start["id"] for _, _, start, _ in starts(layout)}
            for name in item["overrides"]:
                if name not in known:
                    yield Problem("UNKNOWN_ID", f"レイアウト {item['layout']} に、きっかけ {name} は存在しません。", **document.place,
                                  path=f"layouts[{index}].overrides.{name}", value=name)
    for element, path, actions in _all_actions(document):
        for spot, items in action_lists(actions, path):
            for index, item in enumerate(items):
                place = document.place | ({} if element is None else dict(element=element["id"])) | dict(path=joined((*spot, index)))
                yield from _action(model, document, item, place)


def _action(model, document, item, place):
    kind = item["action"]
    if kind == "Branch" and len(item["cases"]) < 2:
        yield Problem("EMPTY_BRANCH", "分岐の行き先は、2 つ以上にしてください。", **place)
    elif kind == "OpenDialog" and (dialog := model.scenes.get(item["dialog"])) and dialog.kind == "Dialog":
        known = {result["id"] for result in dialog.data["results"]}
        for name in item["results"]:
            if name not in known:
                yield Problem("UNKNOWN_ID", f"ダイアログ {dialog.id} に、結果 {name} は存在しません。", **place, value=name)
    elif kind == "CloseDialog" and item["result"] is not None:
        if all(result["id"] != item["result"] for result in document.data["results"]):
            yield Problem("UNKNOWN_ID", f"結果 {item['result']} は存在しません。", **place, value=item["result"])
    elif kind == "ShowToast" and (toast := model.scenes.get(item["toast"])) and toast.kind == "Toast":
        known = {element["id"] for _, element in elements(toast) if "text" in element}
        for name in item["text"]:
            if name not in known:
                yield Problem("UNKNOWN_ID", f"トースト {toast.id} に、文を持つ部品 {name} は存在しません。", **place, value=name)


def _dialogs(model):
    """閉じられないダイアログと、一覧にないレイアウトを開く動作。"""
    moves, seen = {}, set()
    for screen in sorted(name for name, item in model.scenes.items() if item.kind == "Screen"):
        listed = {item["layout"] for item in model.scenes[screen].data["layouts"]}
        for scene, items in screen_transitions(model, screen).items():
            moves.setdefault(scene, []).extend(items)
            for move in items:
                if move.action != "OpenLayout" or move.target in listed or move.target not in model.scenes:
                    continue
                key = screen, scene, move.element, move.trigger, move.target
                if key not in seen:
                    seen.add(key)
                    yield Problem("LAYOUT_NOT_LISTED", f"スクリーン {screen} の layouts に、{move.target} がありません。",
                                  **model.scenes[scene].place, **({} if move.element is None else dict(element=move.element)), value=move.target)
    for name, document in model.scenes.items():
        if document.kind == "Dialog" and name not in moves:
            moves[name] = list(scene_transitions(None, document))
    ways = LEAVES | {"CloseAllDialogs"}
    leaving = {name for name, items in moves.items() if any(move.action in ways for move in items)}
    # 上に開いたダイアログから、まとめて閉じる場合も、閉じられるものとする
    while more := {name for name, items in moves.items() if name not in leaving
                   and any(move.action == "OpenDialog" and move.target in leaving for move in items)}:
        leaving |= more
    for name, document in model.scenes.items():
        if document.kind == "Dialog" and name not in leaving and all(move.action != "CloseDialog" for move in moves[name]):
            yield Problem("DIALOG_CANNOT_CLOSE", "閉じる方法がありません。", **document.place)


def _buttons(model):
    for document in model.scenes.values():
        overridden = {trigger for item in model.scenes.values() if item.kind == "Screen" for used in item.data["layouts"]
                      if used["layout"] == document.id for trigger, actions in used["overrides"].items() if actions}
        for _, element in elements(document):
            if element["type"] == "Button" and not any(item["actions"] or item["id"] in overridden for item in element["interactions"] if item["event"] != "Focused"):
                yield Problem("NO_ACTION", "操作しても、何も起きません。", **document.place, element=element["id"])


def _movement(model, start, flows):
    """最初のスクリーンからの経路を調べる。"""
    if start not in flows:
        return
    reached, waiting = set(), [start]
    while waiting:
        screen = waiting.pop()
        if screen in reached or screen not in flows:
            continue
        reached |= {screen, *flows[screen]}
        waiting += [move.target for items in flows[screen].values() for move in items if move.action == "GoToScreen"]
    for name, document in model.scenes.items():
        if name not in reached:
            yield Problem("UNREACHABLE_SCENE", "最初のスクリーンから、たどり着けません。", **document.place)
    # 履歴が空のまま表示されることがあるスクリーン
    empty, waiting = set(), [start]
    while waiting:
        screen = waiting.pop()
        if screen in empty or screen not in flows:
            continue
        empty.add(screen)
        waiting += [move.target for items in flows[screen].values() for move in items if move.history == "Replace"]
        waiting += [move.target for name in reached & flows.keys() for items in flows[name].values() for move in items
                    if move.history == "Clear"]
    for screen in flows:
        moves = [move for items in flows[screen].values() for move in items]
        if not any(move.action in LEAVES for move in moves):
            yield Problem("NO_EXIT", "ほかのスクリーンへ移る方法も、終了する方法もありません。", **model.scenes[screen].place)
        if screen in empty:
            for move in moves:
                if move.action == "GoBack":
                    yield Problem("BACK_WITHOUT_HISTORY", f"スクリーン {screen} では、戻る先がないことがあります。",
                                  **model.scenes[move.scene].place, **({} if move.element is None else dict(element=move.element)))


def _font_sizes(model):
    """ビットマップ系のフォントは、基準の大きさの整数倍だけで使える。"""
    default = model.project.data["font"]

    def wrong(name, size):
        font = model.assets.data["assets"].get(name)
        return font and font["kind"] == "Font" and font["render"] == "Bitmap" and size % font["baseSize"]

    def problem(name, size, place):
        base = model.assets.data["assets"][name]["baseSize"]
        return Problem("INVALID_VALUE", f"{name} の文字の大きさは、{base} の整数倍にしてください。", **place, value=size)
    if wrong(default["asset"], default["size"]):
        yield problem(default["asset"], default["size"], model.project.place | dict(path="font.size"))
    for document in (*model.scenes.values(), *model.components.values()):
        for _, element in elements(document):
            text = element.get("text")
            if text and (text["font"] or text["size"]):
                name, size = text["font"] or default["asset"], text["size"] or default["size"]
                if wrong(name, size):
                    yield problem(name, size, document.place | dict(element=element["id"], path="text.size"))


def _provisional(model):
    assets, shown = model.assets.data["assets"], set()
    for document in model.documents():
        for item in references(model, document):
            found = assets.get(item.name) if item.kind.startswith("asset:") else None
            if found and found["provisional"] and (key := (document.file, item.name)) not in shown:
                shown.add(key)
                yield Problem("PROVISIONAL_ASSET", f"仮の素材 {item.name} を使っています。", **item.place, value=item.name)
