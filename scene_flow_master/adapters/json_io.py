"""JSON の厳密な読み取りと、Schema による検査。TileMapMaster の adapters/json_io.py をもとにした。"""

from decimal import Decimal
from functools import cache
import json
from pathlib import Path

from jsonschema import Draft202012Validator, ValidationError, validators

from ..core import forms
from ..core.problem import Problem

FOLDER = Path(__file__).resolve().parents[1] / "schema"


@cache
def kinds():
    return sorted(path.name.removesuffix(".schema.json") for path in FOLDER.glob("*.schema.json"))


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        names = [key for key, _ in pairs]
        raise ValueError(f"項目が重複しています {next(name for name in names if names.count(name) > 1)}")
    return result


def _constant(token):
    raise ValueError(f"{token} は使えません")


def parse(raw):
    """UTF-8（BOM なし）だけを受け付ける。小数は、書かれたとおりの十進数で読む。"""
    return json.loads(raw.decode("utf-8"), object_pairs_hook=_unique, parse_float=Decimal, parse_constant=_constant)


def _decimals(validator, digits, value, schema):
    if isinstance(value, Decimal) and -value.normalize().as_tuple().exponent > digits:
        yield ValidationError(f"小数点以下は {digits} 桁までです")


def _one_of(validator, parts, value, schema):
    """どの定義を使うかを項目の値で決め、その定義の問題だけを示す。"""
    key = schema.get("x-discriminator")
    if "x-present" in schema:
        # 型の誤りは、type で示す
        if isinstance(value, dict):
            yield from validator.descend(value, parts[schema["x-present"] not in value])
    elif key is None:
        yield from Draft202012Validator.VALIDATORS["oneOf"](validator, parts, value, schema)
    elif not isinstance(value, dict):
        yield ValidationError("オブジェクトにしてください")
    else:
        found = dict(zip(schema["x-names"], parts))
        name = value.get(key)
        if isinstance(name, str) and name in found:
            yield from validator.descend(value, found[name])
        else:
            yield ValidationError(f"{key} は {'、'.join(found)} から選んでください", path=[key] if key in value else [])


Validator = validators.extend(Draft202012Validator, {"x-decimals": _decimals, "oneOf": _one_of})


@cache
def schema(kind):
    definition = parse((FOLDER / f"{kind}.schema.json").read_bytes())
    Validator.check_schema(definition)
    return definition


@cache
def _validator(kind):
    return Validator(schema(kind))


def canonical(kind, data):
    return forms.canonical(schema(kind), data)


def filled(kind, data):
    return forms.filled(schema(kind), data)


def check_part(kind, data, path, report, **place):
    """文書のうち、path の値だけを検査する。path は、ID か番号の組。"""
    root, value, part = schema(kind), data, schema(kind)
    for key in path:
        part = forms.resolve(root, part, value)
        if isinstance(value, list):
            part = part["items"]
        else:
            part = part.get("properties", {}).get(key) or part["additionalProperties"]
        value = value[key]
    return _report(_validator(kind).evolve(schema=part).iter_errors(value), data, tuple(path), report, place)


def action(raw, name, report):
    """1 つの動作の JSON を読む。問題があれば report に渡し、None を返す。"""
    try:
        data = parse(raw)
    except (ValueError, RecursionError) as exc:
        report(Problem("INVALID_JSON", f"JSON を読み取れません。{exc}"))
        return None
    if not isinstance(data, dict) or data.get("action") != name:
        report(Problem("INVALID_VALUE", f"action が {name} ではありません。"))
        return None
    root = schema("Screen")
    return data if _report(_validator("Screen").evolve(schema=root["$defs"][f"Action_{name}"]).iter_errors(data), data, (), report, {}) else None


def _explain(error):
    """英語の説明を、利用者向けの日本語に直す。"""
    expected = error.validator_value
    match error.validator:
        case "required":
            return f"必須の項目 {error.message.split(chr(39))[1]} がありません"
        case "additionalProperties":
            extra = sorted(error.instance.keys() - error.schema["properties"].keys())
            return f"仕様にない項目です {'、'.join(extra)}"
        case "type":
            return f"型は {' か '.join(expected if isinstance(expected, list) else [expected])} にしてください"
        case "const":
            return f"値は {expected} にしてください"
        case "enum":
            return f"値は {'、'.join(map(str, expected))} から選んでください"
        case "minimum":
            return f"値は {expected} 以上にしてください"
        case "maximum":
            return f"値は {expected} 以下にしてください"
        case "minItems" | "minLength":
            return f"長さは {expected} 以上にしてください"
        case "maxItems" | "maxLength":
            return f"長さは {expected} 以下にしてください"
        case "uniqueItems":
            return "同じ値が重複しています"
        case "pattern":
            return "ID の書き方が正しくありません" if error.schema.get("x-id") else "書式が正しくありません"
        case "oneOf":
            return "値の書き方が正しくありません" if error.context else error.message
    return error.message


def check(kind, data, report, **place):
    """問題を report に渡し、なければ True を返す。"""
    return _report(_validator(kind).iter_errors(data), data, (), report, place)


def _report(errors, data, base, report, place):
    errors = sorted(errors, key=lambda error: [str(part) for part in error.absolute_path])
    for error in errors:
        spot = place | forms.located(data, (*base, *error.absolute_path))
        code = "INVALID_ID" if error.validator == "pattern" and error.schema.get("x-id") else "INVALID_VALUE"
        simple = not isinstance(error.instance, (dict, list))
        report(Problem(code, _explain(error) + "。", **spot, **(dict(value=error.instance) if simple else {})))
    return not errors


def load(raw, kind, report, **place):
    """解析と検査に通った内容を返す。問題があれば report に渡し、None を返す。"""
    try:
        data = parse(raw)
    except (ValueError, RecursionError) as exc:
        report(Problem("INVALID_JSON", f"JSON を読み取れません。{exc}", **place))
        return None
    if not isinstance(data, dict) or data.get("type") != kind:
        report(Problem("INVALID_VALUE", f"type が {kind} ではありません。", **place))
        return None
    version = data.get("formatVersion")
    if type(version) is int and version != 1:
        report(Problem("UNSUPPORTED_VERSION", f"formatVersion {version} には対応していません。", value=version, **place))
        return None
    if kind == "SceneFlowProject":
        # 以前の形式にあった、グリッドの設定。今は個人用の設定で決めるため、使わない
        data.pop("snap", None)
    return data if check(kind, data, report, **place) else None
