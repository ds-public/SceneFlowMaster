"""Painter の一覧を、Qt で重ねる。core/painting.py の Painter.draw と、同じ位置と色にする。"""

import math

from PySide6.QtCore import QPointF, QRect, Qt
from PySide6.QtGui import QImage, QPainter, QPainterPath, QPolygonF, QTransform

from ..core import layout
from ..core.looks import rgba
from ..core.painting import tinted

# 変換した画像を、これより多く覚えたら、使っていないものを捨てる
KEEP = 600
HINT = QPainter.RenderHint


def converted(image):
    """Pillow の画像を、Qt で速く描ける形にする。"""
    data = image.tobytes()
    return QImage(data, image.width, image.height, image.width * 4, QImage.Format.Format_RGBA8888).convertToFormat(
        QImage.Format.Format_ARGB32_Premultiplied)


class Compositor:
    """smooth は、回転と拡大で画素を滑らかにするか。"""

    def __init__(self, smooth):
        self.smooth = smooth
        self.frame = self.shown = None
        self.images, self.count = {}, 0

    def _image(self, image, colors):
        key = id(image), colors
        found = self.images.get(key)
        if found is None:
            painted = image
            for color in colors:
                painted = tinted(painted, rgba(color))
            # 元の画像も持ち、同じ id が別の画像に使われないようにする
            found = self.images[key] = [converted(painted), image, 0]
        found[2] = self.count
        return found[0]

    def draw(self, area, items):
        """描き直したら True。前と同じ内容なら、何もせず False。"""
        items = [(image, tuple(matrix), opacity, tuple(clips), tuple(colors)) for image, matrix, opacity, clips, colors in items]
        shown = area, [(id(item[0]), *item[1:]) for item in items]
        if shown == self.shown:
            return False
        self.count += 1
        if self.frame is None or (self.frame.width(), self.frame.height()) != area:
            self.frame = QImage(*area, QImage.Format.Format_ARGB32_Premultiplied)
        self.frame.fill(Qt.GlobalColor.transparent)
        painter = QPainter(self.frame)
        try:
            for item in items:
                self._draw(painter, area[1], *item)
        finally:
            painter.end()
        self.shown = shown
        if len(self.images) > KEEP:
            self.images = {key: found for key, found in self.images.items() if found[2] == self.count}
        return True

    def _draw(self, painter, high, image, matrix, opacity, clips, colors):
        if opacity <= 0:
            return
        picture, plain = self._image(image, colors), layout.plain(matrix)
        painter.resetTransform()
        painter.setClipping(False)
        for index, (clip, size) in enumerate(clips):
            way = Qt.ClipOperation.IntersectClip if index else Qt.ClipOperation.ReplaceClip
            points = [(x, high - y) for x, y in layout.corners(clip, size)]
            if layout.plain(clip):
                left, bottom, right, top = (math.floor(value + 0.5) for value in (*points[0], *points[2]))
                painter.setClipRect(QRect(left, top, max(0, right - left), max(0, bottom - top)), way)
            else:
                path = QPainterPath()
                path.addPolygon(QPolygonF([QPointF(*point) for point in points]))
                path.closeSubpath()
                painter.setClipPath(path, way)
        painter.setOpacity(opacity)
        if plain:
            painter.drawImage(math.floor(matrix[4] + 0.5), high - math.floor(matrix[5] + 0.5) - image.height, picture)
            return
        a, b, c, d, e, f = matrix
        tall = image.height
        painter.setRenderHint(HINT.SmoothPixmapTransform, self.smooth)
        painter.setRenderHint(HINT.Antialiasing, self.smooth)
        painter.setTransform(QTransform(a, -b, -c, d, c * tall + e, high - d * tall - f))
        painter.drawImage(0, 0, picture)
