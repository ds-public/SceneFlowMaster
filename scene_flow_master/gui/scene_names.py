"""シーン編集で示す、項目と値の名前と説明。"""

PARTS = dict(Panel="パネル", Label="ラベル", Image="イメージ", Placeholder="ダミーイメージ", Button="ボタン", TabButton="タブボタン", TabView="タブビュー", CheckBox="チェックボックス",
             RadioButton="ラジオボタン", Slider="スライダー", ProgressBar="プログレスバー", TextInput="インプットフィールド", DropDown="プルダウン", ScrollArea="スクロールビュー",
             ListView="リストビュー", Prefab="プレハブ", InputGuide="入力ガイド")
PART_TIPS = dict(
    Panel="土台です。子を縦、横、格子に自動で並べられます", Label="文字です", Image="画像の素材を表示します", Placeholder="スプライトなど、ランタイムが別のものを表示する場所です",
    Button="押すと、動作を実行します", TabButton="同じグループの中で、1 つだけが選ばれるボタンです", TabView="タブボタンを、自動で横か縦に並べる土台です。中のタブは、1 つだけが選ばれます", CheckBox="オンとオフを切り替えます",
    RadioButton="同じグループの中から、1 つを選びます", Slider="範囲の中の数値を選びます", ProgressBar="割合を表示します", TextInput="文字を入力します",
    DropDown="一覧から 1 つを選びます", ScrollArea="広い内容の一部を表示します", ListView="同じ形の項目を並べます。項目には、プレハブを使います",
    Prefab="登録したプレハブを置きます", InputGuide="操作に使うキーやボタンの図柄です。使っている機器に合わせて替わります")
STATES = dict(Normal="通常", Hover="マウスを重ねた", Pressed="押している", Focused="カーソルがある", Selected="選ばれている", Disabled="無効")
SIDES = dict(up="上", down="下", left="左", right="右")
TWEENS = dict(position="位置", rotation="回転", scale="倍率", opacity="不透明度", color="色")
PHASES = dict(enter="出現", exit="消失")

# 項目の (表示, 説明)
LOOKS = dict(
    background=("背景の色", "部品の背景を塗る色です"), image=("画像", "背景に敷く画像です。画像を消すには、画像の色を透明にします"),
    tint=("画像の色", "背景の画像に掛ける色です"), textColor=("文字の色", "文と、印の色です"), fillColor=("塗りの色", "スライダーの溝や、印などの色です"),
    fillImage=("塗りの画像", "スライダーなどの、満ちた部分の画像です"), markImage=("印の画像", "つまみや、選ばれている印の画像です"),
    borderColor=("枠の色", "枠の色です"), borderWidth=("枠の太さ", "枠の太さです。0 で、枠を描きません"), cornerRadius=("角の丸み", "角の丸みの半径です"),
    scale=("倍率", "この状態での大きさの倍率です"), opacity=("不透明度", "この状態での不透明度です。0 で見えなくなります"))
FIELDS = dict(
    arrange=("並べ方", "子を自動で並べる向きです"), padding=("内側の余白", "左、下、右、上の順の、内側の余白です"), spacing=("間隔", "横と縦の、項目の間隔です"),
    columns=("列の数", "格子に並べるときの、1 行に置く数です"), childAlign=("寄せる位置", "並べた子の全体を、どこに寄せるかです"),
    image=("画像", "表示する画像の素材です"), fit=("合わせ方", "画像を、部品の大きさに合わせる方法です"), tint=("画像の色", "画像に掛ける色です"),
    content=("表示するもの", "ランタイムが、ここに表示するものの種類です"), scaleFromCenter=("中央を中心に拡大、縮小", "押したときなどの、状態の倍率を、ピボットではなく、部品の中央を中心に掛けます"),
    longPress=("長押しの時間", "長押しとみなすまでの時間です"),
    group=("グループ", "同じ名前のものの中で、1 つだけが選ばれます"), selected=("最初に選ぶ", "最初から選ばれた状態にします"),
    layout=("開くレイアウト", "このタブを選んだときに開くレイアウトです"), checked=("オンにする", "最初から、オンの状態にします"),
    value=("値", "最初の値です"), min=("最小", "値の最小です"), max=("最大", "値の最大です"), step=("刻み", "動かすときの刻みです。0 で、自由に動かせます"),
    direction=("向き", "動かす向きです"), handleSize=("つまみの大きさ", "つまみの幅と高さです。指定しなければ、短いほうの辺に合わせます"),
    inputType=("入力の種類", "入力できる文字の種類です"), maxLength=("最大の文字数", "入力できる文字の数です。0 で制限しません"),
    multiline=("複数行", "改行を入力できるようにします"), hint=("入力の案内", "何も入力していないときに、薄く示す文です"),
    visibleRows=("示す行の数", "開いたときに、一度に示す選択肢の数です"), horizontal=("横に動かす", "横にスクロールできるようにします"),
    vertical=("縦に動かす", "縦にスクロールできるようにします"), contentSize=("内容の広さ", "スクロールする内容の、幅と高さです"),
    showScrollBar=("スクロールバー", "見えている範囲を示す棒を表示します"), itemPrefab=("項目のプレハブ", "項目として並べるプレハブです"),
    indexKey=("選んだ番号の名前", "選んだ要素の番号（先頭が 0）を、この名前で、遷移先などの部品に渡します（例: shop.category）。受け取る側は、「ランタイムで表示する情報」の「使う番号」で選びます"),
    sizeMode=("大きさの変え方", "項目の数に合わせて、動かす向きの大きさを変えるかどうかです"), edge=("端での動き", "カーソルが、リストの端に達したときの動きです"),
    fitItems=("項目の幅をリストに合わせる", "リストの幅に合わせて、項目を伸び縮みさせます。縦に動かすリストで使います"),
    source=("示す操作", "図柄で示す操作の種類です"), button=("合わせるボタン", "このボタンに対応する入力を示します。ボタンが無効のときは薄くし、表示していないときは隠します"),
    input=("対応する入力", "カーソルを合わせなくても、この入力で押せるようにします"),
    prefab=("プレハブ", "ここに置くプレハブです"),
    background=("背景の色", "画面の背景の色です"), order=("重なる順", "小さいものほど、奥に表示します"), focusable=("カーソルを移せる", "コンソール操作のカーソルを、移せるようにします"),
    blocksInput=("奥の入力をブロックする", "表示中、このレイアウトより奥の画面への入力を、すべて止めます。演出やオーバーレイの UI に使います"),
    backdrop=("背後を覆う色", "ダイアログの背後を覆う色です"), closeOnBackdrop=("外側で閉じる", "外側を押したときも、キャンセルの結果で閉じます"),
    duration=("表示する時間", "出現と消失を含まない、表示する時間です"))
TEXT = dict(
    value=("テキスト", "表示する文です。改行できます"), font=("フォント", "指定しなければ、プロジェクトの既定のフォントを使います"),
    size=("文字の大きさ", "指定しなければ、プロジェクトの既定の大きさを使います"), align=("横の揃え", "文を寄せる位置です"), verticalAlign=("縦の揃え", "文を寄せる位置です"),
    wrap=("折り返す", "部品の幅で折り返します"), overflow=("収まらないとき", "部品に収まらない文の扱いです"), lineSpacing=("行の間隔", "行の間隔に加える量です"),
    letterSpacing=("文字の間隔", "文字の間隔に加える量です"), padding=("文の余白", "左、下、右、上の順の、文の周りの余白です"))
VALUES = {
    "arrange": dict(Horizontal="横に並べる", Vertical="縦に並べる", Grid="格子に並べる", None_="並べない"),
    "childAlign": dict(TopLeft="左上", TopCenter="上", TopRight="右上", MiddleLeft="左", MiddleCenter="中央", MiddleRight="右", BottomLeft="左下", BottomCenter="下", BottomRight="右下"),
    "fit": dict(Stretch="引き伸ばす", Contain="全体を収める", Cover="隙間なく覆う", Slice="9 スライス", Tile="繰り返す"),
    "content": dict(Sprite="スプライト", Video="動画", Model3D="3D モデル", Other="そのほか"),
    "direction": dict(Horizontal="横", Vertical="縦"),
    "inputType": dict(Text="文字", Integer="整数", Number="数値", Password="パスワード"),
    "source": dict(Input="入力", Directions="上下左右", Pointer="ポインターを動かす", Scroll="スクロール"),
    "sizeMode": dict(Fixed="変えない", Grow="すべての項目が入るまで伸ばす", Shrink="項目が少なければ縮める"),
    "edge": dict(Exit="外の部品へ移る", Stop="止まる", Loop="反対の端へ移る"),
    "align": dict(Left="左", Center="中央", Right="右"), "verticalAlign": dict(Top="上", Middle="中央", Bottom="下"),
    "overflow": dict(Visible="はみ出して示す", Clip="切り取る", Ellipsis="… で省く"),
    "valueType": dict(Text="文字", Integer="整数", Number="数値", Boolean="オンとオフ", Image="画像", List="一覧"),
    "state": dict(Normal="通常", Selected="選ばれている", Disabled="無効"),
    "mode": dict(Keep="変えない", Play="再生する", Stop="止める")}
EASES = dict(Linear="一定", Step="終わりに切り替える", Sine="ごく緩やか", Quad="緩やか", Cubic="標準", Quart="強め", Quint="強い", Expo="とても強い", Circ="円", Back="行き過ぎて戻る",
             Elastic="ばね", Bounce="弾む")


def value_name(name, value):
    return VALUES.get(name, {}).get("None_" if value == "None" else value, value)


def ease_name(ease):
    """イージングの、データの名前と、短い説明。"""
    for start, word in (("InOut", "始めと終わりがゆっくり"), ("Out", "終わりがゆっくり"), ("In", "始めがゆっくり")):
        if ease.startswith(start):
            return f"{ease}　{word}・{EASES[ease.removeprefix(start)]}"
    return f"{ease}　{EASES[ease]}"
