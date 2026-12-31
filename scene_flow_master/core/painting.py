"""部品の画像を作り、重ねる。documents/02-Specification.md 第 4.6 節。

部品の画像は、文字も含めてここで作る。GUI は同じ画像を Qt で重ね、CLI は compose で重ねる。
画像の座標は、部品の左上を原点とし、Y は下を正とする。
"""

from dataclasses import dataclass
import math

from PIL import Image, ImageChops, ImageDraw

from . import guiding, icons, layout, showing, text
from .looks import rgba
from .stage import BAR

CLEAR = (0, 0, 0, 0)
# 入力欄とプルダウンの、文字の内側の余白
INSET = 4
FAINT = 0.3
PLACEHOLDERS = dict(Sprite="スプライト", Video="動画", Model3D="3D モデル", Other="ランタイムの表示")
RESIZE = dict(Nearest=Image.Resampling.NEAREST, Linear=Image.Resampling.BILINEAR)


@dataclass
class Picture:
    """1 枚の画像。left と top は、部品の左上から見た位置。"""

    image: Image.Image
    left: int = 0
    top: int = 0


def faded(color, amount):
    return *color[:3], round(color[3] * amount)


def tinted(image, color):
    return image if color == (255, 255, 255, 255) else ImageChops.multiply(image, Image.new("RGBA", image.size, color))


def solid(mask, color):
    """形を、1 色で塗った画像にする。"""
    image = Image.new("RGBA", mask.size, (*color[:3], 0))
    image.putalpha(mask if color[3] == 255 else mask.point(lambda value: value * color[3] // 255))
    return image


def stamp(canvas, image, x, y):
    """範囲の外にはみ出してもよい alpha_composite。"""
    left, top = max(0, -x), max(0, -y)
    right, bottom = min(image.width, canvas.width - x), min(image.height, canvas.height - y)
    if right > left and bottom > top:
        whole = (left, top, right, bottom) == (0, 0, *image.size)
        canvas.alpha_composite(image if whole else image.crop((left, top, right, bottom)), (x + left, y + top))


def sliced(image, size, border, method):
    """9 スライス。四隅は大きさを変えず、収まらないときだけ縮める。border は左、下、右、上。"""
    left, bottom, right, top = (round(float(value)) for value in border)
    left, top = min(left, image.width), min(top, image.height)
    right, bottom = min(right, image.width - left), min(bottom, image.height - top)
    across, down = min(1, size[0] / max(1, left + right)), min(1, size[1] / max(1, top + bottom))
    xs = 0, left, image.width - right, image.width
    ys = 0, top, image.height - bottom, image.height
    us = 0, round(left * across), size[0] - round(right * across), size[0]
    vs = 0, round(top * down), size[1] - round(bottom * down), size[1]
    result = Image.new("RGBA", size, CLEAR)
    for row in range(3):
        for column in range(3):
            source, wide, high = (xs[column], ys[row], xs[column + 1], ys[row + 1]), us[column + 1] - us[column], vs[row + 1] - vs[row]
            if source[2] > source[0] and source[3] > source[1] and wide > 0 and high > 0:
                result.paste(image.crop(source).resize((wide, high), method), (us[column], vs[row]))
    return result


def fitted(image, size, fit, border, method):
    """表示方法に従って、size の画像にする。"""
    if fit == "Slice" and border:
        return sliced(image, size, border, method)
    if fit in ("Stretch", "Slice"):
        return image.resize(size, method)
    result = Image.new("RGBA", size, CLEAR)
    if fit == "Tile":
        # 左下から並べる
        for y in range(size[1] - image.height, -image.height, -image.height):
            for x in range(0, size[0], image.width):
                stamp(result, image, x, y)
        return result
    ratios = size[0] / image.width, size[1] / image.height
    ratio = min(ratios) if fit == "Contain" else max(ratios)
    wide, high = max(1, round(image.width * ratio)), max(1, round(image.height * ratio))
    stamp(result, image.resize((wide, high), method), (size[0] - wide) // 2, (size[1] - high) // 2)
    return result


def _arrow(high):
    """左上を指す矢印。4 倍の大きさで描いて縮め、縁を滑らかにする。"""
    unit = high * 4 / 20
    points = [(x * unit, y * unit) for x, y in ((1, 1), (1, 17), (5, 13.5), (7.5, 19), (10, 18), (7.5, 12.5), (13, 12.5))]
    image = Image.new("RGBA", (round(14 * unit), high * 4), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.polygon(points, fill=(255, 255, 255, 255))
    draw.line([*points, points[0]], fill=(16, 16, 16, 255), width=max(4, round(unit * 1.5)), joint="curve")
    return image.resize((max(1, image.width // 4), high), Image.Resampling.LANCZOS)


class Painter:
    """read は素材の ID から内容を、open_image は素材の ID から RGBA の画像を返す関数。letters は、入力ガイドアイコンの文字に使うフォント。

    輪郭を滑らかにするかは、プロジェクトの既定のフォントに合わせる。ビットマップ系なら、点の形を保つ。
    """

    def __init__(self, model, read, open_image, letters):
        self.model, self.open_image, self.letters = model, open_image, letters
        self.fonts = text.Fonts(model, read)
        assets = model.assets.data["assets"]
        font = assets.get(model.project.data["font"]["asset"], {})
        self.smooth = font.get("render", "Smooth") == "Smooth"
        self._cache = {}

    # ---- 形

    def _shape(self, size, radius, kind="rectangle"):
        """塗りつぶす形。角の丸みは、大きさの半分までとする。"""
        many = 4 if self.smooth and (radius or kind != "rectangle") else 1
        wide, high = size[0] * many, size[1] * many
        mask = Image.new("L", (wide, high))
        draw = ImageDraw.Draw(mask)
        if kind == "ellipse":
            draw.ellipse((0, 0, wide - 1, high - 1), fill=255)
        elif kind == "triangle":
            draw.polygon([(0, 0), (wide - 1, 0), ((wide - 1) / 2, high - 1)], fill=255)
        else:
            draw.rounded_rectangle((0, 0, wide - 1, high - 1), min(float(radius) * many, wide / 2, high / 2), fill=255)
        return mask if many == 1 else mask.resize(size, Image.Resampling.BOX)

    def _box(self, size, color, border, width, radius, kind="rectangle"):
        """塗りと枠。枠は、内側に描く。"""
        result = Image.new("RGBA", size, CLEAR)
        width = min(round(float(width)), (min(size) + 1) // 2)
        outer = self._shape(size, radius, kind)
        if color[3]:
            result.alpha_composite(solid(outer, color))
        if width > 0 and border[3]:
            inner = size[0] - 2 * width, size[1] - 2 * width
            ring = outer.copy()
            if min(inner) > 0:
                hole = Image.new("L", size)
                hole.paste(self._shape(inner, max(0, float(radius) - width), kind), (width, width))
                ring = ImageChops.subtract(outer, hole)
            result.alpha_composite(solid(ring, border))
        return result

    def _asset(self, name, size, fit="Slice", tint="#FFFFFFFF"):
        """素材の画像を size にする。読めなければ None。"""
        item = self.model.assets.data["assets"].get(name)
        if name is None or item is None or item["kind"] != "Image" or min(size) < 1:
            return None
        return tinted(fitted(self.open_image(name), size, fit, item["border"], RESIZE[item["filter"]]), rgba(tint))

    def _once(self, key, make):
        """作った画像を使い続ける。GUI は、同じ画像なら描き直さずに済む。"""
        if key not in self._cache:
            # 状態が少しずつ変わる間に、画像が増え続けないようにする
            if len(self._cache) > 4000:
                self._cache.clear()
            self._cache[key] = make()
        return self._cache[key]

    def _sheet(self, size, color):
        """1 色の画像。"""
        return self._once(("sheet", size, color), lambda: Image.new("RGBA", size, color))

    # ---- 部品

    def picture(self, node):
        """部品の画像。描くものがなければ None。同じ内容なら、作り直さない。"""
        size = tuple(max(0, round(value)) for value in node.size)
        content = {key: value for key, value in node.element.items()
                   if key not in ("id", "memo", "rect", "children", "interactions", "navigation", "tweens", "data", "styleOverrides", "opacity")}
        return self._once(repr((size, node.look, content)), lambda: self._paint(node.element, node.look, size))

    def _paint(self, element, shape, size):
        base = Image.new("RGBA", size, CLEAR)
        if min(size) < 1:
            return None
        base.alpha_composite(self._box(size, rgba(shape["background"]), CLEAR, 0, shape["cornerRadius"]))
        image = self._asset(shape["image"], size, tint=shape["tint"])
        if image:
            base.alpha_composite(image)
        words = getattr(self, "_" + element["type"].lower(), lambda *args: None)(base, element, shape, size)
        base.alpha_composite(self._box(size, CLEAR, rgba(shape["borderColor"]), shape["borderWidth"], shape["cornerRadius"]))
        return self._written(base, words, shape) if words else Picture(base)

    def _written(self, base, words, shape):
        """文を重ねる。はみ出した文が入るように、画像を広げる。"""
        value, box, amount = words
        face, lines, _ = self.placed(value, box)
        masks = [(mask, x - side, y) for line, x, y in lines if line.strip() for mask, side in [face.mask(line, float(value["letterSpacing"]))]]
        if not masks:
            return Picture(base)
        sheet = Image.new("L", base.size)
        left = top = 0
        if value["overflow"] != "Clip":
            masks = [(mask.crop(found), x + found[0], y + found[1]) for mask, x, y in masks if (found := mask.getbbox())]
            left, top = min(0, *(x for _, x, _ in masks), 0), min(0, *(y for _, _, y in masks), 0)
            right = max(base.width, *(x + mask.width for mask, x, _ in masks), 0)
            bottom = max(base.height, *(y + mask.height for mask, _, y in masks), 0)
            sheet = Image.new("L", (right - left, bottom - top))
        for mask, x, y in masks:
            sheet.paste(255, (x - left, y - top), mask)
        if value["overflow"] == "Clip":
            keep = Image.new("L", base.size)
            keep.paste(255, tuple(round(v) for v in (box[0], box[1], box[0] + max(0, box[2]), box[1] + max(0, box[3]))))
            sheet = ImageChops.multiply(sheet, keep)
        result = Image.new("RGBA", sheet.size, CLEAR)
        result.paste(base, (-left, -top))
        result.alpha_composite(solid(sheet, faded(rgba(shape["textColor"]), amount)))
        return Picture(result, left, top)

    def placed(self, value, box):
        face = self.fonts.face(*self.fonts.named(value["font"], value["size"]))
        lines, over = text.place(face, value, box)
        return face, lines, over

    def words(self, element, size):
        """部品が表示する文、置く範囲（左、上、幅、高さ）、濃さ。なければ None。"""
        kind = element["type"]
        if kind in ("Label", "Button", "TabButton", "Placeholder"):
            value = element["text"]
            if kind == "Placeholder" and not value["value"]:
                value = value | dict(value=element["name"] or PLACEHOLDERS[element["content"]])
            return value, self._inside(value, 0, size), 1
        if kind in ("CheckBox", "RadioButton"):
            side = min(size)
            return element["text"], self._inside(element["text"], side + INSET, size), 1
        if kind == "TextInput":
            shown = "●" * len(element["value"]) if element["inputType"] == "Password" else element["value"]
            many = element["multiline"]
            return self._plain(shown or element["hint"], many), (INSET, INSET if many else 0, size[0] - 2 * INSET, size[1] - (2 * INSET if many else 0)), 1 if shown else 0.5
        if kind == "DropDown":
            shown = next((item["text"] for item in element["options"] if item["id"] == element["selected"]), "")
            return self._plain(shown), (INSET, 0, size[0] - 2 * INSET - size[1], size[1]), 1
        return None

    @staticmethod
    def _inside(value, start, size):
        left, bottom, right, top = (float(item) for item in value["padding"])
        return start + left, top, size[0] - start - left - right, size[1] - top - bottom

    @staticmethod
    def _plain(value, many=False):
        return dict(value=value, font=None, size=None, align="Left", verticalAlign="Top" if many else "Middle", wrap=many, overflow="Clip",
                    lineSpacing=0, letterSpacing=0, padding=[0, 0, 0, 0])

    def _label(self, base, element, shape, size):
        return self.words(element, size)

    _button = _tabbutton = _label

    def _image(self, base, element, shape, size):
        image = self._asset(element["image"], size, element["fit"], element["tint"])
        if image:
            base.alpha_composite(image)

    def guide(self, name, height):
        """入力ガイドアイコンの図柄。差し替える素材があれば、それを使う。"""
        item = self.model.assets.data["assets"].get(guiding.PREFIX + name)
        if item and item["kind"] == "Image":
            return self.open_image(guiding.PREFIX + name)
        return self._once(("guide", name, height), lambda: icons.draw(name, height, not self.smooth, self.letters))

    def _inputguide(self, base, element, shape, size):
        """縦横比を保ち、中央に置く。ドット絵の図柄は、収まる限り、整数倍だけにする。"""
        name = element.get("icon")
        if name is None:
            return
        wide, high = icons.size_of(name, not self.smooth)
        ratio = min(size[0] / wide, size[1] / high)
        image = self.guide(name, max(1, round(high * ratio)))
        if image.width > size[0] or image.height > size[1] or guiding.PREFIX + name in self.model.assets.data["assets"]:
            image = fitted(image, size, "Contain", None, Image.Resampling.LANCZOS if self.smooth else Image.Resampling.NEAREST)
        image = tinted(image, rgba(shape["tint"]))
        if element.get("faint"):
            image = image.copy()
            image.putalpha(image.getchannel("A").point(lambda value: round(value * guiding.FAINT)))
        stamp(base, image, (size[0] - image.width) // 2, (size[1] - image.height) // 2)

    def _placeholder(self, base, element, shape, size):
        color = faded(rgba(shape["textColor"]), 0.5)
        lines = Image.new("L", size)
        draw = ImageDraw.Draw(lines)
        draw.line((0, 0, size[0] - 1, size[1] - 1), fill=90)
        draw.line((0, size[1] - 1, size[0] - 1, 0), fill=90)
        base.alpha_composite(Image.new("RGBA", size, (128, 128, 128, 80)))
        base.alpha_composite(solid(lines, color))
        base.alpha_composite(self._box(size, CLEAR, color, 1, 0))
        return self.words(element, size)

    def _checkbox(self, base, element, shape, size, kind="rectangle"):
        """左端の正方形に印を描き、右に文を置く。"""
        side, color = min(size), rgba(shape["fillColor"])
        y = (size[1] - side) // 2
        chosen = element.get("checked", element.get("selected"))
        mark = self._asset(shape["markImage"], (side, side))
        stamp(base, self._box((side, side), CLEAR, color, max(1, side // 12), 0, kind), 0, y)
        if chosen and mark:
            stamp(base, mark, 0, y)
        elif chosen:
            gap = max(2, side // 4)
            if side > 2 * gap:
                stamp(base, self._box((side - 2 * gap,) * 2, color, CLEAR, 0, 0, kind), gap, y + gap)
        return self.words(element, size)

    def _radiobutton(self, base, element, shape, size):
        return self._checkbox(base, element, shape, size, "ellipse")

    def _bar(self, base, element, shape, size, handle):
        """満ちた部分。横は左から、縦は下から満ちる。handle は、つまみの大きさ。"""
        across = element["direction"] == "Horizontal"
        low, high = float(element["min"]), float(element["max"])
        ratio = min(1, max(0, (float(element["value"]) - low) / (high - low)))
        long, short = size if across else size[::-1]
        grip = handle[0 if across else 1] if handle else 0
        filled = round(grip / 2 + (long - grip) * ratio)
        # つまみのある溝は、画像がなければ細く描く
        thick = max(1, short // 3) if handle and not shape["fillImage"] else short
        at = (short - thick) // 2
        color = rgba(shape["fillColor"])

        def part(length):
            box = (0, at, length, at + thick) if across else (at, long - length, at + thick, long)
            return box, (box[2] - box[0], box[3] - box[1])
        if not shape["image"] and not rgba(shape["background"])[3]:
            box, area = part(long)
            stamp(base, self._box(area, faded(color, FAINT), CLEAR, 0, shape["cornerRadius"]), *box[:2])
        if filled > 0:
            box, area = part(filled)
            image = self._asset(shape["fillImage"], area, tint=shape["fillColor"]) or self._box(area, color, CLEAR, 0, shape["cornerRadius"])
            stamp(base, image, *box[:2])
        return filled

    def _progressbar(self, base, element, shape, size):
        self._bar(base, element, shape, size, None)

    def _slider(self, base, element, shape, size):
        across = element["direction"] == "Horizontal"
        handle = [max(1, round(float(value))) for value in element["handleSize"]] if element["handleSize"] else (min(size),) * 2
        middle = self._bar(base, element, shape, size, handle)
        x, y = (middle, size[1] / 2) if across else (size[0] / 2, size[1] - middle)
        image = self._asset(shape["markImage"], tuple(handle)) or self._box(tuple(handle), rgba(shape["fillColor"]), CLEAR, 0, shape["cornerRadius"])
        stamp(base, image, round(x - handle[0] / 2), round(y - handle[1] / 2))

    def _textinput(self, base, element, shape, size):
        return self.words(element, size)

    def _dropdown(self, base, element, shape, size):
        """右端の正方形に、矢印を描く。"""
        side = min(size)
        mark = self._asset(shape["markImage"], (side, side))
        if mark:
            stamp(base, mark, size[0] - side, (size[1] - side) // 2)
        else:
            wide, high = max(3, side // 2 | 1), max(2, side // 4)
            stamp(base, solid(self._shape((wide, high), 0, "triangle"), rgba(shape["textColor"])),
                  size[0] - side + (side - wide) // 2, (size[1] - high) // 2)
        return self.words(element, size)

    # ---- カーソル

    def cursor(self, node):
        """コンソール操作用のカーソル。画像がなければ、何も描かない。"""
        shape = self.model.project.data["cursor"]["focus"]
        if shape["image"] is None:
            return
        if shape["fit"] == "Frame":
            left, bottom, right, top = (float(value) for value in shape["padding"])
            size = round(node.size[0] + left + right), round(node.size[1] + bottom + top)
            image = self._once(("cursor", shape["image"], size), lambda: self._asset(shape["image"], size))
            if image:
                yield image, layout.multiply(node.matrix, (1.0, 0.0, 0.0, 1.0, -left, -bottom)), 1.0, (), ()
            return
        image = self.open_image(shape["image"])
        x, y = layout.apply(node.matrix, [float(share) * size for share, size in zip(shape["anchor"], node.size)])
        x += float(shape["offset"][0]) - float(shape["pivot"][0]) * image.width
        y += float(shape["offset"][1]) - float(shape["pivot"][1]) * image.height
        yield image, (1.0, 0.0, 0.0, 1.0, x, y), 1.0, (), ()

    def pointer(self, point):
        """ポインター専用のカーソル。画像がなければ、何も描かない。"""
        shape = self.model.project.data["cursor"]["pointer"]
        if shape["image"] is not None:
            image = self.open_image(shape["image"])
            at = [value - float(share) * size for value, share, size in zip(point, shape["hotspot"], image.size)]
            yield image, (1.0, 0.0, 0.0, 1.0, *at), 1.0, (), ()

    def plain_pointer(self, point, area):
        """左スティックで動かす、ソフトウェアポインター。画像がなければ、矢印を描く。"""
        cursor = self.model.project.data["cursor"]
        if cursor["stick"]["image"] is not None:
            image, spot = self.open_image(cursor["stick"]["image"]), cursor["pointer"]["hotspot"]
        else:
            high = max(12, round(area[1] / 24))
            image, spot = self._once(("arrow", high), lambda: _arrow(high)), (0, 1)
        at = [value - float(share) * size for value, share, size in zip(point, spot, image.size)]
        yield image, (1.0, 0.0, 0.0, 1.0, *at), 1.0, (), ()

    # ---- 重ねる

    def fill(self, area, color, opacity=1.0):
        """画面の全体を覆う 1 色。"""
        return self._sheet(tuple(area), rgba(color)), layout.IDENTITY, opacity, (), ()

    def popup(self, node, index, area):
        """開いたプルダウンの一覧。"""
        bottom, row, rows = showing.popup_box(node, area)
        options, top = node.element["options"], showing.first_row(index, rows, len(node.element["options"]))
        size, high = (round(node.size[0]), round(row * rows)), round(row)
        if min(*size, high) < 1:
            return
        key = "popup", size, repr((node.look, options)), index
        base = self._once(key, lambda: self._list(node.look, options, index, top, rows, size, row))
        yield base, layout.multiply(node.matrix, (1.0, 0.0, 0.0, 1.0, 0.0, float(bottom))), 1.0, (), ()

    def _list(self, shape, options, index, top, rows, size, row):
        high = round(row)
        base = self._box(size, (32, 32, 32, 255), CLEAR, 0, 0)
        base.alpha_composite(self._box(size, rgba(shape["background"]), CLEAR, 0, 0))
        image = self._asset(shape["image"], size, tint=shape["tint"])
        if image:
            base.alpha_composite(image)
        for line in range(rows):
            y = round(row * line)
            if top + line == index:
                stamp(base, Image.new("RGBA", (size[0], high), faded(rgba(shape["fillColor"]), FAINT)), 0, y)
            words = self._plain(options[top + line]["text"]), (INSET, 0, size[0] - 2 * INSET, high), 1
            stamp(base, self._written(Image.new("RGBA", (size[0], high), CLEAR), words, shape).image, 0, y)
        base.alpha_composite(self._box(size, CLEAR, rgba(shape["textColor"]), 1, 0))
        return base

    def items(self, stage, matrix=layout.IDENTITY, opacity=1.0, colors=()):
        """描く順の (画像, 行列, 不透明度, 切り抜き, 掛ける色)。行列は、画像の左下を原点とする。"""
        for node in stage.nodes:
            yield from self._items(node, matrix, opacity, colors)

    def _items(self, node, matrix, opacity, colors):
        at = layout.multiply(matrix, node.matrix)
        clips = tuple((layout.multiply(matrix, clip), size) for clip, size in node.clips)
        found = self.picture(node)
        if found:
            low = node.size[1] - found.top - found.image.height
            yield found.image, layout.multiply(at, (1.0, 0.0, 0.0, 1.0, float(found.left), low)), opacity * node.opacity, clips, colors + node.colors
        for child in node.children:
            yield from self._items(child, matrix, opacity, colors)
        for image, x, y in self._scroll_bars(node):
            yield image, layout.multiply(at, (1.0, 0.0, 0.0, 1.0, x, y)), opacity * node.opacity, clips, colors + node.colors

    def _scroll_bars(self, node):
        """内容がはみ出す向きだけに、今の範囲を示す棒を、右と下の端に描く。"""
        element = node.element
        if node.content is None or not element["showScrollBar"]:
            return
        ways = (element["direction"] == "Horizontal", element["direction"] == "Vertical") if element["type"] == "ListView" \
            else (element["horizontal"], element["vertical"])
        color = faded(rgba(node.look["fillColor"]), 0.6)
        for axis, used in enumerate(ways):
            size, whole = node.size[axis], node.content[axis]
            if used and whole > size + 0.01 and size >= 1 and node.size[1 - axis] >= BAR:
                length, start = max(BAR, round(size * size / whole)), node.offset[axis] / whole * size
                if axis == 0:
                    yield self._sheet((length, BAR), color), start, 0.0
                else:
                    yield self._sheet((BAR, length), color), node.size[0] - BAR, size - start - length

    def image(self, area, items):
        """items を順に重ねた画像。"""
        canvas = Image.new("RGBA", area, CLEAR)
        for item in items:
            self.draw(canvas, item)
        return canvas

    def draw(self, canvas, item):
        """1 枚を、canvas に重ねる。"""
        image, matrix, opacity, clips, colors = item
        for color in colors:
            image = tinted(image, rgba(color))
        x = y = None
        if layout.plain(matrix):
            x, y = math.floor(matrix[4] + 0.5), canvas.height - math.floor(matrix[5] + 0.5) - image.height
        else:
            placed = self._transformed(canvas, image, matrix)
            if placed is None:
                return
            image, x, y = placed
        if clips or opacity < 1:
            image = image.copy()
            alpha = image.getchannel("A")
            if opacity < 1:
                alpha = alpha.point(lambda value: round(value * opacity))
            for clip, size in clips:
                keep = Image.new("L", image.size)
                points = [(px - x, canvas.height - py - y) for px, py in layout.corners(clip, size)]
                if layout.plain(clip):
                    left, bottom, right, top = (round(value) for value in (points[0][0], points[0][1], points[2][0], points[2][1]))
                    keep.paste(255, (left, top, max(left, right), max(top, bottom)))
                else:
                    ImageDraw.Draw(keep).polygon(points, fill=255)
                alpha = ImageChops.multiply(alpha, keep)
            image.putalpha(alpha)
        stamp(canvas, image, x, y)

    def _transformed(self, canvas, image, matrix):
        """回転と拡大をした画像と、置く位置。"""
        left, bottom, right, top = layout.bounds(matrix, image.size)
        x0, x1 = max(0, math.floor(left)), min(canvas.width, math.ceil(right))
        y0, y1 = max(0, math.floor(canvas.height - top)), min(canvas.height, math.ceil(canvas.height - bottom))
        back = layout.inverse(matrix)
        if back is None or x1 <= x0 or y1 <= y0:
            return None
        a, b, c, d, e, f = back
        # 出力の画素（左上が原点）から、元の画像の画素（左上が原点）を求める
        high = canvas.height
        values = (a, -c, a * x0 + c * (high - y0) + e, -b, d, image.height - (b * x0 + d * (high - y0) + f))
        method = Image.Resampling.BILINEAR if self.smooth else Image.Resampling.NEAREST
        # 端がにじむときに切れないよう、周りに 1 画素の余白を付ける
        padded = Image.new("RGBA", (image.width + 2, image.height + 2), CLEAR)
        padded.paste(image, (1, 1))
        shifted = (*values[:2], values[2] + 1, *values[3:5], values[5] + 1)
        return padded.transform((x1 - x0, y1 - y0), Image.Transform.AFFINE, shifted, method), x0, y0
