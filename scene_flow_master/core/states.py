"""シーンのステート。documents/02-Specification.md 第 3.6、3.7 節。

ステートを当てはめた文書を作り、描画、進行、検証には、ふつうの文書と同じように渡す。
当てはめた文書の部品は、制作データにない項目 gate（Hidden か Frozen）を持てる。
"""

from dataclasses import dataclass

from .flow import MOVES, STATES, moves
from .model import Document, elements
from .structure import starts


def machine(document):
    """ステートマシン。使わないシーンでは None。"""
    return document.data.get("stateMachine")


def names(document):
    """ステートの ID を、並びの順に返す。"""
    return [item["id"] for item in machine(document)["states"]] if machine(document) else []


def find(document, id):
    return next(item for item in machine(document)["states"] if item["id"] == id)


def shared(document):
    """共通の指定だけを当てはめた文書。どのステートでも示すものを確かめるために使う。"""
    blank = dict(id="", keepCaller=False, elements={}, focus=dict(initial=None), cancelElement=None, guides=None, triggers=())
    made = Document(document.kind, document.file, document.data | dict(stateMachine=machine(document) | dict(states=[blank])), document.id)
    found = settled(made, "")
    return Document(found.kind, found.file, found.data | dict(stateMachine=machine(document)), found.id)


def faded(document, share):
    """ステートを当てはめた文書の、示さない部品を、薄く示すもの。share は、不透明度に掛ける割合。

    薄く示す部品には、項目 faint を付ける。
    """
    def put(element, under=False):
        made = dict(element)
        if element.get("gate") == "Hidden":
            del made["gate"]
            if not under:
                made |= dict(faint=True, opacity=float(element["opacity"]) * share)
                under = True
        if "children" in element:
            made["children"] = [put(child, under) for child in element["children"]]
        return made
    return Document(document.kind, document.file, document.data | dict(elements=[put(element) for element in document.data["elements"]]), document.id)


def table(document, state, calls=()):
    """部品の ID をキーとする、そのステートに当てはまる指定。共通のものと、残している遷移元のものも含む。"""
    return _table(document, state, tuple(calls))


def _table(document, state, calls, alone=False):
    """部品の ID をキーとする、表示、位置、Tween の指定。alone なら、遷移元の表示を残すステートでは、共通の指定も除く。"""
    own, found = find(document, state), {}
    if own["keepCaller"] and calls:
        for id, item in _table(document, calls[-1], calls[:-1]).items():
            found[id] = item | (dict(show="Frozen") if item.get("show") == "Shown" else {})
    elif not (own["keepCaller"] and alone):
        found = {id: dict(show=show) for id, show in machine(document)["common"].items()}
    for id, item in own["elements"].items():
        old = found.get(id, {})
        found[id] = old | {key: value for key, value in item.items() if value is not None}
        if item["tweens"]:
            found[id]["tweens"] = old.get("tweens", {}) | item["tweens"]
    return found


def _cancels(document, state, calls):
    """キャンセルのボタン。残している遷移元のものを、後ろに続ける。"""
    own = find(document, state)
    return [own["cancelElement"] or document.data["cancelElement"], *(_cancels(document, calls[-1], calls[:-1]) if own["keepCaller"] and calls else ())]


def settled(document, state, calls=(), alone=False):
    """ステートを当てはめた文書。calls は、遷移元の記録で、最後のものが直前の遷移元。

    cancels は、キャンセルの図柄を示すボタンとする。操作を止めた部品の見た目を、遷移元のときと同じにする。
    """
    own, table = find(document, state), _table(document, state, tuple(calls), alone)

    def put(element, top=False):
        item = table.get(element["id"], {})
        show, made = item.get("show") or ("Hidden" if top else None), dict(element)
        if show in ("Hidden", "Frozen"):
            made["gate"] = show
        if item.get("place"):
            made["rect"] = element["rect"] | item["place"]
        if item.get("tweens"):
            made["tweens"] = element["tweens"] | item["tweens"]
        if "children" in element:
            made["children"] = [put(child) for child in element["children"]]
        return made
    data, cancels = document.data, _cancels(document, state, tuple(calls))
    made = Document(document.kind, document.file, data | dict(
        elements=[put(element, True) for element in data["elements"]],
        triggers=[*own["triggers"], *data["triggers"]], cancels=cancels, current=state,
        guides=data["guides"] if own["guides"] is None else own["guides"],
        focus=data["focus"] | dict(initial=own["focus"]["initial"] or data["focus"]["initial"])), document.id)
    # 使えないボタンは、指定がないものとする
    made.data["cancelElement"] = cancels[0] if any(element["id"] == cancels[0] for element in shown_elements(made, False)) else None
    return made


def mixed(new, old, stay, hide):
    """遷移の途中の文書。stay の部品は、子孫とともに遷移前のもの（項目 stale を付け、内容も変えない）、hide の部品は、まだ表示しないものとする。"""
    def put(element, before):
        if element["id"] in stay:
            return before | dict(stale=True)
        made = element | (dict(gate="Hidden") if element["id"] in hide else {})
        if "children" in element:
            made["children"] = [put(*pair) for pair in zip(element["children"], before["children"])]
        return made
    return Document(new.kind, new.file, new.data | dict(elements=[put(*pair) for pair in zip(new.data["elements"], old.data["elements"])]), new.id)


def changed(old, new):
    """2 つの Stage の間で、(消える部品, 現れる部品, 位置が変わる前の部品, 変わった後の部品)。どれも、最も外側の部品だけを返す。"""
    before, after = {node.key: node for node in old.walk()}, {node.key: node for node in new.walk()}
    first, last, covered = [], [], set()
    for key, node in after.items():
        if key in before and key not in covered and node.direct and node.element["rect"] != before[key].element["rect"]:
            first.append(before[key])
            last.append(node)
            covered |= {item.key for top in (before[key], node) for item in top.walk()}

    def tops(nodes, others):
        return [node for key, node in nodes.items() if key not in others and key not in covered and (node.parent is None or node.parent.key in others)]
    return tops(before, after), tops(after, before), first, last


def shown_elements(document, frozen=True):
    """ステートを当てはめた文書の、示している部品。frozen が False なら、操作を止めたものも除く。"""
    def walk(items):
        for element in items:
            gate = element.get("gate")
            if gate != "Hidden" and (frozen or gate != "Frozen"):
                yield element
                yield from walk(element.get("children", ()))
    yield from walk(document.data["elements"])


# ---- 遷移の調べ


@dataclass(frozen=True)
class Link:
    """あるステートで起こせる、1 つの遷移。item は動作。source は、きっかけのあるシーン。"""

    state: str
    source: object
    element: str | None
    start: dict
    conditions: tuple
    item: dict


def links(model, document):
    """ステートごとの、ステートとシーンの遷移。スクリーンでは、レイアウトの動作の上書きも含む。"""
    found, outer = [], []
    for use in document.data.get("layouts", ()):
        layout = model.scenes.get(use["layout"])
        if layout is not None and layout.kind == "Layout":
            outer += [(layout, element and element["id"], start, use["overrides"][start["id"]])
                      for element, _, start, _ in starts(layout) if start["id"] in use["overrides"]]
    for state in names(document):
        shape = settled(document, state, alone=True)
        own = [(document, element["id"], start, start["actions"]) for element in shown_elements(shape, False) for start in element.get("interactions", ())]
        own += [(document, None, start, start["actions"]) for start in shape.data["triggers"]]
        for source, element, start, actions in own + outer:
            found += [Link(state, source, element, start, conditions, item) for conditions, item in moves(actions, MOVES.keys() | STATES)]
    return found


def callers(document, found):
    """最初のステートからたどり着けるステートごとの、直前の遷移元になりうるステート。遷移元がないことがあれば、None を含む。"""
    tops, before = {machine(document)["initial"]: {None}}, None
    known = set(names(document))
    while before != (before := {state: frozenset(items) for state, items in tops.items()}):
        for link in found:
            kind, target = link.item["action"], link.item.get("state")
            if link.state not in tops or target not in known or target == link.state:
                continue
            if kind == "CallState":
                tops.setdefault(target, set()).add(link.state)
            elif kind == "GoToState":
                tops.setdefault(target, set()).update({None} if link.item["clearCalls"] else tops[link.state] - {target})
    return tops


def ordered(document, chosen):
    return [id for id in names(document) if id in chosen]


def candidates(document, state, found):
    """遷移元になりうるステート。並びの順に返す。found は、links の結果。"""
    direct = {link.state for link in found if link.item["action"] == "CallState" and link.item["state"] == state}
    return ordered(document, (callers(document, found).get(state, set()) | direct) - {None, state})


def stack(model, document, state, caller=None, found=None, seen=()):
    """そのステートだけを示すときの、遷移元の記録。caller を省くと、表示に要るときだけ、並びの先にある遷移元を選ぶ。"""
    if caller is None:
        if not find(document, state)["keepCaller"] or state in seen:
            return ()
        found = links(model, document) if found is None else found
        caller = next((id for id in candidates(document, state, found) if id not in seen), None)
        if caller is None:
            return ()
    return (*stack(model, document, caller, None, found, (*seen, state)), caller)


def variants(model, document):
    """調べるための、(ステート, 当てはめた文書)。ステートを使わないシーンでは、(None, もとの文書) だけとする。"""
    if not machine(document):
        return [(None, document)]
    found = links(model, document)
    return [(state, settled(document, state, stack(model, document, state, None, found))) for state in names(document)]


def first(model, document):
    """最初の姿の文書。"""
    if not machine(document):
        return document
    state = machine(document)["initial"]
    return settled(document, state, stack(model, document, state)) if state in names(document) else document


def transitions(model, document):
    """指示書と CLI に示す、ステートの遷移の一覧。"""
    if not machine(document):
        return []
    found = links(model, document)
    tops, result = callers(document, found), []
    for link in found:
        kind = link.item["action"]
        if kind in STATES:
            targets = ordered(document, tops.get(link.state, set()) - {None}) if kind == "ReturnState" else [link.item["state"]]
            result.append(dict(scene=document.id, state=link.state, source=link.source.id, element=link.element, trigger=link.start["id"], event=link.start["event"],
                               conditions=[dict(kind=kind, name=name) for kind, name in link.conditions], action=kind, targets=targets))
    return result
