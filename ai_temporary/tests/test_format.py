"""データ形式の読み書き。"""

from pathlib import Path
import re
import runpy

import pytest

from scene_flow_master.adapters import json_io
from scene_flow_master.core import forms

ROOT = Path(__file__).resolve().parents[2]
TEXT = (ROOT / "documents/03-DataFormat.md").read_text("utf-8")
RECT = {"sizeDelta": [1, 1]}


def examples():
    """文書の例。断片は、入れ物になる文書に入れる。"""
    for raw in re.findall(r"```json\n(.*?)```", TEXT, re.S):
        data = json_io.parse(raw.encode())
        if data.get("type") in json_io.kinds():
            yield data
        elif "selections" in data:
            yield dict(type="SceneFlowProject", formatVersion=1, name="例", resolution=dict(mode="Fixed", size=[384, 216]), font=dict(asset="Main", size=12), **data)
        elif "action" in data:
            yield dict(type="Screen", formatVersion=1, triggers=[dict(id="A", event="Shown", actions=[data])])
        elif "key" in data:
            yield dict(type="Screen", formatVersion=1, elements=[dict(id="A", type="Label", rect=RECT, data=data)])
        elif "stateMachine" in data:
            yield dict(type="Screen", formatVersion=1, **data)
        elif "enter" in data:
            yield dict(type="Screen", formatVersion=1, tweens=data)
        else:
            yield dict(type="Screen", formatVersion=1, elements=[data])


EXAMPLES = list(examples())


def test_all_examples_are_found():
    assert len(EXAMPLES) == TEXT.count("```json") == 22


@pytest.mark.parametrize("data", EXAMPLES, ids=lambda data: data["type"])
def test_examples_round_trip(data):
    kind, problems = data["type"], []
    assert json_io.check(kind, data, problems.append), [item.diagnostic() for item in problems]
    full = json_io.filled(kind, data)
    raw = forms.encode(json_io.canonical(kind, data))
    again = json_io.load(raw, kind, problems.append)
    # 省略した項目を補えば、元と同じ内容になる
    assert json_io.filled(kind, again) == full
    # 正式な書式は、何度書いても、補ってから書いても変わらない
    assert forms.encode(json_io.canonical(kind, again)) == raw == forms.encode(json_io.canonical(kind, full))
    assert raw.endswith(b"\n") and b"\r" not in raw and not raw.startswith(b"\xef\xbb\xbf")
    assert not re.search(rb"^ ", raw, re.M)


def test_example_values_are_kept():
    """例に書いた値は、既定値と同じものを除いて、書き出した後もすべて残る。"""
    def compare(before, after, path=""):
        if isinstance(before, dict):
            for key, value in before.items():
                compare(value, after[key], f"{path}.{key}")
        elif isinstance(before, list):
            assert len(before) == len(after), path
            for index, value in enumerate(before):
                compare(value, after[index], f"{path}[{index}]")
        else:
            assert before == after, path
    for data in EXAMPLES:
        kind = data["type"]
        raw = forms.encode(json_io.canonical(kind, data))
        compare(data, json_io.filled(kind, json_io.parse(raw)))


def test_colors_and_numbers_are_canonical():
    data = json_io.parse(b'{"type":"Screen","formatVersion":1,"background":"#abcdef",'
                         b'"tweens":{"enter":[{"property":"opacity","value":0.50,"duration":1.0}]}}')
    text = forms.encode(json_io.canonical("Screen", data)).decode()
    assert '"#FFABCDEF"' in text and '"value": 0.5,' in text and '"duration": 1 ' in text


@pytest.mark.parametrize("raw, code", [
    (b'\xef\xbb\xbf{"type":"Screen","formatVersion":1}', "INVALID_JSON"),
    ('{"type":"Screen","formatVersion":1,"name":"あ"}'.encode("cp932"), "INVALID_JSON"),
    (b'{"type":"Screen","type":"Screen","formatVersion":1}', "INVALID_JSON"),
    (b'{"type":"Screen","formatVersion":1,"memo":NaN}', "INVALID_JSON"),
    (b'{"type":"Screen","formatVersion":1', "INVALID_JSON"), (b"[]", "INVALID_VALUE"),
    (b'{"type":"Layout","formatVersion":1}', "INVALID_VALUE"), (b'{"type":"Screen","formatVersion":2}', "UNSUPPORTED_VERSION"),
    (b'{"type":"Screen"}', "INVALID_VALUE"), (b'{"type":"Screen","formatVersion":true}', "INVALID_VALUE"),
])
def test_broken_documents(raw, code):
    problems = []
    assert json_io.load(raw, "Screen", problems.append) is None
    assert {item.code for item in problems} == {code}


def test_schema_files_are_up_to_date():
    """tools/make_schema.py を直したら、作り直す。"""
    for name, raw in runpy.run_path(str(ROOT / "tools/make_schema.py"))["files"]():
        assert (ROOT / "scene_flow_master/schema" / name).read_bytes().replace(b"\r\n", b"\n") == raw, name


def test_schema_covers_documented_names():
    """文書の表にある項目名が、すべて Schema にある。"""
    known = set()

    def walk(part):
        if isinstance(part, dict):
            known.update(part.get("properties", {}))
            for value in part.values():
                if isinstance(value, str):
                    known.add(value)
                walk(value)
        elif isinstance(part, list):
            known.update(value for value in part if isinstance(value, str))
            for value in part:
                walk(value)
    for kind in json_io.kinds():
        walk(json_io.schema(kind))
    for line in TEXT[TEXT.index("## 3."):].splitlines():
        if line.startswith("| `"):
            for word in re.findall(r"`([A-Za-z][\w.]*)`", line):
                for name in word.split("."):
                    assert name in known | {"null", "true", "false"}, (name, line)
