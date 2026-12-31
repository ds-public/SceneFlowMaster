"""プレビューの進行、Tween、simulate、カーソルで届かない部品の検証。"""

import json
from pathlib import Path
import re

from PIL import Image
import pytest

from sample import RECT, at, build, button, dialog, go
from scene_flow_master.adapters import images
from scene_flow_master.application import queries, saving, simulating
from scene_flow_master.cli import execute
from scene_flow_master.core import layout, tweening
from scene_flow_master.core.easing import EASES, ease
from scene_flow_master.core.player import Player
from scene_flow_master.core.problem import Problem, Problems
from scene_flow_master.core.stage import Stage

RED, GREEN = "#FFFF0000", "#FF00FF00"
IDLE = dict(do="Wait", until="Idle")


def wait(seconds):
    return dict(do="Wait", seconds=seconds)


def click(element, **more):
    return dict(do="Click", element=element, **more)


def key(name, **more):
    return dict(do="Input", input=name, **more)


def hover(element=None):
    return dict(do="Hover", **(dict(element=element) if element else {}))


def expect(**items):
    return dict(do="Expect", **items)


def screen(*items, **more):
    return dict(type="Screen", formatVersion=1, elements=list(items)) | more


def scene(kind, *items, **more):
    return dict(type=kind, formatVersion=1, elements=list(items)) | more


def close(result=None):
    return dict(action="CloseDialog", result=result)


def fade_in(seconds, **more):
    return dict(property="opacity", value=0, duration=seconds, **more)


NO_FADE = dict(enabled=False)
STILL = dict(enter=[], exit=[])


def project(tmp_path, scenes, **settings):
    """決めたシーンだけのプロジェクト。既定ではフェードを入れない。"""
    def change(files):
        for name in [name for name in files if name.startswith("Scenes/")]:
            del files[name]
        files["Game.sfm.json"] |= dict(startScreen=next(iter(scenes)), fade=NO_FADE) | settings
        for id, data in scenes.items():
            files[f"Scenes/{data['type']}s/{id}.json"] = data
    return build(tmp_path / "Game", change)


def player_of(loaded, **more):
    return Player(loaded.model, (384, 216), images.painter(loaded).fonts, **more)


def script(*steps, **more):
    return json.dumps(dict(type="SimulationScript", formatVersion=1, steps=steps, **more), ensure_ascii=False).encode()


def play(root, *steps, output=None, **more):
    """最後の手順の結果。"""
    return simulating.run(saving.load(root), simulating.read(script(*steps, **more)), output)["steps"][-1]


def failing(root, *steps, **more):
    with pytest.raises(Problems) as caught:
        play(root, *steps, **more)
    return [(item.code, item.place.get("operation")) for item in caught.value.items]


# ---- イージングと Tween

def table():
    text = (Path(__file__).resolve().parents[2] / "documents/06-Easing.md").read_text("utf-8").split("## 3.")[1]
    return {row[0]: list(map(float, row[1:])) for row in re.findall(r"^\| (\w+)" + r" \| (-?[\d.]+)" * 5 + r" \|$", text, re.M) if row[0] != "Ease"}


def test_easing_matches_table():
    wanted = table()
    assert set(wanted) == set(EASES) and len(EASES) == 32
    for name, values in wanted.items():
        assert ease(name, 0) == 0 and ease(name, 1) == 1
        for progress, value in zip((0.125, 0.25, 0.5, 0.75, 0.875), values):
            assert abs(ease(name, progress) - value) <= 1e-6, name


def test_tween_values():
    items = [("A", dict(enter=[
        dict(property="position", offset=[0, -40], delay=0.1, duration=0.2, ease="Linear"), dict(property="scale", value=[0, 2], delay=0, duration=0.1, ease="Linear"),
        dict(property="color", value="#00FF0000", delay=0, duration=0.1, ease="Linear")], exit=[fade_in(0.2, delay=0, ease="Linear")]))]
    assert tweening.length(items, "enter") == 300 and tweening.length(items, "exit") == 200
    assert tweening.pose(items, "enter", 50)["A"] == dict(position=(0, -40), scale=(0.5, 1.5), color="#80FF8080")
    assert tweening.pose(items, "enter", 200)["A"] == dict(position=(0, -20))
    assert tweening.pose(items, "enter", 300) == {}
    # 途中の姿から消失する。消失の指定がない項目は、その姿のままとする
    assert tweening.pose(items, "exit", 100, {"A": dict(position=(0, -20), opacity=0.8)})["A"] == dict(position=(0, -20), opacity=0.4)


def test_step_and_zero_duration():
    items = [("A", dict(enter=[dict(property="rotation", offset=90, delay=0.1, duration=0, ease="Linear")], exit=[]))]
    assert tweening.pose(items, "enter", 99) == {"A": dict(rotation=90)} and tweening.pose(items, "enter", 100) == {}


# ---- 切り替え

def plate(id, color, tweens=None, **more):
    return dict(id=id, type="Panel", rect=dict(sizeDelta=[100, 100]), styleOverrides=dict(Normal=dict(background=color)), tweens=tweens or {}, **more)


def moving(tmp_path, **fade):
    """A は消失 0.1 秒、B は出現 0.1 秒。フェードは 0.2、0.05、0.2 秒。"""
    tweens = lambda phase: {phase: [fade_in(0.1)]}
    return project(tmp_path, dict(
        A=screen(plate("P", RED, tweens("exit")), button("Go", [go("B")], at(0, 80)), background="#FF0000FF"),
        B=screen(plate("P", GREEN, tweens("enter")), background="#FFFFFFFF")),
        fade=dict(dict(enabled=True, color="#FF000000", out=0.2, hold=0.05), overlapTween=False) | {"in": 0.2} | fade)


# 時刻ごとの、中央と左下の色。A は赤と青、B は緑と白
SWITCH = {
    "フェードあり": ({}, 0.65, {
        0: ("A", (255, 0, 0), (0, 0, 255)), 50: ("A", (128, 0, 128), (0, 0, 255)), 100: ("A", (0, 0, 255), (0, 0, 255)),
        200: ("A", (0, 0, 128), (0, 0, 128)), 299: ("A", (0, 0, 1), (0, 0, 1)), 300: ("B", (0, 0, 0), (0, 0, 0)), 350: ("B", (0, 0, 0), (0, 0, 0)),
        450: ("B", (128, 128, 128), (128, 128, 128)), 550: ("B", (255, 255, 255), (255, 255, 255)), 600: ("B", (128, 255, 128), (255, 255, 255)),
        650: ("B", (0, 255, 0), (255, 255, 255))}),
    "同時": (dict(overlapTween=True), 0.45, {
        50: ("A", (96, 0, 96), (0, 0, 191)), 100: ("A", (0, 0, 128), (0, 0, 128)), 200: ("B", (0, 0, 0), (0, 0, 0)), 250: ("B", (0, 0, 0), (0, 0, 0)),
        300: ("B", (32, 64, 32), (64, 64, 64)), 350: ("B", (0, 128, 0), (128, 128, 128)), 450: ("B", (0, 255, 0), (255, 255, 255))}),
    "フェードなし": (dict(enabled=False), 0.25, {
        50: ("A", (128, 0, 128), (0, 0, 255)), 100: ("B", (255, 255, 255), (255, 255, 255)), 150: ("B", (255, 255, 255), (255, 255, 255)),
        200: ("B", (128, 255, 128), (255, 255, 255)), 250: ("B", (0, 255, 0), (255, 255, 255))}),
}


@pytest.mark.parametrize("fade, end, wanted", SWITCH.values(), ids=SWITCH)
def test_switch_at_each_moment(tmp_path, fade, end, wanted):
    root = moving(tmp_path, **fade)
    steps, now = [IDLE, click("Go")], 0
    for time in wanted:
        steps += [wait((time - now) / 1000), dict(do="Capture", file=f"{time}.png")]
        now = time
    result = simulating.run(saving.load(root), simulating.read(script(*steps)), tmp_path / "Out")["steps"]
    for time, (name, center, corner) in wanted.items():
        found = next(step for step in result if step.get("output", "").endswith(f"{time}.png"))
        assert found["screen"] == name, time
        with Image.open(found["output"]) as image:
            for point, color in (((192, 108), center), ((2, 213), corner)):
                assert all(abs(a - b) <= 2 for a, b in zip(image.getpixel(point), color)), (time, point, image.getpixel(point), color)
    assert play(root, IDLE, click("Go"), IDLE)["time"] == end


@pytest.mark.parametrize("fade, hidden", [({}, (150, 299, 320, 540)), (dict(overlapTween=True), (50, 200, 230, 440)), (dict(enabled=False), ())], ids=["順", "同時", "フェードなし"])
def test_cursor_is_hidden_behind_fade(tmp_path, fade, hidden):
    tweens = lambda phase: {phase: [fade_in(0.1)]}
    part = lambda target, phase: screen(button("Go", [go(target)], tweens=tweens(phase)))
    root = project(tmp_path, dict(A=part("B", "exit"), B=part("A", "enter")),
                   fade=dict(dict(enabled=True, color="#FF000000", out=0.2, hold=0.05), overlapTween=False) | {"in": 0.2} | fade)
    steps, now = [IDLE, key("Submit"), wait(0.05), key("Submit")], 0
    times = sorted({20, 1000, *hidden})
    for time in times:
        steps.append(wait((time - now) / 1000))
        now = time
    result = simulating.run(saving.load(root), simulating.read(script(*steps)), tmp_path / "Out")["steps"]
    shown = {time: step["cursor"] for time, step in zip(times, result[-len(times):])}
    if not fade.get("overlapTween"):
        # 消失の間は、まだ覆っていない
        assert shown[20]
    assert shown[1000] and result[-1]["screen"] == "B"
    assert not any(shown[time] for time in hidden)
    # 位置は残る
    assert all(step["focus"] for step in result[-len(times):])


def test_action_fade_overrides_project(tmp_path):
    root = project(tmp_path, dict(A=screen(button("Go", [go("B", fade=dict(enabled=True, hold=1))])), B=screen()), fade=dict(enabled=False, out=0.1) | {"in": 0.2})
    assert play(root, click("Go"), IDLE)["time"] == 1.3


def test_operations_are_refused_while_moving(tmp_path):
    root = moving(tmp_path)
    assert play(root, click("Go"), wait(0.05), click("Go"))["result"] == "Blocked"
    assert play(root, click("Go"), wait(0.05), key("Submit"), key("Submit"))["result"] == "Blocked"


def test_kept_layout_stays_and_uses_new_override(tmp_path):
    footer = scene("Layout", button("Back", [dict(action="GoBack")], at(0, -80), tweens=dict(enter=[fade_in(1)], exit=[fade_in(1)])),
                   triggers=[dict(id="In", event="Shown", actions=[dict(action="ShowToast", text="T")])])
    use = dict(layout="Footer", initial=True)
    root = project(tmp_path, dict(A=screen(button("Go", [go("B")]), layouts=[use]), B=screen(layouts=[use | dict(overrides={"Back_Click": [go("C")]})]), C=screen(),
                                  Footer=footer), toast=dict(slots={"0": dict(duration=0.1, tweens=STILL)}))
    steps = simulating.run(saving.load(root), simulating.read(script(IDLE, wait(1), click("Go"), IDLE, click("Back"), IDLE)))["steps"]
    # 残ったレイアウトは動かず、Shown も繰り返さない
    assert (steps[3]["time"], steps[3]["screen"], steps[3]["layouts"]) == (2, "B", ["Footer"]) and not steps[3]["actions"] + steps[2]["actions"][1:]
    assert (steps[5]["time"], steps[5]["screen"], steps[5]["layouts"], steps[5]["history"]) == (3, "C", [], ["A", "B"])


# ---- ダイアログ

T = dict(slot=0, text="T")


def talking(tmp_path):
    ask = dict(dialog("D1"), results={"Yes": [dict(action="PlaySe", asset="Decide"), dict(action="OpenLayout", layout="L")]})
    return project(tmp_path, dict(
        A=screen(button("Open", [ask, dict(action="ShowToast", text="T")], at(0, 80)), button("Go", [go("B")], at(80, 80)),
                 layouts=[dict(layout="L")], triggers=[dict(id="Slow", event="Timer", seconds=5, actions=[go("B")])]),
        B=screen(button("Back", [dict(action="GoBack")], at(0, 80))), L=scene("Layout"),
        D1=scene("Dialog", button("Yes", [close("Yes")], at(-60, 0)), button("No", [close()], at(60, 0)), button("More", [dialog("D2")], at(0, 40)),
                 results=[dict(id="Yes"), dict(id="Never")], cancelResult="Never", tweens=dict(enter=[fade_in(0.1)], exit=[fade_in(0.2)])),
        D2=scene("Dialog", button("Shut", [close()], at(-60, -40)), button("All", [dict(action="CloseAllDialogs")], at(60, -40)),
                 button("Leave", [go("B")], at(0, -80)))), toast=dict(slots={"0": dict(duration=1, tweens=STILL)}))


def test_dialog_stack(tmp_path):
    root = talking(tmp_path)
    into = IDLE, click("Open"), IDLE
    assert play(root, *into)["dialogs"] == ["D1"] and play(root, *into)["time"] == 0.1
    assert play(root, *into, click("More"), IDLE)["dialogs"] == ["D1", "D2"]
    # 背後のダイアログは操作できず、閉じると 1 つ手前に戻る
    assert play(root, *into, click("More"), IDLE, dict(do="Click", position=[252, 108]))["dialogs"] == ["D1", "D2"]
    assert play(root, *into, click("More"), IDLE, click("Shut"), IDLE)["dialogs"] == ["D1"]


def test_result_runs_following_actions(tmp_path):
    root = talking(tmp_path)
    found = play(root, IDLE, click("Open"), IDLE, click("Yes"), wait(0.2))
    assert found["dialogs"] == [] and found["layouts"] == ["L"] and found["toasts"] == [T]
    assert [item["asset"] for item in found["sounds"]] == ["Decide"] and [item["action"] for item in found["actions"]] == ["PlaySe", "OpenLayout", "ShowToast"]
    # 対応する動作のない結果でも、続きの動作は実行する
    found = play(root, IDLE, click("Open"), IDLE, click("No"), IDLE)
    assert found["layouts"] == [] and found["toasts"] == [T]


def test_close_all_and_leaving_drop_following_actions(tmp_path):
    root = talking(tmp_path)
    into = IDLE, click("Open"), IDLE, click("More"), IDLE
    found = play(root, *into, click("All"), IDLE)
    assert (found["screen"], found["dialogs"], found["toasts"]) == ("A", [], [])
    found = play(root, *into, click("Leave"), IDLE)
    assert (found["screen"], found["dialogs"], found["toasts"], found["history"]) == ("B", [], [], ["A"])


def test_cancel_result(tmp_path):
    root = talking(tmp_path)
    assert play(root, IDLE, click("Open"), IDLE, key("Cancel"), IDLE)["dialogs"] == []
    assert play(root, IDLE, click("Open"), IDLE, click("More"), IDLE, key("Cancel"))["result"] == "Unused"


def test_timer_stops_behind_dialog(tmp_path):
    root = talking(tmp_path)
    assert play(root, wait(4.999))["screen"] == "A" and play(root, wait(5))["screen"] == "B"
    into = wait(2), click("Open"), wait(10), click("No"), IDLE
    assert play(root, *into, wait(2.999))["screen"] == "A" and play(root, *into, wait(3))["screen"] == "B"


def test_backdrop_click(tmp_path):
    root = project(tmp_path, dict(A=screen(button("Open", [dialog("D")])), D=scene(
        "Dialog", plate("Box", RED), button("No", [close()]), results=[dict(id="No")], cancelResult="No", closeOnBackdrop=True)))
    into = click("Open"), IDLE
    assert play(root, *into, dict(do="Click", position=[150, 70]), IDLE)["dialogs"] == ["D"]
    assert play(root, *into, dict(do="Click", position=[5, 5]), IDLE)["dialogs"] == []


# ---- 履歴、復元、分岐、通知

def test_go_back_restores_layouts_and_position(tmp_path):
    root = project(tmp_path, dict(
        A=screen(button("One", [dict(action="OpenLayout", layout="L")], at(0, 40)), button("Two", [go("B")]), layouts=[dict(layout="L")]),
        B=screen(button("Back", [dict(action="GoBack")])), L=scene("Layout")))
    found = play(root, click("One"), IDLE, click("Two"), IDLE, expect(screen="B", layouts=[], focus="Back"), click("Back"), IDLE)
    assert (found["screen"], found["layouts"], found["focus"], found["history"]) == ("A", ["L"], "A/Two", [])
    assert play(root, key("Cancel"))["result"] == "Unused"


@pytest.mark.parametrize("history, wanted", [("Push", ["A", "B"]), ("Replace", ["A"]), ("Clear", [])])
def test_history(tmp_path, history, wanted):
    root = project(tmp_path, dict(A=screen(button("Go", [go("B")])), B=screen(button("Go", [go("C", history=history)])), C=screen()))
    assert play(root, click("Go"), IDLE, click("Go"), IDLE)["history"] == wanted


def branching(tmp_path):
    cases = [dict(name="あり", actions=[go("B")]), dict(name="なし", actions=[dict(action="RuntimeCall", name="Save"), go("C")])]
    return project(tmp_path, dict(A=screen(button("Go", [dict(action="Branch", cases=cases)]), triggers=[dict(id="E", event="RuntimeEvent", name="Loaded", actions=[go("C")])]),
                                  B=screen(), C=screen()))


def test_branch(tmp_path):
    root = branching(tmp_path)
    assert play(root, click("Go", choose=["あり"]), IDLE)["screen"] == "B" and play(root, click("Go", choose=["なし"]), IDLE)["screen"] == "C"
    assert failing(root, IDLE, click("Go")) == [("INVALID_VALUE", 1)] == failing(root, IDLE, click("Go", choose=["ない"]))


def test_branch_and_call_wait_for_human(tmp_path):
    player = player_of(saving.load(branching(tmp_path)), manual_calls=True)
    player.pointer_down((192, 108))
    player.pointer_up((192, 108))
    assert player.question.names == ["あり", "なし"] and player.idle and not player.operable
    player.answer("なし")
    assert player.calls[0][0] == "Save" and player.screen.id == "A"
    player.finish_call()
    assert player.screen.id == "C"


def test_runtime_event(tmp_path):
    root = branching(tmp_path)
    assert play(root, dict(do="RuntimeEvent", name="Loaded"), IDLE)["screen"] == "C"
    assert play(root, dict(do="RuntimeEvent", name="Other"))["result"] == "Unused"


def test_events_during_actions_wait(tmp_path):
    root = project(tmp_path, dict(
        A=screen(button("Open", [dict(action="OpenLayout", layout="L")]), layouts=[dict(layout="L")], triggers=[
            dict(id="T", event="Timer", seconds=0.5, actions=[dict(action="OpenLayout", layout="M")])]),
        L=scene("Layout", tweens=dict(enter=[fade_in(1)])), M=scene("Layout", tweens=dict(enter=[fade_in(1)]))))
    assert play(root, click("Open"), wait(0.999))["layouts"] == ["L"]
    assert play(root, click("Open"), IDLE)["time"] == 2


def test_endless_loops_are_found(tmp_path):
    shown = lambda name: [dict(id="S", event="Shown", actions=[go(name)])]
    with pytest.raises(Problem, match="繰り返されて"):
        player_of(saving.load(project(tmp_path / "1", dict(A=screen(triggers=shown("B")), B=screen(triggers=shown("A"))))))
    timer = [dict(id="T", event="Timer", seconds=0, repeat=True, actions=[dict(action="PlaySe", asset="Decide")])]
    assert failing(project(tmp_path / "2", dict(A=screen(triggers=timer))), wait(1)) == [("INVALID_VALUE", 0)]


def test_quit(tmp_path):
    root = project(tmp_path, dict(A=screen(button("End", [dict(action="Quit")]))))
    assert play(root, click("End"), expect(ended=True), click("End"))["result"] == "Blocked"


# ---- レイアウトのグループとタブ

def test_tabs_and_layout_group(tmp_path):
    tabs = [dict(id=f"T{n}", type="TabButton", group="G", layout=f"L{n}", selected=n == 1, rect=at(60 * n, 80)) for n in (1, 2, 3)]
    layer = lambda: scene("Layout", group="G", tweens=dict(enter=[fade_in(0.1)], exit=[fade_in(0.2)]))
    root = project(tmp_path, dict(A=screen(*tabs, layouts=[dict(layout="L1", initial=True), dict(layout="L2"), dict(layout="L3")]), L1=layer(), L2=layer(), L3=layer()))
    assert play(root, IDLE, click("T2"), wait(0.199))["layouts"] == ["L1"] and play(root, IDLE, click("T2"), wait(0.2))["layouts"] == ["L2"]
    assert play(root, IDLE, click("T2"), IDLE)["time"] == 0.4 and play(root, IDLE, click("T1"), IDLE)["time"] == 0.1
    assert play(root, IDLE, key("TabNext"), IDLE, key("TabNext"), IDLE)["layouts"] == ["L3"]
    # 端では、反対の端のタブへ移る
    assert play(root, IDLE, key("TabNext"), IDLE, key("TabNext"), IDLE, key("TabNext"), IDLE)["layouts"] == ["L1"]
    assert play(root, IDLE, key("TabPrevious"), IDLE)["layouts"] == ["L3"]
    assert play(root, IDLE, key("TabNext"), IDLE, key("TabPrevious"), IDLE)["layouts"] == ["L1"]


# ---- トースト

def toasting(tmp_path, overlap, **more):
    show = lambda text: [dict(action="ShowToast", text=text)]
    slot = dict(overlap=overlap, duration=1, tweens=dict(enter=[fade_in(0.1)], exit=[fade_in(0.2)])) | more
    return project(tmp_path, dict(A=screen(button("X", show("T1"), at(-60, 0)), button("Y", show("T2"), at(60, 0)), button("Go", [go("B")], at(0, 60)),
                                           button("Z", [dict(action="ShowToast", text="T3", slot=3, duration=0.5)], at(0, -60))), B=screen()),
                   toast=dict(slots={"0": slot, "3": dict(enabled=True, tweens=STILL)}))


def words(found):
    return [item["text"] for item in found["toasts"]]


def test_toast_queue(tmp_path):
    root = toasting(tmp_path, "Queue")
    both = click("X"), wait(0.05), click("Y")
    assert words(play(root, *both, wait(1.249))) == ["T1"] and words(play(root, *both, wait(1.25))) == ["T2"]
    assert words(play(root, *both, wait(2.55))) == []
    # スクリーンが切り替わっても残る
    found = play(root, click("X"), click("Go"), wait(0.5))
    assert found["screen"] == "B" and words(found) == ["T1"]


def test_toast_replace_and_stack(tmp_path):
    root = toasting(tmp_path / "1", "Replace")
    both = click("X"), wait(0.05), click("Y")
    assert words(play(root, *both, wait(0.199))) == ["T1"] and words(play(root, *both, wait(0.2))) == ["T2"]
    player = player_of(saving.load(toasting(tmp_path / "2", "Stack")))
    for x in (132, 252):
        player.pointer_down((x, 108))
        player.pointer_up((x, 108))
    tall = player.toasts[1].make(player.area).size[1]
    assert [(toast.action["text"], toast.shift) for toast in player.toasts] == [("T1", (0, -tall - 4)), ("T2", (0, 0))]


def test_toast_slots_are_apart(tmp_path):
    """違うスロットは、待たずに、互いに関わらず進む。"""
    root = toasting(tmp_path, "Queue")
    assert play(root, click("Z"), wait(0.1), click("X"), wait(0.1))["toasts"] == [dict(slot=0, text="T1"), dict(slot=3, text="T3")]
    assert words(play(root, click("X"), click("Z"), wait(0.49))) == ["T1", "T3"] and words(play(root, click("X"), click("Z"), wait(0.5))) == ["T1"]


def test_toast_leaves_from_its_present_look(tmp_path):
    player = player_of(saving.load(toasting(tmp_path, "Replace")))
    for x, time in ((132, 50), (252, 100)):
        player.pointer_down((x, 108))
        player.pointer_up((x, 108))
        assert player.toasts[0].action["text"] == "T1"
        player.advance(time)
    assert player.pose(player.toasts[0])[None]["opacity"] == pytest.approx(0.25)


# ---- カーソル

def keyed(tmp_path, hover="Pointer", **more):
    a, b, c = (button(id, [go("B")], at(0, y), **more.pop(id, {})) for id, y in (("Up1", 60), ("Mid", 20), ("Low", -20)))
    return project(tmp_path, dict(A=screen(a, b, c, **more), B=screen()), cursor=dict(hover=hover), se=dict(focus="Decide"))


def test_hover_then_direction_then_move(tmp_path):
    root = keyed(tmp_path)
    found = play(root, hover("Mid"))
    assert (found["focus"], found["cursor"], len(found["sounds"])) == ("A/Mid", False, 1)
    assert play(root, hover("Mid"), hover())["focus"] == "A/Mid"
    found = play(root, hover("Mid"), key("Down"))
    assert (found["result"], found["focus"], found["cursor"]) == ("Switched", "A/Mid", True)
    assert play(root, hover("Mid"), key("Down"), key("Down"))["focus"] == "A/Low"
    # 決定の入力も、最初は表示だけ
    assert play(root, hover("Mid"), key("Submit"), IDLE)["screen"] == "A" and play(root, hover("Mid"), key("Submit"), key("Submit"), IDLE)["screen"] == "B"


def test_hover_focus_shows_cursor_only_on_parts(tmp_path):
    root = keyed(tmp_path, "Focus")
    assert play(root, hover("Mid"))["cursor"] and not play(root, hover("Mid"), hover())["cursor"]
    found = play(root, dict(do="Click", element="Mid", touch=True))
    assert found["focus"] is None or not found["cursor"]


def test_holding_direction_repeats(tmp_path):
    root = keyed(tmp_path)
    steps = key("Down"), key("Down", seconds=0.399)
    assert play(root, *steps)["focus"] == "A/Mid"
    assert play(root, key("Down"), key("Down", seconds=0.4))["focus"] == "A/Low"
    # 切り替えの入力は、押し続けても動かない
    assert play(root, key("Down", seconds=2))["focus"] == "A/Up1"


def test_wrap_and_explicit_navigation(tmp_path):
    assert play(keyed(tmp_path / "1", focus=dict(wrap=False)), key("Up"), key("Up"))["result"] == "Unused"
    root = keyed(tmp_path / "2")
    assert play(root, key("Up"), key("Up"))["focus"] == "A/Low"
    # 縦に並ぶだけの部品では、横の入力で移らない
    assert play(root, key("Up"), key("Right"))["result"] == "Unused"
    root = keyed(tmp_path / "3", Up1=dict(navigation=dict(down="Low", up="None")), focus=dict(wrap=True))
    assert play(root, key("Up"), key("Down"))["focus"] == "A/Low" and play(root, key("Up"), key("Up"))["result"] == "Unused"
    # 移動先が無効なら、自動で探す
    root = keyed(tmp_path / "4", Up1=dict(navigation=dict(down="Low")), Low=dict(enabled=False))
    assert play(root, key("Up"), key("Down"))["focus"] == "A/Mid"


def test_initial_and_remember(tmp_path):
    assert play(keyed(tmp_path / "1", focus=dict(initial="Low")), IDLE)["focus"] == "A/Low"
    scenes = lambda remember: dict(A=screen(button("One", [], at(0, 40)), button("Two", [go("B")]), focus=dict(remember=remember)),
                                   B=screen(button("Back", [dict(action="GoBack")])))
    back = click("Two"), IDLE, click("Back"), IDLE
    assert play(project(tmp_path / "2", scenes(True)), *back)["focus"] == "A/Two" and play(project(tmp_path / "3", scenes(False)), *back)["focus"] == "A/One"


def test_auto_prefers_straight_line(tmp_path):
    parts = [button(id, [], at(x, y)) for id, x, y in (("From", 0, 0), ("Near", 50, 30), ("Straight", 90, 0))]
    root = project(tmp_path, dict(A=screen(*parts, focus=dict(initial="From"))))
    # Near は隙間 10 + 14×3 = 52、Straight は 50
    assert play(root, key("Right"), key("Right"))["focus"] == "A/Straight"


# ---- 部品

def widget(kind, id="W", y=0, **more):
    actions = [dict(action="PlaySe", asset="Decide")]
    return dict(id=id, type=kind, rect=dict(at(0, y), sizeDelta=[100, 20]), interactions=[dict(id=f"{id}_Go", event="ValueChanged", actions=actions)], **more)


def values(root, *steps):
    player = player_of(loaded := saving.load(root))
    log = 0
    for step in steps:
        simulating._perform(loaded, player, step, None)
        log = len(player.log)
    return {node.key: node.element for node in player.stage(player.screen).walk()}, log


def test_slider(tmp_path):
    root = project(tmp_path, dict(A=screen(widget("Slider", value=0.5), button("Under", [], at(0, -60)))))
    assert values(root, key("Right"), key("Right"))[0]["W"]["value"] == 0.6
    found, count = values(root, key("Right"), key("Right", seconds=3))
    assert found["W"]["value"] == 1 and count == 5
    assert values(root, dict(do="SetValue", element="W", value=0.3))[0]["W"]["value"] == 0.3
    # 溝を押し、つまみ（幅 20）の中心を動かす。幅 100 の部品は x 142〜242
    assert values(root, dict(do="Drag", position=[152, 108], by=[60, 0]))[0]["W"]["value"] == 0.8
    assert play(root, key("Down"), key("Down"))["focus"] == "A/Under"
    assert failing(root, dict(do="SetValue", element="W", value=2)) == [("INVALID_VALUE", 0)]


def test_check_radio_and_disabled(tmp_path):
    root = project(tmp_path, dict(A=screen(
        widget("CheckBox", "C", 60), widget("RadioButton", "R1", 20, group="G", value="1", selected=True), widget("RadioButton", "R2", -20, group="G", value="2"),
        widget("CheckBox", "Off", -60, enabled=False))), se=dict(disabled="Decide"))
    found, count = values(root, click("C"), click("R2"), click("R2"))
    assert found["C"]["checked"] and found["R2"]["selected"] and not found["R1"]["selected"] and count == 2
    result = play(root, click("Off"))
    assert result["result"] == "Disabled" and len(result["sounds"]) == 1


def test_drop_down(tmp_path):
    options = [dict(id=id, text=id) for id in "abc"]
    root = project(tmp_path, dict(A=screen(widget("DropDown", options=options, selected="a"))))
    open_key = key("Submit"), key("Submit")
    assert values(root, *open_key, key("Down"), key("Submit"))[0]["W"]["selected"] == "b"
    assert values(root, *open_key, key("Down"), key("Cancel")) == values(root)
    # 一覧は部品の下に開く。部品は y 98〜118 で、3 行目は 38〜58
    assert values(root, click("W"), dict(do="Click", position=[192, 48]))[0]["W"]["selected"] == "c"
    out = tmp_path / "Out"
    play(root, click("W"), dict(do="Capture", file="1.png"), output=out)
    with Image.open(out / "1.png") as image:
        assert image.getpixel((143, 216 - 48)) != (0, 0, 0, 255) == image.getpixel((143, 216 - 30))


def test_text_input(tmp_path):
    item = widget("TextInput", inputType="Integer", maxLength=3)
    item["interactions"].append(dict(id="Done", event="Submit", actions=[go("B")]))
    root = project(tmp_path, dict(A=screen(item), B=screen()))
    assert play(root, click("W"), key("Down"))["result"] == "Unused"
    assert play(root, click("W"), key("Submit"), IDLE)["screen"] == "B" and play(root, click("W"), key("Cancel"), IDLE)["screen"] == "A"
    assert values(root, dict(do="SetValue", element="W", value="12"))[0]["W"]["value"] == "12"
    assert failing(root, dict(do="SetValue", element="W", value="1234")) == [("INVALID_VALUE", 0)] == failing(root, dict(do="SetValue", element="W", value="a"))


def test_long_press(tmp_path):
    item = button("P", [go("B")], longPress=0.3)
    item["interactions"].append(dict(id="Long", event="LongPress", actions=[go("C")]))
    root = project(tmp_path, dict(A=screen(item), B=screen(), C=screen()))
    assert play(root, click("P"), IDLE)["screen"] == "B" and play(root, dict(do="LongPress", element="P"), IDLE)["screen"] == "C"
    assert play(root, key("Submit"), key("Submit"), IDLE)["screen"] == "B" and play(root, key("Submit"), key("Submit", seconds=0.3), IDLE)["screen"] == "C"


def listing(tmp_path):
    items = [dict(values={"name": str(n)}, state="Disabled" if n == 1 else "Normal") for n in range(5)]
    events = [dict(id="Move", event="ItemFocused", actions=[dict(action="PlaySe", asset="Decide")]), dict(id="Use", event="ItemSubmit", actions=[go("B")])]
    return project(tmp_path, dict(A=screen(
        dict(id="L", type="ListView", itemComponent="ShopItem", rect=dict(sizeDelta=[40, 32]), sampleItems=items, interactions=events),
        button("Under", [], at(0, -60))), B=screen()))


def test_list_view(tmp_path):
    root = listing(tmp_path)
    downs = [key("Down")] * 4
    found = play(root, *downs)
    assert found["focus"] == "A/L#3" and [item["action"] for item in found["actions"]] == ["PlaySe"]
    assert play(root, *downs, key("Down"), key("Down"))["focus"] == "A/Under"
    # 見えない項目に移ると、見えるように動く。戻ると、前にいた項目に入る
    player = player_of(saving.load(root))
    for _ in range(6):
        player.press("Down")
        player.release("Down")
    assert player.screen.scroll["L"] == (0, 48) and player.position == ("A", "Under")
    player.press("Up")
    assert player.position == ("A", "L#4")
    assert play(root, click("L", item=0), IDLE)["screen"] == "B" and play(root, click("L", item=1))["result"] == "Disabled"
    assert play(root, click("L", item=4))["result"] == "Hidden"
    assert play(root, dict(do="Drag", element="L", item=0, by=[0, 48]), click("L", item=4), IDLE)["screen"] == "B"


def test_component_events(tmp_path):
    item = dict(id="Item", type="Component", component="ShopItem", rect=RECT, interactions=[dict(id="B", event="Buy", actions=[go("B")])])
    root = project(tmp_path, dict(A=screen(item), B=screen()))
    assert play(root, IDLE)["focus"] == "A/Item/Buy" and play(root, click("Item"), IDLE)["screen"] == "B"


def test_hidden_part_cannot_be_clicked(tmp_path):
    root = project(tmp_path, dict(A=screen(button("Under", [go("B")]), plate("Cover", RED)), B=screen()))
    assert play(root, click("Under"))["result"] == "Hidden"


def test_input_trigger(tmp_path):
    triggers = lambda name: [dict(id="Esc", event="Input", input="Cancel", actions=[go(name)])]
    scenes = dict(A=screen(layouts=[dict(layout="L")], triggers=triggers("B")), B=screen(), C=screen(), L=scene("Layout", triggers=triggers("C")))
    scenes["A"]["layouts"][0]["initial"] = True
    assert play(project(tmp_path, scenes), key("Cancel"), IDLE)["screen"] == "C"


# ---- 奥への入力を止めるレイアウト

def opened(name):
    return dict(action="OpenLayout", layout=name)


def closed(name=None):
    return dict(action="CloseLayout", layout=name)


def overlay(tmp_path, *items, front=(), screen_more=None, **more):
    """スクリーン A の Open で、奥への入力を止める Over を開く。Foot は、その手前にある。"""
    items = items or (button("Shut", [closed()], at(0, 0)),)
    listed = [dict(layout="Over"), dict(layout="Foot", initial=bool(front)), dict(layout="Under")]
    return project(tmp_path, dict(
        A=screen(button("Top", [go("B")], at(0, 80)), button("Open", [opened("Over")], at(0, 40)), layouts=listed, **(screen_more or {})),
        B=screen(button("Back", [dict(action="GoBack")])),
        Over=scene("Layout", *items, **(dict(order=5, blocksInput=True) | more)),
        Foot=scene("Layout", *front, order=10), Under=scene("Layout", button("Low", [], at(0, -40)), order=1, focus=dict(initial="Low"))))


def test_blocking_layout_stops_everything_behind(tmp_path):
    """マウス、カーソル、キャンセルの入力は、奥に届かない。閉じると、元の位置に戻る。"""
    root = overlay(tmp_path, screen_more=dict(triggers=[dict(id="Esc", event="Input", input="Cancel", actions=[go("B")])]))
    steps = (IDLE, click("Open"), IDLE)
    assert play(root, *steps)["focus"] == "Over/Shut"
    assert play(root, *steps, click("Top"))["result"] == "Hidden"
    assert play(root, *steps, dict(do="Click", position=[10, 10]), IDLE)["screen"] == "A"
    assert play(root, *steps, key("Cancel"))["result"] == "Unused"
    assert play(root, *steps, key("Up"), key("Up"), IDLE)["focus"] == "Over/Shut"
    back = play(root, *steps, click("Shut"), IDLE)
    assert (back["layouts"], back["focus"]) == (["Under"][:0], "A/Open")
    assert play(root, *steps, click("Shut"), IDLE, key("Cancel"), IDLE)["screen"] == "B"


def test_layout_does_not_block_by_default(tmp_path):
    root = overlay(tmp_path, blocksInput=False)
    assert play(root, IDLE, click("Open"), IDLE)["focus"] == "A/Open"
    assert play(root, IDLE, click("Open"), IDLE, click("Top"), IDLE)["screen"] == "B"


def test_front_layout_stays_operable(tmp_path):
    root = overlay(tmp_path, front=[button("Home", [go("B")], at(0, -80))])
    steps = (IDLE, click("Open"), IDLE)
    assert play(root, *steps, key("Down"), key("Down"))["focus"] == "Foot/Home"
    assert play(root, *steps, click("Home"), IDLE)["screen"] == "B"


def test_blocking_without_parts_hides_cursor(tmp_path):
    root = overlay(tmp_path, dict(id="Text", type="Label", rect=RECT), screen_more=dict(triggers=[
        dict(id="Done", event="RuntimeEvent", name="Done", actions=[closed("Over")])]))
    steps = (IDLE, key("Up"), key("Down"), key("Submit"), IDLE)
    shown = play(root, *steps)
    assert (shown["layouts"], shown["focus"], shown["cursor"]) == (["Over"], None, False)
    # プログラムからの通知は、奥にも届く
    after = play(root, *steps, dict(do="RuntimeEvent", name="Done"), IDLE)
    assert (after["layouts"], after["focus"], after["cursor"]) == ([], "A/Open", True)


def test_layout_opened_behind_does_not_take_cursor(tmp_path):
    root = overlay(tmp_path, button("Shut", [opened("Under")]))
    assert play(root, IDLE, click("Open"), IDLE, click("Shut"), IDLE)["focus"] == "Over/Shut"


def test_blocking_from_the_start_and_history(tmp_path):
    """最初から表示する場合と、戻って復元する場合も、中に置く。"""
    root = project(tmp_path, dict(
        A=screen(button("Top", [go("B")], at(0, 80)), layouts=[dict(layout="Over", initial=True)]), B=screen(button("Back", [dict(action="GoBack")])),
        Over=scene("Layout", button("Shut", [closed()], at(0, 0)), button("Next", [go("B")], at(0, -40)), blocksInput=True)))
    assert play(root, IDLE)["focus"] == "Over/Shut" and play(root, IDLE, click("Shut"), IDLE)["focus"] == "A/Top"
    assert play(root, IDLE, click("Next"), IDLE, click("Back"), IDLE)["focus"] == "Over/Next"


def test_timer_stops_behind_blocking_layout(tmp_path):
    root = overlay(tmp_path, screen_more=dict(triggers=[dict(id="T", event="Timer", seconds=1, actions=[go("B")])]))
    steps = (wait(0.4), click("Open"), wait(5))
    assert play(root, *steps)["screen"] == "A"
    assert play(root, *steps, click("Shut"), wait(0.5))["screen"] == "A" and play(root, *steps, click("Shut"), wait(0.7), IDLE)["screen"] == "B"


def test_dialog_closes_before_new_layout(tmp_path):
    """ダイアログから新しいレイアウトを開くと、先にすべてのダイアログを閉じ、開いた側の続きは実行しない。"""
    scenes = lambda *actions: dict(
        A=screen(button("Ask", [dict(dialog("D1"), results={"Yes": [go("B")]}), dict(action="ShowToast", text="続き")]), layouts=[dict(layout="L")]), B=screen(),
        D1=scene("Dialog", button("More", [dialog("D2")]), results=[dict(id="Yes")], cancelResult="Yes"),
        D2=scene("Dialog", button("Add", actions), tweens=dict(exit=[fade_in(1)])), L=scene("Layout", button("In", [closed()]), blocksInput=True))
    steps = (IDLE, click("Ask"), IDLE, click("More"), IDLE, click("D2/Add"))
    root = project(tmp_path / "1", scenes(opened("L"), dict(action="ShowToast", text="後")))
    half = play(root, *steps, wait(0.5))
    assert (half["layouts"], half["dialogs"]) == ([], ["D1", "D2"])
    after = play(root, *steps, wait(1.1))
    assert (after["screen"], after["layouts"], after["dialogs"], after["focus"]) == ("A", ["L"], [], "L/In")
    assert [toast["text"] for toast in after["toasts"]] == ["後"]
    # 操作を受け付け、閉じた自分を閉じる動作は何もしない
    root = project(tmp_path / "2", scenes(opened("L"), close()))
    assert play(root, *steps, IDLE, click("In"), IDLE)["layouts"] == []


def blocked(root):
    return [(item.code, item.place["scene"], item.place.get("element")) for item in queries.validate(saving.load(root))[1]
            if item.code in ("LAYOUT_CANNOT_CLOSE", "BLOCK_WITHOUT_FOCUS", "COVER_WITHOUT_BLOCK")]


def test_blocking_warnings(tmp_path):
    label = dict(id="Text", type="Label", rect=RECT)
    assert blocked(overlay(tmp_path / "1")) == []
    assert blocked(overlay(tmp_path / "2", label)) == [("LAYOUT_CANNOT_CLOSE", "Over", None)]
    # 奥のボタンからは閉じられない。通知なら閉じられる
    more = lambda event, **data: dict(triggers=[dict(id="X", event=event, actions=[closed("Over")], **data)])
    assert blocked(overlay(tmp_path / "3", label, screen_more=more("Input", input="Cancel"))) == [("LAYOUT_CANNOT_CLOSE", "Over", None)]
    assert blocked(overlay(tmp_path / "4", label, screen_more=more("RuntimeEvent", name="Done"))) == []
    assert blocked(overlay(tmp_path / "5", focusable=False)) == [("BLOCK_WITHOUT_FOCUS", "Over", None)]
    whole = dict(id="Cover", type="Panel", rect=dict(anchorMin=[0, 0], anchorMax=[1, 1], sizeDelta=[0, 0]), styleOverrides=dict(Normal=dict(background="#80000000")))
    assert blocked(overlay(tmp_path / "6", whole, blocksInput=False)) == [("COVER_WITHOUT_BLOCK", "Over", "Cover")]
    assert blocked(overlay(tmp_path / "7", whole, button("Shut", [closed()]))) == []
    assert blocked(overlay(tmp_path / "8", whole | dict(styleOverrides={}), blocksInput=False)) == []


# ---- 入力モードと、キャンセルのボタン

def pad(name, **more):
    return key(name, device="Gamepad", **more)


def stick(seconds, left=(0, 0), right=(0, 0)):
    return dict(do="Stick", left=list(left), right=list(right), seconds=seconds)


RIGHT = dict(do="Input", input="Cancel", device="Mouse")
START = dict(MousePointer=[hover("Mid")], KeyboardConsole=[key("Down")], GamepadConsole=[pad("Down")], GamepadPointer=[stick(0.02, (1, 0))],
             Touch=[dict(do="Click", position=[1, 1], touch=True)])
SWITCHES = [
    (hover("Low"), ["MousePointer"] * 5), (RIGHT, ["MousePointer"] * 5), (key("Down"), ["KeyboardConsole"] * 5), (key("Submit"), ["KeyboardConsole"] * 5),
    (key("TabNext"), ["MousePointer", "KeyboardConsole", "KeyboardConsole", "KeyboardConsole", "Touch"]), (pad("Down"), ["GamepadConsole"] * 5),
    (pad("TabNext"), ["GamepadConsole"] * 3 + ["GamepadPointer", "GamepadConsole"]), (pad("Submit"), ["GamepadConsole"] * 3 + ["GamepadPointer", "GamepadConsole"]),
    (stick(0.02, (0, 1)), ["GamepadPointer"] * 5), (stick(0.02, right=(0, 1)), ["GamepadConsole"] * 3 + ["GamepadPointer", "GamepadConsole"]),
    (stick(0.02, (0.2, 0.1)), list(START)), (dict(do="Click", position=[1, 1], touch=True), ["Touch"] * 5), (hover(), ["MousePointer", *list(START)[1:4], "MousePointer"])]


@pytest.mark.parametrize("step, wanted", SWITCHES)
def test_every_mode_switch(tmp_path, step, wanted):
    root = keyed(tmp_path)
    assert [play(root, IDLE, *start, step)["mode"] for start in START.values()] == wanted


def test_consoles_share_the_cursor(tmp_path):
    """コンソール操作の間で機器を替えた入力は、すぐに実行する。"""
    root = keyed(tmp_path)
    assert play(root, key("Down"), pad("Down"))["focus"] == "A/Mid" and play(root, key("Down"), pad("Submit"), IDLE)["screen"] == "B"
    found = play(root, hover("Mid"), pad("Submit"), IDLE)
    assert (found["screen"], found["mode"], found["cursor"]) == ("A", "GamepadConsole", True)


def test_stick_pointer(tmp_path):
    """カーソルのある部品から動き、決定で押す。コンソール操作に戻ると、カーソルだけを示す。"""
    root = keyed(tmp_path)
    found = play(root, key("Down"), stick(0.02, (0.5, 0)), pad("Submit"), IDLE)
    assert (found["screen"], found["cursor"]) == ("B", False)
    player = player_of(saving.load(root))
    player.press("Down"), player.release("Down"), player.tilt((0, -1))
    start = player.mouse
    player.advance(40)
    # 部品に重ねている間は遅い
    assert start[1] - player.mouse[1] == pytest.approx(0.04 * 0.6 * player.area[1], rel=0.01)
    player.advance(60_000)
    assert player.mouse[1] == 0 and player.mouse[0] == start[0]
    player.tilt()
    player.press("Up", "Gamepad")
    assert player.mode == "GamepadConsole" and player.hover() is None and player.cursor()


def test_stick_pointer_is_drawn_only_in_its_mode(tmp_path):
    project_ = saving.load(keyed(tmp_path))
    player, painter = player_of(project_), images.painter(project_)
    count = lambda: len(list(player.items(painter)))
    player.pointer_move((1, 1))
    plain = count()
    player.tilt((1, 0))
    assert count() == plain + 1
    player.tilt()
    player.press("Down")
    assert count() == plain


def test_stick_drags_and_scrolls(tmp_path):
    root = project(tmp_path / "1", dict(A=screen(dict(id="Level", type="Slider", rect=dict(sizeDelta=[100, 16]), min=0, max=100, value=50))))
    player = player_of(saving.load(root))
    player.press("Down"), player.release("Down"), player.tilt((0.3, 0)), player.tilt()
    player.press("Submit", "Gamepad"), player.tilt((1, 0)), player.advance(200), player.tilt()
    player.release("Submit")
    assert player.screen.values["Level"]["value"] > 60 and not player.pressed
    root = listed(tmp_path / "2", 8)
    player = player_of(saving.load(root))
    player.tilt(right=(0, -1)), player.advance(100), player.tilt()
    assert player.mode == "GamepadConsole" and next(iter(player.screen.scroll.values()))[1] > 0


def cancelling(tmp_path, **more):
    """Back がキャンセルのボタン。きっかけの動作は、優先されないことを確かめるためのもの。"""
    more = dict(cancelElement="Back") | more
    back = button("Back", [go("B")], at(0, -40), **more.pop("back", {}))
    return project(tmp_path, dict(
        A=screen(button("Top", [go("C")], at(0, 40)), back, triggers=[dict(id="Esc", event="Input", input="Cancel", actions=[go("C")])], **more),
        B=screen(), C=screen()), se=dict(focus="Decide", cancel="Back", submit="Decide"))


def cancel_root(tmp_path, **more):
    root = cancelling(tmp_path, **more)
    path = root / "Assets.json"
    data = json.loads(path.read_bytes())
    data["assets"]["Back"] = data["assets"]["Decide"]
    path.write_text(json.dumps(data), "utf-8")
    return root


def test_cancel_button(tmp_path):
    """ポインター操作では直接実行し、コンソール操作では、カーソルを移してから実行する。"""
    root = cancel_root(tmp_path)
    for step in (key("Cancel"), RIGHT):
        found = play(root, IDLE, hover("Top"), step, IDLE)
        assert found["screen"] == "B"
    assert play(root, stick(0.02, (1, 0)), pad("Cancel"), IDLE)["screen"] == "B"
    assert play(root, dict(do="Click", position=[1, 1], touch=True), key("Cancel"), IDLE)["screen"] == "B"
    for send in (key, pad):
        found = play(root, send("Down"), send("Cancel"))
        assert (found["screen"], found["focus"], [item["asset"] for item in found["sounds"]]) == ("A", "A/Back", ["Back"])
        assert play(root, send("Down"), send("Cancel"), send("Cancel"), IDLE)["screen"] == "B"
    # マウスからゲームパッドへ移った 1 回目は、すでにボタンにあっても実行しない
    assert play(root, hover("Back"), pad("Cancel"))["result"] == "Switched"
    assert play(root, hover("Back"), pad("Cancel"), pad("Cancel"), IDLE)["screen"] == "B"
    assert play(root, click("Back"))["sounds"][-1]["asset"] == "Back"


def test_cancel_button_that_cannot_be_used(tmp_path):
    found = play(cancel_root(tmp_path / "1", back=dict(enabled=False)), key("Cancel"))
    assert (found["result"], found["screen"]) == ("Disabled", "A")
    assert play(cancel_root(tmp_path / "2", back=dict(visible=False)), key("Cancel"), IDLE)["screen"] == "C"
    assert play(cancel_root(tmp_path / "3", back=dict(focusable=False)), key("Down"), key("Cancel"), IDLE)["screen"] == "B"
    assert play(cancel_root(tmp_path / "4", cancelElement=None), key("Down"), key("Cancel"), IDLE)["screen"] == "C"


def test_cancel_button_warnings(tmp_path):
    codes = lambda root: [item.code for item in queries.validate(saving.load(root))[1] if item.code == "CANCEL_OVERLAP"]
    assert codes(cancelling(tmp_path / "1")) == ["CANCEL_OVERLAP"] and codes(cancelling(tmp_path / "2", cancelElement=None)) == []
    asking = lambda **more: dict(A=screen(button("Open", [dialog("D")])), D=scene("Dialog", button("No", [close("No")]), results=[dict(id="No")],
                                                                                 cancelResult="No", cancelElement="No", **more))
    assert codes(project(tmp_path / "3", asking())) == ["CANCEL_OVERLAP"] and codes(project(tmp_path / "4", asking(closeOnBackdrop=True))) == []
    root = project(tmp_path / "5", dict(A=screen(dict(id="Text", type="Label", rect=RECT), cancelElement="Text")))
    assert [(item.code, item.place["path"]) for item in queries.validate(saving.load(root))[0]] == [("INVALID_VALUE", "cancelElement")]


# ---- 音

def test_bgm(tmp_path):
    play_song = lambda **more: dict(mode="Play", asset="Song", **more)
    def change(root):
        data = json.loads((root / "Assets.json").read_bytes())
        data["assets"]["Song"] = dict(kind="Bgm", path="Assets/Se/Decide.wav")
        (root / "Assets.json").write_text(json.dumps(data), "utf-8")
        return root
    parts = lambda next: button("Go", [go(next)])
    root = change(project(tmp_path, dict(A=screen(parts("B"), bgm=play_song()), B=screen(parts("C"), bgm=play_song(fade=0.5)), C=screen(parts("D")),
                                         D=screen(parts("A"), bgm=dict(mode="Stop", fade=1)))))
    steps = simulating.run(saving.load(root), simulating.read(script(IDLE, *[click("Go"), IDLE] * 3)))["steps"]
    assert [step["bgm"] for step in steps[::2]] == ["Song", "Song", "Song", None]
    assert [sum(item["kind"] == "Bgm" for item in step["sounds"]) for step in steps] == [1, 0, 0, 0, 0, 1, 0]


def test_submit_sound_gives_way_to_play_se(tmp_path):
    se = dict(action="PlaySe", asset="Decide", volume=0.5)
    root = project(tmp_path, dict(A=screen(button("X", [se], at(0, 40)), button("Y", [dict(action="ShowToast", text="T")]))), se=dict(submit="Decide"))
    assert [item["volume"] for item in play(root, click("X"))["sounds"]] == [0.5] and [item["volume"] for item in play(root, click("Y"))["sounds"]] == [1]


# ---- 見た目

def test_state_changes_gradually(tmp_path):
    root = project(tmp_path, dict(A=screen(button("X", [go("A")], style="Slow"))))
    data = json.loads((root / "Styles.json").read_bytes())
    data["styles"]["Slow"] = dict(stateDuration=0.1, states=dict(Normal=dict(background="#FF000000"), Hover=dict(background="#FFFFFFFF")))
    (root / "Styles.json").write_text(json.dumps(data), "utf-8")
    loaded = saving.load(root)
    player, painter = player_of(loaded), images.painter(loaded)
    player.pointer_move((192, 108))
    found = []
    for _ in range(3):
        found.append(simulating.picture(player, painter).getpixel((175, 105))[0])
        player.advance(50)
    assert found == [0, 128, 255]


def test_render_phase(tmp_path):
    root = project(tmp_path, dict(A=screen(plate("P", RED, dict(enter=[fade_in(0.2)], exit=[dict(property="position", offset=[100, 0], duration=0.2)])), background="#FF000000")))
    colors = []
    for args in (("--phase", "enter", "--time", "0.1"), ("--phase", "enter", "--time", "0.2"), (), ("--phase", "exit", "--time", "0.2")):
        assert execute(["render", "A", "--output", str(tmp_path / "1.png"), "--project", str(root), *args])["success"]
        with Image.open(tmp_path / "1.png") as image:
            colors.append((image.getpixel((192, 108))[0], image.getpixel((330, 108))[0]))
    assert colors == [(128, 0), (255, 0), (255, 0), (0, 255)]
    assert execute(["render", "A", "--output", str(tmp_path / "1.png"), "--project", str(root), "--time", "0.0001"])["errors"][0]["code"] == "INVALID_ARGUMENT"


# ---- simulate コマンド

def test_same_script_gives_same_result(tmp_path):
    root = talking(tmp_path)
    source = tmp_path / "Script.json"
    source.write_bytes(script(IDLE, click("Open"), wait(0.05), dict(do="Capture", file="1.png"), IDLE, click("Yes"), IDLE, key("Down"), dict(do="Capture", file="2.png"), wait(9)))
    results = []
    for name in ("Out1", "Out2"):
        result = execute(["simulate", "--input", str(source), "--output-dir", str(tmp_path / name), "--project", str(root)])
        assert result["success"], result
        text = json.dumps(result["data"], ensure_ascii=False).replace(name, "Out")
        results.append((text, *((tmp_path / name / file).read_bytes() for file in ("1.png", "2.png"))))
    assert results[0] == results[1]


def test_expect_and_errors(tmp_path):
    root = talking(tmp_path)
    assert failing(root, expect(screen="B"), expect(screen="A", focus="Open", dialogs=[]), expect(bgm="X", dialogs=["D1"])) == [("EXPECTATION_FAILED", 0), ("EXPECTATION_FAILED", 2)]
    assert failing(root, click("Nothing")) == [("UNKNOWN_ID", 0)] and failing(root, key("Nothing")) == [("UNKNOWN_ID", 0)]
    assert failing(root, dict(do="Capture", file="1.png")) == [("INVALID_ARGUMENT", 0)] == failing(root, dict(do="Resize", size=[640, 360]))
    assert failing(root, dict(do="Capture", file="../1.png"), output=tmp_path / "Out") == [("INVALID_VALUE", 0)] and not (tmp_path / "1.png").exists()
    for wrong in (dict(do="Wait"), dict(do="Wait", seconds=1, until="Idle"), dict(do="Click"), dict(do="Drag", element="Open")):
        with pytest.raises(Problems):
            simulating.read(script(wrong))


def test_start_from_layout_and_dialog(tmp_path):
    root = talking(tmp_path)
    found = play(root, IDLE, start="D1", screen="A")
    assert (found["screen"], found["dialogs"], found["focus"]) == ("A", ["D1"], "D1/More")
    assert play(root, IDLE, click("Yes"), IDLE, start="D1")["dialogs"] == [] and play(root, IDLE, start="L", screen="A")["layouts"] == ["L"]


def test_example_in_document_is_valid():
    text = (Path(__file__).resolve().parents[2] / "documents/04-CliSpecification.md").read_text("utf-8")
    assert len(simulating.read(re.search(r"### 3\.5 .*?```json\n(.*?)```", text, re.S)[1].encode())["steps"]) == 7


# ---- 届かない部品

def unreachable(root):
    return [(item.place["scene"], item.place["element"]) for item in queries.validate(saving.load(root))[1] if item.code == "UNREACHABLE_FOCUS"]


def test_unreachable_focus(tmp_path):
    parts = lambda **more: [button("A1", [go("A")], at(0, 40), **more), button("A2", [go("A")])]
    assert unreachable(project(tmp_path / "1", dict(A=screen(*parts())))) == []
    root = project(tmp_path / "2", dict(A=screen(*parts(navigation=dict.fromkeys(("up", "down", "left", "right"), "None")))))
    assert unreachable(root) == [("A", "A2")]
    root = project(tmp_path / "3", dict(A=screen(*parts(), layouts=[dict(layout="L")]), L=scene("Layout", button("Same", [go("A")]), button("Far", [go("A")], at(0, -40)))))
    assert unreachable(root) == [("L", "Same")]
    root = project(tmp_path / "4", dict(A=screen(*parts(), button("Skip", [go("A")], focusable=False), layouts=[dict(layout="L", initial=True)]),
                                        L=scene("Layout", button("Same", [go("A")]), focusable=False)))
    assert unreachable(root) == []


# ---- リストの端と大きさ、ダイアログの最初の位置

def listed(tmp_path, count, high=32, **more):
    """1 項目の高さが 16 のリストの下に、ボタンを置く。"""
    items = [dict(values={"name": str(number)}) for number in range(count)]
    return project(tmp_path, dict(A=screen(
        dict(id="L", type="ListView", itemComponent="ShopItem", rect=dict(anchorMin=[0.5, 1], anchorMax=[0.5, 1], pivot=[0.5, 1], sizeDelta=[120, high]), sampleItems=items, **more),
        button("Under", [], at(0, -80)), focus=dict(initial="L"))))


@pytest.mark.parametrize("edge, down, up", [("Exit", "A/Under", "A/Under"), ("Stop", "A/L#2", "A/L#0"), ("Loop", "A/L#0", "A/L#2")])
def test_list_edge(tmp_path, edge, down, up):
    root = listed(tmp_path, 3, edge=edge)
    assert play(root, key("Down"), *[key("Down")] * 3)["focus"] == down
    assert play(root, key("Up"), key("Up"))["focus"] == up


def test_list_loop_keeps_column(tmp_path):
    root = listed(tmp_path, 5, edge="Loop", columns=3)
    for keys, wanted in (((), 0), (("Down", "Down"), 0), (("Right", "Up"), 4), (("Right", "Right", "Up"), 4), (("Right", "Down", "Down"), 1)):
        assert play(root, key("Down"), *map(key, keys))["focus"] == f"A/L#{wanted}", keys


@pytest.mark.parametrize("more, wide, lefts", [
    (dict(), None, (0,)),
    (dict(fitItems=True), 120, (0,)),
    (dict(fitItems=True, padding=[10, 0, 6, 0]), 104, (10,)),
    (dict(fitItems=True, columns=2, spacing=[8, 0]), 56, (0, 64)),
    (dict(fitItems=True, padding=[80, 0, 80, 0]), 0, (80,)),
    (dict(fitItems=True, direction="Horizontal"), None, (0,))])
def test_list_items_fit_width(tmp_path, more, wide, lefts):
    model = saving.load(listed(tmp_path, 3, **more)).model
    document = model.scenes["A"]
    own = layout.numbers(model.components["ShopItem"].data["root"]["rect"])["sizeDelta"]
    for extra in (0, 30):
        # 広さが変わり、リストが伸びても、項目が追う
        document.data["elements"][0]["rect"]["sizeDelta"][0] = 120 + extra
        node = Stage(model, document, (384, 216)).find("L")
        size = own if wide is None else [wide + extra / more.get("columns", 1) if wide else 0, own[1]]
        assert node.size[0] == 120 + extra
        for index, left in enumerate(lefts):
            item = node.children[index]
            assert list(item.size) == pytest.approx(size)
            step = extra / 2 if index else 0
            assert item.matrix[4] - node.matrix[4] == pytest.approx(left + step)


@pytest.mark.parametrize("mode, count, scale", [("Fixed", 1, 2), ("Fixed", 5, 2), ("Grow", 1, 1), ("Grow", 5, 5), ("Shrink", 1, 1), ("Shrink", 5, 2), ("Shrink", 0, 0)])
def test_list_size_follows_items(tmp_path, mode, count, scale):
    root = listed(tmp_path, count, sizeMode=mode)
    model = saving.load(root).model
    item = float(model.components["ShopItem"].data["root"]["rect"]["sizeDelta"][1])
    root = listed(tmp_path / "Again", count, high=item * 2, sizeMode=mode, padding=[0, 0, 0, 0])
    player = player_of(saving.load(root))
    node = player.stage(player.screen).find("L")
    # 上端に付けたピボットは動かず、下へ伸び縮みする
    assert node.size == (120, item * scale) and node.matrix[5] + node.size[1] == 216


def test_dialog_starts_from_its_initial(tmp_path):
    def scenes(**focus):
        return dict(A=screen(button("Open", [dict(action="OpenDialog", dialog="D")])),
                    D=scene("Dialog", button("Yes", [close("Yes")], at(0, 40)), button("No", [close("No")]), results=[dict(id="Yes"), dict(id="No")], focus=dict(initial="No", **focus)))
    twice = click("Open"), IDLE, click("Yes"), IDLE, click("Open"), IDLE
    assert play(project(tmp_path / "1", scenes()), *twice)["focus"] == "D/No"
    assert play(project(tmp_path / "2", scenes(remember=True)), *twice)["focus"] == "D/Yes"


def test_lone_list_repeats(tmp_path):
    """外に移る先がないリストは、edge が Exit でも、中で繰り返す。"""
    alone = lambda name, count, **more: project(tmp_path / name, dict(A=screen(
        dict(id="L", type="ListView", itemComponent="ShopItem", rect=dict(sizeDelta=[120, 48]), sampleItems=[{}] * count), **more)))
    assert play(alone("1", 3), key("Down"), key("Up"))["focus"] == "A/L#2" and play(alone("2", 3), key("Down"), *[key("Down")] * 3)["focus"] == "A/L#0"
    assert play(alone("3", 1), key("Down"), key("Down"))["focus"] == "A/L#0"
    assert play(alone("4", 3, focus=dict(wrap=False)), key("Down"), key("Up"))["focus"] == "A/L#0"


def test_cursor_beats(tmp_path):
    """カーソルの濃さは、1 秒で 1、0.5、1 と変わる。"""
    root = keyed(tmp_path, "Focus")
    data = saving.load(root)
    data.model.project.data["cursor"]["focus"]["image"] = "Pointer"
    player = player_of(data)
    player.settle()
    player.press("Down")

    class Marks:
        fill = lambda *args: (None, None, 1.0)
        items = lambda *args: ()
        cursor = lambda self, node: [("cursor", None, 1.0, (), ())]
    found = []
    for _ in range(5):
        found.append([item[2] for item in player.items(Marks())][-1])
        player.advance(250)
    assert found == [1.0, 0.75, 0.5, 0.75, 1.0]


def test_drop_down_repeats(tmp_path):
    options = [dict(id=id, text=id) for id in "ab"]
    root = project(tmp_path, dict(A=screen(widget("DropDown", options=options, selected="a"), button("Under", [], at(0, -60)))))
    result = play(root, key("Submit"), key("Submit"), *[key("Down")] * 4)
    picked = lambda count: values(root, key("Submit"), key("Submit"), *[key("Down")] * count, key("Submit"))[0].get("W", {}).get("selected", "a")
    assert result["focus"] == "A/W" and [picked(count) for count in range(5)] == ["a", "b", "a", "b", "a"]


def test_unreachable_after_closed_list(tmp_path):
    from scene_flow_master.application import queries
    codes = lambda root: [item.place["element"] for item in queries.validate(saving.load(root))[1] if item.code == "UNREACHABLE_FOCUS"]
    assert codes(listed(tmp_path / "1", 3)) == [] and codes(listed(tmp_path / "2", 3, edge="Stop")) == ["Under"]


def test_going_back_matches_tabs(tmp_path):
    tab = lambda id, x, **more: dict(id=f"T{id}", type="TabButton", group="G", layout=id, rect=at(x, 60), **more)
    root = project(tmp_path, dict(
        A=screen(tab("L1", -60, selected=True), tab("L2", 60), button("Go", [go("B")]), layouts=[dict(layout="L1", initial=True), dict(layout="L2")]),
        B=screen(button("Back", [dict(action="GoBack")])), L1=scene("Layout", group="G"), L2=scene("Layout", group="G")))
    steps = click("TL2"), IDLE, click("Go"), IDLE, click("Back"), IDLE
    found = values(root, *steps)[0]
    assert play(root, *steps)["layouts"] == ["L2"] and found["TL2"]["selected"] and not found["TL1"]["selected"]


def test_list_end_with_short_row_and_unused_input(tmp_path):
    """指示書の README で説明する、端の扱い。"""
    root = listed(tmp_path / "1", 5, edge="Stop", columns=3)
    # 2 行目に 3 列目がないので、最後の項目へ移る
    assert play(root, key("Down"), key("Right"), key("Right"), key("Down"))["focus"] == "A/L#4"

    def change(edge):
        root = listed(tmp_path / edge, 1, edge=edge)
        path = root / "Scenes/Screens/A.json"
        data = json.loads(path.read_text("utf-8")) | dict(triggers=[dict(id="T", event="Input", input="Down", actions=[dict(action="PlaySe", asset="Decide")])])
        path.write_text(json.dumps(data), "utf-8", newline="\n")
        return len(play(root, key("Down"), key("Down"))["sounds"])
    # 止まったときは、部品が使わなかった入力とする
    assert change("Stop") == 1 and change("Loop") == 1 and change("Exit") == 0
