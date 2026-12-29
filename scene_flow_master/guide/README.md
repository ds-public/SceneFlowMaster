# {{title}} 画面の実装の指示書

SceneFlowMaster が出力した、画面の UI デザイン、動き、遷移の仕様です。この `Output/` の中だけを読んで、ランタイムの画面を実装してください。内容を手で書き換えないでください。次の出力で置き換わります。

{{overview}}

## 1. 読み方

| ファイル | 内容 |
| --- | --- |
| `Project.json` | 解像度、最初のスクリーン（`startScreen`）、既定のフォント、フェード、共通の SE、カーソル、入力の割り当て |
| `Flow.json` | どのシーンの、どのきっかけで、どこへ移るかの一覧。スクリーンごとの上書きを反映済み |
| `Scenes/{Screens,Layouts,Dialogs,Toasts}/{ID}.json` | シーンごとの、部品の配置、動作、動き。ファイル名がシーンの ID |
| `Components/{ID}.json` | 再利用する部品 |
| `Styles.json` | 状態ごとの見た目 |
| `Assets.json`、`Assets/` | 使う素材の一覧と、ファイル |
| `Images/` | `Flow.png` は遷移図。ほかはシーンごとの、登場の動きを終えた姿。実装した画面と見比べる |
| `Schema/` | 各 JSON の JSON Schema。`x-` で始まる項目は注釈。機械的に調べるときだけ使う |

次の順に進めると、手戻りが少なくなります。

1. この文書、`Project.json`、`Images/Flow.png`、`Flow.json` で全体をつかむ。
2. 配置、描画、状態の見た目（第 2〜5 章）を、JSON から画面を組み立てる共通の処理として作り、`Images/` の PNG と見比べる。
3. 操作とカーソル（第 6 章）、動作と遷移（第 7、8 章）、動き（第 9 章）を共通の処理として作る。
4. 各シーンの `memo` と、第 10 章の情報を読み、ゲームやツールの処理とつなぐ。

- `memo` は、画面を作った人から実装する人への指示です。JSON の値だけでは伝わらない条件が書かれています。必ず読んでください。
- JSON と PNG が食い違うときは、JSON を正とします。フォントの描画の細かな違いは、合わせなくてかまいません。
- 判断できないことは、推測で決めず、画面を作った人に確認してください。

### 値の書き方

| 種類 | 書き方 |
| --- | --- |
| 座標、大きさ | `[X, Y]`。単位は仮想画面のピクセル。**原点は左下、X は右、Y は上が正** |
| 四辺（`padding`、`border`） | `[左, 下, 右, 上]` |
| 色 | `#AARRGGBB`。先頭がアルファ |
| 時間 | 秒 |
| 角度 | 度。左回りが正 |
| `null` | 指定なし。意味は項目ごとに示す |

既定値のある項目は、すべて書いてあります。書いていない項目は、スタイルの状態ごとの見た目（第 5 章）、動作の `fade`（第 8 章）、`resolution.minSize`（`size` と同じ）だけです。

## 2. 画面の広さ

- `resolution.mode` が `Fixed` なら、`resolution.size` の仮想画面にすべてを描き、縦横比を保って、実際の画面に収まる最大の大きさで表示します。余りは黒とします。
- `Variable` なら、仮想画面の広さは表示する領域と同じです。`size` は最初の広さ、`minSize` は最小の広さです。広さが変わったら、アンカーに従って配置し直します。

## 3. 配置

Unity の RectTransform と同じ計算です。部品の `rect` は、`anchorMin`、`anchorMax`、`pivot`、`sizeDelta`、`rotation`（Z の回転）、`scale` がそのまま対応し、`position` は `anchoredPosition` に対応します。

親の大きさを P とし、X と Y のそれぞれについて計算します。シーンの `elements` の親は仮想画面の全体、トーストではトーストの `rect` の範囲です。

- 大きさ: `size = max(0, P × (anchorMax − anchorMin) + sizeDelta)`
- 親の左下から見たピボットの位置: `P × (anchorMin + (anchorMax − anchorMin) × pivot) + position`
- 部品の左下は、ピボットの位置から `size × pivot` を引いた所です。
- ピボットを中心に、拡大してから回転します。子にも及びます。

重なり:

- 親の上に子を、兄弟は配列の後のものほど手前に描きます。
- `opacity` は親子で掛け合わせます。
- `visible` が `false` の部品は、子も含めて表示せず、操作も受け付けません。最初の状態であり、ランタイムが切り替えることがあります。
- `enabled` が `false` の部品は、子も含めて無効です。

自動の整列（`Panel` の `arrange` が `None` 以外）:

- 子の大きさは `sizeDelta`、位置は整列の結果で決め、子の `position` とアンカーは使いません。`visible` が `false` の子は詰めます。
- `Horizontal` は左から右、`Vertical` は上から下、`Grid` は `columns` 個ごとに折り返します。間は `spacing` です。
- 列の幅は、その列で最も広い子、行の高さは、その行で最も高い子に合わせます。
- 並べた全体を、`padding` の内側に `childAlign` で寄せます。大きさの違う子も、行、列、マスの中で同じ向きに寄せます。
- `childAlign` は `TopLeft`、`TopCenter`、`TopRight`、`MiddleLeft`、`MiddleCenter`、`MiddleRight`、`BottomLeft`、`BottomCenter`、`BottomRight` です。

## 4. シーンと部品

### 4.1 シーンの種類

| `type` | 内容 | 重なる順 | 背後の操作 |
| --- | --- | --- | --- |
| `RuntimeScreen` | 単独で表示する画面。同時に 1 つ | 1（最も奥） | - |
| `RuntimeLayout` | スクリーンに重ねる画面。複数のスクリーンで共有する。`order` の小さい順、同じなら開いた順に重ねる | 2 | できる |
| `RuntimeDialog` | モーダルダイアログ。開いた順に重ねる | 3 | できない |
| `RuntimeToast` | 一定の時間で消える通知。操作を受け付けない | 4 | できる |

その手前に単色のフェード、さらに手前にカーソルを描きます。同じレイアウトとダイアログは、同時に 1 つだけ表示します。表示中のものを開く動作は、何もしません。

**スクリーン**

- `background` は背景の色です。
- `layouts` は、このスクリーンで使うレイアウトです。`initial` が `true` のものは、スクリーンと同時に表示します。
- `layouts[].overrides` は、レイアウトの動作の置き換えです。キーはレイアウトの中のきっかけの `id`、値は置き換える動作の並びです。そのスクリーンを表示している間だけ、元の `actions` の全体の代わりに使います。
- `bgm` は第 9.3 節に示します。

**レイアウト**

- 同じ `group` のレイアウトは、1 つだけを表示します。別のものを開くと、表示中のものの退場の動きが終わってから、新しいものの登場の動きを始めます。
- `focusable` が `false` なら、カーソルの移動の範囲に含めません。

**ダイアログ**

- 最も手前のものだけが、操作を受け付けます。背後の全体を `backdrop` の色で覆います。
- `results` は、閉じるときに付ける結果の一覧です。`cancelResult` があれば、キャンセルの入力でその結果を付けて閉じます。`closeOnBackdrop` が `true` なら、部品のない所を押したときも、同じように閉じます。`cancelResult` が `null` なら、どちらでも閉じません。

**トースト**

- 登場の動き、`duration` 秒の表示、退場の動きの順に進み、消えます。スクリーンが切り替わっても表示を続けます。
- 表示中に次のものを出すときは、`Project.json` の `toast.overlap` に従います。`Queue` は前のものが消えてから出し、`Replace` は前のものを今の姿から退場させてから出し（待っているものは新しいものに替える）、`Stack` は前のものを `toast.direction`（`Up`、`Down`、`Left`、`Right`）へ、新しいものの大きさと `toast.spacing` の分だけずらして並べます。

### 4.2 部品

どの部品にもある項目は、`id`、`type`、`name`（表示名）、`memo`、`visible`、`enabled`、`opacity`、`rect`、`style`、`styleOverrides`、`data`（第 10 章）、`tweens`（第 9 章）です。操作のある部品には、`interactions`（第 7 章）、`navigation` と `focusable`（第 6 章）もあります。

| 種類 | 内容と項目 | 起きる操作 |
| --- | --- | --- |
| `Panel` | 土台。`children` を持つ | なし |
| `Label` | 文字。`text` | なし |
| `Image` | 画像。`image`、`tint`（掛ける色）、`fit` | なし |
| `Placeholder` | ランタイムが別のものを表示する場所。`content` は `Sprite`、`Video`、`Model3D`、`Other`。表示するものは `memo` に従う。PNG の枠と文は目印なので、実装しない | なし |
| `Button` | ボタン。`longPress` は `LongPress` になるまでの秒数 | `Click`、`LongPress` |
| `TabButton` | タブ。同じ `group` で 1 つだけが選ばれる。`selected` は最初の選択。`layout` があれば、選んだときにそのレイアウトを開く | `Selected` |
| `CheckBox` | オンとオフ。`checked` | `ValueChanged` |
| `RadioButton` | 同じ `group` から 1 つを選ぶ。`value` は選んだときの値、`selected` は最初の選択 | `ValueChanged` |
| `Slider` | `min`〜`max` の数値。`step` ずつ動く（0 なら連続）。`value`、`direction`（`Horizontal`、`Vertical`）、`handleSize` | `ValueChanged` |
| `ProgressBar` | 割合の表示。`min`、`max`、`value`、`direction` | なし |
| `TextInput` | 文字の入力。`inputType` は `Text`、`Integer`、`Number`、`Password`。`maxLength`（0 は制限なし）、`multiline`、`hint`、`value` | `ValueChanged`、`Submit` |
| `DropDown` | 一覧から 1 つを選ぶ。`options` の `id` と `text`、`selected`、`visibleRows`（一度に見せる行の数） | `ValueChanged` |
| `ScrollArea` | 広い内容の一部を見せる。`children` は `contentSize` の広さを親として配置し、部品の範囲で切り抜く。初めは内容の左上を見せる。`horizontal`、`vertical` は動かせる向き、`showScrollBar` | なし |
| `ListView` | 同じ形の項目を並べる。第 10 章 | `ItemFocused`、`ItemSubmit` |
| `Component` | 再利用する部品を置いたもの。`component` は `Components/` の ID。その `root` を、置いた部品の範囲の全体に広げて表示する。`root` の `rect` は、`pivot` のほかを使わない | 部品が `events` で公開した操作 |

タブとラジオボタンの `group` の範囲は、シーンの中です。

**再利用する部品（`Components/`）**

- `properties` は、置いた側から変えられる項目です。置いた側の `overrides` のキーがこの名前で、`element` の部品の `path` の値を、`format` の `{value}` に当てはめたものに置き換えます。
- `events` は、置いた側が受け取れる操作です。置いた側の `interactions` の `event` がこの名前なら、中の `element` で `event` が起きたときに実行します。
- 置いた部品の状態（無効、マウスを重ねた状態など）は、中のすべての部品に及びます。

### 4.3 文字

| `text` の項目 | 内容 |
| --- | --- |
| `value` | 文。`\n` で改行する |
| `font`、`size` | `null` なら `Project.json` の `font.asset`、`font.size` |
| `align`、`verticalAlign` | `Left`、`Center`、`Right` と `Top`、`Middle`、`Bottom` |
| `wrap` | 部品の幅で折り返すか |
| `overflow` | はみ出したとき。`Visible` はそのまま、`Clip` は切り取り、`Ellipsis` は末尾を … にする |
| `lineSpacing`、`letterSpacing` | 行と文字の間隔に加える量 |
| `padding` | 内側の余白 |

色は、スタイルの `textColor` です。

## 5. 見た目

`Styles.json` の `styles` に、スタイルの ID ごとの見た目があります。`states` が、状態ごとの指定です。部品の `style` で参照し、`styleOverrides` で一部を上書きします。

| 状態 | なるとき（上にあるものほど優先） |
| --- | --- |
| `Disabled` | 無効のとき |
| `Pressed` | 押している間 |
| `Hover` | マウスを重ねている間 |
| `Focused` | コンソール操作のカーソルを、その部品に表示している間 |
| `Selected` | タブ、チェックボックス、ラジオボタンが選ばれているとき |
| `Normal` | 常に |

**見た目の項目ごとに**、今の状態のうち優先するものから順に調べ、指定のあるものを使います。例えば、選ばれたタブにマウスを重ね、`Hover` に `textColor` だけがあれば、文字の色は `Hover`、背景は `Selected` の指定になります。各状態では、`styleOverrides` を `styles` より優先します。どの状態にも指定がなければ、次の既定を使います。

| 項目 | 既定 | 内容 |
| --- | --- | --- |
| `background` | `#00000000` | 背景の色 |
| `image`、`tint` | `null`、`#FFFFFFFF` | 背景の画像と、掛ける色。素材に `border` があれば 9 スライス、なければ引き伸ばす |
| `textColor` | `#FFFFFFFF` | 文字の色 |
| `fillColor`、`fillImage` | `#FFFFFFFF`、`null` | `Slider` と `ProgressBar` の満ちた部分など |
| `markImage` | `null` | チェックの印、つまみ、プルダウンの矢印 |
| `borderColor`、`borderWidth` | `#00000000`、0 | 内側に描く枠 |
| `cornerRadius` | 0 | 角の丸み |
| `scale`、`opacity` | 1、1 | ピボットを中心とする倍率と、不透明度。部品と子の全体に掛ける |

`stateDuration` が 0 より大きければ、状態が変わるときに、色、倍率、不透明度をその秒数で一定の速さで変えます。

部品の中は、背景の色、背景の画像、部品ごとの内容、文、枠の順に重ねます。画像の指定がない所は、次のように描きます。

| 部品 | 描き方 |
| --- | --- |
| `CheckBox`、`RadioButton` | 左端に、短いほうの辺の長さの四角か丸を `fillColor` で描き、選ばれていれば中を塗る。文は、その右に 4 空けて置く |
| `Slider` | 溝は短いほうの辺の 3 分の 1 の太さ、つまみは `handleSize`（`null` なら、短いほうの辺の正方形） |
| `Slider`、`ProgressBar` | 横は左から、縦は下から満ちる。`background` の指定がなければ、残りを `fillColor` の 3 割の濃さで描く |
| `TextInput` | 左右に 4 空けて文を置く。値がなければ `hint` を半分の濃さで、`Password` は ● で示す |
| `DropDown` | 右端に、下向きの三角を `textColor` で描く。開いた一覧は、部品の下（入らなければ上）に、部品と同じ大きさの行を並べる |
| `ScrollArea`、`ListView` | 内容がはみ出す向きに、太さ 4 の棒を、`fillColor` で右と下の端に描く |

**画像**（`Image` の `fit`）: `Stretch` は引き伸ばす、`Contain` は縦横比を保って収める、`Cover` は縦横比を保って覆い、はみ出しを切る、`Slice` は 9 スライス、`Tile` は左上から元の大きさで繰り返す。

**素材**（`Assets.json`）: `assets` のキーが素材の ID です。`kind` は `Image`、`Bgm`、`Se`、`Font` です。`path` は `Output/` からの相対パスです。`provisional` が `true` のものは仮の素材で、後で差し替えます。差し替えやすいように、ID で参照してください。`border` は 9 スライスの四辺、`filter` は拡大の方法（`Nearest` は点のまま、`Linear` は滑らか）です。フォントの `render` が `Bitmap` なら、滑らかにせず、`baseSize` の整数倍の大きさだけを使います。`Smooth` は通常の描画です。`license` の文書は、フォントと一緒に配布してください。

## 6. 操作

### 6.1 2 つの系統

| 内容 | ポインター操作（マウス、タッチ） | コンソール操作（キーボード、ゲームパッド） |
| --- | --- | --- |
| 選ぶ、決める | 押して、同じ部品の上で離す | 方向の入力でカーソルを動かし、`Submit` で決める |
| 戻る | 戻るための部品を押す | `Cancel` |
| `Slider` | つまみをドラッグするか、溝を押す | 向きに合う方向の入力で `step` ずつ（0 なら範囲の 10 分の 1 ずつ） |
| `ListView` | ドラッグかホイールで動かし、項目を押す | 項目を 1 つずつ移る。見えない項目に移ると、自動で動かす |
| `ScrollArea` | ドラッグかホイール | 中の部品にカーソルが移ると、見えるように動かす |
| `TabButton` | 押す | カーソルを合わせて決めるか、`TabPrevious` と `TabNext`。両端で止まる |
| `TextInput` | 押して入力を始める | `Submit` で始め、もう一度 `Submit` で決定、`Cancel` で終える |
| `DropDown` | 押して開き、選ぶ | `Submit` で開き、上下で選び、`Submit` で決める。`Cancel` でやめる |

- 最後に使われた系統を有効とします。マウスは、動かすか、押したときに使われたとみなします。始めはマウスです。
- 押した点から 4 を超えて動かすとドラッグとし、押した部品の操作を取り消します。
- `background` か `image` のある `Panel` と `ScrollArea` は、後ろの部品へのポインター操作を止めます。`Label`、`Image`、`Placeholder`、`ProgressBar` は止めません。
- `LongPress` に動作のあるボタンは、離したときに `Click` とします。
- 無効の部品にもカーソルを合わせられますが、決められません。

`inputs` は、論理的な入力の割り当てです。`keys` はキーボード、`buttons` はゲームパッドのボタンの位置です（`South` は下、`East` は右、`West` は左、`North` は上のボタン）。`Submit` は決定、`Cancel` はキャンセル、`Up`、`Down`、`Left`、`Right` は方向、`TabPrevious` と `TabNext` はタブの切り替え、`Menu` はメニューです。ほかの名前は、このプロジェクトの独自の入力です。方向の入力を押し続けると、0.4 秒後から 0.1 秒ごとに繰り返します。文字の入力中は、`Submit` と `Cancel` だけを使い、`Space` は文字とします。

### 6.2 カーソル

カーソルは 2 種類あります。設定は `Project.json` の `cursor` です。

- **ポインター専用**（`cursor.pointer`）: マウスカーソルの置き換え。`image` が `null` なら、OS の指の形。`hotspot` は指す点で、画像の左下が (0, 0)、右上が (1, 1)。
- **コンソール操作用**（`cursor.focus`）: 部品に重ねる画像。`image` が `null` なら、部品の `Focused` の見た目だけで示す。`fit` が `Point` なら、部品の `anchor`（左下が (0, 0)、右上が (1, 1)）に、画像の `pivot` を合わせ、`offset` だけずらす。`Frame` なら、部品を `padding` だけ広げた範囲に、画像を引き伸ばす（`border` があれば 9 スライス）。

| 有効な系統 | 表示 |
| --- | --- |
| コンソール操作 | 対象の部品に、コンソール操作用のカーソル |
| マウスを、反応する部品に重ねている | `cursor.hover` が `Pointer` なら、マウスカーソルをポインター専用に変える。`Focus` なら、重ねた部品にコンソール操作用のカーソルを表示し、マウスカーソルは変えない |
| マウスが、ほかの所にある | 通常のマウスカーソルだけ |
| タッチ | なし |

反応する部品は、操作のある種類で、有効で、動作のあるものです。`Slider` のように部品そのものが動く種類は、動作がなくても含みます。

コンソール操作の位置は、ポインター操作の間も持ち続けます。反応する部品にマウスを重ねるか、押すと、その部品に移します。離れても残します。`focusable` が `false` の部品には移しません。

**ポインター操作からの切り替え**: 方向か `Submit` の最初の入力では、今の位置にカーソルを表示するだけで、移動も決定もしません。押し続けても、一度離すまでは繰り返しません。次の入力から、移動と決定をします。`Cancel` など、位置を使わない入力は、切り替えると同時に実行します。

### 6.3 カーソルの移動

- 範囲は、最も手前のダイアログの中です。ダイアログがなければ、スクリーンと、`focusable` が `true` のレイアウトの全体です。
- 部品の `navigation` の `up`、`down`、`left`、`right` に従います。`Auto` は次の計算、`None` は移動しない、部品の ID はその部品、`{ "scene", "element" }` は別のシーンの部品です。指定した先が、表示されていないか、無効か、範囲の外なら、`Auto` とします。
- リストと、開いたプルダウンの中の移動を先に行い、端に達したら外の部品へ移ります。外からリストに入ると、前にいた項目か、最初の項目に置きます。再利用する部品の中も、先に移動します。

シーンの表示を始めるときの位置は、`focus.remember` が `true` で前の位置があればその位置、なければ `focus.initial`、それもなければ最も上（同じ高さなら左）の部品です。`OpenLayout` で開いたレイアウトには、`focus.initial` があるか、今の位置がないときだけ移します。閉じたら、開く前の位置に戻します。

`Auto` の計算。回転と拡大の後の外接矩形を使います。右への移動の例で、ほかの方向は、軸と向きを読み替えます。

1. 中心の X が、今の部品の中心より大きい部品を候補とする。
2. `g = max(0, 候補の左 − 今の右)`、`s = max(0, 候補の下 − 今の上, 今の下 − 候補の上)` を求める。
3. `g + s × 3` が最も小さいものを選ぶ。同じなら中心の Y の差が小さいもの、さらに同じなら階層で先のもの。
4. 候補がなく、そのシーンの `focus.wrap` が `true` なら、`s` が最も小さい部品のうち、中心の X が最も小さいもの。
5. それもなければ、移動しない。

## 7. きっかけと動作

### 7.1 きっかけ

部品の `interactions` と、シーンの `triggers` にあります。`event` が起きたら、`actions` を順に実行します。

| `event` | 起きるとき |
| --- | --- |
| 第 4.2 節の操作 | 部品が操作されたとき |
| `Focused` | 部品に、コンソール操作の位置が移ってきたとき。マウスを重ねて移ったときも含む。シーンを開いて最初の位置に置いたときは含まない |
| `Shown` | シーンの登場の動きが終わったとき |
| `Timer` | 登場の動きが終わってから `seconds` 秒が過ぎたとき。`repeat` が `true` なら繰り返す。手前にダイアログがある間は止め、シーンを閉じると取り消す |
| `Input` | 論理的な入力 `input` があり、部品が使わなかったとき |
| `RuntimeEvent` | 読み込みの完了など、`name` の出来事をプログラムが知らせたとき。表示中のすべてのシーンに、手前から順に知らせる |

`Input` は、最も手前のダイアログ、レイアウト（手前から）、スクリーンの順に調べ、最初に見つかったものだけを実行します。ダイアログがあれば、その背後は調べません。`Cancel` では、`Input` のきっかけを `cancelResult` より先に調べます。

### 7.2 動作

| `action` | 内容 | 次の動作の前に待つもの |
| --- | --- | --- |
| `GoToScreen` | `screen` へ移る。`history` は第 7.3 節 | 並びの最後 |
| `GoBack` | 前のスクリーンに戻る | 並びの最後 |
| `OpenLayout`、`CloseLayout` | `layout` を表示する、閉じる。`CloseLayout` の `null` は、自分のレイアウト | 登場、退場の動き |
| `OpenDialog` | `dialog` を開く。閉じた後に、`results` のうち、付いた結果をキーとする並びを実行する。なければ何もしない | ダイアログの終了と、結果の並び |
| `CloseDialog` | 自分のダイアログを、`result` を付けて閉じる | 並びの最後 |
| `CloseAllDialogs` | すべてのダイアログを閉じ、スクリーンに戻る | 並びの最後 |
| `ShowToast` | `toast` を出す。`text` は、部品の ID ごとに置き換える文 | なし |
| `PlaySe` | `asset` を `volume` で鳴らす | なし |
| `Branch` | `cases` のうち、プログラムが条件で選んだ 1 つの `actions` を実行する。条件は `name` と `memo` に書いてある | 選んだ並び |
| `RuntimeCall` | 保存や購入など、`name` の処理をプログラムが行う。内容は `memo` | `wait` が `true` なら、処理の完了 |
| `Quit` | アプリケーションを終える | 並びの最後 |

- 動作の実行中は、UI の操作を受け付けません。開いたダイアログの操作は受け付けます。`ShowToast` と `PlaySe` だけの並びでは止めません。
- 実行中に起きた `Timer` と `RuntimeEvent` は、終わった後で、起きた順に実行します。シーンが閉じていれば捨てます。
- `CloseAllDialogs` で閉じたときと、ダイアログから `GoToScreen` か `GoBack` で移ったときは、開いた側の続きの動作を実行しません。

### 7.3 履歴

| `history` | 動作 |
| --- | --- |
| `Push` | 今のスクリーンを履歴に加えて移る |
| `Replace` | 加えずに移る |
| `Clear` | 履歴をすべて消して移る |

`GoBack` は、履歴の最後のスクリーンを取り出して移り、表示していたレイアウトとカーソルの位置を復元します。ダイアログは復元しません。履歴がなければ、何もしません。入力欄の値などを復元するかは、プログラムの側で決めます。

### 7.4 Flow.json

- `transitions` に、遷移が 1 つずつ並びます。`action` は動作の種類です。
- `screen` は、そのとき表示しているスクリーンです。共有するレイアウトとダイアログの遷移は、使うスクリーンごとに並びます。
- `scene`、`element`、`trigger`、`event` は、きっかけの場所です。シーンのきっかけでは、`element` が `null` です。`trigger` が `null` のものは、動作として書かない遷移（タブの `layout`、ダイアログの `cancelResult`）です。
- `conditions` は、そこに達するまでの、分岐の行き先（`Branch`）と、ダイアログの結果（`DialogResult`）です。外側から順に並びます。
- `target` は移る先です。`GoBack` のように決まらないものは `null` です。
- `overridden` が `true` なら、`screen` の `layouts[].overrides` で置き換えた動作です。

## 8. スクリーンの切り替え

1. UI の操作を止める。
2. 今のスクリーン、レイアウト、ダイアログの退場の動きを同時に始め、すべての終わりを待つ。
3. `fade.color` でフェードアウトする（`fade.out` 秒）。
4. スクリーンを切り替え、BGM を変える。`fade.hold` 秒と、読み込みの終わりの、遅いほうを待つ。
5. フェードインする（`fade.in` 秒）。
6. 新しいスクリーンと、最初から表示するレイアウトの登場の動きを同時に始め、すべての終わりを待つ。
7. UI の操作を受け付け、`Shown` を起こす。

- `fade.enabled` が `false` なら、3 と 5 を省きます。
- `fade.overlapTween` が `true` なら、2 と 3、5 と 6 を、それぞれ同時に始めます。
- フェードの間、登場の動きのある部品は、動きを始める前の姿で表示します。
- `GoToScreen` と `GoBack` の `fade` は、書いてある項目だけを、`Project.json` の `fade` から置き換えます。
- 今も次も表示するレイアウトは、閉じずに表示を続け、動かしません。フェードでは一緒に覆います。`overrides` は、次のスクリーンのものに替えます。
- アプリケーションの最初は、フェードをせずに 6 から始めます。

## 9. 動きと音

### 9.1 Tween

`tweens` の `enter` は指定した姿から配置した姿へ、`exit` は配置した姿から指定した姿へ動かします。どの項目も同時に始め、`delay` 秒待ってから、`duration` 秒で動かします。登場の動きで待っている間は、指定した姿で表示します。

| `property` | 値 |
| --- | --- |
| `position` | `offset`。配置した位置からの差 |
| `rotation` | `offset`。配置した角度からの差 |
| `scale` | `value`。配置した拡大率に掛ける倍率 `[X, Y]` |
| `opacity` | `value`。配置した不透明度に掛ける値 |
| `color` | `value`。部品全体に掛ける色。配置した姿は `#FFFFFFFF` |

- シーンの `tweens` は、シーン全体を動かします。部品の動きと同時に進め、親子と同じように重ねます。画面の中央（トーストでは `rect` のピボット）を中心とします。スクリーンの `background` とダイアログの `backdrop` は動かしません。
- ダイアログの `backdrop` の濃さは、そのダイアログの動きの全体の長さで、登場では 0 から、退場では 0 へ、一定の速さで変えます。
- シーンの登場と退場は、シーン全体と、すべての部品の動きが終わったときに終わります。

{{easing}}

### 9.3 BGM と SE

- スクリーンの `bgm.mode` は、切り替えたときの動作です。`Keep` は変えない、`Play` は `asset` を再生する（同じ曲なら続ける。`restart` が `true` なら最初から）、`Stop` は止める。`fade` 秒で、前の曲を消しながら次の曲を始めます。`volume` は音量です。
- BGM は繰り返します。ファイルにループの範囲（WAV は `smpl`、Ogg は `LOOPSTART` と `LOOPLENGTH`）があれば従います。
- `Project.json` の `se` は、共通の SE です。`focus` はカーソルの移動（マウスを重ねて位置が移ったときも）、`submit` は決定、`cancel` はキャンセル、`disabled` は無効の部品を押したときです。シーンを開いて最初の位置に置いたときは鳴らしません。動作か、その分岐の中に `PlaySe` があれば、共通の `submit` は鳴らしません。

## 10. プログラムとつなぐ情報

部品の `data` は、プログラムが表示する情報です。JSON の値は見本なので、実際の値に置き換えてください。

| 項目 | 内容 |
| --- | --- |
| `key` | どの情報かを表す名前 |
| `valueType` | `Text`、`Integer`、`Number`、`Boolean`、`Image`、`List` |
| `sample` | 見本の値。`Image` では素材の ID。あれば、PNG では部品の値の代わりに表示している |
| `format` | 表示の書式。`{value}` に値を入れる |
| `memo` | 更新する時期や、条件 |

**リスト**（`ListView`）: `itemComponent` をひな形として、項目の数だけ並べます。`direction` が `Vertical` なら縦に動かし、`columns` 列ごとに折り返します。`Horizontal` なら横に動かし、`columns` 行ごとに折り返します。`spacing` は間、`padding` は内側の余白です。項目の大きさは、ひな形の `root` の `sizeDelta` です。`sampleItems` は見本で、`values` のキーはひな形の `properties` の名前、`state` は `Normal`、`Selected`、`Disabled` です。`Disabled` の項目は、カーソルを合わせられますが、決められません。どの項目を `Disabled` にするかは `memo` に従います。

{{points}}
