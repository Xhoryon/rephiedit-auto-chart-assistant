"""Validate real AAC decoding and chart export from a packaged app invocation."""
import argparse
import json
import math
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import wave
import zipfile


def check(app: list[str], encoder: Path, package: Path | None) -> None:
    with tempfile.TemporaryDirectory(prefix="rephi audio smoke ") as tmp:
        work = Path(tmp)
        wav, audio = work / "clicks.wav", work / "clicks.m4a"
        rate = 22050
        samples = []
        for index in range(5 * rate):
            phase = (index - rate // 4) % (rate // 2)
            samples.append(int(12000 * math.sin(2 * math.pi * 440 * phase / rate)) if phase < 661 else 0)
        with wave.open(str(wav), "wb") as writer:
            writer.setparams((1, 2, rate, 0, "NONE", "not compressed"))
            writer.writeframes(struct.pack(f"<{len(samples)}h", *samples))
        subprocess.run([str(encoder), "-v", "error", "-i", str(wav), "-c:a", "aac", str(audio)],
                       check=True, timeout=30)
        env = {**os.environ, "LOCALAPPDATA": str(work), "USERPROFILE": str(work)}
        if package is not None:
            windows = Path(os.environ["SystemRoot"])
            env["PATH"] = os.pathsep.join([str(windows / "System32"), str(windows)])
        output = work / "draft.pez"
        result = work / "result.json"
        run = subprocess.run([*app, "--audio-smoke-check", str(audio), str(output), str(result)],
                             cwd=work, env=env, timeout=90)
        if not result.is_file():
            raise AssertionError(f"Audio smoke did not write a result (exit {run.returncode})")
        data = json.loads(result.read_text(encoding="utf-8"))
        assert run.returncode == 0 and data["ok"], data
        assert 116 <= data["bpm"] <= 124 and abs(data["duration"] - 5) < 0.10, data
        decoder = Path(data["decoder"]).resolve()
        if package is not None:
            assert decoder.is_relative_to(package) and decoder.name.lower() == "ffmpeg.exe", data
        else:
            assert decoder == encoder, data
        with zipfile.ZipFile(output) as z:
            assert z.testzip() is None
            assert z.read("draft.m4a") == audio.read_bytes()
            chart = json.loads(z.read("draft.json"))
            assert chart["META"]["song"] == "draft.m4a"
            assert any(line["notes"] for line in chart["judgeLineList"])
        assert not list((work / "RePhiEditAutoChart" / "temp").glob("*.wav"))
        print(f"Audio smoke passed: {decoder} -> {data['bpm']:.2f} BPM -> PEZ")

        audio.write_bytes(b"not an audio file")
        output.unlink()
        result.unlink()
        run = subprocess.run([*app, "--audio-smoke-check", str(audio), str(output), str(result)],
                             cwd=work, env=env, timeout=60)
        assert run.returncode != 0 and result.is_file() and not output.exists()
        data = json.loads(result.read_text(encoding="utf-8"))
        assert not data["ok"] and "FFmpeg" in data["error"], data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("encoder", type=Path, help="FFmpeg used only to create a synthetic fixture")
    parser.add_argument("app", type=Path, help="frozen EXE or source entry with --source")
    parser.add_argument("--source", action="store_true")
    args = parser.parse_args()
    app = args.app.resolve(strict=True)
    check([sys.executable, str(app)] if args.source else [str(app)],
          args.encoder.resolve(strict=True), None if args.source else app.parent)
