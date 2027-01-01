"""ステートを使うショップの例を、CLI だけで作る。documents/02-Specification.md 第 3.6、3.7 節の動作を、ひととおり含む。

使い方: python ai_temporary/tools/make_state_shop.py 作る場所
"""

import json
from pathlib import Path
import sys
import tempfile

from make_samples import CLEAR, WHITE, apply, button, center, go, info, label, rect, run, tween

SLIDE = dict(enter=[tween("position", [-24, 0]), tween("opacity", 0)], exit=[tween("opacity", 0, 0.1)])
POP = dict(enter=[tween("scale", [0.9, 0.9]), tween("opacity", 0, 0.1)], exit=[tween("opacity", 0, 0.1)])
CALL, GOTO, BACK = (lambda state, **more: dict(action="CallState", state=state, **more)), (lambda state, **more: dict(action="GoToState", state=state, **more)), dict(action="ReturnState")


def call(name, memo):
    return dict(action="RuntimeCall", name=name, memo=memo)


def panel(id, place, children, style="Window", **more):
    return dict(id=id, type="Panel", style=style, rect=place, children=children, **more)


def dialog(id, words, yes, actions):
    """購入と装備の確認。"""
    return panel(id, center(0, 0, 232, 80), [
        label(f"{id}Text", center(0, 16, 208, 24), words, align="Center"),
        button(f"{id}Yes", center(-52, -20, 88, 24), yes, actions), button(f"{id}No", center(52, -20, 88, 24), "キャンセル", [BACK])], tweens=POP)


def goods(names, key):
    return dict(type="ListView", itemPrefab="Row", spacing=[0, 0], sampleItems=[dict(values=dict(name=name)) for name in names], data=info(key, "List"))


def operations():
    small = [dict(id=f"Small{index}", type="TabButton", style="Tab", rect=rect(8 + 60 * index, 8, 56, 20), group="Small", selected=index == 0, text=dict(value=name),
                  interactions=[dict(id=f"Small{index}_Selected", event="Selected", actions=[call("ShowGoods", "選んだ小カテゴリーの品に替える")])])
             for index, name in enumerate(("剣", "斧", "弓"))]
    buy = dict(action="Branch", cases=[
        dict(name="買える", actions=[call("PrepareBuy", "購入の内容を入れる"), CALL("ConfirmBuy")]),
        dict(name="所持金が足りない", actions=[dict(action="ShowToast", text="お金が足りません")])])
    bought = [call("Buy", "所持金を減らし、品を加える"), dict(action="Branch", cases=[
        dict(name="装備できる", actions=[GOTO("ConfirmEquip")]), dict(name="装備できない", actions=[BACK])])]
    wearer = {"place": dict(anchorMin=[1, 0.5], anchorMax=[1, 0.5], position=[-60, 0]), "tweens": dict(enter=[tween("position", [40, 0]), tween("opacity", 0)])}
    cancel = lambda state: dict(op="SetTrigger", scene="Shop", state=state, trigger=dict(id=f"{state}_Cancel", event="Input", input="Cancel", actions=[BACK]))
    turn = lambda way, memo: dict(op="SetTrigger", scene="Shop", state="ItemList", trigger=dict(
        id=f"ItemList_{way}", event="Input", input=f"Wearer{way}", actions=[call(f"Wearer{way}", memo)]))
    return [
        dict(op="SetInput", id="WearerPrevious", values=dict(name="前の人", keys=["Z"], buttons=["LeftTrigger"])),
        dict(op="SetInput", id="WearerNext", values=dict(name="次の人", keys=["X"], buttons=["RightTrigger"])),
        dict(op="SetStyle", id="Window", values=dict(states=dict(Normal=dict(background="#F0203448", borderColor="#FF6A8AA8", borderWidth=1)))),
        dict(op="SetStyle", id="Button", values=dict(states=dict(
            Normal=dict(background="#FF35566E", textColor=WHITE), Focused=dict(background="#FFB08838"), Hover=dict(background="#FF4A7390")))),
        dict(op="SetStyle", id="Tab", values=dict(states=dict(
            Normal=dict(background="#FF26394A", textColor="#FFA8B8C8"), Selected=dict(background="#FF4A7390", textColor=WHITE), Focused=dict(background="#FFB08838")))),
        dict(op="SetStyle", id="Row", values=dict(states=dict(Normal=dict(background=CLEAR), Focused=dict(background="#80B08838"), Hover=dict(background="#40FFFFFF")))),
        dict(op="CreatePrefab", id="Row", values=dict(
            root=dict(id="Root", type="Panel", style="Row", rect=dict(sizeDelta=[176, 20]), children=[label("Name", rect(8, 0, 160, 20), "名前")]),
            properties=dict(name=dict(element="Name", path="text.value", valueType="Text")))),
        dict(op="CreateScene", kind="Screen", id="Shop", values=dict(name="お店", background="#FF14202C")),
        dict(op="CreateScene", kind="Screen", id="Town", values=dict(name="町")),
        dict(op="SetProject", values=dict(startScreen="Shop")),
        *(dict(op="AddElement", scene="Shop", element=element) for element in (
            panel("Money", rect(272, 8, 104, 24), [label("MoneyText", rect(8, 0, 88, 24), "1200 G", align="Right", data=info("player.money", "Text"))]),
            panel("TopPanel", rect(8, 40, 120, 72), [
                button("Buy", rect(8, 8, 104, 24), "購入する", [CALL("LargeCategory")]),
                button("Leave", rect(8, 40, 104, 24), "外へ出る", [go("Town")])], tweens=SLIDE),
            dict(goods(["武器", "防具", "道具"], "shop.categories"), id="Large", rect=rect(136, 40, 176, 64), style="Window", tweens=SLIDE, interactions=[
                dict(id="Large_Submit", event="ItemSubmit", actions=[call("SelectLarge", "選んだ大カテゴリーの、小カテゴリーと品を用意する"), CALL("ItemList")])]),
            panel("ListPanel", rect(8, 40, 200, 160), [
                *small, dict(goods(["銅の剣", "鉄の剣", "鋼の剣", "銀の剣", "金の剣", "光の剣", "闇の剣"], "shop.goods"), id="Goods", rect=rect(12, 36, 176, 116), interactions=[
                    dict(id="Goods_Submit", event="ItemSubmit", actions=[buy])])], tweens=SLIDE),
            panel("Wearer", center(-130, 0, 104, 96), [label("WearerName", rect(8, 8, 88, 20), "勇者", align="Center", data=info("shop.wearer", "Text"))], tweens=SLIDE),
            dialog("BuyPanel", "この品を 買いますか？", "購入する", bought),
            dialog("EquipPanel", "ここで 装備しますか？", "装備する", [call("Equip", "買った品を装備する"), BACK]))),
        dict(op="AddElement", scene="Town", element=button("Back", center(0, 0, 120, 24), "お店に戻る", [dict(action="GoBack")])),
        dict(op="CreateState", scene="Shop", id="TopMenu", values=dict(name="トップメニュー", focus=dict(initial="Buy"))),
        dict(op="CreateState", scene="Shop", id="LargeCategory", values=dict(name="大カテゴリー", focus=dict(initial="Large"))),
        dict(op="CreateState", scene="Shop", id="ItemList", values=dict(name="品の選択", focus=dict(initial="Goods"))),
        dict(op="CreateState", scene="Shop", id="ConfirmBuy", values=dict(name="購入の確認", keepCaller=True, cancelElement="BuyPanelNo", focus=dict(initial="BuyPanelYes", remember=False))),
        dict(op="CreateState", scene="Shop", id="ConfirmEquip", values=dict(name="装備の確認", keepCaller=True, cancelElement="EquipPanelNo", focus=dict(initial="EquipPanelYes", remember=False))),
        dict(op="SetStateElements", scene="Shop", elements=dict(Money="Shown")),
        dict(op="SetStateElements", scene="Shop", state="TopMenu", elements=dict(TopPanel="Shown")),
        dict(op="SetStateElements", scene="Shop", state="LargeCategory", elements=dict(TopPanel="Frozen", Large="Shown")),
        dict(op="SetStateElements", scene="Shop", state="ItemList", elements=dict(ListPanel="Shown", Wearer=dict(show="Shown", **wearer))),
        dict(op="SetStateElements", scene="Shop", state="ConfirmBuy", elements=dict(BuyPanel="Shown")),
        dict(op="SetStateElements", scene="Shop", state="ConfirmEquip", elements=dict(EquipPanel="Shown")),
        cancel("LargeCategory"), cancel("ItemList"), turn("Previous", "装備対象者を、前の人に替える"), turn("Next", "装備対象者を、次の人に替える"),
        dict(op="ArrangeNodes"), dict(op="ArrangeStates", scene="Shop")]


def make(project):
    run("create-project", project, "--mode", "fixed", "--size", "384x216", "--name", "ステートの例")
    with tempfile.TemporaryDirectory() as folder:
        apply(project, Path(folder), operations(), "ステートを使うショップを作る")
    return project


if __name__ == "__main__":
    print(make(Path(sys.argv[1]).resolve()))
