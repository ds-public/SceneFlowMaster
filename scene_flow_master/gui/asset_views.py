"""選んだ素材の表示。画像、フォント、音。"""

from io import BytesIO
import math
import struct

from PIL import Image
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from ..adapters import images
from ..core.problem import Problem
from . import theme
from .compositor import converted
from .fields import Choice, Line, Real
from .flow_inspector import button
from .widgets import plain

ZOOMS = ((0, "全体"), (1, "1 倍"), (2, "2 倍"), (4, "4 倍"), (8, "8 倍"), (16, "16 倍"))
SMOOTH_SIZES = (12, 16, 20, 24, 32, 48, 64, 96)
WORDS = "あいうえお 漢字 ABC abc 0123"
NEAR = 5


def checker(painter, rect, size=8):
    """透明な所が分かるように、市松模様で塗る。"""
    first, second = QColor("#8A8F98"), QColor("#6E737C")
    tile = QPixmap(size * 2, size * 2)
    tile.fill(first)
    with QPainter(tile) as inner:
        inner.fillRect(0, 0, size, size, second)
        inner.fillRect(size, size, size, size, second)
    painter.drawTiledPixmap(rect.toRect(), tile)


class ImageCanvas(QWidget):
    """画像と、9 スライスの線。線のドラッグの間は仮の位置を示し、放したときに知らせる。"""

    # 左、下、右、上
    changed = Signal(object)

    def __init__(self):
        super().__init__(mouseTracking=True)
        self.image, self.border, self.zoom, self.smooth, self.drag = None, None, 0, False, None
        self.setToolTip("画像です。9 スライスの線は、ドラッグで動かせます")

    def show_image(self, image, border, smooth):
        self.image, self.border, self.smooth, self.drag = image, border and [float(value) for value in border], smooth, None
        self.fit()

    def fit(self):
        if self.image and self.zoom:
            self.setMinimumSize(self.image.width() * self.zoom + 16, self.image.height() * self.zoom + 16)
        else:
            self.setMinimumSize(QSize(40, 40))
        self.updateGeometry()
        self.update()

    def frame(self):
        """画像を示す範囲。"""
        wide, high = self.image.width(), self.image.height()
        scale = self.zoom or min((self.width() - 16) / wide, (self.height() - 16) / high)
        if not self.zoom and scale >= 1:
            scale = math.floor(scale)
        wide, high = wide * scale, high * scale
        return QRectF(round((self.width() - wide) / 2), round((self.height() - high) / 2), wide, high), scale

    def lines(self):
        """四辺の線の位置。左と右は X、下と上は Y。"""
        rect, scale = self.frame()
        left, bottom, right, top = self.border
        return [rect.left() + left * scale, rect.bottom() - bottom * scale, rect.right() - right * scale, rect.top() + top * scale]

    def at(self, spot):
        if not self.image or not self.border:
            return None
        gaps = [abs((spot.x(), spot.y())[side % 2] - place) for side, place in enumerate(self.lines())]
        side = min(range(4), key=lambda side: gaps[side])
        return side if gaps[side] <= NEAR else None

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and (side := self.at(event.position())) is not None:
            self.drag = side, list(self.border)

    def mouseMoveEvent(self, event):
        spot = event.position()
        if self.drag is None:
            side = self.at(spot)
            self.setCursor(Qt.CursorShape.ArrowCursor if side is None else Qt.CursorShape.SizeVerCursor if side % 2 else Qt.CursorShape.SizeHorCursor)
            return
        side = self.drag[0]
        rect, scale = self.frame()
        value = [spot.x() - rect.left(), rect.bottom() - spot.y(), rect.right() - spot.x(), spot.y() - rect.top()][side] / scale
        # 向かいの線を越えないようにする
        most = (self.image.height() if side % 2 else self.image.width()) - self.border[(side + 2) % 4]
        self.border[side] = float(round(min(max(0.0, value), most)))
        self.update()

    def mouseReleaseEvent(self, event):
        drag, self.drag = self.drag, None
        if drag and drag[1] != self.border:
            self.changed.emit([int(value) if value == int(value) else value for value in self.border])

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), theme.color("outside"))
        if self.image is None:
            return
        rect, _ = self.frame()
        checker(painter, rect)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, self.smooth)
        painter.drawImage(rect, self.image)
        if self.border:
            for side, place in enumerate(self.lines()):
                painter.setPen(QPen(QColor("#FF4FA0"), 2 if self.drag and self.drag[0] == side else 1))
                ends = (QPointF(rect.left(), place), QPointF(rect.right(), place)) if side % 2 else (QPointF(place, rect.top()), QPointF(place, rect.bottom()))
                painter.drawLine(*ends)


class ImageView(QWidget):
    changed = Signal(object)

    def __init__(self):
        super().__init__(objectName="group")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        self.canvas = ImageCanvas()
        self.canvas.changed.connect(self.changed)
        self.zoom = Choice(ZOOMS, 0, self.set_zoom, "画像を示す大きさです。「全体」では、収まる最大の整数倍にします")
        self.label = QLabel()
        top = QHBoxLayout()
        top.addWidget(QLabel("表示"))
        top.addWidget(self.zoom)
        top.addWidget(self.label, 1)
        column.addLayout(top)
        self.scroll = QScrollArea(widgetResizable=True)
        self.scroll.setWidget(self.canvas)
        column.addWidget(self.scroll, 1)

    def set_zoom(self, zoom):
        self.canvas.zoom = zoom
        self.canvas.fit()
        return True

    def show_asset(self, project, item, raw):
        with Image.open(BytesIO(raw), formats=["PNG"]) as image:
            found = converted(image.convert("RGBA"))
        self.label.setText(f"{found.width()} × {found.height()} ピクセル")
        self.canvas.show_image(found, item["border"], item["filter"] == "Linear")


class Letters(QWidget):
    """実際の描画と同じ形で示す文字。"""

    def __init__(self):
        super().__init__()
        self.image = None
        self.setToolTip("ランタイムに渡す見本の画像と、同じ描き方で示しています")

    def show_image(self, image):
        self.image = image
        self.setMinimumSize(image.width() + 24, image.height() + 24)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), theme.color("field"))
        if self.image:
            painter.drawImage(12, 12, self.image)


class FontView(QWidget):
    def __init__(self):
        super().__init__(objectName="group")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.shown, self.letter_size = None, None
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        self.words = Line(WORDS, lambda _: True, "ここに書いた文を、選んだフォントで示します。制作データには残りません", most=200)
        self.words.textChanged.connect(lambda _: self.draw())
        self.room = QHBoxLayout()
        self.sizes = Choice([(12, "12")], 12, self.set_size, "文字の大きさです")
        self.room.addWidget(QLabel("文"))
        self.room.addWidget(self.words, 1)
        self.room.addWidget(QLabel("大きさ"))
        self.room.addWidget(self.sizes)
        column.addLayout(self.room)
        self.letters = Letters()
        scroll = QScrollArea(widgetResizable=True)
        scroll.setWidget(self.letters)
        column.addWidget(scroll, 1)
        self.notice = plain(objectName="warning")
        column.addWidget(self.notice)

    def set_size(self, size):
        self.letter_size = size
        self.draw()
        return True

    def show_asset(self, project, id, item):
        self.shown = project, id
        base = item["baseSize"] if item["render"] == "Bitmap" else None
        sizes = [base * many for many in range(1, 7)] if base else SMOOTH_SIZES
        if self.letter_size not in sizes:
            self.letter_size = min(sizes, key=lambda size: abs(size - (self.letter_size or 24)))
        old = self.sizes
        self.sizes = Choice([(size, str(size)) for size in sizes], self.letter_size, self.set_size,
                            f"文字の大きさです。ビットマップ系なので、{base} の整数倍だけを選べます" if base else "文字の大きさです")
        self.room.replaceWidget(old, self.sizes)
        self.sizes.show()
        old.hide()
        old.deleteLater()
        self.draw()

    def draw(self):
        if self.shown is None:
            return
        project, id = self.shown
        fonts, text = images.painter(project).fonts, self.words.text()
        try:
            mask, _ = fonts.face(id, float(self.letter_size)).mask(text)
            known = fonts.characters(id)
        except Problem as exc:
            self.notice.setText(exc.message)
            return
        picture = Image.new("RGBA", mask.size, (*theme.color("text").getRgb()[:3], 0))
        picture.putalpha(mask)
        self.letters.show_image(converted(picture))
        missing = "".join(dict.fromkeys(char for char in text if ord(char) not in known and not char.isspace()))
        self.notice.setText(f"このフォントにない文字: {missing}" if missing else "")

    def recolor(self):
        self.draw()


def seconds(raw):
    """音の長さ（秒）。分からなければ None。"""
    try:
        if raw[:4] == b"RIFF":
            place, rate = 12, None
            while place + 8 <= len(raw):
                tag, size = struct.unpack_from("<4sI", raw, place)
                if tag == b"fmt ":
                    rate = struct.unpack_from("<I", raw, place + 16)[0]
                if tag == b"data" and rate:
                    return min(size, len(raw) - place - 8) / rate
                place += 8 + size + size % 2
        elif raw[:4] == b"OggS" and (head := raw.find(b"\x01vorbis")) >= 0:
            return struct.unpack_from("<q", raw, raw.rfind(b"OggS") + 6)[0] / struct.unpack_from("<I", raw, head + 12)[0]
    except (struct.error, ZeroDivisionError):
        pass
    return None


class SoundView(QWidget):
    def __init__(self, audition):
        super().__init__(objectName="group")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.audition, self.id = audition, None
        column = QVBoxLayout(self)
        column.addStretch(1)
        self.label = plain()
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        column.addWidget(self.label)
        line = QHBoxLayout()
        self.play_button = button("▶ 試聴", "この音を鳴らします。BGM は、止めるまで繰り返します", lambda: self.audition.play(self.id))
        self.stop_button = button("■ 止める", "鳴っている音を止めます", self.audition.stop)
        self.volume = Real(0, 1, 1, self.set_volume, 0.1, "試聴の音量です。素材には記録しません")
        line.addStretch(1)
        for widget in (self.play_button, self.stop_button, QLabel("音量"), self.volume):
            line.addWidget(widget)
        line.addStretch(1)
        column.addLayout(line)
        column.addStretch(2)

    def set_volume(self, value):
        self.audition.volume = float(value)
        return True

    def show_asset(self, id, item, raw):
        self.id = id
        length = seconds(raw)
        self.label.setText(f"{id}\n" + (f"長さ {length:.2f} 秒" if length is not None else ""))
