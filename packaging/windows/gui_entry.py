from __future__ import annotations

import json
import sys
from pathlib import Path
from tkinter import messagebox

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rephi_auto_chart.analysis import _try_decode_with_ffmpeg, analyze_audio
from rephi_auto_chart.config import AssistantConfig
from rephi_auto_chart.exporter import export_pez
from rephi_auto_chart.generator import generate_chart
from rephi_auto_chart.chart_analyzer import analyze_chart_file, write_analysis_reports
from rephi_auto_chart.gui import main
from rephi_auto_chart.runtime import bundled_resource_path, ensure_runtime_layout, find_ffmpeg


def audio_smoke_check(args: list[str]) -> int:
    """Require real FFmpeg decoding before testing the packaged PEZ pipeline."""
    if len(args) != 3:
        return 2
    source, target, result = (Path(arg).resolve() for arg in args)
    if len({source, target, result}) != 3 or target.suffix.lower() != ".pez":
        return 2
    if target.exists() or result.exists():
        return 2
    try:
        decoder = find_ffmpeg()
        if decoder is None:
            raise RuntimeError("FFmpeg was not found.")
        decoded = _try_decode_with_ffmpeg(source)
        if decoded is None:
            raise RuntimeError("FFmpeg could not decode the audio.")
        try:
            analysis = analyze_audio(decoded)
            chart = generate_chart(analysis, AssistantConfig(), source.name)
            export_pez(chart, target, source)
        finally:
            decoded.unlink(missing_ok=True)
        report = {"ok": True, "decoder": str(decoder),
                  "duration": analysis.duration, "bpm": analysis.bpm}
    except Exception as exc:
        report = {"ok": False, "error": str(exc)}
    with result.open("x", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    if sys.argv[1:2] == ["--audio-smoke-check"]:
        raise SystemExit(audio_smoke_check(sys.argv[2:]))
    if "--smoke-check" in sys.argv:
        try:
            ensure_runtime_layout()
            if bundled_resource_path("config/default_config.json") is None:
                raise RuntimeError("Bundled default config was not found.")
            if find_ffmpeg() is None:
                raise RuntimeError("Bundled ffmpeg was not found.")
            raise SystemExit(0)
        except Exception:
            raise SystemExit(1)
    elif len(sys.argv) > 1 and Path(sys.argv[1]).suffix.lower() == ".pez":
        try:
            layout, _ = ensure_runtime_layout()
            target = layout.outputs / "analysis"
            result = analyze_chart_file(sys.argv[1])
            paths = write_analysis_reports(result, target)
            messagebox.showinfo(
                "Re:PhiEdit Auto Chart Assistant",
                "PEZ analysis report created:\n" + "\n".join(str(path) for path in paths.values()),
            )
        except Exception as exc:
            messagebox.showerror("Re:PhiEdit Auto Chart Assistant", f"Could not analyze PEZ file:\n{exc}")
    else:
        main()
