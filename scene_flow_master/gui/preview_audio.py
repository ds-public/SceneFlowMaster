"""Qt Multimedia によるプレビュー専用の音声接続。

コピー元: EventSceneMaster event_scene_master/preview_audio.py
コミット: 541504d
変更点: SE は、カーソルの移動に遅れないよう、WAV なら QSoundEffect を使い回して鳴らす。左右の位置と高さの指定を除いた。
"""

from io import BytesIO
from pathlib import Path
import struct

from PySide6.QtCore import QIODevice, QObject, QUrl, Signal
from PySide6.QtMultimedia import QAudio, QAudioDecoder, QAudioFormat, QAudioOutput, QAudioSink, QMediaDevices, QMediaPlayer, QSoundEffect

# 1 フレーム（左右の 16 ビット）のバイト数
FRAME = 4
# 出力側に先に渡しておく秒数。画面の処理が長引いても、この間は途切れない
AHEAD = .5


def _loop_range(path):
    """書き出し済みのループ範囲と、1 秒のサンプル数を (開始, 終了, サンプル数) で返す。なければ None。"""
    with path.open("rb") as stream:
        if path.suffix.lower() == ".wav":
            stream.seek(12)
            rate = None
            points = None
            while len(head := stream.read(8)) == 8:
                tag, size = struct.unpack("<4sI", head)
                end = stream.tell() + size + size % 2
                if tag == b"fmt " and size >= 8:
                    rate = struct.unpack("<HHI", stream.read(8))[2]
                if tag == b"smpl" and size >= 60:
                    values = struct.unpack("<15I", stream.read(60))
                    if values[7] and values[10] == 0:
                        points = values[11], values[12] + 1
                if rate and points and points[0] < points[1]:
                    return (*points, rate)
                stream.seek(end)
        else:
            packets = []
            packet = bytearray()
            while len(packets) < 2 and len(head := stream.read(27)) == 27 and head.startswith(b"OggS"):
                segments = stream.read(head[26])
                for size in segments:
                    packet.extend(stream.read(size))
                    if len(packet) > 1024 * 1024:
                        return None
                    if size < 255:
                        packets.append(bytes(packet))
                        packet.clear()
                    if len(packets) == 2:
                        break
            if len(packets) == 2 and packets[0].startswith(b"\x01vorbis") and packets[1].startswith(b"\x03vorbis"):
                try:
                    rate = struct.unpack_from("<I", packets[0], 12)[0]
                    comments = BytesIO(packets[1][7:])
                    vendor_size = struct.unpack("<I", comments.read(4))[0]
                    comments.seek(vendor_size, 1)
                    count = struct.unpack("<I", comments.read(4))[0]
                    values = {}
                    for _ in range(count):
                        length = struct.unpack("<I", comments.read(4))[0]
                        key, _, value = comments.read(length).partition(b"=")
                        if key.upper() in (b"LOOPSTART", b"LOOPLENGTH"):
                            values[key.upper()] = int(value)
                    start, length = values[b"LOOPSTART"], values[b"LOOPLENGTH"]
                    if rate and start >= 0 and length > 0:
                        return start, start + length, rate
                except (KeyError, ValueError, struct.error):
                    return None
    return None


def _stereo(rate):
    found = QAudioFormat()
    found.setChannelCount(2)
    found.setSampleRate(rate)
    found.setSampleFormat(QAudioFormat.SampleFormat.Int16)
    return found


def _decoder(parent, path, form, ready, finished, failed):
    """path を form の形に展開する QAudioDecoder。"""
    decoder = QAudioDecoder(parent)
    decoder.setAudioFormat(form)
    decoder.bufferReady.connect(ready)
    decoder.finished.connect(finished)
    decoder.error.connect(lambda error: failed(decoder.errorString() or str(error)))
    decoder.setSource(QUrl.fromLocalFile(str(path)))
    return decoder


class _LoopStream(QIODevice):
    """展開した音を、ループの終わりから始まりへ、サンプル単位でつないで渡し続ける。loop は (開始, 終了) のフレーム。"""

    def __init__(self, parent, loop):
        super().__init__(parent)
        self.pcm, self.place, self.complete = bytearray(), 0, False
        self.first, self.last = (point * FRAME for point in loop) if loop else (0, None)

    def finish(self):
        """すべて展開した。範囲がファイルに合わなければ、全体を繰り返す。"""
        self.complete = True
        if self.last is None or self.last > len(self.pcm):
            self.first, self.last = 0, len(self.pcm)

    def isSequential(self):
        return True

    def bytesAvailable(self):
        # 終わりはない。まだ展開していない間も、無音を渡せる
        return 1 << 20

    def readData(self, size):
        size -= size % FRAME
        found = bytearray()
        while len(found) < size:
            end = len(self.pcm) if self.last is None else min(self.last, len(self.pcm))
            part = self.pcm[self.place:min(end, self.place + size - len(found))]
            found += part
            self.place += len(part)
            if self.last and self.place >= self.last:
                self.place = self.first
            elif not part:
                found += bytes(size - len(found))
        return bytes(found)

    def writeData(self, data):
        return -1


class _LoopVoice(QObject):
    """繰り返す音（BGM）。頭出しで途切れないよう、先に展開した音を続けて送る。"""

    def __init__(self, parent, path, data, finished, failed):
        super().__init__(parent)
        self.data, self.gain, self.failed = data, data["gain"], failed
        self.closed = self.paused = False
        self.sink = None
        self.devices = QMediaDevices(self)
        self.device = QMediaDevices.defaultAudioOutput()
        loop = _loop_range(Path(path))
        rate = loop[2] if loop else 44100
        if not self.device.isNull() and not self.device.isFormatSupported(_stereo(rate)):
            rate = self.device.preferredFormat().sampleRate()
        self.format = _stereo(rate)
        self.stream = _LoopStream(self, [round(point * rate / loop[2]) for point in loop[:2]] if loop else None)
        self.stream.open(QIODevice.OpenModeFlag.ReadOnly)
        self.decoder = _decoder(self, path, self.format, self._decode, self._decoded, self._failed)
        self.devices.audioOutputsChanged.connect(self._device_changed)

    def play(self):
        self.decoder.start()

    def set_gain(self, gain):
        """フェードの途中の大きさ（0 から 1）を、指定した音量に掛ける。"""
        self.gain = gain
        if self.sink is not None:
            self.sink.setVolume(self.data["volume"] * gain)

    def set_paused(self, on):
        self.paused = on
        if self.sink is None:
            self._open()
        elif on:
            self.sink.suspend()
        else:
            self.sink.resume()

    def _decode(self):
        if self.closed:
            return
        buffer = self.decoder.read()
        if buffer.isValid():
            self.stream.pcm += bytes(buffer.constData())
            self._open()

    def _decoded(self):
        if self.closed:
            return
        self.stream.finish()
        if self.stream.pcm:
            self._open()
        else:
            self._failed("音声の中身がありません。")

    def _open(self):
        """出力側に渡す分がたまったら、鳴らし始める。残りは、鳴らしながら展開する。"""
        ready = self.stream.complete or len(self.stream.pcm) >= 2 * AHEAD * self.format.sampleRate() * FRAME
        if self.sink is not None or self.closed or self.paused or not ready or self.device.isNull():
            return
        self.sink = QAudioSink(self.device, self.format, self)
        self.sink.setBufferSize(int(AHEAD * self.format.sampleRate()) * FRAME)
        self.set_gain(self.gain)
        self.sink.stateChanged.connect(self._state)
        self.sink.start(self.stream)

    def _state(self, state):
        if state == QAudio.State.StoppedState and not self.closed and self.sink is not None and self.sink.error() != QAudio.Error.NoError:
            self._failed(f"音声を出力できません: {self.sink.error().name}")

    def _device_changed(self):
        """既定の出力先が変わったら、そちらで続きを鳴らす。"""
        found = QMediaDevices.defaultAudioOutput()
        if self.closed or found.id() == self.device.id():
            return
        self.device = found
        self._close()
        self._open()

    def _close(self):
        sink, self.sink = self.sink, None
        if sink is not None:
            sink.reset()
            sink.deleteLater()

    def _failed(self, message):
        if not self.closed:
            self.failed(message)

    def stop(self):
        self.closed = True
        self.decoder.stop()
        self.decoder.setSource(QUrl())
        self._close()
        self.deleteLater()


class _FileVoice(QObject):
    """1 回だけ鳴らす音。WAV のほかの SE に使う。鳴り始めは、_Effect より少し遅れる。"""

    def __init__(self, parent, path, volume, failed):
        super().__init__(parent)
        self.output = QAudioOutput(self)
        self.output.setVolume(volume)
        self.player = QMediaPlayer(self)
        self.player.setAudioOutput(self.output)
        self.player.errorOccurred.connect(lambda error, text: failed(text or str(error)))
        self.player.mediaStatusChanged.connect(self._status)
        self.player.setSource(QUrl.fromLocalFile(str(path)))
        self.player.play()

    def _status(self, status):
        if status in (QMediaPlayer.MediaStatus.EndOfMedia, QMediaPlayer.MediaStatus.InvalidMedia):
            self.deleteLater()

    def stop(self):
        self.player.stop()
        self.deleteLater()


class _Effect:
    """読み込んだまま使い回す SE。続けて鳴らしても前の音を切らないよう、必要なだけ増やす。"""

    MOST = 6

    def __init__(self, parent, path):
        self.parent, self.path = parent, path
        self.players = [self._make()]

    def _make(self):
        player = QSoundEffect(self.parent)
        player.setSource(QUrl.fromLocalFile(str(self.path)))
        return player

    @property
    def broken(self):
        return self.players[0].status() == QSoundEffect.Status.Error

    def play(self, volume):
        player = next((player for player in self.players if not player.isPlaying()), None)
        if player is None and len(self.players) < self.MOST:
            player = self._make()
            self.players.append(player)
        if player is None:
            player = self.players.pop(0)
            self.players.append(player)
        player.setVolume(volume)
        player.play()

    def stop(self, forever=False):
        for player in self.players:
            player.stop()
            if forever:
                player.deleteLater()


class QtAudio(QObject):
    """プレビューの BGM と SE。フェードは、advance に渡した時間で進める。"""

    failed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.effects, self.files, self.bgm, self.fading = {}, [], None, []
        self.paused = self.muted = False

    def set_muted(self, on):
        """音を消す。BGM は、消したまま進める。"""
        self.muted = on
        for item in filter(None, (self.bgm, *self.fading)):
            self._gain(item)
        if on:
            for effect in self.effects.values():
                effect.stop()
            for voice in list(self.files):
                voice.stop()

    def _gain(self, item):
        item["voice"].set_gain(0.0 if self.muted else item["gain"])

    def load(self, paths):
        """使う SE を先に読み込む。"""
        self.close()
        self.effects = {path: _Effect(self, path) for path in paths if Path(path).suffix.lower() == ".wav" and Path(path).is_file()}

    def play_se(self, path, volume):
        if self.muted:
            return
        effect = self.effects.get(path)
        if effect and not effect.broken:
            effect.play(volume)
        else:
            self.files.append(_FileVoice(self, path, volume, self.failed.emit))
            self.files[-1].destroyed.connect(lambda _=None, voice=self.files[-1]: voice in self.files and self.files.remove(voice))

    def play_bgm(self, path, volume=1.0, fade=0):
        """前の曲を fade ミリ秒で消しながら、次の曲を始める。path が None なら、消すだけとする。"""
        if self.bgm:
            self.fading.append(dict(voice=self.bgm["voice"], start=self.bgm["gain"], gain=self.bgm["gain"], length=fade, passed=0))
        self.bgm = None
        if path is not None:
            gain = 0.0 if fade else 1.0
            voice = _LoopVoice(self, path, dict(volume=volume, gain=gain), None, self.failed.emit)
            self.bgm = dict(voice=voice, gain=gain, length=fade, passed=0)
            voice.paused = self.paused
            self._gain(self.bgm)
            voice.play()
        self.advance(0)

    def advance(self, amount):
        if self.bgm and self.bgm["gain"] < 1:
            self.bgm["passed"] += amount
            self.bgm["gain"] = min(1.0, self.bgm["passed"] / self.bgm["length"])
            self._gain(self.bgm)
        for item in list(self.fading):
            item["passed"] += amount
            if item["passed"] >= item["length"]:
                item["voice"].stop()
                self.fading.remove(item)
            else:
                item["gain"] = item["start"] * (1 - item["passed"] / item["length"])
                self._gain(item)

    def set_paused(self, on):
        """BGM を、その場で止めるか、続ける。SE は短いため、最後まで鳴らす。"""
        if on != self.paused:
            self.paused = on
            for item in filter(None, (self.bgm, *self.fading)):
                item["voice"].set_paused(on)

    def stop(self):
        """鳴っている音を、すべて止める。"""
        for item in filter(None, (self.bgm, *self.fading)):
            item["voice"].stop()
        self.bgm, self.fading, self.paused = None, [], False
        for effect in self.effects.values():
            effect.stop()
        for voice in list(self.files):
            voice.stop()

    def close(self):
        self.stop()
        for effect in self.effects.values():
            effect.stop(True)
        self.effects = {}
