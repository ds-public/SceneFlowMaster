# データ形式

制作データのフォルダ構成と、JSON の項目を定める。動作は [仕様書](02-Specification.md) に示す。

## 1. フォルダ構成

```text
MyGame/
├─ MyGame.sfm.json            管理ファイル
├─ Scenes/
│  ├─ Screens/{ID}.json
│  ├─ Layouts/{ID}.json
│  └─ Dialogs/{ID}.json
├─ Prefabs/{ID}.json          プレハブ
├─ Styles.json                共通のスタイルと、登録した Tween
├─ Assets.json                素材の一覧
├─ Assets/
│  ├─ Images/
│  ├─ Bgm/
│  ├─ Se/
│  └─ Fonts/
├─ Database/                  TableMaster の出力。場所は tables で決める（第 13 章）
├─ TestData/{ID}.json         確認用データ（第 13.5 節）
├─ FlowView.json              フロー編集のノードの位置、注釈、シーンの一覧の順とグループ
├─ Output/                    指示書
└─ .SceneFlowMaster/          ロック、履歴、自動保存。Git で管理しない
```

- 管理ファイルのあるフォルダを、制作プロジェクトとみなす。フォルダの名前を変えても、直下の `*.sfm.json` が 1 つなら使う。複数あれば、フォルダと同じ名前のものを使い、なければエラーとする。
- 遷移は、きっかけになる部品とシーンの JSON だけに書く。フロー編集の線と、指示書の `Flow.json` は、そこから作る。
- 仕様にないファイルは、変更も削除もしない。検証の警告 `UNKNOWN_FILE` で示すのは、直下の JSON、`Scenes/` と `Prefabs/` の中、`Assets/` の登録していないファイルとする。

## 2. 共通の規則

- UTF-8（BOM なし）、LF、タブ、末尾改行とする。
- 先頭に `type` と `formatVersion` を書く。初版の `formatVersion` は 1 とする。種別が違うものと、対応しない版は、エラーとする。
- 既定値と同じ項目は、省略して保存する。以下の表で「必須」としたものは省略できない。
- 知らない項目は、書き間違いを見逃さないよう、形式の誤りとする。

### 2.1 ID

- 半角英数字、`_`、`-` の 1〜64 文字とする。Windows の予約名（`CON`、`NUL` など）は使えない。
- 大文字と小文字は保持する。大文字と小文字だけが違う ID は、同じ範囲に共存できない。
- ファイル名から分かる ID は、JSON の中に書かない。
- UI 部品ときっかけの ID には、`navigation` の値と区別するため、`Auto` と `None` も使えない。
- プレハブが公開する項目と操作の名前、プルダウンの選択肢の `id`、ダイアログの結果の `id` も、同じ書き方とする。

| 対象 | 一意である範囲 |
| --- | --- |
| シーン | プロジェクト。4 種類を通して一意とする |
| プレハブ、スタイル、登録した Tween、素材、論理的な入力 | プロジェクトの、それぞれの種別 |
| UI 部品 | シーン、またはプレハブ |
| きっかけ（`interactions` と `triggers`） | シーン、またはプレハブ |

### 2.2 値の書き方

| 型 | 書き方 |
| --- | --- |
| 座標、大きさ | `[X, Y]` |
| 四辺 | `[左, 下, 右, 上]` |
| 色 | `#AARRGGBB`。大文字とする。入力では、不透明とみなす `#RRGGBB` も許す |
| 時間 | 秒。0 以上、小数点以下 3 桁まで |
| 不透明度、音量 | 0〜1 |
| `name`、`memo` | `name` は 100 文字、`memo` は 4,000 文字まで。日本語を使える。既定は空文字 |

## 3. 管理ファイル

```json
{
	"type": "SceneFlowProject",
	"formatVersion": 1,
	"name": "森のゲーム",
	"memo": "",
	"resolution": { "mode": "Fixed", "size": [384, 216] },
	"startScreen": "Title",
	"font": { "asset": "DefaultFont", "size": 12 },
	"fade": { "enabled": true, "color": "#FF000000", "out": 0.15, "hold": 0, "in": 0.15, "overlapTween": false },
	"se": { "focus": "Cursor", "submit": "Decide", "cancel": "Cancel", "disabled": "Buzzer" },
	"toast": { "slots": { "0": { "name": "上", "minWidth": 208, "maxWidth": 320, "style": "Window", "duration": 1.5 } } },
	"commonDialog": { "minWidth": 256, "maxWidth": 320, "style": "Window", "button": { "style": "Button", "minWidth": 80 } },
	"cursor": {
		"hover": "Focus",
		"pointer": { "image": null, "hotspot": [0, 1] },
		"stick": { "image": null, "speed": 1, "slow": 0.6, "scroll": 1 },
		"focus": { "image": "HandCursor", "fit": "Point", "anchor": [0, 0.5], "pivot": [1, 0.5], "offset": [-2, 0] }
	},
	"inputs": {
		"Submit": { "name": "決定", "keys": ["Enter", "Space"], "buttons": ["South"] },
		"Cancel": { "name": "キャンセル", "keys": ["Escape"], "buttons": ["East"] }
	},
	"tables": { "path": "Database" }
}
```

選んだものの定義 `selections` は、[第 13.1 節](#131-管理ファイル) に示す。

| 項目 | 型 | 既定 | 内容 |
| --- | --- | --- | --- |
| `resolution.mode` | `Fixed`、`Variable` | 必須 | 固定か可変か |
| `resolution.size` | 大きさ | 必須 | 仮想解像度、または初期解像度。各辺 1〜8192 の整数 |
| `resolution.minSize` | 大きさ | `size` と同じ | 最小の広さ。`Variable` だけで使える |
| `startScreen` | Screen の ID | `null` | 開始スクリーン |
| `font` | - | 必須 | 既定のフォントと大きさ |
| `fade` | - | 上の例の値 | スクリーンの切り替えの、既定のフェード |
| `se` | 素材の ID | すべて `null` | 共通の SE |
| `toast` | - | スロット 0 だけを使う | トースト。[第 3.1 節](#31-トースト) |
| `commonDialog` | - | 下の節の値 | 汎用ダイアログ。[第 3.2 節](#32-汎用ダイアログ) |
| `cursor.hover` | `Pointer`、`Focus` | `Pointer` | マウスを重ねたときに使うカーソル |
| `cursor.pointer.image` | 画像の ID | `null` | ポインター専用のカーソル。`null` なら、OS の、指の形のカーソル |
| `cursor.pointer.hotspot` | 座標 | `[0, 1]` | 指す点。画像の左下を (0, 0)、右上を (1, 1) とする |
| `cursor.stick.image` | 画像の ID | `null` | ソフトウェアポインター。`null` なら、矢印の形。指す点は、`cursor.pointer.hotspot` を使う |
| `cursor.stick.speed` | 0.1〜10 | 1 | ソフトウェアポインターが、最大で 1 秒に動く量。仮想画面の高さに対する割合 |
| `cursor.stick.slow` | 0.1〜1 | 0.6 | 反応する部品に重ねている間に、速さに掛ける値 |
| `cursor.stick.scroll` | 0.1〜10 | 1 | 右スティックで、最大で 1 秒に動かす量。仮想画面の高さに対する割合 |
| `cursor.focus.image` | 画像の ID | `null` | コンソール操作用のカーソル。`null` なら、部品の `Focused` の見た目だけで示す |
| `cursor.focus.fit` | `Point`、`Frame` | `Point` | 部品の決まった位置に置くか、部品を囲む枠にするか |
| `cursor.focus.anchor`、`pivot`、`offset` | 座標 | 上の例の値 | `Point` での、部品の基準点、画像の中心点、ずらす量 |
| `cursor.focus.padding` | 四辺 | `[0, 0, 0, 0]` | `Frame` での、部品の外側への広がり |
| `gamepad.swapOnSwitch` | `true`、`false` | `true` | ゲームパッドの種類が Switch の間、`Submit` と `Cancel` のボタンを入れ替えるか |
| `guideBar` | - | 示さない | 共通のガイド。[第 3.3 節](#33-共通のガイド) |
| `inputs` | - | [仕様書 第 5.5 節](02-Specification.md#55-入力の割り当て) | 論理的な入力の ID をキーとする割り当て |
| `tables` | - | `null` | TableMaster のデータを使うときの設定。指示書には含めない |
| `tables.path` | 文字列 | 必須 | TableMaster の出力フォルダ。プロジェクトからの相対パスとし、`/` で区切る。`../` を使える。絶対パスは書けない |

`buttons` の値は、`South`、`East`、`West`、`North`、`LeftShoulder`、`RightShoulder`、`LeftTrigger`、`RightTrigger`、`Start`、`Select`、`DPadUp`、`DPadDown`、`DPadLeft`、`DPadRight` とする。スティックは割り当てられない。`mouse` は、`Submit` の `["Left"]` と、`Cancel` の `["Right"]` だけがあり、変えられない。

### 3.1 トースト

`toast.slots` の `0`〜`3` に、スロットごとの設定を書く。

| 項目 | 既定 | 内容 |
| --- | --- | --- |
| `enabled` | 0 は `true`、1〜3 は `false` | 使うか |
| `name` | 空文字 | 編集画面に示す名前 |
| `anchor`、`pivot` | 下の表 | 仮想画面の基準点と、トーストの中心点。左下を (0, 0)、右上を (1, 1) とする |
| `position` | 下の表 | 基準点から `pivot` までの距離 |
| `minWidth` | 0 | 最小の横幅 |
| `maxWidth` | `null` | 最大の横幅。`null` なら、仮想画面の横幅 |
| `padding` | `[8, 4, 8, 4]` | 内側の余白。`[左, 下, 右, 上]` |
| `font`、`size` | プロジェクトの設定 | フォントと、文字の大きさ |
| `align` | `Center` | 行の寄せ方。`Left`、`Center`、`Right` |
| `lineSpacing` | 0 | 行の間に加える量。書かれた改行にも、自動の折り返しにも使う |
| `style` | `null` | 背景、枠、文字の色などに使うスタイル。`Normal` の見た目だけを使う。`null` なら、`#E0202020` の地に白い文字とする |
| `tweens` | 出現と消失とも、不透明度 0、0.15 秒 | 出現と消失の動き。形はシーンの `tweens` と同じ |
| `duration` | 2 | 表示時間の既定。Tween を含まない |
| `overlap`、`direction`、`spacing` | `Queue`、`Down`、4 | 重なったときの動作、`Stack` でずらす向きと間隔 |

| スロット | `anchor` と `pivot` の既定 | `position` の既定 |
| --- | --- | --- |
| 0 | `[0.5, 1]`（上の中央） | `[0, -8]` |
| 1 | `[0.5, 0]`（下の中央） | `[0, 8]` |
| 2 | `[1, 1]`（右上） | `[-8, -8]` |
| 3 | `[1, 0]`（右下） | `[-8, 8]` |

### 3.2 汎用ダイアログ

`commonDialog` に書く。

| 項目 | 既定 | 内容 |
| --- | --- | --- |
| `minWidth`、`maxWidth` | 0、`null` | 横幅の範囲。`null` なら、仮想画面の横幅 |
| `maxHeight` | `null` | 縦幅の上限。`null` なら、仮想画面の縦幅 |
| `padding` | `[16, 16, 16, 16]` | 外周の余白。`[左, 下, 右, 上]` |
| `titleSpacing` | 8 | タイトルとメッセージの間 |
| `buttonsSpacing` | 16 | メッセージとボタンの間 |
| `style` | `null` | 地に使うスタイル。`Normal` の見た目だけを使う。`null` なら、`#F0202020` の地とする |
| `tweens` | 出現と消失とも、不透明度 0、0.15 秒 | 出現と消失の動き |
| `title`、`message` | - | それぞれ、`font`、`size`（プロジェクトの設定）、`color`（`#FFFFFFFF`）、`lineSpacing`（0） |
| `button.style` | `null` | ボタンのスタイル。状態ごとの見た目を使う。`null` なら、枠と文字だけで示す |
| `button.height` | 24 | ボタンの縦幅 |
| `button.minWidth`、`button.maxWidth` | 64、160 | ボタンの横幅の範囲 |
| `button.padding` | `[8, 4, 8, 4]` | ボタンの内側の余白 |
| `button.spacing` | 8 | ボタンの間 |
| `button.font`、`button.size` | プロジェクトの設定 | ラベルのフォントと、文字の大きさ |

### 3.3 共通のガイド

`guideBar` に書く。働きは、[仕様書 第 5.6 節](02-Specification.md#56-入力ガイドアイコン) に従う。

| 項目 | 既定 | 内容 |
| --- | --- | --- |
| `enabled` | `false` | 示すか |
| `anchor`、`pivot`、`position` | `[0, 0]`、`[0, 0]`、`[8, 8]` | 画面の側の基準、ガイドの側の基準、ずらす量。意味は `rect` と同じ |
| `iconSize` | `null` | 図柄を収める枠の幅と高さ。`null` なら文字に合わせる。高さは、滑らかな図柄では行の高さの 1.5 倍、ドット絵では 16 の整数倍（行の高さ ÷ 12 を丸めた数。最小は 1）とし、幅は高さの 1.5 倍とする |
| `gap` | 4 | 図柄と文の間 |
| `spacing` | 12 | 隣の操作との間 |
| `padding` | すべて 0 | 土台の内側の余白 |
| `font`、`size` | `null` | 文のフォントと大きさ。`null` なら既定のもの |
| `style` | `null` | 土台の背景と、文字の色 |

大きさは内容から決まる。

## 4. シーン

### 4.1 共通の項目

| 項目 | 既定 | 内容 |
| --- | --- | --- |
| `type` | 必須 | `Screen`、`Layout`、`Dialog` |
| `name`、`memo` | 空文字 | 名前と説明 |
| `locked` | `false` | ロック |
| `tweens` | なし | シーン全体の Tween。[第 7 章](#7-tween) |
| `triggers` | `[]` | シーンのきっかけ。[第 6 章](#6-きっかけと動作) |
| `focus.initial` | `null` | 最初にカーソルを置く部品 |
| `focus.wrap` | `true` | 端で反対側に移るか |
| `focus.remember` | `true`。ダイアログは `false` | 前の位置を復元するか |
| `cancelElement` | `null` | キャンセルの入力で使うボタン。[仕様書 第 5.2 節](02-Specification.md#52-キャンセルの入力) |
| `guides` | `null` | 共通のガイドの内容。`{ "source", "input", "text" }` の配列。`source`（`Input`）と `input`（`Submit`）は `InputGuide` と同じ。`text`（`null`）は横に示す文で、`null` なら入力の名前。全体が `null` なら自動、`[]` なら示さない |
| `stateMachine` | `null` | ステート。[第 4.4 節](#44-ステート) |
| `elements` | `[]` | UI 部品。親はシーンの範囲とする |
| `suppressedWarnings` | `[]` | 抑制する警告。`{ "code", "element", "reason" }` の配列。`element` は省略でき、`reason` は必須とする |

Screen、Layout、Dialog の範囲は、仮想画面の全体とする。

### 4.2 種類ごとの項目

| 種類 | 項目 | 既定 | 内容 |
| --- | --- | --- | --- |
| Screen | `background` | `#FF000000` | 背景の色 |
| Screen | `bgm` | `{ "mode": "Keep" }` | `mode`、`asset`、`restart`（`false`）、`fade`（0）、`volume`（1） |
| Screen | `layouts` | `[]` | `{ "layout", "initial", "overrides" }` の配列。`initial` の既定は `false` |
| Layout | `order` | 0 | 重なる順。整数 |
| Layout | `group` | `null` | 1 つだけを表示するグループの名前 |
| Layout | `focusable` | `true` | カーソルの移動の範囲に含めるか |
| Layout | `blocksInput` | `false` | 表示中、奥のシーンへの入力を止めるか |
| Dialog | `backdrop` | `#80000000` | 背後を覆う色 |
| Dialog | `results` | `[]` | `{ "id", "name" }` の配列。`name` は「はい」などの名前 |
| Dialog | `cancelResult` | `null` | キャンセルの入力で閉じるときの結果 |
| Dialog | `closeOnBackdrop` | `false` | 外側を押したときも、`cancelResult` で閉じるか |

`overrides` は、レイアウトのきっかけの ID をキー、置き換える `actions` を値とする。

### 4.3 例

```json
{
	"type": "Screen",
	"formatVersion": 1,
	"name": "タイトル",
	"background": "#FF102030",
	"bgm": { "mode": "Play", "asset": "TitleTheme", "fade": 0.5 },
	"focus": { "initial": "Start" },
	"layouts": [
		{
			"layout": "Footer",
			"initial": true,
			"overrides": { "Back_Click": [ { "action": "Quit" } ] }
		}
	],
	"elements": [
		{
			"id": "Start",
			"type": "Button",
			"name": "はじめる",
			"style": "PrimaryButton",
			"rect": { "anchorMin": [0.5, 0], "anchorMax": [0.5, 0], "position": [0, 56], "sizeDelta": [96, 24] },
			"text": { "value": "はじめる" },
			"tweens": {
				"enter": [ { "property": "position", "offset": [0, -40], "delay": 0.1, "duration": 0.15, "ease": "OutCubic" } ],
				"exit": [ { "property": "opacity", "value": 0, "duration": 0.15 } ]
			},
			"interactions": [
				{
					"id": "Start_Click",
					"event": "Click",
					"memo": "セーブデータの有無で分ける",
					"actions": [
						{
							"action": "Branch",
							"cases": [
								{ "name": "セーブデータあり", "actions": [ { "action": "OpenDialog", "dialog": "SelectSave" } ] },
								{ "name": "セーブデータなし", "actions": [ { "action": "GoToScreen", "screen": "Opening" } ] }
							]
						}
					]
				}
			]
		}
	]
}
```

### 4.4 ステート

動作は、仕様書の [第 3.6 節](02-Specification.md#36-ステート) と [第 3.7 節](02-Specification.md#37-ステートの遷移) に示す。

```json
{
	"stateMachine": {
		"initial": "TopMenu",
		"onReturn": "Initial",
		"common": { "Back": "Shown", "Money": "Shown" },
		"states": [
			{
				"id": "ItemList",
				"name": "品の選択",
				"memo": "小カテゴリーのタブと、品の一覧",
				"keepCaller": false,
				"elements": {
					"SmallTabs": { "show": "Shown" },
					"Goods": { "show": "Shown" },
					"Wearer": {
						"show": "Shown",
						"place": { "anchorMin": [1, 0.5], "anchorMax": [1, 0.5], "position": [-200, 0] },
						"tweens": { "enter": [ { "property": "position", "offset": [80, 0] }, { "property": "opacity", "value": 0 } ] }
					}
				},
				"focus": { "initial": "Goods", "remember": true },
				"cancelElement": null,
				"guides": null,
				"triggers": [
					{ "id": "ItemList_Cancel", "event": "Input", "input": "Cancel", "actions": [ { "action": "ReturnState" } ] }
				]
			}
		]
	}
}
```

| 項目 | 既定 | 内容 |
| --- | --- | --- |
| `initial` | 必須 | 最初のステートの ID |
| `onReturn` | `Initial` | 履歴で戻ったときに始めるステート。`Initial`、`Last` |
| `common` | `{}` | すべてのステートに共通の表示。部品の ID をキー、`Shown`、`Frozen`、`Hidden` を値とする |
| `states` | 必須 | ステートの配列。1 つ以上とする |

`states` の項目

| 項目 | 既定 | 内容 |
| --- | --- | --- |
| `id` | 必須 | ID |
| `name`、`memo` | 空文字 | 名前と説明 |
| `keepCaller` | `false` | 遷移元の表示を、操作を止めて残すか |
| `elements` | `{}` | 部品の ID をキーとする表。値は下に示す |
| `focus` | `{ "initial": null, "remember": true }` | カーソルの最初の位置と、前の位置を覚えるか |
| `cancelElement`、`guides` | `null` | シーンの同じ項目を置き換える。`null` なら、シーンに従う |
| `triggers` | `[]` | このステートの間だけ働くきっかけ |

`elements` の値

| 項目 | 既定 | 内容 |
| --- | --- | --- |
| `show` | `null` | `Shown`、`Frozen`、`Hidden`。`null` なら、遷移元、共通、親の順に従う |
| `place` | なし | 位置の置き換え。`anchorMin`、`anchorMax`、`pivot`、`position` のうち、書いたものだけ |
| `tweens` | なし | Tween の置き換え。`enter`、`exit` のうち、書いたものだけ |

きっかけの ID は、シーンと、すべてのステートで重ならないものとする。

## 5. UI 部品

### 5.1 共通の項目

| 項目 | 既定 | 内容 |
| --- | --- | --- |
| `id` | 必須 | 部品の ID |
| `type` | 必須 | 種類 |
| `name`、`memo` | 空文字 | 名前と説明 |
| `locked` | `false` | ロック |
| `visible`、`enabled` | `true` | 最初の表示と、有効か |
| `opacity` | 1 | 不透明度 |
| `rect` | 必須 | 配置。[第 5.2 節](#52-配置) |
| `style` | `null` | スタイルの ID |
| `styleOverrides` | `{}` | スタイルの一部の上書き。スタイルの `states` と同じ形 |
| `data` | `null` | ランタイムで表示する情報。[第 5.5 節](#55-ランタイムで表示する情報) |
| `tweens` | なし | 出現と消失の Tween |
| `interactions` | `[]` | 操作と動作。操作のない種類では使えない |
| `navigation` | すべて `Auto` | `up`、`down`、`left`、`right`。値は `Auto`、`None`、部品の ID |
| `focusable` | `true` | カーソルを合わせられるか。操作のある種類だけで使える |
| `children` | `[]` | 子。`Panel` と `ScrollArea` だけで使える |

レイアウトの部品から、スクリーンの部品へ移る場合は、`navigation` に `{ "scene": "シーンの ID", "element": "部品の ID" }` と書く。

### 5.2 配置

| 項目 | 既定 |
| --- | --- |
| `anchorMin`、`anchorMax` | `[0.5, 0.5]` |
| `pivot` | `[0.5, 0.5]` |
| `position` | `[0, 0]` |
| `sizeDelta` | 必須 |
| `rotation` | 0 |
| `scale` | `[1, 1]` |

### 5.3 文字

`Label`、`Button`、`TabButton`、`CheckBox`、`RadioButton`、`Placeholder` は、`text` を持つ。

| 項目 | 既定 | 内容 |
| --- | --- | --- |
| `value` | 空文字 | 文。改行できる |
| `font`、`size` | プロジェクトの設定 | フォントの素材の ID と、大きさ |
| `align` | `Center`。`Label` は `Left` | `Left`、`Center`、`Right` |
| `verticalAlign` | `Middle` | `Top`、`Middle`、`Bottom` |
| `wrap` | `false` | 折り返すか |
| `overflow` | `Visible` | `Visible`、`Clip`、`Ellipsis` |
| `lineSpacing`、`letterSpacing` | 0 | 行と文字の間隔に加える量 |
| `padding` | `[0, 0, 0, 0]` | 内側の余白 |

文字の色は、スタイルの `textColor` で指定する。

### 5.4 種類ごとの項目

| 種類 | 項目（括弧内は既定） |
| --- | --- |
| `Panel` | `arrange`（`None`）: `None`、`Horizontal`、`Vertical`、`Grid`。`padding`（すべて 0）、`spacing`（`[0, 0]`）、`columns`（1。`Grid` だけ）、`childAlign`（`TopLeft`） |
| `Image` | `image`（必須）、`fit`（`Stretch`）: `Stretch`、`Contain`、`Cover`、`Slice`、`Tile`。`tint`（`#FFFFFFFF`） |
| `Placeholder` | `content`（`Sprite`）: `Sprite`、`Video`、`Model3D`、`Other` |
| `InputGuide` | `source`（`Input`）: `Input`、`Directions`、`Pointer`、`Scroll`。`input`（`Submit`）: `source` が `Input` のときに示す論理的な入力。`button`（`null`）: 入力を合わせる `Button` か `Prefab`。あれば `source` と `input` より優先する。`tint`（`#FFFFFFFF`） |
| `Button` | `longPress`（0.5）: `LongPress` になるまでの秒数。`input`（`null`）: 対応する論理的な入力。`Submit`、`Cancel`、方向は指定できない。`scaleFromCenter`（`true`）: 状態の `scale` を、ピボットではなく、部品の中央を中心に掛ける |
| `TabButton` | `group`（`null`）、`selected`（`false`）、`layout`（`null`）、`scaleFromCenter`（`true`） |
| `TabView` | `arrange`（`Horizontal`）: `Horizontal`、`Vertical`。`padding`（すべて 0）、`spacing`（`[0, 0]`）、`childAlign`（`TopLeft`）、`indexKey`（`null`）、`sampleItems`（`[]`）。`children` は `TabButton` だけ。`data` があれば、ひな形の 1 つだけ |
| `CheckBox` | `checked`（`false`） |
| `RadioButton` | `group`（必須）、`value`（必須）、`selected`（`false`） |
| `Slider` | `min`（0）、`max`（1）、`step`（0.1）、`value`（0）、`direction`（`Horizontal`）、`handleSize` |
| `ProgressBar` | `min`（0）、`max`（1）、`value`（0.5）、`direction`（`Horizontal`） |
| `TextInput` | `inputType`（`Text`）: `Text`、`Integer`、`Number`、`Password`。`maxLength`（0 で制限なし）、`multiline`（`false`）、`hint`、`value` |
| `DropDown` | `options`（`[ { "id", "text" } ]`）、`selected`（`null`）、`visibleRows`（5） |
| `ScrollArea` | `horizontal`（`false`）、`vertical`（`true`）、`contentSize`（必須）、`showScrollBar`（`true`） |
| `ListView` | `itemPrefab`（必須）、`direction`（`Vertical`）、`columns`（1）、`spacing`（`[0, 0]`）、`padding`（すべて 0）、`showScrollBar`（`true`）、`sizeMode`（`Fixed`）: `Fixed`、`Grow`、`Shrink`。`fitItems`（`false`）: 項目の幅をリストに合わせる。`direction` が `Vertical` のときだけ使う。`edge`（`Exit`）: `Exit`、`Stop`、`Loop`。`indexKey`（`null`）: 決定した項目の番号の名前。`sampleItems`（`[]`） |
| `Prefab` | `prefab`（必須）、`overrides`（`{}`）: 公開された項目の名前をキーとする値 |

- `childAlign` は、`TopLeft`、`TopCenter`、`TopRight`、`MiddleLeft`、`MiddleCenter`、`MiddleRight`、`BottomLeft`、`BottomCenter`、`BottomRight` とする。
- 同じグループで `selected` を `true` にできる `TabButton` と `RadioButton` は、1 つだけとする。グループの範囲は、シーンの中とする。
- `TabView` の中の `TabButton` では、`group` を使わない。その `TabView` の中で 1 つのグループとする。外では、`group` が `null` のものどうしを、1 つのグループとする。

### 5.5 ランタイムで表示する情報

```json
{
	"key": "player.money",
	"valueType": "Integer",
	"sample": 1200,
	"format": "{value} G",
	"memo": "所持金。変化したらすぐに反映する"
}
```

| 項目 | 既定 | 内容 |
| --- | --- | --- |
| `key` | 必須 | ランタイムの、どの情報かを表す名前 |
| `valueType` | 必須 | `Text`、`Integer`、`Number`、`Boolean`、`Image`、`List` |
| `sample` | `null` | 見本の値。`Image` では素材の ID。`List` では使わず、`sampleItems` を使う |
| `format` | `{value}` | 表示の書式 |
| `indexKeys` | `[]` | 内容を決めるのに使う番号の名前。`ListView` か `TabView` の `indexKey` を並べる |
| `memo` | 空文字 | 更新する時期や、条件の説明 |

テーブルの値を示すときは、`key` の代わりに `from` を書く。[第 13 章](#13-実データの表示) に示す。

`sample` があれば、`text.value`、`value`、`image` などの代わりに表示する。

### 5.6 リストビューとタブビュー

```json
{
	"id": "Goods",
	"type": "ListView",
	"name": "販売品",
	"memo": "所持金が足りない項目は、暗くして選べなくする",
	"rect": { "sizeDelta": [160, 120] },
	"itemPrefab": "ShopItem",
	"spacing": [0, 2],
	"data": { "key": "shop.goods", "valueType": "List" },
	"sampleItems": [
		{ "values": { "name": "銅の剣", "price": 100 } },
		{ "values": { "name": "鋼の剣", "price": 9800 }, "state": "Disabled" }
	],
	"interactions": [
		{
			"id": "Goods_Submit",
			"event": "ItemSubmit",
			"actions": [ { "action": "OpenDialog", "dialog": "ConfirmBuy" } ]
		}
	]
}
```

動的なタブビューは、次のように書く。`data` の `valueType` は `List` とする。

```json
{
	"id": "Small",
	"type": "TabView",
	"rect": { "sizeDelta": [192, 20] },
	"data": { "key": "shop.smallCategories", "valueType": "List", "indexKeys": ["shop.category"] },
	"indexKey": "shop.smallCategory",
	"children": [ { "id": "SmallTab", "type": "TabButton", "rect": { "sizeDelta": [60, 20] }, "selected": true } ],
	"sampleItems": [ { "text": "剣" }, { "text": "斧" }, { "text": "弓", "state": "Disabled" } ]
}
```

- タブビューの見本の項目は、`text`（ひな形の `text.value` の代わりに示す文）と、`state`（`Normal`、`Disabled`）を持つ。見本がなければ、ひな形だけを示す。
- ひな形の `selected` が `true` なら、最初は先頭のタブを選ぶ。

リストビューの見本の項目では、`values` のキーは、ひな形の部品が公開した項目の名前とする。`state` は `Normal`（既定）、`Selected`、`Disabled` とし、ひな形の根の部品と、その子孫に当てはめる。

## 6. きっかけと動作

### 6.1 きっかけ

| 項目 | 内容 |
| --- | --- |
| `id` | 必須。スクリーンごとの上書きと、フロー編集で使う |
| `event` | 必須。きっかけの種類 |
| `memo` | 説明 |
| `actions` | 動作の配列 |
| `seconds`、`repeat` | `Timer` だけで使う。`seconds` は必須。`repeat` の既定は `false` |
| `input` | `Input` だけで使う。論理的な入力の ID。必須 |
| `name` | `RuntimeEvent` だけで使う。通知の名前。必須 |

1 つの部品で、同じ `event` を 2 回使うことはできない。

### 6.2 動作

| `action` | 項目（括弧内は既定） |
| --- | --- |
| `GoToScreen` | `screen`（必須）、`history`（`Push`）、`fade`（共通設定） |
| `GoBack` | `fade`（共通設定） |
| `OpenLayout` | `layout`（必須） |
| `CloseLayout` | `layout`（自分） |
| `OpenDialog` | `dialog`（必須）、`results`（`{}`）: 結果の ID をキーとする動作の配列 |
| `CloseDialog` | `result`（`null`） |
| `CloseAllDialogs` | なし |
| `GoToState` | `state`（必須）、`overlap`（`false`）、`clearCalls`（`false`） |
| `CallState` | `state`（必須）、`overlap`（`false`） |
| `ReturnState` | `overlap`（`false`） |
| `OpenCommonDialog` | [第 6.3 節](#63-トーストと汎用ダイアログの動作) |
| `ShowToast` | [第 6.3 節](#63-トーストと汎用ダイアログの動作) |
| `PlaySe` | `asset`（必須）、`volume`（1） |
| `Branch` | `cases`（必須）: `{ "name", "memo", "actions" }` の配列。`name` は、その分岐の中で一意とする |
| `RuntimeCall` | `name`（必須）、`memo`、`wait`（`true`）、`arguments`（`{}`）、`results`（`null`） |
| `MoveSelection` | [第 13.4 節](#134-動作) |
| `Quit` | なし |

- `RuntimeCall` の `arguments`、`results` は、[第 13.4 節](#134-動作) に示す。
- `fade` は、管理ファイルの `fade` と同じ形とする。書かなかった項目は、共通設定に従う。
- `CloseLayout` の `layout` は、Layout の中でだけ省略できる。
- `CloseDialog` は、Dialog の中でだけ使える。
- `GoToState`、`CallState` の `state` は、その動作を書いたシーンのステートとする。レイアウトの `overrides` では、スクリーンのステートとする。

### 6.3 トーストと汎用ダイアログの動作

トーストを表示する。

```json
{ "action": "ShowToast", "text": "お買い上げ ありがとう！", "slot": 0, "duration": 3 }
```

| 項目 | 既定 | 内容 |
| --- | --- | --- |
| `text` | 必須 | 文。改行できる |
| `key` | `null` | 実行時に文を決めるとき、ランタイムの、どの情報かを表す名前。`text` は見本とする |
| `slot` | 0 | スロットの番号 |
| `duration` | スロットの設定 | 表示時間 |

汎用ダイアログを開く。

```json
{
	"action": "OpenCommonDialog",
	"title": { "text": "購入の確認" },
	"message": { "text": "薬草を 買いますか？", "key": "shop.confirm" },
	"buttons": [ { "text": "はい" }, { "text": "いいえ" } ],
	"cancelButton": 1,
	"results": {
		"0": [ { "action": "ShowToast", "text": "お買い上げ ありがとう！" } ]
	}
}
```

| 項目 | 既定 | 内容 |
| --- | --- | --- |
| `title` | `null` | `text`（必須）、`key`（`null`）、`align`（`Center`） |
| `message` | 必須 | `title` と同じ |
| `buttons` | 必須 | 1 つ以上。`text`（必須）、`key`（`null`） |
| `buttonAlign` | `Center` | ボタンの列の寄せ方 |
| `initialButton` | 0 | 最初にカーソルを置くボタンの番号 |
| `cancelButton` | `null` | キャンセル用のボタンの番号 |
| `closeOnBackdrop` | `false` | 外側を押して閉じられるか |
| `backdrop` | `#80000000` | 背後を覆う色。不透明度が 0 なら描かない。描かなくても、背後の操作は止める |
| `results` | `{}` | 戻り値をキーとする動作の配列。`-1` は、`closeOnBackdrop` が `true` のときだけ書ける。書かなければ、閉じるだけとする |

`key` の意味は、トーストと同じとする。ボタンの数は、動作に書いた数とする。数も実行時に変える場合は、ランタイムのプログラムから直接開く。

## 7. Tween

```json
{
	"enter": [
		{ "property": "position", "offset": [0, -40], "delay": 0.1, "duration": 0.15, "ease": "OutCubic" },
		{ "property": "opacity", "value": 0, "duration": 0.15 }
	],
	"exit": []
}
```

| `property` | 値の項目 | 内容 |
| --- | --- | --- |
| `position` | `offset` | 配置した位置からの差 |
| `rotation` | `offset` | 配置した角度からの差 |
| `scale` | `value` | 配置した拡大率に掛ける倍率。`[X, Y]` |
| `opacity` | `value` | 配置した不透明度に掛ける値 |
| `color` | `value` | 部品全体に掛ける色。配置した姿は `#FFFFFFFF` とする |

`delay` の既定は 0、`duration` の既定は 0.15、`ease` の既定は `Linear` とする。`ease` の種類と式は [イージングの計算仕様](06-Easing.md) に従う。シーン全体の `tweens` でも、同じ形を使う。

## 8. スタイル

```json
{
	"type": "StyleList",
	"formatVersion": 1,
	"styles": {
		"PrimaryButton": {
			"name": "主なボタン",
			"states": {
				"Normal": { "image": "ButtonFrame", "textColor": "#FFFFFFFF" },
				"Focused": { "textColor": "#FFFFE080" },
				"Pressed": { "scale": 0.95 },
				"Disabled": { "opacity": 0.5 }
			},
			"stateDuration": 0.05
		}
	},
	"tweenPresets": {
		"SlideUp": {
			"name": "下から現れる",
			"tweens": { "enter": [ { "property": "position", "offset": [0, -40], "duration": 0.15, "ease": "OutCubic" } ] }
		}
	}
}
```

| `states` の項目 | 既定 | 内容 |
| --- | --- | --- |
| `background` | `#00000000` | 背景の色 |
| `image` | `null` | 背景の画像。`border` があれば 9 スライスで表示する |
| `tint` | `#FFFFFFFF` | 背景の画像に掛ける色 |
| `textColor` | `#FFFFFFFF` | 文字の色 |
| `fillColor`、`fillImage` | `#FFFFFFFF`、`null` | `Slider` と `ProgressBar` の満ちた部分 |
| `markImage` | `null` | チェックの印、つまみ、プルダウンの矢印 |
| `borderColor`、`borderWidth` | `#00000000`、0 | 枠の色と太さ |
| `cornerRadius` | 0 | 角の丸み |
| `scale` | 1 | 倍率。中心はピボット。`Button` と `TabButton` は `scaleFromCenter` で選ぶ |
| `opacity` | 1 | 不透明度 |

`stateDuration` は、状態が変わるときに、色、倍率、不透明度を変える時間とする。既定は 0 とする。

## 9. プレハブ

```json
{
	"type": "Prefab",
	"formatVersion": 1,
	"name": "販売品の項目",
	"root": {
		"id": "Root",
		"type": "Panel",
		"rect": { "sizeDelta": [160, 16] },
		"children": [
			{ "id": "Name", "type": "Label", "rect": { "position": [-24, 0], "sizeDelta": [104, 16] }, "text": { "value": "品名" } },
			{ "id": "Price", "type": "Label", "rect": { "position": [52, 0], "sizeDelta": [48, 16] }, "text": { "value": "0", "align": "Right" } }
		]
	},
	"properties": {
		"name": { "element": "Name", "path": "text.value", "valueType": "Text" },
		"price": { "element": "Price", "path": "text.value", "valueType": "Integer", "format": "{value} G" }
	},
	"events": {}
}
```

- `root` は、1 つの部品とする。`type` に `Prefab` は使えない。
- `properties` は、公開する項目の名前をキーとし、対象の部品と、その項目の場所を書く。
- `events` は、公開する操作の名前をキーとし、`{ "element", "event" }` を書く。置いた側の `interactions` の `event` に、この名前を使う。
- プレハブの中には、`interactions` を書けない。動作は、置いた側に書く。

## 10. 素材

```json
{
	"type": "AssetList",
	"formatVersion": 1,
	"assets": {
		"TitleTheme": { "kind": "Bgm", "path": "Assets/Bgm/TitleTheme.ogg", "provisional": true },
		"ButtonFrame": { "kind": "Image", "path": "Assets/Images/ButtonFrame.png", "border": [8, 8, 8, 8] },
		"DefaultFont": { "kind": "Font", "path": "Assets/Fonts/DefaultFont.ttf", "render": "Smooth", "license": "Assets/Fonts/DefaultFont.LICENSE.txt" }
	}
}
```

| 項目 | 既定 | 内容 |
| --- | --- | --- |
| `kind` | 必須 | `Image`、`Bgm`、`Se`、`Font` |
| `path` | 必須 | 制作プロジェクトからの相対パス。`Assets/` の中に限る |
| `provisional` | `false` | 仮の素材か。取り込んだときは `true` を書く |
| `name`、`memo` | 空文字 | 名前と説明 |
| `border` | `null` | 9 スライスの四辺。`Image` だけで使う |
| `filter` | `Nearest` | 拡大の方法。`Nearest`、`Linear`。`Image` だけで使う |
| `render` | `Smooth` | `Smooth`、`Bitmap`。`Font` だけで使う |
| `baseSize` | `null` | `Bitmap` での基準の大きさ。文字の大きさは、この整数倍とする。`Bitmap` では必須 |
| `license` | `null` | ライセンスの文書。`Font` だけで使う |

## 11. フロー編集の表示

```json
{
	"type": "FlowView",
	"formatVersion": 1,
	"nodes": { "Title": { "position": [0, 0] }, "Opening": { "position": [400, 0] } },
	"notes": [ { "text": "ここから本編", "position": [400, 200], "size": [240, 60] } ],
	"containers": [ { "name": "序盤", "memo": "遊び始めるまで", "scenes": [ "Title", "Opening" ] } ],
	"order": [ "Title", "Opening" ],
	"stateNodes": { "Shop": { "TopMenu": { "position": [0, 0] } } },
	"stateContainers": { "Shop": [ { "name": "品を選ぶ", "states": [ "TopMenu" ] } ] }
}
```

ここだけは編集画面の座標とし、単位は等倍で表示したときのピクセル、Y は上を正とする。`position` は、左上の角とする。位置のないノードは、自動で並べ、位置のあるノードの下に表示する。

`containers` は、図を整理するためのまとまりとする。`name`（既定は空文字）、`memo`（空文字）、`closed`（`false`。折り畳むか）、`scenes`（必須。シーンの ID の配列。空にできる）、`position`（`[0, 0]`。枠の左上の角）、`size`（`null`。枠の横幅と縦幅）を持つ。同じシーンを、2 つのコンテナには入れられない。`size` を決めると、枠は `position` と `size` の範囲とし、中のノードがはみ出すときは、それを含むまで広げる。`size` が `null` なら、枠は中のノードから決まり、空のときだけ `position` を使う。

`sceneGroups` は、シーンの一覧のグループとする。遷移、ノードの位置、指示書、シーンのファイルの場所には影響しない。

| 項目 | 既定値 | 内容 |
| --- | --- | --- |
| `id` | 必須 | グループの ID。大文字と小文字の違いだけでは区別しない |
| `kind` | 必須 | `Screen`、`Layout`、`Dialog`。この種類のシーンだけを入れられる |
| `name`、`memo` | 空文字 | 名前と説明。名前がなければ、ID を示す |
| `parent` | `null` | 1 つ外側のグループの ID。同じ種類のグループに限り、自分自身の中には置けない |
| `scenes` | `[]` | 直接入っているシーンの ID。同じシーンを、2 つのグループには入れられない |

同じ場所のグループの順は、配列の順とする。`scenes` の順には意味がない。それぞれの場所で、グループを先に、シーンを後に示す。

`order` は、シーンの一覧に示す順の ID とする。順は種類ごとに数える。ここにないシーンは、その種類の最後に置き、開始スクリーン、ID の順とする。指示書には含めない。

`stateNodes` は、ステートの遷移図のノードの位置とする。シーンの ID、ステートの ID の順にキーとし、値は `nodes` と同じ形とする。

`stateContainers` は、ステートの遷移図のコンテナとする。シーンの ID をキーとし、値は `containers` と同じ形の配列とする。ただし、`scenes` の代わりに、`states`（必須。ステートの ID の配列。空にできる）を持つ。同じステートを、2 つのコンテナには入れられない。

## 12. 指示書の遷移の一覧

`Output/Flow.json` は、出力のたびに作る。

```json
{
	"type": "RuntimeSceneFlow",
	"formatVersion": 1,
	"startScreen": "Title",
	"transitions": [
		{
			"screen": "Title",
			"scene": "Title",
			"element": "Start",
			"trigger": "Start_Click",
			"event": "Click",
			"conditions": [ { "kind": "Branch", "name": "セーブデータなし" } ],
			"action": "GoToScreen",
			"target": "Opening",
			"overridden": false
		}
	],
	"stateTransitions": [
		{
			"scene": "Shop",
			"state": "TopMenu",
			"source": "Shop",
			"element": "Buy",
			"trigger": "Buy_Click",
			"event": "Click",
			"conditions": [],
			"action": "CallState",
			"targets": [ "LargeCategory" ]
		}
	]
}
```

- `screen` は、そのとき表示しているスクリーンとする。共有するレイアウトの遷移は、使うスクリーンごとに並べる。ダイアログでは、開く元になるスクリーンごとに並べる。
- `conditions` は、そこに達するまでの、分岐の行き先（`Branch`）、ダイアログの結果（`DialogResult`）、処理の結果（`CallResult`）、汎用ダイアログの戻り値（`CommonDialogResult`。`name` は番号）を、外側から順に並べる。
- 対象の動作は、`GoToScreen`、`GoBack`、`OpenLayout`、`CloseLayout`、`OpenDialog`、`CloseDialog`、`CloseAllDialogs`、`OpenCommonDialog`、`Quit` とする。`GoBack` のように相手が決まらないものは、`target` を `null` とする。
- シーンのきっかけでは、`element` を `null` とする。
- 動作として書かない遷移も並べ、`trigger` を `null` とする。`TabButton` の `layout` は `event` が `Selected` の `OpenLayout`、ダイアログの `cancelResult` は `event` が `Cancel` の `CloseDialog` とする。
- `stateTransitions` は、ステートの遷移とする。`scene` のステート `state` で示し、操作できる部品と、働くきっかけから起きるものを並べる。`source` は動作を書いたシーンで、スクリーンが上書きしたレイアウトの動作だけ、`scene` と違う。`targets` は移る先で、`ReturnState` では、戻る先になりうるステートをすべて並べる。なければ `[]` とする。
- 並びは、`screen`、`scene` の文字コード順、同じシーンの中では、データの順（部品、シーンのきっかけ、`cancelResult`）とする。

## 13. 実データの表示

2027-01-02 に決定した形式。動作は [仕様書 第 4.5 節](02-Specification.md#45-ランタイムで表示する情報) に示す。

どの項目も省略でき、使わないプロジェクトの形式は変わらない。`formatVersion` は上げない。

### 13.1 管理ファイル

テーブルの場所 `tables` は、すでに使える。[第 3 章](#3-管理ファイル) に示す。

```json
{
	"selections": {
		"shop.category": { "table": "GoodsCategory", "memo": "選んだ大カテゴリー" },
		"shop.subCategory": { "table": "GoodsSubCategory" },
		"shop.goods": { "table": "Goods", "memo": "カーソルのある品" },
		"shop.wearer": { "table": "Member", "initial": "First", "memo": "装備する人" }
	}
}
```

| 項目 | 既定 | 内容 |
| --- | --- | --- |
| `selections` | `{}` | 選んだものの名前をキーとする定義。名前は、`data.key` と同じ書き方とする |
| `selections.*.table` | 必須 | 対象のテーブル。1 列だけのプライマリーキーを持つものに限る |
| `selections.*.initial` | `None` | 始めの値。`None`（なし）か、`First`（テーブルの先頭の行） |
| `selections.*.memo` | 空文字 | 説明 |
| `testData` | `null` | 既定で使う確認用データの ID。指示書には含めない |
| `callFailed` | 「処理に失敗しました」 | 失敗を扱う動作がないときに、汎用ダイアログに示す文。1〜1,000 文字 |

### 13.2 値の指定

| 書き方 | 内容 |
| --- | --- |
| `{ "const": 3 }` | 決まった値 |
| `{ "selection": "shop.goods" }` | 選んだ行のキー |
| `{ "selection": "shop.goods", "column": "price" }` | 選んだ行の列 |
| `{ "table": "Player", "column": "money" }` | 1 行だけのテーブルの列 |
| `{ "column": "price" }` | 調べている行の列。`itemEnabledWhen` だけで使う |
| `{ "state": "Shop" }` | 表示中のシーンの、今のステートの ID |

- 列は、`sub_category.category.name` のように、`.` で参照先の列をたどれる。
- 途中に null があるか、選んだものがなければ、値はないものとする。
- 比べる 2 つの値は、同じ型とする。整数と小数は比べられる。

### 13.3 部品

`ListView` は、次のように書く。

```json
{
	"id": "Goods",
	"type": "ListView",
	"rect": { "sizeDelta": [192, 96] },
	"itemPrefab": "ShopItem",
	"edge": "Loop",
	"data": {
		"from": {
			"table": "Goods",
			"where": [ { "column": "sub_category", "is": "Equal", "value": { "selection": "shop.subCategory" } } ],
			"orderBy": [ { "column": "price" } ]
		}
	},
	"bind": { "icon": "icon", "name": "name", "price": "price" },
	"selection": "shop.goods",
	"itemEnabledWhen": {
		"all": [ { "left": { "table": "Player", "column": "money" }, "is": "GreaterOrEqual", "right": { "column": "price" } } ]
	}
}
```

| 項目 | 既定 | 内容 |
| --- | --- | --- |
| `data.from.table` | 必須 | 並べるテーブル |
| `data.from.where` | `[]` | 絞り込み。`column`、`is`、`value` を書く。`is` は `Equal`、`NotEqual`、`Less`、`LessOrEqual`、`Greater`、`GreaterOrEqual` |
| `data.from.where[].whenNone` | `Empty` | 値がないとき。`Empty`（行なし）、`All`（この絞り込みを行わない） |
| `data.from.orderBy` | `[]` | 並べ替え。`column` と、`descending`（`false`）を書く。先に書いたものを優先する |
| `bind` | `{}` | プレハブが公開した項目と、列の対応。書式は、プレハブの項目のものを使う |
| `selection` | `null` | 選んだものの名前。`table` が同じものに限る |
| `itemEnabledWhen` | `null` | 項目を有効にする条件。`all`（すべて）か `any`（どれか）の一方に、`left`、`is`、`right` の配列を書く。`null` なら、すべて有効 |

`TabView` も同じ形とし、`bind` には `text` だけを書く。中のタブは、ひな形の 1 つだけとする。

```json
{
	"id": "SubCategories",
	"type": "TabView",
	"rect": { "anchorMin": [0, 1], "anchorMax": [0, 1], "pivot": [0, 1], "position": [8, -8], "sizeDelta": [192, 20] },
	"spacing": [4, 0],
	"data": {
		"from": {
			"table": "GoodsSubCategory",
			"where": [ { "column": "category", "is": "Equal", "value": { "selection": "shop.category" } } ]
		}
	},
	"bind": { "text": "name" },
	"selection": "shop.subCategory",
	"children": [
		{ "id": "SubCategoryTab", "type": "TabButton", "rect": { "sizeDelta": [60, 20] }, "style": "Tab", "text": { "value": "小分類" }, "selected": true }
	]
}
```

1 行の表示は、次のように書く。

```json
{
	"id": "DetailIcon",
	"type": "Image",
	"rect": { "sizeDelta": [16, 16] },
	"image": "Sword",
	"data": { "from": { "table": "Goods", "key": { "selection": "shop.goods" } }, "value": "icon" }
}
```

```json
{
	"id": "Question",
	"type": "Label",
	"rect": { "sizeDelta": [224, 32] },
	"data": { "from": { "table": "Goods", "key": { "selection": "shop.goods" } }, "format": "{name}を {price} G で買いますか？" }
}
```

| 項目 | 内容 |
| --- | --- |
| `data.from.table` | 読むテーブル |
| `data.from.key` | 行を指す値。[第 13.2 節](#132-値の指定) の書き方とする。1 行だけのテーブルでは書かない |
| `data.value` | 示す列。`Image` では、文字列の列を素材の ID とみなす |
| `data.format` | 文。`{列}` に値を入れる。`{` と `}` そのものは `{{`、`}}` と書く。文を示す部品だけで使い、`value` とは同時に書けない |

`value` と `format` は、どちらか一方を必ず書く。

`from` を書いた部品では、`key`、`valueType`、`sample`、`indexKeys`、`indexKey`、`sampleItems` を書けない。

`data` を、ランタイムが渡す形からテーブルから読む形へ変えるときは、一度 `null` にしてから書くか、使わなくなる項目に `null` を書く。

### 13.4 動作

```json
{ "action": "MoveSelection", "selection": "shop.wearer", "by": 1, "loop": true }
```

| 項目 | 既定 | 内容 |
| --- | --- | --- |
| `selection` | 必須 | 動かすものの名前 |
| `by` | 1 | 進める数。負の値で戻る。0 は書けない |
| `loop` | `true` | 端で反対へ回るか |

`RuntimeCall` には、引数と結果を書ける。

```json
{
	"action": "RuntimeCall",
	"name": "BuyGoods",
	"arguments": { "goods": { "selection": "shop.goods" }, "wearer": { "selection": "shop.wearer" } },
	"results": {
		"Equippable": [ { "action": "PlaySe", "asset": "Buy" }, { "action": "GoToState", "state": "ConfirmEquip" } ],
		"Bought": [
			{ "action": "PlaySe", "asset": "Buy" },
			{ "action": "ShowToast", "text": "お買い上げ ありがとう！" },
			{ "action": "ReturnState" }
		],
		"Full": [ { "action": "ShowToast", "text": "これ以上は持てません" }, { "action": "ReturnState" } ]
	},
	"memo": "選んだ品を 1 つ買い、所持金を減らして保存する"
}
```

| 項目 | 既定 | 内容 |
| --- | --- | --- |
| `arguments` | `{}` | 引数の名前をキーとする、[第 13.2 節](#132-値の指定) の値。名前は ID と同じ書き方とする |
| `results` | `null` | 結果の名前をキーとする動作の配列。名前は ID と同じ書き方とする。`null` でなければ、`wait` を `false` にできない |

- `results` に書く名前は、処理が返しうるものをすべて書く。続きの動作がない結果は、空の配列とする。
- `Failed` は、書かなくても、いつでも返りうる。書けば、失敗を知らせる汎用ダイアログの代わりに、その動作を実行する。
- 引数では、`column` だけの書き方を使えない。

### 13.5 確認用データ

`TestData/{ID}.json` に置く。

```json
{
	"type": "TestData",
	"formatVersion": 1,
	"name": "お金が少ない",
	"tables": { "Player": [ { "money": 100 } ] },
	"values": {},
	"selections": { "shop.category": 1 },
	"calls": {
		"BuyGoods": { "result": "Bought", "seconds": 0.3, "tables": { "Player": [ { "money": 50 } ] } }
	}
}
```

| 項目 | 既定 | 内容 |
| --- | --- | --- |
| `name`、`memo` | 空文字 | 名前と説明 |
| `tables` | `{}` | テーブルごとの行。書いたテーブルは、すべての行を差し替える。列と型は、テーブルの定義で調べる。すべての列を書く |
| `values` | `{}` | `data.key` をキーとする、ランタイムが渡す値。見本の値の代わりに示す |
| `selections` | `{}` | 始めに選んでおくもののキー |
| `calls` | `{}` | `RuntimeCall` の名前をキーとする、返す結果 `result`（`null`。人間が選ぶ）、掛かる秒数 `seconds`（0）、終わったときに差し替える行 `tables`（`{}`） |
