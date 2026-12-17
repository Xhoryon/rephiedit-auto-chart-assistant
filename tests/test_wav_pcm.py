"""WAV sample decoding and the public WAV-to-PEZ pipeline."""
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
import wave
import zipfile

from rephi_auto_chart.analysis import _read_wav


class WavPcmTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.wav = self.root / "synthetic.wav"

    def write_wav(self, data, width=2, channels=1, rate=8_000):
        with wave.open(str(self.wav), "wb") as writer:
            writer.setparams((channels, width, rate, 0, "NONE", "not compressed"))
            writer.writeframes(data)

    def assert_samples(self, expected):
        samples, rate = _read_wav(self.wav)
        self.assertEqual(rate, 8_000)
        self.assertEqual(samples, [value / 32768 for value in expected])

    def test_unsigned_8_bit_silence_and_endpoints(self):
        self.write_wav(bytes([0, 127, 128, 129, 255]), width=1)
        self.assert_samples([-32768, -256, 0, 256, 32512])

    def test_unsigned_stereo_is_centered_before_downmix(self):
        self.write_wav(bytes([0, 255, 128, 128, 129, 131]), width=1, channels=2)
        self.assert_samples([-256, 0, 512])

    def test_signed_stereo_preserves_legacy_floor_rounding(self):
        self.write_wav(struct.pack("<6h", -32768, 32767, 3000, 1000, -807, -806), channels=2)
        self.assert_samples([-1, 2000, -807])

    def test_signed_wide_pcm_preserves_16_bit_quantization(self):
        for width in (3, 4):
            with self.subTest(width=width):
                bits = (width - 2) * 8
                raw = (-(32768 << bits), -1, 0, (1700 << bits) + 17, (32768 << bits) - 1)
                self.write_wav(b"".join(x.to_bytes(width, "little", signed=True) for x in raw), width=width)
                self.assert_samples([-32768, -1, 0, 1700, 32767])

    def test_multichannel_is_rejected_instead_of_misreading_interleaved_frames(self):
        self.write_wav(struct.pack("<6h", 1, 2, 3, 4, 5, 6), channels=3)
        with self.assertRaisesRegex(ValueError, "mono or stereo"):
            _read_wav(self.wav)

    def test_cli_exports_synthetic_stereo_wav_as_editable_pez(self):
        rate = 8_000
        samples = [12000 if (i % (rate // 2)) < 80 and i % 4 < 2 else 0
                   for i in range(rate * 5)]
        self.write_wav(b"".join(struct.pack("<hh", sample, sample // 2)
                                for sample in samples), channels=2, rate=rate)
        output = self.root / "draft.pez"
        run = subprocess.run(
            [sys.executable, "-m", "rephi_auto_chart.cli", "generate", str(self.wav),
             "--pez", "-o", str(output)],
            env={**os.environ, "LOCALAPPDATA": str(self.root), "USERPROFILE": str(self.root)},
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("duration=5.00s", run.stdout)
        with zipfile.ZipFile(output) as package:
            self.assertIsNone(package.testzip())
            self.assertEqual(package.read("draft.wav"), self.wav.read_bytes())
            chart = json.loads(package.read("draft.json"))
            self.assertEqual(chart["META"]["song"], "draft.wav")
            self.assertTrue(any(line["notes"] for line in chart["judgeLineList"]))
