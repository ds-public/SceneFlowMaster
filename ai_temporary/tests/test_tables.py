"""TableMaster の出力の読み込み。documents/02-Specification.md 第 4.5 節の「テーブルの読み込み」。

期待する値には、TableMaster が出力と一緒に作る Expected.json を使う。
"""

import json
import os
from pathlib import Path
import shutil
import struct
import zlib

import pytest

from sample import build
from scene_flow_master.adapters import tables
from scene_flow_master.application import deploying, queries, saving
from scene_flow_master.cli import execute
from scene_flow_master.core.problem import Problem, Problems

ROOT = Path(__file__).resolve().parents[2]
SHOP = ROOT / "Samples/ForestShopTables/Output/Client"
TYPES = Path(__file__).resolve().parent / "tables"
BINARY = "TypeTables.tmb"


def same(one, two):
    """値と型が等しいか。1 と true を区別する。"""
    if isinstance(one, list):
        return isinstance(two, list) and len(one) == len(two) and all(map(same, one, two))
    return type(one) is type(two) and one == two


@pytest.mark.parametrize("folder", [SHOP, TYPES], ids=["shop", "types"])
def test_every_expected_value_and_lookup(folder):
    found = tables.load(folder, ".").found
    expected = json.loads((folder / "Expected.json").read_text("utf-8"))["tables"]
    assert [item["name"] for item in expected] == list(found)
    assert sum(len(item["rows"]) + len(item["lookups"]) for item in expected) > 20
    for item in expected:
        table = found[item["name"]]
        assert len(table.rows) == item["rowCount"]
        for row in item["rows"]:
            made = table.rows[row["index"]]
            assert list(made) == list(row["values"]) and all(same(made[key], value) for key, value in row["values"].items()), (table.name, row)
        for look in item["lookups"]:
            assert table.find(look["key"], look["values"]) == look["indexes"], (table.name, look)


def test_types_are_covered():
    """試験用の出力に、すべての型と、配列、null、行のないテーブル、複合キーがある。"""
    found = tables.load(TYPES, ".").found
    for name in ("EveryType", "EveryArray"):
        assert {item["type"] for item in found[name].columns.values()} == set(tables.TYPES)
    assert found["EveryType"].rows[1]["float_value"] is None and found["EveryArray"].rows[0]["int_values"][0] is None
    assert found["Nothing"].rows == () and found["Nothing"].find("", [1]) == []
    assert found["Pair"].find("", ["a", "C"]) == [1] and found["Pair"].find("", ["a", "B"]) == []


# ---- 読めない出力

@pytest.fixture
def output(tmp_path):
    shutil.copytree(TYPES, tmp_path / "Out")
    return tmp_path / "Out"


def rewrite(path, raw):
    """同じファイルに続けて書く。時刻と大きさが変わらないことがあるため、覚えた内容を消す。"""
    path.write_bytes(raw)
    tables._load.cache_clear()


def reason(output):
    with pytest.raises(Problem) as caught:
        tables.load(output.parent, "Out")
    assert caught.value.code == "TABLES_NOT_FOUND" and caught.value.place == dict(value="Out")
    return caught.value.message


def test_missing_files(output):
    (output / BINARY).unlink()
    assert f"{BINARY} がありません" in reason(output)
    shutil.rmtree(output)
    assert "Schema.json がありません" in reason(output)


def test_different_definition(output):
    path = output / "Schema.json"
    data = json.loads(path.read_text("utf-8"))
    path.write_text(json.dumps(data | dict(schemaHash="0" * 64)), "utf-8")
    assert "定義が一致しません" in reason(output)


@pytest.mark.parametrize("change, words", [
    (lambda data: [], "壊れています"), (lambda data: data | dict(type="Table"), "TableMaster の出力ではありません"), (lambda data: data | dict(formatVersion=2), "版 2 には対応していません"),
    (lambda data: data | dict(binary="../Other.tmb"), "壊れています"), (lambda data: data | dict(tables=data["tables"][1:]), "壊れています"),
    (lambda data: data | dict(tables=[{key: value for key, value in item.items() if key != "keys"} for item in data["tables"]]), "壊れています")])
def test_broken_schema(output, change, words):
    path = output / "Schema.json"
    path.write_text(json.dumps(change(json.loads(path.read_text("utf-8")))), "utf-8")
    assert words in reason(output)


def test_broken_binary(output):
    path = output / BINARY
    raw = path.read_bytes()
    for changed, words in ((b"", "壊れています"), (raw[:40], "壊れています"), (raw[:-1], "壊れています"), (raw[:-5] + b"\0\0\0\0\0", "壊れています"), (b"XXXX" + raw[4:], "出力ではありません"),
                           (raw[:4] + b"\2" + raw[5:], "対応していません"), (raw[:7] + b"\1" + raw[8:], "対応していません"), (raw[:20] + b"\0\0\0\0" + raw[24:], "壊れています")):
        rewrite(path, changed)
        assert words in reason(output)


def packed(raw, body, method):
    """本体を入れ替え、寸法と CRC を合わせた .tmb。"""
    data = zlib.compress(body) if method else body
    return raw[:6] + bytes([method]) + raw[7:12] + struct.pack("<3I", len(data), len(body), zlib.crc32(body)) + raw[24:64] + data


def unpacked(raw):
    return zlib.decompress(raw[64:]) if raw[6] else raw[64:]


def test_both_ways_of_packing(output):
    path = output / BINARY
    raw, before = path.read_bytes(), tables.load(TYPES, ".").found
    for method in (0, 1):
        rewrite(path, packed(raw, unpacked(raw), method))
        assert {name: item.rows for name, item in tables.load(output, ".").found.items()} == {name: item.rows for name, item in before.items()}


def test_wrong_places_do_not_crash(output):
    """CRC が正しくても、中の位置や番号が壊れていれば、理由を示して止まる。読めた場合も、ほかの例外は起きない。"""
    path = output / BINARY
    raw = path.read_bytes()
    body = unpacked(raw)
    directory, failed = struct.unpack_from("<I", body, 12)[0], 0
    spots = [0, 4, 8, 12, *range(directory, len(body) - 3, 4)]
    for spot in spots[:400]:
        rewrite(path, packed(raw, body[:spot] + b"\xf0\xff\xff\x7f" + body[spot + 4:], 0))
        try:
            tables.load(output, ".")
        except Problem as exc:
            failed += exc.code == "TABLES_NOT_FOUND"
    assert failed > 20


def test_reads_again_after_export(output):
    assert "EveryType" in tables.load(output, ".").found
    for name in ("Schema.json", "ForestShopTables.tmb"):
        shutil.copy(SHOP / name, output)
    assert "Goods" in tables.load(output, ".").found
    assert tables.load(output, ".") is tables.load(output, ".")


def test_replaced_file_is_read_again(output):
    """大きさと時刻が同じでも、置き換えられたファイルは読み直す。"""
    path, before = output / BINARY, tables.load(output, ".")
    stamp, other = path.stat(), output / "New.tmb"
    other.write_bytes(path.read_bytes())
    os.utime(other, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    os.replace(other, path)
    assert tables.load(output, ".") is not before


# ---- プロジェクト

@pytest.fixture
def project(tmp_path):
    root = build(tmp_path / "Game")
    shutil.copytree(SHOP, tmp_path / "Tables/Output/Client")
    return root


def put(root, **values):
    raw = json.dumps(dict(type="Operations", formatVersion=1, operations=[dict(op="SetProject", values=values)])).encode()
    return saving.apply(root, raw, [])


def codes(root):
    return [(item.code, item.place.get("path")) for item in queries.validate(saving.load(root))[0]]


def test_setting_and_command(project):
    assert execute(["tables", "--project", str(project)])["data"] == dict(path=None, tables=[])
    assert put(project, tables=dict(path="../Tables/Output/Client"))["errors"] == [] and codes(project) == []
    data = execute(["tables", "--project", str(project)])["data"]
    assert (data["path"], data["project"], data["target"]) == ("../Tables/Output/Client", "ForestShopTables", "client")
    goods = data["tables"][0]
    assert (goods["name"], goods["displayName"], goods["kind"], goods["rowMode"], goods["count"]) == ("Goods", "品", "readOnly", "multiple", 27)
    assert goods["columns"][1] == dict(name="sub_category", displayName="小カテゴリー", memo="", type="int", nullable=False, length=0, reference=dict(table="GoodsSubCategory", column="id"))
    assert [item["name"] for item in goods["keys"]] == ["", "by_sub_category"]
    put(project, tables=None)
    assert saving.load(project).model.project.data["tables"] is None


@pytest.mark.parametrize("path", ["", "/Tables", "C:/Tables", "..\\Tables", "//server/Tables"])
def test_only_relative_paths(project, path):
    with pytest.raises(Problems) as caught:
        put(project, tables=dict(path=path))
    assert caught.value.items[0].code == "INVALID_VALUE"


def test_unreadable_tables_stop_only_the_output(project):
    """テーブルを読めなくても、編集と保存はできる。指示書は出力できない。"""
    made = put(project, tables=dict(path="../None"))
    assert made["committed"] and [item["code"] for item in made["errors"]] == ["TABLES_NOT_FOUND"]
    assert codes(project) == [("TABLES_NOT_FOUND", "tables.path")]
    assert put(project, name="変更")["committed"]
    result = execute(["tables", "--project", str(project)])
    assert result["exitCode"] == 3 and result["errors"][0]["file"] == "Game.sfm.json"
    with pytest.raises(Problems) as caught:
        deploying.deploy(project, [])
    assert [item.code for item in caught.value.items] == ["TABLES_NOT_FOUND"]


def test_setting_is_left_out_of_the_output(project):
    """制作用の場所は、指示書に含めない。"""
    put(project, tables=dict(path="../Tables/Output/Client"))
    deploying.deploy(project, [])
    assert "tables" not in json.loads((project / "Output/Project.json").read_text("utf-8"))
