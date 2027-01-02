"""画面に示す実データのテーブル。値の入れ物で、どこから読んだかには関わらない。"""

from dataclasses import dataclass, field, replace
from functools import cached_property, lru_cache
import struct


@lru_cache(maxsize=100_000)
def short(value):
    """32 ビットの小数を、同じ値に戻る最も短い十進数にする。0.1 が 0.10000000149 と示されることと、比べて違うとみなされることを防ぐ。"""
    if value is None or value - value != 0:
        return value
    for digits in (6, 7, 8):
        found = float(f"{value:.{digits}g}")
        try:
            if struct.unpack("f", struct.pack("f", found))[0] == value:
                return found
        except OverflowError:
            pass
    return float(f"{value:.9g}")


@dataclass(frozen=True, eq=False)
class Table:
    """1 つのテーブル。

    definition は、TableMaster の Schema.json の 1 テーブル分。rows は、列の名前をキーとする行で、本体の並びのまま持つ。
    """

    definition: dict
    rows: tuple

    @property
    def name(self):
        return self.definition["name"]

    @cached_property
    def columns(self):
        """列の名前と、その定義。"""
        return {item["name"]: item for item in self.definition["columns"]}

    @cached_property
    def _places(self):
        """キーの名前ごとの、値の組から行の番号への表。"""
        found = {}
        for key in self.definition["keys"]:
            places = found[key["name"]] = {}
            for index, row in enumerate(self.rows):
                places.setdefault(tuple(row[name] for name in key["columns"]), []).append(index)
        return found

    def find(self, key, values):
        """キーの値が等しい、行の番号。なければ空。key が空文字なら、プライマリーキーとする。"""
        return list(self._places[key].get(tuple(values), ()))

    @cached_property
    def primary(self):
        """プライマリーキーの列の名前。1 行だけのテーブルでは空。"""
        return next((tuple(key["columns"]) for key in self.definition["keys"] if key["primary"]), ())

    def key(self, index):
        """行を指すもの。1 列のプライマリーキーならその値、2 列以上なら値の組、なければ行の番号とする。"""
        row = self.rows[index]
        return row[self.primary[0]] if len(self.primary) == 1 else tuple(row[name] for name in self.primary) or index

    @cached_property
    def _keyed(self):
        return {self.key(index): index for index in range(len(self.rows))}

    def place(self, key):
        """key の行の番号。なければ None。"""
        return self._keyed.get(key)

    def keyed(self, key):
        """key の行。なければ None。"""
        return None if (index := self._keyed.get(key)) is None else self.rows[index]

    @cached_property
    def _by_column(self):
        return {}

    def row(self, column, value):
        """列の値が等しい、最初の行。なければ None。"""
        if column not in self._by_column:
            self._by_column[column] = {row[column]: row for row in reversed(self.rows)}
        return self._by_column[column].get(value)

    def with_rows(self, rows):
        """行をすべて差し替えたもの。プライマリーキーの順に並べる。"""
        made = replace(self, rows=tuple(rows))
        return replace(made, rows=tuple(sorted(made.rows, key=lambda row: tuple(row[name] for name in self.primary)))) if self.primary else made


@dataclass(frozen=True, eq=False)
class Tables:
    """1 つの出力にある、すべてのテーブル。"""

    project: str
    target: str
    found: dict
    # 読み込んだファイルの名前と内容。指示書に、そのまま含める
    files: dict = field(default_factory=dict)

    def with_rows(self, rows):
        """テーブルの名前をキーとする行に、差し替えたもの。書いていないテーブルは、そのままとする。"""
        return replace(self, found=self.found | {name: self.found[name].with_rows(items) for name, items in rows.items()})

    @cached_property
    def applied(self):
        """確認用データを当てはめたものの控え。core/testing.py が使う。"""
        return {}

    def listed(self):
        """テーブルと列の一覧。行は含めない。"""
        return [dict(name=item.name, displayName=item.definition.get("displayName", ""), memo=item.definition.get("description", ""),
                     kind=item.definition["kind"], rowMode=item.definition["rowMode"], count=len(item.rows),
                     columns=[dict(name=part["name"], displayName=part.get("displayName", ""), memo=part.get("description", ""), type=part["type"],
                                   nullable=part["nullable"], length=part["length"], reference=part.get("reference")) for part in item.definition["columns"]],
                     keys=item.definition["keys"]) for item in self.found.values()]
