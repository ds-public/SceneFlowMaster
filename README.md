# SceneFlowMaster

ゲームやツールの画面仕様を作るツールです。画面の UI デザインと、画面から画面への遷移を編集し、AI にランタイムの画面を実装させるための指示書を出力します。

![フロー編集の画面](Manual/images/flow.png)

- 指示は文章ではなく、配置、動き、遷移の JSON と、画面ごとの PNG で伝えます。特定のエンジンには依存しません。
- AI がコマンドで下書きを作り、人間が画面で仕上げられます。画面でできる編集は、すべてコマンドでもできます。
- 解像度固定のゲームと、解像度可変のツールの両方に使えます。マウス、タッチ、キーボード、ゲームパッドの操作を定義できます。

実際に動く画面のプログラムは作りません。指示書を読む AI か人間が、使うエンジンに合わせて実装します。指示書を使った実装は、Unity 6000.7.1f1 で確かめました。Godot と Unreal Engine では、まだ確かめていません。

使い方は、`Manual/index.html` をブラウザで開いて読めます。導入した後は、画面の「ヘルプ」からも開けます。

## 導入

必要なものは、Windows 11、Python 3.15 以上、インターネット接続です。

1. [Python](https://www.python.org/) を導入し、PATH に登録します。
2. このフォルダの `setup.bat` をダブルクリックします。このフォルダの中だけに、必要なライブラリを導入します。
3. `sfm-gui.bat` をダブルクリックし、見本の `Samples\ForestShop\ForestShop.sfm.json` を開きます。

Python を更新した場合と、フォルダを別の場所へ移した場合は、`setup.bat` をもう一度実行してください。

## AI に下書きを作ってもらう

コマンドを実行できる AI に、このフォルダを開いてもらい、次のように頼みます。ツール自体に AI は入っていません。

> 「（プロジェクトの場所）」に、タイトル、設定、お店の画面の下書きを作ってください。解像度は 384×216 で固定、位置と大きさは 8×8 のグリッドに揃えてください。使い方は AGENTS.md と documents/08-AiGuide.md で調べてください。

人間が決めた画面は、ロックすると AI が変えられなくなります。

## 指示書を出力する

画面の「ファイル」の「指示書を出力」か、次のコマンドで出力します。プロジェクトの `Output` フォルダにできます。

```powershell
.\sfm.bat deploy --verify --project Samples\ForestShop
```

実装する AI には、`Output/README.md` を最初に読むように伝えてください。出力の例は、[森のお店](Samples/ForestShop/Output/README.md)と[作業ボード](Samples/TaskBoard/Output/README.md)にあります。

## 開発する人へ

仕様は [documents](documents/README.md) にあります。次のコマンドで、開発用のライブラリの導入と試験ができます。

```powershell
.\setup.bat --dev
```

```powershell
.\.venv\Scripts\python.exe -m pytest
```

## ライセンス

このソフトウェアは [MIT ライセンス](LICENSE.txt)（[日本語の参考訳](LICENSE.ja.txt)）で公開しています。

付属のフォントは、それぞれのライセンスに従います。[M PLUS 1](scene_flow_master/fonts/MPLUS1.LICENSE.txt) は SIL Open Font License 1.1、[PixelMplus](scene_flow_master/fonts/PixelMplus.LICENSE.txt) は M+ FONTS LICENSE です。

Copyright (c) 2026 DS-Works
