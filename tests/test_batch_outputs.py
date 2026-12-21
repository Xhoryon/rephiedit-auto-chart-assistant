import json
import struct
import tempfile
import unittest
import wave
import zipfile
from pathlib import Path

from rephi_auto_chart.batch import batch_generate
from rephi_auto_chart.config import AssistantConfig


def write_click_track(path, amplitude):
    path.parent.mkdir(parents=True)
    with wave.open(str(path), "wb") as target:
        target.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        pulse = [amplitude if i % 2 else -amplitude for i in range(120)]
        samples = (pulse + [0] * (4000 - len(pulse))) * 10
        target.writeframes(struct.pack(f"<{len(samples)}h", *samples))


class BatchOutputTests(unittest.TestCase):
    def test_same_name_pez_inputs_keep_both_charts_and_correct_audio(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            sources = [root / "first" / "track.wav", root / "second" / "track.wav"]
            for index, source in enumerate(sources, 1):
                write_click_track(source, index * 6000)
            outputs = batch_generate(sources, root / "out", AssistantConfig())
            self.assertEqual([p.name for p in outputs], ["track.pez", "track-2.pez"])
            for output, audio in zip(outputs, sources):
                with zipfile.ZipFile(output) as archive:
                    chart = json.loads(archive.read(output.stem + ".json"))
                    self.assertEqual(chart["META"]["id"], output.stem)
                    self.assertTrue(any(line.get("notes") for line in chart["judgeLineList"]))
                    self.assertEqual(archive.read(chart["META"]["song"]), audio.read_bytes())

    def test_json_batch_preserves_an_existing_export(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            source = root / "input" / "track.wav"
            write_click_track(source, 9000)
            out = root / "out"
            out.mkdir()
            previous = out / "Track.JSON"
            previous.write_text('{"existing":true}', encoding="utf-8")
            outputs = batch_generate([source], out, AssistantConfig(), export_format="json")
            self.assertEqual([p.name for p in outputs], ["track-2.json"])
            self.assertEqual(previous.read_text(encoding="utf-8"), '{"existing":true}')
            self.assertTrue(json.loads(outputs[0].read_text(encoding="utf-8"))["judgeLineList"])
