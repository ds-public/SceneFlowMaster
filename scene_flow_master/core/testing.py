"""確認用データ。documents/03-DataFormat.md 第 13.5 節。

テーブルの行の差し替えと、ランタイムが渡す値を扱う。列と型は、テーブルの定義で調べる。
"""

from dataclasses import replace

from .problem import Problem
from .tables import Table, Tables
from .values import plain

INTEGERS = {"byte", "sbyte", "short", "ushort", "int", "uint", "long", "ulong"}


def using(model, id):
    """既定の代わりに、id の確認用データを使うもの。id が空文字なら、どれも使わない。"""
    if id and id not in model.tests:
        raise Problem("UNKNOWN_ID", f"確認用データ {id} は存在しません。", value=id)
    return replace(model, using=id)


def cell(column, value):
    """列の型に揃えた値。合わなければ ValueError とする。"""
    kind, value = column["type"], plain(value)
    if value is None:
        if column["nullable"]:
            return None
    elif kind == "bool":
        if isinstance(value, bool):
            return value
    elif isinstance(value, bool):
        pass
    elif kind in INTEGERS:
        if isinstance(value, int):
            return value
    elif kind in ("float", "double"):
        if isinstance(value, (int, float)):
            return float(value)
    elif isinstance(value, str) and (kind == "string" or len(value) == 1):
        return value
    raise ValueError


def rows(table, items, path):
    """(列の型に揃えた行, 誤り)。省いた列は、null を書けるものだけ、null とする。"""
    made, wrong = [], []
    for index, item in enumerate(items):
        row, spot = {}, f"{path}[{index}]"
        for name in item:
            if name not in table.columns:
                wrong.append(Problem("UNKNOWN_COLUMN", f"{table.name} に、列 {name} はありません。", path=f"{spot}.{name}", value=name))
        for name, column in table.columns.items():
            value, many = item.get(name), column["length"]
            try:
                if name not in item and (many or not column["nullable"]):
                    wrong.append(Problem("VALUE_TYPE_MISMATCH", f"{table.name} の列 {name} の値がありません。", path=spot, value=name))
                elif many:
                    if not isinstance(value, list) or len(value) != many:
                        raise ValueError
                    row[name] = [cell(column, part) for part in value]
                elif isinstance(value, list):
                    raise ValueError
                else:
                    row[name] = cell(column, value)
            except ValueError:
                kind = f"{column['type']}{f' が {many} 個の配列' if many else ''}"
                wrong.append(Problem("VALUE_TYPE_MISMATCH", f"{table.name} の列 {name} の値は、{kind} にしてください。", path=f"{spot}.{name}", value=value))
        made.append(row)
    if wrong:
        return [], wrong
    if not table.primary and table.definition["rowMode"] == "single" and len(made) > 1:
        wrong.append(Problem("INVALID_VALUE", f"{table.name} は、1 行だけのテーブルです。", path=f"{path}[1]"))
    seen = set()
    for index, row in enumerate(made):
        key = tuple(row[name] for name in table.primary)
        if key and key in seen:
            wrong.append(Problem("DUPLICATE_ID", f"{table.name} の {'、'.join(map(str, key))} の行が重複しています。", path=f"{path}[{index}]"))
        seen.add(key)
    return made, wrong


def replaced(tables, written, path):
    """(行を差し替えたテーブル, 誤り)。written は、テーブルの名前をキーとする行。"""
    found, wrong = {}, []
    for name, items in written.items():
        if (table := tables.found.get(name)) is None:
            wrong.append(Problem("UNKNOWN_TABLE", f"テーブル {name} は存在しません。", path=f"{path}.{name}", value=name))
            continue
        found[name], more = rows(table, items, f"{path}.{name}")
        wrong += more
    return (tables if wrong else tables.with_rows(found)), wrong


def applied(tables, test):
    """確認用データを当てはめたテーブル。当てはめられなければ、その理由を示す Problem とする。"""
    if test is None or not test.data["tables"] or not isinstance(tables, Tables):
        return tables
    kept = tables.applied.get(id(test))
    if kept is None or kept[0] is not test:
        if len(tables.applied) > 20:
            tables.applied.clear()
        found, wrong = replaced(tables, test.data["tables"], "tables")
        kept = tables.applied[id(test)] = test, Problem(wrong[0].code, wrong[0].message, **test.place | wrong[0].place) if wrong else found
    return kept[1]


def merged(model):
    """実データと、すべての確認用データの行を合わせたテーブル。文を示す部品を、もれなく並べるために使う。"""
    found = {name: list(table.rows) for name, table in model.tables.found.items()}
    for test in model.tests.values():
        if isinstance(tables := applied(model.tables, test), Tables):
            for name in test.data["tables"]:
                found[name] += tables.found[name].rows
    return replace(model.tables, found={name: Table(table.definition, tuple(found[name])) for name, table in model.tables.found.items()})
