# AI 向けの制作手順

AI が、CLI で画面の下書きを作り、指示書を出力するまでの手順。コマンドと操作の詳細は [CLI 仕様](04-CliSpecification.md)、項目は [データ形式](03-DataFormat.md) に示す。

## 1. 守ること

- 制作プロジェクトの JSON を、直接書き換えない。すべて `sfm.bat` で変える。検証、履歴、GUI との排他が働く。
- **人間の指示がない限り、ロックを外さない。** `ELEMENT_LOCKED` のエラーは、人間が決めた内容であることを示す。`Unlock`、`undo`、`redo` でロックした内容を変えず、変える必要があれば、理由を添えて人間に頼む。
- `CONFIRMATION_REQUIRED` のエラーに、そのまま `--confirm` を付けない。影響の一覧を読み、依頼された作業に含まれるものだけを承認する。
- 人間が決めた遷移と配置を、依頼なしに変えない。気付いた問題は、直さずに知らせる。
- `Output/` の中を、手で書き換えない。

## 2. 準備

```powershell
.\sfm.bat capabilities
.\sfm.bat info --project D:\Games\MyGame --json
.\sfm.bat list --project D:\Games\MyGame --json
```

- `--json` を付けると、結果を 1 つの JSON で受け取れる。`--project` は、プロジェクトのフォルダの中で実行するときは省ける。
- 続けて何度も変更するときは、`work begin "タイトル画面の下書き"` で始め、`work end` で終える。その間、GUI の操作が止まる。途中で失敗しても、必ず `work end` を実行する。
- `SESSION_LOCKED` か `SESSION_BUSY` のエラーは、人間が GUI を使っていることを示す。少し待ってからやり直し、続くときは人間に知らせる。

新しく作るときは、解像度の種類と広さを、先に人間に確認する。

```powershell
.\sfm.bat create-project D:\Games\MyGame --mode fixed --size 384x216 --name 森のゲーム
```

## 3. 下書きを作る順

1. 素材を `import` で取り込む。仮の素材には、仮の印を付けたままにする。本番の素材だと人間が決めたものだけに `--final` を付ける。
2. 共通のスタイルを `SetStyle` で登録する。色や枠を部品ごとに書くと、後で揃えて直せない。
3. 繰り返し使う形は、プレハブにする。
4. すべてのシーンを `CreateScene` で、空のまま作る。先に作ると、互いの遷移を書いてもエラーにならない。
5. 部品を `AddElement` で加える。
6. 遷移と動作を加える。詳細を人間が決める場合は、分かっている範囲だけを書く。
7. `ArrangeNodes` で、フロー編集のノードを並べる。人間が並べたものがあるときは行わない。シーンが多いときは、先に `SetContainers` で、関わりのあるものをまとめる。人間が作ったコンテナは変えない。

- 1 つの画面を 1 つの `apply` にまとめると、履歴から画面ごとに戻せる。`--message` に、何をしたかを書く。
- 書く前に `--dry-run` で試し、返された照合値と問題を確かめる。
- ダイアログには、必ず `focus.initial` を指定する。取り消せない操作の確認では、安全な側にする。
- 文言とボタンだけの確認は、シーンを作らず、`OpenCommonDialog` で書く。画面ごとに作り込むものだけを、ダイアログのシーンにする。ボタンが 2 つ以上なら `cancelButton` を指定し、取り消せない操作では `initialButton` も安全な側にする。見た目は `SetProject` の `commonDialog` で決め、`render-common-dialog` で確かめる。
- 「もどる」や「やめる」のボタンがあるシーンでは、`cancelElement` にその ID を指定する。同じ動作の `Input` のきっかけは作らない。
- カーソルを合わせずに、特定のキーやボタンで使うボタンには、`input` に論理的な入力を指定する。`Input` のきっかけは作らない。`focusable` を `false` にしたボタンには、必ず指定する。
- `input` か `cancelElement` を使うボタンの近くに、`InputGuide` を置き、`button` にそのボタンの ID を指定する。決定とキャンセルは、`SetProject` の `guideBar.enabled` を `true` にすれば、全画面に共通のガイドで示せる。文は、シーンの `guides` で変える。
- `InputGuide` の大きさは、幅を高さの 1.5 倍にする。長いキーの図柄は横に長く、正方形の枠では小さくなる。ドット絵の画面では、24×16 の整数倍とする。
- キーやボタンの画像を、`Image` や `Label` で作らない。機器を替えても変わらず、割り当てともずれる。
- 結果を返さず、奥の操作を止める画面（演出、オーバーレイの UI）は、`blocksInput` を `true` にしたレイアウトで作る。閉じる手段を必ず用意する。結果で続きの動作が変わるなら、ダイアログにする。
- 同じシーンの中で、表示と操作が何段階も変わる画面（ショップ、編成など）は、ステートで作る。スクリーンを分けるのは、場面が大きく変わるときだけにする。複数のシーンで共有するものと、結果を返すものは、レイアウトかダイアログにする。
  1. 一緒に切り替わる部品を、パネルにまとめて `AddElement` で加える。
  2. `CreateState` で、すべてのステートを先に作る。最初に作ったものが、最初のステートになる。
  3. `SetStateElements` で、ずっと示すものを共通（`state` を省く）に、ほかを各ステートに指定する。指定のない部品は示さない。
  4. 後で戻る遷移は `CallState` と `ReturnState`、戻らない遷移は `GoToState` で書く。`ReturnState` の後の動作は、戻り終わってから進む。
  5. 確認のように、前の画面を背後に残すステートは、`keepCaller` を `true` にする。「はい」「いいえ」などの結果を尋ねる窓は、スクリーンの部品にせず、ダイアログにする。確認のステートの `Shown` で `OpenDialog` を行い、`results` に、結果ごとのステートの遷移を書く。
  6. ステートごとに `focus.initial` を指定する。キャンセルで戻るステートには、`cancelElement` か、`SetTrigger` の `state` で `Input` のきっかけを加える。
  7. `ArrangeStates` で、遷移図を並べる。ステートが多いときは、先に `SetStateContainers` で、関わりのあるものをまとめる。人間が並べたものと、人間が作ったコンテナは変えない。
- 通知は `ShowToast` で書く。見た目と場所は、`SetProject` の `toast` のスロットで決め、`render-toast` で確かめる。
- 同じ要素を並べるときは、静的か動的かを先に決める。数が少なく、要素ごとに遷移先が違うなら、`data` のない `TabView` か、`arrange` を指定した `Panel` に `Button` を置く。データから並べ、遷移先が同じなら、`ListView` か、`data` のある `TabView` を使う。
- 動的に並べるものには `indexKey` を付け、選んだ番号で内容が決まる部品の `data.indexKeys` に、その名前を書く。説明の文だけで伝えない。
- TableMaster のデータを使う画面は、先にテーブルと、選んだものの定義を決め、次に一覧、最後に 1 行の表示を作る。選んだものを渡す向きが、画面の作りを決めるためである。
  1. `SetProject` で、`tables.path` と `selections` を決める。テーブルと列の名前は、`tables` で調べる。
  2. 一覧に、`data.from`、`bind`、`selection` を書く。買えない品などの条件は、`memo` ではなく `itemEnabledWhen` に書く。結果は `rows` で確かめる。
  3. 説明や確認の文は、`data.from.key` に選んだものを書いて示す。ステートごとに替わる文は、ステートの ID をキーとするテーブルに置き、`key` に `{ "state": シーン }` を書く。
  4. 今ある部品の `data` を替えるときは、使わなくなる `key`、`valueType`、`sample` などに `null` を書く。
  5. `simulate` の `Expect` の `selections` と `texts` で、選んだものと文を確かめる。
  6. 購入などの処理は、`RuntimeCall` の `arguments` に渡す値を、`results` に返しうる結果と続きの動作を書く。直後に `Branch` を置かない。`memo` には、処理の中で行うことだけを書く。操作できる部品のないステートで呼ぶときは、`Failed` にも、前のステートに戻る動作を書く。書かないと、失敗の後に進めなくなる。
  7. `SetTestData` で、ふつうの状況、選べないものがある状況、一覧が空の状況、長い文の状況を作り、`SetProject` の `testData` で既定を選ぶ。`render` と `simulate` の `--test-data` で、それぞれを確かめる。
- リストには、項目の数が変わるときの大きさ `sizeMode` と、端での動き `edge` を選ぶ。`Grow` と `Shrink` では、`pivot` を、並べ始める端（縦なら上）に合わせる。中央のままだと、項目が少ないときに中央へ寄る。
- 解像度可変の画面で、縦のリストの幅が変わるときは、`fitItems` を `true` にし、項目のプレハブの中を、左右のアンカーで伸び縮みするように配置する。
- `memo` に、JSON の値や PNG と食い違う見た目を書かない。形式で表せないことは、人間に相談する。
- 値を変える部品には、`data` か `interactions` を付ける。どちらもないと、プログラムが値を受け取る箇所が伝わらない。
- 指示書を読んだ AI に伝える必要がある条件は、部品やシーンの `memo` に書く。表示する値は `data` に書く。
- ツールは、位置と大きさをグリッドに揃えない。「8×8 のグリッドに揃えて」のように頼まれたら、部品の端が、その倍数の位置に来るように、位置と大きさの値を自分で決める。
- 座標は Y の上を正とする。解像度可変では、端に付く部品のアンカーを、その端に合わせる。

すべての種類の書き方の例は、`ai_temporary/tools/make_samples.py` と、それが作る `Samples/` にある。ステートの例は、`ForestShop` の `Shop`（`make_samples.py` の `shop_parts` と `shop_states`）にある。テーブルから読む表示、処理の引数と結果、確認用データの例も、同じ所（`SELECTIONS` と `TESTS`）にある。

## 4. 確かめる

| 確かめること | コマンド |
| --- | --- |
| エラーと警告 | `validate`。意図した警告は、理由を書いて `suppressedWarnings` で抑制する |
| 見た目 | `render シーン --output FILE`。重なりを調べるときは `--guides`、状態を調べるときは `--focus` と `--state` |
| 入力ガイドの図柄 | `render --mode KeyboardConsole`、`--mode GamepadConsole --gamepad Switch` など |
| 広さを変えたときの配置 | `render --size WxH`。最小の広さと、広い場合の両方を調べる |
| 部品の位置 | `rects シーン` |
| 遷移の抜け | `flow`、`render-flow --output FILE` |
| ステートごとの見た目と遷移 | `render シーン --scene-state ステート`、`flow --states シーン`、`render-flow --states シーン --output FILE` |
| 操作の流れ | `simulate`。`Expect` で、着いた画面を確かめる |

PNG は、作った後に必ず目で見る。文の切れ、重なり、余白の偏りは、検証だけでは分からない。

## 5. 指示書を出力する

```powershell
.\sfm.bat deploy --verify --project D:\Games\MyGame
```

- エラーが残っていると、出力しない。
- `CONFIRMATION_REQUIRED` のときは、`Output/` に、ツールが出力していないファイルか、手で変えたファイルがある。内容を確かめ、消してよいかを人間に確認する。
- 制作データを変えたら、出力し直す。`info` の `output.upToDate` が `false` なら、指示書は古い。

## 6. 報告する

- 作った画面の PNG の場所、遷移図、残った警告と、その理由を示す。
- 推測で決めたこと（色、文、間隔、遷移）を挙げ、人間が決める箇所を分けて伝える。
