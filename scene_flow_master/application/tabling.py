"""テーブルから読む表示を、画面で組み立てるための計算。documents/05-GuiSpecification.md 第 3.3 節。

ここで作る値は、すべて CLI の操作と同じ形にする。候補に挙げるものは、型の合うものだけを選べるようにする。
"""

import copy
from decimal import Decimal

from ..core import states, testing
from ..core.dataset import BOUND, LISTS, Source, alike, class_of, pieces
from ..core.model import elements
from ..core.problem import Problem
from ..core.tables import Tables, short

WORDED = BOUND["Text"]
IS = dict(Equal="＝", NotEqual="≠", Less="＜", LessOrEqual="≦", Greater="＞", GreaterOrEqual="≧")


def found(model):
    """読めているテーブル。読めなければ空。"""
    return model.tables.found if isinstance(model.tables, Tables) else {}


def label(item):
    """テーブルか列の、ID と表示名。item は、TableMaster の定義。"""
    name = item.get("displayName", "")
    return f"{item['name']}　{name}" if name else item["name"]


def table_choices(model, fits=lambda table: True):
    return [(table.name, label(table.definition)) for table in found(model).values() if fits(table)]


def keyed(table):
    """1 列だけのプライマリーキーを持ち、行を指せるか。"""
    return len(table.primary) == 1


def title(table, row):
    """行の名前。name の列か、キーでない最初の文の列とする。"""
    names = [name for name, item in table.columns.items() if class_of(item) == "Text" and not item["length"] and name not in table.primary]
    name = "name" if "name" in names else names[0] if names else None
    return (row[name] or "").replace("\n", " ") if name and row else ""


def row_word(table, key):
    """行のキーと、その名前。"""
    words = title(table, table.keyed(key))
    return f"{key}　{words}" if words else str(key)


def row_choices(table, most=300):
    """行の (キー, 表示) の一覧。多すぎるときは、先頭だけとする。"""
    return [(table.key(index), row_word(table, table.key(index))) for index in range(min(most, len(table.rows)))]


def kind_of(model, table, name):
    """列の値の種類。なければ None。"""
    try:
        return Source(model).column(table, name, "")[1]
    except Problem:
        return None


def value_kind(model, spec, table=None):
    """値の指定の種類。誤りがあれば None。"""
    try:
        return Source(model).value(spec, "", table)[1]
    except Problem:
        return None


def allowed(element):
    """1 つの列として示せる値の種類。"""
    return dict(CheckBox={"Boolean"}, Image={"Text"}, Slider={"Integer", "Number"}, ProgressBar={"Integer", "Number"}).get(element["type"], WORDED)


def spoken(element):
    """文を組み立てて示せるか。"""
    return "text" in element or element["type"] == "TextInput"


def first_column(table, kinds):
    """示すのにふさわしい列。name、キーでない列、そのほかの順に探す。"""
    names = [name for name, item in table.columns.items() if class_of(item) in kinds and not item["length"]]
    return next((name for name in names if name == "name"), next((name for name in names if name not in table.primary), names[0] if names else None))


# ---- 値の指定


def first_value(model, kind):
    """比べる相手の、始めの値。"""
    return dict(const=dict(Boolean=True, Text="").get(kind, 0))


def value_word(model, spec):
    """値の指定を示す、短い文。"""
    if "const" in spec:
        value = spec["const"]
        return ("オン" if value else "オフ") if isinstance(value, bool) else f"「{value}」" if isinstance(value, str) else str(value)
    if "state" in spec:
        document = model.scenes.get(spec["state"])
        return f"今のステート（{(document and document.data['name']) or spec['state']}）"
    if "selection" in spec:
        return f"{spec['selection']} の {spec['column']}" if "column" in spec else spec["selection"]
    return f"{spec['table']} の {spec['column']}" if "table" in spec else f"この行の {spec['column']}"


def staged(model):
    """ステートのあるシーン。"""
    return [document for _, document in sorted(model.scenes.items()) if states.machine(document)]


# ---- 部品


def first_key(model, table, scene):
    """行を指す値の、始めの内容。同じテーブルの選んだものか、ステートか、先頭の行とする。"""
    for name, item in model.project.data["selections"].items():
        if item["table"] == table.name:
            return dict(selection=name)
    document = model.scenes.get(scene)
    column = table.primary[0]
    if document is not None and class_of(table.columns[column]) == "Text" and states.machine(document) and any(table.place(name) is not None for name in states.names(document)):
        return dict(state=scene)
    return dict(const=table.key(0)) if table.rows else first_value(model, class_of(table.columns[column]))


def usable(element):
    """部品に使えるテーブルかを調べる関数。"""
    if element["type"] in LISTS:
        return lambda table: True
    kinds = allowed(element)
    return lambda table: (not table.primary or keyed(table)) and first_column(table, kinds) is not None


def paired(model, element, table):
    """公開した項目と、同じ名前で型の合う列の対応。"""
    if element["type"] == "TabView":
        name = first_column(table, BOUND["Text"])
        return dict(text=name) if name else {}
    prefab = model.prefabs.get(element["itemPrefab"])
    return {name: name for name, item in (prefab.data["properties"] if prefab else {}).items()
            if name in table.columns and not table.columns[name]["length"] and class_of(table.columns[name]) in BOUND[item["valueType"]]}


def made(model, element, name, scene):
    """テーブル name を読む形の、部品の項目。今の設定のうち、新しいテーブルでも使えるものは残す。"""
    table, source = found(model)[name], dict(table=name)
    now = element["data"] if element["data"] and "from" in element["data"] else None
    if element["type"] not in LISTS:
        if table.primary:
            source["key"] = now["from"]["key"] if now and now["from"]["table"] == name and "key" in now["from"] else first_key(model, table, scene)
        data = {"from": source}
        if now and "format" in now and not wrong_format(model, element, table, now["format"]):
            data["format"] = now["format"]
        elif now and "value" in now and kind_of(model, table, now["value"]) in allowed(element):
            data["value"] = now["value"]
        else:
            data["value"] = first_column(table, allowed(element))
        return dict(data=data)
    chosen = element["selection"] if model.project.data["selections"].get(element["selection"], {}).get("table") == name else None
    values = dict(data={"from": source}, bind=paired(model, element, table), selection=chosen, itemEnabledWhen=None)
    if now and now["from"]["table"] == name:
        values = dict(data={"from": now["from"]}, bind=values["bind"] | element["bind"], selection=chosen, itemEnabledWhen=element["itemEnabledWhen"])
    return values


def unbound():
    """一覧だけが持つ、テーブルの設定を消すもの。"""
    return dict(bind=None, selection=None, itemEnabledWhen=None)


def swapped(old, new):
    """old をちょうど new に替えるための値。書かない項目は null で消す。"""
    if not isinstance(old, dict) or not isinstance(new, dict):
        return copy.deepcopy(new)
    return {name: None for name in old if name not in new} | {name: swapped(old.get(name), value) for name, value in new.items()}


def wrong_format(model, element, table, text):
    """文の書き方の誤り。なければ空。"""
    source = Source(model)
    try:
        parts = [item[0] for item in pieces(text) if not isinstance(item, str)]
    except ValueError:
        return "「{」と「}」の組が合いません。文字として示すときは、「{{」「}}」と書きます。"
    for name in parts:
        try:
            if source.column(table, name, "")[1] == "Boolean":
                return f"真偽値の列 {name} は、文に入れられません。"
        except Problem as exc:
            return exc.message
    return ""


def first_filter(model, table):
    """絞り込みの、始めの 1 つ。選んだもののテーブルを参照する列があれば、それを使う。"""
    for name, item in table.columns.items():
        to = item.get("reference")
        if to and not item["length"]:
            for selection, known in model.project.data["selections"].items():
                if known["table"] == to["table"] and (other := found(model).get(to["table"])) and other.primary == (to["column"],):
                    return {"column": name, "is": "Equal", "value": dict(selection=selection)}
    name = next(name for name, item in table.columns.items() if not item["length"])
    return {"column": name, "is": "Equal", "value": first_value(model, class_of(table.columns[name]))}


def first_test(model, table):
    """項目を有効にする条件の、始めの 1 つ。1 行だけのテーブルの数と、行の数を比べる。"""
    def number(item, used=()):
        return next((name for name, part in item.columns.items() if class_of(part) in ("Integer", "Number") and not part["length"] and not part.get("reference") and name not in used), None)
    own = number(table, table.primary)
    for other in found(model).values():
        if own and not other.primary and (name := number(other)):
            return {"left": dict(table=other.name, column=name), "is": "GreaterOrEqual", "right": dict(column=own)}
    name = next(name for name, item in table.columns.items() if not item["length"])
    return {"left": dict(column=name), "is": "Equal", "right": first_value(model, class_of(table.columns[name]))}


def matched(model, item, table, near="column", far="value"):
    """比べる 2 つの型が合わなくなったら、相手を始めの値にする。真偽値では、大小の比べ方もやめる。"""
    one = kind_of(model, table, item[near]) if isinstance(item[near], str) else value_kind(model, item[near], table)
    two = value_kind(model, item[far], table)
    if one and (two is None or not alike(one, two)):
        item[far] = first_value(model, one)
    if one == "Boolean" and item["is"] not in ("Equal", "NotEqual"):
        item["is"] = "Equal"
    return item


# ---- 確認用データ


def json_value(value):
    """列の値を、制作データに書ける形にする。"""
    return Decimal(repr(value)) if isinstance(value, float) else [json_value(item) for item in value] if isinstance(value, list) else value


def json_rows(table):
    """テーブルの今の行を、確認用データに書く形にする。"""
    singles = {name for name, item in table.columns.items() if item["type"] == "float"}

    def exact(name, value):
        return ([short(item) for item in value] if isinstance(value, list) else short(value)) if name in singles else value
    return [{name: json_value(exact(name, value)) for name, value in row.items()} for row in table.rows]


def cell_word(value):
    """表に示す形。"""
    if value is None:
        return ""
    return "、".join(map(cell_word, value)) if isinstance(value, list) else ("オン" if value else "オフ") if isinstance(value, bool) else str(value)


def cell_value(column, text, parse):
    """表に書いた文を、列の型の値にする。parse(種類, 文) は、合わなければ ValueError とする。"""
    kind = class_of(column)
    if column["length"]:
        parts = text.replace(",", "、").split("、")
        if len(parts) != column["length"]:
            raise ValueError
        return [cell_value(column | dict(length=0), part, parse) for part in parts]
    if not text and column["nullable"]:
        return None
    value = parse(kind, text)
    testing.cell(column, value)
    return value


def new_row(table, rows, at=None):
    """加える行。at の行を写し、キーが重ならないようにする。"""
    if at is not None and 0 <= at < len(rows):
        row = copy.deepcopy(rows[at])
    else:
        def first(item):
            one = None if item["nullable"] else dict(Boolean=False, Text=" " if item["type"] == "char" else "").get(class_of(item), 0)
            return [one] * item["length"] if item["length"] else one
        row = {name: first(item) for name, item in table.columns.items()}
    if table.primary:
        used = {tuple(item.get(name) for name in table.primary) for item in rows}
        last = table.primary[-1]
        if class_of(table.columns[last]) == "Integer":
            row[last] = max((item[last] for item in rows if isinstance(item.get(last), int)), default=0) + 1
        elif class_of(table.columns[last]) == "Text":
            word, number = str(row[last] or "Row"), 1
            while tuple(row[name] for name in table.primary) in used:
                number += 1
                row[last] = f"{word}{number}"
    return row


def provided(model):
    """ランタイムが渡す値の (名前, 型, 見本)。一覧は含めない。"""
    known = {}
    for document in (*model.scenes.values(), *model.prefabs.values()):
        for _, element in elements(document):
            data = element.get("data")
            if data and "key" in data and data["valueType"] != "List":
                known.setdefault(data["key"], (data["key"], data["valueType"], data["sample"]))
    return sorted(known.values(), key=lambda item: item[0])


def returned(model):
    """処理の名前ごとの、返す結果の名前。Failed は含めない。"""
    known = {}

    def walk(value):
        if isinstance(value, dict):
            if value.get("action") == "RuntimeCall":
                names = known.setdefault(value["name"], [])
                names += [name for name in value["results"] or () if name not in names]
            for item in value.values():
                walk(item)
        elif isinstance(value, (list, tuple)):
            for item in value:
                walk(item)
    for document in model.scenes.values():
        walk(document.data)
    return dict(sorted(known.items()))
