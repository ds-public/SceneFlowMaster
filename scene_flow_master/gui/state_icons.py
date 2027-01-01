"""ステートと、ステートグラフの印。16 × 16 の座標で描く。"""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainterPath, QPen, QPolygonF

from . import theme
from .scene_list import ICON, draw_kind, draw_start, paint_icon

# 並べた印の間
GAP = 5
# 2 つの印を並べたときの幅
WIDE = ICON * 2 + GAP
# 「戻る」の三角の幅と、次の印との間
BACK = 13


def draw_state(painter, color):
    """ステート。ステートグラフのノードと同じ、見出しのある箱にする。"""
    frame = QPainterPath()
    frame.addRoundedRect(QRectF(1.6, 2.6, 12.8, 10.8), 2.4, 2.4)
    top = QPainterPath()
    top.addRect(QRectF(0, 0, 16, 7))
    painter.fillPath(frame.intersected(top), color)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(color, 1.3))
    painter.drawPath(frame)


def draw_graph(painter, color):
    """ステートグラフ。2 つの箱を、矢印でつなぐ。"""
    painter.setPen(QPen(color, 1.3))
    painter.drawPolyline(QPolygonF([QPointF(4, 7), QPointF(4, 12), QPointF(6.5, 12)]))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)
    painter.drawPolygon(QPolygonF([QPointF(9, 12), QPointF(5.8, 9.6), QPointF(5.8, 14.4)]))
    for box in (QRectF(0.8, 1.5, 8, 5.8), QRectF(9, 9, 6.4, 5.8)):
        painter.drawRoundedRect(box, 1.4, 1.4)


def state_icon():
    return paint_icon(lambda painter: draw_state(painter, theme.color("state")))


def graph_icon():
    return paint_icon(lambda painter: draw_graph(painter, theme.color("state")))


def row_icon(first):
    """一覧の行の印。左に開始の印、右にステートの印を並べる。開始でない行も、左を空けて揃える。"""
    def draw(color):
        def paint(painter):
            if first:
                draw_start(painter)
            painter.translate(ICON + GAP, 0)
            draw_state(painter, theme.color(color))
        return paint
    return paint_icon(draw("state"), WIDE, draw("selected_text"))


def button_icon(kind=None, back=False):
    """画面を切り替えるボタンの印。kind はシーンの種類で、None ならステートグラフとする。back なら、左に戻る向きの三角を付ける。"""
    color = theme.color("primary_text")

    def draw(painter):
        if back:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color)
            painter.drawPolygon(QPolygonF([QPointF(1, 8), QPointF(8, 4), QPointF(8, 12)]))
            painter.translate(BACK, 0)
        if kind:
            draw_kind(painter, kind, color)
        else:
            draw_graph(painter, color)
    # 右は、文との間を空ける
    return paint_icon(draw, ICON + BACK * back + 4)
