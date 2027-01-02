"""処理の引数と結果、確認用データ。documents/02-Specification.md 第 6.2、9、12、13 章。

お店の場面は、見本の写しに、試験用の確認用データを加えた table_shop.py で確かめる。見本そのものは test_sample_shop.py で確かめる。
"""

import json

import pytest

import table_shop
from scene_flow_master.adapters import runtime
from scene_flow_master.application import deploying, guide, operations, queries, rendering, saving, simulating
from scene_flow_master.application.editing import Edit
from scene_flow_master.cli import execute
from scene_flow_master.core import dataset, testing
from scene_flow_master.core.flow import all_transitions
from scene_flow_master.core.player import Player
from scene_flow_master.core.problem import Problem, Problems
from table_shop import TESTS, chosen
from test_player import expect, key, script

IDLE = dict(do="Wait", until="Idle")


@pytest.fixture(scope="module")
def shop(tmp_path_factory):
    return saving.load(table_shop.complete(tmp_path_factory.mktemp("shop")))


def play(project, *steps, test=None, **more):
    return simulating.run(queries.using(project, test), simulating.read(script(*steps, **dict(start="Shop") | more)))["steps"]


def enter(name="Submit", **more):
    return [key(name) | more, IDLE]


TO_GOODS = [IDLE, key("Submit"), *enter(), *enter()]


def buy(*names):
    """品を決め、確認で「はい」を選ぶ。結果は、ダイアログを開いた手順で指定する。"""
    return [*TO_GOODS, *enter(choose=list(names)), *enter()]


def actions(steps, name):
    return [item for step in steps for item in step["actions"] if item["action"] == name]


def saved(root, *items):
    warnings = []
    found = saving.apply(root, json.dumps(dict(type="Operations", formatVersion=1, operations=list(items))).encode(), warnings, confirm=True)
    return found, saving.load(root)


def found(root, **options):
    """検証の (コード, 場所, 値)。"""
    errors, warnings, _ = queries.diagnose(saving.load(root) if not hasattr(root, "model") else root)
    return [[(item.code, item.place.get("path"), item.place.get("value")) for item in items] for items in (errors, warnings)]


# ---- 結果


@pytest.mark.parametrize("result, state, money, toast", [
    ("Equippable", "ConfirmEquip", "1150 G", None), ("Bought", "GoodsList", "1200 G", "お買い上げ ありがとう！"), ("Full", "GoodsList", "1200 G", "これ以上は持てません"), ("Failed", "ConfirmBuy", "1200 G", None)])
def test_every_result(shop, result, state, money, toast):
    """choose は、確認用データより優先する。行は、確認用データの決めた結果のときだけ差し替える。"""
    steps = play(shop, *buy(result), expect(state=state, commonDialog=result == "Failed"), expect(texts=[dict(key="Money", value=money)]))
    assert [item["text"] for item in actions(steps, "ShowToast")] == [toast] * bool(toast)
    call, = actions(steps, "RuntimeCall")
    assert call["result"] == result and call["arguments"] == dict(goods=1101, wearer=1)


def test_failure_without_actions(shop):
    """Failed を扱う動作がなければ、汎用ダイアログで知らせて、その並びを終える。"""
    project = saving.load(shop.root)
    project.model.project.data["callFailed"] = "買えませんでした"
    player = started(project, "ConfirmBuy")
    player.choices = []
    player.planned = {}
    answer(player, "Yes")
    assert player.question.call == "BuyGoods" and player.question.names == ["Equippable", "Bought", "Full", "Failed"] and player.halted() == ("Result", player.question)
    with pytest.raises(Problem):
        player.answer("いいえ")


def started(project, state, **more):
    player = Player(project.model, (384, 216), rendering.images.painter(project).fonts, "Shop", state=state, caller="GoodsList", **more)
    player.settle()
    return player


def answer(player, name):
    """開いているダイアログのボタンを押す。"""
    player._activate(player.top, player.stage(player.top).find(name), name)
    player.settle()


def test_failed_dialog_ends_the_sequence(shop):
    project = saving.load(shop.root)
    project.model.project.data["callFailed"] = "買えませんでした"
    player = started(project, "ConfirmBuy")
    player.planned = {}
    answer(player, "Yes")
    player.answer("Failed")
    player.settle()
    texts = [node.element["text"]["value"] for node in player.stage(player.top).walk() if "text" in node.element]
    assert player.top.common and "買えませんでした" in texts and "閉じる" in texts
    player.press("Cancel")
    player.release("Cancel")
    player.settle()
    assert not player.dialogs and not player.processes and not any(item["action"] == "ReturnState" for item in player.log)


def test_failed_can_be_handled(tmp_path):
    def change(files):
        state = next(item for item in files["shop"]["stateMachine"]["states"] if item["id"] == "ConfirmBuy")
        state["triggers"][0]["actions"][0]["results"]["Yes"][0]["results"]["Failed"] = [dict(action="ShowToast", text="売り切れです"), dict(action="ReturnState")]
    project = saving.load(table_shop.complete(tmp_path, change))
    steps = play(project, *buy("Failed"), expect(state="GoodsList", commonDialog=False))
    assert [item["text"] for item in actions(steps, "ShowToast")] == ["売り切れです"]


def test_arguments_do_not_change(shop):
    """引数は、呼ぶ時点の値。行を差し替えて選んだものが変わっても、渡した値は変わらない。"""
    player = started(shop, "ConfirmBuy")
    answer(player, "No")
    player.source.chosen["shop.goods"] = 1102
    player._move_state(player.screen, dict(action="CallState", state="ConfirmBuy", overlap=False), {})
    call = dict(action="RuntimeCall", name="BuyGoods", wait=True, results=None, memo="", arguments=dict(goods=chosen("shop.goods"), price=chosen("shop.goods", "price"), text=dict(const="a")))
    entry = dict(action="RuntimeCall", name="BuyGoods")
    next(player._call(player.screen, None, call, entry, []), None)
    assert entry["arguments"] == dict(goods=1102, price=300, text="a")
    player.source.chosen["shop.goods"] = 1101
    assert entry["arguments"]["goods"] == 1102


def test_seconds_and_rows(shop):
    """掛かる秒数の後に、行を差し替え、続きの動作へ進む。"""
    player = started(shop, "ConfirmBuy")
    player._activate(player.top, player.stage(player.top).find("Yes"), "Yes")
    while not any(item["action"] == "RuntimeCall" for item in player.log):
        player.advance(10)
    money = lambda: player.stage(player.screen).find("Money").element["text"]["value"]  # noqa: E731
    player.advance(280)
    assert money() == "1200 G" and "result" not in player.log[-1]
    player.advance(20)
    assert money() == "1150 G" and next(item for item in player.log if item["action"] == "RuntimeCall")["result"] == "Equippable"


def test_call_without_waiting(shop):
    """待たない処理も、秒数の後に行を差し替える。止めずに、すぐ次の動作へ進む。"""
    player = started(shop, "GoodsList")
    player.planned = dict(Save=dict(result=None, seconds=0.5, tables=dict(Player=[dict(money=1)])))
    call = dict(action="RuntimeCall", name="Save", wait=False, results=None, memo="", arguments={})
    assert list(player._call(player.screen, None, call, {}, [])) == []
    player.advance(490)
    assert player.source.tables.found["Player"].rows[0]["money"] == 1200
    player.advance(10)
    assert player.source.tables.found["Player"].rows[0]["money"] == 1


def test_manual_calls(shop):
    """手動では、秒数の代わりに、完了の知らせを待つ。結果を選ぶ処理では、選ぶことを完了とする。"""
    player = started(shop, "ConfirmBuy", manual_calls=True)
    answer(player, "Yes")
    assert player.calls and player.halted()[0] == "RuntimeCall"
    player.finish_call()
    player.settle()
    assert player.screen.state == "ConfirmEquip"
    player = started(shop, "ConfirmBuy", manual_calls=True)
    player.planned = {}
    answer(player, "Yes")
    assert player.question and not player.calls


@pytest.mark.parametrize("test", TESTS)
def test_no_stop_in_any_test_data(shop, test):
    """4 つの確認用データのすべてで、お店を最後まで使える。"""
    project = queries.using(shop, test)
    player = Player(project.model, (384, 216), rendering.images.painter(project).fonts, "Shop")
    bought = asked = 0
    for name in ["Submit"] * 7 + ["Cancel", "Down", "Submit", "Submit", "Submit", "Down", "Down", "Submit"] + ["Cancel", "Submit", "Down"] * 6 + ["Submit"] * 4 + ["Cancel"] * 6:
        player.press(name)
        player.release(name)
        player.settle()
        if player.question:
            asked += 1
            player.answer("Bought")
            player.settle()
        player.items(rendering.images.painter(project))
        halt = player.halted()
        assert halt is None, (name, halt)
        bought = sum(item["action"] == "RuntimeCall" for item in player.log)
    assert bool(bought) == (test != "Empty") and bool(asked) == (test == "Long")
    assert test != "Poor" or player.source.tables.found["Player"].rows[0]["money"] == 50


def test_empty_shop(shop):
    play(shop, *TO_GOODS[:-2], expect(state="Category"), *enter(), expect(state="GoodsList", selections=[dict(key="shop.goods", value=None)]), test="Empty")
    found = queries.rows(queries.using(shop, "Empty"), "Shop", "Goods", state="GoodsList")
    assert found["rows"] == [] and queries.rows(shop, "Shop", "Goods", state="GoodsList")["rows"]


def test_question_without_choose(tmp_path):
    project = saving.load(table_shop.complete(tmp_path, tests=dict(Default={})))
    with pytest.raises(Problems) as raised:
        play(project, *buy())
    message = raised.value.items[0].message
    assert "BuyGoods の結果" in message and "Equippable、Bought、Full、Failed" in message


# ---- 確認用データの当てはめ


def test_starting_selection_and_pictures(shop):
    """始めに選んでおくもの。既定は、PNG と編集画面と進行で同じになる。"""
    long = queries.using(shop, "Long")
    assert dataset.still(long.model, []).chosen["shop.wearer"] == 2 and dataset.still(shop.model, []).chosen["shop.wearer"] == 1
    images = {name: rendering.Scenery(queries.using(shop, name), "Shop", state="GoodsList").image().tobytes() for name in (None, *TESTS)}
    assert images[None] == images["Default"] and len(set(images.values())) == 4
    with pytest.raises(Problem) as raised:
        queries.using(shop, "None1")
    assert raised.value.code == "UNKNOWN_ID"


def test_values_replace_samples(tmp_path):
    def change(files):
        files["parts"]["WearerName"]["data"] = dict(key="wearer.name", valueType="Text", sample="見本", format="{value}さん")
    tests = TESTS | dict(Default=dict(values={"wearer.name": "ミナ"}), Wrong=dict(values={"wearer.name": 3, "nothing": "a"}))
    project = saving.load(table_shop.complete(tmp_path, change, tests=tests))
    for name, text in ((None, "ミナさん"), ("Poor", "見本さん"), ("Wrong", "見本さん")):
        player = Player(queries.using(project, name).model, (384, 216), rendering.images.painter(project).fonts, "Shop", state="GoodsList")
        assert player.stage(player.screen).find("WearerName").element["text"]["value"] == text
    errors, warnings = found(project)
    assert errors == [("VALUE_TYPE_MISMATCH", "values.wearer.name", 3)] and ("TEST_DATA_NOT_USED", "values.nothing", "nothing") in warnings


def test_image_values_are_references(tmp_path):
    def change(files):
        files["parts"]["DetailIcon"]["data"] = dict(key="icon", valueType="Image", sample="Sword")
    root = table_shop.complete(tmp_path, change, tests=TESTS | dict(Default=dict(values=dict(icon="Shield"))))
    assert dict(file="TestData/Default.json", path="values.icon") in queries.refs(saving.load(root), "asset", "Shield")["references"]
    _, project = saved(root, dict(op="RenameAsset", id="Shield", to="Shield2"))
    assert project.model.tests["Default"].data["values"] == dict(icon="Shield2")


# ---- 検証


def test_shop_is_valid(shop):
    errors, warnings = found(shop)
    assert not errors and not {code for code, *_ in warnings} & {"TEST_DATA_NOT_USED", "EMPTY_LIST_NOT_CHECKED", "SELECTION_NOT_SET"}


def test_empty_list_is_asked_for(tmp_path):
    root = table_shop.complete(tmp_path, tests={name: TESTS[name] for name in ("Default", "Poor")})
    _, warnings, _ = queries.diagnose(saving.load(root))
    assert [item.place["element"] for item in warnings if item.code == "EMPTY_LIST_NOT_CHECKED"] == ["SubCategories", "Goods"]
    _, project = saved(root, dict(op="SetTestData", id="None1", values=dict(tables=dict(Goods=[]), selections={"shop.category": 1})))
    assert [item.place["element"] for item in queries.diagnose(project)[1] if item.code == "EMPTY_LIST_NOT_CHECKED"] == ["SubCategories"]


def test_signatures(tmp_path):
    def change(files):
        files["parts"]["WearerNext"]["interactions"][0]["actions"] = [
            dict(action="RuntimeCall", name="Use", arguments=dict(a=dict(const=1))), dict(action="RuntimeCall", name="Use", arguments=dict(a=dict(const=1.5))),
            dict(action="RuntimeCall", name="Use", arguments=dict(a=dict(const="x"))), dict(action="RuntimeCall", name="Use"),
            dict(action="RuntimeCall", name="Other", arguments=dict(a=dict(table="Goods", column="name"), b=chosen("shop.goods", "nothing"), c=chosen("none")))]
    errors, _ = found(table_shop.complete(tmp_path, change))
    assert [(code, path.rpartition("actions")[2]) for code, path, _ in errors if code != "UNKNOWN_ID"] == [
        ("CALL_SIGNATURE_MISMATCH", "[2]"), ("CALL_SIGNATURE_MISMATCH", "[3]"), ("VALUE_TYPE_MISMATCH", "[4].arguments.a.table"), ("UNKNOWN_COLUMN", "[4].arguments.b.column")]
    assert [value for code, _, value in errors if code == "UNKNOWN_ID"] == ["none"]


def test_selection_used_only_by_an_argument(tmp_path):
    def change(files):
        files["project"]["selections"] = table_shop.SELECTIONS | dict(spare=dict(table="Member"))
        files["parts"]["WearerNext"]["interactions"][0]["actions"] = [dict(action="RuntimeCall", name="Use", arguments=dict(who=chosen("spare")))]
    _, warnings = found(table_shop.complete(tmp_path, change))
    assert [item[2] for item in warnings if item[0] == "SELECTION_NOT_SET"] == ["spare"]


WRONG = [
    (dict(tables=dict(Nothing=[])), "UNKNOWN_TABLE", "tables.Nothing"), (dict(tables=dict(Player=[dict(money=1, gold=2)])), "UNKNOWN_COLUMN", "tables.Player[0].gold"),
    (dict(tables=dict(Player=[{}])), "VALUE_TYPE_MISMATCH", "tables.Player[0]"), (dict(tables=dict(Player=[dict(money="1")])), "VALUE_TYPE_MISMATCH", "tables.Player[0].money"),
    (dict(tables=dict(Player=[dict(money=True)])), "VALUE_TYPE_MISMATCH", "tables.Player[0].money"), (dict(tables=dict(Player=[dict(money=None)])), "VALUE_TYPE_MISMATCH", "tables.Player[0].money"),
    (dict(tables=dict(Player=[dict(money=[1])])), "VALUE_TYPE_MISMATCH", "tables.Player[0].money"), (dict(tables=dict(Player=[dict(money=1), dict(money=2)])), "INVALID_VALUE", "tables.Player[1]"),
    (dict(tables=dict(Member=[dict(id=1, name="a"), dict(id=1, name="b")])), "DUPLICATE_ID", "tables.Member[1]"),
    (dict(calls=dict(BuyGoods=dict(tables=dict(Player=[dict(money="1")])))), "VALUE_TYPE_MISMATCH", "calls.BuyGoods.tables.Player[0].money"),
    (dict(selections={"shop.goods": 9}), "UNKNOWN_ID", "selections.shop.goods"), (dict(selections=dict(none=1)), "UNKNOWN_ID", "selections.none")]


@pytest.mark.parametrize("data, code, path", WRONG)
def test_wrong_test_data(shop, data, code, path):
    """誤りを示す。編集画面は開けるが、進行と PNG は止まる。"""
    edit = Edit(shop)
    operations.apply(edit, [dict(op="SetTestData", id="Wrong", values=data)])
    _, project = edit.finish()
    errors, _ = found(project)
    assert [item[:2] for item in errors] == [(code, path)]
    if "tables" in data:
        used = queries.using(project, "Wrong")
        with pytest.raises(Problem) as raised:
            rendering.Scenery(used, "Shop", state="GoodsList")
        assert raised.value.code == code and raised.value.place["file"] == "TestData/Wrong.json"


def test_unused_parts_of_test_data(tmp_path):
    _, warnings = found(table_shop.complete(tmp_path, tests=TESTS | dict(Default=dict(calls=dict(Nothing={}, BuyGoods=dict(result="Sold"), EquipGoods=dict(result="Failed"))))))
    assert [item[1:] for item in warnings if item[0] == "TEST_DATA_NOT_USED"] == [("calls.Nothing", "Nothing"), ("calls.BuyGoods.result", "Sold")]


def test_results_need_waiting(tmp_path):
    def change(files):
        files["parts"]["WearerNext"]["interactions"][0]["actions"] = [dict(action="RuntimeCall", name="Use", wait=False, results={}, arguments=dict(a={}, b=dict(column="name")))]
    with pytest.raises(Problems) as raised:
        saving.load(table_shop.complete(tmp_path, change))
    assert [item.place["path"].rpartition("actions[0].")[2] for item in raised.value.items] == ["wait", "arguments.a", "arguments.b"]


def test_rows_of_test_data_are_measured(tmp_path):
    """文が収まるかと、フォントにない文字は、確認用データの行でも調べる。"""
    tests = TESTS | dict(Long=dict(tables=dict(Goods=[dict(id=1, sub_category=11, name="木の剣\U0001F600", icon="Sword", price=1, description="説" * 400)])))
    _, warnings, _ = queries.diagnose(saving.load(table_shop.complete(tmp_path, tests=tests)))
    codes = {(item.code, item.place.get("element")) for item in warnings}
    assert ("TEXT_OVERFLOW", "DetailText") in codes and any(code == "MISSING_GLYPH" for code, _ in codes)
    (tmp_path / "b").mkdir()
    before = {(item.code, item.place.get("element")) for item in queries.diagnose(saving.load(table_shop.complete(tmp_path / "b", tests=dict(Default={}))))[1]}
    assert ("TEXT_OVERFLOW", "DetailText") not in before and not any(code == "MISSING_GLYPH" for code, _ in before)


def test_images_in_test_data(tmp_path):
    """確認用データの画像も、使っている素材とみなす。"""
    goods = dict(id=1, sub_category=11, name="品", icon="Nothing", price=1, description="")
    root = table_shop.complete(tmp_path, tests=TESTS | dict(Long=dict(tables=dict(Goods=[goods]))))
    errors, _, _ = queries.diagnose(saving.load(root))
    assert {item.code for item in errors} == {"UNKNOWN_ASSET_IN_TABLE"} and "確認用データ Long" in errors[0].message


# ---- 操作とコマンド


def test_operations(tmp_path):
    root = table_shop.complete(tmp_path)
    _, project = saved(root, dict(op="RenameTestData", id="Default", to="Usual"), dict(op="SetTestData", id="Poor", values=dict(name="貧しい", calls=None)), dict(op="RenameSelection", id="shop.wearer", to="wearer"))
    assert project.model.project.data["testData"] == "Usual" and project.model.test.data["name"] == "ふつう" and not (root / "TestData/Default.json").exists()
    assert json.loads((root / "TestData/Poor.json").read_text("utf-8")) == dict(type="TestData", formatVersion=1, name="貧しい", selections={"shop.category": 1}, tables=dict(Player=[dict(money=100)]))
    assert project.model.tests["Long"].data["selections"] == {"shop.category": 1, "wearer": 2} and not queries.diagnose(project)[0]
    for items, code in (([dict(op="DeleteTestData", id="Usual")], "REFERENCE_IN_USE"), ([dict(op="DeleteTestData", id="None1")], "UNKNOWN_ID"), ([dict(op="RenameTestData", id="Poor", to="long")], "DUPLICATE_ID")):
        with pytest.raises((Problem, Problems)) as raised:
            saved(root, *items)
        assert code in repr(raised.value.diagnostic() if isinstance(raised.value, Problem) else [item.diagnostic() for item in raised.value.items])
    saved(root, dict(op="SetProject", values=dict(testData=None, callFailed="だめでした")), dict(op="DeleteTestData", id="Usual"))
    project = saving.load(root)
    assert project.model.test is None and set(project.model.tests) == {"Poor", "Empty", "Long"} and project.model.project.data["callFailed"] == "だめでした"


def test_unknown_default(tmp_path):
    errors, _ = found(table_shop.complete(tmp_path, default="None1"))
    assert errors == [("UNKNOWN_ID", "testData", "None1")]


def test_commands(shop, tmp_path):
    def run(*args):
        found = execute([*map(str, args), "--project", str(shop.root)])
        return found["exitCode"], found
    steps = tmp_path / "steps.json"
    steps.write_text(json.dumps(dict(type="SimulationScript", formatVersion=1, start="Shop", steps=[IDLE, expect(texts=[dict(key="Money", value="100 G")])])), "utf-8")
    assert run("simulate", "--input", steps, "--test-data", "Poor")[0] == 0 and run("simulate", "--input", steps)[0] != 0
    _, rows = run("rows", "Shop", "--element", "Goods", "--scene-state", "GoodsList", "--test-data", "Poor")
    assert [item["enabled"] for item in rows["data"]["rows"]][:2] == [True, False]
    for name in ("Default", "Long"):
        assert run("render", "Shop", "--output", tmp_path / f"{name}.png", "--scene-state", "GoodsList", "--test-data", name)[0] == 0
    assert (tmp_path / "Default.png").read_bytes() != (tmp_path / "Long.png").read_bytes()
    code, wrong = run("render", "Shop", "--output", tmp_path / "x.png", "--test-data", "None1")
    assert code != 0 and "UNKNOWN_ID" in json.dumps(wrong)
    assert [item["id"] for item in run("list", "--kind", "test-data")[1]["data"]["items"]] == sorted(TESTS)
    assert run("get", "test-data", "Poor")[1]["data"]["name"] == "お金が少ない"
    assert run("refs", "test-data", "Default")[1]["data"]["references"] == [dict(file="ForestShop.sfm.json", path="testData")]


# ---- 遷移と指示書


def test_results_are_in_the_flow(shop):
    found = [item for item in queries.flow(shop)["stateTransitions"] if item["scene"] == "Shop" and item["state"] == "ConfirmBuy"]
    assert [dict(kind="CallResult", name=name) in item["conditions"] for name in ("Equippable", "Bought", "Full") for item in found if item["conditions"][-1]["name"] == name] == [True] * 3
    assert list(all_transitions(shop.model))


def test_deploy(tmp_path):
    """テーブルを複製し、確認用データは含めない。テーブルを出力し直すと、古いとみなす。"""
    root = table_shop.complete(tmp_path)
    found = deploying.deploy(root, [], verify=True)
    assert found["comparedImages"]
    output, source = root / "Output", tmp_path / "ForestShopTables/Output/Client"
    names = sorted(path.name for path in (output / "Tables").iterdir())
    assert names == ["ForestShopTables.tmb", "Format.md", "Schema.json"] and all((output / "Tables" / name).read_bytes() == (source / name).read_bytes() for name in names)
    shared = json.loads((output / "Project.json").read_text("utf-8"))
    assert "testData" not in shared and "tables" not in shared and shared["callFailed"] == "処理に失敗しました" and not (output / "TestData").exists()
    made = runtime.Output(runtime.files(root))
    assert made.model.tables.found.keys() == saving.load(root).model.tables.found.keys() and made.model.test is None
    assert "Tables/Format.md" in (output / "README.md").read_text("utf-8")
    readme = (output / "README.md").read_text("utf-8")
    assert "`goods` = 選んだもの `shop.goods`" in readme and "`Equippable`、`Bought`、`Full`、`Failed`" in readme
    assert runtime.status(saving.load(root)) == dict(exists=True, upToDate=True)
    (source / "Schema.json").write_bytes((source / "Schema.json").read_bytes() + b"\n")
    assert runtime.status(saving.load(root)) == dict(exists=True, upToDate=False)


def test_broken_tables_in_output(shop):
    files = deploying.build(shop)
    for change in (lambda name: name.endswith("Schema.json"), lambda name: name.startswith("Tables/") and not name.endswith("Schema.json")):
        with pytest.raises(Problem) as raised:
            runtime.Output({name: data for name, data in files.items() if not change(name) or name.startswith("Schema/")})
        assert raised.value.code == "TABLES_NOT_FOUND"


def test_points_without_arguments(shop):
    assert guide._call(dict(arguments={}, results=None)) == ("なし", "なし") and testing.using(shop.model, "").test is None
