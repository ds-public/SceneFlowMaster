"""テーブルから読む部品を、編集画面とプレビューで開く。設定を変える画面は、test_data_pages.py で確かめる。"""

import pytest

pytest.importorskip("pytestqt")

from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QLabel

import table_shop
from scene_flow_master.adapters import settings
from scene_flow_master.gui.action_editor import describe
from test_preview import preview  # noqa: F401
from test_scene_page import Artist, opened


@pytest.fixture
def shop(qtbot, tmp_path, monkeypatch):
    settings.save(sceneGrid=8)
    window = opened(qtbot, monkeypatch, table_shop.build(tmp_path))
    yield Artist(window, monkeypatch)
    window.replies[:] = [1]
    window.close()


def words(widget):
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)  # 前の部品の欄を消す
    return " ".join(item.text() for item in widget.findChildren(QLabel))


def test_every_part_opens(shop):
    """どの部品を選んでも、欄を作れる。テーブルから読む部品では、そのことを示す。"""
    page = shop.open("Shop")
    for id, table in dict(Goods="Goods", Categories="GoodsCategory", SubCategories="GoodsSubCategory", SubCategoryTab=None, Money="Player", TalkText="ShopMessage",
                          DetailIcon="Goods", DetailText="Goods", WearerName="Member", WearerNext=None).items():
        page.canvas.choose([id])
        shown = words(shop.panel)
        assert (table is None) == ("data.from.table" not in shop.panel.fields) and "示せません" not in shown, id
        assert not table or shop.panel.fields["data.from.table"].known == table and shop.panel.summary.text().startswith(("今の行: ", f"{len(shop.model.tables.found[table].rows)} 行のうち ")), id
        assert not {"data.key", "indexKey", "data.sample"} & set(shop.panel.fields), id
    action = shop.element("WearerNext")["interactions"][0]["actions"][0]
    assert describe(shop.window.session.project.model, action, {}) == "選んだものを動かす: shop.wearer（+1）"


def test_edits_keep_or_clear_the_table(shop):
    page = shop.open("Shop")
    page.canvas.choose(["Goods"])
    before = shop.element("Goods")["data"]
    shop.panel.set("名前", name="品")
    assert shop.element("Goods")["data"] == before and shop.element("Goods")["selection"] == "shop.goods"
    for id in ("Goods", "SubCategories", "Money"):
        page.canvas.choose([id])
        shop.panel.switch_data(False)
        left = shop.element(id)
        assert left["data"] is None and not left.get("bind") and not left.get("selection") and not left.get("itemEnabledWhen"), id


def test_preview_shows_what_is_chosen(preview, tmp_path):  # noqa: F811
    player = preview.start(table_shop.build(tmp_path), "Shop")
    player.settle()
    for _ in range(3):
        player.press("Submit")
        player.release("Submit")
        player.settle()
    preview.show_now(True)
    assert player.selections["shop.goods"] == 1101
    assert any("shop.goods = 1101" in text for text in (item.text() for item in preview.findChildren(QLabel)))


# ---- 処理の引数と結果、確認用データ


def texts(box):
    return [box.itemAt(index).widget().text() for index in range(box.count())]


def to_confirm(preview):
    """お店の、購入の確認で「はい」を押す。"""
    preview.driver.wait(1)
    preview.driver.perform(dict(do="Click", element="Yes"))
    preview.driver.wait(1)


def test_result_is_chosen_in_the_preview(preview, tmp_path):  # noqa: F811
    """確認用データで決まっていない結果は、分岐と同じように選ぶ。"""
    root = table_shop.complete(tmp_path, default="Long")
    player = preview.start(root, "Shop", state="ConfirmBuy")
    to_confirm(preview)
    assert texts(preview.question_buttons) == ["Equippable", "Bought", "Full", "Failed"] and "BuyGoods" in preview.question_text.text()
    assert "BuyGoods」の結果（Equippable、Bought、Full、Failed）" in preview.box.text()
    item = preview.logs.item(0)
    assert "goods = 1101、wearer = 2" in item.text() and "→ BuyGoods" in item.text()
    preview.question_buttons.itemAt(3).widget().click()
    preview.driver.wait(1)
    assert "Failed" in item.text() and preview.box is None and player.top.common and preview.question_buttons.count() == 0
    # 同じ処理では、前と同じ結果を自動で選ぶ
    preview.same.setChecked(True)
    preview.restart()
    to_confirm(preview)
    assert preview.playback.player.top.common
    preview.same.setChecked(False)
    for index, state in enumerate(("ConfirmEquip", None, None)):
        player = preview.start(root, "Shop", state="ConfirmBuy")
        to_confirm(preview)
        preview.question_buttons.itemAt(index).widget().click()
        preview.driver.wait(1)
        assert player.screen.state != "ConfirmBuy" and (state is None or player.screen.state == state)


def test_planned_result_in_the_preview(preview, tmp_path):  # noqa: F811
    player = preview.start(table_shop.complete(tmp_path), "Shop", state="ConfirmBuy")
    to_confirm(preview)
    assert player.screen.state == "ConfirmEquip" and preview.box is None
    assert player.stage(player.screen).find("Money").element["text"]["value"] == "1150 G"


def test_calls_in_the_editors(qtbot, tmp_path, monkeypatch):
    """引数と結果のある処理を含む画面を開き、結果の中の動作を変えられる。"""
    window = opened(qtbot, monkeypatch, table_shop.complete(tmp_path))
    from scene_flow_master.core import graph
    from scene_flow_master.gui.action_editor import ActionEditor
    project, kept = window.session.project, []
    ports = [port.text for port in graph.ports(project.model, project.model.scenes["Shop"])]
    assert [name for name in ports if name in ("Equippable", "Bought", "Full")] == ["Equippable", "Bought", "Full"]
    editor = ActionEditor(lambda items, label: kept.append(items))
    qtbot.addWidget(editor)
    state = next(item for item in project.saved(project.model.scenes["Shop"])["stateMachine"]["states"] if item["id"] == "ConfirmBuy")
    actions = state["triggers"][0]["actions"]
    call = (0, "results", "Yes", 0)
    editor.owner = editor.stage = "Shop"
    editor.show_actions(project, "Screen", actions, call)
    assert not editor.form.fields["wait"].isEnabled() and [editor.form.fields[name].known for name in ("argument.0.name", "argument.1.name", "result.0", "result.1", "result.2")] == ["goods", "wearer", "Equippable", "Bought", "Full"]
    assert editor.rows[(*call, "results", "Full")].text(0) == "▷ Full のとき"
    editor.show_actions(project, "Screen", actions, (*call, "results", "Full", 0))
    editor.remove()
    assert [item["action"] for item in kept[-1][0]["results"]["Yes"][0]["results"]["Full"]] == ["ReturnState"]
    window.replies[:] = [1]
    window.close()


def test_rows_of_the_default_are_shown(qtbot, tmp_path, monkeypatch):
    """編集画面も、既定の確認用データを示す。"""
    window = opened(qtbot, monkeypatch, table_shop.complete(tmp_path, default="Poor"))
    artist = Artist(window, monkeypatch)
    page = artist.open("Shop")
    assert page.canvas.easel.stage.find("Money").element["text"]["value"] == "100 G"
    window.replies[:] = [1]
    window.close()
