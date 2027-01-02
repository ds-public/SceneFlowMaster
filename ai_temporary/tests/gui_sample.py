"""画面の試験で使う、音とゲームパッドの代わりと、見本を最後まで操作する手順。"""

from PySide6.QtCore import QObject, QPoint, Qt, Signal
from PySide6.QtTest import QTest

from scene_flow_master.core import layout
from scene_flow_master.gui.preview_canvas import KEYS

WAIT = dict(do="Wait", seconds=1.5)
CODES = {name: key for key, name in KEYS.items()}
NONE = Qt.KeyboardModifier.NoModifier
LEFT = Qt.MouseButton.LeftButton


class Silent(QObject):
    """鳴らす代わりに、呼ばれた内容を残す。"""

    failed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.calls, self.muted, self.paused = [], False, False

    def load(self, paths):
        self.paths = paths

    def play_se(self, path, volume):
        self.calls.append(("Se", path.replace("\\", "/").rpartition("/")[2], volume))

    def play_bgm(self, path, volume=1.0, fade=0):
        self.calls.append(("Bgm", path and path.replace("\\", "/").rpartition("/")[2], volume, fade))

    def advance(self, amount):
        pass

    def set_paused(self, on):
        self.paused = on

    def set_muted(self, on):
        self.muted = on

    def stop(self):
        self.calls.append(("Stop",))

    close = stop


class Pad:
    """押しているボタンを、試験から決めるゲームパッド。"""

    connected = True

    def __init__(self):
        self.down, self.sticks = set(), ((0.0, 0.0), (0.0, 0.0))

    def read(self):
        return set(self.down)


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


def press(*names, **last):
    """入力を順に押す。last は、最後の手順に加える。"""
    steps = [step for name in names for step in (dict(do="Input", input=name), dict(do="Wait", seconds=0.1))]
    steps[-2] |= last
    return [*steps, WAIT]


def click(element, **more):
    return [dict(do="Click", element=element, **more), WAIT]


def write(text, ending):
    return [dict(do="SetValue", element="TaskName", value=text), *ending, WAIT]


def expect(**state):
    return [dict(do="Expect", **state)]


def said(text):
    return [dict(slot=0, text=text)]


MOVIE = [dict(do="RuntimeEvent", name="MovieEnded"), WAIT]
LOADED = [WAIT, dict(do="RuntimeEvent", name="Loaded"), WAIT]
FOREST = {
    "Console": [
        WAIT, *press("Down"), *press("Down", "Down", "Submit"), *expect(screen="Setting", layouts=["Footer", "SettingSound"]),
        *press("TabNext"), *expect(layouts=["Footer", "SettingGame"]), *press("Down", "Down", "Submit"), *press("TabPrevious"),
        *press("Down", "Left", "Left"), *press("Cancel", "Cancel"), *expect(screen="Title", focus="Setting"),
        *press("Up", "Submit", choose=["セーブデータなし"]), *expect(screen="Title", toasts=said("セーブデータがありません")), WAIT, WAIT,
        *press("Up", "Submit"), *expect(screen="Opening"), *MOVIE, *expect(screen="Shop", state="Top", focus="Buy", bgm="ForestTheme"),
        *press("Submit"), *expect(state="Category", calls=["Top"], focus="Categories#0"), *press("Down", "Cancel"), *expect(state="Top", calls=[], focus="Buy"),
        *press("Submit"), *expect(focus="Categories#1"), *press("Submit"), *expect(state="GoodsList", calls=["Top", "Category"], focus="Goods#0"),
        *press("TabPrevious", "WearerNext", "Down", "Submit"), *expect(state="ConfirmBuy", calls=["Top", "Category", "GoodsList"], dialogs=["ConfirmBuy"], focus="Yes"),
        *press("Cancel"), *expect(state="GoodsList", dialogs=[], focus="Goods#1"),
        *press("Submit", choose=["Equippable"]), *press("Submit", choose=["Equipped"]), *expect(state="ConfirmEquip", calls=["Top", "Category", "GoodsList"], dialogs=["ConfirmEquip"], focus="Yes"),
        *press("Submit"), *expect(state="GoodsList", calls=["Top", "Category"], dialogs=[], focus="Goods#1", toasts=said("装備しました")), WAIT, WAIT,
        *press("Submit", choose=["Bought"]), *press("Submit"), *expect(state="GoodsList", toasts=said("お買い上げ ありがとう！")),
        *press("Cancel"), *expect(state="Category", focus="Categories#1"), *press("Cancel"), *expect(state="Top", focus="Buy"), *press("Cancel", "Cancel"), *expect(screen="Title", state=None), *press("Up"), *press("Submit"), *expect(commonDialog=True, focus="Button1"), *press("Left"), *press("Submit"), *expect(ended=True)],
    "Mouse": [
        WAIT, *click("Setting"), *click("TabGame"), *click("Vibration"), *click("Fast"), *click("TabSound"), *click("BgmVolume"), *click("Back"),
        *expect(screen="Title"), *click("Continue", choose=["セーブデータなし"]), *expect(toasts=said("セーブデータがありません")), *click("Start"), *click("Skip"),
        *expect(screen="Shop", state="Top"), *click("Buy"), *click("Categories", item=0), *expect(state="GoodsList"), *click("SubCategories", item=1), *click("WearerNext"),
        *click("Goods", item=1, choose=["Full"]), *expect(state="ConfirmBuy", dialogs=["ConfirmBuy"]), *click("Yes"), *expect(state="GoodsList", toasts=said("これ以上は持てません")), WAIT, WAIT,
        *click("Goods", item=1, choose=["Equippable"]), *click("Yes"), *expect(state="ConfirmEquip", dialogs=["ConfirmEquip"]), *click("No"), *expect(state="GoodsList", dialogs=[]),
        *click("Back"), *click("Back"), *expect(state="Top"), *click("Leave"), *expect(screen="Title"), *click("Quit"), *click("@CommonDialog/Button0"), *expect(ended=True)],
}
TASKS = {
    "Console": [
        *LOADED, *press("Submit"), *expect(screen="Main"), *press("Right", "Up", "Submit"), *expect(dialogs=["EditTask"]),
        *press("Submit"), *write("Buy milk", press("Submit")), *press("Down", "Down", "Submit"), *press("Down", "Submit"),
        *press("Down", "Right", "Submit"), *expect(dialogs=[], toasts=said("作業を保存しました")), *press("Down", "Down", "Submit"),
        *press("Down", "Down", "Down", "Left", "Submit"), *expect(dialogs=["ConfirmDelete"]), *press("Right", "Submit"),
        *expect(dialogs=[], toasts=said("作業を削除しました")), *press("Left"), *expect(focus="NavPreference"), *press("Submit"), *expect(layouts=["Preference"]),
        *press("Down", "Submit"), *expect(ended=True)],
    "Mouse": [
        *LOADED, *click("New"), *expect(dialogs=["EditTask"]), *click("TaskName"), *write("Buy milk", []), *click("TaskState"),
        # 開いた一覧の 2 行目
        dict(do="Click", position=[700, 248]), WAIT, *click("Save"), *expect(dialogs=[], toasts=said("作業を保存しました")),
        *click("Tasks", item=1), *click("EditTask/Delete"), *expect(dialogs=["ConfirmDelete"]),
        *click("ConfirmDelete/Delete"), *expect(dialogs=[], toasts=said("作業を削除しました")), *click("NavPreference"), *expect(layouts=["Preference"]),
        *click("Hide"), *click("TextSize"), *click("Reset"), *click("Exit"), *expect(ended=True)],
}


class Driver:
    """手順を、画面への入力に直して行う。device は、論理的な入力に使う機器。"""

    def __init__(self, window, clock, pad, device="keys"):
        self.window, self.clock, self.pad, self.device = window, clock, pad, device
        self.choices = []

    @property
    def player(self):
        return self.window.playback.player

    def wait(self, seconds):
        for _ in range(round(seconds * 100)):
            self.clock.now += 0.01
            self.window.tick()
            self.answer()

    def answer(self):
        """分岐に達していれば、右の一覧から選ぶ。"""
        if self.player.question and self.choices:
            name, box = self.choices.pop(0), self.window.question_buttons
            next(box.itemAt(i).widget() for i in range(box.count()) if box.itemAt(i).widget().text() == name).click()

    def place(self, point):
        view = self.window.canvas.viewport()
        scale = view.width() / self.window.canvas.area[0]
        return QPoint(int(view.x() + point[0] * scale), int(view.y() + (self.window.canvas.area[1] - point[1]) * scale))

    def center(self, step):
        """押す点。仮想画面の座標。"""
        if "position" in step:
            return step["position"]
        name = step["element"] + (f"#{step['item']}" if "item" in step else "")
        scene, _, rest = name.partition("/")
        for shown in (self.player.base() + self.player.dialogs)[::-1]:
            node = self.player._target(self.player.stage(shown), rest if rest and shown.id == scene else name)
            if node is None and "item" in step and (view := self.player.stage(shown).find(step["element"])) and view.element["type"] == "TabView":
                node = view.children[step["item"]]
            if node:
                return layout.apply(node.matrix, [size / 2 for size in node.size])
        raise AssertionError(name)

    def perform(self, step):
        self.choices += step.get("choose", ())
        match step["do"]:
            case "Wait":
                self.wait(step["seconds"])
            case "Click":
                point = self.place(self.center(step))
                QTest.mouseMove(self.window.canvas, point)
                QTest.mouseClick(self.window.canvas, LEFT, NONE, point)
            case "Input":
                item = self.player.project["inputs"][step["input"]]
                if self.device == "keys":
                    target = self.window.canvas.editor or self.window.canvas
                    QTest.keyPress(target, CODES[item["keys"][0]])
                    QTest.keyRelease(self.window.canvas, CODES[item["keys"][0]])
                else:
                    # ゲームパッドは、ウィンドウが操作の対象の間だけ働く
                    assert QTest.qWaitForWindowActive(self.window)
                    self.pad.down.add(item["buttons"][0])
                    self.window.tick()
                    self.pad.down.clear()
                    self.window.tick()
            case "SetValue":
                editor = self.window.canvas.editor
                editor.selectAll()
                QTest.keyClicks(editor, step["value"])
            case "RuntimeEvent":
                self.window.events.setCurrentIndex(self.window.events.findData(step["name"]))
                self.window.event_button.click()
        self.answer()
