"""実装済みのコマンドの定義。help と capabilities は、この一覧から作る。"""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
import re
import sys

from .. import VERSION
from ..adapters import json_io, work
from ..adapters.project import find_project
from ..application import deploying, drawing_flow, importing, queries, recovering, rendering, saving, simulating
from ..application.operations import OPERATIONS
from ..core import assembling, guiding, icons, structure
from ..core.forms import joined
from ..core.looks import STATES
from ..core.problem import Problem, Problems

COMMON = {
    "--json": "結果を、1 つの JSON で標準出力に書く",
    "--pretty": "JSON を整形する（--json と併用）",
    "--strict": "警告をエラーとして扱う",
}


@dataclass(frozen=True)
class Command:
    summary: str
    run: Callable
    usage: str = ""
    # argparse の add_argument に渡す (名前, 設定) の組
    arguments: tuple = ()


def version(args, warnings):
    return dict(version=VERSION, formatVersions=dict.fromkeys(json_io.kinds(), 1))


def capabilities(args, warnings):
    parts = json_io.schema("Dialog")["$defs"]
    return dict(version=VERSION, commands=sorted(COMMANDS), operations=sorted(OPERATIONS), elements=parts["Element"]["x-names"],
                actions=parts["Actions"]["items"]["x-names"])


def located(args):
    """対象のプロジェクトのフォルダ。AI の作業中なら、AI が動いていることを記録する。"""
    root = find_project(args.project)
    args.working = root if work.touch(root) else None
    return root


def reads(run):
    """保存済みの内容を読むコマンド。"""
    def wrapped(args, warnings):
        return run(saving.load(located(args)), args, warnings)
    return wrapped


def tested(run):
    """確認用データを選べる、読むだけのコマンド。"""
    return reads(lambda project, args, warnings: run(queries.using(project, args.test_data), args, warnings))


def choices(args):
    """変更するコマンドに共通の指定。"""
    return dict(dry_run=args.dry_run, confirm=args.confirm, strict=args.strict, expected=args.expect_revision)


def read_input(name):
    """--input の内容。- は標準入力。"""
    try:
        return sys.stdin.buffer.read() if name == "-" else Path(name).read_bytes()
    except OSError as exc:
        raise Problem("READ_FAILED", f"{name} を読み込めません。{exc.strerror}", value=name) from exc


def apply(args, warnings):
    root = located(args)
    return saving.apply(root, read_input(args.input), warnings, message=args.message, **choices(args))


def step(undo):
    return lambda args, warnings: saving.step(located(args), undo, warnings, **choices(args))


def create_project(args, warnings):
    return saving.create_project(args.path, args.mode.capitalize(), args.size, args.min_size, args.name, args.dry_run)


def size(text):
    """WxH の形の大きさ。"""
    found = re.fullmatch("([0-9]{1,5})x([0-9]{1,5})", text)
    if not found:
        raise Problem("INVALID_ARGUMENT", f"大きさは、384x216 のように指定してください。{text}", value=text)
    return [int(found[1]), int(found[2])]


def declare_work(args, warnings):
    if (args.text is None) == (args.action == "begin"):
        raise Problem("INVALID_ARGUMENT", "作業の内容は、work begin のときだけ、必ず指定してください。")
    root = located(args)
    if args.action == "begin":
        work.begin(root, args.text)
    ended = dict(ended=work.end(root)) if args.action == "end" else {}
    return work.status(root) | ended


def validate(project, args, warnings):
    errors, found, data = queries.validate(project, args.scene)
    warnings += found
    if errors:
        raise Problems(errors, data)
    return data


def border(text):
    """左、下、右、上の順の四辺。"""
    if not re.fullmatch(r"\d+(,\d+){3}", text):
        raise Problem("INVALID_ARGUMENT", f"四辺は、8,8,8,8 のように、左、下、右、上の順で指定してください。{text}", value=text)
    return [int(value) for value in text.split(",")]


def names(text):
    """カンマで区切った ID。空文字なら、なしとする。"""
    return [name.strip() for name in text.split(",") if name.strip()]


def import_files(args, warnings):
    root, kind = located(args), importing.KINDS[args.kind]
    values = dict(provisional=not args.final)
    if kind != "Image" and args.border:
        raise Problem("INVALID_ARGUMENT", "--border は、画像だけで指定できます。")
    if kind != "Font" and (args.base_size or args.license):
        raise Problem("INVALID_ARGUMENT", "--base-size と --license は、フォントだけで指定できます。")
    if args.border:
        values["border"] = args.border
    if args.base_size:
        values |= dict(render="Bitmap", baseSize=args.base_size)
    items = importing.load(args.files, kind, args.id)
    license = importing.read(args.license) if args.license else None
    return saving.change(root, lambda edit: importing.add(edit, items, kind, values, license), warnings, "import",
                         args.message, **choices(args))


def seconds(text):
    """秒。小数点以下 3 桁まで。"""
    if not re.fullmatch(r"\d{1,6}(\.\d{1,3})?", text):
        raise Problem("INVALID_ARGUMENT", f"秒数は、0.15 のように、小数点以下 3 桁までの数で指定してください。{text}", value=text)
    return float(text)


def simulate(project, args, warnings):
    return simulating.run(project, simulating.read(read_input(args.input)), args.output_dir)


def render(project, args, warnings):
    scenery = rendering.Scenery(project, args.scene, args.size, args.layouts, args.dialogs, args.screen,
                                args.phase, args.time, guiding.Device(args.mode, args.gamepad), args.scene_state, args.caller)
    focus = scenery.add_state(args.focus, "Focused") if args.focus else None
    hover = scenery.add_state(args.hover, "Hover") if args.hover else None
    if args.press:
        scenery.add_state(args.press, "Pressed")
    for item in args.state:
        name, _, state = item.rpartition("=")
        if state not in STATES or not name:
            raise Problem("INVALID_ARGUMENT", f"--state は、部品=状態 と指定してください。状態は {'、'.join(STATES)} です。", value=item)
        scenery.add_state(name, state)
    return saved(scenery.image(focus, hover, args.guides), args) | dict(scenes=[document.id for document in scenery.documents])


def saved(image, args):
    """拡大して書き、結果を返す。"""
    if args.zoom > 1:
        image = image.resize((image.width * args.zoom, image.height * args.zoom), 0)
    return dict(output=str(rendering.save(image, args.output)), size=list(image.size))


def render_toast(project, args, warnings):
    size = rendering.area(project.model, args.size)
    made = rendering.toast(project, args.slot, args.text, size)
    return saved(rendering.composed(project, made, size), args) | dict(toastSize=list(made.size))


def render_common_dialog(project, args, warnings):
    size, found = rendering.area(project.model, args.size), []
    action = json_io.action(read_input(args.input), "OpenCommonDialog", found.append)
    if not found:
        found += structure.common_dialog(assembling.filled_action(project.model, action), (), None,
                                         lambda code, message, path, element, value: Problem(code, message, path=joined(path), value=value))
    if found:
        raise Problems(found)
    made = rendering.common_dialog(project, action, size)
    if made.over:
        raise Problems([Problem("COMMON_DIALOG_OVERFLOW", f"汎用ダイアログの{reason}") for reason in made.over])
    return saved(rendering.composed(project, made, size), args) | dict(dialogSize=list(made.size))


def deploy(args, warnings):
    return deploying.deploy(located(args), warnings, args.verify, **choices(args))


def render_input_guides(project, args, warnings):
    paths = rendering.save_guide_icons(project, args.output_dir)
    return dict(output=str(Path(args.output_dir).resolve()), icons=[path.stem for path in paths])


def render_flow(project, args, warnings):
    image = drawing_flow.draw(project) if args.states is None else drawing_flow.draw_states(project, args.states)
    return dict(output=str(rendering.save(image, args.output)), size=list(image.size))


def recover(args, warnings):
    return recovering.recover(located(args), args.id, warnings, args.message, **choices(args))


def argument(name, help, **config):
    return name, dict(help=help, **config)


def flow(project, args, warnings):
    if args.states is None:
        return queries.flow(project, args.start)
    if args.start is not None:
        raise Problem("INVALID_ARGUMENT", "--from と --states は、どちらか 1 つを指定してください。")
    return queries.state_flow(project, args.states)


PROJECT = argument("--project", "プロジェクトのフォルダ", metavar="PATH")
KIND = argument("kind", "種別", choices=list(queries.KINDS), metavar="種別")
ID = argument("id", "ID", metavar="ID")
SIZE = argument("--size", "仮想画面の広さ。解像度可変だけで変えられる", type=size, metavar="WxH")
TEST = argument("--test-data", "使う確認用データ。省くと、管理ファイルの testData", metavar="ID")
OUTPUT = argument("--output", "出力する PNG。既存のファイルは置き換える", required=True, metavar="FILE")
ZOOM = argument("--zoom", "1〜4 の倍率", type=int, choices=[1, 2, 3, 4], default=1, metavar="N")
TOKEN = argument("--id", "autosaves で示される ID", required=True, metavar="ID")
DRY_RUN = argument("--dry-run", "検証と結果の計算だけを行い、書き込まない", action="store_true")
CHANGE = (PROJECT, DRY_RUN, argument("--confirm", "確認が必要な影響を承認する", action="store_true"),
          argument("--expect-revision", "照合値が一致する場合だけ変更する", metavar="HASH"))


def help_text(args, warnings):
    if args.topic is None:
        return dict(usage="sfm.bat <コマンド> [対象] [オプション]",
                    commands={name: COMMANDS[name].summary for name in sorted(COMMANDS)}, options=dict(COMMON))
    if args.topic not in COMMANDS:
        raise Problem("INVALID_ARGUMENT", f"{args.topic} というコマンドはありません。", value=args.topic)
    command = COMMANDS[args.topic]
    options = {key: config["help"] for key, config in command.arguments}
    return dict(usage=f"sfm.bat {args.topic} {command.usage}".rstrip(), summary=command.summary,
                options=options | COMMON)


COMMANDS = {
    "version": Command("ツールと、対応する形式の版を示す", version),
    "capabilities": Command("使えるコマンドの一覧を示す", capabilities),
    "help": Command("使い方を示す", help_text, "[コマンド]",
                    (argument("topic", "使い方を調べるコマンド", nargs="?", metavar="コマンド"),)),
    "schema": Command("JSON Schema を示す", lambda args, warnings: queries.schema(args.kind), "種別",
                      (argument("kind", "種別か、JSON の type", metavar="種別"),)),
    "info": Command("プロジェクトの設定、件数、照合値、指示書の新旧を示す", reads(lambda project, args, warnings: queries.info(project)), "",
                    (PROJECT,)),
    "list": Command("シーン、プレハブ、スタイル、素材などの一覧を示す",
                    reads(lambda project, args, warnings: queries.listing(project, args.kind)), "[--kind 種別]",
                    (PROJECT, argument("--kind", "種別", choices=[kind for kind in queries.KINDS if kind != "project"], metavar="種別"))),
    "get": Command("定義を示す", reads(lambda project, args, warnings: queries.get(project, args.kind, args.id, args.element)),
                   "種別 [ID] [--element 部品]",
                   (PROJECT, KIND, argument("id", "ID。project では省く", nargs="?", metavar="ID"),
                    argument("--element", "部品の ID", metavar="部品"))),
    "flow": Command("遷移の一覧を示す", reads(flow), "[--from シーン | --states シーン]",
                    (PROJECT, argument("--from", "このシーンからの遷移だけを示す", dest="start", metavar="シーン"),
                     argument("--states", "このシーンの、ステートと遷移だけを示す", metavar="シーン"))),
    "refs": Command("参照元を示す", reads(lambda project, args, warnings: queries.refs(project, args.kind, args.id)), "種別 ID",
                    (PROJECT, argument("kind", "種別。選んだものは selection", choices=[*queries.KINDS, "selection"], metavar="種別"), ID)),
    "tables": Command("TableMaster から読み込んだテーブルと、列の一覧を示す", reads(lambda project, args, warnings: queries.table_list(project)), "", (PROJECT,)),
    "rows": Command("テーブルから読む一覧の、絞り込みと並べ替えを終えた行を示す",
                    tested(lambda project, args, warnings: queries.rows(project, args.scene, args.element, args.size, args.screen, args.scene_state, args.caller)),
                    "シーン --element 部品 [--screen ID] [--scene-state ステート] [--test-data ID]",
                    (PROJECT, argument("scene", "シーンの ID", metavar="シーン"), argument("--element", "ListView か TabView の ID", required=True, metavar="部品"), SIZE, TEST,
                     argument("--screen", "レイアウトなどの背後に表示するスクリーン", metavar="ID"),
                     argument("--scene-state", "シーンのステート。省くと、最初のステート", metavar="ステート"),
                     argument("--caller", "遷移元の表示を残すステートの、遷移元", metavar="ステート"))),
    "validate": Command("検証の結果を示す", reads(validate), "[シーン]",
                        (PROJECT, argument("scene", "このシーンの問題だけを示す", nargs="?", metavar="シーン"))),
    "rects": Command("部品ごとの、画面の上での位置と大きさを示す",
                     reads(lambda project, args, warnings: queries.rects(project, args.scene, args.size, args.scene_state)), "シーン [--size WxH] [--scene-state ステート]",
                     (PROJECT, argument("scene", "シーンの ID", metavar="シーン"), SIZE,
                      argument("--scene-state", "このステートで示す部品だけを示す。省くと、すべての部品", metavar="ステート"))),
    "render": Command("シーンの PNG を作る", tested(render), "シーン --output FILE", (
        PROJECT, argument("scene", "シーンの ID", metavar="シーン"), SIZE, TEST,
        OUTPUT, ZOOM,
        argument("--layouts", "重ねるレイアウト。省くと、最初から表示するもの", type=names, metavar="ID,..."),
        argument("--dialogs", "重ねるダイアログ", type=names, metavar="ID,..."),
        argument("--screen", "レイアウトなどの背後に表示するスクリーン", metavar="ID"),
        argument("--focus", "カーソルを合わせる部品", metavar="部品"), argument("--hover", "マウスを重ねる部品", metavar="部品"),
        argument("--press", "押している部品", metavar="部品"),
        argument("--state", "状態を指定する。繰り返せる", action="append", default=[], metavar="部品=状態"),
        argument("--scene-state", "描くシーンのステート。省くと、最初のステート", metavar="ステート"),
        argument("--caller", "遷移元の表示を残すステートの、遷移元。省くと、呼ぶステートのうち、並びの先のもの", metavar="ステート"),
        argument("--phase", "出現、表示中、消失のどれを描くか", choices=["enter", "shown", "exit"], default="shown", metavar="enter|shown|exit"),
        argument("--time", "出現か消失を始めてからの秒数", type=seconds, default=0, metavar="秒"),
        argument("--mode", "入力ガイドアイコンに使う入力モード", choices=guiding.MODES, default=guiding.MOUSE, metavar="モード"),
        argument("--gamepad", "入力ガイドアイコンに使うゲームパッドの種類", choices=icons.PADS, default=icons.PADS[0], metavar="種類"),
        argument("--guides", "部品の枠と ID を重ねる", action="store_true"))),
    "render-toast": Command("トーストの PNG を作る", reads(render_toast), "--slot N --text 文 --output FILE", (
        PROJECT, argument("--slot", "スロットの番号", type=int, choices=range(4), required=True, metavar="N"),
        argument("--text", "表示する文", required=True, metavar="文"), SIZE, OUTPUT, ZOOM)),
    "render-common-dialog": Command("汎用ダイアログの PNG を作る", reads(render_common_dialog), "--input FILE --output FILE", (
        PROJECT, argument("--input", "OpenCommonDialog の動作の JSON。- は標準入力", required=True, metavar="FILE"), SIZE, OUTPUT, ZOOM)),
    "render-input-guides": Command("入力ガイドアイコンの、すべての図柄の PNG を作る", reads(render_input_guides), "--output-dir DIR", (
        PROJECT, argument("--output-dir", "出力するフォルダ。同じ名前のファイルは置き換える", required=True, metavar="DIR"))),
    "render-flow": Command("遷移図の PNG を作る", reads(render_flow), "--output FILE [--states シーン]", (
        PROJECT, OUTPUT, argument("--states", "このシーンの、ステートの遷移図にする", metavar="シーン"))),
    "deploy": Command("指示書を Output/ に出力する", deploy, "[--verify]", (
        *CHANGE, argument("--verify", "指示書だけから描いた画像を、制作データから描いた画像と比べる", action="store_true"))),
    "simulate": Command("手順のとおりにプレビューを進める", tested(simulate), "--input FILE [--output-dir DIR] [--test-data ID]", (
        PROJECT, argument("--input", "手順の JSON。- は標準入力", required=True, metavar="FILE"),
        argument("--output-dir", "Capture の PNG を出力するフォルダ", metavar="DIR"), TEST)),
    "import": Command("素材を取り込む", import_files, "FILE... --kind 種別", (
        *CHANGE, argument("files", "取り込むファイル", nargs="+", metavar="FILE"),
        argument("--kind", "image、bgm、se、font", required=True, choices=list(importing.KINDS), metavar="種別"),
        argument("--id", "素材の ID。省くと、ファイル名から作る", metavar="ID"),
        argument("--final", "仮の印を付けない", action="store_true"),
        argument("--border", "9 スライスの四辺", type=border, metavar="L,B,R,T"),
        argument("--base-size", "ビットマップ系のフォントの、基準の大きさ", type=int, metavar="N"),
        argument("--license", "フォントのライセンスの文書", metavar="FILE"),
        argument("--message", "保存の履歴に付ける説明", default="", metavar="TEXT"))),
    "history": Command("保存の履歴を示す", lambda args, warnings: saving.listing(located(args)), "", (PROJECT,)),
    "autosaves": Command("自動で退避したデータの一覧を示す", lambda args, warnings: recovering.listing(located(args), warnings), "", (PROJECT,)),
    "recover": Command("自動で退避したデータを保存する", recover, "--id ID",
                       (*CHANGE, TOKEN, argument("--message", "保存の履歴に付ける説明", default="", metavar="TEXT"))),
    "discard-autosave": Command("自動で退避したデータを捨てる",
                                lambda args, warnings: recovering.discard(located(args), args.id, args.dry_run), "--id ID", (PROJECT, TOKEN, DRY_RUN)),
    "create-project": Command("プロジェクトを作る", create_project,
                              "PATH --mode fixed|variable --size WxH [--min-size WxH] [--name 名前]",
                              (argument("path", "空のフォルダか、まだないフォルダ", metavar="PATH"),
                               argument("--mode", "解像度の種類", choices=["fixed", "variable"], required=True),
                               argument("--size", "解像度", type=size, required=True, metavar="WxH"),
                               argument("--min-size", "最小の広さ。variable だけで使う", type=size, metavar="WxH"),
                               argument("--name", "名前", default="", metavar="名前"), DRY_RUN)),
    "apply": Command("一括操作を適用する", apply, "--input FILE",
                     (*CHANGE, argument("--input", "操作列の JSON。- は標準入力", required=True, metavar="FILE"),
                      argument("--message", "保存の履歴に付ける説明", default="", metavar="TEXT"))),
    "undo": Command("保存を 1 つ元に戻す", step(True), "", CHANGE),
    "redo": Command("元に戻した保存を 1 つやり直す", step(False), "", CHANGE),
    "work": Command("AI の作業の開始と終了を画面に伝え、その間の画面の操作を止める", declare_work, "begin TEXT | end | status",
                    (PROJECT, argument("action", "begin、end、status", choices=["begin", "end", "status"], metavar="動作"),
                     argument("text", "画面に示す、作業の内容。200 文字まで", nargs="?", metavar="TEXT"))),
}
