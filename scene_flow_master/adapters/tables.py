"""TableMaster の出力（Schema.json と .tmb）の読み込み。読むだけで、書き換えない。

形式は、TableMaster の documents/05-BinaryFormat.md に従う。
"""

from functools import lru_cache
from pathlib import Path
import struct
import zlib

from ..core.problem import Problem
from ..core.tables import Table, Tables
from . import json_io
from .files import retry

SCHEMA = "Schema.json"
# 本体の読み方の説明。読み込みには使わず、指示書に含めるためだけに持つ。なくてもよい
GUIDE = "Format.md"
NONE = 0xFFFFFFFF
TYPES = ("bool", "byte", "sbyte", "short", "ushort", "int", "uint", "long", "ulong", "char", "float", "double", "string")
# 格納の形の番号と、struct での表し方
STORED = dict(enumerate("BbHhIiQqfd", 1))
HEAD, TABLE, COLUMN = (struct.Struct(text) for text in ("<4sHBBIIII32sII", "<8I", "<IBBBBIIII"))


def load(root, path):
    """制作プロジェクトからの相対パスにある、テーブル。読めなければ、理由を示す Problem とする。"""
    folder = Path(root) / path
    try:
        schema = _stamped(folder / SCHEMA)
        name = _named(_schema(schema)[0])
        guide = folder / GUIDE
        return _load(schema, _stamped(folder / name), _stamped(guide) if guide.is_file() else None)
    except FileNotFoundError as exc:
        reason = f"{Path(exc.filename).name} がありません。TableMaster で出力してください"
    except OSError as exc:
        reason = f"ファイルを読み込めません。{exc.strerror}"
    except _Broken as exc:
        reason = str(exc)
    raise Problem("TABLES_NOT_FOUND", f"{path} のテーブルを読み込めません。{reason}。", value=path)


def read(root, document):
    """管理ファイルに書いた場所のテーブル。使わないプロジェクトでは None、読めなければ、管理ファイルの場所を付けた Problem を返す。"""
    if not (place := document.data["tables"]):
        return None
    try:
        return load(root, place["path"])
    except Problem as exc:
        return Problem(exc.code, exc.message, **exc.place | dict(file=document.file, path="tables.path"))


class _Broken(Exception):
    """読めない理由。"""


def _stamped(path):
    """パスと、内容が変わったかを調べる印。番号は、短い間に置き換えられたファイルも見分ける。"""
    found = path.stat()
    return path, found.st_mtime_ns, found.st_size, found.st_ino


def parsed(files):
    """指示書の中の、テーブルのファイルの名前と内容から作る。なければ None。"""
    if not files:
        return None
    try:
        schema = _checked(files[SCHEMA])
        name = _named(schema)
        return _made(schema, files[SCHEMA], name, files[name], files.get(GUIDE))
    except KeyError as exc:
        reason = f"{exc.args[0]} がありません"
    except _Broken as exc:
        reason = str(exc)
    raise Problem("TABLES_NOT_FOUND", f"指示書のテーブルを読み込めません。{reason}。")


@lru_cache(maxsize=8)
def _schema(stamped):
    """(確かめた内容, 元のファイルの内容)。"""
    raw = retry(stamped[0].read_bytes)
    return _checked(raw), raw


def _checked(raw):
    """確かめた Schema.json の内容。"""
    try:
        data = json_io.parse(raw)
        if data["type"] != "ExportSchema":
            raise _Broken(f"{SCHEMA} は、TableMaster の出力ではありません")
        if data["formatVersion"] != 1:
            raise _Broken(f"{SCHEMA} の形式の版 {data['formatVersion']} には対応していません")
        for table in data["tables"]:
            # ここで使う項目がそろっていることを、先に確かめる
            names = [(item["name"], item["type"], item["nullable"], item["length"]) for item in table["columns"]]
            if len({name for name, *_ in names}) < len(names) or any(not set(key["columns"]) <= {name for name, *_ in names} or not isinstance(key["name"], str)
                                                                      for key in table["keys"]):
                raise ValueError
            str(table["name"]), str(table["kind"]), str(table["rowMode"])
        str(data["project"]), str(data["target"]), str(data["schemaHash"])
        return data
    except (ValueError, KeyError, TypeError, RecursionError) as exc:
        raise _Broken(f"{SCHEMA} が壊れています") from exc


def _named(data):
    name = data.get("binary")
    if not isinstance(name, str) or not name or Path(name).name != name or ":" in name:
        raise _Broken(f"{SCHEMA} が壊れています")
    return name


@lru_cache(maxsize=4)
def _load(schema, binary, guide):
    """同じファイルは、読み直さない。編集のたびに検証するためである。"""
    return _made(*_schema(schema), binary[0].name, retry(binary[0].read_bytes), guide and retry(guide[0].read_bytes))


def _made(data, text, name, raw, guide):
    try:
        body, count, digest = _body(raw, name)
        if digest != data["schemaHash"]:
            raise _Broken(f"{SCHEMA} と {name} の定義が一致しません。TableMaster で出力し直してください")
        found = _tables(body, count, data["tables"])
    except (struct.error, zlib.error, ValueError, IndexError, MemoryError, OverflowError) as exc:
        raise _Broken(f"{name} が壊れています") from exc
    return Tables(data["project"], data["target"], found, {SCHEMA: text, name: raw} | ({GUIDE: guide} if guide else {}))


def _body(raw, name):
    """圧縮を解いて確かめた本体、テーブルの数、定義のハッシュ。"""
    magic, version, packed, cipher, head, size, whole, crc, digest, count, _ = HEAD.unpack_from(raw)
    if magic != b"TMTB":
        raise _Broken(f"{name} は、TableMaster の出力ではありません")
    if version != 1 or packed > 1 or cipher or head != HEAD.size:
        raise _Broken(f"{name} の形式には対応していません")
    body = raw[head:]
    if len(body) != size:
        raise ValueError
    if packed:
        # 書かれた寸法を超えて広げない
        body = zlib.decompressobj().decompress(body, whole + 1)
    if len(body) != whole or zlib.crc32(body) != crc:
        raise ValueError
    return body, count, digest.hex()


def _tables(body, count, definitions):
    """本体のすべてのテーブル。定義と、数、名前、型が合わなければ ValueError とする。"""
    amount, offsets, texts, directory = struct.unpack_from("<4I", body)
    ends = struct.unpack_from(f"<{amount + 1}I", body, offsets)
    words = [body[texts + start:texts + end].decode() for start, end in zip(ends, ends[1:])]
    if count != len(definitions):
        raise ValueError
    found = {}
    for index, definition in enumerate(definitions):
        name, rows, columns, place, *_ = TABLE.unpack_from(body, directory + index * TABLE.size)
        if words[name] != definition["name"] or columns != len(definition["columns"]):
            raise ValueError
        values = []
        for number, item in enumerate(definition["columns"]):
            title, kind, stored, flags, _, length, at, nulls, _ = COLUMN.unpack_from(body, place + number * COLUMN.size)
            if (words[title], TYPES[kind - 1], bool(flags & 1), length) != (item["name"], item["type"], item["nullable"], item["length"]):
                raise ValueError
            values.append(_column(body, words, item["type"], stored, rows, length, at, nulls))
        names = [item["name"] for item in definition["columns"]]
        found[definition["name"]] = Table(definition, tuple(dict(zip(names, row)) for row in zip(*values)))
    return found


def _column(body, words, type, stored, rows, length, at, nulls):
    """1 つの列の、行ごとの値。配列の列では、行ごとのリストとする。"""
    if stored not in STORED:
        raise ValueError
    amount = rows * (length or 1)
    values = struct.unpack_from(f"<{amount}{STORED[stored]}", body, at)
    if change := dict(bool=bool, char=chr, string=words.__getitem__).get(type):
        values = map(change, values)
    values = list(values)
    if nulls != NONE:
        for index in range(amount):
            if body[nulls + index // 8] >> index % 8 & 1:
                values[index] = None
    return [values[index:index + length] for index in range(0, amount, length)] if length else values
