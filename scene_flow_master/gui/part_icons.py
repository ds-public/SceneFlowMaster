"""UI の種類を表す印。16×16 の座標で描く。"""

from functools import cache

from PySide6.QtCore import QLineF, QPointF, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF

from . import theme

SIZE = 16
# 目の印を添えたときの幅
WIDE = SIZE * 2 + 6


def _shape(p, *pairs):
    p.drawPolygon(QPolygonF([QPointF(*pair) for pair in pairs]))


def _fill(p, x, y, width, height):
    p.fillRect(QRectF(x, y, width, height), p.pen().color())


def _line(p, *place):
    p.drawLine(QLineF(*place))


def _panel(p):
    p.drawRect(QRectF(2.5, 2.5, 11, 11))


def _label(p):
    _fill(p, 2.5, 2.5, 11, 2.2)
    _fill(p, 6.9, 2.5, 2.2, 11)


def _image(p):
    p.drawRect(QRectF(1.5, 2.5, 13, 11))
    p.setBrush(p.pen().color())
    _shape(p, (3, 12), (6.5, 7), (9, 10), (10.5, 8.5), (13, 12))
    p.drawEllipse(QRectF(10, 4.5, 2, 2))


def _placeholder(p):
    p.drawRect(QRectF(1.5, 2.5, 13, 11))
    _line(p, 1.5, 2.5, 14.5, 13.5)
    _line(p, 14.5, 2.5, 1.5, 13.5)


def _button(p):
    p.drawRoundedRect(QRectF(1.5, 4, 13, 8), 2.5, 2.5)
    _fill(p, 4.5, 7.2, 7, 1.6)


def _tab(p):
    p.drawPolyline(QPolygonF([QPointF(*pair) for pair in ((1.5, 13.5), (1.5, 3), (8, 3), (8, 6.5), (14.5, 6.5), (14.5, 13.5), (1.5, 13.5))]))
    _fill(p, 2.5, 4, 4.5, 3)


def _check(p):
    p.drawRect(QRectF(2, 2, 12, 12))
    p.setPen(QPen(p.pen().color(), 2))
    p.drawPolyline(QPolygonF([QPointF(4.5, 8), QPointF(7, 10.7), QPointF(11.5, 5)]))


def _radio(p):
    p.drawEllipse(QRectF(2, 2, 12, 12))
    p.setBrush(p.pen().color())
    p.drawEllipse(QRectF(5.5, 5.5, 5, 5))


def _slider(p):
    _line(p, 1, 8, 15, 8)
    _fill(p, 8, 3.5, 3.5, 9)


def _progress(p):
    p.drawRect(QRectF(1.5, 5, 13, 6))
    _fill(p, 3, 6.5, 6.5, 3)


def _input(p):
    p.drawRect(QRectF(1.5, 3.5, 13, 9))
    _fill(p, 4, 5.5, 1.4, 5)
    _line(p, 7.5, 10, 12, 10)


def _drop_down(p):
    p.drawRect(QRectF(1.5, 3.5, 13, 9))
    p.setBrush(p.pen().color())
    _shape(p, (6.5, 6.5), (12.5, 6.5), (9.5, 10))


def _scroll(p):
    p.drawRect(QRectF(1.5, 2, 13, 12))
    _fill(p, 11, 3.5, 2, 5)
    _line(p, 4, 5.5, 8.5, 5.5)
    _line(p, 4, 8, 8.5, 8)
    _line(p, 4, 10.5, 8.5, 10.5)


def _list(p):
    for y in (2.5, 6.8, 11.1):
        _fill(p, 2, y, 2.4, 2.4)
        _fill(p, 6, y + 0.4, 8, 1.6)


def _component(p):
    # 立方体
    _shape(p, (8, 1.5), (14, 4.7), (14, 11.3), (8, 14.5), (2, 11.3), (2, 4.7))
    p.drawPolyline(QPolygonF([QPointF(2, 4.7), QPointF(8, 8), QPointF(14, 4.7)]))
    _line(p, 8, 8, 8, 14.5)


def _guide(p):
    # 台のあるキー
    p.drawRoundedRect(QRectF(1.5, 2.5, 13, 11.5), 2.5, 2.5)
    _line(p, 2, 11.5, 14, 11.5)
    _fill(p, 6, 5, 4, 4)


DRAW = dict(InputGuide=_guide, Panel=_panel, Label=_label, Image=_image, Placeholder=_placeholder, Button=_button, TabButton=_tab, CheckBox=_check, RadioButton=_radio, Slider=_slider,
            ProgressBar=_progress, TextInput=_input, DropDown=_drop_down, ScrollArea=_scroll, ListView=_list, Component=_component)


def part_icon(kind):
    """選んだ行では、文字と同じ色にする。"""
    return _made(kind, theme.current)


def row_icon(kind, eye):
    """ヒエラルキーの行の印。左に目を、右に種類を示す。eye は on、off か、親が隠れている under。"""
    return _made(kind, theme.current, eye)


def _eye(p, eye):
    if eye == "under":
        p.setOpacity(0.35)
    rim = QPainterPath(QPointF(1.5, 8))
    rim.quadTo(8, 1.5, 14.5, 8)
    if eye == "off":
        # 閉じた目
        rim = QPainterPath(QPointF(1.5, 7))
        rim.quadTo(8, 13, 14.5, 7)
        p.drawPath(rim)
        for place in ((3.4, 9, 2, 11.2), (8, 10, 8, 12.8), (12.6, 9, 14, 11.2)):
            _line(p, *place)
        return
    rim.quadTo(8, 14.5, 1.5, 8)
    p.drawPath(rim)
    p.setBrush(p.pen().color())
    p.drawEllipse(QRectF(5.8, 5.8, 4.4, 4.4))


@cache
def _made(kind, _, eye=None):
    icon, wide = QIcon(), WIDE if eye else SIZE
    for mode, name in ((QIcon.Mode.Normal, "part"), (QIcon.Mode.Selected, "selected_text")):
        for ratio in (1, 1.25, 1.5, 2, 3):
            side = round(SIZE * ratio)
            image = QPixmap(round(wide * ratio), side)
            image.fill(Qt.GlobalColor.transparent)
            image.setDevicePixelRatio(side / SIZE)
            painter = QPainter(image)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(theme.color(name), 1.2))
            if eye:
                painter.save()
                _eye(painter, eye)
                painter.restore()
                painter.translate(wide - SIZE, 0)
            DRAW[kind](painter)
            painter.end()
            icon.addPixmap(image, mode)
    return icon
