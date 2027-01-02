"""フロー編集を、利用者と同じ操作で動かす。マウスのドラッグ、メニュー、入力欄だけを使う。"""

from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton

from gui_sample import LEFT, NONE
from scene_flow_master.application.flowing import MOVING
from scene_flow_master.gui.action_editor import NAMES
from scene_flow_master.gui.data_fields import PickField
from scene_flow_master.gui.fields import Check, Choice, Line, Memo, Tint

MOVES = dict(GoToScreen="screen", OpenLayout="layout", OpenDialog="dialog")


class Hand:
    """window の hold と pick を差し替え、開いた画面に answers の順で答える。"""

    def __init__(self, window, monkeypatch):
        self.window, self.page, self.view = window, window.flow, window.flow.view
        self.answers, self.picks = [], []
        monkeypatch.setattr(window, "hold", self.hold)
        monkeypatch.setattr(self.page, "pick", lambda title, options: self.picks.pop(0))

    def hold(self, run):
        dialog = run.__self__
        # 答える側で操作を終えた画面は、True を返す
        if self.answers.pop(0)(dialog) is True:
            return dialog.result()
        assert dialog.accept_button.isEnabled(), dialog.notice.text()
        dialog.finish()
        return dialog.result()

    @property
    def model(self):
        return self.window.project.model

    # ---- マウス

    def mouse(self, kind, point, button=LEFT, buttons=LEFT, modifiers=NONE):
        target = self.view.viewport()
        event = QMouseEvent(kind, QPointF(point), QPointF(target.mapToGlobal(point)), button, buttons, modifiers)
        QApplication.sendEvent(target, event)

    def drag(self, start, end, button=LEFT):
        self.mouse(QEvent.Type.MouseButtonPress, start, button, button)
        for step in range(1, 5):
            self.mouse(QEvent.Type.MouseMove, start + (end - start) * step / 4, Qt.MouseButton.NoButton, button)
        self.mouse(QEvent.Type.MouseButtonRelease, end, button, Qt.MouseButton.NoButton)

    def head(self, id):
        """ノードの見出しの上の点。"""
        return self.view.mapFromScene(self.view.node_items[id].pos() + QPointF(60, 20))

    def dot(self, id, row):
        item = self.view.node_items[id]
        return self.view.mapFromScene(item.pos() + item.port_point(row))

    def row(self, id, start, path=()):
        """start は、きっかけの ID か (部品, 操作)。"""
        for row, port in enumerate(self.view.node_items[id].shape_data.ports):
            if port.path == tuple(path) and start in (port.start, (port.element, port.event)):
                return row
        raise AssertionError((id, start, path))

    def wire(self, id, start, path, target):
        self.view.show_all()
        end = self.head(target)
        self.drag(self.dot(id, self.row(id, start, path)), end)

    def press(self, id, start, path=()):
        """端子を押して、右に動作の並びを示す。"""
        self.view.show_all()
        item, row = self.view.node_items[id], self.row(id, start, path)
        QTest.mouseClick(self.view.viewport(), LEFT, NONE, self.view.mapFromScene(item.pos() + QPointF(100, item.port_point(row).y())))
        return self.window.flow.inspector.start_panel

    def click(self, box, text):
        """box の中の、text と書いたボタンを押す。"""
        found = [button for button in box.findChildren(QPushButton) if button.text() == text and button.isVisibleTo(box)]
        assert len(found) == 1, (text, len(found))
        QTest.mouseClick(found[0], LEFT)

    def choose(self, menu, *texts):
        """メニューを開き、入れ子の項目を順に選ぶ。"""
        for text in texts:
            menu.aboutToShow.emit()
            entry = next(item for item in menu.actions() if item.text().split("　")[0] == text)
            assert entry.isEnabled(), entry.toolTip()
            menu = entry.menu()
        entry.trigger()

    # ---- 欄

    def fill(self, form, **values):
        for name, value in values.items():
            field = form.fields[name.replace("__", "-")]
            if isinstance(field, PickField):
                self.pick_value(field, value)
            elif isinstance(field, Choice):
                index = field.index_of(value)
                assert index >= 0, (name, value)
                field.setCurrentIndex(index)
                field.activated.emit(index)
            elif isinstance(field, Check):
                if field.isChecked() != value:
                    field.click()
            elif isinstance(field, Line):
                field.setText(value)
                field.editingFinished.emit()
            elif isinstance(field, Memo):
                field.setPlainText(value)
                field.commit()
            elif isinstance(field, Tint):
                field.choose = lambda: value
                field.click()
            else:
                field.setValue(float(value))

    def pick_value(self, field, value):
        """一覧を順に開き、value の項目を選ぶ。決まった値は、行の一覧になければ入力する。"""
        def search(menu, depth):
            menu.aboutToShow.emit()
            for entry in menu.actions():
                if not entry.menu() and entry.data() == value and not entry.isSeparator():
                    return entry
            for entry in menu.actions():
                if depth and entry.menu() and entry.isEnabled() and (found := search(entry.menu(), depth - 1)):
                    return found
            return None
        if field.known == value:
            return
        entry = search(field.choices, 4)
        if entry is None and isinstance(value, dict) and "const" in value:
            const = value["const"]

            def answer(dialog):
                kind = "Boolean" if isinstance(const, bool) else "Text" if isinstance(const, str) else "Integer" if isinstance(const, int) else "Number"
                if (index := dialog.kind.index_of(kind)) >= 0:
                    dialog.kind.setCurrentIndex(index)
                    dialog.kind.activated.emit(index)
                dialog.line.setText("オン" if const is True else "オフ" if const is False else str(const))
            self.answers.append(answer)
            entry = next(item for item in field.choices.actions() if item.text() == "決まった値…")
        assert entry is not None and entry.isEnabled(), (value, entry and entry.toolTip())
        entry.trigger()

    # ---- まとまった操作

    def scene(self, kind, id, name=""):
        def answer(dialog):
            assert dialog.kinds.currentData() == kind
            dialog.line.setText(id)
            dialog.name.setText(name)
        self.answers.append(answer)
        self.choose(self.page.add_button.menu(), dict(Screen="スクリーン", Layout="レイアウト", Dialog="ダイアログ")[kind])
        assert id in self.model.scenes and not self.overlap()

    def overlap(self):
        boxes = [item.mapRectToScene(item.frame()) for item in self.view.node_items.values()]
        return any(a.intersects(b) for index, a in enumerate(boxes) for b in boxes[:index])

    def part(self, scene, kind, id, prefab=None):
        def answer(dialog):
            dialog.kinds.setCurrentIndex(dialog.kinds.findData(kind))
            dialog.line.setText(id)
            if prefab:
                dialog.check()
                dialog.item.setCurrentText(prefab)
        self.answers.append(answer)
        self.page.select(scene)
        self.click(self.page.inspector.scene_panel, "部品を追加")

    def results(self, scene, items, cancel):
        self.page.select(scene)
        panel = self.page.inspector.scene_panel
        for row, item in enumerate(items):
            # 「追加」は、結果の欄の下にある
            panel.add_result()
            panel.results.item(row, 0).setText(item["id"])
            panel.results.item(row, 1).setText(item.get("name", ""))
        index = panel.cancel.index_of(cancel)
        panel.cancel.setCurrentIndex(index)
        panel.cancel.activated.emit(index)

    def layouts(self, screen, uses):
        """レイアウトのノードを、スクリーンのノードに重ねて放す。"""
        for use in uses:
            self.view.show_all()
            self.drag(self.head(use["layout"]), self.head(screen))
        self.page.select(screen)
        box = self.page.inspector.scene_panel.layouts
        for row, use in enumerate(uses):
            if use.get("initial"):
                box.item(row).setCheckState(Qt.CheckState.Checked)

    def start(self, scene, element, item):
        """きっかけと、その動作の並びを作る。"""
        event = item["event"]
        kind = next((found["type"] for found in self.elements(scene) if found["id"] == element), None)
        key = (element, event)
        if kind != "Button" or event != "Click":
            self.page.select(scene)
            panel = self.page.inspector.scene_panel
            from scene_flow_master.core.graph import EVENTS
            self.choose(panel.start_menu, *([EVENTS[event] + "（シーン）"] if element is None else [element, EVENTS[event]]))
        self.build(scene, key, (), item["actions"])
        panel = self.press(scene, key)
        values = {name: item[name] for name in ("name", "input", "seconds", "repeat", "memo") if name in item}
        self.fill(panel.form, **values)
        if panel.form.fields["id"].known != item["id"]:
            self.fill(panel.form, id=item["id"])

    def elements(self, scene):
        from scene_flow_master.core.model import elements
        return [element for _, element in elements(self.model.scenes[scene])]

    def build(self, scene, key, path, actions, screen=None):
        """path の並びに、動作を上から順に加える。"""
        for index, item in enumerate(actions):
            spot = (*path, index)
            # 前に移る動作がある所では、線を引くと置き換えか分岐になるので、並びに加える
            moved = any(before["action"] in MOVING for before in actions[:index])
            if item["action"] in MOVES and screen is None and not moved:
                self.wire(scene, key, path, item[MOVES[item["action"]]])
                panel = self.press(scene, key)
            else:
                panel = self.press(scene, key)
                if screen:
                    self.fill(panel.form, screen=screen)
                tree = panel.editor
                group = path[:-1] if path and path[-1] == "actions" else path
                tree.tree.setCurrentItem(tree.rows[group] if group else None)
                self.choose(tree.menu, NAMES[item["action"]])
            editor = panel.editor
            editor.tree.setCurrentItem(editor.rows[spot])
            if moved and item["action"] in MOVES:
                self.fill(editor.form, target=item[MOVES[item["action"]]])
            self.detail(editor, item, spot)
            if item["action"] == "Branch":
                # 新しい分岐には、2 つの行き先がある
                for _ in item["cases"][2:]:
                    editor.tree.setCurrentItem(editor.rows[spot])
                    self.click(editor, "行き先を追加")
                for number, case in enumerate(item["cases"]):
                    editor.tree.setCurrentItem(editor.rows[(*spot, "cases", number)])
                    self.fill(editor.form, **{name: case[name] for name in ("name", "memo") if name in case})
                for number, case in enumerate(item["cases"]):
                    self.build(scene, key, (*spot, "cases", number, "actions"), case.get("actions", []))
            for name, following in item.get("results", {}).items():
                self.build(scene, key, (*spot, "results", name), following)

    def detail(self, editor, item, spot):
        values = {name: item[name] for name in ("history", "result", "asset", "volume", "name", "memo", "wait", "state", "overlap", "clearCalls") if name in item}
        values |= {name: item[name] for name in ("selection", "by", "loop") if name in item}
        for index, (name, spec) in enumerate(item.get("arguments", {}).items()):
            self.click(editor, "引数を追加")
            self.fill(editor.form, **{f"argument.{index}.value": spec})
            if editor.form.fields[f"argument.{index}.name"].known != name:
                self.fill(editor.form, **{f"argument.{index}.name": name})
        if item["action"] == "RuntimeCall" and "results" in item:
            self.fill(editor.form, useResults=True)
            names = [name for name in item["results"] if name != "Failed"]
            for index, name in enumerate(names):
                if index:
                    self.click(editor, "結果を追加")
                self.fill(editor.form, **{f"result.{index}": name})
            if "Failed" in item["results"]:
                self.click(editor, "失敗したときの続きを書く")
        if item["action"] == "ShowToast":
            values |= {name: item[name] for name in ("text", "key", "slot", "duration") if name in item}
        if item["action"] == "OpenCommonDialog":
            values |= self.common_dialog(editor, item)
        self.fill(editor.form, **values)

    def common_dialog(self, editor, item):
        """欄の数を合わせ、残りの値を返す。"""
        if item.get("title"):
            self.fill(editor.form, title=True)
        while len(editor.value(editor.path)["buttons"]) < len(item["buttons"]):
            self.click(editor, "ボタンを追加")
        while (many := len(editor.value(editor.path)["buttons"])) > len(item["buttons"]):
            # それぞれのボタンの行に「削除」がある
            [found for found in editor.form.findChildren(QPushButton) if found.text() == "削除" and found.isVisibleTo(editor)][-1].click()
            assert len(editor.value(editor.path)["buttons"]) == many - 1
        values = {f"{part}.{name}": value for part in ("title", "message") for name, value in (item.get(part) or {}).items()}
        values |= {f"button.{index}" + ("" if name == "text" else f".{name}"): value for index, button in enumerate(item["buttons"]) for name, value in button.items()}
        return values | {name: item[name] for name in ("buttonAlign", "initialButton", "cancelButton", "closeOnBackdrop", "backdrop") if name in item}

    def add_states(self, scene, machine):
        """シーン編集で、ステートと、ステートだけのきっかけを作る。動作は、フロー編集で組み立てる。"""
        page = self.window.open_scene(scene)
        page.stage_button.click()
        for state in machine["states"]:
            def answer(dialog):
                dialog.line.setText(state["id"])
                dialog.name.setText(state.get("name", ""))
            self.answers.append(answer)
            self.click(page.state_list, "追加")
            for item in state.get("triggers", ()):
                from scene_flow_master.core.graph import EVENTS
                self.choose(page.state_card.menu, EVENTS[item["event"]])
                self.fill(page.start_panel.form, **{name: item[name] for name in ("id", "input", "seconds", "repeat", "name", "memo") if name in item})
                self.click(page.start_panel, "ステートの設定へ")
        self.window.tabs.setCurrentIndex(0)
        # 部品を置いて縦に伸びたノードが、ほかに重なっていることがある
        self.click(self.page, "並べ直す")
        for state in machine["states"]:
            for item in state.get("triggers", ()):
                self.build(scene, item["id"], (), item["actions"])

    def override(self, screen, layout, start, actions):
        """レイアウトの端子で、そのスクリーンだけの動作に替えて、線を引き直す。"""
        panel = self.press(layout, start)
        self.fill(panel.form, screen=screen)
        if any(item["action"] not in MOVES for item in actions):
            # 元の動作を消してから、並びを組み立てる
            while panel.editor.rows:
                panel.editor.tree.setCurrentItem(next(iter(panel.editor.rows.values())))
                self.click(panel.editor, "削除")
            self.build(layout, start, (), actions, screen)
            return
        self.picks.append(0)
        self.view.show_all()
        item = actions[0]
        self.drag(self.dot(layout, self.row(layout, start)), self.head(item[MOVES[item["action"]]]))
        panel.editor.tree.setCurrentItem(panel.editor.rows[(0,)])
        self.detail(panel.editor, item, (0,))
