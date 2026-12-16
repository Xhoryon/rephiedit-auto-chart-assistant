"""Exercise the public CLI with generated audio, without third-party music."""
import json
import math
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import wave
import zipfile


ROOT = Path(__file__).resolve().parents[1]


class AudioToPezTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.env = {
            **os.environ,
            "LOCALAPPDATA": str(self.root),
            "USERPROFILE": str(self.root),
        }
        self.wav = self.root / "Synthetic clicks.wav"
        rate = 22_050
        with wave.open(str(self.wav), "wb") as audio:
            audio.setparams((1, 2, rate, 0, "NONE", "not compressed"))
            samples = []
            for index in range(rate * 5):
                phase = (index - rate // 4) % (rate // 2)
                value = 0
                if phase < 661:
                    value = int(12000 * math.sin(2 * math.pi * 440 * phase / rate))
                samples.append(value)
            audio.writeframes(struct.pack(f"<{len(samples)}h", *samples))

    def assert_exports_editable_chart(self, audio):
        target = self.root / f"Draft-{audio.suffix[1:]}.pez"
        run = subprocess.run(
            [sys.executable, "-m", "rephi_auto_chart.cli", "generate",
             str(audio), "--pez", "-o", str(target)],
            cwd=ROOT, env=self.env, capture_output=True, text=True, timeout=40,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        timing = re.search(r"BPM=([0-9.]+) duration=([0-9.]+)s", run.stdout)
        self.assertIsNotNone(timing, run.stdout)
        bpm, duration = map(float, timing.groups())
        self.assertAlmostEqual(bpm, 120, delta=4)
        self.assertAlmostEqual(duration, 5, delta=0.10)
        with zipfile.ZipFile(target) as package:
            self.assertIsNone(package.testzip())
            chart_name = target.stem + ".json"
            image_name = target.stem + ".png"
            audio_name = target.stem + audio.suffix
            self.assertCountEqual(package.namelist(), ["info.txt", chart_name, image_name, audio_name])
            self.assertEqual(package.read(audio_name), audio.read_bytes())
            chart = json.loads(package.read(chart_name))
            self.assertEqual(chart["META"]["song"], audio_name)
            self.assertEqual(chart["META"]["background"], image_name)
            info = package.read("info.txt").decode("utf-8").splitlines()
            self.assertIn(f"Chart: {chart_name}", info)
            self.assertIn(f"Song: {audio_name}", info)
            notes = [note for line in chart["judgeLineList"] for note in line["notes"]]
            self.assertGreater(len(notes), 0)
            for note in notes:
                self.assertGreater(note["startTime"][2], 0)
                self.assertGreater(note["endTime"][2], 0)

    def test_wav_pipeline(self):
        self.assert_exports_editable_chart(self.wav)

    def test_m4a_aac_and_alac_pipeline(self):
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg and os.name == "nt":
            bundled = ROOT / "assets" / "windows" / "ffmpeg.exe"
            ffmpeg = str(bundled) if bundled.is_file() else None
        if not ffmpeg:
            self.skipTest("ffmpeg is required to generate the compressed fixtures")
        for suffix, codec, container in (
            ("m4a", "aac", "ipod"),
            ("aac", "aac", "adts"),
            ("alac", "alac", "ipod"),
        ):
            with self.subTest(codec=codec, extension=suffix):
                path = self.root / f"Synthetic clicks.{suffix}"
                subprocess.run(
                    [ffmpeg, "-v", "error", "-y", "-i", str(self.wav),
                     "-c:a", codec, "-f", container, str(path)],
                    check=True, capture_output=True, timeout=30,
                )
                self.assert_exports_editable_chart(path)
        runtime_temp = self.root / "RePhiEditAutoChart" / "temp"
        self.assertTrue(runtime_temp.is_dir(), "expected genuine FFmpeg conversion")
        self.assertEqual(list(runtime_temp.glob("*.wav")), [])


if __name__ == "__main__":
    unittest.main()
