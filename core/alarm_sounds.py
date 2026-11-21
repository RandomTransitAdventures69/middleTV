"""Built-in alarm tones, generated locally so no audio assets are required.

The WAV files are synthesised with the standard library and cached in the
config directory. Playback uses Qt Multimedia, which MiddleTV already bundles.
If Qt Multimedia is unavailable the caller gets a clear failure instead of a
crash.
"""

import math
import struct
import wave
from dataclasses import dataclass
from pathlib import Path

from core.config import CONFIG_DIR

SAMPLE_RATE = 22050
TONE_DIRECTORY = CONFIG_DIR / "alarm_tones"
DEFAULT_TONE_ID = "chime"


@dataclass(frozen=True)
class AlarmTone:
    id: str
    label: str
    description: str


DEFAULT_TONES = (
    AlarmTone(DEFAULT_TONE_ID, "Chime (default)", "Soft bell-like three-note chime"),
    AlarmTone("beep", "Beep", "Steady repeating beeps"),
    AlarmTone("rise", "Rising", "Ascending tone"),
    AlarmTone("pulse", "Pulse", "Alternating two-tone pulse"),
)

TONE_IDS = tuple(tone.id for tone in DEFAULT_TONES)


def _fade(index, count, attack=0.04, release=0.18):
    """Short attack/release ramp to avoid clicks between notes."""
    if count <= 0:
        return 0.0
    position = index / count
    if position < attack:
        return position / attack
    if position > 1.0 - release:
        return max(0.0, (1.0 - position) / release)
    return 1.0


def _render_tone(tone_id):
    """Return 16-bit mono PCM frames for one built-in tone."""
    duration = 1.9
    total = int(SAMPLE_RATE * duration)
    samples = [0.0] * total

    if tone_id == "rise":
        for index in range(total):
            seconds = index / SAMPLE_RATE
            frequency = 440.0 + 760.0 * (seconds / duration)
            samples[index] = (
                0.30 * _fade(index, total, 0.01, 0.25)
                * math.sin(2 * math.pi * frequency * seconds)
            )
    else:
        if tone_id == "beep":
            segments = [(n * 0.36, 0.18, 880.0) for n in range(5)]
        elif tone_id == "pulse":
            segments = [
                (n * 0.28, 0.20, 660.0 if n % 2 == 0 else 990.0)
                for n in range(7)
            ]
        else:  # chime
            segments = [
                (0.00, 0.55, 523.25),
                (0.32, 0.55, 659.25),
                (0.64, 0.60, 783.99),
                (1.02, 0.90, 1046.50),
            ]
        for start, length, frequency in segments:
            first = int(start * SAMPLE_RATE)
            count = int(length * SAMPLE_RATE)
            for offset in range(count):
                index = first + offset
                if index >= total:
                    break
                seconds = offset / SAMPLE_RATE
                value = math.sin(2 * math.pi * frequency * seconds)
                if tone_id == DEFAULT_TONE_ID:
                    value += 0.30 * math.sin(4 * math.pi * frequency * seconds)
                samples[index] += 0.26 * _fade(offset, count) * value

    peak = max(1.0, max(abs(value) for value in samples))
    return b"".join(
        struct.pack("<h", int(max(-1.0, min(1.0, value / peak)) * 24000))
        for value in samples
    )


def tone_path(tone_id):
    """Path of the cached WAV file for a tone."""
    return TONE_DIRECTORY / f"{tone_id}.wav"


def ensure_tone_files():
    """Generate any missing tone files and return id -> path for all tones."""
    TONE_DIRECTORY.mkdir(parents=True, exist_ok=True)
    paths = {}
    for tone in DEFAULT_TONES:
        path = tone_path(tone.id)
        if not path.exists():
            frames = _render_tone(tone.id)
            with wave.open(str(path), "wb") as output:
                output.setnchannels(1)
                output.setsampwidth(2)
                output.setframerate(SAMPLE_RATE)
                output.writeframes(frames)
        paths[tone.id] = path
    return paths


def tone_label(tone_id):
    for tone in DEFAULT_TONES:
        if tone.id == tone_id:
            return tone.label
    return "Chime (default)"


class TonePlayer:
    """Small QSoundEffect wrapper with a no-op fallback for missing backends."""

    def __init__(self):
        self._effect = None
        self.error = ""

    def play(self, tone_id=DEFAULT_TONE_ID, *, loop=False):
        try:
            from PySide6.QtCore import QUrl
            from PySide6.QtMultimedia import QSoundEffect

            paths = ensure_tone_files()
            path = paths.get(tone_id) or paths[DEFAULT_TONE_ID]
            if self._effect is None:
                self._effect = QSoundEffect()
            self._effect.setSource(QUrl.fromLocalFile(str(path)))
            self._effect.setLoopCount(
                QSoundEffect.Loop.Infinite if loop else 1
            )
            self._effect.setVolume(0.85)
            self._effect.play()
            self.error = ""
            return True
        except Exception as error:  # pragma: no cover - depends on host backend
            self.error = str(error)
            return False

    def stop(self):
        if self._effect is not None:
            try:
                self._effect.stop()
            except RuntimeError:
                self._effect = None
