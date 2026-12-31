"""トーストと汎用ダイアログの編集画面と、それらを開く動作の編集。"""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("pytestqt")

from PySide6.QtWidgets import QPushButton

from scene_flow_master.application import flowing, queries, saving
from scene_flow_master.gui import notice_pages
from test_desk import empty, leaves, plainly, silent, value_at  # noqa: F401
from test_scene_page import sample

shop = sample("ForestShop")
QUIT = "Title", "Quit", "Quit_Click"


def press(hand, box, text):
    next(item for item in box.findChildren(QPushButton) if item.text() == text and item.isVisibleTo(box)).click()


def change(hand, page, values):
    for name, value in values.items():
        name = f"{page.path}.{name}"
        field = page.fields[name]
        if isinstance(field, notice_pages.Maybe):
            if value is None or not field.box.isChecked():
                field.box.click()
            if value is not None:
                field.inner.setValue(value)
        elif value is None:
            empty(page, name)
        else:
            hand.fill(page, **{name: value})
        assert plainly(value_at(hand.model.project.data, name)) == plainly(value) == plainly(field.known), name


def wanted(hand, path):
    """画面で編集できなければならない項目。動きは、時間の軸で編集する。"""
    return {name for name in leaves(hand.model.schemas["SceneFlowProject"]) if name.startswith(path + ".") and ".tweens" not in name}


# ---- トースト

def test_every_toast_setting(shop):
    window = shop.window
    press(shop, window.flow, "トースト…")
    page = window.tabs.currentWidget()
    assert isinstance(page, notice_pages.ToastPage) and page.slots.count() == 4 and "使わない" in page.slots.item(1).text()
    page.slots.setCurrentRow(2)
    assert page.path == "toast.slots.2" and set(page.fields) == wanted(shop, page.path)
    values = dict(enabled=True, name="右上", anchor=[0.5, 0.5], pivot=[0, 1], position=[3, -4], minWidth=20, maxWidth=120, padding=[1, 2, 3, 4], font="DefaultFont", size=24,
                  align="Left", lineSpacing=3, style="Button", duration=0.5, overlap="Stack", direction="Left", spacing=7)
    assert {f"{page.path}.{name}" for name in values} == set(page.fields)
    change(shop, page, values)
    change(shop, page, dict(maxWidth=None, size=None, font=None, style=None))
    assert "右上" in page.slots.item(2).text() and "使わない" not in page.slots.item(2).text() and not window.asked
    # 最小が最大を超える値は、受け付けない
    change(shop, page, dict(maxWidth=50))
    window.replies[:] = [0]
    shop.fill(page, **{"toast.slots.2.minWidth": 80})
    assert len(window.asked) == 1 and float(page.fields["toast.slots.2.minWidth"].known) == 20
    assert queries.validate(window.project)[0] == []
    window.save()
    assert saving.load(window.project.root).model.project.data["toast"]["slots"]["2"]["name"] == "右上"


def test_toast_sample_and_play(shop):
    window, page = shop.window, shop.window.open_toast()
    assert window.open_toast() is page and page.size_label.text() == "大きさ 208×24"
    page.text.setPlainText("一行目\n二行目")
    assert page.size_label.text() == "大きさ 208×38" and not window.session.dirty
    now = [0.0]
    page.clock = lambda: now[0]
    page.play()
    seen = []
    for step in range(40):
        now[0] = step * 0.05
        if page.timer.isActive():
            page.tick()
            seen.append(page.moment and page.moment[0])
    assert list(dict.fromkeys(seen)) == ["enter", None, "exit"] and not page.timer.isActive()
    # 動きを変える。元に戻せる
    page.tweens.show_phase("enter")
    page.tweens.add(None, "opacity")
    page.tweens.show_time(30)
    assert page.moment == ("enter", 30) and [item["property"] for item in page.values["tweens"]["enter"]] == ["position", "opacity"]
    window.undo()
    assert len(page.values["tweens"]["enter"]) == 1 and not window.session.dirty
    window.close_tab(window.tabs.indexOf(page))
    assert not window.notices()


# ---- 汎用ダイアログ

def test_every_dialog_setting(shop):
    window = shop.window
    press(shop, window.flow, "汎用ダイアログ…")
    page = window.tabs.currentWidget()
    assert isinstance(page, notice_pages.CommonDialogPage) and set(page.fields) == wanted(shop, "commonDialog")
    lines = dict(font="DefaultFont", size=24, color="#FF112233", lineSpacing=2)
    values = dict(minWidth=200, maxWidth=300, maxHeight=180, padding=[1, 2, 3, 4], titleSpacing=5, buttonsSpacing=6, style="Button")
    values |= {f"{part}.{name}": value for part in ("title", "message") for name, value in lines.items()}
    values |= {f"button.{name}": value for name, value in dict(style="Tab", height=30, minWidth=40, maxWidth=100, padding=[4, 3, 2, 1], spacing=9, font="DefaultFont", size=12).items()}
    assert {f"commonDialog.{name}" for name in values} == set(page.fields)
    change(shop, page, values)
    change(shop, page, dict(maxWidth=None, maxHeight=None, style=None) | {"button.style": None, "title.size": None})
    assert not window.asked and queries.validate(window.project)[0] == []
    window.go(dict(file=shop.model.project.file, path="commonDialog.button.maxWidth"))
    assert window.tabs.currentWidget() is page


def test_dialog_sample(shop):
    page = shop.window.open_common_dialog()
    first = page.size_label.text()
    page.title_text.setPlainText("")
    assert page.size_label.text() != first and page.sample()["title"] is None
    page.button_text.setPlainText("\n".join(["とても長い名前のボタン"] * 4))
    assert "収まりません" in page.canvas.message
    page.button_text.setPlainText("はい")
    assert not page.canvas.message
    page.message_text.setPlainText("\n".join(map(str, range(30))))
    page.wheel((192, 120), 0, 20)
    page.wheel((192, 120), 0, 20)
    page.wheel((192, 120), 0, -20)
    assert page.scroll_places == {"Message": (0, 14)}
    # 文が短くなれば、動かした量も戻る
    page.message_text.setPlainText("短い")
    assert page.scroll_places == {"Message": (0, 0)} and not shop.window.session.dirty


# ---- 動作の編集

def quits(shop):
    return flowing.actions(shop.window.project, flowing.Place(*QUIT, "Click", None))


def test_edit_common_dialog_action(shop):
    editor = shop.press("Title", QUIT[2]).editor
    shown = [row.text(0) for row in editor.rows.values()]
    assert shown == ["汎用ダイアログを開く「ゲームを終わりますか？」", "▷ 0：はい のとき", "アプリケーションを終了する", "▷ 1：いいえ のとき"]
    editor.tree.setCurrentItem(editor.rows[(0,)])
    assert editor.form.fields["cancelButton"].currentText() == "1：いいえ"
    shop.fill(editor.form, title=True)
    shop.fill(editor.form, **{"title.text": "確認", "title.key": "quit.title", "title.align": "Left", "message.text": "終わる？", "button.1": "やめる", "button.1.key": "no",
                              "buttonAlign": "Right", "initialButton": 0, "closeOnBackdrop": True, "backdrop": "#00000000"})
    assert editor.form.fields["cancelButton"].currentText() == "1：やめる"
    assert quits(shop) == [dict(action="OpenCommonDialog", title=dict(text="確認", key="quit.title", align="Left"), message=dict(text="終わる？"),
                                buttons=[dict(text="はい"), dict(text="やめる", key="no")], buttonAlign="Right", cancelButton=1, closeOnBackdrop=True, backdrop="#00000000",
                                results={"0": [dict(action="Quit")]})]
    editor.tree.setCurrentItem(editor.rows[(0, "results", "-1")])
    editor.add("GoBack")
    editor.tree.setCurrentItem(editor.rows[(0,)])
    press(shop, editor.form, "ボタンを追加")
    assert editor.value((0,))["buttons"][2] == dict(text="ボタン")
    # 前のボタンを消すと、番号で示すものが、前へ詰まる
    editor.drop_button(0)
    item = quits(shop)[0]
    assert [button["text"] for button in item["buttons"]] == ["やめる", "ボタン"] and item["cancelButton"] == 0 and list(item["results"]) == ["-1"]
    shop.fill(editor.form, closeOnBackdrop=False)
    assert "-1" not in quits(shop)[0].get("results", {}) and not shop.window.asked


def test_add_notice_actions(shop):
    editor = shop.press("Title", QUIT[2]).editor
    editor.tree.setCurrentItem(editor.rows[(0, "results", "1")])
    editor.add("ShowToast")
    shop.fill(editor.form, text="またね\n明日", key="bye", slot=0)
    editor.form.fields["duration"].box.click()
    editor.form.fields["duration"].inner.setValue(3)
    assert quits(shop)[0]["results"]["1"] == [dict(action="ShowToast", text="またね\n明日", key="bye", duration=3)]
    # トーストは、線にも端子にもしない
    assert "Message" not in shop.window.flow.view.node_items and not any(edge.link.action == "ShowToast" for edge in shop.window.flow.view.edge_items)
    editor.tree.setCurrentItem(None)
    editor.add("OpenCommonDialog")
    assert quits(shop)[1]["buttons"] == [dict(text="決定"), dict(text="キャンセル")] and queries.validate(shop.window.project)[0] == []
    # 使うスロットがなければ、加えられない
    shop.window.edit([dict(op="SetProject", values=dict(toast=dict(slots={"0": dict(enabled=False)})))], "x")
    editor.fill_menu()
    entry = next(entry for entry in editor.menu.actions() if entry.text() == "トーストを表示する")
    assert not entry.isEnabled() and "スロット" in entry.toolTip()


def test_shoulder_buttons_in_preview(shop):
    """同じボタンに割り当てた入力は、汎用ダイアログでは文を送り、ほかではタブを替える。"""
    window = shop.window
    long = dict(action="OpenCommonDialog", title=dict(text="\n".join(map(str, range(30)))), message=dict(text="文"), buttons=[dict(text="はい")])
    window.edit([dict(op="SetInteraction", scene="Title", element="Quit", interaction=dict(id="Quit_Click", event="Click", actions=[long]))], "x")
    window.play("Title")
    preview, now = window.preview, [0.0]
    preview.timer.stop()
    preview.clock = lambda: now[0]
    player = preview.playback.player
    player.settle()
    asked = []
    keep = player.press
    player.press = lambda name, *more: (asked.append(name), keep(name, *more))[1]
    preview._device("buttons", "RightShoulder", True)
    preview._device("buttons", "RightShoulder", False)
    assert asked == ["TabNext"]
    node = next(node for node in player.stage(player.screen).walk() if node.element["id"] == "Quit")
    middle = node.matrix[4] + 4, node.matrix[5] + 4
    player.pointer_move(middle), player.pointer_down(middle), player.pointer_up(middle), player.settle()
    for _ in range(2):
        preview._device("buttons", "RightShoulder", True)
        preview._device("buttons", "RightShoulder", False)
    assert asked[1:] == ["ScrollDown"] * 2 and player.top.scroll["Title"][1] > 0
    preview.close()
