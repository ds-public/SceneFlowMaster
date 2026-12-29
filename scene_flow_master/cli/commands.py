"""実装済みのコマンドの定義。help と capabilities は、この一覧から作る。"""

from collections.abc import Callable
from dataclasses import dataclass

from .. import VERSION
from ..core.problem import Problem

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
    return dict(version=VERSION)


def capabilities(args, warnings):
    return dict(version=VERSION, commands=sorted(COMMANDS))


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
    "version": Command("ツールの版を示す", version),
    "capabilities": Command("使えるコマンドの一覧を示す", capabilities),
    "help": Command("使い方を示す", help_text, "[コマンド]",
                    (("topic", dict(nargs="?", metavar="コマンド", help="使い方を調べるコマンド")),)),
}
