"""見本のお店のテーブル（Samples/ForestShopTables）が、お店の画面に合うことを確かめる。documents/records/ShopDataDraft.md 第 3 章。"""

import json
from pathlib import Path

import pytest

from scene_flow_master.core.text import Face, wrap

SAMPLES = Path(__file__).resolve().parents[2] / "Samples"
SHOP, TABLES = SAMPLES / "ForestShop", SAMPLES / "ForestShopTables"


def load(path):
    return json.loads(path.read_text("utf-8"))


def rows(name):
    return load(TABLES / f"Tables/{name}.json")["rows"]


@pytest.fixture(scope="module")
def face():
    font = load(SHOP / "Assets.json")["assets"][load(next(SHOP.glob("*.sfm.json")))["font"]["asset"]]
    return Face((SHOP / font["path"]).read_bytes(), 12, font["baseSize"])


def test_output_matches_the_tables():
    """出力し忘れを見つける。出力先は、お店の中とする。Expected.json には、行の一部だけが、キーの順にある。"""
    assert load(TABLES / "ForestShopTables.tm.json")["export"]["client"] == "../ForestShop/Database" and not (TABLES / "Output").exists()
    expected = {item["name"]: item for item in load(SHOP / "Database/Expected.json")["tables"]}
    assert set(expected) == {path.stem for path in (TABLES / "Tables").glob("*.json")}
    for name, found in expected.items():
        assert found["rowCount"] == len(rows(name)) and found["rows"], name
        for made in found["rows"]:
            assert {key: value for key, value in made["values"].items() if value is not None} in rows(name), (name, made)
    assert (SHOP / "Database/ForestShopTables.tmb").is_file() and (SHOP / "Database/Schema.json").is_file()


def test_ids_exist_in_the_shop():
    images = {name for name, item in load(SHOP / "Assets.json")["assets"].items() if item["kind"] == "Image"}
    assert {row["icon"] for name in ("GoodsCategory", "Goods") for row in rows(name)} <= images
    states = load(SHOP / "Scenes/Screens/Shop.json")["stateMachine"]["states"]
    talking = {state["id"] for state in states if state["elements"].get("Talk", {}).get("show") == "Shown"}
    assert {row["state"] for row in rows("ShopMessage")} == talking


def test_every_category_has_goods():
    assert {row["category"] for row in rows("GoodsSubCategory")} == {row["id"] for row in rows("GoodsCategory")}
    assert {row["sub_category"] for row in rows("Goods")} == {row["id"] for row in rows("GoodsSubCategory")}


@pytest.mark.parametrize("table, column, width, lines", [
    ("GoodsSubCategory", "name", 60, 1), ("Goods", "name", 96, 1), ("Goods", "description", 120, 2), ("ShopMessage", "text", 208, 1), ("Member", "name", 64, 1)])
def test_words_fit_the_shop(face, table, column, width, lines):
    for row in rows(table):
        assert len(wrap(face, row[column], width)) <= lines, row[column]
