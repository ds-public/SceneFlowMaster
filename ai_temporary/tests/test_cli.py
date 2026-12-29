import json
from pathlib import Path
import re

from jsonschema import Draft202012Validator
import pytest

import scene_flow_master
from scene_flow_master.cli import execute, run
from scene_flow_master.cli.commands import COMMANDS
from scene_flow_master.core.problem import EXIT_CODES

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = json.loads((ROOT / "scene_flow_master/schema/CommandResult.schema.json").read_text("utf-8"))


@pytest.mark.parametrize("argv, code", [
    (["version"], 0), (["capabilities"], 0), (["help"], 0), (["help", "version"], 0), (["version", "--help"], 0),
    ([], 0), (["--help"], 0), (["bogus"], 2), (["help", "bogus"], 2), (["version", "--bogus"], 2),
    (["--bogus"], 2), (["version", "--pretty"], 2),
])
def test_responses(argv, code):
    result = execute(argv)
    Draft202012Validator(SCHEMA).validate(result)
    assert result["exitCode"] == code and result["success"] == (code == 0)


def test_capabilities_lists_only_implemented_commands():
    data = execute(["capabilities"])["data"]
    assert data["version"] == scene_flow_master.VERSION and data["commands"] == sorted(COMMANDS)
    assert len(data["elements"]) == 15 and len(data["actions"]) == 12


def test_json_is_the_only_output(capsys):
    assert run(["bogus", "--json"]) == 2
    out = capsys.readouterr().out
    assert out.count("\n") == 1 and json.loads(out)["errors"][0]["value"] == "bogus"


def test_exit_codes_match_document():
    """終了コードの表と、仕様書の検証のコードが、実装とずれないようにする。"""
    text = (ROOT / "documents/04-CliSpecification.md").read_text("utf-8")
    table = text[text.index("| 番号 | 意味 |"):text.index("## 7.")]
    found = {}
    for line in table.splitlines():
        if match := re.match(r"\| (\d+) \|", line):
            found |= dict.fromkeys(re.findall(r"`([A-Z_]+)`", line), int(match[1]))
    text = (ROOT / "documents/02-Specification.md").read_text("utf-8")
    for line in text[text.index("## 12."):text.index("## 13.")].splitlines():
        if line.startswith(("| 形式の誤り | `", "| エラー | `")):
            found |= dict.fromkeys(re.findall(r"`([A-Z_]+)`", line), 3)
    assert found == EXIT_CODES
