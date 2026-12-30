"""動作の並びの編集。分岐とダイアログの結果は、入れ子で示す。

変えるたびに、並びの全体を store へ渡す。並びの最後にだけ書ける動作は、ほかの場所に置けないようにする。
"""

import copy

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QMenu, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget

from ..application import flowing
from ..core.model import elements
from ..core.structure import FINAL
from .fields import Check, Choice, Form, Line, Memo, Real, Tint
from .tips import attach
from .widgets import scene_label

ROLE = Qt.ItemDataRole.UserRole
NAMES = dict(GoToScreen="スクリーンへ移る", GoBack="前のスクリーンに戻る", OpenLayout="レイアウトを表示する", CloseLayout="レイアウトを閉じる",
             OpenDialog="ダイアログを開く", CloseDialog="このダイアログを閉じる", CloseAllDialogs="すべてのダイアログを閉じる", ShowToast="トーストを表示する",
             PlaySe="SE を鳴らす", Branch="分岐", RuntimeCall="ランタイムの処理を呼ぶ", Quit="アプリケーションを終了する")
TIPS = dict(GoToScreen="指定したスクリーンへ移ります。並びの最後に置きます", GoBack="履歴の最後のスクリーンに戻ります。並びの最後に置きます",
            OpenLayout="レイアウトを表示し、登場が終わるまで待ちます", CloseLayout="レイアウトを閉じ、退場が終わるまで待ちます",
            OpenDialog="ダイアログを開き、閉じた後に、結果に対応する動作を続けます", CloseDialog="結果を付けて閉じます。並びの最後に置きます",
            CloseAllDialogs="すべて閉じて、スクリーンに戻ります。並びの最後に置きます", ShowToast="トーストを表示します。消えるのは待ちません",
            PlaySe="SE を鳴らします。鳴り終わるのは待ちません", Branch="ランタイムが、行き先の 1 つを選びます",
            RuntimeCall="保存や購入など、ランタイムが行う処理を呼びます", Quit="アプリケーションを終了します。並びの最後に置きます")
HISTORY = (("Push", "今のスクリーンを加える"), ("Replace", "今のスクリーンを加えない"), ("Clear", "履歴をすべて消す"))
TARGETS = dict(GoToScreen=("screen", "Screen"), OpenLayout=("layout", "Layout"), CloseLayout=("layout", "Layout"), OpenDialog=("dialog", "Dialog"),
               ShowToast=("toast", "Toast"))
NONE = dict(Screen="スクリーンがありません", Layout="レイアウトがありません", Dialog="ダイアログがありません", Toast="トーストがありません")


def describe(model, item):
    """一覧に示す、動作の短い説明。"""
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
    if kind == "PlaySe":
        text += f": {item['asset']}"
    if kind == "RuntimeCall":
        text += f": {item['name']}" + ("" if item.get("wait", True) else "（待たない）")
    if kind == "ShowToast" and item.get("text"):
        text += "「" + " / ".join(item["text"].values()) + "」"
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
        self.project, self.items, self.holder, self.path, self.key = None, [], "Screen", None, None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.tree = QTreeWidget(headerHidden=True, toolTip="上から順に実行します。押すと、下で内容を変えられます")
        self.tree.setMinimumHeight(150)
        self.tree.currentItemChanged.connect(lambda *_: self.picked())
        layout.addWidget(self.tree, 1)
        line = QHBoxLayout()
        self.add_button = QPushButton("動作を加える", toolTip="選んだ動作の後に加えます。分岐の行き先か結果を選んでいれば、その中に加えます")
        self.menu = QMenu(self)
        self.menu.setToolTipsVisible(False)
        self.menu.aboutToShow.connect(self.fill_menu)
        self.add_button.setMenu(self.menu)
        self.case_button = QPushButton("行き先を加える", toolTip="選んだ分岐に、行き先を加えます")
        self.case_button.clicked.connect(self.add_case)
        self.up_button = QPushButton("上へ", toolTip="選んだ動作を、1 つ前にします")
        self.down_button = QPushButton("下へ", toolTip="選んだ動作を、1 つ後にします")
        self.delete_button = QPushButton("消す", toolTip="選んだ動作か、分岐の行き先を消します。中の動作も消えます")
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
            row = self._row(parent, describe(model, item), spot)
            if item["action"] == "Branch":
                for number, case in enumerate(item["cases"]):
                    self._fill(self._row(row, f"▷ {case['name']}", (*spot, "cases", number)), case.get("actions", []), (*spot, "cases", number, "actions"))
            elif item["action"] == "OpenDialog":
                for name, label in self.results(item):
                    self._fill(self._row(row, f"▷ {label}", (*spot, "results", name)), item.get("results", {}).get(name, []), (*spot, "results", name))

    def results(self, item):
        """ダイアログの結果の (ID, 表示)。ダイアログにないものも、消せるように示す。"""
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
            entry = self.menu.addAction(NAMES[name])
            tip = TIPS[name]
            if name in TARGETS and not scenes(model, TARGETS[name][1]) and name != "CloseLayout":
                tip = NONE[TARGETS[name][1]]
                entry.setEnabled(False)
            elif name == "PlaySe" and not self.sounds():
                tip = "SE の素材がありません"
                entry.setEnabled(False)
            elif name in FINAL and items and items[-1]["action"] in FINAL:
                tip = f"最後の動作「{NAMES[items[-1]['action']]}」があるため、加えられません。先に消してください"
                entry.setEnabled(False)
            entry.setToolTip(tip)
            entry.triggered.connect(lambda _, name=name: self.add(name))
        attach(self.menu)

    def sounds(self):
        assets = self.project.model.assets.data["assets"]
        return [(id, f"{id}　{item['name']}" if item["name"] else id) for id, item in sorted(assets.items()) if item["kind"] == "Se"]

    def fresh(self, name):
        """加えたときの、最初の内容。"""
        model, item = self.project.model, dict(action=name)
        if name in TARGETS and not (name == "CloseLayout" and self.holder == "Layout"):
            key, kind = TARGETS[name]
            found = scenes(model, kind)
            if not found:
                return None
            item[key] = found[0][0]
        if name == "PlaySe":
            item["asset"] = self.sounds()[0][0]
        if name == "Branch":
            item["cases"] = [dict(name="行き先 1"), dict(name="行き先 2")]
        if name == "RuntimeCall":
            item["name"] = "Call"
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
        return self.commit(items, f"動作を加える（{NAMES[name]}）", (*path, index))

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
        return self.commit(items, "行き先を消す" if self.group else "動作を消す", ())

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
        toast = item and item.get("action") == "ShowToast" and item["toast"]
        dialog = self.dialog_results() if item and item.get("action") == "CloseDialog" else None
        key = self.path, item and item.get("action", "case"), repr(options), toast, repr(dialog), item and sorted(item.get("fade", {}))
        values = self.values(item)
        if key == self.key and values.keys() == self.form.fields.keys():
            self.form.load(values)
            return
        self.key = key
        old, self.form = self.form, Form()
        self.build(item, options, dialog)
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
        if key == "toast":
            item.pop("text", None)
        if key == "dialog" and "results" in item:
            known = {result["id"] for result in self.project.model.scenes[value].data["results"]}
            item["results"] = {name: following for name, following in item["results"].items() if name in known or following}
        return self.commit(items, "移る先を変える")

    def words(self, toast):
        document = self.project.model.scenes.get(toast)
        return [element for _, element in elements(document) if "text" in element] if document is not None else []

    def values(self, item):
        """欄に示す値。build で作る欄と、同じ名前にする。"""
        if item is None:
            return {}
        if "action" not in item:
            return dict(name=item["name"], memo=item.get("memo", ""))
        kind, found = item["action"], {}
        if kind in TARGETS:
            found["target"] = item.get(TARGETS[kind][0])
        if kind == "GoToScreen":
            found["history"] = item.get("history", "Push")
        if kind in ("GoToScreen", "GoBack"):
            found |= {f"use-{name}": name in item.get("fade", {}) for name in FADE}
            found |= {f"fade-{name}": item["fade"][name] for name in FADE if name in item.get("fade", {})}
        if kind == "CloseDialog":
            found["result"] = item.get("result")
        if kind == "ShowToast":
            found |= {f"text-{element['id']}": item.get("text", {}).get(element["id"], "") for element in self.words(item["toast"])}
        if kind == "PlaySe":
            found |= dict(asset=item["asset"], volume=item.get("volume", 1))
        if kind == "RuntimeCall":
            found |= dict(name=item["name"], memo=item.get("memo", ""), wait=item.get("wait", True))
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
        if kind == "GoToScreen":
            form.add("history", "履歴", Choice(HISTORY, item.get("history", "Push"), lambda value: self.change("history", value, default="Push"),
                                             "「戻る」で戻れるように、今のスクリーンを履歴に加えるかを選びます"))
        if kind in ("GoToScreen", "GoBack"):
            self._fade(item)
        if kind == "CloseDialog":
            form.add("result", "結果", Choice(dialog, item.get("result"), lambda value: self.change("result", value, default=None), "開いた側へ伝える結果です"))
        if kind == "ShowToast":
            for element in self.words(item["toast"]):
                form.add(f"text-{element['id']}", element["name"] or element["id"], Line(
                    item.get("text", {}).get(element["id"], ""), lambda value, id=element["id"]: self.set_text(id, value),
                    "このときに表示する文です。空なら、トーストに書いてある文を使います", element["text"]["value"], 4000))
        if kind == "PlaySe":
            form.add("asset", "SE", Choice(self.sounds(), item["asset"], lambda value: self.change("asset", value), "鳴らす SE の素材です"))
            form.add("volume", "音量", Real(0, 1, item.get("volume", 1), lambda value: self.change("volume", value, default=1), tip="1 が、素材のままの大きさです"))
        if kind == "RuntimeCall":
            form.add("name", "処理の名前", Line(item["name"], lambda value: self.change("name", value) if value.strip() else False, "ランタイムの関数の名前などに使います"))
            form.add("memo", "説明", Memo(item.get("memo", ""), lambda value: self.change("memo", value, default=""), "行う処理を、AI に伝えます"))
            form.add("wait", "", Check("終わるまで待つ", item.get("wait", True), lambda value: self.change("wait", value, default=True), "外すと、処理を始めたら、すぐに次の動作へ進みます"))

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

    def set_text(self, id, value):
        text = {key: item for key, item in self.value(self.path).get("text", {}).items() if key != id}
        if value:
            text[id] = value
        return self.change("text", text, "トーストの文を変える", {})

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
        return self.commit(items, "行き先を加える", (*path, "cases", len(cases) - 1))


def _seconds(value, changed, tip):
    return Real(0, 600, value, changed, tip=tip, suffix=" 秒")


FADE = dict(
    enabled=("フェードの有無", lambda value, changed, tip: Check("フェードする", value, changed, tip), "暗転などの演出を行うかどうかです"),
    color=("色", Tint, "画面を覆う色です"),
    out=("消える時間", _seconds, "今の画面が、色に覆われるまでの時間です"),
    hold=("覆う時間", _seconds, "画面を色で覆ったままにする時間です"),
    **{"in": ("現れる時間", _seconds, "次の画面が、現れるまでの時間です")},
    overlapTween=("Tween を重ねる", lambda value, changed, tip: Check("Tween をフェードに重ねる", value, changed, tip), "退場と登場の Tween を、フェードと同時に行うかどうかです"))
