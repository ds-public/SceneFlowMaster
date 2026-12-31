"""入力ガイドアイコンの図柄。documents/02-Specification.md 第 5.6 節。

図柄は、画像を持たずにここで描く。滑らかな図柄は 64 を高さとする座標で描いて縮め、ドット絵の図柄は高さ 16 の点で描く。
名前は「機器_キーかボタン」とする。
"""

from functools import lru_cache
from io import BytesIO
import math

from PIL import Image, ImageChops, ImageDraw, ImageFont

PADS = ("Xbox", "DualShock4", "DualSense", "Switch")
FACES = ("South", "East", "West", "North")
WAYS = ("Up", "Down", "Left", "Right")
SHOULDERS = ("LeftShoulder", "RightShoulder", "LeftTrigger", "RightTrigger")
BUTTONS = (*FACES, *SHOULDERS, "Start", "Select", *(f"DPad{way}" for way in WAYS), "DPad", "LeftStick", "RightStick")
WORDS = dict(Enter="Enter", Space="Space", Escape="Esc", Tab="Tab", Backspace="Back", Delete="Del", Insert="Ins", Home="Home", End="End",
             PageUp="PgUp", PageDown="PgDn", Shift="Shift", Control="Ctrl", Alt="Alt")
KEYS = (*(chr(code) for code in range(65, 91)), *map(str, range(10)), *(f"F{number}" for number in range(1, 13)), *WAYS, *WORDS, "Arrows", "WASD")
MICE = ("Left", "Right", "Move", "Wheel")
NAMES = (*(f"Mouse_{name}" for name in MICE), *(f"Key_{name}" for name in KEYS), *(f"{pad}_{name}" for pad in PADS for name in BUTTONS))

# 図柄の高さ
HIGH, LOW = 64, 16
MANY = 4
CLEAR = (0, 0, 0, 0)
EDGE, BODY, RIM, INK, DIM, GLOW = (16, 20, 30, 255), (44, 52, 70, 255), (150, 164, 190, 255), (246, 248, 252, 255), (104, 116, 140, 255), (255, 190, 60, 255)
GREEN, RED, BLUE, YELLOW, PINK = (122, 214, 104, 255), (255, 110, 100, 255), (104, 176, 255, 255), (255, 212, 84, 255), (240, 146, 206, 255)
LETTERS = dict(Xbox=dict(South=("A", GREEN), East=("B", RED), West=("X", BLUE), North=("Y", YELLOW)),
               Switch=dict(South=("B", INK), East=("A", INK), West=("Y", INK), North=("X", INK)))
SHAPES = dict(South=("Cross", BLUE), East=("Circle", RED), West=("Square", PINK), North=("Triangle", GREEN))
SIDES = dict(Xbox=("LB", "RB", "LT", "RT"), DualShock4=("L1", "R1", "L2", "R2"), DualSense=("L1", "R1", "L2", "R2"), Switch=("L", "R", "ZL", "ZR"))

# 小さい図柄の文字。高さ 5 の点を、行ごとに書く
TINY = {name: rows.split("/") for name, rows in {
    "A": ".#./#.#/###/#.#/#.#", "B": "##./#.#/##./#.#/##.", "C": ".##/#../#../#../.##", "D": "##./#.#/#.#/#.#/##.", "E": "###/#../##./#../###",
    "F": "###/#../##./#../#..", "G": ".##/#../#.#/#.#/.##", "H": "#.#/#.#/###/#.#/#.#", "I": "###/.#./.#./.#./###", "J": "..#/..#/..#/#.#/.#.",
    "K": "#.#/#.#/##./#.#/#.#", "L": "#../#../#../#../###", "M": "#...#/##.##/#.#.#/#...#/#...#", "N": "#..#/##.#/#.##/#..#/#..#",
    "O": "###/#.#/#.#/#.#/###", "P": "##./#.#/##./#../#..", "Q": "###/#.#/#.#/###/..#", "R": "##./#.#/##./#.#/#.#", "S": ".##/#../.#./..#/##.",
    "T": "###/.#./.#./.#./.#.", "U": "#.#/#.#/#.#/#.#/###", "V": "#.#/#.#/#.#/#.#/.#.", "W": "#...#/#...#/#.#.#/##.##/#...#", "X": "#.#/#.#/.#./#.#/#.#",
    "Y": "#.#/#.#/.#./.#./.#.", "Z": "###/..#/.#./#../###", "0": "###/#.#/#.#/#.#/###", "1": ".#./##./.#./.#./###", "2": "##./..#/.#./#../###",
    "3": "##./..#/.#./..#/##.", "4": "#.#/#.#/###/..#/..#", "5": "###/#../##./..#/##.", "6": ".##/#../###/#.#/###", "7": "###/..#/..#/.#./.#.",
    "8": "###/#.#/###/#.#/###", "9": "###/#.#/###/..#/##."}.items()}
# 1 文字のキーに使う、高さ 7 の点
TALL = {name: rows.split("/") for name, rows in {
    "A": ".###./#...#/#...#/#####/#...#/#...#/#...#", "B": "####./#...#/#...#/####./#...#/#...#/####.", "C": ".###./#...#/#..../#..../#..../#...#/.###.",
    "D": "####./#...#/#...#/#...#/#...#/#...#/####.", "E": "#####/#..../#..../####./#..../#..../#####", "F": "#####/#..../#..../####./#..../#..../#....",
    "G": ".###./#...#/#..../#.###/#...#/#...#/.###.", "H": "#...#/#...#/#...#/#####/#...#/#...#/#...#", "I": "###/.#./.#./.#./.#./.#./###",
    "J": "..###/...#./...#./...#./...#./#..#./.##..", "K": "#...#/#..#./#.#../##.../#.#../#..#./#...#", "L": "#..../#..../#..../#..../#..../#..../#####",
    "M": "#...#/##.##/#.#.#/#.#.#/#...#/#...#/#...#", "N": "#...#/##..#/#.#.#/#..##/#...#/#...#/#...#", "O": ".###./#...#/#...#/#...#/#...#/#...#/.###.",
    "P": "####./#...#/#...#/####./#..../#..../#....", "Q": ".###./#...#/#...#/#...#/#.#.#/#..#./.##.#", "R": "####./#...#/#...#/####./#.#../#..#./#...#",
    "S": ".####/#..../#..../.###./....#/....#/####.", "T": "#####/..#../..#../..#../..#../..#../..#..", "U": "#...#/#...#/#...#/#...#/#...#/#...#/.###.",
    "V": "#...#/#...#/#...#/#...#/#...#/.#.#./..#..", "W": "#...#/#...#/#...#/#.#.#/#.#.#/##.##/#...#", "X": "#...#/#...#/.#.#./..#../.#.#./#...#/#...#",
    "Y": "#...#/#...#/.#.#./..#../..#../..#../..#..", "Z": "#####/....#/...#./..#../.#.../#..../#####", "0": ".###./#...#/#..##/#.#.#/##..#/#...#/.###.",
    "1": ".#./##./.#./.#./.#./.#./###", "2": ".###./#...#/....#/...#./..#../.#.../#####", "3": "####./....#/....#/.###./....#/....#/####.",
    "4": "...#./..##./.#.#./#..#./#####/...#./...#.", "5": "#####/#..../####./....#/....#/#...#/.###.", "6": ".###./#..../#..../####./#...#/#...#/.###.",
    "7": "#####/....#/...#./..#../..#../..#../..#..", "8": ".###./#...#/#...#/.###./#...#/#...#/.###.", "9": ".###./#...#/#...#/.####/....#/....#/.###.",
    "Up": "..#../.###./#.#.#/..#../..#../..#../..#..", "Down": "..#../..#../..#../..#../#.#.#/.###./..#..", "Left": "..#..../.#...../#######/.#...../..#....",
    "Right": "....#../.....#./#######/.....#./....#..", "Cross": "#.....#/.#...#./..#.#../...#.../..#.#../.#...#./#.....#",
    "Circle": "..###../.#...#./#.....#/#.....#/#.....#/.#...#./..###..", "Square": "#######/#.....#/#.....#/#.....#/#.....#/#.....#/#######",
    "Triangle": "...#.../...#.../..#.#../..#.#../.#...#./.#...#./#######"}.items()}


def size_of(name, pixel):
    """もとの大きさ。語を書いたキーだけを、横長にする。"""
    high = LOW if pixel else HIGH
    device, _, part = name.partition("_")
    return (high * 3 // 2 if device == "Key" and part in (*WORDS, "Arrows", "WASD", "F10", "F11", "F12") else high), high


def draw(name, height, pixel, letters):
    """図柄の画像。letters は、滑らかな図柄の文字に使うフォントの内容。ドット絵では、height を 16 の倍数に切り下げる。"""
    if pixel:
        times = max(1, height // LOW)
        image = _pixel(name)
        return image.resize((image.width * times, image.height * times), Image.Resampling.NEAREST)
    wide, high = size_of(name, False)
    sheet = _Smooth(wide, letters)
    getattr(sheet, _way(name))(*name.split("_"))
    return sheet.image.resize((max(1, round(wide * height / high)), height), Image.Resampling.LANCZOS)


def _way(name):
    """描き方。"""
    device, _, part = name.partition("_")
    if device in ("Mouse", "Key"):
        return "group" if part in ("Arrows", "WASD") else device.lower()
    return "face" if part in FACES else "shoulder" if part in SHOULDERS else "cross" if part.startswith("DPad") else "stick" if part.endswith("Stick") else "small"


@lru_cache(maxsize=None)
def _font(letters, size):
    return ImageFont.truetype(BytesIO(letters), size)


class _Smooth:
    """高さ 64 の座標で描く。"""

    def __init__(self, wide, letters):
        self.wide, self.letters = wide, letters
        self.image = Image.new("RGBA", (wide * MANY, HIGH * MANY), CLEAR)
        self.pen = ImageDraw.Draw(self.image)

    @staticmethod
    def _at(values):
        return [value * MANY for value in values]

    def box(self, area, radius, fill, line=None, width=0, corners=None):
        self.pen.rounded_rectangle(self._at(area), radius * MANY, fill, line, round(width * MANY), corners=corners)

    def disc(self, x, y, radius, fill, line=None, width=0):
        self.pen.ellipse(self._at((x - radius, y - radius, x + radius, y + radius)), fill, line, round(width * MANY))

    def line(self, points, color, width, closed=False):
        """角と端を丸めた線。"""
        points = [tuple(self._at(point)) for point in points]
        points += points[:1] if closed else []
        self.pen.line(points, color, round(width * MANY))
        half = width * MANY / 2
        for x, y in points:
            self.pen.ellipse((x - half, y - half, x + half, y + half), color)

    def shape(self, points, color):
        self.pen.polygon([tuple(self._at(point)) for point in points], color)

    def words(self, text, x, y, high, wide, color=INK):
        """中央を合わせて文字を置く。広さに収まらなければ、小さくする。"""
        size, bold = high * MANY, 0
        while True:
            font, bold = _font(self.letters, round(size)), max(1, round(size / 22))
            left, top, right, bottom = font.getbbox(text, stroke_width=bold)
            if right - left <= wide * MANY:
                break
            size *= 0.95
        # 高さは、文字によらず大文字に合わせる
        _, up, _, down = font.getbbox("H")
        self.pen.text((x * MANY - (left + right) / 2, y * MANY - (up + down) / 2), text, color, font, stroke_width=bold, stroke_fill=color)

    def arrow(self, way, x, y, size, color, width):
        turn = dict(Up=(0, -1), Down=(0, 1), Left=(-1, 0), Right=(1, 0))[way]

        def point(along, across):
            return x + turn[0] * along - turn[1] * across, y + turn[1] * along + turn[0] * across
        self.line([point(-size, 0), point(size, 0)], color, width)
        self.line([point(size * 0.1, -size * 0.8), point(size, 0), point(size * 0.1, size * 0.8)], color, width)

    # ---- 図柄

    def cap(self, x, y, wide, high, radius=11, lip=8):
        """キーの台と、少し高い天面。"""
        self.box((x, y, x + wide, y + high), radius, EDGE, RIM, 2.5)
        self.box((x + 2.5, y + 2.5, x + wide - 2.5, y + high - lip), radius - 2.5, BODY)

    def key(self, _, part):
        self.cap(2, 3, self.wide - 4, 58)
        x, y = self.wide / 2, 29.5
        if part in WAYS:
            self.arrow(part, x, y, 13, INK, 5)
        else:
            self.words(WORDS.get(part, part), x, y, 40 if len(part) == 1 else 32, self.wide - 20)

    def group(self, _, part):
        """方向の 4 つのキー。"""
        for way, x, y in (("Up", 34, 3), ("Left", 5, 33), ("Down", 34, 33), ("Right", 63, 33)):
            self.cap(x, y, 28, 28, 7, 5)
            if part == "Arrows":
                self.arrow(way, x + 14, y + 12.5, 6, INK, 3)
            else:
                self.words(dict(zip(WAYS, "WSAD"))[way], x + 14, y + 12.5, 19, 20)

    def mouse(self, _, part):
        center = 25 if part == "Wheel" else 32
        left, right, top, bottom = center - 17, center + 17, 4, 60
        self.box((left, top, right, bottom), 17, BODY)
        if part in ("Left", "Right"):
            side = (left, top, center, 29) if part == "Left" else (center, top, right, 29)
            self._fill(((left, top, right, bottom), 17, None), (side, 0, None), GLOW)
        self.box((left, top, right, bottom), 17, None, RIM, 3)
        self.line([(left + 2, 29), (right - 2, 29)], RIM, 2.5)
        self.line([(center, top + 2), (center, 29)], RIM, 2.5)
        self.box((center - 4, 11, center + 4, 24), 4, GLOW if part == "Wheel" else EDGE, RIM, 2)
        if part == "Move":
            for way, x, y in (("Up", 32, 37), ("Down", 32, 53), ("Left", 24, 45), ("Right", 40, 45)):
                turn = dict(Up=((-4, 1), (4, 1), (0, -4)), Down=((-4, -1), (4, -1), (0, 4)), Left=((1, -4), (1, 4), (-4, 0)), Right=((-1, -4), (-1, 4), (4, 0)))[way]
                self.shape([(x + a, y + b) for a, b in turn], GLOW)
        elif part == "Wheel":
            self.shape([(46, 26), (60, 26), (53, 14)], GLOW)
            self.shape([(46, 38), (60, 38), (53, 50)], GLOW)

    def face(self, pad, part):
        mark, color = LETTERS[pad][part] if pad in LETTERS else SHAPES[part]
        self.disc(32, 32, 30, EDGE, RIM, 2.5)
        self.disc(32, 31, 25, BODY)
        if pad in LETTERS:
            return self.words(mark, 32, 31, 40, 40, color)
        if mark == "Circle":
            self.disc(32, 31, 14, None, color, 5)
        elif mark == "Cross":
            self.line([(21, 20), (43, 42)], color, 5)
            self.line([(43, 20), (21, 42)], color, 5)
        elif mark == "Square":
            self.line([(20, 19), (44, 19), (44, 43), (20, 43)], color, 5, True)
        else:
            self.line([(32, 16), (46.5, 40), (17.5, 40)], color, 5, True)
        return None

    def shoulder(self, pad, part):
        """上のボタンは横長、下のボタンは縦に長い形。外側の上の角を大きく丸める。"""
        left, trigger = part.startswith("Left"), part.endswith("Trigger")
        x0, y0, x1, y1 = (7, 3, 57, 61) if trigger else (3, 13, 61, 51)
        for inset, lip, color in ((0, 0, RIM), (2.5, 0, EDGE), (2.5, 6, BODY)):
            area = x0 + inset, y0 + inset, x1 - inset, y1 - inset - lip
            self._fill((area, (22 if trigger else 17) - inset, (left, not left, False, False)), (area, 8 - inset, (not left, left, True, True)), color)
        self.words(SIDES[pad][SHOULDERS.index(part)], 32, 31 if trigger else 29.5, 32, 38 if trigger else 44)

    def _fill(self, first, second, color):
        """2 つの (範囲, 丸み, 丸める角) の、重なる所を塗る。"""
        masks = []
        for area, radius, corners in (first, second):
            mask = Image.new("L", self.image.size)
            ImageDraw.Draw(mask).rounded_rectangle(self._at(area), radius * MANY, 255, corners=corners)
            masks.append(mask)
        self.image.paste(color, (0, 0), ImageChops.darker(*masks))

    def cross(self, _, part):
        way = part.removeprefix("DPad")
        for grow, color in ((0, RIM), (2.5, BODY)):
            self.box((22 + grow, 3 + grow, 42 - grow, 61 - grow), 6 - grow, color)
            self.box((3 + grow, 22 + grow, 61 - grow, 42 - grow), 6 - grow, color)
        self.disc(32, 32, 5, EDGE)
        for name, x, y in (("Up", 32, 13), ("Down", 32, 51), ("Left", 13, 32), ("Right", 51, 32)):
            chosen = way in ("", name)
            if chosen and way:
                self.box(dict(Up=(24.5, 5.5, 39.5, 23), Down=(24.5, 41, 39.5, 58.5), Left=(5.5, 24.5, 23, 39.5), Right=(41, 24.5, 58.5, 39.5))[name], 3.5, GLOW)
            turn = dict(Up=((-5, 3), (5, 3), (0, -4)), Down=((-5, -3), (5, -3), (0, 4)), Left=((3, -5), (3, 5), (-4, 0)), Right=((-3, -5), (-3, 5), (4, 0)))[name]
            self.shape([(x + a, y + b) for a, b in turn], EDGE if chosen and way else INK if chosen else DIM)

    def stick(self, _, part):
        """上から見たスティック。周りに、倒す向きを示す。"""
        for turn in range(4):
            angle = turn * math.pi / 2
            self.shape([(32 + math.cos(angle + side) * far, 32 + math.sin(angle + side) * far) for side, far in ((0, 31.5), (0.24, 25.5), (-0.24, 25.5))], GLOW)
        self.disc(32, 32, 23.5, EDGE, RIM, 2.5)
        self.disc(32, 31, 18, BODY, DIM, 1.5)
        self.words(part[0], 32, 31, 27, 24)

    def small(self, pad, part):
        """スタートとセレクトの位置のボタン。"""
        start = part == "Start"
        if pad in ("Xbox", "Switch"):
            self.disc(32, 32, 25, EDGE, RIM, 2.5)
            self.disc(32, 31, 20, BODY)
        if pad == "Switch":
            self.line([(22, 31), (42, 31)], INK, 5)
            if start:
                self.line([(32, 21), (32, 41)], INK, 5)
        elif pad == "Xbox" and start:
            for y in (23, 31, 39):
                self.line([(22, y), (42, y)], INK, 3.5)
        elif pad == "Xbox":
            self.box((20, 20, 36, 32), 2, None, INK, 3)
            self.box((27, 28, 44, 41), 2, BODY, INK, 3)
        elif pad == "DualShock4":
            self.words("OPTIONS" if start else "SHARE", 32, 12, 17, 60)
            self.box((22, 23, 42, 61), 10, EDGE, RIM, 2.5)
            self.box((25.5, 26.5, 38.5, 55), 6.5, BODY)
        else:
            # 上に付いた印と、斜めの小さいボタン
            self.box((22, 25, 42, 61), 10, EDGE, RIM, 2.5)
            self.box((25.5, 28.5, 38.5, 55), 6.5, BODY)
            if start:
                for y in (4, 11, 18):
                    self.line([(22, y), (42, y)], INK, 3)
            else:
                for points in (((32, 3), (32, 17)), ((18, 7), (24, 18)), ((46, 7), (40, 18))):
                    self.line(points, INK, 3.5)


# ---- ドット絵

def _stamp(image, rows, x, y, color):
    for down, row in enumerate(rows):
        for across, dot in enumerate(row):
            if dot == "#":
                image.putpixel((x + across, y + down), color)


def _write(image, text, middle, y, color=INK):
    """小さい文字の列を、中央を合わせて置く。"""
    glyphs = [TINY[char] for char in text]
    x = round(middle - (sum(len(rows[0]) + 1 for rows in glyphs) - 1) / 2)
    for rows in glyphs:
        _stamp(image, rows, x, y, color)
        x += len(rows[0]) + 1


def _mark(image, name, x, y, color=INK):
    """大きい文字か印を、中央を合わせて置く。"""
    rows = TALL[name]
    _stamp(image, rows, x - len(rows[0]) // 2, y - len(rows) // 2, color)


def _pixel(name):
    """高さ 16 の図柄。"""
    device, _, part = name.partition("_")
    image = Image.new("RGBA", size_of(name, True), CLEAR)
    pen, wide = ImageDraw.Draw(image), image.width
    way = _way(name)
    if way == "key":
        pen.rounded_rectangle((0, 1, wide - 1, 15), 2, EDGE, RIM)
        pen.rectangle((1, 2, wide - 2, 12), BODY)
        if part in TALL:
            _mark(image, part, wide // 2 - (len(TALL[part][0]) % 2 == 0), 7)
        else:
            _write(image, WORDS.get(part, part).upper(), wide / 2, 5)
    elif way == "group":
        for key, x, y in (("Up", 8, 0), ("Left", 1, 8), ("Down", 8, 8), ("Right", 15, 8)):
            pen.rectangle((x, y, x + 7, y + 7), BODY, RIM)
            if part == "WASD":
                rows = TINY[dict(zip(WAYS, "WSAD"))[key]]
                _stamp(image, rows, x + (1 if len(rows[0]) > 3 else 2), y + 1, INK)
            else:
                _stamp(image, dict(Up=("..", ".##.", "####"), Down=("####", ".##."), Left=("..#", ".##", ".##", "..#"), Right=("#..", "##.", "##.", "#.."))[key],
                       x + 2, y + (2 if key in ("Left", "Right") else 2 if key == "Up" else 3), INK)
    elif way == "mouse":
        left = 1 if part == "Wheel" else 3
        pen.rounded_rectangle((left, 0, left + 10, 15), 4, BODY, RIM)
        if part in ("Left", "Right"):
            x = left + 1 if part == "Left" else left + 6
            pen.rectangle((x, 2, x + 3, 6), GLOW)
            pen.point([(x + 1 + step, 1) for step in range(3)] if part == "Left" else [(x + step, 1) for step in range(3)], GLOW)
        pen.line((left + 1, 7, left + 9, 7), RIM)
        pen.line((left + 5, 1, left + 5, 6), GLOW if part == "Wheel" else RIM)
        if part == "Move":
            _stamp(image, ("..#..", ".....", "#...#", ".....", "..#.."), left + 3, 9, GLOW)
        elif part == "Wheel":
            pen.rectangle((left + 4, 2, left + 6, 5), GLOW)
            _stamp(image, (".#.", "###"), 13, 4, GLOW)
            _stamp(image, ("###", ".#."), 13, 9, GLOW)
    elif way == "face":
        mark, color = LETTERS[device][part] if device in LETTERS else SHAPES[part]
        pen.ellipse((0, 0, 15, 15), BODY, RIM)
        if device in LETTERS:
            _stamp(image, TALL[mark], 5, 4, color)
        else:
            _stamp(image, TALL[mark], 4, 4 if mark != "Triangle" else 3, color)
    elif way == "shoulder":
        left, trigger = part.startswith("Left"), part.endswith("Trigger")
        top, bottom = (0, 15) if trigger else (3, 13)
        pen.rounded_rectangle((0, top, 15, bottom), 5 if trigger else 4, BODY, RIM, corners=(left, not left, False, False))
        _write(image, SIDES[device][SHOULDERS.index(part)], 8, top + (6 if trigger else 3))
    elif way == "cross":
        chosen = part.removeprefix("DPad")
        for grow, color in ((0, RIM), (1, BODY)):
            pen.rectangle((5 + grow, grow, 10 - grow, 15 - grow), color)
            pen.rectangle((grow, 5 + grow, 15 - grow, 10 - grow), color)
        for key, box in dict(Up=(6, 1, 9, 5), Down=(6, 10, 9, 14), Left=(1, 6, 5, 9), Right=(10, 6, 14, 9)).items():
            if chosen == key:
                pen.rectangle(box, GLOW)
            elif not chosen:
                x, y = dict(Up=(7, 2), Down=(7, 12), Left=(2, 7), Right=(12, 7))[key]
                pen.rectangle((x, y, x + 1, y + 1), INK)
    elif way == "stick":
        pen.ellipse((2, 2, 13, 13), BODY, RIM)
        for x, y, w, h in ((7, 0, 1, 0), (7, 15, 1, 0), (0, 7, 0, 1), (15, 7, 0, 1)):
            pen.rectangle((x, y, x + w, y + h), GLOW)
        _stamp(image, TINY[part[0]], 7, 5, INK)
    else:
        start = part == "Start"
        if device in ("Xbox", "Switch"):
            pen.ellipse((1, 1, 14, 14), BODY, RIM)
        else:
            pen.rounded_rectangle((5, 7, 10, 15), 2, BODY, RIM)
        if device == "Switch":
            pen.rectangle((4, 7, 11, 8), INK)
            if start:
                pen.rectangle((7, 4, 8, 11), INK)
        elif device == "Xbox" and start:
            for y in (5, 7, 9):
                pen.line((5, y, 10, y), INK)
        elif device == "Xbox":
            pen.rectangle((4, 4, 8, 8), None, INK)
            pen.rectangle((7, 7, 11, 10), BODY, INK)
        elif device == "DualShock4":
            _write(image, "OPT" if start else "SHR", 8, 0)
        elif start:
            for y in (0, 2, 4):
                pen.line((5, y, 10, y), INK)
        else:
            _stamp(image, ("#..#..#", ".#.#.#.", ".#.#.#."), 4, 1, INK)
    return image
