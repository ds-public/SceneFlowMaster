"""実データの表示。documents/02-Specification.md 第 4.5 節の、選んだもの、一覧、1 行の表示。

お店の場面は、見本の写しに変更を加える table_shop.py で確かめる。
"""

import json
import time

import pytest

import table_shop
from sample import RECT, at, button
from scene_flow_master.adapters import images, tables
from scene_flow_master.application import deploying, operations, queries, rendering, saving, simulating
from scene_flow_master.cli import execute
from scene_flow_master.core import dataset
from scene_flow_master.core.forms import encode
from scene_flow_master.core.model import Document, Model
from scene_flow_master.core.player import Player
from scene_flow_master.core.problem import Problem, Problems
from scene_flow_master.core.tables import Table, Tables, short
from table_shop import GOODS, SAMPLES, chosen, equal, row
from test_player import click, expect, key, player_of, script, screen, wait

IDLE = dict(do="Wait", until="Idle")
CLIENT = SAMPLES / "ForestShopTables/Output/Client"


@pytest.fixture(scope="module")
def shop(tmp_path_factory):
    return saving.load(table_shop.build(tmp_path_factory.mktemp("shop")))


def play(project, *steps, **more):
    return simulating.run(project, simulating.read(script(*steps, **more)))["steps"]


def enter(name="Submit"):
    return [key(name), IDLE]


def picked(category=None, sub=None, goods=None, wearer=1, **texts):
    return expect(selections=[dict(key=f"shop.{name}", value=value) for name, value in dict(category=category, subCategory=sub, goods=goods, wearer=wearer).items()],
                  texts=[dict(key=name.replace("__", "#"), value=value) for name, value in texts.items()])


TO_GOODS = [IDLE, key("Submit"), *enter(), *enter()]


# ---- 改定案の第 6.4 節の場面


def test_shop_scenes(shop):
    """お店に入ってから、買い物を決め、別の分類を見て、同じ分類に戻るまで。"""
    steps = play(
        shop, IDLE, picked(TalkText="いらっしゃい！ 何にする？", Money="1200 G"), key("Submit"),
        # 買う: 大カテゴリーの先頭と、言葉
        *enter(), expect(state="Category", focus="Categories#0"), picked(1, TalkText="どんな品を お探しかな？"),
        # 大カテゴリーを決める: 小カテゴリー、品、説明が、同時に決まる
        *enter(), expect(state="GoodsList", focus="Goods#0"),
        picked(1, 11, 1101, WearerName="勇者", SubCategoryTab="剣", DetailText=goods(1101)["description"]),
        key("Down"), picked(1, 11, 1102, DetailText=goods(1102)["description"]),
        # 小カテゴリーを替える
        key("TabNext"), IDLE, picked(1, 12, 1201, DetailText=goods(1201)["description"]), expect(focus="Goods#0"),
        key("Down"), key("Down"), picked(1, 12, 1203),
        # 品を決める: 確認の文。ダイアログの間は変わらない
        key("Up"), *enter(), expect(dialogs=["ConfirmBuy"], state="ConfirmBuy"),
        picked(1, 12, 1202, Question="{name}を {price} G で買いますか？".format(**goods(1202))),
        key("Right"), picked(1, 12, 1202), *enter("Cancel"), expect(dialogs=[], state="GoodsList", focus="Goods#1"), picked(1, 12, 1202),
        # もどって、同じ大カテゴリーを決める
        *enter("Cancel"), expect(state="Category", focus="Categories#0"), *enter(), picked(1, 12, 1202), expect(focus="Goods#1"),
        # もどって、別の大カテゴリーを決める
        *enter("Cancel"), key("Down"), picked(2, 12, 1202), *enter(), expect(focus="Goods#0"), picked(2, 21, 2101), start="Shop")
    assert steps[0]["selections"] == {"shop.category": None, "shop.subCategory": None, "shop.goods": None, "shop.wearer": 1}


def goods(id):
    return tables.load(CLIENT, ".").found["Goods"].keyed(id)


def test_nothing_mixed_is_shown(shop):
    """小カテゴリーを替えた更新の中で、品と説明が揃う。途中の組み合わせを示さない。"""
    steps = play(shop, *TO_GOODS, key("TabNext"), start="Shop")
    assert list(steps[-1]["selections"].values())[:3] == [1, 12, 1201]


def test_bought(shop):
    """買って所持金が減ると、買えない品が無効になり、カーソルは変わらない。"""
    player = player_of(shop, scene="Shop")
    player.settle()
    for name in ("Submit",) * 3:
        player.press(name)
        player.release(name)
        player.settle()
    player.press("Down")
    player.release("Down")
    assert player.position == ("Shop", "Goods#1") and able(player) == [True, True, True, False, False, False]
    player.replace_rows(dict(Player=[dict(money=250)]))
    assert player.position == ("Shop", "Goods#1") and player.selections["shop.goods"] == 1102
    assert able(player) == [True] + [False] * 5
    assert player.stage(player.screen).find("Money").element["text"]["value"] == "250 G"


def able(player):
    return [node.enabled for node in player.stage(player.screen).find("Goods").children]


def test_wearer_moves_around(shop):
    people = [item["name"] for item in tables.load(CLIENT, ".").found["Member"].rows]
    play(shop, *TO_GOODS, picked(1, 11, 1101, 1, WearerName=people[0]), click("WearerPrevious"), IDLE, picked(1, 11, 1101, 3, WearerName=people[2]),
         click("WearerNext"), IDLE, picked(1, 11, 1101, 1), click("WearerNext"), IDLE, picked(1, 11, 1101, 2, WearerName=people[1]), start="Shop")


def test_leaving_parts_keep_their_words(shop):
    """消えていく途中の言葉は、消え始めたときのままとする。"""
    player = player_of(shop, scene="Shop")
    player.settle()
    words = lambda: player.stage(player.screen).find("TalkText").element["text"]["value"]  # noqa: E731
    first = words()
    player.press("Submit")
    player.press("Submit")
    seen = []
    while not player.idle:
        seen.append(words())
        player.advance(20)
    assert len(set(seen)) == 2 and seen[0] == first and seen == sorted(seen, key=lambda item: item != first) and words() == seen[-1]


def test_pointer_over_an_item(shop):
    """マウスを重ねても選ばれ、一覧の外へ出ても保つ。無効の項目も選べるが、決定できない。"""
    steps = play(shop, *TO_GOODS, dict(do="Hover", element="Goods", item=2), picked(1, 11, 1103), dict(do="Hover", element="Back"), picked(1, 11, 1103),
                 dict(do="Hover", element="Goods", item=3), picked(1, 11, 1104), expect(focus="Goods#3"), click("Goods", item=3), expect(state="GoodsList"), start="Shop")
    assert steps[-2]["result"] == "Disabled"


# ---- 一覧の中身の変わり方


def library(rows, columns=None, name="Item", **more):
    """試験用のテーブル。"""
    columns = columns or dict(id="int", group="int", name="string", price="int")
    parts = [dict(name=key, type=kind.rstrip("?"), nullable=kind.endswith("?"), length=0) for key, kind in columns.items()]
    for column, to in more.items():
        next(item for item in parts if item["name"] == column)["reference"] = to
    primary = [dict(name="", primary=True, unique=True, columns=["id"])] if "id" in columns else []
    return {name: Table(dict(name=name, kind="readOnly", rowMode="multiple", columns=parts, keys=primary), tuple(dict(zip(columns, item)) for item in rows))}


ITEMS = [(1, 1, "あ", 30), (2, 1, "い", 10), (3, 2, "う", 20), (4, 2, "え", 10), (5, 2, "お", 20)]


def fake(found, selections=None, scenes=()):
    """テーブルだけを持つ制作データ。"""
    project = Document("SceneFlowProject", "Game.sfm.json", dict(selections={name: dict(table=item, initial="None", memo="") for name, item in (selections or {}).items()}))
    return Model(project, {item.id: item for item in scenes}, tables=Tables("Test", "Client", found))


def listed(where=(), order=(), when=None, selection=None, table="Item", kind="TabView"):
    return dict(id="List", type=kind, visible=True, bind=dict(text="name"), selection=selection, itemEnabledWhen=when, sampleItems=[], children=[],
                data={"from": dict(table=table, where=[dict(whenNone="Empty") | item for item in where], orderBy=[dict(descending=False) | item for item in order])})


def keys(source, element):
    return list(source.rows(element).keys)


@pytest.mark.parametrize("name, value, wanted", [
    ("Equal", 20, [3, 5]), ("NotEqual", 20, [1, 2, 4]), ("Less", 20, [2, 4]), ("LessOrEqual", 20, [2, 3, 4, 5]), ("Greater", 20, [1]), ("GreaterOrEqual", 20, [1, 3, 5])])
def test_comparisons(name, value, wanted):
    assert keys(dataset.Source(fake(library(ITEMS))), listed([{"column": "price", "is": name, "value": dict(const=value)}])) == wanted


def test_order():
    """先に書いたものを優先し、同じ値ならプライマリーキーの順とする。null は最も小さい。"""
    source = dataset.Source(fake(library(ITEMS)))
    assert keys(source, listed(order=[dict(column="price")])) == [2, 4, 3, 5, 1]
    assert keys(source, listed(order=[dict(column="price", descending=True)])) == [1, 3, 5, 2, 4]
    assert keys(source, listed(order=[dict(column="group", descending=True), dict(column="price")])) == [4, 3, 5, 2, 1]
    columns = dict(id="int", name="string?")
    source = dataset.Source(fake(library([(1, "い"), (2, None), (3, "あ")], columns)))
    assert keys(source, listed(order=[dict(column="name")])) == [2, 3, 1]
    assert keys(source, listed([{"column": "name", "is": "NotEqual", "value": dict(const="あ")}])) == [1]


def test_none_in_conditions():
    source = dataset.Source(fake(library(ITEMS), dict(now="Item")))
    where = {"column": "group", "is": "Equal", "value": chosen("now", "group")}
    assert keys(source, listed([where])) == [] and keys(source, listed([where | dict(whenNone="All")])) == [1, 2, 3, 4, 5]
    source.chosen["now"] = 3
    assert keys(source, listed([where])) == [3, 4, 5]
    none = {"left": chosen("other"), "is": "Equal", "right": dict(column="id")}
    source = dataset.Source(fake(library(ITEMS), dict(other="Item")))
    some = {"left": dict(column="price"), "is": "Less", "right": dict(const=20)}
    assert source.enabled(listed(when=dict(all=[none, some]))) == [False] * 5
    assert source.enabled(listed(when=dict(any=[none, some]))) == [False, True, False, True, False]


def test_references_are_followed():
    groups = library([(1, "上", 9), (2, "下", None)], dict(id="int", name="string", top="int?"), "Group", top=dict(table="Group", column="id"))
    source = dataset.Source(fake(library(ITEMS, group=dict(table="Group", column="id")) | groups))
    assert keys(source, listed([{"column": "group.name", "is": "Equal", "value": dict(const="下")}])) == [3, 4, 5]
    table = source.table("Item", "")
    read, kind = source.column(table, "group.top.name", "")
    assert kind == "Text" and [read(item) for item in table.rows] == [None] * 5  # 先の行がないことと、null の両方
    for name, code in {"price.name": "UNKNOWN_COLUMN", "group.price": "UNKNOWN_COLUMN", "none": "UNKNOWN_COLUMN"}.items():
        with pytest.raises(Problem) as found:
            source.column(table, name, "")
        assert found.value.code == code


def documents(*items, id="Scene", **more):
    return Document("Screen", f"{id}.json", dict(elements=list(items)) | more, id)


def test_lost_row():
    """選んだ行がなくなったとき。絞り込みが変われば先頭、データが変われば同じ位置、なければ最後とする。"""
    by = {"column": "group", "is": "Equal", "value": chosen("group")}
    document = documents(listed([by], selection="item"))
    groups = library([(1,), (2,)], dict(id="int"), "Group")
    source = dataset.Source(fake(library(ITEMS) | groups, dict(item="Item", group="Group")), strict=True)
    source.settle([document])
    assert source.chosen["item"] is None
    source.chosen["group"] = 2
    assert source.settle([document]) == dict(item=True) and source.chosen["item"] == 3
    source.chosen["item"] = 4
    assert source.settle([document]) == {}

    def lose(*ids):
        before = source.replace(Tables("Test", "Client", library([item for item in ITEMS if item[0] not in ids]) | groups))
        return source.settle([document], before), source.chosen["item"]
    assert lose(4) == (dict(item=False), 5) and lose(4, 5) == (dict(item=False), 3) and lose(3, 4, 5) == (dict(item=True), None)
    source.chosen["group"] = 1
    source.settle([document])
    assert source.chosen["item"] == 1


def test_lists_sharing_one_selection():
    """同じ選んだものを使う一覧が 2 つあれば、どちらかにある行を保つ。"""
    few = listed([{"column": "group", "is": "Equal", "value": dict(const=1)}], selection="item")
    source = dataset.Source(fake(library(ITEMS), dict(item="Item")), strict=True)
    source.chosen["item"] = 5
    assert source.settle([documents(few, listed(selection="item"))]) == {} and source.settle([documents(few)]) == dict(item=True)


def test_selection_moves_in_table_order():
    source = dataset.Source(fake(library(ITEMS), dict(item="Item")))

    def moved(by, loop=True):
        source.move("item", by, loop)
        return source.chosen["item"]
    assert [moved(1), moved(-1), moved(1), moved(3), moved(3, False), moved(-9, False)] == [1, 5, 1, 4, 5, 1]
    source.chosen["item"] = None
    assert moved(-1) == 5
    source.replace(Tables("Test", "Client", library([])))
    assert moved(1) is None


def test_small_numbers_are_short():
    """float の列は、示すときも、比べるときも、書いたとおりの小数とする。"""
    values = [0.1, 1.5, 100.0, 3.4e38, 1e-7, -0.3, 16777216.0]
    import struct
    stored = [struct.unpack("f", struct.pack("f", value))[0] for value in values]
    assert stored[0] != 0.1 and [short(value) for value in stored] == values
    assert [dataset.worded(short(value)) for value in stored[:3]] == ["0.1", "1.5", "100"] and dataset.worded(1e-7) == "0.0000001"
    source = dataset.Source(fake(library([(1, stored[0]), (2, stored[1])], dict(id="int", rate="float"))))
    assert keys(source, listed([{"column": "rate", "is": "Equal", "value": dict(const=0.1)}])) == [1]


def test_words():
    assert dataset.pieces("{a}と {{{b.c}}} ") == [("a",), "と ", "{", ("b.c",), "}", " "] and dataset.pieces("") == []
    for text in ("{a", "a}", "{}", "{{a}"):
        with pytest.raises(ValueError):
            dataset.pieces(text)


def test_speed():
    """1 万行の絞り込みと並べ替えを、1 回 50 ミリ秒以内とする。ほかの処理と重なることがあるため、最も速い回で調べる。"""
    rows = [(index, index % 7, f"品 {index * 7919 % 10000}", index * 31 % 5000) for index in range(10000)]
    source = dataset.Source(fake(library(rows), dict(item="Item")))
    times = []
    for turn in range(7):
        element = listed([{"column": "group", "is": "NotEqual", "value": dict(const=turn)}, {"column": "price", "is": "GreaterOrEqual", "value": dict(const=turn)}],
                         [dict(column="price", descending=True), dict(column="name")])
        start = time.perf_counter()
        found = source.rows(element)
        times.append(time.perf_counter() - start)
        assert len(found.indexes) > 8000
    assert min(times) < 0.05, times


# ---- 部品ごとの表示


def small(tmp_path, *elements, change=lambda files: None, **settings):
    """試験用のプロジェクトに、全型のテーブルを付けたもの。"""
    from sample import build

    def write(files):
        files["Game.sfm.json"] |= dict(tables=dict(path="Data"), startScreen="Main") | settings
        files["Scenes/Screens/Main.json"] = screen(*elements)
        change(files)
    root = build(tmp_path / "Game", write)
    import shutil
    shutil.copytree(CLIENT, root / "Data")
    return root


def label(id, data, **more):
    return dict(id=id, type="Label", rect=RECT, data=data, **more)


def test_every_kind_of_part(tmp_path):
    first = dict(const=1101)
    gone = dict(const=9)
    root = small(
        tmp_path, label("Words", row("Goods", first, format="{{{name}}} {sub_category.category.name} {price}")), label("Nobody", row("Goods", gone, format="名前 {name}")),
        label("Number", row("Goods", first, value="price")), label("Null", row("Member", dict(const=1), format="防具 {armor.name}。")),
        dict(id="Picture", type="Image", rect=RECT, image="Frame", data=row("Goods", gone, value="icon")),
        dict(id="Bar", type="ProgressBar", rect=RECT, min=10, max=100, value=10, data=row("Goods", first, value="price")),
        dict(id="Low", type="Slider", rect=RECT, min=-5, max=100, value=50, data=row("Goods", gone, value="price")),
        dict(id="Box", type="CheckBox", rect=RECT, checked=True, data=row("Goods", first, value="name")),
        dict(id="Field", type="TextInput", rect=RECT, data=row("Goods", first, value="name")), change=lambda files: None)
    project = saving.load(root)
    scenery = rendering.Scenery(project, "Main")
    found = {node.key: node.element for node in scenery.stage(scenery.target).walk()}
    armor = tables.load(CLIENT, ".").found
    assert found["Words"]["text"]["value"] == "{木の剣} 武器 50" and found["Nobody"]["text"]["value"] == "" and found["Number"]["text"]["value"] == "50"
    worn = armor["Member"].keyed(1)["armor"]
    assert found["Null"]["text"]["value"] == f"防具 {armor['Goods'].keyed(worn)['name'] if worn else ''}。"
    assert found["Picture"]["image"] is None and found["Bar"]["value"] == 50 and found["Low"]["value"] == 0
    assert found["Box"]["text"]["value"] == "木の剣" and found["Field"]["value"] == "木の剣"
    assert scenery.image().size == (384, 216)


def test_empty_list(tmp_path):
    """行がなければ、ひな形も示さず、カーソルは、ほかの部品に移る。"""
    where = [equal("price", dict(const=-1))]
    root = small(tmp_path, dict(id="List", type="ListView", itemPrefab="ShopItem", rect=at(0, 40), data={"from": dict(table="Goods", where=where)}, bind=dict(name="name")),
                 table_shop.TABS | dict(data={"from": dict(table="Goods", where=where)}, style=None, selection=None, children=[table_shop.TABS["children"][0] | dict(style=None)]),
                 button("Other", [dict(action="Quit")]))
    steps = play(saving.load(root), IDLE, key("Down"), expect(focus="Other"))
    assert steps[0]["focus"] == "Main/Other"
    player = player_of(saving.load(root))
    player.settle()
    assert [player.stage(player.screen).find(name).children for name in ("List", "SubCategories")] == [[], []]


def test_lists_without_a_name(tmp_path):
    """選んだものの名前がなくても、タブを選べ、行が減っても位置が残る。"""
    tabs = table_shop.TABS | dict(data={"from": dict(table="GoodsCategory")}, selection=None, children=[table_shop.TABS["children"][0] | dict(style=None)])
    root = small(tmp_path, tabs, dict(id="List", type="ListView", itemPrefab="ShopItem", rect=dict(sizeDelta=[40, 20], position=[0, -40]), data={"from": dict(table="Goods")}, bind=dict(name="name")))
    player = player_of(saving.load(root))
    player.settle()
    player.press("TabNext")
    player.release("TabNext")

    def selected():
        return [node.element["selected"] for node in player.stage(player.screen).find("SubCategories").children]
    assert selected() == [False, True, False] and player.selections == {}
    player.replace_rows(dict(GoodsCategory=[dict(id=1, name="一", icon=""), dict(id=3, name="三", icon="")]))
    assert selected() == [False, True]
    player._set_position(("Main", "List#9"))
    player.replace_rows(dict(Goods=list(player.source.tables.found["Goods"].rows[:5])))
    assert player.position == ("Main", "List#4")
    player.replace_rows(dict(Goods=[]))
    assert player.position[1] in ("SubCategoryTab", "SubCategoryTab@1")


def test_shared_between_scenes(tmp_path):
    """選んだものは、シーンを移っても保つ。戻ったときは、選んだ項目が見える所まで動かす。"""
    goods_list = dict(id="List", type="ListView", itemPrefab="ShopItem", rect=dict(sizeDelta=[40, 40]), data={"from": dict(table="Goods")}, bind=dict(name="name"), selection="goods",
                      interactions=[dict(id="List_Submit", event="ItemSubmit", actions=[dict(action="GoToScreen", screen="Next")])])
    root = small(tmp_path, goods_list, selections=dict(goods=dict(table="Goods")), change=lambda files: files.update({
        "Scenes/Screens/Next.json": screen(label("Name", row("Goods", chosen("goods"), value="name")), button("Move", [dict(action="MoveSelection", selection="goods", by=2)], at(0, 40)),
                                           button("Back", [dict(action="GoBack")], at(0, -40)))}))
    table = tables.load(CLIENT, ".").found["Goods"]
    player = player_of(saving.load(root))
    player.settle()
    player.press("Submit")
    player.release("Submit")
    player._set_position(("Main", "List#7"))
    for name in ("Submit",):
        player.press(name)
        player.release(name)
        player.settle()
    assert player.stage(player.screen).find("Name").element["text"]["value"] == table.rows[7]["name"]
    player.position = ("Next", "Move")
    player.press("Submit")
    player.release("Submit")
    player.settle()
    assert player.selections == dict(goods=table.key(9)) and player.stage(player.screen).find("Name").element["text"]["value"] == table.rows[9]["name"]
    player.position = ("Next", "Back")
    player.press("Submit")
    player.release("Submit")
    player.settle()
    node = player.stage(player.screen).find("List")
    assert player.position == ("Main", "List#9") and node.offset[1] > 0


# ---- 描画、CLI、操作


def test_rows_command(shop):
    result = execute(["rows", "Shop", "--element", "Categories", "--scene-state", "Category", "--project", str(shop.root)])
    found = result["data"]
    assert result["exitCode"] == 0 and found["table"] == "GoodsCategory" and found["chosen"] == 1 and [item["key"] for item in found["rows"]] == [1, 2, 3]
    assert found["rows"][0] == dict(key=1, enabled=True, values=dict(id=1, name="武器", icon="Sword"))
    for name, code in dict(Money="INVALID_ARGUMENT", Nothing="UNKNOWN_ID", Goods="INVALID_ARGUMENT").items():
        with pytest.raises(Problem) as error:
            queries.rows(shop, "Shop", name)
        assert error.value.code == code


def test_expectations_fail(shop):
    with pytest.raises(Problems) as found:
        play(shop, IDLE, expect(selections=[dict(key="shop.wearer", value=2)], texts=[dict(key="Money", value="0 G")]), start="Shop")
    assert found.value.items[0].code == "EXPECTATION_FAILED" and "1200 G" in found.value.items[0].message and "shop.wearer は 1" in found.value.items[0].message
    for item in (dict(selections=[dict(key="none", value=1)]), dict(texts=[dict(key="Head", value="")])):
        with pytest.raises(Problems) as found:
            play(shop, IDLE, expect(**item), start="Shop")
        assert found.value.items[0].code in ("UNKNOWN_ID", "INVALID_VALUE")


def apply(root, *items):
    return saving.apply(root, json.dumps(dict(type="Operations", formatVersion=1, operations=items)).encode(), [])


def edited(project, *items):
    from scene_flow_master.application.editing import Edit
    edit = Edit(project)
    operations.apply(edit, operations.read(json.dumps(dict(type="Operations", formatVersion=1, operations=items)).encode()))
    return edit


def test_rename_selection(shop):
    edit = edited(shop, dict(op="RenameSelection", id="shop.goods", to="shop.item"), dict(op="RenameSelection", id="shop.wearer", to="wearer"))
    assert list(edit.model.project.data["selections"]) == ["shop.category", "shop.subCategory", "shop.item", "wearer"]
    text = "".join(encode(item.data).decode() for item in edit.model.scenes.values())
    assert "shop.goods" not in text and "shop.wearer" not in text and text.count('"shop.item"') == 7 and text.count('{ "selection": "wearer"') == 3
    for item, code in ((dict(id="none", to="a"), "UNKNOWN_ID"), (dict(id="shop.goods", to="shop.wearer"), "DUPLICATE_ID")):
        with pytest.raises(Problem) as found:
            edited(shop, dict(op="RenameSelection", **item))
        assert found.value.code == code


def test_rename_scene_follows(shop):
    """ステートの持ち主の名前も、シーンの名前に合わせて直る。"""
    edit = edited(shop, dict(op="RenameScene", id="Shop", to="Store"))
    assert '"state": "Store"' in encode(edit.model.scenes["Store"].data).decode()


def test_images_in_tables(shop):
    """テーブルの列で使う素材は、使っている素材とみなす。"""
    assert {"Shield", "Potion"} <= deploying.used(shop.model)["asset"]
    with pytest.raises(Problem) as found:
        edited(shop, dict(op="DeleteAsset", id="Potion"))
    assert found.value.code == "REFERENCE_IN_USE"
    assert [item.code for item in edited(shop, dict(op="RenameAsset", id="Potion", to="Medicine")).confirmations] == ["CONFIRMATION_REQUIRED"]
    assert any(item.get("path") in ("data.value", "bind.icon") for item in queries.refs(shop, "asset", "Potion")["references"])


def test_shop_deploys(tmp_path):
    """指示書に、選んだものの定義と、テーブルから読む表示を含める。描画の結果は、制作データと一致する。"""
    root = table_shop.build(tmp_path)
    result = deploying.deploy(root, [], verify=True)
    assert result["comparedImages"] > 20
    project = json.loads((root / "Output/Project.json").read_text("utf-8"))
    assert project["selections"]["shop.wearer"] == dict(table="Member", initial="First", memo="装備する人") and "tables" not in project
    guide = (root / "Output/README.md").read_text("utf-8")
    assert "テーブルから読む表示" in guide and "| Goods | Shop / Goods |" in guide and "`shop.wearer`" in guide


# ---- 書き方と、検証


@pytest.mark.parametrize("more, path", [
    (dict(data=GOODS["data"] | dict(key="a")), "data"), (dict(data={"from": dict(table="Goods", where=[equal("price", dict(column="price"))])}), "data.from.where[0].value"),
    (dict(data={"from": dict(table="Goods", where=[equal("price", dict(const=1, table="Goods"))])}), "data.from.where[0].value"),
    (dict(itemEnabledWhen={}), "itemEnabledWhen"), (dict(itemEnabledWhen=table_shop.ENABLED | dict(any=table_shop.ENABLED["all"])), "itemEnabledWhen"),
    (dict(sampleItems=[{}]), "sampleItems"), (dict(indexKey="a"), "indexKey"), (dict(data=None), "bind")])
def test_wrong_forms(tmp_path, more, path):
    def change(files):
        files["parts"]["Goods"] |= more
    with pytest.raises(Problems) as found:
        saving.load(table_shop.build(tmp_path, change))
    assert {item.code for item in found.value.items} == {"INVALID_VALUE"} and found.value.items[0].place["element"] == "Goods"
    assert any(item.place["path"].startswith(path) for item in found.value.items)


@pytest.mark.parametrize("data", [row("Goods", dict(const=1)), row("Goods", dict(const=1), value="name", format="{name}"), row("Goods", dict(const=1), format="{name"), row("Goods", {}, value="name")
                                  | {"from": dict(table="Goods", key={})}])
def test_wrong_rows(tmp_path, data):
    with pytest.raises(Problems) as found:
        saving.load(table_shop.build(tmp_path, lambda files: files["parts"]["Money"].update(data=data)))
    assert [item.code for item in found.value.items] == ["INVALID_VALUE"]


def set_part(name, **more):
    return lambda files: files["parts"][name].update(more)


def where(column, value):
    return dict(data={"from": dict(table="Goods", where=[equal(column, value)])})


def selections(**more):
    return lambda files: files["project"].update(selections={name: dict(item) for name, item in (table_shop.SELECTIONS | {f"shop.{key}": value for key, value in more.items()}).items()})


@pytest.mark.parametrize("change, code, element, path", [
    (set_part("Money", data=row("Wallet", value="money")), "UNKNOWN_TABLE", "Money", "data.from.table"),
    (set_part("Money", data=row("Player", value="gold")), "UNKNOWN_COLUMN", "Money", "data.value"),
    (set_part("Money", data=row("Player", format="{gold}")), "UNKNOWN_COLUMN", "Money", "data.format"),
    (set_part("Money", data=row("Goods", value="name")), "VALUE_TYPE_MISMATCH", "Money", "data.from.key"),
    (set_part("Money", data=row("Player", dict(const=1), value="money")), "VALUE_TYPE_MISMATCH", "Money", "data.from.key"),
    (set_part("Money", data=row("Goods", dict(const="a"), value="name")), "VALUE_TYPE_MISMATCH", "Money", "data.from.key"),
    (set_part("Money", data=row("Goods", chosen("shop.wearer"), value="name")), "VALUE_TYPE_MISMATCH", "Money", "data.from.key"),
    (set_part("DetailIcon", data=row("Goods", chosen("shop.goods"), value="price")), "VALUE_TYPE_MISMATCH", "DetailIcon", "data.value"),
    (set_part("Goods", **where("name", dict(const=1))), "VALUE_TYPE_MISMATCH", "Goods", "data.from.where[0]"),
    (set_part("Goods", **where("price.name", dict(const=1))), "UNKNOWN_COLUMN", "Goods", "data.from.where[0].column"),
    (set_part("Goods", bind=dict(price="name")), "VALUE_TYPE_MISMATCH", "Goods", "bind.price"),
    (set_part("Goods", bind=dict(weight="price")), "UNKNOWN_ID", "Goods", "bind.weight"),
    (set_part("Goods", selection="shop.category"), "VALUE_TYPE_MISMATCH", "Goods", "selection"),
    (set_part("Goods", selection="none"), "UNKNOWN_ID", "Goods", "selection"),
    (set_part("Goods", **where("sub_category", chosen("shop.goods", "sub_category"))), "DATA_CYCLE", "Goods", "data.from.where[0].value"),
    (set_part("DetailIcon", data=row("Goods", chosen("shop.goods"), value="name")), "UNKNOWN_ASSET_IN_TABLE", "DetailIcon", "data.value"),
    (selections(category=dict(table="Player")), "VALUE_TYPE_MISMATCH", None, "selections.shop.category.table"),
    (selections(more=dict(table="None")), "UNKNOWN_TABLE", None, "selections.shop.more.table")])
def test_errors(tmp_path, change, code, element, path):
    errors, _, _ = queries.diagnose(saving.load(table_shop.build(tmp_path, change)))
    assert (code, element, path) in {(item.code, item.place.get("element"), item.place.get("path")) for item in errors}, [item.diagnostic() for item in errors]


def test_cycle_stops_the_preview(tmp_path):
    """互いに決まらない選んだものは、プレビューを止める。描画できない理由も示す。"""
    def change(files):
        files["parts"]["Goods"].update(where("sub_category", chosen("shop.goods", "sub_category")))
    project = saving.load(table_shop.build(tmp_path, change))
    play(project, *TO_GOODS, start="Shop")  # 空のまま落ち着くため、止まらない
    by = lambda name, other: listed([{"column": "id", "is": "NotEqual", "value": chosen(other)}], selection=name)  # noqa: E731
    source = dataset.Source(fake(library(ITEMS[:2]), dict(a="Item", b="Item")), strict=True)
    source.chosen |= dict(a=1, b=1)
    with pytest.raises(Problem) as found:
        source.settle([documents(by("a", "a"), by("b", "b"))])
    assert found.value.code == "DATA_CYCLE"


def test_warnings(tmp_path):
    def change(files):
        files["project"]["selections"] = table_shop.SELECTIONS | {"shop.wearer": dict(table="Member"), "shop.spare": dict(table="Member")}
        files["parts"]["WearerNext"]["interactions"] = files["parts"]["WearerPrevious"]["interactions"] = []
        next(item for item in files["shop"]["stateMachine"]["states"] if item["id"] == "GoodsList")["elements"]["Talk"] = dict(show="Shown")
    errors, warnings, _ = queries.diagnose(saving.load(table_shop.build(tmp_path, change)))
    found = {(item.code, item.place.get("element"), item.place.get("value")) for item in warnings}
    assert not errors and ("SELECTION_NOT_SET", "WearerName", "shop.wearer") in found and ("STATE_ROW_NOT_FOUND", "TalkText", "GoodsList") in found
    assert not [item for item in found if item[2] in ("shop.spare", "Top", "Category")]


def test_every_row_is_measured(tmp_path):
    """見えていない行の、長い文と、フォントにない文字を見つける。"""
    root = table_shop.build(tmp_path)
    project = saving.load(root)
    assert not [item for item in queries.visual(project) if item.code in ("TEXT_OVERFLOW", "MISSING_GLYPH")]
    rows = [dict(item) for item in project.model.tables.found["Goods"].rows]
    rows[-1]["name"], rows[-2]["description"] = "とても長くて、一覧の欄に収まらない名前", "𓀀"
    kinds = [dict(item) for item in project.model.tables.found["GoodsSubCategory"].rows]
    kinds[-1]["name"] = "とても長い小カテゴリー"
    project.model.tables = project.model.tables.with_rows(dict(Goods=rows, GoodsSubCategory=kinds))
    found = {(item.code, item.place.get("element")) for item in queries.visual(project)}
    assert {("TEXT_OVERFLOW", "Goods"), ("TEXT_OVERFLOW", "SubCategoryTab"), ("MISSING_GLYPH", "DetailText")} <= found


def test_tables_cannot_be_read(tmp_path):
    """テーブルを読めないときも編集と保存はでき、使うシーンの描画と、プレビューだけができない。"""
    root = table_shop.build(tmp_path)
    (tmp_path / "ForestShopTables/Output/Client/Schema.json").unlink()
    project = saving.load(root)
    errors, _, _ = queries.diagnose(project)
    assert [item.code for item in errors] == ["TABLES_NOT_FOUND"]
    apply(root, dict(op="SetElement", scene="Shop", id="Title", values=dict(name="見出し")))
    rendering.Scenery(project, "Title").image()
    for call in (lambda: rendering.Scenery(project, "Shop").image(), lambda: play(project, IDLE, start="Shop"), lambda: deploying.deploy(root, [])):
        with pytest.raises((Problem, Problems)) as found:
            call()
        assert getattr(found.value, "items", [found.value])[0].code == "TABLES_NOT_FOUND"


def test_folder_is_needed(tmp_path):
    def change(files):
        del files["project"]["tables"]
    errors, _, _ = queries.diagnose(saving.load(table_shop.build(tmp_path, change)))
    assert [(item.code, item.place["path"]) for item in errors] == [("TABLES_NOT_FOUND", "tables")]
