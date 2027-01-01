"""プレビューの 1 回分の再生。進行は core/player.py が行い、ここでは音、描画、人間の答えとつなぐ。"""

from ..adapters import images, sounds
from ..core.player import Player
from ..core.problem import Problem, Problems
from .compositor import Compositor


class Playback:
    """same_branch なら、同じ分岐で、前と同じ行き先を選ぶ。answers は、最初から再生し直しても使い続ける。"""

    def __init__(self, project, area, audio, scene=None, screen=None, *, same_branch=False, manual_calls=False, answers=None, state=None, caller=None):
        """state と caller は、始めるステートと、その遷移元。"""
        self.project, self.audio, self.same_branch = project, audio, same_branch
        self.answers = {} if answers is None else answers
        self.player, self.error, self.heard = None, "", 0
        self.painter = images.painter(project)
        self.compositor = Compositor(self.painter.smooth)
        assets = project.model.assets.data["assets"]
        self.paths = {name: sounds.place(project, item["path"]) for name, item in assets.items() if item["kind"] in ("Bgm", "Se")}

        def begin():
            self.player = Player(project.model, area, self.painter.fonts, scene, screen, manual_calls, state, caller)
        self.run(begin)

    @property
    def running(self):
        return self.player is not None and not self.error and not self.player.ended

    def run(self, action, *args):
        """操作か、時間を進める処理を行う。データの誤りに達したら、再生を止める。"""
        if self.error:
            return None
        result = problem = None
        try:
            result = action(*args)
            if self.player:
                self._answer()
        except (Problem, Problems) as exc:
            problem = exc
        self._sound()
        if problem:
            self.fail(problem)
        return result

    def fail(self, exc):
        self.error = str(exc) or type(exc).__name__
        self.audio.stop()

    def advance(self, amount):
        self.run(self.player.advance, amount)
        self.audio.advance(amount)

    def draw(self):
        """描き直したら True。"""
        try:
            return self.player is not None and self.compositor.draw(self.player.area, self.player.items(self.painter))
        except (Problem, Problems) as exc:
            self.fail(exc)
            return False

    # ---- 音

    def _sound(self):
        if not self.player:
            return
        for item in self.player.sounds[self.heard:]:
            path = self.paths.get(item["asset"])
            if item["kind"] == "Se":
                if path:
                    self.audio.play_se(path, item["volume"])
            else:
                self.audio.play_bgm(path, item.get("volume", 1.0), item["fade"])
        self.heard = len(self.player.sounds)

    # ---- 分岐と、ランタイムの処理

    def _branch(self):
        """答えを待っている分岐を区別する印。"""
        entry = next(item for item in reversed(self.player.log) if item["action"] == "Branch" and "name" not in item)
        return entry["scene"], entry["trigger"], tuple(self.player.question.names)

    def _answer(self):
        while self.same_branch and self.player.question and (name := self.answers.get(self._branch())) is not None:
            self.player.answer(name)

    def choose(self, name):
        if self.player.question:
            self.answers[self._branch()] = name
            self.run(self.player.answer, name)

    def set_same_branch(self, on):
        self.same_branch = on
        self.run(lambda: None)

    def set_manual_calls(self, on):
        """手動をやめたら、待っている処理をすべて完了する。"""
        self.player.manual_calls = on
        while not on and self.player.calls and not self.error:
            self.run(self.player.finish_call)
