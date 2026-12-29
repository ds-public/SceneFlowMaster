"""ID の規則。"""

import re

from .problem import Problem

RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"{p}{n}" for p in ("COM", "LPT") for n in range(10))}


def check_id(text, **place):
    """使えない ID なら INVALID_ID とする。"""
    if not isinstance(text, str) or not re.fullmatch("[A-Za-z0-9_-]{1,64}", text):
        raise Problem("INVALID_ID", f"ID は、半角英数字、_、- の 1〜64 文字で指定してください。{text}", value=text, **place)
    if text.upper() in RESERVED:
        raise Problem("INVALID_ID", f"{text} は予約されているため使えません。", value=text, **place)
    return text


def repeated(names):
    """前に出たものと、大文字と小文字の違いを除いて同じになる名前を返す。"""
    seen = set()
    for name in names:
        if name.casefold() in seen:
            yield name
        seen.add(name.casefold())
