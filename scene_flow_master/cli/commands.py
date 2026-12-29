"""実装済みのコマンドの定義。help と capabilities は、この一覧から作る。"""

from collections.abc import Callable
from dataclasses import dataclass

from .. import VERSION
from ..adapters import json_io
from ..adapters.project import Project, find_project
from ..application import queries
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
    return dict(version=VERSION, commands=sorted(COMMANDS), elements=parts["Element"]["x-names"],
                actions=parts["Actions"]["items"]["x-names"])


def reads(run):
    """プロジェクトを読むコマンド。"""
    def wrapped(args, warnings):
        return run(Project(find_project(args.project)), args, warnings)
    return wrapped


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
}
