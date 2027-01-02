"""シーン編集の画面の、ステートに関わる部分。documents/05-GuiSpecification.md 第 12 章。

シーン編集、ステートグラフ、ステート編集の 3 つの画面を、タブの中で切り替える。今の画面、選んだステート、遷移元、薄く示すかは、画面だけで覚え、データには残さない。
"""

from PySide6.QtWidgets import QMenu

from ..application import composing, stating
from ..application.easel import Easel
from ..core import state_graph, states
from ..core.problem import Problem, Problems
from .scene_dialogs import NameDialog, StateDialog, WordsDialog
from .state_list import SHARED
from .tips import attach
from .tween_panel import TweenPanel


def words(exc):
    return "\n".join(item.message for item in exc.items) if isinstance(exc, Problems) else exc.message


class StateDesk:
    """ScenePage に加える。

    stage は、scene（シーン編集）、graph（ステートグラフ）、state（ステート編集）のどれか。
    state は、グラフで選んでいるか、編集しているステートの ID とする。「共通」を編集しているときは SHARED、ほかは None とする。
    """

    def begin_states(self):
        self.stage, self.state, self.caller, self.faint = "scene", None, None, False
        self._made = self._whole = self._arrows = None

    # ---- 示す内容

    @property
    def machine(self):
        return states.machine(self.document)

    @property
    def named(self):
        """選んでいるステートの ID。なければ None。"""
        return self.state or None

    @property
    def graphing(self):
        """ステートグラフを示しているか。"""
        return self.stage == "graph"

    @property
    def marking(self):
        """ステート編集を示しているか。"""
        return self.stage == "state"

    def _shape(self):
        """(示す文書, 遷移元の記録)。同じ内容なら、作り直さない。"""
        document, model, state = self.document, self.project.model, self.state if self.marking else None
        key = document, model, state, self.caller, self.area
        if self._made is None or any(new is not old for new, old in zip(key, self._made[0])):
            calls = states.stack(model, document, state, self.caller) if state and states.find(document, state)["keepCaller"] else ()
            shown = document if state is None else states.settled(document, state, calls) if state else states.shared(document)
            self._made, self._whole = (key, shown, calls), None
        return self._made[1:]

    @property
    def shown(self):
        """キャンバスに示す、選んだステートを当てはめた文書。"""
        return self._shape()[0]

    @property
    def calls(self):
        """遷移元の記録。"""
        return self._shape()[1]

    @property
    def editing(self):
        """ステート編集で編集しているステート。「共通」と、ほかの画面では None。"""
        return self.named if self.marking else None

    @property
    def shows(self):
        """部品の ID をキーとする、(表示, ここで指定したものか)。"""
        return stating.shows(self.document, self.named, self.calls) if self.marking else {}

    def own(self, id):
        return stating.own(self.document, self.named, id) if self.marking else {}

    def rest(self, id):
        """ここでの指定をやめたときの表示。"""
        return stating.without(self.document, self.named, self.calls, id)

    @property
    def show_label(self):
        return "表示"

    def state_words(self, id):
        """部品の欄を作り直す目安。"""
        if not self.machine:
            return None
        return self.stage, self.state, self.own(id), self.marking and (self.rest(id), self.shows[id]), [(state, stating.word(self.document, state)) for state in stating.moving(self.document, id)]

    def replaced_parts(self):
        """選んだステートだけの、位置か Tween を持つ部品。"""
        return {id for id, item in states.find(self.document, self.named)["elements"].items() if item["place"] or item["tweens"]} if self.marking and self.named else set()

    def node_of(self, id):
        """部品の配置。キャンバスに示していないものも返す。"""
        if (found := self.canvas.node(id)) or not self.marking:
            return found
        shown = self.shown
        if self._whole is None:
            self._whole = Easel(self.project, shown, self.area, faint=True).stage
        return next((node for node in self._whole.walk() if node.direct and node.element["id"] == id), None)

    def fit_state(self):
        """なくなったステートの選択をやめる。編集していたものがなくなったら、グラフに戻る。"""
        names = states.names(self.document)
        if self.state not in (None, *names) and not (self.state == SHARED and names and self.marking):
            self.state = None
        if self.marking and self.state is None:
            self.stage = "graph"
        if self.caller not in names:
            self.caller = None

    # ---- 画面の切り替え

    def show_stage(self, stage, state=None, caller=None):
        """画面を切り替える。部品ときっかけの選択は外す。"""
        self.tween_panel.stop()
        self.stage, self.state, self.caller, self.start = stage, state, caller, None
        self.mode, self.canvas.arrows = "place", False
        self.canvas.chosen, self.element_panel.state = [], "Normal"
        if self.graphing:
            self.flow.pick_state(state)
        self.refresh()

    def open_scene(self):
        """シーン編集に戻る。"""
        self.show_stage("scene")

    def open_graph(self, state=None):
        self.show_stage("graph", state)

    def leave_state(self):
        """ステート編集から、グラフに戻る。編集していたステートを選んでおく。"""
        self.open_graph(self.named)

    def open_state(self, id):
        """ステート編集に移る。id が SHARED なら、「共通」を編集する。"""
        self.show_stage("state", id)

    def arrows(self):
        """ステートの間の線。同じ内容なら、調べ直さない。"""
        model, document = self.project.model, self.document
        if self._arrows is None or self._arrows[0] is not model or self._arrows[1] is not document:
            self._arrows = model, document, state_graph.arrows(model, document)
        return self._arrows[2]

    def follow_arrow(self, arrow, ahead):
        """線をたどり、先か元のステートの編集に移る。呼んだ先では、今のステートを遷移元とする。"""
        self.show_stage("state", arrow.target if ahead else arrow.source, arrow.source if ahead and arrow.action == "CallState" else None)

    def choose_state(self, state):
        """グラフのステートを選び、見える所に示す。端子と線の選択は外す。"""
        self.state, self.caller = state, None
        self.flow.pick_state(state)
        self.refresh()
        self.flow.reveal(state)

    def follow_graph(self, state):
        """グラフで選んだものに合わせる。"""
        if state != self.state:
            self.state, self.caller = state, None
            self.refresh()
        else:
            self.show_chosen(True)

    def set_caller(self, caller):
        self.caller = caller
        self.refresh()

    def set_faint(self, on):
        self.faint = on
        self.canvas.redraw()

    # ---- 表示

    def set_shows(self, ids, show, brief=False):
        return self.apply(stating.set_shows(self.document, self.named, self.calls, ids, show, brief), "ステートでの表示を変える")

    def switch_show(self, id):
        """ヒエラルキーの印を押した。"""
        ids = self.canvas.chosen if id in self.canvas.chosen else [id]
        self.set_shows(ids, stating.switched(self.document, self.named, self.calls, id), True)

    def fill_shows(self, menu):
        """選んだ部品の、ステートでの表示を選ぶメニュー。"""
        ids = list(self.canvas.chosen)
        if not self.marking or not ids:
            return
        inner = QMenu("このステートでの表示" if self.named else "「共通」での表示", menu)
        kinds = {self.own(id).get("show") for id in ids}
        for show, text in ((None, "指定しない"), *stating.SHOWS.items()):
            entry = inner.addAction(text)
            entry.setToolTip("親、「共通」、遷移元のどれかに従います" if show is None else f"選んだ部品の表示を「{text}」にします")
            entry.setCheckable(True)
            entry.setChecked(kinds == {show})
            entry.triggered.connect(lambda _, show=show: self.set_shows(ids, show))
        attach(inner)
        menu.addMenu(inner)
        if self.named:
            entry = menu.addAction("このステートだけに表示")
            entry.setToolTip("選んだ部品を、ほかのステートでは示さないようにします。ほかのステートと「共通」での指定をやめます")
            entry.triggered.connect(lambda _: self.apply(stating.only(self.document, self.named, ids), "このステートだけに表示する"))

    # ---- 位置

    def _ready(self, make):
        """操作を作る。できなければ、理由を示して None を返す。"""
        try:
            return make()
        except (Problem, Problems) as exc:
            self.tell(words(exc))
            return None

    def set_rects(self, rects, label, merge=None):
        """配置を変える。ステート編集では、そのステートだけの位置を変える。"""
        items = composing.set_rects(self.document, rects) if not self.machine else self._ready(
            lambda: stating.set_rects(self.document, self.shown, self.editing, self.calls, rects))
        return bool(items) and self.apply(items, label, merge)

    def set_rect(self, id, label, merge, rect):
        if not self.machine:
            return self.apply([composing.set_element(self.document, id, rect=rect)], label, merge)
        return self.set_rects({id: rect}, label, merge)

    def apply_rects(self, items, ids, label):
        """揃える操作と、アンカーを変える操作。ステート編集と、位置を置き換えているステートのある部品では、示している位置の上で行う。"""
        if self.machine and (self.marking or stating.replacing(self.document, None, self.calls, ids)):
            items = self._ready(lambda: stating.through(self.project, self.document, self.shown, self.editing, self.calls, items))
        return bool(items) and self.apply(items, label)

    def own_place(self, id, on):
        return self.apply(stating.own_place(self.document, self.shown, self.named, id, on), "このステートだけの位置にする" if on else "このステートだけの位置をやめる")

    # ---- Tween

    def tween_choices(self):
        """ステート編集の「使う Tween」の選択肢。(値, 示す名前)。"""
        found = self.project.model.styles.data["tweenPresets"]
        return [(None, "シーン編集の Tween"), ("none", "動かさない"), *((f"preset:{name}", f"登録: {item['name'] or name}") for name, item in found.items()), ("own", "このステートだけの Tween")]

    def tween_choice(self, id):
        """今の「使う Tween」の値。登録したものと同じ内容なら、それとする。"""
        found = states.find(self.document, self.named)["elements"].get(id, {}).get("tweens")
        if not found:
            return None
        if not any(found.values()):
            return "none"
        return next((f"preset:{name}" for name in self.project.model.styles.data["tweenPresets"] if stating.preset(self.project.model, name) == found), "own")

    def use_tween(self, id, value):
        document = self.document
        if value in (None, "own"):
            items = stating.own_tweens(document, self.shown, self.named, id, value == "own")
        else:
            items = stating.use_tweens(document, self.named, id, dict(enter=[], exit=[]) if value == "none" else stating.preset(self.project.model, value.partition(":")[2]))
        return self.apply(items, "使う Tween を変える")

    # ---- ステート

    def fill_state_menu(self, menu, id, more=None):
        """ステートの一覧とグラフの、右クリックのメニュー。more は、削除の前に、ほかの項目を加える関数。"""
        def add(text, tip, action, on=True):
            entry = menu.addAction(text)
            entry.setToolTip(tip)
            entry.setEnabled(on)
            entry.triggered.connect(lambda _: action())
        add("編集", "ステート編集に移り、このステートで示すものと、位置、動きを決めます", lambda: self.open_state(id))
        add("ここからプレビュー", "このステートから再生します", lambda: self.play_state(id))
        menu.addSeparator()
        add("名前と説明を設定…", "一覧に示す名前と、AI に伝える説明を変えます", lambda: self.describe_state(id))
        add("ID を変える…", "ID を変え、このステートへ移る動作もすべて直します", lambda: self.rename_state(id))
        add("複製…", "同じ内容の、新しいステートを作ります", lambda: self.flow.duplicate(id))
        add("最初のステートにする", "シーンに入ったときの、最初のステートにします", lambda: self.set_first_state(id), self.machine["initial"] != id)
        menu.addSeparator()
        if more:
            more()
            menu.addSeparator()
        add("削除", "このステートを削除します。移る動作が残っていると、削除できません", lambda: self.delete_state(id))

    def add_state(self):
        """一覧の「追加」。グラフの、見える所に置く。"""
        return self.flow.create()

    def _placed(self, id, place):
        """グラフでの位置を決める操作。ほかのノードは動かさない。"""
        return [] if place is None else [*stating.settle_places(self.project.model, self.document), stating.put_node(self.document, id, place)]

    def create_state(self, place=None, more=None):
        """more は、作るステートの ID から、続けて行う操作を返す関数。作った ID を返す。"""
        document = self.document
        used = states.names(document)
        dialog = StateDialog(self, stating.new_id(document), used, "" if used else "今ある部品は、どのステートでも示す「共通」に入ります。見た目は変わりません。")
        if self.run(dialog):
            id, name, memo = dialog.answer
            items = [*stating.create(document, id, name, memo), *self._placed(id, place), *(more(id) if more else ())]
            return id if self._with_state(id, items, f"ステート {id} を作る") else None
        return None

    def _with_state(self, state, items, label):
        """加えたステートを選ぶ。"""
        if not self.apply(items, label):
            return False
        self.choose_state(state)
        return True

    def describe_state(self, id):
        data = states.find(self.document, id)
        dialog = WordsDialog(self, f"{id} の名前と説明", "決定", data["name"], data["memo"], ("一覧に示す名前です。日本語を使えます。空にすると、ID を示します", "このステートの目的を、AI に伝えます"))
        if self.run(dialog) and (values := {name: value for name, value in dialog.answer.items() if value != data[name]}):
            self.apply(stating.set_state(self.document, id, **values), f"{id} の名前と説明を変える")

    def rename_state(self, id):
        dialog = NameDialog(self, "ステートの ID を変える", "ステート", id, [name for name in states.names(self.document) if name != id], "このステートへ移る動作も、すべて直します。")
        if self.run(dialog) and (to := dialog.result_id) != id:
            same = self.state == id
            if self.apply([dict(op="RenameState", scene=self.id, id=id, to=to)], f"ステート {id} の ID を変える") and same:
                self.choose_state(to)

    def duplicate_state(self, id, place=None, more=None):
        names = states.names(self.document)
        dialog = NameDialog(self, "ステートを複製する", "ステート", composing.numbered(id, {name.casefold() for name in names}), names)
        if self.run(dialog):
            self._with_state(dialog.result_id, [dict(op="DuplicateState", scene=self.id, id=id, to=dialog.result_id), *self._placed(dialog.result_id, place), *(more(dialog.result_id) if more else ())], f"ステート {id} を複製する")

    def delete_state(self, id):
        self.delete_states([id])

    def delete_states(self, ids):
        if len(ids) == len(states.names(self.document)):
            self.stop_states()
        else:
            self.apply([dict(op="DeleteState", scene=self.id, id=id) for id in ids], f"ステート {'、'.join(ids)} を削除する")

    def stop_states(self):
        self.apply([dict(op="SetStateMachine", scene=self.id, values=None)], "ステートをやめる")

    def set_first_state(self, id):
        self.apply(stating.set_machine(self.document, initial=id), "最初のステートを変える")

    def move_state(self, step):
        names = states.names(self.document)
        if self.state in names and 0 <= (to := names.index(self.state) + step) < len(names):
            self.apply([dict(op="MoveState", scene=self.id, id=self.state, index=to)], "ステートの順を変える")

    def play_state(self, id):
        self.host.play(self.id, id, self.caller if id == self.state else None)


class SceneTweens(TweenPanel):
    """下の「Tween」。ステート編集では、そのステートで示しているものの動きを示し、変更は、そのステートだけに及ぶ。"""

    @property
    def document(self):
        return self.desk.shown

    def subject(self):
        return self.desk.id, self.desk.stage, self.desk.state

    def groups(self):
        """部品を選んでいなければ、そのステートで示すものだけを並べる。遷移元から残しているものは、動かないため除く。"""
        found = super().groups()
        if not self.desk.marking:
            return found
        shown = {element["id"] for element in states.shown_elements(self.document, not self.desk.calls)}
        return [(id, items) for id, items in found if id in shown]

    def scope(self):
        found = super().scope()
        if found is None and self.desk.marking:
            return frozenset((id, number) for id, items in self.groups() for number in range(len(items)))
        return found

    def target_of_add(self):
        if self.desk.marking and (self.targets() == [None] or any(self.desk.shows[id][0] == "Hidden" for id in self.targets())):
            return None, "このステートで表示している部品を選んでください", False
        return super().target_of_add()

    def store(self, id, items, label, merge=None):
        desk = self.desk
        if not desk.machine:
            return super().store(id, items, label, merge)
        made = desk._ready(lambda: stating.set_tweens(desk.document, desk.editing, desk.calls, id, {self.phase: items}))
        if not made:
            self.refresh()
            return False
        return desk.apply(made, label, merge=merge)

    def use_preset(self, name):
        desk = self.desk
        if not desk.machine:
            super().use_preset(name)
            return
        made = desk._ready(lambda: [item for id in self.targets() for item in stating.apply_preset(desk.project.model, desk.document, desk.editing, desk.calls, id, name)])
        if made:
            desk.apply(made, f"登録した Tween {name} を当てはめる")
