# M3 実施記録

[実装計画](../07-ImplementationPlan.md) の M3 の結果。2026-12-30 に実装と自動試験を終えた。Unity の値との比較は後に回し、M5 で行って一致した。すべての完了条件を満たした。

## 作ったもの

- 配置の計算、自動の整列、解像度可変の伸縮（`core/layout.py`、`core/stage.py`）
- 文字の配置（`core/text.py`）、状態ごとの見た目（`core/looks.py`）、すべての UI 部品の描画と重ね合わせ（`core/painting.py`）
- 警告 `OUT_OF_SCREEN`、`TEXT_OVERFLOW`、`MISSING_GLYPH`、`OFF_GRID` と、ビットマップ系フォントの大きさのエラー（`core/visuals.py`、`core/validation.py`）
- コマンド `rects`、`render`、`import`
- 一括操作 `AlignElements`、`DistributeElements`、`SetAnchor` と、`MoveElement` の `keepPosition`

## 完了条件の確認

| 完了条件 | 状態 | 内容 |
| --- | --- | --- |
| 配置が Unity の値と一致する | 満たした | Unity 6000.7.1f1 の RectTransform と、3 段の入れ子の部品 1,338 個の四隅を比べた。アンカー、範囲外のピボット、回転、反転を含む拡大を混ぜ、差は最大 0.0013 だった。比べる処理は、Git に含めない `ai_temporary/unity/` に置いた |
| 見本の PNG を人間が確認している | 満たした | `ai_temporary/tools/make_gallery.py` で、全 15 種類の部品と全 6 状態の見本を作り、2026-12-30 に人間が承認した |
| 9 スライスと文字が 2 つの解像度で崩れない | 満たした | 384×216 と 1600×900 の見本を、AI が目で確かめた |

自動試験 295 件に合格した。承認された見本は、正解の画像として `ai_temporary/tests/golden/` に登録した。人間の確認なしに更新しない。

スクリーン 100 枚、ボタン 5,000 個のプロジェクトで、検証は 0.4 秒、1 回の `apply` は 2.3 秒かかる。

## 見本から分かったこと

- 無効の見た目を不透明度で表すと、親と子の両方にスタイルがある場合、不透明度が掛け合わされて、子がさらに薄くなる。仕様のとおりの動きである
- 押したときの `scale` を 0.9 などの半端な値にすると、ビットマップ系の文字は形が崩れる

## 後の段階に残したもの

| 内容 | 段階 |
| --- | --- |
| Tween の途中の姿（`render` の `--phase` と `--time`）、複数のトーストのずらし方、`UNREACHABLE_FOCUS` | M4 |
| `render-flow` | M5 |
| Unity の RectTransform の値との比較 | M5 で行った |
