"""実装済みのコマンドの定義。help と capabilities は、この一覧から作る。"""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
import re
import sys

from .. import VERSION
from ..adapters import json_io, work
from ..adapters.project import find_project
from ..application import queries, saving
from ..application.operations import OPERATIONS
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
    return saving.create_project(args.path, args.mode.capitalize(), args.size, args.min_size, args.grid, args.name, args.dry_run)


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


def argument(name, help, **config):
    return name, dict(help=help, **config)


PROJECT = argument("--project", "プロジェクトのフォルダ", metavar="PATH")
KIND = argument("kind", "種別", choices=list(queries.KINDS), metavar="種別")
ID = argument("id", "ID", metavar="ID")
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
    "info": Command("プロジェクトの設定、件数、照合値を示す", reads(lambda project, args, warnings: queries.info(project)), "",
                    (PROJECT,)),
    "list": Command("シーン、再利用する部品、スタイル、素材などの一覧を示す",
                    reads(lambda project, args, warnings: queries.listing(project, args.kind)), "[--kind 種別]",
                    (PROJECT, argument("--kind", "種別", choices=[kind for kind in queries.KINDS if kind != "project"], metavar="種別"))),
    "get": Command("定義を示す", reads(lambda project, args, warnings: queries.get(project, args.kind, args.id, args.element)),
                   "種別 [ID] [--element 部品]",
                   (PROJECT, KIND, argument("id", "ID。project では省く", nargs="?", metavar="ID"),
                    argument("--element", "部品の ID", metavar="部品"))),
    "flow": Command("遷移の一覧を示す", reads(lambda project, args, warnings: queries.flow(project, args.start)), "[--from シーン]",
                    (PROJECT, argument("--from", "このシーンからの遷移だけを示す", dest="start", metavar="シーン"))),
    "refs": Command("参照元を示す", reads(lambda project, args, warnings: queries.refs(project, args.kind, args.id)), "種別 ID",
                    (PROJECT, KIND, ID)),
    "validate": Command("検証の結果を示す", reads(validate), "[シーン]",
                        (PROJECT, argument("scene", "このシーンの問題だけを示す", nargs="?", metavar="シーン"))),
    "history": Command("保存の履歴を示す", lambda args, warnings: saving.listing(located(args)), "", (PROJECT,)),
    "create-project": Command("プロジェクトを作る", create_project,
                              "PATH --mode fixed|variable --size WxH [--min-size WxH] [--grid WxH] [--name 名前]",
                              (argument("path", "空のフォルダか、まだないフォルダ", metavar="PATH"),
                               argument("--mode", "解像度の種類", choices=["fixed", "variable"], required=True),
                               argument("--size", "解像度", type=size, required=True, metavar="WxH"),
                               argument("--min-size", "最小の広さ。variable だけで使う", type=size, metavar="WxH"),
                               argument("--grid", "グリッドの大きさ。省くと、1 ピクセル単位とする", type=size, metavar="WxH"),
                               argument("--name", "表示名", default="", metavar="名前"), DRY_RUN)),
    "apply": Command("一括操作を適用する", apply, "--input FILE",
                     (*CHANGE, argument("--input", "操作列の JSON。- は標準入力", required=True, metavar="FILE"),
                      argument("--message", "保存の履歴に付ける説明", default="", metavar="TEXT"))),
    "undo": Command("保存を 1 つ元に戻す", step(True), "", CHANGE),
    "redo": Command("元に戻した保存を 1 つやり直す", step(False), "", CHANGE),
    "work": Command("AI の作業の開始と終了を画面に伝え、その間の画面の操作を止める", declare_work, "begin TEXT | end | status",
                    (PROJECT, argument("action", "begin、end、status", choices=["begin", "end", "status"], metavar="動作"),
                     argument("text", "画面に示す、作業の内容。200 文字まで", nargs="?", metavar="TEXT"))),
}
