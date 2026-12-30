"""プレビューの音。鳴らさずに、ループ、フェード、読み込みを確かめる。"""

import os
from pathlib import Path
import struct

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("pytestqt")

from PySide6.QtMultimedia import QSoundEffect

from scene_flow_master.gui import preview_audio
from scene_flow_master.gui.preview_audio import QtAudio

SAMPLES = Path(__file__).resolve().parents[2] / "Samples"


class Voice:
    def __init__(self, parent, path, data, finished, failed):
        self.path, self.gain, self.stopped, self.paused = path, data["gain"], False, False

    def play(self):
        pass

    def set_gain(self, gain):
        self.gain = gain

    def set_paused(self, on):
        self.paused = on

    def stop(self):
        self.stopped = True


@pytest.fixture
def audio(qtbot, monkeypatch):
    monkeypatch.setattr(preview_audio, "_LoopVoice", Voice)
    found = QtAudio()
    yield found
    found.close()


def test_cross_fade(audio):
    audio.play_bgm("a", 0.8)
    first = audio.bgm["voice"]
    assert first.gain == 1
    audio.play_bgm("b", 1.0, 500)
    second = audio.bgm["voice"]
    audio.advance(250)
    assert (first.gain, second.gain) == (0.5, 0.5)
    audio.set_paused(True)
    assert first.paused and second.paused
    audio.set_paused(False)
    audio.advance(250)
    assert first.stopped and second.gain == 1 and not audio.fading
    audio.play_bgm(None, fade=200)
    audio.advance(100)
    assert audio.bgm is None and second.gain == 0.5
    audio.stop()
    assert second.stopped


def test_mute_keeps_playing(audio):
    audio.play_bgm("a")
    audio.set_muted(True)
    assert audio.bgm["voice"].gain == 0 and not audio.bgm["voice"].stopped
    audio.play_bgm("b", fade=100)
    audio.advance(100)
    assert audio.bgm["voice"].gain == 0
    audio.set_muted(False)
    assert audio.bgm["voice"].gain == 1


def test_loop_joins_end_and_start(qtbot):
    stream = preview_audio._LoopStream(None, (1, 3))
    frames = [struct.pack("<hh", value, value) for value in range(4)]
    stream.pcm += b"".join(frames)
    stream.finish()
    found = struct.unpack("<14h", stream.readData(28))[::2]
    assert found == (0, 1, 2, 1, 2, 1, 2)


def test_effects_are_ready(audio, qtbot):
    paths = [str(path) for path in sorted((SAMPLES / "ForestShop/Assets/Se").glob("*.wav"))]
    audio.load([*paths, "Missing.wav"])
    assert list(audio.effects) == paths
    qtbot.waitUntil(lambda: all(effect.players[0].status() == QSoundEffect.Status.Ready for effect in audio.effects.values()), timeout=10000)
