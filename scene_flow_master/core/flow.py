"""シーン間の遷移。きっかけの動作から、スクリーンごとに一覧を作る。"""

from dataclasses import dataclass

from .model import elements
from .structure import branches, starts

MOVES = {"GoToScreen": "screen", "OpenLayout": "layout", "CloseLayout": "layout", "OpenDialog": "dialog", "OpenCommonDialog": None,
         "GoBack": None, "CloseDialog": None, "CloseAllDialogs": None, "Quit": None}
# 同じシーンの中の、ステートの遷移
STATES = {"GoToState", "CallState", "ReturnState"}
OPENS = {"OpenLayout", "OpenDialog"}
RESULTS = dict(Branch="Branch", OpenDialog="DialogResult", OpenCommonDialog="CommonDialogResult", RuntimeCall="CallResult")


@dataclass(frozen=True)
class Transition:
    screen: str
    scene: str
    element: str | None
    trigger: str | None
    event: str
    conditions: tuple
    action: str
    target: str | None
    overridden: bool
    history: str | None = None

    def exported(self):
        """指示書と CLI に示す形。"""
        return dict(screen=self.screen, scene=self.scene, element=self.element, trigger=self.trigger, event=self.event,
                    conditions=[dict(kind=kind, name=name) for kind, name in self.conditions], action=self.action,
                    target=self.target, overridden=self.overridden)


def moves(actions, wanted=MOVES, conditions=()):
    """並びの中の、遷移になる動作を、そこに達する条件とともに返す。"""
    for item in actions:
        if item["action"] in wanted:
            yield conditions, item
        kind = RESULTS.get(item["action"])
        for spot, inner in branches(item):
            name = item["cases"][spot[1]]["name"] if kind == "Branch" else spot[1]
            yield from moves(inner, wanted, (*conditions, (kind, name)))


def scene_transitions(screen, document, overrides=None):
    """screen を表示しているときの、1 つのシーンの遷移。"""
    overrides = overrides or {}
    found = {}
    for element, _, start, actions in starts(document):
        found.setdefault(element and element["id"], []).append((start, actions))
    # 部品は階層の順、シーンのきっかけは最後
    for _, element in elements(document):
        yield from _written(screen, document, element["id"], found.get(element["id"], ()), overrides)
        # 動作として書かなくても、タブは対応するレイアウトを開く
        if element["type"] == "TabButton" and element["layout"] is not None:
            yield Transition(screen, document.id, element["id"], None, "Selected", (), "OpenLayout", element["layout"], False)
    yield from _written(screen, document, None, found.get(None, ()), overrides)
    # 同じく、キャンセルの入力で閉じるダイアログ
    if document.kind == "Dialog" and document.data["cancelResult"] is not None:
        yield Transition(screen, document.id, None, None, "Cancel", (), "CloseDialog", None, False)


def _written(screen, document, element, items, overrides):
    for start, actions in items:
        changed = start["id"] in overrides
        for conditions, item in moves(overrides[start["id"]] if changed else actions):
            key = MOVES[item["action"]]
            target = item[key] if key else None
            if item["action"] == "CloseLayout" and target is None:
                target = document.id
            yield Transition(screen, document.id, element, start["id"], start["event"], conditions,
                             item["action"], target, changed, item.get("history"))


def screen_transitions(model, screen):
    """1 つのスクリーンを表示している間に現れるシーンと、その遷移。"""
    document = model.scenes[screen]
    listed = {item["layout"]: item for item in document.data["layouts"]}
    waiting = [screen, *(name for name, item in listed.items() if item["initial"])]
    found = {}
    while waiting:
        name = waiting.pop(0)
        if name in found or name not in model.scenes:
            continue
        found[name] = list(scene_transitions(screen, model.scenes[name], listed.get(name, {}).get("overrides")))
        waiting += [move.target for move in found[name] if move.action in OPENS]
    return found


def all_transitions(model):
    """すべてのスクリーンの遷移を、スクリーンとシーンの ID の順に並べる。"""
    for screen in sorted(name for name, item in model.scenes.items() if item.kind == "Screen"):
        found = screen_transitions(model, screen)
        for scene in sorted(found):
            yield from found[scene]
