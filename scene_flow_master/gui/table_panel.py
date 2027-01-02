"""部品がテーブルから読む内容の設定。documents/05-GuiSpecification.md 第 3.3 節。ElementPanel の一部として使う。"""

import copy

from PySide6.QtWidgets import QLabel, QMenu, QPushButton

from ..application import tabling
from ..core.dataset import BOUND, LISTS, tabled
from ..core.problem import Problem
from .data_fields import ColumnField, ValueField, column_menu, compare, referred, small, spread
from .fields import Check, Choice, Line
from .scene_names import VALUES
from .tips import attach
from .widgets import plain

SOURCES = [("Runtime", "プログラムが渡す"), ("Table", "テーブルから読む")]
WAYS = [("value", "1 つの列"), ("format", "文に入れる")]
WHEN = [(None, "いつも選べる"), ("all", "すべて満たすと選べる"), ("any", "どれか満たすと選べる")]
ORDERS = [(False, "小さい順"), (True, "大きい順")]
# 見本として名前を示す行の数
SHOWN = 4


class TablePanel:
    """element、model、desk、add、note、set は、ElementPanel のものを使う。"""

    def table_key(self, element):
        """欄を作り直すかを決めるもの。条件の数や型が変わると、選べるものも変わる。"""
        data = element["data"]
        return tabled(element) and repr((data, element.get("bind"), element.get("selection"), element.get("itemEnabledWhen"), id(self.model.tables), self.model.project.data["selections"]))

    def build_source(self, element):
        """値の出どころを選ぶ欄。"""
        self.add("data.source", "内容", Choice(SOURCES, "Runtime", self.switch_source, "プログラムが実行中に渡すか、TableMaster のテーブルから読むかを選びます"),
                 lambda element: "Table" if tabled(element) else "Runtime")

    def switch_source(self, source):
        element, kind = self.element, self.element["type"]
        if source == "Runtime":
            new = dict(key=self.id, valueType=self.first_type(kind))
            return self.set("プログラムが渡す内容にする", data=tabling.swapped(element["data"], new), **(tabling.unbound() if kind in LISTS else {}))
        fits = tabling.usable(element)
        names = [name for name, _ in tabling.table_choices(self.model, fits)]
        if not names:
            self.desk.tell("この部品で示せるテーブルがありません。「共通設定」の「実データ」で、TableMaster の出力のフォルダを決めてください。"
                           if not tabling.found(self.model) else "この部品で示せる列のあるテーブルがありません。")
            return False
        # 選んだものの定義があるテーブルを、先に使う
        used = [item["table"] for item in self.model.project.data["selections"].values()]
        return self.use_table(next((name for name in used if name in names), names[0]), "テーブルから読む内容にする")

    def use_table(self, name, label="読むテーブルを変える"):
        element = self.element
        values = tabling.made(self.model, element, name, self.document.id)
        values = {key: tabling.swapped(element[key], value) for key, value in values.items()}
        if element["type"] in LISTS and element["sampleItems"]:
            values["sampleItems"] = None
        if element["type"] == "TabView" and element["indexKey"]:
            values["indexKey"] = None
        return self.set(label, **values)

    @property
    def table(self):
        return tabling.found(self.model).get(self.element["data"]["from"]["table"])

    def set_from(self, label, **values):
        """data.from の項目を変える。空の配列は、書かないものとする。"""
        now = self.element["data"]["from"]
        return self.set(label, data={"from": {name: tabling.swapped(now.get(name), value) if value != [] else None for name, value in values.items()}})

    def build_table(self, element):
        lines = self.section.form.lines
        self.add("data.from.table", "テーブル", Choice(tabling.table_choices(self.model, tabling.usable(element)), None, self.use_table, "内容を読む、TableMaster のテーブルです"),
                 lambda element: element["data"]["from"]["table"])
        if self.table is None:
            self.note("テーブルを読めません。「共通設定」の「実データ」を確かめてください。")
            return
        if element["type"] in LISTS:
            self.build_bind(element)
            self.build_filters(element)
            self.build_orders(element)
            self.build_chosen(element)
            self.build_enabled(element)
        else:
            self.build_row(element)
        self.summary = plain(objectName="weak")
        lines.addRow(self.summary)
        self.loaders.append(lambda element: self.summary.setText(self.summarize(element)))

    # ---- 1 行の表示

    def build_row(self, element):
        table, data = self.table, element["data"]
        if table.primary:
            key = data["from"].get("key")
            self.add("data.from.key", "行", ValueField(self.model, key, lambda value: self.set_from("示す行を変える", key=value), "どの行を示すかです。選んだものにすると、選ぶたびに変わります",
                                                       tabling.kind_of(self.model, table, table.primary[0]), rows=table, key=True), lambda element: element["data"]["from"].get("key"))
        if tabling.spoken(element):
            self.add("data.way", "示し方", Choice(WAYS, "value", self.switch_way, "1 つの列の値をそのまま示すか、文の中に入れて示すかです"), lambda element: "format" if "format" in element["data"] else "value")
        if "format" not in data:
            kinds = tabling.allowed(element)
            self.add("data.value", "示す列", ColumnField(self.model, table, data["value"], lambda name: self.set("示す列を変える", data=dict(value=name)), "この列の値を示します", lambda kind: kind in kinds),
                     lambda element: element["data"]["value"])
            return
        text = self.add("data.format", "文", Line("", self.set_format, "{列の名前} に、その列の値が入ります。列は、下のボタンで入れられます", most=1000), lambda element: element["data"]["format"])
        insert = QPushButton("列を入れる", toolTip="選んだ列を、文のカーソルの位置に入れます")
        menu = QMenu(insert)

        def put(name):
            at, words = text.cursorPosition(), text.text()
            self.set_format(f"{words[:at]}{{{name}}}{words[at:]}")

        def fill():
            menu.clear()
            column_menu(menu, self.model, table, lambda kind: kind != "Boolean", put)
            attach(menu)
        menu.aboutToShow.connect(fill)
        insert.setMenu(menu)
        self.fields["data.insert"] = insert
        self.section.form.lines.addRow("", insert)

    def switch_way(self, way):
        element, table = self.element, self.table
        if way == "format":
            return self.set("示し方を変える", data=dict(value=None, format=f"{{{element['data']['value']}}}"))
        name = next((name for name in (part.partition("}")[0] for part in element["data"]["format"].split("{")[1:]) if tabling.kind_of(self.model, table, name) in tabling.allowed(element)), None)
        name = name or tabling.first_column(table, tabling.allowed(element))
        return self.set("示し方を変える", data=dict(format=None, value=name))

    def set_format(self, text):
        if reason := tabling.wrong_format(self.model, self.element, self.table, text):
            self.desk.tell(reason)
            return False
        return self.set("文を変える", data=dict(format=text))

    # ---- 一覧

    def build_bind(self, element):
        """公開した項目か、タブの文と、列の対応。"""
        self.section.form.lines.addRow(QLabel("項目に入れる列"))
        prefab = self.prefab_of(element)
        properties = {"text": "Text"} if element["type"] == "TabView" else {name: item["valueType"] for name, item in prefab.data["properties"].items()} if prefab else {}
        for name, kind in properties.items():
            self.add(f"bind.{name}", "文" if element["type"] == "TabView" else name, ColumnField(
                self.model, self.table, None, lambda column, name=name: self.set("項目に入れる列を変える", bind={name: column}), f"項目に入れる列です（{VALUES['valueType'][kind]}）", lambda found, kind=kind: found in BOUND[kind], "入れない"),
                lambda element, name=name: element["bind"].get(name))
        if not properties:
            self.note("プレハブが公開している項目がありません。「プレハブ編集」で、変えたい項目を公開してください。")

    def rows_of(self, element, name):
        return copy.deepcopy(element["data"]["from"].get(name, []))

    def change_row(self, name, index, label, **values):
        """絞り込みか並べ替えの 1 つを変える。"""
        items = self.rows_of(self.element, name)
        item = items[index] = items[index] | values
        if name == "where":
            tabling.matched(self.model, item, self.table)
            if item.get("whenNone") == "Empty" or "const" in item["value"]:
                item.pop("whenNone", None)
        elif not item.get("descending"):
            item.pop("descending", None)
        return self.set_from(label, **{name: items})

    def drop_row(self, name, index, label):
        items = self.rows_of(self.element, name)
        del items[index]
        return self.set_from(label, **{name: items})

    def more(self, name, text, tip, action):
        made = self.fields[name] = QPushButton(text, toolTip=tip)
        made.clicked.connect(lambda: action())
        self.section.form.lines.addRow(made)

    def inline(self, **fields):
        """行の中の欄。見出しは付けない。"""
        for name, (widget, get) in fields.items():
            self.fields[name] = widget
            self.loaders.append(lambda element, widget=widget, get=get: widget.load(get(element)))

    def build_filters(self, element):
        lines, table, model = self.section.form.lines, self.table, self.model
        lines.addRow(QLabel("絞り込み（すべて満たす行だけを並べる）"))
        for index, item in enumerate(element["data"]["from"].get("where", ())):
            kind = tabling.kind_of(model, table, item["column"])

            def change(index=index, **values):
                return self.change_row("where", index, "絞り込みを変える", **values)
            column = ColumnField(model, table, item["column"], lambda name, change=change: change(column=name), "調べる列です")
            sign = compare(item["is"], lambda name, change=change: change(**{"is": name}), kind)
            value = ValueField(model, item["value"], lambda spec, change=change: change(value=spec), "比べる値です", kind, rows=referred(model, table, item["column"]))
            lines.addRow(spread((column, 4), (sign, 0), (value, 5), (small("×", "この絞り込みを削除します", lambda index=index: self.drop_row("where", index, "絞り込みを削除する")), 0)))
            spot = f"where.{index}"
            self.inline(**{f"{spot}.column": (column, lambda element, index=index: element["data"]["from"]["where"][index]["column"]), f"{spot}.is": (sign, lambda element, index=index: element["data"]["from"]["where"][index]["is"]),
                         f"{spot}.value": (value, lambda element, index=index: element["data"]["from"]["where"][index]["value"])})
            if "const" not in item["value"]:
                every = Check("値がないときは、絞り込まない", False, lambda on, change=change: change(whenNone="All" if on else "Empty"), "外すと、何も選んでいないときなどに、1 行も並べません")
                lines.addRow(every)
                self.inline(**{f"{spot}.whenNone": (every, lambda element, index=index: element["data"]["from"]["where"][index].get("whenNone") == "All")})
        self.more("where.add", "絞り込みを追加", "並べる行を絞り込む条件を、1 つ追加します",
                  lambda: self.set_from("絞り込みを追加する", where=[*self.rows_of(self.element, "where"), tabling.first_filter(self.model, self.table)]))

    def build_orders(self, element):
        lines, table = self.section.form.lines, self.table
        lines.addRow(QLabel("並べ替え（上にあるものを優先する）"))
        items = element["data"]["from"].get("orderBy", ())
        for index in range(len(items)):
            def change(index=index, **values):
                return self.change_row("orderBy", index, "並べ替えを変える", **values)
            column = ColumnField(self.model, table, items[index]["column"], lambda name, change=change: change(column=name), "この列の値の順に並べます")
            way = Choice(ORDERS, False, lambda on, change=change: change(descending=on), "文は、文字コードの順です。値のない行は、最も小さいものとします")
            lines.addRow(spread((column, 4), (way, 3), (small("↑", "この並べ替えを、1 つ前にします", lambda index=index: self.raise_order(index), index > 0), 0),
                                (small("×", "この並べ替えを削除します", lambda index=index: self.drop_row("orderBy", index, "並べ替えを削除する")), 0)))
            self.inline(**{f"orderBy.{index}.column": (column, lambda element, index=index: element["data"]["from"]["orderBy"][index]["column"]),
                         f"orderBy.{index}.descending": (way, lambda element, index=index: element["data"]["from"]["orderBy"][index].get("descending", False))})
        if not items:
            self.note("指定がなければ、テーブルのキーの順に並べます。")

        def add():
            used = {item["column"] for item in self.rows_of(self.element, "orderBy")}
            name = next((name for name, item in table.columns.items() if not item["length"] and name not in used and name not in table.primary), next(iter(table.columns)))
            return self.set_from("並べ替えを追加する", orderBy=[*self.rows_of(self.element, "orderBy"), dict(column=name)])
        self.more("orderBy.add", "並べ替えを追加", "並べる順を決める列を、1 つ追加します", add)

    def raise_order(self, index):
        items = self.rows_of(self.element, "orderBy")
        items.insert(index - 1, items.pop(index))
        return self.set_from("並べ替えの順を変える", orderBy=items)

    def build_chosen(self, element):
        """この一覧で選ぶ行を、ほかの部品に伝える名前。"""
        table = self.table
        if not tabling.keyed(table):
            return
        names = [(name, name) for name, item in self.model.project.data["selections"].items() if item["table"] == table.name]
        self.add("selection", "選んだもの", Choice([(None, "名前を付けない"), *names], None, lambda name: self.set("選んだものの名前を変える", selection=name),
                                               "選んだ行に付ける名前です。同じ名前を、ほかの部品の「行」や「絞り込み」で使えます"), lambda element: element["selection"])
        self.more("selection.add", "新しい選んだものを作る…", "このテーブルの行を指す、新しい名前を定義して、この一覧で使います", self.define_selection)

    def define_selection(self):
        from .data_settings import SelectionDialog
        from ..application import composing
        name = self.table.name
        dialog = SelectionDialog(self, self.model, name)
        if self.desk.run(dialog):
            self.apply([dict(op="SetProject", values=dict(selections={dialog.result_name: dict(table=name)})), composing.set_element(self.document, self.id, selection=dialog.result_name)],
                       f"選んだもの {dialog.result_name} を追加する")

    def build_enabled(self, element):
        lines, table, model = self.section.form.lines, self.table, self.model
        when = element["itemEnabledWhen"]
        group = next(iter(when)) if when else None
        self.add("when", "選べる条件", Choice(WHEN, None, self.switch_when, "満たさない項目は、無効の見た目にし、決定できなくします"), lambda element: next(iter(element["itemEnabledWhen"])) if element["itemEnabledWhen"] else None)
        for index, item in enumerate(when[group] if when else ()):
            def change(side, value, index=index):
                return self.change_test(index, side, value)
            left = ValueField(model, item["left"], lambda value, change=change: change("left", value), "比べる値です", row=table)
            kind = tabling.value_kind(model, item["left"], table)
            sign = compare(item["is"], lambda name, change=change: change("is", name), kind)
            right = ValueField(model, item["right"], lambda value, change=change: change("right", value), "比べる相手の値です", kind, row=table)
            lines.addRow(spread((left, 5), (sign, 0), (right, 5), (small("×", "この条件を削除します", lambda index=index: self.drop_test(index)), 0)))
            self.inline(**{f"when.{index}.{side}": (widget, lambda element, side=side, index=index, group=group: element["itemEnabledWhen"][group][index][side])
                         for side, widget in (("left", left), ("is", sign), ("right", right))})
        if when:
            self.more("when.add", "条件を追加", "項目を選べるようにする条件を、1 つ追加します", lambda: self.set_tests(group, [*self.tests(), tabling.first_test(self.model, self.table)], "条件を追加する"))

    def tests(self):
        when = self.element["itemEnabledWhen"]
        return copy.deepcopy(next(iter(when.values()))) if when else []

    def set_tests(self, group, items, label):
        return self.set(label, itemEnabledWhen=tabling.swapped(self.element["itemEnabledWhen"], {group: items}) if group and items else None)

    def switch_when(self, group):
        return self.set_tests(group, self.tests() or [tabling.first_test(self.model, self.table)], "選べる条件を変える")

    def change_test(self, index, side, value):
        items = self.tests()
        items[index][side] = value
        tabling.matched(self.model, items[index], self.table, "left", "right")
        return self.set_tests(next(iter(self.element["itemEnabledWhen"])), items, "条件を変える")

    def drop_test(self, index):
        items = self.tests()
        del items[index]
        return self.set_tests(next(iter(self.element["itemEnabledWhen"])), items, "条件を削除する")

    # ---- 結果

    def summarize(self, element):
        """今の内容で示す行。"""
        easel = self.desk.canvas.easel
        if easel is None:
            return ""
        try:
            source = easel.source
            if element["type"] not in LISTS:
                row, table = source.row(element)
                return f"今の行: {tabling.row_word(table, row[table.primary[0]]) if table.primary else 'あります'}" if row else "今は、示す行がありません。"
            rows, able = source.rows(element), source.enabled(element)
            names = [tabling.title(rows.table, rows.table.rows[index]) or str(rows.table.key(index)) for index in rows.indexes[:SHOWN]]
            off = able.count(False)
            return f"{len(rows.table.rows)} 行のうち {len(rows.indexes)} 行を並べます" + (f"（選べない項目 {off}）" if off else "") + (f"\n{'、'.join(names)}{'…' if len(rows.indexes) > SHOWN else ''}" if names else "")
        except Problem as exc:
            return f"示せません。{exc.message}"
