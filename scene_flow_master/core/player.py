"""プレビューの進行。documents/02-Specification.md 第 3、5、6、7 章。

時間は、ミリ秒の整数で、advance に渡した分だけ進む。実際の時計は使わないため、同じ手順の結果は常に同じになる。
音は鳴らさず、sounds に記録する。実際の再生は GUI が行う。
動作の並びは、待つものを yield する生成関数（Process）として実行する。
"""

from collections import deque
from dataclasses import dataclass, field
import heapq
import math
from itertools import count

from . import assembling, dataset, focusing, guiding, icons, layout, showing, states, testing, tweening
from .focusing import DIRECTIONS, OPERABLE
from .guiding import GAMEPAD, KEYBOARD, MOUSE, STICK, TOUCH
from .problem import Problem
from .stage import SELECTED, Stage
from .structure import FAILED
from .tables import Tables
from .tweening import milliseconds

INSTANT = {"ShowToast", "PlaySe", "MoveSelection"}
# 部品を操作したときに起きること
EVENTS = ("Click", "LongPress", "Selected", "ValueChanged", "Submit", "ItemFocused", "ItemSubmit")
POSITIONAL = {*DIRECTIONS, "Submit"}
SCROLLS = {"Up": ("Message", -1), "Down": ("Message", 1), "ScrollUp": ("Title", -1), "ScrollDown": ("Title", 1)}
REPEAT_FIRST, REPEAT_NEXT = 400, 100
# 時間が進まないまま、これだけ処理が続いたら、終わらない繰り返しとみなす
ENDLESS = 10000
# 押したまま、これより大きく動かすと、ドラッグとみなす
DRAG = 4
CONSOLES = {KEYBOARD, GAMEPAD}
# スティックの遊び。これより深く倒すと、使われたとみなす
DEAD = 0.25
# スティックの動きを計算する間隔
STRIDE = 20
# 遷移元の記録の、最大の数。超えたら、戻らずに呼び続けているとみなす
MOST_CALLS = 16
# カーソルの濃さが 1 周する時間
BEAT = 1000


class Signal:
    """1 回だけ起きる出来事。"""

    def __init__(self):
        self.waiting = []


@dataclass
class Quiet:
    """人間の操作や、表示時間の終わりを待つこと。待っている間も、進行は落ち着いているとみなす。"""

    wait: object


class _End(Exception):
    """動作の並びを、ここで終える。"""


@dataclass(eq=False)
class Process:
    steps: object
    # 操作を止める場所。ダイアログか、スクリーンの None。止めないものは False
    level: object = False
    choices: list = field(default_factory=list)
    quiet: bool = False
    # トーストの進行なら、スロットの番号
    toast: int | None = None


@dataclass(eq=False)
class Shown:
    """表示中のシーン。"""

    document: object
    serial: int
    # Before、Enter、Shown、Exit
    phase: str = "Before"
    since: int = 0
    length: int = 0
    parts: list = field(default_factory=list)
    held: dict = field(default_factory=dict)
    values: dict = field(default_factory=dict)
    scroll: dict = field(default_factory=dict)
    shift: tuple = (0.0, 0.0)
    # ダイアログの中の位置と、閉じたことの合図。レイアウトでは、開く前の位置
    focus: tuple | None = None
    closed: Signal | None = None
    timers: list = field(default_factory=list)
    alive: bool = True
    # 部品ごとの (今の状態, 前の状態, 変わった時刻)
    marks: dict = field(default_factory=dict)
    # トーストと汎用ダイアログの、画面の広さから文書を作り直す関数と、もとの動作
    make: object = None
    action: dict | None = None
    # 汎用ダイアログの、上下に送る部品の 1 行の量
    lines: dict = field(default_factory=dict)
    # ステートを使うシーンの、もとの文書、今のステート、遷移元の記録。document は、ステートを当てはめたものとする
    source: object = None
    state: str | None = None
    callers: tuple = ()
    # ステートごとの、離れたときの位置
    spots: dict = field(default_factory=dict)
    # ステートの遷移の途中の Tween。(部品の Tween, enter か exit, 始める時刻)
    tracks: list = field(default_factory=list)
    # 消え始めたときの、テーブルの値と選んだもの。消えていく途中の部品に使う
    past: object = None

    @property
    def common(self):
        """汎用ダイアログか。"""
        return self.document.id == assembling.COMMON

    @property
    def blocks(self):
        """奥への入力を止めるレイアウトか。"""
        return self.document.data.get("blocksInput", False)

    @property
    def id(self):
        return self.document.id


@dataclass
class Question:
    """人間が選ぶ、分岐の行き先か、処理の結果。entry は、実行した動作の記録で、処理では name を持つ。"""

    names: list
    signal: Signal
    entry: dict

    @property
    def call(self):
        """結果を待っている処理の名前。分岐なら None。"""
        return self.entry["name"] if self.entry["action"] == "RuntimeCall" else None


class Player:
    """manual_calls なら、RuntimeCall の完了を finish_call で知らせる。fonts は、トーストと汎用ダイアログの大きさを求めるために使う。"""

    def __init__(self, model, area, fonts, scene=None, screen=None, manual_calls=False, state=None, caller=None):
        self.model, self._area, self.fonts, self.manual_calls = model, tuple(area), fonts, manual_calls
        self.project = model.project.data
        self.now, self.ended, self.changing = 0, False, False
        self.screen, self.layouts, self.dialogs, self.toasts, self.waiting_toasts = None, [], [], [], []
        self.history, self.memory, self.focus = [], {}, None
        # 選んだ番号。indexKey をキーとする
        self._indices = {}
        # テーブルの値と、選んだもの
        self.source = dataset.Source(model, strict=True)
        self.bgm, self.sounds, self.log = None, [], []
        self.mode, self.mouse, self.pressed, self.held = MOUSE, None, None, None
        # ゲームパッドの種類。入力ガイドアイコンと、決定と取消の入れ替えに使う
        self.pad, self._bar = icons.PADS[0], (None, None, None)
        # スティックの傾きと、ポインターが反応する部品に重なっているか
        self.sticks, self._over = ((0.0, 0.0), (0.0, 0.0)), None
        self.editing = self.popup = self.question = None
        self.calls, self.queue, self.processes = [], [], []
        self.choices = []
        # 処理の名前をキーとする、確認用データの決めた結果と、差し替える行
        self.planned = model.test.data["calls"] if model.test else {}
        self._fade = None
        # 今、進めている並び
        self._current = None
        self._heap, self._ready, self._serial, self._pumping, self._steps = [], deque(), count(), False, 0
        self._start(scene, screen, state, caller)

    @property
    def area(self):
        """仮想画面の広さ。"""
        return self._area

    @area.setter
    def area(self, value):
        self._area = tuple(value)
        for shown in (*self.dialogs, *self.toasts, *self.waiting_toasts):
            if shown.make:
                self._compose(shown)

    # ---- 時間

    def _later(self, delay, call, *args):
        heapq.heappush(self._heap, (self.now + delay, next(self._serial), call, args))

    def advance(self, amount):
        """amount ミリ秒だけ進める。スティックを倒している間は、細かく分けて動かす。"""
        while amount > 0 and not self.ended and any(map(self._tilt, self.sticks)):
            part = min(amount, STRIDE)
            self._steer(part / 1000)
            self._advance(part)
            amount -= part
            if not amount:
                return
        self._advance(amount)

    def _advance(self, amount):
        self._steps = 0
        target = self.now + amount
        while self._heap and self._heap[0][0] <= target and not self.ended:
            time, _, call, args = heapq.heappop(self._heap)
            if time > self.now:
                self.now, self._steps = time, 0
            call(*args)
            self._pump()
        self.now = target
        self._pump()

    @property
    def idle(self):
        """動作と Tween がすべて終わったか。人間の操作、トーストの表示時間、タイマーは待たない。"""
        return self.ended or not self.changing and all(process.quiet for process in self.processes)

    def halted(self):
        """時間を進めても、画面を操作しても、これ以上進まないときの (理由, 区別する印)。進めるなら None。

        理由は、Branch（行き先を待つ）、Result（処理の結果を待つ）、RuntimeCall（完了を待つ）、RuntimeEvent（知らせを待つ）、End（動作がない）。
        """
        if self.ended or not self.idle or self.queue:
            return None
        if not self.operable:
            return ("Result" if self.question.call else "Branch", self.question) if self.question else ("RuntimeCall", self.calls[0]) if self.calls else None
        if self.top and self.top.document.data.get("cancelResult") is not None or any(map(self._leads, self.scope())):
            return None
        scenes = [self.top] if self.top else self.base()
        waiting = any(trigger["event"] == "RuntimeEvent" and self._actions(shown, trigger)
                      for shown in scenes for trigger in shown.document.data.get("triggers", ()))
        return "RuntimeEvent" if waiting else "End", tuple(shown.serial for shown in scenes)

    def _leads(self, shown):
        """シーンに、動作を起こせる部品、入力、タイマーが残っているか。"""
        if any(timer["left"] is not None and self._actions(shown, timer["trigger"]) for timer in shown.timers):
            return True
        if any(trigger["event"] == "Input" and self._actions(shown, trigger) for trigger in shown.document.data.get("triggers", ())):
            return True
        for node in self.stage(shown).walk():
            element, kind = node.element, node.element["type"]
            if kind not in OPERABLE or not node.enabled or node.frozen or focusing.in_list(node):
                continue
            # 選ばれているものは、もう一度選んでも何も起きない
            done = kind in ("TabButton", "RadioButton") and element["selected"]
            if kind == "TabButton" and element["layout"] and not done:
                return True
            found = (self._interaction(node, event) for event in ("Focused", *(() if done else EVENTS)))
            if any(item and self._actions(shown, item) for item in found):
                return True
        return False

    def settle(self, limit=600_000):
        """落ち着くまで進める。"""
        end = self.now + limit
        self._pump()
        while not self.idle:
            if not self._heap or self._heap[0][0] > end:
                raise Problem("INVALID_VALUE", f"{limit // 1000} 秒進めても、動作が終わりません。")
            self.advance(self._heap[0][0] - self.now)

    def _pump(self):
        """今の時刻でできることを、すべて行う。"""
        if self._pumping:
            return
        self._pumping = True
        try:
            while self._ready or self._drain():
                if self._ready:
                    self._steps += 1
                    if self._steps > ENDLESS:
                        raise Problem("INVALID_VALUE", "時間が進まないまま、動作が終わらずに繰り返されています。")
                    call, args = self._ready.popleft()
                    call(*args)
            self._run_timers()
            self._mark()
        finally:
            self._pumping = False

    # ---- 並行して進むもの

    def _launch(self, steps, **options):
        process = Process(steps, **options)
        self.processes.append(process)
        self._ready.append((self._step, (process, None)))
        return process

    def _step(self, process, value):
        if process not in self.processes:
            return
        process.quiet = False
        self._current = process
        try:
            wait = process.steps.send(value)
        except (StopIteration, _End):
            if process in self.processes:
                self.processes.remove(process)
            return
        if process not in self.processes:
            return
        if isinstance(wait, Quiet):
            process.quiet, wait = True, wait.wait
        if isinstance(wait, Signal):
            wait.waiting.append(process)
        elif wait > 0:
            self._later(wait, self._step, process, None)
        else:
            self._ready.append((self._step, (process, None)))

    def _signal(self, signal, value=None):
        for process in signal.waiting:
            self._ready.append((self._step, (process, value)))
        signal.waiting = []

    def _kill(self, keep=lambda process: process.toast is not None):
        self.processes = [process for process in self.processes if keep(process)]
        self.question, self.calls = None, []

    # ---- 表示中のシーン

    @property
    def top(self):
        """操作を受け付ける場所。最も手前のダイアログか、None（スクリーンとレイアウト）。"""
        return self.dialogs[-1] if self.dialogs else None

    def base(self):
        """スクリーンとレイアウト。奥から順に並べる。"""
        return ([self.screen] if self.screen else []) + sorted(self.layouts, key=lambda shown: shown.document.data["order"])

    def front(self):
        """スクリーンとレイアウトのうち、奥への入力を止めるレイアウトに遮られないもの。"""
        return focusing.front(self.base(), lambda shown: shown.document)

    def blocker(self):
        """奥への入力を止めている、最も手前のレイアウト。"""
        front = self.front()
        return front[0] if front and front[0].blocks else None

    def scenes(self):
        return self.base() + self.dialogs + sorted(self.toasts, key=lambda toast: toast.action["slot"])

    def scope(self):
        """操作を受け付けるシーン。"""
        return [self.top] if self.top else self.front()

    @property
    def operable(self):
        if self.ended or self.changing or any(process.level is self.top for process in self.processes):
            return False
        return all(shown.phase == "Shown" for shown in self.scope())

    def _shown(self, id, kind, entry=None):
        """entry は、始めるステートと遷移元の記録。省くと、最初のステートとする。"""
        document = self.model.scenes.get(id)
        if document is None or document.kind != kind:
            raise Problem("UNKNOWN_ID", f"{kind} {id} は存在しません。", value=id)
        shown = Shown(document, next(self._serial))
        if machine := states.machine(document):
            shown.source = document
            shown.state, shown.callers = entry or (machine["initial"], ())
            shown.document = states.settled(document, shown.state, shown.callers)
        return shown

    def _compose(self, shown):
        """文と設定から作るものの内容を、今の画面の広さに合わせる。"""
        made = shown.make(self.area)
        shown.document, shown.lines = made.document, made.lines

    def _composed(self, make, action):
        shown = Shown(None, next(self._serial), make=make, action=action)
        self._compose(shown)
        return self._prepare(shown)

    def _live(self, shown, still=False):
        """プレビューで変えた内容。still なら、Tween と状態を除く。"""
        live = {}
        for key, values in shown.values.items():
            live.setdefault(key, {})["values"] = values
        for key, offset in shown.scroll.items():
            live.setdefault(key, {})["scroll"] = offset
        if still:
            return live
        for key, values in self.pose(shown).items():
            if key is not None:
                live.setdefault(key, {})["tween"] = values
        for key, states in self._states(shown).items():
            live.setdefault(key, {})["states"] = states
        return live

    def stage(self, shown, still=True):
        return Stage(self.model, shown.document, self.area, self._live(shown, still), **self._sources(shown))

    def _sources(self, shown):
        """部品に示す、テーブルの値と選んだもの。シーンが消えていく間は、消え始めたときのものとする。"""
        return dict(source=shown.past if shown.phase == "Exit" and shown.past else self.source, past=shown.past)

    def pose(self, shown):
        match shown.phase:
            case "Before":
                return tweening.pose(shown.parts, "enter", 0)
            case "Enter":
                return tweening.pose(shown.parts, "enter", self.now - shown.since)
            case "Exit":
                return tweening.pose(shown.parts, "exit", self.now - shown.since, shown.held)
        found = {}
        for parts, phase, since in shown.tracks:
            if since <= self.now:
                found |= tweening.pose(parts, phase, self.now - since)
        return found

    def _enter(self, *scenes):
        """出現を始め、終わるまでの時間を返す。"""
        for shown in scenes:
            shown.phase, shown.since, shown.length = "Enter", self.now, tweening.length(shown.parts, "enter")
        return max((shown.length for shown in scenes), default=0)

    def _exit(self, *scenes):
        """今の姿から、消失を始める。"""
        for shown in scenes:
            shown.held = self.pose(shown)
            shown.past = self.source.frozen()
            if shown.state or self.model.tables:
                # 出現したときと、示している部品が違う
                shown.parts, shown.tracks = tweening.parts(self.stage(shown)), []
            shown.phase, shown.since, shown.length = "Exit", self.now, tweening.length(shown.parts, "exit")
        return max((shown.length for shown in scenes), default=0)

    def _arrive(self, *scenes):
        """出現が終わった。タイマーを始め、Shown を発生させる。"""
        for shown in scenes:
            shown.phase = "Shown"
            self._begin(shown, shown.document.data.get("triggers", ()))

    def _begin(self, shown, triggers):
        for trigger in triggers:
            if trigger["event"] == "Timer":
                shown.timers.append(dict(trigger=trigger, left=milliseconds(trigger["seconds"]), started=None, token=0))
            elif trigger["event"] == "Shown":
                self._happen(shown, trigger)

    def _prepare(self, shown):
        self._join(shown)
        shown.parts = tweening.parts(self.stage(shown))
        self._note_tabs(shown)
        return shown

    # ---- 選んだもの

    @property
    def selections(self):
        """選んだものの、今のキー。なければ None とする。"""
        return {name: self.source.chosen.get(name) for name in self.source.selections}

    def _join(self, shown):
        """表示を始めるシーンの一覧に合わせて、選んだものを決める。前に選んだものが一覧にあれば、その項目が見えるようにする。"""
        lists = self.source.lists(shown.document)
        for key, element in lists:
            if element["type"] == "TabView":
                # 名前のないタブの選択は、表示を始めるたびに、最初へ戻す
                self.source.chosen.pop((shown.id, key), None)
        self._settle(shown)
        for key, element in lists:
            self._show_chosen(shown, key, element)

    def _living(self):
        """内容を決めるシーン。消えていく途中のものは含めない。"""
        return [shown for shown in self.base() + self.dialogs if shown.phase != "Exit"]

    def _settle(self, joining=None, before=None):
        """選んだものを、表示している一覧に合わせて、すべて決める。位置とスクロールも合わせる。"""
        living = self._living() + [joining] * (joining is not None and joining not in self._living())
        self.source.states = {shown.id: shown.state for shown in living if shown.state}
        changed = self.source.settle([shown.document for shown in living], before)
        for shown in living:
            for key, element in self.source.lists(shown.document):
                slot = dataset.slot_of(shown.id, key, element)
                if slot not in changed:
                    continue
                if changed[slot]:
                    shown.scroll.pop(key, None)
                else:
                    self._show_chosen(shown, key, element)
        self.focus = self._aligned(self.focus)
        for shown in self.layouts + self.dialogs:
            shown.focus = self._aligned(shown.focus)

    def _show_chosen(self, shown, key, element):
        """選んだ項目が見えるように、一覧を動かす。"""
        if element["type"] == "ListView" and (at := self.source.place(shown.id, key, element)) is not None:
            self._reveal((shown.id, f"{key}#{at}"), shown)

    def _move_selection(self, action):
        """選んだものを動かし、それを示している一覧も合わせる。"""
        self.source.move(action["selection"], action["by"], action["loop"])
        self._settle()
        for shown in self._living():
            for key, element in self.source.lists(shown.document):
                if element["selection"] == action["selection"]:
                    self._show_chosen(shown, key, element)

    def _aligned(self, focus):
        """一覧の中の位置を、選んだ項目に合わせたもの。行がなくなっていれば、ほかの部品とする。"""
        if not focus or "#" not in focus[1]:
            return focus
        shown, key = next((shown for shown in self._living() if shown.id == focus[0]), None), focus[1].partition("#")[0]
        element = shown and dict(self.source.lists(shown.document)).get(key)
        if not element:
            return focus
        at = self.source.place(shown.id, key, element)
        if at is None:
            return self._inside(focusing.first(self._spots([shown] if shown.document.kind == "Dialog" else self.front())))
        return shown.id, f"{key}#{at}"

    def _choose_row(self, shown, key, index):
        """一覧の項目を選ぶ。テーブルから読む一覧でなければ、何もしない。"""
        element = dict(self.source.lists(shown.document)).get(key)
        if element and index != self.source.place(shown.id, key, element):
            self.source.pick(shown.id, key, element, index)
            self._settle()
        return bool(element)

    def replace_rows(self, rows):
        """テーブルの行を差し替える。rows は、テーブルの名前をキーとする、すべての行。"""
        before = self.source.replace(self.source.tables.with_rows(rows))
        self._settle(before=before)
        self._pump()

    # ---- 選んだ番号

    @property
    def indices(self):
        """選んだ番号の、今の値。決めていないものは含めない。"""
        for shown in self.base() + self.dialogs:
            self._note_tabs(shown)
        return dict(self._indices)

    def _note_tabs(self, shown):
        """タブビューの番号を、選ばれているタブに合わせる。"""
        for node in self.stage(shown).walk():
            if node.element["type"] == "TabButton" and node.element["selected"]:
                self._note_tab(node)

    def _note_tab(self, node):
        view = node.parent
        if view is not None and view.element["type"] == "TabView" and view.element["indexKey"]:
            self._indices[view.element["indexKey"]] = node.path[-1] if node.number is None else node.number

    def _entry(self, document, state, caller):
        """state から始めるときの、ステートと遷移元の記録。"""
        if state is None and caller is None:
            return None
        known = states.names(document)
        state = state or (states.machine(document)["initial"] if known else None)
        for name in (state, caller):
            if name is not None and name not in known:
                raise Problem("UNKNOWN_ID", f"シーン {document.id} に、ステート {name} は存在しません。", value=name)
        return state, states.stack(self.model, document, state, caller)

    def _start(self, scene, screen, state=None, caller=None):
        scene = scene or self.project["startScreen"]
        document = self.model.scenes.get(scene)
        if document is None:
            raise Problem("UNKNOWN_ID", f"シーン {scene} は存在しません。", value=scene)
        if document.kind == "Screen" and screen is not None:
            raise Problem("INVALID_ARGUMENT", "背後のスクリーンは、スクリーンのほかから始めるときだけ指定できます。")
        base, entry = scene if document.kind == "Screen" else screen, self._entry(document, state, caller)

        def begin():
            if base:
                self._switch(base, None, None, {scene: entry})
                if document.kind == "Layout" and scene not in [shown.id for shown in self.layouts]:
                    self.layouts.append(shown := self._prepare(self._shown(scene, "Layout", entry)))
                    if shown.blocks:
                        self._enter_layout(shown)
            elif document.kind == "Layout":
                self.layouts.append(self._prepare(self._shown(scene, "Layout", entry)))
                self._place(None)
            entering = self.base()
            yield self._enter(*entering)
            self.changing = False
            self._arrive(*entering)
            if document.kind == "Dialog":
                yield from self._opened(self._open_dialog(scene, entry))
        if base:
            self._shown(base, "Screen")
        self.changing = True
        self._launch(begin())
        self._pump()

    # ---- スクリーンの切り替え

    def fade(self):
        """(色, 濃さ)。なければ None。"""
        if self._fade is None:
            return None
        color, since, low, high, length = self._fade
        share = min(1.0, (self.now - since) / length) if length else 1.0
        return color, low + (high - low) * share

    def _go(self, screen, layouts=None, focus=None, fade=None, entries=None):
        """進行中の動作をすべて終え、スクリーンを切り替える。"""
        self._kill()
        self.changing, self.editing, self.popup, self.pressed, self.held = True, None, None, None, None
        self._launch(self._change(screen, layouts, focus, self.project["fade"] | (fade or {}), entries))
        raise _End

    def _change(self, screen, layouts, focus, fade, entries):
        target = self._shown(screen, "Screen").document
        names = [item["layout"] for item in target.data["layouts"] if item["initial"]] if layouts is None else layouts
        leaving = [shown for shown in (self.screen, *self.layouts, *self.dialogs) if shown and not (shown in self.layouts and shown.id in names)]
        self._remember()
        out, into = (milliseconds(fade[key]) if fade["enabled"] else 0 for key in ("out", "in"))
        color = fade["color"]
        wait = self._exit(*leaving)
        if fade["overlapTween"]:
            wait = max(wait, out)
        else:
            yield wait
            wait = out
        if fade["enabled"]:
            self._fade = color, self.now, 0.0, 1.0, out
        yield wait
        self._switch(screen, names, focus, entries)
        if layouts is not None:
            self._match_tabs(names)
        yield milliseconds(fade["hold"])
        if fade["enabled"]:
            self._fade = color, self.now, 1.0, 0.0, into
        entering = [shown for shown in self.base() if shown.phase == "Before"]
        if fade["overlapTween"]:
            yield max(into, self._enter(*entering))
        else:
            yield into
            yield self._enter(*entering)
        self._fade, self.changing = None, False
        self._arrive(*entering)

    def _switch(self, screen, names, focus, entries=None):
        """表示するシーンを入れ替え、BGM を変え、最初の位置を決める。entries は、シーンごとの、始めるステートと遷移元の記録。"""
        entries = entries or {}
        shown = self._shown(screen, "Screen", entries.get(screen))
        if names is None:
            names = [item["layout"] for item in shown.document.data["layouts"] if item["initial"]]
        kept = {layer.id: layer for layer in self.layouts if layer.id in names}
        for old in (self.screen, *self.layouts, *self.dialogs):
            if old and kept.get(old.id) is not old:
                old.alive = False
        self.screen, self.dialogs = shown, []
        self.layouts = [kept.get(name) or self._shown(name, "Layout", entries.get(name)) for name in names]
        for scene in self.base():
            if scene.phase == "Before":
                self._prepare(scene)
        self._change_bgm(shown.document.data["bgm"])
        self._place(focus)

    def _match_tabs(self, names):
        """戻ったときに、タブの選択を、復元したレイアウトに合わせる。"""
        for shown in self.base():
            for node in list(self.stage(shown).walk()):
                if node.element["type"] == "TabButton" and node.element["layout"] in names:
                    self._choose(shown, node)

    def _change_bgm(self, bgm):
        if bgm["mode"] == "Keep":
            return
        fade = milliseconds(bgm["fade"])
        if bgm["mode"] == "Stop":
            if self.bgm:
                self.sounds.append(dict(time=self.now, kind="Bgm", asset=None, fade=fade))
            self.bgm = None
        elif bgm["asset"] != self.bgm or bgm["restart"]:
            self.bgm = bgm["asset"]
            self.sounds.append(dict(time=self.now, kind="Bgm", asset=self.bgm, volume=float(bgm["volume"]), fade=fade))

    def play(self, asset, volume=1):
        if asset is not None:
            self.sounds.append(dict(time=self.now, kind="Se", asset=asset, volume=float(volume)))

    # ---- レイアウト、ダイアログ、トースト

    def _open_layout(self, id):
        if any(shown.id == id for shown in self.layouts):
            return
        shown = self._shown(id, "Layout")
        group = shown.document.data["group"]
        old = [other for other in self.layouts if group is not None and other.document.data["group"] == group]
        if old:
            yield from self._close_layouts(old, False)
        self._prepare(shown)
        self.layouts.append(shown)
        self._enter_layout(shown)
        yield self._enter(shown)
        self._arrive(shown)

    def _enter_layout(self, shown):
        """開いたレイアウトに、位置を移す。"""
        shown.focus = self.focus
        if shown.blocks:
            self.editing, self.popup, self.pressed, self.held = None, None, None, None
        if shown is self.blocker():
            self._place(None)
        # ほかのレイアウトには、最初の部品の指定があるか、今の位置がないときだけ移す
        elif shown in self.front() and shown.document.data["focusable"] and (shown.document.data["focus"]["initial"] or not self._valid(self.focus)):
            self.focus = self._default(shown) or self.focus

    def _close_layouts(self, closing, place=True):
        yield self._exit(*closing)
        for shown in closing:
            inside = self.focus and self.focus[0] == shown.id
            if inside or not shown.blocks:
                self._note(shown.id, self.focus)
            shown.alive = False
            self.layouts.remove(shown)
            if inside or shown.blocks and self.focus is None:
                self.focus = shown.focus
            if shown.blocks:
                # 上に開いたものが、閉じたレイアウトの中へ戻らないようにする
                for other in self.layouts:
                    if other.focus and other.focus[0] == shown.id:
                        other.focus = shown.focus
        if place and not self._valid(self.focus):
            self._place(None)

    def _open_dialog(self, id, entry=None):
        return self._add_dialog(self._prepare(self._shown(id, "Dialog", entry)))

    def _open_common(self, action):
        return self._add_dialog(self._composed(lambda area: assembling.dialog(self.model, self.fonts, action, area), action))

    def _add_dialog(self, dialog):
        dialog.closed = Signal()
        self.dialogs.append(dialog)
        dialog.focus = self._default(dialog)
        self.editing = self.popup = self.pressed = self.held = None
        return dialog

    def _opened(self, dialog):
        yield self._enter(dialog)
        self._arrive(dialog)
        return (yield Quiet(dialog.closed))

    def _close_dialogs(self, closing, result=None):
        """閉じるダイアログの動作を終え、消失の後に、開いた側の続きへ進む。"""
        def leave():
            yield from self._leave(closing)
            if len(closing) == 1:
                self._signal(closing[0].closed, result)
        self.changing = True
        self._launch(leave())

    def _leave(self, closing):
        """ダイアログを、消失の後に取り除く。"""
        self.changing, self.editing, self.popup, self.pressed, self.held = True, None, None, None, None
        for dialog in closing:
            self._note(dialog.id, dialog.focus)
        yield self._exit(*closing)
        for dialog in closing:
            dialog.alive = False
            self.dialogs.remove(dialog)
        self.changing = False

    def _toast(self, action):
        slot = action["slot"]
        way = self.project["toast"]["slots"][str(slot)]
        if not way["enabled"]:
            raise Problem("TOAST_SLOT_DISABLED", f"トーストのスロット {slot} は、使わない設定です。", value=slot)
        toast = self._composed(lambda area: assembling.toast(self.model, self.fonts, slot, action["text"], area), action)
        same = [other for other in self.toasts if other.action["slot"] == slot]
        if way["overlap"] == "Stack":
            size = self.stage(toast).area
            x, y = dict(Up=(0, 1), Down=(0, -1), Left=(-1, 0), Right=(1, 0))[way["direction"]]
            gap = float(way["spacing"])
            for other in same:
                other.shift = other.shift[0] + x * (size[0] + gap), other.shift[1] + y * (size[1] + gap)
        elif same:
            if way["overlap"] == "Queue":
                self.waiting_toasts.append(toast)
                return
            self.waiting_toasts = [other for other in self.waiting_toasts if other.action["slot"] != slot] + [toast]
            current = same[0]
            if current.phase != "Exit":
                self.processes = [process for process in self.processes if process.toast != slot]
                self._launch(self._end_toast(current), toast=slot)
            return
        self._launch(self._show_toast(toast), toast=slot)

    def _show_toast(self, toast):
        self.toasts.append(toast)
        yield self._enter(toast)
        toast.phase = "Shown"
        given = toast.action["duration"]
        yield Quiet(milliseconds(toast.document.data["duration"] if given is None else given))
        yield from self._end_toast(toast)

    def _end_toast(self, toast):
        yield self._exit(toast)
        toast.alive = False
        self.toasts.remove(toast)
        if following := next((other for other in self.waiting_toasts if other.action["slot"] == toast.action["slot"]), None):
            self.waiting_toasts.remove(following)
            yield from self._show_toast(following)

    # ---- ステート

    def _owner(self, shown, id):
        """動作で移る、ステートの持ち主。スクリーンが上書きしたレイアウトの動作では、スクリーンとする。"""
        if shown.document.kind == "Layout" and self.screen and any(
                use["layout"] == shown.id and id in use["overrides"] for use in self.screen.document.data["layouts"]):
            return self.screen
        return shown

    def _move_state(self, shown, action, entry):
        """ステートを移る。documents/02-Specification.md 第 3.7 節。"""
        if not shown.alive:
            return
        kind, calls, past = action["action"], shown.callers, self.source.frozen()
        if kind == "ReturnState":
            if not calls:
                return
            state, calls = calls[-1], calls[:-1]
            entry["state"] = state
        else:
            state = action["state"]
            if state not in (states.names(shown.source) if shown.source else ()):
                raise Problem("UNKNOWN_ID", f"シーン {shown.id} に、ステート {state} は存在しません。", value=state)
            if state == shown.state:
                if kind == "GoToState" and action["clearCalls"] and calls:
                    shown.callers = ()
                    shown.document = states.settled(shown.source, state)
                return
            if kind == "CallState":
                calls = *calls, shown.state
                if len(calls) > MOST_CALLS:
                    raise Problem("INVALID_VALUE", f"CallState を、戻らずに {MOST_CALLS} 回より多く重ねています。", scene=shown.id, value=state)
            elif action["clearCalls"]:
                calls = ()
            elif state in calls:
                calls = calls[:calls.index(state)]
        self.editing = self.popup = self.pressed = self.held = None
        old, before, left = shown.document, self.stage(shown), states.find(shown.source, shown.state)
        if (focus := self._focus_of(shown)) and focus[0] == shown.id:
            shown.spots[shown.state] = focus
        # 離れるステートのきっかけは、待っているものも取り消す
        gone = {trigger["id"] for trigger in left["triggers"]}
        for timer in shown.timers:
            if timer["trigger"]["id"] in gone:
                timer["token"] += 1
        shown.timers = [timer for timer in shown.timers if timer["trigger"]["id"] not in gone]
        self.queue = [entry for entry in self.queue if entry[0] is not shown or entry[1] not in gone]
        shown.state, shown.callers = state, calls
        new = states.settled(shown.source, state, calls)
        shown.document, shown.past = new, past
        self._settle()
        yield from self._pass(shown, old, before, new, self.stage(shown), action["overlap"])
        shown.document, shown.tracks = new, []
        self._settle_focus(shown)
        self._begin(shown, states.find(shown.source, state)["triggers"])

    def _pass(self, shown, old, before, new, after, overlap):
        """消える部品の消失と、現れる部品の出現を進める。"""
        leaving, coming, first, last = states.changed(before, after)

        def parts(node):
            return tweening.inside(node.walk())
        ends = [(node.key, tweening.length(parts(node), "exit")) for node in leaving + first]
        whole = max((length for _, length in ends), default=0)
        starts = [(node.key, 0 if overlap else whole) for node in coming]
        starts += [(node.key, length if overlap else whole) for node, (_, length) in zip(last, ends[len(leaving):])]
        shown.tracks = [(parts(node), "exit", self.now) for node in leaving + first]
        shown.tracks += [(parts(node), "enter", self.now + start) for node, (_, start) in zip(coming + last, starts)]
        finish = max([whole, *(start + tweening.length(parts(node), "enter") for node, (_, start) in zip(coming + last, starts))])
        began = self.now
        # 部品ごとに、消失が終われば消し、出現が始まるまで示さない
        for time in sorted({0, *(length for _, length in ends), *(start for _, start in starts)}):
            if began + time > self.now:
                yield began + time - self.now
            shown.document = states.mixed(new, old, {key for key, length in ends if length > time}, {key for key, start in starts if start > time})
            shown.tracks = [track for track in shown.tracks if track[1] == "enter" or track[2] + tweening.length(track[0], "exit") > self.now]
        if began + finish > self.now:
            yield began + finish - self.now

    def _focus_of(self, shown):
        return shown.focus if shown.document.kind == "Dialog" else self.focus

    def _settle_focus(self, shown):
        """移った後の位置。ほかのシーンの使える部品にあれば、動かさない。"""
        dialog, now = shown.document.kind == "Dialog", self._focus_of(shown)
        scenes = [shown] if dialog else self.front()
        if shown not in scenes:
            return
        found = self._spots(scenes)
        if now and now[0] != shown.id and self._spot(found, now):
            return
        setting, own = states.find(shown.source, shown.state)["focus"], [spot for spot in found if spot.scene == shown.id]
        last = shown.spots.get(shown.state) if setting["remember"] else None
        spot = self._spot(own, last)
        if not spot:
            spot = setting["initial"] and focusing.named(own, shown.id, setting["initial"]) or self._spot(own, now)
            spot = spot or focusing.named(own, shown.id, shown.document.data["focus"]["initial"]) or focusing.first(own) or focusing.first(found)
            last = None
        focus = last if last and "#" not in last[1] else self._inside(spot)
        if dialog:
            shown.focus = focus
        else:
            self.focus = focus

    # ---- きっかけと動作

    def _actions(self, shown, item):
        """スクリーンの側の上書きを当てはめた動作。"""
        if shown.document.kind == "Layout" and self.screen:
            for use in self.screen.document.data["layouts"]:
                if use["layout"] == shown.id and item["id"] in use["overrides"]:
                    return use["overrides"][item["id"]]
        return item["actions"]

    def _happen(self, shown, item, before=()):
        """きっかけが起きた。実行できるようになったときに、順に実行する。"""
        actions = [*before, *(self._actions(shown, item) if item else ())]
        if actions:
            self.queue.append((shown, item and item["id"], actions, self.choices))

    def _drain(self):
        """待っているきっかけを、1 つ実行する。"""
        if self.changing or self.ended:
            return False
        self.queue = [entry for entry in self.queue if entry[0].alive]
        for index, (shown, id, actions, choices) in enumerate(self.queue):
            level = shown if shown.document.kind == "Dialog" else None
            if level is self.top and self.operable:
                del self.queue[index]
                blocking = any(action["action"] not in INSTANT for action in actions)
                self._launch(self._run(shown, id, actions, choices), level=level if blocking else False, choices=choices)
                return True
        return False

    def _run(self, shown, id, actions, choices):
        """動作を順に実行する。"""
        for action in actions:
            name = action["action"]
            entry = dict(time=self.now, scene=shown.id, trigger=id, action=name)
            entry |= {key: action[key] for key in ("screen", "layout", "dialog", "result", "slot", "text", "asset", "name", "state", "selection") if action.get(key) is not None}
            self.log.append(entry)
            match name:
                case "GoToScreen":
                    if action["history"] == "Clear":
                        self.history = []
                    elif action["history"] == "Push" and self.screen:
                        self.history.append(dict(screen=self.screen.id, layouts=[layer.id for layer in self.layouts], focus=self.focus, entries=self._entries()))
                    self._go(action["screen"], fade=action.get("fade"))
                case "GoBack":
                    if self.history:
                        back = self.history.pop()
                        self._go(back["screen"], back["layouts"], back["focus"], action.get("fade"), back["entries"])
                case "GoToState" | "CallState" | "ReturnState":
                    yield from self._move_state(self._owner(shown, id), action, entry)
                case "OpenLayout":
                    if self.dialogs and all(layer.id != action["layout"] for layer in self.layouts):
                        # 先にすべてのダイアログを閉じる。開いた側の続きは終え、この並びだけを続ける
                        process = self._current
                        self._kill(lambda other: other.toast is not None or other is process)
                        yield from self._leave(list(self.dialogs))
                        process.level = None
                    yield from self._open_layout(action["layout"])
                case "CloseLayout":
                    wanted = action["layout"] or shown.id
                    closing = [layer for layer in self.layouts if layer.id == wanted]
                    if closing:
                        yield from self._close_layouts(closing)
                case "OpenDialog":
                    if not any(dialog.id == action["dialog"] for dialog in self.dialogs):
                        result = yield from self._opened(self._open_dialog(action["dialog"]))
                        yield from self._run(shown, id, action["results"].get(result, ()), choices)
                case "OpenCommonDialog":
                    if not any(dialog.common for dialog in self.dialogs):
                        result = yield from self._opened(self._open_common(action))
                        yield from self._run(shown, id, action["results"].get(result, ()), choices)
                case "CloseDialog":
                    if not shown.alive:
                        raise _End
                    self._kill(lambda process: process.level is not shown)
                    self._close_dialogs([shown], action["result"])
                    raise _End
                case "CloseAllDialogs":
                    if self.dialogs:
                        self._kill()
                        self._close_dialogs(list(self.dialogs))
                    raise _End
                case "ShowToast":
                    self._toast(action)
                case "PlaySe":
                    self.play(action["asset"], action["volume"])
                case "MoveSelection":
                    self._move_selection(action)
                case "Branch":
                    names = [case["name"] for case in action["cases"]]
                    chosen = entry["name"] = self._given(names, "分岐", shown, choices) or (yield from self._asked(names, entry))
                    yield from self._run(shown, id, action["cases"][names.index(chosen)]["actions"], choices)
                case "RuntimeCall":
                    yield from self._call(shown, id, action, entry, choices)
                case "Quit":
                    self._kill(lambda process: False)
                    self.ended, self.queue, self._heap = True, [], []
                    raise _End

    def _given(self, names, label, shown, choices):
        """手順で指定した行き先か結果。指定がなければ None。"""
        if not choices:
            return None
        chosen = choices.pop(0)
        if chosen not in names:
            raise Problem("INVALID_VALUE", f"{label}に {chosen} はありません。{'、'.join(names)} から選んでください。", scene=shown.id, value=chosen)
        return chosen

    def _asked(self, names, entry):
        """人間が選ぶのを待つ。"""
        self.question = Question(names, Signal(), entry)
        return (yield Quiet(self.question.signal))

    def _call(self, shown, id, action, entry, choices):
        """ランタイムの処理。結果は、手順の指定、確認用データ、人間の順に決める。"""
        name, results = action["name"], action["results"]
        if action["arguments"]:
            # 呼ぶ時点の値で、後から変わらない
            entry["arguments"] = {key: self.source.value(spec, f"arguments.{key}")[0](None) for key, spec in action["arguments"].items()}
        plan = self.planned.get(name)
        if not action["wait"]:
            if plan and plan["tables"]:
                self._later(milliseconds(plan["seconds"]), self._finished, plan)
            return
        names = None if results is None else list(dict.fromkeys([*results, FAILED]))
        chosen = names and self._given(names, f"処理 {name} の結果", shown, choices)
        if plan and chosen is None and plan["result"] in (names or (FAILED,)):
            chosen = plan["result"]
        if names and chosen is None:
            if plan and plan["seconds"]:
                yield milliseconds(plan["seconds"])
            chosen = yield from self._asked(names, entry)
        elif self.manual_calls:
            self.calls.append((name, signal := Signal()))
            yield Quiet(signal)
        elif plan and plan["seconds"]:
            yield milliseconds(plan["seconds"])
        if chosen:
            entry["result"] = chosen
        if plan and plan["tables"] and (plan["result"] == chosen or plan["result"] is None and chosen != FAILED):
            self._finished(plan)
        if chosen == FAILED and FAILED not in (results or ()):
            if not any(dialog.common for dialog in self.dialogs):
                yield from self._opened(self._open_common(assembling.failure(self.model)))
            raise _End
        if results:
            yield from self._run(shown, id, results[chosen], choices)

    def _finished(self, plan):
        """処理が終わったときの行に差し替える。"""
        found, wrong = testing.replaced(self.source.tables, plan["tables"], "tables") if isinstance(self.source.tables, Tables) else (None, [])
        if wrong:
            raise Problem(wrong[0].code, wrong[0].message, **self.model.test.place)
        if found:
            before = self.source.replace(found)
            self._settle(before=before)

    def _entries(self):
        """戻ったときに、離れたときのステートから始めるシーンの、ステートと遷移元の記録。"""
        return {shown.id: (shown.state, shown.callers) for shown in self.base()
                if shown.state and states.machine(shown.source)["onReturn"] == "Last"}

    def answer(self, name):
        """分岐の行き先か、処理の結果を選ぶ。"""
        question, self.question = self.question, None
        if question is None or name not in question.names:
            raise Problem("INVALID_VALUE", f"選べるものに {name} はありません。", value=name)
        self._signal(question.signal, name)
        self._pump()

    def finish_call(self):
        """待っている RuntimeCall のうち、最初のものを完了する。"""
        if self.calls:
            self._signal(self.calls.pop(0)[1])
            self._pump()

    def runtime_event(self, name):
        """通知を、表示中のシーンに、手前から順に知らせる。"""
        found = False
        for shown in (self.base() + self.dialogs)[::-1]:
            for trigger in shown.document.data["triggers"]:
                if trigger["event"] == "RuntimeEvent" and trigger["name"] == name and shown.phase != "Exit":
                    self._happen(shown, trigger)
                    found = True
        self._pump()
        return "Accepted" if found else "Unused"

    def _run_timers(self):
        """操作が届かないシーンのタイマーを止める。"""
        scope = self.scope()
        for shown in self.base() + self.dialogs:
            active = shown.phase == "Shown" and not self.ended and shown in scope
            for timer in shown.timers:
                if active and timer["started"] is None and timer["left"] is not None:
                    timer["started"], timer["token"] = self.now, timer["token"] + 1
                    self._later(timer["left"], self._timer, shown, timer, timer["token"])
                elif not active and timer["started"] is not None:
                    timer["left"] -= self.now - timer["started"]
                    timer["started"], timer["token"] = None, timer["token"] + 1

    def _timer(self, shown, timer, token):
        if not shown.alive or token != timer["token"]:
            return
        self._steps += 1
        if self._steps > ENDLESS:
            raise Problem("INVALID_VALUE", "0 秒のタイマーが、終わらずに繰り返されています。", scene=shown.id, value=timer["trigger"]["id"])
        timer["started"] = None
        timer["left"] = milliseconds(timer["trigger"]["seconds"]) if timer["trigger"]["repeat"] else None
        self._happen(shown, timer["trigger"])

    # ---- 位置

    def _spots(self, scenes=None):
        chosen = self.scope() if scenes is None else scenes
        return focusing.spots([self.stage(shown) for shown in chosen
                               if shown.document.kind != "Layout" or shown.document.data["focusable"]])

    @property
    def position(self):
        """コンソール操作の位置。(シーン, 部品の名前)。"""
        return self.top.focus if self.top else self.focus

    @position.setter
    def position(self, value):
        if self.top:
            self.top.focus = value
        else:
            self.focus = value

    def _spot(self, found, focus):
        """位置に当たる部品。リストの項目なら、そのリスト。"""
        return focus and next((spot for spot in found if spot.scene == focus[0] and spot.key == focus[1].partition("#")[0]), None)

    def _valid(self, focus):
        return self._spot(self._spots(self.front()), focus) is not None

    def _inside(self, spot):
        """部品に移ったときの位置。リストでは、前にいた項目か、最初の項目とする。"""
        if spot is None:
            return None
        key = spot.key
        if spot.node.element["type"] == "ListView":
            at = self.source.place(spot.scene, key, spot.node.element) if spot.node.element.get("listed") else None
            last = self.memory.get((spot.scene, key), f"{key}#0") if at is None else f"{key}#{at}"
            key = last if any(child.key.startswith(last + "/") for child in spot.node.children) else spot.node.children[0].key.rpartition("/")[0]
        return spot.scene, key

    def _note(self, scene, focus):
        if focus:
            self.memory[scene] = focus

    def _remember(self):
        # 奥への入力を止めるレイアウトの中なら、スクリーンの位置は、開く前の位置とする
        focus = self.focus
        if focus is None and self.blocker():
            focus = self.blocker().focus
        while focus and (layer := next((layer for layer in self.layouts if layer.blocks and layer.id == focus[0]), None)):
            self._note(layer.id, focus)
            focus = layer.focus
        if self.screen:
            self._note(self.screen.id, focus)
        for dialog in self.dialogs:
            self._note(dialog.id, dialog.focus)

    def _default(self, shown, focus=None):
        """表示が始まったときの位置。"""
        scenes = self.front() if shown is self.screen else [shown]
        found, setting = self._spots(scenes), shown.document.data["focus"]
        if setting["remember"]:
            before = focus or self.memory.get(shown.id)
            if spot := self._spot(found, before):
                return before if spot.node.element["type"] != "ListView" or self.stage(self._scene(before[0])).find(before[1]) else self._inside(spot)
        spot = focusing.named(found, shown.id, setting["initial"]) if setting["initial"] else None
        return self._inside(spot or focusing.first(found))

    def _place(self, focus):
        base, blocker = self.base(), self.blocker()
        if blocker is None:
            self.focus = self._default(self.screen or base[-1], focus) if base else None
        elif not (focus and focus[0] != blocker.id and self._valid(focus)):
            self.focus = self._default(blocker, focus) or (self.focus if self._valid(self.focus) else self._inside(focusing.first(self._spots(self.front()))))
        else:
            self.focus = self._aligned(focus)

    def _scene(self, id):
        return next(shown for shown in self.scenes()[::-1] if shown.id == id)

    def _set_position(self, focus, sound=True):
        """位置を移し、移ってきたことを知らせる。"""
        old = self.position
        if focus is None or focus == old:
            return False
        self.position = focus
        shown, key = self._scene(focus[0]), focus[1]
        if "#" in key:
            self.memory[focus[0], key.partition("#")[0]] = key
            self._choose_row(shown, key.partition("#")[0], int(key.rpartition("#")[2]))
        if sound:
            self.play(self.project["se"]["focus"])
        node = self.stage(shown).find(key.partition("#")[0])
        if old is None or old[0] != focus[0] or old[1].partition("#")[0] != node.key:
            self._interact(shown, node, "Focused")
        if "#" in key:
            self._interact(shown, node, "ItemFocused")
        return True

    def _reveal(self, focus, shown=None):
        """位置が見えるように、スクロールする部品を動かす。"""
        shown = shown or self._scene(focus[0])
        depth = 0
        while True:
            node = self._target(self.stage(shown), focus[1])
            parents = []
            inner = node
            while inner := inner.parent:
                if inner.content is not None:
                    parents.append(inner)
            if depth >= len(parents):
                return
            outer = parents[depth]
            depth += 1
            back = layout.inverse(outer.matrix)
            if back is None:
                return
            left, bottom, right, top = layout.bounds(layout.multiply(back, node.matrix), node.size)
            x = max(0.0, right - outer.size[0]) or min(0.0, left)
            y = max(0.0, -bottom) or min(0.0, outer.size[1] - top)
            if abs(x) > 0.001 or abs(y) > 0.001:
                self._scroll_by(shown, outer, x, y)

    def _scroll_by(self, shown, node, x, y):
        """内容を、右と下へ進む向きを正として動かす。動いたかを返す。"""
        element = node.element
        ways = (element["direction"] == "Horizontal", element["direction"] == "Vertical") if element["type"] == "ListView" \
            else (element["horizontal"], element["vertical"])
        new = tuple(min(max(0.0, now + move * way), max(0.0, whole - size))
                    for now, move, way, whole, size in zip(node.offset, (x, y), ways, node.content, node.size))
        shown.scroll[node.key] = new
        return new != node.offset

    @staticmethod
    def _target(stage, key):
        """位置が指す部品。リストの項目なら、項目の根。"""
        for node in stage.walk():
            if node.key == key or "#" in key and node.key.rpartition("/")[0] == key and node.parent.element["type"] == "ListView":
                return node
        return None

    def cursor(self):
        """コンソール操作用のカーソルを表示する (シーン, 部品の名前)。なければ None。"""
        if self.ended:
            return None
        if self.mode in CONSOLES:
            return self.position
        if self.mode != TOUCH and self.project["cursor"]["hover"] == "Focus":
            return self.hover()
        return None

    def drawn_cursor(self):
        """cursor のうち、実際に描くもの。フェードで覆っている間は、手前に残らないように隠す。"""
        fade = self.fade()
        return None if fade and fade[1] > 0 else self.cursor()

    # ---- 部品の操作

    def _interaction(self, node, event):
        """部品の操作に対応する、置いた側のきっかけ。"""
        outer = focusing.holder(node)
        if outer is node:
            names = {event}
        else:
            events = self.model.prefabs[outer.element["prefab"]].data["events"]
            names = {name for name, item in events.items() if item["element"] == node.element["id"] and item["event"] == event}
        return next((item for item in outer.element.get("interactions", ()) if item["event"] in names), None)

    def _interact(self, shown, node, event, before=()):
        self._happen(shown, self._interaction(node, event), before)

    def _reacts(self, shown, node):
        """操作に反応するか。"""
        kind = node.element["type"]
        if not node.enabled or node.frozen or kind not in OPERABLE:
            return False
        if kind != "Button":
            return True
        return any(item and self._actions(shown, item) for item in (self._interaction(node, "Click"), self._interaction(node, "LongPress")))

    def _decide(self, actions, cancels=False):
        """決定の音。キャンセルのボタンなら、キャンセルの音。動作に PlaySe があれば鳴らさない。"""
        def has(items):
            return any(item["action"] == "PlaySe" or item["action"] == "Branch" and any(has(case["actions"]) for case in item["cases"]) for item in items)
        if not has(actions):
            self.play(self.project["se"]["cancel" if cancels else "submit"])

    def _activate(self, shown, node, key):
        """部品を決定する。"""
        if shown.common:
            self._press_common(shown, int(node.key.removeprefix("Button")))
            return "Accepted"
        kind, element = node.element["type"], node.element
        if kind == "ListView":
            item = self._target(self.stage(shown), key)
            if not item or not item.enabled:
                self.play(self.project["se"]["disabled"])
                return "Disabled"
            self._choose_row(shown, node.key, int(key.rpartition("#")[2]))
            if element["indexKey"]:
                self._indices[element["indexKey"]] = int(key.rpartition("#")[2])
        event = dict(Button="Click", TabButton="Selected", CheckBox="ValueChanged", RadioButton="ValueChanged", ListView="ItemSubmit").get(kind)
        found = event and self._interaction(node, event)
        actions = self._actions(shown, found) if found else ()
        if kind == "Slider" or kind == "Button" and not actions or element.get("selected") is True and kind in ("TabButton", "RadioButton"):
            return "Accepted"
        self._decide(actions, self.cancel_button(shown) is not None and self.cancel_button(shown).key == node.key)
        if kind == "TextInput":
            self.editing = shown, node.key
        elif kind == "DropDown":
            names = [option["id"] for option in element["options"]]
            self.popup = [shown, node.key, names.index(element["selected"]) if element["selected"] in names else 0] if names else None
        elif kind == "TabButton":
            self._choose(shown, node)
            before = [dict(action="OpenLayout", layout=element["layout"])] if element["layout"] else []
            self._interact(shown, node, "Selected", before)
        elif kind == "CheckBox":
            self._change_value(shown, node, checked=not element["checked"])
        elif kind == "RadioButton":
            self._choose(shown, node)
            self._interact(shown, node, "ValueChanged")
        else:
            self._interact(shown, node, event)
        return "Accepted"

    def _change_value(self, shown, node, **values):
        if any(node.element[key] != value for key, value in values.items()):
            shown.values.setdefault(node.key, {}).update(values)
            self._interact(shown, node, "ValueChanged")

    def _choose(self, shown, node):
        """同じグループの中で、1 つだけを選ぶ。"""
        self._note_tab(node)
        if node.parent is not None and node.parent.element.get("listed") and self._choose_row(shown, node.parent.key, node.number):
            return
        for other in self.stage(shown).walk():
            if other.element["type"] == node.element["type"] and focusing.group_of(other) == focusing.group_of(node):
                shown.values.setdefault(other.key, {})["selected"] = other.key == node.key

    def _stepped(self, element, value):
        """範囲の中の、刻みに合う値。"""
        low, high, step = (float(element[key]) for key in ("min", "max", "step"))
        value = float(value)
        if step:
            value = low + round((value - low) / step) * step
        return round(min(max(value, low), high), 6)

    def set_value(self, scene, key, value):
        """スライダーや入力欄などの値を変える。"""
        self._steps = 0
        shown = self._scene(scene)
        node = self.stage(shown).find(key)
        element, kind = node.element, node.element["type"]
        wrong = Problem("INVALID_VALUE", f"{key} の値を {value!r} にはできません。", scene=scene, element=node.element["id"], value=value)
        number = isinstance(value, (int, float)) and not isinstance(value, bool) or type(value).__name__ == "Decimal"
        if kind == "Slider" and number and element["min"] <= value <= element["max"]:
            change = dict(value=self._stepped(element, value))
        elif kind == "TextInput" and isinstance(value, str):
            try:
                if value and element["inputType"] in ("Integer", "Number"):
                    dict(Integer=int, Number=float)[element["inputType"]](value)
            except ValueError:
                raise wrong from None
            if element["maxLength"] and len(value) > element["maxLength"] or "\n" in value and not element["multiline"]:
                raise wrong
            change = dict(value=value)
        elif kind == "CheckBox" and isinstance(value, bool):
            change = dict(checked=value)
        elif kind == "DropDown" and value in [option["id"] for option in element["options"]]:
            change = dict(selected=value)
        else:
            raise wrong
        if not self.operable or shown not in self.scope():
            return "Blocked"
        if node.frozen:
            return "Blocked"
        if not node.enabled:
            return "Disabled"
        self._change_value(shown, node, **change)
        if self.popup and self.popup[1] == key:
            self.popup = None
        self._pump()
        return "Accepted"

    # ---- ポインター操作

    def _catch(self, point):
        """点にある、最も手前の部品。(シーン, 部品, 位置の名前)。土台は、塗ってあれば後ろへの操作を止める。"""
        for shown in self.scope()[::-1]:
            for node in list(self.stage(shown).walk())[::-1]:
                kind = node.element["type"]
                solid = focusing.solid(node) or shown.common and kind in ("Panel", "ScrollArea")
                if (kind not in OPERABLE and not solid) or focusing.in_list(node) or not self._holds(node, point):
                    continue
                key = node.key
                if kind == "ListView":
                    item = next((child for child in node.children if self._holds(child, point)), None)
                    key = item.key.rpartition("/")[0] if item else key
                return shown, node, key
        return None

    @staticmethod
    def _holds(node, point):
        for matrix, size in (*node.clips, (node.matrix, node.size)):
            back = layout.inverse(matrix)
            if back is None:
                return False
            x, y = layout.apply(back, point)
            if not (0 <= x < size[0] and 0 <= y < size[1]):
                return False
        return True

    def hover(self):
        """マウスを重ねている、反応する部品。(シーン, 名前)。"""
        if self.mode not in (MOUSE, STICK) or self.mouse is None or not self.operable:
            return None
        found = self._catch(self.mouse)
        if not found or not self._reacts(*found[:2]) or found[1].element["type"] == "ListView" and "#" not in found[2]:
            return None
        if "#" in found[2] and not self._target(self.stage(found[0]), found[2]).enabled:
            return None
        return found[0].id, found[2]

    def _follow(self, found):
        """ポインターで選んだ部品に、コンソール操作の位置を移す。"""
        shown, node, key = found
        listed = node.element["type"] == "ListView" and "#" not in key
        if node.element["type"] in OPERABLE and not listed and self._spot(self._spots(), (shown.id, key)):
            self._set_position((shown.id, key))

    def pointer_move(self, point):
        """マウスを動かす。point が None なら、画面の外へ出す。"""
        self._steps = 0
        touching = self.mode == TOUCH and self.pressed
        if not touching:
            if point is None and self.mode not in (MOUSE, TOUCH):
                return  # 隠しているマウスが外へ出ても、モードを変えない
            self._change_mode(MOUSE)
            self.mouse = point
        self._point(point)
        self._pump()

    def _point(self, point):
        """指す点が動いた。反応する部品に重なっていれば、その場所を返す。"""
        if self.pressed:
            self._drag(point)
        elif hover := self.hover():
            found = self._catch(point)
            if (found[0].id, found[2]) == hover:
                self._follow(found)
            return hover
        elif self.operable and point is not None and self.mode in (MOUSE, STICK) and (found := self._catch(point)) and "#" in found[2] and found[1].element.get("listed"):
            # テーブルから読む一覧では、無効の項目も選べる
            self._follow(found)
        return None

    # ---- 入力モード

    def _change_mode(self, mode):
        """入力モードを変える。変わったら True。押している途中のものは、取りやめる。"""
        if mode == self.mode:
            return False
        if mode == STICK:
            # コンソール操作からは、カーソルのある部品に、ポインターを出す
            if self.mode in CONSOLES or self.mouse is None:
                self.mouse = self._center()
            self.mouse = tuple(min(max(0.0, value), size - 0.001) for value, size in zip(self.mouse, self.area))
        self.mode, self.pressed, self.held = mode, None, None
        return True

    def _center(self):
        """カーソルのある部品の中央。なければ、画面の中央。"""
        node = self.position and self._target(self.stage(self._scene(self.position[0])), self.position[1])
        return layout.apply(node.matrix, [size / 2 for size in node.size]) if node else tuple(size / 2 for size in self.area)

    @staticmethod
    def _tilt(stick):
        """倒した深さ。遊びの範囲は 0、最大を 1 とする。"""
        return max(0.0, min(1.0, math.hypot(*stick)) - DEAD) / (1 - DEAD)

    def tilt(self, left=(0, 0), right=(0, 0)):
        """スティックを倒す。戻すまで、advance で進めた時間だけ働く。右と上を正とする。"""
        self.sticks = tuple(map(float, left)), tuple(map(float, right))
        if self.ended:
            return "Blocked"
        moving, scrolling = map(self._tilt, self.sticks)
        if moving:
            self._change_mode(STICK)
            self._over = self.hover()
        elif scrolling and self.mode != STICK:
            self._change_mode(GAMEPAD)
        self._pump()
        return "Accepted" if moving or scrolling else "Unused"

    def _steer(self, seconds):
        """スティックで、ポインターと、動かせる領域を動かす。"""
        left, right = self.sticks
        setting = self.project["cursor"]["stick"]
        if self.ended:
            return
        if (depth := self._tilt(left)) and self.mode == STICK:
            step = depth ** 2 / math.hypot(*left) * float(setting["speed"]) * self.area[1] * seconds
            if self._over and not self.pressed:
                step *= float(setting["slow"])
            self.mouse = tuple(min(max(0.0, now + way * step), size - 0.001) for now, way, size in zip(self.mouse, left, self.area))
            self._over = self._point(self.mouse)
        if (depth := self._tilt(right)) and self.operable and self.mode in (GAMEPAD, STICK):
            step = depth ** 2 / math.hypot(*right) * float(setting["scroll"]) * self.area[1] * seconds
            if found := self._scrollable():
                self._scroll_by(*found, right[0] * step, -right[1] * step)

    def _scrollable(self):
        """右スティックで動かす (シーン, 部品)。"""
        if self.mode == STICK:
            found = self._catch(self.mouse)
            area = found and self._scroller(found[0], found[1].key)
            return area and (found[0], area)
        if self.position:
            shown = self._scene(self.position[0])
            node = self._target(self.stage(shown), self.position[1])
            while node and node.parent and focusing.in_list(node):
                node = node.parent
            if node and (area := self._scroller(shown, node.key)):
                return shown, area
        for shown in self.scope()[::-1]:
            for node in list(self.stage(shown).walk())[::-1]:
                if node.content is not None and not node.frozen and self._scroller(shown, node.key) and any(whole > size for whole, size in zip(node.content, node.size)):
                    return shown, node
        return None

    def pointer_down(self, point, touch=False):
        """押す。結果は Accepted、Blocked、Disabled、Missed。"""
        self._steps = 0
        self._change_mode(TOUCH if touch else MOUSE)
        self.mouse = None if touch else point
        return self._push(point)

    def _push(self, point):
        """指す点を押す。"""
        self.pressed = self.held = None
        if not self.operable:
            return "Blocked"
        if self.editing:
            self.editing = None
        if self.popup:
            shown, key, index = self.popup
            node = self.stage(shown).find(key)
            self.popup = None
            bottom, row, rows = showing.popup_box(node, self.area)
            x, y = layout.apply(layout.inverse(node.matrix), point)
            if 0 <= x < node.size[0] and bottom <= y < bottom + row * rows:
                options = node.element["options"]
                line = showing.first_row(index, rows, len(options)) + rows - 1 - int((y - bottom) // row)
                self._decide(())
                self._change_value(shown, node, selected=options[line]["id"])
            self._pump()
            return "Accepted"
        found = self._catch(point)
        self.pressed = dict(found=found, start=point, last=point, dragged=False, done=False)
        if found and found[1].element["type"] in OPERABLE:
            shown, node, key = found
            if node.frozen:
                self.pressed["done"] = True
                return "Blocked"
            if not node.enabled:
                self.play(self.project["se"]["disabled"])
                self.pressed["done"] = True
                return "Disabled"
            self._follow(found)
            if node.element["type"] == "Slider":
                self._slide(shown, node, point)
            elif node.element["type"] == "Button":
                self._hold_button(shown, node, self.pressed)
        self._pump()
        return "Accepted" if found else "Missed"

    def _hold_button(self, shown, node, mark):
        """押し続けたときの LongPress。"""
        item = self._interaction(node, "LongPress")
        if item and self._actions(shown, item):
            def fire():
                if (self.pressed is mark or self.held is mark) and not mark["done"] and not mark.get("dragged") and self.operable:
                    mark["done"] = True
                    self._decide(self._actions(shown, item))
                    self._happen(shown, item)
            self._later(milliseconds(node.element["longPress"]), fire)
            return True
        return False

    def _slide(self, shown, node, point):
        """溝の中の点に合う値にする。"""
        element, axis = node.element, 0 if node.element["direction"] == "Horizontal" else 1
        handle = float(element["handleSize"][axis]) if element["handleSize"] else min(node.size)
        where = layout.apply(layout.inverse(node.matrix), point)[axis] - handle / 2
        share = min(1.0, max(0.0, where / max(node.size[axis] - handle, 0.001)))
        low, high = float(element["min"]), float(element["max"])
        self._change_value(shown, node, value=self._stepped(element, low + (high - low) * share))

    def _drag(self, point):
        press = self.pressed
        if point is None or not self.operable:
            return
        if not press["dragged"] and max(abs(a - b) for a, b in zip(point, press["start"])) <= DRAG:
            return
        found = press["found"]
        if found and found[1].frozen:
            return
        if found and found[1].element["type"] == "Slider":
            press["dragged"] = True
            self._slide(found[0], self.stage(found[0]).find(found[1].key), point)
        elif found:
            area = self._scroller(found[0], found[1].key)
            if area:
                press["dragged"] = True
                back = layout.inverse(area.matrix)
                (a, b), (c, d) = layout.apply(back, press["last"]), layout.apply(back, point)
                self._scroll_by(found[0], area, a - c, d - b)
        press["last"] = point

    def _scroller(self, shown, key):
        """部品自身か親のうち、動かせるもの。"""
        node = self.stage(shown).find(key)
        while node and (node.frozen or node.content is None or all(whole <= size for whole, size in zip(node.content, node.size))):
            node = node.parent
        return node

    def pointer_up(self, point):
        """離す。押したときと同じ部品の上なら、決定する。"""
        self._steps = 0
        press, self.pressed = self.pressed, None
        result = "Accepted"
        if press and not press["dragged"] and not press["done"]:
            found = self._catch(point) if self.operable else None
            if not self.operable:
                result = "Blocked"
            elif press["found"] is None and found is None:
                dialog = self.top
                if dialog and dialog.document.data["closeOnBackdrop"]:
                    self._cancel(dialog)
                else:
                    result = "Missed"
            elif found and press["found"] and (found[0], found[2]) == (press["found"][0], press["found"][2]) and found[1].element["type"] in OPERABLE:
                if found[1].element["type"] != "ListView" or "#" in found[2]:
                    result = self._activate(*found)
        self._pump()
        return result

    def wheel(self, point, x, y):
        """右と下へ進む向きを正として、内容を動かす。"""
        self._change_mode(MOUSE)
        self.mouse = point
        found = self._catch(point) if self.operable else None
        area = found and self._scroller(found[0], found[1].key)
        moved = bool(area) and self._scroll_by(found[0], area, x, y)
        self._pump()
        return "Accepted" if moved else "Unused"

    def cancel_button(self, shown):
        """キャンセルの入力で使うボタン。指定がないか、表示していなければ None。"""
        name = shown.document.data.get("cancelElement")
        return name and next((node for node in self.stage(shown).walk() if node.element["type"] == "Button" and not node.frozen and not focusing.in_list(node)
                              and focusing.holder(node).element["id"] == name), None)

    def _button_for(self, shown, name):
        """入力に対応する、表示中のボタン。"""
        return next((node for node in self.stage(shown).walk() if node.element["type"] == "Button" and node.element["input"] == name and not node.frozen and not focusing.in_list(node)), None)

    def _use_cancel(self, shown, node, switched):
        """キャンセルのボタンへカーソルを移すか、実行する。"""
        if not node.enabled:
            self.play(self.project["se"]["disabled"])
            return "Disabled"
        place = shown.id, node.key
        if self.mode in CONSOLES and self._spot(self._spots(), place):
            if self.position != place:
                self.play(self.project["se"]["cancel"])
                self._set_position(place, False)
                self._reveal(place)
                return "Accepted"
            if switched:
                return "Switched"
        return self._activate(shown, node, node.key)

    def _cancel(self, dialog):
        """cancelResult でダイアログを閉じる。汎用ダイアログでは、外側を押したときだけ使う。"""
        result = dialog.document.data["cancelResult"]
        if result is None:
            return False
        self.play(self.project["se"]["cancel"])
        self.queue.append((dialog, None, [dict(action="CloseDialog", result=result)], []))
        return True

    # ---- 汎用ダイアログ

    def _press_common(self, dialog, index):
        """ボタンを押す。戻り値の動作に合わせて、音を鳴らす。"""
        if index == dialog.action["cancelButton"]:
            self.play(self.project["se"]["cancel"])
        else:
            self._decide(dialog.action["results"].get(str(index), ()))
        self._interact(dialog, self.stage(dialog).find(f"Button{index}"), "Click")

    def _common(self, dialog, name, switched):
        """汎用ダイアログへの入力。"""
        many, now = len(dialog.action["buttons"]), int(dialog.focus[1].removeprefix("Button"))
        if name == "Submit":
            self._press_common(dialog, now)
        elif name in ("Left", "Right") and many > 1:
            return self._set_position((dialog.id, f"Button{(now + (1 if name == 'Right' else -1)) % many}"))
        elif name == "Cancel" and (wanted := dialog.action["cancelButton"]) is not None:
            if self.mode not in CONSOLES:
                self._press_common(dialog, wanted)
            elif wanted != now:
                self.play(self.project["se"]["cancel"])
                self._set_position((dialog.id, f"Button{wanted}"), False)
            elif not switched:
                self._press_common(dialog, now)
        elif name in SCROLLS and SCROLLS[name][0] in dialog.lines:
            part, way = SCROLLS[name]
            moved = self._scroll_by(dialog, self.stage(dialog).find(part), 0, way * dialog.lines[part])
            if moved:
                self.play(self.project["se"]["focus"])
            return moved
        else:
            return False
        return True

    # ---- コンソール操作

    def _mode_after(self, name, device):
        """論理的な入力で変わる入力モード。"""
        if device == "Mouse":
            return MOUSE
        if name in DIRECTIONS:
            return KEYBOARD if device == "Keyboard" else GAMEPAD
        if device == "Gamepad":
            return STICK if self.mode == STICK else GAMEPAD
        return KEYBOARD if name == "Submit" or self.mode in (GAMEPAD, STICK) else self.mode

    def press(self, name, device="Keyboard"):
        """論理的な入力を押す。device は Keyboard、Gamepad か、Cancel に使う Mouse（右ボタン）。

        結果は Accepted、Switched、Blocked、Disabled、Missed、Unused。
        """
        self._steps = 0
        if name not in self.project["inputs"]:
            raise Problem("UNKNOWN_ID", f"入力 {name} は存在しません。", value=name)
        if self.editing and name not in ("Submit", "Cancel"):
            return "Unused"
        self.pressed = None
        pointing = self.mode not in CONSOLES
        self._change_mode(self._mode_after(name, device))
        switched = pointing and self.mode in CONSOLES
        if self.mode == STICK and name == "Submit" and not self.editing:
            result = self._push(self.mouse)
            if self.pressed:
                self.held = dict(name=name, done=False, pointer=True)
            return result
        if switched and name in POSITIONAL and not self.editing:
            self._pump()
            return "Switched"
        if not self.operable:
            return "Blocked"
        self.held = dict(name=name, done=False)
        result = self._console(name, switched)
        if (name in DIRECTIONS or self.top and self.top.common and name in SCROLLS) and result == "Accepted":
            self._later(REPEAT_FIRST, self._repeat, self.held)
        self._pump()
        return result

    def _repeat(self, mark):
        if self.held is mark:
            if self.operable:
                self._console(mark["name"])
            self._later(REPEAT_NEXT, self._repeat, mark)

    def release(self, name):
        """論理的な入力を離す。"""
        self._steps = 0
        mark = self.held
        if mark and mark["name"] == name:
            self.held = None
            if mark.get("pointer"):
                self.pointer_up(self.mouse)
                return
            if mark.get("button") and not mark["done"] and self.operable:
                self._activate(*mark["button"])
        self._pump()

    def _console(self, name, switched=False):
        if self.editing:
            shown, key = self.editing
            self.editing = None
            if name == "Submit":
                self._interact(shown, self.stage(shown).find(key), "Submit")
            return "Accepted"
        if self.popup:
            return self._popup_input(name)
        if self.top and self.top.common:
            return "Accepted" if self._common(self.top, name, switched) else "Unused"
        if name in DIRECTIONS and self._move(name):
            return "Accepted"
        if name == "Submit" and (result := self._submit()):
            return result
        if name in ("TabPrevious", "TabNext") and self._next_tab(1 if name == "TabNext" else -1):
            return "Accepted"
        for shown in self.scope()[::-1]:
            if name == "Cancel" and (node := self.cancel_button(shown)):
                return self._use_cancel(shown, node, switched)
            if name not in guiding.FIXED and (node := self._button_for(shown, name)):
                if node.enabled:
                    return self._activate(shown, node, node.key)
                self.play(self.project["se"]["disabled"])
                return "Disabled"
            for trigger in shown.document.data["triggers"]:
                if trigger["event"] == "Input" and trigger["input"] == name:
                    actions = self._actions(shown, trigger)
                    if name == "Cancel":
                        self.play(self.project["se"]["cancel"])
                    self._happen(shown, trigger)
                    return "Accepted" if actions else "Unused"
        if name == "Cancel" and self.top and self._cancel(self.top):
            return "Accepted"
        return "Unused"

    def _popup_input(self, name):
        shown, key, index = self.popup
        node = self.stage(shown).find(key)
        options = node.element["options"]
        if name in ("Up", "Down"):
            new = (index + (1 if name == "Down" else -1)) % len(options)
            if new != index:
                self.popup[2] = new
                self.play(self.project["se"]["focus"])
        elif name == "Submit":
            self.popup = None
            self._decide(())
            self._change_value(shown, node, selected=options[index]["id"])
        elif name == "Cancel":
            self.popup = None
            self.play(self.project["se"]["cancel"])
        else:
            return "Unused"
        return "Accepted"

    def _submit(self):
        spot = self._spot(self._spots(), self.position)
        if not spot:
            return None
        shown = self._scene(spot.scene)
        if spot.node.element["type"] == "Button" and self._hold_button(shown, spot.node, self.held):
            # 長く押すかを確かめるため、離したときに決定する
            self.held["button"] = shown, spot.node, spot.key
            return "Accepted"
        return self._activate(shown, spot.node, self.position[1])

    def _move(self, direction):
        found = self._spots()
        spot = self._spot(found, self.position)
        if spot is None:
            focus = self._inside(focusing.first(found))
        else:
            shown, node = self._scene(spot.scene), spot.node
            element = node.element
            if direction in focusing.slides(node):
                low, high = float(element["min"]), float(element["max"])
                step = float(element["step"]) or (high - low) / 10
                sign = 1 if direction in ("Right", "Up") else -1
                self._change_value(shown, node, value=round(min(max(float(element["value"]) + sign * step, low), high), 6))
                return True
            focus = self._item(spot, direction)
            if focus is None:
                target = focusing.move(found, spot, direction, shown.document.data["focus"]["wrap"])
                # 外に移る先がなければ、リストの中で繰り返す
                focus = self._inside(target) or self._item(spot, direction, shown.document.data["focus"]["wrap"])
        if not self._set_position(focus):
            return False
        self._reveal(focus)
        return True

    def _item(self, spot, direction, loop=False):
        """リストの中の、次の項目。外へ移るなら None。端で止まるなら、今の項目。loop なら、端で外へ移らずに繰り返す。"""
        element = spot.node.element
        if element["type"] != "ListView":
            return None
        index, total, columns = int(self.position[1].rpartition("#")[2]), len(element["sampleItems"]), element["columns"]
        # columns は、進む向きと直交する方向に並べる数
        along = ("Down", "Up") if element["direction"] == "Vertical" else ("Right", "Left")
        across = ("Right", "Left") if element["direction"] == "Vertical" else ("Down", "Up")
        if direction in along:
            new = index + (columns if direction == along[0] else -columns)
            if new >= total and index // columns < (total - 1) // columns:
                new = total - 1
            if not 0 <= new < total:
                if element["edge"] == "Stop":
                    new = index
                elif loop or element["edge"] == "Loop":
                    column = index % columns
                    new = column if new >= total else min((total - 1) // columns * columns + column, total - 1)
        else:
            new = index + (1 if direction == across[0] else -1)
            if new // columns != index // columns:
                return None
        return (spot.scene, f"{spot.key}#{new}") if 0 <= new < total else None

    def _next_tab(self, move):
        """選択中のタブの、前か次へ移る。"""
        for shown in self.scope()[::-1]:
            tabs = [node for node in self.stage(shown).walk() if node.element["type"] == "TabButton" and not node.frozen and not focusing.in_list(node)]
            chosen = next((node for node in tabs if node.element["selected"]), None) or (tabs[0] if tabs else None)
            if chosen:
                group = [node for node in tabs if focusing.group_of(node) == focusing.group_of(chosen) and (node.enabled or node is chosen)]
                target = group[(group.index(chosen) + (move if chosen.element["selected"] else 0)) % len(group)]
                if target is not chosen or not chosen.element["selected"]:
                    if self.position and any(self.position == (shown.id, node.key) for node in group):
                        self._set_position((shown.id, target.key), False)
                    self._activate(shown, target, target.key)
                return True
        return False

    # ---- 見せ方

    def _states(self, shown):
        """部品に加える状態。リストの項目では、項目の名前をキーとする。"""
        found = {}

        def add(focus, state):
            if focus and focus[0] == shown.id:
                found.setdefault(focus[1], set()).add(state)
        add(self.cursor(), "Focused")
        add(self.hover(), "Hover")
        if self.pressed and self.pressed["found"] and not self.pressed["dragged"] and not self.pressed["done"]:
            holder, node, key = self.pressed["found"]
            if self._reacts(holder, node):
                add((holder.id, key), "Pressed")
        if self.held and self.held.get("button") and not self.held["done"]:
            add((self.held["button"][0].id, self.held["button"][2]), "Pressed")
        return found

    def _mark(self):
        """状態が変わった部品と時刻を覚える。見た目を少しずつ変えるために使う。"""
        if not any(style["stateDuration"] for style in self.model.styles.data["styles"].values()):
            return
        for shown in self.scenes():
            for node in self.stage(shown, False).walk():
                old = shown.marks.get(node.key)
                if old is None:
                    shown.marks[node.key] = node.states, node.states, -10**9
                elif old[0] != node.states:
                    shown.marks[node.key] = node.states, old[0], self.now

    def views(self):
        """奥から手前の順の View。"""
        found = []
        for shown in self.scenes():
            live = self._live(shown)
            for key, (_, before, since) in shown.marks.items():
                live.setdefault(key, {})["was"] = before, self.now - since
            share = 1.0
            if shown.document.kind == "Dialog" and shown.phase != "Shown":
                passed = min(1.0, (self.now - shown.since) / shown.length) if shown.length else 1.0
                share = dict(Before=0.0, Enter=passed, Exit=1 - passed)[shown.phase]
            popup = (self.popup[1], self.popup[2]) if self.popup and self.popup[0] is shown else None
            found.append(showing.View(Stage(self.model, shown.document, self.area, live, device=self.device, **self._sources(shown)), self.pose(shown), share, shown.shift, popup))
        if bar := self.guide_bar():
            found.append(showing.View(Stage(self.model, bar.document, self.area, device=self.device, source=self.source)))
        return found

    @property
    def device(self):
        return guiding.Device(self.mode, self.pad)

    def guide_bar(self):
        """共通のガイドの、組み立てた結果。"""
        documents = [shown.document for shown in self.scope()[::-1]]
        key = *map(id, documents), self.area, self.device
        # 毎回の描画で組み立て直さない。文書は、使い回されないように覚えておく
        if self._bar[0] != key:
            self._bar = key, documents, assembling.guide_bar(self.model, self.fonts, documents, self.area, self.device)
        return self._bar[2]

    def items(self, painter):
        """今の画面を描く一覧。"""
        views, cursor = self.views(), self.drawn_cursor()
        node = None
        if cursor:
            view = next((view for view in views[::-1] if view.stage.document.id == cursor[0]), None)
            node = view and self._target(view.stage, cursor[1])
        point = self.mouse if self.project["cursor"]["hover"] == "Pointer" and self.hover() else None
        plain = None
        if self.mode == STICK and not self.ended and (point is None or self.project["cursor"]["pointer"]["image"] is None):
            point, plain = None, self.mouse
        # 目立つように、濃さを 1、0.5、1 と繰り返す。描き直しを減らすため、段階に分ける
        beat = round((0.75 + 0.25 * math.cos(2 * math.pi * (self.now % BEAT) / BEAT)) * 40) / 40
        return showing.items(painter, self.area, views, node, point, self.fade(), beat, plain)
