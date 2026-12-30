"""何も選んでいないときの右側。シーンの設定と、再利用する部品の公開。複数を選んだときの欄も置く。"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QListWidget, QListWidgetItem, QMenu, QPushButton, QVBoxLayout, QWidget

from ..application import composing
from ..core import focusing, graph
from ..core.model import elements
from .fields import Check, Choice, Form, Line, Memo, Real, Several, head
from .flow_inspector import ScenePanel, button, line
from .scene_names import FIELDS, VALUES
from .schema_fields import choices, field, put
from .tips import attach
from .widgets import plain

ROLE = Qt.ItemDataRole.UserRole
OWN = dict(Screen=("background",), Layout=("order", "group", "focusable"), Dialog=("backdrop", "closeOnBackdrop"), Toast=("duration",))
ALIGNS = (("Left", "左揃え", "選んだものの、左の端に揃えます"), ("Center", "左右中央", "選んだものの、左右の中央に揃えます"), ("Right", "右揃え", "選んだものの、右の端に揃えます"),
          ("Top", "上揃え", "選んだものの、上の端に揃えます"), ("Middle", "上下中央", "選んだものの、上下の中央に揃えます"), ("Bottom", "下揃え", "選んだものの、下の端に揃えます"))
SPREADS = (("SameWidth", "同じ幅", "最初に選んだものと、同じ幅にします"), ("SameHeight", "同じ高さ", "最初に選んだものと、同じ高さにします"),
           ("Horizontal", "左右に等間隔", "両端を動かさず、左右の間隔を等しくします"), ("Vertical", "上下に等間隔", "両端を動かさず、上下の間隔を等しくします"))


def align_buttons(desk, ids):
    """整列のボタン。1 つだけなら、親に揃える。"""
    box = QWidget(objectName="group")
    grid = QGridLayout(box)
    grid.setContentsMargins(0, 0, 0, 0)
    grid.setSpacing(3)
    many = len(ids) > 1
    for index, (mode, text, tip) in enumerate(ALIGNS + (SPREADS if many else ())):
        made = button(text, tip if many else tip.replace("選んだものの、", "親の"), lambda mode=mode: desk.align(mode))
        made.setStyleSheet("padding: 3px;")
        if mode in ("Horizontal", "Vertical") and len(ids) < 3:
            made.setEnabled(False)
        grid.addWidget(made, *((index // 3, index % 3) if index < 6 else (2 + (index - 6) // 2, (index - 6) % 2)))
    return box


class ManyPanel(QWidget):
    """複数の部品を選んだとき。"""

    def __init__(self, desk):
        super().__init__(objectName="group")
        self.desk, self.ids = desk, []
        self.column = QVBoxLayout(self)
        self.column.setContentsMargins(0, 0, 0, 0)
        self.body = QWidget()
        self.column.addWidget(self.body)

    def show_elements(self, ids):
        self.ids = ids
        old, self.body = self.body, QWidget(objectName="group")
        column = QVBoxLayout(self.body)
        column.setContentsMargins(0, 0, 0, 0)
        column.addWidget(head(f"{len(ids)} 個の部品"))
        column.addWidget(plain("、".join(ids), objectName="weak"))
        column.addWidget(align_buttons(self.desk, ids))
        found = [element for _, element in elements(self.desk.document) if element["id"] in ids]
        form = self.form = Form()

        def shared(name):
            values = {repr(element[name]) for element in found}
            return found[0][name] if len(values) == 1 else None
        if found:
            form.add("visible", "", Check("最初から表示する", bool(shared("visible")), lambda on: self.set("visible", on), "選んだすべての部品の、最初の表示を変えます"))
            form.add("enabled", "", Check("有効にする", bool(shared("enabled")), lambda on: self.set("enabled", on), "選んだすべての部品の、有効かどうかを変えます"))
            form.add("style", "スタイル", Choice(choices(self.desk.project.model, "style", "なし"), shared("style"), lambda value: self.set("style", value), "選んだすべての部品のスタイルを変えます"))
        column.addWidget(form)
        column.addWidget(line(button("複製", "選んだ部品を複製します  Ctrl+D", self.desk.duplicate), button("消す", "選んだ部品を消します  Delete", self.desk.delete)))
        column.addStretch(1)
        self.column.replaceWidget(old, self.body)
        self.body.show()
        old.hide()
        old.deleteLater()
        attach(self.body)

    def set(self, name, value):
        document = self.desk.document
        return self.desk.apply([composing.set_element(document, id, **{name: value}) for id in self.ids], "まとめて変える")


class SettingPanel(QWidget):
    """シーンの設定。フロー編集と同じ欄に、画面だけで決める項目を加える。"""

    def __init__(self, desk):
        super().__init__(objectName="group")
        self.desk, self.key, self.fields = desk, None, {}
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        self.room = QVBoxLayout()
        self.common = ScenePanel(desk, inside=True)
        column.addLayout(self.room)
        self.form = Form()
        self.room.addWidget(self.form)
        column.addWidget(self.common)

    def show_scene(self, id):
        self.common.show_scene(id)
        document, model = self.desk.document, self.desk.project.model
        key = id, document.kind, repr(composing.names(document)), repr(sorted(model.assets.data["assets"]))
        if key != self.key:
            self.key = key
            self.rebuild(document)
        for name, (widget, get) in self.fields.items():
            put(widget, get(document.data))

    def add(self, name, label, widget, get):
        self.form.add(name, label, widget)
        self.fields[name] = widget, get

    def set(self, label, merge=None, /, **values):
        return self.desk.apply([composing.set_document(self.desk.document, **values)], label, merge=merge and (None, merge))

    def rebuild(self, document):
        old, self.form = self.form, Form()
        self.fields = {}
        model, kind = self.desk.project.model, document.kind
        specs = model.schemas[kind]["properties"]
        self.form.lines.addRow(head("表示の設定"))
        for name in OWN[kind]:
            label, tip = FIELDS[name]
            widget = field(model, name, specs[name], specs[name].get("default"), lambda value, name=name: self.set(f"{FIELDS[name][0]}を変える", **{name: value}), label, tip)
            if name == "group":
                widget.setToolTip("同じ名前のレイアウトは、1 つだけを表示します。タブの切り替えに使います。空なら、ほかと一緒に表示します")
            self.add(name, "" if isinstance(widget, Check) else label, widget, lambda data, name=name: data[name])
        if kind == "Toast":
            self.build_range()
        else:
            self.build_focus(document)
        if kind == "Screen":
            self.build_bgm(model)
        self.room.replaceWidget(old, self.form)
        self.form.show()
        old.hide()
        old.deleteLater()
        attach(self.form)

    def build_range(self):
        for name, label, tip, low in (("position", "位置", "アンカーからピボットまでの距離です", -100000), ("sizeDelta", "大きさ", "トーストの幅と高さです。伸縮する軸では、範囲との差です", -100000),
                                      ("anchorMin", "左下の基準", "画面の左下を 0、右上を 1 とする、アンカーの範囲の左下です", 0), ("anchorMax", "右上の基準", "画面の左下を 0、右上を 1 とする、アンカーの範囲の右上です", 0),
                                      ("pivot", "ピボット", "トーストの左下を 0、右上を 1 とする中心です", -100)):
            unit = low == 0
            widget = Several(("X", "Y"), [0, 0], lambda values, name=name: self.set_range(name, values), low, 1 if unit else -low, 0.5 if low > -1000 else 1, tip)
            self.add(name, label, widget, lambda data, name=name: data["rect"][name])

    def build_focus(self, document):
        found = [(None, "最も上の部品"), *((element["id"], element["id"]) for _, element in elements(document) if element["type"] in focusing.OPERABLE | {"Component"})]
        self.add("initial", "最初のカーソル", Choice(found, None, lambda value: self.set("最初のカーソルを変える", focus=dict(initial=value)), "表示したときに、カーソルを置く部品です"),
                 lambda data: data["focus"]["initial"])
        self.add("wrap", "", Check("端で反対側へ移る", False, lambda on: self.set("カーソルの設定を変える", focus=dict(wrap=on)), "移る先がないときに、反対の端の部品へ移ります"), lambda data: data["focus"]["wrap"])
        self.add("remember", "", Check("前の位置を覚える", False, lambda on: self.set("カーソルの設定を変える", focus=dict(remember=on)), "次に表示したときに、前のカーソルの位置に戻します"), lambda data: data["focus"]["remember"])

    def build_bgm(self, model):
        self.form.lines.addRow(head("BGM"))
        songs = [(None, "選んでいません"), *choices(model, "asset:Bgm")]
        self.add("mode", "切り替え", Choice(list(VALUES["mode"].items()), "Keep", self.set_mode, "このスクリーンに移ったときの、BGM の扱いです"), lambda data: data["bgm"]["mode"])
        self.add("asset", "曲", Choice(songs, None, self.set_song, "再生する BGM の素材です"), lambda data: data["bgm"]["asset"])
        self.add("fade", "フェード", Real(0, 600, 0, lambda value: self.set("BGM を変える", "fade", bgm=dict(fade=value)), 0.1, "前の曲を消しながら、次の曲を始める時間です", " 秒"), lambda data: data["bgm"]["fade"])
        self.add("volume", "音量", Real(0, 1, 1, lambda value: self.set("BGM を変える", "volume", bgm=dict(volume=value)), 0.05, "0 から 1 までの音量です"), lambda data: data["bgm"]["volume"])
        self.add("restart", "", Check("最初から再生し直す", False, lambda on: self.set("BGM を変える", bgm=dict(restart=on)), "同じ曲を再生中でも、最初から再生します"), lambda data: data["bgm"]["restart"])


    def set_mode(self, mode):
        """再生するには曲が要るので、選んでいなければ、ここで選ぶ。"""
        song = self.desk.document.data["bgm"]["asset"]
        if mode == "Play" and song is None:
            songs = choices(self.desk.project.model, "asset:Bgm")
            if not songs:
                self.desk.tell("BGM の素材がありません。先に、素材を取り込んでください。")
                return False
            index = 0 if len(songs) == 1 else self.desk.pick("再生する BGM", [label for _, label in songs])
            if index is None:
                return False
            return self.set("BGM を変える", bgm=dict(mode=mode, asset=songs[index][0]))
        return self.set("BGM を変える", bgm=dict(mode=mode))

    def set_song(self, song):
        return self.set("BGM を変える", bgm=dict(asset=song, mode="Play") if song else dict(asset=None, mode="Keep"))

    def set_range(self, name, values):
        """トーストの範囲。左下の基準が右上を追い越したら、もう一方も合わせる。"""
        rect, more = self.desk.document.data["rect"], {name: values}
        if name == "anchorMin":
            more["anchorMax"] = [max(a, b) for a, b in zip(values, rect["anchorMax"])]
        elif name == "anchorMax":
            more["anchorMin"] = [min(a, b) for a, b in zip(rect["anchorMin"], values)]
        return self.set("トーストの範囲を変える", name, rect=more)


class ComponentPanel(QWidget):
    """再利用する部品の設定と、公開する項目と操作。"""

    def __init__(self, desk):
        super().__init__(objectName="group")
        self.desk, self.key, self.picked = desk, None, None
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        self.title = head("")
        column.addWidget(self.title)
        self.form = Form()
        self.form.add("name", "表示名", Line("", lambda value: self.set("表示名を変える", name=value), "一覧に示す名前です。日本語を使えます"))
        self.form.add("memo", "説明", Memo("", lambda value: self.set("説明を変える", memo=value), "使う目的を、AI に伝えます"))
        self.form.add("locked", "", Check("ロックする", False, self.desk.lock_document, "ロックすると、画面からも AI からも、変更と削除ができなくなります"))
        column.addWidget(self.form)
        column.addWidget(line(button("ID を変える", "ID を変え、使っている箇所もすべて直します", lambda: self.desk.rename_component(self.desk.document.id)),
                              button("複製", "同じ内容の、新しい部品を作ります", lambda: self.desk.duplicate_component(self.desk.document.id)),
                              button("消す", "この部品を消します。使われていると、消せません", lambda: self.desk.delete_component(self.desk.document.id))))
        column.addWidget(head("公開する項目と操作"))
        column.addWidget(plain("置いた側から変えられる項目と、受け取れる操作です。公開していないものは、置いた側で変えられません。", objectName="weak"))
        self.list = QListWidget(toolTip="押すと、下で内容を変えられます")
        self.list.setFixedHeight(130)
        self.list.currentItemChanged.connect(lambda *_: self.pick())
        column.addWidget(self.list)
        self.add_button = QPushButton("公開する", toolTip="部品の項目か操作を選んで、公開します")
        self.menu = QMenu(self)
        self.menu.aboutToShow.connect(self.fill_menu)
        self.add_button.setMenu(self.menu)
        column.addWidget(line(self.add_button, button("公開をやめる", "選んだものの公開をやめます。使っている箇所があると、エラーになります", self.remove)))
        self.room = QVBoxLayout()
        self.detail = Form()
        self.room.addWidget(self.detail)
        column.addLayout(self.room)
        column.addStretch(1)

    def set(self, label, /, **values):
        return self.desk.apply([composing.set_document(self.desk.document, **values)], label)

    def show_component(self, document):
        self.title.setText(f"再利用する部品　{document.id}")
        self.form.load({name: document.data[name] for name in ("name", "memo", "locked")})
        self.list.blockSignals(True)
        self.list.clear()
        for group, word in (("properties", "項目"), ("events", "操作")):
            for name, item in document.data[group].items():
                detail = item["path"] if group == "properties" else graph.EVENTS.get(item["event"], item["event"])
                row = QListWidgetItem(f"{word}　{name}　←　{item['element']} の {detail}")
                row.setData(ROLE, (group, name))
                self.list.addItem(row)
                if (group, name) == self.picked:
                    self.list.setCurrentItem(row)
        self.list.blockSignals(False)
        self.pick()

    def fill_menu(self):
        self.menu.clear()
        document, model = self.desk.document, self.desk.project.model
        taken = {(item["element"], item["path"]) for item in document.data["properties"].values()}
        taken |= {(item["element"], item["event"]) for item in document.data["events"].values()}
        for _, element in elements(document):
            menu = self.menu.addMenu(element["id"])
            for path, kind in composing.paths_of(model, element):
                entry = menu.addAction(f"項目　{path}")
                entry.setEnabled((element["id"], path) not in taken)
                entry.setToolTip("この部品を置いた側から、値を変えられるようにします" if entry.isEnabled() else "すでに公開しています")
                entry.triggered.connect(lambda _, element=element["id"], path=path, kind=kind: self.publish("properties", element, path, kind))
            for event in composing.events_of(model, element):
                if event != "Focused":
                    entry = menu.addAction(f"操作　{graph.EVENTS.get(event, event)}")
                    entry.setEnabled((element["id"], event) not in taken)
                    entry.setToolTip("この部品を置いた側で、動作を決められるようにします" if entry.isEnabled() else "すでに公開しています")
                    entry.triggered.connect(lambda _, element=element["id"], event=event: self.publish("events", element, event))
            attach(menu)

    def publish(self, group, element, path, kind=None):
        document = self.desk.document
        base = element[:1].lower() + element[1:] if group == "properties" else f"{element}_{path}"
        used = {name.casefold() for name in (*document.data["properties"], *document.data["events"])}
        name = composing.numbered(base[:60], used)
        value = dict(element=element, path=path, valueType=kind) if group == "properties" else dict(element=element, event=path)
        self.picked = group, name
        return self.set(f"{name} を公開する", **{group: {name: value}})

    def remove(self):
        if self.picked:
            group, name = self.picked
            self.set(f"{name} の公開をやめる", **{group: {name: None}})

    def pick(self):
        """選んだものの内容。"""
        row = self.list.currentItem()
        self.picked = tuple(row.data(ROLE)) if row else None
        old, self.detail = self.detail, Form()
        if self.picked:
            group, name = self.picked
            item = self.desk.document.data[group][name]
            self.detail.add("id", "名前", Line(name, self.rename, "置いた側で使う名前です。変えると、使っている箇所もすべて直します", most=64))
            if group == "properties":
                kinds = [(kind, label) for kind, label in VALUES["valueType"].items() if kind != "List"]
                self.detail.add("valueType", "型", Choice(kinds, item["valueType"], lambda value: self.change(valueType=value), "渡す値の型です"))
                self.detail.add("format", "書式", Line(item["format"], lambda value: self.change(format=value), "{value} が、渡した値に置き換わります（例: {value} G）", most=200))
        self.room.replaceWidget(old, self.detail)
        self.detail.show()
        old.hide()
        old.deleteLater()
        attach(self.detail)

    def change(self, **values):
        group, name = self.picked
        return self.set(f"{name} の公開の内容を変える", **{group: {name: values}})

    def rename(self, to):
        group, name = self.picked
        document = self.desk.document
        if reason := self.desk.id_problem(to, [other for other in document.data[group] if other != name], "公開する名前"):
            self.desk.tell(reason)
            return False
        before, self.picked = self.picked, (group, to)
        if self.desk.apply(composing.rename_published(self.desk.project, document, group, name, to), "公開する名前を変える"):
            return True
        self.picked = before
        return False
