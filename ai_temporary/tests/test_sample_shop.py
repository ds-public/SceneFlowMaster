"""見本の「森のお店」が、テーブルと確認用データだけで動くこと。documents/07-ImplementationPlan.md の D5。"""

import json

import pytest

from samples import SAMPLES
from scene_flow_master.application import queries, rendering, saving, simulating
from scene_flow_master.core.player import Player
from scene_flow_master.core.problem import Problems

TESTS = "Default", "Poor", "Empty", "Long"
RESULTS = "Equippable", "Bought", "Full", "Failed"
# お店に入り、買い、もどり、別の分類と品を見て、また買う
KEYS = ["Submit"] * 7 + ["Cancel", "Down", "TabNext", "Submit", "Submit", "WearerNext", "Submit"] + ["Cancel", "Submit", "Down", "TabNext"] * 6 + ["Cancel"] * 6


@pytest.fixture(scope="module")
def shop():
    return saving.load(SAMPLES / "ForestShop")


def found(data, wanted):
    """JSON の中の、wanted を満たすもの。"""
    if isinstance(data, dict):
        if wanted(data):
            yield data
        data = data.values()
    if not isinstance(data, (str, int, float, bool, type(None))):
        for item in data:
            yield from found(item, wanted)


def test_only_two_calls_are_left():
    """お店のプログラムの仕事は、購入と装備の 2 つだけ。表示するものは、どれも渡さない。"""
    for file in ("Screens/Shop", "Dialogs/ConfirmBuy", "Dialogs/ConfirmEquip"):
        data = json.loads((SAMPLES / f"ForestShop/Scenes/{file}.json").read_text("utf-8"))
        calls = [item["name"] for item in found(data, lambda item: item.get("action") == "RuntimeCall")]
        assert calls == (["BuyGoods", "EquipGoods"] if file == "Screens/Shop" else [])
        assert not list(found(data, lambda item: item.get("action") == "Branch" or "key" in (item.get("data") or ()) and "from" not in item["data"] or "sampleItems" in item))


def test_nothing_to_fix(shop):
    """4 つの確認用データのすべてで、文が収まり、一覧が空の姿も確かめられる。"""
    errors, warnings, _ = queries.diagnose(shop)
    assert errors == [] and {item.code for item in warnings} == {"PROVISIONAL_ASSET"}
    assert set(shop.model.tests) == set(TESTS) and shop.model.project.data["testData"] == "Default"


@pytest.mark.parametrize("test", TESTS)
@pytest.mark.parametrize("result", RESULTS)
def test_never_stops(shop, test, result):
    """どの確認用データと結果でも、止まらずに、続けて操作できる。"""
    project = queries.using(shop, test)
    player = Player(project.model, (384, 216), rendering.images.painter(project).fonts, "Shop")
    player.settle()
    asked = []
    for name in KEYS:
        player.press(name)
        player.release(name)
        player.settle()
        while player.question:
            names = player.question.names
            asked.append(names)
            player.answer(result if result in names else "Equipped")
            player.settle()
        assert player.halted() is None, name
    bought = [item for item in player.log if item["action"] == "RuntimeCall" and item["name"] == "BuyGoods"]
    assert bool(bought) == (test != "Empty") and bool(asked) == (test in ("Default", "Long"))
    assert all(item["result"] == ("Bought" if test == "Poor" else result) for item in bought)
    assert test != "Poor" or player.source.tables.found["Player"].rows[0]["money"] == 50


def test_equipping_can_fail(shop):
    """装備できなかったときも、品の一覧に戻る。"""
    player = Player(shop.model, (384, 216), rendering.images.painter(shop).fonts, "Shop", state="ConfirmEquip", caller="GoodsList")
    player.settle()
    for name in ("Submit", "Submit"):
        player.press(name)
        player.release(name)
        player.settle()
    assert player.question.names == ["Equipped", "Failed"]
    player.answer("Failed")
    player.settle()
    assert player.top.common
    player.press("Cancel")
    player.release("Cancel")
    player.settle()
    assert player.screen.state == "GoodsList" and player.halted() is None


def test_choose_reaches_actions_started_while_waiting(shop):
    """待つ間に開いた確認の結果も、その前の操作の choose で指定できる。操作をすると、残りは捨てる。"""
    steps = [dict(do="Wait", until="Idle"), dict(do="Click", element="Goods", item=0, choose=["Equippable"]), dict(do="Wait", until="Idle"),
             dict(do="Click", element="Yes", choose=["Equipped"]), dict(do="Wait", until="Idle"), dict(do="Expect", state="ConfirmEquip"),
             dict(do="Click", element="Yes"), dict(do="Wait", until="Idle"), dict(do="Expect", state="GoodsList")]
    made = simulating.run(shop, dict(start="Shop", state="GoodsList", caller="Category", steps=steps))["steps"]
    assert [item["result"] for step in made for item in step["actions"] if item["action"] == "RuntimeCall"] == ["Equippable", "Equipped"]
    del steps[3]["choose"]
    with pytest.raises(Problems) as raised:
        simulating.run(shop, dict(start="Shop", state="GoodsList", caller="Category", steps=steps))
    assert "EquipGoods の結果" in raised.value.items[0].message
