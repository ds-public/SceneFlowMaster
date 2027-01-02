"""動作の並びの編集。分岐とダイアログの結果は、入れ子で示す。

変えるたびに、並びの全体を store へ渡す。並びの最後にだけ書ける動作は、ほかの場所に置けないようにする。
"""

import copy
import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMenu, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget

from ..application import flowing, stating
from ..core import graph, states
from ..core.flow import STATES
from ..core.structure import FAILED, FINAL
from .data_fields import ValueField, small, spread
from .fields import Check, Choice, Form, Line, Maybe, Memo, Real, Tint
from .scene_dialogs import id_problem
from .tips import attach
from .widgets import scene_label

ROLE = Qt.ItemDataRole.UserRole
NAMES = dict(GoToScreen="スクリーンへ移る", GoBack="前のスクリーンに戻る", OpenLayout="レイアウトを表示する", CloseLayout="レイアウトを閉じる",
             OpenDialog="ダイアログを開く", OpenCommonDialog="汎用ダイアログを開く", CloseDialog="このダイアログを閉じる", CloseAllDialogs="すべてのダイアログを閉じる", ShowToast="トーストを表示する",
             PlaySe="SE を鳴らす", Branch="分岐", RuntimeCall="ランタイムの処理を呼ぶ", Quit="アプリケーションを終了する",
             GoToState="ステートへ移る", CallState="ステートを呼ぶ", ReturnState="前のステートに戻る", MoveSelection="選んだものを動かす")
TIPS = dict(GoToScreen="指定したスクリーンへ移ります。並びの最後に置きます", GoBack="履歴の最後のスクリーンに戻ります。並びの最後に置きます",
            OpenLayout="レイアウトを表示し、出現が終わるまで待ちます", CloseLayout="レイアウトを閉じ、消失が終わるまで待ちます",
            OpenDialog="ダイアログを開き、閉じた後に、結果に対応する動作を続けます", OpenCommonDialog="文とボタンだけを決めて開き、閉じた後に、押したボタンに対応する動作を続けます",
            CloseDialog="結果を付けて閉じます。並びの最後に置きます",
            CloseAllDialogs="すべて閉じて、スクリーンに戻ります。並びの最後に置きます", ShowToast="トーストを表示します。消えるのは待ちません",
            PlaySe="SE を鳴らします。鳴り終わるのは待ちません", Branch="ランタイムが、行き先の 1 つを選びます",
            RuntimeCall="保存や購入など、ランタイムが行う処理を呼びます", Quit="アプリケーションを終了します。並びの最後に置きます",
            GoToState="指定したステートへ移ります", CallState="指定したステートへ移り、後で戻れるようにします", ReturnState="呼んだステートに戻ります",
            MoveSelection="テーブルの、前か後ろの行を選びます")
HISTORY = (("Push", "今のスクリーンを加える"), ("Replace", "今のスクリーンを加えない"), ("Clear", "履歴をすべて消す"))
TARGETS = dict(GoToScreen=("screen", "Screen"), OpenLayout=("layout", "Layout"), CloseLayout=("layout", "Layout"), OpenDialog=("dialog", "Dialog"))
NONE = dict(Screen="スクリーンがありません", Layout="レイアウトがありません", Dialog="ダイアログがありません")
# 移る先のステートを持つ動作
MOVES = "GoToState", "CallState"
ALIGNS = (("Left", "左揃え"), ("Center", "中央揃え"), ("Right", "右揃え"))
SLOTLESS = "使うスロットがありません。フロー編集の「トースト…」で、スロットを使う設定にしてください"


def describe(model, item, state_words):
    """一覧に示す、動作の短い説明。state_words は、ステートの ID から、示す名前を引く。"""
    kind = item["action"]
    text = NAMES[kind]
    if kind in TARGETS:
        target = item.get(TARGETS[kind][0])
        name = model.scenes[target].data["name"] if target in model.scenes else ""
        text += f": {name or target or '自分'}"
    if kind == "GoToScreen" and item.get("history", "Push") != "Push":
        text += f"（{dict(Replace='履歴に加えない', Clear='履歴を消す')[item['history']]}）"
    if kind == "CloseDialog" and item.get("result"):
        text += f": 結果 {item['result']}"
    if kind in ("GoToState", "CallState"):
        text += f": {state_words.get(item['state'], item['state'])}"
    if item.get("clearCalls"):
        text += "（遷移元の記録を消す）"
    if kind == "PlaySe":
        text += f": {item['asset']}"
    if kind == "MoveSelection":
        text += f": {item['selection']}（{item.get('by', 1):+d}）"
    if kind == "RuntimeCall":
        text += f": {item['name']}" + ("" if item.get("wait", True) else "（待たない）")
    if kind in ("ShowToast", "OpenCommonDialog"):
        text += "「" + (item if kind == "ShowToast" else item["message"])["text"].replace("\n", " ") + "」"
    if item.get("slot"):
        text += f"（スロット {item['slot']}）"
    return text


def scenes(model, kind):
    return [(id, scene_label(item)) for id, item in sorted(model.scenes.items()) if item.kind == kind]


def allowed(model, kind):
    """この種類のシーンに書ける動作。"""
    return model.schemas[kind]["$defs"]["Actions"]["items"]["x-names"]


class ActionEditor(QWidget):
    """holder は、並びを書くシーンの種類。store(並び, 説明) が False を返したら、変えなかったものとする。"""

    def __init__(self, store):
        super().__init__(objectName="group")
        self.store = store
        # 並びのあるシーンの ID。ダイアログの結果を選ぶために使う
        self.owner = None
        # 移るステートのあるシーンの ID。スクリーンが上書きしたレイアウトの動作では、スクリーンとする
        self.stage = None
        self.at_state = None
        self.project, self.items, self.holder, self.path, self.key = None, [], "Screen", None, None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.tree = QTreeWidget(headerHidden=True, toolTip="上から順に実行します。押すと、下で内容を変えられます")
        self.tree.setMinimumHeight(150)
        self.tree.currentItemChanged.connect(lambda *_: self.picked())
        layout.addWidget(self.tree, 1)
        line = QHBoxLayout()
        self.add_button = QPushButton("動作を追加", toolTip="選んだ動作の後に追加します。分岐の行き先か結果を選んでいれば、その中に追加します")
        self.menu = QMenu(self)
        self.menu.setToolTipsVisible(False)
        self.menu.aboutToShow.connect(self.fill_menu)
        self.add_button.setMenu(self.menu)
        self.case_button = QPushButton("行き先を追加", toolTip="選んだ分岐に、行き先を追加します")
        self.case_button.clicked.connect(self.add_case)
        self.up_button = QPushButton("上へ", toolTip="選んだ動作を、1 つ前にします")
        self.down_button = QPushButton("下へ", toolTip="選んだ動作を、1 つ後にします")
        self.delete_button = QPushButton("削除", toolTip="選んだ動作か、分岐の行き先を削除します。中の動作も削除されます")
        self.up_button.clicked.connect(lambda: self.shift(-1))
        self.down_button.clicked.connect(lambda: self.shift(1))
        self.delete_button.clicked.connect(self.remove)
        for button in (self.add_button, self.case_button, self.up_button, self.down_button, self.delete_button):
            line.addWidget(button)
        layout.addLayout(line)
        self.form = Form()
        self.room = QVBoxLayout()
        layout.addLayout(self.room)
        self.room.addWidget(self.form)

    # ---- 表示

    def show_actions(self, project, holder, items, path=None):
        """path は、選ぶ動作の場所。省くと、今の選択を保つ。"""
        self.project, self.holder, self.items = project, holder, items
        if path is not None:
            self.path = path or None
        self.tree.blockSignals(True)
        self.tree.clear()
        self.rows = {}
        self._fill(self.tree.invisibleRootItem(), items, ())
        self.tree.expandAll()
        if self.path not in self.rows:
            self.path = None
        self.tree.setCurrentItem(self.rows.get(self.path))
        self.tree.blockSignals(False)
        self.show_form()

    def _row(self, parent, text, path):
        row = QTreeWidgetItem(parent, [text])
        row.setData(0, ROLE, path)
        row.setToolTip(0, text)
        self.rows[path] = row
        return row

    def _fill(self, parent, items, path):
        model = self.project.model
        for index, item in enumerate(items):
            spot = *path, index
            row = self._row(parent, describe(model, item, dict(self.state_names())), spot)
            if item["action"] == "Branch":
                for number, case in enumerate(item["cases"]):
                    self._fill(self._row(row, f"▷ {case['name']}", (*spot, "cases", number)), case.get("actions", []), (*spot, "cases", number, "actions"))
            elif item["action"] in ("OpenDialog", "OpenCommonDialog") or item.get("results"):
                for name, label in self.results(item):
                    self._fill(self._row(row, f"▷ {label}", (*spot, "results", name)), item.get("results", {}).get(name, []), (*spot, "results", name))

    def results(self, item):
        """ダイアログか処理の結果の (ID, 表示)。ダイアログにないものも、消せるように示す。"""
        if item["action"] == "RuntimeCall":
            return [(name, f"{name} のとき") for name in item["results"]]
        if item["action"] == "OpenCommonDialog":
            return [(name, f"{text} のとき") for name, text in graph.common_results(dict(closeOnBackdrop=False) | item)]
        dialog = self.project.model.scenes.get(item["dialog"])
        known = dialog.data["results"] if dialog is not None and dialog.kind == "Dialog" else []
        found = [(result["id"], f"{result['name'] or result['id']} のとき") for result in known]
        return found + [(name, f"{name}（ダイアログにない結果）") for name in item.get("results", {}) if all(name != id for id, _ in found)]

    def picked(self):
        row = self.tree.currentItem()
        self.path = row.data(0, ROLE) if row else None
        # 番号と文字が混ざった組は、そのままの形で返る
        self.path = tuple(self.path) if self.path is not None else None
        self.show_form()

    def value(self, path):
        found = self.items
        for key in path:
            found = found[key]
        return found

    @property
    def group(self):
        """分岐の行き先か、結果を選んでいるか。"""
        return self.path is not None and len(self.path) >= 2 and self.path[-2] in ("cases", "results")

    def branch(self):
        """選んでいるか、選んだ行き先を含む、分岐の場所。"""
        if self.path is None:
            return None
        if self.group:
            return self.path[:-2] if self.path[-2] == "cases" else None
        return self.path if self.value(self.path)["action"] == "Branch" else None

    # ---- 並びの変更

    def commit(self, items, label, path=None):
        """並びの全体を渡す。path は、変えた後に選ぶ場所。"""
        before = self.path
        if path is not None:
            self.path = path or None
        if self.store(items, label) is False:
            self.path = before
            return False
        return True

    def spot(self):
        """(加える並びの場所, 加える位置)。"""
        if self.path is None:
            return (), None
        if self.group:
            return (*self.path, "actions") if self.path[-2] == "cases" else self.path, None
        return self.path[:-1], self.path[-1] + 1

    def inside(self, path):
        """並び。まだ書いていなければ、空とする。"""
        return flowing.inner(copy.deepcopy(self.items), path)

    def fill_menu(self):
        """加えられる動作。加えられない理由があるものは、暗くして理由を示す。"""
        self.menu.clear()
        model, items = self.project.model, self.inside(self.spot()[0])
        for name in allowed(model, self.holder):
            # 使わないものは、示さない
            if name in STATES and not self.state_names() or name == "MoveSelection" and not model.project.data["selections"]:
                continue
            entry = self.menu.addAction(NAMES[name])
            tip = TIPS[name]
            if name in TARGETS and not scenes(model, TARGETS[name][1]) and name != "CloseLayout":
                tip = NONE[TARGETS[name][1]]
                entry.setEnabled(False)
            elif name == "PlaySe" and not self.sounds():
                tip = "SE の素材がありません"
                entry.setEnabled(False)
            elif name == "ShowToast" and not any(on for _, _, on in self.slots()):
                tip = SLOTLESS
                entry.setEnabled(False)
            elif name in FINAL and items and items[-1]["action"] in FINAL:
                tip = f"最後の動作「{NAMES[items[-1]['action']]}」があるため、追加できません。先に削除してください"
                entry.setEnabled(False)
            entry.setToolTip(tip)
            entry.triggered.connect(lambda _, name=name: self.add(name))
        attach(self.menu)

    def state_names(self):
        """移れるステートの (ID, 表示)。"""
        document = self.project.model.scenes.get(self.stage)
        return [(id, stating.word(document, id)) for id in states.names(document)] if document is not None else []

    def sounds(self):
        assets = self.project.model.assets.data["assets"]
        return [(id, f"{id}　{item['name']}" if item["name"] else id) for id, item in sorted(assets.items()) if item["kind"] == "Se"]

    def slots(self):
        """トーストのスロットの (番号, 表示, 使うか)。"""
        found = self.project.model.project.data["toast"]["slots"].items()
        return [(int(id), f"{id}　{item['name']}" + ("" if item["enabled"] else "（使わない設定）"), item["enabled"]) for id, item in found]

    def fresh(self, name):
        """加えたときの、最初の内容。"""
        model, item = self.project.model, dict(action=name)
        if name in TARGETS and not (name == "CloseLayout" and self.holder == "Layout"):
            key, kind = TARGETS[name]
            found = scenes(model, kind)
            if not found:
                return None
            item[key] = found[0][0]
        if name in MOVES:
            # 今のステートへは移らないため、ほかのステートを先にする
            found = self.state_names()
            item["state"] = next((id for id, _ in found if id != self.at_state), found[0][0])
        if name == "PlaySe":
            item["asset"] = self.sounds()[0][0]
        if name == "Branch":
            item["cases"] = [dict(name="行き先 1"), dict(name="行き先 2")]
        if name == "RuntimeCall":
            item["name"] = "Call"
        if name == "MoveSelection":
            item["selection"] = next(iter(model.project.data["selections"]))
        if name == "ShowToast":
            slot = next(id for id, _, on in self.slots() if on)
            item |= dict(text="メッセージ") | (dict(slot=slot) if slot else {})
        if name == "OpenCommonDialog":
            item |= dict(message=dict(text="メッセージ"), buttons=[dict(text="決定"), dict(text="キャンセル")], cancelButton=1)
        return item

    def add(self, name, **values):
        """選んだ場所に、動作を加える。"""
        item = self.fresh(name)
        if item is None:
            return False
        items = copy.deepcopy(self.items)
        path, index = self.spot()
        target = flowing.inner(items, path)
        most = len(target) - 1 if target and target[-1]["action"] in FINAL else len(target)
        index = len(target) if name in FINAL else most if index is None else min(index, most)
        target.insert(index, item | values)
        return self.commit(items, f"動作を追加する（{NAMES[name]}）", (*path, index))

    def neighbours(self, step):
        """step だけ動かした位置。動かせなければ None。"""
        if self.path is None or self.group and self.path[-2] == "results":
            return None
        target, index = self.value(self.path[:-1]), self.path[-1]
        to = index + step
        if not 0 <= to < len(target):
            return None
        if not self.group and any(target[place]["action"] in FINAL for place in (index, to)):
            return None
        return to

    def shift(self, step):
        to = self.neighbours(step)
        if to is None:
            return False
        items = copy.deepcopy(self.items)
        target = flowing.inner(items, self.path[:-1])
        target.insert(to, target.pop(self.path[-1]))
        return self.commit(items, "動作の順を変える", (*self.path[:-1], to))

    def remove(self):
        if self.path is None or not self.can_remove():
            return False
        items = copy.deepcopy(self.items)
        del flowing.inner(items, self.path[:-1])[self.path[-1]]
        return self.commit(items, "行き先を削除する" if self.group else "動作を削除する", ())

    def can_remove(self):
        if self.path is None:
            return False
        if self.group:
            return self.path[-2] == "cases" or self.path[-1] in self.value(self.path[:-2]).get("results", {})
        return True

    # ---- 選んだ動作の内容

    def show_form(self):
        self.up_button.setEnabled(self.neighbours(-1) is not None)
        self.down_button.setEnabled(self.neighbours(1) is not None)
        self.delete_button.setEnabled(self.can_remove())
        item = None
        self.case_button.setVisible(self.branch() is not None)
        if self.path is not None and not (self.group and self.path[-2] == "results"):
            item = self.value(self.path)
        options = {kind: scenes(self.project.model, kind) for kind in NONE} if self.project else {}
        # 欄の数か、選べるものが変わったら、作り直す
        parts = repr(self.slots()) if item and item.get("action") == "ShowToast" else (len(item["buttons"]), bool(item.get("title"))) if item and "buttons" in item else None
        dialog = self.dialog_results() if item and item.get("action") == "CloseDialog" else None
        key = self.path, item and item.get("action", "case"), repr(options), repr(self.state_names()) if self.project else "", parts, repr(dialog), item and sorted(item.get("fade", {})), repr(item and (item.get("arguments"), item.get("results") is not None and list(item["results"]))), \
            item and item.get("action") in ("RuntimeCall", "MoveSelection") and (id(self.project.model.tables), repr(self.project.model.project.data["selections"]))
        values = self.values(item)
        if key == self.key and values.keys() == self.form.fields.keys():
            self.form.load(values)
            self.name_buttons(item)
            return
        self.key = key
        old, self.form = self.form, Form()
        self.build(item, options, dialog)
        self.name_buttons(item)
        self.room.replaceWidget(old, self.form)
        self.form.show()
        old.hide()
        old.deleteLater()
        attach(self.form)

    def dialog_results(self):
        found = self.owner and self.project.model.scenes.get(self.owner)
        return [(None, "結果を付けない")] + [(item["id"], item["name"] or item["id"]) for item in found.data["results"]] if found is not None and found.kind == "Dialog" else []

    def change(self, name, value, label="動作の内容を変える", default=KeyError):
        """選んだ動作の 1 つの項目を変える。既定値と同じなら省く。"""
        items = copy.deepcopy(self.items)
        item = flowing.inner(items, self.path)
        if value == default:
            item.pop(name, None)
        else:
            item[name] = value
        return self.commit(items, label)

    def retarget(self, key, value):
        """移る先を変える。前の移る先だけに当てはまる項目は捨てる。"""
        items = copy.deepcopy(self.items)
        item = flowing.inner(items, self.path)
        if value is None:
            item.pop(key, None)
        else:
            item[key] = value
        if key == "dialog" and "results" in item:
            known = {result["id"] for result in self.project.model.scenes[value].data["results"]}
            item["results"] = {name: following for name, following in item["results"].items() if name in known or following}
        return self.commit(items, "移る先を変える")

    def values(self, item):
        """欄に示す値。build で作る欄と、同じ名前にする。"""
        if item is None:
            return {}
        if "action" not in item:
            return dict(name=item["name"], memo=item.get("memo", ""))
        kind, found = item["action"], {}
        if kind in TARGETS:
            found["target"] = item.get(TARGETS[kind][0])
        if kind in STATES:
            found |= (dict(state=item["state"]) if kind in MOVES else {}) | dict(overlap=item.get("overlap", False)) | (
                dict(clearCalls=item.get("clearCalls", False)) if kind == "GoToState" else {})
        if kind == "GoToScreen":
            found["history"] = item.get("history", "Push")
        if kind in ("GoToScreen", "GoBack"):
            found |= {f"use-{name}": name in item.get("fade", {}) for name in FADE}
            found |= {f"fade-{name}": item["fade"][name] for name in FADE if name in item.get("fade", {})}
        if kind == "CloseDialog":
            found["result"] = item.get("result")
        if kind == "ShowToast":
            found |= dict(text=item["text"], key=item.get("key") or "", slot=item.get("slot", 0), duration=item.get("duration"))
        if kind == "OpenCommonDialog":
            found["title"] = bool(item.get("title"))
            for part in ("title", "message"):
                if item.get(part):
                    found |= {f"{part}.text": item[part]["text"], f"{part}.key": item[part].get("key") or "", f"{part}.align": item[part].get("align", "Center")}
            for index, button in enumerate(item["buttons"]):
                found |= {f"button.{index}": button["text"], f"button.{index}.key": button.get("key") or ""}
            found |= dict(buttonAlign=item.get("buttonAlign", "Center"), initialButton=item.get("initialButton", 0), cancelButton=item.get("cancelButton"),
                          closeOnBackdrop=item.get("closeOnBackdrop", False), backdrop=item.get("backdrop", BACKDROP))
        if kind == "PlaySe":
            found |= dict(asset=item["asset"], volume=item.get("volume", 1))
        if kind == "RuntimeCall":
            found |= dict(name=item["name"], memo=item.get("memo", ""), wait=item.get("wait", True), useResults=item.get("results") is not None)
            for index, (name, spec) in enumerate(item.get("arguments", {}).items()):
                found |= {f"argument.{index}.name": name, f"argument.{index}.value": spec}
            found |= {f"result.{index}": name for index, name in enumerate(item.get("results") or ())}
        if kind == "MoveSelection":
            found |= dict(selection=item["selection"], by=item.get("by", 1), loop=item.get("loop", True))
        return found

    def build(self, item, options, dialog):
        form = self.form
        if item is None:
            return
        if "action" not in item:
            form.add("name", "行き先の名前", Line(item["name"], self.rename_case, "ランタイムが選ぶ行き先の名前です。この分岐の中で、重ならないようにします"))
            form.add("memo", "選ぶ条件", Memo(item.get("memo", ""), lambda value: self.change("memo", value, default=""), "この行き先を選ぶ条件を、AI に伝えます"))
            return
        kind = item["action"]
        if kind in TARGETS:
            key, name = TARGETS[kind]
            found = options[name]
            if kind == "CloseLayout" and self.holder == "Layout":
                found = [(None, "自分"), *found]
            form.add("target", "対象", Choice(found, item.get(key), lambda value: self.retarget(key, value), "移る先か、開閉するシーンです"))
        if kind in MOVES:
            form.add("state", "対象", Choice(self.state_names(), item["state"], lambda value: self.change("state", value), "移る先のステートです"))
        if kind in STATES:
            form.add("overlap", "", Check("消失と出現を同時に行う", False, lambda on: self.change("overlap", on, default=False), "外すと、消える部品の動きが終わってから、次の部品が現れます"))
        if kind == "GoToState":
            form.add("clearCalls", "", Check("遷移元の記録を消す", False, lambda on: self.change("clearCalls", on, default=False),
                                              "入れると、「前のステートに戻る」で戻る先を、すべて忘れます。最初の段階に戻すときに使います"))
        if kind == "GoToScreen":
            form.add("history", "履歴", Choice(HISTORY, item.get("history", "Push"), lambda value: self.change("history", value, default="Push"),
                                             "「戻る」で戻れるように、今のスクリーンを履歴に加えるかを選びます"))
        if kind in ("GoToScreen", "GoBack"):
            self._fade(item)
        if kind == "CloseDialog":
            form.add("result", "結果", Choice(dialog, item.get("result"), lambda value: self.change("result", value, default=None), "開いた側へ伝える結果です"))
        if kind == "ShowToast":
            form.add("text", "文", Memo(item["text"], lambda value: self.change("text", value), "表示する文です。改行できます"))
            form.add("key", "文を決める情報", Line(item.get("key") or "", lambda value: self.change("key", value or None, default=None), KEY_TIP, KEY_HINT, 64))
            form.add("slot", "スロット", Choice([slot[:2] for slot in self.slots()], item.get("slot", 0), lambda value: self.change("slot", value, default=0),
                                            "場所、見た目、動きの設定です。フロー編集の「トースト…」で決めます"))
            form.add("duration", "表示する時間", Maybe(item.get("duration"), lambda value: self.change("duration", value, default=None),
                                                 lambda value, changed: _seconds(value, changed, "出現と消失を含まない、表示する時間です"),
                                                 self.project.model.project.data["toast"]["slots"][str(item.get("slot", 0))]["duration"], tip="外すと、スロットの設定の時間とします"))
        if kind == "OpenCommonDialog":
            self._common(item)
        if kind == "PlaySe":
            form.add("asset", "SE", Choice(self.sounds(), item["asset"], lambda value: self.change("asset", value), "鳴らす SE の素材です"))
            form.add("volume", "音量", Real(0, 1, item.get("volume", 1), lambda value: self.change("volume", value, default=1), tip="1 が、素材のままの大きさです"))
        if kind == "RuntimeCall":
            form.add("name", "処理の名前", Line(item["name"], lambda value: self.change("name", value) if value.strip() else False, "ランタイムの関数の名前などに使います"))
            form.add("memo", "説明", Memo(item.get("memo", ""), lambda value: self.change("memo", value, default=""), "行う処理を、AI に伝えます"))
            form.add("wait", "", Check("終わるまで待つ", item.get("wait", True), lambda value: self.change("wait", value, default=True), "外すと、処理を始めたら、すぐに次の動作へ進みます"))
            # 結果を使うなら、必ず待つ
            form.fields["wait"].setEnabled(item.get("results") is None)
            self._arguments(item)
            self._results(item)
        if kind == "MoveSelection":
            names = [(name, name) for name in self.project.model.project.data["selections"]]
            form.add("selection", "選んだもの", Choice(names, item["selection"], lambda value: self.change("selection", value), "動かすものの名前です。「共通設定」の「実データ」で定義します"))
            by = form.add("by", "進める数", Real(-1000, 1000, item.get("by", 1), lambda value: self.change("by", value, default=1) if value else False, 1, "1 で次の行、-1 で前の行を選びます。0 は使えません"))
            by.setDecimals(0)
            form.add("loop", "", Check("端まで進んだら、反対の端へ回る", item.get("loop", True), lambda on: self.change("loop", on, default=True), "外すと、端の行で止まります"))

    # ---- ランタイムの処理の、引数と結果

    def _arguments(self, item):
        """処理に渡す値。1 行に 1 つずつ、名前と値を並べる。"""
        form, given = self.form, item.get("arguments", {})
        form.lines.addRow(QLabel("渡す値（引数）"))
        for index, (name, spec) in enumerate(given.items()):
            words = Line(name, lambda value, name=name: self.rename_key("arguments", name, value, "引数"), "処理が受け取る引数の名前です。半角英数字、_、- を使えます", "名前", 64)
            value = ValueField(self.project.model, spec, lambda value, name=name: self.set_argument(name, value), "渡す値です")
            form.lines.addRow(spread((words, 2), (value, 3), (small("×", "この引数を削除します", lambda name=name: self.set_argument(name, None)), 0)))
            form.fields |= {f"argument.{index}.name": words, f"argument.{index}.value": value}
        self._more("引数を追加", "処理に渡す値を、1 つ追加します", self.add_argument)

    def _results(self, item):
        """処理が返す結果の名前。続きの動作は、上の一覧で、結果ごとに書く。"""
        form, results = self.form, item.get("results")
        form.add("useResults", "", Check("結果によって、続きを変える", results is not None, self.use_results, "入れると、処理が返す結果ごとに、続きの動作を決められます。外すと、結果ごとの動作は消えます"))
        if results is None:
            return
        for index, name in enumerate(results):
            words = Line(name, lambda value, name=name: self.rename_key("results", name, value, "結果"), "処理が返す結果の名前です。半角英数字、_、- を使えます", "名前", 64)
            words.setEnabled(name != FAILED)
            drop = small("×", "この結果と、その続きの動作を削除します", lambda name=name: self.set_results({key: value for key, value in self.value(self.path)["results"].items() if key != name}))
            form.lines.addRow(spread((words, 1), (drop, 0)))
            form.fields[f"result.{index}"] = words
        self._more("結果を追加", "処理が返す結果を、1 つ追加します。返しうるものを、すべて書きます", self.add_result)
        if FAILED not in results:
            self._more("失敗したときの続きを書く", "処理が失敗したときの動作を決めます。書かなければ、共通設定の文を、汎用ダイアログで示します", lambda: self.set_results(self.value(self.path)["results"] | {FAILED: []}))

    def _more(self, text, tip, action):
        made = QPushButton(text, toolTip=tip)
        made.clicked.connect(lambda: action())
        self.form.lines.addRow(made)

    def rename_key(self, group, name, to, label):
        """引数か結果の名前を変える。並びの順は保つ。"""
        now = self.value(self.path)[group]
        if id_problem(to, set(now) - {name}, label):
            return False
        return self.change(group, {to if key == name else key: value for key, value in now.items()}, f"{label}の名前を変える")

    def set_argument(self, name, value):
        given = {key: item for key, item in self.value(self.path)["arguments"].items()}
        given.pop(name) if value is None else given.update({name: value})
        return self.change("arguments", given, "処理に渡す値を変える", {})

    def add_argument(self):
        """選んだものがあれば、まだ渡していないものを渡す。"""
        given = self.value(self.path).get("arguments", {})
        known = [name for name in self.project.model.project.data["selections"] if dict(selection=name) not in given.values()]
        word = re.sub(r"[^A-Za-z0-9_-]", "", known[0].rpartition(".")[2]) if known else ""
        name = flowing.counted("arg", given) if not word or word in given else word
        return self.change("arguments", given | {name: dict(selection=known[0]) if known else dict(const=0)}, "処理に渡す値を追加する")

    def use_results(self, on):
        if not on:
            return self.set_results(None)
        items = copy.deepcopy(self.items)
        item = flowing.inner(items, self.path)
        item.pop("wait", None)
        item["results"] = dict(Done=[])
        return self.commit(items, "処理の結果を使う")

    def set_results(self, results):
        return self.change("results", results, "処理の結果を変える", None)

    def add_result(self):
        now = self.value(self.path)["results"]
        rest = {name: value for name, value in now.items() if name != FAILED}
        # 失敗したときの続きは、最後に置く
        return self.set_results(rest | {flowing.counted("Result", now): []} | {name: value for name, value in now.items() if name == FAILED})

    def _fade(self, item):
        """切り替えの演出。選んだ項目だけを、共通設定から変える。"""
        shared, given = self.project.model.project.data["fade"], item.get("fade", {})
        for name, (label, make, tip) in FADE.items():
            self.form.add(f"use-{name}", "", Check(f"{label}を、共通設定から変える", name in given,
                                                  lambda on, name=name: self.set_fade(name, shared[name] if on else None), tip))
            if name in given:
                self.form.add(f"fade-{name}", label, make(given[name], lambda value, name=name: self.set_fade(name, value), tip))

    def set_fade(self, name, value):
        fade = {key: item for key, item in self.value(self.path).get("fade", {}).items() if key != name}
        if value is not None:
            fade[name] = value
        return self.change("fade", fade, "切り替えの演出を変える", {})

    # ---- 汎用ダイアログ

    def _common(self, item):
        """タイトル、メッセージ、ボタンの内容。"""
        form = self.form
        form.add("title", "", Check("タイトルを付ける", bool(item.get("title")), lambda on: self.change("title", dict(text="タイトル") if on else None, default=None),
                                    "外すと、メッセージとボタンだけを示します"))
        for part, label in (("title", "タイトル"), ("message", "メッセージ")):
            if item.get(part):
                form.add(f"{part}.text", label, Memo(item[part]["text"], lambda value, part=part: self.say(part, "text", value), f"{label}の文です。改行できます"))
                form.add(f"{part}.key", "文を決める情報", Line("", lambda value, part=part: self.say(part, "key", value or None), KEY_TIP, KEY_HINT, 64))
                form.add(f"{part}.align", "行の揃え", Choice(ALIGNS, "Center", lambda value, part=part: self.say(part, "align", value, "Center"), "行を寄せる位置です"))
        many = len(item["buttons"])
        for index in range(many):
            words = Line("", lambda value, index=index: self.set_button(index, "text", value), f"押すと、{index} を返すボタンのラベルです", "ラベル", 200)
            key = Line("", lambda value, index=index: self.set_button(index, "key", value or None), KEY_TIP, "文を決める情報", 64)
            drop = QPushButton("削除", toolTip="このボタンを削除します。続くボタンの番号と、番号ごとの動作は、前へ詰めます" if many > 1 else "ボタンは、1 つ以上必要です", enabled=many > 1)
            drop.clicked.connect(lambda _, index=index: self.drop_button(index))
            drop.setFixedWidth(48)
            row = QWidget(objectName="group")
            line = QHBoxLayout(row)
            line.setContentsMargins(0, 0, 0, 0)
            for widget, share in ((words, 3), (key, 2), (drop, 0)):
                line.addWidget(widget, share)
            form.lines.addRow(f"ボタン {index}", row)
            form.fields |= {f"button.{index}": words, f"button.{index}.key": key}
        more = QPushButton("ボタンを追加", toolTip="ボタンを、右の端に追加します")
        more.clicked.connect(self.add_button_item)
        form.lines.addRow(more)
        form.add("buttonAlign", "ボタンの揃え", Choice(ALIGNS, "Center", lambda value: self.change("buttonAlign", value, default="Center"), "ボタンの列を寄せる位置です"))
        numbers = [(index, "") for index in range(many)]
        form.add("initialButton", "最初のカーソル", Choice(numbers, 0, lambda value: self.change("initialButton", value, default=0), "開いたときに、カーソルを置くボタンです"))
        form.add("cancelButton", "キャンセル用", Choice([(None, "なし"), *numbers], None, lambda value: self.change("cancelButton", value, default=None),
                                                "キャンセルの入力で、カーソルを移すボタンです。すでにカーソルがあれば、そのボタンを押します"))
        form.add("closeOnBackdrop", "", Check("外側を押して閉じられる", False, self.set_outside, "外側を押したときに閉じ、-1 を返します"))
        form.add("backdrop", "覆う色", Tint(BACKDROP, lambda value: self.change("backdrop", value, default=BACKDROP), "背後を覆う色です。完全に透明なら、描きません"))
        form.load(self.values(item))

    def name_buttons(self, item):
        """番号を選ぶ欄に、今のラベルを示す。"""
        if item and "buttons" in item:
            for index, button in enumerate(item["buttons"]):
                text = f"{index}：{button['text']}".replace("\n", " ")
                self.form.fields["initialButton"].setItemText(index, text)
                self.form.fields["cancelButton"].setItemText(index + 1, text)

    def say(self, part, name, value, default=None):
        """タイトルかメッセージの 1 つの項目を変える。"""
        words = {key: item for key, item in self.value(self.path)[part].items() if key != name} | ({} if value == default else {name: value})
        return self.change(part, words, "汎用ダイアログの文を変える")

    def set_button(self, index, name, value):
        items = copy.deepcopy(self.items)
        button = flowing.inner(items, self.path)["buttons"][index]
        button.pop(name, None)
        if value is not None:
            button[name] = value
        return self.commit(items, "ボタンを変える")

    def add_button_item(self):
        items = copy.deepcopy(self.items)
        flowing.inner(items, self.path)["buttons"].append(dict(text="ボタン"))
        return self.commit(items, "ボタンを追加する")

    def drop_button(self, index):
        """ボタンを消し、番号で示す項目を、残ったボタンに合わせる。"""
        items = copy.deepcopy(self.items)
        item = flowing.inner(items, self.path)
        del item["buttons"][index]
        for name in ("initialButton", "cancelButton"):
            if (number := item.get(name)) is not None and number >= index:
                item.pop(name)
                if number > index:
                    item[name] = number - 1
        moved = {name: int(name) - (int(name) > index) for name in item.get("results", {}) if name != str(index)}
        if "results" in item:
            item["results"] = {str(to): item["results"][name] for name, to in moved.items()}
        return self.commit(items, "ボタンを削除する")

    def set_outside(self, on):
        """外側を押して閉じられるか。閉じられなければ、そのときの動作も消す。"""
        items = copy.deepcopy(self.items)
        item = flowing.inner(items, self.path)
        item.pop("closeOnBackdrop", None)
        if on:
            item["closeOnBackdrop"] = True
        else:
            item.get("results", {}).pop("-1", None)
        return self.commit(items, "外側を押して閉じられるかを変える")

    def rename_case(self, name):
        cases = self.value(self.path[:-1])
        if not name.strip() or any(case["name"] == name for index, case in enumerate(cases) if index != self.path[-1]):
            return False
        return self.change("name", name, "行き先の名前を変える")

    def add_case(self):
        """選んだ分岐に、行き先を加える。"""
        path = self.branch()
        items = copy.deepcopy(self.items)
        cases = flowing.inner(items, path)["cases"]
        names, number = {case["name"] for case in cases}, len(cases) + 1
        while f"行き先 {number}" in names:
            number += 1
        cases.append(dict(name=f"行き先 {number}"))
        return self.commit(items, "行き先を追加する", (*path, "cases", len(cases) - 1))


BACKDROP = "#80000000"
KEY_TIP = "実行時に、プログラムが文を決めるときの、情報の名前です。書いた文は、見本とします"
KEY_HINT = "決まった文なら空"


def _seconds(value, changed, tip):
    return Real(0, 600, value, changed, tip=tip, suffix=" 秒")


FADE = dict(
    enabled=("フェードの有無", lambda value, changed, tip: Check("フェードする", value, changed, tip), "暗転などの演出を行うかどうかです"),
    color=("色", Tint, "画面を覆う色です"),
    out=("消える時間", _seconds, "今の画面が、色に覆われるまでの時間です"),
    hold=("覆う時間", _seconds, "画面を色で覆ったままにする時間です"),
    **{"in": ("現れる時間", _seconds, "次の画面が、現れるまでの時間です")},
    overlapTween=("Tween を重ねる", lambda value, changed, tip: Check("Tween をフェードに重ねる", value, changed, tip), "消失と出現の Tween を、フェードと同時に行うかどうかです"))
