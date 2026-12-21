"""Exercise the GUI callbacks without opening OS dialogs or requiring a display."""
from functools import partial
import json
import os
from pathlib import Path
import queue
import struct
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import wave
import zipfile

from rephi_auto_chart import gui
from rephi_auto_chart.config import AssistantConfig
from rephi_auto_chart.runtime import ensure_runtime_layout


class Value:
    def __init__(self, initial=""):
        self.value = initial

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


class ImmediateThread:
    def __init__(self, target, args=(), **kwargs):
        self.run = partial(target, *args)

    def start(self):
        self.run()


class AudioSelectionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.start_patch(patch.dict(os.environ, {
            "LOCALAPPDATA": temp.name, "USERPROFILE": temp.name,
        }))
        layout, _ = ensure_runtime_layout()
        self.app = SimpleNamespace(
            runtime_layout=layout, export_path_user_modified=False,
            audio_path=Value(), output_mode=Value("pez"),
            output_path=Value(str(layout.export_root / "draft.pez")), status=Value(),
            batch_files=[], last_analysis=None, messages=queue.Queue(),
            progress=SimpleNamespace(start=lambda: None), _config=AssistantConfig,
            _friendly_error=str,
        )
        for name in ("_apply_audio_export_default", "_analyze_for_display", "_analysis_worker",
                     "_select_audio", "_select_batch", "_generate", "_worker", "_batch_worker"):
            setattr(self.app, name, partial(getattr(gui.AutoChartGUI, name), self.app))
        self.start_patch(patch.object(gui.threading, "Thread", ImmediateThread))

    def start_patch(self, patcher):
        patcher.start()
        self.addCleanup(patcher.stop)

    def fixture(self, name, amplitude):
        path = self.root / name
        rate = 8000
        samples = [amplitude if i % (rate // 2) < 80 and i % 4 < 2 else 0
                   for i in range(rate * 5)]
        with wave.open(str(path), "wb") as audio:
            audio.setparams((1, 2, rate, 0, "NONE", "not compressed"))
            audio.writeframes(struct.pack(f"<{len(samples)}h", *samples))
        return path

    def test_select_audio_after_batch_exports_only_the_new_selection(self):
        old = self.fixture("old.wav", 9500)
        new = self.fixture("new.wav", 12000)
        with patch.object(gui.filedialog, "askopenfilenames", return_value=(str(old),)):
            self.app._select_batch()
        with patch.object(gui.filedialog, "askopenfilename", return_value=str(new)):
            self.app._select_audio()
        self.app._generate()
        exports = list(self.app.runtime_layout.export_root.glob("*.pez"))
        self.assertEqual([p.name for p in exports], ["new.pez"])
        with zipfile.ZipFile(exports[0]) as package:
            self.assertEqual(package.read("new.wav"), new.read_bytes())
            self.assertIsNone(package.testzip())
            chart = json.loads(package.read("new.json"))
            self.assertTrue(any(line["notes"] for line in chart["judgeLineList"]))

    def test_cancelling_batch_picker_keeps_prior_selection(self):
        old = self.fixture("old.wav", 9500)
        with patch.object(gui.filedialog, "askopenfilenames", side_effect=[(str(old),), ()]):
            self.app._select_batch()
            self.app._select_batch()
        self.assertEqual(self.app.audio_path.get(), "1 files selected")
        self.assertEqual(self.app.batch_files, [old])

    def test_empty_input_does_not_start_generation_on_current_directory(self):
        with patch.object(gui.messagebox, "showwarning") as warning:
            self.app._generate()
        warning.assert_called_once()
        self.assertTrue(self.app.messages.empty())
