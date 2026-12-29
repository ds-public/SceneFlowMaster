"""文字の配置と、文字の形。どの環境でも同じ結果になるよう、すべて Pillow で求める。"""

from functools import lru_cache
from io import BytesIO
import math
import struct

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .problem import Problem

ELLIPSIS = "…"
# 行の先頭に置かない文字と、行の末尾に置かない文字
NOT_FIRST = set("、。，．・：；？！゛゜ヽヾゝゞ々ー’”）〕］｝〉》」』】°′″℃ぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮヵヶ,.:;?!)]}%")
NOT_LAST = set("‘“（〔［｛〈《「『【([{")
# ビットマップ系の文字を、点の中心から読み取るための倍率
DOTS = 16


def supported(raw):
    """フォントが持つ文字の番号。cmap の形式 4 と 12 を読む。"""
    start = struct.unpack_from(">I", raw, 12)[0] if raw[:4] == b"ttcf" else 0
    tables = {raw[at:at + 4]: struct.unpack_from(">I", raw, at + 8)[0]
              for at in range(start + 12, start + 12 + 16 * struct.unpack_from(">H", raw, start + 4)[0], 16)}
    base, found = tables[b"cmap"], set()
    for index in range(struct.unpack_from(">H", raw, base + 2)[0]):
        platform, encoding, offset = struct.unpack_from(">HHI", raw, base + 4 + 8 * index)
        at = base + offset
        kind = struct.unpack_from(">H", raw, at)[0]
        if platform not in (0, 3) or (platform, encoding) == (3, 0):
            continue
        if kind == 12:
            for group in range(struct.unpack_from(">I", raw, at + 12)[0]):
                first, last, _ = struct.unpack_from(">III", raw, at + 16 + 12 * group)
                found.update(range(first, last + 1))
        elif kind == 4:
            count = struct.unpack_from(">H", raw, at + 6)[0] // 2
            ends, starts, deltas, offsets = (at + 14 + 2 * count * n + (2 if n else 0) for n in range(4))
            for part in range(count):
                last, first = (struct.unpack_from(">H", raw, base_at + 2 * part)[0] for base_at in (ends, starts))
                delta, jump = (struct.unpack_from(">H", raw, base_at + 2 * part)[0] for base_at in (deltas, offsets))
                for code in range(first, last + 1 if last < 0xFFFF else last):
                    where = offsets + 2 * part + jump + 2 * (code - first)
                    glyph = code + delta if not jump else struct.unpack_from(">H", raw, where)[0] and 1
                    if glyph & 0xFFFF:
                        found.add(code)
    return frozenset(found)


class Face:
    """1 つのフォントの、1 つの大きさ。"""

    def __init__(self, raw, size, base=None):
        self.scale = max(1, round(size / base)) if base else 0
        self.font = ImageFont.truetype(BytesIO(raw), base * DOTS if base else size, layout_engine=ImageFont.Layout.BASIC)
        ascent, descent = self.font.getmetrics()
        if base:
            # 点の並びは、基準線を境に揃う
            self.dots = math.ceil(ascent / DOTS), math.ceil(descent / DOTS)
            ascent, descent = (value * self.scale for value in self.dots)
        self.ascent, self.height = ascent, ascent + descent
        self._glyphs = {}

    def advance(self, text, spacing=0):
        """文の幅。"""
        width = sum(self._glyph(char)[1] for char in text) if self.scale else self.font.getlength(text)
        return width + spacing * max(0, len(text) - 1)

    def _glyph(self, char):
        """ビットマップ系の 1 文字の、点の並び、幅、左へのはみ出し。"""
        if char not in self._glyphs:
            width = round(self.font.getlength(char) / DOTS)
            side, rows = 4, sum(self.dots)
            image = Image.new("L", ((width + 2 * side) * DOTS, rows * DOTS))
            ImageDraw.Draw(image).text((side * DOTS, self.dots[0] * DOTS), char, font=self.font, fill=255, anchor="ls")
            dots = np.asarray(image)[DOTS // 2::DOTS, DOTS // 2::DOTS] > 127
            self._glyphs[char] = np.kron(dots, np.ones((self.scale, self.scale), bool)), width * self.scale, side * self.scale
        return self._glyphs[char]

    def mask(self, text, spacing=0):
        """文の形と、左へのはみ出し。"""
        side = max(8, self.height)
        width = math.ceil(self.advance(text, spacing)) + 2 * side
        if self.scale:
            canvas, x = np.zeros((self.height, max(width, 1)), np.uint8), side
            for char in text:
                dots, step, left = self._glyph(char)
                begin, at = max(0, x - left), max(0, left - x)
                part = canvas[:, begin:begin + dots.shape[1] - at]
                part[dots[:, at:at + part.shape[1]]] = 255
                x += step + round(spacing)
            return Image.fromarray(canvas), side
        image = Image.new("L", (width, self.height))
        draw = ImageDraw.Draw(image)
        if spacing:
            for index, char in enumerate(text):
                draw.text((side + round(self.advance(text[:index]) + spacing * index), self.ascent), char, font=self.font, fill=255, anchor="ls")
        else:
            draw.text((side, self.ascent), text, font=self.font, fill=255, anchor="ls")
        return image, side


def _words(line):
    """折り返せる単位に分ける。英数字は語を保ち、句読点などは前の文字に、開く括弧は次の文字に付ける。"""
    found, word = [], ""
    for char in line:
        latin = char.isascii() and not char.isspace()
        joined = word and (char in NOT_FIRST or word[-1] in NOT_LAST or (latin and word[-1].isascii() and not word[-1].isspace())
                           or (char.isspace() and not word[-1].isspace()))
        if word and not joined:
            found.append(word)
            word = ""
        word += char
    return found + [word] if word else found


def wrap(face, line, width, spacing=0):
    """1 行を、幅に収まるように分ける。"""
    lines, now = [], ""
    for word in _words(line):
        if now and face.advance((now + word).rstrip(), spacing) > width:
            lines.append(now.rstrip())
            now = ""
        # 1 語が幅を超えるときは、文字の間で分ける
        while len(word) > 1 and face.advance(word.rstrip(), spacing) > width:
            count = 1
            while count < len(word) - 1 and face.advance(word[:count + 1], spacing) <= width:
                count += 1
            lines.append(word[:count])
            word = word[count:]
        now += word
    return [*lines, now.rstrip()] if now or not lines else lines


def shorten(face, line, width, spacing=0, force=False):
    """収まらない行の末尾を … にする。"""
    if not force and face.advance(line, spacing) <= width:
        return line
    while line and face.advance(line + ELLIPSIS, spacing) > width:
        line = line[:-1]
    return line + ELLIPSIS


def place(face, text, box):
    """文を box（左、上、幅、高さ。Y は下が正）に置く。(行の一覧, はみ出したか) を返す。行は (文, 左, 上)。"""
    left, top, width, height = box
    spacing, gap = float(text["letterSpacing"]), float(text["lineSpacing"])
    lines = text["value"].split("\n")
    if text["wrap"]:
        lines = [part for line in lines for part in wrap(face, line, width, spacing)]
    step = face.height + gap
    total = face.height + step * (len(lines) - 1)
    over = total > height + 0.01 or any(face.advance(line, spacing) > width + 0.01 for line in lines)
    if over and text["overflow"] == "Ellipsis":
        room = max(1, int((height - face.height) // step) + 1) if step > 0 else len(lines)
        cut = len(lines) > room
        lines = [shorten(face, line, width, spacing) for line in lines[:room]]
        if cut:
            lines[-1] = shorten(face, lines[-1].removesuffix(ELLIPSIS), width, spacing, True)
        total = face.height + step * (len(lines) - 1)
    y = top + (height - total) * dict(Top=0, Middle=0.5, Bottom=1)[text["verticalAlign"]]
    share = dict(Left=0, Center=0.5, Right=1)[text["align"]]
    # 端数は切り捨てて、行ごとのずれをなくす
    return [(line, math.floor(left + (width - face.advance(line, spacing)) * share), math.floor(y + step * index))
            for index, line in enumerate(lines)], over


class Fonts:
    """素材のフォント。read は、素材の ID から内容を読む関数。"""

    def __init__(self, model, read):
        self.model, self.read = model, read
        self.face = lru_cache(maxsize=None)(self._face)
        self.characters = lru_cache(maxsize=None)(self._characters)

    def named(self, font, size):
        """部品の指定から、フォントの ID と大きさを決める。省いたものは、プロジェクトの設定を使う。"""
        default = self.model.project.data["font"]
        return font or default["asset"], float(size or default["size"])

    def _asset(self, name):
        item = self.model.assets.data["assets"].get(name)
        if item is None or item["kind"] != "Font":
            raise Problem("UNKNOWN_ID", f"フォント {name} は存在しません。", value=name)
        return item

    def _characters(self, name):
        self._asset(name)
        try:
            return supported(self.read(name))
        except (struct.error, KeyError, IndexError) as exc:
            raise Problem("INVALID_ASSET", f"フォント {name} を読み込めません。", value=name) from exc

    def _face(self, name, size):
        item = self._asset(name)
        try:
            return Face(self.read(name), size, item["baseSize"] if item["render"] == "Bitmap" else None)
        except (OSError, ValueError) as exc:
            raise Problem("INVALID_ASSET", f"フォント {name} を読み込めません。{exc}", value=name) from exc
