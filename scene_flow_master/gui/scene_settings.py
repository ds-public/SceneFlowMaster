"""何も選んでいないときの右側。シーンの設定と、プレハブの公開。複数を選んだときの欄も置く。"""

import copy

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QListWidget, QListWidgetItem, QMenu, QPushButton, QVBoxLayout, QWidget

from ..application import composing, stating
from ..core import focusing, graph, guiding
from ..core.model import elements
from .element_panel import Table, shift
from .fields import Caption, Check, Choice, Form, Line, Memo, Real, head
from .flow_inspector import ScenePanel, button, line
from .guide_view import SOURCES, inputs
from .part_icons import part_icon
from .scene_list import kind_icon
from .scene_names import FIELDS, VALUES
from .schema_fields import choices, field, put
from .tips import attach
from .widgets import LABELS, plain

ROLE = Qt.ItemDataRole.UserRole
OWN = dict(Screen=("background",), Layout=("order", "group", "focusable", "blocksInput"), Dialog=("backdrop", "closeOnBackdrop"))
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
        made.setStyleSheet("padding: 0 3px;")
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
        self.caption = Caption()
        self.caption.show_words(None, f"{len(ids)} 個の部品のプロパティ")
        column.addWidget(self.caption)
        column.addWidget(plain("、".join(ids), objectName="weak"))
        marking = self.desk.marking
        if not marking or self.desk.named:
            column.addWidget(align_buttons(self.desk, ids))
        found = [element for _, element in elements(self.desk.document) if element["id"] in ids]
        form = self.form = Form()

        def shared(name):
            values = {repr(element[name]) for element in found}
            return found[0][name] if len(values) == 1 else None
        if found and not marking:
            form.add("visible", "", Check("最初から表示する", bool(shared("visible")), lambda on: self.set("visible", on), "選んだすべての部品の、最初の表示を変えます"))
            form.add("enabled", "", Check("有効にする", bool(shared("enabled")), lambda on: self.set("enabled", on), "選んだすべての部品の、有効かどうかを変えます"))
            form.add("style", "スタイル", Choice(choices(self.desk.project.model, "style", "なし"), shared("style"), lambda value: self.set("style", value), "選んだすべての部品のスタイルを変えます"))
        if found and marking:
            shows = self.desk.shows
            kinds = {shows[id][0] for id in ids}
            form.add("show", self.desk.show_label, Choice([(None, "指定しない"), *stating.SHOWS.items()], next(iter(kinds)) if len(kinds) == 1 else None,
                                                          lambda value: self.desk.set_shows(ids, value), "選んだすべての部品の、ここでの表示を変えます"))
        column.addWidget(form)
        if not marking:
            column.addWidget(line(button("複製", "選んだ部品を複製します  Ctrl+D", self.desk.duplicate), button("削除", "選んだ部品を削除します  Delete", self.desk.delete)))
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

    GUIDE_WORDS = [(False, "自動"), (True, "このシーンで決める")], \
        "「自動」では、決定と、使えるときだけキャンセルを示します。共通のガイドを使うかと、見た目は、「共通設定」で決めます"

    def __init__(self, desk):
        super().__init__(objectName="group")
        self.desk, self.key, self.fields = desk, None, {}
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        self.room = QVBoxLayout()
        self.common = ScenePanel(desk, inside=True)
        self.caption = Caption()
        column.addWidget(self.caption)
        column.addLayout(self.room)
        self.form = Form()
        self.room.addWidget(self.form)
        column.addWidget(self.common)

    def show_scene(self, id):
        self.common.show_scene(id)
        document, model = self.desk.document, self.desk.project.model
        self.caption.show_words(kind_icon(document.kind), f"{LABELS[document.kind]}のプロパティ")
        key = id, document.kind, repr(composing.names(document)), repr(sorted(model.assets.data["assets"])), repr(inputs(model.project.data)), repr(document.data["guides"] is None)
        if key != self.key:
            self.key = key
            self.rebuild(document)
        self.load()

    @property
    def source(self):
        """編集する内容。"""
        return self.desk.document.data

    def load(self):
        for widget, get in self.fields.values():
            put(widget, get(self.source))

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
        self.build_focus(document)
        self.build_guides(document)
        if kind == "Screen":
            self.build_bgm(model)
        self.room.replaceWidget(old, self.form)
        self.form.show()
        old.hide()
        old.deleteLater()
        attach(self.form)

    def build_focus(self, document):
        found = [(None, "最も上の部品"), *((element["id"], element["id"]) for _, element in elements(document) if element["type"] in focusing.OPERABLE | {"Prefab"})]
        self.add("initial", "最初のカーソル", Choice(found, None, lambda value: self.set("最初のカーソルを変える", focus=dict(initial=value)), "表示したときに、カーソルを置く部品です"),
                 lambda data: data["focus"]["initial"])
        buttons = [(None, "なし"), *((element["id"], element["id"]) for _, element in elements(document) if element["type"] in ("Button", "Prefab"))]
        self.add("cancelElement", "キャンセルのボタン", Choice(buttons, None, lambda value: self.set("キャンセルのボタンを変える", cancelElement=value),
                 "キャンセルの入力と、マウスの右ボタンで使うボタンです。マウスではすぐに実行し、キーボードとゲームパッドでは、カーソルを移してから、もう一度の入力で実行します"),
                 lambda data: data["cancelElement"])
        self.add("wrap", "", Check("端で反対側へ移る", True, lambda on: self.set("カーソルの設定を変える", focus=dict(wrap=on)), "移る先がないときに、反対の端の部品へ移ります"), lambda data: data["focus"]["wrap"])
        self.add("remember", "", Check("前の位置を覚える", False, lambda on: self.set("カーソルの設定を変える", focus=dict(remember=on)), "次に表示したときに、前のカーソルの位置に戻します"), lambda data: data["focus"]["remember"])

    # ---- 共通のガイド

    def build_guides(self, document):
        """画面の隅に示す、共通のガイドの内容。"""
        self.form.lines.addRow(head("共通のガイド"))
        options, tip = self.GUIDE_WORDS
        self.add("guides", "内容", Choice(options, False, self.own_guides, tip), lambda data: data["guides"] is not None)
        if self.source["guides"] is None:
            return
        project = self.desk.project.model.project.data
        self.uses = [(f"Input:{id}", name) for id, name in inputs(project)] + [(name, label) for name, label in SOURCES.items()]
        table = Table(["操作", "文"], self.guide_changed, "操作と、その横に示す文です。文を空にすると、入力の名前を示します。1 つもなければ、このシーンではガイドを隠します", 130)
        self.form.lines.addRow(table)
        self.form.lines.addRow(line(button("追加", "示す操作を、最後に追加します", self.add_guide), button("削除", "選んだ操作を、ガイドから外します", self.remove_guide),
                                    button("上へ", "選んだ操作を、1 つ前にします", lambda: self.shift_guides(-1)), button("下へ", "選んだ操作を、1 つ後にします", lambda: self.shift_guides(1))))
        self.guide_table = table
        self.fields["guideTable"] = table, lambda data: [((self.uses, self.use_of(item)), item["text"] or "") for item in data["guides"]]

    @staticmethod
    def use_of(item):
        return f"Input:{item['input']}" if item["source"] == "Input" else item["source"]

    @property
    def guides(self):
        return copy.deepcopy(self.source["guides"])

    def own_guides(self, own):
        found = guiding.listed([self.desk.shown]) if own else None
        return self.set("共通のガイドの内容を変える", guides=found)

    def guide_changed(self, row, column, value):
        items = self.guides
        if column == 0:
            source, _, name = value.partition(":")
            items[row] |= dict(source=source) | (dict(input=name) if name else {})
        else:
            items[row]["text"] = value or None
        return self.set("共通のガイドの内容を変える", guides=items)

    def add_guide(self):
        items = self.guides
        used = [self.use_of(item) for item in items]
        source, _, name = next((use for use, _ in self.uses if use not in used), self.uses[0][0]).partition(":")
        if self.set("共通のガイドに追加する", guides=[*items, dict(source=source, input=name or "Submit", text=None)]):
            self.guide_table.setCurrentCell(len(items), 0)

    def remove_guide(self):
        items, row = self.guides, self.guide_table.currentRow()
        if 0 <= row < len(items):
            del items[row]
            self.set("共通のガイドから削除する", guides=items)

    def shift_guides(self, step):
        row = self.guide_table.currentRow()
        if (items := shift(self.guides, row, step)) and self.set("共通のガイドの順を変える", guides=items):
            self.guide_table.setCurrentCell(row + step, 0)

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


class PrefabPanel(QWidget):
    """プレハブの設定と、公開する項目と操作。"""

    def __init__(self, desk):
        super().__init__(objectName="group")
        self.desk, self.key, self.picked = desk, None, None
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        self.caption = Caption()
        column.addWidget(self.caption)
        self.title = head("")
        column.addWidget(self.title)
        self.form = Form()
        self.form.add("name", "名前", Line("", lambda value: self.set("名前を変える", name=value), "一覧に示す名前です。日本語を使えます"))
        self.form.add("memo", "説明", Memo("", lambda value: self.set("説明を変える", memo=value), "使う目的を、AI に伝えます"))
        self.form.add("locked", "", Check("ロックする", False, self.desk.lock_document, "ロックすると、画面からも AI からも、変更と削除ができなくなります"))
        column.addWidget(self.form)
        column.addWidget(line(button("ID を変える", "ID を変え、使っている箇所もすべて直します", lambda: self.desk.rename_prefab(self.desk.document.id)),
                              button("複製", "同じ内容の、新しいプレハブを作ります", lambda: self.desk.duplicate_prefab(self.desk.document.id)),
                              button("削除", "このプレハブを削除します。使われていると、削除できません", lambda: self.desk.delete_prefab(self.desk.document.id))))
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

    def show_prefab(self, document):
        self.caption.show_words(part_icon("Prefab"), "プレハブのプロパティ")
        self.title.setText(f"プレハブ　{document.id}")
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
                entry.setToolTip("このプレハブを置いた側から、値を変えられるようにします" if entry.isEnabled() else "すでに公開しています")
                entry.triggered.connect(lambda _, element=element["id"], path=path, kind=kind: self.publish("properties", element, path, kind))
            for event in composing.events_of(model, element):
                if event != "Focused":
                    entry = menu.addAction(f"操作　{graph.EVENTS.get(event, event)}")
                    entry.setEnabled((element["id"], event) not in taken)
                    entry.setToolTip("このプレハブを置いた側で、動作を決められるようにします" if entry.isEnabled() else "すでに公開しています")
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
