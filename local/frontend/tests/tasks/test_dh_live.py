"""DH_Live 本机口型：音频能量映射到嘴型档位。"""

from __future__ import annotations

import math
import os
import struct
import sys
import tempfile
import unittest
import wave

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
sys.path.insert(0, os.path.join(_ROOT, "shared"))

import dh_live  # noqa: E402


class DhLiveTests(unittest.TestCase):
    def test_wav_envelope_follows_loudness(self) -> None:
        path = os.path.join(tempfile.mkdtemp(), "tone.wav")
        rate = 8000
        with wave.open(path, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(rate)
            silence = b"\x00\x00" * rate
            tone = b"".join(
                struct.pack("<h", int(12000 * math.sin(i / 8))) for i in range(rate)
            )
            wf.writeframes(silence + tone)
        values = dh_live.envelope(path, 0.25)
        self.assertGreaterEqual(len(values), 4)
        self.assertLess(values[0], values[-1])

    def test_levels_span_closed_to_open(self) -> None:
        levels = dh_live.to_levels([0.0, 0.5, 1.0], 8)
        self.assertEqual(levels, [0, 4, 7])

    def test_missing_video_reports_reason(self) -> None:
        result = dh_live.sample_video(os.path.join(tempfile.mkdtemp(), "nope.mp4"))
        self.assertFalse(result["ok"])
        self.assertTrue(result["error"])


if __name__ == "__main__":
    unittest.main()
