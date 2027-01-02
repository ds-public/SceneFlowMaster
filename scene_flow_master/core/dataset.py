"""実データから、部品に示す値を作る。documents/02-Specification.md 第 4.5 節。

絞り込み、並べ替え、項目の条件、1 行の表示、選んだものを扱う。検証とプレビューは、どちらもここの同じ計算を使う。
選んだものは、名前か、名前のない一覧では (シーン, 部品の名前) をキーとし、行のキーを値とする。
"""

import copy
from dataclasses import dataclass
from decimal import Decimal
import operator
import re

from . import testing
from .model import elements
from .problem import Problem
from .tables import Tables, short
from .values import plain

LISTS = ("ListView", "TabView")
# 列の型ごとの、値の種類
CLASSES = dict(bool="Boolean", float="Number", double="Number", char="Text", string="Text")
LABELS = dict(Boolean="真偽値", Integer="整数", Number="小数", Text="文")
COMPARISONS = dict(Equal=operator.eq, NotEqual=operator.ne, Less=operator.lt, LessOrEqual=operator.le, Greater=operator.gt, GreaterOrEqual=operator.ge)
# 公開した項目の型ごとの、入れられる値の種類
BOUND = dict(Text={"Text", "Integer", "Number"}, Image={"Text"}, Boolean={"Boolean"}, Integer={"Integer"}, Number={"Integer", "Number"})
MARKS = re.compile(r"(\{\{)|(\}\})|\{([^{}]+)\}|([{}])")
# 覚えておく計算の数
KEPT = 400


class Empty:
    """値がないことを、ひな形の値に戻さずに示すもの。"""

    def __repr__(self):
        return "EMPTY"


EMPTY = Empty()


def tabled(element):
    """テーブルから読む部品か。"""
    return bool(element["data"]) and "from" in element["data"]


def slot_of(scene, key, element):
    """選んだものを覚える場所。"""
    return element["selection"] or (scene, key)


def pieces(text):
    """{列} を含む文を、文字の並びと (列,) に分ける。括弧が合わなければ ValueError とする。"""
    found, last = [], 0
    for item in MARKS.finditer(text):
        found.append(text[last:item.start()])
        last = item.end()
        if item[4]:
            raise ValueError(text)
        found.append("{" if item[1] else "}" if item[2] else (item[3],))
    return [item for item in (*found, text[last:]) if item]


def worded(value):
    """文に入れる形。"""
    if value is None:
        return ""
    if isinstance(value, float):
        value = format(Decimal(repr(value)), "f") if value - value == 0 else str(value)
        return value.removesuffix(".0")
    return str(value)


def class_of(column):
    return CLASSES.get(column["type"], "Integer")


def alike(one, two):
    """比べられるか。整数と小数は比べられる。"""
    return one == two or {one, two} == {"Integer", "Number"}


def wrong(message, path, code="VALUE_TYPE_MISMATCH", **place):
    return Problem(code, message, path=path, **place)


def filled_prefab(prefab, values):
    """公開した項目に値を入れた、根の部品。"""
    root = copy.deepcopy(prefab.data["root"])
    found = {}

    def collect(element):
        found[element["id"]] = element
        for child in element.get("children", ()):
            collect(child)
    collect(root)
    for name, value in values.items():
        item = prefab.data["properties"].get(name)
        if item is None or value is None or item["element"] not in found:
            continue
        target = found[item["element"]]
        *parents, last = item["path"].split(".")
        for part in parents:
            target = target[part]
        if value is EMPTY:
            target[last] = None if item["valueType"] == "Image" else type(target[last])()
        else:
            target[last] = item["format"].replace("{value}", str(value)) if isinstance(target[last], str) and item["valueType"] != "Image" else value
        # 置いた側の値を、部品の見本より優先する
        if item["path"] in ("text.value", "value", "image", "checked"):
            found[item["element"]]["data"] = None
    return root


@dataclass(frozen=True)
class Rows:
    """一覧に並べる行。wanted は、絞り込みに使った値。"""

    table: object
    indexes: tuple
    # 行のキーから、並びの中の番号への表
    places: dict
    wanted: tuple

    @property
    def keys(self):
        return tuple(self.places)


class Source:
    """テーブルと、選んだものと、今のステート。strict なら、読めないときに Problem とする。そうでなければ、部品をそのまま示す。

    始めの内容は、model の使う確認用データを当てはめたものとする。tables を渡すと、それをそのまま使う。
    """

    def __init__(self, model, strict=False, tables=None):
        test = model.test
        self.model, self.strict, self.tables = model, strict, tables or testing.applied(model.tables, test)
        # ランタイムが渡す値。data.key をキーとする
        self.values = test.data["values"] if test else {}
        given = test.data["selections"] if test else {}
        self.chosen, self.states, self._kept, self._listed = {}, {}, {}, {}
        for name, item in self.selections.items():
            self.chosen[name] = None
            if item["initial"] == "First" and isinstance(self.tables, Tables) and (table := self.tables.found.get(item["table"])) and table.rows:
                self.chosen[name] = table.key(0)
            if name in given and isinstance(self.tables, Tables) and (table := self.tables.found.get(item["table"])) and table.place(value := plain(given[name])) is not None:
                self.chosen[name] = value

    @property
    def selections(self):
        return self.model.project.data["selections"]

    def frozen(self):
        """今の内容のまま変わらない写し。"""
        made = copy.copy(self)
        made.chosen, made.states = dict(self.chosen), dict(self.states)
        return made

    def replace(self, tables):
        """テーブルを差し替え、差し替える前の写しを返す。"""
        before = self.frozen()
        self.tables, self._kept = tables, {}
        return before

    # ---- テーブルと列

    def table(self, name, path):
        if not isinstance(self.tables, Tables):
            if self.tables is None:
                raise Problem("TABLES_NOT_FOUND", "テーブルのフォルダが決まっていません。", file=self.model.project.file, path="tables")
            raise Problem(self.tables.code, self.tables.message, **self.tables.place)
        if name not in self.tables.found:
            raise wrong(f"テーブル {name} は存在しません。", path, "UNKNOWN_TABLE", value=name)
        return self.tables.found[name]

    def column(self, table, name, path):
        """(値を求める関数, 値の種類)。name は、. で参照先の列をたどれる。関数は、行を受け取る。"""
        *steps, last = name.split(".")
        ways, now = [], table
        for step in steps:
            item = self._defined(now, step, name, path)
            if not item.get("reference"):
                raise wrong(f"{now.name} の列 {step} は、参照ではないため、先の列をたどれません。", path, "UNKNOWN_COLUMN", value=name)
            to = item["reference"]
            now = self.table(to["table"], path)
            self._defined(now, to["column"], name, path)
            ways.append((step, now, to["column"]))
        item = self._defined(now, last, name, path)
        single = item["type"] == "float"

        def read(row):
            for step, other, column in ways:
                row = row[step] if row is None else other.row(column, row[step])
                if row is None:
                    return None
            return short(row[last]) if single else row[last]
        return read, class_of(item)

    @staticmethod
    def _defined(table, name, whole, path):
        item = table.columns.get(name)
        if item is None:
            raise wrong(f"{table.name} に、列 {name} はありません。", path, "UNKNOWN_COLUMN", value=whole)
        if item["length"]:
            raise wrong(f"{table.name} の列 {name} は配列のため、使えません。", path, value=whole)
        return item

    def selection(self, name, path):
        """選んだものの、対象のテーブル。"""
        if name not in self.selections:
            raise wrong(f"選んだもの {name} は定義されていません。", path, "UNKNOWN_ID", value=name)
        return self.keyed(self.table(self.selections[name]["table"], path), path)

    @staticmethod
    def keyed(table, path):
        """1 列だけのプライマリーキーを持つテーブル。"""
        if len(table.primary) != 1:
            raise wrong(f"{table.name} は、1 列だけのプライマリーキーを持たないため、行を指せません。", path, value=table.name)
        return table

    # ---- 値の指定

    def value(self, spec, path, table=None):
        """(行を受け取って値を返す関数, 値の種類, 行によって変わるか)。table は、調べている行のテーブル。"""
        if "const" in spec:
            value = plain(spec["const"])
            return lambda row: value, "Boolean" if isinstance(value, bool) else "Integer" if isinstance(value, int) else "Number" if isinstance(value, float) else "Text", False
        if "state" in spec:
            return lambda row: self.states.get(spec["state"]), "Text", False
        if "selection" in spec:
            name, other = spec["selection"], self.selection(spec["selection"], f"{path}.selection")
            if "column" not in spec:
                return lambda row: self.chosen.get(name), class_of(other.columns[other.primary[0]]), False
            read, kind = self.column(other, spec["column"], f"{path}.column")
            return lambda row: None if (found := other.keyed(self.chosen.get(name))) is None else read(found), kind, False
        if "table" in spec:
            other = self.table(spec["table"], f"{path}.table")
            if other.primary:
                raise wrong(f"{other.name} は、1 行だけのテーブルではないため、行を決められません。", f"{path}.table", value=other.name)
            read, kind = self.column(other, spec["column"], f"{path}.column")
            return lambda row: read(other.rows[0]) if other.rows else None, kind, False
        if table is None:
            raise wrong("ここでは、調べている行の列を使えません。", f"{path}.column", value=spec["column"])
        return *self.column(table, spec["column"], f"{path}.column"), True

    def compared(self, one, two, name, path):
        """2 つの種類を比べられることを確かめ、比べる関数を返す。"""
        if not alike(one, two):
            raise wrong(f"{LABELS[one]}と{LABELS[two]}は、比べられません。", path)
        if one == "Boolean" and name not in ("Equal", "NotEqual"):
            raise wrong("真偽値は、Equal か NotEqual で比べてください。", path, value=name)
        return COMPARISONS[name]

    # ---- 一覧

    def _once(self, key, make):
        if key not in self._kept:
            if len(self._kept) >= KEPT:
                self._kept.clear()
            self._kept[key] = make()
        return self._kept[key]

    def _filters(self, source, table):
        """絞り込みごとの (列の値を求める関数, 比べる値を求める関数, 比べる関数, 値がないときの扱い)。"""
        found = []
        for index, item in enumerate(source["where"]):
            path = f"data.from.where[{index}]"
            read, one = self.column(table, item["column"], f"{path}.column")
            wanted, two, _ = self.value(item["value"], f"{path}.value")
            found.append((read, wanted, self.compared(one, two, item["is"], path), item["whenNone"]))
        return found

    def rows(self, element):
        """絞り込みと並べ替えを終えた行。"""
        source = element["data"]["from"]
        text = repr(source)
        table, filters = self._once(("filters", text), lambda: (table := self.table(source["table"], "data.from.table"), self._filters(source, table)))
        wanted = tuple(value(None) for _, value, *_ in filters)
        return self._once(("rows", text, wanted), lambda: self._sorted(source, table, filters, wanted))

    def _sorted(self, source, table, filters, wanted):
        rows, chosen = table.rows, range(len(table.rows))
        for (read, _, compare, none), value in zip(filters, wanted):
            if value is None:
                chosen = chosen if none == "All" else ()
            else:
                chosen = [index for index in chosen if (found := read(rows[index])) is not None and compare(found, value)]
        # 後に書いたものから順に並べ、同じ値の行の順を保つ。null は、最も小さいものとする
        for number, item in reversed(list(enumerate(source["orderBy"]))):
            read, _ = self.column(table, item["column"], f"data.from.orderBy[{number}].column")
            keys = {index: (value is not None, value) for index in chosen for value in [read(rows[index])]}
            chosen = sorted(chosen, key=keys.__getitem__, reverse=item["descending"])
        return Rows(table, tuple(chosen), {table.key(index): place for place, index in enumerate(chosen)}, wanted)

    def _enabling(self, element, table):
        """(条件を満たすかを調べる関数, 行によらない値)。"""
        when = element["itemEnabledWhen"]
        if when is None:
            return lambda row: True, ()
        every, tests, fixed = "all" in when, [], []
        for index, item in enumerate(when["all" if every else "any"]):
            path = f"itemEnabledWhen.{'all' if every else 'any'}[{index}]"
            (left, one, moves), (right, two, turns) = (self.value(item[side], f"{path}.{side}", table) for side in ("left", "right"))
            tests.append((left, right, self.compared(one, two, item["is"], path)))
            fixed += [read(None) for read, varied in ((left, moves), (right, turns)) if not varied]

        def enabled(row):
            found = ((a := left(row)) is not None and (b := right(row)) is not None and compare(a, b) for left, right, compare in tests)
            return all(found) if every else any(found)
        return enabled, tuple(fixed)

    def enabled(self, element):
        """行ごとの、項目が有効か。"""
        found = self.rows(element)
        test, fixed = self._enabling(element, found.table)
        return self._once(("enabled", repr(element["data"]["from"]), repr(element["itemEnabledWhen"]), found.wanted, fixed),
                          lambda: [test(found.table.rows[index]) for index in found.indexes])

    def _bound(self, element, table):
        """公開した項目か、タブの文ごとの、行から値を作る関数。"""
        prefab = self.model.prefabs.get(element.get("itemPrefab"))
        properties = prefab.data["properties"] if prefab else {}
        found = {}
        for name, column in element["bind"].items():
            path = f"bind.{name}"
            read, kind = self.column(table, column, path)
            if element["type"] == "TabView":
                wanted = "Text"
            elif name in properties:
                wanted = properties[name]["valueType"]
            else:
                raise wrong(f"プレハブ {element['itemPrefab']} は、項目 {name} を公開していません。", path, "UNKNOWN_ID", value=name)
            if kind not in BOUND[wanted]:
                raise wrong(f"{LABELS[kind]}の列 {column} は、{wanted} の項目 {name} に入れられません。", path, value=column)
            words = wanted == "Text"
            found[name] = lambda row, read=read, words=words: EMPTY if (value := read(row)) is None else worded(value) if words else value
        return found

    def items(self, element):
        """一覧に並べる項目。見本の項目と同じ形にする。"""
        found, able = self.rows(element), self.enabled(element)

        def make():
            bound, rows = self._bound(element, found.table), found.table.rows
            made = [{name: read(rows[index]) for name, read in bound.items()} for index in found.indexes]
            kinds = ["Normal" if on else "Disabled" for on in able]
            if element["type"] == "TabView":
                return [dict(text="" if (text := values.get("text", EMPTY)) is EMPTY else text, state=state) for values, state in zip(made, kinds)]
            return [dict(values=values, state=state) for values, state in zip(made, kinds)]
        return self._once(("items", repr(element["data"]["from"]), repr(element["bind"]), element.get("itemPrefab"), found.wanted, tuple(able)), make)

    # ---- 1 行の表示

    def row(self, element):
        """(行か None, テーブル)。"""
        source = element["data"]["from"]
        table = self.table(source["table"], "data.from.table")
        if "key" not in source:
            if table.primary:
                raise wrong(f"{table.name} は、1 行だけのテーブルではないため、key が必要です。", "data.from.key")
            return (table.rows[0] if table.rows else None), table
        path = "data.from.key"
        self.keyed(table, path)
        read, kind, _ = self.value(source["key"], path)
        if not alike(kind, class_of(table.columns[table.primary[0]])):
            raise wrong(f"{table.name} のキーと、値の型が合いません。", path)
        if "selection" in source["key"] and "column" not in source["key"] and (other := self.selections[source["key"]["selection"]]["table"]) != table.name:
            raise wrong(f"選んだもの {source['key']['selection']} は {other} の行のため、{table.name} の行を指せません。", path)
        return table.keyed(read(None)), table

    def reader(self, element, table):
        """行を受け取り、部品に当てはめる項目を返す関数。行がなければ、None を渡す。"""
        data, kind = element["data"], element["type"]
        worded_kind = "text" in element or kind == "TextInput"

        def spoken(make):
            return lambda row: dict(text=element["text"] | dict(value=make(row))) if "text" in element else dict(value=make(row))
        if "format" in data:
            if not worded_kind:
                raise wrong(f"{kind} は、文を示せません。value を使ってください。", "data.format")
            parts = [item if isinstance(item, str) else self._said(table, item[0], "data.format") for item in pieces(data["format"])]
            return spoken(lambda row: "" if row is None else "".join(item if isinstance(item, str) else worded(item(row)) for item in parts))
        name, path = data["value"], "data.value"
        read, found = self.column(table, name, path)

        def get(row):
            return None if row is None else read(row)
        if kind == "CheckBox" and found == "Boolean":
            return lambda row: dict(checked=bool(get(row)))
        if kind == "Image" and found == "Text":
            return lambda row: dict(image=get(row) or None)
        if kind in ("Slider", "ProgressBar") and found in ("Integer", "Number"):
            return lambda row: dict(value=min(max(get(row) or 0, element["min"]), element["max"]))
        if worded_kind and found != "Boolean":
            return spoken(lambda row: worded(get(row)))
        raise wrong(f"{kind} に、{LABELS[found]}の列 {name} は示せません。", path, value=name)

    def _said(self, table, name, path):
        read, kind = self.column(table, name, path)
        if kind == "Boolean":
            raise wrong(f"真偽値の列 {name} は、文に入れられません。", path, value=name)
        return read

    # ---- 当てはめ

    def shown(self, scene, key, element):
        """テーブルの値を当てはめた部品。一覧では、見本の項目と同じ場所に入れる。"""
        try:
            if element["type"] in LISTS:
                items = self.items(element)
                if element["type"] == "TabView":
                    at = self.place(scene, key, element)
                    items = [item | dict(selected=index == at) for index, item in enumerate(items)]
                return element | dict(sampleItems=items, listed=True)
            row, table = self.row(element)
            return element | self.reader(element, table)(row)
        except Problem as problem:
            if self.strict:
                raise self._placed(problem, scene, element) from None
            return element

    def _placed(self, problem, scene, element):
        """部品の場所を加えた Problem。"""
        if "file" in problem.place or "element" in problem.place:
            return problem
        document = self.model.scenes.get(scene) or self.model.prefabs.get(scene)
        return Problem(problem.code, problem.message, **(document.place if document else {}) | dict(element=element["id"]) | problem.place)

    # ---- 選んだもの

    def place(self, scene, key, element):
        """選んだ行の、一覧の中の番号。なければ None。"""
        return self.rows(element).places.get(self.chosen.get(slot_of(scene, key, element)))

    def pick(self, scene, key, element, index):
        """一覧の index 番目の行を選ぶ。"""
        self.chosen[slot_of(scene, key, element)] = self.rows(element).keys[index]

    def move(self, name, by, loop):
        """選んだものを、テーブルの並びの順に動かす。"""
        table = self.selection(name, "selection")
        now, many = table.place(self.chosen.get(name)), len(table.rows)
        if not many:
            self.chosen[name] = None
            return
        if now is None:
            at = 0 if by > 0 else many - 1
        else:
            at = (now + by) % many if loop else min(max(now + by, 0), many - 1)
        self.chosen[name] = table.key(at)

    def lists(self, document):
        """表示している一覧の (部品の名前, 部品)。リストの項目の中と、消えていく途中のものは含めない。"""
        kept = self._listed.get(id(document))
        if kept is None or kept[0] is not document:
            if len(self._listed) > 50:
                self._listed.clear()
            roots = [document.data["root"]] if "root" in document.data else document.data.get("elements", ())
            kept = self._listed[id(document)] = document, [item for root in roots for item in self._walk(root, "")]
        return kept[1]

    def _walk(self, element, prefix):
        if not element["visible"] or element.get("gate") == "Hidden" or element.get("stale"):
            return
        key, kind = prefix + element["id"], element["type"]
        if kind in LISTS and tabled(element):
            yield key, element
        if kind == "Prefab":
            if prefab := self.model.prefabs.get(element["prefab"]):
                yield from self._walk(filled_prefab(prefab, element["overrides"]), key + "/")
        else:
            for child in element.get("children", ()):
                yield from self._walk(child, prefix)

    def settle(self, documents, before=None):
        """表示している一覧に合わせて、選んだものを決める。before は、テーブルを差し替える前の写し。

        変えたもののキーごとに、先頭へ戻したかを返す。選んだものが、ほかの一覧の絞り込みを変えるため、変わらなくなるまで繰り返す。
        """
        groups, changed = {}, {}
        for document in documents:
            for key, element in self.lists(document):
                groups.setdefault(slot_of(document.id, key, element), []).append((document.id, element))
        for _ in range(len(groups) + 2):
            moved = False
            for slot, places in groups.items():
                now, found = self.chosen.get(slot), []
                for scene, element in places:
                    try:
                        found.append((element, self.rows(element)))
                    except Problem as problem:
                        if self.strict:
                            raise self._placed(problem, scene, element) from None
                if not found or any(now in rows.places for _, rows in found):
                    continue
                element, rows = next((item for item in found if item[1].places), found[0])
                at = self._stayed(before, slot, element, rows)
                new = rows.keys[at or 0] if rows.places else None
                if new != now:
                    self.chosen[slot], moved = new, True
                    changed[slot] = at is None
            if not moved:
                return changed
        if self.strict:
            raise Problem("DATA_CYCLE", "選んだものどうしが、互いの絞り込みに使われているため、決まりません。")
        return changed

    def _stayed(self, before, slot, element, rows):
        """データだけが変わったときの、前と同じ位置。絞り込みの値も変わったか、前の位置がなければ None。"""
        if before is None or not rows.places:
            return None
        old = before.rows(element)
        at = old.places.get(before.chosen.get(slot)) if old.wanted == rows.wanted else None
        return None if at is None else min(at, len(rows.places) - 1)

    # ---- 検証

    def faults(self, element):
        """テーブルを使う部品の、誤り。"""
        found = []

        def tried(call, *args):
            try:
                return call(*args)
            except Problem as problem:
                # 定義のない名前は、ほかの参照とまとめて示す
                if problem.code != "UNKNOWN_ID" or problem.place["path"].startswith("bind."):
                    found.append(problem)
                return None
        source = element["data"]["from"]
        if element["type"] not in LISTS:
            if (row := tried(self.row, element)) is not None:
                tried(self.reader, element, row[1])
            elif (table := self.tables.found.get(source["table"])) is not None:
                tried(self.reader, element, table)
            return found
        table = tried(self.table, source["table"], "data.from.table")
        if table is None:
            return found
        for index, item in enumerate(source["where"]):
            path = f"data.from.where[{index}]"
            one, two = tried(self.column, table, item["column"], f"{path}.column"), tried(self.value, item["value"], f"{path}.value")
            if one and two:
                tried(self.compared, one[1], two[1], item["is"], path)
        for index, item in enumerate(source["orderBy"]):
            tried(self.column, table, item["column"], f"data.from.orderBy[{index}].column")
        for name, column in element["bind"].items():
            tried(self._bound, element | dict(bind={name: column}), table)
        for group, items in (element["itemEnabledWhen"] or {}).items():
            for index, item in enumerate(items):
                path = f"itemEnabledWhen.{group}[{index}]"
                one, two = (tried(self.value, item[side], f"{path}.{side}", table) for side in ("left", "right"))
                if one and two:
                    tried(self.compared, one[1], two[1], item["is"], path)
        if (name := element["selection"]) in self.selections and self.selections[name]["table"] != table.name:
            found.append(wrong(f"選んだもの {name} は {self.selections[name]['table']} の行のため、{table.name} の一覧では使えません。", "selection", value=name))
        return found

    def images(self, element):
        """画像に使う列の (場所, テーブル, 値を求める関数)。型の誤りがあるものは含めない。"""
        table = isinstance(self.tables, Tables) and self.tables.found.get(element["data"]["from"]["table"])
        if not table:
            return
        if element["type"] == "ListView":
            prefab = self.model.prefabs.get(element["itemPrefab"])
            names = [(f"bind.{name}", column) for name, column in element["bind"].items() if prefab and prefab.data["properties"].get(name, {}).get("valueType") == "Image"]
        else:
            names = [("data.value", element["data"]["value"])] if element["type"] == "Image" and "value" in element["data"] else []
        for path, name in names:
            try:
                read, kind = self.column(table, name, path)
            except Problem:
                continue
            if kind == "Text":
                yield path, table, read


class Probe(Source):
    """文が収まるかを調べるための内容。絞り込みに関わらず、どの一覧にも、テーブルの最初の行を並べる。"""

    def rows(self, element):
        source = element["data"]["from"]
        table = self.table(source["table"], "data.from.table")
        return Rows(table, (0,) if table.rows else (), {table.key(0): 0} if table.rows else {}, ())

    def row(self, element):
        _, table = super().row(element)
        return (table.rows[0] if table.rows else None), table

    def place(self, scene, key, element):
        return 0 if self.rows(element).indexes else None

    def spoken(self, node):
        """テーブルのすべての行の文を当てはめた (部品の位置の名前, 部品)。文を示さなければ空。"""
        element = node.element
        try:
            table = self.table(element["data"]["from"]["table"], "")
            if element["type"] not in LISTS:
                read = self.reader(element, table)
                yield from ((node.key, element | read(row)) for row in table.rows)
                return
            bound, inner = self._bound(element, table), {item.key: item for child in node.children for item in child.walk()}
        except Problem:
            return  # 誤りは、検証で示す
        if element["type"] == "TabView":
            if "text" in bound and node.children:
                tab = node.children[0]
                yield from ((tab.key, tab.element | dict(text=tab.element["text"] | dict(value=value))) for row in table.rows if (value := bound["text"](row)) is not EMPTY)
            return
        properties = self.model.prefabs[element["itemPrefab"]].data["properties"]
        for name, read in bound.items():
            item = properties[name]
            target = inner.get(f"{node.key}#0/{item['element']}")
            if target is None or item["valueType"] == "Image" or item["path"] not in ("text.value", "value"):
                continue
            for row in table.rows:
                if (value := read(row)) is not EMPTY and not isinstance(value, bool):
                    said = item["format"].replace("{value}", str(value))
                    yield target.key, target.element | (dict(text=target.element["text"] | dict(value=said)) if item["path"] == "text.value" else dict(value=said))


def still(model, documents, strict=False):
    """動かさない表示のための、始めの内容。documents は、一緒に示すシーン。"""
    source = Source(model, strict)
    for document in documents:
        if machine := document.data.get("stateMachine"):
            source.states[document.id] = document.data.get("current", machine["initial"])
    if isinstance(source.tables, Tables) or strict:
        source.settle(documents)
    return source


def table_images(model):
    """テーブルの中の、画像の素材への参照を (素材の ID, 文書, 部品, 場所, テーブル, 行のキー, 確認用データ) で返す。確認用データは、実データでは None とする。"""
    if not isinstance(model.tables, Tables):
        return
    shown = [(document, element) for document in (*model.scenes.values(), *model.prefabs.values()) for _, element in elements(document) if element.get("data") and tabled(element)]
    for test in (None, *(test for test in model.tests.values() if test.data["tables"])):
        source = Source(testing.using(model, test.id if test else ""))
        for document, element in shown:
            for path, table, read in source.images(element):
                for index, row in enumerate(table.rows):
                    if (value := read(row)) is not None and value != "":
                        yield value, document, element, path, table, table.key(index), test

