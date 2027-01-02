# CLI 仕様

AI が、制作のすべての操作を行うためのコマンドを定める。オプション、応答、終了コードは、TileMapMaster と同じ体系とする。

## 1. 呼び出し

```text
sfm.bat <コマンド> [対象] [オプション]
python -m scene_flow_master <コマンド> [対象] [オプション]
```

- 対話の入力は求めない。確認が必要な操作は、`--confirm` がなければ終了コード 7 で止まる。
- プロジェクトは、`--project PATH`、環境変数 `SCENEFLOWMASTER_PROJECT`、現在のフォルダから上へ探した最寄りのプロジェクトの順で決める。明示した場所が無効なら、ほかを探さずエラーとする。
- 入出力のファイルの相対パスは、現在のフォルダを基準とする。
- `--input -` は、標準入力から読む。
- CLI は、PySide6 を読み込まない。

## 2. 共通のオプション

| オプション | 内容 |
| --- | --- |
| `--json` | 結果を、1 つの JSON で標準出力に書く |
| `--pretty` | JSON を整形する |
| `--strict` | 警告をエラーとして扱う |
| `--dry-run` | 検証と結果の計算だけを行い、書き込まない |
| `--confirm` | 確認が必要な影響を承認する |
| `--expect-revision HASH` | 照合値が一致する場合だけ変更する |
| `--message TEXT` | 保存の履歴に説明を付ける |

## 3. コマンド

### 3.1 情報の取得

| コマンド | 結果 |
| --- | --- |
| `version` | ツールと、対応する形式の版 |
| `capabilities` | 使えるコマンド、操作、UI 部品、動作の一覧 |
| `help [コマンド]` | 使い方 |
| `schema 種別` | JSON Schema |
| `info` | プロジェクトの設定、件数、照合値、指示書の新旧 |
| `list [--kind 種別]` | シーン、プレハブ、スタイル、素材の一覧 |
| `get 種別 ID [--element 部品]` | 定義 |
| `flow [--from シーン \| --states シーン]` | 遷移の一覧。[データ形式 第 12 章](03-DataFormat.md#12-指示書の遷移の一覧) と同じ形。`--states シーン` は、そのシーンのステートと、その遷移だけを示す。`--from` とは同時に使えない |
| `refs 種別 ID` | 参照元。選んだものは、`refs selection 名前` で調べる |
| `rects シーン [--size WxH] [--scene-state ステート]` | 部品ごとの、画面の上での位置と大きさ。`--scene-state` を省くと、ステートに関わらず、すべての部品を示す |
| `tables` | TableMaster から読み込んだテーブルの一覧。表示名、説明、種類、件数、列（型、null を許すか、配列の長さ、参照先）、キーを示す。使わないプロジェクトでは、`path` を `null` とし、空の一覧を返す |
| `rows シーン --element 部品 [--screen ID] [--scene-state ステート] [--caller ステート] [--test-data ID]` | テーブルから読む `ListView` か `TabView` の、絞り込みと並べ替えを終えた行。テーブル、選んだものの名前と今のキー、行ごとのキー、有効か、列の値を示す。そのシーンとステートを表示し始めたときのものとする |
| `validate [シーン]` | 検証の結果 |
| `history` | 保存の履歴 |
| `autosaves` | 自動で退避したデータの一覧 |

種別は、`project`、`screen`、`layout`、`dialog`、`prefab`、`style`、`tween-preset`、`asset`、`input`、`test-data` とする。

### 3.2 作業区間

| コマンド | 内容 |
| --- | --- |
| `work begin TEXT` | 作業を始め、GUI の操作を止める。TEXT は、画面に示す 1〜200 文字 |
| `work end` | 作業を終え、GUI の操作を戻す |
| `work status` | 作業の状態 |

GUI が開いているときに続けて変更する場合は、作業の全体を `work begin` と `work end` で囲む。

### 3.3 変更

| コマンド | 内容 |
| --- | --- |
| `create-project PATH --mode fixed\|variable --size WxH [--min-size WxH] [--name 名前]` | プロジェクトを作り、付属のフォントを `DefaultFont` として加える。シーンは作らない。空でないフォルダにはエラーとする |
| `apply --input FILE` | 一括操作を適用する。[第 4 章](#4-一括操作) |
| `import FILE... --kind 種別 [--id ID] [--final] [--border L,B,R,T]` | 素材を取り込む。`--id` は、1 ファイルのときだけ使える。省略すると、ファイル名から作る。`--final` は、仮の印を付けない。同じ ID があれば、`--confirm` で差し替え、指定していない項目を保つ。フォントでは、ビットマップ系の基準の大きさを `--base-size N`、ライセンスの文書を `--license FILE` で指定できる |
| `undo`、`redo` | 保存の履歴を 1 つ戻す、やり直す |
| `recover --id ID`、`discard-autosave --id ID` | 退避したデータを保存する、捨てる。`recover` は、退避をすべて片付ける。保存の履歴に残り、元に戻せる |

### 3.4 描画

```text
sfm.bat render Title --output Title.png --layouts Footer,Help --dialogs Confirm --focus Start
```

| オプション | 既定 | 内容 |
| --- | --- | --- |
| `--output FILE` | 必須 | 出力する PNG。既存のファイルは置き換える |
| `--size WxH` | 解像度の設定 | 仮想画面の広さ。`Variable` だけで変えられる |
| `--zoom N` | 1 | 1〜4 の倍率 |
| `--layouts`、`--dialogs` | 最初から表示するもの | 重ねて表示するシーン。空文字なら、なし |
| `--screen ID` | なし | レイアウトなどを描くときに、背後に表示するスクリーン |
| `--focus 部品`、`--hover 部品`、`--press 部品` | なし | その状態で描く |
| `--state 部品=状態` | なし | 状態を指定する。繰り返して指定できる |
| `--scene-state ステート` | 最初のステート | 描くシーンのステート。部品の状態を指定する `--state` とは別のもの。重ねるほかのシーンは、最初のステートで描く |
| `--caller ステート` | 呼ぶステートのうち、一覧で先のもの | `keepCaller` のステートの遷移元 |
| `--phase enter\|shown\|exit`、`--time 秒` | `shown`、0 | Tween の途中の姿。描く対象に当てはめる。スクリーンでは、レイアウトにも当てはめる |
| `--mode モード` | `MousePointer` | 入力ガイドアイコンの図柄を決める入力モード。カーソルは変わらない |
| `--gamepad 種類` | `Xbox` | 入力ガイドアイコンの、ゲームパッドの種類。`Xbox`、`DualShock4`、`DualSense`、`Switch` |
| `--test-data ID` | 管理ファイルの `testData` | 使う[確認用データ](03-DataFormat.md#135-確認用データ) |
| `--guides` | なし | 部品の枠と ID を重ねる |

部品は、ID で指定する。プレハブの中は `部品/ID`、リストの項目は `部品#番号`（0 から）とし、番号を省くと最初の項目とする。複数のシーンを重ねるときは、描く対象、手前のシーンの順に探す。`シーン/部品` と書くと、シーンを決められる。

`render-toast --slot N --text 文 --output FILE` は、トーストの PNG を、`render-common-dialog --input FILE --output FILE` は、汎用ダイアログの PNG を出力する。どちらも、仮想画面の大きさで、背後は透明とする。`--input` には、`OpenCommonDialog` の動作の JSON を渡す（`-` は標準入力）。`--size` と `--zoom` も使える。

`render-input-guides --output-dir DIR` は、入力ガイドアイコンのすべての図柄を、`{図柄の名前}.png` として出力する。同じ名前のファイルは置き換える。差し替える画像を作るときの、もとにできる。

`render-flow --output FILE` は、遷移図の PNG を出力する。ノードと線は [GUI 仕様 第 2 章](05-GuiSpecification.md#2-フロー編集) と同じ示し方とする。ただし、見出しには ID も示す。長いほうの辺が 8192 を超えるときは、縮小する。`--states シーン` を付けると、そのシーンの、ステートの遷移図にする。ノードに各ステートの姿を示し、`GoToState` は片方の矢印、`CallState` は両端の矢印の線とする。`ReturnState` は線にせず、「戻る」と示す。

### 3.5 プレビューの操作

`simulate --input FILE [--output-dir DIR] [--test-data ID]` は、手順のとおりにプレビューを進め、結果を返す。`--test-data` は、`render` と同じとする。

```json
{
	"type": "SimulationScript",
	"formatVersion": 1,
	"start": "Title",
	"steps": [
		{ "do": "Wait", "until": "Idle" },
		{ "do": "Click", "element": "Start", "choose": ["セーブデータなし"] },
		{ "do": "Wait", "seconds": 0.15 },
		{ "do": "Capture", "file": "Fade.png" },
		{ "do": "Wait", "until": "Idle" },
		{ "do": "Input", "input": "Cancel" },
		{ "do": "Expect", "screen": "Opening", "dialogs": [] }
	]
}
```

| `do` | 内容 |
| --- | --- |
| `Wait` | 秒数か、`until` の `Idle`（動作と Tween がすべて終わるまで）を待つ |
| `Click`、`LongPress`、`Hover` | マウスで部品の中央を操作する。`touch` が `true` なら、タッチとする。`ListView` と `TabView` では、`item` に番号を書く。`element` の代わりに、`position` で画面の座標を指定できる。汎用ダイアログのボタンは、`button` に番号を書く。`Hover` で両方を省くと、マウスを画面の外へ出す |
| `Drag` | 部品か座標から、`by` の `[X, Y]` だけドラッグする |
| `Input` | 論理的な入力を送る。`seconds` があれば、その間、押し続ける。`device` は、`Keyboard`（既定）、`Gamepad`、`Mouse`（右ボタン。`Cancel` だけで使える）とする |
| `Stick` | スティックを `seconds` の間、倒し続けて戻す。`left` と `right` に、`[X, Y]` を -1〜1 で書く。右と上が正 |
| `SetValue` | スライダーや入力欄の値を変える |
| `RuntimeEvent` | 通知を発生させる |
| `Resize` | 仮想画面の広さを変える |
| `Capture` | その時点の PNG を、`--output-dir` に出力する |
| `Expect` | `state`（スクリーンのステート）、`calls`（その遷移元の記録。古い順）、`states`（ステートを持つ、表示中のシーンごとのステート）、`screen`、`layouts`、`dialogs`、`commonDialog`（汎用ダイアログを表示しているか）、`toasts`（`{ "slot", "text" }` の配列）、`focus`、`bgm`、`mode`（入力モード）、`indices`（選んだ番号。`{ "key", "value" }` の配列で、書いたものだけを比べる。値がなければ `null`）、`selections`（選んだもののキー。書き方は `indices` と同じ）、`texts`（部品が示している文。`key` は部品の名前）、`ended`（終了したか）が一致しなければ、エラーとする |

- `choose` は、そのステップから始まる動作で達する分岐の行き先と、`RuntimeCall` の結果の名前を、順に指定する。続く `Wait` の間に始まる動作（移った先のステートの `Shown` など）でも、残りを使う。`RuntimeCall` では、`results` があるときだけ使い、確認用データより優先する。ダイアログの結果の続きにある分岐は、ダイアログを開いたステップに書く。足りなければエラーとする。
- 結果には、手順ごとに、表示中のシーン、履歴、ステート（`state`、`calls`、`states`）、選んだ要素の番号（`indices`。`indexKey` をキーとする）、選んだもののキー（`selections`）、カーソルの位置、入力モード、共通のガイドの内容（`guides`。図柄の名前 `icon` と `text` の配列）、再生中の BGM、鳴らした SE、実行した動作を示す。始めたときに鳴る BGM は、最初の手順に含める。音は鳴らさない。
- `start` を省くと、開始スクリーンから始める。`screen` は、レイアウトなどから始めるときに、背後に表示するスクリーン、`size` は、仮想画面の最初の広さ、`gamepad` は、ゲームパッドの種類（既定は `Xbox`）とする。`state` は、始めるシーンのステート（省くと最初のもの）、`caller` は、その遷移元とする。
- 操作の結果は、`result` に次の値で示す。受け付けられなかった操作は、エラーとしない。

| `result` | 内容 |
| --- | --- |
| `Accepted` | 受け付けた |
| `Blocked` | 動作や Tween の途中で、操作を受け付けない |
| `Disabled` | 無効の部品を押した |
| `Hidden` | 部品の中央が、ほかの部品に隠れているか、表示の範囲の外にある |
| `Missed` | 部品のないところを押した |
| `Switched` | コンソール操作に切り替え、カーソルを表示しただけで、移動も決定もしていない |
| `Unused` | 対応する動作や移動先がない |

- スクリーンを表示していないとき、`state` と `calls` は、始めたシーンのものとする。
- 始めたときの入力モードは、`MousePointer` である。最初の方向か決定の入力は、`Switched` になる。
- `Expect` が一致しなくても、残りの手順を続け、一致しなかったものをすべて示す。ほかのエラーでは、そこで止める。
- 時間が進まない繰り返しと、10 分進めても終わらない `Idle` は、エラーとする。
- 時間は計算で進めるため、同じ手順からは、常に同じ結果になる。

### 3.6 指示書の出力

`deploy [--verify]` は、指示書を出力する。`--verify` は、出力した JSON を JSON Schema で調べ、出力した内容から描いた PNG を、制作データから描いたものと比べる。比べるのは、出現 Tween を終えた姿と、出現と消失の途中の姿とし、ステートを使うシーンでは、ステートごとに比べる。違いがあれば、`IMAGE_DIFFERENCE` のエラーとし、出力しない。

- 形式の確認は、`--verify` がなくても行う。
- 結果の `data` には、変更の結果に加え、出力先 `output`、ファイルの数 `fileCount`、使っている仮の素材 `provisionalAssets` を返す。
- 指示書は、保存の履歴に含めない。
- 出力したファイルの記録は、Git で管理しない `.SceneFlowMaster/` に置く。別の PC で複製したプロジェクトを変えて出力すると、前の指示書を、管理していないファイルとみなし、`--confirm` を求める。

## 4. 一括操作

```json
{
	"type": "Operations",
	"formatVersion": 1,
	"operations": [
		{ "op": "CreateScene", "kind": "Screen", "id": "Title", "values": { "name": "タイトル" } },
		{
			"op": "AddElement",
			"scene": "Title",
			"element": {
				"id": "Start",
				"type": "Button",
				"rect": { "position": [0, -40], "sizeDelta": [96, 24] },
				"text": { "value": "はじめる" }
			}
		},
		{
			"op": "SetInteraction",
			"scene": "Title",
			"element": "Start",
			"interaction": { "id": "Start_Click", "event": "Click", "actions": [ { "action": "Quit" } ] }
		},
		{ "op": "SetProject", "values": { "startScreen": "Title" } }
	]
}
```

- 操作は上から順に適用し、後の操作は、前の結果を参照できる。
- すべてを適用し、形式の誤りがない場合だけ、1 つの単位として保存する。エラーと警告は、結果に示す。
- `values` は、書いた項目だけを変える。入れ子の項目も同じとし、配列は全体を置き換える。`null` は既定に戻す。

| 対象 | 操作 | 主な項目 |
| --- | --- | --- |
| プロジェクト | `SetProject` | `values` |
| 入力の割り当て | `SetInput`、`RenameInput`、`DeleteInput` | `id`、`values`、`to` |
| 選んだもの | `RenameSelection` | `id`、`to` |
| 確認用データ | `SetTestData`、`RenameTestData`、`DeleteTestData` | `id`、`values`、`to` |
| シーン | `CreateScene`、`SetScene`、`DuplicateScene`、`RenameScene`、`DeleteScene` | `kind`、`id`、`values`、`to` |
| 使うレイアウト | `SetScreenLayout`、`RemoveScreenLayout`、`MoveScreenLayout` | `screen`、`layout`、`initial`、`overrides`、`index` |
| UI 部品 | `AddElement`、`SetElement`、`DuplicateElement`、`RenameElement`、`DeleteElement` | `scene`、`id`、`parent`、`index`、`element`、`values` |
| UI 部品の移動 | `MoveElement` | `scene`、`id`、`parent`、`index`、`keepPosition`、`toScene` |
| 整列 | `AlignElements`、`DistributeElements` | `scene`、`ids`、`mode`、`spacing` |
| アンカー | `SetAnchor` | `scene`、`id`、`anchorMin`、`anchorMax`、`pivot`、`keepPosition` |
| ステート | `CreateState`、`SetState`、`DuplicateState`、`RenameState`、`DeleteState`、`MoveState` | `scene`、`id`、`values`、`to`、`index`、`keepShown` |
| ステートごとの部品 | `SetStateElements` | `scene`、`state`、`elements` |
| ステートの全体の設定 | `SetStateMachine` | `scene`、`values` |
| ステートの遷移図 | `SetStatePosition`、`ArrangeStates`、`SetStateContainers` | `scene`、`id`、`position`、`containers` |
| きっかけ | `SetInteraction`、`DeleteInteraction`、`SetTrigger`、`DeleteTrigger` | `scene`、`element`、`interaction`、`trigger` |
| Tween | `ApplyTweenPreset` | `scene`、`id`、`preset` |
| プレハブ | `CreatePrefab`、`SetPrefab`、`DuplicatePrefab`、`RenamePrefab`、`DeletePrefab` | `id`、`values`、`fromElement` |
| スタイル | `SetStyle`、`DuplicateStyle`、`RenameStyle`、`DeleteStyle` | `id`、`values`、`to` |
| 登録した Tween | `SetTweenPreset`、`RenameTweenPreset`、`DeleteTweenPreset` | `id`、`values`、`to` |
| 素材 | `SetAsset`、`RenameAsset`、`DeleteAsset` | `id`、`values`、`to` |
| ロック | `Lock`、`Unlock` | `scene`、`element`、`prefab` |
| フロー編集 | `MoveScene`、`SetNodePosition`、`ArrangeNodes`、`SetNotes`、`SetContainers` | `id`、`index`、`group`、`position`、`notes`、`containers` |
| シーンの一覧のグループ | `CreateSceneGroup`、`SetSceneGroup`、`MoveSceneGroup`、`DeleteSceneGroup` | `id`、`kind`、`name`、`memo`、`values`、`parent`、`index` |

- UI 部品の操作では、`scene` の代わりに `prefab` を書くと、プレハブの中を変える。
- `AlignElements` の `mode` は、`Left`、`Center`、`Right`、`Top`、`Middle`、`Bottom`、`SameWidth`、`SameHeight` とする。選んだものの全体の端か中央に揃え、1 つだけなら親に揃える。大きさは、`ids` の最初のものに合わせる。
- `DistributeElements` の `mode` は、`Horizontal`（左から右）、`Vertical`（上から下）とする。`spacing` を省くと、両端の部品を動かさず、間を等しくする。
- `keepPosition` は、既定で `true` とし、画面の上での位置、大きさ、角度を保つ。`MoveElement` では、親が変わる場合だけ働く。
- 自動で整列する部品は、`AlignElements` と `DistributeElements` で動かせない。
- 既定の `id` の付け方はない。`DuplicateElement` などでも、新しい ID を `to` で指定する。子孫の ID が重なる場合は、番号を付け、結果に示す。
- 選んだものは、`SetProject` の `selections` で加え、変え、`null` で消す。`RenameSelection` は、使っている部品と動作も直す。
- `SetTestData` は、同じ ID がなければ作る。既定に使っている確認用データは削除できない。既定は、`SetProject` の `testData` で選ぶ。
- テーブルの画像の列で使っている素材は、削除できない。名前を変えるときは、確認を求める。テーブルの中の ID は変わらないため、TableMaster で直す。
- `SetInput`、`SetStyle`、`SetTweenPreset`、`SetAsset` は、同じ ID がなければ作る。既定の入力は、名前の変更と削除ができない。
- `values` では、`id`、`type`、`locked` と、子の部品（`elements`、`children`、`root`）を変えられない。
- `MoveScene` は、シーンの一覧での順を変える。`group` に、入れるグループの ID を書く。`null` はグループの外、省略は今と同じ場所とする。`index` は、同じ種類の、同じグループの中の番号とし、元の場所から取り除いた後で数える。`list` は、一覧に示す順で返し、グループに入っているシーンには `group` を付ける。
- `CreateSceneGroup` と `MoveSceneGroup` の `parent` は、1 つ外側のグループの ID とする。`null` は最も外側とし、省略すると、作るときは最も外側、移すときは今と同じ場所とする。`index` は、同じ場所のグループの中の番号とする。
- `DeleteSceneGroup` は、グループだけを消す。中のグループとシーンは、1 つ外側に出す。シーンは消えない。
- `ArrangeNodes` は、すべてのノードを、開始スクリーンからの遷移の回数ごとに、左から右へ並べ直し、長くなれば下の段に続ける。コンテナの中のシーンは、まとめて並べる。今の位置は失われる。
- `SetNotes` と `SetContainers` は、すべての注釈、すべてのコンテナを、渡した配列に置き換える。シーンの ID の変更と削除は、コンテナにも反映する。最後のシーンを削除したコンテナは、空のまま残る。
- `SetStateContainers` は、1 つのシーンの、ステートのコンテナをすべて、渡した配列に置き換える。空の配列なら、取り除く。ステートの ID の変更と削除は、`SetContainers` と同じように反映する。`ArrangeStates` は、コンテナの中のステートをまとめて並べる。
- `render-flow` と指示書の遷移図では、折り畳んだコンテナも、開いた姿で描く。
- `index` は 0 から数える。省略すると最後とし、`DuplicateElement` では元の部品の次とする。`MoveElement` では、元の場所から取り除いた後の番号とし、`parent` を省略すると親を変えない。シーンの直下は `null` とする。
- `RenameScene` などの ID の変更では、参照もすべて直す。大文字と小文字だけを変える場合は、別の ID に変えて保存してから、もう一度変える。
- 参照されているものの削除は、`--confirm` があっても `REFERENCE_IN_USE` のエラーとする。先に参照を取り除く。同じ操作列で行える。
- 複製には、ロックを引き継がない。`fromElement` で作るプレハブには、`interactions` を含めない。元の部品は変わらない。
- `DeleteAsset` では、ほかの素材が使っていなければ、ファイルも削除する。保存の履歴から戻せる。
- `CreateState` は、ステートのないシーンでは、ステートを使うようにし、作ったものを最初のステートとする。このとき `keepShown` が `true` なら、シーンに直接置いた部品を、すべて「共通」の `Shown` にする。既定の `false` では、指定するまで、どの部品も示さない。
- `SetState` では、`id` と `elements` を変えられない。`elements` は `SetStateElements` で変える。
- `SetStateElements` は、書いた部品だけを変える。値は `{ "show", "place", "tweens" }` とし、表示だけなら `"Shown"` と直接書ける。`null` は指定を取り除く。`state` を省くと「共通」を変え、表示だけを書ける。ロックした部品は変えられない。
- `SetStateMachine` の `values` には、`initial` と `onReturn` を書ける。`null` は、すべてのステートを削除し、ステートを使わないシーンに戻す（`--confirm` が必要）。
- `DeleteState` では、最初のステートと、動作が使っているステートを削除できない。`RenameState` は、動作の参照も直す。
- `SetTrigger` の `state` にステートの ID を書くと、そのステートのきっかけにする。`DeleteTrigger` は、ステートのきっかけも ID で探す。
- 部品の削除、移動、複製、ID の変更は、ステートごとの指定にも反映する。複製した部品は、元と同じステートで示す。
- `SetStatePosition` の `position` を `null` にすると、自動の位置に戻す。`ArrangeStates` は、すべてのノードを並べ直す。
- きっかけの一部だけを変える操作はない。`SetInteraction` と `SetTrigger` は、同じ ID があれば全体を置き換え、なければ加える。

## 5. 確認とロック

次の場合は、`--confirm` を必要とする。`--dry-run` では、影響の一覧を警告として返す。

- `Unlock`。AI は、人間の指示があるときだけ使う
- ロックした対象の内容か、ロックそのものが変わる `undo` と `redo`。AI は、人間の指示があるときだけ使う
- シーン、プレハブの削除
- `SetStateMachine` での、すべてのステートの削除
- 素材の差し替えと削除
- 解像度の種類の変更
- 指示書の出力先にある、管理していないファイルと、手で変えたファイルの、置き換えか削除
- 退避した後に、ほかの保存があったときの `recover`

ロックした対象への変更は、`--confirm` があっても `ELEMENT_LOCKED` のエラーとする。同じ操作列で `Unlock` してから変えることはできる。

## 6. 応答

```json
{
	"type": "CommandResult",
	"formatVersion": 1,
	"success": false,
	"exitCode": 3,
	"command": "apply",
	"data": null,
	"warnings": [],
	"errors": [
		{
			"code": "UNKNOWN_ID",
			"message": "スクリーン Openning は存在しません。",
			"operation": 2,
			"scene": "Title",
			"element": "Start",
			"path": "interactions[0].actions[0].screen",
			"value": "Openning"
		}
	]
}
```

- 診断の `code` と `message` は必須とする。`operation`（0 から数える）、`file`、`scene`、`element`、`path`、`value` は、該当する場合だけ付ける。
- 変更に成功した場合の `data` には、`committed`、`changed`、`revision`、`createdFiles`、`modifiedFiles`、`deletedFiles` を返す。`--dry-run` でも同じ項目を返す。
- `apply` の `data` には、次のものも返す。

| 項目 | 内容 |
| --- | --- |
| `renamed` | 自動で付け直した ID |
| `errors` | この変更で新しく生じた、[仕様書 第 12 章](02-Specification.md#12-検証) のエラー。保存は成功している。`--strict` では、保存せずに失敗とする |
| `validation` | プロジェクト全体の、エラーと警告の件数 |

- この変更で新しく生じた警告は、応答の `warnings` に示す。前からある問題は、`validate` で調べる。
- 進行状況とログは、標準エラーに書く。

| 番号 | 意味 | 主なエラーコード |
| --- | --- | --- |
| 0 | 成功。警告を含む場合もある | |
| 1 | 内部エラー、依存パッケージの不足 | `INTERNAL_ERROR`、`MISSING_DEPENDENCY` |
| 2 | コマンドか引数の誤り | `INVALID_ARGUMENT` |
| 3 | データか操作の内容の誤り | [仕様書 第 12 章](02-Specification.md#12-検証) のコード（`TOAST_SLOT_DISABLED`、`COMMON_DIALOG_OVERFLOW` など）、`UNSUPPORTED_VERSION`、`REFERENCE_IN_USE`、`ELEMENT_LOCKED`、`EXPECTATION_FAILED`、`STRICT_WARNING` |
| 4 | 入出力の失敗 | `READ_FAILED`、`WRITE_FAILED` |
| 5 | 使用中、または復旧が必要 | `SESSION_LOCKED`、`SESSION_BUSY`、`RECOVERY_REQUIRED` |
| 6 | 外部変更の検出 | `EXTERNAL_MODIFICATION` |
| 7 | 確認が必要 | `CONFIRMATION_REQUIRED` |
| 8 | 画像の不一致 | `IMAGE_DIFFERENCE` |
| 130 | 中止 | `CANCELLED` |

## 7. GUI の機能との対応

| GUI の機能 | CLI |
| --- | --- |
| プロジェクトの作成と共通設定 | `create-project`、`SetProject`、入力の割り当ての操作 |
| フロー編集 | シーンときっかけの操作、`flow`、`render-flow`、フロー編集の操作 |
| シーン編集 | UI 部品、整列、アンカー、Tween、スタイルの操作、`render`、`rects` |
| ステートの編集、遷移図 | ステートの操作、`SetTrigger`、`SetInteraction`、`flow --states`、`render-flow --states`、`render --scene-state` |
| プレハブの編集 | プレハブの操作 |
| 図柄の一覧 | `render-input-guides` |
| トースト、汎用ダイアログの編集 | `SetProject`、`render-toast`、`render-common-dialog` |
| 素材の管理 | `import`、素材の操作 |
| プレビュー | `simulate` |
| 検証、参照元の確認 | `validate`、`refs` |
| 実データ、確認用データの編集 | `tables`、`rows`、`SetProject`、`RenameSelection`、`SetElement`、確認用データの操作、`--test-data` |
| 履歴、復旧 | `history`、`undo`、`redo`、`autosaves`、`recover`、`discard-autosave` |
| 指示書の出力 | `deploy` |
| ロック | `Lock`、`Unlock` |

選択、表示の倍率、パネルの配置、保存前の元に戻す操作は、GUI の表示に属するため、CLI には設けない。音の試聴も設けない。GUI に編集の機能を加えるときは、この表に対応するコマンドを必ず加える。
