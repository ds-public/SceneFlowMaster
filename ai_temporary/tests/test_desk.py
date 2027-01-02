"""素材、スタイル、共通設定の画面と、抑制、履歴、復旧、指示書の出力。"""

import json
import os
from pathlib import Path
import shutil

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("pytestqt")

from PIL import Image
from PySide6.QtCore import QEvent, QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QDropEvent, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from gui_sample import LEFT, NONE, Pad, Silent
from sample import build, tree
from scene_driver import Artist
from scene_flow_master.adapters import autosaves, settings
from scene_flow_master.application import library, queries, saving
from scene_flow_master.core.references import all_references
from scene_flow_master.gui import asset_page, desk
from scene_flow_master.gui.scene_names import LOOKS, STATES
from test_scene_page import SAMPLES, opened, sample

ASSETS = SAMPLES / "ForestShop/Assets"


@pytest.fixture(autouse=True)
def silent(monkeypatch):
    monkeypatch.setattr(desk.Audition, "make", Silent)


@pytest.fixture
def window(qtbot, tmp_path, monkeypatch):
    found = opened(qtbot, monkeypatch, build(tmp_path / "Game"))
    yield found
    found.replies[:] = [1]
    found.close()


@pytest.fixture
def hand(window, monkeypatch):
    return Artist(window, monkeypatch)


shop = sample("ForestShop")


def picture(path, size=(12, 10), color="red"):
    Image.new("RGBA", size, color).save(path)
    return path


def take(hand, files, change=lambda dialog: None):
    """取り込む画面に答えて、取り込む。"""
    hand.answers.append(change)
    hand.window.assets.take([str(file) for file in files])


def asset(hand, id):
    return hand.model.assets.data["assets"][id]


def empty(form, name):
    """一覧から「なし」を選ぶ。"""
    field = form.fields[name]
    field.setCurrentIndex(field.index_of(None))
    field.activated.emit(field.currentIndex())


def show(hand, page):
    hand.window.tabs.setCurrentWidget(page)
    return page


# ---- 素材


def test_import_is_one_step_and_waits_for_save(hand, window, tmp_path, monkeypatch):
    page = show(hand, window.assets)
    root, before = window.session.root, tree(window.session.root)
    files = [picture(tmp_path / "Icon.png"), picture(tmp_path / "絵.png"), shutil.copy(ASSETS / "Se/Buy.wav", tmp_path / "Theme.wav")]

    def answer(dialog):
        assert [row["line"].text() for row in dialog.rows] == ["Icon", "Image1", "Theme"]
        dialog.rows[2]["kinds"].setCurrentIndex(1)
        dialog.check()
        assert dialog.fonts.isHidden() or not dialog.form.isRowVisible(dialog.fonts)
    take(hand, files, answer)
    assert not window.asked and sorted(page.chosen) == ["Icon", "Image1", "Theme"]
    assert asset(hand, "Theme")["kind"] == "Bgm" and asset(hand, "Icon")["provisional"] and len(window.session.undo_stack) == 1
    assert tree(root) == before
    # 保存する前でも、表示と試聴ができる
    page.select("Icon")
    assert page.image_view.canvas.image.width() == 12
    page.select("Theme")
    played = []
    original = Silent.play_bgm
    monkeypatch.setattr(Silent, "play_bgm", lambda self, path, *args: played.append(path) or original(self, path, *args))
    hand.click(page.sound_view, "▶ 試聴")
    assert window.audition.audio.calls[-1][0] == "Bgm" and Path(played[-1]).read_bytes() == (ASSETS / "Se/Buy.wav").read_bytes()
    window.undo()
    assert "Icon" not in hand.model.assets.data["assets"]
    window.redo()
    assert window.save() and (root / asset(hand, "Icon")["path"]).is_file() and queries.validate(saving.load(root))[0] == []


def test_import_shows_what_cannot_be_done(hand, window, tmp_path):
    seen = []

    def answer(dialog):
        rows = dialog.rows
        for text, words in (("Decide", "ほかの素材"), ("frame", "ほかの素材"), ("だめ", ""), ("B", "重複")):
            rows[0]["line"].setText(text)
            seen.append(dialog.notice.text())
            assert not dialog.accept_button.isEnabled() and words in dialog.notice.text(), (text, dialog.notice.text())
        rows[0]["line"].setText("Frame")
        assert dialog.replacing == ["Frame"] and dialog.table.item(0, 3).text() == "差し替える" and dialog.accept_button.isEnabled()
    broken = tmp_path / "B.png"
    picture(broken)
    take(hand, [picture(tmp_path / "A.png"), broken], answer)
    assert len(seen) == 4 and window.assets.image_view.canvas.image is None and asset(hand, "Frame")["border"] == asset(hand, "Frame")["border"]
    broken.write_bytes(b"no")

    def refuse(dialog):
        dialog.finish()
        assert dialog.notice.text() and not dialog.result()
        dialog.reject()
        return True
    count = len(window.session.undo_stack)
    take(hand, [broken], refuse)
    assert len(window.session.undo_stack) == count and not window.asked


def test_import_font_with_license(hand, window, monkeypatch):
    monkeypatch.setattr(asset_page.FileDialog, "getOpenFileNames", lambda *args: ([str(ASSETS / "Fonts/PixelMplus12-Regular.ttf")], ""))
    from scene_flow_master.gui import import_dialog
    monkeypatch.setattr(import_dialog.FileDialog, "getOpenFileName", lambda *args: (str(ASSETS / "Fonts/PixelMplus.LICENSE.txt"), ""))

    def answer(dialog):
        dialog.rows[0]["line"].setText("Dot")
        hand.fill(dialog.fonts, render="Bitmap", baseSize=12)
        dialog.license_button.click()
        dialog.provisional.click()
    hand.answers.append(answer)
    page = show(hand, window.assets)
    page.import_files()
    found = asset(hand, "Dot")
    assert (found["render"], found["baseSize"], found["provisional"]) == ("Bitmap", 12, False) and window.project.bytes(found["license"])
    page.select("Dot")
    view = page.font_view
    assert [view.sizes.itemData(index) for index in range(3)] == [12, 24, 36] and view.letters.image.width() > 50
    view.words.setText("A\U0001F600")
    assert "\U0001F600" in view.notice.text()
    hand.fill(page.form, render="Smooth")
    assert asset(hand, "Dot")["baseSize"] is None and view.sizes.count() == 8
    hand.fill(page.form, render="Bitmap")
    assert asset(hand, "Dot")["baseSize"] == 12


def test_asset_settings_and_border(hand, window, tmp_path):
    page = show(hand, window.assets)
    page.select("Frame")
    hand.fill(page.form, name="枠", memo="本番は、金属の枠", filter="Linear", provisional=True, border=[1, 2, 3, 1])
    found = asset(hand, "Frame")
    assert (found["name"], found["memo"], found["filter"], found["provisional"]) == ("枠", "本番は、金属の枠", "Linear", True)
    assert [float(value) for value in found["border"]] == [1, 2, 3, 1]
    # 左の線を、右へ 1 画素分だけドラッグする
    canvas = page.image_view.canvas
    rect, scale = canvas.frame()
    start = QPointF(canvas.lines()[0], rect.top() + scale * 3)
    for kind, spot, held in ((QEvent.Type.MouseButtonPress, start, LEFT), (QEvent.Type.MouseMove, start + QPointF(scale, 0), LEFT),
                             (QEvent.Type.MouseButtonRelease, start + QPointF(scale, 0), Qt.MouseButton.NoButton)):
        QApplication.sendEvent(canvas, QMouseEvent(kind, spot, canvas.mapToGlobal(spot), LEFT, held, NONE))
    assert [float(value) for value in asset(hand, "Frame")["border"]] == [2, 2, 3, 1]
    hand.fill(page.form, border=None)
    assert asset(hand, "Frame")["border"] is None and page.image_view.canvas.border is None
    hand.fill(page.form, id="Edge")
    assert page.chosen == ["Edge"] and "Frame" not in hand.model.assets.data["assets"] and queries.validate(window.project)[0] == []
    hand.fill(page.form, id="Decide")
    assert "存在" in window.asked[-1][1] and page.form.fields["id"].text() == "Edge"


def test_replace_keeps_settings(hand, window, tmp_path, monkeypatch):
    page = show(hand, window.assets)
    page.select("Frame")
    hand.fill(page.form, memo="残す", border=[1, 1, 1, 1])
    users = queries.refs(window.project, "asset", "Frame")
    monkeypatch.setattr(asset_page.FileDialog, "getOpenFileName", lambda *args: (str(picture(tmp_path / "New.png", (20, 20), "blue")), ""))
    hand.click(page.form, "差し替え…")
    assert not window.asked and page.image_view.canvas.image.width() == 20
    assert asset(hand, "Frame")["memo"] == "残す" and asset(hand, "Frame")["border"] and queries.refs(window.project, "asset", "Frame") == users


def test_filter_marks_and_delete(hand, window, tmp_path):
    page = show(hand, window.assets)
    take(hand, [picture(tmp_path / "Free.png"), picture(tmp_path / "Free2.png")])
    shown = lambda: [page.list.item(row).data(Qt.ItemDataRole.UserRole) for row in range(page.list.count()) if not page.list.item(row).isHidden()]
    page.only_unused.click()
    assert shown() == ["Free", "Free2"]
    hand.click(page.form, "仮の印を外す")
    page.only_provisional.click()
    assert shown() == []
    page.select("Free")
    assert page.chosen == ["Free"] and not page.only_unused.isChecked()
    page.kind_box.setCurrentIndex(page.kind_box.index_of("Se"))
    page.kind_box.activated.emit(0)
    assert shown() == ["Decide"] and page.chosen == []
    page.select("Decide")
    hand.click(page.form, "削除")
    assert "参照" in window.asked[-1][1] and "Decide" in hand.model.assets.data["assets"]
    page.select("Free", "Free2")
    window.replies[:] = [0]
    hand.click(page.form, "削除")
    assert not {"Free", "Free2"} & set(hand.model.assets.data["assets"])


def test_drop_files(hand, window, tmp_path, qtbot):
    page = show(hand, window.assets)
    data = QMimeData()
    data.setUrls([QUrl.fromLocalFile(str(picture(tmp_path / "Dropped.png")))])
    hand.answers.append(lambda dialog: None)
    page.dropEvent(QDropEvent(QPointF(5, 5), Qt.DropAction.CopyAction, data, LEFT, NONE))
    qtbot.waitUntil(lambda: page.chosen == ["Dropped"], timeout=3000)


def test_unsaved_asset_survives_autosave_and_plays(hand, window, tmp_path):
    root = window.session.root
    take(hand, [picture(tmp_path / "Icon.png")])
    window.autosave()
    token = window.session.kept
    # 強制終了の後と同じ状態にする
    window.session.kept = None
    window.session.discard()
    assert [item["id"] for item in autosaves.listing(root)] == [token]

    def restore(dialog):
        assert dialog.table.rowCount() == 1 and "続き" in dialog.table.item(0, 1).text()
        dialog.restore_button.click()
        assert dialog.result()
        return True
    hand.answers.append(restore)
    window.show_autosaves()
    assert "Icon" in hand.model.assets.data["assets"] and window.session.dirty and window.project.bytes(asset(hand, "Icon")["path"])
    assert window.save() and autosaves.listing(root) == []


def test_discard_autosave(hand, window):
    window.edit([dict(op="SetProject", values=dict(memo="x"))], "x")
    window.autosave()
    window.session.kept = None
    window.session.discard()

    def discard(dialog):
        dialog.discard_button.click()
        assert dialog.table.rowCount() == 1 and window.asked
        window.replies[:] = [0]
        dialog.discard_button.click()
        assert dialog.table.rowCount() == 0 and not dialog.restore_button.isEnabled()
        dialog.accept()
        return True
    hand.answers.append(discard)
    window.show_autosaves()
    assert autosaves.listing(window.session.root) == []


# ---- スタイルと、登録した Tween


def test_style_states(shop):
    window, page = shop.window, show(shop, shop.window.styles)
    page.select("Button")
    states = lambda: shop.model.styles.data["styles"]["Button"]["states"]
    before = page.images["Hover"].copy()
    cell = page.states_view.cells()["Hover"]
    QTest.mouseClick(page.states_view, LEFT, NONE, cell.center().toPoint())
    assert page.state == "Hover" and page.form.fields["state"].known == "Hover"
    values = dict(background="#FF102030", tint="#FF405060", textColor="#FF708090", fillColor="#FFA0B0C0", borderColor="#FF111111", borderWidth=2, cornerRadius=3, scale=1.1,
                  opacity=0.75, image="Window", fillImage="Window", markImage="Window")
    assert set(values) == set(LOOKS)
    for name, value in values.items():
        shop.fill(page.form, **{name: value})
        got = states()["Hover"][name]
        assert (got if isinstance(value, str) else float(got)) == value, name
    assert page.images["Hover"] != before and not window.asked
    for name in LOOKS:
        page.titles[name][1].click()
    assert "Hover" not in states() and page.images["Hover"] == page.images["Normal"] or "Focused" in states()
    # 引き継いだ色と同じ色も、指定として残せる
    now = page.form.fields["textColor"].known
    shop.fill(page.form, textColor=now)
    assert states()["Hover"] == dict(textColor=now)
    # 「通常」の画像は、ほかの状態だけでは外せない
    empty(page.form, "image")
    assert "外せません" in window.asked[-1][1] and page.form.fields["image"].known == "ButtonFrame"
    page.show_state("Normal")
    empty(page.form, "image")
    assert "image" not in states()["Normal"] and page.form.fields["image"].known is None


def test_style_list(shop, monkeypatch):
    window, page = shop.window, show(shop, shop.window.styles)
    name = lambda text: shop.answers.append(lambda dialog: dialog.line.setText(text))
    name("New")
    page.add_style()
    assert page.style == "New"
    shop.fill(page.form, name="新しい", memo="説明", stateDuration=0.2)
    name("Copy")
    page.duplicate_style()
    styles = shop.model.styles.data["styles"]
    assert page.style == "Copy" and styles["Copy"] == styles["New"] and float(styles["New"]["stateDuration"]) == 0.2
    page.select("Button")
    name("Main")
    page.rename_style()
    assert page.style == "Main" and queries.validate(window.project)[0] == [] and queries.refs(window.project, "style", "Main")["references"]
    window.replies[:] = [0, 0]
    page.delete_style()
    assert "Main" in shop.model.styles.data["styles"] and window.asked
    page.select("Copy")
    window.replies[:] = [0]
    page.delete_style()
    assert "Copy" not in shop.model.styles.data["styles"] and page.style
    # 見本の種類と背景は、個人用の設定に残す
    for index in range(page.part.count()):
        page.part.setCurrentIndex(index)
        page.part.activated.emit(index)
        assert set(page.images) == set(STATES) and not page.states_view.error
    page.set_back("#00000000")
    assert settings.load()["stylePart"] == library.SAMPLES[-1] and page.back_color is None and not window.session.undo_stack[-1][0].startswith("見本")


def test_style_page_follows_another_project(shop, tmp_path):
    """スタイルを選んだまま、同じ ID のない別のプロジェクトを開ける。"""
    window = shop.window
    window.tabs.setCurrentWidget(window.styles)
    window.styles.select("Button")
    shutil.copytree(SAMPLES / "TaskBoard", tmp_path / "Other", ignore=shutil.ignore_patterns(".SceneFlowMaster", "Output"))
    window.open_project(tmp_path / "Other")
    window.tabs.setCurrentWidget(window.styles)
    assert window.project.root == tmp_path / "Other" and window.styles.style in window.styles.styles


def test_presets(shop):
    window, page = shop.window, show(shop, shop.window.styles)
    shop.answers.append(lambda dialog: dialog.line.setText("Pop"))
    page.add_preset()
    panel = page.preset_panel
    presets = lambda: shop.model.styles.data["tweenPresets"]
    assert page.preset == "Pop" and page.views.currentWidget() is page.motion
    shop.choose(panel.add_menu, "位置")
    shop.fill(panel.form, offset=[-20, 0], duration=0.4, delay=0.1)
    assert float(presets()["Pop"]["tweens"]["enter"][1]["duration"]) == 0.4
    still = page.motion_view.image.copy()
    panel.show_time(200)
    assert page.motion_view.image != still
    panel.stop()
    assert page.motion_view.image == still
    panel.show_phase("exit")
    panel.pick((None, 0))
    panel.delete()
    assert presets()["Pop"]["tweens"]["exit"] == [] and len(presets()["Pop"]["tweens"]["enter"]) == 2
    shop.fill(page.form, name="弾む", memo="小さな窓に")
    shop.answers.append(lambda dialog: dialog.line.setText("Pop2"))
    page.duplicate_preset()
    assert page.preset == "Pop2" and presets()["Pop2"] == presets()["Pop"]
    shop.answers.append(lambda dialog: dialog.line.setText("Pop3"))
    page.rename_preset()
    window.replies[:] = [0]
    page.delete_preset()
    assert list(presets()) == ["Pop"] and page.style
    # 当てはめたシーンは、登録した内容を変えても変わらない
    sheet = shop.open("Title")
    sheet.canvas.choose(["Logo"])
    shop.choose(sheet.tween_panel.preset_menu, "Pop")
    applied = shop.element("Logo")["tweens"]
    show(shop, page)
    page.select(None, "Pop")
    panel.show_phase("enter")
    panel.pick((None, 0))
    shop.fill(panel.form, duration=0.9)
    assert shop.element("Logo")["tweens"] == applied and not window.session.saved.model.styles.data["tweenPresets"]


# ---- 共通設定


def leaves(schema, path=()):
    """欄で編集する項目。配列と、内容のない表は、1 つの項目とする。"""
    for name, item in schema["properties"].items():
        if name in ("type", "formatVersion", "inputs"):
            continue
        yield from leaves(item, (*path, name)) if "properties" in item else [".".join((*path, name))]


def value_at(data, name):
    for part in name.split("."):
        data = data.get(part)
    return data


def plainly(value):
    return [float(item) for item in value] if isinstance(value, list) else value if isinstance(value, (str, bool, type(None))) else float(value)


def test_every_setting(shop):
    window, page = shop.window, show(shop, shop.window.common)
    # トーストと汎用ダイアログは、それぞれの画面で編集する
    # 実データの設定は、test_data_pages.py で確かめる
    data = {"tables.path", "selections", "testData", "callFailed"}
    wanted = {name for name in leaves(shop.model.schemas["SceneFlowProject"]) if not name.startswith(("toast.", "commonDialog."))}
    assert data <= wanted
    assert wanted == {name for name in page.fields if not name.endswith("-play")}
    wanted -= data
    window.replies[:] = [0]
    shop.fill(page, **{"resolution.mode": "Variable"})
    assert len(window.asked) == 1
    values = {"name": "森", "memo": "試し", "startScreen": "Shop", "resolution.size": [400, 300], "resolution.minSize": [220, 150],
              "font.asset": "DefaultFont", "font.size": 24, "fade.enabled": True, "fade.color": "#FF112233", "fade.out": 0.5, "fade.hold": 0.25, "fade.in": 0.75, "fade.overlapTween": True,
              "se.focus": "Buy", "se.submit": "Buy", "se.cancel": None, "se.disabled": "Buy",
              "cursor.hover": "Pointer", "cursor.pointer.image": "Hand", "cursor.pointer.hotspot": [0.5, 0.5], "cursor.focus.image": "Window",
              "cursor.stick.image": "Hand", "cursor.stick.speed": 2, "cursor.stick.slow": 0.5, "cursor.stick.scroll": 1.5,
              "cursor.focus.anchor": [1, 1], "cursor.focus.pivot": [0, 0], "cursor.focus.offset": [3, -4], "cursor.focus.fit": "Frame", "cursor.focus.padding": [1, 2, 3, 4],
              "guideBar.enabled": False, "guideBar.anchor": [0.5, 1], "guideBar.pivot": [0.5, 1], "guideBar.position": [3, -8], "guideBar.iconSize": [36, 24], "guideBar.gap": 6,
              "guideBar.spacing": 20, "guideBar.padding": [1, 2, 3, 4], "guideBar.font": "DefaultFont", "guideBar.size": 24, "guideBar.style": "Window", "gamepad.swapOnSwitch": False}
    assert wanted - {"resolution.mode"} == set(values)
    for name, value in values.items():
        empty(page, name) if value is None else shop.fill(page, **{name: value})
        assert plainly(value_at(shop.model.project.data, name)) == plainly(value), name
        assert plainly(page.fields[name].known) == plainly(value), name
    assert len(window.asked) == 1 and queries.validate(window.project)[0] == []
    # 狭めると、最小の広さも合わせて直す
    shop.fill(page, **{"resolution.size": [150, 80]})
    assert [int(item) for item in shop.model.project.data["resolution"]["minSize"]] == [150, 80]
    window.replies[:] = [0]
    shop.fill(page, **{"resolution.mode": "Fixed"})
    assert shop.model.project.data["resolution"].get("minSize") is None and not page.fields["resolution.minSize"].isEnabled()
    page.fields["se.focus-play"].click()
    assert window.audition.audio.calls[-1][0] == "Se" and not page.fields["se.cancel-play"].isEnabled()


def test_bitmap_font_size_is_kept_usable(shop):
    window, page = shop.window, show(shop, shop.window.common)
    field = page.fields["font.size"]
    field.setValue(13)
    assert float(shop.model.project.data["font"]["size"]) == 24 == field.value()
    field.setValue(23)
    assert float(shop.model.project.data["font"]["size"]) == 12
    field.setValue(40)
    assert float(shop.model.project.data["font"]["size"]) == 36 and queries.validate(window.project)[0] == []


def test_inputs(shop):
    window, page = shop.window, show(shop, shop.window.common)
    panel, inputs = page.inputs, lambda: shop.model.project.data["inputs"]
    shop.choose(panel.menus["keys"], "文字", "W")
    assert inputs()["Submit"]["keys"] == ["Enter", "Space", "W"] and "Up" in panel.notice.text()
    shop.choose(panel.menus["buttons"], "左の肩ボタン")
    shop.click(panel.chips["keys"], "Enter　×")
    assert inputs()["Submit"]["keys"] == ["Space", "W"] and inputs()["Submit"]["buttons"] == ["South", "LeftShoulder"]
    shop.fill(panel.form, name="決める")
    shop.click(panel, "既定に戻す")
    assert inputs()["Submit"]["name"] == "決定" and inputs()["Submit"]["keys"] == ["Enter", "Space"]
    # キーを押して加える。Esc と Tab も受け取る
    shop.answers.append(lambda dialog: dialog.line.setText("Map"))
    panel.add()
    assert panel.id == "Map" and inputs()["Map"]["keys"] == [] and panel.first_button.isHidden()
    for key in (Qt.Key.Key_M, Qt.Key.Key_Escape, Qt.Key.Key_Tab):
        shop.answers.append(lambda dialog, key=key: dialog.show() or QTest.keyClick(dialog, key) or True)
        panel.press()
    assert inputs()["Map"]["keys"] == ["M", "Escape", "Tab"]
    panel.pad = Pad()
    panel.pad.down = {"South"}

    def push(dialog):
        dialog.look()
        assert dialog.answer is None
        panel.pad.down = {"South", "North"}
        dialog.look()
        return True
    shop.answers.append(push)
    panel.press()
    assert inputs()["Map"]["buttons"] == ["North"]
    shop.answers.append(lambda dialog: dialog.line.setText("OpenMap"))
    panel.rename()
    assert panel.id == "OpenMap" and "Map" not in inputs()
    window.replies[:] = [0]
    panel.delete()
    assert "OpenMap" not in inputs() and panel.id == "Submit" and queries.validate(window.project)[0] == []


# ---- 使っている場所、抑制


def test_go_to_every_reference(shop):
    """どの参照元からも、該当する画面へ移れる。"""
    window, seen = shop.window, set()
    for item in all_references(shop.model):
        place = item.place
        window.go(place)
        page = window.tabs.currentWidget()
        file = place["file"]
        seen.add(type(page).__name__)
        if file.startswith("TestData/"):
            assert page.id == Path(file).stem
        elif place.get("element"):
            assert page.canvas.chosen == [place["element"]] and page.id in (place.get("scene"), Path(file).stem)
        elif place.get("scene"):
            assert page is window.flow and page.selected() == place["scene"]
        elif file.startswith("Prefabs/"):
            assert page.prefab and page.id == Path(file).stem
        elif file == "Styles.json":
            assert page is window.styles and page.style == place["path"].split(".")[1]
        elif place["path"].startswith(("toast.", "commonDialog.")):
            assert page in window.notices() and page.path == ("commonDialog" if place["path"].startswith("c") else "toast.slots.0")
        else:
            assert page is window.common
    assert seen == {"ScenePage", "FlowPage", "StylePage", "CommonPage", "ToastPage", "CommonDialogPage", "TrialPage"} and not window.asked
    window.go(dict(file="Assets.json", path="assets.Hand.path"))
    assert window.assets.chosen == ["Hand"]
    window.go(dict(file=shop.model.project.file, path="inputs.Menu.keys[0]"))
    assert window.common.inputs.id == "Menu"


def test_places_dialog(shop):
    window, page = shop.window, show(shop, shop.window.assets)
    page.select("Window")

    def pick(dialog):
        assert dialog.list.count() == len(queries.refs(window.project, "asset", "Window")["references"]) > 0
        dialog.list.setCurrentRow(0)
        dialog.finish()
        return True
    shop.answers.append(pick)
    shop.click(page.form, "使っている場所…")
    assert window.tabs.currentWidget() is window.styles


def test_suppression(shop, qtbot):
    window = shop.window
    window.check_problems()
    found = window.flow.problems
    assert len(found.warnings) == 3 and not found.suppress_button.isEnabled()
    index = next(row for row in range(found.list.count()) if found.rows[row][0].place.get("element") == "Back")
    found.list.setCurrentRow(index)

    def answer(dialog):
        assert not dialog.accept_button.isEnabled() and dialog.part.isChecked()
        dialog.reason.setPlainText("本番の絵を待っている")
    shop.answers.append(answer)
    found.suppress_button.click()
    window.check_problems()
    entry = shop.model.scenes["Title"].data["suppressedWarnings"]
    assert [(item["element"], item["reason"]) for item in entry] == [("Back", "本番の絵を待っている")]
    assert len(found.warnings) == 2 and "抑制中 1 件" in found.title.text()
    found.hidden_box.click()
    last = found.list.count() - 1
    assert "本番の絵を待っている" in found.list.item(last).text()
    found.list.setCurrentRow(last)
    shop.answers.append(lambda dialog: dialog.reason.setPlainText("別の理由"))
    found.reason_button.click()
    window.check_problems()
    # 仮の印を外すと、出なくなったことを示す
    window.edit([dict(op="SetAsset", id="Forest", values=dict(provisional=False))], "x")
    window.check_problems()
    last = found.list.count() - 1
    assert "今は出ていない" in found.list.item(last).text() and "別の理由" in found.list.item(last).text()
    found.list.setCurrentRow(last)
    found.suppress_button.click()
    window.check_problems()
    assert shop.model.scenes["Title"].data["suppressedWarnings"] == [] and "抑制中" == found.hidden_box.text()
    # シーン全体と、シーンの画面の一覧
    page = shop.open("Title")
    assert len(page.problems.warnings) == 1
    page.problems.list.setCurrentRow(0)
    shop.answers.append(lambda dialog: dialog.whole.click() or dialog.reason.setPlainText("曲を待っている"))
    page.problems.suppress_button.click()
    window.check_problems()
    assert page.problems.warnings == [] and len(page.problems.entries) == 1 and len(found.warnings) == 1
    # シーンに属さない警告は、選べない
    from scene_flow_master.core.problem import Problem
    found.show_problems([], [Problem("X", "x", file="Assets.json", path="assets.Hand")], [])
    found.list.setCurrentRow(0)
    assert not found.suppress_button.isEnabled() and "シーンに属さない" in found.suppress_button.toolTip()
    found.pick(found.list.item(0))
    assert window.tabs.currentWidget() is window.assets


# ---- 履歴と、指示書の出力


def test_history(hand, window):
    root, first = window.session.root, tree(window.session.root)
    window.edit([dict(op="SetProject", values=dict(memo="一"))], "説明を変える")

    def refused(dialog):
        assert not dialog.undo_button.isEnabled() and "保存していない" in dialog.note.text()
        dialog.accept()
        return True
    hand.answers.append(refused)
    window.show_history()
    window.save()
    second = tree(root)

    def step(dialog):
        assert dialog.table.rowCount() == 1 and [dialog.table.item(0, column).text() for column in (0, 2, 3)] == ["今", "画面", "説明を変える"]
        dialog.undo_button.click()
        assert tree(root) == first and window.project.model.project.data["memo"] == "" and not window.session.undo_stack
        assert dialog.table.item(0, 0).text() == "" and not dialog.undo_button.isEnabled()
        dialog.redo_button.click()
        assert tree(root) == second and window.project.model.project.data["memo"] == "一"
        dialog.accept()
        return True
    hand.answers.append(step)
    window.show_history()
    assert not window.asked


def test_deploy(shop, qtbot):
    window, root = shop.window, shop.window.session.root
    window.edit([dict(op="SetProject", values=dict(memo="出力の試験"))], "説明を変える")

    def run(dialog, words):
        dialog.begin()
        assert not dialog.close_button.isEnabled()
        dialog.reject()
        assert dialog.job
        qtbot.waitUntil(lambda: dialog.job is None, timeout=60000)
        assert words in dialog.notice.text(), dialog.notice.text()

    def first(dialog):
        assert "まだありません" in dialog.state.text() and "Forest" in dialog.state.text() and dialog.run_button.text() == "保存して出力する"
        dialog.verify.click()
        run(dialog, "描き比べ")
        assert not window.session.dirty and "最新" in dialog.state.text() and dialog.folder_button.isEnabled()
        dialog.verify.click()
        run(dialog, "前回と同じ")
        # 知らないファイルがあれば、確かめる
        (root / "Output/メモ.txt").write_text("x", "utf-8")
        window.replies[:] = [1]
        run(dialog, "やめました")
        assert "メモ.txt" in window.asked[-1][3] and (root / "Output/メモ.txt").exists()
        window.replies[:] = [0]
        dialog.begin()
        qtbot.waitUntil(lambda: dialog.job is None and "出力しま" in dialog.notice.text() and "出力しています" not in dialog.notice.text() or "前回" in dialog.notice.text(), timeout=60000)
        assert not (root / "Output/メモ.txt").exists()
        dialog.reject()
        return True
    shop.answers.append(first)
    window.deploy()
    assert json.loads((root / "Output/Manifest.json").read_bytes()) if (root / "Output/Manifest.json").exists() else (root / "Output").is_dir()


def test_cancel_and_errors_of_deploy(shop, qtbot):
    window = shop.window

    def cancel(dialog):
        dialog.verify.click()
        dialog.begin()
        dialog.cancel_button.click()
        qtbot.waitUntil(lambda: dialog.job is None, timeout=60000)
        assert "中止しました" in dialog.notice.text() and not (window.session.root / "Output").exists()
        dialog.reject()
        return True
    shop.answers.append(cancel)
    window.deploy()
    window.edit([dict(op="SetProject", values=dict(startScreen=None))], "x")

    def refuse(dialog):
        assert not dialog.run_button.isEnabled() and "エラーが残っている" in dialog.notice.text()
        dialog.reject()
        return True
    if queries.validate(window.project)[0]:
        shop.answers.append(refuse)
        window.deploy()
    else:
        pytest.fail("開始スクリーンがなくても、エラーにならない")


def test_ai_work_stops_desks(shop):
    """AI の作業中は、編集を受け付けない。"""
    window = shop.window
    window.work_lock.suspended = True
    try:
        assert window.assets.apply([dict(op="SetAsset", id="Hand", values=dict(memo="x"))], "x") is False
    finally:
        window.work_lock.suspended = False
    assert asset(shop, "Hand")["memo"] == ""
