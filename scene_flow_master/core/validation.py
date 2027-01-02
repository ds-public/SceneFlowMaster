"""文書をまたぐ検証。documents/02-Specification.md 第 12 章のうち、配置の計算に頼らないもの。"""

from . import dataset, guiding, states, testing
from .flow import MOVES, STATES, scene_transitions, screen_transitions
from .forms import joined
from .model import elements, index_keys
from .problem import Problem
from .references import published_values, references
from .structure import FAILED, fits, placed_actions, starts
from .tables import Tables
from .values import plain

LABELS = dict(screen="スクリーン", layout="レイアウト", dialog="ダイアログ", prefab="プレハブ",
              style="スタイル", input="入力", scene="シーン", element="部品", asset="素材", state="ステート", selection="選んだもの", **{"test-data": "確認用データ"})
KINDS = dict(Image="画像", Bgm="BGM", Se="SE", Font="フォント")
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
        errors.append(Problem("START_SCREEN_NOT_SET", "開始スクリーンが決まっていません。", **model.project.place, path="startScreen"))
    flows = {name: screen_transitions(model, name) for name, item in model.scenes.items() if item.kind == "Screen"}
    errors += _dialogs(model)
    errors += _cancels(model)
    errors += _guides(model)
    errors += _font_sizes(model)
    errors += _tables(model)
    errors += _signatures(model)
    errors += _tests(model)
    warnings += _overlaps(model)
    warnings += _buttons(model)
    warnings += _unguided(model)
    for document in model.scenes.values():
        if states.machine(document):
            warnings += _states(model, document)
    warnings += _blockers(model, flows)
    warnings += _movement(model, start, flows)
    warnings += _indices(model)
    warnings += _selections(model)
    warnings += _state_rows(model)
    warnings += _unused_tests(model)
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
    own = dict(element={element["id"] for _, element in elements(document)}, state=set(states.names(document)))
    for item in references(model, document):
        if not (item.name in own[item.kind] if item.kind in own else model.exists(item.kind, item.name)):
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
        prefab = model.prefabs.get(element.get("prefab") or element.get("itemPrefab"))
        if prefab is None:
            continue
        properties, events = prefab.data["properties"], prefab.data["events"]
        for spot, name, value in published_values(element):
            where = joined(spot)
            if name not in properties:
                yield problem(f"プレハブ {prefab.id} は、項目 {name} を公開していません。", name, where)
            elif value is not None and not fits(properties[name]["valueType"], value):
                yield problem(f"{properties[name]['valueType']} の値にしてください。", value, where, "INVALID_VALUE")
        if element["type"] == "Prefab":
            for index, item in enumerate(element.get("interactions", ())):
                if item["event"] not in {*events, "Focused"}:
                    yield problem(f"プレハブ {prefab.id} は、操作 {item['event']} を公開していません。", item["event"], f"interactions[{index}].event")
    if document.kind == "Prefab":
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
    for place, item in placed_actions(document):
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
    elif kind == "ShowToast" and not model.project.data["toast"]["slots"][str(item["slot"])]["enabled"]:
        yield Problem("TOAST_SLOT_DISABLED", f"トーストのスロット {item['slot']} は、使わない設定です。", **place, value=item["slot"])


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
    # 新しいレイアウトを開くと、すべてのダイアログが閉じる
    ways = LEAVES | {"CloseAllDialogs", "OpenLayout"}
    leaving = {name for name, items in moves.items() if any(move.action in ways for move in items)}
    # 上に開いたダイアログから、まとめて閉じる場合も、閉じられるものとする
    while more := {name for name, items in moves.items() if name not in leaving
                   and any(move.action == "OpenDialog" and move.target in leaving for move in items)}:
        leaving |= more
    for name, document in model.scenes.items():
        if document.kind == "Dialog" and name not in leaving and all(move.action != "CloseDialog" for move in moves[name]):
            yield Problem("DIALOG_CANNOT_CLOSE", "閉じる方法がありません。", **document.place)


def _cancels(model):
    """キャンセルのボタンに、押せないものを指定している。ない部品は、_references で示す。"""
    for document in model.scenes.values():
        names = [("cancelElement", document.data["cancelElement"])]
        if machine := states.machine(document):
            names += [(f"stateMachine.states[{index}].cancelElement", item["cancelElement"]) for index, item in enumerate(machine["states"])]
        for path, name in names:
            found = next((element for _, element in elements(document) if element["id"] == name), None)
            prefab = found and model.prefabs.get(found.get("prefab"))
            inside = [element for _, element in elements(prefab)] if prefab else [found]
            if found and all(element["type"] != "Button" for element in inside):
                yield Problem("INVALID_VALUE", "キャンセルのボタンには、ボタンを指定してください。", **document.place, element=name, path=path, value=name)


def _guides(model):
    """ボタンに対応させられない入力と、入力ガイドアイコンが指す、ボタンではない部品。"""
    for document in (*model.scenes.values(), *model.prefabs.values()):
        found = {element["id"]: element for _, element in elements(document)}
        for element in found.values():
            place = document.place | dict(element=element["id"])
            if element["type"] == "Button" and element["input"] in guiding.FIXED:
                yield Problem("INVALID_VALUE", "決定、取消、方向の入力は、ボタンに対応させられません。取消には、シーンのキャンセルのボタンを使ってください。", **place, path="input", value=element["input"])
            if element["type"] == "InputGuide" and element["button"] in found and found[element["button"]]["type"] not in ("Button", "Prefab"):
                yield Problem("INVALID_VALUE", "入力ガイドアイコンには、ボタンを指定してください。", **place, path="button", value=element["button"])


def _indices(model):
    """渡す部品のない番号を使うもの。"""
    known = index_keys(model)
    for document in (*model.scenes.values(), *model.prefabs.values()):
        for _, element in elements(document):
            for name in (element["data"] or {}).get("indexKeys", ()):
                if name not in known:
                    yield Problem("INDEX_KEY_NOT_FOUND", f"選んだ番号 {name} を渡す、リストビューかタブビューがありません。", **document.place, element=element["id"], path="data.indexKeys", value=name)


def _tabled(model):
    """テーブルから読む部品の (文書, 部品)。"""
    return [(document, element) for document in (*model.scenes.values(), *model.prefabs.values()) for _, element in elements(document) if dataset.tabled(element)]


def _tables(model):
    """テーブル、列、値の型の誤り。テーブルを読めないことは、読み込んだ側で示す。"""
    used, source = _tabled(model), dataset.Source(testing.using(model, ""))
    names = source.selections
    if not isinstance(model.tables, Tables):
        needed = used or names or any(test.data["tables"] or any(call["tables"] for call in test.data["calls"].values()) for test in model.tests.values())
        if model.tables is None and needed:
            yield Problem("TABLES_NOT_FOUND", "実データを使っていますが、テーブルのフォルダが決まっていません。", **model.project.place, path="tables")
        return
    for name in names:
        try:
            source.selection(name, f"selections.{name}.table")
        except Problem as problem:
            yield Problem(problem.code, problem.message, **model.project.place | problem.place)
    for document, element in used:
        for problem in source.faults(element):
            yield Problem(problem.code, problem.message, **document.place | dict(element=element["id"]) | problem.place)
    yield from _cycles(model, used)
    seen = set()
    for name, document, element, path, table, key, test in dataset.table_images(model):
        place = document.file, element["id"], path, name
        if place not in seen and not model.exists("asset:Image", name):
            seen.add(place)
            yield Problem("UNKNOWN_ASSET_IN_TABLE", f"{f'確認用データ {test.id} の' if test else ''}テーブル {table.name} の {key} の行にある、画像 {name} は登録されていません。", **document.place, element=element["id"], path=path, value=name)


def _calls(model):
    """ランタイムの処理の (診断の場所, 動作)。"""
    return [(place, item) for document in model.scenes.values() for place, item in placed_actions(document) if item["action"] == "RuntimeCall"]


def _signatures(model):
    """処理の引数の誤りと、同じ名前の処理での食い違い。"""
    source, known = dataset.Source(testing.using(model, "")), {}
    for place, item in _calls(model):
        found = {}
        for name, spec in item["arguments"].items():
            path = f"{place['path']}.arguments.{name}"
            try:
                found[name] = source.value(spec, path)[1]
            except Problem as problem:
                found[name] = None
                # テーブルを読めないことと、定義のない名前は、ほかで示す
                if problem.code not in ("TABLES_NOT_FOUND", "UNKNOWN_ID"):
                    yield Problem(problem.code, problem.message, **place | problem.place)
        before, kinds = known.setdefault(item["name"], (place, found))
        if before is place:
            continue
        where = " ".join(str(before[key]) for key in ("scene", "element", "path") if key in before)
        if kinds.keys() != found.keys():
            yield Problem("CALL_SIGNATURE_MISMATCH", f"処理 {item['name']} の引数が、{where} と違います。{_named(found)} と {_named(kinds)} です。", **place, value=item["name"])
        elif wrong := [name for name, kind in found.items() if kind and kinds[name] and not dataset.alike(kind, kinds[name])]:
            yield Problem("CALL_SIGNATURE_MISMATCH", f"処理 {item['name']} の引数 {wrong[0]} の型が、{where} と違います。{dataset.LABELS[found[wrong[0]]]}と{dataset.LABELS[kinds[wrong[0]]]}です。",
                          **place, value=item["name"])


def _named(names):
    return f"「{'、'.join(names)}」" if names else "引数なし"


def _provided(model):
    """ランタイムが渡す値の名前ごとの、値の型。"""
    found = {}
    for document in (*model.scenes.values(), *model.prefabs.values()):
        for _, element in elements(document):
            if element["data"] and not dataset.tabled(element):
                found.setdefault(element["data"]["key"], set()).add(element["data"]["valueType"])
    return found


def _tests(model):
    """確認用データの、行、選んだもの、渡す値の誤り。"""
    kinds = _provided(model)
    for test in model.tests.values():
        for name, value in test.data["values"].items():
            if wrong := sorted(kind for kind in kinds.get(name, ()) if not fits(kind, value)):
                text = "List の値は書けません。項目は、見本の項目で示してください。" if wrong == ["List"] else f"{wrong[0]} の値にしてください。"
                yield Problem("VALUE_TYPE_MISMATCH", text, **test.place, path=f"values.{name}", value=value)
        if not isinstance(model.tables, Tables):
            continue
        written = [("tables", test.data["tables"]), *((f"calls.{name}.tables", call["tables"]) for name, call in test.data["calls"].items())]
        wrong = [problem for path, tables in written for problem in testing.replaced(model.tables, tables, path)[1]]
        yield from (Problem(item.code, item.message, **test.place | item.place) for item in wrong)
        tables = testing.applied(model.tables, test)
        for name, value in test.data["selections"].items():
            selection = model.project.data["selections"].get(name)
            table = selection and isinstance(tables, Tables) and tables.found.get(selection["table"])
            if table and len(table.primary) == 1:
                key, value = table.place(plain(value)), plain(value)
                if key is None or isinstance(table.key(key), bool) != isinstance(value, bool):
                    yield Problem("UNKNOWN_ID", f"テーブル {table.name} に、{value} の行はありません。", **test.place, path=f"selections.{name}", value=value)


def _unused_tests(model):
    """確認用データに書いた、使わない値と、処理と、処理の結果。"""
    kinds, results = _provided(model), {}
    for _, item in _calls(model):
        results.setdefault(item["name"], {FAILED}).update(item["results"] or ())
    for test in model.tests.values():
        for name in test.data["values"]:
            if name not in kinds:
                yield Problem("TEST_DATA_NOT_USED", f"値 {name} を示す部品がありません。", **test.place, path=f"values.{name}", value=name)
        for name, call in test.data["calls"].items():
            if name not in results:
                yield Problem("TEST_DATA_NOT_USED", f"処理 {name} を呼ぶ動作がありません。", **test.place, path=f"calls.{name}", value=name)
            elif call["result"] is not None and call["result"] not in results[name]:
                yield Problem("TEST_DATA_NOT_USED", f"処理 {name} に、結果 {call['result']} はありません。", **test.place, path=f"calls.{name}.result", value=call["result"])


def _wanted(element):
    """絞り込み、行、条件に使う、選んだものの (場所, 名前)。"""
    source = element["data"]["from"]
    yield from ((f"data.from.where[{index}].value", item["value"]["selection"]) for index, item in enumerate(source.get("where", ())) if "selection" in item["value"])
    if "selection" in source.get("key", ()):
        yield "data.from.key", source["key"]["selection"]
    for group, items in (element.get("itemEnabledWhen") or {}).items():
        yield from ((f"itemEnabledWhen.{group}[{index}].{side}", item[side]["selection"]) for index, item in enumerate(items) for side in ("left", "right") if "selection" in item[side])


def _cycles(model, used):
    """選んだものの、互いの絞り込み。"""
    needs = {}
    for document, element in used:
        if name := element.get("selection"):
            for path, other in _wanted(element):
                if path.startswith("data.from.where"):
                    needs.setdefault(name, {}).setdefault(other, (document, element, path))

    def reached(name, seen):
        for other in needs.get(name, ()):
            if other not in seen:
                seen.add(other)
                reached(other, seen)
        return seen
    known = set()
    for name in needs:
        if name not in known and name in (around := reached(name, set())):
            known |= {other for other in around if name in reached(other, set())}
            other, (document, element, path) = next(item for item in needs[name].items() if item[0] in known)
            yield Problem("DATA_CYCLE", f"選んだもの {'、'.join(sorted(known & around))} が、互いの絞り込みに使われています。", **document.place, element=element["id"], path=path, value=other)


def _selections(model):
    """入れるもののない、選んだもの。"""
    filled = {name for name, item in model.project.data["selections"].items() if item["initial"] == "First"}
    used = _tabled(model)
    filled |= {element["selection"] for _, element in used if element.get("selection")}
    filled |= {action["selection"] for document in model.scenes.values() for _, action in placed_actions(document) if action["action"] == "MoveSelection"}
    asked = [(document.place | dict(element=element["id"]), _wanted(element)) for document, element in used]
    asked += [(place, ((f"{place['path']}.arguments.{name}", spec["selection"]) for name, spec in item["arguments"].items() if "selection" in spec)) for place, item in _calls(model)]
    for place, wanted in asked:
        seen = set()
        for path, name in wanted:
            if name in model.project.data["selections"] and name not in filled | seen:
                seen.add(name)
                yield Problem("SELECTION_NOT_SET", f"選んだもの {name} を入れる、一覧、動作、始めの値がありません。", **place | dict(path=path), value=name)


def _state_rows(model):
    """ステートで行を指す部品を示すのに、行がないステート。"""
    if not isinstance(model.tables, Tables):
        return
    shapes = {}
    for document, element in _tabled(model):
        source = element["data"]["from"]
        scene, table = model.scenes.get(source.get("key", {}).get("state")), model.tables.found.get(source["table"])
        if scene is None or table is None or len(table.primary) != 1:
            continue
        place = document.place | dict(element=element["id"], path="data.from.key")
        if not states.machine(scene):
            yield Problem("STATE_ROW_NOT_FOUND", f"シーン {scene.id} には、ステートがありません。", **place, value=scene.id)
            continue
        if scene is document:
            if scene.id not in shapes:
                shapes[scene.id] = [(state, {item["id"] for item in states.shown_elements(shape)}) for state, shape in states.variants(model, scene)]
            needed = [state for state, shown in shapes[scene.id] if element["id"] in shown]
        else:
            needed = states.names(scene)
        for state in needed:
            if table.place(state) is None:
                yield Problem("STATE_ROW_NOT_FOUND", f"テーブル {table.name} に、ステート {state} の行がありません。", **place, value=state)


def _unguided(model):
    """コンソール操作で使えないボタンと、使う入力を示していないボタン。"""
    for document in model.scenes.values():
        # 対応する入力は、どれかのステートにあればよい。使う入力は、どのステートでも示す
        found, able = {}, set()
        for state, shape in states.variants(model, document):
            for usable, problem in _inputs(model, shape, state):
                key = problem.code, problem.place["element"]
                if usable:
                    able.add(key)
                else:
                    found.setdefault(key, problem)
        yield from (problem for key, problem in found.items() if key not in able or key[0] == "NO_GUIDE")


def _inputs(model, document, state):
    """(使えるか, 使えないときの問題)。state は、document に当てはめたステート。"""
    bar = model.project.data["guideBar"]["enabled"]
    parts = [element for _, element in elements(document)] if state is None else list(states.shown_elements(document))
    live = {element["id"] for element in parts} if state is None else {element["id"] for element in states.shown_elements(document, False)}
    where = "" if state is None else f"（ステート {state}）"
    guides = [element for element in parts if element["type"] == "InputGuide"]
    shown = {element["button"] for element in guides} - {None}
    named = {element["input"] for element in guides if element["button"] is None and element["source"] == "Input"}
    named |= {item["input"] for item in document.data["guides"] or () if bar and item["source"] == "Input"}
    cancel = document.data["cancelElement"]
    answers = {element["id"] for element in parts if element["type"] == "Button" and element["input"]} | {cancel}
    for element in parts:
        place = document.place | dict(element=element["id"])
        if element["type"] == "InputGuide":
            target = next((item for item in parts if item["id"] == element["button"]), None)
            if target and target["type"] == "Button" and target["id"] in live:
                yield target["id"] in answers, Problem("NO_INPUT", f"ボタン {target['id']} に対応する入力がないため、アイコンを表示できません。", **place, path="button")
        if element["type"] != "Button" or element["id"] not in live:
            continue
        if not element["focusable"] and any(item["actions"] for item in element["interactions"]):
            yield element["id"] in answers, Problem("NO_INPUT", "カーソルで選べず、対応する入力もないため、コンソール操作で使えません。", **place, path="input")
        if element["id"] in answers and element["id"] not in shown:
            name = "Cancel" if element["id"] == cancel else element["input"]
            # 共通のガイドは、指定がなければ、取消を自動で示す
            if name not in named and not (name == "Cancel" and bar and document.data["guides"] is None):
                yield False, Problem("NO_GUIDE", f"使う入力を示す、入力ガイドアイコンがありません。{where}", **place, value=name)


def _overlaps(model):
    """キャンセルのボタンがあるために、使われないキャンセルの動作。"""
    for document in model.scenes.values():
        shapes = [shape.data for _, shape in states.variants(model, document)]
        # どのステートでも使われないものだけを知らせる
        listed = [{item["id"] for item in data["triggers"] if item["event"] == "Input" and item["input"] == "Cancel"} for data in shapes]
        used = {id for data, ids in zip(shapes, listed) for id in ids if data["cancelElement"] is None}
        if set().union(*listed) - used:
            yield Problem("CANCEL_OVERLAP", "キャンセルのボタンを優先するため、キャンセルの入力のきっかけは使われません。", **document.place, path="cancelElement")
        elif document.data.get("cancelResult") is not None and not document.data["closeOnBackdrop"] and all(data["cancelElement"] for data in shapes):
            yield Problem("CANCEL_OVERLAP", "キャンセルのボタンを優先するため、キャンセルの入力で付ける結果は使われません。", **document.place, path="cancelElement")


def _states(model, document):
    """ステートの遷移と、部品の表示の抜け。"""
    found = states.links(model, document)
    tops, items = states.callers(document, found), states.machine(document)["states"]
    leaves = {link.state for link in found if link.item["action"] in STATES and link.item.get("state") != link.state
              or link.item["action"] in MOVES and link.item["action"] != "OpenCommonDialog"}
    for index, item in enumerate(items):
        id, place = item["id"], document.place | dict(path=f"stateMachine.states[{index}]", value=item["id"])
        if id not in tops:
            yield Problem("UNREACHABLE_STATE", f"最初のステートから、ステート {id} にたどり着けません。", **place)
        elif item["keepCaller"] and None in tops[id]:
            yield Problem("CALLER_NOT_FOUND", f"遷移元の表示を残すステート {id} に、遷移元がないまま移ることがあります。", **place)
        if id not in leaves and _stuck(model, document):
            yield Problem("NO_STATE_EXIT", f"ステート {id} から、ほかのステートやシーンへ移る方法がありません。", **place)
    seen = set()
    for link in found:
        key = link.source.id, link.start["id"]
        if link.item["action"] == "ReturnState" and None in tops.get(link.state, ()) and key not in seen:
            seen.add(key)
            yield Problem("RETURN_WITHOUT_CALL", f"ステート {link.state} では、遷移元がなく、戻れないことがあります。{link.start['id']}",
                          **link.source.place, **({} if link.element is None else dict(element=link.element)), value=link.state)
    shown = {element["id"] for _, shape in states.variants(model, document) for element in states.shown_elements(shape)}

    def missing(parts):
        for element in parts:
            if element["id"] not in shown:
                yield Problem("NEVER_SHOWN", "どのステートでも、表示しません。", **document.place, element=element["id"])
            else:
                yield from missing(element.get("children", ()))
    yield from missing(document.data["elements"])


def _stuck(model, document):
    """ステートの側に移る方法がなければ、ほかに移る方法もないシーンか。"""
    if document.kind == "Layout":
        return document.data["blocksInput"]
    if document.kind == "Dialog":
        return document.data["cancelResult"] is None
    layouts = [model.scenes.get(use["layout"]) for use in document.data["layouts"] if use["initial"]]
    return not any(move.action in LEAVES for layout in layouts if layout for move in scene_transitions(document.id, layout))


def _blockers(model, flows):
    """奥への入力を止めたまま、閉じる手段が見当たらないレイアウト。"""
    for name, document in model.scenes.items():
        if document.kind == "Layout" and document.data["blocksInput"]:
            if any(name in scenes and not _closable(model, scenes, document) for scenes in flows.values()):
                yield Problem("LAYOUT_CANNOT_CLOSE", "奥への入力を止めますが、閉じる手段も、ほかへ移る手段も見当たりません。", **document.place)


def _closable(model, scenes, document):
    """表示中に操作できるシーン、プログラムからの通知、開いた動作の続きのどれかで、閉じるか移るか。"""
    group, order = document.data["group"], document.data["order"]
    active = {document.id} | {name for name in scenes if model.scenes[name].kind == "Layout" and model.scenes[name].data["order"] > order}
    while more := {move.target for name in active for move in scenes.get(name, ()) if move.action == "OpenDialog"} - active:
        active |= more
    opening = {(move.scene, move.trigger) for moves in scenes.values() for move in moves
               if move.trigger and move.action == "OpenLayout" and move.target == document.id}

    def closes(move):
        if move.action == "CloseLayout":
            return move.target == document.id
        other = model.scenes.get(move.target) if move.action == "OpenLayout" else None
        return move.action in LEAVES or other is not None and other is not document and group is not None and other.data.get("group") == group
    return any(closes(move) for name, moves in scenes.items() for move in moves
               if name in active or move.event == "RuntimeEvent" or (move.scene, move.trigger) in opening)


def _buttons(model):
    for document in model.scenes.values():
        overridden = {trigger for item in model.scenes.values() if item.kind == "Screen" for used in item.data["layouts"]
                      if used["layout"] == document.id for trigger, actions in used["overrides"].items() if actions}
        for _, element in elements(document):
            if element["type"] == "Button" and not any(item["actions"] or item["id"] in overridden for item in element["interactions"] if item["event"] != "Focused"):
                yield Problem("NO_ACTION", "操作しても、何も起きません。", **document.place, element=element["id"])


def _movement(model, start, flows):
    """開始スクリーンからの経路を調べる。"""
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
            yield Problem("UNREACHABLE_SCENE", "開始スクリーンから、たどり着けません。", **document.place)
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
    common = model.project.data["commonDialog"]
    shared = [(f"toast.slots.{name}", item) for name, item in model.project.data["toast"]["slots"].items() if item["enabled"]]
    shared += [(f"commonDialog.{name}", common[name]) for name in ("title", "message", "button")]
    for path, item in shared:
        name, size = item["font"] or default["asset"], item["size"] or default["size"]
        if (item["font"] or item["size"]) and wrong(name, size):
            yield problem(name, size, model.project.place | dict(path=f"{path}.size"))
    for document in (*model.scenes.values(), *model.prefabs.values()):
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
