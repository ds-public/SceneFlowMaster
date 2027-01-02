"""見本のお店のテーブル Samples/ForestShopTables を、TableMaster の CLI だけで作る。使い方: make_shop_tables.py [作る場所]

TableMaster は、このツールの隣のフォルダにあるものを使う。すでにある場所には作らない。人間が直した値を、消さないためである。
"""

import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
# 隣にある、お店の見本の中。お店を、そのフォルダだけで完結させる
OUTPUT = "../ForestShop/Database"
TABLE_MASTER = ROOT.parent / "TableMaster" / "tm.bat"


def column(name, type_, title, **items):
    return dict(name=name, type=type_, displayName=title, **items)


def to(name, title, table, **items):
    return dict(name=name, reference=dict(table=table, column="id", display="name"), displayName=title, **items)


def table(title, memo, columns, *lines, key="id", kind="readOnly", index=None):
    """値を並べた行から、テーブルを作る。None は空欄を表す。key が None なら、1 行だけのテーブルとする。"""
    names = [item["name"] for item in columns]
    assert all(len(line) == len(names) for line in lines), title
    return dict(name=title, memo=memo, kind=kind, columns=columns) | (dict(primaryKey=dict(columns=[key])) if key else dict(rowMode="single")) | (
        dict(secondaryKeys=[dict(name=f"by_{index}", columns=[index])]) if index else {}) | dict(
        rows=[{name: value for name, value in zip(names, line) if value is not None} for line in lines])


ID = column("id", "int", "識別子")
ICON = column("icon", "string", "アイコン", description="ForestShop の画像の素材の ID")
SWORD, AXE, BOW, SHIELD, ARMOR, HELMET, MEDICINE, FOOD, TRAVEL = (kind * 10 + number for kind in (1, 2, 3) for number in (1, 2, 3))
GOODS = {
    SWORD: ("Sword", ("木の剣", 50, "攻撃力 3。だれでも楽に振れる、軽い剣。"), ("銅の剣", 300, "攻撃力 8。重みで断ち切る、丈夫な剣。"),
            ("鉄の剣", 900, "攻撃力 15。旅の戦士が愛用する剣。"), ("鋼の剣", 2400, "攻撃力 26。よく鍛えられた鋭い剣。"),
            ("銀の剣", 5200, "攻撃力 40。魔物を退ける清らかな剣。"), ("金の剣", 9800, "攻撃力 55。王にふさわしい輝く剣。")),
    AXE: ("Sword", ("石の斧", 80, "攻撃力 5。木を切る道具にもなる斧。"), ("鉄の斧", 1100, "攻撃力 19。一撃が重い、両手の斧。"),
          ("鋼の斧", 2900, "攻撃力 31。よろいも割る厚い刃の斧。")),
    BOW: ("Sword", ("木の弓", 70, "攻撃力 4。狩りに使う小さな弓。"), ("長い弓", 850, "攻撃力 13。遠くの敵をねらえる弓。"),
          ("銀の弓", 4800, "攻撃力 37。月の光を宿した弓。")),
    SHIELD: ("Shield", ("木の盾", 40, "防御力 2。軽くて持ちやすい盾。"), ("鉄の盾", 700, "防御力 10。しっかり身を守る盾。"),
             ("銀の盾", 4200, "防御力 24。魔法も防ぐ美しい盾。")),
    ARMOR: ("Shield", ("皮の鎧", 120, "防御力 5。動きやすい、なめし皮の鎧。"), ("鉄の鎧", 1500, "防御力 18。重いが頼りになる鎧。"),
            ("銀の鎧", 6400, "防御力 36。騎士団に伝わる鎧。")),
    HELMET: ("Shield", ("皮の帽子", 60, "防御力 2。日よけにもなる帽子。"), ("鉄の兜", 650, "防御力 9。頭をすっぽり包む兜。")),
    MEDICINE: ("Potion", ("薬草", 10, "体力を 20 回復する。少し苦い。"), ("回復薬", 50, "体力を 100 回復する。甘い味の薬。"),
               ("毒消し", 20, "毒を治す。旅の前に備えたい薬。")),
    FOOD: ("Potion", ("木の実", 5, "体力を 5 回復する。森でとれた実。"), ("焼きパン", 15, "体力を 30 回復する。焼きたて。")),
    TRAVEL: ("Potion", ("たいまつ", 30, "暗い洞窟を明るく照らす。"), ("帰りの羽", 200, "最後に立ち寄った町へ戻れる。")),
}

TABLES = dict(
    GoodsCategory=table("大カテゴリー", "お店で、最初に選ぶ分類", [ID, column("name", "string", "名称"), ICON],
                        (1, "武器", "Sword"), (2, "防具", "Shield"), (3, "道具", "Potion")),
    GoodsSubCategory=table("小カテゴリー", "品の一覧の上に、タブで並べる分類", [ID, to("category", "大カテゴリー", "GoodsCategory"), column("name", "string", "名称")],
                           *((number, number // 10, name) for number, name in zip(GOODS, ("剣", "斧", "弓", "盾", "鎧", "兜", "薬", "食べ物", "旅の品"))),
                           index="category"),
    Goods=table("品", "お店に並ぶ品",
                [ID, to("sub_category", "小カテゴリー", "GoodsSubCategory"), column("name", "string", "名称"), ICON,
                 column("price", "int", "値段", range=[0, 999999]), column("description", "string", "説明", description="お店の説明の欄に、2 行で収まる長さにする")],
                *((group * 100 + number, group, name, icon, price, text) for group, (icon, *items) in GOODS.items() for number, (name, price, text) in enumerate(items, 1)),
                index="sub_category"),
    ShopMessage=table("店の人の言葉", "お店の画面の、ステートごとの言葉", [column("state", "string", "ステート", description="ForestShop の Shop の、ステートの ID"), column("text", "string", "言葉")],
                      ("Top", "いらっしゃい！ 何にする？"), ("Category", "どんな品を お探しかな？"), key="state"),
    Member=table("仲間", "装備する人と、今の装備", [ID, column("name", "string", "名前"), to("weapon", "武器", "Goods", nullable=True), to("armor", "防具", "Goods", nullable=True)],
                 (1, "勇者", None, None), (2, "戦士", AXE * 100 + 1, SHIELD * 100 + 1), (3, "狩人", BOW * 100 + 1, None), kind="readWrite"),
    Player=table("プレイヤー", "持ち主の情報。1 行だけ", [column("money", "int", "所持金", range=[0, 9999999])], (1200,), key=None, kind="readWrite"),
    Inventory=table("持ち物", "持っている品と数", [to("goods", "品", "Goods"), column("count", "int", "個数", range=[0, 99])],
                    (MEDICINE * 100 + 1, 2), key="goods", kind="readWrite"))


def make(folder, output=None, title="森の道具屋のテーブル", memo="SceneFlowMaster の見本 ForestShop の、お店に示すデータ", tables=TABLES):
    """テーブルを作り、クライアント用に出力する。output は、folder からの相対の出力先。警告も許さない。"""
    def run(*args):
        place = [] if args[0] == "create-project" else ["--project", str(folder)]
        done = subprocess.run([str(TABLE_MASTER), *map(str, args), *place, "--json"], capture_output=True, encoding="utf-8")
        result = json.loads(done.stdout) if done.stdout.strip() else None
        if not result or not result["success"] or result["warnings"]:
            raise SystemExit(f"{args[0]}: " + (json.dumps(result["errors"] + result["warnings"], ensure_ascii=False, indent=1) if result else done.stderr))
        return result["data"]

    if folder.exists():
        raise SystemExit(f"すでにある: {folder}")
    run("create-project", folder, "--display-name", title, "--description", memo)
    operations = folder / "Operations.json"
    operations.write_text(json.dumps(dict(type="Operations", formatVersion=1, operations=[
        dict(op="CreateTable", table=name, folder="", data=data) for name, data in tables.items()]), ensure_ascii=False), "utf-8")
    run("work", "begin", f"{title}を作る")
    try:
        run("apply", "--input", operations, "--message", "最初の版")
        if output:
            run("set-project", "--client-output", output)
        found = run("validate", "--export")
        run("export", "--target", "client")
    finally:
        operations.unlink()
        run("work", "end")
    # 見本には、保存履歴を含めない
    shutil.rmtree(folder / ".TableMaster")
    return found


if __name__ == "__main__":
    target = (Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "Samples/ForestShopTables").resolve()
    print(json.dumps(make(target, OUTPUT), ensure_ascii=False))
