"""Schema に沿った、既定値の省略と補完、項目の探索、JSON の書き出し。"""

from decimal import Decimal
import json

# この文字数までの値は、1 行に収める
WIDTH = 110


def resolve(root, schema, value):
    """$ref と oneOf をたどり、value に当てはまる定義を返す。"""
    while True:
        if "$ref" in schema:
            schema = root["$defs"][schema["$ref"].rsplit("/", 1)[1]]
        elif "x-discriminator" in schema:
            schema = schema["oneOf"][schema["x-names"].index(value[schema["x-discriminator"]])]
        elif "x-present" in schema and value is not None:
            schema = schema["oneOf"][schema["x-present"] not in value]
        elif "oneOf" in schema and "x-present" not in schema and value is not None:
            kind = "object" if isinstance(value, dict) else "string"
            schema = next(part for part in schema["oneOf"] if part["type"] == kind)
        else:
            return schema


def color(text):
    """#AARRGGBB の大文字に揃える。"""
    digits = text[1:].upper()
    return "#" + (digits if len(digits) == 8 else "FF" + digits)


def canonical(schema, data):
    """検査済みの値を、項目の順、色、省略の規則を揃えた複製にする。"""
    return _walk(schema, schema, data, False)


def filled(schema, data):
    """省略された項目に、既定値を補った複製を返す。"""
    return _walk(schema, schema, data, True)


def filled_part(root, schema, value):
    """root の中の schema に当てはまる値に、既定値を補った複製を返す。"""
    return _walk(root, schema, value, True)


def _walk(root, schema, value, fill):
    schema = resolve(root, schema, value)
    if value is None:
        return None
    if schema.get("format") == "argb":
        return color(value)
    if isinstance(value, dict):
        result = {}
        for key, part in schema.get("properties", {}).items():
            if key not in value and not (fill and "default" in part):
                continue
            item = _walk(root, part, value.get(key, part.get("default")), fill)
            if not fill and "default" in part and item == _walk(root, part, part["default"], False):
                continue
            result[key] = item
        extra = schema.get("additionalProperties")
        if isinstance(extra, dict):
            result |= {key: _walk(root, extra, item, fill) for key, item in value.items() if key not in result
                       and key not in schema.get("properties", {})}
        return result
    if isinstance(value, list):
        return [_walk(root, schema["items"], item, fill) for item in value]
    return value


def marked(schema, data, mark):
    """独自の項目 mark を持つ値を、(場所, 印の値, 値) で返す。場所は、キーと番号の組。"""
    yield from _marked(schema, schema, data, mark, ())


def _marked(root, schema, value, mark, path):
    schema = resolve(root, schema, value)
    if mark in schema:
        yield path, schema[mark], value
    if isinstance(value, dict):
        properties, extra = schema.get("properties", {}), schema.get("additionalProperties")
        for key, item in value.items():
            if key in properties:
                yield from _marked(root, properties[key], item, mark, (*path, key))
            elif isinstance(extra, dict):
                yield from _marked(root, extra, item, mark, (*path, key))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _marked(root, schema["items"], item, mark, (*path, index))


def joined(path):
    """場所を、a.b[0].c の形の文字列にする。"""
    return "".join(f"[{part}]" if isinstance(part, int) else f".{part}" for part in path).lstrip(".")


def located(data, path):
    """場所を、最も内側の UI 部品と、そこからの位置に直した、診断の項目にする。"""
    path = tuple(path)
    element, rest, value = None, path, data
    for index, part in enumerate(path):
        try:
            value = value[part]
        except (KeyError, IndexError, TypeError):
            break
        inside = part == "root" or (isinstance(part, int) and index and path[index - 1] in ("elements", "children"))
        if inside and isinstance(value, dict) and isinstance(value.get("id"), str):
            element, rest = value["id"], path[index + 1:]
    return ({} if element is None else dict(element=element)) | (dict(path=joined(rest)) if rest else {})


def encode(data):
    """タブ、LF、末尾改行の UTF-8 にする。"""
    return (_write(data, "", True) + "\n").encode()


def _inline(value):
    if isinstance(value, Decimal):
        # 指数の表記と、余分な 0 を避ける
        return format(value.normalize(), "f") if value else "0"
    if isinstance(value, dict) and value:
        return "{ " + ", ".join(f"{json.dumps(k, ensure_ascii=False)}: {_inline(v)}" for k, v in value.items()) + " }"
    if isinstance(value, list) and value:
        parts = ", ".join(map(_inline, value))
        return f"[ {parts} ]" if any(isinstance(v, (dict, list)) for v in value) else f"[{parts}]"
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def _write(value, indent, top=False):
    line = _inline(value)
    if not isinstance(value, (dict, list)) or not value or (len(line) <= WIDTH and not top):
        return line
    inner = indent + "\t"
    if isinstance(value, dict):
        parts = [f"{json.dumps(k, ensure_ascii=False)}: {_write(v, inner)}" for k, v in value.items()]
        return "{\n" + ",\n".join(inner + part for part in parts) + f"\n{indent}}}"
    return "[\n" + ",\n".join(inner + _write(item, inner) for item in value) + f"\n{indent}]"
