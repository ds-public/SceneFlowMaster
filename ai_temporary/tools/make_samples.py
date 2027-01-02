"""Samples/ の 2 つの見本を、CLI だけで作り直す。素材も、ここで作る。

使い方: python ai_temporary/tools/make_samples.py [作る場所]
お店に示す品などは、お店の中の Database/ から読む。ForestShopTables（make_shop_tables.py で作る）の出力で、Samples/ のお店から複製する。なければ、TableMaster で出力する。
場所を省くと、Samples/ に作る。すでにある見本のフォルダは上書きせず、止まる。
"""

import json
import math
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import wave

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scene_flow_master.cli import execute  # noqa: E402

WHITE, CLEAR = "#FFFFFFFF", "#00000000"


def run(*args):
    result = execute([str(value) for value in args])
    if not result["success"]:
        raise SystemExit(json.dumps(result, ensure_ascii=False, indent=1))
    return result


def apply(project, folder, operations, message):
    file = folder / "Operations.json"
    file.write_text(json.dumps(dict(type="Operations", formatVersion=1, operations=operations), ensure_ascii=False), "utf-8")
    result = run("apply", "--input", file, "--message", message, "--project", project)
    if result["data"]["errors"]:
        raise SystemExit(json.dumps(result["data"]["errors"], ensure_ascii=False, indent=1))


# ---- 部品の書き方

def rect(x, y, w, h, **more):
    """親の左上からの位置と大きさ。"""
    return dict(anchorMin=[0, 1], anchorMax=[0, 1], pivot=[0, 1], position=[x, -y], sizeDelta=[w, h]) | more


def center(x, y, w, h):
    """親の中央からの位置。Y は上が正。"""
    return dict(position=[x, y], sizeDelta=[w, h])


def corner(x, y, w, h, at):
    """at で示す隅からの位置。at は、左下を (0, 0) とする。"""
    return dict(anchorMin=at, anchorMax=at, pivot=at, position=[x, y], sizeDelta=[w, h])


def across(y, h, left=0, right=0, top=True):
    """横に伸縮する帯。y は、上端か下端からの距離。"""
    side = 1 if top else 0
    return dict(anchorMin=[0, side], anchorMax=[1, side], pivot=[0.5, side], position=[(left - right) / 2, -y if top else y],
                sizeDelta=[-left - right, h])


def inside(left, bottom, right, top):
    """四辺の余白を決めて、親の全体に伸縮する。"""
    return dict(anchorMin=[0, 0], anchorMax=[1, 1], position=[(left - right) / 2, (bottom - top) / 2], sizeDelta=[-left - right, -bottom - top])


def label(id, place, value, **more):
    words = {key: more.pop(key) for key in ("size", "align", "verticalAlign", "wrap", "overflow", "padding", "lineSpacing") if key in more}
    return dict(id=id, type="Label", rect=place, text=dict(value=value) | words, **more)


def button(id, place, value, actions, style="Button", **more):
    return dict(id=id, type="Button", rect=place, style=style, text=dict(value=value),
                interactions=[dict(id=f"{id}_Click", event="Click", actions=actions)], **more)


def color(value):
    return dict(Normal=dict(textColor=value))


def scene(kind, id, **values):
    return dict(op="CreateScene", kind=kind, id=id, values=values)


def add(scene, *elements):
    return [dict(op="AddElement", scene=scene, element=item) for item in elements]


def info(key, kind, sample=None, memo="", **more):
    return dict(key=key, valueType=kind, memo=memo, **({} if sample is None else dict(sample=sample)), **more)


def go(screen, **more):
    return dict(action="GoToScreen", screen=screen, **more)


def tween(property, value, duration=0.15, delay=0, ease="OutCubic"):
    key = "offset" if property in ("position", "rotation") else "value"
    return dict(property=property, duration=duration, delay=delay, ease=ease, **{key: value})


SHOW = dict(enter=[tween("opacity", 0, 0.12, ease="Linear"), tween("scale", [0.9, 0.9], 0.15)], exit=[tween("opacity", 0, 0.1, ease="Linear")])


# ---- 音

def sound(path, notes, rate=11025, volume=0.3):
    """(高さ, 秒数) の並びから、三角波の音を作る。"""
    data = bytearray()
    for pitch, seconds in notes:
        count = int(rate * seconds)
        for index in range(count):
            phase = index * pitch / rate % 1
            shape = 4 * abs(phase - 0.5) - 1 if pitch else 0
            fade = min(1, index / (rate * 0.004), (count - index) / (rate * 0.03))
            data += struct.pack("<h", int(shape * fade * volume * 32767 * math.exp(-1.5 * index / count)))
    with wave.open(str(path), "wb") as file:
        file.setparams((1, 2, rate, 0, "NONE", ""))
        file.writeframes(bytes(data))


# ---- ゲームの絵

def dots(path, rows, colors):
    """文字で描いた絵。1 文字を 1 ピクセルとする。"""
    image = Image.new("RGBA", (len(rows[0]), len(rows)))
    for y, row in enumerate(rows):
        for x, mark in enumerate(row):
            if mark in colors:
                image.putpixel((x, y), colors[mark])
    image.save(path)


GOLD, STEEL, DARK, WOOD, RED, LEAF = (240, 200, 88, 255), (208, 220, 232, 255), (40, 44, 56, 255), (152, 96, 56, 255), (216, 72, 72, 255), (88, 176, 96, 255)


def draw_game(folder):
    def framed(name, edge, body, light):
        image = Image.new("RGBA", (12, 12), edge)
        pen = ImageDraw.Draw(image)
        pen.rectangle((1, 1, 10, 10), fill=light)
        pen.rectangle((2, 2, 9, 9), fill=body)
        for x, y in ((0, 0), (11, 0), (0, 11), (11, 11)):
            image.putpixel((x, y), (0, 0, 0, 0))
        image.save(folder / f"{name}.png")
    framed("Window", "#F0E8D0FF", "#243A34FF", "#122420FF")
    framed("ButtonFrame", "#E8E8E8FF", "#B0B0B0FF", "#FFFFFFFF")
    hand = Image.new("RGBA", (10, 11))
    ImageDraw.Draw(hand).polygon([(0, 0), (9, 5), (0, 10), (2, 5)], fill="#FFE060FF", outline="#402810FF")
    hand.save(folder / "Hand.png")
    dots(folder / "Sword.png", ["............ss..", "...........sSs..", "..........sSs...", ".........sSs....", "........sSs.....", ".......sSs......",
                                "......sSs.......", "..g..sSs........", "..ggsSs.........", "...ggs..........", "...ggg..........", "..w.ggg.........",
                                ".www..gg........", "www.............", "ww..............", "................"], dict(s=STEEL, S=WHITE_RGBA, g=GOLD, w=WOOD))
    dots(folder / "Potion.png", ["................", "......wwww......", "......wwww......", "......s..s......", "......s..s......", ".....s....s.....",
                                 "....s......s....", "...srrrrrrrrs...", "...srrWrrrrrs...", "...srWrrrrrrs...", "...srrrrrrrrs...", "...srrrrrrrrs...",
                                 "....srrrrrrs....", ".....ssssss.....", "................", "................"], dict(s=STEEL, r=RED, W=WHITE_RGBA, w=WOOD))
    dots(folder / "Shield.png", ["................", "..gggggggggggg..", "..gllllggllllg..", "..gllllggllllg..", "..gllllggllllg..", "..gllllggllllg..",
                                 "..gggggggggggg..", "..gllllggllllg..", "..gllllggllllg..", "...glllggglllg..", "...glllgglllg...", "....gllggllg....",
                                 ".....glgglg.....", "......gggg......", ".......gg.......", "................"], dict(g=GOLD, l=LEAF))
    # 森の背景。乱数は使わず、いつも同じ絵にする
    image = Image.new("RGBA", (384, 216), "#18303CFF")
    pen = ImageDraw.Draw(image)
    for row in range(0, 216, 24):
        shade = 24 + row // 6
        pen.rectangle((0, row, 383, row + 23), fill=(shade, 48 + row // 4, 60 + row // 5, 255))
    pen.ellipse((288, 24, 327, 63), fill="#F8F0C0FF")
    for layer, (base, high, step, tone) in enumerate(((150, 56, 28, "#1C4A40FF"), (176, 72, 40, "#15392FFF"), (208, 88, 56, "#0E2A22FF"))):
        for index in range(-1, 384 // step + 2):
            x, tall = index * step + layer * 9, high + (index * 37 + layer * 11) % 24
            for part in range(3):
                wide, top = step * (3 + part) // 6, base - tall + part * tall // 4
                pen.polygon([(x, top), (x - wide, top + tall // 2), (x + wide, top + tall // 2)], fill=tone)
            pen.rectangle((x - 2, base - tall // 4, x + 2, base), fill=tone)
        pen.rectangle((0, base, 383, 215), fill=tone)
    image.save(folder / "Forest.png")
    for name, notes in dict(Cursor=[(880, 0.04)], Decide=[(660, 0.05), (990, 0.09)], Cancel=[(520, 0.05), (350, 0.09)], Buzzer=[(140, 0.18)],
                            Buy=[(784, 0.06), (988, 0.06), (1319, 0.16)]).items():
        sound(folder / f"{name}.wav", notes)
    beat = 0.22
    sound(folder / "ForestTheme.wav", [(pitch, beat) for bar in ((262, 330, 392, 523), (220, 262, 330, 440), (175, 220, 262, 349), (196, 247, 294, 392))
                                       for pitch in (*bar, *bar[2:0:-1], bar[2], bar[3])], 8000, 0.2)


WHITE_RGBA = (255, 255, 255, 255)


# ---- お店。1 つのスクリーンの中で、ステートを替えて進む

def call(name, memo, **more):
    return dict(action="RuntimeCall", name=name, memo=memo, **more)


def chosen(name, column=None):
    """選んだものの、キーか列。"""
    return dict(selection=name) | (dict(column=column) if column else {})


def row(table, key=None, **shown):
    """テーブルの 1 行の表示。key がなければ、1 行だけのテーブル。"""
    return {"from": dict(table=table) | (dict(key=key) if key else {})} | shown


def rows(table, **where):
    """テーブルから並べる一覧。where は、列と、等しい値。"""
    return {"from": dict(table=table) | (dict(where=[{"column": column, "is": "Equal", "value": value} for column, value in where.items()]) if where else {})}


SELECTIONS = {
    "shop.category": dict(table="GoodsCategory", memo="選んだ大カテゴリー"), "shop.subCategory": dict(table="GoodsSubCategory", memo="選んだ小カテゴリーのタブ"),
    "shop.goods": dict(table="Goods", memo="カーソルのある品"), "shop.wearer": dict(table="Member", initial="First", memo="装備する人")}
# お店に示す状況。途中のステートやダイアログだけを開いても、品と文が出るように、大カテゴリーと品を選んでおく
START = {"shop.category": 1, "shop.goods": 1101}
TESTS = dict(
    Default=dict(name="ふつう", memo="所持金 1200。購入と装備の結果は、プレビューで選ぶ", tables=dict(Player=[dict(money=1200)]), selections=START),
    Poor=dict(name="お金が少ない", memo="所持金 100。最初の品だけを買え、買うと 50 になり、もう 1 つ買える", tables=dict(Player=[dict(money=100)]), selections=START,
              calls=dict(BuyGoods=dict(result="Bought", seconds=0.3, tables=dict(Player=[dict(money=50)])))),
    Empty=dict(name="品がない", memo="小カテゴリーも品もない", tables=dict(GoodsSubCategory=[], Goods=[]), selections={"shop.category": 1}),
    Long=dict(name="長い文と多い品", memo="名前と説明が、欄に収まる最も長いもの。品は 30", selections=START, tables=dict(
        Player=[dict(money=9999999)], Member=[dict(id=1, name="森の守り人", weapon=None, armor=None)],
        Goods=[dict(id=1101 + index, sub_category=11, name=f"伝説の大剣その{index + 1:02}", icon="Sword", price=999999 - index, description="昔の王が森の奥に隠した、光輝く大きな剣。") for index in range(30)])))


def shop_parts():
    call_state, back = (lambda state: dict(action="CallState", state=state)), dict(action="ReturnState")
    panel = lambda id, place, children, **more: dict(id=id, type="Panel", rect=place, children=children, **(dict(style="Window") | more))
    slide = lambda x, y: dict(enter=[tween("position", [x, y], 0.2), tween("opacity", 0, 0.2, ease="Linear")], exit=[tween("opacity", 0, 0.1, ease="Linear")])
    wearer = lambda id, x, text, by: button(id, rect(x, 4, 20, 20), text, [dict(action="MoveSelection", selection="shop.wearer", by=by)], focusable=False)
    return [
        panel("Head", rect(8, 8, 368, 32), [
            label("Title", rect(16, 0, 160, 32), "旅の道具屋"),
            label("Money", rect(216, 0, 136, 32), "0 G", align="Right", styleOverrides=color("#FFFFE060"), data=row("Player", format="{money} G"))], tweens=slide(0, 40)),
        panel("TopMenu", rect(8, 48, 120, 72), [
            button("Buy", rect(8, 8, 104, 24), "買う", [call_state("Category")]),
            button("Leave", rect(8, 40, 104, 24), "店を出る", [go("Title", history="Clear")])], tweens=slide(-40, 0)),
        panel("Talk", rect(136, 48, 240, 40), [
            label("TalkText", rect(16, 0, 208, 40), "", data=row("ShopMessage", dict(state="Shop"), value="text"))],
              memo="大カテゴリーを選ぶ間は、一覧の下に移る", tweens=slide(40, 0)),
        panel("CategoryBack", rect(136, 48, 120, 88), [
            dict(id="Categories", type="ListView", name="大カテゴリー", itemPrefab="CategoryItem", rect=rect(8, 8, 104, 72), data=rows("GoodsCategory"),
                 bind=dict(icon="icon", name="name"), selection="shop.category",
                 interactions=[dict(id="Categories_Submit", event="ItemSubmit", actions=[call_state("GoodsList")])])],
              tweens=slide(-40, 0)),
        panel("GoodsBack", rect(8, 48, 208, 136), [
            dict(id="SubCategories", type="TabView", name="小カテゴリー", rect=rect(8, 8, 192, 20), spacing=[4, 0], data=rows("GoodsSubCategory", category=chosen("shop.category")),
                 bind=dict(text="name"), selection="shop.subCategory",
                 children=[dict(id="SubCategoryTab", type="TabButton", style="Tab", rect=dict(sizeDelta=[60, 20]), text=dict(value="小分類"), selected=True)]),
            dict(id="Goods", type="ListView", name="販売品", itemPrefab="ShopItem", rect=rect(8, 32, 192, 96), edge="Loop",
                 data=rows("Goods", sub_category=chosen("shop.subCategory")), bind=dict(icon="icon", name="name", price="price"), selection="shop.goods",
                 itemEnabledWhen=dict(all=[{"left": dict(table="Player", column="money"), "is": "GreaterOrEqual", "right": dict(column="price")}]),
                 styleOverrides=dict(Normal=dict(fillColor="#FF9AD0A8")),
                 interactions=[dict(id="Goods_Submit", event="ItemSubmit", actions=[call_state("ConfirmBuy")])])], tweens=slide(-40, 0)),
        panel("Detail", rect(224, 48, 152, 104), [
            dict(id="DetailIcon", type="Image", image="Sword", fit="Contain", rect=rect(52, 6, 48, 48), data=row("Goods", chosen("shop.goods"), value="icon")),
            label("DetailText", rect(16, 60, 120, 36), "", wrap=True, verticalAlign="Top", lineSpacing=2,
                  data=row("Goods", chosen("shop.goods"), value="description"))], tweens=slide(40, 0)),
        panel("Wearer", rect(224, 156, 152, 28), [
            wearer("WearerPrevious", 24, "＜", -1),
            dict(id="PreviousGuide", type="InputGuide", button="WearerPrevious", rect=rect(4, 6, 16, 16)),
            label("WearerName", rect(44, 0, 64, 28), "", align="Center", data=row("Member", chosen("shop.wearer"), value="name")),
            wearer("WearerNext", 108, "＞", 1),
            dict(id="NextGuide", type="InputGuide", button="WearerNext", rect=rect(132, 6, 16, 16))], tweens=slide(40, 0)),
        panel("Bar", across(0, 24, top=False), [
            button("Back", rect(0, 0, 80, 24), "もどる", [back], focusable=False, memo="キャンセルのボタン。カーソルは移らず、キャンセルの入力ですぐに戻る。次に入ったときは、前に選んでいた項目から始まる")], style=None, styleOverrides=dict(Normal=dict(background="#C0101C18")))]


def confirm_parts(text):
    """「はい」か「いいえ」を尋ねるダイアログ。結果だけを返し、続きは、開いた側のステートに書く。"""
    close = lambda result: [dict(action="CloseDialog", result=result)]
    return [dict(id="Window", type="Panel", style="Window", rect=center(0, 0, 256, 104)),
            label("Question", center(0, 20, 224, 32), "", align="Center", wrap=True, data=row("Goods", chosen("shop.goods"), format=text)),
            button("Yes", center(-48, -24, 80, 24), "はい", close("Yes")), button("No", center(48, -24, 80, 24), "いいえ", close("No"))]


def shop_states():
    """ステートと、ステートごとの表示。"""
    state = lambda id, name, initial, cancel, **more: dict(op="CreateState", scene="Shop", id=id, values=dict(name=name, focus=dict(initial=initial, remember=not more.get("keepCaller")), cancelElement=cancel, **more))
    shows = lambda state, **elements: dict(op="SetStateElements", scene="Shop", **(dict(state=state) if state else {}), elements=elements)
    choose, leave = dict(input="Submit", text="えらぶ"), dict(input="Cancel", text="もどる")
    toast, back, bell = (lambda text: dict(action="ShowToast", text=text)), dict(action="ReturnState"), dict(action="PlaySe", asset="Buy")
    # 確認のステートは、自分では何も操作させず、表示が終わったらダイアログを開き、その結果で次のステートへ移る
    confirm = lambda id, name, memo: dict(op="CreateState", scene="Shop", id=id, values=dict(name=name, memo=memo, keepCaller=True))
    ask = lambda id, results: dict(op="SetTrigger", scene="Shop", state=id, trigger=dict(
        id=f"{id}_Shown", event="Shown", memo="ダイアログで尋ね、結果に合わせて次のステートへ移る", actions=[dict(action="OpenDialog", dialog=id, results=results)]))
    # 確認のステートには操作できる部品がない。失敗したときも、前のステートに戻す
    failed = lambda text: [dict(action="OpenCommonDialog", message=dict(text=text), buttons=[dict(text="閉じる")], cancelButton=0), back]
    given = dict(goods=chosen("shop.goods"), wearer=chosen("shop.wearer"))
    return [
        dict(op="SetInput", id="WearerPrevious", values=dict(name="前の人", keys=["Z"], buttons=["LeftTrigger"])),
        dict(op="SetInput", id="WearerNext", values=dict(name="次の人", keys=["X"], buttons=["RightTrigger"])),
        dict(op="SetElement", scene="Shop", id="WearerPrevious", values=dict(input="WearerPrevious")),
        dict(op="SetElement", scene="Shop", id="WearerNext", values=dict(input="WearerNext")),
        dict(op="SetScene", id="Shop", values=dict(memo="品を選んで買う。1 つの画面の中で、ステートを替えて進む", guides=[choose, leave])),
        state("Top", "トップメニュー", "Buy", "Leave"), state("Category", "大カテゴリー", "Categories", "Back"),
        state("GoodsList", "品の選択", "Goods", "Back", guides=[choose, dict(input="TabNext", text="種類"), leave],
              memo="小カテゴリーのタブ、品の一覧、装備する人を、同時に操作できる"),
        confirm("ConfirmBuy", "購入の確認", "買うかを、ダイアログ「購入確認」で尋ねる。お店の部品は操作しない"),
        confirm("ConfirmEquip", "装備の確認", "買った品を装備するかを、ダイアログ「装備確認」で尋ねる。お店の部品は操作しない"),
        shows(None, Head="Shown", Bar="Shown"),
        shows("Top", TopMenu="Shown", Talk="Shown", Back="Hidden"),
        shows("Category", TopMenu="Frozen", CategoryBack="Shown", Talk=dict(
            show="Shown", place=dict(position=[136, -144]), tweens=dict(enter=[tween("position", [0, -24], 0.2), tween("opacity", 0, 0.2, ease="Linear")]))),
        shows("GoodsList", GoodsBack="Shown", Detail="Shown", Wearer="Shown"),
        shows("ConfirmBuy", Bar="Frozen"), shows("ConfirmEquip", Bar="Frozen"),
        ask("ConfirmBuy", {"Yes": [call(
            "BuyGoods", "品 goods を 1 つ買い、所持金を減らし、持ち物に加えて保存する。wearer が装備できる品なら Equippable、できない品なら Bought を返す。持ち物の数が上限なら、何も変えずに Full を返す",
            arguments=given, results=dict(
                Equippable=[bell, dict(action="GoToState", state="ConfirmEquip")], Bought=[bell, toast("お買い上げ ありがとう！"), back],
                Full=[toast("これ以上は持てません"), back], Failed=failed("買えませんでした。")))], "No": [back]}),
        ask("ConfirmEquip", {"Yes": [call(
            "EquipGoods", "品 goods を、wearer に装備して保存する。できたら Equipped を返す", arguments=given,
            results=dict(Equipped=[toast("装備しました"), back], Failed=failed("装備できませんでした。")))], "No": [back]}),
        dict(op="ArrangeStates", scene="Shop")]


def make_game(place, folder):
    """森のお店。384×216 の固定の解像度で、キーボードとゲームパッドを主に使うゲーム。"""
    project = place / "ForestShop"
    data = ROOT / "Samples/ForestShop/Database"
    run("create-project", project, "--mode", "fixed", "--size", "384x216", "--name", "森のお店")
    if data.exists():
        shutil.copytree(data, project / "Database")
    else:
        subprocess.run([str(ROOT.parent / "TableMaster/tm.bat"), "export", "--target", "client", "--output", str(project / "Database"), "--project", str(ROOT / "Samples/ForestShopTables")], check=True)
    draw_game(folder)
    to = "--project", project
    run("import", folder / "Window.png", folder / "ButtonFrame.png", "--kind", "image", "--final", "--border", "4,4,4,4", *to)
    run("import", *(folder / f"{name}.png" for name in ("Hand", "Sword", "Potion", "Shield")), "--kind", "image", "--final", *to)
    run("import", folder / "Forest.png", "--kind", "image", *to)
    run("import", *(folder / f"{name}.wav" for name in ("Cursor", "Decide", "Cancel", "Buzzer", "Buy")), "--kind", "se", "--final", *to)
    run("import", folder / "ForestTheme.wav", "--kind", "bgm", *to)
    toast = lambda text: dict(action="ShowToast", text=text)
    operations = [
        dict(op="SetProject", values=dict(tables=dict(path="Database"), selections=SELECTIONS)),
        dict(op="SetProject", values=dict(
            memo="森の中の小さなお店で、旅の道具を買うゲームの見本です。キーボードとゲームパッドで遊ぶ人を主に考えています。",
            se=dict(focus="Cursor", submit="Decide", cancel="Cancel", disabled="Buzzer"), fade=dict(out=0.2, hold=0.05) | {"in": 0.2},
            cursor=dict(hover="Focus", focus=dict(image="Hand", anchor=[0, 0.5], pivot=[1, 0.5], offset=[4, 0])))),
        # スタイルを作った後に、トーストと汎用ダイアログの見た目を決める
        dict(op="SetStyle", id="Window", values=dict(name="窓", states=dict(Normal=dict(image="Window")))),
        dict(op="SetStyle", id="Button", values=dict(name="ボタン", stateDuration=0.05, states=dict(
            Normal=dict(image="ButtonFrame", tint="#FF4A7A62", textColor=WHITE), Hover=dict(tint="#FF62A07E"),
            Focused=dict(tint="#FFB08838", textColor="#FFFFF4C8"), Pressed=dict(scale=0.95), Disabled=dict(opacity=0.4)))),
        dict(op="SetStyle", id="Tab", values=dict(name="タブ", states=dict(
            Normal=dict(image="ButtonFrame", tint="#FF33504A", textColor="#FFA8C0B4"), Selected=dict(tint="#FF62A07E", textColor=WHITE),
            Hover=dict(textColor=WHITE), Focused=dict(tint="#FFB08838", textColor=WHITE)))),
        dict(op="SetStyle", id="Row", values=dict(name="項目", states=dict(
            Normal=dict(background=CLEAR), Hover=dict(background="#40FFFFFF"), Focused=dict(background="#80B08838"), Disabled=dict(opacity=0.45)))),
        dict(op="SetStyle", id="Input", values=dict(name="設定の部品", states=dict(
            Normal=dict(background="#FF122420", textColor=WHITE, fillColor="#FF9AD0A8", borderColor="#FF62A07E", borderWidth=1),
            Hover=dict(borderColor=WHITE), Focused=dict(borderColor="#FFFFE060", fillColor="#FFFFE060")))),
        dict(op="SetStyle", id="Check", values=dict(name="選ぶ部品", states=dict(
            Normal=dict(textColor=WHITE, fillColor="#FF9AD0A8"), Hover=dict(textColor="#FFFFF4C8"), Focused=dict(textColor="#FFFFE060", fillColor="#FFFFE060")))),
        dict(op="CreatePrefab", id="ShopItem", values=dict(
            name="販売品の項目",
            root=dict(
                id="Root", type="Panel", style="Row", rect=dict(sizeDelta=[192, 24]), children=[
                    dict(id="Icon", type="Image", image="Sword", rect=rect(8, 4, 16, 16)),
                    label("Name", rect(32, 0, 96, 24), "品名"),
                    label("Price", rect(128, 0, 56, 24), "0 G", align="Right")]),
            properties={"icon": dict(element="Icon", path="image", valueType="Image"), "name": dict(element="Name", path="text.value", valueType="Text"),
                        "price": dict(element="Price", path="text.value", valueType="Integer", format="{value} G")})),
        dict(op="CreatePrefab", id="CategoryItem", values=dict(
            name="大カテゴリーの項目",
            root=dict(id="Root", type="Panel", style="Row", rect=dict(sizeDelta=[104, 24]), children=[
                dict(id="Icon", type="Image", image="Sword", rect=rect(8, 4, 16, 16)), label("Name", rect(32, 0, 64, 24), "分類")]),
            properties=dict(icon=dict(element="Icon", path="image", valueType="Image"), name=dict(element="Name", path="text.value", valueType="Text")))),
        dict(op="SetProject", values=dict(
            toast=dict(slots={"0": dict(name="お知らせ", style="Window", minWidth=208, maxWidth=320, padding=[8, 5, 8, 5], duration=1.5,
                                        tweens=dict(enter=[tween("position", [0, 32])], exit=[tween("opacity", 0)]))}),
            commonDialog=dict(style="Window", minWidth=256, maxWidth=320, padding=[16, 16, 16, 24], buttonsSpacing=24, tweens=SHOW,
                              button=dict(style="Button", minWidth=80, spacing=16)))),
        # 先にシーンだけを作り、互いに参照できるようにする
        *(scene("Dialog", id, name=name, results=[dict(id="Yes", name="はい"), dict(id="No", name="いいえ")], cancelResult="No", tweens=SHOW)
          for id, name in (("ConfirmBuy", "購入確認"), ("ConfirmEquip", "装備確認"))),
        scene("Layout", "Footer", name="下の操作の説明", memo="ほとんどの画面で共有する。戻る先は、スクリーンごとに変わる", order=10,
              tweens=dict(enter=[tween("position", [0, -24])], exit=[tween("position", [0, -24])])),
        scene("Layout", "SettingSound", name="音の設定", group="Setting"),
        scene("Layout", "SettingGame", name="遊び方の設定", group="Setting"),
        scene("Screen", "Title", name="タイトル", background="#FF18303C", bgm=dict(mode="Play", asset="ForestTheme", fade=0.5, volume=0.8)),
        scene("Screen", "Opening", name="オープニング", background="#FF000000", bgm=dict(mode="Keep"),
              triggers=[dict(id="Opening_End", event="RuntimeEvent", name="MovieEnded", memo="ムービーが最後まで再生された", actions=[go("Shop", history="Clear")]),
                        dict(id="Opening_Skip", event="Input", input="Submit", memo="決定の入力でも飛ばせる", actions=[go("Shop", history="Clear")])]),
        scene("Screen", "Shop", name="お店", background="#FF1A2C28", bgm=dict(mode="Play", asset="ForestTheme", volume=0.5)),
        scene("Screen", "Setting", name="設定", background="#FF1A2C28",
              layouts=[dict(layout="Footer", initial=True), dict(layout="SettingSound", initial=True), dict(layout="SettingGame")]),
        dict(op="SetProject", values=dict(startScreen="Title")),
        dict(op="SetScene", id="Setting", values=dict(memo="タブで、内容のレイアウトを切り替える。変えた値は、すぐに反映し、戻るときに保存する"))]
    menu = [
        button("Start", rect(0, 0, 128, 24), "はじめから", [go("Opening")]),
        button("Continue", rect(0, 0, 128, 24), "つづきから", [dict(action="Branch", cases=[
            dict(name="セーブデータあり", memo="保存したデータが 1 つ以上ある", actions=[
                dict(action="RuntimeCall", name="LoadGame", memo="最後に保存したデータを読み込む"), go("Shop", history="Clear")]),
            dict(name="セーブデータなし", actions=[toast("セーブデータがありません")])])]),
        button("Setting", rect(0, 0, 128, 24), "せってい", [go("Setting")]),
        button("Quit", rect(0, 0, 128, 24), "おわる", [dict(
            action="OpenCommonDialog", message=dict(text="ゲームを終わりますか？"), buttons=[dict(text="はい"), dict(text="いいえ")], initialButton=1, cancelButton=1,
            results={"0": [dict(action="Quit")]})])]
    operations += add(
        "Title", dict(id="Back", type="Image", image="Forest", rect=inside(0, 0, 0, 0), name="背景"),
        label("Logo", rect(72, 24, 240, 48), "森のお店", size=36, align="Center", styleOverrides=color("#FFFFF4C8"),
              tweens=dict(enter=[tween("position", [0, 24], 0.4, ease="OutBack"), tween("opacity", 0, 0.3, ease="Linear")])),
        dict(id="Menu", type="Panel", rect=rect(128, 88, 128, 112), arrange="Vertical", spacing=[0, 5], childAlign="TopCenter", children=menu,
             tweens=dict(enter=[tween("position", [0, -24], 0.25, 0.15), tween("opacity", 0, 0.25, 0.15, "Linear")])))
    operations += [dict(op="SetScene", id="Title", values=dict(focus=dict(initial="Start", wrap=True)))]
    operations += add(
        "Opening", dict(id="Movie", type="Placeholder", content="Video", rect=inside(0, 40, 0, 40), text=dict(value="オープニングのムービー"),
                        memo="オープニングのムービーを、表示の完了と同時に再生する。終わったら MovieEnded を知らせる"),
        button("Skip", corner(-8, 8, 80, 24, [1, 0]), "とばす", [go("Shop", history="Clear")]))
    operations += add("Shop", *shop_parts())
    operations += add("ConfirmBuy", *confirm_parts("{name}を {price} G で買いますか？"))
    operations += add("ConfirmEquip", *confirm_parts("{name}を 装備しますか？"))
    operations += [dict(op="SetScene", id=id, values=dict(focus=dict(initial="Yes"))) for id in ("ConfirmBuy", "ConfirmEquip")]
    operations += add(
        "Footer", dict(id="Bar", type="Panel", rect=across(0, 24, top=False), styleOverrides=dict(Normal=dict(background="#C0101C18")), children=[
            button("Back", rect(0, 0, 80, 24), "もどる", [dict(action="GoBack")],
                   memo="キャンセルのボタン。マウスの右ボタンでも同じ動作をする")]))
    operations += [dict(op="SetScene", id="Footer", values=dict(cancelElement="Back", guides=[dict(input="Submit", text="えらぶ"), dict(input="Cancel", text="もどる")])),
                   dict(op="SetScene", id="Opening", values=dict(guides=[])),
                   # 左下には「もどる」のボタンがあるため、共通のガイドは右下に置く
                   dict(op="SetProject", values=dict(guideBar=dict(enabled=True, anchor=[1, 0], pivot=[1, 0], position=[-8, 4]))),
                   dict(op="SetScreenLayout", screen="Setting", layout="Footer", overrides={
                       "Back_Click": [dict(action="RuntimeCall", name="SaveSettings", memo="設定を保存する"), dict(action="GoBack")]})]
    tab = lambda id, x, text, layout, **more: dict(id=id, type="TabButton", style="Tab", group="Setting", layout=layout, rect=rect(x, 16, 112, 24),
                                                   text=dict(value=text), **more)
    operations += add("Setting", tab("TabSound", 72, "音", "SettingSound", selected=True), tab("TabGame", 200, "遊び方", "SettingGame"),
                      dict(id="Body", type="Panel", style="Window", rect=rect(48, 48, 288, 128)))
    row = lambda id, y, text: label(id, rect(72, y, 96, 24), text)
    slider = lambda id, y, key: dict(id=id, type="Slider", style="Input", rect=rect(176, y, 128, 24), value=0.8, handleSize=[8, 16],
                                     data=info(key, "Number", 0.8, "0〜1。動かすたびに、音の大きさに反映する"))
    operations += add("SettingSound", row("BgmName", 72, "音楽"), slider("BgmVolume", 72, "setting.bgmVolume"), row("SeName", 112, "効果音"),
                      slider("SeVolume", 112, "setting.seVolume"))
    radio = lambda id, x, text, **more: dict(id=id, type="RadioButton", style="Check", group="Speed", value=id, rect=rect(x, 72, 40, 24),
                                             text=dict(value=text, align="Left"),
                                             data=info("setting.messageSpeed", "Text", memo="選ばれているボタンの value を保存する"), **more)
    operations += add(
        "SettingGame", row("SpeedName", 72, "文字の速さ"), radio("Slow", 176, "遅"), radio("Normal", 224, "中", selected=True), radio("Fast", 272, "速"),
        row("VibrationName", 112, "振動"),
        dict(id="Vibration", type="CheckBox", style="Check", rect=rect(176, 112, 80, 24), checked=True, text=dict(value="使う", align="Left"),
             data=info("setting.vibration", "Boolean", True)))
    operations += shop_states()
    operations += [dict(op="SetTestData", id=id, values=values) for id, values in TESTS.items()] + [dict(op="SetProject", values=dict(testData="Default"))]
    operations.append(dict(op="ArrangeNodes"))
    apply(project, folder, operations, "見本の画面を作る")
    return project


def make_tool(place, folder):
    """作業の一覧。1280×720 から始まる可変の解像度で、マウスを主に使うツール。"""
    project = place / "TaskBoard"
    run("create-project", project, "--mode", "variable", "--size", "1280x720", "--min-size", "960x540", "--name", "作業ボード")
    icon = Image.new("RGBA", (64, 64))
    pen = ImageDraw.Draw(icon)
    pen.rounded_rectangle((4, 4, 59, 59), 12, fill="#3D7BF0FF")
    pen.line([(18, 33), (28, 44), (47, 21)], fill="#FFFFFFFF", width=7, joint="curve")
    icon.save(folder / "AppIcon.png")
    run("import", folder / "AppIcon.png", "--kind", "image", "--project", project)
    text, quiet, accent = "#FF20242C", "#FF6A7280", "#FF3D7BF0"
    close = lambda id, x, y, value, result, style="Plain": button(id, corner(x, y, 120, 40, [1, 0]), value, [dict(action="CloseDialog", result=result)], style)
    saved = lambda value: dict(action="ShowToast", text=value)
    field = lambda kind, id, y, **more: dict(id=id, type=kind, style="Field", rect=across(y, 40, 160, 24), **more)
    name = lambda id, y, value: label(id, rect(24, y, 128, 40), value, styleOverrides=color(quiet))
    panel = dict(Normal=dict(background=WHITE, cornerRadius=12))
    operations = [
        dict(op="SetProject", values=dict(
            memo="1 人で使う、作業の一覧のツールの見本です。マウスとキーボードで操作し、ウィンドウの広さは自由に変えられます。",
            font=dict(size=18), fade=dict(color="#FFF2F4F8", out=0.1) | {"in": 0.1}, cursor=dict(hover="Pointer"))),
        dict(op="SetStyle", id="Primary", values=dict(name="主なボタン", stateDuration=0.08, states=dict(
            Normal=dict(background=accent, textColor=WHITE, cornerRadius=8), Hover=dict(background="#FF5A91F5"), Pressed=dict(background="#FF2C62CC"),
            Focused=dict(borderColor=text, borderWidth=2), Disabled=dict(opacity=0.4)))),
        dict(op="DuplicateStyle", id="Primary", to="Danger"),
        dict(op="SetStyle", id="Danger", values=dict(name="取り消せない操作", states=dict(
            Normal=dict(background="#FFD64545"), Hover=dict(background="#FFE46060"), Pressed=dict(background="#FFB53232")))),
        dict(op="SetStyle", id="Plain", values=dict(name="ほかのボタン", stateDuration=0.08, states=dict(
            Normal=dict(background="#FFE8ECF2", textColor=text, cornerRadius=8), Hover=dict(background="#FFDCE3EE"), Pressed=dict(background="#FFC8D2E2"),
            Focused=dict(borderColor=accent, borderWidth=2)))),
        dict(op="SetStyle", id="Nav", values=dict(name="左の切り替え", states=dict(
            Normal=dict(background=CLEAR, textColor="#FFC4CCD8", cornerRadius=8), Selected=dict(background="#FF3A4456", textColor=WHITE),
            Hover=dict(textColor=WHITE, background="#FF323B4B"), Focused=dict(borderColor=accent, borderWidth=2)))),
        dict(op="SetStyle", id="Field", values=dict(name="入力欄", states=dict(
            Normal=dict(background="#FFF7F9FC", textColor=text, fillColor=accent, borderColor="#FFCBD3DF", borderWidth=1, cornerRadius=6),
            Hover=dict(borderColor="#FF8FA3C0"), Focused=dict(borderColor=accent, borderWidth=2)))),
        dict(op="SetStyle", id="Choice", values=dict(name="選ぶ部品", states=dict(
            Normal=dict(textColor=text, fillColor=accent, cornerRadius=4), Focused=dict(textColor=accent)))),
        dict(op="SetStyle", id="Line", values=dict(name="一覧の行", states=dict(
            Normal=dict(background="#FFF7F9FC", cornerRadius=8), Hover=dict(background="#FFE6EEFC"), Selected=dict(background="#FFD8E5FD"),
            Focused=dict(borderColor=accent, borderWidth=2), Disabled=dict(opacity=0.5)))),
        dict(op="CreatePrefab", id="TaskItem", values=dict(name="作業の 1 行", root=dict(
            id="Root", type="Panel", style="Line", rect=dict(sizeDelta=[640, 56]), children=[
                label("Name", across(0, 56, 20, 240), "作業", styleOverrides=color(text), overflow="Ellipsis"),
                label("Limit", corner(-20, 0, 200, 56, [1, 1]), "期限", align="Right", styleOverrides=color(quiet))]), properties={
                    "name": dict(element="Name", path="text.value", valueType="Text"),
                    "limit": dict(element="Limit", path="text.value", valueType="Text", format="期限 {value}")})),
        dict(op="SetStyle", id="Notice", values=dict(name="お知らせ", states=dict(Normal=dict(background="#F0252C38", textColor=WHITE, cornerRadius=8)))),
        dict(op="SetStyle", id="Card", values=dict(name="ダイアログの地", states=panel)),
        dict(op="SetProject", values=dict(
            toast=dict(slots={"0": dict(name="お知らせ", anchor=[1, 0], pivot=[1, 0], position=[-24, 24], minWidth=320, maxWidth=480, padding=[16, 15, 16, 15], align="Left",
                                        style="Notice", duration=2.5, overlap="Stack", direction="Up", spacing=8,
                                        tweens=dict(enter=[tween("position", [80, 0], 0.2), tween("opacity", 0, 0.2, ease="Linear")], exit=[tween("opacity", 0, 0.2, ease="Linear")]))}),
            commonDialog=dict(style="Card", minWidth=440, maxWidth=560, padding=[24, 24, 24, 24], titleSpacing=16, buttonsSpacing=32, tweens=SHOW,
                              title=dict(size=24, color=text), message=dict(color=text, lineSpacing=4),
                              button=dict(style="Plain", height=40, minWidth=120, maxWidth=240, spacing=16)))),
        scene("Dialog", "EditTask", name="作業の編集", results=[dict(id="Save", name="保存"), dict(id="Delete", name="削除"), dict(id="Cancel", name="やめる")],
              cancelResult="Cancel", tweens=SHOW, memo="新しく作るときと、選んだ作業を直すときの、両方で使う。新しく作るときは、削除を無効にする"),
        scene("Dialog", "ConfirmDelete", name="削除の確認", results=[dict(id="Delete", name="削除する"), dict(id="Cancel", name="やめる")],
              cancelResult="Cancel", closeOnBackdrop=True, tweens=SHOW),
        scene("Layout", "TaskList", name="作業の一覧", group="Page", tweens=dict(enter=[tween("opacity", 0, 0.1, ease="Linear")], exit=[tween("opacity", 0, 0.1, ease="Linear")])),
        scene("Layout", "Preference", name="設定", group="Page", tweens=dict(enter=[tween("opacity", 0, 0.1, ease="Linear")], exit=[tween("opacity", 0, 0.1, ease="Linear")])),
        scene("Screen", "Loading", name="起動中", background="#FFF2F4F8", triggers=[dict(
            id="Loading_Done", event="RuntimeEvent", name="Loaded", memo="作業のデータの読み込みが終わった", actions=[go("Main", history="Clear")])]),
        scene("Screen", "Main", name="作業画面", background="#FFF2F4F8", layouts=[dict(layout="TaskList", initial=True), dict(layout="Preference")]),
        dict(op="SetProject", values=dict(startScreen="Loading"))]
    operations += add(
        "Loading", dict(id="Icon", type="Image", image="AppIcon", rect=center(0, 48, 64, 64)),
        label("Text", center(0, -16, 320, 32), "読み込んでいます", align="Center", styleOverrides=color(quiet)),
        dict(id="Progress", type="ProgressBar", rect=center(0, -56, 320, 8), value=0.4,
             styleOverrides=dict(Normal=dict(background="#FFD6DDE8", fillColor=accent, cornerRadius=4)), data=info("loading.progress", "Number", 0.4, "0〜1")))
    nav = lambda id, y, value, layout, **more: dict(id=id, type="TabButton", style="Nav", group="Page", layout=layout, rect=across(y, 48, 16, 16),
                                                    text=dict(value=value, align="Left", padding=[16, 0, 0, 0]), **more)
    operations += add(
        "Main", dict(id="Side", type="Panel", rect=dict(anchorMin=[0, 0], anchorMax=[0, 1], pivot=[0, 0.5], sizeDelta=[240, 0]),
                     styleOverrides=dict(Normal=dict(background="#FF252C38")), children=[
                         dict(id="SideIcon", type="Image", image="AppIcon", rect=rect(20, 20, 32, 32)),
                         label("SideTitle", rect(64, 16, 160, 40), "作業ボード", styleOverrides=color(WHITE)),
                         nav("NavTasks", 88, "作業", "TaskList", selected=True), nav("NavPreference", 144, "設定", "Preference"),
                         button("Exit", dict(anchorMin=[0, 0], anchorMax=[1, 0], pivot=[0.5, 0], position=[0, 16], sizeDelta=[-32, 40]), "終了", [
                             dict(action="RuntimeCall", name="SaveAll", memo="まだ書き込んでいない変更を保存する"), dict(action="Quit")], "Nav")]))
    body = dict(id="Body", type="Panel", rect=inside(264, 24, 24, 88), styleOverrides=panel)
    delete = dict(action="OpenDialog", dialog="ConfirmDelete", results={"Delete": [
        dict(action="RuntimeCall", name="DeleteTask", memo="選んだ作業を削除する"), saved("作業を削除しました")]})
    edit = lambda memo: dict(action="OpenDialog", dialog="EditTask", results={
        "Save": [dict(action="RuntimeCall", name="SaveTask", memo=memo), saved("作業を保存しました")], "Delete": [delete]})
    operations += add(
        "TaskList", label("Heading", across(24, 48, 264, 400), "作業", size=28, styleOverrides=color(text)),
        button("New", corner(-24, -24, 160, 48, [1, 1]), "＋ 新しい作業", [edit("入力した内容で、新しい作業を作る")], "Primary"),
        body | dict(children=[
            dict(id="Tasks", type="ListView", name="作業の一覧", itemPrefab="TaskItem", spacing=[0, 8],
                 rect=inside(16, 16, 16, 16) | dict(pivot=[0.5, 1], position=[0, -16]),
                 memo="期限の近い順に並べる。終わった作業は Disabled とし、最後に置く。最後に開いた作業を Selected とする", sizeMode="Shrink", fitItems=True, data=info("tasks", "List"),
                 styleOverrides=dict(Normal=dict(fillColor="#FF9AA8BC")),
                 sampleItems=[dict(values=dict(name=n, limit=d), state=s) for n, d, s in (
                     ("画面の一覧を作る", "1/8", "Normal"), ("ボタンの見た目を決める", "1/12", "Selected"), ("効果音を選ぶ", "1/15", "Normal"),
                     ("説明書の下書き", "1/20", "Normal"), ("要件をまとめる", "12/20", "Disabled"))],
                 interactions=[dict(id="Tasks_Submit", event="ItemSubmit", memo="選んだ作業の内容を入れて開く", actions=[edit("選んだ作業に、入力した内容を反映する")])])]))
    option = lambda **items: [dict(id=key, text=value) for key, value in items.items()]
    operations += add(
        "Preference", label("Heading", across(24, 48, 264, 400), "設定", size=28, styleOverrides=color(text)),
        body | dict(children=[
            name("SortName", 24, "並べ方"),
            field("DropDown", "Sort", 24, options=option(Limit="期限の順", Name="名前の順", Made="作った順"), selected="Limit", data=info("setting.sort", "Text", "Limit")),
            name("SizeName", 80, "文字の大きさ"),
            dict(id="TextSize", type="Slider", style="Field", rect=across(88, 24, 160, 24), min=12, max=32, step=2, value=18, data=info("setting.textSize", "Integer", 18)),
            dict(id="Hide", type="CheckBox", style="Choice", rect=rect(160, 132, 360, 32), text=dict(value="終わった作業を隠す", align="Left"), data=info("setting.hideDone", "Boolean", False)),
            button("Reset", rect(160, 184, 200, 40), "初めの設定に戻す", [dict(action="RuntimeCall", name="ResetSetting", memo="設定を既定の値に戻す"),
                                                                  saved("設定を戻しました")], "Plain")]))
    operations += add(
        "EditTask", dict(id="Window", type="Panel", rect=center(0, 0, 560, 360), styleOverrides=panel, children=[
            label("Heading", rect(24, 20, 400, 40), "作業の内容", size=24, styleOverrides=color(text)),
            name("NameName", 80, "名前"), field("TextInput", "TaskName", 80, hint="例: 画面の一覧を作る", maxLength=60, data=info("task.name", "Text", "画面の一覧を作る")),
            name("LimitName", 136, "期限"), field("TextInput", "TaskLimit", 136, hint="例: 1/8", maxLength=10, data=info("task.limit", "Text", "1/8", "月/日。日付でなければ、保存を無効にする")),
            name("StateName", 192, "状態"), field("DropDown", "TaskState", 192, options=option(Todo="まだ", Doing="作業中", Done="終わった"), selected="Doing",
                                                data=info("task.state", "Text", "Doing")),
            button("Delete", corner(24, 24, 120, 40, [0, 0]), "削除", [dict(action="CloseDialog", result="Delete")], "Plain"),
            close("Cancel", -160, 24, "やめる", "Cancel"), close("Save", -24, 24, "保存", "Save", "Primary")]))
    operations += add(
        "ConfirmDelete", dict(id="Window", type="Panel", rect=center(0, 0, 440, 200), styleOverrides=panel, children=[
            label("Question", rect(24, 24, 392, 80), "この作業を削除しますか？\n削除すると、元に戻せません。", styleOverrides=color(text), lineSpacing=4),
            close("Cancel", -160, 24, "やめる", "Cancel"), close("Delete", -24, 24, "削除する", "Delete", "Danger")]))
    operations += [dict(op="SetScene", id=id, values=dict(focus=dict(initial=first))) for id, first in dict(
        EditTask="TaskName", ConfirmDelete="Cancel", Main="NavTasks").items()]
    operations.append(dict(op="ArrangeNodes"))
    apply(project, folder, operations, "見本の画面を作る")
    return project


if __name__ == "__main__":
    place = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "Samples").resolve()
    for name in ("ForestShop", "TaskBoard"):
        if (place / name).exists():
            raise SystemExit(f"{place / name} がすでにあります。中を確かめ、移すか削除してから実行してください。")
    for make in (make_game, make_tool):
        with tempfile.TemporaryDirectory(dir=ROOT / "ai_temporary") as folder:
            project = make(place, Path(folder))
        result = run("deploy", "--verify", "--project", project)
        print(project.name, result["data"]["comparedImages"], "枚を比較")
        for item in result["warnings"]:
            print(" ", item["code"], item.get("scene", ""), item.get("element", ""), item["message"])
