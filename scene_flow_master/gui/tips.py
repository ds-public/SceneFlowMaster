"""部品の説明（TIPS）を、マウスを重ねた瞬間に示す。

コピー元: TileMapMaster tile_map_master/gui/tips.py
コミット: 9c6f68b
変更点: ボタンの説明を、このツールのものにした。

Qt 標準のツールチップは表示が遅れ、下の部品への操作も受け止める。そのため、マウスを妨げない専用の表示を使う。
"""

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QSize, Qt, QTimer
from PySide6.QtGui import QCursor, QGuiApplication, QPainter
from PySide6.QtWidgets import (
    QAbstractItemView, QAbstractSpinBox, QApplication, QComboBox, QDialog, QLabel, QMenu, QPushButton, QTabBar, QWidget)
from shiboken6 import isValid

SWITCH = "マウスを重ねた部品の説明を、表示するか切り替えます"
SHOW_TIME, GAP, WIDTH = 12000, 3, 640
ROLE = Qt.ItemDataRole.ToolTipRole
# 項目の説明の、最初の行の前に示す印
PICTURE, PICTURE_SIZE = Qt.ItemDataRole.UserRole + 100, 16
E = QEvent.Type
HIDING = {E.Leave, E.Hide, E.MouseButtonPress, E.Wheel, E.KeyPress}
CHANGING = {E.ToolTipChange, E.EnabledChange}

# 文字だけで働きが決まるボタン。ダイアログにも使う。
BUTTONS = {
    "OK": "入力した内容で決めます", "キャンセル": "何もせずに閉じます", "閉じる": "この画面を閉じます",
    "やめる": "何もせずに戻ります", "開く": "選んだものを開きます",
    "決定": "入力した内容で決めます", "追加": "入力した内容で追加します", "作成": "入力した内容で作ります", "登録": "この名前で登録します", "取り込む": "一覧の内容で取り込みます。保存するまで、ファイルは置きません",
    "プロジェクト作成": "フォルダを作り、このプロジェクトを開きます",
    "強制解除": "AI の作業を待たずに、操作できるように戻します", "解除する": "AI の作業を打ち切ります",
}


class Words(QLabel):
    """説明の文。picture があれば、最初の行の前に描く。"""

    picture = None

    def show_words(self, text, picture):
        self.picture = picture
        # 印の場所を、文字と同じ書式の空白で空ける
        blank = "\u00a0"
        gap = blank * -(-(PICTURE_SIZE + 4) // max(1, self.fontMetrics().horizontalAdvance(blank))) if picture else ""
        self.setText(gap + text)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.picture:
            box = self.contentsRect()
            top = box.top() + (self.fontMetrics().height() - PICTURE_SIZE) // 2
            self.picture.paint(QPainter(self), QRect(box.left(), top, PICTURE_SIZE, PICTURE_SIZE))


class Tips(QObject):
    """すべての画面で共通の説明表示。"""

    enabled = True
    _shared = None

    def __init__(self, parent):
        super().__init__(parent)
        self.target = self.label = self.text = self.tab = None
        self.timer = QTimer(self, singleShot=True, interval=SHOW_TIME)
        self.timer.timeout.connect(self.hide)
        parent.applicationStateChanged.connect(self.state_changed)

    @classmethod
    def shared(cls):
        if cls._shared is None or not isValid(cls._shared):
            cls._shared = cls(QApplication.instance())
        return cls._shared

    @classmethod
    def set_enabled(cls, on):
        cls.enabled = on
        if not on:
            cls.shared().hide()

    def state_changed(self, state):
        if state != Qt.ApplicationState.ApplicationActive:
            self.hide()

    def eventFilter(self, target, event):
        kind = event.type()
        if kind == E.ToolTip:
            # 標準の表示は使わない。
            return True
        if kind in HIDING:
            if target is self.target:
                self.hide()
            if kind == E.Leave:
                self.tab = None
        elif isinstance(target, QMenu):
            if kind == E.MouseMove:
                self.follow_menu(target, target.actionAt(event.position().toPoint()))
        elif isinstance(target, QTabBar):
            if kind in (E.Enter, E.MouseMove):
                self.follow_tab(target, target.tabAt(event.position().toPoint()))
        elif kind == E.Enter:
            text = message(target)
            if text:
                self.show(target, text)
        elif kind == E.ToolTipChange and target.property("tipsLive") and target.underMouse():
            # 中の場所によって説明が変わる部品。マウスの近くに出す。
            self.show(target, message(target), QRect(QCursor.pos(), QSize(1, 16)))
        elif kind in CHANGING and target is self.target:
            self.show(target, message(target))
        return False

    def follow_tab(self, bar, index):
        """タブの説明を、タブの下に出す。同じタブの上で動かしている間は、出し直さない。"""
        if self.tab == (bar, index):
            return
        self.tab = bar, index
        rect = bar.tabRect(index)
        self.show(bar, bar.tabToolTip(index), QRect(bar.mapToGlobal(rect.topLeft()), rect.size()))

    def follow_menu(self, menu, action):
        """メニューの項目の説明を、メニューの横に出す。使えない項目では、その理由を示す。"""
        text = action_message(action) if action else ""
        rect = menu.actionGeometry(action) if action else QRect()
        self.show(menu, text, QRect(menu.mapToGlobal(QPoint(0, rect.y())), QSize(menu.width(), rect.height())), True)

    def show(self, target, text, rect=None, side=False, picture=None):
        """rect は、説明を添える画面上の四角。side なら右に、ほかは下に出す。"""
        if target is self.target and text == self.text and rect is None:
            return
        self.hide()
        # ほかのアプリの使用中に出すと、Windows が主画面をダイアログの手前へ移してしまう。
        if not Tips.enabled or not text or not active():
            return
        rect = rect or QRect(target.mapToGlobal(QPoint(0, 0)), target.size())
        label = label_of(target.window())
        # 前に決めた大きさが残っていると、測る大きさに影響する。
        label.setMinimumSize(0, 0)
        label.setWordWrap(False)
        label.show_words(text, picture)
        size = label.sizeHint()
        if size.width() > WIDTH:
            label.setWordWrap(True)
            size = QSize(WIDTH, label.heightForWidth(WIDTH))
        label.setFixedSize(size)
        area = target.screen().availableGeometry()
        if side:
            x, y = rect.right() + GAP, rect.top()
            if x + size.width() > area.right():
                x = rect.left() - size.width() - GAP
        else:
            x, y = rect.left(), rect.bottom() + GAP
            if y + size.height() > area.bottom():
                y = rect.top() - size.height() - GAP
        label.move(max(area.left(), min(x, area.right() - size.width())),
                   max(area.top(), min(y, area.bottom() - size.height())))
        label.show()
        label.raise_()
        self.target, self.label, self.text = target, label, text
        self.timer.start()

    def hide(self):
        # ダイアログごと消えた場合は、表示も先に消えている。
        if self.label is not None and isValid(self.label):
            self.label.hide()
        self.target = self.label = self.text = None
        self.timer.stop()


def active():
    return QGuiApplication.applicationState() == Qt.ApplicationState.ApplicationActive


def label_of(window):
    """画面ごとの表示。画面と一緒に消えるよう、画面の子にする。"""
    label = window.findChild(QLabel, "tips", Qt.FindChildOption.FindDirectChildrenOnly)
    if label is None:
        kind = Qt.WindowType
        label = Words(window, kind.ToolTip | kind.WindowTransparentForInput | kind.WindowDoesNotAcceptFocus)
        label.setObjectName("tips")
        label.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        # 利用者と AI が書いた説明を、書式として解釈させない。
        label.setTextFormat(Qt.TextFormat.PlainText)
    return label


def about(widget, text):
    """部品の働きの説明を付ける。使えない理由や、選択中の項目の説明は、これとは別に toolTip に入れる。"""
    widget.setProperty("tipsAbout", text)


def message(widget):
    """働きの説明に、使えない理由か、選択中の項目の説明を添える。数値の欄には、入力できる範囲も添える。"""
    base, text = widget.property("tipsAbout"), widget.toolTip()
    if base:
        text = f"{base}\n今は使えません: {text}" if text and not widget.isEnabled() else "\n".join(filter(None, (base, text)))
    if text and isinstance(widget, QAbstractSpinBox) and widget.isEnabled():
        text += f"\n入力できる範囲: {widget.minimum():.10g}～{widget.maximum():.10g}"
    return text


def action_message(action):
    """メニューの項目の説明。付けていない項目は空とする。"""
    text = action.toolTip()
    # 説明がなければ、Qt は項目名を返す。
    return "" if text.removesuffix("…") == action.text().replace("&", "").removesuffix("…") else text


def live(widget):
    """中の場所によって説明が変わる部品にする。"""
    widget.setProperty("tipsLive", True)


def watch(widget):
    """説明の表示を組み込む。何度呼んでもよい。"""
    if widget.property("tipsWatched"):
        return
    widget.setProperty("tipsWatched", True)
    tips = Tips.shared()
    if not isinstance(widget, QAbstractItemView):
        widget.installEventFilter(tips)
        if isinstance(widget, QTabBar):
            widget.setMouseTracking(True)
        if isinstance(widget, QComboBox):
            watch(widget.view())
        return
    # 一覧では、マウスのある項目の説明を示す。項目に説明がなければ、一覧そのものの説明とする。
    port = widget.viewport()
    port.installEventFilter(tips)
    widget.setMouseTracking(True)

    def enter(index):
        # 画面を閉じた後に、残りの知らせが届くことがある
        if not isValid(port):
            return
        rect = widget.visualRect(index)
        tips.show(port, index.data(ROLE) or widget.toolTip(), QRect(port.mapToGlobal(rect.topLeft()), rect.size()), picture=index.data(PICTURE))

    widget.entered.connect(enter)
    widget.viewportEntered.connect(tips.hide)


def attach(root):
    """root と、その中の部品に組み込む。部品の内側で Qt が作る部品は除く。"""
    for widget in (root, *root.findChildren(QWidget)):
        # タブの見出しだけは、Qt が作ったものでも対象とする
        if (isinstance(widget, QTabBar) or not widget.objectName().startswith("qt_")) and not isinstance(widget.parent(), (QAbstractSpinBox, QComboBox)):
            if isinstance(widget, QPushButton) and not message(widget) and widget.text() in BUTTONS:
                about(widget, BUTTONS[widget.text()])
            watch(widget)


class Dialog(QDialog):
    """表示するときに、中の部品へ説明の表示を組み込むダイアログ。"""

    def showEvent(self, event):
        super().showEvent(event)
        attach(self)
