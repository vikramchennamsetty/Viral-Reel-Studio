"""Unit and synthetic end-to-end acceptance tests for Viral-Reel-Studio."""

from __future__ import annotations

import json
import math
import struct
import sys
import wave
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from common import STUDIO_ROOT, ffprobe_inspect, resolve_style_profile, run_cmd  # noqa: E402
from generate_captions import build_captions  # noqa: E402
from quality_check import run_quality_check  # noqa: E402
from select_clips import create_edit_plan  # noqa: E402
from setup import verify_dependencies  # noqa: E402


def _make_sine_wav(path: Path, duration_sec: float = 22.0, freq: float = 220.0) -> None:
    sr = 48000
    n_samples = int(sr * duration_sec)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        frames = bytearray()
        for i in range(n_samples):
            t = i / sr
            # Gentle amplitude-modulated tone so silencedetect sees active audio
            env = 0.25 + 0.15 * math.sin(2 * math.pi * 1.5 * t)
            val = int(max(-1.0, min(1.0, env * math.sin(2 * math.pi * freq * t))) * 16000)
            frames.extend(struct.pack("<h", val))
        wf.writeframes(bytes(frames))


def test_environment_dependencies_ready():
    report = verify_dependencies()
    assert report["status"] == "READY", f"Missing deps: {report}"
    assert report["ffmpeg"]["ok"] is True
    assert report["ffprobe"]["ok"] is True


def test_style_resolution_precedence():
    profile = resolve_style_profile()
    assert profile["preset_name"] == "CINEMATIC"
    assert profile["caption_style"]["margin_v"] >= 260

    fast = resolve_style_profile("FAST_PACED")
    assert fast["preset_name"] == "FAST_PACED"
    assert fast["avg_shot_duration_sec"] < 2.0


def test_captions_generation_safe_margins(tmp_path):
    style = resolve_style_profile("CINEMATIC")
    plan = {
        "job_id": "unit_cap_test",
        "target_duration": 6.0,
        "primary_audio_path": None,
        "clips": [{"start": 0.0, "end": 6.0, "duration": 6.0}],
    }
    segs = [
        {
            "start": 0.2,
            "end": 2.8,
            "text": "Consistency beats intensity every day.",
            "words": [
                {"word": "Consistency", "start": 0.2, "end": 0.9},
                {"word": "beats", "start": 0.9, "end": 1.3},
                {"word": "intensity", "start": 1.3, "end": 2.0},
                {"word": "every", "start": 2.0, "end": 2.4},
                {"word": "day.", "start": 2.4, "end": 2.8},
            ],
        }
    ]
    cap = build_captions("unit_cap_test", segs, plan, style)
    assert cap["enabled"] is True
    assert cap["margin_v"] >= 260
    ass_path = Path(cap["ass_path"])
    assert ass_path.exists()
    content = ass_path.read_text(encoding="utf-8")
    assert "PlayResX: 1080" in content
    assert "PlayResY: 1920" in content
    assert "Dialogue:" in content


def test_synthetic_end_to_end_pipeline(tmp_path):
    """Create original synthetic video+audio, run full render + QC, and verify output."""
    from audio_processor import prepare_mixed_audio
    from edit_video import build_video_filtergraph
    from render import render_final_reel

    src_wav = tmp_path / "synth_audio.wav"
    src_mp4 = tmp_path / "synth_source.mp4"
    _make_sine_wav(src_wav, duration_sec=22.0, freq=261.63)

    # Generate original 16:9 1280x720 synthetic motion source with FFmpeg
    gen_cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30:duration=22",
        "-i", str(src_wav),
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-shortest",
        str(src_mp4),
    ]
    proc = run_cmd(gen_cmd, timeout=120)
    assert proc.returncode == 0, proc.stderr

    probe = ffprobe_inspect(src_mp4)
    assert probe["valid"] and probe["has_video"] and probe["has_audio"]

    media_report = {
        "videos": [{**probe, "scenes": [{"start": 0.0, "end": 22.0, "duration": 22.0}], "audio_analysis": {"silences": []}}],
        "audio": [],
        "images": [],
        "scripts": [],
        "topics": [],
    }
    synthetic_transcript = {
        str(src_mp4): {
            "segments": [
                {
                    "start": 0.5,
                    "end": 3.5,
                    "text": "Start strong with clear focus.",
                    "words": [
                        {"word": "Start", "start": 0.5, "end": 1.1},
                        {"word": "strong", "start": 1.1, "end": 1.7},
                        {"word": "with", "start": 1.7, "end": 2.1},
                        {"word": "clear", "start": 2.1, "end": 2.7},
                        {"word": "focus.", "start": 2.7, "end": 3.5},
                    ],
                },
                {
                    "start": 5.0,
                    "end": 9.0,
                    "text": "Keep every cut intentional.",
                    "words": [
                        {"word": "Keep", "start": 5.0, "end": 5.8},
                        {"word": "every", "start": 5.8, "end": 6.6},
                        {"word": "cut", "start": 6.6, "end": 7.4},
                        {"word": "intentional.", "start": 7.4, "end": 9.0},
                    ],
                },
            ]
        }
    }

    job_id = "pytest_synth_reel"
    plan = create_edit_plan(job_id, "CINEMATIC", "CINEMATIC", media_report, synthetic_transcript)
    cap_info = build_captions(job_id, synthetic_transcript[str(src_mp4)]["segments"], plan, plan["style"])
    mixed_wav = prepare_mixed_audio(job_id, plan, has_speech=True)
    assert mixed_wav is not None and mixed_wav.exists()

    fg = build_video_filtergraph(job_id, plan, cap_info, target_fps=30)
    render_res = render_final_reel(job_id, fg, mixed_wav, target_fps=30, output_stem=job_id, overwrite=True)
    assert render_res["ok"] is True, render_res.get("error")

    out_mp4 = Path(render_res["output_path"])
    qc = run_quality_check(job_id, out_mp4, ass_path=Path(cap_info["ass_path"]), expect_audio=True)
    assert qc["technical_validation_passed"] is True, json.dumps(qc, indent=2)
    assert qc["resolution"] == "1080x1920"
    assert qc["video_codec"] == "h264"
    assert qc["audio_codec"] == "aac"
    assert len(qc["qc_frames"]) >= 3

    # Cleanup pytest temporary exports
    mixed_wav.unlink(missing_ok=True)
    out_mp4.unlink(missing_ok=True)
    if render_res.get("preview_path"):
        Path(render_res["preview_path"]).unlink(missing_ok=True)
