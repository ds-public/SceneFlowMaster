"""すべての型、配列、複合キーを含む、試験用の TableMaster の出力 ai_temporary/tests/tables を作り直す。"""

import json
from pathlib import Path
import shutil
import tempfile

from make_shop_tables import ROOT, column, make, table

# 型ごとの、最小、最大、その間の値
VALUES = dict(
    bool=(False, True, True), byte=(0, 255, 7), sbyte=(-128, 127, -1), short=(-32768, 32767, 300), ushort=(0, 65535, 300), int=(-2**31, 2**31 - 1, 70000),
    uint=(0, 2**32 - 1, 70000), long=(-2**63, 2**63 - 1, 2**53 + 1), ulong=(0, 2**63 - 1, 2**40), char=("A", "ん", "\u00e9"), float=(-1.5, 3.25e10, 0.1),
    double=(-1e300, 1e300, 0.1), string=("", "改行\nと「記号」\U0001f5e1", "abc"))

TYPES = list(VALUES)
TABLES = dict(
    EveryType=table("すべての型", "試験用", [column("id", "int", "番号"), *(column(f"{name}_value", name, f"{name} の値", nullable=True) for name in TYPES)],
                    *((number, *(VALUES[name][index] for name in TYPES)) for number, index in ((-5, 0), (300, 1), (20, 2))), (4, *[None] * len(TYPES))),
    EveryArray=table("すべての型の配列", "試験用", [column("code", "string", "名前"), *(column(f"{name}_values", name, f"{name} の並び", length=3, nullable=True) for name in TYPES)],
                     ("い", *([*VALUES[name]] for name in TYPES)), ("あ", *([None, VALUES[name][1], None] for name in TYPES)), key="code"),
    Pair=table("組のキー", "試験用", [column("group", "string", "組"), column("rank", "char", "段"), column("open", "bool", "開いているか"), column("count", "short", "数")],
               ("b", "B", True, 1), ("a", "C", False, 2), ("a", "A", True, 3), ("b", "A", False, 2), key="group") | dict(
                   primaryKey=dict(columns=["group", "rank"]), secondaryKeys=[dict(name="by_open", columns=["open", "count"]), dict(name="by_count", columns=["count"])]),
    Nothing=table("行なし", "試験用", [column("id", "int", "番号"), column("name", "string", "名前")]),
    Single=table("1 行だけ", "試験用", [column("rate", "float", "割合"), column("title", "string", "題")], (0.1, "題名"), key=None))

if __name__ == "__main__":
    target = ROOT / "ai_temporary/tests/tables"
    with tempfile.TemporaryDirectory(dir=ROOT / "ai_temporary") as folder:
        made = Path(folder) / "TypeTables"
        print(json.dumps(make(made, "型の見本", "試験用", TABLES), ensure_ascii=False))
        shutil.rmtree(target, ignore_errors=True)
        target.mkdir()
        for name in ("Schema.json", "Expected.json", "TypeTables.tmb"):
            shutil.copy(made / "Output/Client" / name, target)
