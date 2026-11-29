"""
VTT — Audio recorder module
Records from the default microphone into a temporary WAV file.
"""

import io
import os
import wave
import threading
import tempfile
import numpy as np
import sounddevice as sd
import soundfile as sf

SAMPLE_RATE = 16000
CHANNELS = 1


def _get_default_device() -> int | None:
    """Read MIC_DEVICE_INDEX from env, fall back to system default (None)."""
    raw = os.environ.get("MIC_DEVICE_INDEX", "").strip()
    if raw.lstrip("-").isdigit():
        return int(raw)
    return None


class Recorder:
    """
    Stateful audio recorder.

    Usage:
        rec = Recorder()
        rec.start()
        # ... user speaks ...
        wav_bytes = rec.stop()   # returns WAV bytes, empty bytes if nothing recorded
    """

    def __init__(self, sample_rate: int = SAMPLE_RATE, device: int | None = None):
        self.sample_rate = sample_rate
        self.device = device if device is not None else _get_default_device()
        self._frames: list = []
        self._stream = None
        self._lock = threading.Lock()
        self.is_recording = False

    def start(self):
        """Begin recording from the configured microphone."""
        if self.is_recording:
            return
        with self._lock:
            self._frames = []
            self.is_recording = True

        self._stream = sd.InputStream(
            samplerate=self.sample_rate,
            channels=CHANNELS,
            dtype="int16",
            device=self.device,
            callback=self._callback,
        )
        self._stream.start()

    def stop(self) -> bytes:
        """Stop recording and return the captured audio as WAV bytes."""
        if not self.is_recording:
            return b""

        self.is_recording = False
        if self._stream:
            self._stream.stop()
            self._stream.close()
            self._stream = None

        with self._lock:
            frames = list(self._frames)

        if not frames:
            return b""

        audio = np.concatenate(frames, axis=0)
        return _to_wav_bytes(audio, self.sample_rate)

    def _callback(self, indata: np.ndarray, frames, time, status):
        with self._lock:
            if self.is_recording:
                self._frames.append(indata.copy())


def _to_wav_bytes(audio: np.ndarray, sample_rate: int) -> bytes:
    """Convert a numpy int16 array to WAV bytes in memory."""
    buf = io.BytesIO()
    sf.write(buf, audio, sample_rate, format="WAV", subtype="PCM_16")
    buf.seek(0)
    return buf.read()
