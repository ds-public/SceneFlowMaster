"""D6 の完了条件。名前を手で打たずに、実データの設定を画面だけで作る。お店の全体は test_scene_samples.py で作る。"""

import json
import os
import shutil

import pytest

pytest.importorskip("pytestqt")

from PySide6.QtWidgets import QApplication

import table_shop
from scene_flow_master.adapters import settings
from scene_flow_master.application import queries, saving
from scene_flow_master.gui import data_settings
from scene_flow_master.gui.data_fields import APART
from scene_flow_master.gui.trial_page import TrialPage
from test_preview import preview  # noqa: F401
from test_scene_page import Artist, opened


@pytest.fixture
def make(qtbot, tmp_path, monkeypatch):
    windows = []

    def build(change=None, root=None):
        settings.save(sceneGrid=8)
        windows.append(opened(qtbot, monkeypatch, root or table_shop.build(tmp_path, change)))
        return Artist(windows[-1], monkeypatch)
    yield build
    for window in windows:
        window.replies[:] = [1]
        window.close()


def entries(menu, depth=3):
    """一覧の、(値, 選べるか, 説明)。"""
    menu.aboutToShow.emit()
    for entry in menu.actions():
        if entry.menu():
            if depth:
                yield from entries(entry.menu(), depth - 1)
        elif entry.data() is not None:
            yield entry.data(), entry.isEnabled(), entry.toolTip()


def plain_shop(files):
    """実データを使わないプロジェクト。"""
    for name in ("tables", "selections"):
        files["project"].pop(name)
    files["shop"] |= dict(elements=[], triggers=[])
    files["shop"].pop("stateMachine")
    files["shop"].pop("focus", None)
    files["buy"]["elements"] = [item for item in files["buy"]["elements"] if "from" not in (item.get("data") or ())]
    files["parts"]["Question"]["data"] = None


def strip(element):
    element.update(data=None)


def test_from_nothing(make, tmp_path, monkeypatch):
    """フォルダを選ぶところから、お店と同じ一覧を作り、保存した内容に誤りがない。"""
    def change(files):
        plain_shop(files)
        for name in ("Question",):
            strip(files["parts"][name])
    root = table_shop.build(tmp_path, change)
    # ほかの画面の、テーブルから読む部品も外す
    for path in (root / "Scenes").rglob("*.json"):
        text = json.loads(path.read_text("utf-8"))

        def walk(items):
            for item in items:
                if "from" in (item.get("data") or ()):
                    item["data"] = None
                walk(item.get("children", ()))
        walk(text.get("elements", ()))
        path.write_text(json.dumps(text, ensure_ascii=False), "utf-8", newline="\n")
    shop = make(root=root)
    window, page = shop.window, shop.window.common
    window.tabs.setCurrentWidget(page)
    assert shop.model.tables is None and "使っていません" in page.tables_note.text()
    folder = root.parent / "ForestShopTables/Output/Client"
    monkeypatch.setattr(data_settings.FileDialog, "getExistingDirectory", lambda *args: str(folder))
    shop.click(page, "選ぶ…")
    assert shop.model.project.data["tables"] == dict(path="../ForestShopTables/Output/Client") and "7 個のテーブル" in page.tables_note.text()
    for name, item in table_shop.SELECTIONS.items():
        def answer(dialog, name=name, item=item):
            dialog.line.setText(name)
            assert {dialog.table.itemData(index) for index in range(dialog.table.count())} == {"Goods", "GoodsCategory", "GoodsSubCategory", "Inventory", "Member", "ShopMessage"}
            shop.fill(type("Form", (), dict(fields=dict(table=dialog.table))), table=item["table"])
        shop.answers.append(answer)
        QApplication.processEvents()
        page.scroll.ensureWidgetVisible(page.selections.add_button)
        shop.click(page, "選んだものを追加…")
        assert page.selections.name == name
        shop.fill(page.selections.form, **{key: item[key] for key in ("initial", "memo") if key in item})
    sheet = shop.open("Shop")
    shop.add({"id": "Goods", "type": "ListView", "itemPrefab": "ShopItem", "rect": dict(sizeDelta=[192, 96])} | table_shop.GOODS)
    shop.add({"id": "Categories", "type": "ListView", "itemPrefab": "CategoryItem", "rect": dict(sizeDelta=[100, 60]), "data": {"from": dict(table="GoodsCategory")}, "bind": dict(name="name", icon="icon"), "selection": "shop.category"})
    shop.add(table_shop.TABS)
    shop.add({"id": "Money", "type": "Label", "rect": dict(sizeDelta=[80, 16]), "data": table_shop.row("Player", format="{money} G")})
    shop.add({"id": "Picture", "type": "Image", "image": "Sword", "rect": dict(sizeDelta=[16, 16]), "data": table_shop.row("Goods", table_shop.chosen("shop.goods"), value="icon")})
    assert window.save() and not window.asked
    made = saving.load(root)
    assert {name: {key: value for key, value in item.items() if value} for name, item in made.model.project.data["selections"].items()} == {name: dict(initial="None") | item for name, item in table_shop.SELECTIONS.items()}
    saved = {item["id"]: item for item in json.loads((root / "Scenes/Screens/Shop.json").read_text("utf-8"))["elements"]}
    assert {name: saved["Goods"][name] for name in table_shop.GOODS} == table_shop.GOODS
    assert saved["SubCategories"]["data"] == table_shop.TABS["data"] and saved["SubCategories"]["children"][0]["id"] == "SubCategoryTab"
    assert saved["Money"]["data"] == {"from": dict(table="Player"), "format": "{money} G"}
    assert [item for item in queries.validate(made)[0] if item.place.get("path", "").startswith(("data", "bind", "item", "selection", "tables"))] == []
    assert sheet.id == "Shop"


def test_columns_that_do_not_fit_are_dark(make):
    shop = make()
    page = shop.open("Shop")
    page.canvas.choose(["Goods"])
    found = {value: (on, tip) for value, on, tip in entries(shop.panel.fields["bind.price"].choices)}
    assert found["price"][0] and found["name"] == found["sub_category.category.name"] == (False, APART)
    assert {value for value, (on, _) in found.items() if on and value} >= {"id", "price"}
    found = {value: (on, tip) for value, on, tip in entries(shop.panel.fields["bind.icon"].choices)}
    assert found["price"] == (False, APART) and found["icon"][0]
    # 行を指す値には、同じテーブルの選んだものだけを使える
    page.canvas.choose(["DetailText"])
    found = {json.dumps(value): on for value, on, _ in entries(shop.panel.fields["data.from.key"].choices)}
    assert found['{"selection": "shop.goods"}'] and not found['{"selection": "shop.wearer"}'] and found['{"const": 1101}']
    assert not any(on and '"state"' in value for value, on in found.items())


def test_conditions(make):
    """条件を加え、変え、消す。型が合わなくなったら、相手を直す。"""
    shop = make()
    page = shop.open("Shop")
    page.canvas.choose(["Goods"])
    panel = shop.panel
    shop.fill(panel, **{"where.0.whenNone": True})
    assert shop.element("Goods")["data"]["from"]["where"][0]["whenNone"] == "All"
    shop.click_field("where.add")
    shop.fill(panel, **{"where.1.column": "name"})
    shop.fill(panel, **{"where.1.value": dict(const="木の剣")})
    assert shop.element("Goods")["data"]["from"]["where"][1] == {"column": "name", "is": "Equal", "value": dict(const="木の剣"), "whenNone": "Empty"}
    assert "1 行を並べます" in panel.summary.text() and "木の剣" in panel.summary.text()
    shop.fill(panel, **{"where.1.column": "price"})
    assert shop.element("Goods")["data"]["from"]["where"][1]["value"] == dict(const=0)
    shop.click(panel.fields["where.1.value"].parentWidget(), "×")
    assert len(shop.element("Goods")["data"]["from"]["where"]) == 1
    for index, (name, down) in enumerate((("price", True), ("name", False))):
        shop.click_field("orderBy.add")
        shop.fill(panel, **{f"orderBy.{index}.column": name})
        shop.fill(panel, **{f"orderBy.{index}.descending": down})
    shop.click(panel.fields["orderBy.1.column"].parentWidget(), "↑")
    assert [(item["column"], item["descending"]) for item in shop.element("Goods")["data"]["from"]["orderBy"]] == [("name", False), ("price", True)]
    shop.click_field("when.add")
    shop.fill(panel, **{"when.1.left": dict(selection="shop.wearer", column="name")})
    assert shop.element("Goods")["itemEnabledWhen"]["all"][1]["right"] == dict(const="")
    shop.fill(panel, when="any")
    assert list(shop.element("Goods")["itemEnabledWhen"]) == ["any"] and len(shop.element("Goods")["itemEnabledWhen"]["any"]) == 2
    panel.fields["when"].setCurrentIndex(0)
    panel.fields["when"].activated.emit(0)
    assert shop.element("Goods")["itemEnabledWhen"] is None and not shop.window.asked


def test_text_and_table_changes(make):
    shop = make()
    page = shop.open("Shop")
    page.canvas.choose(["DetailText"])
    panel = shop.panel
    shop.fill(panel, **{"data.way": "format"})
    assert shop.element("DetailText")["data"]["format"] == "{description}"
    panel.fields["data.format"].setCursorPosition(0)
    menu = panel.fields["data.insert"].menu()
    menu.aboutToShow.emit()
    next(entry for entry in menu.actions() if entry.data() == "price").trigger()
    assert shop.element("DetailText")["data"]["format"] == "{price}{description}"
    for wrong in ("{nothing}", "{price"):
        count = len(shop.window.asked)
        shop.fill(panel, **{"data.format": wrong})
        assert len(shop.window.asked) == count + 1 and shop.element("DetailText")["data"]["format"] == "{price}{description}"
    shop.fill(panel, **{"data.from.table": "Member"})
    data = shop.element("DetailText")["data"]
    assert data == {"from": dict(table="Member", key=dict(selection="shop.wearer")), "value": "name"}
    shop.fill(panel, **{"data.source": "Runtime"})
    assert shop.element("DetailText")["data"]["key"] == "DetailText"
    page.canvas.choose(["Goods"])
    shop.fill(panel, **{"data.from.table": "Member"})
    made = shop.element("Goods")
    assert made["data"]["from"] == dict(table="Member", where=[], orderBy=[]) and made["bind"] == dict(name="name") and made["selection"] is None and made["itemEnabledWhen"] is None
    shop.answers.append(lambda dialog: dialog.line.setText("shop.member"))
    shop.click_field("selection.add")
    assert shop.element("Goods")["selection"] == "shop.member" and shop.model.project.data["selections"]["shop.member"]["table"] == "Member"


def test_selections(make):
    shop = make()
    window, page = shop.window, shop.window.common
    window.tabs.setCurrentWidget(page)
    box = page.selections
    row = list(table_shop.SELECTIONS).index("shop.goods")
    box.list.selectRow(row)
    assert box.name == "shop.goods"
    box.delete()
    assert len(window.asked) == 1 and "shop.goods" in shop.model.project.data["selections"]
    count = len(queries.refs(window.project, "selection", "shop.goods")["references"])
    assert count == len(box.found()) > 3
    shop.answers.append(lambda dialog: dialog.line.setText("shop.item"))
    box.rename()
    assert box.name == "shop.item" and len(queries.refs(window.project, "selection", "shop.item")["references"]) == count
    shop.answers.append(lambda dialog: dialog.line.setText("spare"))
    box.add()
    box.delete()
    assert "spare" not in shop.model.project.data["selections"]
    count = len(window.asked)
    shop.fill(page, **{"tables.path": "C:/Data"})
    assert len(window.asked) == count + 1 and page.fields["tables.path"].known.startswith("../")
    shop.fill(page, callFailed="うまくいきませんでした")
    shop.fill(page, callFailed=" ")
    assert shop.model.project.data["callFailed"] == "うまくいきませんでした"
    shop.fill(page, **{"tables.path": "../None"})
    assert "ありません" in page.tables_note.text()


def cell(shop, page, name, row, column, text):
    page.fields[name].item(row, column).setText(text)


def test_trial_page(make):
    """確認用データを作り、行、選んだもの、値、処理の結果を決める。"""
    shop = make()
    window = shop.window
    window.tabs.setCurrentWidget(window.common)
    shop.click(window.common, "確認用データを編集…")
    page = window.tabs.currentWidget()
    assert isinstance(page, TrialPage) and page.id is None
    shop.answers.append(lambda dialog: dialog.line.setText("Poor"))
    shop.click(page, "追加…")
    assert page.id == "Poor"
    shop.fill(page, name="お金が少ない", memo="試し")
    shop.fill(page, **{"tables.table": "Player"})
    shop.fill(page, **{"tables.replace": True})
    cell(shop, page, "tables.rows", 0, 0, "100")

    def data():
        return shop.model.tests["Poor"].data
    assert data()["tables"] == dict(Player=[dict(money=100)])
    cell(shop, page, "tables.rows", 0, 0, "多い")
    assert len(window.asked) == 1 and data()["tables"]["Player"] == [dict(money=100)] and page.fields["tables.rows"].item(0, 0).text() == "100"
    shop.fill(page, **{"tables.table": "Member"})
    shop.fill(page, **{"tables.replace": True})
    many = len(shop.model.tables.found["Member"].rows)
    assert len(data()["tables"]["Member"]) == many
    shop.click(page.fields["tables.rows"].parentWidget(), "追加")
    rows = data()["tables"]["Member"]
    assert len(rows) == many + 1 and rows[-1]["id"] == max(item["id"] for item in rows[:-1]) + 1
    cell(shop, page, "tables.rows", many, 1, "旅人")
    shop.fill(page, **{"selections.shop.wearer": rows[-1]["id"]})
    assert data()["selections"] == {"shop.wearer": rows[-1]["id"]} and page.fields["selections.shop.wearer"].currentText().endswith("旅人")
    shop.fill(page, **{"calls.name": "BuyGoods"})
    shop.fill(page, **{"calls.plan": True})
    assert [page.fields["calls.result"].itemData(index) for index in range(page.fields["calls.result"].count())] == [None, "Equippable", "Bought", "Full", "Failed"]
    shop.fill(page, **{"calls.result": "Bought", "calls.seconds": 0.3})
    shop.fill(page, **{"calls.tables.table": "Player"})
    shop.fill(page, **{"calls.tables.replace": True})
    cell(shop, page, "calls.tables.rows", 0, 0, "50")
    call = data()["calls"]["BuyGoods"]
    assert call["result"] == "Bought" and float(call["seconds"]) == 0.3 and call["tables"] == dict(Player=[dict(money=50)])
    assert [item for item in queries.validate(window.project)[0] if item.place["file"].startswith("TestData")] == []
    shop.click(page, "既定にする")
    assert shop.model.project.data["testData"] == "Poor"
    assert shop.open("Shop").canvas.easel.stage.find("Money").element["text"]["value"] == "100 G"
    window.open_tests()
    page.delete()
    assert len(window.asked) == 2 and "Poor" in shop.model.tests
    shop.answers.append(lambda dialog: dialog.line.setText("Rich"))
    page.duplicate()
    assert page.id == "Rich" and shop.model.tests["Rich"].data["calls"] == data()["calls"]
    window.replies[:] = [0]
    page.delete()
    assert set(shop.model.tests) == {"Poor"} and page.id == "Poor"
    window.go(dict(file="TestData/Poor.json", path="calls.BuyGoods.tables.Player[0].money"))
    assert page.call == "BuyGoods" and page.tables_at["calls.tables"] == "Player"
    assert window.save()


def test_values_from_the_program(make):
    def change(files):
        files["parts"]["Money"]["data"] = dict(key="player.money", valueType="Integer", sample=5, format="{value} G")
    shop = make(change)
    page = shop.window.open_tests()
    shop.answers.append(lambda dialog: dialog.line.setText("Some"))
    page.create()
    shop.fill(page, **{"values.player.money": "700"})
    assert shop.model.tests["Some"].data["values"] == {"player.money": 700}
    shop.fill(page, **{"values.player.money": "x"})
    assert len(shop.window.asked) == 1
    shop.fill(page, **{"values.player.money": ""})
    assert shop.model.tests["Some"].data["values"] == {}


def test_actions(make):
    """選んだものを動かす動作と、処理の引数と結果。"""
    from scene_flow_master.gui.action_editor import ActionEditor
    shop = make()
    editor = ActionEditor(None)
    kept = []

    def store(items, label):
        kept.append(items)
        editor.show_actions(shop.window.project, "Screen", items)
    editor.hold = shop.window.hold
    editor.store, editor.owner, editor.stage = store, "Shop", "Shop"
    editor.show_actions(shop.window.project, "Screen", [])
    editor.show()
    shop.choose(editor.menu, "選んだものを動かす")
    shop.fill(editor.form, selection="shop.wearer", by=-1, loop=False)
    assert kept[-1] == [dict(action="MoveSelection", selection="shop.wearer", by=-1, loop=False)]
    shop.fill(editor.form, by=0)
    assert kept[-1][0]["by"] == -1
    assert not editor.form.fields["loop"].isChecked()
    shop.choose(editor.menu, "ランタイムの処理を呼ぶ")
    wanted = dict(action="RuntimeCall", name="Buy", arguments=dict(goods=dict(selection="shop.goods"), count=dict(const=3)), results=dict(Done=[], Full=[], Failed=[]))
    shop.detail(editor, wanted, (1,))
    assert kept[-1][1] == wanted and not editor.form.fields["wait"].isEnabled()
    assert editor.form.fields["useResults"].isChecked()
    count = len(kept)
    for wrong in ("Done", "あ", ""):
        shop.fill(editor.form, **{"result.1": wrong})
        assert len(kept) == count and editor.form.fields["result.1"].text() == "Full"
    shop.click(editor.form.fields["argument.0.name"].parentWidget(), "×")
    shop.fill(editor.form, useResults=False)
    assert kept[-1][1] == dict(action="RuntimeCall", name="Buy", arguments=dict(count=dict(const=3)))
    editor.close()


def test_trials_in_the_preview(preview, tmp_path):  # noqa: F811
    player = preview.start(table_shop.complete(tmp_path), "Shop", state="GoodsList")
    preview.driver.wait(1)

    def money():
        now = preview.playback.player
        return now.stage(now.screen).find("Money").element["text"]["value"]
    assert money() == "1200 G" and preview.trials.currentData() == "Default" and "1101　木の剣" in preview.fields["選んだもの"].text()
    for id, wanted in (("Poor", "100 G"), ("", "1200 G")):
        preview.trials.setCurrentIndex(preview.trials.findData(id))
        preview.trials.activated.emit(preview.trials.currentIndex())
        assert preview.playback.player is not player and money() == wanted
        preview.restart()
        assert money() == wanted


def test_exported_again(make, tmp_path):
    """テーブルが出力し直されたら、表示を改め、プレビューで尋ねる。編集の途中でも読み直す。"""
    shop = make()
    window, page = shop.window, shop.open("Shop")
    folder = tmp_path / "ForestShopTables/Output/Client"
    before = window.playable()
    window.check_outside()
    assert window.playable() == before
    kept = {path: path.read_bytes() for path in folder.iterdir()}
    shutil.rmtree(folder)
    window.check_outside()
    assert window.playable() != before and "読めません" in window.news_text.text()
    folder.mkdir()
    for path, data in kept.items():
        path.write_bytes(data)
        os.utime(path, (1, 1))
    window.check_outside()
    assert "新しい内容" in window.news_text.text() and page.canvas.easel.stage.find("Money").element["text"]["value"] == "1200 G"


def test_every_kind_of_part_can_be_switched(make):
    """示せる列があれば、どの種類の部品でも、誤りのない始めの内容になる。"""
    shop = make()
    shop.open("Shop")
    for kind in ("Label", "Button", "TextInput", "Slider", "ProgressBar", "ListView", "TabView"):
        shop.add(dict(id=f"New{kind}", type=kind, rect=dict(sizeDelta=[60, 20])) | (dict(itemPrefab="ShopItem") if kind == "ListView" else {}) | (dict(children=[dict(id="OneTab", type="TabButton", rect=dict(sizeDelta=[20, 20]))]) if kind == "TabView" else {}))
        shop.canvas.choose([f"New{kind}"])
        shop.fill(shop.panel, data=True)
        for name, _ in [item for item in shop.model.tables.found.items()]:
            shop.fill(shop.panel, **{"data.source": "Table"})
            box = shop.panel.fields["data.from.table"]
            if box.index_of(name) < 0:
                continue
            shop.fill(shop.panel, **{"data.from.table": name})
            assert [str(item) for item in queries.validate(shop.window.project)[0] if item.place.get("element") == f"New{kind}"] == [], (kind, name)
        shop.fill(shop.panel, **{"data.source": "Runtime"})
    assert not shop.window.asked
