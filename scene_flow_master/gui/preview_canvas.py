"""プレビューの仮想画面。大きさを決めて表示し、操作を仮想画面の座標で知らせる。

表示の大きさの処理のコピー元: EventSceneMaster event_scene_master/preview.py
コミット: 541504d
変更点: 進行と描画を Playback に任せ、マウス、キーボード、文字の入力を受け持つ。
"""

from math import floor

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFontDatabase, QPainter
from PySide6.QtWidgets import QLineEdit, QPlainTextEdit, QWidget

from ..core import layout
from ..core.looks import rgba
from . import theme

K = Qt.Key
KEYS = {getattr(K, f"Key_{name}"): name for name in (
    *map(chr, range(65, 91)), *map(str, range(10)), *(f"F{n}" for n in range(1, 13)), "Up", "Down", "Left", "Right", "Enter", "Space",
    "Escape", "Tab", "Backspace", "Delete", "Insert", "Home", "End", "PageUp", "PageDown", "Shift", "Control", "Alt")}
KEYS |= {K.Key_Return: "Enter", K.Key_Backtab: "Tab"}
# ほかの入力モードから、これだけ動かすと、マウスが使われたとみなす（ピクセル）
SHAKE = 4
# ホイールの 1 目盛りで動かす量。仮想画面の高さに対する割合
WHEEL = 0.1


class _Line(QLineEdit):
    """1 行の入力欄。決定とキャンセルを知らせる。"""

    decided = Signal(str)
    changed = Signal(str)

    def __init__(self, parent):
        super().__init__(parent)
        self.textChanged.connect(self.changed)

    def content(self):
        return self.text()

    def fill(self, text):
        self.setText(text)

    def keyPressEvent(self, event):
        name = KEYS.get(event.key())
        if name in ("Enter", "Escape"):
            self.decided.emit("Submit" if name == "Enter" else "Cancel")
        else:
            super().keyPressEvent(event)


class _Lines(QPlainTextEdit):
    """複数行の入力欄。Enter は改行とし、Ctrl + Enter で決定する。"""

    decided = Signal(str)
    changed = Signal(str)

    def __init__(self, parent):
        super().__init__(parent)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.textChanged.connect(lambda: self.changed.emit(self.toPlainText()))

    def content(self):
        return self.toPlainText()

    def fill(self, text):
        self.setPlainText(text)

    def keyPressEvent(self, event):
        name = KEYS.get(event.key())
        if name == "Escape" or name == "Enter" and event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.decided.emit("Cancel" if name == "Escape" else "Submit")
        else:
            super().keyPressEvent(event)


class PreviewCanvas(QWidget):
    """操作は、受け付けられるときだけ知らせる。点は、仮想画面の左下を原点とする。"""

    moved = Signal(object)
    pressed = Signal(object)
    released = Signal(object)
    canceled = Signal()
    wheeled = Signal(object, float, float)
    key_pressed = Signal(str)
    key_released = Signal(str)
    resized = Signal()
    # 文字の入力の (内容) と、(決定かキャンセル)
    typed = Signal(str)
    decided = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setMinimumSize(160, 90)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.area, self.frame, self.smooth, self.zoom, self.message = (16, 9), None, True, 0, ""
        self.keys, self.pushing, self.place = set(), False, None
        # still なら、マウスを使っていないモード。わずかな揺れは知らせない
        self.still, self.anchor = False, None
        self.editor = self.editing = None
        self.families = {}

    # ---- 大きさ

    def viewport(self):
        """仮想画面を置く範囲。倍率は、Windows の拡大率によらず、モニターのピクセルを単位とする。"""
        (width, height), ratio = self.area, self.devicePixelRatioF()
        scale = self.zoom / ratio if self.zoom else min(self.width() / width, self.height() / height)
        width, height = width * scale, height * scale
        return QRectF(round((self.width() - width) / 2 * ratio) / ratio, round((self.height() - height) / 2 * ratio) / ratio, width, height)

    def room(self):
        """表示領域の、モニターのピクセルでの広さ。"""
        ratio = self.devicePixelRatioF()
        return floor(self.width() * ratio + 1e-6), floor(self.height() * ratio + 1e-6)

    def largest_zoom(self, area=None):
        """表示領域に収まる、最大の整数の倍率。等倍も収まらなければ 0。"""
        return min(room // size for room, size in zip(self.room(), area or self.area))

    def event(self, event):
        # Tab も、フォーカスの移動ではなく入力として扱う
        if event.type() == QEvent.Type.KeyPress and event.key() in (K.Key_Tab, K.Key_Backtab):
            self.keyPressEvent(event)
            return True
        found = super().event(event)
        if event.type() in (QEvent.Type.Resize, QEvent.Type.DevicePixelRatioChange):
            self.resized.emit()
        return found

    def show_frame(self, frame):
        self.frame = frame
        self.update(self.viewport().toAlignedRect())

    def show_message(self, text):
        if text != self.message:
            self.message = text
            self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        view = self.viewport()
        painter.fillRect(self.rect(), theme.color("outside"))
        painter.fillRect(view, QColor("black"))
        if self.frame:
            scale = view.width() * self.devicePixelRatioF() / self.area[0]
            # 整数倍では画素をそのまま広げる。縮めるときは、文字が欠けないようにならす
            rough = abs(scale - round(scale)) < 1e-6 or scale > 1 and not self.smooth
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, not rough)
            painter.drawImage(view, self.frame)
        if self.message:
            box = QRectF(view.x(), view.center().y() - 24, view.width(), 48)
            painter.fillRect(box, QColor(0, 0, 0, 190))
            painter.setPen(QColor("white"))
            painter.drawText(box, Qt.AlignmentFlag.AlignCenter, self.message)
        painter.end()

    # ---- マウス

    def point(self, position, outside=False):
        """仮想画面の座標。外なら None。outside なら、外の座標もそのまま返す。"""
        view = self.viewport()
        if not outside and not (view.left() <= position.x() < view.right() and view.top() <= position.y() < view.bottom()):
            return None
        scale = self.area[0] / view.width()
        return (position.x() - view.x()) * scale, self.area[1] - (position.y() - view.y()) * scale

    def mouseMoveEvent(self, event):
        # Qt は、動かしていなくても知らせることがある。コンソール操作が、それでマウスに戻らないようにする
        place = event.globalPosition()
        if place != self.place:
            before, self.place = self.place, place
            if self.still:
                self.anchor = self.anchor or before or place
                if (place - self.anchor).manhattanLength() < SHAKE:
                    return
            self.anchor = None
            self.moved.emit(self.point(event.position(), self.pushing))

    def mousePressEvent(self, event):
        self.setFocus()
        point = self.point(event.position())
        if event.button() == Qt.MouseButton.LeftButton and point:
            self.pushing = True
            self.pressed.emit(point)
        elif event.button() == Qt.MouseButton.RightButton and point:
            self.canceled.emit()

    mouseDoubleClickEvent = mousePressEvent

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.pushing:
            self.pushing = False
            self.released.emit(self.point(event.position(), True))

    def leaveEvent(self, event):
        if not self.pushing:
            self.place = self.anchor = None
            self.moved.emit(None)

    def wheelEvent(self, event):
        point, delta = self.point(event.position()), event.angleDelta()
        if point:
            amount = self.area[1] * WHEEL / 120
            self.wheeled.emit(point, -delta.x() * amount, -delta.y() * amount)
        event.accept()

    # ---- キーボード

    def keyPressEvent(self, event):
        name = KEYS.get(event.key())
        if name is None:
            super().keyPressEvent(event)
        elif not event.isAutoRepeat() and name not in self.keys:
            self.keys.add(name)
            self.key_pressed.emit(name)

    def keyReleaseEvent(self, event):
        name = KEYS.get(event.key())
        if not event.isAutoRepeat() and name in self.keys:
            self.keys.discard(name)
            self.key_released.emit(name)

    def focusOutEvent(self, event):
        self.release_keys()
        super().focusOutEvent(event)

    def release_keys(self):
        """離したことが届かなくなる前に、押しているキーをすべて離す。"""
        for name in list(self.keys):
            self.keys.discard(name)
            self.key_released.emit(name)

    # ---- 文字の入力

    def edit(self, key, node=None, font=None):
        """key の部品の上に、入力欄を出す。None なら閉じる。font は、(素材の ID, 内容を読む関数, 大きさ)。"""
        if key != self.editing:
            before, self.editing = self.editor, key
            self.editor = None
            if before:
                focused = before.hasFocus()
                before.hide()
                before.deleteLater()
                if focused:
                    self.setFocus()
            if key:
                self._open(node, font)
        if self.editor:
            self._arrange(node, font)

    def _open(self, node, font):
        element = node.element
        editor = self.editor = (_Lines if element["multiline"] else _Line)(self)
        if not element["multiline"]:
            if element["inputType"] == "Password":
                editor.setEchoMode(QLineEdit.EchoMode.Password)
            if element["maxLength"]:
                editor.setMaxLength(element["maxLength"])
        editor.setPlaceholderText(element["hint"])
        color, back = rgba(node.look["textColor"]), rgba(node.look["background"])
        if back[3] < 255:
            # 下の文が透けて重ならないよう、文字の色と反対の明るさで塗る
            back = (24, 24, 24) if sum(color[:3]) > 384 else (250, 250, 250)
        self.colors = "background:rgb({},{},{}); color:rgb({},{},{}); border:1px solid #48D9BE; border-radius:0;".format(*back[:3], *color[:3])
        editor.fill(element["value"])
        editor.changed.connect(self.typed)
        editor.decided.connect(self.decided)
        self._arrange(node, font)
        editor.show()
        editor.setFocus()

    def _arrange(self, node, font):
        view = self.viewport()
        scale = view.width() / self.area[0]
        left, bottom, right, top = layout.bounds(node.matrix, node.size)
        box = QRectF(view.x() + left * scale, view.y() + (self.area[1] - top) * scale, (right - left) * scale, (top - bottom) * scale).toAlignedRect()
        if self.editor.geometry() != box:
            self.editor.setGeometry(box)
        name, read, size = font
        style = (f'{self.colors} padding:0 {round(3 * scale)}px; font-family:"{self._family(name, read)}";'
                 f" font-size:{max(6, round(float(size) * scale))}px;")
        if self.editor.styleSheet() != style:
            self.editor.setStyleSheet(style)

    def _family(self, name, read):
        """フォントを、このアプリの中だけで使えるようにする。"""
        if name not in self.families:
            names = QFontDatabase.applicationFontFamilies(QFontDatabase.addApplicationFontFromData(read(name)))
            self.families[name] = names[0] if names else self.font().family()
        return self.families[name]
