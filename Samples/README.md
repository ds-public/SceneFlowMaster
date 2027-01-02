# 見本

| フォルダ | 内容 |
| --- | --- |
| `ForestShop/` | 解像度固定（384×216）のゲーム。キーボードとゲームパッドで、お店の品を選んで買う。お店の画面（`Shop`）は、5 つのステートで作ってある。購入と装備の確認のステートは、それぞれのダイアログ（`ConfirmBuy`、`ConfirmEquip`）を開き、その結果で次のステートへ移る。品、分類、言葉などは、隣の `ForestShopTables/` のデータを示す。`TestData/` に、ふつう（`Default`）、お金が少ない（`Poor`）、品がない（`Empty`）、長い文と多い品（`Long`）の 4 つの確認用データがある |
| `TaskBoard/` | 解像度可変（1280×720 から）のツール。マウスで、作業の一覧を編集する |
| `ForestShopTables/` | `ForestShop` のお店に示す品、分類、言葉などを入れた、TableMaster のプロジェクト。`Output/Client/` に、クライアント用の出力があり、お店の画面はこれを読む |

`ForestShop/` を別の場所へ写すときは、`ForestShopTables/` も隣に写す。ないと、お店の画面を表示できない。

`ForestShop/` と `TaskBoard/` は、フォルダの中の `Output/` に、出力した指示書がある。`Output/README.md` から読む。画像と音も、この見本のために作ったもので、自由に使える。フォントのライセンスは、`Assets/Fonts/` の文書に示す。
