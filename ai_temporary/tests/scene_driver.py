"""シーン編集を、利用者と同じ操作で動かす。一覧からのドラッグ、つまみ、入力欄、メニューだけを使う。"""

from types import SimpleNamespace

from PySide6.QtCore import QEvent, QMimeData, QPointF, Qt
from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from flow_driver import Hand
from gui_sample import LEFT, NONE
from scene_flow_master.application import composing
from scene_flow_master.core.model import elements
from scene_flow_master.gui.fields import Maybe, Several
from scene_flow_master.gui.scene_canvas import MIME, palette_data
from scene_flow_master.gui.scene_names import PARTS, TWEENS
from scene_flow_master.gui.state_list import ROLE, SHARED

NO = Qt.MouseButton.NoButton
SPOTS = {(low, high): name for name, (low, high, _) in composing.SPOTS.items()}


class Artist(Hand):
    """1 つのシーンかプレハブの画面を動かす。"""

    def __init__(self, window, monkeypatch):
        super().__init__(window, monkeypatch)
        self.later = []

    def open(self, id, prefab=False):
        self.sheet = self.window.open_prefab(id) if prefab else self.window.open_scene(id)
        self.canvas = self.sheet.canvas
        return self.sheet

    @property
    def panel(self):
        return self.sheet.element_panel

    def fill(self, form, **values):
        for name, value in values.items():
            field = form.fields[name.replace("__", "-")]
            if isinstance(field, Maybe):
                if field.box.isChecked() != (value is not None):
                    field.box.click()
                    field = form.fields[name]
                field = field.inner
                if value is None:
                    continue
            if isinstance(field, Several):
                for index, number in enumerate(value):
                    # 値を変えると、欄が作り直されることがある
                    now = form.fields[name]
                    (now.inner if isinstance(now, Maybe) else now).parts[index].setValue(float(number))
            elif value is not None:
                super().fill(SimpleNamespace(fields={name: field}), **{name: value})

    # ---- キャンバス

    def move(self, kind, spot, button=LEFT, buttons=LEFT, keys=NONE):
        canvas = self.canvas
        QApplication.sendEvent(canvas, QMouseEvent(kind, QPointF(spot), canvas.mapToGlobal(QPointF(spot)), button, buttons, keys))

    def pull(self, start, end, keys=NONE, drop=True):
        self.move(QEvent.Type.MouseButtonPress, start, keys=NONE)
        for step in range(1, 5):
            self.move(QEvent.Type.MouseMove, start + (end - start) * step / 4, NO, LEFT, keys)
        if drop:
            self.move(QEvent.Type.MouseButtonRelease, end, LEFT, NO, keys)

    def tap(self, spot, keys=NONE):
        self.move(QEvent.Type.MouseButtonPress, spot, keys=keys)
        self.move(QEvent.Type.MouseButtonRelease, spot, LEFT, NO, keys)

    def middle(self, id):
        node = self.canvas.node(id)
        return self.canvas.to_view(composing.layout.apply(node.matrix, [value / 2 for value in node.size]))

    def grip(self, side):
        return next(grip[2] for grip in self.canvas.grips() if grip[1] == side)

    def drop(self, kind, spot, source=None):
        """一覧から、キャンバスへドラッグする。"""
        data = QMimeData()
        data.setData(MIME, palette_data(kind, source))
        spot = QPointF(spot)
        for kind in (QDragEnterEvent, QDragMoveEvent):
            QApplication.sendEvent(self.canvas, kind(spot.toPoint(), Qt.DropAction.CopyAction, data, LEFT, NONE))
        QApplication.sendEvent(self.canvas, QDropEvent(spot, Qt.DropAction.CopyAction, data, LEFT, NONE))

    def spot_in(self, parent, kind="Label"):
        """kind の部品を放すと、parent の子になるところ。"""
        canvas = self.canvas
        width, height = canvas.easel.area
        for row in range(1, 60):
            for column in range(1, 60):
                point = column / 60 * width, row / 60 * height
                found = composing.holder_at(canvas.easel.stage, point, kind)
                if (found and found.key) == parent:
                    return canvas.to_view(point)
        return None

    # ---- 部品

    def listed(self):
        """「UI」の 2 つのタブに並ぶ、(種類, プレハブの ID か空)。"""
        found = self.sheet.palette_list
        return [tuple(palette.item(row).data(Qt.ItemDataRole.UserRole)) for palette in (found.basic, found.prefabs) if palette for row in range(palette.count())]

    def element(self, id):
        return next(element for _, element in elements(self.sheet.document) if element["id"] == id)

    def add(self, item, parent=None):
        """部品を加え、内容を item に合わせる。"""
        source = item.get("image") if item["type"] == "Image" else item.get("itemPrefab") or item.get("prefab")
        assert (item["type"], item.get("prefab", "")) in self.listed(), PARTS[item["type"]]
        spot, before = self.spot_in(parent), set(composing.names(self.sheet.document))
        self.drop(item["type"], spot or QPointF(self.canvas.width() / 2, self.canvas.height() / 2), source)
        made, = self.canvas.chosen
        # タブビューには、タブが初めから入る。中身は、ほかの部品と同じように加えるので、消しておく
        tabs = set(composing.names(self.sheet.document)) - before - {made}
        assert made not in before and bool(tabs) == (item["type"] == "TabView")
        if composing.place(self.sheet.document, made)[0] != parent:
            # 親がほかの部品に隠れているときは、階層で動かす
            self.sheet.tree.moved.emit([made], parent, None)
        self.shape(made, item)
        if tabs and item.get("data"):
            # 内容がデータで決まるタブビューには、ひな形の 1 つだけが残る
            left, = tabs & set(composing.names(self.sheet.document))
            self.shape(left, item["children"][0])
            return
        for child in item.get("children", ()):
            self.add(child, item["id"])
        if tabs:
            self.canvas.choose(sorted(tabs))
            QTest.keyClick(self.canvas, Qt.Key.Key_Delete)
            assert not tabs & set(composing.names(self.sheet.document))

    def shape(self, made, item):
        panel, id = self.panel, item["id"]
        self.canvas.choose([made])
        self.fill(panel, id=id)
        assert self.canvas.chosen == [id] and panel.id == id
        self.rect(item.get("rect", {}))
        self.fill(panel, **{name: item[name] for name in ("name", "memo", "visible", "enabled", "opacity", "style", "focusable") if name in item})
        for state, looks in item.get("styleOverrides", {}).items():
            self.fill(panel, state=state)
            self.fill(panel, **looks)
        self.fill(panel, state="Normal")
        text = item.get("text", {})
        if "text.value" in panel.fields:
            self.fill(panel, **{f"text.{name}": value for name, value in (dict(value="") | text).items()})
        done = {"id", "type", "rect", "name", "memo", "visible", "enabled", "opacity", "style", "focusable", "styleOverrides", "text", "children", "data", "tweens", "options",
                "sampleItems", "interactions", "navigation", "layout", "bind", "selection", "itemEnabledWhen"}
        # 範囲を広げてから、値を入れる
        order = sorted(item.keys() - done, key=lambda name: ["max", "min", "step", "value"].index(name) if item["type"] in ("Slider", "ProgressBar") and name in ("max", "min", "step", "value") else 9)
        if item.get("options"):
            self.options(item["options"])
        self.fill(panel, **{name: item[name] for name in order})
        if item.get("sampleItems"):
            self.samples(item["sampleItems"])
        if item.get("data") and "from" in item["data"]:
            self.tabled(item)
        elif data := item.get("data"):
            self.fill(panel, data=True)
            for name in ("key", "valueType", "format", "memo", "sample"):
                if name in data:
                    value = data[name]
                    self.fill(panel, **{f"data.{name}": value if data["valueType"] in ("Boolean", "Image") or name != "sample" else str(value)})
        self.tweens(id, item.get("tweens", {}))
        for side, target in item.get("navigation", {}).items():
            self.fill(panel, **{f"navigation.{side}": panel.shown_move(target)})

    def tabled(self, item):
        """テーブルから読む設定を、一覧から選んで作る。"""
        panel, data, source = self.panel, item["data"], item["data"]["from"]
        self.fill(panel, data=True)
        self.fill(panel, **{"data.source": "Table"})
        self.fill(panel, **{"data.from.table": source["table"]})
        if "state" in source.get("key", ()) and not self.sheet.document.data.get("stateMachine"):
            # ステートは、部品の後に作る
            self.later.append((self.sheet.id, item["id"], source["key"]))
        elif "key" in source:
            self.fill(panel, **{"data.from.key": source["key"]})
        if "value" in data:
            self.fill(panel, **{"data.value": data["value"]})
        if "format" in data:
            self.fill(panel, **{"data.way": "format"})
            self.fill(panel, **{"data.format": data["format"]})
        for name in [name for name in panel.fields if name.startswith("bind.")]:
            self.fill(panel, **{name: item["bind"].get(name.removeprefix("bind."))})
        for group in ("where", "orderBy"):
            for index, part in enumerate(source.get(group, ())):
                self.click_field(f"{group}.add")
                for name, value in part.items():
                    self.fill(panel, **{f"{group}.{index}.{name}": value == "All" if name == "whenNone" else value})
        if item.get("selection"):
            self.fill(panel, selection=item["selection"])
        for group, parts in (item.get("itemEnabledWhen") or {}).items():
            self.fill(panel, when=group)
            for index, part in enumerate(parts):
                if index:
                    self.click_field("when.add")
                for name in ("left", "is", "right"):
                    self.fill(panel, **{f"when.{index}.{name}": part[name]})

    def click_field(self, name):
        QTest.mouseClick(self.panel.fields[name], LEFT)

    def rect(self, rect):
        """アンカーを選んでから、位置と大きさを入れる。"""
        panel = self.panel
        wanted = dict(anchorMin=[0.5, 0.5], anchorMax=[0.5, 0.5], pivot=[0.5, 0.5], position=[0, 0], sizeDelta=[0, 0]) | rect
        if "anchor" in panel.fields:
            names = [SPOTS[wanted["anchorMin"][axis], wanted["anchorMax"][axis]] for axis in (0, 1)]
            matched = all(float(composing.SPOTS[name][2]) == pivot for name, pivot in zip(names, wanted["pivot"]))
            if panel.fields["with_pivot"].isChecked() != matched:
                panel.fields["with_pivot"].click()
            QTest.mouseClick(panel.fields["anchor"].buttons[tuple(names)], LEFT)
            if not matched:
                self.fill(panel, pivot=wanted["pivot"])
        for axis, letter in enumerate("XY"):
            if f"inset{letter}" in panel.fields:
                self.fill(panel, **{f"inset{letter}": composing.insets(wanted, axis)})
            elif f"axis{letter}" in panel.fields:
                self.fill(panel, **{f"axis{letter}": (wanted["position"][axis], wanted["sizeDelta"][axis])})
            else:
                self.fill(panel, **{("width", "height")[axis]: wanted["sizeDelta"][axis]})
        self.fill(panel, **{name: rect[name] for name in ("rotation", "scale") if name in rect})

    def options(self, items):
        for row, item in enumerate(items):
            self.click(self.panel, "追加")
            for column, name in enumerate(("id", "text")):
                self.panel.fields["options"].item(row, column).setText(item.get(name, ""))

    def samples(self, items):
        for row, item in enumerate(items):
            self.click(self.panel, "追加")
            for column, name in enumerate((*self.panel.sample_names, None)):
                self.cell(row, column, item.get("state", "Normal") if name is None else item["values"].get(name))

    def cell(self, row, column, value):
        table = self.panel.fields["sampleItems"]
        if box := table.cellWidget(row, column):
            box.setCurrentIndex(box.findData(value))
            box.activated.emit(box.currentIndex())
        else:
            table.item(row, column).setText("" if value is None else str(value))

    def tweens(self, id, wanted):
        panel = self.sheet.tween_panel
        for phase, items in wanted.items():
            self.click(panel, dict(enter="出現", exit="消失")[phase])
            for item in items:
                self.canvas.choose([id] if id else [])
                self.choose(panel.add_menu, TWEENS[item["property"]])
                self.fill(panel.form, **{name: value for name, value in item.items() if name != "property"})
                if "duration" not in item:
                    assert panel.form.fields["duration"].known == composing.Decimal("0.15")
        self.click(panel, "出現")

    def guides(self, items, panel=None):
        """共通のガイドの内容を、表で作る。"""
        panel = panel or self.sheet.setting_panel
        while panel.source["guides"]:
            panel.guide_table.setCurrentCell(0, 0)
            self.click(panel.form, "削除")
        for row, item in enumerate(items):
            self.click(panel.form, "追加")
            box = panel.guide_table.cellWidget(row, 0)
            box.setCurrentIndex(box.findData(f"Input:{item.get('input', 'Submit')}" if item.get("source", "Input") == "Input" else item["source"]))
            box.activated.emit(box.currentIndex())
            if item.get("text"):
                panel.guide_table.item(row, 1).setText(item["text"])

    # ---- ステート

    def graph(self, id=None):
        """ステートグラフを開く。id があれば、左の一覧でそのステートを選ぶ。"""
        page = self.sheet
        while page.stage != "graph":
            QTest.mouseClick(page.stage_button, LEFT)
        # 切り替えた直後は、一覧の並びがまだ決まっていない
        QApplication.processEvents()
        if id:
            QTest.mouseClick(page.state_list.list.viewport(), LEFT, NONE, self._state_row(id))
            assert page.state == id
        return page.flow

    def _state_row(self, id):
        box = self.sheet.state_list.list
        item = next(item for item in map(box.item, range(box.count())) if item.data(ROLE) == id)
        box.scrollToItem(item)
        return box.visualItemRect(item).center()

    def state(self, id):
        """ステート編集に移る。id が None ならシーン編集、SHARED なら「共通」の編集とする。"""
        page = self.sheet
        if id is None:
            while page.stage != "scene":
                QTest.mouseClick(page.stage_button, LEFT)
            return
        self.graph()
        if id == SHARED:
            page.flow.view.choose(())
            QTest.mouseClick(page.shared_panel.edit_button, LEFT)
        else:
            QTest.mouseClick(page.state_list.list.viewport(), LEFT, NONE, self._state_row(id))
            QTest.mouseDClick(page.state_list.list.viewport(), LEFT, NONE, self._state_row(id))
        assert page.stage == "state" and page.state == id

    def mark(self, id):
        """表示の印を押す。"""
        tree = self.sheet.tree
        tree.scrollToItem(tree.rows[id])
        QTest.mouseClick(tree.viewport(), LEFT, NONE, tree.eye_rect(tree.rows[id]).center())

    def dress_states(self, id, machine):
        """作ってあるステートに、部品の表示と、そのステートだけの位置、Tween、設定を加える。"""
        page = self.open(id)
        for scene, element, key in self.later:
            if scene == id:
                self.state(None)
                self.canvas.choose([element])
                self.fill(self.panel, **{"data.from.key": key})
        self.state(SHARED)
        # ステートを作る前からある部品は、すべて「共通」で示している
        for element in page.document.data["elements"]:
            if element["id"] not in machine["common"]:
                self.canvas.choose([element["id"]])
                Hand.fill(self, self.panel, show=None)
        self.graph()
        page.flow.view.choose(())
        self.fill(page.shared_panel.form, **{name: machine[name] for name in ("initial", "onReturn") if name in machine})
        for state in machine["states"]:
            self.graph(state["id"])
            if "memo" in state:
                self.fill(page.state_card.form, memo=state["memo"])
            self.state(state["id"])
            for element, item in state["elements"].items():
                self.canvas.choose([element])
                self.fill(self.panel, show=item["show"])
                if place := item.get("place"):
                    self.fill(self.panel, ownPlace=True)
                    self.fill(self.panel, **{f"place{letter}": place["position"][axis] for axis, letter in enumerate("XY")})
                if tweens := item.get("tweens"):
                    panel = page.tween_panel
                    self.fill(self.panel, tweens="own")
                    for phase, wanted in tweens.items():
                        self.click(panel, dict(enter="出現", exit="消失")[phase])
                        for number, tween in enumerate(wanted):
                            panel.pick((element, number))
                            self.fill(panel.form, **{name: value for name, value in tween.items() if name != "property"})
                    self.click(panel, "出現")
            self.canvas.choose([])
            form = page.state_panel.form
            self.fill(form, **{name: state[name] for name in ("keepCaller", "cancelElement") if name in state}, **state.get("focus", {}))
            if state.get("guides") is not None:
                self.fill(form, guides=True)
                self.guides(state["guides"], page.state_panel)

    # ---- シーンの全体

    def settings(self, data):
        self.canvas.choose([])
        panel = self.sheet.setting_panel
        fields = SimpleNamespace(fields={name: widget for name, (widget, _) in panel.fields.items()})
        self.fill(panel.common.form, **{name: data[name] for name in ("memo",) if name in data})
        values = {name: data[name] for name in ("background", "order", "group", "focusable", "backdrop", "closeOnBackdrop", "duration", "cancelElement") if name in data}
        bgm = data.get("bgm", {})
        values |= {name: bgm[name] for name in ("asset", "mode", "fade", "volume", "restart") if name in bgm} | data.get("focus", {}) | data.get("rect", {})
        for name, value in values.items():
            fields.fields = {key: widget for key, (widget, _) in panel.fields.items()}
            self.fill(fields, **{name: value})
        if data.get("guides") is not None:
            self.fill(SimpleNamespace(fields={"guides": panel.fields["guides"][0]}), guides=True)
            self.guides(data["guides"])
        self.tweens(None, data.get("tweens", {}))

    def paint(self, id, data):
        """何もないシーンに、見本の部品と設定を作る。"""
        self.open(id)
        assert not composing.names(self.sheet.document)
        for item in data.get("elements", ()):
            self.add(item)
        self.settings(data)

    def prefab(self, id, data):
        """プレハブを作り、項目と操作を公開する。"""
        self.window.tabs.setCurrentWidget(self.window.prefabs)
        self.answers.append(lambda dialog: dialog.line.setText(id))
        self.click(self.window.prefabs, "プレハブを作成")
        self.sheet = self.window.tabs.currentWidget()
        self.canvas = self.sheet.canvas
        assert (self.sheet.id, self.sheet.prefab) == (id, True)
        self.shape("Root", data["root"])
        for item in data["root"].get("children", ()):
            self.add(item, data["root"]["id"])
        self.canvas.choose([])
        panel = self.sheet.setting_panel
        self.fill(panel.form, **{name: data[name] for name in ("name", "memo") if name in data})
        for name, item in data.get("properties", {}).items():
            self.publish(item["element"], f"項目　{item['path']}")
            self.fill(panel.detail, id=name)
            for key in ("valueType", "format"):
                if key in item:
                    self.fill(panel.detail, **{key: item[key]})
        for name, item in data.get("events", {}).items():
            from scene_flow_master.core.graph import EVENTS
            self.publish(item["element"], f"操作　{EVENTS[item['event']]}")
            self.fill(panel.detail, id=name)

    def publish(self, element, text):
        panel = self.sheet.setting_panel
        panel.fill_menu()
        menu = next(entry.menu() for entry in panel.menu.actions() if entry.text() == element)
        next(entry for entry in menu.actions() if entry.text() == text).trigger()
