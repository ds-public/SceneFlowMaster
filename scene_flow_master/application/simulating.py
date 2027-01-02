"""手順のとおりにプレビューを進める。documents/04-CliSpecification.md 第 3.5 節。"""

from pathlib import Path

from ..adapters import images, json_io
from ..core import assembling, guiding, layout
from ..core.player import Player
from ..core.problem import Problem, Problems
from ..core.tweening import milliseconds
from . import rendering


def read(raw):
    found = []
    data = json_io.load(raw, "SimulationScript", found.append)
    if data is None:
        raise Problems(found)
    for number, step in enumerate(data["steps"]):
        wrong = None
        if step["do"] == "Wait" and ("seconds" in step) == ("until" in step):
            wrong = "seconds か until の、どちらか 1 つを指定してください。"
        elif step["do"] == "Click" and sum(key in step for key in ("element", "position", "button")) != 1:
            wrong = "element、position、button の、どれか 1 つを指定してください。"
        elif step["do"] in ("LongPress", "Drag") and ("element" in step) == ("position" in step):
            wrong = "element か position の、どちらか 1 つを指定してください。"
        elif step["do"] == "Hover" and "element" in step and "position" in step:
            wrong = "element と position は、同時に指定できません。"
        elif step["do"] == "Input" and step.get("device") == "Mouse" and step["input"] != "Cancel":
            wrong = "device の Mouse は、右ボタンを表します。Cancel だけで使えます。"
        elif step["do"] == "Stick" and "left" not in step and "right" not in step:
            wrong = "left か right を指定してください。"
        if wrong:
            found.append(Problem("INVALID_VALUE", wrong, operation=number))
    if found:
        raise Problems(found)
    return data


def picture(player, painter):
    """今の画面の画像。"""
    return painter.image(player.area, player.items(painter))


def run(project, script, output=None):
    size = rendering.area(project.model, script.get("size"))
    player = Player(project.model, size, images.painter(project).fonts, script.get("start"), script.get("screen"),
                    state=script.get("state"), caller=script.get("caller"))
    player.pad = script.get("gamepad", player.pad)
    steps, errors = [], []
    # 始めたときに鳴った BGM は、最初の手順に含める
    sounds = log = 0
    for number, step in enumerate(script["steps"]):
        # 待つ間に始まる動作は、前の操作の続きなので、残りの指定を引き継ぐ
        if step["do"] != "Wait" or "choose" in step:
            player.choices = list(step.get("choose", ()))
        extra = {}
        try:
            if player.question:
                _answer(player)
            extra = _perform(project, player, step, output) or {}
            _answer(player)
        except Problem as problem:
            errors.append(Problem(problem.code, problem.message, **{**problem.place, "operation": number}))
        steps.append(dict(step=number, do=step["do"], time=player.now / 1000) | extra | state(player) | dict(
            sounds=[item | dict(time=item["time"] / 1000) for item in player.sounds[sounds:]],
            actions=[item | dict(time=item["time"] / 1000) for item in player.log[log:]]))
        sounds, log = len(player.sounds), len(player.log)
        if errors and errors[-1].code != "EXPECTATION_FAILED":
            break  # 続けても、意味のある結果にならない
    if errors:
        raise Problems(errors, dict(steps=steps))
    return dict(steps=steps)


def _answer(player):
    """行き先を指定していない分岐か、結果を指定していない処理に達していれば、エラーとする。"""
    if player.question:
        names, call = "、".join(player.question.names), player.question.call
        if call:
            raise Problem("INVALID_VALUE", f"処理 {call} の結果を待っています。この動作を始めた手順（ダイアログの続きなら、ダイアログを開いた手順）の choose か、確認用データの calls で、"
                          f"結果を {names} から指定してください。", path="choose")
        raise Problem("INVALID_VALUE", f"分岐に達しました。この動作を始めた手順（ダイアログの続きなら、ダイアログを開いた手順）の choose で、行き先を {names} から指定してください。", path="choose")


def state(player):
    """手順の後の状態。"""
    focus = player.position
    # スクリーンがなければ、始めたシーンのステートとする
    main = player.screen or next(iter(player.base() + player.dialogs), None)
    return dict(screen=player.screen and player.screen.id, layouts=[shown.id for shown in player.base() if shown is not player.screen],
                dialogs=[shown.id for shown in player.dialogs if not shown.common], commonDialog=any(shown.common for shown in player.dialogs),
                toasts=[dict(slot=shown.action["slot"], text=shown.action["text"]) for shown in player.scenes() if shown in player.toasts],
                state=main and main.state, calls=list(main.callers) if main else [],
                states={shown.id: shown.state for shown in player.base() + player.dialogs if shown.state},
                history=[item["screen"] for item in player.history], focus=focus and "/".join(focus), cursor=player.drawn_cursor() is not None,
                indices=player.indices, selections=player.selections, bgm=player.bgm, mode=player.mode, guides=_guides(player), idle=player.idle, ended=player.ended)


def _guides(player):
    """共通のガイドに示しているもの。"""
    bar, found = player.guide_bar(), []
    for element in bar.document.data["elements"][0]["children"] if bar else ():
        if element["type"] == "InputGuide":
            found.append(dict(icon=guiding.icon(player.project, element, player.device), text=""))
        else:
            found[-1]["text"] = element["text"]["value"]
    return found


def _find(player, name):
    """表示中のシーンの部品を、手前から探す。シーン/部品 と書けば、シーンを決められる。"""
    scene, _, rest = name.partition("/")
    order = (player.base() + player.dialogs)[::-1]
    for shown, key in [(shown, rest) for shown in order if shown.id == scene and rest] + [(shown, name) for shown in order]:
        node = player._target(player.stage(shown), key)
        if node:
            return shown, node, key
    raise Problem("UNKNOWN_ID", f"表示中のシーンに、部品 {name} はありません。", path="element", value=name)


def _text(player, name):
    """部品が示している文。"""
    element = _find(player, name)[1].element
    if "text" in element:
        return element["text"]["value"]
    if element["type"] == "TextInput":
        return element["value"]
    raise Problem("INVALID_VALUE", f"部品 {name} は、文を示しません。", path="texts", value=name)


def _tab(player, step):
    """item の番号の、タブビューのタブ。タブビューでなければ None。"""
    shown, view, _ = _find(player, step["element"])
    if view.element["type"] != "TabView":
        return None
    node = next((node for node in view.children if (node.path[-1] if node.number is None else node.number) == step["item"]), None)
    if node is None:
        raise Problem("UNKNOWN_ID", f"タブビュー {step['element']} に、番号 {step['item']} のタブはありません。", path="item", value=step["item"])
    return shown, node, node.key


def _aim(player, step):
    """(点, 部品に当たるか)。部品は、中央を指す。"""
    if "position" in step:
        return tuple(map(float, step["position"])), True
    if "button" in step:
        if not player.top or not player.top.common:
            raise Problem("UNKNOWN_ID", "汎用ダイアログを表示していないため、button は使えません。", path="button", value=step["button"])
        step = dict(element=f"{assembling.COMMON}/Button{step['button']}")
    name, view = step["element"] + (f"#{step['item']}" if "item" in step else ""), None
    if "item" in step:
        view = _tab(player, step)
    shown, node, key = view or _find(player, name)
    point = layout.apply(node.matrix, [size / 2 for size in node.size])
    if not player.operable:
        return point, True  # 操作を受け付けないことは、結果で示す
    found = player._catch(point)
    return point, bool(found) and found[0] is shown and (found[2] == key or found[2].startswith((f"{key}/", f"{key}#")))


def _perform(project, player, step, output):
    match step["do"]:
        case "Wait":
            if "until" in step:
                player.settle()
            else:
                player.advance(milliseconds(step["seconds"]))
        case "Hover":
            if "element" not in step and "position" not in step:
                player.pointer_move(None)
                return None
            point, hit = _aim(player, step)
            player.pointer_move(point)
            return dict(result="Hidden" if not hit else "Accepted" if player.hover() else "Unused")
        case "Click" | "LongPress" | "Drag" as kind:
            point, hit = _aim(player, step)
            if not hit:
                return dict(result="Hidden")
            touch = step.get("touch", False)
            if not touch:
                player.pointer_move(point)
            result = player.pointer_down(point, touch)
            if result not in ("Accepted", "Missed"):  # 何もないところを押すと、ダイアログの外側を押したことになる
                player.pressed = None
                return dict(result=result)
            if kind == "LongPress":
                node = _find(player, step["element"])[1] if "element" in step else None
                player.advance(milliseconds(node.element.get("longPress", 0.5) if node else 0.5))
            elif kind == "Drag":
                point = tuple(a + float(b) for a, b in zip(point, step["by"]))
                player.pointer_move(point)
            return dict(result=player.pointer_up(point))
        case "Input":
            result = player.press(step["input"], step.get("device", "Keyboard"))
            if "seconds" in step:
                player.advance(milliseconds(step["seconds"]))
            player.release(step["input"])
            return dict(result=result)
        case "Stick":
            result = player.tilt(step.get("left", (0, 0)), step.get("right", (0, 0)))
            player.advance(milliseconds(step["seconds"]))
            player.tilt()
            return dict(result=result)
        case "SetValue":
            shown, node, key = _find(player, step["element"])
            return dict(result=player.set_value(shown.id, key, step["value"]))
        case "RuntimeEvent":
            return dict(result=player.runtime_event(step["name"]))
        case "Resize":
            player.area = rendering.area(project.model, step["size"])
        case "Capture":
            if output is None:
                raise Problem("INVALID_ARGUMENT", "Capture を使うときは、--output-dir を指定してください。")
            folder = Path(output).resolve()
            path = (folder / step["file"]).resolve()
            if not path.is_relative_to(folder):
                raise Problem("INVALID_VALUE", "file には、出力するフォルダの中を指定してください。", path="file", value=step["file"])
            return dict(output=str(rendering.save(picture(player, images.painter(project)), path)))
        case "Expect":
            _expect(player, step)
    return None


def _expect(player, step):
    now, wrong = state(player), []
    for key in ("screen", "layouts", "dialogs", "commonDialog", "toasts", "state", "calls", "states", "focus", "bgm", "mode", "ended"):
        if key not in step:
            continue
        wanted, found = step[key], now[key]
        same = wanted == found or key == "layouts" and sorted(wanted) == sorted(found) \
            or key == "focus" and wanted and found and found.partition("/")[2] == wanted
        if not same:
            wrong.append(f"{key} は {found} です（期待値は {wanted}）。")
    for key, value in ((item["key"], item["value"]) for item in step.get("indices", ())):
        if now["indices"].get(key) != value:
            wrong.append(f"番号 {key} は {now['indices'].get(key)} です（期待値は {value}）。")
    for key, value in ((item["key"], item["value"]) for item in step.get("selections", ())):
        if key not in now["selections"]:
            raise Problem("UNKNOWN_ID", f"選んだもの {key} は定義されていません。", path="selections", value=key)
        if (found := now["selections"][key]) != value or isinstance(found, bool) != isinstance(value, bool):
            wrong.append(f"選んだもの {key} は {found} です（期待値は {value}）。")
    for name, value in ((item["key"], item["value"]) for item in step.get("texts", ())):
        if (found := _text(player, name)) != value:
            wrong.append(f"{name} の文は「{found}」です（期待値は「{value}」）。")
    if wrong:
        raise Problem("EXPECTATION_FAILED", "".join(wrong))
