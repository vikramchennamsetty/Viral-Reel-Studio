"""Phase 6-7 tests: audio assets manifest, mixer, TTS validation, and subtitle sync."""

from __future__ import annotations

import math
import struct
import sys
import wave
from pathlib import Path

STUDIO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(STUDIO_ROOT))

from app.audio.assets_manifest import ensure_default_audio_assets  # noqa: E402
from app.audio.mixer import mix_reel_audio  # noqa: E402
from app.audio.subtitles import generate_synced_subtitles  # noqa: E402
from app.audio.tts import generate_narration_audio  # noqa: E402
from app.planner.planner import generate_plan_and_storyboard  # noqa: E402


def _make_voice_wav(path: Path, dur: float = 12.0) -> None:
    sr = 22050
    n = int(sr * dur)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        buf = bytearray()
        for i in range(n):
            t = i / sr
            env = 0.4 + 0.3 * math.sin(2 * math.pi * 2.0 * t)
            v = int(max(-1.0, min(1.0, env * math.sin(2 * math.pi * 180.0 * t))) * 14000)
            buf.extend(struct.pack("<h", v))
        wf.writeframes(bytes(buf))


def test_audio_assets_manifest_and_mixer(tmp_path):
    manifest = ensure_default_audio_assets()
    assert len(manifest["assets"]) >= 10
    for entry in manifest["assets"]:
        assert entry["licence"] == "CC0-1.0"
        assert (STUDIO_ROOT / "assets" / entry["filename"]).exists()

    sb = generate_plan_and_storyboard("Five facts about black holes", target_duration_sec=14.0, prefer_ollama=False)
    voice_wav = tmp_path / "voice.wav"
    _make_voice_wav(voice_wav, dur=13.5)

    out_mix = tmp_path / "mixed.wav"
    res = mix_reel_audio(sb, voice_wav=voice_wav, out_wav=out_mix)
    assert res["ok"] is True
    assert out_mix.exists()
    assert res["sfx_count"] >= 1


def test_manual_voiceover_and_missing_piper_report(tmp_path):
    wav = tmp_path / "manual.wav"
    _make_voice_wav(wav, dur=4.0)
    out = tmp_path / "out_voice.wav"
    res = generate_narration_audio("Hello world", out, manual_voiceover_path=wav)
    assert res["ok"] is True
    assert res["provider"] == "manual_upload"

    # Missing model reports cleanly instead of silently paying APIs
    bad = generate_narration_audio("Hello world", out, voice="nonexistent_voice_model")
    assert bad["ok"] is False
    assert "manual_upload_supported" in bad


def test_subtitle_generation_alignment(tmp_path):
    sb = generate_plan_and_storyboard("How a startup makes money", target_duration_sec=15.0, prefer_ollama=False)
    subs = generate_synced_subtitles(sb, voice_wav=None, out_dir=tmp_path, project_id="sub_test", use_whisper_fallback=False)
    assert subs["ok"] is True
    assert subs["cue_count"] >= 4
    assert Path(subs["srt_path"]).exists()
    assert subs["safe_margin_bottom_px"] >= 240
