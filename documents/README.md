# SceneFlowMaster の文書

全体像は 01、02 の順に読む。本仕様は 2026-12-30 に承認された。実装は M10 まで終わった。残った問題の扱いは、人間が決めた（[09 受け入れ試験](09-Acceptance.md) 第 3 章）。実際の機器での残りの確認は、版が `1.0.0` 程度に達してから行う。

| 文書 | 内容 |
| --- | --- |
| [01 要件定義](01-Requirements.md) | 作るものの目的と条件。人間が決めた内容 |
| [02 仕様書](02-Specification.md) | 配置、シーン、操作、遷移、演出、検証、指示書の出力の動作 |
| [03 データ形式](03-DataFormat.md) | フォルダ構成と、JSON の項目 |
| [04 CLI 仕様](04-CliSpecification.md) | `sfm.bat` のコマンド、一括操作、応答 |
| [05 GUI 仕様](05-GuiSpecification.md) | フロー編集、シーン編集、プレビューの画面と操作 |
| [06 イージングの計算仕様](06-Easing.md) | 補間の式、定数、検算値 |
| [07 実装計画](07-ImplementationPlan.md) | 段階ごとの作業と完了条件、人間に確認すること |
| [08 AI 向けの制作手順](08-AiGuide.md) | AI が CLI で下書きを作り、指示書を出力するまでの手順 |
| [09 受け入れ試験](09-Acceptance.md) | 全体の流れの確かめ方、仕様書と試験の対応、残った問題 |

`records/` には、終わった段階の記録を置く。更新せず、実装の根拠にも使わない。

| 記録 | 内容 |
| --- | --- |
| [仕様草案](records/SpecificationDraft.md) | 2026-12-30 時点の草案 |
| [トーストと汎用ダイアログの仕様草案](records/ToastAndCommonDialogDraft.md) | 2026-12-31 時点の草案 |
| [ステートマシンの仕様草案](records/StateMachineDraft.md) | 2027-01-01 時点の草案。実装の段階は [実装計画](07-ImplementationPlan.md) の S1〜S6 |
| [ランタイム共通仕様の草案](records/RuntimeCommonDraft.md) | 2027-01-02 時点の草案。同じ日に承認。各ツールの出力を、複数のエンジンで同じように動かすための決まり |
| [「お店」で実データを使うための改定案](records/ShopDataDraft.md) | 2027-01-02 時点の草案。同じ日に承認し、仕様書に移した。TableMaster のデータを表示するための、仕様書の改定の内容 |
| [M0 実施記録](records/M0Results.md) | 環境の準備と、技術の確認の結果 |
| [M1 実施記録](records/M1Results.md) | データの読み取りと検証の結果 |
| [M2 実施記録](records/M2Results.md) | 保存、排他、一括操作の結果 |
| [M3 実施記録](records/M3Results.md) | 配置と描画の結果。未確認の完了条件を含む |
| [M4 実施記録](records/M4Results.md) | プレビューの進行の結果 |
| [M5 実施記録](records/M5Results.md) | 指示書の出力と、残りの CLI、Unity での実装の確認の結果 |
| [M6 実施記録](records/M6Results.md) | GUI の骨組みとプレビューの結果。未確認の完了条件を含む |
| [M7 実施記録](records/M7Results.md) | フロー編集、保存、復旧、検証の一覧の結果 |
| [M8 実施記録](records/M8Results.md) | シーン編集の結果。未確認の内容を含む |
| [M9 実施記録](records/M9Results.md) | 素材、スタイル、共通設定の画面の結果。未確認の内容を含む |
| [M10 実施記録](records/M10Results.md) | 説明書と受け入れ試験の結果。未確認の内容を含む |
| [ステートの実施記録](records/StateResults.md) | ステートを使う見本と、Unity での実装の確認の結果。未確認の内容を含む |
