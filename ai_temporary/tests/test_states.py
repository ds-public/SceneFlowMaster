"""シーンのステート。データ、一括操作、検証、遷移、描画、指示書。"""

import json
from pathlib import Path
import sys

from PIL import Image
import pytest

from scene_flow_master.adapters import json_io, runtime
from scene_flow_master.application import queries, rendering, saving
from scene_flow_master.cli import execute
from scene_flow_master.core import states
from scene_flow_master.core.problem import Problems
from scene_flow_master.core.stage import Stage
from sample import at, build, button, go
from test_operations import apply, refused, saved, screen
from test_player import IDLE, click, expect, failing, fade_in, hover, key, play, player_of, project, wait
from test_player import scene as scene_of
from test_player import screen as screen_of

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import make_state_shop  # noqa: E402

BACK = dict(action="ReturnState")


def call(state, **more):
    return dict(action="CallState", state=state, **more)


def goto(state, **more):
    return dict(action="GoToState", state=state, **more)


def state(id, shown=(), **more):
    return dict(id=id, elements={name: dict(show="Shown") for name in shown} | more.pop("elements", {}), **more)


def machine(*items, **more):
    return dict(initial=items[0]["id"], states=list(items)) | more


def pressed(name):
    """手順。name の入力で起きるきっかけ。"""
    return dict(do="Input", input=name)


def on(id, input, *actions):
    return dict(id=id, event="Input", input=input, actions=list(actions))


def codes(root):
    _, warnings, _ = queries.validate(saving.load(root))
    return sorted((item.code, item.place.get("value") or item.place.get("element")) for item in warnings)


@pytest.fixture(scope="module")
def shop(tmp_path_factory):
    """CLI だけで作った、ショップの例。"""
    return make_state_shop.make(tmp_path_factory.mktemp("Shop") / "Game")


# ---- ショップの例


def test_shop_from_start_to_end(shop):
    """メニューから、大カテゴリー、品、購入、装備と進み、戻る。"""
    last = play(
        shop, IDLE, expect(state="TopMenu", calls=[], states={"Shop": "TopMenu"}, focus="Buy"), key("Submit"), key("Submit"), IDLE,
        expect(state="LargeCategory", calls=["TopMenu"], focus="Large#0"), key("Down"), key("Submit"), IDLE,
        expect(state="ItemList", calls=["TopMenu", "LargeCategory"], focus="Goods#0"), key("Down"), key("Down"), key("Submit", choose=["買える"]), IDLE,
        expect(state="ConfirmBuy", calls=["TopMenu", "LargeCategory", "ItemList"], focus="BuyPanelYes"),
        # キャンセルのボタンへ移り、もう一度で戻る。品の位置は残る
        key("Cancel"), expect(focus="BuyPanelNo"), key("Cancel"), IDLE, expect(state="ItemList", calls=["TopMenu", "LargeCategory"], focus="Goods#2"),
        key("Submit", choose=["買える"]), IDLE, key("Submit", choose=["装備できる"]), IDLE,
        # Goto では、遷移元の記録を残す
        expect(state="ConfirmEquip", calls=["TopMenu", "LargeCategory", "ItemList"], focus="EquipPanelYes"), key("Submit"), IDLE,
        expect(state="ItemList", focus="Goods#2"), key("Cancel"), IDLE, expect(state="LargeCategory", focus="Large#1"), key("Cancel"), IDLE,
        expect(state="TopMenu", calls=[], focus="Buy"), key("Down"), key("Submit"), IDLE, expect(screen="Town", state=None, calls=[], states={}),
        key("Submit"), IDLE, expect(screen="Shop", state="TopMenu"))
    assert last["state"] == "TopMenu"


def test_shop_branches_and_inputs(shop):
    start = dict(state="ItemList")
    assert play(shop, IDLE, key("Submit"), key("Submit", choose=["所持金が足りない"]), expect(state="ItemList", toasts=[dict(slot=0, text="お金が足りません")]), **start)
    last = play(shop, IDLE, key("WearerNext"), **start)
    assert [item["name"] for item in last["actions"]] == ["WearerNext"]
    log = play(shop, IDLE, key("Submit"), key("Submit", choose=["買える"]), **start)["actions"]
    assert log[-1]["action"] == "CallState" and log[-1]["state"] == "ConfirmBuy"


def test_shop_output(shop):
    result = execute(["deploy", "--verify", "--project", str(shop)])
    assert result["success"], result
    files = runtime.files(shop)
    for name in ("TopMenu", "LargeCategory", "ItemList", "ConfirmBuy", "ConfirmEquip"):
        assert files[f"Images/States/Shop/{name}.png"]
    assert files["Images/Screens/Shop.png"] == files["Images/States/Shop/TopMenu.png"] != files["Images/States/Shop/ItemList.png"]
    assert files["Images/States/Shop.png"]
    data, readme = json.loads(files["Scenes/Screens/Shop.json"])["stateMachine"], files["README.md"].decode()
    assert data["initial"] == "TopMenu" and data["states"][2]["elements"]["Wearer"]["place"]["position"] == [-60, 0]
    assert "enter" in data["states"][2]["elements"]["Wearer"]["tweens"] and "exit" not in data["states"][2]["elements"]["Wearer"]["tweens"]
    assert "Images/States/Shop/ItemList.png" in readme and "| WearerNext | Shop / - / ItemList_Next |" in readme
    found = json.loads(files["Flow.json"])["stateTransitions"]
    assert [item["targets"] for item in found if item["state"] == "ConfirmEquip"] == [["ItemList"]] * 2


def test_shop_commands(shop, tmp_path):
    def run(*args):
        return execute([*map(str, args), "--project", str(shop)])
    flow = run("flow", "--states", "Shop")["data"]
    assert flow["initial"] == "TopMenu" and [item["id"] for item in flow["states"]][-1] == "ConfirmEquip"
    assert run("flow", "--states", "Town")["errors"][0]["code"] == "INVALID_ARGUMENT"
    assert run("flow", "--states", "Shop", "--from", "Town")["errors"][0]["code"] == "INVALID_ARGUMENT"
    assert run("render-flow", "--states", "Shop", "--output", tmp_path / "Flow.png")["success"]
    pictures = {}
    for name, more in (("TopMenu", ()), ("ConfirmBuy", ()), ("ConfirmBuy", ("--caller", "TopMenu"))):
        file = tmp_path / f"{len(pictures)}.png"
        assert run("render", "Shop", "--scene-state", name, *more, "--output", file)["success"]
        pictures[len(pictures)] = Image.open(file).tobytes()
    assert len(set(pictures.values())) == 3
    for wrong in (("Shop", "--scene-state", "Nothing"), ("Shop", "--scene-state", "ConfirmBuy", "--caller", "Nothing"), ("Town", "--scene-state", "TopMenu")):
        assert not run("render", *wrong, "--output", tmp_path / "Wrong.png")["success"]
    names = [item["id"] for item in run("rects", "Shop", "--scene-state", "TopMenu")["data"]["elements"]]
    assert "TopPanel" in names and "ListPanel" not in names
    assert "ListPanel" in [item["id"] for item in run("rects", "Shop")["data"]["elements"]]


# ---- 表示の決まり


def shape(root, scene, id, *calls):
    """示している部品の、操作を止めているかと、左下の位置。"""
    model = saving.load(root).model
    return {node.key: (node.frozen, tuple(round(value) for value in node.matrix[4:])) for node in Stage(model, states.settled(model.scenes[scene], id, calls), (384, 216)).walk()}


def test_show_rules(tmp_path):
    """ステートの指定、遷移元、共通、親の順に従う。"""
    inner = [button("In", []), button("Out", [])]
    parts = [dict(id="Box", type="Panel", rect=at(0, 0), children=inner), button("Always", []), button("Never", []), button("Off", [], visible=False)]
    root = project(tmp_path, {"Main": screen_of(*parts, stateMachine=machine(
        state("A", ["Box", "Off"], elements=dict(Out=dict(show="Hidden"))),
        state("B", elements=dict(Box=dict(show="Frozen"), In=dict(show="Shown"), Always=dict(show="Hidden"))),
        state("C", ["Never"], keepCaller=True), state("D", elements=dict(Always=dict(show="Shown")), keepCaller=True), common=dict(Always="Shown")))})

    def frozen(*args):
        return {name: found[0] for name, found in shape(root, "Main", *args).items()}
    assert frozen("A") == dict(Box=False, In=False, Always=False)
    assert frozen("B") == dict(Box=True, In=True, Out=True)
    # 遷移元がなければ、共通に従う。あれば、共通の部品も止める
    assert frozen("C") == dict(Always=False, Never=False)
    assert frozen("C", "A") == dict(Box=True, In=True, Always=True, Never=False)
    assert frozen("D", "A", "C") == dict(Box=True, In=True, Always=False, Never=True)


def test_place_and_tweens(tmp_path):
    """位置は書いた項目だけ、Tween は書いたほうだけを置き換える。"""
    part = button("Part", [], at(0, 0), tweens=dict(enter=[fade_in(0.1)], exit=[fade_in(0.2)]))
    right = dict(place=dict(anchorMin=[1, 0.5], anchorMax=[1, 0.5], position=[-20, 0]), tweens=dict(enter=[]))
    root = project(tmp_path, {"Main": screen_of(part, stateMachine=machine(
        state("A", ["Part"]), state("B", elements=dict(Part=dict(show="Shown", **right))), state("C", keepCaller=True)))})
    assert shape(root, "Main", "A")["Part"][1] == (172, 100) and shape(root, "Main", "B")["Part"][1] == (344, 100)
    # 残した表示は、遷移元の位置にある
    assert shape(root, "Main", "C", "B")["Part"] == (True, (344, 100))
    found = states.settled(saving.load(root).model.scenes["Main"], "B").data["elements"][0]["tweens"]
    assert found["enter"] == [] and len(found["exit"]) == 1


def test_hidden_keeps_the_arrangement(tmp_path):
    boxes = [button(name, []) for name in ("One", "Two")]
    root = project(tmp_path, {"Main": screen_of(dict(id="Row", type="Panel", arrange="Horizontal", rect=dict(sizeDelta=[200, 20]), children=boxes),
                                                stateMachine=machine(state("A", ["Row"]), state("B", ["Row"], elements=dict(One=dict(show="Hidden")))))})
    assert shape(root, "Main", "A")["Two"] == shape(root, "Main", "B")["Two"] and "One" not in shape(root, "Main", "B")


# ---- 遷移


def sides(tmp_path, overlap=False, **more):
    """Left、Right と、どちらのステートでも示す Stay。Move は、ステートで位置が変わる。"""
    fades = lambda enter, leave: dict(enter=[fade_in(enter)], exit=[fade_in(leave)])
    parts = [button("Left", [], at(-100, 0), tweens=fades(0.1, 0.2)), button("Right", [], at(100, 0), tweens=fades(0.3, 0.1)),
             button("Stay", [], at(0, 60), tweens=fades(1, 1)), button("Move", [], at(0, 0), tweens=fades(0.2, 0.1)), button("Quick", [], at(0, -60))]
    return project(tmp_path, {"Main": screen_of(*parts, triggers=[on("Next", "Menu", goto("B", overlap=overlap))], stateMachine=machine(
        state("A", ["Left", "Quick", "Move"]), state("B", ["Right"], elements=dict(Move=dict(show="Shown", place=dict(position=[50, 0])))), common=dict(Stay="Shown"), **more))})


def moments(root, *times):
    """遷移を始めてからの時刻ごとの、{部品: (横の位置, 不透明度)}。"""
    player, found, before = player_of(saving.load(root)), [], 0
    player.settle()
    player.press("Menu")
    for time in times:
        player.advance(time - before)
        before = time
        stage = player.views()[0].stage
        found.append({node.key: (round(node.matrix[4]), round(node.opacity, 2)) for node in stage.walk()})
    return player, found


def test_leave_then_enter(tmp_path):
    player, (start, half, moved, waiting, entering, done) = moments(sides(tmp_path), 0, 50, 100, 199, 250, 500)
    assert start.keys() == {"Left", "Stay", "Move"}  # Tween のない Quick は、すぐに消える
    assert half["Stay"] == (172, 1) and 0 < half["Move"][1] < 1 and half["Move"][0] == 172
    assert moved.keys() == waiting.keys() == {"Left", "Stay"}  # Move は、自分の消失が終わると消える
    assert entering.keys() == {"Right", "Stay", "Move"} and entering["Move"][0] == 222 and 0 < entering["Right"][1] < 1
    assert done["Right"][1] == 1 and player.idle and player.screen.state == "B"
    assert player.operable


def test_overlap(tmp_path):
    player, (half, moving, late, done) = moments(sides(tmp_path, True), 50, 150, 250, 300)
    # 位置が変わる部品だけは、消えてから現れる
    assert half.keys() == {"Left", "Right", "Stay", "Move"} and half["Move"][0] == 172
    assert moving.keys() == half.keys() and moving["Move"][0] == 222
    assert late.keys() == {"Right", "Stay", "Move"} and player.idle and done["Right"][1] == 1


def test_first_state_and_leaving(tmp_path):
    """入ったときは最初のステートの部品だけが、出るときは今のステートの部品だけが動く。"""
    parts = [button("Left", [goto("B")], at(-100, 0), tweens=dict(enter=[fade_in(0.1)], exit=[fade_in(0.1)])),
             button("Right", [go("End")], at(100, 0), tweens=dict(enter=[fade_in(0.4)], exit=[fade_in(0.5)]))]
    root = project(tmp_path, {"Main": screen_of(*parts, stateMachine=machine(state("A", ["Left"]), state("B", ["Right"]))), "End": screen_of()})
    player = player_of(saving.load(root))
    assert [node.key for node in player.stage(player.screen).walk()] == ["Left"]
    player.advance(100)
    assert player.operable
    last = play(root, IDLE, click("Left"), IDLE, click("Right"), wait(0.49), expect(screen="Main"), wait(0.01), expect(screen="End"))
    assert last["states"] == {}


def small(tmp_path, *items, triggers=(), **more):
    """ステートごとに、その名前のボタンを示すシーン。"""
    names = [item["id"] for item in items]
    for item in items:
        item["elements"] = {f"Key{item['id']}": dict(show="Shown")} | item["elements"]
    parts = [button(f"Key{name}", [], at(0, 40 * index - 60)) for index, name in enumerate(names)]
    return project(tmp_path, {"Main": screen_of(*parts, triggers=list(triggers), stateMachine=machine(*items, **more)), "Next": screen_of(button("Back", [dict(action="GoBack")]))})


def test_call_stack(tmp_path):
    """Goto の行き先が記録にあれば、そこまで取り除く。clearCalls なら、すべて消す。"""
    root = small(tmp_path, state("A", triggers=[on("A1", "Menu", call("B"))]), state("B", triggers=[on("B1", "Menu", call("C"))]),
                 state("C", triggers=[on("C1", "Menu", goto("B")), on("C2", "TabNext", goto("D", clearCalls=True)), on("C3", "TabPrevious", goto("D"))]),
                 state("D", triggers=[on("D1", "Cancel", BACK), on("D2", "Menu", goto("D"))]))
    to_c = IDLE, pressed("Menu"), IDLE, pressed("Menu"), IDLE, expect(state="C", calls=["A", "B"])
    play(root, *to_c, pressed("Menu"), IDLE, expect(state="B", calls=["A"]))
    play(root, *to_c, pressed("TabNext"), IDLE, expect(state="D", calls=[]), pressed("Cancel"), IDLE, expect(state="D"))
    play(root, *to_c, pressed("TabPrevious"), IDLE, pressed("Menu"), IDLE, expect(state="D", calls=["A", "B"]), pressed("Cancel"), IDLE, expect(state="B", calls=["A"]))


def test_too_many_calls(tmp_path):
    root = small(tmp_path, state("A", triggers=[dict(id="A1", event="Timer", seconds=0.1, actions=[call("B")])]), state("B", triggers=[dict(id="B1", event="Timer", seconds=0.1, actions=[call("A")])]))
    assert failing(root, wait(2)) == [("INVALID_VALUE", 0)]


def test_following_actions(tmp_path):
    """後の動作は、移った直後に実行し、戻っても続きは実行しない。"""
    root = small(tmp_path, state("A", triggers=[on("A1", "Menu", call("B"), dict(action="ShowToast", text="移りました"))]),
                 state("B", triggers=[on("B1", "Cancel", BACK), dict(id="B2", event="Shown", actions=[dict(action="RuntimeCall", name="Ready")])]))
    log = play(root, IDLE, pressed("Menu"))["actions"]
    assert [item["action"] for item in log] == ["CallState", "ShowToast", "RuntimeCall"]
    assert [item["action"] for item in play(root, IDLE, pressed("Menu"), pressed("Cancel"))["actions"]] == ["ReturnState"]


def test_state_triggers(tmp_path):
    """ステートのきっかけを先に調べ、離れると、タイマーを取り消す。"""
    note = lambda name: dict(action="RuntimeCall", name=name)
    root = small(tmp_path, state("A", triggers=[dict(id="A1", event="Timer", seconds=1, actions=[note("Late")]), on("A2", "TabNext", note("Own")), on("A3", "Menu", goto("B")),
                                                dict(id="A4", event="RuntimeEvent", name="Sign", actions=[note("First")])]), state("B"),
                 triggers=[on("All", "TabNext", note("Shared")), dict(id="Sign", event="RuntimeEvent", name="Sign", actions=[note("Second")])])

    def called(*steps):
        return [item.get("name") for item in play(root, IDLE, *steps)["actions"] if item["action"] == "RuntimeCall"]
    assert called(pressed("TabNext")) == ["Own"] and called(dict(do="RuntimeEvent", name="Sign")) == ["First", "Second"]
    assert called(wait(1)) == ["Late"] and called(pressed("Menu"), wait(2)) == []
    assert called(pressed("Menu"), pressed("TabNext")) == ["Shared"]


@pytest.mark.parametrize("way", ["Initial", "Last"])
def test_go_back(tmp_path, way):
    root = small(tmp_path, state("A", triggers=[on("A1", "Menu", call("B"))]), state("B", triggers=[on("B1", "Menu", go("Next"))]), onReturn=way)
    last = play(root, IDLE, pressed("Menu"), IDLE, pressed("Menu"), IDLE, expect(screen="Next"), click("Back"), IDLE)
    assert (last["state"], last["calls"]) == (("A", []) if way == "Initial" else ("B", ["A"]))


def test_frozen_parts(tmp_path):
    """操作を止めた部品は、見た目を変えず、ポインターもカーソルも使えない。後ろへも通さない。"""
    parts = [button("Behind", [dict(action="Quit")], at(0, 0)), button("Front", [dict(action="Quit")], at(0, 0)), button("Free", [goto("A")], at(0, 60)),
             dict(id="Slide", type="Slider", rect=at(0, -60))]
    root = project(tmp_path, {"Main": screen_of(*parts, stateMachine=machine(
        state("A", ["Behind", "Free"]), state("B", ["Behind", "Free"], elements=dict(Front=dict(show="Frozen"), Slide=dict(show="Frozen")))))})
    for step in (click("Front"), dict(do="Drag", element="Slide", by=[10, 0]), dict(do="SetValue", element="Slide", value=0.5)):
        last = play(root, IDLE, step, state="B")
        assert last["result"] == "Blocked" and not last["ended"]
    assert play(root, IDLE, hover("Front"), state="B")["result"] == "Unused"
    player = player_of(saving.load(root), state="B")
    player.settle()
    assert all("Disabled" not in node.states for node in player.stage(player.screen).walk())
    assert {spot.key for spot in player._spots()} == {"Behind", "Free"}


def test_focus_rules(tmp_path):
    """前の位置、指定、今の位置の順に選ぶ。"""
    parts = [button("Top", [], at(0, 60)), button("Keep", [], at(0, 0)), button("Low", [], at(0, -60))]
    root = project(tmp_path, {"Main": screen_of(*parts, triggers=[on("N", "Menu", goto("B")), on("P", "TabNext", goto("A")), on("Q", "TabPrevious", goto("C"))],
                                                focus=dict(initial="Top"), stateMachine=machine(
        state("A", ["Top", "Keep", "Low"]), state("B", ["Top", "Keep", "Low"], focus=dict(initial="Low", remember=False)), state("C", ["Top", "Keep"])))})
    play(root, IDLE, expect(focus="Top"), key("Down"), key("Down"), expect(focus="Keep"), pressed("TabPrevious"), IDLE, expect(focus="Keep"),
         pressed("Menu"), IDLE, expect(focus="Low"), pressed("TabPrevious"), IDLE, expect(focus="Keep"),
         pressed("Menu"), IDLE, key("Up"), pressed("TabNext"), IDLE, expect(focus="Keep"), pressed("Menu"), IDLE, expect(focus="Low"))


def test_layout_and_dialog(tmp_path):
    """レイアウトとダイアログも、独立したステートを持てる。スクリーンの上書きは、スクリーンのステートを移る。"""
    pair = lambda: machine(state("A", ["One"]), state("B", ["Two"]))
    layer = scene_of("Layout", button("One", [goto("B")], at(-100, 60)), button("Two", [goto("A")], at(-100, 0)), stateMachine=pair())
    talk = scene_of("Dialog", button("One", [goto("B")], at(0, 20)), button("Two", [dict(action="CloseDialog")], at(0, -20)), stateMachine=pair())
    main = screen_of(button("Ask", [dict(action="OpenDialog", dialog="Talk")], at(100, 0)), button("Other", [], at(100, 60)), layouts=[dict(layout="Layer", initial=True, overrides={"Two_Click": [goto("End")]})],
                     stateMachine=machine(state("Begin", ["Ask"]), state("End", ["Other"])))
    root = project(tmp_path, {"Main": main, "Layer": layer, "Talk": talk})
    play(root, IDLE, click("Layer/One"), IDLE, expect(state="Begin", states=dict(Main="Begin", Layer="B")), click("Ask"), IDLE,
         expect(states=dict(Main="Begin", Layer="B", Talk="A")), click("Talk/One"), IDLE, expect(states=dict(Main="Begin", Layer="B", Talk="B")),
         click("Talk/Two"), IDLE, click("Layer/Two"), IDLE, expect(state="End", states=dict(Main="End", Layer="B")))
    assert play(root, IDLE, start="Talk", state="B")["state"] == "B"
    found = queries.flow(saving.load(root))["stateTransitions"]
    assert dict(scene="Main", source="Layer", trigger="Two_Click", targets=["End"]).items() <= next(item for item in found if item["state"] == "Begin" and item["source"] == "Layer").items()


def test_cancel_and_guides(tmp_path):
    """使えないキャンセルのボタンは、指定がないものとし、残した図柄は変えない。"""
    guide = dict(id="Icon", type="InputGuide", button="Back", rect=at(60, 0))
    root = project(tmp_path, {"Main": screen_of(button("Back", [dict(action="Quit")], at(0, 0)), guide, button("No", [BACK], at(0, 60)), cancelElement="Back", stateMachine=machine(
        state("A", ["Back", "Icon"], triggers=[on("A1", "Menu", call("B"))]), state("B", ["No"], keepCaller=True, triggers=[on("B1", "Cancel", BACK)]),
        state("C", ["No"], cancelElement="No", guides=[dict(input="Menu")]))) })
    play(root, IDLE, pressed("Menu"), IDLE, pressed("Cancel"), IDLE, expect(state="A", ended=False), pressed("Cancel"), expect(ended=True))
    model = saving.load(root).model
    first, second = (Stage(model, states.settled(model.scenes["Main"], *args), (384, 216)).find("Icon").element["icon"] for args in (("A",), ("B", ("A",))))
    assert first == second is not None
    last = states.settled(model.scenes["Main"], "C").data
    assert last["cancelElement"] == "No" and last["guides"][0]["input"] == "Menu"


# ---- 一括操作


@pytest.fixture
def root(tmp_path):
    return build(tmp_path / "Game")


def prepared(root):
    apply(root, dict(op="AddElement", scene="Shop", element=button("Ask", [call("Sure")], at(0, 90))), dict(op="CreateState", scene="Shop", id="First", keepShown=True),
          dict(op="CreateState", scene="Shop", id="Sure", values=dict(name="確認", keepCaller=True)),
          dict(op="SetTrigger", scene="Shop", state="Sure", trigger=on("Sure_Cancel", "Cancel", BACK)))
    return lambda: screen(root, "Shop")["stateMachine"]


def test_state_operations(root):
    now = prepared(root)
    assert now()["initial"] == "First" and now()["common"] == dict(Tab="Shown", Item="Shown", Ask="Shown")
    apply(root, dict(op="SetStateElements", scene="Shop", elements=dict(Item=None)),
          dict(op="SetStateElements", scene="Shop", state="First", elements=dict(Item="Shown", Tab=dict(place=dict(position=[1, 2])))))
    assert now()["common"] == dict(Tab="Shown", Ask="Shown")
    assert now()["states"][0]["elements"] == dict(Item=dict(show="Shown"), Tab=dict(place=dict(position=[1, 2])))
    apply(root, dict(op="SetStateElements", scene="Shop", state="First", elements=dict(Tab=dict(place=None))))
    assert now()["states"][0]["elements"] == dict(Item=dict(show="Shown"))
    apply(root, dict(op="RenameState", scene="Shop", id="Sure", to="Confirm"), dict(op="RenameElement", scene="Shop", id="Item", to="Goods"),
          dict(op="SetState", scene="Shop", id="Confirm", values=dict(memo="説明")), dict(op="DuplicateState", scene="Shop", id="Confirm", to="Again"),
          dict(op="MoveState", scene="Shop", id="Again", index=0), dict(op="SetStateMachine", scene="Shop", values=dict(onReturn="Last")))
    assert [item["id"] for item in now()["states"]] == ["Again", "First", "Confirm"] and now()["onReturn"] == "Last"
    assert now()["states"][1]["elements"] == dict(Goods=dict(show="Shown")) and now()["states"][2]["memo"] == "説明"
    assert now()["states"][0]["triggers"][0]["id"] == "Sure_Cancel_2"
    assert next(item for item in screen(root, "Shop")["elements"] if item["id"] == "Ask")["interactions"][0]["actions"] == [call("Confirm")]
    # 複製にも指定を引き継ぎ、削除すると除く
    apply(root, dict(op="DuplicateElement", scene="Shop", id="Goods", to="More"), dict(op="DeleteElement", scene="Shop", id="Goods"))
    assert now()["states"][1]["elements"] == dict(More=dict(show="Shown"))
    apply(root, dict(op="DeleteState", scene="Shop", id="Again"), dict(op="DeleteTrigger", scene="Shop", trigger="Sure_Cancel"))
    assert [item["id"] for item in now()["states"]] == ["First", "Confirm"] and "triggers" not in now()["states"][1]
    apply(root, dict(op="DeleteElement", scene="Shop", id="Ask"), dict(op="SetStateMachine", scene="Shop", values=None), confirm=True)
    assert "stateMachine" not in screen(root, "Shop")


def test_state_positions(root):
    prepared(root)
    apply(root, dict(op="ArrangeStates", scene="Shop"))
    nodes = saved(root, "FlowView.json")["stateNodes"]["Shop"]
    assert nodes["First"]["position"] == [0, 0] and nodes["Sure"]["position"][0] > 240
    apply(root, dict(op="SetStatePosition", scene="Shop", id="Sure", position=[5, 6]), dict(op="RenameState", scene="Shop", id="Sure", to="Last"), dict(op="RenameScene", id="Shop", to="Store"))
    assert saved(root, "FlowView.json")["stateNodes"] == dict(Store=dict(First=dict(position=[0, 0]), Last=dict(position=[5, 6])))


def test_refused_operations(root):
    prepared(root)
    state_of = dict(scene="Shop", state="First")
    for item, code in (
            (dict(op="DeleteState", scene="Shop", id="First"), "REFERENCE_IN_USE"), (dict(op="DeleteState", scene="Shop", id="Sure"), "REFERENCE_IN_USE"),
            (dict(op="SetStateMachine", scene="Shop", values=None), "REFERENCE_IN_USE"), (dict(op="SetStateMachine", scene="Shop", values=dict(initial="X")), "UNKNOWN_ID"),
            (dict(op="CreateState", scene="Shop", id="first"), "DUPLICATE_ID"), (dict(op="SetState", scene="Shop", id="X", values={}), "UNKNOWN_ID"),
            (dict(op="SetState", scene="Shop", id="First", values=dict(elements={})), "INVALID_VALUE"), (dict(op="SetState", scene="Title", id="First", values={}), "INVALID_VALUE"),
            (dict(op="SetStateElements", **state_of, elements=dict(X="Shown")), "UNKNOWN_ID"), (dict(op="SetStateElements", **state_of, elements=dict(Tab="Gone")), "INVALID_VALUE"),
            (dict(op="SetStateElements", scene="Shop", elements=dict(Tab=dict(show="Shown"))), "INVALID_VALUE"),
            # 大きさが変わるアンカー
            (dict(op="SetStateElements", **state_of, elements=dict(Tab=dict(place=dict(anchorMin=[0, 0], anchorMax=[1, 0])))), "INVALID_VALUE"),
            (dict(op="SetTrigger", **state_of, trigger=on("Sure_Cancel", "Menu")), "DUPLICATE_ID")):
        assert refused(root, item)["code"] == code, item
    apply(root, dict(op="Lock", scene="Shop", element="Tab"))
    assert refused(root, dict(op="SetStateElements", **state_of, elements=dict(Tab="Hidden")))["code"] == "ELEMENT_LOCKED"


# ---- 検証


def test_state_problems(tmp_path):
    parts = [button("Go", [call("B")], at(0, 0)), button("Lost", [dict(action="Quit")], at(0, 60))]
    root = project(tmp_path, {"Main": screen_of(*parts, stateMachine=machine(
        state("A", ["Go"], triggers=[on("A1", "Menu", goto("C")), on("A2", "Cancel", BACK)]), state("B", ["Go"]), state("C", ["Go"], keepCaller=True), state("D", ["Go"]),
        state("E", triggers=[on("E1", "Cancel", goto("D"))])))})
    found = codes(root)
    assert {("UNREACHABLE_STATE", "D"), ("UNREACHABLE_STATE", "E"), ("CALLER_NOT_FOUND", "C"), ("NEVER_SHOWN", "Lost"), ("RETURN_WITHOUT_CALL", "A")} <= set(found)
    assert [item for item in found if item[0] == "NO_STATE_EXIT"] == [("NO_STATE_EXIT", "B")] and ("UNREACHABLE_STATE", "B") not in found


def test_unknown_states(tmp_path):
    root = project(tmp_path, {"Main": screen_of(button("Go", [call("X"), dict(action="Quit")]), stateMachine=machine(state("A", ["Go"]))), "Plain": screen_of(button("Go", [goto("A")]))})
    errors, _, _ = queries.validate(saving.load(root))
    assert [(item.code, item.place["scene"], item.place["value"]) for item in errors] == [("UNKNOWN_ID", "Main", "X"), ("UNKNOWN_ID", "Plain", "A")]


def test_checks_for_each_state(tmp_path):
    """はみ出し、届かない部品、入力の図柄は、示しているステートごとに調べる。"""
    stuck = dict.fromkeys(("up", "down", "left", "right"), "None")
    parts = [button("One", [dict(action="Quit")], at(0, 40), navigation=stuck), button("Two", [goto("A")], at(0, 0)), button("Far", [goto("B")], at(0, -40), input="Menu")]
    root = project(tmp_path, {"Main": screen_of(*parts, stateMachine=machine(
        state("A", ["One", "Far"]), state("B", ["Two", "One"], elements=dict(One=dict(show="Shown", place=dict(position=[500, 0]))), focus=dict(initial="One"))))})
    found = codes(root)
    assert ("OUT_OF_SCREEN", "One") in found and ("NO_GUIDE", "Menu") in found and ("UNREACHABLE_FOCUS", "Two") in found


def test_cancel_overlap(tmp_path):
    """どのステートでも使われないものだけを知らせる。"""
    parts = [button("Back", [dict(action="Quit")]), button("Next", [goto("B")], at(0, 60))]
    shared = dict(triggers=[on("T", "Cancel", dict(action="Quit"))], cancelElement="Back")
    both = project(tmp_path / "Both", {"Main": screen_of(*parts, **shared, stateMachine=machine(state("A", ["Back", "Next"]), state("B", ["Back"])))})
    one = project(tmp_path / "One", {"Main": screen_of(*parts, **shared, stateMachine=machine(state("A", ["Back", "Next"]), state("B", ["Next"])))})
    assert "CANCEL_OVERLAP" in dict(codes(both)) and "CANCEL_OVERLAP" not in dict(codes(one))
