"""シーン編集の表示。編集するものと、背後と手前のシーンを、描く順に組み立てる。再利用する部品も扱う。"""

import math

from ..adapters import images
from ..core import assembling, focusing, showing, tweening
from ..core.stage import Stage


class Easel:
    """1 つの文書の見せ方。

    screen は、背後に表示するスクリーン（スクリーンのほかで使う）。layouts は、一緒に表示するレイアウトの ID。
    states は、部品の名前をキーとする、確かめる状態。moment は、Tween の (enter か exit, ミリ秒)。
    veiled は、編集の間だけ隠す部品の ID。配置は変えず、子とともに見えなくする。
    only は、moment で動かす Tween の (部品の ID, 番号)。None なら、手前のレイアウトも含めて、すべてを動かす。
    device は、入力ガイドアイコンに使う機器。
    """

    def __init__(self, project, document, area=None, screen=None, layouts=(), states=None, moment=None, veiled=(), only=None, device=None):
        self.model, self.painter, self.document = project.model, images.painter(project), document
        self.moment, self.states, self.veiled = moment, states or {}, frozenset(veiled)
        self.only, self.device = only, device
        if document.kind == "Component":
            size = Stage(self.model, document, (0, 0)).area
            # 部品の全体が入る、整数の広さで描く
            self.area = tuple(max(1, math.ceil(value - 1e-6)) for value in size)
        else:
            self.area = tuple(area or self.model.project.data["resolution"]["size"])
        # 隠した部品も含む配置。選択と、つまみに使う
        self.stage = Stage(self.model, document, self.area, hidden=True, device=device)
        scenes = self.model.scenes
        shown = sorted((scenes[id] for id in layouts if id in scenes and scenes[id].kind == "Layout"), key=lambda item: item.data["order"])
        self.behind = []
        if document.kind not in ("Screen", "Component") and screen in scenes:
            self.behind = [scenes[screen], *(item for item in shown if item is not document and item.id != document.id)]
        self.above = shown if document.kind == "Screen" else []

    def _stage(self, document, live=None):
        return Stage(self.model, document, self.area, live, device=self.device)

    def _live(self):
        live = {key: dict(states=set(states)) for key, states in self.states.items() if states}
        for key in self.veiled:
            live.setdefault(key, {})["veiled"] = True
        return live

    def shown(self):
        """描く内容の配置。隠した部品は含めず、確かめる状態と、Tween の途中の姿を当てはめる。"""
        return self._view(self.document).stage

    def _view(self, document):
        live = self._live() if document is self.document else {}
        if self.moment is None or document is not self.document and (self.document.kind != "Screen" or self.only is not None):
            return showing.View(self._stage(document, live))
        phase, time = self.moment
        parts = tweening.only(tweening.parts(self._stage(document)), phase, self.only)
        pose, whole = tweening.pose(parts, phase, time), tweening.length(parts, phase)
        for key, values in pose.items():
            if key is not None:
                live.setdefault(key, {})["tween"] = values
        share = 1.0
        if document.kind == "Dialog" and self.only is None:
            share = min(1.0, time / whole) if whole else 1.0
            share = 1 - share if phase == "exit" else share
        return showing.View(self._stage(document, live), pose, share)

    def length(self, phase):
        """すべての Tween が終わるまでの、ミリ秒。"""
        return tweening.length(tweening.parts(self._stage(self.document)), phase)

    def items(self):
        """編集するものと、その手前のレイアウト、共通のガイド。描く順の一覧とする。"""
        documents = [self.document, *self.above]
        guides = [] if self.document.kind == "Component" else assembling.guide_views(self.model, self.painter.fonts, documents, self.area, self.device)
        return showing.items(self.painter, self.area, [*map(self._view, documents), *guides])

    def behind_items(self):
        """背後のシーン。"""
        return showing.items(self.painter, self.area, [showing.View(self._stage(document)) for document in self.behind])

    def image(self):
        """1 枚に重ねた画像。render の結果と比べるために使う。"""
        return self.painter.image(self.area, self.items())

    # ---- カーソルの移動

    def focus_stages(self):
        """カーソルを移れる範囲のシーン。"""
        if self.document.kind in ("Dialog", "Component"):
            return [self._stage(self.document)]
        # 奥への入力を止めるレイアウトと、その奥の間は、移れない
        own = self.document
        others = [item for item in (*self.behind[1:], *self.above) if not item.data["blocksInput"]]
        if own.data.get("blocksInput"):
            found = [own, *(item for item in others if item.data["order"] >= own.data["order"])]
        else:
            found = [*self.behind[:1], own, *others]
        return [self._stage(item) for item in found if item.kind == "Screen" or item.data["focusable"]]

    def moves(self):
        """カーソルを合わせられる場所と、移動先の一覧。一覧は (場所, 向き, 移動先, 指定したものか) とする。

        指定した移動先が使えず、自動で決まったものは、指定していないものとする。
        """
        found = focusing.spots(self.focus_stages())
        result = []
        for now in found:
            if now.scene != self.document.id:
                continue
            wrap = self.document.data.get("focus", {}).get("wrap", False)
            used = focusing.slides(now.node) + focusing.closed(now.node)
            for direction in focusing.DIRECTIONS:
                if direction in used:
                    continue
                way = focusing.holder(now.node).element["navigation"][direction.lower()]
                target = focusing.move(found, now, direction, wrap)
                if way == "None":
                    result.append((now, direction, None, True))
                elif target is not None:
                    result.append((now, direction, target, way != "Auto" and self._named(target, way)))
        return found, result

    @staticmethod
    def _named(spot, way):
        name = way["element"] if isinstance(way, dict) else way
        return focusing.holder(spot.node).element["id"] == name


def edge_point(box, direction):
    """外接矩形の、向きの辺の中央。"""
    left, bottom, right, top = box
    return dict(Right=(right, (bottom + top) / 2), Left=(left, (bottom + top) / 2), Up=((left + right) / 2, top), Down=((left + right) / 2, bottom))[direction]

