"""シーン、部品、注釈を加えるときと、ID を変えるときの、小さな入力の画面。"""

from PySide6.QtWidgets import QComboBox, QDialogButtonBox, QFormLayout, QLineEdit, QPlainTextEdit, QRadioButton

from ..application import flowing
from ..core.ids import check_id
from ..core.problem import Problem
from .tips import Dialog
from .widgets import LABELS, plain

PARTS = dict(Button="ボタン", TabButton="タブボタン", CheckBox="チェックボックス", RadioButton="ラジオボタン", Slider="スライダー", TextInput="インプットフィールド",
             DropDown="プルダウン", ListView="リストビュー")


class Asking(Dialog):
    """入力の誤りを、その場で示す。誤りがある間は決められない。"""

    def __init__(self, parent, title, accept="OK"):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(440)
        self.form = QFormLayout(self)
        self.notice = plain(objectName="warning")
        self.buttons = QDialogButtonBox()
        self.accept_button = self.buttons.addButton(accept, QDialogButtonBox.ButtonRole.AcceptRole)
        self.buttons.addButton("キャンセル", QDialogButtonBox.ButtonRole.RejectRole)
        self.buttons.accepted.connect(self.finish)
        self.buttons.rejected.connect(self.reject)

    def close_form(self):
        self.form.addRow(self.notice)
        self.form.addRow(self.buttons)
        self.check()

    def problem(self):
        """決められない理由。なければ空とする。"""
        return ""

    def check(self, *_):
        text = self.problem()
        self.notice.setText(text)
        self.accept_button.setEnabled(not text)

    def finish(self):
        if not self.problem():
            self.accept()


def id_problem(text, used, label):
    """ID として使えない理由。"""
    if not text:
        return "ID を入力してください。半角英数字、_、- を使えます"
    try:
        check_id(text)
    except Problem as exc:
        return exc.message
    if text.upper() in ("AUTO", "NONE"):
        return f"{text} は予約されているため使えません。"
    same = next((name for name in used if name.casefold() == text.casefold()), None)
    return f"{label} {same} がすでに存在します。" if same is not None else ""


class NameDialog(Asking):
    """ID を 1 つ入力する。"""

    def __init__(self, parent, title, label, text, used, note=""):
        super().__init__(parent, title, "決定")
        self.used, self.label = used, label
        self.line = QLineEdit(text, maxLength=64, toolTip="半角英数字、_、- の 1〜64 文字です")
        self.line.textChanged.connect(self.check)
        self.form.addRow("ID", self.line)
        if note:
            self.form.addRow(plain(note, objectName="weak"))
        self.close_form()
        self.line.selectAll()

    def problem(self):
        return id_problem(self.line.text(), self.used, self.label)

    @property
    def result_id(self):
        return self.line.text()


class SceneDialog(Asking):
    """新しいシーンの、種類、ID、名前、説明。"""

    def __init__(self, parent, project, kind, fixed=False):
        super().__init__(parent, "シーンを追加", "追加")
        self.project = project
        self.kinds = QComboBox(toolTip="画面の種類です。後から変えられません")
        for value, label in LABELS.items():
            self.kinds.addItem(label, value)
        self.kinds.setCurrentIndex(self.kinds.findData(kind))
        self.kinds.setEnabled(not fixed)
        self.line = QLineEdit(flowing.new_scene_id(project, kind), maxLength=64, toolTip="ファイルの名前にも使います。半角英数字、_、- の 1〜64 文字です")
        self.name = QLineEdit(maxLength=100, toolTip="一覧とノードに示す名前です。日本語を使えます。空でもかまいません")
        self.memo = QPlainTextEdit(toolTip="画面の説明です。AI への指示にも含めます。空でもかまいません", tabChangesFocus=True)
        self.memo.setFixedHeight(72)
        self.line.textChanged.connect(self.check)
        self.memo.textChanged.connect(self.check)
        self.kinds.activated.connect(self.renew)
        for label, widget in (("種類", self.kinds), ("ID", self.line), ("名前", self.name), ("説明", self.memo)):
            self.form.addRow(label, widget)
        self.close_form()
        self.line.selectAll()
        self.line.setFocus()

    def renew(self):
        if not self.line.isModified():
            self.line.setText(flowing.new_scene_id(self.project, self.kinds.currentData()))

    def problem(self):
        if len(self.memo.toPlainText()) > 4000:
            return "説明は、4000 文字までにしてください。"
        return id_problem(self.line.text(), self.project.model.scenes, "シーン")

    @property
    def answer(self):
        return self.kinds.currentData(), self.line.text(), self.name.text(), self.memo.toPlainText()


class PartDialog(Asking):
    """動作の起点になる部品の、種類と ID と文。"""

    def __init__(self, parent, project, scene):
        super().__init__(parent, "部品を追加", "追加")
        self.project = project
        self.used = [element["id"] for _, element in flowing.elements(project.model.scenes[scene])]
        self.kinds = QComboBox(toolTip="部品の種類です。動作を持つ種類だけを選べます")
        for value, label in PARTS.items():
            self.kinds.addItem(label, value)
        self.line = QLineEdit(maxLength=64, toolTip="このシーンの中で、重ならないようにします。半角英数字、_、- の 1〜64 文字です")
        self.text = QLineEdit(maxLength=100, toolTip="ボタンなどに示す文です。文のない部品では、名前にします")
        self.item = QComboBox(toolTip="リストビューの項目として並べるプレハブです")
        self.item.addItems(sorted(project.model.prefabs))
        self.line.textChanged.connect(self.check)
        self.kinds.activated.connect(self.check)
        for label, widget in (("種類", self.kinds), ("ID", self.line), ("文", self.text), ("項目のプレハブ", self.item)):
            self.form.addRow(label, widget)
        self.form.addRow(plain("仮の位置に置きます。位置と見た目は、後でシーン編集で決めます。", objectName="weak"))
        self.close_form()
        self.line.setFocus()

    def problem(self):
        listed = self.kinds.currentData() == "ListView"
        self.form.setRowVisible(self.item, listed)
        if listed and not self.item.count():
            return "リストビューには、項目に使うプレハブが必要です"
        return id_problem(self.line.text(), self.used, "部品")

    @property
    def answer(self):
        listed = self.kinds.currentData() == "ListView"
        return self.kinds.currentData(), self.line.text(), self.text.text(), self.item.currentText() if listed else None


class NoteDialog(Asking):
    def __init__(self, parent, text=""):
        super().__init__(parent, "注釈", "決定")
        self.text = QPlainTextEdit(text, toolTip="フロー編集にだけ示すメモです。指示書には出力しません", tabChangesFocus=True)
        self.text.textChanged.connect(self.check)
        self.form.addRow(self.text)
        self.close_form()

    def problem(self):
        size = len(self.text.toPlainText())
        return "文を入力してください" if not self.text.toPlainText().strip() else "4,000 文字までにしてください" if size > 4000 else ""

    @property
    def answer(self):
        return self.text.toPlainText()


class SuppressDialog(Asking):
    """警告を抑制する範囲と理由。text があれば、理由だけを変える。"""

    def __init__(self, parent, message, element=None, text=None):
        super().__init__(parent, "警告の抑制" if text is None else "抑制の理由を変える", "決定")
        self.form.addRow(plain(message))
        self.part = QRadioButton(f"この部品だけ（{element}）", toolTip="同じ警告が、ほかの部品で出たときは示します")
        self.whole = QRadioButton("このシーン全体", toolTip="同じ種類の警告を、このシーンのすべての部品で示しません")
        (self.part if element else self.whole).setChecked(True)
        if text is None and element:
            self.form.addRow("範囲", self.part)
            self.form.addRow("", self.whole)
        self.reason = QPlainTextEdit(text or "", toolTip="意図した状態であることの理由です。後で見直せるように、制作データに残します。指示書には出力しません", tabChangesFocus=True)
        self.reason.setFixedHeight(80)
        self.reason.textChanged.connect(self.check)
        self.form.addRow("理由", self.reason)
        self.close_form()
        self.reason.setFocus()

    def problem(self):
        text = self.reason.toPlainText()
        return "理由を入力してください" if not text.strip() else "1,000 文字までにしてください" if len(text) > 1000 else ""

    @property
    def answer(self):
        """(シーン全体か, 理由)。"""
        return self.whole.isChecked(), self.reason.toPlainText().strip()


class StateDialog(NameDialog):
    """新しいステートの、ID、名前、説明。"""

    def __init__(self, parent, text, used, note=""):
        super().__init__(parent, "ステートを作成", "ステート", text, used, note)
        self.accept_button.setText("作成")
        self.name = QLineEdit(maxLength=100, toolTip="一覧に示す名前です。日本語を使えます。空でもかまいません")
        self.memo = QPlainTextEdit(toolTip="このステートの目的です。AI への指示にも含めます。空でもかまいません", tabChangesFocus=True)
        self.memo.setFixedHeight(70)
        self.form.insertRow(1, "名前", self.name)
        self.form.insertRow(2, "説明", self.memo)
        self.line.setFocus()

    @property
    def answer(self):
        return self.line.text(), self.name.text(), self.memo.toPlainText()[:4000]


class WordsDialog(Asking):
    """コンテナ、シーン、プレハブなどの、名前と説明。"""

    def __init__(self, parent, title, accept, name="", memo="", tips=("見出しに示す名前です。日本語を使えます。後からも変えられます", "まとめた目的などのメモです。マウスを重ねると示します")):
        super().__init__(parent, title, accept)
        self.name = QLineEdit(name, maxLength=100, toolTip=tips[0])
        self.memo = QPlainTextEdit(memo, toolTip=tips[1], tabChangesFocus=True)
        self.memo.setFixedHeight(70)
        self.form.addRow("名前", self.name)
        self.form.addRow("説明", self.memo)
        self.close_form()

    @property
    def answer(self):
        return dict(name=self.name.text(), memo=self.memo.toPlainText()[:4000])
