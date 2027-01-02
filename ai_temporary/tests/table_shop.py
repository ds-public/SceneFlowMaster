"""見本のお店の写しに、試験ごとの変更を加えるための道具。見本そのものは変えない。"""

import json

from samples import SAMPLES, copied


def chosen(name, column=None):
    return dict(selection=name) | (dict(column=column) if column else {})


def equal(column, value, **more):
    return {"column": column, "is": "Equal", "value": value} | more


def row(table, key=None, **shown):
    return {"from": dict(table=table) | (dict(key=key) if key else {})} | shown


SELECTIONS = json.loads((SAMPLES / "ForestShop/ForestShop.sfm.json").read_text("utf-8"))["selections"]
ENABLED = dict(all=[{"left": dict(table="Player", column="money"), "is": "GreaterOrEqual", "right": dict(column="price")}])
GOODS = {"data": {"from": dict(table="Goods", where=[equal("sub_category", chosen("shop.subCategory"))])},
         "bind": dict(icon="icon", name="name", price="price"), "selection": "shop.goods", "itemEnabledWhen": ENABLED}
TOP_LEFT = dict(anchorMin=[0, 1], anchorMax=[0, 1], pivot=[0, 1])
TABS = {"id": "SubCategories", "type": "TabView", "rect": TOP_LEFT | dict(position=[8, -8], sizeDelta=[192, 20]), "spacing": [4, 0],
        "data": {"from": dict(table="GoodsSubCategory", where=[equal("category", chosen("shop.category"))])},
        "bind": dict(text="name"), "selection": "shop.subCategory",
        "children": [dict(id="SubCategoryTab", type="TabButton", rect=dict(sizeDelta=[60, 20]), style="Tab", text=dict(value="小分類"), selected=True)]}


def build(folder, change=None):
    """folder の中に、確認用データのないお店と、テーブルを作る。change は、管理ファイルとお店の画面の JSON を変える関数。"""
    root = copied("ForestShop", folder / "ForestShop", "TestData")
    places = dict(project=root / "ForestShop.sfm.json", shop=root / "Scenes/Screens/Shop.json", buy=root / "Scenes/Dialogs/ConfirmBuy.json")
    files = {name: json.loads(path.read_text("utf-8")) for name, path in places.items()}
    del files["project"]["testData"]
    parts = {}

    def walk(elements):
        for element in elements:
            parts[element["id"]] = element
            walk(element.get("children", ()))
    walk(files["shop"]["elements"] + files["buy"]["elements"])
    files["parts"] = parts
    if change:
        change(files)
    for name, path in places.items():
        path.write_text(json.dumps(files[name], ensure_ascii=False), "utf-8", newline="\n")
    return root


# ---- 処理の引数と結果、確認用データ

LONG = [dict(id=1101 + index, sub_category=11, name="長" * 20, icon="Sword", price=10 * (index + 1), description="説" * 60) for index in range(30)]
# 途中のステートだけを開いても、品が並ぶようにする
START = {"shop.category": 1}
TESTS = dict(
    Default=dict(name="ふつう", selections=START, tables=dict(Player=[dict(money=1200)]), calls=dict(BuyGoods=dict(result="Equippable", seconds=0.3, tables=dict(Player=[dict(money=1150)])), EquipGoods=dict(seconds=0.1))),
    Poor=dict(name="お金が少ない", selections=START, tables=dict(Player=[dict(money=100)]), calls=dict(BuyGoods=dict(result="Bought", tables=dict(Player=[dict(money=50)])))),
    Empty=dict(name="品がない", selections=START, tables=dict(Goods=[], GoodsSubCategory=[])),
    Long=dict(name="長い名前", tables=dict(Goods=LONG), selections=START | {"shop.wearer": 2}))


def calls(files):
    """失敗したときの続きを除く。失敗を知らせる、共通の汎用ダイアログを確かめるためである。"""
    def asked(id):
        return next(item for item in files["shop"]["stateMachine"]["states"] if item["id"] == id)["triggers"][0]["actions"][0]["results"]["Yes"]
    del asked("ConfirmBuy")[0]["results"]["Failed"]
    call = asked("ConfirmEquip")[0]
    asked("ConfirmEquip").extend(call.pop("results")["Equipped"])


def complete(folder, change=None, default="Default", tests=None):
    """試験用の確認用データを加えた、お店。"""
    def changed(files):
        calls(files)
        files["project"]["testData"] = default
        if change:
            change(files)
    root = build(folder, changed)
    (root / "TestData").mkdir()
    for id, data in (TESTS if tests is None else tests).items():
        (root / "TestData" / f"{id}.json").write_text(json.dumps(dict(type="TestData", formatVersion=1) | data, ensure_ascii=False), "utf-8", newline="\n")
    return root
